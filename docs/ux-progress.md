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

## Phase 1 — Resilience (complete)

Backend:
- Migration v11 adds `chat_jobs`, `chat_job_events`, `message_idempotency`, `conversation_drafts`, `ui_state`.
- `ChatJobManager` runs streaming turns in background asyncio tasks independent of HTTP; events persisted with monotonic `seq`; assistant text saved incrementally.
- SSE frames keep existing event names and add `id: <seq>` + `seq` in data.
- `GET /conversations/{id}/messages/{message_id}/events?after_seq=N` (honours `Last-Event-ID`) reattaches; `POST .../cancel` explicitly cancels.
- Concurrency cap (`ATHENA_CHAT_MAX_CONCURRENT_GENERATIONS`, default 2, 429 `generation_limit_reached`), wall-clock timeout (`ATHENA_CHAT_GENERATION_TIMEOUT_SECONDS`, default 600), startup stale-job failure with `generation_interrupted` event.
- Optional `idempotency_key` on message creation (<=128) replays the same turn/job; drafts endpoints `GET/PUT /conversations/{id}/draft` cleared on send; `GET/PUT /ui/state` server handoff (last conversation + bounded scroll offsets).
- Tests: `backend/tests/test_ux_phase1.py` (6 tests: reattach/seq, idempotency, drafts/ui state, concurrency/cancel, stale recovery, incremental partial text). Also fixed the pre-existing date-sensitive Google calendar test by using a far-future year without weakening assertions.

Dashboard:
- `lib/connectivity.ts` (backoff ping + last-seen text) and `lib/outbox.ts` (in-memory queued/sending/failed with stable idempotency key) with unit tests.
- Live API: drafts, UI state, cancel, reattach SSE, `idempotency_key`; cancelled stream event parsed.
- Hook: reconnect-aware health pings, server draft sync, last-conversation/scroll handoff restore, reattach streaming replies, outbox enqueue on pre-start network failure, explicit Stop calls cancel endpoint; composer draft lifted and controlled.
- Dashboard typecheck/lint/tests (191)/build pass (Node 26).

## Phase 2 — Devices and sessions (complete)

Backend:
- Migration v12 adds safe device columns to `sessions` (`device_id`, `device_name`, `user_agent`, `ip_prefix`, `last_seen_at`) with an index; legacy sessions are backfilled lazily on the next authenticated request.
- Login throttling (`LoginThrottle`) per IP network prefix and account: after 4 free failures each further attempt waits an increasing capped delay, always returning the generic `invalid_credentials` error; successful login clears the counter.
- Session lifetime via `ATHENA_SESSION_TTL_DAYS` (default 30, max 90); legacy `ATHENA_SESSION_TTL_HOURS` still works (default 720, max 2160). Expiry slides forward on authenticated requests and the cookie is refreshed when needed.
- Optional `device_name` on login; safe UA summary fallback. Device ids are derived hashes; only coarse IP prefixes (/24 IPv4, /48 IPv6) are stored. No tokens or hashes are returned or logged.
- Routes: `GET /auth/devices`, `PATCH /auth/devices/{id}`, `DELETE /auth/devices/{id}`, `POST /auth/devices/revoke-others` (all authenticated; state changes reject cross-origin; revoking the current device clears its cookie).
- Production mode disables `/docs`, `/redoc` and `/openapi.json`.
- Tests: `backend/tests/test_ux_phase2.py` (9 tests) plus existing auth/db suites updated to current schema version 12.

Dashboard:
- Device API types and live/mock methods (`listDevices`, `renameDevice`, `revokeDevice`, `revokeOtherDevices`) and optional device name on login; device management UI is part of the settings work in Phase 7.
- Tests: `dashboard/src/api/phase2Api.test.ts` (3 tests).

## Phase 3 — Input, intent and answer style (complete)

Backend:
- `routing_heuristics.py` deterministically maps message signals (code, math/reasoning, research, tool intent, summarization, attachments, length) to existing task categories and small/large route hints; explicit task categories are never overridden.
- Migration v13 adds `messages.route_reason`; attribution persists and returns the reason for each assistant reply (including inside streaming/durable events). Existing SSE event names are unchanged.
- `POST /intent/parse` parses plain-language reminder/task intent deterministically with configured timezone (relative/ISO/weekday/time phrases) and returns an editable proposal only; it performs no writes.
- `GET/PUT /style-notes` stores up to 20 notes of 200 chars in `app_settings`; notes asking to suppress disagreement, hide errors, flatter or override safety/policy are rejected. Notes are injected as a delimited low-priority block after memory; concise style and the `athena-questions` instruction block are added to the prompt.
- Provider fallback attaches a safe notice naming the failed provider/model and the switched target on the successful assistant reply/notices (no raw provider error details), preserving exact streaming event names.
- Tests: `backend/tests/test_ux_phase3.py` (8 tests).

