"""The learning engine counts whole workflow runs (not individual tasks)."""

from types import SimpleNamespace

from backend.learning.learning_engine import LearningEngine, signature_of
from backend.memory.memory_manager import MemoryManager
from backend.models.schemas import ExecutionResult, ExecutionStatus, TaskModel


def _plan(goal: str, folder: str = "Reports"):
    tasks = [TaskModel(id="task_1", action="create_folder", agent="FileAgent",
                       parameters={"parent": "C:/tmp/x", "name": folder})]
    return SimpleNamespace(workflow_id=f"wf-{goal}-{folder}", goal=goal, tasks=tasks)


def _ok():
    return [ExecutionResult(task_id="task_1", status=ExecutionStatus.COMPLETED, agent="FileAgent",
                            message="ok", execution_time=0.1)]


def test_candidate_needs_three_successful_runs_of_the_same_pattern():
    engine = LearningEngine(MemoryManager())
    plan = _plan("Create Reports folder", "Reports_learn")
    engine.record_run(None, plan, _ok(), 0.2)
    engine.record_run(None, plan, _ok(), 0.2)
    sig = signature_of([t.model_dump() for t in plan.tasks])
    assert sig not in {c["signature"] for c in engine.evaluate_learning_candidates()}
    engine.record_run(None, plan, _ok(), 0.2)
    candidates = {c["signature"]: c for c in engine.evaluate_learning_candidates()}
    assert sig in candidates
    assert candidates[sig]["execution_count"] == 3  # runs, not tasks


def test_save_and_dismiss():
    engine = LearningEngine(MemoryManager())
    plan = _plan("Create Archive folder", "Archive_learn")
    for _ in range(3):
        engine.record_run(None, plan, _ok(), 0.1)
    sig = signature_of([t.model_dump() for t in plan.tasks])
    saved = engine.save_signature(sig, "My archive shortcut")
    assert saved["name"] == "My archive shortcut"
    assert saved["actions"] == ["create_folder"]
    assert sig not in {c["signature"] for c in engine.evaluate_learning_candidates()}
    assert any(item["id"] == saved["id"] for item in engine.list_learned())
    assert engine.forget(saved["id"])

    other = _plan("Create Misc folder", "Misc_learn")
    for _ in range(3):
        engine.record_run(None, other, _ok(), 0.1)
    other_sig = signature_of([t.model_dump() for t in other.tasks])
    engine.dismiss(other_sig)
    assert other_sig not in {c["signature"] for c in engine.evaluate_learning_candidates()}
