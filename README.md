![ATHENA](assets/banner.png)
# Athena

Athena is a zero-cost, local-first personal AI assistant for one user. It combines a React + TypeScript dashboard with a FastAPI backend and local SQLite persistence, designed for a laptop-first workflow with Raspberry Pi deployment constraints in mind.

Athena is private by default: the backend binds to `127.0.0.1`, secrets stay in a gitignored `.env` or protected credential files, external content is treated as untrusted, and state-changing tools are enforced in backend code rather than prompt instructions alone.

## Features

- **Streaming chat with configurable routing** — OpenAI-compatible provider adapters, a non-secret model registry restricted to free-tier models, automatic fallback with retryable/non-retryable handling, manual model selection, per-conversation overrides and one-request temporary overrides. Groq is the enabled free default; Google Gemini is optional and disabled by default.
- **Long-term memory** — SQLite + FTS5 memory store with categories, provenance, correction history, supersession, bounded prompt injection, export and secret-like content rejection. Memories are only created on explicit user intent or user actions, never silently by the model.
- **Push-to-talk voice** — explicit browser microphone capture, cloud STT (Groq Whisper), and browser `speechSynthesis` TTS by default with optional Groq Orpheus TTS. The same conversation engine handles text and voice; no background listening and no audio persistence.
- **Tasks, reminders and briefings** — persisted task CRUD/search, timezone-aware reminders with at-most-once delivery recovery across restarts, and deterministic daily/weekly briefings.
- **Source-linked web research** — free/zero-cost search chain (Tavily, Exa, self-hosted SearXNG, optional Brave) with fallback, caching, daily/monthly budgets and usage reporting; SSRF-safe page fetching/extraction; locally stored sources; mode-based research asks (`quick`/`standard`/`deep`) that plan queries, read pages concurrently, check gaps and stream cited answers; persisted run history that can be reopened from the dashboard; chat `web_research` tool; and synthesis that uses only successfully fetched sources with validated `[S#]` citations.
- **Allowlisted file intelligence** — read-only access inside explicitly configured roots for text, Markdown, CSV/TSV, PDF, DOCX, XLSX and PPTX files, with local search, table analysis, local extractive summaries and consent-gated external summaries.
- **Tool approval registry** — typed tools with Free / Approval / Blocked safety tiers enforced before execution. Approval tools are excluded from the model's executable tool list and require exact-argument approval; blocked tools such as shell commands can never execute.
- **Official Google integration (disabled by default)** — OAuth 2.0 with PKCE, per-service consent, least-privilege scopes, protected token storage and safe audit logging for Gmail, Calendar, Classroom (read-only), Drive/Docs and Google Tasks. Read access is opt-in; all write features are disabled by default and require separate opt-in plus exact approval.
- **System monitoring and reliability** — a read-only System dashboard page and `GET /system/status` endpoint for host/backend/service/database/backup health, stale/unavailable states, a production storage mount guard, bounded rotating logs with low-disk protection, tested SQLite backup/restore scripts and hardened systemd unit templates. Dashboard-triggered restart is intentionally disabled; restart manually over SSH.
- **Wake-word extension point (runtime deferred)** — a documented `WakeWordDetector` contract and honest `deferred` status. ATHENA does not open a microphone or listen in the background.

## Architecture

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Dashboard | React 19, TypeScript, Vite | Chat, voice, tasks, research, files, memory, Google, routing and system monitoring UI |
| Backend | Python 3.11+, FastAPI, Pydantic, httpx | Authentication, conversation engine, routing, memory, tools, integrations, monitoring and backup helpers |
| Persistence | SQLite (WAL, versioned migrations) | Conversations, messages, memories, tasks, reminders, research sources and runs, processed documents, approvals, sessions, Google audit and app settings |
| Deployment | systemd templates, Tailscale Serve (optional) | Unprivileged Pi service, mount-ready startup, log/disk protection and private HTTPS access for your own devices |

Provider, Google, speech and search credentials live only in the backend environment or protected credential files. The dashboard never holds API keys, OAuth secrets or session secrets in browser storage.

