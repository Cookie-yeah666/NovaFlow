from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api import routes_cloud_auth
from app.auth.cloud_service import CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.auth.verification import UnavailableVerificationSender
from app.config import Settings
from app.experience.middleware import ExperienceSessionMiddleware
from app.experience.store import ExperienceStore


class CapturingSender:
    is_configured = True

    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(self, **values: str) -> None:
        self.messages.append(values)


def _cloud_service(
    tmp_path: Path,
    *,
    sender=None,
) -> tuple[CloudAuthService, CapturingSender]:
    settings = Settings(
        data_dir=tmp_path / "cloud-data",
        cloud_auth_enabled=True,
        cloud_auth_db="cloud_auth.db",
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
    )
    store = initialize_cloud_auth(settings)
    assert store is not None
    actual_sender = sender or CapturingSender()
    return (
        CloudAuthService(settings, store, actual_sender),
        actual_sender,
    )


def _create_cloud_session(
    service: CloudAuthService,
    sender: CapturingSender,
    *,
    email: str,
    username: str,
    school_code: str,
) -> dict:
    service.request_registration_code(channel="email", identifier=email)
    return service.confirm_email_registration(
        email=email,
        code=sender.messages[-1]["code"],
        password="CorrectHorseBatteryStaple!",
        display_name=username,
        username=username,
        school_code=school_code,
        student_id="shared-student-id",
        device_name="pytest",
        platform="web",
    )


def test_cloud_identity_middleware_maps_business_owner_to_cloud_user_id(
    tmp_path: Path,
) -> None:
    service, sender = _cloud_service(tmp_path)
    user_a = _create_cloud_session(
        service,
        sender,
        email="a@example.com",
        username="cloud_a",
        school_code="TEST-A",
    )
    user_b = _create_cloud_session(
        service,
        sender,
        email="b@example.com",
        username="cloud_b",
        school_code="TEST-B",
    )
    app = FastAPI()
    app.add_middleware(
        ExperienceSessionMiddleware,
        store=ExperienceStore(),
        cloud_auth_enabled=True,
        cloud_service_provider=lambda: service,
    )

    @app.get("/api/v1/private")
    def private(user: AuthUser = Depends(get_current_user)) -> dict:
        return user.model_dump()

    with TestClient(app) as client:
        client.cookies.set(
            routes_cloud_auth.ACCESS_COOKIE,
            user_a["access_token"],
        )
        response_a = client.get("/api/v1/private")
        assert response_a.status_code == 200
        assert response_a.json()["user_id"] == user_a["user"]["user_id"]
        assert response_a.json()["auth_source"] == "cloud"
        assert response_a.json()["student_id"] is None

        client.cookies.set(
            routes_cloud_auth.ACCESS_COOKIE,
            user_b["access_token"],
        )
        response_b = client.get("/api/v1/private")
        assert response_b.status_code == 200
        assert response_b.json()["user_id"] == user_b["user"]["user_id"]
        assert response_b.json()["user_id"] != response_a.json()["user_id"]


def test_cloud_enabled_business_api_rejects_missing_or_invalid_session(
    tmp_path: Path,
) -> None:
    service, _sender = _cloud_service(tmp_path)
    app = FastAPI()
    app.add_middleware(
        ExperienceSessionMiddleware,
        store=ExperienceStore(),
        cloud_auth_enabled=True,
        cloud_service_provider=lambda: service,
    )

    @app.get("/api/v1/private")
    def private(user: AuthUser = Depends(get_current_user)) -> dict:
        return user.model_dump()

    with TestClient(app) as client:
        missing = client.get("/api/v1/private")
        assert missing.status_code == 401
        assert missing.json()["detail"]["code"] == "login_required"

        client.cookies.set(
            routes_cloud_auth.ACCESS_COOKIE,
            "invalid-access-token",
        )
        invalid = client.get("/api/v1/private")
        assert invalid.status_code == 401
        assert invalid.json()["detail"]["code"] == "cloud_session_invalid"


