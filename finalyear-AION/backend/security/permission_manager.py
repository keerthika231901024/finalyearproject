from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from sqlalchemy import select

from backend.automation.path_validator import PathValidator
from backend.memory.database import SessionLocal
from backend.models.database_models import PermissionRecord


# Capability vocabulary.
#   file_read    READ   list/find/inspect/open
#   file_access  WRITE  create/rename/move/copy (legacy name; also implies READ)
#   file_delete  DELETE delete/recycle (never implied by any other grant)
FILE_READ = "file_read"
FILE_WRITE = "file_access"
FILE_DELETE = "file_delete"
FILE_CAPABILITIES = {FILE_READ, FILE_WRITE, FILE_DELETE}
KNOWN_CAPABILITIES = FILE_CAPABILITIES | {
    "browser_access",
    "application_access",
    "document_generation",
    "microphone_access",
    "messaging",  # WhatsApp messages to saved contacts (each message is still confirmed)
}

# A grant of the key capability also satisfies the listed capabilities.
_IMPLIES = {
    FILE_WRITE: {FILE_READ},
}

GLOBAL_SCOPE = "global"


class PermissionManager:
    """Capability- and scope-based permission store (least privilege).

    * File capabilities are scoped to a folder; a grant covers that folder and
      everything beneath it (checked on canonical, case-insensitive paths).
    * Grants may be persistent or temporary (with an expiry time).
    * DELETE is a separate capability and is never implied by WRITE.
    """

    # Map file actions to the READ/WRITE/DELETE capability they need.
    ACTION_CAPABILITY_MAP = {
        "create_folder": "WRITE",
        "create_file": "WRITE",
        "save_pdf": "WRITE",
        "rename_item": "WRITE",
        "move_item": "WRITE",
        "move_file": "WRITE",
        "move_files": "WRITE",
        "copy_item": "WRITE",
        "delete_item": "DELETE",
        "list_directory": "READ",
        "find_files": "READ",
        "combine_files": "WRITE",
        "open_in_explorer": "READ",
        "exists": "READ",
        "verify_research_pdf": "READ",
    }
    _LEVEL_TO_CAPABILITY = {"READ": FILE_READ, "WRITE": FILE_WRITE, "DELETE": FILE_DELETE}

    # ----------------------------------------------------------- normalising

    @staticmethod
    def normalize_scope(capability: str, scope: str) -> str:
        if capability in FILE_CAPABILITIES and scope != GLOBAL_SCOPE:
            return PathValidator.normalize_path(PathValidator.resolve_user_path(scope))
        return (scope or GLOBAL_SCOPE).strip().lower() if capability == "application_access" else (scope or GLOBAL_SCOPE).strip()

    @staticmethod
    def _validate_grant_scope(capability: str, scope: str) -> None:
        if capability not in FILE_CAPABILITIES:
            return
        if scope == GLOBAL_SCOPE:
            raise ValueError("File permissions must name a folder; a global file grant is not allowed.")
        path = Path(scope)
        if PathValidator.is_drive_root(path):
            raise ValueError(f"Refusing to grant {capability} on an entire drive ({scope}).")
        if PathValidator.is_protected(path):
            raise ValueError(f"Refusing to grant {capability} on protected location {scope}.")

    @staticmethod
    def _is_active(row: PermissionRecord, now: datetime) -> bool:
        if not row.granted:
            return False
        expires_at = getattr(row, "expires_at", None)
        return expires_at is None or expires_at > now

    # --------------------------------------------------------------- queries

    def get_permissions(self, include_expired: bool = True) -> list[dict]:
        """Get all permissions."""
        now = datetime.utcnow()
        with SessionLocal() as db:
            rows = db.execute(select(PermissionRecord)).scalars().all()
            result = []
            for r in rows:
                expires_at = getattr(r, "expires_at", None)
                expired = expires_at is not None and expires_at <= now
                if expired and not include_expired:
                    continue
                result.append(
                    {
                        "id": r.id,
                        "resource_path": r.scope,
                        "scope": r.scope,
                        "capability": r.capability,
                        "granted": r.granted,
                        "active": self._is_active(r, now),
                        "persistent": bool(getattr(r, "persistent", True)),
                        "expires_at": expires_at.isoformat() if expires_at else None,
                        "expired": expired,
                        "updated_at": r.updated_at.isoformat(),
                    }
                )
            return result

    def grant(
        self,
        capability: str,
        scopes: list[str],
        persistent: bool = True,
        ttl_minutes: int | None = None,
    ) -> list[dict]:
        """Grant permissions for given scopes.

        ``persistent=False`` creates a temporary grant that expires after
        ``ttl_minutes`` (default 30).
        """
        if capability not in KNOWN_CAPABILITIES:
            raise ValueError(f"Unknown capability: {capability}")
        expires_at = None
        if not persistent:
            minutes = ttl_minutes if ttl_minutes and ttl_minutes > 0 else 30
            expires_at = datetime.utcnow() + timedelta(minutes=min(minutes, 24 * 60))

        normalized = [self.normalize_scope(capability, s) for s in scopes]
        for scope in normalized:
            self._validate_grant_scope(capability, scope)

        with SessionLocal() as db:
            for scope in normalized:
                row = self._find_row(db, capability, scope)
                now = datetime.utcnow()
                if row:
                    row.granted = True
                    row.persistent = persistent
                    row.expires_at = expires_at
                    row.updated_at = now
                else:
                    db.add(
                        PermissionRecord(
                            capability=capability,
                            scope=scope,
                            granted=True,
                            persistent=persistent,
                            expires_at=expires_at,
                            updated_at=now,
                        )
                    )
            db.commit()
        return self.get_permissions()

    def revoke(self, capability: str, scopes: list[str]) -> list[dict]:
        """Revoke permissions for given scopes."""
        with SessionLocal() as db:
            for scope in scopes:
                try:
                    normalized = self.normalize_scope(capability, scope)
                except ValueError:
                    normalized = scope
                for candidate in {scope, normalized}:
                    row = self._find_row(db, capability, candidate)
                    if row:
                        row.granted = False
                        row.updated_at = datetime.utcnow()
            db.commit()
        return self.get_permissions()

    def revoke_by_id(self, permission_id: int) -> list[dict]:
        with SessionLocal() as db:
            row = db.get(PermissionRecord, permission_id)
            if row:
                row.granted = False
                row.updated_at = datetime.utcnow()
                db.commit()
        return self.get_permissions()

    @staticmethod
    def _find_row(db, capability: str, scope: str) -> PermissionRecord | None:
        rows = db.execute(
            select(PermissionRecord).where(PermissionRecord.capability == capability)
        ).scalars().all()
        for row in rows:
            if row.scope == scope:
                return row
        if capability in FILE_CAPABILITIES:
            for row in rows:
                try:
                    if PathValidator.same_path(Path(row.scope), Path(scope)):
                        return row
                except Exception:
                    continue
        return None

    def has_permission(self, capability: str, scope: str) -> bool:
        """Check if a permission is granted (directly, via a parent folder,
        or via a capability that implies it)."""
        satisfying = {capability} | {
            cap for cap, implied in _IMPLIES.items() if capability in implied
        }
        now = datetime.utcnow()

        with SessionLocal() as db:
            rows = [
                r
                for r in db.execute(
                    select(PermissionRecord).where(PermissionRecord.capability.in_(satisfying))
                ).scalars().all()
                if self._is_active(r, now)
            ]
        if not rows:
            return False

        if capability not in FILE_CAPABILITIES:
            wanted = (scope or GLOBAL_SCOPE).strip()
            if capability == "application_access":
                wanted = wanted.lower()
            return any(r.scope in {wanted, GLOBAL_SCOPE} for r in rows)

        if scope == GLOBAL_SCOPE:
            return False
        try:
            target = PathValidator.resolve_user_path(scope)
        except Exception:
            return False
        for row in rows:
            if row.scope == GLOBAL_SCOPE:
                continue
            try:
                if PathValidator.is_within(target, Path(row.scope)):
                    return True
            except Exception:
                continue
        return False

    # ------------------------------------------------- legacy action helpers

    def check_action_permission(self, action: str, path: str) -> bool:
        """Check if a file action is permitted on a path (deny unknown actions)."""
        level = self.ACTION_CAPABILITY_MAP.get(action)
        if not level:
            return False
        return self.has_permission(self._LEVEL_TO_CAPABILITY[level], path)

    def get_required_permission(self, action: str, path: str) -> Optional[dict]:
        """Get the required permission for an action if not already granted."""
        level = self.ACTION_CAPABILITY_MAP.get(action)
        if not level:
            return None
        capability = self._LEVEL_TO_CAPABILITY[level]
        if self.has_permission(capability, path):
            return None

        try:
            normalized_path = PathValidator.normalize_path(PathValidator.resolve_user_path(path))
        except Exception:
            normalized_path = path

        return {
            "action": action,
            "path": normalized_path,
            "capability": capability,
            "level": level,
            "message": f"{action} requires {level} permission on "
            f"{PathValidator.get_relative_display_path(Path(normalized_path))}",
        }
