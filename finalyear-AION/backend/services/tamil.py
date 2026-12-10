"""Tamil language support for AION.

* ``translate_tamil`` turns everyday spoken Tamil into the English commands the
  planner understands. Speech recognition in Tamil (ta-IN) writes English words
  in Tamil script (வாட்ஸ்அப், வால்யூம், செட்டிங்ஸ்), puts the verb last
  ("வாட்ஸ்அப் திற" = "open WhatsApp") and adds case endings
  ("செட்டிங்ஸ்க்கு போ" = "go to settings"); all three are handled here.
  Words that are not commands (a reminder's text, a search, a song name) are
  kept in Tamil.
* ``tamil_reply`` writes AION's answer for an everyday action in Tamil, from the
  action's result. It returns None for anything it has no Tamil sentence for,
  and the caller then uses the English message.

This is a fixed phrase list, not machine translation: it covers the everyday
commands, and anything else is better said in English.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

TAMIL = re.compile(r"[஀-௿]")

# "AION" as Tamil speech recognition tends to write it.
_WAKE = re.compile(r"^\s*(?:(?:ஹே|ஹாய்|ஓகே|ஏய்|hey|hi|ok|okay)\s*)?"
                   r"(?:ஐயன்|அயன்|ஏயான்|ஐஓன்|ஐயோன்|அயான்|ஏயன்|ஐஆன்|ஆயன்|ஏஐஓஎன்|ஐ ஓ என்|aion|ayan|aeon|ai on)"
                   r"(?=[\s,.!?]|$)[\s,.!?]*", re.I)

_END = r"(?=[\s,.!?]|$)"

# Words in commands -> English (matched at the start of a word, so case endings are ignored:
# வாட்ஸ்அப்பை, செட்டிங்ஸ்க்கு, குறிப்புகளை...). Longer keys win.
LEXICON = {
    # apps and websites
    "வாட்ஸ்அப்": "whatsapp", "வாட்ஸ்ஆப்": "whatsapp", "வாட்ஸப்": "whatsapp", "வாட்சப்": "whatsapp",
    "யூடியூப்": "youtube", "யூட்யூப்": "youtube", "கூகுள்": "google", "குரோம்": "chrome", "க்ரோம்": "chrome",
    "கால்குலேட்டர்": "calculator", "கணிப்பான்": "calculator", "கேமரா": "camera",
    "நோட்பேட்": "notepad", "வேர்ட்": "word", "எக்செல்": "excel", "பவர்பாயிண்ட்": "powerpoint",
    "ஸ்பாட்டிஃபை": "spotify", "ஸ்பாட்டிபை": "spotify", "இன்ஸ்டாகிராம்": "instagram", "ஜிமெயில்": "gmail",
    "பேஸ்புக்": "facebook", "ஃபேஸ்புக்": "facebook", "டெலிகிராம்": "telegram", "ஜூம்": "zoom", "எட்ஜ்": "edge",
    "பெயிண்ட்": "paint", "எக்ஸ்ப்ளோரர்": "file explorer", "போட்டோஸ்": "photos", "புகைப்படங்கள்": "photos",
    "கடிகாரம்": "clock", "காலண்டர்": "calendar", "நாட்காட்டி": "calendar", "அவுட்லுக்": "outlook", "டீம்ஸ்": "teams",
    # Windows settings pages
    "வைஃபை": "wifi", "வைபை": "wifi", "ப்ளூடூத்": "bluetooth", "புளூடூத்": "bluetooth", "டிஸ்ப்ளே": "display",
    "பேட்டரி": "battery", "அப்டேட்": "updates",
    # AION pages
    "செட்டிங்ஸ்": "settings", "அமைப்புகள்": "settings", "அமைப்பு": "settings", "ஹோம்": "home", "முகப்பு": "home",
    "அசிஸ்டன்ட்": "assistant", "அசிஸ்டென்ட்": "assistant", "உதவியாளர்": "assistant", "ஹிஸ்டரி": "history",
    "வரலாறு": "history", "மெமரி": "memory", "ரிமைண்டர்": "reminders", "நினைவூட்டல்": "reminders",
    "நோட்ஸ்": "notes", "குறிப்பு": "notes", "மானிட்டர்": "monitor", "செக்யூரிட்டி": "security",
    "ரிசர்ச்": "research", "ஆராய்ச்சி": "research", "டூல்ஸ்": "tools", "கருவிகள்": "tools",
    # lists
    "ஷாப்பிங்": "shopping", "மளிகை": "grocery", "வேலை": "todo", "டூடூ": "todo",
    # buttons on screen ("சேவ் கிளிக் பண்ணு" = "click save")
    "சேவ்": "save", "சேமி": "save", "அலவ்": "allow", "அனுமதி": "allow", "டன்": "done", "ஆட்": "add",
    "சேர்": "add", "டெலீட்": "delete", "நீக்கு": "delete", "ரன்": "run", "ஸ்டார்ட்": "start",
    # the PC
    "கம்ப்யூட்டர்": "pc", "கணினி": "pc", "லேப்டாப்": "laptop", "பிசி": "pc",
}
CITIES = {
    "சென்னை": "Chennai", "மதுரை": "Madurai", "கோயம்புத்தூர்": "Coimbatore", "கோவை": "Coimbatore",
    "திருச்சி": "Tiruchirappalli", "திருச்சிராப்பள்ளி": "Tiruchirappalli", "சேலம்": "Salem", "ஈரோடு": "Erode",
    "திருநெல்வேலி": "Tirunelveli", "நெல்லை": "Tirunelveli", "வேலூர்": "Vellore", "தஞ்சாவூர்": "Thanjavur",
    "தஞ்சை": "Thanjavur", "தூத்துக்குடி": "Thoothukudi", "கன்னியாகுமரி": "Kanyakumari", "நாகர்கோவில்": "Nagercoil",
    "திருப்பூர்": "Tiruppur", "காஞ்சிபுரம்": "Kanchipuram", "கடலூர்": "Cuddalore", "திண்டுக்கல்": "Dindigul",
    "கும்பகோணம்": "Kumbakonam", "ஊட்டி": "Ooty", "கொடைக்கானல்": "Kodaikanal", "புதுச்சேரி": "Puducherry",
    "பாண்டிச்சேரி": "Puducherry", "பெங்களூர்": "Bengaluru", "பெங்களூரு": "Bengaluru", "மும்பை": "Mumbai",
    "டெல்லி": "Delhi", "ஹைதராபாத்": "Hyderabad", "கொச்சி": "Kochi", "திருவனந்தபுரம்": "Thiruvananthapuram",
    "கோல்கத்தா": "Kolkata", "சிங்கப்பூர்": "Singapore", "துபாய்": "Dubai", "லண்டன்": "London",
}
_KEYS = sorted(LEXICON, key=len, reverse=True)
PAGE_WORDS = {"settings", "home", "assistant", "history", "memory", "reminders", "notes", "monitor", "security",
              "research", "tools"}


def _word(token: str) -> str:
    for key in _KEYS:
        if token.startswith(key):
            return LEXICON[key]
    return token


def to_english(phrase: str) -> str:
    """Command words to English; other words are kept as they are."""
    words = [_word(t) for t in phrase.split()]
    out: list[str] = []
    for w in words:
        if not out or out[-1] != w:  # "பைல் எக்ஸ்ப்ளோரர்" style repeats
            out.append(w)
    return " ".join(out).strip(" ,.")


def _known(phrase: str) -> bool:
    return not TAMIL.search(to_english(phrase))


_POLITE_END = re.compile(r"\s*(?:ப்ளீஸ்|தயவுசெய்து|தயவு செய்து|கொஞ்சம்)\s*$|^\s*(?:ப்ளீஸ்|தயவுசெய்து|தயவு செய்து|கொஞ்சம்)\s*")
# "ஓபன் பண்ணு" = "open"; "டைப் செய்" = "type": the helper verb adds nothing.
_HELPER = re.compile(r"\s*(?:பண்ணுங்கள்|பண்ணுங்க|பண்ணு|பண்ணவும்|செய்யுங்கள்|செய்யுங்க|செய்யவும்|செய்து\s*விடு|செய்|பண்ணிடு)$")


def _when(text: str) -> tuple[str | None, str]:
    """A reminder's time in English ("in 10 minutes", "at 5 pm tomorrow") and the rest of the sentence."""
    rest = text
    day = ""
    if re.search(r"நாளை|நாளைக்கு", rest):
        day = " tomorrow"
        rest = re.sub(r"நாளைக்கு|நாளை", " ", rest)
    m = re.search(r"(\d+)\s*(?:நிமிடம்|நிமிஷம்|நிமிட|நிமிஷ)\S*\s*(?:கழித்து|கழிச்சு|பிறகு|அப்புறம்)?", rest)
    if m:
        return f"in {m.group(1)} minutes", (rest[:m.start()] + " " + rest[m.end():])
    m = re.search(r"(\d+)\s*மணி\s*நேரம்\S*\s*(?:கழித்து|கழிச்சு|பிறகு|அப்புறம்)?", rest)
    if m:
        return f"in {m.group(1)} hours", (rest[:m.start()] + " " + rest[m.end():])
    m = re.search(r"(காலை|மதியம்|மாலை|சாயங்காலம்|இரவு|ராத்திரி)?\s*(\d{1,2})(?:[:.](\d{2}))?\s*மணி\S*", rest)
    if m:
        period, hour, minute = m.group(1), int(m.group(2)), m.group(3)
        if period == "காலை":
            ampm = "am"
        elif period:
            ampm = "pm"
        else:
            ampm = "pm" if 1 <= hour <= 6 else "am"
        clock = f"{hour}:{minute} {ampm}" if minute else f"{hour} {ampm}"
        return f"at {clock}{day}", (rest[:m.start()] + " " + rest[m.end():])
    return None, rest


