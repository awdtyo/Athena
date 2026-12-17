"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import __version__
from backend.app.config import Settings
from backend.app.db import Database
from backend.app.errors import APIError, error_payload, error_response
from backend.app.logging_config import configure_logging, request_id_var
from backend.app.middleware import OriginCheckMiddleware, RequestContextMiddleware
from backend.app.repositories import (
    AppSettingsRepository,
    ConversationRepository,
    SessionRepository,
)
from backend.app.routes import auth, conversations, health
from backend.llm import LLMProvider, build_provider


def create_app(
    settings: Settings | None = None,
    provider: LLMProvider | None = None,
) -> FastAPI:
    """Build the backend app; tests can inject settings and a mock provider."""
    settings = settings or Settings()
    configure_logging(settings)
    logger = logging.getLogger("athena")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> Any:
        database = Database(settings.database_path)
        database.initialize()
        conversation_repository = ConversationRepository(database)
        conversation_repository.recover_interrupted_messages()
        session_repository = SessionRepository(database)
        session_repository.delete_expired_sessions()
        app.state.db = database
        app.state.conversations = conversation_repository
        app.state.sessions = session_repository
        app.state.app_settings = AppSettingsRepository(database)
        app.state.provider = provider if provider is not None else build_provider(settings)
        logger.info(
            "startup_complete",
            extra={
                "fields": {
                    "provider": app.state.provider.name,
                    "provider_configured": app.state.provider.is_configured,
                }
            },
        )
        try:
            yield
        finally:
            logger.info("shutdown_complete")

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
    )
    app.state.settings = settings

    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(
        OriginCheckMiddleware, allowed_origins=settings.allowed_origin_list
    )
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(APIError)
    async def _api_error_handler(request: Request, exc: APIError) -> JSONResponse:
        return error_response(
            exc.status_code, exc.code, exc.message, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = [
            {
                "loc": [str(part) for part in error.get("loc", ())],
                "type": str(error.get("type", "invalid")),
            }
            for error in exc.errors()
        ]
        payload: dict[str, Any] = {
            "error": {
                "code": "validation_error",
                "message": "Invalid request.",
                "fields": fields,
            }
        }
        request_id = request_id_var.get()
        if request_id:
            payload["error"]["request_id"] = request_id
        return JSONResponse(status_code=422, content=payload)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if exc.status_code == 404:
            code, message = "not_found", "Not found."
        elif exc.status_code == 405:
            code, message = "method_not_allowed", "Method not allowed."
        elif exc.status_code == 403:
            code, message = "forbidden", "Forbidden."
        else:
            code, message = "http_error", "Request failed."
        return error_response(
            exc.status_code, code, message, headers=getattr(exc, "headers", None)
        )

    @app.exception_handler(Exception)
    async def _unhandled_error_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.error(
            "unhandled_error",
            extra={"fields": {"error_type": type(exc).__name__}},
            exc_info=exc,
        )
        return error_response(500, "internal_error", "Internal server error.")

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(conversations.router)
    return app
