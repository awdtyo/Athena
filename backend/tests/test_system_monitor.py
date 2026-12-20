"""Phase 8 monitoring parser, availability and API tests (offline only)."""

from __future__ import annotations

import os
import subprocess
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

import backend.app.system_monitor as system_monitor_module
from backend.app.db import Database
from backend.app.storage_guard import is_path_mounted, parse_mount_points
from backend.app.system_monitor import (
    SystemMonitor,
    cpu_usage_from_samples,
    memory_metrics,
    parse_meminfo,
    parse_proc_stat,
    parse_systemctl_show,
    parse_temperature_celsius,
    parse_throttled,
)
from backend.app.wake_word import build_wake_word_detector
from backend.tests.helpers import login, make_settings

DiskUsage = namedtuple("DiskUsage", "total used free")


def _mountinfo_line(mount_point: str) -> str:
    return f"1 0 8:1 / {mount_point} rw,relatime - ext4 /dev/sda1 rw\n"


def _make_proc_sys(tmp_path: Path, *, data_mount: Path) -> tuple[Path, Path, Path]:
    proc = tmp_path / "proc"
    sys_root = tmp_path / "sys"
    (proc).mkdir(parents=True)
    (proc / "stat").write_text(
        "cpu  100 0 50 850 0 0 0 0 0 0\n"
        "cpu0 50 0 25 425 0 0 0 0 0 0\n",
        encoding="utf-8",
    )
    (proc / "meminfo").write_text(
        "\n".join(
            [
                "MemTotal:        4194304 kB",
                "MemFree:         1048576 kB",
                "MemAvailable:    3145728 kB",
                "SwapTotal:        524288 kB",
                "SwapFree:         524288 kB",
            ]
        ),
        encoding="utf-8",
    )
    thermal = sys_root / "class" / "thermal" / "thermal_zone0"
    thermal.mkdir(parents=True)
    (thermal / "temp").write_text("47800\n", encoding="utf-8")
    net = sys_root / "class" / "net"
    (net / "eth0").mkdir(parents=True)
    (net / "eth0" / "operstate").write_text("up\n", encoding="utf-8")
    (net / "lo").mkdir(parents=True)
    (net / "lo" / "operstate").write_text("unknown\n", encoding="utf-8")
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        _mountinfo_line("/") + _mountinfo_line(str(data_mount)),
        encoding="utf-8",
    )
    return proc, sys_root, mountinfo


def test_mountinfo_parsing_decodes_escapes_and_requires_exact_mountpoint(tmp_path):
    mount_dir = tmp_path / "mnt" / "seafile"
    mount_dir.mkdir(parents=True)
    escaped = str(mount_dir).replace(" ", "\\040")
    text = f"10 1 8:1 / {escaped} rw - ext4 /dev/sda1 rw\n"
    points = parse_mount_points(text)
    assert str(mount_dir) in points
    info = tmp_path / "mountinfo"
    info.write_text(text, encoding="utf-8")
    assert is_path_mounted(mount_dir, info) is True
    child = mount_dir / "child"
    child.mkdir()
    assert is_path_mounted(child, info) is False
    assert is_path_mounted(tmp_path / "other", info) is False
    assert is_path_mounted(mount_dir, tmp_path / "missing") is False


def test_proc_stat_and_cpu_usage_parsing():
    first = parse_proc_stat("cpu  100 0 50 850 0 0 0 0 0 0\n")
    second = parse_proc_stat("cpu  150 0 75 925 0 0 0 0 0 0\n")
    assert first == {"total": 1000, "idle": 850}
    assert second == {"total": 1150, "idle": 925}
    assert cpu_usage_from_samples(first, second) == 50.0
    assert parse_proc_stat("not cpu data") is None
    assert parse_proc_stat("cpu 1 2") is None
    assert cpu_usage_from_samples(None, second) is None
    assert cpu_usage_from_samples(first, first) is None


def test_meminfo_and_temperature_parsing_with_unavailable_states():
    meminfo = parse_meminfo(
        "MemTotal: 1000 kB\nMemAvailable: 250 kB\nSwapTotal: 100 kB\nSwapFree: 40 kB\n"
    )
    metrics = memory_metrics(meminfo)
    assert metrics["available"] is True
    assert metrics["total_bytes"] == 1000 * 1024
    assert metrics["available_bytes"] == 250 * 1024
    assert metrics["used_bytes"] == 750 * 1024
    assert metrics["usage_percent"] == 75.0
    assert metrics["swap_used_bytes"] == 60 * 1024
    assert metrics["swap_usage_percent"] == 60.0
    missing = memory_metrics({})
    assert missing["available"] is False
    assert missing["total_bytes"] is None
    assert missing["reason"] == "meminfo_unavailable"

    assert parse_temperature_celsius("47800\n") == 47.8
    assert parse_temperature_celsius("bad") is None
    assert parse_temperature_celsius("999999") is None


