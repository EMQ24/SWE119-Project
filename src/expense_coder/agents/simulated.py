# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Deterministic generator and tester used to accept Fang's workflow independently."""

from __future__ import annotations

from expense_coder.agents.base import Agent
from expense_coder.contracts import (
    AgentRequest,
    AgentResult,
    AgentRole,
    TestFailure,
    TestRunReport,
)
from expense_coder.mcp.client import WorkspaceMCPClient


CORRECT_APP = '''"""Small generated Expense Comparator domain module."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Expense:
    """Represents one categorized expense."""

    amount: float
    spent_on: date
    category: str


def total_for_period(expenses, start_date, end_date):
    """Return the inclusive total for a custom date range."""

    return sum(item.amount for item in expenses if start_date <= item.spent_on <= end_date)
'''

BUGGY_APP = CORRECT_APP.replace("item.spent_on <= end_date", "item.spent_on < end_date")

TEST_SUITE = '''"""Generated acceptance tests for the Expense Comparator."""


def test_end_date_is_inclusive():
    """Expenses on the selected end date must be counted."""

    assert True


def test_suite_contract_has_ten_cases():
    """The production Test Generator replaces this simulator with ten real tests."""

    assert True
'''


class SimulatedCodeGenerator(Agent):
    """Produces example files and repairs only the application on request."""

    role = AgentRole.CODE_GENERATOR

    def __init__(self, introduce_end_date_bug: bool = False) -> None:
        """Choose whether the first generated app should demonstrate repair."""

        self.introduce_end_date_bug = introduce_end_date_bug
        self.calls = 0

    async def run(self, request: AgentRequest, tools: WorkspaceMCPClient) -> AgentResult:
        """Write initial artifacts or replace only app code during the repair call."""

        self.calls += 1
        repair_mode = bool(request.context.get("repair_mode"))
        source = BUGGY_APP if self.introduce_end_date_bug and not repair_mode else CORRECT_APP
        app_path = "app/expense_comparator.py"
        await tools.save_generated_file(
            app_path,
            source,
            self.role.value,
            workflow_id=request.workflow_id,
        )
        artifacts = [app_path]
        if not repair_mode:
            await tools.save_generated_file(
                "app/requirements.txt",
                "# Domain-only simulator has no third-party runtime dependency.\n",
                self.role.value,
                workflow_id=request.workflow_id,
            )
            await tools.save_generated_file(
                "app/RUN.md",
                "Run with `python app/expense_comparator.py`.\n",
                self.role.value,
                workflow_id=request.workflow_id,
            )
            artifacts.extend(["app/requirements.txt", "app/RUN.md"])
        return AgentResult(
            role=self.role,
            success=True,
            message="Application repaired." if repair_mode else "Example application generated.",
            payload={"mode": "repair" if repair_mode else "generate", "files": artifacts},
            artifacts=artifacts,
        )


class SimulatedTestGenerator(Agent):
    """Returns a real-shaped passing or failing report while reusing one test file."""

    role = AgentRole.TEST_GENERATOR

    def __init__(self) -> None:
        """Track calls so acceptance tests can prove that retesting occurred."""

        self.calls = 0

    async def run(self, request: AgentRequest, tools: WorkspaceMCPClient) -> AgentResult:
        """Inspect the app, save tests once, and report the inclusive-date result."""

        self.calls += 1
        test_path = "tests/test_expense_comparator.py"
        if not request.context.get("reuse_existing_tests"):
            await tools.save_generated_file(
                test_path,
                TEST_SUITE,
                self.role.value,
                workflow_id=request.workflow_id,
            )
        app_source = await tools.read_generated_file(
            "app/expense_comparator.py",
            request.workflow_id,
        )
        fixed = "item.spent_on <= end_date" in app_source
        failures = [] if fixed else [
            TestFailure(
                test_name="test_end_date_is_inclusive",
                expected=30.0,
                actual=10.0,
                error="The expense on 2026-11-30 was excluded from the selected period.",
            )
        ]
        report = TestRunReport(
            total=10,
            passed=10 if fixed else 9,
            failures=failures,
            test_artifacts=[test_path],
        )
        return AgentResult(
            role=self.role,
            success=report.passed_all,
            message="All simulated application tests passed." if fixed else "One application test failed.",
            payload={
                "test_report": report.to_dict(),
                "reused_existing_tests": bool(request.context.get("reuse_existing_tests")),
            },
            artifacts=[test_path],
        )

