"""Standards-compliant Web Push delivery with VAPID and RFC 8291 encryption.

Push subscriptions are treated as sensitive: endpoints and encryption keys are
stored server-side, never logged, and never returned by API responses. The
browser only receives a public VAPID key and safe subscription metadata.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import struct
import time
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand

from backend.app.time_utils import utc_now_iso

logger = logging.getLogger("athena")

_MAX_ENDPOINT_CHARS = 2048
_MAX_LABEL_CHARS = 80
_MAX_PAYLOAD_BYTES = 3052
_RECORD_SIZE = 4096
_ALLOWED_ENDPOINT_HOSTS = frozenset(
    {
        "fcm.googleapis.com",
        "updates.push.services.mozilla.com",
        "push.services.mozilla.com",
        "web.push.apple.com",
    }
)
_ALLOWED_ENDPOINT_SUFFIXES = (".notify.windows.com",)
_B64URL_ALPHABET = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_="
)


class PushValidationError(ValueError):
    """Safe registration validation failure."""


class PushSubscriptionLimitError(ValueError):
    """Raised when a device exceeds its subscription limit."""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: Any, *, field: str, max_chars: int = 512) -> bytes:
    if not isinstance(value, str):
        raise PushValidationError(f"{field} must be a string.")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_chars:
        raise PushValidationError(f"{field} is invalid.")
    if any(character not in _B64URL_ALPHABET for character in cleaned):
        raise PushValidationError(f"{field} is invalid.")
    padded = cleaned + "=" * (-len(cleaned) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception as exc:  # pragma: no cover - defensive
        raise PushValidationError(f"{field} is invalid.") from exc


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def generate_vapid_keys() -> tuple[str, str]:
    """Generate a P-256 VAPID key pair as (public_key, private_key) base64url."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_bytes = private_key.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    private_value = private_key.private_numbers().private_value
    return (
        _b64url_encode(public_bytes),
        _b64url_encode(private_value.to_bytes(32, "big")),
    )


def validate_vapid_subject(subject: Any) -> str:
    cleaned = str(subject or "").strip()
    if cleaned.startswith("mailto:") and len(cleaned) > 7 and "@" in cleaned[7:]:
        return cleaned
    if cleaned.startswith("https://") and len(cleaned) > 8:
        return cleaned
    raise PushValidationError(
        "VAPID subject must be a mailto: address or an https:// URL."
    )


def _load_vapid_private_key(private_key: Any) -> ec.EllipticCurvePrivateKey:
    raw = _b64url_decode(private_key, field="VAPID private key", max_chars=128)
    if len(raw) != 32:
        raise PushValidationError("VAPID private key is invalid.")
    try:
        return ec.derive_private_key(
            int.from_bytes(raw, "big"), ec.SECP256R1()
        )
    except ValueError as exc:
        raise PushValidationError("VAPID private key is invalid.") from exc


def _load_vapid_public_bytes(public_key: Any) -> bytes:
    raw = _b64url_decode(public_key, field="VAPID public key", max_chars=128)
    if len(raw) != 65 or raw[0] != 4:
        raise PushValidationError("VAPID public key is invalid.")
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except ValueError as exc:
        raise PushValidationError("VAPID public key is invalid.") from exc
    return raw


def validate_vapid_key_pair(public_key: Any, private_key: Any) -> tuple[bytes, ec.EllipticCurvePrivateKey]:
    """Validate key formats and confirm the public key matches the private key."""
    public_bytes = _load_vapid_public_bytes(public_key)
    private_obj = _load_vapid_private_key(private_key)
    derived_public = private_obj.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    if not hmac.compare_digest(public_bytes, derived_public):
        raise PushValidationError("VAPID public and private keys do not match.")
    return public_bytes, private_obj


def _validate_p256dh(value: Any) -> bytes:
    raw = _b64url_decode(value, field="p256dh key", max_chars=256)
    if len(raw) != 65 or raw[0] != 4:
        raise PushValidationError("p256dh key is invalid.")
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except ValueError as exc:
        raise PushValidationError("p256dh key is invalid.") from exc
    return raw


def _validate_auth_secret(value: Any) -> bytes:
    raw = _b64url_decode(value, field="auth secret", max_chars=128)
    if len(raw) != 16:
        raise PushValidationError("auth secret is invalid.")
    return raw


