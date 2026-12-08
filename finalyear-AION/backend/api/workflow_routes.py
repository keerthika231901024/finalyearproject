from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.models.schemas import GoalRequest, WorkflowExecuteRequest


router = APIRouter(prefix="/api/workflow", tags=["workflow"])
log = logging.getLogger("aion.api")

_UNDO = re.compile(r"^\s*(?:please\s+)?(undo|revert|reverse|roll ?back)\b", re.IGNORECASE)


def get_services():
    from backend.main import services

    return services


def plan_payload(svc, plan, workflow_db_id: int) -> dict:
    return {
        "intent": "workflow",
        "workflow_id": plan.workflow_id,
        "workflow_db_id": workflow_db_id,
        "goal": plan.goal,
        "tasks": [t.model_dump() for t in plan.tasks],
        "required_capabilities": plan.required_capabilities,
        "missing_permissions": plan.missing_permissions,
        "risk_level": plan.risk_level,
        "blocked": plan.blocked,
    }


def make_plan(svc, goal: str, tasks: list[dict], original_goal: str) -> dict:
    plan = svc.planner.create_plan(goal, tasks)
    workflow_db_id = svc.memory.save_workflow_plan(plan, original_goal)
    svc.plans[plan.workflow_id] = (workflow_db_id, plan)
    svc.original_goals[plan.workflow_id] = original_goal
    return plan_payload(svc, plan, workflow_db_id)


def _tasks_of_workflow(svc, workflow_id: str) -> list[dict] | None:
    if workflow_id in svc.plans:
        return [t.model_dump(include={"id", "action", "agent", "parameters", "depends_on"})
                for t in svc.plans[workflow_id][1].tasks]
    for run in svc.learning.recent_runs(500):
        if run["workflow_id"] == workflow_id:
            from backend.memory.database import SessionLocal
            from backend.models.database_models import WorkflowRunRecord
            import json

            with SessionLocal() as db:
                row = db.get(WorkflowRunRecord, run["id"])
                return json.loads(row.template) if row else None
    return None


@router.post("/plan")
def plan_workflow(payload: GoalRequest, svc=Depends(get_services)):
    goal = payload.goal.strip()
    try:
        # 1. "undo" refers to the last workflow that made reversible changes.
        if _UNDO.match(goal):
            workflow_id = svc.journal.last_undoable_workflow()
            if not workflow_id:
                return {"intent": "clarify", "message": "There is nothing AION can undo yet."}
            return {"intent": "undo", "undo": svc.undo.check(workflow_id),
                    "message": "AION will reverse the changes of the last workflow."}

        # 2. Research / comparison papers belong to the research workflow (own UI and permissions).
        if svc.interpreter.is_research_goal(goal):
            return {"intent": "research", "goal": goal,
                    "message": "This is a research request; AION will research it and write a paper."}

        # 3. References to earlier results ("move them to Desktop", "open it", "do that again").
        from backend.context.conversation import ClarificationNeeded

        try:
            resolved = svc.resolver.resolve(goal)
        except ClarificationNeeded as exc:
            return {"intent": "clarify", "message": str(exc)}
        if resolved is not None:
            if resolved.goal.startswith("__repeat__:"):
                previous = resolved.goal.split(":", 1)[1]
                tasks = _tasks_of_workflow(svc, previous)
                if not tasks:
                    return {"intent": "clarify", "message": "I can no longer find the steps of the previous workflow."}
                previous_goal = next((t.goal for t in svc.conversation.turns(1)), "previous workflow")
                result = make_plan(svc, f"Repeat: {previous_goal}", tasks, goal)
            else:
                result = make_plan(svc, resolved.goal, [t.model_dump() for t in resolved.tasks], goal)
            result["context_used"] = True
            return result

        # 4. Ordinary goal.
        interpretation = svc.interpreter.interpret(goal)
        return make_plan(svc, interpretation.goal, [t.model_dump() for t in interpretation.tasks], goal)
    except Exception as e:
        log.exception("Planning failed")
        status = 422 if isinstance(e, ValueError) else 500
        raise HTTPException(status_code=status, detail=f"{type(e).__name__}: {str(e)}")


