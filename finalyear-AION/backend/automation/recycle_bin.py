"""Find and restore items that AION sent to the Windows Recycle Bin.

Windows stores every recycled item as a pair of files in
``<drive>:\\$Recycle.Bin\\<user SID>``: ``$R<id>`` holds the content and
``$I<id>`` holds the metadata (original path, size and deletion time). Restoring
moves ``$R<id>`` back to its original path and removes the ``$I<id>`` record,
which is what Explorer's "Restore" does. Only the current user's own bin
folder is read, and only an item whose original path matches is restored.
"""

from __future__ import annotations

import os
import shutil
import struct
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path


@dataclass
class RecycledItem:
    original_path: str
    deleted_at: datetime
    size: int
    info_file: Path
    data_file: Path


def _current_user_sid() -> str:
    import win32api  # type: ignore
    import win32security  # type: ignore

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    return win32security.ConvertSidToStringSid(sid)


def _filetime_to_datetime(value: int) -> datetime:
    return datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=value // 10)


def _parse_info(info_file: Path) -> tuple[str, int, datetime] | None:
    try:
        raw = info_file.read_bytes()
    except OSError:
        return None
    if len(raw) < 24:
        return None
    version, size, filetime = struct.unpack_from("<qqq", raw, 0)
    if version == 1:
        path = raw[24:24 + 520].decode("utf-16-le", errors="ignore")
    elif version == 2 and len(raw) >= 28:
        (length,) = struct.unpack_from("<i", raw, 24)
        path = raw[28:28 + length * 2].decode("utf-16-le", errors="ignore")
    else:
        return None
    return path.split("\x00", 1)[0], size, _filetime_to_datetime(filetime)


def bin_folder_for(path: str | Path) -> Path:
    drive = Path(os.path.abspath(path)).drive or os.environ.get("SystemDrive", "C:")
    return Path(f"{drive}\\$Recycle.Bin") / _current_user_sid()


def find_recycled(original_path: str | Path) -> list[RecycledItem]:
    """Recycled items whose original path is ``original_path``, newest first."""
    folder = bin_folder_for(original_path)
    target = os.path.normcase(os.path.abspath(str(original_path)))
    items: list[RecycledItem] = []
    try:
        entries = list(folder.glob("$I*"))
    except OSError:
        return []
    for info_file in entries:
        parsed = _parse_info(info_file)
        if not parsed:
            continue
        path, size, deleted_at = parsed
        if os.path.normcase(os.path.abspath(path)) != target:
            continue
        data_file = info_file.with_name("$R" + info_file.name[2:])
        if data_file.exists():
            items.append(RecycledItem(path, deleted_at, size, info_file, data_file))
    items.sort(key=lambda item: item.deleted_at, reverse=True)
    return items


def restore(original_path: str | Path) -> Path:
    """Restore the most recently recycled item that came from ``original_path``."""
    target = Path(os.path.abspath(str(original_path)))
    if target.exists():
        raise FileExistsError(f"Something already exists at {target}; not overwriting it")
    candidates = find_recycled(target)
    if not candidates:
        raise FileNotFoundError(f"No Recycle Bin entry found for {target}")
    item = candidates[0]
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(item.data_file), str(target))
    try:
        item.info_file.unlink()
    except OSError:
        pass
    if not target.exists():
        raise OSError(f"Restore could not be verified for {target}")
    return target
