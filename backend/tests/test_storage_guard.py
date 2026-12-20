"""Phase 8 storage mount guard and startup-order tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import backend.__main__ as backend_main
from backend.app.main import create_app
from backend.app.storage_guard import (
    StorageMountError,
    check_storage_ready,
    ensure_storage_ready,
)
from backend.tests.helpers import make_settings


def _mountinfo(tmp_path: Path, mount: Path) -> Path:
    path = tmp_path / "mountinfo"
    path.write_text(
        f"20 1 8:1 / {mount} rw,relatime - ext4 /dev/sda1 rw\n",
        encoding="utf-8",
    )
    return path


def _mounted_settings(tmp_path: Path, **overrides: Any):
    mount = tmp_path / "mnt"
    mount.mkdir()
    mountinfo = _mountinfo(tmp_path, mount)
    defaults: dict[str, Any] = {
        "storage_mount_path": mount,
        "require_storage_mount": True,
        "storage_mountinfo_file": mountinfo,
        "data_dir": mount / "athena" / "data",
        "log_dir": mount / "athena" / "logs",
        "backup_dir": mount / "athena" / "backups",
    }
    defaults.update(overrides)
    return make_settings(tmp_path, **defaults), mount, mountinfo


def test_mount_guard_is_noop_when_requirement_disabled(tmp_path):
    settings = make_settings(
        tmp_path,
        require_storage_mount=False,
        storage_mount_path=tmp_path / "missing",
    )
    assert check_storage_ready(settings) is None


def test_mount_guard_rejects_unconfigured_invalid_or_missing_mount(tmp_path):
    settings = make_settings(
        tmp_path,
        require_storage_mount=True,
        storage_mount_path=None,
    )
    with pytest.raises(StorageMountError) as exc:
        check_storage_ready(settings)
    assert exc.value.code == "storage_mount_not_configured"

    relative = make_settings(
        tmp_path,
        require_storage_mount=True,
        storage_mount_path=Path("relative-mount"),
    )
    with pytest.raises(StorageMountError) as exc:
        check_storage_ready(relative)
    assert exc.value.code == "storage_mount_invalid"

    missing = make_settings(
        tmp_path,
        require_storage_mount=True,
        storage_mount_path=tmp_path / "absent",
    )
    with pytest.raises(StorageMountError) as exc:
        check_storage_ready(missing)
    assert exc.value.code == "storage_mount_missing"


def test_mount_guard_rejects_unmounted_unwritable_and_paths_outside_mount(tmp_path):
    settings, mount, mountinfo = _mounted_settings(tmp_path)
    empty_info = tmp_path / "empty-mountinfo"
    empty_info.write_text("", encoding="utf-8")
    with pytest.raises(StorageMountError) as exc:
        check_storage_ready(settings, mountinfo_path=empty_info)
    assert exc.value.code == "storage_mount_not_mounted"

    with pytest.raises(StorageMountError) as exc:
        check_storage_ready(settings, mountinfo_path=mountinfo, access_func=lambda _p, _m: False)
    assert exc.value.code == "storage_mount_not_writable"

    outside = make_settings(
        tmp_path,
        require_storage_mount=True,
        storage_mount_path=mount,
        storage_mountinfo_file=mountinfo,
        data_dir=tmp_path / "outside-data",
        log_dir=mount / "athena" / "logs",
        backup_dir=mount / "athena" / "backups",
    )
    with pytest.raises(StorageMountError) as exc:
        check_storage_ready(outside)
    assert exc.value.code == "storage_path_outside_mount"

    # Even with an otherwise valid mount, backup_dir must stay on the mount.
    outside_backup = make_settings(
        tmp_path,
        require_storage_mount=True,
        storage_mount_path=mount,
        storage_mountinfo_file=mountinfo,
        data_dir=mount / "athena" / "data",
        log_dir=mount / "athena" / "logs",
        backup_dir=tmp_path / "outside-backups",
    )
    with pytest.raises(StorageMountError) as exc:
        check_storage_ready(outside_backup)
    assert exc.value.code == "storage_path_outside_mount"


def test_mount_guard_succeeds_for_writable_mount_with_runtime_paths_inside(tmp_path):
    settings, mount, mountinfo = _mounted_settings(tmp_path)
    resolved = ensure_storage_ready(
        settings,
        mountinfo_path=mountinfo,
        access_func=lambda _p, _m: True,
    )
    assert resolved == mount.resolve()


def test_mount_not_ready_startup_creates_no_logs_or_database(tmp_path):
    mount = tmp_path / "mnt"
    mount.mkdir()
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text("", encoding="utf-8")
    settings = make_settings(
        tmp_path,
        require_storage_mount=True,
        storage_mount_path=mount,
        storage_mountinfo_file=mountinfo,
        data_dir=mount / "athena" / "data",
        log_dir=mount / "athena" / "logs",
        backup_dir=mount / "athena" / "backups",
    )
    with pytest.raises(RuntimeError, match="storage_mount_not_mounted"):
        create_app(settings=settings)
    assert not settings.log_dir.exists()
    assert not (settings.log_dir / "athena.log").exists()
    assert not settings.data_dir.exists()
    assert not settings.database_path.exists()


def test_cli_entrypoint_blocks_before_logging_or_app_creation(tmp_path, monkeypatch):
    mount = tmp_path / "mnt"
    mount.mkdir()
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text("", encoding="utf-8")
    settings = make_settings(
        tmp_path,
        require_storage_mount=True,
        storage_mount_path=mount,
        storage_mountinfo_file=mountinfo,
        data_dir=mount / "athena" / "data",
        log_dir=mount / "athena" / "logs",
        backup_dir=mount / "athena" / "backups",
    )
    monkeypatch.setattr(backend_main, "Settings", lambda: settings)
    called: list[str] = []
    monkeypatch.setattr(
        backend_main,
        "configure_logging",
        lambda _settings: called.append("logging"),
    )
    monkeypatch.setattr(
        backend_main,
        "create_app",
        lambda _settings: called.append("create_app"),
    )
    with pytest.raises(SystemExit) as exc:
        backend_main.main()
    assert exc.value.code == 3
    assert called == []
    assert not settings.log_dir.exists()
    assert not settings.database_path.exists()


def test_cli_entrypoint_continues_when_mount_is_ready(tmp_path, monkeypatch):
    settings, _mount, _mountinfo = _mounted_settings(tmp_path)
    monkeypatch.setattr(backend_main, "Settings", lambda: settings)
    called: list[str] = []
    monkeypatch.setattr(
        backend_main,
        "configure_logging",
        lambda _settings: called.append("logging"),
    )
    monkeypatch.setattr(
        backend_main,
        "create_app",
        lambda _settings: called.append("create_app") or object(),
    )
    monkeypatch.setattr(
        backend_main.uvicorn,
        "run",
        lambda *args, **kwargs: called.append("uvicorn"),
    )
    backend_main.main()
    assert called == ["logging", "create_app", "uvicorn"]
