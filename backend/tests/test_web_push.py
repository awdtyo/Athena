"""Web Push backend tests: VAPID, RFC 8291 encryption, APIs and delivery."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import (
    decode_dss_signature,
    encode_dss_signature,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.db import Database
from backend.app.main import create_app
from backend.app.notifications import NotificationRepository, NotificationService
from backend.app.web_push import (
    PushSubscriptionRepository,
    PushValidationError,
    WebPushChannel,
    build_vapid_authorization,
    encrypt_web_push_payload,
    generate_vapid_keys,
    validate_push_subscription,
    validate_vapid_key_pair,
)
from backend.tests.helpers import MockProvider, login, make_settings


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _user_agent_keys() -> tuple[ec.EllipticCurvePrivateKey, str, bytes]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_bytes = private_key.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    auth = b"0123456789abcdef"
    return private_key, _b64url(public_bytes), auth


def _valid_subscription(
    *, endpoint: str = "https://fcm.googleapis.com/fcm/send/synthetic-endpoint-token"
) -> dict[str, Any]:
    _, p256dh, auth = _user_agent_keys()
    return {
        "endpoint": endpoint,
        "expiration_time": None,
        "keys": {"p256dh": p256dh, "auth": _b64url(auth)},
        "label": "Synthetic phone",
    }


def _decrypt_web_push_body(
    body: bytes,
    *,
    user_agent_private: ec.EllipticCurvePrivateKey,
    auth_secret: bytes,
) -> bytes:
    salt = body[:16]
    record_size = struct.unpack(">I", body[16:20])[0]
    assert record_size == 4096
    key_id_length = body[20]
    application_public_bytes = body[21 : 21 + key_id_length]
    ciphertext = body[21 + key_id_length :]
    application_public = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), application_public_bytes
    )
    user_agent_public_bytes = user_agent_private.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    shared_secret = user_agent_private.exchange(ec.ECDH(), application_public)
    prk_key = hmac.new(auth_secret, shared_secret, hashlib.sha256).digest()
    key_info = (
        b"WebPush: info\x00"
        + user_agent_public_bytes
        + application_public_bytes
    )
    ikm = HKDFExpand(
        algorithm=hashes.SHA256(), length=32, info=key_info
    ).derive(prk_key)
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    cek = HKDFExpand(
        algorithm=hashes.SHA256(),
        length=16,
        info=b"Content-Encoding: aes128gcm\x00",
    ).derive(prk)
    nonce = HKDFExpand(
        algorithm=hashes.SHA256(),
        length=12,
        info=b"Content-Encoding: nonce\x00",
    ).derive(prk)
    plaintext = AESGCM(cek).decrypt(nonce, ciphertext, None)
    assert plaintext[-1] == 2
    return plaintext[:-1]


def _service(
    tmp_path: Path,
    *,
    transport: httpx.BaseTransport | None = None,
    now_fn=None,
    **overrides: Any,
) -> tuple[NotificationService, WebPushChannel, PushSubscriptionRepository]:
    database = Database(tmp_path / "push.db")
    database.initialize()
    settings = make_settings(
        tmp_path,
        timezone="UTC",
        scheduler_enabled=False,
        **overrides,
    )
    public_key, private_key = generate_vapid_keys()
    repository = PushSubscriptionRepository(database)
    channel = WebPushChannel(
        public_key=public_key,
        private_key=private_key,
        subject="mailto:athena@example.test",
        repository=repository,
        transport=transport,
        now_fn=now_fn,
        max_attempts=2,
        test_cooldown_seconds=60,
    )
    service = NotificationService(
        settings=settings,
        repository=NotificationRepository(database),
        web_push=channel,
        now_fn=now_fn,
    )
    return service, channel, repository


def test_vapid_key_generation_and_authorization_jwt() -> None:
    public_key, private_key = generate_vapid_keys()
    public_bytes, private_obj = validate_vapid_key_pair(public_key, private_key)
    assert len(public_bytes) == 65
    assert len(private_key) == 43

    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    endpoint = "https://fcm.googleapis.com/fcm/send/synthetic-endpoint-token"
    authorization = build_vapid_authorization(
        endpoint=endpoint,
        public_key=public_key,
        private_key=private_key,
        subject="mailto:athena@example.test",
        now=now,
    )
    assert authorization.startswith("vapid t=")
    assert f", k={public_key}" in authorization
    token = authorization.split("t=", 1)[1].split(", k=", 1)[0]
    header_part, claims_part, signature_part = token.split(".")
    header = json.loads(_b64url_decode(header_part))
    claims = json.loads(_b64url_decode(claims_part))
    assert header == {"typ": "JWT", "alg": "ES256"}
    assert claims["aud"] == "https://fcm.googleapis.com"
    assert claims["sub"] == "mailto:athena@example.test"
    assert claims["exp"] == int(now.timestamp()) + 12 * 60 * 60
    raw_signature = _b64url_decode(signature_part)
    assert len(raw_signature) == 64
    r_value = int.from_bytes(raw_signature[:32], "big")
    s_value = int.from_bytes(raw_signature[32:], "big")
    private_obj.public_key().verify(
        encode_dss_signature(r_value, s_value),
        f"{header_part}.{claims_part}".encode("ascii"),
        ec.ECDSA(hashes.SHA256()),
    )

    with pytest.raises(PushValidationError):
        build_vapid_authorization(
            endpoint=endpoint,
            public_key=public_key,
            private_key=generate_vapid_keys()[1],
            subject="mailto:athena@example.test",
            now=now,
        )


def test_rfc8291_payload_encryption_round_trips() -> None:
    user_agent_private, p256dh, auth = _user_agent_keys()
    payload = json.dumps(
        {"title": "ATHENA", "body": "Synthetic push payload"}
    ).encode("utf-8")
    ephemeral = ec.generate_private_key(ec.SECP256R1())
    salt = b"fixed-salt-12345"
    body = encrypt_web_push_payload(
        payload,
        p256dh=p256dh,
        auth=_b64url(auth),
        salt=salt,
        ephemeral_private_key=ephemeral,
    )
    assert body[:16] == salt
    decrypted = _decrypt_web_push_body(
        body, user_agent_private=user_agent_private, auth_secret=auth
    )
    assert decrypted == payload

    with pytest.raises(PushValidationError):
        encrypt_web_push_payload(
            b"x" * 3053,
            p256dh=p256dh,
            auth=_b64url(auth),
        )


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/token",
        "https://localhost/fcm/send/token",
        "https://127.0.0.1/fcm/send/token",
        "https://192.168.1.5/fcm/send/token",
        "https://evil.example/fcm/send/token",
        "https://fcm.googleapis.com:8443/fcm/send/token",
        "https://user:pass@fcm.googleapis.com/fcm/send/token",
        "https://fcm.googleapis.com/fcm/send/token#fragment",
        "https://fcm.googleapis.com/",
    ],
)
def test_subscription_endpoint_validation_rejects_unsafe_urls(endpoint: str) -> None:
    payload = _valid_subscription(endpoint=endpoint)
    with pytest.raises(PushValidationError):
        validate_push_subscription(
            endpoint=payload["endpoint"],
            p256dh=payload["keys"]["p256dh"],
            auth=payload["keys"]["auth"],
        )


def test_subscription_validation_accepts_known_push_services() -> None:
    for endpoint in (
        "https://fcm.googleapis.com/fcm/send/synthetic-token",
        "https://updates.push.services.mozilla.com/wpush/v2/synthetic-token",
        "https://web.push.apple.com/synthetic-token",
        "https://wns2-synthetic.notify.windows.com/w/?token=synthetic",
    ):
        payload = _valid_subscription(endpoint=endpoint)
        result = validate_push_subscription(
            endpoint=payload["endpoint"],
            p256dh=payload["keys"]["p256dh"],
            auth=payload["keys"]["auth"],
            expiration_time=1234567890,
            label="  My   phone  ",
        )
        assert result["endpoint"] == endpoint
        assert result["label"] == "My phone"

    for bad_keys in (
        {"p256dh": "not-a-key", "auth": "not-a-key"},
        {
            "p256dh": _valid_subscription()["keys"]["p256dh"],
            "auth": "not-a-key",
        },
    ):
        with pytest.raises(PushValidationError):
            validate_push_subscription(
                endpoint="https://fcm.googleapis.com/fcm/send/synthetic-token",
                p256dh=bad_keys["p256dh"],
                auth=bad_keys["auth"],
            )


def test_push_delivery_sends_generic_payload_and_reports_success(tmp_path: Path) -> None:
    user_agent_private, p256dh, auth = _user_agent_keys()
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201)

    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    service, channel, repository = _service(
        tmp_path, transport=httpx.MockTransport(handler), now_fn=lambda: now
    )
    device_id = "device-synthetic-1"
    registered = channel.register(
        device_id,
        endpoint="https://fcm.googleapis.com/fcm/send/synthetic-endpoint-token",
        p256dh=p256dh,
        auth=_b64url(auth),
        label="Phone",
    )
    assert "endpoint" not in registered
    assert "p256dh" not in registered
    assert "auth" not in registered

    row, _ = service.notify(
        kind="reminder",
        title="Private reminder title",
        body="Private reminder body",
        priority="normal",
        action_target="tasks",
    )
    result = service.run_due(now=now)
    assert result["delivered"] == 1
    assert result["push_delivered"] == 1
    assert result["push_failed"] == 0
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert request.headers["content-encoding"] == "aes128gcm"
    assert request.headers["ttl"] == "86400"
    assert request.headers["urgency"] == "normal"
    assert request.headers["authorization"].startswith("vapid t=")
    body = _decrypt_web_push_body(
        request.content, user_agent_private=user_agent_private, auth_secret=auth
    )
    payload = json.loads(body)
    assert payload["title"] == "ATHENA"
    assert payload["body"] == "You have a new ATHENA notification."
    assert payload["target"] == "tasks"
    assert "Private" not in body.decode("utf-8")
    assert repository.list_for_device(device_id)[0]["last_success_at"] is not None
    assert service.list_notifications()[0][0]["channel_state"] == "delivered"
    assert row["id"]


def test_push_details_setting_includes_title_and_body(tmp_path: Path) -> None:
    user_agent_private, p256dh, auth = _user_agent_keys()
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(202)

    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    service, channel, _ = _service(
        tmp_path,
        transport=httpx.MockTransport(handler),
        now_fn=lambda: now,
        notify_include_details=True,
    )
    channel.register(
        "device-details",
        endpoint="https://fcm.googleapis.com/fcm/send/synthetic-details-token",
        p256dh=p256dh,
        auth=_b64url(auth),
    )
    service.notify(
        kind="briefing",
        title="Visible title",
        body="Visible body",
        priority="normal",
    )
    result = service.run_due(now=now)
    assert result["push_delivered"] == 1
    body = _decrypt_web_push_body(
        captured[0].content,
        user_agent_private=user_agent_private,
        auth_secret=auth,
    )
    payload = json.loads(body)
    assert payload["title"] == "Visible title"
    assert payload["body"] == "Visible body"


def test_expired_subscription_is_removed_and_failure_is_bounded(tmp_path: Path) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if "gone" in str(request.url):
            return httpx.Response(410)
        return httpx.Response(503)

    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    service, channel, repository = _service(
        tmp_path, transport=httpx.MockTransport(handler), now_fn=lambda: now
    )
    _, p256dh, auth = _user_agent_keys()
    channel.register(
        "device-gone",
        endpoint="https://fcm.googleapis.com/fcm/send/synthetic-gone-token",
        p256dh=p256dh,
        auth=_b64url(auth),
    )
    row, _ = service.notify(kind="system", title="Expired target")
    result = service.run_due(now=now)
    assert result["failed"] == 1
    assert result["push_removed"] == 1
    assert result["push_failed"] == 0
    assert len(requests) == 1
    assert repository.list_for_device("device-gone") == []
    assert service.list_notifications()[0][0]["channel_state"] == "failed"
    assert row["id"]

    failing_dir = tmp_path / "failing"
    failing_dir.mkdir()
    fail_requests: list[httpx.Request] = []

    def failing_handler(request: httpx.Request) -> httpx.Response:
        fail_requests.append(request)
        return httpx.Response(503)

    fail_service, fail_channel, fail_repo = _service(
        failing_dir,
        transport=httpx.MockTransport(failing_handler),
        now_fn=lambda: now,
    )
    fail_channel.register(
        "device-fail",
        endpoint="https://fcm.googleapis.com/fcm/send/synthetic-fail-token",
        p256dh=p256dh,
        auth=_b64url(auth),
    )
    fail_service.notify(kind="system", title="Will fail")
    outcome = fail_service.run_due(now=now)
    assert outcome["failed"] == 1
    assert outcome["push_failed"] == 1
    assert len(fail_requests) == 2
    stored = fail_repo.list_for_device("device-fail")[0]
    assert stored["failure_count"] == 1


def test_low_priority_push_digest_and_expired_subscription_filter(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(201)

    now = {"value": datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)}
    service, channel, repository = _service(
        tmp_path,
        transport=httpx.MockTransport(handler),
        now_fn=lambda: now["value"],
    )
    _, p256dh, auth = _user_agent_keys()
    channel.register(
        "device-digest",
        endpoint="https://fcm.googleapis.com/fcm/send/synthetic-digest-token",
        p256dh=p256dh,
        auth=_b64url(auth),
    )
    channel.register(
        "device-expired",
        endpoint="https://fcm.googleapis.com/fcm/send/synthetic-expired-token",
        p256dh=p256dh,
        auth=_b64url(auth),
        expiration_time=1000,
    )
    service.notify(kind="system", title="Low one", priority="low")
    service.notify(kind="system", title="Low two", priority="low")
    assert service.run_due(now=now["value"])["delivered"] == 0
    next_day = datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)
    result = service.run_due(now=next_day)
    assert result["delivered"] == 2
    assert result["digests"] == 1
    assert result["push_delivered"] == 1
    assert len(captured) == 1
    body = _decrypt_web_push_body(
        captured[0].content, user_agent_private=_, auth_secret=auth
    )
    payload = json.loads(body)
    assert payload["title"] == "ATHENA daily digest"
    assert "2 new notifications" in payload["body"]
    assert len(repository.list_for_device("device-expired")) == 1


def test_push_repository_has_active_ignores_expired_subscriptions(tmp_path: Path) -> None:
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    _, channel, repository = _service(tmp_path, now_fn=lambda: now)
    _, p256dh, auth = _user_agent_keys()
    channel.register(
        "device-expired",
        endpoint="https://fcm.googleapis.com/fcm/send/synthetic-expired-only",
        p256dh=p256dh,
        auth=_b64url(auth),
        expiration_time=int(now.timestamp() * 1000) - 1,
    )
    assert repository.list_active() == []
    assert repository.has_active() is False

    channel.register(
        "device-active",
        endpoint="https://fcm.googleapis.com/fcm/send/synthetic-active-only",
        p256dh=p256dh,
        auth=_b64url(auth),
    )
    assert repository.has_active() is True


def test_push_api_register_test_remove_and_logout_cleanup(tmp_path: Path, caplog) -> None:
    public_key, private_key = generate_vapid_keys()
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(201)

    settings = make_settings(
        tmp_path,
        scheduler_enabled=False,
        web_push_vapid_public_key=public_key,
        web_push_vapid_private_key=SecretStr(private_key),
        web_push_vapid_subject="mailto:athena@example.test",
        web_push_test_cooldown_seconds=60,
        web_push_max_subscriptions_per_device=1,
    )
    app = create_app(
        settings=settings,
        provider=MockProvider(),
        web_push_transport=httpx.MockTransport(handler),
    )
    caplog.set_level(logging.INFO, logger="athena")
    with TestClient(app) as client:
        assert client.get("/notifications/push").status_code == 401
        assert client.post("/notifications/push/test").status_code == 401
        assert login(client).status_code == 200

        status = client.get("/notifications/push")
        assert status.status_code == 200
        status_payload = status.json()
        assert status_payload["configured"] is True
        assert status_payload["public_key"] == public_key
        assert status_payload["subscriptions"] == []
        assert private_key not in status.text

        valid = _valid_subscription()
        bad = _valid_subscription()
        bad["endpoint"] = "http://127.0.0.1/fcm/send/token"
        invalid = client.post("/notifications/push/subscriptions", json=bad)
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "invalid_push_subscription"

        registered = client.post(
            "/notifications/push/subscriptions", json=valid
        )
        assert registered.status_code == 201
        assert "endpoint" not in registered.text
        assert valid["keys"]["p256dh"] not in registered.text
        assert valid["keys"]["auth"] not in registered.text
        subscription_id = registered.json()["subscription"]["id"]

        listed = client.get("/notifications/push")
        assert len(listed.json()["subscriptions"]) == 1
        assert valid["endpoint"] not in listed.text

        second = _valid_subscription(
            endpoint="https://fcm.googleapis.com/fcm/send/synthetic-second-token"
        )
        limited = client.post("/notifications/push/subscriptions", json=second)
        assert limited.status_code == 409
        assert limited.json()["error"]["code"] == "push_subscription_limit"

        tested = client.post("/notifications/push/test")
        assert tested.status_code == 200
        assert tested.json()["delivered"] == 1
        assert len(captured) == 1
        throttled = client.post("/notifications/push/test")
        assert throttled.status_code == 429
        assert throttled.json()["error"]["code"] == "push_test_rate_limited"
        assert int(throttled.headers["retry-after"]) >= 1

        assert client.delete("/notifications/push/subscriptions/missing").status_code == 404
        removed = client.delete(
            f"/notifications/push/subscriptions/{subscription_id}"
        )
        assert removed.status_code == 200
        assert removed.json()["removed"] is True
        assert client.get("/notifications/push").json()["subscriptions"] == []
        no_sub = client.post("/notifications/push/test")
        assert no_sub.status_code == 409
        assert no_sub.json()["error"]["code"] == "push_not_subscribed"

        # Re-register, then logout: the device's subscriptions are removed.
        assert (
            client.post("/notifications/push/subscriptions", json=valid).status_code
            == 201
        )
        assert client.post("/auth/logout").status_code == 200
        assert app.state.push_subscriptions.list_active() == []

    logs = " ".join(record.getMessage() for record in caplog.records)
    logs += " ".join(str(record.__dict__.get("fields", "")) for record in caplog.records)
    assert "synthetic-endpoint-token" not in logs
    assert valid["keys"]["p256dh"] not in logs
    assert valid["keys"]["auth"] not in logs
    assert private_key not in logs


def test_push_api_reports_unconfigured_and_device_revoke_cleanup(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, scheduler_enabled=False)
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        assert login(client).status_code == 200
        status = client.get("/notifications/push")
        assert status.status_code == 200
        assert status.json()["configured"] is False
        assert status.json()["public_key"] is None
        payload = _valid_subscription()
        register = client.post("/notifications/push/subscriptions", json=payload)
        assert register.status_code == 422
        test = client.post("/notifications/push/test")
        assert test.status_code == 503
        assert test.json()["error"]["code"] == "web_push_not_configured"

        # Configured app: revoking the current device removes its subscriptions.
        public_key, private_key = generate_vapid_keys()
        configured_settings = make_settings(
            tmp_path / "configured",
            scheduler_enabled=False,
            web_push_vapid_public_key=public_key,
            web_push_vapid_private_key=SecretStr(private_key),
        )
        configured_app = create_app(
            settings=configured_settings,
            provider=MockProvider(),
            web_push_transport=httpx.MockTransport(
                lambda request: httpx.Response(201)
            ),
        )
        with TestClient(configured_app) as revoke_client:
            assert login(revoke_client).status_code == 200
            assert (
                revoke_client.post(
                    "/notifications/push/subscriptions", json=payload
                ).status_code
                == 201
            )
            device_id = revoke_client.get("/auth/session").json()["device_id"]
            assert configured_app.state.push_subscriptions.list_active()
            revoked = revoke_client.delete(f"/auth/devices/{device_id}")
            assert revoked.status_code == 200
            assert revoked.json()["revoked"] is True
            assert configured_app.state.push_subscriptions.list_active() == []