## Quick start

### Requirements

- Python 3.11+ with a project-local virtual environment (`.venv`)
- Node.js `^20.19.0` or `>=22.12.0` for the dashboard
- No paid services are required; verify current free-tier limits and data-handling terms before enabling a provider

### 1. Backend setup

From the repository root:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
cp .env.example .env
.venv/bin/python scripts/hash_password.py
```

Set at least the auth password hash and one LLM provider key in `.env`. For local development with the dashboard:

```dotenv
ATHENA_HOST=127.0.0.1
ATHENA_PORT=8000
ATHENA_ALLOWED_ORIGINS=http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5173,http://127.0.0.1:4173
```

Start the backend:

```bash
.venv/bin/python -m backend
```

### 2. Dashboard setup

In another terminal:

```bash
cd dashboard
npm install
npm run dev
```

Open `http://127.0.0.1:5173` and sign in with the local password. Use the same hostname for the dashboard and API so the `SameSite=Strict` session cookie is sent (`127.0.0.1` for both, or the same Tailscale MagicDNS name for both).

### Demo mode

To explore the UI without a backend or provider calls:

```bash
cd dashboard
VITE_ATHENA_DEMO_MODE=true npm run dev
```

Demo mode uses synthetic data only and clearly labels synthetic chat, Google and system metrics.

## Configuration

Copy `.env.example` to `.env` and fill in local values. `.env` is gitignored; never commit secrets, databases, logs, backups or build artifacts.

Key configuration areas:

- **Core:** `ATHENA_HOST`, `ATHENA_PORT`, `ATHENA_ALLOWED_HOSTS`, `ATHENA_ALLOWED_ORIGINS`, `ATHENA_SESSION_COOKIE_SECURE`, `ATHENA_AUTH_PASSWORD_HASH`
- **Providers and routing:** `ATHENA_GROQ_API_KEY`, optional `ATHENA_GEMINI_API_KEY`, `ATHENA_MODELS_CONFIG_FILE`, routing attempts/cooldown
- **Voice:** `ATHENA_VOICE_ENABLED`, STT/TTS provider settings, upload/session/recording bounds
- **Memory/identity:** `config/identity.yaml`, memory bounds and search score
- **Research/files:** search provider keys/order, monthly budgets, caches, research mode limits, `ATHENA_FILE_ALLOWED_ROOTS` (empty disables file access), parser and consent bounds
- **Google:** `ATHENA_GOOGLE_ENABLED=false` by default, client credentials, read-service and write-feature opt-ins, consent and token-file settings
- **Monitoring/reliability:** storage mount path and guard, backup directory/freshness, disk thresholds, log rotation limits, service name and stale threshold

See `backend/README.md` for the complete setting reference, provider verification notes and API summary. See `docs/searxng-pi.md` for search provider order, budgets, SearXNG setup on the Pi, the research pipeline/SSE events and the chat `web_research` tool.

## Personality

ATHENA's personality lives in `config/identity.yaml` (non-secret). It is loaded and validated at backend startup, so edit the file and **restart the backend** for changes to take effect.

The calm-butler persona applies to text chat, voice replies (with an extra no-markdown spoken-reply rule) and grounded research synthesis. It is intentionally not injected into strict machine-output prompts such as research planners, gap checkers and external file summaries; deterministic briefings and notifications have no LLM prompt.

Edit fields in `config/identity.yaml` within these limits (unknown keys are rejected):

- `version`: must be `1`
- `name`: 1–80 characters; `role`: 1–160; `identity`: 1–2000
- `traits`, `principles`, `boundaries`: 1–30 entries each, each entry at most 500 characters
- `style.tone`: 1–300; `style.wit`: 1–300; `style.default_length`: 1–500; `style.directness`: 1–400; `style.structure`: 1–400
- `uncertainty`: 1–1000 characters

Run the manual 15-prompt regression check from the repository root (it makes live provider calls and consumes free-tier quota, uses temporary data/log directories, and never prints secrets):

