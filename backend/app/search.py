"""Replaceable web search provider adapters with a quota-aware fallback chain."""

from __future__ import annotations

import hashlib
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from backend.app.config import Settings, validate_searxng_base_url

logger = logging.getLogger("athena")

_WHITESPACE_RE = re.compile(r"\s+")
_RECENCY_RE = re.compile(
    r"\b(today|tonight|latest|news|price|prices|score|scores|current|"
    r"now|live|recent|breaking|update|updates)\b",
    re.IGNORECASE,
)
_TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "yclid",
    "twclid",
    "ref",
    "ref_src",
    "ref_url",
    "source",
    "spm",
}
_TRACKING_PREFIXES = ("utm_",)
_NO_PROVIDER_MESSAGE = (
    "No search provider configured: add ATHENA_TAVILY_API_KEY; "
    "the Groq key is only for the language model."
)


class SearchError(Exception):
    """Base class for safe search adapter errors."""

    code = "search_failed"
    public_message = "The search request failed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.public_message)
        self.public_message = message or self.public_message


class SearchNotConfiguredError(SearchError):
    code = "search_provider_not_configured"
    public_message = _NO_PROVIDER_MESSAGE


class SearchAuthenticationError(SearchError):
    code = "search_auth_failed"
    public_message = "The search provider rejected its credentials."


class SearchRateLimitError(SearchError):
    code = "search_rate_limited"
    public_message = "The search provider rate limit was reached. Try again later."


class SearchBudgetExhaustedError(SearchError):
    code = "search_budget_exhausted"
    public_message = "The search provider monthly budget limit was reached."


class SearchTimeoutError(SearchError):
    code = "search_timeout"
    public_message = "The search provider timed out."


class SearchUpstreamError(SearchError):
    code = "search_upstream_error"
    public_message = "The search provider returned an invalid response."


