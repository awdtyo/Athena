"""SSRF-safe webpage fetching and untrusted HTML text extraction."""

from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Callable
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from starlette.concurrency import run_in_threadpool

HostResolver = Callable[[str, int], list[str]]

_WHITESPACE_RE = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_ALLOWED_CONTENT_TYPES = {
    "text/html",
    "application/xhtml+xml",
    "text/plain",
    "text/markdown",
}
_ALLOWED_PORTS = {None, 80, 443}
_SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "template",
    "svg",
    "canvas",
    "nav",
    "footer",
    "header",
    "aside",
    "form",
    "iframe",
    "object",
    "embed",
}
_BLOCK_TAGS = {
    "p",
    "div",
    "section",
    "article",
    "main",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "ul",
    "ol",
    "blockquote",
    "pre",
    "table",
    "tr",
    "td",
    "th",
    "br",
    "hr",
}


class FetchError(Exception):
    """Base class for safe webpage fetch/extraction errors."""

    code = "fetch_failed"
    public_message = "The webpage could not be fetched."
    status_code = 502

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.public_message)
        self.public_message = message or self.public_message


class UrlNotAllowedError(FetchError):
    code = "url_not_allowed"
    public_message = "That URL is not allowed."
    status_code = 422


class FetchTooLargeError(FetchError):
    code = "page_too_large"
    public_message = "The webpage exceeds the configured size limit."
    status_code = 413


class UnsupportedContentTypeError(FetchError):
    code = "unsupported_content_type"
    public_message = "The URL did not return a readable HTML or text page."
    status_code = 422


class ExtractionError(FetchError):
    code = "extraction_failed"
    public_message = "No readable text could be extracted from the page."
    status_code = 422


def default_host_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and isinstance(sockaddr[0], str):
            addresses.append(sockaddr[0])
    return addresses


