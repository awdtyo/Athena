# ATHENA

ATHENA is a zero-cost, local-first personal AI assistant. The stack is a React + TypeScript dashboard, a FastAPI backend, and local SQLite persistence. `AGENTS.md` and `PROJECT_SPEC.md` define the project rules and requirements.

## Status

Phase 5 — the FastAPI backend and React + TypeScript dashboard support authenticated streaming text chat, deterministic model routing, an application-owned identity (`config/identity.yaml`), persistent SQLite long-term memory, and browser push-to-talk voice with a modular STT → shared conversation engine → TTS pipeline. The dashboard includes Chat, Intelligence and Memory views plus voice controls with explicit recording, interruption/barge-in and pipeline states. Phase 5 is implemented and awaiting review; Telegram, Google, GitHub, computer control, profile/settings screens and other later-phase features are not implemented. See `backend/README.md` and `dashboard/README.md` for setup, configuration, voice provider notes, API endpoints and test commands.

## Repository layout

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI backend, SQLite persistence, auth, Groq chat adapter and voice pipeline/adapters |
| `dashboard/` | Canonical React + TypeScript dashboard for authenticated streaming chat and push-to-talk voice |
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
