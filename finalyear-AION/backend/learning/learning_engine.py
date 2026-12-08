"""Workflow learning by pattern detection (no model is trained or retrained).

The unit of learning is a *workflow run*: one execution of a whole plan.
Every run is stored with a signature - a hash of its normalised task list
(actions and parameters, with the home folder written as ``~``) - so the same
job typed again, or run from a shortcut, is recognised as the same pattern.

* A pattern becomes a **candidate** after ``learn_threshold`` runs (default 3)
  with a success rate of at least 80 % and a successful latest run.
* The user decides: **save** it as a learned workflow (a one-click shortcut),
  or **dismiss** the suggestion.
* **Proactive suggestions**: when a pattern is usually run on this weekday or
  at this hour and has not run today, AION suggests it.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.memory.database import SessionLocal
from backend.memory.memory_manager import MemoryManager
from backend.models.database_models import LearnedWorkflowRecord, WorkflowRunRecord

_DISMISSED_KEY = "learning_dismissed_signatures"
_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _normalise(value: Any) -> Any:
    if isinstance(value, str):
        home = str(Path.home())
        if value.lower().startswith(home.lower()):
            return "~" + value[len(home):].replace("\\", "/")
        return value
    if isinstance(value, list):
        return [_normalise(v) for v in value]
    if isinstance(value, dict):
        return {k: _normalise(v) for k, v in sorted(value.items())}
    return value


def template_of(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for task in tasks:
        out.append({
            "id": task.get("id"),
            "action": task.get("action"),
            "agent": task.get("agent"),
            "parameters": task.get("parameters") or {},
            "depends_on": task.get("depends_on") or [],
        })
    return out


def signature_of(tasks: list[dict[str, Any]]) -> str:
    canonical = [(t.get("action"), _normalise(t.get("parameters") or {})) for t in tasks]
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, default=str).encode()).hexdigest()[:32]


class LearningEngine:
    def __init__(self, memory: MemoryManager, learn_threshold: int = 3, min_success_rate: float = 0.8) -> None:
        self.memory = memory
        self.learn_threshold = learn_threshold
        self.min_success_rate = min_success_rate

    # ----------------------------------------------------------- recording

    def record_run(self, workflow_db_id: int | None, plan: Any, results: list[Any], duration: float,
                   source: str = "assistant") -> int:
        tasks = [t.model_dump() if hasattr(t, "model_dump") else dict(t) for t in plan.tasks]
        statuses = [getattr(r, "status", None) for r in results]
        succeeded = sum(getattr(s, "value", s) in ("COMPLETED", "RECOVERED") for s in statuses)
        status = "COMPLETED" if succeeded == len(tasks) and tasks else (
            "CANCELLED" if any(getattr(s, "value", s) == "CANCELLED" for s in statuses) and succeeded == 0
            else "FAILED")
        with SessionLocal() as db:
            row = WorkflowRunRecord(
                workflow_db_id=workflow_db_id,
                workflow_id=plan.workflow_id,
                goal=plan.goal,
                signature=signature_of(tasks),
                template=json.dumps(template_of(tasks), default=str),
                source=source,
                status=status,
                task_count=len(tasks),
                succeeded=succeeded,
                duration=round(duration, 3),
            )
            db.add(row)
            db.commit()
            return row.id

    # ---------------------------------------------------------- candidates

    def _dismissed(self) -> set[str]:
        try:
            return set(json.loads(self.memory.get_preferences().get(_DISMISSED_KEY, "[]")))
        except (ValueError, TypeError):
            return set()

    def _learned_signatures(self) -> set[str]:
        with SessionLocal() as db:
            return set(db.execute(select(LearnedWorkflowRecord.signature)
                                  .where(LearnedWorkflowRecord.active.is_(True))).scalars())

    def _runs_by_signature(self, days: int | None = None) -> dict[str, list[WorkflowRunRecord]]:
        with SessionLocal() as db:
            query = select(WorkflowRunRecord).order_by(WorkflowRunRecord.id.asc())
            if days:
                query = query.where(WorkflowRunRecord.created_at >= datetime.utcnow() - timedelta(days=days))
            rows = db.execute(query).scalars().all()
            db.expunge_all()
        grouped: dict[str, list[WorkflowRunRecord]] = {}
        for row in rows:
            grouped.setdefault(row.signature, []).append(row)
        return grouped

    def evaluate_learning_candidates(self) -> list[dict[str, Any]]:
        skip = self._dismissed() | self._learned_signatures()
        candidates = []
        for signature, runs in self._runs_by_signature().items():
            if signature in skip:
                continue
            finished = [r for r in runs if r.status in ("COMPLETED", "FAILED")]
            if len(finished) < self.learn_threshold:
                continue
            recent = finished[-10:]
            rate = sum(r.status == "COMPLETED" for r in recent) / len(recent)
            if rate < self.min_success_rate or finished[-1].status != "COMPLETED":
                continue
            latest = finished[-1]
            avg = sum(r.duration for r in recent) / len(recent)
            candidates.append({
                "signature": signature,
                "id": latest.workflow_db_id,
                "name": latest.goal,
                "execution_count": len(finished),
                "success_rate": round(rate, 2),
                "avg_duration": round(avg, 2),
                "task_count": latest.task_count,
                "message": (f"You have run \"{latest.goal}\" {len(finished)} times "
                            f"({rate:.0%} successful). Save it as a one-click workflow?"),
            })
        candidates.sort(key=lambda c: -c["execution_count"])
        return candidates

    def dismiss(self, signature: str) -> None:
        dismissed = self._dismissed()
        dismissed.add(signature)
        self.memory.set_preference(_DISMISSED_KEY, json.dumps(sorted(dismissed)))

    # ------------------------------------------------------- learned items

    def save_signature(self, signature: str, name: str | None = None) -> dict[str, Any]:
        runs = self._runs_by_signature().get(signature)
        if not runs:
            raise ValueError("No workflow runs with this pattern")
        latest = [r for r in runs if r.status == "COMPLETED"] or runs
        latest_run = latest[-1]
        with SessionLocal() as db:
            existing = db.execute(select(LearnedWorkflowRecord).where(
                LearnedWorkflowRecord.signature == signature)).scalar_one_or_none()
            if existing:
                existing.active = True
                if name:
                    existing.name = name[:255]
                db.commit()
                return self._learned_dict(existing, len(runs))
            row = LearnedWorkflowRecord(signature=signature, name=(name or latest_run.goal)[:255],
                                        goal=latest_run.goal, tasks=latest_run.template, run_count=len(runs),
                                        last_run_at=latest_run.created_at)
            db.add(row)
            db.commit()
            if latest_run.workflow_db_id:
                self.memory.mark_learned(latest_run.workflow_db_id, True)
            return self._learned_dict(row, len(runs))

    def save_as_learned_workflow(self, workflow_id: int) -> dict[str, Any] | None:
        """Legacy entry point: save the pattern of a stored workflow by its database id."""
        self.memory.mark_learned(workflow_id, True)
        detail = self.memory.get_workflow(workflow_id)
        if not detail:
            return None
        tasks = [{"id": t["task_id"], "action": t["action"], "agent": t["agent"],
                  "parameters": t["parameters"]} for t in detail["tasks"]]
        signature = signature_of(tasks)
        with SessionLocal() as db:
            row = db.execute(select(LearnedWorkflowRecord).where(
                LearnedWorkflowRecord.signature == signature)).scalar_one_or_none()
            if row is None:
                row = LearnedWorkflowRecord(signature=signature, name=detail["name"][:255], goal=detail["name"],
                                            tasks=json.dumps(template_of(tasks), default=str))
                db.add(row)
            row.active = True
            db.commit()
            return self._learned_dict(row)

    @staticmethod
    def _learned_dict(row: LearnedWorkflowRecord, runs: int | None = None) -> dict[str, Any]:
        tasks = json.loads(row.tasks or "[]")
        return {
            "id": row.id,
            "name": row.name,
            "goal": row.goal,
            "signature": row.signature,
            "tasks": tasks,
            "actions": [t.get("action") for t in tasks],
            "execution_count": runs if runs is not None else row.run_count,
            "run_count": row.run_count,
            "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }

    def list_learned(self) -> list[dict[str, Any]]:
        runs = self._runs_by_signature()
        with SessionLocal() as db:
            rows = db.execute(select(LearnedWorkflowRecord).where(LearnedWorkflowRecord.active.is_(True))
                              .order_by(LearnedWorkflowRecord.id.desc())).scalars().all()
            out = []
            for row in rows:
                item = self._learned_dict(row, len(runs.get(row.signature, [])))
                done = [r for r in runs.get(row.signature, []) if r.status in ("COMPLETED", "FAILED")]
                item["success_rate"] = (round(sum(r.status == "COMPLETED" for r in done) / len(done), 2)
                                        if done else None)
                out.append(item)
            return out

    def get_learned(self, learned_id: int) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(LearnedWorkflowRecord, learned_id)
            return self._learned_dict(row) if row and row.active else None

    def mark_learned_run(self, learned_id: int) -> None:
        with SessionLocal() as db:
            row = db.get(LearnedWorkflowRecord, learned_id)
            if row:
                row.run_count += 1
                row.last_run_at = datetime.utcnow()
                db.commit()

    def rename(self, learned_id: int, name: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(LearnedWorkflowRecord, learned_id)
            if not row:
                return None
            row.name = name.strip()[:255] or row.name
            db.commit()
            return self._learned_dict(row)

    def forget(self, learned_id: int) -> bool:
        with SessionLocal() as db:
            row = db.get(LearnedWorkflowRecord, learned_id)
            if not row:
                return False
            row.active = False
            db.commit()
            return True

    # ---------------------------------------------------- proactive hints

    def proactive_suggestions(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Patterns the user habitually runs on this weekday / at this hour that have not run today."""
        now = now or datetime.now()
        utc_offset = datetime.now() - datetime.utcnow()
        suggestions = []
        skip = self._dismissed()
        for signature, runs in self._runs_by_signature(days=90).items():
            ok = [r for r in runs if r.status == "COMPLETED"]
            if len(ok) < 3 or signature in skip:
                continue
            local = [r.created_at + utc_offset for r in ok]
            if any(t.date() == now.date() for t in local):
                continue
            weekdays = Counter(t.weekday() for t in local)
            hours = Counter(t.hour for t in local)
            day, day_count = weekdays.most_common(1)[0]
            hour, hour_count = hours.most_common(1)[0]
            reason = None
            if day == now.weekday() and day_count / len(local) >= 0.5:
                reason = f"You usually do this on {_WEEKDAYS[day]}s ({day_count} of {len(local)} runs)."
            elif abs(hour - now.hour) <= 1 and hour_count / len(local) >= 0.5:
                reason = f"You usually do this around {hour:02d}:00 ({hour_count} of {len(local)} runs)."
            if reason:
                suggestions.append({"signature": signature, "name": ok[-1].goal, "reason": reason,
                                    "runs": len(ok)})
        return suggestions

    # -------------------------------------------------------------- stats

    def recent_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.execute(select(WorkflowRunRecord).order_by(WorkflowRunRecord.id.desc()).limit(limit)).scalars()
            return [{"id": r.id, "workflow_id": r.workflow_id, "workflow_db_id": r.workflow_db_id, "goal": r.goal,
                     "status": r.status, "task_count": r.task_count, "succeeded": r.succeeded,
                     "duration": r.duration, "source": r.source, "signature": r.signature,
                     "created_at": r.created_at.isoformat()} for r in rows]
