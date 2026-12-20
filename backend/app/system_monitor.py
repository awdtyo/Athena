"""Read-only system monitoring for Linux and Raspberry Pi deployments."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from backend import __version__
from backend.app.backups import backup_status
from backend.app.db import MIGRATIONS
from backend.app.storage_guard import is_path_mounted

_CPU_FIELDS = 8
_THROTTLE_RE = re.compile(r"throttled=(0x[0-9a-fA-F]+)")
_MEMINFO_RE = re.compile(r"^([A-Za-z0-9_()]+):\s+(\d+)(?:\s+(kB))?\s*$")

_THROTTLE_FLAGS: tuple[tuple[int, str], ...] = (
    (0, "under_voltage"),
    (1, "frequency_capped"),
    (2, "throttled"),
    (3, "soft_temperature_limit"),
    (16, "under_voltage_occurred"),
    (17, "frequency_capped_occurred"),
    (18, "throttled_occurred"),
    (19, "soft_temperature_limit_occurred"),
)


def parse_proc_stat(text: str) -> dict[str, int] | None:
    """Parse aggregate CPU counters from /proc/stat."""
    for line in text.splitlines():
        if not line.startswith("cpu "):
            continue
        values: list[int] = []
        for raw in line.split()[1:]:
            try:
                values.append(int(raw))
            except ValueError:
                return None
        if len(values) < 4:
            return None
        values = values[:_CPU_FIELDS]
        values.extend([0] * (_CPU_FIELDS - len(values)))
        total = sum(values)
        idle = values[3] + values[4]
        return {"total": total, "idle": idle}
    return None


def cpu_usage_from_samples(
    first: dict[str, int] | None, second: dict[str, int] | None
) -> float | None:
    """Compute CPU usage percentage between two parsed samples."""
    if not first or not second:
        return None
    delta_total = second["total"] - first["total"]
    delta_idle = second["idle"] - first["idle"]
    if delta_total <= 0 or delta_idle < 0:
        return None
    usage = 100.0 * (delta_total - delta_idle) / delta_total
    return round(min(100.0, max(0.0, usage)), 1)


def parse_meminfo(text: str) -> dict[str, int]:
    """Parse /proc/meminfo values into bytes where units are present."""
    values: dict[str, int] = {}
    for line in text.splitlines():
        match = _MEMINFO_RE.match(line.strip())
        if not match:
            continue
        key, raw_value, unit = match.groups()
        amount = int(raw_value)
        if unit == "kB":
            amount *= 1024
        values[key] = amount
    return values


def memory_metrics(meminfo: dict[str, int]) -> dict[str, Any]:
    """Build memory status from parsed meminfo, reporting unavailable data."""
    total = meminfo.get("MemTotal")
    available = meminfo.get("MemAvailable")
    if total is None or available is None or total <= 0:
        return {
            "available": False,
            "total_bytes": None,
            "used_bytes": None,
            "available_bytes": None,
            "usage_percent": None,
            "swap_total_bytes": None,
            "swap_used_bytes": None,
            "swap_usage_percent": None,
            "reason": "meminfo_unavailable",
        }
    used = max(0, total - available)
    usage_percent = round(min(100.0, max(0.0, used * 100.0 / total)), 1)
    swap_total = meminfo.get("SwapTotal")
    swap_free = meminfo.get("SwapFree")
    swap_used = None
    swap_percent = None
    if swap_total is not None and swap_free is not None and swap_total > 0:
        swap_used = max(0, swap_total - swap_free)
        swap_percent = round(min(100.0, max(0.0, swap_used * 100.0 / swap_total)), 1)
    return {
        "available": True,
        "total_bytes": total,
        "used_bytes": used,
        "available_bytes": available,
        "usage_percent": usage_percent,
        "swap_total_bytes": swap_total if swap_total is not None else None,
        "swap_used_bytes": swap_used,
        "swap_usage_percent": swap_percent,
        "reason": None,
    }


def parse_temperature_celsius(text: str) -> float | None:
    """Parse a millidegree temperature reading into Celsius."""
    try:
        value = int(text.strip()) / 1000.0
    except (TypeError, ValueError):
        return None
    if value < -40.0 or value > 150.0:
        return None
    return round(value, 1)


def parse_throttled(text: str) -> dict[str, Any] | None:
    """Parse vcgencmd get_throttled output into decoded flags."""
    match = _THROTTLE_RE.search(text)
    if not match:
        return None
    try:
        raw_value = int(match.group(1), 16)
    except ValueError:
        return None
    flags = [name for bit, name in _THROTTLE_FLAGS if raw_value & (1 << bit)]
    current = any(raw_value & (1 << bit) for bit in (0, 1, 2, 3))
    occurred = any(raw_value & (1 << bit) for bit in (16, 17, 18, 19))
    return {
        "available": True,
        "raw": match.group(1).lower(),
        "flags": flags,
        "current": current,
        "occurred": occurred,
        "reason": None,
    }


def parse_systemctl_show(text: str) -> dict[str, str]:
    """Parse key=value output from systemctl show."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key:
            values[key.strip()] = value.strip()
    return values


