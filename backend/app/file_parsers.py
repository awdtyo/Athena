"""Safe bounded document parsing for supported local file formats."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

csv.field_size_limit(1_000_000)

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

_WS_RE = re.compile(r"[ \t\r\f\v]+")
_NEWLINES_RE = re.compile(r"\n{3,}")
_CELL_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
_SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
_MAX_COLUMNS = 50
_MAX_CELL_CHARS = 2000
_MAX_TABLE_TOTAL_CHARS = 1_000_000
_MAX_ZIP_ENTRIES = 2000
_MAX_PDF_PAGES = 200
_MAX_SLIDES = 150
_MAX_NOTEBOOK_CELLS = 500
_MAX_NOTEBOOK_OUTPUT_CHARS = 2000
_DATA_URI_RE = re.compile(r"data:image/[^\s\"']+;base64,[A-Za-z0-9+/=]+")

SUPPORTED_FORMATS: dict[str, tuple[str, str]] = {
    ".txt": ("text/plain", "text"),
    ".text": ("text/plain", "text"),
    ".log": ("text/plain", "text"),
    ".md": ("text/markdown", "markdown"),
    ".markdown": ("text/markdown", "markdown"),
    ".csv": ("text/csv", "csv"),
    ".tsv": ("text/tab-separated-values", "tsv"),
    ".pdf": ("application/pdf", "pdf"),
    ".docx": (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document",
        "docx",
    ),
    ".xlsx": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xlsx",
    ),
    ".pptx": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "pptx",
    ),
    ".ipynb": ("application/x-ipynb+json", "ipynb"),
}


class DocumentParseError(Exception):
    """Base class for safe file parsing errors."""

    code = "file_parse_failed"
    status_code = 422

    def __init__(self, message: str | None = None) -> None:
        self.public_message = message or "The document could not be parsed."
        super().__init__(self.public_message)


class UnsupportedFileTypeError(DocumentParseError):
    code = "unsupported_file_type"

    def __init__(self) -> None:
        super().__init__("This file type is not supported.")


class DocumentTooLargeError(DocumentParseError):
    code = "file_too_large"
    status_code = 413


class UnsafeDocumentError(DocumentParseError):
    code = "unsafe_document"


@dataclass(frozen=True)
class ParseLimits:
    max_text_chars: int = 200000
    max_table_rows: int = 5000
    max_zip_member_bytes: int = 8 * 1024 * 1024
    max_zip_total_bytes: int = 32 * 1024 * 1024


@dataclass
class ParsedDocument:
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)
    tables: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Ordered structural blocks used for citation-aware chunking. Each block
    # carries text plus locator metadata (page/section/slide/sheet/cell).
    blocks: list[dict[str, Any]] = field(default_factory=list)


def normalize_extension(extension: str) -> str:
    cleaned = extension.strip().lower()
    if cleaned and not cleaned.startswith("."):
        cleaned = "." + cleaned
    return cleaned


def format_info(extension: str) -> tuple[str, str] | None:
    return SUPPORTED_FORMATS.get(normalize_extension(extension))


def _add_warning(warnings: list[str], code: str) -> None:
    if code not in warnings:
        warnings.append(code)


def _normalize_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\x00", " ")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > _MAX_CELL_CHARS:
        return text[:_MAX_CELL_CHARS]
    return text


def _decode_text_bytes(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        try:
            text, encoding = data.decode("utf-16"), "utf-16"
        except UnicodeDecodeError as exc:
            raise DocumentParseError("The text file encoding is invalid.") from exc
    elif data.startswith(b"\xef\xbb\xbf"):
        try:
            text, encoding = data.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError as exc:
            raise DocumentParseError("The text file encoding is invalid.") from exc
    else:
        try:
            text, encoding = data.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            if b"\x00" in data[:8192]:
                raise DocumentParseError(
                    "The file appears to be binary, not plain text."
                )
            try:
                text, encoding = data.decode("cp1252"), "cp1252"
            except UnicodeDecodeError:
                text, encoding = data.decode("latin-1"), "latin-1"
    if "\x00" in text:
        raise DocumentParseError("The file appears to be binary, not plain text.")
    return text, encoding


def _truncate_text(
    text: str, max_chars: int, warnings: list[str]
) -> str:
    cleaned = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _NEWLINES_RE.sub("\n\n", cleaned).strip()
    if len(cleaned) > max_chars:
        _add_warning(warnings, "text_truncated")
        return cleaned[:max_chars].rstrip()
    return cleaned


def _normalize_block(text: str) -> str:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cleaned = _WS_RE.sub(" ", raw).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def _build_table(
    *,
    name: str,
    raw_rows: list[list[str]],
    limits: ParseLimits,
    header_mode: str,
    budget: list[int],
    warnings: list[str],
    force_truncated: bool = False,
) -> dict[str, Any] | None:
    """Normalize a bounded raw grid into a table with unique column names."""
    rows = [
        [_normalize_cell(cell) for cell in row[:_MAX_COLUMNS]]
        for row in raw_rows
    ]
    rows = [row for row in rows if any(cell for cell in row)]
    if not rows:
        return None
    width = min(max(len(row) for row in rows), _MAX_COLUMNS)
    truncated = force_truncated
    if any(len(row) > _MAX_COLUMNS for row in raw_rows):
        truncated = True
    padded = [
        (row + [""] * width)[:width] for row in rows[: limits.max_table_rows + 1]
    ]
    use_header = header_mode == "always" or (
        header_mode == "if_plausible"
        and len(padded) >= 2
        and all(padded[0])
    )
    if use_header:
        raw_headers = padded[0]
        data_rows = padded[1:]
    else:
        raw_headers = [""] * width
        data_rows = padded
    if len(data_rows) > limits.max_table_rows:
        data_rows = data_rows[: limits.max_table_rows]
        truncated = True
        _add_warning(warnings, "table_rows_truncated")

    columns: list[str] = []
    seen: dict[str, int] = {}
    for index in range(width):
        base = raw_headers[index].strip() if index < len(raw_headers) else ""
        base = base[:120] if base else f"column_{index + 1}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        columns.append(base if count == 1 else f"{base}_{count}")

    kept_rows: list[list[str]] = []
    for row in data_rows:
        row_size = sum(len(cell) for cell in row)
        if row_size > budget[0] and kept_rows:
            truncated = True
            _add_warning(warnings, "table_content_truncated")
            break
        budget[0] = max(0, budget[0] - row_size)
        kept_rows.append(row)

    if truncated:
        _add_warning(warnings, "table_truncated")
    return {
        "name": name[:120],
        "columns": columns,
        "rows": kept_rows,
        "row_count": len(kept_rows),
        "column_count": len(columns),
        "truncated": truncated,
    }


def _table_text(table: dict[str, Any]) -> str:
    lines = ["\t".join(table["columns"])]
    lines.extend("\t".join(row) for row in table["rows"])
    return "\n".join(lines)


def _parse_text_file(
    data: bytes, limits: ParseLimits, *, markdown: bool
) -> ParsedDocument:
    raw, encoding = _decode_text_bytes(data)
    warnings: list[str] = []
    if encoding not in {"utf-8", "utf-8-sig"}:
        _add_warning(warnings, "non_utf8_text_decoded")
    text = _truncate_text(raw, limits.max_text_chars, warnings)
    metadata: dict[str, Any] = {"format": "markdown" if markdown else "text", "encoding": encoding}
    if markdown:
        headings = [
            line.lstrip("#").strip()[:200]
            for line in raw.splitlines()
            if line.lstrip().startswith("#")
        ][:50]
        metadata["headings"] = headings
    blocks: list[dict[str, Any]] = []
    if markdown and text:
        current_lines: list[str] = []
        current_heading: str | None = None
        section_index = 0
        def _flush() -> None:
            nonlocal section_index
            body = "\n".join(current_lines).strip()
            if not body:
                return
            blocks.append(
                {
                    "text": body,
                    "locator_type": "section" if current_heading else "text",
                    "locator": current_heading or "Document",
                    "locator_index": section_index,
                    "section": current_heading,
                }
            )
            section_index += 1
        for line in text.splitlines():
            stripped = line.lstrip()
            if stripped.startswith("#"):
                heading = stripped.lstrip("#").strip()[:200]
                if current_lines or current_heading:
                    _flush()
                    current_lines = []
                current_heading = heading or current_heading
                current_lines.append(line)
            else:
                current_lines.append(line)
        _flush()
    if not blocks and text:
        blocks.append(
            {
                "text": text,
                "locator_type": "text",
                "locator": "Document",
                "locator_index": 0,
                "section": None,
            }
        )
    if not text:
        _add_warning(warnings, "no_extractable_text")
    return ParsedDocument(
        text=text, metadata=metadata, warnings=warnings, blocks=blocks
    )


def _parse_delimited(
    data: bytes,
    limits: ParseLimits,
    *,
    filename: str,
    delimiter: str,
) -> ParsedDocument:
    raw, encoding = _decode_text_bytes(data)
    warnings: list[str] = []
    if encoding not in {"utf-8", "utf-8-sig"}:
        _add_warning(warnings, "non_utf8_text_decoded")
    rows: list[list[str]] = []
    truncated_rows = False
    truncated_cols = False
    try:
        reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
        for row in reader:
            if len(rows) > limits.max_table_rows:
                truncated_rows = True
                break
            if all(not str(cell).strip() for cell in row):
                continue
            if len(row) > _MAX_COLUMNS:
                truncated_cols = True
                row = row[:_MAX_COLUMNS]
            rows.append([str(cell) for cell in row])
    except csv.Error as exc:
        raise DocumentParseError("The delimited file could not be parsed.") from exc
    if truncated_rows:
        _add_warning(warnings, "table_rows_truncated")
    if truncated_cols:
        _add_warning(warnings, "table_columns_truncated")
    budget = [_MAX_TABLE_TOTAL_CHARS]
    table = _build_table(
        name=filename,
        raw_rows=rows[: limits.max_table_rows + 1],
        limits=limits,
        header_mode="always",
        budget=budget,
        warnings=warnings,
        force_truncated=truncated_rows or truncated_cols,
    )
    tables = [table] if table is not None else []
    text = _truncate_text(raw, limits.max_text_chars, warnings)
    if not text and tables:
        text = _truncate_text(_table_text(table), limits.max_text_chars, warnings)
    if not text:
        _add_warning(warnings, "no_extractable_text")
    metadata: dict[str, Any] = {
        "format": "tsv" if delimiter == "\t" else "csv",
        "encoding": encoding,
        "row_count": table["row_count"] if table else 0,
        "column_count": table["column_count"] if table else 0,
        "table_count": len(tables),
    }
    blocks = [
        {
            "text": text,
            "locator_type": "table",
            "locator": filename[:120],
            "locator_index": 0,
            "section": None,
        }
    ] if text else []
    return ParsedDocument(
        text=text,
        metadata=metadata,
        tables=tables,
        warnings=warnings,
        blocks=blocks,
    )


def _parse_xml(data: bytes, *, label: str) -> ET.Element:
    upper = data.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise UnsafeDocumentError(
            f"The {label} contains unsupported XML declarations."
        )
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise DocumentParseError(f"The {label} XML could not be parsed.") from exc


def _open_zip(data: bytes, limits: ParseLimits) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise DocumentParseError("The document archive is invalid.") from exc
    infos = archive.infolist()
    if len(infos) > _MAX_ZIP_ENTRIES:
        archive.close()
        raise UnsafeDocumentError(
            "The document archive contains too many entries."
        )
    total = 0
    for info in infos:
        if info.flag_bits & 0x1:
            archive.close()
            raise DocumentParseError(
                "Encrypted document archives are not supported."
            )
        if info.file_size > limits.max_zip_member_bytes:
            archive.close()
            raise DocumentTooLargeError(
                "The document archive exceeds the safe size limit."
            )
        total += info.file_size
        if total > limits.max_zip_total_bytes:
            archive.close()
            raise DocumentTooLargeError(
                "The document archive exceeds the safe size limit."
            )
    return archive


def _read_zip_member(
    archive: zipfile.ZipFile, name: str, max_bytes: int
) -> bytes | None:
    if name not in archive.NameToInfo:
        return None
    info = archive.NameToInfo[name]
    if info.file_size > max_bytes:
        raise DocumentTooLargeError(
            "The document contains an oversized internal file."
        )
    try:
        with archive.open(info) as handle:
            data = handle.read(max_bytes + 1)
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise DocumentParseError(
            "The document archive could not be read."
        ) from exc
    if len(data) > max_bytes:
        raise DocumentTooLargeError(
            "The document contains an oversized internal file."
        )
    return data


def _parse_pdf(data: bytes, limits: ParseLimits) -> ParsedDocument:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency is required
        raise DocumentParseError("PDF support is unavailable.") from exc
    warnings: list[str] = []
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except Exception:
                decrypted = 0
            if not decrypted:
                raise DocumentParseError(
                    "Encrypted PDFs are not supported."
                )
        page_count = len(reader.pages)
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError("The PDF could not be parsed.") from exc
    pages_to_read = min(page_count, _MAX_PDF_PAGES)
    if page_count > _MAX_PDF_PAGES:
        _add_warning(warnings, "pdf_page_limit_reached")
    chunks: list[str] = []
    blocks: list[dict[str, Any]] = []
    used = 0
    pages_read = 0
    truncated = False
    for index in range(pages_to_read):
        try:
            page_text = reader.pages[index].extract_text() or ""
        except Exception:
            page_text = ""
            _add_warning(warnings, "pdf_page_extraction_failed")
        pages_read += 1
        cleaned = _normalize_block(page_text)
        if not cleaned:
            continue
        remaining = limits.max_text_chars - used
        if remaining <= 0:
            truncated = True
            break
        if len(cleaned) > remaining:
            piece = cleaned[:remaining].rstrip()
            chunks.append(piece)
            blocks.append(
                {
                    "text": piece,
                    "locator_type": "page",
                    "locator": str(index + 1),
                    "locator_index": index + 1,
                    "section": None,
                }
            )
            used = limits.max_text_chars
            truncated = True
            break
        chunks.append(cleaned)
        blocks.append(
            {
                "text": cleaned,
                "locator_type": "page",
                "locator": str(index + 1),
                "locator_index": index + 1,
                "section": None,
            }
        )
        used += len(cleaned) + 2
    if truncated or (pages_read < page_count):
        _add_warning(warnings, "text_truncated")
    text = "\n\n".join(chunks).strip()
    if not text:
        _add_warning(warnings, "no_extractable_text")
    metadata: dict[str, Any] = {
        "format": "pdf",
        "page_count": page_count,
        "pages_read": pages_read,
    }
    try:
        raw_metadata = reader.metadata
        if raw_metadata is not None:
            for key, field_name in (
                ("title", "title"),
                ("author", "author"),
            ):
                value = getattr(raw_metadata, key, None)
                if isinstance(value, str) and value.strip():
                    metadata[field_name] = _normalize_cell(value)[:300]
    except Exception:
        pass
    return ParsedDocument(
        text=text, metadata=metadata, warnings=warnings, blocks=blocks
    )


def _parse_xlsx(data: bytes, limits: ParseLimits) -> ParsedDocument:
    warnings: list[str] = []
    archive = _open_zip(data, limits)
    with archive:
        workbook_data = _read_zip_member(
            archive, "xl/workbook.xml", limits.max_zip_member_bytes
        )
        if workbook_data is None:
            raise DocumentParseError(
                "The spreadsheet is missing its workbook structure."
            )
        workbook_root = _parse_xml(workbook_data, label="spreadsheet")
        shared_data = _read_zip_member(
            archive, "xl/sharedStrings.xml", limits.max_zip_member_bytes
        )
        shared_strings: list[str] = []
        if shared_data is not None:
            shared_root = _parse_xml(shared_data, label="spreadsheet")
            for item in shared_root.findall(f"{_S_NS}si"):
                value = "".join(
                    node.text or "" for node in item.iter(f"{_S_NS}t")
                )
                shared_strings.append(_normalize_cell(value))

        rels_data = _read_zip_member(
            archive,
            "xl/_rels/workbook.xml.rels",
            limits.max_zip_member_bytes,
        )
        rel_targets: dict[str, str] = {}
        if rels_data is not None:
            rels_root = _parse_xml(rels_data, label="spreadsheet")
            for rel in rels_root:
                rel_id = rel.get("Id")
                target = rel.get("Target")
                if rel_id and target:
                    rel_targets[rel_id] = target

        sheet_defs: list[tuple[str, str | None]] = []
        sheets_el = workbook_root.find(f"{_S_NS}sheets")
        if sheets_el is not None:
            for sheet in sheets_el.findall(f"{_S_NS}sheet"):
                rel_id = sheet.get(f"{_REL_NS}id")
                sheet_defs.append((sheet.get("name") or "", rel_id))
        if not sheet_defs:
            raise DocumentParseError(
                "The spreadsheet contains no worksheets."
            )

        tables: list[dict[str, Any]] = []
        blocks: list[dict[str, Any]] = []
        table_budget = [_MAX_TABLE_TOTAL_CHARS]
        text_parts: list[str] = []
        text_used = 0
        total_rows_read = 0
        truncated_any = False
        sheet_names = [
            name or f"Sheet {i + 1}" for i, (name, _) in enumerate(sheet_defs)
        ]
        for sheet_index, (sheet_name, rel_id) in enumerate(sheet_defs):
            if sheet_index >= 30:
                _add_warning(warnings, "sheet_limit_reached")
                truncated_any = True
                break
            sheet_truncated = False
            target = rel_targets.get(rel_id or "", "")
            if target:
                target = target.lstrip("/")
                if not target.startswith("xl/"):
                    target = "xl/" + target
                if ".." in target.split("/"):
                    raise UnsafeDocumentError(
                        "The spreadsheet contains an unsafe worksheet path."
                    )
            else:
                target = f"xl/worksheets/sheet{sheet_index + 1}.xml"
            sheet_data = _read_zip_member(
                archive, target, limits.max_zip_member_bytes
            )
            if sheet_data is None:
                _add_warning(warnings, "worksheet_missing")
                continue
            sheet_root = _parse_xml(sheet_data, label="spreadsheet")
            sheet_data_el = sheet_root.find(f"{_S_NS}sheetData")
            raw_rows: list[list[str]] = []
            if sheet_data_el is not None:
                for row_el in sheet_data_el.findall(f"{_S_NS}row"):
                    if (
                        total_rows_read >= limits.max_table_rows + 1
                        or len(raw_rows) >= limits.max_table_rows + 1
                    ):
                        truncated_any = True
                        sheet_truncated = True
                        _add_warning(warnings, "table_rows_truncated")
                        break
                    row_values: dict[int, str] = {}
                    next_col = 0
                    for cell in row_el.findall(f"{_S_NS}c"):
                        ref = cell.get("r") or ""
                        match = _CELL_RE.match(ref)
                        if match:
                            col_index = _col_to_index(match.group(1))
                            next_col = col_index + 1
                        else:
                            col_index = next_col
                            next_col += 1
                        if col_index >= _MAX_COLUMNS:
                            continue
                        cell_type = cell.get("t") or ""
                        if cell_type == "inlineStr":
                            inline = cell.find(f"{_S_NS}is")
                            value = (
                                "".join(
                                    node.text or ""
                                    for node in inline.iter(f"{_S_NS}t")
                                )
                                if inline is not None
                                else ""
                            )
                        else:
                            value_el = cell.find(f"{_S_NS}v")
                            raw_value = (
                                value_el.text
                                if value_el is not None and value_el.text
                                else ""
                            )
                            if cell_type == "s":
                                try:
                                    index = int(raw_value)
                                    value = (
                                        shared_strings[index]
                                        if 0 <= index < len(shared_strings)
                                        else ""
                                    )
                                except (ValueError, IndexError):
                                    value = ""
                            elif cell_type == "b":
                                value = "TRUE" if raw_value == "1" else "FALSE"
                            else:
                                value = raw_value
                        row_values[col_index] = value
                    if not row_values:
                        continue
                    width = min(max(row_values) + 1, _MAX_COLUMNS)
                    raw_rows.append(
                        [row_values.get(idx, "") for idx in range(width)]
                    )
                    total_rows_read += 1
            table = _build_table(
                name=sheet_name,
                raw_rows=raw_rows,
                limits=limits,
                header_mode="always",
                budget=table_budget,
                warnings=warnings,
                force_truncated=sheet_truncated,
            )
            if table is not None:
                tables.append(table)
                sheet_block = f"Sheet: {sheet_name}\n" + _table_text(table)
                remaining = limits.max_text_chars - text_used
                if remaining <= 0:
                    truncated_any = True
                    _add_warning(warnings, "text_truncated")
                    break
                if len(sheet_block) > remaining:
                    piece = sheet_block[:remaining].rstrip()
                    text_parts.append(piece)
                    blocks.append(
                        {
                            "text": piece,
                            "locator_type": "sheet",
                            "locator": sheet_name[:120],
                            "locator_index": sheet_index + 1,
                            "section": sheet_name[:200],
                        }
                    )
                    text_used = limits.max_text_chars
                    truncated_any = True
                    _add_warning(warnings, "text_truncated")
                    break
                text_parts.append(sheet_block)
                blocks.append(
                    {
                        "text": sheet_block,
                        "locator_type": "sheet",
                        "locator": sheet_name[:120],
                        "locator_index": sheet_index + 1,
                        "section": sheet_name[:200],
                    }
                )
                text_used += len(sheet_block) + 2
    text = _truncate_text("\n".join(text_parts), limits.max_text_chars, warnings)
    if truncated_any:
        _add_warning(warnings, "text_truncated")
    if not text:
        _add_warning(warnings, "no_extractable_text")
    metadata: dict[str, Any] = {
        "format": "xlsx",
        "sheet_count": len(sheet_defs),
        "sheet_names": sheet_names[:30],
        "table_count": len(tables),
    }
    return ParsedDocument(
        text=text,
        metadata=metadata,
        tables=tables,
        warnings=warnings,
        blocks=blocks,
    )


def _col_to_index(letters: str) -> int:
    value = 0
    for char in letters.upper():
        value = value * 26 + (ord(char) - ord("A") + 1)
    return value - 1


def _extract_docx_paragraph_text(element: ET.Element) -> str:
    pieces: list[str] = []
    for node in element.iter():
        if node.tag == f"{_W_NS}t":
            pieces.append(node.text or "")
        elif node.tag == f"{_W_NS}tab":
            pieces.append("\t")
        elif node.tag in (f"{_W_NS}br", f"{_W_NS}cr"):
            pieces.append("\n")
    return "".join(pieces)


def _parse_docx(data: bytes, limits: ParseLimits) -> ParsedDocument:
    warnings: list[str] = []
    archive = _open_zip(data, limits)
    with archive:
        document_data = _read_zip_member(
            archive, "word/document.xml", limits.max_zip_member_bytes
        )
        if document_data is None:
            raise DocumentParseError(
                "The Word document is missing its main content."
            )
        root = _parse_xml(document_data, label="Word document")
        body = root.find(f"{_W_NS}body")
        if body is None:
            raise DocumentParseError("The Word document structure is invalid.")
        paragraphs: list[str] = []
        blocks: list[dict[str, Any]] = []
        text_parts: list[str] = []
        raw_tables: list[tuple[str, list[list[str]]]] = []
        for child in body:
            if child.tag == f"{_W_NS}p":
                paragraph = _normalize_block(
                    _extract_docx_paragraph_text(child)
                )
                if paragraph:
                    paragraphs.append(paragraph)
                    blocks.append(
                        {
                            "text": paragraph,
                            "locator_type": "paragraph",
                            "locator": str(len(paragraphs)),
                            "locator_index": len(paragraphs),
                            "section": None,
                        }
                    )
                    text_parts.append(paragraph)
            elif child.tag == f"{_W_NS}tbl":
                rows: list[list[str]] = []
                for row_el in child.findall(f"{_W_NS}tr"):
                    if len(rows) > limits.max_table_rows:
                        _add_warning(warnings, "table_rows_truncated")
                        break
                    cells: list[str] = []
                    for cell_el in row_el.findall(f"{_W_NS}tc"):
                        if len(cells) >= _MAX_COLUMNS:
                            _add_warning(warnings, "table_columns_truncated")
                            break
                        cell_paragraphs = [
                            _normalize_block(
                                _extract_docx_paragraph_text(p)
                            )
                            for p in cell_el.findall(f".//{_W_NS}p")
                        ]
                        cells.append(
                            " ".join(part for part in cell_paragraphs if part)
                        )
                    rows.append(cells)
                if rows:
                    raw_tables.append((f"Table {len(raw_tables) + 1}", rows))
        core_data = _read_zip_member(
            archive, "docProps/core.xml", min(limits.max_zip_member_bytes, 1_000_000)
        )
        metadata: dict[str, Any] = {
            "format": "docx",
            "paragraph_count": len(paragraphs),
            "table_count": len(raw_tables),
        }
        if core_data is not None:
            try:
                core_root = _parse_xml(core_data, label="Word document")
                for key in ("title", "creator"):
                    for node in core_root.iter():
                        tag = node.tag.rsplit("}", 1)[-1]
                        if tag == key and node.text and node.text.strip():
                            metadata[key] = _normalize_cell(node.text)[:300]
                            break
            except DocumentParseError:
                _add_warning(warnings, "metadata_unreadable")

    tables: list[dict[str, Any]] = []
    table_budget = [_MAX_TABLE_TOTAL_CHARS]
    for name, rows in raw_tables:
        table = _build_table(
            name=name,
            raw_rows=rows,
            limits=limits,
            header_mode="if_plausible",
            budget=table_budget,
            warnings=warnings,
        )
        if table is not None:
            tables.append(table)
            block_text = f"{name}:\n{_table_text(table)}"
            text_parts.append(block_text)
            blocks.append(
                {
                    "text": block_text,
                    "locator_type": "table",
                    "locator": name[:120],
                    "locator_index": len(tables),
                    "section": None,
                }
            )
    text = _truncate_text("\n\n".join(text_parts), limits.max_text_chars, warnings)
    if not text:
        _add_warning(warnings, "no_extractable_text")
    metadata["table_count"] = len(tables)
    return ParsedDocument(
        text=text,
        metadata=metadata,
        tables=tables,
        warnings=warnings,
        blocks=blocks,
    )


def _parse_pptx(data: bytes, limits: ParseLimits) -> ParsedDocument:
    warnings: list[str] = []
    archive = _open_zip(data, limits)
    with archive:
        slide_members: list[tuple[int, str]] = []
        for name in archive.namelist():
            match = _SLIDE_RE.match(name)
            if match:
                slide_members.append((int(match.group(1)), name))
        slide_members.sort(key=lambda item: item[0])
        if not slide_members:
            raise DocumentParseError(
                "The presentation contains no readable slides."
            )
        if len(slide_members) > _MAX_SLIDES:
            _add_warning(warnings, "slide_limit_reached")
        total_slides = len(slide_members)
        slide_members = slide_members[:_MAX_SLIDES]
        chunks: list[str] = []
        blocks: list[dict[str, Any]] = []
        used = 0
        truncated = False
        first_heading = ""
        for order, (_number, member) in enumerate(slide_members, start=1):
            slide_data = _read_zip_member(
                archive, member, limits.max_zip_member_bytes
            )
            if slide_data is None:
                continue
            root = _parse_xml(slide_data, label="presentation")
            paragraphs: list[str] = []
            for paragraph in root.iter(f"{_A_NS}p"):
                text = "".join(
                    node.text or "" for node in paragraph.iter(f"{_A_NS}t")
                )
                cleaned = _normalize_cell(text)
                if cleaned:
                    paragraphs.append(cleaned)
            if not paragraphs:
                continue
            if not first_heading and paragraphs:
                first_heading = paragraphs[0][:300]
            block = f"Slide {order}:\n" + "\n".join(paragraphs)
            remaining = limits.max_text_chars - used
            if remaining <= 0:
                truncated = True
                break
            if len(block) > remaining:
                piece = block[:remaining].rstrip()
                chunks.append(piece)
                blocks.append(
                    {
                        "text": piece,
                        "locator_type": "slide",
                        "locator": str(order),
                        "locator_index": order,
                        "section": paragraphs[0][:200] if paragraphs else None,
                    }
                )
                used = limits.max_text_chars
                truncated = True
                break
            chunks.append(block)
            blocks.append(
                {
                    "text": block,
                    "locator_type": "slide",
                    "locator": str(order),
                    "locator_index": order,
                    "section": paragraphs[0][:200] if paragraphs else None,
                }
            )
            used += len(block) + 2
        core_data = _read_zip_member(
            archive, "docProps/core.xml", min(limits.max_zip_member_bytes, 1_000_000)
        )
        metadata: dict[str, Any] = {
            "format": "pptx",
            "slide_count": total_slides,
            "slides_read": len(chunks),
        }
        if core_data is not None:
            try:
                core_root = _parse_xml(core_data, label="presentation")
                for key in ("title", "creator"):
                    for node in core_root.iter():
                        tag = node.tag.rsplit("}", 1)[-1]
                        if tag == key and node.text and node.text.strip():
                            metadata[key] = _normalize_cell(node.text)[:300]
                            break
            except DocumentParseError:
                _add_warning(warnings, "metadata_unreadable")
    if truncated:
        _add_warning(warnings, "text_truncated")
    text = _truncate_text("\n\n".join(chunks), limits.max_text_chars, warnings)
    if "title" not in metadata and first_heading:
        metadata["title"] = first_heading
    if not text:
        _add_warning(warnings, "no_extractable_text")
    return ParsedDocument(
        text=text, metadata=metadata, warnings=warnings, blocks=blocks
    )


def _ipynb_join(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(item for item in value if isinstance(item, str))
    return ""


def _ipynb_output_text(output: Any) -> str | None:
    if not isinstance(output, dict):
        return None
    output_type = str(output.get("output_type") or "")
    if output_type == "stream":
        text = _ipynb_join(output.get("text")).strip()
        if text:
            stream_name = str(output.get("name") or "stdout")[:40]
            return f"{stream_name}: {text}"
        return None
    if output_type in {"execute_result", "display_data"}:
        data = output.get("data")
        if isinstance(data, dict):
            plain = data.get("text/plain")
            if plain is not None:
                text = _ipynb_join(plain).strip()
                if text:
                    return text
            if any(str(key).startswith("image/") for key in data):
                return "[image output omitted]"
        return None
    if output_type == "error":
        ename = str(output.get("ename") or "Error")[:200]
        evalue = str(output.get("evalue") or "")[:500]
        return f"{ename}: {evalue}".strip()
    return None


def _parse_ipynb(data: bytes, limits: ParseLimits) -> ParsedDocument:
    raw, encoding = _decode_text_bytes(data)
    warnings: list[str] = []
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        raise DocumentParseError(
            "The notebook JSON could not be parsed."
        ) from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("cells"), list):
        raise DocumentParseError("The notebook structure is invalid.")
    raw_cells = payload["cells"]
    if len(raw_cells) > _MAX_NOTEBOOK_CELLS:
        _add_warning(warnings, "cell_limit_reached")
    chunks: list[str] = []
    blocks: list[dict[str, Any]] = []
    used = 0
    truncated = len(raw_cells) > _MAX_NOTEBOOK_CELLS
    for index, cell in enumerate(raw_cells[:_MAX_NOTEBOOK_CELLS], start=1):
        if not isinstance(cell, dict):
            continue
        cell_type = str(cell.get("cell_type") or "cell").strip()[:40] or "cell"
        source = _ipynb_join(cell.get("source"))
        source = source.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        source = _DATA_URI_RE.sub("[embedded image data omitted]", source)
        parts = [f"Cell {index} [{cell_type}]"]
        if source.strip():
            parts.append(source)
        outputs = cell.get("outputs")
        if cell_type == "code" and isinstance(outputs, list) and outputs:
            rendered: list[str] = []
            for output in outputs[:20]:
                text = _ipynb_output_text(output)
                if not text:
                    continue
                text = _DATA_URI_RE.sub("[embedded image data omitted]", text)
                if len(text) > _MAX_NOTEBOOK_OUTPUT_CHARS:
                    text = (
                        text[:_MAX_NOTEBOOK_OUTPUT_CHARS].rstrip()
                        + "\n[output truncated]"
                    )
                    _add_warning(warnings, "output_truncated")
                rendered.append(text)
            if rendered:
                parts.append("Outputs:\n" + "\n---\n".join(rendered))
            else:
                parts.append("Outputs: [non-text output omitted]")
        block = "\n".join(parts)
        remaining = limits.max_text_chars - used
        if remaining <= 0:
            truncated = True
            _add_warning(warnings, "text_truncated")
            break
        if len(block) > remaining:
            piece = block[:remaining].rstrip()
            chunks.append(piece)
            blocks.append(
                {
                    "text": piece,
                    "locator_type": "cell",
                    "locator": str(index),
                    "locator_index": index,
                    "section": f"Cell {index} [{cell_type}]"[:200],
                }
            )
            used = limits.max_text_chars
            truncated = True
            _add_warning(warnings, "text_truncated")
            break
        chunks.append(block)
        blocks.append(
            {
                "text": block,
                "locator_type": "cell",
                "locator": str(index),
                "locator_index": index,
                "section": f"Cell {index} [{cell_type}]"[:200],
            }
        )
        used += len(block) + 2
    if truncated and "text_truncated" not in warnings:
        _add_warning(warnings, "text_truncated")
    text = _truncate_text("\n\n".join(chunks), limits.max_text_chars, warnings)
    if not text:
        _add_warning(warnings, "no_extractable_text")
    metadata: dict[str, Any] = {
        "format": "ipynb",
        "encoding": encoding,
        "cell_count": len(raw_cells),
    }
    return ParsedDocument(
        text=text, metadata=metadata, warnings=warnings, blocks=blocks
    )


def parse_document(
    data: bytes,
    extension: str,
    *,
    filename: str,
    limits: ParseLimits,
) -> ParsedDocument:
    """Dispatch parsing based on a supported file extension."""
    info = format_info(extension)
    if info is None:
        raise UnsupportedFileTypeError()
    _media_type, parser = info
    if parser in {"text", "markdown"}:
        return _parse_text_file(
            data, limits, markdown=parser == "markdown"
        )
    if parser in {"csv", "tsv"}:
        return _parse_delimited(
            data,
            limits,
            filename=filename,
            delimiter="\t" if parser == "tsv" else ",",
        )
    if parser == "pdf":
        return _parse_pdf(data, limits)
    if parser == "xlsx":
        return _parse_xlsx(data, limits)
    if parser == "docx":
        return _parse_docx(data, limits)
    if parser == "pptx":
        return _parse_pptx(data, limits)
    if parser == "ipynb":
        return _parse_ipynb(data, limits)
    raise UnsupportedFileTypeError()  # pragma: no cover - unreachable
