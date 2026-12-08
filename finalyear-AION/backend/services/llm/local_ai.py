"""Smarter understanding with a local AI model (Ollama), used only as a fallback.

When AION's rules do not understand a request ("I'm bored, put on something
relaxing", "it's too dark to read"), a small language model running on this PC
through Ollama rewrites it as ONE plain command from AION's known command list
("play relaxing songs", "increase the brightness"). That command is then
interpreted by the same deterministic rules as typed text, so:

* the model never executes anything and never produces shell commands or code;
  it only returns a sentence, which must match AION's own command patterns;
* every resulting step still goes through the SecurityGate (permissions,
  confirmation for HIGH risk, blocked folders);
* nothing leaves the PC - Ollama listens on 127.0.0.1.

Off unless the user turns it on in Settings and Ollama is installed with the
chosen model. Tests and the evaluation benchmark do not use it.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from typing import Any

log = logging.getLogger("aion.local_ai")

OLLAMA_URL = os.getenv("AION_OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_MODEL = os.getenv("AION_LOCAL_MODEL", "qwen2.5:3b")
TIMEOUT = float(os.getenv("AION_LOCAL_AI_TIMEOUT", "25"))

# The commands the model may produce (the rules understand each of these forms).
COMMANDS = [
    "play <song, singer or mood> songs", "play <video> on youtube", "pause the music", "next song", "previous song",
    "set volume to <0-100>", "volume up", "volume down", "mute", "unmute",
    "set brightness to <0-100>", "increase the brightness", "decrease the brightness",
    "turn on dark mode", "turn off dark mode", "open <wifi|bluetooth|display|sound|battery> settings",
    "take a screenshot", "open <app name>", "open <website.com>", "search google for <query>",
    "weather in <city>", "what time is it", "what is <arithmetic>",
    "remind me at <time> to <task>", "remind me in <n> minutes to <task>",
    "remind me every day at <time> to <task>", "set a <n> minute timer", "show my reminders",
    "note <text>", "add <items> to my <name> list", "show my notes", "show my <name> list",
    "tell me about my pc", "send <message> to <person> on whatsapp", "show my contacts", "help me",
]
_ALLOWED_START = re.compile(
    r"^(play|pause|next|previous|set|volume|mute|unmute|increase|decrease|turn|open|take|search|weather|what|"
    r"remind|note|add|show|tell|send|help)\b", re.I)
_FORBIDDEN = re.compile(r"[`$|;&<>]|\b(cmd|powershell|del|rm|format|shutdown|reg|script|delete|remove|erase)\b", re.I)


def _client():
    import httpx

    return httpx.Client(base_url=OLLAMA_URL, timeout=TIMEOUT)


def enabled() -> bool:
    if os.getenv("AION_DISABLE_LOCAL_AI") == "1":
        return False
    from backend.memory.preferences import get_preference

    return get_preference("local_ai", "0") == "1"


def model_name() -> str:
    from backend.memory.preferences import get_preference

    return get_preference("local_ai_model", DEFAULT_MODEL) or DEFAULT_MODEL


def status() -> dict[str, Any]:
    """Is Ollama running, and is the model there? (Fast: 1.5 s timeout.)"""
    info: dict[str, Any] = {"enabled": enabled(), "model": model_name(), "url": OLLAMA_URL,
                            "running": False, "model_ready": False, "models": []}
    try:
        import httpx

        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=1.5)
        r.raise_for_status()
        names = [m.get("name", "") for m in r.json().get("models", [])]
        info.update(running=True, models=names,
                    model_ready=any(n == info["model"] or n.split(":")[0] == info["model"] for n in names))
    except Exception:  # noqa: BLE001 - not installed / not running
        pass
    return info


def _clean(command: str) -> str | None:
    command = " ".join(str(command or "").split()).strip(" .\"'")
    if not command or len(command) > 200 or "\n" in command:
        return None
    if _FORBIDDEN.search(command) or not _ALLOWED_START.match(command):
        return None
    return command


def rewrite(request: str, now: datetime | None = None, client=None) -> str | None:
    """One plain AION command for ``request``, or None when the model is unsure or unavailable."""
    now = now or datetime.now()
    system = (
        "You help an assistant app on a Windows PC understand requests from elderly and non-technical people, "
        "in English or Tamil. Rewrite the request as exactly ONE command in simple English, using only these "
        "forms:\n- " + "\n- ".join(COMMANDS) + "\n"
        f"The current local time is {now:%A %d %B %Y, %I:%M %p}. "
        "If the person is in danger, hurt or unwell, answer \"help me\". "
        "If the request does not fit any form, or you are not sure, answer with an empty command. "
        "Never invent people, numbers or files. Reply with JSON only: {\"command\": \"...\"}"
    )
    try:
        own = client is None
        client = client or _client()
        try:
            r = client.post("/api/chat", json={
                "model": model_name(), "stream": False, "format": "json",
                "options": {"temperature": 0},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": request[:500]}],
            })
            r.raise_for_status()
            content = r.json().get("message", {}).get("content", "")
        finally:
            if own:
                client.close()
        command = json.loads(content or "{}").get("command", "")
    except Exception as exc:  # noqa: BLE001 - the rules' answer stands
        log.info("Local AI unavailable: %s", exc)
        return None
    return _clean(command)
