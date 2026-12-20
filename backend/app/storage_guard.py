"""Startup guard ensuring required data storage is mounted before runtime writes."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Callable

_OCTAL_ESCAPE_RE = re.compile(r"\\([0-7]{3})")


class StorageMountError(RuntimeError):
    """Raised when configured runtime storage is not ready."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _decode_mountinfo_path(value: str) -> str:
    """Decode the octal escape sequences used by /proc mountinfo."""
    return _OCTAL_ESCAPE_RE.sub(
        lambda match: chr(int(match.group(1), 8)), value
    )


def parse_mount_points(text: str) -> set[str]:
    """Return normalized mount-point paths parsed from mountinfo text."""
    mount_points: set[str] = set()
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 5:
            continue
        decoded = _decode_mountinfo_path(fields[4])
        if decoded:
            mount_points.add(os.path.normpath(decoded))
    return mount_points


def is_path_mounted(path: Path, mountinfo_path: Path) -> bool:
    """Return True only when path exactly matches a mount point in mountinfo."""
    try:
        text = mountinfo_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    target = os.path.normpath(os.path.realpath(str(path)))
    points = {
        os.path.normpath(os.path.realpath(point))
        for point in parse_mount_points(text)
    }
    return target in points


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.expanduser().resolve(strict=False).relative_to(
            root.expanduser().resolve(strict=False)
        )
        return True
    except ValueError:
        return False


def check_storage_ready(
    settings: Any,
    *,
    mountinfo_path: Path | None = None,
    access_func: Callable[[Path, int], bool] = os.access,
) -> Path | None:
    """Validate the configured storage mount and return its resolved path.

    Returns None when the startup mount requirement is disabled.
    """
    if not settings.require_storage_mount:
        return None

    configured = settings.storage_mount_path
    if configured is None:
        raise StorageMountError(
            "storage_mount_not_configured",
            "Required data storage mount is not configured.",
        )
    mount = Path(configured).expanduser()
    if not mount.is_absolute():
        raise StorageMountError(
            "storage_mount_invalid",
            "Required data storage mount must be an absolute path.",
        )
    resolved_mount = mount.resolve(strict=False)
    if not resolved_mount.is_dir():
        raise StorageMountError(
            "storage_mount_missing",
            "Required data storage mount directory is not available.",
        )

    info_file = mountinfo_path or Path(settings.storage_mountinfo_file)
    if not is_path_mounted(resolved_mount, info_file):
        raise StorageMountError(
            "storage_mount_not_mounted",
            "Required data storage mount is not mounted.",
        )
    if not access_func(resolved_mount, os.W_OK | os.X_OK):
        raise StorageMountError(
            "storage_mount_not_writable",
            "Required data storage mount is not writable.",
        )

    for label, path in (
        ("data_dir", settings.data_dir),
        ("log_dir", settings.log_dir),
        ("backup_dir", settings.backup_dir),
    ):
        if not _is_within(Path(path), resolved_mount):
            raise StorageMountError(
                "storage_path_outside_mount",
                f"{label} must be inside the configured data storage mount.",
            )
    return resolved_mount


def ensure_storage_ready(
    settings: Any,
    *,
    mountinfo_path: Path | None = None,
    access_func: Callable[[Path, int], bool] = os.access,
) -> Path | None:
    """Raise StorageMountError unless configured runtime storage is ready."""
    return check_storage_ready(
        settings, mountinfo_path=mountinfo_path, access_func=access_func
    )
