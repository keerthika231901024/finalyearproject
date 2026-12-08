"""Encryption of personal data stored in the AION database.

What you say, type and save (requests, chat context, notes, reminders,
contacts, preferences, task parameters and results) is encrypted with the
Windows Data Protection API (DPAPI) before it is written to SQLite. DPAPI keys
are derived from the user's Windows login, so the values can be read only by
the same Windows account on the same PC: copying ``aion.db`` to another
computer or opening it as another user yields unreadable ciphertext.

Stored format: ``enc1:`` + base64(DPAPI blob). Values without the prefix are
legacy plaintext and are returned unchanged, so older databases keep working
until migration 2 encrypts them in place.

Lookups that must match exactly (a contact's name) use a *blind index*: an
HMAC-SHA256 of the normalised value with a random secret that is itself
DPAPI-protected in ``aion.key`` next to the database.

Limits (stated honestly): anything running as the same Windows user can ask
DPAPI to decrypt, so this protects against a copied/stolen database file,
other Windows accounts and disk theft, not against malware in your session.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import threading
from pathlib import Path

from sqlalchemy.types import Text, TypeDecorator

log = logging.getLogger(__name__)

PREFIX = "enc1:"
_ENTROPY = b"AION personal data v1"

try:  # pywin32 on Windows
    import win32crypt  # type: ignore

    AVAILABLE = True
except Exception:  # pragma: no cover - non-Windows
    win32crypt = None
    AVAILABLE = False


class DecryptionError(RuntimeError):
    """The value was encrypted by another Windows account or PC."""


def is_encrypted(value: object) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(value: str | None) -> str | None:
    if value is None or is_encrypted(value):
        return value
    if not AVAILABLE:  # pragma: no cover
        return value
    blob = win32crypt.CryptProtectData(value.encode("utf-8"), "AION", _ENTROPY, None, None, 0x1)  # UI_FORBIDDEN
    return PREFIX + base64.b64encode(blob).decode("ascii")


def decrypt(value: str | None) -> str | None:
    if not is_encrypted(value):
        return value
    if not AVAILABLE:  # pragma: no cover
        raise DecryptionError("Encrypted data can only be read on Windows.")
    try:
        _, data = win32crypt.CryptUnprotectData(base64.b64decode(value[len(PREFIX):]), _ENTROPY, None, None, 0x1)
    except Exception as exc:
        raise DecryptionError("This data was encrypted by a different Windows account or PC.") from exc
    return data.decode("utf-8")


class EncryptedText(TypeDecorator):
    """A Text column that is encrypted at rest and plain text in Python."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt(value)

    def process_result_value(self, value, dialect):
        try:
            return decrypt(value)
        except DecryptionError:
            log.warning("A stored value could not be decrypted (different Windows account?).")
            return "[encrypted - not readable on this account]"


# ------------------------------------------------------------- blind index
_secret: bytes | None = None
_lock = threading.Lock()


def _key_file() -> Path:
    from backend.memory.database import DB_PATH

    return DB_PATH.with_name(DB_PATH.stem + ".key")


def _load_secret() -> bytes:
    global _secret
    with _lock:
        if _secret is not None:
            return _secret
        path = _key_file()
        if path.exists():
            raw = path.read_text(encoding="ascii").strip()
            _secret = base64.b64decode(decrypt(raw)) if is_encrypted(raw) else base64.b64decode(raw)
        else:
            new = os.urandom(32)
            stored = encrypt(base64.b64encode(new).decode("ascii")) if AVAILABLE else base64.b64encode(new).decode()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(stored, encoding="ascii")
            _secret = new
        return _secret


def reset_secret_cache() -> None:
    """For tests that switch databases."""
    global _secret
    with _lock:
        _secret = None


def blind_index(value: str) -> str:
    """Deterministic, non-reversible lookup key for an exact-match value."""
    digest = hmac.new(_load_secret(), value.encode("utf-8"), hashlib.sha256).hexdigest()
    return "bi1:" + digest[:40]


def status() -> dict:
    return {
        "encryption": "Windows DPAPI (per-user)" if AVAILABLE else "unavailable on this OS",
        "available": AVAILABLE,
        "protects": ["requests and chat context", "notes and lists", "reminders", "contacts",
                     "preferences", "task details and results", "undo journal", "learned workflows"],
    }
