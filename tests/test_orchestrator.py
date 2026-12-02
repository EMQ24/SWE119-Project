# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Tests for workflow ordering, retries, one repair, retesting, and evidence."""

from __future__ import annotations

from pathlib import Path

import pytest

from expense_coder.agents.base import Agent
from expense_coder.agents.requirements import RequirementsAgent
from expense_coder.agents.reviewer import ReviewerAgent
from expense_coder.agents.simulated import (
    BUGGY_APP,
    SimulatedCodeGenerator,
    SimulatedTestGenerator,
)
from expense_coder.contracts import AgentRequest, AgentResult, AgentRole, WorkflowStatus
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.mcp.server import create_mcp_server
from expense_coder.orchestrator import WorkflowConfigurationError, WorkflowOrchestrator


class FlakyCodeGenerator(SimulatedCodeGenerator):
    """Generator that raises once to exercise infrastructure retry logic."""

    async def run(self, request: AgentRequest, tools: WorkspaceMCPClient) -> AgentResult:
        """Raise on the first call and generate successfully on the retry."""

        if self.calls == 0:
            self.calls += 1
            raise RuntimeError("temporary provider error")
        return await super().run(request, tools)


class AlwaysBuggyGenerator(Agent):
    """Generator that demonstrates failure after the one allowed repair."""

    role = AgentRole.CODE_GENERATOR

    def __init__(self) -> None:
        """Initialize the call counter used by the acceptance assertion."""

        self.calls = 0

    async def run(self, request: AgentRequest, tools: WorkspaceMCPClient) -> AgentResult:
        """Write the same end-date bug during generation and repair."""

        self.calls += 1
        path = "app/expense_comparator.py"
        await tools.save_generated_file(
            path,
            BUGGY_APP,
            self.role.value,
            workflow_id=request.workflow_id,
        )
        return AgentResult(
            role=self.role,
            success=True,
            message="Buggy application written.",
            artifacts=[path],
        )


def build_agents(
    code_generator: Agent | None = None,
    test_generator: Agent | None = None,
) -> dict[AgentRole, Agent]:
    """Construct a complete deterministic team for orchestrator tests."""

    return {
        AgentRole.REQUIREMENTS: RequirementsAgent(),
        AgentRole.CODE_GENERATOR: code_generator or SimulatedCodeGenerator(),
        AgentRole.TEST_GENERATOR: test_generator or SimulatedTestGenerator(),
        AgentRole.REVIEWER: ReviewerAgent(),
    }


def isolated_server(tmp_path: Path):
    """Bind every audit file to one test-specific temporary directory."""

    return create_mcp_server(
        tmp_path / "generated",
        tmp_path / "logs" / "handoffs.jsonl",
        tmp_path / "logs" / "mcp_calls.jsonl",
        tmp_path / "logs" / "model_usage.jsonl",
    )


@pytest.mark.asyncio
async def test_successful_workflow_records_handoffs_and_mcp_calls(tmp_path: Path) -> None:
    """A healthy run reaches the GUI with semantic and protocol evidence."""

    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        workflow = await WorkflowOrchestrator(build_agents(), tools).run(
            "Users can add expenses. Users can compare custom date ranges."
        )

    assert workflow.status is WorkflowStatus.SUCCEEDED
    assert [(event["sender"], event["recipient"]) for event in workflow.handoffs] == [
        ("gui", "requirements_analyst"),
        ("requirements_analyst", "code_generator"),
        ("code_generator", "test_generator"),
        ("test_generator", "reviewer"),
        ("reviewer", "gui"),
    ]
    assert any(call["tool"] == "save_generated_file" for call in workflow.mcp_calls)
    assert workflow.repair_attempted is False


@pytest.mark.asyncio
async def test_agent_exception_is_retried(tmp_path: Path) -> None:
    """A temporary model-provider failure triggers one visible retry."""

    flaky = FlakyCodeGenerator()
    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        workflow = await WorkflowOrchestrator(build_agents(flaky), tools).run(
            "Create an expense app."
        )

    assert workflow.status is WorkflowStatus.SUCCEEDED
    assert flaky.calls == 2
    assert any("Retrying agent" in event["summary"] for event in workflow.handoffs)


@pytest.mark.asyncio
async def test_failed_tests_trigger_one_repair_and_retest(tmp_path: Path) -> None:
    """The same tests run again after one application-only repair."""

    code = SimulatedCodeGenerator(introduce_end_date_bug=True)
    tests = SimulatedTestGenerator()
    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        workflow = await WorkflowOrchestrator(build_agents(code, tests), tools).run(
            "Date ranges must include their end dates."
        )

    assert workflow.status is WorkflowStatus.SUCCEEDED
    assert workflow.repair_attempted is True
    assert code.calls == 2
    assert tests.calls == 2
    assert len(workflow.stage_history[AgentRole.CODE_GENERATOR.value]) == 2
    assert len(workflow.stage_history[AgentRole.TEST_GENERATOR.value]) == 2
    test_history = workflow.stage_history[AgentRole.TEST_GENERATOR.value]
    assert test_history[0].payload["test_report"]["passed"] == 9
    assert test_history[1].payload["test_report"]["passed"] == 10
    assert test_history[1].payload["reused_existing_tests"] is True


@pytest.mark.asyncio
async def test_workflow_stops_after_one_unsuccessful_repair(tmp_path: Path) -> None:
    """A persistent app bug is reported after exactly one repair and retest."""

    code = AlwaysBuggyGenerator()
    tests = SimulatedTestGenerator()
    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        workflow = await WorkflowOrchestrator(build_agents(code, tests), tools).run(
            "Date ranges must include their end dates."
        )

    assert workflow.status is WorkflowStatus.FAILED
    assert workflow.repair_attempted is True
    assert code.calls == 2
    assert tests.calls == 2
    assert "Review found blocking issues" in (workflow.error or "")


@pytest.mark.asyncio
async def test_empty_requirements_fail_cleanly(tmp_path: Path) -> None:
    """Invalid GUI input stops safely and reports the reason back to the GUI."""

    async with WorkspaceMCPClient(isolated_server(tmp_path)) as tools:
        workflow = await WorkflowOrchestrator(build_agents(), tools).run("   ")

    assert workflow.status is WorkflowStatus.FAILED
    assert "No usable requirements" in (workflow.error or "")
    assert workflow.handoffs[-1]["recipient"] == "gui"


def test_missing_agent_configuration_is_rejected() -> None:
    """The orchestrator refuses to start with an incomplete agent team."""

    with pytest.raises(WorkflowConfigurationError, match="Missing required agents"):
        WorkflowOrchestrator({}, tools=None)  # type: ignore[arg-type]

