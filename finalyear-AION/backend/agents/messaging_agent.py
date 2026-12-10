"""MessagingAgent: "say hi to Amma on WhatsApp".

* Contacts (name -> phone number) are saved in AION on this PC by the user:
  "save Amma's number as 98765 43210". AION never reads the phone's or
  WhatsApp's contact list.
* Sending opens the chat in WhatsApp Desktop with WhatsApp's own click-to-chat
  link (whatsapp://send?phone=...&text=...), which puts the message in the
  chat box. AION then presses Enter only if the WhatsApp window is the one in
  front; otherwise the message is left typed for the user to send.
* Sending is HIGH risk in the security gate: the user always confirms the
  person and the exact words first (by click or by saying "yes"). A sent
  message cannot be undone.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import time
from typing import Any, Callable
from urllib.parse import quote

from sqlalchemy import select

from backend.agents.base_agent import BaseAgent
from backend.memory.database import SessionLocal
from backend.models.database_models import ContactRecord
from backend.security.crypto import blind_index

# Family words in Tamil script -> the way they are usually saved ("Amma").
_TAMIL_NAMES = {
    "அம்மா": "amma", "அப்பா": "appa", "அக்கா": "akka", "அண்ணா": "anna", "அண்ணன்": "annan", "தம்பி": "thambi",
    "தங்கை": "thangai", "தங்கச்சி": "thangachi", "பாட்டி": "paati", "தாத்தா": "thatha", "மாமா": "mama",
    "அத்தை": "athai", "சித்தி": "chithi", "சித்தப்பா": "chithappa", "பெரியப்பா": "periyappa",
    "பெரியம்மா": "periyamma", "மனைவி": "wife", "கணவர்": "husband",
}
_DATIVE = re.compile(r"(வுக்கு|க்கு|உக்கு|கு|யிடம்|இடம்)$")


def contact_key(name: str) -> str:
    """Normalised name used to find a contact ("my Amma's" -> "amma")."""
    text = (name or "").strip()
    text = _DATIVE.sub("", text)
    for ta, latin in _TAMIL_NAMES.items():
        if text == ta:
            return latin
    text = re.sub(r"^(my|our|the|to)\s+", "", text.lower())
    text = re.sub(r"('s|’s)$", "", text)
    text = re.sub(r"\s+(number|phone|mobile|contact|whatsapp)$", "", text)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()[:64]


def normalise_phone(raw: str, country_code: str = "91") -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if str(raw).strip().startswith("00"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        digits = country_code + digits
    if not 11 <= len(digits) <= 15:
        raise ValueError("That doesn't look like a phone number. Say the 10-digit mobile number.")
    return digits


def find_contact(name: str) -> dict[str, str] | None:
    key = contact_key(name)
    if not key:
        return None
    with SessionLocal() as db:
        row = db.scalar(select(ContactRecord).where(ContactRecord.key == blind_index(key)))
        return {"name": row.name, "phone": row.phone} if row else None


def _press_enter() -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(0x0D, 0, 0, 0)
    user32.keybd_event(0x0D, 0, 2, 0)


def _whatsapp_in_front() -> bool:
    try:
        import psutil
        import win32gui  # type: ignore
        import win32process  # type: ignore
    except ImportError:
        return False
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return False
    title = win32gui.GetWindowText(hwnd) or ""
    try:
        exe = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower()
    except Exception:  # noqa: BLE001
        exe = ""
    return exe.startswith("whatsapp") or ("whatsapp" in title.lower() and exe in {"applicationframehost.exe", ""})


class MessagingAgent(BaseAgent):
    """WhatsApp messages to the user's saved contacts, always confirmed first."""

    name = "MessagingAgent"
    EXECUTABLE_ACTIONS = frozenset({"send_whatsapp", "save_contact", "list_contacts", "remove_contact",
                                    "emergency_alert", "care_alert", "set_emergency_contacts",
                                    "get_emergency_contacts"})

    def __init__(self, opener: Callable[[str], None] | None = None, in_front: Callable[[], bool] | None = None,
                 press_enter: Callable[[], None] | None = None, sleep: Callable[[float], None] | None = None) -> None:
        self._open = opener or os.startfile  # type: ignore[attr-defined]
        self._in_front = in_front or _whatsapp_in_front
        self._enter = press_enter or _press_enter
        self._sleep = sleep or time.sleep

    @staticmethod
    def _country_code() -> str:
        from backend.memory.preferences import get_preference

        return re.sub(r"\D", "", get_preference("phone_country_code", "91") or "91") or "91"

    # ------------------------------------------------------------ contacts
    def save_contact(self, name: str, phone: str) -> dict[str, Any]:
        key = contact_key(name)
        if not key:
            raise ValueError("Say the person's name, for example \"save Amma's number as 98765 43210\".")
        number = normalise_phone(phone, self._country_code())
        display = name.strip()
        display = _DATIVE.sub("", display)
        display = re.sub(r"^(my|our|the)\s+", "", display, flags=re.I)
        display = re.sub(r"('s|’s)$", "", display).strip()
        display = display[:1].upper() + display[1:] if display.isascii() else display
        with SessionLocal() as db:
            row = db.scalar(select(ContactRecord).where(ContactRecord.key == blind_index(key)))
            if row:
                row.phone, row.name = number, display
            else:
                db.add(ContactRecord(key=blind_index(key), name=display[:64], phone=number))
            db.commit()
        return {"action": "save_contact", "status": "COMPLETED", "name": display, "phone": number,
                "message": f"Saved {display}'s number (+{number}). Now you can say \"say hi to {display}\"."}

    def list_contacts(self) -> dict[str, Any]:
        with SessionLocal() as db:
            rows = db.scalars(select(ContactRecord)).all()  # names are encrypted, so sort here
            contacts = sorted(({"name": r.name, "phone": r.phone} for r in rows), key=lambda c: c["name"].lower())
        return {"action": "list_contacts", "status": "COMPLETED", "contacts": contacts,
                "message": f"{len(contacts)} contact(s) saved." if contacts else "No contacts saved yet."}

    def remove_contact(self, name: str) -> dict[str, Any]:
        key = contact_key(name)
        with SessionLocal() as db:
            row = db.scalar(select(ContactRecord).where(ContactRecord.key == blind_index(key)))
            if not row:
                return {"action": "remove_contact", "status": "FAILED", "error": "Not found",
                        "message": f"No contact called {name}."}
            out = {"name": row.name, "phone": row.phone}
            db.delete(row)
            db.commit()
        return {"action": "remove_contact", "status": "COMPLETED", "removed": out,
                "message": f"Removed {out['name']} from your contacts."}

    # ------------------------------------------------------------- sending
    def send_whatsapp(self, contact: str, message: str, send: bool = True) -> dict[str, Any]:
        text = " ".join(str(message or "").split())
        if not text:
            raise ValueError("Say what message to send.")
        if len(text) > 1000:
            raise ValueError("That message is too long to send by voice.")
        person = find_contact(contact)
        if person is None and re.fullmatch(r"[+\d][\d\s-]{9,17}", contact.strip()):
            person = {"name": contact.strip(), "phone": normalise_phone(contact, self._country_code())}
        if person is None:
            raise LookupError(f"I don't have {contact}'s number yet. Say \"save {contact}'s number as\" "
                              "and the number, or add it in Settings > Contacts.")
        link = f"whatsapp://send?phone={person['phone']}&text={quote(text)}"
        try:
            self._open(link)
        except OSError as exc:
            raise RuntimeError("WhatsApp Desktop is not installed on this PC (get it from the Microsoft Store).") from exc

        sent = False
        if send:
            # Wait for WhatsApp to come to the front with the chat open, then press Enter.
            for _ in range(20):
                if self._in_front():
                    break
                self._sleep(0.5)
            self._sleep(2.0)  # the chat and the typed message need a moment to load
            if self._in_front():
                self._enter()
                sent = True
        result = {"action": "send_whatsapp", "status": "COMPLETED", "contact": person["name"],
                  "message_text": text, "sent": sent}
        result["message"] = (f"Sent \"{text}\" to {person['name']} on WhatsApp." if sent else
                             f"The message to {person['name']} is typed in WhatsApp. Press Enter to send it.")
        return result

    # ------------------------------------------------------------ emergency
    def get_emergency_contacts(self) -> dict[str, Any]:
        from backend.memory.preferences import get_preference

        try:
            names = [str(n) for n in json.loads(get_preference("emergency_contacts", "[]") or "[]")]
        except ValueError:
            names = []
        note = get_preference("emergency_note", "") or ""
        return {"action": "get_emergency_contacts", "status": "COMPLETED", "names": names, "note": note,
                "message": (f"Emergency contacts: {', '.join(names)}." if names else "No emergency contacts chosen yet.")}

    def set_emergency_contacts(self, names: list[str], note: str = "") -> dict[str, Any]:
        from backend.memory.preferences import set_preference

        chosen: list[str] = []
        for name in names or []:
            person = find_contact(str(name))
            if person is None:
                raise LookupError(f"{name} is not in your contacts. Save their number first.")
            if person["name"] not in chosen:
                chosen.append(person["name"])
        if len(chosen) > 5:
            raise ValueError("Choose up to 5 emergency contacts.")
        note = " ".join(str(note or "").split())[:300]
        set_preference("emergency_contacts", json.dumps(chosen))
        set_preference("emergency_note", note)
        return {"action": "set_emergency_contacts", "status": "COMPLETED", "names": chosen, "note": note,
                "message": (f"Saved. In an emergency say \"help me\" and AION will alert {', '.join(chosen)}."
                            if chosen else "Emergency contacts cleared.")}

    def emergency_alert(self, send: bool = True) -> dict[str, Any]:
        """WhatsApp "please help" to every emergency contact (the user confirms first)."""
        from backend.memory.preferences import get_preference

        setup = self.get_emergency_contacts()
        if not setup["names"]:
            raise LookupError("No emergency contacts are set. Choose them in Settings > Emergency help.")
        who = get_preference("user_name", "") or "Your family member"
        text = (f"HELP NEEDED: {who} asked AION for help at {time.strftime('%I:%M %p').lstrip('0')}. "
                "Please call or check on them right away.")
        if setup["note"]:
            text += f" {setup['note']}"
        return self._send_to_emergency_contacts(text, send, "emergency_alert", "Help alert sent")

    def _send_to_emergency_contacts(self, text: str, send: bool, action: str, sent_label: str) -> dict[str, Any]:
        setup = self.get_emergency_contacts()
        if not setup["names"]:
            raise LookupError("No emergency contacts are set. Choose them in Settings > Emergency help.")
        results, failed = [], []
        for name in setup["names"]:
            try:
                r = self.send_whatsapp(name, text, send=send)
                results.append({"name": r["contact"], "sent": r["sent"]})
            except Exception as exc:  # noqa: BLE001 - try every contact, report each
                failed.append({"name": name, "error": str(exc)})
        sent = [r["name"] for r in results if r["sent"]]
        typed = [r["name"] for r in results if not r["sent"]]
        parts = []
        if sent:
            parts.append(f"{sent_label} to {', '.join(sent)}.")
        if typed:
            parts.append(f"The alert is typed for {', '.join(typed)}; press Enter in WhatsApp to send.")
        if failed:
            parts.append(f"Could not reach {', '.join(f['name'] for f in failed)}.")
        status = "COMPLETED" if results else "FAILED"
        return {"action": action, "status": status, "sent_to": sent, "typed_for": typed,
                "failed": failed, "message_text": text, "message": " ".join(parts) or "No alert could be sent.",
                **({"error": failed[0]["error"]} if not results else {})}

    def care_alert(self, kind: str, label: str, asked_at: str = "", send: bool = True) -> dict[str, Any]:
        """Caregiver check-in went unanswered: tell the emergency contacts (no "help needed" panic,
        just "please check on them"). Only the CareService calls this, after the user's consent."""
        from backend.memory.preferences import get_preference

        who = get_preference("user_name", "") or "Your family member"
        at = f" at {asked_at}" if asked_at else ""
        if kind == "medicine":
            text = (f"AION check-in: {who} has not confirmed \"{label}\" (reminder{at}). "
                    "Please give them a call when you can.")
        else:
            text = (f"AION check-in: {who} did not answer the daily \"Are you okay?\" check{at}. "
                    "Please call or check on them.")
        return self._send_to_emergency_contacts(text, send, "care_alert", "Family told")

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
