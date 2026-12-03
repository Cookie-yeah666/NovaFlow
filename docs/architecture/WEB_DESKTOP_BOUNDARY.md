# StudyForge Web/Desktop Boundary

## Capability Matrix

| Module | Cloud Web | Desktop Local | Local Runtime Required | Raw Local Data |
|---|---|---|---|---|
| Account and preferences | Full | Full | No | No |
| Today, courses, tasks, calendar | Full | Full | No | No |
| Practice and exam bank | Full for permitted structured data | Full | No | Images/files remain local |
| Library | Structured catalogue and allowed annotations | Full document processing | Desktop for source attachments | Desktop |
| AI chat | Lightweight cloud chat if configured | Full | Optional | No project files in cloud |
| Coding Agent | Demo and Desktop gate | Full | Yes | Desktop |
| Agent workspaces and terminal | Demo only | Full | Yes | Desktop |
| Snapshots, Diff, rollback | Demo only | Full | Yes | Desktop |
| Science | Demo and permitted synced results | Full compute and files | Yes | Desktop |
| Growth archive | Structured records | Full | No | No |
| Runtime manager | Download guidance | Full local management | Yes | Desktop |
| Updates | Release manifest | Verify, download and install | Yes | Desktop |

## Cloud API Rules

Cloud mode rejects:

- Agent task creation, resume, command execution, file upload/write/delete and workspace archive import.
- Science project dataset/asset import, computation, report generation, and figure generation.
- Library source-file upload.
- Course material file uploads and experiment file analysis that require local bytes.
- Runtime installation commands and local filesystem operations.

Cloud mode may allow:

- Authentication and preferences.
- Structured course/task/exam/growth records.
- Demo catalogue and capability metadata.
- Release manifests and version checks.
- Structured synchronization.

## Desktop API Rules

Desktop mode enables the full API, but only behind the local runtime security middleware. Local requests must have:

- Loopback Host.
- Allowed Origin.
- Valid runtime token header.
- CSRF-safe request marker for mutating browser requests.

## Browser UX

Desktop-required screens remain visible and populated with clearly labelled demonstration data. Activation opens a download/launch guide instead of calling local-execution APIs. The UI never implies demo files are a user's real workspace.
