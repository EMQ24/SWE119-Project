"""Exercise the real generated-test subprocess, MCP handoff, and same-suite retest."""

import json
from pathlib import Path

import pytest

from expense_coder.agents.requirements import RequirementsAgent
from expense_coder.agents.reviewer import ReviewerAgent
from expense_coder.agents.simulated import SimulatedCodeGenerator
from expense_coder.agents.test_generator import TestGeneratorAgent as GeneratedTestsAgent
from expense_coder.contracts import AgentRole, WorkflowStatus
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.mcp.server import create_mcp_server
from expense_coder.model_client import ModelReply, TrackedModelClient, UsageTracker
from expense_coder.orchestrator import WorkflowOrchestrator
from expense_coder.simulation import DEFAULT_REQUIREMENTS
from expense_coder.test_runner import SUITE_PATH


TEST_MODULE = """from datetime import date

import pytest

from app.expense_comparator import Expense, total_for_period


@pytest.mark.parametrize(('start', 'end', 'expected'), [
    (1, 30, 30), (1, 29, 10), (1, 1, 10), (2, 30, 20), (30, 30, 20),
    (2, 29, 0), (5, 20, 0), (29, 29, 0), (1, 15, 10), (15, 30, 20),
])
def test_custom_range(start, end, expected):
    \"\"\"Check the total for each independently specified date range.\"\"\"
    expenses = [Expense(10, date(2026, 11, 1), 'groceries'),
                Expense(20, date(2026, 11, 30), 'groceries')]
    actual = total_for_period(expenses, date(2026, 11, start), date(2026, 11, end))
    assert actual == expected
"""


class SuiteProvider:
    """Supply deterministic model output to exercise execution without provider credentials."""

    def __init__(self, source: str) -> None:
        """Store the model response for this infrastructure test."""

        self.source = source

    async def generate(self, model: str, instructions: str, user_input: str) -> ModelReply:
        """Verify the real app source is included and return the test fixture."""

        assert "app/expense_comparator.py" in json.loads(user_input)["application_files"]
        return ModelReply(json.dumps({"source": self.source}), model, total_tokens=75)


@pytest.mark.parametrize("source,expected_status", [
    (TEST_MODULE, WorkflowStatus.SUCCEEDED),
    ("def invalid_python(:", WorkflowStatus.FAILED),
])
async def test_generated_tests_with_repair(
    tmp_path: Path, source: str, expected_status: WorkflowStatus,
) -> None:
    """Run pytest through MCP and repair only when the run found application failures."""

    usage_log = tmp_path / "usage.jsonl"
    server = create_mcp_server(
        tmp_path / "generated", tmp_path / "handoffs.jsonl", tmp_path / "mcp.jsonl", usage_log,
    )
    tracker = UsageTracker(usage_log)
    test_agent = GeneratedTestsAgent(TrackedModelClient(SuiteProvider(source), tracker, "test-model"))
    code_agent = SimulatedCodeGenerator(introduce_end_date_bug=True)
    agents = {
        AgentRole.REQUIREMENTS: RequirementsAgent(),
        AgentRole.CODE_GENERATOR: code_agent,
        AgentRole.TEST_GENERATOR: test_agent,
        AgentRole.REVIEWER: ReviewerAgent(),
    }
    async with WorkspaceMCPClient(server) as tools:
        result = await WorkflowOrchestrator(agents, tools).run(DEFAULT_REQUIREMENTS)
        with pytest.raises(RuntimeError, match="traversal"):
            await tools.run_generated_tests(["../outside.py"], workflow_id=result.workflow_id)

    assert result.status == expected_status
    history = result.stage_history[AgentRole.TEST_GENERATOR.value]
    assert history[0].artifacts == [SUITE_PATH]
    assert result.usage_report == {"test-model": {"numApiCalls": 1, "totalTokens": 75}}
    assert (tmp_path / "generated" / SUITE_PATH).read_text() == source.rstrip() + "\n"
    executed = [call for call in result.mcp_calls if call["tool"] == "run_generated_tests"]

    initial_report = history[0].payload["test_report"]
    if expected_status is WorkflowStatus.FAILED:
        assert not result.repair_attempted
        assert code_agent.calls == len(history) == len(executed) == 1
        assert initial_report["total"] == 0
        assert "SyntaxError" in initial_report["failures"][0]["error"]
        return

    assert result.repair_attempted
    assert code_agent.calls == len(history) == len(executed) == 2
    assert initial_report["total"] == 10
    first_error = initial_report["failures"][0]
    assert (first_error["expected"], first_error["actual"]) == (30, 10)
    assert history[1].payload["reused_existing_tests"] is True
    assert history[1].payload["test_report"]["passed"] == 10
