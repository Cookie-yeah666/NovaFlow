from __future__ import annotations

import base64
import io
import json
import os
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from docx import Document
from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)
BASE_URL = os.environ.get("STUDYFORGE_BROWSER_BASE_URL", "http://127.0.0.1:8100")
APP_URL = (
    BASE_URL.rstrip("/")
    if BASE_URL.rstrip("/").endswith("/app")
    else f"{BASE_URL.rstrip('/')}/app"
)


class MockAgentModelHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        text = "\n".join(str(item.get("content", "")) for item in payload.get("messages", []))
        if "TOOL_RESULT name=run_command" in text:
            action = {
                "type": "final",
                "content": (
                    "## 修复完成\n\n读取了失败测试，修改了 `sample.py`，"
                    "并运行真实 `pytest`。\n\n"
                    "```python\ndef add(a, b):\n    return a + b\n```"
                ),
            }
        elif "TOOL_RESULT name=write_file" in text:
            action = {
                "type": "tool_call",
                "tool": "run_command",
                "arguments": {"command": "python -m pytest -q", "timeout_ms": 10000},
                "reason": "验证修复",
            }
        elif text.count("TOOL_RESULT name=read_file") == 1:
            action = {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "sample.py"},
                "reason": "读取待修改实现",
            }
        elif "TOOL_RESULT name=read_file" in text:
            action = {
                "type": "tool_call",
                "tool": "write_file",
                "arguments": {
                    "path": "sample.py",
                    "content": "def add(a, b):\n    return a + b\n",
                    "reason": "修复错误实现",
                },
            }
        elif "TOOL_RESULT" not in text:
            action = {
                "type": "tool_call",
                "tool": "read_file",
                "arguments": {"path": "test_sample.py"},
                "reason": "读取测试要求",
            }
        else:
            action = {"type": "final", "content": "模型连接正常"}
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
    notes_name = f"smoke-notes-{run_id}.md"
    pdf_name = f"linear-models-{run_id}.pdf"
    docx_name = f"data-structures-{run_id}.docx"
    exam_name = f"线性代数-{run_id}"
    exam_name_two = f"数据结构-{run_id}"
    quick_task_title = f"核对高数错题-{run_id}"
    project_folder = ARTIFACTS / f"project-folder-{run_id}"
    project_folder.mkdir(parents=True, exist_ok=True)
    (project_folder / "project-brief.md").write_text(
        "# Project brief\nFinish the data structures assignment.",
        encoding="utf-8",
    )
    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_responses: list[str] = []

    pdf_buffer = io.BytesIO()
    pdf = canvas.Canvas(pdf_buffer)
    pdf.drawString(72, 760, "Chapter 1: Linear Models")
    pdf.drawString(72, 730, "A linear model predicts a numeric target.")
    pdf.showPage()
    pdf.save()

    docx_buffer = io.BytesIO()
    docx = Document()
    docx.add_heading("数据结构", level=1)
    docx.add_paragraph("栈遵循后进先出原则。")
    docx.save(docx_buffer)
    tiny_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z3OQAAAAASUVORK5CYII="
    )
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        mock_model_port = int(probe.getsockname()[1])
    mock_model_server = ThreadingHTTPServer(
        ("127.0.0.1", mock_model_port),
        MockAgentModelHandler,
    )
    threading.Thread(target=mock_model_server.serve_forever, daemon=True).start()

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
        except Exception:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "response",
            lambda response: failed_responses.append(
                f"{response.status} {response.request.method} {response.url}"
            )
            if response.status >= 400
            else None,
        )
        page.goto(APP_URL, wait_until="networkidle")
        expect(page.locator("#login-form")).to_be_visible()
        page.evaluate("document.querySelector('#page-overlay')?.remove()")
        expect(page.locator(".view-page h1")).to_have_count(0)
        page.locator("#workspace-settings-button").click()
        expect(page.locator("#workspace-settings-form")).to_be_visible()
        page.locator('[data-workspace-settings-tab="copy"]').click()
        guest_calendar_copy = page.locator('[data-view-copy-row="calendar"]')
        guest_calendar_copy.locator("[data-view-copy-title]").fill("访客学习安排")
        page.locator("#workspace-settings-form button[type=submit]").click()
        expect(page.locator("#toast")).to_contain_text("工作台设置已保存", timeout=15_000)
        guest_preferences = page.evaluate("JSON.parse(localStorage.getItem('studyforge-guest-preferences') || '{}')")
        assert guest_preferences["view_copy"]["calendar"]["title"] == "访客学习安排"
        page.reload(wait_until="networkidle")
        expect(page.locator("#login-form")).to_be_visible()
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.locator("#login-form button[type=submit]").click()
        expect(page.locator("#login-form")).to_have_count(0)
        expect(page.locator("#profile-button")).to_have_class(
            re.compile("is-authenticated"),
            timeout=15_000,
        )
        expect(page.locator(".sidebar #workspace-settings-button")).to_be_visible()
        expect(page.locator(".sidebar #model-settings")).to_be_visible()
        expect(page.locator(".sidebar #profile-button")).to_be_visible()
        expect(page.locator(".topbar")).to_have_count(0)
        expect(page.locator(".main-nav .nav-item").nth(7)).to_have_attribute("data-view", "internships")
        expect(page.locator(".main-nav .nav-item").nth(8)).to_have_attribute("data-view", "career")
        page.screenshot(path=str(ARTIFACTS / "browser-home.png"), full_page=True, animations="disabled")

        body = page.locator("body")
        expect(body).not_to_contain_text("3 分钟看完整闭环")
        expect(body).not_to_contain_text("公开 Demo")
        expect(page.locator(".app-footer")).to_have_count(0)

        page.locator("#profile-button").click()
        expect(page.locator(".profile-sheet")).to_be_visible()
        expect(page.locator("#profile-display-name")).not_to_have_value("")
        expect(page.locator(".profile-sheet")).not_to_contain_text("工作台设置")
        page.locator(".profile-sheet [data-close-overlay]").click()
        page.locator("#workspace-settings-button").click()
        expect(page.locator("#workspace-settings-form")).to_be_visible()
        expect(page.locator("[data-workspace-settings-tab]")).to_have_count(3)
        expect(page.locator("[data-workspace-settings-tab]").nth(0)).to_contain_text("左侧工作台")
        expect(page.locator("[data-workspace-settings-tab]").nth(1)).to_contain_text("今天页模块布局")
        expect(page.locator("[data-workspace-settings-tab]").nth(2)).to_contain_text("页面标题与说明")
        page.screenshot(path=str(ARTIFACTS / "browser-workspace-settings.png"), full_page=True, animations="disabled")
        page.locator('[data-workspace-visible="literature"]').uncheck()
        page.locator("#workspace-settings-form button[type=submit]").click()
        expect(page.locator('.nav-item[data-view="literature"]')).to_be_hidden()
        page.reload(wait_until="networkidle")
        expect(page.locator("#login-form")).to_have_count(0)
        expect(page.locator('.nav-item[data-view="literature"]')).to_be_hidden()
        page.locator("#workspace-settings-button").click()
        page.locator('[data-workspace-visible="literature"]').check()
        page.locator("#workspace-settings-form button[type=submit]").click()
        expect(page.locator('.nav-item[data-view="literature"]')).to_be_visible()
        page.locator("#workspace-settings-button").click()
        page.locator('[data-workspace-settings-tab="copy"]').click()
        calendar_copy = page.locator('[data-view-copy-row="calendar"]')
        calendar_copy.locator("[data-view-title-visible]").check()
        calendar_copy.locator("[data-view-copy-title]").fill("我的学习安排")
        calendar_copy.locator("[data-view-subtitle-visible]").uncheck()
        page.locator("#workspace-settings-form button[type=submit]").click()
        page.locator('[data-view="calendar"]').click()
        expect(page.locator(".page-head h1")).to_have_text("我的学习安排")
        expect(page.locator(".page-head p")).to_have_count(0)
        page.locator('[data-view="today"]').click()
        page.locator("#workspace-settings-button").click()
        page.locator('[data-workspace-settings-tab="today-layout"]').click()
        focus_metric_row = page.locator('[data-today-layout-row="focus_metric"]')
        focus_metric_row.locator("[data-widget-order]").fill("1")
        focus_metric_row.locator("[data-widget-width]").select_option("3")
        page.locator("#workspace-settings-form button[type=submit]").click()
        expect(page.locator(".today-widget-focus_metric")).to_have_attribute("style", re.compile("grid-column:span 3"), timeout=15_000)
        page.locator("#workspace-settings-button").click()
        page.locator("[data-reset-workspace-settings]").click()
        page.locator("#workspace-settings-form button[type=submit]").click()
        page.locator("#workspace-settings-button").click()
        expect(page.locator("#workspace-settings-form")).to_be_visible()
        page.locator('[data-workspace-settings-tab="workspace"]').click()
        page.locator('#page-overlay:visible [data-move-workspace="data"][data-direction="-1"]').click()
        page.locator("#workspace-settings-form button[type=submit]").click()
        expect(page.locator(".main-nav .nav-item").nth(6)).to_have_attribute("data-view", "data")
        page.locator("#workspace-settings-button").click()
        page.locator("[data-reset-workspace-settings]").click()
        page.locator("#workspace-settings-form button[type=submit]").click()
        page.locator('[data-action="start-focus"]').first.click()
        expect(page.locator(".focus-planner")).to_be_visible()
        expect(page.locator(".focus-task-choice").first).to_be_visible()
        page.locator("#focus-study-minutes").fill("5")
        page.locator("#focus-break-minutes").fill("5")
        page.locator("#start-focus-plan").click()
        expect(page.locator("#focus-duration-warning")).to_be_visible()
        expect(page.locator("#start-focus-plan")).to_contain_text("确认并开始")
        page.locator("#start-focus-plan").click()
        expect(page.locator(".focus-modal")).to_be_visible()
        expect(page.locator("body")).to_have_class(re.compile("focus-immersive-open"))
        page.locator(".focus-close").click()
        expect(page.locator(".focus-modal")).to_have_count(0)

        for view in ["ai-chat", "calendar", "knowledge", "practice", "literature", "data", "career", "today"]:
            page.locator(f'[data-view="{view}"]').click()
            expect(page.locator(".view-page")).to_be_visible(timeout=15_000)
        page.locator('[data-view="ai-chat"]').click()
        expect(page.locator(".agent-workspace-shell")).to_be_visible(timeout=15_000)
        expect(page.locator("#agent-task-form")).to_be_visible()
        expect(page.locator(".agent-environment-badge")).to_contain_text("Desktop 本地工作区")
        expect(page.locator("#agent-workspace-select")).to_be_visible()
        model_config = page.evaluate(
            """async ({ port, runId }) => {
                const created = await fetch('/api/v1/learning/model-profiles', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        name: '浏览器 Agent 测试模型',
                        provider: 'custom',
                        model: `mock-agent-${runId}`,
                        base_url: `http://127.0.0.1:${port}/v1`,
                        api_key: 'sk-browser-agent',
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
            {"port": mock_model_port, "runId": run_id},
        )
        assert model_config["tested"] == 200
        assert model_config["activated"] == 200
        page.reload(wait_until="networkidle")
        page.locator('[data-view="ai-chat"]').click()
        expect(page.locator(".agent-workspace-shell")).to_be_visible(timeout=15_000)
        page.locator("[data-agent-new-workspace]").click()
        page.locator("#agent-workspace-name").fill(f"课程项目-{run_id}")
        page.locator("#agent-workspace-permission").select_option("full")
        page.locator("#agent-workspace-form button[type=submit]").click()
        workspace_row = page.locator(".agent-project-row", has_text=f"课程项目-{run_id}")
        expect(workspace_row).to_be_visible(timeout=15_000)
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
        expect(page.locator('[data-agent-file="test_sample.py"]')).to_be_visible(timeout=15_000)
        page.locator('[data-agent-file="sample.py"]').click()
        expect(page.locator("#agent-file-editor")).to_be_visible()
        expect(page.locator("#agent-file-editor")).to_have_value(
            re.compile(r"return a - b")
        )
        page.evaluate(
            """() => {
                class MockSpeechRecognition {
                    start() {
                        setTimeout(() => {
                            this.onstart?.();
                            const result = Object.assign([{ transcript: '请解释梯度下降' }], { isFinal: true });
                            this.onresult?.({ resultIndex: 0, results: [result] });
                            this.onend?.();
                        }, 10);
                    }
                    stop() { this.onend?.(); }
                    abort() { this.onend?.(); }
                }
                window.SpeechRecognition = MockSpeechRecognition;
                Object.defineProperty(navigator, 'mediaDevices', {
                    configurable: true,
                    value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
                });
            }"""
        )
        page.locator('[data-voice-target="agent-composer"]').click()
        expect(page.locator("#agent-composer")).to_have_value(re.compile("请解释梯度下降"))
        page.wait_for_function("typeof window.renderMathInElement === 'function'", timeout=20_000)
        page.evaluate(
            """() => {
                const host = document.createElement('div');
                host.className = 'ai-rich-format-test';
                host.innerHTML = renderRichText(
                    '## 公式\\n\\n$E=mc^2$\\n\\n```python\\nprint("ok")\\n```\\n\\n| 方法 | 结果 |\\n| --- | --- |\\n| A | 1 |'
                );
                document.body.appendChild(host);
                renderMathInElement(host, {
                    delimiters: [{ left: '$', right: '$', display: false }],
                    throwOnError: false,
                });
            }"""
        )
        expect(page.locator(".ai-rich-format-test .katex")).not_to_have_count(0)
        expect(page.locator(".ai-rich-format-test .code-block")).to_be_visible()
        expect(page.locator(".ai-rich-format-test table")).to_be_visible()
        page.evaluate("document.querySelector('.ai-rich-format-test')?.remove()")
        page.locator("#agent-composer").fill(
            "读取测试，修复 sample.py，然后运行测试"
        )
        page.locator("#agent-task-form").evaluate("(form) => form.requestSubmit()")
        expect(page.locator(".agent-tool-card")).to_have_count(4, timeout=25_000)
        expect(page.locator(".agent-message.is-assistant").last).to_contain_text(
            "修复完成",
            timeout=25_000,
        )
        expect(page.locator(".agent-rich-answer .tok-keyword").last).to_be_visible()
        expect(page.locator(".agent-title-block p")).to_contain_text(
            "已完成",
            timeout=25_000,
        )
        expect(page.locator(".agent-terminal-event")).to_contain_text(
            "1 passed",
            timeout=25_000,
        )
        expect(page.locator(".agent-execution-summary")).to_contain_text("sample.py")
        expect(page.locator(".agent-execution-summary")).to_contain_text("通过")
        page.locator('[data-agent-right-tab="changes"]').click()
        expect(page.locator(".agent-change-card")).to_be_visible(timeout=15_000)
        page.locator("[data-agent-toggle-bottom]").click()
        expect(page.locator(".agent-bottom")).to_be_visible()
        expect(page.locator(".agent-event-log")).to_contain_text("tool.succeeded")
        page.screenshot(
            path=str(ARTIFACTS / "browser-ai-workspace.png"),
            full_page=False,
            animations="disabled",
        )
        page.evaluate(
            """async () => {
                await fetch('/api/v1/learning/ai/conversations', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ title: '待重命名对话' }),
                });
            }"""
        )
        page.reload(wait_until="networkidle")
        page.locator('[data-view="ai-chat"]').click()
        conversation_row = page.locator(
            ".agent-session-row",
            has_text="待重命名对话",
        ).first
        expect(conversation_row).to_be_visible(timeout=15_000)
        conversation_row.locator("[data-agent-conversation-menu]").click()
        expect(page.locator(".agent-session-menu")).to_be_visible()
        page.once(
            "dialog",
            lambda dialog: dialog.accept(f"课程问答-{run_id}"),
        )
        page.locator("[data-agent-rename-session]").click()
        renamed_conversation = page.locator(
            ".agent-session-row",
            has_text=f"课程问答-{run_id}",
        )
        expect(renamed_conversation).to_be_visible(timeout=15_000)
        renamed_conversation.locator("[data-agent-conversation-menu]").click()
        page.locator("[data-agent-archive-session]").click()
        expect(renamed_conversation).to_have_count(0)
        archived = page.evaluate(
            """async (title) => {
                const data = await fetch('/api/v1/agent/conversations').then((response) => response.json());
                return (data.items || []).find((item) => item.title === title)?.archived_at || '';
            }""",
            f"课程问答-{run_id}",
        )
        assert archived
        workspace_row = page.locator(".agent-project-row", has_text=f"课程项目-{run_id}")
        expect(workspace_row).to_be_visible()
        favorite = page.locator("[data-agent-favorite]").first
        favorite.click()
        expect(page.locator("[data-agent-favorite].is-active").first).to_be_visible()
        page.locator("[data-agent-extensions]").click()
        expect(page.locator("#agent-skill-form")).to_be_visible()
        page.locator("#agent-skill-content").fill(
            f"---\nname: review-{run_id}\ndescription: 浏览器测试 Skill\n---\n\n先检查证据，再给出结论。"
        )
        page.locator("#agent-skill-form button[type=submit]").click()
        expect(page.locator("#toast")).to_contain_text("Skill 已导入")
        page.locator("[data-agent-toggle-theme]").click()
        expect(page.locator(".agent-view")).to_have_class(re.compile("agent-theme-dark"))
        page.locator('[data-view="today"]').click()
        expect(page.locator(".course-ribbon-head")).to_be_visible()
        expect(page.locator(".course-ribbon-head")).to_contain_text("课程")

        page.evaluate(
            """async () => {
                const response = await fetch('/api/v1/learning/model-profiles');
                const data = await response.json();
                for (const profile of data.items || []) {
                    await fetch(`/api/v1/learning/model-profiles/${encodeURIComponent(profile.id)}`, {
                        method: 'DELETE',
                    });
                }
            }"""
        )
        page.locator("#model-settings").click()
        expect(page.locator(".model-status-card")).to_contain_text("还没有模型配置")
        expect(page.locator(".model-empty-state")).to_be_visible()
        expect(page.locator("#model-profile-form")).to_have_count(0)
        model_panel_box = page.locator(".model-overlay .overlay-panel").bounding_box()
        assert model_panel_box and model_panel_box["width"] <= 760
        assert abs((model_panel_box["x"] + model_panel_box["width"] / 2) - 720) < 4
        page.locator("[data-add-model]").click()
        expect(page.locator("#model-profile-form")).to_be_visible()
        expect(page.locator("#model-provider")).to_have_value("deepseek")
        expect(page.locator("#model-provider-url")).to_contain_text("platform.deepseek.com")
        expect(page.locator("#model-id")).to_have_value("deepseek-flash")
        expect(page.locator("#model-provider option")).to_have_count(13)
        page.screenshot(path=str(ARTIFACTS / "browser-model-settings.png"), full_page=True, animations="disabled")
        page.locator("[data-cancel-model-form]").click()
        expect(page.locator(".model-empty-state")).to_be_visible()
        page.locator("#page-overlay .icon-close").click()
        expect(page.locator("#page-overlay")).to_have_count(0)
        page.evaluate(
            """async () => {
                const profiles = [
                    ['DeepSeek 文本', 'deepseek-chat'],
                    ['Qwen 视觉', 'qwen-vl-max'],
                ];
                for (const [name, model] of profiles) {
                    await fetch('/api/v1/learning/model-profiles', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            name,
                            provider: 'custom',
                            model,
                            base_url: 'https://example.invalid/v1',
                            api_key: 'sk-browser-smoke-1234',
                        }),
                    });
                }
            }"""
        )
        page.reload(wait_until="networkidle")
        expect(page.locator("#login-form")).to_have_count(0)
        page.locator("#model-settings").click()
        expect(page.locator(".model-profile")).to_have_count(2)
        expect(page.locator(".model-settings-workbench")).to_be_visible()
        expect(page.locator(".model-status-card")).to_contain_text("尚未启动任何可用模型")
        page.locator(".model-profile").first.click()
        expect(page.locator(".model-detail")).to_be_visible()
        expect(page.locator(".model-profile").first).to_have_class(re.compile("is-selected"))
        expect(page.locator(".model-detail-actions [data-model-action=activate]")).to_contain_text(
            "测试通过后可启用"
        )
        expect(page.locator(".model-detail-actions [data-model-action=activate]")).not_to_contain_text(
            "正在使用"
        )
        page.screenshot(path=str(ARTIFACTS / "browser-model-detail.png"), full_page=True, animations="disabled")
        page.locator("#page-overlay .icon-close").click()
        expect(page.locator(".model-exit-warning")).to_be_visible()
        page.locator("[data-return-model-settings]").click()
        expect(page.locator(".model-profile")).to_have_count(2)
        page.locator("#page-overlay .icon-close").click()
        page.locator("[data-confirm-leave-model]").click()
        expect(page.locator("#page-overlay")).to_have_count(0)

        page.locator('[data-view="knowledge"]').click()
        page.locator('[data-knowledge-mode="chat"]').click()
        page.locator("#knowledge-question").fill("为什么自注意力可以并行处理序列？")
        page.locator("#knowledge-form button[type=submit]").click()
        expect(page.locator(".message.answer").last).to_contain_text("NovaFlow", timeout=15_000)
        expect(page.locator(".evidence-card").first).to_be_visible(timeout=15_000)
        page.locator('[data-knowledge-mode="reader"]').click()
        expect(page.locator("#library-file")).to_be_attached()
        text_content = "# 机器学习基础\n\n监督学习需要标签。\n\n验证集用于选择模型。"
        page.locator("#library-file").set_input_files(
            {
                "name": notes_name,
                "mimeType": "text/markdown",
                "buffer": text_content.encode("utf-8"),
            }
        )
        expect(page.locator(".reader-doc-item", has_text=notes_name)).to_be_visible(timeout=15_000)
        page.locator(".reader-doc-item", has_text=notes_name).click()
        expect(page.locator(".reader-paper-head h2")).to_have_text(notes_name, timeout=15_000)
        page.locator("#annotation-quote").fill("验证集用于选择模型。")
        page.locator("#annotation-note").fill("验证集不参与参数训练，只用于模型选择。")
        page.locator('[data-library-annotation="note"]').click()
        expect(page.locator(".annotation-card", has_text="验证集不参与参数训练")).to_be_visible(timeout=15_000)
        page.locator("#document-question").fill("验证集有什么作用？")
        page.locator("#document-ask-form button[type=submit]").click()
        expect(page.locator(".document-answer-dock")).to_be_visible(timeout=15_000)
        page.locator("[data-toggle-reader-rail]").click()
        expect(page.locator(".reader-layout.is-rail-collapsed")).to_be_visible()
        page.locator("[data-toggle-immersive]").click()
        expect(page.locator(".reader-layout.is-immersive")).to_be_visible()
        page.locator("[data-toggle-immersive]").click()
        page.locator("[data-toggle-reader-rail]").click()
        page.screenshot(path=str(ARTIFACTS / "browser-reader-text.png"), full_page=True, animations="disabled")

        page.locator("#library-file").set_input_files(
            {
                "name": pdf_name,
                "mimeType": "application/pdf",
                "buffer": pdf_buffer.getvalue(),
            }
        )
        expect(page.locator(".reader-doc-item", has_text=pdf_name)).to_be_visible(timeout=15_000)
        page.locator(".reader-doc-item", has_text=pdf_name).click()
        expect(page.locator(".reader-paper-head h2")).to_have_text(pdf_name, timeout=15_000)
        page.locator('[data-library-view="image"]').click()
        expect(page.locator("#reader-content img")).to_be_visible(timeout=15_000)
        page.screenshot(path=str(ARTIFACTS / "browser-reader-pdf.png"), full_page=True, animations="disabled")

        page.locator("#library-file").set_input_files(
            {
                "name": docx_name,
                "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "buffer": docx_buffer.getvalue(),
            }
        )
        expect(page.locator(".reader-doc-item", has_text=docx_name)).to_be_visible(timeout=15_000)
        page.locator(".reader-doc-item", has_text=docx_name).click()
        expect(page.locator(".reader-paper-head h2")).to_have_text(docx_name, timeout=15_000)
        expect(page.locator("[data-reader-text]")).to_contain_text("栈遵循后进先出原则", timeout=15_000)

        page.locator('[data-view="calendar"]').click()
        expect(page.locator("[data-calendar-filter]")).to_have_count(4)
        expect(page.locator(".calendar-side > :first-child")).to_have_class(re.compile("calendar-control-deck"))
        page.locator("[data-open-calendar-settings]").click()
        first_period = page.locator("[data-period-row]").nth(0)
        first_period.locator("[data-period-start]").fill("08:10")
        expect(first_period.locator("[data-period-end]")).to_have_value("08:55")
        first_period.locator("[data-period-end]").fill("09:00")
        expect(first_period.locator("[data-period-start]")).to_have_value("08:15")
        first_period.locator("[data-period-start]").fill("08:10")
        expect(first_period.locator("[data-period-end]")).to_have_value("08:55")
        page.locator("#period-count").fill("8")
        expect(page.locator("[data-period-row]")).to_have_count(8)
        page.locator("#period-count").fill("10")
        expect(page.locator("[data-period-row]")).to_have_count(10)
        second_period = page.locator("[data-period-row]").nth(1)
        second_period.locator("[data-period-start]").fill("09:05")
        second_period.locator("[data-period-end]").fill("09:50")
        fifth_period = page.locator("[data-period-row]").nth(4)
        fifth_period.locator("[data-period-start]").fill("14:00")
        fifth_period.locator("[data-period-end]").fill("14:45")
        preserved_start = first_period.locator("[data-period-start]").input_value()
        preserved_second_start = second_period.locator("[data-period-start]").input_value()
        page.locator("[data-add-period]").click()
        expect(page.locator("[data-period-row]")).to_have_count(11)
        expect(page.locator("[data-period-row]").nth(0).locator("[data-period-start]")).to_have_value(preserved_start)
        expect(page.locator("[data-period-row]").nth(1).locator("[data-period-start]")).to_have_value(preserved_second_start)
        page.locator('[data-remove-period="10"]').click()
        expect(page.locator("[data-period-row]")).to_have_count(10)
        page.locator("#calendar-settings-form button[type=submit]").click()
        expect(page.locator("#toast")).to_contain_text("学期设置已保存", timeout=15_000)
        page.locator(".calendar-display-settings summary").click()
        for index in range(3):
            slider = page.locator('[data-calendar-style]').nth(index)
            slider.fill(slider.get_attribute("min"))
            assert slider.input_value() == slider.get_attribute("min")
            page.locator(".calendar-display-settings summary").click()
            slider.fill(slider.get_attribute("max"))
            assert slider.input_value() == slider.get_attribute("max")
            page.locator(".calendar-display-settings summary").click()
        page.locator('[data-calendar-style="cellHeight"]').evaluate(
            "(node) => { node.value = '168'; node.dispatchEvent(new Event('input', {bubbles:true})); }"
        )
        live_resized_day = page.locator(".calendar-day").first.bounding_box()
        assert live_resized_day and 164 <= live_resized_day["height"] <= 174
        page.locator('[data-calendar-style="cellHeight"]').evaluate(
            "(node) => { node.value = '176'; node.dispatchEvent(new Event('change', {bubbles:true})); }"
        )
        resized_day = page.locator(".calendar-day").first.bounding_box()
        assert resized_day and 172 <= resized_day["height"] <= 182
        page.locator(".calendar-display-settings summary").click()
        page.locator('[data-calendar-style="cellHeight"]').evaluate(
            "(node) => { node.value = '114'; node.dispatchEvent(new Event('change', {bubbles:true})); }"
        )
        example_course = page.locator(".calendar-event.is-course", has_text="深度学习导论").first
        expect(example_course).to_be_visible()
        example_course.click()
        expect(page.locator(".course-detail-actions [data-edit-course]")).to_be_visible()
        expect(page.locator(".course-detail-actions [data-delete-course]")).to_be_visible()
        page.locator("[data-edit-course]").click()
        page.locator("#edit-course-name").fill(f"深度学习导论-已编辑-{run_id}")
        page.locator("#course-edit-form button[type=submit]").click()
        edited_example = page.locator(".calendar-event.is-course", has_text=f"深度学习导论-已编辑-{run_id}").first
        expect(edited_example).to_be_visible(timeout=15_000)
        edited_example.click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("[data-delete-course]").click()
        expect(page.locator(".calendar-event.is-course", has_text=f"深度学习导论-已编辑-{run_id}")).to_have_count(0, timeout=15_000)
        page.locator("[data-open-smart-add]").click()
        expect(page.locator(".smart-add-grid")).to_be_visible()
        page.locator('[data-smart-add-mode="academic"]').click()
        expect(page.locator("#academic-extract-text")).to_be_visible()
        page.locator("#academic-use-model").uncheck()
        page.locator("#academic-extract-text").fill(f"2026年11月26日校庆活动-{run_id}，全校停课半天")
        page.locator("[data-extract-academic]").click()
        expect(page.locator("[data-academic-draft]")).to_have_count(1, timeout=15_000)
        page.locator("[data-academic-field='title']").fill(f"校庆活动-{run_id}")
        page.locator("[data-import-academic]").click()
        expect(page.locator(".calendar-event.is-academic", has_text=f"校庆活动-{run_id}").first).to_be_visible(timeout=15_000)
        page.locator(".calendar-event.is-academic", has_text=f"校庆活动-{run_id}").first.click()
        expect(page.locator(".academic-detail-overlay")).to_be_visible()
        page.locator("[data-edit-academic]").click()
        expect(page.locator("#academic-event-edit-form")).to_be_visible()
        page.locator("#academic-edit-title").fill(f"校庆主题活动-{run_id}")
        page.locator("#academic-event-edit-form button[type=submit]").click()
        expect(page.locator(".calendar-event.is-academic", has_text=f"校庆主题活动-{run_id}").first).to_be_visible(timeout=15_000)
        page.locator('[data-calendar-range="week"]').click()
        expect(page.locator(".timetable-grid")).to_be_visible(timeout=15_000)
        expect(page.locator(".timetable-time")).not_to_have_count(0)
        expect(page.locator(".timetable-time.is-lunch")).to_have_count(1)
        expect(page.locator(".timetable-agenda-cell")).to_have_count(7)
        expect(page.locator(".week-task-agenda")).to_have_count(0)
        page.screenshot(path=str(ARTIFACTS / "browser-timetable.png"), full_page=True, animations="disabled")
        page.locator(".calendar-display-settings summary").click()
        page.locator("[data-calendar-grid-lines]").uncheck()
        expect(page.locator(".timetable-grid")).to_have_class(re.compile("hide-grid-lines"))
        page.locator(".calendar-display-settings summary").click()
        page.locator("[data-calendar-grid-lines]").check()
        page.locator('[data-calendar-range="month"]').click()
        page.locator("[data-open-smart-add]").click()
        page.locator('[data-smart-add-mode="course"]').click()
        expect(page.locator("#course-extract-text")).to_be_visible()
        page.locator("#course-extract-use-model").uncheck()
        page.locator("#course-extract-text").fill(
            "周一一早八点上《数据结构》，在计算机楼302，老师爱点名；"
            "第二节接着上《离散数学》，同一个楼换到205。"
            "下午两节《计算机组成原理》，在计楼401。晚上可选《算法竞赛训练》。"
        )
        page.locator("[data-extract-courses]").click()
        expect(page.locator("[data-course-draft]")).to_have_count(4, timeout=15_000)
        expect(page.locator('[data-course-field="note"]').first).to_have_value("老师爱点名")
        first_course_draft = page.locator("[data-course-draft]").first
        expect(first_course_draft.locator('[data-course-field="period_start"]')).to_have_value("1")
        expect(first_course_draft.locator("[data-course-time-preview]")).to_contain_text("08:10–08:55")
        first_course_draft.locator('[data-course-field="time_mode"]').select_option("custom")
        expect(first_course_draft.locator("[data-course-custom-time-fields]")).to_be_visible()
        first_course_draft.locator('[data-course-field="time_mode"]').select_option("period")
        expect(first_course_draft.locator("[data-course-time-preview]")).to_contain_text("08:10–08:55")
        page.locator("[data-import-course-drafts]").click()
        expect(page.locator("#page-overlay")).to_have_count(0)
        expect(page.locator(".calendar-event.is-course", has_text="数据结构").first).to_be_visible(timeout=15_000)
        page.locator(".calendar-event.is-course", has_text="数据结构").first.click()
        expect(page.locator(".course-detail-overlay")).to_be_visible()
        page.locator("[data-edit-course]").click()
        expect(page.locator("#course-edit-form")).to_be_visible()
        page.locator("#edit-course-note").fill("老师爱点名，提前五分钟到")
        course_session_count = page.locator("[data-course-session]").count()
        page.locator("[data-add-course-session]").click()
        expect(page.locator("[data-course-session]")).to_have_count(course_session_count + 1)
        page.locator('[data-course-session="1"] [data-session-field="weekday"]').select_option("3")
        page.locator('[data-week-preset="odd"]').click()
        expect(page.locator("[data-course-week]:checked").first).to_be_checked()
        page.locator('[data-week-preset="all"]').click()
        page.locator("#course-edit-form button[type=submit]").click()
        expect(page.locator(".calendar-event.is-course", has_text="数据结构").first).to_be_visible(timeout=15_000)
        page.locator(".calendar-event.is-course", has_text="数据结构").first.click()
        page.locator("[data-duplicate-course]").click()
        expect(page.locator(".calendar-event.is-course", has_text="数据结构 副本").first).to_be_visible(timeout=15_000)
        page.locator(".calendar-event.is-course", has_text="数据结构 副本").first.click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("[data-delete-course]").click()
        expect(page.locator(".calendar-event.is-course", has_text="数据结构 副本")).to_have_count(0, timeout=15_000)
        page.locator("[data-open-calendar-settings]").click()
        page.locator("#semester-start").fill("2026-09-06")
        page.locator("#semester-end").fill("2027-01-10")
        page.locator("#calendar-settings-form button[type=submit]").click()
        expect(page.locator("#toast")).to_contain_text("学期设置已保存", timeout=15_000)
        page.locator("[data-open-smart-add]").click()
        page.locator('[data-smart-add-mode="task"]').click()
        expect(page.locator("#task-parse-form")).to_be_visible()
        page.locator("#task-parse-text").fill(
            "今天复习高等数学两小时，重点看极限。背单词30分钟。明天交英语作业。"
        )
        page.locator("#task-parse-form button[type=submit]").click()
        expect(page.locator("[data-parsed-task-row]").first).to_be_visible(timeout=15_000)
        parsed_count = page.locator("[data-parsed-task-row]").count()
        page.locator("[data-parsed-title]").first.fill("复习高数极限定理")
        expect(page.locator("[data-import-parsed-tasks]")).to_contain_text(str(parsed_count))
        page.locator("[data-import-parsed-tasks]").click()
        expect(page.locator("#page-overlay")).to_have_count(0)
        expect(page.locator("#toast")).to_contain_text("已导入", timeout=15_000)
        task_item = page.locator("[data-task-detail]", has_text="复习高数极限定理").first
        expect(task_item).to_be_visible(timeout=15_000)
        task_item.click()
        expect(page.locator(".task-detail-overlay")).to_be_visible()
        page.locator("[data-edit-task]").click()
        expect(page.locator("#task-edit-form")).to_be_visible()
        page.locator("#edit-task-title").fill(f"复习高数极限定理-已编辑-{run_id}")
        page.locator("#task-edit-form button[type=submit]").click()
        expect(page.locator("[data-task-detail]", has_text=f"复习高数极限定理-已编辑-{run_id}").first).to_be_visible(timeout=15_000)
        task_count_before_delete = page.locator("[data-task-detail]").count()
        deletable_task = page.locator("[data-task-detail]").last
        deletable_task.click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("[data-delete-task]").click()
        expect(page.locator("[data-task-detail]")).to_have_count(task_count_before_delete - 1, timeout=15_000)

        page.evaluate(
            """async () => {
                const response = await fetch('/api/v1/learning/exam-room');
                const data = await response.json();
                for (const exam of data.exams || []) {
                    if (!/^(线性代数|数据结构)-\\d+$/.test(exam.course_name || '')) continue;
                    await fetch(`/api/v1/learning/exams/${encodeURIComponent(exam.id)}`, {
                        method: 'DELETE',
                    });
                }
            }"""
        )
        page.reload(wait_until="networkidle")
        page.locator("[data-open-smart-add]").click()
        page.locator('[data-smart-add-mode="exam"]').click()
        expect(page.locator("#exam-extract-text")).to_be_visible()
        expect(page.locator(".smart-text-input")).to_be_visible()
        expect(page.locator(".smart-image-dropzone")).to_be_visible()
        page.screenshot(path=str(ARTIFACTS / "browser-smart-input.png"), full_page=True, animations="disabled")
        page.evaluate(
            """async (encoded) => {
                const bytes = Uint8Array.from(atob(encoded), (char) => char.charCodeAt(0));
                const file = new File([bytes], 'pasted-exam.png', { type: 'image/png' });
                const event = new Event('paste', { bubbles: true, cancelable: true });
                Object.defineProperty(event, 'clipboardData', {
                    value: { items: [{ type: 'image/png', getAsFile: () => file }] },
                });
                document.dispatchEvent(event);
                await new Promise((resolve) => setTimeout(resolve, 100));
            }""",
            base64.b64encode(tiny_png).decode("ascii"),
        )
        expect(page.locator('[data-smart-image-preview="exam"] img')).to_be_visible()
        page.locator('[data-clear-smart-image="exam"]').click()
        page.locator("#exam-import-image").set_input_files(
            {"name": "exam-notice.png", "mimeType": "image/png", "buffer": tiny_png}
        )
        expect(page.locator('[data-smart-image-preview="exam"] img')).to_be_visible()
        page.locator('[data-clear-smart-image="exam"]').click()
        page.locator("#exam-use-model").uncheck()
        page.locator("#exam-extract-text").fill(
            f"{exam_name}期末考试，2026年12月20日上午9:00-11:00，博学楼A201，座位号18，闭卷，可带计算器\n"
            f"{exam_name_two}期末考试，2026年12月22日下午14:00-16:00，博学楼C101，座位号26，闭卷"
        )
        page.locator("[data-extract-exams]").click()
        expect(page.locator("[data-exam-draft]")).to_have_count(2, timeout=15_000)
        expect(page.locator('[data-exam-field="end_time"]').first).to_have_value("11:00")
        expect(page.locator('[data-exam-field="seat_number"]').first).to_have_value("18")
        page.locator("[data-import-exams]").click()
        expect(page.locator("#page-overlay")).to_have_count(0)
        page.locator('[data-calendar-move="1"]').click()
        exam_event = page.locator(".calendar-event.is-task.is-exam", has_text=exam_name).first
        expect(exam_event).to_be_visible(timeout=15_000)
        page.locator('[data-exam-countdown-mode="next"]').click()
        expect(page.locator(".exam-countdown")).to_have_count(1)
        page.locator('[data-exam-countdown-mode="all"]').click()
        expect(page.locator(".exam-countdown", has_text=run_id)).to_have_count(2, timeout=15_000)
        page.locator('[data-exam-countdown-mode="next"]').click()
        expect(page.locator(".exam-countdown")).to_have_count(1, timeout=15_000)
        exam_event.click()
        expect(page.locator(".exam-detail-overlay")).to_be_visible()
        page.locator("[data-edit-exam]").click()
        expect(page.locator("#exam-edit-form")).to_be_visible()
        page.locator("#edit-exam-end-time").fill("11:30")
        page.locator("#edit-exam-location").fill("博学楼B305")
        page.locator("#edit-exam-seat").fill("20")
        page.locator("#edit-exam-note").fill("闭卷，可带计算器，提前20分钟到场")
        page.locator("#exam-edit-form button[type=submit]").click()
        expect(page.locator("#toast")).to_contain_text("考试已更新", timeout=15_000)
        expect(exam_event).to_contain_text("09:00–11:30", timeout=15_000)
        expect(
            page.locator(".exam-countdown", has_text=exam_name)
            .locator(".exam-countdown-facts span", has_text="座位号")
        ).to_contain_text("20")
        exam_event.click()
        page.locator(".exam-detail-overlay [data-plan-exam]").click()
        expect(page.locator("#toast")).to_contain_text("复习计划", timeout=15_000)
        page.screenshot(path=str(ARTIFACTS / "browser-calendar.png"), full_page=True, animations="disabled")
        exam_event.click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("[data-delete-exam]").click()
        expect(page.locator("#toast")).to_contain_text("考试已删除", timeout=15_000)
        expect(page.locator(".calendar-event.is-task.is-exam", has_text=exam_name)).to_have_count(0, timeout=15_000)
        expect(page.locator(".calendar-event.is-task.is-exam", has_text=exam_name_two).first).to_be_visible(timeout=15_000)

        page.locator('[data-view="literature"]').click()
        page.locator("#literature-query").fill("multimodal")
        page.locator("#literature-form button[type=submit]").click()
        expect(page.locator(".paper-item").first).to_be_visible(timeout=15_000)
        page.locator("[data-save-paper]").first.click()
        page.locator('.section-tab[data-literature-mode="library"]').click()
        expect(page.locator("#paper-note-form")).to_be_visible(timeout=15_000)
        page.locator("#note-content").fill("这篇论文的多模态证据需要结合任务设置一起解释。")
        page.locator("#paper-note-form button[type=submit]").click()
        expect(page.locator(".note-card", has_text="多模态证据").first).to_be_visible(timeout=15_000)
        page.locator('.section-tab[data-literature-mode="review"]').click()
        expect(page.locator(".evidence-matrix")).to_be_visible(timeout=15_000)
        page.screenshot(path=str(ARTIFACTS / "browser-literature.png"), full_page=True, animations="disabled")

        page.locator('[data-view="data"]').click()
        expect(page.locator(".science-workbench")).to_be_visible(timeout=20_000)
        expect(page.locator(".science-hero")).to_contain_text("先找到实验")
        page.screenshot(path=str(ARTIFACTS / "browser-data.png"), full_page=True, animations="disabled")

        page.locator('[data-view="career"]').click()
        expect(page.locator("#growth-archive")).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-tab")).to_have_count(7)
        expect(page.locator(".growth-metric-card")).to_have_count(6)
        page.locator('.growth-tab[data-growth-tab="reports"]').click()
        expect(page.locator("#growth-report-form")).to_be_visible(timeout=15_000)
        page.locator('#growth-report-form [name="report_type"]').select_option("custom")
        page.locator('#growth-report-form [name="start"]').fill("2026-11-27")
        page.locator('#growth-report-form [name="end"]').fill("2026-11-27")
        page.locator('#growth-report-form [name="title"]').fill(f"学习闭环阶段报告-{run_id}")
        page.locator('#growth-report-form button[type="submit"]').click()
        expect(page.locator(".growth-report-card", has_text=f"学习闭环阶段报告-{run_id}")).to_be_visible(timeout=20_000)
        page.screenshot(path=str(ARTIFACTS / "browser-career.png"), full_page=True, animations="disabled")

        page.locator('[data-view="practice"]').click()
        practice_tabs = page.locator(".section-tabs .section-tab")
        expect(practice_tabs).to_have_count(7)
        expect(practice_tabs.nth(0)).to_contain_text("错题导入")
        expect(practice_tabs.nth(1)).to_contain_text("错题本")
        expect(practice_tabs.nth(2)).to_contain_text("题库")
        expect(practice_tabs.nth(3)).to_contain_text("回收站")
        expect(page.locator('.section-tab[data-practice-mode="bank"]')).to_have_class(re.compile("is-active"))
        expect(page.locator("#single-question-form")).to_be_visible()
        page.locator('.section-tab[data-practice-mode="practice"]').click()
        expect(page.locator(".practice-source-bar")).to_contain_text("从你的错题本选择")
        expect(page.locator(".empty-state-large")).to_contain_text("选择一本错题本")
        page.locator('.section-tab[data-practice-mode="books"]').click()
        expect(page.locator(".wrong-book-home")).to_be_visible(timeout=15_000)
        page.locator('[data-practice-action="show-create-book"]').first.click()
        page.locator("#wrong-book-name").fill(f"高数错题本-{run_id}")
        page.locator("#wrong-book-subject").fill("高等数学")
        page.locator("#wrong-book-create-form button[type=submit]").click()
        expect(page.locator(".wrong-book-card", has_text=f"高数错题本-{run_id}")).to_be_visible(timeout=15_000)
        page.locator('.section-tab[data-practice-mode="bank"]').click()
        expect(page.locator("#single-question-form")).to_be_visible()
        expect(page.locator('[data-single-input-panel="image"]')).to_be_visible()
        expect(page.locator('[data-single-input-panel="text"]')).to_be_hidden()
        expect(page.locator("#single-wrong-library")).to_be_visible()
        expect(page.locator("#single-bank-library")).to_be_hidden()
        page.locator('[data-single-target="bank"]').click()
        expect(page.locator("#single-wrong-library")).to_be_hidden()
        expect(page.locator("#single-bank-library")).to_be_visible()
        expect(page.locator("#single-question-submit-label")).to_contain_text("训练题库")
        page.locator('[data-single-target="wrong"]').click()
        expect(page.locator("#single-wrong-library")).to_be_visible()
        expect(page.locator("#single-bank-library")).to_be_hidden()
        page.locator('[data-exam-action="single-input-image"]').click()
        expect(page.locator('[data-single-input-panel="image"]')).to_be_visible()
        page.locator("#single-question-image").set_input_files(
            {"name": "question-preview.png", "mimeType": "image/png", "buffer": tiny_png}
        )
        expect(page.locator("#single-question-image-preview")).to_be_visible()
        expect(page.locator("#single-question-image-preview img")).to_have_count(1)
        page.screenshot(
            path=str(ARTIFACTS / "browser-single-question-image.png"),
            full_page=True,
            animations="disabled",
        )
        page.locator("[data-clear-single-question-image]").click()
        expect(page.locator("#single-question-image-preview")).to_be_hidden()
        page.locator('[data-exam-action="single-input-text"]').click()
        expect(page.locator('[data-single-input-panel="text"]')).to_be_visible()
        expect(page.locator('[data-single-input-panel="image"]')).to_be_hidden()
        expect(page.locator(".exam-capture-empty")).to_have_count(0)
        expect(page.locator("#exam-file")).to_have_count(0)
        page.locator('[data-exam-action="close-capture"]').first.click()
        page.locator('[data-exam-action="focus-multi-import"]').click()
        expect(page.locator("#exam-file")).to_be_attached(timeout=15_000)
        page.locator("#exam-kind").select_option("bank")
        expect(page.locator("#exam-target-bank-collection")).to_be_visible()
        page.locator('[data-exam-action="new-bank-collection"]').click()
        page.locator("#new-bank-collection-name").fill(f"高数训练题库-{run_id}")
        page.locator("#new-bank-collection-form button[type=submit]").click()
        expect(page.locator("#exam-target-bank-collection option:checked")).to_contain_text(f"高数训练题库-{run_id}", timeout=15_000)
        page.locator('[data-exam-action="ocr-settings"]').click()
        expect(page.locator(".recognition-summary")).to_be_visible()
        expect(page.locator("#page-overlay .notice-box")).to_have_count(0)
        page.locator("#page-overlay [data-close-drawer]").click()
        csv_text = (
            "题干,选项,答案,解析,知识点,难度\n"
            f"栈{run_id}的特点是什么？,A.先进先出|B.后进先出,B,栈按最后进入的元素先出,栈,简单\n"
            f"队列{run_id}的特点是什么？,A.先进先出|B.后进先出,A,队列按先进先出原则,队列,简单\n"
        )
        page.locator("#exam-file").set_input_files(
            {
                "name": "smoke-questions.csv",
                "mimeType": "text/csv",
                "buffer": csv_text.encode("utf-8"),
            }
        )
        expect(page.locator(".exam-preview-card").first).to_be_visible(timeout=20_000)
        expect(page.locator(".exam-preview-card")).to_have_count(2)
        page.screenshot(path=str(ARTIFACTS / "browser-exam-bank-preview.png"), full_page=True, animations="disabled")
        page.locator('[data-exam-action="commit"]').click()
        page.locator('.section-tab[data-practice-mode="questionBank"]').click()
        expect(page.locator(".bank-collection-bar")).to_be_visible()
        expect(page.locator(".exam-count")).not_to_have_text("0", timeout=20_000)
        expect(page.locator(".exam-bank-list")).to_be_visible(timeout=15_000)
        page.locator('.section-tab[data-practice-mode="trash"]').click()
        expect(page.locator(".exam-trash-panel")).to_be_visible(timeout=15_000)
        page.locator('.section-tab[data-practice-mode="bank"]').click()
        expect(page.locator("#single-question-form")).to_be_visible()
        page.locator('#single-question-form [data-exam-action="new-library"]').click()
        expect(page.locator("#new-question-library-form")).to_be_visible()
        page.locator("#new-question-library-name").fill(f"单题错题本-{run_id}")
        page.locator("#new-question-library-subject").fill("数学")
        page.locator("#new-question-library-form button[type=submit]").click()
        expect(page.locator("#single-library option:checked")).to_contain_text(f"单题错题本-{run_id}", timeout=15_000)
        page.locator("#single-question-text").fill(f"单题导入验证-{run_id}：函数极限如何判断？")
        page.locator("#single-question-answer").fill("先检查左右极限。")
        page.locator("#single-question-form button[type=submit]").click()
        expect(page.locator("#single-question-form")).to_have_count(0)
        page.locator('.section-tab[data-practice-mode="books"]').click()
        expect(page.locator(".wrong-book-card", has_text=f"单题错题本-{run_id}")).to_be_visible(timeout=15_000)
        page.locator(".wrong-book-card", has_text=f"单题错题本-{run_id}").locator('[data-practice-action="practice-book"]').click()
        expect(page.locator(".imported-practice-layout")).to_be_visible(timeout=15_000)
        expect(page.locator(".imported-question-text")).to_contain_text(f"单题导入验证-{run_id}")
        page.reload(wait_until="networkidle")
        expect(page.locator("#login-form")).to_have_count(0)
        page.locator('[data-view="practice"]').click()
        page.locator('.section-tab[data-practice-mode="books"]').click()
        expect(page.locator(".wrong-book-card", has_text=f"单题错题本-{run_id}")).to_be_visible(timeout=15_000)

        page.goto(f"{APP_URL}#/today", wait_until="networkidle")
        expect(page.locator("#quick-task-title")).to_be_visible(timeout=15_000)
        page.locator("#quick-task-title").fill(quick_task_title)
        page.locator("#quick-task-form button[type=submit]").click()
        quick_task = page.locator("[data-task-detail]", has_text=quick_task_title)
        expect(quick_task).to_be_visible(timeout=15_000)
        quick_task.click()
        expect(page.locator(".task-detail-overlay")).to_be_visible()
        page.locator("[data-toggle-task-detail]").click()
        expect(page.locator(".task-detail-overlay")).to_contain_text("已完成", timeout=15_000)
        page.locator(".task-detail-overlay .button-primary[data-close-overlay]").click()
        expect(quick_task).to_have_class("today-task is-complete", timeout=15_000)
        page.screenshot(path=str(ARTIFACTS / "browser-today-linked.png"), full_page=True, animations="disabled")

        responsive = {}
        for width, height in [(1920, 1080), (1366, 768)]:
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(250)
            responsive[(width, height)] = page.evaluate(
                """() => {
                    const body = getComputedStyle(document.body);
                    const title = getComputedStyle(document.querySelector('.action-title'));
                    const head = getComputedStyle(document.querySelector('.page-head.is-copy-hidden'));
                    return {
                        bodyFont: Number.parseFloat(body.fontSize),
                        titleFont: Number.parseFloat(title.fontSize),
                        contentWidth: Math.round(document.querySelector('.view-root').getBoundingClientRect().width),
                        hiddenHeadGap: Number.parseFloat(head.marginBottom),
                    };
                }"""
            )
            page.screenshot(
                path=str(ARTIFACTS / f"browser-responsive-{width}x{height}.png"),
                full_page=False,
                animations="disabled",
            )
        assert responsive[(1920, 1080)]["bodyFont"] > responsive[(1366, 768)]["bodyFont"]
        assert responsive[(1920, 1080)]["titleFont"] > responsive[(1366, 768)]["titleFont"]
        assert responsive[(1920, 1080)]["contentWidth"] > responsive[(1366, 768)]["contentWidth"]
        assert responsive[(1366, 768)]["hiddenHeadGap"] <= 2

        page.set_viewport_size({"width": 1366, "height": 768})
        page.goto(f"{APP_URL}#/calendar", wait_until="networkidle")
        page.wait_for_timeout(300)
        laptop_calendar = page.evaluate(
            """() => {
                const box = (selector) => {
                    const rect = document.querySelector(selector).getBoundingClientRect();
                    return { top: rect.top, bottom: rect.bottom, height: rect.height };
                };
                const cards = [...document.querySelector('.calendar-side').children].map((element) => {
                    const rect = element.getBoundingClientRect();
                    return {
                        top: rect.top,
                        bottom: rect.bottom,
                        height: rect.height,
                        overflow: element.scrollHeight - element.clientHeight,
                    };
                });
                return {
                    viewportHeight: window.innerHeight,
                    calendar: box('.calendar-sheet'),
                    side: box('.calendar-side'),
                    cards,
                };
            }"""
        )
        assert laptop_calendar["calendar"]["bottom"] <= laptop_calendar["viewportHeight"] - 20
        assert abs(laptop_calendar["calendar"]["bottom"] - laptop_calendar["side"]["bottom"]) <= 1
        assert abs(laptop_calendar["cards"][1]["height"] - laptop_calendar["cards"][2]["height"]) <= 1
        assert laptop_calendar["cards"][0]["overflow"] <= 6
        page.screenshot(
            path=str(ARTIFACTS / "browser-calendar-1366x768.png"),
            full_page=False,
            animations="disabled",
        )
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{APP_URL}#/ai-chat", wait_until="networkidle")
        expect(page.locator(".agent-workspace-shell")).to_be_visible(timeout=15_000)
        page.locator('[data-agent-mobile="left"]').click()
        expect(page.locator(".agent-left")).to_be_visible()
        page.locator(".agent-left [data-agent-collapse-left]").click()
        page.locator('[data-agent-mobile="right"]').click()
        expect(page.locator(".agent-right")).to_be_visible()
        page.locator(".agent-right [data-agent-collapse-right]").click()
        page.screenshot(
            path=str(ARTIFACTS / "browser-agent-mobile.png"),
            full_page=False,
            animations="disabled",
        )

        assert not console_errors, console_errors
        assert not page_errors, page_errors
        assert not failed_responses, failed_responses
        mock_model_server.shutdown()
        print(
            "browser smoke passed:",
            {
                "parsed_tasks": parsed_count,
                "screenshots": [
                    path.name for path in sorted(ARTIFACTS.glob("browser-*.png"))
                ],
            },
        )
        browser.close()


if __name__ == "__main__":
    main()
