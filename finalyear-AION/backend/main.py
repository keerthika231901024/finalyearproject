from __future__ import annotations

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from pathlib import Path

from backend.api.feature_routes import router as feature_router
from backend.api.goal_routes import router as goal_router
from backend.api.learning_routes import router as learning_router
from backend.api.memory_routes import router as memory_router
from backend.api.research_routes import router as research_router
from backend.api.system_routes import router as system_router
from backend.api.workflow_routes import router as workflow_router
from backend.core.app_state import build_services
from backend.core.config import settings
from backend.security.session import (
    SESSION_TOKEN,
    TOKEN_HEADER,
    LocalSessionMiddleware,
    allowed_origins,
    origin_allowed,
)

app = FastAPI(title="AION")
services = build_services()

# Order matters: CORS is outermost so pre-flight requests get CORS headers,
# then the local-session check runs for every HTTP and WebSocket request.
app.add_middleware(LocalSessionMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", TOKEN_HEADER],
)


@app.get("/api/session")
def session_token(request: Request):
    """Hand the per-launch session token to the AION front end only.

    Browsers always send Origin on cross-origin requests, so a foreign web
    page is refused here (and by the middleware); a page cannot read the
    response of a request it makes without CORS approval anyway.
    """
    if not origin_allowed(request.headers.get("origin")):
        return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
    return {"token": SESSION_TOKEN, "header": TOKEN_HEADER}


app.include_router(goal_router)
app.include_router(workflow_router)
app.include_router(memory_router)
app.include_router(learning_router)
app.include_router(research_router)
app.include_router(system_router)
app.include_router(feature_router)


@app.on_event("startup")
async def start_background_services() -> None:
    services.scheduler.start()
    services.reminders.start()
    services.care.start()


@app.on_event("shutdown")
async def stop_background_services() -> None:
    services.scheduler.stop()
    services.reminders.stop()
    services.care.stop()


@app.websocket("/ws/monitor")
async def monitor_socket(websocket: WebSocket):
    """Every workflow, research and undo event, for the live monitor."""
    from backend.automation.events import ALL

    await websocket.accept()
    queue = services.events.subscribe(ALL)
    try:
        while True:
            message = await queue.get()
            await websocket.send_json(message)
    except WebSocketDisconnect:
        services.events.unsubscribe(ALL, queue)


@app.websocket("/ws/workflow/{workflow_id}")
async def workflow_socket(websocket: WebSocket, workflow_id: str):
    await websocket.accept()
    queue = services.events.subscribe(workflow_id)

    try:
        while True:
            message = await queue.get()
            await websocket.send_json(message)
    except WebSocketDisconnect:
        services.events.unsubscribe(workflow_id, queue)


@app.websocket("/ws/research/{workflow_id}")
async def research_socket(websocket: WebSocket, workflow_id: str):
    await websocket.accept()
    queue = services.events.subscribe(workflow_id)

    try:
        while True:
            message = await queue.get()
            await websocket.send_json(message)
    except WebSocketDisconnect:
        services.events.unsubscribe(workflow_id, queue)


# Desktop mode: serve the built front end (frontend/dist) from the backend itself,
# so AION runs as one local app without the Vite dev server.
_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if (_DIST / "index.html").exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=str(_DIST), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host=settings.host, port=settings.port, reload=True)