def test_throttled_and_systemctl_parsing():
    parsed = parse_throttled("throttled=0x50005\n")
    assert parsed == {
        "available": True,
        "raw": "0x50005",
        "flags": [
            "under_voltage",
            "throttled",
            "under_voltage_occurred",
            "throttled_occurred",
        ],
        "current": True,
        "occurred": True,
        "reason": None,
    }
    assert parse_throttled("throttled=0x0")["current"] is False
    assert parse_throttled("bad output") is None
    assert parse_systemctl_show("LoadState=loaded\nActiveState=active\nBadLine\n") == {
        "LoadState": "loaded",
        "ActiveState": "active",
    }


def test_monitor_collects_available_metrics_and_narrow_commands(tmp_path, monkeypatch):
    data_mount = tmp_path / "mnt"
    data_mount.mkdir()
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    backup_file = backup_dir / "athena-20261220T000000Z.db"
    backup_file.write_bytes(b"synthetic")
    backup_time = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc).timestamp()
    os.utime(backup_file, (backup_time, backup_time))
    proc, sys_root, mountinfo = _make_proc_sys(tmp_path, data_mount=data_mount)

    database = Database(tmp_path / "data" / "athena.db")
    database.initialize()
    settings = make_settings(
        tmp_path,
        storage_mount_path=data_mount,
        storage_mountinfo_file=mountinfo,
        backup_dir=backup_dir,
        disk_warning_percent=80,
        disk_critical_percent=95,
        disk_min_free_bytes=0,
        monitoring_stale_seconds=45,
        service_name="athena.service",
    )
    calls: list[list[str]] = []

    def fake_run_command(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        assert isinstance(args, list)
        assert "shell" not in kwargs or kwargs["shell"] is False
        if args[0].endswith("systemctl"):
            return subprocess.CompletedProcess(
                args,
                0,
                stdout=(
                    "LoadState=loaded\nActiveState=active\nSubState=running\n"
                    "UnitFileState=enabled\nMainPID=4242\n"
                    "ActiveEnterTimestamp=Sat 2026-12-20 09:00:00 UTC\n"
                    "ActiveExitTimestamp=\nNRestarts=1\n"
                ),
                stderr="",
            )
        if args[0].endswith("vcgencmd"):
            return subprocess.CompletedProcess(
                args, 0, stdout="throttled=0x0\n", stderr=""
            )
        raise AssertionError(f"unexpected command: {args}")

    def fake_sleep(_seconds: float) -> None:
        (proc / "stat").write_text(
            "cpu  150 0 75 925 0 0 0 0 0 0\n", encoding="utf-8"
        )

    monkeypatch.setattr(system_monitor_module.time, "sleep", fake_sleep)

    def disk_usage(path: Path) -> Any:
        if str(path) == "/":
            return DiskUsage(1000, 400, 600)
        return DiskUsage(2000, 1000, 1000)

    wake_word = build_wake_word_detector(settings)
    monitor = SystemMonitor(
        settings,
        database,
        started_at=datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc),
        wake_word=wake_word,
        proc_root=proc,
        sys_root=sys_root,
        mountinfo_path=mountinfo,
        disk_usage_func=disk_usage,
        access_func=lambda _path, _mode: True,
        run_command=fake_run_command,
        which_func=lambda name: f"/usr/bin/{name}",
        now_func=lambda: datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc),
        cpu_sample_interval_seconds=0.01,
        platform_name="linux",
        machine_name="aarch64",
        pi_model="Raspberry Pi 5 Model B Rev 1.0",
        pi_model_checked=True,
    )
    status = monitor.status()

    assert status["stale_after_seconds"] == 45
    assert status["platform"] == {
        "system": "linux",
        "machine": "aarch64",
        "is_raspberry_pi": True,
        "model": "Raspberry Pi 5 Model B Rev 1.0",
    }
    assert status["cpu"]["available"] is True
    assert status["cpu"]["usage_percent"] == 50.0
    assert status["cpu"]["cores"] == os.cpu_count()
    assert status["memory"]["available"] is True
    assert status["memory"]["usage_percent"] == 25.0
    assert status["temperature"] == {
        "available": True,
        "celsius": 47.8,
        "source": "thermal_zone0",
        "reason": None,
    }
    assert status["throttling"]["available"] is True
    assert status["throttling"]["current"] is False
    assert status["network"]["available"] is True
    interfaces = {item["name"]: item for item in status["network"]["interfaces"]}
    assert interfaces["eth0"]["up"] is True
    assert interfaces["lo"]["state"] == "unknown"

    disks = {disk["id"]: disk for disk in status["disks"]}
    assert disks["root"]["available"] is True
    assert disks["root"]["usage_percent"] == 40.0
    assert disks["data"]["mounted"] is True
    assert disks["data"]["writable"] is True
    assert disks["data"]["status"] == "ok"
    assert disks["data"]["usage_percent"] == 50.0

    assert status["service"]["available"] is True
    assert status["service"]["active_state"] == "active"
    assert status["service"]["main_pid"] == 4242
    assert status["service"]["restarts"] == 1
    assert status["database"]["available"] is True
    assert status["database"]["schema_version"] == status["database"]["expected_schema_version"]
    assert status["backups"]["status"] == "ok"
    assert status["backups"]["count"] == 1
    assert status["backups"]["latest"]["name"] == backup_file.name
    assert status["wake_word"]["status"] == "deferred"
    assert status["wake_word"]["listening"] is False
    assert status["restart"] == {
        "allowed": False,
        "requires_confirmation": True,
        "service": "athena.service",
        "reason": "restart_disabled",
        "manual_command": "sudo systemctl restart athena.service",
    }
    assert status["backend"]["status"] == "ok"
    assert status["backend"]["uptime_seconds"] == 3600

    assert any(args[0].endswith("systemctl") for args in calls)
    systemctl_args = next(args for args in calls if args[0].endswith("systemctl"))
    assert systemctl_args[:3] == ["/usr/bin/systemctl", "show", "athena.service"]
    assert any("--property=LoadState,ActiveState,SubState" in arg for arg in systemctl_args)
    assert any(
        args == ["/usr/bin/vcgencmd", "get_throttled"] for args in calls
    )


