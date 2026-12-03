from __future__ import annotations

import base64
import io
import json
import time
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.agent.workspace import WorkspaceError, WorkspaceService
from app.agent.runtime import parse_agent_action
from app.agent.permissions import PermissionManager
from app.agent.terminal import TerminalService
from app.agent.worker import AgentWorker
from app.deps import get_container
from app.main import create_app


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/v1/experience/login",
        json={"student_id": "2527405091", "password": "740591"},
    )
    assert response.status_code == 200


def _encode(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def _create_workspace(client: TestClient, name: str, permission: str = "full") -> dict:
    response = client.post(
        "/api/v1/agent/workspaces",
        json={"name": name, "permission": permission},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _wait_task(client: TestClient, task_id: str, timeout: float = 12.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/agent/tasks/{task_id}")
        assert response.status_code == 200, response.text
        task = response.json()
        if task["status"] in {"completed", "failed", "waiting_approval", "cancelled"}:
            return task
        time.sleep(0.1)
    raise AssertionError("Agent task did not settle")


def test_workspace_path_sandbox_rejects_traversal_and_symlink(tmp_path) -> None:
    service = WorkspaceService(tmp_path)
    _, _, root = service.create_storage("user-a")
    service.write_text(str(root), "src/main.py", "print('ok')\n")
    assert service.read_text(str(root), "src/main.py")["content"].startswith("print")
    with pytest.raises(WorkspaceError):
        service.read_text(str(root), "../secret.txt")
    with pytest.raises(WorkspaceError):
        service.write_text(str(root), ".env", "TOKEN=secret")


def test_agent_action_parser_keeps_markdown_code_inside_final_json() -> None:
    payload = json.dumps(
        {
            "type": "final",
            "content": "完成\n\n```python\nprint('ok')\n```",
        },
        ensure_ascii=False,
    )
    action = parse_agent_action(payload)
    assert action is not None
    assert action["type"] == "final"
    assert "```python" in action["content"]


def test_docker_execution_command_has_resource_and_network_limits(tmp_path) -> None:
    workspace = WorkspaceService(tmp_path)
    _, _, root = workspace.create_storage("docker-user")
    terminal = TerminalService(
        workspace,
        PermissionManager(),
        enabled=True,
        docker_available=True,
        docker_image="studyforge-python-sandbox:test",
    )
    args, cwd, env, container_name = terminal._prepare(
        root_path=str(root),
        command="python main.py",
        cwd="",
        task_id="task_docker_test",
    )
    assert terminal.execution_mode == "docker"
    assert cwd == str(root.resolve())
    assert env is not None
    assert container_name.startswith("studyforge-task-docker-test-")
    assert "--network" in args and args[args.index("--network") + 1] == "none"
    assert "--cap-drop" in args and "ALL" in args
    assert "--read-only" in args
    assert "--memory" in args and "1g" in args
    install_args, _, _, _ = terminal._prepare(
        root_path=str(root),
        command="pip install requests",
        cwd="",
        task_id="task_docker_install",
    )
    assert install_args[install_args.index("--network") + 1] == "bridge"


def test_production_without_docker_does_not_fallback_to_local(tmp_path) -> None:
    workspace = WorkspaceService(tmp_path)
    _, _, root = workspace.create_storage("production-user")
    workspace.write_text(str(root), "main.py", "print('unsafe')\n")
    terminal = TerminalService(
        workspace,
        PermissionManager(),
        enabled=False,
        docker_available=False,
        docker_image="",
    )
    assert terminal.execution_mode == "disabled"
    with pytest.raises(WorkspaceError):
        terminal.run(
            task_id="production-test",
            root_path=str(root),
            command="python main.py",
            cwd="",
            timeout_ms=5000,
        )


def test_zip_rejects_path_traversal(tmp_path) -> None:
    service = WorkspaceService(tmp_path)
    _, _, root = service.create_storage("user-a")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../escape.txt", "bad")
    with pytest.raises(WorkspaceError):
        service.extract_zip(str(root), buffer.getvalue())


def test_workspace_file_api_persists_changes_and_rollback() -> None:
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "课程项目")
        workspace_id = workspace["id"]
        uploaded = client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={"files": [{"path": "main.py", "content_base64": _encode("x = 1\n")}]},
        )
        assert uploaded.status_code == 200, uploaded.text
        tree = client.get(f"/api/v1/agent/workspaces/{workspace_id}/tree")
        assert tree.status_code == 200
        assert any(item["path"] == "main.py" for item in tree.json()["items"])
        written = client.put(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            json={"path": "main.py", "content": "x = 2\n"},
        )
        assert written.status_code == 200, written.text
        change_id = written.json()["change_id"]
        assert "-x = 1" in written.json()["diff"]
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "main.py"},
        ).json()["content"] == "x = 2\n"
        rolled_back = client.post(f"/api/v1/agent/changes/{change_id}/rollback")
        assert rolled_back.status_code == 200, rolled_back.text
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "main.py"},
        ).json()["content"] == "x = 1\n"
        read_only = _create_workspace(client, "只读项目", permission="project")
        blocked = client.put(
            f"/api/v1/agent/workspaces/{read_only['id']}/file",
            json={"path": "blocked.py", "content": "bad = True\n"},
        )
        assert blocked.status_code == 400


