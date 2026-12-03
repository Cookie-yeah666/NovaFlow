from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

from app.science.datasets import read_frame_path
from app.science.methods import run_method


def _safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(item) for item in value]
    if hasattr(value, "item"):
        try:
            return _safe(value.item())
        except Exception:  # noqa: BLE001
            pass
    return str(value)


def execute_payload(payload: dict[str, Any]) -> dict[str, Any]:
    storage_path = str(payload["storage_path"])
    frame = read_frame_path(storage_path)
    result, validation = run_method(
        str(payload["method_id"]),
        frame,
        dict(payload.get("parameters") or {}),
        dict(payload.get("units") or {}),
    )
    return {
        "ok": True,
        "results": _safe(result),
        "validation": _safe(validation),
        "rows": int(len(frame.index)),
        "columns": int(len(frame.columns)),
    }


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: python -m app.science.runner INPUT OUTPUT")
    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])
    if os.name != "nt":
        try:
            import resource

            parent_pid = int(os.environ.get("SCIENCE_PARENT_PID", "0") or 0)
            if parent_pid and os.getppid() != parent_pid:
                raise SystemExit("parent process is no longer available")
            cpu_seconds = int(
                os.environ.get("SCIENCE_PROCESS_CPU_SECONDS", "75")
            )
            memory_mb = int(
                os.environ.get("SCIENCE_PROCESS_MEMORY_MB", "2048")
            )
            resource.setrlimit(
                resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 2)
            )
            memory_bytes = memory_mb * 1024 * 1024
            resource.setrlimit(
                resource.RLIMIT_AS, (memory_bytes, memory_bytes)
            )
        except (ImportError, OSError, ValueError):
            pass
    try:
        payload = json.loads(input_path.read_text(encoding="utf-8"))
        response = execute_payload(payload)
    except BaseException as exc:  # noqa: BLE001
        response = {
            "ok": False,
            "error": str(exc) or exc.__class__.__name__,
            "error_type": exc.__class__.__name__,
        }
    output_path.write_text(
        json.dumps(response, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
    sys.exit(0 if response.get("ok") else 2)


if __name__ == "__main__":
    main()
