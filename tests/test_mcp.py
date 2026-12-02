# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Integration tests proving that agents use real MCP tool calls."""

from __future__ import annotations

from pathlib import Path

import pytest

from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.mcp.server import create_mcp_server
from expense_coder.model_client import UsageTracker


@pytest.fixture
def mcp_server(tmp_path: Path):
    """Create an isolated in-memory MCP server for each integration test."""

    return create_mcp_server(
        tmp_path / "generated",
        tmp_path / "logs" / "handoffs.jsonl",
        tmp_path / "logs" / "mcp_calls.jsonl",
        tmp_path / "logs" / "model_usage.jsonl",
    )


@pytest.mark.asyncio
async def test_mcp_save_read_and_list(mcp_server) -> None:
    """File operations travel through the official MCP client/server boundary."""

    async with WorkspaceMCPClient(mcp_server) as client:
        await client.save_generated_file("app.py", "print('ok')\n", "code_generator")
        assert await client.read_generated_file("app.py") == "print('ok')\n"
        assert await client.list_generated_files() == ["app.py"]


@pytest.mark.asyncio
async def test_mcp_rejects_unsafe_path(mcp_server) -> None:
    """The MCP tool returns an error instead of allowing path traversal."""

    async with WorkspaceMCPClient(mcp_server) as client:
        with pytest.raises(RuntimeError, match="traversal"):
            await client.save_generated_file("../outside.py", "", "code_generator")


@pytest.mark.asyncio
async def test_mcp_records_and_reads_handoff(mcp_server) -> None:
    """A handoff is persisted and can be displayed by the future GUI."""

    async with WorkspaceMCPClient(mcp_server) as client:
        event = await client.record_handoff(
            "workflow-1",
            "requirements_analyst",
            "code_generator",
            "Requirements ready.",
            {"count": 6},
        )
        events = await client.get_handoffs("workflow-1")
        assert event["sender"] == "requirements_analyst"
        assert events[0]["payload"] == {"count": 6}


@pytest.mark.asyncio
async def test_mcp_validates_and_runs_python(mcp_server) -> None:
    """Validation and execution tools return structured results over MCP."""

    async with WorkspaceMCPClient(mcp_server) as client:
        await client.save_generated_file("main.py", "print(6 * 7)\n", "code_generator")
        assert (await client.validate_python("main.py"))["valid"] is True
        execution = await client.run_generated_python("main.py")
        assert execution["return_code"] == 0
        assert execution["stdout"] == "42\n"


@pytest.mark.asyncio
async def test_mcp_call_audit_records_real_tool_invocations(mcp_server) -> None:
    """The audit distinguishes protocol calls from semantic handoff records."""

    async with WorkspaceMCPClient(mcp_server) as client:
        await client.save_generated_file(
            "app.py",
            "print('ok')\n",
            "code_generator",
            workflow_id="workflow-1",
        )
        calls = await client.get_mcp_call_log("workflow-1")

    assert calls[0]["tool"] == "save_generated_file"
    assert calls[0]["agent_name"] == "code_generator"
    assert calls[0]["success"] is True


@pytest.mark.asyncio
async def test_mcp_usage_report_and_export_use_tracker_log(tmp_path: Path) -> None:
    """The MCP usage tools report persisted provider usage without sample numbers."""

    usage_log = tmp_path / "logs" / "model_usage.jsonl"
    UsageTracker(usage_log).record("model-real", "review", 77, True, "req-7")
    server = create_mcp_server(
        tmp_path / "generated",
        tmp_path / "logs" / "handoffs.jsonl",
        tmp_path / "logs" / "mcp_calls.jsonl",
        usage_log,
    )
    async with WorkspaceMCPClient(server) as client:
        assert await client.get_usage_report() == {
            "model-real": {"numApiCalls": 1, "totalTokens": 77}
        }
        result = await client.export_usage_report()
        exported = await client.read_generated_file("usage_report.json")

    assert result["usage"]["model-real"]["totalTokens"] == 77
    assert '"totalTokens": 77' in exported