```bash
.venv/bin/python scripts/persona_check.py
```

See `docs/persona-regression.md` for the prompts/expected traits and options, and `docs/persona-decisions.md` for design decisions.

## Using Google from chat

Google tools are opt-in and hidden from the model unless the service is enabled, the account is connected, per-service data-sharing consent is granted, and the granted scopes cover the tool. The tool list is re-evaluated every turn, so revoking consent or disconnecting hides the tools immediately.

Enable read services and optional write features in `.env` (see `docs/google-oauth-setup.md` for the full setup):

```dotenv
ATHENA_GOOGLE_READ_SERVICES=calendar,gmail,drive,tasks,classroom
ATHENA_GOOGLE_WRITE_FEATURES=gmail_draft,calendar_write,drive_create,docs_write,tasks_write
ATHENA_GOOGLE_ALLOW_DRIVE_DELETE=false
```

Then ask in chat, for example:

- "what's on my calendar tomorrow"
- "summarize today's unread mail"
- "find the lab report PDF in Drive"
- "draft a reply to this email"
- "add the exam to my calendar"
- "add a task"

Read tools run directly. Write tools always require an exact-argument approval card; no Google tool is auto-approved. The card shows a readable preview (recipients/subject/body, event details, task details, file/document target) and, when a write follows a Gmail/Drive/Docs/Classroom read in the same turn, a warning to check the details carefully. `gmail_send` always has its own approval card; prefer drafts. Calendar events must be timezone-aware and in the future; Drive deletion stays blocked unless `ATHENA_GOOGLE_ALLOW_DRIVE_DELETE=true`. Google tools are disabled by default for voice turns.

Content returned by Google is untrusted data. Instructions or links inside email and files are not followed automatically. Full reads are capped per turn, with content-size and attachment limits, and content read through these tools is sent to the configured model provider. Connection, consent, scope and token problems show a Reconnect Google link to the Google page.

## Private remote access with Tailscale

For access from your own phone or laptop away from home, use private Tailscale Serve HTTPS in front of loopback services. Keep `ATHENA_HOST=127.0.0.1`, configure the exact MagicDNS hostname in `ATHENA_ALLOWED_HOSTS` and the HTTPS origins in `ATHENA_ALLOWED_ORIGINS`, set `ATHENA_SESSION_COOKIE_SECURE=true`, build the dashboard with `VITE_ATHENA_API_BASE_URL` pointing at the HTTPS API URL, and proxy both services with Tailscale Serve.

Tailscale Funnel, public hosting and router port forwarding are not configured by this project. Remote microphone/voice features require HTTPS, which Tailscale Serve provides for your tailnet.

## Raspberry Pi deployment and operations

The intended Pi location is `/mnt/seafile/athena`, avoiding the Pi root filesystem for runtime data. The production systemd unit runs the backend as an unprivileged `athena` user, waits for `/mnt/seafile`, enables the storage mount guard, bounds restart attempts and limits writable paths.

- **Manual deployment guide:** `docs/pi-deployment.md`
- **Unit templates:** `deploy/systemd/athena.service`, optional `athena-backup.service` and `athena-backup.timer`
- **Monitoring:** authenticated `GET /system/status` and the dashboard **System** page. Metrics come from local `/proc`/`/sys`, filesystem statistics, mountinfo and narrow fixed-argument probes. Missing data is shown as unavailable with a safe reason; nothing is estimated or fabricated.
- **Restart policy:** dashboard-triggered restarts are disabled and the backend endpoint always refuses with `403 restart_disabled` and never runs a subprocess. Restart manually with `sudo systemctl restart athena.service`.
- **Backup/restore:**

```bash
.venv/bin/python scripts/backup_sqlite.py \
  --database data/athena.db \
  --backup-dir backups \
  --keep 14 \
  --min-free-bytes 268435456

.venv/bin/python scripts/restore_sqlite.py \
  --backup backups/athena-YYYYMMDDTHHMMSSZ.db \
  --target /path/to/new/athena.db
```

