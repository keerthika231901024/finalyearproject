from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from backend.agents.agent_manager import AgentManager
from backend.automation.events import EventBus
from backend.memory.memory_manager import MemoryManager
from backend.models.schemas import ExecutionResult, ExecutionStatus, TaskModel, WorkflowPlan
from backend.recovery.recovery_engine import RecoveryEngine
from backend.security.action_registry import AllowedActionRegistry
from backend.security.permission_manager import PermissionManager
from backend.security.security_gate import SecurityGate, is_placeholder


log = logging.getLogger("aion.executor")

# Seconds an agent call may take before the task is reported as timed out.
DEFAULT_TIMEOUT = 300.0
ACTION_TIMEOUTS = {
    "collect_research_sources": 240.0, "research_web": 240.0, "find_duplicates": 600.0,
    "folder_size_report": 120.0, "smart_search": 120.0, "system_health": 30.0,
    "open_application": 30.0, "open_in_explorer": 30.0,
}


class TaskFailed(RuntimeError):
    """An agent reported failure in its structured result."""

    def __init__(self, message: str, payload: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.payload = payload or {}


class AutomationExecutor:
    """Runs an approved workflow plan task by task.

    Every task is re-validated by the SecurityGate immediately before it runs
    (after placeholders such as ``__from_task_1__`` are filled in with verified
    results of earlier tasks), so the actual paths acted on are the ones that
    were checked.
    """

    def __init__(
        self,
        agent_manager: AgentManager,
        permission_manager: PermissionManager,
        action_registry: AllowedActionRegistry,
        memory: MemoryManager,
        recovery: RecoveryEngine,
        event_bus: EventBus,
        gate: SecurityGate | None = None,
        journal=None,
    ) -> None:
        self.agent_manager = agent_manager
        self.permission_manager = permission_manager
        self.action_registry = action_registry
        self.memory = memory
        self.recovery = recovery
        self.event_bus = event_bus
        self.gate = gate or SecurityGate(action_registry, permission_manager)
        self._cancelled: set[str] = set()
        self.journal = journal
        # Called after every workflow run: fn(workflow_db_id, plan, results, duration, source)
        self.listeners: list[Callable[..., None]] = []
        self.active: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------ control

    def cancel(self, workflow_id: str) -> None:
        self._cancelled.add(workflow_id)

    @staticmethod
    def _files_from_output(output: dict[str, Any]) -> list[str]:
        if isinstance(output.get("files"), list):
            return [f["path"] if isinstance(f, dict) else str(f) for f in output["files"]]
        details = output.get("details") or {}
        return [f["path"] if isinstance(f, dict) else str(f) for f in details.get("files", [])]

    def _fill_placeholders(self, params: dict[str, Any], outputs: dict[str, dict]) -> dict[str, Any]:
        filled = dict(params)
        for key, value in params.items():
            if is_placeholder(value):
                source_task = value[len("__from_"):-2]
                if source_task not in outputs:
                    raise TaskFailed(f"Task '{source_task}' did not produce a result for '{key}'")
                filled[key] = self._files_from_output(outputs[source_task])
        return filled

    @staticmethod
    def _check_payload(payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {"result": payload}
        status = str(payload.get("status", "")).upper()
        if status == "FAILED":
            raise TaskFailed(payload.get("error") or payload.get("message") or "Task failed", payload)
        if status == "PARTIAL":
            raise TaskFailed("Only part of the operation succeeded", payload)
        return payload

    async def _publish(self, plan: WorkflowPlan, event: dict[str, Any]) -> None:
        await self.event_bus.publish(plan.workflow_id, {"workflow_id": plan.workflow_id, **event})

    # ---------------------------------------------------------- execution

    async def execute_plan(
        self,
        workflow_db_id: int,
        plan: WorkflowPlan,
        confirmed_task_ids: set[str] | None = None,
        source: str = "workflow",
    ) -> list[ExecutionResult]:
        confirmed_task_ids = confirmed_task_ids or set()
        results: list[ExecutionResult] = []
        outputs: dict[str, dict] = {}
        failed_tasks: set[str] = set()
        total = len(plan.tasks)
        started = time.perf_counter()
        self._cancelled.discard(plan.workflow_id)
        self.active[plan.workflow_id] = {"workflow_id": plan.workflow_id, "goal": plan.goal, "total": total,
                                         "done": 0, "source": source, "started": time.time()}

        await self._publish(plan, {"type": "workflow", "status": "RUNNING", "total": total, "completed": 0,
                                   "message": f"Starting workflow with {total} task(s)"})

        for index, task in enumerate(plan.tasks):
            if plan.workflow_id in self._cancelled:
                result = self._result(task, ExecutionStatus.CANCELLED, "Cancelled by user", 0.0)
                results.append(result)
                self.memory.record_execution(workflow_db_id, task.action, result)
                continue

            blocked_by = [dep for dep in task.depends_on if dep in failed_tasks]
            if blocked_by:
                result = self._result(task, ExecutionStatus.CANCELLED,
                                      f"Skipped because {', '.join(blocked_by)} did not complete", 0.0)
                results.append(result)
                failed_tasks.add(task.id)
                self.memory.record_execution(workflow_db_id, task.action, result)
                await self._publish(plan, self._event(result, len(results), total))
                continue

            result = await self._run_task(plan, task, outputs, task.id in confirmed_task_ids, source)
            self.memory.record_execution(workflow_db_id, task.action, result)
            results.append(result)
            if plan.workflow_id in self.active:
                self.active[plan.workflow_id]["done"] = len(results)
            await self._publish(plan, self._event(result, len(results), total))

            if result.status == ExecutionStatus.FAILED:
                failed_tasks.add(task.id)
                # Stop the workflow: later tasks may depend on this state even
                # without declaring it. Remaining tasks are reported as cancelled.
                for remaining in plan.tasks[index + 1:]:
                    skipped = self._result(remaining, ExecutionStatus.CANCELLED,
                                           f"Not run because {task.id} failed", 0.0)
                    results.append(skipped)
                    self.memory.record_execution(workflow_db_id, remaining.action, skipped)
                break

        succeeded = sum(r.status in (ExecutionStatus.COMPLETED, ExecutionStatus.RECOVERED) for r in results)
        final = "COMPLETED" if succeeded == total else (
            "CANCELLED" if plan.workflow_id in self._cancelled else "FAILED")
        self._cancelled.discard(plan.workflow_id)
        self.active.pop(plan.workflow_id, None)
        duration = time.perf_counter() - started
        undoable = bool(self.journal and self.journal.preview(plan.workflow_id))
        await self._publish(plan, {
            "type": "workflow", "status": final, "total": total, "completed": succeeded,
            "duration": round(duration, 3), "undoable": undoable,
            "message": f"Workflow {final.lower()}: {succeeded}/{total} task(s) succeeded",
        })
        for listener in self.listeners:
            try:
                listener(workflow_db_id, plan, results, duration, source)
            except Exception:  # noqa: BLE001 - a listener must never break execution
                log.exception("Workflow listener failed")
        return results

    def _journal(self, plan: WorkflowPlan, task: TaskModel, params: dict[str, Any], payload: dict[str, Any]) -> None:
        if not self.journal or not isinstance(payload, dict):
            return
        try:
            self.journal.record(plan.workflow_id, task.id, task.action, params, payload, plan.goal)
        except Exception:  # noqa: BLE001
            log.exception("Could not write undo journal entry")

    async def _call_agent(self, agent, action: str, params: dict[str, Any]) -> Any:
        timeout = ACTION_TIMEOUTS.get(action, DEFAULT_TIMEOUT)
        try:
            return await asyncio.wait_for(asyncio.to_thread(agent.execute, action, params), timeout)
        except asyncio.TimeoutError as exc:
            raise TaskFailed(f"{action} did not finish within {int(timeout)} seconds") from exc

    async def _run_task(
        self,
        plan: WorkflowPlan,
        task: TaskModel,
        outputs: dict[str, dict],
        confirmed: bool,
        source: str,
    ) -> ExecutionResult:
        start = time.perf_counter()
        agent_name = task.agent
        try:
            agent_name = self.action_registry.get_rule(task.action).agent
        except ValueError:
            pass
        await self._publish(plan, {"type": "task", "task_id": task.id, "action": task.action,
                                   "agent": agent_name, "status": "RUNNING",
                                   "message": f"Running {task.action}"})

        try:
            params = self._fill_placeholders(task.parameters, outputs)
        except TaskFailed as exc:
            return self._result(task, ExecutionStatus.FAILED, str(exc), time.perf_counter() - start,
                                error=str(exc), agent=agent_name)

        decision = self.gate.evaluate(task.action, params, confirmed=confirmed,
                                      source=source, workflow_id=plan.workflow_id)
        if not decision.allowed:
            # Security refusals are never "recovered" automatically.
            return self._result(task, ExecutionStatus.FAILED, decision.reason, time.perf_counter() - start,
                                error=decision.reason, agent=agent_name, security=decision.to_dict())

        agent = None
        try:
            agent = self.agent_manager.get(agent_name)
            payload = await self._call_agent(agent, task.action, decision.resolved_parameters)
            payload = self._check_payload(payload)
            outputs[task.id] = payload
            self._journal(plan, task, decision.resolved_parameters, payload)
            return self._result(task, ExecutionStatus.COMPLETED,
                                payload.get("message") or f"{task.action} completed",
                                time.perf_counter() - start, agent=agent_name,
                                security=decision.to_dict(), output=payload)
        except Exception as exc:
            if isinstance(exc, TaskFailed) and exc.payload:
                # Part of the work may have happened (e.g. 3 of 5 files moved): keep it undoable.
                self._journal(plan, task, decision.resolved_parameters, exc.payload)
            recovery = self.recovery.recover(task.action, decision.resolved_parameters, str(exc))
            status = ExecutionStatus.FAILED
            if agent is not None and recovery.get("status") == "RECOVERED" and recovery.get("retry"):
                # One bounded retry after a successful corrective step.
                try:
                    payload = await self._call_agent(agent, task.action, decision.resolved_parameters)
                    payload = self._check_payload(payload)
                    outputs[task.id] = payload
                    self._journal(plan, task, decision.resolved_parameters, payload)
                    recovery["retry_result"] = "COMPLETED"
                    status = ExecutionStatus.RECOVERED
                except Exception as retry_exc:  # noqa: BLE001
                    recovery["retry_result"] = f"FAILED: {retry_exc}"
            return self._result(task, status, recovery.get("message", "Execution failed"),
                                time.perf_counter() - start, error=str(exc), agent=agent_name,
                                recovery=recovery, security=decision.to_dict(),
                                output=getattr(exc, "payload", None))

    # ------------------------------------------------------------ helpers

    def _result(
        self,
        task: TaskModel,
        status: ExecutionStatus,
        message: str,
        elapsed: float,
        *,
        error: str | None = None,
        agent: str | None = None,
        recovery: dict | None = None,
        security: dict | None = None,
        output: dict | None = None,
    ) -> ExecutionResult:
        return ExecutionResult(
            task_id=task.id,
            action=task.action,
            status=status,
            agent=agent or task.agent,
            message=str(message),
            execution_time=elapsed,
            error=error,
            recovery=recovery,
            risk_level=(security or {}).get("risk_level"),
            security=security,
            output=output,
        )

    @staticmethod
    def _event(result: ExecutionResult, done: int, total: int) -> dict[str, Any]:
        return {
            "type": "task",
            "task_id": result.task_id,
            "action": result.action,
            "agent": result.agent,
            "status": result.status.value,
            "message": result.message,
            "error": result.error,
            "recovery": result.recovery,
            "risk_level": result.risk_level,
            "duration": round(result.execution_time, 3),
            "processed": done,
            "total": total,
        }
