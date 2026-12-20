# Google Account Integration Setup (Phase 7)

This guide covers connecting ATHENA to Google with official Google APIs and OAuth 2.0. The integration is **disabled by default** (`ATHENA_GOOGLE_ENABLED=false`) and no live Google call, OAuth flow or account change has been performed by the project test suite.

The instructions below use a **Web application** OAuth client with an HTTPS redirect URI on the headless backend (for example through private Tailscale Serve), rather than a Desktop/loopback client. This is an approved Phase 7 deviation from the original `PROJECT_SPEC.md` Desktop-client note: the backend may run headless on the Pi or laptop, while the browser completing Google consent can be on Aditya's laptop or phone. The backend still owns the client secret, PKCE verifier and tokens. Do not configure router port forwarding, public hosting or Tailscale Funnel.

Official references to re-check before setup (Google changes limits, UI labels and policies):

- OAuth 2.0 overview: <https://developers.google.com/identity/protocols/oauth2>
- OAuth app verification: <https://support.google.com/cloud/answer/13463073>
- Restricted-scope verification and security assessment: <https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification>
- Classroom API authorization scopes: <https://developers.google.com/workspace/classroom/guides/auth>
- Classroom API user eligibility: <https://developers.google.com/workspace/classroom/guides/key-concepts/user-eligibility>
- Classroom courses.list (access depends on what the requesting user may view): <https://developers.google.com/workspace/classroom/reference/rest/v1/courses/list>

## 1. Choose the redirect origin

The redirect URI is:

```text
<ATHENA_GOOGLE_PUBLIC_BASE_URL><ATHENA_GOOGLE_REDIRECT_PATH>
```

The default path is `/google/oauth/callback`. For example, with the backend served privately through Tailscale Serve at `https://athena-laptop.tailnet-example.ts.net`:

```text
https://athena-laptop.tailnet-example.ts.net/google/oauth/callback
```

Use the real MagicDNS name from `tailscale status`; the name above is illustrative. The browser only needs to reach the backend at that HTTPS URL. The backend can stay bound to `127.0.0.1` behind Tailscale Serve, and the browser can be on the laptop or phone. Non-loopback public base URLs must use HTTPS; plain HTTP is accepted only for loopback development and is not appropriate for Google OAuth.

## 2. Prepare Google Cloud Console

1. Create or select a Google Cloud project for ATHENA.
2. Enable only the APIs for services you intend to use:
   - Gmail API
   - Google Calendar API
   - Google Classroom API
   - Google Drive API
   - Google Docs API
   - Google Tasks API
3. Configure the OAuth consent screen / Google Auth Platform:
   - App name, user support email and developer contact email.
   - User type: **External** for a personal Gmail account; **Internal** only if using a Google Workspace organization where that is appropriate.
   - Add your own Google Account as a test user if the app remains in **Testing** publishing status.
   - Add only the scopes corresponding to services/write features you will enable. The backend requests the exact list shown in step 4; extra scopes configured in the console do not make ATHENA request them.
4. Create credentials:
   - Application type: **Web application** (not Desktop).
   - Authorized redirect URI: the exact HTTPS URI from step 1. Scheme, host, port (if any) and path must match, with no wildcard and no extra trailing slash unless it is part of the configured path.
   - You can leave authorized JavaScript origins empty because ATHENA uses the backend as the confidential OAuth client.
   - Copy the client ID and client secret into the backend `.env` locally. Do not paste secrets into chat, tickets, browser storage, the dashboard or git.

### Verification, Testing mode and Classroom eligibility

- Sensitive and restricted scopes can require Google OAuth verification. Restricted scopes used by apps that can access data from or through a server can also require a third-party security assessment. Google's current documentation identifies which scopes are sensitive/restricted in the Cloud Console Data Access page and describes limited exceptions (for example personal use or development/testing). ATHENA does not claim any exception or verification approval on your behalf.
- Testing publishing status is not a general bypass. Google documents a cap on test users, tester warning screens and limited refresh-token lifetime while the app is in Testing. Check current Google documentation before relying on it.
- Classroom availability depends on the Google Account type, role, Google Workspace for Education license or institution/admin settings, granted scopes and whether the Classroom API can be used for that account. Google may return `PERMISSION_DENIED` or an empty/limited result even when OAuth succeeded. ATHENA reports unsupported access honestly and never claims a check passed unless Google confirms it.
- Classroom is read-only in ATHENA. No Classroom write scope is requested, and ATHENA does not submit coursework or alter grades/records.

## 3. Configure the backend environment

Add values to the backend's gitignored `.env` (see `.env.example` for every setting). Never commit `.env`.

