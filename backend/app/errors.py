"""Safe API error type and response helpers."""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse

from backend.app.logging_config import request_id_var


class APIError(Exception):
    """An expected client-visible error with a safe message."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers or {}


def error_payload(code: str, message: str) -> dict[str, Any]:
    """Build the standard safe error body."""
    payload: dict[str, Any] = {"error": {"code": code, "message": message}}
    request_id = request_id_var.get()
    if request_id:
        payload["error"]["request_id"] = request_id
    return payload


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Return a JSON error response without internal details."""
    return JSONResponse(
        status_code=status_code,
        content=error_payload(code, message),
        headers=headers,
    )
