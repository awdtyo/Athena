# ATHENA

ATHENA is a zero-cost, local-first personal AI assistant. The stack is a React + TypeScript dashboard, a FastAPI backend, and local SQLite persistence. `AGENTS.md` and `PROJECT_SPEC.md` define the project rules and requirements.

## Status

Phase 7 — Google account integration builds on the Phase 6 backend/dashboard (chat, routing, memory, voice, tasks/reminders/briefings, research, allowlisted files and tool approvals) with official Google OAuth 2.0 and separate Gmail, Calendar, Classroom, Drive/Docs and Google Tasks adapters. It is disabled by default, read-only first (`calendar` is the default read service), and all write features are disabled by default behind separate per-feature opt-in plus exact approval. Tokens live only in a protected backend file; OAuth state/PKCE, per-service consent, scope checks and audit logging are enforced server-side. The dashboard adds a Google Integrations view for connection/OAuth status, scopes, consent, service checks, limits and recent actions. Phase 7 is implemented and awaiting review; onboarding, profile/settings, Telegram, GitHub and computer control are not implemented. See `docs/google-oauth-setup.md` for Google Cloud/Tailscale setup, exact scopes and limitations. The Google flow uses an approved Web application OAuth client with an HTTPS redirect URI (instead of the original `PROJECT_SPEC.md` Desktop-client wording) so a headless backend works with browser consent from the laptop or phone; this is documented as a Phase 7 deviation. See `backend/README.md` and `dashboard/README.md` for setup, configuration, provider/privacy notes, API endpoints and test commands.

## Repository layout

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI backend, SQLite persistence, auth, chat/routing, memory, voice, productivity, research, file parsing, tool approvals and Google integration adapters/OAuth |
| `dashboard/` | Canonical React + TypeScript dashboard for chat, voice, tasks, research, files, memory, Google integrations and routing |
| `config/` | Non-secret configuration and templates |
| `data/` | Local runtime data; `memory/` and `conversations/` contents are gitignored |
| `logs/` | Runtime logs; contents are gitignored |
| `scripts/` | Local development and maintenance scripts |
| `backups/` | Local backups; contents are gitignored |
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