_SCAM_TA = re.compile(
    r"^(?:இது|இந்த\s*(?:மெசேஜ்|மெசேஜு|செய்தி|எஸ்எம்எஸ்|லிங்க்|லிங்கு|மெயில்|கால்)|காப்பி\s*(?:செய்த|பண்ண)\s*(?:மெசேஜ்|செய்தி))\s*"
    r"(?:ஒரு\s*)?(?:மோசடியா|மோசடி\s*தானா|ஏமாற்று\s*வேலையா|ஏமாற்றா|பாதுகாப்பானதா|பாதுகாப்பா|உண்மையா|போலியா|ஃபிராடா|ஸ்கேமா|சரியானதா)"
    r"(?:\s*(?:இல்லையா|பாருங்க|பாருங்கள்|சொல்லுங்க|சொல்லுங்கள்|சரிபாருங்கள்|சரிபார்))*\s*[?:.\-,]*\s*")


# "GST நம்பர் இருக்கும் ஃபைல் கண்டுபிடி", "budget பற்றிய கோப்பு எங்கே"
_FIND_TA = re.compile(
    r"(?P<q>.+?)\s*(?:என்று|என|னு)?\s*(?:இருக்கும்|இருக்கிற|இருக்கற|உள்ள|பற்றிய|பத்தி|வரும்|வர்ற)\s*"
    r"(?:ஃபைல்|பைல்|கோப்பு|ஃபைல்கள்|பைல்கள்|கோப்புகள்|டாக்குமெண்ட்|ஆவணம்)\s*"
    r"(?:எங்கே|எங்க|எது|எவை|கண்டுபிடி|கண்டுபிடிங்க|தேடு|தேடுங்க|காட்டு|காட்டுங்க)?(?:\s*(?:இருக்கு|உள்ளது))?")


