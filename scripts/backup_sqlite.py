#!/usr/bin/env python3
"""Create a verified SQLite backup for ATHENA."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.backups import BackupError, create_backup


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a verified ATHENA SQLite backup.")
    parser.add_argument(
        "--database",
        type=Path,
        default=Path("data/athena.db"),
        help="Path to the live SQLite database.",
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=Path("backups"),
        help="Directory for backups (must differ from the database directory).",
    )
    parser.add_argument(
        "--keep",
        type=int,
        default=14,
        help="Number of newest backups to keep.",
    )
    parser.add_argument(
        "--min-free-bytes",
        type=int,
        default=256 * 1024 * 1024,
        help="Minimum free space to preserve on the backup filesystem.",
    )
    args = parser.parse_args(argv)
    try:
        path = create_backup(
            args.database,
            args.backup_dir,
            keep=args.keep,
            min_free_bytes=args.min_free_bytes,
        )
    except BackupError as exc:
        print(f"Backup failed: {exc.code}", file=sys.stderr)
        return 1
    print(f"Backup created: {path.name} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
