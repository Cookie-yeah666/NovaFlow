from __future__ import annotations

import asyncio
import ipaddress
import json
from datetime import datetime, timezone
from typing import Any, AsyncIterator
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.agent.workspace import WorkspaceError
from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
from app.config import get_settings


router = APIRouter(prefix="/agent", tags=["agent"])


def _owner(user: AuthUser) -> str:
    return user.student_id or user.user_id


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    permission: str = "approval"


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    permission: str | None = None
    archived: bool | None = None
    favorite: bool | None = None


class UploadEntry(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    content_base64: str = Field(min_length=1, max_length=3_000_000)


class UploadBatch(BaseModel):
    files: list[UploadEntry] = Field(min_length=1, max_length=500)


class ZipUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=240)
    content_base64: str = Field(min_length=1, max_length=70_000_000)


class FileWrite(BaseModel):
    path: str
    content: str


class TerminalRun(BaseModel):
    command: str
    cwd: str = ""
    timeout_ms: int | None = Field(default=None, ge=1000, le=120000)


class TaskCreate(BaseModel):
    conversation_id: str = ""
    workspace_id: str = ""
    message: str = Field(min_length=1, max_length=12000)
    title: str = Field(default="", max_length=100)


class ApprovalDecision(BaseModel):
    decision: str


class McpCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=8, max_length=2000)
    headers: dict[str, str] = Field(default_factory=dict)


class SkillImport(BaseModel):
    filename: str = "SKILL.md"
    content: str = Field(min_length=1, max_length=200000)


