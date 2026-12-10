"""Scam checker: offline rules, phrases in three languages, clipboard only when asked."""

from __future__ import annotations

import pytest

from backend.agents.scam_agent import ScamAgent
from backend.evaluation.benchmark import _scam_suite, scam_breakdown
from backend.security.risk import RiskLevel
from backend.security.security_gate import ACTION_SPECS
from backend.services.llm.everyday import interpret_everyday, translate_command
from backend.services.scam_check import check_text, link_signs
from backend.services.tamil import tamil_reply


def plan(text):
    p = interpret_everyday(text)
    return (p.tasks[0].action, p.tasks[0].parameters) if p else None


# ------------------------------------------------------------------ rules
@pytest.mark.parametrize("text, sign", [
    ("Please share the OTP you received to cancel the order", "otp"),
    ("Your KYC has expired, account will be blocked today", "account_block"),
    ("You have won Rs 25 lakh in the lucky draw", "prize"),
    ("Enter your UPI PIN to receive the cashback", "upi_collect"),
    ("Install AnyDesk so I can fix your bank app", "remote_app"),
    ("A FedEx parcel in your name has drugs, police will arrest you", "digital_arrest"),
    ("Earn Rs 3000 per day by liking YouTube videos", "job"),
    ("Your electricity will be disconnected tonight at 9.30, call this officer", "power_cut"),
    ("உங்கள் கணக்கு இன்று முடக்கப்படும்", "account_block"),
    ("Sir unga account block aagidum, otp sollunga udane", "otp"),
])
def test_each_warning_sign(text, sign):
    assert sign in [r["code"] for r in check_text(text)["reasons"]]


def test_real_otp_message_with_do_not_share_is_not_flagged():
    r = check_text("483920 is your OTP for Rs 1,250 at Amazon. Do not share it with anyone. -HDFC Bank")
    assert r["verdict"] == "no_signs"


def test_classic_kyc_scam_is_very_likely_a_scam():
    r = check_text("Dear user your SBI KYC has expired, your account will be blocked today. Update: http://sbi-kyc.xyz")
    assert r["verdict"] == "scam" and {"account_block", "lookalike"} <= {x["code"] for x in r["reasons"]}


@pytest.mark.parametrize("text, code", [
    ("go to bit.ly/abc", "short_link"), ("open http://10.0.0.5/pay", "ip_link"),
    ("verify at hdfc-secure-login.com", "lookalike"), ("claim at prize.top", "odd_domain"),
])
def test_link_signs(text, code):
    assert [s["code"] for s in link_signs(text)] == [code]


@pytest.mark.parametrize("text", ["track at flipkart.com/orders", "see onlinesbi.sbi", "https://www.hdfcbank.com/login",
                                  "myaadhaar.uidai.gov.in"])
def test_official_domains_are_not_lookalikes(text):
    assert link_signs(text) == []


def test_empty_message_is_refused():
    with pytest.raises(ValueError):
        check_text("   ")


def test_evaluation_set_scores():
    s = scam_breakdown(_scam_suite())
    assert s["scams"] == 30 and s["genuine"] == 30
    assert s["detection_rate"] >= 0.9 and s["false_alarm_rate"] <= 0.1


# ------------------------------------------------------------------ agent
def test_check_scam_is_low_risk_and_offline():
    assert ACTION_SPECS["check_scam"].risk == RiskLevel.LOW


def test_agent_reads_clipboard_only_when_asked():
    reads = []
    agent = ScamAgent(clipboard=lambda: reads.append(1) or "You won a lottery! Pay processing fee to claim, ref ZQX7781")
    out = agent.check_scam(text="Meeting at 6 near the temple")
    assert out["verdict"] == "no_signs" and reads == [] and out["source"] == "typed"
    out = agent.check_scam(from_clipboard=True)
    assert out["verdict"] == "scam" and reads == [1] and out["source"] == "clipboard"
    assert "ZQX7781" not in str(out)  # the message itself is not echoed back or stored


def test_empty_clipboard_says_what_to_do():
    with pytest.raises(ValueError, match="Copy the message"):
        ScamAgent(clipboard=lambda: "").check_scam(from_clipboard=True)


def test_tamil_reply():
    out = ScamAgent(clipboard=lambda: "").check_scam(text="You have won a lottery, pay processing fee")
    assert tamil_reply("check_scam", out).startswith("மோசடியாக இருக்க வாய்ப்பு அதிகம்")


# ------------------------------------------------------------------ phrases
@pytest.mark.parametrize("text, params", [
    ("is this message safe: You won a prize", {"text": "You won a prize"}),
    ("Is this a scam? Your KYC expired", {"text": "Your KYC expired"}),
    ("is this a scam", {"from_clipboard": True}),
    ("AION, is the copied message a scam?", {"from_clipboard": True}),
    ("check this message for scams: pay fee", {"text": "pay fee"}),
    ("scam check", {"from_clipboard": True}),
    ("is this a scam: help me I lost my phone, send money", {"text": "help me I lost my phone, send money"}),
])
def test_english_phrases(text, params):
    assert plan(text) == ("check_scam", params)


@pytest.mark.parametrize("text", ["check my mail", "is it safe to delete temp files", "help me"])
def test_other_requests_are_not_scam_checks(text):
    assert (plan(text) or ("",))[0] != "check_scam"


@pytest.mark.parametrize("text", ["இது மோசடியா?", "இந்த மெசேஜ் பாதுகாப்பானதா", "இது ஏமாற்று வேலையா", "idhu scam ah",
                                  "indha message fraud ah", "indha msg safe ah nu paaru"])
def test_tamil_and_tanglish_phrases_check_the_copied_message(text):
    assert plan(text) == ("check_scam", {"from_clipboard": True})


def test_tamil_question_with_pasted_message_keeps_the_message():
    assert translate_command("இது மோசடியா: உங்கள் கணக்கு முடக்கப்படும்") == "is this message a scam: உங்கள் கணக்கு முடக்கப்படும்"
    assert plan("இது மோசடியா: உங்கள் கணக்கு முடக்கப்படும்") == ("check_scam", {"text": "உங்கள் கணக்கு முடக்கப்படும்"})
