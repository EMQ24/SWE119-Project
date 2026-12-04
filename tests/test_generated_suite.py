# Author: Kexin Chen | Student ID: 44411532
"""Exercise the real generated-test subprocess, MCP handoff, and same-suite retest."""

import json
from pathlib import Path

import pytest

from expense_coder.agents.requirements import RequirementsAgent
from expense_coder.agents.reviewer import ReviewerAgent
from expense_coder.agents.simulated import SimulatedCodeGenerator
from expense_coder.agents.test_generator import TestGeneratorAgent as GeneratedTestsAgent
from expense_coder.agents.test_generator import _app_paths
from expense_coder.contracts import AgentRequest, AgentRole, WorkflowStatus
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.mcp.server import create_mcp_server
from expense_coder.model_client import ModelReply, TrackedModelClient, UsageTracker
from expense_coder.orchestrator import WorkflowOrchestrator
from expense_coder.simulation import DEFAULT_REQUIREMENTS
from expense_coder.test_runner import SUITE_PATH, run_generated_tests
from expense_coder.workspace import GeneratedWorkspace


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


def test_application_paths_include_files_omitted_from_the_generator_payload() -> None:
    """A partial launch manifest must not hide the generated application modules."""

    assert _app_paths(
        {"files": ["app/RUN.md"], "artifacts": ["app/requirements.txt"]},
        ["requirements/requirements.json", "app/main.py", "app/RUN.md", SUITE_PATH],
    ) == ["app/RUN.md", "app/requirements.txt", "app/main.py"]


def test_runner_explains_an_empty_suite(tmp_path: Path) -> None:
    """Return a useful collection diagnostic when the generated file defines no tests."""

    workspace = GeneratedWorkspace(tmp_path)
    workspace.write_text(SUITE_PATH, "# Empty generated test module\n")
    outcome = run_generated_tests(workspace, [SUITE_PATH])
    assert outcome["return_code"] == pytest.ExitCode.NO_TESTS_COLLECTED
    assert outcome["test_report"]["total"] == 0
    assert "no runnable test cases" in outcome["test_report"]["failures"][0]["error"]


def test_runner_preserves_assertion_and_cleanup_failures(tmp_path: Path) -> None:
    """Keep both failure phases in the report while counting the test only once."""

    workspace = GeneratedWorkspace(tmp_path)
    workspace.write_text(SUITE_PATH, '''import pytest


@pytest.fixture
def expense_store():
    """Simulate a store that fails when closed."""
    yield 10
    raise RuntimeError("Could not close the expense store")


def test_total(expense_store):
    """Compare the observed amount to the expected amount."""
    assert expense_store == 30
''')
    report = run_generated_tests(workspace, [SUITE_PATH])["test_report"]
    assert (report["total"], report["passed"]) == (1, 0)
    failure, = report["failures"]
    assert (failure["expected"], failure["actual"]) == (30, 10)
    assert "Teardown failure" in failure["error"]
    assert "Could not close the expense store" in failure["error"]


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


async def test_retest_rejects_changed_test_contents(tmp_path: Path) -> None:
    """Keep the original acceptance criteria even if repair changes a test artifact."""

    usage_log = tmp_path / "usage.jsonl"
    server = create_mcp_server(
        tmp_path / "generated", tmp_path / "handoffs.jsonl", tmp_path / "mcp.jsonl", usage_log,
    )
    tracker = UsageTracker(usage_log)
    test_agent = GeneratedTestsAgent(TrackedModelClient(SuiteProvider(TEST_MODULE), tracker, "test-model"))
    request = AgentRequest(workflow_id="changed-suite", raw_requirements=DEFAULT_REQUIREMENTS)
    async with WorkspaceMCPClient(server) as tools:
        code = await SimulatedCodeGenerator(introduce_end_date_bug=True).run(request, tools)
        request.context[AgentRole.CODE_GENERATOR.value] = code.payload
        first = await test_agent.run(request, tools)
        assert not first.success

        await tools.save_generated_file(
            SUITE_PATH, "# Modified during repair\n" + TEST_MODULE,
            AgentRole.CODE_GENERATOR.value, workflow_id=request.workflow_id,
        )
        request.context.update({
            "reuse_existing_tests": True,
            AgentRole.TEST_GENERATOR.value: first.payload,
        })
        with pytest.raises(ValueError, match="original test suite"):
            await test_agent.run(request, tools)
        calls = await tools.get_mcp_call_log(request.workflow_id)

    assert sum(call["tool"] == "run_generated_tests" for call in calls) == 1
    assert tracker.report()["test-model"]["numApiCalls"] == 1
