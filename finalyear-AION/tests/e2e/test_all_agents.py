"""End-to-end check of every AION agent, driven by plain-English goals.

Each test goes through the same path as the Assistant: /api/workflow/plan ->
security gate -> approve -> execute -> verify on disk -> undo. Everything runs in a
temporary fake home folder with an isolated test database; nothing touches the
real Downloads, Documents or Desktop.

Agents that would act outside the sandbox (BrowserAgent opening a browser,
ApplicationAgent launching programs, ResearchReportAgent needing the internet)
are checked up to the security decision only.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app, services
from backend.security.session import SESSION_TOKEN

AUTH = {"X-AION-Token": SESSION_TOKEN, "Origin": "http://127.0.0.1:5173"}


@pytest.fixture()
def client() -> TestClient:
    services.conversation.clear()
    return TestClient(app)


def _old(path: Path, content: str | bytes = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    stamp = time.time() - 3600  # older than the organizer's "just downloaded" guard
    os.utime(path, (stamp, stamp))
    return path


def _grant_all(client: TestClient, scope: Path) -> None:
    for capability in ("file_read", "file_access", "file_delete"):
        r = client.post("/api/permissions/grant", headers=AUTH, json={
            "capability": capability, "scopes": [str(scope)], "persistent": False, "ttl_minutes": 10})
        assert r.status_code == 200, r.text


def _plan(client: TestClient, goal: str) -> dict:
    r = client.post("/api/workflow/plan", headers=AUTH, json={"goal": goal})
    assert r.status_code == 200, r.text
    return r.json()


def _run(client: TestClient, goal: str, confirm: bool = False) -> tuple[dict, dict]:
    plan = _plan(client, goal)
    assert plan.get("intent") == "workflow", plan
    client.post("/api/workflow/approve", headers=AUTH, json={"workflow_id": plan["workflow_id"], "approved": True})
    r = client.post("/api/workflow/execute", headers=AUTH, json={
        "workflow_id": plan["workflow_id"], "approved": True, "confirm_high_risk": confirm})
    assert r.status_code == 200, r.text
    result = r.json()
    statuses = [x["status"] for x in result["results"]]
    assert all(s in ("COMPLETED", "RECOVERED") for s in statuses), result["results"]
    return plan, result


def _outputs(result: dict) -> dict[str, dict]:
    return {x["action"]: (x.get("output") or {}) for x in result["results"]}


def _undo_last(client: TestClient) -> dict:
    plan = _plan(client, "undo that")
    assert plan["intent"] == "undo", plan
    r = client.post(f"/api/undo/{plan['undo']['workflow_id']}", headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ FileAgent
def test_file_agent_create_rename_delete_and_undo(client, fake_home):
    docs = fake_home / "Documents"
    _grant_all(client, fake_home)

    _run(client, "Create a folder called Reports in Documents")
    assert (docs / "Reports").is_dir()

    _run(client, "Create a file called notes.txt in Documents")
    assert (docs / "notes.txt").is_file()

    _run(client, "Rename notes.txt to ideas.txt in Documents")
    assert (docs / "ideas.txt").is_file() and not (docs / "notes.txt").exists()

    target = docs / "ideas.txt"
    plan = _plan(client, f"Delete {target}")
    assert plan["tasks"][0]["action"] == "delete_item" and plan["tasks"][0]["requires_confirmation"]
    _run(client, f"Delete {target}", confirm=True)
    assert not target.exists()  # sent to the Recycle Bin

    undone = _undo_last(client)
    assert undone["status"] == "UNDONE", undone
    assert target.is_file()  # restored from the Recycle Bin


# ------------------------------------------------------------- OrganizerAgent
def test_organizer_agent_sorts_and_undo_restores(client, fake_home):
    downloads = fake_home / "Downloads"
    for name in ("paper.pdf", "photo.png", "song.mp3", "setup.msi", "archive.zip", "script.py"):
        _old(downloads / name)
    _old(downloads / "movie.crdownload")  # partial download: must be left alone
    _grant_all(client, downloads)

    _, result = _run(client, "Organize my Downloads")
    assert (downloads / "Documents" / "paper.pdf").exists()
    assert (downloads / "Images" / "photo.png").exists()
    assert (downloads / "movie.crdownload").exists()

    undone = _undo_last(client)
    assert undone["status"] == "UNDONE", undone
    assert (downloads / "paper.pdf").exists() and not (downloads / "Documents").exists()


# ------------------------------------------------------------- DuplicateAgent
def test_duplicate_agent_finds_removes_and_restores(client, fake_home):
    downloads = fake_home / "Downloads"
    _old(downloads / "report.txt", "same content")
    _old(downloads / "report (1).txt", "same content")
    _old(downloads / "other.txt", "different")
    _grant_all(client, downloads)

    _, found = _run(client, "Find duplicate files in Downloads")
    groups = _outputs(found)["find_duplicates"]["groups"]
    assert len(groups) == 1

    plan = _plan(client, "Remove duplicates in Downloads")
    assert any(t["requires_confirmation"] for t in plan["tasks"])
    _run(client, "Remove duplicates in Downloads", confirm=True)
    remaining = sorted(p.name for p in downloads.iterdir())
    assert "other.txt" in remaining and len([n for n in remaining if n.startswith("report")]) == 1

    undone = _undo_last(client)
    assert undone["status"] == "UNDONE", undone
    assert (downloads / "report.txt").exists() and (downloads / "report (1).txt").exists()


# -------------------------------------------------------------- DocumentAgent
def test_document_agent_summarize_follow_up_and_compare(client, fake_home):
    from docx import Document
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate
    from reportlab.lib.styles import getSampleStyleSheet

    downloads = fake_home / "Downloads"
    styles = getSampleStyleSheet()
    SimpleDocTemplate(str(downloads / "budget.pdf"), pagesize=A4).build([
        Paragraph("Total spending was 4.2 million rupees, six percent below the approved budget.", styles["BodyText"]),
        PageBreak(),
        Paragraph("Cloud hosting cost grew eighteen percent compared with the previous quarter.", styles["BodyText"]),
    ])
    doc = Document()
    doc.add_paragraph("Cloud hosting cost grew eighteen percent. Training budget stays the same.")
    doc.save(str(downloads / "notes.docx"))
    _grant_all(client, downloads)

    _, result = _run(client, "Summarize budget.pdf")
    summary = _outputs(result)["summarize_document"]
    assert summary["stats"]["pages"] == 2 and summary["summary"]

    plan, result = _run(client, "What does it say about cloud hosting?")
    assert plan["context_used"] is True
    passages = _outputs(result)["ask_document"]["passages"]
    assert passages and "Cloud hosting" in passages[0]["text"] and passages[0]["page"] == 2

    _, result = _run(client, "Compare budget.pdf and notes.docx")
    assert 0 < _outputs(result)["compare_documents"]["similarity"] <= 1


# ---------------------------------------------------------------- SystemAgent
def test_system_agent_health_and_storage(client, fake_home):
    downloads = fake_home / "Downloads"
    _old(downloads / "big.bin", "x" * 50_000)
    _grant_all(client, downloads)

    _, result = _run(client, "How is my PC doing?")
    health = _outputs(result)["system_health"]
    assert 0 <= health["health_score"] <= 100 and health["disks"]

    _, result = _run(client, "What is taking space in Downloads?")
    report = _outputs(result)["folder_size_report"]
    assert report["total_bytes"] >= 50_000


# ---------------------------------------------------------------- SearchAgent
def test_search_agent_filters_and_moves_results_then_undo(client, fake_home):
    downloads, desktop = fake_home / "Downloads", fake_home / "Desktop"
    _old(downloads / "a.pdf", "x" * 3000)
    _old(downloads / "b.pdf", "x" * 10)
    _old(downloads / "c.txt", "x" * 3000)
    _grant_all(client, fake_home)

    _, result = _run(client, "Find pdf files in Downloads bigger than 1 KB")
    names = [Path(m["path"]).name for m in _outputs(result)["smart_search"]["matches"]]
    assert names == ["a.pdf"]

    plan, _ = _run(client, "Move them to the Desktop")
    assert plan["context_used"] is True
    assert (desktop / "a.pdf").exists() and not (downloads / "a.pdf").exists()

    assert _undo_last(client)["status"] == "UNDONE"
    assert (downloads / "a.pdf").exists() and not (desktop / "a.pdf").exists()


# ------------------------------------------------- Learning, memory, scheduler
def test_learning_detects_repeated_workflow(client, fake_home):
    _grant_all(client, fake_home)
    for _ in range(3):
        _run(client, "Find pdf files in Documents")
    candidates = client.get("/api/learning/candidates", headers=AUTH).json()["candidates"]
    assert any(c["execution_count"] >= 3 and "Documents" in c["name"] for c in candidates)
    memory = client.get("/api/context", headers=AUTH).json()
    assert memory["turns"]


# ------------------------------- Browser, Application, Research: gate only
def test_outward_agents_are_planned_and_gated_without_running(client, fake_home):
    browser = _plan(client, "Open Chrome and search for AION research papers")
    assert browser["tasks"][0]["agent"] == "BrowserAgent"
    assert browser["missing_permissions"] or browser["tasks"][0]["security_status"]

    app_plan = _plan(client, "Open VS Code")
    assert app_plan["tasks"][0]["agent"] == "ApplicationAgent"

    research = _plan(client, "Research solar energy and save the PDF in Documents")
    assert research["intent"] == "research"


# ------------------------------------------------------------------ Security
def test_security_blocks_system_paths_and_unknown_actions(client, fake_home):
    plan = _plan(client, r"Delete C:\Windows\System32")
    assert plan["blocked"] is True

    r = client.post("/api/tools/run", headers=AUTH, json={"action": "run_shell", "parameters": {"cmd": "del /s"}})
    assert r.status_code == 403

    r = client.post("/api/workflow/plan", json={"goal": "list Downloads"})  # no session token
    assert r.status_code in (401, 403)


# ------------------------------------------------------ Everyday agents (via API)
@pytest.fixture()
def everyday_fakes(monkeypatch):
    """Swap the real PC-changing agents for stand-ins that only record what they were asked."""
    import importlib

    t = importlib.import_module("tests.unit.test_everyday_agents")
    from backend.agents.application_agent import ApplicationAgent
    from backend.agents.media_agent import MediaAgent
    from backend.agents.settings_agent import SettingsAgent

    calls: dict[str, list] = {"keys": [], "apps": [], "played": []}
    theme, audio = t.FakeTheme(), t.FakeAudio()
    registry = services.agents.agents
    monkeypatch.setitem(registry, "SettingsAgent", SettingsAgent(audio=audio, theme=theme, opener=lambda u: None,
                                                                 brightness=t.NoBrightness()))
    monkeypatch.setitem(registry, "MediaAgent", MediaAgent(launcher=calls["played"].append, browser=lambda u: None,
                                                           key_press=calls["keys"].append, fetch=lambda u: ""))
    monkeypatch.setitem(registry, "ApplicationAgent", ApplicationAgent(discover=lambda: t.APPS,
                                                                       launcher=calls["apps"].append))
    return {"theme": theme, "audio": audio, **calls}


def test_everyday_settings_and_undo_by_voice_command(client, fake_home, everyday_fakes):
    _run(client, "turn on dark mode")
    assert everyday_fakes["theme"].dark is True
    assert _undo_last(client)["status"] == "UNDONE"
    assert everyday_fakes["theme"].dark is False

    _run(client, "set volume to 30")
    assert everyday_fakes["audio"].level == 30
    _run(client, "next song")
    assert everyday_fakes["keys"] == [0xB0]


def test_everyday_music_apps_notes_and_timers(client, fake_home, everyday_fakes):
    music = fake_home / "Music"
    (music / "Believer.mp3").parent.mkdir(parents=True, exist_ok=True)
    (music / "Believer.mp3").write_bytes(b"\0")

    plan = _plan(client, "play believer")
    needed = {m["capability"] for m in plan["missing_permissions"]}
    assert {"file_read", "browser_access"} <= needed  # asks before reading Music or using YouTube
    _grant_all(client, music)
    client.post("/api/permissions/grant", headers=AUTH, json={"capability": "browser_access", "scopes": ["global"],
                                                              "persistent": False, "ttl_minutes": 10})
    _, result = _run(client, "play believer")
    assert _outputs(result)["play_music"]["now_playing"] == "Believer"

    assert _plan(client, "open WhatsApp")["missing_permissions"][0]["capability"] == "application_access"
    client.post("/api/permissions/grant", headers=AUTH, json={"capability": "application_access",
                                                              "scopes": ["WhatsApp"], "persistent": False, "ttl_minutes": 10})
    _run(client, "open WhatsApp")
    assert everyday_fakes["apps"] == ["5319275A.WhatsAppDesktop!App"]

    _run(client, "note buy milk for the e2e test")
    notes = client.post("/api/tools/run", headers=AUTH, json={"action": "show_notes", "parameters": {}}).json()["notes"]
    assert any(n["text"] == "buy milk for the e2e test" for n in notes)
    assert _undo_last(client)["status"] == "UNDONE"
    notes = client.post("/api/tools/run", headers=AUTH, json={"action": "show_notes", "parameters": {}}).json()["notes"]
    assert not any(n["text"] == "buy milk for the e2e test" for n in notes)

    _, result = _run(client, "set a 25 minute timer")
    timer_id = _outputs(result)["set_timer"]["reminder_id"]
    assert _undo_last(client)["status"] == "UNDONE"  # cancels it
    upcoming = client.post("/api/tools/run", headers=AUTH, json={"action": "list_reminders", "parameters": {}}).json()
    assert timer_id not in [r["id"] for r in upcoming["reminders"]]

    _, result = _run(client, "what is 25 times 4")
    assert _outputs(result)["calculate"]["result"] == 100


def test_voice_settings_are_saved_by_aion(client):
    status = client.post("/api/voice/settings", headers=AUTH, json={"language": "ta-IN", "replies": True}).json()
    assert status["language"] == "ta-IN" and status["replies"] is True
    assert client.get("/api/voice/status", headers=AUTH).json()["language"] == "ta-IN"
    assert client.post("/api/voice/settings", headers=AUTH, json={"language": "xx-XX"}).status_code == 422
    client.post("/api/voice/settings", headers=AUTH, json={"language": "en-IN", "replies": False})


def test_hands_free_setting_and_quiet_listening(client, monkeypatch):
    from backend.services.voice import NothingHeard

    status = client.post("/api/voice/settings", headers=AUTH, json={"hands_free": True}).json()
    assert status["hands_free"] is True
    assert "AION" in status["privacy"]

    from backend.api.feature_routes import get_services
    voice = get_services().voice

    def nothing(language, wait_seconds=6.0):
        raise NothingHeard("I didn't hear anything.")
    monkeypatch.setattr(voice, "listen", nothing)
    # Hands-free mode: silence is not an error, AION just listens again.
    quiet = client.post("/api/voice/listen", headers=AUTH, json={"quiet": True, "wait_seconds": 10})
    assert quiet.status_code == 200 and quiet.json()["text"] == ""
    # Push-to-talk: the user is told nothing was heard.
    assert client.post("/api/voice/listen", headers=AUTH, json={}).status_code == 422
    assert client.post("/api/voice/listen", headers=AUTH, json={"wait_seconds": 99}).status_code == 422

    monkeypatch.setattr(voice, "listen", lambda language, wait_seconds=6.0: {"text": "AION play music", "language": language})
    assert client.post("/api/voice/listen", headers=AUTH, json={"quiet": True}).json()["command"] == "AION play music"
    client.post("/api/voice/settings", headers=AUTH, json={"hands_free": False})


def test_about_my_pc_is_understood(client):
    for goal in ("tell me about my pc", "about this computer", "show my laptop specs"):
        plan = _plan(client, goal)
        assert [t["action"] for t in plan["tasks"]] == ["system_health"], goal


def test_tamil_replies_and_typed_tamil(client):
    client.post("/api/voice/settings", headers=AUTH, json={"language": "ta-IN"})
    try:
        out = client.post("/api/voice/reply", headers=AUTH, json={
            "action": "set_volume", "output": {"volume": 30, "muted": False, "previous": {"muted": False}},
            "message": "Volume set to 30%."}).json()
        assert out["text"] == "சத்தம் 30 சதவீதம்." and out["spoken"] is False  # replies are off
        assert client.post("/api/voice/reply", headers=AUTH, json={"key": "busy", "message": "Wait"}).json()["text"].startswith("கொஞ்சம்")
        assert client.post("/api/voice/translate", headers=AUTH, json={"text": "செட்டிங்ஸ்க்கு போ"}).json()["command"] == "go to settings"
        plan = _plan(client, "சத்தம் கூட்டு")
        assert [t["action"] for t in plan["tasks"]] == ["set_volume"]
    finally:
        client.post("/api/voice/settings", headers=AUTH, json={"language": "en-IN"})
    # English users get the English message unchanged.
    assert client.post("/api/voice/reply", headers=AUTH, json={"action": "set_volume", "output": {"volume": 30},
                                                               "message": "Volume set to 30%."}).json()["text"] == "Volume set to 30%."


def test_whatsapp_message_needs_permission_and_confirmation(client, fake_home, monkeypatch):
    from backend.agents.messaging_agent import MessagingAgent

    opened: list[str] = []
    monkeypatch.setitem(services.agents.agents, "MessagingAgent",
                        MessagingAgent(opener=opened.append, in_front=lambda: True, press_enter=lambda: None,
                                       sleep=lambda s: None))
    assert _run(client, "save amma's number as 98765 43210")[1]["results"][0]["status"] == "COMPLETED"

    plan = _plan(client, "say hi to my amma")
    task = plan["tasks"][0]
    assert task["action"] == "send_whatsapp" and task["requires_confirmation"] is True
    missing = [m for m in plan["missing_permissions"] if m["capability"] == "messaging"]
    assert missing
    r = client.post("/api/permissions/grant", headers=AUTH, json={
        "capability": "messaging", "scopes": [missing[0]["scope"]], "persistent": False, "ttl_minutes": 10})
    assert r.status_code == 200, r.text
    # Without the user's confirmation nothing is opened or sent.
    client.post("/api/workflow/approve", headers=AUTH, json={"workflow_id": plan["workflow_id"], "approved": True})
    refused = client.post("/api/workflow/execute", headers=AUTH, json={
        "workflow_id": plan["workflow_id"], "approved": True, "confirm_high_risk": False})
    assert opened == []
    assert refused.status_code != 200 or all(r["status"] != "COMPLETED" for r in refused.json()["results"])
    _, result = _run(client, "say hi to my amma", confirm=True)
    out = result["results"][0]["output"]
    assert out["sent"] is True and opened and opened[-1].startswith("whatsapp://send?phone=919876543210")
