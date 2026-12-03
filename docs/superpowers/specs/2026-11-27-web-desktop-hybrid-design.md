# StudyForge Web + Desktop Hybrid Design

**Status:** Approved by the user's implementation brief and explicit request to continue without stopping.

## Intent

Turn the existing StudyForge FastAPI and static-frontend application into one product with two entry points:

- StudyForge Web is the complete product showcase, account entry, and light cloud workspace.
- StudyForge Desktop is the complete local product and runs Agent, Science, terminal, file, and heavy-compute features on the user's computer.

The same static frontend and the same business modules should be reused. The backend must enforce the boundary rather than relying on hidden UI controls.

## Goals

- Introduce explicit `cloud`, `desktop-local`, and `development` runtime roles.
- Reject Agent execution, Science computation, and raw-file storage in Cloud mode.
- Provide a local-only secure runtime for Desktop with dynamic port, random token, host/origin validation, CSRF checks, and DNS-rebinding protection.
- Add a shared storage boundary with path isolation, hashing, MIME detection, trash/restore, integrity checks, quota, and migration compatibility.
- Add a structured-data outbox with revision, idempotency, device/project identity, conflict detection, retry, and deletion markers.
- Keep project files, datasets, snapshots, diffs, and local databases out of cloud storage.
- Preserve all current learning, library, exam, growth, Agent, and Science features.
- Make the Web UI honest about Desktop-required features and provide an in-product download center.
- Package the same frontend and FastAPI runtime through a Tauri 2 desktop shell.
- Protect updates, runtime changes, migrations, uninstall, and data relocation with verification and recovery.
- Produce executable tests plus accurate reports for completed and blocked acceptance items.

## Non-goals

- Rewriting the frontend in React, Vue, or another framework.
- Replacing the current SQLite stores with PostgreSQL or introducing MinIO.
- Uploading local project files or experiment data to the cloud.
- Running user commands or large compute jobs on the cloud server.
- Claiming clean-machine Windows installation, signing, or release publication without an actual environment to verify it.

## Chosen Approach

Use a shared service-oriented architecture:

```text
Shared static frontend
        |
        +-- Cloud API: account + structured business data + release manifest
        |
        +-- Desktop local API: all cloud-like business APIs + local execution/storage
                |
                +-- Agent / Science workers
                +-- unified storage and snapshots
                +-- runtime manager and migration tools
```

All API processes use the same FastAPI application. A runtime role policy determines execution and persistence capabilities. Desktop starts that application on `127.0.0.1` with a dynamic port and random runtime token. Tauri passes connection details through IPC/local storage, never through a URL token.

## Rejected Alternatives

### Cloud executes all work

This contradicts the fixed `hybrid`/`enhanced`/`none` decisions and would overload the 2-core, 2 GB cloud target.

### Separate Web and Desktop frontends

This duplicates the product and makes every existing module drift into two implementations. The spec explicitly requires maximum reuse.

### Desktop wrapping only a remote website

This would not provide real local files, terminal, Agent, Science, or offline-capable data. It is not a complete Desktop product.

## Runtime Roles

- `development`: compatibility mode for the current tests and local development. Existing local execution remains available.
- `desktop-local`: local files and execution enabled, but accessed only through the hardened local runtime.
- `cloud`: no Agent task execution, no Science compute/import, no raw-file persistence, no local filesystem access. Structured data and release metadata remain available.

The legacy `STUDYFORGE_ENVIRONMENT=production` setting remains accepted. Unless an explicit runtime role is supplied, production maps to `cloud`.

## Data Boundary

### Cloud

Allowed: account identity, preferences, courses, tasks, learning progress, exam metadata and permitted question content, growth records, project metadata, device records, release manifests, sync revisions.

Forbidden: project source trees, archives, Agent workspaces, snapshots, Diffs, raw datasets, Science assets, library source attachments, local paths, local SQLite files, runtime bundles, logs containing code or file content.

### Desktop Local

All cloud-allowed structured data plus project files, workspaces, raw datasets, attachments, snapshots, runtime environments, and local logs.

## Storage Design

The `StorageService` owns these local namespaces:

```text
UserData/
  databases/
  projects/
  agent/workspaces/
  agent/snapshots/
  science/
  library/
  trash/
  metadata/
  temp/
  runtime/
```

Existing `studyforge_data` locations remain readable. New services can use the namespace API without moving current data. A migration tool inventories files, hashes them, copies into a staging directory, verifies, performs an atomic switch where possible, and retains the old location until explicit cleanup.

Cloud writes through this service are rejected for attachment/file namespaces. Structured metadata continues to use existing SQLite Stores.

## Sync Design

Each syncable mutation has:

```text
user_id, device_id, project_id, entity_type, entity_id,
revision, idempotency_key, updated_at, deleted_at, payload
```

The desktop database writes the business record and an outbox item in one local transaction. Push operations are idempotent. Pull operations compare revisions; equal revisions are no-ops, older remote revisions are rejected, and concurrent divergent edits return a conflict instead of overwriting.

The sync payload validator rejects file content, local absolute paths, archives, snapshots, and raw database fields.

## Desktop Security

- Bind only to `127.0.0.1`.
- Select a free port at startup.
- Generate at least 256 bits of random token.
- Require `X-StudyForge-Runtime-Token` on API requests.
- Validate Host against loopback names.
- Validate Origin against Tauri and the selected local origin.
- Require an explicit browser-request header and same-site session behavior for CSRF protection.
- Reject wildcard CORS.
- Never place the token in a query string or normal log.
- Shut down local services on application exit and recover stale state on the next start.

## Web Product Experience

The existing navigation remains complete. Capabilities that require local execution render normal, polished demo states with an explicit “需要 StudyForge Desktop” label. Activation opens the download center with OS/architecture detection, release manifest, checksum, security notes, and launch/download actions.

Demo records are labelled and cannot be submitted to local Agent or Science endpoints in Cloud mode.

## Verification Strategy

- Unit tests for runtime policies, storage safety, sync conflict/idempotency, local-runtime security, update validation, and migration recovery.
- API tests proving Cloud rejects execution and raw files.
- Process tests proving Desktop Agent and Science execution are local.
- Browser tests for Web capability boundaries and download-center states.
- Tauri build and install tests only when Rust and the Windows packaging toolchain are available.
- Reports clearly separate `PASS`, `FAIL`, and `BLOCKED`.

## Acceptance

The work is complete only when required capabilities are implemented and the actual test environment supports the claimed verification. Environment-dependent claims such as signed installers or a clean Windows machine must remain blocked until performed.
