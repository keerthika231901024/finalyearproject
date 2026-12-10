"""Find in files: keyword search inside real sample files, built in a temporary folder only."""

from __future__ import annotations

import os
import threading
import zipfile
from pathlib import Path

import pytest

from backend.agents.search_agent import SearchAgent
from backend.security.action_registry import AllowedActionRegistry
from backend.security.audit import AuditLogger
from backend.security.permission_manager import PermissionManager
from backend.security.risk import RiskLevel
from backend.security.security_gate import ACTION_SPECS, SecurityGate
from backend.services import content_search as cs
from backend.services.llm.everyday import interpret_everyday


def _zip(path: Path, parts: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, xml in parts.items():
            z.writestr(name, xml)
    return path


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    root = tmp_path / "home"
    (root / "College" / "Sem7").mkdir(parents=True)
    (root / "Bills").mkdir()
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "College" / "Sem7" / "notes.txt").write_text("Unit 3: Kubernetes pods\nExam on Friday\n", encoding="utf-8")
    (root / "College" / "tamil.md").write_text("இன்று GST நம்பர் பதிவு செய்தேன்\n", encoding="utf-8")
    (root / "College" / "utf16.txt").write_bytes("Internship offer letter".encode("utf-16"))
    (root / "Bills" / "march.csv").write_text("date,item,amount\n2026-03-02,Electricity INVOICE,845\n", encoding="utf-8")
    (root / "Bills" / "invoice_april.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 50)
    (root / "Bills" / "random.bin").write_bytes(b"\x00\x01invoice\x00\x02")
    (root / "node_modules" / "pkg" / "x.js").write_text("// invoice", encoding="utf-8")
    _zip(root / "College" / "report.docx", {"word/document.xml":
         "<w:document><w:body><w:p><w:r><w:t>Final year project report</w:t></w:r></w:p>"
         "<w:p><w:r><w:t>GST number &amp; invoice details</w:t></w:r></w:p></w:body></w:document>"})
    _zip(root / "College" / "deck.pptx", {"ppt/slides/slide1.xml": "<p:sld><a:p><a:r><a:t>Intro</a:t></a:r></a:p></p:sld>",
                                         "ppt/slides/slide2.xml": "<p:sld><a:p><a:r><a:t>Kubernetes architecture</a:t></a:r></a:p></p:sld>"})
    _zip(root / "Bills" / "budget.xlsx", {"xl/sharedStrings.xml": "<sst><si><t>Rent</t></si><si><t>Invoice total</t></si></sst>",
                                         "xl/worksheets/sheet1.xml": "<worksheet><row><c><v>1</v></c></row></worksheet>"})
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(root / "College" / "offer.pdf"))
    c.drawString(72, 720, "Welcome page")
    c.showPage()
    c.drawString(72, 720, "Your internship starts on 5 January")
    c.save()
    return root


def find(root: Path, q: str, **kw):
    results, ended = cs.scan(root, cs.parse_query(q), **kw)
    return {r["name"]: r for r in results}, ended


def test_finds_text_inside_every_readable_kind(tree):
    hits, ended = find(tree, "invoice")
    assert ended == "done"
    assert {"report.docx", "march.csv", "budget.xlsx"} <= set(hits)
    assert hits["march.csv"]["content_match"] and "Electricity INVOICE" in hits["march.csv"]["snippets"][0]["text"]
    assert hits["report.docx"]["snippets"][0]["text"] == "GST number & invoice details"


def test_name_only_matches_for_binary_files_and_binary_is_never_read(tree):
    hits, _ = find(tree, "invoice")
    assert hits["invoice_april.jpg"]["name_match"] and not hits["invoice_april.jpg"]["content_match"]
    assert "random.bin" not in hits  # binary contents are not read


def test_slide_and_page_numbers(tree):
    hits, _ = find(tree, "kubernetes")
    assert hits["deck.pptx"]["snippets"][0]["where"] == "slide 2"
    assert hits["notes.txt"]["snippets"][0]["text"] == "Unit 3: Kubernetes pods"
    hits, _ = find(tree, "internship")
    assert hits["offer.pdf"]["snippets"][0]["where"] == "page 2"
    assert "utf16.txt" in hits


def test_all_words_must_appear_and_quotes_mean_together(tree):
    hits, _ = find(tree, "gst invoice")
    assert set(hits) == {"report.docx"}
    assert find(tree, '"invoice gst"')[0] == {}
    assert set(find(tree, '"project report"')[0]) == {"report.docx"}


def test_words_split_between_name_and_contents(tree):
    hits, _ = find(tree, "march electricity")
    assert set(hits) == {"march.csv"}


def test_tamil_text_is_searched(tree):
    hits, _ = find(tree, "GST நம்பர்")
    assert set(hits) == {"tamil.md"}


def test_skipped_folders(tree):
    hits, _ = find(tree, "invoice")
    assert "x.js" not in hits


def test_cloud_only_files_are_not_opened(tree, monkeypatch):
    opened = []
    monkeypatch.setattr(cs, "_attrs", lambda st: cs._FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS)  # every file online-only
    for name in ("_read_text", "_read_pdf", "_read_zip_doc"):
        monkeypatch.setattr(cs, name, lambda p: opened.append(p.name) or iter(()))
    progress = cs.Progress()
    results, _ = cs.scan(tree / "Bills", cs.parse_query("invoice"), progress=progress)
    assert opened == [] and progress.skipped_cloud == progress.files_seen == 4
    assert [r["name"] for r in results] == ["invoice_april.jpg"] and "online-only" in results[0]["note"]


