from __future__ import annotations

from datetime import datetime
from backend.security.crypto import EncryptedText
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.memory.database import Base


class GoalRecord(Base):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    text: Mapped[str] = mapped_column(EncryptedText, nullable=False)
    normalized_goal: Mapped[str] = mapped_column(EncryptedText, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    workflows: Mapped[list["WorkflowRecord"]] = relationship(back_populates="goal")


class WorkflowRecord(Base):
    __tablename__ = "workflows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("goals.id"), nullable=False)
    name: Mapped[str] = mapped_column(EncryptedText, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_count: Mapped[int] = mapped_column(Integer, default=0)
    success_count: Mapped[int] = mapped_column(Integer, default=0)
    failure_count: Mapped[int] = mapped_column(Integer, default=0)
    avg_execution_time: Mapped[float] = mapped_column(Float, default=0.0)
    last_execution_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    learned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    goal: Mapped[GoalRecord] = relationship(back_populates="workflows")
    tasks: Mapped[list["WorkflowTaskRecord"]] = relationship(back_populates="workflow")
    executions: Mapped[list["ExecutionHistoryRecord"]] = relationship(back_populates="workflow")


class WorkflowTaskRecord(Base):
    __tablename__ = "workflow_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    workflow_id: Mapped[int] = mapped_column(ForeignKey("workflows.id"), nullable=False)
    task_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    agent: Mapped[str] = mapped_column(String(64), nullable=False)
    parameters: Mapped[str] = mapped_column(EncryptedText, default="{}")
    ordering: Mapped[int] = mapped_column(Integer, default=0)

    workflow: Mapped[WorkflowRecord] = relationship(back_populates="tasks")


class ExecutionHistoryRecord(Base):
    __tablename__ = "execution_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    workflow_id: Mapped[int] = mapped_column(ForeignKey("workflows.id"), nullable=False)
    task_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    agent: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(EncryptedText, default="")
    execution_time: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    workflow: Mapped[WorkflowRecord] = relationship(back_populates="executions")


class PermissionRecord(Base):
    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    capability: Mapped[str] = mapped_column(String(128), index=True)
    scope: Mapped[str] = mapped_column(String(255))
    granted: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # Added by migration 1. NULL expires_at means the grant does not expire.
    persistent: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class UserPreferenceRecord(Base):
    __tablename__ = "user_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    key: Mapped[str] = mapped_column(String(128), unique=True)
    value: Mapped[str] = mapped_column(EncryptedText)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SecurityAuditEventRecord(Base):
    """Append-only record of every security decision (allowed, denied, blocked)."""

    __tablename__ = "security_audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(32), default="workflow")
    workflow_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    capability: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    decision: Mapped[str] = mapped_column(String(32), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")


class UndoJournalRecord(Base):
    """One reversible change made by a workflow task, with the steps that reverse it."""

    __tablename__ = "undo_journal"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    workflow_id: Mapped[str] = mapped_column(String(64), index=True)
    workflow_name: Mapped[str] = mapped_column(EncryptedText, default="")
    task_id: Mapped[str] = mapped_column(String(128), default="")
    action: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(EncryptedText, default="")
    # JSON list of {"action", "parameters", "description", "guard"} steps.
    inverse: Mapped[str] = mapped_column(EncryptedText, default="[]")
    reversible: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(32), default="APPLIED")  # APPLIED/UNDONE/PARTIAL/FAILED
    undone_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    undo_result: Mapped[str | None] = mapped_column(Text, nullable=True)


class WorkflowRunRecord(Base):
    """One execution of a whole workflow (the unit the learning engine counts)."""

    __tablename__ = "workflow_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    workflow_db_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    workflow_id: Mapped[str] = mapped_column(String(64), index=True)
    goal: Mapped[str] = mapped_column(EncryptedText, default="")
    signature: Mapped[str] = mapped_column(String(64), index=True)
    template: Mapped[str] = mapped_column(EncryptedText, default="[]")  # JSON task list
    source: Mapped[str] = mapped_column(String(32), default="assistant")
    status: Mapped[str] = mapped_column(String(32), default="COMPLETED")
    task_count: Mapped[int] = mapped_column(Integer, default=0)
    succeeded: Mapped[int] = mapped_column(Integer, default=0)
    duration: Mapped[float] = mapped_column(Float, default=0.0)


class LearnedWorkflowRecord(Base):
    """A workflow pattern the user chose to keep as a reusable shortcut."""

    __tablename__ = "learned_workflows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    signature: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(EncryptedText)
    goal: Mapped[str] = mapped_column(EncryptedText, default="")
    tasks: Mapped[str] = mapped_column(EncryptedText, default="[]")
    run_count: Mapped[int] = mapped_column(Integer, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ScheduleRecord(Base):
    """A learned workflow that AION runs on a timetable (never HIGH-risk tasks)."""

    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    learned_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(EncryptedText)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=1440)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_message: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)


class ConversationTurnRecord(Base):
    """What the user asked and which files/folders the result involved (context memory)."""

    __tablename__ = "conversation_turns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    goal: Mapped[str] = mapped_column(EncryptedText)
    workflow_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[str] = mapped_column(EncryptedText, default="")
    files: Mapped[str] = mapped_column(EncryptedText, default="[]")
    folders: Mapped[str] = mapped_column(EncryptedText, default="[]")


class ReminderRecord(Base):
    """A reminder or timer, fired as a Windows notification and in the app (once, or every day)."""

    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    message: Mapped[str] = mapped_column(EncryptedText)
    kind: Mapped[str] = mapped_column(String(16), default="reminder")  # reminder | timer
    due_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # local time
    status: Mapped[str] = mapped_column(String(16), default="PENDING", index=True)  # PENDING|DONE|CANCELLED
    fired_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    repeat: Mapped[str] = mapped_column(String(16), default="")  # "" (once) | "daily"


class CareCheckRecord(Base):
    """Caregiver check-in: "Did you take your tablets?" after a daily reminder, or the daily
    "Are you okay?". If nobody answers in time (and the user agreed to it) family is told."""

    __tablename__ = "care_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    kind: Mapped[str] = mapped_column(String(16))  # medicine | checkin
    reminder_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    label: Mapped[str] = mapped_column(EncryptedText)
    asked_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    reask_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deadline_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    snoozes: Mapped[int] = mapped_column(Integer, default=0)
    # WAITING | CONFIRMED | HELP | ALERTED | MISSED
    status: Mapped[str] = mapped_column(String(16), default="WAITING", index=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    answer: Mapped[str] = mapped_column(String(16), default="")
    alert_result: Mapped[str] = mapped_column(EncryptedText, default="")


class NoteRecord(Base):
    """A quick note or a list item ("shopping" list, "todo" list...)."""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    list_name: Mapped[str] = mapped_column(String(64), default="notes", index=True)
    text: Mapped[str] = mapped_column(EncryptedText)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


class ContactRecord(Base):
    """A person the user can message by name ("say hi to Amma"): name -> phone number, stored on this PC."""

    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # blind index of the normalised name
    name: Mapped[str] = mapped_column(EncryptedText)
    phone: Mapped[str] = mapped_column(EncryptedText)  # digits with country code, no "+"
