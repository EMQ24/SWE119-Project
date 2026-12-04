# Author: Kexin Chen | Student ID: 44411532
"""Local web entry point for the Expense Comparator generation workflow."""

from __future__ import annotations

import argparse
import json
import logging
import os
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import uvicorn
from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from expense_coder.agents.base import Agent
from expense_coder.agents.requirements import RequirementsAgent
from expense_coder.agents.reviewer import ReviewerAgent
from expense_coder.agents.simulated import SimulatedCodeGenerator, SimulatedTestGenerator
from expense_coder.agents.test_generator import TestGeneratorAgent
from expense_coder.contracts import AgentRole
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.mcp.server import create_mcp_server
from expense_coder.model_client import TrackedModelClient
from expense_coder.orchestrator import WorkflowOrchestrator
from expense_coder.simulation import DEFAULT_REQUIREMENTS
from expense_coder.workspace import HandoffStore


STATIC = Path(__file__).with_name("gui_assets")
DEFAULT_GENERATOR = "expense_coder.agents.code_generator:CodeGeneratorAgent"
MAX_REQUIREMENTS = 20_000
LOGGER = logging.getLogger(__name__)
GeneratorFactory = Callable[[TrackedModelClient], Agent]


async def run_workflow(
    requirements: str,
    run_path: Path,
    generator_factory: GeneratorFactory | None,
    *,
    preview_repair: bool = False,
) -> dict[str, Any]:
    """Compose the agents and keep artifacts and model usage separate for each run."""

    workspace = run_path / "generated"
    server = create_mcp_server(
        generated_root=workspace,
        handoff_log=run_path / "handoffs.jsonl",
        mcp_call_log=run_path / "mcp_calls.jsonl",
        usage_log=run_path / "model_usage.jsonl",
    )
    model = None
    if generator_factory is None:
        generator: Agent = SimulatedCodeGenerator(introduce_end_date_bug=preview_repair)
        tester: Agent = SimulatedTestGenerator()
    else:
        model = TrackedModelClient.from_environment(run_path / "model_usage.jsonl")
        generator = generator_factory(model)
        tester = TestGeneratorAgent(model)
    agents = {
        AgentRole.REQUIREMENTS: RequirementsAgent(model),
        AgentRole.CODE_GENERATOR: generator,
        AgentRole.TEST_GENERATOR: tester,
        AgentRole.REVIEWER: ReviewerAgent(model),
    }
    async with WorkspaceMCPClient(server) as tools:
        result = await WorkflowOrchestrator(agents, tools).run(requirements)
        paths = dict.fromkeys(
            path for entries in result.stage_history.values()
            for entry in entries for path in entry.artifacts
        )
        artifacts: list[dict[str, Any]] = []
        for path in paths:
            try:
                content = await tools.read_generated_file(path, result.workflow_id)
            except RuntimeError as exc:
                artifacts.append({"path": path, "error": str(exc)})
            else:
                artifacts.append({"path": path, "content": content})

        if generator_factory is not None:
            await tools.export_usage_report()
    return {"result": result.to_dict(), "artifacts": artifacts, "workspace": str(workspace)}


