# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Safe file and execution services exposed through the MCP server."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any


class WorkspaceError(RuntimeError):
    """Raised when an agent requests an unsafe or invalid workspace action."""


class GeneratedWorkspace:
    """Restricts all agent file operations to one generated-output directory."""

    def __init__(self, root: Path) -> None:
        """Create the output directory and store its canonical absolute path."""

        self.root = root.expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, relative_path: str) -> Path:
        """Resolve a user path and reject traversal outside the workspace root."""

        if not relative_path or Path(relative_path).is_absolute():
            raise WorkspaceError("A non-empty relative path is required.")
        target = (self.root / relative_path).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise WorkspaceError("Path traversal outside generated workspace is forbidden.") from exc
        return target

    def write_text(self, relative_path: str, content: str) -> dict[str, Any]:
        """Atomically write UTF-8 text so interrupted writes cannot corrupt files."""

        target = self.resolve(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            delete=False,
        ) as stream:
            stream.write(content)
            temporary_name = stream.name
        os.replace(temporary_name, target)
        return {
            "path": target.relative_to(self.root).as_posix(),
            "bytes_written": len(content.encode("utf-8")),
        }

    def read_text(self, relative_path: str) -> str:
        """Read one UTF-8 artifact after verifying that it is a regular file."""

        target = self.resolve(relative_path)
        if not target.is_file():
            raise WorkspaceError(f"Generated artifact does not exist: {relative_path}")
        return target.read_text(encoding="utf-8")

    def list_files(self) -> list[str]:
        """List generated files using stable paths relative to the workspace."""

        return sorted(
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file()
        )

    def validate_python(self, relative_path: str) -> dict[str, Any]:
        """Parse a Python artifact without executing it and report syntax errors."""

        source = self.read_text(relative_path)
        try:
            ast.parse(source, filename=relative_path)
        except SyntaxError as exc:
            return {
                "valid": False,
                "path": relative_path,
                "line": exc.lineno,
                "offset": exc.offset,
                "error": exc.msg,
            }
        return {"valid": True, "path": relative_path, "error": None}

    def run_python(self, relative_path: str, timeout_seconds: int = 10) -> dict[str, Any]:
        """Run one generated Python file with a bounded timeout and captured output."""

        target = self.resolve(relative_path)
        if target.suffix != ".py" or not target.is_file():
            raise WorkspaceError("Only an existing generated .py file can be executed.")
        bounded_timeout = max(1, min(timeout_seconds, 30))
        try:
            completed = subprocess.run(
                [sys.executable, "-I", str(target)],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=bounded_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return {
                "path": relative_path,
                "return_code": None,
                "timed_out": True,
                "stdout": exc.stdout or "",
                "stderr": exc.stderr or "",
            }
        return {
            "path": relative_path,
            "return_code": completed.returncode,
            "timed_out": False,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        }


class HandoffStore:
    """Persists agent-to-agent collaboration events as append-only JSON lines."""

    def __init__(self, log_path: Path) -> None:
        """Create the parent directory and initialize a process-local write lock."""

        self.log_path = log_path.expanduser().resolve()
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        """Append one event without rewriting or fabricating prior events."""

        with self._lock, self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, sort_keys=True) + "\n")
        return event

    def read_all(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        """Read every event, optionally filtering to a single workflow ID."""

        if not self.log_path.exists():
            return []
        events = [
            json.loads(line)
            for line in self.log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if workflow_id is None:
            return events
        return [event for event in events if event.get("workflow_id") == workflow_id]


class MCPCallStore(HandoffStore):
    """Persists actual MCP tool invocations separately from semantic handoffs."""

