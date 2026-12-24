"""Persistence, history and safety tests for research ask runs."""

from __future__ import annotations

import asyncio

from backend.llm.base import ProviderAuthenticationError
from backend.tests.phase6_helpers import (
    FakeSearchProvider,
    phase6_client,
)
from backend.tests.test_research_pipeline import (
    QueueProvider,
    _pages,
    _parse_sse,
    _result,
)


def test_completed_research_run_is_persisted_and_retrievable(tmp_path):
    provider = QueueProvider(["Persisted answer with [S1] and bogus [S9]."])
    searcher = FakeSearchProvider(
        results=[_result("https://example.org/persisted", "Persisted page")]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=_pages("https://example.org/persisted"),
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "What is persisted synthetic alpha?", "mode": "quick"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        final = events[-1][1]
        run_id = final["run_id"]
        assert run_id

        listed = client.get("/research/runs")
        assert listed.status_code == 200
        body = listed.json()
        assert body["total"] == 1
        summary = body["runs"][0]
        assert summary["id"] == run_id
        assert summary["status"] == "completed"
        assert summary["mode"] == "quick"
        assert summary["question"] == "What is persisted synthetic alpha?"
        assert summary["provider"] == "fake-search"
        assert summary["source_count"] == 1
        assert summary["citation_count"] == 1
        assert summary["error_code"] is None
        assert "answer" not in summary
        assert "sources" not in summary

        detail_response = client.get(f"/research/runs/{run_id}")
        assert detail_response.status_code == 200
        run = detail_response.json()["run"]
        assert run["answer"] == final["answer"]
        assert run["plan"] == final["plan"]
        assert run["queries"] == final["plan"]["queries"]
        assert run["grounding"] == final["grounding"]
        assert run["attribution"] == final["attribution"]
        assert run["usage"] == final["usage"]
        assert run["invalid_citations"] == ["[S9]"]
        assert run["citations"][0]["url"] == "https://example.org/persisted"
        assert run["sources"][0]["url"] == "https://example.org/persisted"
        # Raw extracted page text is never persisted in the run payload.
        assert "text" not in run["sources"][0]
        assert run["completed_at"]

        missing = client.get("/research/runs/does-not-exist")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "research_run_not_found"


def test_research_run_endpoints_require_authentication(tmp_path):
    with phase6_client(tmp_path, authenticate=False) as client:
        assert client.get("/research/runs").status_code == 401
        assert client.get("/research/runs/run-id").status_code == 401


def test_failed_research_run_records_only_safe_error_fields(tmp_path):
    secret = "sk-synthetic-secret-should-not-leak"
    provider = QueueProvider([ProviderAuthenticationError(secret)])
    searcher = FakeSearchProvider(
        results=[_result("https://example.org/failed", "Failed page")]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=_pages("https://example.org/failed"),
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "Why did synthetic fail?", "mode": "quick"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "provider_auth_failed"
        assert secret not in events[-1][1]["message"]

        listed = client.get("/research/runs").json()
        assert listed["total"] == 1
        run = listed["runs"][0]
        assert run["status"] == "failed"
        assert run["error_code"] == "provider_auth_failed"
        assert run["error_message"] == "The provider authentication failed."
        assert secret not in run["error_message"]
        assert "answer" not in run

        detail = client.get(f"/research/runs/{run['id']}").json()["run"]
        assert detail["answer"] == ""
        assert detail["error_code"] == "provider_auth_failed"
        assert secret not in str(detail)
        log_text = (tmp_path / "logs" / "athena.log").read_text(
            encoding="utf-8"
        )
        assert secret not in log_text
        assert "Why did synthetic fail?" not in log_text


def test_cancelled_research_run_is_marked_cancelled(tmp_path):
    provider = QueueProvider(["Unused answer [S1]."])
    searcher = FakeSearchProvider(
        results=[_result("https://example.org/cancel", "Cancelled page")]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=_pages("https://example.org/cancel"),
    ) as client:
        research = client.app.state.research

        async def start_and_cancel() -> None:
            generator = research.ask_events("Cancel this synthetic ask", "quick")
            first = await anext(generator)
            assert first[0] == "progress"
            await generator.aclose()

        asyncio.run(start_and_cancel())
        listed = client.get("/research/runs").json()
        assert listed["total"] == 1
        run = listed["runs"][0]
        assert run["status"] == "cancelled"
        assert run["error_code"] is None
        detail = client.get(f"/research/runs/{run['id']}").json()["run"]
        assert detail["status"] == "cancelled"
        assert detail["answer"] == ""


def test_research_run_list_paginates(tmp_path):
    provider = QueueProvider(["First answer [S1].", "Second answer [S1]."])
    searcher = FakeSearchProvider(
        results=[_result("https://example.org/page", "Page")]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        search_provider=searcher,
        web_fetcher=_pages("https://example.org/page"),
    ) as client:
        for question in ("First synthetic question", "Second synthetic question"):
            response = client.post(
                "/research/ask",
                json={"question": question, "mode": "quick"},
            )
            assert response.status_code == 200
        first_page = client.get("/research/runs", params={"limit": 1}).json()
        assert first_page["total"] == 2
        assert len(first_page["runs"]) == 1
        second_page = client.get(
            "/research/runs", params={"limit": 1, "offset": 1}
        ).json()
        assert len(second_page["runs"]) == 1
        assert first_page["runs"][0]["id"] != second_page["runs"][0]["id"]