def _nullable_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        return None


class SystemMonitor:
    """Collect read-only system metrics with injectable probes for tests."""

    def __init__(
        self,
        settings: Any,
        database: Any,
        *,
        started_at: datetime | None = None,
        wake_word: Any | None = None,
        proc_root: Path = Path("/proc"),
        sys_root: Path = Path("/sys"),
        mountinfo_path: Path | None = None,
        disk_usage_func: Callable[[Path], Any] = shutil.disk_usage,
        access_func: Callable[[Path, int], bool] = os.access,
        run_command: Callable[..., Any] = subprocess.run,
        which_func: Callable[[str], str | None] = shutil.which,
        now_func: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        cpu_sample_interval_seconds: float = 0.1,
        platform_name: str | None = None,
        machine_name: str | None = None,
        pi_model: str | None = None,
        pi_model_checked: bool = False,
    ) -> None:
        self.settings = settings
        self.database = database
        self.wake_word = wake_word
        self.proc_root = Path(proc_root)
        self.sys_root = Path(sys_root)
        self.mountinfo_path = Path(
            mountinfo_path or getattr(settings, "storage_mountinfo_file", Path("/proc/self/mountinfo"))
        )
        self.disk_usage_func = disk_usage_func
        self.access_func = access_func
        self.run_command = run_command
        self.which_func = which_func
        self.now_func = now_func
        self.started_at = started_at or self._now()
        self.cpu_sample_interval_seconds = cpu_sample_interval_seconds
        self._platform_name = platform_name
        self._machine_name = machine_name
        self._pi_model = pi_model
        self._pi_model_checked = pi_model_checked

    def _now(self) -> datetime:
        value = self.now_func()
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def status(self) -> dict[str, Any]:
        generated = self._now()
        return {
            "generated_at": generated.isoformat(),
            "stale_after_seconds": int(
                getattr(self.settings, "monitoring_stale_seconds", 30)
            ),
            "platform": self._platform(),
            "cpu": self._cpu(),
            "memory": self._memory(),
            "disks": self._disks(),
            "temperature": self._temperature(),
            "throttling": self._throttling(),
            "network": self._network(),
            "backend": self._backend(generated),
            "service": self._service(),
            "database": self._database(),
            "backups": self._backups(generated),
            "wake_word": self._wake_word(),
            "restart": self._restart(),
        }

    def _platform(self) -> dict[str, Any]:
        model = self._pi_model
        if not self._pi_model_checked:
            for candidate in (
                Path("/proc/device-tree/model"),
                Path("/sys/firmware/devicetree/base/model"),
            ):
                try:
                    raw = candidate.read_bytes().decode("utf-8", errors="ignore").strip("\x00")
                except OSError:
                    continue
                if raw:
                    model = raw
                    break
        is_pi = bool(model and "raspberry pi" in model.lower())
        return {
            "system": self._platform_name or platform.system().lower(),
            "machine": self._machine_name or platform.machine(),
            "is_raspberry_pi": is_pi,
            "model": model if is_pi else None,
        }

    def _cpu(self) -> dict[str, Any]:
        cores = os.cpu_count()
        try:
            load_average = [round(value, 2) for value in os.getloadavg()]
        except (AttributeError, OSError):
            load_average = None
        first: dict[str, int] | None = None
        second: dict[str, int] | None = None
        try:
            first = parse_proc_stat(
                (self.proc_root / "stat").read_text(encoding="utf-8", errors="replace")
            )
            if first is not None and self.cpu_sample_interval_seconds > 0:
                time.sleep(self.cpu_sample_interval_seconds)
                second = parse_proc_stat(
                    (self.proc_root / "stat").read_text(
                        encoding="utf-8", errors="replace"
                    )
                )
            else:
                second = first
        except OSError:
            first = None
            second = None
        usage = cpu_usage_from_samples(first, second)
        if usage is None:
            return {
                "available": False,
                "usage_percent": None,
                "cores": cores,
                "load_average": load_average,
                "reason": "proc_stat_unavailable",
            }
        return {
            "available": True,
            "usage_percent": usage,
            "cores": cores,
            "load_average": load_average,
            "reason": None,
        }

    def _memory(self) -> dict[str, Any]:
        try:
            text = (self.proc_root / "meminfo").read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            return memory_metrics({})
        return memory_metrics(parse_meminfo(text))

    def _disk_entries(self) -> list[tuple[str, str, str | None]]:
        data_mount = getattr(self.settings, "storage_mount_path", None)
        return [
            ("root", "Root filesystem", "/"),
            (
                "data",
                "Data mount",
                str(data_mount) if data_mount is not None else None,
            ),
        ]

    def _disks(self) -> list[dict[str, Any]]:
        disks: list[dict[str, Any]] = []
        warning = int(getattr(self.settings, "disk_warning_percent", 85))
        critical = int(getattr(self.settings, "disk_critical_percent", 95))
        min_free = int(getattr(self.settings, "disk_min_free_bytes", 0))
        for disk_id, label, raw_path in self._disk_entries():
            base: dict[str, Any] = {
                "id": disk_id,
                "label": label,
                "mount_path": raw_path or "",
                "exists": False,
                "mounted": False,
                "writable": False,
                "available": False,
                "status": "unavailable",
                "total_bytes": None,
                "used_bytes": None,
                "free_bytes": None,
                "usage_percent": None,
                "reason": None,
            }
            if not raw_path:
                base["reason"] = "storage_mount_not_configured"
                disks.append(base)
                continue
            path = Path(raw_path)
            try:
                exists = path.exists() and path.is_dir()
            except OSError:
                exists = False
            base["exists"] = exists
            if not exists:
                base["reason"] = "path_missing"
                disks.append(base)
                continue
            mounted = is_path_mounted(path, self.mountinfo_path)
            base["mounted"] = mounted
            if not mounted:
                base["reason"] = "mount_not_mounted"
                disks.append(base)
                continue
            try:
                usage = self.disk_usage_func(path)
                total = int(usage.total)
                used = int(usage.used)
                free = int(usage.free)
                readonly = False
                statvfs = getattr(os, "statvfs", None)
                if statvfs is not None:
                    try:
                        readonly = bool(
                            statvfs(path).f_flag & getattr(os, "ST_RDONLY", 0)
                        )
                    except OSError:
                        readonly = False
                writable = bool(
                    not readonly
                    and self.access_func(path, os.W_OK | os.X_OK)
                )
                percent = round(used * 100.0 / total, 1) if total > 0 else None
                status = "ok"
                reason = None
                if (
                    (percent is not None and percent >= critical)
                    or (min_free > 0 and free <= min_free)
                ):
                    status = "critical"
                    reason = "disk_space_critical"
                elif percent is not None and percent >= warning:
                    status = "warning"
                    reason = "disk_space_warning"
                base.update(
                    {
                        "writable": writable,
                        "available": True,
                        "status": status,
                        "total_bytes": total,
                        "used_bytes": used,
                        "free_bytes": free,
                        "usage_percent": percent,
                        "reason": reason,
                    }
                )
            except OSError:
                base["reason"] = "disk_usage_unavailable"
            disks.append(base)
        return disks

    def _temperature(self) -> dict[str, Any]:
        candidates: list[tuple[str, Path]] = []
        for path in sorted((self.sys_root / "class" / "thermal").glob("thermal_zone*/temp")):
            candidates.append((path.parent.name, path))
        for path in sorted((self.sys_root / "class" / "hwmon").glob("hwmon*/temp*_input")):
            candidates.append((f"{path.parent.name}/{path.name}", path))
        for source, path in candidates:
            try:
                value = parse_temperature_celsius(path.read_text(encoding="utf-8"))
            except OSError:
                continue
            if value is not None:
                return {
                    "available": True,
                    "celsius": value,
                    "source": source,
                    "reason": None,
                }
        return {
            "available": False,
            "celsius": None,
            "source": None,
            "reason": "temperature_sensor_unavailable",
        }

    def _throttling(self) -> dict[str, Any]:
        executable = self.which_func("vcgencmd")
        if not executable:
            return {
                "available": False,
                "raw": None,
                "flags": [],
                "current": None,
                "occurred": None,
                "reason": "vcgencmd_unavailable",
            }
        try:
            completed = self.run_command(
                [executable, "get_throttled"],
                capture_output=True,
                text=True,
                timeout=float(
                    getattr(self.settings, "service_status_timeout_seconds", 3.0)
                ),
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return {
                "available": False,
                "raw": None,
                "flags": [],
                "current": None,
                "occurred": None,
                "reason": "vcgencmd_failed",
            }
        if int(getattr(completed, "returncode", 1)) != 0:
            return {
                "available": False,
                "raw": None,
                "flags": [],
                "current": None,
                "occurred": None,
                "reason": "vcgencmd_failed",
            }
        parsed = parse_throttled(str(getattr(completed, "stdout", "")))
        if parsed is None:
            return {
                "available": False,
                "raw": None,
                "flags": [],
                "current": None,
                "occurred": None,
                "reason": "vcgencmd_unparseable",
            }
        return parsed

    def _network(self) -> dict[str, Any]:
        net_dir = self.sys_root / "class" / "net"
        try:
            entries = sorted(path for path in net_dir.iterdir() if path.is_dir())
        except OSError:
            entries = []
        if not entries:
            return {
                "available": False,
                "interfaces": [],
                "reason": "network_interfaces_unavailable",
            }
        interfaces: list[dict[str, Any]] = []
        for entry in entries:
            state = "unknown"
            try:
                state = (entry / "operstate").read_text(
                    encoding="utf-8", errors="replace"
                ).strip().lower() or "unknown"
            except OSError:
                state = "unknown"
            interfaces.append(
                {
                    "name": entry.name,
                    "state": state,
                    "up": state == "up",
                }
            )
        return {"available": True, "interfaces": interfaces, "reason": None}

    def _backend(self, now: datetime) -> dict[str, Any]:
        database_ok = bool(self.database and self.database.ping())
        auth_ok = bool(getattr(self.settings, "auth_configured", False))
        provider_ok = bool(getattr(self.settings, "provider_configured", False))
        reasons: list[str] = []
        if not database_ok:
            reasons.append("database_unavailable")
        if not auth_ok:
            reasons.append("auth_not_configured")
        if not provider_ok:
            reasons.append("provider_not_configured")
        uptime = max(0, int((now - self.started_at).total_seconds()))
        return {
            "status": "ok" if not reasons else "degraded",
            "version": __version__,
            "started_at": self.started_at.isoformat(),
            "uptime_seconds": uptime,
            "bind_host": str(getattr(self.settings, "host", "127.0.0.1")),
            "bind_port": int(getattr(self.settings, "port", 8000)),
            "database_ok": database_ok,
            "auth_configured": auth_ok,
            "provider_configured": provider_ok,
            "scheduler_enabled": bool(
                getattr(self.settings, "scheduler_enabled", False)
            ),
            "reasons": reasons,
        }

    def _service(self) -> dict[str, Any]:
        service_name = str(getattr(self.settings, "service_name", "athena.service"))
        base: dict[str, Any] = {
            "name": service_name,
            "available": False,
            "load_state": None,
            "active_state": None,
            "sub_state": None,
            "unit_file_state": None,
            "main_pid": None,
            "active_enter_timestamp": None,
            "active_exit_timestamp": None,
            "restarts": None,
            "reason": None,
        }
        executable = self.which_func("systemctl")
        if not executable:
            base["reason"] = "systemctl_unavailable"
            return base
        properties = (
            "LoadState,ActiveState,SubState,UnitFileState,MainPID,"
            "ActiveEnterTimestamp,ActiveExitTimestamp,NRestarts"
        )
        try:
            completed = self.run_command(
                [
                    executable,
                    "show",
                    service_name,
                    "--no-pager",
                    f"--property={properties}",
                ],
                capture_output=True,
                text=True,
                timeout=float(
                    getattr(self.settings, "service_status_timeout_seconds", 3.0)
                ),
                check=False,
            )
        except subprocess.TimeoutExpired:
            base["reason"] = "systemctl_timeout"
            return base
        except (OSError, subprocess.SubprocessError):
            base["reason"] = "systemctl_failed"
            return base
        if int(getattr(completed, "returncode", 1)) != 0:
            base["reason"] = "systemctl_failed"
            return base
        parsed = parse_systemctl_show(str(getattr(completed, "stdout", "")))
        load_state = parsed.get("LoadState") or "unknown"
        active_state = parsed.get("ActiveState") or "unknown"
        base.update(
            {
                "available": True,
                "load_state": load_state,
                "active_state": active_state,
                "sub_state": parsed.get("SubState") or "unknown",
                "unit_file_state": parsed.get("UnitFileState") or None,
                "main_pid": _nullable_int(parsed.get("MainPID")),
                "active_enter_timestamp": parsed.get("ActiveEnterTimestamp") or None,
                "active_exit_timestamp": parsed.get("ActiveExitTimestamp") or None,
                "restarts": _nullable_int(parsed.get("NRestarts")),
                "reason": "unit_not_found" if load_state == "not-found" else None,
            }
        )
        return base

    def _database(self) -> dict[str, Any]:
        expected = max((migration.version for migration in MIGRATIONS), default=0)
        available = bool(self.database and self.database.ping())
        if not available:
            return {
                "available": False,
                "schema_version": None,
                "expected_schema_version": expected,
                "size_bytes": None,
                "reason": "database_unavailable",
            }
        schema_version = self.database.schema_version()
        try:
            size_bytes = self.database.path.stat().st_size
        except OSError:
            size_bytes = None
        return {
            "available": True,
            "schema_version": schema_version,
            "expected_schema_version": expected,
            "size_bytes": size_bytes,
            "reason": None,
        }

    def _backups(self, now: datetime) -> dict[str, Any]:
        return backup_status(
            Path(getattr(self.settings, "backup_dir", Path("backups"))),
            stale_after_hours=int(getattr(self.settings, "backup_stale_hours", 48)),
            now=now,
        )

    def _wake_word(self) -> dict[str, Any]:
        if self.wake_word is not None:
            try:
                return self.wake_word.status()
            except Exception:
                pass
        return {
            "implemented": False,
            "enabled": bool(getattr(self.settings, "wake_word_enabled", False)),
            "listening": False,
            "status": "deferred",
            "reason": "wake_word_runtime_deferred",
            "candidate": "openWakeWord",
            "extension_point": "backend.app.wake_word.WakeWordDetector",
            "evaluation_document": "docs/wake-word-evaluation.md",
        }

    def _restart(self) -> dict[str, Any]:
        service_name = str(getattr(self.settings, "service_name", "athena.service"))
        return {
            "allowed": False,
            "requires_confirmation": True,
            "service": service_name,
            "reason": "restart_disabled",
            "manual_command": f"sudo systemctl restart {service_name}",
        }
