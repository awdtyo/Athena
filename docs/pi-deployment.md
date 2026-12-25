# Raspberry Pi Deployment and Reliability Guide

This guide covers the Phase 8 Raspberry Pi deployment, read-only monitoring, storage mount guard, log protection and SQLite backup/restore procedures for ATHENA.

> **Manual review required:** No privileged command, systemd installation, Pi SSH command, mount/fstab change, firewall change or Tailscale ACL change was run while implementing Phase 8. Every command below is for Aditya to review and run manually on the Pi. Do not change `/etc/fstab`, mount units, firewall rules or Tailscale ACLs as part of this project.

## Assumptions

- ATHENA lives at `/mnt/seafile/athena` on the Pi.
- `/mnt/seafile` is already provided by the existing Seafile/network mount setup. This project does not create, modify or repair that mount.
- The backend listens on `127.0.0.1:8000` by default. Remote access should continue to use private Tailscale Serve HTTPS in front of loopback; do not enable Tailscale Funnel or router port forwarding.
- A dedicated unprivileged system user `athena` owns the runtime data/log/backup directories.
- The production systemd unit sets `ATHENA_REQUIRE_STORAGE_MOUNT=true` and points data, logs and backups at `/mnt/seafile/athena`.
- The dashboard is built separately as documented in `dashboard/README.md`; the optional `athena-dashboard.service` unit in `deploy/systemd/` serves the production build with Python's static HTTP server on `127.0.0.1:4173` behind Tailscale Serve.

## Pi-side preflight (run over SSH on the Pi)

Confirm the host, mount and free space before doing anything:

```bash
hostname
pwd
findmnt -T /mnt/seafile
df -h / /mnt/seafile
systemctl --version | head -n 1
```

Expected: `/mnt/seafile` is a separate mounted filesystem with enough free space, and the Pi has systemd. If `/mnt/seafile` is missing or is actually the root filesystem, stop and review the mount setup manually. Do not edit `/etc/fstab` or mount units without a separate approved change.

## Install the service manually (Pi-side)

Review the unit file first:

```bash
cd /mnt/seafile/athena
cat deploy/systemd/athena.service
cat deploy/systemd/athena-backup.service
cat deploy/systemd/athena-backup.timer
```

Create the dedicated unprivileged user and review ownership. These commands are examples for manual execution, not something the project runs:

```bash
sudo useradd --system --home-dir /var/lib/athena --create-home --shell /usr/sbin/nologin athena
sudo chown -R athena:athena /mnt/seafile/athena/data /mnt/seafile/athena/logs /mnt/seafile/athena/backups
```

Make sure the `athena` user can read the checkout at `/mnt/seafile/athena` and its `.venv`. Do not make the Seafile mount world-writable.

Set up the Pi environment in `/mnt/seafile/athena/.env` (never commit it, never paste secrets into chat). At minimum configure the auth password hash, provider key and production paths. The systemd unit also supplies:

- `ATHENA_REQUIRE_STORAGE_MOUNT=true`
- `ATHENA_STORAGE_MOUNT_PATH=/mnt/seafile`
- `ATHENA_DATA_DIR=/mnt/seafile/athena/data`
- `ATHENA_LOG_DIR=/mnt/seafile/athena/logs`
- `ATHENA_BACKUP_DIR=/mnt/seafile/athena/backups`

Install and start the unit after reviewing the output of `systemd-analyze verify`:

```bash
sudo install -m 0644 deploy/systemd/athena.service /etc/systemd/system/athena.service
sudo systemd-analyze verify /etc/systemd/system/athena.service
sudo systemctl daemon-reload
sudo systemctl enable --now athena.service
systemctl status athena.service --no-pager
journalctl -u athena.service -n 100 --no-pager
```

Check the actual listening address from the Pi (loopback is expected):

```bash
ss -ltnp | grep 8000
```