Dashboard:
- `lib/questions.ts` strictly validates fenced `athena-questions` blocks (1 question, 2–4 unique bounded options); valid blocks render option buttons that only prefill the composer, invalid blocks stay plain Markdown.
- `lib/smartInput.ts` + composer popover: slash commands (`/task`, `/remind`, `/research` templates; `/memory`, `/files`, `/drive`, `/calendar`, `/mail` navigate existing pages) and `@` service mentions with keyboard selection and Escape dismiss.
- `lib/nextSteps.ts` + `NextSteps` chips (max 3, deterministic, local) prefill the composer without sending.
- Messages show `route_reason` and successful fallback notices; new tests cover helpers, composer, and chat interactions.
- Checks: backend 337 passed; dashboard typecheck/lint/216 tests/build pass (Node 26).

## Phase 4 — Spaces, capture, vision, briefs (complete)

Backend:
- Migration v14 (`spaces_capture_vision_briefs`) adds `spaces`, nullable `space_id` on conversations and memories (indexed), `inbox_items` + `inbox_processed`, and `briefings`. Existing data is preserved.
- `SpaceService`: name <=80 chars and instructions <=2000; `build_space_context` injects delimited space instructions (neutralizing delimiter tokens), inserted after memory and before style notes. Conversation creation uses the stored active space unless `space_id: null` clears it; `PUT /conversations/{id}/space`; `GET /conversations?space_id=`; memories are space-scoped while retrieval uses active space + global only.
- Capture (`capture.py`): opt-in Gmail label / Drive folder pollers (default off, stored in `app_settings`), read-only and consent-gated, per-source rate limit (429 `capture_rate_limited`), processed-id tracking, summaries through the router with delimited untrusted content and no tools; inbox items never contain raw body text and are never auto-accepted.
- Vision: `images.py` validates JPEG/PNG magic bytes, caps raw upload size (413 `image_too_large`), TTL in-memory `ImageStore`; `POST /images` returns `vision_available` and an enable hint. `MessageCreateRequest.image_ids` (max 3, duplicates/count checked, 422 `vision_not_available`) passes `requires_vision` to routing and sends OpenAI-style image content; messages store a safe `[N images attached]` marker. No enabled model declares `vision` by default.
- Briefings: task deadlines (evening before due date, configurable hour) and calendar events (minutes before start) within a horizon; manual refresh has a 30 s cooldown (429 `briefing_rate_limited`); dismiss endpoint. Delivery hook is ready for Phase 5 notifications.
- Tests: `backend/tests/test_ux_phase4.py` (10 tests). Full backend suite: **347 passed**.

Dashboard:
- API types/live/mock support spaces, conversation space binding, capture settings/status/poll, inbox list/update, briefing items, and raw-body image upload; demo mode covers the same flows offline and rejects image messages when vision is unavailable.
- Workspace page: spaces create/edit/delete/select active (synced to server `/ui/state`), capture opt-in Gmail/Drive toggles and poll buttons, inbox accept/dismiss, briefing refresh/dismiss. Sidebar has an active-space selector and Workspace entry (also command palette and mobile "More" sheet).
- Composer photo input: attach button/hidden file input, up to 3 JPEG/PNG, client decode + canvas downscale to <=1600px and EXIF-stripping re-encode, upload, chips with remove, upload/vision hint and error states; ready image ids are sent with the message and cleared.
- PWA: manifest GET share target + shortcuts, no-op `public/sw.js` registered only in production, share params prefill the composer and are removed from the URL; `?view=workspace` shortcut opens the Workspace view.
- Tests: helper tests (`lib/phase4Helpers.test.ts`), API tests (`api/phase4Api.test.ts`), App/Workspace/composer/share tests (`phase4App.test.tsx`).
- Checks: dashboard typecheck/lint/tests (228)/build pass with Node 26.

## Phase 5 — Notification layer (complete)

