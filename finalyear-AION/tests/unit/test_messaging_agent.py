"""WhatsApp messaging: contacts, the click-to-chat link, pressing Enter only when WhatsApp is in front.
Nothing is sent: the opener and the key press are stand-ins."""

from __future__ import annotations

from urllib.parse import unquote

import pytest

from backend.agents.messaging_agent import MessagingAgent, contact_key, find_contact, normalise_phone
from backend.memory.database import SessionLocal
from backend.models.database_models import ContactRecord
from backend.security.security_gate import ACTION_SPECS
from backend.security.risk import RiskLevel


@pytest.fixture(autouse=True)
def no_contacts():
    with SessionLocal() as db:
        db.query(ContactRecord).delete()
        db.commit()
    yield


def make(in_front=True):
    calls = {"opened": [], "enter": 0}

    def enter():
        calls["enter"] += 1
    agent = MessagingAgent(opener=calls["opened"].append, in_front=lambda: in_front, press_enter=enter,
                           sleep=lambda s: None)
    return agent, calls


def test_names_and_numbers_are_normalised():
    assert contact_key("my Amma's") == "amma"
    assert contact_key("அம்மாவுக்கு") == "amma"
    assert normalise_phone("98765 43210") == "919876543210"
    assert normalise_phone("+91 98765-43210") == "919876543210"
    assert normalise_phone("09876543210") == "919876543210"
    with pytest.raises(ValueError):
        normalise_phone("12345")


def test_send_to_saved_contact_presses_enter_when_whatsapp_is_in_front():
    agent, calls = make(in_front=True)
    agent.save_contact("Amma", "98765 43210")
    out = agent.send_whatsapp("my amma", "hi, I will be late")
    assert out["sent"] is True and calls["enter"] == 1
    link = calls["opened"][0]
    assert link.startswith("whatsapp://send?phone=919876543210&text=")
    assert unquote(link.split("text=")[1]) == "hi, I will be late"


def test_message_is_left_typed_when_whatsapp_is_not_in_front():
    agent, calls = make(in_front=False)
    agent.save_contact("Appa", "9876501234")
    out = agent.send_whatsapp("appa", "reached home")
    assert out["sent"] is False and calls["enter"] == 0
    assert "Press Enter" in out["message"]


def test_unknown_contact_is_not_guessed():
    agent, calls = make()
    with pytest.raises(LookupError, match="number"):
        agent.send_whatsapp("bob", "hi")
    assert calls["opened"] == []


def test_tamil_name_finds_the_english_contact_and_contacts_can_be_removed():
    agent, _ = make()
    agent.save_contact("Amma", "9876543210")
    assert find_contact("அம்மா")["phone"] == "919876543210"
    assert len(agent.list_contacts()["contacts"]) == 1
    agent.remove_contact("amma")
    assert find_contact("amma") is None


def test_sending_is_high_risk_and_contacts_are_not():
    assert ACTION_SPECS["send_whatsapp"].risk == RiskLevel.HIGH
    assert ACTION_SPECS["save_contact"].risk == RiskLevel.LOW
