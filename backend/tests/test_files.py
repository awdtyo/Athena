"""Phase 6C allowlisted file intelligence tests."""

from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

import pytest

from backend.tests.helpers import MockProvider
from backend.tests.phase6_helpers import (
    make_docx,
    make_pdf,
    make_pptx,
    make_xlsx,
    phase6_client,
)


def _write(path: Path, data: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_bytes(data)


def _setup_root(tmp_path: Path) -> tuple[Path, dict[str, Path]]:
    root = tmp_path / "approved_root"
    root.mkdir()
    files = {
        "notes": root / "notes.txt",
        "plan": root / "docs" / "plan.md",
        "csv": root / "data.csv",
        "tsv": root / "data.tsv",
        "pdf": root / "report.pdf",
        "docx": root / "docs" / "spec.docx",
        "xlsx": root / "sheets" / "budget.xlsx",
        "pptx": root / "slides" / "deck.pptx",
        "unsupported": root / "unsupported.bin",
        "nested": root / "subdir" / "nested.txt",
    }
    _write(
        files["notes"],
        "Synthetic note about alpha project.\nSecond line marker confidential-document-marker-5521.",
    )
    _write(files["plan"], "# Synthetic Plan\n\n- item alpha\n- item beta\n")
    _write(
        files["csv"],
        "name,amount,category\nAlpha,10,ops\nBeta,20,ops\nGamma,30,dev\nMissing,,ops\n",
    )
    _write(files["tsv"], "key\tvalue\nOne\t1\nTwo\t2\n")
    _write(
        files["pdf"],
        make_pdf("Synthetic PDF fact about alpha project"),
    )
    _write(
        files["docx"],
        make_docx(
            ["Synthetic docx paragraph about alpha"],
            [["Item", "Amount"], ["Alpha", "10"], ["Beta", "20"]],
        ),
    )
    _write(
        files["xlsx"],
        make_xlsx(
            [
                ["Item", "Amount", "Group"],
                ["Alpha", 10, "ops"],
                ["Beta", 20, "ops"],
                ["Gamma", 30, "dev"],
            ]
        ),
    )
    _write(
        files["pptx"],
        make_pptx(
            [
                ["Synthetic deck title", "Alpha bullet"],
                ["Second slide alpha"],
            ]
        ),
    )
    _write(files["unsupported"], b"\x00\x01binary")
    _write(files["nested"], "Nested synthetic file.")
    return root, files


def _phase6_files_client(tmp_path: Path, root: Path, **kwargs):
    overrides = {"file_allowed_roots": str(root)}
    overrides.update(kwargs.pop("settings_overrides", {}))
    return phase6_client(
        tmp_path, settings_overrides=overrides, **kwargs
    )


def test_file_endpoints_require_authentication(tmp_path):
    with phase6_client(tmp_path, authenticate=False) as client:
        for method, path in [
            ("GET", "/files/roots"),
            ("GET", "/files/list"),
            ("POST", "/files/process"),
            ("GET", "/files/documents"),
            ("GET", "/files/documents/doc-id"),
            ("POST", "/files/search"),
            ("POST", "/files/analyze"),
            ("POST", "/files/summarize"),
            ("POST", "/files/delete"),
        ]:
            response = client.request(method, path, json={})
            assert response.status_code == 401


def test_file_roots_default_disabled_and_allowlist_metadata(tmp_path):
    with phase6_client(tmp_path / "default") as client:
        roots = client.get("/files/roots").json()
        assert roots["enabled"] is False
        assert roots["roots"] == []
        assert "ATHENA_FILE_ALLOWED_ROOTS" in roots["notice"]
        missing = client.get("/files/list", params={"root_id": "root-missing"})
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "file_root_not_found"
        docs = client.get("/files/documents").json()
        assert docs["documents"] == []
        assert client.post("/files/process", json={"root_id": "root-missing", "relative_path": "a.txt"}).status_code == 404

    root, _files = _setup_root(tmp_path)
    second = tmp_path / "other" / root.name
    second.mkdir(parents=True)
    combined = f"{root}{os.pathsep}{second}"
    with _phase6_files_client(
        tmp_path / "configured",
        root,
        settings_overrides={"file_allowed_roots": combined},
    ) as client:
        response = client.get("/files/roots")
        assert response.status_code == 200
        body = response.json()
        assert body["enabled"] is True
        assert len(body["roots"]) == 2
        assert all(item["id"].startswith("root-") for item in body["roots"])
        assert all(item["available"] is True for item in body["roots"])
        assert body["roots"][0]["label"] == root.name
        assert body["roots"][1]["label"] == f"{root.name} (2)"
        extensions = {item["extension"] for item in body["supported_formats"]}
        assert {
            ".txt",
            ".md",
            ".csv",
            ".tsv",
            ".pdf",
            ".docx",
            ".xlsx",
            ".pptx",
        } <= extensions
        serialized = json.dumps(body)
        assert str(root) not in serialized
        assert str(second) not in serialized


def test_listing_rejects_traversal_absolute_unknown_root_and_escaping_symlinks(
    tmp_path,
):
    root, _files = _setup_root(tmp_path)
    outside = tmp_path / "outside.txt"
    _write(outside, "Outside synthetic secret")
    escape_link = root / "escape.txt"
    os.symlink(outside, escape_link)
    inside_link = root / "inside-link.txt"
    os.symlink(root / "notes.txt", inside_link)
    with _phase6_files_client(tmp_path, root) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        listing = client.get("/files/list", params={"root_id": root_id})
        assert listing.status_code == 200
        body = listing.json()
        names = {entry["name"]: entry for entry in body["entries"]}
        assert names["notes.txt"]["supported"] is True
        assert names["notes.txt"]["kind"] == "file"
        assert names["docs"]["kind"] == "directory"
        assert names["unsupported.bin"]["supported"] is False
        assert "escape.txt" not in names
        assert "inside-link.txt" in names
        serialized = json.dumps(body)
        assert str(root) not in serialized
        assert str(tmp_path) not in serialized

        nested = client.get(
            "/files/list",
            params={"root_id": root_id, "relative_path": "docs"},
        )
        assert nested.status_code == 200
        nested_names = {entry["name"] for entry in nested.json()["entries"]}
        assert nested_names == {"plan.md", "spec.docx"}

        limited = client.get(
            "/files/list", params={"root_id": root_id, "limit": 1}
        )
        assert limited.status_code == 200
        assert len(limited.json()["entries"]) == 1
        assert limited.json()["truncated"] is True

        for bad_path in [
            "../",
            "docs/../../etc/passwd",
            "/etc/passwd",
            "..\\outside.txt",
            "~/notes.txt",
            "C:/windows/win.ini",
            "docs\\plan.md",
        ]:
            response = client.get(
                "/files/list",
                params={"root_id": root_id, "relative_path": bad_path},
            )
            assert response.status_code == 422, bad_path
            assert response.json()["error"]["code"] == "file_path_not_allowed"

        for bad_path in ["../outside.txt", "/etc/passwd", "escape.txt"]:
            response = client.post(
                "/files/process",
                json={"root_id": root_id, "relative_path": bad_path},
            )
            assert response.status_code == 422, bad_path
        assert client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "missing.txt"},
        ).status_code == 404
        assert client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "docs"},
        ).status_code == 422
        assert client.get(
            "/files/list",
            params={"root_id": root_id, "relative_path": "docs/plan.md"},
        ).status_code == 422


