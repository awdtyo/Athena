# ATHENA Dashboard

The canonical web interface for ATHENA: an independent React 19 + TypeScript + Vite single-page app that talks to the Phase 1 FastAPI backend over its documented HTTP/SSE API. It does not import backend code, call an LLM provider directly, or hold provider/Google/speech credentials.

The dashboard covers authenticated resilient streaming chat (durable generation reattach, server-side drafts/handoff state, idempotent sends), the Today home page, model registry and routing controls on the Intelligence page, the Memory page, browser push-to-talk voice with explicit recording/interruption/barge-in/pipeline status, functional Tasks, Research and Files views backed by validated real APIs, the Google Integrations page for connection/OAuth status, scopes, per-service consent, service checks, limitations and safe audit actions, the Workspace page for spaces, capture inbox, briefings and inbox review, the Permissions page for connections/trust controls, the Settings page for preferences/devices/style notes/checklist/provider tests/maintenance/phone Web Push notifications, and the System page for read-only host/backend/service/database/backup monitoring with stale/unavailable states and deferred wake-word status. The System page never runs shell commands and offers no restart button; dashboard restarts remain disabled with manual SSH guidance only. ATHENA's identity itself is backend-owned in `config/identity.yaml`; the dashboard does not edit identity, provider credentials or Google credentials. Only the theme key (`athena.theme`) is kept in `localStorage`. Onboarding, profiles, GitHub and computer-control interfaces are not implemented; phone Web Push (with service-worker lock-screen notifications and tap navigation), in-app notifications and opt-in Telegram are available.

## Requirements

- Node.js `^20.19.0` or `>=22.12.0` (Vite 8 requirement; developed and tested with Node `26.13.1` and npm `11.20.0`).
- The backend running on `http://127.0.0.1:8000` or at a private HTTPS Tailscale URL for live mode.
- A Chromium/Firefox-family browser on the laptop or a supported phone browser. Remote microphone/voice features and phone Web Push notifications require HTTPS; Tailscale Serve supplies that secure context. Local `http://127.0.0.1`/`http://localhost` is also a browser secure context. `getUserMedia`/`MediaRecorder`, `speechSynthesis`, Push API and service-worker support depend on the browser/device. On iOS/iPadOS, add ATHENA to the Home Screen and enable notifications from the installed PWA. Phone Web Push also requires backend VAPID keys. The production build registers the service worker automatically; Vite dev mode only registers it when you enable phone notifications, so a production build served over HTTPS is recommended for phone lock-screen delivery.

Everything in this folder is self-contained. Open `dashboard/` directly in Kilo or a terminal; do not move it under `backend/` and do not create a second `frontend/` directory.

## Install

From the repository root:

```bash
cd dashboard
npm install
```

`package-lock.json` is tracked. Use `npm ci` instead of `npm install` when you want a clean lockfile-exact install.

## Run in live mode

Live mode is the default. The browser calls the FastAPI backend directly using the `VITE_ATHENA_API_BASE_URL` base URL (default `http://127.0.0.1:8000`).

1. Configure the backend and start it according to `backend/README.md`.
2. Add the **exact** dashboard origin to `ATHENA_ALLOWED_ORIGINS` in the backend's local `.env`, alongside its existing backend origins. For example:

   ```dotenv
   ATHENA_ALLOWED_ORIGINS=http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5173,http://127.0.0.1:4173
   ```

   `http://127.0.0.1:5173` is needed for `npm run dev`; `http://127.0.0.1:4173` is needed for `npm run preview`. Origins must match scheme, host and port exactly and must not include a path or trailing slash. Restart the backend after changing `.env`. Do not edit `.env` through the dashboard or commit it.

3. Start the dashboard:

   ```bash
   cd dashboard
   npm run dev
   ```

4. Open `http://127.0.0.1:5173` in the browser. Sign in with the backend's local password.

### Why the hostname matters

The backend session cookie is `HttpOnly` with `SameSite=Strict`. The backend and dashboard must be treated as the same site and the dashboard must use the same hostname as the API. Open the dashboard at `http://127.0.0.1:5173` (or `http://127.0.0.1:4173` for preview) while the API is at `http://127.0.0.1:8000`. Mixing `localhost` for one and `127.0.0.1` for the other can prevent the cookie from being sent. Over Tailscale, use the same MagicDNS hostname for both (different HTTPS ports are fine).

The client sets `credentials: "include"` on every request. If a mutating request is refused with `origin_not_allowed`, check `ATHENA_ALLOWED_ORIGINS` and the backend's `ATHENA_ALLOWED_HOSTS` settings. The dashboard never stores the password, session cookie, or backend secrets in browser storage.

When `VITE_ATHENA_API_BASE_URL` has a different scheme or hostname from the page origin, the login screen and post-login views show a warning banner explaining that cookies may not be sent (port differences on the same hostname are allowed). The warning does not block use.

### Tailscale HTTPS access from phone and laptop

This lets the browser on Aditya's phone or laptop reach ATHENA over the internet through the private tailnet, without router port forwarding or public exposure.

1. Keep the dashboard bound to `127.0.0.1` (the default) and use Tailscale Serve on the **laptop**:

   ```bash
   tailscale serve --bg --https=443 http://127.0.0.1:8000
   tailscale serve --bg --https=8443 http://127.0.0.1:4173
   tailscale serve status
   ```

2. Build the dashboard with the HTTPS API URL. Replace the illustrative MagicDNS name with your laptop's actual `tailscale status` name:

   ```bash
   cd dashboard
   VITE_ATHENA_API_BASE_URL=https://athena-laptop.tailnet-example.ts.net npm run build
   npm run preview
   ```

