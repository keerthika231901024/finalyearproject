"""Find in files: which files mention a keyword, and where.

A live scan (nothing is indexed or stored): every file under the chosen folder
is checked by name, and every file that holds text is also read:

* plain text of any kind (txt, md, csv, code, logs, html, json ... and any
  unknown file that turns out to be text),
* PDF (text layer, with the page number),
* Word / PowerPoint / Excel (.docx .pptx .xlsx) and OpenDocument
  (.odt .odp .ods), read straight from their XML, with slide / sheet names.

Not read inside (still found by name): images, audio, video, programs,
archives, old binary Office files (.doc .xls .ppt), password-protected PDFs and
scanned PDFs without a text layer (that would need OCR). OneDrive files that
are "online only" are never opened, because opening one downloads it.

Several words must all appear in the file (in any order); "quoted words" must
appear together exactly. Matching ignores upper / lower case.
"""

from __future__ import annotations

import os
import re
import stat
import threading
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator

MAX_TEXT_BYTES = 10 * 1024 * 1024        # plain-text files larger than this are only matched by name
MAX_DOC_BYTES = 80 * 1024 * 1024         # PDFs / Office files larger than this too
MAX_ZIP_XML_BYTES = 40 * 1024 * 1024     # uncompressed XML read from one Office file (zip-bomb guard)
MAX_PDF_PAGES = 400
PDF_SECONDS = 6.0                        # time budget for one PDF; the rest of a huge PDF is skipped
SNIPPETS_PER_FILE = 3
SNIPPET_CHARS = 180

SKIP_DIRS = {".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv", "env", "appdata",
             "$recycle.bin", "system volume information", ".cache", ".gradle", ".m2", ".nuget", ".cargo",
             ".rustup", ".conda", "anaconda3", "miniconda3", "site-packages", ".idea", ".tox", ".mypy_cache",
             ".pytest_cache", "dist-packages", "windowsapps"}

# Never text: matched by name only, never opened.
BINARY_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".tif", ".tiff", ".ico", ".psd", ".raw", ".cr2", ".nef",
    ".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".wma", ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv",
    ".m4v", ".3gp", ".exe", ".msi", ".dll", ".sys", ".bin", ".dat", ".iso", ".img", ".vhd", ".vhdx", ".zip", ".rar",
    ".7z", ".tar", ".gz", ".bz2", ".xz", ".cab", ".jar", ".apk", ".class", ".pyc", ".pyd", ".so", ".o", ".obj",
    ".lib", ".pdb", ".db", ".sqlite", ".sqlite3", ".mdb", ".accdb", ".doc", ".xls", ".ppt", ".pst", ".ost", ".lnk",
    ".ttf", ".otf", ".woff", ".woff2", ".eot", ".blend", ".fbx", ".stl", ".npy", ".npz", ".pt", ".pth", ".onnx",
    ".h5", ".pkl", ".parquet", ".key", ".pfx", ".p12", ".crdownload", ".part", ".tmp", ".swp",
}
ZIP_DOCS = {".docx", ".docm", ".dotx", ".pptx", ".pptm", ".xlsx", ".xlsm", ".odt", ".odp", ".ods"}

_FILE_ATTRIBUTE_OFFLINE = 0x1000
_FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_CLOUD_ONLY = _FILE_ATTRIBUTE_OFFLINE | _FILE_ATTRIBUTE_RECALL_ON_OPEN | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS


# ----------------------------------------------------------------- the query
@dataclass(frozen=True)
class Query:
    raw: str
    terms: tuple[str, ...]  # casefolded words and "quoted phrases"

    def matches(self, text_cf: str) -> bool:
        return all(t in text_cf for t in self.terms)


def parse_query(raw: str) -> Query:
    raw = " ".join((raw or "").split())
    if not raw:
        raise ValueError("Type a word to look for.")
    if len(raw) > 200:
        raise ValueError("The search words are too long (200 characters at most).")
    phrases = [p.strip() for p in re.findall(r'"([^"]+)"', raw)]
    rest = re.sub(r'"[^"]*"', " ", raw)
    words = [w.strip(".,;:!?()[]{}'") for w in rest.split()]
    terms = tuple(dict.fromkeys(t.casefold() for t in [*phrases, *words] if t and len(t.strip()) > 0))
    terms = tuple(t for t in terms if t)
    if not terms:
        raise ValueError("Type a word to look for.")
    return Query(raw, terms)


# ------------------------------------------------------------- reading files
Block = tuple[str, str]  # (where, text): a whole file, a PDF page ("page 3"), a slide ("slide 2"), a sheet


