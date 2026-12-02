# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Unit tests for safe generated-workspace and handoff persistence behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from expense_coder.workspace import GeneratedWorkspace, HandoffStore, WorkspaceError


def test_write_and_read_text(tmp_path: Path) -> None:
    """A generated artifact can be written atomically and read unchanged."""

    workspace = GeneratedWorkspace(tmp_path / "generated")
    result = workspace.write_text("app/main.py", "print('hello')\n")
    assert result["path"] == "app/main.py"
    assert workspace.read_text("app/main.py") == "print('hello')\n"


def test_rejects_parent_directory_traversal(tmp_path: Path) -> None:
    """Agents cannot write outside the configured generated directory."""

    workspace = GeneratedWorkspace(tmp_path / "generated")
    with pytest.raises(WorkspaceError, match="traversal"):
        workspace.write_text("../secrets.txt", "unsafe")


def test_rejects_absolute_path(tmp_path: Path) -> None:
    """Absolute paths are rejected even when they point to a temporary file."""

    workspace = GeneratedWorkspace(tmp_path / "generated")
    with pytest.raises(WorkspaceError, match="relative path"):
        workspace.read_text(str(tmp_path / "outside.txt"))


def test_lists_nested_files_in_stable_order(tmp_path: Path) -> None:
    """Artifact inventory is sorted and always relative to the workspace."""

    workspace = GeneratedWorkspace(tmp_path / "generated")
    workspace.write_text("z.py", "")
    workspace.write_text("nested/a.py", "")
    assert workspace.list_files() == ["nested/a.py", "z.py"]


def test_validate_python_reports_success(tmp_path: Path) -> None:
    """Valid generated Python is accepted without being executed."""

    workspace = GeneratedWorkspace(tmp_path / "generated")
    workspace.write_text("valid.py", "answer = 42\n")
    assert workspace.validate_python("valid.py")["valid"] is True


def test_validate_python_reports_line_number(tmp_path: Path) -> None:
    """Invalid Python returns actionable syntax information for the reviewer."""

    workspace = GeneratedWorkspace(tmp_path / "generated")
    workspace.write_text("invalid.py", "def broken(:\n    pass\n")
    result = workspace.validate_python("invalid.py")
    assert result["valid"] is False
    assert result["line"] == 1


def test_run_python_captures_output(tmp_path: Path) -> None:
    """Bounded execution returns exit status, stdout, and stderr."""

    workspace = GeneratedWorkspace(tmp_path / "generated")
    workspace.write_text("main.py", "print('expense demo')\n")
    result = workspace.run_python("main.py")
    assert result["return_code"] == 0
    assert result["stdout"] == "expense demo\n"
    assert result["timed_out"] is False


def test_handoff_store_filters_by_workflow(tmp_path: Path) -> None:
    """The collaboration log can isolate the events for one GUI request."""

    store = HandoffStore(tmp_path / "logs" / "handoffs.jsonl")
    store.append({"workflow_id": "one", "summary": "first"})
    store.append({"workflow_id": "two", "summary": "second"})
    assert store.read_all("one") == [{"workflow_id": "one", "summary": "first"}]