```dotenv
ATHENA_GOOGLE_ENABLED=true
ATHENA_GOOGLE_CLIENT_ID=
ATHENA_GOOGLE_CLIENT_SECRET=
ATHENA_GOOGLE_PUBLIC_BASE_URL=https://athena-laptop.tailnet-example.ts.net
ATHENA_GOOGLE_REDIRECT_PATH=/google/oauth/callback
ATHENA_GOOGLE_TOKEN_FILE=data/google/tokens.json
ATHENA_GOOGLE_READ_SERVICES=calendar
ATHENA_GOOGLE_WRITE_FEATURES=
ATHENA_GOOGLE_CONSENT_REQUIRED=true
ATHENA_GOOGLE_ALLOW_DRIVE_DELETE=false
```

Also configure the existing network/session settings for HTTPS access, for example:

```dotenv
ATHENA_HOST=127.0.0.1
ATHENA_ALLOWED_HOSTS=127.0.0.1,localhost,athena-laptop.tailnet-example.ts.net
ATHENA_ALLOWED_ORIGINS=http://127.0.0.1:4173,https://athena-laptop.tailnet-example.ts.net,https://athena-laptop.tailnet-example.ts.net:8443
ATHENA_SESSION_COOKIE_SECURE=true
```

Optional: set `ATHENA_GOOGLE_UI_URL` to the dashboard URL shown as a return link on the OAuth callback page. On the Pi, set `ATHENA_GOOGLE_TOKEN_FILE` to a protected location on project storage (for example under `/mnt/seafile/athena/data/google/`), not a world-readable path. The token store creates the parent directory with owner-only permissions where supported, writes atomically and sets the token file to mode `0600`.

Restart the backend after editing `.env`.

## 4. Scopes requested and why

Only the OAuth base identity scopes plus scopes for currently enabled read services and write features are requested. Enabling another service/feature changes the required scopes; reauthorize from the dashboard so Google can show and grant them. The backend enforces configuration, connection, per-service consent and granted scopes before every call.

| Configuration | Exact scope URIs | Purpose |
| --- | --- | --- |
| Always (OAuth identity) | `openid` | Confirm the Google account identity associated with the session. |
| Always (OAuth identity) | `https://www.googleapis.com/auth/userinfo.email` | Display the connected Google Account email. |
| Read: `calendar` (default) | `https://www.googleapis.com/auth/calendar.calendarlist.readonly` | View the user's calendar list. |
| Read: `calendar` | `https://www.googleapis.com/auth/calendar.events.readonly` | Read events on the user's calendars. |
| Read: `gmail` | `https://www.googleapis.com/auth/gmail.readonly` | Read Gmail messages/threads/attachments and settings needed by the narrow read tools. |
| Read: `classroom` | `https://www.googleapis.com/auth/classroom.courses.readonly` | View Classroom courses the user can access. |
| Read: `classroom` | `https://www.googleapis.com/auth/classroom.announcements.readonly` | View announcements for accessible courses. |
| Read: `classroom` | `https://www.googleapis.com/auth/classroom.coursework.me.readonly` | View the user's own coursework and grades. |
| Read: `classroom` | `https://www.googleapis.com/auth/classroom.courseworkmaterials.readonly` | View classwork materials for accessible courses. |
| Read: `classroom` | `https://www.googleapis.com/auth/classroom.student-submissions.me.readonly` | View the user's own submission status. |
| Read: `drive` | `https://www.googleapis.com/auth/drive.metadata.readonly` | View metadata for Drive files/folders needed to locate relevant files. |
| Read: `drive` | `https://www.googleapis.com/auth/drive.readonly` | Read/download selected Drive file content after locating it; Drive indexing is not implemented. |
| Read: `tasks` | `https://www.googleapis.com/auth/tasks.readonly` | View Google Tasks task lists and tasks. |
| Write: `gmail_draft` | `https://www.googleapis.com/auth/gmail.compose` | Create Gmail drafts only. Google's `gmail.compose` scope also permits sending, so ATHENA enforces draft-only behavior and per-message confirmation gates in code. |
| Write: `gmail_send` | `https://www.googleapis.com/auth/gmail.send` | Send a Gmail message only after exact recipient/subject/body confirmation. |
| Write: `calendar_write` | `https://www.googleapis.com/auth/calendar.events` | Create, update or delete Calendar events only with exact change approval. |
| Write: `drive_create` | `https://www.googleapis.com/auth/drive.file` | Create text files in Drive that ATHENA creates/opens; exact approval required. |
| Write: `drive_organize` | `https://www.googleapis.com/auth/drive.file` | Move files within the `drive.file` grant; delete only if `ATHENA_GOOGLE_ALLOW_DRIVE_DELETE=true` and exact approval is confirmed. |
| Write: `docs_write` | `https://www.googleapis.com/auth/documents` and `https://www.googleapis.com/auth/drive.file` | Create and edit Google Docs with exact approval. |
| Write: `tasks_write` | `https://www.googleapis.com/auth/tasks` | Create, update, complete or delete Google Tasks with exact approval. |