def _xml_text(xml: str, para_end: str) -> str:
    xml = re.sub(para_end, "\n", xml)
    xml = re.sub(r"<(?:w:tab|a:tab|text:tab)\s*/>", " ", xml)
    xml = re.sub(r"<(?:w:br|a:br|text:line-break)\b[^>]*/>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    text = (text.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'")
            .replace("&amp;", "&"))
    return text


def _read_zip_doc(path: Path) -> Iterator[Block]:
    ext = path.suffix.lower()
    budget = MAX_ZIP_XML_BYTES
    with zipfile.ZipFile(path) as z:
        names = z.namelist()

        def read(name: str) -> str:
            nonlocal budget
            info = z.getinfo(name)
            if info.file_size > budget:
                raise ValueError("too large")
            budget -= info.file_size
            return z.read(name).decode("utf-8", "replace")

        if ext in (".docx", ".docm", ".dotx"):
            parts = ["word/document.xml"] + sorted(n for n in names if re.match(r"word/(header|footer|footnotes|endnotes)\d*\.xml$", n))
            for part in parts:
                if part in names:
                    yield "", _xml_text(read(part), r"</w:p>")
        elif ext in (".pptx", ".pptm"):
            slides = sorted((n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                            key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
            for n in slides:
                where = "slide " + re.search(r"(\d+)\.xml$", n).group(1)
                yield where, _xml_text(read(n), r"</a:p>")
        elif ext in (".xlsx", ".xlsm"):
            if "xl/sharedStrings.xml" in names:
                yield "", _xml_text(read("xl/sharedStrings.xml"), r"</si>")
            for n in sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)):
                xml = read(n)
                # inline strings and numbers typed in cells
                yield "sheet " + re.search(r"(\d+)\.xml$", n).group(1), _xml_text(re.sub(r"</c>", "\n", xml), r"</row>")
        elif "content.xml" in names:  # OpenDocument
            yield "", _xml_text(read("content.xml"), r"</text:p>|</text:h>")


_PDFIUM_LOCK = threading.Lock()  # PDFium is not thread-safe: one PDF call at a time


