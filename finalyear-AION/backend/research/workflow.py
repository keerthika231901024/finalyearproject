from __future__ import annotations

import asyncio
import inspect
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable
from uuid import uuid4

from backend.agents.agent_manager import AgentManager
from backend.automation.events import EventBus
from backend.automation.path_validator import PathValidator
from backend.learning.learning_engine import LearningEngine
from backend.memory.memory_manager import MemoryManager
from backend.models.schemas import ExecutionResult, ExecutionStatus, TaskModel, WorkflowPlan
from backend.recovery.recovery_engine import RecoveryEngine
from backend.security.permission_manager import PermissionManager


logger = logging.getLogger(__name__)

FRIENDLY_LOCATIONS = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop"}


@dataclass
class ResearchRun:
    goal: str
    topic: str
    title: str
    plan: WorkflowPlan
    workflow_db_id: int
    downloads_path: str            # final output folder (name kept for API compatibility)
    output_name: str
    base_path: str = ""            # existing folder the permission is requested for
    folder: str | None = None      # new sub-folder to create, if requested
    output_format: str = "pdf"
    comparison: list[str] | None = None
    status: str = "PLANNED"
    sources: list[dict[str, Any]] = field(default_factory=list)
    collection: dict[str, Any] = field(default_factory=dict)
    pdf_bytes: bytes | None = None  # generated document bytes (PDF or DOCX)
    saved_path: str | None = None
    error: str | None = None
    stage: str = "GOAL_UNDERSTOOD"
    stage_status: str = "COMPLETED"
    message: str = "Goal understood and research workflow planned."
    permission: dict[str, str] | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def location_label(self) -> str:
        return PathValidator.get_relative_display_path(Path(self.downloads_path)) or self.downloads_path


