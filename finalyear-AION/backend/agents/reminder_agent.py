"""ReminderAgent: "remind me at 5 pm to call mom", "set a 10 minute timer".

Reminders are stored in AION's database, so they survive a restart. The
ReminderService checks every few seconds and, when one is due, shows a Windows
notification, plays the notification sound and tells the open AION window
(which can read it aloud). A reminder that came due while AION was closed is
shown once when AION starts again, marked as missed.

Daily reminders ("every day at 8 am take my tablets") stay PENDING: each time
one fires its due time moves to the next day.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy import select

from backend.agents.base_agent import BaseAgent
from backend.memory.database import SessionLocal
from backend.models.database_models import ReminderRecord

log = logging.getLogger("aion.reminders")

_MAX_AHEAD = timedelta(days=366)
REPEATS = ("", "daily")


def _row(r: ReminderRecord) -> dict[str, Any]:
    return {"id": r.id, "message": r.message, "kind": r.kind, "due_at": r.due_at.isoformat(timespec="seconds"),
            "status": r.status, "created_at": r.created_at.isoformat(timespec="seconds"), "repeat": r.repeat or ""}


def describe_due(due: datetime, now: datetime | None = None) -> str:
    now = now or datetime.now()
    clock = due.strftime("%I:%M %p").lstrip("0")
    if due.date() == now.date():
        return f"today at {clock}"
    if due.date() == (now + timedelta(days=1)).date():
        return f"tomorrow at {clock}"
    return f"{due:%a %d %b} at {clock}"


class ReminderAgent(BaseAgent):
    """Reminders and timers with Windows notifications."""

    name = "ReminderAgent"
    EXECUTABLE_ACTIONS = frozenset({"set_reminder", "set_timer", "list_reminders", "cancel_reminder",
                                    "restore_reminder"})

    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        self._now = clock or datetime.now

    def set_reminder(self, message: str, due_at: str, repeat: str = "") -> dict[str, Any]:
        message = " ".join(str(message).split())[:500] or "Reminder"
        repeat = (repeat or "").strip().lower()
        if repeat not in REPEATS:
            raise ValueError("Reminders can repeat every day, or happen once.")
        try:
            due = datetime.fromisoformat(str(due_at))
        except ValueError as exc:
            raise ValueError("I couldn't understand the time for the reminder.") from exc
        now = self._now()
        if due.tzinfo is not None:
            due = due.astimezone().replace(tzinfo=None)
        if repeat == "daily":
            while due <= now:
                due += timedelta(days=1)
        if due <= now - timedelta(seconds=5):
            raise ValueError("That time has already passed. Say a time in the future.")
        if due - now > _MAX_AHEAD:
            raise ValueError("Reminders can be set up to one year ahead.")
        with SessionLocal() as db:
            row = ReminderRecord(message=message, kind="reminder", due_at=due.replace(microsecond=0), repeat=repeat)
            db.add(row)
            db.commit()
            db.refresh(row)
            out = _row(row)
        when = (f"every day at {due.strftime('%I:%M %p').lstrip('0')}" if repeat == "daily"
                else describe_due(due, now))
        return {"action": "set_reminder", "status": "COMPLETED", "reminder": out, "reminder_id": out["id"],
                "message": f"OK, I'll remind you {when}: {message}."}

    def set_timer(self, minutes: float, label: str = "") -> dict[str, Any]:
        try:
            minutes = float(minutes)
        except (TypeError, ValueError) as exc:
            raise ValueError("Say how long the timer should be.") from exc
        if not 0 < minutes <= 24 * 60:
            raise ValueError("A timer can be between a few seconds and 24 hours.")
        due = self._now() + timedelta(minutes=minutes)
        nice = (f"{int(minutes)} minute(s)" if minutes == int(minutes) and minutes >= 1
                else f"{round(minutes * 60)} second(s)")
        text = label.strip() or f"{nice} timer"
        with SessionLocal() as db:
            row = ReminderRecord(message=text[:500], kind="timer", due_at=due.replace(microsecond=0))
            db.add(row)
            db.commit()
            db.refresh(row)
            out = _row(row)
        return {"action": "set_timer", "status": "COMPLETED", "reminder": out, "reminder_id": out["id"],
                "message": f"Timer set for {nice} (ends at {due:%I:%M %p})."}

    def list_reminders(self, include_done: bool = False) -> dict[str, Any]:
        with SessionLocal() as db:
            q = select(ReminderRecord).order_by(ReminderRecord.due_at)
            if not include_done:
                q = q.where(ReminderRecord.status == "PENDING")
            rows = [_row(r) for r in db.scalars(q).all()][:200]
        pending = [r for r in rows if r["status"] == "PENDING"]
        return {"action": "list_reminders", "status": "COMPLETED", "reminders": rows,
                "message": (f"You have {len(pending)} upcoming reminder(s)/timer(s)." if pending
                            else "You have no upcoming reminders.")}

    def cancel_reminder(self, reminder_id: int | None = None, all_pending: bool = False) -> dict[str, Any]:
        with SessionLocal() as db:
            q = select(ReminderRecord).where(ReminderRecord.status == "PENDING")
            if not all_pending:
                if reminder_id is None:
                    raise ValueError("Say which reminder to cancel.")
                q = q.where(ReminderRecord.id == int(reminder_id))
            rows = db.scalars(q).all()
            for r in rows:
                r.status = "CANCELLED"
            db.commit()
            ids = [r.id for r in rows]
        if not ids:
            return {"action": "cancel_reminder", "status": "FAILED", "error": "Nothing to cancel",
                    "message": "There was no upcoming reminder to cancel.", "cancelled": []}
        return {"action": "cancel_reminder", "status": "COMPLETED", "cancelled": ids,
                "message": f"Cancelled {len(ids)} reminder(s)."}

    def restore_reminder(self, reminder_ids: list[int]) -> dict[str, Any]:
        """Undo of cancel: makes cancelled reminders pending again (if still in the future)."""
        now = self._now()
        restored = []
        with SessionLocal() as db:
            for rid in reminder_ids or []:
                row = db.get(ReminderRecord, int(rid))
                if row and row.status == "CANCELLED" and row.due_at > now:
                    row.status = "PENDING"
                    restored.append(row.id)
            db.commit()
        return {"action": "restore_reminder", "status": "COMPLETED" if restored else "SKIPPED",
                "restored": restored, "message": f"Restored {len(restored)} reminder(s)."}

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)


class ReminderService:
    """Fires due reminders: Windows notification + an event for the open AION window."""

    def __init__(self, events, notifier=None, poll_seconds: float = 5.0,
                 clock: Callable[[], datetime] | None = None) -> None:
        self.events = events
        self.notifier = notifier
        self.poll_seconds = poll_seconds
        self._now = clock or datetime.now
        self._task: asyncio.Task | None = None
        self.listeners: list[Callable[[list[dict[str, Any]]], Any]] = []  # async, e.g. the caregiver check-in

    def due(self) -> list[dict[str, Any]]:
        """Returns every due reminder. One-off reminders become DONE (they fire exactly once);
        daily ones move on to their next time, so a missed day fires once, not repeatedly."""
        now = self._now()
        fired = []
        with SessionLocal() as db:
            rows = db.scalars(select(ReminderRecord).where(ReminderRecord.status == "PENDING",
                                                           ReminderRecord.due_at <= now)).all()
            for r in rows:
                item = _row(r)
                item["missed"] = (now - r.due_at) > timedelta(minutes=2)
                r.fired_at = now
                if r.repeat == "daily":
                    nxt = r.due_at
                    while nxt <= now:
                        nxt += timedelta(days=1)
                    r.due_at = nxt
                else:
                    r.status = "DONE"
                    item["status"] = "DONE"
                fired.append(item)
            db.commit()
        return fired

    async def tick(self) -> list[dict[str, Any]]:
        fired = await asyncio.to_thread(self.due)
        for item in fired:
            title = "Timer finished" if item["kind"] == "timer" else "Reminder"
            if item["missed"]:
                title += f" (missed, was due {item['due_at'][11:16]})"
            if self.notifier is not None:
                try:
                    self.notifier.notify(f"AION - {title}", item["message"])
                except Exception:  # noqa: BLE001 - the in-app alert still works
                    log.exception("Windows notification failed")
            await self.events.publish("reminders", {"type": "reminder", "title": title, **item})
        for listener in self.listeners:
            try:
                await listener(fired)
            except Exception:  # noqa: BLE001 - a listener must not stop reminders
                log.exception("Reminder listener failed")
        return fired

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("Reminder check failed")
            await asyncio.sleep(self.poll_seconds)

    def start(self) -> None:
        if os.getenv("AION_DISABLE_SCHEDULER") == "1" or self._task is not None:
            return
        self._task = asyncio.get_event_loop().create_task(self._loop())

    def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
