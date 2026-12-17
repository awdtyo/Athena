# ATHENA Backend (Phase 3)

FastAPI backend for single-user authenticated local text chat with a configurable model registry and deterministic routing. Provider adapters use the OpenAI-compatible Chat Completions API. Groq is the enabled free default. Google Gemini is an optional second OpenAI-compatible route shipped disabled by default.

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

## Model registry (`config/models.yaml`)

Non-secret provider and model definitions live in `config/models.yaml`. Secrets stay in `.env` and are referenced only by credential name (for example `groq_api_key`). The registry is validated at startup:

- Only `billing: free` models are accepted.
- Provider base URLs must use HTTPS and must not embed credentials.
- Duplicate model keys, duplicate provider/model pairs, unknown providers, empty capabilities/tasks and unknown credential names are rejected.
- Every model must declare at least one task category and the capabilities it supports.
- Credential names must be in the `Settings.credential_value()` allowlist.

If the registry is missing or invalid, authentication and basic app state still work, while `/ready` reports `invalid_model_registry` and routing/intelligence endpoints return a safe `model_registry_invalid` error.

Configured models:

| Key | Provider | Model ID | Default state | Tasks / capabilities |
| --- | --- | --- | --- | --- |
| `groq-gpt-oss-120b` | Groq | `openai/gpt-oss-120b` | Enabled | All task categories; configurable output |
| `groq-gpt-oss-20b` | Groq | `openai/gpt-oss-20b` | Enabled | All task categories; configurable output |
| `gemini-3-5-flash-lite` | Gemini | `gemini-3.5-flash-lite` | Disabled by default | All task categories; requires `ATHENA_GEMINI_API_KEY` |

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

## API summary

All routes are local-only and require the authenticated session except health checks.

- `GET /ready` — readiness plus model registry/provider reason (`missing_provider_credentials`, `no_enabled_model`, `invalid_model_registry`).
- `POST /conversations`, `GET /conversations`, `GET /conversations/{id}/messages` — existing chat persistence.
- `POST /conversations/{id}/messages` — chat; accepts `task_category` and one-request `temporary_model_key`, plus `stream`. SSE events remain `start`, `delta`, `done`, `error`. Assistant messages and responses include `model_key`, `provider_id`, `model_id`, `route_mode`, `task_category` and `fallback_used`.
- `PUT /conversations/{id}/override` — set or clear a conversation model override.
- `GET /intelligence` — sanitized registry, mode, task routes, routing settings and health/status data; never returns secrets.
- `PUT /intelligence/mode` — set `auto` or `manual` with a validated manual model key.
- `PUT /intelligence/tasks/{category}` — set a custom ordered task route or reset it with an empty list.
- `POST /intelligence/models/{key}/test` — bounded synthetic connectivity test (`Reply with the single word OK.`, max 16 output tokens, temperature 0). It returns `ok`, safe `code`/`message`, latency, truncated sample, `quota: "unknown"` and updated health. Provider failures return `200 ok:false`; unknown/unavailable models return `404`/`409`. This endpoint makes a real provider call when invoked, so use it only with configured credentials and approval.

## Security and privacy

- The backend binds to `127.0.0.1` only; do not use `0.0.0.0` or expose it through a tunnel/proxy.
- State-changing endpoints validate `Origin`, and CORS permits only the local dashboard origin.
- API keys and password hashes are redacted from logs and never included in API responses or frontend assets.
- Do not send onboarding/profile or external-account content to a provider until the applicable user consent is recorded. External content is untrusted and cannot authorize tool calls.
- Live provider/API tests are opt-in and require explicit approval; ordinary tests are offline and mock all provider calls with temporary databases.

## Testing

Offline tests use temporary SQLite databases and mocked providers/transports; no network access or real API calls are made:

```bash
.venv/bin/python -m pytest backend/tests -q
```

Relevant suites: `test_config.py`, `test_db.py`, `test_provider_groq.py`, `test_registry.py`, `test_routing.py`, `test_security.py` and the existing chat/auth tests. Live provider checks must be run separately after approval.
