from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any

from app.agent.mcp import McpManager
from app.agent.model import AgentModelGateway
from app.agent.permissions import PermissionManager
from app.agent.store import AgentStore
from app.agent.terminal import TerminalService
from app.agent.tools import ToolRegistry
from app.agent.workspace import WorkspaceError


ACTION_RE = re.compile(r"<agent_action>\s*([\s\S]*?)\s*</agent_action>", re.IGNORECASE)
JSON_FENCE_RE = re.compile(
    r"^\s*```(?:json)?\s*([\s\S]*?)```\s*$",
    re.IGNORECASE,
)


def default_plan() -> list[dict[str, str]]:
    return [
        {"title": "理解任务并检查可用上下文", "status": "pending"},
        {"title": "读取相关文件和依据", "status": "pending"},
        {"title": "执行修改或终端操作", "status": "pending"},
        {"title": "验证结果并总结", "status": "pending"},
    ]


def parse_agent_action(content: str) -> dict[str, Any] | None:
    text = str(content or "").strip()
    match = ACTION_RE.search(text)
    if match:
        text = match.group(1).strip()
    else:
        fence = JSON_FENCE_RE.search(text)
        if fence:
            text = fence.group(1).strip()
    if not text.startswith("{"):
        return None
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict):
        return None
    action_type = str(value.get("type") or value.get("action") or "").strip().lower()
    if action_type in {"final", "answer", "message"}:
        return {"type": "final", "content": str(value.get("content") or value.get("answer") or "")}
    tool_name = str(value.get("tool") or value.get("tool_name") or "").strip()
    if action_type in {"tool", "tool_call", "call"} or tool_name:
        arguments = value.get("arguments") if isinstance(value.get("arguments"), dict) else {}
        if tool_name:
            return {
                "type": "tool_call",
                "tool": tool_name,
                "arguments": arguments,
                "reason": str(value.get("reason") or "")[:300],
            }
    if action_type == "plan":
        return {
            "type": "tool_call",
            "tool": "update_plan",
            "arguments": {
                "summary": str(value.get("summary") or ""),
                "steps": value.get("steps") or [],
            },
        }
    return None


