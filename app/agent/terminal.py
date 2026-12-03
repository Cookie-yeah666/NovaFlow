from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from app.agent.permissions import INSTALL_RE, PermissionManager
from app.agent.workspace import WorkspaceError, WorkspaceService


ALLOWED_EXECUTABLES = {
    "python",
    "python3",
    "pip",
    "pip3",
    "uv",
    "poetry",
    "pytest",
    "node",
    "npm",
    "npx",
    "git",
    "rg",
    "cargo",
    "go",
    "java",
    "javac",
    "dotnet",
    "g++",
    "clang++",
}


class TerminalService:
    def __init__(
        self,
        workspace: WorkspaceService,
        permissions: PermissionManager,
        *,
        default_timeout: int = 30,
        enabled: bool = True,
        docker_available: bool = False,
        docker_image: str = "",
        docker_cpus: float = 1.0,
        docker_memory: str = "1g",
    ) -> None:
        self.workspace = workspace
        self.permissions = permissions
        self.default_timeout = default_timeout
        self.enabled = enabled
        self.docker_available = docker_available
        self.docker_image = docker_image.strip()
        self.docker_cpus = max(0.25, float(docker_cpus))
        self.docker_memory = docker_memory
        self._active: dict[str, subprocess.Popen[str]] = {}
        self._container_names: dict[str, str] = {}
        self._interrupted_tasks: set[str] = set()
        self._background: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    @property
    def execution_mode(self) -> str:
        if self.docker_available and self.docker_image:
            return "docker"
        if self.enabled:
            return "local-process"
        return "disabled"

    @staticmethod
    def _env() -> dict[str, str]:
        names = (
            "PATH",
            "SystemRoot",
            "WINDIR",
            "COMSPEC",
            "PATHEXT",
            "TEMP",
            "TMP",
            "APPDATA",
            "LOCALAPPDATA",
            "USERPROFILE",
            "HOMEDRIVE",
            "HOMEPATH",
        )
        env = {name: os.environ[name] for name in names if name in os.environ}
        env.update(
            {
                "PYTHONIOENCODING": "utf-8",
                "PYTHONDONTWRITEBYTECODE": "1",
                "NO_COLOR": "1",
                "CI": "1",
            }
        )
        return env

    def _prepare(
        self,
        *,
        root_path: str,
        command: str,
        cwd: str,
        task_id: str,
    ) -> tuple[list[str], str | None, dict[str, str] | None, str]:
        decision = self.permissions.inspect_command(command)
        if not decision.allowed:
            raise WorkspaceError(decision.reason)
        try:
            parts = shlex.split(command, posix=False)
        except ValueError as exc:
            raise WorkspaceError(f"命令解析失败：{exc}") from exc
        if not parts:
            raise WorkspaceError("命令不能为空")
        executable = parts[0].strip("\"'")
        name = Path(executable).name.lower().removesuffix(".exe")
        if name not in ALLOWED_EXECUTABLES:
            raise WorkspaceError(f"不允许执行该程序：{executable}")
        workdir = self.workspace.resolve(root_path, cwd or "")
        if not workdir.exists() or not workdir.is_dir():
            raise WorkspaceError("工作目录不存在")
        relative_cwd = (
            workdir.relative_to(Path(root_path).resolve()).as_posix()
            if workdir != Path(root_path).resolve()
            else ""
        )
        mode = self.execution_mode
        if mode == "disabled":
            raise WorkspaceError(
                "生产环境终端执行已禁用；请配置 Docker 镜像和隔离 Worker 后再开放命令工具"
            )
        if mode == "docker":
            container_name = f"studyforge-{task_id.replace('_', '-')[:36]}-{uuid.uuid4().hex[:6]}"
            network = "bridge" if INSTALL_RE.search(command) else "none"
            mount = f"{Path(root_path).resolve()}:/workspace:rw"
            docker_cwd = f"/workspace/{relative_cwd}".rstrip("/")
            docker_parts = [
                shutil.which("docker") or "docker",
                "run",
                "--rm",
                "--name",
                container_name,
                "--network",
                network,
                "--cpus",
                str(self.docker_cpus),
                "--memory",
                self.docker_memory,
                "--pids-limit",
                "128",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,nosuid,nodev,size=256m",
                "-e",
                "PIP_TARGET=/workspace/.studyforge-deps",
                "-e",
                "PYTHONPATH=/workspace/.studyforge-deps",
                "-e",
                "HOME=/tmp",
                "-v",
                mount,
                "-w",
                docker_cwd,
            ]
            if hasattr(os, "getuid"):
                docker_parts.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
            docker_parts.extend([self.docker_image, *parts])
            return docker_parts, str(Path(root_path).resolve()), self._env(), container_name
        resolved = shutil.which(executable)
        if not resolved:
            raise WorkspaceError(f"找不到可执行程序：{executable}")
        parts[0] = resolved
        return parts, str(workdir), self._env(), ""

    @staticmethod
    def _cleanup_container(container_name: str) -> None:
        if not container_name:
            return
        subprocess.run(
            [shutil.which("docker") or "docker", "rm", "-f", container_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    def run(
        self,
        *,
        task_id: str,
        root_path: str,
        command: str,
        cwd: str = "",
        timeout_ms: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._interrupted_tasks.discard(task_id)
        parts, process_cwd, env, container_name = self._prepare(
            root_path=root_path,
            command=command,
            cwd=cwd,
            task_id=task_id,
        )
        workdir = self.workspace.resolve(root_path, cwd or "")
        timeout_seconds = min(
            120,
            max(1, int((timeout_ms or self.default_timeout * 1000) / 1000)),
        )
        started = time.perf_counter()
        process = subprocess.Popen(
            parts,
            cwd=process_cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )
        with self._lock:
            self._active[task_id] = process
            if container_name:
                self._container_names[task_id] = container_name
        timed_out = False
        try:
            stdout, stderr = process.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            stdout, stderr = process.communicate()
        finally:
            with self._lock:
                self._active.pop(task_id, None)
                self._container_names.pop(task_id, None)
        if timed_out:
            stderr = (stderr or "") + f"\n命令超过 {timeout_seconds} 秒，已终止。"
            self._cleanup_container(container_name)
        stdout = (stdout or "")[-200_000:]
        stderr = (stderr or "")[-200_000:]
        exit_code = process.returncode
        with self._lock:
            interrupted = task_id in self._interrupted_tasks
            self._interrupted_tasks.discard(task_id)
        return {
            "command": command,
            "cwd": (workdir.relative_to(Path(root_path).resolve()).as_posix() if workdir != Path(root_path).resolve() else ""),
            "stdout": stdout,
            "stderr": stderr,
            "exitCode": exit_code,
            "success": exit_code == 0 and not timed_out,
            "timedOut": timed_out,
            "cancelled": interrupted,
            "durationMs": int((time.perf_counter() - started) * 1000),
            "executionMode": self.execution_mode,
        }

    def start_background(
        self,
        *,
        task_id: str,
        owner_id: str,
        workspace_id: str,
        root_path: str,
        command: str,
        cwd: str = "",
    ) -> dict[str, Any]:
        parts, process_cwd, env, container_name = self._prepare(
            root_path=root_path,
            command=command,
            cwd=cwd,
            task_id=task_id,
        )
        process = subprocess.Popen(
            parts,
            cwd=process_cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            bufsize=1,
        )
        background_id = f"bg_{uuid.uuid4().hex[:12]}"
        record = {
            "id": background_id,
            "taskId": task_id,
            "ownerId": owner_id,
            "workspaceId": workspace_id,
            "containerName": container_name,
            "command": command,
            "cwd": cwd,
            "process": process,
            "stdout": deque(maxlen=2000),
            "stderr": deque(maxlen=2000),
            "startedAt": time.time(),
        }
        with self._lock:
            self._background[background_id] = record

        def collect(stream: Any, target: deque[str]) -> None:
            for line in iter(stream.readline, ""):
                with self._lock:
                    target.append(line)
            stream.close()

        threading.Thread(target=collect, args=(process.stdout, record["stdout"]), daemon=True).start()
        threading.Thread(target=collect, args=(process.stderr, record["stderr"]), daemon=True).start()
        return {
            "backgroundId": background_id,
            "taskId": task_id,
            "command": command,
            "pid": process.pid,
            "running": process.poll() is None,
            "executionMode": self.execution_mode,
        }

    def background_output(
        self,
        background_id: str,
        *,
        task_id: str,
        owner_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            record = self._background.get(background_id)
            if (
                record is None
                or record["taskId"] != task_id
                or (owner_id and record["ownerId"] != owner_id)
            ):
                raise WorkspaceError("后台进程不存在")
            stdout = "".join(record["stdout"])
            stderr = "".join(record["stderr"])
            process = record["process"]
        return {
            "backgroundId": background_id,
            "command": record["command"],
            "stdout": stdout[-200_000:],
            "stderr": stderr[-200_000:],
            "running": process.poll() is None,
            "exitCode": process.poll(),
        }

    def stop_background(
        self,
        background_id: str,
        *,
        task_id: str,
        owner_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            record = self._background.get(background_id)
            if (
                record is None
                or record["taskId"] != task_id
                or (owner_id and record["ownerId"] != owner_id)
            ):
                raise WorkspaceError("后台进程不存在")
            process = record["process"]
            container_name = record.get("containerName") or ""
        if container_name:
            self._cleanup_container(container_name)
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
        return {"backgroundId": background_id, "stopped": True, "exitCode": process.poll()}

    def list_background(
        self,
        owner_id: str,
        *,
        workspace_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            records = [
                {
                    "backgroundId": record["id"],
                    "taskId": record["taskId"],
                    "command": record["command"],
                    "cwd": record["cwd"],
                    "running": record["process"].poll() is None,
                    "exitCode": record["process"].poll(),
                    "pid": record["process"].pid,
                    "startedAt": record["startedAt"],
                }
                for record in self._background.values()
                if record["ownerId"] == owner_id
                and (not workspace_id or record["workspaceId"] == workspace_id)
            ]
        return sorted(records, key=lambda item: item["startedAt"], reverse=True)

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            self._interrupted_tasks.add(task_id)
        with self._lock:
            process = self._active.get(task_id)
            container_name = self._container_names.get(task_id, "")
        stopped = False
        if container_name:
            self._cleanup_container(container_name)
            stopped = True
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
            stopped = True
        with self._lock:
            background = [
                record
                for record in self._background.values()
                if record["taskId"] == task_id
            ]
        for record in background:
            try:
                self.stop_background(record["id"], task_id=task_id)
                stopped = True
            except WorkspaceError:
                pass
        return stopped

    def active_task_ids(self) -> list[str]:
        with self._lock:
            active = {
                task_id
                for task_id, process in self._active.items()
                if process.poll() is None
            }
            active.update(
                record["taskId"]
                for record in self._background.values()
                if record["process"].poll() is None
            )
            return sorted(active)