The unit uses `User=athena`, `Group=athena`, `RequiresMountsFor=/mnt/seafile`, `Restart=on-failure`, `RestartSec=5`, `StartLimitIntervalSec=300`, `StartLimitBurst=5`, `KillSignal=SIGTERM`, `TimeoutStopSec=20`, `UMask=0077`, `NoNewPrivileges=true`, `PrivateTmp=true`, `ProtectHome=true`, `ProtectSystem=strict` and explicit `ReadWritePaths` for data/logs/backups/credentials. Ensure `credentials/` exists and is owned by the service user with mode `0700` so the dashboard can save the custom OpenAI-compatible provider key.

## Optional dashboard service

The dashboard is separate static output. Build it on the laptop (or another machine) and copy `dist/` to the Pi; Vite 8's Rolldown native binary can fail with `Illegal instruction` on Raspberry Pi 4 Cortex-A72 because it requires ARMv8.1 instructions. The included unit serves `dist/` with Python's static HTTP server on loopback port 4173 (put it behind Tailscale Serve like the backend):

```bash
# On the laptop, from the repository root
cd dashboard
VITE_ATHENA_API_BASE_URL=https://<your-pi-magicdns-name>.ts.net npm run build
rsync -az --delete dist/ <user>@<pi-host>:/mnt/seafile/athena/dashboard/dist/

# On the Pi
cd /mnt/seafile/athena
sudo install -m 0644 deploy/systemd/athena-dashboard.service /etc/systemd/system/athena-dashboard.service
# If the service runs as a different user (for example theoad), set User/Group to match:
# sudo sed -i 's/^User=.*/User=theoad/; s/^Group=.*/Group=theoad/' /etc/systemd/system/athena-dashboard.service
sudo systemd-analyze verify /etc/systemd/system/athena-dashboard.service
sudo systemctl daemon-reload
sudo systemctl enable --now athena-dashboard.service
systemctl status athena-dashboard.service --no-pager
```

The unit runs `/mnt/seafile/athena/.venv/bin/python -m http.server 4173 --bind 127.0.0.1 --directory /mnt/seafile/athena/dashboard/dist`. After updating the dashboard files, run `sudo systemctl restart athena-dashboard.service`. The server binds to `127.0.0.1:4173`; check with `ss -ltnp | grep 4173`.

## Storage mount guard

The production unit sets `ATHENA_REQUIRE_STORAGE_MOUNT=true`. Before logging is configured or SQLite is opened, the backend checks:

1. A storage mount path is configured and absolute.
2. The directory exists.
3. The path exactly matches a mount point in `/proc/self/mountinfo` (not merely a subdirectory of another mount).
4. The mount point is writable.
5. `data_dir`, `log_dir` and `backup_dir` resolve inside that mount.

If any check fails, startup exits with code `3` and a safe code such as `storage_mount_missing`, `storage_mount_not_mounted`, `storage_mount_not_writable` or `storage_path_outside_mount`. No log file or SQLite database is created on the root filesystem. The systemd unit also declares `RequiresMountsFor=/mnt/seafile` so systemd waits for the mount before starting the service.

Development on the laptop leaves `ATHENA_REQUIRE_STORAGE_MOUNT=false` so local development does not depend on `/mnt/seafile`.

## Logging, rotation and disk protection

- Logs are JSON lines with request IDs and secret redaction.
- Logs go to stderr (captured by journald under systemd) and, when file logging is enabled, to `ATHENA_LOG_DIR/athena.log`.
- File logging uses `RotatingFileHandler`: `ATHENA_LOG_MAX_BYTES` (default 5 MiB) and `ATHENA_LOG_BACKUP_COUNT` (default 3), so total log files stay bounded to roughly four files.
- Before writing files, the backend checks free space on the log filesystem. If free space is at or below `ATHENA_DISK_MIN_FREE_BYTES` (default 256 MiB) or the log disk cannot be read, file logging is skipped with a `file_logging_disabled` message (reason `low_disk_space` or `log_disk_unavailable`) and stderr logging continues.
- Disk usage thresholds default to warning at 85% and critical at 95%, with a 256 MiB minimum free-space floor. They are reported by `/system/status` and the dashboard System page.

