from __future__ import annotations

import secrets
from collections.abc import Callable

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.api.routes_cloud_auth import ACCESS_COOKIE
from app.auth.cloud_service import CloudAuthError, CloudAuthService
from app.auth.local_store import LocalAccountStore
from app.auth.models import AuthUser
from app.experience.store import ExperienceStore


def _is_media_proxy_path(path: str) -> bool:
    return path == "/api/proxy" or path.startswith("/api/proxy/") or path in {
        "/api/live/stream",
    } or path.startswith("/api/live/stream/")


def _requires_cloud_identity(path: str) -> bool:
    if _is_media_proxy_path(path):
        return True
    if not path.startswith("/api/v1/"):
        return False
    return not (
        path.startswith("/api/v1/auth/")
        or path in {
            "/api/v1/health",
            "/api/v1/runtime/status",
            "/api/v1/desktop/releases",
        }
    )


class ExperienceSessionMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        store: ExperienceStore,
        account_store: LocalAccountStore | None = None,
        account_store_factory: Callable[[], LocalAccountStore] | None = None,
        cloud_auth_enabled: bool = False,
        cloud_service_provider: Callable[[], CloudAuthService | None] | None = None,
        *,
        secure: bool = False,
    ) -> None:
        super().__init__(app)
        self.store = store
        self.account_store = account_store
        self.account_store_factory = account_store_factory
        self.cloud_auth_enabled = cloud_auth_enabled
        self.cloud_service_provider = cloud_service_provider
        self.secure = secure

    async def dispatch(self, request: Request, call_next):
        sid = request.cookies.get("studyforge_sid")
        session_token = request.cookies.get("studyforge_session")
        request.state.session_token = session_token
        new_sid = sid is None
        if new_sid:
            sid = secrets.token_urlsafe(24)
        request.state.auth_source = "experience"

        if self.cloud_auth_enabled and _requires_cloud_identity(request.url.path):
            access_token = request.cookies.get(ACCESS_COOKIE, "")
            if not access_token:
                return JSONResponse(
                    status_code=401,
                    content={
                        "detail": {
                            "code": "login_required",
                            "message": "请先登录",
                        }
                    },
                )
            service = self.cloud_service_provider() if self.cloud_service_provider else None
            if service is None:
                return JSONResponse(
                    status_code=503,
                    content={
                        "detail": {
                            "code": "cloud_auth_unavailable",
                            "message": "身份服务暂不可用",
                        }
                    },
                )
            try:
                identity = service.authenticate_access(access_token)
            except CloudAuthError as exc:
                return JSONResponse(
                    status_code=exc.status_code,
                    content={
                        "detail": {
                            "code": exc.code,
                            "message": exc.message,
                        }
                    },
                )
            request.state.cloud_identity = identity
            request.state.auth_source = "cloud"
            request.state.experience_user = AuthUser(
                user_id=identity["user_id"],
                username=identity["user_id"],
                name=identity.get("display_name") or "NovaFlow 用户",
                display_name=identity.get("display_name") or "NovaFlow 用户",
                role="student",
                student_id=None,
                status=identity.get("status") or "active",
                anonymous=False,
                auth_source="cloud",
                school_code=identity.get("school_code") or None,
                external_student_id=identity.get("student_id") or None,
            )
        else:
            should_resolve_experience_user = (
                not self.cloud_auth_enabled
                and (
                    request.url.path.startswith("/api/v1/")
                    or _is_media_proxy_path(request.url.path)
                )
                and not request.url.path.startswith("/api/v1/auth/")
                and request.url.path
                not in {
                    "/api/v1/health",
                    "/api/v1/runtime/status",
                    "/api/v1/desktop/releases",
                }
            )
            account_store = self.account_store
            if account_store is None and should_resolve_experience_user:
                account_store = (
                    self.account_store_factory()
                    if self.account_store_factory
                    else None
                )
            authenticated = (
                account_store.user_for_session(session_token)
                if account_store is not None
                else None
            )
            request.state.experience_user = authenticated or self.store.ensure(sid)

        response = await call_next(request)
        if new_sid:
            response.set_cookie(
                "studyforge_sid",
                sid,
                httponly=True,
                samesite="lax",
                secure=self.secure,
                max_age=60 * 60 * 24 * 365,
                path="/",
            )
        return response
