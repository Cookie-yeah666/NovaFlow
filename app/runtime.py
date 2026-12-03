from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.config import Settings


class RuntimeRole(StrEnum):
    CLOUD = "cloud"
    DESKTOP_LOCAL = "desktop-local"
    DEVELOPMENT = "development"


class RuntimeCapability(StrEnum):
    AGENT_EXECUTE = "agent_execute"
    LOCAL_TERMINAL = "local_terminal"
    SCIENCE_COMPUTE = "science_compute"
    RAW_FILE_STORAGE = "raw_file_storage"
    RUNTIME_INSTALL = "runtime_install"
    STRUCTURED_SYNC = "structured_sync"
    WEB_LIGHT_USE = "web_light_use"


def resolve_runtime_role(settings: Settings) -> RuntimeRole:
    if settings.runtime_role:
        return RuntimeRole(settings.runtime_role)
    if settings.is_production:
        return RuntimeRole.CLOUD
    return RuntimeRole.DEVELOPMENT


_LOCAL_ONLY_CAPABILITIES = {
    RuntimeCapability.SCIENCE_COMPUTE,
}


@dataclass(frozen=True)
class RuntimePolicy:
    role: RuntimeRole

    def capability(self, capability: RuntimeCapability | str) -> dict[str, Any]:
        key = RuntimeCapability(capability)
        allowed = self.role is not RuntimeRole.CLOUD or key not in _LOCAL_ONLY_CAPABILITIES
        reason = ""
        if not allowed:
            if key in {RuntimeCapability.AGENT_EXECUTE, RuntimeCapability.LOCAL_TERMINAL}:
                reason = "需要 NovaFlow Desktop"
            elif key is RuntimeCapability.SCIENCE_COMPUTE:
                reason = "科研计算在本机 Desktop 运行"
            elif key is RuntimeCapability.RAW_FILE_STORAGE:
                reason = "云端不保存项目原始文件"
            else:
                reason = "仅 Desktop 本地运行时支持"
        return {"allowed": allowed, "reason": reason}

    def status(self) -> dict[str, Any]:
        return {
            "role": self.role.value,
            "capabilities": {
                capability.value: self.capability(capability)
                for capability in RuntimeCapability
            },
        }

    def blocks(self, method: str, path: str) -> bool:
        if self.role is not RuntimeRole.CLOUD:
            return False
        normalized = path.rstrip("/") or "/"
        if normalized.startswith("/api/v1/science"):
            return not (
                method.upper() == "GET"
                and normalized in {
                    "/api/v1/science/capabilities",
                    "/api/v1/science/ocr/status",
                }
            )
        if normalized.endswith(
            (
                "/experiments/analyze",
                "/experiments/analyze-text",
                "/experiments/process",
            )
        ):
            return True
        if normalized.startswith("/api/v1/exambank/imports") and method.upper() != "GET":
            return True
        if normalized.startswith("/api/v1/exambank/ocr") and method.upper() != "GET":
            return True
        return False


class RuntimeRoleMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, policy: RuntimePolicy) -> None:
        super().__init__(app)
        self.policy = policy

    async def dispatch(self, request: Request, call_next):
        if self.policy.blocks(request.method, request.url.path):
            return JSONResponse(
                status_code=403,
                content={
                    "detail": {
                        "code": "desktop_required",
                        "message": "此功能需要 NovaFlow Desktop；云端不会执行本地命令或保存原始项目文件",
                    }
                },
            )
        return await call_next(request)
