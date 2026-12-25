"""In-app notification center with optional Telegram long-poll delivery.

The in-app center is always on and stores only short, user-facing summary
text. Telegram is strictly opt-in through environment configuration, uses
long polling (never webhooks) and ignores other chats and bot commands.
Notification text never includes message bodies, page content, email content
or credentials.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from starlette.concurrency import run_in_threadpool

from backend.app.time_utils import utc_now_iso
from backend.app.web_push import WebPushChannel

logger = logging.getLogger("athena")

PRIORITIES = ("low", "normal", "urgent")
CHANNEL_STATES = ("pending", "held", "delivered", "skipped", "failed")
_MAX_TITLE_CHARS = 180
_MAX_BODY_CHARS = 600
_MAX_TELEGRAM_CHARS = 4000


def _utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _public(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "kind": row.get("kind"),
        "title": row.get("title"),
        "body": row.get("body"),
        "priority": row.get("priority"),
        "action_label": row.get("action_label"),
        "action_target": row.get("action_target"),
        "status": row.get("status"),
        "channel_state": row.get("channel_state"),
        "deliver_at": row.get("deliver_at"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "delivered_at": row.get("delivered_at"),
        "read_at": row.get("read_at"),
    }


def insert_notification_row(
    conn: Any,
    *,
    kind: str,
    title: str,
    body: str,
    priority: str,
    action_label: str | None,
    action_target: str | None,
    dedupe_key: str | None,
    channel_state: str,
    deliver_at: str,
    created_at: str,
) -> dict[str, Any]:
    """Insert a notification row using an existing connection/transaction."""
    notification_id = str(uuid4())
    now = created_at
    conn.execute(
        """
        INSERT INTO notifications (
            id, kind, title, body, priority, action_label,
            action_target, dedupe_key, status, channel_state,
            deliver_at, created_at, updated_at, delivered_at,
            read_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unread', ?, ?, ?, ?,
                NULL, NULL)
        """,
        (
            notification_id,
            kind,
            title,
            body,
            priority,
            action_label,
            action_target,
            dedupe_key,
            channel_state,
            deliver_at,
            now,
            now,
        ),
    )
    row = conn.execute(
        "SELECT * FROM notifications WHERE id = ?", (notification_id,)
    ).fetchone()
    return dict(row) if row is not None else {}


class NotificationRepository:
    """Persistence for the in-app notification center and channel delivery."""

    def __init__(self, database: Any) -> None:
        self.database = database

    def insert_record(
        self, record: dict[str, Any], *, conn: Any = None
    ) -> dict[str, Any]:
        """Insert a pre-built notification record, atomically if conn given."""
        if conn is not None:
            return insert_notification_row(conn, **record)
        with self.database.connect() as own_conn:
            with own_conn:
                return insert_notification_row(own_conn, **record)

    def find_recent(
        self, *, dedupe_key: str, since_iso: str
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM notifications
                WHERE dedupe_key = ? AND created_at >= ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1
                """,
                (dedupe_key, since_iso),
            ).fetchone()
        return dict(row) if row is not None else None

    def insert(
        self,
        *,
        kind: str,
        title: str,
        body: str,
        priority: str,
        action_label: str | None,
        action_target: str | None,
        dedupe_key: str | None,
        channel_state: str,
        deliver_at: str,
        created_at: str,
    ) -> dict[str, Any]:
        with self.database.connect() as conn:
            with conn:
                return insert_notification_row(
                    conn,
                    kind=kind,
                    title=title,
                    body=body,
                    priority=priority,
                    action_label=action_label,
                    action_target=action_target,
                    dedupe_key=dedupe_key,
                    channel_state=channel_state,
                    deliver_at=deliver_at,
                    created_at=created_at,
                )

    def get(self, notification_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM notifications WHERE id = ?", (notification_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def list(
        self,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int, int]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        else:
            clauses.append("status != 'dismissed'")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.connect() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) AS count FROM notifications {where}",
                    params,
                ).fetchone()["count"]
            )
            unread = int(
                conn.execute(
                    "SELECT COUNT(*) AS count FROM notifications WHERE status = 'unread'"
                ).fetchone()["count"]
            )
            rows = conn.execute(
                f"""
                SELECT * FROM notifications {where}
                ORDER BY created_at DESC, rowid DESC
                LIMIT ? OFFSET ?
                """,
                (*params, limit, offset),
            ).fetchall()
        return [dict(row) for row in rows], total, unread

    def unread_count(self) -> int:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM notifications WHERE status = 'unread'"
            ).fetchone()
        return int(row["count"]) if row is not None else 0

    def mark_read(self, notification_id: str, *, now_iso: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE notifications
                    SET status = 'read', read_at = COALESCE(read_at, ?),
                        updated_at = ?
                    WHERE id = ? AND status = 'unread'
                    """,
                    (now_iso, now_iso, notification_id),
                )
                row = conn.execute(
                    "SELECT * FROM notifications WHERE id = ?", (notification_id,)
                ).fetchone()
        return dict(row) if row is not None else None

    def mark_dismissed(
        self, notification_id: str, *, now_iso: str
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE notifications
                    SET status = 'dismissed', updated_at = ?
                    WHERE id = ? AND status != 'dismissed'
                    """,
                    (now_iso, notification_id),
                )
                row = conn.execute(
                    "SELECT * FROM notifications WHERE id = ?", (notification_id,)
                ).fetchone()
        return dict(row) if row is not None else None

    def mark_all_read(self, *, now_iso: str) -> int:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE notifications
                    SET status = 'read', read_at = COALESCE(read_at, ?),
                        updated_at = ?
                    WHERE status = 'unread'
                    """,
                    (now_iso, now_iso),
                )
        return int(cursor.rowcount or 0)

    def due_channel(self, *, now_iso: str, limit: int = 100) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM notifications
                WHERE channel_state IN ('pending', 'held')
                  AND deliver_at <= ?
                ORDER BY deliver_at ASC, rowid ASC
                LIMIT ?
                """,
                (now_iso, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def set_channel_state(
        self,
        notification_id: str,
        *,
        state: str,
        now_iso: str,
        delivered_at: str | None = None,
    ) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE notifications
                    SET channel_state = ?, delivered_at = COALESCE(?, delivered_at),
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (state, delivered_at, now_iso, notification_id),
                )


