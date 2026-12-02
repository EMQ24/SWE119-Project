# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Tests that Fang's production agents use the shared tracked model client."""

from __future__ import annotations

from pathlib import Path

import pytest

from expense_coder.agents.requirements import RequirementsAgent
from expense_coder.agents.reviewer import ReviewerAgent
from expense_coder.contracts import AgentRequest
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.mcp.server import create_mcp_server
from expense_coder.model_client import ModelReply, TrackedModelClient, UsageTracker


class OneReplyProvider:
    """Returns one controlled provider response for an agent test."""

    def __init__(self, text: str, tokens: int) -> None:
        """Store the output text and provider-reported token count."""

        self.text = text
        self.tokens = tokens

    async def generate(self, model: str, instructions: str, user_input: str) -> ModelReply:
        """Return the response using the requested model name."""

        return ModelReply(self.text, model, self.tokens, "req-agent")


def isolated_server(tmp_path: Path):
    """Create a server with all evidence files inside one temporary directory."""

    return create_mcp_server(
        tmp_path / "generated",
        tmp_path / "logs" / "handoffs.jsonl",
        tmp_path / "logs" / "mcp_calls.jsonl",
        tmp_path / "logs" / "model_usage.jsonl",
    )


@pytest.mark.asyncio
async def test_requirements_agent_tracks_model_analysis(tmp_path: Path) -> None:
    """Model-backed requirement extraction records its real usage and artifact."""

    tracker = UsageTracker(tmp_path / "usage.jsonl")
    model = TrackedModelClient(
        OneReplyProvider(
            '{"requirements":["Record expenses","Categorize expenses",'
            '"Compare custom ranges","Show charts"]}',
            51,
        ),
        tracker,
        "model-requirements",
    )
    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        result = await RequirementsAgent(model).run(
            AgentRequest("workflow-1", "Expense Comparator"),
            tools,
        )
        saved = await tools.read_generated_file(
            "requirements/requirements.json",
            "workflow-1",
        )

    assert result.success is True
    assert "Compare custom ranges" in saved
    assert tracker.report()["model-requirements"] == {
        "numApiCalls": 1,
        "totalTokens": 51,
    }


@pytest.mark.asyncio
async def test_reviewer_tracks_model_review(tmp_path: Path) -> None:
    """A production review uses the shared client after deterministic checks."""

    tracker = UsageTracker(tmp_path / "usage.jsonl")
    model = TrackedModelClient(
        OneReplyProvider('{"approved":true,"issues":[]}', 29),
        tracker,
        "model-reviewer",
    )
    context = {
        "requirements_analyst": {"requirements": ["Compare periods"]},
        "test_generator": {
            "test_report": {
                "total": 10,
                "passed": 10,
                "failures": [],
                "test_artifacts": ["tests/test_app.py"],
            }
        },
    }
    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        await tools.save_generated_file(
            "app.py",
            "def total(values):\n    return sum(values)\n",
            "code_generator",
            "workflow-2",
        )
        await tools.save_generated_file(
            "tests/test_app.py",
            "def test_total():\n    assert True\n",
            "test_generator",
            "workflow-2",
        )
        result = await ReviewerAgent(model).run(
            AgentRequest("workflow-2", "Expense Comparator", context),
            tools,
        )

    assert result.success is True
    assert result.payload["model_review"] == {"approved": True, "issues": []}
    assert tracker.report()["model-reviewer"]["totalTokens"] == 29

