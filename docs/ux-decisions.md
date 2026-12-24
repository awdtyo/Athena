# UX seamless run — decisions

Short decision log for branch `ux/seamless`. Each decision favours zero budget, no new Python dependencies, existing conventions and backward compatibility.

## Phase 0
- **Node version:** dashboard checks run with nvm Node 26 (Vite 8 / Vitest 5 require Node >=20.19). No project change needed; documented for the operator.
- **Baseline test time-bomb:** left untouched in Phase 0 and fixed later without weakening the assertion (use a date-independent future timestamp).
- **No new Python runtime dependencies:** everything is built with stdlib (sqlite3, asyncio, hashlib) + existing FastAPI/httpx/pydantic.

## Phase 1
- **Message status compatibility:** existing DB check constraint (`streaming`, `complete`, `cancelled`, `error`) and existing SSE event names are kept unchanged. `streaming` is the persisted "generating" state and `error` is the persisted "failed" state; the job table records the user-facing status (`running`, `complete`, `failed`, `cancelled`). This keeps old clients, tests and databases valid.
- **Durable jobs:** each streaming chat turn runs in a server-side asyncio task owned by the app, not the HTTP response. Events are appended to `chat_job_events` with a monotonically increasing `seq`; assistant text is persisted incrementally to the message row. SSE frames include `id: <seq>` and a `seq` field in data. Existing event names (`start`, `delta`, `done`, `error`, `cancelled`, tool/notice events) are preserved.
- **Reattach:** `GET /conversations/{id}/messages/{message_id}/events?after_seq=N` (also honours `Last-Event-ID`). Old clients keep working; new clients reattach on load.
- **Cancel:** explicit `POST /conversations/{id}/messages/{message_id}/cancel`; closing the browser no longer cancels the generation.
- **Limits:** default concurrency cap 2 (`ATHENA_CHAT_MAX_CONCURRENT_GENERATIONS`), wall-clock timeout `ATHENA_CHAT_GENERATION_TIMEOUT_SECONDS` (default 600s). Exceeding concurrency returns `429 generation_limit_reached`.
- **Startup cleanup:** stale `running` jobs and `streaming` messages are marked interrupted/failed at startup.
- **Idempotency:** `MessageCreateRequest.idempotency_key` (optional, <=128 chars). Duplicate key returns the same turn/job; retries never duplicate user/assistant messages.
- **Drafts:** stored server-side per conversation in `conversation_drafts`; cleared automatically when a turn is created.
- **Handoff state:** `GET/PUT /ui/state` stores last active conversation and bounded per-conversation scroll offsets server-side (no extra localStorage keys; only `athena.theme` stays in localStorage).
- **Connectivity/outbox (dashboard):** pure helper modules (`lib/connectivity.ts`, `lib/outbox.ts`) implement backoff health pings with "last seen" and an in-memory outbox (queued/sending/failed+retry). Demo mode keeps working.

## Phase 2
- **Login throttling:** in-memory per-IP-prefix and per-account counters with increasing delay (capped) and a single generic `invalid_credentials` response. Safe metadata only is logged (no password, no full IP).
- **OpenAPI in production:** `/docs`, `/redoc`, `/openapi.json` disabled when `ATHENA_ENVIRONMENT=production`.
- **Session lifetime:** `ATHENA_SESSION_TTL_DAYS` (default 30, cap 90) sets the sliding lifetime; legacy `ATHENA_SESSION_TTL_HOURS` still works when days is unset (default hours raised to 720 to keep the 30-day default). Sliding expiry is renewed on authenticated requests.
- **Named devices:** optional `device_name` on login (sanitized UA fallback). Device id shown to the UI is a derived hash, never the session token or raw token hash. Coarse location is stored as IP network prefix only (/24 IPv4, /48 IPv6), never the full IP.
- **Device routes:** `/auth/devices` list, rename, revoke, revoke-others; revocation takes effect on the next request. Cookie flags and hashing unchanged.

