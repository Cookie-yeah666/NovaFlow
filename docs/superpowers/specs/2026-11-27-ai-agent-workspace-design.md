# StudyForge Web Agent Workspace Design

## Intent

Upgrade the existing AI chat into a real, account-bound Agent workspace. The
Agent must operate on server-managed project workspaces through validated tools,
while preserving every existing StudyForge page, login flow, model profile and
learning workflow.

## Goals

- Create and manage isolated user workspaces with uploaded files and ZIPs.
- Read, search, create, patch, delete and preview workspace files.
- Run real commands and tests inside a workspace with timeouts and cancellation.
- Run a model-driven multi-step Agent loop with visible plans and tool events.
- Persist conversations, tasks, tool calls, approvals, events and file changes.
- Stream progress through SSE and replay missed events after reconnecting.
- Require backend approval for destructive or high-risk actions.
- Connect learning-library search and learning-task creation through existing APIs.
- Provide a desktop-class three-pane UI plus terminal and Diff panels.

## Non-goals

- Replacing FastAPI, the existing authentication system or the learning modules.
- Giving the model direct filesystem, database or API-key access.
- Pretending that local browser handles are server sandboxes.
- Using Docker as a hard runtime dependency when the host does not provide it.

## Runtime Architecture

```text
Browser workspace
  | REST + SSE
FastAPI Agent routes
  | auth owner + task/session service
Agent runtime
  | JSON action protocol
Tool registry -> permission manager -> workspace/terminal/learning tools
  |
SQLite: tasks, events, tool calls, approvals, file changes, MCP, skills
  |
Per-owner workspace directories
```

The existing `learning_ai_conversations` and `learning_ai_messages` tables remain
the source of chat history. A dedicated `agent.db` stores execution state so
Agent concerns do not destabilize the learning schema.

## Workspace Boundary

Each workspace belongs to one authenticated owner and maps to:

```text
studyforge_data/agent_workspaces/<safe-owner>/<workspace-id>/
```

Every path is normalized and resolved under that root. Absolute paths, `..`,
symlinks, sensitive filenames, oversized files and ZIP traversal are rejected.
Project and Agent processes receive no model API key.

## Tools

The initial registry contains:

- `list_files`
- `get_file_info`
- `read_file`
- `search_code`
- `write_file`
- `apply_patch`
- `delete_file`
- `run_command`
- `update_plan`
- `search_library`
- `create_learning_tasks`
- `load_skill`

Every tool declares a JSON schema, permission class, timeout and handler. The
Agent cannot call an unregistered tool.

## Permissions

- `project`: inspect only.
- `approval`: writes and commands require a persisted approval.
- `full`: safe writes and commands run automatically; destructive actions still
  require approval.

High-risk operations include deletion, Git history changes, package/system
installation, external network commands and attempts to leave the workspace.
Approval decisions are validated by task and owner in the backend.

## Agent Loop

The model receives a strict system protocol and must return one JSON action at a
time. The runtime validates and executes the tool, persists its real result, then
continues the model loop. Terminal text, test results and file changes are never
invented by the model. Limits cover iterations, tools, runtime and repeated
repairs. Cancelling a task terminates its active subprocess.

## SSE Contract

Events are persisted with a monotonically increasing sequence. Each event has
`eventId`, `taskId`, `sessionId`, `timestamp`, `eventType` and `payload`.
`GET /tasks/{id}/events?after=<id>` first replays stored events, then polls for
new events until the task reaches a terminal state.

## Frontend

The AI page becomes a three-pane workspace:

- left: new task, search, conversations, workspaces, archived items;
- center: messages, plan, tool cards, approvals and composer;
- right: file tree, file preview/editor, changes and project status;
- bottom drawer: terminal, command history, tests and Agent event log.

Panels are resizable, collapsible and responsive. Light and dark themes share
the existing StudyForge teal/paper visual language. Existing chat history and
model configuration remain reachable.

## Failure Handling

- Missing model: show a setup state instead of fake output.
- Missing workspace: allow ordinary chat or workspace creation.
- Model protocol error: record the real error and keep the task recoverable.
- Auth or ownership mismatch: return 404.
- Command timeout: terminate the process and persist `failed`.
- SSE disconnect: reconnect from the last event sequence.

## Verification

- Unit tests: path sandbox, tools, patch/diff, permissions and action parsing.
- Integration: workspace upload, real file write, command execution, event replay,
  approval and rollback.
- Security: traversal, cross-user access, dangerous commands and key isolation.
- Playwright: create workspace, upload project, ask Agent to inspect/fix/test,
  inspect tool cards, file tree, Diff and terminal, cancel and reload.