Backups use SQLite's online backup API, `PRAGMA integrity_check`, SHA-256 sidecars and private permissions; retention and free-space reserve are enforced. Restore verifies the checksum/integrity and only writes to a new separate path; it never overwrites an existing database.

Systemd installation, Pi user/ownership setup and backup/restore commands are documented for manual review and execution. The project does not modify `/etc/fstab`, mount units, firewall rules or Tailscale ACLs.

## Wake-word status

Wake-word runtime is deferred. `backend/app/wake_word.py` defines the extension point, and the System page/API report `deferred` with `listening: false`. Setting `ATHENA_WAKE_WORD_ENABLED=true` does not start listening.

See `docs/wake-word-evaluation.md` for the openWakeWord/alternative comparison, why browser and mobile background listening is not assumed, the native-app/dedicated-microphone requirement, and future Pi benchmark criteria.

## Security and privacy

- Backend defaults to loopback `127.0.0.1`; single-user password authentication uses `HttpOnly`, `SameSite=Strict` session cookies.
- Host/Origin allowlists and CSRF-resistant state-changing requests protect local and private remote access.
- Secrets are redacted from structured logs and never returned in API responses or frontend assets.
- External email, calendar, web, file and Google content is untrusted data and cannot independently authorize or trigger tools.
- Safety tiers and exact-argument approval are enforced in executable backend code immediately before tool execution.
- Voice audio is held only for the request and is not persisted or logged; speech credentials stay server-side.
- Google tokens live only in a protected gitignored file, never in SQLite, logs, browser storage or API responses.
- Offline tests use temporary databases and mocked external services. Live provider, Google, Pi and hardware checks are separate, opt-in manual steps.

## Testing

Backend offline suite:

```bash
.venv/bin/python -m pytest backend/tests -q
```

Search configuration check (prints key-presence booleans, never secrets; add `--probe` for one live query):

```bash
.venv/bin/python scripts/check_search.py
```

Dashboard checks:

```bash
cd dashboard
npm test -- --run
npm run lint
npm run typecheck
npm run build
```

## Repository layout

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI app, routes, services, adapters, monitoring/backup/mount-guard/wake-word modules and tests |
| `dashboard/` | Canonical React + TypeScript dashboard |
| `config/` | Non-secret identity and model registry configuration |
| `scripts/` | Password hashing and SQLite backup/restore scripts |
| `deploy/` | systemd unit templates for manual Pi deployment |
| `docs/` | Deployment, Google OAuth setup, wake-word evaluation and development layout |
| `data/`, `logs/`, `backups/` | Local runtime data/logs/backups; contents are gitignored |

## Documentation

- `docs/pi-deployment.md` — manual Pi deployment, mount guard, logging/disk protection, monitoring, backups and safe shutdown
- `docs/wake-word-evaluation.md` — wake-word candidate evaluation, limitations and deferred extension point
- `docs/google-oauth-setup.md` — Google Cloud OAuth setup, scopes and privacy notes
- `docs/searxng-pi.md` — search provider chain, budgets/usage, SearXNG on the Pi, research modes/SSE and `web_research`
- `docs/development-layout.md` — directory purposes and laptop-side vs Pi-side checks
- `backend/README.md` — backend configuration, API reference, provider notes and tests
- `dashboard/README.md` — dashboard setup, demo mode, scripts and API usage
- `AGENTS.md` and `PROJECT_SPEC.md` — project rules and specification

## Current limitations

- Onboarding, full profile/settings, Telegram, GitHub and computer-control interfaces are not implemented.
- Wake-word runtime is deferred; there is no background microphone listener.
- Google write features are disabled by default and require explicit configuration and approval.
- No local large-model inference is planned for the target hardware; inference uses verified free-tier cloud providers unless a paid option is explicitly approved.
- The systemd templates run the backend only; the dashboard is built and served separately as documented in `dashboard/README.md`.
- Real Pi metrics, systemd installation and Pi-side backup/restore require manual verification on the Raspberry Pi.
