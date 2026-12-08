"""Research paper quality and integrity tests (no network: providers are faked)."""

from __future__ import annotations

import asyncio
import re
import zipfile
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

from backend.agents.file_agent import FileAgent
from backend.agents.research_report_agent import ResearchReportAgent
from backend.research.sources import Source, SourceCollector, relevance, topic_keywords
from backend.research.synthesis import build_paper, headline_case, ieee_authors
from backend.security.permission_manager import PermissionManager
from backend.services.llm.interpreter import GoalInterpreter

WIKI_TEXT = (
    "The dog is a domesticated descendant of the gray wolf. Dogs were the first species to be "
    "domesticated by humans, more than 15,000 years ago. Dogs have been bred for herding, hunting "
    "and companionship over many centuries."
)

SOURCES = [
    {"kind": "encyclopedia", "title": "Dog", "url": "https://en.wikipedia.org/wiki/Dog",
     "text": WIKI_TEXT, "authors": ["Wikipedia contributors"], "quality": 0.75,
     "sections": [{"heading": "Overview", "text": WIKI_TEXT},
                  {"heading": "Domestication", "text": "The origin of the domestic dog is debated by scientists. "
                   "Genetic studies suggest dogs diverged from wolves during the late Pleistocene period. "
                   "Early dogs lived alongside hunter-gatherer communities in Eurasia."},
                  {"heading": "Behavior", "text": "Dogs show social behaviour that resembles that of wolves. "
                   "Many dogs respond to human gestures such as pointing and gaze direction. "
                   "Dog behaviour is shaped by breed, training and early socialisation."}]},
    {"kind": "scholarly", "title": "Social cognition in dogs", "url": "https://doi.org/10.1000/xyz",
     "text": "This review summarises research on social cognition in domestic dogs. Dogs are remarkably "
             "skilled at reading human communicative gestures. However, the mechanisms behind these skills "
             "remain debated and require further study.",
     "authors": ["Brian Hare", "Michael Tomasello"], "year": 2005, "venue": "Trends in Cognitive Sciences",
     "doi": "10.1000/xyz", "quality": 0.9},
]


def test_topic_parsing_tolerates_typos_and_extracts_destination():
    g = GoalInterpreter(provider=None)
    assert g.interpret_research_goal("Reasearch about the dog")["topic"] == "the dog"
    intent = g.interpret_research_goal(
        "Research artificial intelligence in cybersecurity, prepare a PDF report and save it in a new "
        "folder called Research on my desktop.")
    assert intent["topic"] == "artificial intelligence in cybersecurity"
    assert (intent["location"], intent["folder"], intent["format"]) == ("desktop", "Research", "pdf")
    word = g.interpret_research_goal("Prepare a detailed report on renewable energy as a Word document")
    assert word["topic"] == "renewable energy" and word["format"] == "docx"


def test_relevance_rejects_off_topic_pages():
    keywords = topic_keywords("the dog")
    assert keywords == ["dog"]
    assert relevance(keywords, "Dogs are domesticated mammals") == 1.0
    assert relevance(keywords, "Chemistry courses, video lessons and practice tests") == 0.0


def test_collector_filters_deduplicates_and_reports_providers():
    collector = SourceCollector(client=object())
    good = Source(kind="scholarly", title="Dog behaviour", url="https://doi.org/1", text="Dogs " * 50,
                  provider="OpenAlex", doi="10.1/1")
    dup = Source(kind="scholarly", title="Dog behaviour", url="https://doi.org/1", text="Dogs " * 50,
                 provider="OpenAlex", doi="10.1/1")
    junk = Source(kind="web", title="Atomic Classes", url="https://atomic.example/x",
                  text="Chemistry courses and tests " * 20, provider="Public web")
    collector.wikipedia = lambda topic: []
    collector.openalex = lambda topic: [good, dup]
    collector.arxiv = lambda topic: (_ for _ in ()).throw(RuntimeError("offline"))
    collector.web = lambda topic: [junk]
    result = collector.collect("dogs")
    assert [s["title"] for s in result["sources"]] == ["Dog behaviour"]
    assert result["collection"]["rejected_irrelevant"] == 1
    assert result["collection"]["duplicates_removed"] == 1
    assert result["collection"]["providers"]["arXiv"]["status"] == "unavailable"


