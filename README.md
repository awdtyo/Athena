# ATHENA

ATHENA is a zero-cost, local-first personal AI assistant. The stack is a React + TypeScript dashboard, a FastAPI backend, and local SQLite persistence. `AGENTS.md` and `PROJECT_SPEC.md` define the project rules and requirements.

## Status

Phase 8 — wake word, system monitoring and reliability builds on the Phase 7 backend/dashboard (chat, routing, memory, voice, tasks/reminders/briefings, research, allowlisted files, tool approvals and Google integration) with read-only host monitoring (`GET /system/status`), a System dashboard page, an opt-in storage mount guard for production startup, bounded log rotation and low-disk protection, tested SQLite backup/restore scripts, and hardened systemd unit templates. Dashboard-triggered service restarts are disabled by default and always refused by the backend (`403 restart_disabled`); restart manually over SSH. Wake-word runtime is explicitly deferred with a documented evaluation and a clean backend extension point; ATHENA does not listen to a microphone in the background. Pi deployment, systemd installation and backup/restore commands are documented for manual review in `docs/pi-deployment.md`; no Pi commands, privileged changes, systemd installation or mount/fstab/firewall/Tailscale changes were executed during implementation. Phase 8 is implemented and awaiting review; onboarding, profile/settings, Telegram, GitHub and computer control are not implemented. Earlier Phase 7 details remain in `docs/google-oauth-setup.md` and the component READMEs.

## Repository layout

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI backend, SQLite persistence, auth, chat/routing, memory, voice, productivity, research, file parsing, tool approvals, Google integration adapters/OAuth and Phase 8 monitoring/backup/mount-guard/wake-word extension modules |
| `dashboard/` | Canonical React + TypeScript dashboard for chat, voice, tasks, research, files, memory, Google integrations, routing and System monitoring |
| `config/` | Non-secret configuration and templates |
| `data/` | Local runtime data; `memory/` and `conversations/` contents are gitignored |
| `logs/` | Runtime logs; contents are gitignored |
| `scripts/` | Local development and maintenance scripts, including SQLite backup/restore scripts |
| `backups/` | Local backups; contents are gitignored |
| `deploy/` | systemd unit templates for Pi deployment (`athena.service`, optional backup service/timer); not installed automatically |
| `docs/` | Project documentation |

The project is developed on the laptop but must respect Raspberry Pi deployment constraints. The intended Pi location is `/mnt/seafile/athena`, which avoids filling the Pi's root filesystem. Code will be copied to the Pi after development; do not assume a terminal command runs on the Pi.

## Local files

- Copy `.env.example` to `.env` and fill in local values. `.env` is gitignored; never commit secrets.
- Do not commit databases, logs, backups, caches, or dependency/build artifacts.
- See `docs/development-layout.md` for directory purposes and laptop-side vs Pi-side command checks.
- For local development, start the backend on `127.0.0.1:8000`, add the exact dashboard origin (`http://127.0.0.1:5173` for dev, `http://127.0.0.1:4173` for preview) to `ATHENA_ALLOWED_ORIGINS`, then run `cd dashboard && npm install && npm run dev`. See `dashboard/README.md` for demo mode, scripts and tests.
- For phone/laptop access over the internet without router port forwarding, use private Tailscale HTTPS (Tailscale Serve). Keep `ATHENA_HOST=127.0.0.1`, set the exact MagicDNS hostname in `ATHENA_ALLOWED_HOSTS` and the HTTPS origins in `ATHENA_ALLOWED_ORIGINS`, set `ATHENA_SESSION_COOKIE_SECURE=true`, point `VITE_ATHENA_API_BASE_URL` at the HTTPS API URL, and follow the commands in `backend/README.md` and `dashboard/README.md`. Tailscale Funnel/public exposure is not enabled and requires explicit approval.
- Voice push-to-talk requires an explicit microphone click and a browser secure context: `http://127.0.0.1` locally or private HTTPS via Tailscale Serve on phones/laptops. Speech credentials stay in the backend `.env`; the browser holds no speech provider keys. Text chat remains available when voice providers are not configured. See `backend/README.md` and `dashboard/README.md` for voice configuration, privacy notes and manual checks.
- The voice pipeline adds no Pi-specific audio packages or dedicated microphone requirement: capture and playback stay in the browser, and the backend forwards uploaded audio to the configured cloud STT/TTS provider. Laptop and Pi install/test commands remain in `backend/README.md` and `docs/development-layout.md`.
- Local file intelligence is disabled until `ATHENA_FILE_ALLOWED_ROOTS` lists one or more absolute directories (separated by `os.pathsep`). Only files inside those roots are readable; original files are never modified. External document summarization requires explicit per-request consent (`confirm_external: true`) and processed-record deletion requires confirmation (`confirm: true`).
- Web research requires a configured Tavily or Brave key for search. Opening/reading pages uses SSRF-safe public HTTP(S) checks and stores extracted text locally; synthesis uses only successfully fetched sources and treats their content as untrusted. Review the provider privacy notes in `backend/README.md` before sending search queries.
- Google integration is disabled by default (`ATHENA_GOOGLE_ENABLED=false`). Follow `docs/google-oauth-setup.md` to create a Google Cloud **Web application** OAuth client, configure the exact HTTPS redirect URI (for example via private Tailscale Serve to the loopback backend), and set client credentials in `.env` only. Gmail, Calendar, Classroom, Drive/Docs and Google Tasks read access is opt-in per service; Classroom is read-only; all write features are disabled by default and require separate opt-in plus exact approval. Tokens are stored in a protected gitignored file, never in SQLite, logs, API responses or the browser.
- Phase 8 system monitoring is read-only (`GET /system/status` and the dashboard System page). Missing sensors, mounts, commands or service state are shown as unavailable with safe reasons instead of estimated values. Demo mode shows clearly synthetic metrics. Service restart is disabled by default and has no backend subprocess path; use `sudo systemctl restart athena.service` over SSH manually.
- Production Pi deployment templates live in `deploy/systemd/`. The production unit uses the unprivileged `athena` user, waits for `/mnt/seafile`, enables the storage mount guard, bounds restart attempts and limits writable paths. Read `docs/pi-deployment.md` and review every command before running anything on the Pi. Do not edit `/etc/fstab`, mount units, firewall or Tailscale ACLs as part of this project.
- Backups are manual unless the optional timer units are installed after review: `.venv/bin/python scripts/backup_sqlite.py --database data/athena.db --backup-dir backups --keep 14 --min-free-bytes 268435456`. Restore verifies the checksum and integrity and only writes to a new separate location with `scripts/restore_sqlite.py`; it never overwrites an existing database. See `docs/pi-deployment.md` for Pi-side commands and disk/safe-shutdown guidance.
- Wake-word runtime is deferred in Phase 8. ATHENA does not capture microphone audio in the background; `backend/app/wake_word.py` is the extension point and `docs/wake-word-evaluation.md` records the candidate comparison, browser/mobile limitations and future Pi benchmark criteria. Setting `ATHENA_WAKE_WORD_ENABLED=true` does not start listening.
