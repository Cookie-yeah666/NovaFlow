from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.auth.cloud_service import CloudAuthError, CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.control import AuthControlStore
from app.config import Settings


class CapturingVerificationSender:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []
        self.lock = threading.Lock()

    def send(
        self,
        *,
        channel: str,
        identifier: str,
        code: str,
        purpose: str,
    ) -> None:
        with self.lock:
            self.messages.append(
                {
                    "channel": channel,
                    "identifier": identifier,
                    "code": code,
                    "purpose": purpose,
                }
            )


def _service(
    tmp_path: Path,
    **overrides,
) -> tuple[CloudAuthService, CapturingVerificationSender]:
    options = {
        "data_dir": tmp_path / "data",
        "cloud_auth_enabled": True,
        "cloud_auth_db": "cloud_auth.db",
        "cloud_auth_checkpoint_dir": "cloud_auth_checkpoints",
        "cloud_auth_control_db": tmp_path / "control" / "auth_control.db",
        "cloud_auth_code_cooldown_seconds": 60,
    }
    options.update(overrides)
    settings = Settings(**options)
    store = initialize_cloud_auth(settings)
    assert store is not None
    control = AuthControlStore(settings.cloud_auth_control_db_path)
    control.initialize()
    sender = CapturingVerificationSender()
    return CloudAuthService(settings, store, sender, auth_control=control), sender


def _register(
    service: CloudAuthService,
    sender: CapturingVerificationSender,
) -> dict:
    service.request_registration_code(channel="email", identifier="race@example.com")
    return service.confirm_email_registration(
        email="race@example.com",
        code=sender.messages[-1]["code"],
        password="CorrectHorseBatteryStaple!",
        display_name="race",
        username=None,
        device_name="pytest-device",
        platform="windows",
    )


def test_concurrent_code_requests_create_only_one_code(tmp_path: Path) -> None:
    service, sender = _service(tmp_path)
    barrier = threading.Barrier(2)

    def request_code() -> str:
        barrier.wait()
        try:
            service.request_registration_code(
                channel="email",
                identifier="send-race@example.com",
                ip_address="127.0.0.1",
            )
            return "success"
        except CloudAuthError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request_code), pool.submit(request_code)]
        results = [future.result() for future in futures]

    assert sorted(results) == ["success", "verification_request_too_frequent"]
    assert len(sender.messages) == 1


def test_logout_with_stale_access_after_refresh_still_revokes_session(
    tmp_path: Path,
) -> None:
    service, sender = _service(tmp_path)
    first = _register(service, sender)
    rotated = service.refresh_session(
        refresh_token=first["refresh_token"],
        csrf_token=first["csrf_token"],
        device_name="pytest-device",
        platform="windows",
    )

    service.logout(
        access_token=first["access_token"],
        refresh_token=first["refresh_token"],
        csrf_token=first["csrf_token"],
    )

    with pytest.raises(CloudAuthError):
        service.authenticate_access(rotated["access_token"])
    with pytest.raises(CloudAuthError):
        service.refresh_session(
            refresh_token=rotated["refresh_token"],
            csrf_token=first["csrf_token"],
            device_name="pytest-device",
            platform="windows",
        )


def test_concurrent_refresh_allows_one_rotation_and_revokes_family(
    tmp_path: Path,
) -> None:
    service, sender = _service(tmp_path)
    first = _register(service, sender)
    barrier = threading.Barrier(2)

    def refresh() -> tuple[str, str | None]:
        barrier.wait()
        try:
            result = service.refresh_session(
                refresh_token=first["refresh_token"],
                csrf_token=first["csrf_token"],
                device_name="pytest-device",
                platform="windows",
            )
            return "success", result["refresh_token"]
        except CloudAuthError as exc:
            return exc.code, None

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(refresh), pool.submit(refresh)]
        results = [future.result() for future in futures]

    statuses = sorted(status for status, _token in results)
    assert statuses == ["refresh_replayed", "success"]
    rotated = next(token for status, token in results if status == "success")
    with pytest.raises(CloudAuthError):
        service.refresh_session(
            refresh_token=rotated,
            csrf_token=first["csrf_token"],
            device_name="pytest-device",
            platform="windows",
        )


def test_concurrent_registration_confirm_creates_one_identity(tmp_path: Path) -> None:
    service, sender = _service(tmp_path)
    service.request_registration_code(channel="email", identifier="confirm-race@example.com")
    code = sender.messages[-1]["code"]
    barrier = threading.Barrier(2)

    def register() -> str:
        barrier.wait()
        try:
            service.confirm_email_registration(
                email="confirm-race@example.com",
                code=code,
                password="CorrectHorseBatteryStaple!",
                display_name="race",
                username=None,
                device_name="pytest-device",
                platform="windows",
            )
            return "success"
        except CloudAuthError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(register), pool.submit(register)]
        results = [future.result() for future in futures]

    assert sorted(results) == ["success", "verification_code_invalid"]


def test_code_ip_limit_applies_across_different_identifiers(tmp_path: Path) -> None:
    service, _sender = _service(
        tmp_path,
        cloud_auth_code_cooldown_seconds=0,
        cloud_auth_code_ip_hourly_limit=1,
    )
    service.request_registration_code(
        channel="email",
        identifier="first@example.com",
        ip_address="203.0.113.10",
    )

    with pytest.raises(CloudAuthError) as limited:
        service.request_registration_code(
            channel="email",
            identifier="second@example.com",
            ip_address="203.0.113.10",
        )
    assert limited.value.code == "verification_ip_limit_reached"


def test_login_ip_limit_applies_before_account_lookup(tmp_path: Path) -> None:
    service, sender = _service(tmp_path, cloud_auth_login_ip_attempt_limit=1)
    _register(service, sender)

    with pytest.raises(CloudAuthError):
        service.login_password(
            identifier="race@example.com",
            password="wrong-password",
            device_name="pytest-device",
            platform="windows",
            ip_address="203.0.113.20",
        )
    with pytest.raises(CloudAuthError) as limited:
        service.login_password(
            identifier="another@example.com",
            password="wrong-password",
            device_name="pytest-device",
            platform="windows",
            ip_address="203.0.113.20",
        )
    assert limited.value.code == "login_rate_limited"


def test_concurrent_invitation_registration_creates_one_account(
    tmp_path: Path,
) -> None:
    service, _sender = _service(tmp_path)
    invite = service.issue_invite_codes(count=1)[0]
    barrier = threading.Barrier(2)

    def register(index: int) -> str:
        barrier.wait()
        try:
            service.confirm_invite_registration(
                invite_code=invite["code"],
                email=f"invite-race-{index}@example.com",
                password="CorrectHorseBatteryStaple!",
                display_name=f"invite race {index}",
                username=None,
                device_name="pytest-device",
                platform="windows",
            )
            return "success"
        except CloudAuthError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(register, index) for index in (1, 2)]
        results = [future.result() for future in futures]

    assert sorted(results) == ["invite_code_used", "success"]
    with sqlite3.connect(service.store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM cloud_users").fetchone()[0] == 1
        claim = db.execute(
            "SELECT status, claimed_by_user_id FROM cloud_invite_codes"
        ).fetchone()
    assert claim[0] == "claimed"
    assert claim[1]