def test_monitor_reports_unavailable_without_fabricating_values(tmp_path):
    data_mount = tmp_path / "missing-mount"
    proc = tmp_path / "proc-empty"
    sys_root = tmp_path / "sys-empty"
    proc.mkdir()
    sys_root.mkdir()
    mountinfo = tmp_path / "mountinfo-empty"
    mountinfo.write_text(_mountinfo_line("/"), encoding="utf-8")
    database = Database(tmp_path / "data" / "athena.db")
    database.initialize()
    settings = make_settings(
        tmp_path,
        storage_mount_path=data_mount,
        storage_mountinfo_file=mountinfo,
        backup_dir=tmp_path / "no-backups",
    )

    monitor = SystemMonitor(
        settings,
        database,
        proc_root=proc,
        sys_root=sys_root,
        mountinfo_path=mountinfo,
        disk_usage_func=lambda _path: DiskUsage(1000, 900, 100),
        access_func=lambda _path, _mode: False,
        run_command=lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("no command should run")
        ),
        which_func=lambda _name: None,
        now_func=lambda: datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc),
        cpu_sample_interval_seconds=0,
        platform_name="linux",
        machine_name="x86_64",
        pi_model=None,
        pi_model_checked=True,
    )
    status = monitor.status()

    assert status["cpu"]["available"] is False
    assert status["cpu"]["usage_percent"] is None
    assert status["cpu"]["reason"] == "proc_stat_unavailable"
    assert status["memory"]["available"] is False
    assert status["memory"]["total_bytes"] is None
    assert status["temperature"]["available"] is False
    assert status["temperature"]["celsius"] is None
    assert status["throttling"]["available"] is False
    assert status["throttling"]["reason"] == "vcgencmd_unavailable"
    assert status["network"]["available"] is False
    assert status["network"]["interfaces"] == []
    assert status["service"]["available"] is False
    assert status["service"]["reason"] == "systemctl_unavailable"
    assert status["service"]["active_state"] is None
    assert status["backups"]["status"] == "unavailable"
    assert status["backups"]["latest"] is None

    disks = {disk["id"]: disk for disk in status["disks"]}
    assert disks["root"]["available"] is True
    assert disks["root"]["status"] == "critical"
    assert disks["data"]["exists"] is False
    assert disks["data"]["available"] is False
    assert disks["data"]["reason"] == "path_missing"
    assert disks["data"]["usage_percent"] is None
    assert disks["data"]["total_bytes"] is None


