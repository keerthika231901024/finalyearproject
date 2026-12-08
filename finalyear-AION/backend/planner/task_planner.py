from __future__ import annotations

from uuid import uuid4

from backend.models.schemas import TaskModel, WorkflowPlan
from backend.security.action_registry import AllowedActionRegistry
from backend.security.risk import RiskLevel
from backend.security.security_gate import ACTION_SPECS, SecurityGate, is_placeholder


class TaskPlanner:
    """Validates interpreted tasks and attaches risk and permission needs.

    The planner never executes anything. It asks the SecurityGate (without
    writing audit events) what each task would require, so the user sees the
    exact capabilities, scopes and risk before approving.
    """

    def __init__(self, registry: AllowedActionRegistry, gate: SecurityGate | None = None) -> None:
        self.registry = registry
        self.gate = gate

    def _gate(self) -> SecurityGate:
        if self.gate is None:
            from backend.security.permission_manager import PermissionManager

            self.gate = SecurityGate(self.registry, PermissionManager())
        return self.gate

    @staticmethod
    def _placeholder_scopes(task: TaskModel, by_id: dict[str, TaskModel]) -> dict[str, str]:
        scopes: dict[str, str] = {}
        for key, value in task.parameters.items():
            if is_placeholder(value):
                source = by_id.get(value[len("__from_"):-2])
                if source:
                    folder = source.parameters.get("directory") or source.parameters.get("path")
                    if folder:
                        scopes[key] = folder
        return scopes

    def create_plan(self, goal: str, tasks: list[dict]) -> WorkflowPlan:
        task_models = [TaskModel.model_validate(task) for task in tasks]
        ids = [t.id for t in task_models]
        if len(ids) != len(set(ids)):
            raise ValueError("Task ids must be unique")
        by_id = {t.id: t for t in task_models}
        for task in task_models:
            # A task that consumes another task's output depends on it, declared or not.
            for value in task.parameters.values():
                if is_placeholder(value):
                    source = value[len("__from_"):-2]
                    if source in by_id and source not in task.depends_on:
                        task.depends_on.append(source)
        for task in task_models:
            unknown = [d for d in task.depends_on if d not in by_id]
            if unknown:
                raise ValueError(f"Task {task.id} depends on unknown task(s): {', '.join(unknown)}")
            if task.id in task.depends_on:
                raise ValueError(f"Task {task.id} cannot depend on itself")

        required_capabilities: dict[str, list[str]] = {}
        missing: list[dict] = []
        seen_missing: set[tuple[str, str]] = set()
        overall = RiskLevel.LOW
        blocked = False

        for task in task_models:
            if self.registry.is_allowed(task.action) and task.action in ACTION_SPECS:
                rule = self.registry.get_rule(task.action)
                task.agent = rule.agent  # the registry, not the LLM, decides routing
                if rule.destructive:
                    task.requires_confirmation = True

            decision = self._gate().evaluate(
                task.action,
                task.parameters,
                placeholder_scopes=self._placeholder_scopes(task, by_id),
                audit=False,
            )
            task.risk_level = decision.risk.value
            task.security_status = decision.status
            task.security_reason = decision.reason
            if decision.requires_confirmation:
                task.requires_confirmation = True
            overall = RiskLevel.highest(overall, decision.risk)
            if decision.blocked:
                blocked = True
                continue

            for req in decision.requirements:
                scopes = required_capabilities.setdefault(req.capability, [])
                if req.scope not in scopes:
                    scopes.append(req.scope)
                if not req.granted and (req.capability, req.scope) not in seen_missing:
                    seen_missing.add((req.capability, req.scope))
                    missing.append({**req.to_dict(), "task_id": task.id})

        return WorkflowPlan(
            workflow_id=uuid4().hex,
            goal=goal,
            tasks=task_models,
            required_capabilities=required_capabilities,
            risk_level=overall.value,
            missing_permissions=missing,
            blocked=blocked,
        )