def test_workspace_is_owner_scoped() -> None:
    with TestClient(create_app()) as owner_client:
        _login(owner_client)
        workspace = _create_workspace(owner_client, "私有工作区")
        workspace_id = workspace["id"]
    with TestClient(create_app()) as other_client:
        response = other_client.get(f"/api/v1/agent/workspaces/{workspace_id}/tree")
        assert response.status_code == 404


def test_terminal_runs_real_python_inside_workspace() -> None:
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "终端测试")
        workspace_id = workspace["id"]
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "check.py",
                        "content_base64": _encode("print('REAL_OUTPUT')\n"),
                    }
                ]
            },
        )
        response = client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/terminal",
            json={"command": "python check.py", "timeout_ms": 5000},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["success"] is True
        assert "REAL_OUTPUT" in body["stdout"]
        blocked = client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/terminal",
            json={"command": "python check.py && echo bad", "timeout_ms": 5000},
        )
        assert blocked.status_code == 400


def test_background_process_can_be_listed_and_stopped() -> None:
    container = get_container()
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "后台命令")
        workspace_id = workspace["id"]
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "wait.py",
                        "content_base64": _encode(
                            "import time\nprint('started', flush=True)\ntime.sleep(10)\n"
                        ),
                    }
                ]
            },
        )
        stored = container.agent_store.get_workspace(workspace_id, "2527405091")
        assert stored
        started = container.agent_terminal.start_background(
            task_id="manual_background_test",
            owner_id="2527405091",
            workspace_id=workspace_id,
            root_path=stored["root_path"],
            command="python wait.py",
        )
        listed = client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/background"
        )
        assert listed.status_code == 200
        item = next(
            item
            for item in listed.json()["items"]
            if item["backgroundId"] == started["backgroundId"]
        )
        assert item["running"] is True
        stopped = client.post(
            f"/api/v1/agent/background/{started['backgroundId']}/stop"
        )
        assert stopped.status_code == 200
        assert stopped.json()["stopped"] is True


