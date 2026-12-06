"""Verify that source and package version declarations match VERSION."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def main() -> int:
    version = read("VERSION").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        print(f"invalid VERSION: {version!r}", file=sys.stderr)
        return 1

    declarations = {
        "desktop/package.json": json.loads(read("desktop/package.json"))["version"],
        "desktop/package-lock.json": json.loads(read("desktop/package-lock.json"))["version"],
        "desktop/package-lock.json packages": json.loads(read("desktop/package-lock.json"))["packages"][""]["version"],
        "desktop/src-tauri/tauri.conf.json": json.loads(read("desktop/src-tauri/tauri.conf.json"))["version"],
        "desktop/src-tauri/Cargo.toml": tomllib.loads(read("desktop/src-tauri/Cargo.toml"))["package"]["version"],
    }
    patterns = {
        "app/config.py": r'app_version:\s*str\s*=\s*"([^"]+)"',
        "scripts/desktop/build_windows.ps1": r'\$Candidate\s*=\s*"([^"]+)"',
        "scripts/desktop/build_secure_candidate.py": r'--label",\s*default="([^"]+)"',
        "scripts/desktop/finalize_candidate.py": r'--label",\s*default="([^"]+)"',
        "static/portal/guide.html": r'&quot;version&quot;:\s*&quot;([^&]+)&quot;|"version":\s*"([^"]+)"',
    }
    for path, pattern in patterns.items():
        match = re.search(pattern, read(path))
        declarations[path] = next((group for group in match.groups() if group), "") if match else "<missing>"

    mismatches = {path: value for path, value in declarations.items() if value != version}
    if mismatches:
        for path, value in mismatches.items():
            print(f"{path}: {value!r} != {version!r}", file=sys.stderr)
        return 1
    print(f"version {version} is consistent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
