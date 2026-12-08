from __future__ import annotations

from backend.agents.application_agent import ApplicationAgent
from backend.agents.browser_agent import BrowserAgent
from backend.agents.file_agent import FileAgent
from backend.agents.goal_agent import GoalAgent
from backend.agents.memory_agent import MemoryAgent
from backend.agents.planner_agent import PlannerAgent
from backend.agents.recovery_agent import RecoveryAgent
from backend.agents.research_report_agent import ResearchReportAgent


class AgentManager:
    def __init__(
        self,
        goal_agent: GoalAgent,
        planner_agent: PlannerAgent,
        file_agent: FileAgent,
        browser_agent: BrowserAgent,
        application_agent: ApplicationAgent,
        memory_agent: MemoryAgent,
        recovery_agent: RecoveryAgent,
        research_report_agent: ResearchReportAgent | None = None,
        extra_agents: list | None = None,
    ) -> None:
        self.agents = {
            goal_agent.name: goal_agent,
            planner_agent.name: planner_agent,
            file_agent.name: file_agent,
            browser_agent.name: browser_agent,
            application_agent.name: application_agent,
            memory_agent.name: memory_agent,
            recovery_agent.name: recovery_agent,
        }
        if research_report_agent is not None:
            self.agents[research_report_agent.name] = research_report_agent
        for agent in extra_agents or []:
            self.agents[agent.name] = agent

    def get(self, name: str):
        if name not in self.agents:
            raise ValueError(f"Agent '{name}' is not registered")
        return self.agents[name]

    def describe(self) -> list[dict]:
        out = []
        for name, agent in self.agents.items():
            actions = sorted(getattr(agent, "EXECUTABLE_ACTIONS", []) or [])
            doc = (agent.__class__.__doc__ or "").strip().split("\n\n")[0]
            out.append({"name": name, "description": " ".join(doc.split()), "actions": actions})
        return out