def test_agent_reads_patches_and_runs_real_tests(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    responses = iter(
        [
            {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "test_sample.py"},
                "reason": "先读取失败的测试",
            },
            {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "sample.py"},
                "reason": "读取待修改实现",
            },
            {
                "type": "tool_call",
                "tool": "write_file",
                "arguments": {
                    "path": "sample.py",
                    "content": "def add(a, b):\n    return a + b\n",
                    "reason": "修复加法实现",
                },
            },
            {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python -m pytest -q", "timeout_ms": 10000},
                "reason": "运行真实测试",
            },
            {"type": "final", "content": "已修复 `sample.py`，真实测试通过。"},
        ]
    )

    def fake_complete(owner_id, messages, **kwargs):
        del owner_id, messages, kwargs
        return f"<agent_action>{json.dumps(next(responses), ensure_ascii=False)}</agent_action>"

    monkeypatch.setattr(container.agent_model, "complete", fake_complete)
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "自动修复项目")
        workspace_id = workspace["id"]
        uploaded = client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "sample.py",
                        "content_base64": _encode(
                            "def add(a, b):\n    return a - b\n"
                        ),
                    },
                    {
                        "path": "test_sample.py",
                        "content_base64": _encode(
                            "from sample import add\n\n"
                            "def test_add():\n"
                            "    assert add(2, 3) == 5\n"
                        ),
                    },
                ]
            },
        )
        assert uploaded.status_code == 200
        created = client.post(
            "/api/v1/agent/tasks",
            json={
                "workspace_id": workspace_id,
                "message": "读取测试，修复 sample.py，然后运行测试",
            },
        )
        assert created.status_code == 200, created.text
        task_id = created.json()["task"]["id"]
        task = _wait_task(client, task_id)
        assert task["status"] == "completed", task
        fixed = client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "sample.py"},
        ).json()["content"]
        assert "return a + b" in fixed
        events = container.agent_store.list_events(task_id, "2527405091")
        event_api = client.get(f"/api/v1/agent/tasks/{task_id}/event-list")
        assert event_api.status_code == 200
        assert event_api.json()["items"][0]["eventType"] == "task.created"
        event_types = {item["eventType"] for item in events}
        assert {"tool.started", "tool.succeeded", "terminal.output", "assistant.completed"}.issubset(
            event_types
        )
        terminal_events = [
            item for item in events if item["eventType"] == "terminal.output"
        ]
        assert terminal_events
        assert terminal_events[-1]["payload"]["exitCode"] == 0, terminal_events[-1]
        rolled_back = client.post(f"/api/v1/agent/tasks/{task_id}/rollback")
        assert rolled_back.status_code == 200, rolled_back.text
        assert rolled_back.json()["restored"] == ["sample.py"]
        restored = client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "sample.py"},
        ).json()["content"]
        assert "return a - b" in restored


def test_existing_file_must_be_read_before_modify(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    responses = iter(
        [
            {
                "type": "tool_call",
                "tool": "write_file",
                "arguments": {"path": "sample.py", "content": "unsafe = True\n"},
            },
            {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "sample.py"},
            },
            {
                "type": "tool_call",
                "tool": "write_file",
                "arguments": {"path": "sample.py", "content": "safe = True\n"},
            },
            {"type": "final", "content": "已先读取原文，再完成修改。"},
        ]
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: f"<agent_action>{json.dumps(next(responses))}</agent_action>",
    )
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "上下文校验")
        workspace_id = workspace["id"]
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "sample.py",
                        "content_base64": _encode("safe = False\n"),
                    }
                ]
            },
        )
        created = client.post(
            "/api/v1/agent/tasks",
            json={"workspace_id": workspace_id, "message": "修改 sample.py"},
        )
        task_id = created.json()["task"]["id"]
        task = _wait_task(client, task_id)
        assert task["status"] == "completed"
        events = container.agent_store.list_events(task_id, "2527405091")
        guard_failures = [
            item
            for item in events
            if item["eventType"] == "tool.failed"
            and "先使用 read_file" in (item["payload"].get("message") or "")
        ]
        assert guard_failures
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "sample.py"},
        ).json()["content"] == "safe = True\n"


def test_premature_final_after_failed_test_requests_repair(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    responses = iter(
        [
            {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "check.py"},
            },
            {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python check.py", "timeout_ms": 5000},
            },
            {"type": "final", "content": "已经完成。"},
            {
                "type": "tool_call",
                "tool": "write_file",
                "arguments": {"path": "check.py", "content": "print('fixed')\n"},
            },
            {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python check.py", "timeout_ms": 5000},
            },
            {"type": "final", "content": "已分析真实错误并修复，复测通过。"},
        ]
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: f"<agent_action>{json.dumps(next(responses))}</agent_action>",
    )
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "自动修复校验")
        workspace_id = workspace["id"]
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "check.py",
                        "content_base64": _encode("raise SystemExit(1)\n"),
                    }
                ]
            },
        )
        created = client.post(
            "/api/v1/agent/tasks",
            json={"workspace_id": workspace_id, "message": "修复脚本并验证"},
        )
        task_id = created.json()["task"]["id"]
        task = _wait_task(client, task_id)
        assert task["status"] == "completed", task
        events = container.agent_store.list_events(task_id, "2527405091")
        assert any(item["eventType"] == "agent.repair_requested" for item in events)
        summary = task["state"]["execution_summary"]
        assert summary["filesChanged"] == ["check.py"]
        assert summary["tests"] == [] or all(
            item["exitCode"] == 0 for item in summary["tests"]
        )


