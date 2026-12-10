"""ScamAgent: "is this message safe?" - checks a pasted or copied message offline."""

from __future__ import annotations

from typing import Any, Callable

from backend.agents.base_agent import BaseAgent
from backend.services import scam_check


class ScamAgent(BaseAgent):
    name = "ScamAgent"
    EXECUTABLE_ACTIONS = frozenset({"check_scam"})

    def __init__(self, clipboard: Callable[[], str] | None = None) -> None:
        self._clipboard = clipboard or scam_check.read_clipboard

    def check_scam(self, text: str = "", from_clipboard: bool = False) -> dict[str, Any]:
        source = "typed"
        if not (text or "").strip() and from_clipboard:
            try:
                text = self._clipboard()
            except Exception as exc:  # noqa: BLE001
                raise ValueError("Could not read the copied text. Paste the message instead.") from exc
            source = "clipboard"
            if not text.strip():
                raise ValueError("Nothing is copied. Copy the message first (select it, then Ctrl+C), then ask again.")
        result = scam_check.check_text(text)
        v = result["verdict"]
        top = " ".join(str(r["en"]) for r in result["reasons"][:3])
        message = f"{scam_check.TITLE_EN[v]}. {top + ' ' if top else ''}{scam_check.ADVICE_EN[v]}"
        # The message itself is not returned or stored: only the verdict and the reasons.
        return {"action": "check_scam", "status": "COMPLETED", "source": source, **result,
                "title": scam_check.TITLE_EN[v], "title_ta": scam_check.TITLE_TA[v],
                "advice": scam_check.ADVICE_EN[v], "advice_ta": scam_check.ADVICE_TA[v], "message": message}

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
