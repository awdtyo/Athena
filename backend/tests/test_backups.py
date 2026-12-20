"""Phase 8 SQLite backup, restore, retention and CLI tests."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.app.backups import (
    BackupError,
    backup_status,
    create_backup,
    restore_backup,
)
from backend.app.db import Database
from backend.tests.helpers import REPO_ROOT


def _make_database(tmp_path: Path) -> Path:
    db_path = tmp_path / "data" / "athena.db"
    database = Database(db_path)
    database.initialize()
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (
                "conv-backup",
                "Synthetic backup conversation",
                "2026-12-20T00:00:00+00:00",
                "2026-12-20T00:00:00+00:00",
            ),
        )
        conn.commit()
    return db_path


def test_backup_creates_verified_file_checksum_and_private_permissions(tmp_path):
    db_path = _make_database(tmp_path)
    backup_dir = tmp_path / "backups"
    now = datetime(2026, 12, 20, 3, 30, tzinfo=timezone.utc)
    backup = create_backup(
        db_path, backup_dir, keep=3, min_free_bytes=0, now=now
    )
    assert backup.name == "athena-20261220T033000Z.db"
    assert backup.is_file()
    checksum_path = backup.with_name(backup.name + ".sha256")
    assert checksum_path.is_file()
    digest = hashlib.sha256(backup.read_bytes()).hexdigest()
    assert checksum_path.read_text(encoding="utf-8") == f"{digest}  {backup.name}\n"
    assert oct(backup.stat().st_mode & 0o777) == "0o600"
    assert oct(checksum_path.stat().st_mode & 0o777) == "0o600"
    assert oct(backup_dir.stat().st_mode & 0o777) == "0o700"

    conn = sqlite3.connect(backup)
    try:
        row = conn.execute(
            "SELECT title FROM conversations WHERE id = ?", ("conv-backup",)
        ).fetchone()
        assert row == ("Synthetic backup conversation",)
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_backup_retention_keeps_newest_and_removes_old_sidecars(tmp_path):
    db_path = _make_database(tmp_path)
    backup_dir = tmp_path / "backups"
    start = datetime(2026, 12, 1, 3, 30, tzinfo=timezone.utc)
    created: list[Path] = []
    for day in range(3):
        now = start + timedelta(days=day)
        backup = create_backup(
            db_path, backup_dir, keep=10, min_free_bytes=0, now=now
        )
        created.append(backup)
        timestamp = now.timestamp()
        os.utime(backup, (timestamp, timestamp))

    final = create_backup(
        db_path,
        backup_dir,
        keep=2,
        min_free_bytes=0,
        now=start + timedelta(days=3),
    )
    remaining = sorted(path.name for path in backup_dir.glob("athena-*.db"))
    assert len(remaining) == 2
    assert final.name in remaining
    assert created[0].name not in remaining
    sidecars = sorted(path.name for path in backup_dir.glob("athena-*.db.sha256"))
    assert len(sidecars) == 2
    assert all(name.removesuffix(".sha256") in remaining for name in sidecars)


def test_backup_refuses_live_directory_retention_and_insufficient_space(tmp_path):
    db_path = _make_database(tmp_path)
    with pytest.raises(BackupError) as exc:
        create_backup(db_path, db_path.parent, min_free_bytes=0)
    assert exc.value.code == "backup_directory_not_separate"

    with pytest.raises(BackupError) as exc:
        create_backup(db_path, tmp_path / "backups", keep=0, min_free_bytes=0)
    assert exc.value.code == "invalid_retention"

    with pytest.raises(BackupError) as exc:
        create_backup(
            db_path,
            tmp_path / "backups",
            keep=2,
            min_free_bytes=10**18,
        )
    assert exc.value.code == "insufficient_space"

    with pytest.raises(BackupError) as exc:
        create_backup(tmp_path / "missing.db", tmp_path / "backups")
    assert exc.value.code == "database_not_found"


def test_restore_verifies_checksum_and_restores_to_separate_new_location(tmp_path):
    db_path = _make_database(tmp_path)
    backup = create_backup(
        db_path, tmp_path / "backups", keep=2, min_free_bytes=0
    )
    target = tmp_path / "restored" / "athena.db"
    restored = restore_backup(backup, target)
    assert restored == target
    assert target.is_file()
    assert oct(target.stat().st_mode & 0o777) == "0o600"
    assert oct(target.parent.stat().st_mode & 0o777) == "0o700"
    conn = sqlite3.connect(target)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute(
            "SELECT title FROM conversations WHERE id = ?", ("conv-backup",)
        ).fetchone() == ("Synthetic backup conversation",)
    finally:
        conn.close()

    # Existing targets are never overwritten.
    with pytest.raises(BackupError) as exc:
        restore_backup(backup, target)
    assert exc.value.code == "restore_target_exists"

    # Tampered backup content is rejected before restore.
    backup.write_bytes(backup.read_bytes() + b"tampered")
    with pytest.raises(BackupError) as exc:
        restore_backup(backup, tmp_path / "restored-2" / "athena.db")
    assert exc.value.code == "checksum_mismatch"
    assert not (tmp_path / "restored-2" / "athena.db").exists()

    # Missing checksum sidecar is rejected.
    backup.with_name(backup.name + ".sha256").unlink()
    with pytest.raises(BackupError) as exc:
        restore_backup(backup, tmp_path / "restored-3" / "athena.db")
    assert exc.value.code == "checksum_missing"

    with pytest.raises(BackupError) as exc:
        restore_backup(tmp_path / "missing-backup.db", tmp_path / "restored-4" / "athena.db")
    assert exc.value.code == "backup_not_found"


def test_backup_status_reports_ok_missing_stale_and_unavailable(tmp_path):
    backup_dir = tmp_path / "backups"
    missing_dir = backup_status(backup_dir)
    assert missing_dir["status"] == "unavailable"
    assert missing_dir["reason"] == "backup_directory_missing"
    assert str(tmp_path) not in json.dumps(missing_dir)

    backup_dir.mkdir()
    empty = backup_status(backup_dir)
    assert empty["status"] == "missing"
    assert empty["reason"] == "no_backups"
    assert empty["count"] == 0

    db_path = _make_database(tmp_path)
    now = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    backup = create_backup(
        db_path, backup_dir, keep=2, min_free_bytes=0, now=now
    )
    timestamp = now.timestamp()
    os.utime(backup, (timestamp, timestamp))
    fresh = backup_status(backup_dir, stale_after_hours=48, now=now)
    assert fresh["status"] == "ok"
    assert fresh["count"] == 1
    assert fresh["latest"]["name"] == backup.name
    assert fresh["latest"]["checksum_present"] is True
    assert fresh["latest"]["age_seconds"] == 0
    assert str(tmp_path) not in json.dumps(fresh)

    stale = backup_status(
        backup_dir,
        stale_after_hours=1,
        now=now + timedelta(hours=3),
    )
    assert stale["status"] == "stale"
    assert stale["reason"] == "latest_backup_stale"


def test_backup_and_restore_scripts_work_with_separate_location(tmp_path):
    db_path = _make_database(tmp_path)
    backup_dir = tmp_path / "backups"
    backup_result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "backup_sqlite.py"),
            "--database",
            str(db_path),
            "--backup-dir",
            str(backup_dir),
            "--keep",
            "2",
            "--min-free-bytes",
            "0",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert backup_result.returncode == 0, backup_result.stderr
    backups = list(backup_dir.glob("athena-*.db"))
    assert len(backups) == 1
    assert "Backup created:" in backup_result.stdout

    restored_path = tmp_path / "restore-check" / "athena.db"
    restore_result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "restore_sqlite.py"),
            "--backup",
            str(backups[0]),
            "--target",
            str(restored_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert restore_result.returncode == 0, restore_result.stderr
    assert restored_path.is_file()
    assert "Restore verified:" in restore_result.stdout

    failed = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "backup_sqlite.py"),
            "--database",
            str(tmp_path / "missing.db"),
            "--backup-dir",
            str(backup_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed.returncode == 1
    assert "Backup failed: database_not_found" in failed.stderr
