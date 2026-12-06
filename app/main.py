from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import routes_demo, routes_experience, routes_internships
from app.api import (
    routes_agent,
    routes_cloud_auth,
    routes_desktop,
    routes_exambank,
    routes_finance,
    routes_growth,
    routes_learning,
    routes_library,
    routes_life,
    routes_literature,
    routes_legacy_migration,
    routes_model_settings,
    routes_office,
    routes_runtime,
    routes_science,
    routes_storage,
    routes_sync,
    routes_watch_native,
)
from app.auth.local_store import LocalAccountStore
from app.config import get_settings
from app.core.exceptions import CampusAgentError
from app.demo.service import DemoService
from app.deps import get_container
from app.desktop.security import LocalRuntimeSecurityMiddleware
from app.experience.middleware import ExperienceSessionMiddleware
from app.experience.store import ExperienceStore
from app.runtime import (
    RuntimePolicy,
    RuntimeRole,
    RuntimeRoleMiddleware,
    resolve_runtime_role,
)

experience_store = ExperienceStore()
demo_service = DemoService()
_account_store: LocalAccountStore | None = None
_account_store_lock = threading.Lock()


def get_account_store() -> LocalAccountStore:
    global _account_store
    if _account_store is None:
        with _account_store_lock:
            if _account_store is None:
                settings = get_settings()
                demo_credentials = None
                if (
                    settings.local_demo_student_id
                    and settings.local_demo_password
                    and settings.local_demo_display_name
                ):
                    demo_credentials = (
                        settings.local_demo_student_id,
                        settings.local_demo_password,
                        settings.local_demo_display_name,
                    )
                _account_store = LocalAccountStore(
                    settings.auth_db_path,
                    demo_credentials=demo_credentials,
                )
    return _account_store


def reset_account_store() -> None:
    global _account_store
    with _account_store_lock:
        _account_store = None


