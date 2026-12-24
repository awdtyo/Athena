# UX seamless run — progress

Branch: `ux/seamless` (never force-push). Resume from the first unfinished phase.

## Phase 0 — Capability inventory (complete)

Baseline (2026-12-24):
- Backend: `.venv/bin/python -m pytest backend/tests -q` → **313 passed, 1 failed** in ~59s.
  - Pre-existing failure: `backend/tests/test_google_chat.py::test_google_calendar_timezone_and_naive_past_rejected` — the test hardcodes `2026-12-23` as a "future" event, which is now in the past. Not caused by this branch. Tracked to fix (date-independent future date) without weakening behavior.
- Dashboard (Node **v26.13.1** via `~/.nvm/versions/node/v26.13.1/bin`; system Node is v18 and Vitest 5 fails to start on it):
  - `npm run typecheck` pass
  - `npm run lint` pass
  - `npm test -- --run` pass
  - `npm run build` pass

Capability inventory:
- Chat tool calling with approval cards: **exists** (`backend/app/tools.py`, `tools_repository.py`, `chat_tools_repository.py`, `routes/tools.py`, `config/tool_policy.yaml`, dashboard `ApprovalCards.tsx`). Exact-argument approvals + blog tiers free/chat_write/approval/blocked.
- Multi-provider search pipeline (Tavily/Exa/SearXNG/cache/quotas): **exists** (`backend/app/search.py`, `search_repository.py`, `routes/search.py`).
- Premium design system (tokens, Markdown chat, command palette, mobile tab bar, styleguide): **exists** (`dashboard/src/styles/tokens.css`, `Markdown.tsx`, `CommandPalette.tsx`, `MobileTabBar.tsx`, `StyleguidePage.tsx`).
- Notification code: **none** (no notification core, Telegram, in-app center, or web push).
- Scheduler/reminder/briefing code: **exists** (`backend/app/productivity.py` `ReminderScheduler`, deterministic daily/weekly briefings, `reminder_deliveries` once-only table); no event/task-deadline proactive briefs.
- Model routing capabilities: **exists** (registry with capabilities/tasks/priority, auto/manual/per-conversation/temporary overrides, fallback, cooldowns, task categories; no automatic heuristic classifier, no `vision` capability).
- Message metadata stored per reply: **partial** — attribution columns (`model_key`, `provider_id`, `model_id`, `route_mode`, `task_category`, `fallback_used`), tool calls in `chat_tool_calls`, sources JSON. No per-message context drawer metadata (memory titles/space/style notes).
- Durable/async chat jobs: **none** (streaming tied to HTTP request; client disconnect persists partial as cancelled).
- Server drafts / handoff state / idempotency: **none**.
- Named devices / login throttling: **none** (hashed session tokens, `sessions` table with created/expires only).
- Spaces, capture inbox, photo input, style notes, activity log/undo, progressive trust, permissions page, settings page: **none**.
- Secrets never exposed; `.env` exists locally and is gitignored — never touched by this branch.

Open issues: none blocking; baseline test time-bomb above.

## Phase 1 — Resilience (pending)

## Phase 2 — Devices and sessions (pending)

## Phase 3 — Input, intent and answer style (pending)

## Phase 4 — Spaces, capture, vision, briefs (pending)

## Phase 5 — Notification layer (pending)

## Phase 6 — Trust and control (pending)

## Phase 7 — In-app settings and maintenance (pending)

## Phase 8 — Docs and end-to-end verification (pending)
