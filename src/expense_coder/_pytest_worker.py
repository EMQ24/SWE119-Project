# Author: Kexin Chen | Student ID: 44411532
"""Collect test outcomes in the pytest subprocess started by the test runner."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from expense_coder.contracts import TestFailure, TestRunReport


def _json_value(value: Any) -> Any:
    """Keep JSON assertion values typed and summarize non-JSON values for the repair agent."""

    try:
        text = json.dumps(value, allow_nan=False)
        if len(text) <= 1000:
            return json.loads(text)
    except (TypeError, ValueError, RecursionError):
        pass
    return repr(value)[:1000]


class ReportCollector:
    """Record completed cases and real equality operands when pytest exposes them."""

    def __init__(self) -> None:
        """Track unique test cases, diagnostics, and the current assertion operands."""

        self.cases: dict[str, bool] = {}
        self.failures: dict[str, TestFailure] = {}
        self.comparison: tuple[Any, Any] | None = None

    def pytest_assertrepr_compare(self, op: str, left: Any, right: Any) -> None:
        """Capture `assert actual == expected` operands without changing pytest output."""

        self.comparison = (right, left) if op == "==" else None

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Account for call results as well as fixture failures and skipped tests."""

        comparison = self.comparison
        self.comparison = None
        if report.failed or report.skipped:
            self.cases[report.nodeid] = False
            expected, actual = comparison if report.failed and comparison else (None, None)
            detail = report.longreprtext[-2400:]
            if report.skipped:
                detail = f"Skipped: {detail}"
            previous = self.failures.get(report.nodeid)
            if previous is None:
                self.failures[report.nodeid] = TestFailure(
                    report.nodeid, _json_value(expected), _json_value(actual), detail,
                )
            elif report.failed and report.when == "teardown":
                previous.error += f"\n\nTeardown failure:\n{detail}"
        elif report.when == "call":
            self.cases[report.nodeid] = True

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        """Preserve collection errors without counting them as executed test cases."""

        if report.failed:
            self.failures[report.nodeid] = TestFailure(
                report.nodeid, error=report.longreprtext[-2400:],
            )

    def result(self) -> dict[str, Any]:
        """Serialize the observed test counts and diagnostics in the team contract."""

        return TestRunReport(
            total=len(self.cases), passed=sum(self.cases.values()),
            failures=list(self.failures.values()),
        ).to_dict()


def main() -> None:
    """Run pytest on the requested files without loading the project's pytest config."""

    report_path = Path(sys.argv[1])
    config = report_path.with_name("pytest.ini")
    config.write_text("[pytest]\n", encoding="utf-8")
    workspace = Path.cwd()
    sys.path.insert(0, str(workspace))
    collector = ReportCollector()
    exit_code = pytest.main([
        "-q", "--tb=short", "-p", "no:cacheprovider", "-c", str(config),
        f"--rootdir={workspace}", f"--confcutdir={workspace}", "--", *sys.argv[2:],
    ], plugins=[collector])
    if exit_code == pytest.ExitCode.NO_TESTS_COLLECTED and not collector.failures:
        collector.failures["pytest collection"] = TestFailure(
            "pytest collection", error="Pytest collected no runnable test cases from the selected files.",
        )
    report_path.write_text(json.dumps(collector.result(), allow_nan=False), encoding="utf-8")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
