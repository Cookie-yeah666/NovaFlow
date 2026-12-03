from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable


def _set_parent_death_signal() -> None:
    if os.name == "nt":
        return
    try:
        import ctypes
        import signal

        libc = ctypes.CDLL("libc.so.6")
        libc.prctl(1, signal.SIGTERM)
    except Exception:  # noqa: BLE001
        pass


def _assign_windows_job(
    pid: int,
    *,
    memory_limit_mb: int,
    cpu_seconds: int,
) -> Any:
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
            ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    handle = kernel32.CreateJobObjectW(None, None)
    if not handle:
        return None
    process_handle = kernel32.OpenProcess(0x0200 | 0x0400, False, pid)
    if not process_handle:
        kernel32.CloseHandle(handle)
        return None
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
    if memory_limit_mb > 0:
        info.BasicLimitInformation.LimitFlags |= 0x100  # PROCESS_MEMORY
        info.ProcessMemoryLimit = memory_limit_mb * 1024 * 1024
    if cpu_seconds > 0:
        info.BasicLimitInformation.LimitFlags |= 0x2  # PROCESS_TIME
        info.BasicLimitInformation.PerProcessUserTimeLimit = int(
            cpu_seconds * 10_000_000
        )
    result = kernel32.SetInformationJobObject(
        handle, 9, ctypes.byref(info), ctypes.sizeof(info)
    )
    assigned = kernel32.AssignProcessToJobObject(handle, process_handle)
    kernel32.CloseHandle(process_handle)
    if not result or not assigned:
        kernel32.CloseHandle(handle)
        return None
    return handle


def _close_windows_job(handle: Any) -> None:
    if not handle:
        return
    import ctypes

    ctypes.WinDLL("kernel32").CloseHandle(handle)


def _terminate_process_tree(process: subprocess.Popen[Any]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    else:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def run_registered_process(
    payload: dict[str, Any],
    *,
    timeout_seconds: int,
    heartbeat_seconds: float,
    heartbeat: Callable[[], bool],
    cancel_requested: Callable[[], bool],
    grace_seconds: float = 2.0,
    temp_root: Path | None = None,
    runner_command: list[str] | None = None,
    memory_limit_mb: int = 2048,
    cpu_seconds: int = 75,
) -> dict[str, Any]:
    """Run one registered method in a killable child process."""
    root = temp_root or Path(tempfile.gettempdir())
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="science-job-", dir=root) as temp:
        temp_path = Path(temp)
        input_path = temp_path / "input.json"
        output_path = temp_path / "output.json"
        log_path = temp_path / "runner.log"
        error_path = temp_path / "runner.err"
        input_path.write_text(
            json.dumps(payload, ensure_ascii=False, allow_nan=False),
            encoding="utf-8",
        )
        command = runner_command or [
            sys.executable,
            "-m",
            "app.science.runner",
            str(input_path),
            str(output_path),
        ]
        env = {
            **os.environ,
            "PYTHONUNBUFFERED": "1",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "SCIENCE_PARENT_PID": str(os.getpid()),
            "SCIENCE_PROCESS_MEMORY_MB": str(max(128, memory_limit_mb)),
            "SCIENCE_PROCESS_CPU_SECONDS": str(max(1, cpu_seconds)),
        }
        creationflags = 0
        if os.name == "nt":
            creationflags = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        started = time.monotonic()
        next_heartbeat = started + max(1.0, heartbeat_seconds)
        timed_out = False
        cancelled = False
        heartbeat_lost = False
        with log_path.open("w", encoding="utf-8") as stdout, error_path.open(
            "w", encoding="utf-8"
        ) as stderr:
            process = subprocess.Popen(
                command,
                cwd=Path(__file__).resolve().parents[2],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                creationflags=creationflags,
                preexec_fn=_set_parent_death_signal if os.name != "nt" else None,
            )
            job_handle = _assign_windows_job(
                process.pid,
                memory_limit_mb=max(128, memory_limit_mb),
                cpu_seconds=max(1, cpu_seconds),
            )
            resource_limit_engine = (
                "windows_job_object"
                if os.name == "nt" and job_handle
                else "posix_rlimit" if os.name != "nt"
                else "unlimited_platform_fallback"
            )
            while process.poll() is None:
                now = time.monotonic()
                if now - started >= max(1, timeout_seconds):
                    timed_out = True
                    _terminate_process_tree(process)
                    break
                if cancel_requested():
                    cancelled = True
                    _terminate_process_tree(process)
                    break
                if now >= next_heartbeat:
                    if not heartbeat():
                        heartbeat_lost = True
                        _terminate_process_tree(process)
                        break
                    next_heartbeat = now + max(1.0, heartbeat_seconds)
                time.sleep(min(0.25, max(0.05, heartbeat_seconds / 2)))
            try:
                process.wait(timeout=max(1, grace_seconds))
            except subprocess.TimeoutExpired:
                _terminate_process_tree(process)
            _close_windows_job(job_handle)
        log_text = log_path.read_text(encoding="utf-8", errors="replace")[-50_000:]
        error_text = error_path.read_text(encoding="utf-8", errors="replace")[-20_000:]
        elapsed = round(time.monotonic() - started, 3)
        if timed_out:
            return {
                "status": "timed_out",
                "error": f"计算超过 {timeout_seconds} 秒，子进程已终止",
                "log": log_text,
                "process_log": error_text,
                "elapsed_seconds": elapsed,
                "pid": process.pid,
                "resource_limit_engine": resource_limit_engine,
            }
        if cancelled:
            return {
                "status": "cancelled",
                "error": "用户取消，子进程已终止",
                "log": log_text,
                "process_log": error_text,
                "elapsed_seconds": elapsed,
                "pid": process.pid,
                "resource_limit_engine": resource_limit_engine,
            }
        if heartbeat_lost:
            return {
                "status": "failed",
                "error": "Worker 租约续期失败，子进程已终止",
                "log": log_text,
                "process_log": error_text,
                "elapsed_seconds": elapsed,
                "pid": process.pid,
                "resource_limit_engine": resource_limit_engine,
            }
        if not output_path.exists():
            return {
                "status": "failed",
                "error": (
                    f"计算子进程异常退出（code={process.returncode}）"
                    + (f"：{error_text[-1000:]}" if error_text else "")
                ),
                "log": log_text,
                "process_log": error_text,
                "elapsed_seconds": elapsed,
                "pid": process.pid,
                "resource_limit_engine": resource_limit_engine,
            }
        output = json.loads(output_path.read_text(encoding="utf-8"))
        if not output.get("ok"):
            return {
                "status": "failed",
                "error": str(output.get("error") or "科学计算失败"),
                "error_type": str(output.get("error_type") or ""),
                "log": log_text,
                "process_log": error_text,
                "elapsed_seconds": elapsed,
                "pid": process.pid,
                "resource_limit_engine": resource_limit_engine,
            }
        output.update(
            {
                "status": "succeeded",
                "log": log_text,
                "process_log": error_text,
                "elapsed_seconds": elapsed,
                "pid": process.pid,
                "resource_limit_engine": resource_limit_engine,
            }
        )
        return output
