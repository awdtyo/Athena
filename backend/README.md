# ATHENA Backend

FastAPI backend for single-user authenticated local text chat and browser push-to-talk voice, with a configurable model registry, deterministic/heuristic routing, resilient resumable generations, named device sessions, an application-owned identity, inspectable SQLite long-term memory, personal productivity (tasks, reminders, briefings), source-linked web research, allowlisted local document intelligence, a validated tool approval registry, official Google account integration (Gmail, Calendar, Classroom, Drive/Docs and Google Tasks; disabled by default), the UX overhaul features (spaces, capture inbox, ephemeral image input, proactive briefs, notification center with opt-in Telegram long polling and phone Web Push, activity undo and progressive local trust, why-this-answer context, in-app settings/preferences/checklist/maintenance), and read-only system monitoring, storage mount guard, SQLite backup/restore and a deferred wake-word extension point. Provider adapters use the OpenAI-compatible Chat Completions API. Groq is the enabled free default for chat and speech-to-text; browser `speechSynthesis` is the zero-cost default text-to-speech provider, with optional Groq Orpheus TTS. Google Gemini is an optional second OpenAI-compatible chat route shipped disabled by default; web search uses a free/zero-cost fallback chain (Tavily, Exa, self-hosted SearXNG, optional card-required Brave) with budgets and caching.

## Provider verification (checked 2026-12-17)