3. In the backend's gitignored `.env`, add the exact Tailscale hostname to `ATHENA_ALLOWED_HOSTS` and the HTTPS dashboard origin to `ATHENA_ALLOWED_ORIGINS`, and enable secure cookies:

   ```dotenv
   ATHENA_ALLOWED_HOSTS=127.0.0.1,localhost,athena-laptop.tailnet-example.ts.net
   ATHENA_ALLOWED_ORIGINS=http://127.0.0.1:4173,https://athena-laptop.tailnet-example.ts.net,https://athena-laptop.tailnet-example.ts.net:8443
   ATHENA_SESSION_COOKIE_SECURE=true
   ```

   Restart the backend after editing `.env`. See `backend/README.md` for the backend-side setup and stop commands.

4. On the phone/laptop connected to the same tailnet, open `https://athena-laptop.tailnet-example.ts.net:8443` and sign in. Tailscale terminates HTTPS, so browser microphone access gets a secure context. No public Funnel exposure is enabled.

Non-loopback `VITE_ATHENA_API_BASE_URL` values must use HTTPS; loopback `http://` remains supported for local development. Tailscale Serve only proxies to `http://127.0.0.1`, so keep the backend and preview server on loopback when using Serve.

### Production-style build and preview

```bash
cd dashboard
npm run build
npm run preview
```

Open `http://127.0.0.1:4173`. Vite dev and preview bind to `127.0.0.1` by default. To bind another interface directly, set `ATHENA_DASHBOARD_HOST` (for example the Tailscale IP or `0.0.0.0`) and, for a custom hostname, `ATHENA_DASHBOARD_ALLOWED_HOSTS`; `.ts.net` hostnames are allowed by default for Tailscale Serve. Prefer Tailscale Serve with loopback binding over direct plain-HTTP exposure. The build output in `dist/` is gitignored.

### Deploying an updated dashboard to the Pi

The Pi checkout lives at `/mnt/seafile/athena` and its backend is served by `athena.service`. The dashboard is static files served by the optional `athena-dashboard.service` unit (`deploy/systemd/athena-dashboard.service`), which runs Python's static HTTP server on loopback port 4173 for Tailscale Serve, or by your own static web server.

On Raspberry Pi 4 (Cortex-A72, ARMv8.0), `npm run build` can fail with `Illegal instruction` because Vite 8's Rolldown native binary requires newer ARMv8.1 instructions. Build the dashboard on the laptop/another machine and copy `dist/` to the Pi; the Pi only needs to serve the static files. Never put secrets in `VITE_*` variables — they are public in the bundle.

```bash
# On the laptop, from the repository root
cd dashboard
npm ci
VITE_ATHENA_API_BASE_URL=https://<your-pi-magicdns-name>.ts.net npm run build
rsync -az --delete dist/ <user>@<pi-host>:/mnt/seafile/athena/dashboard/dist/

# On the Pi
cd /mnt/seafile/athena
git pull --ff-only
sudo install -m 0644 deploy/systemd/athena-dashboard.service /etc/systemd/system/athena-dashboard.service
sudo systemctl daemon-reload
sudo systemctl enable --now athena-dashboard.service
sudo systemctl restart athena-dashboard.service

# Option A: publish to your static web server root instead
# sudo rsync -a --delete dashboard/dist/ "$DASHBOARD_WEB_ROOT"/
# sudo systemctl restart "$DASHBOARD_STATIC_SERVICE"
```

After deploying, confirm the dashboard origin and the HTTPS API origin are listed in the backend's `ATHENA_ALLOWED_ORIGINS`, clear the browser cache if an old hashed bundle is still referenced, and sign in again. Roll back by checking out the previous commit and rebuilding the same way.

## Demo mode

Demo mode is an explicit, isolated preview for UI work without a backend:

```bash
cd dashboard
VITE_ATHENA_DEMO_MODE=true npm run dev
```

Or copy `.env.example` to `.env.local` (gitignored) and set `VITE_ATHENA_DEMO_MODE=true`, then restart the dev server.

Demo mode:

- Uses the in-memory `MockAthenaApi` adapter only. It never contacts the backend or an LLM provider.
- Contains synthetic conversations, long-term memories, tasks, reminders, briefings, research sources and saved research runs, allowlisted demo file roots/documents, routing state, model registry entries, health, model-test results, Google integration state and synthetic host/service/backup metrics that reset on page reload. The synthetic demo Google account is already connected (`demo.student@example.invalid`) with only Calendar read enabled, writes disabled, Calendar consent granted and sample audit events; connect/disconnect/consent/check actions mutate synthetic demo state only. The System page labels demo metrics as synthetic and reports wake-word status as deferred.
- Is clearly marked with a `Demo mode` banner, a `Demo` status pill, a sidebar notice and synthetic reply text.
- Does not provide a real login, provider status, search, page fetching, file access or persistent chat. Voice uses a synthetic demo recorder and synthetic stream (no real microphone capture, no backend or provider requests). It is not a fallback for live mode.

## Configuration

Vite exposes only `VITE_`-prefixed variables to browser code, and everything exposed this way is public in the built bundle. Never add API keys, OAuth secrets, session cookies or backend-only values here.

| Variable | Default | Purpose |
| --- | --- | --- |
| `VITE_ATHENA_API_BASE_URL` | `http://127.0.0.1:8000` | Backend base URL. Loopback may use `http` or `https`; non-loopback hosts such as Tailscale Serve must use `https`. No embedded credentials, query string or fragment. |
| `VITE_ATHENA_DEMO_MODE` | unset (`false`) | Set to the exact value `true` to select the isolated synthetic demo adapter. Any other value stays in live mode. |

See `.env.example` for a template. Local `.env` and `.env.*` files are gitignored in this folder; `.env.example` is tracked.

## Scripts

Run these from `dashboard/`:

