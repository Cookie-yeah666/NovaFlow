from __future__ import annotations

import os
import subprocess
from pathlib import Path


def restrict_windows_acl(path: Path, *, directory: bool = False) -> None:
    if os.name != "nt":
        return
    target = str(Path(path).resolve())
    user_name = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    account = f"{domain}\\{user_name}" if domain and user_name else user_name
    if not account:
        raise RuntimeError("无法确定当前 Windows 账户")
    permission = f"{account}:(OI)(CI)F" if directory else f"{account}:F"
    result = subprocess.run(
        [
            "icacls",
            target,
            "/inheritance:r",
            "/grant:r",
            permission,
            "SYSTEM:(OI)(CI)F" if directory else "SYSTEM:F",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise OSError(
            f"无法收紧 Windows ACL：{target}：{result.stderr.strip() or result.stdout.strip()}"
        )