def test_failed_verification_cannot_end_as_completed(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(container.settings, "agent_max_repairs", 1)
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    responses = iter(
        [
            {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "check.py"},
            },
            {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python check.py", "timeout_ms": 5000},
            },
            {"type": "final", "content": "已经完成。"},
            {"type": "final", "content": "仍然声称完成。"},
        ]
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: f"<agent_action>{json.dumps(next(responses))}</agent_action>",
    )
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "失败终止状态")
        workspace_id = workspace["id"]
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "check.py",
                        "content_base64": _encode("raise SystemExit(1)\n"),
                    }
                ]
            },
        )
        created = client.post(
            "/api/v1/agent/tasks",
            json={"workspace_id": workspace_id, "message": "运行失败脚本"},
        )
        task_id = created.json()["task"]["id"]
        task = _wait_task(client, task_id)
        assert task["status"] == "failed"
        assert "任务未完成" in task["error"] or "任务未完成" in task["state"]["final_content"]
        conversation = client.get(
            f"/api/v1/learning/ai/conversations/{task['conversation_id']}"
        ).json()
        assert "任务未完成" in conversation["messages"][-1]["content"]


def test_terminal_file_changes_are_tracked_and_rolled_back(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    responses = iter(
        [
            {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python generate.py", "timeout_ms": 5000},
            },
            {"type": "final", "content": "文件生成完成。"},
        ]
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: f"<agent_action>{json.dumps(next(responses))}</agent_action>",
    )
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "命令快照")
        workspace_id = workspace["id"]
        script = (
            "from pathlib import Path\n"
            "Path('generated.txt').write_text('new', encoding='utf-8')\n"
            "Path('input.txt').write_text('changed', encoding='utf-8')\n"
            "Path('deleted.txt').unlink()\n"
            "Path('old.txt').rename('renamed.txt')\n"
        )
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {"path": "generate.py", "content_base64": _encode(script)},
                    {"path": "input.txt", "content_base64": _encode("original")},
                    {"path": "deleted.txt", "content_base64": _encode("delete-me")},
                    {"path": "old.txt", "content_base64": _encode("rename-me")},
                ]
            },
        )
        created = client.post(
            "/api/v1/agent/tasks",
            json={"workspace_id": workspace_id, "message": "运行文件生成脚本"},
        )
        task_id = created.json()["task"]["id"]
        task = _wait_task(client, task_id)
        assert task["status"] == "completed", task
        changes = client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/changes"
        ).json()["items"]
        terminal_changes = [item for item in changes if item["source"] == "terminal"]
        change_types = {item["change_type"] for item in terminal_changes}
        assert {"added", "modified", "deleted", "renamed"}.issubset(change_types)
        assert all(item["tool_call_id"] for item in terminal_changes)
        assert all(item["before_artifact"] or item["after_artifact"] for item in terminal_changes)
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "generated.txt"},
        ).status_code == 200
        rolled_back = client.post(f"/api/v1/agent/tasks/{task_id}/rollback")
        assert rolled_back.status_code == 200, rolled_back.text
        assert not rolled_back.json()["conflicts"]
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "input.txt"},
        ).json()["content"] == "original"
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "deleted.txt"},
        ).status_code == 200
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "old.txt"},
        ).status_code == 200
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "generated.txt"},
        ).status_code == 400
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "renamed.txt"},
        ).status_code == 400


