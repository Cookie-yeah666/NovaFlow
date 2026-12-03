# StudyForge Final Hybrid Architecture

## Runtime Topology

```text
                    Shared native frontend
                 /                        \
       Cloud Web entry                 Tauri Desktop
            |                              |
     Cloud FastAPI role              Tauri IPC + WebView
            |                              |
 accounts / preferences          Desktop-local FastAPI
 structured sync                 127.0.0.1 + random port
 release manifest                       |
                                  Agent / Science workers
                                  local StorageService
                                  snapshots / SQLite / files
```

Both entries use the same FastAPI application and frontend assets. The runtime role controls operations; it is not a cosmetic frontend flag.

## Runtime Roles

| Role | Local files | Agent/Science execution | Raw file API | Structured sync |
|---|---|---|---|---|
| `cloud` | No | Rejected | Rejected | Allowed |
| `desktop-local` | Yes | Yes | Yes behind local security | Allowed |
| `development` | Yes | Yes | Yes | Allowed |

`STUDYFORGE_ENVIRONMENT=production` maps to `cloud` when no explicit role is provided.

## Cloud Control Plane

- Account and session handling.
- Preferences and permitted structured learning data.
- Structured sync records and conflicts.
- Project metadata without project source.
- Release manifests and version checks.
- Health and lightweight demo/catalogue APIs.

Cloud rejects Agent tasks, Agent workspaces and files, terminal execution, Science imports/runs, Library source uploads, course material uploads, experiment file analysis, exam imports/OCR, and other raw-file routes.

## Desktop Local Runtime

- Starts only on a dynamic `127.0.0.1` port.
- Generates a cryptographically random token per process.
- Injects the token into the trusted target page with Tauri initialization script before frontend JavaScript runs.
- Requires the token header on API calls.
- Requires a CSRF marker on mutating requests.
- Validates loopback Host and same-runtime/Tauri Origin.
- Closes the Python process when the desktop app exits.

## Execution

Agent and Science retain the existing service boundaries:

- `app.agent.worker` handles durable Agent task leases.
- `app.science.worker` handles registered Science jobs.
- Science methods run in killable child processes with timeout, cancellation and Windows Job Object limits.
- Agent terminal commands retain approval, workspace path protection, snapshots and rollback.

## Storage

`StorageService` provides namespace roots, owner isolation, path validation, SHA256, MIME detection, quota checks, trash/restore and integrity checks. Existing module paths remain readable. Database-backed catalogues remain separate SQLite stores.

Project files, datasets, source attachments, snapshots and Diffs remain local. Cloud receives only validated structured payloads.

## Security Boundaries

- Cloud execution refusal is enforced in backend middleware.
- Desktop local API requests require runtime secret and security headers.
- Storage paths reject absolute input, traversal and symlink escape.
- Sync rejects file fields, bytes, archives, snapshots and absolute paths.
- API keys use AES-256-GCM keyrings on all platforms; legacy Windows DPAPI ciphertext remains readable.
- Runtime/Desktop artifacts require SHA256 and Ed25519 manifest signatures.

## Deployment Versions

Four versions remain independent:

1. Desktop shell version.
2. StudyForge Runtime version.
3. User project dependency version.
4. Database Schema version.