def test_process_supported_formats_search_and_local_summary(tmp_path):
    root, _files = _setup_root(tmp_path)
    provider = MockProvider(chunks=["Synthetic external summary."])
    with _phase6_files_client(tmp_path, root, provider=provider) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        expected = {
            "notes.txt": "Synthetic note about alpha project",
            "docs/plan.md": "Synthetic Plan",
            "data.csv": "Alpha,10,ops",
            "data.tsv": "One\t1",
            "report.pdf": "Synthetic PDF fact about alpha project",
            "docs/spec.docx": "Synthetic docx paragraph about alpha",
            "sheets/budget.xlsx": "Alpha",
            "slides/deck.pptx": "Synthetic deck title",
        }
        processed: dict[str, dict] = {}
        for relative_path, expected_text in expected.items():
            response = client.post(
                "/files/process",
                json={"root_id": root_id, "relative_path": relative_path},
            )
            assert response.status_code == 201, (relative_path, response.text)
            document = response.json()["document"]
            processed[relative_path] = document
            assert document["root_id"] == root_id
            assert document["relative_path"] == relative_path
            assert document["display_name"] == Path(relative_path).name
            assert document["has_text"] is True
            assert document["char_count"] > 0
            assert document["word_count"] > 0
            assert document["status"] == "processed"
            assert str(root) not in json.dumps(document)

        fetched = client.get(f"/files/documents/{processed['data.csv']['id']}")
        assert fetched.status_code == 200
        detail = fetched.json()["document"]
        assert "Alpha,10,ops" in detail["extracted_text"]
        assert detail["tables"][0]["columns"] == ["name", "amount", "category"]

        listing = client.get("/files/documents")
        assert listing.status_code == 200
        assert listing.json()["total"] == len(expected)
        assert "extracted_text" not in listing.json()["documents"][0]
        filtered = client.get(
            "/files/documents", params={"root_id": root_id}
        )
        assert filtered.json()["total"] == len(expected)
        assert client.get("/files/documents/does-not-exist").status_code == 404

        search = client.post("/files/search", json={"query": "alpha"})
        assert search.status_code == 200
        body = search.json()
        matched_names = {item["display_name"] for item in body["results"]}
        assert {
            "notes.txt",
            "plan.md",
            "data.csv",
            "report.pdf",
            "spec.docx",
            "budget.xlsx",
            "deck.pptx",
        } <= matched_names
        assert body["total_matches"] >= 7
        assert all("snippet" in item for item in body["results"])
        restricted = client.post(
            "/files/search",
            json={
                "query": "alpha",
                "document_ids": [processed["notes.txt"]["id"]],
            },
        )
        assert restricted.json()["total_matches"] == 1
        assert restricted.json()["results"][0]["display_name"] == "notes.txt"
        assert client.post(
            "/files/search", json={"query": "   "}
        ).status_code == 422
        assert client.post(
            "/files/search",
            json={"query": "alpha", "document_ids": ["missing"]},
        ).status_code == 404
        assert client.post(
            "/files/search",
            json={"query": "alpha word", "document_ids": []},
        ).status_code == 422

        local = client.post(
            "/files/summarize",
            json={
                "document_id": processed["docs/plan.md"]["id"],
                "mode": "local",
                "max_sentences": 2,
                "focus": "alpha",
            },
        )
        assert local.status_code == 200
        summary = local.json()
        assert summary["mode"] == "local"
        assert summary["external_processing"] is False
        assert summary["consent_confirmed"] is False
        assert summary["sent_chars"] == 0
        assert "Synthetic Plan" in summary["summary"]
        assert provider.calls == []
        assert client.post(
            "/files/summarize",
            json={
                "document_id": processed["notes.txt"]["id"],
                "mode": "local",
                "max_sentences": 0,
            },
        ).status_code == 422

        log_text = (tmp_path / "logs" / "athena.log").read_text(encoding="utf-8")
        assert "confidential-document-marker-5521" not in log_text
        assert str(root) not in log_text


