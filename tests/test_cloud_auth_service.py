from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.auth.cloud_service import CloudAuthError, CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.verification import UnavailableVerificationSender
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

    @property
    def latest_code(self) -> str:
        return self.messages[-1]["code"]


def _service(tmp_path: Path) -> tuple[Settings, CloudAuthService, CapturingVerificationSender]:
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
    return settings, CloudAuthService(settings, store, sender), sender


def _register(
    service: CloudAuthService,
    sender: CapturingVerificationSender,
    *,
    email: str = "Student@Example.com",
    username: str = "student_one",
    password: str = "CorrectHorseBatteryStaple!",
) -> dict:
    service.request_registration_code(channel="email", identifier=email)
    return service.confirm_email_registration(
        email=email,
        code=sender.latest_code,
        password=password,
        display_name="测试同学",
        username=username,
        device_name="pytest-device",
        platform="windows",
        ip_address="127.0.0.1",
        user_agent="pytest",
    )


def test_registration_creates_session_and_stores_only_hashes(tmp_path: Path) -> None:
    settings, service, sender = _service(tmp_path)

    result = _register(service, sender)

    assert result["user"]["user_id"].startswith("usr_")
    assert result["user"]["display_name"] == "测试同学"
    assert sender.messages[0]["identifier"] == "student@example.com"
    assert sender.messages[0]["purpose"] == "register"
    assert len(sender.latest_code) == 6
    assert result["access_token"]
    assert result["refresh_token"]

    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        stored_code = db.execute(
            "SELECT code_hash FROM verification_codes"
        ).fetchone()[0]
        identity = db.execute(
            "SELECT normalized_identifier FROM cloud_identities "
            "WHERE provider = 'email'"
        ).fetchone()
        assert identity[0] == "student@example.com"
        stored_session = db.execute(
            "SELECT access_token_hash, csrf_secret_hash FROM cloud_sessions"
        ).fetchone()
        stored_refresh = db.execute(
            "SELECT token_hash FROM cloud_refresh_tokens"
        ).fetchone()
        stored_password = db.execute(
            "SELECT password_hash FROM cloud_credentials"
        ).fetchone()[0]
        stored_log = db.execute(
            "SELECT ip_hash, user_agent_hash FROM login_logs"
        ).fetchone()
    assert result["access_token"] not in stored_session
    assert result["csrf_token"] not in stored_session
    assert result["refresh_token"] not in stored_refresh
    assert sender.latest_code not in stored_code
    assert stored_password.startswith("$argon2id$")
    assert stored_log[0] and "127.0.0.1" not in stored_log[0]
    assert stored_log[1] and "pytest" not in stored_log[1]


def test_password_login_resolves_normalized_email(tmp_path: Path) -> None:
    _, service, sender = _service(tmp_path)
    _register(service, sender)

    result = service.login_password(
        identifier="  STUDENT@example.com ",
        password="CorrectHorseBatteryStaple!",
        device_name="pytest-device",
        platform="windows",
        ip_address="127.0.0.1",
        user_agent="pytest",
    )

    assert result["user"]["display_name"] == "测试同学"
    assert service.authenticate_access(result["access_token"])["user_id"] == result["user"]["user_id"]


def test_refresh_rotates_and_replay_revokes_the_family(tmp_path: Path) -> None:
    _, service, sender = _service(tmp_path)
    first = _register(service, sender)

    second = service.refresh_session(
        refresh_token=first["refresh_token"],
        device_name="pytest-device",
        platform="windows",
    )
    assert second["refresh_token"] != first["refresh_token"]

    with pytest.raises(CloudAuthError, match="刷新凭证无效") as replay:
        service.refresh_session(
            refresh_token=first["refresh_token"],
            device_name="pytest-device",
            platform="windows",
        )
    assert replay.value.code == "refresh_replayed"

    with pytest.raises(CloudAuthError):
        service.refresh_session(
            refresh_token=second["refresh_token"],
            device_name="pytest-device",
            platform="windows",
        )


def test_password_lockout_blocks_following_correct_password(tmp_path: Path) -> None:
    _, service, sender = _service(tmp_path)
    _register(service, sender)

    for _ in range(5):
        with pytest.raises(CloudAuthError):
            service.login_password(
                identifier="student@example.com",
                password="wrong-password",
                device_name="pytest-device",
                platform="windows",
            )

    with pytest.raises(CloudAuthError) as locked:
        service.login_password(
            identifier="student@example.com",
            password="CorrectHorseBatteryStaple!",
            device_name="pytest-device",
            platform="windows",
        )
    assert locked.value.code == "account_locked"


