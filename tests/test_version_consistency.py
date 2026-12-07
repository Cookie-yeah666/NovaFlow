from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_declared_versions_are_consistent() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "release" / "check_version.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "version 0.5.0 is consistent" in completed.stdout