If the System page reports a disk warning or critical state, inspect first instead of deleting data blindly:

```bash
df -h / /mnt/seafile
du -sh /mnt/seafile/athena/data /mnt/seafile/athena/logs /mnt/seafile/athena/backups
journalctl -u athena.service -n 100 --no-pager
```

Safe guidance:

- Do not pull power from the Pi while SQLite is running.
- Stop ATHENA cleanly before unmounting or powering off: `sudo systemctl stop athena.service`.
- Prefer `sudo systemctl poweroff` over cutting power, especially with the database on storage.
- Never delete the live database to free space. If cleanup is needed, review old backups/logs manually and keep at least one verified recent backup.
- If the data mount disappears, do not recreate `/mnt/seafile/athena` on the root filesystem as a workaround; fix the mount through your normal manual process.

## Backup and restore (manual)

Backups are created with SQLite's online backup API, verified with `PRAGMA integrity_check`, written atomically to a separate backup directory, given `0600` permissions, and accompanied by a `.sha256` sidecar. The backup directory must differ from the live database directory, and the script refuses to run if free space would drop below the configured reserve. Old backups and sidecars are pruned by retention count.

Manual backup on the Pi:

```bash
cd /mnt/seafile/athena
.venv/bin/python scripts/backup_sqlite.py \
  --database /mnt/seafile/athena/data/athena.db \
  --backup-dir /mnt/seafile/athena/backups \
  --keep 14 \
  --min-free-bytes 268435456
ls -l /mnt/seafile/athena/backups
```

Manual restore test to a separate location (never overwrites an existing file):

```bash
cd /mnt/seafile/athena
.venv/bin/python scripts/restore_sqlite.py \
  --backup /mnt/seafile/athena/backups/athena-YYYYMMDDTHHMMSSZ.db \
  --target /mnt/seafile/athena-restore-test/athena.db
.venv/bin/python -c "import sqlite3; c=sqlite3.connect('/mnt/seafile/athena-restore-test/athena.db'); print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()"
```

Replace the illustrative backup filename with an actual file from `ls`. The restore script verifies the checksum sidecar and SQLite integrity before writing; it rejects tampered backups, missing sidecars and existing targets. Review and clean up the temporary restore test directory manually after verification.

Optional daily backup timer units are included in `deploy/systemd/` but are **not installed** by the project. After manual review, they can be installed with:

```bash
cd /mnt/seafile/athena
sudo install -m 0644 deploy/systemd/athena-backup.service /etc/systemd/system/athena-backup.service
sudo install -m 0644 deploy/systemd/athena-backup.timer /etc/systemd/system/athena-backup.timer
sudo systemctl daemon-reload
sudo systemctl enable --now athena-backup.timer
systemctl list-timers athena-backup.timer --no-pager
```

The timer runs daily at 03:30 with `Persistent=true`, a randomized delay up to 15 minutes, `User=athena`, and keeps 14 backups with a 256 MiB free-space reserve.

## Personal document library (uploads)

Uploaded documents live in the managed library configured by `ATHENA_UPLOAD_DIR`. By default this is `ATHENA_DATA_DIR/uploads`, which on the Pi resolves to `/mnt/seafile/athena/data/uploads`. Keep it outside `ATHENA_FILE_ALLOWED_ROOTS` (startup rejects an upload directory inside an allowlisted root). The systemd unit already allows writes under `/mnt/seafile/athena/data`, so the default path needs no unit change; a custom upload directory outside `data/` would also need a `ReadWritePaths=` entry.

Configuration (also documented in `.env.example`):