def translate_tamil(text: str) -> str | None:
    """English for an everyday Tamil command, or None when it is not one."""
    # "இது மோசடியா?" / "இந்த மெசேஜ் பாதுகாப்பானதா: <message>" - the message after it is kept as it is.
    find = _FIND_TA.fullmatch(" ".join(text.replace("?", " ").split()).strip(" .,"))
    if find:
        return f"find files that mention {find.group('q').strip()}"
    scam = _SCAM_TA.match(text.strip())
    if scam:
        rest = text.strip()[scam.end():].strip()
        return f"is this message a scam: {rest}" if rest else "is the copied message a scam"
    t = " ".join(text.replace("?", " ").replace("!", " ").split()).strip(" .,")
    # Emergency first, before "உதவி செய்" is shortened to "உதவி" (= what can I say).
    if re.fullmatch(r"(?:எனக்கு\s*)?(?:அவசரம்|ஆபத்து|உதவி\s*(?:வேண்டும்|வேணும்|தேவை|செய்யுங்கள்|செய்யுங்க|பண்ணுங்க)|"
                    r"(?:என்னை\s*)?(?:காப்பாத்து|காப்பாற்று|காப்பாத்துங்க|காப்பாற்றுங்கள்)|"
                    r"உடம்பு\s*சரியில்லை|நான்\s*விழுந்துவிட்டேன்|கீழே\s*விழுந்துட்டேன்)", t):
        return "emergency"
    t = _POLITE_END.sub("", t).strip()
    t = _HELPER.sub("", t).strip()
    if not t:
        return None

    whole = [
        (r"(ஆம்|ஆமா|ஆமாம்|சரி|ஓகே|ஒகே|அனுமதி|அனுமதிக்கிறேன்|சரி சரி)", "yes"),
        (r"(இல்லை|இல்ல|வேண்டாம்|வேணாம்|ரத்து|கேன்சல்)", "no"),
        (r"(பேசாதே|அமைதி|சும்மா இரு|பேசுவதை நிறுத்து|ஸ்டாப்)", "stop"),
        (r"(கேட்பதை நிறுத்து|கேட்காதே|தூங்கு|போய் தூங்கு|ஹேண்ட்ஸ் ஃப்ரீ ஆஃப்)", "stop listening"),
        (r"(கேட்க ஆரம்பி|கேள்|ஹேண்ட்ஸ் ஃப்ரீ ஆன்)", "start listening"),
        (r"(உதவி|ஹெல்ப்|என்ன சொல்லலாம்|என்ன செய்ய முடியும்|நீ என்ன செய்வாய்)", "what can i say"),
        (r"(செயல்தவிர்|அன்டூ|அண்டு|பழைய படி மாற்று|திரும்பப் பெறு)", "undo"),
        (r"(பின்னால் போ|பின்னே போ|திரும்பிப் போ|பின்னால் செல்|பேக்|முந்தைய பக்கம்)", "go back"),
        (r"(கீழே|கீழ)\s*(போ|ஸ்க்ரோல்|தள்ளு|நகர்த்து|இறக்கு)?", "scroll down"),
        (r"(மேலே|மேல)\s*(போ|ஸ்க்ரோல்|தள்ளு|நகர்த்து|ஏற்று)?", "scroll up"),
        (r"(என்டர்|அனுப்பு|சமர்ப்பி|சப்மிட்)", "press enter"),
        (r"(அழி|கிளியர்)", "clear"),
        (r"(இந்த\s*|இந்தப்\s*)?(பக்கத்தை|பக்கம்|திரையை|திரை)\s*(படி|வாசி|படிச்சு\s*காட்டு|படித்துக்\s*காட்டு|சத்தமா\s*படி)", "read this page"),
        (r"(என்\s*)?(குறிப்புகளை|குறிப்புகள்|குறிப்பு|நோட்ஸ்|நோட்ஸை)\s*(படி|வாசி|படிச்சு\s*காட்டு)", "read my notes"),
        (r"(என்\s*)?(ஷாப்பிங்\s*லிஸ்ட்|ஷாப்பிங்\s*பட்டியல்)\S*\s*(படி|வாசி)", "read my shopping list"),
        (r"(என்\s*)?(நினைவூட்டல்களை|நினைவூட்டல்கள்|நினைவூட்டல்|ரிமைண்டர்)\S*\s*(படி|வாசி|படிச்சு\s*காட்டு)", "read my reminders"),
        (r"(பெரிய|பெருசா|பெரிதாக)\s*(எழுத்து|எழுத்துக்கள்|எழுத்துகள்)\S*(\s*(காட்டு|போடு|வை|மாற்று))?", "bigger text"),
        (r"(சிறிய|சாதாரண)\s*(எழுத்து|எழுத்துக்கள்)\S*(\s*(காட்டு|போடு|வை|மாற்று))?", "normal text"),
        (r"(அடுத்த|அடுத்தது)\s*(பாட்டு|பாடல்)?", "next song"),
        (r"(முந்தைய|முந்தையது|போன)\s*(பாட்டு|பாடல்)", "previous song"),
        (r"(ஒலி|சத்தம்|சவுண்ட்)\s*(இயக்கு|ஆன்|திரும்ப வை)|அன்மியூட்", "unmute"),
    ]
    for pattern, english in whole:
        if re.fullmatch(pattern, t):
            return english

    if re.search(r"(காண்டாக்ட்|கான்டாக்ட்|தொடர்பு|நம்பர்)\S*\s*(காட்டு|காண்பி|சொல்லு|படி|லிஸ்ட்)", t):
        return "show my contacts"
    if re.fullmatch(r"(இன்று|இன்னைக்கு|இன்றைக்கு)?\s*(என்ன\s*)?(தேதி|கிழமை)\s*(என்ன|சொல்லு)?", t):
        return "what is the date today"
    if re.search(r"(பேட்டரி|சார்ஜ்)\S*\s*(எவ்வளவு|எப்படி|நிலை|சொல்லு|எத்தனை)", t):
        return "battery status"

    # ---------------------------------------------------------------- the PC
    if re.search(r"(கணினி|கம்ப்யூட்டர்|லேப்டாப்|பிசி|சிஸ்டம்)\S*\s*(பற்றி|எப்படி|நிலை|விவரம்|ஹெல்த்|ஆரோக்கியம்)", t):
        return "tell me about my pc"

    # ---------------------------------------------------------- reminders
    daily = re.search(r"தினமும்|தினசரி|ஒவ்வொரு\s*நாளும்|டெய்லி|நாள்தோறும்", t)
    medicine = re.search(r"மாத்திரை|மருந்து|இன்சுலின்|டேப்லெட்", t)
    if re.search(r"நினைவூட்டு|நினைவுபடுத்து|ஞாபகப்படுத்து|ஞாபகம் படுத்து|ரிமைண்ட்|நினைவூட்டல் வை", t) or (daily and medicine):
        when, rest = _when(t)
        if when:
            task = re.sub(r"(எனக்கு|என்னை|என்று|னு|ன்னு|நினைவூட்டு\S*|நினைவுபடுத்து\S*|ஞாபகப்படுத்து\S*|ஞாபகம் படுத்து\S*|"
                          r"ரிமைண்ட்\S*|நினைவூட்டல்\S*|வை|தினமும்|தினசரி|ஒவ்வொரு\s*நாளும்|டெய்லி|நாள்தோறும்)", " ", rest)
            task = " ".join(task.split()).strip(" ,.")
            if daily:
                return f"remind me every day {when} to {task or 'மாத்திரை சாப்பிடு'}"
            return f"remind me {when} to {task or 'நினைவூட்டல்'}"
    m = re.search(r"(\d+)\s*(?:நிமிட|நிமிஷ)\S*\s*(?:டைமர்|டைமர்|timer)", t)
    if m:
        return f"set a {m.group(1)} minute timer"
    if re.search(r"(நினைவூட்டல்|ரிமைண்டர்)\S*\s*(ரத்து|கேன்சல்|நீக்கு|அழி)", t):
        return "cancel all reminders"
    if re.search(r"(நினைவூட்டல்|ரிமைண்டர்)\S*\s*(காட்டு|காண்பி|சொல்லு|படி|என்ன)", t):
        return "show my reminders"

    # ----------------------------------------------------------- WhatsApp
    # "அம்மா நம்பர் 98765 43210 சேமி" = save Amma's number
    m = re.fullmatch(r"(?P<who>\S+?)\s*(?:நம்பர்|எண்|போன் நம்பர்|மொபைல் நம்பர்)\S*\s*(?P<num>\+?[\d][\d\s-]{8,16}\d)\s*"
                     r"(?:சேமி|சேவ்|சேர்|வை|ஆட்)\S*", t)
    if m:
        return f"save {m.group('who')} number as {m.group('num')}"
    # "அம்மாவுக்கு ஹாய் அனுப்பு" / "அம்மாவுக்கு வாட்ஸ்அப்ல குட் மார்னிங் சொல்லு" = say hi to Amma
    m = re.fullmatch(r"(?P<who>\S+?(?:வுக்கு|க்கு|உக்கு|கு))\s+(?:வாட்ஸ்அப்\S*|வாட்ஸப்\S*\s+)?\s*(?P<msg>.+?)\s*"
                     r"(?:என்று|னு|ன்னு)?\s*(?:மெசேஜ்\s*)?(?:அனுப்பு|அனுப்புங்க|சொல்லு|சொல்லிடு|சொல்லுங்க|மெசேஜ்)\S*", t)
    if m and m.group("who") not in {"எனக்கு", "நமக்கு", "உனக்கு"}:
        who = re.sub(r"(வுக்கு|க்கு|உக்கு|கு)$", "", m.group("who"))
        return f"send {m.group('msg').strip()} to {who} on whatsapp"

    # -------------------------------------------------------------- notes
    m = re.fullmatch(r"(?P<items>.+?)\s*(?:ஐ|யை)?\s+(?P<l>\S+?)\s*(?:லிஸ்ட்|லிஸ்டி|லிஸ்டு|பட்டியல்)\S*\s*(?:இருந்து|இலிருந்து)\s*"
                     r"(?:நீக்கு|எடு|அழி|டிலீட்)\S*", t)
    if m:
        items = re.sub(r"(ஐ|யை|வை)$", "", m.group("items").strip())
        return f"remove {items} from my {to_english(m.group('l'))} list"
    m = re.fullmatch(r"(?:என்\s*)?(?P<l>\S+?)\s*(?:லிஸ்ட்|லிஸ்டி|லிஸ்டு|பட்டியல்)\S*\s*(?:அழி|கிளியர்|காலி\s*பண்ணு|காலி\s*செய்)\S*", t)
    if m:
        return f"clear my {to_english(m.group('l'))} list"
    m = re.fullmatch(r"(?:என்\s*)?(?P<l>\S+?)\s*(?:லிஸ்ட்|லிஸ்டி|லிஸ்டு|பட்டியல்)\S*\s*(?:என்ன\s*(?:இருக்கு|உள்ளது|இருக்கிறது)|என்ன)", t)
    if m:
        return f"show my {to_english(m.group('l'))} list"
    m = re.fullmatch(r"(?P<items>.+?)\s+(?P<l>\S+?)\s*(?:லிஸ்ட்|லிஸ்டி|லிஸ்டு|பட்டியல்)\S*\s*(?:சேர்|போடு|ஆட்|add)\S*", t)
    if m:
        items = re.sub(r"(ஐ|யை)$", "", m.group("items").strip())
        return f"add {items} to my {to_english(m.group('l'))} list"
    m = re.fullmatch(r"(?:என்\s*)?(?P<l>\S+?)\s*(?:லிஸ்ட்|லிஸ்டி|லிஸ்டு|பட்டியல்)\S*\s*(?:காட்டு|காண்பி|சொல்லு|படி)\S*", t)
    if m:
        return f"show my {to_english(m.group('l'))} list"
    if re.search(r"(குறிப்பு|நோட்ஸ்)\S*\s*(காட்டு|காண்பி|சொல்லு|படி)", t):
        return "show my notes"
    m = re.fullmatch(r"(?:குறிப்பு|நோட்)\s*(?:எழுது|போடு|பண்ணு)\s+(?P<t>.+)", t)
    if m:
        return f"note {m.group('t')}"
    m = re.fullmatch(r"(?P<t>.+?)\s*(?:என்று|னு|ன்னு)?\s*(?:குறித்துக்கொள்|குறிச்சுக்கோ|குறித்து வை|நோட்|எழுதி வை)\S*", t)
    if m:
        return f"note {m.group('t')}"

    # -------------------------------------------------------- sound & screen
    m = re.search(r"(?:சத்தம்|ஒலி|சவுண்ட்|வால்யூம்)\S*\s*(\d{1,3})", t)
    if m:
        return f"set volume to {m.group(1)}"
    if re.search(r"(சத்தம்|ஒலி|சவுண்ட்|வால்யூம்)\S*\s*(அதிகம்|அதிகரி|கூட்டு|ஏற்று|ஜாஸ்தி)", t):
        return "volume up"
    if re.search(r"(சத்தம்|ஒலி|சவுண்ட்|வால்யூம்)\S*\s*(குறை|குறைவு|கம்மி)", t):
        return "volume down"
    if re.search(r"(சத்தம்|ஒலி|சவுண்ட்)\S*\s*(அணை|முடக்கு|இல்லாமல்|ஆஃப்)|மியூட்", t):
        return "mute"
    m = re.search(r"(?:வெளிச்சம்|பிரைட்னஸ்|ப்ரைட்னஸ்)\S*\s*(\d{1,3})", t)
    if m:
        return f"set brightness to {m.group(1)}"
    if re.search(r"(வெளிச்சம்|பிரைட்னஸ்|ப்ரைட்னஸ்)\S*\s*(அதிகம்|அதிகரி|கூட்டு|ஏற்று|ஜாஸ்தி)", t):
        return "brightness up"
    if re.search(r"(வெளிச்சம்|பிரைட்னஸ்|ப்ரைட்னஸ்)\S*\s*(குறை|குறைவு|கம்மி)", t):
        return "brightness down"
    if re.search(r"(டார்க்|இருண்ட|இருட்டு)\s*(மோட்|பயன்முறை)", t):
        return "turn on dark mode"
    if re.search(r"(லைட்|ஒளி|வெளிச்ச)\s*(மோட்|பயன்முறை)", t):
        return "turn off dark mode"
    if re.search(r"ஸ்கிரீன்ஷாட்|ஸ்க்ரீன்ஷாட்|திரைப்பிடிப்பு|திரையைப் படம்", t):
        return "take a screenshot"

    # -------------------------------------------------------------- answers
    if re.search(r"(நேரம்|டைம்|மணி)\s*(என்ன|எவ்வளவு|சொல்லு|ஆச்சு)|தேதி\s*(என்ன|சொல்லு)|இன்று என்ன நாள்", t):
        return "what time is it"
    m = re.fullmatch(r"(?:(?P<c>\S+?)\s*(?:ல|இல்|யில்|ஊர்)?\s*)?(?:இன்று|இன்னைக்கு|இப்போ|இப்போது|நாளை)?\s*வானிலை.*", t)
    if m and m.group("c"):
        city = next((en for ta, en in CITIES.items() if m.group("c").startswith(ta)), None)
        if city:
            return f"weather in {city}"
        if m.group("c") not in {"இன்று", "இன்னைக்கு", "இப்போ", "இப்போது", "நாளை", "என்ன"}:
            return f"weather in {m.group('c')}"
    if re.search(r"வானிலை|மழை வருமா", t):
        return "weather"
    m = re.fullmatch(r"(?P<a>\d+(?:\.\d+)?)\s*(?P<op>கூட்டல்|பிளஸ்|கழித்தல்|மைனஸ்|பெருக்கல்|இண்டு|வகுத்தல்|டிவைடட் பை)\s*(?P<b>\d+(?:\.\d+)?)"
                     r"\s*(?:என்ன|எவ்வளவு|=)?", t)
    if m:
        op = {"கூட்டல்": "plus", "பிளஸ்": "plus", "கழித்தல்": "minus", "மைனஸ்": "minus", "பெருக்கல்": "times",
              "இண்டு": "times", "வகுத்தல்": "divided by", "டிவைடட் பை": "divided by"}[m.group("op")]
        return f"what is {m.group('a')} {op} {m.group('b')}"

    # --------------------------------------------------------- music & video
    m = re.fullmatch(r"(?:யூடியூப்|யூட்யூப்)\S*\s+(?P<q>.+?)\s*(?:பாட்டு|பாடல்|பாடல்கள்|பாட்டுகள்|வீடியோ|சாங்ஸ்)?\S*\s*"
                     r"(?:போடு|ப்ளே|பாரு|பார்|இயக்கு|போடுங்க)\S*", t)
    if m:
        return f"play {m.group('q')} songs on youtube"
    m = re.fullmatch(r"(?P<q>.+?)\s*(?:ஐ|யை)?\s*(?:யூடியூப்|யூட்யூப்)\S*\s*(?:போடு|ப்ளே|பாரு|பார்|இயக்கு|போடுங்க)\S*", t)
    if m:
        return f"play {m.group('q')} on youtube"
    if re.fullmatch(r"(பாட்டு|பாடல்|பாடல்கள்|இசை|மியூசிக்|சாங்)\S*\s*(போடு|போடுங்க|ஒலிக்க|பாடு|ப்ளே|இயக்கு)\S*", t):
        return "play music"
    m = re.fullmatch(r"(?P<q>.+?)\s*(?:பாட்டு|பாடல்|பாடல்கள்|பாட்டுகள்|சாங்ஸ்|சாங்)\S*\s*(?:போடு|போடுங்க|ப்ளே|இயக்கு)\S*", t)
    if m:
        return f"play {m.group('q')} songs"
    if re.fullmatch(r"(பாட்டை|பாடலை|இசையை|மியூசிக்கை)?\s*(நிறுத்து|பாஸ்|பாஸ் பண்ணு)", t):
        return "pause music"
    if re.fullmatch(r"(பாட்டை|பாடலை|இசையை)?\s*(தொடர்|மறுபடி போடு|ரெஸ்யூம்)", t):
        return "resume music"

    # ---------------------------------------------------------------- search
    m = re.fullmatch(r"(?P<q>.+?)\s*(?:பற்றி|பத்தி)?\s*(?:கூகுள்|கூகிள்)?\S*\s*(?:தேடு|சர்ச்|தேடிப் பார்)\S*", t)
    if m:
        return f"search google for {m.group('q')}"

    # ------------------------------------------------------- on-screen control
    m = re.fullmatch(r"(?P<x>.+?)\s*(?:ஐ|யை|பட்டன்|பொத்தான்)?\s*(?:கிளிக்|க்ளிக்|அழுத்து|அமுக்கு|தொடு)\S*", t)
    if m:
        return f"click {to_english(m.group('x'))}"
    m = re.fullmatch(r"(?P<x>.+?)\s*(?:என்று|னு|ன்னு)?\s*(?:டைப்|தட்டச்சு)\S*", t)
    if m:
        return f"type {m.group('x')}"

    # ------------------------------------------------------- pages and apps
    m = re.fullmatch(r"(?P<p>.+?)\s*(?:பக்கத்துக்கு|பக்கம்|பேஜ்)?\s*(?:போ|போங்க|போகவும்|செல்|செல்லவும்|போய்)", t)
    if m:
        target = re.sub(r"(க்கு|உக்கு|கு)$", "", m.group("p").strip())
        english = to_english(target)
        if not TAMIL.search(english):
            return f"go to {english}"
    m = re.fullmatch(r"(?P<p>.+?)\s*(?:ஐ|யை|ஐக்)?\s*(?:காட்டு|காண்பி)\S*", t)
    if m and to_english(m.group("p")) in PAGE_WORDS:
        return f"go to {to_english(m.group('p'))}"
    m = re.fullmatch(r"(?P<a>.+?)\s*(?:ஐ|யை)?\s*(?:திற|திறக்க|திறந்து|திறங்க|ஓபன்|open)\S*", t)
    if m:
        return f"open {to_english(m.group('a'))}"
    return None


