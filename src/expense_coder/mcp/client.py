# Author: Fang Qu | Student ID: 84458442
"""Small typed wrapper around the official MCP v2 Client."""

from __future__ import annotations

import json
from typing import Any

from mcp import Client


class WorkspaceMCPClient:
    """Gives agents named methods while preserving real MCP tool calls underneath."""

    def __init__(self, target: Any) -> None:
        """Store an MCP server, URL, or stdio target accepted by the SDK Client."""

        self._client_context = Client(target)
        self._client: Client | None = None

    async def __aenter__(self) -> WorkspaceMCPClient:
        """Connect and negotiate the MCP protocol before agents run."""

        self._client = await self._client_context.__aenter__()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        """Close the MCP transport even when an agent raises an exception."""

        await self._client_context.__aexit__(exc_type, exc, traceback)
        self._client = None

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Call an MCP tool and convert its typed response to plain Python data."""

        if self._client is None:
            raise RuntimeError("WorkspaceMCPClient must be used inside 'async with'.")
        result = await self._client.call_tool(name, arguments)
        if result.is_error:
            message = self._text_from_content(result.content) or f"MCP tool failed: {name}"
            raise RuntimeError(message)
        if isinstance(result.structured_content, dict):
            return result.structured_content
        text = self._text_from_content(result.content)
        if not text:
            return {}
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError:
            return {"text": text}
        return decoded if isinstance(decoded, dict) else {"value": decoded}

    @staticmethod
    def _text_from_content(content: list[Any]) -> str:
        """Join text content blocks while ignoring non-text media blocks."""

        return "\n".join(
            block.text
            for block in content
            if getattr(block, "type", None) == "text" and hasattr(block, "text")
        )

    async def save_generated_file(
        self,
        relative_path: str,
        content: str,
        agent_name: str,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Save an artifact through MCP rather than writing directly from an agent."""

        return await self.call_tool(
            "save_generated_file",
            {
                "relative_path": relative_path,
                "content": content,
                "agent_name": agent_name,
                "workflow_id": workflow_id,
            },
        )

    async def read_generated_file(
        self,
        relative_path: str,
        workflow_id: str | None = None,
    ) -> str:
        """Read an artifact through the MCP workspace service."""

        response = await self.call_tool(
            "read_generated_file",
            {"relative_path": relative_path, "workflow_id": workflow_id},
        )
        return str(response["content"])

    async def list_generated_files(self, workflow_id: str | None = None) -> list[str]:
        """List artifact paths produced by all agents."""

        response = await self.call_tool("list_generated_files", {"workflow_id": workflow_id})
        return [str(path) for path in response.get("files", [])]

    async def validate_python(
        self,
        relative_path: str,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Request syntax validation from the MCP server."""

        return await self.call_tool(
            "validate_python",
            {"relative_path": relative_path, "workflow_id": workflow_id},
        )

    async def run_generated_python(
        self,
        relative_path: str,
        timeout_seconds: int = 10,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Request bounded execution from the MCP server."""

        return await self.call_tool(
            "run_generated_python",
            {
                "relative_path": relative_path,
                "timeout_seconds": timeout_seconds,
                "workflow_id": workflow_id,
            },
        )

    # Kexin Chen (Student ID: 44411532): MCP client adapter for the generated pytest suite.
    async def run_generated_tests(
        self,
        test_paths: list[str],
        timeout_seconds: int = 30,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """Run the named test artifacts on the MCP server and retrieve their report."""

        return await self.call_tool(
            "run_generated_tests",
            {
                "test_paths": test_paths,
                "timeout_seconds": timeout_seconds,
                "workflow_id": workflow_id,
            },
        )

    async def record_handoff(
        self,
        workflow_id: str,
        sender: str,
        recipient: str,
        summary: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record an agent collaboration event through the MCP server."""

        return await self.call_tool(
            "record_handoff",
            {
                "workflow_id": workflow_id,
                "sender": sender,
                "recipient": recipient,
                "summary": summary,
                "payload": payload or {},
            },
        )

    async def get_handoffs(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        """Retrieve handoff history for GUI display and demonstration."""

        response = await self.call_tool("get_handoffs", {"workflow_id": workflow_id})
        return list(response.get("events", []))

    async def get_mcp_call_log(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        """Retrieve real MCP invocation evidence for GUI and demo display."""

        response = await self.call_tool("get_mcp_call_log", {"workflow_id": workflow_id})
        return list(response.get("calls", []))

    async def get_usage_report(self) -> dict[str, dict[str, int]]:
        """Return model call and token totals aggregated by actual model name."""

        response = await self.call_tool("get_usage_report", {})
        return dict(response.get("usage", {}))

    async def export_usage_report(
        self,
        relative_path: str = "usage_report.json",
    ) -> dict[str, Any]:
        """Write the current model usage report to a generated JSON artifact."""

        return await self.call_tool("export_usage_report", {"relative_path": relative_path})

