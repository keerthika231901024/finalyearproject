"""Scheduled workflows: run a learned workflow automatically on a timetable.

Safety rules (a schedule runs while the user may be away):
* only *learned* workflows (patterns the user explicitly saved) can be scheduled;
* a schedule may not contain HIGH-risk tasks (e.g. deletion), because nobody
  is there to confirm them - this is checked when the schedule is created
  and again before every run;
* every run is re-planned and every task is re-checked by the SecurityGate; if
  a permission is missing or anything is blocked the run is skipped and the
  reason is recorded - a schedule never grants itself permissions;
* the shortest interval is 15 minutes.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from backend.memory.database import SessionLocal
from backend.models.database_models import ScheduleRecord

log = logging.getLogger("aion.scheduler")
MIN_INTERVAL = 15
MAX_INTERVAL = 60 * 24 * 31


class WorkflowScheduler:
    def __init__(self, learning, planner, memory, executor, poll_seconds: float = 30.0) -> None:
        self.learning = learning
        self.planner = planner
        self.memory = memory
        self.executor = executor
        self.poll_seconds = poll_seconds
        self._task: asyncio.Task | None = None
        self._running: set[int] = set()

    # ---------------------------------------------------------------- CRUD

    @staticmethod
    def _dict(row: ScheduleRecord) -> dict[str, Any]:
        return {
            "id": row.id, "learned_id": row.learned_id, "name": row.name,
            "interval_minutes": row.interval_minutes, "enabled": row.enabled,
            "next_run_at": row.next_run_at.isoformat() if row.next_run_at else None,
            "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
            "last_status": row.last_status, "last_message": row.last_message,
        }

    def _check_learned(self, learned_id: int) -> tuple[dict[str, Any], Any]:
        learned = self.learning.get_learned(learned_id)
        if not learned:
            raise ValueError("Learned workflow not found")
        plan = self.planner.create_plan(learned["goal"] or learned["name"], learned["tasks"])
        if plan.blocked:
            raise ValueError("This workflow contains actions blocked by the security policy")
        risky = [t.action for t in plan.tasks if t.risk_level == "HIGH" or t.requires_confirmation]
        if risky:
            raise ValueError("Workflows with HIGH-risk steps (" + ", ".join(sorted(set(risky))) +
                             ") cannot run unattended; run them manually instead")
        return learned, plan

    def create(self, learned_id: int, interval_minutes: int, start_in_minutes: int = 0) -> dict[str, Any]:
        if not MIN_INTERVAL <= int(interval_minutes) <= MAX_INTERVAL:
            raise ValueError(f"Interval must be between {MIN_INTERVAL} minutes and 31 days")
        learned, _ = self._check_learned(learned_id)
        with SessionLocal() as db:
            row = ScheduleRecord(learned_id=learned_id, name=learned["name"], interval_minutes=int(interval_minutes),
                                 next_run_at=datetime.utcnow() + timedelta(minutes=max(0, int(start_in_minutes))))
            db.add(row)
            db.commit()
            return self._dict(row)

    def list(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            return [self._dict(r) for r in db.execute(select(ScheduleRecord).order_by(ScheduleRecord.id)).scalars()]

    def set_enabled(self, schedule_id: int, enabled: bool) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(ScheduleRecord, schedule_id)
            if not row:
                return None
            row.enabled = enabled
            if enabled and row.next_run_at < datetime.utcnow():
                row.next_run_at = datetime.utcnow() + timedelta(minutes=1)
            db.commit()
            return self._dict(row)

    def delete(self, schedule_id: int) -> bool:
        with SessionLocal() as db:
            row = db.get(ScheduleRecord, schedule_id)
            if not row:
                return False
            db.delete(row)
            db.commit()
            return True

    # ----------------------------------------------------------- execution

    def _finish(self, schedule_id: int, status: str, message: str) -> None:
        with SessionLocal() as db:
            row = db.get(ScheduleRecord, schedule_id)
            if not row:
                return
            now = datetime.utcnow()
            row.last_run_at = now
            row.last_status = status
            row.last_message = message[:2000]
            row.next_run_at = now + timedelta(minutes=row.interval_minutes)
            db.commit()

    async def run_one(self, schedule_id: int) -> dict[str, Any]:
        with SessionLocal() as db:
            row = db.get(ScheduleRecord, schedule_id)
            if not row:
                raise ValueError("Schedule not found")
            learned_id = row.learned_id
        if schedule_id in self._running:
            return {"status": "SKIPPED", "message": "Already running"}
        self._running.add(schedule_id)
        try:
            try:
                learned, plan = self._check_learned(learned_id)
            except ValueError as exc:
                self._finish(schedule_id, "SKIPPED", str(exc))
                return {"status": "SKIPPED", "message": str(exc)}
            if plan.missing_permissions:
                needed = "; ".join(f"{m['capability']} on {m['scope']}" for m in plan.missing_permissions)
                message = f"Skipped: permission needed ({needed}). Grant it in Security, then the schedule can run."
                self._finish(schedule_id, "SKIPPED", message)
                return {"status": "SKIPPED", "message": message}
            db_id = self.memory.save_workflow_plan(plan, f"[scheduled] {learned['name']}")
            self.memory.mark_workflow_approval(db_id, True)
            results = await self.executor.execute_plan(db_id, plan, source="schedule")
            ok = sum(r.status.value in ("COMPLETED", "RECOVERED") for r in results)
            status = "COMPLETED" if ok == len(results) else "FAILED"
            message = f"{ok}/{len(results)} task(s) succeeded"
            failed = [r for r in results if r.status.value == "FAILED"]
            if failed:
                message += f"; {failed[0].action}: {failed[0].error or failed[0].message}"
            self.learning.mark_learned_run(learned_id)
            self._finish(schedule_id, status, message)
            return {"status": status, "message": message, "workflow_id": plan.workflow_id}
        finally:
            self._running.discard(schedule_id)

    async def run_due(self) -> int:
        now = datetime.utcnow()
        with SessionLocal() as db:
            due = [r.id for r in db.execute(select(ScheduleRecord).where(
                ScheduleRecord.enabled.is_(True), ScheduleRecord.next_run_at <= now)).scalars()]
        for schedule_id in due:
            try:
                await self.run_one(schedule_id)
            except Exception as exc:  # noqa: BLE001
                log.exception("Scheduled run %s failed", schedule_id)
                self._finish(schedule_id, "FAILED", str(exc))
        return len(due)

    async def _loop(self) -> None:
        while True:
            try:
                await self.run_due()
            except Exception:  # noqa: BLE001
                log.exception("Scheduler tick failed")
            await asyncio.sleep(self.poll_seconds)

    def start(self) -> None:
        if os.getenv("AION_DISABLE_SCHEDULER") == "1" or self._task is not None:
            return
        self._task = asyncio.get_event_loop().create_task(self._loop())

    def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
