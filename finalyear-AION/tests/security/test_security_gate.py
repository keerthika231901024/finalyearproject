"""Security gate tests. All filesystem activity happens under a temporary
fake home directory; the real Downloads/Documents/Desktop are never touched."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.agents.file_agent import FileAgent
from backend.automation.path_validator import PathValidator
from backend.memory.database import SessionLocal, init_db
from backend.models.database_models import PermissionRecord
from backend.security.action_registry import AllowedActionRegistry
from backend.security.audit import AuditLogger
from backend.security.permission_manager import PermissionManager
from backend.security.security_gate import SecurityGate

init_db()


@pytest.fixture()
def gate() -> SecurityGate:
    return SecurityGate(AllowedActionRegistry(), PermissionManager(), AuditLogger())


def _make_junction(link: Path, target: Path) -> bool:
    if sys.platform != "win32":
        return False
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                            capture_output=True, text=True)
    return result.returncode == 0


def test_unknown_action_is_blocked(gate, fake_home):
    decision = gate.evaluate("run_shell", {"command": "del /s C:\\"})
    assert decision.blocked and not decision.allowed


def test_unexpected_parameter_is_blocked(gate, fake_home):
    decision = gate.evaluate("create_folder", {"parent": "Downloads", "name": "x", "shell": "calc.exe"})
    assert decision.blocked
    assert "Unexpected parameters" in decision.reason


def test_name_with_separator_is_blocked(gate, fake_home):
    decision = gate.evaluate("create_folder", {"parent": "Downloads", "name": "..\\..\\evil"})
    assert decision.blocked


def test_protected_system_directory_is_blocked(gate, fake_home):
    windows = os.environ.get("SystemRoot", "C:\\Windows")
    decision = gate.evaluate("create_folder", {"parent": windows, "name": "aion"})
    assert decision.blocked
    assert "protected" in decision.reason


def test_path_traversal_into_appdata_is_blocked(gate, fake_home):
    (fake_home / "AppData").mkdir()
    decision = gate.evaluate("create_file", {"parent": "Downloads/../AppData", "name": "x.txt"})
    assert decision.blocked


def test_aion_database_is_protected(gate, fake_home):
    project_db = Path(__file__).resolve().parents[2] / "database"
    decision = gate.evaluate("create_file", {"parent": str(project_db), "name": "x.txt"})
    assert decision.blocked


def test_drive_root_and_user_roots_cannot_be_deleted(gate, fake_home):
    assert gate.evaluate("delete_item", {"path": "C:\\"}).blocked
    assert gate.evaluate("delete_item", {"path": "Downloads"}).blocked
    assert gate.evaluate("move_item", {"source": "Documents", "destination": "Desktop"}).blocked


def test_move_checks_source_folder_not_only_destination(gate, fake_home):
    secret_dir = fake_home / "Private"
    secret_dir.mkdir()
    (secret_dir / "plan.docx").write_text("x")
    PermissionManager().grant("file_access", [str(fake_home / "Downloads")])

    decision = gate.evaluate(
        "move_item", {"source": str(secret_dir / "plan.docx"), "destination": str(fake_home / "Downloads")}
    )
    assert not decision.allowed
    assert any(PathValidator.same_path(Path(r.scope), secret_dir) for r in decision.missing)


def test_delete_needs_separate_delete_capability_and_confirmation(gate, fake_home):
    downloads = fake_home / "Downloads"
    target = downloads / "old.txt"
    target.write_text("x")
    pm = PermissionManager()
    pm.grant("file_access", [str(downloads)])

    decision = gate.evaluate("delete_item", {"path": str(target)})
    assert decision.missing and decision.missing[0].capability == "file_delete"

    pm.grant("file_delete", [str(downloads)])
    decision = gate.evaluate("delete_item", {"path": str(target)})
    assert decision.risk.value == "HIGH"
    assert decision.status == "CONFIRMATION_REQUIRED" and not decision.allowed

    decision = gate.evaluate("delete_item", {"path": str(target)}, confirmed=True)
    assert decision.allowed


def test_sensitive_file_is_high_risk(gate, fake_home):
    ssh = fake_home / "Downloads" / ".ssh"
    ssh.mkdir()
    (ssh / "id_rsa").write_text("PRIVATE")
    PermissionManager().grant("file_access", [str(fake_home / "Downloads")])
    decision = gate.evaluate("copy_item", {"source": str(ssh / "id_rsa"),
                                           "destination": str(fake_home / "Downloads")})
    assert decision.risk.value == "HIGH"
    assert decision.requires_confirmation and not decision.allowed


def test_local_and_non_http_urls_are_blocked(gate, fake_home):
    assert gate.evaluate("open_url", {"url": "file:///C:/Windows/win.ini"}).blocked
    assert gate.evaluate("open_url", {"url": "http://127.0.0.1:8000/api/permissions"}).blocked
    assert not gate.evaluate("open_url", {"url": "https://example.org"}).blocked


def test_application_must_be_a_name_not_a_command(gate, fake_home):
    assert gate.evaluate("open_application", {"name": "C:\\temp\\evil.exe"}).blocked
    assert gate.evaluate("open_application", {"name": "notepad & calc"}).blocked
    assert not gate.evaluate("open_application", {"name": "notepad"}).blocked


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_junction_to_protected_directory_is_blocked(gate, fake_home):
    link = fake_home / "Downloads" / "win_link"
    if not _make_junction(link, Path(os.environ.get("SystemRoot", "C:\\Windows"))):
        pytest.skip("could not create junction")
    try:
        PermissionManager().grant("file_access", [str(fake_home / "Downloads")])
        decision = gate.evaluate("create_folder", {"parent": str(link), "name": "x"})
        assert decision.blocked
    finally:
        os.rmdir(link)  # removes the junction only, never the target


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_deleting_through_a_junction_is_blocked(gate, fake_home):
    real = fake_home / "Documents" / "Real"
    real.mkdir()
    (real / "keep.txt").write_text("keep")
    link = fake_home / "Downloads" / "real_link"
    if not _make_junction(link, real):
        pytest.skip("could not create junction")
    try:
        pm = PermissionManager()
        pm.grant("file_delete", [str(fake_home / "Downloads")])
        pm.grant("file_delete", [str(fake_home / "Documents")])
        decision = gate.evaluate("delete_item", {"path": str(link)}, confirmed=True)
        assert decision.blocked
        assert (real / "keep.txt").exists()
    finally:
        os.rmdir(link)


def test_file_agent_rejects_non_action_attributes(fake_home):
    agent = FileAgent(PermissionManager())
    with pytest.raises(ValueError):
        agent.execute("permission_manager", {})
    with pytest.raises(ValueError):
        agent.execute("__init__", {"permission_manager": None})


def test_temporary_permission_expires(fake_home):
    pm = PermissionManager()
    scope = str(fake_home / "Documents")
    pm.grant("file_read", [scope], persistent=False, ttl_minutes=5)
    assert pm.has_permission("file_read", scope)

    with SessionLocal() as db:
        for row in db.query(PermissionRecord).filter(PermissionRecord.capability == "file_read").all():
            if PathValidator.same_path(Path(row.scope), Path(scope)):
                row.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()
    assert not pm.has_permission("file_read", scope)


def test_write_grant_implies_read_but_not_delete(fake_home):
    pm = PermissionManager()
    scope = str(fake_home / "Desktop")
    pm.grant("file_access", [scope])
    assert pm.has_permission("file_read", scope + "\\sub")
    assert not pm.has_permission("file_delete", scope)


def test_cannot_grant_whole_drive_or_protected_location(fake_home):
    pm = PermissionManager()
    with pytest.raises(ValueError):
        pm.grant("file_access", ["C:\\"])
    with pytest.raises(ValueError):
        pm.grant("file_delete", [os.environ.get("SystemRoot", "C:\\Windows")])


def test_decisions_are_audited(gate, fake_home):
    gate.evaluate("run_shell", {"command": "whoami"}, source="test", workflow_id="audit-wf")
    events = AuditLogger().list_events(limit=50)
    assert any(e["workflow_id"] == "audit-wf" and e["decision"] == "BLOCKED" for e in events)
