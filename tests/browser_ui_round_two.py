from __future__ import annotations

import base64
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts" / "ui-round-two"
ARTIFACTS.mkdir(parents=True, exist_ok=True)
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class ModelHandler(BaseHTTPRequestHandler):
    calls: list[dict] = []
    lock = threading.Lock()

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        raw = self.rfile.read(length)
        payload = json.loads(raw or b"{}")
        with self.lock:
            self.calls.append(payload)
        model = str(payload.get("model") or "")
        serialized = json.dumps(payload, ensure_ascii=False)
        if "image_url" in serialized:
            content = json.dumps(
                {
                    "question_text": "图片题：求函数在 x=0 处的极限。",
                    "options": ["A. 0", "B. 1", "C. 不存在", "D. 无法判断"],
                    "reference_answer": "",
                    "analysis": "",
                    "knowledge_points": ["极限"],
                },
                ensure_ascii=False,
            )
        elif "只回复两个字" in serialized:
            content = "正常"
        elif "对话标题" in serialized:
            content = "数学加法与长对话"
        elif "1 + 1" in serialized:
            content = f"当前模型 {model}：1 + 1 = 2。"
        else:
            content = f"当前模型 {model} 已收到。"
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


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _wait_for_server(port: int) -> None:
    deadline = time.time() + 25
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/v1/health",
                timeout=1,
            ) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("NovaFlow server did not start")


