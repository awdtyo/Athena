# ATHENA Backend (Phase 1)

FastAPI backend for single-user authenticated text chat. The only provider adapter is **Groq** using its OpenAI-compatible Chat Completions API.

## Provider verification (checked 2026-12-17)

- Official docs: [OpenAI compatibility](https://console.groq.com/docs/openai), [text generation/streaming](https://console.groq.com/docs/text-chat), [models](https://console.groq.com/docs/models), [rate limits](https://console.groq.com/docs/rate-limits), [your data](https://console.groq.com/docs/your-data).
- Base URL: `https://api.groq.com/openai/v1`; endpoint: `POST /chat/completions`; auth: `Authorization: Bearer <key>`.
- Configured default model: `openai/gpt-oss-120b` (listed as a production model). The free-plan table listed 10 RPM / 100 RPD / 8K TPM / 200K TPD at check time; quotas and model availability change, so verify your account console before relying on them.
- Data-handling docs state inference customer data is not retained by default, except temporary logs (up to 30 days) for reliability/abuse monitoring, with optional Zero Data Retention controls. This is not a claim of "no training"; review current terms yourself.
- No live provider call was made during development or tests.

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

Copy `.env.example` to `.env` and fill it locally; `.env` is gitignored.

```bash
cp .env.example .env
.venv/bin/python scripts/hash_password.py   # put hash in ATHENA_AUTH_PASSWORD_HASH
```

Set at least:

- `ATHENA_AUTH_PASSWORD_HASH` (scrypt hash from the script)
- `ATHENA_LLM_API_KEY` (Groq API key; leave empty to run in provider-not-configured state)
- `ATHENA_LLM_MODEL` (default verified `openai/gpt-oss-120b`)
- On the Pi: `ATHENA_DATA_DIR=/mnt/seafile/athena/data`, `ATHENA_LOG_DIR=/mnt/seafile/athena/logs`

The backend refuses non-loopback bind hosts (`127.0.0.1`, `localhost`, `::1` only). Auth is enforced even on a private network. For HTTPS through a private Tailscale setup, set `ATHENA_SESSION_COOKIE_SECURE=true` and add the exact host/origin to `ATHENA_ALLOWED_HOSTS` / `ATHENA_ALLOWED_ORIGINS`; Tailscale itself is not configured here.

## Run

**Laptop-side:**

```bash
.venv/bin/python -m backend
```

**Pi-side (over SSH, after copying the project and creating the Pi venv):**

```bash
cd /mnt/seafile/athena
.venv/bin/python -m backend
```

The server binds to `127.0.0.1:8000` by default. `GET /health` is public liveness; `GET /ready` returns `503` with `provider_not_configured` / `auth_not_configured` when setup is incomplete. The app starts without a provider key and never fabricates a reply.

## API summary

- `GET /health`, `GET /ready`
- `POST /auth/login` `{"password": "..."}` -> sets HttpOnly, SameSite=Strict session cookie
- `POST /auth/logout`, `GET /auth/session`
- `GET /conversations`, `POST /conversations` `{"title": "..."}`
- `GET /conversations/{id}`, `GET /conversations/{id}/messages`
- `POST /conversations/{id}/messages` `{"content": "...", "stream": true}`

All conversation/auth-session routes require the session cookie. Streaming responses use SSE events: `start`, `delta`, `done`, or `error`. Client disconnect/cancellation aborts the upstream stream and saves partial text with status `cancelled`; the overall timeout saves status `error` and emits `provider_timeout`. Messages persist in `$ATHENA_DATA_DIR/athena.db` across restarts.

Example (after configuring `.env` and starting the backend):

```bash
curl -sS -c /tmp/athena.cookies -H 'Content-Type: application/json' \
  -d '{"password":"your-local-password"}' http://127.0.0.1:8000/auth/login
curl -sS -b /tmp/athena.cookies -H 'Content-Type: application/json' \
  -d '{"title":"Example"}' http://127.0.0.1:8000/conversations
# use the returned id in place of <id>; this makes a real provider call
curl -N -sS -b /tmp/athena.cookies -H 'Content-Type: application/json' \
  -d '{"content":"Hello","stream":true}' \
  http://127.0.0.1:8000/conversations/<id>/messages
```

## Tests (offline, mocked provider, temp databases)

**Laptop-side:**

```bash
.venv/bin/python -m pytest backend/tests -q
```

No test makes a live provider call. Live smoke testing requires a configured account and your explicit approval.