def _error_from_code(code: str | None) -> SearchError:
    mapping: dict[str, type[SearchError]] = {
        "search_provider_not_configured": SearchNotConfiguredError,
        "search_auth_failed": SearchAuthenticationError,
        "search_rate_limited": SearchRateLimitError,
        "search_budget_exhausted": SearchBudgetExhaustedError,
        "search_timeout": SearchTimeoutError,
        "search_upstream_error": SearchUpstreamError,
    }
    error_type = mapping.get(str(code or ""), SearchUpstreamError)
    return error_type()


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str
    snippet: str
    domain: str
    published_date: str | None = None
    provider: str = ""
    rank: int = 0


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
    scheme = parsed.scheme.lower()
    host = parsed.hostname.lower()
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        return None
    netloc = host
    if ":" in host and not host.startswith("["):
        netloc = f"[{host}]"
    path = parsed.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    query_items: list[tuple[str, str]] = []
    for key, item_value in parse_qsl(parsed.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered in _TRACKING_PARAMS or any(
            lowered.startswith(prefix) for prefix in _TRACKING_PREFIXES
        ):
            continue
        query_items.append((key, item_value))
    query_items.sort()
    query = urlencode(query_items, doseq=True)
    normalized = urlunparse((scheme, netloc, path, "", query, ""))
    if len(normalized) > 2048:
        return None
    return normalized


def _extract_snippet(item: dict[str, Any]) -> str:
    for key in ("content", "snippet", "description"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value
    highlights = item.get("highlights")
    if isinstance(highlights, list):
        joined = " ".join(
            part.strip() for part in highlights if isinstance(part, str) and part.strip()
        )
        if joined:
            return joined
    text = item.get("text")
    if isinstance(text, str):
        return text
    return ""


def _extract_published_date(item: dict[str, Any]) -> str | None:
    for key in ("published_date", "publishedDate", "date", "published"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:64]
    return None


def _normalize_results(
    raw_results: Any,
    *,
    provider: str = "",
    per_domain_cap: int | None = 2,
) -> list[SearchResult]:
    results: list[SearchResult] = []
    seen: set[str] = set()
    domain_counts: dict[str, int] = {}
    if not isinstance(raw_results, list):
        raise SearchUpstreamError()
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        url = normalize_result_url(item.get("url") or item.get("link"))
        if not url or url in seen:
            continue
        parsed = urlparse(url)
        domain = (parsed.hostname or "").lower()
        if per_domain_cap is not None and per_domain_cap > 0:
            if domain_counts.get(domain, 0) >= per_domain_cap:
                continue
        seen.add(url)
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        results.append(
            SearchResult(
                url=url,
                title=_clean_text(item.get("title"), max_chars=300)
                or (parsed.hostname or url),
                snippet=_clean_text(_extract_snippet(item), max_chars=600),
                domain=domain,
                published_date=_extract_published_date(item),
                provider=provider,
                rank=len(results) + 1,
            )
        )
    return results


def _raise_for_search_status(status_code: int) -> None:
    if status_code in {401, 403}:
        raise SearchAuthenticationError()
    if status_code == 402:
        raise SearchBudgetExhaustedError()
    if status_code == 429:
        raise SearchRateLimitError()
    if status_code >= 500:
        raise SearchUpstreamError(
            "The search provider is temporarily unavailable."
        )
    if status_code >= 400:
        raise SearchUpstreamError("The search provider rejected the request.")


class TavilySearchProvider:
    """Tavily basic search adapter using the official HTTPS endpoint."""

    name = "tavily"
    endpoint = "https://api.tavily.com/search"

    def __init__(
        self,
        *,
        api_key: str | None,
        timeout_seconds: float = 10.0,
        per_domain_cap: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self.timeout_seconds = timeout_seconds
        self.per_domain_cap = per_domain_cap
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
        _raise_for_search_status(response.status_code)
        try:
            body = response.json()
        except ValueError as exc:
            raise SearchUpstreamError() from exc
        if not isinstance(body, dict):
            raise SearchUpstreamError()
        return _normalize_results(
            body.get("results"),
            provider=self.name,
            per_domain_cap=self.per_domain_cap,
        )[:count]


class BraveSearchProvider:
    """Optional Brave Search API adapter using the official HTTPS endpoint."""

    name = "brave"
    endpoint = "https://api.search.brave.com/res/v1/web/search"

    def __init__(
        self,
        *,
        api_key: str | None,
        timeout_seconds: float = 10.0,
        per_domain_cap: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self.timeout_seconds = timeout_seconds
        self.per_domain_cap = per_domain_cap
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
        _raise_for_search_status(response.status_code)
        try:
            body = response.json()
        except ValueError as exc:
            raise SearchUpstreamError() from exc
        if not isinstance(body, dict):
            raise SearchUpstreamError()
        web = body.get("web")
        raw_results = web.get("results") if isinstance(web, dict) else None
        return _normalize_results(
            raw_results,
            provider=self.name,
            per_domain_cap=self.per_domain_cap,
        )[:count]


class ExaSearchProvider:
    """Exa search adapter (POST /search with x-api-key authentication)."""

    name = "exa"
    endpoint = "https://api.exa.ai/search"

    def __init__(
        self,
        *,
        api_key: str | None,
        timeout_seconds: float = 10.0,
        per_domain_cap: int = 2,
        endpoint: str = endpoint,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self.timeout_seconds = timeout_seconds
        self.per_domain_cap = per_domain_cap
        self.endpoint = endpoint
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return self._api_key is not None

    @property
    def privacy_note(self) -> str:
        return (
            "Search queries are sent from this device to the Exa API. "
            "Exa free accounts start with limited credits; review current "
            "free-tier limits and data handling terms before enabling live search."
        )

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        if not self._api_key:
            raise SearchNotConfiguredError()
        cleaned_query = normalize_search_query(query)
        count = max(1, min(int(max_results), 10))
        headers = {
            "x-api-key": self._api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = {
            "query": cleaned_query,
            "numResults": count,
            "type": "auto",
            "contents": {"highlights": True},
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
        _raise_for_search_status(response.status_code)
        try:
            body = response.json()
        except ValueError as exc:
            raise SearchUpstreamError() from exc
        if not isinstance(body, dict):
            raise SearchUpstreamError()
        return _normalize_results(
            body.get("results"),
            provider=self.name,
            per_domain_cap=self.per_domain_cap,
        )[:count]


class SearXNGSearchProvider:
    """Self-hosted SearXNG JSON API adapter (loopback/private URL only)."""

    name = "searxng"

    def __init__(
        self,
        *,
        base_url: str | None,
        timeout_seconds: float = 10.0,
        per_domain_cap: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        raw = base_url.strip().rstrip("/") if isinstance(base_url, str) else ""
        if raw:
            try:
                raw = validate_searxng_base_url(raw)
            except ValueError:
                raw = ""
        self.base_url = raw
        self.timeout_seconds = timeout_seconds
        self.per_domain_cap = per_domain_cap
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url)

    @property
    def privacy_note(self) -> str:
        return (
            "Search queries are sent to the configured self-hosted SearXNG "
            "instance on a loopback or private network address. SearXNG must "
            "have JSON output enabled in its settings."
        )

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        if not self.base_url:
            raise SearchNotConfiguredError()
        cleaned_query = normalize_search_query(query)
        count = max(1, min(int(max_results), 10))
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self._transport,
            ) as client:
                response = await client.get(
                    f"{self.base_url}/search",
                    params={
                        "q": cleaned_query,
                        "format": "json",
                        "language": "en",
                    },
                )
        except httpx.TimeoutException as exc:
            raise SearchTimeoutError() from exc
        except httpx.RequestError as exc:
            raise SearchUpstreamError(
                "Could not reach the search provider."
            ) from exc
        _raise_for_search_status(response.status_code)
        try:
            body = response.json()
        except ValueError as exc:
            raise SearchUpstreamError(
                "The SearXNG instance did not return JSON; enable JSON output."
            ) from exc
        if not isinstance(body, dict):
            raise SearchUpstreamError()
        return _normalize_results(
            body.get("results"),
            provider=self.name,
            per_domain_cap=self.per_domain_cap,
        )[:count]


class SearchChain:
    """Ordered search providers with cache, quotas, circuit breaker and fallback."""

    name = "search_chain"

    def __init__(
        self,
        *,
        providers: list[SearchProvider],
        settings: Settings,
        repository: Any,
        budgets: dict[str, int] | None = None,
    ) -> None:
        self.providers = providers
        self.settings = settings
        self.repository = repository
        self.budgets = dict(
            budgets
            or {
                "tavily": settings.tavily_monthly_budget,
                "exa": settings.exa_monthly_budget,
                "searxng": settings.searxng_monthly_budget,
                "brave": 0,
            }
        )
        self.last_provider: str | None = None

    @property
    def configured_providers(self) -> list[SearchProvider]:
        return [provider for provider in self.providers if provider.is_configured]

    @property
    def is_configured(self) -> bool:
        return bool(self.configured_providers)

    @property
    def name(self) -> str:
        if self.last_provider:
            return self.last_provider
        configured = self.configured_providers
        if len(configured) == 1:
            return configured[0].name
        if configured:
            return "search_chain"
        return "none"

    @property
    def privacy_note(self) -> str:
        configured = self.configured_providers
        if len(configured) == 1:
            return configured[0].privacy_note
        if configured:
            return (
                "Queries may be sent to any configured search provider in "
                "order: " + ", ".join(provider.name for provider in configured) + "."
            )
        return _NO_PROVIDER_MESSAGE

    def _cache_key(self, query: str, max_results: int) -> str:
        order = ",".join(provider.name for provider in self.providers)
        raw = f"search:{query.lower()}:{max_results}:{order}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _is_recency_query(self, query: str) -> bool:
        return bool(_RECENCY_RE.search(query))

    def _budget_remaining(self, provider_name: str) -> int | None:
        budget = int(self.budgets.get(provider_name, 0) or 0)
        if budget <= 0:
            return None
        counts = self.repository.usage_counts(provider_name)
        return max(0, budget - int(counts.get("month", 0)))

    def _quota_allows(self, provider_name: str) -> bool:
        budget = int(self.budgets.get(provider_name, 0) or 0)
        if budget <= 0:
            # Still count usage when no cap is configured.
            return True
        counts = self.repository.usage_counts(provider_name)
        used = int(counts.get("month", 0))
        soft_limit = max(1, int(budget * 0.9))
        return used < soft_limit

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        payload = await self.search_detailed(query, max_results=max_results)
        return list(payload["results"])

    async def search_detailed(
        self,
        query: str,
        *,
        max_results: int = 5,
        bypass_cache: bool = False,
    ) -> dict[str, Any]:
        cleaned_query = normalize_search_query(query)
        count = max(1, min(int(max_results), 10))
        cache_key = self._cache_key(cleaned_query, count)
        bypass = bypass_cache or bool(
            getattr(self.settings, "search_cache_bypass", False)
        )
        if not bypass:
            cached = self.repository.get_cache(cache_key)
            if isinstance(cached, dict) and isinstance(cached.get("results"), list):
                results = [
                    SearchResult(
                        url=str(item.get("url") or ""),
                        title=str(item.get("title") or ""),
                        snippet=str(item.get("snippet") or ""),
                        domain=str(item.get("domain") or ""),
                        published_date=item.get("published_date"),
                        provider=str(item.get("provider") or "cache"),
                        rank=int(item.get("rank") or index + 1),
                    )
                    for index, item in enumerate(cached["results"])
                    if isinstance(item, dict) and item.get("url")
                ]
                serving = str(cached.get("provider") or "cache")
                self.last_provider = serving
                logger.info(
                    "search_completed",
                    extra={
                        "fields": {
                            "provider": serving,
                            "result_count": len(results),
                            "cache_hit": True,
                            "duration_ms": 0,
                        }
                    },
                )
                return {
                    "results": results[:count],
                    "provider": serving,
                    "cache_hit": True,
                }
            failure_key = f"{cache_key}:failure"
            failure = self.repository.get_cache(failure_key)
            if isinstance(failure, dict) and failure.get("error_code"):
                raise _error_from_code(str(failure.get("error_code")))

        configured = self.configured_providers
        if not configured:
            raise SearchNotConfiguredError()

        started = time.perf_counter()
        last_error: SearchError | None = None
        attempted = False
        for provider in configured:
            circuit = self.repository.circuit_status(provider.name)
            if circuit.get("open"):
                continue
            if not self._quota_allows(provider.name):
                last_error = SearchBudgetExhaustedError()
                self._record_failure(provider.name, last_error.code)
                continue
            attempted = True
            provider_started = time.perf_counter()
            try:
                results = await provider.search(cleaned_query, max_results=count)
            except SearchError as exc:
                last_error = exc
                self._record_failure(provider.name, exc.code)
                logger.warning(
                    "search_provider_failed",
                    extra={
                        "fields": {
                            "provider": provider.name,
                            "error_code": exc.code,
                            "duration_ms": round(
                                (time.perf_counter() - provider_started) * 1000
                            ),
                        }
                    },
                )
                continue
            except Exception:
                last_error = SearchUpstreamError()
                self._record_failure(provider.name, last_error.code)
                logger.warning(
                    "search_provider_failed",
                    extra={
                        "fields": {
                            "provider": provider.name,
                            "error_code": last_error.code,
                            "duration_ms": round(
                                (time.perf_counter() - provider_started) * 1000
                            ),
                        }
                    },
                )
                continue
            self.repository.record_provider_success(provider.name)
            self.repository.increment_usage(provider.name)
            self.last_provider = provider.name
            if not bypass:
                recency = self._is_recency_query(cleaned_query)
                ttl_minutes = (
                    self.settings.search_cache_recency_ttl_minutes
                    if recency
                    else self.settings.search_cache_ttl_minutes
                )
                cache_value = {
                    "provider": provider.name,
                    "results": [
                        {
                            "url": item.url,
                            "title": item.title,
                            "snippet": item.snippet,
                            "domain": item.domain,
                            "published_date": item.published_date,
                            "provider": item.provider or provider.name,
                            "rank": item.rank or index + 1,
                        }
                        for index, item in enumerate(results)
                    ],
                }
                self.repository.set_cache(
                    cache_key,
                    "search",
                    cache_value,
                    ttl_seconds=int(ttl_minutes * 60),
                    max_entries=self.settings.search_cache_max_entries,
                    max_value_chars=self.settings.search_cache_max_value_chars,
                )
            logger.info(
                "search_completed",
                extra={
                    "fields": {
                        "provider": provider.name,
                        "result_count": len(results),
                        "cache_hit": False,
                        "duration_ms": round(
                            (time.perf_counter() - started) * 1000
                        ),
                    }
                },
            )
            return {
                "results": results[:count],
                "provider": provider.name,
                "cache_hit": False,
            }

        if last_error is None:
            last_error = SearchNotConfiguredError()
        if attempted and int(self.settings.search_negative_cache_seconds) > 0:
            self.repository.set_cache(
                f"{cache_key}:failure",
                "search_failure",
                {"error_code": last_error.code},
                ttl_seconds=int(self.settings.search_negative_cache_seconds),
                max_entries=self.settings.search_cache_max_entries,
                max_value_chars=self.settings.search_cache_max_value_chars,
            )
        raise last_error

    def _record_failure(self, provider_name: str, error_code: str) -> None:
        self.repository.record_provider_failure(
            provider_name,
            error_code,
            failure_threshold=self.settings.search_circuit_failure_threshold,
            cooldown_seconds=self.settings.search_circuit_cooldown_seconds,
        )

    def usage_payload(self) -> dict[str, Any]:
        providers_payload: list[dict[str, Any]] = []
        last_error: dict[str, Any] | None = None
        for provider in self.providers:
            budget = int(self.budgets.get(provider.name, 0) or 0)
            counts = self.repository.usage_counts(provider.name)
            used_month = int(counts.get("month", 0))
            remaining = None if budget <= 0 else max(0, budget - used_month)
            soft_limit = None if budget <= 0 else max(1, int(budget * 0.9))
            circuit = self.repository.circuit_status(provider.name)
            providers_payload.append(
                {
                    "name": provider.name,
                    "configured": bool(provider.is_configured),
                    "privacy_note": provider.privacy_note,
                    "budget_monthly": budget if budget > 0 else None,
                    "used_day": int(counts.get("day", 0)),
                    "used_month": used_month,
                    "remaining_month": remaining,
                    "soft_limit_reached": bool(
                        soft_limit is not None and used_month >= soft_limit
                    ),
                    "circuit": circuit,
                }
            )
            if circuit.get("last_error_code") and circuit.get("last_error_at"):
                if last_error is None or str(circuit["last_error_at"]) > str(
                    last_error.get("at") or ""
                ):
                    last_error = {
                        "provider": provider.name,
                        "code": circuit.get("last_error_code"),
                        "at": circuit.get("last_error_at"),
                    }
        return {
            "order": [provider.name for provider in self.providers],
            "configured": self.is_configured,
            "providers": providers_payload,
            "cache": self.repository.cache_stats(),
            "last_error": last_error,
        }


def build_search_provider(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    repository: Any | None = None,
) -> SearchProvider:
    """Build the configured search adapter chain without network requests."""
    if repository is None:
        from backend.app.db import Database
        from backend.app.search_repository import SearchRepository

        repository = SearchRepository(Database(settings.database_path))
    order = settings.effective_search_provider_order
    adapters: list[SearchProvider] = []
    cap = settings.search_per_domain_cap
    for name in order:
        if name == "tavily":
            adapters.append(
                TavilySearchProvider(
                    api_key=settings.tavily_search_api_key,
                    timeout_seconds=settings.search_timeout_seconds,
                    per_domain_cap=cap,
                    transport=transport,
                )
            )
        elif name == "brave":
            adapters.append(
                BraveSearchProvider(
                    api_key=settings.brave_search_api_key_value,
                    timeout_seconds=settings.search_timeout_seconds,
                    per_domain_cap=cap,
                    transport=transport,
                )
            )
        elif name == "exa":
            adapters.append(
                ExaSearchProvider(
                    api_key=settings.exa_search_api_key,
                    timeout_seconds=settings.search_timeout_seconds,
                    per_domain_cap=cap,
                    transport=transport,
                )
            )
        elif name == "searxng":
            adapters.append(
                SearXNGSearchProvider(
                    base_url=settings.searxng_base_url or None,
                    timeout_seconds=settings.search_timeout_seconds,
                    per_domain_cap=cap,
                    transport=transport,
                )
            )
    return SearchChain(
        providers=adapters,
        settings=settings,
        repository=repository,
    )
