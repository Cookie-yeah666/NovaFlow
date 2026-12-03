from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts" / "ui-product-optimization"
ARTIFACTS.mkdir(parents=True, exist_ok=True)


class ChatHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        text = "\n".join(str(item.get("content", "")) for item in payload.get("messages", []))
        content = (
            "你好，我是 NovaFlow 学习助手。有什么想一起解决的？"
            if "你好" in text
            else "已收到。"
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


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def main() -> None:
    model_port = _free_port()
    model_server = ThreadingHTTPServer(("127.0.0.1", model_port), ChatHandler)
    threading.Thread(target=model_server.serve_forever, daemon=True).start()
    errors: list[str] = []
    try:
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
            page.goto("http://127.0.0.1:8100/app", wait_until="networkidle")
            if page.locator("#login-form").count():
                with page.expect_navigation(wait_until="networkidle"):
                    page.locator("#login-form button[type=submit]").click()

            stamp = str(int(time.time()))
            profile = page.evaluate(
                """async ({ port, stamp }) => {
                    const created = await fetch('/api/v1/learning/model-profiles', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            name: `UI Chat ${stamp}`,
                            provider: 'custom',
                            model: `ui-chat-${stamp}`,
                            base_url: `http://127.0.0.1:${port}/v1`,
                            api_key: 'sk-ui-chat',
                        }),
                    }).then((response) => response.json());
                    const tested = await fetch(
                        `/api/v1/learning/model-profiles/${created.id}/test`,
                        { method: 'POST' },
                    );
                    const activated = await fetch(
                        `/api/v1/learning/model-profiles/${created.id}/activate`,
                        { method: 'POST' },
                    );
                    return { id: created.id, tested: tested.status, activated: activated.status };
                }""",
                {"port": model_port, "stamp": stamp},
            )
            assert profile["tested"] == 200
            assert profile["activated"] == 200

            page.goto("http://127.0.0.1:8100/app#/internships", wait_until="networkidle")
            expect(page.locator("#current-title")).to_have_text("今天")
            expect(page.locator('[data-view="today"]')).to_have_class(
                __import__("re").compile(r"is-active")
            )

            page.locator('[data-view="ai-chat"]').click()
            expect(page.locator(".ai-view-mode-bar")).to_be_visible()
            expect(page.locator(".ai-cloud-workspace-notice")).to_have_count(0)
            expect(page.locator(".agent-workspace-shell")).to_have_count(0)
            page.locator("#ai-chat-input").fill("你好")
            page.locator("#ai-chat-form").evaluate("(form) => form.requestSubmit()")
            expect(page.locator(".ai-chat-message.is-assistant").last).to_contain_text(
                "你好，我是 NovaFlow 学习助手",
                timeout=15_000,
            )
            expect(page.locator(".agent-tool-card")).to_have_count(0)
            page.screenshot(path=str(ARTIFACTS / "ai-chat.png"), animations="disabled")

            setup = page.evaluate(
                """async ({ stamp }) => {
                    const now = new Date();
                    const date = `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;
                    const weekday = (now.getDay() + 6) % 7 + 1;
                    const existingCourses = await fetch('/api/v1/learning/courses').then((response) => response.json());
                    for (const course of existingCourses.items || []) {
                        if (String(course.name || '').startsWith('浏览器课程-')) {
                            await fetch(`/api/v1/learning/courses/${course.id}`, { method: 'DELETE' });
                        }
                    }
                    const existingTasks = await fetch('/api/v1/learning/tasks').then((response) => response.json());
                    for (const task of existingTasks.items || []) {
                        if (String(task.title || '').startsWith('浏览器待办-') || String(task.title || '').startsWith('浏览器已完成-')) {
                            await fetch(`/api/v1/learning/tasks/${task.id}`, { method: 'DELETE' });
                        }
                    }
                    const tasks = await fetch('/api/v1/learning/tasks', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ tasks: [
                            { title: `浏览器待办-${stamp}`, duration_min: 25, priority: 'medium', start_date: date, due_date: date },
                            { title: `浏览器已完成-${stamp}`, duration_min: 25, priority: 'low', start_date: date, due_date: date },
                        ]}),
                    }).then((response) => response.json());
                    await fetch(`/api/v1/learning/tasks/${tasks.items[1].id}`, {
                        method: 'PATCH',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ status: 'completed' }),
                    });
                    await fetch('/api/v1/learning/courses', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            name: `浏览器课程-${stamp}`,
                            teacher: '测试老师',
                            course_code: `UI-${stamp}`,
                            teaching_class: '01',
                            weekday,
                            start_time: '03:00',
                            end_time: '03:40',
                            location: '测试楼 101',
                            credits: 2,
                            sessions: [{ weekday, start_time: '03:00', end_time: '03:40', location: '测试楼 101' }],
                            week_numbers: Array.from({length: 18}, (_, index) => index + 1),
                        }),
                    });
                    return { date, pending: `浏览器待办-${stamp}`, completed: `浏览器已完成-${stamp}`, course: `浏览器课程-${stamp}` };
                }""",
                {"stamp": stamp},
            )
            page.reload(wait_until="networkidle")
            page.locator('[data-view="today"]').click()
            expect(page.locator(".today-focus-start")).to_contain_text("开启一段专注")
            expect(page.locator(".today-course-card")).to_contain_text(setup["course"])
            expect(page.locator(".today-task-list")).to_contain_text(setup["pending"])
            expect(page.locator(".today-task-list")).not_to_contain_text(setup["completed"])
            page.locator(".today-completed-filter").click()
            expect(page.locator(".today-task-list")).to_contain_text(setup["completed"])
            page.screenshot(path=str(ARTIFACTS / "today.png"), animations="disabled")

            page.locator('[data-view="calendar"]').click()
            expect(page.locator("[data-plan-exam]")).to_have_count(0)
            note_title = f"日历备注-{stamp}"
            page.locator(".calendar-day-note-add").first.click(force=True)
            page.locator("#academic-note-title").fill(note_title)
            page.locator("#academic-note-start-time").fill("19:00")
            page.locator("#academic-note-end-time").fill("19:30")
            page.locator("#academic-note-create-form").evaluate("(form) => form.requestSubmit()")
            expect(page.locator(".calendar-event.is-academic", has_text=note_title)).to_be_visible(
                timeout=10_000
            )
            page.screenshot(path=str(ARTIFACTS / "calendar.png"), animations="disabled")

            page.locator('[data-view="practice"]').click()
            expect(page.locator(".single-import-dual")).to_be_visible()
            expect(page.locator('[data-exam-action="single-input-image"]')).to_have_class(
                __import__("re").compile(r"is-active")
            )
            expect(page.locator('[data-single-input-panel="text"]')).to_be_hidden()
            expect(page.locator("[data-single-answer-fields]")).to_be_hidden()
            expect(page.locator(".single-question-workspace")).to_contain_text("文字智能分析")
            page.screenshot(path=str(ARTIFACTS / "practice.png"), animations="disabled")

            page.locator('[data-view="career"]').click()
            expect(page.locator(".growth-tabs")).to_be_visible(timeout=15_000)
            expect(page.locator(".growth-tabs")).to_contain_text("成长总览")
            for removed in ["能力图谱", "成长目标", "我的作品集"]:
                expect(page.locator(".growth-tabs")).not_to_contain_text(removed)
            if page.locator(".growth-tabs").count():
                expect(page.locator(".growth-tabs")).to_be_visible()
            page.wait_for_timeout(1800)
            expect(page.locator(".growth-content")).to_contain_text("网站使用历史记录")
            page.screenshot(path=str(ARTIFACTS / "growth.png"), animations="disabled")

            page.evaluate(
                "localStorage.setItem('studyforge-growth-tab', 'capability')"
            )
            page.reload(wait_until="networkidle")
            page.locator('[data-view="career"]').click()
            expect(page.locator(".growth-tab.is-active")).to_have_text("成长总览")

            page.locator("#account-settings-button").click()
            expect(page.locator(".account-settings-layout")).to_be_visible()
            expect(page.locator('[data-account-section="profile"]')).to_be_visible()
            page.locator('[data-account-section="workspace"]').click()
            expect(page.locator('[data-account-panel="workspace"]')).to_be_visible()
            page.locator('[data-account-section="model"]').click()
            expect(page.locator('[data-account-panel="model"]')).to_contain_text("模型连接")
            page.screenshot(path=str(ARTIFACTS / "account-settings.png"), animations="disabled")
            page.locator("[data-close-overlay]").first.click()

            page.set_viewport_size({"width": 1024, "height": 768})
            page.reload(wait_until="networkidle")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
            for view in ["today", "ai-chat", "calendar", "practice", "career"]:
                page.locator(f'[data-view="{view}"]').click()
                page.wait_for_timeout(250)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
                page.screenshot(
                    path=str(ARTIFACTS / f"{view}-laptop.png"),
                    animations="disabled",
                )
            assert not errors, errors
            browser.close()
    finally:
        model_server.shutdown()
    print("ui product optimization browser smoke passed")


if __name__ == "__main__":
    main()