class ResearchWorkflowService:
    """Coordinates the research-to-document workflow using AION's agents.

    Goal -> Planner -> BrowserAgent (multi-source collection) ->
    ResearchReportAgent (IEEE-style paper) -> permission check ->
    FileAgent (create folder, save, verify) -> memory and learning.
    """

    def __init__(
        self,
        agent_manager: AgentManager,
        planner_agent: Any,
        memory: MemoryManager,
        permissions: PermissionManager,
        learning: LearningEngine,
        recovery: RecoveryEngine,
        events: EventBus,
    ) -> None:
        self.agent_manager = agent_manager
        self.planner_agent = planner_agent
        self.memory = memory
        self.permissions = permissions
        self.learning = learning
        self.recovery = recovery
        self.events = events
        self.runs: dict[str, ResearchRun] = {}
        self.journal = None  # UndoJournal, set by app_state
        # fn(goal, saved_path, workflow_id) after a verified save (context memory)
        self.listeners: list[Any] = []

    def _journal(self, run: "ResearchRun", task_id: str, action: str, result: dict[str, Any]) -> None:
        if self.journal is None:
            return
        try:
            self.journal.record(run.plan.workflow_id, task_id, action, {}, result, run.plan.goal)
        except Exception:  # noqa: BLE001
            logger.exception("Could not journal research output")

    @staticmethod
    def _output_name(topic: str, token: str, extension: str = "pdf") -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60]
        return f"{slug or 'research'}-report-{token[:8]}.{extension}"

    def start(self, goal: str) -> dict[str, Any]:
        intent = self.agent_manager.get("GoalAgent").understand_research_goal(goal)
        topic = intent["topic"]
        title = intent["title"]
        output_format = intent.get("format") or "pdf"
        location = FRIENDLY_LOCATIONS.get((intent.get("location") or "downloads").lower(), "Downloads")
        base_path = Path.home() / location
        folder = intent.get("folder")
        if folder:
            folder = PathValidator.validate_name(folder)
        output_dir = base_path / folder if folder else base_path

        token = uuid4().hex
        output_name = self._output_name(topic, token, output_format)
        save_action = "save_pdf" if output_format == "pdf" else "save_document"
        verify_action = "verify_research_pdf" if output_format == "pdf" else "verify_research_document"
        where = f"{location}/{folder}" if folder else location
        workflow_goal = f"Research {topic} and create a {output_format.upper()} report in {where}"

        task_definitions: list[dict[str, Any]] = [
            {
                "id": "research",
                "action": "research_web",
                "agent": "BrowserAgent",
                "parameters": {"query": topic, "max_results": 10},
            },
            {
                "id": "generate_pdf",
                "action": "generate_research_pdf",
                "agent": "ResearchReportAgent",
                "parameters": {"topic": topic, "title": title, "sources": "__from_research__",
                               "format": output_format},
                "depends_on": ["research"],
            },
        ]
        if folder and not output_dir.is_dir():
            task_definitions.append({
                "id": "create_folder",
                "action": "create_folder",
                "agent": "FileAgent",
                "parameters": {"parent": str(base_path), "name": folder},
                "depends_on": ["generate_pdf"],
            })
        task_definitions += [
            {
                "id": "save_pdf",
                "action": save_action,
                "agent": "FileAgent",
                "parameters": {"parent": str(output_dir), "name": output_name,
                               "content": "__generated_document__"},
                "depends_on": [task_definitions[-1]["id"]],
            },
            {
                "id": "verify_pdf",
                "action": verify_action,
                "agent": "FileAgent",
                "parameters": {"path": str(output_dir / output_name)},
                "depends_on": ["save_pdf"],
            },
        ]
        plan = WorkflowPlan.model_validate(
            self.planner_agent.plan_workflow(workflow_goal, task_definitions)
        )
        workflow_db_id = self.memory.save_workflow_plan(plan, goal)
        run = ResearchRun(
            goal=goal.strip(),
            topic=topic,
            title=title,
            plan=plan,
            workflow_db_id=workflow_db_id,
            downloads_path=str(output_dir),
            output_name=output_name,
            base_path=str(base_path),
            folder=folder,
            output_format=output_format,
            comparison=intent.get("comparison"),
        )
        self.runs[plan.workflow_id] = run
        return self._public_state(run)

    def get(self, workflow_id: str) -> dict[str, Any] | None:
        run = self.runs.get(workflow_id)
        return self._public_state(run) if run else None

    @staticmethod
    def _public_state(run: ResearchRun) -> dict[str, Any]:
        return {
            "workflow_id": run.plan.workflow_id,
            "goal": run.goal,
            "topic": run.topic,
            "title": run.title,
            "comparison": run.comparison,
            "status": run.status,
            "stage": run.stage,
            "stage_status": run.stage_status,
            "message": run.message,
            "permission": run.permission,
            "downloads_path": run.downloads_path,
            "output_dir": run.downloads_path,
            "output_name": run.output_name,
            "output_format": run.output_format,
            "saved_path": run.saved_path,
            "error": run.error,
            "sources": [
                {k: s.get(k) for k in ("title", "url", "kind", "year", "venue", "provider")}
                for s in run.sources
            ],
            "collection": {k: v for k, v in run.collection.items() if k != "keywords"},
            "tasks": [task.model_dump() for task in run.plan.tasks],
            "required_capabilities": run.plan.required_capabilities,
        }

    def _task(self, run: ResearchRun, task_id: str) -> TaskModel | None:
        return next((t for t in run.plan.tasks if t.id == task_id), None)

    async def _publish(
        self,
        run: ResearchRun,
        stage: str,
        status: str,
        message: str,
        **extra: Any,
    ) -> None:
        run.stage = stage
        run.stage_status = status
        run.message = message
        if "permission" in extra:
            run.permission = extra["permission"]
        await self.events.publish(
            run.plan.workflow_id,
            {"stage": stage, "status": status, "message": message, **extra},
        )

    def _record(
        self,
        run: ResearchRun,
        task: TaskModel,
        status: ExecutionStatus,
        message: str,
        error: str | None = None,
    ) -> None:
        self.memory.record_execution(
            run.workflow_db_id,
            task.action,
            ExecutionResult(
                task_id=task.id,
                status=status,
                agent=task.agent,
                message=message,
                execution_time=0,
                error=error,
            ),
        )

    async def _perform(
        self,
        run: ResearchRun,
        task: TaskModel,
        operation: Callable[[], Awaitable[Any]],
        recovery_parameters: dict[str, Any],
    ) -> Any:
        try:
            result = await operation()
        except Exception as exc:
            error_message = str(exc).strip() or repr(exc) or type(exc).__name__
            recovery = self.recovery.recover(task.action, recovery_parameters, error_message)
            if recovery.get("retry"):
                try:
                    result = await operation()
                except Exception as retry_error:
                    retry_message = (
                        str(retry_error).strip()
                        or repr(retry_error)
                        or type(retry_error).__name__
                    )
                    self._record(run, task, ExecutionStatus.FAILED, retry_message, retry_message)
                    raise RuntimeError(
                        f"{task.action} failed after recovery retry: {retry_message}"
                    ) from retry_error
                self._record(
                    run,
                    task,
                    ExecutionStatus.RECOVERED,
                    recovery.get("message", "Recovered after one safe retry."),
                )
                return result

            self._record(run, task, ExecutionStatus.FAILED, error_message, error_message)
            raise RuntimeError(f"{task.action} failed: {error_message}") from exc

        self._record(run, task, ExecutionStatus.COMPLETED, "Completed successfully.")
        return result

    def _collect(self, run: ResearchRun) -> dict[str, Any]:
        browser_agent = self.agent_manager.get("BrowserAgent")
        if not hasattr(browser_agent, "collect_research_sources"):
            return browser_agent.research_web(query=run.topic, max_results=6)
        if not run.comparison:
            return browser_agent.collect_research_sources(query=run.topic, max_results=10)
        # Comparison paper: research each subject separately, then merge.
        merged: list[dict[str, Any]] = []
        seen: set[str] = set()
        collection: dict[str, Any] = {"subjects": {}, "candidates": 0, "rejected_irrelevant": 0,
                                      "duplicates_removed": 0, "providers": {}, "keywords": []}
        for subject in run.comparison:
            part = browser_agent.collect_research_sources(query=subject, max_results=6)
            info = part.get("collection", {})
            collection["subjects"][subject] = info.get("retained", len(part.get("sources", [])))
            for key in ("candidates", "rejected_irrelevant", "duplicates_removed"):
                collection[key] += int(info.get(key, 0) or 0)
            collection["providers"].update(info.get("providers", {}))
            collection["keywords"] += [k for k in info.get("keywords", []) if k not in collection["keywords"]]
            collection["retrieved_at"] = info.get("retrieved_at")
            for source in part.get("sources", []):
                key = (source.get("url") or source.get("title") or "").lower()
                if key in seen:
                    collection["duplicates_removed"] += 1
                    continue
                seen.add(key)
                merged.append(source)
        collection["retained"] = len(merged)
        return {"sources": merged, "collection": collection}

    def _generate(self, run: ResearchRun) -> bytes:
        report_agent = self.agent_manager.get("ResearchReportAgent")
        method = (report_agent.generate_research_docx if run.output_format == "docx"
                  else report_agent.generate_research_pdf)
        kwargs: dict[str, Any] = {"topic": run.topic, "title": run.title, "sources": run.sources}
        accepted = inspect.signature(method).parameters
        if "collection" in accepted:
            kwargs["collection"] = run.collection
        if run.comparison and "comparison" in accepted:
            kwargs["comparison"] = run.comparison
        return method(**kwargs)

    async def execute(self, workflow_id: str) -> dict[str, Any]:
        run = self.runs.get(workflow_id)
        if not run:
            raise KeyError("Research workflow not found")

        async with run.lock:
            if run.status != "PLANNED":
                raise ValueError(f"Research workflow cannot execute from status {run.status}")
            run.status = "RUNNING"
            self.memory.mark_workflow_approval(run.workflow_db_id, True)
            try:
                research_task = self._task(run, "research")
                document_task = self._task(run, "generate_pdf")
                await self._publish(run, "RESEARCHING", "RUNNING",
                                    "Searching Wikipedia, scholarly indexes (OpenAlex, arXiv) and the public web.")
                research = await self._perform(
                    run, research_task, lambda: asyncio.to_thread(self._collect, run),
                    {"query": run.topic, "max_results": 10},
                )

                run.sources = research["sources"]
                run.collection = research.get("collection", {})
                kept = run.collection.get("retained", len(run.sources))
                await self._publish(
                    run,
                    "COLLECTING_INFORMATION",
                    "RUNNING",
                    f"Retained {kept} relevant source(s) after relevance filtering and deduplication.",
                    sources=[{"title": s.get("title"), "url": s.get("url"), "kind": s.get("kind")}
                             for s in run.sources],
                )
                if not run.sources:
                    raise RuntimeError("Research produced no usable source information.")

                label = "Word document" if run.output_format == "docx" else "PDF"
                await self._publish(run, "GENERATING_PDF", "RUNNING",
                                    f"Writing the research paper with citations ({label}).")
                run.pdf_bytes = await self._perform(
                    run, document_task, lambda: asyncio.to_thread(self._generate, run),
                    {"topic": run.topic},
                )

                await self._request_download_permission(run)
                if run.status == "AWAITING_PERMISSION":
                    return self._public_state(run)
                await self._save_and_verify(run)
                return self._public_state(run)
            except Exception as exc:
                await self._fail(run, exc)
                return self._public_state(run)

    def _permission_scope(self, run: ResearchRun) -> str:
        """The existing folder that needs WRITE access (the parent of a new folder)."""
        output = Path(run.downloads_path)
        return str(output if output.is_dir() else Path(run.base_path or output.parent))

    async def _request_download_permission(self, run: ResearchRun) -> None:
        scope = self._permission_scope(run)
        where = PathValidator.get_relative_display_path(Path(scope))
        await self._publish(
            run,
            "REQUESTING_PERMISSION",
            "RUNNING",
            f"Checking permission to write the completed document to {where}.",
        )
        if self.permissions.has_permission("file_access", scope):
            await self._publish(
                run,
                "REQUESTING_PERMISSION",
                "COMPLETED",
                f"Write permission for {where} is already granted.",
            )
            return

        new_folder = f" and create the folder '{run.folder}'" if run.folder and scope != run.downloads_path else ""
        run.status = "AWAITING_PERMISSION"
        await self._publish(
            run,
            "REQUESTING_PERMISSION",
            "AWAITING_PERMISSION",
            f"Approval is required before AION writes to {where}.",
            permission={
                "action": "save_pdf",
                "path": scope,
                "capability": "file_access",
                "message": f"AION needs permission to save the generated research document in {where}{new_folder}.",
            },
        )

    async def authorize(self, workflow_id: str, permanent: bool) -> dict[str, Any]:
        run = self.runs.get(workflow_id)
        if not run:
            raise KeyError("Research workflow not found")

        async with run.lock:
            if run.status != "AWAITING_PERMISSION" or run.pdf_bytes is None:
                raise ValueError("This workflow is not waiting for permission.")
            if permanent:
                self.permissions.grant("file_access", [self._permission_scope(run)])
            run.status = "SAVING"
            run.permission = None
            await self._publish(
                run,
                "REQUESTING_PERMISSION",
                "COMPLETED",
                "Write permission was granted.",
            )
            await self._save_and_verify(run)
            return self._public_state(run)

    async def cancel(self, workflow_id: str) -> dict[str, Any]:
        run = self.runs.get(workflow_id)
        if not run:
            raise KeyError("Research workflow not found")
        async with run.lock:
            if run.status != "AWAITING_PERMISSION":
                raise ValueError("This workflow is not waiting for permission.")
            run.status = "CANCELLED"
            self.memory.mark_workflow_approval(run.workflow_db_id, False)
            await self._publish(run, "CANCELLED", "CANCELLED", "The user declined write access.")
            return self._public_state(run)

    async def _save_and_verify(self, run: ResearchRun) -> None:
        if run.pdf_bytes is None:
            raise RuntimeError("The research document has not been generated.")

        save_task = self._task(run, "save_pdf")
        verify_task = self._task(run, "verify_pdf")
        folder_task = self._task(run, "create_folder")
        file_agent = self.agent_manager.get("FileAgent")
        where = run.location_label
        await self._publish(run, "SAVING_TO_DOWNLOADS", "RUNNING", f"Saving the document to {where}.")

        async def create_folder() -> dict[str, Any]:
            if Path(run.downloads_path).is_dir():
                return {"status": "COMPLETED", "path": run.downloads_path}
            result = await asyncio.to_thread(file_agent.create_folder, parent=run.base_path, name=run.folder)
            if result.get("status") != "COMPLETED":
                raise OSError(result.get("error") or "The File Agent could not create the folder.")
            self._journal(run, "create_folder", "create_folder", result)
            return result

        async def save() -> dict[str, Any]:
            method = file_agent.save_pdf if run.output_format == "pdf" else file_agent.save_document
            result = await asyncio.to_thread(
                method, parent=run.downloads_path, name=run.output_name, content=run.pdf_bytes,
            )
            if result.get("status") != "COMPLETED":
                raise OSError(result.get("error") or "The File Agent could not save the document.")
            run.saved_path = result["path"]
            self._journal(run, "save_pdf", "save_pdf" if run.output_format == "pdf" else "save_document", result)
            return result

        try:
            if folder_task is not None:
                await self._perform(run, folder_task, create_folder,
                                    {"parent": run.base_path, "name": run.folder})
            await self._perform(
                run, save_task, save, {"directory": run.downloads_path, "name": run.output_name},
            )
            await self._publish(run, "SAVING_TO_DOWNLOADS", "COMPLETED", "The document was saved.")

            await self._publish(run, "VERIFYING", "RUNNING", "Verifying the saved document.")

            async def verify() -> dict[str, Any]:
                method = (file_agent.verify_research_pdf if run.output_format == "pdf"
                          else file_agent.verify_research_document)
                result = await asyncio.to_thread(method, path=run.saved_path or "")
                if result.get("status") != "COMPLETED" or not result.get("verified"):
                    raise OSError(result.get("error") or "The saved document could not be verified.")
                return result

            await self._perform(run, verify_task, verify, {"path": run.saved_path or ""})
            run.status = "COMPLETED"
            for listener in self.listeners:
                try:
                    listener(run.plan.goal, run.saved_path, run.plan.workflow_id)
                except Exception:  # noqa: BLE001
                    logger.exception("Research listener failed")
            await self._publish(
                run,
                "COMPLETED",
                "COMPLETED",
                f"Research paper created and verified at {run.saved_path}.",
                saved_path=run.saved_path,
            )
            candidates = self.learning.evaluate_learning_candidates()
            if candidates:
                await self._publish(
                    run,
                    "LEARNING",
                    "COMPLETED",
                    "AION identified a workflow pattern for possible learning.",
                    learning_candidates=candidates,
                )
        except Exception as exc:
            await self._fail(run, exc)

    async def _fail(self, run: ResearchRun, error: Exception) -> None:
        run.status = "FAILED"
        run.error = str(error)
        logger.exception(
            "Research workflow %s failed during execution",
            run.plan.workflow_id,
            exc_info=error,
        )
        await self._publish(
            run,
            "FAILED",
            "FAILED",
            f"Research workflow failed: {error}",
            error=str(error),
        )
