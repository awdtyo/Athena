"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import __version__
from backend.app.activity import ActivityService
from backend.app.config import Settings
from backend.app.custom_provider import CustomProviderStore
from backend.app.background_jobs import BackgroundJobManager
from backend.app.background_jobs_repository import BackgroundJobsRepository
from backend.app.briefings import BriefingRepository, BriefingScheduler, BriefingService
from backend.app.capture import CaptureRepository, CaptureScheduler, CaptureService
from backend.app.chat_jobs import ChatJobManager
from backend.app.chat_jobs_repository import ChatJobRepository
from backend.app.chat_tools_repository import ChatToolCallsRepository
from backend.app.conversation_search import (
    ConversationChunkRepository,
    ConversationIndexer,
    ConversationSearchService,
)
from backend.app.conversation_turns import ConversationTurnService
from backend.app.db import Database
from backend.app.embeddings import build_embedding_provider
from backend.app.errors import APIError, error_payload, error_response
from backend.app.files import FileService
from backend.app.files_repository import FilesRepository
from backend.app.uploads import UploadIngestionWorker, UploadService
from backend.app.google.repository import GoogleRepository
from backend.app.google.service import GoogleService
from backend.app.logging_config import (
    configure_logging,
    register_secret,
    request_id_var,
)
from backend.app.notifications import (
    NotificationRepository,
    NotificationScheduler,
    NotificationService,
    TelegramChannel,
    TelegramPoller,
)
from backend.app.web_push import PushSubscriptionRepository, WebPushChannel
from backend.app.images import ImageStore
from backend.app.identity import (
    IdentityConfigError,
    load_identity_config,
    render_identity_prompt,
)
from backend.app.memory import MemoryService
from backend.app.memory_repository import MemoryRepository
from backend.app.login_throttle import LoginThrottle
from backend.app.middleware import OriginCheckMiddleware, RequestContextMiddleware
from backend.app.productivity import ProductivityService, ReminderScheduler
from backend.app.productivity_repository import ProductivityRepository
from backend.app.repositories import (
    AppSettingsRepository,
    ConversationRepository,
    SessionRepository,
)
from backend.app.spaces import SpaceRepository, SpaceService
from backend.app.research import ResearchService
from backend.app.research_repository import ResearchRepository
from backend.app.routes import (
    activity,
    auth,
    briefings,
    capture,
    conversations,
    images,
    permissions,
    settings as settings_router,
    spaces,
    ux,
    files,
    google,
    health,
    intelligence,
    memories,
    notifications,
    productivity,
    research,
    search,
    system,
    tools,
    ui_state,
    voice,
)
from backend.app.routing import ModelRouter
from backend.app.routing_repository import RoutingRepository
from backend.app.search import SearchProvider, build_search_provider
from backend.app.search_repository import SearchRepository
from backend.app.storage_guard import StorageMountError, ensure_storage_ready
from backend.app.system_monitor import SystemMonitor
from backend.app.tool_policy import ToolPolicyError, load_tool_policy
from backend.app.user_settings import ProviderTestLimiter
from backend.app.tools import ToolContext, ToolRegistry, ToolService
from backend.app.tools_repository import (
    ToolApprovalsRepository,
    TrustRuleRepository,
)
from backend.app.wake_word import build_wake_word_detector
from backend.app.web_research import WebFetcher
from backend.llm import LLMProvider, build_provider
from backend.llm.registry import ModelRegistry, ModelRegistryError
from backend.voice.base import STTAdapter, TTSAdapter
from backend.voice.factory import build_stt_adapter, build_tts_adapter
from backend.voice.pipeline import VoicePipeline
from backend.voice.sessions import VoiceSessionManager


