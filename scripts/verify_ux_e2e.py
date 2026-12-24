#!/usr/bin/env python3
"""Offline UX end-to-end, leakage, bundle and test-suite gate.

Runs against a temporary database and a deterministic synthetic provider; it
never calls a real provider, Google, Telegram, search or webpage. Synthetic
sentinel values are used to prove secrets and message content do not leak into
API responses, logs, notifications, activity or audit records. Sentinel values
are never printed.

Usage:
    .venv/bin/python scripts/verify_ux_e2e.py
    .venv/bin/python scripts/verify_ux_e2e.py --skip-suites
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

warnings.filterwarnings(
    "ignore",
    message="Using `httpx` with `starlette.testclient` is deprecated",
)

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from backend.app.main import create_app  # noqa: E402
from backend.tests.helpers import (  # noqa: E402
    DEFAULT_PASSWORD,
    MockProvider,
    make_settings,
)

# Synthetic sentinels. These are fake values used only for leakage checks.
SECRET_LLM = "gsk_E2ESecretLLM0123456789abcdef"
SECRET_TELEGRAM = "999999:E2ETelegramSecretToken0123456789"
SECRET_GOOGLE = "GOCSPX-E2EGoogleClientSecret012345"
SECRET_MESSAGE = "E2E-private-message-sentinel-8675309"
SECRET_PROVIDER_OUTPUT = "E2E-provider-output-sentinel-2468135"

CONTENT_SENSITIVE_TABLES = ("activity_log", "notifications", "google_audit_log")

ALLOWED_BUNDLE_HOSTS = frozenset(
    {
        "127.0.0.1",
        "localhost",
        "www.googleapis.com",
        "www.w3.org",
        "github.com",
        "react.dev",
        "demo.athena.invalid",
        "offline.athena.invalid",
        "demo.invalid",
        "example.org",
        "example.invalid",
        "example.com",
        "notes.example.com",
        "provider.example",
    }
)


class VerificationError(RuntimeError):
    """A safe, content-free verification failure."""


def require(condition: Any, message: str) -> None:
    if not condition:
        raise VerificationError(message)


def _redact(text: str, values: list[str]) -> str:
    result = text
    for value in values:
        if value:
            result = result.replace(value, "[REDACTED]")
    return result


def _parse_sse(text: str) -> list[tuple[int | None, str, dict[str, Any]]]:
    events: list[tuple[int | None, str, dict[str, Any]]] = []
    for block in text.strip().split("\n\n"):
        event_id: int | None = None
        event_name: str | None = None
        data: dict[str, Any] | None = None
        for line in block.splitlines():
            if line.startswith("id: "):
                event_id = int(line[4:])
            elif line.startswith("event: "):
                event_name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event_name is not None and data is not None:
            events.append((event_id, event_name, data))
    return events


class E2EFlow:
    """Runs the authenticated UX flow and records response texts for scanning."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.settings = make_settings(
            tmp_path,
            scheduler_enabled=False,
            llm_api_key=SecretStr(SECRET_LLM),
            groq_api_key=SecretStr(SECRET_LLM),
            telegram_bot_token=SecretStr(SECRET_TELEGRAM),
            google_client_secret=SECRET_GOOGLE,
        )
        self.provider = MockProvider(chunks=[SECRET_PROVIDER_OUTPUT])
        self.all_responses: list[tuple[str, str]] = []
        self.sensitive_responses: list[tuple[str, str]] = []
        self.steps: list[str] = []

    # -- request helpers -------------------------------------------------
    def _record(
        self,
        label: str,
        response: Any,
        *,
        sensitive: bool = False,
    ) -> Any:
        text = response.text
        self.all_responses.append((label, text))
        if sensitive:
            self.sensitive_responses.append((label, text))
        require(
            response.status_code < 500,
            f"{label} returned HTTP {response.status_code}",
        )
        return response

    def call(
        self,
        client: TestClient,
        method: str,
        path: str,
        *,
        expect: int,
        label: str | None = None,
        sensitive: bool = False,
        **kwargs: Any,
    ) -> Any:
        response = client.request(method, path, **kwargs)
        name = label or f"{method} {path}"
        self._record(name, response, sensitive=sensitive)
        require(
            response.status_code == expect,
            f"{name} returned HTTP {response.status_code}, expected {expect}",
        )
        return response

    def use_token(self, client: TestClient, token: str) -> None:
        client.cookies.clear()
        client.cookies.set(self.settings.session_cookie_name, token)

    @staticmethod
    def token_from(response: Any) -> str:
        header = response.headers["set-cookie"]
        return header.split(";", 1)[0].split("=", 1)[1]

    # -- main flow -------------------------------------------------------
    def run(self) -> dict[str, Any]:
        # Keep backend console logging out of the terminal: the flow logs are
        # still written to the temp log file and scanned before any summary.
        with contextlib.redirect_stderr(io.StringIO()):
            return self._run()

    def _run(self) -> dict[str, Any]:
        app = create_app(settings=self.settings, provider=self.provider)
        with TestClient(app) as client:
            # Unauthenticated access is rejected for read and write routes.
            for path in (
                "/auth/session",
                "/auth/devices",
                "/settings/overview",
                "/style-notes",
                "/spaces",
                "/capture/status",
                "/briefings",
                "/notifications",
                "/activity",
                "/permissions",
                "/tools/policy",
                "/intelligence",
                "/google/status",
                "/google/audit",
            ):
                self.call(client, "GET", path, expect=401)
            self.call(
                client,
                "PUT",
                "/settings/preferences",
                json={"default_view": "today", "compact_mode": False},
                expect=401,
            )
            self.steps.append("unauthenticated checks")

            # Devices and sessions: two logins, list, rename, revoke others.
            first = self.call(
                client,
                "POST",
                "/auth/login",
                json={
                    "password": DEFAULT_PASSWORD,
                    "device_name": "E2E Primary Laptop",
                },
                headers={"User-Agent": "Mozilla/5.0 (Macintosh) Chrome/130"},
                expect=200,
            )
            token_one = self.token_from(first)
            second = self.call(
                client,
                "POST",
                "/auth/login",
                json={"password": DEFAULT_PASSWORD, "device_name": "E2E Phone"},
                headers={"User-Agent": "Mozilla/5.0 (iPhone) Safari/604"},
                expect=200,
            )
            token_two = self.token_from(second)
            second_device_id = second.json().get("device_id")
            require(
                isinstance(second_device_id, str) and bool(second_device_id),
                "second login did not return a device id",
            )

            self.use_token(client, token_one)
            session = self.call(client, "GET", "/auth/session", expect=200)
            require(
                session.json().get("authenticated") is True,
                "primary session was not authenticated",
            )
            devices = self.call(client, "GET", "/auth/devices", expect=200)
            device_payload = devices.json()
            listed = device_payload.get("devices") or []
            require(len(listed) == 2, "expected two named devices")
            current = [item for item in listed if item.get("current")]
            require(
                len(current) == 1
                and current[0].get("name") == "E2E Primary Laptop",
                "current device was not reported correctly",
            )
            require(
                "token_hash" not in devices.text
                and token_one not in devices.text
                and token_two not in devices.text,
                "devices response exposed session material",
            )

            renamed = self.call(
                client,
                "PATCH",
                f"/auth/devices/{second_device_id}",
                json={"device_name": "E2E Travel Phone"},
                expect=200,
            )
            require(
                renamed.json().get("device", {}).get("name") == "E2E Travel Phone",
                "device rename did not persist",
            )
            self.call(
                client,
                "POST",
                "/auth/devices/revoke-others",
                expect=200,
            )
            self.use_token(client, token_two)
            self.call(client, "GET", "/auth/session", expect=401)
            self.use_token(client, token_one)
            self.call(client, "GET", "/auth/session", expect=200)
            self.steps.append("devices and sessions")

            # Style notes.
            notes = self.call(client, "GET", "/style-notes", expect=200)
            require(isinstance(notes.json().get("notes"), list), "style notes missing")
            updated_notes = self.call(
                client,
                "PUT",
                "/style-notes",
                json={"notes": ["Prefer short, direct answers."]},
                expect=200,
            )
            require(
                "Prefer short, direct answers."
                in updated_notes.json().get("notes", []),
                "style note was not saved",
            )
            self.call(client, "GET", "/style-notes", expect=200)
            self.steps.append("style notes")

            # Spaces.
            self.call(client, "GET", "/spaces", expect=200)
            created_space = self.call(
                client,
                "POST",
                "/spaces",
                json={"name": "E2E Space", "instructions": "Keep summaries brief."},
                expect=201,
            )
            space_id = created_space.json()["space"]["id"]
            spaces = self.call(client, "GET", "/spaces", expect=200)
            require(
                any(item.get("id") == space_id for item in spaces.json().get("spaces", [])),
                "created space missing from list",
            )
            self.steps.append("spaces")

            # Conversation, space binding, streaming, reattach, idempotency.
            created_conversation = self.call(
                client,
                "POST",
                "/conversations",
                json={"title": "E2E Conversation"},
                expect=201,
            )
            conversation_id = created_conversation.json()["conversation"]["id"]
            self.call(
                client,
                "PUT",
                f"/conversations/{conversation_id}/space",
                json={"space_id": space_id},
                expect=200,
            )
            scoped = self.call(
                client,
                "GET",
                "/conversations",
                params={"space_id": space_id},
                expect=200,
            )
            require(
                any(
                    item.get("id") == conversation_id
                    for item in scoped.json().get("conversations", [])
                ),
                "conversation was not filtered into its space",
            )

            streamed = self.call(
                client,
                "POST",
                f"/conversations/{conversation_id}/messages",
                json={"content": SECRET_MESSAGE, "stream": True},
                expect=200,
            )
            events = _parse_sse(streamed.text)
            require(
                [name for _, name, _ in events] == ["start", "delta", "done"],
                "unexpected streaming event sequence",
            )
            require(
                [data.get("seq") for _, _, data in events] == [1, 2, 3],
                "unexpected streaming sequence numbers",
            )
            assistant_id = events[-1][2]["assistant_message"]["id"]
            reattached = self.call(
                client,
                "GET",
                f"/conversations/{conversation_id}/messages/{assistant_id}/events",
                headers={"Last-Event-ID": "1"},
                expect=200,
            )
            require(
                [eid for eid, _, _ in _parse_sse(reattached.text)] == [2, 3],
                "reattach did not resume after Last-Event-ID",
            )

            before_calls = len(self.provider.calls)
            idempotency_key = "e2e-idempotency-key-1"
            first_turn = self.call(
                client,
                "POST",
                f"/conversations/{conversation_id}/messages",
                json={
                    "content": "E2E idempotent follow-up",
                    "stream": False,
                    "idempotency_key": idempotency_key,
                },
                expect=200,
            )
            after_first = len(self.provider.calls)
            require(
                after_first == before_calls + 1,
                "non-streaming message did not call the provider exactly once",
            )
            duplicate_turn = self.call(
                client,
                "POST",
                f"/conversations/{conversation_id}/messages",
                json={
                    "content": "E2E idempotent follow-up",
                    "stream": False,
                    "idempotency_key": idempotency_key,
                },
                expect=200,
            )
            require(
                len(self.provider.calls) == after_first,
                "duplicate idempotent send called the provider again",
            )
            require(
                duplicate_turn.json()["user_message"]["id"]
                == first_turn.json()["user_message"]["id"]
                and duplicate_turn.json()["assistant_message"]["id"]
                == first_turn.json()["assistant_message"]["id"],
                "duplicate idempotent send returned a different turn",
            )

            draft = self.call(
                client,
                "PUT",
                f"/conversations/{conversation_id}/draft",
                json={"content": "E2E draft text"},
                expect=200,
            )
            require(
                draft.json().get("draft", {}).get("content") == "E2E draft text",
                "draft was not saved",
            )
            loaded_draft = self.call(
                client, "GET", f"/conversations/{conversation_id}/draft", expect=200
            )
            require(
                loaded_draft.json().get("draft", {}).get("content")
                == "E2E draft text",
                "draft was not returned",
            )

            ui_state = self.call(
                client,
                "PUT",
                "/ui/state",
                json={
                    "last_conversation_id": conversation_id,
                    "scroll_offsets": {conversation_id: 120},
                    "active_space_id": space_id,
                },
                expect=200,
            )
            require(ui_state.status_code == 200, "ui state update failed")
            loaded_state = self.call(client, "GET", "/ui/state", expect=200).json()
            require(
                loaded_state.get("last_conversation_id") == conversation_id
                and loaded_state.get("scroll_offsets", {}).get(conversation_id)
                == 120
                and loaded_state.get("active_space_id") == space_id,
                "ui state did not persist",
            )

            context = self.call(
                client,
                "GET",
                f"/conversations/{conversation_id}/messages/{assistant_id}/context",
                expect=200,
                sensitive=True,
            )
            context_payload = context.json().get("context")
            require(
                isinstance(context_payload, dict)
                and "route" in context_payload
                and "model" in context_payload,
                "why-answer context was incomplete",
            )
            require(
                SECRET_MESSAGE not in context.text
                and SECRET_PROVIDER_OUTPUT not in context.text,
                "why-answer context leaked message or provider content",
            )
            self.steps.append("chat, drafts and handoff")

            # Intent parsing and settings.
            parsed = self.call(
                client,
                "POST",
                "/intent/parse",
                json={"text": "Remind me tomorrow at 9am to call mom"},
                expect=200,
                sensitive=True,
            )
            require(bool(parsed.json()), "intent parser returned no payload")

            overview = self.call(
                client, "GET", "/settings/overview", expect=200, sensitive=True
            )
            overview_body = overview.json()
            require(
                {"preferences", "style_notes", "checklist", "search_cache"}
                <= set(overview_body),
                "settings overview is missing fields",
            )
            preferences = self.call(
                client,
                "PUT",
                "/settings/preferences",
                json={"default_view": "chat", "compact_mode": True},
                expect=200,
            )
            require(
                preferences.json().get("preferences")
                == {"default_view": "chat", "compact_mode": True},
                "preferences did not persist",
            )
            self.call(
                client,
                "PUT",
                "/settings/preferences",
                json={"default_view": "bogus", "compact_mode": True},
                expect=422,
            )
            cross_origin = self.call(
                client,
                "PUT",
                "/settings/preferences",
                json={"default_view": "today", "compact_mode": False},
                headers={"Origin": "https://evil.example"},
                expect=403,
            )
            require(
                cross_origin.json()["error"]["code"] == "origin_not_allowed",
                "cross-origin preference update was not rejected",
            )
            dismissed = self.call(
                client, "POST", "/settings/checklist/dismiss", expect=200
            )
            require(
                dismissed.json().get("checklist", {}).get("dismissed") is True,
                "checklist dismissal did not persist",
            )
            restored = self.call(
                client, "POST", "/settings/checklist/restore", expect=200
            )
            require(
                restored.json().get("checklist", {}).get("dismissed") is False,
                "checklist restore did not persist",
            )
            cleared = self.call(
                client,
                "POST",
                "/settings/search-cache/clear",
                expect=200,
                sensitive=True,
            )
            require(
                isinstance(cleared.json().get("cache"), dict),
                "search cache clear returned no cache stats",
            )
            self.steps.append("settings")

            # Intelligence and rate-limited safe provider test.
            intelligence = self.call(
                client, "GET", "/intelligence", expect=200, sensitive=True
            )
            models = (
                intelligence.json()
                .get("registry", {})
                .get("models", [])
            )
            eligible = [
                item
                for item in models
                if item.get("enabled") and item.get("available")
            ]
            require(bool(eligible), "no eligible model for provider test")
            model_key = eligible[0]["key"]
            provider_result = self.call(
                client,
                "POST",
                "/settings/provider-test",
                json={"model_key": model_key},
                expect=200,
                sensitive=True,
            )
            provider_body = provider_result.json()
            require(
                set(provider_body)
                == {
                    "model_key",
                    "ok",
                    "code",
                    "message",
                    "latency_ms",
                    "quota",
                    "health",
                },
                "provider test returned unexpected fields",
            )
            require(
                provider_body.get("ok") is True
                and "sample" not in provider_body
                and SECRET_PROVIDER_OUTPUT not in provider_result.text,
                "provider test leaked generated text",
            )
            limited = self.call(
                client,
                "POST",
                "/settings/provider-test",
                json={"model_key": model_key},
                expect=429,
            )
            require(
                limited.json()["error"]["code"] == "rate_limited"
                and "retry-after" in {key.lower() for key in limited.headers},
                "provider test was not rate limited",
            )
            self.steps.append("provider test")

            # Capture and briefings.
            self.call(
                client, "GET", "/capture/status", expect=200, sensitive=True
            )
            self.call(
                client, "GET", "/capture/inbox", expect=200, sensitive=True
            )
            self.call(client, "GET", "/briefings", expect=200, sensitive=True)
            self.call(
                client, "POST", "/briefings/refresh", expect=200, sensitive=True
            )
            self.steps.append("capture and briefings")

            # Notifications and redaction.
            notification, created = app.state.notifications.notify(
                kind="system",
                title=f"Token {SECRET_LLM} leaked",
                body=f"secret {SECRET_TELEGRAM}",
            )
            require(created is True, "notification was not created")
            notification_id = notification["id"]
            listed_notifications = self.call(
                client, "GET", "/notifications", expect=200, sensitive=True
            )
            require(
                notification_id in listed_notifications.text
                and SECRET_LLM not in listed_notifications.text
                and SECRET_TELEGRAM not in listed_notifications.text
                and "[redacted]" in listed_notifications.text,
                "notification text was not redacted",
            )
            self.call(
                client,
                "POST",
                f"/notifications/{notification_id}/read",
                expect=200,
                sensitive=True,
            )
            self.call(
                client,
                "POST",
                f"/notifications/{notification_id}/dismiss",
                expect=200,
                sensitive=True,
            )
            self.call(
                client,
                "POST",
                "/notifications/read-all",
                expect=200,
                sensitive=True,
            )
            self.steps.append("notifications")

            # Tasks, activity and undo.
            created_task = self.call(
                client,
                "POST",
                "/tasks",
                json={"title": "E2E verification task"},
                expect=201,
            )
            task_id = created_task.json()["task"]["id"]
            activity = self.call(
                client, "GET", "/activity", expect=200, sensitive=True
            )
            entries = activity.json().get("activity", [])
            matching = [
                item
                for item in entries
                if item.get("target_id") == task_id
                and item.get("action") == "created"
            ]
            require(bool(matching), "task creation was not recorded in activity")
            entry = matching[0]
            require(
                entry.get("summary") == "Created task."
                and entry.get("undoable") is True,
                "activity entry was not safe/undoable",
            )
            undone = self.call(
                client,
                "POST",
                f"/activity/{entry['id']}/undo",
                expect=200,
                sensitive=True,
            )
            require(
                undone.json().get("activity", {}).get("undo_state") == "used",
                "activity undo did not complete",
            )
            self.call(client, "GET", f"/tasks/{task_id}", expect=404)
            self.steps.append("tasks and activity undo")

            # Trust, permissions and Google state.
            self.call(client, "GET", "/permissions", expect=200, sensitive=True)
            self.call(client, "GET", "/tools/policy", expect=200, sensitive=True)
            self.call(client, "GET", "/google/status", expect=200, sensitive=True)
            self.call(client, "GET", "/google/audit", expect=200, sensitive=True)
            self.steps.append("permissions and Google state")

            # Logout invalidates the current session.
            self.call(client, "POST", "/auth/logout", expect=200)
            self.call(client, "GET", "/auth/session", expect=401)
            self.steps.append("logout")

        return {
            "settings": self.settings,
            "all_responses": self.all_responses,
            "sensitive_responses": self.sensitive_responses,
            "steps": self.steps,
        }


