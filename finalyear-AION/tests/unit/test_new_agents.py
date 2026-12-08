"""Tests for the Organizer, Duplicate, Document, Search and System agents, the
undo journal and the recovery taxonomy. Everything runs in temporary folders."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from backend.agents.document_agent import DocumentAgent
from backend.agents.duplicate_agent import DuplicateAgent
from backend.agents.file_agent import FileAgent
from backend.agents.organizer_agent import OrganizerAgent
from backend.agents.search_agent import SearchAgent
from backend.agents.system_agent import SystemAgent
from backend.automation.undo_journal import UndoJournal, UndoService, inverse_steps
from backend.recovery.recovery_engine import RecoveryEngine, classify
from backend.security.action_registry import AllowedActionRegistry
from backend.security.permission_manager import PermissionManager
from backend.security.security_gate import SecurityGate

TEXT = (
    "Solar panels convert sunlight into electricity using photovoltaic cells made of silicon. "
    "The efficiency of commercial solar panels has improved steadily over the last decade. "
    "Battery storage allows households to use solar electricity at night and during cloudy days. "
    "The project budget allocates forty percent of funding to battery storage and installation costs. "
    "Government incentives reduce the upfront cost of installing solar panels for homeowners. "
    "Maintenance of solar panels is minimal and mostly involves cleaning the glass surface. "
    "In conclusion, solar energy offers a practical path to lower electricity bills and emissions."
)


def _old(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    stamp = time.time() - 3600
    os.utime(path, (stamp, stamp))
    return path


class _Manager:
    def __init__(self) -> None:
        self.file_agent = FileAgent(PermissionManager())

    def get(self, name):
        assert name == "FileAgent"
        return self.file_agent


def _undo_service(tmp: Path) -> UndoService:
    permissions = PermissionManager()
    for cap in ("file_read", "file_access", "file_delete"):
        permissions.grant(cap, [str(tmp)], persistent=False, ttl_minutes=10)
    gate = SecurityGate(AllowedActionRegistry(), permissions)
    return UndoService(UndoJournal(), gate, _Manager())


def test_organizer_preview_changes_nothing(tmp_path):
    for name in ("a.pdf", "b.jpg", "c.zip"):
        _old(tmp_path / name)
    result = OrganizerAgent().preview_organization(str(tmp_path))
    assert result["status"] == "COMPLETED"
    assert {c["category"] for c in result["categories"]} == {"Documents", "Images", "Archives"}
    assert (tmp_path / "a.pdf").exists() and not (tmp_path / "Documents").exists()


def test_organizer_skips_partial_and_recent_files_and_never_overwrites(tmp_path):
    _old(tmp_path / "a.pdf", "new")
    _old(tmp_path / "Documents" / "a.pdf", "existing")
    _old(tmp_path / "movie.mp4.crdownload")
    (tmp_path / "fresh.png").write_text("still downloading")
    result = OrganizerAgent().organize_directory(str(tmp_path))
    assert (tmp_path / "Documents" / "a.pdf").read_text() == "existing"
    assert (tmp_path / "Documents" / "a (1).pdf").read_text() == "new"
    assert (tmp_path / "movie.mp4.crdownload").exists()
    assert (tmp_path / "fresh.png").exists()
    assert len(result["moves"]) == 1


def test_organize_then_undo_restores_everything(tmp_path):
    for name in ("a.pdf", "b.jpg", "c.py", "d.unknownext"):
        _old(tmp_path / name)
    output = OrganizerAgent().organize_directory(str(tmp_path))
    journal = UndoJournal()
    journal.record("wf-org-test", "t1", "organize_directory", {}, output, "organize")
    result = _undo_service(tmp_path).undo("wf-org-test")
    assert result["status"] == "UNDONE", result
    assert all((tmp_path / n).exists() for n in ("a.pdf", "b.jpg", "c.py", "d.unknownext"))
    assert not any((tmp_path / f).exists() for f in ("Documents", "Images", "Code", "Other"))
    assert journal.preview("wf-org-test") == []


def test_undo_of_created_file_skips_when_modified(tmp_path):
    created = FileAgent(PermissionManager()).create_file(str(tmp_path), "note.txt", "hi")
    steps = inverse_steps("create_file", {}, created)
    assert steps[0]["action"] == "discard_created"
    UndoJournal().record("wf-mod", "t1", "create_file", {}, created)
    later = time.time() + 30  # the user edits the file after AION created it
    os.utime(tmp_path / "note.txt", (later, later))
    result = _undo_service(tmp_path).undo("wf-mod")
    assert (tmp_path / "note.txt").exists()
    assert result["skipped"] == 1


def test_delete_then_undo_restores_from_recycle_bin(tmp_path):
    target = _old(tmp_path / "keep-me.txt", "important")
    agent = FileAgent(PermissionManager())
    deleted = agent.delete_item(str(target))
    assert deleted["status"] == "COMPLETED" and not target.exists()
    UndoJournal().record("wf-del", "t1", "delete_item", {}, deleted)
    result = _undo_service(tmp_path).undo("wf-del")
    assert result["status"] == "UNDONE", result
    assert target.read_text() == "important"


def test_duplicates_found_by_content_and_last_copy_is_kept(tmp_path):
    _old(tmp_path / "photo.jpg", "same")
    _old(tmp_path / "photo (1).jpg", "same")
    _old(tmp_path / "sub" / "copy.jpg", "same")
    _old(tmp_path / "other.jpg", "diff")
    agent = DuplicateAgent()
    found = agent.find_duplicates(str(tmp_path))
    assert len(found["groups"]) == 1
    assert found["groups"][0]["keep"].endswith("photo.jpg")
    assert len(found["files"]) == 2
    copies = [tmp_path / "photo.jpg", tmp_path / "photo (1).jpg", tmp_path / "sub" / "copy.jpg"]
    # Asking to remove *every* copy removes nothing: no identical copy would remain.
    refused = agent.remove_duplicates([str(p) for p in copies])
    assert refused["removed"] == [] and all(p.exists() for p in copies)
    # Removing the suggested extras keeps exactly the suggested copy.
    result = agent.remove_duplicates(found["files"], directory=str(tmp_path))
    assert len(result["removed"]) == 2
    assert (tmp_path / "photo.jpg").exists() and (tmp_path / "other.jpg").exists()
    assert not (tmp_path / "photo (1).jpg").exists() and not (tmp_path / "sub" / "copy.jpg").exists()


def test_remove_duplicates_refuses_unique_file(tmp_path):
    unique = _old(tmp_path / "only.txt", "unique")
    result = DuplicateAgent().remove_duplicates([str(unique)])
    assert unique.exists()
    assert result["status"] == "FAILED"


def test_document_summary_is_extractive(tmp_path):
    doc = _old(tmp_path / "solar.txt", TEXT)
    result = DocumentAgent().summarize_document(str(doc), max_sentences=3)
    assert result["status"] == "COMPLETED"
    assert len(result["summary"]) == 3
    for item in result["summary"]:
        assert item["text"] in TEXT  # quoted verbatim, nothing generated
    assert "solar" in result["keywords"] or "panel" in result["keywords"]


def test_document_question_returns_source_passages(tmp_path):
    doc = _old(tmp_path / "solar.txt", TEXT)
    result = DocumentAgent().ask_document(str(doc), "What is the budget for battery storage?")
    assert result["passages"]
    assert "budget" in result["passages"][0]["text"].lower()


def test_docx_and_compare(tmp_path):
    import docx

    d = docx.Document()
    d.add_heading("Solar report", 1)
    for sentence in TEXT.split(". "):
        d.add_paragraph(sentence.strip(". ") + ".")
    path = tmp_path / "solar.docx"
    d.save(str(path))
    txt = _old(tmp_path / "solar.txt", TEXT)
    other = _old(tmp_path / "cooking.txt", "Baking bread requires flour water yeast and salt. " * 5)
    agent = DocumentAgent()
    assert agent.summarize_document(str(path))["headings"] == ["Solar report"]
    same = agent.compare_documents(str(path), str(txt))
    diff = agent.compare_documents(str(txt), str(other))
    assert same["similarity"] > diff["similarity"]


def test_smart_search_filters(tmp_path):
    _old(tmp_path / "big.pdf", "x" * 200_000)
    _old(tmp_path / "small.pdf", "x")
    _old(tmp_path / "big.txt", "x" * 200_000)
    ancient = _old(tmp_path / "ancient.pdf", "x" * 200_000)
    stamp = time.time() - 86400 * 90
    os.utime(ancient, (stamp, stamp))
    result = SearchAgent().smart_search(str(tmp_path), extensions=["pdf"], modified_within_days=7, min_size_mb=0.1)
    assert [Path(f).name for f in result["files"]] == ["big.pdf"]
    with pytest.raises(ValueError):
        SearchAgent().smart_search(str(tmp_path), min_size_mb="lots")


def test_system_health_and_folder_report(tmp_path):
    report = SystemAgent().system_health()
    assert 0 <= report["health_score"] <= 100 and report["memory"]["total_gb"] > 0
    _old(tmp_path / "a" / "big.bin", "x" * 50_000)
    sizes = SystemAgent().folder_size_report(str(tmp_path))
    assert sizes["subfolders"][0]["name"] == "a"


def test_recovery_taxonomy():
    engine = RecoveryEngine(lock_wait_seconds=0)
    assert classify("[WinError 32] The process cannot access the file because it is being used by another process") == "LOCKED"
    assert classify("Read timed out") == "TRANSIENT"
    assert classify("Item already exists: a.txt") == "CONFLICT"
    assert engine.recover("collect_research_sources", {}, "connection reset")["retry"] is True
    assert engine.recover("delete_item", {}, "connection reset")["retry"] is False  # not idempotent
    assert engine.recover("move_file", {"destination": "x"}, "Source not found")["retry"] is False


def test_gate_covers_new_actions(tmp_path):
    permissions = PermissionManager()
    gate = SecurityGate(AllowedActionRegistry(), permissions)
    windir = os.environ.get("SystemRoot", r"C:\Windows")
    assert gate.evaluate("remove_duplicates", {"files": [str(Path(windir) / "notepad.exe")]}, audit=False).blocked
    assert gate.evaluate("organize_directory", {"directory": windir}, audit=False).blocked
    decision = gate.evaluate("remove_duplicates", {"files": [str(tmp_path / "a.txt")]}, audit=False)
    assert decision.requires_confirmation and decision.missing[0].capability == "file_delete"
    assert gate.evaluate("system_health", {}, audit=False).status == "ALLOWED"
    assert gate.evaluate("smart_search", {"directory": str(tmp_path), "evil": 1}, audit=False).blocked
