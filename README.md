# ATHENA

ATHENA is a zero-cost, local-first personal AI assistant. The planned stack is a React + TypeScript dashboard, a FastAPI backend, and local SQLite persistence. `AGENTS.md` and `PROJECT_SPEC.md` define the project rules and requirements.

## Status

Phase 1 — backend foundation and authenticated streaming text chat are implemented under `backend/`. The dashboard remains a scaffold. See `backend/README.md` for setup, configuration, API endpoints and test commands.

## Repository layout

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI backend, SQLite persistence, auth and Groq chat adapter |
| `dashboard/` | Canonical React + TypeScript dashboard (future implementation) |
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
