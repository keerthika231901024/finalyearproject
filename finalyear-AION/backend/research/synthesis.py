"""Evidence-based research paper synthesis (extractive).

Builds an IEEE-style paper structure from collected sources:

    Abstract, Index Terms, I. Introduction, II. Methodology,
    III. Related Work, IV. Key Themes, V. Discussion, VI. Conclusion,
    References (IEEE style, numbered by first citation).

Honesty rules enforced here:
* Every sentence taken from a source is kept (lightly normalised) and carries
  a citation to that exact source. Nothing is paraphrased into new claims.
* Connective text written by AION (introductions to sections, the
  methodology description, the conclusion) carries *no* citation and the
  Methodology section states this rule, so readers can tell evidence from
  synthesis.
* References are built only from provider metadata; uncited sources are not
  listed.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime
from typing import Any

from backend.research.sources import STOPWORDS, _stem, host_of, relevance, topic_keywords

GENERIC_WORDS = STOPWORDS | {
    "also", "however", "may", "might", "can", "could", "would", "should", "one", "two", "three",
    "many", "much", "more", "most", "such", "some", "other", "others", "than", "then", "there",
    "been", "being", "were", "was", "has", "have", "had", "not", "but", "they", "them", "which",
    "while", "where", "when", "after", "before", "during", "between", "both", "each", "very",
    "including", "include", "includes", "used", "first", "new", "well", "known", "within", "over",
    "under", "only", "even", "often", "through", "however", "et", "al", "eg", "ie", "per", "via",
    "will", "into", "upon", "among", "since", "found", "based", "number", "different", "however",
    "abstract", "results", "result", "paper", "article", "present", "proposed", "approach",
    "method", "methods", "work", "show", "shown", "shows", "year", "years", "time", "made",
}

# Words that describe papers rather than the topic ("literature review", "wide range").
_META_WORDS = {
    "literature", "review", "reviews", "survey", "surveys", "systematic", "study", "studies",
    "research", "researchers", "paper", "papers", "article", "articles", "future", "recent",
    "wide", "range", "various", "large", "high", "level", "key", "important", "significant",
    "field", "fields", "area", "areas", "aims", "aim", "author", "authors", "potential",
    "provide", "provides", "discuss", "discussed", "domain", "domains", "current", "existing",
}

_SENTENCE_SPLIT =re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(“])")
_NOISE = re.compile(
    r"https?://|www\.|click|cookie|subscribe|sign up|log in|login|all rights reserved|©|"
    r"javascript|newsletter|advertis|privacy policy|terms of use|read more",
    re.IGNORECASE,
)
_CUES = re.compile(
    r"\b(however|challenge|challenges|limitation|limitations|risk|risks|concern|concerns|"
    r"controvers\w*|debate|future|remain\w*|lack\w*|need\w*|although|despite|issue|issues|"
    r"gap|gaps|open question)\b",
    re.IGNORECASE,
)


def _tokens(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z][a-z\-]{2,}", text.lower()) if t not in GENERIC_WORDS]


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"^\s*(abstract|summary)\s*[:.\-]?\s*", "", text, flags=re.IGNORECASE)
    out = []
    for raw in _SENTENCE_SPLIT.split(text):
        sentence = " ".join(raw.split())
        if not 50 <= len(sentence) <= 420 or sentence[-1] not in ".!?":
            continue
        if len(sentence.split()) < 7 or _NOISE.search(sentence):
            continue
        letters = [c for c in sentence if c.isalpha()]
        if not letters or sum(c.isupper() for c in letters) / len(letters) > 0.3:
            continue
        out.append(sentence)
    return out


_SMALL_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to",
                "vs", "via", "with", "from", "into"}


def headline_case(text: str) -> str:
    """Title case that keeps short function words lower-case and acronyms intact."""
    words = text.split()
    out = []
    for i, word in enumerate(words):
        if word.isupper() and len(word) > 1:
            out.append(word)
        elif i > 0 and word.lower() in _SMALL_WORDS:
            out.append(word.lower())
        else:
            out.append(word[:1].upper() + word[1:])
    return " ".join(out)


def _initials(name: str) -> str:
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    if len(parts) <= 1:
        return name.strip()
    initials = " ".join(f"{p[0]}." for p in parts[:-1] if p[0].isalpha())
    return f"{initials} {parts[-1]}".strip()


def ieee_authors(authors: list[str]) -> str:
    names = [_initials(a) for a in authors if a]
    if not names:
        return ""
    if len(names) > 6:
        return f"{names[0]} et al."
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + (", and " if len(names) > 2 else " and ") + names[-1]


def short_authors(authors: list[str]) -> str:
    surnames = [a.split()[-1] for a in authors if a and a.split()]
    if not surnames:
        return "The authors"
    if len(surnames) == 1:
        return surnames[0]
    if len(surnames) == 2:
        return f"{surnames[0]} and {surnames[1]}"
    return f"{surnames[0]} et al."


class PaperBuilder:
    def __init__(self, topic: str, sources: list[dict[str, Any]], title: str | None = None,
                 collection: dict[str, Any] | None = None, comparison: list[str] | None = None) -> None:
        self.topic = topic.strip()
        self.comparison = [c.strip() for c in (comparison or []) if c and c.strip()][:3]
        self.first_quote: dict[int, str] = {}
        self.sources = [s for s in sources if (s.get("text") or s.get("summary"))]
        self.title = (title or "").strip() or f"{headline_case(self.topic)}: An Evidence-Based Review"
        self.collection = collection or {}
        self.keywords = topic_keywords(self.topic)
        self.used: list[set[str]] = []
        self.cite_order: list[int] = []
        self.date = datetime.now()
        self._sentences = self._index_sentences()
        self.terms = self._corpus_terms()
        self.core = self._core_keyword()

    # ------------------------------------------------------------ indexing

    def _source_text(self, source: dict[str, Any]) -> str:
        return source.get("text") or source.get("summary") or ""

    def _index_sentences(self) -> list[dict[str, Any]]:
        indexed = []
        for idx, source in enumerate(self.sources):
            sentences = split_sentences(self._source_text(source))
            if not sentences:
                # Very short sources (e.g. a search snippet): keep the excerpt itself.
                excerpt = " ".join(self._source_text(source).split())
                if len(excerpt) >= 20 and not _NOISE.search(excerpt):
                    sentences = [excerpt if excerpt[-1] in ".!?" else excerpt + "."]
            total = max(len(sentences), 1)
            for pos, sentence in enumerate(sentences):
                indexed.append({"source": idx, "text": sentence, "pos": pos / total,
                                "tokens": set(_tokens(sentence))})
        return indexed

    def _corpus_terms(self) -> dict[str, float]:
        df: Counter[str] = Counter()
        tf: Counter[str] = Counter()
        for source in self.sources:
            tokens = _tokens(self._source_text(source)[:20000])
            tf.update(tokens)
            df.update(set(tokens))
        min_df = 2 if len(self.sources) >= 3 else 1
        scores = {t: df[t] * math.log1p(tf[t]) for t in tf if df[t] >= min_df and len(t) > 3}
        top = max(scores.values(), default=1.0)
        return {t: s / top for t, s in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:60]}

    @staticmethod
    def _numbers(text: str) -> int:
        return len(re.findall(r"\d+(?:[.,]\d+)?%?", text))

    def _core_keyword(self) -> str | None:
        """The most specific topic word: the rarest keyword across the evidence sentences
        (e.g. "cybersecurity" in "artificial intelligence in cybersecurity")."""
        counts = {k: sum(1 for s in self._sentences if self._has_keyword(s["text"], k)) for k in self.keywords}
        present = {k: n for k, n in counts.items() if n > 0}
        if len(present) < 2:
            return None
        return min(present, key=present.get)

    @staticmethod
    def _has_keyword(text: str, keyword: str) -> bool:
        lowered = text.lower()
        if len(keyword) >= 6:  # "cybersecurity" also matches "cyber security"
            return keyword[:5] in lowered
        return keyword in {_stem(t) for t in re.findall(r"[a-z0-9]+", lowered)}

    def _on_topic(self, item: dict[str, Any]) -> bool:
        if self.core:
            return self._has_keyword(item["text"], self.core)
        return not self.keywords or any(k in item["tokens"] for k in self.keywords)

    def _phrases(self) -> list[str]:
        """Two-word phrases that occur in at least two sources (excluding the topic itself)."""
        df: Counter[str] = Counter()
        tf: Counter[str] = Counter()
        for source in self.sources:
            words = re.findall(r"[a-z][a-z\-]{2,}", self._source_text(source)[:20000].lower())
            grams = [f"{a} {b}" for a, b in zip(words, words[1:])
                     if a not in GENERIC_WORDS and b not in GENERIC_WORDS]
            tf.update(grams)
            df.update(set(grams))
        phrases = []
        for gram, count in sorted(tf.items(), key=lambda kv: df[kv[0]] * math.log1p(kv[1]), reverse=True):
            stems = {_stem(w) for w in gram.split()}
            if any(w in _META_WORDS for w in gram.split()):
                continue
            if df[gram] < 2 or count < 2 or stems <= set(self.keywords):
                continue
            if any(gram in p or p in gram for p in phrases):
                continue
            phrases.append(gram)
            if len(phrases) >= 12:
                break
        return phrases

    def _score(self, item: dict[str, Any]) -> float:
        tokens = item["tokens"]
        kw = sum(1 for k in self.keywords if k in tokens) / max(len(self.keywords), 1)
        term = sum(self.terms.get(t, 0.0) for t in tokens) / (len(tokens) ** 0.5 or 1)
        quality = self.sources[item["source"]].get("quality") or 0.5
        stats_penalty = 0.15 * max(self._numbers(item["text"]) - 2, 0)
        return 2.0 * kw + term + quality + 0.3 * (1 - item["pos"]) - stats_penalty

    def _general(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Statements suitable for an abstract or discussion: few statistics."""
        return [i for i in items if self._numbers(i["text"]) <= 1]

    def _is_duplicate(self, tokens: set[str]) -> bool:
        for used in self.used:
            union = tokens | used
            if union and len(tokens & used) / len(union) > 0.5:
                return True
        return False

    def _take(self, candidates: list[dict[str, Any]], limit: int, require_keyword: bool = False
              ) -> list[dict[str, Any]]:
        chosen = []
        for item in sorted(candidates, key=self._score, reverse=True):
            if require_keyword and not self._on_topic(item):
                continue
            if self._is_duplicate(item["tokens"]):
                continue
            self.used.append(item["tokens"])
            chosen.append(item)
            if len(chosen) >= limit:
                break
        return chosen

    # ------------------------------------------------------------ segments

    def _cite(self, source_idx: int) -> int:
        if source_idx not in self.cite_order:
            self.cite_order.append(source_idx)
        return source_idx

    def _evidence(self, item: dict[str, Any]) -> dict[str, Any]:
        self.first_quote.setdefault(item["source"], item["text"])
        return {"text": item["text"], "cite": [self._cite(item["source"])], "kind": "source"}

    @staticmethod
    def _aion(text: str) -> dict[str, Any]:
        return {"text": text, "cite": [], "kind": "aion"}

    def _by_kind(self, *kinds: str) -> list[int]:
        return [i for i, s in enumerate(self.sources) if s.get("kind", "web") in kinds]

    # ------------------------------------------------------------ sections

    def _introduction(self) -> list[list[dict]]:
        paragraph: list[dict] = []
        for idx in self._by_kind("encyclopedia")[:1]:
            lead = [s for s in self._sentences if s["source"] == idx and s["pos"] < 0.08]
            for item in lead[:3]:
                if not self._is_duplicate(item["tokens"]):
                    self.used.append(item["tokens"])
                    paragraph.append(self._evidence(item))
        others = [s for s in self._sentences if self.sources[s["source"]].get("kind") != "encyclopedia"]
        paragraph += [self._evidence(i) for i in self._take(others, 3 - min(len(paragraph), 2),
                                                             require_keyword=True)]
        if not paragraph:
            paragraph = [self._evidence(i) for i in self._take(self._sentences, 3)]
        return [paragraph]

    def _related_work(self) -> list[list[dict]]:
        paragraphs = []
        scholarly = sorted(self._by_kind("scholarly", "preprint"),
                           key=lambda i: (self.sources[i].get("year") or 0), reverse=True)
        for idx in scholarly:
            source = self.sources[idx]
            year = f" ({source['year']})" if source.get("year") else ""
            lead = self._aion(f"{short_authors(source.get('authors') or [])}{year} examined "
                              f"“{source['title'].rstrip('.')}.”")
            lead["cite"] = [self._cite(idx)]
            own = [s for s in self._sentences if s["source"] == idx]
            paragraphs.append([lead] + [self._evidence(i) for i in self._take(own, 2)])
        return paragraphs

    def _comparative(self) -> list[dict[str, Any]]:
        """One subsection per compared subject plus their common ground (comparison papers)."""
        if len(self.comparison) < 2:
            return []
        subject_keys = {c: topic_keywords(c) for c in self.comparison}
        pool = self._general(self._sentences)
        subsections = []
        for subject, keys in subject_keys.items():
            others = [k for c, ks in subject_keys.items() if c != subject for k in ks if k not in keys]
            own = [i for i in pool if relevance(keys, i["text"]) > 0 and not
                   (others and relevance(others, i["text"]) > 0)]
            chosen = self._take(own, 3)
            if chosen:
                lead = self._aion(f"The retrieved sources describe {subject} as follows.")
                subsections.append({"heading": headline_case(subject),
                                    "paragraphs": [[lead] + [self._evidence(i) for i in chosen]]})
        all_keys = list(subject_keys.values())
        both = [i for i in pool if all(relevance(ks, i["text"]) > 0 for ks in all_keys)]
        shared = self._take(both, 3)
        if shared:
            lead = self._aion("Several sources discuss the subjects together; their statements are "
                              "summarized here.")
            subsections.append({"heading": "Direct Comparisons", "paragraphs": [[lead] + [self._evidence(i) for i in shared]]})
        return subsections

    def _themes(self) -> list[dict[str, Any]]:
        subsections = []
        encyclopedic = self._by_kind("encyclopedia")
        if encyclopedic:
            source = self.sources[encyclopedic[0]]
            candidates = []
            sections = [sec for sec in (source.get("sections") or []) if sec["heading"].lower() != "overview"]
            # Distinguishing keywords: those that appear in fewer than half of the
            # article's sections (e.g. "cybersecurity" in a broad AI article).
            # A theme must contain all of them, so it is about the topic itself.
            presence = {k: sum(1 for sec in sections if relevance([k], sec["heading"] + " " + sec["text"]) > 0)
                        for k in self.keywords}
            distinguishing = [k for k, n in presence.items() if sections and n < len(sections) / 2]
            for section in sections:
                body = section["heading"] + " " + section["text"][:6000]
                if distinguishing and relevance(distinguishing, body) < 1.0:
                    continue
                on_topic = relevance(self.keywords, body)
                tokens = set(_tokens(section["text"][:4000]))
                weight = sum(self.terms.get(t, 0) for t in tokens) / (len(tokens) ** 0.5 or 1)
                candidates.append((weight + on_topic, section))
            if len(candidates) < 2:
                candidates = []
            for _, section in sorted(candidates, key=lambda c: c[0], reverse=True)[:4]:
                items = [{"source": encyclopedic[0], "text": s, "pos": 0.5, "tokens": set(_tokens(s))}
                         for s in split_sentences(section["text"])]
                chosen = self._take(items, 3, require_keyword=bool(self.core))
                heading_tokens = set(_tokens(section["heading"]))
                support = [s for s in self._sentences if s["source"] != encyclopedic[0]
                           and heading_tokens and heading_tokens <= s["tokens"]]
                chosen += self._take(support, 1)
                if chosen:
                    subsections.append({"heading": section["heading"],
                                        "paragraphs": [[self._evidence(i) for i in chosen]]})
        if not subsections:
            # Themes from recurring multi-word phrases shared by several sources.
            for phrase in self._phrases()[:6]:
                items = [s for s in self._sentences if phrase in s["text"].lower() and self._on_topic(s)]
                chosen = self._take(items, 3)
                if len(chosen) >= 2:
                    subsections.append({"heading": phrase.title(),
                                        "paragraphs": [[self._evidence(i) for i in chosen]]})
                if len(subsections) >= 4:
                    break
        if not subsections:
            for term in [t for t in self.terms if t not in self.keywords][:4]:
                items = [s for s in self._sentences if term in s["tokens"]
                         and any(k in s["tokens"] for k in self.keywords)]
                chosen = self._take(items, 3)
                if chosen:
                    subsections.append({"heading": term.replace("-", " ").title(),
                                        "paragraphs": [[self._evidence(i) for i in chosen]]})
        return subsections

    def _discussion(self) -> list[list[dict]]:
        cue = self._general([s for s in self._sentences if _CUES.search(s["text"])])
        evidence = [self._evidence(i) for i in self._take(cue, 4, require_keyword=False)]
        years = [s.get("year") for s in self.sources if s.get("year")]
        kinds = Counter(s.get("kind", "web") for s in self.sources)
        span = (f" Publication years of the scholarly sources range from {min(years)} to {max(years)}."
                if years else "")
        opening = self._aion(
            f"The evidence base for this review combines {kinds.get('scholarly', 0)} peer-reviewed "
            f"publication(s), {kinds.get('preprint', 0)} preprint(s), {kinds.get('encyclopedia', 0)} "
            f"encyclopedic article(s) and {kinds.get('web', 0)} web page(s).{span} The following "
            "statements from the sources point to open issues, limitations and directions for future work."
        )
        return [[opening] + evidence] if evidence else [[opening]]

    def _methodology(self) -> list[list[dict]]:
        c = self.collection
        providers = c.get("providers", {})
        ok = [f"{name} ({info.get('candidates', 0)} candidates)" for name, info in providers.items()
              if info.get("status") == "ok"]
        down = [name for name, info in providers.items() if info.get("status") != "ok"]
        retrieved = c.get("retrieved_at", self.date.isoformat(timespec="seconds"))
        p1 = (f"Sources were retrieved automatically by AION on {retrieved[:10]} using the search query "
              f"“{self.topic}.” The following public providers were queried: "
              f"{', '.join(ok) if ok else 'the configured providers'}.")
        if down:
            p1 += f" The following providers were unavailable and contributed no sources: {', '.join(down)}."
        p2 = (f"Of {c.get('candidates', len(self.sources))} candidate sources, "
              f"{c.get('rejected_irrelevant', 0)} were rejected because they did not mention the topic "
              f"keywords ({', '.join(c.get('keywords', self.keywords))}), "
              f"{c.get('duplicates_removed', 0)} duplicate(s) were removed by URL, DOI and title similarity, "
              f"and {len(self.sources)} were retained after ranking by relevance and source type "
              "(peer-reviewed work and encyclopedic references are ranked above general web pages). "
              "Web pages were fetched only where robots.txt permits automated access.")
        p3 = ("Sentences followed by a bracketed reference number are extracted from the cited source "
              "and are not paraphrased. Sentences without a reference number are connective text written "
              "by AION. No findings, quotations or references were generated by a language model. This "
              "document is an automatically compiled literature summary; readers should consult the "
              "original sources before relying on any statement.")
        return [[self._aion(p1)], [self._aion(p2)], [self._aion(p3)]]

    @staticmethod
    def _join(items: list[str]) -> str:
        if len(items) <= 1:
            return "".join(items)
        return ", ".join(items[:-1]) + " and " + items[-1]

    # --------------------------------------------------------------- build

    def build(self) -> dict[str, Any]:
        if not self.sources:
            raise ValueError("At least one source with text is required to write a paper")

        introduction = self._introduction()
        comparative = self._comparative()
        themes = self._themes()  # before related work so themes get first pick of evidence
        related = self._related_work()
        discussion = self._discussion()

        # Opening statements of sources make the most representative abstract sentences.
        openings = [i for i in self._general(self._sentences) if i["pos"] < 0.34]
        abstract_items = self._take(openings or self._general(self._sentences), 2, require_keyword=True)
        n = len(self.sources)
        abstract = [self._aion(
            f"This paper presents an evidence-based review of {self.topic}, compiled by AION from {n} "
            f"public source{'s' if n != 1 else ''} retrieved on {self.date.strftime('%B %d, %Y')}."
        )] + [self._evidence(i) for i in abstract_items]
        theme_names = [t["heading"] for t in themes]
        if theme_names:
            joined = self._join(theme_names)
            abstract.append(self._aion(f"The review covers {joined.lower()}, summarizes related scholarly "
                                       "work and highlights open issues reported in the literature."))

        sections: list[dict[str, Any]] = []
        sections.append({"heading": "Introduction", "paragraphs": introduction})
        sections.append({"heading": "Methodology", "paragraphs": self._methodology()})
        if related:
            sections.append({"heading": "Related Work", "paragraphs": related})
        if themes:
            sections.append({"heading": "Key Themes", "paragraphs": [], "subsections": themes})
        if comparative:
            intro = self._aion(f"This section contrasts {self._join(self.comparison)} using statements "
                               "drawn from the retrieved sources. Each statement is attributed to its source.")
            sections.append({"heading": "Comparative Analysis", "paragraphs": [[intro]],
                             "subsections": comparative})
        sections.append({"heading": "Discussion", "paragraphs": discussion})

        names = [s["heading"] for s in sections]
        roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]
        outline = "; ".join(f"Section {roman[i + 1]} presents the {h.lower()}" for i, h in
                            enumerate(names[1:])) + f"; and Section {roman[len(names)]} concludes."
        introduction[0].append(self._aion(f"The remainder of this paper is organized as follows: {outline}"))

        conclusion = [self._aion(
            f"This paper reviewed {self.topic} using {n} retrieved source{'s' if n != 1 else ''}"
            + (f", organized around {self._join([t.lower() for t in theme_names])}" if theme_names else "")
            + ". The cited statements provide an initial, verifiable overview of the topic rather than "
            "a complete systematic review. Further work should examine the full texts of the referenced "
            "publications, include additional databases and assess the quality of individual studies."
        )]
        sections.append({"heading": "Conclusion", "paragraphs": [conclusion]})

        # Number references by first citation (IEEE convention) and remap.
        numbering = {src: i + 1 for i, src in enumerate(self.cite_order)}

        def remap(paragraphs: list[list[dict]]) -> None:
            for paragraph in paragraphs:
                for seg in paragraph:
                    seg["cite"] = [numbering[c] for c in seg["cite"] if c in numbering]

        remap([abstract])
        for section in sections:
            remap(section.get("paragraphs", []))
            for sub in section.get("subsections", []):
                remap(sub["paragraphs"])

        references = [self._reference(numbering[idx], self.sources[idx]) for idx in self.cite_order]
        table = [{"number": numbering[idx], "type": self.sources[idx].get("kind", "web").title(),
                  "title": self.sources[idx]["title"], "year": self.sources[idx].get("year") or "-"}
                 for idx in self.cite_order]

        matrix = []
        for idx in self.cite_order:
            source = self.sources[idx]
            quote = self.first_quote.get(idx, "")
            if len(quote) > 170:
                quote = quote[:167].rsplit(" ", 1)[0] + "..."
            if source.get("kind") == "encyclopedia":
                who = "Wikipedia"
            elif source.get("authors"):
                who = short_authors(source["authors"])
            else:
                who = host_of(source.get("url") or "")
            matrix.append({"number": numbering[idx], "source": who + (f" ({source['year']})" if source.get("year") else ""),
                           "type": source.get("kind", "web").title(), "statement": quote})

        index_terms = [k.replace("-", " ") for k in self.keywords]
        for heading in theme_names:
            if heading.lower() not in index_terms and len(index_terms) < 6:
                index_terms.append(heading.lower())
        for term in self.terms:
            if term not in self.keywords and len(index_terms) < 6:
                index_terms.append(term.replace("-", " "))

        return {
            "title": self.title,
            "byline": "Compiled by AION – Adaptive Goal-Oriented AI Operating Layer",
            "date": self.date.strftime("%B %d, %Y"),
            "topic": self.topic,
            "abstract": abstract,
            "index_terms": [t.title() for t in index_terms],
            "sections": sections,
            "source_table": table,
            "literature_matrix": matrix,
            "comparison": self.comparison,
            "references": references,
            "stats": {"sources": n, "references": len(references),
                      "evidence_sentences": sum(1 for _ in self.used)},
        }

    def _reference(self, number: int, source: dict[str, Any]) -> dict[str, Any]:
        kind = source.get("kind", "web")
        title = source["title"].rstrip(".")
        accessed = self.date.strftime("%b. %d, %Y")
        url = source.get("url") or ""
        authors = ieee_authors(source.get("authors") or [])
        if kind == "scholarly":
            venue = source.get("venue") or ""
            details = ", ".join(x for x in [str(source.get("year") or "")] if x)
            tail = f", doi: {source['doi']}." if source.get("doi") else f". [Online]. Available: {url}"
            text_parts = (authors, title, venue, details + tail)
        elif kind == "preprint":
            text_parts = (authors, title, "arXiv preprint", f"{source.get('year') or ''}. "
                          f"[Online]. Available: {url}")
        elif kind == "encyclopedia":
            text_parts = ("Wikipedia contributors", title, "Wikipedia, The Free Encyclopedia",
                          f"[Online]. Available: {url} (accessed {accessed}).")
        else:
            text_parts = ("", title, host_of(url), f"[Online]. Available: {url} (accessed {accessed}).")
        a, t, v, d = text_parts
        plain = (f"{a}, " if a else "") + f"“{t},” " + (f"{v}, " if v else "") + d
        return {"number": number, "authors": a, "title": t, "venue": v, "details": d,
                "url": url, "text": plain, "kind": kind}


def build_paper(topic: str, sources: list[dict[str, Any]], title: str | None = None,
                collection: dict[str, Any] | None = None, comparison: list[str] | None = None) -> dict[str, Any]:
    return PaperBuilder(topic, sources, title, collection, comparison).build()
