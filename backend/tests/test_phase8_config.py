"""Phase 8 configuration defaults and validation tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.config import Settings


def test_phase8_defaults_are_safe(monkeypatch):
    for key in list(__import__("os").environ):
        if key.startswith("ATHENA_"):
            monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None)
    assert settings.storage_mount_path == Path("/mnt/seafile")
    assert settings.require_storage_mount is False
    assert settings.storage_mountinfo_file == Path("/proc/self/mountinfo")
    assert settings.backup_dir == Path("backups")
    assert settings.backup_stale_hours == 48
    assert settings.disk_warning_percent == 85
    assert settings.disk_critical_percent == 95
    assert settings.disk_min_free_bytes == 256 * 1024 * 1024
    assert settings.log_max_bytes == 5 * 1024 * 1024
    assert settings.log_backup_count == 3
    assert settings.service_name == "athena.service"
    assert settings.service_status_timeout_seconds == 3.0
    assert settings.monitoring_stale_seconds == 30
    assert settings.wake_word_enabled is False


@pytest.mark.parametrize(
    "service_name",
    ["athena.service", "athena-test.service", "athena@1.service"],
)
def test_safe_systemd_service_names_accepted(service_name):
    assert Settings(_env_file=None, service_name=service_name).service_name == service_name


@pytest.mark.parametrize(
    "service_name",
    [
        "",
        "athena",
        "athena.service; rm -rf /",
        "athena service.service",
        "/etc/systemd/system/athena.service",
        "athena.socket",
        "athena.service\n",
    ],
)
def test_unsafe_service_names_rejected(service_name):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, service_name=service_name)


def test_phase8_threshold_and_range_validation():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            disk_warning_percent=90,
            disk_critical_percent=80,
        )
    for field, value in [
        ("disk_warning_percent", 0),
        ("disk_warning_percent", 101),
        ("disk_critical_percent", 101),
        ("backup_stale_hours", 0),
        ("log_max_bytes", 100),
        ("log_backup_count", -1),
        ("monitoring_stale_seconds", 1),
        ("service_status_timeout_seconds", 0),
    ]:
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{field: value})

    assert Settings(
        _env_file=None,
        disk_warning_percent=95,
        disk_critical_percent=95,
    ).disk_critical_percent == 95


def test_phase8_path_fields_reject_empty_strings():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, backup_dir="   ")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, storage_mountinfo_file="")
    assert Settings(_env_file=None, storage_mount_path="   ").storage_mount_path is None
    assert Settings(_env_file=None, backup_dir=" /mnt/seafile/athena/backups ").backup_dir == Path(
        "/mnt/seafile/athena/backups"
    )
