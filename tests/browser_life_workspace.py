from __future__ import annotations

from datetime import date
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".test-artifacts" / "life-workspace"


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    failed_responses: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: console_errors.append(f"pageerror: {error}"))
        page.on(
            "response",
            lambda response: failed_responses.append(
                f"{response.status} {response.request.method} {response.url}"
            )
            if response.status >= 400
            else None,
        )

        page.goto("http://127.0.0.1:8101/app", wait_until="networkidle")
        login_overlay = page.locator("#page-overlay.login-overlay")
        if login_overlay.count() and login_overlay.is_visible():
            page.locator("#login-student-id").fill("2527405091")
            if page.locator("#login-display-name").count():
                page.locator("#login-display-name").fill("陈昱麒")
            page.locator("#login-password").fill("740591")
            if page.locator("#login-password-confirm").count():
                page.locator("#login-password-confirm").fill("740591")
            page.locator('#page-overlay button[type="submit"]').click()
            expect(login_overlay).to_be_hidden()

        page.wait_for_timeout(1500)
        expect(page.locator('[data-workspace-mode="study"]')).to_contain_text("学习")
        expect(page.locator('[data-workspace-mode="office"]')).to_contain_text("校园")
        expect(page.locator('[data-workspace-mode="life"]')).to_contain_text("生活")

        page.locator('[data-workspace-mode="office"]').click()
        expect(page.locator("#office-nav")).to_be_visible()
        expect(page.locator("#life-nav")).to_be_hidden()
        expect(page.locator("#view-root")).to_contain_text("校园事务")

        page.locator('[data-workspace-mode="life"]').click()
        expect(page.locator("#learning-nav")).to_be_hidden()
        expect(page.locator("#office-nav")).to_be_hidden()
        expect(page.locator("#life-nav")).to_be_visible()
        expect(page.locator(".life-hero")).to_contain_text("把每一天")
        utility_box = page.locator(".sidebar-utility-nav").bounding_box()
        assert utility_box is not None and utility_box["y"] > 700
        for label in ("月度打卡", "每日锻炼", "记账本", "心情日记", "今日热点", "新闻热点", "追剧分享"):
            expect(page.locator(".life-module-grid")).to_contain_text(label)
        page.screenshot(path=str(ARTIFACTS / "life-home.png"), full_page=True)

        today = date.today().isoformat()
        page.locator('#life-nav [data-life-section="checkin"]').click()
        page.locator('form[data-life-form="habit"] input[name="name"]').fill("23:30 前睡觉")
        page.locator('form[data-life-form="habit"] button[type="submit"]').click()
        expect(page.locator(".life-habit-title").first).to_contain_text("23:30 前睡觉")
        today_button = page.locator(f'.life-day-button[data-date="{today}"]').first
        if "is-active" not in (today_button.get_attribute("class") or ""):
            today_button.click()
        expect(today_button).to_have_class(
            "life-day-button is-active is-today"
        )
        expect(page.locator(".life-habit-row").first).to_be_visible()
        page.wait_for_timeout(500)
        page.screenshot(path=str(ARTIFACTS / "life-checkin.png"), full_page=True)

        page.locator('#life-nav [data-life-section="fitness"]').click()
        page.locator('form[data-life-form="fitness"] input[name="activity"]').fill("跑步")
        page.locator('form[data-life-form="fitness"] input[name="minutes"]').fill("30")
        page.locator('form[data-life-form="fitness"] button[type="submit"]').click()
        expect(page.locator(".life-record-list")).to_contain_text("跑步")
        expect(page.locator(".life-dashboard-stats")).to_contain_text("30")

        page.locator('#life-nav [data-life-section="finance"]').click()
        page.locator('form[data-life-form="transaction"] input[name="amount"]').fill("28.50")
        page.locator('form[data-life-form="transaction"] input[name="category"]').fill("餐饮")
        page.locator('form[data-life-form="transaction"] button[type="submit"]').click()
        expect(page.locator(".life-category-list")).to_contain_text("餐饮")
        expect(page.locator(".life-record-list")).to_contain_text("¥28.50")

        page.locator('#life-nav [data-life-section="mood"]').click()
        page.locator('form[data-life-form="mood"] select[name="mood"]').select_option("4")
        page.locator('form[data-life-form="mood"] select[name="energy"]').select_option("4")
        page.locator('form[data-life-form="mood"] textarea[name="note"]').fill("今天完成了生活工作台")
        page.locator('form[data-life-form="mood"] button[type="submit"]').click()
        expect(page.locator(".life-mood-list")).to_contain_text("今天完成了生活工作台")
        page.screenshot(path=str(ARTIFACTS / "life-mood.png"), full_page=True)

        page.locator('#life-nav [data-life-section="shows"]').click()
        page.locator('form[data-life-form="show"] input[name="title"]').fill("漫长的季节")
        page.locator('form[data-life-form="show"] input[name="platform"]').fill("腾讯视频")
        page.locator('form[data-life-form="show"] input[name="progress_current"]').fill("5")
        page.locator('form[data-life-form="show"] input[name="progress_total"]').fill("12")
        page.locator('form[data-life-form="show"] textarea[name="note"]').fill("节奏和人物都很扎实")
        page.locator('form[data-life-form="show"] button[type="submit"]').click()
        show_card = page.locator(".life-show-card").filter(has_text="漫长的季节").last
        expect(show_card).to_be_visible()
        show_card.locator('[data-life-action="advance-show"]').click()
        expect(page.locator(".life-show-card").filter(has_text="6/12").first).to_be_visible()
        page.screenshot(path=str(ARTIFACTS / "life-shows.png"), full_page=True)

        page.locator('#life-nav [data-life-section="home"]').click()
        expect(page.locator(".life-dashboard-stats")).to_contain_text("分钟")
        expect(page.locator(".life-dashboard-stats")).to_contain_text("本月结余")
        expect(page.locator(".life-dashboard-stats")).to_contain_text("不错")

        page.locator('#life-nav [data-life-section="trends"]').click()
        expect(page.locator(".life-source-strip")).to_be_visible(timeout=15000)
        page.screenshot(path=str(ARTIFACTS / "life-trends.png"), full_page=True)
        page.locator('#life-nav [data-life-section="news"]').click()
        expect(page.locator(".life-source-strip")).to_be_visible(timeout=15000)
        page.screenshot(path=str(ARTIFACTS / "life-news.png"), full_page=True)
        page.locator('#life-nav [data-life-section="finance"]').click()

        page.locator('#life-nav [data-life-section="finance"]').click()
        expect(page.locator(".life-module-hero")).to_contain_text("日常收支有去处")
        expect(page).to_have_url("http://127.0.0.1:8101/app#/life?section=finance")

        page.reload(wait_until="networkidle")
        expect(page.locator("#life-nav")).to_be_visible()
        expect(page.locator(".life-module-hero")).to_contain_text("日常收支有去处")

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="networkidle")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        page.screenshot(path=str(ARTIFACTS / "life-mobile.png"), full_page=True)

        page.locator("#mobile-menu").click()
        page.locator('[data-workspace-mode="study"]').click()
        expect(page.locator("#learning-nav")).to_be_visible()
        expect(page.locator("#life-nav")).to_be_hidden()
        browser.close()

    if console_errors:
        raise AssertionError(
            "Browser console errors:\n"
            + "\n".join(console_errors)
            + "\nHTTP failures:\n"
            + "\n".join(failed_responses)
        )


if __name__ == "__main__":
    main()