| Command | What it does |
| --- | --- |
| `npm install` | Install dependencies (use `npm ci` for lockfile-exact installs). |
| `npm run dev` | Start the Vite dev server on `127.0.0.1:5173` (or `ATHENA_DASHBOARD_HOST` if set). |
| `npm run build` | Type-check, then produce the production bundle in `dist/`. |
| `npm run preview` | Serve the production bundle on `127.0.0.1:4173` (or `ATHENA_DASHBOARD_HOST` if set). |
| `npm run lint` | Run ESLint across the dashboard sources and config. |
| `npm run typecheck` | Run `tsc --noEmit` in strict mode. |
| `npm run test` | Run the offline Vitest suite once. |
| `npm run test:watch` | Run Vitest in watch mode. |

Secondary pages (Today, Tasks, Research, Files, System, Google, Intelligence, Memory, Workspace, Permissions and Settings) are lazy-loaded with `React.lazy` and a shared `Suspense` loading fallback. Chat, login, sidebar and topbar remain eagerly loaded.

## Design system

The dashboard uses a calm butler-inspired visual language: dark by default, a matching warm-paper light theme, one teal accent, serif display headings, quiet motion and short copy. The design pass is documented phase by phase in [`../docs/design-progress.md`](../docs/design-progress.md) and [`../docs/design-decisions.md`](../docs/design-decisions.md).

- **Tokens:** `src/styles/tokens.css` defines typography, spacing (4/8px scale), radii, motion durations/easings, layout sizes, shadows, syntax colours and the dark/light/auto colour palettes. Dark is the default; `:root[data-theme='light']` and `:root[data-theme='auto']` (with a `prefers-color-scheme: light` block) override them. `*-soft` tokens are background surfaces and `*-ink`/strong tokens are for text on those surfaces; all text pairings meet WCAG AA.
- **Styles:** CSS is split into `tokens.css`, `base.css`, `components.css`, `shell.css`, `landing.css`, `chat.css`, `pages.css`, `responsive.css`, `styleguide.css` and `utilities.css`, imported through cascade layers (`@layer tokens, base, components, pages, utilities;`). A `prefers-reduced-motion: reduce` block disables non-essential animation, view transitions and orb motion.
- **Themes:** `useTheme` supports `dark`, `light` and `auto` and stores the choice only under `athena.theme` in `localStorage`. An inline head script resolves the theme before paint, and the single `theme-color` meta is kept in sync with the resolved theme (`#0c1211` dark / `#f4f3ee` light).
- **Fonts:** Inter Variable, Newsreader Variable (display/serif) and JetBrains Mono Variable are self-hosted as Latin variable woff2 files with their OFL licences under `src/assets/fonts/`. Inter is preloaded; nothing is fetched from Google Fonts or another CDN at runtime.
- **Brand assets:** `public/favicon.svg`, maskable PNGs under `public/icons/` and `public/manifest.webmanifest` are local files; there are no remote images, analytics or favicon services.
- **Signature components:** the Today home page (greeting, briefing, due tasks, reminders, Google status, system vitals, search allowance), the Ctrl/⌘K command palette, the five-slot mobile tab bar with a focus-trapped More sheet, `Markdown` + `CodeBlock` (sanitised GFM, safe links, lazy highlight.js copyable code blocks), `CitationPill`/`SourceList`, friendly `ApprovalCards`, and the state-driven voice orb with a linear input meter. Motion helpers live in `src/lib/motion.ts` (View Transitions with a synchronous fallback); loading states use skeleton lines.
- **Styleguide:** a hidden development/demo-only page at `/?styleguide` (also reachable from the command palette) shows the colour tokens, typography, controls, citation pills, source lists, activity chips, approval cards and Markdown/code rendering. It is not linked from production navigation and is not part of the live app surface.
- **Accessibility:** landmarks, skip link, visible focus rings, labelled controls, live regions, AA contrast, `prefers-reduced-motion` and `prefers-color-scheme` support. Axe-core audits of all pages, overlays and the login screen (dark/light, desktop/mobile) report zero violations.
- **Bundle:** Vite splits React (`react-vendor`) and Markdown/sanitise (`markdown-vendor`) into long-lived chunks, keeps secondary pages lazily loaded, and lazy-loads highlight.js languages; no chunk exceeds 500 kB. Production builds make no external network requests. Demo mode's `MockAthenaApi` is only loaded when demo mode is enabled.

Screenshots from the design pass are kept locally under `dashboard/.screenshots/` (gitignored; baseline, per-phase and login captures).

## Backend API used

The dashboard calls only the documented backend endpoints:

