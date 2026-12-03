from __future__ import annotations

import base64
import io
import os
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn
from PIL import Image
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def wait_for_port(port: int, timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"server did not start on {port}")


def image_base64() -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (80, 50), "white").save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def main() -> None:
    evidence = Path(os.environ["OVERHAUL_EVIDENCE_ROOT"])
    evidence.mkdir(parents=True, exist_ok=True)
    from app.main import create_app

    port = 8137
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    wait_for_port(port)

    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
            except Exception:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors: list[str] = []
            page.on(
                "console",
                lambda message: errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{port}/app", wait_until="networkidle")
            login = page.evaluate(
                """
                async () => {
                  const response = await fetch('/api/v1/experience/login', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                      student_id: '2527405091',
                      password: '740591'
                    })
                  });
                  return response.status;
                }
                """
            )
            assert login == 200
            page.reload(wait_until="networkidle")
            expect(page.locator("#login-form")).to_have_count(0)
            expect(page.locator('.nav-item[data-view="data"]')).to_be_visible()
            expect(page.locator('.nav-item[data-view="internships"]')).to_be_hidden()
            expect(page.locator('.nav-item[data-view="ai-chat"]')).to_be_visible()
            assert page.locator('.nav-item.needs-desktop').count() == 0
            agent_workspace = page.evaluate(
                """
                async () => {
                  const workspace = await window.StudyForge.api('/api/v1/agent/workspaces', {
                    method: 'POST',
                    body: {name: 'Web 全功能验收', permission: 'approval'}
                  });
                  await window.StudyForge.api(
                    `/api/v1/agent/workspaces/${workspace.id}/file`,
                    {
                      method: 'PUT',
                      body: {path: 'hello.py', content: 'print(\"web workspace\")'}
                    }
                  );
                  const file = await window.StudyForge.api(
                    `/api/v1/agent/workspaces/${workspace.id}/file?path=hello.py`
                  );
                  const terminal = await window.StudyForge.api(
                    `/api/v1/agent/workspaces/${workspace.id}/terminal`,
                    {
                      method: 'POST',
                      body: {command: 'python -V', timeout_ms: 10000}
                    }
                  );
                  return {
                    workspace: workspace.name,
                    file: file.content,
                    terminal
                  };
                }
                """
            )
            assert agent_workspace["workspace"] == "Web 全功能验收"
            assert "web workspace" in agent_workspace["file"]
            assert agent_workspace["terminal"]["success"] is True
            assert agent_workspace["terminal"]["stdout"].strip().startswith("Python")

            book_and_question = page.evaluate(
                """
                async (image) => {
                  const book = await window.StudyForge.api('/api/v1/learning/libraries', {
                    method: 'POST',
                    body: {name: '浏览器验收错题本', subject: '离散数学'}
                  });
                  await window.StudyForge.api('/api/v1/learning/questions/batch', {
                    method: 'POST',
                    body: {
                      library_id: book.id,
                      items: [{
                        question_text: '证明集合关系并写出完整过程。',
                        options: [],
                        reference_answer: '参考证明过程',
                        analysis: '按集合定义证明。',
                        knowledge_points: ['集合关系'],
                        difficulty: 'medium',
                        image_base64: image
                      }]
                    }
                  });
                  const questions = await window.StudyForge.api(
                    `/api/v1/learning/questions?library_id=${encodeURIComponent(book.id)}`
                  );
                  return {book, question: questions.items[0]};
                }
                """,
                image_base64(),
            )
            assert book_and_question["question"]["image_url"].startswith("data:image")
            page.evaluate(
                "async () => await window.StudyForgePracticeFeature.refreshBooks()"
            )

            page.locator('.nav-item[data-view="practice"]').click()
            page.locator('[data-practice-mode="practice"]').click()
            expect(page.locator(".practice-source-bar")).to_be_visible()
            practice_select = page.locator(
                "#view-root select[data-practice-action='pick-practice-book']"
            )
            expect(practice_select.locator("option")).to_have_count(2, timeout=15_000)
            practice_select.select_option(value=book_and_question["book"]["id"])
            expect(page.locator("#imported-practice-form")).to_be_visible(timeout=15_000)
            textarea = page.locator("#imported-practice-answer")
            textarea.fill("我输入的解题过程不能消失")
            page.locator("[data-practice-action='reveal-answer']").click()
            expect(textarea).to_have_value("我输入的解题过程不能消失")
            expect(page.locator(".answer-status")).to_contain_text("参考证明过程")
            expect(page.locator(".imported-question-image")).to_be_visible()
            page.screenshot(path=str(evidence / "wrong-book-practice.png"))

            bank_question = page.evaluate(
                """
                async () => {
                  const response = await window.StudyForge.api('/api/v1/exam/bank/questions', {
                    method: 'POST',
                    body: {
                      kind: 'bank',
                      question_text: '计算极限并解释每一步。',
                      options: [],
                      reference_answer: '极限为 1',
                      analysis: '使用等价无穷小。',
                      knowledge_points: ['极限'],
                      error_types: [],
                      difficulty: 'medium',
                      question_type: 'short_answer',
                      source: '浏览器验收',
                      tags: ['题库:验收'],
                      media: []
                    }
                  });
                  return response.question;
                }
                """
            )
            assert bank_question["id"]
            page.locator('[data-practice-mode="questionBank"]').click()
            expect(page.locator(".exam-question-card").first).to_be_visible(
                timeout=15_000
            )
            question_card_overflow = page.locator(".exam-question-card").first.evaluate(
                "(element) => element.scrollWidth - element.clientWidth"
            )
            assert question_card_overflow <= 1
            page.screenshot(path=str(evidence / "question-bank-grid.png"))
            page.locator('[data-practice-mode="practice"]').click()
            page.locator("[data-practice-action='use-question-bank']").click()
            expect(page.locator("[data-practice-action='select-bank-question']").first).to_be_visible(
                timeout=15_000
            )
            page.locator(
                f"[data-practice-action='select-bank-question'][data-question-id='{bank_question['id']}']"
            ).click()
            bank_answer = page.locator("#bank-practice-answer")
            bank_answer.fill("我的题库练习过程")
            page.locator("[data-practice-action='reveal-bank-answer']").click()
            expect(bank_answer).to_have_value("我的题库练习过程")
            expect(page.locator(".answer-status")).to_contain_text("极限为 1")
            page.locator("[data-practice-action='grade-bank-answer'][data-correct='1']").click()
            expect(page.locator(".answer-status").last).to_contain_text("已记录：答对")
            page.screenshot(path=str(evidence / "question-bank-practice.png"))

            page.locator('.nav-item[data-view="knowledge"]').click()
            page.locator("[data-load-sample]").first.click()
            expect(page.locator("[data-reader-text]")).to_be_visible(timeout=20_000)
            page.evaluate(
                """
                () => {
                  const blocks = [...document.querySelectorAll('[data-reader-text] [data-block-index]')];
                  const firstBlock = blocks[0];
                  const secondBlock = blocks[1];
                  const textNode = (element) => {
                    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
                    while (walker.nextNode()) {
                      if (!walker.currentNode.parentElement?.closest('.reader-anchor-badge')) {
                        return walker.currentNode;
                      }
                    }
                    return null;
                  };
                  const start = textNode(firstBlock);
                  const end = textNode(secondBlock);
                  const range = document.createRange();
                  range.setStart(start, Math.min(3, start.nodeValue.length));
                  range.setEnd(end, Math.min(5, end.nodeValue.length));
                  const selection = window.getSelection();
                  selection.removeAllRanges();
                  selection.addRange(range);
                  document.dispatchEvent(new Event('selectionchange'));
                  document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
                }
                """
            )
            page.locator("[data-mark-action='highlight']").click()
            cross_annotations = page.evaluate(
                """
                async () => {
                  const docs = await window.StudyForge.api('/api/v1/library/documents');
                  const doc = docs.items.find((item) => item.filename.includes('示例讲义'));
                  const data = await window.StudyForge.api(
                    `/api/v1/library/documents/${encodeURIComponent(doc.document_id)}/annotations`
                  );
                  return data.items;
                }
                """
            )
            assert cross_annotations
            assert len(cross_annotations[-1]["ranges"]) >= 2
            rich_html = page.evaluate(
                "() => window.StudyForge.renderRichText('第一行\\n第二行\\n第三行')"
            )
            assert rich_html.count("<br>") == 2

            page.locator('.nav-item[data-view="literature"]').click()
            expect(page.locator("[data-literature-root]")).to_be_visible(timeout=15_000)
            body_text = page.locator("#view-root").inner_text()
            for forbidden in (
                "Attention Is All You Need",
                "Multimodal Learning with Transformers",
                "CLIP: Connecting Text and Images",
            ):
                assert forbidden not in body_text
            expect(page.locator("[data-open-model-settings]").first).to_be_visible()
            page.locator("[data-open-model-settings]").first.click()
            expect(page.locator(".model-settings-workbench")).to_be_visible(timeout=15_000)
            assert "文献模型与识别设置" not in page.locator(".model-overlay").inner_text()
            page.screenshot(path=str(evidence / "unified-model-settings.png"))
            page.keyboard.press("Escape")

            page.evaluate(
                "() => { localStorage.setItem('studyforge_small_font_probe', '1'); }"
            )
            page.locator("#account-settings-button").click()
            page.locator("[data-account-section='workspace']").click()
            panel = page.locator(".account-settings-overlay .overlay-panel")
            panel.evaluate("(element) => { element.scrollTop = element.scrollHeight; }")
            page.wait_for_timeout(100)
            dimensions = panel.evaluate(
                "(element) => ({scrollHeight:element.scrollHeight, clientHeight:element.clientHeight, scrollTop:element.scrollTop})"
            )
            if dimensions["scrollHeight"] > dimensions["clientHeight"]:
                assert dimensions["scrollTop"] > 0
            expect(
                page.locator("[data-account-panel='workspace'] [type='submit']").last
            ).to_be_visible()
            expect(page.locator("[data-account-section='workspace']")).to_be_visible()
            page.screenshot(path=str(evidence / "account-settings-scroll.png"))
            page.keyboard.press("Escape")

            page.locator('.nav-item[data-view="calendar"]').click()
            page.locator("[data-calendar-range='month']").click()
            page.locator(".calendar-display-settings summary").click()
            calendar_cell = page.locator(
                ".calendar-day:not(.is-muted):not(.is-today)"
            ).first
            background_before = calendar_cell.evaluate(
                "(element) => getComputedStyle(element).backgroundColor"
            )
            radius_slider = page.locator("[data-calendar-style='radius']")
            opacity_slider = page.locator("[data-calendar-style='opacity']")
            radius_slider.fill("20")
            radius_slider.dispatch_event("input")
            page.locator(".calendar-display-settings").evaluate(
                "(element) => { element.open = true; }"
            )
            opacity_slider.fill("0.7")
            opacity_slider.dispatch_event("input")
            calendar_style = calendar_cell.evaluate(
                "(element) => ({radius:getComputedStyle(element).borderRadius, background:getComputedStyle(element).backgroundColor})"
            )
            assert calendar_style["radius"] == "20px"
            assert calendar_style["background"] != background_before

            page.locator('.nav-item[data-view="career"]').click()
            tiny_text = page.evaluate(
                """
                () => [...document.querySelectorAll('#view-root *')]
                  .filter((element) => element.children.length === 0 && element.textContent.trim())
                  .map((element) => parseFloat(getComputedStyle(element).fontSize))
                  .filter((size) => Number.isFinite(size) && size < 11)
                """
            )
            assert tiny_text == []

            unexpected_errors = [
                item for item in errors
                if not item.startswith("Failed to load resource:")
            ]
            assert not unexpected_errors, unexpected_errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    main()
