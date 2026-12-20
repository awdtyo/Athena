"""SQLite backup, verification and safe restore helpers."""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKUP_PREFIX = "athena-"
BACKUP_SUFFIX = ".db"
CHECKSUM_SUFFIX = ".sha256"


class BackupError(RuntimeError):
    """Safe backup/restore failure with a machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _utc_now(now: datetime | None = None) -> datetime:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _readonly_uri(path: Path) -> str:
    return f"{path.resolve().as_uri()}?mode=ro"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _integrity_check(path: Path) -> None:
    try:
        conn = sqlite3.connect(_readonly_uri(path), uri=True, timeout=5.0)
    except sqlite3.Error as exc:
        raise BackupError(
            "sqlite_open_failed", "Could not open the SQLite file for verification."
        ) from exc
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.Error as exc:
        raise BackupError(
            "sqlite_integrity_failed", "SQLite integrity check failed."
        ) from exc
    finally:
        conn.close()
    if not row or str(row[0]).lower() != "ok":
        raise BackupError(
            "sqlite_integrity_failed", "SQLite integrity check failed."
        )


def _backup_candidates(backup_dir: Path) -> list[Path]:
    try:
        entries = list(backup_dir.iterdir())
    except OSError as exc:
        raise BackupError(
            "backup_directory_unreadable", "Backup directory could not be read."
        ) from exc
    return [
        path
        for path in entries
        if path.is_file()
        and path.name.startswith(BACKUP_PREFIX)
        and path.name.endswith(BACKUP_SUFFIX)
    ]


def _next_backup_path(backup_dir: Path, now: datetime) -> Path:
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    candidate = backup_dir / f"{BACKUP_PREFIX}{stamp}{BACKUP_SUFFIX}"
    suffix = 1
    while candidate.exists():
        candidate = backup_dir / f"{BACKUP_PREFIX}{stamp}-{suffix}{BACKUP_SUFFIX}"
        suffix += 1
    return candidate


def _apply_retention(backup_dir: Path, keep: int) -> list[Path]:
    if keep < 1:
        raise BackupError("invalid_retention", "keep must be at least 1.")
    candidates = _backup_candidates(backup_dir)
    candidates.sort(key=lambda path: (path.stat().st_mtime, path.name), reverse=True)
    removed: list[Path] = []
    for path in candidates[keep:]:
        try:
            path.unlink()
        except OSError:
            continue
        sidecar = path.with_name(path.name + CHECKSUM_SUFFIX)
        try:
            if sidecar.exists():
                sidecar.unlink()
        except OSError:
            pass
        removed.append(path)
    return removed


def create_backup(
    database_path: Path,
    backup_dir: Path,
    *,
    keep: int = 14,
    min_free_bytes: int = 0,
    now: datetime | None = None,
) -> Path:
    """Create a consistent SQLite backup and checksum sidecar."""
    source_path = Path(database_path)
    destination_dir = Path(backup_dir)
    if not source_path.is_file():
        raise BackupError(
            "database_not_found", "The live SQLite database was not found."
        )
    if keep < 1:
        raise BackupError("invalid_retention", "keep must be at least 1.")
    if destination_dir.resolve(strict=False) == source_path.parent.resolve(strict=False):
        raise BackupError(
            "backup_directory_not_separate",
            "The backup directory must be separate from the live database directory.",
        )

    try:
        destination_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(destination_dir, 0o700)
    except OSError as exc:
        raise BackupError(
            "backup_directory_unavailable", "Backup directory is not available."
        ) from exc

    try:
        free_bytes = shutil.disk_usage(destination_dir).free
    except OSError as exc:
        raise BackupError(
            "backup_disk_unavailable", "Backup storage space could not be read."
        ) from exc
    required_bytes = max(source_path.stat().st_size * 2, 1024 * 1024) + min_free_bytes
    if free_bytes < required_bytes:
        raise BackupError(
            "insufficient_space", "Not enough free space for a safe backup."
        )

    final_path = _next_backup_path(destination_dir, _utc_now(now))
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destination_dir,
            prefix=".athena-backup-",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
        source_conn = sqlite3.connect(_readonly_uri(source_path), uri=True, timeout=10.0)
        dest_conn = sqlite3.connect(temp_path, timeout=10.0)
        try:
            source_conn.backup(dest_conn)
            dest_conn.execute("PRAGMA journal_mode = DELETE")
            dest_conn.commit()
        finally:
            dest_conn.close()
            source_conn.close()
        _integrity_check(temp_path)
        os.chmod(temp_path, 0o600)
        temp_path.replace(final_path)
        temp_path = None
    except BackupError:
        raise
    except (sqlite3.Error, OSError) as exc:
        raise BackupError(
            "backup_failed", "The SQLite backup could not be created."
        ) from exc
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except OSError:
                pass

    checksum_path = final_path.with_name(final_path.name + CHECKSUM_SUFFIX)
    try:
        digest = _sha256(final_path)
        checksum_path.write_text(
            f"{digest}  {final_path.name}\n", encoding="utf-8"
        )
        os.chmod(checksum_path, 0o600)
    except OSError as exc:
        try:
            final_path.unlink()
        except OSError:
            pass
        raise BackupError(
            "checksum_failed", "The backup checksum could not be written."
        ) from exc

    try:
        _apply_retention(destination_dir, keep)
    except BackupError:
        raise
    except OSError:
        # Retention is best-effort after a verified backup was written.
        pass
    return final_path


def _verify_checksum(path: Path) -> None:
    checksum_path = path.with_name(path.name + CHECKSUM_SUFFIX)
    if not checksum_path.is_file():
        raise BackupError(
            "checksum_missing", "The backup checksum sidecar is missing."
        )
    try:
        expected = checksum_path.read_text(encoding="utf-8").split()[0].strip().lower()
    except (OSError, IndexError) as exc:
        raise BackupError(
            "checksum_unreadable", "The backup checksum could not be read."
        ) from exc
    if len(expected) != 64 or any(char not in "0123456789abcdef" for char in expected):
        raise BackupError("checksum_invalid", "The backup checksum is invalid.")
    try:
        actual = _sha256(path)
    except OSError as exc:
        raise BackupError(
            "checksum_unreadable", "The backup file could not be hashed."
        ) from exc
    if actual != expected:
        raise BackupError(
            "checksum_mismatch", "The backup checksum does not match."
        )


def restore_backup(backup_path: Path, target_path: Path) -> Path:
    """Restore a verified backup to a new location without overwriting data."""
    source_path = Path(backup_path)
    destination_path = Path(target_path)
    if not source_path.is_file():
        raise BackupError("backup_not_found", "The backup file was not found.")
    if destination_path.exists():
        raise BackupError(
            "restore_target_exists",
            "The restore target already exists; choose a new location.",
        )
    if destination_path.resolve(strict=False) == source_path.resolve(strict=False):
        raise BackupError(
            "restore_target_invalid",
            "The restore target must differ from the backup file.",
        )
    _verify_checksum(source_path)
    _integrity_check(source_path)

    try:
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(destination_path.parent, 0o700)
    except OSError as exc:
        raise BackupError(
            "restore_directory_unavailable",
            "The restore target directory is not available.",
        ) from exc

    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destination_path.parent,
            prefix=".athena-restore-",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
        source_conn = sqlite3.connect(_readonly_uri(source_path), uri=True, timeout=10.0)
        dest_conn = sqlite3.connect(temp_path, timeout=10.0)
        try:
            source_conn.backup(dest_conn)
            dest_conn.execute("PRAGMA journal_mode = DELETE")
            dest_conn.commit()
        finally:
            dest_conn.close()
            source_conn.close()
        _integrity_check(temp_path)
        os.chmod(temp_path, 0o600)
        temp_path.replace(destination_path)
        temp_path = None
    except BackupError:
        raise
    except (sqlite3.Error, OSError) as exc:
        raise BackupError(
            "restore_failed", "The SQLite backup could not be restored."
        ) from exc
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except OSError:
                pass
    return destination_path


def backup_status(
    backup_dir: Path,
    *,
    stale_after_hours: int = 48,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return safe backup metadata for monitoring without exposing paths."""
    directory = Path(backup_dir)
    current = _utc_now(now)
    stale_after_seconds = max(1, stale_after_hours) * 3600
    result: dict[str, Any] = {
        "available": False,
        "status": "unavailable",
        "count": 0,
        "latest": None,
        "stale_after_hours": stale_after_hours,
        "reason": None,
    }
    if not directory.exists():
        result["reason"] = "backup_directory_missing"
        return result
    if not directory.is_dir():
        result["reason"] = "backup_directory_invalid"
        return result
    try:
        candidates = _backup_candidates(directory)
    except BackupError as exc:
        result["reason"] = exc.code
        return result

    result["available"] = True
    result["count"] = len(candidates)
    if not candidates:
        result["status"] = "missing"
        result["reason"] = "no_backups"
        return result

    latest = max(candidates, key=lambda path: (path.stat().st_mtime, path.name))
    stat = latest.stat()
    created_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
    age_seconds = max(0, int((current - created_at).total_seconds()))
    checksum_present = latest.with_name(latest.name + CHECKSUM_SUFFIX).is_file()
    result["latest"] = {
        "name": latest.name,
        "created_at": _iso(created_at),
        "size_bytes": stat.st_size,
        "age_seconds": age_seconds,
        "checksum_present": checksum_present,
    }
    if age_seconds > stale_after_seconds:
        result["status"] = "stale"
        result["reason"] = "latest_backup_stale"
    else:
        result["status"] = "ok"
    return result