| Method and path | Use |
| --- | --- |
| `GET /health` | Backend liveness check. |
| `GET /ready` | Readiness, database/auth status, and the actual configured provider/model label. Also reads the optional non-blocking `checks.voice` readiness block (enabled/ready, STT/TTS providers/models and safe reasons) to enable or explain unavailable voice input. The documented `503` readiness body is parsed as a not-ready state instead of a transport error. |
| `POST /auth/login` | Exchange the local password for the backend's `HttpOnly` session cookie (optional `device_name`). |
| `GET /auth/session` | Check whether an existing session is valid. |
| `POST /auth/logout` | End the current session. |
| `GET /conversations?limit=50` | List recent conversations for the sidebar (optional `space_id`). |
| `GET/PUT /auth/devices...` (`GET /auth/devices`, `PATCH/DELETE /auth/devices/{id}`, `POST /auth/devices/revoke-others`) | List/rename/revoke named device sessions. |
| `PUT /conversations/{id}/space`, `GET/POST /spaces`, `PATCH/DELETE /spaces/{id}` | Spaces list/create/edit/delete and conversation space binding. |
| `GET /conversations/{id}/draft`, `PUT /conversations/{id}/draft` | Server-side drafts per conversation. |
| `GET/PUT /ui/state` | Server-side handoff state: last conversation, scroll offsets and active space. |
| `GET /conversations/{id}/messages/{message_id}/events?after_seq=` | Reattach to a durable streaming generation; honours `Last-Event-ID`. |
| `POST /conversations/{id}/messages/{message_id}/cancel` | Cancel a running generation. |
| `GET /conversations/{id}/messages/{message_id}/context` | Bounded "Why this answer" references (routing, model, space, memory titles, style-note count, tool summaries, sources). |
| `POST /intent/parse`, `GET/PUT /style-notes` | Deterministic task/reminder intent previews and persistent style notes. |
| `GET /capture/status`, `PUT /capture/settings`, `POST /capture/poll`, `GET /capture/inbox`, `PATCH /capture/inbox/{item_id}` | Capture inbox status/settings/poll and accept/dismiss summaries. |
| `POST /images` | Raw-body JPEG/PNG upload for vision-capable routes. |
| `GET /briefings`, `POST /briefings/refresh`, `POST /briefings/{id}/dismiss` | Proactive brief list, manual refresh and dismiss. |
| `GET /notifications`, `POST /notifications/read-all`, `POST /notifications/{id}/read`, `POST /notifications/{id}/dismiss` | In-app notification center state. |
| `GET /notifications/push`, `POST /notifications/push/subscriptions`, `DELETE /notifications/push/subscriptions/{id}`, `POST /notifications/push/test` | Phone Web Push status, this-device browser subscription enable/remove and rate-limited test notification. |
| `GET /activity`, `POST /activity/{id}/undo` | Activity feed and bounded undo. |
| `GET /permissions` | Booleans/names-only connections and services summary. |
| `GET /tools/policy`, `POST /tools/trust`, `DELETE /tools/trust/{tool_name}` | Tool policy plus local trust offers/rules. |
| `GET /settings/overview`, `PUT /settings/preferences`, `POST /settings/checklist/dismiss`, `POST /settings/checklist/restore`, `POST /settings/search-cache/clear`, `POST /settings/provider-test` | Settings preferences, checklist, search-cache maintenance and rate-limited safe provider tests. |
| `POST /conversations` | Create a conversation when the first message is sent from the landing view. |
| `GET /conversations/{id}/messages` | Load a selected conversation's messages, including assistant routing attribution. |
| `PUT /conversations/{id}/override` | Set or clear (`model_key: null`) a conversation-scoped model override. |
| `POST /conversations/{id}/messages` with `stream: true` | Stream `start`, `delta`, `done` and `error` SSE events for a reply. Optional body fields `task_category` and `temporary_model_key` select the task route and one-message override. |
| `GET /intelligence` | Load the protected model registry, providers, routing mode, task routes, policy and recorded health. No secrets are returned. |
| `PUT /intelligence/mode` | Save `auto` or `manual` routing mode with `manual_model_key` when manual is selected. |
| `PUT /intelligence/tasks/{category}` | Save an ordered fallback list for one task category, or reset it with an empty list. |
| `POST /intelligence/models/{key}/test` | Run a small synthetic test prompt through the backend for one model. The backend returns `200` with `ok: false` for provider failures, `409` for unavailable models and `404` for unknown keys. |
| `GET /memories` | List and search stored memories with optional `query`, `category`, `source`, `status`, `limit` and `offset` filters. |
| `GET /memories/{id}` | Load one memory with its provenance and correction/change history. |
| `POST /memories` | Create a stored memory directly; the backend validates the input and rejects secret-like content. |
| `PUT /memories/{id}` | Edit or correct a stored memory. Content changes are recorded as corrections with history. |
| `DELETE /memories/{id}` | Permanently delete a stored memory and its history after UI confirmation. |
| `GET /memories/export` | Download a versioned JSON export of stored memories and history. |
| `POST /voice/turns` | Send one explicitly recorded audio blob as the raw request body with optional `conversation_id`, `task_category` and `temporary_model_key` query parameters; parse the `session`, `state`, `transcript`, `turn`, `assistant`, `speech`, `done`, `error` and `cancelled` SSE events. |
| `DELETE /voice/sessions/{session_id}` | Cancel an active owned voice session when the user cancels or interrupts/barges in. |
| `GET /tasks`, `POST /tasks`, `GET /tasks/{id}`, `PATCH /tasks/{id}`, `POST /tasks/{id}/complete`, `POST /tasks/{id}/archive` | Persisted task CRUD/search, completion and archival. |
| `GET /reminders`, `POST /reminders`, `GET /reminders/deliveries`, `GET /reminders/{id}`, `POST /reminders/{id}/cancel` | Persisted reminders, upcoming/delivery history and cancellation. |
| `GET /briefings/daily`, `GET /briefings/weekly` | Timezone-aware daily and weekly briefings. |
| `GET /research/status`, `POST /research/search`, `POST /research/read`, `GET /research/sources`, `GET /research/sources/{id}`, `POST /research/synthesize`, `POST /research/ask`, `GET /research/runs`, `GET /research/runs/{id}` | Search provider status, web search, SSRF-safe page fetch/extraction, stored sources, fetched-only synthesis with citations, the streaming mode-based research pipeline (`progress`/`final`/`error` SSE events) and saved research-run history/reopen. |
| `GET /search/usage` | Provider budgets/usage, circuit breaker state and cache stats for the Research page usage panel. |
| `GET /files/roots`, `GET /files/list`, `POST /files/process`, `GET /files/documents`, `GET /files/documents/{id}`, `POST /files/search`, `POST /files/analyze`, `POST /files/summarize`, `POST /files/delete` | Allowlisted file browsing, local document extraction, local search, table analysis, consent-gated summaries and confirmed processed-record deletion. |
| `GET /tools`, `POST /tools/execute`, `GET /tools/approvals`, `POST /tools/approvals`, `GET /tools/approvals/{id}`, `POST /tools/approvals/{id}/approve`, `POST /tools/approvals/{id}/reject`, `POST /tools/approvals/{id}/execute` | Tool catalog/model schemas, free-tool execution and exact-argument approval workflow (Dashboard Phase 6 pages call the productivity/research/files APIs; tool endpoints are available to backend clients). |
| `GET /google/status`, `POST /google/oauth/start`, `POST /google/disconnect`, `PUT /google/consent`, `GET /google/audit`, `POST /google/check` | Google connection/configuration/scope status, OAuth authorization URL start (the browser navigates to Google), confirmed disconnect/revocation result, per-service data-sharing consent, safe audit history and minimal read-only service checks. No client secret or tokens are sent to the browser. |
| `GET /system/status` | Read-only host/backend/service/database/backup/wake-word monitoring snapshot. The System page refreshes it every 10 seconds while visible, shows stale/unavailable states and never calls the disabled restart endpoint or runs shell commands. |

