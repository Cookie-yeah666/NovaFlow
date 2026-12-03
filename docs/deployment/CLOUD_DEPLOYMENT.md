# Cloud Deployment

## Role

```text
STUDYFORGE_RUNTIME_ROLE=cloud
STUDYFORGE_ENVIRONMENT=production
STUDYFORGE_CLOUD_AUTH_ENABLED=true
STUDYFORGE_CLOUD_AUTH_INVITE_ENABLED=true
STUDYFORGE_CLOUD_AUTH_PHONE_VERIFICATION_ENABLED=false
STUDYFORGE_WEB_AGENT_ENABLED=true
```

The Web Agent runs in a per-user server workspace. The science worker remains
disabled and the science workbench is hidden in this release.

## Process

Run one FastAPI process behind Nginx:

```text
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100 --workers 1
```

SQLite uses WAL and busy timeout in sync/storage services. Keep one writer process unless a future Repository migration changes this.

## Persistence

The following state must live on persistent storage:

- `studyforge_data/` including `cloud_auth.db` and all business databases.
- The configured `STUDYFORGE_CLOUD_AUTH_CONTROL_DB` outside the public static tree.
- The private operator invitation list, which is not stored in source control.

An ephemeral filesystem resets accounts, sessions, invitation claims, and user
data on deployment or restart.

## Invitation-Only Beta

Cloud Auth can be used without an email or SMS provider:

```powershell
python tools/manage_invite_codes.py list
python tools/manage_invite_codes.py issue --count 10 --prefix BETA
```

Issue output contains usable one-time codes and should be captured in a private
operator channel. Database records contain only hashes and four-character hints.
Phone verification stays disabled unless a real sender supporting the `phone`
channel is installed and `STUDYFORGE_CLOUD_AUTH_PHONE_VERIFICATION_ENABLED=true`
is explicitly configured.

During invitation beta, email is a login identifier but is not verified. Password
recovery remains unavailable until a delivery provider is configured.

## Web Workspace

The public Web product exposes learning, practice, library, literature, growth,
and Agent workspace flows. Agent commands use the configured command allowlist,
approval policy, timeout, and per-user workspace boundary. When Docker is
available, commands run in the configured sandbox image; otherwise the bounded
server process fallback is used.

The experiment/data-processing workspace remains hidden while its product flow
is incomplete. The internship workspace is enabled only after its source
coverage and cache checks pass.

## Internship Public-Page Crawler

Install the Playwright browser runtime on the worker host:

```text
python -m playwright install chromium
```

Windows development may use the installed Microsoft Edge browser. Linux cloud
deployments should use the Playwright Chromium binary or set
`STUDYFORGE_EDGE_PATH` to an explicitly managed browser executable.

Run the internship worker independently from FastAPI:

```text
python -m app.internships.worker --loop --if-stale-hours 12 --interval-minutes 30
```

Only one worker acquires `studyforge_data/internships.worker.lock`. Public-page
adapters stop on login walls, CAPTCHA, 401/403/429 challenge pages, and do not
bypass platform controls.

## Required Secrets

- `STUDYFORGE_SECRET_KEY_FILE` location outside static and release folders.
- Runtime public key in `STUDYFORGE_RUNTIME_PUBLIC_KEY`.
- TLS certificate managed by Nginx or the platform.
- AI provider keys entered by users or a separately protected service secret.

## Verify

```text
GET /api/v1/health
GET /api/v1/runtime/status
POST /api/v1/agent/tasks  -> accepted after a user workspace is selected
POST /api/v1/science/projects -> 403 desktop_required
POST /api/v1/sync/outbox -> allowed for structured payload
GET /api/v1/auth/capabilities -> registration.invite true when active codes exist
```

## Blocked

No public cloud deployment was performed. Domain, DNS, paid resources and production credentials require explicit user approval.
