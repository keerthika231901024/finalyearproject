from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ExecutionStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    RECOVERED = "RECOVERED"
    CANCELLED = "CANCELLED"


class TaskModel(BaseModel):
    id: str
    action: str
    agent: str
    parameters: Dict[str, Any] = Field(default_factory=dict)
    depends_on: List[str] = Field(default_factory=list)
    requires_confirmation: bool = False
    risk_level: Optional[str] = None
    security_status: Optional[str] = None
    security_reason: Optional[str] = None


class GoalInterpretation(BaseModel):
    goal: str
    tasks: List[TaskModel]


class WorkflowPlan(BaseModel):
    workflow_id: str
    goal: str
    tasks: List[TaskModel]
    required_capabilities: Dict[str, List[str]]
    risk_level: Optional[str] = None
    missing_permissions: List[Dict[str, Any]] = Field(default_factory=list)
    blocked: bool = False


class ExecutionResult(BaseModel):
    task_id: str
    status: ExecutionStatus
    agent: str
    message: str
    execution_time: float
    error: Optional[str] = None
    recovery: Optional[Dict[str, Any]] = None
    action: Optional[str] = None
    risk_level: Optional[str] = None
    security: Optional[Dict[str, Any]] = None
    output: Optional[Dict[str, Any]] = None


class GoalRequest(BaseModel):
    goal: str


class WorkflowExecuteRequest(BaseModel):
    workflow_id: str
    approved: bool = False
    # HIGH-risk tasks (e.g. deletion) run only if their ids are listed here,
    # or if confirm_high_risk is set after the user saw the confirmation dialog.
    confirmed_task_ids: List[str] = Field(default_factory=list)
    confirm_high_risk: bool = False


class PermissionGrantRequest(BaseModel):
    capability: str
    scopes: List[str] = Field(min_length=1, max_length=50)
    mode: str = "grant"
    persistent: bool = True
    ttl_minutes: Optional[int] = Field(default=None, ge=1, le=1440)


class FileActionRequest(BaseModel):
    """Body for the direct file API when a HIGH-risk action must be confirmed."""

    confirm: bool = False


class ResearchGoalRequest(BaseModel):
    goal: str = Field(min_length=8, max_length=1500)


class ResearchAuthorizationRequest(BaseModel):
    permanent: bool = False
