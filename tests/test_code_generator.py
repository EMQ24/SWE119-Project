# Author: Stella Jiang, Student ID: 83089982
"""Tests for Stella's production Code Generator and application-only repair path."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from expense_coder.agents.code_generator import CodeGeneratorAgent
from expense_coder.contracts import AgentRequest, AgentRole
from expense_coder.gui import DEFAULT_GENERATOR, _load_generator
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.mcp.server import create_mcp_server
from expense_coder.model_client import ModelReply, TrackedModelClient, UsageTracker


APP_SOURCE = '''"""Small import-safe expense application."""

def inclusive_total(values: list[int]) -> int:
    """Return the total of values in an inclusive selection."""

    return sum(values)
'''

FIXED_SOURCE = APP_SOURCE.replace("return sum(values)", "return sum(values) + 0")


class CapturingProvider:
    """Return queued replies while retaining the production prompts for assertions."""

    def __init__(self, *replies: str) -> None:
        """Store one or more controlled model responses."""

        self.replies = list(replies)
        self.calls: list[dict[str, str]] = []

    async def generate(
        self,
        model: str,
        instructions: str,
        user_input: str,
        *,
        purpose: str | None = None,
    ) -> ModelReply:
        """Capture the request and return the next reply with real-shaped usage data."""

        self.calls.append(
            {
                "model": model,
                "instructions": instructions,
                "user_input": user_input,
                "purpose": purpose or "",
            }
        )
        return ModelReply(self.replies.pop(0), model, 37, f"request-{len(self.calls)}")


def isolated_server(tmp_path: Path):
    """Keep generated files and MCP evidence inside one test directory."""

    return create_mcp_server(
        tmp_path / "generated",
        tmp_path / "logs" / "handoffs.jsonl",
        tmp_path / "logs" / "mcp_calls.jsonl",
        tmp_path / "logs" / "model_usage.jsonl",
    )


def model_bundle(files: list[tuple[str, str]], summary: str = "Application ready") -> str:
    """Build the strict JSON envelope required from the model."""

    return json.dumps(
        {
            "summary": summary,
            "files": [{"path": path, "content": content} for path, content in files],
        }
    )


def generation_request() -> AgentRequest:
    """Return a request containing the Requirements Analyst handoff contract."""

    return AgentRequest(
        workflow_id="workflow-code",
        raw_requirements="Compare two custom date ranges and chart category totals.",
        context={
            AgentRole.REQUIREMENTS.value: {
                "project_name": "Expense Comparator",
                "requirements": [
                    "Enter amount, date, and category",
                    "Use inclusive custom date ranges",
                ],
            }
        },
    )


@pytest.mark.asyncio
async def test_generation_saves_every_artifact_through_mcp_and_tracks_usage(
    tmp_path: Path,
) -> None:
    """A valid model bundle becomes the exact artifact list handed to testing."""

    provider = CapturingProvider(
        f"```json\n{model_bundle([('app/expense_comparator.py', APP_SOURCE), ('README.md', '# Run\n'), ('requirements.txt', '# standard library\n')])}\n```"
    )
    tracker = UsageTracker(tmp_path / "usage.jsonl")
    model = TrackedModelClient(provider, tracker, "model-code")

    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        result = await CodeGeneratorAgent(model).run(generation_request(), tools)
        files = await tools.list_generated_files("workflow-code")
        calls = await tools.get_mcp_call_log("workflow-code")

    expected = ["app/expense_comparator.py", "README.md", "requirements.txt"]
    assert result.success is True
    assert result.role is AgentRole.CODE_GENERATOR
    assert result.artifacts == expected
    assert result.payload["files"] == expected
    assert files == sorted(expected)
    assert sum(call["tool"] == "save_generated_file" for call in calls) == 3
    assert all(
        call["agent_name"] == "code_generator"
        for call in calls
        if call["tool"] == "save_generated_file"
    )
    assert provider.calls[0]["model"] == "model-code"
    assert "structured_requirements" in provider.calls[0]["user_input"]
    assert tracker.events()[0].purpose == "code_generation"
    assert tracker.report()["model-code"] == {"numApiCalls": 1, "totalTokens": 37}


@pytest.mark.asyncio
async def test_repair_reads_current_code_and_updates_only_reported_application_file(
    tmp_path: Path,
) -> None:
    """Repair uses failure details, preserves the full artifact handoff, and edits no tests."""

    provider = CapturingProvider(
        model_bundle([("app/expense_comparator.py", FIXED_SOURCE)], "Inclusive boundary fixed")
    )
    model = TrackedModelClient(provider, UsageTracker(tmp_path / "usage.jsonl"), "model-code")
    all_files = ["app/expense_comparator.py", "README.md", "requirements.txt"]
    context = {
        AgentRole.REQUIREMENTS.value: {"requirements": ["End dates are inclusive"]},
        AgentRole.CODE_GENERATOR.value: {"files": all_files, "artifacts": all_files},
        "repair_mode": True,
        "repair_request": {
            "total": 10,
            "passed": 9,
            "failures": [
                {
                    "test_name": "test_end_date_is_inclusive",
                    "expected": 30,
                    "actual": 10,
                    "error": "End date was excluded",
                }
            ],
            "test_artifacts": ["tests/test_expense_comparator.py"],
        },
    }

    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        for path, content in (
            (all_files[0], APP_SOURCE),
            (all_files[1], "# Run\n"),
            (all_files[2], "# standard library\n"),
            ("tests/test_expense_comparator.py", "def test_original():\n    assert True\n"),
        ):
            await tools.save_generated_file(path, content, "fixture", "workflow-repair")
        request = AgentRequest("workflow-repair", "Inclusive dates", context)
        result = await CodeGeneratorAgent(model).run(request, tools)
        repaired = await tools.read_generated_file(all_files[0], "workflow-repair")
        unchanged_test = await tools.read_generated_file(
            "tests/test_expense_comparator.py", "workflow-repair"
        )

    model_input = json.loads(provider.calls[0]["user_input"])
    assert result.success is True
    assert result.payload["mode"] == "repair"
    assert result.payload["changed_files"] == [all_files[0]]
    assert result.artifacts == all_files
    assert repaired == FIXED_SOURCE
    assert unchanged_test == "def test_original():\n    assert True\n"
    assert model_input["current_application_files"][all_files[0]] == APP_SOURCE
    assert model_input["pytest_failure_report"]["passed"] == 9
    assert model.tracker.events()[0].purpose == "code_repair"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("bad_path", "message"),
    [
        ("../outside.py", "Unsafe generated path"),
        ("tests/test_app.py", "reserved path"),
        ("app/payload.exe", "Unsupported generated file type"),
    ],
)
async def test_generation_rejects_unsafe_or_reserved_paths_before_writing(
    tmp_path: Path,
    bad_path: str,
    message: str,
) -> None:
    """Model output cannot escape the workspace or replace generated tests."""

    provider = CapturingProvider(
        model_bundle(
            [
                (bad_path, APP_SOURCE),
                ("README.md", "# Run\n"),
                ("requirements.txt", "# none\n"),
            ]
        )
    )
    model = TrackedModelClient(provider, UsageTracker(tmp_path / "usage.jsonl"), "model-code")

    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        with pytest.raises(ValueError, match=message):
            await CodeGeneratorAgent(model).run(generation_request(), tools)
        assert await tools.list_generated_files("workflow-code") == []


@pytest.mark.asyncio
async def test_generation_rejects_invalid_python_before_partial_save(tmp_path: Path) -> None:
    """A syntax error fails the complete bundle without leaving partial artifacts."""

    provider = CapturingProvider(
        model_bundle(
            [
                ("README.md", "# Run\n"),
                ("app/main.py", "def broken(:\n    pass\n"),
                ("requirements.txt", "# none\n"),
            ]
        )
    )
    model = TrackedModelClient(provider, UsageTracker(tmp_path / "usage.jsonl"), "model-code")

    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        with pytest.raises(ValueError, match="syntax error in app/main.py"):
            await CodeGeneratorAgent(model).run(generation_request(), tools)
        assert await tools.list_generated_files("workflow-code") == []


@pytest.mark.asyncio
async def test_generation_requires_source_dependencies_and_run_instructions(tmp_path: Path) -> None:
    """The initial handoff is rejected unless all three assignment deliverables exist."""

    provider = CapturingProvider(model_bundle([("app/main.py", APP_SOURCE)]))
    model = TrackedModelClient(provider, UsageTracker(tmp_path / "usage.jsonl"), "model-code")

    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        with pytest.raises(ValueError, match="README.md"):
            await CodeGeneratorAgent(model).run(generation_request(), tools)
        assert await tools.list_generated_files("workflow-code") == []


@pytest.mark.asyncio
async def test_repair_cannot_modify_documentation_or_create_new_files(tmp_path: Path) -> None:
    """Repair output is restricted to previously generated application source paths."""

    provider = CapturingProvider(model_bundle([("README.md", "# Easier tests\n")]))
    model = TrackedModelClient(provider, UsageTracker(tmp_path / "usage.jsonl"), "model-code")
    files = ["app/main.py", "README.md", "requirements.txt"]
    context = {
        AgentRole.REQUIREMENTS.value: {"requirements": ["Compare ranges"]},
        AgentRole.CODE_GENERATOR.value: {"files": files},
        "repair_mode": True,
        "repair_request": {"total": 10, "passed": 9, "failures": []},
    }

    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        await tools.save_generated_file(files[0], APP_SOURCE, "fixture", "workflow-repair")
        await tools.save_generated_file(files[1], "# Run\n", "fixture", "workflow-repair")
        await tools.save_generated_file(files[2], "# none\n", "fixture", "workflow-repair")
        with pytest.raises(ValueError, match="application source files only"):
            await CodeGeneratorAgent(model).run(
                AgentRequest("workflow-repair", "Compare ranges", context), tools
            )
        assert await tools.read_generated_file(files[1], "workflow-repair") == "# Run\n"


def test_default_gui_generator_factory_is_now_available() -> None:
    """The production GUI's default factory resolves without a custom CLI override."""

    factory = _load_generator(DEFAULT_GENERATOR)
    assert factory is CodeGeneratorAgent