class TaskPlanRequest(BaseModel):
    goal: str = Field(min_length=1, max_length=300)
    tasks: list[dict] = Field(min_length=1, max_length=25)


@router.post("/plan-tasks")
def plan_tasks(payload: TaskPlanRequest, svc=Depends(get_services)):
    """Workflow Studio: plan an explicit task list. The planner and SecurityGate
    validate every task exactly as for interpreted goals (agents are assigned by
    the registry, not by the request)."""
    try:
        return make_plan(svc, payload.goal, payload.tasks, payload.goal)
    except Exception as e:
        status = 422 if isinstance(e, ValueError) else 500
        raise HTTPException(status_code=status, detail=f"{type(e).__name__}: {str(e)}")


@router.post("/approve")
def approve_workflow(payload: WorkflowExecuteRequest, svc=Depends(get_services)):
    if payload.workflow_id not in svc.plans:
        raise HTTPException(status_code=404, detail="Workflow plan not found")

    workflow_db_id, _ = svc.plans[payload.workflow_id]
    svc.memory.mark_workflow_approval(workflow_db_id, payload.approved)
    return {"workflow_id": payload.workflow_id, "approved": payload.approved}


@router.post("/execute")
async def execute_workflow(payload: WorkflowExecuteRequest, svc=Depends(get_services)):
    if payload.workflow_id not in svc.plans:
        raise HTTPException(status_code=404, detail="Workflow plan not found")
    if not payload.approved:
        raise HTTPException(status_code=400, detail="Approval required")

    workflow_db_id, plan = svc.plans[payload.workflow_id]

    # Approval must have been recorded through /approve; a flag in this
    # request alone is not enough.
    stored = svc.memory.get_workflow(workflow_db_id) or {}
    if not stored.get("approved"):
        raise HTTPException(status_code=409, detail="Workflow has not been approved. Call /api/workflow/approve first.")
    if plan.blocked:
        raise HTTPException(status_code=403, detail="This plan contains actions blocked by the security policy.")

    if payload.confirm_high_risk:
        confirmed = {t.id for t in plan.tasks if t.requires_confirmation}
    else:
        confirmed = set(payload.confirmed_task_ids)

    learned_id = svc.plan_learned.pop(payload.workflow_id, None)
    results = await svc.executor.execute_plan(
        workflow_db_id=workflow_db_id, plan=plan, confirmed_task_ids=confirmed,
        source="learned" if learned_id else "workflow",
    )
    if learned_id:
        svc.learning.mark_learned_run(learned_id)

    candidates = svc.learning.evaluate_learning_candidates()
    undo = svc.journal.preview(payload.workflow_id)
    return {
        "workflow_id": payload.workflow_id,
        "results": [r.model_dump() for r in results],
        "learning_candidates": candidates,
        "undoable": bool(undo),
        "undo_steps": len(undo),
    }


@router.post("/{workflow_id}/cancel")
def cancel_workflow(workflow_id: str, svc=Depends(get_services)):
    if workflow_id not in svc.plans:
        raise HTTPException(status_code=404, detail="Workflow plan not found")
    svc.executor.cancel(workflow_id)
    return {"workflow_id": workflow_id, "cancel_requested": True}


@router.get("/history")
def workflow_history(svc=Depends(get_services)):
    return svc.memory.get_history()


@router.get("/runs")
def workflow_runs(limit: int = 100, svc=Depends(get_services)):
    """Whole-workflow runs (newest first) with whether each can still be undone."""
    undoable = {h["workflow_id"]: h for h in svc.journal.history(500)}
    runs = svc.learning.recent_runs(max(1, min(limit, 500)))
    for run in runs:
        info = undoable.get(run["workflow_id"])
        run["undo_status"] = info["status"] if info else None
        run["changes"] = info["changes"] if info else 0
    return runs


@router.get("/{workflow_id}")
def workflow_detail(workflow_id: int, svc=Depends(get_services)):
    item = svc.memory.get_workflow(workflow_id)
    if not item:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return item
