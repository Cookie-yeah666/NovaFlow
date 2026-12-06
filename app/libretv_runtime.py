from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from app.config import Settings


LOGGER = logging.getLogger("studyforge.libretv")
_MAX_BUFFERED_MEDIA_BYTES = 32 * 1024 * 1024
_FORWARDED_RESPONSE_HEADERS = {
    "accept-ranges",
    "cache-control",
    "content-disposition",
    "content-length",
    "content-range",
    "content-type",
    "etag",
    "last-modified",
}


class LibreTVRuntime:
    """Own the loopback LibreTV process and proxy authenticated requests."""

    def __init__(
        self,
        settings: Settings,
        *,
        startup_timeout: float = 30.0,
    ) -> None:
        self.settings = settings
        self.startup_timeout = startup_timeout
        self._process: subprocess.Popen[bytes] | None = None
        self._owns_process = False
        self._log_handle: Any = None
        self._cookie: str | None = None
        self._lock = threading.Lock()
        self._last_error = ""

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.settings.libretv_port}"

    @property
    def root(self) -> Path:
        return Path(self.settings.libretv_root).resolve()

    @property
    def build_dir(self) -> Path:
        return self.root / ".next"

    def status(self) -> dict[str, object]:
        return {
            "enabled": bool(self.settings.libretv_enabled),
            "running": self.is_healthy(),
            "configured": bool(self.settings.libretv_password),
            "error": self._last_error,
        }

    def is_healthy(self) -> bool:
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/status",
                headers={"Accept": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=5.0) as response:
                payload = json.load(response)
            return isinstance(payload.get("version"), str)
        except (OSError, ValueError, urllib.error.URLError):
            return False

    def start(self) -> bool:
        if not self.settings.libretv_enabled:
            self._last_error = "LibreTV 未启用"
            return False
        if not self.settings.libretv_password:
            self._last_error = "未配置 LibreTV 独立密码"
            return False
        if (
            os.environ.get("STUDYFORGE_TEST_MODE") == "1"
            and os.environ.get("STUDYFORGE_LIBRETV_TEST_START") != "1"
        ):
            self._last_error = "测试模式不启动 LibreTV 旁车"
            return False
        if self.is_healthy():
            self._last_error = ""
            return False
        if not (self.build_dir / "BUILD_ID").is_file():
            self._last_error = "LibreTV 尚未构建"
            return False
        if self._port_is_open():
            self._last_error = f"端口 {self.settings.libretv_port} 已被其他服务占用"
            return False

        try:
            command = self._launch_command()
        except RuntimeError as error:
            self._last_error = str(error)
            return False

        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return False
            self._last_error = ""
            self.settings.data_dir.mkdir(parents=True, exist_ok=True)
            log_path = self.settings.data_dir / "libretv.log"
            self._log_handle = log_path.open("ab")
            env = dict(os.environ)
            env.update(
                {
                    "PASSWORD": self.settings.libretv_password,
                    "PROXY_SECRET": self.settings.libretv_proxy_secret
                    or self.settings.libretv_password,
                    "NODE_ENV": "production",
                    "HOSTNAME": "127.0.0.1",
                    "PORT": str(self.settings.libretv_port),
                    "NEXT_TELEMETRY_DISABLED": "1",
                }
            )
            kwargs: dict[str, Any] = {
                "cwd": str(self.root),
                "env": env,
                "stdin": subprocess.DEVNULL,
                "stdout": self._log_handle,
                "stderr": subprocess.STDOUT,
            }
            if sys.platform == "win32":
                kwargs["creationflags"] = 0x08000000
            self._process = subprocess.Popen(
                command,
                **kwargs,
            )
            self._owns_process = True

        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self._process is not None and self._process.poll() is not None:
                self._last_error = "LibreTV 启动后立即退出，请查看 libretv.log"
                self.stop()
                return False
            if self.is_healthy():
                return True
            time.sleep(0.25)

        self._last_error = "LibreTV 启动超时"
        self.stop()
        return False

    def _launch_command(self) -> list[str]:
        bundled_node = Path(self.settings.libretv_node)
        node = str(bundled_node) if bundled_node.is_file() else shutil.which("node")
        if not node:
            raise RuntimeError("未找到 Node.js")

        standalone = self.root / "server.js"
        if standalone.is_file():
            return [node, str(standalone)]

        next_cli = self.root / "node_modules" / "next" / "dist" / "bin" / "next"
        if not next_cli.is_file():
            raise RuntimeError("LibreTV 依赖尚未安装")
        return [
            node,
            str(next_cli),
            "start",
            "-H",
            "127.0.0.1",
            "-p",
            str(self.settings.libretv_port),
        ]

    def ensure_started(self) -> bool:
        """Recover a sidecar that exited after the application started."""
        if self.is_healthy():
            self._last_error = ""
            return True
        if self.start():
            return True
        return self.is_healthy()

    def stop(self) -> None:
        process = self._process
        owns_process = self._owns_process
        self._process = None
        self._owns_process = False
        if owns_process and process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if self._log_handle is not None:
            self._log_handle.close()
            self._log_handle = None

    async def proxy(self, request: Request, path: str) -> Response:
        if not self.is_healthy():
            await asyncio.to_thread(self.ensure_started)
        if not self.is_healthy():
            return Response(
                content=json.dumps(
                    {"error": self._last_error or "LibreTV 服务暂不可用"},
                    ensure_ascii=False,
                ).encode("utf-8"),
                status_code=503,
                media_type="application/json",
            )

        cookie = await self._ensure_session()
        if not cookie:
            return Response(
                content=json.dumps(
                    {"error": "LibreTV 独立密码验证失败"},
                    ensure_ascii=False,
                ).encode("utf-8"),
                status_code=503,
                media_type="application/json",
            )

        if request.method == "GET" and path.startswith("api/proxy"):
            status, headers, content = await asyncio.to_thread(
                self._proxy_buffer_sync,
                request,
                path,
                cookie,
            )
            if status == 401:
                self._cookie = None
                cookie = await self._ensure_session(force=True)
                if cookie:
                    status, headers, content = await asyncio.to_thread(
                        self._proxy_buffer_sync,
                        request,
                        path,
                        cookie,
                    )
            return Response(
                content=content,
                status_code=status,
                headers=headers,
            )

        body = await request.body()
        target = f"{self.base_url}/{path.lstrip('/')}"
        client = httpx.AsyncClient(
            follow_redirects=False,
            timeout=httpx.Timeout(90.0, read=None),
            trust_env=False,
        )
        try:
            upstream = await self._send(client, request, target, body, cookie)
            if upstream.status_code == 401:
                await upstream.aclose()
                self._cookie = None
                cookie = await self._ensure_session(force=True)
                if not cookie:
                    return Response(
                        content=json.dumps(
                            {"error": "LibreTV 独立密码验证失败"},
                            ensure_ascii=False,
                        ).encode("utf-8"),
                        status_code=503,
                        media_type="application/json",
                    )
                upstream = await self._send(client, request, target, body, cookie)
        except httpx.HTTPError:
            await client.aclose()
            LOGGER.warning("LibreTV proxy request failed", exc_info=True)
            return Response(
                content=json.dumps(
                    {"error": "LibreTV 服务请求失败"},
                    ensure_ascii=False,
                ).encode("utf-8"),
                status_code=502,
                media_type="application/json",
            )

        response_headers = {
            name: value
            for name, value in upstream.headers.items()
            if name.lower() in _FORWARDED_RESPONSE_HEADERS
        }

        async def stream_body() -> AsyncIterator[bytes]:
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()
                await client.aclose()

        return StreamingResponse(
            stream_body(),
            status_code=upstream.status_code,
            headers=response_headers,
        )

    async def _send(
        self,
        client: httpx.AsyncClient,
        request: Request,
        target: str,
        body: bytes,
        cookie: str,
    ) -> httpx.Response:
        headers = {
            name: value
            for name, value in request.headers.items()
            if name.lower()
            in {
                "accept",
                "content-type",
                "if-none-match",
                "if-modified-since",
                "range",
            }
        }
        headers["cookie"] = cookie
        return await client.send(
            client.build_request(
                request.method,
                target,
                params=request.query_params,
                content=body,
                headers=headers,
            ),
            stream=True,
        )

    async def _ensure_session(self, force: bool = False) -> str | None:
        if self._cookie and not force:
            return self._cookie
        if not self.settings.libretv_password:
            return None
        try:
            self._cookie = await asyncio.to_thread(self._login_sync)
            return self._cookie
        except (OSError, ValueError, urllib.error.URLError):
            LOGGER.warning("LibreTV authentication request failed", exc_info=True)
            return None

    def _login_sync(self) -> str | None:
        payload = json.dumps(
            {"password": self.settings.libretv_password},
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/api/auth",
            data=payload,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=20.0) as response:
            cookie_header = response.headers.get("Set-Cookie", "")
        for item in cookie_header.split(";"):
            name, separator, value = item.partition("=")
            if separator and name.strip() == "ltv_session":
                return f"ltv_session={value.strip()}"
        return None

    def _proxy_buffer_sync(
        self,
        request: Request,
        path: str,
        cookie: str,
    ) -> tuple[int, dict[str, str], bytes]:
        query = urllib.parse.urlencode(
            list(request.query_params.multi_items()),
            doseq=True,
        )
        target = f"{self.base_url}/{path.lstrip('/')}"
        if query:
            target = f"{target}?{query}"
        headers = {
            name: value
            for name, value in request.headers.items()
            if name.lower()
            in {
                "accept",
                "if-none-match",
                "if-modified-since",
                "range",
            }
        }
        headers["cookie"] = cookie
        upstream_request = urllib.request.Request(target, headers=headers)

        def read_limited(response: Any) -> tuple[bool, bytes]:
            declared = str(response.headers.get("Content-Length") or "").strip()
            if declared.isdigit() and int(declared) > _MAX_BUFFERED_MEDIA_BYTES:
                return False, b'{"error":"Media response too large"}'
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    return True, b"".join(chunks)
                total += len(chunk)
                if total > _MAX_BUFFERED_MEDIA_BYTES:
                    return False, b'{"error":"Media response too large"}'
                chunks.append(chunk)

        try:
            with urllib.request.urlopen(upstream_request, timeout=90.0) as response:
                status = response.status
                response_headers = response.headers
                within_limit, content = read_limited(response)
        except urllib.error.HTTPError as error:
            status = error.code
            response_headers = error.headers
            within_limit, content = read_limited(error)
        if not within_limit:
            return (
                413,
                {"content-type": "application/json; charset=utf-8"},
                content,
            )
        return (
            status,
            {
                name: value
                for name, value in response_headers.items()
                if name.lower() in _FORWARDED_RESPONSE_HEADERS
            },
            content,
        )

    def _port_is_open(self) -> bool:
        try:
            with socket.create_connection(
                ("127.0.0.1", self.settings.libretv_port),
                timeout=0.3,
            ):
                return True
        except OSError:
            return False