Backend:
- Migration v15 (`notification_center`) adds the `notifications` table (kind, title, body, priority, optional action label/target, dedupe key, status unread/read/dismissed, channel state pending/held/delivered/skipped/failed, deliver/delivered/read timestamps + indexes).
- `NotificationService`/`NotificationRepository` (`backend/app/notifications.py`): in-app notifications always persist immediately; dedupe window (`ATHENA_NOTIFY_DEDUPE_MINUTES`, default 30, 0 disables); secret values from settings are redacted from title/body; logs contain only kind/priority/channel_state.
- Quiet hours in configured timezone (`ATHENA_NOTIFY_QUIET_START_HOUR` 22 / `ATHENA_NOTIFY_QUIET_END_HOUR` 7): urgent stays pending now, normal is held until quiet end, low is batched into the daily digest (`ATHENA_NOTIFY_DIGEST_HOUR` 9). Telegram channel only sends when both `ATHENA_TELEGRAM_BOT_TOKEN` and `ATHENA_TELEGRAM_CHAT_ID` are set, sends generic text by default (`ATHENA_NOTIFY_INCLUDE_DETAILS=false`), uses long polling via `getUpdates` and ignores inbound chats/commands while advancing offset; failures are marked failed without retry loops. No new Python dependencies.
- Google health check and OAuth refresh failures (`no_refresh_token`, `invalid_grant`/`unauthorized_client`) create a "Reconnect Google" notification with a `google` action without leaking tokens. Reminder delivery notifies once after the existing `reminder_deliveries` commit; briefing delivery notifies once.
- Routes (`backend/app/routes/notifications.py`): authenticated `GET /notifications` (status/limit/offset, returns total + unread_count), `POST /notifications/{id}/read`, `POST /notifications/{id}/dismiss`, `POST /notifications/read-all`; cross-origin state changes rejected by existing Origin middleware.
- New env vars: `ATHENA_TELEGRAM_BOT_TOKEN`, `ATHENA_TELEGRAM_CHAT_ID`, `ATHENA_TELEGRAM_API_BASE_URL`, `ATHENA_TELEGRAM_POLL_TIMEOUT_SECONDS`, `ATHENA_TELEGRAM_REQUEST_TIMEOUT_SECONDS`, `ATHENA_NOTIFY_INCLUDE_DETAILS`, `ATHENA_NOTIFY_DEDUPE_MINUTES`, `ATHENA_NOTIFY_QUIET_START_HOUR`, `ATHENA_NOTIFY_QUIET_END_HOUR`, `ATHENA_NOTIFY_DIGEST_HOUR`, `ATHENA_GOOGLE_EXPIRY_WARNING_DAYS`.
- Tests: `backend/tests/test_ux_phase5.py` (11 tests: dedupe/redaction/log privacy, quiet hours + digest, Telegram privacy + polling offsets, channel delivery + disabled skip, Google expiry/reauth + invalid_grant, briefing/reminder exactly-once notification, route auth/state/origin/validation). Schema assertions updated to version 15.

Dashboard:
- Notification API types + live/mock methods (`listNotifications`, `markNotificationRead`, `dismissNotification`, `markAllNotificationsRead`). Demo mode seeds in-memory notifications and supports read/dismiss/read-all without localStorage.
- Topbar bell with unread badge opens an accessible notification drawer (`NotificationPanel`) with priority labels, unread state, action buttons, mark read, dismiss, mark all read, refresh, empty/error states, focus return, Escape and overlay close, and reduced-motion support.
- Hook loads notifications after authentication, polls silently every 60 s while visible, reloads on open/refresh, updates unread counts locally, and routes `action_target` values (`google`, `tasks`, `workspace`, etc.) to existing pages.
- Tests: `dashboard/src/api/phase5Api.test.ts` (live filtering/state/invalid payload, mock offline no-storage), `dashboard/src/phase5App.test.tsx` (unread badge, read/dismiss, action navigation, mark-all, Escape/overlay close).
- Checks: backend **358 passed**; dashboard typecheck/lint/**234 tests**/build pass with Node 26.

## Phase 6 — Trust and control (complete)