def _validate_endpoint(value: Any) -> str:
    if not isinstance(value, str):
        raise PushValidationError("Push endpoint must be a string.")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > _MAX_ENDPOINT_CHARS:
        raise PushValidationError("Push endpoint is invalid.")
    try:
        parsed = urlparse(cleaned)
        port = parsed.port
    except ValueError as exc:
        raise PushValidationError("Push endpoint is invalid.") from exc
    if parsed.scheme != "https" or not parsed.hostname:
        raise PushValidationError("Push endpoint must use HTTPS.")
    if parsed.username or parsed.password or parsed.fragment:
        raise PushValidationError("Push endpoint contains unsupported components.")
    if port not in (None, 443):
        raise PushValidationError("Push endpoint must use the standard HTTPS port.")
    host = parsed.hostname.lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise PushValidationError("Push endpoint must use a browser push service.")
    if not (
        host in _ALLOWED_ENDPOINT_HOSTS
        or any(host.endswith(suffix) for suffix in _ALLOWED_ENDPOINT_SUFFIXES)
    ):
        raise PushValidationError("Push endpoint host is not a supported push service.")
    if not parsed.path or parsed.path == "/":
        raise PushValidationError("Push endpoint path is invalid.")
    return cleaned


def validate_push_subscription(
    *,
    endpoint: Any,
    p256dh: Any,
    auth: Any,
    expiration_time: Any = None,
    label: Any = None,
) -> dict[str, Any]:
    """Validate and normalize a browser PushSubscription registration."""
    clean_endpoint = _validate_endpoint(endpoint)
    p256dh_raw = _validate_p256dh(p256dh)
    auth_raw = _validate_auth_secret(auth)
    if expiration_time is not None:
        if isinstance(expiration_time, bool) or not isinstance(
            expiration_time, (int, float)
        ):
            raise PushValidationError("Subscription expiration is invalid.")
        expiration_time = int(expiration_time)
        if expiration_time < 0 or expiration_time > 10**16:
            raise PushValidationError("Subscription expiration is invalid.")
    clean_label = ""
    if label is not None:
        if not isinstance(label, str):
            raise PushValidationError("Subscription label must be a string.")
        clean_label = " ".join(label.split())[:_MAX_LABEL_CHARS]
    return {
        "endpoint": clean_endpoint,
        "p256dh": _b64url_encode(p256dh_raw),
        "auth": _b64url_encode(auth_raw),
        "expiration_time": expiration_time,
        "label": clean_label or "Phone notifications",
    }


def _extract_audience(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.hostname:
        raise PushValidationError("Push endpoint is invalid.")
    port = parsed.port
    host = parsed.hostname.lower().rstrip(".")
    if port and port != 443:
        return f"https://{host}:{port}"
    return f"https://{host}"


def build_vapid_authorization(
    *,
    endpoint: str,
    public_key: str,
    private_key: str,
    subject: str,
    now: datetime | None = None,
) -> str:
    """Build the RFC 8292 ``Authorization: vapid ...`` header value."""
    validate_vapid_subject(subject)
    _, private_obj = validate_vapid_key_pair(public_key, private_key)
    issued_at = (now or _utc_now()).astimezone(timezone.utc)
    header = {"typ": "JWT", "alg": "ES256"}
    claims = {
        "aud": _extract_audience(endpoint),
        "exp": int(issued_at.timestamp()) + 12 * 60 * 60,
        "sub": subject,
    }
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(claims, separators=(',', ':')).encode('utf-8'))}"
    )
    der_signature = private_obj.sign(
        signing_input.encode("ascii"), ec.ECDSA(hashes.SHA256())
    )
    r_value, s_value = decode_dss_signature(der_signature)
    raw_signature = r_value.to_bytes(32, "big") + s_value.to_bytes(32, "big")
    token = f"{signing_input}.{_b64url_encode(raw_signature)}"
    return f"vapid t={token}, k={public_key}"


def _hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def _hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    return HKDFExpand(
        algorithm=hashes.SHA256(), length=length, info=info
    ).derive(prk)


