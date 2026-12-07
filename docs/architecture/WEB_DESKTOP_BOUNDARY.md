# StudyForge Web/Desktop Boundary

## Capability Matrix

| Module | Cloud Web | Desktop Local | Local Runtime Required | Raw Local Data |
|---|---|---|---|---|
| Account and preferences | Full | Full | No | No |
| Today, courses, tasks, calendar | Full | Full | No | No |
| Practice and exam bank | Full for permitted structured data | Full | No | Images/files remain local |
| Library | Structured catalogue and allowed annotations | Full document processing | Desktop for source attachments | Desktop |
| AI chat | Lightweight cloud chat if configured | Full | Optional | No project files in cloud |
| Coding Agent | Authorized browser folder plus separate cloud project mode | Full | Browser folder permission or Desktop Runtime | User-selected folder stays local; cloud project stays on server |
| Agent workspaces and terminal | Cloud project workspace; no browser terminal | Full | Desktop for local terminal | Desktop or server workspace |
| Snapshots, Diff, rollback | Browser session edit preview and undo; server project change records | Full | Browser permission or Desktop Runtime | Depends on selected mode |
| Science | Demo and permitted synced results | Full compute and files | Yes | Desktop |
| Growth archive | Structured records | Full | No | No |
| Runtime manager | Download guidance | Full local management | Yes | Desktop |
| Updates | Release manifest | Verify, download and install | Yes | Desktop |

## Cloud API Rules

Cloud mode rejects:

- Science project dataset/asset import, computation, report generation, and figure generation.
- Library source-file upload.
- Course material file uploads and experiment file analysis that require local bytes.
- Runtime installation commands and local filesystem operations.

Cloud mode may allow:

- Account-scoped Agent projects on the server. Their files are not files on the user's computer.
- Browser-only text file operations inside a folder explicitly selected through File System Access API. File contents stay in that browser unless the user separately uploads them.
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

The AI page separates browser-local folders, server-hosted projects, and Desktop Runtime projects by name. A browser-local write requires a folder grant and an explicit diff confirmation. Browser-local mode does not offer a terminal. Science and other Desktop-only screens continue to show labelled demonstrations where applicable.
