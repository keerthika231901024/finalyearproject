"""SearchAgent: finds files by type, name, age and size together.

Its ``files`` output feeds later tasks (for example "find the PDFs from last
week bigger than 5 MB and move them to Desktop").
"""

from __future__ import annotations

import fnmatch
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.agents.base_agent import BaseAgent
from backend.automation.path_validator import PathValidator

TYPE_GROUPS: dict[str, list[str]] = {
    "pdf": [".pdf"],
    "document": [".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".pptx", ".ppt", ".xlsx", ".xls", ".csv"],
    "word": [".doc", ".docx"],
    "excel": [".xls", ".xlsx", ".csv"],
    "spreadsheet": [".xls", ".xlsx", ".csv", ".ods"],
    "presentation": [".ppt", ".pptx", ".odp"],
    "image": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic", ".tiff"],
    "photo": [".jpg", ".jpeg", ".png", ".heic"],
    "video": [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm"],
    "music": [".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg"],
    "audio": [".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg"],
    "archive": [".zip", ".rar", ".7z", ".tar", ".gz"],
    "zip": [".zip"],
    "installer": [".exe", ".msi"],
    "code": [".py", ".js", ".ts", ".tsx", ".java", ".c", ".cpp", ".cs", ".html", ".css", ".ipynb"],
    "text": [".txt", ".md"],
}
_MAX_SCANNED = 100_000
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "appdata", "$recycle.bin"}


def _num(value: Any, name: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number") from exc
    if number < 0:
        raise ValueError(f"{name} cannot be negative")
    return number


class SearchAgent(BaseAgent):
    name = "SearchAgent"

    def smart_search(
        self,
        directory: str,
        extensions: list[str] | None = None,
        name_contains: str | None = None,
        modified_within_days: float | None = None,
        older_than_days: float | None = None,
        min_size_mb: float | None = None,
        max_size_mb: float | None = None,
        recursive: bool = True,
        limit: int = 200,
    ) -> dict[str, Any]:
        folder = PathValidator.validate_read_path(directory)
        if not folder.is_dir():
            raise ValueError(f"Folder not found: {directory}")
        if extensions is not None and not isinstance(extensions, list):
            raise ValueError("extensions must be a list such as ['.pdf']")
        exts = {("." + e.lower().lstrip(".")) for e in (extensions or []) if isinstance(e, str) and e.strip()}
        within = _num(modified_within_days, "modified_within_days")
        older = _num(older_than_days, "older_than_days")
        min_b = _num(min_size_mb, "min_size_mb")
        max_b = _num(max_size_mb, "max_size_mb")
        limit = max(1, min(int(limit or 200), 500))
        needle = (name_contains or "").strip().lower()
        now = time.time()

        matches: list[dict[str, Any]] = []
        scanned = 0
        stack = [folder]
        while stack and scanned < _MAX_SCANNED:
            current = stack.pop()
            try:
                entries = list(os.scandir(current))
            except OSError:
                continue
            for entry in entries:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if recursive and entry.name.lower() not in _SKIP_DIRS:
                        stack.append(Path(entry.path))
                    continue
                scanned += 1
                name = entry.name
                if exts and Path(name).suffix.lower() not in exts:
                    continue
                if needle and not (needle in name.lower() or fnmatch.fnmatch(name.lower(), needle)):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                age_days = (now - info.st_mtime) / 86400
                if within is not None and age_days > within:
                    continue
                if older is not None and age_days < older:
                    continue
                size_mb = info.st_size / 1_048_576
                if min_b is not None and size_mb < min_b:
                    continue
                if max_b is not None and size_mb > max_b:
                    continue
                matches.append({"path": entry.path, "name": name, "size_mb": round(size_mb, 2),
                                "modified": datetime.fromtimestamp(info.st_mtime).isoformat(timespec="seconds")})
        matches.sort(key=lambda m: m["modified"], reverse=True)
        shown = matches[:limit]
        filters = []
        if exts:
            filters.append("type " + ", ".join(sorted(exts)))
        if needle:
            filters.append(f"name containing '{needle}'")
        if within is not None:
            filters.append(f"changed in the last {within:g} day(s)")
        if older is not None:
            filters.append(f"older than {older:g} day(s)")
        if min_b is not None:
            filters.append(f"larger than {min_b:g} MB")
        if max_b is not None:
            filters.append(f"smaller than {max_b:g} MB")
        return {
            "action": "smart_search",
            "status": "COMPLETED",
            "path": str(folder),
            "message": f"Found {len(matches)} file(s) in {folder.name}"
                       + (f" ({'; '.join(filters)})" if filters else "") + ".",
            "matches": shown,
            "total_matches": len(matches),
            "scanned": scanned,
            "files": [m["path"] for m in shown],
        }

    def search_file_contents(self, keyword: str, directory: str,
                             time_limit: float | None = 60) -> dict[str, Any]:
        """Which files mention ``keyword`` (inside or in the name), and where they are.

        Used by voice / assistant requests, so it stops after ``time_limit`` seconds;
        the Find in files page runs the same scan as a background job without a limit.
        """
        from backend.services import content_search as cs

        query = cs.parse_query(keyword)
        folder = PathValidator.validate_read_path(directory)
        if not folder.is_dir():
            raise ValueError(f"Folder not found: {directory}")
        limit = _num(time_limit, "time_limit")
        progress = cs.Progress()
        deadline = time.monotonic() + min(limit, 600) if limit else None
        results, ended = cs.scan(folder, query, progress=progress, deadline=deadline, max_results=200)
        ranked = cs.rank(results)
        return {"action": "search_file_contents", "status": "COMPLETED", "keyword": query.raw, "path": str(folder),
                "ended": ended, "progress": progress.to_dict(), "matches": ranked[:100],
                "total_matches": len(ranked), "files": [r["path"] for r in ranked[:100]],
                "message": cs.summary(query, folder, ranked, ended, progress)}

    EXECUTABLE_ACTIONS = frozenset({"smart_search", "search_file_contents"})

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
