"""Undo journal: records every reversible change a workflow makes, and reverses it.

After each successful task the executor calls :meth:`UndoJournal.record`. The
journal derives the inverse steps from the *verified* agent output (not from
what was planned): a created item is discarded to the Recycle Bin, a moved
item is moved back, a renamed item gets its old name back, and a recycled item
is restored from the Recycle Bin.

Undo is conservative. Every inverse step passes through the SecurityGate (so
undo never reaches anything the user has not authorised), steps run newest
first, and a step is skipped rather than forced when the world changed since:
a created file that was edited afterwards, a created folder that is no longer
empty, or a destination that is now occupied.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.memory.database import SessionLocal
from backend.models.database_models import UndoJournalRecord

_CREATES = {"create_folder", "create_file", "save_pdf", "save_document", "combine_files",
            "copy_item", "copy_file"}
_MOVES = {"move_item", "move_file"}
_RENAMES = {"rename_item", "rename_file"}
_DELETES = {"delete_item", "delete_file"}


def _mtime(path: str) -> float | None:
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def _step(action: str, parameters: dict[str, Any], description: str) -> dict[str, Any]:
    return {"action": action, "parameters": parameters, "description": description}


def _discard(path: str) -> dict[str, Any]:
    params: dict[str, Any] = {"path": path}
    if Path(path).is_file():
        params["expected_mtime"] = _mtime(path)
    return _step("discard_created", params, f"Remove created item {Path(path).name}")


def inverse_steps(action: str, parameters: dict[str, Any], output: dict[str, Any]) -> list[dict[str, Any]]:
    """Inverse steps (in the order they must run) for one verified task result."""
    output = output or {}
    details = output.get("details") or {}
    path = output.get("path")

    if action in _CREATES and path:
        return [_discard(path)]
    if action in _MOVES and path and details.get("source"):
        return [_step("move_item", {"source": path, "destination": details["source"]},
                      f"Move {Path(path).name} back to {Path(details['source']).parent}")]
    if action == "move_files":
        steps = []
        for item in output.get("results") or []:
            src = (item.get("details") or {}).get("source")
            if item.get("status") == "COMPLETED" and item.get("path") and src:
                steps.append(_step("move_item", {"source": item["path"], "destination": src},
                                   f"Move {Path(item['path']).name} back"))
        return list(reversed(steps))
    if action in _RENAMES and path and details.get("old_name"):
        return [_step("rename_item", {"source": path, "new_name": details["old_name"]},
                      f"Rename {Path(path).name} back to {details['old_name']}")]
    if action in _DELETES and path and details.get("recycled"):
        return [_step("restore_item", {"path": path}, f"Restore {Path(path).name} from the Recycle Bin")]
    if action == "organize_directory":
        steps = [
            _step("move_item", {"source": m["destination"], "destination": m["source"]},
                  f"Move {Path(m['destination']).name} back")
            for m in reversed(output.get("moves") or [])
        ]
        steps += [_step("discard_created", {"path": f}, f"Remove empty folder {Path(f).name}")
                  for f in reversed(output.get("created_folders") or [])]
        return steps
    if action == "remove_duplicates":
        return [_step("restore_item", {"path": p}, f"Restore {Path(p).name} from the Recycle Bin")
                for p in reversed(output.get("removed") or [])]
    # Everyday agents: put the previous setting back / take back what was added.
    previous = output.get("previous") or {}
    if action == "take_screenshot" and path:
        return [_discard(path)]
    if action == "set_dark_mode" and "dark_mode" in previous and previous["dark_mode"] != output.get("dark_mode"):
        mode = "dark" if previous["dark_mode"] else "light"
        return [_step("set_dark_mode", {"enabled": previous["dark_mode"]}, f"Switch back to {mode} mode")]
    if action == "set_volume" and "volume" in previous:
        return [_step("set_volume", {"level": previous["volume"], "mute": bool(previous.get("muted"))},
                      f"Set the volume back to {previous['volume']}%")]
    if action == "set_brightness" and previous.get("brightness") is not None:
        return [_step("set_brightness", {"level": previous["brightness"]},
                      f"Set brightness back to {previous['brightness']}%")]
    if action == "add_note":
        return [_step("remove_note", {"note_id": i}, "Remove the added note") for i in output.get("note_ids") or []]
    if action == "remove_note" and output.get("note_ids"):
        return [_step("restore_notes", {"note_ids": output["note_ids"]}, "Bring the removed note(s) back")]
    if action in {"set_reminder", "set_timer"} and output.get("reminder_id"):
        return [_step("cancel_reminder", {"reminder_id": output["reminder_id"]}, "Cancel the reminder")]
    if action == "cancel_reminder" and output.get("cancelled"):
        return [_step("restore_reminder", {"reminder_ids": output["cancelled"]}, "Restore the cancelled reminder(s)")]
    return []


class UndoJournal:
    def record(
        self,
        workflow_id: str,
        task_id: str,
        action: str,
        parameters: dict[str, Any],
        output: dict[str, Any],
        workflow_name: str = "",
    ) -> int | None:
        steps = inverse_steps(action, parameters, output)
        if not steps:
            return None
        description = output.get("message") or f"{action} completed"
        with SessionLocal() as db:
            entry = UndoJournalRecord(
                workflow_id=workflow_id,
                workflow_name=workflow_name[:255],
                task_id=task_id,
                action=action,
                description=str(description)[:2000],
                inverse=json.dumps(steps),
                reversible=True,
            )
            db.add(entry)
            db.commit()
            return entry.id

    @staticmethod
    def _to_dict(row: UndoJournalRecord) -> dict[str, Any]:
        return {
            "id": row.id,
            "created_at": row.created_at.isoformat(),
            "workflow_id": row.workflow_id,
            "workflow_name": row.workflow_name,
            "task_id": row.task_id,
            "action": row.action,
            "description": row.description,
            "inverse": json.loads(row.inverse or "[]"),
            "status": row.status,
            "undone_at": row.undone_at.isoformat() if row.undone_at else None,
            "undo_result": _loads_or_none(row.undo_result),
        }

    def entries(self, workflow_id: str) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.execute(
                select(UndoJournalRecord).where(UndoJournalRecord.workflow_id == workflow_id)
                .order_by(UndoJournalRecord.id.desc())
            ).scalars().all()
            return [self._to_dict(r) for r in rows]

    def history(self, limit: int = 50) -> list[dict[str, Any]]:
        """Workflows that made reversible changes, newest first."""
        with SessionLocal() as db:
            rows = db.execute(
                select(UndoJournalRecord).order_by(UndoJournalRecord.id.desc()).limit(2000)
            ).scalars().all()
        grouped: dict[str, dict[str, Any]] = {}
        for row in rows:
            group = grouped.setdefault(row.workflow_id, {
                "workflow_id": row.workflow_id,
                "workflow_name": row.workflow_name,
                "created_at": row.created_at.isoformat(),
                "changes": 0,
                "undoable": 0,
                "statuses": set(),
                "descriptions": [],
            })
            group["changes"] += 1
            group["statuses"].add(row.status)
            if row.status == "APPLIED":
                group["undoable"] += 1
            if len(group["descriptions"]) < 5:
                group["descriptions"].append(row.description)
        out = []
        for group in list(grouped.values())[:limit]:
            statuses = group.pop("statuses")
            group["status"] = "UNDONE" if statuses == {"UNDONE"} else (
                "UNDOABLE" if group["undoable"] else "PARTIAL")
            out.append(group)
        return out

    def last_undoable_workflow(self) -> str | None:
        with SessionLocal() as db:
            row = db.execute(
                select(UndoJournalRecord).where(UndoJournalRecord.status == "APPLIED")
                .order_by(UndoJournalRecord.id.desc()).limit(1)
            ).scalar_one_or_none()
            return row.workflow_id if row else None

    def preview(self, workflow_id: str) -> list[dict[str, Any]]:
        steps = []
        for entry in self.entries(workflow_id):
            if entry["status"] != "APPLIED":
                continue
            for step in entry["inverse"]:
                steps.append({**step, "entry_id": entry["id"]})
        return steps

    def mark(self, entry_id: int, status: str, result: list[dict[str, Any]]) -> None:
        with SessionLocal() as db:
            row = db.get(UndoJournalRecord, entry_id)
            if row:
                row.status = status
                row.undone_at = datetime.utcnow()
                # A short summary per step: full outputs (e.g. hundreds of moved files)
                # are already in the task history, and cutting JSON makes it unreadable.
                summary = [{key: (str(r.get(key))[:500] if r.get(key) is not None else None)
                            for key in ("task_id", "action", "status", "message", "error")}
                           for r in result[:200]]
                row.undo_result = json.dumps(summary)
                db.commit()


def _loads_or_none(text: str | None) -> Any:
    """Parse a stored undo result; rows written by older versions may be cut off."""
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


class UndoService:
    """Runs the inverse steps of a workflow through the SecurityGate."""

    def __init__(self, journal: UndoJournal, gate, agent_manager) -> None:
        self.journal = journal
        self.gate = gate
        self.agent_manager = agent_manager

    def check(self, workflow_id: str) -> dict[str, Any]:
        steps = self.journal.preview(workflow_id)
        missing: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        blocked = []
        for step in steps:
            decision = self.gate.evaluate(step["action"], step["parameters"], confirmed=True,
                                          source="undo", workflow_id=workflow_id, audit=False)
            step["security_status"] = decision.status
            if decision.blocked:
                blocked.append({"step": step["description"], "reason": decision.reason})
            for req in decision.missing:
                if (req.capability, req.scope) not in seen:
                    seen.add((req.capability, req.scope))
                    missing.append(req.to_dict())
        return {"workflow_id": workflow_id, "steps": steps, "missing_permissions": missing,
                "blocked": blocked, "undoable": bool(steps)}

    def _agent_for(self, action: str):
        """The agent that owns an action (file steps, settings, notes, reminders...)."""
        try:
            return self.agent_manager.get(self.gate.registry.get_rule(action).agent)
        except (AttributeError, ValueError):
            return self.agent_manager.get("FileAgent")

    def undo(self, workflow_id: str) -> dict[str, Any]:
        entries = [e for e in self.journal.entries(workflow_id) if e["status"] == "APPLIED"]
        if not entries:
            return {"workflow_id": workflow_id, "status": "NOTHING_TO_UNDO", "results": []}

        all_results: list[dict[str, Any]] = []
        any_failed = False
        for entry in entries:  # newest first
            results = []
            for step in entry["inverse"]:
                decision = self.gate.evaluate(step["action"], step["parameters"], confirmed=True,
                                              source="undo", workflow_id=workflow_id)
                if not decision.allowed:
                    results.append({"step": step["description"], "status": "FAILED",
                                    "error": decision.reason, "security": decision.to_dict()})
                    continue
                try:
                    payload = self._agent_for(step["action"]).execute(step["action"], decision.resolved_parameters)
                except Exception as exc:  # noqa: BLE001
                    payload = {"status": "FAILED", "error": str(exc)}
                results.append({"step": step["description"], "status": payload.get("status"),
                                "message": payload.get("message"), "error": payload.get("error")})
            ok = all(r["status"] in ("COMPLETED", "SKIPPED") for r in results)
            done = any(r["status"] == "COMPLETED" for r in results)
            status = "UNDONE" if ok else ("PARTIAL" if done else "FAILED")
            any_failed = any_failed or not ok
            # FAILED entries stay APPLIED so the user can retry after fixing the cause.
            if status != "FAILED":
                self.journal.mark(entry["id"], status, results)
            all_results.extend(results)

        completed = sum(r["status"] == "COMPLETED" for r in all_results)
        skipped = sum(r["status"] == "SKIPPED" for r in all_results)
        return {
            "workflow_id": workflow_id,
            "status": "PARTIAL" if any_failed else "UNDONE",
            "completed": completed,
            "skipped": skipped,
            "failed": len(all_results) - completed - skipped,
            "results": all_results,
            "message": f"Reversed {completed} change(s)" + (f", left {skipped} unchanged" if skipped else "")
                       + (", some steps failed" if any_failed else ""),
        }