def test_table_analysis_preview_describe_aggregate_and_validation(tmp_path):
    root, _files = _setup_root(tmp_path)
    with _phase6_files_client(tmp_path, root) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        csv_doc = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "data.csv"},
        ).json()["document"]
        docx_doc = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "docs/spec.docx"},
        ).json()["document"]
        txt_doc = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "notes.txt"},
        ).json()["document"]

        preview = client.post(
            "/files/analyze",
            json={
                "document_id": csv_doc["id"],
                "operation": "preview",
                "limit": 2,
            },
        )
        assert preview.status_code == 200
        preview_body = preview.json()
        assert preview_body["operation"] == "preview"
        assert preview_body["returned_rows"] == 2
        assert preview_body["rows"] == [
            ["Alpha", "10", "ops"],
            ["Beta", "20", "ops"],
        ]

        described = client.post(
            "/files/analyze",
            json={"document_id": csv_doc["id"], "operation": "describe"},
        )
        assert described.status_code == 200
        descriptions = {
            item["name"]: item
            for item in described.json()["descriptions"]
        }
        assert descriptions["name"]["inferred_type"] == "text"
        assert descriptions["amount"]["inferred_type"] == "number"
        assert descriptions["amount"]["non_empty"] == 3
        assert descriptions["amount"]["empty"] == 1
        assert descriptions["amount"]["min"] == 10.0
        assert descriptions["amount"]["max"] == 30.0
        assert descriptions["amount"]["mean"] == 20.0

        grouped = client.post(
            "/files/analyze",
            json={
                "document_id": csv_doc["id"],
                "operation": "aggregate",
                "function": "sum",
                "column": "amount",
                "group_by": "category",
            },
        )
        assert grouped.status_code == 200
        groups = {
            item["group"]: item["value"] for item in grouped.json()["groups"]
        }
        assert groups == {"dev": 30.0, "ops": 30.0}
        filtered = client.post(
            "/files/analyze",
            json={
                "document_id": csv_doc["id"],
                "operation": "aggregate",
                "function": "avg",
                "column": "amount",
                "filter_column": "category",
                "filter_value": "ops",
            },
        )
        assert filtered.status_code == 200
        assert filtered.json()["groups"][0]["value"] == 15.0
        assert filtered.json()["rows_considered"] == 3
        counted = client.post(
            "/files/analyze",
            json={
                "document_id": csv_doc["id"],
                "operation": "aggregate",
                "function": "count",
                "column": "amount",
            },
        )
        assert counted.json()["groups"][0]["value"] == 3
        docx_table = client.post(
            "/files/analyze",
            json={
                "document_id": docx_doc["id"],
                "operation": "aggregate",
                "function": "max",
                "column": "Amount",
            },
        )
        assert docx_table.status_code == 200
        assert docx_table.json()["groups"][0]["value"] == 20.0

        assert client.post(
            "/files/analyze",
            json={"document_id": txt_doc["id"], "operation": "describe"},
        ).status_code == 422
        assert client.post(
            "/files/analyze",
            json={
                "document_id": csv_doc["id"],
                "operation": "aggregate",
                "function": "sum",
                "column": "name",
            },
        ).status_code == 422
        assert client.post(
            "/files/analyze",
            json={
                "document_id": csv_doc["id"],
                "operation": "aggregate",
                "function": "sum",
                "column": "amount",
                "filter_column": "category",
            },
        ).status_code == 422
        assert client.post(
            "/files/analyze",
            json={
                "document_id": csv_doc["id"],
                "operation": "aggregate",
                "function": "sum",
                "column": "unknown",
            },
        ).status_code == 422
        assert client.post(
            "/files/analyze",
            json={
                "document_id": csv_doc["id"],
                "operation": "preview",
                "table_index": 5,
            },
        ).status_code == 422
        assert client.post(
            "/files/analyze",
            json={"document_id": "missing", "operation": "describe"},
        ).status_code == 404


