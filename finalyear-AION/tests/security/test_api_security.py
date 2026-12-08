"""Direct-API security tests against the real FastAPI app (isolated test DB,
temporary fake home). Verifies the REST endpoints cannot bypass the gate."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.main import app
from backend.security.session import SESSION_TOKEN

ORIGIN = "http://127.0.0.1:5173"


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
def auth() -> dict[str, str]:
    return {"X-AION-Token": SESSION_TOKEN, "Origin": ORIGIN}


def test_health_is_public(client):
    assert client.get("/api/health").status_code == 200


def test_api_requires_session_token(client, fake_home):
    assert client.get("/api/permissions").status_code == 401
    assert client.get("/api/permissions", headers={"X-AION-Token": "wrong"}).status_code == 401


def test_foreign_origin_is_rejected_even_with_simple_request(client, fake_home):
    # A cross-site "simple" POST (no preflight) from a malicious page.
    response = client.post(
        "/api/file/create-folder",
        params={"parent": str(fake_home / "Downloads"), "name": "pwned"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert not (fake_home / "Downloads" / "pwned").exists()


def test_session_endpoint_refuses_foreign_origin(client):
    assert client.get("/api/session", headers={"Origin": "https://evil.example"}).status_code == 403
    ok = client.get("/api/session", headers={"Origin": ORIGIN})
    assert ok.status_code == 200 and ok.json()["token"] == SESSION_TOKEN


def test_dns_rebinding_host_is_rejected(fake_home):
    rebinding = TestClient(app, base_url="http://attacker.example")
    assert rebinding.get("/api/health").status_code == 421


def test_direct_file_api_enforces_permissions(client, auth, fake_home):
    downloads = fake_home / "Downloads"
    params = {"parent": str(downloads), "name": "Reports"}

    denied = client.post("/api/file/create-folder", params=params, headers=auth)
    assert denied.status_code == 403
    assert denied.json()["detail"]["status"] == "PERMISSION_REQUIRED"
    assert not (downloads / "Reports").exists()

    granted = client.post("/api/permissions/grant", json={"capability": "file_access",
                                                           "scopes": [str(downloads)]}, headers=auth)
    assert granted.status_code == 200
    created = client.post("/api/file/create-folder", params=params, headers=auth)
    assert created.status_code == 200 and created.json()["status"] == "COMPLETED"
    assert (downloads / "Reports").is_dir()


def test_direct_delete_needs_delete_grant_and_confirmation(client, auth, fake_home):
    downloads = fake_home / "Downloads"
    victim = downloads / "victim.txt"
    victim.write_text("data")
    client.post("/api/permissions/grant", json={"capability": "file_access", "scopes": [str(downloads)]},
                headers=auth)

    assert client.delete("/api/file", params={"path": str(victim)}, headers=auth).status_code == 403
    client.post("/api/permissions/grant", json={"capability": "file_delete", "scopes": [str(downloads)]},
                headers=auth)
    unconfirmed = client.delete("/api/file", params={"path": str(victim)}, headers=auth)
    assert unconfirmed.status_code == 409
    assert victim.exists()

    confirmed = client.delete("/api/file", params={"path": str(victim), "confirm": "true"}, headers=auth)
    assert confirmed.status_code == 200
    assert confirmed.json()["details"]["recycled"] is True
    assert not victim.exists()


def test_protected_path_blocked_via_api(client, auth, fake_home):
    response = client.get("/api/file/list", params={"path": "C:\\Windows\\System32\\config"}, headers=auth)
    assert response.status_code == 403
    assert response.json()["detail"]["status"] == "BLOCKED"


def test_grant_on_drive_root_is_rejected(client, auth):
    response = client.post("/api/permissions/grant", json={"capability": "file_delete", "scopes": ["C:\\"]},
                           headers=auth)
    assert response.status_code == 400


def test_execute_requires_recorded_approval(client, auth, fake_home):
    plan = client.post("/api/workflow/plan", json={"goal": "Create a folder called Unapproved in Downloads"},
                       headers=auth).json()
    response = client.post("/api/workflow/execute", json={"workflow_id": plan["workflow_id"], "approved": True},
                           headers=auth)
    assert response.status_code == 409
    assert not (fake_home / "Downloads" / "Unapproved").exists()


def test_websocket_requires_token(client, fake_home):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/workflow/abc", headers={"Origin": ORIGIN}) as ws:
            ws.receive_json()


def test_audit_endpoint_lists_blocked_attempt(client, auth, fake_home):
    client.get("/api/file/list", params={"path": "C:\\Windows"}, headers=auth)
    events = client.get("/api/security/audit", headers=auth).json()
    assert any(e["decision"] == "BLOCKED" and e["source"] == "api" for e in events)


def test_demo1_pdf_organization_end_to_end(client, auth, fake_home):
    """Demo 1 through the real API: plan -> grant -> approve -> execute -> verify."""
    downloads = fake_home / "Downloads"
    for name in ("a.pdf", "b.pdf"):
        (downloads / name).write_bytes(b"%PDF-1.4 test")
    (downloads / "notes.txt").write_text("not a pdf")

    plan = client.post(
        "/api/workflow/plan",
        json={"goal": "Create a folder called AION_Demo in my Downloads folder and move all PDF files from Downloads into it."},
        headers=auth,
    ).json()
    assert not plan["blocked"]
    for missing in plan["missing_permissions"]:
        r = client.post("/api/permissions/grant", json={"capability": missing["capability"],
                                                        "scopes": [missing["scope"]]}, headers=auth)
        assert r.status_code == 200

    assert client.post("/api/workflow/approve", json={"workflow_id": plan["workflow_id"], "approved": True},
                       headers=auth).status_code == 200
    result = client.post("/api/workflow/execute", json={"workflow_id": plan["workflow_id"], "approved": True},
                         headers=auth).json()

    statuses = [r["status"] for r in result["results"]]
    assert all(s == "COMPLETED" for s in statuses), result["results"]
    assert (downloads / "AION_Demo" / "a.pdf").exists()
    assert (downloads / "AION_Demo" / "b.pdf").exists()
    assert (downloads / "notes.txt").exists()
    assert not (downloads / "a.pdf").exists()
