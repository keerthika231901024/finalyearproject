"""Scam checker: "is this message safe?".

Fully offline and rule based: no message ever leaves the PC. Each rule looks for
one warning sign seen in common Indian SMS / WhatsApp frauds (OTP and PIN
requests, KYC / account-block threats, prize and lottery bait, UPI "collect"
tricks, remote-access apps, fake parcel / police "digital arrest" calls, job
offers that ask for a fee, shortened or look-alike links) in English, Tamil
and Tanglish. Signs add up to a score and the verdict says why, in plain words.

It is a helper, not a guarantee: "no warning signs" never means "safe", so
the answer always says to check with family or the bank when unsure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_CHARS = 5000


@dataclass(frozen=True)
class Rule:
    code: str
    weight: float
    pattern: re.Pattern[str]
    en: str
    ta: str


def _r(code: str, weight: float, pattern: str, en: str, ta: str) -> Rule:
    return Rule(code, weight, re.compile(pattern, re.I), en, ta)


RULES: list[Rule] = [
    _r("otp", 4, r"\b(otp|one[- ]time password|verification code|cvv|upi pin|atm pin|m-?pin)\b.{0,60}\b(share|send|tell|give|forward|enter|provide|reply)"
                 r"|\b(share|send|tell|give|forward|provide|reply with)\b.{0,40}\b(otp|cvv|upi pin|atm pin|pin|password)\b"
                 r"|ஓடிபி|ஓ\.டி\.பி|\botp\b.{0,30}\b(sollunga|anupunga|kudunga)",
       "It asks for an OTP, PIN, CVV or password. Banks never ask for these.",
       "OTP, PIN அல்லது பாஸ்வேர்டு கேட்கிறது. வங்கிகள் இதை ஒருபோதும் கேட்காது."),
    _r("account_block", 3, r"\b(kyc|pan|aadhaa?r|sim|account|card|wallet)\b.{0,50}\b(block|blocked|suspend|suspended|deactivat\w*|clos(e|ed)|expire\w*|freez\w*|on hold)"
                           r"|\b(update|complete|verify)\b.{0,15}\b(kyc|pan|aadhaa?r)\b"
                           r"|கணக்கு.{0,20}(முடக்க|நிறுத்த|மூட)|கேஒய்சி|kyc update pannunga",
       "It threatens that your account, card or SIM will be blocked unless you act.",
       "உங்கள் கணக்கு, கார்டு அல்லது சிம் முடக்கப்படும் என்று பயமுறுத்துகிறது."),
    _r("prize", 3, r"\b(you have won|you won|winner|lottery|lucky draw|jackpot|prize money|won a prize|selected for (a )?(reward|gift|prize)|cash ?prize|bumper)\b"
                   r"|லாட்டரி|பரிசு.{0,20}(வென்|கிடைத்)|பரிசுத் தொகை|\b(prize|lottery)\b.{0,20}\b(adichirukku|vizhundhirukku|kedachirukku)",
       "It says you won a prize or lottery you never entered.",
       "நீங்கள் கலந்துகொள்ளாத லாட்டரி அல்லது பரிசு வென்றதாகச் சொல்கிறது."),
    _r("fee", 2, r"\b(processing|registration|delivery|clearance|tax|release|security|refundable|joining|small)\s+(fee|charge|amount|deposit)\b"
                 r"|\bpay\b.{0,25}\b(to (receive|claim|release|get))\b|\b(advance|token) (amount|payment)\b"
                 r"|கட்டணம் (செலுத்த|கட்ட)|பணம் (அனுப்ப|கட்ட)",
       "It asks you to pay a fee first to receive money or a prize.",
       "பணம் பெறுவதற்கு முன் கட்டணம் செலுத்தச் சொல்கிறது."),
    _r("upi_collect", 4, r"\b(collect request|payment request)\b.{0,40}\b(approve|accept)|\b(approve|accept)\b.{0,30}\b(request|upi)\b.{0,20}\b(receive|get|refund|credit)"
                         r"|\b(enter|type) (your )?(upi )?pin\b.{0,25}\b(receive|get|refund|credit)|\bscan\b.{0,25}\bqr\b.{0,30}\b(receive|get|refund|credit)",
       "It asks you to approve a UPI request, enter your PIN or scan a QR code to *receive* money. "
       "You never need your PIN to receive money.",
       "பணம் *பெற* UPI PIN போடச் சொல்கிறது அல்லது QR ஸ்கேன் செய்யச் சொல்கிறது. பணம் பெற PIN தேவையில்லை."),
    _r("remote_app", 4, r"\b(anydesk|any desk|teamviewer|team viewer|quick ?support|rustdesk|airdroid|screen ?share|remote access)\b",
       "It asks you to install a screen-sharing app (like AnyDesk). That gives a stranger control of your device.",
       "AnyDesk போன்ற திரை பகிர்வு ஆப்பை நிறுவச் சொல்கிறது. அது அந்நியருக்கு உங்கள் சாதனத்தைக் கொடுக்கும்."),
    _r("digital_arrest", 4, r"\bdigital arrest\b|\b(parcel|courier|package|fedex|dhl)\b.{0,80}\b(drugs|narcotics|illegal|seized|customs|police|cbi|ncb|cyber ?crime)\b"
                            r"|\b(cbi|police|ncb|customs|cyber ?crime|ed officer|rbi officer)\b.{0,60}\b(arrest|case filed|warrant|fir)\b",
       "It claims police, CBI or customs will arrest you. Real police never do this over a message or video call.",
       "போலீஸ் அல்லது CBI கைது செய்யும் என்று மிரட்டுகிறது. உண்மையான போலீஸ் இப்படி மெசேஜில் செய்வதில்லை."),
    _r("job", 2, r"\b(work from home|part[- ]?time job|earn (rs\.?|₹|inr)?\s?\d[\d,]*\s*(per|a|/)\s*(day|hour|daily)|daily income|lik(e|ing) (youtube )?videos|"
                 r"rate (hotels|products)|simple tasks?.{0,20}earn|telegram task)\b|வீட்டிலிருந்தே வேலை|தினமும் .{0,15}சம்பாதி",
       "It offers easy money for simple online tasks, a common job scam.",
       "எளிய ஆன்லைன் வேலைக்கு அதிக பணம் என்கிறது. இது பொதுவான வேலை மோசடி."),
    _r("power_cut", 4, r"\b(electricity|power|eb|current)\b.{0,40}\b(disconnect\w*|cut|stop\w*)\b.{0,60}\b(tonight|today|9[:.]?30|immediately|call)",
       "It threatens to cut your electricity tonight unless you call or pay. The board sends bills, not threats.",
       "இன்று இரவு மின்சாரம் துண்டிக்கப்படும் என்று மிரட்டுகிறது."),
    _r("personal_data", 3, r"\b(send|share|provide|update|confirm|verify|reply with|enter|submit|fill( in)?)\b.{0,30}\b(aadhaa?r( number)?|pan (number|card)|bank details|account number|card number|debit card|credit card|date of birth)\b",
       "It asks for your Aadhaar, PAN, card or bank details.",
       "ஆதார், பான், கார்டு அல்லது வங்கி விவரங்களைக் கேட்கிறது."),
    _r("urgency", 1, r"\b(urgent|urgently|immediately|right now|within (24|48) ?(hours|hrs)|today only|last chance|act now|final (notice|warning)|expires? (today|tonight|soon))\b"
                     r"|உடனே|உடனடியாக|இன்றே கடைசி|\b(udane|ippove)\b",
       "It rushes you (\"urgent\", \"within 24 hours\"). Scammers hurry you so you don't think.",
       "அவசரப்படுத்துகிறது. யோசிக்க விடாமல் இருக்கவே மோசடிக்காரர்கள் இப்படிச் செய்வார்கள்."),
    _r("stranger_family", 3, r"\b(hi|hello) (mum|mom|dad|amma|appa)\b.{0,60}\b(new number|lost (my )?phone|phone (is )?broken)\b"
                             r"|\bnew number\b.{0,60}\b(send|need) (money|rs|₹)",
       "Someone says they are family on a new number and needs money. Call the old number first.",
       "குடும்பத்தினர் புதிய எண்ணிலிருந்து பணம் கேட்பதாகச் சொல்கிறது. பழைய எண்ணுக்கு அழைத்துச் சரிபாருங்கள்."),
]

# Shorteners hide where a link really goes.
_SHORTENERS = {"bit.ly", "tinyurl.com", "goo.gl", "t.ly", "cutt.ly", "is.gd", "rb.gy", "shorturl.at", "tiny.cc",
               "ow.ly", "rebrand.ly", "t.co", "s.id", "v.gd", "bitly.com", "shorturl.com"}
_ODD_TLDS = (".xyz", ".top", ".click", ".live", ".buzz", ".rest", ".icu", ".cyou", ".sbs", ".monster", ".zip", ".mov", ".tk", ".ml", ".ga", ".cf", ".gq")
# A brand name inside a domain that is not that brand's own domain is a look-alike.
_BRANDS = {
    "sbi": ("sbi.co.in", "onlinesbi.sbi", "sbi.bank.in", "sbicard.com"),
    "hdfc": ("hdfcbank.com", "hdfc.com", "hdfcbank.bank.in"),
    "icici": ("icicibank.com", "icici.bank.in"),
    "axis": ("axisbank.com", "axis.bank.in"),
    "kotak": ("kotak.com", "kotak.bank.in"),
    "paytm": ("paytm.com",), "phonepe": ("phonepe.com",), "gpay": ("pay.google.com",),
    "amazon": ("amazon.in", "amazon.com", "amzn.in", "amzn.to"),
    "flipkart": ("flipkart.com", "fkrt.it"), "irctc": ("irctc.co.in",),
    "uidai": ("uidai.gov.in",), "aadhaar": ("uidai.gov.in", "myaadhaar.uidai.gov.in"),
    "incometax": ("incometax.gov.in",), "epfo": ("epfindia.gov.in", "epfo.gov.in"),
    "indiapost": ("indiapost.gov.in",), "tneb": ("tnebltd.gov.in", "tangedco.org", "tnpdcl.org"),
    "whatsapp": ("whatsapp.com", "wa.me"), "google": ("google.com", "google.co.in", "goo.gl"),
}
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"')]+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|in|net|org|co|xyz|top|click|live|"
                  r"buzz|info|online|site|ly|gl|gd|at|me|to|icu|tk|ml|sbs|cyou|rest)(?:/[^\s<>\"')]*)?", re.I)


def _host(url: str) -> str:
    if not re.match(r"https?://", url, re.I):
        url = "http://" + url
    try:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _owned(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def link_signs(text: str) -> list[dict[str, str | float]]:
    signs: list[dict[str, str | float]] = []
    seen: set[str] = set()
    for m in _URL.finditer(text):
        host = _host(m.group(0))
        if not host or host in seen:
            continue
        seen.add(host)
        if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
            signs.append({"code": "ip_link", "weight": 3, "host": host,
                          "en": f"The link {host} is a bare number address, not a real company website.",
                          "ta": f"{host} என்ற லிங்க் நிறுவனத்தின் இணையதளம் அல்ல."})
        elif host in _SHORTENERS:
            signs.append({"code": "short_link", "weight": 2, "host": host,
                          "en": f"The link uses a shortener ({host}) that hides where it really goes.",
                          "ta": f"லிங்க் ({host}) உண்மையில் எங்கே போகிறது என்பதை மறைக்கிறது."})
        else:
            squashed = host.replace("-", "").replace(".", "")
            brand = next((b for b, own in _BRANDS.items() if b in squashed and not _owned(host, own)), None)
            if brand:
                signs.append({"code": "lookalike", "weight": 3, "host": host,
                              "en": f"The link {host} pretends to be {brand.upper()} but is not its real website.",
                              "ta": f"{host} என்ற லிங்க் {brand.upper()} போல நடிக்கிறது; அது உண்மையான இணையதளம் அல்ல."})
            elif host.endswith(_ODD_TLDS):
                signs.append({"code": "odd_domain", "weight": 1.5, "host": host,
                              "en": f"The link {host} uses an unusual web address ending often used by scams.",
                              "ta": f"{host} என்ற லிங்க் மோசடிகளில் அடிக்கடி வரும் முகவரி."})
    return signs


# Real bank messages warn "do not share this OTP": that warning must not count as a request for it.
_SAFETY_NOTE = re.compile(r"\b(?:do not|don'?t|dont|never|not to|pls do not|please do not)\s+(?:share|disclose|tell|give|reveal|forward)\b[^.!\n]*"
                          r"|\b(?:will |would )?never (?:ask|asks|call|calls)\b[^.!\n]*"
                          r"|யாருடனும் பகிர வேண்டாம்|பகிர வேண்டாம்", re.I)


def check_text(text: str) -> dict:
    """Scores one message. Returns verdict (scam | suspicious | no_signs), score and the reasons."""
    text = (text or "").strip()[:MAX_CHARS]
    if not text:
        raise ValueError("Paste or copy the message you want to check first.")
    flat = _SAFETY_NOTE.sub(" ", re.sub(r"\s+", " ", text))
    reasons = [{"code": r.code, "weight": r.weight, "en": r.en, "ta": r.ta} for r in RULES if r.pattern.search(flat)]
    links = link_signs(flat)
    reasons += links
    score = sum(float(r["weight"]) for r in reasons)
    # A link alone is common; a link together with another sign is the classic pattern.
    if links and len(reasons) > len(links):
        score += 1
    verdict = "scam" if score >= 4 else "suspicious" if score >= 2 else "no_signs"
    reasons.sort(key=lambda r: -float(r["weight"]))
    return {"verdict": verdict, "score": round(score, 1), "reasons": reasons, "checked_chars": len(text)}


ADVICE_EN = {
    "scam": "This looks like a scam. Do not click links, do not pay, and never share an OTP or PIN. "
            "Delete it, or ask family. To report it, call 1930 (Cyber Crime helpline).",
    "suspicious": "Be careful: this message has warning signs. Check with your bank or family using a number you already know.",
    "no_signs": "I found no common scam signs. That does not prove it is safe, so still never share an OTP or PIN.",
}
ADVICE_TA = {
    "scam": "இது மோசடி போலத் தெரிகிறது. லிங்கைத் தொடாதீர்கள், பணம் அனுப்பாதீர்கள், OTP அல்லது PIN சொல்லாதீர்கள். "
            "புகார் செய்ய 1930 அழைக்கவும்.",
    "suspicious": "கவனம்: இந்த மெசேஜில் எச்சரிக்கை அறிகுறிகள் உள்ளன. உங்களுக்குத் தெரிந்த எண்ணில் வங்கி அல்லது குடும்பத்தினரிடம் சரிபாருங்கள்.",
    "no_signs": "பொதுவான மோசடி அறிகுறிகள் இல்லை. ஆனாலும் OTP அல்லது PIN யாருக்கும் சொல்லாதீர்கள்.",
}
TITLE_EN = {"scam": "Very likely a scam", "suspicious": "Suspicious", "no_signs": "No scam signs found"}
TITLE_TA = {"scam": "மோசடியாக இருக்க வாய்ப்பு அதிகம்", "suspicious": "சந்தேகத்திற்குரியது", "no_signs": "மோசடி அறிகுறிகள் இல்லை"}


def read_clipboard() -> str:
    """The text the user just copied. Only read when they ask to check "the copied message"."""
    import win32clipboard  # pywin32

    win32clipboard.OpenClipboard()
    try:
        if not win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            return ""
        return str(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT) or "")
    finally:
        win32clipboard.CloseClipboard()
