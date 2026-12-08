"""DocumentAgent: understands documents stored on the user's computer, offline.

* ``summarize_document`` - extractive summary: the most informative sentences,
  quoted verbatim from the document (with page numbers for PDFs), plus key
  terms and reading statistics. Nothing is paraphrased or invented.
* ``ask_document`` - answers a question by retrieving the passages of the
  document that best match it, each with its page/position, so the user can
  check the answer against the source.
* ``compare_documents`` - topical similarity of two documents, shared and
  distinctive key terms.

Supported: PDF (pypdf), Word .docx (python-docx) and plain-text formats.
Document text is treated as data only; it is never executed or followed.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from backend.agents.base_agent import BaseAgent
from backend.automation.path_validator import PathValidator
from backend.research.sources import _stem
from backend.research.synthesis import GENERIC_WORDS

TEXT_SUFFIXES = {".txt", ".md", ".csv", ".log", ".json", ".xml", ".html", ".htm", ".py", ".js", ".ts",
                 ".java", ".c", ".cpp", ".cs", ".rst", ".tex", ".ini", ".yaml", ".yml"}
MAX_BYTES = 25 * 1024 * 1024
MAX_PDF_PAGES = 300
MAX_CHARS = 1_500_000
_SPLIT = re.compile(r"(?<=[.!?])[\"')\]]?\s+(?=[A-Z0-9\"'(\[])")
_EXTRA_STOP = {"also", "however", "therefore", "thus", "may", "can", "could", "would", "should", "one",
               "two", "use", "used", "using", "based", "within", "without", "page", "figure", "table"}


def _terms(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z][a-z\-]{2,}", text.lower())
            if t not in GENERIC_WORDS and t not in _EXTRA_STOP]


class _Doc:
    def __init__(self, path: Path, pages: list[str], headings: list[str]) -> None:
        self.path = path
        self.pages = pages
        self.headings = headings
        self.sentences: list[dict[str, Any]] = []
        for page_no, page in enumerate(pages, start=1):
            text = " ".join(page.split())
            for raw in _SPLIT.split(text):
                sentence = raw.strip()
                words = sentence.split()
                if 6 <= len(words) <= 90 and any(c.isalpha() for c in sentence):
                    self.sentences.append({"text": sentence, "page": page_no})
        self.word_count = sum(len(p.split()) for p in pages)


def load_document(path: str) -> _Doc:
    resolved = PathValidator.validate_read_path(path)
    if not resolved.is_file():
        raise ValueError(f"File not found: {path}")
    if resolved.stat().st_size > MAX_BYTES:
        raise ValueError("The document is larger than 25 MB")
    suffix = resolved.suffix.lower()
    headings: list[str] = []
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(resolved))
        if reader.is_encrypted:
            raise ValueError("The PDF is password-protected")
        pages = [(page.extract_text() or "") for page in reader.pages[:MAX_PDF_PAGES]]
        if not "".join(pages).strip():
            raise ValueError("No selectable text in this PDF (it may be a scanned image)")
    elif suffix == ".docx":
        import docx

        document = docx.Document(str(resolved))
        paragraphs = []
        for para in document.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            if para.style is not None and para.style.name.lower().startswith(("heading", "title")):
                headings.append(text)
            paragraphs.append(text if text[-1:] in ".!?:" else text + ".")
        pages = ["\n".join(paragraphs)]
    elif suffix in TEXT_SUFFIXES:
        pages = [resolved.read_text(encoding="utf-8", errors="replace")[:MAX_CHARS]]
    else:
        raise ValueError(f"Unsupported document type '{suffix}'. Use PDF, DOCX or a text file.")
    return _Doc(resolved, pages, headings)


def _frequencies(doc: _Doc) -> Counter:
    counts: Counter = Counter()
    for sentence in doc.sentences:
        counts.update(set(_terms(sentence["text"])))
    return counts


def keywords(doc: _Doc, limit: int = 12) -> list[str]:
    counts: Counter = Counter()
    for page in doc.pages:
        counts.update(_terms(page))
    return [w for w, c in counts.most_common(limit * 2) if c >= 2][:limit]


class DocumentAgent(BaseAgent):
    name = "DocumentAgent"

    def summarize_document(self, path: str, max_sentences: int = 7) -> dict[str, Any]:
        doc = load_document(path)
        n = max(3, min(int(max_sentences or 7), 15))
        freq = _frequencies(doc)
        top = max(freq.values()) if freq else 1
        total = max(len(doc.sentences), 1)
        scored = []
        for index, sentence in enumerate(doc.sentences):
            terms = _terms(sentence["text"])
            if len(terms) < 3:
                continue
            score = sum(freq[t] / top for t in set(terms)) / math.sqrt(len(set(terms)))
            position = index / total
            if position < 0.1:
                score *= 1.25
            elif position > 0.9:
                score *= 1.1
            if re.search(r"\d+\s*%|\bresults?\b|\bconclu|\bpropos|\baim\b|\bpurpose\b", sentence["text"], re.I):
                score *= 1.1
            scored.append((score, index))
        chosen: list[int] = []
        seen_terms: list[set[str]] = []
        for score, index in sorted(scored, reverse=True):
            terms = set(_terms(doc.sentences[index]["text"]))
            if any(len(terms & s) / max(len(terms | s), 1) > 0.5 for s in seen_terms):
                continue  # near-duplicate of an already chosen sentence
            chosen.append(index)
            seen_terms.append(terms)
            if len(chosen) >= n:
                break
        summary = [{"text": doc.sentences[i]["text"], "page": doc.sentences[i]["page"]}
                   for i in sorted(chosen)]
        return {
            "action": "summarize_document",
            "status": "COMPLETED" if summary else "FAILED",
            "path": str(doc.path),
            "message": f"Summarised {doc.path.name}: {len(summary)} key sentence(s), quoted from the document."
                       if summary else "Could not find enough readable sentences to summarise.",
            "summary": summary,
            "keywords": keywords(doc),
            "headings": doc.headings[:20],
            "stats": {"pages": len(doc.pages), "words": doc.word_count, "sentences": len(doc.sentences),
                      "reading_minutes": max(1, round(doc.word_count / 230))},
            "method": "extractive (sentences are quoted verbatim; no text is generated)",
            "error": None if summary else "Not enough readable text",
        }

    def ask_document(self, path: str, question: str, max_passages: int = 3) -> dict[str, Any]:
        doc = load_document(path)
        q_terms = set(_terms(question))
        if not q_terms:
            raise ValueError("The question has no meaningful words to search for")
        freq = _frequencies(doc)
        total = max(len(doc.sentences), 1)
        idf = {t: math.log((total + 1) / (freq.get(t, 0) + 1)) + 1 for t in q_terms}
        scored = []
        for index, sentence in enumerate(doc.sentences):
            terms = set(_terms(sentence["text"]))
            overlap = q_terms & terms
            if not overlap:
                continue
            score = sum(idf[t] for t in overlap) / math.sqrt(len(terms) + 1)
            scored.append((score, index, sorted(overlap)))
        scored.sort(reverse=True)
        passages = []
        used: set[int] = set()
        for score, index, matched in scored[: max(1, min(int(max_passages or 3), 8))]:
            window = [i for i in (index - 1, index, index + 1) if 0 <= i < len(doc.sentences) and i not in used]
            used.update(window)
            passages.append({
                "text": " ".join(doc.sentences[i]["text"] for i in window),
                "page": doc.sentences[index]["page"],
                "matched_terms": matched,
                "score": round(score, 3),
            })
        coverage = len({t for p in passages for t in p["matched_terms"]}) / len(q_terms)
        return {
            "action": "ask_document",
            "status": "COMPLETED",
            "path": str(doc.path),
            "question": question,
            "message": (f"Found {len(passages)} passage(s) in {doc.path.name} that address the question."
                        if passages else f"{doc.path.name} does not appear to discuss this."),
            "passages": passages,
            "coverage": round(coverage, 2),
            "method": "retrieval: passages are quoted from the document; AION does not write the answer",
        }

    def compare_documents(self, path_a: str, path_b: str) -> dict[str, Any]:
        a, b = load_document(path_a), load_document(path_b)
        ca: Counter = Counter()
        cb: Counter = Counter()
        for page in a.pages:
            ca.update(_terms(page))
        for page in b.pages:
            cb.update(_terms(page))
        common = set(ca) & set(cb)
        dot = sum(ca[t] * cb[t] for t in common)
        norm = math.sqrt(sum(v * v for v in ca.values())) * math.sqrt(sum(v * v for v in cb.values()))
        similarity = dot / norm if norm else 0.0
        shared = sorted(common, key=lambda t: -(ca[t] + cb[t]))[:15]
        only_a = [t for t, _ in ca.most_common(60) if t not in cb][:10]
        only_b = [t for t, _ in cb.most_common(60) if t not in ca][:10]
        label = "very similar" if similarity > 0.8 else "related" if similarity > 0.5 else (
            "loosely related" if similarity > 0.25 else "different topics")
        return {
            "action": "compare_documents",
            "status": "COMPLETED",
            "path": str(a.path),
            "message": f"{a.path.name} and {b.path.name} are {label} (similarity {similarity:.0%}).",
            "similarity": round(similarity, 3),
            "shared_terms": shared,
            "distinctive_a": only_a,
            "distinctive_b": only_b,
            "documents": [
                {"path": str(a.path), "words": a.word_count, "pages": len(a.pages)},
                {"path": str(b.path), "words": b.word_count, "pages": len(b.pages)},
            ],
        }

    EXECUTABLE_ACTIONS = frozenset({"summarize_document", "ask_document", "compare_documents"})

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