No Classroom write scope is defined or requested. Google classifies scopes (non-sensitive, sensitive, restricted) in the Cloud Console; review that page and Google's current verification rules for the exact set you enable.

## 5. Connect from the dashboard

1. Open the dashboard over the configured HTTPS origin and sign in.
2. Open **Google** in the sidebar. Confirm the displayed redirect URI exactly matches the Authorized redirect URI in Google Cloud.
3. Click **Connect Google account** (or **Reauthorize Google account** after changing config/scopes). The backend returns a Google authorization URL with PKCE and a single-use state; the browser navigates to Google.
4. Complete Google consent in the browser. Google redirects to the backend callback path, which validates state/PKCE, exchanges the code server-side, stores tokens in the protected token file and shows a minimal result page. The dashboard never sees the client secret or OAuth tokens.
5. Return to the dashboard. Grant per-service **data-sharing consent** for each enabled service/tool you intend to use. Only relevant data is sent to the configured model provider when a tool/read is used; Google content is treated as untrusted.
6. Use **Check Calendar/Gmail/...** to make a minimal read-only request. A failed check is shown with Google's safe error code/message and does not claim success.
7. To disconnect, click **Disconnect Google account** and confirm. ATHENA deletes local tokens immediately and asks Google to revoke the grant; the result distinguishes confirmed revocation from `revoke_failed` (where local tokens were deleted but Google could not be reached).

## 6. Safety boundaries

- **Read-only first:** default read services are `calendar` only; Gmail, Classroom, Drive and Tasks must be explicitly enabled. All write features default to off.
- **Exact confirmation for writes:** Google write tools are approval-tier and hidden unless enabled, connected, consented and correctly scoped. Confirmation must match the exact action/arguments; passing a generic approval cannot execute a different action.
- **Sending is separate from drafting:** drafting never sends. Sending requires confirmation of exact recipient, subject and body and success is reported only after Google confirms.
- **Calendar:** create/edit/delete require confirmation of the exact change.
- **Drive/Docs:** create/edit/move/delete each require exact approval. File deletion is blocked unless `ATHENA_GOOGLE_ALLOW_DRIVE_DELETE=true`, `drive_organize` is enabled and the exact delete approval is granted.
- **Classroom:** read-only; ATHENA cannot submit coursework or alter grades/records.
- **Google Tasks vs ATHENA tasks:** separate stores. No implicit sync occurs in either direction.
- **Secrets:** client secret and refresh/access tokens stay in `.env` and the protected token file. Tokens are not stored in SQLite, frontend bundles, browser storage, URLs, API responses, audit metadata or model prompts; log redaction covers Google OAuth token patterns. Audit entries record safe action metadata only.
- **Consent:** with `ATHENA_GOOGLE_CONSENT_REQUIRED=true` (default), tools/read calls for a service are denied until `google_consent_<service>` is explicitly granted and remain hidden from the model until then.
- **Failure honesty:** Google errors/denials are surfaced as safe codes/messages; a failed revocation or API call is never reported as success.

## 7. Offline validation and live checks

Offline tests use temporary databases, temporary token files and an in-memory `httpx.MockTransport`; they do not contact Google:

```bash
.venv/bin/python -m pytest backend/tests/test_google.py -q
.venv/bin/python -m pytest backend/tests -q
cd dashboard && npm test && npm run typecheck && npm run lint && npm run build
```

Real Google authorization and live API checks (including sending email or modifying/deleting Drive/Calendar/Tasks data) require Aditya's explicit approval per action. Do not test writes against a real account without confirming the exact action. Review Google's current data-handling and retention terms before sending Gmail/Calendar/Classroom/Drive content to the configured LLM provider.

## 8. Troubleshooting

- `redirect_uri_mismatch`: the configured public base URL + redirect path does not exactly match the Google Cloud Authorized redirect URI, or the backend `.env` was not restarted.
- `invalid_client` / `unauthorized_client`: wrong client ID/secret, wrong client type, or client disabled. Recheck `.env` without printing secret values.
- `access_denied` / Authorization cancelled: consent was denied or the account is not allowed (for example not added as a test user while Testing).
- `google_scope_missing` / needs scope: configuration requests scopes that were not granted; reauthorize and grant them, or disable the feature/service.
- `google_not_connected` / token expired/reauthorization needed: reconnect the account. If the refresh token is absent/expired or invalid_grant is returned, the backend clears invalid tokens and asks for reconnection.
- `google_classroom_unavailable`: the Classroom API is unavailable for this account/role/API exposure or Google denied access; ATHENA reports unsupported access rather than fabricating courses.
- `google_token_store_unavailable`: token file is unreadable/unwritable or invalid. Disconnect to clear it and reconnect; check ownership/permissions on the protected directory.
- Revocation failed: local tokens were deleted but Google could not confirm revocation. Remove ATHENA manually from the Google Account permissions page if needed.