def test_task_rollback_detects_manual_edits_after_command(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    responses = iter(
        [
            {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python generate.py", "timeout_ms": 5000},
            },
            {"type": "final", "content": "已生成。"},
        ]
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: f"<agent_action>{json.dumps(next(responses))}</agent_action>",
    )
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "手动冲突")
        workspace_id = workspace["id"]
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "generate.py",
                        "content_base64": _encode(
                            "from pathlib import Path\nPath('generated.txt').write_text('agent')\n"
                        ),
                    }
                ]
            },
        )
        created = client.post(
            "/api/v1/agent/tasks",
            json={"workspace_id": workspace_id, "message": "生成文件"},
        )
        task_id = created.json()["task"]["id"]
        _wait_task(client, task_id)
        manual = client.put(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            json={"path": "generated.txt", "content": "manual edit"},
        )
        assert manual.status_code == 200
        result = client.post(f"/api/v1/agent/tasks/{task_id}/rollback")
        assert result.status_code == 200, result.text
        assert result.json()["conflicts"]
        assert client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "generated.txt"},
        ).json()["content"] == "manual edit"


def test_approval_denial_prevents_write(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    responses = iter(
        [
            {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "sample.py"},
            },
            {
                "type": "tool_call",
                "tool": "write_file",
                "arguments": {
                    "path": "sample.py",
                    "content": "MUST_NOT_WRITE = True\n",
                },
            },
            {"type": "final", "content": "用户拒绝了写入，文件保持不变。"},
        ]
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: f"<agent_action>{json.dumps(next(responses))}</agent_action>",
    )
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "审批项目", permission="approval")
        workspace_id = workspace["id"]
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "sample.py",
                        "content_base64": _encode("SAFE = True\n"),
                    }
                ]
            },
        )
        created = client.post(
            "/api/v1/agent/tasks",
            json={
                "workspace_id": workspace_id,
                "message": "把 sample.py 改成 MUST_NOT_WRITE",
            },
        )
        task_id = created.json()["task"]["id"]
        waiting = _wait_task(client, task_id)
        assert waiting["status"] == "waiting_approval"
        approvals = client.get(f"/api/v1/agent/tasks/{task_id}/approvals").json()["items"]
        assert approvals and approvals[0]["status"] == "pending"
        approval_preview = approvals[0]["payload"]["preview"]
        assert approval_preview["path"] == "sample.py"
        assert "+MUST_NOT_WRITE = True" in approval_preview["diff"]
        decided = client.post(
            f"/api/v1/agent/approvals/{approvals[0]['id']}",
            json={"decision": "denied"},
        )
        assert decided.status_code == 200, decided.text
        completed = _wait_task(client, task_id)
        assert completed["status"] == "completed"
        content = client.get(
            f"/api/v1/agent/workspaces/{workspace_id}/file",
            params={"path": "sample.py"},
        ).json()["content"]
        assert content == "SAFE = True\n"


def test_conversation_archive_is_persisted_in_backend() -> None:
    with TestClient(create_app()) as client:
        _login(client)
        created = client.post(
            "/api/v1/learning/ai/conversations",
            json={"title": "待归档会话"},
        )
        conversation_id = created.json()["id"]
        archived = client.patch(
            f"/api/v1/learning/ai/conversations/{conversation_id}",
            json={"archived": True},
        )
        assert archived.status_code == 200
        assert archived.json()["archived_at"]
        listed = client.get("/api/v1/agent/conversations").json()["items"]
        assert next(item for item in listed if item["id"] == conversation_id)["archived_at"]


