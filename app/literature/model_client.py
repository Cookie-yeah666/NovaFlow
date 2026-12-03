"""OpenAI-compatible model client used by the literature domain.

Configuration is resolved from the in-app DPAPI-backed model center first and
then from environment variables or the local ``.env`` file. Keys are never
serialized to logs, HTTP responses, or frontend code.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import Settings
from app.literature.ai import LiteratureAI
from app.literature.errors import (
    LiteratureAIConfigurationError,
    LiteratureAITimeoutError,
    LiteratureAIUnavailableError,
)
from app.literature.model_settings import ModelConfigStore


VISION_PURPOSES = frozenset({"literature_image_analysis"})


@dataclass(frozen=True)
class ModelEndpoint:
    base_url: str
    api_key: str = field(repr=False)
    model: str
    timeout_seconds: float = 120.0
    max_input_chars: int = 120_000

    @property
    def configured(self) -> bool:
        return bool(self.base_url.strip() and self.api_key.strip() and self.model.strip())

    @property
    def chat_completions_url(self) -> str:
        base = self.base_url.strip().rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"


def _env_secret(*names: str) -> str:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def _text_endpoint(settings: Settings) -> ModelEndpoint:
    effective = ModelConfigStore(settings).effective("text")
    generic_key = _env_secret(
        "STUDYFORGE_LLM_API_KEY",
        "OPENAI_API_KEY",
        "DEEPSEEK_API_KEY",
        "DASHSCOPE_API_KEY",
    )
    return ModelEndpoint(
        base_url=str(effective.get("base_url", "")),
        api_key=str(effective.get("api_key", "") or generic_key),
        model=str(effective.get("model", "")),
        timeout_seconds=max(
            10.0,
            float(
                effective.get(
                    "timeout_seconds",
                    settings.literature_text_timeout_seconds,
                )
            ),
        ),
        max_input_chars=max(
            2_000,
            int(
                effective.get(
                    "max_input_chars",
                    settings.literature_text_max_input_chars,
                )
            ),
        ),
    )


def _vision_endpoint(settings: Settings) -> ModelEndpoint:
    effective = ModelConfigStore(settings).effective("vision")
    generic_key = _env_secret(
        "STUDYFORGE_VISION_API_KEY",
        "STUDYFORGE_LLM_API_KEY",
        "OPENAI_API_KEY",
        "DASHSCOPE_API_KEY",
    )
    return ModelEndpoint(
        base_url=str(effective.get("base_url", "")),
        api_key=str(effective.get("api_key", "") or generic_key),
        model=str(effective.get("model", "")),
        timeout_seconds=max(
            10.0,
            float(
                effective.get(
                    "timeout_seconds",
                    settings.literature_vision_timeout_seconds,
                )
            ),
        ),
        max_input_chars=max(
            2_000,
            int(
                effective.get(
                    "max_input_chars",
                    settings.literature_vision_max_input_chars,
                )
            ),
        ),
    )


def _message_text(messages: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for message in messages:
        content = message.get("content", "")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
    return "\n".join(parts)


def _content_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise LiteratureAIUnavailableError("模型返回格式异常")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LiteratureAIUnavailableError("模型没有返回候选结果")
    choice = choices[0]
    message = choice.get("message", {}) if isinstance(choice, dict) else {}
    content = message.get("content", "") if isinstance(message, dict) else ""
    if isinstance(content, list):
        content = "\n".join(
            str(item.get("text", ""))
            for item in content
            if isinstance(item, dict) and item.get("type") in {"text", "output_text"}
        )
    text = str(content or "").strip()
    if not text:
        raise LiteratureAIUnavailableError("模型返回了空内容")
    return text


class OpenAICompatibleChatClient:
    """Bounded JSON-based client for text and image-capable models."""

    def __init__(
        self,
        text: ModelEndpoint,
        vision: ModelEndpoint,
        *,
        concurrency: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.text = text
        self.vision = vision
        self.transport = transport
        limit = max(1, int(concurrency))
        self._text_slots = threading.BoundedSemaphore(limit)
        self._vision_slots = threading.BoundedSemaphore(limit)

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> "OpenAICompatibleChatClient":
        return cls(
            _text_endpoint(settings),
            _vision_endpoint(settings),
            concurrency=settings.literature_model_concurrency,
            transport=transport,
        )

    @property
    def configured(self) -> bool:
        return self.text.configured or self.vision.configured

    @property
    def vision_configured(self) -> bool:
        return self.vision.configured

    def public_status(self) -> dict[str, Any]:
        return {
            "text": {
                "configured": self.text.configured,
                "model": self.text.model if self.text.configured else "",
                "base_url_host": _host(self.text.base_url),
                "timeout_seconds": self.text.timeout_seconds,
                "max_input_chars": self.text.max_input_chars,
            },
            "vision": {
                "configured": self.vision.configured,
                "model": self.vision.model if self.vision.configured else "",
                "base_url_host": _host(self.vision.base_url),
                "timeout_seconds": self.vision.timeout_seconds,
                "max_input_chars": self.vision.max_input_chars,
            },
        }

    def list_models(self, *, vision: bool = False) -> list[dict[str, Any]]:
        endpoint = self.vision if vision else self.text
        if not endpoint.configured:
            raise LiteratureAIConfigurationError(
                detail={"component": "vision" if vision else "text"}
            )
        base = endpoint.base_url.strip().rstrip("/")
        if base.endswith("/chat/completions"):
            base = base.removesuffix("/chat/completions")
        url = f"{base}/models"
        slots = self._vision_slots if vision else self._text_slots
        with slots:
            try:
                with httpx.Client(
                    timeout=httpx.Timeout(
                        min(45.0, endpoint.timeout_seconds),
                        connect=15.0,
                    ),
                    transport=self.transport,
                ) as client:
                    response = client.get(
                        url,
                        headers={
                            "Authorization": f"Bearer {endpoint.api_key}",
                            "Accept": "application/json",
                        },
                    )
            except httpx.TimeoutException as exc:
                raise LiteratureAITimeoutError(
                    detail={"operation": "list_models"}
                ) from exc
            except httpx.HTTPError as exc:
                raise LiteratureAIUnavailableError(
                    "无法连接模型列表接口",
                    detail={"error_type": type(exc).__name__},
                ) from exc
        if response.status_code >= 400:
            detail: dict[str, Any] = {"status_code": response.status_code}
            try:
                body = response.json()
                error = body.get("error") if isinstance(body, dict) else None
                if isinstance(error, dict):
                    detail["provider_error"] = str(
                        error.get("message", "")
                    )[:500]
            except (ValueError, json.JSONDecodeError):
                pass
            raise LiteratureAIUnavailableError(
                "模型列表接口返回错误",
                detail=detail,
            )
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise LiteratureAIInvalidResponseError() from exc
        items = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise LiteratureAIInvalidResponseError()
        models: list[dict[str, Any]] = []
        for item in items:
            if isinstance(item, str):
                model_id = item.strip()
            elif isinstance(item, dict):
                model_id = str(item.get("id") or "").strip()
            else:
                model_id = ""
            if model_id:
                models.append({"id": model_id})
        return models

    def chat(
        self,
        owner_id: str,
        messages: list[dict[str, Any]],
        *,
        purpose: str,
        max_tokens: int = 1600,
        timeout_seconds: float = 120,
    ) -> dict[str, Any]:
        del owner_id  # Owner isolation is enforced by the literature store.
        visual = purpose in VISION_PURPOSES
        endpoint = self.vision if visual else self.text
        if not endpoint.configured:
            raise LiteratureAIConfigurationError(
                detail={"component": "vision" if visual else "text"}
            )

        text_input = _message_text(messages)
        if not visual and len(text_input) > endpoint.max_input_chars:
            raise LiteratureAIUnavailableError(
                "模型输入超过配置上限",
                detail={
                    "input_chars": len(text_input),
                    "max_input_chars": endpoint.max_input_chars,
                },
            )

        request_timeout = max(
            5.0,
            min(
                endpoint.timeout_seconds,
                float(timeout_seconds or endpoint.timeout_seconds),
            ),
        )
        payload = {
            "model": endpoint.model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": max(1, int(max_tokens)),
        }
        slots = self._vision_slots if visual else self._text_slots
        with slots:
            try:
                with httpx.Client(
                    timeout=httpx.Timeout(
                        request_timeout,
                        connect=min(15.0, request_timeout),
                        pool=10.0,
                    ),
                    transport=self.transport,
                ) as client:
                    response = client.post(
                        endpoint.chat_completions_url,
                        headers={
                            "Authorization": f"Bearer {endpoint.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
            except httpx.TimeoutException as exc:
                raise LiteratureAITimeoutError(
                    detail={"timeout_seconds": request_timeout}
                ) from exc
            except httpx.HTTPError as exc:
                raise LiteratureAIUnavailableError(
                    "无法连接模型服务",
                    detail={"error_type": type(exc).__name__},
                ) from exc

        if response.status_code >= 400:
            detail: dict[str, Any] = {"status_code": response.status_code}
            try:
                body = response.json()
                error = body.get("error") if isinstance(body, dict) else None
                if isinstance(error, dict):
                    detail["provider_error"] = str(error.get("message", ""))[:500]
            except (ValueError, json.JSONDecodeError):
                pass
            raise LiteratureAIUnavailableError("模型服务返回错误", detail=detail)
        return {"text": _content_text(response.json())}


def build_literature_ai(settings: Settings) -> LiteratureAI:
    model_settings = ModelConfigStore(settings)
    model_settings.apply_runtime_environment()
    text_config = model_settings.effective("text")
    vision_config = model_settings.effective("vision")
    client = OpenAICompatibleChatClient.from_settings(settings)
    return LiteratureAI(
        client if client.text.configured else None,
        vision_client=client if client.vision.configured else None,
        provider_name=str(
            text_config.get("provider")
            or vision_config.get("provider")
            or "openai-compatible"
        ),
        model_name=client.text.model if client.text.configured else "",
        vision_model_name=client.vision.model if client.vision.configured else "",
    )


def build_literature_ai_from_credentials(
    settings: Settings,
    credentials: dict[str, str],
) -> LiteratureAI:
    """Use the single active model profile for text, image and OCR assistance."""
    endpoint = ModelEndpoint(
        base_url=str(credentials.get("base_url") or ""),
        api_key=str(credentials.get("api_key") or ""),
        model=str(credentials.get("model") or ""),
        timeout_seconds=max(
            10.0,
            float(settings.literature_vision_timeout_seconds),
        ),
        max_input_chars=max(
            2_000,
            int(settings.literature_vision_max_input_chars),
        ),
    )
    if not endpoint.configured:
        return LiteratureAI(None)
    client = OpenAICompatibleChatClient(
        endpoint,
        endpoint,
        concurrency=settings.literature_model_concurrency,
    )
    return LiteratureAI(
        client,
        vision_client=client,
        provider_name="unified-model-settings",
        model_name=endpoint.model,
        vision_model_name=endpoint.model,
    )


def _host(value: str) -> str:
    if not value:
        return ""
    try:
        return httpx.URL(value).host
    except (TypeError, ValueError):
        return ""
