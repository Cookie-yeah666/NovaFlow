# StudyForge Web + Desktop Hybrid Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a shared StudyForge product with a cloud-safe Web entry, a complete local Desktop runtime, explicit execution/storage boundaries, structured sync, secure packaging, updates, and verified delivery.

**Architecture:** Keep the existing FastAPI application and native frontend. Add a runtime-role policy, unified StorageService, sync outbox, hardened local-runtime middleware, Tauri process bridge, release/runtime managers, and role-aware UI states without replacing current business modules.

**Tech Stack:** Python 3.14 development, FastAPI, SQLite, native HTML/CSS/JavaScript, Node 24, Tauri 2, Rust, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-27-web-desktop-hybrid-design.md`

## Global Constraints

- Preserve all existing business features and data.
- Do not rewrite the frontend framework.
- `hybrid`, `enhanced`, and `none` are fixed architecture decisions.
- Cloud must never execute user Agent/Science work or persist raw local files.
- Desktop local services bind only to `127.0.0.1`.
- Runtime tokens never appear in URLs or normal logs.
- All path handling rejects absolute user paths, traversal, and symlink escape.
- Existing `studyforge_data` data must remain readable.
- Do not delete or overwrite uncommitted parallel science/growth work.
- Do not claim unexecuted Docker, Tauri, signing, clean-machine, or cloud-production verification.
- Every production behavior is added through a failing test first.

## Review Focus

- A Cloud request that bypasses the UI must still be rejected.
- A crafted path or archive must not escape the user/project storage root.
- A retried sync push must not create duplicate records.
- A newer local revision must not be overwritten by an older remote revision.
- A browser or hostile web page must not call the Desktop local runtime without its secret.
- A failed migration or update must leave the old usable data/runtime in place.
- Demo content must never be mistaken for a real local workspace.

---

### Task 1: Runtime Roles and Cloud Execution Guard

**Files:**
- Create: `app/runtime.py`
- Create: `app/api/routes_runtime.py`
- Create: `tests/test_runtime_roles.py`
- Modify: `app/config.py`
- Modify: `app/deps.py`
- Modify: `app/main.py`

**Interfaces:**
- Produces: `RuntimeRole`, `runtime_role(settings)`, `ExecutionPolicy.allowed(operation)`, `RuntimeRoleMiddleware`.
- Consumes: `Settings`.

**Steps:**

- [ ] Write a failing test that `STUDYFORGE_RUNTIME_ROLE=cloud` rejects `POST /api/v1/agent/tasks` with 403 and `code=desktop_required`.
- [ ] Run `pytest tests/test_runtime_roles.py -v` and verify the request is not rejected.
- [ ] Implement the role enum, legacy production mapping, policy, middleware, and runtime status endpoint.
- [ ] Add tests for `development`, `desktop-local`, and Cloud-safe metadata routes.
- [ ] Run the role tests and then the full suite.
- [ ] Commit with `feat: enforce runtime execution boundaries`.

### Task 2: Unified Safe StorageService

**Files:**
- Create: `app/storage/__init__.py`
- Create: `app/storage/service.py`
- Create: `app/storage/migrations.py`
- Create: `app/api/routes_storage.py`
- Create: `tests/test_storage_service.py`
- Modify: `app/config.py`
- Modify: `app/deps.py`
- Modify: `app/main.py`

**Interfaces:**
- Produces: `StorageService(settings)`, `store()`, `read()`, `delete()`, `move()`, `copy()`, `stat()`, `sha256()`, `mime_type()`, `restore()`, `integrity()`, `quota()`.
- Produces: `StorageMigration.plan()`, `StorageMigration.apply()`, `StorageMigration.rollback()`.
- Consumes: `Settings.data_dir`, runtime role.

**Steps:**

- [ ] Write failing tests for traversal/symlink rejection, owner isolation, MIME/hash, trash/restore, quota, Cloud attachment rejection, and migration rollback.
- [ ] Run the new tests and verify the StorageService is missing.
- [ ] Implement the service with server-generated relative paths and staging directories.
- [ ] Add a compatibility layer that keeps existing Agent, Science, Library, and Learning paths readable.
- [ ] Expose status/migration APIs available only on Desktop/development.
- [ ] Run storage tests and the full suite.
- [ ] Commit with `feat: add unified storage boundary`.

### Task 3: Structured Sync Outbox and Conflict Detection

**Files:**
- Create: `app/sync/__init__.py`
- Create: `app/sync/store.py`
- Create: `app/sync/service.py`
- Create: `app/api/routes_sync.py`
- Create: `tests/test_sync_service.py`
- Modify: `app/deps.py`
- Modify: `app/main.py`

**Interfaces:**
- Produces: `SyncStore(path)`, `SyncService(settings, store, device_id)`.
- Produces: `enqueue()`, `pending()`, `push()`, `apply_remote()`, `pull_cursor()`.
- Consumes: authenticated owner ID and structured payload only.

**Steps:**

- [ ] Write failing tests for idempotent duplicate push, revision increments, stale remote rejection, conflict reporting, deletion markers, and forbidden file fields.
- [ ] Run the tests and verify the sync service is missing.
- [ ] Implement SQLite tables for sync records/outbox/conflicts and validation of allowed payload classes.
- [ ] Add APIs for status, push, pull, and resolving/reporting conflicts.
- [ ] Run sync tests and the full suite.
- [ ] Commit with `feat: add structured sync protocol`.

### Task 4: Hardened Local Runtime

**Files:**
- Create: `app/desktop/__init__.py`
- Create: `app/desktop/security.py`
- Create: `app/desktop/runtime.py`
- Create: `tests/test_desktop_runtime_security.py`
- Modify: `app/main.py`
- Modify: `app/config.py`

**Interfaces:**
- Produces: `LocalRuntimeSecurityMiddleware`, `RuntimeLaunchConfig`, `run_local_runtime()`.
- Produces: CLI `python -m app.desktop.runtime --port 0 --handshake-file PATH`.
- Consumes: `STUDYFORGE_RUNTIME_TOKEN`, runtime role, loopback host.

**Steps:**

- [ ] Write failing tests for missing/wrong token, hostile Origin, hostile Host, missing CSRF marker, loopback success, and token absence from logs/URLs.
- [ ] Run the tests and verify no middleware exists.
- [ ] Implement security middleware and dynamic-port launcher with atomic handshake file permissions.
- [ ] Ensure Desktop/local mode closes the local runtime cleanly and leaves recoverable stale state.
- [ ] Run security tests and the full suite.
- [ ] Commit with `feat: harden desktop local runtime`.

### Task 5: Tauri 2 Desktop Shell

**Files:**
- Create: `desktop/package.json`
- Create: `desktop/src-tauri/Cargo.toml`
- Create: `desktop/src-tauri/tauri.conf.json`
- Create: `desktop/src-tauri/capabilities/default.json`
- Create: `desktop/src-tauri/src/main.rs`
- Create: `desktop/README.md`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: local runtime handshake JSON.
- Produces: Tauri application window, runtime subprocess lifecycle, folder chooser IPC, runtime status IPC.

**Steps:**

- [ ] Validate Tauri configuration and capability JSON with Node/tests.
- [ ] Install/validate Rust and Tauri tooling; if unavailable, mark build as BLOCKED and continue other tasks.
- [ ] Implement the Rust shell launching the bundled Python runtime on port 0 and passing the token via IPC, never URL/command-line logs.
- [ ] Point the webview at the local runtime or bundled static shell with handshake initialization.
- [ ] Run Rust tests, Tauri build, and inspect the binary.
- [ ] Commit with `feat: add tauri desktop shell`.

### Task 6: Runtime Manager and Release Manifests

**Files:**
- Create: `app/desktop/runtime_manager.py`
- Create: `app/api/routes_desktop.py`
- Create: `tests/test_runtime_manager.py`
- Create: `release/manifest.example.json`
- Create: `scripts/release/build_manifest.py`

**Interfaces:**
- Produces: `RuntimeManager.status()`, `check()`, `download()`, `verify()`, `install()`, `repair()`.
- Produces: release manifest entries with version, platform, architecture, size, URL, SHA256, signature, minimum app version.

**Steps:**

- [ ] Write failing tests for resumable download metadata, checksum mismatch, signature mismatch, atomic install, failed-update rollback, and unsupported platform.
- [ ] Implement manifest validation and local download staging.
- [ ] Implement hash/signature verification with an injectable verifier.
- [ ] Add Desktop-only management APIs and Web manifest download APIs.
- [ ] Run tests and the full suite.
- [ ] Commit with `feat: add runtime and release manager`.

### Task 7: Agent and Science Localization

**Files:**
- Modify: `app/deps.py`
- Modify: `app/api/routes_agent.py`
- Modify: `app/api/routes_science.py`
- Modify: `app/agent/worker.py`
- Modify: `app/science/worker.py`
- Create: `tests/test_local_execution.py`

**Interfaces:**
- Consumes: runtime policy from Task 1.
- Produces: Cloud refusal tests and Desktop local process execution proof.

**Steps:**

- [ ] Write failing API tests showing Cloud accepts an Agent task and Science run today.
- [ ] Apply role guards to Agent task/file/terminal routes and Science import/compute routes.
- [ ] Add Desktop/runtime identity to worker status.
- [ ] Run real local Agent and Science process tests under `desktop-local`.
- [ ] Verify Cloud disk usage/database does not grow from rejected file uploads.
- [ ] Run tests and full suite.
- [ ] Commit with `test: verify cloud and desktop execution split`.

### Task 8: Web Capability Gate and Download Center

**Files:**
- Create: `static/desktop.css`
- Create: `static/desktop.js`
- Create: `tests/browser_web_desktop_boundary.py`
- Modify: `static/index.html`
- Modify: `static/app.js`
- Modify: `static/agent-workspace.js`
- Modify: `static/science.js`
- Modify: `tests/test_static_shell.py`

**Interfaces:**
- Consumes: `/api/v1/runtime/capabilities`, `/api/v1/desktop/releases`.
- Produces: full Web navigation, honest demo states, Desktop-required gates, OS/arch detection, release download/checksum states, and launch guidance.

**Steps:**

- [ ] Write failing static tests for Desktop gate copy, script/style inclusion, and demo labels.
- [ ] Add a Cloud capability API and release manifest endpoint.
- [ ] Implement the shared modal with supported/unsupported/downloading/failed/verified states.
- [ ] Gate Agent and Science interactions without hiding their complete UI.
- [ ] Run Playwright at desktop and laptop viewport sizes; verify no console errors.
- [ ] Run full suite.
- [ ] Commit with `feat: add web desktop capability experience`.

### Task 9: Data Protection, Updates, and Install Experience

**Files:**
- Create: `app/desktop/migrations.py`
- Create: `scripts/desktop/build_windows.ps1`
- Create: `scripts/desktop/installer.nsi`
- Create: `scripts/desktop/verify_install.ps1`
- Create: `tests/test_desktop_data_protection.py`
- Create: `docs/desktop/USER_DATA.md`
- Create: `docs/desktop/UPDATE.md`
- Create: `docs/desktop/TROUBLESHOOTING.md`
- Create: `docs/deployment/WINDOWS_BUILD.md`

**Interfaces:**
- Produces: database migration checkpoint/restore, user-data relocation, uninstall-preserve defaults, update rollback.

**Steps:**

- [ ] Write failing tests for migration rollback, relocation verification/atomic switch, source retention, and uninstall manifest preserving user data.
- [ ] Implement migration and relocation tools using staged copies and hashes.
- [ ] Add Windows build/installer scripts with explicit signed/installer prerequisites.
- [ ] Run Python tests and script syntax/static checks.
- [ ] Run installer tests only if a clean-build environment exists; otherwise mark BLOCKED.
- [ ] Commit with `feat: add desktop data and update lifecycle`.

### Task 10: Full Documentation and Acceptance

**Files:**
- Create: `docs/architecture/FINAL_ARCHITECTURE.md`
- Create: `docs/architecture/LOCAL_RUNTIME.md`
- Create: `docs/architecture/CLOUD_SYNC.md`
- Create: `docs/desktop/INSTALLATION.md`
- Create: `docs/desktop/RUNTIME_MANAGER.md`
- Create: `docs/deployment/CLOUD_DEPLOYMENT.md`
- Create: `docs/deployment/RELEASE_CHECKLIST.md`
- Create: `docs/testing/TEST_REPORT.md`
- Create: `docs/testing/SECURITY_AUDIT.md`
- Create: `docs/testing/ACCEPTANCE_REPORT.md`

**Steps:**

- [ ] Run all unit, API, integration, browser, migration, and security tests.
- [ ] Attempt Docker, Tauri build, Windows packaging, and clean-environment checks.
- [ ] Record exact commands, counts, failures, and blocked prerequisites.
- [ ] Review every spec acceptance item and mark PASS/FAIL/BLOCKED.
- [ ] Run final full suite and inspect screenshots.
- [ ] Commit with `docs: deliver hybrid architecture reports`.

## Self-Review

- Spec coverage: all Phase 0–10 areas map to Tasks 1–10.
- Shared interfaces are defined before consumers: runtime policy precedes execution gating; StorageService precedes migration tools; local security precedes Tauri.
- Tests cover Cloud bypass, path escape, duplicate sync, stale revisions, hostile local requests, update rollback, and demo honesty.
- Environment-only checks remain explicit BLOCKED rather than being inferred from unit tests.
