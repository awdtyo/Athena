"""Phase 8 logging protection, deployment units and wake-word deferral tests."""

from __future__ import annotations

import logging

from backend.app.logging_config import configure_logging, file_logging_allowed
from backend.app.wake_word import (
    DeferredWakeWordDetector,
    WakeWordEvent,
    build_wake_word_detector,
)
from backend.tests.helpers import REPO_ROOT, make_settings


def _unit_text(name: str) -> str:
    return (REPO_ROOT / "deploy" / "systemd" / name).read_text(encoding="utf-8")


def test_log_rotation_is_bounded_by_configured_limits(tmp_path):
    settings = make_settings(
        tmp_path,
        log_to_file=True,
        log_max_bytes=1024,
        log_backup_count=2,
        disk_min_free_bytes=0,
        log_level="INFO",
    )
    logger = configure_logging(settings)
    try:
        for index in range(120):
            logger.info("synthetic rotation message %d %s", index, "x" * 80)
        for handler in list(logger.handlers):
            handler.flush()
        files = sorted(path.name for path in settings.log_dir.glob("athena.log*"))
        assert files == ["athena.log", "athena.log.1", "athena.log.2"]
        assert not (settings.log_dir / "athena.log.3").exists()
        assert (settings.log_dir / "athena.log").stat().st_size <= 2048
    finally:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()


def test_low_disk_space_disables_file_logging_without_stopping_stderr(tmp_path, capsys):
    settings = make_settings(
        tmp_path,
        log_to_file=True,
        disk_min_free_bytes=10**18,
        log_level="INFO",
    )
    logger = configure_logging(settings)
    try:
        captured = capsys.readouterr()
        assert not (settings.log_dir / "athena.log").exists()
        assert "file_logging_disabled" in captured.err
        assert "low_disk_space" in captured.err
        assert any(
            isinstance(handler, logging.StreamHandler)
            and not isinstance(handler, logging.FileHandler)
            for handler in logger.handlers
        )
        assert not any(
            isinstance(handler, logging.FileHandler) for handler in logger.handlers
        )
    finally:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()


def test_file_logging_allowed_reports_unavailable_log_directory(tmp_path):
    settings = make_settings(tmp_path)
    settings.log_dir = tmp_path / "does-not-exist-yet"
    allowed, reason = file_logging_allowed(settings)
    assert allowed is False
    assert reason == "log_disk_unavailable"


def test_systemd_athena_unit_has_mount_guard_unprivileged_user_and_restart_limits():
    lines = {
        line.strip()
        for line in _unit_text("athena.service").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    required = {
        "RequiresMountsFor=/mnt/seafile",
        "User=athena",
        "Group=athena",
        "WorkingDirectory=/mnt/seafile/athena",
        "EnvironmentFile=/mnt/seafile/athena/.env",
        "Environment=ATHENA_ENVIRONMENT=production",
        "Environment=ATHENA_REQUIRE_STORAGE_MOUNT=true",
        "Environment=ATHENA_STORAGE_MOUNT_PATH=/mnt/seafile",
        "Environment=ATHENA_DATA_DIR=/mnt/seafile/athena/data",
        "Environment=ATHENA_LOG_DIR=/mnt/seafile/athena/logs",
        "Environment=ATHENA_BACKUP_DIR=/mnt/seafile/athena/backups",
        "ExecStart=/mnt/seafile/athena/.venv/bin/python -m backend",
        "Restart=on-failure",
        "RestartSec=5",
        "StartLimitIntervalSec=300",
        "StartLimitBurst=5",
        "KillSignal=SIGTERM",
        "TimeoutStopSec=20",
        "UMask=0077",
        "NoNewPrivileges=true",
        "PrivateTmp=true",
        "ProtectHome=true",
        "ProtectSystem=strict",
        "ReadWritePaths=/mnt/seafile/athena/data /mnt/seafile/athena/logs /mnt/seafile/athena/backups /mnt/seafile/athena/credentials",
        "WantedBy=multi-user.target",
    }
    assert required <= lines
    assert not any(line.startswith("User=root") for line in lines)


def test_optional_backup_service_and_timer_units_are_safe_and_not_installed_here():
    service_lines = {
        line.strip()
        for line in _unit_text("athena-backup.service").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert {
        "Type=oneshot",
        "User=athena",
        "Group=athena",
        "RequiresMountsFor=/mnt/seafile",
        "WorkingDirectory=/mnt/seafile/athena",
        "ExecStart=/mnt/seafile/athena/.venv/bin/python /mnt/seafile/athena/scripts/backup_sqlite.py --database /mnt/seafile/athena/data/athena.db --backup-dir /mnt/seafile/athena/backups --keep 14 --min-free-bytes 268435456",
        "UMask=0077",
        "NoNewPrivileges=true",
        "ProtectSystem=strict",
        "ReadWritePaths=/mnt/seafile/athena/backups /mnt/seafile/athena/data",
    } <= service_lines

    timer_lines = {
        line.strip()
        for line in _unit_text("athena-backup.timer").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert {
        "OnCalendar=*-*-* 03:30:00",
        "Persistent=true",
        "RandomizedDelaySec=15m",
        "Unit=athena-backup.service",
        "WantedBy=timers.target",
    } <= timer_lines


def test_systemd_dashboard_unit_serves_built_files_on_loopback():
    lines = {
        line.strip()
        for line in _unit_text("athena-dashboard.service").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert {
        "RequiresMountsFor=/mnt/seafile",
        "User=athena",
        "Group=athena",
        "WorkingDirectory=/mnt/seafile/athena/dashboard",
        "ExecStart=/mnt/seafile/athena/.venv/bin/python -m http.server 4173 --bind 127.0.0.1 --directory /mnt/seafile/athena/dashboard/dist",
        "Restart=on-failure",
        "RestartSec=5",
        "NoNewPrivileges=true",
        "PrivateTmp=true",
        "ProtectSystem=strict",
        "WantedBy=multi-user.target",
    } <= lines
    assert not any(line.startswith("User=root") for line in lines)


def test_wake_word_extension_point_is_deferred_and_never_listens(tmp_path):
    settings = make_settings(tmp_path, wake_word_enabled=True)
    detector = build_wake_word_detector(settings)
    assert isinstance(detector, DeferredWakeWordDetector)
    status = detector.status()
    assert status["implemented"] is False
    assert status["enabled"] is True
    assert status["listening"] is False
    assert status["status"] == "deferred"
    assert status["reason"] == "wake_word_runtime_deferred"
    assert status["candidate"] == "openWakeWord"
    assert status["extension_point"] == "backend.app.wake_word.WakeWordDetector"
    assert status["evaluation_document"] == "docs/wake-word-evaluation.md"
    assert detector.poll() == []
    detector.stop()
    try:
        detector.start()
    except RuntimeError as exc:
        assert str(exc) == "wake_word_runtime_deferred"
    else:
        raise AssertionError("deferred wake word detector must not start")

    event = WakeWordEvent(
        keyword="athena", confidence=0.9, detected_at="2026-12-20T00:00:00+00:00"
    )
    assert event.keyword == "athena"
