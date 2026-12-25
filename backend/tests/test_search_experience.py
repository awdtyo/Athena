"""Offline tests for search filters, direct URL reads and research fallbacks."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from backend.app.db import Database
from backend.app.search import (
    BraveSearchProvider,
    ExaSearchProvider,
    SearchChain,
    SearchOptions,
    SearchResult,
    SearXNGSearchProvider,
    TavilySearchProvider,
    _normalize_results,
    build_search_options,
    prepare_provider_search,
)
from backend.app.search_repository import SearchRepository
from backend.app.tools import tool_web_search
from backend.app.web_research import UrlNotAllowedError
from backend.tests.helpers import MockProvider, make_settings
from backend.tests.phase6_helpers import (
    FakeSearchProvider,
    FakeWebFetcher,
    phase6_client,
)


class OptionAwareProvider:
    """Minimal provider exposing every optional filter keyword."""

    name = "option-aware"
    is_configured = True
    privacy_note = "Synthetic provider: queries stay in memory."

    def __init__(self, results: list[SearchResult] | None = None) -> None:
        self.results = list(results or [])
        self.calls: list[dict] = []

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        domains=None,
        freshness: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        topic: str | None = None,
        language: str | None = None,
        region: str | None = None,
    ) -> list[SearchResult]:
        self.calls.append(
            {
                "query": query,
                "max_results": max_results,
                "domains": list(domains) if domains else None,
                "freshness": freshness,
                "start_date": start_date,
                "end_date": end_date,
                "topic": topic,
                "language": language,
                "region": region,
            }
        )
        return self.results[:max_results]


class LegacyProvider:
    """Provider that only supports query and max_results."""

    name = "legacy"
    is_configured = True
    privacy_note = "Synthetic legacy provider."

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        self.calls.append({"query": query, "max_results": max_results})
        return []


def _result(url: str, title: str, *, rank: int = 1) -> SearchResult:
    host = url.split("/")[2]
    return SearchResult(
        url=url,
        title=title,
        snippet=f"Synthetic snippet for {title}.",
        domain=host,
        provider="fake-search",
        rank=rank,
    )


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = None
        data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event_name is not None and data is not None:
            events.append((event_name, data))
    return events


def _chain(tmp_path, providers):
    db = Database(tmp_path / "chain.sqlite3")
    db.initialize()
    repository = SearchRepository(db)
    settings = make_settings(tmp_path)
    return SearchChain(
        providers=providers, settings=settings, repository=repository
    )


def test_search_option_validation_normalizes_site_and_dates():
    options = build_search_options(
        site="Example.ORG.",
        domains=["bücher.example", "example.org"],
        freshness=" Week ",
        start_date="2026-01-01",
        end_date="2026-02-01",
        topic="NEWS",
        language="en_US",
        region="us",
    )
    assert options.domains == ("example.org", "xn--bcher-kva.example")
    assert options.freshness == "week"
    assert options.start_date == "2026-01-01"
    assert options.end_date == "2026-02-01"
    assert options.topic == "news"
    assert options.language == "en-us"
    assert options.region == "US"
    assert options.public_payload()["domains"] == [
        "example.org",
        "xn--bcher-kva.example",
    ]

    for bad_site in [
        "https://example.org",
        "example.org/path",
        "example.org:443",
        "*.example.org",
        "localhost",
        "127.0.0.1",
        "exa mple.org",
        "example",
        "-bad.example.org",
    ]:
        with pytest.raises(ValueError):
            build_search_options(site=bad_site)

    with pytest.raises(ValueError):
        build_search_options(domains=[""])

    with pytest.raises(ValueError):
        build_search_options(
            domains=[f"site{index}.example.org" for index in range(6)]
        )
    for bad in [
        {"freshness": "hour"},
        {"start_date": "2026-13-01"},
        {"start_date": "2026-02-01", "end_date": "2026-01-01"},
        {"topic": "sports"},
        {"language": "e"},
        {"region": "USA"},
    ]:
        with pytest.raises(ValueError):
            build_search_options(**bad)


def test_adapters_map_filters_to_provider_native_payloads():
    def tavily_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["include_domains"] == ["example.org"]
        assert body["start_date"] == "2026-01-01"
        assert body["end_date"] == "2026-02-01"
        assert body["topic"] == "news"
        assert "time_range" not in body
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "Tavily filtered",
                        "url": "https://example.org/a",
                        "content": "Snippet.",
                    }
                ]
            },
        )

    tavily = TavilySearchProvider(
        api_key="synthetic-key",
        transport=httpx.MockTransport(tavily_handler),
    )
    results = asyncio.run(
        tavily.search(
            "synthetic query",
            max_results=3,
            domains=["example.org"],
            freshness="week",
            start_date="2026-01-01",
            end_date="2026-02-01",
            topic="news",
        )
    )
    assert [item.url for item in results] == ["https://example.org/a"]

    def exa_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["includeDomains"] == ["example.org"]
        assert body["startPublishedDate"] == "2026-03-01T00:00:00.000Z"
        assert body["endPublishedDate"] == "2026-03-31T23:59:59.999Z"
        assert body["category"] == "news"
        return httpx.Response(
            200,
            json={
                "results": [
                    {"title": "Exa filtered", "url": "https://example.org/b"}
                ]
            },
        )

    exa = ExaSearchProvider(
        api_key="synthetic-key",
        transport=httpx.MockTransport(exa_handler),
    )
    results = asyncio.run(
        exa.search(
            "synthetic query",
            max_results=3,
            domains=["example.org"],
            start_date="2026-03-01",
            end_date="2026-03-31",
            topic="news",
        )
    )
    assert [item.url for item in results] == ["https://example.org/b"]

    def brave_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["q"] == "site:example.org synthetic query"
        assert request.url.params["freshness"] == "pd"
        assert request.url.params["search_lang"] == "en"
        assert request.url.params["country"] == "US"
        return httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {"title": "Brave filtered", "url": "https://example.org/c"}
                    ]
                }
            },
        )

    brave = BraveSearchProvider(
        api_key="synthetic-key",
        transport=httpx.MockTransport(brave_handler),
    )
    results = asyncio.run(
        brave.search(
            "synthetic query",
            max_results=3,
            domains=["example.org"],
            freshness="day",
            language="en",
            region="US",
        )
    )
    assert [item.url for item in results] == ["https://example.org/c"]

    def searxng_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["q"] == "site:example.org synthetic query"
        assert request.url.params["time_range"] == "week"
        assert request.url.params["categories"] == "news"
        assert request.url.params["language"] == "fr"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "SearXNG filtered",
                        "url": "https://example.org/d",
                        "content": "Snippet.",
                    }
                ]
            },
        )

    searxng = SearXNGSearchProvider(
        base_url="http://127.0.0.1:8888",
        transport=httpx.MockTransport(searxng_handler),
    )
    results = asyncio.run(
        searxng.search(
            "synthetic query",
            max_results=3,
            domains=["example.org"],
            freshness="week",
            topic="news",
            language="fr",
        )
    )
    assert [item.url for item in results] == ["https://example.org/d"]


def test_prepare_provider_search_warns_and_falls_back_for_legacy_providers():
    options = build_search_options(
        site="example.org",
        freshness="week",
        start_date="2026-01-01",
        end_date="2026-02-01",
        topic="news",
        language="en",
        region="US",
    )
    legacy = LegacyProvider()
    query, kwargs, warnings = prepare_provider_search(
        legacy, "synthetic query", 5, options
    )
    assert query == "site:example.org synthetic query"
    assert kwargs == {}
    joined = " ".join(warnings)
    assert "site: terms were added" in joined
    assert "does not support date filters" in joined
    assert "does not support topic filters" in joined
    assert "does not support language filters" in joined
    assert "does not support region filters" in joined

    class DateLimitedProvider:
        name = "date-limited"
        is_configured = True
        privacy_note = "Synthetic."

        async def search(
            self,
            query: str,
            *,
            max_results: int = 5,
            domains=None,
            freshness: str | None = None,
        ) -> list[SearchResult]:
            return []

    query, kwargs, warnings = prepare_provider_search(
        DateLimitedProvider(), "synthetic query", 5, options
    )
    assert query == "synthetic query"
    assert kwargs == {
        "domains": ["example.org"],
        "freshness": "week",
    }
    assert any("freshness filter was used instead" in item for item in warnings)

    # No options means no query rewriting and no provider kwargs.
    query, kwargs, warnings = prepare_provider_search(
        legacy, "synthetic query", 5, SearchOptions()
    )
    assert (query, kwargs, warnings) == ("synthetic query", {}, [])


def test_normalize_results_dedupes_near_duplicate_titles_per_domain():
    results = _normalize_results(
        [
            {
                "title": "Synthetic Alpha Report",
                "url": "https://example.org/one",
                "content": "First.",
            },
            {
                "title": "synthetic alpha report!",
                "url": "https://example.org/two",
                "content": "Duplicate title.",
            },
            {
                "title": "Synthetic Alpha Report",
                "url": "https://other.example/three",
                "content": "Different domain kept.",
            },
            {
                "title": "Short",
                "url": "https://example.org/four",
                "content": "Short titles are not title-deduped.",
            },
        ],
        provider="synthetic",
        per_domain_cap=5,
    )
    assert [item.url for item in results] == [
        "https://example.org/one",
        "https://other.example/three",
        "https://example.org/four",
    ]


def test_search_chain_cache_keys_separate_filters_and_return_warnings(tmp_path):
    provider = OptionAwareProvider(
        results=[_result("https://example.org/page", "Synthetic page")]
    )
    chain = _chain(tmp_path, [provider])

    async def run():
        first = await chain.search_detailed(
            "synthetic query", max_results=5, site="Example.org", freshness="week"
        )
        cached = await chain.search_detailed(
            "synthetic query", max_results=5, site="example.org", freshness="week"
        )
        different = await chain.search_detailed(
            "synthetic query", max_results=5, site="example.org", freshness="month"
        )
        return first, cached, different

    first, cached, different = asyncio.run(run())
    assert first["cache_hit"] is False
    assert first["filters"]["domains"] == ["example.org"]
    assert first["filters"]["freshness"] == "week"
    assert cached["cache_hit"] is True
    assert cached["filters"] == first["filters"]
    assert different["cache_hit"] is False
    assert len(provider.calls) == 2
    assert provider.calls[0]["domains"] == ["example.org"]
    assert provider.calls[0]["freshness"] == "week"
    assert provider.calls[1]["freshness"] == "month"

    legacy = _chain(tmp_path / "legacy", [LegacyProvider()])

    async def run_legacy():
        return await legacy.search_detailed(
            "synthetic query", max_results=5, site="example.org", language="en"
        )

    payload = asyncio.run(run_legacy())
    assert "site:example.org" in legacy.providers[0].calls[0]["query"]
    assert any("site: terms were added" in item for item in payload["warnings"])
    assert any("language filters" in item for item in payload["warnings"])


def test_search_invalid_filters_return_422_and_usage_reports_diagnostics(tmp_path):
    searcher = FakeSearchProvider(
        results=[_result("https://example.org/one", "Example result")],
        name="tavily",
    )
    with phase6_client(tmp_path, search_provider=searcher) as client:
        invalid = client.post(
            "/research/search",
            json={"query": "synthetic", "site": "https://example.org/path"},
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "invalid_research_request"
        assert searcher.calls == []

        invalid_ask = client.post(
            "/research/ask",
            json={
                "question": "Synthetic?",
                "mode": "quick",
                "start_date": "2026-02-01",
                "end_date": "2026-01-01",
            },
        )
        assert invalid_ask.status_code == 422
        assert invalid_ask.json()["error"]["code"] == "invalid_research_request"
        assert client.get("/research/runs").json()["total"] == 0

        searched = client.post(
            "/research/search",
            json={
                "query": "synthetic query",
                "site": "example.org",
                "freshness": "week",
                "language": "en",
            },
        )
        assert searched.status_code == 200
        body = searched.json()
        assert body["filters"]["domains"] == ["example.org"]
        assert body["filters"]["freshness"] == "week"
        assert body["filters"]["language"] == "en"
        assert searcher.calls[0]["query"] == "site:example.org synthetic query"
        warnings = " ".join(body["warnings"])
        assert "site: terms were added" in warnings
        assert "language filters" in warnings

        usage = client.get("/search/usage")
        assert usage.status_code == 200
        usage_body = usage.json()
        provider = usage_body["providers"][0]
        assert provider["capabilities"]["site"] is True
        assert provider["capabilities"]["freshness"] is True
        assert usage_body["chat_tools"]["enabled"] == usage_body["chat_tools_enabled"]
        assert "web_tools_available" in usage_body["chat_tools"]
        assert "tool_calling_available" in usage_body["chat_tools"]
        assert "notice" in usage_body["chat_tools"]


def test_links_only_research_returns_links_without_fetching_pages(tmp_path):
    searcher = FakeSearchProvider(
        results=[
            _result("https://example.org/one", "Example [one]"),
            _result("https://example.org/two", "Example two", rank=2),
        ]
    )
    fetcher = FakeWebFetcher(pages={})
    with phase6_client(
        tmp_path, search_provider=searcher, web_fetcher=fetcher
    ) as client:
        response = client.post(
            "/research/ask",
            json={
                "question": "Links about [synthetic]",
                "mode": "quick",
                "links_only": True,
                "site": "example.org",
            },
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)

    assert fetcher.calls == []
    stages = [payload["stage"] for name, payload in events if name == "progress"]
    assert "reading" not in stages
    final = events[-1][1]
    assert final["links_only"] is True
    assert final["filters"]["domains"] == ["example.org"]
    assert "[S1]" in final["answer"]
    assert "https://example.org/one" in final["answer"]
    assert "[one]" not in final["answer"]
    assert final["sources"][0]["status"] == "unverified"
    assert final["citations"][0]["marker"] == "[S1]"
    assert final["attribution"]["route_mode"] == "links_only"
    assert final["attribution"]["model_key"] is None
    assert final["grounding"]["only_fetched_sources_used"] is False
    assert final["grounding"]["snippet_only"] is True
    assert final["grounding"]["links_only"] is True
    assert final["grounding"]["pages_attempted"] == 0
    assert any("Links-only mode" in item for item in final["warnings"])


def test_research_falls_back_to_snippets_when_no_page_can_be_read(tmp_path):
    searcher = FakeSearchProvider(
        results=[_result("https://example.org/unreadable", "Unreadable page")]
    )
    fetcher = FakeWebFetcher(pages={})
    provider = MockProvider(chunks=["Snippet answer [S1]."])
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=fetcher,
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "What does the unreadable page say?", "mode": "quick"},
        )
        assert response.status_code == 200
        final = _parse_sse(response.text)[-1][1]

    assert fetcher.calls == ["https://example.org/unreadable"]
    assert "Snippet answer" in final["answer"]
    assert "[S1]" in final["answer"]
    assert final["citations"][0]["url"] == "https://example.org/unreadable"
    assert final["sources"][0]["status"] == "unverified"
    assert final["grounding"]["only_fetched_sources_used"] is False
    assert final["grounding"]["snippet_only"] is True
    assert final["grounding"]["links_only"] is False
    assert any(
        "relies on unverified search snippets" in item
        for item in final["warnings"]
    )
    # The untrusted search snippet is present in the synthesis prompt context.
    prompt_text = json.dumps(provider.calls[-1]["messages"])
    assert "Synthetic snippet for Unreadable page." in prompt_text


def test_web_search_reads_pasted_public_url_directly_and_rejects_private_urls(
    tmp_path,
):
    fetcher = FakeWebFetcher(
        pages={
            "https://example.org/pasted": {
                "title": "Pasted page",
                "text": "Synthetic direct page text about alpha findings.",
            }
        }
    )
    searcher = FakeSearchProvider()
    with phase6_client(
        tmp_path, search_provider=searcher, web_fetcher=fetcher
    ) as client:
        context = client.app.state.tools.registry.context
        direct = asyncio.run(
            tool_web_search(context, query="https://example.org/pasted")
        )
        assert direct["provider"] == "direct_read"
        assert direct["result_count"] == 1
        assert direct["results"][0]["url"] == "https://example.org/pasted"
        assert "Synthetic direct page text" in direct["results"][0]["text"]
        assert searcher.calls == []

        with pytest.raises(UrlNotAllowedError):
            asyncio.run(
                tool_web_search(context, query="http://127.0.0.1/admin")
            )

        # A URL with filters is treated as a normal search query, not a fetch.
        asyncio.run(
            tool_web_search(
                context, query="https://example.org/pasted", site="example.org"
            )
        )
        assert len(searcher.calls) == 1
        assert "site:example.org" in searcher.calls[0]["query"]

        registry = client.app.state.tools.registry
        search_spec = registry.raw_definition("web_search").spec
        assert "site" in search_spec.parameters["properties"]
        assert "freshness" in search_spec.parameters["properties"]
        research_spec = registry.raw_definition("web_research").spec
        assert "links_only" in research_spec.parameters["properties"]
        assert "region" in research_spec.parameters["properties"]

        search_summary = search_spec.summarizer(
            context, {"query": "synthetic", "site": "example.org"}
        )
        assert "Filters: site example.org" in search_summary
        research_summary = research_spec.summarizer(
            context,
            {
                "question": "Synthetic?",
                "site": "example.org",
                "links_only": True,
            },
        )
        assert "Filters: site example.org; links only" in research_summary
        assert "does not open pages" in research_summary
