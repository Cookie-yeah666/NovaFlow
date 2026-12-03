from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "static" / "portal" / "assets"
ARTIFACTS = ROOT / ".test-artifacts" / "novaflow-capture"


def login_or_create(page: Page) -> None:
    overlay = page.locator("#page-overlay.login-overlay")
    if not overlay.count() or not overlay.is_visible():
        return
    page.locator("#login-student-id").fill("2025001001")
    if page.locator("#login-display-name").count():
        page.locator("#login-display-name").fill("林晓舟")
    page.locator("#login-password").fill("NovaFlow2026!")
    if page.locator("#login-password-confirm").count():
        page.locator("#login-password-confirm").fill("NovaFlow2026!")
    page.locator('#page-overlay button[type="submit"]').click()
    overlay.wait_for(state="hidden")


def save_webp(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        image.convert("RGB").save(destination, "WEBP", quality=88, method=6)


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    base_url = os.environ.get("NOVAFLOW_PREVIEW_URL", "http://127.0.0.1:8101")
    console_errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(
            viewport={"width": 1440, "height": 960},
            device_scale_factor=1,
        )
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error"
            else None,
        )
        page.goto(f"{base_url}/app", wait_until="networkidle")
        login_or_create(page)
        page.evaluate(
            """
            async () => {
              const api = window.StudyForge.api;
              await api('/api/v1/learning/tasks', {
                method: 'POST',
                body: {tasks: [
                  {title: '整理《深度学习》第 6 章笔记', detail: '梳理注意力机制与位置编码', duration_min: 40, priority: 'high'},
                  {title: '完成线性代数错题复盘', detail: '重点复习特征值与相似矩阵', duration_min: 30, priority: 'medium'},
                  {title: '撰写课程展示提纲', detail: '准备周五的小组汇报', duration_min: 35, priority: 'medium'},
                  {title: '核对实验数据异常值', detail: '比较原始记录与清洗结果', duration_min: 25, priority: 'low'}
                ]}
              });
              for (const course of [
                {name: '数据结构', teacher: '周老师', weekday: 6, start_time: '10:00', end_time: '11:40', location: '理工楼 B302', color: '#2b6977'},
                {name: '学术写作', teacher: '林老师', weekday: 2, start_time: '14:00', end_time: '15:40', location: '文科楼 204', color: '#9a7c3e'},
                {name: '概率论与数理统计', teacher: '顾老师', weekday: 4, start_time: '08:00', end_time: '09:40', location: '数学楼 101', color: '#6c66a8'}
              ]) {
                await api('/api/v1/learning/courses', {method: 'POST', body: course});
              }
              for (const item of [
                {name: '高等数学错题本', subject: '高等数学'},
                {name: '数据结构练习册', subject: '数据结构'},
                {name: '大学物理实验题', subject: '大学物理'}
              ]) {
                await api('/api/v1/learning/libraries', {method: 'POST', body: item});
              }
              const encode = (text) => btoa(unescape(encodeURIComponent(text)));
              await api('/api/v1/library/documents', {
                method: 'POST',
                body: {
                  filename: '深度学习导论 · 自注意力.md',
                  kind: 'course',
                  content_base64: encode('# 自注意力\\n\\n自注意力让序列中的任意位置直接建立联系。\\n\\n## 核心组成\\n\\nQuery、Key 与 Value 分别表示查询、索引与内容。')
                }
              });
              await api('/api/v1/library/documents', {
                method: 'POST',
                body: {
                  filename: '线性代数复习提纲.md',
                  kind: 'course',
                  content_base64: encode('# 线性代数复习提纲\\n\\n1. 向量空间\\n2. 线性变换\\n3. 特征值与特征向量')
                }
              });
              const conversation = await api('/api/v1/learning/ai/conversations', {
                method: 'POST',
                body: {title: '线性代数复习路径'}
              });
              await api(`/api/v1/learning/ai/conversations/${conversation.id}/local-result`, {
                method: 'POST',
                body: {
                  user_message: '根据我最近的错题，帮我安排一轮线性代数复习。',
                  assistant_message: '先用 20 分钟复盘特征值与相似矩阵，再完成 6 道错题。最后用一道综合题检查矩阵对角化与二次型之间的联系。'
                }
              });
            }
            """
        )
        page.reload(wait_until="networkidle")
        page.wait_for_selector("#view-root .view-page", timeout=20_000)
        page.wait_for_timeout(700)
        page.locator(".sidebar-account-avatar").evaluate("(node) => node.textContent = '林'")

        captures: dict[str, Path] = {}

        def capture(name: str) -> None:
            path = ARTIFACTS / f"{name}.png"
            page.screenshot(path=str(path), full_page=False)
            captures[name] = path

        capture("today")
        page.locator('.nav-item[data-view="calendar"]').click()
        page.wait_for_timeout(800)
        capture("calendar")

        page.locator('.nav-item[data-view="knowledge"]').click()
        page.wait_for_timeout(900)
        capture("reader")

        page.evaluate("window.StudyForgeNavigate('#/practice?mode=questionBank')")
        page.wait_for_timeout(1200)
        capture("practice-bank")
        page.evaluate("window.StudyForgeNavigate('#/practice?mode=practice')")
        page.wait_for_timeout(900)
        capture("practice")

        page.locator('.nav-item[data-view="ai-chat"]').click()
        page.wait_for_timeout(900)
        capture("ai-chat")
        page.locator('[data-ai-mode="agent"]').click()
        page.wait_for_timeout(900)
        capture("agent")

        page.locator('.nav-item[data-view="literature"]').click()
        page.wait_for_timeout(900)
        capture("literature")

        page.locator('.nav-item[data-view="data"]').click()
        page.wait_for_timeout(900)
        capture("science")

        page.locator('.nav-item[data-view="career"]').click()
        page.wait_for_timeout(900)
        capture("growth")
        achievements = page.locator('[data-growth-tab="achievements"]')
        if achievements.count():
            achievements.click()
            page.wait_for_timeout(700)
            page.screenshot(
                path=str(ARTIFACTS / "growth-achievements.png"),
                full_page=True,
            )
            captures["growth-achievements"] = ARTIFACTS / "growth-achievements.png"

        browser.close()

    save_webp(captures["today"], ASSETS / "today.webp")
    save_webp(captures["calendar"], ASSETS / "calendar.webp")
    save_webp(captures["reader"], ASSETS / "reader.webp")
    save_webp(captures["practice"], ASSETS / "practice.webp")
    save_webp(captures["ai-chat"], ASSETS / "ai-chat.webp")
    save_webp(captures["agent"], ASSETS / "agent.webp")
    save_webp(captures["agent"], ASSETS / "agent-workspace.webp")
    save_webp(captures["agent"], ASSETS / "agent-execution.webp")
    save_webp(captures["literature"], ASSETS / "literature.webp")
    save_webp(captures["science"], ASSETS / "science.webp")
    save_webp(captures["growth"], ASSETS / "growth.webp")
    if "growth-achievements" in captures:
        save_webp(
            captures["growth-achievements"],
            ASSETS / "growth-achievements.webp",
        )

    preview = ASSETS / "preview"
    preview.mkdir(parents=True, exist_ok=True)
    save_webp(captures["today"], preview / "today.webp")
    save_webp(captures["calendar"], preview / "calendar.webp")
    save_webp(captures["ai-chat"], preview / "ai-chat.webp")
    save_webp(captures["reader"], preview / "knowledge.webp")
    save_webp(captures["practice-bank"], preview / "practice-bank.webp")
    save_webp(captures["practice"], preview / "practice.webp")
    save_webp(captures["literature"], preview / "literature.webp")
    save_webp(captures["growth"], preview / "career.webp")

    if console_errors:
        raise RuntimeError("Browser console errors:\n" + "\n".join(console_errors))


if __name__ == "__main__":
    main()
