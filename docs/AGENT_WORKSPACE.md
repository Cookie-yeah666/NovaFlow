# StudyForge AI Agent Workspace

## What It Does

The AI page is now a server-backed Agent workspace rather than a text-only
chatbot. It can:

- create account-scoped workspaces;
- upload files, folders and ZIP projects;
- read, create, patch, search, download and delete workspace files;
- run registered tools and safe terminal commands in real time;
- start, inspect and stop approved background processes;
- run tests and feed the real exit code and output back into the Agent loop;
- show a persisted plan, tool trace, terminal output and unified Diff;
- pause, stop, resume or roll back tasks;
- require backend approval for writes in approval mode and destructive actions;
- search the StudyForge learning library and create real learning tasks;
- load account Skills and connect HTTP MCP Servers through the same tool
  permission layer.

## Start

```powershell
cd D:\Qoder\studyforge
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100
```

Open `http://127.0.0.1:8100`, log in with the demo account, open **AI 对话**,
configure a tested model, then create a workspace.

## Workspace Flow

1. Click **新项目** in the Agent sidebar.
2. Choose a permission mode:
   - `只读`: inspect only;
   - `写入需审批`: each Agent write or command pauses for approval;
   - `自动执行`: safe writes and commands run automatically.
3. Upload files, a folder, or a ZIP.
4. Select the workspace in the composer and describe the task.
5. Watch the plan and tool cards update from the persisted SSE event stream.
6. Open the bottom drawer for terminal history and live Agent events.
7. Check Git status, running background processes and file changes in the
   right-side **状态** panel.
8. Review the Diff, terminal output and final answer. Pause, stop or roll back
   from the task header.

## Data and Isolation

All Agent runtime state is stored in `studyforge_data/agent.db`. Workspace files
are stored under:

```text
studyforge_data/agent_workspaces/<safe-owner>/<workspace-id>/
```

Every file operation verifies the authenticated owner and resolves the path under
that workspace. Absolute paths, `..`, symlinks, sensitive configuration files,
oversized files and unsafe ZIP entries are rejected.

Model API keys remain in the existing encrypted model-profile store. They are
never returned by Agent APIs or included in terminal environment variables.

## Runtime Safety

The development runtime uses non-shell subprocesses, an executable allowlist,
workspace-only `cwd`, stripped environment variables, timeouts and process
termination on pause/stop. Shell metacharacters, package installation, network
tools, Git history changes and destructive commands require approval.

Production defaults to disabling local command execution because Docker is not
available on the development host. Before exposing terminal tools publicly,
deploy the Agent runtime in an isolated worker/container with:

- a read-only host filesystem except for the workspace volume;
- no Docker socket;
- no server secrets or model API keys;
- CPU, memory, process and network limits;
- a non-root user and per-task container lifecycle.

Workspace upload, file inspection, Diff and ordinary model chat remain usable
without local command execution.

### Docker availability on this host

The current development machine does not have Docker, Podman, or an installed
WSL Linux distribution. Consequently the Docker image could not be built or run
on this host. The application reports:

```json
{
  "executionMode": "local-process",
  "dockerAvailable": false,
  "dockerConfigured": false
}
```

Local process execution is development-only. Production refuses local fallback.
On a Docker-capable host, build the image and set
`STUDYFORGE_AGENT_DOCKER_IMAGE`; the same runtime then reports
`executionMode: "docker"`.

### Docker backend

Build the included sandbox image:

```powershell
docker build -t studyforge-coding-agent:prod deploy/coding-agent
$env:STUDYFORGE_AGENT_DOCKER_IMAGE = "studyforge-coding-agent:prod"
```

When Docker and an image are configured, every command runs with:

- a per-task container name;
- no capabilities and `no-new-privileges`;
- a read-only root filesystem and writable workspace mount;
- CPU, memory and PID limits;
- no network by default;
- a temporary bridge network only for approved dependency installation;
- automatic container removal on cancellation or task exit.

Python dependencies installed by an approved `pip install` go to
`/workspace/.studyforge-deps`, which is added to `PYTHONPATH`. The workspace and
model API key are never mounted into another user's container.

### Edit and verification guards

- An existing file must be read in the same task before `write_file`,
  `apply_patch` or `delete_file` can modify it.
- A failed command blocks a model-proposed final answer.
- The runtime requests concrete repair work for up to
  `STUDYFORGE_AGENT_MAX_REPAIRS` rounds.
- If verification still fails, the task ends as `failed`, not `completed`.
- The completion card is generated from persisted tool calls and
  `agent_file_changes`, not from model prose.

## Persistent Worker

Development defaults to `STUDYFORGE_AGENT_WORKER_MODE=inline`. For production:

```powershell
$env:STUDYFORGE_AGENT_WORKER_MODE = "queue"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100
```

In a second process:

```powershell
$env:STUDYFORGE_AGENT_WORKER_MODE = "queue"
python -m app.agent.worker
```

The Worker claims queued tasks using a SQLite lease. Web restarts do not stop a
Worker-owned task. A crashed Worker's lease expires and the task is requeued.
SSE still reads the persisted `agent_events` sequence and requires no protocol
change.

## Terminal snapshots

Before and after every foreground terminal tool invocation, the runtime creates
an external SHA-256 workspace snapshot. It records:

- added, modified, deleted and likely renamed files;
- text Diff or binary-change markers;
- source tool-call ID and snapshot artifact paths;
- before/after hashes for conflict checks.

Task rollback reverses terminal and file-tool changes together. If a file was
edited manually after the command, rollback refuses to overwrite it and reports
a conflict. Snapshots live outside user workspaces and are pruned according to
`STUDYFORGE_AGENT_SNAPSHOT_RETENTION_DAYS`.

## API Summary

| Capability | Endpoint |
|---|---|
| Runtime status | `GET /api/v1/agent/status` |
| Workspaces | `/api/v1/agent/workspaces` |
| File upload and ZIP | `/workspaces/{id}/files`, `/workspaces/{id}/archive` |
| File tree/read/write/download | `/workspaces/{id}/tree`, `/file`, `/download` |
| Diff/rollback/accept | `/workspaces/{id}/changes`, `/changes/{id}/...` |
| Terminal | `/workspaces/{id}/terminal` |
| Create/list tasks | `/api/v1/agent/tasks` |
| SSE event stream | `/tasks/{id}/events?after=<seq>` |
| Pause/stop/resume/rollback | `/tasks/{id}/pause`, `/cancel`, `/resume`, `/rollback` |
| Approval | `/api/v1/agent/approvals/{id}` |
| MCP | `/api/v1/agent/mcp/servers` |
| Skills | `/api/v1/agent/skills` |

## Verification

```powershell
python -m pytest -q
node --check static/app.js
node --check static/agent-workspace.js
python tests/browser_smoke.py
```

The browser test uses a local OpenAI-compatible model server to drive a real
workspace task. It verifies file reading, patch/write, real `pytest` execution,
terminal output, tool cards, Diff, conversation rename/archive, Skill import and
the dark theme.