def test_registration_code_request_is_rate_limited(tmp_path: Path) -> None:
    _, service, _sender = _service(tmp_path)

    service.request_registration_code(channel="email", identifier="rate@example.com")

    with pytest.raises(CloudAuthError) as limited:
        service.request_registration_code(channel="email", identifier="rate@example.com")
    assert limited.value.code == "verification_request_too_frequent"


def test_login_code_issues_session_without_password(tmp_path: Path) -> None:
    _, service, sender = _service(tmp_path)
    _register(service, sender)

    service.request_login_code(channel="email", identifier="student@example.com")
    result = service.login_with_code(
        channel="email",
        identifier="student@example.com",
        code=sender.latest_code,
        device_name="pytest-device",
        platform="windows",
    )

    assert result["access_token"]
    assert sender.messages[-1]["purpose"] == "login"


def test_unconfigured_delivery_does_not_report_fake_success(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        cloud_auth_enabled=True,
        cloud_auth_db="cloud_auth.db",
        cloud_auth_checkpoint_dir="cloud_auth_checkpoints",
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
    )
    store = initialize_cloud_auth(settings)
    assert store is not None
    service = CloudAuthService(settings, store, UnavailableVerificationSender())

    with pytest.raises(CloudAuthError) as unavailable:
        service.request_registration_code(
            channel="email",
            identifier="student@example.com",
        )
    assert unavailable.value.code == "email_delivery_not_configured"
    assert unavailable.value.status_code == 503


def test_logout_all_revokes_every_session_and_refresh_token(tmp_path: Path) -> None:
    _, service, sender = _service(tmp_path)
    first = _register(service, sender)
    second = service.login_password(
        identifier="student@example.com",
        password="CorrectHorseBatteryStaple!",
        device_name="second-device",
        platform="windows",
    )

    service.logout_all(
        access_token=first["access_token"],
        csrf_token=first["csrf_token"],
    )

    for result in (first, second):
        with pytest.raises(CloudAuthError):
            service.authenticate_access(result["access_token"])
        with pytest.raises(CloudAuthError):
            service.refresh_session(
                refresh_token=result["refresh_token"],
                device_name="pytest-device",
                platform="windows",
            )


def test_invalid_verification_attempts_are_persisted_and_limited(
    tmp_path: Path,
) -> None:
    _, service, sender = _service(tmp_path)
    service.request_registration_code(channel="email", identifier="attempts@example.com")
    correct_code = sender.latest_code

    for _ in range(5):
        with pytest.raises(CloudAuthError):
            service.confirm_email_registration(
                email="attempts@example.com",
                code="000000" if correct_code != "000000" else "111111",
                password="CorrectHorseBatteryStaple!",
                display_name="attempts",
                username=None,
                device_name="pytest-device",
                platform="windows",
            )

    with pytest.raises(CloudAuthError) as limited:
        service.confirm_email_registration(
            email="attempts@example.com",
            code=correct_code,
            password="CorrectHorseBatteryStaple!",
            display_name="attempts",
            username=None,
            device_name="pytest-device",
            platform="windows",
        )
    assert limited.value.code == "verification_attempts_exceeded"


def test_invite_registration_claims_code_once_without_email_verification(
    tmp_path: Path,
) -> None:
    settings, service, _sender = _service(tmp_path)
    issued = service.issue_invite_codes(count=1)
    invite_code = issued[0]["code"]

    result = service.confirm_invite_registration(
        invite_code=invite_code,
        email="Beta@Example.com",
        password="CorrectHorseBatteryStaple!",
        display_name="内测同学",
        username="beta_student",
        device_name="pytest-device",
        platform="web",
    )

    assert result["user"]["display_name"] == "内测同学"
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        identity = db.execute(
            "SELECT normalized_identifier, verified_at FROM cloud_identities "
            "WHERE provider = 'email'"
        ).fetchone()
        claim = db.execute(
            "SELECT status, claimed_by_user_id, claimed_at "
            "FROM cloud_invite_codes"
        ).fetchone()
    assert identity == ("beta@example.com", None)
    assert claim[0] == "claimed"
    assert claim[1] == result["user"]["user_id"]
    assert claim[2]

    with pytest.raises(CloudAuthError) as reused:
        service.confirm_invite_registration(
            invite_code=invite_code,
            email="second@example.com",
            password="CorrectHorseBatteryStaple!",
            display_name="第二个人",
            username=None,
            device_name="pytest-device",
            platform="web",
        )
    assert reused.value.code == "invite_code_used"
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM cloud_users").fetchone()[0] == 1


