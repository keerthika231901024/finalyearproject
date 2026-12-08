"""Security audit log: every allow/deny/block decision is persisted.

Only metadata is stored (action, capability, path scope, decision, reason);
file contents, API keys and request bodies are never written to the log.
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import delete, select

from backend.memory.database import SessionLocal
from backend.models.database_models import SecurityAuditEventRecord

logger = logging.getLogger("aion.security")

_MAX_REASON = 500


class AuditLogger:
    def record(
        self,
        *,
        event_type: str,
        decision: str,
        reason: str = "",
        action: str | None = None,
        capability: str | None = None,
        scope: str | None = None,
        risk_level: str | None = None,
        source: str = "workflow",
        workflow_id: str | None = None,
    ) -> None:
        try:
            with SessionLocal() as db:
                db.add(
                    SecurityAuditEventRecord(
                        created_at=datetime.utcnow(),
                        event_type=event_type,
                        source=source,
                        workflow_id=workflow_id,
                        action=action,
                        capability=capability,
                        scope=scope,
                        risk_level=risk_level,
                        decision=decision,
                        reason=(reason or "")[:_MAX_REASON],
                    )
                )
                db.commit()
        except Exception:  # auditing must never crash the request path
            logger.exception("Failed to write security audit event")

    def list_events(self, limit: int = 200, decision: str | None = None) -> list[dict]:
        limit = max(1, min(int(limit), 1000))
        with SessionLocal() as db:
            query = select(SecurityAuditEventRecord).order_by(
                SecurityAuditEventRecord.created_at.desc(), SecurityAuditEventRecord.id.desc()
            )
            if decision:
                query = query.where(SecurityAuditEventRecord.decision == decision)
            rows = db.execute(query.limit(limit)).scalars().all()
            return [
                {
                    "id": r.id,
                    "created_at": r.created_at.isoformat(),
                    "event_type": r.event_type,
                    "source": r.source,
                    "workflow_id": r.workflow_id,
                    "action": r.action,
                    "capability": r.capability,
                    "scope": r.scope,
                    "risk_level": r.risk_level,
                    "decision": r.decision,
                    "reason": r.reason,
                }
                for r in rows
            ]

    def clear(self) -> int:
        with SessionLocal() as db:
            result = db.execute(delete(SecurityAuditEventRecord))
            db.commit()
            return result.rowcount or 0
