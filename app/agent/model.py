from __future__ import annotations

import json
import base64
import time
from typing import Any, Callable

import httpx

from app.config import get_settings


class AgentModelGateway:
    """Small model gateway that reuses NovaFlow's encrypted model profile."""

    def __init__(self, learning_service: Any) -> None:
        self.learning_service = learning_service

    def credentials(self, owner_id: str) -> dict[str, str] | None:
        return self.learning_service.credentials(owner_id)

    def complete(
        self,
        owner_id: str,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 2400,
        timeout_seconds: float = 120,
    ) -> str:
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("请先配置并测试一个可用模型")
        try:
            return self.learning_service._chat(
                credentials,
                messages=messages,
                max_tokens=max_tokens,
                timeout_seconds=timeout_seconds,
            ).strip()
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"模型调用失败：{exc}") from exc

    def stream_chunks(
        self,
        content: str,
        on_chunk: Callable[[str], None],
        *,
        chunk_size: int = 48,
    ) -> None:
        """Deliver a finalized answer progressively over the persisted event stream."""
        text = str(content or "")
        for index in range(0, len(text), chunk_size):
            on_chunk(text[index:index + chunk_size])
            time.sleep(0.008)

    def inspect_image(
        self,
        owner_id: str,
        *,
        image_data: bytes,
        mime_type: str,
        prompt: str,
    ) -> str:
        credentials = self.credentials(owner_id)
        if credentials is None:
            raise ValueError("请先配置支持图片输入的模型")
        encoded = base64.b64encode(image_data).decode("ascii")
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": prompt or "请准确描述图片中的文字、结构、图表和关键信息。",
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{encoded}",
                        },
                    },
                ],
            }
        ]
        try:
            return self.learning_service._chat(
                credentials,
                messages=messages,
                max_tokens=1800,
                timeout_seconds=120,
            ).strip()
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"图片理解失败：{exc}") from exc


class HttpMcpClient:
    def __init__(self, url: str, headers: dict[str, str] | None = None) -> None:
        self.url = url
        self.headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            **(headers or {}),
        }
        self._request_id = 0

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._request_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
            "params": params or {},
        }
        with httpx.Client(timeout=30, follow_redirects=False) as client:
            response = client.post(self.url, headers=self.headers, json=payload)
            response.raise_for_status()
            content_type = response.headers.get("content-type", "")
            if "text/event-stream" in content_type:
                for line in response.text.splitlines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    data = json.loads(raw)
                    if data.get("id") == self._request_id:
                        return data
                raise ValueError("MCP 响应缺少匹配的 JSON-RPC 结果")
            data = response.json()
        if data.get("error"):
            raise ValueError(data["error"].get("message") or "MCP 调用失败")
        return data.get("result") or {}

    def initialize(self) -> dict[str, Any]:
        try:
            return self._rpc(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {
                        "name": "NovaFlow",
                        "version": get_settings().app_version,
                    },
                },
            )
        except Exception:
            # Some minimal servers expose tools/list without initialize.
            return {}

    def list_tools(self) -> list[dict[str, Any]]:
        result = self._rpc("tools/list", {})
        tools = result.get("tools", [])
        return tools if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._rpc("tools/call", {"name": name, "arguments": arguments})
