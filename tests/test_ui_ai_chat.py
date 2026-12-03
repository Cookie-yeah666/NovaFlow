from __future__ import annotations

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from app.deps import get_container
from app.main import create_app


class ChatModelHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        self.rfile.read(length)
        body = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": "你好，我是 NovaFlow 学习助手。有什么想一起解决的？"
                        },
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


def test_normal_chat_returns_model_message_without_agent_task() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), ChatModelHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    unique = uuid.uuid4().hex[:8]
    try:
        with TestClient(create_app()) as client:
            login = client.post(
                "/api/v1/experience/login",
                json={"student_id": "2527405091", "password": "740591"},
            )
            assert login.status_code == 200
            profile = client.post(
                "/api/v1/learning/model-profiles",
                json={
                    "name": f"普通聊天-{unique}",
                    "provider": "custom",
                    "model": f"chat-{unique}",
                    "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                    "api_key": "sk-chat-test",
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
            tasks_before = client.get("/api/v1/agent/tasks", params={"limit": 200}).json()

            response = client.post(
                "/api/v1/learning/ai/chat",
                json={"message": "你好", "conversation_id": ""},
            )
            tasks_after = client.get("/api/v1/agent/tasks", params={"limit": 200}).json()
    finally:
        server.shutdown()

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["conversation"]["messages"][-2]["role"] == "user"
    assert payload["conversation"]["messages"][-1]["role"] == "assistant"
    assert "你好" in payload["assistant_message"]["content"]
    assert payload["conversation"]["messages"][-1]["content"] == payload["assistant_message"]["content"]
    assert tasks_after.get("items", []) == tasks_before.get("items", [])


def test_missing_model_chat_error_is_user_readable() -> None:
    container = get_container()
    owner = f"no-model-{uuid.uuid4().hex[:8]}"

    try:
        container.learning.chat(owner, message="你好")
    except ValueError as exc:
        message = str(exc)
    else:
        raise AssertionError("Expected missing model error")

    assert "配置" in message
    assert "Traceback" not in message


def test_frontend_separates_normal_chat_from_agent_execution() -> None:
    root = Path(__file__).resolve().parents[1]
    agent_script = (root / "static" / "agent-workspace.js").read_text(encoding="utf-8")
    app_script = (root / "static" / "app.js").read_text(encoding="utf-8")

    assert "/api/v1/learning/ai/chat" in app_script
    assert "A.mode !== 'agent'" in agent_script
    assert "renderStudyForgeChat" in app_script
    assert "服务器资源" in app_script or "2 核" in app_script
