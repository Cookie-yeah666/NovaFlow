from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.auth.cloud_service import CloudAuthError, CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.control import AuthControlStore
from app.config import Settings
from app.desktop.backup import restore_database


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


def _context(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path / "data",
        cloud_auth_enabled=True,
        cloud_auth_db="cloud_auth.db",
        cloud_auth_checkpoint_dir="cloud_auth_checkpoints",
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
    )
    store = initialize_cloud_auth(settings)
    assert store is not None
    control = AuthControlStore(settings.cloud_auth_control_db_path)
    control.initialize()
    sender = CapturingVerificationSender()
    service = CloudAuthService(settings, store, sender, auth_control=control)
    service.request_registration_code(channel="email", identifier="rollback@example.com")
    session = service.confirm_email_registration(
        email="rollback@example.com",
        code=sender.messages[-1]["code"],
        password="CorrectHorseBatteryStaple!",
        display_name="rollback",
        username=None,
        device_name="pytest-device",
        platform="windows",
    )
    return settings, store, control, service, session


def _snapshot(source: Path, target: Path) -> None:
    source_db = sqlite3.connect(source)
    target_db = sqlite3.connect(target)
    try:
        source_db.backup(target_db)
        target_db.commit()
    finally:
        target_db.close()
        source_db.close()


def test_restoring_old_cloud_auth_database_invalidates_old_tokens(
    tmp_path: Path,
) -> None:
    settings, _store, control, service, session = _context(tmp_path)
    snapshot = tmp_path / "old-cloud-auth.db"
    _snapshot(settings.cloud_auth_db_path, snapshot)
    service.logout(
        access_token=session["access_token"],
        csrf_token=session["csrf_token"],
    )
    with pytest.raises(CloudAuthError):
        service.authenticate_access(session["access_token"])

    result = restore_database(
        snapshot,
        settings.cloud_auth_db_path,
        tmp_path / "safety",
        auth_control=control,
    )

    assert result["restored"] is True
    with pytest.raises(CloudAuthError):
        service.authenticate_access(session["access_token"])
    with pytest.raises(CloudAuthError):
        service.refresh_session(
            refresh_token=session["refresh_token"],
            device_name="pytest-device",
            platform="windows",
        )


def test_cloud_auth_restore_requires_auth_control(tmp_path: Path) -> None:
    settings, *_rest = _context(tmp_path)

    with pytest.raises(ValueError, match="AuthControl"):
        restore_database(
            settings.cloud_auth_db_path,
            settings.cloud_auth_db_path,
            tmp_path / "safety",
        )


def test_auth_control_cannot_live_inside_formal_data_directory(
    tmp_path: Path,
) -> None:
    settings = Settings(
        data_dir=tmp_path,
        cloud_auth_enabled=True,
        cloud_auth_control_db=tmp_path / "auth_control.db",
    )
    store = initialize_cloud_auth(settings)
    assert store is not None

    with pytest.raises(ValueError, match="数据目录"):
        AuthControlStore(settings.cloud_auth_control_db_path, data_dir=tmp_path)


def test_replaced_auth_control_fails_closed(tmp_path: Path) -> None:
    settings, _store, control, service, session = _context(tmp_path)
    control.path.unlink()
    replacement = AuthControlStore(settings.cloud_auth_control_db_path)
    replacement.initialize()

    with pytest.raises(CloudAuthError) as unavailable:
        service.authenticate_access(session["access_token"])
    assert unavailable.value.status_code == 503
