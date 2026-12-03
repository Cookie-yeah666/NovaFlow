from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _browser_executable() -> str:
    configured = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE", "")
    if configured:
        return configured
    candidates = sorted(
        Path.home().glob(
            "AppData/Local/ms-playwright/chromium_headless_shell-*"
            "/chrome-headless-shell-win64/chrome-headless-shell.exe"
        )
    )
    if not candidates:
        raise RuntimeError("No Playwright Chromium executable found")
    return str(candidates[-1])


def main() -> None:
    output = Path(os.environ["PORTAL_PRODUCT_SHOT_DIR"])
    output.mkdir(parents=True, exist_ok=True)
    base_url = os.environ.get("PORTAL_PREVIEW_URL", "http://127.0.0.1:8130")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            executable_path=_browser_executable(),
        )
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        page.goto(f"{base_url}/login?next=%2Fapp", wait_until="networkidle")
        page.locator("#login-identifier").fill("preview@studyforge.local")
        page.locator("#login-password").fill("NovaFlow2026!")
        page.locator("#cloud-login-form button[type=submit]").click()
        page.wait_for_url(f"{base_url}/app")
        page.wait_for_selector("#view-root .view-page", timeout=20_000)
        if os.environ.get("PORTAL_CAPTURE_SEED_DATA", "1") != "0":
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
        page.wait_for_timeout(900)
        page.evaluate(
            """
            () => {
              const avatar = document.querySelector('.sidebar-account-avatar');
              if (avatar) avatar.textContent = '林';
            }
            """
        )
        page.screenshot(path=str(output / "today-current.png"), full_page=False)

        page.locator('.nav-item[data-view="calendar"]').click()
        page.wait_for_timeout(700)
        page.screenshot(path=str(output / "calendar-current.png"), full_page=False)

        page.locator('.nav-item[data-view="practice"]').click()
        page.wait_for_timeout(3200)
        page.screenshot(path=str(output / "practice-current.png"), full_page=False)

        page.locator('.nav-item[data-view="ai-chat"]').click()
        page.wait_for_timeout(1000)
        page.screenshot(path=str(output / "ai-current.png"), full_page=False)

        page.locator('[data-ai-mode="agent"]').click()
        page.wait_for_timeout(900)
        page.screenshot(path=str(output / "agent-current.png"), full_page=False)

        page.locator('.nav-item[data-view="literature"]').click()
        page.wait_for_timeout(1000)
        page.screenshot(path=str(output / "literature-current.png"), full_page=False)

        page.locator('.nav-item[data-view="data"]').click()
        page.wait_for_timeout(900)
        page.screenshot(path=str(output / "science-current.png"), full_page=False)

        page.locator('.nav-item[data-view="career"]').click()
        page.wait_for_timeout(900)
        page.screenshot(path=str(output / "growth-current.png"), full_page=False)

        browser.close()
    print(output)


if __name__ == "__main__":
    main()
