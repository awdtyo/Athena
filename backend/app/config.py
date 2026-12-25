"""Validated application settings loaded from environment and .env."""

from __future__ import annotations

import ipaddress
import os
import re
import socket
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.app.passwords import validate_password_hash

_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")
_HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]*\.service$")
PROVIDER_CREDENTIAL_FIELDS = frozenset({"groq_api_key", "gemini_api_key"})
SEARCH_PROVIDER_NAMES = ("tavily", "exa", "searxng", "brave")


def _is_private_search_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_unspecified or ip.is_multicast:
        return False
    return bool(ip.is_loopback or ip.is_private or ip.is_link_local)


def validate_searxng_base_url(value: str) -> str:
    """Validate a SearXNG base URL restricted to loopback/private hosts."""
    cleaned = value.strip().rstrip("/")
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("searxng_url must be an http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("searxng_url must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("searxng_url must not contain query or fragment")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("searxng_url must include a host")
    if host == "localhost" or host.endswith(".localhost"):
        pass
    else:
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            try:
                infos = socket.getaddrinfo(
                    host,
                    parsed.port or (443 if parsed.scheme == "https" else 80),
                    type=socket.SOCK_STREAM,
                )
            except OSError as exc:
                raise ValueError(
                    "searxng_url host must resolve to a loopback or private address"
                ) from exc
            addresses = {info[4][0] for info in infos if info[4]}
            if not addresses or any(
                not _is_private_search_address(str(address))
                for address in addresses
            ):
                raise ValueError(
                    "searxng_url host must be a loopback or private address"
                )
        else:
            if not _is_private_search_address(str(ip)):
                raise ValueError(
                    "searxng_url host must be a loopback or private address"
                )
    if ".." in parsed.path:
        raise ValueError("searxng_url path must not contain traversal")
    return cleaned
GOOGLE_READ_SERVICES: tuple[str, ...] = (
    "gmail",
    "calendar",
    "classroom",
    "drive",
    "tasks",
)
GOOGLE_WRITE_FEATURES: tuple[str, ...] = (
    "gmail_draft",
    "gmail_send",
    "calendar_write",
    "drive_create",
    "drive_organize",
    "docs_write",
    "tasks_write",
)


class Settings(BaseSettings):
    """All runtime configuration for the backend."""

    model_config = SettingsConfigDict(
        env_prefix="ATHENA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "ATHENA"
    environment: Literal["development", "test", "production"] = "development"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    timezone: str = "Asia/Kolkata"
    data_dir: Path = Field(default=Path("data"))
    log_dir: Path = Field(default=Path("logs"))
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_to_file: bool = True
    allowed_hosts: str = "127.0.0.1,localhost"
    allowed_origins: str = "http://127.0.0.1:8000,http://localhost:8000"

    session_cookie_name: str = "athena_session"
    session_cookie_secure: bool = False
    session_ttl_days: int | None = Field(default=None, ge=1, le=90)
    session_ttl_hours: int = Field(default=720, ge=1, le=2160)
    auth_password_hash: SecretStr | None = None

    llm_provider: Literal["groq"] = "groq"
    llm_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    llm_model: str = "openai/gpt-oss-120b"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_timeout_seconds: float = Field(default=30.0, gt=0, le=600)
    llm_connect_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    llm_max_output_tokens: int = Field(default=1024, ge=1, le=8192)
    llm_max_output_tokens_research: int = Field(
        default=2048, ge=64, le=8192
    )
    llm_temperature: float = Field(default=0.7, ge=0.0, le=2.0)

    models_config_file: Path = Field(default=Path("config/models.yaml"))
    custom_provider_file: Path = Field(
        default=Path("credentials/custom_provider.json")
    )
    routing_max_attempts: int = Field(default=3, ge=1, le=5)
    routing_cooldown_seconds: int = Field(default=60, ge=1, le=3600)

    chat_max_message_chars: int = Field(default=8000, ge=1, le=100000)
    chat_max_history_messages: int = Field(default=40, ge=1, le=200)
    chat_tools_enabled: bool = True
    tool_policy_file: Path = Field(default=Path("config/tool_policy.yaml"))
    system_prompt_file: Path | None = Path("data/system_prompt.md")
    identity_config_file: Path = Field(default=Path("config/identity.yaml"))

    memory_max_content_chars: int = Field(default=4000, ge=100, le=10000)
    memory_max_prompt_items: int = Field(default=5, ge=1, le=20)
    memory_max_prompt_chars: int = Field(default=1600, ge=200, le=8000)
    # Blended hybrid scores (0.5 keyword/FTS + 0.5 vector) sit lower than raw
    # keyword-overlap scores, so the default minimum is tuned to 0.35. When
    # embeddings are disabled the FTS-only score still uses this threshold.
    memory_search_min_score: float = Field(default=0.35, ge=0.0, le=1.0)
    memory_auto_write_enabled: bool = True
    memory_auto_write_max_per_turn: int = Field(default=2, ge=1, le=10)
    memory_auto_write_max_chars: int = Field(default=800, ge=100, le=10000)

    # Local semantic recall and searchable past conversations. Embeddings are
    # offline-capable by default (model2vec) and degrade to FTS when disabled
    # or unavailable. No extra LLM calls are made on the conversational path.
    embeddings_provider: Literal["local", "custom", "off"] = "local"
    embeddings_model: str = "minishlab/potion-base-8M"
    # 0 means use the model's native dimension; a positive value truncates/pads.
    embeddings_dim: int = Field(default=0, ge=0, le=4096)
    embeddings_batch_size: int = Field(default=32, ge=1, le=256)
    embeddings_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    embeddings_max_chars: int = Field(default=2000, ge=100, le=8000)
    # Optional custom OpenAI-compatible /embeddings endpoint. OFF unless
    # embeddings_provider="custom" and a connection is configured. Sending
    # content to a remote endpoint shares it under that endpoint's data policy.
    embeddings_custom_base_url: str = ""
    embeddings_custom_api_key: SecretStr | None = None
    embeddings_custom_model: str = ""
    memory_semantic_recall_enabled: bool = True
    memory_vector_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    memory_semantic_candidate_limit: int = Field(default=50, ge=1, le=500)
    conversation_index_enabled: bool = True
    conversation_index_batch_size: int = Field(default=8, ge=1, le=100)
    conversation_index_backfill_interval_seconds: float = Field(
        default=0.05, ge=0.0, le=60.0
    )
    conversation_chunk_target_tokens: int = Field(default=400, ge=100, le=1000)
    conversation_chunk_overlap_tokens: int = Field(default=50, ge=0, le=200)
    conversation_search_max_results: int = Field(default=5, ge=1, le=10)
    conversation_search_min_score: float = Field(default=0.25, ge=0.0, le=1.0)

    voice_enabled: bool = True
    voice_chat_tools_enabled: bool = False
    voice_stt_provider: Literal["groq"] = "groq"
    voice_stt_model: str = "whisper-large-v3-turbo"
    voice_stt_base_url: str = "https://api.groq.com/openai/v1"
    voice_stt_api_key: SecretStr | None = None
    voice_stt_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    voice_tts_provider: Literal["browser", "groq"] = "browser"
    voice_tts_model: str = "canopylabs/orpheus-v1-english"
    voice_tts_voice: str = "autumn"
    voice_tts_base_url: str = "https://api.groq.com/openai/v1"
    voice_tts_api_key: SecretStr | None = None
    voice_tts_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    voice_connect_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    voice_max_audio_bytes: int = Field(
        default=10 * 1024 * 1024, ge=1024, le=25 * 1024 * 1024
    )
    voice_max_recording_seconds: int = Field(default=60, ge=5, le=180)
    voice_max_session_seconds: float = Field(default=90.0, gt=0, le=300)
    voice_max_active_sessions: int = Field(default=2, ge=1, le=8)

    scheduler_enabled: bool = True
    scheduler_interval_seconds: int = Field(default=15, ge=1, le=3600)
    chat_max_concurrent_generations: int = Field(default=2, ge=1, le=20)
    chat_generation_timeout_seconds: float = Field(
        default=600.0, ge=1.0, le=3600.0
    )

    # Explicit background tasks (`/background <task>`).
    background_max_concurrent_jobs: int = Field(default=1, ge=1, le=10)
    background_max_steps: int = Field(default=12, ge=1, le=100)
    background_max_runtime_seconds: float = Field(
        default=1800.0, gt=0, le=86400.0
    )
    background_max_retries: int = Field(default=1, ge=0, le=5)
    background_approval_ttl_seconds: int = Field(
        default=3600, ge=1, le=604800
    )
    background_expiry_poll_seconds: float = Field(
        default=1.0, gt=0, le=60.0
    )

    search_provider: Literal["tavily", "brave"] = "tavily"
    search_provider_order: str = "tavily,exa,searxng"
    tavily_api_key: SecretStr | None = None
    exa_api_key: SecretStr | None = None
    brave_search_api_key: SecretStr | None = None
    searxng_url: str = ""
    tavily_monthly_budget: int = Field(default=1000, ge=0, le=1_000_000)
    exa_monthly_budget: int = Field(default=1000, ge=0, le=1_000_000)
    searxng_monthly_budget: int = Field(default=0, ge=0, le=1_000_000)
    search_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    search_max_results: int = Field(default=5, ge=1, le=10)
    search_per_domain_cap: int = Field(default=2, ge=1, le=20)
    search_cache_ttl_minutes: int = Field(default=360, ge=1, le=10080)
    search_cache_recency_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    page_cache_ttl_hours: int = Field(default=24, ge=1, le=720)
    search_negative_cache_seconds: int = Field(default=60, ge=0, le=3600)
    search_cache_max_entries: int = Field(default=500, ge=10, le=10000)
    search_cache_max_value_chars: int = Field(
        default=200000, ge=1000, le=2_000_000
    )
    search_cache_bypass: bool = False
    search_circuit_failure_threshold: int = Field(default=3, ge=1, le=20)
    search_circuit_cooldown_seconds: int = Field(default=60, ge=1, le=3600)
    research_fetch_timeout_seconds: float = Field(default=15.0, gt=0, le=60)
    research_max_page_bytes: int = Field(
        default=2 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024
    )
    research_max_text_chars: int = Field(
        default=20000, ge=500, le=100000
    )
    research_max_source_chars_for_model: int = Field(
        default=6000, ge=500, le=20000
    )
    research_default_mode: Literal["quick", "standard", "deep"] = "standard"
    research_quick_max_searches: int = Field(default=1, ge=1, le=10)
    research_quick_max_pages: int = Field(default=3, ge=1, le=20)
    research_standard_max_searches: int = Field(default=4, ge=1, le=20)
    research_standard_max_pages: int = Field(default=4, ge=1, le=20)
    research_deep_max_searches: int = Field(default=8, ge=1, le=30)
    research_deep_max_pages: int = Field(default=8, ge=1, le=30)
    research_standard_gap_rounds: int = Field(default=1, ge=0, le=4)
    research_deep_gap_rounds: int = Field(default=2, ge=0, le=5)
    research_time_budget_seconds: float = Field(default=60.0, gt=0, le=600)
    research_max_concurrent_reads: int = Field(default=3, ge=1, le=8)
    research_max_input_tokens: int = Field(
        default=24000, ge=1000, le=200000
    )
    research_max_passages_per_source: int = Field(default=3, ge=1, le=10)
    research_max_passage_chars: int = Field(default=1200, ge=200, le=5000)
    research_planner_output_tokens: int = Field(default=384, ge=64, le=2048)

    file_allowed_roots: str = ""
    file_max_bytes: int = Field(
        default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024
    )
    file_max_text_chars: int = Field(
        default=200000, ge=1000, le=1000000
    )
    file_max_table_rows: int = Field(default=5000, ge=1, le=50000)
    file_max_zip_member_bytes: int = Field(
        default=8 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024
    )
    file_max_zip_total_bytes: int = Field(
        default=32 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024
    )
    file_external_summary_max_chars: int = Field(
        default=12000, ge=500, le=50000
    )

    # Managed personal document library. Uploads live outside the allowlisted
    # roots in an opaque-id directory and are only stored with original bytes,
    # extracted text and local chunks. No automatic external calls are made.
    upload_dir: Path | None = None
    upload_max_bytes: int = Field(
        default=25 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024
    )
    upload_library_quota_bytes: int = Field(
        default=512 * 1024 * 1024, ge=1024 * 1024, le=10 * 1024 * 1024 * 1024
    )
    upload_chunk_chars: int = Field(default=1200, ge=200, le=4000)
    upload_chunk_overlap_chars: int = Field(default=150, ge=0, le=1000)
    upload_max_chunks_per_document: int = Field(
        default=2000, ge=1, le=20000
    )
    upload_allowed_extensions: str = (
        ".pdf,.docx,.md,.markdown,.txt,.text,.log,.csv,.tsv,"
        ".xlsx,.pptx,.ipynb"
    )
    upload_ingest_poll_seconds: float = Field(default=0.5, gt=0, le=60)

    tool_approval_ttl_seconds: int = Field(default=600, ge=30, le=3600)

    # Phase 6: bounded undo window for Athena-initiated actions and the
    # consecutive-approval threshold before offering a local trust rule.
    activity_undo_seconds: int = Field(default=10, ge=1, le=120)
    trust_approval_threshold: int = Field(default=10, ge=2, le=100)

    # Google account integration (Phase 7). Disabled by default so a fresh
    # install never contacts Google until the user configures an OAuth client.
    google_enabled: bool = False
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_public_base_url: str = ""
    google_redirect_path: str = "/google/oauth/callback"
    google_token_file: Path = Field(default=Path("data/google/tokens.json"))
    google_read_services: str = "calendar"
    google_write_features: str = ""
    google_consent_required: bool = True
    google_oauth_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    google_api_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    google_max_results: int = Field(default=25, ge=1, le=100)
    google_max_content_chars: int = Field(default=12000, ge=500, le=100000)
    google_max_attachment_bytes: int = Field(
        default=5 * 1024 * 1024, ge=1024, le=25 * 1024 * 1024
    )
    # Drive document analysis keeps a full extracted index (separate from the
    # per-tool response cap) and streams downloads to a bounded temp file.
    google_drive_extract_max_chars: int = Field(
        default=1_500_000, ge=10_000, le=5_000_000
    )
    google_drive_max_download_bytes: int = Field(
        default=25 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024
    )
    google_drive_chunk_chars: int = Field(default=1600, ge=200, le=4000)
    google_drive_chunk_overlap_chars: int = Field(default=150, ge=0, le=1000)
    google_drive_max_chunks: int = Field(default=5000, ge=1, le=50000)
    google_drive_tool_page_chars: int = Field(
        default=5500, ge=1000, le=11000
    )
    google_drive_preview_chars: int = Field(
        default=4000, ge=200, le=20000
    )
    google_allow_drive_delete: bool = False
    google_ui_url: str | None = None

    # Phase 4: capture inbox, ephemeral image input and proactive briefs.
    capture_gmail_enabled: bool = False
    capture_drive_enabled: bool = False
    capture_poll_interval_seconds: int = Field(default=300, ge=30, le=86400)
    capture_min_poll_interval_seconds: int = Field(default=30, ge=0, le=3600)
    capture_max_items_per_poll: int = Field(default=5, ge=1, le=25)
    capture_gmail_label: str = "athena"
    capture_drive_folder: str = "Athena Inbox"
    image_max_bytes: int = Field(
        default=5 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024
    )
    image_max_count: int = Field(default=3, ge=1, le=6)
    image_ttl_seconds: int = Field(default=600, ge=30, le=3600)
    briefing_enabled: bool = True
    briefing_calendar_minutes: int = Field(default=15, ge=1, le=240)
    briefing_evening_hour: int = Field(default=18, ge=0, le=23)
    briefing_horizon_hours: int = Field(default=48, ge=1, le=720)

    # Phase 5: in-app notification center and opt-in Telegram channel.
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    telegram_api_base_url: str = "https://api.telegram.org"
    telegram_poll_timeout_seconds: float = Field(default=25.0, ge=0.0, le=60.0)
    telegram_request_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    web_push_vapid_public_key: str | None = None
    web_push_vapid_private_key: SecretStr | None = None
    web_push_vapid_subject: str = "mailto:athena@example.invalid"
    web_push_ttl_seconds: int = Field(default=86400, ge=1, le=2419200)
    web_push_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    web_push_max_attempts: int = Field(default=2, ge=1, le=5)
    web_push_max_subscriptions_per_device: int = Field(
        default=5, ge=1, le=20
    )
    web_push_test_cooldown_seconds: int = Field(default=10, ge=0, le=300)
    notify_include_details: bool = False
    notify_dedupe_minutes: int = Field(default=30, ge=0, le=1440)
    notify_quiet_start_hour: int = Field(default=22, ge=0, le=23)
    notify_quiet_end_hour: int = Field(default=7, ge=0, le=23)
    notify_digest_hour: int = Field(default=9, ge=0, le=23)
    google_expiry_warning_days: int = Field(default=6, ge=1, le=60)

    # Phase 8: monitoring, storage mount safety, logging limits and backups.
    storage_mount_path: Path | None = Path("/mnt/seafile")
    require_storage_mount: bool = False
    storage_mountinfo_file: Path = Field(default=Path("/proc/self/mountinfo"))
    backup_dir: Path = Field(default=Path("backups"))
    backup_stale_hours: int = Field(default=48, ge=1, le=24 * 365)
    disk_warning_percent: int = Field(default=85, ge=1, le=100)
    disk_critical_percent: int = Field(default=95, ge=1, le=100)
    disk_min_free_bytes: int = Field(default=256 * 1024 * 1024, ge=0)
    log_max_bytes: int = Field(
        default=5 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024
    )
    log_backup_count: int = Field(default=3, ge=0, le=20)
    service_name: str = "athena.service"
    service_status_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    monitoring_stale_seconds: int = Field(default=30, ge=5, le=3600)
    wake_word_enabled: bool = False

    @field_validator("host")
    @classmethod
    def _validate_host(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned or len(cleaned) > 253:
            raise ValueError("host must be a non-empty IP address or hostname")
        if any(character.isspace() for character in cleaned):
            raise ValueError("host must not contain whitespace")
        if cleaned in {"localhost", "0.0.0.0", "::"}:
            return cleaned
        try:
            return str(ipaddress.ip_address(cleaned))
        except ValueError:
            pass
        labels = cleaned.rstrip(".").split(".")
        if labels and all(_HOST_LABEL_RE.fullmatch(label) for label in labels):
            return cleaned
        raise ValueError("host must be a valid IP address or hostname")

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("timezone must not be empty")
        try:
            ZoneInfo(cleaned)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone is not a valid IANA timezone") from exc
        return cleaned

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator(
        "data_dir",
        "log_dir",
        "models_config_file",
        "custom_provider_file",
        "identity_config_file",
        "backup_dir",
        "storage_mountinfo_file",
        mode="before",
    )
    @classmethod
    def _validate_directory(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                raise ValueError("directory path must not be empty")
            return Path(cleaned)
        return value

    @field_validator("upload_dir", mode="before")
    @classmethod
    def _validate_optional_upload_dir(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return Path(cleaned) if cleaned else None
        return value

    @field_validator("storage_mount_path", mode="before")
    @classmethod
    def _validate_optional_mount_path(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return Path(cleaned) if cleaned else None
        return value

    @field_validator("service_name")
    @classmethod
    def _validate_service_name(cls, value: str) -> str:
        if not _SERVICE_NAME_RE.fullmatch(value):
            raise ValueError("service_name must be a safe systemd .service unit name")
        return value

    @field_validator("upload_allowed_extensions", mode="before")
    @classmethod
    def _validate_upload_extensions(cls, value: Any) -> Any:
        from backend.app.file_parsers import normalize_extension

        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("upload_allowed_extensions must be comma-separated text")
        supported = {
            ".pdf",
            ".docx",
            ".md",
            ".markdown",
            ".txt",
            ".text",
            ".log",
            ".csv",
            ".tsv",
            ".xlsx",
            ".pptx",
            ".ipynb",
        }
        cleaned: list[str] = []
        for raw in value.split(","):
            item = raw.strip().lower()
            if not item:
                continue
            extension = normalize_extension(item)
            if extension not in supported:
                raise ValueError(
                    f"upload_allowed_extensions contains unsupported or unsafe format: {extension}"
                )
            if extension not in cleaned:
                cleaned.append(extension)
        return ",".join(cleaned)

    @model_validator(mode="after")
    def _validate_disk_thresholds(self) -> "Settings":
        if self.disk_critical_percent < self.disk_warning_percent:
            raise ValueError(
                "disk_critical_percent must be greater than or equal to disk_warning_percent"
            )
        if self.upload_chunk_overlap_chars >= self.upload_chunk_chars:
            raise ValueError(
                "upload_chunk_overlap_chars must be smaller than upload_chunk_chars"
            )
        upload_resolved = self.effective_upload_dir
        for root in self.file_allowed_root_paths:
            if upload_resolved == root or root in upload_resolved.parents:
                raise ValueError(
                    "upload_dir must be outside ATHENA_FILE_ALLOWED_ROOTS"
                )
        return self

    @field_validator("allowed_hosts")
    @classmethod
    def _validate_allowed_hosts(cls, value: str) -> str:
        hosts = [item.strip() for item in value.split(",") if item.strip()]
        if not hosts:
            raise ValueError("allowed_hosts must contain at least one host")
        for host in hosts:
            if not _HOST_RE.fullmatch(host):
                raise ValueError("allowed_hosts contains an invalid host")
        return ",".join(hosts)

    @field_validator("allowed_origins")
    @classmethod
    def _validate_allowed_origins(cls, value: str) -> str:
        origins = [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("allowed_origins must contain at least one origin")
        normalized: list[str] = []
        for origin in origins:
            parsed = urlparse(origin)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("allowed_origins entries must be http(s) origins")
            if parsed.username or parsed.password:
                raise ValueError("allowed_origins must not contain credentials")
            if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
                raise ValueError("allowed_origins entries must not contain paths")
            normalized.append(f"{parsed.scheme}://{parsed.netloc}")
        return ",".join(normalized)

    @field_validator("auth_password_hash", mode="before")
    @classmethod
    def _validate_auth_password_hash(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("auth_password_hash must be a string")
        cleaned = value.strip()
        if not cleaned:
            return None
        if not validate_password_hash(cleaned):
            raise ValueError("auth_password_hash must be a valid scrypt hash")
        return cleaned

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _default_provider(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "groq"
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator(
        "llm_api_key",
        "groq_api_key",
        "gemini_api_key",
        "voice_stt_api_key",
        "voice_tts_api_key",
        "tavily_api_key",
        "exa_api_key",
        "brave_search_api_key",
        "embeddings_custom_api_key",
        mode="before",
    )
    @classmethod
    def _validate_api_key(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("API key must be a string")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("search_provider_order")
    @classmethod
    def _validate_search_provider_order(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            return "tavily,exa,searxng"
        providers: list[str] = []
        for raw in cleaned.split(","):
            item = raw.strip()
            if not item:
                continue
            if item not in SEARCH_PROVIDER_NAMES:
                raise ValueError(
                    "search_provider_order contains an unsupported provider"
                )
            if item not in providers:
                providers.append(item)
        if not providers:
            raise ValueError("search_provider_order must name a provider")
        return ",".join(providers)

    @field_validator("searxng_url")
    @classmethod
    def _validate_searxng_url(cls, value: str) -> str:
        return validate_searxng_base_url(value)

    @field_validator(
        "llm_model",
        "voice_stt_model",
        "voice_tts_model",
        "voice_tts_voice",
        "embeddings_model",
    )
    @classmethod
    def _validate_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or any(char.isspace() for char in cleaned):
            raise ValueError("model identifiers must be single non-empty values")
        return cleaned

    @field_validator("embeddings_custom_model")
    @classmethod
    def _validate_optional_model(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned and any(char.isspace() for char in cleaned):
            raise ValueError("model identifiers must be single non-empty values")
        return cleaned

    @field_validator("embeddings_custom_base_url")
    @classmethod
    def _validate_optional_base_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned:
            return ""
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("base URLs must be http(s) URLs")
        if parsed.username or parsed.password:
            raise ValueError("base URLs must not contain credentials")
        if parsed.query or parsed.fragment:
            raise ValueError("base URLs must not contain query or fragment")
        return cleaned

    @field_validator("llm_base_url", "voice_stt_base_url", "voice_tts_base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("base URLs must be http(s) URLs")
        if parsed.username or parsed.password:
            raise ValueError("base URLs must not contain credentials")
        if parsed.query or parsed.fragment:
            raise ValueError("base URLs must not contain query or fragment")
        return cleaned

    @field_validator("file_allowed_roots", mode="before")
    @classmethod
    def _validate_file_allowed_roots(cls, value: Any) -> Any:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("file_allowed_roots must be a path list string")
        cleaned: list[str] = []
        for raw in value.split(os.pathsep):
            item = raw.strip()
            if not item:
                continue
            if "\x00" in item:
                raise ValueError("file_allowed_roots must not contain NUL bytes")
            if item.startswith("~"):
                item = str(Path(item).expanduser())
            path = Path(item)
            if not path.is_absolute():
                raise ValueError(
                    "file_allowed_roots entries must be absolute directories"
                )
            if path == Path(path.anchor):
                raise ValueError(
                    "file_allowed_roots must not include the filesystem root"
                )
            cleaned.append(path.as_posix())
        return os.pathsep.join(cleaned)

    @field_validator("system_prompt_file", mode="before")
    @classmethod
    def _validate_system_prompt_file(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return Path(cleaned) if cleaned else None
        return value

    @field_validator("google_client_id", mode="before")
    @classmethod
    def _validate_google_client_id(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                return None
            if len(cleaned) > 300 or any(char.isspace() for char in cleaned):
                raise ValueError("google_client_id must be a single value")
            return cleaned
        return value

    @field_validator("google_client_secret", mode="before")
    @classmethod
    def _validate_google_client_secret(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("google_client_secret must be a string")
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > 500 or any(char.isspace() for char in cleaned):
            raise ValueError("google_client_secret must be a single value")
        return SecretStr(cleaned)

    @field_validator("google_public_base_url")
    @classmethod
    def _validate_google_public_base_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned:
            return ""
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("google_public_base_url must be an http(s) origin")
        if parsed.username or parsed.password:
            raise ValueError("google_public_base_url must not contain credentials")
        if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            raise ValueError("google_public_base_url must not contain a path or query")
        hostname = (parsed.hostname or "").lower()
        loopback = hostname in {"127.0.0.1", "localhost", "::1"}
        if parsed.scheme != "https" and not loopback:
            raise ValueError(
                "google_public_base_url must use HTTPS for non-loopback hosts"
            )
        return f"{parsed.scheme}://{parsed.netloc}"

    @field_validator("google_redirect_path")
    @classmethod
    def _validate_google_redirect_path(cls, value: str) -> str:
        cleaned = value.strip()
        if (
            not cleaned
            or not cleaned.startswith("/")
            or len(cleaned) > 200
            or "?" in cleaned
            or "#" in cleaned
            or any(char.isspace() for char in cleaned)
        ):
            raise ValueError("google_redirect_path must be an absolute path")
        return cleaned

    @field_validator("google_read_services", "google_write_features", mode="before")
    @classmethod
    def _validate_google_feature_lists(cls, value: Any) -> Any:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("Google feature lists must be comma-separated text")
        items: list[str] = []
        for raw in value.split(","):
            item = raw.strip().lower()
            if not item:
                continue
            if item not in items:
                items.append(item)
        return ",".join(items)

    @field_validator("google_read_services")
    @classmethod
    def _validate_google_read_services(cls, value: str) -> str:
        items = [item for item in value.split(",") if item]
        unknown = [item for item in items if item not in GOOGLE_READ_SERVICES]
        if unknown:
            raise ValueError("google_read_services contains an unsupported service")
        return value

    @field_validator("google_write_features")
    @classmethod
    def _validate_google_write_features(cls, value: str) -> str:
        items = [item for item in value.split(",") if item]
        unknown = [item for item in items if item not in GOOGLE_WRITE_FEATURES]
        if unknown:
            raise ValueError("google_write_features contains an unsupported feature")
        return value

    @field_validator("google_token_file", mode="before")
    @classmethod
    def _validate_google_token_file(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                raise ValueError("google_token_file must not be empty")
            return Path(cleaned)
        return value

    @field_validator("google_ui_url", mode="before")
    @classmethod
    def _validate_google_ui_url(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("google_ui_url must be a URL")
        cleaned = value.strip()
        if not cleaned:
            return None
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("google_ui_url must be an http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("google_ui_url must not contain credentials")
        return cleaned

    @property
    def allowed_host_list(self) -> list[str]:
        return [item.strip() for item in self.allowed_hosts.split(",") if item.strip()]

    @property
    def effective_session_ttl_hours(self) -> int:
        if self.session_ttl_days is not None:
            return self.session_ttl_days * 24
        return self.session_ttl_hours

    @property
    def effective_session_ttl_seconds(self) -> int:
        return self.effective_session_ttl_hours * 3600

    @property
    def allowed_origin_list(self) -> list[str]:
        return [
            item.strip().rstrip("/")
            for item in self.allowed_origins.split(",")
            if item.strip()
        ]

    @property
    def database_path(self) -> Path:
        return self.data_dir / "athena.db"

    @property
    def provider_api_key(self) -> str | None:
        for secret in (self.groq_api_key, self.llm_api_key):
            if secret is not None:
                value = secret.get_secret_value().strip()
                if value:
                    return value
        return None

    @property
    def gemini_provider_api_key(self) -> str | None:
        if self.gemini_api_key is None:
            return None
        value = self.gemini_api_key.get_secret_value().strip()
        return value or None

    @property
    def voice_stt_provider_api_key(self) -> str | None:
        if self.voice_stt_api_key is not None:
            value = self.voice_stt_api_key.get_secret_value().strip()
            if value:
                return value
        return self.provider_api_key

    @property
    def voice_tts_provider_api_key(self) -> str | None:
        if self.voice_tts_api_key is not None:
            value = self.voice_tts_api_key.get_secret_value().strip()
            if value:
                return value
        return self.provider_api_key

    @property
    def tavily_search_api_key(self) -> str | None:
        if self.tavily_api_key is None:
            return None
        value = self.tavily_api_key.get_secret_value().strip()
        return value or None

    @property
    def exa_search_api_key(self) -> str | None:
        if self.exa_api_key is None:
            return None
        value = self.exa_api_key.get_secret_value().strip()
        return value or None

    @property
    def brave_search_api_key_value(self) -> str | None:
        if self.brave_search_api_key is None:
            return None
        value = self.brave_search_api_key.get_secret_value().strip()
        return value or None

    @property
    def searxng_base_url(self) -> str:
        return self.searxng_url.strip().rstrip("/")

    @property
    def effective_search_provider_order(self) -> list[str]:
        order = [
            item
            for item in self.search_provider_order.split(",")
            if item
        ]
        if self.search_provider == "brave" and "brave" not in order:
            order.insert(0, "brave")
        return order

    @property
    def upload_allowed_extension_set(self) -> frozenset[str]:
        return frozenset(
            item for item in self.upload_allowed_extensions.split(",") if item
        )

    @property
    def effective_upload_dir(self) -> Path:
        if self.upload_dir is None:
            return (self.data_dir / "uploads").resolve(strict=False)
        upload_dir = self.upload_dir.expanduser()
        if not upload_dir.is_absolute():
            upload_dir = Path.cwd() / upload_dir
        return upload_dir.resolve(strict=False)

    @property
    def file_allowed_root_paths(self) -> tuple[Path, ...]:
        paths: list[Path] = []
        for raw in self.file_allowed_roots.split(os.pathsep):
            item = raw.strip()
            if not item:
                continue
            resolved = Path(item).expanduser().resolve(strict=False)
            if resolved not in paths:
                paths.append(resolved)
        return tuple(paths)

    @property
    def google_read_service_list(self) -> list[str]:
        return [item for item in self.google_read_services.split(",") if item]

    @property
    def google_write_feature_list(self) -> list[str]:
        return [item for item in self.google_write_features.split(",") if item]

    @property
    def google_client_id_value(self) -> str | None:
        if self.google_client_id is None:
            return None
        value = self.google_client_id.strip()
        return value or None

    @property
    def google_client_secret_value(self) -> str | None:
        if self.google_client_secret is None:
            return None
        value = self.google_client_secret.get_secret_value().strip()
        return value or None

    @property
    def google_redirect_uri(self) -> str | None:
        if not self.google_public_base_url:
            return None
        return f"{self.google_public_base_url}{self.google_redirect_path}"

    @property
    def google_configured(self) -> bool:
        return bool(
            self.google_enabled
            and self.google_client_id_value
            and self.google_client_secret_value
            and self.google_redirect_uri
        )

    def credential_value(self, credential_name: str) -> str | None:
        """Resolve an allowlisted provider credential name safely."""
        mapping = {
            "groq_api_key": self.provider_api_key,
            "gemini_api_key": self.gemini_provider_api_key,
            "google_client_secret": self.google_client_secret_value,
        }
        return mapping.get(credential_name)

    @property
    def provider_configured(self) -> bool:
        return self.provider_api_key is not None

    @property
    def auth_configured(self) -> bool:
        return self.auth_password_hash is not None

    @property
    def secret_values(self) -> list[str]:
        values: list[str] = []
        for secret in (
            self.llm_api_key,
            self.groq_api_key,
            self.gemini_api_key,
            self.voice_stt_api_key,
            self.voice_tts_api_key,
            self.tavily_api_key,
            self.exa_api_key,
            self.brave_search_api_key,
            self.google_client_secret,
            self.telegram_bot_token,
            self.web_push_vapid_private_key,
            self.embeddings_custom_api_key,
        ):
            if secret is not None:
                raw = secret.get_secret_value().strip()
                if raw and raw not in values:
                    values.append(raw)
        if self.auth_password_hash is not None:
            hash_value = self.auth_password_hash.get_secret_value()
            if hash_value and hash_value not in values:
                values.append(hash_value)
        return values


def format_settings_error(exc: ValidationError) -> str:
    """Format validation errors without echoing secret input values."""
    lines = ["Configuration error(s):"]
    for error in exc.errors(include_input=False, include_url=False):
        location = ".".join(str(part) for part in error.get("loc", ()))
        message = error.get("msg", "invalid value")
        lines.append(f"- {location}: {message}")
    return "\n".join(lines)
