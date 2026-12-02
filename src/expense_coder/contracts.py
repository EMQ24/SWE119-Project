# Author: Fang Qu | Student ID: 84458442 - replace before submission.
"""Shared data contracts used by agents, the orchestrator, and the GUI."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4


class AgentRole(StrEnum):
    """Names the responsibility of each agent in the collaboration pipeline."""

    REQUIREMENTS = "requirements_analyst"
    CODE_GENERATOR = "code_generator"
    TEST_GENERATOR = "test_generator"
    REVIEWER = "reviewer"


class WorkflowStatus(StrEnum):
    """Represents the current or final state of a generation workflow."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(slots=True)
class AgentRequest:
    """Contains the user request and accumulated outputs supplied to one agent."""

    workflow_id: str
    raw_requirements: str
    context: dict[str, Any] = field(default_factory=dict)
    attempt: int = 1


@dataclass(slots=True)
class AgentResult:
    """Provides a consistent success/failure response from every agent."""

    role: AgentRole
    success: bool
    message: str
    payload: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TestFailure:
    """Describes one generated application test failure for the repair agent."""

    test_name: str
    expected: Any = None
    actual: Any = None
    error: str = ""


@dataclass(slots=True)
class TestRunReport:
    """Defines the shared test-result contract supplied by Kexin's test agent."""

    total: int
    passed: int
    failures: list[TestFailure] = field(default_factory=list)
    test_artifacts: list[str] = field(default_factory=list)

    @property
    def passed_all(self) -> bool:
        """Return true only when at least one test ran and every test passed."""

        return self.total > 0 and self.passed == self.total and not self.failures

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> TestRunReport | None:
        """Parse the agreed `test_report` payload without guessing missing values."""

        raw_report = payload.get("test_report")
        if not isinstance(raw_report, dict):
            return None
        raw_failures = raw_report.get("failures", [])
        failures = [
            failure if isinstance(failure, TestFailure) else TestFailure(**failure)
            for failure in raw_failures
        ]
        return cls(
            total=int(raw_report.get("total", 0)),
            passed=int(raw_report.get("passed", 0)),
            failures=failures,
            test_artifacts=[str(path) for path in raw_report.get("test_artifacts", [])],
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize the report for handoffs, the GUI, and the final result JSON."""

        return {
            "total": self.total,
            "passed": self.passed,
            "failures": [asdict(failure) for failure in self.failures],
            "test_artifacts": list(self.test_artifacts),
        }


@dataclass(slots=True)
class HandoffEvent:
    """Records one visible collaboration event between two agents."""

    workflow_id: str
    sender: str
    recipient: str
    summary: str
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        """Convert the event into JSON-serializable data for the MCP log."""

        return asdict(self)


@dataclass(slots=True)
class WorkflowResult:
    """Summarizes all agent results returned to the GUI after orchestration."""

    workflow_id: str = field(default_factory=lambda: str(uuid4()))
    status: WorkflowStatus = WorkflowStatus.PENDING
    stage_results: dict[str, AgentResult] = field(default_factory=dict)
    stage_history: dict[str, list[AgentResult]] = field(default_factory=dict)
    repair_attempted: bool = False
    usage_report: dict[str, dict[str, int]] = field(default_factory=dict)
    handoffs: list[dict[str, Any]] = field(default_factory=list)
    mcp_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert nested dataclasses and enums to a GUI-friendly dictionary."""

        return {
            "workflow_id": self.workflow_id,
            "status": self.status.value,
            "stage_results": {
                role: {
                    **asdict(result),
                    "role": result.role.value,
                }
                for role, result in self.stage_results.items()
            },
            "stage_history": {
                role: [
                    {
                        **asdict(result),
                        "role": result.role.value,
                    }
                    for result in results
                ]
                for role, results in self.stage_history.items()
            },
            "repair_attempted": self.repair_attempted,
            "usage_report": self.usage_report,
            "handoffs": self.handoffs,
            "mcp_calls": self.mcp_calls,
            "error": self.error,
        }

