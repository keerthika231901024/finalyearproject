"""DuplicateAgent: finds byte-identical files and removes extra copies safely.

Detection compares content, never names: files are grouped by size, then by a
hash of the first 64 KB, then by a full SHA-256. Removal re-checks every file
immediately before acting and only recycles a file when an identical copy that
is *not* being removed still exists, so the last copy can never be lost.
Removed files go to the Recycle Bin and are recorded for undo.
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.agents.base_agent import BaseAgent
from backend.automation.file_operations import send_to_recycle_bin
from backend.automation.path_validator import PathValidator

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "$recycle.bin",
              "system volume information", "appdata"}
_MAX_FILES = 50_000
_CHUNK = 1024 * 1024


def _hash(path: Path, limit: int | None = None) -> str:
    digest = hashlib.sha256()
    read = 0
    with path.open("rb") as handle:
        while True:
            size = _CHUNK if limit is None else min(_CHUNK, limit - read)
            if size <= 0:
                break
            chunk = handle.read(size)
            if not chunk:
                break
            digest.update(chunk)
            read += len(chunk)
    return digest.hexdigest()


def _walk(folder: Path, recursive: bool) -> tuple[list[Path], bool]:
    files: list[Path] = []
    stack = [folder]
    truncated = False
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if recursive and entry.name.lower() not in _SKIP_DIRS:
                            path = Path(entry.path)
                            if not PathValidator.is_reparse_point(path) and not PathValidator.is_protected(path):
                                stack.append(path)
                    elif entry.is_file(follow_symlinks=False):
                        files.append(Path(entry.path))
                        if len(files) >= _MAX_FILES:
                            return files, True
        except OSError:
            continue
    return files, truncated


def duplicate_groups(paths: list[Path], min_size: int = 1) -> list[list[Path]]:
    by_size: dict[int, list[Path]] = {}
    for path in paths:
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size >= min_size:
            by_size.setdefault(size, []).append(path)
    groups: list[list[Path]] = []
    for same_size in by_size.values():
        if len(same_size) < 2:
            continue
        by_head: dict[str, list[Path]] = {}
        for path in same_size:
            try:
                by_head.setdefault(_hash(path, 64 * 1024), []).append(path)
            except OSError:
                continue
        for same_head in by_head.values():
            if len(same_head) < 2:
                continue
            by_full: dict[str, list[Path]] = {}
            for path in same_head:
                try:
                    by_full.setdefault(_hash(path), []).append(path)
                except OSError:
                    continue
            groups.extend(g for g in by_full.values() if len(g) > 1)
    return groups


def _keeper(group: list[Path]) -> Path:
    """Keep the oldest copy; on ties the one with the shortest, copy-marker-free name."""
    def key(p: Path):
        name = p.stem.lower()
        marker = any(m in name for m in (" (1)", " (2)", " - copy", "copy of", "_copy"))
        try:
            mtime = p.stat().st_mtime
        except OSError:
            mtime = float("inf")
        return (marker, mtime, len(str(p)))
    return min(group, key=key)


class DuplicateAgent(BaseAgent):
    name = "DuplicateAgent"

    def find_duplicates(self, directory: str, recursive: bool = True, min_size_kb: float = 0) -> dict[str, Any]:
        folder = PathValidator.validate_read_path(directory)
        if not folder.is_dir():
            raise ValueError(f"Folder not found: {directory}")
        try:
            min_size = max(1, int(float(min_size_kb or 0) * 1024))
        except (TypeError, ValueError) as exc:
            raise ValueError("min_size_kb must be a number") from exc
        files, truncated = _walk(folder, bool(recursive))
        groups_out = []
        removable: list[str] = []
        keep: list[str] = []
        wasted = 0
        for group in sorted(duplicate_groups(files, min_size), key=lambda g: -g[0].stat().st_size):
            keeper = _keeper(group)
            size = keeper.stat().st_size
            extras = [p for p in group if p != keeper]
            wasted += size * len(extras)
            removable.extend(str(p) for p in extras)
            keep.append(str(keeper))
            groups_out.append({
                "size": size,
                "keep": str(keeper),
                "duplicates": [
                    {"path": str(p), "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")}
                    for p in extras
                ],
            })
        return {
            "action": "find_duplicates",
            "status": "COMPLETED",
            "path": str(folder),
            "message": (f"Found {len(groups_out)} set(s) of identical files; removing the extra copies "
                        f"would free {wasted / 1_048_576:.1f} MB." if groups_out
                        else f"No duplicate files found among {len(files)} file(s)."),
            "scanned": len(files),
            "truncated": truncated,
            "groups": groups_out[:200],
            "wasted_bytes": wasted,
            "files": removable,
            "keep": keep,
        }

    def remove_duplicates(self, files: list[str], keep: list[str] | None = None,
                          directory: str | None = None) -> dict[str, Any]:
        targets = [PathValidator.validate_write_path(f) for f in files]
        target_set = {os.path.normcase(str(t)) for t in targets}
        if keep:
            pool = [PathValidator.validate_read_path(k) for k in keep]
        elif directory:
            pool, _ = _walk(PathValidator.validate_read_path(directory), True)
        else:
            pool = []
            for parent in {t.parent for t in targets}:
                pool.extend(p for p in parent.iterdir() if p.is_file())
        keepers = [p for p in pool if os.path.normcase(str(p)) not in target_set and p.exists()]
        keeper_sizes: dict[int, list[Path]] = {}
        for p in keepers:
            try:
                keeper_sizes.setdefault(p.stat().st_size, []).append(p)
            except OSError:
                continue
        hash_cache: dict[str, str] = {}

        def digest(p: Path) -> str:
            key = str(p)
            if key not in hash_cache:
                hash_cache[key] = _hash(p)
            return hash_cache[key]

        removed: list[str] = []
        skipped: list[dict[str, str]] = []
        for target in targets:
            try:
                if not target.is_file():
                    skipped.append({"path": str(target), "reason": "not found"})
                    continue
                same = keeper_sizes.get(target.stat().st_size, [])
                twin = next((k for k in same if digest(k) == digest(target)), None)
                if twin is None:
                    skipped.append({"path": str(target), "reason": "no identical copy would remain"})
                    continue
                send_to_recycle_bin(target)
                if target.exists():
                    skipped.append({"path": str(target), "reason": "could not be removed"})
                else:
                    removed.append(str(target))
            except OSError as exc:
                skipped.append({"path": str(target), "reason": str(exc)})
        return {
            "action": "remove_duplicates",
            "status": "COMPLETED" if removed or not skipped else "FAILED",
            "message": f"Moved {len(removed)} duplicate file(s) to the Recycle Bin"
                       + (f"; kept {len(skipped)} (see details)" if skipped else "") + ".",
            "removed": removed,
            "skipped": skipped,
            "error": None if removed or not skipped else "No duplicates could be removed safely",
        }

    EXECUTABLE_ACTIONS = frozenset({"find_duplicates", "remove_duplicates"})

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
