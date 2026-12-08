from __future__ import annotations

import base64
import binascii
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, quote_plus, urlsplit

import httpx
from playwright.sync_api import sync_playwright

from backend.agents.base_agent import BaseAgent


class _BingResultsParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._result: dict[str, str] | None = None
        self._in_heading = False
        self._in_link = False
        self._in_summary = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "li" and "b_algo" in classes:
            self._result = {"title": "", "url": "", "summary": ""}
        if self._result is None:
            return
        if tag == "h2":
            self._in_heading = True
        elif tag == "a" and self._in_heading and not self._result["url"]:
            self._in_link = True
            self._result["url"] = attributes.get("href") or ""
        elif tag == "p" and not self._in_heading:
            self._in_summary = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "h2":
            self._in_heading = False
            self._in_link = False
        elif tag == "a":
            self._in_link = False
        elif tag == "p":
            self._in_summary = False
        elif tag == "li" and self._result is not None:
            title = " ".join(self._result["title"].split())
            url = self._result["url"]
            summary = " ".join(self._result["summary"].split())
            if title and url:
                self.results.append({"title": title, "url": url, "summary": summary})
            self._result = None
            self._in_heading = False
            self._in_link = False
            self._in_summary = False

    def handle_data(self, data: str) -> None:
        if self._result is None:
            return
        if self._in_heading:
            self._result["title"] += data
        elif self._in_summary:
            self._result["summary"] += data


class BrowserAgent(BaseAgent):
    name = "BrowserAgent"

    def open_url(self, url: str) -> dict[str, Any]:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            title = page.title()
            browser.close()
        return {"url": url, "title": title}

    def search_web(self, query: str, engine: str = "https://duckduckgo.com/?q=") -> dict[str, Any]:
        url = f"{engine}{quote_plus(query)}"
        return self.open_url(url)

    def research_web(self, query: str, max_results: int = 6) -> dict[str, Any]:
        """Collect public search-result excerpts and source URLs without opening result pages."""
        if not query.strip():
            raise ValueError("Research query cannot be empty")
        if len(query) > 500:
            raise ValueError("Research query cannot exceed 500 characters")
        if not 1 <= max_results <= 10:
            raise ValueError("max_results must be between 1 and 10")

        search_url = f"https://www.bing.com/search?q={quote_plus(query)}"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
            )
        }
        try:
            response = httpx.get(search_url, headers=headers, timeout=20, follow_redirects=True)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Public web search request failed: {exc}") from exc

        parser = _BingResultsParser()
        parser.feed(response.text)
        sources: list[dict[str, str]] = []
        for result in parser.results:
            result_url = result["url"]
            parsed = urlsplit(result_url)
            if parsed.hostname and parsed.hostname.endswith("bing.com"):
                encoded_target = parse_qs(parsed.query).get("u", [""])[0]
                if encoded_target.startswith("a1"):
                    try:
                        encoded_target = encoded_target[2:]
                        encoded_target += "=" * (-len(encoded_target) % 4)
                        result_url = base64.urlsafe_b64decode(encoded_target).decode("utf-8")
                    except (ValueError, UnicodeDecodeError, binascii.Error):
                        continue

            parsed_url = urlsplit(result_url)
            if parsed_url.scheme != "https" or not parsed_url.hostname:
                continue

            sources.append(
                {
                    "title": result["title"][:300],
                    "url": result_url[:2000],
                    "summary": result["summary"][:3000] or "No search-result excerpt was provided.",
                }
            )
            if len(sources) >= max_results:
                break

        if not sources:
            raise RuntimeError(
                "The search provider returned no usable results. It may be temporarily "
                "blocking automated queries; please retry later."
            )
        return {"query": query, "sources": sources}

    def collect_research_sources(self, query: str, max_results: int = 10) -> dict[str, Any]:
        """Collect relevant, deduplicated sources from Wikipedia, OpenAlex, arXiv and the web.

        Page content is treated as untrusted data: it is only quoted into
        documents and never interpreted as instructions.
        """
        from backend.research.sources import SourceCollector

        if not query.strip() or len(query) > 500:
            raise ValueError("Research query must be 1-500 characters")
        result = SourceCollector(web_search=self.research_web).collect(query, max_sources=max_results)
        if not result["sources"]:
            raise RuntimeError("No relevant public sources were found for this topic. "
                               "Try a more specific or differently worded topic.")
        return result

    def download_file(self, url: str, download_dir: str) -> dict[str, Any]:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            browser.close()
        return {"status": "opened", "url": url, "download_dir": download_dir}

    EXECUTABLE_ACTIONS = frozenset({"open_url", "search_web", "research_web",
                                    "collect_research_sources", "download_file"})

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
