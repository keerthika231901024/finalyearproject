from __future__ import annotations

import asyncio
import base64
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfReader

from backend.agents.browser_agent import BrowserAgent
from backend.agents.file_agent import FileAgent
from backend.agents.research_report_agent import ResearchReportAgent
from backend.automation.events import EventBus
from backend.api import research_routes
from backend.planner.task_planner import TaskPlanner
from backend.recovery.recovery_engine import RecoveryEngine
from backend.research.workflow import ResearchWorkflowService
from backend.security.action_registry import AllowedActionRegistry
from backend.security.permission_manager import PermissionManager
from backend.services.llm.interpreter import GoalInterpreter


class FakeGoalAgent:
    def understand_research_goal(self, goal: str) -> dict[str, str]:
        return GoalInterpreter(provider=None).interpret_research_goal(goal)


class FakePlannerAgent:
    def __init__(self) -> None:
        self.planner = TaskPlanner(AllowedActionRegistry())

    def plan_workflow(self, goal: str, tasks: list[dict]) -> dict:
        return self.planner.create_plan(goal, tasks).model_dump()


class FakeBrowserAgent:
    def research_web(self, query: str, max_results: int) -> dict:
        return {
            "query": query,
            "sources": [
                {
                    "title": "Example regulation overview",
                    "url": "https://example.org/regulations",
                    "summary": "The excerpt describes a public cybersecurity rule.",
                }
            ],
        }


class FakeReportAgent:
    def generate_research_pdf(self, topic: str, title: str, sources: list[dict]) -> bytes:
        assert topic and title and sources
        return b"%PDF-1.4 test report"


class FakeFileAgent:
    def save_pdf(self, parent: str, name: str, content: bytes) -> dict:
        destination = Path(parent) / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        return {"status": "COMPLETED", "path": str(destination)}

    def verify_research_pdf(self, path: str) -> dict:
        target = Path(path)
        return {
            "status": "COMPLETED" if target.is_file() and target.read_bytes().startswith(b"%PDF-") else "FAILED",
            "path": str(target),
            "verified": target.is_file() and target.read_bytes().startswith(b"%PDF-"),
        }


class FakeAgentManager:
    def __init__(self) -> None:
        self.agents = {
            "GoalAgent": FakeGoalAgent(),
            "PlannerAgent": FakePlannerAgent(),
            "BrowserAgent": FakeBrowserAgent(),
            "ResearchReportAgent": FakeReportAgent(),
            "FileAgent": FakeFileAgent(),
        }

    def get(self, name: str):
        if name == "RecoveryAgent":
            raise AssertionError("Successful test flow should not require recovery")
        return self.agents[name]


class FakeMemory:
    def __init__(self) -> None:
        self.saved_plans = []
        self.executions = []

    def save_workflow_plan(self, plan, original_goal: str) -> int:
        self.saved_plans.append((plan, original_goal))
        return 42

    def record_execution(self, workflow_id: int, action: str, result) -> None:
        self.executions.append((workflow_id, action, result.status.value))

    def mark_workflow_approval(self, workflow_id: int, approved: bool) -> None:
        pass


class FakePermissions:
    def __init__(self) -> None:
        self.granted = False
        self.grants = []

    def has_permission(self, capability: str, scope: str) -> bool:
        return self.granted and capability == "file_access"

    def grant(self, capability: str, scopes: list[str]) -> list:
        self.granted = True
        self.grants.append((capability, scopes))
        return []


class FakeLearning:
    def evaluate_learning_candidates(self) -> list[dict]:
        return []


class RecordingEvents(EventBus):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[dict] = []

    async def publish(self, workflow_id: str, payload: dict) -> None:
        self.messages.append(payload)
        await super().publish(workflow_id, payload)


def test_research_goal_extracts_subject_and_preserves_generic_interpretation() -> None:
    interpreter = GoalInterpreter(provider=None)
    intent = interpreter.interpret_research_goal(
        "Research cybersecurity regulations, create a well-structured PDF, "
        "and save it to my Downloads folder."
    )

    assert intent["topic"] == "cybersecurity regulations"
    assert intent["title"] == "Cybersecurity Regulations: An Evidence-Based Review"
    assert interpreter.interpret("Create a folder called AION_Demo in Downloads").tasks[0].action == "create_folder"


def test_report_agent_generates_a_pdf_with_references() -> None:
    pdf = ResearchReportAgent().generate_research_pdf(
        "cybersecurity regulations",
        [
            {
                "title": "Example regulations",
                "url": "https://example.org/rules",
                "summary": "A summary of the example public regulations.",
            }
        ],
    )

    assert pdf.startswith(b"%PDF-")
    assert len(pdf) > 500
    text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(pdf)).pages)
    # Phase II: IEEE-style research paper structure with numbered references.
    for section in (
        "Abstract",
        "Index Terms",
        "INTRODUCTION",
        "METHODOLOGY",
        "CONCLUSION",
        "REFERENCES",
        "https://example.org/rules",
    ):
        assert section in text


