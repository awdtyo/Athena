"""Replaceable web search provider adapters (Tavily and Brave)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlparse

import httpx

from backend.app.config import Settings

_WHITESPACE_RE = re.compile(r"\s+")


class SearchError(Exception):
    """Base class for safe search adapter errors."""

    code = "search_failed"
    public_message = "The search request failed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.public_message)
        self.public_message = message or self.public_message


class SearchNotConfiguredError(SearchError):
    code = "search_provider_not_configured"
    public_message = "No search provider is configured."


class SearchAuthenticationError(SearchError):
    code = "search_auth_failed"
    public_message = "The search provider rejected its credentials."


class SearchRateLimitError(SearchError):
    code = "search_rate_limited"
    public_message = "The search provider rate limit was reached. Try again later."


class SearchTimeoutError(SearchError):
    code = "search_timeout"
    public_message = "The search provider timed out."


class SearchUpstreamError(SearchError):
    code = "search_upstream_error"
    public_message = "The search provider returned an invalid response."


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str
    snippet: str
    domain: str


@runtime_checkable
class SearchProvider(Protocol):
    name: str

    @property
    def is_configured(self) -> bool: ...

    @property
    def privacy_note(self) -> str: ...

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]: ...


def normalize_search_query(query: Any, *, max_chars: int = 500) -> str:
    if not isinstance(query, str):
        raise ValueError("Search query must be text.")
    cleaned = _WHITESPACE_RE.sub(" ", query).strip()
    if not cleaned:
        raise ValueError("Search query must not be empty.")
    if len(cleaned) > max_chars:
        raise ValueError(f"Search query must be {max_chars} characters or fewer.")
    if any(ord(char) < 32 for char in cleaned):
        raise ValueError("Search query contains unsupported control characters.")
    return cleaned


def _clean_text(value: Any, *, max_chars: int) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = _WHITESPACE_RE.sub(" ", value.replace("\x00", " ")).strip()
    return cleaned[:max_chars]


def normalize_result_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 2048:
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.username or parsed.password:
        return None
    if any(ord(char) < 32 for char in cleaned):
        return None
    return cleaned


def _normalize_results(raw_results: Any) -> list[SearchResult]:
    results: list[SearchResult] = []
    seen: set[str] = set()
    if not isinstance(raw_results, list):
        raise SearchUpstreamError()
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        url = normalize_result_url(item.get("url") or item.get("link"))
        if not url or url in seen:
            continue
        seen.add(url)
        parsed = urlparse(url)
        results.append(
            SearchResult(
                url=url,
                title=_clean_text(item.get("title"), max_chars=300)
                or (parsed.hostname or url),
                snippet=_clean_text(
                    item.get("content")
                    or item.get("snippet")
                    or item.get("description"),
                    max_chars=600,
                ),
                domain=(parsed.hostname or "").lower(),
            )
        )
    return results


class TavilySearchProvider:
    """Tavily basic search adapter using the official HTTPS endpoint."""

    name = "tavily"
    endpoint = "https://api.tavily.com/search"

    def __init__(
        self,
        *,
        api_key: str | None,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return self._api_key is not None

    @property
    def privacy_note(self) -> str:
        return (
            "Search queries are sent from this device to Tavily. On Tavily's free "
            "Researcher plan, query data may be used to improve its services unless "
            "the account's 'Allow Use of Query Data' setting is disabled. Basic search "
            "costs 1 credit from the 1,000-credit monthly free allowance."
        )

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        if not self._api_key:
            raise SearchNotConfiguredError()
        cleaned_query = normalize_search_query(query)
        count = max(1, min(int(max_results), 10))
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = {
            "query": cleaned_query,
            "max_results": count,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self._transport,
            ) as client:
                response = await client.post(
                    self.endpoint, headers=headers, json=payload
                )
        except httpx.TimeoutException as exc:
            raise SearchTimeoutError() from exc
        except httpx.RequestError as exc:
            raise SearchUpstreamError(
                "Could not reach the search provider."
            ) from exc
        if response.status_code in {401, 403}:
            raise SearchAuthenticationError()
        if response.status_code == 429:
            raise SearchRateLimitError()
        if response.status_code >= 500:
            raise SearchUpstreamError(
                "The search provider is temporarily unavailable."
            )
        if response.status_code >= 400:
            raise SearchUpstreamError("The search provider rejected the request.")
        try:
            body = response.json()
        except ValueError as exc:
            raise SearchUpstreamError() from exc
        if not isinstance(body, dict):
            raise SearchUpstreamError()
        return _normalize_results(body.get("results"))[:count]


class BraveSearchProvider:
    """Optional Brave Search API adapter using the official HTTPS endpoint."""

    name = "brave"
    endpoint = "https://api.search.brave.com/res/v1/web/search"

    def __init__(
        self,
        *,
        api_key: str | None,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return self._api_key is not None

    @property
    def privacy_note(self) -> str:
        return (
            "Search queries are sent from this device to the Brave Search API. "
            "Brave's free tier uses a monthly credit and requires a card on file; "
            "query logs may be retained by Brave for up to 90 days."
        )

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        if not self._api_key:
            raise SearchNotConfiguredError()
        cleaned_query = normalize_search_query(query)
        count = max(1, min(int(max_results), 10))
        headers = {
            "X-Subscription-Token": self._api_key,
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self._transport,
            ) as client:
                response = await client.get(
                    self.endpoint,
                    headers=headers,
                    params={"q": cleaned_query, "count": count},
                )
        except httpx.TimeoutException as exc:
            raise SearchTimeoutError() from exc
        except httpx.RequestError as exc:
            raise SearchUpstreamError(
                "Could not reach the search provider."
            ) from exc
        if response.status_code in {401, 403}:
            raise SearchAuthenticationError()
        if response.status_code == 429:
            raise SearchRateLimitError()
        if response.status_code >= 500:
            raise SearchUpstreamError(
                "The search provider is temporarily unavailable."
            )
        if response.status_code >= 400:
            raise SearchUpstreamError("The search provider rejected the request.")
        try:
            body = response.json()
        except ValueError as exc:
            raise SearchUpstreamError() from exc
        if not isinstance(body, dict):
            raise SearchUpstreamError()
        web = body.get("web")
        raw_results = web.get("results") if isinstance(web, dict) else None
        return _normalize_results(raw_results)[:count]


def build_search_provider(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SearchProvider:
    """Build the configured search adapter without making network requests."""
    if settings.search_provider == "brave":
        return BraveSearchProvider(
            api_key=settings.brave_search_api_key_value,
            timeout_seconds=settings.search_timeout_seconds,
            transport=transport,
        )
    return TavilySearchProvider(
        api_key=settings.tavily_search_api_key,
        timeout_seconds=settings.search_timeout_seconds,
        transport=transport,
    )
