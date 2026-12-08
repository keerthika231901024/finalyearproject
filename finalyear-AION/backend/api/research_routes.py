from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from backend.core.config import settings
from backend.models.schemas import ResearchAuthorizationRequest, ResearchGoalRequest


router = APIRouter(prefix="/api/research", tags=["research"])


def get_services():
    from backend.main import services

    return services


def ensure_enabled() -> None:
    if not settings.research_enabled:
        raise HTTPException(status_code=404, detail="Autonomous Research is disabled.")


@router.get("/status")
def research_status():
    return {"enabled": settings.research_enabled}


@router.post("/plan")
def plan_research(payload: ResearchGoalRequest, svc=Depends(get_services)):
    ensure_enabled()
    if not payload.goal.strip():
        raise HTTPException(status_code=422, detail="A research goal cannot be blank.")
    try:
        return svc.research.start(payload.goal.strip())
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{workflow_id}/execute")
async def execute_research(workflow_id: str, svc=Depends(get_services)):
    ensure_enabled()
    try:
        return await svc.research.execute(workflow_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{workflow_id}/authorize")
async def authorize_research(
    workflow_id: str,
    payload: ResearchAuthorizationRequest,
    svc=Depends(get_services),
):
    ensure_enabled()
    try:
        return await svc.research.authorize(workflow_id, payload.permanent)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{workflow_id}/cancel")
async def cancel_research(workflow_id: str, svc=Depends(get_services)):
    ensure_enabled()
    try:
        return await svc.research.cancel(workflow_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{workflow_id}")
def research_status_detail(workflow_id: str, svc=Depends(get_services)):
    ensure_enabled()
    state = svc.research.get(workflow_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Research workflow not found.")
    return state