Backend:
- Migration v16 (`trust_rules` + activity log support) adds `activity_log` entries with bounded safe metadata and `trust_rules` for eligible tools; additive, existing data preserved.
- `ActivityService` records Athena-initiated local mutations (tasks, reminders, memories, style notes, Google Calendar/Tasks creates) and supports undo within `ATHENA_ACTIVITY_UNDO_SECONDS` (default 10, 1–120). Local tasks/reminders/memories/style notes restore fully; Google create undo only when the write feature is enabled and the stored object id is still within the window (`undo_data_json` never serialized or logged). Sent email and Drive changes are not undoable. Public activity fields: `id, kind, action, target_type, target_id, summary, undoable, undo_state, source, expires_at, created_at, undone_at`. Full undo restores superseded memory snapshots; Google outbound undo attempts are rate limited to 5 per 60 s.
- Routes: authenticated `GET /activity?limit=&offset=` (`{activity,total}`) and `POST /activity/{id}/undo` (`{activity}`; errors `activity_not_found`, `activity_not_undoable`, `activity_undo_expired`, `activity_undo_failed`, `rate_limited`). State changes reject cross-origin.
- Progressive trust: `ATHENA_TRUST_APPROVAL_THRESHOLD` (default 10, 2–100) consecutive approvals since last rejection offers a trust rule for eligible local tools only (`is_trust_eligible`: approval tier, no service/feature, no delete/cancel/send tokens, excludes external summarize/web tools). DB trust rules merge with `config/tool_policy.yaml`; Google write tools never auto-approve. `GET /tools/policy` adds `trusted_tools`, `trust_offers`, `trust_threshold`; `POST /tools/trust` `{tool_name}` and `DELETE /tools/trust/{tool_name}` manage rules; ineligible or insufficient streak returns 409 `trust_not_eligible`.
- `GET /permissions` returns booleans/names only (no secrets): auth, provider, search providers/order, Google state/read services/write features, Telegram/notifications, voice STT/TTS, capture, drive delete.
- Why-this-answer context: per assistant message `context_json` stores bounded references only — route (`mode`, `task_category`, `route_reason`, `fallback_used`), model (`provider_id`, `model_id`, `model_key`), space `{id,name}`, up to 5 memories `{id,category,subject}` (never content), style notes `{count,preview<=5}`, up to 10 sources and 20 tools (`tool_name,status,summary`, no args/results). Never prompts, page text, email bodies, memory content or secrets. `GET /conversations/{id}/messages/{message_id}/context` returns `{"context":{...}}`; authenticated; 404 for missing conversation/message.
- Tests: `backend/tests/test_ux_phase6.py` (10 tests) plus schema version updates to v16. Full backend suite: **369 passed** (1 pre-existing warning).

Dashboard:
- Types, strict validators, live and mock API support activity list/undo, permissions, tool trust add/revoke, extended tool policy, and message context.
- `PermissionsPage`: connections/services overview (booleans/names, no secrets), Google disconnect confirmation, trust offers with "Enable auto-run", trusted tools with "Require approval", policy auto-approve notes and Google write safety note. Reachable from sidebar, command palette and mobile nav.
- `ActivityToast`: accessible live-region toast after local mutations, Undo action, error display, dismiss, auto-dismiss at expiry, reduced-motion support. Hook syncs activity after task/reminder/memory/style-note/tool-approval mutations and reloads affected lists after undo; `syncActivity` primes on login so old entries do not toast.
- `WhyAnswerPanel`: "Why this answer" action on completed assistant messages opens an accessible dialog with loading/error states, routing/model/space/style notes/memories/tools/sources, focus trap, Escape/overlay close and focus return.
- Tests: `dashboard/src/api/uxPhase6Api.test.ts` (live parsing/validation, mock offline activity/undo/trust/context/permissions, 10 tests) and `dashboard/src/uxPhase6Trust.test.tsx` (permissions/trust/disconnect, undo toast + auto-dismiss, why-answer open/error/Escape/focus, 5 tests).
- Checks: dashboard typecheck/lint/**249 tests**/build pass with Node 26.

## Phase 7 — In-app settings and maintenance (complete)

Backend:
- `user_settings.py` stores non-secret `ui_preferences` (`default_view` today/chat, `compact_mode`) and `first_run_checklist_dismissed` in `app_settings`; invalid stored values fall back to defaults. The checklist is derived from real state: password sign-in and LLM provider required; web search, style notes, Google account and Telegram optional.
- `ProviderTestLimiter` enforces one test per model per 60 s before outbound calls (`429 rate_limited` with `Retry-After`).
- Routes under `/settings` (authenticated, cross-origin state changes rejected): `GET /overview` (preferences, style notes, checklist, search-cache stats), `PUT /preferences` (strict booleans, allowed view only), `POST /checklist/dismiss`, `POST /checklist/restore`, `POST /search-cache/clear` (409 when unavailable), `POST /provider-test` (`{model_key}`) returning a safe result `{model_key, ok, code, message, latency_ms, quota, health}` with no generated text/sample. Existing `/intelligence/models/{key}/test` unchanged.
- Secrets stay in `.env`; nothing can read or edit them in-app. Tests: `backend/tests/test_ux_phase7.py` (6 tests). Full backend suite: **375 passed** (1 pre-existing warning).

