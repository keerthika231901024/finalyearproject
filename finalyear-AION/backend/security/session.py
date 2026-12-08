"""Local-session authorization for the AION backend.

Threat model: the backend listens on 127.0.0.1, so remote hosts cannot reach
it, but *any web page open in the user's browser* can send requests to
localhost. Defences:

* Host header must be a loopback name (blocks DNS-rebinding attacks).
* If an Origin header is present it must be an allowed AION front-end origin
  (blocks cross-site requests, including "simple" form POSTs that skip CORS).
* Every /api request except /api/health and /api/session must carry the
  per-launch session token in the X-AION-Token header; WebSockets pass it as
  the ``token`` query parameter. A web page cannot read the token because
  /api/session only answers allowed origins (or non-browser clients).

Local processes running as the same Windows user are outside this boundary:
they could already read and modify the user's files directly.
"""

from __future__ import annotations

import hmac
import os
import secrets
from typing import Iterable

from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.responses import JSONResponse

from backend.core.config import settings

TOKEN_HEADER = "x-aion-token"
EXEMPT_PATHS = {"/api/health", "/api/session"}

SESSION_TOKEN = os.getenv("AION_SESSION_TOKEN") or secrets.token_urlsafe(32)


def allowed_origins() -> list[str]:
    origins = {
        settings.frontend_url.rstrip("/"),
        f"http://127.0.0.1:{settings.port}",
        f"http://localhost:{settings.port}",
    }
    for port in (5173, 5174, 5175, 4173):
        origins.add(f"http://localhost:{port}")
        origins.add(f"http://127.0.0.1:{port}")
    extra = os.getenv("AION_ALLOWED_ORIGINS", "")
    origins.update(o.strip().rstrip("/") for o in extra.split(",") if o.strip())
    return sorted(origins)


def allowed_hosts() -> set[str]:
    hosts = {"127.0.0.1", "localhost", "[::1]"}
    extra = os.getenv("AION_ALLOWED_HOSTS", "")
    hosts.update(h.strip().lower() for h in extra.split(",") if h.strip())
    return hosts


def token_matches(candidate: str | None) -> bool:
    return bool(candidate) and hmac.compare_digest(candidate.encode(), SESSION_TOKEN.encode())


def origin_allowed(origin: str | None, origins: Iterable[str] | None = None) -> bool:
    if origin is None:
        return True  # non-browser client
    return origin.rstrip("/") in set(origins or allowed_origins())


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1")
    return None


def _query_param(scope: Scope, name: str) -> str | None:
    from urllib.parse import parse_qs

    values = parse_qs(scope.get("query_string", b"").decode("latin-1")).get(name)
    return values[0] if values else None


class LocalSessionMiddleware:
    """Pure ASGI middleware so it covers both HTTP and WebSocket traffic."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.origins = set(allowed_origins())
        self.hosts = allowed_hosts()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        host = (_header(scope, b"host") or "").lower()
        hostname = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
        if hostname not in self.hosts:
            await self._deny(scope, receive, send, 421, "Host not allowed")
            return

        origin = _header(scope, b"origin")
        if origin is not None and origin.rstrip("/") not in self.origins:
            await self._deny(scope, receive, send, 403, "Origin not allowed")
            return

        path = scope.get("path", "")
        if scope["type"] == "http":
            if scope.get("method") == "OPTIONS" or not path.startswith("/api/") or path in EXEMPT_PATHS:
                await self.app(scope, receive, send)
                return
            if not token_matches(_header(scope, TOKEN_HEADER.encode())):
                await self._deny(scope, receive, send, 401, "Missing or invalid AION session token")
                return
        else:  # websocket
            if not token_matches(_query_param(scope, "token")):
                await self._deny(scope, receive, send, 4401, "Missing or invalid AION session token")
                return

        await self.app(scope, receive, send)

    @staticmethod
    async def _deny(scope: Scope, receive: Receive, send: Send, status: int, detail: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4401 if status in (401, 4401) else 4403})
            return
        response = JSONResponse({"detail": detail}, status_code=status if status < 1000 else 401)
        await response(scope, receive, send)
