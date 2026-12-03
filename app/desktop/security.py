from __future__ import annotations

import hmac
import re
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.desktop.resource_urls import valid_runtime_signature


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_SIGNED_RESOURCE_PATH = re.compile(
    r"^/api/v1/(?:"
    r"library/documents/[^/]+/(?:assets|pages)/[^/]+"
    r"|literature/papers/[^/]+/(?:assets|pages|file|original)"
    r")/?$"
)


def _host_without_port(value: str) -> str:
    text = str(value or "").strip().lower()
    if text.startswith("["):
        end = text.find("]")
        return text[1:end] if end >= 0 else text
    return text.rsplit(":", 1)[0] if text.count(":") == 1 else text


def _allowed_origin(origin: str, request: Request) -> bool:
    if not origin:
        return True
    if origin in {"tauri://localhost", "https://tauri.localhost"}:
        return True
    parsed = urlsplit(origin)
    if parsed.scheme != "http" or parsed.hostname not in _LOOPBACK_HOSTS:
        return False
    request_port = request.url.port or (80 if request.url.scheme == "http" else 443)
    return parsed.port in {None, request_port}


class LocalRuntimeSecurityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, token: str) -> None:
        super().__init__(app)
        self.token = str(token or "")

    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith("/api/v1/"):
            return await call_next(request)
        host = _host_without_port(request.headers.get("host", ""))
        if host not in _LOOPBACK_HOSTS:
            return JSONResponse(
                status_code=403,
                content={"detail": {"code": "local_host_rejected", "message": "本地服务只接受 loopback Host"}},
            )
        origin = request.headers.get("origin", "")
        if not _allowed_origin(origin, request):
            return JSONResponse(
                status_code=403,
                content={"detail": {"code": "local_origin_rejected", "message": "请求来源不受信任"}},
            )
        if request.method.upper() == "OPTIONS":
            return await call_next(request)
        supplied = request.headers.get("x-studyforge-runtime-token", "")
        if (
            request.method.upper() in {"GET", "HEAD"}
            and _SIGNED_RESOURCE_PATH.match(request.url.path)
            and valid_runtime_signature(
                request.url.path,
                self.token,
                request.query_params.get("exp"),
                request.query_params.get("sig"),
            )
        ):
            return await call_next(request)
        if not self.token or not hmac.compare_digest(supplied, self.token):
            return JSONResponse(
                status_code=401,
                content={"detail": {"code": "runtime_token_required", "message": "缺少本地 Runtime 令牌"}},
            )
        if (
            request.method.upper() in _MUTATING_METHODS
            and request.headers.get("x-studyforge-runtime-request") != "1"
        ):
            return JSONResponse(
                status_code=403,
                content={"detail": {"code": "csrf_marker_required", "message": "写请求缺少本地安全标记"}},
            )
        return await call_next(request)