def main() -> None:
    model_port = _free_port()
    ModelHandler.calls.clear()
    model_server = ThreadingHTTPServer(("127.0.0.1", model_port), ModelHandler)
    threading.Thread(target=model_server.serve_forever, daemon=True).start()
    app_port = _free_port()
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="studyforge-round-two-") as data_dir:
        env = {
            **__import__("os").environ,
            "STUDYFORGE_DATA_DIR": data_dir,
            "STUDYFORGE_AGENT_WORKER_MODE": "queue",
            "PYTHONUTF8": "1",
        }
        app = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(app_port),
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            _wait_for_server(app_port)
            with sync_playwright() as playwright:
                try:
                    browser = playwright.chromium.launch(channel="msedge", headless=True)
                except Exception:
                    browser = playwright.chromium.launch(channel="chrome", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 960})
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "console",
                    lambda message: errors.append(message.text)
                    if message.type == "error"
                    else None,
                )
                page.goto(f"http://127.0.0.1:{app_port}/app", wait_until="networkidle")
                if page.locator("#login-form").count():
                    with page.expect_navigation(wait_until="networkidle"):
                        page.locator("#login-form button[type=submit]").click()

                setup = page.evaluate(
                    """async ({ modelPort }) => {
                        const today = new Date();
                        const date = `${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}-${String(today.getDate()).padStart(2,'0')}`;
                        const makeProfile = async (name, suffix) => {
                            const profile = await fetch('/api/v1/learning/model-profiles', {
                                method: 'POST',
                                headers: {'Content-Type': 'application/json'},
                                body: JSON.stringify({
                                    name,
                                    provider: 'custom',
                                    model: `round-two-model-${suffix}`,
                                    base_url: `http://127.0.0.1:${modelPort}/v1`,
                                    api_key: `sk-round-two-${suffix}`,
                                }),
                            }).then((response) => response.json());
                            await fetch(`/api/v1/learning/model-profiles/${profile.id}/test`, {method: 'POST'});
                            return profile;
                        };
                        const first = await makeProfile('第一模型', 'one');
                        const second = await makeProfile('第二模型', 'two');
                        await fetch(`/api/v1/learning/model-profiles/${first.id}/activate`, {method: 'POST'});
                        const tasks = await fetch('/api/v1/learning/tasks', {
                            method: 'POST',
                            headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({tasks: [
                                {title: '第二轮待办', duration_min: 25, priority: 'medium', start_date: date, due_date: date},
                                {title: '第二轮已完成', duration_min: 25, priority: 'low', start_date: date, due_date: date},
                            ]}),
                        }).then((response) => response.json());
                        await fetch(`/api/v1/learning/tasks/${tasks.items[1].id}`, {
                            method: 'PATCH',
                            headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({status: 'completed'}),
                        });
                        const library = await fetch('/api/v1/learning/libraries', {
                            method: 'POST',
                            headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({name: '第二轮错题本', subject: '数学'}),
                        }).then((response) => response.json());
                        for (let day = 1; day <= 3; day += 1) {
                            const examDate = new Date(today.getFullYear(), today.getMonth(), today.getDate() + day);
                            const examIso = `${examDate.getFullYear()}-${String(examDate.getMonth()+1).padStart(2,'0')}-${String(examDate.getDate()).padStart(2,'0')}`;
                            await fetch('/api/v1/learning/exams', {
                                method: 'POST',
                                headers: {'Content-Type': 'application/json'},
                                body: JSON.stringify({
                                    course_name: `考试${day}`,
                                    exam_date: examIso,
                                    start_time: '09:00',
                                    end_time: '11:00',
                                    location: `考场${day}`,
                                    seat_number: `${day}01`,
                                }),
                            });
                        }
                        return { first, second, library, date };
                    }""",
                    {"modelPort": model_port},
                )
                page.reload(wait_until="networkidle")

                page.locator('[data-view="today"]').click()
                expect(page.locator(".page-head.is-inline-date .page-date.is-inline")).to_contain_text(
                    setup["date"][5:].replace("-", "月") + "日"
                )
                completed_filter = page.locator("input[data-toggle-today-completed]")
                expect(completed_filter).not_to_be_checked()
                expect(page.locator(".today-task-list")).not_to_contain_text("第二轮已完成")
                page.locator(".today-completed-filter").click()
                expect(page.locator(".today-task-list")).to_contain_text("第二轮已完成")
                page.locator(".today-completed-filter").click()
                expect(page.locator(".today-task-list")).not_to_contain_text("第二轮已完成")
                page.screenshot(path=str(ARTIFACTS / "today-round-two.png"), animations="disabled")

                page.locator('[data-view="ai-chat"]').click()
                expect(page.locator(".ai-view-mode-bar")).to_have_count(1)
                model_select = page.locator("#ai-model-select")
                expect(model_select).to_be_visible()
                expect(model_select).to_have_value(setup["first"]["id"])
                page.locator("[data-open-ai-model-settings]").click()
                expect(page.locator(".account-settings-layout, .model-settings-workbench")).to_have_count(1)
                with page.expect_response(
                    f"**/api/v1/learning/model-profiles/{setup['second']['id']}/activate"
                ):
                    page.locator(
                        f'[data-model-detail="{setup["second"]["id"]}"]'
                    ).click()
                backend_active = page.evaluate(
                    """async () => {
                        const data = await fetch('/api/v1/learning/model-profiles').then((response) => response.json());
                        return (data.items || []).find((item) => item.is_active)?.id || '';
                    }"""
                )
                assert backend_active == setup["second"]["id"], backend_active
                page.locator("[data-close-overlay]").first.click()
                expect(page.locator("#ai-model-select")).to_have_value(setup["second"]["id"])
                with page.expect_response(
                    f"**/api/v1/learning/model-profiles/{setup['first']['id']}/activate"
                ):
                    page.locator("#ai-model-select").select_option(setup["first"]["id"])
                expect(page.locator("#ai-model-select")).to_have_value(setup["first"]["id"])
                with page.expect_response(
                    f"**/api/v1/learning/model-profiles/{setup['second']['id']}/activate"
                ):
                    page.locator("#ai-model-select").select_option(setup["second"]["id"])
                expect(page.locator("#ai-model-select")).to_have_value(setup["second"]["id"])
                page.reload(wait_until="networkidle")
                page.locator('[data-view="ai-chat"]').click()
                expect(page.locator("#ai-model-select")).to_have_value(setup["second"]["id"])
                agent_tasks_before = page.evaluate(
                    "fetch('/api/v1/agent/tasks?limit=200').then((response) => response.json()).then((data) => (data.items || []).length)"
                )
                page.locator("#ai-chat-input").fill("1 + 1 等于几？")
                page.locator("#ai-chat-form").evaluate("(form) => form.requestSubmit()")
                expect(page.locator(".ai-chat-message.is-assistant").last).to_contain_text(
                    "当前模型 round-two-model-two",
                    timeout=15_000,
                )
                expect(page.locator(".agent-run-trace, .agent-tool-card")).to_have_count(0)
                expect(page.locator(".ai-history-conversations .ai-conversation-row")).to_have_count(1)
                for selector in (
                    ".ai-project-list",
                    ".ai-project-create-button",
                    "#ai-project-select",
                    "#ai-permission-select",
                    "[data-ai-project-folder]",
                ):
                    expect(page.locator(selector)).to_have_count(0)
                agent_tasks_after = page.evaluate(
                    "fetch('/api/v1/agent/tasks?limit=200').then((response) => response.json()).then((data) => (data.items || []).length)"
                )
                assert agent_tasks_after == agent_tasks_before
                with ModelHandler.lock:
                    assert ModelHandler.calls[-1]["model"] == "round-two-model-two"

                page.evaluate(
                    """async ({ secondId }) => {
                        let conversationId = state.aiConversationId;
                        for (let index = 0; index < 12; index += 1) {
                            const result = await fetch('/api/v1/learning/ai/chat', {
                                method: 'POST',
                                headers: {'Content-Type': 'application/json'},
                                body: JSON.stringify({
                                    conversation_id: conversationId,
                                    message: `长对话测试 ${index}`,
                                    model_profile_id: secondId,
                                }),
                            }).then((response) => response.json());
                            conversationId = result.conversation.id;
                            state.aiMessages = result.conversation.messages || [];
                        }
                        render();
                    }""",
                    {"secondId": setup["second"]["id"]},
                )
                page.wait_for_timeout(250)
                assert page.locator("#ai-chat-scroll").evaluate(
                    "(node) => node.scrollHeight > node.clientHeight"
                )
                composer_box = page.locator(".ai-chat-composer").bounding_box()
                page.screenshot(path=str(ARTIFACTS / "ai-chat-round-two.png"), animations="disabled")
                layout_metrics = page.evaluate(
                    """() => ({
                        innerHeight,
                        documentScrollTop: document.scrollingElement.scrollTop,
                        documentScrollHeight: document.scrollingElement.scrollHeight,
                        view: document.querySelector('.view-page-ai-chat')?.getBoundingClientRect().toJSON(),
                        shell: document.querySelector('.ai-chat-shell')?.getBoundingClientRect().toJSON(),
                        main: document.querySelector('.ai-chat-main')?.getBoundingClientRect().toJSON(),
                        scroller: document.querySelector('#ai-chat-scroll')?.getBoundingClientRect().toJSON(),
                        composer: document.querySelector('.ai-chat-composer')?.getBoundingClientRect().toJSON(),
                    })"""
                )
                assert composer_box and composer_box["y"] + composer_box["height"] <= 960, layout_metrics
                page.locator("[data-ai-new]").click()
                page.locator("#ai-chat-input").fill("再开一个独立会话")
                page.locator("#ai-chat-form").evaluate("(form) => form.requestSubmit()")
                expect(page.locator(".ai-history-conversations .ai-conversation-row")).to_have_count(
                    2,
                    timeout=15_000,
                )
                page.evaluate(
                    """async ({ profileId }) => {
                        await fetch(`/api/v1/learning/model-profiles/${profileId}`, {method: 'DELETE'});
                        await refreshModelProfiles();
                        render();
                    }""",
                    {"profileId": setup["second"]["id"]},
                )
                expect(page.locator("#ai-model-select")).to_have_value(setup["first"]["id"])

                page.locator('[data-ai-mode="agent"]').click()
                expect(page.locator(".agent-environment-badge")).to_contain_text(
                    "Desktop 本地工作区"
                )
                expect(page.locator("#agent-environment")).to_have_count(0)
                page.locator('[data-agent-toggle-theme]').click()
                expect(page.locator(".agent-view.agent-theme-dark")).to_be_visible()
                page.screenshot(path=str(ARTIFACTS / "agent-dark-round-two.png"), animations="disabled")
                page.locator('[data-ai-mode="chat"]').click()

                page.locator('[data-view="practice"]').click()
                image_panel = page.locator('[data-single-input-panel="image"]')
                text_panel = page.locator('[data-single-input-panel="text"]')
                expect(image_panel).to_be_visible()
                expect(text_panel).to_be_hidden()
                page.locator('[data-exam-action="single-input-text"]').click()
                expect(image_panel).to_be_hidden()
                expect(text_panel).to_be_visible()
                page.screenshot(
                    path=str(ARTIFACTS / "practice-round-two-text.png"),
                    animations="disabled",
                )
                page.locator("#single-question-text").fill("文字题：1 + 1 等于几？")
                page.locator("#single-question-options").fill("A. 1\nB. 2\nC. 3\nD. 4")
                page.locator("#single-library").select_option(setup["library"]["id"])
                with page.expect_response("**/api/v1/learning/questions/batch") as text_save:
                    page.locator("#single-question-form").evaluate(
                        "(form) => form.requestSubmit()"
                    )
                assert text_save.value.ok, text_save.value.text()
                page.locator('[data-exam-action="single-import"]').click()
                page.locator('[data-exam-action="single-input-image"]').click()
                expect(image_panel).to_be_visible()
                expect(text_panel).to_be_hidden()
                image_path = Path(data_dir) / "question.png"
                image_path.write_bytes(PNG_1X1)
                page.locator("#single-question-image").set_input_files(str(image_path))
                expect(page.locator("#single-question-image-preview")).to_be_visible()
                page.screenshot(
                    path=str(ARTIFACTS / "practice-round-two-image.png"),
                    animations="disabled",
                )
                page.locator("#single-question-text").fill("待 AI 识别的图片题")
                with page.expect_response(
                    lambda response: response.url.endswith("/api/v1/learning/questions")
                    and response.request.method == "POST"
                ) as image_save:
                    page.locator("#single-question-form").evaluate(
                        "(form) => form.requestSubmit()"
                    )
                assert image_save.value.ok, image_save.value.text()
                saved_questions = page.evaluate(
                    """async ({ libraryId }) => {
                        const data = await fetch(`/api/v1/learning/questions?library_id=${encodeURIComponent(libraryId)}`).then((response) => response.json());
                        return data.items || [];
                    }""",
                    {"libraryId": setup["library"]["id"]},
                )
                assert len(saved_questions) >= 2
                page.screenshot(path=str(ARTIFACTS / "practice-round-two.png"), animations="disabled")

                page.locator('[data-view="calendar"]').click()
                page.locator('[data-exam-countdown-mode="all"]').click()
                expect(page.locator(".exam-countdown-primary")).to_have_count(1)
                expect(page.locator(".exam-countdown-compact")).to_have_count(2)
                page.screenshot(path=str(ARTIFACTS / "calendar-round-two.png"), animations="disabled")

                page.set_viewport_size({"width": 1024, "height": 768})
                page.reload(wait_until="networkidle")
                page.locator('[data-view="ai-chat"]').click()
                expect(page.locator("#ai-model-select")).to_have_value(setup["first"]["id"])
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth + 1"
                )
                page.screenshot(path=str(ARTIFACTS / "ai-chat-round-two-laptop.png"), animations="disabled")
                assert not errors, errors
                browser.close()
        finally:
            app.terminate()
            try:
                app.wait(timeout=10)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait(timeout=10)
            model_server.shutdown()
    print("ui round two browser smoke passed")


if __name__ == "__main__":
    main()
