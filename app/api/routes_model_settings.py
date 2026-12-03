"""Secure machine-local model configuration API for NovaFlow."""

from __future__ import annotations

import base64
import io
import time
from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.routes_literature import get_literature_service
from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.config import get_settings
from app.literature.documents import _ocr_page_image, ocr_health
from app.literature.model_client import (
    OpenAICompatibleChatClient,
    build_literature_ai,
)
from app.literature.model_settings import ModelConfigStore
from app.literature.provider_catalog import (
    DEEPSEEK_BASE_URL,
    DEEPSEEK_TEXT_MODEL,
    DEEPSEEK_VISION_MODEL,
    model_capabilities,
    model_supports_image,
)
from app.literature.service import LiteratureService


router = APIRouter(prefix="/settings/models", tags=["Model settings"])


class TextModelConfig(BaseModel):
    provider: str = Field(default="DeepSeek", max_length=80)
    base_url: str = Field(default=DEEPSEEK_BASE_URL, max_length=1000)
    api_key: str = Field(default="", max_length=400)
    model: str = Field(default=DEEPSEEK_TEXT_MODEL, max_length=200)
    timeout_seconds: float = Field(default=120, ge=5, le=600)
    max_input_chars: int = Field(default=120_000, ge=2_000, le=1_000_000)
    enabled: bool = True


class VisionModelConfig(BaseModel):
    provider: str = Field(default="DeepSeek", max_length=80)
    base_url: str = Field(default=DEEPSEEK_BASE_URL, max_length=1000)
    api_key: str = Field(default="", max_length=400)
    model: str = Field(default=DEEPSEEK_VISION_MODEL, max_length=200)
    timeout_seconds: float = Field(default=120, ge=5, le=600)
    max_input_chars: int = Field(default=120_000, ge=2_000, le=1_000_000)
    enabled: bool = True


class OCRConfig(BaseModel):
    engine: Literal["windows_media_ocr", "paddleocr", "tesseract"] = (
        "windows_media_ocr"
    )
    language: str = Field(default="zh-Hans-CN", max_length=40)
    enabled: bool = True
    timeout_seconds: float = Field(default=90, ge=5, le=600)


def _store() -> ModelConfigStore:
    return ModelConfigStore(get_settings())


def _owner(user: AuthUser) -> str:
    return user.student_id or user.user_id


def _validate_http_url(value: str) -> str:
    clean = value.strip().rstrip("/")
    parsed = urlparse(clean)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(
            400,
            detail={
                "code": "invalid_model_base_url",
                "message": "Base URL 必须是以 http:// 或 https:// 开头的有效地址",
            },
        )
    return clean


def _save_and_reconfigure(
    config_type: str,
    values: dict[str, Any],
    service: LiteratureService,
) -> dict[str, Any]:
    store = _store()
    existing = store.effective(config_type)
    if config_type in {"text", "vision"}:
        if values.get("enabled", True):
            base_url = _validate_http_url(
                str(values.get("base_url") or existing.get("base_url") or "")
            )
            values["base_url"] = base_url
            if not values.get("model") and existing.get("model"):
                values["model"] = existing["model"]
            if not values.get("model"):
                raise HTTPException(
                    400,
                    detail={
                        "code": "model_name_missing",
                        "message": "必须填写模型名称",
                    },
                )
            if not values.get("api_key") and not existing.get("api_key"):
                raise HTTPException(
                    400,
                    detail={
                        "code": "api_key_missing",
                        "message": "首次保存必须填写 API Key",
                    },
                )
            if config_type == "vision":
                image_support = model_supports_image(
                    str(values.get("model") or ""),
                    provider=str(values.get("provider") or ""),
                    base_url=str(values.get("base_url") or ""),
                )
                if image_support is False:
                    raise HTTPException(
                        400,
                        detail={
                            "code": "vision_model_unsupported",
                            "message": (
                                "该模型不支持图像输入，不能保存为视觉模型。"
                            ),
                        },
                    )
    store.update_section(config_type, values)
    settings = get_settings()
    if not service.ai.provider_name.startswith("virtual-preview"):
        service.reconfigure_ai(build_literature_ai(settings))
    return store.public()


def _error_detail(exc: BaseException) -> dict[str, Any]:
    code = getattr(exc, "code", "model_connection_failed")
    message = getattr(exc, "message", None) or str(exc)
    detail = getattr(exc, "detail", None)
    provider_error = ""
    if isinstance(detail, dict):
        provider_error = str(detail.get("provider_error", ""))
    return {
        "code": code,
        "message": message or "模型连接失败",
        "provider_error": provider_error[:500],
    }


