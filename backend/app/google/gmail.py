"""Gmail adapter using the official Gmail REST API (v1).

Reads are bounded. Draft creation and sending are separate methods and separate
write features. Gmail's `gmail.compose` scope also permits sending at the API
level, so ATHENA enforces draft-only and sent-message confirmation gates in
code and only requests `gmail.send` when the send feature is explicitly enabled.
"""

from __future__ import annotations

import base64
import binascii
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable

from backend.app.config import Settings
from backend.app.file_parsers import DocumentParseError, ParseLimits, format_info, parse_document
from backend.app.google.client import GoogleAPIClient
from backend.app.google.errors import (
    GoogleAPIError,
    GoogleConfirmationRequiredError,
    GoogleError,
    GoogleResponseTooLargeError,
    GoogleValidationError,
)
from backend.app.google.validators import (
    int_range,
    normalize_mime_type,
    require_id,
    require_text,
    strip_html_to_text,
    truncate,
    url_segment,
    validate_recipients,
)

GMAIL_BASE = "https://gmail.googleapis.com/gmail/v1"

AuditCallback = Callable[..., dict[str, Any]]


def _header_map(payload: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    headers = payload.get("headers")
    if isinstance(headers, list):
        for item in headers:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            value = item.get("value")
            if isinstance(name, str) and isinstance(value, str):
                key = name.lower()
                if key not in result:
                    result[key] = value[:2000]
    return result


def _decode_base64url(value: Any) -> bytes | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        padded = value + "=" * (-len(value) % 4)
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except (ValueError, binascii.Error):
        return None


def _collect_part(
    part: Any,
    plain_texts: list[str],
    html_texts: list[str],
    attachments: list[dict[str, Any]],
) -> None:
    if not isinstance(part, dict):
        return
    mime_type = normalize_mime_type(part.get("mimeType"))
    filename = part.get("filename") if isinstance(part.get("filename"), str) else ""
    body = part.get("body") if isinstance(part.get("body"), dict) else {}
    attachment_id = body.get("attachmentId")
    if filename and isinstance(attachment_id, str) and attachment_id:
        raw_size = body.get("size")
        attachments.append(
            {
                "attachment_id": attachment_id,
                "filename": filename[:255],
                "mime_type": mime_type or "application/octet-stream",
                "size": int(raw_size) if isinstance(raw_size, int) else None,
            }
        )
    elif mime_type in {"text/plain", "text/html"}:
        decoded = _decode_base64url(body.get("data"))
        if decoded is not None:
            text = decoded.decode("utf-8", errors="replace")
            if mime_type == "text/plain":
                plain_texts.append(text)
            else:
                html_texts.append(text)
    parts = part.get("parts")
    if isinstance(parts, list):
        for child in parts:
            _collect_part(child, plain_texts, html_texts, attachments)


class GmailAdapter:
    """Narrow Gmail operations with no arbitrary HTTP access."""

    def __init__(
        self,
        client: GoogleAPIClient,
        settings: Settings,
        audit: AuditCallback,
    ) -> None:
        self.client = client
        self.settings = settings
        self._audit = audit

    def _record(
        self,
        action: str,
        status: str,
        *,
        error_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._audit(
            action=action,
            service="gmail",
            status=status,
            error_code=error_code,
            metadata=metadata,
        )

    def _audited(
        self,
        action: str,
        operation: Callable[[], dict[str, Any]],
        *,
        metadata: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        try:
            result = operation()
        except GoogleError as exc:
            self._record(
                action,
                "denied" if exc.status_code == 403 else "failure",
                error_code=exc.code,
            )
            raise
        self._record(
            action,
            "success",
            metadata=metadata(result) if metadata is not None else None,
        )
        return result

    def _get_metadata(self, message_id: str) -> dict[str, Any]:
        url = f"{GMAIL_BASE}/users/me/messages/{url_segment(message_id)}"
        payload = self.client.get_json(url, params={"format": "metadata"})
        if not isinstance(payload, dict):
            raise GoogleAPIError("Gmail returned an invalid message.")
        headers = _header_map(payload.get("payload") or {})
        return {
            "id": str(payload.get("id") or message_id),
            "thread_id": payload.get("threadId"),
            "from": headers.get("from"),
            "to": headers.get("to"),
            "cc": headers.get("cc"),
            "subject": headers.get("subject"),
            "date": headers.get("date"),
            "snippet": str(payload.get("snippet") or "")[:300],
            "label_ids": [
                str(item)
                for item in payload.get("labelIds", [])
                if isinstance(item, str)
            ][:50],
            "size_estimate": payload.get("sizeEstimate"),
        }

    def search_messages(self, *, query: str, max_results: int | None = None) -> dict[str, Any]:
        """Search Gmail metadata by query, bounded by configured limits."""

        def run() -> dict[str, Any]:
            clean_query = require_text(
                query, "query", max_length=500, allow_newlines=False
            )
            limit = int_range(
                max_results if max_results is not None else self.settings.google_max_results,
                "max_results",
                minimum=1,
                maximum=self.settings.google_max_results,
            )
            payload = self.client.get_json(
                f"{GMAIL_BASE}/users/me/messages",
                params={"q": clean_query, "maxResults": limit},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Gmail returned an invalid search response.")
            raw_messages = payload.get("messages")
            ids: list[str] = []
            if isinstance(raw_messages, list):
                for item in raw_messages:
                    if isinstance(item, dict):
                        raw_id = item.get("id")
                        if isinstance(raw_id, str) and raw_id and raw_id not in ids:
                            ids.append(raw_id)
                    if len(ids) >= limit:
                        break
            messages = [self._get_metadata(message_id) for message_id in ids]
            return {
                "messages": messages,
                "count": len(messages),
                "result_size_estimate": payload.get("resultSizeEstimate"),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "gmail_search",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def _parse_full_message(self, payload: Any, max_chars: int) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise GoogleAPIError("Gmail returned an invalid message.")
        message_payload = payload.get("payload")
        if not isinstance(message_payload, dict):
            message_payload = {}
        headers = _header_map(message_payload)
        plain_texts: list[str] = []
        html_texts: list[str] = []
        attachments: list[dict[str, Any]] = []
        _collect_part(message_payload, plain_texts, html_texts, attachments)
        if plain_texts:
            body_text = "\n\n".join(
                text for text in plain_texts if text.strip()
            )
        elif html_texts:
            body_text = strip_html_to_text("\n".join(html_texts))
        else:
            body_text = ""
        body_text, body_truncated = truncate(body_text.strip(), max_chars)
        return {
            "id": str(payload.get("id") or ""),
            "thread_id": payload.get("threadId"),
            "from": headers.get("from"),
            "to": headers.get("to"),
            "cc": headers.get("cc"),
            "bcc": headers.get("bcc"),
            "subject": headers.get("subject"),
            "date": headers.get("date"),
            "snippet": str(payload.get("snippet") or "")[:300],
            "label_ids": [
                str(item)
                for item in payload.get("labelIds", [])
                if isinstance(item, str)
            ][:100],
            "body_text": body_text,
            "body_truncated": body_truncated,
            "attachments": attachments[:50],
        }

    def get_message(self, *, message_id: str) -> dict[str, Any]:
        """Read one Gmail message and bounded plain-text body."""

        def run() -> dict[str, Any]:
            clean_id = require_id(message_id, "message_id")
            url = f"{GMAIL_BASE}/users/me/messages/{url_segment(clean_id)}"
            payload = self.client.get_json(url, params={"format": "full"})
            message = self._parse_full_message(
                payload, self.settings.google_max_content_chars
            )
            if not message["id"]:
                message["id"] = clean_id
            return {"message": message}

        return self._audited("gmail_read_message", run)

    def get_thread(self, *, thread_id: str) -> dict[str, Any]:
        """Read a Gmail thread with bounded messages and text."""

        def run() -> dict[str, Any]:
            clean_id = require_id(thread_id, "thread_id")
            url = f"{GMAIL_BASE}/users/me/threads/{url_segment(clean_id)}"
            payload = self.client.get_json(url, params={"format": "full"})
            if not isinstance(payload, dict):
                raise GoogleAPIError("Gmail returned an invalid thread.")
            raw_messages = payload.get("messages")
            messages: list[dict[str, Any]] = []
            remaining = self.settings.google_max_content_chars
            truncated = False
            if isinstance(raw_messages, list):
                if len(raw_messages) > 50:
                    truncated = True
                for item in raw_messages[:50]:
                    budget = max(500, remaining)
                    parsed = self._parse_full_message(item, budget)
                    if parsed["body_truncated"]:
                        truncated = True
                    remaining -= len(parsed["body_text"])
                    messages.append(parsed)
                    if remaining <= 0:
                        truncated = True
                        break
            return {
                "thread_id": str(payload.get("id") or clean_id),
                "messages": messages,
                "message_count": len(messages),
                "truncated": truncated,
            }

        return self._audited(
            "gmail_read_thread",
            run,
            metadata=lambda result: {"result_count": result["message_count"]},
        )

    def read_attachment(
        self,
        *,
        message_id: str,
        attachment_id: str,
        filename: str = "attachment",
        mime_type: str = "",
    ) -> dict[str, Any]:
        """Fetch and extract bounded text from one Gmail attachment."""

        def run() -> dict[str, Any]:
            clean_message_id = require_id(message_id, "message_id")
            clean_attachment_id = require_id(attachment_id, "attachment_id")
            clean_filename = (
                require_text(
                    filename,
                    "filename",
                    max_length=255,
                    allow_newlines=False,
                    min_length=0,
                )
                or "attachment"
            )
            clean_mime = normalize_mime_type(mime_type)
            url = (
                f"{GMAIL_BASE}/users/me/messages/{url_segment(clean_message_id)}"
                f"/attachments/{url_segment(clean_attachment_id)}"
            )
            payload = self.client.get_json(url)
            if not isinstance(payload, dict):
                raise GoogleAPIError("Gmail returned an invalid attachment.")
            raw_data = payload.get("data")
            if not isinstance(raw_data, str) or not raw_data:
                raise GoogleAPIError("Gmail returned an empty attachment.")
            if len(raw_data) > (self.settings.google_max_attachment_bytes * 2):
                raise GoogleResponseTooLargeError(
                    "The Gmail attachment exceeds the configured size limit."
                )
            decoded = _decode_base64url(raw_data)
            if decoded is None:
                raise GoogleAPIError("Gmail returned an invalid attachment.")
            if len(decoded) > self.settings.google_max_attachment_bytes:
                raise GoogleResponseTooLargeError(
                    "The Gmail attachment exceeds the configured size limit."
                )
            extension = Path(clean_filename).suffix.lower()
            text = ""
            parsed_format = "text"
            warnings: list[str] = []
            if clean_mime.startswith("text/") or clean_mime in {
                "application/json",
                "application/xml",
                "application/csv",
                "application/x-yaml",
                "application/yaml",
            }:
                text = decoded.decode("utf-8", errors="replace")
            elif format_info(extension) is not None:
                try:
                    parsed = parse_document(
                        decoded,
                        extension,
                        filename=clean_filename,
                        limits=ParseLimits(
                            max_text_chars=self.settings.google_max_content_chars
                        ),
                    )
                except DocumentParseError as exc:
                    raise GoogleValidationError(
                        "The Gmail attachment could not be parsed as text."
                    ) from exc
                text = parsed.text
                warnings = list(parsed.warnings)
                parsed_format = str(parsed.metadata.get("format") or extension)
            else:
                raise GoogleValidationError(
                    "This Gmail attachment type cannot be extracted as text."
                )
            clean_text, truncated = truncate(
                text.strip(), self.settings.google_max_content_chars
            )
            return {
                "message_id": clean_message_id,
                "attachment_id": clean_attachment_id,
                "filename": clean_filename,
                "mime_type": clean_mime or None,
                "size_bytes": len(decoded),
                "format": parsed_format,
                "text": clean_text,
                "truncated": truncated,
                "warnings": warnings,
            }

        return self._audited(
            "gmail_read_attachment",
            run,
            metadata=lambda result: {"result_count": 1},
        )

    def _build_raw_message(
        self,
        *,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str],
        bcc: list[str],
    ) -> str:
        message = EmailMessage()
        message["To"] = ", ".join(to)
        if cc:
            message["Cc"] = ", ".join(cc)
        if bcc:
            message["Bcc"] = ", ".join(bcc)
        message["Subject"] = subject
        message.set_content(body if body else "")
        raw = base64.urlsafe_b64encode(message.as_bytes()).rstrip(b"=").decode("ascii")
        return raw

    def _validate_outgoing(
        self,
        *,
        to: Any,
        subject: Any,
        body: Any,
        cc: Any,
        bcc: Any,
    ) -> tuple[list[str], str, str, list[str], list[str]]:
        recipients = validate_recipients(to, "to", required=True)
        cc_list = validate_recipients(cc, "cc", required=False)
        bcc_list = validate_recipients(bcc, "bcc", required=False)
        clean_subject = require_text(
            subject,
            "subject",
            max_length=500,
            min_length=0,
            allow_newlines=False,
            strip=False,
        )
        clean_body = require_text(
            body,
            "body",
            max_length=100000,
            min_length=0,
            allow_newlines=True,
            strip=False,
        )
        return recipients, clean_subject, clean_body, cc_list, bcc_list

    def create_draft(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        cc: str | None = None,
        bcc: str | None = None,
        thread_id: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Create a Gmail draft. Does not send; requires explicit confirmation."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            recipients, clean_subject, clean_body, cc_list, bcc_list = (
                self._validate_outgoing(
                    to=to, subject=subject, body=body, cc=cc, bcc=bcc
                )
            )
            raw = self._build_raw_message(
                to=recipients,
                subject=clean_subject,
                body=clean_body,
                cc=cc_list,
                bcc=bcc_list,
            )
            message_body: dict[str, Any] = {"raw": raw}
            if thread_id is not None:
                clean_thread = require_id(thread_id, "thread_id")
                message_body["threadId"] = clean_thread
            payload = self.client.post_json(
                f"{GMAIL_BASE}/users/me/drafts",
                json_body={"message": message_body},
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("id"), str):
                raise GoogleAPIError("Gmail did not confirm the draft creation.")
            nested = payload.get("message") if isinstance(payload.get("message"), dict) else {}
            return {
                "draft_id": payload["id"],
                "message_id": nested.get("id"),
                "thread_id": nested.get("threadId"),
                "to": recipients,
                "cc": cc_list,
                "bcc": bcc_list,
                "subject": clean_subject,
                "body_chars": len(clean_body),
                "status": "draft_created",
            }

        return self._audited(
            "gmail_create_draft",
            run,
            metadata=lambda result: {"resource_id": result["draft_id"]},
        )

    def send_message(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        cc: str | None = None,
        bcc: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Send an email only after explicit exact-action confirmation."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            recipients, clean_subject, clean_body, cc_list, bcc_list = (
                self._validate_outgoing(
                    to=to, subject=subject, body=body, cc=cc, bcc=bcc
                )
            )
            raw = self._build_raw_message(
                to=recipients,
                subject=clean_subject,
                body=clean_body,
                cc=cc_list,
                bcc=bcc_list,
            )
            payload = self.client.post_json(
                f"{GMAIL_BASE}/users/me/messages/send",
                json_body={"raw": raw},
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("id"), str):
                raise GoogleAPIError("Gmail did not confirm that the message was sent.")
            return {
                "message_id": payload["id"],
                "thread_id": payload.get("threadId"),
                "label_ids": [
                    str(item)
                    for item in payload.get("labelIds", [])
                    if isinstance(item, str)
                ][:50],
                "to": recipients,
                "cc": cc_list,
                "bcc": bcc_list,
                "subject": clean_subject,
                "body_chars": len(clean_body),
                "status": "sent",
            }

        return self._audited(
            "gmail_send_message",
            run,
            metadata=lambda result: {"resource_id": result["message_id"]},
        )

    def check_access(self) -> None:
        """Minimal profile call used by the connection check endpoint."""

        def run() -> dict[str, Any]:
            payload = self.client.get_json(f"{GMAIL_BASE}/users/me/profile")
            if not isinstance(payload, dict):
                raise GoogleAPIError("Gmail returned an invalid profile response.")
            return {"ok": True}

        self._audited("gmail_check", run)