- `ATHENA_UPLOAD_DIR`: managed storage directory (default `<ATHENA_DATA_DIR>/uploads`).
- `ATHENA_UPLOAD_MAX_BYTES`: per-file limit, default 25 MiB.
- `ATHENA_UPLOAD_LIBRARY_QUOTA_BYTES`: total library quota, default 512 MiB (range 1 MiB–10 GiB; on the Pi 500 MiB–1 GiB is recommended).
- `ATHENA_UPLOAD_CHUNK_CHARS` / `ATHENA_UPLOAD_CHUNK_OVERLAP_CHARS`: local chunk size and overlap for `document_chunks` / FTS5 search; overlap must be smaller than chunk size.
- `ATHENA_UPLOAD_MAX_CHUNKS_PER_DOCUMENT`: cap on indexed chunks per document.
- `ATHENA_UPLOAD_ALLOWED_EXTENSIONS`: comma-separated allowlist (PDF, DOCX, Markdown, TXT/log, CSV/TSV, XLSX, PPTX, IPYNB). Macro-enabled and unsafe variants are rejected.
- `ATHENA_UPLOAD_INGEST_POLL_SECONDS`: polling interval for the single local ingestion worker.

Processing is durable and single-flight on the Pi: uploads are recorded in SQLite, processed one at a time by a background worker, and never make network calls during automatic parsing or analysis. Interrupted uploads are recovered as failed on startup. Scan-only PDFs are marked `needs_ocr`.

Backups: `scripts/backup_sqlite.py` backs up the SQLite database (including upload metadata, extracted text, chunks and FTS5 index), not the original upload files. Back up the upload directory separately with the same cadence, for example:

```bash
rsync -a --delete /mnt/seafile/athena/data/uploads/ /mnt/seafile/athena/backups/uploads/
```

Restore the database and upload directory together so stored originals match their metadata. Deleting an upload through the dashboard removes its original, extracted text, chunks and search index entries.

Pi resource notes: keep one ingestion worker (the default), prefer the 500 MiB–1 GiB quota, and avoid uploading very large PDFs/spreadsheets over Tailscale in one batch. The worker bounds extracted text, table rows and chunk counts; still check `df -h /mnt/seafile` and `journalctl -u athena.service` if processing slows down. Never build the Vite dashboard on the Pi; build on the laptop and copy `dist/` as described above.

## Monitoring behavior

The authenticated dashboard calls `GET /system/status`. Monitoring is read-only and uses:

- `/proc/stat` and `/proc/meminfo` for CPU and memory.
- `/proc/self/mountinfo` and filesystem statistics for `/` and `/mnt/seafile`; each disk reports exists/mounted/writable and `ok`/`warning`/`critical`/`unavailable`.
- `/sys/class/thermal` for temperature where a sensor is present.
- `/sys/class/net` for local interface states.
- Fixed-argument `vcgencmd get_throttled` on Raspberry Pi when available.
- A narrow fixed-argument `systemctl show` query for the configured `athena.service` status.
- SQLite schema version/size and backup directory status (`ok`, `stale`, `missing` or `unavailable`).
- Wake-word status, which reports `deferred` and `listening: false` in Phase 8.

Missing files, commands, sensors, mounts or timeouts are returned with `available: false` and a safe reason; values are never estimated or fabricated. No shell is invoked and no arbitrary command input is accepted. Backend errors/readiness, database schema, service state and backup freshness are reported separately.

The dashboard System page refreshes every 10 seconds while visible, shows a stale warning when a snapshot is older than `ATHENA_MONITORING_STALE_SECONDS` (default 30 seconds), keeps prior metrics visible if a refresh fails, and marks demo-mode values as synthetic. Dashboard-triggered service restarts are disabled by default: `POST /system/restart` always refuses with `403 restart_disabled` and never executes a subprocess. Restart manually over SSH with:

```bash
sudo systemctl restart athena.service
systemctl status athena.service --no-pager
```

## Phase 8 offline validation

The laptop-side offline tests cover metric parsing and unavailable states, mount-not-ready startup (no logs/database created), backup/restore/retention/checksum/CLI behavior, log rotation and low-disk suppression, systemd unit contents, permission checks, disabled restart behavior, API authentication/redaction and deferred wake-word behavior. Real Pi readings, systemd installation and live Pi backup/restore remain manual Pi-side checks because this host is the laptop and `/mnt/seafile` is not present here.