@router.get("")
def get_model_settings(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    del user
    payload = _store().public()
    health = ocr_health()
    payload["sections"]["ocr"]["health"] = health
    payload["sections"]["ocr"]["available"] = (
        health.get("status") != "OCR_UNAVAILABLE"
    )
    payload["sections"]["ocr"]["engine"] = (
        payload["sections"]["ocr"].get("engine")
        or health.get("preferred_engine", "")
    )
    payload["sections"]["ocr"]["configured"] = bool(
        payload["sections"]["ocr"]["available"]
    )
    payload["scope"] = "machine_local"
    payload["api_key_exposed"] = False
    return payload


@router.get("/discover/{config_type}")
def discover_models(
    config_type: Literal["text", "vision"],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    del user
    settings = get_settings()
    store = ModelConfigStore(settings)
    effective = store.effective(config_type)
    if not (
        effective.get("base_url")
        and effective.get("api_key")
        and effective.get("model")
    ):
        raise HTTPException(
            400,
            detail={
                "code": f"{config_type}_model_not_configured",
                "message": "请先保存 API Key、Base URL 和模型名称，再获取模型列表。",
            },
        )
    client = OpenAICompatibleChatClient.from_settings(settings)
    models = client.list_models(vision=config_type == "vision")
    return {
        "config_type": config_type,
        "base_url": effective.get("base_url"),
        "models": [
            {
                **item,
                "capabilities": model_capabilities(
                    item["id"],
                    provider=str(effective.get("provider") or ""),
                    base_url=str(effective.get("base_url") or ""),
                ),
            }
            for item in models
        ],
        "docs_network_verified": False,
        "real_call": True,
    }


@router.put("/text")
def save_text_model(
    payload: TextModelConfig,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict[str, Any]:
    del user
    return _save_and_reconfigure(
        "text",
        payload.model_dump(),
        service,
    )


@router.put("/vision")
def save_vision_model(
    payload: VisionModelConfig,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict[str, Any]:
    del user
    return _save_and_reconfigure(
        "vision",
        payload.model_dump(),
        service,
    )


@router.put("/ocr")
def save_ocr_config(
    payload: OCRConfig,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict[str, Any]:
    del user
    return _save_and_reconfigure(
        "ocr",
        payload.model_dump(),
        service,
    )


@router.delete("/{config_type}")
def delete_model_config(
    config_type: Literal["text", "vision", "ocr"],
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict[str, Any]:
    del user
    store = _store()
    store.delete(config_type)
    if not service.ai.provider_name.startswith("virtual-preview"):
        service.reconfigure_ai(build_literature_ai(get_settings()))
    return store.public()


@router.post("/vision/use-text")
def use_text_config_for_vision(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict[str, Any]:
    del user
    store = _store()
    text = store.effective("text")
    if not (
        text.get("base_url")
        and text.get("api_key")
        and text.get("model")
    ):
        raise HTTPException(
            400,
            detail={
                "code": "text_model_not_configured",
                "message": "请先完成文本模型配置。",
            },
        )
    if model_supports_image(
        str(text.get("model") or ""),
        provider=str(text.get("provider") or ""),
        base_url=str(text.get("base_url") or ""),
    ) is False:
        raise HTTPException(
            400,
            detail={
                "code": "vision_model_unsupported",
                "message": "当前文本模型不支持图像输入。",
            },
        )
    store.update_section(
        "vision",
        {
            "provider": text.get("provider") or "DeepSeek",
            "base_url": text.get("base_url"),
            "api_key": text.get("api_key"),
            "model": text.get("model"),
            "timeout_seconds": text.get("timeout_seconds", 120),
            "max_input_chars": text.get("max_input_chars", 120_000),
            "enabled": True,
        },
    )
    service.reconfigure_ai(build_literature_ai(get_settings()))
    return store.public()


@router.post("/text/test")
def test_text_model(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict[str, Any]:
    owner = _owner(user)
    ai = build_literature_ai(get_settings())
    client = ai.client
    if client is None:
        raise HTTPException(
            400,
            detail={
                "code": "text_model_not_configured",
                "message": "文本模型尚未配置",
            },
        )
    started = time.monotonic()
    try:
        result = client.chat(
            owner,
            [{"role": "user", "content": "只回复两个字：正常"}],
            purpose="literature_context_lookup",
            max_tokens=16,
            timeout_seconds=30,
        )
        reply = str(result.get("text") or "").strip()
        if not reply:
            raise RuntimeError("模型返回空内容")
        latency = round((time.monotonic() - started) * 1000)
        _store().record_test("text", ok=True, message=reply[:200])
        return {
            "ok": True,
            "provider": ai.provider_name,
            "model": ai.model_name,
            "latency_ms": latency,
            "reply": reply[:80],
            "real_call": True,
            "tested_at": datetime.now().astimezone().isoformat(
                timespec="seconds"
            ),
        }
    except Exception as exc:  # noqa: BLE001
        detail = _error_detail(exc)
        _store().record_test("text", ok=False, message=detail["message"])
        raise HTTPException(400, detail=detail) from exc


@router.post("/vision/test")
def test_vision_model(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict[str, Any]:
    owner = _owner(user)
    settings = get_settings()
    effective = ModelConfigStore(settings).effective("vision")
    if model_supports_image(
        str(effective.get("model") or ""),
        provider=str(effective.get("provider") or ""),
        base_url=str(effective.get("base_url") or ""),
    ) is False:
        raise HTTPException(
            400,
            detail={
                "code": "vision_model_unsupported",
                "message": "当前模型不支持图像输入，请改用 deepseek-flash。",
            },
        )
    ai = build_literature_ai(settings)
    client = ai.vision_client
    if client is None:
        raise HTTPException(
            400,
            detail={
                "code": "vision_model_not_configured",
                "message": "视觉模型尚未配置",
            },
        )
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (320, 180), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 30, 130, 120), outline="black", width=3)
    draw.text((35, 65), "INPUT", fill="black")
    draw.line((130, 75, 210, 75), fill="black", width=3)
    draw.polygon([(210, 68), (230, 75), (210, 82)], fill="black")
    draw.text((225, 64), "OUTPUT", fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    image_url = (
        "data:image/png;base64,"
        + base64.b64encode(buffer.getvalue()).decode("ascii")
    )
    started = time.monotonic()
    try:
        result = client.chat(
            owner,
            [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "识别测试图片：INPUT 通过箭头指向 OUTPUT。"
                                "只回复你实际看到的文字。"
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": image_url},
                        },
                    ],
                }
            ],
            purpose="literature_image_analysis",
            max_tokens=32,
            timeout_seconds=45,
        )
        reply = str(result.get("text") or "").strip()
        if not reply:
            raise RuntimeError("视觉模型返回空内容")
        latency = round((time.monotonic() - started) * 1000)
        _store().record_test("vision", ok=True, message=reply[:200])
        return {
            "ok": True,
            "provider": ai.vision_provider_name,
            "model": ai.vision_model_name,
            "latency_ms": latency,
            "reply": reply[:100],
            "real_call": True,
            "tested_at": datetime.now().astimezone().isoformat(
                timespec="seconds"
            ),
        }
    except Exception as exc:  # noqa: BLE001
        detail = _error_detail(exc)
        _store().record_test("vision", ok=False, message=detail["message"])
        raise HTTPException(400, detail=detail) from exc


@router.post("/ocr/test")
def test_ocr_config(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    del user
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1200, 260), "white")
    draw = ImageDraw.Draw(image)
    font_path = "C:/Windows/Fonts/arial.ttf"
    try:
        font = ImageFont.truetype(font_path, 42)
    except OSError:
        font = ImageFont.load_default()
    draw.text((50, 60), "NovaFlow OCR 2026", font=font, fill="black")
    draw.text((50, 140), "Accuracy 91.7%", font=font, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    result = _ocr_page_image(buffer.getvalue())
    if result is None:
        message = "OCR 引擎未能识别测试图片"
        _store().record_test("ocr", ok=False, message=message)
        raise HTTPException(
            400,
            detail={"code": "ocr_test_failed", "message": message},
        )
    text = str(result.get("text") or "").strip()
    if not text:
        message = "OCR 引擎返回空文本"
        _store().record_test("ocr", ok=False, message=message)
        raise HTTPException(
            400,
            detail={"code": "ocr_empty_result", "message": message},
        )
    _store().record_test("ocr", ok=True, message=text[:200])
    return {
        "ok": True,
        "engine": result.get("engine"),
        "language": result.get("language"),
        "text": text[:300],
        "confidence": result.get("confidence"),
        "confidence_available": result.get("confidence_available", True),
        "real_call": True,
        "tested_at": datetime.now().astimezone().isoformat(
            timespec="seconds"
        ),
    }
