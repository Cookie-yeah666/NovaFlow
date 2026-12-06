from __future__ import annotations

import argparse
import json
import secrets
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.libretv_runtime import LibreTVRuntime


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke-test the bundled LibreTV sidecar")
    parser.add_argument(
        "--runtime-root",
        type=Path,
        default=ROOT / "desktop" / "src-tauri" / "resources" / "runtime",
    )
    args = parser.parse_args()
    runtime_root = args.runtime_root.resolve()
    runtime = LibreTVRuntime(
        Settings(
            libretv_enabled=True,
            libretv_root=runtime_root / "integrations" / "libretv",
            libretv_node=runtime_root / "node.exe",
            libretv_port=free_port(),
            libretv_password=secrets.token_urlsafe(24),
        ),
        startup_timeout=45.0,
    )
    started = runtime.start()
    try:
        status = runtime.status()
        print(json.dumps({"started": started, **status}, ensure_ascii=False))
        if not runtime.is_healthy():
            raise SystemExit("bundled LibreTV sidecar did not become healthy")
    finally:
        runtime.stop()


if __name__ == "__main__":
    main()