class TelegramChannel:
    """Minimal Telegram Bot API client using long polling only.

    The bot token is only used in request URLs and is never logged. Incoming
    updates from other chats and all bot commands are ignored.
    """

    def __init__(
        self,
        *,
        token: str | None,
        chat_id: str | None,
        base_url: str = "https://api.telegram.org",
        poll_timeout_seconds: float = 25.0,
        request_timeout_seconds: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._token = (token or "").strip()
        self.chat_id = (chat_id or "").strip()
        self.base_url = base_url.rstrip("/")
        self.poll_timeout_seconds = max(0.0, float(poll_timeout_seconds))
        self.request_timeout_seconds = max(0.1, float(request_timeout_seconds))
        self.transport = transport
        self._offset: int | None = None

    @property
    def enabled(self) -> bool:
        return bool(self._token and self.chat_id)

    def _url(self, method: str) -> str:
        return f"{self.base_url}/bot{self._token}/{method}"

    def send_message(self, text: str) -> bool:
        if not self.enabled:
            return False
        payload = {
            "chat_id": self.chat_id,
            "text": text[:_MAX_TELEGRAM_CHARS],
            "disable_web_page_preview": True,
        }
        try:
            with httpx.Client(
                timeout=self.request_timeout_seconds,
                transport=self.transport,
            ) as client:
                response = client.post(
                    self._url("sendMessage"), json=payload
                )
            if response.status_code != 200:
                return False
            body = response.json()
            return bool(isinstance(body, dict) and body.get("ok") is True)
        except Exception:
            return False

    def format_notification(self, row: dict[str, Any], *, include_details: bool) -> str:
        if not include_details:
            return "You have a new ATHENA notification. Open ATHENA to view it."
        title = " ".join(str(row.get("title") or "Notification").split())[:200]
        body = " ".join(str(row.get("body") or "").split())[:600]
        return f"ATHENA: {title}\n{body}".strip()

    def format_digest(self, rows: list[dict[str, Any]], *, include_details: bool) -> str:
        count = len(rows)
        if not include_details:
            return (
                f"ATHENA daily digest: {count} new notification"
                f"{'' if count == 1 else 's'}. Open ATHENA to view them."
            )
        lines = [f"ATHENA daily digest ({count}):"]
        for row in rows[:20]:
            title = " ".join(str(row.get("title") or "Notification").split())[:160]
            lines.append(f"- {title}")
        return "\n".join(lines)[:_MAX_TELEGRAM_CHARS]

    def poll_once(self) -> dict[str, Any]:
        """Fetch pending updates once; ignore other chats and all commands."""
        if not self.enabled:
            return {"enabled": False, "offset": self._offset, "ignored": 0}
        params: dict[str, Any] = {
            "timeout": self.poll_timeout_seconds,
            "allowed_updates": '["message"]',
        }
        if self._offset is not None:
            params["offset"] = self._offset
        try:
            with httpx.Client(
                timeout=self.request_timeout_seconds
                + self.poll_timeout_seconds,
                transport=self.transport,
            ) as client:
                response = client.get(
                    self._url("getUpdates"), params=params
                )
            if response.status_code != 200:
                return {"enabled": True, "offset": self._offset, "ignored": 0}
            payload = response.json()
        except Exception as exc:
            logger.error(
                "telegram_poll_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return {"enabled": True, "offset": self._offset, "ignored": 0}
        updates = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(updates, list):
            return {"enabled": True, "offset": self._offset, "ignored": 0}
        ignored = 0
        max_update_id: int | None = None
        for update in updates:
            if not isinstance(update, dict):
                continue
            update_id = update.get("update_id")
            if isinstance(update_id, int) and (
                max_update_id is None or update_id > max_update_id
            ):
                max_update_id = update_id
            # Every inbound update is intentionally ignored: this bot is a
            # one-way notification channel and does not accept commands.
            ignored += 1
        if max_update_id is not None:
            self._offset = max_update_id + 1
        return {"enabled": True, "offset": self._offset, "ignored": ignored}


class NotificationService:
    """Creates deduplicated notifications and delivers them by channel."""

    def __init__(
        self,
        *,
        settings: Any,
        repository: NotificationRepository,
        telegram: TelegramChannel | None = None,
        web_push: WebPushChannel | None = None,
        google_service: Any = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.telegram = telegram
        self.web_push = web_push
        self.google = google_service
        self._now_fn = now_fn

    def _now(self) -> datetime:
        if self._now_fn is not None:
            return self._now_fn().astimezone(timezone.utc)
        return datetime.now(timezone.utc)

    def _tz(self) -> ZoneInfo:
        try:
            return ZoneInfo(self.settings.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo("UTC")

    def _clean_text(self, value: Any, *, limit: int, collapse: bool = True) -> str:
        text = str(value or "")
        for secret in getattr(self.settings, "secret_values", []) or []:
            if secret:
                text = text.replace(secret, "[redacted]")
        text = text.replace("\x00", " ")
        if collapse:
            text = " ".join(text.split())
        else:
            text = text.strip()
        return text[:limit]

    def _is_quiet(self, local_now: datetime) -> bool:
        start = int(getattr(self.settings, "notify_quiet_start_hour", 22))
        end = int(getattr(self.settings, "notify_quiet_end_hour", 7))
        if start == end:
            return False
        hour = local_now.hour
        if start > end:
            return hour >= start or hour < end
        return start <= hour < end

    def _next_quiet_end(self, local_now: datetime) -> datetime:
        tz = self._tz()
        end = int(getattr(self.settings, "notify_quiet_end_hour", 7))
        candidate = local_now.replace(
            hour=end, minute=0, second=0, microsecond=0
        )
        if candidate <= local_now:
            candidate = candidate + timedelta(days=1)
        return candidate.astimezone(timezone.utc)

    def _next_digest(self, local_now: datetime) -> datetime:
        digest_hour = int(getattr(self.settings, "notify_digest_hour", 9))
        candidate = local_now.replace(
            hour=digest_hour, minute=0, second=0, microsecond=0
        )
        if candidate <= local_now:
            candidate = candidate + timedelta(days=1)
        return candidate.astimezone(timezone.utc)

    def _schedule(
        self, priority: str, now_utc: datetime
    ) -> tuple[str, str]:
        local_now = now_utc.astimezone(self._tz())
        if priority == "urgent":
            return "pending", _utc_iso(now_utc)
        if priority == "low":
            return "held", _utc_iso(self._next_digest(local_now))
        if self._is_quiet(local_now):
            return "held", _utc_iso(self._next_quiet_end(local_now))
        return "pending", _utc_iso(now_utc)

    def build_record(
        self,
        *,
        kind: str,
        title: str,
        body: str = "",
        priority: str = "normal",
        dedupe_key: str | None = None,
        action_label: str | None = None,
        action_target: str | None = None,
        in_app_only: bool = False,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Build a cleaned notification record without inserting it.

        Enables callers to persist the notification in the same SQLite
        transaction as related state changes.
        """
        now_utc = (now or self._now()).astimezone(timezone.utc)
        clean_priority = priority if priority in PRIORITIES else "normal"
        clean_kind = self._clean_text(kind, limit=40) or "system"
        clean_title = self._clean_text(title, limit=_MAX_TITLE_CHARS) or "Notification"
        clean_body = self._clean_text(body, limit=_MAX_BODY_CHARS, collapse=False)
        clean_action_label = (
            self._clean_text(action_label, limit=60) if action_label else None
        )
        clean_action_target = (
            self._clean_text(action_target, limit=40) if action_target else None
        )
        clean_dedupe = (
            self._clean_text(dedupe_key, limit=200) if dedupe_key else None
        )
        now_iso = _utc_iso(now_utc)
        if in_app_only:
            channel_state, deliver_at = "skipped", now_iso
        else:
            channel_state, deliver_at = self._schedule(clean_priority, now_utc)
        return {
            "kind": clean_kind,
            "title": clean_title,
            "body": clean_body,
            "priority": clean_priority,
            "action_label": clean_action_label,
            "action_target": clean_action_target,
            "dedupe_key": clean_dedupe,
            "channel_state": channel_state,
            "deliver_at": deliver_at,
            "created_at": now_iso,
        }

    def notify(
        self,
        *,
        kind: str,
        title: str,
        body: str = "",
        priority: str = "normal",
        dedupe_key: str | None = None,
        action_label: str | None = None,
        action_target: str | None = None,
        now: datetime | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Create an in-app notification (deduplicated) and schedule delivery."""
        now_utc = (now or self._now()).astimezone(timezone.utc)
        clean_priority = priority if priority in PRIORITIES else "normal"
        clean_kind = self._clean_text(kind, limit=40) or "system"
        clean_title = self._clean_text(title, limit=_MAX_TITLE_CHARS) or "Notification"
        clean_body = self._clean_text(body, limit=_MAX_BODY_CHARS, collapse=False)
        clean_action_label = (
            self._clean_text(action_label, limit=60) if action_label else None
        )
        clean_action_target = (
            self._clean_text(action_target, limit=40) if action_target else None
        )
        clean_dedupe = (
            self._clean_text(dedupe_key, limit=200) if dedupe_key else None
        )
        now_iso = _utc_iso(now_utc)
        if clean_dedupe:
            window_minutes = int(
                getattr(self.settings, "notify_dedupe_minutes", 30)
            )
            if window_minutes > 0:
                since = _utc_iso(now_utc - timedelta(minutes=window_minutes))
                existing = self.repository.find_recent(
                    dedupe_key=clean_dedupe, since_iso=since
                )
                if existing is not None:
                    return _public(existing), False
        channel_state, deliver_at = self._schedule(clean_priority, now_utc)
        row = self.repository.insert(
            kind=clean_kind,
            title=clean_title,
            body=clean_body,
            priority=clean_priority,
            action_label=clean_action_label,
            action_target=clean_action_target,
            dedupe_key=clean_dedupe,
            channel_state=channel_state,
            deliver_at=deliver_at,
            created_at=now_iso,
        )
        logger.info(
            "notification_created",
            extra={
                "fields": {
                    "kind": clean_kind,
                    "priority": clean_priority,
                    "channel_state": channel_state,
                }
            },
        )
        return _public(row), True

    # ------------------------------------------------------------------
    # Producers: briefings, reminders and Google health
    # ------------------------------------------------------------------

    def notify_briefing(
        self, briefing: dict[str, Any], *, now: datetime | None = None
    ) -> tuple[dict[str, Any], bool]:
        title = str(briefing.get("title") or "Upcoming briefing")
        body = str(briefing.get("body") or "")
        return self.notify(
            kind="briefing",
            title=title,
            body=body,
            priority="normal",
            dedupe_key=f"briefing:{briefing.get('id')}",
            action_label="Open workspace",
            action_target="workspace",
            now=now,
        )

    def notify_reminder(
        self, delivery: dict[str, Any], *, now: datetime | None = None
    ) -> tuple[dict[str, Any], bool]:
        title = str(delivery.get("title") or "Reminder")
        reminder_id = str(delivery.get("reminder_id") or "")
        scheduled_for = str(delivery.get("scheduled_for") or "")
        return self.notify(
            kind="reminder",
            title=title,
            body="Reminder due.",
            priority="normal",
            dedupe_key=f"reminder:{reminder_id}:{scheduled_for}",
            action_label="Open tasks",
            action_target="tasks",
            now=now,
        )

    def handle_google_reauth(
        self, *, now: datetime | None = None
    ) -> tuple[dict[str, Any], bool]:
        """Called when Google rejects a refresh token with invalid_grant."""
        return self.notify(
            kind="google_expiry",
            title="Reconnect Google",
            body=(
                "Google authorization expired or was revoked. "
                "Reconnect Google in Integrations."
            ),
            priority="normal",
            dedupe_key="google_reconnect",
            action_label="Reconnect Google",
            action_target="google",
            now=now,
        )

    def check_google_health(
        self, now: datetime | None = None
    ) -> list[dict[str, Any]]:
        """Create a reconnect warning for reauth or near-expiry tokens."""
        google = self.google
        if google is None:
            return []
        now_utc = (now or self._now()).astimezone(timezone.utc)
        created: list[dict[str, Any]] = []
        try:
            status = google.status()
        except Exception as exc:
            logger.error(
                "notification_google_status_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return []
        if not isinstance(status, dict):
            return []
        if status.get("needs_reauth") or status.get("token_store_error"):
            row, was_created = self.handle_google_reauth(now=now_utc)
            if was_created:
                created.append(row)
            return created
        if status.get("connected"):
            token: dict[str, Any] | None = None
            try:
                token = google.token_store.load()
            except Exception:
                token = None
            if isinstance(token, dict) and not token.get("refresh_token"):
                expiry = _parse_iso(token.get("expiry"))
                warning_days = int(
                    getattr(self.settings, "google_expiry_warning_days", 6)
                )
                if expiry is not None and expiry <= now_utc + timedelta(
                    days=warning_days
                ):
                    row, was_created = self.notify(
                        kind="google_expiry",
                        title="Google connection expiring soon",
                        body=(
                            "The Google connection expires soon and cannot "
                            "refresh automatically. Reconnect Google in Integrations."
                        ),
                        priority="normal",
                        dedupe_key="google_reconnect",
                        action_label="Reconnect Google",
                        action_target="google",
                        now=now_utc,
                    )
                    if was_created:
                        created.append(row)
        return created

    # ------------------------------------------------------------------
    # Channel delivery
    # ------------------------------------------------------------------

    def _telegram_enabled(self) -> bool:
        return bool(self.telegram is not None and self.telegram.enabled)

    def _web_push_enabled(self) -> bool:
        return bool(
            self.web_push is not None
            and self.web_push.enabled
            and self.web_push.has_active_subscriptions()
        )

    def _channel_enabled(self) -> bool:
        return self._telegram_enabled() or self._web_push_enabled()

    def _send_telegram(self, text: str, *, event: str) -> bool:
        if not self._telegram_enabled():
            return False
        assert self.telegram is not None
        try:
            return bool(self.telegram.send_message(text))
        except Exception as exc:
            logger.error(
                event,
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return False

    def _send_web_push_notification(
        self, row: dict[str, Any], *, include_details: bool
    ) -> dict[str, int]:
        if not self._web_push_enabled():
            return {"delivered": 0, "failed": 0, "removed": 0}
        assert self.web_push is not None
        try:
            return self.web_push.send_notification(
                row, include_details=include_details
            )
        except Exception as exc:
            logger.error(
                "notification_web_push_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return {"delivered": 0, "failed": 1, "removed": 0}

    def _send_web_push_digest(
        self, rows: list[dict[str, Any]], *, include_details: bool
    ) -> dict[str, int]:
        if not self._web_push_enabled():
            return {"delivered": 0, "failed": 0, "removed": 0}
        assert self.web_push is not None
        try:
            return self.web_push.send_digest(
                rows, include_details=include_details
            )
        except Exception as exc:
            logger.error(
                "notification_web_push_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return {"delivered": 0, "failed": 1, "removed": 0}

    def run_due(
        self, now: datetime | None = None, *, limit: int = 100
    ) -> dict[str, int]:
        now_utc = (now or self._now()).astimezone(timezone.utc)
        now_iso = _utc_iso(now_utc)
        due = self.repository.due_channel(now_iso=now_iso, limit=limit)
        result = {
            "delivered": 0,
            "skipped": 0,
            "failed": 0,
            "digests": 0,
            "push_delivered": 0,
            "push_failed": 0,
            "push_removed": 0,
        }
        if not due:
            return result
        telegram_enabled = self._telegram_enabled()
        push_enabled = self._web_push_enabled()
        if not telegram_enabled and not push_enabled:
            for row in due:
                self.repository.set_channel_state(
                    str(row["id"]), state="skipped", now_iso=now_iso
                )
                result["skipped"] += 1
            return result
        include_details = bool(
            getattr(self.settings, "notify_include_details", False)
        )
        low_rows = [row for row in due if row.get("priority") == "low"]
        other_rows = [row for row in due if row.get("priority") != "low"]
        for row in other_rows:
            telegram_ok = False
            if telegram_enabled:
                assert self.telegram is not None
                telegram_ok = self._send_telegram(
                    self.telegram.format_notification(
                        row, include_details=include_details
                    ),
                    event="notification_delivery_failed",
                )
            push_result = self._send_web_push_notification(
                row, include_details=include_details
            )
            result["push_delivered"] += push_result["delivered"]
            result["push_failed"] += push_result["failed"]
            result["push_removed"] += push_result["removed"]
            ok = telegram_ok or push_result["delivered"] > 0
            state = "delivered" if ok else "failed"
            self.repository.set_channel_state(
                str(row["id"]),
                state=state,
                now_iso=now_iso,
                delivered_at=now_iso if ok else None,
            )
            result["delivered" if ok else "failed"] += 1
        if low_rows:
            telegram_ok = False
            if telegram_enabled:
                assert self.telegram is not None
                telegram_ok = self._send_telegram(
                    self.telegram.format_digest(
                        low_rows, include_details=include_details
                    ),
                    event="notification_digest_failed",
                )
            push_result = self._send_web_push_digest(
                low_rows, include_details=include_details
            )
            result["push_delivered"] += push_result["delivered"]
            result["push_failed"] += push_result["failed"]
            result["push_removed"] += push_result["removed"]
            digest_ok = telegram_ok or push_result["delivered"] > 0
            for row in low_rows:
                self.repository.set_channel_state(
                    str(row["id"]),
                    state="delivered" if digest_ok else "failed",
                    now_iso=now_iso,
                    delivered_at=now_iso if digest_ok else None,
                )
            if digest_ok:
                result["digests"] += 1
                result["delivered"] += len(low_rows)
            else:
                result["failed"] += len(low_rows)
        return result

    def run_once(self, now: datetime | None = None) -> dict[str, Any]:
        now_utc = (now or self._now()).astimezone(timezone.utc)
        google_created = self.check_google_health(now=now_utc)
        delivery = self.run_due(now=now_utc)
        return {
            "google_warnings": len(google_created),
            **delivery,
        }

    # ------------------------------------------------------------------
    # In-app center operations
    # ------------------------------------------------------------------

    def list_notifications(
        self,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int, int]:
        rows, total, unread = self.repository.list(
            status=status, limit=limit, offset=offset
        )
        return [_public(row) for row in rows], total, unread

    def unread_count(self) -> int:
        return self.repository.unread_count()

    def mark_read(self, notification_id: str) -> dict[str, Any] | None:
        row = self.repository.mark_read(
            notification_id, now_iso=_utc_iso(self._now())
        )
        return _public(row) if row is not None else None

    def mark_dismissed(self, notification_id: str) -> dict[str, Any] | None:
        row = self.repository.mark_dismissed(
            notification_id, now_iso=_utc_iso(self._now())
        )
        return _public(row) if row is not None else None

    def mark_all_read(self) -> int:
        return self.repository.mark_all_read(now_iso=_utc_iso(self._now()))


class NotificationScheduler:
    """Background scheduler for Google health checks and due deliveries."""

    def __init__(
        self,
        service: NotificationService,
        *,
        interval_seconds: int = 15,
        enabled: bool = True,
    ) -> None:
        self.service = service
        self.interval_seconds = max(1, int(interval_seconds))
        self.enabled = enabled
        self._task: asyncio.Task[None] | None = None

    async def tick(self, now: datetime | None = None) -> dict[str, Any]:
        return await run_in_threadpool(self.service.run_once, now)

    async def start(self) -> None:
        if not self.enabled or self._task is not None:
            return
        try:
            await self.tick()
        except Exception as exc:
            logger.error(
                "notification_scheduler_startup_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.interval_seconds)
                try:
                    await self.tick()
                except Exception as exc:
                    logger.error(
                        "notification_scheduler_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
        except asyncio.CancelledError:
            return

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


class TelegramPoller:
    """Long-poll loop for the opt-in Telegram bot channel."""

    def __init__(
        self,
        channel: TelegramChannel,
        *,
        enabled: bool = True,
    ) -> None:
        self.channel = channel
        self.enabled = enabled
        self._task: asyncio.Task[None] | None = None

    async def tick(self) -> dict[str, Any]:
        return await run_in_threadpool(self.channel.poll_once)

    async def start(self) -> None:
        if not self.enabled or not self.channel.enabled or self._task is not None:
            return
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        try:
            while True:
                try:
                    result = await self.tick()
                except Exception as exc:
                    logger.error(
                        "telegram_poller_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
                    result = None
                if not result or result.get("ignored", 0) == 0:
                    await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            return

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