def test_auth_capabilities_do_not_claim_unconfigured_delivery(
    tmp_path: Path,
) -> None:
    service, _sender = _cloud_service(
        tmp_path,
        sender=UnavailableVerificationSender(),
    )
    app = FastAPI()
    app.state.cloud_auth_service = service
    app.include_router(routes_cloud_auth.router, prefix="/api/v1")

    with TestClient(app) as client:
        response = client.get("/api/v1/auth/capabilities")

    assert response.status_code == 200
    assert response.json()["enabled"] is True
    assert response.json()["password_login"] is True
    assert response.json()["registration"]["email"] is False
    assert response.json()["code_login"]["email"] is False


def test_public_portal_and_auth_pages_exist_with_real_entry_links(
    monkeypatch,
) -> None:
    from app.main import create_app

    def fail_if_container_initialized():
        raise AssertionError("public portal must not initialize business data")

    monkeypatch.setattr("app.main.get_container", fail_if_container_initialized)
    with TestClient(create_app()) as client:
        homepage = client.get("/")
        app_shell = client.get("/app")
        login_page = client.get("/login")
        register_page = client.get("/register")
        download_page = client.get("/download")
        docs_page = client.get("/docs")
        guide_page = client.get("/guide")
        changelog_page = client.get("/changelog")

    assert homepage.status_code == 200
    assert 'class="hero-brand-title"' in homepage.text
    assert ">NovaFlow<" in homepage.text
    assert "创新集成学习空间" in homepage.text
    assert "立即体验 Web" in homepage.text
    assert "下载 Windows 版" in homepage.text
    assert "data-download-menu" in homepage.text
    assert "macOS 版本" in homepage.text
    assert "敬请期待" in homepage.text
    assert "data-entry-card" in homepage.text
    assert homepage.text.count("data-entry-card") == 8
    assert homepage.text.count('href="/app#/') == 7
    assert homepage.text.count("data-platform-gallery-target") == 6
    assert "OpenAlex" in homepage.text
    assert "Crossref" in homepage.text
    assert "成就系统" in homepage.text
    assert "实验数据" in homepage.text
    assert "原文阅读与沉浸式阅读" in homepage.text
    assert "产品架构、桌面端" in homepage.text
    assert 'href="/register">注册</a>' in homepage.text
    assert 'href="/support"' in homepage.text
    assert '<span>03</span><p>核心功能</p>' in homepage.text
    assert "hero-product-shot" in homepage.text
    assert "stage-tabs" not in homepage.text
    assert 'data-platform-panel="desktop" hidden' in homepage.text
    assert "flow-story" not in homepage.text
    assert "data-flow-step" not in homepage.text
    assert "同一条工作路径" not in homepage.text
    assert "下一步自然发生" not in homepage.text
    assert "不是四个孤立功能" not in homepage.text
    assert "苏州大学" in homepage.text
    assert "陈昱麒" in homepage.text
    assert "嵇杨健" in homepage.text
    assert "张馨月" in homepage.text
    assert 'href="/app"' in homepage.text
    assert 'href="/download"' in homepage.text
    assert 'href="/docs?v=20261130-3"' in homepage.text
    assert app_shell.status_code == 200
    assert 'id="app-shell"' in app_shell.text
    assert login_page.status_code == 200
    assert 'id="cloud-login-form"' in login_page.text
    assert register_page.status_code == 200
    assert 'id="cloud-register-form"' in register_page.text
    assert download_page.status_code == 200
    assert "/api/v1/desktop/releases" in download_page.text
    assert docs_page.status_code == 200
    assert "no-cache" in docs_page.headers.get("cache-control", "")
    assert "swagger-ui-bundle.js" in docs_page.text
    assert "api-docs.css" in docs_page.text
    assert "NovaFlow Developer API" in docs_page.text
    assert "接口列表" in docs_page.text
    assert "Default" in docs_page.text
    assert "data-health-toggle" in docs_page.text
    assert "/api/v1/health" in docs_page.text
    assert guide_page.status_code == 200
    assert "no-cache" in guide_page.headers.get("cache-control", "")
    assert "NovaFlow Developer API" in guide_page.text
    assert "使用前需要准备什么" in guide_page.text
    assert "发出第一个请求" in guide_page.text
    assert changelog_page.status_code == 200