def test_external_summary_requires_consent_truncates_and_logs_safely(tmp_path):
    root, _files = _setup_root(tmp_path)
    long_text = (
        "Synthetic long document introduction. "
        + ("synthetic filler words " * 100)
        + "confidential-tail-marker-3319"
    )
    _write(root / "long.txt", long_text)
    provider = MockProvider(chunks=["Synthetic provider summary."])
    with _phase6_files_client(
        tmp_path,
        root,
        provider=provider,
        settings_overrides={"file_external_summary_max_chars": 500},
    ) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        document = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "long.txt"},
        ).json()["document"]
        document_id = document["id"]

        refused = client.post(
            "/files/summarize",
            json={"document_id": document_id, "mode": "external"},
        )
        assert refused.status_code == 409
        assert (
            refused.json()["error"]["code"]
            == "external_processing_consent_required"
        )
        assert provider.calls == []

        confirmed = client.post(
            "/files/summarize",
            json={
                "document_id": document_id,
                "mode": "external",
                "focus": "synthetic risk",
                "confirm_external": True,
            },
        )
        assert confirmed.status_code == 200
        body = confirmed.json()
        assert body["mode"] == "external"
        assert body["external_processing"] is True
        assert body["consent_confirmed"] is True
        assert body["truncated"] is True
        assert body["sent_chars"] == 500
        assert body["document_chars"] == len(long_text)
        assert body["summary"] == "Synthetic provider summary."
        assert body["attribution"]["provider_id"] == "mock"
        assert "document_truncated_for_external_summary" in body["warnings"]
        assert len(provider.calls) == 1
        messages = provider.calls[0]["messages"]
        assert [message["role"] for message in messages] == ["system", "user"]
        assert "untrusted" in messages[0]["content"].lower()
        assert "<<<UNTRUSTED DOCUMENT EXCERPT START>>>" in messages[1]["content"]
        assert "confidential-tail-marker-3319" not in messages[1]["content"]
        assert "Synthetic long document introduction." in messages[1]["content"]

        log_text = (tmp_path / "logs" / "athena.log").read_text(encoding="utf-8")
        assert "confidential-tail-marker-3319" not in log_text
        assert "Synthetic long document introduction" not in log_text
        assert "confidential-document-marker-5521" not in log_text
        assert str(root) not in log_text