## Phase 3
- **Smart input:** slash commands and @mentions are a deterministic client-side popover mapped to existing services (task/reminder/research/memory/files/drive/calendar/mail). Plain-language reminder/task intent is parsed deterministically server-side (`POST /intent/parse`, timezone-aware) and shown as an editable confirmation card before any write; chat tool calling + approvals remain the model path. No silent writes.
- **Next-step chips:** chosen locally with heuristics, max 3, no extra model call; actions open prefilled confirmation cards or send a visible follow-up message.
- **Automatic routing:** transparent heuristic (`backend/app/routing_heuristics.py`) maps message signals (length, code/math, research, tool intent, attachments) to small/large route choice and existing task categories; manual controls live under Advanced in the composer; Auto/Manual mode switch uses existing routing mode; response metadata carries `route_reason`; fallback unchanged.
- **Clarifying question block:** fenced `athena-questions` JSON block, strictly validated (1 question, 2-4 options, bounded lengths); dashboard renders buttons that only insert text into the composer; invalid blocks render as plain text.
- **Verbosity & style notes:** concise default via system prompt; preferences stored in DB (`app_settings`/`style_notes`), max 20 notes of 200 chars, injected as a clearly delimited low-priority block; notes that try to suppress disagreement, hide errors or flatter are rejected.
- **Free-tier honesty:** provider fallback/rate-limit notices name the provider and what it switched to, using existing routing failure info.

## Phase 4
- **Spaces:** migration adds `spaces` and nullable `space_id` on conversations and memories. Memory retrieval includes active-space items plus global (null space) items, never other spaces. Space instructions are injected delimited. Active space is stored server-side (ui state).
- **Capture inbox:** `inbox_items` + `inbox_processed`; Gmail label `athena` and Drive folder `Athena Inbox` pollers are opt-in (default off), read-only, consent-gated, tracking processed ids locally. Summaries run through the router with delimited untrusted content and tools disabled. Auto-accept is off by default.
- **Share target:** manifest GET `share_target` + shortcuts; inline no-op service worker (`public/sw.js`) for Android installability; share sheet cleans the URL after reading params. Real-phone verification is manual and documented.
- **Photo input:** raw-body `POST /images` (no multipart dependency) with magic-number + size checks; client canvas downscale to <=1600px, EXIF stripped, JPEG/PNG only, max 3 per message. Images are only sent to a route whose `models.yaml` entry declares `vision`; none enabled by default, with an explicit enable hint. Images are not persisted after the turn.
- **Briefs:** generated before calendar events (15 min default) and the evening before task deadlines; delivered through Phase 5 notifications; task-deadline briefs work without Google.
- **Dashboard workspace/photo details:** active space selection persists through `PUT /ui/state` (`active_space_id`); creating a new chat sends the active `space_id` in addition to the server default. The share target uses GET params only, reads and strips them immediately with `history.replaceState` (no local persistence), and the service worker is a no-op with no caching or network interception. Image preparation re-encodes through canvas to strip metadata; uploads returning `vision_available: false` are discarded in the client with the server's hint shown instead of attaching a doomed image. Inbox filtering is client-side over the newest list; accept/dismiss only update inbox status (no auto-import).

