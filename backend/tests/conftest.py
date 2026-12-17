"""Pytest fixtures for offline backend tests."""

from __future__ import annotations

from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.helpers import MockProvider, login, make_settings


@pytest.fixture
def provider() -> MockProvider:
    return MockProvider()


@pytest.fixture
def settings(tmp_path, provider):
    return make_settings(tmp_path)


@pytest.fixture
def client(settings, provider) -> Iterator[TestClient]:
    app = create_app(settings=settings, provider=provider)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def authed_client(client) -> TestClient:
    response = login(client)
    assert response.status_code == 200
    return client
