"""Bounded HTTP client for official Google REST APIs.

Injects the bearer token from the protected token store, refreshes once on a
401 response, maps Google errors to safe typed errors and never logs raw
bodies, query parameters, access tokens or personal content.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import httpx

from backend.app.google.errors import (
    GoogleAccessDeniedError,
    GoogleAPIError,
    GoogleError,
    GoogleNotFoundError,
    GoogleRateLimitError,
    GoogleReauthRequiredError,
    GoogleResponseTooLargeError,
    GoogleScopeMissingError,
    GoogleUnavailableError,
)
from backend.app.google.oauth import GoogleOAuth

_SCOPE_REASONS = {
    "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
    "insufficientScope",
    "invalidScope",
    "INSUFFICIENT_SCOPE",
}
_RATE_REASONS = {
    "rateLimitExceeded",
    "userRateLimitExceeded",
    "RATE_LIMIT_EXCEEDED",
    "quotaExceeded",
    "dailyLimitExceeded",
}


def _json_or_none(response: httpx.Response) -> Any:
    try:
        return response.json()
    except (ValueError, TypeError):
        return None


class GoogleAPIClient:
    """Minimal JSON/bytes client shared by all Google service adapters."""

    def __init__(
        self,
        oauth: GoogleOAuth,
        *,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.oauth = oauth
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=httpx.Timeout(
                self.timeout_seconds,
                connect=min(10.0, self.timeout_seconds),
            ),
            transport=self.transport,
            follow_redirects=False,
        )

    @staticmethod
    def _error_details(response: httpx.Response) -> tuple[list[str], str]:
        payload = _json_or_none(response)
        reasons: list[str] = []
        message = ""
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                raw_message = error.get("message")
                if isinstance(raw_message, str):
                    message = raw_message.lower()
                errors = error.get("errors")
                if isinstance(errors, list):
                    for item in errors:
                        if isinstance(item, dict):
                            reason = item.get("reason")
                            if isinstance(reason, str):
                                reasons.append(reason)
                details = error.get("details")
                if isinstance(details, list):
                    for item in details:
                        if isinstance(item, dict):
                            reason = item.get("reason")
                            if isinstance(reason, str):
                                reasons.append(reason)
                if isinstance(error.get("status"), str):
                    reasons.append(str(error["status"]))
        return reasons, message

    def _map_error(self, response: httpx.Response) -> GoogleError:
        status = response.status_code
        if status == 401:
            return GoogleReauthRequiredError()
        if status == 403:
            reasons, message = self._error_details(response)
            reason_set = set(reasons)
            if reason_set & _RATE_REASONS:
                return GoogleRateLimitError()
            if reason_set & _SCOPE_REASONS or "scope" in message:
                return GoogleScopeMissingError()
            return GoogleAccessDeniedError()
        if status == 404:
            return GoogleNotFoundError()
        if status == 429:
            return GoogleRateLimitError()
        if status >= 500:
            return GoogleUnavailableError()
        return GoogleAPIError()

    def _network_error(self, exc: Exception) -> GoogleError:
        if isinstance(exc, httpx.TimeoutException):
            return GoogleUnavailableError(
                "Google did not respond in time. Try again later."
            )
        return GoogleUnavailableError(
            "Google could not be reached from this backend."
        )

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        content: bytes | str | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Perform a request, refreshing once on 401, and return a 2xx response."""
        clean_params = (
            {key: value for key, value in params.items() if value is not None}
            if params
            else None
        )
        for attempt in range(2):
            token = self.oauth.ensure_access_token()
            request_headers = dict(headers or {})
            request_headers["Authorization"] = f"Bearer {token}"
            try:
                with self._client() as client:
                    response = client.request(
                        method,
                        url,
                        params=clean_params,
                        json=json_body,
                        content=content,
                        headers=request_headers,
                    )
            except httpx.HTTPError as exc:
                raise self._network_error(exc) from exc
            if response.status_code == 401:
                if attempt == 0:
                    self.oauth.force_refresh()
                    continue
                self.oauth.invalidate_after_unauthorized()
                raise GoogleReauthRequiredError()
            if 200 <= response.status_code < 300:
                return response
            raise self._map_error(response)
        raise GoogleUnavailableError()  # pragma: no cover - loop exits above

    def get_json(
        self, url: str, *, params: dict[str, Any] | None = None
    ) -> Any:
        response = self.request("GET", url, params=params)
        return self._parse_json(response)

    def post_json(
        self,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        response = self.request("POST", url, json_body=json_body, params=params)
        return self._parse_json(response)

    def patch_json(
        self,
        url: str,
        *,
        json_body: dict[str, Any],
        params: dict[str, Any] | None = None,
    ) -> Any:
        response = self.request(
            "PATCH", url, json_body=json_body, params=params
        )
        return self._parse_json(response)

    def put_json(
        self, url: str, *, json_body: dict[str, Any]
    ) -> Any:
        response = self.request("PUT", url, json_body=json_body)
        return self._parse_json(response)

    def post_raw_json(
        self,
        url: str,
        *,
        content: bytes | str,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        response = self.request(
            "POST", url, content=content, headers=headers, params=params
        )
        return self._parse_json(response)

    def delete(self, url: str, *, params: dict[str, Any] | None = None) -> None:
        self.request("DELETE", url, params=params)

    @staticmethod
    def _parse_json(response: httpx.Response) -> Any:
        if response.status_code == 204 or not response.content:
            return {}
        try:
            return response.json()
        except (ValueError, TypeError) as exc:
            raise GoogleAPIError("Google returned an invalid response.") from exc

    def get_bytes(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        max_bytes: int,
    ) -> bytes:
        """Stream bounded bytes from Google; retries once after a 401 refresh."""
        clean_params = (
            {key: value for key, value in params.items() if value is not None}
            if params
            else None
        )
        for attempt in range(2):
            token = self.oauth.ensure_access_token()
            headers = {"Authorization": f"Bearer {token}"}
            try:
                with self._client() as client:
                    with client.stream(
                        "GET", url, params=clean_params, headers=headers
                    ) as response:
                        if response.status_code == 401:
                            if attempt == 0:
                                refresh_needed = True
                            else:
                                self.oauth.invalidate_after_unauthorized()
                                raise GoogleReauthRequiredError()
                        else:
                            refresh_needed = False
                            if not (200 <= response.status_code < 300):
                                response.read()
                                raise self._map_error(response)
                            chunks: list[bytes] = []
                            total = 0
                            for chunk in response.iter_bytes():
                                total += len(chunk)
                                if total > max_bytes:
                                    raise GoogleResponseTooLargeError()
                                chunks.append(chunk)
                            return b"".join(chunks)
            except httpx.HTTPError as exc:
                raise self._network_error(exc) from exc
            if refresh_needed:
                self.oauth.force_refresh()
                continue
        raise GoogleUnavailableError()  # pragma: no cover

    def download_to_temp(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        max_bytes: int,
        suffix: str = ".bin",
    ) -> Path:
        """Stream bounded bytes to a private temp file; retries once on 401.

        The response is never buffered in full in memory. Callers own the
        returned path and must delete it after reading.
        """
        clean_params = (
            {key: value for key, value in params.items() if value is not None}
            if params
            else None
        )
        for attempt in range(2):
            token = self.oauth.ensure_access_token()
            headers = {"Authorization": f"Bearer {token}"}
            temp_path: Path | None = None
            refresh_needed = False
            try:
                with self._client() as client:
                    with client.stream(
                        "GET", url, params=clean_params, headers=headers
                    ) as response:
                        if response.status_code == 401:
                            if attempt == 0:
                                refresh_needed = True
                            else:
                                self.oauth.invalidate_after_unauthorized()
                                raise GoogleReauthRequiredError()
                        elif not (200 <= response.status_code < 300):
                            response.read()
                            raise self._map_error(response)
                        else:
                            fd, name = tempfile.mkstemp(
                                prefix="athena-google-", suffix=suffix
                            )
                            temp_path = Path(name)
                            total = 0
                            try:
                                with os.fdopen(fd, "wb") as handle:
                                    for chunk in response.iter_bytes():
                                        if not chunk:
                                            continue
                                        total += len(chunk)
                                        if total > max_bytes:
                                            raise GoogleResponseTooLargeError()
                                        handle.write(chunk)
                            except BaseException:
                                try:
                                    temp_path.unlink()
                                except OSError:
                                    pass
                                raise
                            return temp_path
            except httpx.HTTPError as exc:
                if temp_path is not None:
                    try:
                        temp_path.unlink()
                    except OSError:
                        pass
                raise self._network_error(exc) from exc
            if refresh_needed:
                self.oauth.force_refresh()
                continue
        raise GoogleUnavailableError()  # pragma: no cover

    @staticmethod
    def encode_json(payload: dict[str, Any]) -> bytes:
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")