def _scan_api_responses(
    all_responses: list[tuple[str, str]],
    sensitive_responses: list[tuple[str, str]],
    secret_values: list[str],
    password_hash: str,
) -> None:
    secrets = [value for value in secret_values if value]
    secrets.append(password_hash)
    secrets.append(DEFAULT_PASSWORD)
    secrets = sorted({value for value in secrets if value}, key=len, reverse=True)

    for label, text in all_responses:
        for secret in secrets:
            require(secret not in text, f"API response leaked a secret: {label}")
    for label, text in sensitive_responses:
        for sentinel in (SECRET_MESSAGE, SECRET_PROVIDER_OUTPUT):
            require(
                sentinel not in text,
                f"sensitive API response leaked message/provider content: {label}",
            )


def _scan_logs(
    log_dir: Path,
    secret_values: list[str],
    password_hash: str,
) -> int:
    secrets = [value for value in secret_values if value]
    secrets.extend([password_hash, DEFAULT_PASSWORD, SECRET_MESSAGE, SECRET_PROVIDER_OUTPUT])
    secrets = sorted({value for value in secrets if value}, key=len, reverse=True)
    files = [path for path in log_dir.rglob("*") if path.is_file()]
    require(bool(files), "no log files were written during the E2E flow")
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        for value in secrets:
            require(
                value not in text,
                f"log file leaked secret or message content: {path.name}",
            )
    return len(files)


