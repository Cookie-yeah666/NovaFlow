from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from app.deps import get_container
from app.main import create_app


ROOT = Path(__file__).resolve().parents[1]


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/v1/experience/login",
        json={"student_id": "2527405091", "password": "740591"},
    )
    assert response.status_code == 200


class _MockModel(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        self.rfile.read(length)
        content = (
            '<agent_action>{"type":"final","content":'
            '"该任务由独立 Worker 进程完成。"}</agent_action>'
        )
        body = json.dumps(
            {
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": "stop",
                    }
                ]
            },
            ensure_ascii=False,
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        return


class _CrashRecoveryModel(BaseHTTPRequestHandler):
    _lock = threading.Lock()
    _blocked_once = False
    _started_event = threading.Event()

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        text = json.dumps(payload, ensure_ascii=False)
        if "crash-recovery-task" in text:
            with self._lock:
                should_block = not self.__class__._blocked_once
                self.__class__._blocked_once = True
            if should_block:
                self.__class__._started_event.set()
                time.sleep(30)
            content = (
                '<agent_action>{"type":"final","content":'
                '"Worker 重启后恢复并完成任务。"}</agent_action>'
            )
        else:
            content = (
                '<agent_action>{"type":"final","content":"模型连接正常"}</agent_action>'
            )
        body = json.dumps(
            {
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": "stop",
                    }
                ]
            },
            ensure_ascii=False,
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        return


def test_separate_worker_process_completes_task_after_web_session_restart(
    monkeypatch,
) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
    server = ThreadingHTTPServer(("127.0.0.1", port), _MockModel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    container = get_container()
    monkeypatch.setattr(container.settings, "agent_worker_mode", "queue")
    try:
        with TestClient(create_app()) as client:
            _login(client)
            created = client.post(
                "/api/v1/learning/model-profiles",
                json={
                    "name": "Worker Process Model",
                    "provider": "custom",
                    "model": "worker-process-model",
                    "base_url": f"http://127.0.0.1:{port}/v1",
                    "api_key": "sk-worker-process",
                },
            )
            assert created.status_code == 200, created.text
            profile_id = created.json()["id"]
            tested = client.post(
                f"/api/v1/learning/model-profiles/{profile_id}/test"
            )
            assert tested.status_code == 200, tested.text
            activated = client.post(
                f"/api/v1/learning/model-profiles/{profile_id}/activate"
            )
            assert activated.status_code == 200, activated.text
            task_response = client.post(
                "/api/v1/agent/tasks",
                json={"message": "请由独立 Worker 回答"},
            )
            assert task_response.status_code == 200
            task_id = task_response.json()["task"]["id"]
            assert task_response.json()["task"]["status"] == "queued"

        env = {
            **os.environ,
            "STUDYFORGE_AGENT_WORKER_MODE": "queue",
            "PYTHONUTF8": "1",
        }
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.agent.worker",
                "--once",
                "--worker-id",
                "process-test-worker",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert completed.returncode == 0, completed.stderr

        deadline = time.monotonic() + 10
        task = None
        with TestClient(create_app()) as restarted_client:
            _login(restarted_client)
            while time.monotonic() < deadline:
                response = restarted_client.get(
                    f"/api/v1/agent/tasks/{task_id}"
                )
                assert response.status_code == 200
                task = response.json()
                if task["status"] in {"completed", "failed"}:
                    break
                time.sleep(0.1)
        assert task is not None
        assert task["status"] == "completed", task
        assert task["attempts"] == 1
        conversation = get_container().learning_store.get_ai_conversation(
            task["conversation_id"],
            "2527405091",
        )
        assert conversation
        assert "独立 Worker" in conversation["messages"][-1]["content"]
    finally:
        server.shutdown()


def test_worker_crash_lease_is_recovered_by_replacement_process(monkeypatch) -> None:
    _CrashRecoveryModel._blocked_once = False
    _CrashRecoveryModel._started_event.clear()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
    server = ThreadingHTTPServer(("127.0.0.1", port), _CrashRecoveryModel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    container = get_container()
    monkeypatch.setattr(container.settings, "agent_worker_mode", "queue")
    try:
        with TestClient(create_app()) as client:
            _login(client)
            profile = client.post(
                "/api/v1/learning/model-profiles",
                json={
                    "name": "Worker Crash Model",
                    "provider": "custom",
                    "model": "worker-crash-model",
                    "base_url": f"http://127.0.0.1:{port}/v1",
                    "api_key": "sk-worker-crash",
                },
            )
            assert profile.status_code == 200, profile.text
            profile_id = profile.json()["id"]
            assert client.post(
                f"/api/v1/learning/model-profiles/{profile_id}/test"
            ).status_code == 200
            assert client.post(
                f"/api/v1/learning/model-profiles/{profile_id}/activate"
            ).status_code == 200
            task_response = client.post(
                "/api/v1/agent/tasks",
                json={"message": "crash-recovery-task 请回答"},
            )
            task_id = task_response.json()["task"]["id"]

        env = {
            **os.environ,
            "STUDYFORGE_AGENT_WORKER_MODE": "queue",
            "PYTHONUTF8": "1",
        }
        first_worker = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "app.agent.worker",
                "--once",
                "--worker-id",
                "crash-worker-1",
                "--lease-seconds",
                "2",
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 10
        running = None
        while time.monotonic() < deadline:
            running = container.agent_store.get_task(task_id, "2527405091")
            if running and running["status"] == "running":
                break
            time.sleep(0.1)
        assert running and running["status"] == "running"
        assert _CrashRecoveryModel._started_event.wait(timeout=10)
        first_worker.kill()
        first_worker.wait(timeout=10)
        time.sleep(4)
        replacement = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.agent.worker",
                "--once",
                "--worker-id",
                "crash-worker-2",
                "--lease-seconds",
                "10",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert replacement.returncode == 0, replacement.stderr
        recovered = container.agent_store.get_task(task_id, "2527405091")
        assert recovered and recovered["status"] == "completed", recovered
        assert recovered["attempts"] == 2
    finally:
        server.shutdown()
