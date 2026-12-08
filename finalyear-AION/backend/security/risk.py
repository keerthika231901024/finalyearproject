"""Risk levels used by the security gate, the planner and the UI."""

from __future__ import annotations

from enum import Enum


class RiskLevel(str, Enum):
    LOW = "LOW"          # approved read-only operations
    MEDIUM = "MEDIUM"    # creation, copy and controlled modification
    HIGH = "HIGH"        # deletion, overwrite, app closure, sensitive data
    BLOCKED = "BLOCKED"  # unsupported, unauthorized or unsafe

    @property
    def rank(self) -> int:
        return {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "BLOCKED": 3}[self.value]

    @staticmethod
    def highest(*levels: "RiskLevel") -> "RiskLevel":
        return max(levels, key=lambda level: level.rank)
