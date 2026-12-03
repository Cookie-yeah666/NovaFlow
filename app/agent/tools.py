from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable

from app.agent.permissions import PermissionManager
from app.agent.store import AgentStore
from app.agent.snapshots import WorkspaceSnapshotService
from app.agent.terminal import TerminalService
from app.agent.workspace import WorkspaceError, WorkspaceService


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]
    permission: str = "read"


class ToolRegistry:
    def __init__(
        self,
        *,
        store: AgentStore,
        workspace: WorkspaceService,
        snapshots: WorkspaceSnapshotService,
        terminal: TerminalService,
        permissions: PermissionManager,
        model: Any,
        learning_store: Any,
        library_service: Any,
        science_service: Any | None = None,
    ) -> None:
        self.store = store
        self.workspace = workspace
        self.snapshots = snapshots
        self.terminal = terminal
        self.permissions = permissions
        self.model = model
        self.learning_store = learning_store
        self.library_service = library_service
        self.science_service = science_service
        self._tools: dict[str, tuple[ToolSpec, Callable[..., dict[str, Any]]]] = {}
        self._register_defaults()
        if self.science_service is not None:
            self._register_science_defaults()

    def _register(self, spec: ToolSpec, handler: Callable[..., dict[str, Any]]) -> None:
        self._tools[spec.name] = (spec, handler)

    def _register_defaults(self) -> None:
        self._register(
            ToolSpec(
                "list_files",
                "列出工作区文件和目录。忽略依赖、缓存和 Git 内部目录。",
                {
                    "type": "object",
                    "properties": {
                        "depth": {"type": "integer", "minimum": 1, "maximum": 8},
                    },
                },
            ),
            self._list_files,
        )
        self._register(
            ToolSpec(
                "read_file",
                "读取工作区中的 UTF-8 文本文件，可按行截取。",
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "start_line": {"type": "integer", "minimum": 1},
                        "end_line": {"type": "integer", "minimum": 1},
                    },
                    "required": ["path"],
                },
            ),
            self._read_file,
        )
        self._register(
            ToolSpec(
                "get_file_info",
                "查看工作区文件或目录信息。",
                {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            ),
            self._file_info,
        )
        self._register(
            ToolSpec(
                "inspect_image",
                "使用当前视觉模型查看工作区图片，提取文字、界面、图表或题目信息。",
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "prompt": {"type": "string"},
                    },
                    "required": ["path"],
                },
            ),
            self._inspect_image,
        )
        self._register(
            ToolSpec(
                "search_code",
                "在工作区文本和代码中搜索字符串，返回路径、行号和上下文。",
                {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "case_sensitive": {"type": "boolean"},
                    },
                    "required": ["query"],
                },
            ),
            self._search,
        )
        self._register(
            ToolSpec(
                "write_file",
                "创建或完整覆盖一个 UTF-8 文本文件。",
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["path", "content"],
                },
                "write",
            ),
            self._write_file,
        )
        self._register(
            ToolSpec(
                "apply_patch",
                "精确替换文件中唯一出现的一段原文，并返回 Diff。",
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "old_text": {"type": "string"},
                        "new_text": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["path", "old_text", "new_text"],
                },
                "write",
            ),
            self._apply_patch,
        )
        self._register(
            ToolSpec(
                "delete_file",
                "删除一个文件；该操作始终需要用户审批。",
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["path"],
                },
                "dangerous",
            ),
            self._delete_file,
        )
        self._register(
            ToolSpec(
                "run_command",
                "在工作区内运行测试、构建或脚本。禁止管道、重定向和命令串联。",
                {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string"},
                        "cwd": {"type": "string"},
                        "timeout_ms": {"type": "integer", "minimum": 1000, "maximum": 120000},
                    },
                    "required": ["command"],
                },
                "execute",
            ),
            self._run_command,
        )
        self._register(
            ToolSpec(
                "update_plan",
                "更新网页中展示的任务计划。",
                {
                    "type": "object",
                    "properties": {
                        "summary": {"type": "string"},
                        "steps": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "status": {
                                        "type": "string",
                                        "enum": ["pending", "in_progress", "completed", "blocked"],
                                    },
                                },
                                "required": ["title", "status"],
                            },
                        },
                    },
                    "required": ["steps"],
                },
            ),
            self._update_plan,
        )
        self._register(
            ToolSpec(
                "start_background_command",
                "启动需要持续运行的后台进程，例如开发服务器或监听任务。",
                {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string"},
                        "cwd": {"type": "string"},
                    },
                    "required": ["command"],
                },
                "execute",
            ),
            self._start_background,
        )
        self._register(
            ToolSpec(
                "read_background_command",
                "读取指定后台进程的新输出和运行状态。",
                {
                    "type": "object",
                    "properties": {"background_id": {"type": "string"}},
                    "required": ["background_id"],
                },
            ),
            self._read_background,
        )
        self._register(
            ToolSpec(
                "stop_background_command",
                "停止指定后台进程。",
                {
                    "type": "object",
                    "properties": {"background_id": {"type": "string"}},
                    "required": ["background_id"],
                },
            ),
            self._stop_background,
        )
        self._register(
            ToolSpec(
                "search_library",
                "检索当前账号已导入的学习资料，返回原文片段和页码。",
                {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 10},
                    },
                    "required": ["query"],
                },
            ),
            self._search_library,
        )
        self._register(
            ToolSpec(
                "create_learning_tasks",
                "把执行后的学习安排写入 NovaFlow 任务清单。",
                {
                    "type": "object",
                    "properties": {
                        "source": {"type": "string"},
                        "tasks": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "detail": {"type": "string"},
                                    "due_date": {"type": "string"},
                                    "priority": {
                                        "type": "string",
                                        "enum": ["high", "medium", "low", "none"],
                                    },
                                },
                                "required": ["title"],
                            },
                        },
                    },
                    "required": ["tasks"],
                },
                "write",
            ),
            self._create_learning_tasks,
        )
        self._register(
            ToolSpec(
                "load_skill",
                "按名称读取当前账号上传的 Skill 指导内容。",
                {
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                    "required": ["name"],
                },
            ),
            self._load_skill,
        )

    def definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.schema,
                "permission": spec.permission,
            }
            for spec, _ in self._tools.values()
        ]

    def get(self, name: str) -> ToolSpec | None:
        item = self._tools.get(name)
        return item[0] if item else None

    def execute(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        owner_id: str,
        workspace: dict[str, Any] | None,
        task_id: str,
        tool_call_id: str = "",
        plan: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        item = self._tools.get(name)
        if item is None:
            raise WorkspaceError(f"未注册工具：{name}")
        spec, handler = item
        self._validate_required(spec, arguments)
        if name == "update_plan":
            return handler(arguments=arguments, plan=plan or [])
        if (
            not workspace
            and name not in {"search_library", "create_learning_tasks", "load_skill"}
            and not name.startswith("science_")
        ):
            raise WorkspaceError("该工具需要先选择工作区")
        return handler(
            arguments=arguments,
            owner_id=owner_id,
            workspace=workspace,
            task_id=task_id,
            tool_call_id=tool_call_id,
        )

    def preview_change(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        workspace: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if not workspace or tool_name not in {"write_file", "apply_patch", "delete_file"}:
            return {}
        path = str(arguments.get("path") or "")
        try:
            info = self.workspace.get_file_info(workspace["root_path"], path)
        except WorkspaceError:
            return {}
        before = ""
        if info.get("exists") and info.get("kind") == "file":
            before = self.workspace.read_text(workspace["root_path"], path)["content"]
        if tool_name == "write_file":
            after = str(arguments.get("content") or "")
        elif tool_name == "apply_patch":
            old_text = str(arguments.get("old_text") or "")
            if before.count(old_text) != 1:
                return {}
            after = before.replace(old_text, str(arguments.get("new_text") or ""), 1)
        else:
            after = ""
        return {
            "path": path,
            "diff": self.workspace.diff(path, before, after)[:30000],
        }

    @staticmethod
    def _validate_required(spec: ToolSpec, arguments: dict[str, Any]) -> None:
        required = spec.schema.get("required", [])
        missing = [key for key in required if key not in arguments]
        if missing:
            raise WorkspaceError(f"缺少工具参数：{', '.join(missing)}")
        properties = spec.schema.get("properties", {})
        for key, value in arguments.items():
            schema = properties.get(key)
            if not isinstance(schema, dict):
                continue
            expected = schema.get("type")
            if expected == "string" and not isinstance(value, str):
                raise WorkspaceError(f"工具参数 {key} 必须是字符串")
            if expected == "integer" and (
                not isinstance(value, int) or isinstance(value, bool)
            ):
                raise WorkspaceError(f"工具参数 {key} 必须是整数")
            if expected == "boolean" and not isinstance(value, bool):
                raise WorkspaceError(f"工具参数 {key} 必须是布尔值")
            if expected == "array" and not isinstance(value, list):
                raise WorkspaceError(f"工具参数 {key} 必须是数组")
            if expected == "object" and not isinstance(value, dict):
                raise WorkspaceError(f"工具参数 {key} 必须是对象")
            if expected == "integer" and isinstance(value, int):
                if "minimum" in schema and value < int(schema["minimum"]):
                    raise WorkspaceError(f"工具参数 {key} 小于允许范围")
                if "maximum" in schema and value > int(schema["maximum"]):
                    raise WorkspaceError(f"工具参数 {key} 超过允许范围")

    @staticmethod
    def _root(workspace: dict[str, Any]) -> str:
        return str(workspace["root_path"])

    def _list_files(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        workspace: dict[str, Any],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        depth = max(1, min(8, int(arguments.get("depth") or 4)))
        return {"items": self.workspace.tree(self._root(workspace), max_depth=depth)}

    def _read_file(
        self,
        *,
        arguments: dict[str, Any],
        workspace: dict[str, Any],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        result = self.workspace.read_text(self._root(workspace), str(arguments["path"]))
        if arguments.get("start_line") or arguments.get("end_line"):
            lines = result["content"].splitlines()
            start = max(1, int(arguments.get("start_line") or 1))
            end = min(len(lines), int(arguments.get("end_line") or len(lines)))
            result["content"] = "\n".join(lines[start - 1:end])
            result["start_line"] = start
            result["end_line"] = end
        return result

    def _file_info(
        self,
        *,
        arguments: dict[str, Any],
        workspace: dict[str, Any],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return self.workspace.get_file_info(self._root(workspace), str(arguments["path"]))

    def _search(
        self,
        *,
        arguments: dict[str, Any],
        workspace: dict[str, Any],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return {
            "query": arguments["query"],
            "results": self.workspace.search(
                self._root(workspace),
                str(arguments["query"]),
                case_sensitive=bool(arguments.get("case_sensitive")),
            ),
        }

    def _inspect_image(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        workspace: dict[str, Any],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        path = str(arguments["path"])
        suffix = path.lower().rsplit(".", 1)[-1]
        mime = {
            "png": "image/png",
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "webp": "image/webp",
            "gif": "image/gif",
        }.get(suffix)
        if not mime:
            raise WorkspaceError("inspect_image 只接受 PNG/JPG/WebP/GIF 图片")
        data = self.workspace.read_bytes(self._root(workspace), path)
        text = self.model.inspect_image(
            owner_id,
            image_data=data,
            mime_type=mime,
            prompt=str(arguments.get("prompt") or ""),
        )
        return {"path": path, "description": text}

    def _write_file(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        workspace: dict[str, Any],
        task_id: str,
        tool_call_id: str,
    ) -> dict[str, Any]:
        path = str(arguments["path"])
        before = ""
        existing = self.workspace.get_file_info(self._root(workspace), path)
        if existing.get("exists"):
            if existing.get("kind") != "file":
                raise WorkspaceError("目标不是文件")
            before = self.workspace.read_text(self._root(workspace), path)["content"]
        after = str(arguments["content"])
        result = self.workspace.write_text(self._root(workspace), path, after)
        diff = self.workspace.diff(path, before, after)
        change = self.store.record_change(
            owner_id,
            workspace["id"],
            task_id=task_id,
            tool_call_id=tool_call_id,
            path=path,
            before_text=before,
            after_text=after,
            diff=diff,
        )
        return {**result, "diff": diff, "change_id": change["id"]}

    def _apply_patch(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        workspace: dict[str, Any],
        task_id: str,
        tool_call_id: str,
    ) -> dict[str, Any]:
        result = self.workspace.apply_patch(
            self._root(workspace),
            str(arguments["path"]),
            old_text=str(arguments["old_text"]),
            new_text=str(arguments["new_text"]),
        )
        change = self.store.record_change(
            owner_id,
            workspace["id"],
            task_id=task_id,
            tool_call_id=tool_call_id,
            path=str(arguments["path"]),
            before_text=result["before"],
            after_text=result["after"],
            diff=result["diff"],
        )
        return {
            "path": result["path"],
            "diff": result["diff"],
            "change_id": change["id"],
        }

    def _delete_file(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        workspace: dict[str, Any],
        task_id: str,
        tool_call_id: str,
    ) -> dict[str, Any]:
        path = str(arguments["path"])
        before = self.workspace.read_text(self._root(workspace), path)["content"]
        result = self.workspace.delete_path(self._root(workspace), path)
        diff = self.workspace.diff(path, before, "")
        change = self.store.record_change(
            owner_id,
            workspace["id"],
            task_id=task_id,
            tool_call_id=tool_call_id,
            path=path,
            before_text=before,
            after_text="",
            diff=diff,
        )
        return {**result, "diff": diff, "change_id": change["id"], "action": "delete"}

    def _run_command(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        workspace: dict[str, Any],
        task_id: str,
        tool_call_id: str,
    ) -> dict[str, Any]:
        before_snapshot = self.snapshots.create(
            owner_id=owner_id,
            workspace_id=workspace["id"],
            workspace_root=self._root(workspace),
            label=f"{tool_call_id}:before",
        )
        result = self.terminal.run(
            task_id=task_id,
            root_path=self._root(workspace),
            command=str(arguments["command"]),
            cwd=str(arguments.get("cwd") or ""),
            timeout_ms=int(arguments["timeout_ms"]) if arguments.get("timeout_ms") else None,
        )
        self.store.record_terminal(
            owner_id,
            workspace["id"],
            task_id=task_id,
            command=result["command"],
            cwd=result["cwd"],
            stdout=result["stdout"],
            stderr=result["stderr"],
            exit_code=result["exitCode"],
            duration_ms=result["durationMs"],
        )
        after_snapshot = self.snapshots.create(
            owner_id=owner_id,
            workspace_id=workspace["id"],
            workspace_root=self._root(workspace),
            label=f"{tool_call_id}:after",
        )
        changes = []
        for item in self.snapshots.diff(before_snapshot, after_snapshot):
            before_item = item.get("before")
            after_item = item.get("after")
            before_text = self._snapshot_text(before_item)
            after_text = self._snapshot_text(after_item)
            change = self.store.record_change(
                owner_id,
                workspace["id"],
                task_id=task_id,
                tool_call_id=tool_call_id,
                source="terminal",
                change_type=item["change_type"],
                path=item["path"],
                before_path=item["before_path"],
                before_text=before_text,
                after_text=after_text,
                before_artifact=str(before_item.get("artifact") or "") if before_item else "",
                after_artifact=str(after_item.get("artifact") or "") if after_item else "",
                before_hash=str(before_item.get("sha256") or "") if before_item else "",
                after_hash=str(after_item.get("sha256") or "") if after_item else "",
                diff=self.snapshots.unified_diff(item),
            )
            changes.append(change)
        return {
            **result,
            "snapshotIds": [before_snapshot["id"], after_snapshot["id"]],
            "changes": changes,
        }

    @staticmethod
    def _snapshot_text(item: dict[str, Any] | None, limit: int = 200000) -> str:
        if not item or not item.get("text"):
            return ""
        try:
            return Path(str(item["artifact"])).read_text(encoding="utf-8")[:limit]
        except (OSError, UnicodeDecodeError):
            return ""

    def _start_background(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        workspace: dict[str, Any],
        task_id: str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return self.terminal.start_background(
            task_id=task_id,
            owner_id=owner_id,
            workspace_id=workspace["id"],
            root_path=self._root(workspace),
            command=str(arguments["command"]),
            cwd=str(arguments.get("cwd") or ""),
        )

    def _read_background(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        task_id: str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return self.terminal.background_output(
            str(arguments["background_id"]),
            task_id=task_id,
            owner_id=owner_id,
        )

    def _stop_background(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        task_id: str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        return self.terminal.stop_background(
            str(arguments["background_id"]),
            task_id=task_id,
            owner_id=owner_id,
        )

    def _update_plan(
        self,
        *,
        arguments: dict[str, Any],
        plan: list[dict[str, Any]],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        del plan
        steps = []
        for step in arguments.get("steps", []):
            title = str(step.get("title") or "").strip()
            status = step.get("status")
            if title and status in {"pending", "in_progress", "completed", "blocked"}:
                steps.append({"title": title[:120], "status": status})
        if not steps:
            raise WorkspaceError("计划至少需要一个步骤")
        return {
            "summary": str(arguments.get("summary") or "").strip()[:300],
            "steps": steps[:20],
        }

    def _search_library(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        query = str(arguments["query"]).strip()
        limit = max(1, min(10, int(arguments.get("limit") or 5)))
        terms = [term for term in query.lower().split() if term]
        results: list[dict[str, Any]] = []
        for document in self.library_service.list_documents(owner_id):
            try:
                detail = self.library_service.get_document(owner_id, document["document_id"])
            except KeyError:
                continue
            for block in detail.get("blocks", []):
                text = str(block.get("text") or "")
                lowered = text.lower()
                score = sum(lowered.count(term) for term in terms)
                if score <= 0:
                    continue
                results.append(
                    {
                        "document_id": detail["document_id"],
                        "filename": detail["filename"],
                        "page": block.get("page"),
                        "text": text[:1800],
                        "score": score,
                    }
                )
        results.sort(key=lambda item: item["score"], reverse=True)
        return {"query": query, "results": results[:limit]}

    def _create_learning_tasks(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        tasks = []
        for item in arguments.get("tasks", [])[:20]:
            if not isinstance(item, dict) or not str(item.get("title") or "").strip():
                continue
            tasks.append(
                {
                    "title": str(item["title"]).strip()[:120],
                    "detail": str(item.get("detail") or arguments.get("source") or "Agent 创建")[:2000],
                    "due_date": str(item.get("due_date") or date.today().isoformat()),
                    "priority": item.get("priority") if item.get("priority") in {"high", "medium", "low", "none"} else "none",
                }
            )
        if not tasks:
            raise WorkspaceError("没有有效任务")
        created = self.learning_store.create_tasks(owner_id, tasks)
        return {"created": created, "count": len(created)}

    def _load_skill(
        self,
        *,
        arguments: dict[str, Any],
        owner_id: str,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        skill = self.store.get_skill(owner_id, str(arguments["name"]))
        if skill is None:
            raise WorkspaceError("Skill 不存在")
        return {
            "name": skill["name"],
            "description": skill["description"],
            "content": skill["content"][:120_000],
        }

    def _register_science_defaults(self) -> None:
        object_schema = {"type": "object", "additionalProperties": True}
        specs = [
            (
                "science_get_project_context",
                "读取当前用户的科研项目、数据集、资料、方案和最近运行摘要。",
                {
                    "type": "object",
                    "properties": {"project_id": {"type": "string"}},
                    "required": ["project_id"],
                },
                "read",
                self._science_project_context,
            ),
            (
                "science_profile_dataset",
                "读取指定科研项目数据集的真实质量画像与统计摘要。",
                {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "dataset_id": {"type": "string"},
                    },
                    "required": ["project_id", "dataset_id"],
                },
                "read",
                self._science_profile_dataset,
            ),
            (
                "science_search_research_documents",
                "搜索当前项目内已提取文字的研究资料，返回文件名和证据片段。",
                {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                    },
                    "required": ["project_id", "query"],
                },
                "read",
                self._science_search_documents,
            ),
            (
                "science_propose_analysis_plan",
                "结合项目说明、数据画像和研究资料提出分析方案；不执行计算。",
                {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "dataset_id": {"type": "string"},
                        "user_context": {"type": "string"},
                        "use_ai": {"type": "boolean"},
                    },
                    "required": ["project_id", "dataset_id"],
                },
                "read",
                self._science_propose_plan,
            ),
            (
                "science_validate_method_parameters",
                "用规则引擎检查注册方法所需列、样本量、参数和单位兼容性。",
                {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "dataset_id": {"type": "string"},
                        "method_id": {"type": "string"},
                        "parameters": object_schema,
                    },
                    "required": ["project_id", "dataset_id", "method_id", "parameters"],
                },
                "read",
                self._science_validate,
            ),
            (
                "science_create_protocol",
                "保存用户已经确认的结构化分析方案。confirmed 必须为 true。",
                {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "dataset_id": {"type": "string"},
                        "name": {"type": "string"},
                        "experiment_type": {"type": "string"},
                        "goal": {"type": "string"},
                        "ai_plan": object_schema,
                        "decisions": object_schema,
                        "confirmed": {"type": "boolean"},
                    },
                    "required": [
                        "project_id", "dataset_id", "ai_plan", "decisions", "confirmed"
                    ],
                },
                "write",
                self._science_create_protocol,
            ),
            (
                "science_run_registered_method",
                "把已注册方法加入科学计算任务队列；不接受代码或任意表达式。",
                {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "dataset_id": {"type": "string"},
                        "method_id": {"type": "string"},
                        "parameters": object_schema,
                        "version_id": {"type": "string"},
                        "protocol_id": {"type": "string"},
                    },
                    "required": ["project_id", "dataset_id", "method_id", "parameters"],
                },
                "execute",
                self._science_run_method,
            ),
            (
                "science_generate_figure",
                "为数据版本或 Analysis Run 生成并保存 Plotly 与 Matplotlib 科研图表。",
                {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "dataset_id": {"type": "string"},
                        "chart_type": {"type": "string"},
                        "config": object_schema,
                        "run_id": {"type": "string"},
                    },
                    "required": ["project_id", "dataset_id", "chart_type", "config"],
                },
                "write",
                self._science_generate_figure,
            ),
            (
                "science_check_research_completeness",
                "按证据重新检查项目研究完整性清单，不生成不透明评分。",
                {
                    "type": "object",
                    "properties": {"project_id": {"type": "string"}},
                    "required": ["project_id"],
                },
                "read",
                self._science_completeness,
            ),
            (
                "science_export_artifacts",
                "根据真实 Analysis Run 生成 Markdown、DOCX 或 PDF 成果报告。",
                {
                    "type": "object",
                    "properties": {
                        "project_id": {"type": "string"},
                        "report_type": {"type": "string"},
                        "title": {"type": "string"},
                        "run_ids": {"type": "array", "items": {"type": "string"}},
                        "output_format": {
                            "type": "string",
                            "enum": ["md", "docx", "pdf"],
                        },
                    },
                    "required": ["project_id", "report_type", "output_format"],
                },
                "write",
                self._science_export,
            ),
        ]
        for name, description, schema, permission, handler in specs:
            self._register(ToolSpec(name, description, schema, permission), handler)

    def _science_project_context(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.project_overview(owner_id, str(arguments["project_id"]))

    def _science_profile_dataset(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.quality(
            owner_id,
            str(arguments["project_id"]),
            str(arguments["dataset_id"]),
        )

    def _science_search_documents(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.search_assets(
            owner_id,
            str(arguments["project_id"]),
            str(arguments["query"]),
            int(arguments.get("limit") or 8),
        )

    def _science_propose_plan(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.propose_plan(
            owner_id,
            str(arguments["project_id"]),
            str(arguments["dataset_id"]),
            use_ai=bool(arguments.get("use_ai", True)),
            user_context=str(arguments.get("user_context") or ""),
        )

    def _science_validate(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.validate_run(
            owner_id,
            str(arguments["project_id"]),
            str(arguments["dataset_id"]),
            str(arguments["method_id"]),
            dict(arguments["parameters"]),
        )

    def _science_create_protocol(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.save_protocol(
            owner_id,
            str(arguments["project_id"]),
            dataset_id=str(arguments.get("dataset_id") or "") or None,
            name=str(arguments.get("name") or "分析方案"),
            experiment_type=str(arguments.get("experiment_type") or ""),
            goal=str(arguments.get("goal") or ""),
            ai_plan=dict(arguments["ai_plan"]),
            decisions=dict(arguments["decisions"]),
            confirmed=bool(arguments["confirmed"]),
        )

    def _science_run_method(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        from app.science.worker import enqueue_inline

        job = self.science_service.create_run(
            owner_id,
            str(arguments["project_id"]),
            str(arguments["dataset_id"]),
            method_id=str(arguments["method_id"]),
            parameters=dict(arguments["parameters"]),
            version_id=str(arguments.get("version_id") or "") or None,
            protocol_id=str(arguments.get("protocol_id") or "") or None,
        )
        if self.science_service.settings.science_worker_mode == "inline":
            enqueue_inline(self.science_service, job)
        return job

    def _science_generate_figure(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.generate_figure(
            owner_id,
            str(arguments["project_id"]),
            str(arguments["dataset_id"]),
            chart_type=str(arguments["chart_type"]),
            config=dict(arguments["config"]),
            run_id=str(arguments.get("run_id") or "") or None,
        )

    def _science_completeness(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.completeness(owner_id, str(arguments["project_id"]))

    def _science_export(
        self, *, arguments: dict[str, Any], owner_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return self.science_service.create_report(
            owner_id,
            str(arguments["project_id"]),
            report_type=str(arguments["report_type"]),
            title=str(arguments.get("title") or ""),
            run_ids=list(arguments.get("run_ids") or []) or None,
            output_format=str(arguments["output_format"]),
        )

    def prompt_catalog(self) -> str:
        lines = []
        for spec in self.definitions():
            lines.append(
                f"- {spec['name']}: {spec['description']} "
                f"参数 JSON Schema={spec['parameters']}"
            )
        return "\n".join(lines)
