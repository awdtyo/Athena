"""Onboarding lifecycle, probes and secret-free checklist tests."""

from __future__ import annotations

from typing import Any

from backend.app.user_settings import (
    CURRENT_ONBOARDING_VERSION,
    build_checklist,
    mark_onboarding_complete,
    reset_onboarding,
)
from backend.tests.helpers import DEFAULT_API_KEY, DEFAULT_PASSWORD


class _FakeProvider:
    def __init__(self, configured: bool) -> None:
        self.is_configured = configured


class _BrokenRepo:
    def list_tasks(self, **_kwargs: Any) -> Any:
        raise RuntimeError("synthetic repo failure")

    def list_reminders(self, **_kwargs: Any) -> Any:
        raise RuntimeError("synthetic repo failure")


class _BrokenMemoryRepo:
    def list_memories(self, **_kwargs: Any) -> Any:
        raise RuntimeError("synthetic memory failure")


def _by_id(client) -> tuple[dict[str, Any], dict[str, Any]]:
    body = client.get("/settings/overview").json()
    checklist = body["checklist"]
    return checklist, {item["id"]: item for item in checklist["items"]}


def test_existing_install_auto_completes_without_fresh_nag(authed_client) -> None:
    checklist, by_id = _by_id(authed_client)
    assert by_id["auth"]["complete"] is True
    assert by_id["provider"]["complete"] is True
    assert checklist["required_complete"] is True
    assert checklist["onboarding_completed"] is True
    assert checklist["onboarding_completed_at"]
    assert checklist["onboarding_version"] == CURRENT_ONBOARDING_VERSION
    assert checklist["onboarding_current_version"] == CURRENT_ONBOARDING_VERSION

    # Dismissing hides Today only; it does not erase completion state.
    dismissed = authed_client.post("/settings/checklist/dismiss").json()["checklist"]
    assert dismissed["dismissed"] is True
    assert dismissed["onboarding_completed"] is True
    restored = authed_client.post("/settings/checklist/restore").json()["checklist"]
    assert restored["dismissed"] is False


def test_fresh_install_lifecycle_ready_complete_idempotent_and_reset(
    authed_client,
) -> None:
    client = authed_client
    app_settings = client.app.state.app_settings
    reset_onboarding(app_settings)
    original_provider = client.app.state.provider
    client.app.state.provider = _FakeProvider(False)
    try:
        checklist, by_id = _by_id(client)
        assert checklist["onboarding_completed"] is False
        assert checklist["onboarding_completed_at"] is None
        assert checklist["required_complete"] is False
        assert checklist["required_remaining"] == 1
        assert checklist["ready"] is False
        assert by_id["provider"]["complete"] is False
        assert by_id["provider"]["optional"] is False
        assert by_id["timezone"]["complete"] is False
        assert "Not configured" in by_id["provider"]["detail"]

        # Optional items never block completion of required steps.
        by_id["provider"]
        client.app.state.provider = _FakeProvider(True)
        checklist, by_id = _by_id(client)
        assert checklist["required_complete"] is True
        assert checklist["ready"] is True
        assert checklist["onboarding_completed"] is False
        assert by_id["timezone"]["complete"] is False
        assert by_id["telegram"]["complete"] is False

        confirmed = client.post("/settings/timezone/confirm")
        assert confirmed.status_code == 200
        confirmed_body = confirmed.json()
        assert confirmed_body["timezone_confirmed"] is True
        assert (
            {item["id"]: item for item in confirmed_body["checklist"]["items"]}[
                "timezone"
            ]["complete"]
            is True
        )

        client.app.state.productivity_repo.create_task(
            title="Onboarding probe task",
            description="",
            priority="medium",
            due_at=None,
            source="test",
        )
        checklist, by_id = _by_id(client)
        assert by_id["first_action"]["complete"] is True

        first = client.post("/settings/checklist/complete")
        assert first.status_code == 200
        first_checklist = first.json()["checklist"]
        assert first_checklist["onboarding_completed"] is True
        completed_at = first_checklist["onboarding_completed_at"]
        assert completed_at
        assert first_checklist["onboarding_version"] == CURRENT_ONBOARDING_VERSION

        second = client.post("/settings/checklist/complete")
        assert second.status_code == 200
        assert (
            second.json()["checklist"]["onboarding_completed_at"] == completed_at
        )

        reset_onboarding(app_settings)
        checklist, _ = _by_id(client)
        assert checklist["onboarding_completed"] is False
        assert checklist["onboarding_completed_at"] is None
        assert checklist["dismissed"] is False
        assert checklist["ready"] is True
    finally:
        client.app.state.provider = original_provider


def test_first_action_probe_errors_mark_incomplete_without_failing_overview(
    authed_client,
) -> None:
    client = authed_client
    reset_onboarding(client.app.state.app_settings)
    original_productivity = client.app.state.productivity_repo
    original_memory = client.app.state.memory_repository
    client.app.state.productivity_repo = _BrokenRepo()
    client.app.state.memory_repository = _BrokenMemoryRepo()
    try:
        overview = client.get("/settings/overview")
        assert overview.status_code == 200
        by_id = {
            item["id"]: item for item in overview.json()["checklist"]["items"]
        }
        assert by_id["first_action"]["complete"] is False
    finally:
        client.app.state.productivity_repo = original_productivity
        client.app.state.memory_repository = original_memory


def test_provider_test_success_records_manual_tested_flag(tmp_path) -> None:
    from pathlib import Path

    from fastapi.testclient import TestClient

    from backend.app.main import create_app
    from backend.llm.registry import ModelRegistry
    from backend.tests.helpers import MockProvider, login, make_settings
    from backend.tests.test_ux_phase7 import _write_registry

    registry_path = _write_registry(tmp_path)
    providers = {"alpha": MockProvider(name="alpha", model="alpha", chunks=["OK"])}
    settings = make_settings(tmp_path, models_config_file=registry_path)
    app = create_app(
        settings=settings,
        model_registry=ModelRegistry.load(registry_path),
        providers=providers,
    )
    client = TestClient(app)
    try:
        with client:
            assert login(client).status_code == 200
            reset_onboarding(app.state.app_settings)
            before = {
                item["id"]: item
                for item in client.get("/settings/overview").json()["checklist"]["items"]
            }
            assert "tested successfully" not in before["provider"]["detail"].lower()
            result = client.post(
                "/settings/provider-test", json={"model_key": "alpha"}
            )
            assert result.status_code == 200
            assert result.json()["ok"] is True
            after = {
                item["id"]: item
                for item in client.get("/settings/overview").json()["checklist"]["items"]
            }
            assert after["provider"]["detail"] == "Configured and tested successfully."
            serialized = client.get("/settings/overview").text
            assert DEFAULT_API_KEY not in serialized
            assert DEFAULT_PASSWORD not in serialized
            assert "Reply with the single word OK." not in serialized
    finally:
        client.close()


def test_completion_helpers_are_idempotent_and_reset_restores_card(
    authed_client,
) -> None:
    app_settings = authed_client.app.state.app_settings
    reset_onboarding(app_settings)
    first = mark_onboarding_complete(app_settings)
    second = mark_onboarding_complete(app_settings)
    assert first == second
    assert build_checklist(authed_client.app)["onboarding_completed"] is True
    reset_onboarding(app_settings)
    checklist = build_checklist(authed_client.app)
    assert checklist["onboarding_completed"] is False
    assert checklist["dismissed"] is False