def test_utility_pages_share_the_product_shell_and_support_route() -> None:
    from app.main import create_app

    with TestClient(create_app()) as client:
        download = client.get("/download")
        changelog = client.get("/changelog")
        support = client.get("/support")

    assert download.status_code == 200
    assert changelog.status_code == 200
    assert support.status_code == 200
    for page in (download, changelog, support):
        assert 'utility-page' in page.text
        assert "创新集成学习空间" in page.text
        assert 'href="/"' in page.text
        assert 'href="/changelog"' in page.text
    assert "在本地完成文件与执行任务。" in download.text
    assert 'id="changelog-search"' in changelog.text
    assert 'data-log-scroll' in changelog.text
    assert "感谢您对本项目的支持" in support.text
    assert "data-support-qr" in support.text
    assert "/static/portal/assets/support-qr.jpg" in support.text


def test_public_portal_stays_database_independent_when_cloud_auth_is_enabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app.config import reset_settings_cache
    from app.deps import reset_container
    from app.main import create_app

    data_dir = tmp_path / "portal-should-not-create-data"
    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("STUDYFORGE_CLOUD_AUTH_ENABLED", "true")
    monkeypatch.setenv(
        "STUDYFORGE_CLOUD_AUTH_CONTROL_DB",
        str(tmp_path / "portal-should-not-create-control.db"),
    )
    reset_container()
    reset_settings_cache()
    monkeypatch.setattr(
        "app.main.get_container",
        lambda: (_ for _ in ()).throw(
            AssertionError("public portal initialized business data")
        ),
    )

    with TestClient(create_app()) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert not data_dir.exists()
    reset_container()
    reset_settings_cache()


def test_portal_product_screenshots_and_motion_assets_are_served() -> None:
    from app.main import create_app

    asset_paths = [
        "/static/portal/assets/today.webp",
        "/static/portal/assets/calendar.webp",
        "/static/portal/assets/practice.webp",
        "/static/portal/assets/ai.webp",
        "/static/portal/assets/agent.webp",
        "/static/portal/assets/literature.webp",
        "/static/portal/assets/science.webp",
        "/static/portal/assets/growth.webp",
        "/static/vendor/gsap/gsap.min.js",
        "/static/vendor/gsap/ScrollTrigger.min.js",
        "/static/vendor/gsap/ScrollToPlugin.min.js",
    ]
    with TestClient(create_app()) as client:
        responses = {path: client.get(path) for path in asset_paths}

    for path, response in responses.items():
        assert response.status_code == 200, path
        assert response.content, path


def test_api_docs_shell_and_local_swagger_assets_are_served() -> None:
    from app.main import create_app

    asset_paths = [
        "/static/portal/api-docs.css",
        "/static/portal/api-docs.js",
        "/static/portal/guide.css",
        "/static/vendor/swagger-ui/swagger-ui.css",
        "/static/vendor/swagger-ui/swagger-ui-bundle.js",
        "/static/vendor/swagger-ui/swagger-ui-standalone-preset.js",
        "/static/vendor/swagger-ui/oauth2-redirect.html",
        "/static/vendor/swagger-ui/LICENSE",
    ]
    with TestClient(create_app()) as client:
        responses = {path: client.get(path) for path in asset_paths}

    for path, response in responses.items():
        assert response.status_code == 200, path
        assert response.content, path


