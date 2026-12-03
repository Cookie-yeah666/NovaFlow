"""Provider defaults and model capability metadata for literature AI."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_TEXT_MODEL = "deepseek-flash"
DEEPSEEK_VISION_MODEL = "deepseek-flash"
DEEPSEEK_REASONING_MODEL = "deepseek-v4-pro"

CURRENT_PROVIDER_PRESETS = (
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "base_url": DEEPSEEK_BASE_URL,
        "openai_compatible": True,
        "recommended": True,
    },
    {
        "id": "custom",
        "label": "其他 OpenAI 兼容服务",
        "base_url": "",
        "openai_compatible": True,
        "recommended": False,
    },
)

MODEL_CATALOG: dict[str, dict[str, Any]] = {
    DEEPSEEK_TEXT_MODEL: {
        "id": DEEPSEEK_TEXT_MODEL,
        "label": "DeepSeek Flash",
        "text_input": True,
        "image_input": True,
        "reasoning": "balanced",
        "recommended_for": ["text", "vision"],
    },
    DEEPSEEK_REASONING_MODEL: {
        "id": DEEPSEEK_REASONING_MODEL,
        "label": "DeepSeek V4 Pro",
        "text_input": True,
        "image_input": False,
        "reasoning": "high",
        "recommended_for": ["text"],
    },
}

DOCUMENTATION_SOURCES = (
    "https://api-docs.deepseek.com/",
    "https://api-docs.deepseek.com/quick_start/pricing/",
    "https://api-docs.deepseek.com/api/list-models/",
)


def provider_presets() -> list[dict[str, Any]]:
    return deepcopy(list(CURRENT_PROVIDER_PRESETS))


def default_model_config(config_type: str) -> dict[str, Any]:
    if config_type == "vision":
        return {
            "provider": "DeepSeek",
            "provider_id": "deepseek",
            "base_url": DEEPSEEK_BASE_URL,
            "model": DEEPSEEK_VISION_MODEL,
            "capabilities": model_capabilities(
                DEEPSEEK_VISION_MODEL,
                provider="DeepSeek",
            ),
        }
    if config_type == "text":
        return {
            "provider": "DeepSeek",
            "provider_id": "deepseek",
            "base_url": DEEPSEEK_BASE_URL,
            "model": DEEPSEEK_TEXT_MODEL,
            "capabilities": model_capabilities(
                DEEPSEEK_TEXT_MODEL,
                provider="DeepSeek",
            ),
        }
    return {
        "provider": "Windows",
        "provider_id": "windows_media_ocr",
        "engine": "windows_media_ocr",
        "language": "zh-Hans-CN",
        "enabled": True,
    }


def model_capabilities(
    model: str,
    *,
    provider: str = "",
    base_url: str = "",
) -> dict[str, Any]:
    del provider, base_url
    clean = str(model or "").strip()
    known = MODEL_CATALOG.get(clean)
    if known is not None:
        return {
            **deepcopy(known),
            "capability_status": "known",
            "docs_verified": False,
            "source": "bundled_catalog_requires_network_verification",
        }
    return {
        "id": clean,
        "label": clean or "未命名模型",
        "text_input": True,
        "image_input": None,
        "reasoning": "unknown",
        "recommended_for": ["text"],
        "capability_status": "unknown",
        "docs_verified": False,
        "source": "manual_or_discovered",
        "warning": (
            "该模型的能力未在本地目录确认；视觉模型测试会以真实请求结果为准。"
        ),
    }


def model_supports_image(
    model: str,
    *,
    provider: str = "",
    base_url: str = "",
) -> bool | None:
    known = MODEL_CATALOG.get(str(model or "").strip())
    if known is not None:
        return bool(known["image_input"])
    normalized_provider = f"{provider} {base_url}".casefold()
    if "deepseek" in normalized_provider:
        return None
    return None


def catalog_payload() -> dict[str, Any]:
    return {
        "default_provider": "DeepSeek",
        "base_url": DEEPSEEK_BASE_URL,
        "text_model": DEEPSEEK_TEXT_MODEL,
        "vision_model": DEEPSEEK_VISION_MODEL,
        "presets": provider_presets(),
        "models": deepcopy(MODEL_CATALOG),
        "documentation_sources": list(DOCUMENTATION_SOURCES),
        "documentation_network_verified": False,
        "documentation_verification_note": (
            "Current environment could not reach the DeepSeek documentation "
            "host. Defaults follow the requested capability map but require "
            "revalidation when network access is available."
        ),
    }
