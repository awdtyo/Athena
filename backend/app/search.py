"""Replaceable web search provider adapters with a quota-aware fallback chain."""

from __future__ import annotations

import hashlib
import inspect
import ipaddress
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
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


class SearchInvalidRequestError(SearchError):
    code = "search_invalid_request"
    public_message = "The search request options are invalid."


def _error_from_code(code: str | None) -> SearchError:
    mapping: dict[str, type[SearchError]] = {
        "search_provider_not_configured": SearchNotConfiguredError,
        "search_auth_failed": SearchAuthenticationError,
        "search_rate_limited": SearchRateLimitError,
        "search_budget_exhausted": SearchBudgetExhaustedError,
        "search_timeout": SearchTimeoutError,
        "search_upstream_error": SearchUpstreamError,
        "search_invalid_request": SearchInvalidRequestError,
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


@dataclass(frozen=True)
class SearchOptions:
    """Validated, provider-neutral search filters."""

    domains: tuple[str, ...] = ()
    freshness: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    topic: str | None = None
    language: str | None = None
    region: str | None = None

    def is_empty(self) -> bool:
        return not (
            self.domains
            or self.freshness
            or self.start_date
            or self.end_date
            or self.topic
            or self.language
            or self.region
        )

    def public_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "domains": list(self.domains),
            "freshness": self.freshness,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "topic": self.topic,
            "language": self.language,
            "region": self.region,
        }
        return payload

    def cache_fragment(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if self.domains:
            payload["domains"] = list(self.domains)
        for key in ("freshness", "start_date", "end_date", "topic", "language", "region"):
            value = getattr(self, key)
            if value:
                payload[key] = value
        return payload


_SITE_RE = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$")
_REGION_RE = re.compile(r"^[A-Za-z]{2}$")
_MAX_DOMAINS = 5
_FRESHNESS_VALUES = frozenset({"day", "week", "month", "year"})
_TOPIC_VALUES = frozenset({"general", "news"})

_SEARCH_CAPABILITIES: dict[str, dict[str, bool]] = {
    "tavily": {
        "site": True,
        "freshness": True,
        "date_range": True,
        "topic": True,
        "language": False,
        "region": False,
    },
    "exa": {
        "site": True,
        "freshness": True,
        "date_range": True,
        "topic": True,
        "language": False,
        "region": False,
    },
    "brave": {
        "site": True,
        "freshness": True,
        "date_range": False,
        "topic": False,
        "language": True,
        "region": True,
    },
    "searxng": {
        "site": True,
        "freshness": True,
        "date_range": False,
        "topic": True,
        "language": True,
        "region": False,
    },
}


def provider_capabilities(provider: Any) -> dict[str, bool]:
    explicit = getattr(provider, "capabilities", None)
    if isinstance(explicit, dict):
        return {str(key): bool(value) for key, value in explicit.items()}
    name = str(getattr(provider, "name", "") or "")
    if name in _SEARCH_CAPABILITIES:
        return dict(_SEARCH_CAPABILITIES[name])
    return {
        "site": False,
        "freshness": False,
        "date_range": False,
        "topic": False,
        "language": False,
        "region": False,
    }


def normalize_domain(value: Any) -> str:
    """Normalize and validate a public site/domain filter."""
    if not isinstance(value, str):
        raise ValueError("Site must be a domain name such as example.org.")
    cleaned = value.strip().lower().rstrip(".")
    if not cleaned:
        raise ValueError("Site must not be empty.")
    if len(cleaned) > 253:
        raise ValueError("Site domain is too long.")
    if any(
        token in cleaned
        for token in ("://", "/", "\\", "@", "*", "?", "#", ":", " ", "\t", "\n")
    ):
        raise ValueError(
            "Site must be a bare domain name without a scheme, path, port or wildcard."
        )
    if cleaned == "localhost" or cleaned.endswith(".localhost"):
        raise ValueError("Site must be a public domain, not localhost.")
    try:
        ipaddress.ip_address(cleaned.strip("[]"))
    except ValueError:
        pass
    else:
        raise ValueError("Site must be a domain name, not an IP address.")
    try:
        ascii_domain = cleaned.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError("Site is not a valid domain name.") from exc
    if len(ascii_domain) > 253 or "." not in ascii_domain:
        raise ValueError("Site must be a domain with a valid suffix, such as example.org.")
    labels = ascii_domain.split(".")
    if len(labels) < 2:
        raise ValueError("Site must be a domain with a valid suffix, such as example.org.")
    for label in labels:
        if (
            not label
            or len(label) > 63
            or label.startswith("-")
            or label.endswith("-")
        ):
            raise ValueError("Site is not a valid domain name.")
    tld = labels[-1]
    if len(tld) < 2 or not tld.isalpha():
        raise ValueError("Site must be a domain with an alphabetic suffix, such as example.org.")
    if not all(re.fullmatch(r"[a-z0-9-]+", label) for label in labels):
        raise ValueError("Site is not a valid domain name.")
    if len(labels) == 2 and labels[-1] == "localhost":
        raise ValueError("Site must be a public domain, not localhost.")
    return ascii_domain


def normalize_domains(site: Any = None, domains: Any = None) -> tuple[str, ...]:
    values: list[Any] = []
    if site is not None:
        if not isinstance(site, str):
            raise ValueError("Site must be a domain name such as example.org.")
        if site.strip():
            values.append(site)
    if domains is not None:
        if isinstance(domains, str) or not isinstance(domains, (list, tuple)):
            raise ValueError("Domains must be a list of domain names.")
        values.extend(domains)
    normalized: list[str] = []
    for value in values:
        domain = normalize_domain(value)
        if domain not in normalized:
            normalized.append(domain)
    if len(normalized) > _MAX_DOMAINS:
        raise ValueError(f"At most {_MAX_DOMAINS} site domains may be specified.")
    return tuple(normalized)


def _normalize_date(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{label} must use YYYY-MM-DD format.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _DATE_RE.match(cleaned):
        raise ValueError(f"{label} must use YYYY-MM-DD format.")
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"{label} must be a valid calendar date.") from exc
    return cleaned


def build_search_options(
    *,
    site: Any = None,
    domains: Any = None,
    freshness: Any = None,
    start_date: Any = None,
    end_date: Any = None,
    topic: Any = None,
    language: Any = None,
    region: Any = None,
) -> SearchOptions:
    """Validate search options; raises ValueError with a safe message."""
    normalized_domains = normalize_domains(site, domains)
    freshness_value: str | None = None
    if freshness is not None:
        if not isinstance(freshness, str):
            raise ValueError("Freshness must be day, week, month or year.")
        freshness_value = freshness.strip().lower() or None
        if freshness_value is not None and freshness_value not in _FRESHNESS_VALUES:
            raise ValueError("Freshness must be day, week, month or year.")
    start_value = _normalize_date(start_date, "Start date")
    end_value = _normalize_date(end_date, "End date")
    if start_value and end_value and start_value > end_value:
        raise ValueError("Start date must not be after end date.")
    topic_value: str | None = None
    if topic is not None:
        if not isinstance(topic, str):
            raise ValueError("Topic must be general or news.")
        topic_value = topic.strip().lower() or None
        if topic_value is not None and topic_value not in _TOPIC_VALUES:
            raise ValueError("Topic must be general or news.")
    language_value: str | None = None
    if language is not None:
        if not isinstance(language, str):
            raise ValueError("Language must be a language code such as en or en-US.")
        language_value = language.strip().replace("_", "-").lower() or None
        if language_value is not None and not _LANGUAGE_RE.match(language_value):
            raise ValueError("Language must be a language code such as en or en-US.")
    region_value: str | None = None
    if region is not None:
        if not isinstance(region, str):
            raise ValueError("Region must be a two-letter country code such as US.")
        region_value = region.strip().upper() or None
        if region_value is not None and not _REGION_RE.match(region_value):
            raise ValueError("Region must be a two-letter country code such as US.")
    return SearchOptions(
        domains=normalized_domains,
        freshness=freshness_value,
        start_date=start_value,
        end_date=end_value,
        topic=topic_value,
        language=language_value,
        region=region_value,
    )


def apply_site_scope(query: str, domains: tuple[str, ...] | list[str]) -> str:
    """Add site: filters to a query for providers without a native domain option."""
    if not domains:
        return query
    terms = [f"site:{domain}" for domain in domains]
    scope = terms[0] if len(terms) == 1 else "(" + " OR ".join(terms) + ")"
    return normalize_search_query(f"{scope} {query}", max_chars=500)


def _freshness_start_date(freshness: str, *, now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    days = {"day": 1, "week": 7, "month": 30, "year": 365}[freshness]
    return (current - timedelta(days=days)).strftime("%Y-%m-%d")


def prepare_provider_search(
    provider: Any,
    query: str,
    max_results: int,
    options: SearchOptions,
) -> tuple[str, dict[str, Any], list[str]]:
    """Map provider-neutral options onto a provider's supported kwargs."""
    if options.is_empty():
        return query, {}, []
    try:
        parameters = inspect.signature(provider.search).parameters
    except (TypeError, ValueError):
        parameters = {}
    has_var_kwargs = any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )
    supported = set(parameters.keys())

    def accepts(name: str) -> bool:
        return has_var_kwargs or name in supported

    call_query = query
    kwargs: dict[str, Any] = {}
    warnings: list[str] = []
    provider_name = str(getattr(provider, "name", "search provider"))
    if options.domains:
        if accepts("domains"):
            kwargs["domains"] = list(options.domains)
        else:
            try:
                call_query = apply_site_scope(query, options.domains)
            except ValueError as exc:
                raise ValueError(str(exc)) from exc
            warnings.append(
                f"{provider_name} does not support native site scoping; "
                "site: terms were added to the query."
            )
    if options.start_date or options.end_date:
        if accepts("start_date") or accepts("end_date"):
            if options.start_date and accepts("start_date"):
                kwargs["start_date"] = options.start_date
            elif options.start_date:
                warnings.append(
                    f"{provider_name} does not support a start date filter; it was ignored."
                )
            if options.end_date and accepts("end_date"):
                kwargs["end_date"] = options.end_date
            elif options.end_date:
                warnings.append(
                    f"{provider_name} does not support an end date filter; it was ignored."
                )
        elif options.freshness and accepts("freshness"):
            kwargs["freshness"] = options.freshness
            warnings.append(
                f"{provider_name} does not support explicit date ranges; "
                "the freshness filter was used instead."
            )
        else:
            warnings.append(
                f"{provider_name} does not support date filters; they were ignored."
            )
    elif options.freshness:
        if accepts("freshness"):
            kwargs["freshness"] = options.freshness
        else:
            warnings.append(
                f"{provider_name} does not support freshness filters; it was ignored."
            )
    if options.topic:
        if accepts("topic"):
            kwargs["topic"] = options.topic
        else:
            warnings.append(
                f"{provider_name} does not support topic filters; it was ignored."
            )
    if options.language:
        if accepts("language"):
            kwargs["language"] = options.language
        else:
            warnings.append(
                f"{provider_name} does not support language filters; it was ignored."
            )
    if options.region:
        if accepts("region"):
            kwargs["region"] = options.region
        else:
            warnings.append(
                f"{provider_name} does not support region filters; it was ignored."
            )
    return call_query, kwargs, warnings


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


def _title_dedupe_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def _normalize_results(
    raw_results: Any,
    *,
    provider: str = "",
    per_domain_cap: int | None = 2,
) -> list[SearchResult]:
    results: list[SearchResult] = []
    seen: set[str] = set()
    seen_titles: set[tuple[str, str]] = set()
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
        title = _clean_text(item.get("title"), max_chars=300) or (
            parsed.hostname or url
        )
        title_key = _title_dedupe_key(title)
        if len(title_key) >= 12 and (domain, title_key) in seen_titles:
            continue
        seen.add(url)
        if len(title_key) >= 12:
            seen_titles.add((domain, title_key))
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        results.append(
            SearchResult(
                url=url,
                title=title,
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
    capabilities = _SEARCH_CAPABILITIES["tavily"]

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

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        domains: list[str] | tuple[str, ...] | None = None,
        freshness: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        topic: str | None = None,
        language: str | None = None,
        region: str | None = None,
    ) -> list[SearchResult]:
        if not self._api_key:
            raise SearchNotConfiguredError()
        cleaned_query = normalize_search_query(query)
        count = max(1, min(int(max_results), 10))
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload: dict[str, Any] = {
            "query": cleaned_query,
            "max_results": count,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
        if domains:
            payload["include_domains"] = list(domains)
        if start_date or end_date:
            if start_date:
                payload["start_date"] = start_date
            if end_date:
                payload["end_date"] = end_date
        elif freshness:
            payload["time_range"] = freshness
        if topic:
            payload["topic"] = topic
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
    capabilities = _SEARCH_CAPABILITIES["brave"]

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

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        domains: list[str] | tuple[str, ...] | None = None,
        freshness: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        topic: str | None = None,
        language: str | None = None,
        region: str | None = None,
    ) -> list[SearchResult]:
        if not self._api_key:
            raise SearchNotConfiguredError()
        cleaned_query = normalize_search_query(query)
        if domains:
            cleaned_query = apply_site_scope(cleaned_query, tuple(domains))
        count = max(1, min(int(max_results), 10))
        headers = {
            "X-Subscription-Token": self._api_key,
            "Accept": "application/json",
        }
        params: dict[str, Any] = {"q": cleaned_query, "count": count}
        freshness_map = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}
        if freshness and freshness in freshness_map:
            params["freshness"] = freshness_map[freshness]
        if language:
            params["search_lang"] = language
        if region:
            params["country"] = region
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self._transport,
            ) as client:
                response = await client.get(
                    self.endpoint,
                    headers=headers,
                    params=params,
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
    capabilities = _SEARCH_CAPABILITIES["exa"]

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

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        domains: list[str] | tuple[str, ...] | None = None,
        freshness: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        topic: str | None = None,
        language: str | None = None,
        region: str | None = None,
    ) -> list[SearchResult]:
        if not self._api_key:
            raise SearchNotConfiguredError()
        cleaned_query = normalize_search_query(query)
        count = max(1, min(int(max_results), 10))
        headers = {
            "x-api-key": self._api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload: dict[str, Any] = {
            "query": cleaned_query,
            "numResults": count,
            "type": "auto",
            "contents": {"highlights": True},
        }
        if domains:
            payload["includeDomains"] = list(domains)
        effective_start = start_date
        if not effective_start and not end_date and freshness:
            effective_start = _freshness_start_date(freshness)
        if effective_start:
            payload["startPublishedDate"] = f"{effective_start}T00:00:00.000Z"
        if end_date:
            payload["endPublishedDate"] = f"{end_date}T23:59:59.999Z"
        if topic == "news":
            payload["category"] = "news"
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
    capabilities = _SEARCH_CAPABILITIES["searxng"]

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

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        domains: list[str] | tuple[str, ...] | None = None,
        freshness: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        topic: str | None = None,
        language: str | None = None,
        region: str | None = None,
    ) -> list[SearchResult]:
        if not self.base_url:
            raise SearchNotConfiguredError()
        cleaned_query = normalize_search_query(query)
        if domains:
            cleaned_query = apply_site_scope(cleaned_query, tuple(domains))
        count = max(1, min(int(max_results), 10))
        params: dict[str, Any] = {
            "q": cleaned_query,
            "format": "json",
            "language": language or "en",
        }
        if freshness:
            params["time_range"] = freshness
        if topic == "news":
            params["categories"] = "news"
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self._transport,
            ) as client:
                response = await client.get(
                    f"{self.base_url}/search",
                    params=params,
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

    def _cache_key(
        self, query: str, max_results: int, options: SearchOptions | None = None
    ) -> str:
        order = ",".join(provider.name for provider in self.providers)
        raw = f"search:{query.lower()}:{max_results}:{order}"
        if options is not None and not options.is_empty():
            fragment = json.dumps(
                options.cache_fragment(), sort_keys=True, separators=(",", ":")
            )
            raw = f"{raw}:{fragment}"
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
        site: str | None = None,
        domains: list[str] | tuple[str, ...] | None = None,
        freshness: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        topic: str | None = None,
        language: str | None = None,
        region: str | None = None,
    ) -> dict[str, Any]:
        cleaned_query = normalize_search_query(query)
        count = max(1, min(int(max_results), 10))
        try:
            options = build_search_options(
                site=site,
                domains=domains,
                freshness=freshness,
                start_date=start_date,
                end_date=end_date,
                topic=topic,
                language=language,
                region=region,
            )
        except ValueError as exc:
            raise SearchInvalidRequestError(str(exc)) from exc
        cache_key = self._cache_key(cleaned_query, count, options)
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
                cached_warnings = cached.get("warnings")
                return {
                    "results": results[:count],
                    "provider": serving,
                    "cache_hit": True,
                    "filters": options.public_payload(),
                    "warnings": (
                        [str(item) for item in cached_warnings]
                        if isinstance(cached_warnings, list)
                        else []
                    ),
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
                call_query, provider_kwargs, provider_warnings = (
                    prepare_provider_search(provider, cleaned_query, count, options)
                )
            except ValueError as exc:
                raise SearchInvalidRequestError(str(exc)) from exc
            try:
                results = await provider.search(
                    call_query, max_results=count, **provider_kwargs
                )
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
                    "warnings": provider_warnings,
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
                "filters": options.public_payload(),
                "warnings": provider_warnings,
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
                    "capabilities": provider_capabilities(provider),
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
            "chat_tools_enabled": bool(
                getattr(self.settings, "chat_tools_enabled", False)
            ),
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
