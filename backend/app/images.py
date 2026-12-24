"""Ephemeral image validation and in-memory attachment storage (Phase 4)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from backend.app.time_utils import utc_now_iso

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"


class ImageError(ValueError):
    """Safe image validation/attachment error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def detect_image_mime(data: bytes) -> str | None:
    if data.startswith(_PNG_SIGNATURE):
        return "image/png"
    if data.startswith(_JPEG_SIGNATURE):
        return "image/jpeg"
    return None


def validate_image_bytes(
    data: bytes,
    *,
    declared_mime: str | None = None,
    max_bytes: int = 5 * 1024 * 1024,
) -> str:
    """Validate raw image bytes by magic number and bounded size."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ImageError("invalid_image", "Image must not be empty.")
    if len(data) > max_bytes:
        raise ImageError(
            "image_too_large",
            f"Image must be {max_bytes} bytes or smaller.",
        )
    detected = detect_image_mime(bytes(data))
    if detected is None:
        raise ImageError(
            "unsupported_image_type",
            "Only JPEG and PNG images are supported.",
        )
    if declared_mime:
        normalized = declared_mime.split(";", 1)[0].strip().lower()
        if normalized and normalized not in {
            "application/octet-stream",
            detected,
        }:
            raise ImageError(
                "image_type_mismatch",
                "Image content does not match its declared type.",
            )
    return detected


@dataclass
class StoredImage:
    id: str
    mime_type: str
    data: bytes
    created_at: float
    expires_at: float
    expires_at_iso: str


class ImageStore:
    """Bounded, TTL-limited, in-memory image store; nothing touches disk/DB."""

    def __init__(
        self,
        *,
        ttl_seconds: int = 600,
        max_entries: int = 64,
    ) -> None:
        self.ttl_seconds = max(1, int(ttl_seconds))
        self.max_entries = max(1, int(max_entries))
        self._items: dict[str, StoredImage] = {}
        self._lock = threading.Lock()

    def _purge_locked(self, now: float | None = None) -> None:
        current = now if now is not None else time.monotonic()
        expired = [
            key
            for key, item in self._items.items()
            if item.expires_at <= current
        ]
        for key in expired:
            self._items.pop(key, None)

    def _evict_for_capacity_locked(self) -> None:
        while len(self._items) >= self.max_entries:
            oldest = min(
                self._items.items(), key=lambda pair: pair[1].created_at
            )[0]
            self._items.pop(oldest, None)

    def put(self, *, data: bytes, mime_type: str) -> StoredImage:
        image_id = str(uuid4())
        now = time.monotonic()
        expires = now + self.ttl_seconds
        item = StoredImage(
            id=image_id,
            mime_type=mime_type,
            data=bytes(data),
            created_at=now,
            expires_at=expires,
            expires_at_iso=utc_now_iso(),
        )
        with self._lock:
            self._purge_locked(now)
            self._evict_for_capacity_locked()
            self._items[image_id] = item
        return item

    def take(self, image_ids: list[str]) -> list[StoredImage]:
        """Remove and return all requested images, or raise if any is missing."""
        if not image_ids:
            return []
        with self._lock:
            now = time.monotonic()
            self._purge_locked(now)
            selected: list[StoredImage] = []
            seen: set[str] = set()
            for image_id in image_ids:
                if not isinstance(image_id, str) or not image_id or image_id in seen:
                    raise ImageError(
                        "invalid_image", "Image attachment is invalid."
                    )
                seen.add(image_id)
                item = self._items.get(image_id)
                if item is None:
                    raise ImageError(
                        "invalid_image",
                        "Image attachment is missing or expired. Attach it again.",
                    )
                selected.append(item)
            for image_id in seen:
                self._items.pop(image_id, None)
        return selected

    def count(self) -> int:
        with self._lock:
            self._purge_locked()
            return len(self._items)


def vision_hint() -> str:
    return (
        "No enabled model declares vision capability. To enable photo input, add "
        "'vision' to the capabilities list of an enabled model in "
        "config/models.yaml (and configure its provider), then restart."
    )


def image_payload(item: StoredImage) -> dict[str, Any]:
    return {
        "id": item.id,
        "mime_type": item.mime_type,
        "bytes": len(item.data),
        "expires_at": item.expires_at_iso,
    }