def _is_public_ip(raw_ip: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw_ip.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(ip.is_global) and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: Any) -> tuple[str, str, int]:
    """Validate URL syntax and return normalized (url, hostname, port)."""
    if not isinstance(url, str):
        raise UrlNotAllowedError("URL must be text.")
    cleaned = url.strip()
    if not cleaned or len(cleaned) > 2048:
        raise UrlNotAllowedError("URL must be a valid http(s) URL.")
    if any(ord(char) < 32 or char.isspace() for char in cleaned):
        raise UrlNotAllowedError("URL must not contain whitespace or control characters.")
    try:
        parsed = urlsplit(cleaned)
    except ValueError as exc:
        raise UrlNotAllowedError("URL must be a valid http(s) URL.") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise UrlNotAllowedError("Only http and https URLs are allowed.")
    if parsed.username or parsed.password:
        raise UrlNotAllowedError("URLs with embedded credentials are not allowed.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise UrlNotAllowedError("URL port is invalid.") from exc
    if port not in _ALLOWED_PORTS:
        raise UrlNotAllowedError("Only standard web ports are allowed.")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or len(host) > 253:
        raise UrlNotAllowedError("URL hostname is invalid.")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        raise UrlNotAllowedError("Local network hosts are not allowed.")
    if "." not in host:
        raise UrlNotAllowedError("Only public internet hostnames are allowed.")
    try:
        ipaddress.ip_address(host)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False
    if is_ip_literal and not _is_public_ip(host):
        raise UrlNotAllowedError("Private or local network addresses are not allowed.")
    netloc = host
    if port is not None:
        netloc = f"{host}:{port}"
    normalized = urlunsplit(
        (parsed.scheme, netloc, parsed.path or "/", parsed.query, "")
    )
    return normalized, host, port or (443 if parsed.scheme == "https" else 80)


_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


class _ReadableHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self._stack: list[tuple[str, bool]] = []
        self.in_title = False
        self.title_parts: list[str] = []
        self.description = ""
        self.parts: list[str] = []
        self.first_heading = ""

    def _is_skipped(self, tag: str, attrs_map: dict[str, str]) -> bool:
        return (
            tag in _SKIP_TAGS
            or "hidden" in attrs_map
            or attrs_map.get("aria-hidden", "").lower() == "true"
        )

    def _push(self, tag: str, attrs_map: dict[str, str], *, void: bool) -> None:
        skipped = self._is_skipped(tag, attrs_map)
        if skipped:
            if not void:
                self._stack.append((tag, True))
                self.skip_depth += 1
            return
        if not void:
            self._stack.append((tag, False))
        if self.skip_depth == 0 and tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attrs_map = {key.lower(): (value or "") for key, value in attrs}
        if tag == "meta":
            name = attrs_map.get("name", "").lower()
            if name == "description" and not self.description:
                self.description = attrs_map.get("content", "")
            return
        if tag == "title":
            self.in_title = True
            return
        self._push(tag, attrs_map, void=tag in _VOID_TAGS)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "meta":
            attrs_map = {key.lower(): (value or "") for key, value in attrs}
            if (
                attrs_map.get("name", "").lower() == "description"
                and not self.description
            ):
                self.description = attrs_map.get("content", "")
            return
        if tag == "title":
            return
        attrs_map = {key.lower(): (value or "") for key, value in attrs}
        if self.skip_depth == 0 and tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
            return
        if tag in _VOID_TAGS:
            return
        match_index = None
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                match_index = index
                break
        if match_index is None:
            return
        if self.skip_depth == 0 and tag in _BLOCK_TAGS:
            self.parts.append("\n")
        while len(self._stack) > match_index:
            _name, skipped = self._stack.pop()
            if skipped:
                self.skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
            return
        if self.skip_depth == 0 and data:
            self.parts.append(data)


def _normalize_text(text: str) -> str:
    text = text.replace("\x00", " ")
    lines: list[str] = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cleaned = _WHITESPACE_RE.sub(" ", raw_line).strip()
        if cleaned:
            lines.append(cleaned)
    return _BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def extract_readable_content(
    raw_text: str,
    *,
    content_type: str,
    max_chars: int,
) -> dict[str, Any]:
    """Extract readable text and metadata from HTML or plain text."""
    if content_type in {"text/html", "application/xhtml+xml"}:
        parser = _ReadableHTMLParser()
        try:
            parser.feed(raw_text)
            parser.close()
        except Exception as exc:
            raise ExtractionError("The HTML page could not be parsed.") from exc
        title = _normalize_text(" ".join(parser.title_parts))
        description = _normalize_text(parser.description)[:500]
        text = _normalize_text("".join(parser.parts))
    elif content_type in {"text/plain", "text/markdown"}:
        title = ""
        description = ""
        text = _normalize_text(raw_text)
    else:
        raise UnsupportedContentTypeError()
    if not text:
        raise ExtractionError()
    truncated = len(text) > max_chars
    if truncated:
        text = text[:max_chars].rstrip()
    return {
        "title": title[:300],
        "description": description,
        "text": text,
        "word_count": len(re.findall(r"\S+", text)),
        "truncated": truncated,
    }


class WebFetcher:
    """Fetch public webpages with SSRF checks, bounded redirects and size limits."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 15.0,
        max_bytes: int = 2 * 1024 * 1024,
        max_text_chars: int = 20000,
        max_redirects: int = 3,
        resolver: HostResolver | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes
        self.max_text_chars = max_text_chars
        self.max_redirects = max_redirects
        self.resolver = resolver or default_host_resolver
        self.transport = transport

    async def _ensure_public_host(self, host: str, port: int) -> None:
        try:
            raw_addresses = await run_in_threadpool(self.resolver, host, port)
        except Exception as exc:
            raise FetchError("The webpage hostname could not be resolved.") from exc
        if not raw_addresses:
            raise FetchError("The webpage hostname could not be resolved.")
        for address in raw_addresses:
            if not _is_public_ip(address):
                raise UrlNotAllowedError(
                    "Private or local network addresses are not allowed."
                )

    async def fetch(self, url: str) -> dict[str, Any]:
        current, host, port = validate_public_url(url)
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
            transport=self.transport,
        ) as client:
            for redirect_count in range(self.max_redirects + 1):
                await self._ensure_public_host(host, port)
                try:
                    async with client.stream(
                        "GET",
                        current,
                        headers={
                            "User-Agent": "ATHENA/0.6 (local research reader)",
                            "Accept": (
                                "text/html,application/xhtml+xml,"
                                "text/plain;q=0.9,*/*;q=0.1"
                            ),
                        },
                    ) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                raise FetchError("The webpage returned an invalid redirect.")
                            if redirect_count >= self.max_redirects:
                                raise FetchError("The webpage redirected too many times.")
                            next_url, host, port = validate_public_url(
                                urljoin(current, location)
                            )
                            current = next_url
                            continue
                        if response.status_code >= 400:
                            raise FetchError(
                                f"The webpage returned HTTP {response.status_code}."
                            )
                        content_type = (
                            response.headers.get("content-type", "")
                            .split(";", 1)[0]
                            .strip()
                            .lower()
                        )
                        if content_type not in _ALLOWED_CONTENT_TYPES:
                            raise UnsupportedContentTypeError()
                        try:
                            declared_length = int(
                                response.headers.get("content-length", "")
                            )
                        except ValueError:
                            declared_length = None
                        if declared_length is not None and declared_length > self.max_bytes:
                            raise FetchTooLargeError()
                        buffer = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(buffer) + len(chunk) > self.max_bytes:
                                raise FetchTooLargeError()
                            buffer.extend(chunk)
                        encoding = "utf-8"
                        charset_match = re.search(
                            r"charset=([A-Za-z0-9._-]+)",
                            response.headers.get("content-type", ""),
                            re.IGNORECASE,
                        )
                        if charset_match:
                            encoding = charset_match.group(1)
                        try:
                            raw_text = bytes(buffer).decode(encoding, errors="replace")
                        except LookupError:
                            raw_text = bytes(buffer).decode("utf-8", errors="replace")
                        extracted = extract_readable_content(
                            raw_text,
                            content_type=content_type,
                            max_chars=self.max_text_chars,
                        )
                        return {
                            "url": url.strip(),
                            "final_url": current,
                            "content_type": content_type,
                            "title": extracted["title"],
                            "description": extracted["description"],
                            "text": extracted["text"],
                            "word_count": extracted["word_count"],
                            "truncated": extracted["truncated"],
                        }
                except FetchError:
                    raise
                except httpx.TimeoutException as exc:
                    raise FetchError("The webpage request timed out.") from exc
                except httpx.RequestError as exc:
                    raise FetchError("The webpage could not be fetched.") from exc
        raise FetchError("The webpage could not be fetched.")
