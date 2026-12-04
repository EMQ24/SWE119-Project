# Original test runner: Kexin Chen | Student ID: 44411532
# Headless chart test fix: Stella Jiang, Student ID: 83089982
"""Run generated pytest files and return a report from the actual test outcomes."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from expense_coder.contracts import TestFailure, TestRunReport
from expense_coder.workspace import GeneratedWorkspace, WorkspaceError


SUITE_PATH = "tests/test_expense_comparator.py"
MIN_TESTS = 10
DEFAULT_TIMEOUT_SECONDS = 30
MAX_TIMEOUT_SECONDS = 60


def run_generated_tests(
    workspace: GeneratedWorkspace,
    test_paths: list[str],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Run only the specified workspace files in a fresh Python process."""

    if not test_paths:
        raise WorkspaceError("Select at least one generated test file.")
    paths: list[str] = []
    for path in test_paths:
        target = workspace.resolve(path)
        if target.suffix != ".py" or not target.is_file():
            raise WorkspaceError(f"Expected an existing generated Python test file: {path}")
        relative_path = target.relative_to(workspace.root).as_posix()
        if relative_path not in paths:
            paths.append(relative_path)

    with TemporaryDirectory(prefix="expense-coder-tests-") as scratch:
        temp = Path(scratch)
        report_path = temp / "report.json"
        log_path = temp / "pytest.log"
        command = [
            sys.executable, "-I", "-B", "-m", "expense_coder._pytest_worker",
            str(report_path), *paths,
        ]
        # Give generated tests an isolated home and do not pass provider credentials.
        env = {
            name: os.environ[name]
            for name in ("PATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL")
            if name in os.environ
        }
        env.update({
            "HOME": scratch, "USERPROFILE": scratch, "TMPDIR": scratch,
            "TEMP": scratch, "TMP": scratch, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            # Render generated charts without waiting for a user to close a window.
            "MPLBACKEND": "Agg",
        })
        with log_path.open("wb") as log:
            try:
                process = subprocess.run(
                    command, cwd=workspace.root, env=env, stdout=log,
                    stderr=subprocess.STDOUT, timeout=max(1, min(timeout_seconds, MAX_TIMEOUT_SECONDS)),
                    check=False,
                )
                exit_code = process.returncode
                error = None
            except subprocess.TimeoutExpired:
                exit_code = None
                error = "The generated test run timed out."
            except OSError as exc:
                exit_code = None
                error = f"Could not start pytest: {exc}"
        with log_path.open("rb") as log:
            log.seek(max(0, log_path.stat().st_size - 8000))
            output = log.read().decode("utf-8", errors="replace")

        if error is None:
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                error = f"Pytest exited with status {exit_code} before reporting test results."
        if error is not None:
            report = TestRunReport(0, 0, [TestFailure("pytest", error=error)]).to_dict()

    report["test_artifacts"] = paths
    return {"test_report": report, "return_code": exit_code, "output": output}


def main() -> None:
    """Run all tests for the chosen generated workspace and print their JSON report."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path("generated"))
    parser.add_argument(
        "--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, metavar="SECONDS",
        help=f"Stop pytest after 1–{MAX_TIMEOUT_SECONDS} seconds (default: %(default)s).",
    )
    parser.add_argument("test_paths", nargs="*", default=[SUITE_PATH])
    args = parser.parse_args()
    if not 1 <= args.timeout <= MAX_TIMEOUT_SECONDS:
        parser.error(f"--timeout must be between 1 and {MAX_TIMEOUT_SECONDS} seconds.")
    try:
        outcome = run_generated_tests(GeneratedWorkspace(args.workspace), args.test_paths, args.timeout)
    except WorkspaceError as exc:
        parser.error(str(exc))
    serialized = TestRunReport.from_payload(outcome)
    print(json.dumps(outcome, indent=2, ensure_ascii=False))
    passed = (
        outcome["return_code"] == 0 and serialized is not None
        and serialized.passed_all and serialized.total >= MIN_TESTS
    )
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
