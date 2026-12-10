"""API for AION's agent tools, undo, context memory, learning, schedules,
monitoring, agents directory and evaluation."""

from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any, Optional
from uuid import uuid4

import psutil
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from backend.memory.database import SessionLocal
from backend.models.database_models import (
    ExecutionHistoryRecord,
    SecurityAuditEventRecord,
    WorkflowRunRecord,
)

router = APIRouter(prefix="/api", tags=["features"])


def get_services():
    from backend.main import services

    return services


# ------------------------------------------------------------------ tools
#
# Direct use of an agent from the Tools pages. Same rules as the file API:
# the SecurityGate decides (403 blocked / missing permission, 409 HIGH risk
# until confirmed), and every change is journaled so it can be undone.

TOOL_ACTIONS = {
    "preview_organization", "organize_directory", "find_duplicates", "remove_duplicates",
    "summarize_document", "ask_document", "compare_documents", "system_health",
    "folder_size_report", "smart_search", "list_directory", "open_in_explorer",
    # Everyday agents (Home screen buttons)
    "play_music", "play_youtube", "media_control", "open_application", "list_applications",
    "set_volume", "set_brightness", "set_dark_mode", "open_settings_page", "take_screenshot",
    "set_reminder", "set_timer", "list_reminders", "cancel_reminder", "add_note", "show_notes", "remove_note",
    "get_weather", "open_website", "google_search", "current_time", "calculate",
    "save_contact", "list_contacts", "remove_contact", "set_emergency_contacts", "get_emergency_contacts",
    "check_scam", "search_file_contents",
}


class ToolRequest(BaseModel):
    action: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    confirm: bool = False


@router.post("/tools/run")
async def run_tool(payload: ToolRequest, svc=Depends(get_services)):
    if payload.action not in TOOL_ACTIONS:
        raise HTTPException(status_code=403, detail={"status": "BLOCKED",
                                                     "reason": f"'{payload.action}' is not available as a tool"})
    decision = svc.gate.evaluate(payload.action, payload.parameters, confirmed=payload.confirm, source="tool")
    if decision.blocked or decision.missing:
        raise HTTPException(status_code=403, detail=decision.to_dict())
    if decision.requires_confirmation and not payload.confirm:
        raise HTTPException(status_code=409, detail=decision.to_dict())
    agent = svc.agents.get(svc.registry.get_rule(payload.action).agent)
    try:
        result = await asyncio.to_thread(agent.execute, payload.action, decision.resolved_parameters)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    workflow_id = f"tool-{uuid4().hex[:12]}"
    entry = svc.journal.record(workflow_id, "tool", payload.action, decision.resolved_parameters, result,
                               f"Tool: {payload.action.replace('_', ' ')}")
    if isinstance(result, dict):
        result["risk_level"] = decision.risk.value
        result["undo_workflow_id"] = workflow_id if entry else None
    return result


# ------------------------------------------------------------------- undo

@router.get("/undo/history")
def undo_history(limit: int = 50, svc=Depends(get_services)):
    return svc.journal.history(max(1, min(limit, 200)))


@router.get("/undo/{workflow_id}")
def undo_preview(workflow_id: str, svc=Depends(get_services)):
    return svc.undo.check(workflow_id)


@router.post("/undo/{workflow_id}")
async def undo_workflow(workflow_id: str, svc=Depends(get_services)):
    check = svc.undo.check(workflow_id)
    if not check["steps"]:
        raise HTTPException(status_code=404, detail="Nothing to undo for this workflow")
    if check["missing_permissions"]:
        raise HTTPException(status_code=403, detail={"reason": "Permission needed to undo",
                                                     "missing_permissions": check["missing_permissions"]})
    result = await asyncio.to_thread(svc.undo.undo, workflow_id)
    await svc.events.publish(workflow_id, {"type": "undo", "status": result["status"], "message": result.get("message")})
    return result


# ---------------------------------------------------------------- context

@router.get("/context")
def context_state(svc=Depends(get_services)):
    return {
        "turns": svc.conversation.state(15),
        "last_files": svc.conversation.last_files()[:20],
        "last_folder": svc.conversation.last_folder(),
        "last_document": svc.conversation.last_document(),
        "environment": svc.context.collect(),
    }


