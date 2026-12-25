"""Google Drive filename workflow and Colab notebook tests (mocked HTTP only)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from backend.app.conversation_turns import _google_safe_error
from backend.app.file_parsers import (
    DocumentParseError,
    ParseLimits,
    parse_document,
)
from backend.app.google.errors import GoogleScopeMissingError
from backend.app.google.scopes import required_scopes
from backend.app.prompt import GOOGLE_TOOL_INSTRUCTIONS
from backend.app.tool_retrieval import (
    DEFAULT_CHAT_TOOL_SHORTLIST,
    select_chat_tools,
)
from backend.llm.base import TextDelta, ToolCall, ToolCallEvent
from backend.tests.helpers import MockProvider
from backend.tests.test_google import google_client, save_tokens
from backend.tests.test_google_chat import _google_chat, _tool_payload

NOTEBOOK_MIME = "application/x-ipynb+json"
COLAB_MIME = "application/vnd.google.colaboratory"
IMAGE_BASE64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"


def _notebook(
    *,
    source: str = "print('hello from colab')\nresult = 41 + 1",
    output: str = "hello from colab\n",
) -> dict[str, Any]:
    return {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {"kernelspec": {"name": "python3"}},
        "cells": [
            {
                "cell_type": "markdown",
                "metadata": {},
                "source": ["# Training Notebook\n", "Notes about the run."],
            },
            {
                "cell_type": "code",
                "metadata": {},
                "execution_count": 1,
                "source": source.splitlines(keepends=True),
                "outputs": [
                    {
                        "output_type": "stream",
                        "name": "stdout",
                        "text": output.splitlines(keepends=True),
                    },
                    {
                        "output_type": "display_data",
                        "data": {
                            "image/png": IMAGE_BASE64,
                            "text/plain": ["<Figure size 640x480>"],
                        },
                        "metadata": {},
                    },
                    {
                        "output_type": "execute_result",
                        "execution_count": 1,
                        "data": {"text/plain": ["42"]},
                        "metadata": {},
                    },
                    {
                        "output_type": "error",
                        "ename": "ValueError",
                        "evalue": "synthetic failure",
                        "traceback": ["Traceback line"],
                    },
                ],
            },
        ],
    }


def _notebook_bytes(**kwargs: Any) -> bytes:
    return json.dumps(_notebook(**kwargs)).encode("utf-8")


def _drive_files_handler(
    records: dict[str, dict[str, Any]],
) -> Any:
    """Mock Drive search, metadata and media endpoints for one workspace."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = parse_qs(request.url.query.decode() or "")
        if path == "/drive/v3/files":
            query = params.get("q", [""])[0]
            match = re.search(r"name contains '([^']*)'", query)
            needle = match.group(1).casefold() if match else ""
            files = []
            for file_id, record in records.items():
                name = record["name"]
                if needle and needle not in name.casefold():
                    continue
                files.append(
                    {
                        "id": file_id,
                        "name": name,
                        "mimeType": record["mimeType"],
                    }
                )
            return httpx.Response(200, json={"files": files})
        if path.startswith("/drive/v3/files/"):
            file_id = path.split("/drive/v3/files/", 1)[1].split("/", 1)[0]
            record = records.get(file_id)
            if record is None:
                return httpx.Response(
                    404, json={"error": {"message": "not found"}}
                )
            if "/export" in path:
                return httpx.Response(
                    200,
                    content=record["text"].encode("utf-8"),
                    headers={"content-type": "text/plain"},
                )
            if params.get("alt") == ["media"]:
                content = record.get("content")
                if content is None:
                    content = record["text"].encode("utf-8")
                return httpx.Response(
                    200,
                    content=content,
                    headers={"content-type": record["mimeType"]},
                )
            return httpx.Response(
                200,
                json={
                    "id": file_id,
                    "name": record["name"],
                    "mimeType": record["mimeType"],
                    "ownedByMe": True,
                },
            )
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    return handler


def _schema(name: str, description: str = "") -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": {}},
        },
    }


