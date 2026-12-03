from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts" / "ui-clean-state"
ARTIFACTS.mkdir(parents=True, exist_ok=True)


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
    raise RuntimeError("clean-state server did not start")


def main() -> None:
    port = _free_port()
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="studyforge-clean-state-") as data_dir:
        env = {
            **os.environ,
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
                str(port),
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            _wait_for_server(port)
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
                page.goto(f"http://127.0.0.1:{port}/app", wait_until="networkidle")
                if page.locator("#login-form").count():
                    with page.expect_navigation(wait_until="networkidle"):
                        page.locator("#login-form button[type=submit]").click()

                body = page.locator("body")
                for sample in ("深度学习导论", "数据分析方法", "注意力实验数据"):
                    expect(body).not_to_contain_text(sample)
                expect(page.locator(".today-course-card")).to_have_count(0)
                expect(page.locator(".today-task-list")).to_contain_text(
                    "今天还没有要显示的任务"
                )
                page.screenshot(
                    path=str(ARTIFACTS / "today-empty.png"),
                    animations="disabled",
                )

                page.locator('[data-view="calendar"]').click()
                expect(page.locator(".calendar-event")).to_have_count(0)
                expect(page.locator(".exam-countdown-card")).to_contain_text(
                    "还没有后续考试"
                )
                calendar_alignment = page.evaluate(
                    """() => {
                        const headers = [...document.querySelectorAll('.calendar-weekdays span')].map((node) => node.getBoundingClientRect());
                        const days = [...document.querySelectorAll('.calendar-grid .calendar-day')].slice(0, 7).map((node) => node.getBoundingClientRect());
                        return headers.map((header, index) => Math.max(
                            Math.abs(header.left - days[index].left),
                            Math.abs(header.right - days[index].right),
                        ));
                    }"""
                )
                assert max(calendar_alignment) < 1.5, calendar_alignment
                expect(page.locator(".calendar-month-body")).to_have_count(1)
                assert page.evaluate(
                    "getComputedStyle(document.querySelector('.calendar-weekdays span')).textAlign"
                ) == "center"
                expect(page.locator(".calendar-day.is-muted").first).to_contain_text(
                    __import__("re").compile(r"\d+")
                )
                expect(page.locator(".calendar-day-note-add")).to_have_count(0)
                expect(page.locator("[data-add-selected-note]")).to_have_count(0)
                expect(page.locator(".calendar-day.is-note-selected")).to_have_count(0)
                page.locator(".calendar-grid .calendar-day").nth(7).dblclick()
                expect(page.locator(".calendar-day-detail-overlay")).to_be_visible()
                expect(page.locator(".calendar-day-detail-overlay")).to_contain_text(
                    "当天详情"
                )
                edit_day_button = page.locator("[data-edit-calendar-day]")
                expect(edit_day_button).to_have_text("编辑该日期相关事项")
                page.screenshot(
                    path=str(ARTIFACTS / "calendar-day-detail.png"),
                    animations="disabled",
                )
                edit_day_button.click()
                expect(page.locator("[data-calendar-day-edit-mode]")).to_have_count(4)
                for label in ("课程", "作业任务", "考试", "日期备注 / 校历"):
                    expect(page.locator(".calendar-day-edit-overlay")).to_contain_text(label)
                page.screenshot(
                    path=str(ARTIFACTS / "calendar-edit-menu.png"),
                    animations="disabled",
                )
                page.locator('[data-calendar-day-edit-mode="task"]').click()
                expect(page.locator("#calendar-day-task-form")).to_be_visible()
                expect(page.locator("#calendar-day-task-due")).to_have_value("2026-11-02")
                page.screenshot(
                    path=str(ARTIFACTS / "calendar-task-form.png"),
                    animations="disabled",
                )
                page.locator("#calendar-day-task-title").fill("日期详情测试任务")
                page.locator("#calendar-day-task-form").evaluate("(form) => form.requestSubmit()")
                expect(page.locator(".toast")).to_contain_text("任务已添加", timeout=15_000)

                page.locator(".calendar-grid .calendar-day").nth(7).dblclick()
                page.locator("[data-edit-calendar-day]").click()
                page.locator('[data-calendar-day-edit-mode="exam"]').click()
                expect(page.locator("#calendar-day-exam-form")).to_be_visible()
                expect(page.locator("#calendar-day-exam-date")).to_have_value("2026-11-02")
                page.screenshot(
                    path=str(ARTIFACTS / "calendar-exam-form.png"),
                    animations="disabled",
                )
                page.locator("#calendar-day-exam-course").fill("日期详情测试考试")
                page.locator("#calendar-day-exam-form").evaluate("(form) => form.requestSubmit()")
                expect(page.locator(".toast")).to_contain_text("考试已添加", timeout=15_000)

                page.locator(".calendar-grid .calendar-day").nth(7).dblclick()
                page.locator("[data-edit-calendar-day]").click()
                page.locator('[data-calendar-day-edit-mode="course"]').click()
                expect(page.locator("#course-edit-form")).to_be_visible()
                page.screenshot(
                    path=str(ARTIFACTS / "calendar-course-form.png"),
                    animations="disabled",
                )
                page.locator("#edit-course-name").fill("日期详情测试课程")
                page.locator("#course-edit-form").evaluate("(form) => form.requestSubmit()")
                expect(page.locator(".toast")).to_contain_text("课程已创建", timeout=15_000)

                page.locator(".calendar-grid .calendar-day").nth(7).dblclick()
                page.locator("[data-edit-calendar-day]").click()
                page.locator('[data-calendar-day-edit-mode="academic"]').click()
                expect(page.locator("#academic-note-create-form")).to_be_visible()
                page.screenshot(
                    path=str(ARTIFACTS / "calendar-note-form.png"),
                    animations="disabled",
                )
                page.locator("#academic-note-title").fill("日期详情测试备注")
                page.locator("#academic-note-create-form").evaluate("(form) => form.requestSubmit()")
                expect(page.locator(".toast")).to_contain_text("日期备注已保存", timeout=15_000)
                filter_gap = page.evaluate(
                    """() => {
                        const card = document.querySelector('.calendar-control-deck').getBoundingClientRect();
                        const row = document.querySelector('.calendar-filter-row').getBoundingClientRect();
                        return card.bottom - row.bottom;
                    }"""
                )
                assert 12 <= filter_gap <= 22, filter_gap
                page.screenshot(
                    path=str(ARTIFACTS / "calendar-empty.png"),
                    animations="disabled",
                )
                page.locator('[data-calendar-range="week"]').click()
                expect(page.locator(".timetable-notes-label")).to_be_visible()
                expect(page.locator(".calendar-note-add")).to_have_count(0)
                page.locator(".timetable-agenda-cell.is-note-row").first.dblclick()
                expect(page.locator(".calendar-day-detail-overlay")).to_be_visible()
                page.locator("#page-overlay [data-close-overlay]").first.click()
                notes_box = page.locator(".timetable-notes-label").bounding_box()
                assert notes_box and notes_box["y"] + notes_box["height"] <= 960
                week_alignment = page.evaluate(
                    """() => {
                        const heads = [...document.querySelectorAll('.timetable-day-head')].map((node) => node.getBoundingClientRect());
                        const cells = [...document.querySelectorAll('.timetable-agenda-cell.is-note-row')].map((node) => node.getBoundingClientRect());
                        return heads.map((head, index) => Math.abs((head.left + head.width / 2) - (cells[index].left + cells[index].width / 2)));
                    }"""
                )
                assert max(week_alignment) < 1.5, week_alignment
                page.screenshot(
                    path=str(ARTIFACTS / "calendar-week-empty.png"),
                    animations="disabled",
                )

                for width in (1366, 1024):
                    page.set_viewport_size({"width": width, "height": 768})
                    page.reload(wait_until="networkidle")
                    page.locator('[data-view="calendar"]').click()
                    page.locator('[data-calendar-range="month"]').click()
                    month_alignment = page.evaluate(
                        """() => {
                            const heads = [...document.querySelectorAll('.calendar-weekdays span')].map((node) => node.getBoundingClientRect());
                            const cells = [...document.querySelectorAll('.calendar-grid .calendar-day')].slice(0, 7).map((node) => node.getBoundingClientRect());
                            return heads.map((head, index) => Math.abs((head.left + head.width / 2) - (cells[index].left + cells[index].width / 2)));
                        }"""
                    )
                    assert max(month_alignment) < 1.5, (width, month_alignment)
                    page.screenshot(
                        path=str(ARTIFACTS / f"calendar-month-{width}.png"),
                        animations="disabled",
                    )
                    page.locator('[data-calendar-range="week"]').click()
                    week_alignment = page.evaluate(
                        """() => {
                            const heads = [...document.querySelectorAll('.timetable-day-head')].map((node) => node.getBoundingClientRect());
                            const cells = [...document.querySelectorAll('.timetable-agenda-cell.is-note-row')].map((node) => node.getBoundingClientRect());
                            return heads.map((head, index) => Math.abs((head.left + head.width / 2) - (cells[index].left + cells[index].width / 2)));
                        }"""
                    )
                    assert max(week_alignment) < 1.5, (width, week_alignment)
                    page.screenshot(
                        path=str(ARTIFACTS / f"calendar-week-{width}.png"),
                        animations="disabled",
                    )

                page.locator('[data-view="knowledge"]').click()
                expect(page.locator(".reader-doc-list")).to_contain_text("还没有导入")
                for sample in ("Transformer 的注意力机制", "深度学习导论"):
                    expect(page.locator("#view-root")).not_to_contain_text(sample)

                page.locator('[data-view="literature"]').click()
                expect(page.locator("#view-root")).to_contain_text("文献库还是空的")
                page.screenshot(
                    path=str(ARTIFACTS / "literature-empty.png"),
                    animations="disabled",
                )

                page.locator('[data-view="data"]').click()
                expect(page.locator("body")).not_to_contain_text("注意力实验数据")

                page.locator('[data-view="ai-chat"]').click()
                expect(page.locator("body")).to_have_class(
                    __import__("re").compile(r"ai-workspace-open")
                )
                expect(page.locator(".ai-history-conversations .ai-conversation-row")).to_have_count(0)
                expect(page.locator(".ai-history-conversations")).to_contain_text(
                    "还没有历史对话"
                )
                page.wait_for_timeout(500)
                page.locator(".ai-history-conversations").evaluate(
                    """(node) => {
                        for (let index = 0; index < 24; index += 1) {
                            const row = document.createElement('div');
                            row.className = 'ai-conversation-row';
                            row.textContent = `测试滚动 ${index}`;
                            row.style.minHeight = '56px';
                            row.style.height = '56px';
                            node.appendChild(row);
                        }
                    }"""
                )
                page.locator(".ai-history-conversations").hover()
                page.mouse.wheel(0, 1200)
                history_metrics = page.locator(".ai-history-conversations").evaluate(
                    """(node) => ({
                        scrollTop: node.scrollTop,
                        scrollHeight: node.scrollHeight,
                        clientHeight: node.clientHeight,
                        parentHeight: node.parentElement.getBoundingClientRect().height,
                        historyHeight: node.closest('.ai-chat-history').getBoundingClientRect().height,
                        overflowY: getComputedStyle(node).overflowY,
                        rowCount: node.querySelectorAll('.ai-conversation-row').length,
                    })"""
                )
                assert history_metrics["scrollHeight"] > history_metrics["clientHeight"], history_metrics
                assert history_metrics["overflowY"] == "auto"
                assert page.evaluate("window.scrollY") == 0

                page.locator('[data-ai-mode="agent"]').click()
                expect(page.locator(".agent-project-list")).to_contain_text(
                    "还没有工作区"
                )
                assert not errors, errors
                browser.close()
        finally:
            app.terminate()
            try:
                app.wait(timeout=10)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait(timeout=10)
    print("clean-state browser smoke passed")


if __name__ == "__main__":
    main()