def _read_pdf(path: Path) -> Iterator[Block]:
    """PDF text, page by page. PDFium (the engine in Chrome, via pypdfium2) is fast; pypdf is the
    slower pure-Python fallback when pypdfium2 is not installed."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        yield from _read_pdf_pypdf(path)
        return
    with _PDFIUM_LOCK:
        try:
            doc = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as exc:
            raise ValueError("password protected" if "password" in str(exc).lower() else "could not be read") from exc
        try:
            pages = []
            started = time.monotonic()
            total = len(doc)
            for i in range(min(total, MAX_PDF_PAGES)):
                if i and time.monotonic() - started >= PDF_SECONDS:
                    break
                page = doc[i]
                try:
                    textpage = page.get_textpage()
                    pages.append(textpage.get_text_range() or "")
                    textpage.close()
                except pdfium.PdfiumError:
                    pages.append("")
                finally:
                    page.close()
        finally:
            doc.close()
    for i, text in enumerate(pages, start=1):
        yield f"page {i}", text.replace("\r\n", "\n").replace("\r", "\n")
    if len(pages) < min(total, MAX_PDF_PAGES):
        raise PartlyRead(f"only the first {len(pages)} of {total} pages were read")


def _read_pdf_pypdf(path: Path) -> Iterator[Block]:
    import logging

    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)  # damaged PDFs are common; don't flood the log

    reader = PdfReader(str(path), strict=False)
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise ValueError("password protected")
        except Exception as exc:  # noqa: BLE001
            raise ValueError("password protected") from exc
    started = time.monotonic()
    total = len(reader.pages)
    for i, page in enumerate(reader.pages[:MAX_PDF_PAGES], start=1):
        if i > 1 and time.monotonic() - started >= PDF_SECONDS:
            raise PartlyRead(f"only the first {i - 1} of {total} pages were read")
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - one bad page must not hide the rest
            continue
        yield f"page {i}", text


class PartlyRead(Exception):
    """A long document was only partly read (its time budget ran out)."""


def _decode(data: bytes) -> str | None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace")
    if b"\x00" in data[:8192]:
        return None  # binary
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        sample = data[:8192]
        # Mostly printable bytes: an old 8-bit text file.
        printable = sum(32 <= b < 127 or b in (9, 10, 13) for b in sample)
        return data.decode("cp1252", "replace") if printable > 0.9 * max(1, len(sample)) else None


def _read_text(path: Path) -> Iterator[Block]:
    with open(path, "rb") as f:
        data = f.read(MAX_TEXT_BYTES)
    text = _decode(data)
    if text is not None:
        yield "", text


def reader_for(path: Path, size: int) -> Callable[[Path], Iterator[Block]] | None:
    """How to read inside this file, or None when it is matched by name only."""
    ext = path.suffix.lower()
    if ext in BINARY_EXTS:
        return None
    if ext == ".pdf":
        return _read_pdf if size <= MAX_DOC_BYTES else None
    if ext in ZIP_DOCS:
        return _read_zip_doc if size <= MAX_DOC_BYTES else None
    return _read_text if size <= MAX_TEXT_BYTES else None


# ------------------------------------------------------------------ snippets
def _snippet(line: str, terms: tuple[str, ...]) -> str:
    cf = line.casefold()
    pos = min((cf.find(t) for t in terms if t in cf), default=0)
    if len(line) <= SNIPPET_CHARS:
        return line
    start = max(0, pos - SNIPPET_CHARS // 3)
    end = start + SNIPPET_CHARS
    return ("…" if start else "") + line[start:end].strip() + ("…" if end < len(line) else "")


def search_file(path: Path, query: Query, size: int) -> dict[str, Any] | None:
    """Checks one file. A file matches when every word is in its name or its contents (or split between them)."""
    name_cf = path.name.casefold()
    in_name = {t for t in query.terms if t in name_cf}
    read = reader_for(path, size)
    snippets: list[dict[str, str]] = []
    hits = 0
    in_content: set[str] = set()
    note = ""
    if read is not None:
        try:
            for where, block in read(path):
                # One fast check of the whole block; lines are only looked at when it mentions a word.
                block_cf = block.casefold()
                if not any(t in block_cf for t in query.terms):
                    continue
                for line in block.splitlines():
                    cf = line.casefold()
                    present = [t for t in query.terms if t in cf]
                    if not present:
                        continue
                    in_content.update(present)
                    hits += len(present)
                    if len(snippets) < SNIPPETS_PER_FILE:
                        snippets.append({"where": where, "text": _snippet(line.strip(), query.terms)})
                # A phrase can wrap onto the next line in PDFs: still count the block.
                in_content.update(t for t in query.terms if t in block_cf)
        except PartlyRead as exc:  # what was read still counts
            note = str(exc)
        except Exception as exc:  # noqa: BLE001 - unreadable file: name match only
            note = "password protected" if "password" in str(exc) else "could not be read"
    if len(in_name | in_content) < len(query.terms):
        return None
    return {"name": path.name, "path": str(path), "folder": str(path.parent),
            "name_match": len(in_name) == len(query.terms), "content_match": bool(in_content),
            "hits": hits, "snippets": snippets, "note": note}


# -------------------------------------------------------------------- the scan
@dataclass
class Progress:
    files_seen: int = 0
    files_read: int = 0
    folders: int = 0
    current_folder: str = ""
    skipped_cloud: int = 0
    skipped_large: int = 0
    unreadable: int = 0
    started: float = field(default_factory=time.monotonic)

    def to_dict(self) -> dict[str, Any]:
        return {"files_seen": self.files_seen, "files_read": self.files_read, "folders": self.folders,
                "current_folder": self.current_folder, "skipped_cloud": self.skipped_cloud,
                "skipped_large": self.skipped_large, "unreadable": self.unreadable,
                "seconds": round(time.monotonic() - self.started, 1)}


def _attrs(st: os.stat_result) -> int:
    return getattr(st, "st_file_attributes", 0) or 0


_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4
# Searched first, so the files people care about show up early.
_FIRST = ("desktop", "documents", "downloads", "onedrive", "pictures", "videos", "music")
WORKERS = 6


def _skip_dir(entry: os.DirEntry, attrs: int) -> bool:
    name = entry.name.casefold()
    if name in SKIP_DIRS or name.startswith("."):  # .vscode, .codex ...: settings of apps, not the user's files
        return True
    if attrs & (_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM) or entry.is_symlink():
        return True  # junctions ("My Music", "Application Data"), hidden and system folders
    return os.path.exists(os.path.join(entry.path, "pyvenv.cfg"))  # a Python environment


def _order(entries: list[os.DirEntry]) -> list[os.DirEntry]:
    """Pushed on a stack, so the last one is searched first."""
    def key(e: os.DirEntry):
        name = e.name.casefold()
        rank = _FIRST.index(name) if name in _FIRST else len(_FIRST)
        return (-rank, e.name.casefold())
    return sorted(entries, key=key)


def scan(root: Path, query: Query, *, progress: Progress | None = None, cancel: threading.Event | None = None,
         deadline: float | None = None, on_result: Callable[[dict[str, Any]], None] | None = None,
         max_results: int = 500) -> tuple[list[dict[str, Any]], str]:
    """Walks ``root`` and returns (results, how it ended: done | cancelled | time_limit | max_results).

    Folders are walked here; files are read by a few worker threads at once (most of the
    time goes into waiting for the disk), with at most a few dozen in flight.
    """
    from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

    progress = progress or Progress()
    results: list[dict[str, Any]] = []
    pending: set[Future] = set()
    order: dict[Future, int] = {}

    def stopped() -> str | None:
        if cancel is not None and cancel.is_set():
            return "cancelled"
        if deadline is not None and time.monotonic() > deadline:
            return "time_limit"
        if len(results) >= max_results:
            return "max_results"
        return None

    def collect(done: set[Future]) -> None:
        for fut in sorted(done, key=lambda f: order.pop(f, 0)):  # in the order the files were found
            hit, st = fut.result()
            if hit and hit["note"] == "could not be read":
                progress.unreadable += 1
            if hit and len(results) < max_results:
                hit["size_kb"] = round(st.st_size / 1024, 1)
                hit["modified"] = datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
                results.append(hit)
                if on_result:
                    on_result(hit)

    def check(path: Path, st: os.stat_result, cloud: bool) -> tuple[dict[str, Any] | None, os.stat_result]:
        if cloud:
            if not query.matches(path.name.casefold()):
                return None, st
            return {"name": path.name, "path": str(path), "folder": str(path.parent), "name_match": True,
                    "content_match": False, "hits": 0, "snippets": [],
                    "note": "online-only (OneDrive), not opened"}, st
        return search_file(path, query, st.st_size), st

    ended = "done"
    with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="aion-find") as pool:
        stack = [root]
        while stack and ended == "done":
            folder = stack.pop()
            progress.folders += 1
            progress.current_folder = str(folder)
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            subdirs = []
            for entry in entries:
                why = stopped()
                if why:
                    ended = why
                    break
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                attrs = _attrs(st)
                if stat.S_ISDIR(st.st_mode):
                    if not _skip_dir(entry, attrs):
                        subdirs.append(entry)
                    continue
                if not stat.S_ISREG(st.st_mode) or entry.is_symlink():
                    continue
                progress.files_seen += 1
                path = Path(entry.path)
                cloud = bool(attrs & _CLOUD_ONLY)
                if cloud:
                    progress.skipped_cloud += 1
                elif reader_for(path, st.st_size) is not None:
                    progress.files_read += 1
                elif path.suffix.lower() not in BINARY_EXTS:
                    progress.skipped_large += 1
                fut = pool.submit(check, path, st, cloud)
                order[fut] = progress.files_seen
                pending.add(fut)
                if len(pending) >= WORKERS * 8:
                    done, pending = wait(pending, return_when=FIRST_COMPLETED)
                    collect(done)
            stack.extend(Path(e.path) for e in _order(subdirs))
        if ended != "done":
            for fut in pending:
                fut.cancel()
            pending = {f for f in pending if not f.cancelled()}
        done, _ = wait(pending)
        collect(done)
    if ended == "done" and len(results) >= max_results:
        ended = "max_results"
    return results, ended


def rank(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Files whose contents match first (more mentions first), then name-only matches; newest first on ties."""
    newest_first = sorted(results, key=lambda r: r.get("modified", ""), reverse=True)
    return sorted(newest_first, key=lambda r: (not r["content_match"], -min(r["hits"], 50), not r["name_match"]))


def summary(query: Query, root: Path, results: list[dict[str, Any]], ended: str, progress: Progress) -> str:
    inside = sum(r["content_match"] for r in results)
    by_name = len(results) - inside
    text = f"Found {len(results)} file(s) for “{query.raw}” in {root}"
    if results:
        text += f": {inside} mention it inside" + (f", {by_name} by name only" if by_name else "")
    text += f". Checked {progress.files_seen} files ({progress.files_read} read inside) in {progress.to_dict()['seconds']} s."
    if ended == "cancelled":
        text += " Stopped before the end."
    elif ended == "time_limit":
        text += " Stopped at the time limit; open Find in files to search everything."
    elif ended == "max_results":
        text += " Stopped after the first results; use more exact words to narrow it down."
    return text
