"""Tanglish: Tamil written in English letters ("amma ku hi anupu", "paatu podu").

Most Tamil speakers type Tamil this way on phones and computers. This module
turns everyday Tanglish requests into the plain English commands AION's rules
already understand. It is a hand-written rule set (word lists + patterns), not
machine translation, and it only fires when the text contains clear Tanglish
words, so ordinary English is left untouched.

Spelling varies a lot ("paatu/pattu/paattu", "kammi/kami"), so the word lists
include the common variants.
"""

from __future__ import annotations

import re

# Words that only appear in Tanglish (not in English sentences).
_MARKERS = re.compile(
    r"\b(podu|podunga|pottu|pannu|pannunga|pannuga|panni|thira|thirandhu|thiranga|thiraa|anupu|anuppu|anuppunga|"
    r"sollu|sollunga|kaatu|kaattu|kaami|thedu|theadu|eduthudu|edu|nippattu|niruthu|nirutthu|vai|vaiyi|vechu|"
    r"sethu|serthu|enna|evlo|evvalavu|epdi|eppadi|iruku|irukku|kalichu|kazhichu|kazhithu|manikku|mani|nimisham|"
    r"nimisha|nimidam|kammi|kami|korai|korachu|jaasthi|jasthi|kootu|kooti|athigam|venum|venam|kaapathunga|"
    r"kaapathu|kaappathunga|avasaram|aabathu|abathu|udhavi|udavi|udambu|vizhunthutten|vizhundhuten|vizhunthuten|"
    r"naalai|naale|dhinamum|dhinasari|thinamum|inniku|innikku|ippo|kizhamai|mazhai|varuma|paatu|paattu|pattu|"
    r"munnadi|adutha|pazhaya|thoonga|thanni|nyabagam|neram|kaalai|madhiyam|saayangalam|saayankalam|maalai|"
    r"raathiri|rathiri|iravu|vaanganum|pannanum|vandhutten|varuven|kattanum|paaka|kudikka|saapida|ella|um|"
    r"idhu|ithu|indha|intha|irukura|irukkura|kandupidi|kandupudi)\b", re.I)

_PERIOD_AM = r"kaalai|kaalaila|kalaila|morning|kaalai la"
_PERIOD_PM = r"madhiyam|mathiyam|afternoon|saayangalam|saayankalam|sayangalam|maalai|evening|raathiri|rathiri|iravu|night"
_UNTIL = r"(?:kalichu|kazhichu|kazhithu|kalithu|apram|appuram|aprom|later)"
_HELP = r"(?:pannu|pannunga|pannuga|panni\s*vidu|pannidu|seyyu|seyyunga)"
_VERB_END = rf"(?:\s+{_HELP})?$"


def looks_tanglish(text: str) -> bool:
    return bool(_MARKERS.search(text)) and not re.search(r"[^\x00-\x7f]", text)


def _clean(text: str) -> str:
    t = " ".join(text.lower().replace("?", " ").replace("!", " ").split()).strip(" .,")
    t = re.sub(r"^(?:konjam|please|plz|pls)\s+|\s+(?:please|plz|pls|konjam)$", "", t)
    return t


def _when(t: str) -> tuple[str | None, str]:
    """English time ("in 10 minutes", "at 5 pm tomorrow", "every day at 8 am") and the rest of the sentence."""
    rest, prefix, suffix = t, "", ""
    if re.search(r"\b(dhinamum|dhinasari|thinamum|daily|everyday|every day|ovvoru naalum)\b", rest):
        prefix = "every day "
        rest = re.sub(r"\b(dhinamum|dhinasari|thinamum|daily|everyday|every day|ovvoru naalum)\b", " ", rest)
    if re.search(r"\b(naalai|naale|nalaiku|naalaikku|tomorrow)\b", rest):
        suffix = " tomorrow"
        rest = re.sub(r"\b(naalai|naale|nalaiku|naalaikku|tomorrow)\b", " ", rest)
    m = re.search(rf"\b(\d+)\s*(?:nimisham|nimisha|nimidam|nimisam|minutes?|mins?)\s*{_UNTIL}?", rest)
    if m and re.search(_UNTIL, m.group(0)):
        return f"{prefix}in {m.group(1)} minutes", rest[:m.start()] + " " + rest[m.end():]
    m = re.search(rf"\b(\d+)\s*(?:mani\s*neram|hours?|hrs?)\s*{_UNTIL}", rest)
    if m:
        return f"{prefix}in {m.group(1)} hours", rest[:m.start()] + " " + rest[m.end():]
    m = re.search(rf"\b(?:({_PERIOD_AM})|({_PERIOD_PM}))?\s*(\d{{1,2}})(?:[:.](\d{{2}}))?\s*(?:manikku|mani\s*ku|mani|am|pm|o'?clock)\b", rest)
    if m:
        hour, minute = int(m.group(3)), m.group(4)
        word = m.group(0)
        if m.group(1) or re.search(r"\bam\b", word):
            ampm = "am"
        elif m.group(2) or re.search(r"\bpm\b", word):
            ampm = "pm"
        else:
            ampm = "pm" if 1 <= hour <= 6 else "am"
        clock = f"{hour}:{minute} {ampm}" if minute else f"{hour} {ampm}"
        return f"{prefix}at {clock}{suffix}", rest[:m.start()] + " " + rest[m.end():]
    return None, t