def test_registration_page_uses_one_time_invitation_code() -> None:
    from app.main import create_app

    with TestClient(create_app()) as client:
        register_page = client.get("/register")
        auth_script = client.get("/static/portal/auth.js")

    assert register_page.status_code == 200
    assert 'id="register-invite-code"' in register_page.text
    assert "邀请码" in register_page.text
    assert 'id="send-register-code"' not in register_page.text
    assert 'pattern="[A-Za-z0-9_\\-]{3,32}"' in register_page.text
    assert auth_script.status_code == 200
    assert "/api/v1/auth/register/invite" in auth_script.text
    assert "/api/v1/experience/login" in auth_script.text
    assert "invite_code" in auth_script.text
    assert "capabilities?.registration?.invite" in auth_script.text


def test_cloud_users_only_read_their_own_business_records(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app.config import reset_settings_cache
    from app.deps import get_container, reset_container
    from app.main import create_app

    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / "app-data"))
    monkeypatch.setenv("STUDYFORGE_CLOUD_AUTH_ENABLED", "true")
    monkeypatch.setenv(
        "STUDYFORGE_CLOUD_AUTH_CONTROL_DB",
        str(tmp_path / "control" / "auth_control.db"),
    )
    reset_container()
    reset_settings_cache()
    app = create_app()
    container = get_container()
    sender = CapturingSender()
    service = CloudAuthService(
        container.settings,
        container.cloud_auth,
        sender,
        auth_control=container.cloud_auth_service.auth_control,
    )
    container.cloud_auth_service = service
    user_a = _create_cloud_session(
        service,
        sender,
        email="isolation-a@example.com",
        username="isolation_a",
        school_code="TEST-A",
    )
    user_b = _create_cloud_session(
        service,
        sender,
        email="isolation-b@example.com",
        username="isolation_b",
        school_code="TEST-B",
    )
    try:
        with TestClient(app) as client:
            client.cookies.set(
                routes_cloud_auth.ACCESS_COOKIE,
                user_a["access_token"],
            )
            created = client.post(
                "/api/v1/learning/tasks",
                json={
                    "tasks": [
                        {
                            "title": "A 用户的任务",
                            "detail": "only visible to A",
                            "duration_min": 25,
                        }
                    ]
                },
            )
            assert created.status_code == 200, created.text
            task_id = created.json()["items"][0]["id"]
            course = client.post(
                "/api/v1/learning/courses",
                json={
                    "name": "A 用户的课程",
                    "weekday": 2,
                    "start_time": "10:00",
                    "end_time": "10:45",
                },
            )
            assert course.status_code == 200, course.text
            conversation = client.post(
                "/api/v1/learning/ai/conversations",
                json={"title": "A 用户的对话"},
            )
            assert conversation.status_code == 200, conversation.text
            a_tasks = client.get("/api/v1/learning/tasks").json()["items"]
            assert [item["title"] for item in a_tasks] == ["A 用户的任务"]

            client.cookies.set(
                routes_cloud_auth.ACCESS_COOKIE,
                user_b["access_token"],
            )
            b_tasks = client.get(
                "/api/v1/learning/tasks",
                params={"owner_id": user_a["user"]["user_id"]},
            ).json()["items"]
            assert b_tasks == []
            assert client.get("/api/v1/learning/courses").json()["items"] == []
            assert client.get("/api/v1/learning/ai/conversations").json()["items"] == []
            forbidden_update = client.patch(
                f"/api/v1/learning/tasks/{task_id}",
                json={"title": "B 修改 A 的任务"},
            )
            assert forbidden_update.status_code == 404

            client.cookies.set(
                routes_cloud_auth.ACCESS_COOKIE,
                user_a["access_token"],
            )
            restored = client.get("/api/v1/learning/tasks").json()["items"]
            assert [item["title"] for item in restored] == ["A 用户的任务"]
            assert [item["name"] for item in client.get("/api/v1/learning/courses").json()["items"]] == [
                "A 用户的课程"
            ]
            assert [
                item["title"]
                for item in client.get("/api/v1/learning/ai/conversations").json()["items"]
            ] == ["A 用户的对话"]
    finally:
        reset_container()
        reset_settings_cache()
