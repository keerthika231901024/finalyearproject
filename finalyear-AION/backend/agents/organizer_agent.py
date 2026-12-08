"""OrganizerAgent: sorts the files of one folder into category sub-folders.

Always previewable first (``preview_organization`` changes nothing) and fully
reversible: the result lists every move and every folder it created, which the
undo journal turns into inverse steps.

Safety rules:
* only files directly inside the folder are moved (sub-folders are left alone);
* partial downloads, hidden/system files, shortcuts and files changed in the
  last two minutes (possibly still downloading) are skipped;
* nothing is overwritten: a name clash gets a " (1)", " (2)" suffix.
"""

from __future__ import annotations

import os
import shutil
import stat
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.agents.base_agent import BaseAgent
from backend.automation.path_validator import PathValidator

CATEGORIES: dict[str, set[str]] = {
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".xls", ".xlsx", ".csv",
                  ".ppt", ".pptx", ".odp", ".ods", ".epub", ".tex"},
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic", ".tif", ".tiff",
               ".ico", ".raw"},
    "Videos": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv", ".m4v", ".3gp"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".tgz"},
    "Installers": {".exe", ".msi", ".msix", ".appx", ".appxbundle", ".msixbundle"},
    "Code": {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs",
             ".html", ".css", ".json", ".xml", ".ipynb", ".sql", ".sh", ".ps1", ".bat", ".yml",
             ".yaml", ".php", ".rb", ".kt", ".swift"},
}
OTHER = "Other"
_SKIP_SUFFIXES = {".crdownload", ".part", ".partial", ".download", ".tmp", ".!ut", ".opdownload",
                  ".lnk", ".url", ".ini", ".sys"}
_RECENT_SECONDS = 120


def category_for(path: Path) -> str:
    suffix = path.suffix.lower()
    for name, suffixes in CATEGORIES.items():
        if suffix in suffixes:
            return name
    return OTHER


def _is_hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith("."):
        return True
    try:
        attrs = entry.stat(follow_symlinks=False).st_file_attributes  # type: ignore[attr-defined]
        return bool(attrs & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))
    except (AttributeError, OSError):
        return False


def _free_name(folder: Path, name: str) -> Path:
    candidate = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 1
    while candidate.exists():
        candidate = folder / f"{stem} ({n}){suffix}"
        n += 1
    return candidate


class OrganizerAgent(BaseAgent):
    name = "OrganizerAgent"

    @staticmethod
    def _plan(directory: str, mode: str = "type", categories: list[str] | None = None) -> dict[str, Any]:
        folder = PathValidator.validate_read_path(directory)
        if not folder.is_dir():
            raise ValueError(f"Folder not found: {directory}")
        if mode not in {"type", "date"}:
            raise ValueError("mode must be 'type' or 'date'")
        wanted = {c.lower() for c in categories} if categories else None
        now = time.time()
        groups: dict[str, list[dict[str, Any]]] = {}
        skipped: list[dict[str, str]] = []
        with os.scandir(folder) as entries:
            for entry in entries:
                if not entry.is_file(follow_symlinks=False):
                    continue
                path = Path(entry.path)
                if path.suffix.lower() in _SKIP_SUFFIXES or _is_hidden(entry):
                    skipped.append({"path": str(path), "reason": "partial download, shortcut or hidden file"})
                    continue
                info = entry.stat(follow_symlinks=False)
                if now - info.st_mtime < _RECENT_SECONDS:
                    skipped.append({"path": str(path), "reason": "changed in the last 2 minutes (may still be downloading)"})
                    continue
                if mode == "date":
                    group = datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m")
                else:
                    group = category_for(path)
                if wanted and group.lower() not in wanted:
                    continue
                groups.setdefault(group, []).append(
                    {"path": str(path), "name": path.name, "size": info.st_size})
        return {"folder": folder, "groups": groups, "skipped": skipped}

    def preview_organization(self, directory: str, mode: str = "type",
                             categories: list[str] | None = None) -> dict[str, Any]:
        plan = self._plan(directory, mode, categories)
        groups = plan["groups"]
        total = sum(len(v) for v in groups.values())
        summary = [
            {"category": name, "count": len(items), "size": sum(i["size"] for i in items),
             "destination": str(plan["folder"] / name),
             "examples": [i["name"] for i in items[:5]]}
            for name, items in sorted(groups.items(), key=lambda kv: -len(kv[1]))
        ]
        return {
            "action": "preview_organization",
            "status": "COMPLETED",
            "path": str(plan["folder"]),
            "message": f"{total} file(s) would be sorted into {len(groups)} folder(s); nothing was moved.",
            "mode": mode,
            "categories": summary,
            "skipped": plan["skipped"],
            "files": [i["path"] for items in groups.values() for i in items],
        }

    def organize_directory(self, directory: str, mode: str = "type",
                           categories: list[str] | None = None) -> dict[str, Any]:
        PathValidator.validate_write_path(directory)
        plan = self._plan(directory, mode, categories)
        folder: Path = plan["folder"]
        moves: list[dict[str, str]] = []
        created: list[str] = []
        errors: list[dict[str, str]] = []
        for group, items in plan["groups"].items():
            target_dir = folder / group
            if target_dir.exists() and not target_dir.is_dir():
                errors.append({"path": str(target_dir), "reason": "a file with this name already exists"})
                continue
            if not target_dir.exists():
                target_dir.mkdir()
                created.append(str(target_dir))
            for item in items:
                source = Path(item["path"])
                destination = _free_name(target_dir, source.name)
                try:
                    shutil.move(str(source), str(destination))
                    if destination.exists() and not source.exists():
                        moves.append({"source": str(source), "destination": str(destination)})
                    else:
                        errors.append({"path": str(source), "reason": "move could not be verified"})
                except OSError as exc:
                    errors.append({"path": str(source), "reason": str(exc)})
        message = f"Moved {len(moves)} file(s) into {len(plan['groups'])} folder(s)"
        if errors:
            message += f"; {len(errors)} file(s) could not be moved (for example, open in another program)"
        if plan["skipped"]:
            message += f"; skipped {len(plan['skipped'])} (partial downloads, shortcuts, hidden or very recent)"
        return {
            "action": "organize_directory",
            "status": "COMPLETED" if moves or not errors else "FAILED",
            "path": str(folder),
            "message": message + ".",
            "moves": moves,
            "created_folders": created,
            "errors": errors,
            "skipped": plan["skipped"],
            "files": [m["destination"] for m in moves],
            "error": None if moves or not errors else "No files could be moved",
        }

    EXECUTABLE_ACTIONS = frozenset({"preview_organization", "organize_directory"})

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
