"""Caregiver check-in (isolated DB, fake WhatsApp: nothing is ever really sent)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from backend.agents.messaging_agent import MessagingAgent
from backend.agents.reminder_agent import ReminderService
from backend.memory.database import SessionLocal
from backend.memory.preferences import set_preference
from backend.models.database_models import CareCheckRecord, ContactRecord, ReminderRecord, SecurityAuditEventRecord
from backend.security.action_registry import AllowedActionRegistry
from backend.security.audit import AuditLogger
from backend.security.permission_manager import PermissionManager
from backend.security.risk import RiskLevel
from backend.security.security_gate import ACTION_SPECS, SecurityGate
from backend.services import care
from backend.services.care import CareService

T0 = datetime(2026, 12, 9, 8, 0)


class Clock:
    def __init__(self, t: datetime) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


class Bus:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def publish(self, channel, payload):
        self.events.append(payload)


class Agents:
    def __init__(self, agent) -> None:
        self.agent = agent

    def get(self, name):
        return self.agent


def make_agent():
    calls = {"opened": [], "enter": 0}

    def enter():
        calls["enter"] += 1
    return MessagingAgent(opener=calls["opened"].append, in_front=lambda: True, press_enter=enter,
                          sleep=lambda s: None), calls


@pytest.fixture(autouse=True)
def clean():
    with SessionLocal() as db:
        db.query(CareCheckRecord).delete()
        db.query(ReminderRecord).delete()
        db.query(ContactRecord).delete()
        db.commit()
    for k in ("care_medicine", "care_checkin", "care_tell_family"):
        set_preference(k, "0")
    set_preference("care_consent_at", "")
    set_preference("care_wait_minutes", "30")
    set_preference("care_checkin_time", "09:00")
    set_preference("emergency_contacts", "[]")
    yield
    PermissionManager().revoke("messaging", ["global"])


def service(clock, agent=None, grant=True):
    permissions = PermissionManager()
    if grant:
        permissions.grant("messaging", ["global"])
    gate = SecurityGate(AllowedActionRegistry(), permissions, AuditLogger())
    return CareService(Bus(), gate, Agents(agent) if agent else None, clock=clock)


def family(agent):
    agent.save_contact("Amma", "9876543210")
    agent.set_emergency_contacts(["Amma"])
    set_preference("user_name", "Keerthi")


DAILY = {"id": 7, "message": "take my BP tablet", "repeat": "daily", "missed": False}


# ------------------------------------------------------------------ settings
def test_everything_is_off_by_default():
    s = care.settings()
    assert not s["medicine"] and not s["checkin"] and not s["tell_family"] and s["consent_at"] == ""


def test_family_alerts_need_explicit_consent():
    with pytest.raises(PermissionError):
        care.save_settings(tell_family=True)
    assert not care.settings()["tell_family"]
    s = care.save_settings(tell_family=True, consent=True, now=T0)
    assert s["tell_family"] and s["consent_at"] == "2026-12-09T08:00:00"
    s = care.save_settings(tell_family=False)
    assert not s["tell_family"] and s["consent_at"] == ""


@pytest.mark.parametrize("kwargs", [{"checkin_time": "9am"}, {"wait_minutes": 2}, {"wait_minutes": 1000}])
def test_settings_are_validated(kwargs):
    with pytest.raises(ValueError):
        care.save_settings(**kwargs)


def test_care_alert_is_high_risk_messaging():
    assert ACTION_SPECS["care_alert"].risk == RiskLevel.HIGH


# ----------------------------------------------------------- medicine checks
def test_no_question_unless_switched_on():
    assert service(Clock(T0)).reminder_fired(DAILY) is None


def test_daily_reminder_asks_did_you_take_it():
    care.save_settings(medicine=True)
    svc = service(Clock(T0))
    q = svc.reminder_fired(DAILY)
    assert q["kind"] == "medicine" and q["label"] == "take my BP tablet" and q["status"] == "WAITING"
    assert q["deadline_at"] == "2026-12-09T08:30:00"
    assert svc.reminder_fired(DAILY) is None  # one open question per reminder
    assert svc.reminder_fired({**DAILY, "id": 8, "repeat": ""}) is None  # one-off reminders don't ask
    assert svc.reminder_fired({**DAILY, "id": 9, "missed": True}) is None  # nor late ones


def test_label_is_encrypted_on_disk():
    care.save_settings(medicine=True)
    service(Clock(T0)).reminder_fired(DAILY)
    from sqlalchemy import text
    with SessionLocal() as db:
        raw = db.execute(text("select label from care_checks")).scalar_one()
    assert raw.startswith("enc1:") and "tablet" not in raw


def test_answering_closes_the_question():
    care.save_settings(medicine=True)
    clock = Clock(T0)
    svc = service(clock)
    q = svc.reminder_fired(DAILY)
    assert [p["id"] for p in svc.pending()] == [q["id"]]
    out = svc.answer(q["id"], "done")
    assert out["status"] == "CONFIRMED" and svc.pending() == []
    clock.t = T0 + timedelta(hours=2)
    assert svc.overdue() == []


def test_not_yet_asks_again_later_and_only_twice():
    care.save_settings(medicine=True)
    clock = Clock(T0)
    svc = service(clock)
    q = svc.reminder_fired(DAILY)
    clock.t = T0 + timedelta(minutes=20)
    out = svc.answer(q["id"], "later")
    assert out["snoozes"] == 1 and out["deadline_at"] == "2026-12-09T08:50:00"
    assert svc.pending() == []  # hidden for 15 minutes
    clock.t = T0 + timedelta(minutes=36)
    again = svc._questions_due_again()
    assert [a["id"] for a in again] == [q["id"]] and svc._questions_due_again() == []
    svc.answer(q["id"], "later")
    with pytest.raises(ValueError):
        svc.answer(q["id"], "later")


def test_unanswered_without_consent_is_only_recorded():
    care.save_settings(medicine=True)
    agent, calls = make_agent()
    family(agent)
    clock = Clock(T0)
    svc = service(clock, agent)
    svc.reminder_fired(DAILY)
    clock.t = T0 + timedelta(minutes=31)
    [closed] = svc.overdue()
    assert closed["status"] == "MISSED" and "off" in closed["alert_result"]
    assert calls["opened"] == []


def test_unanswered_with_consent_tells_family_through_the_gate():
    care.save_settings(medicine=True, tell_family=True, consent=True)
    agent, calls = make_agent()
    family(agent)
    clock = Clock(T0)
    svc = service(clock, agent)
    svc.reminder_fired(DAILY)
    clock.t = T0 + timedelta(minutes=29)
    assert svc.overdue() == []
    clock.t = T0 + timedelta(minutes=31)
    [closed] = svc.overdue()
    assert closed["status"] == "ALERTED" and "Amma" in closed["alert_result"]
    assert len(calls["opened"]) == 1 and calls["enter"] == 1
    assert "Keerthi" in calls["opened"][0] and "BP%20tablet" in calls["opened"][0]
    with SessionLocal() as db:
        audited = db.query(SecurityAuditEventRecord).filter(SecurityAuditEventRecord.action == "care_alert",
                                                            SecurityAuditEventRecord.source == "care").count()
    assert audited >= 1
    assert svc.overdue() == []  # told once, not every poll


def test_no_messaging_permission_means_no_message():
    care.save_settings(medicine=True, tell_family=True, consent=True)
    agent, calls = make_agent()
    family(agent)
    PermissionManager().revoke("messaging", ["global"])
    clock = Clock(T0)
    svc = service(clock, agent, grant=False)
    svc.reminder_fired(DAILY)
    clock.t = T0 + timedelta(minutes=31)
    [closed] = svc.overdue()
    assert closed["status"] == "MISSED" and "permission" in closed["alert_result"].lower()
    assert calls["opened"] == []


def test_no_emergency_contacts_is_reported_not_crashed():
    care.save_settings(medicine=True, tell_family=True, consent=True)
    agent, calls = make_agent()
    clock = Clock(T0)
    svc = service(clock, agent)
    svc.reminder_fired(DAILY)
    clock.t = T0 + timedelta(minutes=31)
    [closed] = svc.overdue()
    assert closed["status"] == "MISSED" and "emergency contacts" in closed["alert_result"]


# ------------------------------------------------------------ daily check-in
def test_daily_checkin_asked_once_in_its_window():
    care.save_settings(checkin=True, checkin_time="09:00")
    clock = Clock(datetime(2026, 12, 9, 8, 59))
    svc = service(clock)
    assert svc.checkin_due() is None
    clock.t = datetime(2026, 12, 9, 9, 0, 20)
    q = svc.checkin_due()
    assert q["kind"] == "checkin" and q["label"] == "Are you okay?"
    clock.t = datetime(2026, 12, 9, 9, 5)
    assert svc.checkin_due() is None
    clock.t = datetime(2026, 12, 10, 9, 1)
    assert svc.checkin_due() is not None


def test_checkin_skipped_when_pc_was_off_all_morning():
    care.save_settings(checkin=True, checkin_time="09:00")
    assert service(Clock(datetime(2026, 12, 9, 19, 0))).checkin_due() is None


def test_i_need_help_is_recorded():
    care.save_settings(checkin=True)
    svc = service(Clock(datetime(2026, 12, 9, 9, 0)))
    q = svc.checkin_due()
    assert svc.answer(q["id"], "help")["status"] == "HELP"


def test_unanswered_checkin_message_wording():
    care.save_settings(checkin=True, tell_family=True, consent=True, wait_minutes=10)
    agent, calls = make_agent()
    family(agent)
    clock = Clock(datetime(2026, 12, 9, 9, 0))
    svc = service(clock, agent)
    svc.checkin_due()
    clock.t = datetime(2026, 12, 9, 9, 11)
    [closed] = svc.overdue()
    assert closed["status"] == "ALERTED"
    assert "Are%20you%20okay" in calls["opened"][0]


# ------------------------------------------------------------- end to end
def test_reminder_service_hands_daily_reminders_to_care():
    care.save_settings(medicine=True)
    clock = Clock(T0)
    bus = Bus()
    svc = CareService(bus, clock=clock)
    reminders = ReminderService(bus, clock=clock)
    reminders.listeners.append(svc.on_reminders)
    with SessionLocal() as db:
        db.add(ReminderRecord(message="take my BP tablet", due_at=T0, repeat="daily"))
        db.commit()
    asyncio.run(reminders.tick())
    types = [e["type"] for e in bus.events]
    assert types == ["reminder", "care_question"]
    assert bus.events[1]["label"] == "take my BP tablet"


def test_api_requires_consent_and_lists_pending():
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app)
    token = client.get("/api/session").json()["token"]
    h = {"X-AION-Token": token}
    r = client.post("/api/care/settings", json={"tell_family": True}, headers=h)
    assert r.status_code == 409
    r = client.post("/api/care/settings", json={"tell_family": True, "consent": True, "medicine": True}, headers=h)
    assert r.status_code == 200 and r.json()["tell_family"]
    assert client.get("/api/care/pending", headers=h).json() == {"pending": []}
    assert client.post("/api/care/999/answer", json={"answer": "done"}, headers=h).status_code == 404
    assert client.post("/api/care/999/answer", json={"answer": "maybe"}, headers=h).status_code == 422
    with SessionLocal() as db:
        consent = db.query(SecurityAuditEventRecord).filter(SecurityAuditEventRecord.event_type == "consent").count()
    assert consent >= 1