class AgentRuntime:
    def __init__(
        self,
        *,
        settings: Any,
        store: AgentStore,
        tools: ToolRegistry,
        permissions: PermissionManager,
        terminal: TerminalService,
        model: AgentModelGateway,
        mcp: McpManager,
        learning_store: Any,
        skill_catalog: Any,
    ) -> None:
        self.settings = settings
        self.store = store
        self.tools = tools
        self.permissions = permissions
        self.terminal = terminal
        self.model = model
        self.mcp = mcp
        self.learning_store = learning_store
        self.skill_catalog = skill_catalog
        self._threads: dict[str, threading.Thread] = {}
        self._cancelled: set[str] = set()
        self._restart_requested: set[str] = set()
        self._lock = threading.Lock()

    def start(self, task_id: str, owner_id: str) -> bool:
        with self._lock:
            thread = self._threads.get(task_id)
            if thread and thread.is_alive():
                self._restart_requested.add(task_id)
                return True
            self._restart_requested.discard(task_id)
            self._cancelled.discard(task_id)
            thread = threading.Thread(
                target=self._run_worker,
                args=(task_id, owner_id),
                name=f"studyforge-agent-{task_id}",
                daemon=True,
            )
            self._threads[task_id] = thread
            thread.start()
            return True

    def execute_claimed(self, task_id: str, owner_id: str) -> None:
        try:
            self._run(task_id, owner_id)
        except Exception as exc:  # noqa: BLE001
            task = self.store.get_task(task_id, owner_id)
            if task and task["status"] in {"cancelled", "paused"}:
                return
            message = str(exc) or exc.__class__.__name__
            self.store.update_task(
                task_id,
                owner_id,
                status="failed",
                error=message[:2000],
                finished_at=_now(),
            )
            self.store.add_event(
                task_id,
                owner_id,
                "task.failed",
                {"message": message[:2000]},
            )

    def interrupt(self, task_id: str) -> None:
        with self._lock:
            self._cancelled.add(task_id)
        self.terminal.cancel(task_id)

    def clear_interrupt(self, task_id: str) -> None:
        with self._lock:
            self._cancelled.discard(task_id)

    def cancel(self, task_id: str, owner_id: str) -> bool:
        task = self.store.get_task(task_id, owner_id)
        if task is None:
            return False
        with self._lock:
            self._cancelled.add(task_id)
        self.terminal.cancel(task_id)
        if task["status"] not in {"completed", "failed", "cancelled"}:
            self.store.update_task(task_id, owner_id, status="cancelled", finished_at=_now())
            self.store.add_event(
                task_id,
                owner_id,
                "task.cancelled",
                {"message": "用户已停止任务"},
            )
        self._wait_for_worker_exit(task_id)
        return True

    def pause(self, task_id: str, owner_id: str) -> bool:
        task = self.store.get_task(task_id, owner_id)
        if task is None:
            return False
        with self._lock:
            self._cancelled.add(task_id)
        self.terminal.cancel(task_id)
        if task["status"] not in {"completed", "failed", "cancelled"}:
            self.store.update_task(task_id, owner_id, status="paused")
            self.store.add_event(
                task_id,
                owner_id,
                "task.paused",
                {"message": "用户暂停了任务，可稍后继续"},
            )
        self._wait_for_worker_exit(task_id)
        return True

    def _wait_for_worker_exit(self, task_id: str) -> None:
        with self._lock:
            thread = self._threads.get(task_id)
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)

    def resume_after_approval(
        self,
        task_id: str,
        owner_id: str,
        approval_id: str,
    ) -> bool:
        task = self.store.get_task(task_id, owner_id)
        approval = self.store.get_approval(approval_id, owner_id)
        if task is None or approval is None or approval["task_id"] != task_id:
            return False
        if approval["status"] not in {"approved", "denied"}:
            raise ValueError("审批尚未完成")
        self.store.update_task(task_id, owner_id, status="queued")
        return self.start(task_id, owner_id)

    def _run_worker(self, task_id: str, owner_id: str) -> None:
        try:
            self._run(task_id, owner_id)
        except Exception as exc:  # noqa: BLE001
            if task_id in self._cancelled:
                return
            message = str(exc) or exc.__class__.__name__
            self.store.update_task(
                task_id,
                owner_id,
                status="failed",
                error=message[:2000],
                finished_at=_now(),
            )
            self.store.add_event(
                task_id,
                owner_id,
                "task.failed",
                {"message": message[:2000]},
            )
        finally:
            restart = False
            with self._lock:
                self._threads.pop(task_id, None)
                self._cancelled.discard(task_id)
                restart = task_id in self._restart_requested
                self._restart_requested.discard(task_id)
            if restart:
                task = self.store.get_task(task_id, owner_id)
                if task and task["status"] in {"queued", "running"}:
                    self.start(task_id, owner_id)

    def _run(self, task_id: str, owner_id: str) -> None:
        task = self.store.get_task(task_id, owner_id)
        if task is None:
            return
        if task["status"] in {"completed", "cancelled"}:
            return
        workspace = (
            self.store.get_workspace(task["workspace_id"], owner_id)
            if task.get("workspace_id")
            else None
        )
        state = task.get("state") or {}
        if not state.get("messages"):
            state = self._initial_state(task, workspace, owner_id)
        state.setdefault("read_paths", [])
        state.setdefault("verification_failed", False)
        state.setdefault("last_command", "")
        state.setdefault("last_command_success", None)
        state.setdefault("last_command_output", "")
        state.setdefault("repair_attempts", 0)
        state["plan"] = self._advance_plan(state.get("plan") or default_plan(), "start")
        self.store.update_task(task_id, owner_id, status="running", state=state)
        self.store.add_event(
            task_id,
            owner_id,
            "task.running",
            {"message": "Agent 已开始执行", "workspaceId": task.get("workspace_id") or ""},
        )
        self.store.add_event(
            task_id,
            owner_id,
            "plan.updated",
            {"summary": "开始执行", "steps": state["plan"]},
        )
        started_at = time.monotonic()
        identical_calls: dict[str, int] = {}
        while True:
            if task_id in self._cancelled:
                return
            current_task = self.store.get_task(task_id, owner_id)
            if current_task is None or current_task["status"] in {
                "cancelled",
                "paused",
            } or current_task.get("cancel_requested"):
                return
            if time.monotonic() - started_at > self.settings.agent_max_task_seconds:
                raise TimeoutError("任务超过最长执行时间，已停止")
            iteration = int(state.get("iteration") or 0)
            if iteration >= self.settings.agent_max_iterations:
                raise RuntimeError("Agent 达到最大循环次数，请缩小任务范围后继续")

            pending = state.get("pending_action")
            approval = state.get("pending_approval")
            if pending and approval:
                saved_approval = self.store.get_approval(approval["id"], owner_id)
                if saved_approval is None or saved_approval["status"] == "pending":
                    task = self.store.update_task(
                        task_id,
                        owner_id,
                        status="waiting_approval",
                        state=state,
                    )
                    return
                action = pending
                state["pending_action"] = None
                state["pending_approval"] = None
                if saved_approval["status"] == "denied":
                    result = {"denied": True, "message": "用户拒绝执行该操作"}
                    state["messages"].append(
                        {
                            "role": "user",
                            "content": self._tool_result_message(action["tool"], result, False),
                        }
                    )
                    self.store.finish_tool_call(
                        saved_approval["tool_call_id"],
                        owner_id,
                        status="denied",
                        result=result,
                    )
                    self.store.add_event(
                        task_id,
                        owner_id,
                        "tool.denied",
                        {"tool": action["tool"], "message": result["message"]},
                    )
                    self.store.update_task(task_id, owner_id, status="running", state=state)
                    continue
                result = self._execute_tool(
                    action,
                    owner_id=owner_id,
                    workspace=workspace,
                    task_id=task_id,
                    plan=state["plan"],
                    existing_call_id=saved_approval["tool_call_id"],
                )
                state = self._consume_tool_result(state, action, result)
                state["plan"] = self._advance_plan(state.get("plan") or [], action["tool"])
                self.store.update_task(task_id, owner_id=owner_id, state=state, plan=state["plan"])
                continue

            messages = state["messages"]
            response = self.model.complete(
                owner_id,
                messages,
                max_tokens=2600,
                timeout_seconds=120,
            )
            latest_task = self.store.get_task(task_id, owner_id)
            if (
                latest_task is None
                or latest_task["status"] in {"paused", "cancelled"}
                or latest_task.get("cancel_requested")
            ):
                return
            action = parse_agent_action(response)
            if action is None:
                action = {"type": "final", "content": response}
            if action["type"] == "final":
                if state.get("verification_failed"):
                    repair_attempts = int(state.get("repair_attempts") or 0)
                    if repair_attempts < self.settings.agent_max_repairs:
                        state["repair_attempts"] = repair_attempts + 1
                        state["messages"].append(
                            {
                                "role": "user",
                                "content": (
                                    "VERIFICATION_GUARD: 最近一次命令执行失败，不能结束任务。"
                                    "请读取错误输出，定位原因，修改必要文件并重新运行验证命令。"
                                ),
                            }
                        )
                        self.store.update_task(task_id, owner_id, state=state)
                        self.store.add_event(
                            task_id,
                            owner_id,
                            "agent.repair_requested",
                            {
                                "attempt": state["repair_attempts"],
                                "command": state.get("last_command") or "",
                                "output": (state.get("last_command_output") or "")[-4000:],
                            },
                        )
                        continue
                    content = (
                        "任务未完成：达到自动修复上限，最后一次验证命令仍未通过。"
                    )
                    self._finish_with_content(
                        task,
                        owner_id,
                        content,
                        final_status="failed",
                        failure_reason="最后一次验证命令失败，且已达到自动修复上限",
                    )
                    return
                content = str(action.get("content") or "").strip()
                if not content:
                    raise RuntimeError("模型未返回有效回答")
                self._finish_with_content(task, owner_id, content)
                return

            state["iteration"] = iteration + 1
            state["messages"].append({"role": "assistant", "content": response})
            guard_error = self._context_guard(action, workspace, state)
            if guard_error:
                tool_call = self.store.create_tool_call(
                    task_id,
                    owner_id,
                    action["tool"],
                    action.get("arguments") or {},
                    status="failed",
                )
                result = {"error": guard_error, "success": False}
                self.store.finish_tool_call(
                    tool_call["id"],
                    owner_id,
                    status="failed",
                    result=result,
                )
                self.store.add_event(
                    task_id,
                    owner_id,
                    "tool.failed",
                    {
                        "toolCallId": tool_call["id"],
                        "tool": action["tool"],
                        "message": guard_error,
                    },
                )
                state["messages"].append(
                    {
                        "role": "user",
                        "content": self._tool_result_message(
                            action["tool"],
                            result,
                            False,
                        ),
                    }
                )
                self.store.update_task(task_id, owner_id, state=state)
                continue
            signature = json.dumps(
                [action["tool"], action.get("arguments") or {}],
                ensure_ascii=False,
                sort_keys=True,
            )
            identical_calls[signature] = identical_calls.get(signature, 0) + 1
            if identical_calls[signature] > 3:
                raise RuntimeError("Agent 连续重复同一工具调用，已停止以避免死循环")

            decision = self._tool_permission(task, workspace, action)
            tool_call = self.store.create_tool_call(
                task_id,
                owner_id,
                action["tool"],
                action.get("arguments") or {},
                status="waiting_approval" if decision.requires_approval else "running",
            )
            self.store.add_event(
                task_id,
                owner_id,
                "tool.pending",
                {
                    "toolCallId": tool_call["id"],
                    "tool": action["tool"],
                    "arguments": action.get("arguments") or {},
                    "reason": action.get("reason") or "",
                },
            )
            if not decision.allowed:
                result = {
                    "error": decision.reason or "操作被权限策略拒绝",
                    "allowed": False,
                }
                self.store.finish_tool_call(tool_call["id"], owner_id, status="denied", result=result)
                self.store.add_event(
                    task_id,
                    owner_id,
                    "tool.failed",
                    {"toolCallId": tool_call["id"], "tool": action["tool"], "message": result["error"]},
                )
                state = self._consume_tool_result(state, action, result)
                self.store.update_task(task_id, owner_id, state=state)
                continue
            if decision.requires_approval:
                approval = self.store.create_approval(
                    task_id,
                    owner_id,
                    tool_call_id=tool_call["id"],
                    summary=decision.reason or f"审批工具：{action['tool']}",
                    payload={
                        "tool": action["tool"],
                        "arguments": action.get("arguments") or {},
                        "reason": action.get("reason") or "",
                        "preview": self.tools.preview_change(
                            action["tool"],
                            action.get("arguments") or {},
                            workspace=workspace,
                        ),
                    },
                )
                state["pending_action"] = action
                state["pending_approval"] = {"id": approval["id"], "toolCallId": tool_call["id"]}
                self.store.update_task(
                    task_id,
                    owner_id,
                    status="waiting_approval",
                    state=state,
                )
                self.store.add_event(
                    task_id,
                    owner_id,
                    "approval.required",
                    {
                        "approvalId": approval["id"],
                        "toolCallId": tool_call["id"],
                        "tool": action["tool"],
                        "summary": approval["summary"],
                        "arguments": action.get("arguments") or {},
                    },
                )
                return

            result = self._execute_tool(
                action,
                owner_id=owner_id,
                workspace=workspace,
                task_id=task_id,
                plan=state["plan"],
                existing_call_id=tool_call["id"],
            )
            state = self._consume_tool_result(state, action, result)
            state["plan"] = self._advance_plan(state.get("plan") or [], action["tool"])
            self.store.update_task(task_id, owner_id, state=state, plan=state["plan"])
            if action["tool"] == "update_plan" and "steps" in result:
                self.store.add_event(
                    task_id,
                    owner_id,
                    "plan.updated",
                    {
                        "summary": result.get("summary", ""),
                        "steps": result["steps"],
                    },
                )
            elif state["plan"]:
                self.store.add_event(
                    task_id,
                    owner_id,
                    "plan.updated",
                    {"summary": "执行进度已更新", "steps": state["plan"]},
                )

    def _initial_state(
        self,
        task: dict[str, Any],
        workspace: dict[str, Any] | None,
        owner_id: str,
    ) -> dict[str, Any]:
        conversation = self.learning_store.get_ai_conversation(
            task["conversation_id"],
            owner_id,
        )
        history = (conversation or {}).get("messages", [])[-20:]
        workspace_context = ""
        if workspace:
            workspace_context = (
                f"\n当前工作区：{workspace['name']}\n"
                f"权限：{workspace['permission']}\n"
                f"项目文件概览：\n```\n{self.tools.workspace.tree_summary(workspace['root_path'])}\n```"
            )
        system = (
            "你是 NovaFlow 的网页 Agent。你可以在用户授权的工作区中检查代码和资料、写文件、"
            "运行测试并完成学习任务。模型输出不可信，只有工具返回的结果才是真实执行结果。"
            "\n\n必须严格执行以下输出协议：每轮只输出一个 JSON 对象，可以放在 "
            "`<agent_action>...</agent_action>` 中。可选格式：\n"
            '{"type":"tool_call","tool":"read_file","arguments":{"path":"main.py"},"reason":"检查入口"}\n'
            '{"type":"tool_call","tool":"update_plan","arguments":{"summary":"...","steps":[...]}}\n'
            '{"type":"final","content":"最终 Markdown 回答"}\n'
            "不要把工具调用写进 final。没有工具结果时不要声称测试通过。"
            "修改已有文件前必须先调用 read_file 读取原文；新建文件除外。"
            "修改后必须运行最相关测试。最近一次命令失败时不得声称完成，"
            "必须分析真实错误并继续修复，除非达到系统修复上限。回答用中文 Markdown，"
            "公式使用 $...$，代码使用围栏代码块。"
            f"\n\n可用工具：\n{self.tools.prompt_catalog()}"
            f"\n\n可用 MCP 工具：\n{json.dumps(self.mcp.definitions(owner_id), ensure_ascii=False)}"
            f"\n\n用户 Skills：\n{self.skill_catalog.catalog(owner_id)}"
            f"{workspace_context}"
        )
        messages = [{"role": "system", "content": system}]
        messages.extend(
            {
                "role": item["role"],
                "content": item["content"],
            }
            for item in history
            if item["role"] in {"user", "assistant"}
        )
        return {
            "messages": messages,
            "iteration": 0,
            "tool_count": 0,
            "plan": task.get("plan") or default_plan(),
            "pending_action": None,
            "pending_approval": None,
            "read_paths": [],
            "verification_failed": False,
            "last_command": "",
            "last_command_success": None,
            "last_command_output": "",
            "repair_attempts": 0,
        }

    def _tool_permission(
        self,
        task: dict[str, Any],
        workspace: dict[str, Any] | None,
        action: dict[str, Any],
    ):
        tool_name = action["tool"]
        if tool_name.startswith("mcp__"):
            mode = workspace["permission"] if workspace else "approval"
            decision = self.permissions.decide_tool(mode, "run_command", action.get("arguments") or {})
            if decision.allowed:
                return type(decision)(True, True, "MCP 外部工具调用需要审批")
            return decision
        if tool_name in {"run_command", "start_background_command"}:
            mode = workspace["permission"] if workspace else "project"
            base = self.permissions.decide_tool(mode, tool_name, action.get("arguments") or {})
            command = str((action.get("arguments") or {}).get("command") or "")
            command_decision = self.permissions.inspect_command(command)
            if not command_decision.allowed:
                return command_decision
            return type(base)(
                base.allowed and command_decision.allowed,
                base.requires_approval or command_decision.requires_approval,
                command_decision.reason or base.reason,
            )
        mode = workspace["permission"] if workspace else "approval"
        return self.permissions.decide_tool(mode, tool_name, action.get("arguments") or {})

    def _context_guard(
        self,
        action: dict[str, Any],
        workspace: dict[str, Any] | None,
        state: dict[str, Any],
    ) -> str:
        tool_name = action["tool"]
        if tool_name not in {"write_file", "apply_patch", "delete_file"} or not workspace:
            return ""
        path = str((action.get("arguments") or {}).get("path") or "").replace("\\", "/").strip()
        if not path:
            return "修改文件前必须提供工作区内的文件路径"
        normalized = path.removeprefix("./")
        if tool_name == "write_file":
            try:
                info = self.tools.workspace.get_file_info(workspace["root_path"], normalized)
            except WorkspaceError as exc:
                return str(exc)
            if not info.get("exists"):
                return ""
        if normalized not in (state.get("read_paths") or []):
            return (
                f"修改上下文校验未通过：请先使用 read_file 读取 `{normalized}`，"
                "确认现有内容后再修改"
            )
        return ""

    def _execute_tool(
        self,
        action: dict[str, Any],
        *,
        owner_id: str,
        workspace: dict[str, Any] | None,
        task_id: str,
        plan: list[dict[str, Any]],
        existing_call_id: str,
    ) -> dict[str, Any]:
        tool_name = action["tool"]
        arguments = action.get("arguments") or {}
        self.store.add_event(
            task_id,
            owner_id,
            "tool.started",
            {"toolCallId": existing_call_id, "tool": tool_name, "arguments": arguments},
        )
        try:
            if tool_name.startswith("mcp__"):
                result = self.mcp.call(owner_id, tool_name, arguments)
            else:
                result = self.tools.execute(
                    tool_name,
                    arguments,
                    owner_id=owner_id,
                    workspace=workspace,
                    task_id=task_id,
                    tool_call_id=existing_call_id,
                    plan=plan,
                )
            tool_status = "succeeded" if result.get("success") is not False else "failed"
            self.store.finish_tool_call(
                existing_call_id,
                owner_id,
                status=tool_status,
                result=result,
            )
            self.store.add_event(
                task_id,
                owner_id,
                "tool.succeeded" if tool_status == "succeeded" else "tool.failed",
                {
                    "toolCallId": existing_call_id,
                    "tool": tool_name,
                    "result": _event_safe_result(result),
                },
            )
            if tool_name == "run_command":
                self.store.add_event(
                    task_id,
                    owner_id,
                    "terminal.output",
                    {
                        "toolCallId": existing_call_id,
                        "command": result.get("command"),
                        "stdout": result.get("stdout", ""),
                        "stderr": result.get("stderr", ""),
                        "exitCode": result.get("exitCode"),
                        "durationMs": result.get("durationMs"),
                    },
                )
            elif tool_name == "start_background_command":
                self.store.add_event(
                    task_id,
                    owner_id,
                    "command.background_started",
                    {
                        "toolCallId": existing_call_id,
                        "backgroundId": result.get("backgroundId"),
                        "command": result.get("command"),
                        "pid": result.get("pid"),
                    },
                )
            if result.get("change_id"):
                self.store.add_event(
                    task_id,
                    owner_id,
                    "workspace.changed",
                    {
                        "toolCallId": existing_call_id,
                        "path": result.get("path"),
                        "changeId": result["change_id"],
                        "diff": result.get("diff", ""),
                    },
                )
            for change in result.get("changes") or []:
                self.store.add_event(
                    task_id,
                    owner_id,
                    "workspace.changed",
                    {
                        "toolCallId": existing_call_id,
                        "path": change.get("path"),
                        "changeId": change.get("id"),
                        "changeType": change.get("change_type"),
                        "source": "terminal",
                        "diff": change.get("diff", ""),
                    },
                )
            return result
        except Exception as exc:  # noqa: BLE001
            result = {"error": str(exc)[:2000], "success": False}
            self.store.finish_tool_call(
                existing_call_id,
                owner_id,
                status="failed",
                result=result,
            )
            self.store.add_event(
                task_id,
                owner_id,
                "tool.failed",
                {
                    "toolCallId": existing_call_id,
                    "tool": tool_name,
                    "message": result["error"],
                },
            )
            return result

    def _consume_tool_result(
        self,
        state: dict[str, Any],
        action: dict[str, Any],
        result: dict[str, Any],
    ) -> dict[str, Any]:
        state["tool_count"] = int(state.get("tool_count") or 0) + 1
        if state["tool_count"] > self.settings.agent_max_tool_calls:
            raise RuntimeError("Agent 达到最大工具调用次数，请缩小任务范围")
        if action["tool"] == "update_plan" and "steps" in result:
            state["plan"] = result["steps"]
            state["messages"].append(
                {
                    "role": "user",
                    "content": self._tool_result_message(action["tool"], result, True),
                }
            )
            return state
        success = not bool(result.get("error")) and result.get("success") is not False
        if action["tool"] == "read_file" and success:
            path = str((action.get("arguments") or {}).get("path") or "").replace("\\", "/").strip()
            normalized = path.removeprefix("./")
            state["read_paths"] = list(dict.fromkeys([*(state.get("read_paths") or []), normalized]))
        if action["tool"] in {"write_file", "apply_patch"} and success:
            path = str((action.get("arguments") or {}).get("path") or "").replace("\\", "/").strip()
            normalized = path.removeprefix("./")
            state["read_paths"] = list(dict.fromkeys([*(state.get("read_paths") or []), normalized]))
        if action["tool"] == "run_command":
            state["last_command"] = str((action.get("arguments") or {}).get("command") or "")
            state["last_command_success"] = success
            output = "\n".join(
                part for part in (result.get("stdout"), result.get("stderr")) if part
            )
            state["last_command_output"] = output[-6000:]
            state["verification_failed"] = (
                not success and not bool(result.get("cancelled"))
            )
        state["messages"].append(
            {
                "role": "user",
                "content": self._tool_result_message(action["tool"], result, success),
            }
        )
        return state

    @staticmethod
    def _tool_result_message(
        tool_name: str,
        result: dict[str, Any],
        success: bool,
    ) -> str:
        payload = json.dumps(result, ensure_ascii=False)
        if len(payload) > 24000:
            payload = payload[:24000] + "\n...[工具结果已截断]"
        return (
            f"TOOL_RESULT name={tool_name} success={str(success).lower()}\n"
            f"{payload}\n"
            "请根据真实结果继续；不要声称未由工具验证的状态。"
        )

    def _finish_with_content(
        self,
        task: dict[str, Any],
        owner_id: str,
        content: str,
        *,
        final_status: str = "completed",
        failure_reason: str = "",
    ) -> None:
        task_id = task["id"]
        latest = self.store.get_task(task_id, owner_id) or task
        current_state = latest.get("state") or {}
        summary = self._execution_summary(task_id, owner_id, final_status, failure_reason)
        self.store.add_event(
            task_id,
            owner_id,
            "assistant.started",
            {"model": "configured-model"},
        )
        self.model.stream_chunks(
            content,
            lambda chunk: self.store.add_event(
                task_id,
                owner_id,
                "assistant.delta",
                {"content": chunk},
            ),
        )
        assistant = self.learning_store.append_ai_message(
            task["conversation_id"],
            owner_id,
            "assistant",
            content,
        )
        conversation = self.learning_store.get_ai_conversation(
            task["conversation_id"],
            owner_id,
        )
        user_questions = [
            item["content"]
            for item in (conversation or {}).get("messages", [])
            if item.get("role") == "user"
        ]
        if (
            conversation
            and len(user_questions) == 2
            and conversation.get("title") == user_questions[0][:36]
        ):
            generated = f"{user_questions[0][:14]}｜{user_questions[1][:14]}"
            self.learning_store.update_ai_conversation_title(
                task["conversation_id"],
                owner_id,
                generated[:36],
            )
        self.store.add_event(
            task_id,
            owner_id,
            "assistant.completed",
            {"message": assistant, "content": content},
        )
        final_plan = [
            {
                **step,
                "status": "completed" if final_status == "completed" else step.get("status", "pending"),
            }
            for step in (latest.get("plan") or [])
        ]
        self.store.update_task(
            task_id,
            owner_id,
            status=final_status,
            finished_at=_now(),
            error=failure_reason,
            state={
                **current_state,
                "final_content": content,
                "execution_summary": summary,
            },
            plan=final_plan,
        )
        self.store.add_event(
            task_id,
            owner_id,
            "task.summary",
            summary,
        )
        self.store.add_event(
            task_id,
            owner_id,
            "plan.updated",
            {
                "summary": "任务完成" if final_status == "completed" else "任务未完成",
                "steps": final_plan,
            },
        )
        self.store.add_event(
            task_id,
            owner_id,
            "task.completed" if final_status == "completed" else "task.failed",
            {
                "message": "任务已完成" if final_status == "completed" else failure_reason or "任务失败",
                "summary": summary,
            },
        )

    def _execution_summary(
        self,
        task_id: str,
        owner_id: str,
        final_status: str,
        failure_reason: str,
    ) -> dict[str, Any]:
        changes = self.store.list_task_changes(task_id, owner_id)
        terminal = self.store.list_task_terminal(task_id, owner_id)
        tests = [
            item
            for item in terminal
            if re.search(r"\b(?:pytest|unittest|npm\s+test|pnpm\s+test|yarn\s+test)\b", item["command"], re.IGNORECASE)
        ]
        failed_commands = [
            {
                "command": item["command"],
                "exitCode": item["exit_code"],
                "stderr": item["stderr"][-1200:],
            }
            for item in terminal
            if item["exit_code"] not in {0, None}
        ]
        return {
            "status": final_status,
            "filesChanged": list(dict.fromkeys(item["path"] for item in changes)),
            "commandsRun": [item["command"] for item in terminal],
            "tests": [
                {
                    "command": item["command"],
                    "exitCode": item["exit_code"],
                    "durationMs": item["duration_ms"],
                }
                for item in tests
            ],
            "failedCommands": failed_commands,
            "remainingIssues": (
                [failure_reason]
                if failure_reason
                else []
            ),
        }

    @staticmethod
    def _advance_plan(plan: list[dict[str, Any]], stage: str) -> list[dict[str, Any]]:
        steps = [
            {
                "title": str(step.get("title") or "执行步骤"),
                "status": step.get("status") if step.get("status") in {"pending", "in_progress", "completed", "blocked"} else "pending",
            }
            for step in plan[:20]
        ]
        if not steps:
            return default_plan()
        read_tools = {"read_file", "list_files", "search_code", "get_file_info", "search_library", "load_skill"}
        write_tools = {"write_file", "apply_patch", "delete_file", "run_command", "create_learning_tasks"}
        if stage in write_tools:
            active = min(2, len(steps) - 1)
        elif stage in read_tools:
            active = min(1, len(steps) - 1)
        else:
            active = next(
                (index for index, step in enumerate(steps) if step["status"] != "completed"),
                0,
            )
        for index, step in enumerate(steps):
            if index < active:
                step["status"] = "completed"
            elif index == active:
                step["status"] = "in_progress"
            elif step["status"] == "in_progress":
                step["status"] = "pending"
        return steps


def _event_safe_result(result: dict[str, Any]) -> dict[str, Any]:
    safe = dict(result)
    for key in ("content", "before", "after"):
        if key in safe and isinstance(safe[key], str):
            safe[key] = safe[key][:3000]
    return safe


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
