"""SecurityGate: the single enforcement point for every executable action.

Both the workflow executor and the direct REST endpoints call
``SecurityGate.evaluate`` before an agent runs, so a direct API call cannot
skip a check the UI flow would apply. For each action the gate:

1. rejects actions that are not allowlisted (BLOCKED);
2. rejects unexpected parameters, so an LLM cannot smuggle extra arguments;
3. canonicalises every path parameter (links/junctions/".." resolved);
4. blocks protected system/application locations, drive roots, critical user
   folders as delete/move targets, and destructive operations on links;
5. derives the READ / WRITE / DELETE capability needed on *each* path,
   including the source of a move (not only the destination);
6. classifies risk (LOW/MEDIUM/HIGH/BLOCKED) and requires explicit
   confirmation for HIGH risk;
7. writes an audit event for the decision.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from backend.automation.path_validator import PathValidator
from backend.security.action_registry import AllowedActionRegistry
from backend.security.audit import AuditLogger
from backend.security.permission_manager import (
    FILE_DELETE,
    FILE_READ,
    FILE_WRITE,
    GLOBAL_SCOPE,
    PermissionManager,
)
from backend.security.risk import RiskLevel

# Parameter kinds
P_READ = "path:read"          # one path that is read
P_WRITE = "path:write"        # one path that is modified (or a folder written into)
P_DELETE = "path:delete"      # one path that is deleted
L_READ = "paths:read"         # list of paths that are read
L_WRITE = "paths:write"       # list of paths that are modified
L_DELETE = "paths:delete"     # list of paths that are deleted (recycled)
NAME = "name"                 # a single file/folder name
TEXT = "text"
URL = "url"
APP = "app"
INT = "int"
BYTES = "bytes"
ANY = "any"

_CAPABILITY_FOR_KIND = {
    P_READ: FILE_READ, L_READ: FILE_READ,
    P_WRITE: FILE_WRITE, L_WRITE: FILE_WRITE,
    P_DELETE: FILE_DELETE, L_DELETE: FILE_DELETE,
}


@dataclass(frozen=True)
class ActionSpec:
    params: dict[str, str]
    required: tuple[str, ...]
    risk: RiskLevel
    # Destructive actions on these params must not target critical user roots.
    structural: tuple[str, ...] = ()


ACTION_SPECS: dict[str, ActionSpec] = {
    "create_folder": ActionSpec({"parent": P_WRITE, "name": NAME}, ("parent", "name"), RiskLevel.MEDIUM),
    "create_file": ActionSpec({"parent": P_WRITE, "name": NAME, "content": TEXT}, ("parent", "name"), RiskLevel.MEDIUM),
    "save_pdf": ActionSpec({"parent": P_WRITE, "name": NAME, "content": BYTES}, ("parent", "name", "content"), RiskLevel.MEDIUM),
    "rename_item": ActionSpec({"source": P_WRITE, "new_name": NAME}, ("source", "new_name"), RiskLevel.MEDIUM, ("source",)),
    "rename_file": ActionSpec({"source": P_WRITE, "new_name": NAME}, ("source", "new_name"), RiskLevel.MEDIUM, ("source",)),
    "move_item": ActionSpec({"source": P_WRITE, "destination": P_WRITE}, ("source", "destination"), RiskLevel.MEDIUM, ("source",)),
    "move_file": ActionSpec({"source": P_WRITE, "destination": P_WRITE}, ("source", "destination"), RiskLevel.MEDIUM, ("source",)),
    "move_files": ActionSpec({"files": L_WRITE, "destination_directory": P_WRITE}, ("files", "destination_directory"), RiskLevel.MEDIUM, ("files",)),
    "copy_item": ActionSpec({"source": P_READ, "destination": P_WRITE}, ("source", "destination"), RiskLevel.MEDIUM),
    "copy_file": ActionSpec({"source": P_READ, "destination": P_WRITE}, ("source", "destination"), RiskLevel.MEDIUM),
    "combine_files": ActionSpec({"files": L_READ, "destination_directory": P_WRITE, "output_name": NAME}, ("files", "destination_directory"), RiskLevel.MEDIUM),
    "delete_item": ActionSpec({"path": P_DELETE}, ("path",), RiskLevel.HIGH, ("path",)),
    "delete_file": ActionSpec({"source": P_DELETE}, ("source",), RiskLevel.HIGH, ("source",)),
    "list_directory": ActionSpec({"directory": P_READ}, ("directory",), RiskLevel.LOW),
    "find_files": ActionSpec({"directory": P_READ, "pattern": TEXT, "extension": TEXT, "recursive": ANY}, ("directory",), RiskLevel.LOW),
    "open_in_explorer": ActionSpec({"path": P_READ}, ("path",), RiskLevel.LOW),
    "exists": ActionSpec({"path": P_READ}, ("path",), RiskLevel.LOW),
    "verify": ActionSpec({"path": P_READ}, ("path",), RiskLevel.LOW),
    "verify_research_pdf": ActionSpec({"path": P_READ}, ("path",), RiskLevel.LOW),
    "verify_research_document": ActionSpec({"path": P_READ}, ("path",), RiskLevel.LOW),
    "save_document": ActionSpec({"parent": P_WRITE, "name": NAME, "content": BYTES}, ("parent", "name", "content"), RiskLevel.MEDIUM),
    "collect_research_sources": ActionSpec({"query": TEXT, "max_results": INT}, ("query",), RiskLevel.LOW),
    "open_application": ActionSpec({"name": APP}, ("name",), RiskLevel.MEDIUM),
    "open_url": ActionSpec({"url": URL}, ("url",), RiskLevel.LOW),
    "search_web": ActionSpec({"query": TEXT}, ("query",), RiskLevel.LOW),
    "research_web": ActionSpec({"query": TEXT, "max_results": INT}, ("query",), RiskLevel.LOW),
    "download_file": ActionSpec({"url": URL, "download_dir": P_WRITE}, ("url", "download_dir"), RiskLevel.MEDIUM),
    "generate_research_pdf": ActionSpec({"topic": TEXT, "title": TEXT, "sources": ANY, "goal": TEXT, "format": TEXT}, (), RiskLevel.LOW),
    # Undo steps (run only by the UndoService, always through this gate)
    "restore_item": ActionSpec({"path": P_WRITE}, ("path",), RiskLevel.MEDIUM),
    "discard_created": ActionSpec({"path": P_WRITE, "expected_mtime": ANY}, ("path",), RiskLevel.MEDIUM, ("path",)),
    # OrganizerAgent
    "preview_organization": ActionSpec({"directory": P_READ, "mode": TEXT, "categories": ANY}, ("directory",), RiskLevel.LOW),
    "organize_directory": ActionSpec({"directory": P_WRITE, "mode": TEXT, "categories": ANY}, ("directory",), RiskLevel.MEDIUM),
    # DuplicateAgent
    "find_duplicates": ActionSpec({"directory": P_READ, "recursive": ANY, "min_size_kb": ANY}, ("directory",), RiskLevel.LOW),
    "remove_duplicates": ActionSpec({"files": L_DELETE, "keep": L_READ, "directory": P_READ}, ("files",), RiskLevel.HIGH, ("files",)),
    # DocumentAgent
    "summarize_document": ActionSpec({"path": P_READ, "max_sentences": INT}, ("path",), RiskLevel.LOW),
    "ask_document": ActionSpec({"path": P_READ, "question": TEXT, "max_passages": INT}, ("path", "question"), RiskLevel.LOW),
    "compare_documents": ActionSpec({"path_a": P_READ, "path_b": P_READ}, ("path_a", "path_b"), RiskLevel.LOW),
    # SystemAgent (read-only)
    "system_health": ActionSpec({}, (), RiskLevel.LOW),
    "folder_size_report": ActionSpec({"directory": P_READ, "top": INT}, ("directory",), RiskLevel.LOW),
    # SearchAgent
    "search_file_contents": ActionSpec({"keyword": TEXT, "directory": P_READ, "time_limit": ANY}, ("keyword", "directory"),
                                       RiskLevel.LOW),
    "smart_search": ActionSpec({"directory": P_READ, "extensions": ANY, "name_contains": TEXT,
                                "modified_within_days": ANY, "older_than_days": ANY, "min_size_mb": ANY,
                                "max_size_mb": ANY, "recursive": ANY, "limit": ANY}, ("directory",), RiskLevel.LOW),
    # MediaAgent: local songs need read access to the music folder; YouTube needs the internet.
    "play_music": ActionSpec({"query": TEXT, "directory": P_READ, "fallback_url": URL, "shuffle": ANY}, ("directory",), RiskLevel.LOW),
    "play_youtube": ActionSpec({"query": TEXT}, ("query",), RiskLevel.LOW),
    "media_control": ActionSpec({"command": TEXT}, ("command",), RiskLevel.LOW),
    # ApplicationAgent
    "list_applications": ActionSpec({"contains": TEXT}, (), RiskLevel.LOW),
    # SettingsAgent (the user's own settings; no administrator rights)
    "set_volume": ActionSpec({"level": ANY, "change": ANY, "mute": ANY}, (), RiskLevel.LOW),
    "set_brightness": ActionSpec({"level": ANY, "change": ANY}, (), RiskLevel.LOW),
    "set_dark_mode": ActionSpec({"enabled": ANY}, ("enabled",), RiskLevel.LOW),
    "open_settings_page": ActionSpec({"page": TEXT}, ("page",), RiskLevel.LOW),
    "take_screenshot": ActionSpec({"folder": P_WRITE, "delay_seconds": ANY}, ("folder",), RiskLevel.MEDIUM),
    # ReminderAgent / NotesAgent (AION's own data)
    "set_reminder": ActionSpec({"message": TEXT, "due_at": TEXT, "repeat": TEXT}, ("message", "due_at"), RiskLevel.LOW),
    "set_timer": ActionSpec({"minutes": ANY, "label": TEXT}, ("minutes",), RiskLevel.LOW),
    "list_reminders": ActionSpec({"include_done": ANY}, (), RiskLevel.LOW),
    "cancel_reminder": ActionSpec({"reminder_id": ANY, "all_pending": ANY}, (), RiskLevel.LOW),
    "restore_reminder": ActionSpec({"reminder_ids": ANY}, ("reminder_ids",), RiskLevel.LOW),
    "add_note": ActionSpec({"text": TEXT, "list_name": TEXT}, ("text",), RiskLevel.LOW),
    "show_notes": ActionSpec({"list_name": TEXT}, (), RiskLevel.LOW),
    "remove_note": ActionSpec({"note_id": ANY, "text": TEXT, "list_name": TEXT, "clear": ANY}, (), RiskLevel.LOW),
    "restore_notes": ActionSpec({"note_ids": ANY}, ("note_ids",), RiskLevel.LOW),
    # WebInfoAgent
    "get_weather": ActionSpec({"city": TEXT}, ("city",), RiskLevel.LOW),
    "open_website": ActionSpec({"url": URL}, ("url",), RiskLevel.LOW),
    "google_search": ActionSpec({"query": TEXT}, ("query",), RiskLevel.LOW),
    "current_time": ActionSpec({}, (), RiskLevel.LOW),
    "check_scam": ActionSpec({"text": TEXT, "from_clipboard": ANY}, (), RiskLevel.LOW),
    "calculate": ActionSpec({"expression": TEXT}, ("expression",), RiskLevel.LOW),
    # MessagingAgent: a message to a real person cannot be taken back, so it is always confirmed.
    "send_whatsapp": ActionSpec({"contact": TEXT, "message": TEXT, "send": ANY}, ("contact", "message"), RiskLevel.HIGH),
    "emergency_alert": ActionSpec({"send": ANY}, (), RiskLevel.HIGH),
    # Sent by the caregiver check-in only after the user agreed to it in Settings (standing consent).
    "care_alert": ActionSpec({"kind": TEXT, "label": TEXT, "asked_at": TEXT, "send": ANY}, ("kind", "label"), RiskLevel.HIGH),
    "set_emergency_contacts": ActionSpec({"names": ANY, "note": TEXT}, ("names",), RiskLevel.LOW),
    "get_emergency_contacts": ActionSpec({}, (), RiskLevel.LOW),
    "save_contact": ActionSpec({"name": TEXT, "phone": TEXT}, ("name", "phone"), RiskLevel.LOW),
    "list_contacts": ActionSpec({}, (), RiskLevel.LOW),
    "remove_contact": ActionSpec({"name": TEXT}, ("name",), RiskLevel.LOW),
}

_MAX_TEXT = 100_000
_MAX_LIST = 500


@dataclass
class PermissionRequirement:
    capability: str
    scope: str
    granted: bool

    def to_dict(self) -> dict[str, Any]:
        return {"capability": self.capability, "scope": self.scope, "granted": self.granted}


@dataclass
class SecurityDecision:
    action: str
    allowed: bool
    risk: RiskLevel
    reason: str = ""
    requirements: list[PermissionRequirement] = field(default_factory=list)
    requires_confirmation: bool = False
    confirmed: bool = False
    resolved_parameters: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return self.risk == RiskLevel.BLOCKED

    @property
    def missing(self) -> list[PermissionRequirement]:
        return [r for r in self.requirements if not r.granted]

    @property
    def status(self) -> str:
        if self.blocked:
            return "BLOCKED"
        if self.missing:
            return "PERMISSION_REQUIRED"
        if self.requires_confirmation and not self.confirmed:
            return "CONFIRMATION_REQUIRED"
        return "ALLOWED"

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "allowed": self.allowed,
            "status": self.status,
            "risk_level": self.risk.value,
            "reason": self.reason,
            "requires_confirmation": self.requires_confirmation,
            "requirements": [r.to_dict() for r in self.requirements],
            "missing_permissions": [r.to_dict() for r in self.missing],
            "warnings": self.warnings,
        }


class SecurityViolation(PermissionError):
    """Raised when the gate refuses an action. Carries the decision."""

    def __init__(self, decision: SecurityDecision) -> None:
        super().__init__(decision.reason or decision.status)
        self.decision = decision


class _Blocked(Exception):
    pass


def is_placeholder(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("__from_") and value.endswith("__")


class SecurityGate:
    def __init__(
        self,
        registry: AllowedActionRegistry,
        permissions: PermissionManager,
        audit: AuditLogger | None = None,
    ) -> None:
        self.registry = registry
        self.permissions = permissions
        self.audit = audit or AuditLogger()

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _resolve(value: Any, kind: str, param: str, structural: bool, warnings: list[str]) -> Path:
        if not isinstance(value, (str, Path)):
            raise _Blocked(f"Parameter '{param}' must be a path string")
        text = str(value)
        try:
            resolved = PathValidator.resolve_user_path(text)
        except ValueError as exc:
            raise _Blocked(f"Invalid path for '{param}': {exc}") from exc

        if PathValidator.is_protected(resolved):
            raise _Blocked(f"'{resolved}' is inside a protected system or application location")
        if kind in (P_WRITE, P_DELETE, L_WRITE, L_DELETE) and PathValidator.is_drive_root(resolved):
            raise _Blocked(f"Refusing to modify an entire drive ({resolved})")
        if structural and PathValidator.is_critical_user_root(resolved):
            raise _Blocked(f"'{resolved}' is a top-level user folder and cannot be deleted, moved or renamed")

        links = PathValidator.link_components(text)
        if links:
            if kind in (P_DELETE, L_DELETE) or (structural and kind in (P_WRITE, L_WRITE)):
                # Deleting/moving through a link would act on the link target.
                unresolved = PathValidator._unresolved_absolute(text)
                if any(PathValidator.same_path(Path(link), unresolved) for link in links):
                    raise _Blocked(f"'{text}' is a symbolic link or junction; refusing destructive operation on it")
            warnings.append(f"'{text}' passes through a link/junction and resolves to '{resolved}'")
        return resolved

    @staticmethod
    def _scope_for(path: Path, kind: str, structural: bool) -> Path:
        """Folder on which the permission is checked for this path.

        Deletion is checked on the item itself. Moving/renaming an item changes
        its containing folder, so that folder needs WRITE. Otherwise a folder is
        its own scope and a file is scoped to the folder that contains it.
        """
        if kind == P_DELETE:
            return path
        if structural:
            return path.parent
        if path.is_dir():
            return path
        if path.exists() or path.suffix:
            return path.parent
        return path

    # ------------------------------------------------------------ evaluate

    def evaluate(
        self,
        action: str,
        parameters: dict[str, Any],
        *,
        confirmed: bool = False,
        source: str = "workflow",
        workflow_id: str | None = None,
        placeholder_scopes: dict[str, str] | None = None,
        audit: bool = True,
    ) -> SecurityDecision:
        """Evaluate an action. ``placeholder_scopes`` maps a list parameter that
        still holds a ``__from_task__`` placeholder to the folder its values
        will come from (used at planning time)."""
        decision = SecurityDecision(action=action, allowed=False, risk=RiskLevel.BLOCKED, confirmed=confirmed)
        try:
            self._evaluate(decision, action, parameters or {}, placeholder_scopes or {})
        except _Blocked as exc:
            decision.risk = RiskLevel.BLOCKED
            decision.allowed = False
            decision.reason = str(exc)

        if audit:
            self._audit(decision, source, workflow_id)
        return decision

    def _evaluate(
        self,
        decision: SecurityDecision,
        action: str,
        parameters: dict[str, Any],
        placeholder_scopes: dict[str, str],
    ) -> None:
        if not self.registry.is_allowed(action) or action not in ACTION_SPECS:
            raise _Blocked(f"Action '{action}' is not allowlisted")
        rule = self.registry.get_rule(action)
        spec = ACTION_SPECS[action]

        if not isinstance(parameters, dict):
            raise _Blocked("Parameters must be an object")
        unexpected = sorted(set(parameters) - set(spec.params))
        if unexpected:
            raise _Blocked(f"Unexpected parameters for {action}: {', '.join(unexpected)}")
        missing = [p for p in spec.required if parameters.get(p) in (None, "", [])]
        if missing:
            raise _Blocked(f"Missing required parameters for {action}: {', '.join(missing)}")

        risk = spec.risk
        requirements: dict[tuple[str, str], None] = {}
        resolved: dict[str, Any] = dict(parameters)
        warnings: list[str] = decision.warnings

        for param, kind in spec.params.items():
            if param not in parameters or parameters[param] is None:
                continue
            value = parameters[param]
            structural = param in spec.structural

            if kind in (P_READ, P_WRITE, P_DELETE):
                path = self._resolve(value, kind, param, structural, warnings)
                resolved[param] = str(path)
                requirements[(_CAPABILITY_FOR_KIND[kind], str(self._scope_for(path, kind, structural)))] = None
                if PathValidator.is_sensitive(path):
                    risk = RiskLevel.highest(risk, RiskLevel.HIGH)
                    warnings.append(f"'{path.name}' looks like a credential or key file")
            elif kind in (L_READ, L_WRITE, L_DELETE):
                if is_placeholder(value):
                    folder = placeholder_scopes.get(param)
                    if folder:
                        path = self._resolve(folder, kind, param, False, warnings)
                        requirements[(_CAPABILITY_FOR_KIND[kind], str(path))] = None
                    continue
                if not isinstance(value, list):
                    raise _Blocked(f"Parameter '{param}' must be a list of paths")
                if len(value) > _MAX_LIST:
                    raise _Blocked(f"Too many paths in '{param}' (max {_MAX_LIST})")
                out = []
                for item in value:
                    item_path = item.get("path") if isinstance(item, dict) else item
                    path = self._resolve(item_path, kind, param, structural, warnings)
                    out.append(str(path))
                    # Listed files are scoped to their folder; moving them out
                    # (L_WRITE) modifies that folder.
                    item_scope = self._scope_for(path, P_READ if kind == L_READ else P_WRITE, kind != L_READ)
                    requirements[(_CAPABILITY_FOR_KIND[kind], str(item_scope))] = None
                    if PathValidator.is_sensitive(path):
                        risk = RiskLevel.highest(risk, RiskLevel.HIGH)
                        warnings.append(f"'{path.name}' looks like a credential or key file")
                resolved[param] = out
            elif kind == NAME:
                try:
                    resolved[param] = PathValidator.validate_name(value)
                except ValueError as exc:
                    raise _Blocked(str(exc)) from exc
                if PathValidator.is_sensitive(Path(str(value))):
                    risk = RiskLevel.highest(risk, RiskLevel.HIGH)
            elif kind == TEXT:
                if not isinstance(value, str):
                    raise _Blocked(f"Parameter '{param}' must be text")
                if len(value) > _MAX_TEXT:
                    raise _Blocked(f"Parameter '{param}' is too long")
            elif kind == URL:
                parsed = urlparse(str(value))
                if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                    raise _Blocked("Only public http(s) URLs are allowed")
                host = (parsed.hostname or "").lower()
                if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} or host.endswith(".local"):
                    raise _Blocked("URLs pointing at this computer or the local network are not allowed")
                # Opening any web address is internet use, whichever agent does it.
                requirements[("browser_access", GLOBAL_SCOPE)] = None
            elif kind == APP:
                if not isinstance(value, str) or not value.strip() or len(value) > 100:
                    raise _Blocked("Application name is invalid")
                if any(c in value for c in "\\/:;&|<>\"'`$%"):
                    raise _Blocked("Application must be named, not given as a path or command")
                requirements[(rule.capability, value.strip().lower())] = None
            elif kind == INT:
                if not isinstance(value, int) or not 0 < value <= 50:
                    raise _Blocked(f"Parameter '{param}' must be an integer between 1 and 50")

        # Non-file capabilities with no scoped parameter (e.g. search_web).
        if rule.capability in {"browser_access", "document_generation", "messaging"} and not any(
            cap == rule.capability for cap, _ in requirements
        ):
            requirements[(rule.capability, GLOBAL_SCOPE)] = None

        if rule.destructive:
            risk = RiskLevel.highest(risk, RiskLevel.HIGH)

        decision.risk = risk
        decision.resolved_parameters = resolved
        decision.requirements = [
            PermissionRequirement(cap, scope, self.permissions.has_permission(cap, scope))
            for cap, scope in requirements
        ]
        decision.requires_confirmation = risk == RiskLevel.HIGH
        decision.allowed = not decision.missing and (
            not decision.requires_confirmation or decision.confirmed
        )
        if decision.missing:
            decision.reason = "Missing permission: " + "; ".join(
                f"{r.capability} on {r.scope}" for r in decision.missing
            )
        elif decision.requires_confirmation and not decision.confirmed:
            decision.reason = f"{action} is HIGH risk and needs explicit confirmation"
        else:
            decision.reason = "Allowed"

    def enforce(self, action: str, parameters: dict[str, Any], **kwargs: Any) -> SecurityDecision:
        decision = self.evaluate(action, parameters, **kwargs)
        if not decision.allowed:
            raise SecurityViolation(decision)
        return decision

    # --------------------------------------------------------------- audit

    def _audit(self, decision: SecurityDecision, source: str, workflow_id: str | None) -> None:
        capability = None
        scope = None
        if decision.missing:
            capability = decision.missing[0].capability
            scope = decision.missing[0].scope
        elif decision.requirements:
            capability = decision.requirements[0].capability
            scope = decision.requirements[0].scope
        self.audit.record(
            event_type="action_evaluated",
            decision=decision.status,
            reason=decision.reason,
            action=decision.action,
            capability=capability,
            scope=scope,
            risk_level=decision.risk.value,
            source=source,
            workflow_id=workflow_id,
        )