The client validates response payloads and SSE frames before updating the UI, normalizes errors into safe messages, and never displays raw stack traces or backend exception details. Health, readiness, registry, routing state, health, memory, identity-backed replies, voice readiness and model-test results come from the backend (or are explicitly marked as synthetic in demo mode); nothing is fabricated in live mode.

### Model routing and the Intelligence page

- The sidebar switches between **Today**, **Chat**, **Tasks**, **Research**, **Files**, **Google**, **Workspace**, **Memory**, **Permissions**, **Settings**, **Intelligence** and **System**; **Today** or **Chat** is the default view per Settings. On narrow screens a five-slot tab bar (Today, Chat, Tasks, Research, More) exposes the same destinations. The Ctrl/⌘K command palette reaches every view. The topbar bell opens the notification drawer; compact mode (`.app-shell--compact`) tightens spacing.
- Chat landing and thread views include routing controls: choose a **Task type** (`everyday_conversation`, `reasoning`, `coding`, `research_analysis`, `summarization`, `tool_action_planning`) and an optional **This message only** model override. An active conversation also exposes a **This conversation** override. **Manage models** opens the Intelligence page.
- Routing precedence is one-message override, then conversation override, then global mode. A temporary override is sent as `temporary_model_key`, explains that it reverts after sending, clears after the request finishes or is stopped, and is never persisted as a conversation or global setting.
- **Auto** routing lets the backend choose an eligible enabled, configured model by task category, required capabilities, priority, health and cooldown, with ordered per-task fallback. **Manual** routing pins requests to one selected model and fails clearly if that model is unavailable instead of silently falling back.
- Assistant messages display the actual provider/model reported by the backend, the route mode, task category and a **Fallback used** marker when applicable. Rows returned by `GET /conversations/{id}/messages` and stream `done` events carry the optional attribution fields.
- The Intelligence page shows the registry (models, capabilities, assigned tasks, priority, timeout, warnings, availability, health/latency/last success/failure/cooldown), providers (configuration state, base URL, data-policy summary and warnings, never credential values), routing mode controls, task fallback reordering/reset, routing policy, and a **Test model** action. Unavailable models are labelled with the backend's availability reason and cannot be selected or tested.
- Quota is displayed as `unknown` unless the backend reports a reliable quota value; Phase 3 always reports `unknown`. The page does not guess provider limits.
- Invalid registry configuration (`model_registry_invalid`), unavailable models (`model_unavailable`), invalid selections and offline/backend errors are shown explicitly with retry paths where appropriate. When readiness reports `invalid_model_registry` or `no_enabled_model`, chat is disabled with a tailored banner and composer hint.
- The dashboard contains no hardcoded live model IDs in UI components; labels and model keys come from `GET /intelligence`. Demo mode uses clearly synthetic demo model keys and values.

### Memory page

- **Memory** in the sidebar opens the persistent memory view. Stored memories are kept distinct from conversation history: the page explains that editing or deleting a memory does not remove chats or messages from **Recent conversations**.
- Memories can be searched (SQLite FTS5-backed on the backend) and filtered by category, provenance source and status. Each card shows category, source, status, confidence, optional subject and update timestamp.
- **Inspect** opens a detail panel with full content, provenance fields, conversation/supersession links, timestamps and the correction/change history. **Edit** opens the memory form; saving a content change is recorded as a correction. **Delete** requires explicit confirmation before calling the delete endpoint.
- **Add memory** saves a category, content, optional subject and confidence directly to local memory without sending it to an LLM. Secret-like content is rejected with a visible safe error; the UI also reminds users not to store secrets.
- **Export memories** downloads a versioned JSON file of stored memories and their history through the backend endpoint. The page includes loading, empty, error, retry and action-error states.
- Live mode reads and writes the backend's SQLite memory through authenticated endpoints. Demo mode shows clearly synthetic seeded memories and supports the same search, create, correction, supersession, delete and export flows in memory only.

### Tasks page

- **Tasks** in the sidebar opens persisted tasks, reminders and briefings. Briefing cards show daily and weekly counts, overdue tasks, tasks due and overdue reminders for the browser's detected IANA timezone (falling back to `Asia/Kolkata` and `UTC`).
- Tasks can be searched and filtered by status and priority, created, started/reopened, edited, completed and archived. Archive requires an explicit confirmation because archived tasks are retained and cannot be edited or completed. Reminders can be created with title, optional note, timezone-aware date/time, recurrence (`none`, `daily`, `weekly`, `monthly`) and optional linked task. Cancelling a pending reminder requires explicit confirmation; delivered reminders are shown as non-cancellable.
- Loading, empty, stale-refresh warning, retry and dismissible action-error states are displayed. All dates are converted to explicit ISO-8601 instants with offsets before sending.

### Research page