def test_stop_and_limits(tree):
    cancel = threading.Event()
    cancel.set()
    assert find(tree, "invoice", cancel=cancel)[1] == "cancelled"
    hits, ended = find(tree, "invoice", max_results=1)
    assert ended == "max_results" and len(hits) == 1


def test_ranking_puts_contents_first():
    rows = [{"name": "a", "content_match": False, "name_match": True, "hits": 0, "modified": "2026"},
            {"name": "b", "content_match": True, "name_match": False, "hits": 1, "modified": "2025"},
            {"name": "c", "content_match": True, "name_match": False, "hits": 9, "modified": "2024"}]
    assert [r["name"] for r in cs.rank(rows)] == ["c", "b", "a"]


@pytest.mark.parametrize("q", ["", "   ", "x" * 201])
def test_bad_queries(q):
    with pytest.raises(ValueError):
        cs.parse_query(q)


def test_corrupt_office_file_is_reported_not_crashed(tree):
    (tree / "broken_invoice.docx").write_bytes(b"not a zip")
    hits, _ = find(tree, "invoice")
    assert hits["broken_invoice.docx"]["note"] == "could not be read"


# ----------------------------------------------------------- agent and gate
def test_agent_action(tree):
    out = SearchAgent().search_file_contents("kubernetes", str(tree))
    assert out["status"] == "COMPLETED" and out["total_matches"] == 2 and out["ended"] == "done"
    assert all(Path(p).is_file() for p in out["files"])


def test_gate_needs_read_permission_on_the_folder(tree):
    assert ACTION_SPECS["search_file_contents"].risk == RiskLevel.LOW
    assert "directory" in ACTION_SPECS["search_file_contents"].required  # never a silent default folder
    permissions = PermissionManager()
    gate = SecurityGate(AllowedActionRegistry(), permissions, AuditLogger())
    decision = gate.evaluate("search_file_contents", {"keyword": "x", "directory": str(tree)}, audit=False)
    assert decision.missing and decision.missing[0].capability == "file_read"
    permissions.grant("file_read", [str(tree)])
    try:
        assert gate.evaluate("search_file_contents", {"keyword": "x", "directory": str(tree)}, audit=False).allowed
    finally:
        permissions.revoke("file_read", [str(tree)])


# ------------------------------------------------------------------ phrases
@pytest.mark.parametrize("text, keyword, folder", [
    ("find files that mention invoice", "invoice", ""),
    ("which file has GST number?", "GST number", ""),
    ("search my files for budget 2026", "budget 2026", ""),
    ("where is the file that talks about internship", "internship", ""),
    ("find files containing the word kubernetes in documents", "kubernetes", "Documents"),
    ("GST நம்பர் இருக்கும் ஃபைல் கண்டுபிடி", "GST நம்பர்", ""),
    ("budget பற்றிய கோப்பு எங்கே", "budget", ""),
    ("invoice irukura file thedu", "invoice", ""),
])
def test_phrases(text, keyword, folder):
    p = interpret_everyday(text)
    task = p.tasks[0]
    assert task.action == "search_file_contents" and task.parameters["keyword"] == keyword
    assert task.parameters["directory"] == str(Path.home() / folder) if folder else str(Path.home())


@pytest.mark.parametrize("text", ["find files containing report in the name", "Find pdf files in Documents",
                                  "find photos in downloads", "search for invoice.pdf in documents"])
def test_name_searches_stay_name_searches(text):
    p = interpret_everyday(text)
    assert p is None or p.tasks[0].action != "search_file_contents"


def test_app_settings_and_python_environments_are_skipped(tree):
    (tree / ".vscode").mkdir()
    (tree / ".vscode" / "settings.json").write_text('{"invoice": 1}', encoding="utf-8")
    env = tree / "College" / "myenv"
    env.mkdir()
    (env / "pyvenv.cfg").write_text("home = x", encoding="utf-8")
    (env / "lib.py").write_text("# invoice", encoding="utf-8")
    hits, _ = find(tree, "invoice")
    assert "settings.json" not in hits and "lib.py" not in hits and "march.csv" in hits


def test_main_folders_are_searched_first(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "WORKERS", 1)  # one reader: results arrive in walk order
    for name in ("zeta", "Downloads", "Desktop", "alpha"):
        (tmp_path / name).mkdir()
        (tmp_path / name / f"{name}.txt").write_text("needle", encoding="utf-8")
    order = []
    cs.scan(tmp_path, cs.parse_query("needle"), on_result=lambda r: order.append(Path(r["folder"]).name))
    assert order[:2] == ["Desktop", "Downloads"]


def test_huge_pdf_is_read_within_its_time_budget(tree, monkeypatch):
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(tree / "big.pdf"))
    for i in range(5):
        c.drawString(72, 720, f"chapter {i} needle")
        c.showPage()
    c.save()
    monkeypatch.setattr(cs, "PDF_SECONDS", 0.0)  # budget used up after the first page
    hits, _ = find(tree, "needle")
    assert hits["big.pdf"]["content_match"] and hits["big.pdf"]["note"] == "only the first 1 of 5 pages were read"


def test_pypdf_fallback_reads_the_same_pages(tree):
    fast = [w for w, t in cs._read_pdf(tree / "College" / "offer.pdf") if "internship" in t.casefold()]
    slow = [w for w, t in cs._read_pdf_pypdf(tree / "College" / "offer.pdf") if "internship" in t.casefold()]
    assert fast == slow == ["page 2"]
