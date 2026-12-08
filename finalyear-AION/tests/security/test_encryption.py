"""Personal data is encrypted at rest with Windows DPAPI (isolated test database only)."""

from __future__ import annotations

import sqlite3

import pytest
from sqlalchemy import create_engine, text

from backend.agents.messaging_agent import MessagingAgent, find_contact
from backend.agents.notes_agent import NotesAgent
from backend.memory.database import DB_PATH, SessionLocal
from backend.memory.migrations import _m002_encrypt_personal_data
from backend.models.database_models import ContactRecord, NoteRecord
from backend.security import crypto

pytestmark = pytest.mark.skipif(not crypto.AVAILABLE, reason="DPAPI is Windows-only")


def raw(sql: str, *args):
    con = sqlite3.connect(DB_PATH)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def test_round_trip_and_legacy_plaintext_passthrough():
    secret = "அம்மா 98765 43210 – call at 8"
    sealed = crypto.encrypt(secret)
    assert sealed.startswith("enc1:") and "98765" not in sealed
    assert crypto.decrypt(sealed) == secret
    assert crypto.encrypt(sealed) == sealed  # never double-encrypted
    assert crypto.decrypt("old plain value") == "old plain value"


def test_tampered_value_is_not_readable():
    sealed = crypto.encrypt("hello")
    broken = sealed[:-6] + "AAAAAA"
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(broken)


def test_notes_and_contacts_are_ciphertext_on_disk_but_readable_in_the_app():
    with SessionLocal() as db:
        db.query(ContactRecord).delete()
        db.commit()
    agent = MessagingAgent(opener=lambda url: None, in_front=lambda: False, press_enter=lambda: None,
                           sleep=lambda s: None)
    agent.save_contact("Secret Aunty", "9876543210")
    notes = NotesAgent()
    notes.add_note("buy secret medicine", list_name="shopping")

    on_disk = " ".join(str(r) for r in raw("SELECT key, name, phone FROM contacts"))
    assert "Secret" not in on_disk and "secret" not in on_disk and "9876543210" not in on_disk
    assert "secret medicine" not in str(raw("SELECT text FROM notes"))

    assert find_contact("secret aunty") == {"name": "Secret Aunty", "phone": "919876543210"}
    listed = notes.show_notes(list_name="shopping")
    assert any(n["text"] == "buy secret medicine" for n in listed["notes"])
    removed = notes.remove_note(text="SECRET med", list_name="shopping")
    assert removed["removed"] and removed["removed"][0]["text"] == "buy secret medicine"


def test_migration_encrypts_existing_plaintext_rows():
    with SessionLocal() as db:
        db.add(NoteRecord(list_name="legacy", text="placeholder"))
        db.commit()
        note_id = db.query(NoteRecord).filter(NoteRecord.list_name == "legacy").first().id
    con = sqlite3.connect(DB_PATH)
    con.execute("UPDATE notes SET text = 'plain legacy note' WHERE id = ?", (note_id,))
    con.execute("INSERT INTO contacts (created_at, key, name, phone) VALUES (datetime('now'), 'legacyperson', 'Legacy', '911234567890')")
    con.commit()
    con.close()

    engine = create_engine(f"sqlite:///{DB_PATH.as_posix()}")
    with engine.begin() as conn:
        _m002_encrypt_personal_data(conn)
    engine.dispose()

    assert raw("SELECT text FROM notes WHERE id = ?", note_id)[0][0].startswith("enc1:")
    key, name = raw("SELECT key, name FROM contacts WHERE phone LIKE 'enc1:%' AND key NOT LIKE 'enc1:%' "
                    "ORDER BY id DESC LIMIT 1")[0]
    assert key.startswith("bi1:") and name.startswith("enc1:")
    assert find_contact("legacyperson") == {"name": "Legacy", "phone": "911234567890"}
    with SessionLocal() as db:
        assert db.get(NoteRecord, note_id).text == "plain legacy note"
