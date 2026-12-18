# ATHENA

ATHENA is a zero-cost, local-first personal AI assistant. The stack is a React + TypeScript dashboard, a FastAPI backend, and local SQLite persistence. `AGENTS.md` and `PROJECT_SPEC.md` define the project rules and requirements.

## Status

Phase 4 — the FastAPI backend provides authenticated streaming chat, deterministic model routing, an application-owned identity (`config/identity.yaml`) and persistent SQLite long-term memory with provenance, corrections, history, search, deletion and export. The React + TypeScript dashboard under `dashboard/` includes the Chat, Intelligence and Memory views. Phase 5 has not started. See `backend/README.md` and `dashboard/README.md` for setup, configuration, API endpoints and test commands.

## Repository layout

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI backend, SQLite persistence, auth and Groq chat adapter |
| `dashboard/` | Canonical React + TypeScript dashboard for authenticated streaming chat |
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
