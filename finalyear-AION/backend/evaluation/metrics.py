"""Operational metrics computed from AION's own records (for the IEEE evaluation).

All numbers come from the database: nothing is estimated or simulated.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean, median
from typing import Any

from sqlalchemy import select

from backend.memory.database import SessionLocal
from backend.models.database_models import (
    ExecutionHistoryRecord,
    LearnedWorkflowRecord,
    SecurityAuditEventRecord,
    UndoJournalRecord,
    WorkflowRunRecord,
)


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def collect_metrics() -> dict[str, Any]:
    with SessionLocal() as db:
        tasks = db.execute(select(ExecutionHistoryRecord.action, ExecutionHistoryRecord.agent,
                                  ExecutionHistoryRecord.status, ExecutionHistoryRecord.execution_time)).all()
        runs = db.execute(select(WorkflowRunRecord.status, WorkflowRunRecord.duration, WorkflowRunRecord.source,
                                 WorkflowRunRecord.signature)).all()
        audit = db.execute(select(SecurityAuditEventRecord.decision, SecurityAuditEventRecord.risk_level)).all()
        undo = db.execute(select(UndoJournalRecord.status)).all()
        learned = db.execute(select(LearnedWorkflowRecord.id)).all()

    status_counts = Counter(t.status for t in tasks)
    finished = status_counts["COMPLETED"] + status_counts["RECOVERED"] + status_counts["FAILED"]
    per_action: dict[str, list[float]] = defaultdict(list)
    per_action_status: dict[str, Counter] = defaultdict(Counter)
    for t in tasks:
        per_action[t.action].append(t.execution_time or 0.0)
        per_action_status[t.action][t.status] += 1
    actions = []
    for action, times in sorted(per_action.items(), key=lambda kv: -len(kv[1])):
        c = per_action_status[action]
        done = c["COMPLETED"] + c["RECOVERED"] + c["FAILED"]
        actions.append({
            "action": action, "count": len(times),
            "success_rate": _rate(c["COMPLETED"] + c["RECOVERED"], done),
            "mean_seconds": round(mean(times), 4), "median_seconds": round(median(times), 4),
        })

    run_status = Counter(r.status for r in runs)
    run_total = run_status["COMPLETED"] + run_status["FAILED"]
    durations = [r.duration for r in runs if r.status == "COMPLETED"]
    repeated = Counter(r.signature for r in runs)
    decisions = Counter(a.decision for a in audit)
    undo_status = Counter(u.status for u in undo)

    return {
        "tasks": {
            "total": len(tasks), "by_status": dict(status_counts),
            "success_rate": _rate(status_counts["COMPLETED"] + status_counts["RECOVERED"], finished),
            "recovery_rate": _rate(status_counts["RECOVERED"], status_counts["RECOVERED"] + status_counts["FAILED"]),
        },
        "workflows": {
            "runs": len(runs), "by_status": dict(run_status),
            "success_rate": _rate(run_status["COMPLETED"], run_total),
            "mean_seconds": round(mean(durations), 3) if durations else None,
            "median_seconds": round(median(durations), 3) if durations else None,
            "by_source": dict(Counter(r.source for r in runs)),
            "repeated_patterns": sum(1 for c in repeated.values() if c >= 3),
            "learned_workflows": len(learned),
        },
        "security": {
            "decisions": dict(decisions),
            "block_rate": _rate(decisions["BLOCKED"], sum(decisions.values())),
            "by_risk": dict(Counter(a.risk_level for a in audit if a.risk_level)),
        },
        "undo": {"changes_journaled": len(undo), "by_status": dict(undo_status)},
        "actions": actions,
    }