def test_invite_code_can_be_disabled_enabled_and_replaced(tmp_path: Path) -> None:
    _, service, _sender = _service(tmp_path)
    issued = service.issue_invite_codes(count=1)[0]
    old_code = issued["code"]

    service.set_invite_code_status(issued["invite_id"], "disabled")
    with pytest.raises(CloudAuthError) as disabled:
        service.confirm_invite_registration(
            invite_code=old_code,
            email="disabled@example.com",
            password="CorrectHorseBatteryStaple!",
            display_name="停用",
            username=None,
            device_name="pytest-device",
            platform="web",
        )
    assert disabled.value.code == "invite_code_disabled"

    service.set_invite_code_status(issued["invite_id"], "active")
    replacement = service.replace_invite_code(issued["invite_id"])
    assert replacement["code"] != old_code
    with pytest.raises(CloudAuthError) as replaced:
        service.confirm_invite_registration(
            invite_code=old_code,
            email="replaced@example.com",
            password="CorrectHorseBatteryStaple!",
            display_name="旧码",
            username=None,
            device_name="pytest-device",
            platform="web",
        )
    assert replaced.value.code == "invite_code_invalid"

    result = service.confirm_invite_registration(
        invite_code=replacement["code"],
        email="replacement@example.com",
        password="CorrectHorseBatteryStaple!",
        display_name="新码",
        username=None,
        device_name="pytest-device",
        platform="web",
    )
    assert result["user"]["display_name"] == "新码"


def test_invite_code_failures_do_not_create_users(tmp_path: Path) -> None:
    settings, service, _sender = _service(tmp_path)

    for invalid in ("not-a-code", "SF-ZZZZ-ZZZZ"):
        with pytest.raises(CloudAuthError) as failed:
            service.confirm_invite_registration(
                invite_code=invalid,
                email=f"{abs(hash(invalid))}@example.com",
                password="CorrectHorseBatteryStaple!",
                display_name="无效",
                username=None,
                device_name="pytest-device",
                platform="web",
            )
        assert failed.value.code in {
            "invite_code_invalid",
            "invite_code_malformed",
        }

    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM cloud_users").fetchone()[0] == 0


def test_invite_claim_survives_service_restart(tmp_path: Path) -> None:
    settings, service, sender = _service(tmp_path)
    issued = service.issue_invite_codes(count=1)[0]
    service.confirm_invite_registration(
        invite_code=issued["code"],
        email="restart@example.com",
        password="CorrectHorseBatteryStaple!",
        display_name="重启测试",
        username=None,
        device_name="pytest-device",
        platform="web",
    )

    restarted = CloudAuthService(settings, service.store, sender)
    with pytest.raises(CloudAuthError) as reused:
        restarted.confirm_invite_registration(
            invite_code=issued["code"],
            email="restart-two@example.com",
            password="CorrectHorseBatteryStaple!",
            display_name="重启第二人",
            username=None,
            device_name="pytest-device",
            platform="web",
        )
    assert reused.value.code == "invite_code_used"


def test_invite_registration_rolls_back_partial_account_on_session_failure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    settings, service, _sender = _service(tmp_path)
    invite = service.issue_invite_codes(count=1)[0]

    def fail_session(*_args, **_kwargs):
        raise RuntimeError("session store failed")

    monkeypatch.setattr(service, "_new_session", fail_session)
    with pytest.raises(RuntimeError, match="session store failed"):
        service.confirm_invite_registration(
            invite_code=invite["code"],
            email="rollback@example.com",
            password="CorrectHorseBatteryStaple!",
            display_name="事务回滚",
            username=None,
            device_name="pytest-device",
            platform="web",
        )

    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM cloud_users").fetchone()[0] == 0
        assert db.execute(
            "SELECT COUNT(*) FROM cloud_credentials"
        ).fetchone()[0] == 0
        assert db.execute(
            "SELECT status FROM cloud_invite_codes"
        ).fetchone()[0] == "active"
