"""Structured JSON logging with request IDs and secret redaction."""

from __future__ import annotations

import json
import logging
import re
import shutil
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
_active_redactor: "SecretRedactor | None" = None


def register_secret(secret: str | None) -> None:
    """Register a runtime secret with the active logging redactor."""
    if _active_redactor is not None:
        _active_redactor.add_secret(secret)

_PATTERN_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[A-Za-z0-9._~+/=\-]+"),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=\-]+"), r"\1[REDACTED]"),
    (re.compile(r"\b(gsk_[A-Za-z0-9_\-]{8,})\b"), "[REDACTED]"),
    (re.compile(r"\b(sk-[A-Za-z0-9_\-]{8,})\b"), "[REDACTED]"),
    (re.compile(r"\b(AIza[0-9A-Za-z_\-]{20,})\b"), "[REDACTED]"),
    (re.compile(r"\b(ya29\.[A-Za-z0-9._\-]{10,})"), "[REDACTED]"),
    (re.compile(r"\b(1//[A-Za-z0-9._\-]{10,})"), "[REDACTED]"),
    (re.compile(r"\b(GOCSPX-[A-Za-z0-9._\-]{6,})"), "[REDACTED]"),
    (
        re.compile(r"(?i)(api[_-]?key\s*[:=]\s*)[^\s,;\"']+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            r"scrypt\$\d+\$\d+\$\d+\$[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+"
        ),
        "[REDACTED]",
    ),
)


class SecretRedactor:
    """Redact configured secret values and common credential shapes."""

    def __init__(self, secrets: list[str] | None = None) -> None:
        self._secrets = sorted(
            {s for s in (secrets or []) if isinstance(s, str) and s},
            key=len,
            reverse=True,
        )

    def add_secret(self, secret: str | None) -> None:
        """Add a runtime secret value and keep longest-first ordering."""
        if not isinstance(secret, str) or not secret:
            return
        if secret in self._secrets:
            return
        self._secrets = sorted(
            {*self._secrets, secret}, key=len, reverse=True
        )

    def redact(self, text: str) -> str:
        """Return text with configured secrets and credential patterns removed."""
        result = str(text)
        for secret in self._secrets:
            result = result.replace(secret, "[REDACTED]")
        for pattern, replacement in _PATTERN_REPLACEMENTS:
            result = pattern.sub(replacement, result)
        return result

    def redact_value(self, value: Any) -> Any:
        """Recursively redact strings in log field values."""
        if isinstance(value, str):
            return self.redact(value)
        if isinstance(value, dict):
            return {
                str(k): self.redact_value(v)
                for k, v in value.items()
                if isinstance(k, str) and k.isidentifier()
            }
        if isinstance(value, (list, tuple)):
            return [self.redact_value(item) for item in value]
        if value is None or isinstance(value, (bool, int, float)):
            return value
        return self.redact(str(value))


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log record."""

    def __init__(self, redactor: SecretRedactor) -> None:
        super().__init__()
        self.redactor = redactor

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": self.redactor.redact(record.getMessage()),
        }
        request_id = getattr(record, "request_id", None) or request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            for key, value in fields.items():
                if isinstance(key, str) and key.isidentifier():
                    payload[key] = self.redactor.redact_value(value)
        if record.exc_info:
            payload["exception"] = self.redactor.redact(
                self.formatException(record.exc_info)
            )
        return json.dumps(payload, ensure_ascii=False, default=str)


def file_logging_allowed(settings: Any) -> tuple[bool, str | None]:
    """Return whether file logging is safe given available disk space."""
    try:
        free_bytes = shutil.disk_usage(settings.log_dir).free
    except OSError:
        return False, "log_disk_unavailable"
    minimum = int(getattr(settings, "disk_min_free_bytes", 0))
    if minimum > 0 and free_bytes <= minimum:
        return False, "low_disk_space"
    return True, None


def configure_logging(settings: Any) -> logging.Logger:
    """Configure the 'athena' logger for structured stderr/file output."""
    logger = logging.getLogger("athena")
    logger.setLevel(settings.log_level)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass

    global _active_redactor
    redactor = SecretRedactor(settings.secret_values)
    _active_redactor = redactor
    formatter = JsonFormatter(redactor)

    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    if settings.log_to_file:
        settings.log_dir.mkdir(parents=True, exist_ok=True)
        allowed, reason = file_logging_allowed(settings)
        if allowed:
            file_handler = RotatingFileHandler(
                settings.log_dir / "athena.log",
                maxBytes=int(getattr(settings, "log_max_bytes", 5 * 1024 * 1024)),
                backupCount=int(getattr(settings, "log_backup_count", 3)),
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        else:
            logger.warning(
                "file_logging_disabled",
                extra={"fields": {"reason": reason}},
            )

    return logger