def create_app() -> FastAPI:
    settings = get_settings()
    runtime_policy = RuntimePolicy(resolve_runtime_role(settings))

    app = FastAPI(
        title=settings.app_name,
        description="课程、文献与实验数据的学研闭环工作台",
        version=settings.app_version,
        docs_url=None,
        redoc_url=None,
    )
    app.state.runtime_policy = runtime_policy
    app.state.cloud_auth_enabled = settings.cloud_auth_enabled
    app.add_middleware(
        ExperienceSessionMiddleware,
        store=experience_store,
        account_store_factory=get_account_store,
        cloud_auth_enabled=settings.cloud_auth_enabled,
        cloud_service_provider=lambda: get_container().cloud_auth_service,
        secure=settings.is_production,
    )
    app.add_middleware(RuntimeRoleMiddleware, policy=runtime_policy)
    if runtime_policy.role is RuntimeRole.DESKTOP_LOCAL:
        app.add_middleware(
            LocalRuntimeSecurityMiddleware,
            token=settings.runtime_token,
        )

    static_dir: Path = settings.static_dir
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/api/v1/health")
    def health() -> dict[str, object]:
        features = [
            "library.annotations",
            "library.assets",
            "library.delete",
            "library.qa",
            "literature.local_papers",
            "literature.pdf_annotations",
            "literature.translation",
            "literature.model_settings",
        ]
        if settings.internship_hub_enabled:
            features.append("internships.hub")
        features.append("office.campus_affairs")
        features.append("life.workspace")
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": settings.app_version,
            "features": features,
        }

    app.include_router(routes_experience.router, prefix="/api/v1")
    app.include_router(routes_runtime.router, prefix="/api/v1")
    app.include_router(routes_desktop.router, prefix="/api/v1")
    app.include_router(routes_storage.router, prefix="/api/v1")
    app.include_router(routes_sync.router, prefix="/api/v1")
    app.include_router(routes_demo.router, prefix="/api/v1")
    app.include_router(routes_learning.router, prefix="/api/v1")
    if settings.internship_hub_enabled:
        app.include_router(routes_internships.router, prefix="/api/v1")
    app.include_router(routes_growth.router, prefix="/api/v1")
    app.include_router(routes_exambank.router, prefix="/api/v1")
    app.include_router(routes_library.router, prefix="/api/v1")
    app.include_router(routes_literature.router, prefix="/api/v1")
    app.include_router(routes_model_settings.router, prefix="/api/v1")
    app.include_router(routes_office.router, prefix="/api/v1")
    app.include_router(routes_finance.router, prefix="/api/v1")
    app.include_router(routes_life.router, prefix="/api/v1")
    app.include_router(routes_watch_native.router, prefix="/api/v1")
    app.include_router(routes_agent.router, prefix="/api/v1")
    app.include_router(routes_science.router, prefix="/api/v1")
    if settings.cloud_auth_enabled:
        app.include_router(routes_cloud_auth.router, prefix="/api/v1")
        if settings.cloud_auth_legacy_migration_enabled:
            app.include_router(routes_legacy_migration.router, prefix="/api/v1")
    else:
        @app.get("/api/v1/auth/capabilities", include_in_schema=False)
        def local_auth_capabilities() -> dict[str, object]:
            """Return the auth capability contract when Cloud Auth is disabled."""
            return {
                "enabled": False,
                "password_login": False,
                "registration": {
                    "invite": False,
                    "email": False,
                    "phone": False,
                },
                "verification": {"email": False, "phone": False},
                "oauth": [],
            }

    @app.exception_handler(CampusAgentError)
    async def handle_domain_error(request: Request, exc: CampusAgentError):
        del request
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": exc.code,
                "message": exc.message,
                "detail": exc.detail,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        del request
        return JSONResponse(
            status_code=422,
            content={
                "code": "validation_error",
                "message": "请求参数校验失败",
                "detail": jsonable_encoder(exc.errors()),
            },
        )

    @app.get("/", include_in_schema=False)
    def portal_index() -> FileResponse:
        if runtime_policy.role is RuntimeRole.DESKTOP_LOCAL:
            return FileResponse(static_dir / "index.html")
        return FileResponse(static_dir / "portal" / "index.html")

    @app.get("/app", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/watch-sw.js", include_in_schema=False)
    def watch_service_worker() -> FileResponse:
        return FileResponse(
            static_dir / "watch-sw.js",
            media_type="application/javascript; charset=utf-8",
            headers={
                "Service-Worker-Allowed": "/",
                "Cache-Control": "no-cache, no-store, must-revalidate",
            },
        )

    @app.get("/login", include_in_schema=False)
    def login_page() -> FileResponse:
        return FileResponse(static_dir / "portal" / "login.html")

    @app.get("/register", include_in_schema=False)
    def register_page() -> FileResponse:
        return FileResponse(static_dir / "portal" / "register.html")

    @app.get("/download", include_in_schema=False)
    def download_page() -> FileResponse:
        return FileResponse(static_dir / "portal" / "download.html")

    @app.get("/docs", include_in_schema=False)
    def docs_page() -> FileResponse:
        return FileResponse(
            static_dir / "portal" / "api-docs.html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/guide", include_in_schema=False)
    def guide_page() -> FileResponse:
        return FileResponse(
            static_dir / "portal" / "guide.html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/tour", include_in_schema=False)
    def tour_page() -> FileResponse:
        return FileResponse(
            static_dir / "portal" / "tour.html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/demo", include_in_schema=False)
    def demo_page() -> FileResponse:
        return FileResponse(
            static_dir / "portal" / "demo.html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/docs/user-guide.md", include_in_schema=False)
    def docs_user_guide() -> FileResponse:
        return FileResponse(
            static_dir.parent / "docs" / "USER_GUIDE.md",
            media_type="text/markdown; charset=utf-8",
        )

    @app.get("/changelog", include_in_schema=False)
    def changelog_page() -> FileResponse:
        return FileResponse(static_dir / "portal" / "changelog.html")

    @app.get("/support", include_in_schema=False)
    def support_page() -> FileResponse:
        return FileResponse(static_dir / "portal" / "support.html")

    @app.get("/privacy", include_in_schema=False)
    def privacy_page() -> FileResponse:
        return FileResponse(static_dir / "portal" / "privacy.html")

    @app.get("/terms", include_in_schema=False)
    def terms_page() -> FileResponse:
        return FileResponse(static_dir / "portal" / "terms.html")

    if (
        settings.judge_demo_seed_enabled
        and os.environ.get("STUDYFORGE_TEST_MODE") != "1"
    ):
        try:
            from app.demo.judge_seed import seed_judge_demo

            seed_judge_demo(get_container(), settings.judge_demo_owner)
        except Exception:
            logging.getLogger("studyforge.demo").exception(
                "judge demo seed failed; application startup continues"
            )

    return app


app = create_app()

