"""Tamil assistance: spoken Tamil -> the planner's English commands, and replies in Tamil."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from backend.services.llm.everyday import interpret_everyday, translate_command
from backend.services.tamil import strip_tamil_wake, tamil_reply, translate_tamil


@pytest.mark.parametrize("tamil, english", [
    ("வாட்ஸ்அப் திற", "open whatsapp"),
    ("வாட்ஸ்அப்பை ஓபன் பண்ணு", "open whatsapp"),
    ("கால்குலேட்டர் திற", "open calculator"),
    ("செட்டிங்ஸ்க்கு போ", "go to settings"),
    ("கீழே போ", "scroll down"),
    ("பின்னால் போ", "go back"),
    ("பாட்டு போடு", "play music"),
    ("அடுத்த பாட்டு", "next song"),
    ("பாட்டை நிறுத்து", "pause music"),
    ("சத்தம் கூட்டு", "volume up"),
    ("வால்யூம் 40 வை", "set volume to 40"),
    ("வெளிச்சம் குறை", "brightness down"),
    ("டார்க் மோட் ஆன் பண்ணு", "turn on dark mode"),
    ("ஸ்கிரீன்ஷாட் எடு", "take a screenshot"),
    ("5 நிமிட டைமர் வை", "set a 5 minute timer"),
    ("என் குறிப்புகளைக் காட்டு", "show my notes"),
    ("நேரம் என்ன", "what time is it"),
    ("என் கணினி பற்றி சொல்லு", "tell me about my pc"),
    ("சென்னை வானிலை", "weather in Chennai"),
    ("25 பெருக்கல் 4 எவ்வளவு", "what is 25 times 4"),
    ("சேவ் கிளிக் பண்ணு", "click save"),
    ("ஆமா", "yes"), ("வேண்டாம்", "no"),
    ("கேட்பதை நிறுத்து", "stop listening"),
    ("உதவி", "what can i say"),
])
def test_everyday_tamil_commands(tamil, english):
    assert translate_command(tamil) == english


def test_tamil_words_in_requests_are_kept():
    assert translate_command("10 நிமிடம் கழித்து தண்ணீர் குடிக்க நினைவூட்டு") == "remind me in 10 minutes to தண்ணீர் குடிக்க"
    assert translate_command("மாலை 5 மணிக்கு அம்மாவுக்கு போன் பண்ண நினைவூட்டு") == "remind me at 5 pm to அம்மாவுக்கு போன் பண்ண"
    assert translate_command("பால் முட்டை ஷாப்பிங் லிஸ்ட்ல சேர்") == "add பால் முட்டை to my shopping list"
    assert translate_command("ரயில் நேரம் கூகுள்ல தேடு") == "search google for ரயில் நேரம்"
    assert translate_command("இளையராஜா பாட்டு போடு") == "play இளையராஜா songs"


def test_tamil_commands_reach_the_right_agent():
    now = datetime(2026, 12, 6, 10, 0)
    cases = {
        "வாட்ஸ்அப் திற": "open_application",
        "சத்தம் கூட்டு": "set_volume",
        "10 நிமிடம் கழித்து தண்ணீர் குடிக்க நினைவூட்டு": "set_reminder",
        "நாளை காலை 7 மணிக்கு நினைவூட்டு மருந்து சாப்பிட": "set_reminder",
        "பால் முட்டை ஷாப்பிங் லிஸ்ட்ல சேர்": "add_note",
        "விஜய் பாடல் யூடியூப்ல போடு": "play_youtube",
        "சென்னை வானிலை": "get_weather",
    }
    for tamil, action in cases.items():
        plan = interpret_everyday(tamil, now=now)
        assert plan is not None and plan.tasks[0].action == action, tamil
    reminder = interpret_everyday("10 நிமிடம் கழித்து தண்ணீர் குடிக்க நினைவூட்டு", now=now).tasks[0].parameters
    assert reminder["message"].startswith("தண்ணீர்")
    tomorrow = interpret_everyday("நாளை காலை 7 மணிக்கு நினைவூட்டு மருந்து சாப்பிட", now=now).tasks[0].parameters
    assert tomorrow["due_at"].startswith("2026-12-07T07:00")


def test_wake_word_in_tamil_is_kept_for_hands_free():
    assert strip_tamil_wake("ஐயன் வாட்ஸ்அப் திற") == (True, "வாட்ஸ்அப் திற")
    assert translate_command("ஹே ஐயன் சத்தம் கூட்டு") == "AION volume up"
    assert translate_command("ஐயன்") == "AION"
    assert translate_command("வணக்கம் எப்படி இருக்கீங்க") == "வணக்கம் எப்படி இருக்கீங்க"  # not a command: unchanged


def test_unknown_tamil_is_not_guessed():
    assert translate_tamil("இன்று நல்ல நாள்") is None


def test_replies_in_tamil():
    assert tamil_reply("set_volume", {"volume": 40, "muted": False, "previous": {"muted": False}}) == "சத்தம் 40 சதவீதம்."
    assert tamil_reply("open_application", {"opened": "WhatsApp"}) == "WhatsApp திறக்கப்பட்டது."
    assert "யூடியூபில்" in tamil_reply("play_music", {"source": "youtube", "query": "விஜய்"})
    due = (datetime.now() + timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0).isoformat()
    text = tamil_reply("set_reminder", {"reminder": {"due_at": due, "message": "அம்மாவுக்கு போன்"}})
    assert "நாளை மாலை 5 மணிக்கு" in text and "அம்மாவுக்கு போன்" in text
    assert "மதிப்பெண் 92" in tamil_reply("system_health", {"health_score": 92, "cpu": {"percent": 10}, "memory": {"percent": 50}})
    assert tamil_reply("set_brightness", {"status": "FAILED"}, ok=False).startswith("இந்தத் திரையின்")
    assert tamil_reply("some_new_action", {}) is None  # English message is used
