"""Structure-aware, paged Google Drive analysis tests (mocked HTTP only)."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qs
from xml.sax.saxutils import escape as xml_escape

import httpx
from pypdf import PdfReader, PdfWriter

from backend.app.google.scopes import required_scopes
from backend.app.prompt import GOOGLE_TOOL_INSTRUCTIONS
from backend.app.tool_retrieval import DRIVE_TOOL_NAMES, select_chat_tools
from backend.llm.base import TextDelta, ToolCall, ToolCallEvent
from backend.tests.helpers import MockProvider
from backend.tests.phase6_helpers import make_docx, make_pdf, make_pptx
from backend.tests.test_google import google_client, save_tokens
from backend.tests.test_google_chat import _google_chat, _tool_payload

GOOGLE_DOCS_MIME = "application/vnd.google-apps.document"
GOOGLE_SHEETS_MIME = "application/vnd.google-apps.spreadsheet"
GOOGLE_SLIDES_MIME = "application/vnd.google-apps.presentation"
DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "presentationml.presentation"
)
IMAGE_BASE64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
PAGE_BUDGET = 5500


def _multi_page_pdf(pages: list[str]) -> bytes:
    writer = PdfWriter()
    for text in pages:
        reader = PdfReader(io.BytesIO(make_pdf(text)))
        writer.add_page(reader.pages[0])
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _sheet_xml(rows: list[list[Any]]) -> bytes:
    row_xml: list[str] = []
    for row_index, row in enumerate(rows, start=1):
        cells: list[str] = []
        for column_index, value in enumerate(row):
            column = chr(ord("A") + column_index)
            ref = f"{column}{row_index}"
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                escaped = xml_escape(str(value))
                cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{escaped}</t></is></c>'
                )
        row_xml.append(f'<row r="{row_index}">{"".join(cells)}</row>')
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
        '2006/main"><sheetData>'
        + "".join(row_xml)
        + "</sheetData></worksheet>"
    )
    return xml.encode("utf-8")


def _multi_sheet_xlsx(sheets: list[tuple[str, list[list[Any]]]]) -> bytes:
    sheet_tags: list[str] = []
    rel_tags: list[str] = []
    files: dict[str, bytes] = {}
    for index, (name, rows) in enumerate(sheets, start=1):
        sheet_tags.append(
            f'<sheet name="{xml_escape(name)}" sheetId="{index}" '
            f'r:id="rId{index}"/>'
        )
        rel_tags.append(
            f'<Relationship Id="rId{index}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/worksheet" '
            f'Target="worksheets/sheet{index}.xml"/>'
        )
        files[f"xl/worksheets/sheet{index}.xml"] = _sheet_xml(rows)
    workbook = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
        '2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
        '2006/relationships"><sheets>'
        + "".join(sheet_tags)
        + "</sheets></workbook>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
        '2006/relationships">'
        + "".join(rel_tags)
        + "</Relationships>"
    )
    files["xl/workbook.xml"] = workbook.encode("utf-8")
    files["xl/_rels/workbook.xml.rels"] = rels.encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _large_markdown(section_count: int = 6, filler_reps: int = 40) -> bytes:
    filler = "Detailed explanation of the process and supporting facts. "
    sections: list[str] = []
    for index in range(1, section_count + 1):
        body = (
            f"Paragraph in section {index}. needle marker section{index}-start. "
            + filler * filler_reps
            + f"needle marker section{index}-end."
        )
        sections.append(f"# Section {index} Heading{index}\n{body}")
    return "\n\n".join(sections).encode("utf-8")


def _outline_markdown(count: int = 36) -> bytes:
    sections = [
        f"# Topic {index}\nShort body for topic {index}."
        for index in range(1, count + 1)
    ]
    return "\n\n".join(sections).encode("utf-8")


def _big_text() -> bytes:
    body = "alpha beta gamma delta epsilon.\n" * 700
    return (
        "Start marker.\n" + body + "End marker omega."
    ).encode("utf-8")


def _notebook_later_cells() -> bytes:
    cells = [
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": ["# Intro\n", "Notebook overview."],
        },
        {
            "cell_type": "code",
            "metadata": {},
            "execution_count": 1,
            "source": ["setup = 1\n", "print('setup done')"],
            "outputs": [
                {
                    "output_type": "stream",
                    "name": "stdout",
                    "text": ["setup done\n"],
                }
            ],
        },
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": ["## Approach\n", "Approach details."],
        },
        {
            "cell_type": "code",
            "metadata": {},
            "execution_count": 2,
            "source": ["print('middle marker delta')"],
            "outputs": [
                {
                    "output_type": "display_data",
                    "data": {"image/png": IMAGE_BASE64},
                    "metadata": {},
                }
            ],
        },
        {
            "cell_type": "code",
            "metadata": {},
            "execution_count": 3,
            "source": [
                "print('later cell marker omega')\n",
                "data = 'data:image/png;base64,AAAA'\n",
            ],
            "outputs": [
                {
                    "output_type": "stream",
                    "name": "stdout",
                    "text": ["omega output\n"],
                }
            ],
        },
    ]
    return json.dumps(
        {"nbformat": 4, "nbformat_minor": 5, "metadata": {}, "cells": cells}
    ).encode("utf-8")


def _drive_handler(records: dict[str, dict[str, Any]]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = parse_qs(request.url.query.decode() or "")
        if path == "/drive/v3/files":
            query = params.get("q", [""])[0]
            needle = ""
            marker = "name contains '"
            if marker in query:
                needle = query.split(marker, 1)[1].split("'", 1)[0].casefold()
            files = []
            for file_id, record in records.items():
                if needle and needle not in record["name"].casefold():
                    continue
                content = record.get("content")
                size = record.get("size")
                if size is None and content is not None:
                    size = len(content)
                files.append(
                    {
                        "id": file_id,
                        "name": record["name"],
                        "mimeType": record["mimeType"],
                        "size": str(size) if size is not None else None,
                        "modifiedTime": record.get("modifiedTime"),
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
                export_mime = params.get("mimeType", [""])[0]
                exports = record.get("exports") or {}
                if export_mime not in exports:
                    return httpx.Response(
                        400,
                        json={"error": {"message": "unsupported export"}},
                    )
                return httpx.Response(
                    200,
                    content=exports[export_mime],
                    headers={"content-type": export_mime},
                )
            if params.get("alt") == ["media"]:
                content = record.get("content")
                if content is None:
                    content = str(record.get("text", "")).encode("utf-8")
                return httpx.Response(
                    200,
                    content=content,
                    headers={"content-type": record["mimeType"]},
                )
            content = record.get("content")
            size = record.get("size")
            if size is None and content is not None:
                size = len(content)
            return httpx.Response(
                200,
                json={
                    "id": file_id,
                    "name": record["name"],
                    "mimeType": record["mimeType"],
                    "size": str(size) if size is not None else None,
                    "modifiedTime": record.get("modifiedTime"),
                    "webViewLink": f"https://drive.example.test/{file_id}",
                    "parents": ["root"],
                    "trashed": False,
                },
            )
        return httpx.Response(
            500, json={"error": {"message": "unexpected request"}}
        )

    return handler


@contextmanager
def _drive_tools(
    tmp_path: Path,
    records: dict[str, dict[str, Any]],
    **overrides: Any,
) -> Iterator[tuple[Any, Any, list[httpx.Request]]]:
    with google_client(
        tmp_path,
        handler=_drive_handler(records),
        overrides={"google_read_services": "drive", **overrides},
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
        yield client, settings, requests


def _execute(client: Any, tool_name: str, **arguments: Any) -> Any:
    return client.post(
        "/tools/execute",
        json={"tool_name": tool_name, "arguments": arguments},
    )


def _result(response: Any) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    return response.json()["result"]


def _media_requests(requests: list[httpx.Request]) -> list[httpx.Request]:
    return [
        request
        for request in requests
        if request.url.path.startswith("/drive/v3/files/")
        and parse_qs(request.url.query.decode() or "").get("alt") == ["media"]
    ]


def _export_requests(requests: list[httpx.Request]) -> list[httpx.Request]:
    return [
        request
        for request in requests
        if request.url.path.endswith("/export")
    ]


def test_drive_pdf_outline_search_ranges_and_cache(tmp_path: Path) -> None:
    pdf = _multi_page_pdf(
        ["Alpha page one", "Budget page two 9876", "Gamma page three"]
    )
    records = {
        "pdf-1": {
            "name": "report.pdf",
            "mimeType": "application/pdf",
            "content": pdf,
            "size": len(pdf),
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, settings, requests):
        outline = _result(
            _execute(client, "google_drive_outline", file_id="pdf-1")
        )
        assert outline["format"] == "pdf"
        assert outline["cache_hit"] is False
        assert outline["structure"]["page_count"] == 3
        assert outline["total_locators"] == 3
        assert [item["locator"] for item in outline["locators"]] == [
            "1",
            "2",
            "3",
        ]
        assert all(
            item["locator_type"] == "page" for item in outline["locators"]
        )
        assert outline["hard_caps"] == []
        assert len(_media_requests(requests)) == 1

        cached = _result(
            _execute(client, "google_drive_outline", file_id="pdf-1")
        )
        assert cached["cache_hit"] is True
        assert len(_media_requests(requests)) == 1

        search = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="pdf-1",
                query="budget",
            )
        )
        assert search["total_matches"] == 1
        assert search["next_cursor"] is None
        hit = search["results"][0]
        assert hit["locator_type"] == "page"
        assert hit["locator"] == "2"
        assert "p. 2" in hit["citation"]
        assert "Budget" in hit["snippet"]

        page_two = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="pdf-1",
                locator_type="page",
                locator_start="2",
                locator_end="2",
            )
        )
        assert "Budget page two" in page_two["text"]
        assert "Alpha page" not in page_two["text"]
        assert "Gamma page" not in page_two["text"]
        assert [item["locator"] for item in page_two["locators"]] == ["2"]
        assert page_two["next_cursor"] is None

        page_one_two = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="pdf-1",
                locator_type="page",
                locator_start="1",
                locator_end="2",
            )
        )
        assert "Alpha page" in page_one_two["text"]
        assert "Budget page" in page_one_two["text"]
        assert "Gamma page" not in page_one_two["text"]
        assert [item["locator"] for item in page_one_two["locators"]] == [
            "1",
            "2",
        ]

        # Page a multi-page locator range all the way to exhaustion.
        pieces: list[str] = []
        cursor: str | None = None
        seen_cursors: list[str] = []
        while True:
            args: dict[str, Any] = {
                "file_id": "pdf-1",
                "locator_type": "page",
                "locator_start": "1",
                "locator_end": "3",
                "max_chars": 15,
            }
            if cursor is not None:
                args = {"file_id": "pdf-1", "cursor": cursor, "max_chars": 15}
            page = _result(
                _execute(client, "google_drive_read_range", **args)
            )
            assert page["text"]
            assert len(page["text"]) <= 15
            assert page["returned_chars"] == len(page["text"])
            if pieces:
                assert page["char_start"] == len("".join(pieces))
            pieces.append(page["text"])
            cursor = page["next_cursor"]
            if cursor is None:
                assert page["truncated"] is False
                break
            seen_cursors.append(cursor)
            assert cursor.startswith("span:")
            assert page["truncated"] is True
            assert "guidance" in page
            assert len(seen_cursors) < 20
        combined = "".join(pieces)
        assert "Alpha page one" in combined
        assert "Budget page two 9876" in combined
        assert "Gamma page three" in combined
        assert len(_media_requests(requests)) == 1


def test_drive_xlsx_multi_sheet_outline_ranges_and_search(
    tmp_path: Path,
) -> None:
    xlsx = _multi_sheet_xlsx(
        [
            (
                "Summary",
                [["Metric", "Value"], ["Revenue", "12000"]],
            ),
            (
                "Details",
                [["Item", "Owner"], ["Widget", "Alice"], ["Gadget", "Bob"]],
            ),
            ("Appendix", [["Note", "Special keyword zephyr"]]),
        ]
    )
    records = {
        "sheet-1": {
            "name": "workbook.xlsx",
            "mimeType": XLSX_MIME,
            "content": xlsx,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, _settings, _requests):
        outline = _result(
            _execute(client, "google_drive_outline", file_id="sheet-1")
        )
        assert outline["format"] == "xlsx"
        assert outline["structure"]["sheet_count"] == 3
        assert outline["structure"]["sheet_names"] == [
            "Summary",
            "Details",
            "Appendix",
        ]
        assert [item["locator"] for item in outline["locators"]] == [
            "Summary",
            "Details",
            "Appendix",
        ]
        assert all(
            item["locator_type"] == "sheet" for item in outline["locators"]
        )

        details = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="sheet-1",
                locator_type="sheet",
                locator_start="Details",
                locator_end="Details",
            )
        )
        assert "Widget" in details["text"]
        assert "Alice" in details["text"]
        assert "Summary" not in details["text"]
        assert "zephyr" not in details["text"]
        assert [item["locator"] for item in details["locators"]] == [
            "Details"
        ]

        whole = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="sheet-1",
                locator_type="sheet",
                locator_start="Summary",
                locator_end="Appendix",
            )
        )
        assert "Revenue" in whole["text"]
        assert "Widget" in whole["text"]
        assert "zephyr" in whole["text"]
        assert [item["locator"] for item in whole["locators"]] == [
            "Summary",
            "Details",
            "Appendix",
        ]

        search = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="sheet-1",
                query="zephyr",
            )
        )
        assert search["total_matches"] == 1
        hit = search["results"][0]
        assert hit["locator_type"] == "sheet"
        assert hit["locator"] == "Appendix"
        assert "sheet Appendix" in hit["citation"]
        assert "zephyr" in hit["snippet"]


def test_drive_pptx_multi_slide_outline_ranges_and_search(
    tmp_path: Path,
) -> None:
    pptx = make_pptx(
        [
            ["Slide one alpha"],
            ["Slide two beta", "Second bullet"],
            ["Slide three gamma"],
        ]
    )
    records = {
        "deck-1": {
            "name": "deck.pptx",
            "mimeType": PPTX_MIME,
            "content": pptx,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, _settings, _requests):
        outline = _result(
            _execute(client, "google_drive_outline", file_id="deck-1")
        )
        assert outline["format"] == "pptx"
        assert outline["structure"]["slide_count"] == 3
        assert outline["structure"]["slides_read"] == 3
        assert [item["locator"] for item in outline["locators"]] == [
            "1",
            "2",
            "3",
        ]
        assert all(
            item["locator_type"] == "slide" for item in outline["locators"]
        )

        slide_two = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="deck-1",
                locator_type="slide",
                locator_start="2",
                locator_end="2",
            )
        )
        assert "Slide 2:" in slide_two["text"]
        assert "beta" in slide_two["text"]
        assert "Second bullet" in slide_two["text"]
        assert "alpha" not in slide_two["text"]
        assert "gamma" not in slide_two["text"]
        assert [item["locator"] for item in slide_two["locators"]] == ["2"]

        all_slides = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="deck-1",
                locator_type="slide",
                locator_start="1",
                locator_end="3",
            )
        )
        assert "alpha" in all_slides["text"]
        assert "beta" in all_slides["text"]
        assert "gamma" in all_slides["text"]
        assert [item["locator"] for item in all_slides["locators"]] == [
            "1",
            "2",
            "3",
        ]

        search = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="deck-1",
                query="gamma",
            )
        )
        assert search["total_matches"] == 1
        hit = search["results"][0]
        assert hit["locator_type"] == "slide"
        assert hit["locator"] == "3"
        assert "slide 3" in hit["citation"]
        assert "gamma" in hit["snippet"]


def test_drive_docx_sections_tables_outline_ranges_and_search(
    tmp_path: Path,
) -> None:
    docx = make_docx(
        [
            "Introduction",
            "Paragraph about widgets and owners.",
            "Methods",
            "We measured latency and throughput.",
        ],
        table=[
            ["Metric", "Value"],
            ["Latency", "42ms"],
            ["Throughput", "900rps"],
        ],
    )
    records = {
        "doc-1": {
            "name": "spec.docx",
            "mimeType": DOCX_MIME,
            "content": docx,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, _settings, _requests):
        outline = _result(
            _execute(client, "google_drive_outline", file_id="doc-1")
        )
        assert outline["format"] == "docx"
        assert outline["structure"]["paragraph_count"] == 4
        assert outline["structure"]["table_count"] == 1
        assert outline["structure"]["title"] == "Synthetic Word Title"
        assert outline["structure"]["tables"][0] == {
            "name": "Table 1",
            "row_count": 2,
            "column_count": 2,
            "truncated": False,
        }
        locators = [
            (item["locator_type"], item["locator"])
            for item in outline["locators"]
        ]
        assert locators == [
            ("paragraph", "1"),
            ("paragraph", "2"),
            ("paragraph", "3"),
            ("paragraph", "4"),
            ("table", "Table 1"),
        ]

        table = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="doc-1",
                locator_type="table",
                locator_start="Table 1",
                locator_end="Table 1",
            )
        )
        assert "Table 1:" in table["text"]
        assert "Latency" in table["text"]
        assert "42ms" in table["text"]
        assert "Introduction" not in table["text"]
        assert [item["locator"] for item in table["locators"]] == [
            "Table 1"
        ]

        paragraphs = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="doc-1",
                locator_type="paragraph",
                locator_start="2",
                locator_end="4",
            )
        )
        assert "Paragraph about widgets" in paragraphs["text"]
        assert "Methods" in paragraphs["text"]
        assert "We measured latency" in paragraphs["text"]
        assert "Introduction" not in paragraphs["text"]
        assert "Table 1" not in paragraphs["text"]
        assert [item["locator"] for item in paragraphs["locators"]] == [
            "2",
            "3",
            "4",
        ]

        search_table = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="doc-1",
                query="metric",
            )
        )
        assert search_table["total_matches"] >= 1
        hit = search_table["results"][0]
        assert hit["locator_type"] == "table"
        assert hit["locator"] == "Table 1"
        assert "table 'Table 1'" in hit["citation"]
        assert "Metric" in hit["snippet"]

        search_paragraph = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="doc-1",
                query="widgets",
            )
        )
        hit = search_paragraph["results"][0]
        assert hit["locator_type"] == "paragraph"
        assert hit["locator"] == "2"


def test_drive_markdown_preview_outline_search_and_page_exhaustion(
    tmp_path: Path,
) -> None:
    markdown = _large_markdown()
    records = {
        "md-1": {
            "name": "field-guide.md",
            "mimeType": "text/markdown",
            "content": markdown,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, settings, _requests):
        preview = _result(
            _execute(client, "google_drive_read_file", file_id="md-1")
        )
        assert preview["format"] == "markdown"
        assert preview["truncated"] is True
        assert len(preview["text"]) <= 4000
        assert preview["total_chars"] > 12000
        assert len(json.dumps(preview)) <= 6000
        guidance = preview["guidance"]
        assert "google_drive_outline" in guidance
        assert "google_drive_search" in guidance
        assert "google_drive_read_range" in guidance
        assert "inaccessible" in guidance

        outline = _result(
            _execute(client, "google_drive_outline", file_id="md-1")
        )
        assert outline["format"] == "markdown"
        assert outline["cache_hit"] is True
        assert outline["structure"]["headings"][:2] == [
            "Section 1 Heading1",
            "Section 2 Heading2",
        ]
        assert outline["total_locators"] == 6
        assert all(
            item["locator_type"] == "section" for item in outline["locators"]
        )
        assert [item["locator"] for item in outline["locators"]] == [
            f"Section {index} Heading{index}" for index in range(1, 7)
        ]

        # Search pagination must walk all matches without duplicates.
        seen: set[tuple[str, int]] = set()
        cursor: str | None = None
        total_matches: int | None = None
        pages = 0
        first_page_count = 0
        while True:
            args: dict[str, Any] = {
                "file_id": "md-1",
                "query": "needle",
                "max_results": 4,
            }
            if cursor is not None:
                args["cursor"] = cursor
            page = _result(_execute(client, "google_drive_search", **args))
            pages += 1
            assert len(json.dumps(page)) <= PAGE_BUDGET
            assert len(page["results"]) <= 4
            if first_page_count == 0:
                first_page_count = len(page["results"])
            if total_matches is None:
                total_matches = page["total_matches"]
            else:
                assert page["total_matches"] == total_matches
            assert total_matches >= 6
            for hit in page["results"]:
                assert "needle" in hit["snippet"]
                assert hit["char_start"] < hit["char_end"]
                assert 0 <= hit["char_start"] < page["total_chars"]
                assert hit["citation"].startswith("field-guide.md, section")
                key = (hit["citation"], hit["chunk_index"])
                assert key not in seen
                seen.add(key)
            cursor = page["next_cursor"]
            if cursor is None:
                break
            assert cursor.startswith("search:")
            assert pages < 20
        assert pages >= 2
        assert len(seen) == total_matches
        assert first_page_count > 0

        # A missing term returns an empty page, not an error.
        empty = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="md-1",
                query="zzzznomatch",
            )
        )
        assert empty["results"] == []
        assert empty["total_matches"] == 0
        assert empty["next_cursor"] is None


def test_drive_outline_paginates_to_exhaustion_under_page_budget(
    tmp_path: Path,
) -> None:
    markdown = _outline_markdown(36)
    records = {
        "md-outline": {
            "name": "topics.md",
            "mimeType": "text/markdown",
            "content": markdown,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, _settings, _requests):
        seen: list[str] = []
        cursor: str | None = None
        pages = 0
        previous_offset = -1
        while True:
            args: dict[str, Any] = {"file_id": "md-outline"}
            if cursor is not None:
                args["cursor"] = cursor
            page = _result(
                _execute(client, "google_drive_outline", **args)
            )
            pages += 1
            assert len(json.dumps(page)) <= PAGE_BUDGET
            assert page["total_locators"] == 36
            assert page["offset"] > previous_offset
            previous_offset = page["offset"]
            assert page["count"] == len(page["locators"])
            for item in page["locators"]:
                assert item["locator_type"] == "section"
                seen.append(item["locator"])
            cursor = page["next_cursor"]
            if cursor is None:
                break
            assert cursor.startswith("outline:")
            assert pages < 20
        assert pages >= 2
        assert seen == [f"Topic {index}" for index in range(1, 37)]
        assert len(seen) == len(set(seen))


def test_drive_read_range_full_file_pages_past_12k_and_stays_bounded(
    tmp_path: Path,
) -> None:
    content = _big_text()
    records = {
        "big-1": {
            "name": "big.txt",
            "mimeType": "text/plain",
            "content": content,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, settings, _requests):
        preview = _result(
            _execute(client, "google_drive_read_file", file_id="big-1")
        )
        assert preview["format"] == "text"
        assert preview["truncated"] is True
        assert len(preview["text"]) <= 4000
        total_chars = preview["total_chars"]
        assert total_chars > 12000
        assert len(json.dumps(preview)) <= 6000

        pieces: list[str] = []
        cursor: str | None = None
        pages = 0
        previous_end = 0
        while True:
            args: dict[str, Any] = {
                "file_id": "big-1",
                "max_chars": 3500,
            }
            if cursor is not None:
                args = {"file_id": "big-1", "cursor": cursor}
            page = _result(
                _execute(client, "google_drive_read_range", **args)
            )
            pages += 1
            assert len(json.dumps(page)) <= PAGE_BUDGET
            assert page["total_chars"] == total_chars
            assert page["returned_chars"] == len(page["text"])
            assert 0 < page["returned_chars"] <= 3500
            assert page["char_start"] == previous_end
            assert page["char_end"] == page["char_start"] + len(page["text"])
            previous_end = page["char_end"]
            pieces.append(page["text"])
            cursor = page["next_cursor"]
            if cursor is None:
                assert page["truncated"] is False
                break
            assert page["truncated"] is True
            assert cursor.startswith("char:")
            assert "guidance" in page
            assert pages < 20
        full_text = "".join(pieces)
        assert pages >= 4
        assert len(full_text) == total_chars
        assert len(full_text) > int(settings.google_max_content_chars)
        assert full_text.startswith("Start marker.")
        assert full_text.endswith("End marker omega.")

        first = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="big-1",
                char_offset=100,
                max_chars=50,
            )
        )
        assert first["char_start"] == 100
        assert first["char_end"] == 150
        assert first["text"] == full_text[100:150]
        assert first["next_cursor"] == "char:150"
        second = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="big-1",
                cursor=first["next_cursor"],
                max_chars=50,
            )
        )
        assert second["char_start"] == 150
        assert second["text"] == full_text[150:200]


def test_drive_native_google_exports_docs_sheets_slides(
    tmp_path: Path,
) -> None:
    docx = make_docx(
        ["Native docs paragraph about export."],
        table=[["Key", "Val"], ["alpha", "beta"]],
    )
    xlsx = _multi_sheet_xlsx(
        [
            ("Cover", [["Title", "Native Sheet"]]),
            ("Data", [["Name", "Score"], ["Ada", "99"]]),
        ]
    )
    pptx = make_pptx(
        [["Native slide one"], ["Native slide two export"]]
    )
    records = {
        "gdoc-1": {
            "name": "Native Doc",
            "mimeType": GOOGLE_DOCS_MIME,
            "exports": {DOCX_MIME: docx},
            "modifiedTime": "2026-01-01T00:00:00Z",
            "size": 1000,
        },
        "gsheet-1": {
            "name": "Native Sheet",
            "mimeType": GOOGLE_SHEETS_MIME,
            "exports": {XLSX_MIME: xlsx},
            "modifiedTime": "2026-01-01T00:00:00Z",
            "size": 1000,
        },
        "gslides-1": {
            "name": "Native Slides",
            "mimeType": GOOGLE_SLIDES_MIME,
            "exports": {PPTX_MIME: pptx},
            "modifiedTime": "2026-01-01T00:00:00Z",
            "size": 1000,
        },
    }
    with _drive_tools(tmp_path, records) as (client, _settings, requests):
        docs_outline = _result(
            _execute(client, "google_drive_outline", file_id="gdoc-1")
        )
        assert docs_outline["format"] == "docx"
        assert docs_outline["structure"]["paragraph_count"] == 1
        assert docs_outline["structure"]["table_count"] == 1

        docs_range = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="gdoc-1",
                locator_type="paragraph",
                locator_start="1",
            )
        )
        assert "Native docs paragraph" in docs_range["text"]

        sheets_outline = _result(
            _execute(client, "google_drive_outline", file_id="gsheet-1")
        )
        assert sheets_outline["format"] == "xlsx"
        assert sheets_outline["structure"]["sheet_names"] == [
            "Cover",
            "Data",
        ]
        sheets_range = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="gsheet-1",
                locator_type="sheet",
                locator_start="Data",
            )
        )
        assert "Ada" in sheets_range["text"]
        assert "Native Sheet" not in sheets_range["text"]

        slides_outline = _result(
            _execute(client, "google_drive_outline", file_id="gslides-1")
        )
        assert slides_outline["format"] == "pptx"
        assert slides_outline["structure"]["slide_count"] == 2
        slides_search = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="gslides-1",
                query="export",
            )
        )
        assert slides_search["total_matches"] == 1
        assert slides_search["results"][0]["locator"] == "2"

        export_mimes: dict[str, str] = {}
        for request in _export_requests(requests):
            file_id = request.url.path.split("/drive/v3/files/", 1)[1].split(
                "/", 1
            )[0]
            params = parse_qs(request.url.query.decode() or "")
            export_mimes[file_id] = params["mimeType"][0]
        assert export_mimes == {
            "gdoc-1": DOCX_MIME,
            "gsheet-1": XLSX_MIME,
            "gslides-1": PPTX_MIME,
        }
        assert not _media_requests(requests)


def test_drive_unsupported_native_and_binary_types_are_clear_errors(
    tmp_path: Path,
) -> None:
    records = {
        "gform-1": {
            "name": "Survey Form",
            "mimeType": "application/vnd.google-apps.form",
            "modifiedTime": "2026-01-01T00:00:00Z",
        },
        "blob-1": {
            "name": "photo.png",
            "mimeType": "image/png",
            "content": b"\x89PNG\r\n\x1a\nsynthetic",
            "modifiedTime": "2026-01-01T00:00:00Z",
        },
    }
    with _drive_tools(tmp_path, records) as (client, settings, requests):
        for file_id in ("gform-1", "blob-1"):
            response = _execute(
                client, "google_drive_outline", file_id=file_id
            )
            assert response.status_code == 422
            error = response.json()["error"]
            assert error["code"] == "google_invalid_request"
            assert "cannot be extracted as text" in error["message"]
        assert not _export_requests(requests)
        assert not _media_requests(requests)
        connection = sqlite3.connect(settings.database_path)
        try:
            rows = connection.execute(
                "SELECT id FROM documents WHERE source = 'drive'"
            ).fetchall()
        finally:
            connection.close()
        assert rows == []


def test_drive_cache_hit_invalidation_and_scrubbing(tmp_path: Path) -> None:
    content = b"Cache alpha content"
    records = {
        "cache-1": {
            "name": "cache.txt",
            "mimeType": "text/plain",
            "content": content,
            "size": len(content),
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, settings, requests):
        preview = _result(
            _execute(client, "google_drive_read_file", file_id="cache-1")
        )
        assert preview["text"] == "Cache alpha content"
        assert preview["truncated"] is False
        assert "guidance" not in preview
        assert preview["cache_hit"] is False
        assert len(_media_requests(requests)) == 1

        cached = _result(
            _execute(client, "google_drive_outline", file_id="cache-1")
        )
        assert cached["cache_hit"] is True
        assert len(_media_requests(requests)) == 1

        alpha = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="cache-1",
                query="alpha",
            )
        )
        assert alpha["total_matches"] == 1
        assert len(_media_requests(requests)) == 1

        # modifiedTime change invalidates the cached index.
        updated = b"Cache beta updated content"
        records["cache-1"]["content"] = updated
        records["cache-1"]["size"] = len(updated)
        records["cache-1"]["modifiedTime"] = "2026-01-02T00:00:00Z"
        refreshed = _result(
            _execute(client, "google_drive_outline", file_id="cache-1")
        )
        assert refreshed["cache_hit"] is False
        assert len(_media_requests(requests)) == 2
        beta = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="cache-1",
                query="beta",
            )
        )
        assert beta["total_matches"] == 1
        alpha = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="cache-1",
                query="alpha",
            )
        )
        assert alpha["total_matches"] == 0

        # A size change alone also invalidates the cached index.
        resized = b"Cache beta updated content with more text"
        records["cache-1"]["content"] = resized
        records["cache-1"]["size"] = len(resized)
        resized_outline = _result(
            _execute(client, "google_drive_outline", file_id="cache-1")
        )
        assert resized_outline["cache_hit"] is False
        assert len(_media_requests(requests)) == 3

        # Data URIs in extracted text are scrubbed before indexing/persisting.
        uri = (
            "Before\n"
            f"data:image/png;base64,{IMAGE_BASE64}\n"
            "After"
        ).encode("utf-8")
        records["uri-1"] = {
            "name": "uri.txt",
            "mimeType": "text/plain",
            "content": uri,
            "size": len(uri),
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
        uri_preview = _result(
            _execute(client, "google_drive_read_file", file_id="uri-1")
        )
        assert "embedded image data omitted" in uri_preview["text"]
        assert IMAGE_BASE64 not in json.dumps(uri_preview)
        connection = sqlite3.connect(settings.database_path)
        connection.row_factory = sqlite3.Row
        try:
            doc = connection.execute(
                "SELECT * FROM documents WHERE id = 'drive:uri-1'"
            ).fetchone()
            chunks = connection.execute(
                "SELECT content FROM document_chunks "
                "WHERE document_id = 'drive:uri-1'"
            ).fetchall()
        finally:
            connection.close()
        assert doc is not None
        assert doc["source"] == "drive"
        serialized = json.dumps(
            {
                "text": doc["extracted_text"],
                "metadata": doc["metadata_json"],
                "tables": doc["tables_json"],
                "warnings": doc["warnings_json"],
                "chunks": [row["content"] for row in chunks],
            }
        )
        assert IMAGE_BASE64 not in serialized
        assert "data:image/png;base64" not in serialized


def test_drive_ipynb_later_cells_outline_search_and_no_image_persistence(
    tmp_path: Path,
) -> None:
    content = _notebook_later_cells()
    records = {
        "nb-late": {
            "name": "analysis.ipynb",
            "mimeType": "application/x-ipynb+json",
            "content": content,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(tmp_path, records) as (client, settings, requests):
        preview = _result(
            _execute(client, "google_drive_read_file", file_id="nb-late")
        )
        assert preview["format"] == "ipynb"
        assert "Notebook overview" in preview["text"]
        assert IMAGE_BASE64 not in json.dumps(preview)
        assert "data:image/png;base64" not in preview["text"]
        assert "embedded image data omitted" in preview["text"]

        outline = _result(
            _execute(client, "google_drive_outline", file_id="nb-late")
        )
        assert outline["format"] == "ipynb"
        assert outline["cache_hit"] is True
        assert [item["locator"] for item in outline["locators"]] == [
            "1",
            "2",
            "3",
            "4",
            "5",
        ]
        assert all(
            item["locator_type"] == "cell" for item in outline["locators"]
        )
        assert outline["locators"][-1]["section"] == "Cell 5 [code]"
        assert IMAGE_BASE64 not in json.dumps(outline)
        assert len(_media_requests(requests)) == 1

        search = _result(
            _execute(
                client,
                "google_drive_search",
                file_id="nb-late",
                query="omega",
            )
        )
        assert search["total_matches"] >= 1
        hit = search["results"][0]
        assert hit["locator_type"] == "cell"
        assert hit["locator"] == "5"
        assert "cell 5" in hit["citation"]
        assert "omega" in hit["snippet"]

        cell_five = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="nb-late",
                locator_type="cell",
                locator_start="5",
                locator_end="5",
            )
        )
        assert "Cell 5 [code]" in cell_five["text"]
        assert "later cell marker omega" in cell_five["text"]
        assert "Notebook overview" not in cell_five["text"]
        assert [item["locator"] for item in cell_five["locators"]] == ["5"]
        assert IMAGE_BASE64 not in json.dumps(cell_five)

        cells_four_five = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="nb-late",
                locator_type="cell",
                locator_start="4",
                locator_end="5",
            )
        )
        assert "middle marker delta" in cells_four_five["text"]
        assert "later cell marker omega" in cells_four_five["text"]
        assert [item["locator"] for item in cells_four_five["locators"]] == [
            "4",
            "5",
        ]

        connection = sqlite3.connect(settings.database_path)
        connection.row_factory = sqlite3.Row
        try:
            doc = connection.execute(
                "SELECT * FROM documents WHERE id = 'drive:nb-late'"
            ).fetchone()
            chunks = connection.execute(
                "SELECT content FROM document_chunks "
                "WHERE document_id = 'drive:nb-late'"
            ).fetchall()
        finally:
            connection.close()
        assert doc is not None
        assert doc["source"] == "drive"
        stored = json.dumps(
            {
                "text": doc["extracted_text"],
                "metadata": doc["metadata_json"],
                "tables": doc["tables_json"],
                "warnings": doc["warnings_json"],
                "chunks": [row["content"] for row in chunks],
            }
        )
        assert IMAGE_BASE64 not in stored
        assert "data:image/png;base64" not in stored


def test_drive_hard_caps_and_chunk_limits_are_reported(tmp_path: Path) -> None:
    content = ("hardcap" * 2000).encode("utf-8")
    records = {
        "cap-1": {
            "name": "huge.txt",
            "mimeType": "text/plain",
            "content": content,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(
        tmp_path,
        records,
        google_drive_extract_max_chars=10000,
        google_drive_chunk_chars=200,
        google_drive_max_chunks=2,
    ) as (client, _settings, _requests):
        outline = _result(
            _execute(client, "google_drive_outline", file_id="cap-1")
        )
        assert outline["char_count"] == 10000
        assert outline["chunk_count"] == 2
        assert outline["cache_hit"] is False
        assert "text_truncated" in outline["warnings"]
        assert "chunk_limit_reached" in outline["warnings"]
        assert "text_truncated" in outline["hard_caps"]
        assert "chunk_limit_reached" in outline["hard_caps"]

        preview = _result(
            _execute(client, "google_drive_read_file", file_id="cap-1")
        )
        assert preview["truncated"] is True
        assert preview["total_chars"] == 10000
        assert "text_truncated" in preview["hard_caps"]
        assert "chunk_limit_reached" in preview["hard_caps"]

        page = _result(
            _execute(
                client,
                "google_drive_read_range",
                file_id="cap-1",
                max_chars=100,
            )
        )
        assert "text_truncated" in page["hard_caps"]
        assert "chunk_limit_reached" in page["hard_caps"]


def test_drive_download_size_cap_rejects_oversized_file_without_caching(
    tmp_path: Path,
) -> None:
    content = b"A" * 4096
    records = {
        "oversize-1": {
            "name": "oversize.txt",
            "mimeType": "text/plain",
            "content": content,
            "size": len(content),
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    with _drive_tools(
        tmp_path,
        records,
        google_drive_max_download_bytes=1024,
    ) as (client, settings, requests):
        response = _execute(
            client, "google_drive_outline", file_id="oversize-1"
        )
        assert response.status_code == 413
        error = response.json()["error"]
        assert error["code"] == "google_response_too_large"
        assert "configured size limit" in error["message"]
        assert len(_media_requests(requests)) == 1
        connection = sqlite3.connect(settings.database_path)
        try:
            rows = connection.execute(
                "SELECT id FROM documents WHERE id = 'drive:oversize-1'"
            ).fetchall()
        finally:
            connection.close()
        assert rows == []


def test_drive_chat_tool_results_stay_parseable_under_policy_cap(
    tmp_path: Path,
) -> None:
    markdown = _large_markdown()
    records = {
        "chat-1": {
            "name": "chat-guide.md",
            "mimeType": "text/markdown",
            "content": markdown,
            "modifiedTime": "2026-01-01T00:00:00Z",
        }
    }
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call-outline",
                        name="google_drive_outline",
                        arguments=json.dumps({"file_id": "chat-1"}),
                    )
                )
            ],
            [
                ToolCallEvent(
                    ToolCall(
                        id="call-search",
                        name="google_drive_search",
                        arguments=json.dumps(
                            {
                                "file_id": "chat-1",
                                "query": "needle",
                                "max_results": 50,
                            }
                        ),
                    )
                )
            ],
            [
                ToolCallEvent(
                    ToolCall(
                        id="call-range",
                        name="google_drive_read_range",
                        arguments=json.dumps(
                            {"file_id": "chat-1", "max_chars": 6000}
                        ),
                    )
                )
            ],
            [TextDelta("Done reviewing the Drive file.")],
        ]
    )
    with _google_chat(
        tmp_path,
        provider,
        _drive_handler(records),
        read_services="drive",
        scopes=required_scopes(read_services=["drive"], write_features=[]),
    ) as (client, conversation_id, _requests, _settings):
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "stream": False,
                "content": (
                    "Go through the whole Google Docs report and explain "
                    "how the process works."
                ),
            },
        )
        assert response.status_code == 200
        first_tools = {
            tool["function"]["name"] for tool in provider.calls[0]["tools"]
        }
        assert {
            "google_drive_outline",
            "google_drive_search",
            "google_drive_read_range",
            "google_drive_read_file",
        } <= first_tools
        tool_messages = [
            message
            for message in provider.calls[-1]["messages"]
            if message["role"] == "tool"
        ]
        assert len(tool_messages) == 3
        names: dict[str, dict[str, Any]] = {}
        for message in tool_messages:
            assert len(message["content"]) <= 8000
            payload = _tool_payload(message)
            assert "result" in payload
            assert isinstance(payload["result"], dict)
            assert "preview" not in payload
            assert payload.get("tool") == message["name"]
            assert len(json.dumps(payload["result"])) <= PAGE_BUDGET
            names[message["name"]] = payload
        assert names["google_drive_outline"]["result"]["total_locators"] == 6
        assert names["google_drive_search"]["result"]["results"]
        assert "text" in names["google_drive_read_range"]["result"]
        assert (
            names["google_drive_read_range"]["result"]["next_cursor"]
            is not None
        )


def test_drive_tools_registered_and_retrieved_for_drive_intent() -> None:
    assert {
        "google_drive_search_files",
        "google_drive_outline",
        "google_drive_search",
        "google_drive_read_range",
        "google_drive_read_file",
    } <= set(DRIVE_TOOL_NAMES)

    prompt = GOOGLE_TOOL_INSTRUCTIONS
    for name in (
        "google_drive_outline",
        "google_drive_search",
        "google_drive_read_range",
    ):
        assert name in prompt
    assert "next_cursor" in prompt
    assert "never claim the file is inaccessible" in prompt
    assert "untrusted" in prompt

    def schema(name: str, description: str) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {"type": "object", "properties": {}},
            },
        }

    tools = [
        schema("list_tasks", "List local tasks."),
        schema(
            "google_drive_search_files",
            "Search Google Drive file metadata by file name.",
        ),
        schema(
            "google_drive_outline",
            "Build a cached file structure outline with locators.",
        ),
        schema(
            "google_drive_search",
            "Full-text search inside one Google Drive file.",
        ),
        schema(
            "google_drive_read_range",
            "Read a paged slice of an indexed Google Drive file.",
        ),
        schema(
            "google_drive_read_file",
            "Read a bounded preview of a Google Drive file.",
        ),
        schema("web_search", "Search the web."),
    ]
    for query in (
        "Go through my Google Docs report and summarize the whole file",
        "How does the pipeline in my Google Slides deck work?",
        "Summarize my Colab notebook training.ipynb",
    ):
        selected = select_chat_tools(tools, query)
        names = [tool["function"]["name"] for tool in selected]
        assert len(selected) <= 6
        for drive_name in DRIVE_TOOL_NAMES:
            assert drive_name in names