- **Research** shows the configured search provider status, privacy note, max results and source counts from `/research/status`, plus a **Search budgets & cache** panel from `/search/usage` (per-provider configured state, monthly budget, day/month usage, remaining budget, soft-limit and circuit state, cache entries/hits/size and last safe error code). If no provider is configured, it explains that search is unavailable — with the exact no-provider message — while direct URL reading remains usable.
- **Ask research** runs the mode-based pipeline via `POST /research/ask`. Choose `quick`, `standard` (default) or `deep`, then watch live SSE progress (`planning`, `searching` with provider, `reading`, `checking_gaps`, `writing`). The final card shows the answer as plain text (never rendered as HTML), `[S#]` citations and sourced cards, mode/grounding/attribution details, and errors are shown clearly without claiming success (including the `503 search_not_configured` message).
- **Recent runs** lists saved runs from `GET /research/runs` (newest first, with status, mode, question and source/citation counts). **Open saved run** fetches `GET /research/runs/{id}` and reopens the stored answer, citations, sources and grounding without re-running searches; saved answers are rendered as plain text. Failed or cancelled runs show their safe status/error details without claiming an answer exists.
- Running a search stores results as **unverified snippets**; each card is clearly marked as unverified and includes a source link. **Open & extract** fetches and extracts the page through the backend; only fetched sources show extracted text and can be selected for synthesis. Failed fetches are shown as not read and can never be selected or cited.
- The sources library can be filtered by status and inspected in a detail panel. Fetched source content is labelled as untrusted external content. Synthesis sends only selected fetched source IDs; the result displays the answer, citation links, any invalid citation markers/warnings, grounding flags and model attribution from the backend. Errors are shown without fabricating a result.

### Files page

- **Files** shows allowlisted roots as opaque labels with availability state. If file access is disabled, the page explains that `ATHENA_FILE_ALLOWED_ROOTS` must be configured on the backend. Folder browsing uses relative paths with breadcrumbs, loading/empty/error states and support badges; unsupported files are listed but cannot be processed.
- Processing a supported file creates a local processed-document record. The document list shows metadata only (name, relative path, size, word count, source modified time, warnings, table count, root availability). Inspecting a document loads its extracted text and tables; local search searches only locally stored extracted text and shows snippets/matched terms.
- Table analysis supports row preview, column description and aggregate operations (`count`, `sum`, `avg`, `min`, `max` with optional group-by and filter) with bounded results and truncation indicators.
- Local summaries run without external calls. External summaries require ticking an explicit consent checkbox before the button enables; the result shows whether external processing occurred, characters sent, truncation and attribution. Deleting a processed record requires explicit confirmation and the UI states that only the stored record is removed, never the original file.
- Loading, empty, error/retry, action-error and truncation states are shown. Absolute local paths are never requested or displayed by the dashboard.

### Google Integrations page

- **Google** in the sidebar loads the authenticated `/google/status` and `/google/audit` endpoints. The page shows whether Google integration is enabled/configured, connection/account/token state, the exact OAuth redirect URI, enabled read services, write features (disabled by default), required/granted/missing scopes with descriptions, per-service read/write scopes and availability, per-service consent toggles, limitations, recent safe audit events and Google Cloud setup notes.
- **Connect / Reauthorize** calls `POST /google/oauth/start` and navigates the browser only after validating that the returned authorization URL uses HTTPS. Demo mode generates a synthetic URL and never redirects or uses the network.
- **Disconnect** requires explicit confirmation before calling `POST /google/disconnect`; the page reports Google's revocation result honestly (including when local tokens were deleted but revocation could not be confirmed).
- **Service checks** call `POST /google/check` and display the returned pass/fail result, error code and time. A denied/failed check is labelled failed and never shown as success. Buttons remain disabled for services that are not enabled, consented and scoped.
- **Consent** toggles call `PUT /google/consent` for one explicit service after confirmation in the backend; withdrawing consent hides corresponding tools in future chat sessions.
- The dashboard never receives or displays the Google client secret or access/refresh tokens, and stores no Google tokens in browser storage. Classroom stays read-only and Google Tasks stay separate from ATHENA-native tasks.
- Demo mode shows a synthetic connected Google account with Calendar read enabled, all writes disabled, consent controls, service checks and synthetic audit entries, with no network requests.

### Voice push-to-talk

- **Explicit capture only:** the microphone is requested only when you press **Voice** (`Start voice input`). There is no always-on or background listening. In live mode the recorder uses `navigator.mediaDevices.getUserMedia` and `MediaRecorder`, selects a supported audio MIME type (for example `audio/webm;codecs=opus`), shows a lightweight input-level meter, auto-stops at 60 seconds (matching the backend default), and releases tracks when stopped, cancelled or disposed. Pressing **Send voice** stops and sends the recording; **Cancel voice** discards it without uploading.
- **Transport and cancellation:** the recorded Blob is POSTed as the raw body to the authenticated `POST /voice/turns` endpoint and the response is parsed as SSE. No WebSocket/WebRTC or extra client dependencies are used. The audio is held in memory and is not stored in `localStorage`/`sessionStorage` or logged by the dashboard. Cancelling or interrupting sends `DELETE /voice/sessions/{session_id}` and aborts the stream.
- **Pipeline states:** the voice controls accurately show `idle`, `permission_request`, `listening`, `transcribing`, `thinking`, `speaking`, `interrupted` and `error`, with live-region status text and a transcript/“Heard” line once recognized. Errors are safe messages with a Dismiss action.
- **Interruption/barge-in:** pressing the microphone while transcribing, thinking or speaking interrupts ATHENA, stops playback, cancels the backend session/turn and marks an interrupted streaming reply as `Stopped`/cancelled before starting a new recording. If the turn had not started yet, its optimistic user message is discarded. This lets you stop spoken playback and begin another turn.
- **Playback:** the default backend TTS provider is `browser`, returning text chunks that are queued sequentially through the browser's local `speechSynthesis`. When the backend is configured for optional server TTS, WAV chunks arrive as base64 in `speech` events and are played sequentially by the same queue. If TTS fails, the assistant reply stays visible in the conversation and a notice explains that spoken audio was unavailable. Stopping or interrupting cancels queued and current playback.
- **Voice availability and fallback:** voice is enabled only when `/ready` reports the voice check ready. If voice is disabled, speech-to-text is unconfigured or text-to-speech is unconfigured, the microphone button is disabled with the backend's safe reason (for example “Speech-to-text is not configured on the backend…”) while the text composer remains usable. Chat remains an independent path and is not blocked by voice availability.
- **Timings/benchmark path:** a completed turn's `done.timings` (`stt_ms`, `llm_ms`, `tts_first_chunk_ms`, `total_ms`) is shown in the idle voice status row as `STT … ms · LLM … ms · first speech … ms · total … ms`. Use a real approved session for opt-in latency benchmarking; no live provider/microphone benchmark is run in the offline test suite.
- **Privacy:** speech provider credentials never reach the browser. Microphone audio goes only to the ATHENA backend, which forwards it to the configured STT provider; with browser TTS, reply text is synthesized locally in the browser. Check `backend/README.md` for Groq data-handling notes before opting in.
- **Demo mode:** uses `DemoVoiceRecorder` and the synthetic `MockAthenaApi` voice stream with clearly synthetic transcript/reply text. It does not call `getUserMedia`, the backend or any provider.