def _scan_database(
    database_path: Path,
    secret_values: list[str],
    password_hash: str,
) -> int:
    require(database_path.is_file(), "temporary SQLite database was not created")
    secrets = [value for value in secret_values if value]
    secrets.extend([password_hash, DEFAULT_PASSWORD])
    secrets = sorted({value for value in secrets if value}, key=len, reverse=True)
    content_sentinels = (SECRET_MESSAGE, SECRET_PROVIDER_OUTPUT)

    conn = sqlite3.connect(database_path)
    try:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        scanned = 0
        for table in tables:
            columns = [
                row[1]
                for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()
            ]
            if not columns:
                continue
            column_sql = ", ".join(f'"{column}"' for column in columns)
            rows = conn.execute(
                f'SELECT {column_sql} FROM "{table}"'
            ).fetchall()
            table_text = "\n".join(
                " ".join("" if value is None else str(value) for value in row)
                for row in rows
            )
            for secret in secrets:
                require(
                    secret not in table_text,
                    f"SQLite table leaked a secret: {table}",
                )
            if table in CONTENT_SENSITIVE_TABLES:
                for sentinel in content_sentinels:
                    require(
                        sentinel not in table_text,
                        f"SQLite table leaked message/provider content: {table}",
                    )
            scanned += 1
        require(scanned > 0, "no SQLite tables were scanned")
        return scanned
    finally:
        conn.close()