def test_prompt_and_shortlist_support_filename_drive_workflow() -> None:
    prompt = GOOGLE_TOOL_INSTRUCTIONS
    assert "never ask the user for a Drive file ID" in prompt
    assert "google_drive_search_files" in prompt
    assert "google_drive_read_file" in prompt
    assert "reconnect Google with Drive read access" in prompt

    tools = [
        _schema("list_tasks", "List local tasks."),
        _schema("google_gmail_search", "Search Gmail messages."),
        _schema("google_calendar_list_events", "List calendar events."),
        _schema(
            "google_drive_search_files",
            "Search Google Drive file metadata by file name.",
        ),
        _schema(
            "google_drive_get_file",
            "Read metadata for one Google Drive file.",
        ),
        _schema(
            "google_drive_read_file",
            "Read or export a supported Google Drive file as bounded text.",
        ),
        _schema("google_tasks_list_tasks", "List Google Tasks."),
        _schema("web_search", "Search the web."),
    ]
    selected = select_chat_tools(
        tools, "Summarize my Colab notebook training.ipynb"
    )
    names = [tool["function"]["name"] for tool in selected]
    assert len(selected) <= DEFAULT_CHAT_TOOL_SHORTLIST
    assert "google_drive_search_files" in names
    assert "google_drive_read_file" in names


def test_scope_error_mentions_reconnecting_drive_read_access() -> None:
    assert "Drive read access" in GoogleScopeMissingError().public_message
    message, reconnect = _google_safe_error(
        "google_scope_missing", "internal detail"
    )
    assert reconnect is True
    assert "Drive read access" in message
    assert "internal detail" not in message


def test_drive_search_ranks_filename_matches_and_keeps_duplicates(
    tmp_path: Path,
) -> None:
    records = {
        "id-6": {"name": "old-notes.ipynb", "mimeType": NOTEBOOK_MIME, "text": "x"},
        "id-5": {"name": "notes.ipynb.bak", "mimeType": "text/plain", "text": "x"},
        "id-2": {"name": "notes.ipynb", "mimeType": NOTEBOOK_MIME, "text": "x"},
        "id-1": {"name": "notes.ipynb", "mimeType": NOTEBOOK_MIME, "text": "x"},
    }
    with google_client(
        tmp_path,
        handler=_drive_files_handler(records),
        overrides={"google_read_services": "drive"},
    ) as (client, settings, requests):
        consent = client.put(
            "/google/consent", json={"service": "drive", "granted": True}
        )
        assert consent.status_code == 200
        save_tokens(
            settings,
            scopes=required_scopes(read_services=["drive"], write_features=[]),
        )
        response = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_drive_search_files",
                "arguments": {"query": "notes.ipynb"},
            },
        )
        assert response.status_code == 200
        files = response.json()["result"]["files"]
        assert [item["id"] for item in files] == [
            "id-1",
            "id-2",
            "id-5",
            "id-6",
        ]
        assert [item["name"] for item in files[:2]] == [
            "notes.ipynb",
            "notes.ipynb",
        ]
        search_requests = [
            request
            for request in requests
            if request.url.path == "/drive/v3/files"
        ]
        assert search_requests
        query = parse_qs(search_requests[-1].url.query.decode())["q"][0]
        assert (
            "(name contains 'notes.ipynb' or fullText contains 'notes.ipynb')"
            in query
        )


def test_drive_read_by_filename_resolves_unique_notebook(tmp_path: Path) -> None:
    records = {
        "notebook-1": {
            "name": "training.ipynb",
            "mimeType": NOTEBOOK_MIME,
            "text": "",
            "content": _notebook_bytes(),
        },
        "notebook-2": {
            "name": "other.ipynb",
            "mimeType": NOTEBOOK_MIME,
            "text": "",
            "content": _notebook_bytes(source="print('other')"),
        },
    }
    with google_client(
        tmp_path,
        handler=_drive_files_handler(records),
        overrides={"google_read_services": "drive"},
    ) as (client, settings, _requests):
        assert (
            client.put(
                "/google/consent", json={"service": "drive", "granted": True}
            ).status_code
            == 200
        )
        save_tokens(
            settings,
            scopes=required_scopes(read_services=["drive"], write_features=[]),
        )
        response = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_drive_read_file",
                "arguments": {"file_name": "training.ipynb"},
            },
        )
        assert response.status_code == 200
        result = response.json()["result"]
        assert result["file"]["id"] == "notebook-1"
        assert result["file"]["name"] == "training.ipynb"
        assert result["format"] == "ipynb"
        assert "hello from colab" in result["text"]
        assert "result = 41 + 1" in result["text"]
        assert IMAGE_BASE64 not in json.dumps(result)


