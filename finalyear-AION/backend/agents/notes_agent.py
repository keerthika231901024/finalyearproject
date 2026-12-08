"""NotesAgent: quick notes and simple lists ("note: buy milk", "add eggs to my
shopping list", "show my shopping list"). Stored in AION's database on this PC.
Removing a note hides it (it can be brought back with undo).
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from backend.agents.base_agent import BaseAgent
from backend.memory.database import SessionLocal
from backend.models.database_models import NoteRecord


def clean_list_name(name: str | None) -> str:
    name = re.sub(r"[^\w\- ]", "", (name or "notes").lower()).strip()
    name = re.sub(r"\s+list$", "", name) or "notes"
    return {"note": "notes", "my notes": "notes", "todo": "to-do", "to do": "to-do", "todos": "to-do",
            "grocery": "shopping", "groceries": "shopping"}.get(name, name)[:64]


def _row(n: NoteRecord) -> dict[str, Any]:
    return {"id": n.id, "list": n.list_name, "text": n.text, "created_at": n.created_at.isoformat(timespec="seconds")}


class NotesAgent(BaseAgent):
    """Quick notes and lists (shopping, to-do...) kept on this PC."""

    name = "NotesAgent"
    EXECUTABLE_ACTIONS = frozenset({"add_note", "show_notes", "remove_note", "restore_notes"})

    def add_note(self, text: str, list_name: str = "notes") -> dict[str, Any]:
        items = [t.strip(" .") for t in re.split(r",|\band\b", text) if t.strip(" .")] \
            if clean_list_name(list_name) != "notes" else [text.strip()]
        items = [i[:2000] for i in items if i] or []
        if not items:
            raise ValueError("Say what to write down.")
        lst = clean_list_name(list_name)
        with SessionLocal() as db:
            rows = [NoteRecord(list_name=lst, text=i) for i in items]
            db.add_all(rows)
            db.commit()
            ids = [r.id for r in rows]
        what = items[0] if len(items) == 1 else f"{len(items)} items"
        return {"action": "add_note", "status": "COMPLETED", "list": lst, "note_ids": ids, "items": items,
                "message": f"Added {what} to your {lst} list." if lst != "notes" else f"Noted: {items[0]}"}

    def show_notes(self, list_name: str | None = None) -> dict[str, Any]:
        with SessionLocal() as db:
            q = select(NoteRecord).where(NoteRecord.deleted.is_(False)).order_by(NoteRecord.created_at)
            if list_name:
                q = q.where(NoteRecord.list_name == clean_list_name(list_name))
            notes = [_row(n) for n in db.scalars(q).all()][:500]
        lists = sorted({n["list"] for n in notes})
        label = f"your {clean_list_name(list_name)} list" if list_name else "your notes"
        return {"action": "show_notes", "status": "COMPLETED", "notes": notes, "lists": lists,
                "message": f"{len(notes)} item(s) in {label}." if notes else f"Nothing in {label} yet."}

    def remove_note(self, note_id: int | None = None, text: str | None = None, list_name: str | None = None,
                    clear: bool = False) -> dict[str, Any]:
        with SessionLocal() as db:
            q = select(NoteRecord).where(NoteRecord.deleted.is_(False))
            if list_name:
                q = q.where(NoteRecord.list_name == clean_list_name(list_name))
            if note_id is not None:
                q = q.where(NoteRecord.id == int(note_id))
            elif not text and not (clear and list_name):
                raise ValueError("Say which note to remove, or which list to clear.")
            rows = db.scalars(q).all()
            if note_id is None and text:  # note text is encrypted at rest, so match after decrypting
                needle = text.strip().lower()
                rows = [r for r in rows if needle in (r.text or "").lower()]
            if text and not clear:
                rows = rows[:1]
            for r in rows:
                r.deleted = True
            db.commit()
            removed = [_row(r) for r in rows]
        if not removed:
            return {"action": "remove_note", "status": "FAILED", "error": "Not found", "removed": [],
                    "message": "I couldn't find that note."}
        return {"action": "remove_note", "status": "COMPLETED", "removed": removed,
                "note_ids": [r["id"] for r in removed],
                "message": f"Removed {len(removed)} item(s)." if len(removed) > 1 else f"Removed: {removed[0]['text']}"}

    def restore_notes(self, note_ids: list[int]) -> dict[str, Any]:
        with SessionLocal() as db:
            rows = [db.get(NoteRecord, int(i)) for i in note_ids or []]
            rows = [r for r in rows if r is not None and r.deleted]
            for r in rows:
                r.deleted = False
            db.commit()
            n = len(rows)
        return {"action": "restore_notes", "status": "COMPLETED" if n else "SKIPPED",
                "message": f"Brought back {n} note(s)."}

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
