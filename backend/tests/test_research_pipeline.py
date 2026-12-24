"""Mode-based research pipeline, SSE events and chat web_research tests."""

from __future__ import annotations

import asyncio
import json
from collections import deque

import pytest

from backend.app.research_pipeline import (
    parse_gap_response,
    parse_planner_response,
    rank_passages,
    resolve_mode_limits,
    rrf_merge,
    split_passages,
)
from backend.app.search import (
    SearchNotConfiguredError,
    SearchResult,
    SearchUpstreamError,
)
from backend.llm.base import ProviderAuthenticationError, TextDelta, ToolCall, ToolCallEvent
from backend.tests.helpers import MockProvider, make_settings
from backend.tests.phase6_helpers import (
    FakeSearchProvider,
    FakeWebFetcher,
    phase6_client,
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


class QueueProvider(MockProvider):
    """Provider whose stream_chat pops scripted completions in order."""

    def __init__(self, script: list) -> None:
        super().__init__(chunks=["unused"], name="mock", model="mock-model")
        self.script = deque(script)

    async def stream_chat(
        self,
        messages,
        *,
        max_output_tokens: int,
        temperature: float,
    ):
        self._record_call(
            messages,
            tools=None,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        if not self.script:
            raise AssertionError("Unexpected extra completion call.")
        action = self.script.popleft()
        if isinstance(action, Exception):
            raise action
        yield action


class MappingSearchProvider(FakeSearchProvider):
    """Search provider returning different results per query."""

    def __init__(self, by_query: dict[str, list[SearchResult]], **kwargs) -> None:
        super().__init__(results=[], **kwargs)
        self.by_query = by_query

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        self.calls.append({"query": query, "max_results": max_results})
        if self.error is not None:
            raise self.error
        return self.by_query.get(query, [])[:max_results]


def _result(url: str, title: str, *, rank: int = 1, provider: str = "fake-search"):
    host = url.split("/")[2]
    return SearchResult(
        url=url,
        title=title,
        snippet=f"Synthetic snippet for {title}.",
        domain=host,
        provider=provider,
        rank=rank,
    )


def _pages(*urls: str) -> FakeWebFetcher:
    return FakeWebFetcher(
        pages={
            url: {
                "title": f"Page {url.rsplit('/', 1)[-1]}",
                "text": (
                    f"This synthetic page at {url} explains the alpha finding "
                    "in detail. It contains relevant supporting facts."
                ),
            }
            for url in urls
        }
    )


def test_planner_and_gap_json_validation_is_strict():
    queries, recency = parse_planner_response(
        '{"queries":["alpha update","beta update","alpha update"],"recency":true}',
        max_queries=4,
    )
    assert queries == ["alpha update", "beta update"]
    assert recency is True

    with pytest.raises(ValueError):
        parse_planner_response('{"queries":["only one"],"recency":false}', max_queries=4)
    with pytest.raises(ValueError):
        parse_planner_response('{"queries":["a","b"],"recency":"yes"}', max_queries=4)
    with pytest.raises(ValueError):
        parse_planner_response("not json", max_queries=4)

    # JSON wrapped in prose/code fences is not strictly accepted, but a
    # surrounding object subset is still parsed; non-object values fail.
    sufficient, missing = parse_gap_response(
        '{"sufficient":false,"missing_queries":["gap one","gap one"]}'
    )
    assert sufficient is False
    assert missing == ["gap one"]
    with pytest.raises(ValueError):
        parse_gap_response('{"sufficient":false,"missing_queries":"gap"}')
    with pytest.raises(ValueError):
        parse_gap_response('{"missing_queries":[]}')


def test_rrf_merge_dedupes_and_combines_scores():
    batch_one = [
        {"url": "https://a.example/one", "title": "A1", "provider": "tavily", "rank": 1},
        {"url": "https://a.example/two", "title": "A2", "provider": "tavily", "rank": 2},
    ]
    batch_two = [
        {"url": "https://a.example/two", "provider": "exa", "rank": 1},
        {"url": "https://a.example/three", "title": "A3", "provider": "exa", "rank": 2},
    ]
    merged = rrf_merge([batch_one, batch_two])
    urls = [item["url"] for item in merged]
    assert urls[0] == "https://a.example/two"
    assert set(urls) == {
        "https://a.example/one",
        "https://a.example/two",
        "https://a.example/three",
    }
    duplicate = next(item for item in merged if item["url"] == "https://a.example/two")
    assert duplicate["title"] == "A2"
    assert duplicate["providers"] == ["tavily", "exa"]
    assert duplicate["best_rank"] == 1
    assert duplicate["rrf_score"] > 1 / 61


def test_passage_split_and_relevance_ranking():
    long_text = "Alpha finding sentence. " * 20
    passages = split_passages(long_text, max_chars=120)
    assert passages
    assert all(len(passage) <= 120 for passage in passages)

    unrelated = "Completely unrelated cooking recipe with tomatoes and basil."
    relevant = "Alpha finding is the key result described in this passage."
    ranked = rank_passages(
        [unrelated, relevant],
        query="what is the alpha finding",
        max_passages=1,
    )
    assert len(ranked) == 1
    assert ranked[0][0] == 1
    assert "Alpha finding" in ranked[0][1]


def test_mode_limits_match_documented_defaults(tmp_path):
    settings = make_settings(tmp_path)
    quick = resolve_mode_limits(settings, "quick")
    standard = resolve_mode_limits(settings, "standard")
    deep = resolve_mode_limits(settings, "deep")
    assert (quick.max_searches, quick.max_pages, quick.gap_rounds, quick.use_planner) == (
        1,
        3,
        0,
        False,
    )
    assert (
        standard.max_searches,
        standard.max_pages,
        standard.gap_rounds,
        standard.use_planner,
    ) == (4, 4, 1, True)
    assert (deep.max_searches, deep.max_pages, deep.gap_rounds, deep.use_planner) == (
        8,
        8,
        2,
        True,
    )


def test_quick_mode_skips_planner_and_emits_progress_and_final(tmp_path):
    provider = QueueProvider(["Quick answer cites S1 [S1] and bogus [S9]."])
    searcher = FakeSearchProvider(
        results=[_result("https://example.org/quick", "Quick page")]
    )
    fetcher = _pages("https://example.org/quick")
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=fetcher,
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "What is synthetic alpha?", "mode": "quick"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)

    names = [name for name, _payload in events]
    assert names[0] == "progress"
    assert names[-1] == "final"
    stages = [payload["stage"] for name, payload in events if name == "progress"]
    assert stages == ["searching", "reading", "writing"]
    searching = next(p for n, p in events if n == "progress" and p["stage"] == "searching")
    assert searching["provider"] == "fake-search"
    assert searching["query_count"] == 1
    # Quick mode uses the question directly and never calls the planner.
    assert len(provider.calls) == 1
    assert searcher.calls[0]["query"] == "What is synthetic alpha?"

    final = events[-1][1]
    assert final["question"] == "What is synthetic alpha?"
    assert final["mode"] == "quick"
    assert final["answer"].startswith("Quick answer")
    assert final["plan"] == {"queries": ["What is synthetic alpha?"], "recency": False}
    assert final["invalid_citations"] == ["[S9]"]
    assert [citation["marker"] for citation in final["citations"]] == ["[S1]"]
    assert final["citations"][0]["url"] == "https://example.org/quick"
    assert final["citations"][0]["domain"] == "example.org"
    assert final["citations"][0]["provider"] == "fake-search"
    assert any("not provided" in warning for warning in final["warnings"])
    assert final["sources"][0]["url"] == "https://example.org/quick"
    assert final["sources"][0]["status"] == "fetched"
    assert final["grounding"]["only_fetched_sources_used"] is True
    assert final["grounding"]["untrusted_source_content"] is True
    assert final["grounding"]["searches_used"] == 1
    assert final["grounding"]["gap_rounds_used"] == 0
    assert "usage" in final


def test_standard_mode_plans_and_runs_one_gap_round(tmp_path):
    provider = QueueProvider(
        [
            json.dumps({"queries": ["alpha one", "alpha two"], "recency": False}),
            json.dumps({"sufficient": False, "missing_queries": ["gap query"]}),
            "Standard answer with [S1] and [S2].",
        ]
    )
    searcher = MappingSearchProvider(
        {
            "alpha one": [_result("https://example.org/one", "One")],
            "alpha two": [_result("https://example.org/two", "Two", rank=1)],
            "gap query": [_result("https://example.org/three", "Three")],
        }
    )
    fetcher = _pages(
        "https://example.org/one",
        "https://example.org/two",
        "https://example.org/three",
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=fetcher,
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "Explain synthetic alpha", "mode": "standard"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)

    progress = [payload for name, payload in events if name == "progress"]
    stages = [payload["stage"] for payload in progress]
    assert stages[0] == "planning"
    assert "checking_gaps" in stages
    assert stages[-1] == "writing"
    assert stages.count("searching") == 2
    checking = next(p for p in progress if p["stage"] == "checking_gaps")
    assert checking["round"] == 1
    assert [call["query"] for call in searcher.calls] == [
        "alpha one",
        "alpha two",
        "gap query",
    ]

    final = events[-1][1]
    assert final["mode"] == "standard"
    assert final["plan"] == {"queries": ["alpha one", "alpha two"], "recency": False}
    assert final["grounding"]["searches_used"] == 3
    assert final["grounding"]["gap_rounds_used"] == 1
    assert len(final["sources"]) == 3
    assert {citation["url"] for citation in final["citations"]} == {
        "https://example.org/one",
        "https://example.org/two",
    }


def test_deep_mode_has_two_gap_rounds_and_planner_fallback(tmp_path):
    provider = QueueProvider(
        [
            json.dumps(
                {
                    "queries": ["deep one", "deep two"],
                    "recency": True,
                }
            ),
            json.dumps({"sufficient": False, "missing_queries": ["deep gap one"]}),
            json.dumps({"sufficient": False, "missing_queries": ["deep gap two"]}),
            "Deep answer [S1].",
        ]
    )
    searcher = MappingSearchProvider(
        {
            "deep one": [_result("https://example.org/deep-one", "Deep one")],
            "deep two": [_result("https://example.org/deep-two", "Deep two")],
            "deep gap one": [_result("https://example.org/deep-gap-one", "Deep gap one")],
            "deep gap two": [_result("https://example.org/deep-gap-two", "Deep gap two")],
        }
    )
    fetcher = _pages(
        "https://example.org/deep-one",
        "https://example.org/deep-two",
        "https://example.org/deep-gap-one",
        "https://example.org/deep-gap-two",
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=fetcher,
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "Deep synthetic alpha", "mode": "deep"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)

    final = events[-1][1]
    assert final["mode"] == "deep"
    assert final["plan"]["recency"] is True
    assert final["grounding"]["gap_rounds_used"] == 2
    assert final["grounding"]["searches_used"] == 4
    progress = [payload for name, payload in events if name == "progress"]
    assert [p["round"] for p in progress if p["stage"] == "checking_gaps"] == [1, 2]

    # Invalid planner JSON falls back to using the question without failing.
    fallback_provider = QueueProvider(
        [
            "{}",
            json.dumps({"sufficient": True, "missing_queries": []}),
            "Fallback answer [S1].",
        ]
    )
    fallback_searcher = FakeSearchProvider(
        results=[_result("https://example.org/fallback", "Fallback")]
    )
    with phase6_client(
        tmp_path / "fallback",
        provider=fallback_provider,
        search_provider=fallback_searcher,
        web_fetcher=_pages("https://example.org/fallback"),
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "Fallback question", "mode": "standard"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
    final = events[-1][1]
    assert final["plan"] == {"queries": ["Fallback question"], "recency": False}
    assert any("planner" in warning for warning in final["warnings"])


def test_no_provider_message_and_research_auth(tmp_path):
    expected = (
        "No search provider configured: add ATHENA_TAVILY_API_KEY; "
        "the Groq key is only for the language model."
    )
    with phase6_client(
        tmp_path,
        search_provider=FakeSearchProvider(configured=False),
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "Anything", "mode": "quick"},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == SearchNotConfiguredError.code
        assert response.json()["error"]["message"] == expected

    with phase6_client(tmp_path / "auth", authenticate=False) as client:
        assert (
            client.post(
                "/research/ask", json={"question": "Anything", "mode": "quick"}
            ).status_code
            == 401
        )
        assert client.get("/search/usage").status_code == 401


def test_runtime_errors_are_emitted_as_safe_sse_errors(tmp_path):
    with phase6_client(
        tmp_path,
        provider=QueueProvider(["unused"]),
        search_provider=FakeSearchProvider(error=SearchUpstreamError()),
        web_fetcher=_pages("https://example.org/unused"),
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "Anything", "mode": "quick"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "search_upstream_error"
        assert "synthetic" not in events[-1][1]["message"].lower()

    failing_provider = QueueProvider([ProviderAuthenticationError()])
    with phase6_client(
        tmp_path / "synthesis",
        provider=failing_provider,
        search_provider=FakeSearchProvider(
            results=[_result("https://example.org/synth", "Synth")]
        ),
        web_fetcher=_pages("https://example.org/synth"),
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "Anything", "mode": "quick"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "provider_auth_failed"
        log_text = (tmp_path / "synthesis" / "logs" / "athena.log").read_text(
            encoding="utf-8"
        )
        assert "question" not in events[-1][1]["message"].lower()
        assert "Anything" not in log_text


def test_chat_web_research_is_auto_approved_and_persists_sources(tmp_path):
    provider = MockProvider(
        chunks=["Grounded answer [S1]."],
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_research",
                        name="web_research",
                        arguments=json.dumps(
                            {"question": "What is synthetic alpha?", "mode": "quick"}
                        ),
                    )
                )
            ],
            [TextDelta("Research complete.")],
        ],
    )
    searcher = FakeSearchProvider(
        results=[_result("https://example.org/researched", "Researched")]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=_pages("https://example.org/researched"),
    ) as client:
        assert client.app.state.tool_policy.auto_approves("web_research") is True
        conversation = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation}/messages",
            json={"content": "research synthetic alpha", "stream": False},
        )
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert assistant["content"] == "Research complete."
        assert assistant["status"] == "complete"

        tool_names = [
            tool["function"]["name"] for tool in provider.calls[0]["tools"]
        ]
        assert "web_research" in tool_names
        assert "web_search" in tool_names
        # Pipeline synthesis itself uses stream_chat, so the follow-up chat
        # round is the last recorded provider call.
        tool_messages = [
            message
            for message in provider.calls[-1]["messages"]
            if message["role"] == "tool"
        ]
        assert len(tool_messages) == 1
        content = tool_messages[0]["content"]
        payload = json.loads(content[len("<tool_result>") : -len("</tool_result>")])
        assert payload["tool"] == "web_research"
        assert payload["result"]["answer"] == "Grounded answer [S1]."
        assert payload["result"]["sources"][0]["url"] == (
            "https://example.org/researched"
        )

        approvals = client.get("/tools/approvals", params={"status": "pending"}).json()
        assert approvals["total"] == 0
        sources = client.get("/research/sources").json()
        assert sources["total"] == 1
        assert sources["sources"][0]["url"] == "https://example.org/researched"

        direct = asyncio.run(
            client.app.state.tools.execute_chat_auto_approved(
                "web_research",
                {"question": "What is synthetic alpha?", "mode": "quick"},
            )
        )
        assert direct["tool"] == "web_research"
        assert direct["result"]["answer"] == "Grounded answer [S1]."
        assert direct["result"]["sources"][0]["provider"] == "fake-search"


