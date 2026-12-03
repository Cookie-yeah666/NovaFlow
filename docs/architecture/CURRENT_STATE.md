# StudyForge Current State

Audit date: 2026-11-27

## Repository

- Project: `D:\Qoder\studyforge`
- Branch: `codex/studyforge-learning-fusion`
- Baseline commit: `22ff6b4`
- Baseline test result: `164 passed`, 3 warnings, 108.30 seconds
- Working tree contains uncommitted science, growth, learning, and UI work. These changes belong to parallel development and must not be reverted or broadly staged.

## Current Technology

- Backend: Python, FastAPI, SQLite
- Frontend: native HTML, CSS, JavaScript
- AI: OpenAI-compatible model profiles
- Agent: persistent SQLite queue, task leases, independent Worker, SSE, snapshots, rollback
- Science: registered methods, persistent queue, child-process runner, cancellation and Windows Job Object limits
- Storage: one `studyforge_data` root with module-specific files and multiple SQLite databases

## Existing Business Areas

- Accounts and experience preferences
- Today dashboard, tasks, focus sessions
- Courses, calendar, exams, assignments
- Practice questions, review queue, exam bank, imports and OCR
- Library documents, page extraction and annotations
- AI conversations and local model profiles
- Growth archive, achievements, goals, portfolio and reports
- Science projects, datasets, analysis runs, figures and reports
- Full Coding Agent workspace

## Existing Execution Infrastructure

### Coding Agent

- Tasks, events, tools, approvals, changes and conversations persist in `agent.db`.
- Queue mode uses atomic claims, worker heartbeats and expired-lease recovery.
- `app.agent.worker` can run as a separate process.
- Workspace file access is constrained by `WorkspaceService`.
- Foreground terminal commands create before/after snapshots.
- Task rollback detects later manual edits before restoring files.
- Docker command construction includes resource and capability limits, but actual Docker execution is unavailable on this machine.

### Science

- Dataset and report bytes live below `studyforge_data/science`.
- Jobs use persistent leases and can use an independent Science Worker.
- Registered analysis methods run in a child process.
- Timeout and cancellation terminate the process tree.
- Windows Job Objects enforce process memory and CPU limits where supported.

## Current Gaps

- Runtime behavior is controlled only by `development`/`production`; there is no explicit cloud/desktop-local role.
- Existing routes do not uniformly enforce Cloud “no execution/no raw files” policy.
- File modules have separate path logic rather than a common StorageService.
- No structured outbox/sync service exists.
- No Tauri Desktop shell or hardened local runtime launcher exists.
- No Runtime Manager, release manifest, download center, or update verifier exists.
- API keys currently depend on Windows DPAPI and fail outside Windows.
- There is no database migration recovery tool or user-data relocation flow.

## Environment

- Python application and tests are runnable.
- Node.js 24.18.0 and npm 11.16.0 are available.
- Microsoft Edge WebView2 158 is installed.
- Visual Studio 18 directory exists.
- Rust, Cargo, Docker, and Podman are currently unavailable.
- A Docker sandbox build and a Tauri executable build cannot be claimed until their toolchains are installed and exercised.

## Data State

- `studyforge_data` is the active local data root.
- Historical `studyforge_data_*` directories are retained backups and are excluded from runtime and release packaging.
- `.gitignore` excludes active data, artifacts, logs, and local environment files.

## Compatibility Rule

New architecture work must preserve current module data and API behavior. Existing endpoints remain available in `development` and `desktop-local`. Cloud policy is enforced at the API and storage service boundaries, not only in frontend controls.