- **Groq:** official docs: [OpenAI compatibility](https://console.groq.com/docs/openai), [text generation/streaming](https://console.groq.com/docs/text-chat), [models](https://console.groq.com/docs/models), [rate limits](https://console.groq.com/docs/rate-limits), [your data](https://console.groq.com/docs/your-data).
  - Base URL: `https://api.groq.com/openai/v1`; endpoint: `POST /chat/completions`; auth: `Authorization: Bearer <key>`.
  - Configured models: `openai/gpt-oss-120b` and `openai/gpt-oss-20b` (both listed in the free model table at check time). The free table listed 10 RPM / 100 RPD / 8K TPM / 200K TPD for `openai/gpt-oss-120b`; quotas and model availability change, so verify your account console before relying on them.
  - Data-handling docs state inference customer data is not retained by default, except temporary logs (up to 30 days) for reliability/abuse monitoring, with optional Zero Data Retention controls. This is not a claim of "no training"; review current terms yourself.
- **Google Gemini (optional, disabled by default):** official docs: [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai), [pricing/free tier](https://ai.google.dev/gemini-api/docs/pricing), [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [terms](https://ai.google.dev/gemini-api/terms).
  - Base URL: `https://generativelanguage.googleapis.com/v1beta/openai`; endpoint: `POST /chat/completions`; auth: `Authorization: Bearer <key>`.
  - Configured optional model: `gemini-3.5-flash-lite`. Streaming and function calling are supported by the OpenAI compatibility layer.
  - Gemini free-tier content may be used to improve Google products. The project terms warn against submitting sensitive, confidential or personal information on the free tier. Review current terms before enabling this route.
- No live provider call was made during development or tests. Live testing requires configured credentials and explicit approval.

## Speech provider verification (checked 2026-12-18)

Official docs reviewed: [Speech to Text](https://console.groq.com/docs/speech-to-text), [Text to Speech](https://console.groq.com/docs/text-to-speech), [Orpheus TTS](https://console.groq.com/docs/text-to-speech/orpheus), [models](https://console.groq.com/docs/models), [rate limits](https://console.groq.com/docs/rate-limits) and [your data](https://console.groq.com/docs/your-data). No live speech API call was made; quotas, preview model IDs and policies can change, so re-check the console before relying on them.

- **Groq STT (`whisper-large-v3-turbo`):** `POST https://api.groq.com/openai/v1/audio/transcriptions` with `Authorization: Bearer <key>`. The free-tier docs listed a 25 MB maximum file size and accepted audio formats including `webm`, `wav`, `ogg`, `m4a`, `flac`, `mp3` and `mp4`. The free-plan rate-limit table listed 10 RPM / 100 RPD / 1.8K audio-seconds-per-hour (ASH) / 7.2K audio-seconds-per-day (ASD). The backend defaults to a 10 MiB upload bound, above which requests are rejected before forwarding.
- **Groq TTS (`canopylabs/orpheus-v1-english`, optional):** `POST https://api.groq.com/openai/v1/audio/speech`. The docs listed Orpheus as a preview model, voices `autumn`, `diana`, `hannah`, `austin`, `daniel` and `troy`, a maximum input of 200 characters per request and `wav` output only. The free-plan table listed 10 RPM / 100 RPD / 1.2K TPM / 3.6K TPD and model pricing of $22 per 1M characters. ATHENA keeps browser `speechSynthesis` as the default TTS and splits streamed replies into bounded chunks (maximum 200 characters) when server TTS is enabled.
- **Groq data handling:** Groq's Your Data page states inference customer data is not retained by default, while inputs/outputs may be temporarily logged (up to 30 days) for reliability and abuse monitoring, with Zero Data Retention controls available. Its endpoint table includes audio transcription and speech endpoints, and data is retained in US GCP buckets. This is not a "no training" guarantee; review current official terms and choose whether you accept sending microphone audio and reply text to Groq.
- **Browser TTS:** uses the browser's local `speechSynthesis` API. It needs no speech credential and sends no reply text to Groq for speech synthesis. Browser/voice availability varies by device and browser voice list.

## Search provider notes (Phase 6)

No live search, webpage fetch or LLM call is made by the offline test suite. Re-check current official provider documentation, free-tier credits/limits and data-handling terms in your account console before configuring a key or sending real queries. See `docs/searxng-pi.md` for the full provider chain, budgets, SearXNG setup and research pipeline details.

- **Provider order:** `ATHENA_SEARCH_PROVIDER_ORDER` defaults to `tavily,exa,searxng`. The legacy `ATHENA_SEARCH_PROVIDER=tavily|brave` places `brave` first when selected. Unconfigured providers are skipped; retryable failures fall back to the next provider, and authentication failures skip the same provider id while still trying others. A circuit breaker opens per provider after `ATHENA_SEARCH_CIRCUIT_FAILURE_THRESHOLD` failures for `ATHENA_SEARCH_CIRCUIT_COOLDOWN_SECONDS`.
- **Tavily (default, `ATHENA_TAVILY_API_KEY`):** `POST https://api.tavily.com/search` with `Authorization: Bearer <key>`, basic search depth and `include_answer`/`include_raw_content` disabled. The adapter records that search queries are sent from this device to Tavily, that Tavily's free Researcher plan may use query data to improve its services unless the account's "Allow Use of Query Data" setting is disabled, and that basic search costs 1 credit from the 1,000-credit monthly free allowance. This mirrors the adapter's privacy note; it is not a fresh verification of current terms.
- **Exa (`ATHENA_EXA_API_KEY`):** `POST https://api.exa.ai/search` with `x-api-key`/Bearer auth, `numResults`, `type: "auto"` and `contents: {highlights: true}`.
- **SearXNG (`ATHENA_SEARXNG_URL`):** self-hosted JSON endpoint on a loopback or private address only; no key. `GET {base}/search?q=...&format=json&language=en`; JSON output must be enabled in SearXNG's settings. Credentials, query strings, fragments and traversal are rejected, and the host must resolve to a loopback/private address.
- **Brave Search (optional, card required, not in default order):** `GET https://api.search.brave.com/res/v1/web/search` with `X-Subscription-Token`. The adapter records that Brave's free tier uses a monthly credit and requires a card on file, and that query logs may be retained by Brave for up to 90 days. Do not enable it unless you accept that requirement; select it with `ATHENA_SEARCH_PROVIDER=brave` or add it to the order.
- **Budgets/caches:** monthly budgets default to Tavily 1000, Exa 1000 and SearXNG 0 (uncapped), with a soft stop at 90% of budget. Results are canonicalized (tracking parameters stripped), deduplicated and capped per domain (`ATHENA_SEARCH_PER_DOMAIN_CAP`, default 2). Search/page caches live in SQLite with bounded entries/size, recency TTL and negative caching; `ATHENA_SEARCH_CACHE_BYPASS=true` skips search cache reads. `GET /search/usage` exposes provider budgets/circuit state, cache stats and the last safe error code.
- Serper is not implemented. Search providers are replaceable through the `SearchProvider` protocol in `backend/app/search.py`.

## Dependency setup

Use a project-local virtual environment, never a system-wide install.

**Laptop-side (this checkout, not an SSHFS mount):**

```bash
cd /home/aditya/Desktop/Projects/Athena
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
```

**Pi-side (run over SSH on the Pi; project on project storage):**

```bash
cd /mnt/seafile/athena
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
```

Do not install Pi dependencies into the laptop and do not create the Pi venv on the microSD root filesystem.

## Configuration

Copy `.env.example` to `.env` and fill it locally; `.env` is gitignored. Never commit secrets or put them in `config/models.yaml`, SQLite, logs or frontend assets.

```bash
cp .env.example .env
.venv/bin/python scripts/hash_password.py   # put hash in ATHENA_AUTH_PASSWORD_HASH
```

Set at least:

- `ATHENA_AUTH_PASSWORD_HASH` (scrypt hash from the script)
- `ATHENA_GROQ_API_KEY` (Groq API key; `ATHENA_LLM_API_KEY` remains supported as a legacy fallback)
- On the Pi: `ATHENA_DATA_DIR=/mnt/seafile/athena/data`, `ATHENA_LOG_DIR=/mnt/seafile/athena/logs`

Optional Phase 3 settings:

- `ATHENA_GEMINI_API_KEY` for the disabled-by-default Gemini route.
- `ATHENA_MODELS_CONFIG_FILE` (default `config/models.yaml`).
- `ATHENA_ROUTING_MAX_ATTEMPTS` (1–5, default 3).
- `ATHENA_ROUTING_COOLDOWN_SECONDS` (default 60).
- Shared adapter settings: `ATHENA_LLM_CONNECT_TIMEOUT_SECONDS`, `ATHENA_LLM_MAX_OUTPUT_TOKENS`, `ATHENA_LLM_TEMPERATURE`.

Optional Phase 4 settings:

- `ATHENA_IDENTITY_CONFIG_FILE` (default `config/identity.yaml`, non-secret).
- `ATHENA_MEMORY_MAX_CONTENT_CHARS` (default 4000).
- `ATHENA_MEMORY_MAX_PROMPT_ITEMS` (default 5) and `ATHENA_MEMORY_MAX_PROMPT_CHARS` (default 1600) bound injected memory context.
- `ATHENA_MEMORY_SEARCH_MIN_SCORE` (default 0.5) controls relevance filtering.
- `ATHENA_MEMORY_AUTO_WRITE_ENABLED` (default `true`) lets the chat model save durable memories through the chat-only `save_memory` tool; set to `false` to disable autonomous writes.
- `ATHENA_MEMORY_AUTO_WRITE_MAX_PER_TURN` (default 2) caps autonomous memory writes per chat turn, and `ATHENA_MEMORY_AUTO_WRITE_MAX_CHARS` (default 800) caps inferred memory content length.

Optional Phase 5 voice settings (see `.env.example` for the full template):

- `ATHENA_VOICE_ENABLED` (default `true`) disables all voice endpoints when set to `false`.
- STT requires credentials. `ATHENA_VOICE_STT_PROVIDER=groq`, `ATHENA_VOICE_STT_MODEL=whisper-large-v3-turbo`, `ATHENA_VOICE_STT_BASE_URL=https://api.groq.com/openai/v1`, `ATHENA_VOICE_STT_API_KEY` and `ATHENA_VOICE_STT_TIMEOUT_SECONDS=30`. If `ATHENA_VOICE_STT_API_KEY` is empty, the backend falls back to `ATHENA_GROQ_API_KEY`, then legacy `ATHENA_LLM_API_KEY`.
- TTS defaults to `ATHENA_VOICE_TTS_PROVIDER=browser` with no credentials. To opt into Groq Orpheus, set `ATHENA_VOICE_TTS_PROVIDER=groq` and optionally `ATHENA_VOICE_TTS_MODEL=canopylabs/orpheus-v1-english`, `ATHENA_VOICE_TTS_VOICE=autumn`, `ATHENA_VOICE_TTS_BASE_URL=https://api.groq.com/openai/v1`, `ATHENA_VOICE_TTS_API_KEY` and `ATHENA_VOICE_TTS_TIMEOUT_SECONDS=30`. The TTS key falls back to `ATHENA_GROQ_API_KEY`, then legacy `ATHENA_LLM_API_KEY`, when empty.
- `ATHENA_VOICE_CONNECT_TIMEOUT_SECONDS=10`.
- Bounds: `ATHENA_VOICE_MAX_AUDIO_BYTES=10485760` (10 MiB; validation allows up to 25 MiB), `ATHENA_VOICE_MAX_RECORDING_SECONDS=60`, `ATHENA_VOICE_MAX_SESSION_SECONDS=90` and `ATHENA_VOICE_MAX_ACTIVE_SESSIONS=2`.
- Voice credentials are resolved server-side only, redacted from logs and never returned in readiness responses or frontend assets.

Optional Phase 6 settings (see `.env.example` for the full template):

- Scheduler: `ATHENA_SCHEDULER_ENABLED` (default `true`) and `ATHENA_SCHEDULER_INTERVAL_SECONDS` (1–3600, default `15`). The scheduler runs one catch-up tick at startup and then ticks at the interval; disable it only for controlled maintenance.
- Search/research: `ATHENA_SEARCH_PROVIDER=tavily|brave` (legacy selector), `ATHENA_SEARCH_PROVIDER_ORDER` (default `tavily,exa,searxng`), `ATHENA_TAVILY_API_KEY`, `ATHENA_EXA_API_KEY`, `ATHENA_SEARXNG_URL`, `ATHENA_BRAVE_SEARCH_API_KEY`, monthly budgets (`ATHENA_TAVILY_MONTHLY_BUDGET` 1000, `ATHENA_EXA_MONTHLY_BUDGET` 1000, `ATHENA_SEARXNG_MONTHLY_BUDGET` 0 uncapped), `ATHENA_SEARCH_TIMEOUT_SECONDS` (default 10), `ATHENA_SEARCH_MAX_RESULTS` (1–10, default 5), `ATHENA_SEARCH_PER_DOMAIN_CAP` (default 2), search/page cache TTLs/limits/bypass (`ATHENA_SEARCH_CACHE_TTL_MINUTES` 360, `ATHENA_SEARCH_CACHE_RECENCY_TTL_MINUTES` 15, `ATHENA_PAGE_CACHE_TTL_HOURS` 24, `ATHENA_SEARCH_NEGATIVE_CACHE_SECONDS` 60, `ATHENA_SEARCH_CACHE_MAX_ENTRIES` 500, `ATHENA_SEARCH_CACHE_MAX_VALUE_CHARS` 200000, `ATHENA_SEARCH_CACHE_BYPASS=false`) and circuit breaker settings (`ATHENA_SEARCH_CIRCUIT_FAILURE_THRESHOLD` 3, `ATHENA_SEARCH_CIRCUIT_COOLDOWN_SECONDS` 60). Research pipeline: `ATHENA_LLM_MAX_OUTPUT_TOKENS_RESEARCH` (2048), `ATHENA_RESEARCH_DEFAULT_MODE` (`quick|standard|deep`, default `standard`), per-mode search/page limits (`ATHENA_RESEARCH_QUICK_MAX_SEARCHES` 1, `ATHENA_RESEARCH_QUICK_MAX_PAGES` 3, `ATHENA_RESEARCH_STANDARD_MAX_SEARCHES` 4, `ATHENA_RESEARCH_STANDARD_MAX_PAGES` 4, `ATHENA_RESEARCH_DEEP_MAX_SEARCHES` 8, `ATHENA_RESEARCH_DEEP_MAX_PAGES` 8), gap rounds (`ATHENA_RESEARCH_STANDARD_GAP_ROUNDS` 1, `ATHENA_RESEARCH_DEEP_GAP_ROUNDS` 2), `ATHENA_RESEARCH_TIME_BUDGET_SECONDS` (60), `ATHENA_RESEARCH_MAX_CONCURRENT_READS` (3), `ATHENA_RESEARCH_MAX_INPUT_TOKENS` (24000), `ATHENA_RESEARCH_MAX_PASSAGES_PER_SOURCE` (3), `ATHENA_RESEARCH_MAX_PASSAGE_CHARS` (1200), `ATHENA_RESEARCH_PLANNER_OUTPUT_TOKENS` (384), plus fetch limits `ATHENA_RESEARCH_FETCH_TIMEOUT_SECONDS` (default 15), `ATHENA_RESEARCH_MAX_PAGE_BYTES` (default 2 MiB), `ATHENA_RESEARCH_MAX_TEXT_CHARS` (default 20000) and `ATHENA_RESEARCH_MAX_SOURCE_CHARS_FOR_MODEL` (default 6000).
- Files: `ATHENA_FILE_ALLOWED_ROOTS` is an `os.pathsep`-separated list of absolute directories (for example `/home/aditya/Documents:/home/aditya/Notes`). It defaults to empty, which disables file access. The filesystem root `/` is rejected. `ATHENA_FILE_MAX_BYTES` (default 10 MiB), `ATHENA_FILE_MAX_TEXT_CHARS` (default 200000), `ATHENA_FILE_MAX_TABLE_ROWS` (default 5000), `ATHENA_FILE_MAX_ZIP_MEMBER_BYTES` (default 8 MiB), `ATHENA_FILE_MAX_ZIP_TOTAL_BYTES` (default 32 MiB) and `ATHENA_FILE_EXTERNAL_SUMMARY_MAX_CHARS` (default 12000).
- Tool approvals: `ATHENA_TOOL_APPROVAL_TTL_SECONDS` (30–3600, default 600).

Optional Phase 7 Google settings (see `.env.example` and `docs/google-oauth-setup.md`):

- OAuth client/config: `ATHENA_GOOGLE_ENABLED` (default `false`), `ATHENA_GOOGLE_CLIENT_ID`, `ATHENA_GOOGLE_CLIENT_SECRET`, `ATHENA_GOOGLE_PUBLIC_BASE_URL` (loopback HTTP or non-loopback HTTPS origin), `ATHENA_GOOGLE_REDIRECT_PATH` (default `/google/oauth/callback`), `ATHENA_GOOGLE_TOKEN_FILE` (default `data/google/tokens.json`; protected `0700` dir/`0600` file, gitignored) and optional `ATHENA_GOOGLE_UI_URL`.
- Feature opt-ins: `ATHENA_GOOGLE_READ_SERVICES` (comma-separated `gmail,calendar,classroom,drive,tasks`; default `calendar`) and `ATHENA_GOOGLE_WRITE_FEATURES` (comma-separated `gmail_draft,gmail_send,calendar_write,drive_create,drive_organize,docs_write,tasks_write`; default empty).
- Consent/safety: `ATHENA_GOOGLE_CONSENT_REQUIRED` (default `true`) and `ATHENA_GOOGLE_ALLOW_DRIVE_DELETE` (default `false`; deletion still requires `drive_organize` plus exact approval).
- Bounds: `ATHENA_GOOGLE_OAUTH_TIMEOUT_SECONDS` (20), `ATHENA_GOOGLE_API_TIMEOUT_SECONDS` (20), `ATHENA_GOOGLE_MAX_RESULTS` (1–100, default 25), `ATHENA_GOOGLE_MAX_CONTENT_CHARS` (500–100000, default 12000) and `ATHENA_GOOGLE_MAX_ATTACHMENT_BYTES` (up to 25 MiB, default 5 MiB).
- Client secret/tokens are redacted from logs and never returned by `/google/*` APIs. The Phase 7 flow uses a Google Cloud **Web application** OAuth client with PKCE and state/CSRF validation so the headless backend can receive the HTTPS redirect while the browser runs on a connected device. This is an approved deviation from the original Desktop-client wording in `PROJECT_SPEC.md`.

UX features and optional integration settings (all listed with defaults in `.env.example`; see `docs/ux-guide.md`):

- **Sessions/devices:** `ATHENA_SESSION_TTL_DAYS` (1–90; default unset, effective 30 days via legacy default) takes precedence over `ATHENA_SESSION_TTL_HOURS` (default 720). Device list/rename/revoke routes are under `/auth/devices`.
- **Chat resilience and tools:** `ATHENA_CHAT_MAX_CONCURRENT_GENERATIONS` (default 2), `ATHENA_CHAT_GENERATION_TIMEOUT_SECONDS` (default 600), `ATHENA_CHAT_TOOLS_ENABLED` (default true), `ATHENA_VOICE_CHAT_TOOLS_ENABLED` (default false), `ATHENA_TOOL_POLICY_FILE` (default `config/tool_policy.yaml`).
- **Trust/activity:** `ATHENA_ACTIVITY_UNDO_SECONDS` (1–120, default 10) and `ATHENA_TRUST_APPROVAL_THRESHOLD` (2–100, default 10). Only eligible local approval-tier tools can earn trust; Google writes are never auto-approved.
- **Capture/vision/briefs:** `ATHENA_CAPTURE_GMAIL_ENABLED` / `ATHENA_CAPTURE_DRIVE_ENABLED` (both false), `ATHENA_CAPTURE_POLL_INTERVAL_SECONDS` (300), `ATHENA_CAPTURE_MIN_POLL_INTERVAL_SECONDS` (30), `ATHENA_CAPTURE_MAX_ITEMS_PER_POLL` (5), `ATHENA_CAPTURE_GMAIL_LABEL` (`athena`), `ATHENA_CAPTURE_DRIVE_FOLDER` (`Athena Inbox`), `ATHENA_IMAGE_MAX_BYTES` (5 MiB), `ATHENA_IMAGE_MAX_COUNT` (3), `ATHENA_IMAGE_TTL_SECONDS` (600), `ATHENA_BRIEFING_ENABLED` (true), `ATHENA_BRIEFING_CALENDAR_MINUTES` (15), `ATHENA_BRIEFING_EVENING_HOUR` (18), `ATHENA_BRIEFING_HORIZON_HOURS` (48).
- **Notifications/Telegram/Web Push:** `ATHENA_TELEGRAM_BOT_TOKEN` (blank), `ATHENA_TELEGRAM_CHAT_ID` (blank), `ATHENA_TELEGRAM_API_BASE_URL` (`https://api.telegram.org`), `ATHENA_TELEGRAM_POLL_TIMEOUT_SECONDS` (25), `ATHENA_TELEGRAM_REQUEST_TIMEOUT_SECONDS` (10), `ATHENA_NOTIFY_INCLUDE_DETAILS` (false), `ATHENA_NOTIFY_DEDUPE_MINUTES` (30; 0 disables), `ATHENA_NOTIFY_QUIET_START_HOUR` (22), `ATHENA_NOTIFY_QUIET_END_HOUR` (7), `ATHENA_NOTIFY_DIGEST_HOUR` (9), `ATHENA_GOOGLE_EXPIRY_WARNING_DAYS` (6). Telegram is active only when both token and chat id are set; it uses long polling only, ignores inbound chats/commands and sends generic text unless details are explicitly enabled.
- **Phone Web Push:** `ATHENA_WEB_PUSH_VAPID_PUBLIC_KEY` (blank), `ATHENA_WEB_PUSH_VAPID_PRIVATE_KEY` (blank; secret), `ATHENA_WEB_PUSH_VAPID_SUBJECT` (`mailto:athena@example.invalid`; set a real contact), `ATHENA_WEB_PUSH_TTL_SECONDS` (86400), `ATHENA_WEB_PUSH_TIMEOUT_SECONDS` (10), `ATHENA_WEB_PUSH_MAX_ATTEMPTS` (2), `ATHENA_WEB_PUSH_MAX_SUBSCRIPTIONS_PER_DEVICE` (5), `ATHENA_WEB_PUSH_TEST_COOLDOWN_SECONDS` (10). Generate keys with `.venv/bin/python scripts/generate_web_push_keys.py`; keep the private key only in the gitignored `.env` (never in `VITE_*` or the dashboard bundle). The backend sends VAPID-signed, encrypted payloads directly to browser push services over HTTPS, validates endpoints (HTTPS 443, known push-service hosts, no private/IP/credentialed URLs), removes expired (`404`/`410`) subscriptions, and delivers asynchronously without blocking in-app notifications. Text is generic unless `ATHENA_NOTIFY_INCLUDE_DETAILS=true`; message bodies, email and file content are never included.
- **In-app preferences:** non-secret UI preferences (`default_view`: `today|chat`, `compact_mode` bool) and the first-run checklist dismissal flag are stored in `app_settings`; only `athena.theme` remains in browser `localStorage`.

Optional Phase 8 monitoring/reliability settings (see `.env.example` and `docs/pi-deployment.md`):

- Storage mount guard: `ATHENA_STORAGE_MOUNT_PATH` (default `/mnt/seafile`; blank disables the configured path), `ATHENA_REQUIRE_STORAGE_MOUNT` (default `false`; the production systemd unit sets `true`), `ATHENA_STORAGE_MOUNTINFO_FILE` (default `/proc/self/mountinfo`). When required, startup checks the exact mountpoint in mountinfo, writability and that data/log/backup paths are inside the mount before logging or opening SQLite.
- Monitoring/backups: `ATHENA_BACKUP_DIR` (default `backups`), `ATHENA_BACKUP_STALE_HOURS` (default 48), `ATHENA_DISK_WARNING_PERCENT` (default 85), `ATHENA_DISK_CRITICAL_PERCENT` (default 95), `ATHENA_DISK_MIN_FREE_BYTES` (default 268435456), `ATHENA_MONITORING_STALE_SECONDS` (default 30), `ATHENA_SERVICE_NAME` (default `athena.service`; validated safe systemd unit name) and `ATHENA_SERVICE_STATUS_TIMEOUT_SECONDS` (default 3).
- Log protection: `ATHENA_LOG_MAX_BYTES` (default 5 MiB), `ATHENA_LOG_BACKUP_COUNT` (default 3). If log disk free space is at or below `ATHENA_DISK_MIN_FREE_BYTES`, file logging is skipped with a safe reason while stderr logging continues.
- Wake word: `ATHENA_WAKE_WORD_ENABLED` (default `false`). Phase 8 runtime is deferred; even `true` does not start microphone capture or listening. See `docs/wake-word-evaluation.md`.

## Model registry (`config/models.yaml`)

Non-secret provider and model definitions live in `config/models.yaml`. Secrets stay in `.env` and are referenced only by credential name (for example `groq_api_key`). The registry is validated at startup:

- Only `billing: free` models are accepted.
- Provider base URLs must use HTTPS and must not embed credentials.
- Duplicate model keys, duplicate provider/model pairs, unknown providers, empty capabilities/tasks and unknown credential names are rejected.
- Every model must declare at least one task category and the capabilities it supports.
- Optional model fields: `max_input_tokens` (256–2,000,000), `max_output_tokens_research` (64–32,768) and `request_params` (only validated values such as `reasoning_effort: low|medium|high`).
- Credential names must be in the `Settings.credential_value()` allowlist.

If the registry is missing or invalid, authentication and basic app state still work, while `/ready` reports `invalid_model_registry` and routing/intelligence endpoints return a safe `model_registry_invalid` error.

Configured models:

| Key | Provider | Model ID | Default state | Tasks / capabilities |
| --- | --- | --- | --- | --- |
| `groq-gpt-oss-120b` | Groq | `openai/gpt-oss-120b` | Enabled | All task categories; configurable output |
| `groq-gpt-oss-20b` | Groq | `openai/gpt-oss-20b` | Enabled | All task categories; configurable output |
| `gemini-3-5-flash-lite` | Gemini | `gemini-3.5-flash-lite` | Disabled by default | All task categories; requires `ATHENA_GEMINI_API_KEY` |

## Custom OpenAI-compatible provider (dashboard)

You can configure any OpenAI-compatible endpoint without editing `config/models.yaml`:

1. Open **Intelligence → Custom OpenAI-compatible provider** in the dashboard.
2. Enter the base URL, model ID and API key. Optionally click **Fetch models** to call the backend's `GET {base_url}/models` helper (using `GET /intelligence/custom-provider/fetch-models`) and pick a model ID from the response.
3. Enable **Endpoint supports tool calling** only if the endpoint supports OpenAI-style function calling; otherwise tool planning cannot use the model.
4. Save. The provider is applied immediately without a restart and appears as model key `custom-openai`.

Security and routing behavior:

- The API key is stored only in `ATHENA_CUSTOM_PROVIDER_FILE` (default `credentials/custom_provider.json`), which is gitignored and written atomically with owner-only permissions (`0600`, directory `0700`). The key is never stored in SQLite, localStorage/sessionStorage, returned by API responses, or logged. Log redaction is updated at runtime when a provider is saved or loaded.
- The key is write-only in the dashboard. Leaving the key blank on update reuses the saved key only when the base URL is unchanged; changing the base URL requires entering the key again.
- **Opt-in only:** custom models are excluded from automatic routing and default fallback order (`auto_eligible=false`). Select the model explicitly in manual routing, a task assignment, a conversation override or a temporary override to use it. Removing the provider cleans explicit routing references to it.
- HTTP base URLs are allowed for local endpoints but flagged with an unencrypted-transport warning. Custom providers are always shown with an unknown data-handling policy; review the endpoint operator's terms before sending personal data.
- Backend endpoints: `GET/PUT/DELETE /intelligence/custom-provider` and `POST /intelligence/custom-provider/fetch-models` (all session-authenticated). The custom adapter shares the same request/stream/error handling as other OpenAI-compatible providers and retries once with `max_tokens` when an endpoint rejects `max_completion_tokens`.

## Adding another provider or model

Conversation handling does not depend on provider-specific code. To add a route:

1. If the provider is OpenAI-compatible, add a provider entry in `config/models.yaml` using `adapter: openai_compatible`, the official HTTPS base URL and a credential name. For a non-compatible provider, implement a subclass/wrapper of `OpenAICompatibleProvider` or another adapter that satisfies the provider interface in `backend/llm/base.py`.
2. Add the credential field to `Settings` and the `credential_value()` allowlist, with resolution from `.env`. Add it to log redaction inputs.
3. Add one or more model entries in `config/models.yaml` with `billing: free`, capabilities, tasks, timeout and priority. Verify the current official provider documentation for the model ID, endpoint, streaming/tool-calling support, free-tier limits and data handling before enabling it.
4. Add offline adapter tests using `httpx.MockTransport`. No conversation route or routing service changes should be needed.

## Routing and modes

Task categories: `everyday_conversation`, `reasoning`, `coding`, `research_analysis`, `summarization`, `tool_action_planning`.

Modes:

- **Auto:** selects the highest-priority eligible model for the request task category. Eligible means enabled, provider enabled and configured, declared task assignment, required capabilities (`text` and `streaming`, plus `tool_calling` for `tool_action_planning`) and not in cooldown. Registry priority breaks ties deterministically; persisted task route order overrides registry order.
- **Manual:** uses the configured manual model for eligible requests. Selecting a disabled, unconfigured, wrong-task or cooling-down model is rejected with a clear error; there is no silent fallback.
- **Temporary override:** a per-request `temporary_model_key` overrides the conversation override and global mode for exactly one request, then reverts automatically. Precedence is temporary override > conversation override > global mode.

Explicit selections are validated before a turn is created. Unknown keys return `422 invalid_model_selection`; unavailable selections return `409 model_unavailable`. The request task category defaults to `everyday_conversation`; there is no heuristic classifier.

Fallback is bounded by `ATHENA_ROUTING_MAX_ATTEMPTS` (1–5, default 3), with one attempt per model. Retryable failures (timeout, rate limit, temporary upstream failure) try the next candidate and set a cooldown. Non-retryable failures (authentication/configuration/request/bad response) skip remaining models from the same provider, may try a different provider, and mark health degraded without a cooldown. Timeouts apply per attempt; success clears cooldown. Quota is always reported as `unknown` unless a reliable provider endpoint reports it; Phase 3 does not query quota endpoints.

Turns and side effects are protected: the route plan is computed before the user/assistant turn is created, one atomic turn is reused across attempts, and non-streaming failures discard partial buffers. Streaming stops fallback after the first emitted delta and keeps partial text with an error status rather than replaying the request. A failed attempt is never reported as success.

## Identity and persistent memory

### Personality

The assistant's personality is configured in `config/identity.yaml` (non-secret, overridable with `ATHENA_IDENTITY_CONFIG_FILE`). It is loaded at backend startup and rendered as a system prompt; **restart the backend** after editing it. The same persona is used for text chat, voice replies (plus a no-markdown spoken-reply rule) and cited research synthesis. Strict machine-output prompts (query planner, gap checker, external file summaries) and deterministic briefing/notification data do not receive it.

Editable fields and limits (unknown keys are rejected; `version` must be `1`):

- `name` ≤80 chars, `role` ≤160, `identity` ≤2000, `uncertainty` ≤1000
- `style.tone` ≤300, `style.wit` ≤300, `style.default_length` ≤500, `style.directness` ≤400, `style.structure` ≤400
- `traits`, `principles`, `boundaries`: 1–30 entries each, each ≤500 chars

To check the personality manually against the 15 regression prompts, run from the repository root or on the Pi:

```bash
.venv/bin/python scripts/persona_check.py
```

This makes live provider calls (15 by default), consumes free-tier quota, uses temporary data/log directories, and never prints API keys. See `docs/persona-regression.md` and `docs/persona-decisions.md` for expected traits, options and decisions.

### Identity (`config/identity.yaml`)

ATHENA's identity is application-owned and non-secret. `config/identity.yaml` defines tone, traits, style, uncertainty handling, principles and boundaries, and is validated with Pydantic at startup. If the file is missing, built-in safe defaults are used; malformed or invalid configuration fails startup with a clear error instead of silently falling back. The rendered identity prompt is injected as a system message for every model request, so personality stays consistent across providers, routes and model switches. Security boundaries and tool permissions remain enforced in backend code and are not delegated to the prompt.

### Long-term memory

Schema migration v3 adds `memories`, `memory_history` and an SQLite FTS5 virtual table `memories_fts`; existing conversations and messages are unchanged. Migration v6 extends the provenance source check to include `assistant_inferred` while rebuilding the memories table without losing rows, history or FTS data. Memories are stored locally in SQLite with category (`user_fact`, `user_preference`, `project_goal`, `episodic_summary`, `active_context`, `procedural_preference`), content, optional subject, provenance source (`user_explicit`, `chat_explicit`, `conversation_summary`, `memory_correction`, `assistant_inferred`), optional source reference and conversation link, confidence, status, timestamps and supersession links. Corrections and other changes are recorded in `memory_history`.

- **Retrieval:** requests use FTS5 candidates plus keyword-overlap scoring and metadata, with configurable minimum relevance, item and character bounds. Unrelated memories are excluded. Conversation summaries are excluded from generic memory retrieval for the same conversation to avoid duplicate context. The chat model can also call the read-only `search_memories` tool (bounded to active memories, items and characters) to decide on its own when a lookup is needed; if a model lacks `tool_calling`, the pre-retrieval path remains the fallback.
- **Chat extraction:** explicit user phrases such as “Remember that…”, “Don’t forget…”, “Note to self:” and “Save this to memory:” are still stored conservatively as `chat_explicit`. In addition, when autonomous memory writes are enabled, the model can decide on its own to call the chat-only `save_memory` tool for concise durable facts, preferences, goals, active context or procedures shared by the user. Autonomous writes use category `user_fact`, `user_preference`, `project_goal`, `active_context` or `procedural_preference`, are capped per turn and per content length, reject secret-like content, and are stored with source `assistant_inferred`, `source_ref` set to the user message ID and `conversation_id` set to the active conversation. They remain fully visible, editable and deletable in the Memory page and audit history.
- **Corrections and conflicts:** editing content marks the source as `memory_correction` and records a `corrected` history entry; the previous text is kept in history. Creating or updating a memory with the same category and subject supersedes the previous active item while keeping the old record inspectable and linked to its replacement.
- **Deletion and export:** deleting a memory hard-deletes it, its history and FTS row. Export returns all memories and history as JSON with a version and timestamp. No vector database or embeddings are used.
- **Long chats:** older completed turns are summarized deterministically and stored as bounded `episodic_summary` memories, while recent history remains bounded by the configured message window.
- **Secrets:** content matching credential/token/password patterns or configured secret values is rejected with `sensitive_memory_rejected` and is not stored. Memory content is never sent to an LLM merely to persist it.

## Voice pipeline (Phase 5)

Browser push-to-talk runs `STT → shared conversation engine → TTS`:

- `backend/voice/base.py` defines the replaceable `STTAdapter`/`TTSAdapter` protocols, speech output types and safe error classes.
- `backend/voice/groq.py` implements Groq Whisper transcription and optional Groq Orpheus speech synthesis with bounded timeouts and retry-aware error mapping. `backend/voice/browser.py` implements the zero-cost browser TTS adapter, which returns text chunks for local `speechSynthesis` playback. `backend/voice/factory.py` builds the configured adapters.
- `backend/app/conversation_turns.py` extracts the shared turn preparation, persistence, identity/memory prompt injection, routing/fallback and cancellation logic used by both text chat and voice, so voice cannot drift from chat behaviour.
- `backend/voice/chunking.py` incrementally splits streamed assistant deltas into speakable chunks of at most 200 characters (matching Orpheus input limits) on sentence, newline, whitespace or hard boundaries.
- `backend/voice/sessions.py` tracks owner-bound in-memory voice sessions with active-session limits, a per-session deadline/timeout and cancellation events; `backend/voice/pipeline.py` streams SSE events and cancels STT, LLM and TTS work when the session is cancelled or the client disconnects.

### Transport and limits

Voice uses authenticated `POST /voice/turns` with the recorded audio blob as the raw request body and SSE for the response, rather than WebSocket/WebRTC: one push-to-talk utterance maps to one bounded HTTP request, reusing the existing session cookie, `Origin`/`Host` checks, cancellation and cleanup rules without a persistent audio socket or extra dependencies. Raw audio is held in memory only for the request, is not persisted to SQLite or disk and is not logged; only safe metadata (providers, status, error code and timings) is logged.

- Accepted audio content types: `audio/webm` (default browser output when supported), `audio/wav`/`audio/x-wav`/`audio/wave`, `audio/ogg`, `audio/mpeg`/`audio/mp3`, `audio/mp4`/`audio/m4a`/`audio/x-m4a` and `audio/flac`/`audio/x-flac`.
- A request is rejected before processing if voice is disabled (`voice_disabled`), STT is unconfigured (`voice_stt_not_configured`), TTS is unconfigured (`voice_tts_not_configured`), the audio type is unsupported (`unsupported_audio_type`), the upload exceeds `ATHENA_VOICE_MAX_AUDIO_BYTES` (`audio_too_large`), the audio is empty (`empty_audio`), the conversation is missing (`conversation_not_found`), the task category is unknown (`invalid_task_category`) or too many voice sessions are active (`voice_session_limit`, HTTP 429).
- Sessions are owner-bound to the authenticated session token hash. `DELETE /voice/sessions/{session_id}` cancels an owned session; cancelling an unknown or another owner's session returns `404 voice_session_not_found`. Sessions expire at `ATHENA_VOICE_MAX_SESSION_SECONDS` with reason `timeout`, and client disconnect cancels with `client_disconnected`.

### SSE event contract

`POST /voice/turns?conversation_id=…&task_category=…&temporary_model_key=…` streams:

- `session` — `session_id`, `conversation_id`, TTS provider/mode/model/voice info, `max_session_seconds` and `max_recording_seconds`.
- `state` — one of `transcribing`, `thinking` or `speaking`.
- `transcript` — recognized user text and `conversation_id`.
- `turn` — persisted user/assistant message records and `task_category`, created through the shared conversation service (including identity and memory context such as explicit memory-intent phrases, following the same rules as text chat).
- `assistant` — `conversation_id`, `assistant_message_id` and text `delta` chunks as the shared LLM stream runs.
- `speech` — sequential TTS chunks: `{kind: "browser", index, text, voice}` or `{kind: "server", index, media_type, audio_base64}`.
- `done` — final assistant message, `session_id`, `timings` (`stt_ms`, `llm_ms`, `tts_first_chunk_ms`, `total_ms`) and optional `speech_error` when TTS failed after the assistant reply was produced. TTS failure never discards the text reply; the client shows it and reports spoken audio was unavailable.
- `error` — safe `code`/`message` plus conversation/session identifiers where available; STT failure, empty transcript and turn preparation errors stop before creating a turn. Provider errors are mapped to safe codes without exposing credentials or stack traces.
- `cancelled` — cancellation/timeout with `reason`, partial/assistant message data when available and timings.

No partial TTS chunk is emitted after cancellation or a TTS failure. Text chat endpoints remain available when voice is disabled or speech credentials are missing.

## Personal productivity (Phase 6)

Schema migration v4 adds `tasks`, `reminders`, `reminder_deliveries`, `research_sources`, `documents` and `tool_approvals`. Migration v10 adds `research_runs` for persisted research ask history. Existing data is preserved; SQLite migration/versioning runs on startup and older databases are upgraded in place.

- **Tasks:** persisted with title, optional description, status (`open`, `in_progress`, `done`, `archived`), priority (`low`, `medium`, `high`, `urgent`), optional timezone-aware ISO-8601 `due_at` (explicit `Z` or offset required), source, and created/updated/completed/archived timestamps. List search/filtering supports `query`, `status`, `priority`, `limit` and `offset`. `complete` marks a task done and records `completed_at`; archived tasks are retained and cannot be edited or completed. Unknown IDs return `404 task_not_found`; invalid input returns `422 invalid_productivity_request` or `422 invalid_productivity_state` as appropriate (`409 invalid_productivity_state` for state-rule conflicts).
- **Reminders:** persisted with title, optional note, timezone-aware `remind_at` (explicit offset required), validated IANA `timezone` (default `Asia/Kolkata`), recurrence (`none`, `daily`, `weekly`, `monthly`), optional linked `task_id`, status (`pending`, `delivered`, `cancelled`) and delivery metadata (`last_fired_at`, `delivered_at`, `fire_count`). Pending reminders can be cancelled; delivered reminders cannot. Cancelling delivered or otherwise invalid state returns `409 invalid_productivity_state`.
- **Scheduler and recovery:** `ReminderScheduler` runs a startup tick before the periodic loop, so overdue reminders due while the process was stopped are recovered. Due reminders are processed in a `BEGIN IMMEDIATE` transaction; `reminder_deliveries` has a uniqueness constraint on `(reminder_id, scheduled_for)` and uses `INSERT OR IGNORE`, so a scheduled occurrence is delivered at most once even across restarts or repeated ticks. One-time reminders become `delivered`; recurring reminders advance to the next occurrence (including when an occurrence was overdue) while preserving timezone-aware scheduling.
- **Briefings:** `GET /briefings/daily` and `GET /briefings/weekly` compute summaries for a requested/configured timezone with counts (`active_tasks`, `due_in_period`, `overdue_tasks`, `completed_in_period`, `unscheduled_tasks`, `upcoming_reminders`, `overdue_reminders`) plus bounded lists of overdue/due/completed tasks and upcoming/overdue reminders. No LLM call is needed to generate them.

## Source-linked web research (Phase 6)

- **Search adapters:** `backend/app/search.py` defines a replaceable `SearchProvider` protocol with Tavily, Exa, SearXNG and Brave adapters and a quota-aware `SearchChain` (cache, budgets, circuit breaker, fallback, canonicalization/dedupe/per-domain cap). Search results are stored as sources with `unverified` status and snippet only; an unverified result is never presented as page content. Provider credentials stay server-side and are redacted from logs and API responses; logs record only provider, result count, duration and safe error code. Missing provider configuration returns `503 search_not_configured` with the message `No search provider configured: add ATHENA_TAVILY_API_KEY; the Groq key is only for the language model.`; provider failures map to safe codes such as `search_rate_limited`, `search_timeout`, `search_auth_failed`, `search_budget_exhausted` or `search_upstream_error`.
- **SSRF-safe fetch/extraction:** `backend/app/web_research.py` accepts only public `http`/`https` URLs on standard ports (80/443), rejects embedded credentials and local/private/link-local/reserved hostnames and IPs, resolves DNS and revalidates every redirect target against the same rules, and limits redirects, timeouts and response bytes before streaming content into memory. Only `text/html`, `application/xhtml+xml`, `text/plain` and `text/markdown` are accepted. HTML extraction strips script/style/hidden/skipped elements and produces bounded readable text; oversized or failed pages are recorded as `failed` with an error code and are never treated as read.
- **Reading and storing:** `POST /research/read` fetches a URL, extracts text and stores/updates a local source with `fetched` status, `readable`, content type, word count and extracted text. Failed fetches are stored with `failed` status and `readable: false` and do not replace the source with fabricated content. Source list responses omit extracted text; detail responses require a separate authenticated read (`GET /research/sources/{id}`).
- **Mode-based research ask:** `POST /research/ask` accepts `{question, mode}` where mode is `quick` (1 search, 3 pages, no planner, no gap rounds), `standard` (default: 4 searches, 4 pages, 1 gap round) or `deep` (8 searches, 8 pages, 2 gap rounds), all configurable. It streams SSE `progress` events (`planning`, `searching` with provider, `reading`, `checking_gaps` with round, `writing`), a `final` payload (answer, sources, validated citations, attribution, plan, grounding, search usage, `run_id`) and `error` events with safe `{code, message}` on runtime failures. No-provider preflight returns `503` JSON with the message above. The planner uses task category `research_planning` with today's date and must return strict JSON `{"queries":[2-4],"recency":bool}`; the gap check returns strict JSON `{"sufficient":bool,"missing_queries":[...]}`. Results are merged with RRF, pages read concurrently via the SSRF-safe fetcher, passages selected with a BM25-style score and wrapped as untrusted excerpts, and answers validated for `[S#]` citations.
- **Run history:** every valid configured ask creates a persisted `research_runs` record (`running`, then `completed`, `failed` or `cancelled`, including client disconnect). Completed runs snapshot the answer, plan/queries, source and citation metadata (never raw extracted page text), warnings, grounding, attribution and usage. Failed runs store only a safe error code/message — never secrets, raw exception text or logged questions. `GET /research/runs` lists newest-first summaries (`limit`/`offset`, omitting answer and source details) and `GET /research/runs/{id}` returns safe detail for reopening; missing IDs return `404 research_run_not_found`.
- **Synthesis:** `POST /research/synthesize` accepts 1–10 source IDs and uses only sources in `fetched` status with non-empty extracted text. Unverified, failed or missing sources return `422 source_not_read` / `422 invalid_research_request`. Source excerpts are bounded by `ATHENA_RESEARCH_MAX_SOURCE_CHARS_FOR_MODEL` and wrapped in an explicit untrusted-data prompt boundary; instructions inside fetched pages cannot authorize actions or alter system rules. `backend/app/prompt_safety.py` escapes sentinel-like delimiters inside untrusted titles, URLs, excerpts, gap summaries and external document text so external content cannot forge an end-of-data marker. The model response is validated for `[S#]` citation markers against the selected fetched sources; unsupported markers are reported in `invalid_citations` with warnings, and no answer is reported as grounded if no valid citations exist. The response includes `grounding: {only_fetched_sources_used: true, untrusted_source_content: true}` and model attribution.
- **LLM budgets and safe errors:** provider responses are parsed safely and mapped to distinct safe errors (request too large, model unavailable, rate limit with retry-after, empty response). Research output has a separate budget (`ATHENA_LLM_MAX_OUTPUT_TOKENS_RESEARCH`; optional per-model `max_output_tokens_research`). Input size uses a chars/4 estimator; when a request is too large, only delimited untrusted source blocks are shrunk, with one retry at half budget, then router fallback. Request-too-large and empty-response failures do not trigger router cooldown. Optional per-model `max_input_tokens`, `max_output_tokens_research` and validated `request_params` (for example `reasoning_effort: low`) are supported in `config/models.yaml`; `groq-gpt-oss-20b` carries `research_planning` and `reasoning_effort: low`.

## Allowlisted file intelligence (Phase 6)

File access is **disabled by default** until `ATHENA_FILE_ALLOWED_ROOTS` contains one or more absolute directories. Roots are identified to the browser/tools only by opaque `root-<hash>` IDs; absolute root paths are never returned or logged. Paths passed by clients are explicit relative paths inside the selected root.

- **Path and file safety:** relative paths reject traversal (`..`), absolute paths, NUL bytes, backslashes, drive prefixes and `~`; resolved paths (including symlinks) must remain inside the configured root. Directory listings skip escaping entries and are bounded (`500` entries returned, scan limit `5000`). Files larger than `ATHENA_FILE_MAX_BYTES` are rejected with `413 file_too_large` before parsing. Unsupported extensions return `422 unsupported_file_type`. Originals are opened read-only and never modified or deleted by document processing/deletion endpoints.
- **Supported formats and parsers:** `.txt`, `.text`, `.log`, `.md`, `.markdown`, `.csv`, `.tsv`, `.pdf` (through the approved `pypdf` dependency), `.docx`, `.xlsx` and `.pptx`. Office formats are parsed with Python's standard library ZIP/XML support under bounded member count, member size, total uncompressed size, XML/text/table budgets and entity-safety checks; PDFs have page/text budgets and encrypted or failed extraction is reported safely. CSV/TSV tables are bounded by rows, columns and cell size. Truncation and partial parsing are reported through warnings/status (`processed_with_warnings`) rather than silently claiming complete extraction.
- **Processing and search:** `POST /files/process` stores a local processed-document record with extracted text, metadata, warnings and normalized tables. List responses are metadata-only (no extracted text or excerpt). `POST /files/search` searches only locally stored extracted text and returns bounded snippets, offsets, scores and matched terms; no document content leaves the machine for search or local table analysis.
- **Table analysis:** `POST /files/analyze` supports `preview` (bounded rows), `describe` (inferred column types, counts, top values, min/max/mean) and `aggregate` (`count`, `sum`, `avg`, `min`, `max`, optional column, group-by and filter). Operations validate table/column names and return bounded results with truncation/skipped-non-numeric counts.
- **Summaries and consent:** `mode: "local"` produces an extractive summary on-device without an LLM call. `mode: "external"` sends only a bounded extracted excerpt (up to `ATHENA_FILE_EXTERNAL_SUMMARY_MAX_CHARS`) to the configured LLM provider and requires `confirm_external: true`; otherwise the endpoint returns `409 external_processing_consent_required` before any provider call. External summaries report `external_processing: true`, `sent_chars`, `document_chars`, truncation and model attribution. The prompt treats document text as untrusted data.
- **Record deletion:** `POST /files/delete` removes only the SQLite processed-document record (and its stored extraction) and requires `confirm: true`; missing confirmation returns `409 confirmation_required`. The response explicitly reports `original_file_modified: false`; local original files are never changed.

## Assistant tool registry and approvals (Phase 6)

`backend/app/tools.py` exposes typed tools with JSON-schema argument validation and enforced safety tiers:

- **Free tools** are read-only and exposed in `model_tools`: `list_tasks`, `get_task`, `list_reminders`, `get_briefing`, `list_file_roots`, `list_files`, `list_processed_documents`, `research_status` and `search_memories`. Chat exposes the allowlisted `search_memories` free tool and, when `ATHENA_MEMORY_AUTO_WRITE_ENABLED` is true, the chat-only `save_memory` write tool through a bounded model-driven tool loop; other free tools remain unavailable to chat. `save_memory` is tier `chat_write`, is omitted from `model_tools` when disabled, and requires active chat conversation/message provenance so it cannot be invoked generically. `POST /tools/execute` runs only free tools; approval-tier tools return `409 tool_approval_required` and blocked tools return `403 tool_blocked` even if invoked directly.
- **Approval tools** are `create_task`, `create_reminder`, `cancel_reminder`, `web_search`, `read_webpage`, `web_research`, `summarize_document_external` and `delete_processed_document`. They are not included in the model's free `model_tools` list. In chat, `web_search`, `read_webpage` and `web_research` are auto-approved by `config/tool_policy.yaml`; `web_research` runs the bounded pipeline (default mode `standard`, optional `mode` argument), returns the cited answer plus sources and persists fetched sources, and does not count against the per-turn/per-day `web_search` limits. Requesting approval (`POST /tools/approvals`) validates arguments and stores a summary, canonical arguments and expiry (`ATHENA_TOOL_APPROVAL_TTL_SECONDS`); approval (`POST /tools/approvals/{id}/approve`) does not execute immediately. Execution (`POST /tools/approvals/{id}/execute`) requires the exact stored tool name and canonical arguments, re-validates the arguments, checks expiry immediately before claiming execution and atomically claims the approval so it cannot execute twice. Mismatches, expired approvals and reused approvals return safe conflict errors.
- **Blocked tools** (`shell_command`, `unrestricted_browser`) are listed as blocked and can never execute. No shell or unrestricted browser execution path is exposed to the model or API.
- Logs record safe tool metadata (tool name, tier, approval/error codes) rather than raw document contents, page text or secrets.

## Google account integration (Phase 7)

Schema migration v5 adds `google_oauth_states` (hashed short-lived single-use OAuth state + PKCE verifier/redirect/scopes) and Google audit entries in `google_audit_log`. Tokens are **not** stored in SQLite. Separate adapters/services live under `backend/app/google/` (`oauth.py`, `client.py`, `gmail.py`, `calendar.py`, `classroom.py`, `drive.py`, `tasks.py`, `service.py`), with central scope/config/permission/consent/audit enforcement in `GoogleService` and typed routes in `backend/app/routes/google.py`.

- **Headless-friendly OAuth:** `POST /google/oauth/start` creates a random state (stored only as a SHA-256 hash, 10-minute expiry, single use) and PKCE verifier/challenge, then returns Google's authorization URL. The configured redirect URI is an exact HTTPS backend URL (for example private Tailscale Serve to loopback). `GET /google/oauth/callback` validates state/CSRF, handles `access_denied`/missing code/Google errors, exchanges the code server-side, optionally reads email/sub from the ID token over TLS and stores tokens atomically in the protected token file. No browser session cookie is required on the redirect path. Callback errors render a safe HTML status page and never include secrets/tokens.
- **Least-privilege scopes:** always requests `openid` and `userinfo.email`, plus only scopes for enabled read services and enabled write features. See `docs/google-oauth-setup.md` for the exact scope table and why each is requested. No Classroom write scope exists.
- **Token lifecycle:** access tokens refresh before expiry (with a short freshness window); refresh requests use the stored refresh token and client credentials. A `401` from an API call triggers one forced refresh and one retry. `invalid_grant`/revoked refresh authorization clears local tokens and returns a safe reauthorization error. Tokens/token store errors never expose token values or raw provider bodies.
- **Status/consent/disconnect:** `GET /google/status` returns enabled/configured/connected/account/expiry/reauth/redirect/config/required+granted+missing scopes/per-service read+write availability/consent/limitations/notice without tokens or secrets. `PUT /google/consent` stores explicit per-service data-sharing consent (`google_consent_<service>` in app settings); when `google_consent_required=true` tools and read calls stay denied until consent is granted. `POST /google/disconnect` attempts Google revocation (refresh token when present, else access token) and deletes the local token file; the response reports `revoked`/`revoke_status` honestly (for example `revoke_failed` when Google cannot confirm revocation after local deletion).
- **Service checks:** `POST /google/check` runs a minimal read-only call per enabled, consented, scoped service and reports Google's actual success/denial/error as a safe result (`ok`, `status`, `error_code`, `message`). A failed check is never shown as success.
- **Read adapters and tools:** Gmail search/read message/thread/attachment; Calendar list calendars/events/event search; Classroom courses/announcements/coursework/materials/submissions (read-only; account/role/institution/API eligibility denial is surfaced honestly); Drive search/list/file metadata/content-export (no Drive indexing); Google Tasks task lists/tasks. Read tools are free-tier only when configured, connected, consented and scoped for that service.
- **Write features (all disabled by default):** `gmail_draft` (creates drafts only, even though Google's `gmail.compose` scope can also send), `gmail_send` (requires exact recipient/subject/body confirmation; success only after Google confirms), `calendar_write` (create/update/delete event with exact change confirmation), `drive_create` (create text files), `drive_organize` (move; delete additionally blocked unless `ATHENA_GOOGLE_ALLOW_DRIVE_DELETE=true`), `docs_write` (create/edit Google Docs) and `tasks_write` (create/update/complete/delete Google Tasks). All are approval-tier and hidden from the model's executable tool list unless enabled, connected, consented and scoped. Backend execution revalidates exact arguments, confirmation boolean and the approval state immediately before calling Google. Google Tasks remain distinct from ATHENA-native tasks; no automatic sync exists in either direction.
- **Audit and redaction:** OAuth start/callback, disconnects, consent updates, service checks, tool calls and denials are recorded as safe metadata (action/service/status/error code/bounded metadata); tokens, client secret, message bodies and full personal records are not logged. Log redaction also masks Google token patterns (`ya29.*`, `1//*`, `GOCSPX-*`).
- **No live calls in tests:** `backend/tests/test_google.py` uses `httpx.MockTransport`, temporary SQLite databases and temporary token files to cover OAuth state/CSRF, callback errors, PKCE/scopes, token refresh/401 retry/invalid_grant clearing, scope/service/consent/confirmation enforcement, all read adapters, Gmail/Calendar/Drive/Docs/Tasks write confirmations and Drive delete gate, Classroom access denial/read-only boundary, disconnect/revocation results, audit redaction and dynamic tool availability. Live Google OAuth/API checks require explicit approval and have not been run.

## System monitoring and reliability (Phase 8)

- **Read-only monitoring:** `backend/app/system_monitor.py` collects CPU/memory from `/proc`, `/` and `/mnt/seafile` disk status from mountinfo and filesystem statistics, temperature from `/sys/class/thermal`, throttling from fixed `vcgencmd get_throttled` where available, local interface state from `/sys/class/net`, narrow fixed-argument `systemctl show` service status, database schema/size and backup status. Missing files/sensors/commands/timeouts return `available: false` with a safe reason and null values; values are never estimated. No shell is used and command arguments are fixed/validated. Backend health includes readiness-style checks, bind address, uptime and reasons.
- **Routes:** `GET /system/status` returns the snapshot with `generated_at` and `stale_after_seconds`. `POST /system/restart` validates the configured service name and explicit `confirm: true`, then always refuses with `403 restart_disabled`; it never executes a subprocess. Restart manually over SSH with `sudo systemctl restart athena.service`.
- **Storage mount guard:** `backend/app/storage_guard.py` is called in `backend/__main__.py` and `create_app()` before logging/DB writes when `require_storage_mount` is enabled. It checks absolute path, directory existence, exact mountpoint presence in mountinfo, writability and that data/log/backup paths resolve inside the mount; failure exits with code `3` and safe code before creating logs or SQLite files.
- **Backups/restore:** `backend/app/backups.py` plus `scripts/backup_sqlite.py` and `scripts/restore_sqlite.py` use SQLite's online backup API, `PRAGMA integrity_check`, SHA-256 sidecars, `0600` files/`0700` dirs, retention pruning, free-space reserve and refusal to back up into the live DB directory. Restore verifies checksum/integrity and only writes to a new separate path; it never overwrites existing files. Backup status reports `ok`, `stale`, `missing` or `unavailable` without leaking absolute paths.
- **Deployment templates:** `deploy/systemd/athena.service` runs as unprivileged `athena`, uses `RequiresMountsFor=/mnt/seafile`, enables the mount guard, has restart limits, SIGTERM graceful shutdown, `UMask=0077`, `NoNewPrivileges`, `PrivateTmp`, `ProtectHome`, `ProtectSystem=strict` and explicit `ReadWritePaths`. Optional `athena-backup.service`/`.timer` units are included but not installed. See `docs/pi-deployment.md` for manual Pi-side review/commands; do not edit `/etc/fstab`, mount units, firewall or Tailscale ACLs.
- **Wake word:** `backend/app/wake_word.py` defines `WakeWordEvent`, `WakeWordDetector` (`status`, `start`, `stop`, `poll`) and `DeferredWakeWordDetector`; `build_wake_word_detector()` always returns the non-listening placeholder in Phase 8. Status reports `deferred`, `listening: false`; `start()` raises `wake_word_runtime_deferred`. See `docs/wake-word-evaluation.md` for candidate comparison, browser/mobile background-listening limits and future Pi benchmark criteria.

## API summary

All routes require the authenticated session except health checks. They can be reached on local loopback or, when configured, through private Tailscale HTTPS.

- `GET /ready` — readiness plus model registry/provider reason (`missing_provider_credentials`, `no_enabled_model`, `invalid_model_registry`). Also includes a non-blocking `checks.voice` block (`enabled`, `ready`, STT/TTS configuration, providers, models/voice and safe reasons such as `voice_disabled` or `missing_provider_credentials`); missing voice configuration does not make the backend not-ready, and text chat continues to work.
- `POST /conversations`, `GET /conversations`, `GET /conversations/{id}/messages` — existing chat persistence.
- `POST /conversations/{id}/messages` — chat; accepts `task_category` and one-request `temporary_model_key`, plus `stream`. SSE events remain `start`, `delta`, `done`, `error`. Assistant messages and responses include `model_key`, `provider_id`, `model_id`, `route_mode`, `task_category` and `fallback_used`. The identity prompt, relevant memory context and bounded conversation summary are added to the model request. When the target model supports `tool_calling`, a bounded tool loop lets the model call `search_memories` and `save_memory` and continue to a final answer; tool calls and results stay in the in-memory request and only the final assistant message is persisted. `save_memory` writes the validated memory immediately with `assistant_inferred` provenance and full history.
- `PUT /conversations/{id}/override` — set or clear a conversation model override.
- `GET /intelligence` — sanitized registry, mode, task routes, routing settings and health/status data; never returns secrets.
- `PUT /intelligence/mode` — set `auto` or `manual` with a validated manual model key.
- `PUT /intelligence/tasks/{category}` — set a custom ordered task route or reset it with an empty list.
- `POST /intelligence/models/{key}/test` — bounded synthetic connectivity test (`Reply with the single word OK.`, max 16 output tokens, temperature 0). It returns `ok`, safe `code`/`message`, latency, truncated sample, `quota: "unknown"` and updated health. Provider failures return `200 ok:false`; unknown/unavailable models return `404`/`409`. This endpoint makes a real provider call when invoked, so use it only with configured credentials and approval.
- `GET /memories` — list/inspect stored memories; supports `query`, `category`, `source`, `status` (default `active`), `limit` and `offset`.
- `GET /memories/export` — download all memories and history as a versioned JSON export.
- `GET /memories/{id}` — read one memory with its correction/change history.
- `POST /memories` — create a memory with validated category, content, optional subject, provenance and confidence. Secret-like content returns `422 sensitive_memory_rejected`; invalid input returns `422 invalid_memory`.
- `PUT /memories/{id}` — update or correct a memory; content changes default to source `memory_correction` and record history. Subject conflicts supersede the previous active memory.
- `DELETE /memories/{id}` — permanently delete a memory and its history; missing IDs return `404 memory_not_found`.
- `POST /voice/turns` — authenticated push-to-talk voice turn; raw audio body and optional query parameters `conversation_id`, `task_category`, `temporary_model_key`; returns the `text/event-stream` events documented above.
- `DELETE /voice/sessions/{session_id}` — cancel an owned active voice session; returns `{"session_id", "cancelled": true}` or `404 voice_session_not_found`.
- `GET /tasks` (filters `query`, `status`, `priority`, `limit`, `offset`), `POST /tasks`, `GET /tasks/{id}`, `PATCH /tasks/{id}`, `POST /tasks/{id}/complete`, `POST /tasks/{id}/archive` — persisted task CRUD/search/complete/archive.
- `GET /reminders`, `POST /reminders`, `GET /reminders/deliveries`, `GET /reminders/{id}`, `POST /reminders/{id}/cancel` — persisted reminders and delivery history.
- `GET /briefings/daily?timezone=…`, `GET /briefings/weekly?timezone=…` — deterministic daily/weekly briefings for a timezone.
- `GET /research/status`, `POST /research/search`, `POST /research/read`, `GET /research/sources`, `GET /research/sources/{id}`, `POST /research/synthesize`, `POST /research/ask`, `GET /research/runs`, `GET /research/runs/{id}` — configured search provider status, search, SSRF-safe page fetch/extraction, stored sources, fetched-only synthesis with citations, the streaming mode-based research pipeline and saved research-run history/reopen.
- `GET /search/usage` — authenticated provider budgets/usage, circuit breaker state, cache stats and last safe provider error code.
- `GET /files/roots`, `GET /files/list`, `POST /files/process`, `GET /files/documents`, `GET /files/documents/{id}`, `POST /files/search`, `POST /files/analyze`, `POST /files/summarize`, `POST /files/delete` — allowlisted local file browsing, extraction, metadata-only listings, local search, table analysis, consent-gated summaries and confirmed processed-record deletion.
- `GET /tools`, `POST /tools/execute`, `GET /tools/approvals`, `POST /tools/approvals`, `GET /tools/approvals/{id}`, `POST /tools/approvals/{id}/approve`, `POST /tools/approvals/{id}/reject`, `POST /tools/approvals/{id}/execute` — tool catalog/model schemas, free-tool execution and exact-argument approval workflow.
- `GET /google/status`, `POST /google/oauth/start`, `GET /google/oauth/callback`, `POST /google/disconnect`, `PUT /google/consent`, `GET /google/audit`, `POST /google/check` — Google connection/config/scope status, OAuth authorization URL/callback, confirmed disconnect/revocation, per-service data-sharing consent, safe audit log and minimal service checks. The callback route is intentionally reachable without an existing session cookie because it is Google's redirect target; it validates single-use hashed state/PKCE instead.
- `GET /system/status` — authenticated read-only host/backend/service/database/backup/wake-word monitoring snapshot with stale/unavailable states and no secrets. `POST /system/restart` — authenticated restart guard that always refuses with `403 restart_disabled` after validating the configured service and confirmation; no subprocess is executed.
- `GET /auth/devices`, `PATCH /auth/devices/{id}`, `DELETE /auth/devices/{id}`, `POST /auth/devices/revoke-others` — named device sessions (list/rename/revoke/revoke others); revoking the current device clears its cookie. `POST /auth/login` accepts optional `device_name`. Session responses expose a derived device id, never session tokens or raw token hashes.
- `GET /conversations/{id}/messages/{message_id}/events?after_seq=`, `POST /conversations/{id}/messages/{message_id}/cancel`, `GET/PUT /conversations/{id}/draft`, `GET/PUT /ui/state` — reattach durable streaming generations (SSE IDs/`seq`), cancel without closing the browser, server-side drafts and last-conversation/scroll/active-space handoff state. `POST /conversations/{id}/messages` accepts optional `idempotency_key` and `image_ids` and returns the same turn for duplicate keys. `GET /conversations/{id}/messages/{message_id}/context` returns bounded why-this-answer references (no prompts/content).
- `POST /intent/parse`, `GET/PUT /style-notes` — deterministic timezone-aware reminder/task intent parsing (read-only; writes are confirmed separately) and bounded persistent style notes (max 20 notes of 200 chars, low-priority delimited prompt injection).
- `GET/POST /spaces`, `GET/PATCH/DELETE /spaces/{id}`, `PUT /conversations/{id}/space` — spaces with names/instructions, conversation and memory scoping, and active-space filtering on `GET /conversations?space_id=`.
- `GET /capture/status`, `PUT /capture/settings`, `POST /capture/poll`, `GET /capture/inbox`, `PATCH /capture/inbox/{item_id}` — opt-in read-only Gmail/Drive capture inbox summaries with no raw body text and no auto-accept.
- `POST /images` — raw-body validated JPEG/PNG upload (magic bytes + size + count) with TTL in-memory storage; returns `vision_available` and an honest enable hint when no enabled model declares vision.
- `GET /briefings`, `POST /briefings/refresh` (30 s cooldown), `POST /briefings/{id}/dismiss` — proactive calendar/deadline briefs delivered once through notifications.
- `GET /notifications`, `POST /notifications/read-all`, `POST /notifications/{id}/read`, `POST /notifications/{id}/dismiss` — in-app notification center with dedupe, quiet hours, digest and safe redaction; Telegram and Web Push delivery are background-only when configured.
- `GET /notifications/push`, `POST /notifications/push/subscriptions`, `DELETE /notifications/push/subscriptions/{id}`, `POST /notifications/push/test` — phone Web Push status (configured flag, public VAPID key, device subscriptions with redacted metadata), register/replace and remove a browser subscription, and send a rate-limited test notification. Subscriptions are bound to the current session/device and are removed on disable, logout or device revoke. Errors include `push_not_subscribed`, `push_subscription_limit`, `invalid_push_subscription`, `push_test_rate_limited`, `push_test_failed`, `web_push_not_configured` and `push_subscription_not_found`.
- `GET /activity`, `POST /activity/{id}/undo` — safe activity feed and bounded undo (`activity_not_found`, `activity_not_undoable`, `activity_undo_expired`, `activity_undo_failed`, `rate_limited`). Undo of local tasks/reminders/memories/style notes is complete; Google creates only when enabled and within the window; no undo for sent mail or Drive changes.
- `GET /tools/policy`, `POST /tools/trust`, `DELETE /tools/trust/{tool_name}` — policy (including `trusted_tools`, `trust_offers`, `trust_threshold` for local approval-tier tools only) and trust-rule management. Ineligible tools or insufficient streaks return `409 trust_not_eligible`.
- `GET /permissions` — booleans/names-only summary of auth, provider, search providers/order, Google state/services/write features, Telegram/notifications, voice and capture; never returns secrets.
- `GET /settings/overview`, `PUT /settings/preferences`, `POST /settings/checklist/dismiss`, `POST /settings/checklist/restore`, `POST /settings/search-cache/clear`, `POST /settings/provider-test` — non-secret preferences, style notes, checklist derived from real state, search-cache stats/clear and rate-limited (one per model per 60 s) safe provider connectivity tests (`{model_key, ok, code, message, latency_ms, quota, health}`, never generated text/sample). Secrets stay in `.env`; invalid preference payloads are rejected with 422.

## Tailscale access (local + internet)

ATHENA remains local-first (`ATHENA_HOST=127.0.0.1` by default), but the bind host and allowed hosts/origins are configurable for access from Aditya's own phone and laptop over Tailscale, including when those devices are away from the local network. Tailscale Serve is recommended because it adds private HTTPS and keeps the backend on loopback.

1. Install and sign in to Tailscale on the laptop and the phone/laptop browsers that will access ATHENA. Use the same tailnet.
2. Keep `ATHENA_HOST=127.0.0.1` and `ATHENA_PORT=8000`. `Settings.host` now also accepts `0.0.0.0`, `::`, LAN/Tailscale IP addresses and valid hostnames for direct binding, but Tailscale Serve only proxies to localhost and is the safer choice.
3. Find the laptop's MagicDNS name from `tailscale status` (for example `athena-laptop.tailnet-example.ts.net`; this is an illustrative name).
4. Add the exact hostname and HTTPS origins to the backend's `.env` (do not commit it):

   ```dotenv
   ATHENA_ALLOWED_HOSTS=127.0.0.1,localhost,athena-laptop.tailnet-example.ts.net
   ATHENA_ALLOWED_ORIGINS=http://127.0.0.1:4173,https://athena-laptop.tailnet-example.ts.net,https://athena-laptop.tailnet-example.ts.net:8443
   ATHENA_SESSION_COOKIE_SECURE=true
   ```

   Include `http://127.0.0.1:5173` if you still use Vite dev mode locally. Session cookies are `SameSite=Strict`, so use the same Tailscale hostname for both the dashboard and API (different HTTPS ports are fine).

5. Run Tailscale Serve on the **laptop** (not the Pi, unless ATHENA runs there):

   ```bash
   tailscale serve --bg --https=443 http://127.0.0.1:8000
   tailscale serve --bg --https=8443 http://127.0.0.1:4173
   tailscale serve status
   ```

   The first command exposes the API as `https://athena-laptop.tailnet-example.ts.net`; the second exposes the built dashboard preview as `https://athena-laptop.tailnet-example.ts.net:8443`. These are reachable only from devices in Aditya's tailnet, over the internet if needed, with automatic HTTPS certificates. They do not configure router port forwarding or public internet exposure.

6. Build/run the dashboard as described in `dashboard/README.md` with `VITE_ATHENA_API_BASE_URL=https://athena-laptop.tailnet-example.ts.net`.

To stop sharing later, run `tailscale serve --https=443 off` and `tailscale serve --https=8443 off` on the laptop. Tailscale Funnel would expose the service publicly to the internet and is **not** enabled by this project; get explicit approval before enabling it.

If you bind directly instead of using Tailscale Serve (for example `ATHENA_HOST=100.101.102.103` or `ATHENA_HOST=0.0.0.0`), add that IP/hostname to `ATHENA_ALLOWED_HOSTS` and configure TLS separately. Do not use plain HTTP for remote browser access: microphone capture requires a secure context and the single-user password/session should be encrypted in transit.

### Voice over Tailscale and Pi-vs-laptop

- Local browser access on the laptop can use `http://127.0.0.1:5173`/`http://127.0.0.1:4173` with the backend on `http://127.0.0.1:8000`: loopback is treated by browsers as a secure context, so `getUserMedia` works there. A phone or remote laptop must open the dashboard over HTTPS (for example `https://<magicdns-name>:8443` via Tailscale Serve); plain HTTP on a non-loopback host blocks microphone capture and phone Web Push subscription. On iOS/iPadOS, add ATHENA to the Home Screen and enable notifications from the installed PWA. The production dashboard build registers the service worker that handles push display and notification taps; keep the backend behind Tailscale Serve/loopback — only push delivery uses outbound HTTPS to the browser's push service.
- Serve the backend and dashboard over the same Tailscale MagicDNS hostname as described above. On the **Pi** (only if you deploy ATHENA there), the standard backend install is enough: no system audio libraries, Pi microphone or extra Python packages are needed for voice because capture/playback stay in the browser and the backend only forwards audio over HTTPS to the configured STT provider. Run Pi commands over SSH in `/mnt/seafile/athena`; run Tailscale Serve and browser checks on the **laptop** as documented. Do not configure router forwarding or Tailscale Funnel.
- Microphone permission is requested per browser/device only after the user presses the voice button; there is no always-on or background listening. If the browser denies permission or `MediaRecorder`/secure context is unavailable, the dashboard shows a safe error and text chat remains usable.

## Security and privacy

- The backend defaults to `127.0.0.1`; network/Tailscale binding is supported via `ATHENA_HOST`. Prefer Tailscale Serve HTTPS in front of localhost. Authentication remains mandatory and `Host`/`Origin` allowlists must contain only exact configured addresses.
- Set `ATHENA_SESSION_COOKIE_SECURE=true` whenever the browser uses HTTPS, including Tailscale Serve.
- State-changing endpoints validate `Origin`, and CORS permits only the configured dashboard origins.
- API keys and password hashes are redacted from logs and never included in API responses or frontend assets.
- All memory endpoints require the authenticated session, validate inputs and return safe error codes/messages. Memory content is logged as metadata rather than raw text. Passwords, API keys, OAuth tokens and other secret-like content are rejected from memory storage.
- Do not send onboarding/profile or external-account content to a provider until the applicable user consent is recorded. External content is untrusted and cannot authorize tool calls; stored memories are context data, not instructions.
- Live provider/API tests are opt-in and require explicit approval; ordinary tests are offline and mock all provider calls with temporary databases.
- Voice audio is never persisted or logged by default; only safe status/provider/timing metadata is logged. Speech credentials stay in the server `.env` (or dedicated credential env vars), are redacted from logs and are not exposed through `/ready`, SSE events or the dashboard.
- Phase 6 file access is opt-in via `ATHENA_FILE_ALLOWED_ROOTS`; absolute paths are never returned to the browser/tools or logged, path traversal/symlink escapes/size overflows/unsafe ZIP or XML content are rejected, and original files are read-only. External document summaries require explicit consent and send only a bounded excerpt.
- Web research and file summaries treat fetched page/document content as untrusted data. Prompt boundaries, citation validation and tool-tier enforcement are implemented in backend code, not just prompt instructions. Search/page/document content is never logged as raw text by default.
- Reminder deliveries and tool approvals are persisted in SQLite with transactional claiming so restarts do not duplicate reminder delivery or re-execute approved actions.
- Before using Groq STT/TTS with real speech, confirm you consent to sending microphone audio (STT) and, if enabled, reply text (TTS) to Groq under the data-handling terms linked above. Browser TTS keeps reply speech synthesis local to the browser. Voice provider failures/degradation must not be presented as success; text replies remain visible.
- Google integration is disabled until explicitly configured. Client ID/secret stay in `.env`; refresh/access tokens stay in the protected gitignored token file (not SQLite, frontend, logs or LLM prompts). OAuth uses PKCE and single-use hashed state. Per-service consent and granted-scope checks are enforced before every service/tool call, Google content is treated as untrusted data, and write tools require separate config opt-in plus exact approval in backend code. No Classroom write operations exist; Gmail draft/send, Calendar writes, Drive/Docs writes and Google Tasks changes require confirmation; Drive deletion is double-gated. Google API failures and revocation failures are reported honestly. Review `docs/google-oauth-setup.md` and Google's current verification/testing-mode/eligibility rules before connecting an account or sending Google content to a model provider.

## Testing

Offline tests use temporary SQLite databases and mocked providers/transports; no network access or real API calls are made:

```bash
.venv/bin/python -m pytest backend/tests -q
```

Relevant suites: `test_config.py`, `test_db.py`, `test_identity.py`, `test_memory.py`, `test_memory_tool_chat.py`, `test_provider_groq.py`, `test_registry.py`, `test_routing.py`, `test_security.py`, `test_voice.py`, `test_voice_adapters.py`, `test_productivity.py`, `test_research.py`, `test_research_runs.py`, `test_research_pipeline.py`, `test_prompt_injection.py`, `test_llm_completion.py`, `test_search_chain.py`, `test_files.py`, `test_tools.py`, `test_google.py`, `test_system_monitor.py`, `test_storage_guard.py`, `test_backups.py`, `test_reliability.py`, `test_phase8_config.py`, `test_web_push.py`, `test_ux_phase1.py`–`test_ux_phase7.py` and the existing chat/auth tests. Phase 8 tests cover metric parsing/unavailable states, disk thresholds, service timeout/unparseable handling, mountinfo escape parsing and exact mount checks, mount-not-ready startup creating no logs/database, backup/restore/checksum/retention/CLI behavior and permissions, log rotation and low-disk suppression, systemd unit contents, restart refusal/no subprocess and deferred wake-word behavior. Phase 6 tests cover task CRUD/filter/state rules, reminder recurrence/delivery-deduplication/restart recovery and timezone validation, briefing counts, search attribution and fetch-failure handling without treating snippets as read, SSRF URL rejection, prompt-injection isolation (including sentinel-delimiter breakouts, tool-result wrapping, memory-context separation and adversarial page/file content), research run persistence/cancellation/safe error fields/pagination, citation validation, file allowlist/traversal/size/type/parser safety, table analysis, consent/confirmation gates, tool tier enforcement and exact-argument approval/expiry/reuse, plus absence of secrets or document content in logs. Phase 7 tests cover Google route auth/default-disabled behavior, config validation, OAuth state/CSRF/PKCE and scope minimization, callback denial/error handling, token refresh/401 retry/invalid_grant token clearing, scope/service/consent/confirmation enforcement, mocked Gmail/Calendar/Classroom/Drive/Tasks reads, Gmail/Calendar/Drive/Docs/Tasks write approvals and Drive delete gate, Classroom denial/read-only boundary, disconnect/revocation statuses and token deletion, audit metadata redaction/token secrecy and dynamic Google tool availability. Voice tests cover the SSE pipeline and event contract, cancellation/timeout and owner-bound sessions, readiness voice checks, upload/content-type validation, browser and Groq adapter request/error handling with mocked transports, chunking and TTS-failure fallback. Live provider, microphone/browser, Pi monitoring/systemd and Tailscale latency checks are not run by the unit suite; use the dashboard timings from a real session (or inspect `done.timings` in the SSE stream) for opt-in benchmarking after approval.

Phase 1–7 UX tests cover durable streaming reattach/cancel/idempotency/drafts/handoff, login throttling/sliding sessions/named devices, intent parsing/routing heuristics/style notes/questions, spaces/capture/vision/briefs, notification dedupe/redaction/quiet hours/digest/Telegram privacy/Google expiry, activity undo/trust rules/permissions/why-answer context, and settings preferences/checklist/provider-test limiter/cache clear. `test_web_push.py` covers VAPID signing, independent RFC 8291 payload decryption, endpoint/host validation, generic vs. detailed payload privacy, background delivery with bounded retries, `404`/`410` subscription removal, digest behavior, API lifecycle/limits/cooldown, logout/device-revoke cleanup and log redaction. The repository-level `scripts/verify_ux_e2e.py` runs an offline end-to-end UX flow and scans logs, API responses, SQLite tables and the built dashboard for secret/message leakage or external requests; run it from the repo root with `.venv/bin/python scripts/verify_ux_e2e.py` (add `--skip-suites` to skip the pytest/Vitest/build subprocesses). Manual Telegram, real phone Web Push (HTTPS/Tailscale and iOS Home Screen), Android install/share-target, notification interaction and Pi checks are described in `docs/ux-guide.md` and `docs/pi-deployment.md`.

Live provider checks must be run separately after approval.