def test_file_agent_saves_and_verifies_pdf_without_overwriting(tmp_path: Path) -> None:
    agent = FileAgent(permission_manager=PermissionManager())
    pdf = b"%PDF-1.4 test document"

    saved = agent.save_pdf(str(tmp_path), "research.pdf", pdf)
    assert saved["status"] == "COMPLETED"
    assert Path(saved["path"]).read_bytes() == pdf
    assert agent.verify_research_pdf(saved["path"])["verified"]

    conflict = agent.save_pdf(str(tmp_path), "research.pdf", b"%PDF-1.4 replacement")
    assert conflict["status"] == "FAILED"
    assert Path(saved["path"]).read_bytes() == pdf


def test_browser_agent_extracts_public_search_results_without_opening_them(monkeypatch) -> None:
    target = base64.urlsafe_b64encode(b"https://example.org/rules").decode().rstrip("=")
    html = f"""
      <ul>
        <li class="b_algo">
          <h2><a href="https://www.bing.com/ck/a?u=a1{target}">Example <strong>source</strong></a></h2>
          <div class="b_caption"><p>A public source excerpt.</p></div>
        </li>
      </ul>
    """

    class Response:
        text = html

        def raise_for_status(self) -> None:
            pass

    def fake_get(url: str, **kwargs):
        assert url.startswith("https://www.bing.com/search?q=cybersecurity")
        assert "User-Agent" in kwargs["headers"]
        return Response()

    monkeypatch.setattr("backend.agents.browser_agent.httpx.get", fake_get)
    result = BrowserAgent().research_web("cybersecurity regulations")

    assert result["sources"] == [
        {
            "title": "Example source",
            "url": "https://example.org/rules",
            "summary": "A public source excerpt.",
        }
    ]


def test_research_workflow_waits_for_downloads_permission_then_saves_and_verifies(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    memory = FakeMemory()
    permissions = FakePermissions()
    events = RecordingEvents()
    planner_agent = FakePlannerAgent()
    service = ResearchWorkflowService(
        agent_manager=FakeAgentManager(),
        planner_agent=planner_agent,
        memory=memory,
        permissions=permissions,
        learning=FakeLearning(),
        recovery=RecoveryEngine(),
        events=events,
    )

    planned = service.start(
        "Research cybersecurity regulations and create a PDF in Downloads."
    )
    assert len(planned["tasks"]) == 4
    assert memory.saved_plans

    waiting = asyncio.run(service.execute(planned["workflow_id"]))
    assert waiting["status"] == "AWAITING_PERMISSION"
    assert waiting["stage"] == "REQUESTING_PERMISSION"
    assert waiting["stage_status"] == "AWAITING_PERMISSION"
    assert waiting["permission"]["capability"] == "file_access"
    assert waiting["saved_path"] is None
    assert not list((tmp_path / "Downloads").glob("*.pdf"))

    completed = asyncio.run(service.authorize(planned["workflow_id"], permanent=False))
    assert completed["status"] == "COMPLETED"
    assert completed["saved_path"] == str(tmp_path / "Downloads" / Path(completed["saved_path"]).name)
    assert Path(completed["saved_path"]).read_bytes().startswith(b"%PDF-")
    assert permissions.grants == []
    assert [event["stage"] for event in events.messages if event["status"] == "RUNNING"] == [
        "RESEARCHING",
        "COLLECTING_INFORMATION",
        "GENERATING_PDF",
        "REQUESTING_PERMISSION",
        "SAVING_TO_DOWNLOADS",
        "VERIFYING",
    ]
    assert events.messages[-1]["saved_path"] == completed["saved_path"]
    assert all(execution[2] == "COMPLETED" for execution in memory.executions)


def test_research_api_exposes_additive_routes_and_feature_toggle(monkeypatch) -> None:
    class FakeResearchApi:
        def start(self, goal: str) -> dict:
            return {"workflow_id": "research-1", "goal": goal, "status": "PLANNED"}

        async def execute(self, workflow_id: str) -> dict:
            return {"workflow_id": workflow_id, "status": "COMPLETED"}

        async def authorize(self, workflow_id: str, permanent: bool) -> dict:
            return {"workflow_id": workflow_id, "status": "COMPLETED", "permanent": permanent}

        async def cancel(self, workflow_id: str) -> dict:
            return {"workflow_id": workflow_id, "status": "CANCELLED"}

        def get(self, workflow_id: str) -> dict:
            return {"workflow_id": workflow_id, "status": "COMPLETED"}

    app = FastAPI()
    app.include_router(research_routes.router)
    app.dependency_overrides[research_routes.get_services] = lambda: SimpleNamespace(
        research=FakeResearchApi()
    )
    client = TestClient(app)

    assert client.get("/api/research/status").status_code == 200
    assert client.post(
        "/api/research/plan",
        json={"goal": "Research cybersecurity regulations"},
    ).status_code == 200
    assert client.post("/api/research/research-1/execute").status_code == 200
    assert client.post(
        "/api/research/research-1/authorize",
        json={"permanent": False},
    ).status_code == 200
    assert client.post("/api/research/research-1/cancel").status_code == 200
    assert client.get("/api/research/research-1").status_code == 200

    monkeypatch.setattr(research_routes.settings, "research_enabled", False)
    assert client.get("/api/research/status").json() == {"enabled": False}
    assert client.post(
        "/api/research/plan",
        json={"goal": "Research cybersecurity regulations"},
    ).status_code == 404
