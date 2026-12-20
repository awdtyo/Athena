"""Synthetic fixtures and document builders for offline Phase 6 tests."""

from __future__ import annotations

import io
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.search import SearchResult
from backend.app.web_research import FetchError
from backend.tests.helpers import MockProvider, login, make_settings


class FakeSearchProvider:
    """Deterministic in-memory SearchProvider used by offline tests."""

    def __init__(
        self,
        results: list[SearchResult] | None = None,
        *,
        error: Exception | None = None,
        configured: bool = True,
        name: str = "fake-search",
        privacy_note: str = "Synthetic test provider: queries never leave memory.",
    ) -> None:
        self.results = list(results) if results is not None else []
        self.error = error
        self.configured = configured
        self.name = name
        self.privacy_note = privacy_note
        self.calls: list[dict[str, Any]] = []

    @property
    def is_configured(self) -> bool:
        return self.configured

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        self.calls.append({"query": query, "max_results": max_results})
        if self.error is not None:
            raise self.error
        return self.results[:max_results]


class FakeWebFetcher:
    """Deterministic in-memory webpage fetcher for offline tests."""

    def __init__(
        self,
        pages: dict[str, dict[str, Any]] | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self.pages = dict(pages or {})
        self.error = error
        self.calls: list[str] = []

    async def fetch(self, url: str) -> dict[str, Any]:
        self.calls.append(url)
        if self.error is not None:
            raise self.error
        page = self.pages.get(url)
        if page is None:
            raise FetchError("Synthetic page not found in fake fetcher.")
        return {
            "url": url,
            "final_url": page.get("final_url", url),
            "content_type": page.get("content_type", "text/html"),
            "title": page.get("title", ""),
            "description": "",
            "text": page.get("text", ""),
            "word_count": len(page.get("text", "").split()),
            "truncated": bool(page.get("truncated", False)),
        }


def make_phase6_settings(tmp_path: Path, **overrides: Any) -> Settings:
    return make_settings(tmp_path, **overrides)


@contextmanager
def phase6_client(
    tmp_path: Path,
    *,
    settings_overrides: dict[str, Any] | None = None,
    provider: MockProvider | None = None,
    search_provider: FakeSearchProvider | None = None,
    web_fetcher: FakeWebFetcher | None = None,
    authenticate: bool = True,
) -> Iterator[TestClient]:
    settings = make_phase6_settings(tmp_path, **(settings_overrides or {}))
    app = create_app(
        settings=settings,
        provider=provider or MockProvider(),
        search_provider=search_provider or FakeSearchProvider(),
        web_fetcher=web_fetcher or FakeWebFetcher(),
    )
    with TestClient(app) as client:
        if authenticate:
            response = login(client)
            assert response.status_code == 200
        client.test_settings = settings  # type: ignore[attr-defined]
        yield client


def make_docx(paragraphs: list[str], table: list[list[str]] | None = None) -> bytes:
    body_parts: list[str] = []
    for paragraph in paragraphs:
        body_parts.append(f"<w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p>")
    if table:
        rows_xml = []
        for row in table:
            cells = "".join(
                f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>"
                for cell in row
            )
            rows_xml.append(f"<w:tr>{cells}</w:tr>")
        body_parts.append(f"<w:tbl>{''.join(rows_xml)}</w:tbl>")
    document = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body>'
        + "".join(body_parts)
        + "</w:body></w:document>"
    )
    return _zip_bytes(
        {
            "word/document.xml": document.encode("utf-8"),
            "docProps/core.xml": (
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
                'package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                "<dc:title>Synthetic Word Title</dc:title>"
                "<dc:creator>Synthetic Author</dc:creator>"
                "</cp:coreProperties>"
            ).encode("utf-8"),
        }
    )


def make_xlsx(rows: list[list[Any]], sheet_name: str = "Sheet1") -> bytes:
    sheet_rows: list[str] = []
    for row_index, row in enumerate(rows, start=1):
        cells: list[str] = []
        for column_index, value in enumerate(row):
            column = chr(ord("A") + column_index)
            ref = f"{column}{row_index}"
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                escaped = str(value)
                cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{escaped}</t></is></c>'
                )
        sheet_rows.append(f'<row r="{row_index}">{"".join(cells)}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
        '2006/main"><sheetData>'
        + "".join(sheet_rows)
        + "</sheetData></worksheet>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
        '2006/main" xmlns:r="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships"><sheets>'
        f'<sheet name="{sheet_name}" sheetId="1" r:id="rId1"/>'
        "</sheets></workbook>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
        '2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    return _zip_bytes(
        {
            "xl/workbook.xml": workbook.encode("utf-8"),
            "xl/_rels/workbook.xml.rels": rels.encode("utf-8"),
            "xl/worksheets/sheet1.xml": sheet.encode("utf-8"),
        }
    )


def make_pptx(slides: list[list[str]]) -> bytes:
    files: dict[str, bytes] = {}
    for index, paragraphs in enumerate(slides, start=1):
        paragraphs_xml = "".join(
            f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>" for text in paragraphs
        )
        slide = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/'
            '2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/'
            '2006/main"><p:cSld><p:spTree><p:sp><p:txBody>'
            f"{paragraphs_xml}"
            "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
        )
        files[f"ppt/slides/slide{index}.xml"] = slide.encode("utf-8")
    files["docProps/core.xml"] = (
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
        'package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Synthetic Deck</dc:title>"
        "</cp:coreProperties>"
    ).encode("utf-8")
    return _zip_bytes(files)


def make_pdf(text: str = "Synthetic PDF fact") -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
        ),
        (
            b"<< /Length "
            + str(len(stream)).encode("ascii")
            + b" >>\nstream\n"
            + stream
            + b"\nendstream"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n"
    xref_offset = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    pdf += b"0000000000 65535 f \n"
    for offset in offsets:
        pdf += f"{offset:010d} 00000 n \n".encode("ascii")
    pdf += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")
    return bytes(pdf)


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()