@router.get("/status", summary="Agent 运行状态")
def agent_status(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return get_container().agent.status(_owner(user))


@router.get("/workspaces", summary="工作区列表")
def list_workspaces(
    include_archived: bool = False,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    items = get_container().agent.list_workspaces(
        _owner(user),
        include_archived=include_archived,
    )
    return {"items": items}


@router.post("/workspaces", summary="新建工作区")
def create_workspace(
    payload: WorkspaceCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.create_workspace(
            _owner(user),
            name=payload.name,
            permission=payload.permission,
        )
    except ValueError as exc:
        raise _error(400, "workspace_invalid", str(exc)) from exc


@router.patch("/workspaces/{workspace_id}", summary="修改工作区")
def update_workspace(
    workspace_id: str,
    payload: WorkspaceUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    updates = payload.model_dump(exclude_none=True)
    if "archived" in updates:
        updates["archived_at"] = (
            datetime.now(timezone.utc).isoformat(timespec="seconds")
            if updates.pop("archived")
            else None
        )
    try:
        return get_container().agent.update_workspace(_owner(user), workspace_id, updates)
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc


@router.delete("/workspaces/{workspace_id}", summary="删除工作区")
def delete_workspace(
    workspace_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, bool]:
    if not get_container().agent.delete_workspace(_owner(user), workspace_id):
        raise _error(404, "workspace_not_found", "工作区不存在")
    return {"deleted": True}


@router.post("/workspaces/{workspace_id}/files", summary="上传项目文件")
def upload_workspace_files(
    workspace_id: str,
    payload: UploadBatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.upload_files(
            _owner(user),
            workspace_id,
            [item.model_dump() for item in payload.files],
        )
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(400, "workspace_upload_failed", str(exc)) from exc


@router.post("/workspaces/{workspace_id}/archive", summary="上传 ZIP 项目")
def upload_workspace_archive(
    workspace_id: str,
    payload: ZipUpload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.upload_zip(
            _owner(user),
            workspace_id,
            filename=payload.filename,
            content_base64=payload.content_base64,
        )
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(400, "workspace_archive_failed", str(exc)) from exc


@router.get("/workspaces/{workspace_id}/tree", summary="工作区文件树")
def workspace_tree(
    workspace_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.tree(_owner(user), workspace_id)
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc


@router.get("/workspaces/{workspace_id}/file", summary="读取工作区文件")
def workspace_file(
    workspace_id: str,
    path: str = Query(min_length=1),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.read_file(_owner(user), workspace_id, path)
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(400, "file_read_failed", str(exc)) from exc


@router.get("/workspaces/{workspace_id}/download", summary="下载工作区文件")
def download_workspace_file(
    workspace_id: str,
    path: str = Query(min_length=1),
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    container = get_container()
    try:
        workspace = container.agent.get_workspace(_owner(user), workspace_id)
        target = container.agent_workspace.resolve(workspace["root_path"], path)
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(400, "file_download_failed", str(exc)) from exc
    if not target.exists() or not target.is_file():
        raise _error(404, "file_not_found", "文件不存在")
    return FileResponse(
        target,
        filename=target.name,
        media_type="application/octet-stream",
    )


@router.put("/workspaces/{workspace_id}/file", summary="保存工作区文件")
def write_workspace_file(
    workspace_id: str,
    payload: FileWrite,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.write_file(
            _owner(user),
            workspace_id,
            path=payload.path,
            content=payload.content,
        )
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(400, "file_write_failed", str(exc)) from exc


@router.delete("/workspaces/{workspace_id}/file", summary="删除工作区文件")
def delete_workspace_file(
    workspace_id: str,
    path: str = Query(min_length=1),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.delete_file(_owner(user), workspace_id, path)
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(400, "file_delete_failed", str(exc)) from exc


@router.get("/workspaces/{workspace_id}/changes", summary="工作区修改记录")
def workspace_changes(
    workspace_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return {"items": get_container().agent.changes(_owner(user), workspace_id)}
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc


@router.post("/changes/{change_id}/rollback", summary="撤销文件修改")
def rollback_workspace_change(
    change_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.rollback_change(_owner(user), change_id)
    except LookupError as exc:
        raise _error(404, "change_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(409, "rollback_conflict", str(exc)) from exc


@router.post("/changes/{change_id}/accept", summary="确认保留文件修改")
def accept_workspace_change(
    change_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.accept_change(_owner(user), change_id)
    except LookupError as exc:
        raise _error(404, "change_not_found", str(exc)) from exc


@router.post("/tasks/{task_id}/rollback", summary="撤销任务产生的工作区修改")
def rollback_agent_task_changes(
    task_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.rollback_task(_owner(user), task_id)
    except LookupError as exc:
        raise _error(404, "task_not_found", str(exc)) from exc


@router.get("/workspaces/{workspace_id}/terminal", summary="终端历史")
def terminal_history(
    workspace_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return {"items": get_container().agent.terminal_history(_owner(user), workspace_id)}
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc


@router.get("/workspaces/{workspace_id}/background", summary="后台进程列表")
def background_processes(
    workspace_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return {
            "items": get_container().agent.background_processes(
                _owner(user),
                workspace_id,
            )
        }
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc


@router.post("/background/{background_id}/stop", summary="停止后台进程")
def stop_background_process(
    background_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.stop_background(_owner(user), background_id)
    except LookupError as exc:
        raise _error(404, "background_not_found", str(exc)) from exc


@router.post("/workspaces/{workspace_id}/terminal", summary="运行安全命令")
def run_terminal(
    workspace_id: str,
    payload: TerminalRun,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.run_terminal(
            _owner(user),
            workspace_id,
            command=payload.command,
            cwd=payload.cwd,
            timeout_ms=payload.timeout_ms,
        )
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(400, "terminal_rejected", str(exc)) from exc


@router.get("/workspaces/{workspace_id}/git-status", summary="工作区 Git 状态")
def workspace_git_status(
    workspace_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.git_status(_owner(user), workspace_id)
    except LookupError as exc:
        raise _error(404, "workspace_not_found", str(exc)) from exc
    except WorkspaceError as exc:
        raise _error(400, "git_status_failed", str(exc)) from exc


@router.get("/conversations", summary="Agent 会话搜索")
def list_agent_conversations(
    q: str = "",
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return {"items": get_container().agent.list_conversations(_owner(user), q)}


@router.post("/tasks", summary="创建 Agent 任务")
def create_agent_task(
    payload: TaskCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.create_task(
            _owner(user),
            conversation_id=payload.conversation_id,
            workspace_id=payload.workspace_id or None,
            message=payload.message,
            title=payload.title,
        )
    except LookupError as exc:
        raise _error(404, "conversation_or_workspace_not_found", str(exc)) from exc
    except ValueError as exc:
        raise _error(400, "task_create_failed", str(exc)) from exc


@router.get("/tasks", summary="Agent 任务列表")
def list_agent_tasks(
    conversation_id: str = "",
    limit: int = 100,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return {
        "items": get_container().agent_store.list_tasks(
            _owner(user),
            conversation_id=conversation_id or None,
            limit=limit,
        )
    }


@router.get("/tasks/{task_id}", summary="读取 Agent 任务")
def get_agent_task(
    task_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    task = get_container().agent_store.get_task(task_id, _owner(user))
    if task is None:
        raise _error(404, "task_not_found", "任务不存在")
    return task


@router.post("/tasks/{task_id}/resume", summary="恢复 Agent 任务")
def resume_agent_task(
    task_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.resume_task(_owner(user), task_id)
    except LookupError as exc:
        raise _error(404, "task_not_found", str(exc)) from exc
    except ValueError as exc:
        raise _error(409, "task_resume_rejected", str(exc)) from exc


@router.post("/tasks/{task_id}/cancel", summary="停止 Agent 任务")
def cancel_agent_task(
    task_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        task = get_container().agent.cancel_task(_owner(user), task_id)
        return {"cancelled": True, "task": task}
    except LookupError as exc:
        raise _error(404, "task_not_found", str(exc)) from exc


@router.post("/tasks/{task_id}/pause", summary="暂停 Agent 任务")
def pause_agent_task(
    task_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.pause_task(_owner(user), task_id)
    except LookupError as exc:
        raise _error(404, "task_not_found", str(exc)) from exc


@router.get("/tasks/{task_id}/events", summary="Agent 事件流")
async def task_events(
    task_id: str,
    after: int = 0,
    user: AuthUser = Depends(get_current_user),
) -> StreamingResponse:
    owner_id = _owner(user)
    container = get_container()
    task = container.agent_store.get_task(task_id, owner_id)
    if task is None:
        raise _error(404, "task_not_found", "任务不存在")

    async def stream() -> AsyncIterator[str]:
        cursor = max(0, after)
        idle = 0
        while True:
            events = container.agent_store.list_events(
                task_id,
                owner_id,
                after=cursor,
                limit=200,
            )
            for event in events:
                cursor = int(event["seq"])
                data = json.dumps(event, ensure_ascii=False)
                yield f"id: {cursor}\nevent: {event['eventType']}\ndata: {data}\n\n"
                idle = 0
            current = container.agent_store.get_task(task_id, owner_id)
            if current is None:
                break
            if current["status"] in {
                "completed",
                "failed",
                "cancelled",
                "paused",
                "interrupted",
                "waiting_approval",
            } and not events:
                break
            idle += 1
            if idle % 30 == 0:
                yield ": heartbeat\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/tasks/{task_id}/event-list", summary="读取已持久化 Agent 事件")
def task_event_list(
    task_id: str,
    after: int = 0,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner_id = _owner(user)
    if get_container().agent_store.get_task(task_id, owner_id) is None:
        raise _error(404, "task_not_found", "任务不存在")
    return {
        "items": get_container().agent_store.list_events(
            task_id,
            owner_id,
            after=max(0, after),
            limit=1000,
        )
    }


@router.get("/tasks/{task_id}/approvals", summary="任务审批列表")
def task_approvals(
    task_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if get_container().agent_store.get_task(task_id, _owner(user)) is None:
        raise _error(404, "task_not_found", "任务不存在")
    return {"items": get_container().agent_store.list_approvals(task_id, _owner(user))}


@router.post("/approvals/{approval_id}", summary="处理 Agent 审批")
def decide_agent_approval(
    approval_id: str,
    payload: ApprovalDecision,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().agent.decide_approval(
            _owner(user),
            approval_id,
            decision=payload.decision,
        )
    except LookupError as exc:
        raise _error(404, "approval_not_found", str(exc)) from exc
    except ValueError as exc:
        raise _error(409, "approval_rejected", str(exc)) from exc


@router.get("/mcp/servers", summary="MCP 配置")
def list_mcp_servers(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return {"items": get_container().agent_store.list_mcp_servers(_owner(user))}


@router.post("/mcp/servers", summary="新增 MCP Server")
def create_mcp_server(
    payload: McpCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    parsed = urlparse(payload.url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
        raise _error(400, "mcp_url_invalid", "MCP 地址必须是 HTTP(S) URL，且不能包含用户凭据")
    try:
        address = ipaddress.ip_address(parsed.hostname)
        private_target = address.is_private or address.is_loopback or address.is_link_local
    except ValueError:
        private_target = parsed.hostname.lower() == "localhost"
    if private_target and get_settings().is_production:
        raise _error(400, "mcp_url_private", "生产环境不允许连接内网或回环 MCP 地址")
    return get_container().agent_store.create_mcp_server(
        _owner(user),
        name=payload.name,
        url=payload.url,
        headers=payload.headers,
    )


@router.post("/mcp/servers/{server_id}/discover", summary="发现 MCP 工具")
def discover_mcp_tools(
    server_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        tools = get_container().agent_mcp.discover(_owner(user), server_id)
        return {"items": tools}
    except LookupError as exc:
        raise _error(404, "mcp_not_found", str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise _error(400, "mcp_discovery_failed", str(exc)) from exc


@router.get("/skills", summary="Skill 列表")
def list_agent_skills(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return {"items": get_container().agent_store.list_skills(_owner(user))}


@router.post("/skills", summary="导入 Skill")
def import_agent_skill(
    payload: SkillImport,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return get_container().agent.skills.import_skill(
        _owner(user),
        payload.filename,
        payload.content,
    )
