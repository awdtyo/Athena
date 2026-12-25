"""Central Google integration facade: permissions, consent, audit and adapters.

Every authenticated Google operation passes through this service so that
configuration, connection state, per-service consent and granted scopes are
checked before any network call. Token values never leave the token store.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from backend.app.config import Settings
from backend.app.google.calendar import CalendarAdapter
from backend.app.google.classroom import ClassroomAdapter
from backend.app.google.client import GoogleAPIClient
from backend.app.google.drive import DriveAdapter
from backend.app.google.errors import (
    GoogleAccessDeniedError,
    GoogleConfirmationRequiredError,
    GoogleConsentRequiredError,
    GoogleError,
    GoogleFeatureDisabledError,
    GoogleNotConfiguredError,
    GoogleNotConnectedError,
    GoogleOAuthError,
    GoogleScopeMissingError,
    GoogleServiceDisabledError,
    GoogleTokenStoreError,
    GoogleValidationError,
)
from backend.app.google.gmail import GmailAdapter
from backend.app.google.oauth import GoogleOAuth
from backend.app.google.repository import SERVICES, GoogleRepository
from backend.app.google.scopes import (
    SCOPE_DESCRIPTIONS,
    SERVICE_LIMITATIONS,
    SERVICE_ORDER,
    SERVICE_READ_SCOPES,
    WRITE_FEATURE_SCOPES,
    WRITE_FEATURE_SERVICE,
    missing_scopes,
    required_scopes,
    service_payload,
)
from backend.app.google.tasks import TasksAdapter
from backend.app.google.tokens import GoogleTokenStore, TokenStoreError
from backend.app.files_repository import FilesRepository

logger = logging.getLogger("athena")

_WRITE_DESCRIPTIONS = {
    "gmail_draft": "Create Gmail drafts (does not send).",
    "gmail_send": "Send email from the connected account after exact approval.",
    "calendar_write": "Create, update or delete Calendar events after exact approval.",
    "drive_create": "Create text files in Google Drive after exact approval.",
    "drive_organize": "Move Drive files after exact approval; delete only when explicitly allowed.",
    "docs_write": "Create and edit Google Docs after exact approval.",
    "tasks_write": "Create, update, complete or delete Google Tasks after exact approval.",
}


class GoogleService:
    """Single entry point for Google OAuth, status, audit and service adapters."""

    def __init__(
        self,
        *,
        settings: Settings,
        repository: GoogleRepository,
        transport: httpx.BaseTransport | None = None,
        now_fn: Callable[[], datetime] | None = None,
        files_repository: FilesRepository | None = None,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.files_repository = files_repository
        self._now_fn = now_fn
        self.on_reauth_required: Callable[[], None] | None = None
        self.token_store = GoogleTokenStore(settings.google_token_file)
        self.oauth = GoogleOAuth(
            settings=settings,
            token_store=self.token_store,
            repository=repository,
            audit=self.audit,
            transport=transport,
            now_fn=now_fn,
            on_reauth_required=self._notify_reauth_required,
        )
        self.client = GoogleAPIClient(
            self.oauth,
            timeout_seconds=settings.google_api_timeout_seconds,
            transport=transport,
        )
        self.gmail = GmailAdapter(self.client, settings, self.audit)
        self.calendar = CalendarAdapter(self.client, settings, self.audit)
        self.classroom = ClassroomAdapter(self.client, settings, self.audit)
        self.drive = DriveAdapter(
            self.client,
            settings,
            self.audit,
            repository=files_repository,
        )
        self.tasks = TasksAdapter(self.client, settings, self.audit)

    # ------------------------------------------------------------------
    # Time and audit helpers
    # ------------------------------------------------------------------

    def _notify_reauth_required(self) -> None:
        callback = self.on_reauth_required
        if callback is None:
            return
        try:
            callback()
        except Exception as exc:
            logger.error(
                "google_reauth_callback_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )

    def _now(self) -> datetime:
        if self._now_fn is not None:
            current = self._now_fn()
        else:
            current = datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        return current.astimezone(timezone.utc)

    def _now_iso(self) -> str:
        return self._now().isoformat()

    def audit(
        self,
        *,
        action: str,
        service: str,
        status: str,
        error_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            return self.repository.add_audit(
                action=action,
                service=service,
                status=status,
                error_code=error_code,
                metadata=metadata,
            )
        except Exception as exc:
            logger.error(
                "google_audit_write_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return {}

    def _deny(self, service: str, action: str, error_code: str) -> None:
        self.audit(
            action=action,
            service=service,
            status="denied",
            error_code=error_code,
        )

    # ------------------------------------------------------------------
    # Configuration and token helpers
    # ------------------------------------------------------------------

    def _require_configured(self) -> None:
        if not self.settings.google_enabled:
            raise GoogleNotConfiguredError(
                "Google integration is disabled in the backend configuration "
                "(ATHENA_GOOGLE_ENABLED)."
            )
        if not self.oauth.configured:
            raise GoogleNotConfiguredError()

    def _load_token(self, service: str, action: str) -> dict[str, Any]:
        try:
            token = self.token_store.load()
        except TokenStoreError as exc:
            self._deny(service, action, "google_token_store_unavailable")
            raise GoogleTokenStoreError() from exc
        if token is None:
            self._deny(service, action, "google_not_connected")
            raise GoogleNotConnectedError()
        return token

    def _require_consent(self, service: str, action: str) -> None:
        if not self.settings.google_consent_required:
            return
        if not self.repository.get_consent(service):
            self._deny(service, action, "google_consent_required")
            raise GoogleConsentRequiredError()

    def _require_scopes(
        self,
        service: str,
        action: str,
        token: dict[str, Any],
        required: tuple[str, ...],
    ) -> None:
        granted = token.get("scopes") or []
        if missing_scopes(granted, list(required)):
            self._deny(service, action, "google_scope_missing")
            raise GoogleScopeMissingError()

    def _require_confirmation(
        self, confirm: bool, *, service: str, action: str
    ) -> None:
        if confirm is not True:
            self._deny(service, action, "google_confirmation_required")
            raise GoogleConfirmationRequiredError()

    def _require_read(self, service: str, action: str) -> dict[str, Any]:
        if service not in SERVICES:
            raise GoogleValidationError("Unknown Google service.")
        if not self.settings.google_enabled:
            self._deny(service, action, "google_not_configured")
            raise GoogleNotConfiguredError(
                "Google integration is disabled in the backend configuration."
            )
        if not self.oauth.configured:
            self._deny(service, action, "google_not_configured")
            raise GoogleNotConfiguredError()
        if service not in self.settings.google_read_service_list:
            self._deny(service, action, "google_service_disabled")
            raise GoogleServiceDisabledError()
        token = self._load_token(service, action)
        self._require_consent(service, action)
        self._require_scopes(
            service, action, token, SERVICE_READ_SCOPES[service]
        )
        return token

    def _require_write(self, feature: str, action: str) -> dict[str, Any]:
        if feature not in WRITE_FEATURE_SERVICE:
            raise GoogleValidationError("Unknown Google write feature.")
        service = WRITE_FEATURE_SERVICE[feature]
        if not self.settings.google_enabled:
            self._deny(service, action, "google_not_configured")
            raise GoogleNotConfiguredError(
                "Google integration is disabled in the backend configuration."
            )
        if not self.oauth.configured:
            self._deny(service, action, "google_not_configured")
            raise GoogleNotConfiguredError()
        if feature not in self.settings.google_write_feature_list:
            self._deny(service, action, "google_feature_disabled")
            raise GoogleFeatureDisabledError(
                f"The Google write feature '{feature}' is not enabled."
            )
        token = self._load_token(service, action)
        self._require_consent(service, action)
        self._require_scopes(
            service, action, token, WRITE_FEATURE_SCOPES[feature]
        )
        return token

    def _require_drive_delete(self, action: str) -> dict[str, Any]:
        if not self.settings.google_allow_drive_delete:
            self._deny("drive", action, "google_feature_disabled")
            raise GoogleFeatureDisabledError(
                "Google Drive file deletion is disabled. It requires "
                "google_allow_drive_delete=true, the drive_organize write "
                "feature and exact approval."
            )
        return self._require_write("drive_organize", action)

    # ------------------------------------------------------------------
    # Availability for dynamic tool exposure (no network calls)
    # ------------------------------------------------------------------

    def is_available(self, service: str, feature: str | None = None) -> bool:
        """Return True when a tool for this service/feature may be exposed."""
        if service not in SERVICE_ORDER:
            return False
        if feature == "drive_delete":
            if not self.settings.google_allow_drive_delete:
                return False
            feature = "drive_organize"
        if not self.settings.google_enabled or not self.settings.google_configured:
            return False
        try:
            token = self.token_store.load()
        except TokenStoreError:
            return False
        if token is None:
            return False
        try:
            if self.settings.google_consent_required and not self.repository.get_consent(
                service
            ):
                return False
        except Exception:
            return False
        granted = token.get("scopes") or []
        if feature is None:
            if service not in self.settings.google_read_service_list:
                return False
            return not missing_scopes(granted, list(SERVICE_READ_SCOPES[service]))
        if feature not in self.settings.google_write_feature_list:
            return False
        if WRITE_FEATURE_SERVICE.get(feature) != service:
            return False
        return not missing_scopes(granted, list(WRITE_FEATURE_SCOPES[feature]))

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------

    def _expiry_expired(self, expiry: Any) -> bool:
        if not isinstance(expiry, str) or not expiry.strip():
            return False
        try:
            parsed = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
        except ValueError:
            return True
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return True
        return parsed.astimezone(timezone.utc) <= self._now()

    def status(self) -> dict[str, Any]:
        """Return safe connection/service/scope state without any token values."""
        enabled = bool(self.settings.google_enabled)
        configured = bool(self.settings.google_configured)
        store_error = False
        token: dict[str, Any] | None = None
        try:
            token = self.token_store.load()
        except TokenStoreError:
            store_error = True
            token = None
        connected = token is not None
        read_services = self.settings.google_read_service_list
        write_features = self.settings.google_write_feature_list
        granted_scopes = list(token.get("scopes") or []) if token else []
        required = required_scopes(
            read_services=read_services, write_features=write_features
        )
        missing_required = (
            missing_scopes(granted_scopes, required) if connected else list(required)
        )
        expiry = token.get("expiry") if token else None
        token_expired = bool(connected and self._expiry_expired(expiry))
        needs_reauth = bool(
            (connected and token_expired and not token.get("refresh_token"))
            or (store_error and self.token_store.exists)
        )

        services: list[dict[str, Any]] = []
        flat_features: list[dict[str, Any]] = []
        for service in SERVICE_ORDER:
            payload = service_payload(
                service,
                read_enabled=service in read_services,
                granted=granted_scopes,
                write_features=write_features,
            )
            consent_granted = self.repository.get_consent(service)
            payload["consent_granted"] = consent_granted
            payload["consent_required"] = bool(self.settings.google_consent_required)
            consent_ok = (
                consent_granted or not self.settings.google_consent_required
            )
            read_missing = payload["missing_read_scopes"]
            read_ready = bool(
                configured
                and connected
                and payload["read_enabled"]
                and consent_ok
                and not read_missing
            )
            payload["read_available"] = read_ready
            has_enabled_write = any(
                bool(item.get("enabled"))
                for item in payload["write_features"]  # type: ignore[union-attr]
            )
            has_any_feature = bool(payload["read_enabled"] or has_enabled_write)
            if not configured:
                service_state = "not_configured"
            elif not connected:
                service_state = "disabled" if not has_any_feature else "not_connected"
            elif not has_any_feature:
                service_state = "disabled"
            elif not consent_ok:
                service_state = "needs_consent"
            elif payload["read_enabled"] and read_missing:
                service_state = "needs_scope"
            else:
                enabled_write_missing = any(
                    bool(item["enabled"]) and bool(item["missing_scopes"])
                    for item in payload["write_features"]  # type: ignore[union-attr]
                )
                if payload["read_enabled"]:
                    service_state = "ready"
                elif enabled_write_missing:
                    service_state = "needs_scope"
                else:
                    service_state = "ready"
            payload["state"] = service_state
            for item in payload["write_features"]:  # type: ignore[union-attr]
                feature_item = dict(item)
                feature_item["service"] = service
                feature_item["description"] = _WRITE_DESCRIPTIONS.get(
                    str(feature_item["id"]), ""
                )
                feature_item["available"] = bool(
                    configured
                    and connected
                    and feature_item["enabled"]
                    and consent_ok
                    and not feature_item["missing_scopes"]
                )
                if feature_item["id"] == "drive_organize":
                    feature_item["delete_enabled"] = bool(
                        self.settings.google_allow_drive_delete
                    )
                flat_features.append(feature_item)
            services.append(payload)

        if not enabled:
            notice = (
                "Google integration is disabled. Configure an OAuth web client "
                "and set google_enabled=true to connect a Google account."
            )
        elif not configured:
            notice = (
                "Google integration is enabled but incomplete. Set the OAuth "
                "client ID, client secret and public HTTPS base URL."
            )
        elif store_error and self.token_store.exists:
            notice = (
                "The protected Google token file is unreadable. Disconnect to "
                "clear it and reconnect the account."
            )
        elif not connected:
            notice = (
                "No Google account is connected. Review requested scopes, then "
                "connect from this page."
            )
        elif missing_required:
            notice = (
                "The connected account has not granted every scope required by "
                "the current configuration. Reconnect to grant them."
            )
        elif self.settings.google_consent_required and any(
            not service["consent_granted"]  # type: ignore[index]
            for service in services
            if service["read_enabled"]
            or any(
                bool(item["enabled"])
                for item in service["write_features"]  # type: ignore[union-attr]
            )
        ):
            notice = (
                "Review and grant data-sharing consent for each enabled Google "
                "service before reading data or running tools."
            )
        elif token_expired and not token.get("refresh_token"):
            notice = (
                "The Google access token expired and no refresh token is stored. "
                "Reconnect the account."
            )
        else:
            notice = None

        return {
            "enabled": enabled,
            "configured": configured,
            "connected": connected,
            "account": (
                {
                    "email": token.get("account_email"),
                    "sub": token.get("account_sub"),
                }
                if connected and token
                else None
            ),
            "expires_at": expiry if connected else None,
            "token_expired": token_expired,
            "token_store_error": store_error,
            "needs_reauth": needs_reauth,
            "updated_at": token.get("updated_at") if connected and token else None,
            "can_connect": configured,
            "can_disconnect": bool(connected or self.token_store.exists),
            "redirect_uri": self.settings.google_redirect_uri,
            "redirect_path": self.settings.google_redirect_path,
            "read_services": read_services,
            "write_features": flat_features,
            "required_scopes": required,
            "granted_scopes": granted_scopes,
            "missing_scopes": missing_required,
            "scope_descriptions": {
                scope: SCOPE_DESCRIPTIONS.get(scope, scope) for scope in required
            },
            "consent_required": bool(self.settings.google_consent_required),
            "services": services,
            "limitations": dict(SERVICE_LIMITATIONS),
            "drive_delete_enabled": bool(self.settings.google_allow_drive_delete),
            "notice": notice,
        }

    # ------------------------------------------------------------------
    # OAuth lifecycle and consent
    # ------------------------------------------------------------------

    def start_oauth(self) -> dict[str, Any]:
        """Start a headless-friendly OAuth flow and return the consent URL."""
        self._require_configured()
        scopes = required_scopes(
            read_services=self.settings.google_read_service_list,
            write_features=self.settings.google_write_feature_list,
        )
        result = self.oauth.start_authorization(scopes)
        return {
            "authorization_url": result["authorization_url"],
            "scopes": result["scopes"],
            "expires_in": result["expires_in"],
        }

    def handle_callback(
        self,
        *,
        state: str | None,
        code: str | None,
        error: str | None,
    ) -> dict[str, Any]:
        """Consume OAuth state, handle denial/code errors and store tokens."""
        record = self.oauth.claim_state(state)
        if error:
            safe_error = (
                "access_denied"
                if error == "access_denied"
                else "authorization_error"
            )
            self.audit(
                action="oauth_callback",
                service="account",
                status="failure",
                error_code=safe_error,
            )
            if error == "access_denied":
                raise GoogleOAuthError("Google authorization was cancelled or denied.")
            raise GoogleOAuthError("Google authorization did not complete.")
        if not isinstance(code, str) or not code.strip() or len(code) > 4096:
            self.audit(
                action="oauth_callback",
                service="account",
                status="failure",
                error_code="missing_code",
            )
            raise GoogleOAuthError("Google did not return an authorization code.")
        stored = self.oauth.exchange_and_store(
            code=code.strip(),
            code_verifier=record["code_verifier"],
            redirect_uri=record["redirect_uri"],
            requested_scopes=record["scopes"],
        )
        self.audit(
            action="oauth_callback",
            service="account",
            status="success",
            metadata={"scope_count": len(stored.get("scopes") or [])},
        )
        return {
            "connected": True,
            "account_email": stored.get("account_email"),
            "scope_count": len(stored.get("scopes") or []),
        }

    def disconnect(self) -> dict[str, Any]:
        """Revoke the Google grant where possible and delete local tokens."""
        token: dict[str, Any] | None = None
        try:
            token = self.token_store.load()
        except TokenStoreError:
            token = None
        revoke_token = None
        if token is not None:
            refresh = token.get("refresh_token")
            access = token.get("access_token")
            revoke_token = refresh if isinstance(refresh, str) and refresh else access
        revoke_result = (
            self.oauth.revoke(revoke_token)
            if isinstance(revoke_token, str) and revoke_token
            else {"revoked": False, "status": "not_connected"}
        )
        try:
            deleted = self.token_store.delete()
        except TokenStoreError as exc:
            self.audit(
                action="disconnect",
                service="account",
                status="failure",
                error_code="google_token_store_unavailable",
            )
            raise GoogleTokenStoreError() from exc
        revoke_status = str(revoke_result.get("status") or "failed")
        if revoke_status in {"revoked", "already_invalid", "not_connected"}:
            message = (
                "Disconnected. Google confirmed the grant was revoked."
                if revoke_status == "revoked"
                else (
                    "Disconnected. The Google grant was already invalid."
                    if revoke_status == "already_invalid"
                    else "No Google account was connected."
                )
            )
            status = "success"
            error_code = None
        else:
            message = (
                "Local tokens were deleted, but Google revocation could not be "
                "confirmed. Revoke ATHENA from your Google Account permissions "
                "if needed."
            )
            status = "failure"
            error_code = "revoke_failed"
        self.audit(
            action="disconnect",
            service="account",
            status=status,
            error_code=error_code,
            metadata={
                "revoke_status": revoke_status,
                "local_tokens_deleted": bool(deleted),
            },
        )
        return {
            "connected": False,
            "local_tokens_deleted": bool(deleted),
            "revoked": bool(revoke_result.get("revoked")),
            "revoke_status": revoke_status,
            "message": message,
        }

    def set_consent(self, *, service: str, granted: bool) -> dict[str, Any]:
        """Record explicit per-service data-sharing consent or withdrawal."""
        if service not in SERVICES:
            raise GoogleValidationError("Unknown Google service.")
        if not isinstance(granted, bool):
            raise GoogleValidationError("granted must be a boolean.")
        stored = self.repository.set_consent(service, granted)
        self.audit(
            action="consent_updated",
            service=service,
            status="success",
            metadata={"granted": stored},
        )
        return {
            "service": service,
            "consent_granted": stored,
            "consent_required": bool(self.settings.google_consent_required),
        }

    def list_audit(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        service: str | None = None,
    ) -> dict[str, Any]:
        """Return safe recent Google audit events."""
        if not isinstance(limit, int) or isinstance(limit, bool) or not (1 <= limit <= 100):
            raise GoogleValidationError("limit must be between 1 and 100.")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise GoogleValidationError("offset must be zero or greater.")
        records, total = self.repository.list_audit(
            limit=limit, offset=offset, service=service or None
        )
        return {"actions": records, "total": total, "limit": limit, "offset": offset}

    def check_service(self, *, service: str) -> dict[str, Any]:
        """Run a minimal read call and report availability honestly."""
        if service not in SERVICE_ORDER:
            raise GoogleValidationError("Unknown Google service.")
        action = f"{service}_check"
        self._require_read(service, action)
        adapters = {
            "gmail": self.gmail,
            "calendar": self.calendar,
            "classroom": self.classroom,
            "drive": self.drive,
            "tasks": self.tasks,
        }
        try:
            adapters[service].check_access()
        except GoogleError as exc:
            status = (
                "unavailable"
                if isinstance(exc, (GoogleAccessDeniedError,))
                or exc.code == "google_classroom_unavailable"
                else "error"
            )
            return {
                "service": service,
                "ok": False,
                "status": status,
                "error_code": exc.code,
                "message": exc.public_message,
                "checked_at": self._now_iso(),
            }
        return {
            "service": service,
            "ok": True,
            "status": "available",
            "message": "Google responded successfully for this service.",
            "checked_at": self._now_iso(),
        }

    # ------------------------------------------------------------------
    # Gmail
    # ------------------------------------------------------------------

    def gmail_search(self, *, query: str, max_results: int | None = None) -> dict[str, Any]:
        self._require_read("gmail", "gmail_search")
        return self.gmail.search_messages(query=query, max_results=max_results)

    def gmail_read_message(self, *, message_id: str) -> dict[str, Any]:
        self._require_read("gmail", "gmail_read_message")
        return self.gmail.get_message(message_id=message_id)

    def gmail_read_thread(self, *, thread_id: str) -> dict[str, Any]:
        self._require_read("gmail", "gmail_read_thread")
        return self.gmail.get_thread(thread_id=thread_id)

    def gmail_read_attachment(
        self,
        *,
        message_id: str,
        attachment_id: str,
        filename: str = "attachment",
        mime_type: str = "",
    ) -> dict[str, Any]:
        self._require_read("gmail", "gmail_read_attachment")
        return self.gmail.read_attachment(
            message_id=message_id,
            attachment_id=attachment_id,
            filename=filename,
            mime_type=mime_type,
        )

    def gmail_create_draft(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        cc: str | None = None,
        bcc: str | None = None,
        thread_id: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("gmail_draft", "gmail_create_draft")
        self._require_confirmation(
            confirm, service="gmail", action="gmail_create_draft"
        )
        return self.gmail.create_draft(
            to=to,
            subject=subject,
            body=body,
            cc=cc,
            bcc=bcc,
            thread_id=thread_id,
            confirm=confirm,
        )

    def gmail_send_message(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        cc: str | None = None,
        bcc: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("gmail_send", "gmail_send_message")
        self._require_confirmation(
            confirm, service="gmail", action="gmail_send_message"
        )
        return self.gmail.send_message(
            to=to,
            subject=subject,
            body=body,
            cc=cc,
            bcc=bcc,
            confirm=confirm,
        )

    # ------------------------------------------------------------------
    # Calendar
    # ------------------------------------------------------------------

    def calendar_list_calendars(
        self, *, max_results: int | None = None
    ) -> dict[str, Any]:
        self._require_read("calendar", "calendar_list_calendars")
        return self.calendar.list_calendars(max_results=max_results)

    def calendar_list_events(
        self,
        *,
        calendar_id: str = "primary",
        time_min: str | None = None,
        time_max: str | None = None,
        query: str | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        self._require_read("calendar", "calendar_list_events")
        return self.calendar.list_events(
            calendar_id=calendar_id,
            time_min=time_min,
            time_max=time_max,
            query=query,
            max_results=max_results,
        )

    def calendar_get_event(
        self, *, event_id: str, calendar_id: str = "primary"
    ) -> dict[str, Any]:
        self._require_read("calendar", "calendar_get_event")
        return self.calendar.get_event(event_id=event_id, calendar_id=calendar_id)

    def calendar_find_conflicts(
        self, *, time_min: str, time_max: str, calendar_id: str = "primary"
    ) -> dict[str, Any]:
        self._require_read("calendar", "calendar_find_conflicts")
        return self.calendar.find_conflicts(
            calendar_id=calendar_id, time_min=time_min, time_max=time_max
        )

    def calendar_suggest_study_slots(
        self,
        *,
        duration_minutes: int,
        after: str | None = None,
        before: str | None = None,
        days: int = 7,
        calendar_id: str = "primary",
        max_slots: int = 5,
    ) -> dict[str, Any]:
        self._require_read("calendar", "calendar_suggest_study_slots")
        return self.calendar.suggest_study_slots(
            duration_minutes=duration_minutes,
            after=after,
            before=before,
            days=days,
            calendar_id=calendar_id,
            max_slots=max_slots,
        )

    def calendar_create_event(
        self,
        *,
        summary: str,
        start: str,
        end: str,
        description: str | None = None,
        location: str | None = None,
        calendar_id: str = "primary",
        attendees: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("calendar_write", "calendar_create_event")
        self._require_confirmation(
            confirm, service="calendar", action="calendar_create_event"
        )
        return self.calendar.create_event(
            summary=summary,
            start=start,
            end=end,
            description=description,
            location=location,
            calendar_id=calendar_id,
            attendees=attendees,
            confirm=confirm,
        )

    def calendar_update_event(
        self,
        *,
        event_id: str,
        calendar_id: str = "primary",
        summary: str | None = None,
        start: str | None = None,
        end: str | None = None,
        description: str | None = None,
        location: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("calendar_write", "calendar_update_event")
        self._require_confirmation(
            confirm, service="calendar", action="calendar_update_event"
        )
        return self.calendar.update_event(
            event_id=event_id,
            calendar_id=calendar_id,
            summary=summary,
            start=start,
            end=end,
            description=description,
            location=location,
            confirm=confirm,
        )

    def calendar_delete_event(
        self,
        *,
        event_id: str,
        calendar_id: str = "primary",
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("calendar_write", "calendar_delete_event")
        self._require_confirmation(
            confirm, service="calendar", action="calendar_delete_event"
        )
        return self.calendar.delete_event(
            event_id=event_id, calendar_id=calendar_id, confirm=confirm
        )

    # ------------------------------------------------------------------
    # Classroom (read-only)
    # ------------------------------------------------------------------

    def classroom_list_courses(
        self, *, page_size: int | None = None, course_state: str | None = None
    ) -> dict[str, Any]:
        self._require_read("classroom", "classroom_list_courses")
        return self.classroom.list_courses(
            page_size=page_size, course_state=course_state
        )

    def classroom_list_announcements(
        self, *, course_id: str, page_size: int | None = None
    ) -> dict[str, Any]:
        self._require_read("classroom", "classroom_list_announcements")
        return self.classroom.list_announcements(
            course_id=course_id, page_size=page_size
        )

    def classroom_list_coursework(
        self, *, course_id: str, page_size: int | None = None
    ) -> dict[str, Any]:
        self._require_read("classroom", "classroom_list_coursework")
        return self.classroom.list_coursework(
            course_id=course_id, page_size=page_size
        )

    def classroom_list_coursework_materials(
        self, *, course_id: str, page_size: int | None = None
    ) -> dict[str, Any]:
        self._require_read("classroom", "classroom_list_coursework_materials")
        return self.classroom.list_coursework_materials(
            course_id=course_id, page_size=page_size
        )

    def classroom_list_my_submissions(
        self,
        *,
        course_id: str,
        coursework_id: str,
        page_size: int | None = None,
    ) -> dict[str, Any]:
        self._require_read("classroom", "classroom_list_my_submissions")
        return self.classroom.list_my_submissions(
            course_id=course_id,
            coursework_id=coursework_id,
            page_size=page_size,
        )

    # ------------------------------------------------------------------
    # Drive / Docs
    # ------------------------------------------------------------------

    def drive_search_files(
        self,
        *,
        query: str | None = None,
        mime_type: str | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        self._require_read("drive", "drive_search_files")
        return self.drive.search_files(
            query=query, mime_type=mime_type, max_results=max_results
        )

    def drive_find_folder(self, *, name: str) -> dict[str, Any] | None:
        self._require_read("drive", "drive_find_folder")
        result = self.drive.find_folder(name=name)
        return result.get("folder")

    def drive_list_folder_files(
        self, *, folder_id: str, max_results: int | None = None
    ) -> dict[str, Any]:
        self._require_read("drive", "drive_list_folder_files")
        return self.drive.list_folder_files(
            folder_id=folder_id, max_results=max_results
        )

    def drive_get_file(self, *, file_id: str) -> dict[str, Any]:
        self._require_read("drive", "drive_get_file")
        return self.drive.get_file(file_id=file_id)

    def drive_read_file(
        self,
        *,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
    ) -> dict[str, Any]:
        self._require_read("drive", "drive_read_file")
        return self.drive.read_document_text(
            file_id=file_id,
            file_name=file_name,
            mime_type=mime_type,
        )

    def drive_outline(
        self,
        *,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        self._require_read("drive", "drive_outline")
        return self.drive.outline(
            file_id=file_id,
            file_name=file_name,
            mime_type=mime_type,
            cursor=cursor,
        )

    def drive_search(
        self,
        *,
        query: str,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
        cursor: str | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        self._require_read("drive", "drive_search")
        return self.drive.search_document(
            query=query,
            file_id=file_id,
            file_name=file_name,
            mime_type=mime_type,
            cursor=cursor,
            max_results=max_results,
        )

    def drive_read_range(
        self,
        *,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
        cursor: str | None = None,
        locator_type: str | None = None,
        locator_start: str | None = None,
        locator_end: str | None = None,
        char_offset: int | None = None,
        max_chars: int | None = None,
    ) -> dict[str, Any]:
        self._require_read("drive", "drive_read_range")
        return self.drive.read_range(
            file_id=file_id,
            file_name=file_name,
            mime_type=mime_type,
            cursor=cursor,
            locator_type=locator_type,
            locator_start=locator_start,
            locator_end=locator_end,
            char_offset=char_offset,
            max_chars=max_chars,
        )

    def drive_create_text_file(
        self,
        *,
        name: str,
        content: str,
        mime_type: str = "text/plain",
        parent_id: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("drive_create", "drive_create_text_file")
        self._require_confirmation(
            confirm, service="drive", action="drive_create_text_file"
        )
        return self.drive.create_text_file(
            name=name,
            content=content,
            mime_type=mime_type,
            parent_id=parent_id,
            confirm=confirm,
        )

    def drive_create_google_doc(
        self, *, name: str, content: str, confirm: bool = False
    ) -> dict[str, Any]:
        self._require_write("docs_write", "docs_create_document")
        self._require_confirmation(
            confirm, service="drive", action="docs_create_document"
        )
        return self.drive.create_google_doc(
            name=name, content=content, confirm=confirm
        )

    def docs_update_document(
        self,
        *,
        document_id: str,
        content: str,
        mode: str = "append",
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("docs_write", "docs_update_document")
        self._require_confirmation(
            confirm, service="drive", action="docs_update_document"
        )
        return self.drive.update_google_document(
            document_id=document_id,
            content=content,
            mode=mode,
            confirm=confirm,
        )

    def drive_move_file(
        self, *, file_id: str, folder_id: str, confirm: bool = False
    ) -> dict[str, Any]:
        self._require_write("drive_organize", "drive_move_file")
        self._require_confirmation(
            confirm, service="drive", action="drive_move_file"
        )
        return self.drive.move_file(
            file_id=file_id, folder_id=folder_id, confirm=confirm
        )

    def drive_delete_file(
        self, *, file_id: str, confirm: bool = False
    ) -> dict[str, Any]:
        self._require_drive_delete("drive_delete_file")
        self._require_confirmation(
            confirm, service="drive", action="drive_delete_file"
        )
        return self.drive.delete_file(file_id=file_id, confirm=confirm)

    # ------------------------------------------------------------------
    # Google Tasks
    # ------------------------------------------------------------------

    def tasks_list_tasklists(
        self, *, max_results: int | None = None
    ) -> dict[str, Any]:
        self._require_read("tasks", "tasks_list_tasklists")
        return self.tasks.list_tasklists(max_results=max_results)

    def tasks_list_tasks(
        self,
        *,
        tasklist_id: str,
        show_completed: bool | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        self._require_read("tasks", "tasks_list_tasks")
        return self.tasks.list_tasks(
            tasklist_id=tasklist_id,
            show_completed=show_completed,
            max_results=max_results,
        )

    def tasks_get_task(
        self, *, tasklist_id: str, task_id: str
    ) -> dict[str, Any]:
        self._require_read("tasks", "tasks_get_task")
        return self.tasks.get_task(tasklist_id=tasklist_id, task_id=task_id)

    def tasks_create_task(
        self,
        *,
        tasklist_id: str,
        title: str,
        notes: str | None = None,
        due: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("tasks_write", "tasks_create_task")
        self._require_confirmation(
            confirm, service="tasks", action="tasks_create_task"
        )
        return self.tasks.create_task(
            tasklist_id=tasklist_id,
            title=title,
            notes=notes,
            due=due,
            confirm=confirm,
        )

    def tasks_update_task(
        self,
        *,
        tasklist_id: str,
        task_id: str,
        title: str | None = None,
        notes: str | None = None,
        due: str | None = None,
        status: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        self._require_write("tasks_write", "tasks_update_task")
        self._require_confirmation(
            confirm, service="tasks", action="tasks_update_task"
        )
        return self.tasks.update_task(
            tasklist_id=tasklist_id,
            task_id=task_id,
            title=title,
            notes=notes,
            due=due,
            status=status,
            confirm=confirm,
        )

    def tasks_complete_task(
        self, *, tasklist_id: str, task_id: str, confirm: bool = False
    ) -> dict[str, Any]:
        self._require_write("tasks_write", "tasks_complete_task")
        self._require_confirmation(
            confirm, service="tasks", action="tasks_complete_task"
        )
        return self.tasks.complete_task(
            tasklist_id=tasklist_id, task_id=task_id, confirm=confirm
        )

    def tasks_delete_task(
        self, *, tasklist_id: str, task_id: str, confirm: bool = False
    ) -> dict[str, Any]:
        self._require_write("tasks_write", "tasks_delete_task")
        self._require_confirmation(
            confirm, service="tasks", action="tasks_delete_task"
        )
        return self.tasks.delete_task(
            tasklist_id=tasklist_id, task_id=task_id, confirm=confirm
        )
