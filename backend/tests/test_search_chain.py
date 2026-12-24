"""Search provider adapters, chain fallback, quotas, cache and usage tests."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.config import validate_searxng_base_url
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.search import (
    ExaSearchProvider,
    SearchAuthenticationError,
    SearchBudgetExhaustedError,
    SearchChain,
    SearchNotConfiguredError,
    SearchRateLimitError,
    SearchResult,
    SearchTimeoutError,
    SearchUpstreamError,
    SearXNGSearchProvider,
    normalize_result_url,
)
from backend.app.search_repository import SearchRepository
from backend.tests.helpers import MockProvider, login, make_settings
from backend.tests.phase6_helpers import FakeWebFetcher

REPO_ROOT = Path(__file__).resolve().parents[2]


def _exa_handler(request: httpx.Request) -> httpx.Response:
    assert request.url == "https://api.exa.ai/search"
    assert request.method == "POST"
    assert request.headers["x-api-key"] == "synthetic-exa-key"
    body = json.loads(request.content)
    assert body == {
        "query": "synthetic query",
        "numResults": 5,
        "type": "auto",
        "contents": {"highlights": True},
    }
    return httpx.Response(
        200,
        json={
            "results": [
                {
                    "title": "Example A",
                    "url": "https://Example.org/a/?utm_source=news&utm_medium=x#frag",
                    "publishedDate": "2026-12-01T00:00:00Z",
                    "highlights": ["Highlighted sentence A."],
                    "text": "Body A.",
                },
                {
                    "title": "Duplicate A",
                    "url": "https://example.org/a",
                    "highlights": ["Duplicate."],
                },
                {
                    "title": "Example B",
                    "url": "https://example.org/b?b=2&a=1",
                    "text": "Body B.",
                },
                {
                    "title": "Example C capped",
                    "url": "https://example.org/c",
                    "text": "Body C.",
                },
                {
                    "title": "Other domain",
                    "url": "https://other.example/d",
                    "text": "Body D.",
                },
                {"title": "Bad scheme", "url": "javascript:alert(1)"},
            ]
        },
    )


def test_exa_adapter_sends_documented_request_and_normalizes_results():
    provider = ExaSearchProvider(
        api_key="synthetic-exa-key",
        transport=httpx.MockTransport(_exa_handler),
    )
    results = asyncio.run(provider.search("  synthetic   query ", max_results=5))
    assert [result.url for result in results] == [
        "https://example.org/a",
        "https://example.org/b?a=1&b=2",
        "https://other.example/d",
    ]
    assert results[0].title == "Example A"
    assert results[0].published_date == "2026-12-01T00:00:00Z"
    assert results[0].provider == "exa"
    assert results[0].snippet == "Highlighted sentence A."
    assert results[1].snippet == "Body B."
    assert results[2].domain == "other.example"
    assert results[2].rank == 3
    assert "Exa" in provider.privacy_note


def test_searxng_adapter_uses_local_json_endpoint_and_maps_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1"
        assert request.url.path == "/search"
        assert request.url.params["q"] == "synthetic query"
        assert request.url.params["format"] == "json"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "Local result",
                        "url": "https://result.example/page",
                        "content": "Local snippet.",
                        "publishedDate": "2026-12-02",
                    }
                ]
            },
        )

    provider = SearXNGSearchProvider(
        base_url="http://127.0.0.1:8888",
        transport=httpx.MockTransport(handler),
    )
    assert provider.is_configured is True
    results = asyncio.run(provider.search("synthetic query", max_results=3))
    assert [result.url for result in results] == ["https://result.example/page"]
    assert results[0].snippet == "Local snippet."
    assert results[0].published_date == "2026-12-02"
    assert results[0].provider == "searxng"

    def non_json_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    non_json = SearXNGSearchProvider(
        base_url="http://127.0.0.1:8888",
        transport=httpx.MockTransport(non_json_handler),
    )
    with pytest.raises(SearchUpstreamError) as caught:
        asyncio.run(non_json.search("synthetic query"))
    assert "JSON" in caught.value.public_message

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("synthetic timeout", request=request)

    timing_out = SearXNGSearchProvider(
        base_url="http://127.0.0.1:8888",
        transport=httpx.MockTransport(timeout_handler),
    )
    with pytest.raises(SearchTimeoutError):
        asyncio.run(timing_out.search("synthetic query"))

    for status, error_type in [
        (401, SearchAuthenticationError),
        (402, SearchBudgetExhaustedError),
        (429, SearchRateLimitError),
        (503, SearchUpstreamError),
    ]:
        error_provider = SearXNGSearchProvider(
            base_url="http://127.0.0.1:8888",
            transport=httpx.MockTransport(
                lambda request, code=status: httpx.Response(code)
            ),
        )
        with pytest.raises(error_type):
            asyncio.run(error_provider.search("synthetic query"))


def test_searxng_url_validator_allows_only_loopback_or_private_hosts():
    assert (
        validate_searxng_base_url("http://127.0.0.1:8888/") == "http://127.0.0.1:8888"
    )
    assert (
        validate_searxng_base_url("http://localhost:8080/searxng/")
        == "http://localhost:8080/searxng"
    )
    assert validate_searxng_base_url("https://[::1]:8443") == "https://[::1]:8443"
    assert (
        validate_searxng_base_url("http://192.168.1.20:8888") == "http://192.168.1.20:8888"
    )
    assert validate_searxng_base_url("") == ""
    for bad in [
        "https://8.8.8.8",
        "http://user:pass@127.0.0.1:8888",
        "http://127.0.0.1:8888/?format=json",
        "http://127.0.0.1:8888/#frag",
        "http://127.0.0.1:8888/../admin",
        "ftp://127.0.0.1:8888",
        "not a url",
    ]:
        with pytest.raises(ValueError):
            validate_searxng_base_url(bad)


def test_normalize_result_url_strips_tracking_and_default_ports():
    assert (
        normalize_result_url(
            "HTTPS://Example.org:443/a/?utm_source=x&keep=2&fbclid=y#frag"
        )
        == "https://example.org/a?keep=2"
    )
    assert normalize_result_url("http://example.org/") == "http://example.org/"
    assert normalize_result_url("https://user:pass@example.org/") is None
    assert normalize_result_url("https://example.org:8443/") is None
    assert normalize_result_url("not-a-url") is None


class StubProvider:
    def __init__(
        self,
        name: str,
        *,
        results: list[SearchResult] | None = None,
        error: Exception | None = None,
        configured: bool = True,
    ) -> None:
        self.name = name
        self.results = list(results or [])
        self.error = error
        self._configured = configured
        self.calls: list[dict] = []

    @property
    def is_configured(self) -> bool:
        return self._configured

    @property
    def privacy_note(self) -> str:
        return f"Synthetic {self.name} privacy note."

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        self.calls.append({"query": query, "max_results": max_results})
        if self.error is not None:
            raise self.error
        return self.results[:max_results]


def _result(url: str, title: str = "Synthetic") -> SearchResult:
    host = url.split("/")[2]
    return SearchResult(
        url=url, title=title, snippet="Synthetic snippet.", domain=host,
        provider="stub", rank=1,
    )


def _chain(tmp_path: Path, providers: list[StubProvider], **overrides):
    db = Database(tmp_path / "chain.sqlite3")
    db.initialize()
    repo = SearchRepository(db)
    settings = make_settings(tmp_path, **overrides)
    chain = SearchChain(providers=providers, settings=settings, repository=repo)
    return chain, repo, settings, db


def test_search_chain_falls_back_caches_and_records_usage(tmp_path):
    unconfigured = StubProvider("brave", configured=False)
    failing = StubProvider("tavily", error=SearchAuthenticationError())
    working = StubProvider(
        "exa", results=[_result("https://example.org/a", "Result A")]
    )
    chain, repo, _settings, _db = _chain(
        tmp_path, [unconfigured, failing, working], search_negative_cache_seconds=0
    )

    async def run():
        first = await chain.search_detailed("synthetic query", max_results=5)
        second = await chain.search_detailed("synthetic query", max_results=5)
        third = await chain.search_detailed("another query", max_results=5)
        return first, second, third

    first, second, third = asyncio.run(run())
    assert first["provider"] == "exa"
    assert first["cache_hit"] is False
    assert [item.url for item in first["results"]] == ["https://example.org/a"]
    assert second["cache_hit"] is True
    assert second["provider"] == "exa"
    assert len(working.calls) == 2
    assert len(failing.calls) == 2
    assert unconfigured.calls == []
    assert repo.usage_counts("exa") == {"day": 2, "month": 2}
    assert third["cache_hit"] is False
    assert chain.last_provider == "exa"

    usage = chain.usage_payload()
    assert usage["order"] == ["brave", "tavily", "exa"]
    assert usage["configured"] is True
    by_name = {item["name"]: item for item in usage["providers"]}
    assert by_name["brave"]["configured"] is False
    assert by_name["exa"]["used_day"] == 2
    assert by_name["exa"]["used_month"] == 2
    assert usage["cache"]["entries"] >= 2
    assert usage["cache"]["hits"] >= 1
    assert usage["last_error"]["provider"] == "tavily"
    assert usage["last_error"]["code"] == "search_auth_failed"


def test_search_chain_negative_cache_avoids_repeated_failing_calls(tmp_path):
    failing = StubProvider("tavily", error=SearchUpstreamError())
    chain, _repo, _settings, _db = _chain(tmp_path, [failing])

    async def run():
        for _ in range(2):
            with pytest.raises(SearchUpstreamError):
                await chain.search("negative cached query")

    asyncio.run(run())
    assert len(failing.calls) == 1


def test_search_chain_quota_soft_stop_and_budget_exhaustion(tmp_path):
    tavily = StubProvider(
        "tavily", results=[_result("https://example.org/t", "Tavily")]
    )
    exa = StubProvider("exa", results=[_result("https://example.org/e", "Exa")])
    chain, repo, settings, _db = _chain(
        tmp_path, [tavily, exa], tavily_monthly_budget=10, exa_monthly_budget=10
    )
    for _ in range(9):
        repo.increment_usage("tavily")

    result = asyncio.run(chain.search("quota query"))
    assert [item.url for item in result] == ["https://example.org/e"]
    assert tavily.calls == []
    assert len(exa.calls) == 1
    usage = {p["name"]: p for p in chain.usage_payload()["providers"]}
    assert usage["tavily"]["soft_limit_reached"] is True
    assert usage["tavily"]["remaining_month"] == 1
    assert usage["exa"]["remaining_month"] == 9

    solo_chain, solo_repo, _s, _d = _chain(
        tmp_path / "solo", [StubProvider("tavily")], tavily_monthly_budget=10
    )
    for _ in range(9):
        solo_repo.increment_usage("tavily")
    with pytest.raises(SearchBudgetExhaustedError):
        asyncio.run(solo_chain.search("over soft limit"))


def test_search_chain_circuit_breaker_opens_and_skips_failing_provider(tmp_path):
    failing = StubProvider("tavily", error=SearchUpstreamError())
    backup = StubProvider(
        "exa", results=[_result("https://example.org/backup", "Backup")]
    )
    chain, repo, _settings, _db = _chain(
        tmp_path,
        [failing, backup],
        search_circuit_failure_threshold=2,
        search_circuit_cooldown_seconds=60,
    )

    async def run():
        await chain.search("failure one")
        await chain.search("failure two")
        return await chain.search("failure three")

    results = asyncio.run(run())
    assert len(results) == 1
    assert len(failing.calls) == 2
    assert len(backup.calls) == 3
    circuit = repo.circuit_status("tavily")
    assert circuit["open"] is True
    assert circuit["failure_count"] == 2
    assert circuit["last_error_code"] == "search_upstream_error"
    assert circuit["open_until"] is not None

    # With the failing provider's circuit open, a fresh query goes straight
    # to the backup provider.
    asyncio.run(chain.search("failure four"))
    assert len(failing.calls) == 2
    assert len(backup.calls) == 4


def test_search_chain_cache_bypass_and_recency_ttl(tmp_path):
    provider = StubProvider(
        "tavily", results=[_result("https://example.org/latest", "Latest")]
    )
    chain, _repo, _settings, db = _chain(
        tmp_path, [provider], search_cache_bypass=True
    )
    asyncio.run(chain.search("latest synthetic update"))
    asyncio.run(chain.search("latest synthetic update"))
    assert len(provider.calls) == 2

    # With caching enabled, recency queries use the shorter recency TTL.
    chain2, _repo2, _settings2, db2 = _chain(tmp_path / "recency", [provider])
    asyncio.run(chain2.search("latest synthetic update"))
    with db2.connect() as conn:
        row = conn.execute(
            "SELECT created_at, expires_at FROM search_cache"
        ).fetchone()
    created = datetime.fromisoformat(row["created_at"])
    expires = datetime.fromisoformat(row["expires_at"])
    assert 0 < (expires - created).total_seconds() <= 15 * 60 + 1
    assert (expires - created).total_seconds() > 0


def test_search_usage_endpoint_research_status_and_page_cache(tmp_path):
    settings = make_settings(tmp_path)
    db = Database(settings.database_path)
    db.initialize()
    repo = SearchRepository(db)
    provider = StubProvider(
        "tavily",
        results=[
            SearchResult(
                url="https://example.org/page",
                title="Synthetic page",
                snippet="Synthetic snippet.",
                domain="example.org",
                provider="tavily",
                rank=1,
            )
        ],
    )
    chain = SearchChain(providers=[provider], settings=settings, repository=repo)
    fetcher = FakeWebFetcher(
        pages={
            "https://example.org/page": {
                "title": "Synthetic page",
                "text": "Synthetic page text for cache checks.",
            }
        }
    )
    app = create_app(
        settings=settings,
        provider=MockProvider(),
        search_provider=chain,
        web_fetcher=fetcher,
    )
    with TestClient(app) as client:
        assert login(client).status_code == 200
        usage = client.get("/search/usage")
        assert usage.status_code == 200
        body = usage.json()
        assert body["order"] == ["tavily"]
        assert body["configured"] is True
        assert body["providers"][0]["name"] == "tavily"
        assert "circuit" in body["providers"][0]
        assert "cache" in body

        status = client.get("/research/status").json()
        assert status["search_usage"]["order"] == ["tavily"]

        query_marker = "synthetic-confidential-query-5521"
        searched = client.post(
            "/research/search", json={"query": query_marker}
        )
        assert searched.status_code == 200
        assert searched.json()["results"][0]["provider"] == "tavily"

        first_read = client.post(
            "/research/read", json={"url": "https://example.org/page"}
        )
        assert first_read.status_code == 200
        assert first_read.json()["source"]["status"] == "fetched"
        assert len(fetcher.calls) == 1

        second_read = client.post(
            "/research/read", json={"url": "https://example.org/page"}
        )
        assert second_read.status_code == 200
        assert second_read.json()["source"]["status"] == "fetched"
        assert len(fetcher.calls) == 1
        assert second_read.json()["source"]["cache_hit"] is True

        usage_after = client.get("/search/usage").json()
        assert usage_after["providers"][0]["used_month"] == 1
        assert usage_after["cache"]["entries"] >= 1

        log_text = (tmp_path / "logs" / "athena.log").read_text(encoding="utf-8")
        assert query_marker not in log_text

    with TestClient(
        create_app(settings=make_settings(tmp_path / "unauth"), provider=MockProvider())
    ) as client:
        assert client.get("/search/usage").status_code == 401

    with TestClient(
        create_app(
            settings=make_settings(tmp_path / "fallback"),
            provider=MockProvider(),
            search_provider=StubProvider("custom", configured=True),
        )
    ) as client:
        assert login(client).status_code == 200
        fallback_usage = client.get("/search/usage").json()
        assert fallback_usage["order"] == ["custom"]
        assert fallback_usage["configured"] is True
        assert fallback_usage["providers"][0]["circuit"]["open"] is False


def test_build_chain_default_order_and_legacy_brave_flag(tmp_path):
    from backend.app.search import build_search_provider

    settings = make_settings(tmp_path)
    database = Database(tmp_path / "build.sqlite3")
    database.initialize()
    repo = SearchRepository(database)
    chain = build_search_provider(settings, repository=repo)
    assert isinstance(chain, SearchChain)
    assert [provider.name for provider in chain.providers] == [
        "tavily",
        "exa",
        "searxng",
    ]
    assert chain.is_configured is False
    with pytest.raises(SearchNotConfiguredError) as caught:
        asyncio.run(chain.search("no provider"))
    assert caught.value.public_message == (
        "No search provider configured: add ATHENA_TAVILY_API_KEY; "
        "the Groq key is only for the language model."
    )

    brave_settings = make_settings(
        tmp_path, search_provider="brave", brave_search_api_key="synthetic-brave-key"
    )
    brave_chain = build_search_provider(brave_settings, repository=repo)
    assert brave_chain.providers[0].name == "brave"
    assert brave_chain.is_configured is True