def create_app(
    settings: Settings | None = None,
    provider: LLMProvider | None = None,
    *,
    model_registry: ModelRegistry | None = None,
    providers: dict[str, LLMProvider] | None = None,
    voice_stt_adapter: STTAdapter | None = None,
    voice_tts_adapter: TTSAdapter | None = None,
    search_provider: SearchProvider | None = None,
    web_fetcher: WebFetcher | None = None,
    google_transport: httpx.BaseTransport | None = None,
    custom_provider_transport: httpx.AsyncBaseTransport | None = None,
    telegram_transport: httpx.BaseTransport | None = None,
    web_push_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    """Build the backend app; tests can inject settings and mock providers."""
    settings = settings or Settings()
    try:
        ensure_storage_ready(settings)
    except StorageMountError as exc:
        raise RuntimeError(exc.code) from exc
    configure_logging(settings)
    logger = logging.getLogger("athena")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> Any:
        app.state.started_at = datetime.now(timezone.utc)
        try:
            identity_config = load_identity_config(settings.identity_config_file)
        except IdentityConfigError as exc:
            logger.error(
                "identity_config_invalid",
                extra={"fields": {"error_code": "identity_config_invalid"}},
            )
            raise RuntimeError(str(exc)) from exc
        app.state.identity_config = identity_config
        app.state.identity_prompt = render_identity_prompt(identity_config)

        database = Database(settings.database_path)
        database.initialize()
        conversation_repository = ConversationRepository(database)
        conversation_repository.recover_interrupted_messages()
        chat_jobs_repository = ChatJobRepository(database)
        chat_tool_calls_repository = ChatToolCallsRepository(database)
        chat_tool_calls_repository.recover_interrupted_calls()
        app.state.chat_tool_calls = chat_tool_calls_repository
        session_repository = SessionRepository(database)
        session_repository.delete_expired_sessions()
        routing_repository = RoutingRepository(database)
        memory_repository = MemoryRepository(database)
        space_service = SpaceService(SpaceRepository(database))
        app.state.db = database
        app.state.spaces = space_service
        app.state.images = ImageStore(
            ttl_seconds=settings.image_ttl_seconds
        )
        app.state.conversations = conversation_repository
        app.state.chat_jobs_repo = chat_jobs_repository
        app.state.sessions = session_repository
        app.state.app_settings = AppSettingsRepository(database)
        app.state.routing_repo = routing_repository
        app.state.memory_repository = memory_repository
        app.state.memory_service = MemoryService(
            memory_repository,
            max_content_chars=settings.memory_max_content_chars,
            max_prompt_items=settings.memory_max_prompt_items,
            max_prompt_chars=settings.memory_max_prompt_chars,
            min_score=settings.memory_search_min_score,
            max_auto_write_chars=settings.memory_auto_write_max_chars,
            secret_values=settings.secret_values,
            semantic_recall_enabled=settings.memory_semantic_recall_enabled,
            vector_weight=settings.memory_vector_weight,
            semantic_candidate_limit=settings.memory_semantic_candidate_limit,
            embedding_batch_size=settings.embeddings_batch_size,
        )

        registry = model_registry
        provider_map = dict(providers) if providers is not None else None
        if registry is None and provider is not None:
            registry = ModelRegistry.for_single_provider(
                provider, timeout_seconds=settings.llm_timeout_seconds
            )
            provider_map = {registry.models[0].key: provider}
        elif registry is None and provider_map is None:
            try:
                registry = ModelRegistry.load(settings.models_config_file)
            except ModelRegistryError:
                logger.warning(
                    "model_registry_invalid",
                    extra={
                        "fields": {"error_code": "model_registry_invalid"}
                    },
                )
                registry = None
                provider_map = {}
        if registry is not None and provider_map is None:
            provider_map = registry.build_providers(settings)
        provider_map = provider_map or {}

        app.state.model_registry = registry
        app.state.providers = provider_map
        custom_provider_store = CustomProviderStore(settings.custom_provider_file)
        app.state.custom_provider_store = custom_provider_store
        embedding_provider = build_embedding_provider(
            settings, custom_provider_store=custom_provider_store
        )
        app.state.embeddings = embedding_provider
        app.state.memory_service.embedding_provider = embedding_provider
        conversation_chunk_repository = ConversationChunkRepository(database)
        conversation_indexer = ConversationIndexer(
            conversation_chunk_repository,
            settings=settings,
            embedding_provider=embedding_provider,
        )
        conversation_search_service = ConversationSearchService(
            conversation_chunk_repository,
            settings=settings,
            embedding_provider=embedding_provider,
        )
        app.state.conversation_chunks = conversation_chunk_repository
        app.state.conversation_indexer = conversation_indexer
        app.state.conversation_search = conversation_search_service
        model_router = ModelRouter(
            settings,
            registry,
            provider_map,
            routing_repository,
        )
        model_router.custom_provider_transport = custom_provider_transport
        app.state.model_router = model_router
        custom_config = custom_provider_store.load()
        if custom_config is not None:
            if registry is not None:
                model_router.apply_custom_provider_config(custom_config)
            else:
                for connection in custom_config.connections:
                    register_secret(connection.api_key)
        app.state.model_registry = model_router.registry
        app.state.providers = model_router.providers
        app.state.provider = (
            provider
            if provider is not None
            else build_provider(settings)
        )
        app.state.conversation_turns = ConversationTurnService(
            settings=settings,
            repository=conversation_repository,
            model_router=app.state.model_router,
            memory_service=app.state.memory_service,
            identity_prompt=app.state.identity_prompt,
        )
        app.state.conversation_turns.space_service = space_service
        app.state.conversation_turns.ui_state_repo = chat_jobs_repository
        app.state.conversation_turns.image_store = app.state.images
        app.state.conversation_turns.conversation_indexer = conversation_indexer
        chat_jobs_manager = ChatJobManager(
            settings=settings,
            service=app.state.conversation_turns,
            repository=conversation_repository,
            jobs_repository=chat_jobs_repository,
        )
        chat_jobs_manager.recover_stale_jobs()
        app.state.chat_jobs = chat_jobs_manager
        app.state.voice_stt = (
            voice_stt_adapter
            if voice_stt_adapter is not None
            else build_stt_adapter(settings)
        )
        app.state.voice_tts = (
            voice_tts_adapter
            if voice_tts_adapter is not None
            else build_tts_adapter(settings)
        )
        app.state.voice_sessions = VoiceSessionManager(
            max_active_sessions=settings.voice_max_active_sessions,
            max_session_seconds=settings.voice_max_session_seconds,
        )
        app.state.voice_pipeline = VoicePipeline(
            settings=settings,
            stt=app.state.voice_stt,
            tts=app.state.voice_tts,
            sessions=app.state.voice_sessions,
            conversation_turns=app.state.conversation_turns,
            conversations_repository=conversation_repository,
        )

        productivity_repository = ProductivityRepository(database)
        productivity_service = ProductivityService(
            productivity_repository,
            default_timezone=settings.timezone,
        )
        app.state.productivity_repo = productivity_repository
        app.state.productivity = productivity_service
        reminder_scheduler = ReminderScheduler(
            productivity_service,
            interval_seconds=settings.scheduler_interval_seconds,
            enabled=settings.scheduler_enabled,
        )
        app.state.reminder_scheduler = reminder_scheduler

        research_repository = ResearchRepository(database)
        search_repository = SearchRepository(database)
        app.state.search_repo = search_repository
        active_search_provider = (
            search_provider
            if search_provider is not None
            else build_search_provider(settings, repository=search_repository)
        )
        active_fetcher = (
            web_fetcher
            if web_fetcher is not None
            else WebFetcher(
                timeout_seconds=settings.research_fetch_timeout_seconds,
                max_bytes=settings.research_max_page_bytes,
                max_text_chars=settings.research_max_text_chars,
            )
        )
        research_service = ResearchService(
            repository=research_repository,
            provider=active_search_provider,
            fetcher=active_fetcher,
            model_router=app.state.model_router,
            settings=settings,
            search_repository=getattr(
                active_search_provider, "repository", None
            ),
            identity_prompt=app.state.identity_prompt,
        )
        app.state.research_repo = research_repository
        app.state.research = research_service

        files_repository = FilesRepository(database)
        file_service = FileService(
            settings=settings,
            repository=files_repository,
            model_router=app.state.model_router,
        )
        app.state.files_repo = files_repository
        app.state.files = file_service
        upload_service = UploadService(
            settings=settings, repository=files_repository
        )
        upload_worker = UploadIngestionWorker(
            upload_service,
            poll_seconds=settings.upload_ingest_poll_seconds,
        )
        app.state.uploads = upload_service
        app.state.upload_worker = upload_worker
        app.state.conversation_turns.upload_service = upload_service

        google_repository = GoogleRepository(database)
        google_service = GoogleService(
            settings=settings,
            repository=google_repository,
            transport=google_transport,
            files_repository=files_repository,
        )
        app.state.google_repo = google_repository
        app.state.google = google_service
        activity_service = ActivityService(
            database=database,
            productivity=productivity_service,
            memory_service=app.state.memory_service,
            app_settings=app.state.app_settings,
            google_service=google_service,
            undo_seconds=settings.activity_undo_seconds,
        )
        app.state.activity = activity_service

        telegram_token = (
            settings.telegram_bot_token.get_secret_value().strip()
            if settings.telegram_bot_token is not None
            else None
        )
        telegram_channel = TelegramChannel(
            token=telegram_token,
            chat_id=settings.telegram_chat_id,
            base_url=settings.telegram_api_base_url,
            poll_timeout_seconds=settings.telegram_poll_timeout_seconds,
            request_timeout_seconds=settings.telegram_request_timeout_seconds,
            transport=telegram_transport,
        )
        push_repository = PushSubscriptionRepository(database)
        web_push_channel = WebPushChannel(
            public_key=settings.web_push_vapid_public_key,
            private_key=(
                settings.web_push_vapid_private_key.get_secret_value()
                if settings.web_push_vapid_private_key is not None
                else None
            ),
            subject=settings.web_push_vapid_subject,
            repository=push_repository,
            ttl_seconds=settings.web_push_ttl_seconds,
            timeout_seconds=settings.web_push_timeout_seconds,
            max_attempts=settings.web_push_max_attempts,
            test_cooldown_seconds=settings.web_push_test_cooldown_seconds,
            max_subscriptions_per_device=(
                settings.web_push_max_subscriptions_per_device
            ),
            transport=web_push_transport,
        )
        if (
            settings.web_push_vapid_public_key
            or settings.web_push_vapid_private_key
        ) and not web_push_channel.enabled:
            logger.warning(
                "web_push_config_invalid",
                extra={
                    "fields": {
                        "error_code": "web_push_config_invalid",
                    }
                },
            )
        notification_service = NotificationService(
            settings=settings,
            repository=NotificationRepository(database),
            telegram=telegram_channel,
            web_push=web_push_channel,
            google_service=google_service,
        )
        app.state.push_subscriptions = push_repository
        app.state.web_push = web_push_channel
        google_service.on_reauth_required = notification_service.handle_google_reauth
        productivity_service.notifier = notification_service.notify_reminder
        app.state.notifications = notification_service
        app.state.notification_scheduler = NotificationScheduler(
            notification_service,
            interval_seconds=settings.scheduler_interval_seconds,
            enabled=settings.scheduler_enabled,
        )
        app.state.telegram_poller = TelegramPoller(
            telegram_channel,
            enabled=settings.scheduler_enabled,
        )

        capture_service = CaptureService(
            settings=settings,
            repository=CaptureRepository(database),
            google_service=google_service,
            model_router=app.state.model_router,
            app_settings=app.state.app_settings,
        )
        app.state.capture = capture_service
        capture_scheduler = CaptureScheduler(
            capture_service,
            interval_seconds=settings.capture_poll_interval_seconds,
            enabled=settings.scheduler_enabled,
        )
        app.state.capture_scheduler = capture_scheduler

        briefing_service = BriefingService(
            settings=settings,
            repository=BriefingRepository(database),
            productivity=productivity_service,
            google_service=google_service,
            notifier=notification_service.notify_briefing,
        )
        app.state.briefings = briefing_service
        briefing_scheduler = BriefingScheduler(
            briefing_service,
            interval_seconds=settings.scheduler_interval_seconds,
            enabled=settings.scheduler_enabled and settings.briefing_enabled,
        )
        app.state.briefing_scheduler = briefing_scheduler

        approvals_repository = ToolApprovalsRepository(database)
        tool_context = ToolContext(
            productivity=productivity_service,
            research=research_service,
            files=file_service,
            settings=settings,
            uploads=upload_service,
            memory_service=app.state.memory_service,
            conversation_search=conversation_search_service,
            conversation_repository=conversation_repository,
            google=google_service,
        )
        tool_registry = ToolRegistry(tool_context)
        try:
            tool_policy = load_tool_policy(
                settings.tool_policy_file, registry=tool_registry
            )
        except ToolPolicyError as exc:
            logger.error(
                "tool_policy_invalid",
                extra={"fields": {"error_code": "tool_policy_invalid"}},
            )
            raise RuntimeError(str(exc)) from exc
        tool_service = ToolService(
            registry=tool_registry,
            repository=approvals_repository,
            ttl_seconds=settings.tool_approval_ttl_seconds,
            policy=tool_policy,
            activity=activity_service,
            trust_repository=TrustRuleRepository(database),
            trust_threshold=settings.trust_approval_threshold,
        )
        app.state.tool_approvals_repo = approvals_repository
        app.state.tool_policy = tool_policy
        app.state.tool_registry = tool_registry
        app.state.tools = tool_service
        app.state.conversation_turns.tool_service = tool_service
        app.state.conversation_turns.tool_policy = tool_policy
        app.state.conversation_turns.app_settings = app.state.app_settings
        app.state.conversation_turns.chat_tool_calls = chat_tool_calls_repository
        tool_service.chat_tool_calls = chat_tool_calls_repository

        background_jobs_repository = BackgroundJobsRepository(database)
        background_jobs_manager = BackgroundJobManager(
            settings=settings,
            jobs_repository=background_jobs_repository,
            notifications=notification_service,
            tool_service=tool_service,
            turn_service=app.state.conversation_turns,
        )
        app.state.background_jobs_repo = background_jobs_repository
        app.state.background_jobs = background_jobs_manager
        await background_jobs_manager.recover_on_startup()

        wake_word = build_wake_word_detector(settings)
        system_monitor = SystemMonitor(
            settings,
            database,
            started_at=app.state.started_at,
            wake_word=wake_word,
        )
        app.state.wake_word = wake_word
        app.state.system = system_monitor

        logger.info(
            "startup_complete",
            extra={
                "fields": {
                    "provider": app.state.provider.name,
                    "provider_configured": app.state.provider.is_configured,
                    "registry_valid": registry is not None,
                    "search_provider": active_search_provider.name,
                    "search_configured": active_search_provider.is_configured,
                    "file_root_count": len(settings.file_allowed_root_paths),
                    "scheduler_enabled": settings.scheduler_enabled,
                    "wake_word_status": wake_word.status().get("status"),
                    "embeddings_provider": embedding_provider.status().get(
                        "provider"
                    ),
                    "embeddings_ready": embedding_provider.is_ready,
                }
            },
        )

        async def _embedding_backfill_loop() -> None:
            try:
                if getattr(embedding_provider, "enabled", False):
                    try:
                        await run_in_threadpool(embedding_provider.preload)
                    except Exception as exc:
                        logger.warning(
                            "embeddings_preload_failed",
                            extra={
                                "fields": {"error_type": type(exc).__name__}
                            },
                        )
                while True:
                    memory_count = 0
                    conversation_count = 0
                    try:
                        if app.state.memory_service._semantic_ready():
                            memory_count = await run_in_threadpool(
                                app.state.memory_service.backfill_embeddings,
                                limit=settings.embeddings_batch_size,
                            )
                        conversation_count = await run_in_threadpool(
                            conversation_indexer.backfill_conversations
                        )
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        logger.warning(
                            "embedding_backfill_failed",
                            extra={
                                "fields": {"error_type": type(exc).__name__}
                            },
                        )
                        break
                    if memory_count == 0 and conversation_count == 0:
                        break
                    interval = float(
                        settings.conversation_index_backfill_interval_seconds
                    )
                    if interval > 0:
                        await asyncio.sleep(interval)
            except asyncio.CancelledError:
                return

        embedding_task = asyncio.create_task(_embedding_backfill_loop())
        await reminder_scheduler.start()
        await capture_scheduler.start()
        await briefing_scheduler.start()
        await app.state.notification_scheduler.start()
        await app.state.telegram_poller.start()
        await background_jobs_manager.start_expiry_loop()
        await upload_worker.start()
        try:
            yield
        finally:
            embedding_task.cancel()
            with suppress(asyncio.CancelledError):
                await embedding_task
            try:
                await chat_jobs_manager.shutdown()
            except Exception as exc:
                logger.error(
                    "chat_jobs_shutdown_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
            try:
                await background_jobs_manager.shutdown()
            except Exception as exc:
                logger.error(
                    "background_jobs_shutdown_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
            try:
                await upload_worker.stop()
            except Exception as exc:
                logger.error(
                    "upload_worker_shutdown_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
            try:
                await reminder_scheduler.stop()
            except Exception as exc:
                logger.error(
                    "scheduler_shutdown_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
            for scheduler_name, scheduler in (
                ("capture", capture_scheduler),
                ("briefing", briefing_scheduler),
                ("notification", app.state.notification_scheduler),
                ("telegram_poller", app.state.telegram_poller),
            ):
                try:
                    await scheduler.stop()
                except Exception as exc:
                    logger.error(
                        "scheduler_shutdown_failed",
                        extra={
                            "fields": {
                                "scheduler": scheduler_name,
                                "error_type": type(exc).__name__,
                            }
                        },
                    )
            logger.info("shutdown_complete")

    docs_enabled = settings.environment != "production"
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = settings
    app.state.login_throttle = LoginThrottle()
    app.state.provider_test_limiter = ProviderTestLimiter()
    app.state.custom_provider_transport = custom_provider_transport

    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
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
    app.include_router(ui_state.router)
    app.include_router(ux.router)
    app.include_router(spaces.router)
    app.include_router(capture.router)
    app.include_router(images.router)
    app.include_router(briefings.router)
    app.include_router(notifications.router)
    app.include_router(activity.router)
    app.include_router(permissions.router)
    app.include_router(settings_router.router)
    app.include_router(intelligence.router)
    app.include_router(memories.router)
    app.include_router(voice.router)
    app.include_router(productivity.router)
    app.include_router(research.router)
    app.include_router(search.router)
    app.include_router(files.router)
    app.include_router(tools.router)
    app.include_router(google.router)
    app.include_router(system.router)
    return app