def test_disk_warning_and_critical_thresholds(tmp_path):
    mount = tmp_path / "mnt"
    mount.mkdir()
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        _mountinfo_line("/") + _mountinfo_line(str(mount)), encoding="utf-8"
    )
    settings = make_settings(
        tmp_path,
        storage_mount_path=mount,
        storage_mountinfo_file=mountinfo,
        disk_warning_percent=80,
        disk_critical_percent=90,
        disk_min_free_bytes=0,
    )
    database = Database(tmp_path / "data" / "athena.db")
    database.initialize()

    def build(used_percent: float) -> SystemMonitor:
        return SystemMonitor(
            settings,
            database,
            proc_root=tmp_path / "missing-proc",
            sys_root=tmp_path / "missing-sys",
            mountinfo_path=mountinfo,
            disk_usage_func=lambda path: (
                DiskUsage(1000, int(used_percent * 10), int(1000 - used_percent * 10))
                if str(path) == str(mount)
                else DiskUsage(1000, 100, 900)
            ),
            access_func=lambda _path, _mode: True,
            run_command=lambda *args, **kwargs: None,
            which_func=lambda _name: None,
            cpu_sample_interval_seconds=0,
            platform_name="linux",
            machine_name="x86_64",
            pi_model_checked=True,
        )

    warning = {d["id"]: d for d in build(85).status()["disks"]}["data"]
    assert warning["status"] == "warning"
    assert warning["reason"] == "disk_space_warning"
    critical = {d["id"]: d for d in build(95).status()["disks"]}["data"]
    assert critical["status"] == "critical"
    assert critical["reason"] == "disk_space_critical"


def test_service_timeout_and_unparseable_throttle_are_unavailable(tmp_path):
    settings = make_settings(tmp_path, storage_mount_path=tmp_path / "mnt")
    database = Database(tmp_path / "data" / "athena.db")
    database.initialize()

    def timeout_run(args: list[str], **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(args, kwargs.get("timeout", 1))

    monitor = SystemMonitor(
        settings,
        database,
        proc_root=tmp_path / "missing-proc",
        sys_root=tmp_path / "missing-sys",
        mountinfo_path=tmp_path / "missing-mountinfo",
        disk_usage_func=lambda _path: DiskUsage(1, 1, 0),
        access_func=lambda _path, _mode: False,
        run_command=timeout_run,
        which_func=lambda name: f"/usr/bin/{name}",
        cpu_sample_interval_seconds=0,
        platform_name="linux",
        machine_name="x86_64",
        pi_model_checked=True,
    )
    status = monitor.status()
    assert status["service"]["available"] is False
    assert status["service"]["reason"] == "systemctl_timeout"
    assert status["throttling"]["available"] is False
    assert status["throttling"]["reason"] == "vcgencmd_failed"

    monitor.run_command = lambda args, **kwargs: subprocess.CompletedProcess(
        args, 0, stdout="throttled=unknown\n", stderr=""
    )
    assert monitor.status()["throttling"]["reason"] == "vcgencmd_unparseable"


def test_system_status_requires_authentication_and_never_exposes_secrets(client):
    assert client.get("/system/status").status_code == 401
    assert login(client).status_code == 200
    response = client.get("/system/status")
    assert response.status_code == 200
    body = response.json()
    assert body["wake_word"]["status"] == "deferred"
    assert body["wake_word"]["listening"] is False
    assert body["restart"]["allowed"] is False
    serialized = str(body)
    assert "test-password-123" not in serialized
    assert "gsk_testkey" not in serialized


def test_restart_endpoint_is_always_disabled_and_never_executes_commands(client):
    assert client.post(
        "/system/restart", json={"service": "athena.service", "confirm": True}
    ).status_code == 401

    assert login(client).status_code == 200
    app = client.app
    called: list[Any] = []

    def fail_if_called(*args: Any, **kwargs: Any) -> Any:
        called.append((args, kwargs))
        raise AssertionError("restart must not execute a subprocess")

    app.state.system.run_command = fail_if_called

    wrong = client.post(
        "/system/restart", json={"service": "ssh.service", "confirm": True}
    )
    assert wrong.status_code == 403
    assert wrong.json()["error"]["code"] == "service_not_allowed"

    unconfirmed = client.post(
        "/system/restart", json={"service": "athena.service", "confirm": False}
    )
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["error"]["code"] == "confirmation_required"

    disabled = client.post(
        "/system/restart", json={"service": "athena.service", "confirm": True}
    )
    assert disabled.status_code == 403
    assert disabled.json()["error"]["code"] == "restart_disabled"
    assert "SSH" in disabled.json()["error"]["message"]

    extra = client.post(
        "/system/restart",
        json={
            "service": "athena.service",
            "confirm": True,
            "command": "rm -rf /",
        },
    )
    assert extra.status_code == 422
    assert called == []
