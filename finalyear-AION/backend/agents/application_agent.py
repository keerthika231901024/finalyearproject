"""ApplicationAgent: opens any installed app by its everyday name.

Apps are discovered from the Windows Start menu (the same list as "All apps",
including Store apps such as WhatsApp, Spotify, Camera or Calculator), so "open
WhatsApp" or "open word" works without configuration. The name is matched
against that list; nothing typed by the user or produced by an AI is ever run
as a command. Command-line tools (Command Prompt, PowerShell, Terminal, WSL,
Registry Editor, script hosts) are refused, so AION can never be used to start
a shell.
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable

from backend.agents.base_agent import BaseAgent

# Everyday names -> the Start-menu name to look for.
ALIASES = {
    "vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
    "word": "word", "ms word": "word", "microsoft word": "word",
    "excel": "excel", "ms excel": "excel", "powerpoint": "powerpoint", "ppt": "powerpoint",
    "outlook": "outlook", "mail": "outlook", "teams": "microsoft teams",
    "calculator": "calculator", "calc": "calculator", "camera": "camera", "photos": "photos",
    "clock": "clock", "alarm": "clock", "alarms": "clock", "paint": "paint", "notepad": "notepad",
    "settings": "settings", "store": "microsoft store", "microsoft store": "microsoft store",
    "edge": "microsoft edge", "chrome": "google chrome", "google chrome": "google chrome",
    "firefox": "firefox", "spotify": "spotify", "whatsapp": "whatsapp", "telegram": "telegram",
    "zoom": "zoom", "media player": "media player", "music player": "media player",
    "file explorer": "file explorer", "explorer": "file explorer", "files": "file explorer",
    "snipping tool": "snipping tool", "calendar": "calendar", "maps": "maps", "weather": "weather",
    "sticky notes": "sticky notes", "task manager": "task manager", "control panel": "control panel",
}

# Never opened: anything that gives a command line or edits the system directly.
_BLOCKED_NAME = re.compile(
    r"\b(command prompt|cmd|powershell|pwsh|terminal|console|bash|wsl|shell|registry|regedit|"
    r"command line|script host|wscript|cscript|mshta|developer command)\b", re.I)
_BLOCKED_TARGET = re.compile(
    r"(cmd|powershell|powershell_ise|pwsh|wt|bash|wsl|regedit|regedt32|mshta|wscript|cscript|"
    r"rundll32|msiexec|certutil|bitsadmin|schtasks|reg)\.exe$", re.I)

# Built-in tools that are not always in the Start menu list.
_BUILTIN = {
    "file explorer": "explorer.exe", "notepad": "notepad.exe", "paint": "mspaint.exe",
    "task manager": "taskmgr.exe", "control panel": "control.exe", "snipping tool": "snippingtool.exe",
}

_CACHE_SECONDS = 600


def is_blocked(name: str, target: str = "") -> bool:
    return bool(_BLOCKED_NAME.search(name or "")) or bool(_BLOCKED_TARGET.search((target or "").strip()))


def _norm(text: str) -> str:
    text = re.sub(r"[®™©]", "", text.lower())
    return re.sub(r"\s+", " ", re.sub(r"[^\w+ ]", " ", text)).strip()


def discover_apps() -> list[dict[str, str]]:
    """Every app in the Start menu "All apps" list: [{name, app_id}]."""
    import win32com.client  # type: ignore

    from backend.services.com import ensure_com

    ensure_com()
    items = win32com.client.Dispatch("Shell.Application").NameSpace("shell:AppsFolder").Items()
    apps = []
    for i in range(items.Count):
        item = items.Item(i)
        name, app_id = str(item.Name or ""), str(item.Path or "")
        if name and app_id and not is_blocked(name, app_id):
            apps.append({"name": name, "app_id": app_id})
    return apps


class ApplicationAgent(BaseAgent):
    """Opens installed apps by name (WhatsApp, Word, Spotify, Camera...); never command-line tools."""

    name = "ApplicationAgent"
    EXECUTABLE_ACTIONS = frozenset({"open_application", "list_applications"})

    # Kept for compatibility with earlier plans and tests.
    APP_MAP = {
        "chrome": ["chrome", "chrome.exe"],
        "vs code": ["code", "code.cmd"],
        "notepad": ["notepad.exe"],
        "powerpoint": ["POWERPNT.EXE"],
        "file explorer": ["explorer.exe"],
    }

    def __init__(self, discover: Callable[[], list[dict[str, str]]] | None = None,
                 launcher: Callable[[str], None] | None = None) -> None:
        self._discover = discover or discover_apps
        self._launch = launcher or self._start
        self._apps: list[dict[str, str]] = []
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    # ------------------------------------------------------------ catalogue
    def apps(self, refresh: bool = False) -> list[dict[str, str]]:
        with self._lock:
            if refresh or not self._apps or time.monotonic() - self._loaded_at > _CACHE_SECONDS:
                try:
                    self._apps = self._discover()
                except Exception:  # noqa: BLE001 - discovery is best effort
                    self._apps = []
                self._loaded_at = time.monotonic()
            return list(self._apps)

    def find(self, name: str) -> dict[str, str] | None:
        wanted = _norm(ALIASES.get(_norm(name), name))
        if not wanted:
            return None
        apps = self.apps()
        by_norm = {_norm(a["name"]): a for a in apps}
        if wanted in by_norm:
            return by_norm[wanted]
        # "whatsapp" -> "WhatsApp Beta"; "word" -> "Word" not "WordPad": shortest name wins.
        starts = [a for n, a in by_norm.items() if n.startswith(wanted + " ") or n == wanted]
        if starts:
            return min(starts, key=lambda a: len(a["name"]))
        words = wanted.split()
        contains = [a for n, a in by_norm.items() if all(re.search(rf"\b{re.escape(w)}", n) for w in words)]
        if contains:
            return min(contains, key=lambda a: len(a["name"]))
        close = difflib.get_close_matches(wanted, list(by_norm), n=1, cutoff=0.82)
        return by_norm[close[0]] if close else None

    @staticmethod
    def _start(app_id: str) -> None:
        if app_id.lower().endswith(".exe") and os.sep not in app_id and "/" not in app_id:
            path = shutil.which(app_id)
            if not path:
                raise FileNotFoundError(app_id)
            subprocess.Popen([path], shell=False)
            return
        # A Start-menu entry is opened the same way as clicking it in "All apps".
        os.startfile("shell:AppsFolder\\" + app_id)  # type: ignore[attr-defined]

    # --------------------------------------------------------------- actions
    def open_application(self, name: str) -> dict[str, Any]:
        spoken = name.strip()
        if not spoken:
            raise ValueError("Say which app to open.")
        if is_blocked(spoken):
            raise PermissionError(f"AION does not open command-line tools such as {spoken}.")
        app = self.find(spoken)
        if app is None:
            builtin = _BUILTIN.get(_norm(ALIASES.get(_norm(spoken), spoken)))
            if builtin:
                self._launch(builtin)
                return {"action": "open_application", "status": "COMPLETED", "opened": spoken,
                        "path": builtin, "message": f"Opened {spoken}."}
            suggestions = difflib.get_close_matches(_norm(spoken), [_norm(a["name"]) for a in self.apps()], n=3, cutoff=0.6)
            raise FileNotFoundError(
                f"I couldn't find an app called \"{spoken}\" on this PC."
                + (f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""))
        if is_blocked(app["name"], app["app_id"]):
            raise PermissionError(f"AION does not open command-line tools such as {app['name']}.")
        self._launch(app["app_id"])
        return {"action": "open_application", "status": "COMPLETED", "opened": app["name"],
                "path": app["app_id"], "message": f"Opened {app['name']}."}

    def list_applications(self, contains: str = "") -> dict[str, Any]:
        apps = sorted({a["name"] for a in self.apps(refresh=True)}, key=str.lower)
        if contains:
            apps = [a for a in apps if _norm(contains) in _norm(a)]
        return {"action": "list_applications", "status": "COMPLETED", "apps": apps,
                "message": f"{len(apps)} app(s) can be opened by name."}

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