def create_app(
    output_root: Path,
    generator_factory: GeneratorFactory | None = None,
    *,
    preview_repair: bool = False,
) -> Starlette:
    """Serve the local browser app and expose a polling endpoint for real handoffs."""

    output_root = output_root.resolve()
    active_runs: dict[UUID, str] = {}
    preview = generator_factory is None

    async def home(_request: Request) -> FileResponse:
        """Return the workspace page."""

        return FileResponse(STATIC / "index.html")

    async def configuration(_request: Request) -> JSONResponse:
        """Expose the example brief and whether this process is in preview mode."""

        return JSONResponse({
            "preview": preview,
            "example": DEFAULT_REQUIREMENTS.strip(),
            "max_requirements": MAX_REQUIREMENTS,
        })

    async def execute(run_id: UUID, run_path: Path, requirements: str) -> None:
        """Run the accepted request and publish the completed response atomically."""

        try:
            response = await run_workflow(
                requirements, run_path, generator_factory, preview_repair=preview_repair,
            )
        except Exception:
            LOGGER.exception("Workflow %s stopped unexpectedly", run_id)
            response = {"error": "The workflow stopped unexpectedly. Check the server log for details."}
        try:
            report = run_path / "result.json"
            pending = run_path / "result.tmp"
            snapshot = {"requirements": requirements, "preview": preview, **response}
            pending.write_text(json.dumps(snapshot, ensure_ascii=False, default=repr), encoding="utf-8")
            pending.replace(report)
        finally:
            active_runs.pop(run_id, None)

    async def start(request: Request) -> JSONResponse:
        """Validate the submitted requirements and start a new independent run."""

        if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/json":
            return JSONResponse({"error": "Submit requirements as JSON."}, status_code=415)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 6 * MAX_REQUIREMENTS + 1024:
                return JSONResponse({"error": "The requirements file is too large."}, status_code=413)
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError):
            return JSONResponse({"error": "The requirements could not be read."}, status_code=400)
        requirements = payload.get("requirements") if isinstance(payload, dict) else None
        if not isinstance(requirements, str) or not requirements.strip():
            return JSONResponse({"error": "Enter or import the project requirements."}, status_code=422)
        if len(requirements) > MAX_REQUIREMENTS:
            return JSONResponse({"error": f"Use at most {MAX_REQUIREMENTS:,} characters."}, status_code=422)
        try:
            requirements.encode("utf-8")
        except UnicodeEncodeError:
            return JSONResponse({"error": "The requirements contain invalid Unicode text."}, status_code=422)

        run_id = uuid4()
        run_path = output_root / str(run_id)
        run_path.mkdir(parents=True)
        requirements = requirements.strip()
        active_runs[run_id] = requirements
        return JSONResponse(
            {"run_id": str(run_id)}, status_code=202,
            background=BackgroundTask(execute, run_id, run_path, requirements),
        )

    async def status(request: Request) -> JSONResponse:
        """Return the finished snapshot or this run's real MCP handoffs so far."""

        run_id = request.path_params["run_id"]
        run_path = output_root / str(run_id)
        report = run_path / "result.json"
        headers = {"Cache-Control": "no-store"}
        if report.is_file():
            try:
                finished = json.loads(report.read_text(encoding="utf-8"))
                if not isinstance(finished, dict) or not (
                    isinstance(finished.get("result"), dict) or isinstance(finished.get("error"), str)
                ):
                    raise ValueError("Invalid workflow snapshot")
            except (OSError, ValueError) as exc:
                LOGGER.warning("Lost access to the saved result for workflow %s: %s", run_id, exc)
                return JSONResponse(
                    {"error": "The saved run could not be read. Start a new run to generate results."},
                    status_code=409, headers=headers,
                )
            return JSONResponse({"state": "finished", **finished}, headers=headers)
        if run_id not in active_runs:
            return JSONResponse({"error": "This run is no longer available."}, status_code=404)

        try:
            handoffs = HandoffStore(run_path / "handoffs.jsonl").read_all()
        except json.JSONDecodeError:
            # A concurrent append can be visible before its final newline. The next poll retries.
            handoffs = []
        summaries = [
            {field: event[field] for field in ("sender", "recipient", "summary", "created_at")}
            for event in handoffs
        ]
        return JSONResponse({
            "state": "running", "handoffs": summaries, "requirements": active_runs[run_id],
            "preview": preview,
        }, headers=headers)

    return Starlette(routes=[
        Route("/", home),
        Route("/api/config", configuration),
        Route("/api/runs", start, methods=["POST"]),
        Route("/api/runs/{run_id:uuid}", status),
        Mount("/assets", app=StaticFiles(directory=STATIC)),
    ], middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])])


def _load_generator(spec: str) -> GeneratorFactory:
    """Load the team's production Code Generator factory from its module."""

    module, separator, name = spec.partition(":")
    if not (module and separator and name):
        raise ValueError("Use --code-generator MODULE:FACTORY.")
    factory = getattr(import_module(module), name)
    if not callable(factory):
        raise TypeError(f"{spec} must be callable and accept a TrackedModelClient.")
    return factory


def main() -> None:
    """Start the browser GUI on the loopback interface."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Run simulated agents without an API key.")
    parser.add_argument("--repair-demo", action="store_true", help="Rehearse the simulated repair path in preview.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--output", type=Path, default=Path("generated/runs"))
    parser.add_argument("--code-generator", default=DEFAULT_GENERATOR, metavar="MODULE:FACTORY")
    args = parser.parse_args()
    if args.repair_demo and not args.preview:
        parser.error("--repair-demo requires --preview.")

    factory = None
    if not args.preview:
        load_dotenv(dotenv_path=Path(".env"), override=False)
        try:
            factory = _load_generator(args.code_generator)
        except (ImportError, AttributeError, TypeError, ValueError) as exc:
            parser.error(f"Could not load the production Code Generator: {exc}. Use --preview for a local demo.")
        if not all(os.getenv(name, "").strip() for name in ("OPENAI_API_KEY", "OPENAI_MODEL")):
            parser.error("Set OPENAI_API_KEY and OPENAI_MODEL, or run with --preview.")
    uvicorn.run(
        create_app(args.output, factory, preview_repair=args.repair_demo),
        host="127.0.0.1", port=args.port,
    )


if __name__ == "__main__":
    main()
