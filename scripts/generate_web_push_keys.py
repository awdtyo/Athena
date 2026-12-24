#!/usr/bin/env python3
"""Generate a VAPID key pair for Athena phone notifications.

Copy the two output lines into the backend's gitignored .env file. Treat the
private key like a password: never commit it, paste it into chat, or put it in
a VITE_ variable.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.web_push import generate_vapid_keys  # noqa: E402


def main() -> int:
    public_key, private_key = generate_vapid_keys()
    print(
        "Add these lines to the backend .env file on your server:",
        file=sys.stderr,
    )
    print(f"ATHENA_WEB_PUSH_VAPID_PUBLIC_KEY={public_key}")
    print(f"ATHENA_WEB_PUSH_VAPID_PRIVATE_KEY={private_key}")
    print(
        "Set ATHENA_WEB_PUSH_VAPID_SUBJECT=mailto:you@example.com as well.",
        file=sys.stderr,
    )
    print(
        "Never commit .env, paste the private key into chat, or put it in VITE_ variables.",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
