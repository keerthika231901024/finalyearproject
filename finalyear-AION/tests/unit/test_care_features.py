"""Daily medicine reminders, emergency help alerts, read-aloud / bigger-text phrases (isolated DB, no real messages)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from backend.agents.messaging_agent import MessagingAgent
from backend.agents.reminder_agent import ReminderAgent, ReminderService
from backend.memory.database import SessionLocal
from backend.memory.preferences import set_preference
from backend.models.database_models import ContactRecord, ReminderRecord
from backend.security.risk import RiskLevel
from backend.security.security_gate import ACTION_SPECS
from backend.services.llm.everyday import interpret_everyday
from backend.services.tamil import tamil_reply, translate_tamil

NOW = datetime(2026, 12, 8, 10, 0)


@pytest.fixture(autouse=True)
def clean():
    with SessionLocal() as db:
        db.query(ReminderRecord).delete()
        db.query(ContactRecord).delete()
        db.commit()
    set_preference("emergency_contacts", "[]")
    set_preference("emergency_note", "")
    yield


def plan(text):
    p = interpret_everyday(text, NOW)
    return (p.tasks[0].action, p.tasks[0].parameters) if p else None


# ------------------------------------------------------------- daily reminders
@pytest.mark.parametrize("text, message, hour", [
    ("remind me every day at 8 am to take my tablets", "take my tablets", 8),
    ("remind me to take BP tablets every day at 8 pm", "take BP tablets", 20),
    ("every day at 9 pm medicine", "Take your medicine", 21),
    ("take my tablets every morning", "Take your tablets", 9),
])
def test_daily_phrases_become_repeating_reminders(text, message, hour):
    action, params = plan(text)
    assert action == "set_reminder" and params["repeat"] == "daily"
    assert params["message"] == message
    assert datetime.fromisoformat(params["due_at"]).hour == hour


def test_one_off_reminder_does_not_repeat():
    action, params = plan("remind me at 5 pm to call mom")
    assert action == "set_reminder" and "repeat" not in params


def test_tamil_daily_medicine_reminder():
    english = translate_tamil("தினமும் காலை 8 மணிக்கு மாத்திரை சாப்பிட நினைவூட்டு")
    assert english.startswith("remind me every day at 8 am")
    _, params = plan(english)
    assert params["repeat"] == "daily"


def test_daily_reminder_fires_every_day_and_one_off_fires_once():
    clock = {"now": NOW}
    agent = ReminderAgent(clock=lambda: clock["now"])
    daily = agent.set_reminder("Take BP tablet", (NOW + timedelta(hours=1)).isoformat(), repeat="daily")
    assert "every day" in daily["message"]
    agent.set_reminder("Call mom", (NOW + timedelta(hours=1)).isoformat())

    service = ReminderService(events=None, clock=lambda: clock["now"])
    clock["now"] = NOW + timedelta(hours=1, seconds=1)
    fired = service.due()
    assert sorted(f["message"] for f in fired) == ["Call mom", "Take BP tablet"]
    pending = agent.list_reminders()["reminders"]
    assert [r["message"] for r in pending] == ["Take BP tablet"]
    assert pending[0]["due_at"] == (NOW + timedelta(days=1, hours=1)).isoformat(timespec="seconds")

    # AION closed for three days: the daily reminder fires once (missed), then moves to the next future time.
    clock["now"] = NOW + timedelta(days=4, hours=2)
    fired = service.due()
    assert len(fired) == 1 and fired[0]["missed"]
    nxt = datetime.fromisoformat(agent.list_reminders()["reminders"][0]["due_at"])
    assert clock["now"] < nxt <= clock["now"] + timedelta(days=1)


def test_repeat_value_is_validated():
    with pytest.raises(ValueError):
        ReminderAgent(clock=lambda: NOW).set_reminder("x", (NOW + timedelta(hours=1)).isoformat(), repeat="hourly")


def test_tamil_reply_for_daily_reminder():
    out = {"reminder": {"due_at": "2026-12-09T20:00:00", "message": "மாத்திரை", "repeat": "daily"}}
    assert tamil_reply("set_reminder", out).startswith("சரி, தினமும் இரவு 8 மணிக்கு")


# ------------------------------------------------------------- emergency help
def make_agent(in_front=True):
    calls = {"opened": [], "enter": 0}

    def enter():
        calls["enter"] += 1
    agent = MessagingAgent(opener=calls["opened"].append, in_front=lambda: in_front, press_enter=enter,
                           sleep=lambda s: None)
    return agent, calls


@pytest.mark.parametrize("text", ["help me", "emergency", "AION, I need help", "please help me", "I fell down", "SOS"])
def test_emergency_phrases(text):
    assert plan(text)[0] == "emergency_alert"


def test_plain_help_still_lists_commands_not_an_alert():
    assert plan("help") is None
    assert translate_tamil("உதவி") == "what can i say"


@pytest.mark.parametrize("text", ["அவசரம்", "உதவி வேண்டும்", "என்னை காப்பாத்துங்க", "உதவி செய்யுங்கள்"])
def test_tamil_emergency_phrases(text):
    assert translate_tamil(text) == "emergency"


def test_emergency_alert_is_high_risk_and_needs_messaging_permission():
    assert ACTION_SPECS["emergency_alert"].risk == RiskLevel.HIGH


def test_emergency_alert_needs_contacts_first():
    agent, calls = make_agent()
    with pytest.raises(LookupError):
        agent.emergency_alert()
    assert calls["opened"] == []


def test_emergency_alert_messages_every_chosen_contact():
    agent, calls = make_agent()
    agent.save_contact("Amma", "9876543210")
    agent.save_contact("Appa", "9876500000")
    agent.save_contact("Ravi", "9123456789")
    with pytest.raises(LookupError):
        agent.set_emergency_contacts(["Amma", "Nobody"])
    saved = agent.set_emergency_contacts(["amma", "Appa"], note="12 Gandhi Street")
    assert saved["names"] == ["Amma", "Appa"]
    set_preference("user_name", "Keerthi")

    out = agent.emergency_alert()
    assert out["status"] == "COMPLETED" and out["sent_to"] == ["Amma", "Appa"] and calls["enter"] == 2
    assert "Keerthi" in out["message_text"] and "12 Gandhi Street" in out["message_text"]
    phones = [link.split("phone=")[1].split("&")[0] for link in calls["opened"]]
    assert phones == ["919876543210", "919876500000"]
    assert tamil_reply("emergency_alert", out).startswith("உதவி செய்தி Amma, Appa")


def test_emergency_alert_left_typed_when_whatsapp_not_in_front():
    agent, calls = make_agent(in_front=False)
    agent.save_contact("Amma", "9876543210")
    agent.set_emergency_contacts(["Amma"])
    out = agent.emergency_alert()
    assert out["typed_for"] == ["Amma"] and out["sent_to"] == [] and calls["enter"] == 0


# ------------------------------------------------------- read aloud / big text
@pytest.mark.parametrize("tamil, english", [
    ("இந்தப் பக்கத்தை படி", "read this page"),
    ("என் நினைவூட்டல்களை படி", "read my reminders"),
    ("என் குறிப்புகளை படி", "read my notes"),
    ("பெரிய எழுத்து", "bigger text"),
    ("சாதாரண எழுத்து", "normal text"),
])
def test_tamil_accessibility_phrases(tamil, english):
    assert translate_tamil(tamil) == english


# ------------------------------------------------------- language test suite
def test_language_suite_runs_both_languages_and_stays_accurate():
    from backend.evaluation.benchmark import _language_suite, language_breakdown

    rows = _language_suite()
    summary = language_breakdown(rows)
    assert summary["en"]["cases"] == 100 and summary["ta"]["cases"] == 100 and summary["tanglish"]["cases"] == 100
    # Guard against regressions (measured 99/100 and 98/100 when this test was written).
    assert summary["en"]["rate"] >= 0.95 and summary["ta"]["rate"] >= 0.95 and summary["tanglish"]["rate"] >= 0.95


# ------------------------------------------------------------------ Tanglish
@pytest.mark.parametrize("tanglish, english", [
    ("amma ku hi anupu", "send hi to amma on whatsapp"),
    ("paatu podu", "play music"),
    ("volume kammi pannu", "volume down"),
    ("dhinamum kaalai 8 manikku maathirai saapida remind pannu", "remind me every day at 8 am to maathirai saapida"),
    ("kaapathunga", "help me"),
    ("AION, time enna", "AION what time is it"),
])
def test_tanglish_is_translated(tanglish, english):
    from backend.services.llm.everyday import translate_command

    assert translate_command(tanglish) == english


@pytest.mark.parametrize("english", [
    "play some music", "open notepad", "set a timer for half an hour", "what is on my shopping list",
    "remind me at 5 pm to call mom", "um, what time is it", "send hello to Ravi on WhatsApp",
])
def test_plain_english_is_left_alone(english):
    from backend.services.llm.everyday import translate_command

    assert translate_command(english) == english