def test_agent_task_can_pause_and_resume(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    responses = iter(
        [
            {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python wait.py", "timeout_ms": 10000},
            },
            {"type": "final", "content": "任务已继续并完成。"},
        ]
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: f"<agent_action>{json.dumps(next(responses))}</agent_action>",
    )
    with TestClient(create_app()) as client:
        _login(client)
        workspace = _create_workspace(client, "暂停测试")
        workspace_id = workspace["id"]
        client.post(
            f"/api/v1/agent/workspaces/{workspace_id}/files",
            json={
                "files": [
                    {
                        "path": "wait.py",
                        "content_base64": _encode(
                            "import time\nprint('start', flush=True)\ntime.sleep(5)\n"
                        ),
                    }
                ]
            },
        )
        created = client.post(
            "/api/v1/agent/tasks",
            json={
                "workspace_id": workspace_id,
                "message": "运行等待脚本",
            },
        )
        task_id = created.json()["task"]["id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            task = client.get(f"/api/v1/agent/tasks/{task_id}").json()
            if task["status"] == "running":
                break
            time.sleep(0.05)
        paused = client.post(f"/api/v1/agent/tasks/{task_id}/pause")
        assert paused.status_code == 200, paused.text
        time.sleep(0.2)
        assert client.get(f"/api/v1/agent/tasks/{task_id}").json()["status"] == "paused"
        resumed = client.post(f"/api/v1/agent/tasks/{task_id}/resume")
        assert resumed.status_code == 200, resumed.text
        completed = _wait_task(client, task_id)
        assert completed["status"] == "completed", (
            completed["status"],
            completed.get("error"),
            completed.get("state", {}).get("last_command_output"),
        )


def test_queue_mode_requires_worker_and_worker_completes_task(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(container.settings, "agent_worker_mode", "queue")
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: (
            '<agent_action>{"type":"final","content":"队列任务完成。"}</agent_action>'
        ),
    )
    with TestClient(create_app()) as client:
        _login(client)
        created = client.post(
            "/api/v1/agent/tasks",
            json={"message": "队列中的普通问题"},
        )
        task_id = created.json()["task"]["id"]
        assert created.json()["task"]["status"] == "queued"
        worker = AgentWorker(worker_id="queue-test-worker", poll_seconds=0.2)
        assert worker.run_once() is True
        task = client.get(f"/api/v1/agent/tasks/{task_id}").json()
        assert task["status"] == "completed", task
        assert task["attempts"] == 1
        assert task["worker_id"] == ""


def test_expired_worker_lease_requeues_task(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(container.settings, "agent_worker_mode", "queue")
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    with TestClient(create_app()) as client:
        _login(client)
        created = client.post(
            "/api/v1/agent/tasks",
            json={"message": "测试 Worker 恢复"},
        )
        task_id = created.json()["task"]["id"]
        first = container.agent_store.claim_next_task(
            "dead-worker",
            lease_seconds=30,
        )
        assert first and first["id"] == task_id
        assert first["status"] == "running"
        future = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(
            timespec="seconds"
        )
        assert container.agent_store.recover_expired_leases(now=future) >= 1
        recovered = client.get(f"/api/v1/agent/tasks/{task_id}").json()
        assert recovered["status"] == "queued"
        second = container.agent_store.claim_next_task(
            "replacement-worker",
            lease_seconds=30,
        )
        assert second and second["id"] == task_id
        assert second["attempts"] == 2
        container.agent_store.update_task(
            task_id,
            "2527405091",
            status="cancelled",
            finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )


def test_queue_task_can_pause_before_claim_and_resume(monkeypatch) -> None:
    container = get_container()
    monkeypatch.setattr(container.settings, "agent_worker_mode", "queue")
    monkeypatch.setattr(
        container.agent_model,
        "credentials",
        lambda owner_id: {
            "api_key": "test",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        container.agent_model,
        "stream_chunks",
        lambda content, on_chunk, **_kwargs: on_chunk(content),
    )
    monkeypatch.setattr(
        container.agent_model,
        "complete",
        lambda *args, **kwargs: (
            '<agent_action>{"type":"final","content":"恢复后完成。"}</agent_action>'
        ),
    )
    with TestClient(create_app()) as client:
        _login(client)
        created = client.post(
            "/api/v1/agent/tasks",
            json={"message": "队列暂停测试"},
        )
        task_id = created.json()["task"]["id"]
        paused = client.post(f"/api/v1/agent/tasks/{task_id}/pause")
        assert paused.status_code == 200
        worker = AgentWorker(worker_id="queue-pause-worker", poll_seconds=0.2)
        assert worker.run_once() is False
        resumed = client.post(f"/api/v1/agent/tasks/{task_id}/resume")
        assert resumed.status_code == 200
        assert worker.run_once() is True
        task = client.get(f"/api/v1/agent/tasks/{task_id}").json()
        assert task["status"] == "completed"
