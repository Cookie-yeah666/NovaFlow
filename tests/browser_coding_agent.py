from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)


class AgentModelHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        text = "\n".join(
            str(item.get("content", "")) for item in payload.get("messages", [])
        )
        if "TOOL_RESULT name=run_command" in text:
            action = {
                "type": "final",
                "content": "修复完成，真实 pytest 已通过。",
            }
        elif "TOOL_RESULT name=write_file" in text:
            action = {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python -m pytest -q", "timeout_ms": 10000},
            }
        elif text.count("TOOL_RESULT name=read_file") == 1:
            action = {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "sample.py"},
            }
        elif "TOOL_RESULT name=read_file" in text:
            action = {
                "type": "tool_call",
                "tool": "write_file",
                "arguments": {
                    "path": "sample.py",
                    "content": "def add(a, b):\n    return a + b\n",
                },
            }
        else:
            action = {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "test_sample.py"},
            }
        body = json.dumps(
            {
                "choices": [
                    {
                        "message": {"content": json.dumps(action, ensure_ascii=False)},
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


def main() -> None:
    run_id = str(int(time.time()))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        model_port = int(probe.getsockname()[1])
    model_server = ThreadingHTTPServer(("127.0.0.1", model_port), AgentModelHandler)
    threading.Thread(target=model_server.serve_forever, daemon=True).start()
    errors: list[str] = []
    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
            except Exception:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "console",
                lambda message: errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.goto("http://127.0.0.1:8100/app", wait_until="networkidle")
            if page.locator("#login-form").count():
                with page.expect_navigation(wait_until="networkidle"):
                    page.locator("#login-form button[type=submit]").click()
            profile = page.evaluate(
                """async ({ port, runId }) => {
                    const created = await fetch('/api/v1/learning/model-profiles', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            name: `Coding Agent Browser ${runId}`,
                            provider: 'custom',
                            model: `coding-agent-browser-${runId}`,
                            base_url: `http://127.0.0.1:${port}/v1`,
                            api_key: 'sk-browser-coding-agent',
                        }),
                    }).then((response) => response.json());
                    return {
                        id: created.id,
                        tested: (await fetch(
                            `/api/v1/learning/model-profiles/${created.id}/test`,
                            { method: 'POST' },
                        )).status,
                        activated: (await fetch(
                            `/api/v1/learning/model-profiles/${created.id}/activate`,
                            { method: 'POST' },
                        )).status,
                    };
                }""",
                {"port": model_port, "runId": run_id},
            )
            assert profile["tested"] == 200
            assert profile["activated"] == 200
            page.reload(wait_until="networkidle")
            page.locator('[data-view="ai-chat"]').click()
            expect(page.locator(".agent-workspace-shell")).to_be_visible()
            page.locator("[data-agent-new]").click()
            page.locator("[data-agent-new-workspace]").click()
            page.locator("#agent-workspace-name").fill(f"Coding Agent Queue {run_id}")
            page.locator("#agent-workspace-permission").select_option("full")
            page.locator("#agent-workspace-form button[type=submit]").click()
            expect(
                page.locator(".agent-project-row", has_text=f"Coding Agent Queue {run_id}")
            ).to_be_visible(timeout=15_000)
            page.locator("#agent-upload-files").set_input_files(
                [
                    {
                        "name": "sample.py",
                        "mimeType": "text/x-python",
                        "buffer": b"def add(a, b):\n    return a - b\n",
                    },
                    {
                        "name": "test_sample.py",
                        "mimeType": "text/x-python",
                        "buffer": (
                            b"from sample import add\n\n"
                            b"def test_add():\n"
                            b"    assert add(2, 3) == 5\n"
                        ),
                    },
                ]
            )
            expect(page.locator('[data-agent-file="sample.py"]')).to_be_visible(
                timeout=15_000
            )
            page.locator("#agent-composer").fill("读取测试，修复代码并验证")
            page.locator("#agent-task-form").evaluate("(form) => form.requestSubmit()")
            expect(page.locator(".agent-tool-card")).to_have_count(4, timeout=30_000)
            expect(page.locator(".agent-message.is-assistant").last).to_contain_text(
                "修复完成",
                timeout=30_000,
            )
            expect(page.locator(".agent-execution-summary")).to_contain_text(
                "sample.py"
            )
            expect(page.locator(".agent-execution-summary")).to_contain_text("通过")
            page.locator('[data-agent-right-tab="status"]').click()
            expect(page.locator(".agent-status-panel")).to_contain_text(
                "持久队列 + 独立 Worker"
            )
            page.screenshot(
                path=str(ARTIFACTS / "browser-coding-agent-production.png"),
                full_page=False,
                animations="disabled",
            )
            assert not errors, errors
            browser.close()
    finally:
        model_server.shutdown()
    print("coding agent browser smoke passed")


if __name__ == "__main__":
    main()
