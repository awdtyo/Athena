# ATHENA UX guide

This guide covers the user-facing changes from the UX overhaul (Phases 1–8), the privacy defaults you should know before enabling optional services, the checks that still need a real device, and safe deployment/restart commands for the Pi.

## What is in the app

- **Resilient chat:** streaming replies survive page disconnects and can be reattached; drafts and the last open conversation/scroll position are stored server-side; retries are idempotent; concurrency and generation time are bounded. Only `athena.theme` stays in browser `localStorage`.
- **Sessions and devices:** sign-in names devices from a sanitized user-agent (or an explicit name). **Settings → Devices** lists active sessions, renames devices, revokes one device, or revokes all other devices. Revoking the current device signs you out. A sliding session lifetime defaults to 30 days.
- **Smart input and routing:** the composer offers slash commands (`/task`, `/remind`, `/research`, `/memory`, `/files`, `/drive`, `/calendar`, `/mail`), `@` service mentions, editable confirmation cards for plain-language reminders/tasks, and up to three next-step chips. Plain typing still works. Automatic routing is a transparent heuristic with a **Why this route** reason on replies; manual controls stay under Advanced.
- **Style notes:** concise-by-default answers plus up to 20 short persistent style notes managed in Settings. Notes that try to suppress disagreement, hide errors or flatter are rejected.
- **Spaces:** keep conversations and memories in named spaces with optional instructions. The active space is selected in the sidebar/Workspace page and stored server-side.
- **Capture inbox, photos and briefs:** opt-in Gmail label / Drive folder polling (read-only, off by default) creates inbox summaries that never auto-accept. You can attach up to three downscaled, metadata-stripped JPEG/PNG images when a model route declares vision support (no enabled model does by default). Briefings appear before calendar events and the evening before task deadlines.
- **Notifications:** the topbar bell opens an in-app notification center with read, dismiss, mark-all-read and action buttons. Optional Telegram notifications use long polling only and are off unless both `ATHENA_TELEGRAM_BOT_TOKEN` and `ATHENA_TELEGRAM_CHAT_ID` are set. Phone push notifications use native Web Push (VAPID) sent directly by the backend: configure keys once, then use **Settings → Notifications** to enable/disable this device, send a test and manage per-device subscriptions. Tapping a notification opens the relevant ATHENA page (passive alerts only; no action buttons). Quiet hours (22:00–07:00), dedupe and a daily low-priority digest are configurable in `.env`.
- **Trust and control:** **Permissions** shows connections and services as booleans/names only (never secrets), lets you disconnect Google or revoke local trust rules. Athena records local actions in an activity feed with a short undo window (10 seconds by default); sent mail and Drive changes are never undoable. After repeated approvals of an eligible local tool, the app may offer to auto-run that tool; Google writes and sends are never offered. **Why this answer** shows routing, model, space, memory titles, style-note count, tool summaries and sources — never prompts, email bodies or page text.
- **Settings and maintenance:** **Settings** has default view (Today/Chat), compact mode, style notes, a dismissible first-run checklist computed from real state, device management, provider connectivity tests (one per model per minute, no generated text returned) and safe maintenance actions (Google reconnect link, search-cache stats/clear). Secrets stay in `.env` and can never be read or edited in-app.
- **Today, command palette and mobile navigation:** all pages are reachable from the sidebar, Ctrl/⌘K palette and the mobile tab bar / More sheet.

## Privacy defaults

- No remote fonts, images, trackers or CDNs in the dashboard; the production bundle makes no external requests. Fonts and icons are local files. The service worker only handles install/activate and Web Push display/click handling; it does no caching or network interception.
- The app sends external requests only when you use a feature that needs them (chat provider, voice STT/TTS, search/research, Google checks, capture polling, Telegram if enabled). When phone notifications are enabled, the backend sends encrypted Web Push payloads directly to the browser's push service over HTTPS.
- Secrets, tokens, Web Push VAPID private keys, message bodies, email content and fetched page text are not written to logs, notification text, audit entries or error messages. Logs redact configured secret values. Push endpoints and subscription keys are redacted from logs/API responses. Lock-screen notification text is generic by default; message bodies, email content and file contents are never included, even when `ATHENA_NOTIFY_INCLUDE_DETAILS=true` (which only allows titles and brief summaries).
- Google write tools, email sending and deletes keep exact-argument approval cards. Google integration stays disabled until configured. Capture is opt-in and read-only. Drive deletion remains double-gated.
- `prefers-reduced-motion` is respected and interactive controls have labels, visible focus and live regions.

