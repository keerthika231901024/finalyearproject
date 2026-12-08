from __future__ import annotations

import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent.parent
# AION_DB_PATH lets tests and the evaluation harness use an isolated database
# instead of the user's real database/aion.db.
DB_PATH = Path(os.getenv("AION_DB_PATH") or (BASE_DIR / "database" / "aion.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
DB_URL = f"sqlite:///{DB_PATH.as_posix()}"

engine = create_engine(DB_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def init_db() -> None:
    from backend.models import database_models as models  # noqa: F401
    from backend.memory.migrations import run_migrations

    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
