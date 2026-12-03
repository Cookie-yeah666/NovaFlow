from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes_cloud_auth import router
from app.auth.cloud_service import CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.config import Settings


class CapturingVerificationSender:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(
        self,
        *,
        channel: str,
        identifier: str,
        code: str,
        purpose: str,
    ) -> None:
        self.messages.append(
            {
                "channel": channel,
                "identifier": identifier,
                "code": code,
                "purpose": purpose,
            }
        )


def _client(tmp_path: Path) -> tuple[TestClient, CapturingVerificationSender]:
    settings = Settings(
        data_dir=tmp_path / "data",
        cloud_auth_enabled=True,
        cloud_auth_db="cloud_auth.db",
        cloud_auth_checkpoint_dir="cloud_auth_checkpoints",
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
    )
    store = initialize_cloud_auth(settings)
    assert store is not None
    sender = CapturingVerificationSender()
    service = CloudAuthService(settings, store, sender)
    app = FastAPI()
    app.state.cloud_auth_service = service
    app.state.verification_sender = sender
    app.include_router(router, prefix="/api/v1")
    return TestClient(app), sender


def _register(client: TestClient, sender: CapturingVerificationSender):
    response = client.post(
        "/api/v1/auth/register/email/request-code",
        json={"email": "student@example.com"},
    )
    assert response.status_code == 200
    response = client.post(
        "/api/v1/auth/register/email/confirm",
        json={
            "email": "student@example.com",
            "code": sender.messages[-1]["code"],
            "password": "CorrectHorseBatteryStaple!",
            "display_name": "测试同学",
            "username": "api_student",
            "device_name": "pytest-device",
            "platform": "windows",
        },
    )
    assert response.status_code == 200
    return response


def test_registration_sets_cookies_and_me_uses_access_session(tmp_path: Path) -> None:
    client, sender = _client(tmp_path)

    registration = _register(client, sender)

    assert client.cookies.get("studyforge_cloud_access")
    assert client.cookies.get("studyforge_cloud_refresh")
    assert client.cookies.get("studyforge_cloud_csrf")
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json()["display_name"] == "测试同学"
    cookies = registration.headers.get_list("set-cookie")
    access_cookie = next(
        value for value in cookies if value.startswith("studyforge_cloud_access=")
    )
    refresh_cookie = next(
        value for value in cookies if value.startswith("studyforge_cloud_refresh=")
    )
    csrf_cookie = next(
        value for value in cookies if value.startswith("studyforge_cloud_csrf=")
    )
    assert "HttpOnly" in access_cookie
    assert "HttpOnly" in refresh_cookie
    assert "HttpOnly" not in csrf_cookie


def test_logout_requires_matching_csrf_cookie_and_header(tmp_path: Path) -> None:
    client, sender = _client(tmp_path)
    _register(client, sender)

    missing = client.post("/api/v1/auth/logout")
    assert missing.status_code == 403

    csrf = client.cookies.get("studyforge_cloud_csrf")
    response = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_password_login_rotates_session_cookies(tmp_path: Path) -> None:
    client, sender = _client(tmp_path)
    _register(client, sender)
    original_access = client.cookies.get("studyforge_cloud_access")

    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login/password",
        json={
            "identifier": "student@example.com",
            "password": "CorrectHorseBatteryStaple!",
            "device_name": "pytest-device",
            "platform": "windows",
        },
    )

    assert response.status_code == 200
    assert client.cookies.get("studyforge_cloud_access")
    assert client.cookies.get("studyforge_cloud_access") != original_access


def test_refresh_requires_csrf_and_rotates_cookies(tmp_path: Path) -> None:
    client, sender = _client(tmp_path)
    _register(client, sender)
    original_access = client.cookies.get("studyforge_cloud_access")
    original_refresh = client.cookies.get("studyforge_cloud_refresh")

    assert client.post("/api/v1/auth/refresh").status_code == 403
    csrf = client.cookies.get("studyforge_cloud_csrf")
    response = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert client.cookies.get("studyforge_cloud_access") != original_access
    assert client.cookies.get("studyforge_cloud_refresh") != original_refresh


