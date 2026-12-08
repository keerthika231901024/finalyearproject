"""Small helpers to read and write one user preference (stored in the database)."""

from __future__ import annotations

from sqlalchemy import select

from backend.memory.database import SessionLocal
from backend.models.database_models import UserPreferenceRecord


def get_preference(key: str, default: str | None = None) -> str | None:
    try:
        with SessionLocal() as db:
            row = db.scalars(select(UserPreferenceRecord).where(UserPreferenceRecord.key == key)).first()
            return row.value if row and row.value not in (None, "") else default
    except Exception:  # noqa: BLE001 - before the database exists
        return default


def set_preference(key: str, value: str) -> None:
    with SessionLocal() as db:
        row = db.scalars(select(UserPreferenceRecord).where(UserPreferenceRecord.key == key)).first()
        if row:
            row.value = value
        else:
            db.add(UserPreferenceRecord(key=key, value=value))
        db.commit()
