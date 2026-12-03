from __future__ import annotations

import base64
import binascii
import difflib
import io
import mimetypes
import re
import shutil
import stat
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".tsv",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".xml",
    ".html",
    ".css",
    ".scss",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".py",
    ".java",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".go",
    ".rs",
    ".php",
    ".rb",
    ".swift",
    ".kt",
    ".sql",
    ".sh",
    ".ps1",
    ".bat",
    ".tex",
    ".r",
    ".m",
    ".vue",
    ".svelte",
    ".gitignore",
    ".dockerignore",
}

IGNORED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".next",
    ".nuxt",
    "dist",
    "build",
    "coverage",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "target",
    "vendor",
    ".studyforge-deps",
    ".studyforge-snapshots",
}

SENSITIVE_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".npmrc",
    ".pypirc",
    "id_rsa",
    "id_ed25519",
    "credentials",
    "credentials.json",
    "secrets.json",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_owner(owner_id: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]", "_", owner_id)
    return value[:120] or "owner"


class WorkspaceError(ValueError):
    pass


class WorkspaceService:
    def __init__(
        self,
        root: Path,
        *,
        max_files: int = 500,
        max_bytes: int = 50 * 1024 * 1024,
    ) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_files = max_files
        self.max_bytes = max_bytes

    def owner_root(self, owner_id: str) -> Path:
        path = (self.root / _safe_owner(owner_id)).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    def create_storage(self, owner_id: str) -> tuple[str, str, Path]:
        workspace_id = f"ws_{uuid.uuid4().hex[:16]}"
        path = self.owner_root(owner_id) / workspace_id
        path.mkdir(parents=False, exist_ok=False)
        return workspace_id, str(path), path

    def remove_storage(self, root_path: str, owner_id: str) -> None:
        path = Path(root_path).resolve()
        root = self.owner_root(owner_id)
        if path.parent != root or not path.name.startswith("ws_"):
            raise WorkspaceError("拒绝删除工作区之外的目录")
        if path.exists():
            shutil.rmtree(path)

    def resolve(self, root_path: str, relative_path: str = "") -> Path:
        root = Path(root_path).resolve()
        raw = str(relative_path or "").replace("\\", "/").strip()
        if "\x00" in raw or ":" in raw or any(ord(char) < 32 for char in raw):
            raise WorkspaceError("路径包含非法字符")
        pure = PurePosixPath(raw)
        if pure.is_absolute() or any(part in {"..", ""} for part in pure.parts if part != "."):
            raise WorkspaceError("拒绝工作区之外的路径")
        if any(part.lower() in SENSITIVE_NAMES for part in pure.parts):
            raise WorkspaceError("无权访问敏感配置文件")
        target = (root / Path(*pure.parts)).resolve(strict=False)
        if target != root and root not in target.parents:
            raise WorkspaceError("路径越过工作区边界")
        current = root
        for part in pure.parts:
            current = current / part
            if current.exists() and current.is_symlink():
                raise WorkspaceError("工作区不允许符号链接")
        return target

    @staticmethod
    def normalize_relative(path: str) -> str:
        raw = str(path or "").replace("\\", "/").strip().lstrip("/")
        pure = PurePosixPath(raw)
        if not raw or pure.is_absolute() or any(part == ".." for part in pure.parts):
            raise WorkspaceError("非法文件路径")
        return pure.as_posix()

    def write_text(
        self,
        root_path: str,
        relative_path: str,
        content: str,
        *,
        create_parents: bool = True,
    ) -> dict[str, Any]:
        relative = self.normalize_relative(relative_path)
        target = self.resolve(root_path, relative)
        if target.exists() and not target.is_file():
            raise WorkspaceError("目标不是文件")
        if len(content.encode("utf-8")) > 2 * 1024 * 1024:
            raise WorkspaceError("单个文本文件不能超过 2MB")
        if create_parents:
            target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {
            "path": relative,
            "size": target.stat().st_size,
            "modified_at": _now(),
        }

    def read_text(self, root_path: str, relative_path: str) -> dict[str, Any]:
        relative = self.normalize_relative(relative_path)
        target = self.resolve(root_path, relative)
        if not target.exists() or not target.is_file():
            raise WorkspaceError("文件不存在")
        if target.stat().st_size > 2 * 1024 * 1024:
            raise WorkspaceError("文件超过 2MB，请分段读取")
        try:
            content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceError("当前文件不是 UTF-8 文本") from exc
        return {
            "path": relative,
            "content": content,
            "size": target.stat().st_size,
            "modified_at": datetime.fromtimestamp(
                target.stat().st_mtime, tz=timezone.utc
            ).isoformat(timespec="seconds"),
        }

    def read_bytes(self, root_path: str, relative_path: str, *, max_bytes: int = 10 * 1024 * 1024) -> bytes:
        relative = self.normalize_relative(relative_path)
        target = self.resolve(root_path, relative)
        if not target.exists() or not target.is_file():
            raise WorkspaceError("文件不存在")
        if target.stat().st_size > max_bytes:
            raise WorkspaceError("文件超过读取上限")
        return target.read_bytes()

    def get_file_info(self, root_path: str, relative_path: str) -> dict[str, Any]:
        relative = self.normalize_relative(relative_path)
        target = self.resolve(root_path, relative)
        if not target.exists():
            return {"path": relative, "exists": False}
        st = target.stat()
        return {
            "path": relative,
            "exists": True,
            "kind": "directory" if target.is_dir() else "file",
            "size": st.st_size,
            "modified_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(
                timespec="seconds"
            ),
            "mime": mimetypes.guess_type(target.name)[0] or "application/octet-stream",
            "text": target.is_file() and target.suffix.lower() in TEXT_EXTENSIONS,
        }

    def delete_path(self, root_path: str, relative_path: str) -> dict[str, Any]:
        relative = self.normalize_relative(relative_path)
        target = self.resolve(root_path, relative)
        if not target.exists():
            raise WorkspaceError("文件不存在")
        if target.is_dir():
            if any(target.iterdir()):
                raise WorkspaceError("目录非空，拒绝递归删除")
            target.rmdir()
        else:
            target.unlink()
        return {"path": relative, "deleted": True}

    def tree(
        self,
        root_path: str,
        *,
        max_depth: int = 4,
        max_entries: int = 1000,
    ) -> list[dict[str, Any]]:
        root = Path(root_path).resolve()
        entries: list[dict[str, Any]] = []

        def walk(directory: Path, depth: int) -> None:
            if depth > max_depth or len(entries) >= max_entries:
                return
            try:
                children = sorted(directory.iterdir(), key=lambda item: (item.is_file(), item.name.lower()))
            except OSError:
                return
            for child in children:
                if len(entries) >= max_entries:
                    return
                if child.name in IGNORED_DIRECTORIES or child.name.lower() in SENSITIVE_NAMES:
                    continue
                if child.is_symlink():
                    continue
                relative = child.relative_to(root).as_posix()
                is_dir = child.is_dir()
                item = {
                    "name": child.name,
                    "path": relative,
                    "kind": "directory" if is_dir else "file",
                    "size": 0 if is_dir else child.stat().st_size,
                }
                if not is_dir:
                    item["extension"] = child.suffix.lower()
                    item["text"] = child.suffix.lower() in TEXT_EXTENSIONS or child.name in TEXT_EXTENSIONS
                entries.append(item)
                if is_dir:
                    walk(child, depth + 1)

        walk(root, 1)
        return entries

    def tree_summary(self, root_path: str, *, limit: int = 140) -> str:
        entries = self.tree(root_path, max_depth=5, max_entries=limit)
        lines = []
        for item in entries:
            prefix = "[D]" if item["kind"] == "directory" else "[F]"
            lines.append(f"{prefix} {item['path']}")
        return "\n".join(lines)

    def search(
        self,
        root_path: str,
        query: str,
        *,
        max_results: int = 60,
        case_sensitive: bool = False,
    ) -> list[dict[str, Any]]:
        needle = str(query or "").strip()
        if not needle:
            return []
        if len(needle) > 200:
            raise WorkspaceError("搜索词过长")
        pattern = re.compile(re.escape(needle), 0 if case_sensitive else re.IGNORECASE)
        results: list[dict[str, Any]] = []
        root = Path(root_path).resolve()
        for item in self.tree(root_path, max_depth=8, max_entries=1500):
            if item["kind"] != "file" or not item.get("text"):
                continue
            path = root / item["path"]
            if path.stat().st_size > 1024 * 1024:
                continue
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            for line_number, line in enumerate(lines, 1):
                match = pattern.search(line)
                if not match:
                    continue
                results.append(
                    {
                        "path": item["path"],
                        "line": line_number,
                        "column": match.start() + 1,
                        "text": line[:500],
                    }
                )
                if len(results) >= max_results:
                    return results
        return results

    def diff(self, relative_path: str, before: str, after: str) -> str:
        return "".join(
            difflib.unified_diff(
                before.splitlines(keepends=True),
                after.splitlines(keepends=True),
                fromfile=f"a/{relative_path}",
                tofile=f"b/{relative_path}",
            )
        )

    def apply_patch(
        self,
        root_path: str,
        relative_path: str,
        *,
        old_text: str,
        new_text: str,
    ) -> dict[str, Any]:
        current = self.read_text(root_path, relative_path)["content"]
        if old_text not in current:
            raise WorkspaceError("补丁未找到完全匹配的原文")
        if current.count(old_text) > 1:
            raise WorkspaceError("补丁原文出现多次，请提供更长上下文")
        updated = current.replace(old_text, new_text, 1)
        result = self.write_text(root_path, relative_path, updated)
        result["before"] = current
        result["after"] = updated
        result["diff"] = self.diff(relative_path, current, updated)
        return result

    def upload_files(self, root_path: str, files: Iterable[dict[str, str]]) -> dict[str, Any]:
        root = Path(root_path).resolve()
        uploaded = []
        skipped = []
        total = sum(path.stat().st_size for path in root.rglob("*") if path.is_file())
        current_count = sum(1 for path in root.rglob("*") if path.is_file())
        for item in files:
            if len(uploaded) + current_count >= self.max_files:
                skipped.append({"path": item.get("path", ""), "reason": "文件数量超限"})
                continue
            relative = self.normalize_relative(str(item.get("path") or ""))
            try:
                data = base64.b64decode(str(item.get("content_base64") or ""), validate=True)
            except (ValueError, binascii.Error):
                skipped.append({"path": relative, "reason": "base64 内容非法"})
                continue
            if total + len(data) > self.max_bytes:
                skipped.append({"path": relative, "reason": "工作区容量超限"})
                continue
            target = self.resolve(str(root), relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            total += len(data)
            uploaded.append({"path": relative, "size": len(data)})
        return {"uploaded": uploaded, "skipped": skipped}

    def extract_zip(self, root_path: str, data: bytes) -> dict[str, Any]:
        if len(data) > self.max_bytes:
            raise WorkspaceError("ZIP 文件超过工作区容量限制")
        root = Path(root_path).resolve()
        uploaded: list[dict[str, Any]] = []
        total = sum(path.stat().st_size for path in root.rglob("*") if path.is_file())
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > self.max_files:
                raise WorkspaceError("ZIP 内文件数量超限")
            for member in members:
                mode = (member.external_attr >> 16) & 0o777
                if stat.S_ISLNK(mode):
                    raise WorkspaceError("ZIP 不允许符号链接")
                relative = self.normalize_relative(member.filename.rstrip("/"))
                if member.is_dir():
                    self.resolve(str(root), relative).mkdir(parents=True, exist_ok=True)
                    continue
                if total + member.file_size > self.max_bytes:
                    raise WorkspaceError("ZIP 解压后超出工作区容量限制")
                target = self.resolve(str(root), relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member, "r") as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
                total += member.file_size
                uploaded.append({"path": relative, "size": member.file_size})
        return {"uploaded": uploaded, "count": len(uploaded)}

    def restore_change(
        self,
        root_path: str,
        *,
        relative_path: str,
        before_text: str,
        after_text: str,
        action: str,
    ) -> dict[str, Any]:
        target = self.resolve(root_path, relative_path)
        current = ""
        if target.exists() and target.is_file():
            current = target.read_text(encoding="utf-8")
        if current != after_text:
            raise WorkspaceError("文件在修改后又发生变化，拒绝覆盖回滚")
        if action == "delete":
            if target.exists():
                target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(before_text, encoding="utf-8")
        return {"path": relative_path, "restored": True}
