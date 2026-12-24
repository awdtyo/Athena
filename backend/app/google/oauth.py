"""Google OAuth 2.0 authorization-code flow with PKCE and token management.

Designed for a headless backend: the browser completes the consent flow on the
user's laptop or phone using a configured HTTPS redirect URI (for example a
Tailscale Serve URL). OAuth state values are random, stored only as SHA-256
hashes, single-use and short lived. The PKCE verifier never leaves the backend
and token values are never logged or returned by the API.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import quote, urlencode

import httpx

from backend.app.config import Settings
from backend.app.google.errors import (
    GoogleError,
    GoogleNotConfiguredError,
    GoogleNotConnectedError,
    GoogleOAuthError,
    GoogleOAuthStateError,
    GoogleReauthRequiredError,
    GoogleUnavailableError,
    GoogleValidationError,
)
from backend.app.google.repository import GoogleRepository
from backend.app.google.scopes import normalize_scopes
from backend.app.google.tokens import GoogleTokenStore
from backend.app.time_utils import utc_now_iso

logger = logging.getLogger("athena")

AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
REVOKE_ENDPOINT = "https://oauth2.googleapis.com/revoke"
USERINFO_ENDPOINT = "https://openidconnect.googleapis.com/v1/userinfo"

_STATE_TTL_SECONDS = 600
_REFRESH_TTL_SECONDS = 60
_KNOWN_OAUTH_ERRORS = {
    "invalid_grant",
    "invalid_client",
    "unauthorized_client",
    "invalid_request",
    "redirect_uri_mismatch",
    "access_denied",
    "invalid_scope",
    "invalid_token",
}

AuditCallback = Callable[..., dict[str, Any]]


def _state_hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _response_error_code(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except (ValueError, TypeError):
        return "unknown_error"
    if isinstance(payload, dict):
        raw = payload.get("error")
        if isinstance(raw, str) and raw in _KNOWN_OAUTH_ERRORS:
            return raw
    return "unknown_error"


def _decode_id_token(id_token: Any) -> tuple[str | None, str | None]:
    """Read email/sub claims from a Google ID token received over TLS."""
    if not isinstance(id_token, str):
        return None, None
    parts = id_token.split(".")
    if len(parts) != 3:
        return None, None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None, None
    if not isinstance(claims, dict):
        return None, None
    email = claims.get("email")
    sub = claims.get("sub")
    clean_email = (
        email.strip()
        if isinstance(email, str) and "@" in email and len(email) <= 320
        else None
    )
    clean_sub = (
        sub.strip() if isinstance(sub, str) and sub.strip() and len(sub) <= 300 else None
    )
    return clean_email, clean_sub


class GoogleOAuth:
    """Owns authorization URL creation, code exchange, refresh and revocation."""

    def __init__(
        self,
        *,
        settings: Settings,
        token_store: GoogleTokenStore,
        repository: GoogleRepository,
        audit: AuditCallback,
        transport: httpx.BaseTransport | None = None,
        now_fn: Callable[[], datetime] | None = None,
        on_reauth_required: Callable[[], None] | None = None,
    ) -> None:
        self.settings = settings
        self.token_store = token_store
        self.repository = repository
        self._audit = audit
        self.transport = transport
        self._now_fn = now_fn
        self._refresh_lock = threading.Lock()
        self._on_reauth_required = on_reauth_required

    def _notify_reauth_required(self) -> None:
        callback = self._on_reauth_required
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

    def _audit_event(
        self,
        action: str,
        status: str,
        *,
        error_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        try:
            self._audit(
                action=action,
                service="account",
                status=status,
                error_code=error_code,
                metadata=metadata,
            )
        except Exception as exc:  # pragma: no cover - audit must not leak
            logger.error(
                "google_audit_write_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )

    @property
    def configured(self) -> bool:
        return self.settings.google_configured

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=httpx.Timeout(
                self.settings.google_oauth_timeout_seconds,
                connect=min(10.0, self.settings.google_oauth_timeout_seconds),
            ),
            transport=self.transport,
            follow_redirects=False,
        )

    # ------------------------------------------------------------------
    # Authorization start
    # ------------------------------------------------------------------

    def start_authorization(self, scopes: list[str]) -> dict[str, Any]:
        """Create a single-use state + PKCE request and return the consent URL."""
        if not self.configured:
            raise GoogleNotConfiguredError()
        redirect_uri = self.settings.google_redirect_uri
        client_id = self.settings.google_client_id_value
        if not redirect_uri or not client_id:
            raise GoogleNotConfiguredError()
        clean_scopes = normalize_scopes(scopes)
        if not clean_scopes:
            raise GoogleValidationError("At least one Google scope is required.")

        now = self._now()
        now_iso = now.isoformat()
        expires_at = (now + timedelta(seconds=_STATE_TTL_SECONDS)).isoformat()
        self.repository.delete_expired_oauth_states(now=now_iso)

        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = _pkce_challenge(verifier)
        self.repository.create_oauth_state(
            state_hash=_state_hash(state),
            code_verifier=verifier,
            scopes=clean_scopes,
            redirect_uri=redirect_uri,
            expires_at=expires_at,
        )
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(clean_scopes),
            "state": state,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        authorization_url = (
            AUTHORIZATION_ENDPOINT
            + "?"
            + urlencode(params, quote_via=quote)
        )
        self._audit_event(
            "oauth_started",
            "pending",
            metadata={
                "scope_count": len(clean_scopes),
                "expires_in_seconds": _STATE_TTL_SECONDS,
            },
        )
        return {
            "authorization_url": authorization_url,
            "scopes": clean_scopes,
            "expires_in": _STATE_TTL_SECONDS,
        }

    def claim_state(self, state: Any) -> dict[str, Any]:
        """Validate and atomically consume an OAuth state value."""
        if (
            not isinstance(state, str)
            or len(state) < 20
            or len(state) > 200
            or any(char.isspace() for char in state)
        ):
            self._audit_event(
                "oauth_callback", "failure", error_code="invalid_state"
            )
            raise GoogleOAuthStateError()
        record = self.repository.claim_oauth_state(
            _state_hash(state), now=utc_now_iso()
        )
        if record is None:
            self._audit_event(
                "oauth_callback", "failure", error_code="invalid_state"
            )
            raise GoogleOAuthStateError()
        return record

    # ------------------------------------------------------------------
    # Code exchange and token persistence
    # ------------------------------------------------------------------

    def _parse_token_payload(
        self,
        payload: Any,
        *,
        requested_scopes: list[str],
        previous: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise GoogleOAuthError("Google returned an invalid token response.")
        access_token = payload.get("access_token")
        if not isinstance(access_token, str) or not access_token.strip():
            raise GoogleOAuthError("Google returned an invalid token response.")
        refresh_raw = payload.get("refresh_token")
        refresh_token = (
            refresh_raw.strip()
            if isinstance(refresh_raw, str) and refresh_raw.strip()
            else None
        )
        if not refresh_token and previous is not None:
            existing_refresh = previous.get("refresh_token")
            if isinstance(existing_refresh, str) and existing_refresh.strip():
                refresh_token = existing_refresh.strip()
        expires_raw = payload.get("expires_in")
        expires_in: int | None = None
        if isinstance(expires_raw, (int, float)) and not isinstance(expires_raw, bool):
            if 0 < expires_raw <= 7 * 24 * 3600:
                expires_in = int(expires_raw)
        expiry = (
            (self._now() + timedelta(seconds=expires_in)).isoformat()
            if expires_in is not None
            else None
        )
        scope_raw = payload.get("scope")
        scopes = normalize_scopes(scope_raw) if isinstance(scope_raw, str) else []
        if not scopes:
            scopes = list(requested_scopes)
        if not scopes and previous is not None:
            scopes = normalize_scopes(previous.get("scopes") or [])
        token_type_raw = payload.get("token_type")
        token_type = (
            token_type_raw.strip()
            if isinstance(token_type_raw, str) and token_type_raw.strip()
            else "Bearer"
        )
        return {
            "access_token": access_token.strip(),
            "refresh_token": refresh_token,
            "token_type": token_type[:40],
            "expiry": expiry,
            "scopes": scopes,
            "account_email": None,
            "account_sub": None,
            "updated_at": utc_now_iso(),
        }

    def _identify_account(
        self, access_token: str, id_token: Any
    ) -> tuple[str | None, str | None]:
        email, sub = _decode_id_token(id_token)
        if email or sub:
            return email, sub
        try:
            with self._client() as client:
                response = client.get(
                    USERINFO_ENDPOINT,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            if response.status_code != 200:
                return None, None
            payload = response.json()
        except (httpx.HTTPError, ValueError, TypeError):
            return None, None
        if not isinstance(payload, dict):
            return None, None
        raw_email = payload.get("email")
        raw_sub = payload.get("sub")
        email = (
            raw_email.strip()
            if isinstance(raw_email, str) and "@" in raw_email and len(raw_email) <= 320
            else None
        )
        sub = (
            raw_sub.strip()
            if isinstance(raw_sub, str) and raw_sub.strip() and len(raw_sub) <= 300
            else None
        )
        return email, sub

    def exchange_and_store(
        self,
        *,
        code: str,
        code_verifier: str,
        redirect_uri: str,
        requested_scopes: list[str],
    ) -> dict[str, Any]:
        """Exchange an authorization code, identify the account and save tokens."""
        if not self.configured:
            raise GoogleNotConfiguredError()
        client_id = self.settings.google_client_id_value
        client_secret = self.settings.google_client_secret_value
        if not code or not isinstance(code, str) or not client_id or not client_secret:
            raise GoogleOAuthError("Google authorization code is invalid.")
        data = {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": code_verifier,
        }
        try:
            with self._client() as client:
                response = client.post(TOKEN_ENDPOINT, data=data)
        except httpx.TimeoutException as exc:
            self._audit_event(
                "oauth_callback", "failure", error_code="timeout"
            )
            raise GoogleUnavailableError(
                "Google did not respond while completing authorization."
            ) from exc
        except httpx.HTTPError as exc:
            self._audit_event(
                "oauth_callback", "failure", error_code="network_error"
            )
            raise GoogleUnavailableError(
                "Google could not be reached to complete authorization."
            ) from exc

        if response.status_code in {400, 401}:
            error_code = _response_error_code(response)
            self._audit_event(
                "oauth_callback",
                "failure",
                error_code=f"token_{error_code}",
            )
            if error_code in {"invalid_client", "redirect_uri_mismatch"}:
                raise GoogleNotConfiguredError(
                    "Google rejected the OAuth client configuration. Check the "
                    "client ID, client secret and registered redirect URI."
                )
            if error_code == "access_denied":
                raise GoogleOAuthError("Google authorization was denied.")
            raise GoogleOAuthError(
                "Google rejected the authorization code. Start the connection again."
            )
        if response.status_code != 200:
            self._audit_event(
                "oauth_callback",
                "failure",
                error_code=f"http_{response.status_code}",
            )
            raise GoogleUnavailableError(
                "Google could not complete authorization right now."
            )
        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            self._audit_event(
                "oauth_callback", "failure", error_code="invalid_response"
            )
            raise GoogleOAuthError(
                "Google returned an invalid token response."
            ) from exc
        record = self._parse_token_payload(
            payload, requested_scopes=requested_scopes
        )
        email, sub = self._identify_account(
            record["access_token"], payload.get("id_token")
        )
        record["account_email"] = email
        record["account_sub"] = sub
        self.token_store.save(record)
        return record

    # ------------------------------------------------------------------
    # Access token refresh
    # ------------------------------------------------------------------

    def _expiry_fresh(self, expiry: Any, now: datetime, minimum_seconds: int) -> bool:
        if not isinstance(expiry, str) or not expiry.strip():
            return False
        try:
            parsed = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
        except ValueError:
            return False
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return False
        return parsed.astimezone(timezone.utc) > now + timedelta(
            seconds=minimum_seconds
        )

    def ensure_access_token(self) -> str:
        """Return a valid access token, refreshing it shortly before expiry."""
        try:
            record = self.token_store.load()
        except Exception as exc:
            raise GoogleNotConnectedError(
                "The stored Google token is unreadable. Reconnect the account."
            ) from exc
        if record is None:
            raise GoogleNotConnectedError()
        access_token = record.get("access_token")
        if not isinstance(access_token, str) or not access_token.strip():
            raise GoogleNotConnectedError()
        if self._expiry_fresh(
            record.get("expiry"), self._now(), _REFRESH_TTL_SECONDS
        ):
            return access_token
        return self._refresh_locked(force=False)

    def force_refresh(self) -> str:
        """Refresh the access token even if the current expiry looks valid."""
        return self._refresh_locked(force=True)

    def _clear_tokens(self) -> None:
        try:
            self.token_store.delete()
        except Exception as exc:
            logger.error(
                "google_token_delete_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )

    def _refresh_locked(self, *, force: bool) -> str:
        with self._refresh_lock:
            try:
                current = self.token_store.load()
            except Exception as exc:
                raise GoogleNotConnectedError(
                    "The stored Google token is unreadable. Reconnect the account."
                ) from exc
            if current is None:
                raise GoogleNotConnectedError()
            if not force and self._expiry_fresh(
                current.get("expiry"), self._now(), _REFRESH_TTL_SECONDS
            ):
                return str(current["access_token"])
            refresh_token = current.get("refresh_token")
            if not isinstance(refresh_token, str) or not refresh_token.strip():
                self._audit_event(
                    "token_refresh", "failure", error_code="no_refresh_token"
                )
                self._notify_reauth_required()
                raise GoogleReauthRequiredError()
            client_id = self.settings.google_client_id_value
            client_secret = self.settings.google_client_secret_value
            if not client_id or not client_secret:
                self._audit_event(
                    "token_refresh", "failure", error_code="not_configured"
                )
                raise GoogleNotConfiguredError()
            data = {
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token.strip(),
                "grant_type": "refresh_token",
            }
            try:
                with self._client() as client:
                    response = client.post(TOKEN_ENDPOINT, data=data)
            except httpx.TimeoutException as exc:
                self._audit_event(
                    "token_refresh", "failure", error_code="timeout"
                )
                raise GoogleUnavailableError(
                    "Google did not respond while refreshing the access token."
                ) from exc
            except httpx.HTTPError as exc:
                self._audit_event(
                    "token_refresh", "failure", error_code="network_error"
                )
                raise GoogleUnavailableError(
                    "Google could not be reached to refresh the access token."
                ) from exc

            if response.status_code in {400, 401}:
                error_code = _response_error_code(response)
                if error_code in {"invalid_grant", "unauthorized_client"}:
                    self._clear_tokens()
                    self._audit_event(
                        "token_refresh",
                        "failure",
                        error_code="reauth_required",
                        metadata={"reason": error_code},
                    )
                    self._notify_reauth_required()
                    raise GoogleReauthRequiredError()
                if error_code == "invalid_client":
                    self._audit_event(
                        "token_refresh",
                        "failure",
                        error_code="invalid_client",
                    )
                    raise GoogleNotConfiguredError(
                        "Google rejected the OAuth client credentials while "
                        "refreshing the token."
                    )
                self._audit_event(
                    "token_refresh",
                    "failure",
                    error_code=f"token_{error_code}",
                )
                raise GoogleOAuthError(
                    "Google could not refresh the access token. Reconnect the account."
                )
            if response.status_code != 200:
                self._audit_event(
                    "token_refresh",
                    "failure",
                    error_code=f"http_{response.status_code}",
                )
                if response.status_code == 429:
                    raise GoogleUnavailableError(
                        "Google rate-limited token refresh. Try again later."
                    )
                raise GoogleUnavailableError(
                    "Google could not refresh the access token right now."
                )
            try:
                payload = response.json()
            except (ValueError, TypeError) as exc:
                self._audit_event(
                    "token_refresh", "failure", error_code="invalid_response"
                )
                raise GoogleOAuthError(
                    "Google returned an invalid token refresh response."
                ) from exc
            previous_scopes = normalize_scopes(current.get("scopes") or [])
            if not previous_scopes:
                previous_scopes = []
            try:
                record = self._parse_token_payload(
                    payload,
                    requested_scopes=previous_scopes,
                    previous=current,
                )
            except GoogleOAuthError:
                self._audit_event(
                    "token_refresh", "failure", error_code="invalid_response"
                )
                raise
            record["account_email"] = current.get("account_email")
            record["account_sub"] = current.get("account_sub")
            self.token_store.save(record)
            self._audit_event("token_refresh", "success")
            return str(record["access_token"])

    def invalidate_after_unauthorized(self) -> None:
        """Clear tokens after Google rejects a freshly refreshed access token."""
        self._clear_tokens()
        self._audit_event(
            "token_refresh", "failure", error_code="reauth_required"
        )

    # ------------------------------------------------------------------
    # Revocation
    # ------------------------------------------------------------------

    def revoke(self, token: str) -> dict[str, Any]:
        """Ask Google to revoke a token. Returns a safe status result."""
        if not token:
            return {"revoked": True, "status": "already_invalid"}
        try:
            with self._client() as client:
                response = client.post(
                    REVOKE_ENDPOINT,
                    data={"token": token},
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded"
                    },
                )
        except httpx.TimeoutException:
            return {"revoked": False, "status": "failed"}
        except httpx.HTTPError:
            return {"revoked": False, "status": "failed"}
        if response.status_code == 200:
            return {"revoked": True, "status": "revoked"}
        if response.status_code == 400:
            error_code = _response_error_code(response)
            if error_code == "invalid_token":
                return {"revoked": True, "status": "already_invalid"}
        return {"revoked": False, "status": "failed"}