def test_drive_read_colab_mime_routes_to_notebook_parser(tmp_path: Path) -> None:
    records = {
        "colab-1": {
            "name": "Colab Notebook",
            "mimeType": COLAB_MIME,
            "text": "",
            "content": _notebook_bytes(source="print('colab mime')"),
        }
    }
    with google_client(
        tmp_path,
        handler=_drive_files_handler(records),
        overrides={"google_read_services": "drive"},
    ) as (client, settings, _requests):
        assert (
            client.put(
                "/google/consent", json={"service": "drive", "granted": True}
            ).status_code
            == 200
        )
        save_tokens(
            settings,
            scopes=required_scopes(read_services=["drive"], write_features=[]),
        )
        response = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_drive_read_file",
                "arguments": {"file_name": "Colab Notebook"},
            },
        )
        assert response.status_code == 200
        result = response.json()["result"]
        assert result["format"] == "ipynb"
        assert "colab mime" in result["text"]


def test_drive_read_by_filename_returns_candidates_on_ambiguity(
    tmp_path: Path,
) -> None:
    records = {
        "notebook-a": {
            "name": "training.ipynb",
            "mimeType": NOTEBOOK_MIME,
            "text": "",
            "content": _notebook_bytes(source="print('a')"),
        },
        "notebook-b": {
            "name": "training.ipynb",
            "mimeType": NOTEBOOK_MIME,
            "text": "",
            "content": _notebook_bytes(source="print('b')"),
        },
    }
    with google_client(
        tmp_path,
        handler=_drive_files_handler(records),
        overrides={"google_read_services": "drive"},
    ) as (client, settings, requests):
        assert (
            client.put(
                "/google/consent", json={"service": "drive", "granted": True}
            ).status_code
            == 200
        )
        save_tokens(
            settings,
            scopes=required_scopes(read_services=["drive"], write_features=[]),
        )
        response = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_drive_read_file",
                "arguments": {"file_name": "training.ipynb"},
            },
        )
        assert response.status_code == 200
        result = response.json()["result"]
        assert result["status"] == "ambiguous"
        assert result["file_name"] == "training.ipynb"
        assert result["count"] == 2
        assert {item["id"] for item in result["candidates"]} == {
            "notebook-a",
            "notebook-b",
        }
        assert "text" not in result
        assert not any(
            request.url.path.startswith("/drive/v3/files/notebook-")
            for request in requests
        )


def test_drive_read_by_filename_reports_missing_file(tmp_path: Path) -> None:
    records = {
        "notebook-1": {
            "name": "training.ipynb",
            "mimeType": NOTEBOOK_MIME,
            "text": "",
            "content": _notebook_bytes(),
        }
    }
    with google_client(
        tmp_path,
        handler=_drive_files_handler(records),
        overrides={"google_read_services": "drive"},
    ) as (client, settings, _requests):
        assert (
            client.put(
                "/google/consent", json={"service": "drive", "granted": True}
            ).status_code
            == 200
        )
        save_tokens(
            settings,
            scopes=required_scopes(read_services=["drive"], write_features=[]),
        )
        response = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_drive_read_file",
                "arguments": {"file_name": "missing.ipynb"},
            },
        )
        assert response.status_code == 404
        error = response.json()["error"]
        assert error["code"] == "google_resource_not_found"
        assert "missing.ipynb" in error["message"]
        assert "was found" in error["message"]