## Environment variables added in the UX work

All are documented with defaults in `.env.example`; secrets are blank there on purpose. Changes to `.env` require a backend restart.

- **Sessions/devices:** `ATHENA_SESSION_TTL_DAYS` (default 30 when set, 1–90), legacy `ATHENA_SESSION_TTL_HOURS` (default 720).
- **Chat resilience:** `ATHENA_CHAT_MAX_CONCURRENT_GENERATIONS` (2), `ATHENA_CHAT_GENERATION_TIMEOUT_SECONDS` (600), `ATHENA_CHAT_TOOLS_ENABLED` (true), `ATHENA_VOICE_CHAT_TOOLS_ENABLED` (false), `ATHENA_TOOL_POLICY_FILE`.
- **Trust/activity:** `ATHENA_ACTIVITY_UNDO_SECONDS` (10), `ATHENA_TRUST_APPROVAL_THRESHOLD` (10).
- **Capture/vision/briefs:** `ATHENA_CAPTURE_GMAIL_ENABLED` (false), `ATHENA_CAPTURE_DRIVE_ENABLED` (false), `ATHENA_CAPTURE_POLL_INTERVAL_SECONDS` (300), `ATHENA_CAPTURE_MIN_POLL_INTERVAL_SECONDS` (30), `ATHENA_CAPTURE_MAX_ITEMS_PER_POLL` (5), `ATHENA_CAPTURE_GMAIL_LABEL` (`athena`), `ATHENA_CAPTURE_DRIVE_FOLDER` (`Athena Inbox`), `ATHENA_IMAGE_MAX_BYTES` (5 MiB), `ATHENA_IMAGE_MAX_COUNT` (3), `ATHENA_IMAGE_TTL_SECONDS` (600), `ATHENA_BRIEFING_ENABLED` (true), `ATHENA_BRIEFING_CALENDAR_MINUTES` (15), `ATHENA_BRIEFING_EVENING_HOUR` (18), `ATHENA_BRIEFING_HORIZON_HOURS` (48).
- **Notifications/Telegram/Web Push:** `ATHENA_TELEGRAM_BOT_TOKEN`, `ATHENA_TELEGRAM_CHAT_ID`, `ATHENA_TELEGRAM_API_BASE_URL` (`https://api.telegram.org`), `ATHENA_TELEGRAM_POLL_TIMEOUT_SECONDS` (25), `ATHENA_TELEGRAM_REQUEST_TIMEOUT_SECONDS` (10), `ATHENA_NOTIFY_INCLUDE_DETAILS` (false), `ATHENA_NOTIFY_DEDUPE_MINUTES` (30), `ATHENA_NOTIFY_QUIET_START_HOUR` (22), `ATHENA_NOTIFY_QUIET_END_HOUR` (7), `ATHENA_NOTIFY_DIGEST_HOUR` (9), `ATHENA_GOOGLE_EXPIRY_WARNING_DAYS` (6), `ATHENA_WEB_PUSH_VAPID_PUBLIC_KEY` (blank), `ATHENA_WEB_PUSH_VAPID_PRIVATE_KEY` (blank; secret), `ATHENA_WEB_PUSH_VAPID_SUBJECT` (`mailto:athena@example.invalid`), `ATHENA_WEB_PUSH_TTL_SECONDS` (86400), `ATHENA_WEB_PUSH_TIMEOUT_SECONDS` (10), `ATHENA_WEB_PUSH_MAX_ATTEMPTS` (2), `ATHENA_WEB_PUSH_MAX_SUBSCRIPTIONS_PER_DEVICE` (5), `ATHENA_WEB_PUSH_TEST_COOLDOWN_SECONDS` (10).

### Optional Telegram setup

