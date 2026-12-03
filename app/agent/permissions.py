from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    requires_approval: bool
    reason: str = ""


READ_TOOLS = {
    "list_files",
    "get_file_info",
    "read_file",
    "search_code",
    "update_plan",
    "search_library",
    "load_skill",
    "read_background_command",
    "stop_background_command",
    "science_get_project_context",
    "science_profile_dataset",
    "science_search_research_documents",
    "science_propose_analysis_plan",
    "science_validate_method_parameters",
    "science_check_research_completeness",
}

WRITE_TOOLS = {
    "write_file",
    "apply_patch",
    "science_create_protocol",
    "science_generate_figure",
    "science_export_artifacts",
}

DANGEROUS_TOOLS = {"delete_file"}

EXECUTE_TOOLS = {"science_run_registered_method"}

INSTALL_RE = re.compile(
    r"(?:^|\s)(?:pip3?|conda|npm|pnpm|yarn)\s+(?:install|add|remove|uninstall)\b"
    r"|(?:^|\s)(?:winget|choco|apt(?:-get)?|brew)\b",
    re.IGNORECASE,
)

NETWORK_RE = re.compile(
    r"(?:^|\s)(?:curl|wget|Invoke-WebRequest|Invoke-RestMethod|ssh|scp|ftp)\b",
    re.IGNORECASE,
)

GIT_HISTORY_RE = re.compile(
    r"\bgit\s+(?:reset|rebase|filter-branch|push\s+--force|clean\s+-[a-z]*f)",
    re.IGNORECASE,
)

SHELL_META_RE = re.compile(r"[;&|><`]")


class PermissionManager:
    def decide_tool(self, mode: str, tool_name: str, arguments: dict) -> PermissionDecision:
        del arguments
        if tool_name in READ_TOOLS:
            return PermissionDecision(True, False)
        if mode == "project":
            return PermissionDecision(False, False, "当前权限仅允许查看项目，写入和执行操作被拒绝")
        if tool_name in DANGEROUS_TOOLS:
            return PermissionDecision(True, True, "删除文件属于高风险操作")
        if tool_name in WRITE_TOOLS:
            return PermissionDecision(True, mode == "approval", "写入项目文件")
        if tool_name in EXECUTE_TOOLS:
            return PermissionDecision(True, mode == "approval", "执行已注册的科学计算方法")
        if tool_name == "run_command":
            return PermissionDecision(True, mode == "approval", "执行终端命令")
        if tool_name in {"create_learning_tasks"} and mode == "project":
            return PermissionDecision(False, False, "当前权限不允许创建学习任务")
        return PermissionDecision(True, mode == "approval", "工具执行")

    def inspect_command(self, command: str) -> PermissionDecision:
        text = str(command or "").strip()
        if not text:
            return PermissionDecision(False, False, "命令不能为空")
        if len(text) > 2000:
            return PermissionDecision(False, False, "命令过长")
        if "\n" in text or "\r" in text:
            return PermissionDecision(False, False, "一次只能执行一条命令")
        if SHELL_META_RE.search(text):
            return PermissionDecision(
                False,
                False,
                "终端不接受管道、重定向或命令串联；请单独执行每条安全命令",
            )
        if GIT_HISTORY_RE.search(text) or INSTALL_RE.search(text) or NETWORK_RE.search(text):
            return PermissionDecision(True, True, "该命令可能修改历史、安装软件或访问外网")
        return PermissionDecision(True, False)