def test_code_login_endpoint_issues_a_new_session(tmp_path: Path) -> None:
    client, sender = _client(tmp_path)
    _register(client, sender)
    original_access = client.cookies.get("studyforge_cloud_access")

    response = client.post(
        "/api/v1/auth/verification/send",
        json={
            "purpose": "login",
            "channel": "email",
            "identifier": "student@example.com",
        },
    )
    assert response.status_code == 200
    response = client.post(
        "/api/v1/auth/login/code",
        json={
            "channel": "email",
            "identifier": "student@example.com",
            "code": sender.messages[-1]["code"],
            "device_name": "pytest-device",
            "platform": "windows",
        },
    )

    assert response.status_code == 200
    assert client.cookies.get("studyforge_cloud_access") != original_access


def test_cloud_auth_router_is_mounted_when_enabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app.config import reset_settings_cache
    from app.deps import reset_container
    from app.main import create_app

    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STUDYFORGE_CLOUD_AUTH_ENABLED", "true")
    monkeypatch.setenv(
        "STUDYFORGE_CLOUD_AUTH_CONTROL_DB",
        str(tmp_path / "control" / "auth_control.db"),
    )
    reset_container()
    reset_settings_cache()
    try:
        app = create_app()
        with TestClient(app) as client:
            response = client.get("/api/v1/auth/me")
        assert response.status_code == 401
    finally:
        reset_container()
        reset_settings_cache()


def test_cloud_auth_router_is_not_mounted_when_disabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app.config import reset_settings_cache
    from app.deps import reset_container
    from app.main import create_app

    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("STUDYFORGE_CLOUD_AUTH_ENABLED", raising=False)
    reset_container()
    reset_settings_cache()
    try:
        app = create_app()
        with TestClient(app) as client:
            response = client.get("/api/v1/auth/me")
        assert response.status_code == 404
    finally:
        reset_container()
        reset_settings_cache()


def test_invitation_registration_works_without_verification_delivery(
    tmp_path: Path,
) -> None:
    client, _sender = _client(tmp_path)
    service = client.app.state.cloud_auth_service
    invite = service.issue_invite_codes(count=1)[0]

    response = client.post(
        "/api/v1/auth/register/invite",
        json={
            "invite_code": invite["code"],
            "email": "invite@example.com",
            "password": "CorrectHorseBatteryStaple!",
            "display_name": "邀请内测同学",
            "username": "invite_student",
            "device_name": "pytest-device",
            "platform": "web",
        },
    )

    assert response.status_code == 200
    assert response.json()["user"]["display_name"] == "邀请内测同学"
    assert client.cookies.get("studyforge_cloud_access")
    assert client.get("/api/v1/auth/me").status_code == 200

    reused = client.post(
        "/api/v1/auth/register/invite",
        json={
            "invite_code": invite["code"],
            "email": "second-invite@example.com",
            "password": "CorrectHorseBatteryStaple!",
            "display_name": "第二个人",
            "device_name": "pytest-device",
            "platform": "web",
        },
    )
    assert reused.status_code == 409
    assert reused.json()["detail"]["code"] == "invite_code_used"


def test_capabilities_advertise_invite_and_keep_phone_disabled_by_default(
    tmp_path: Path,
) -> None:
    client, _sender = _client(tmp_path)
    service = client.app.state.cloud_auth_service
    service.issue_invite_codes(count=1)
    service.verification_sender = type(
        "BothChannelSender",
        (),
        {"is_configured": True, "channels": ("email", "phone")},
    )()

    response = client.get("/api/v1/auth/capabilities")

    assert response.status_code == 200
    payload = response.json()
    assert payload["registration"]["invite"] is True
    assert payload["registration"]["email"] is True
    assert payload["registration"]["phone"] is False
    assert payload["code_login"]["email"] is True
    assert payload["code_login"]["phone"] is False
