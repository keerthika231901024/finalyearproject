"""Understanding everyday requests: music, apps, PC settings, reminders, notes,
weather, websites, time and calculations.

Deterministic (no API key needed). Also understands the most common everyday
commands spoken in Tamil and Hindi (see ``translate_command``); other requests
in those languages should be said in English.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

from backend.models.schemas import GoalInterpretation, TaskModel

_LOCATION_WORDS = {"downloads", "desktop", "documents", "pictures", "photos", "music", "videos", "home"}


def _one(goal: str, action: str, agent: str, parameters: dict, depends: list[str] | None = None) -> GoalInterpretation:
    return GoalInterpretation(goal=goal, tasks=[TaskModel(id="task_1", action=action, agent=agent,
                                                          parameters=parameters, depends_on=depends or [])])


_NOT_A_PERSON = re.compile(r"^(me|myself|us|you|aion|desktop|documents?|downloads?|pictures|music|videos|"
                           r"(the |my |a )?(folder|drive|recycle bin|trash|file|pdf|printer)\b.*)$", re.I)


def _clean_who(who: str) -> str:
    who = re.sub(r"\s+(?:on|in|via|through|using|by)\s+whatsapp$|\s*'s\s+whatsapp$|\s+whatsapp$", "", who.strip(), flags=re.I)
    return re.sub(r"^(?:my|our)\s+", "", who, flags=re.I).strip(" ,.:")


def _interpret_messaging(text: str, low: str) -> GoalInterpretation | None:
    """'say hi to Amma', 'message Ravi saying I'll be late', 'save Amma's number as 98765 43210'."""
    from backend.agents.messaging_agent import find_contact

    number = re.search(r"(\+?\d[\d\s-]{8,16}\d)", text)
    if number and re.search(r"\b(save|add|store|remember)\b.*\b(number|contact|phone|mobile)\b|"
                            r"\b(number|phone|mobile)\s+(?:is|as)\b|^(?:save|add|new)\s+contact\b", low):
        rest = (text[:number.start()] + " " + text[number.end():])
        name = re.sub(r"\b(save|add|store|remember|new|contact|number|phone|mobile|whatsapp|is|as|for|the|my|"
                      r"with|under|to|contacts)\b|[:=]", " ", rest, flags=re.I)
        name = " ".join(name.split()).strip(" ,.'")
        name = re.sub(r"\s*'s$", "", name)
        if name:
            return _one(f"Save {name}'s number", "save_contact", "MessagingAgent",
                        {"name": name, "phone": number.group(1)})
    if re.fullmatch(r"(?:show|list|open|see|what are|who are|tell me|read)(?: me)?(?: all)?(?: my)?(?: saved| whatsapp)? "
                    r"(?:contacts|contact list|numbers|saved numbers)", low):
        return _one("Show saved contacts", "list_contacts", "MessagingAgent", {})

    whatsapp = "whatsapp" in low
    who = msg = None
    m = re.fullmatch(r"(?P<verb>say|send|wish|tell)\s+(?P<msg>.+?)\s+to\s+(?P<who>.+?)", text, re.I)
    if m:
        verb = m.group("verb").lower()
        who, msg = _clean_who(m.group("who")), m.group("msg").strip(" \"'“”")
        # "send report.pdf to Desktop" is a file move, not a message.
        if re.search(r"\.\w{2,5}$", msg) or _NOT_A_PERSON.match(who) or (
                verb == "send" and not whatsapp and find_contact(who) is None):
            who = msg = None
    if who is None:
        m = re.fullmatch(r"(?:send\s+(?:a\s+)?(?:whatsapp\s+)?(?:message|msg|text)|message|text|whatsapp|ping)\s+"
                         r"(?:to\s+)?(?P<who>.+?)\s*(?:\s(?:saying|that)\s|:|,)\s*(?P<msg>.+)", text, re.I)
        if m:
            who, msg = _clean_who(m.group("who")), m.group("msg").strip(" \"'“”")
    if who is None:
        m = re.fullmatch(r"tell\s+(?P<who>.+?)\s+(?:on whatsapp\s+)?that\s+(?P<msg>.+)", text, re.I)
        if m:
            who, msg = _clean_who(m.group("who")), m.group("msg").strip(" \"'“”")
    if who and msg and not _NOT_A_PERSON.match(who):
        return _one(f"Send \"{msg}\" to {who} on WhatsApp", "send_whatsapp", "MessagingAgent",
                    {"contact": who, "message": msg})
    return None


def _num(word: str) -> float | None:
    words = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
             "forty five": 45, "fifty": 50, "sixty": 60, "half an": 0.5, "half": 0.5, "a couple of": 2}
    word = word.strip().lower()
    if word in words:
        return float(words[word])
    try:
        return float(word)
    except ValueError:
        return None


# --------------------------------------------------------------- time parsing
_DURATION = re.compile(r"(\d+(?:\.\d+)?|a|an|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|"
                       r"thirty|forty five|forty|fifty|sixty|half an|half|a couple of)\s*"
                       r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)\b", re.I)


def parse_duration_minutes(text: str) -> float | None:
    total = 0.0
    found = False
    for m in _DURATION.finditer(text):
        n = _num(m.group(1))
        if n is None:
            continue
        unit = m.group(2).lower()
        total += n * (1 / 60 if unit.startswith("s") else 60 if unit.startswith("h") else 1440 if unit.startswith("d") else 1)
        found = True
    if re.search(r"\bhalf an hour\b", text, re.I) and not found:
        return 30.0
    return total if found else None


def parse_when(text: str, now: datetime | None = None) -> datetime | None:
    """'in 10 minutes', 'at 5 pm', 'at 17:30', 'tomorrow at 9', 'tonight at 8', 'in the evening'."""
    now = now or datetime.now()
    low = text.lower()
    if re.search(r"\b(in|after)\b", low):
        mins = parse_duration_minutes(low)
        if mins:
            return now + timedelta(minutes=mins)
    day = now.date()
    if re.search(r"\btomorrow\b", low):
        day = (now + timedelta(days=1)).date()
    m = re.search(r"\b(?:at|by|@)\s*(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?", low) \
        or re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)", low)
    hour = minute = None
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        ampm = (m.group(3) or "").replace(".", "")
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        elif not ampm:
            if re.search(r"\b(evening|tonight|night|afternoon)\b", low) and hour < 12:
                hour += 12
            elif hour < 8 and not re.search(r"\bmorning\b", low):
                hour += 12  # "at 5" usually means 5 pm
    else:
        for word, h in (("morning", 9), ("noon", 12), ("afternoon", 15), ("evening", 18), ("tonight", 20), ("night", 21)):
            if re.search(rf"\b{word}\b", low):
                hour, minute = h, 0
                break
    if hour is None or not 0 <= hour <= 23 or not 0 <= (minute or 0) <= 59:
        return None
    due = datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute or 0)
    if due <= now and not re.search(r"\btomorrow\b", low):
        due += timedelta(days=1)
    return due


# ------------------------------------------------------------- multilingual
# Common spoken commands -> English. Recognised text in Tamil/Hindi script (and
# the romanised forms speech recognition sometimes returns).
_TRANSLATIONS: list[tuple[str, str]] = [
    # Tamil
    (r"அடுத்த\s*(பாட்டு|பாடல்)", "next song"), (r"முந்தைய\s*(பாட்டு|பாடல்)", "previous song"),
    (r"(பாட்டு|பாடல்|பாடல்கள்|இசை)\s*(போடு|போடுங்க|ஒலிக்க|பாடு|play)", "play music"),
    (r"^(?P<q>.+?)\s*(பாட்டு|பாடல்)\s*(போடு|போடுங்க)$", "play {q}"),
    (r"(பாட்டை|பாடலை|இசையை)?\s*நிறுத்து", "pause music"),
    (r"(சத்தம்|ஒலி|சவுண்ட்|வால்யூம்)\s*(அதிகம்|அதிகரி|கூட்டு|ஏற்று)", "volume up"),
    (r"(சத்தம்|ஒலி|சவுண்ட்|வால்யூம்)\s*(குறை|குறைக்க|குறைவு)", "volume down"),
    (r"(சத்தம்|ஒலி|சவுண்ட்)\s*(அணை|முடக்கு|இல்லாமல்)|மியூட்", "mute"),
    (r"(நேரம்|டைம்)\s*(என்ன|எவ்வளவு|சொல்லு)", "what time is it"),
    (r"^(?P<c>.+?)\s*வானிலை", "weather in {c}"), (r"வானிலை", "weather"),
    (r"(ஸ்கிரீன்ஷாட்|திரைப்பிடிப்பு)", "take a screenshot"),
    (r"(டார்க்|இருண்ட)\s*(மோட்|பயன்முறை)", "turn on dark mode"),
    (r"(?P<n>\d+)\s*(நிமிடம்|நிமிஷம்|நிமிட)\s*(டைமர்|timer)", "set a {n} minute timer"),
    (r"^(?P<a>.+?)\s*(திற|திறக்க|ஓபன் பண்ணு|open பண்ணு)$", "open {a}"),
    (r"^(?P<t>.+?)\s*(குறித்துக்கொள்|நோட் பண்ணு)$", "note {t}"),
    # Hindi
    (r"अगला\s*गाना", "next song"), (r"पिछला\s*गाना", "previous song"),
    (r"(गाना|गाने|संगीत|म्यूज़िक|म्यूजिक)\s*(बजाओ|बजा दो|चलाओ|लगाओ)", "play music"),
    (r"^(?P<q>.+?)\s*का?\s*गाना\s*(बजाओ|चलाओ|लगाओ)$", "play {q}"),
    (r"(गाना|संगीत)?\s*(रोको|बंद करो)", "pause music"),
    (r"(आवाज़|आवाज|वॉल्यूम)\s*(बढ़ाओ|बढाओ|तेज़ करो|तेज करो)", "volume up"),
    (r"(आवाज़|आवाज|वॉल्यूम)\s*(कम करो|घटाओ|धीमी करो)", "volume down"),
    (r"म्यूट|आवाज़ बंद|आवाज बंद", "mute"),
    (r"(समय|टाइम)\s*(क्या|कितना)", "what time is it"),
    (r"^(?P<c>.+?)\s*(में|का)?\s*मौसम", "weather in {c}"), (r"मौसम", "weather"),
    (r"स्क्रीनशॉट", "take a screenshot"),
    (r"(?P<n>\d+)\s*मिनट\s*(का)?\s*(टाइमर|timer)", "set a {n} minute timer"),
    (r"^(?P<a>.+?)\s*(खोलो|खोल दो|ओपन करो)$", "open {a}"),
    # Romanised
    (r"\b(paattu|pattu|paadal)\s*(podu|podunga)\b", "play music"),
    (r"\bgaana\s*(bajao|chalao|lagao)\b", "play music"),
    (r"\baawaz\s*(badhao|badao)\b", "volume up"), (r"\baawaz\s*kam\s*karo\b", "volume down"),
]


def translate_command(text: str) -> str:
    """English for the most common Tamil/Hindi everyday commands; unchanged otherwise.

    A leading "AION" (in Tamil or English script) is kept as "AION " so hands-free
    mode can still see that the sentence was addressed to AION.
    """
    t = " ".join(text.strip().split())
    from backend.services.tamil import TAMIL, strip_tamil_wake, translate_tamil

    if TAMIL.search(t):
        woke, rest = strip_tamil_wake(t)
        prefix = "AION " if woke else ""
        english = translate_tamil(rest) if rest else ""
        if english is not None:
            return (prefix + english).strip()
        t = rest
        return prefix + _translate_table(t)
    # Tanglish: Tamil typed in English letters ("amma ku hi anupu").
    from backend.services.tanglish import looks_tanglish, translate_tanglish

    woke = re.match(r"^(?:hey\s+|hi\s+|ok\s+)?aion\b[\s,.:!-]*", t, re.I)
    body = t[woke.end():] if woke else t
    if body and looks_tanglish(body):
        english = translate_tanglish(body)
        if english is not None:
            return (("AION " if woke else "") + english).strip()
    return _translate_table(t)


def _translate_table(t: str) -> str:
    if not re.search(r"[஀-௿ऀ-ॿ]|\b(paattu|pattu|paadal|gaana|aawaz)\b", t, re.I):
        return t
    for pattern, english in _TRANSLATIONS:
        m = re.search(pattern, t, re.I)
        if m:
            groups = {k: v.strip() for k, v in m.groupdict().items() if v}
            try:
                return english.format(**groups)
            except KeyError:
                return english
    return t


# --------------------------------------------------------------- interpreter
def _strip_polite(text: str) -> str:
    text = re.sub(r"^(?:hey |hi |ok |okay )?(?:aion[,!]?\s*)?", "", text, flags=re.I)
    text = re.sub(r"^(?:please |can you |could you |would you |will you |i want to |i want you to |i'd like to |"
                  r"go and |just |kindly )+", "", text, flags=re.I)
    return re.sub(r"\s*(?:please|for me|now|thanks|thank you)[.!?]*$", "", text, flags=re.I).strip(" .!?")


# "is this message safe: <pasted message>" - checked on the raw text, before any translation,
# so the pasted message itself is never read as a command.
_SCAM_ASK = re.compile(
    r"^\s*(?:(?:hey |ok )?aion[,:]?\s+)?(?:please\s+)?(?:"
    r"(?:is|are) (?:this|these|the following|the|that|my) (?:copied |pasted )?(?:message|messages|sms|text|mail|email|link|call|whatsapp(?: message)?|offer)s? "
    r"(?:a |an )?(?:safe|real|genuine|true|legit|legitimate|fake|scam|fraud|spam)(?: or (?:not|fake|real|a scam|scam))?"
    r"|(?:is|are) (?:this|that|it) (?:a |an )?(?:scam|fraud|fake|spam)(?: or (?:not|real))?"
    r"|(?:check|scan|test) (?:this|the|my|that) (?:message|sms|text|mail|email|link) (?:for (?:a )?(?:scams?|fraud|spam)|if it'?s? (?:safe|a scam|fake))"
    r"|(?:check|scan|test) (?:the |my |this )?(?:copied|pasted) (?:message|sms|text|mail|email|link)(?: for (?:a )?(?:scams?|fraud|spam))?"
    r"|(?:check|scan) (?:my |the )?clipboard(?: for (?:a )?(?:scams?|fraud|spam))?"
    r"|scam check(?:er)?|check (?:for )?scams?|is it a scam"
    r")\s*[?.!]*\s*[:\-\u2013,]?\s*", re.I)


def _scam_request(goal: str) -> GoalInterpretation | None:
    m = _SCAM_ASK.match(goal)
    if not m:
        return None
    rest = goal[m.end():].strip().strip('"\u201c\u201d')
    params = {"text": rest} if rest else {"from_clipboard": True}
    return _one("Check if the message is a scam", "check_scam", "ScamAgent", params)


# "find files that mention invoice", "which file has GST number", "search inside my files for budget 2026"
_FIND_IN_FILES = [
    r"(?:find|search|show|list|get|locate)(?: me)?(?: all)?(?: the)?(?: my)? (?:files?|documents?|docs|pdfs?)(?: that| which)? "
    r"(?:contain|contains|containing|mention|mentions|mentioning|talk about|talks about|talking about|have|has|having|"
    r"include|includes|including|with the (?:word|words|text|phrase)) (?P<q>.+)",
    r"(?:which|what) (?:files?|documents?|pdfs?) (?:has|have|contains?|mentions?|talks? about|includes?) (?P<q>.+)",
    r"where(?: is|'s| are)(?: the| my)? (?:files?|documents?|pdfs?) (?:that|which|with)? ?(?:has|have|contains?|mentions?|talks? about|includes?|says?) (?P<q>.+)",
    r"(?:search|look|find)(?: for)? (?P<q>.+?) (?:(?:inside|within|across) (?:all )?(?:my |the )?(?:files|documents|file contents)"
    r"|in (?:all )?my files|in (?:the )?file contents)",
    r"(?:search|look)(?: inside| in| within| through)? (?:all )?(?:my |the )?(?:files|documents|file contents) for (?P<q>.+)",
    r"find in files:? (?P<q>.+)",
]
_PLACES = {"documents": "Documents", "downloads": "Downloads", "desktop": "Desktop", "pictures": "Pictures",
           "music": "Music", "videos": "Videos"}


def _find_in_files(text: str) -> GoalInterpretation | None:
    t = text.strip().rstrip("?.!")
    if re.search(r"\bin (?:the|their|its) (?:file ?)?names?\b", t, re.I):
        return None  # "files containing report in the name" is a name search
    for pattern in _FIND_IN_FILES:
        m = re.fullmatch(pattern, t, re.I)
        if not m:
            continue
        q = m.group("q").strip()
        home = Path.home()
        directory = str(home)
        place = re.search(r"\s+(?:in|inside|from|under) (?:my |the )?(documents|downloads|desktop|pictures|music|videos)"
                          r"(?: folder)?$", q, re.I)
        if place:
            directory = str(home / _PLACES[place.group(1).lower()])
            q = q[:place.start()].strip()
        q = re.sub(r"^(?:the )?(?:word|words|text|phrase|keyword)s? ", "", q, flags=re.I).strip().strip("'\u201c\u201d")
        if not q or len(q) > 200:
            return None
        return _one(f"Find files that mention “{q}”", "search_file_contents", "SearchAgent",
                    {"keyword": q, "directory": directory})
    return None


def interpret_everyday(goal: str, now: datetime | None = None) -> GoalInterpretation | None:
    scam = _scam_request(goal)
    if scam is not None:
        return scam
    text = _strip_polite(translate_command(goal))
    if scam := _scam_request(text):  # Tamil / Tanglish "இது மோசடியா?" became "is the copied message a scam"
        return scam
    if found := _find_in_files(text):
        return found
    low = text.lower()
    now = now or datetime.now()
    home = Path.home()

    # ------------------------------------------------------------ emergency
    # Sends nothing by itself: emergency_alert is HIGH risk, so the user confirms first.
    if re.fullmatch(r"(?:emergency|sos|help me|help me please|i need help|i need (?:some )?help now|please help(?: me)?|"
                    r"send help|get help|call for help|alert my family|i(?:'m| am) in danger|i fell(?: down)?|"
                    r"i(?:'m| am) not well|i(?:'m| am) not feeling well)[.!]*", low):
        return _one("Send an emergency help alert to your family", "emergency_alert", "MessagingAgent", {})

    # ------------------------------------------------------- media control
    if re.fullmatch(r"(pause|stop|resume|continue)( the)?( music| song| songs| playing| playback| video)?( playing)?", low) \
            or re.fullmatch(r"(play|unpause)( the)? (music|song)? ?again", low):
        cmd = "stop" if low.startswith("stop") else "play_pause"
        return _one("Pause or resume the music" if cmd == "play_pause" else "Stop the music",
                    "media_control", "MediaAgent", {"command": cmd})
    if re.fullmatch(r"(next|skip)( the)?( song| track| one| music)?|skip (this|it)|play (the )?next( song| track)?", low):
        return _one("Next song", "media_control", "MediaAgent", {"command": "next"})
    if re.fullmatch(r"(previous|last|go back|back)( song| track| one)?|play (the )?previous( song| track)?", low):
        return _one("Previous song", "media_control", "MediaAgent", {"command": "previous"})

    # ------------------------------------------------------------ messaging
    messaging = _interpret_messaging(text, low)
    if messaging is not None:
        return messaging

    # ---------------------------------------------------------------- music
    m = re.fullmatch(r"(?:play|put on|start|listen to)\s+(.+?)\s+(?:on|from|in)\s+youtube", low)
    if m:
        query = text[m.start(1):m.end(1)]
        return _one(f"Play {query} on YouTube", "play_youtube", "MediaAgent", {"query": query})
    m = re.fullmatch(r"(?:play|put on|start playing|listen to|i want to (?:hear|listen to))\s*(?:some\s+|my\s+|a\s+)?"
                     r"(.*?)\s*", low)
    if m and low.split()[0] in {"play", "put", "start", "listen", "i"} and not re.search(r"\bvideo\b|\bgame\b", low):
        query = text[m.start(1):m.end(1)].strip()
        query = re.sub(r"^(?:the\s+)?(?:music|songs?|tracks?)\s*(?:by|of|from)?\s*", "", query, flags=re.I).strip()
        query = re.sub(r"\s*(?:songs?|music|tracks?)$", "", query, flags=re.I).strip()
        music = str(home / "Music")
        if not query or query.lower() in {"something", "anything", "some", "music", "songs"}:
            return _one("Play music from your Music folder", "play_music", "MediaAgent", {"query": "", "directory": music})
        from backend.agents.media_agent import youtube_search_url

        return _one(f"Play {query}", "play_music", "MediaAgent",
                    {"query": query, "directory": music, "fallback_url": youtube_search_url(query)})

    # -------------------------------------------------------------- volume
    # "find audio files in Downloads" is a file search, not a volume command.
    is_file_query = bool(re.match(r"(find|search|list|locate|look for|show me)\b", low))
    if not is_file_query and re.search(r"\b(volume|sound|audio)\b", low) or re.fullmatch(r"(un)?mute( the)?( sound| volume| pc| computer| it)?", low) \
            or re.fullmatch(r"(make it |turn it )?(louder|quieter|softer)", low):
        if re.search(r"\bunmute\b|\bturn (the )?(sound|volume) (back )?on\b", low):
            return _one("Unmute the sound", "set_volume", "SettingsAgent", {"mute": False})
        if re.search(r"\bmute\b|\b(sound|volume) off\b|\bturn off (the )?(sound|volume)\b|\bsilence\b", low):
            return _one("Mute the sound", "set_volume", "SettingsAgent", {"mute": True})
        if re.search(r"\b(settings?|mixer)\b", low):
            return _one("Open sound settings", "open_settings_page", "SettingsAgent", {"page": "sound"})
        lvl = re.search(r"(?:to|at)\s*(\d{1,3})\s*(?:%|percent)?|(\d{1,3})\s*(?:%|percent)", low)
        if lvl and re.search(r"\b(set|make|put|change|turn)\b|\bto\s*\d|%|percent", low) and not re.search(r"\bby\b", low):
            level = int(lvl.group(1) or lvl.group(2))
            return _one(f"Set the volume to {min(level, 100)}%", "set_volume", "SettingsAgent", {"level": min(level, 100)})
        if re.search(r"\b(max|maximum|full)\b", low):
            return _one("Set the volume to 100%", "set_volume", "SettingsAgent", {"level": 100})
        step = int(m2.group(1)) if (m2 := re.search(r"\bby\s*(\d{1,3})", low)) else 10
        if re.search(r"\b(up|increase|raise|louder|higher|more|boost)\b", low):
            return _one(f"Turn the volume up by {step}", "set_volume", "SettingsAgent", {"change": step})
        if re.search(r"\b(down|decrease|lower|reduce|quieter|softer|less)\b", low):
            return _one(f"Turn the volume down by {step}", "set_volume", "SettingsAgent", {"change": -step})

    # ---------------------------------------------------------- brightness
    if re.search(r"\b(brightness|brighter|dimmer|dim the screen)\b", low):
        lvl = re.search(r"(\d{1,3})\s*(?:%|percent)?", low)
        if lvl and not re.search(r"\bby\b", low):
            return _one(f"Set brightness to {lvl.group(1)}%", "set_brightness", "SettingsAgent", {"level": int(lvl.group(1))})
        step = int(m2.group(1)) if (m2 := re.search(r"\bby\s*(\d{1,3})", low)) else 20
        if re.search(r"\b(up|increase|raise|brighter|more|higher)\b", low):
            return _one("Increase brightness", "set_brightness", "SettingsAgent", {"change": step})
        if re.search(r"\b(down|decrease|lower|reduce|dimmer|dim|less)\b", low):
            return _one("Decrease brightness", "set_brightness", "SettingsAgent", {"change": -step})
        return _one("Open display settings", "open_settings_page", "SettingsAgent", {"page": "display"})

    # ----------------------------------------------------------- dark mode
    if re.search(r"\b(dark|light|night) (mode|theme)\b", low) and not re.search(r"\bnight light\b", low):
        off = re.search(r"\b(off|disable|stop|turn off|switch off)\b", low)
        dark = ("light" not in low.split("mode")[0] and not off) or ("light" in low and bool(off))
        return _one("Turn on dark mode" if dark else "Turn on light mode", "set_dark_mode", "SettingsAgent",
                    {"enabled": bool(dark)})

    # ---------------------------------------------------------- screenshot
    if re.search(r"\b(screenshot|screen shot|screen capture|capture (my |the )?screen|snapshot of (my |the )?screen)\b", low):
        delay = parse_duration_minutes(low)
        params: dict = {"folder": str(home / "Pictures" / "Screenshots")}
        if delay and re.search(r"\b(in|after)\b", low):
            params["delay_seconds"] = int(min(10, round(delay * 60)))
        return _one("Take a screenshot", "take_screenshot", "SettingsAgent", params)

    # ------------------------------------------------------ settings pages
    m = re.fullmatch(r"(?:open|show|go to)\s+(?:the\s+)?(.+?)\s+settings?|(?:open\s+)?settings?\s+(?:for|of)\s+(.+)", low)
    if m:
        from backend.agents.settings_agent import SETTINGS_PAGES

        page = (m.group(1) or m.group(2) or "").strip()
        page = {"wi fi": "wifi", "blue tooth": "bluetooth"}.get(page, page)
        if page in SETTINGS_PAGES:
            return _one(f"Open {page} settings", "open_settings_page", "SettingsAgent", {"page": page})

    # ---------------------------------------------------------- reminders
    if re.search(r"\b(set|start)\b.*\btimer\b|\btimer (for|of)\b|\b\d+\s*(minute|min|second|sec|hour)s?\s+timer\b", low) \
            or re.fullmatch(r"timer\s+.+", low):
        mins = parse_duration_minutes(low)
        if mins:
            label = ""
            if lab := re.search(r"\bfor (?!\d|a |an |one |two |five |ten |half )(?:the\s+)?(.+)$", text, re.I):
                label = lab.group(1)
            return _one(f"Set a timer", "set_timer", "ReminderAgent",
                        {"minutes": round(mins, 3), **({"label": label} if label else {})})
    daily = bool(re.search(r"\b(every\s*day|everyday|daily|each day|every (?:morning|evening|night|afternoon))\b", low))
    medicine = re.search(r"\b(tablets?|medicines?|pills?|medication|insulin|syrup)\b", low)
    if re.search(r"\b(remind me|reminders?|alarms?|wake me)\b", low) or (daily and medicine):
        if re.search(r"\b(show|list|what are|what's|my reminders|upcoming)\b", low) and not re.search(r"\bremind me to\b", low):
            return _one("Show your reminders", "list_reminders", "ReminderAgent", {})
        if re.search(r"\b(cancel|delete|remove|clear)\b", low):
            return _one("Cancel all upcoming reminders", "cancel_reminder", "ReminderAgent", {"all_pending": True})
        due = parse_when(low, now)
        if due is None:
            mins = parse_duration_minutes(low)
            due = now + timedelta(minutes=mins) if mins else None
        if due is None:
            return None  # no time given: the assistant asks instead of guessing
        msg = ""
        if mm := re.search(r"\b(?:to|that|about)\s+(.+)", text, re.I):
            msg = mm.group(1)
        msg = re.sub(r"\b(?:at|by|in|after|tomorrow|today|tonight|this (?:morning|evening|afternoon))\b.*$", "", msg,
                     flags=re.I).strip(" ,.") or msg
        msg = re.sub(r"^(?:at|in|after)\s+.*?\s+to\s+", "", msg, flags=re.I).strip(" ,.") or "Reminder"
        if daily:
            msg = re.sub(r"\b(every\s*day|everyday|daily|each day|every (?:morning|evening|night|afternoon))\b", "",
                         msg, flags=re.I)
            msg = " ".join(msg.split()).strip(" ,.")
            if not msg or msg.lower() in {"reminder", "remind me"}:
                msg = f"Take your {medicine.group(1)}" if medicine else "Reminder"
            elif not mm and medicine:
                msg = f"Take {msg}" if not re.match(r"(?i)take\b", msg) else msg
            return _one(f"Remind you every day at {due:%I:%M %p}: {msg}", "set_reminder", "ReminderAgent",
                        {"message": msg, "due_at": due.isoformat(timespec="seconds"), "repeat": "daily"})
        return _one(f"Remind you {due:%I:%M %p}: {msg}", "set_reminder", "ReminderAgent",
                    {"message": msg, "due_at": due.isoformat(timespec="seconds")})

    # --------------------------------------------------------------- notes
    m = re.fullmatch(r"(?:add|put)\s+(.+?)\s+(?:to|on|in)\s+(?:my\s+|the\s+)?([\w\- ]+?)\s+list", text, re.I)
    if m:
        return _one(f"Add to your {m.group(2)} list", "add_note", "NotesAgent",
                    {"text": m.group(1), "list_name": m.group(2)})
    m = re.fullmatch(r"(?:take a note|make a note|note down|note|write down|remember)\s*(?:that|:|-)?\s*(.+)", text, re.I)
    if m and not re.search(r"\b(file|folder|document)\b", low):
        return _one("Save a note", "add_note", "NotesAgent", {"text": m.group(1), "list_name": "notes"})
    m = re.fullmatch(r"(?:show|read|open|what'?s? (?:on|in)|what is (?:on|in))\s+(?:me\s+)?(?:my\s+|the\s+)?"
                     r"(notes|[\w\- ]+?\s+list)", low)
    if m:
        name = None if m.group(1) == "notes" else m.group(1)
        return _one("Show your notes" if not name else f"Show your {name}", "show_notes", "NotesAgent",
                    {"list_name": name} if name else {})
    m = re.fullmatch(r"(?:remove|delete|cross off|tick off)\s+(.+?)\s+from\s+(?:my\s+|the\s+)?([\w\- ]+?)\s+list", text, re.I)
    if m:
        return _one(f"Remove {m.group(1)} from your {m.group(2)} list", "remove_note", "NotesAgent",
                    {"text": m.group(1), "list_name": m.group(2)})
    m = re.fullmatch(r"(?:remove|delete|erase)\s+(?:the\s+|my\s+)?note\s+(?:about|on|saying|that says|with)\s+(?:the\s+)?(.+)", low)
    if m:
        return _one("Remove a note", "remove_note", "NotesAgent", {"text": m.group(1)})
    m = re.fullmatch(r"clear\s+(?:my\s+|the\s+)?([\w\- ]+?)\s+list", low)
    if m:
        return _one(f"Clear your {m.group(1)} list", "remove_note", "NotesAgent",
                    {"list_name": m.group(1), "clear": True})

    # ------------------------------------------------------ weather / time
    if re.search(r"\b(weather|temperature|forecast|is it (going to )?rain|will it rain|how hot|how cold)\b", low):
        city = None
        if mc := re.search(r"\b(?:in|at|for|of)\s+([a-z஀-௿][a-z஀-௿ .'-]+?)(?:\s+(?:today|tomorrow|now|this week))?$", low):
            city = mc.group(1).strip()
        if not city:
            from backend.memory.preferences import get_preference

            city = get_preference("home_city") or ""
        if not city:
            return None  # the assistant asks for the city
        return _one(f"Weather in {city.title()}", "get_weather", "WebInfoAgent", {"city": city})
    if re.fullmatch(r"(what('s| is) the )?(time|date|day)( is it| now| today)?( now)?|what time is it|what('s| is) today'?s? date|"
                    r"which day is (it )?today|tell me the (time|date)|what (day|date) is (it|today)( today)?", low):
        return _one("Tell the time and date", "current_time", "WebInfoAgent", {})

    # ---------------------------------------------------------- calculator
    m = re.fullmatch(r"(?:what(?:'s| is)|calculate|compute|how much is|solve)\s+(.+)", low)
    if m and re.search(r"\d", m.group(1)):
        from backend.agents.web_info_agent import normalise_expression

        # Only when the whole request becomes pure arithmetic ("15% of 2400", "25 times 4").
        expr = normalise_expression(m.group(1))
        if re.fullmatch(r"[\d\s.+\-*/%()]*\d[\d\s.+\-*/%()]*|.*sqrt\(.*", expr) and re.search(r"[+\-*/%]|sqrt", expr):
            return _one("Calculate", "calculate", "WebInfoAgent", {"expression": m.group(1)})

    # -------------------------------------------------------- web / search
    m = re.fullmatch(r"(?:google|search google for|search the web for|search online for|look up|search for)\s+(.+)", text, re.I)
    if m and not re.search(r"\b(files?|pdfs?|documents?|folders?|in my|on my pc|on this pc)\b", m.group(1), re.I):
        return _one(f"Search Google for {m.group(1)}", "google_search", "WebInfoAgent", {"query": m.group(1)})

    # ---------------------------------------------------- open app / site
    m = re.fullmatch(r"(?:open|launch|start|run|go to)\s+(?:the\s+|my\s+)?(.+?)(?:\s+app(?:lication)?)?", text, re.I)
    if m:
        target = m.group(1).strip()
        t = target.lower()
        if re.search(r"\b(and|then)\b|\bsearch\b|[\\/:]|\.(pdf|docx?|txt|xlsx?|pptx?)\b|\b(it|that|them|this)$", t):
            return None
        if t.removesuffix(" folder") in _LOCATION_WORDS or t.endswith(" folder"):
            return None  # folders open in File Explorer (handled by the file rules)
        from backend.agents.web_info_agent import site_url

        url = site_url(t) if not re.search(r"\b(whatsapp|spotify|outlook)\b", t) or re.search(r"\b(web|website|site)\b", t) else None
        if url is None and re.search(r"\b(website|site|web)\b", t):
            url = site_url(re.sub(r"\s*(website|site|web)\b", "", t).strip() + ("" if "whatsapp" not in t else " web"))
        if url:
            return _one(f"Open {target}", "open_website", "WebInfoAgent", {"url": url})
        if re.fullmatch(r"settings?", t):
            return _one("Open Settings", "open_application", "ApplicationAgent", {"name": "settings"})
        if len(t) <= 60 and not re.search(r"\b(file|files|folder|document)\b", t):
            return _one(f"Open {target}", "open_application", "ApplicationAgent", {"name": target})
    return None