1. Create a bot with BotFather and put the token in `ATHENA_TELEGRAM_BOT_TOKEN` in `.env` (never in the dashboard or git).
2. Get your private chat id and set `ATHENA_TELEGRAM_CHAT_ID`.
3. Restart the backend. The bot only sends notifications to that chat, uses long polling, and ignores inbound messages/commands. Notifications use generic titles unless `ATHENA_NOTIFY_INCLUDE_DETAILS=true`. Messages from other chats are ignored and the update offset still advances.

### Optional phone notifications (Web Push)

1. Generate a VAPID key pair on the backend machine: `.venv/bin/python scripts/generate_web_push_keys.py`. Copy the two output lines into the backend's gitignored `.env`, and set `ATHENA_WEB_PUSH_VAPID_SUBJECT=mailto:you@example.com`. Never commit the private key, paste it into chat or put it in a `VITE_*` variable.
2. Restart the backend. `GET /notifications/push` should report `configured: true`; it only ever exposes the public key and redacted subscription metadata.
3. Open the dashboard over HTTPS (for example the private Tailscale Serve URL). A production build (`npm run build`) registers the service worker automatically and is recommended for phone lock-screen delivery; Vite dev mode only registers it when you enable notifications. Plain HTTP on a non-loopback host cannot subscribe to push.
4. On the phone, open **Settings → Notifications → Phone notifications** and choose **Enable on this device**, allow the browser permission prompt, then use **Send test**. The browser subscription is bound to the signed-in session/device and listed there.
5. On iOS/iPadOS, add ATHENA to the Home Screen first and enable notifications from the installed PWA. On Android, Chromium-family browsers show the standard permission prompt.
6. Lock-screen text is generic by default. Set `ATHENA_NOTIFY_INCLUDE_DETAILS=true` only if you accept titles/brief summaries appearing on the lock screen; message bodies, email content and file contents are never included. Tapping a notification opens the relevant page in ATHENA (passive alerts only, no action buttons).
7. **Disable** on a device removes its browser subscription and backend row. Logging out or revoking a device also removes that device's subscriptions. Expired subscriptions (`404`/`410` from the push service) are cleaned up automatically. Replacing VAPID keys requires re-enabling notifications on each device.
8. The backend only delivers to HTTPS port 443 on known browser push-service hosts (FCM, Mozilla, Apple, Windows WNS) and rejects private, loopback, IP and credentialed endpoints. Delivery is asynchronous with timeouts, bounded retries and no blocking of in-app notifications.

### Optional capture inbox setup

Capture requires a connected Google account with the matching read service and consent. Enable Gmail label capture or Drive folder capture either in `.env` or on the Workspace page. Items land as summaries in the inbox with no raw body text and are never accepted automatically. Polling is bounded and rate limited.

## Verification commands

Run the offline end-to-end UX check (creates a temporary database and synthetic provider, scans logs/notifications/activity/audit for sentinel leakage, scans the built dashboard for external requests, and runs the backend pytest and dashboard suites unless `--skip-suites` is passed):

```bash
.venv/bin/python scripts/verify_ux_e2e.py
```

To run only the E2E flow and built-bundle scan (dashboard `dist/` must exist):

```bash
.venv/bin/python scripts/verify_ux_e2e.py --skip-suites
```

Individual checks:

```bash
.venv/bin/python -m pytest backend/tests -q

export PATH="$HOME/.nvm/versions/node/v26.13.1/bin:$PATH"  # Node 26 for Vitest 5
cd dashboard
npm run typecheck
npm run lint
npm test -- --run
npm run build
```

## Manual device checks

These are intentionally not automated because they need real hardware/services:

1. **Phone install and share target (Android/Tailscale HTTPS):** open the dashboard over HTTPS, install it to the home screen, confirm the icons/name look right, then share text/a link from another app into ATHENA. Confirm the composer is prefilled, the URL share params are stripped, and no browser storage other than `athena.theme` is used.
2. **Phone sessions:** sign in on the phone, verify it appears under **Settings → Devices** on the laptop, rename it, revoke the other device and confirm the phone returns to sign-in on its next request.
3. **Telegram bot:** set the token/chat id, restart, trigger a notification (for example a due reminder), confirm it arrives only in your chat with generic text by default. Confirm other chats/commands are ignored. Turn on `ATHENA_NOTIFY_INCLUDE_DETAILS=true` only if you accept detailed text.
4. **Phone Web Push:** with VAPID keys set and the production dashboard open over HTTPS/Tailscale, enable notifications in **Settings → Notifications**, send a test and confirm it arrives on the phone. With the phone locked, confirm default generic text hides details, then (optionally) set `ATHENA_NOTIFY_INCLUDE_DETAILS=true` and confirm titles/summaries appear but message/email/file bodies never do. Tap a notification with the app closed and with it open, confirm it opens the relevant page, then disable on the phone and confirm the subscription is removed and no further test arrives. Check the iOS Home Screen install path if applicable.
5. **Notification interactions and quiet hours:** on phone and laptop, tap a notification action (for example **Reconnect Google** or **Open workspace**), mark read, dismiss and mark all read. Check that quiet-hour and low-priority digest behavior matches the config (you may need to adjust hours temporarily to test without waiting).
6. **Browser network audit:** open DevTools → Network on a production build, load each page, and confirm there are no requests to external font/CDN/analytics hosts. Use demo mode if you want to check UI without provider calls.
7. **Resilience:** start a long reply, reload the page during generation and confirm it reattaches; type a draft, reload and confirm it is restored; go offline briefly and confirm the reconnecting/outbox state is shown clearly.
8. **Voice/microphone over HTTPS:** press the voice button once, allow the microphone, confirm transcription/reply/playback and cancel/barge-in still work on the phone.
9. **Google expiry/reconnect:** when tokens are near expiry or refresh fails, confirm the Reconnect notification appears without any token/client-secret text.
10. **Pi resource check:** confirm the dashboard loads within a reasonable time on the Pi-served static files and the service worker does not cache stale bundles after a deploy.

## Deployment and restart (manual; not executed by tests)

Build/verify on the laptop first, then deploy to the Pi at `/mnt/seafile/athena` over SSH. The backend is served by `athena.service`; the dashboard is static files served separately (optionally by the included `athena-dashboard.service`, which serves the built files with Python on loopback port 4173 behind Tailscale Serve). Build on the laptop and copy `dist/` if the Pi's ARMv8.0 CPU hits `Illegal instruction` with Vite 8/Rolldown.

```bash
# On the laptop (from the repo root)
.venv/bin/python scripts/verify_ux_e2e.py

# On the Pi (after pulling the reviewed branch/commit)
cd /mnt/seafile/athena
git pull --ff-only
.venv/bin/python -m pip install -r backend/requirements.txt

# Back up the live database before restarting if you changed schema/version
.venv/bin/python scripts/backup_sqlite.py \
  --database /mnt/seafile/athena/data/athena.db \
  --backup-dir /mnt/seafile/athena/backups \
  --keep 14

# Restart the backend manually (no in-app restart)
sudo systemctl restart athena.service
sudo systemctl status athena.service --no-pager

# Rebuild on the laptop, copy dist/ to the Pi (if changed)
cd dashboard
VITE_ATHENA_API_BASE_URL=https://<your-pi-magicdns-name>.ts.net npm run build
rsync -az --delete dist/ <user>@<pi-host>:/mnt/seafile/athena/dashboard/dist/
# Then on the Pi (Option B: serve the built files on loopback port 4173):
sudo systemctl restart athena-dashboard.service
```

Roll back by checking out the previous commit, rebuilding the dashboard and restarting the backend. Never force-push. See `docs/pi-deployment.md` for mount guard, backup and Tailscale details.

## Known limitations

- Phone Web Push is passive only (no notification action buttons) and needs configured VAPID keys plus HTTPS; V1 has no persistent retry queue (failed deliveries are retried in-process a bounded number of times and then recorded). Session-expiry orphan push cleanup is not automated beyond logout/device revoke and expired-subscription cleanup.
- Android install/share-target, real Telegram/Web Push delivery on a phone (including iOS Home Screen push) and notification interactions need manual device verification.
- Vision routing exists, but no enabled model declares `vision` by default; photo input shows an honest enable hint.
- Wake-word runtime remains deferred; no background listening occurs.
- Google writes remain disabled by default and require exact approvals; only local eligible tools can earn progressive trust.