def strip_tamil_wake(text: str) -> tuple[bool, str]:
    m = _WAKE.match(text)
    return (True, text[m.end():].strip()) if m else (False, text)


# ------------------------------------------------------------------ replies
def _ta_time(iso: str | None, now: datetime | None = None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    now = now or datetime.now()
    h = dt.hour
    period = "காலை" if 4 <= h < 12 else "மதியம்" if 12 <= h < 16 else "மாலை" if 16 <= h < 19 else "இரவு"
    clock = f"{(h % 12) or 12}" + (f":{dt.minute:02d}" if dt.minute else "")
    day = "" if dt.date() == now.date() else "நாளை " if dt.date() == (now + timedelta(days=1)).date() \
        else f"{dt:%d/%m} அன்று "
    return f"{day}{period} {clock} மணிக்கு"


_SKY = [("thunder", "இடியுடன் மழை"), ("snow", "பனிப்பொழிவு"), ("drizzle", "தூறல்"), ("rain", "மழை"),
        ("shower", "மழை"), ("fog", "மூடுபனி"), ("overcast", "மேகமூட்டம்"), ("cloud", "ஓரளவு மேகமூட்டம்"),
        ("clear", "தெளிவான வானம்"), ("sun", "வெயில்")]


def _sky(text: str) -> str:
    low = (text or "").lower()
    return next((ta for en, ta in _SKY if en in low), "")


def tamil_reply(action: str | None, output: dict[str, Any] | None, ok: bool = True) -> str | None:
    """AION's answer in Tamil for an everyday action, or None to use the English message."""
    o = output or {}
    if not ok or o.get("status") == "FAILED":
        if action == "set_brightness":
            return "இந்தத் திரையின் வெளிச்சத்தை Windows மூலம் மாற்ற முடியவில்லை. திரையின் பட்டன்களைப் பயன்படுத்துங்கள்."
        if action == "play_music":
            return "அந்தப் பாடல் இந்தக் கணினியில் இல்லை. “யூடியூப்ல போடு” என்று சொல்லுங்கள்."
        if action == "open_application":
            return "அந்த ஆப் இந்தக் கணினியில் கிடைக்கவில்லை."
        if action == "get_weather":
            return "அந்த ஊரின் வானிலை கிடைக்கவில்லை."
        if action == "emergency_alert":
            return "அவசர தொடர்புகள் அமைக்கப்படவில்லை. செட்டிங்ஸில் “அவசர உதவி” பகுதியில் தேர்ந்தெடுங்கள்."
        if action == "send_whatsapp":
            return "அவருடைய நம்பர் என்னிடம் இல்லை. “அம்மா நம்பர் 98765 43210 சேமி” என்பது போல் சொல்லிச் சேமியுங்கள்."
        return "மன்னிக்கவும், அதைச் செய்ய முடியவில்லை."
    if action in {"play_music", "play_youtube"}:
        if o.get("source") == "youtube":
            return f"யூடியூபில் {o.get('query', '')} இயக்குகிறேன்."
        song = o.get("now_playing")
        return f"பாடல் இயக்குகிறேன்: {song}." if song else "பாடல் இயக்குகிறேன்."
    if action == "media_control":
        return {"next": "அடுத்த பாடல்.", "previous": "முந்தைய பாடல்.", "stop": "இசை நிறுத்தப்பட்டது."}.get(
            o.get("command", ""), "சரி.")
    if action == "set_volume":
        if o.get("muted") and "previous" in o and not o["previous"].get("muted"):
            return "ஒலி அணைக்கப்பட்டது."
        if o.get("muted"):
            return "ஒலி அணைக்கப்பட்டுள்ளது."
        return f"சத்தம் {o.get('volume')} சதவீதம்."
    if action == "set_brightness":
        return f"வெளிச்சம் {o.get('brightness')} சதவீதம்."
    if action == "set_dark_mode":
        return "இருண்ட பயன்முறை இயக்கப்பட்டது." if o.get("dark_mode") else "ஒளி பயன்முறை இயக்கப்பட்டது."
    if action == "open_settings_page":
        return f"{o.get('page', '')} அமைப்புகள் திறக்கப்பட்டது."
    if action == "take_screenshot":
        return "ஸ்கிரீன்ஷாட் Pictures கோப்புறையில் சேமிக்கப்பட்டது."
    if action == "open_application":
        return f"{o.get('opened', 'ஆப்')} திறக்கப்பட்டது."
    if action == "open_website":
        return "இணையதளம் திறக்கப்பட்டது."
    if action == "google_search":
        return f"கூகுளில் தேடுகிறேன்: {o.get('query', '')}."
    if action == "set_reminder" and (o.get("reminder") or {}).get("repeat") == "daily":
        r = o["reminder"]
        clock = _ta_time(r.get("due_at"), now=datetime.fromisoformat(r["due_at"]))  # same day: no date words
        return f"சரி, தினமும் {clock} நினைவூட்டுகிறேன்: {r.get('message', '')}."
    if action == "set_reminder":
        r = o.get("reminder") or {}
        return f"சரி, {_ta_time(r.get('due_at'))} நினைவூட்டுகிறேன்: {r.get('message', '')}."
    if action == "set_timer":
        r = o.get("reminder") or {}
        return f"டைமர் வைக்கப்பட்டது. {_ta_time(r.get('due_at'))} முடியும்."
    if action == "list_reminders":
        n = len(o.get("reminders") or [])
        return f"{n} நினைவூட்டல்கள் உள்ளன." if n else "நினைவூட்டல்கள் எதுவும் இல்லை."
    if action == "cancel_reminder":
        return "நினைவூட்டல் ரத்து செய்யப்பட்டது."
    if action == "add_note":
        items = o.get("items") or []
        if o.get("list") and o.get("list") != "notes":
            return f"{', '.join(items)} உங்கள் {o['list']} பட்டியலில் சேர்க்கப்பட்டது."
        return "குறிப்பு சேமிக்கப்பட்டது."
    if action == "show_notes":
        n = len(o.get("notes") or [])
        return f"{n} குறிப்புகள் உள்ளன." if n else "குறிப்புகள் எதுவும் இல்லை."
    if action == "remove_note":
        return "நீக்கப்பட்டது."
    if action == "get_weather":
        cur = o.get("current") or {}
        temp = cur.get("temperature")
        sky = _sky(cur.get("sky", ""))
        if temp is None:
            return None
        return f"{o.get('place', '')}: இப்போது {round(temp)} டிகிரி" + (f", {sky}." if sky else ".")
    if action == "current_time":
        now = datetime.now()
        return f"இப்போது {_ta_time(now.replace(second=0, microsecond=0).isoformat(), now).replace(' மணிக்கு', '')} மணி."
    if action == "calculate":
        return f"விடை {o.get('result')}."
    if action == "system_health":
        score = o.get("health_score")
        cpu = (o.get("cpu") or {}).get("percent")
        mem = (o.get("memory") or {}).get("percent")
        if score is None:
            return None
        state = "நன்றாக உள்ளது" if score >= 80 else "பரவாயில்லை" if score >= 55 else "கவனம் தேவை"
        return (f"உங்கள் கணினி நிலை {state}. மதிப்பெண் {score} / 100. "
                f"CPU {round(cpu or 0)} சதவீதம், நினைவகம் {round(mem or 0)} சதவீதம் பயன்பாட்டில் உள்ளது.")
    if action == "undo":
        return "முந்தைய நிலைக்கு மாற்றப்பட்டது."
    if action == "send_whatsapp":
        if o.get("sent"):
            return f"{o.get('contact', '')}-க்கு வாட்ஸ்அப்பில் அனுப்பப்பட்டது: {o.get('message_text', '')}"
        return f"{o.get('contact', '')}-க்கான மெசேஜ் வாட்ஸ்அப்பில் தயார். அனுப்ப Enter அழுத்துங்கள்."
    if action == "save_contact":
        return f"{o.get('name', '')} நம்பர் சேமிக்கப்பட்டது."
    if action == "check_scam":
        reasons = " ".join(str(r.get("ta", "")) for r in (o.get("reasons") or [])[:2])
        return f"{o.get('title_ta', '')}. {reasons + ' ' if reasons else ''}{o.get('advice_ta', '')}".strip()
    if action == "emergency_alert":
        sent, typed = o.get("sent_to") or [], o.get("typed_for") or []
        if sent:
            return f"உதவி செய்தி {', '.join(sent)}-க்கு அனுப்பப்பட்டது. அமைதியாக இருங்கள், உதவி வரும்."
        if typed:
            return f"உதவி செய்தி {', '.join(typed)}-க்கு தயார். அனுப்ப Enter அழுத்துங்கள்."
        return "உதவி செய்தியை அனுப்ப முடியவில்லை."
    if action == "list_contacts":
        n = len(o.get("contacts") or [])
        return f"{n} தொடர்புகள் சேமிக்கப்பட்டுள்ளன." if n else "தொடர்புகள் எதுவும் சேமிக்கப்படவில்லை."
    if action == "remove_contact":
        return "தொடர்பு நீக்கப்பட்டது."
    return None


# Short sentences the app itself says (hands-free mode, questions, pages).
PHRASES = {
    "yes?": "சொல்லுங்கள்?",
    "cancelled": "ரத்து செய்யப்பட்டது.",
    "hands_free_on": "கை இல்லா முறை இயக்கப்பட்டது. ஐயன் என்று சொல்லி கேளுங்கள்.",
    "hands_free_off": "கை இல்லா முறை நிறுத்தப்பட்டது.",
    "busy": "கொஞ்சம் காத்திருங்கள், முந்தைய வேலையைச் செய்துகொண்டிருக்கிறேன்.",
    "say_yes_no": "ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.",
    "unclear": "மன்னிக்கவும், புரியவில்லை. வேறு விதமாகச் சொல்லுங்கள்.",
}
