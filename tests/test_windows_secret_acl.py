from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from app.auth.windows_security import restrict_windows_acl
from app.auth.cloud_store import initialize_cloud_auth
from app.config import Settings


def _windows_powershell_env() -> dict[str, str]:
    env = os.environ.copy()
    # pytest launched from PowerShell 7 inherits a PSModulePath that Windows
    # PowerShell 5.1 cannot combine with its own type data. The empty override
    # lets Windows PowerShell restore its default module path.
    env["PSModulePath"] = ""
    return env


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL integration test")
def test_restrict_windows_acl_removes_inherited_local_group_access(
    tmp_path: Path,
) -> None:
    secret_dir = tmp_path / "secrets"
    secret_dir.mkdir()
    secret_file = secret_dir / "master.json"
    secret_file.write_text("{}", encoding="utf-8")

    restrict_windows_acl(secret_dir, directory=True)
    restrict_windows_acl(secret_file)

    script = (
        "$acl = Get-Acl -LiteralPath '"
        + str(secret_file).replace("'", "''")
        + "'; @($acl.Access | ForEach-Object { $_.IdentityReference.Value })"
        + " | ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        check=True,
        capture_output=True,
        text=True,
        env=_windows_powershell_env(),
    )
    assert result.stdout, result.stderr
    payload = json.loads(result.stdout)
    values = [payload] if isinstance(payload, str) else payload
    identities = {str(value).strip().casefold() for value in values}
    current_account = (
        f"{os.environ.get('USERDOMAIN', '')}\\{os.environ['USERNAME']}".strip("\\")
    ).casefold()
    assert identities == {"nt authority\\system", current_account}


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL integration test")
def test_cloud_auth_database_is_created_with_restricted_acl(
    tmp_path: Path,
) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        cloud_auth_enabled=True,
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
    )
    store = initialize_cloud_auth(settings)
    assert store is not None

    script = (
        "$acl = Get-Acl -LiteralPath '"
        + str(settings.cloud_auth_db_path).replace("'", "''")
        + "'; @($acl.Access | ForEach-Object { $_.IdentityReference.Value })"
        + " | ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        check=True,
        capture_output=True,
        text=True,
        env=_windows_powershell_env(),
    )
    assert result.stdout, result.stderr
    payload = json.loads(result.stdout)
    values = [payload] if isinstance(payload, str) else payload
    identities = {str(value).strip().casefold() for value in values}
    current_account = (
        f"{os.environ.get('USERDOMAIN', '')}\\{os.environ['USERNAME']}".strip("\\")
    ).casefold()
    assert identities == {"nt authority\\system", current_account}