def _host_is_allowed(host: str) -> bool:
    normalized = host.lower().rstrip(".")
    return normalized in ALLOWED_BUNDLE_HOSTS


def _check_bundle(dist_dir: Path) -> None:
    require(
        (dist_dir / "index.html").is_file(),
        "dashboard/dist is missing; run `npm run build` in dashboard first",
    )
    require((dist_dir / "sw.js").is_file(), "dashboard/dist/sw.js is missing")

    sw_text = (dist_dir / "sw.js").read_text(encoding="utf-8", errors="replace")
    for needle in (
        "fetch(",
        "importScripts(",
        "XMLHttpRequest",
        "WebSocket",
        "EventSource",
        "sendBeacon",
    ):
        require(
            needle not in sw_text,
            f"service worker contains a network call: {needle}",
        )

    for path in sorted(dist_dir.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix not in {".html", ".css", ".webmanifest", ".svg", ".js"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        relative = path.relative_to(dist_dir)

        if suffix in {".html", ".css", ".webmanifest"}:
            require(
                not re.search(r"https?://", text, re.IGNORECASE),
                f"built asset contains an absolute external URL: {relative}",
            )
            require(
                not re.search(
                    r"""(?i)(?:src|href)\s*=\s*["']\s*//""", text
                ),
                f"built asset contains a protocol-relative reference: {relative}",
            )
            require(
                not re.search(r"""(?i)url\(\s*['"]?//""", text),
                f"built stylesheet contains a protocol-relative url(): {relative}",
            )
            require(
                not re.search(r"""(?i)@import\s+(?:url\()?['"]?//""", text),
                f"built stylesheet contains a protocol-relative @import: {relative}",
            )
            if suffix == ".css":
                require(
                    "@import" not in text,
                    f"built stylesheet contains @import: {relative}",
                )
            if suffix == ".html":
                for match in re.finditer(
                    r"""(?i)(?:src|href)\s*=\s*["']([^"']+)["']""", text
                ):
                    value = match.group(1).strip()
                    require(
                        not value.lower().startswith(("http://", "https://", "//")),
                        f"built HTML references an external resource: {relative}",
                    )
            if suffix == ".webmanifest":
                try:
                    manifest = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise VerificationError(
                        f"built manifest is not valid JSON: {relative}"
                    ) from exc
                strings: list[str] = []

                def _collect(value: Any) -> None:
                    if isinstance(value, str):
                        strings.append(value)
                    elif isinstance(value, dict):
                        for item in value.values():
                            _collect(item)
                    elif isinstance(value, list):
                        for item in value:
                            _collect(item)

                _collect(manifest)
                for value in strings:
                    lowered = value.strip().lower()
                    require(
                        not lowered.startswith(("http://", "https://", "//")),
                        f"built manifest references an external resource: {relative}",
                    )
        if suffix == ".svg":
            require(
                "<script" not in text.lower(),
                f"built SVG contains script markup: {relative}",
            )

        urls = re.findall(r"https?://[^\s\"'`<>)\\}]+", text)
        for url in urls:
            cleaned = url.rstrip(".,;:!?]}")
            parsed = urlsplit(cleaned)
            host = parsed.hostname
            if not host:
                # Strings such as "use http:// or https://." have no host.
                continue
            require(
                _host_is_allowed(host),
                f"built asset references a disallowed external host: {relative}",
            )


def _run_suite(
    name: str,
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None,
    redactions: list[str],
    timeout: int,
) -> None:
    print(f"[suite] {name}: running...")
    try:
        completed = subprocess.run(
            command,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise VerificationError(f"suite command not found: {name}") from exc
    except subprocess.TimeoutExpired as exc:
        raise VerificationError(f"suite timed out: {name}") from exc
    if completed.returncode != 0:
        output = (completed.stdout or "") + "\n" + (completed.stderr or "")
        tail = "\n".join(output.strip().splitlines()[-25:])
        tail = _redact(tail, redactions)
        print(f"[suite] {name}: FAILED (exit {completed.returncode})")
        if tail.strip():
            print(tail)
        raise VerificationError(f"suite failed: {name}")
    print(f"[suite] {name}: ok")


def _run_suites(redactions: list[str]) -> None:
    backend = [
        sys.executable,
        "-m",
        "pytest",
        "backend/tests",
        "-q",
    ]
    _run_suite(
        "backend pytest",
        backend,
        cwd=REPO_ROOT,
        env=os.environ.copy(),
        redactions=redactions,
        timeout=900,
    )

    dashboard = REPO_ROOT / "dashboard"
    env = os.environ.copy()
    node_bin = Path.home() / ".nvm" / "versions" / "node" / "v26.13.1" / "bin"
    if node_bin.is_dir():
        env["PATH"] = f"{node_bin}:{env.get('PATH', '')}"
    dashboard_commands = (
        ("dashboard typecheck", ["npm", "run", "typecheck"], 300),
        ("dashboard lint", ["npm", "run", "lint"], 300),
        ("dashboard tests", ["npm", "test", "--", "--run"], 600),
        ("dashboard build", ["npm", "run", "build"], 600),
    )
    for name, command, timeout in dashboard_commands:
        _run_suite(
            name,
            command,
            cwd=dashboard,
            env=env,
            redactions=redactions,
            timeout=timeout,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-suites",
        action="store_true",
        help="Run only the offline E2E flow, leakage scan and bundle scan.",
    )
    args = parser.parse_args(argv)

    redactions = [
        SECRET_LLM,
        SECRET_TELEGRAM,
        SECRET_GOOGLE,
        SECRET_MESSAGE,
        SECRET_PROVIDER_OUTPUT,
        DEFAULT_PASSWORD,
    ]

    try:
        with tempfile.TemporaryDirectory(prefix="athena-ux-e2e-") as temp_dir:
            tmp_path = Path(temp_dir)
            print("[1/5] Running offline backend UX flow...")
            flow = E2EFlow(tmp_path)
            result = flow.run()
            settings = result["settings"]
            redactions.append(settings.auth_password_hash.get_secret_value())
            print(
                f"[ok] flow completed ({len(result['steps'])} groups): "
                + ", ".join(result["steps"])
            )

            print("[2/5] Scanning API responses, logs and SQLite for leakage...")
            _scan_api_responses(
                result["all_responses"],
                result["sensitive_responses"],
                settings.secret_values,
                settings.auth_password_hash.get_secret_value(),
            )
            log_count = _scan_logs(
                settings.log_dir,
                settings.secret_values,
                settings.auth_password_hash.get_secret_value(),
            )
            table_count = _scan_database(
                settings.database_path,
                settings.secret_values,
                settings.auth_password_hash.get_secret_value(),
            )
            print(
                f"[ok] no secrets or message content leaked "
                f"({log_count} log file(s), {table_count} table(s) scanned)"
            )

        if not args.skip_suites:
            print("[3/5] Running backend and dashboard suites...")
            _run_suites(redactions)
        else:
            print("[3/5] Skipping test suites (--skip-suites).")

        print("[4/5] Scanning built dashboard for external requests...")
        _check_bundle(REPO_ROOT / "dashboard" / "dist")
        print("[ok] built dashboard makes no external asset/network requests")

        print("[5/5] UX E2E gate passed.")
        return 0
    except VerificationError as exc:
        print(f"FAILED: {_redact(str(exc), redactions)}")
        return 1
    except Exception as exc:  # pragma: no cover - defensive safe summary
        safe_name = type(exc).__name__
        safe_message = _redact(str(exc), redactions)
        print(f"FAILED: unexpected {safe_name}: {safe_message}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