def encrypt_web_push_payload(
    payload: bytes,
    *,
    p256dh: str,
    auth: str,
    salt: bytes | None = None,
    ephemeral_private_key: ec.EllipticCurvePrivateKey | None = None,
) -> bytes:
    """Encrypt a payload using RFC 8291 ``aes128gcm`` content encoding."""
    if len(payload) > _MAX_PAYLOAD_BYTES:
        raise PushValidationError("Push payload is too large.")
    user_agent_public_bytes = _validate_p256dh(p256dh)
    auth_secret = _validate_auth_secret(auth)
    user_agent_public = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), user_agent_public_bytes
    )
    ephemeral_private = ephemeral_private_key or ec.generate_private_key(
        ec.SECP256R1()
    )
    application_public_bytes = ephemeral_private.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    ecdh_secret = ephemeral_private.exchange(ec.ECDH(), user_agent_public)
    prk_key = _hkdf_extract(auth_secret, ecdh_secret)
    key_info = (
        b"WebPush: info\x00"
        + user_agent_public_bytes
        + application_public_bytes
    )
    ikm = _hkdf_expand(prk_key, key_info, 32)
    record_salt = salt or os.urandom(16)
    if len(record_salt) != 16:
        raise PushValidationError("Push encryption salt is invalid.")
    prk = _hkdf_extract(record_salt, ikm)
    cek = _hkdf_expand(prk, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf_expand(prk, b"Content-Encoding: nonce\x00", 12)
    record = payload + b"\x02"
    ciphertext = AESGCM(cek).encrypt(nonce, record, None)
    header = (
        record_salt
        + struct.pack(">I", _RECORD_SIZE)
        + bytes([len(application_public_bytes)])
        + application_public_bytes
    )
    return header + ciphertext


def _safe_subscription(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "label": row.get("label") or "Phone notifications",
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "last_success_at": row.get("last_success_at"),
        "last_failure_at": row.get("last_failure_at"),
        "failure_count": int(row.get("failure_count") or 0),
    }


class PushSubscriptionRepository:
    """SQLite storage for browser push subscriptions linked to device sessions."""

    def __init__(self, database: Any) -> None:
        self.database = database

    def upsert(
        self,
        *,
        device_id: str,
        endpoint: str,
        p256dh: str,
        auth: str,
        expiration_time: int | None,
        label: str,
        now_iso: str | None = None,
    ) -> dict[str, Any]:
        timestamp = now_iso or utc_now_iso()
        subscription_id = str(uuid4())
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO push_subscriptions (
                        id, device_id, label, endpoint, p256dh, auth_secret,
                        expiration_time, created_at, updated_at, last_success_at,
                        last_failure_at, failure_count
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, 0)
                    ON CONFLICT(endpoint) DO UPDATE SET
                        device_id = excluded.device_id,
                        label = excluded.label,
                        p256dh = excluded.p256dh,
                        auth_secret = excluded.auth_secret,
                        expiration_time = excluded.expiration_time,
                        updated_at = excluded.updated_at,
                        last_failure_at = NULL,
                        failure_count = 0
                    """,
                    (
                        subscription_id,
                        device_id,
                        label,
                        endpoint,
                        p256dh,
                        auth,
                        expiration_time,
                        timestamp,
                        timestamp,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM push_subscriptions WHERE endpoint = ?",
                    (endpoint,),
                ).fetchone()
        return dict(row) if row is not None else {}

    def get(self, subscription_id: str, *, device_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM push_subscriptions
                WHERE id = ? AND device_id = ?
                """,
                (subscription_id, device_id),
            ).fetchone()
        return dict(row) if row is not None else None

    def list_for_device(self, device_id: str) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM push_subscriptions
                WHERE device_id = ?
                ORDER BY created_at DESC, rowid DESC
                """,
                (device_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def count_for_device(self, device_id: str) -> int:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM push_subscriptions WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        return int(row["count"]) if row is not None else 0

    def list_active(self, *, now_ms: int | None = None) -> list[dict[str, Any]]:
        current_ms = now_ms if now_ms is not None else int(_utc_now().timestamp() * 1000)
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM push_subscriptions
                WHERE expiration_time IS NULL OR expiration_time > ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (current_ms,),
            ).fetchall()
        return [dict(row) for row in rows]

    def has_active(self, *, now_ms: int | None = None) -> bool:
        current_ms = now_ms if now_ms is not None else int(_utc_now().timestamp() * 1000)
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT 1 AS present FROM push_subscriptions
                WHERE expiration_time IS NULL OR expiration_time > ?
                LIMIT 1
                """,
                (current_ms,),
            ).fetchone()
        return row is not None

    def delete_for_device(self, device_id: str) -> int:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM push_subscriptions WHERE device_id = ?",
                    (device_id,),
                )
        return int(cursor.rowcount or 0)

    def delete_for_devices(self, device_ids: list[str]) -> int:
        if not device_ids:
            return 0
        placeholders = ",".join("?" for _ in device_ids)
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    f"DELETE FROM push_subscriptions WHERE device_id IN ({placeholders})",
                    tuple(device_ids),
                )
        return int(cursor.rowcount or 0)

    def delete(self, subscription_id: str, *, device_id: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    DELETE FROM push_subscriptions
                    WHERE id = ? AND device_id = ?
                    """,
                    (subscription_id, device_id),
                )
        return bool(cursor.rowcount)

    def delete_by_id(self, subscription_id: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM push_subscriptions WHERE id = ?",
                    (subscription_id,),
                )
        return bool(cursor.rowcount)

    def mark_success(self, subscription_id: str, *, now_iso: str) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE push_subscriptions
                    SET last_success_at = ?, last_failure_at = NULL,
                        failure_count = 0, updated_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, now_iso, subscription_id),
                )

    def mark_failure(self, subscription_id: str, *, now_iso: str) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE push_subscriptions
                    SET last_failure_at = ?, failure_count = failure_count + 1,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, now_iso, subscription_id),
                )


class WebPushChannel:
    """Send encrypted Web Push notifications to registered browser subscriptions."""

    def __init__(
        self,
        *,
        public_key: str | None,
        private_key: str | None,
        subject: str = "mailto:athena@example.invalid",
        repository: PushSubscriptionRepository,
        ttl_seconds: int = 86400,
        timeout_seconds: float = 10.0,
        max_attempts: int = 2,
        test_cooldown_seconds: int = 10,
        max_subscriptions_per_device: int = 5,
        transport: httpx.BaseTransport | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._public_key_raw = (public_key or "").strip()
        self._private_key_raw = (private_key or "").strip()
        self.subject = subject
        self.repository = repository
        self.ttl_seconds = max(1, min(int(ttl_seconds), 24 * 28 * 3600))
        self.timeout_seconds = max(0.1, float(timeout_seconds))
        self.max_attempts = max(1, min(int(max_attempts), 5))
        self.test_cooldown_seconds = max(0, int(test_cooldown_seconds))
        self.max_subscriptions_per_device = max(
            1, int(max_subscriptions_per_device)
        )
        self.transport = transport
        self._now_fn = now_fn
        self._config_ok = False
        self._config_error: str | None = None
        self._normalized_public: str | None = None
        self._normalized_private: str | None = None
        if self._public_key_raw or self._private_key_raw:
            try:
                public_bytes, _ = validate_vapid_key_pair(
                    self._public_key_raw, self._private_key_raw
                )
                validate_vapid_subject(self.subject)
                self._normalized_public = _b64url_encode(public_bytes)
                self._normalized_private = _b64url_encode(
                    _b64url_decode(
                        self._private_key_raw,
                        field="VAPID private key",
                        max_chars=128,
                    )
                )
                self._config_ok = True
            except PushValidationError as exc:
                self._config_error = str(exc)
        else:
            self._config_error = "Web Push VAPID keys are not configured."
        self._last_test_at: dict[str, float] = {}

    def _now(self) -> datetime:
        if self._now_fn is not None:
            return self._now_fn().astimezone(timezone.utc)
        return _utc_now()

    @property
    def enabled(self) -> bool:
        return self._config_ok

    @property
    def config_error(self) -> str | None:
        return self._config_error

    @property
    def public_key(self) -> str | None:
        return self._normalized_public if self._config_ok else None

    def has_active_subscriptions(self) -> bool:
        return self.repository.has_active()

    def status(self, device_id: str) -> dict[str, Any]:
        return {
            "configured": self.enabled,
            "public_key": self.public_key,
            "subscriptions": [
                _safe_subscription(row)
                for row in self.repository.list_for_device(device_id)
            ],
            "max_subscriptions": self.max_subscriptions_per_device,
        }

    def register(
        self,
        device_id: str,
        *,
        endpoint: str,
        p256dh: str,
        auth: str,
        expiration_time: int | None = None,
        label: str | None = None,
    ) -> dict[str, Any]:
        if not self.enabled:
            raise PushValidationError(
                "Phone notifications are not configured on the server."
            )
        clean = validate_push_subscription(
            endpoint=endpoint,
            p256dh=p256dh,
            auth=auth,
            expiration_time=expiration_time,
            label=label,
        )
        existing = None
        with self.repository.database.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM push_subscriptions WHERE endpoint = ?",
                (clean["endpoint"],),
            ).fetchone()
        creating_new = existing is None or existing["device_id"] != device_id
        if (
            creating_new
            and self.repository.count_for_device(device_id)
            >= self.max_subscriptions_per_device
        ):
            raise PushSubscriptionLimitError(
                "This device has reached the maximum number of push subscriptions."
            )
        row = self.repository.upsert(
            device_id=device_id,
            endpoint=clean["endpoint"],
            p256dh=clean["p256dh"],
            auth=clean["auth"],
            expiration_time=clean["expiration_time"],
            label=clean["label"],
        )
        logger.info(
            "web_push_subscription_registered",
            extra={"fields": {"subscription_id": row.get("id")}},
        )
        return _safe_subscription(row)

    def unregister(self, device_id: str, subscription_id: str) -> bool:
        removed = self.repository.delete(subscription_id, device_id=device_id)
        if removed:
            logger.info(
                "web_push_subscription_removed",
                extra={"fields": {"subscription_id": subscription_id}},
            )
        return removed

    def delete_for_device(self, device_id: str) -> int:
        return self.repository.delete_for_device(device_id)

    def delete_for_devices(self, device_ids: list[str]) -> int:
        return self.repository.delete_for_devices(device_ids)

    def _build_payload(
        self, row: dict[str, Any], *, include_details: bool
    ) -> dict[str, Any]:
        target = row.get("action_target") or "today"
        if include_details:
            title = " ".join(str(row.get("title") or "ATHENA").split())[:160]
            body = " ".join(str(row.get("body") or "").split())[:600]
        else:
            title = "ATHENA"
            body = "You have a new ATHENA notification."
        return {
            "title": title,
            "body": body,
            "tag": f"athena-{row.get('id') or 'notification'}",
            "kind": str(row.get("kind") or "system")[:40],
            "notification_id": str(row.get("id") or ""),
            "target": str(target)[:40],
            "priority": str(row.get("priority") or "normal")[:20],
        }

    def _build_digest_payload(
        self, rows: list[dict[str, Any]], *, include_details: bool
    ) -> dict[str, Any]:
        count = len(rows)
        if include_details:
            titles = [
                " ".join(str(row.get("title") or "Notification").split())[:80]
                for row in rows[:5]
            ]
            body = "; ".join(titles)
            if count > len(titles):
                body += f"; +{count - len(titles)} more"
            title = f"ATHENA daily digest ({count})"
        else:
            title = "ATHENA daily digest"
            body = (
                f"{count} new notification{'' if count == 1 else 's'} "
                "waiting in ATHENA."
            )
        return {
            "title": title,
            "body": body[:600],
            "tag": "athena-daily-digest",
            "kind": "digest",
            "notification_id": "",
            "target": "today",
            "priority": "low",
        }

    def _send_payload(
        self,
        subscription: dict[str, Any],
        payload: dict[str, Any],
        *,
        urgency: str = "normal",
        ttl: int | None = None,
    ) -> str:
        """Return 'delivered', 'expired' or 'failed' for one subscription."""
        if not self.enabled:
            return "failed"
        endpoint = str(subscription.get("endpoint") or "")
        try:
            body = encrypt_web_push_payload(
                json.dumps(payload, separators=(",", ":")).encode("utf-8"),
                p256dh=str(subscription.get("p256dh") or ""),
                auth=str(subscription.get("auth_secret") or ""),
            )
            authorization = build_vapid_authorization(
                endpoint=endpoint,
                public_key=self._normalized_public or "",
                private_key=self._normalized_private or "",
                subject=self.subject,
                now=self._now(),
            )
        except Exception as exc:
            logger.error(
                "web_push_payload_build_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return "failed"
        headers = {
            "Authorization": authorization,
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(ttl if ttl is not None else self.ttl_seconds),
            "Urgency": urgency if urgency in {"very-low", "low", "normal", "high"} else "normal",
        }
        for attempt in range(self.max_attempts):
            try:
                with httpx.Client(
                    timeout=self.timeout_seconds,
                    transport=self.transport,
                ) as client:
                    response = client.post(endpoint, content=body, headers=headers)
            except Exception as exc:
                logger.error(
                    "web_push_delivery_failed",
                    extra={
                        "fields": {
                            "error_type": type(exc).__name__,
                            "attempt": attempt + 1,
                        }
                    },
                )
                continue
            if 200 <= response.status_code < 300:
                return "delivered"
            if response.status_code in {404, 410}:
                return "expired"
            logger.error(
                "web_push_delivery_failed",
                extra={
                    "fields": {
                        "status_code": response.status_code,
                        "attempt": attempt + 1,
                    }
                },
            )
            if response.status_code == 429 or response.status_code >= 500:
                continue
            return "failed"
        return "failed"

    def _deliver_payload(
        self,
        subscriptions: list[dict[str, Any]],
        payload: dict[str, Any],
        *,
        urgency: str = "normal",
    ) -> dict[str, int]:
        result = {"delivered": 0, "failed": 0, "removed": 0}
        now_iso = self._now().isoformat()
        for subscription in subscriptions:
            state = self._send_payload(subscription, payload, urgency=urgency)
            subscription_id = str(subscription.get("id") or "")
            if state == "delivered":
                self.repository.mark_success(subscription_id, now_iso=now_iso)
                result["delivered"] += 1
            elif state == "expired":
                self.repository.delete_by_id(subscription_id)
                result["removed"] += 1
            else:
                self.repository.mark_failure(subscription_id, now_iso=now_iso)
                result["failed"] += 1
        return result

    def send_notification(
        self, row: dict[str, Any], *, include_details: bool
    ) -> dict[str, int]:
        if not self.enabled:
            return {"delivered": 0, "failed": 0, "removed": 0}
        subscriptions = self.repository.list_active(
            now_ms=int(self._now().timestamp() * 1000)
        )
        if not subscriptions:
            return {"delivered": 0, "failed": 0, "removed": 0}
        payload = self._build_payload(row, include_details=include_details)
        urgency = "high" if str(row.get("priority")) == "urgent" else "normal"
        return self._deliver_payload(subscriptions, payload, urgency=urgency)

    def send_digest(
        self, rows: list[dict[str, Any]], *, include_details: bool
    ) -> dict[str, int]:
        if not self.enabled or not rows:
            return {"delivered": 0, "failed": 0, "removed": 0}
        subscriptions = self.repository.list_active(
            now_ms=int(self._now().timestamp() * 1000)
        )
        if not subscriptions:
            return {"delivered": 0, "failed": 0, "removed": 0}
        payload = self._build_digest_payload(rows, include_details=include_details)
        return self._deliver_payload(subscriptions, payload, urgency="low")

    def send_test(self, device_id: str) -> dict[str, Any]:
        if not self.enabled:
            return {
                "configured": False,
                "subscriptions": 0,
                "delivered": 0,
                "failed": 0,
                "removed": 0,
            }
        subscriptions = self.repository.list_for_device(device_id)
        if not subscriptions:
            return {
                "configured": True,
                "subscriptions": 0,
                "delivered": 0,
                "failed": 0,
                "removed": 0,
            }
        now_monotonic = time.monotonic()
        last = self._last_test_at.get(device_id)
        if (
            self.test_cooldown_seconds > 0
            and last is not None
            and now_monotonic - last < self.test_cooldown_seconds
        ):
            retry_after = max(
                1, int(self.test_cooldown_seconds - (now_monotonic - last)) + 1
            )
            return {
                "configured": True,
                "subscriptions": len(subscriptions),
                "delivered": 0,
                "failed": 0,
                "removed": 0,
                "rate_limited": True,
                "retry_after": retry_after,
            }
        self._last_test_at[device_id] = now_monotonic
        payload = {
            "title": "ATHENA test notification",
            "body": "Phone notifications are working on this device.",
            "tag": "athena-test-notification",
            "kind": "test",
            "notification_id": "",
            "target": "settings",
            "priority": "normal",
        }
        result = self._deliver_payload(subscriptions, payload)
        return {
            "configured": True,
            "subscriptions": len(subscriptions),
            "rate_limited": False,
            **result,
        }