@router.delete("/context")
def clear_context(svc=Depends(get_services)):
    svc.conversation.clear()
    return {"cleared": True}


# --------------------------------------------------------------- learning

class SaveLearnedRequest(BaseModel):
    signature: str
    name: Optional[str] = None


class RenameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.get("/learning/candidates")
def learning_candidates(svc=Depends(get_services)):
    return {"candidates": svc.learning.evaluate_learning_candidates(),
            "suggestions": svc.learning.proactive_suggestions()}


@router.post("/learning/learned")
def save_learned(payload: SaveLearnedRequest, svc=Depends(get_services)):
    try:
        return svc.learning.save_signature(payload.signature, payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/learning/dismiss")
def dismiss_candidate(payload: SaveLearnedRequest, svc=Depends(get_services)):
    svc.learning.dismiss(payload.signature)
    return {"dismissed": payload.signature}


@router.post("/learning/learned/{learned_id}/plan")
def plan_learned(learned_id: int, svc=Depends(get_services)):
    from backend.api.workflow_routes import make_plan

    learned = svc.learning.get_learned(learned_id)
    if not learned:
        raise HTTPException(status_code=404, detail="Learned workflow not found")
    result = make_plan(svc, learned["name"], learned["tasks"], learned["goal"] or learned["name"])
    svc.plan_learned[result["workflow_id"]] = learned_id
    return result


@router.post("/learning/learned/{learned_id}/rename")
def rename_learned(learned_id: int, payload: RenameRequest, svc=Depends(get_services)):
    item = svc.learning.rename(learned_id, payload.name)
    if not item:
        raise HTTPException(status_code=404, detail="Learned workflow not found")
    return item


@router.delete("/learning/learned/{learned_id}")
def forget_learned(learned_id: int, svc=Depends(get_services)):
    if not svc.learning.forget(learned_id):
        raise HTTPException(status_code=404, detail="Learned workflow not found")
    return {"deleted": learned_id}


# -------------------------------------------------------------- schedules

class ScheduleRequest(BaseModel):
    learned_id: int
    interval_minutes: int = Field(ge=15, le=60 * 24 * 31)
    start_in_minutes: int = Field(default=0, ge=0, le=60 * 24 * 31)


class ToggleRequest(BaseModel):
    enabled: bool


@router.get("/schedules")
def list_schedules(svc=Depends(get_services)):
    return svc.scheduler.list()


@router.post("/schedules")
def create_schedule(payload: ScheduleRequest, svc=Depends(get_services)):
    try:
        return svc.scheduler.create(payload.learned_id, payload.interval_minutes, payload.start_in_minutes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/schedules/{schedule_id}/toggle")
def toggle_schedule(schedule_id: int, payload: ToggleRequest, svc=Depends(get_services)):
    item = svc.scheduler.set_enabled(schedule_id, payload.enabled)
    if not item:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return item


@router.post("/schedules/{schedule_id}/run")
async def run_schedule_now(schedule_id: int, svc=Depends(get_services)):
    try:
        return await svc.scheduler.run_one(schedule_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/schedules/{schedule_id}")
def delete_schedule(schedule_id: int, svc=Depends(get_services)):
    if not svc.scheduler.delete(schedule_id):
        raise HTTPException(status_code=404, detail="Schedule not found")
    return {"deleted": schedule_id}


# ----------------------------------------------------------------- agents

@router.get("/agents")
def list_agents(svc=Depends(get_services)):
    from backend.security.security_gate import ACTION_SPECS

    agents = svc.agents.describe()
    actions = defaultdict(list)
    for item in svc.registry.list_actions():
        spec = ACTION_SPECS.get(item["action"])
        actions[item["agent"]].append({"action": item["action"], "risk_level": spec.risk.value if spec else None,
                                       "destructive": item["destructive"]})
    for agent in agents:
        agent["registered_actions"] = actions.get(agent["name"], [])
    return agents


# ------------------------------------------------------------- monitoring

@router.get("/monitor/overview")
def monitor_overview(svc=Depends(get_services)):
    since = datetime.utcnow() - timedelta(days=14)
    with SessionLocal() as db:
        agent_rows = db.execute(
            select(ExecutionHistoryRecord.agent, ExecutionHistoryRecord.status,
                   func.count(), func.avg(ExecutionHistoryRecord.execution_time))
            .group_by(ExecutionHistoryRecord.agent, ExecutionHistoryRecord.status)).all()
        runs = db.execute(select(WorkflowRunRecord.created_at, WorkflowRunRecord.status)
                          .where(WorkflowRunRecord.created_at >= since)).all()
        audit = db.execute(select(SecurityAuditEventRecord.decision, func.count())
                           .where(SecurityAuditEventRecord.created_at >= datetime.utcnow() - timedelta(days=1))
                           .group_by(SecurityAuditEventRecord.decision)).all()

    agents: dict[str, dict[str, Any]] = {}
    for agent, status, count, avg in agent_rows:
        a = agents.setdefault(agent, {"agent": agent, "total": 0, "completed": 0, "failed": 0, "recovered": 0,
                                      "cancelled": 0, "_time": 0.0})
        a["total"] += count
        a[status.lower()] = a.get(status.lower(), 0) + count
        a["_time"] += (avg or 0) * count
    for a in agents.values():
        a["avg_seconds"] = round(a.pop("_time") / a["total"], 3) if a["total"] else 0
        a["success_rate"] = round((a["completed"] + a["recovered"]) / a["total"], 3) if a["total"] else None

    per_day: dict[str, Counter] = defaultdict(Counter)
    for created, status in runs:
        per_day[created.date().isoformat()][status] += 1
    days = []
    for i in range(13, -1, -1):
        d = (datetime.utcnow() - timedelta(days=i)).date().isoformat()
        days.append({"date": d, "completed": per_day[d]["COMPLETED"], "failed": per_day[d]["FAILED"]})

    research_active = [
        {"workflow_id": wid, "goal": run.plan.goal, "status": run.status}
        for wid, run in svc.research.runs.items() if run.status in ("RUNNING", "WAITING_FOR_PERMISSION", "PLANNED")
    ] if hasattr(svc.research, "runs") else []
    memory = psutil.virtual_memory()
    return {
        "active": list(svc.executor.active.values()) + research_active,
        "agents": sorted(agents.values(), key=lambda a: -a["total"]),
        "runs_per_day": days,
        "security_24h": {decision: count for decision, count in audit},
        "recent_events": list(svc.events.recent)[-60:][::-1],
        "system": {"cpu": psutil.cpu_percent(interval=None), "memory": memory.percent},
        "schedules": svc.scheduler.list(),
    }


# ------------------------------------------------------------- evaluation

@router.get("/evaluation/metrics")
def evaluation_metrics(svc=Depends(get_services)):
    from backend.evaluation.metrics import collect_metrics

    return collect_metrics()


@router.post("/evaluation/run")
async def evaluation_run(svc=Depends(get_services)):
    from backend.evaluation.benchmark import run_benchmark

    return await run_benchmark(svc)


@router.get("/evaluation/latest")
def evaluation_latest():
    from backend.evaluation.benchmark import latest_report

    # null (not 404) when no benchmark has been run yet: that is a normal state.
    return latest_report()


# ---------------------------------------------------------------- voice
class VoiceSettings(BaseModel):
    language: Optional[str] = None
    replies: Optional[bool] = None
    home_city: Optional[str] = Field(default=None, max_length=80)
    hands_free: Optional[bool] = None
    engine: Optional[str] = None  # "online" (Google) | "offline" (Whisper on this PC)


class ListenRequest(BaseModel):
    language: Optional[str] = None
    # Hands-free mode waits longer for speech and gets empty text (not an error) when nothing was said.
    wait_seconds: float = Field(default=6.0, ge=2.0, le=15.0)
    quiet: bool = False


class SpeakRequest(BaseModel):
    text: str = Field(..., max_length=2000)
    force: bool = False


class ReplyRequest(BaseModel):
    """An answer to show and speak in the user's language: from an action's result, or a fixed phrase key."""
    action: Optional[str] = Field(default=None, max_length=80)
    output: Optional[dict[str, Any]] = None
    ok: bool = True
    message: str = Field(default="", max_length=2000)
    key: Optional[str] = Field(default=None, max_length=40)
    force: bool = False


def _voice_prefs() -> dict[str, Any]:
    from backend.memory.preferences import get_preference
    from backend.services.voice import DEFAULT_LANGUAGE

    return {"language": get_preference("voice_language", DEFAULT_LANGUAGE),
            "replies": get_preference("voice_replies", "0") == "1",
            "home_city": get_preference("home_city", ""),
            "hands_free": get_preference("hands_free", "0") == "1",
            "engine": get_preference("voice_engine", "online")}


@router.get("/voice/status")
def voice_status(svc=Depends(get_services)):
    from backend.services.voice import LANGUAGES

    from backend.services import offline_speech

    prefs = _voice_prefs()
    return {**prefs, "offline": offline_speech.status(), "languages": LANGUAGES, "microphone": svc.voice.microphone(),
            "voices": svc.voice.voices(), "spoken_language_available": svc.voice.has_voice_for(prefs["language"]),
            "speaking": svc.voice.speaking,
            "privacy": "Push-to-talk unless you turn on hands-free mode. Audio is kept in memory only; when speech "
                       "is detected it is recognised (by Google's speech service online, or on this PC with the "
                       "offline voice) and then discarded. "
                       "Nothing is recorded to disk. Hands-free mode listens only while the AION window is open, "
                       "shows that it is listening, and acts only on sentences that start with 'AION'."}


@router.post("/voice/settings")
def voice_settings(payload: VoiceSettings, svc=Depends(get_services)):
    from backend.memory.preferences import set_preference
    from backend.services.voice import LANGUAGES

    if payload.language is not None:
        if payload.language not in LANGUAGES:
            raise HTTPException(status_code=422, detail="Unsupported language")
        set_preference("voice_language", payload.language)
    if payload.replies is not None:
        set_preference("voice_replies", "1" if payload.replies else "0")
    if payload.home_city is not None:
        set_preference("home_city", payload.home_city.strip())
    if payload.hands_free is not None:
        set_preference("hands_free", "1" if payload.hands_free else "0")
    if payload.engine is not None:
        from backend.services import offline_speech

        if payload.engine not in {"online", "offline"}:
            raise HTTPException(status_code=422, detail="Unknown speech engine")
        if payload.engine == "offline" and not offline_speech.ready():
            raise HTTPException(status_code=422, detail="Download the offline voice first.")
        set_preference("voice_engine", payload.engine)
    return voice_status(svc)


class LocalAISettings(BaseModel):
    enabled: Optional[bool] = None
    model: Optional[str] = Field(default=None, max_length=60, pattern=r"^[\w.\-:/]+$")


_pull_state: dict[str, Any] = {"state": "idle", "error": None}


@router.get("/local-ai/status")
def local_ai_status():
    from backend.services.llm import local_ai

    return {**local_ai.status(), "pull": _pull_state}


@router.post("/local-ai/settings")
def local_ai_settings(payload: LocalAISettings):
    from backend.memory.preferences import set_preference
    from backend.services.llm import local_ai

    if payload.model is not None:
        set_preference("local_ai_model", payload.model)
    if payload.enabled is not None:
        if payload.enabled and not local_ai.status()["model_ready"]:
            raise HTTPException(status_code=422, detail="Install Ollama and download the model first.")
        set_preference("local_ai", "1" if payload.enabled else "0")
    return local_ai_status()


@router.post("/local-ai/pull")
def local_ai_pull():
    """Asks the local Ollama to download the chosen model (runs in the background)."""
    import threading

    from backend.services.llm import local_ai

    info = local_ai.status()
    if not info["running"]:
        raise HTTPException(status_code=422, detail="Ollama is not running. Install it from ollama.com and start it.")
    if _pull_state["state"] == "downloading" or info["model_ready"]:
        return local_ai_status()

    def pull() -> None:
        try:
            import httpx

            r = httpx.post(f"{local_ai.OLLAMA_URL}/api/pull", json={"model": info["model"], "stream": False},
                           timeout=3600)
            r.raise_for_status()
            _pull_state.update(state="done", error=None)
        except Exception as exc:  # noqa: BLE001
            _pull_state.update(state="error", error=f"Download failed ({exc}).")

    _pull_state.update(state="downloading", error=None)
    threading.Thread(target=pull, name="ollama-pull", daemon=True).start()
    return local_ai_status()


@router.post("/voice/offline/download")
def voice_offline_download():
    """Downloads the offline speech model (about 480 MB) once, in the background."""
    from backend.services import offline_speech

    return offline_speech.start_download()


@router.post("/voice/listen")
def voice_listen(payload: ListenRequest, svc=Depends(get_services)):
    """Push-to-talk: listens once (until the user stops speaking) and returns the words."""
    from backend.services.llm.everyday import translate_command
    from backend.services.voice import NothingHeard, VoiceError

    language = payload.language or _voice_prefs()["language"]
    try:
        heard = svc.voice.listen(language, wait_seconds=payload.wait_seconds, engine=_voice_prefs()["engine"])
    except NothingHeard as exc:
        if payload.quiet:
            return {"text": "", "language": language, "command": ""}
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except VoiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**heard, "command": translate_command(heard["text"])}


class TranslateRequest(BaseModel):
    text: str = Field(..., max_length=2000)


@router.post("/voice/translate")
def voice_translate(payload: TranslateRequest):
    """Typed Tamil/Hindi goes through the same translation as speech."""
    from backend.services.llm.everyday import translate_command

    return {"command": translate_command(payload.text)}


@router.post("/voice/stop")
def voice_stop(svc=Depends(get_services)):
    svc.voice.stop_listening()
    svc.voice.stop_speaking()
    return {"stopped": True}


def _say(svc, text: str, language: str) -> bool:
    """Speaks text; Tamil text is only spoken when a Tamil voice is installed (an English voice can't read it)."""
    from backend.services.tamil import TAMIL

    if TAMIL.search(text) and not svc.voice.has_voice_for("ta-IN"):
        return False
    svc.voice.speak(text, language)
    return True


@router.post("/voice/speak")
def voice_speak(payload: SpeakRequest, svc=Depends(get_services)):
    prefs = _voice_prefs()
    if not (prefs["replies"] or payload.force):
        return {"spoken": False, "reason": "Spoken replies are off"}
    return {"spoken": _say(svc, payload.text, prefs["language"])}


@router.post("/voice/reply")
def voice_reply(payload: ReplyRequest, svc=Depends(get_services)):
    """The answer in the chosen language (Tamil when set), shown on screen and spoken if replies are on."""
    from backend.services.tamil import PHRASES, tamil_reply

    prefs = _voice_prefs()
    language = prefs["language"]
    text = payload.message
    if language == "ta-IN":
        tamil = PHRASES.get(payload.key) if payload.key else tamil_reply(payload.action, payload.output, payload.ok)
        text = tamil or text
    spoken = False
    if text and (prefs["replies"] or payload.force):
        spoken = _say(svc, text, language)
        if not spoken and payload.message and payload.message != text:
            spoken = _say(svc, payload.message, "en-IN")  # no Tamil voice yet: say it in English
    return {"text": text, "language": language, "spoken": spoken}


@router.post("/voice/install-help")
def voice_install_help():
    """Opens Windows Speech settings, where a Tamil voice can be added (Windows asks the user to confirm)."""
    import os

    os.startfile("ms-settings:speech")  # type: ignore[attr-defined]  # fixed Settings page, no user input
    return {"opened": True}


# ------------------------------------------------------------- caregiver check-in
#
# "Did you take your tablets?" after a daily reminder, and a daily "Are you okay?".
# Family is messaged only when the user switched it on AND ticked the consent box.

class CareSettings(BaseModel):
    medicine: Optional[bool] = None
    checkin: Optional[bool] = None
    checkin_time: Optional[str] = None
    wait_minutes: Optional[int] = None
    tell_family: Optional[bool] = None
    consent: bool = False


class CareAnswer(BaseModel):
    answer: str


@router.get("/care/settings")
async def care_settings():
    from backend.services import care

    return {**care.settings(), "history": await asyncio.to_thread(get_services().care.history)}


@router.post("/care/settings")
async def save_care_settings(payload: CareSettings, svc=Depends(get_services)):
    from backend.services import care

    try:
        saved = care.save_settings(medicine=payload.medicine, checkin=payload.checkin,
                                   checkin_time=payload.checkin_time, wait_minutes=payload.wait_minutes,
                                   tell_family=payload.tell_family, consent=payload.consent)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.tell_family is not None:  # the consent itself is worth an audit line
        svc.audit.record(event_type="consent", decision="GRANTED" if payload.tell_family else "REVOKED",
                         reason="Caregiver check-in may message emergency contacts" if payload.tell_family
                         else "Caregiver family alerts switched off",
                         action="care_alert", capability="messaging", source="settings")
    return saved


@router.get("/care/pending")
async def care_pending(svc=Depends(get_services)):
    return {"pending": await asyncio.to_thread(svc.care.pending)}


@router.post("/care/{check_id}/answer")
async def care_answer(check_id: int, payload: CareAnswer, svc=Depends(get_services)):
    try:
        return await asyncio.to_thread(svc.care.answer, check_id, payload.answer)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ------------------------------------------------------------------ find in files
#
# A live scan of the user's files for a keyword, run as a background job so the
# page can show progress and a Stop button. The SecurityGate checks file_read on
# the folder before anything is read. Results (which include short snippets of
# file contents) stay in memory for this session only and are never logged.

class FindRequest(BaseModel):
    keyword: str
    directory: Optional[str] = None


_find_jobs: dict[str, dict[str, Any]] = {}


def _find_view(job: dict[str, Any]) -> dict[str, Any]:
    from backend.services import content_search as cs

    results = cs.rank(job["results"]) if job["state"] != "running" else list(job["results"])
    return {"id": job["id"], "state": job["state"], "ended": job.get("ended"), "keyword": job["keyword"],
            "directory": job["directory"], "progress": job["progress"].to_dict(), "total": len(results),
            "results": results[:300], "message": job.get("message", ""), "error": job.get("error")}


@router.post("/find/start")
async def find_start(payload: FindRequest, svc=Depends(get_services)):
    import threading
    from pathlib import Path

    from backend.services import content_search as cs

    directory = (payload.directory or "").strip() or str(Path.home())
    params = {"keyword": payload.keyword, "directory": directory}
    decision = svc.gate.evaluate("search_file_contents", params, source="tool")
    if decision.blocked or decision.missing:
        raise HTTPException(status_code=403, detail=decision.to_dict())
    try:
        query = cs.parse_query(payload.keyword)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    root = Path(decision.resolved_parameters["directory"])
    if not root.is_dir():
        raise HTTPException(status_code=404, detail=f"Folder not found: {directory}")
    for old in _find_jobs.values():  # one search at a time; older results are dropped
        old["cancel"].set()
    _find_jobs.clear()
    job = {"id": uuid4().hex[:12], "state": "running", "keyword": query.raw, "directory": str(root),
           "progress": cs.Progress(), "results": [], "cancel": threading.Event()}
    _find_jobs[job["id"]] = job

    def work():
        try:
            results, ended = cs.scan(root, query, progress=job["progress"], cancel=job["cancel"], max_results=1000,
                                     on_result=job["results"].append)
            job["ended"] = ended
            job["message"] = cs.summary(query, root, results, ended, job["progress"])
        except Exception as exc:  # noqa: BLE001
            job["error"] = str(exc)
        finally:
            job["state"] = "finished"

    threading.Thread(target=work, name="aion-find", daemon=True).start()
    return _find_view(job)


@router.get("/find/{job_id}")
async def find_status(job_id: str):
    job = _find_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="That search has finished and was cleared. Search again.")
    return _find_view(job)


@router.post("/find/{job_id}/stop")
async def find_stop(job_id: str):
    job = _find_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Search not found")
    job["cancel"].set()
    return {"stopping": True}
