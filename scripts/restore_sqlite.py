#!/usr/bin/env python3
"""Verify and restore an ATHENA SQLite backup to a new location."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.backups import BackupError, restore_backup


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify an ATHENA SQLite backup and restore it to a new path."
    )
    parser.add_argument("--backup", type=Path, required=True, help="Backup .db file.")
    parser.add_argument(
        "--target",
        type=Path,
        required=True,
        help="New target .db path; must not already exist.",
    )
    args = parser.parse_args(argv)
    try:
        target = restore_backup(args.backup, args.target)
    except BackupError as exc:
        print(f"Restore failed: {exc.code}", file=sys.stderr)
        return 1
    print(f"Restore verified: {target.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
