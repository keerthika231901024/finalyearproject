"""Everyday agents: music, apps, PC settings, reminders, notes, quick answers.

Nothing here changes the real PC: players, browsers, key presses, audio,
brightness and theme are replaced by recording stand-ins.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.agents.application_agent import ApplicationAgent, is_blocked
from backend.agents.media_agent import MediaAgent, youtube_search_url
from backend.agents.notes_agent import NotesAgent
from backend.agents.reminder_agent import ReminderAgent, ReminderService
from backend.agents.settings_agent import SettingsAgent
from backend.agents.web_info_agent import WebInfoAgent, site_url
from backend.automation.undo_journal import inverse_steps
from backend.services.llm.everyday import interpret_everyday, parse_when, translate_command

NOW = datetime(2026, 12, 6, 14, 0, 0)


# ---------------------------------------------------------------- interpretation
@pytest.mark.parametrize("goal, action, params", [
    ("go and play music", "play_music", {"query": ""}),
    ("please play some Ilaiyaraaja songs", "play_music", {"query": "Ilaiyaraaja"}),
    ("play believer on youtube", "play_youtube", {"query": "believer"}),
    ("pause the music", "media_control", {"command": "play_pause"}),
    ("next song", "media_control", {"command": "next"}),
    ("volume up", "set_volume", {"change": 10}),
    ("turn the volume down by 20", "set_volume", {"change": -20}),
    ("set volume to 40", "set_volume", {"level": 40}),
    ("mute", "set_volume", {"mute": True}),
    ("unmute the sound", "set_volume", {"mute": False}),
    ("brightness 60", "set_brightness", {"level": 60}),
    ("turn on dark mode", "set_dark_mode", {"enabled": True}),
    ("switch to light mode", "set_dark_mode", {"enabled": False}),
    ("open bluetooth settings", "open_settings_page", {"page": "bluetooth"}),
    ("open WhatsApp", "open_application", {"name": "WhatsApp"}),
    ("open youtube", "open_website", {"url": "https://www.youtube.com"}),
    ("set a 10 minute timer", "set_timer", {"minutes": 10.0}),
    ("show my reminders", "list_reminders", {}),
    ("note buy milk", "add_note", {"text": "buy milk", "list_name": "notes"}),
    ("add eggs and bread to my shopping list", "add_note", {"text": "eggs and bread", "list_name": "shopping"}),
    ("remove eggs from my shopping list", "remove_note", {"text": "eggs", "list_name": "shopping"}),
    ("weather in Chennai", "get_weather", {"city": "chennai"}),
    ("what time is it", "current_time", {}),
    ("what is 15% of 2400", "calculate", {"expression": "15% of 2400"}),
    ("google best phones under 20000", "google_search", {"query": "best phones under 20000"}),
    # Tamil and Hindi everyday commands
    ("பாட்டு போடு", "play_music", {"query": ""}),
    ("சத்தம் குறை", "set_volume", {"change": -10}),
    ("WhatsApp திற", "open_application", {"name": "WhatsApp"}),
    ("गाना बजाओ", "play_music", {"query": ""}),
    ("आवाज़ बढ़ाओ", "set_volume", {"change": 10}),
])
def test_everyday_requests_are_understood(goal, action, params, fake_home):
    plan = interpret_everyday(goal, now=NOW)
    assert plan is not None, goal
    task = plan.tasks[0]
    assert task.action == action
    for key, value in params.items():
        assert task.parameters[key] == value, (goal, task.parameters)


@pytest.mark.parametrize("goal", [
    "show me videos larger than 1 gb in videos", "find audio files in Downloads", "open Downloads",
    "Open Chrome and search for AION research papers", "organize my downloads", "how is my pc doing",
    "summarize report.pdf", "what is taking space in Downloads", "remind me to call mom",
])
def test_other_requests_are_left_to_the_other_agents(goal, fake_home):
    assert interpret_everyday(goal, now=NOW) is None


def test_reminder_times():
    assert parse_when("in 10 minutes", NOW) == NOW + timedelta(minutes=10)
    assert parse_when("at 5 pm", NOW) == NOW.replace(hour=17, minute=0)
    assert parse_when("at 9:30 am", NOW) == (NOW + timedelta(days=1)).replace(hour=9, minute=30)  # already past
    assert parse_when("tomorrow at 7", NOW) == (NOW + timedelta(days=1)).replace(hour=19, minute=0)
    assert parse_when("tonight", NOW) == NOW.replace(hour=20, minute=0)
    plan = interpret_everyday("remind me at 5 pm to call mom", now=NOW)
    assert plan.tasks[0].parameters == {"message": "call mom", "due_at": "2026-12-06T17:00:00"}


def test_translation_leaves_english_alone():
    assert translate_command("play music") == "play music"
    assert translate_command("அடுத்த பாட்டு") == "next song"


# ---------------------------------------------------------------------- music
def _music(home: Path) -> Path:
    music = home / "Music"
    for rel in ("Ilaiyaraaja/Ilamai Itho.mp3", "Ilaiyaraaja/Raja Raja Chozhan.mp3",
                "Imagine Dragons/Believer.mp3", "AR Rahman/Jai Ho.m4a", "notes.txt"):
        (music / rel).parent.mkdir(parents=True, exist_ok=True)
        (music / rel).write_bytes(b"\0")
    return music


def test_play_music_plays_local_songs_by_artist(fake_home):
    launched, opened = [], []
    agent = MediaAgent(launcher=launched.append, browser=opened.append, fetch=lambda url: "")
    music = _music(fake_home)
    out = agent.play_music("ilaiyaraaja", str(music), youtube_search_url("ilaiyaraaja"))
    assert out["status"] == "COMPLETED" and out["source"] == "local" and out["count"] == 2
    playlist = Path(launched[0]).read_text(encoding="utf-8")
    assert "Ilamai Itho.mp3" in playlist and "Believer" not in playlist
    assert opened == []

    everything = agent.play_music("", str(music))
    assert everything["count"] == 4  # audio files only, notes.txt ignored


def test_play_music_falls_back_to_youtube_when_not_on_the_pc(fake_home):
    opened = []
    page = 'xx "videoId":"dQw4w9WgXcQ" yy'
    agent = MediaAgent(launcher=lambda p: None, browser=opened.append, fetch=lambda url: page)
    out = agent.play_music("some song nobody has", str(_music(fake_home)), youtube_search_url("some song nobody has"))
    assert out["source"] == "youtube" and opened == ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]
    # Without a fallback (not allowed by the plan), nothing is opened.
    out = MediaAgent(launcher=lambda p: None, browser=opened.append).play_music("nothing", str(fake_home / "Music"))
    assert out["status"] == "FAILED" and len(opened) == 1


def test_media_keys(fake_home):
    keys = []
    agent = MediaAgent(key_press=keys.append)
    agent.media_control("next")
    agent.media_control("play_pause")
    assert keys == [0xB0, 0xB3]
    with pytest.raises(ValueError):
        agent.media_control("format c:")


# ----------------------------------------------------------------------- apps
APPS = [{"name": "WhatsApp", "app_id": "5319275A.WhatsAppDesktop!App"}, {"name": "Word", "app_id": "Microsoft.Office.WINWORD"},
        {"name": "WordPad", "app_id": "wordpad"}, {"name": "Visual Studio Code", "app_id": "code"},
        {"name": "Calculator", "app_id": "Microsoft.WindowsCalculator!App"}]


def test_apps_are_found_by_everyday_names():
    launched = []
    agent = ApplicationAgent(discover=lambda: APPS, launcher=launched.append)
    assert agent.open_application("whatsapp")["opened"] == "WhatsApp"
    assert agent.open_application("word")["opened"] == "Word"  # not WordPad
    assert agent.open_application("vs code")["opened"] == "Visual Studio Code"
    assert agent.open_application("calc")["opened"] == "Calculator"
    assert launched == ["5319275A.WhatsAppDesktop!App", "Microsoft.Office.WINWORD", "code", "Microsoft.WindowsCalculator!App"]
    with pytest.raises(FileNotFoundError):
        agent.open_application("photoshop")


def test_command_line_tools_are_never_opened():
    agent = ApplicationAgent(discover=lambda: APPS + [{"name": "Command Prompt", "app_id": "x\\cmd.exe"}],
                             launcher=lambda a: pytest.fail("must not launch"))
    for name in ("cmd", "command prompt", "powershell", "Windows Terminal", "regedit", "wsl"):
        with pytest.raises(PermissionError):
            agent.open_application(name)
    assert is_blocked("Excel", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
    assert not is_blocked("HP Command Center", "AD2F1837.HPThermalControl!App")


# ------------------------------------------------------------------- settings
class FakeAudio:
    def __init__(self):
        self.level, self.muted = 50, False

    def get(self):
        return self.level, self.muted

    def set(self, level=None, mute=None):
        if level is not None:
            self.level = level
        if mute is not None:
            self.muted = mute
        return self.level, self.muted


class FakeTheme:
    def __init__(self):
        self.dark = False

    def get_dark(self):
        return self.dark

    def set_dark(self, dark):
        self.dark = dark


class NoBrightness:
    def get(self):
        return None


def test_volume_brightness_dark_mode_and_undo_steps(fake_home):
    audio, theme = FakeAudio(), FakeTheme()
    agent = SettingsAgent(audio=audio, brightness=NoBrightness(), theme=theme, opener=lambda u: None)
    out = agent.set_volume(change=70)
    assert out["volume"] == 100 and out["previous"] == {"volume": 50, "muted": False}
    assert inverse_steps("set_volume", {}, out)[0]["parameters"] == {"level": 50, "mute": False}
    assert agent.set_volume(mute=True)["muted"] is True

    out = agent.set_dark_mode(True)
    assert theme.dark is True
    assert inverse_steps("set_dark_mode", {}, out)[0]["parameters"] == {"enabled": False}

    assert agent.set_brightness(level=50)["status"] == "FAILED"  # external monitor: explained, not crashed
    with pytest.raises(ValueError):
        agent.open_settings_page("registry")


def test_screenshot_is_saved_and_undoable(fake_home):
    def grab(path: Path):
        path.write_bytes(b"png")

    out = SettingsAgent(audio=FakeAudio(), theme=FakeTheme(), grabber=grab).take_screenshot(str(fake_home / "Pictures" / "Screenshots"))
    assert Path(out["path"]).is_file()
    assert inverse_steps("take_screenshot", {}, out)[0]["action"] == "discard_created"


# ------------------------------------------------------------ reminders / notes
class Events:
    def __init__(self):
        self.sent = []

    async def publish(self, channel, payload):
        self.sent.append(payload)


def test_reminders_fire_once_and_can_be_cancelled_and_restored():
    import asyncio

    clock = {"now": datetime.now()}
    agent = ReminderAgent(clock=lambda: clock["now"])
    timer = agent.set_timer(1)
    rem = agent.set_reminder("call mom", (clock["now"] + timedelta(hours=2)).isoformat())
    with pytest.raises(ValueError):
        agent.set_reminder("too late", (clock["now"] - timedelta(hours=1)).isoformat())
    assert {r["id"] for r in agent.list_reminders()["reminders"]} >= {timer["reminder_id"], rem["reminder_id"]}

    events = Events()
    service = ReminderService(events, notifier=None, clock=lambda: clock["now"])
    clock["now"] += timedelta(minutes=2)
    fired = asyncio.run(service.tick())
    assert timer["reminder_id"] in [f["id"] for f in fired]
    assert rem["reminder_id"] not in [f["id"] for f in fired]
    assert all(e["type"] == "reminder" for e in events.sent)
    assert asyncio.run(service.tick()) == [] or all(f["id"] != timer["reminder_id"] for f in asyncio.run(service.tick()))

    cancelled = agent.cancel_reminder(rem["reminder_id"])
    steps = inverse_steps("cancel_reminder", {}, cancelled)
    agent.restore_reminder(**steps[0]["parameters"])
    assert rem["reminder_id"] in [r["id"] for r in agent.list_reminders()["reminders"]]
    agent.cancel_reminder(rem["reminder_id"])


def test_notes_and_lists():
    agent = NotesAgent()
    added = agent.add_note("eggs, bread and milk", "Shopping List")
    assert added["list"] == "shopping" and added["items"] == ["eggs", "bread", "milk"]
    shown = agent.show_notes("shopping")
    assert {"eggs", "bread", "milk"} <= {n["text"] for n in shown["notes"]}
    removed = agent.remove_note(text="bread", list_name="shopping")
    assert "bread" not in {n["text"] for n in agent.show_notes("shopping")["notes"]}
    agent.restore_notes(**inverse_steps("remove_note", {}, removed)[0]["parameters"])
    assert "bread" in {n["text"] for n in agent.show_notes("shopping")["notes"]}
    agent.remove_note(list_name="shopping", clear=True)
    assert agent.show_notes("shopping")["notes"] == []


# ---------------------------------------------------------------- quick answers
def test_calculator_is_safe():
    agent = WebInfoAgent()
    assert agent.calculate("15% of 2400")["result"] == 360
    assert agent.calculate("25 times 4")["result"] == 100
    assert agent.calculate("the square root of 144")["result"] == 12
    for attack in ("__import__('os').system('calc')", "open('x').read()", "9**9**9**9"):
        with pytest.raises(ValueError):
            agent.calculate(attack)


def test_weather_uses_public_data_and_reports_unknown_places():
    def fetch(url, params):
        if "geocoding" in url:
            return {"results": [{"name": "Chennai", "admin1": "Tamil Nadu", "country": "India",
                                 "latitude": 13.08, "longitude": 80.27}]} if params["name"] == "Chennai" else {}
        return {"current": {"temperature_2m": 31.2, "apparent_temperature": 35, "weather_code": 2},
                "daily": {"time": ["2026-12-06"], "temperature_2m_max": [32], "temperature_2m_min": [25],
                          "precipitation_probability_max": [40], "weather_code": [61]}}

    agent = WebInfoAgent(fetch_json=fetch, browser=lambda u: None)
    out = agent.get_weather("Chennai")
    assert out["status"] == "COMPLETED" and "31°C" in out["message"] and "40% chance of rain" in out["message"]
    assert agent.get_weather("Atlantis")["status"] == "FAILED"
    assert site_url("youtube") == "https://www.youtube.com" and site_url("example.org") == "https://example.org"


# ----------------------------------------------------------------- security gate
def test_gate_rules_for_everyday_actions(fake_home):
    from backend.main import services

    gate = services.gate
    music = str(fake_home / "Music")
    d = gate.evaluate("play_music", {"query": "x", "directory": music, "fallback_url": youtube_search_url("x")})
    needed = {(r.capability, r.scope) for r in d.requirements}
    assert ("browser_access", "global") in needed and any(c == "file_read" for c, _ in needed)
    assert gate.evaluate("play_music", {"query": "x", "directory": music,
                                        "fallback_url": "http://127.0.0.1:8000/x"}).blocked
    assert gate.evaluate("set_volume", {"change": 10}).allowed  # no permission needed
    assert gate.evaluate("open_application", {"name": "cmd.exe /c del"}).blocked
    assert gate.evaluate("take_screenshot", {"folder": r"C:\Windows\System32"}).blocked


def test_voice_does_not_listen_while_speaking():
    """Listening waits until AION has finished talking, so it never hears its own reply."""
    import threading
    import time

    from backend.services.voice import NothingHeard, VoiceService

    svc = VoiceService()
    started = []

    def fake_record(max_seconds, wait_seconds):
        started.append(time.monotonic())
        raise NothingHeard("nothing")

    svc._record = fake_record  # type: ignore[method-assign]
    svc._speaking.set()
    released = time.monotonic() + 0.5
    threading.Timer(0.5, svc._speaking.clear).start()
    with pytest.raises(NothingHeard):
        svc.listen("en-IN")
    assert started and started[0] >= released