def test_delete_processed_document_requires_confirmation_and_keeps_original(
    tmp_path,
):
    root, files = _setup_root(tmp_path)
    with _phase6_files_client(tmp_path, root) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        document = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "notes.txt"},
        ).json()["document"]
        original_before = files["notes"].read_bytes()

        refused = client.post(
            "/files/delete",
            json={"document_id": document["id"], "confirm": False},
        )
        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "confirmation_required"
        assert client.get(f"/files/documents/{document['id']}").status_code == 200

        deleted = client.post(
            "/files/delete",
            json={"document_id": document["id"], "confirm": True},
        )
        assert deleted.status_code == 200
        assert deleted.json() == {
            "deleted": True,
            "document_id": document["id"],
            "original_file_modified": False,
        }
        assert client.get(f"/files/documents/{document['id']}").status_code == 404
        assert files["notes"].exists()
        assert files["notes"].read_bytes() == original_before
        assert client.post(
            "/files/delete",
            json={"document_id": document["id"], "confirm": True},
        ).status_code == 404


def test_unsupported_files_size_limits_and_archive_safety(tmp_path):
    root, _files = _setup_root(tmp_path)
    with _phase6_files_client(tmp_path, root) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        unsupported = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "unsupported.bin"},
        )
        assert unsupported.status_code == 422
        assert unsupported.json()["error"]["code"] == "unsupported_file_type"

    # Oversized plain file limit.
    big_root = tmp_path / "big_root"
    big_root.mkdir()
    _write(big_root / "big.txt", "x" * 2000)
    with _phase6_files_client(
        tmp_path / "big",
        big_root,
        settings_overrides={"file_max_bytes": 1024},
    ) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        big = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "big.txt"},
        )
        assert big.status_code == 413
        assert big.json()["error"]["code"] == "file_too_large"

    # XML DOCTYPE/ENTITY declarations and oversized ZIP members are rejected.
    evil_root = tmp_path / "evil_root"
    evil_root.mkdir()
    document = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>&xxe;</w:t>'
        "</w:r></w:p></w:body></w:document>"
    )
    _write(
        evil_root / "evil.docx",
        _zip({"word/document.xml": document.encode("utf-8")}),
    )
    _write(
        evil_root / "large_member.docx",
        _zip({"word/document.xml": b"<w:document>" + b"A" * 5000 + b"</w:document>"}),
    )
    _write(evil_root / "garbage.pdf", b"not a real pdf")
    _write(
        evil_root / "missing_docx.docx",
        _zip({"other.xml": b"<root/>"}),
    )
    with _phase6_files_client(
        tmp_path / "evil",
        evil_root,
        settings_overrides={"file_max_zip_member_bytes": 1024},
    ) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        xxe = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "evil.docx"},
        )
        assert xxe.status_code == 422
        assert xxe.json()["error"]["code"] == "unsafe_document"
        assert "passwd" not in xxe.text

        member = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "large_member.docx"},
        )
        assert member.status_code == 413
        assert member.json()["error"]["code"] == "file_too_large"

        garbage = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "garbage.pdf"},
        )
        assert garbage.status_code == 422
        assert garbage.json()["error"]["code"] == "file_parse_failed"

        missing = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "missing_docx.docx"},
        )
        assert missing.status_code == 422
        assert missing.json()["error"]["code"] == "file_parse_failed"


def _zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()