def test_paper_citations_all_resolve_to_genuine_sources():
    paper = build_paper("dogs", SOURCES)
    refs = {r["number"]: r for r in paper["references"]}
    assert sorted(refs) == list(range(1, len(refs) + 1))
    source_urls = {s["url"] for s in SOURCES}
    assert all(r["url"] in source_urls for r in refs.values())  # nothing invented

    cited: set[int] = set()
    segments = list(paper["abstract"])
    for section in paper["sections"]:
        for paragraph in section.get("paragraphs", []):
            segments += paragraph
        for sub in section.get("subsections", []):
            for paragraph in sub["paragraphs"]:
                segments += paragraph
    for seg in segments:
        cited.update(seg["cite"])
        if seg["kind"] == "source":
            # Extracted evidence must appear verbatim in the cited source.
            source = SOURCES[[s["url"] for s in SOURCES].index(refs[seg["cite"][0]]["url"])]
            assert seg["text"] in source["text"] or any(seg["text"] in x["text"] for x in source.get("sections", []))
    assert cited == set(refs)
    headings = [s["heading"] for s in paper["sections"]]
    assert headings[0] == "Introduction" and headings[-1] == "Conclusion"
    assert "Methodology" in headings and "Related Work" in headings


def test_ieee_reference_formatting():
    assert ieee_authors(["Brian Hare", "Michael Tomasello"]) == "B. Hare and M. Tomasello"
    assert headline_case("artificial intelligence in cybersecurity") == "Artificial Intelligence in Cybersecurity"
    paper = build_paper("dogs", SOURCES)
    scholarly = next(r for r in paper["references"] if r["kind"] == "scholarly")
    assert scholarly["text"].startswith("B. Hare and M. Tomasello, \u201cSocial cognition in dogs,\u201d")
    assert "doi: 10.1000/xyz" in scholarly["text"]


def test_pdf_is_two_column_paper_with_references():
    pdf = ResearchReportAgent().generate_research_pdf("dogs", SOURCES)
    text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(pdf)).pages)
    for marker in ("Abstract", "Index Terms", "I. INTRODUCTION", "II. METHODOLOGY", "REFERENCES", "TABLE I"):
        assert marker in text
    assert re.search(r"\[1\]", text)


def test_docx_generation_and_verification(tmp_path: Path):
    data = ResearchReportAgent().generate_research_docx("dogs", SOURCES)
    agent = FileAgent(PermissionManager())
    saved = agent.save_document(str(tmp_path), "dogs.docx", data)
    assert saved["status"] == "COMPLETED"
    assert agent.verify_research_document(saved["path"])["verified"]
    with zipfile.ZipFile(saved["path"]) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "REFERENCES" in xml and "Abstract" in xml
    # never overwrites
    assert agent.save_document(str(tmp_path), "dogs.docx", data)["status"] == "FAILED"
    # a fake .docx is rejected
    assert agent.save_document(str(tmp_path), "fake.docx", b"%PDF-1.4")["status"] == "FAILED"


def test_workflow_saves_docx_into_new_desktop_folder(fake_home: Path):
    from tests.unit.test_research_workflow import (FakeAgentManager, FakeLearning, FakeMemory,
                                                   FakePermissions, FakePlannerAgent, RecordingEvents)
    from backend.recovery.recovery_engine import RecoveryEngine
    from backend.research.workflow import ResearchWorkflowService

    manager = FakeAgentManager()
    manager.agents["ResearchReportAgent"] = ResearchReportAgent()
    manager.agents["FileAgent"] = FileAgent(PermissionManager())
    manager.agents["BrowserAgent"].collect_research_sources = lambda query, max_results: {
        "query": query, "sources": SOURCES, "collection": {"retained": 2}}
    service = ResearchWorkflowService(manager, FakePlannerAgent(), FakeMemory(), FakePermissions(),
                                      FakeLearning(), RecoveryEngine(), RecordingEvents())
    planned = service.start("Research dogs as a Word document and save it in a new folder called "
                            "Pets on my desktop")
    assert [t["action"] for t in planned["tasks"]] == [
        "research_web", "generate_research_pdf", "create_folder", "save_document", "verify_research_document"]
    waiting = asyncio.run(service.execute(planned["workflow_id"]))
    assert waiting["status"] == "AWAITING_PERMISSION"
    assert Path(waiting["permission"]["path"]) == fake_home / "Desktop"
    assert not (fake_home / "Desktop" / "Pets").exists()  # nothing created before approval
    done = asyncio.run(service.authorize(planned["workflow_id"], permanent=False))
    assert done["status"] == "COMPLETED", done["error"]
    saved = Path(done["saved_path"])
    assert saved.parent == fake_home / "Desktop" / "Pets" and saved.suffix == ".docx"
    assert done["sources"][0]["url"]