def test_chat_colab_query_exposes_drive_tools_and_reads_by_filename(
    tmp_path: Path,
) -> None:
    records = {
        "notebook-1": {
            "name": "training.ipynb",
            "mimeType": NOTEBOOK_MIME,
            "text": "",
            "content": _notebook_bytes(),
        }
    }
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call-1",
                        name="google_drive_search_files",
                        arguments=json.dumps({"query": "training.ipynb"}),
                    )
                )
            ],
            [
                ToolCallEvent(
                    ToolCall(
                        id="call-2",
                        name="google_drive_read_file",
                        arguments=json.dumps({"file_name": "training.ipynb"}),
                    )
                )
            ],
            [TextDelta("I read training.ipynb.")],
        ]
    )
    with _google_chat(
        tmp_path,
        provider,
        _drive_files_handler(records),
        read_services="drive",
        scopes=required_scopes(read_services=["drive"], write_features=[]),
    ) as (client, conversation_id, _requests, _settings):
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "stream": False,
                "content": "Summarize my Colab notebook training.ipynb",
            },
        )
        assert response.status_code == 200
        first_tools = {
            tool["function"]["name"] for tool in provider.calls[0]["tools"]
        }
        assert "google_drive_search_files" in first_tools
        assert "google_drive_read_file" in first_tools
        tool_messages = [
            message
            for message in provider.calls[-1]["messages"]
            if message["role"] == "tool"
        ]
        payloads = [_tool_payload(message) for message in tool_messages]
        search_payload = next(
            payload
            for payload in payloads
            if payload["tool"] == "google_drive_search_files"
        )
        assert search_payload["result"]["files"][0]["id"] == "notebook-1"
        assert search_payload["result"]["files"][0]["name"] == "training.ipynb"
        read_payload = next(
            payload
            for payload in payloads
            if payload["tool"] == "google_drive_read_file"
        )
        assert read_payload["result"]["file"]["name"] == "training.ipynb"
        assert read_payload["result"]["format"] == "ipynb"
        assert "hello from colab" in read_payload["result"]["text"]


def test_ipynb_parser_extracts_cells_outputs_and_drops_images() -> None:
    notebook = _notebook()
    notebook["cells"][0]["source"].append(
        "badge: data:image/png;base64," + IMAGE_BASE64
    )
    notebook["cells"][1]["outputs"].append(
        {
            "output_type": "display_data",
            "data": {"image/png": IMAGE_BASE64},
            "metadata": {},
        }
    )
    parsed = parse_document(
        json.dumps(notebook).encode("utf-8"),
        ".ipynb",
        filename="training.ipynb",
        limits=ParseLimits(max_text_chars=20000),
    )
    assert parsed.metadata["format"] == "ipynb"
    assert parsed.metadata["cell_count"] == 2
    assert "Cell 1 [markdown]" in parsed.text
    assert "Cell 2 [code]" in parsed.text
    assert "# Training Notebook" in parsed.text
    assert "print('hello from colab')" in parsed.text
    assert "stdout: hello from colab" in parsed.text
    assert "<Figure size 640x480>" in parsed.text
    assert "[image output omitted]" in parsed.text
    assert "42" in parsed.text
    assert "ValueError: synthetic failure" in parsed.text
    assert IMAGE_BASE64 not in parsed.text
    assert "embedded image data omitted" in parsed.text
    assert "kernelspec" not in parsed.text


def test_ipynb_parser_limits_and_invalid_documents() -> None:
    big_output = "x" * 2500
    notebook = _notebook(output=big_output)
    parsed = parse_document(
        json.dumps(notebook).encode("utf-8"),
        ".ipynb",
        filename="big.ipynb",
        limits=ParseLimits(max_text_chars=120),
    )
    assert "output_truncated" in parsed.warnings
    assert "text_truncated" in parsed.warnings
    assert len(parsed.text) <= 120

    many_cells = {
        "nbformat": 4,
        "cells": [
            {"cell_type": "markdown", "source": [f"cell-{index}"]}
            for index in range(1, 502)
        ],
    }
    limited = parse_document(
        json.dumps(many_cells).encode("utf-8"),
        ".ipynb",
        filename="many.ipynb",
        limits=ParseLimits(max_text_chars=200000),
    )
    assert limited.metadata["cell_count"] == 501
    assert "cell_limit_reached" in limited.warnings
    assert "cell-501" not in limited.text

    with pytest.raises(DocumentParseError):
        parse_document(
            b"{not valid json",
            ".ipynb",
            filename="broken.ipynb",
            limits=ParseLimits(),
        )
    with pytest.raises(DocumentParseError):
        parse_document(
            json.dumps({"cells": "not-a-list"}).encode("utf-8"),
            ".ipynb",
            filename="broken.ipynb",
            limits=ParseLimits(),
        )
