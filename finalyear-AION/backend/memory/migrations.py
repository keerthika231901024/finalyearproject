"""Minimal, additive schema migrations for the AION SQLite database.

SQLAlchemy's ``create_all`` creates missing tables but never alters existing
ones, so columns added after a user's database was created are applied here.
Rules: migrations are append-only, idempotent and never drop or rewrite user
data. A timestamped backup copy of the database file is taken before any
pending migration runs.
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Callable

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine


def _columns(conn: Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}


def _add_column(conn: Connection, table: str, column: str, ddl: str) -> None:
    if column not in _columns(conn, table):
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


def _m001_permission_expiry(conn: Connection) -> None:
    _add_column(conn, "permissions", "persistent", "BOOLEAN DEFAULT 1")
    _add_column(conn, "permissions", "expires_at", "DATETIME")
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_permissions_capability_scope "
            "ON permissions (capability, scope)"
        )
    )


# Personal-data columns that are encrypted at rest (see backend/security/crypto.py).
ENCRYPTED_COLUMNS: dict[str, list[str]] = {
    "goals": ["text", "normalized_goal"],
    "workflows": ["name"],
    "workflow_tasks": ["parameters"],
    "execution_history": ["message", "error"],
    "undo_journal": ["workflow_name", "description", "inverse"],
    "workflow_runs": ["goal", "template"],
    "learned_workflows": ["name", "goal", "tasks"],
    "schedules": ["name", "last_message"],
    "conversation_turns": ["goal", "summary", "files", "folders"],
    "reminders": ["message"],
    "notes": ["text"],
    "contacts": ["name", "phone"],
    "user_preferences": ["value"],
}


def _m002_encrypt_personal_data(conn: Connection) -> None:
    """Encrypt existing plaintext personal data in place (values already encrypted are skipped)."""
    from backend.security.crypto import AVAILABLE, blind_index, encrypt, is_encrypted

    if not AVAILABLE:
        raise RuntimeError("Windows DPAPI is not available; personal data cannot be encrypted.")
    for table, columns in ENCRYPTED_COLUMNS.items():
        present = _columns(conn, table)
        cols = [c for c in columns if c in present]
        if not cols:
            continue
        for row in conn.execute(text(f"SELECT id, {', '.join(cols)} FROM {table}")).fetchall():
            changes = {c: encrypt(v) for c, v in zip(cols, row[1:]) if isinstance(v, str) and not is_encrypted(v)}
            if changes:
                sets = ", ".join(f"{c} = :{c}" for c in changes)
                conn.execute(text(f"UPDATE {table} SET {sets} WHERE id = :id"), {**changes, "id": row[0]})
    for row_id, key in conn.execute(text("SELECT id, key FROM contacts")).fetchall():
        if key and not key.startswith("bi1:"):
            conn.execute(text("UPDATE contacts SET key = :k WHERE id = :id"), {"k": blind_index(key), "id": row_id})


def _m003_daily_reminders(conn: Connection) -> None:
    _add_column(conn, "reminders", "repeat", "VARCHAR(16) DEFAULT ''")


# (version, description, function). Append new migrations; never edit old ones.
MIGRATIONS: list[tuple[int, str, Callable[[Connection], None]]] = [
    (1, "permission persistence and expiry", _m001_permission_expiry),
    (2, "encrypt personal data at rest", _m002_encrypt_personal_data),
    (3, "daily repeating reminders", _m003_daily_reminders),
]


def _backup(engine: Engine) -> Path | None:
    database = engine.url.database
    if not database or database == ":memory:":
        return None
    db_file = Path(database)
    if not db_file.exists() or db_file.stat().st_size == 0:
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = db_file.with_name(f"{db_file.stem}.backup-{stamp}{db_file.suffix}")
    shutil.copy2(db_file, backup)
    return backup


def run_migrations(engine: Engine) -> list[int]:
    """Apply pending migrations and return the versions that were applied."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, description TEXT NOT NULL, "
                "applied_at DATETIME NOT NULL)"
            )
        )
        applied = {row[0] for row in conn.execute(text("SELECT version FROM schema_migrations"))}

    pending = [m for m in MIGRATIONS if m[0] not in applied]
    if not pending:
        return []

    backup = _backup(engine)
    done: list[int] = []
    for version, description, migrate in pending:
        with engine.begin() as conn:
            migrate(conn)
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, description, applied_at) "
                    "VALUES (:v, :d, :t)"
                ),
                {"v": version, "d": description, "t": datetime.utcnow()},
            )
        done.append(version)
    if 2 in done:
        # Overwritten plaintext can linger in SQLite's free pages: rebuild the file.
        with engine.connect() as conn:
            conn.execution_options(isolation_level="AUTOCOMMIT").execute(text("VACUUM"))
        # The safety copy taken just above holds the old plaintext; once encryption
        # succeeded it would defeat the purpose, so remove that one copy.
        if backup and backup.exists():
            backup.unlink()
    return done
