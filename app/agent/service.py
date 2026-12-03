from __future__ import annotations

import base64
import binascii
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from app.agent.mcp import McpManager
from app.agent.model import AgentModelGateway
from app.agent.permissions import PermissionManager
from app.agent.runtime import AgentRuntime, default_plan
from app.agent.skills import SkillRegistry
from app.agent.snapshots import WorkspaceSnapshotService
from app.agent.store import AgentStore
from app.agent.terminal import TerminalService
from app.agent.tools import ToolRegistry
from app.agent.workspace import WorkspaceError, WorkspaceService


class AgentService:
    def __init__(
        self,
        *,
        settings: Any,
        store: AgentStore,
        workspace: WorkspaceService,
        terminal: TerminalService,
        permissions: PermissionManager,
        tools: ToolRegistry,
        model: AgentModelGateway,
        mcp: McpManager,
        skills: SkillRegistry,
        snapshots: WorkspaceSnapshotService,
        runtime: AgentRuntime,
        learning_store: Any,
    ) -> None:
        self.settings = settings
        self.store = store
        self.workspace = workspace
        self.terminal = terminal
        self.permissions = permissions
        self.tools = tools
        self.model = model
        self.mcp = mcp
        self.skills = skills
        self.snapshots = snapshots
        self.runtime = runtime
        self.learning_store = learning_store

    @property
    def queue_mode(self) -> bool:
        return self.settings.agent_worker_mode == "queue"

    @staticmethod
    def public_workspace(item: dict[str, Any]) -> dict[str, Any]:
        value = {key: item[key] for key in item if key != "root_path"}
        value["favorite"] = bool(value.get("favorite"))
        return value

    def create_workspace(
        self,
        owner_id: str,
        *,
        name: str,
        permission: str = "approval",
    ) -> dict[str, Any]:
        workspace_id, root_path, path = self.workspace.create_storage(owner_id)
        try:
            item = self.store.create_workspace(
                owner_id,
                workspace_id=workspace_id,
                name=name,
                root_path=root_path,
                permission=permission,
            )
            return self.public_workspace(item)
        except Exception:
            if path.exists():
                path.rmdir()
            raise

    def list_workspaces(self, owner_id: str, include_archived: bool = False) -> list[dict[str, Any]]:
        return [
            self.public_workspace(item)
            for item in self.store.list_workspaces(owner_id, include_archived=include_archived)
        ]

    def get_workspace(self, owner_id: str, workspace_id: str) -> dict[str, Any]:
        item = self.store.get_workspace(workspace_id, owner_id)
        if item is None:
            raise LookupError("工作区不存在")
        return item

    def update_workspace(
        self,
        owner_id: str,
        workspace_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        item = self.store.update_workspace(workspace_id, owner_id, updates)
        if item is None:
            raise LookupError("工作区不存在")
        return self.public_workspace(item)

    def delete_workspace(self, owner_id: str, workspace_id: str) -> bool:
        item = self.store.get_workspace(workspace_id, owner_id)
        if item is None:
            return False
        self.workspace.remove_storage(item["root_path"], owner_id)
        return self.store.delete_workspace(workspace_id, owner_id)

    def upload_files(self, owner_id: str, workspace_id: str, files: list[dict[str, str]]) -> dict[str, Any]:
        item = self.get_workspace(owner_id, workspace_id)
        return self.workspace.upload_files(item["root_path"], files)

    def upload_zip(
        self,
        owner_id: str,
        workspace_id: str,
        *,
        filename: str,
        content_base64: str,
    ) -> dict[str, Any]:
        item = self.get_workspace(owner_id, workspace_id)
        if not filename.lower().endswith(".zip"):
            raise WorkspaceError("只接受 ZIP 项目压缩包")
        try:
            data = base64.b64decode(content_base64, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise WorkspaceError("ZIP 内容不是合法 base64") from exc
        return self.workspace.extract_zip(item["root_path"], data)

    def tree(self, owner_id: str, workspace_id: str) -> dict[str, Any]:
        item = self.get_workspace(owner_id, workspace_id)
        return {
            "workspace": self.public_workspace(item),
            "items": self.workspace.tree(item["root_path"]),
        }

    def read_file(self, owner_id: str, workspace_id: str, path: str) -> dict[str, Any]:
        item = self.get_workspace(owner_id, workspace_id)
        return self.workspace.read_text(item["root_path"], path)

    def write_file(
        self,
        owner_id: str,
        workspace_id: str,
        *,
        path: str,
        content: str,
    ) -> dict[str, Any]:
        item = self.get_workspace(owner_id, workspace_id)
        if item["permission"] == "project":
            raise WorkspaceError("当前工作区为只读模式")
        before = ""
        info = self.workspace.get_file_info(item["root_path"], path)
        if info.get("exists"):
            if info.get("kind") != "file":
                raise WorkspaceError("目标不是文件")
            before = self.workspace.read_text(item["root_path"], path)["content"]
        result = self.workspace.write_text(item["root_path"], path, content)
        diff = self.workspace.diff(path, before, content)
        change = self.store.record_change(
            owner_id,
            workspace_id,
            task_id=None,
            path=path,
            before_text=before,
            after_text=content,
            diff=diff,
        )
        self.store.update_workspace(workspace_id, owner_id, {})
        return {**result, "diff": diff, "change_id": change["id"]}

    def delete_file(self, owner_id: str, workspace_id: str, path: str) -> dict[str, Any]:
        item = self.get_workspace(owner_id, workspace_id)
        if item["permission"] == "project":
            raise WorkspaceError("当前工作区为只读模式")
        before = self.workspace.read_text(item["root_path"], path)["content"]
        result = self.workspace.delete_path(item["root_path"], path)
        diff = self.workspace.diff(path, before, "")
        change = self.store.record_change(
            owner_id,
            workspace_id,
            task_id=None,
            path=path,
            before_text=before,
            after_text="",
            diff=diff,
        )
        return {**result, "change_id": change["id"], "action": "delete"}

    def changes(self, owner_id: str, workspace_id: str) -> list[dict[str, Any]]:
        self.get_workspace(owner_id, workspace_id)
        return self.store.list_changes(owner_id, workspace_id)

    def rollback_change(self, owner_id: str, change_id: str) -> dict[str, Any]:
        change = self.store.get_change(change_id, owner_id)
        if change is None:
            raise LookupError("修改记录不存在")
        item = self.get_workspace(owner_id, change["workspace_id"])
        if change.get("source") == "terminal" and change.get("before_artifact"):
            payload = {
                "change_type": change.get("change_type") or "modified",
                "path": change["path"],
                "before_path": change.get("before_path") or change["path"],
                "before": (
                    {
                        "sha256": change.get("before_hash") or "",
                        "artifact": change["before_artifact"],
                        "text": bool(change.get("before_text")),
                    }
                    if change.get("before_artifact")
                    else None
                ),
                "after": (
                    {
                        "sha256": change.get("after_hash") or "",
                        "artifact": change.get("after_artifact"),
                        "text": bool(change.get("after_text")),
                    }
                    if change.get("after_artifact")
                    else None
                ),
            }
            result = self.snapshots.restore_change(
                workspace_root=item["root_path"],
                change=payload,
            )
            self.store.mark_change_rolled_back(change_id, owner_id)
            return result
        action = "delete" if not change["before_text"] and change["after_text"] else "write"
        result = self.workspace.restore_change(
            item["root_path"],
            relative_path=change["path"],
            before_text=change["before_text"],
            after_text=change["after_text"],
            action=action,
        )
        self.store.mark_change_rolled_back(change_id, owner_id)
        return result

    def accept_change(self, owner_id: str, change_id: str) -> dict[str, Any]:
        change = self.store.mark_change_accepted(change_id, owner_id)
        if change is None:
            raise LookupError("修改记录不存在")
        return change

    def rollback_task(self, owner_id: str, task_id: str) -> dict[str, Any]:
        if self.store.get_task(task_id, owner_id) is None:
            raise LookupError("任务不存在")
        changes = self.store.list_task_changes(task_id, owner_id)
        restored = []
        conflicts = []
        for change in changes:
            if change["status"] == "rolled_back":
                continue
            try:
                self.rollback_change(owner_id, change["id"])
                restored.append(change["path"])
            except (LookupError, WorkspaceError, ValueError) as exc:
                conflicts.append({"path": change["path"], "message": str(exc)})
        return {"restored": restored, "conflicts": conflicts}

    def terminal_history(self, owner_id: str, workspace_id: str) -> list[dict[str, Any]]:
        self.get_workspace(owner_id, workspace_id)
        return self.store.list_terminal(owner_id, workspace_id)

    def background_processes(self, owner_id: str, workspace_id: str) -> list[dict[str, Any]]:
        self.get_workspace(owner_id, workspace_id)
        return self.terminal.list_background(owner_id, workspace_id=workspace_id)

    def stop_background(self, owner_id: str, background_id: str) -> dict[str, Any]:
        record = next(
            (
                item
                for item in self.terminal.list_background(owner_id)
                if item["backgroundId"] == background_id
            ),
            None,
        )
        if record is None:
            raise LookupError("后台进程不存在")
        return self.terminal.stop_background(
            background_id,
            task_id=record["taskId"],
            owner_id=owner_id,
        )

    def run_terminal(
        self,
        owner_id: str,
        workspace_id: str,
        *,
        command: str,
        cwd: str,
        timeout_ms: int | None,
    ) -> dict[str, Any]:
        item = self.get_workspace(owner_id, workspace_id)
        read_only_git = bool(
            re.match(r"^\s*git\s+(?:status|diff|log|show)\b", command, re.IGNORECASE)
        )
        if item["permission"] == "project" and not read_only_git:
            raise WorkspaceError("当前工作区为只读模式")
        decision = self.permissions.inspect_command(command)
        if not decision.allowed:
            raise WorkspaceError(decision.reason)
        if decision.requires_approval:
            raise WorkspaceError("高风险终端命令必须由 Agent 审批流程执行")
        task_id = f"manual_{uuid.uuid4().hex[:12]}"
        result = self.terminal.run(
            task_id=task_id,
            root_path=item["root_path"],
            command=command,
            cwd=cwd,
            timeout_ms=timeout_ms,
        )
        self.store.record_terminal(
            owner_id,
            workspace_id,
            task_id=None,
            command=result["command"],
            cwd=result["cwd"],
            stdout=result["stdout"],
            stderr=result["stderr"],
            exit_code=result["exitCode"],
            duration_ms=result["durationMs"],
        )
        return result

    def git_status(self, owner_id: str, workspace_id: str) -> dict[str, Any]:
        item = self.get_workspace(owner_id, workspace_id)
        root = self.workspace.resolve(item["root_path"], "")
        if not (root / ".git").exists():
            return {"repository": False, "stdout": "", "stderr": "", "exitCode": None}
        task_id = f"manual_git_{uuid.uuid4().hex[:10]}"
        result = self.terminal.run(
            task_id=task_id,
            root_path=item["root_path"],
            command="git status --short --branch",
            cwd="",
            timeout_ms=10000,
        )
        return {"repository": True, **result}

    def create_task(
        self,
        owner_id: str,
        *,
        conversation_id: str,
        workspace_id: str | None,
        message: str,
        title: str = "",
    ) -> dict[str, Any]:
        prompt = message.strip()
        if not prompt:
            raise ValueError("请输入任务")
        if self.model.credentials(owner_id) is None:
            raise ValueError("请先在模型设置中配置并测试可用模型")
        conversation = (
            self.learning_store.get_ai_conversation(conversation_id, owner_id)
            if conversation_id
            else None
        )
        if conversation_id and conversation is None:
            raise LookupError("对话不存在")
        workspace = self.get_workspace(owner_id, workspace_id) if workspace_id else None
        if conversation is None:
            conversation = self.learning_store.create_ai_conversation(
                owner_id,
                title=(title.strip() or prompt[:36]),
            )
        self.learning_store.append_ai_message(
            conversation["id"],
            owner_id,
            "user",
            prompt,
        )
        plan = default_plan()
        task = self.store.create_task(
            owner_id,
            conversation_id=conversation["id"],
            workspace_id=workspace["id"] if workspace else None,
            title=title or prompt[:72],
            prompt=prompt,
            plan=plan,
        )
        self.store.add_event(
            task["id"],
            owner_id,
            "task.created",
            {
                "conversationId": conversation["id"],
                "workspaceId": workspace["id"] if workspace else "",
                "prompt": prompt,
            },
        )
        self.store.add_event(
            task["id"],
            owner_id,
            "plan.updated",
            {"summary": "任务执行计划", "steps": plan},
        )
        if not self.queue_mode:
            self.runtime.start(task["id"], owner_id)
        return {
            "task": self.store.get_task(task["id"], owner_id),
            "conversation": self.learning_store.get_ai_conversation(
                conversation["id"],
                owner_id,
            ),
        }

    def resume_task(self, owner_id: str, task_id: str) -> dict[str, Any]:
        task = self.store.get_task(task_id, owner_id)
        if task is None:
            raise LookupError("任务不存在")
        if task["status"] not in {"interrupted", "paused", "queued", "waiting_approval"}:
            raise ValueError("当前任务状态不可恢复")
        state = task.get("state") or {}
        if state.get("pending_approval"):
            raise ValueError("请先处理待审批操作")
        self.store.update_task(
            task_id,
            owner_id,
            status="queued",
            error="",
            worker_id="",
            lease_expires_at=None,
            heartbeat_at=None,
            cancel_requested=False,
        )
        if not self.queue_mode:
            self.runtime.start(task_id, owner_id)
        return self.store.get_task(task_id, owner_id) or task

    def pause_task(self, owner_id: str, task_id: str) -> dict[str, Any]:
        task = self.store.get_task(task_id, owner_id)
        if task is None:
            raise LookupError("任务不存在")
        if self.queue_mode:
            self.store.update_task(
                task_id,
                owner_id,
                status="paused",
                cancel_requested=True,
            )
            self.store.add_event(
                task_id,
                owner_id,
                "task.paused",
                {"message": "用户暂停了任务，可稍后继续"},
            )
        elif not self.runtime.pause(task_id, owner_id):
            raise LookupError("任务不存在")
        task = self.store.get_task(task_id, owner_id)
        if task is None:
            raise LookupError("任务不存在")
        return task

    def cancel_task(self, owner_id: str, task_id: str) -> dict[str, Any]:
        task = self.store.get_task(task_id, owner_id)
        if task is None:
            raise LookupError("任务不存在")
        if self.queue_mode:
            self.store.update_task(
                task_id,
                owner_id,
                status="cancelled",
                cancel_requested=True,
                finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
            self.store.add_event(
                task_id,
                owner_id,
                "task.cancelled",
                {"message": "用户已停止任务"},
            )
        elif not self.runtime.cancel(task_id, owner_id):
            raise LookupError("任务不存在")
        return self.store.get_task(task_id, owner_id) or task

    def decide_approval(
        self,
        owner_id: str,
        approval_id: str,
        *,
        decision: str,
    ) -> dict[str, Any]:
        approval = self.store.get_approval(approval_id, owner_id)
        if approval is None:
            raise LookupError("审批记录不存在")
        if approval["status"] != "pending":
            raise ValueError("该审批已经处理")
        updated = self.store.decide_approval(approval_id, owner_id, decision=decision)
        if self.queue_mode:
            self.store.update_task(
                approval["task_id"],
                owner_id,
                status="queued",
                cancel_requested=False,
                worker_id="",
                lease_expires_at=None,
                heartbeat_at=None,
            )
        else:
            self.runtime.resume_after_approval(
                approval["task_id"],
                owner_id,
                approval_id,
            )
        return updated or approval

    def list_conversations(self, owner_id: str, query: str = "") -> list[dict[str, Any]]:
        items = self.learning_store.list_ai_conversations(owner_id)
        needle = query.strip().lower()
        if needle:
            items = [
                item
                for item in items
                if needle in str(item.get("title") or "").lower()
                or needle in str(item.get("preview") or "").lower()
            ]
        tasks = self.store.list_tasks(owner_id, limit=300)
        by_conversation: dict[str, dict[str, Any]] = {}
        for task in tasks:
            current = by_conversation.get(task["conversation_id"])
            if current is None or task["updated_at"] > current["updated_at"]:
                by_conversation[task["conversation_id"]] = task
        for item in items:
            item["latest_task"] = by_conversation.get(item["id"])
        return items

    def status(self, owner_id: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        workers = self.store.list_workers()
        for worker in workers:
            try:
                heartbeat = datetime.fromisoformat(worker["last_heartbeat"])
                alive = (
                    worker["status"] == "running"
                    and (now - heartbeat).total_seconds()
                    <= self.settings.agent_worker_lease_seconds * 2
                )
                worker["alive"] = alive
                if worker["status"] == "running" and not alive:
                    worker["status"] = "stale"
            except (TypeError, ValueError):
                worker["alive"] = False
        return {
            "modelReady": self.model.credentials(owner_id) is not None,
            "executionMode": self.terminal.execution_mode,
            "dockerAvailable": self.terminal.docker_available,
            "dockerConfigured": bool(self.terminal.docker_image),
            "workerMode": self.settings.agent_worker_mode,
            "workers": workers,
            "queue": self.store.queue_stats(),
            "activeCommands": self.terminal.active_task_ids(),
            "limits": {
                "iterations": self.settings.agent_max_iterations,
                "toolCalls": self.settings.agent_max_tool_calls,
                "taskSeconds": self.settings.agent_max_task_seconds,
            },
        }
