from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from backend.models.schemas import PermissionGrantRequest
from backend.security.security_gate import ACTION_SPECS


router = APIRouter(prefix="/api", tags=["system"])


def get_services():
    from backend.main import services

    return services


@router.get("/health")
def health():
    return {"status": "ok", "service": "AION"}


@router.get("/system/context")
def get_context(svc=Depends(get_services)):
    return svc.context.collect()


# PERMISSION ENDPOINTS

@router.get("/permissions")
def get_permissions(svc=Depends(get_services)):
    """Get all current permissions (including expiry and active state)."""
    return svc.permissions.get_permissions()


@router.post("/permissions/request")
def request_permissions(action: str, path: str, svc=Depends(get_services)):
    """
    Check if an action requires permission.

    Returns PERMISSION_GRANTED, or PERMISSION_REQUIRED with the requirement.
    """
    required = svc.permissions.get_required_permission(action, path)
    if required:
        return {"status": "PERMISSION_REQUIRED", "requirement": required}
    return {"status": "PERMISSION_GRANTED"}


@router.post("/permissions/grant")
def grant_permissions(payload: PermissionGrantRequest, svc=Depends(get_services)):
    """Grant permissions for given scopes (persistent or temporary)."""
    try:
        result = svc.permissions.grant(
            payload.capability, payload.scopes, persistent=payload.persistent, ttl_minutes=payload.ttl_minutes
        )
    except ValueError as exc:
        svc.audit.record(event_type="permission_grant", decision="DENIED", reason=str(exc),
                         capability=payload.capability, scope=", ".join(payload.scopes), source="api")
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    svc.audit.record(
        event_type="permission_grant",
        decision="GRANTED" if payload.persistent else "GRANTED_TEMPORARY",
        reason=f"ttl_minutes={payload.ttl_minutes}" if not payload.persistent else "persistent",
        capability=payload.capability,
        scope=", ".join(payload.scopes),
        source="api",
    )
    return result


@router.post("/permissions/revoke")
def revoke_permissions(payload: PermissionGrantRequest, svc=Depends(get_services)):
    """Revoke permissions for given scopes."""
    result = svc.permissions.revoke(payload.capability, payload.scopes)
    svc.audit.record(event_type="permission_revoke", decision="REVOKED", capability=payload.capability,
                     scope=", ".join(payload.scopes), source="api")
    return result


@router.post("/permissions/{permission_id}/revoke")
def revoke_permission_by_id(permission_id: int, svc=Depends(get_services)):
    result = svc.permissions.revoke_by_id(permission_id)
    svc.audit.record(event_type="permission_revoke", decision="REVOKED", reason=f"id={permission_id}", source="api")
    return result


# SECURITY ENDPOINTS

@router.get("/security/audit")
def security_audit(limit: int = Query(200, ge=1, le=1000), decision: Optional[str] = None,
                   svc=Depends(get_services)):
    """Security audit history, newest first."""
    return svc.audit.list_events(limit=limit, decision=decision)


@router.get("/security/actions")
def security_actions(svc=Depends(get_services)):
    """Allowlisted actions with their capability, agent and base risk level."""
    actions = []
    for item in svc.registry.list_actions():
        spec = ACTION_SPECS.get(item["action"])
        actions.append({**item, "risk_level": spec.risk.value if spec else "BLOCKED",
                        "parameters": sorted(spec.params) if spec else []})
    return actions


@router.post("/security/evaluate")
def security_evaluate(action: str = Body(...), parameters: dict[str, Any] = Body(default_factory=dict),
                      svc=Depends(get_services)):
    """Dry-run the security gate for an action without executing it."""
    return svc.gate.evaluate(action, parameters, source="api-dry-run").to_dict()


# FILE OPERATION ENDPOINTS
#
# These are direct API entry points. They pass through the same SecurityGate
# as workflow execution: unknown actions and protected paths are BLOCKED (403),
# missing permissions are refused (403) and HIGH-risk actions need confirm=true
# (409 until confirmed).

def _run_file_action(svc, action: str, params: dict[str, Any], confirm: bool = False) -> dict:
    decision = svc.gate.evaluate(action, params, confirmed=confirm, source="api")
    if decision.blocked or decision.missing:
        raise HTTPException(status_code=403, detail=decision.to_dict())
    if decision.requires_confirmation and not confirm:
        raise HTTPException(status_code=409, detail=decision.to_dict())
    file_agent = svc.executor.agent_manager.get("FileAgent")
    result = file_agent.execute(action, decision.resolved_parameters)
    if isinstance(result, dict):
        result.setdefault("risk_level", decision.risk.value)
    return result


@router.post("/file/create-folder")
def create_folder(parent: str, name: str, svc=Depends(get_services)):
    """Create a folder. Requires WRITE (file_access) on the parent folder."""
    return _run_file_action(svc, "create_folder", {"parent": parent, "name": name})


@router.post("/file/create-file")
def create_file(parent: str, name: str, content: str = "", svc=Depends(get_services)):
    """Create a file. Requires WRITE (file_access) on the parent folder."""
    return _run_file_action(svc, "create_file", {"parent": parent, "name": name, "content": content})


@router.post("/file/rename")
def rename_item(source: str, new_name: str, svc=Depends(get_services)):
    """Rename a file or folder. Requires WRITE on the containing folder."""
    return _run_file_action(svc, "rename_item", {"source": source, "new_name": new_name})


@router.post("/file/move")
def move_item(source: str, destination: str, svc=Depends(get_services)):
    """Move a file or folder. Requires WRITE on both source and destination folders."""
    return _run_file_action(svc, "move_item", {"source": source, "destination": destination})


@router.post("/file/combine")
def combine_files(files: list[str], destination_directory: str, output_name: str | None = None,
                  svc=Depends(get_services)):
    """Combine multiple PDFs into a single file. READ on inputs, WRITE on destination."""
    params: dict[str, Any] = {"files": files, "destination_directory": destination_directory}
    if output_name:
        params["output_name"] = output_name
    return _run_file_action(svc, "combine_files", params)


@router.post("/file/copy")
def copy_item(source: str, destination: str, svc=Depends(get_services)):
    """Copy a file or folder. Requires READ on source and WRITE on destination."""
    return _run_file_action(svc, "copy_item", {"source": source, "destination": destination})


@router.delete("/file")
def delete_item(path: str, confirm: bool = False, svc=Depends(get_services)):
    """
    Move a file or folder to the Recycle Bin.

    HIGH risk: requires DELETE (file_delete) permission and confirm=true.
    """
    return _run_file_action(svc, "delete_item", {"path": path}, confirm=confirm)


@router.get("/file/list")
def list_directory(path: str, svc=Depends(get_services)):
    """List directory contents. Requires READ."""
    return _run_file_action(svc, "list_directory", {"directory": path})


@router.get("/file/find")
def find_files(path: str, pattern: Optional[str] = None, svc=Depends(get_services)):
    """Find files matching a pattern ("pdf", "*.txt", "exp*.pdf"). Requires READ."""
    params: dict[str, Any] = {"directory": path}
    if pattern:
        params["pattern"] = pattern
    return _run_file_action(svc, "find_files", params)


@router.post("/file/open-explorer")
def open_in_explorer(path: str, svc=Depends(get_services)):
    """Open a path in Windows File Explorer. Requires READ."""
    return _run_file_action(svc, "open_in_explorer", {"path": path})


@router.get("/file/exists")
def file_exists(path: str, svc=Depends(get_services)):
    """Check if a file or folder exists. Requires READ."""
    return _run_file_action(svc, "exists", {"path": path})
