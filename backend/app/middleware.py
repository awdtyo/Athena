"""Pure ASGI middleware for request IDs, security headers and Origin checks."""

from __future__ import annotations

import logging
import re
import time
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.app.errors import error_payload
from backend.app.logging_config import request_id_var

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class RequestContextMiddleware:
    """Attach a request ID, security headers and structured request logging."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.logger = logging.getLogger("athena")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        incoming = headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID_RE.fullmatch(incoming) else uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code: int | None = None

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                response_headers = MutableHeaders(scope=message)
                response_headers["X-Request-ID"] = request_id
                response_headers.setdefault("X-Content-Type-Options", "nosniff")
                response_headers.setdefault("X-Frame-Options", "DENY")
                response_headers.setdefault("Referrer-Policy", "no-referrer")
                response_headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            fields = {
                "method": scope.get("method", ""),
                "path": scope.get("path", ""),
                "status_code": status_code,
                "duration_ms": duration_ms,
            }
            if status_code is not None and status_code >= 500:
                self.logger.error("request_completed", extra={"fields": fields})
            else:
                self.logger.info("request_completed", extra={"fields": fields})
            request_id_var.reset(token)


class OriginCheckMiddleware:
    """Reject cross-origin state-changing browser requests."""

    def __init__(self, app: ASGIApp, *, allowed_origins: list[str]) -> None:
        self.app = app
        self.allowed_origins = {origin.rstrip("/") for origin in allowed_origins}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") not in _MUTATING_METHODS:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin:
            if origin.rstrip("/") not in self.allowed_origins:
                response = JSONResponse(
                    status_code=403,
                    content=error_payload(
                        "origin_not_allowed", "Request origin is not allowed."
                    ),
                )
                await response(scope, receive, send)
                return
        elif headers.get("sec-fetch-site", "").lower() == "cross-site":
            response = JSONResponse(
                status_code=403,
                content=error_payload(
                    "origin_not_allowed", "Request origin is not allowed."
                ),
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
