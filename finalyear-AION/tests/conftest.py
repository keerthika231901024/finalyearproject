from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Never let automated tests touch the user's real database. This must be set
# before any backend module is imported.
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="aion_test_db_"))
os.environ["AION_DB_PATH"] = str(_TEST_DB_DIR / "aion_test.db")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ["OPENAI_API_KEY"] = ""  # tests use the deterministic interpreter
os.environ.setdefault("AION_ALLOWED_HOSTS", "testserver")
os.environ["AION_DISABLE_SCHEDULER"] = "1"
os.environ["AION_DISABLE_LOCAL_AI"] = "1"  # never call a local model from tests

import pytest  # noqa: E402


@pytest.fixture()
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect Path.home() into a temporary directory with the usual folders."""
    for name in ("Downloads", "Documents", "Desktop"):
        (tmp_path / name).mkdir(exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return tmp_path


@pytest.fixture(scope="session", autouse=True)
def _test_database() -> None:
    """Create the isolated test database schema once per test session."""
    from backend.memory.database import init_db

    init_db()


# tests/manual holds hand-run scripts that talk to a live AION and the real Downloads
# folder; they must never run as part of the automated suite.
collect_ignore = ["manual"]
