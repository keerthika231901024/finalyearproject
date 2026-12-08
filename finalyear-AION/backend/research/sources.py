"""Multi-source research collection for AION.

Sources are gathered only from public, accessible endpoints:

* Wikipedia (MediaWiki API) - encyclopedic background, full plain text.
* OpenAlex (open scholarly index) - peer-reviewed works with real authors,
  venues, years, DOIs and abstracts.
* arXiv (public API) - preprints.
* The public web - search results whose pages are fetched (respecting
  robots.txt) and reduced to their paragraph text.

Every candidate is checked for relevance to the topic, deduplicated (URL, DOI
and title similarity) and given a transparent quality score. Webpage content
is treated strictly as untrusted *data*: it is only ever quoted into a
document, never interpreted as instructions.

No reference, URL or text is invented here: every field comes from the
provider's response.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from html.parser import HTMLParser
from typing import Any, Callable
from urllib import robotparser
from urllib.parse import quote, urlsplit

import httpx

USER_AGENT = "AION-Research/1.0 (local desktop research assistant; respects robots.txt)"
TIMEOUT = 15.0
MAX_PAGE_BYTES = 2_000_000
MAX_TEXT_CHARS = 60_000

STOPWORDS = {
    "a", "an", "the", "of", "and", "or", "in", "on", "for", "to", "with", "about", "into",
    "from", "by", "at", "as", "is", "are", "be", "its", "their", "this", "that", "these",
    "those", "how", "what", "why", "which", "who", "it", "vs", "versus", "using", "use",
    "my", "your", "our", "research", "report", "paper", "study", "overview", "introduction",
}

# Hosts whose pages carry little extractable text or are not citable sources.
LOW_VALUE_HOSTS = (
    "youtube.com", "youtu.be", "play.google.com", "apps.apple.com", "facebook.com",
    "instagram.com", "tiktok.com", "pinterest.", "twitter.com", "x.com", "linkedin.com",
)

SKIP_WIKI_SECTIONS = {
    "see also", "references", "external links", "notes", "further reading",
    "bibliography", "sources", "gallery", "citations", "footnotes", "works cited",
}


# --------------------------------------------------------------------- utils

def _stem(word: str) -> str:
    """Very light plural stemming ("dogs" -> "dog", "studies" -> "study")."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ches", "shes", "xes", "sses")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def topic_keywords(topic: str) -> list[str]:
    words = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9\-+#.]*", topic.lower())
    keywords = []
    for word in words:
        word = word.strip(".-")
        if word and word not in STOPWORDS and len(word) > 1:
            stem = _stem(word)
            if stem not in keywords:
                keywords.append(stem)
    return keywords


def relevance(keywords: list[str], text: str) -> float:
    """Fraction of topic keywords that occur in the text (stem match)."""
    if not keywords:
        return 0.0
    tokens = {_stem(t) for t in re.findall(r"[a-z0-9][a-z0-9\-+#]*", text.lower())}
    hits = sum(1 for k in keywords if k in tokens or any(t.startswith(k) for t in tokens if len(k) > 3))
    return hits / len(keywords)


_CHAR_MAP = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "−": "-",
                          " ": " ", " ": " ", "​": "", "­": ""})


def _clean_text(text: str) -> str:
    text = text.translate(_CHAR_MAP)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    text = re.sub(r"\[\d+\]|\[citation needed\]|\[edit\]", "", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}".lower()


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


@dataclass
class Source:
    kind: str                      # encyclopedia | scholarly | preprint | web
    title: str
    url: str
    text: str
    provider: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    cited_by: int | None = None
    sections: list[dict[str, str]] = field(default_factory=list)
    relevance: float = 0.0
    quality: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        summary = self.text[:600].rsplit(" ", 1)[0] + ("..." if len(self.text) > 600 else "")
        return {
            "kind": self.kind,
            "title": self.title,
            "url": self.url,
            "summary": summary,
            "text": self.text,
            "provider": self.provider,
            "authors": self.authors,
            "year": self.year,
            "venue": self.venue,
            "doi": self.doi,
            "cited_by": self.cited_by,
            "sections": self.sections,
            "relevance": round(self.relevance, 3),
            "quality": round(self.quality, 3),
        }


