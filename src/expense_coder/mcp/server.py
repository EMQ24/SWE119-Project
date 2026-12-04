# Author: Fang Qu | Student ID: 84458442
"""MCP v2 server exposing safe workspace and collaboration tools."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from anyio import to_thread
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from expense_coder.model_client import UsageTracker
from expense_coder.workspace import GeneratedWorkspace, HandoffStore, MCPCallStore, WorkspaceError


PROJECT_ROOT = Path(__file__).resolve().parents[3]


def create_mcp_server(
    generated_root: Path | None = None,
    handoff_log: Path | None = None,
    mcp_call_log: Path | None = None,
    usage_log: Path | None = None,
) -> MCPServer:
    """Build an independently testable MCP server bound to explicit storage paths."""

    workspace = GeneratedWorkspace(generated_root or PROJECT_ROOT / "generated")
    handoffs = HandoffStore(handoff_log or PROJECT_ROOT / "logs" / "handoffs.jsonl")
    calls = MCPCallStore(mcp_call_log or PROJECT_ROOT / "logs" / "mcp_calls.jsonl")
    usage = UsageTracker(usage_log or PROJECT_ROOT / "logs" / "model_usage.jsonl")
    server = MCPServer(
        "Expense Comparator AI Coder Tools",
        instructions=(
            "Use these tools to exchange agent artifacts, validate generated Python, "
            "run bounded generated programs, and record every agent handoff."
        ),
    )

    def audit_call(
        tool: str,
        workflow_id: str | None = None,
        agent_name: str | None = None,
        success: bool = True,
        error: str | None = None,
    ) -> None:
        """Record one actual MCP invocation without logging generated file contents."""

        calls.append(
            {
                "tool": tool,
                "workflow_id": workflow_id,
                "agent_name": agent_name,
                "success": success,
                "error": error,
                "created_at": datetime.now(UTC).isoformat(),
            }
        )

    @server.tool(title="Save generated file")
    def save_generated_file(
        relative_path: str,
        content: str,
        agent_name: str,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Write one generated artifact and identify the responsible agent."""

        try:
            result = workspace.write_text(relative_path, content)
        except WorkspaceError as exc:
            audit_call("save_generated_file", workflow_id, agent_name, False, str(exc))
            raise ToolError(str(exc)) from exc
        audit_call("save_generated_file", workflow_id, agent_name)
        return {**result, "agent_name": agent_name}

    @server.tool(title="Read generated file")
    def read_generated_file(
        relative_path: str,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Read one generated text artifact from the restricted workspace."""

        try:
            result = {"path": relative_path, "content": workspace.read_text(relative_path)}
        except WorkspaceError as exc:
            audit_call("read_generated_file", workflow_id, success=False, error=str(exc))
            raise ToolError(str(exc)) from exc
        audit_call("read_generated_file", workflow_id)
        return result

    @server.tool(title="List generated files")
    def list_generated_files(workflow_id: str | None = None) -> dict[str, Any]:
        """Return a stable inventory that agents can use during handoffs."""

        result = {"files": workspace.list_files()}
        audit_call("list_generated_files", workflow_id)
        return result

    @server.tool(title="Validate generated Python")
    def validate_python(
        relative_path: str,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Check Python syntax without importing or executing generated code."""

        try:
            result = workspace.validate_python(relative_path)
        except WorkspaceError as exc:
            audit_call("validate_python", workflow_id, success=False, error=str(exc))
            raise ToolError(str(exc)) from exc
        audit_call("validate_python", workflow_id)
        return result

    @server.tool(title="Run generated Python")
    def run_generated_python(
        relative_path: str,
        timeout_seconds: int = 10,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Execute one generated Python entry point with a maximum 30-second timeout."""

        try:
            result = workspace.run_python(relative_path, timeout_seconds)
        except WorkspaceError as exc:
            audit_call("run_generated_python", workflow_id, success=False, error=str(exc))
            raise ToolError(str(exc)) from exc
        audit_call("run_generated_python", workflow_id)
        return result

    # Kexin Chen (Student ID: 44411532): MCP tool for executing generated pytest files.
    @server.tool(title="Run generated tests")
    async def run_generated_tests(
        test_paths: list[str],
        timeout_seconds: int = 30,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Execute the named generated pytest files and report their observed results."""

        from expense_coder.test_runner import run_generated_tests as execute_generated_tests

        try:
            result = await to_thread.run_sync(execute_generated_tests, workspace, test_paths, timeout_seconds)
        except WorkspaceError as exc:
            audit_call("run_generated_tests", workflow_id, success=False, error=str(exc))
            raise ToolError(str(exc)) from exc
        audit_call("run_generated_tests", workflow_id)
        return result

    @server.tool(title="Record agent handoff")
    def record_handoff(
        workflow_id: str,
        sender: str,
        recipient: str,
        summary: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist a real collaboration event for the GUI and demo log."""

        event = {
            "workflow_id": workflow_id,
            "sender": sender,
            "recipient": recipient,
            "summary": summary,
            "payload": payload or {},
            "created_at": datetime.now(UTC).isoformat(),
        }
        result = handoffs.append(event)
        audit_call("record_handoff", workflow_id, sender)
        return result

    @server.tool(title="Read agent handoffs")
    def get_handoffs(workflow_id: str | None = None) -> dict[str, Any]:
        """Return collaboration history, optionally for one workflow only."""

        result = {"events": handoffs.read_all(workflow_id)}
        audit_call("get_handoffs", workflow_id)
        return result

    @server.tool(title="Read MCP call audit")
    def get_mcp_call_log(workflow_id: str | None = None) -> dict[str, Any]:
        """Return actual tool-call evidence for the GUI and demo."""

        result = {"calls": calls.read_all(workflow_id)}
        audit_call("get_mcp_call_log", workflow_id)
        return result

    @server.tool(title="Read model usage report")
    def get_usage_report() -> dict[str, Any]:
        """Aggregate only events written by the shared tracked model client."""

        result = {"usage": usage.report()}
        audit_call("get_usage_report")
        return result

    @server.tool(title="Export model usage report")
    def export_usage_report(relative_path: str = "usage_report.json") -> dict[str, Any]:
        """Save the rubric-formatted usage JSON inside the generated workspace."""

        report = usage.report()
        try:
            written = workspace.write_text(
                relative_path,
                json.dumps(report, indent=2, sort_keys=True) + "\n",
            )
        except WorkspaceError as exc:
            audit_call("export_usage_report", success=False, error=str(exc))
            raise ToolError(str(exc)) from exc
        audit_call("export_usage_report")
        return {**written, "usage": report}

    @server.resource("workflow://handoffs/{workflow_id}")
    def handoff_resource(workflow_id: str) -> list[dict[str, Any]]:
        """Expose one workflow's collaboration log as an MCP resource."""

        return handoffs.read_all(workflow_id)

    @server.resource("workflow://mcp-calls/{workflow_id}")
    def mcp_call_resource(workflow_id: str) -> list[dict[str, Any]]:
        """Expose one workflow's real MCP call audit as a resource."""

        return calls.read_all(workflow_id)

    return server


def main() -> None:
    """Run the MCP server using stdio or Streamable HTTP transport."""

    parser = argparse.ArgumentParser(description="Expense Comparator AI Coder MCP server")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="MCP transport; stdio is best for local agent orchestration.",
    )
    args = parser.parse_args()
    create_mcp_server().run(transport=args.transport)


if __name__ == "__main__":
    main()

