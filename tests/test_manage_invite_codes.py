from __future__ import annotations

import io
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.auth.cloud_service import CloudAuthError, CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.verification import UnavailableVerificationSender
from app.config import Settings
from tools.manage_invite_codes import main


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        cloud_auth_enabled=True,
        cloud_auth_db="cloud_auth.db",
        cloud_auth_checkpoint_dir="cloud_auth_checkpoints",
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
    )


def _run(settings: Settings, *args: str) -> str:
    output = io.StringIO()
    assert main(list(args), settings=settings, stream=output) == 0
    return output.getvalue()


def _codes(output: str) -> list[str]:
    return re.findall(r"SF-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}", output)


def test_cli_issue_prints_exactly_requested_codes_and_list_masks_them(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)

    issued = _run(settings, "issue", "--count", "2")
    codes = _codes(issued)

    assert len(codes) == 2
    assert len(set(codes)) == 2
    listed = _run(settings, "list")
    assert "active" in listed
    for code in codes:
        assert code not in listed
        assert code[-4:] in listed


def test_cli_replace_and_disable_change_redemption_state(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    issued = _run(settings, "issue", "--count", "1")
    old_code = _codes(issued)[0]
    store = initialize_cloud_auth(settings)
    assert store is not None
    service = CloudAuthService(settings, store, UnavailableVerificationSender())
    invite_id = service.list_invite_codes()[0]["invite_id"]

    replaced = _run(settings, "replace", invite_id)
    new_code = _codes(replaced)[0]
    with pytest.raises(CloudAuthError) as old_invalid:
        service.confirm_invite_registration(
            invite_code=old_code,
            email="old-cli@example.com",
            password="CorrectHorseBatteryStaple!",
            display_name="旧邀请码",
            username=None,
            device_name="pytest",
            platform="web",
        )
    assert old_invalid.value.code == "invite_code_invalid"

    disabled = _run(settings, "disable", invite_id)
    assert "disabled" in disabled
    with pytest.raises(CloudAuthError) as disabled_error:
        service.confirm_invite_registration(
            invite_code=new_code,
            email="disabled-cli@example.com",
            password="CorrectHorseBatteryStaple!",
            display_name="停用邀请码",
            username=None,
            device_name="pytest",
            platform="web",
        )
    assert disabled_error.value.code == "invite_code_disabled"

    enabled = _run(settings, "enable", invite_id)
    assert "active" in enabled
    result = service.confirm_invite_registration(
        invite_code=new_code,
        email="enabled-cli@example.com",
        password="CorrectHorseBatteryStaple!",
        display_name="恢复邀请码",
        username=None,
        device_name="pytest",
        platform="web",
    )
    assert result["user"]["display_name"] == "恢复邀请码"


def test_cli_runs_as_a_script_from_an_arbitrary_working_directory(
    tmp_path: Path,
) -> None:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.update(
        {
            "STUDYFORGE_DATA_DIR": str(tmp_path / "data"),
            "STUDYFORGE_CLOUD_AUTH_ENABLED": "true",
            "STUDYFORGE_CLOUD_AUTH_CONTROL_DB": str(
                tmp_path / "control" / "auth_control.db"
            ),
        }
    )
    script = Path(__file__).resolve().parents[1] / "tools" / "manage_invite_codes.py"

    result = subprocess.run(
        [sys.executable, str(script), "issue", "--count", "1"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert len(_codes(result.stdout)) == 1