Dashboard:
- Settings page reachable from sidebar, command palette and mobile navigation: default view and compact layout (`.app-shell--compact`), style-notes editor (one per line, trimmed, validation errors shown), first-run checklist with dismiss/restore and links, device management (rename, revoke with confirm, revoke others with confirm; revoking the current device signs out to login), provider tests (disabled models disabled, safe success/failure detail, rate-limit message, no sample text), and safe maintenance (Google link, search-cache stats with clear, environment-only secrets note).
- Settings data loads from the server into hook state; only `athena.theme` remains in localStorage. The saved default view applies after settings load only when the user has not already navigated or restored a conversation.
- Strict live validators reject malformed payloads and any provider-test payload containing `sample`; mock/demo mode mirrors all flows in memory, including the 60 s provider cooldown.
- Tests: `dashboard/src/api/uxPhase7Api.test.ts` (6 tests) and `dashboard/src/uxPhase7Settings.test.tsx` (7 tests).
- Checks: dashboard typecheck/lint/**264 tests**/build pass with Node 26; backend 375 passed.

## Phase 8 — Docs and end-to-end verification (complete)

Docs and configuration:
- `.env.example` now lists every backend `Settings` field (verified against the model: missing fields = none). Secrets stay blank; `ATHENA_SESSION_TTL_DAYS` is documented commented-out with the legacy `ATHENA_SESSION_TTL_HOURS` default corrected to 720 (30 days); the GitHub token section is marked reserved.
- New `docs/ux-guide.md`: feature overview for Phases 1–8, privacy defaults, all new environment variables, optional Telegram and capture setup, verification commands, manual device checks (Android install/share target, cross-device sessions, Telegram delivery/privacy, notification actions/quiet hours, browser network audit, resilience, voice over HTTPS, Google reconnect, Pi static serving) and manual Pi deploy/restart/backup commands.
- Updated `README.md`, `backend/README.md` and `dashboard/README.md` with the UX features, routes, env vars, tests and limitations (Web Push future; vision has no enabled model by default; wake-word deferred).

Verification gate:
- New `scripts/verify_ux_e2e.py` (stdlib + existing dependencies only). It runs against a temporary SQLite database and a synthetic mock provider with `scheduler_enabled=False`, synthetic sentinel values, and suppresses backend console logs during the flow so a leak could never be echoed before being scanned. It never prints sentinel values.
- Flow covered: unauthenticated 401 checks; login with named devices; device list/rename/revoke-others and revoked-session 401; style notes; spaces plus conversation space binding/filtering; streaming chat with `seq`/reattach, non-stream idempotent retry (provider called once), drafts, UI handoff state and why-answer context; intent parsing; settings overview/preferences validation/cross-origin 403/checklist/search-cache clear; intelligence model selection and rate-limited safe provider test (no `sample` or provider text, then 429); capture status/inbox; briefings list/refresh; notification creation with secret sentinels redacted, read/dismiss/read-all; task creation, activity feed and undo; permissions, tool policy, Google status/audit; logout.
- Leak scans: every recorded API response for configured secrets, password/hash and session material; sensitive responses for the private message/provider sentinel; all temporary log files; all 41 SQLite tables for secrets and the notification/activity/Google-audit tables for message/provider content.
- Bundle scan: requires `dashboard/dist`, rejects external/protocol-relative references in HTML/CSS/manifest, rejects `@import` and unknown external URL hosts in JS while allowing harmless namespaces/docs/demo/loopback/Google scope strings, and requires `sw.js` to contain no network calls.
- Optional suites (default on, skip with `--skip-suites`): backend pytest plus dashboard typecheck, lint, tests and build; suite failure output is redacted and no sentinel values are shown.

Gate result: `.venv/bin/python scripts/verify_ux_e2e.py` passed all five steps. Backend **375 passed, 1 pre-existing warning**; dashboard typecheck/lint/**264 tests**/build pass (Node 26); 1 log file and 41 tables scanned with no leaks; built dashboard scan found no external asset or network requests.