def test_chat_web_research_timeout_respects_research_budget(tmp_path):
    class SlowSearchProvider(FakeSearchProvider):
        async def search(self, query: str, *, max_results: int = 5):
            await asyncio.sleep(0.2)
            return await super().search(query, max_results=max_results)

    policy_path = tmp_path / "tool_policy.yaml"
    policy_path.write_text(
        "\n".join(
            [
                "version: 1",
                "auto_approve:",
                "  - web_search",
                "  - read_webpage",
                "  - web_research",
                "limits:",
                "  max_tool_calls_per_turn: 6",
                "  max_model_round_trips_per_turn: 5",
                "  max_web_searches_per_turn: 3",
                "  max_web_searches_per_day: 20",
                "  per_tool_timeout_seconds: 0.05",
                "  turn_timeout_seconds: 10",
                "  max_tool_result_chars: 8000",
            ]
        ),
        encoding="utf-8",
    )
    provider = MockProvider(
        chunks=["Grounded answer [S1]."],
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_research",
                        name="web_research",
                        arguments=json.dumps(
                            {"question": "What is synthetic beta?", "mode": "quick"}
                        ),
                    )
                )
            ],
            [TextDelta("Research complete.")],
        ],
    )
    searcher = SlowSearchProvider(
        results=[_result("https://example.org/slow", "Slow")]
    )
    with phase6_client(
        tmp_path,
        settings_overrides={
            "tool_policy_file": policy_path,
            "research_time_budget_seconds": 1.0,
        },
        provider=provider,
        search_provider=searcher,
        web_fetcher=_pages("https://example.org/slow"),
    ) as client:
        conversation = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation}/messages",
            json={"content": "research synthetic beta", "stream": False},
        )
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert assistant["content"] == "Research complete."
        assert assistant["status"] == "complete"
        tool_messages = [
            message
            for message in provider.calls[-1]["messages"]
            if message["role"] == "tool"
        ]
        assert len(tool_messages) == 1
        payload = json.loads(
            tool_messages[0]["content"][len("<tool_result>") : -len("</tool_result>")]
        )
        assert payload["tool"] == "web_research"
        assert payload["result"]["answer"] == "Grounded answer [S1]."