_EMERGENCY = re.compile(
    r"(?:enakku\s+)?(?:help\s+(?:pannunga|pannu|venum)|udhavi|udavi|kaapathunga|kaapathu|kaappathunga|kaapathungo|"
    r"avasaram|aabathu|abathu|udambu\s+sari\s*(?:illa|ille)|(?:naan\s+)?(?:keela\s+)?vizhun?th?h?utt?en|"
    r"(?:naan\s+)?keela\s+vizhunthen)(?:\s+(?:venum|pannunga|pannu|seyyunga|thevai|thevai\s+padudhu))?")


def translate_tanglish(text: str) -> str | None:
    """Plain English for an everyday Tanglish request, or None when it is not one."""
    if not looks_tanglish(text):
        return None
    t = _clean(text)
    if not t:
        return None

    # ------------------------------------------------------------ find in files
    m = re.fullmatch(r"(?P<q>.+?)\s+(?:nu\s+)?(?:irukura|irukkura|irukkira|ulla|pathi|patthi|vara|varra)\s+"
                     r"(?:file|files|document|documents|pdf)\s*(?:enga|engey|edhu|ethu|thedu|thedunga|kandupidi|"
                     r"kandupudi|kandupidinga|kaatu|kaattu)?(?:\s*(?:iruku|irukku))?", t)
    if m:
        return f"find files that mention {m.group('q')}"

    # ------------------------------------------------------------ scam check
    if re.fullmatch(r"(?:idhu|ithu|indha|intha|inda)\s*(?:message|msg|sms|link|mail|call|offer)?\s*(?:oru\s*)?"
                    r"(?:scam|fraud|fake|safe|unmaiya|unmai|poliya|bodhaiya|ematra|emathu)\s*(?:a|ah|aa|ha|dhana|thana|thaana)?"
                    r"(?:\s*(?:illaya|illaiya|nu)?\s*(?:paaru|paarunga|paarungo|sollu|sollunga|check pannu|check pannunga))?", t):
        return "is the copied message a scam"

    # ---------------------------------------------------------------- emergency
    if _EMERGENCY.fullmatch(t):
        return "help me"

    # ---------------------------------------------------------------- reminders
    if re.search(r"\b(?:remind|reminder|nyabagam\s*paduthu|nyabaga\s*paduthu|ninaivu\s*paduthu|ninaivupaduthu)\b", t) \
            and not re.search(r"\breminders?\s+(?:kaatu|kaattu|enna|cancel|delete)", t):
        when, rest = _when(t)
        if when:
            task = re.sub(r"\b(?:remind|reminder|pannu|pannunga|nyabagam|nyabaga|ninaivu|paduthu|ninaivupaduthu|"
                          r"enakku|ennai|nu|ku)\b", " ", rest)
            task = " ".join(task.split()).strip(" ,.") or "reminder"
            return f"remind me {when} to {task}"
    m = re.fullmatch(r"(\d+)\s*(?:nimisha|nimisham|nimidam|minutes?|mins?)\s*timer(?:\s+(?:vai|podu|set\s+pannu|vaiyi))?", t)
    if m:
        return f"set a {m.group(1)} minute timer"
    if re.fullmatch(r"(?:ella\s+)?reminders?(?:\s+um)?\s+(?:cancel|delete|clear|remove)" + _VERB_END, t):
        return "cancel all reminders"
    if re.fullmatch(r"(?:en\s+|ennoda\s+)?reminders?\s+(?:kaatu|kaattu|sollu|enna(?:\s+iruku|\s+irukku)?)", t):
        return "show my reminders"

    # ---------------------------------------------------------------- WhatsApp
    m = re.fullmatch(r"(?P<who>[a-z]+)(?:\s+oda)?\s+(?:number|no|phone\s+number|mobile\s+number)\s+(?P<num>\+?\d[\d\s-]{8,16}\d)\s+"
                     r"(?:save|add|store)" + _VERB_END, t)
    if m:
        return f"save {m.group('who')}'s number as {m.group('num')}"
    if re.fullmatch(r"(?:en\s+|ennoda\s+|save\s+panna\s+|saved\s+)?contacts?\s+(?:kaatu|kaattu|list|sollu)", t):
        return "show my saved contacts"
    m = re.fullmatch(r"(?P<who>[a-z]+?)\s*(?:ku|kku|kitta)\s+(?:whatsapp\s*la\s+)?(?P<msg>.+?)(?:\s+nu)?\s+"
                     r"(?:anupu|anuppu|anuppunga|anupunga|sollu|sollunga|send\s+pannu|message\s+pannu)", t)
    if m and m.group("who") not in {"ena", "enak", "naan", "una", "nama", "ung"}:
        return f"send {m.group('msg')} to {m.group('who')} on whatsapp"

    # ---------------------------------------------------------------- notes & lists
    list_name = r"(?P<l>shopping|to-?do|todo|grocery|maligai|velai)"
    m = re.fullmatch(rf"(?P<items>.+?)(?:\s+ah|\s+a)?\s+{list_name}\s+list\s*la\s+irundhu\s+(?:eduthudu|edu|remove|delete|neekku)"
                     + r"(?:\s+pannu)?", t)
    if m:
        return f"remove {m.group('items')} from my {m.group('l')} list"
    m = re.fullmatch(rf"(?P<items>.+?)\s+{list_name}\s+list\s*la\s+(?:sethu|serthu|add|podu|seru)" + _VERB_END, t)
    if m:
        return f"add {m.group('items')} to my {m.group('l')} list"
    m = re.fullmatch(rf"(?:en\s+|ennoda\s+)?{list_name}\s+list\s*(?:la\s+enna\s+(?:iruku|irukku)|kaatu|kaattu|sollu)", t)
    if m:
        return f"show my {m.group('l')} list"
    if re.fullmatch(rf"(?:en\s+)?{list_name}\s+list\s+(?:clear|kaali)" + _VERB_END, t):
        return f"clear my {re.search(list_name, t).group('l')} list"
    if re.fullmatch(r"(?:en\s+|ennoda\s+)?notes?\s+(?:kaatu|kaattu|sollu)", t):
        return "show my notes"
    m = re.fullmatch(r"(?P<t>.+?)(?:\s+nu)?\s+(?:note\s+pannu|note\s+pannunga|note\s+podu|ezhudhi\s+vai|ezhuthi\s+vai)", t)
    if m:
        return f"note {m.group('t')}"

    # ---------------------------------------------------------------- information
    if re.fullmatch(r"(?:ippo\s+)?(?:time|mani|neram)\s+(?:enna|evlo|evvalavu|sollu|aachu)|ippo\s+(?:time|mani)(?:\s+enna)?", t):
        return "what time is it"
    if re.fullmatch(r"(?:inniku|innikku|indru)\s+(?:enna\s+)?(?:date|thethi|thedhi|kizhamai|day)(?:\s+enna)?", t):
        return "what is the date today"
    m = re.fullmatch(r"(?P<c>[a-z ]+?)(?:\s+la)?\s+(?:weather|climate|vaanilai)(?:\s+(?:enna|sollu|epdi|eppadi|iruku))*", t)
    if m:
        return f"weather in {m.group('c')}"
    m = re.fullmatch(r"(?P<c>[a-z ]+?)\s+la\s+(?:mazhai|rain)\s+(?:varuma|peyyuma|varum\s*a)(?:\s+inniku)?", t)
    if m:
        return f"will it rain in {m.group('c')} today"
    if re.fullmatch(r"(?:en\s+|ennoda\s+)?(?:computer|pc|laptop|system|kanini)\s+(?:epdi|eppadi|status|nilamai|"
                    r"slow)(?:\s+(?:ah|a))?(?:\s+(?:iruku|irukku|sollu))?", t):
        return "tell me about my pc"
    if re.search(r"\bbattery\s+(?:evlo|evvalavu|epdi|status|percentage|enna)", t):
        return "battery status"
    m = re.fullmatch(r"(?P<a>\d+(?:\.\d+)?)\s+(?P<op>into|times|plus|minus|divided\s+by|by|perukkal|kootal|kazhithal|vaguthal)\s+"
                     r"(?P<b>\d+(?:\.\d+)?)(?:\s+(?:evlo|evvalavu|enna|equal))?", t)
    if m:
        op = {"into": "times", "perukkal": "times", "kootal": "plus", "kazhithal": "minus", "vaguthal": "divided by",
              "by": "divided by"}.get(m.group("op"), m.group("op"))
        return f"what is {m.group('a')} {op} {m.group('b')}"

    # ---------------------------------------------------------------- music & video
    m = re.fullmatch(r"youtube\s*la\s+(?P<q>.+?)(?:\s+(?:paatu|paattu|pattu|song|songs|video))?\s+"
                     r"(?:podu|podunga|play\s+pannu|paaru|pottu\s+vidu)", t)
    if m:
        return f"play {m.group('q')} on youtube"
    if re.fullmatch(r"(?:paatu|paattu|pattu|song|songs|music|paadal)\s+(?:nippattu|niruthu|nirutthu|stop)" + _VERB_END, t) \
            or re.fullmatch(r"(?:song|music|paatu)\s+(?:ah|a)\s+(?:stop|nippattu|niruthu)" + _VERB_END, t):
        return "pause the music"
    if re.fullmatch(r"pause" + _VERB_END, t):
        return "pause"
    if re.fullmatch(r"(?:adutha|next)\s+(?:paatu|paattu|pattu|song)(?:\s+(?:podu|podunga))?", t):
        return "next song"
    if re.fullmatch(r"(?:munnadi|munnaadi|previous|pona)\s+(?:paatu|paattu|pattu|song)(?:\s+(?:podu|podunga))?", t):
        return "previous song"
    if re.fullmatch(r"(?:paatu|paattu|pattu|song|songs|music|paadal)\s+(?:podu|podunga|play\s+pannu|pottu\s+vidu)", t):
        return "play music"
    m = re.fullmatch(r"(?P<q>.+?)\s+(?:paatu|paattu|pattu|songs?|paadal|padalgal)\s+(?:podu|podunga|play\s+pannu|pottu\s+vidu)", t)
    if m:
        q = re.sub(r"\bpazhaya\b", "old", m.group("q"))
        return f"play {q} songs"

    # ---------------------------------------------------------------- sound & screen
    dev = r"(?P<d>volume|sound|soundu|brightness|velicham)"
    m = re.fullmatch(rf"{dev}\s+(?P<n>\d{{1,3}})\s*(?:%|percent)?\s*(?:vai|vaiyi|vechu|podu|set\s+pannu|aakku)", t)
    if m:
        what = "brightness" if m.group("d") in {"brightness", "velicham"} else "volume"
        return f"set {what} to {m.group('n')}"
    m = re.fullmatch(rf"{dev}(?:\s+(?:ah|a))?(?:\s+konjam)?\s+(?P<how>jaasthi|jasthi|kootu|kooti|athigam|increase|up|yethu|"
                     rf"kammi|kami|korai|korachu|kurai|decrease|down|irakku)" + _VERB_END, t)
    if m:
        up = m.group("how") in {"jaasthi", "jasthi", "kootu", "kooti", "athigam", "increase", "up", "yethu"}
        if m.group("d") in {"brightness", "velicham"}:
            return "increase the brightness" if up else "decrease the brightness"
        return "volume up" if up else "volume down"
    if re.fullmatch(r"(?:sound|soundu|volume)\s+(?:on)" + _VERB_END, t):
        return "unmute"
    if re.fullmatch(r"(?:mute|sound\s+off|sound\s+illama)" + _VERB_END, t):
        return "mute"
    if re.fullmatch(r"screenshot\s+(?:edu|eduthudu|eduthu\s+vai|pannu|podu)", t):
        return "take a screenshot"
    m = re.fullmatch(r"dark\s+mode\s+(?P<s>on|off)" + _VERB_END, t)
    if m:
        return f"turn {m.group('s')} dark mode"

    # ---------------------------------------------------------------- search & apps
    m = re.fullmatch(r"(?:google\s*la\s+)?(?P<q>.+?)\s+(?:thedu|theadu|search(?:\s+pannu|\s+pannunga)?)", t)
    if m:
        return f"search google for {m.group('q')}"
    m = re.fullmatch(r"(?P<a>.+?)\s+(?:thira|thiraa|thirandhu|thiranga|thirangal|open(?:\s+pannu|\s+pannunga|\s+pannuga)?)", t)
    if m:
        return f"open {m.group('a')}"
    # "<English verb> pannu": "spb songs play pannu", "shopping list clear pannu"
    m = re.fullmatch(r"(?P<x>.+?)\s+(?P<v>play|stop|close|cancel|clear|save|delete|start|pause)\s+" + _HELP, t)
    if m:
        return f"{m.group('v')} {m.group('x')}"
    return None
