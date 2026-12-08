"""Offline speech engine routing and the local-AI fallback (fakes only: no microphone, no model, no network)."""

from __future__ import annotations

import json
import sys
import types

import pytest

from backend.services import offline_speech
from backend.services.llm import local_ai
from backend.services.llm.interpreter import GoalInterpreter
from backend.services.voice import NothingHeard, VoiceError, VoiceService


# ------------------------------------------------------------ offline speech
def test_offline_engine_transcribes_on_this_pc(monkeypatch):
    calls = []
    monkeypatch.setattr(offline_speech, "transcribe", lambda pcm, rate, lang: calls.append(lang) or "open whatsapp")
    out = VoiceService()._recognise(b"\0\0" * 1600, "ta-IN", "offline")
    assert out == {"text": "open whatsapp", "language": "ta-IN", "engine": "offline"} and calls == ["ta-IN"]


def test_offline_silence_is_nothing_heard(monkeypatch):
    monkeypatch.setattr(offline_speech, "transcribe", lambda *a: " . ")
    with pytest.raises(NothingHeard):
        VoiceService()._recognise(b"\0\0" * 1600, "en-IN", "offline")


def _fake_google(monkeypatch, error_name):
    sr = types.ModuleType("speech_recognition")

    class RequestError(Exception):
        pass

    class UnknownValueError(Exception):
        pass

    class Recognizer:
        def recognize_google(self, audio, language):
            raise RequestError("no internet")

    sr.RequestError, sr.UnknownValueError, sr.Recognizer = RequestError, UnknownValueError, Recognizer
    sr.AudioData = lambda pcm, rate, width: object()
    monkeypatch.setitem(sys.modules, "speech_recognition", sr)


def test_no_internet_falls_back_to_offline_when_downloaded(monkeypatch):
    _fake_google(monkeypatch, "RequestError")
    monkeypatch.setattr(offline_speech, "ready", lambda: True)
    monkeypatch.setattr(offline_speech, "transcribe", lambda *a: "what time is it")
    out = VoiceService()._recognise(b"\0\0" * 1600, "en-IN", "online")
    assert out["text"] == "what time is it" and out["engine"] == "offline (no internet)"


def test_no_internet_without_offline_model_explains(monkeypatch):
    _fake_google(monkeypatch, "RequestError")
    monkeypatch.setattr(offline_speech, "ready", lambda: False)
    with pytest.raises(VoiceError, match="offline voice"):
        VoiceService()._recognise(b"\0\0" * 1600, "en-IN", "online")


# ------------------------------------------------------------------ local AI
class FakeClient:
    def __init__(self, command):
        self.command, self.sent = command, None

    def post(self, path, json):  # noqa: A002 - mirrors httpx
        self.sent = (path, json)
        reply = {"message": {"content": __import__("json").dumps({"command": self.command})}}
        return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: reply)


@pytest.mark.parametrize("command, expected", [
    ("increase the brightness", "increase the brightness"),
    ("play relaxing songs.", "play relaxing songs"),
    ("", None),
    ("open cmd", None),                      # a shell
    ("delete my downloads folder", None),   # not a known command form
    ("open notepad; del C:\\Windows", None),
    ("run powershell -c whoami", None),
])
def test_rewrite_only_returns_safe_known_commands(command, expected):
    assert local_ai.rewrite("anything", client=FakeClient(command)) == expected


def test_rewrite_sends_request_to_local_model_only():
    client = FakeClient("what time is it")
    local_ai.rewrite("ennaku time sollu", client=client)
    path, body = client.sent
    assert path == "/api/chat" and body["format"] == "json" and body["stream"] is False
    assert local_ai.OLLAMA_URL.startswith("http://127.0.0.1")


def test_unclear_request_is_rephrased_then_planned_by_the_rules(monkeypatch):
    monkeypatch.setattr(local_ai, "enabled", lambda: True)
    monkeypatch.setattr(local_ai, "rewrite", lambda goal: "increase the brightness")
    plan = GoalInterpreter(provider=None).interpret("it is too dark to read anything here")
    assert [t.action for t in plan.tasks] == ["set_brightness"]
    assert "local AI" in plan.goal


def test_local_ai_off_keeps_the_old_behaviour(monkeypatch):
    monkeypatch.setattr(local_ai, "rewrite", lambda goal: pytest.fail("must not be called"))
    plan = GoalInterpreter(provider=None, use_local_ai=False).interpret("it is too dark to read anything here")
    assert plan.tasks[0].action != "set_brightness"


def test_tests_never_enable_local_ai():
    assert local_ai.enabled() is False
