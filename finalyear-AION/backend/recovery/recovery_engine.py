"""Recovery engine: classifies a failure and decides whether one retry is safe.

Failure categories
------------------
TRANSIENT    network timeouts, temporary server errors      -> retry once (idempotent actions only)
LOCKED       file is open in another program                -> wait briefly, retry once
NOT_FOUND    a source file or folder does not exist          -> no retry; explain
CONFLICT     the destination already exists                  -> no retry; suggest a new name
ACCESS       the operating system refused access             -> no retry; explain
SECURITY     AION's security policy refused the action       -> never retried (handled before here)
INVALID      bad parameters                                  -> no retry
UNKNOWN      anything else                                   -> no retry

Recovery never creates folders, changes permissions or performs any other
side effect on its own: every corrective action would have to pass the
SecurityGate, so recovery is limited to deciding whether a retry is safe.
"""

from __future__ import annotations

import re
import time

# Actions that are safe to repeat: they either change nothing or are checked
# for conflicts by the agent (so a repeat cannot overwrite anything).
IDEMPOTENT = {
    "research_web", "collect_research_sources", "generate_research_pdf", "search_web", "open_url",
    "list_directory", "find_files", "exists", "verify", "verify_research_pdf", "verify_research_document",
    "summarize_document", "ask_document", "compare_documents", "system_health", "folder_size_report",
    "smart_search", "find_duplicates", "preview_organization", "download_file",
}
# File actions that can be retried after a lock clears (the agent refuses to overwrite).
LOCK_RETRYABLE = IDEMPOTENT | {"move_item", "move_file", "move_files", "copy_item", "copy_file",
                               "rename_item", "rename_file", "save_pdf", "save_document", "create_file",
                               "organize_directory"}

_PATTERNS = [
    ("LOCKED", r"being used by another process|winerror 32|sharing violation|permission denied.*(open|use)"),
    ("TRANSIENT", r"timed? ?out|timeout|connection (reset|refused|aborted)|temporar|network|"
                  r"\b50[234]\b|\b429\b|name resolution|ssl|remote end closed"),
    ("NOT_FOUND", r"not found|no such file|cannot find|does not exist|winerror 2\b|winerror 3\b"),
    ("CONFLICT", r"already exists|winerror 183|conflict"),
    ("ACCESS", r"access (is )?denied|winerror 5\b|permission denied|operation not permitted"),
    ("INVALID", r"must be|invalid|unexpected parameter|missing required|unsupported"),
]

_ADVICE = {
    "TRANSIENT": "A temporary network or service problem.",
    "LOCKED": "The file is open in another program. Close it and run the workflow again.",
    "NOT_FOUND": "The file or folder does not exist. Check the name and location.",
    "CONFLICT": "Something with that name already exists. Choose a different name; AION never overwrites.",
    "ACCESS": "Windows refused access to this location. Pick a folder you own.",
    "INVALID": "The request was missing information or had an invalid value.",
    "UNKNOWN": "The action failed for an unexpected reason.",
}


def classify(error: str) -> str:
    text = (error or "").lower()
    for category, pattern in _PATTERNS:
        if re.search(pattern, text):
            return category
    return "UNKNOWN"


class RecoveryEngine:
    def __init__(self, lock_wait_seconds: float = 1.5) -> None:
        self.lock_wait_seconds = lock_wait_seconds

    def recover(self, action: str, parameters: dict, error: str) -> dict:
        category = classify(error)
        advice = _ADVICE[category]

        if category == "TRANSIENT" and action in IDEMPOTENT:
            return {"status": "RECOVERED", "category": category, "retry": True,
                    "message": f"{advice} Retrying once."}
        if category == "LOCKED" and action in LOCK_RETRYABLE:
            time.sleep(self.lock_wait_seconds)
            return {"status": "RECOVERED", "category": category, "retry": True,
                    "message": "The file was busy; waited briefly and retrying once."}
        if category == "UNKNOWN" and action in {"generate_research_pdf", "research_web",
                                                "collect_research_sources"}:
            # Side-effect free generation / public reads: one retry is harmless.
            return {"status": "RECOVERED", "category": category, "retry": True,
                    "message": "This step has no side effects and can be retried once."}

        return {"status": "FAILED", "category": category, "retry": False,
                "message": f"{advice} ({error})" if error else advice,
                "suggestion": advice}