### Stop / cancel

Stop is supported by the existing backend: aborting the streaming request closes the client connection, and the backend's documented client-disconnect handling persists the partial reply as `cancelled`. The dashboard aborts the `fetch`/stream reader and marks the partial assistant message as `Stopped`. Stop is shown only while a reply is streaming. Voice turns additionally support **Cancel voice**, interruption/barge-in and backend session cancellation as described above.

## Behaviour and accessibility

- First load in live mode checks the backend session; unauthenticated users see the sign-in screen. Session expiry (HTTP `401`) returns to sign-in with a session-ended notice.
- Loading, empty, offline, backend-error, permission-denied, provider-not-configured, invalid-registry, no-enabled-model, retry and session-ended states are handled explicitly. Errors distinguish retryable send failures from failures that occurred after streaming started.
- Messages are rendered through the safe Markdown pipeline (`react-markdown` + `remark-gfm` + `rehype-sanitize`, no raw HTML and no `dangerouslySetInnerHTML`): links are limited to `http`, `https` and `mailto`, open in a new tab with `rel="noopener noreferrer"`, and other protocols become plain text; images are shown as plain links; fenced code blocks get a copy button and lazy, token-based syntax highlighting. Messages include timestamps, streaming dots/cursor, cancelled/failed status, source citation pills, safe error notices and routing attribution. Replies are sent to the configured backend provider only; the browser never contacts the provider directly.
- The theme defaults to dark and can be set to light, dark or auto (follow the OS) from the topbar; the explicit choice is stored under `athena.theme` in `localStorage`.
- Semantic landmarks and buttons, a skip link, visible focus rings, labelled controls, live-region announcements, keyboard-friendly composer (`Enter` sends, `Shift+Enter` inserts a newline), Escape-to-close mobile navigation and reduced-motion support are included.
- Phone and narrow layouts use a drawer sidebar; desktop uses a persistent conversation sidebar. The composer, routing controls, message stream, Tasks, Research, Files, Memory and Intelligence views adapt to small viewports.
- Messages use the safe Markdown renderer described above; message editing/regeneration and onboarding are not implemented. Profile settings live on the dedicated Settings page (non-secret preferences, style notes, devices, checklist, provider tests, safe maintenance); secrets stay in `.env`. The Intelligence page inspects and configures routing; it does not edit `config/models.yaml` or provider credentials from the browser. The Memory page edits stored memories only; it does not edit `config/identity.yaml` or conversation history. The Tasks/Research/Files/Workspace pages use only the documented backend APIs and do not access the local filesystem, search providers or LLM providers directly. Voice controls disable conflicting text composer/starters while a voice turn is active and expose labelled buttons, status live regions, a linear microphone-level meter and status announcements. Image uploads are re-encoded client-side to strip metadata and discarded with the backend hint when vision is unavailable; share-target URLs are stripped after reading and no extra browser storage is used.

## Tests and offline validation

```bash
cd dashboard
npm run lint
npm run typecheck
npm run test
npm run build
```

The Vitest suite runs entirely offline with mocked network calls and synthetic data. It covers:

- Incremental SSE parsing (split chunks, CRLF, multi-line data, comments, finish).
- Configuration validation and live-vs-demo selection.
- Live API request shape, credentials, readiness `503`, error normalization, SSE streaming, abort cancellation and incomplete streams.
- Live Phase 3 API client: `GET /intelligence` parsing/validation, conversation override set/clear, auto/manual mode payloads, encoded task-route updates, model-test POST, conditional `task_category`/`temporary_model_key` stream fields, assistant attribution validation and `model_unavailable` errors.
- Live Phase 4 API client: memory list query filters, detail loading, create/update/delete request methods and bodies, export parsing and malformed payload rejection.
- Demo adapter streaming, cancellation, synthetic-data labelling, synthetic registry/unknown quota, manual/auto routing, task route reorder/reset, conversation and temporary override precedence, rejected unavailable overrides with no saved turn, model-test health updates, synthetic seeded memories, memory search/filter, create/correction/supersession/history, delete/export and secret rejection.
- Live Phase 5 voice API client: raw-audio `POST /voice/turns` request shape/query parameters/credentials, SSE voice event parsing/validation (`session`, `state`, `transcript`, `turn`, `assistant`, `speech` browser/server, `done` timings/speech_error, `error`, `cancelled`), `DELETE /voice/sessions/{id}` cancellation and malformed payload rejection.
- Demo and live voice adapter/helper coverage: `MockAthenaApi` synthetic voice streams/cancel and voice readiness, `BrowserVoiceRecorder`/`DemoVoiceRecorder` lifecycle and permission/secure-context helpers, and `VoicePlayback` browser/server sequential playback and interruption with mocked browser APIs.
- Live Phase 6 API client: task list filters/CRUD/complete/archive requests, reminder list/create/cancel and briefing queries, research status/search/read/source detail/synthesis bodies and responses, research run list/detail requests with malformed payload rejection, `/search/usage` success/malformed payloads, SSE `POST /research/ask` progress/final/error/incomplete/malformed streams and 503 preflight, file roots/listing/process/document detail/search/analyze/summarize/delete requests, consent/confirmation error envelopes and malformed payload rejection.
- Demo Phase 6 adapter: synthetic task/reminder lifecycle and filters, timezone briefings, unverified search snippets, local fetch/failure handling, fetched-only synthesis citations, saved synthetic ask runs for history/reopen, allowlisted file browsing/processing, unsafe path/type/size/root rejections, table analysis, external consent gating and confirmed record deletion with no network calls.
- App flows for Phase 6 with an injected fake API: Tasks page briefings/create/complete/archive/cancel confirmations and task error/retry; Research page provider status, search, reading results, fetched-only selection/synthesis citations, ask mode selection, live progress, plain-text answer/script escaping, saved-run history reopen as plain text, failed saved-run status details, cited sourced cards, usage panel and clear no-provider errors; Files page roots/browsing/processing/table preview/external consent gate/delete confirmation and processing errors.
- Live Phase 7 API client: Google status, OAuth start, disconnect, consent, audit query/body and check requests, credential inclusion, backend error envelopes and malformed payload rejection.
- Demo Phase 7 adapter: synthetic connected Google state, disabled write features, seeded audit, consent updates, service checks, OAuth start and disconnect mutating demo state only with no network calls, plus validation errors.
- App flows for Phase 7 with an injected fake API: Google page connection/scope/service/audit render, Calendar check, consent toggle, confirmed disconnect, non-HTTPS authorization URL refusal/reauthorization warning and status error retry.
- App flows with an injected fake API include Phase 5 voice: explicit click before capture, demo voice turn, cancelling a recording without upload, speaking barge-in/interruption cancelling the session and starting a new recording, text chat remaining usable when STT is unconfigured, live microphone capture only after start, transcript/assistant streaming, TTS fallback notice and timings display.
- App flows with an injected fake API: demo streaming and Stop, demo Intelligence data and synthetic model test with no network access, live sign-in/session check, bad credentials, offline/login retry, boot retry, provider-not-configured gating, invalid-registry readiness gating, permission denied recovery, pre-stream failure retry, session expiry, conversation loading, Intelligence navigation and model/provider/quota display, mode changes, task-route reorder and reset, model test success/failure results, routing action errors and dismissal, invalid-registry explanation with retry, task/temporary override send options with temporary override revert, conversation override set/clear and assistant attribution/fallback rendering, Memory navigation with stored-vs-conversation distinction, live memory loading/filtering/detail history, and demo memory search, create, inspect/correct, delete confirmation and export.

Additional suites cover the UX overhaul: `api/uxPhase7Api.test.ts`, `uxPhase7Settings.test.tsx`, `api/pushApi.test.ts`, `lib/pushNotifications.test.ts`, `serviceWorker.test.ts`, `pushSettings.test.tsx` and the earlier phase API/hook/component tests for resilient chat, devices, smart input, spaces/capture/vision/briefs, notifications, trust/why-answer and settings. The Web Push suites cover live/mock subscription lifecycle, browser support/permission/key serialization, service-worker payload/click handling and Settings enable/test/remove/navigation flows. Live bundled-asset checks and the backend E2E flow are in `scripts/verify_ux_e2e.py` at the repository root.

No test calls the real backend, a live LLM/speech/search provider, a real webpage, Google APIs or a real microphone. Live backend checks are manual and must be done separately with the backend running and the dashboard origin allowed. In live mode, the **Test model** button on the Intelligence page sends a real test request through the backend to the selected provider, voice sends recorded audio to the configured STT/TTS providers, research search sends queries to the configured search provider, reading URLs fetches public webpages, external document summaries send a bounded excerpt to the configured LLM provider, and **Check ...** on the Google page sends a minimal read request to Google, so only use them when provider/Google access is intended and approved. Manual live voice checks (microphone permission, real transcription/reply, playback, barge-in and Tailscale HTTPS on a device), manual Phase 6 checks (configured search provider, webpage fetch/failure, allowlisted roots, table sample, consent gate and record deletion without touching originals), manual Phase 7 Google checks (configured Web application OAuth client, Tailscale Serve HTTPS redirect, consent, connect/callback, consent toggles, read-only service checks and disconnect/revocation) and the UX device checks (Android install/share-target, cross-device session revoke, Telegram delivery/privacy, real phone Web Push on an HTTPS Tailscale origin including iOS Home Screen install, lock-screen generic text and tap-to-open, notification actions and DevTools external-request audit) are still required for sign-off; see `docs/ux-guide.md`. Follow `docs/google-oauth-setup.md`; real Google authorization and any write actions require explicit approval.

## Local security notes

- The browser only needs `VITE_ATHENA_API_BASE_URL` and the optional demo flag. There are no API keys, LLM keys, Google client secret/tokens, speech/STT/TTS keys or server secrets in this app. The Google page displays only backend status metadata and a validated authorization URL; tokens stay in the protected backend file. Microphone audio is sent only to the ATHENA backend; the dashboard never contacts speech or Google API providers directly. For phone notifications the backend supplies only the VAPID public key; the private key never leaves the backend `.env`. The browser's push endpoint and keys are sent to the ATHENA backend for this device, and Settings responses never echo them back.
- All state-changing requests rely on the backend's session cookie plus its origin/host checks. The dashboard does not weaken those checks or add a proxy that bypasses them.
- Vite dev/preview binds to `127.0.0.1` by default. Direct network binding is available via `ATHENA_DASHBOARD_HOST` and `ATHENA_DASHBOARD_ALLOWED_HOSTS`, but Tailscale Serve HTTPS with loopback binding is preferred for phone/laptop access over the internet. Remote browser microphone access requires that HTTPS secure context; local loopback is also a secure context. Tailscale Funnel/public exposure requires explicit approval.
- Demo mode is opt-in at build/start time and never silently replaces live mode when the backend is offline. Demo mode does not access the real microphone or backend.
