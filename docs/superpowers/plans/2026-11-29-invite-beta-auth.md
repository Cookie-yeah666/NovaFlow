# Invite-Only Beta Auth Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add server-validated one-time invitation registration and operator-managed beta codes while leaving OTP delivery infrastructure available but disabled.

**Architecture:** Extend the existing Cloud Auth SQLite schema with hashed invitation codes. CloudAuthService owns atomic redemption and account creation; a CLI owns operator generation and lifecycle changes. The public registration page switches to the invitation endpoint when delivery providers are unavailable.

**Tech Stack:** Python 3, FastAPI, Pydantic, SQLite, Argon2, vanilla JavaScript, pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-invite-beta-auth-design.md`

## Global Constraints

- Generated codes use `SF-XXXX-XXXX` with exactly 10 codes for the initial batch.
- Invitation codes are one-time, server-side, and stored only as SHA-256 hashes.
- Code display happens only at issue/replace time; list output must mask values.
- Phone verification defaults to disabled through `STUDYFORGE_CLOUD_AUTH_PHONE_VERIFICATION_ENABLED=false`.
- Existing email verification code paths and database records must remain intact.
- Do not expose invitation administration through a public HTTP route.

## Review Focus

- Two simultaneous registrations using one code must create at most one user.
- A failed user creation must roll back the invitation claim.
- A claimed or disabled code must not become reusable after restart or replay.
- Provider-disabled deployments must still render a usable invitation form.
- Operator output must show usable new codes once while list output keeps them masked.

---

### Task 1: Invitation Schema And Service

**Files:**
- Modify: `app/auth/cloud_store.py`
- Modify: `app/auth/cloud_service.py`
- Modify: `app/config.py`
- Test: `tests/test_cloud_auth_service.py`
- Test: `tests/test_cloud_auth_schema.py`

**Interfaces:**
- Consumes: existing `CloudAuthStore`, `_normalize_identifier`, `_new_session`, and password policy.
- Produces: `CloudAuthService.confirm_invite_registration(*, invite_code: str, email: str, password: str, display_name: str, username: str | None, school_code: str = "", student_id: str | None = None, device_name: str, platform: str, ip_address: str = "", user_agent: str = "") -> dict[str, Any]`.
- Produces: `CloudAuthService.issue_invite_codes(*, count: int, prefix: str = "BETA") -> list[dict[str, Any]]`.
- Produces: `CloudAuthService.list_invite_codes() -> list[dict[str, Any]]`.
- Produces: `CloudAuthService.replace_invite_code(invite_id: str) -> dict[str, Any]`.
- Produces: `CloudAuthService.set_invite_code_status(invite_id: str, status: str) -> dict[str, Any]`.
- Produces: `CloudAuthService.has_active_invite_codes() -> bool`.

- [ ] **Step 1: Add failing service tests**

Add tests asserting that an issued code registers an account, the identity has no `verified_at`, the invitation becomes claimed, reuse returns `invite_code_used`, and restart preserves the claim.

- [ ] **Step 2: Run the focused tests and verify RED**

Run: `python -m pytest -q tests/test_cloud_auth_service.py -k invite`
Expected: FAIL because invitation methods and schema do not exist.

- [ ] **Step 3: Add schema version 5 and invitation service methods**

Create `cloud_invite_codes` with unique `label`, unique `code_hash`, status, claim metadata, and timestamps. Implement generation, listing, replacement, disabling, active-count lookup, and atomic invite redemption.

- [ ] **Step 4: Add failure-state tests**

Cover malformed, unknown, disabled, and already-claimed codes; verify no `cloud_users` row is created for each failure.

- [ ] **Step 5: Run service and schema tests**

Run: `python -m pytest -q tests/test_cloud_auth_service.py tests/test_cloud_auth_schema.py`
Expected: PASS.

### Task 2: Invitation HTTP API And Capabilities

**Files:**
- Modify: `app/api/routes_cloud_auth.py`
- Modify: `tests/test_cloud_auth_api.py`
- Modify: `tests/test_auth_web_and_portal.py`

**Interfaces:**
- Consumes: `CloudAuthService.confirm_invite_registration` and `has_active_invite_codes`.
- Produces: `POST /api/v1/auth/register/invite`.
- Produces capability keys `registration.invite: bool` and the default value `code_login.phone: false`.

- [ ] **Step 1: Add failing API tests**

Post email identity, display name, password, and invitation code to
`/api/v1/auth/register/invite`; assert a session cookie, one user, and one
claimed invitation. Assert the endpoint works with `UnavailableVerificationSender`.
- [ ] **Step 2: Run the focused API test and verify RED**

Run: `python -m pytest -q tests/test_cloud_auth_api.py -k invite`
Expected: FAIL with HTTP 404.

- [ ] **Step 3: Add Pydantic request model and endpoint**

Use the existing cookie/session response helpers and error mapping. Add the
invitation capability without claiming email or phone delivery is configured.
- [ ] **Step 4: Add the phone-disabled capability assertion**

Construct a sender that supports both channels and assert phone remains false
when `cloud_auth_phone_verification_enabled` is false.
- [ ] **Step 5: Run API and portal auth tests**

Run: `python -m pytest -q tests/test_cloud_auth_api.py tests/test_auth_web_and_portal.py`
Expected: PASS.

### Task 3: Operator CLI And Initial Codes

**Files:**
- Create: `tools/manage_invite_codes.py`
- Create: `docs/BETA_INVITE_CODES.md`
- Test: `tests/test_manage_invite_codes.py`

**Interfaces:**
- Consumes: `Settings`, `initialize_cloud_auth`, `CloudAuthService`.
- Produces CLI commands `issue`, `list`, `replace`, `disable`, and `enable`.

- [ ] **Step 1: Add failing CLI tests**

Invoke command handlers with a temporary `STUDYFORGE_DATA_DIR`; assert `issue
--count 2` prints exactly two unique codes, `list` masks them, `replace` makes
the old code invalid, and `disable` prevents redemption.
- [ ] **Step 2: Run CLI tests and verify RED**

Run: `python -m pytest -q tests/test_manage_invite_codes.py`
Expected: FAIL because the module does not exist.

- [ ] **Step 3: Implement the CLI**

Use argparse and the real Cloud Auth service. Never write plaintext codes into
the database. Print the issue result as a numbered text block and masked list rows.
- [ ] **Step 4: Run CLI tests**

Run: `python -m pytest -q tests/test_manage_invite_codes.py`
Expected: PASS.

- [ ] **Step 5: Generate exactly 10 initial codes**

Run: `python tools/manage_invite_codes.py issue --count 10 --prefix BETA`
Record the plaintext list in `docs/BETA_INVITE_CODES.md` for the operator, and
store only hashes in the configured Cloud Auth database.

### Task 4: Invitation Registration UI

**Files:**
- Modify: `static/portal/register.html`
- Modify: `static/portal/auth.js`
- Modify: `static/portal/auth.css`
- Test: `tests/test_auth_web_and_portal.py`

**Interfaces:**
- Consumes: `POST /api/v1/auth/register/invite` and `registration.invite`.
- Produces: visible one-time beta notice, invitation code field, invite-first
  validation, and a disabled legacy email-code form.

- [ ] **Step 1: Add failing static UI tests**

Assert the register page contains an invitation field and the JavaScript posts
to the invitation endpoint. Assert old "send email code" is hidden or removed
when email delivery is unavailable.
- [ ] **Step 2: Run UI tests and verify RED**

Run: `python -m pytest -q tests/test_auth_web_and_portal.py -k register`
Expected: FAIL because invitation UI is absent.
- [ ] **Step 3: Replace the email-code-first form**

Keep email, display name, username, school code, student ID, password, terms,
and add invitation code. Explain that email is a login identifier and password
recovery is unavailable until email verification is configured.
- [ ] **Step 4: Add invitation errors and capability handling**

Map `invite_code_invalid`, `invite_code_used`, and `invite_disabled` to clear
Chinese messages. Keep the blocked state if no active invitations exist.
- [ ] **Step 5: Run static and syntax checks**

Run: `python -m pytest -q tests/test_auth_web_and_portal.py` and `node --check static/portal/auth.js`
Expected: PASS.

### Task 5: Concurrency, Regression, And Documentation

**Files:**
- Modify: `tests/test_cloud_auth_concurrency.py`
- Modify: `README.md`
- Modify: `docs/deployment/CLOUD_DEPLOYMENT.md`

**Interfaces:**
- Consumes: all prior public APIs.
- Produces: verified one-time redemption under concurrency and operator setup docs.

- [ ] **Step 1: Add a failing concurrent redemption test**

Launch two simultaneous confirmations with the same invitation and different
email identities; assert one succeeds, one returns `invite_code_used`, and the
database contains one user tied to one claim.
- [ ] **Step 2: Run and verify RED**

Run: `python -m pytest -q tests/test_cloud_auth_concurrency.py -k invite`
Expected: FAIL before the atomic path is wired.
- [ ] **Step 3: Harden the transaction**

Perform claim, user insert, identity insert, and session issue under
`BEGIN IMMEDIATE`; rollback all writes on any error.
- [ ] **Step 4: Document beta operation**

Document invite generation, replacement, disabling, phone opt-in, data
persistence requirements, and the fact that email verification/password
recovery remain provider-dependent.
- [ ] **Step 5: Run full verification**

Run: `python -m pytest -q` and `node --check static/portal/auth.js`
Expected: all tests PASS and JavaScript syntax check exits 0.
