"""Caregiver check-in.

Two kinds of check, both off by default and switched on in Settings:

* medicine - after a daily reminder fires ("take my tablets"), AION asks
  "Did you do it?". "Not yet" asks again 15 minutes later (twice at most).
* checkin  - once a day at the time the user picks, AION asks "Are you okay?".

If a question is still unanswered when the wait time is over, and only if the
user ticked "Tell my family" and agreed to it, AION sends one calm WhatsApp
message to the emergency contacts. That alert still goes through the
SecurityGate (it needs the messaging permission and is audit-logged); the
consent given in Settings stands in for the "are you sure?" click, because the
whole point is that the user may not be able to click. Without consent the
check is only recorded as missed.

Honest limits: checks only happen while the PC is on and AION is running, and a
daily check-in that was missed by more than three hours (for example the PC was
off in the morning) is skipped rather than alarming the family in the evening.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy import select

from backend.memory.database import SessionLocal
from backend.memory.preferences import get_preference, set_preference
from backend.models.database_models import CareCheckRecord

log = logging.getLogger("aion.care")

REASK_MINUTES = 15
MAX_SNOOZES = 2
CHECKIN_WINDOW = timedelta(hours=3)
WAIT_RANGE = (10, 240)


def settings() -> dict[str, Any]:
    wait = get_preference("care_wait_minutes", "30") or "30"
    try:
        wait_i = min(max(int(wait), WAIT_RANGE[0]), WAIT_RANGE[1])
    except ValueError:
        wait_i = 30
    return {
        "medicine": get_preference("care_medicine", "0") == "1",
        "checkin": get_preference("care_checkin", "0") == "1",
        "checkin_time": get_preference("care_checkin_time", "09:00") or "09:00",
        "wait_minutes": wait_i,
        "tell_family": get_preference("care_tell_family", "0") == "1",
        "consent_at": get_preference("care_consent_at", "") or "",
    }


def save_settings(*, medicine: bool | None = None, checkin: bool | None = None, checkin_time: str | None = None,
                  wait_minutes: int | None = None, tell_family: bool | None = None,
                  consent: bool = False, now: datetime | None = None) -> dict[str, Any]:
    if checkin_time is not None:
        try:
            datetime.strptime(checkin_time, "%H:%M")
        except ValueError as exc:
            raise ValueError("Check-in time must look like 09:00") from exc
    if wait_minutes is not None and not WAIT_RANGE[0] <= wait_minutes <= WAIT_RANGE[1]:
        raise ValueError(f"Wait time must be between {WAIT_RANGE[0]} and {WAIT_RANGE[1]} minutes")
    if tell_family and not consent:
        raise PermissionError("Please tick the box to agree before AION may message your family.")
    if medicine is not None:
        set_preference("care_medicine", "1" if medicine else "0")
    if checkin is not None:
        set_preference("care_checkin", "1" if checkin else "0")
    if checkin_time is not None:
        set_preference("care_checkin_time", checkin_time)
    if wait_minutes is not None:
        set_preference("care_wait_minutes", str(wait_minutes))
    if tell_family is not None:
        set_preference("care_tell_family", "1" if tell_family else "0")
        set_preference("care_consent_at", (now or datetime.now()).isoformat(timespec="seconds") if tell_family else "")
    return settings()


def _row(c: CareCheckRecord) -> dict[str, Any]:
    iso = lambda d: d.isoformat(timespec="seconds") if d else None  # noqa: E731
    return {"id": c.id, "kind": c.kind, "label": c.label, "asked_at": iso(c.asked_at), "deadline_at": iso(c.deadline_at),
            "status": c.status, "answer": c.answer or "", "answered_at": iso(c.answered_at),
            "snoozes": c.snoozes, "can_snooze": c.kind == "medicine" and c.snoozes < MAX_SNOOZES,
            "alert_result": c.alert_result or ""}


class CareService:
    def __init__(self, events, gate=None, agents=None, notifier=None, poll_seconds: float = 20.0,
                 clock: Callable[[], datetime] | None = None) -> None:
        self.events = events
        self.gate = gate
        self.agents = agents
        self.notifier = notifier
        self.poll_seconds = poll_seconds
        self._now = clock or datetime.now
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------ questions
    def _ask(self, kind: str, label: str, reminder_id: int | None = None) -> dict[str, Any]:
        now = self._now()
        with SessionLocal() as db:
            c = CareCheckRecord(kind=kind, label=label, reminder_id=reminder_id, asked_at=now,
                                deadline_at=now + timedelta(minutes=settings()["wait_minutes"]))
            db.add(c)
            db.commit()
            return _row(c)

    def reminder_fired(self, item: dict[str, Any]) -> dict[str, Any] | None:
        """Called for every fired reminder; only on-time daily ones become a medicine check."""
        if item.get("repeat") != "daily" or item.get("missed") or not settings()["medicine"]:
            return None
        with SessionLocal() as db:  # one open question per reminder is enough
            open_ = db.scalars(select(CareCheckRecord).where(CareCheckRecord.reminder_id == item.get("id"),
                                                             CareCheckRecord.status == "WAITING")).first()
            if open_:
                return None
        return self._ask("medicine", item.get("message", "your reminder"), item.get("id"))

    def checkin_due(self) -> dict[str, Any] | None:
        s = settings()
        if not s["checkin"]:
            return None
        now = self._now()
        hh, mm = (int(x) for x in s["checkin_time"].split(":"))
        today_at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if not today_at <= now < today_at + CHECKIN_WINDOW:
            return None
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        with SessionLocal() as db:
            done = db.scalars(select(CareCheckRecord).where(CareCheckRecord.kind == "checkin",
                                                            CareCheckRecord.asked_at >= start)).first()
            if done:
                return None
        return self._ask("checkin", "Are you okay?")

    def pending(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(select(CareCheckRecord).where(CareCheckRecord.status == "WAITING")
                              .order_by(CareCheckRecord.asked_at)).all()
            now = self._now()
            return [_row(c) for c in rows if c.reask_at is None or c.reask_at <= now]

    def history(self, limit: int = 20) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(select(CareCheckRecord).order_by(CareCheckRecord.asked_at.desc()).limit(limit)).all()
            return [_row(c) for c in rows]

    def answer(self, check_id: int, answer: str) -> dict[str, Any]:
        """answer: done (took it / I'm okay) | later (medicine only) | help (needs help)."""
        if answer not in ("done", "later", "help"):
            raise ValueError("Answer must be done, later or help")
        now = self._now()
        with SessionLocal() as db:
            c = db.get(CareCheckRecord, check_id)
            if c is None:
                raise LookupError("That check-in was not found")
            if c.status != "WAITING":
                return _row(c)
            if answer == "later":
                if c.kind != "medicine" or c.snoozes >= MAX_SNOOZES:
                    raise ValueError("This question cannot be put off again")
                c.snoozes += 1
                c.reask_at = now + timedelta(minutes=REASK_MINUTES)
                c.deadline_at = max(c.deadline_at, now + timedelta(minutes=settings()["wait_minutes"]))
            else:
                c.status = "CONFIRMED" if answer == "done" else "HELP"
                c.answered_at = now
            c.answer = answer
            db.commit()
            return _row(c)

    # --------------------------------------------------------------- alerts
    def _alert(self, c: CareCheckRecord) -> tuple[str, str]:
        """Returns (status, what happened). Never raises."""
        s = settings()
        if not (s["tell_family"] and s["consent_at"]):
            return "MISSED", "Not answered. Family alerts are off."
        if self.gate is None or self.agents is None:
            return "MISSED", "Not answered. Messaging is not available."
        params = {"kind": c.kind, "label": c.label,
                  "asked_at": c.asked_at.strftime("%I:%M %p").lstrip("0"), "send": True}
        decision = self.gate.evaluate("care_alert", params, confirmed=True, source="care")
        if decision.blocked or decision.missing:
            return "MISSED", f"Not answered. AION could not message family: {decision.reason or 'permission needed'}."
        try:
            agent = self.agents.get(self.gate.registry.get_rule("care_alert").agent)
            result = agent.execute("care_alert", decision.resolved_parameters)
        except Exception as exc:  # noqa: BLE001 - record why, keep the service alive
            log.warning("Care alert failed: %s", type(exc).__name__)
            return "MISSED", f"Not answered. Could not message family: {exc}"
        if result.get("status") != "COMPLETED":
            return "MISSED", f"Not answered. {result.get('message', 'Could not message family.')}"
        return "ALERTED", result.get("message", "Family told.")

    def overdue(self) -> list[dict[str, Any]]:
        now = self._now()
        out = []
        with SessionLocal() as db:
            rows = db.scalars(select(CareCheckRecord).where(CareCheckRecord.status == "WAITING",
                                                            CareCheckRecord.deadline_at <= now)).all()
            for c in rows:
                c.status, c.alert_result = self._alert(c)
                c.answered_at = now
                out.append(_row(c))
            db.commit()
        return out

    # ----------------------------------------------------------------- loop
    def _questions_due_again(self) -> list[dict[str, Any]]:
        """Snoozed medicine questions whose 15 minutes are up (clears reask_at so they are sent once)."""
        now = self._now()
        out = []
        with SessionLocal() as db:
            rows = db.scalars(select(CareCheckRecord).where(CareCheckRecord.status == "WAITING",
                                                            CareCheckRecord.reask_at.is_not(None),
                                                            CareCheckRecord.reask_at <= now)).all()
            for c in rows:
                c.reask_at = None
                out.append(_row(c))
            db.commit()
        return out

    async def publish_question(self, q: dict[str, Any]) -> None:
        if self.notifier is not None:
            try:
                text = "Are you okay?" if q["kind"] == "checkin" else f"Did you do it? {q['label']}"
                self.notifier.notify("AION - Check-in", text)
            except Exception:  # noqa: BLE001
                log.exception("Windows notification failed")
        await self.events.publish("care", {"type": "care_question", **q})

    async def tick(self) -> dict[str, list[dict[str, Any]]]:
        asked = [q for q in [await asyncio.to_thread(self.checkin_due)] if q]
        asked += await asyncio.to_thread(self._questions_due_again)
        for q in asked:
            await self.publish_question(q)
        closed = await asyncio.to_thread(self.overdue)
        for c in closed:
            await self.events.publish("care", {"type": "care_closed", **c})
        return {"asked": asked, "closed": closed}

    async def on_reminders(self, fired: list[dict[str, Any]]) -> None:
        for item in fired:
            q = await asyncio.to_thread(self.reminder_fired, item)
            if q:
                await self.publish_question(q)

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("Care check failed")
            await asyncio.sleep(self.poll_seconds)

    def start(self) -> None:
        if os.getenv("AION_DISABLE_SCHEDULER") == "1" or self._task is not None:
            return
        self._task = asyncio.get_event_loop().create_task(self._loop())

    def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
