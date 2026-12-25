"""Managed personal document upload library tests (local, offline)."""

from __future__ import annotations

import time
from pathlib import Path

from backend.tests.phase6_helpers import (
    make_pdf,
    make_xlsx,
    phase6_client,
)


def _upload(client, filename: str, data: bytes, content_type: str):
    return client.post(
        "/files/uploads",
        params={"filename": filename},
        content=data,
        headers={"content-type": content_type},
    )


def _wait_ready(client, document_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        response = client.get(f"/files/uploads/{document_id}")
        assert response.status_code == 200
        last = response.json()["document"]
        if last["status"] in {"ready", "failed", "needs_ocr"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"upload did not finish processing: {last}")


def test_upload_endpoints_require_authentication(tmp_path):
    with phase6_client(tmp_path, authenticate=False) as client:
        for method, path in [
            ("POST", "/files/uploads"),
            ("GET", "/files/uploads"),
            ("GET", "/files/uploads/doc-id"),
            ("GET", "/files/uploads/doc-id/outline"),
            ("POST", "/files/uploads/search"),
        ]:
            response = client.request(method, path, json={})
            assert response.status_code == 401


def test_upload_text_validates_ingests_and_exposes_analysis(tmp_path):
    with phase6_client(tmp_path) as client:
        data = (
            b"# Project Notes\n\n"
            b"Alpha project discusses quarterly planning and budget details. "
            b"This synthetic note mentions a unique-token-5581 for search.\n"
        )
        response = _upload(client, "notes.md", data, "text/markdown")
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["deduplicated"] is False
        document = body["document"]
        assert document["source"] == "upload"
        assert document["display_name"] == "notes.md"
        assert document["status"] in {"processing", "ready"}
        assert "storage_id" not in document
        document_id = document["id"]

        ready = _wait_ready(client, document_id)
        assert ready["status"] == "ready"
        assert ready["word_count"] > 0
        assert ready["analysis"]["local_only"] is True
        assert ready["analysis"]["local_summary"]
        assert "Project Notes" in ready["analysis"]["outline"]
        assert ready["chunk_count"] >= 1
        assert len(ready["chunks"]) == ready["chunk_count"]
        assert ready["chunks"][0]["citation"].startswith("notes.md, section")

        # Stored original lives under the managed dir with an opaque name.
        upload_dir = client.test_settings.effective_upload_dir
        stored = list(upload_dir.glob("*.bin"))
        assert len(stored) == 1
        assert stored[0].name != "notes.md"
        assert stored[0].stat().st_mode & 0o222 == 0

        outline = client.get(f"/files/uploads/{document_id}/outline").json()
        assert outline["display_name"] == "notes.md"
        assert outline["outline"]
        assert outline["locators"]

        # Local summary through the existing summarize path works for uploads.
        summary = client.post(
            "/files/summarize",
            json={"document_id": document_id, "mode": "local"},
        )
        assert summary.status_code == 200
        assert summary.json()["external_processing"] is False
        assert "Alpha project" in summary.json()["summary"]

        # Uploads do not leak into the allowlisted root document listing.
        root_docs = client.get("/files/documents").json()
        assert root_docs["total"] == 0
        assert root_docs["documents"] == []

        listing = client.get("/files/uploads").json()
        assert listing["total"] == 1
        assert listing["library"]["used_bytes"] == len(data)
        assert client.get("/files/uploads/doc-missing").status_code == 404


def test_upload_validation_rejects_unsafe_unsupported_and_mismatched(tmp_path):
    with phase6_client(tmp_path) as client:
        macro = _upload(
            client,
            "macro.docm",
            b"PK\x03\x04fake",
            "application/vnd.ms-word.document.macroEnabled.12",
        )
        assert macro.status_code == 422
        assert macro.json()["error"]["code"] == "unsafe_file_type"

        unsupported = _upload(client, "tool.exe", b"MZ\x90\x00", "application/octet-stream")
        assert unsupported.status_code == 422
        assert unsupported.json()["error"]["code"] == "unsupported_file_type"

        mismatch = _upload(client, "fake.pdf", b"not a pdf", "application/pdf")
        assert mismatch.status_code == 422
        assert mismatch.json()["error"]["code"] == "file_content_mismatch"

        mime_mismatch = _upload(client, "notes.txt", b"plain text", "application/pdf")
        assert mime_mismatch.status_code == 422
        assert mime_mismatch.json()["error"]["code"] == "file_content_mismatch"

        empty = _upload(client, "empty.txt", b"", "text/plain")
        assert empty.status_code in {413, 422}

        missing_name = client.post(
            "/files/uploads", content=b"hello", headers={"content-type": "text/plain"}
        )
        assert missing_name.status_code == 422

        traversal = _upload(client, "../../evil.txt", b"hello world", "text/plain")
        assert traversal.status_code == 201
        assert traversal.json()["document"]["display_name"] == "evil.txt"
        assert client.get("/files/uploads").json()["total"] == 1


def test_upload_size_and_quota_limits(tmp_path):
    with phase6_client(
        tmp_path,
        settings_overrides={
            "upload_max_bytes": 2048,
            "upload_library_quota_bytes": 1024 * 1024,
        },
    ) as client:
        too_large = _upload(client, "big.txt", b"a" * 4096, "text/plain")
        assert too_large.status_code == 413
        assert too_large.json()["error"]["code"] == "file_too_large"

    with phase6_client(
        tmp_path / "quota",
        settings_overrides={
            "upload_max_bytes": 4 * 1024 * 1024,
            "upload_library_quota_bytes": 1024 * 1024,
        },
    ) as client:
        first = _upload(client, "one.txt", b"a" * 800_000, "text/plain")
        assert first.status_code == 201
        _wait_ready(client, first.json()["document"]["id"])
        second = _upload(client, "two.txt", b"b" * 800_000, "text/plain")
        assert second.status_code == 413
        assert second.json()["error"]["code"] == "library_quota_exceeded"


def test_upload_deduplicates_by_content_hash(tmp_path):
    with phase6_client(tmp_path) as client:
        data = b"Synthetic duplicate content marker 9921."
        first = _upload(client, "first.txt", data, "text/plain")
        assert first.status_code == 201
        assert first.json()["deduplicated"] is False
        first_id = first.json()["document"]["id"]
        _wait_ready(client, first_id)

        second = _upload(client, "second.txt", data, "text/plain")
        assert second.status_code == 201
        assert second.json()["deduplicated"] is True
        assert second.json()["document"]["id"] == first_id
        assert client.get("/files/uploads").json()["total"] == 1
        assert len(list(client.test_settings.effective_upload_dir.glob("*.bin"))) == 1


def test_pdf_chunk_search_citations_and_delete_cleanup(tmp_path):
    with phase6_client(tmp_path) as client:
        pdf = make_pdf("Quarterly revenue grew because of alpha subscriptions.")
        response = _upload(client, "report.pdf", pdf, "application/pdf")
        assert response.status_code == 201
        document_id = response.json()["document"]["id"]
        ready = _wait_ready(client, document_id)
        assert ready["status"] == "ready"

        search = client.post(
            "/files/uploads/search",
            json={"query": "alpha subscriptions"},
        )
        assert search.status_code == 200
        body = search.json()
        assert body["count"] >= 1
        hit = body["results"][0]
        assert hit["document_id"] == document_id
        assert hit["citation"] == "report.pdf, p. 1"
        assert "alpha" in hit["snippet"].lower()
        assert hit["score"] >= 0

        # Search restricted to a non-matching document id returns nothing.
        none = client.post(
            "/files/uploads/search",
            json={"query": "alpha", "document_ids": ["missing-id"]},
        )
        assert none.status_code == 200
        assert none.json()["count"] == 0

        upload_dir = client.test_settings.effective_upload_dir
        assert len(list(upload_dir.glob("*.bin"))) == 1

        unconfirmed = client.post(
            "/files/delete", json={"document_id": document_id, "confirm": False}
        )
        assert unconfirmed.status_code in {400, 409, 422}
        assert len(list(upload_dir.glob("*.bin"))) == 1

        deleted = client.post(
            "/files/delete", json={"document_id": document_id, "confirm": True}
        )
        assert deleted.status_code == 200
        assert deleted.json()["stored_original_removed"] is True
        assert deleted.json()["source"] == "upload"
        assert list(upload_dir.glob("*.bin")) == []
        assert client.get("/files/uploads").json()["total"] == 0
        assert client.get(f"/files/uploads/{document_id}").status_code == 404
        after = client.post("/files/uploads/search", json={"query": "alpha"})
        assert after.json()["count"] == 0


def test_scanned_pdf_flagged_needs_ocr(tmp_path):
    with phase6_client(tmp_path) as client:
        response = _upload(
            client, "scan.pdf", make_pdf(""), "application/pdf"
        )
        assert response.status_code == 201
        ready = _wait_ready(client, response.json()["document"]["id"])
        assert ready["status"] == "needs_ocr"
        assert ready["needs_ocr"] is True
        assert ready["error_code"] == "needs_ocr"
        assert ready["error_message"]


def test_upload_tools_resolve_at_filename_and_build_mention_context(tmp_path):
    with phase6_client(tmp_path) as client:
        filename = "DRMS_Semester_Project_Report_Final.pdf"
        data = make_pdf(
            "DRMS Semester Project Report. Alpha project quarterly budget summary."
        )
        upload = _upload(client, filename, data, "application/pdf")
        assert upload.status_code == 201, upload.text
        document_id = upload.json()["document"]["id"]
        ready = _wait_ready(client, document_id)
        assert ready["status"] == "ready"

        for reference in (
            f"@{filename}",
            filename,
            filename.casefold(),
            "DRMS_Semester_Project_Report_Final",
            document_id,
        ):
            outline = client.post(
                "/tools/execute",
                json={
                    "tool_name": "get_uploaded_document_outline",
                    "arguments": {"document_id": reference},
                },
            )
            assert outline.status_code == 200, (reference, outline.text)
            assert outline.json()["result"]["document_id"] == document_id
            assert outline.json()["result"]["locators"]

        summary = client.post(
            "/tools/execute",
            json={
                "tool_name": "summarize_uploaded_document_local",
                "arguments": {"document_id": f"@{filename}", "max_sentences": 2},
            },
        )
        assert summary.status_code == 200, summary.text
        result = summary.json()["result"]
        assert result["document_id"] == document_id
        assert result["external_processing"] is False
        assert "Alpha project" in result["summary"]

        searched = client.post(
            "/tools/execute",
            json={
                "tool_name": "search_uploaded_documents",
                "arguments": {
                    "query": "quarterly budget",
                    "document_ids": [f"@{filename}"],
                },
            },
        )
        assert searched.status_code == 200, searched.text
        assert searched.json()["result"]["count"] >= 1

        missing = client.post(
            "/tools/execute",
            json={
                "tool_name": "summarize_uploaded_document_local",
                "arguments": {"document_id": "@does-not-exist.pdf"},
            },
        )
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "upload_not_found"

        context, references = client.app.state.uploads.build_mention_context(
            f"@{filename} give me a summary of this file"
        )
        assert context is not None
        assert document_id in context
        assert f"@{filename}" in context
        assert "status=ready" in context
        assert "Google Drive" in context
        assert references == [
            {"id": document_id, "display_name": filename, "status": "ready"}
        ]
        assert client.app.state.conversation_turns.upload_service is (
            client.app.state.uploads
        )


def test_upload_filename_resolution_reports_ambiguous_matches(tmp_path):
    with phase6_client(tmp_path) as client:
        first = _upload(client, "report.txt", b"First synthetic report text.", "text/plain")
        second = _upload(client, "REPORT.txt", b"Second synthetic report text.", "text/plain")
        assert first.status_code == 201
        assert second.status_code == 201
        _wait_ready(client, first.json()["document"]["id"])
        _wait_ready(client, second.json()["document"]["id"])

        ambiguous = client.post(
            "/tools/execute",
            json={
                "tool_name": "summarize_uploaded_document_local",
                "arguments": {"document_id": "@report.txt"},
            },
        )
        assert ambiguous.status_code == 409
        error = ambiguous.json()["error"]
        assert error["code"] == "upload_ambiguous"
        assert "exact document ids" in error["message"]


def test_upload_xlsx_table_analysis_and_outline(tmp_path):
    with phase6_client(tmp_path) as client:
        data = make_xlsx([["Item", "Amount"], ["Alpha", 10], ["Beta", 20]])
        response = _upload(
            client,
            "budget.xlsx",
            data,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        assert response.status_code == 201
        document_id = response.json()["document"]["id"]
        ready = _wait_ready(client, document_id)
        assert ready["status"] == "ready"
        assert ready["table_count"] == 1
        assert ready["analysis"]["tables"][0]["columns"] == ["Item", "Amount"]

        analyzed = client.post(
            "/files/analyze",
            json={"document_id": document_id, "operation": "aggregate", "column": "Amount", "function": "sum"},
        )
        assert analyzed.status_code == 200, analyzed.text
        assert analyzed.json()["groups"][0]["value"] == 30

        outline = client.get(f"/files/uploads/{document_id}/outline").json()
        assert outline["tables"]
        assert any(item["locator_type"] == "sheet" for item in outline["locators"])


def test_upload_markdown_chunk_limit_warning(tmp_path):
    with phase6_client(
        tmp_path, settings_overrides={"upload_max_chunks_per_document": 1}
    ) as client:
        text = ("Alpha paragraph with enough words. " * 40).encode()
        response = _upload(client, "long.md", text, "text/markdown")
        assert response.status_code == 201
        ready = _wait_ready(client, response.json()["document"]["id"])
        assert ready["status"] == "ready"
        assert ready["chunk_count"] == 1
        assert "chunk_limit_reached" in ready["warnings"]


def test_document_chat_tools_are_local_and_external_share_requires_approval(tmp_path):
    with phase6_client(tmp_path) as client:
        data = (
            b"# Budget Notes\n\n"
            b"Alpha subscriptions produced revenue growth in the quarter.\n"
        )
        upload = _upload(client, "notes.md", data, "text/markdown")
        document_id = upload.json()["document"]["id"]
        _wait_ready(client, document_id)

        listed = client.post(
            "/tools/execute",
            json={"tool_name": "list_uploaded_documents", "arguments": {}},
        )
        assert listed.status_code == 200
        assert listed.json()["result"]["total"] == 1
        assert "extracted_text" not in listed.json()["result"]["documents"][0]

        searched = client.post(
            "/tools/execute",
            json={
                "tool_name": "search_uploaded_documents",
                "arguments": {"query": "revenue growth"},
            },
        )
        assert searched.status_code == 200
        hits = searched.json()["result"]
        assert hits["count"] >= 1
        assert hits["results"][0]["citation"].startswith("notes.md")
        assert "untrusted" in hits["notice"].lower()

        outline = client.post(
            "/tools/execute",
            json={
                "tool_name": "get_uploaded_document_outline",
                "arguments": {"document_id": document_id},
            },
        )
        assert outline.status_code == 200
        assert outline.json()["result"]["outline"]

        summary = client.post(
            "/tools/execute",
            json={
                "tool_name": "summarize_uploaded_document_local",
                "arguments": {"document_id": document_id, "max_sentences": 2},
            },
        )
        assert summary.status_code == 200
        assert summary.json()["result"]["external_processing"] is False
        assert summary.json()["result"]["sent_chars"] == 0

        # External excerpt sharing needs an explicit approval that names the
        # provider and excerpt scope. Requesting it does not send content.
        provider = client.app.state.model_router
        requested = client.post(
            "/tools/approvals",
            json={
                "tool_name": "summarize_document_external",
                "arguments": {"document_id": document_id, "focus": "revenue"},
            },
        )
        assert requested.status_code == 201, requested.text
        approval = requested.json()["approval"]
        assert "LLM provider" in approval["summary"]
        assert "notes.md" in approval["summary"]
        assert "characters" in approval["summary"]
        assert "revenue" in approval["summary"]

        approved = client.post(f"/tools/approvals/{approval['id']}/approve")
        assert approved.status_code == 200
        executed = client.post(f"/tools/approvals/{approval['id']}/execute")
        assert executed.status_code == 200, executed.text
        result = executed.json()["result"]
        assert result["mode"] == "external"
        assert result["external_processing"] is True
        assert result["consent_confirmed"] is True
        assert result["sent_chars"] > 0
        assert result["attribution"]["provider_id"]
        assert provider is not None


def test_upload_table_analysis_tool(tmp_path):
    with phase6_client(tmp_path) as client:
        upload = _upload(
            client,
            "data.csv",
            b"Item,Amount\nAlpha,10\nBeta,20\n",
            "text/csv",
        )
        document_id = upload.json()["document"]["id"]
        _wait_ready(client, document_id)
        analyzed = client.post(
            "/tools/execute",
            json={
                "tool_name": "analyze_uploaded_document_tables",
                "arguments": {
                    "document_id": document_id,
                    "operation": "aggregate",
                    "column": "Amount",
                    "function": "sum",
                },
            },
        )
        assert analyzed.status_code == 200, analyzed.text
        assert analyzed.json()["result"]["groups"][0]["value"] == 30
