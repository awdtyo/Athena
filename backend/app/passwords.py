"""Password hashing helpers using stdlib scrypt."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SALT_BYTES = 16


def _b64encode(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.b64decode(value.encode("ascii"), validate=True)


def hash_password(password: str) -> str:
    """Return a scrypt hash string for a non-empty password."""
    if not isinstance(password, str) or not password:
        raise ValueError("Password must not be empty.")
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return (
        f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}$"
        f"{_b64encode(salt)}${_b64encode(digest)}"
    )


def parse_password_hash(encoded: str) -> tuple[int, int, int, bytes, bytes] | None:
    """Parse and validate the stored scrypt hash format."""
    if not isinstance(encoded, str):
        return None
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = _b64decode(parts[4])
        digest = _b64decode(parts[5])
    except (ValueError, TypeError):
        return None
    if n < 2 or n & (n - 1) != 0 or n > 2**17:
        return None
    if r < 1 or r > 32 or p < 1 or p > 16:
        return None
    if len(salt) < 8 or len(salt) > 64 or len(digest) != SCRYPT_DKLEN:
        return None
    return n, r, p, salt, digest


def validate_password_hash(encoded: str) -> bool:
    """Return True when the encoded value is a supported scrypt hash."""
    return parse_password_hash(encoded) is not None


def verify_password(password: str, encoded: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    if not isinstance(password, str) or not password:
        return False
    parsed = parse_password_hash(encoded)
    if parsed is None:
        return False
    n, r, p, salt, expected = parsed
    try:
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)