## Phase 5
- **Notification core:** in-app center is always on; Telegram channel is opt-in via env (`ATHENA_TELEGRAM_BOT_TOKEN`, `ATHENA_TELEGRAM_CHAT_ID`), uses long polling only, ignores other chats/commands. No Web Push in this task (future work).
- **Quiet hours/digest/dedupe:** quiet hours default 22:00–07:00 in configured timezone; urgent bypasses, normal is held until quiet end, low batches into the daily digest time. Dedupe key window default 30 min. Reminder delivery stays exactly-once via `reminder_deliveries`.
- **Privacy:** Telegram text uses user-authored titles by default; content derived from email/files is a generic title unless `ATHENA_NOTIFY_INCLUDE_DETAILS=true`; tokens never logged.
- **Google expiry:** warning when authorization is N days old (default 6) or refresh fails with `invalid_grant`, with a Reconnect action.
- **Storage and privacy:** migration v15 creates a single `notifications` table; notification text is stored redacted against `Settings.secret_values`, and logs carry only kind/priority/channel state. Channel state tracks held/pending/delivered/skipped/failed, so quiet-hour holds and digest batching are durable across restarts.
- **Telegram:** long polling only via `getUpdates` with `allowed_updates=["message"]`; inbound messages are always ignored (no commands/two-way control) and only the offset advances. The token is read from a SecretStr settings value, passed only in the request URL and redacted from repr/logs. Outbound text is generic unless `ATHENA_NOTIFY_INCLUDE_DETAILS=true`.
- **Delivery exactly-once:** reminders notify from the existing `reminder_deliveries` commit (notifier errors are logged generically and never roll back the delivery); briefings notify from the pending-status transition. Notifications are created with a dedupe key so retries within the window do not duplicate.
- **Dashboard:** the bell/panel only appears when the API exposes notification methods; notifications load on authentication, poll every 60 s while visible, and update locally on read/dismiss/read-all. Demo mode keeps notifications in memory only (no extra localStorage). Action targets map to existing views without new navigation state.
- **Google reauth:** `GoogleOAuth` takes an `on_reauth_required` callback invoked on `no_refresh_token`/`invalid_grant`/`unauthorized_client`, wired to the notification handler; health checks warn when tokens lack a refresh token and expire within `ATHENA_GOOGLE_EXPIRY_WARNING_DAYS` (self-renewing refresh tokens do not warn).

## Phase 6
- **Activity log/undo:** records Athena-initiated mutations with bounded safe metadata; undo window `ATHENA_ACTIVITY_UNDO_SECONDS` (default 10, 1–120) drives an undo toast. Local tasks/reminders/notes/memory undo fully; Google calendar/task creation undo only the stored object id when the write feature is enabled and within the undo window (`undo_data_json` is internal only and never serialized/logged). No undo for sent email or Drive changes. Existing local mutation response shapes are unchanged; tool approval execute may include optional `activity`. `tool_save_memory` returns `created` so undo never deletes a pre-existing duplicate.
- **Permissions page:** booleans for configured providers, no keys; revoke/disconnect reuse existing endpoints.
- **Progressive trust:** after `ATHENA_TRUST_APPROVAL_THRESHOLD` (default 10, 2–100) consecutive approvals with no rejection, offer a trust rule for eligible local tools only; never for Google writes, email sending, deletes/cancels, blocked tools or quota-spending tools. Rejections reset the streak; DB rules merge with `config/tool_policy.yaml`. `POST/DELETE /tools/trust` return updated `trusted_tools` and `trust_offers`; ineligible/insufficient streak returns 409 `trust_not_eligible`.
- **Why this answer:** per-message `context_json` stores bounded references only (source metadata, memory titles, space, style notes, route/model, sanitized tool summaries); never prompts, page text, email bodies or secrets.

## Phase 7
- **Settings:** non-secret preferences + style notes + devices in-app; secrets stay in `.env`. Provider test buttons are server-side with a 1/minute-per-target limit and safe reasons. First-run checklist computed from real state, dismissible/restorable. System fix actions limited to safe ones (reconnect Google link, clear search cache, retest provider, backup only if an endpoint exists); no restarts.
- **Preferences storage:** `ui_preferences` and `first_run_checklist_dismissed` live in `app_settings`; defaults apply if stored JSON is invalid. Preferences use the dedicated `/settings/preferences` route (strict booleans, no extra fields) instead of `/ui/state`, which remains handoff-only.
- **Provider test privacy:** the limiter runs before outbound calls using a monotonic clock and lock; the response contains only status, safe reason, latency, quota and health — never generated text. The live dashboard validator rejects any payload with a `sample` field, and the existing intelligence test endpoint is untouched.
- **Dashboard settings UX:** form local state is reset by a `key` remount rather than prop-sync effects (satisfies `react-hooks/set-state-in-effect`). Saved default view applies once after settings are ready only if the user has not explicitly navigated or restored a conversation (preserves `?view=` handoffs). Device revoke of the current device clears workspace state, returns to sign-in and shows a session notice.
- **No new dependencies:** backend uses stdlib + existing FastAPI/httpx/pydantic; dashboard keeps only `athena.theme` in localStorage.

## Phase 8
- Docs updated, end-to-end script added, full gate run. Android share/install, Telegram bot and notification buttons remain manual device checks.
