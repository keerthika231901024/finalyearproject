from backend.planner.task_planner import TaskPlanner
from backend.security.action_registry import AllowedActionRegistry


def test_task_planner_builds_capabilities():
    planner = TaskPlanner(AllowedActionRegistry())
    plan = planner.create_plan(
        goal="organize",
        tasks=[
            {
                "id": "1",
                "action": "find_files",
                "agent": "FileAgent",
                "parameters": {"directory": "C:/Users/test/Downloads", "extension": ".pdf"},
            }
        ],
    )
    # Phase II: READ is separated from WRITE, so a read-only search needs file_read.
    assert "file_read" in plan.required_capabilities
    assert plan.tasks[0].risk_level == "LOW"
