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


# (version, description, function). Append new migrations; never edit old ones.
MIGRATIONS: list[tuple[int, str, Callable[[Connection], None]]] = [
    (1, "permission persistence and expiry", _m001_permission_expiry),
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

    _backup(engine)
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
    return done
