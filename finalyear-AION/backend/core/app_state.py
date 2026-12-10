from __future__ import annotations

from dataclasses import dataclass, field

from backend.agents.agent_manager import AgentManager
from backend.automation.events import EventBus
from backend.automation.executor import AutomationExecutor
from backend.core.context_engine import ContextEngine
from backend.learning.learning_engine import LearningEngine
from backend.services.llm.interpreter import GoalInterpreter
from backend.memory.database import init_db
from backend.memory.memory_manager import MemoryManager
from backend.planner.task_planner import TaskPlanner
from backend.recovery.recovery_engine import RecoveryEngine
from backend.research.workflow import ResearchWorkflowService
from backend.security.action_registry import AllowedActionRegistry
from backend.security.audit import AuditLogger
from backend.security.permission_manager import PermissionManager
from backend.security.security_gate import SecurityGate


@dataclass
class AIONServices:
    interpreter: GoalInterpreter
    planner: TaskPlanner
    memory: MemoryManager
    learning: LearningEngine
    permissions: PermissionManager
    registry: AllowedActionRegistry
    executor: AutomationExecutor
    context: ContextEngine
    events: EventBus
    research: ResearchWorkflowService
    gate: SecurityGate
    audit: AuditLogger
    agents: object = None
    journal: object = None
    undo: object = None
    conversation: object = None
    resolver: object = None
    scheduler: object = None
    reminders: object = None
    care: object = None
    voice: object = None
    plans: dict[str, tuple[int, object]] = field(default_factory=dict)
    # workflow_id -> what the user actually typed (for context memory)
    original_goals: dict[str, str] = field(default_factory=dict)
    # workflow_id -> learned workflow id, when a plan came from a learned shortcut
    plan_learned: dict[str, int] = field(default_factory=dict)


def build_services() -> AIONServices:
    init_db()
    registry = AllowedActionRegistry()
    memory = MemoryManager()
    permissions = PermissionManager()
    audit = AuditLogger()
    gate = SecurityGate(registry, permissions, audit)
    recovery = RecoveryEngine()
    event_bus = EventBus()

    interpreter = GoalInterpreter()
    planner = TaskPlanner(registry, gate)

    from backend.agents.application_agent import ApplicationAgent
    from backend.agents.browser_agent import BrowserAgent
    from backend.agents.file_agent import FileAgent
    from backend.agents.goal_agent import GoalAgent
    from backend.agents.memory_agent import MemoryAgent
    from backend.agents.planner_agent import PlannerAgent
    from backend.agents.recovery_agent import RecoveryAgent
    from backend.agents.research_report_agent import ResearchReportAgent
    from backend.agents.document_agent import DocumentAgent
    from backend.agents.duplicate_agent import DuplicateAgent
    from backend.agents.organizer_agent import OrganizerAgent
    from backend.agents.search_agent import SearchAgent
    from backend.agents.system_agent import SystemAgent
    from backend.automation.undo_journal import UndoJournal, UndoService
    from backend.context.conversation import ConversationMemory, ReferenceResolver
    from backend.scheduler.scheduler import WorkflowScheduler
    from backend.agents.media_agent import MediaAgent
    from backend.agents.notes_agent import NotesAgent
    from backend.agents.reminder_agent import ReminderAgent, ReminderService
    from backend.agents.settings_agent import SettingsAgent
    from backend.agents.web_info_agent import WebInfoAgent
    from backend.agents.messaging_agent import MessagingAgent
    from backend.agents.scam_agent import ScamAgent
    from backend.services.notifier import WindowsNotifier
    from backend.services.voice import VoiceService

    manager = AgentManager(
        goal_agent=GoalAgent(interpreter),
        planner_agent=PlannerAgent(planner),
        file_agent=FileAgent(permissions),
        browser_agent=BrowserAgent(),
        application_agent=ApplicationAgent(),
        memory_agent=MemoryAgent(memory),
        recovery_agent=RecoveryAgent(recovery),
        research_report_agent=ResearchReportAgent(),
        extra_agents=[OrganizerAgent(), DuplicateAgent(), DocumentAgent(), SystemAgent(), SearchAgent(),
                      MediaAgent(), SettingsAgent(), ReminderAgent(), NotesAgent(), WebInfoAgent(),
                      MessagingAgent(), ScamAgent()],
    )
    journal = UndoJournal()

    executor = AutomationExecutor(
        agent_manager=manager,
        permission_manager=permissions,
        action_registry=registry,
        memory=memory,
        recovery=recovery,
        event_bus=event_bus,
        gate=gate,
        journal=journal,
    )

    learning = LearningEngine(memory)
    context = ContextEngine()
    research = ResearchWorkflowService(
        agent_manager=manager,
        planner_agent=manager.get("PlannerAgent"),
        memory=memory,
        permissions=permissions,
        learning=learning,
        recovery=recovery,
        events=event_bus,
    )

    research.journal = journal
    conversation = ConversationMemory()
    scheduler = WorkflowScheduler(learning, planner, memory, executor)

    services = AIONServices(
        interpreter=interpreter,
        planner=planner,
        memory=memory,
        learning=learning,
        permissions=permissions,
        registry=registry,
        executor=executor,
        context=context,
        events=event_bus,
        research=research,
        gate=gate,
        audit=audit,
        agents=manager,
        journal=journal,
        undo=UndoService(journal, gate, manager),
        conversation=conversation,
        resolver=ReferenceResolver(conversation),
        scheduler=scheduler,
        reminders=ReminderService(event_bus, WindowsNotifier()),
        voice=VoiceService(),
    )
    from backend.services.care import CareService

    services.care = CareService(event_bus, gate, manager, WindowsNotifier())
    services.reminders.listeners.append(services.care.on_reminders)

    def after_run(workflow_db_id, plan, results, duration, source):
        goal = services.original_goals.pop(plan.workflow_id, plan.goal)
        if source != "evaluation":
            learning.record_run(workflow_db_id, plan, results, duration, source)
        if source in ("workflow", "assistant", "learned"):
            conversation.record_results(goal, plan.workflow_id, results)

    executor.listeners.append(after_run)
    research.listeners.append(
        lambda goal, path, wf: conversation.record(goal, wf, "Research document saved",
                                                   [path] if path else [], [])
    )
    return services