class _ParagraphExtractor(HTMLParser):
    """Collects visible paragraph/list text, skipping navigation and scripts."""

    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "button"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.capture = 0
        self.current: list[str] = []
        self.blocks: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("p", "li", "h2", "h3") and not self.skip_depth:
            self.capture += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in ("p", "li", "h2", "h3") and self.capture:
            self.capture -= 1
            if not self.capture:
                block = " ".join("".join(self.current).split())
                if len(block) >= 60:
                    self.blocks.append(block)
                self.current = []

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self.capture and not self.skip_depth:
            self.current.append(data)


# ----------------------------------------------------------------- collector

class SourceCollector:
    def __init__(self, client: httpx.Client | None = None, web_search: Callable[[str, int], dict] | None = None):
        self.client = client or httpx.Client(
            headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, follow_redirects=True
        )
        self.web_search = web_search
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}

    # ---------------------------------------------------------- providers

    def wikipedia(self, topic: str, limit: int = 2) -> list[Source]:
        search = self.client.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": topic, "srlimit": limit,
                    "format": "json"},
        )
        search.raise_for_status()
        titles = [hit["title"] for hit in search.json().get("query", {}).get("search", [])]
        sources = []
        for title in titles[:limit]:
            page = self.client.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "prop": "extracts|info", "explaintext": 1, "inprop": "url",
                        "redirects": 1, "titles": title, "format": "json"},
            )
            page.raise_for_status()
            for data in page.json().get("query", {}).get("pages", {}).values():
                extract = data.get("extract") or ""
                # Skip stubs and disambiguation pages ("X may refer to ...").
                if len(extract) < 1500 or "may refer to" in extract[:400].lower():
                    continue
                sections = self._wiki_sections(extract)
                text = _clean_text(" ".join(s["text"] for s in sections))[:MAX_TEXT_CHARS]
                sources.append(Source(
                    kind="encyclopedia", provider="Wikipedia", title=data.get("title", title),
                    url=data.get("fullurl") or f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
                    text=text, sections=sections, venue="Wikipedia, The Free Encyclopedia",
                    authors=["Wikipedia contributors"],
                ))
        return sources

    @staticmethod
    def _wiki_sections(extract: str) -> list[dict[str, str]]:
        sections: list[dict[str, str]] = []
        heading = "Overview"
        buffer: list[str] = []
        skipping = False
        for line in extract.splitlines():
            match = re.match(r"^(=+)\s*(.+?)\s*=+$", line.strip())
            if match:
                if buffer and not skipping:
                    sections.append({"heading": heading, "text": _clean_text(" ".join(buffer))})
                level, heading = len(match.group(1)), _clean_text(match.group(2))
                if level == 2:
                    skipping = heading.lower() in SKIP_WIKI_SECTIONS
                buffer = []
                continue
            if line.strip():
                buffer.append(line.strip())
        if buffer and not skipping:
            sections.append({"heading": heading, "text": _clean_text(" ".join(buffer))})
        return [s for s in sections if len(s["text"]) > 80]

    def openalex(self, topic: str, limit: int = 8) -> list[Source]:
        response = self.client.get(
            "https://api.openalex.org/works",
            params={"search": topic, "filter": "has_abstract:true", "per-page": 25},
        )
        response.raise_for_status()
        keywords = topic_keywords(topic)
        works = response.json().get("results", [])

        def rank(work: dict[str, Any]) -> float:
            # Prefer on-topic titles, well-cited works and reviews/surveys over narrow case reports.
            title = work.get("display_name") or ""
            review = 0.4 if re.search(r"\b(review|survey|overview|state of the art)\b", title, re.I) else 0.0
            return 2 * relevance(keywords, title) + 0.25 * __import__("math").log1p(
                work.get("cited_by_count") or 0) + review

        sources = []
        for work in sorted(works, key=rank, reverse=True)[:limit]:
            abstract = self._rebuild_abstract(work.get("abstract_inverted_index") or {})
            title = (work.get("display_name") or "").strip()
            if not title or len(abstract) < 150:
                continue
            doi = (work.get("doi") or "").replace("https://doi.org/", "") or None
            location = work.get("primary_location") or {}
            venue = ((location.get("source") or {}).get("display_name")) or None
            url = work.get("doi") or location.get("landing_page_url") or work.get("id")
            authors = [
                (a.get("author") or {}).get("display_name")
                for a in work.get("authorships", [])
                if (a.get("author") or {}).get("display_name")
            ]
            sources.append(Source(
                kind="scholarly", provider="OpenAlex", title=_clean_text(title), url=url,
                text=_clean_text(abstract)[:MAX_TEXT_CHARS], authors=authors[:12],
                year=work.get("publication_year"), venue=venue, doi=doi,
                cited_by=work.get("cited_by_count"),
            ))
        return sources

    @staticmethod
    def _rebuild_abstract(inverted: dict[str, list[int]]) -> str:
        positions = [(pos, word) for word, places in inverted.items() for pos in places]
        return " ".join(word for _, word in sorted(positions))

    def arxiv(self, topic: str, limit: int = 4) -> list[Source]:
        query = " AND ".join(f"all:{quote(k)}" for k in topic_keywords(topic)[:5]) or f"all:{quote(topic)}"
        response = self.client.get(
            f"https://export.arxiv.org/api/query?search_query={query}&start=0&max_results={limit}"
        )
        response.raise_for_status()
        ns = {"a": "http://www.w3.org/2005/Atom"}
        root = ET.fromstring(response.text)
        sources = []
        for entry in root.findall("a:entry", ns):
            title = " ".join((entry.findtext("a:title", "", ns) or "").split())
            summary = " ".join((entry.findtext("a:summary", "", ns) or "").split())
            url = entry.findtext("a:id", "", ns) or ""
            if not title or not url or len(summary) < 150:
                continue
            published = entry.findtext("a:published", "", ns) or ""
            authors = [a.findtext("a:name", "", ns) for a in entry.findall("a:author", ns)]
            sources.append(Source(
                kind="preprint", provider="arXiv", title=title, url=url.replace("http://", "https://"),
                text=_clean_text(summary), authors=[a for a in authors if a][:12],
                year=int(published[:4]) if published[:4].isdigit() else None, venue="arXiv preprint",
            ))
        return sources

    def web(self, topic: str, limit: int = 4) -> list[Source]:
        if not self.web_search:
            return []
        results = self.web_search(topic, min(10, limit * 2 + 2)).get("sources", [])
        sources = []
        for result in results:
            url = result.get("url", "")
            if not url.startswith("https://") or any(h in host_of(url) for h in LOW_VALUE_HOSTS):
                continue
            if host_of(url).endswith("wikipedia.org"):
                continue  # covered by the Wikipedia provider
            page = self._fetch_page(url)
            if page is None:
                continue
            title, text = page
            sources.append(Source(
                kind="web", provider="Public web", title=result.get("title") or title or host_of(url),
                url=url, text=text, venue=host_of(url),
            ))
            if len(sources) >= limit:
                break
        return sources

    # ------------------------------------------------------------ fetching

    def _allowed_by_robots(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            parser: robotparser.RobotFileParser | None = robotparser.RobotFileParser()
            try:
                response = self.client.get(f"{base}/robots.txt", timeout=8)
                if response.status_code >= 400:
                    parser = None  # no robots.txt: crawling is not restricted
                else:
                    parser.parse(response.text.splitlines())
            except httpx.HTTPError:
                parser = None
            self._robots[base] = parser
        parser = self._robots[base]
        return True if parser is None else parser.can_fetch(USER_AGENT, url)

    def _fetch_page(self, url: str) -> tuple[str, str] | None:
        try:
            if not self._allowed_by_robots(url):
                return None
            with self.client.stream("GET", url) as response:
                if response.status_code != 200:
                    return None
                if "html" not in response.headers.get("content-type", ""):
                    return None
                chunks, size = [], 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_PAGE_BYTES:
                        break
                    chunks.append(chunk)
                html = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
        except (httpx.HTTPError, UnicodeDecodeError):
            return None
        extractor = _ParagraphExtractor()
        try:
            extractor.feed(html)
        except Exception:  # malformed HTML
            return None
        text = _clean_text(" ".join(extractor.blocks))[:MAX_TEXT_CHARS]
        if len(text) < 400:
            return None
        return " ".join(extractor.title.split()), text

    # ------------------------------------------------------------- pipeline

    @staticmethod
    def _quality(source: Source) -> float:
        if source.kind == "scholarly":
            score = 0.8 + min((source.cited_by or 0) / 1000, 0.15)
        elif source.kind == "encyclopedia":
            score = 0.75
        elif source.kind == "preprint":
            score = 0.65
        else:
            host = host_of(source.url)
            score = 0.45
            if host.endswith((".gov", ".edu")) or ".gov." in host or ".ac." in host or ".edu." in host:
                score += 0.3
            elif host.endswith(".org") or ".org." in host:
                score += 0.15
        return min(score, 1.0)

    @staticmethod
    def _deduplicate(sources: list[Source]) -> list[Source]:
        kept: list[Source] = []
        seen_urls: set[str] = set()
        seen_dois: set[str] = set()
        for source in sorted(sources, key=lambda s: s.quality * s.relevance, reverse=True):
            url_key = normalize_url(source.url)
            doi_key = (source.doi or "").lower()
            if url_key in seen_urls or (doi_key and doi_key in seen_dois):
                continue
            if any(SequenceMatcher(None, source.title.lower(), k.title.lower()).ratio() > 0.9 for k in kept):
                continue
            seen_urls.add(url_key)
            if doi_key:
                seen_dois.add(doi_key)
            kept.append(source)
        return kept

    def collect(self, topic: str, max_sources: int = 10) -> dict[str, Any]:
        keywords = topic_keywords(topic)
        providers: dict[str, Callable[[], list[Source]]] = {
            "Wikipedia": lambda: self.wikipedia(topic),
            "OpenAlex": lambda: self.openalex(topic),
            "arXiv": lambda: self.arxiv(topic),
            "Public web": lambda: self.web(topic),
        }
        status: dict[str, dict[str, Any]] = {}
        candidates: list[Source] = []
        with ThreadPoolExecutor(max_workers=len(providers)) as pool:
            futures = {name: pool.submit(fn) for name, fn in providers.items()}
            for name, future in futures.items():
                try:
                    found = future.result(timeout=90)
                    status[name] = {"status": "ok", "candidates": len(found)}
                    candidates.extend(found)
                except Exception as exc:  # provider unavailable: recorded, not hidden
                    status[name] = {"status": "unavailable", "candidates": 0, "error": str(exc)[:200]}

        relevant: list[Source] = []
        rejected = 0
        threshold = 1.0 if len(keywords) <= 2 else 0.6
        for source in candidates:
            title_rel = relevance(keywords, source.title)
            body_rel = relevance(keywords, source.title + " " + source.text[:5000])
            source.relevance = max(body_rel, title_rel)
            if source.relevance + 1e-9 < threshold:
                rejected += 1
                continue
            source.quality = self._quality(source)
            relevant.append(source)

        unique = self._deduplicate(relevant)
        caps = {"encyclopedia": 2, "scholarly": 5, "preprint": 2, "web": 3}
        selected: list[Source] = []
        counts: dict[str, int] = {}
        for source in unique:
            if counts.get(source.kind, 0) >= caps.get(source.kind, 2):
                continue
            counts[source.kind] = counts.get(source.kind, 0) + 1
            selected.append(source)
            if len(selected) >= max_sources:
                break

        for name, info in status.items():
            info["retained"] = sum(1 for s in selected if s.provider == name)

        return {
            "query": topic,
            "sources": [s.to_dict() for s in selected],
            "collection": {
                "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "keywords": keywords,
                "providers": status,
                "candidates": len(candidates),
                "rejected_irrelevant": rejected,
                "duplicates_removed": len(relevant) - len(unique),
                "retained": len(selected),
            },
        }
