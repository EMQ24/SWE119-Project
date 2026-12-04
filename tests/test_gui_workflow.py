# Author: Kexin Chen | Student ID: 44411532
"""Verify the browser's API can run a workflow and retrieve its evidence."""

from pathlib import Path
from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from expense_coder.gui import create_app


def test_preview_api_exposes_the_workflow_and_artifacts(tmp_path: Path) -> None:
    """Preview responds with real handoffs and does not make model calls."""

    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        example = client.get("/api/config").json()
        assert example["preview"] is True
        assert client.post("/api/runs", json={"requirements": "  "}).status_code == 422

        start = client.post("/api/runs", json={"requirements": example["example"]})
        assert start.status_code == 202
        run_id = start.json()["run_id"]
        # A new browser page can reattach by querying the same run ID.
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        data = response.json()

    assert data["state"] == "finished"
    assert data["requirements"] == example["example"]
    assert data["preview"] is True
    result = data["result"]
    assert result["status"] == "succeeded"
    assert result["usage_report"] == {}
    assert result["handoffs"][0]["sender"] == "gui"
    assert any(call["tool"] == "save_generated_file" for call in result["mcp_calls"])
    assert any(file["path"] == "app/expense_comparator.py" for file in data["artifacts"])
    assert Path(data["workspace"]) == tmp_path / run_id / "generated"


def test_gui_rejects_invalid_unicode_before_creating_a_run(tmp_path: Path) -> None:
    """An unpaired JSON surrogate cannot be stored in the workflow's UTF-8 artifacts."""

    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        response = client.post(
            "/api/runs", content=r'{"requirements":"Expense Comparator \uD800"}',
            headers={"Content-Type": "application/json"},
        )
    assert response.status_code == 422
    assert "invalid Unicode" in response.json()["error"]
    assert list(tmp_path.iterdir()) == []


def test_preview_can_rehearse_the_repair_path(tmp_path: Path) -> None:
    """Expose a simulated repair and retest in the GUI without spending model tokens."""

    with TestClient(create_app(tmp_path, preview_repair=True), base_url="http://localhost") as client:
        run_id = client.post("/api/runs", json={"requirements": "Compare expenses."}).json()["run_id"]
        data = client.get(f"/api/runs/{run_id}").json()

    result = data["result"]
    assert data["preview"] is True
    assert result["status"] == "succeeded"
    assert result["repair_attempted"] is True
    assert result["usage_report"] == {}
    first, retest = result["stage_history"]["test_generator"]
    assert first["payload"]["test_report"]["passed"] == 9
    assert retest["payload"]["test_report"]["passed"] == 10
    assert retest["payload"]["reused_existing_tests"] is True


@pytest.mark.parametrize("snapshot", ['{"result":', '{"requirements":"restored"}'])
def test_unreadable_run_snapshot_returns_a_recovery_message(tmp_path: Path, snapshot: str) -> None:
    """Report a saved result problem without affecting new workflows."""

    run_id = uuid4()
    run_path = tmp_path / str(run_id)
    run_path.mkdir()
    (run_path / "result.json").write_text(snapshot, encoding="utf-8")
    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 409
        assert response.headers["Cache-Control"] == "no-store"
        assert "Start a new run" in response.json()["error"]
        assert client.get("/api/config").status_code == 200
