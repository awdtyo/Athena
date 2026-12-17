#!/usr/bin/env python3
"""Generate an ATHENA single-user password hash for .env."""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.passwords import hash_password  # noqa: E402


def main() -> int:
    first = getpass.getpass("New ATHENA password: ")
    if not first:
        print("Password must not be empty.", file=sys.stderr)
        return 2
    second = getpass.getpass("Confirm password: ")
    if first != second:
        print("Passwords do not match.", file=sys.stderr)
        return 2
    print(hash_password(first))
    print(
        "Set this value as ATHENA_AUTH_PASSWORD_HASH in .env and do not commit .env.",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
