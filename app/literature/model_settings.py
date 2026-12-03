"""Secure, machine-local model configuration for the literature module."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import Settings
from app.learning.secrets import protect, unprotect
from app.literature.provider_catalog import (
    catalog_payload,
    default_model_config,
    model_capabilities,
)


CONFIG_TYPES = ("text", "vision", "ocr")
CONFIG_VERSION = 1
OCR_ENV_NAMES = (
    "STUDYFORGE_PREFERRED_OCR_ENGINE",
    "STUDYFORGE_WINDOWS_OCR_LANGUAGE",
    "STUDYFORGE_OCR_TIMEOUT_SECONDS",
)
INITIAL_OCR_ENV = {name: os.environ.get(name) for name in OCR_ENV_NAMES}
_CONFIG_LOCK = threading.RLock()


def _mask(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return f"{key[:3]}****{key[-4:]}"


class ModelConfigStore:
    """Store the complete configuration as one DPAPI-protected payload."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.data_dir / "literature_model_settings.dpapi.json"

    def _empty(self) -> dict[str, Any]:
        return {
            "version": CONFIG_VERSION,
            "updated_at": "",
            "sections": {},
        }

    def load(self) -> dict[str, Any]:
        with _CONFIG_LOCK:
            if not self.path.is_file():
                return self._empty()
            try:
                envelope = json.loads(self.path.read_text(encoding="utf-8"))
                payload = json.loads(unprotect(envelope["ciphertext"]))
                if not isinstance(payload, dict):
                    return self._empty()
                payload.setdefault("version", CONFIG_VERSION)
                payload.setdefault("sections", {})
                return payload
            except Exception:
                return self._empty()

    def save(self, payload: dict[str, Any]) -> None:
        with _CONFIG_LOCK:
            payload = deepcopy(payload)
            payload["version"] = CONFIG_VERSION
            payload["updated_at"] = datetime.now().astimezone().isoformat(
                timespec="seconds"
            )
            ciphertext = protect(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            )
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=self.path.parent,
                    prefix=f".{self.path.name}.",
                    suffix=".tmp",
                    delete=False,
                ) as temporary:
                    temporary_path = Path(temporary.name)
                    json.dump(
                        {
                            "version": CONFIG_VERSION,
                            "ciphertext": ciphertext,
                        },
                        temporary,
                        ensure_ascii=False,
                        indent=2,
                    )
                    temporary.flush()
                    os.fsync(temporary.fileno())
                os.replace(temporary_path, self.path)
                temporary_path = None
            finally:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)

    def section(self, config_type: str) -> dict[str, Any]:
        return deepcopy(self.load().get("sections", {}).get(config_type, {}))

    def update_section(
        self,
        config_type: str,
        values: dict[str, Any],
        *,
        clear: bool = False,
    ) -> dict[str, Any]:
        if config_type not in CONFIG_TYPES:
            raise ValueError("不支持的模型配置类型")
        with _CONFIG_LOCK:
            payload = self.load()
            sections = payload.setdefault("sections", {})
            if clear:
                sections.pop(config_type, None)
                self.save(payload)
                return {}
            existing = sections.get(config_type, {})
            incoming = {
                key: value
                for key, value in values.items()
                if value is not None
            }
            if not incoming.get("api_key"):
                incoming.pop("api_key", None)
            api_key = str(incoming.pop("api_key", "")).strip()
            merged = {
                **existing,
                **incoming,
                "updated_at": datetime.now().astimezone().isoformat(
                    timespec="seconds"
                ),
            }
            if api_key:
                merged["api_key"] = api_key
                merged["key_mask"] = _mask(api_key)
            merged.setdefault(
                "key_mask",
                _mask(str(merged.get("api_key", ""))),
            )
            sections[config_type] = merged
            self.save(payload)
            self.apply_runtime_environment()
            return deepcopy(merged)

    def delete(self, config_type: str) -> None:
        self.update_section(config_type, {}, clear=True)

    def apply_runtime_environment(self) -> None:
        sections = self.load().get("sections", {})
        for name in OCR_ENV_NAMES:
            original = INITIAL_OCR_ENV.get(name)
            if original is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = original
        ocr = sections.get("ocr", {})
        if ocr.get("enabled", True):
            if ocr.get("engine"):
                os.environ["STUDYFORGE_PREFERRED_OCR_ENGINE"] = str(
                    ocr["engine"]
                )
            if ocr.get("language"):
                os.environ["STUDYFORGE_WINDOWS_OCR_LANGUAGE"] = str(
                    ocr["language"]
                )
            if ocr.get("timeout_seconds") is not None:
                os.environ["STUDYFORGE_OCR_TIMEOUT_SECONDS"] = str(
                    ocr["timeout_seconds"]
                )

    def effective(self, config_type: str) -> dict[str, Any]:
        saved = self.section(config_type)
        if saved:
            if not saved.get("enabled", True):
                return {
                    **saved,
                    "enabled": False,
                    "source": "user_disabled",
                }
            if config_type == "ocr":
                if saved.get("engine"):
                    return {**saved, "source": "user_config"}
            elif (
                saved.get("base_url")
                and saved.get("api_key")
                and saved.get("model")
            ):
                return {**saved, "source": "user_config"}
        if config_type == "text":
            base_url = (
                self.settings.literature_text_base_url
                or self.settings.learning_vision_base_url
            )
            api_key = (
                self.settings.literature_text_api_key
                or self.settings.learning_vision_api_key
            )
            model = (
                self.settings.literature_text_model
                or self.settings.learning_vision_model
            )
            timeout = self.settings.literature_text_timeout_seconds
            max_input = self.settings.literature_text_max_input_chars
        elif config_type == "vision":
            base_url = (
                self.settings.literature_vision_base_url
                or self.settings.learning_vision_base_url
            )
            api_key = (
                self.settings.literature_vision_api_key
                or self.settings.learning_vision_api_key
            )
            model = (
                self.settings.literature_vision_model
                or self.settings.learning_vision_model
            )
            timeout = self.settings.literature_vision_timeout_seconds
            max_input = self.settings.literature_vision_max_input_chars
        else:
            return {
                "engine": os.environ.get(
                    "STUDYFORGE_PREFERRED_OCR_ENGINE",
                    "",
                ),
                "language": os.environ.get(
                    "STUDYFORGE_WINDOWS_OCR_LANGUAGE",
                    "zh-Hans-CN",
                ),
                "enabled": True,
                "timeout_seconds": float(
                    os.environ.get("STUDYFORGE_OCR_TIMEOUT_SECONDS", "90")
                ),
                "source": "environment",
            }
        if base_url and api_key and model:
            return {
                "provider": "openai-compatible",
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
                "timeout_seconds": timeout,
                "max_input_chars": max_input,
                "enabled": True,
                "key_mask": _mask(api_key),
                "source": "environment",
            }
        return {"enabled": False, "source": "not_configured"}

    def public(self) -> dict[str, Any]:
        sections = self.load().get("sections", {})
        result: dict[str, Any] = {
            "storage": {
                "path": str(self.path),
                "kind": "windows_dpapi",
                "plaintext_key_stored": False,
            },
            "sections": {},
            "provider_catalog": catalog_payload(),
        }
        for config_type in CONFIG_TYPES:
            effective = self.effective(config_type)
            defaults = default_model_config(config_type)
            public = {
                key: value
                for key, value in effective.items()
                if key != "api_key"
            }
            for key, value in defaults.items():
                public.setdefault(key, value)
            if config_type != "ocr":
                public["capabilities"] = model_capabilities(
                    str(public.get("model") or ""),
                    provider=str(public.get("provider") or ""),
                    base_url=str(public.get("base_url") or ""),
                )
            public["configured"] = bool(
                effective.get("base_url")
                and effective.get("api_key")
                and effective.get("model")
                if config_type != "ocr"
                else effective.get("engine")
            )
            public["has_api_key"] = bool(effective.get("api_key"))
            public["key_masked"] = effective.get("key_mask") or _mask(
                str(effective.get("api_key", ""))
            )
            stored = sections.get(config_type, {})
            public["stored"] = bool(stored)
            public["test_status"] = stored.get("test_status", "not_tested")
            public["last_test_at"] = stored.get("last_test_at", "")
            public["last_test_error"] = stored.get("last_test_error", "")
            result["sections"][config_type] = public
        return result

    def record_test(
        self,
        config_type: str,
        *,
        ok: bool,
        message: str,
    ) -> None:
        with _CONFIG_LOCK:
            payload = self.load()
            section = payload.setdefault("sections", {}).setdefault(
                config_type,
                {},
            )
            section["test_status"] = "ok" if ok else "error"
            section["last_test_at"] = datetime.now().astimezone().isoformat(
                timespec="seconds"
            )
            section["last_test_error"] = "" if ok else message[:1000]
            self.save(payload)

