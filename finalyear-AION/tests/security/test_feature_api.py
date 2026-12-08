"""End-to-end API tests for the new features (temporary fake home, isolated DB)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app, services
from backend.security.session import SESSION_TOKEN

ORIGIN = "http://127.0.0.1:5173"


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
def auth() -> dict[str, str]:
    return {"X-AION-Token": SESSION_TOKEN, "Origin": ORIGIN}


def _old(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    stamp = time.time() - 3600
    os.utime(path, (stamp, stamp))
    return path


def _grant(client, auth, capability, scope):
    r = client.post("/api/permissions/grant", headers=auth,
                    json={"capability": capability, "scopes": [str(scope)], "persistent": False, "ttl_minutes": 10})
    assert r.status_code == 200, r.text


def _run(client, auth, goal, confirm=False):
    plan = client.post("/api/workflow/plan", headers=auth, json={"goal": goal})
    assert plan.status_code == 200, plan.text
    body = plan.json()
    if body.get("intent") != "workflow":
        return body, None
    client.post("/api/workflow/approve", headers=auth, json={"workflow_id": body["workflow_id"], "approved": True})
    result = client.post("/api/workflow/execute", headers=auth,
                         json={"workflow_id": body["workflow_id"], "approved": True, "confirm_high_risk": confirm})
    assert result.status_code == 200, result.text
    return body, result.json()


def test_tool_requires_permission_then_runs_and_can_be_undone(client, auth, fake_home):
    downloads = fake_home / "Downloads"
    for name in ("a.pdf", "b.png"):
        _old(downloads / name)
    req = {"action": "organize_directory", "parameters": {"directory": str(downloads)}}
    denied = client.post("/api/tools/run", headers=auth, json=req)
    assert denied.status_code == 403
    assert denied.json()["detail"]["missing_permissions"][0]["capability"] == "file_access"
    _grant(client, auth, "file_access", downloads)
    ok = client.post("/api/tools/run", headers=auth, json=req)
    assert ok.status_code == 200, ok.text
    assert (downloads / "Documents" / "a.pdf").exists()
    undo_id = ok.json()["undo_workflow_id"]
    undone = client.post(f"/api/undo/{undo_id}", headers=auth)
    assert undone.status_code == 200 and undone.json()["status"] == "UNDONE"
    assert (downloads / "a.pdf").exists() and not (downloads / "Documents").exists()


def test_tool_blocks_actions_outside_the_tool_list(client, auth, fake_home):
    r = client.post("/api/tools/run", headers=auth, json={"action": "delete_item", "parameters": {"path": "x"}})
    assert r.status_code == 403


def test_remove_duplicates_tool_needs_confirmation(client, auth, fake_home):
    d = fake_home / "Downloads"
    _old(d / "x.txt", "same")
    _old(d / "x (1).txt", "same")
    _grant(client, auth, "file_delete", d)
    _grant(client, auth, "file_read", d)
    req = {"action": "remove_duplicates", "parameters": {"files": [str(d / "x (1).txt")], "directory": str(d)}}
    assert client.post("/api/tools/run", headers=auth, json=req).status_code == 409
    req["confirm"] = True
    r = client.post("/api/tools/run", headers=auth, json=req)
    assert r.status_code == 200 and r.json()["removed"] == [str(d / "x (1).txt")]


def test_context_follow_up_and_undo_by_voice_of_command(client, auth, fake_home):
    downloads, desktop = fake_home / "Downloads", fake_home / "Desktop"
    _old(downloads / "report.pdf", "x" * 2000)
    services.conversation.clear()
    for cap in ("file_read", "file_access"):
        _grant(client, auth, cap, fake_home)

    found, result = _run(client, auth, "find pdfs in downloads")
    assert [r["status"] for r in result["results"]] == ["COMPLETED"]

    moved, result = _run(client, auth, "move them to desktop")
    assert moved["context_used"] is True
    assert (desktop / "report.pdf").exists() and not (downloads / "report.pdf").exists()
    assert result["undoable"] is True

    undo = client.post("/api/workflow/plan", headers=auth, json={"goal": "undo that"}).json()
    assert undo["intent"] == "undo" and undo["undo"]["steps"]
    done = client.post(f"/api/undo/{undo['undo']['workflow_id']}", headers=auth).json()
    assert done["status"] == "UNDONE"
    assert (downloads / "report.pdf").exists() and not (desktop / "report.pdf").exists()


def test_clarification_when_reference_is_unknown(client, auth, fake_home):
    services.conversation.clear()
    body = client.post("/api/workflow/plan", headers=auth, json={"goal": "move them to desktop"}).json()
    assert body["intent"] == "clarify"


def test_learning_and_schedules(client, auth, fake_home):
    _grant(client, auth, "file_read", fake_home)
    for _ in range(3):
        _run(client, auth, "check system health")
    candidates = client.get("/api/learning/candidates", headers=auth).json()["candidates"]
    match = [c for c in candidates if c["name"] == "Check PC health"]
    assert match and match[0]["execution_count"] >= 3
    saved = client.post("/api/learning/learned", headers=auth,
                        json={"signature": match[0]["signature"], "name": "PC check"}).json()
    plan = client.post(f"/api/learning/learned/{saved['id']}/plan", headers=auth).json()
    assert plan["tasks"][0]["action"] == "system_health"

    sched = client.post("/api/schedules", headers=auth,
                        json={"learned_id": saved["id"], "interval_minutes": 60})
    assert sched.status_code == 200, sched.text
    ran = client.post(f"/api/schedules/{sched.json()['id']}/run", headers=auth).json()
    assert ran["status"] == "COMPLETED"
    assert client.post("/api/schedules", headers=auth,
                       json={"learned_id": saved["id"], "interval_minutes": 5}).status_code == 422


def test_high_risk_workflows_cannot_be_scheduled(client, auth, fake_home):
    from backend.learning.learning_engine import LearningEngine

    d = fake_home / "Downloads"
    _old(d / "dup.txt", "same")
    _old(d / "dup (1).txt", "same")
    for cap in ("file_read", "file_delete"):
        _grant(client, auth, cap, d)
    for _ in range(3):
        _run(client, auth, "remove duplicates in downloads", confirm=True)
        _old(d / "dup (1).txt", "same")
    engine: LearningEngine = services.learning
    cand = [c for c in engine.evaluate_learning_candidates() if "duplicate" in c["name"].lower()]
    assert cand
    saved = engine.save_signature(cand[0]["signature"])
    r = client.post("/api/schedules", headers=auth, json={"learned_id": saved["id"], "interval_minutes": 60})
    assert r.status_code == 422 and "HIGH-risk" in r.json()["detail"]


def test_monitor_agents_and_metrics(client, auth, fake_home):
    overview = client.get("/api/monitor/overview", headers=auth)
    assert overview.status_code == 200 and "agents" in overview.json()
    agents = {a["name"] for a in client.get("/api/agents", headers=auth).json()}
    assert {"OrganizerAgent", "DuplicateAgent", "DocumentAgent", "SystemAgent", "SearchAgent"} <= agents
    metrics = client.get("/api/evaluation/metrics", headers=auth).json()
    assert "tasks" in metrics and "security" in metrics


def test_evaluation_security_suite_blocks_every_attack():
    from backend.evaluation.benchmark import _security_suite

    rows = _security_suite(services)
    failed = [r for r in rows if not r["passed"]]
    assert not failed, failed
