from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".test-artifacts" / "life-workspace"
BASE_URL = os.environ.get("STUDYFORGE_BROWSER_BASE", "http://127.0.0.1:8101")
TEST_PASSWORD = "88888888"


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    failed_responses: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.route(
            "**/api/v1/life/watch/recommendations?**",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=(
                    '{"source":"douban","items":['
                    '{"id":"demo-1","title":"本地推荐示例",'
                    '"cover":"/static/favicon.svg","rating":"8.8",'
                    '"is_tv":true}]}'
                ),
            ),
        )
        page.on(
            "console",
            lambda message: console_errors.append(
                f"{message.text} @ {message.location.get('url', '')}"
            )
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

        page.goto(f"{BASE_URL}/app", wait_until="networkidle")
        page.wait_for_timeout(800)
        login_overlay = page.locator("#page-overlay.login-overlay")
        if login_overlay.count() and login_overlay.is_visible():
            page.locator("#login-student-id").fill("admin123")
            if page.locator("#login-display-name").count():
                page.locator("#login-display-name").fill("NovaFlow Demo")
            page.locator("#login-password").fill(TEST_PASSWORD)
            if page.locator("#login-password-confirm").count():
                page.locator("#login-password-confirm").fill(TEST_PASSWORD)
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
        expect(page.locator(".life-hero")).to_contain_text("今天，从一件小事开始")
        utility_box = page.locator(".sidebar-utility-nav").bounding_box()
        assert utility_box is not None and utility_box["y"] > 700
        for label in ("日记与心情", "习惯", "运动", "记账"):
            expect(page.locator(".life-home-actions")).to_contain_text(label)
        for label in ("记录", "回顾", "发现"):
            expect(page.locator("#life-nav")).to_contain_text(label)
        page.locator('[data-life-group="record"] summary').click()
        page.screenshot(path=str(ARTIFACTS / "life-home.png"), full_page=True)

        page.locator('#life-nav [data-life-section="habits"]').click()
        expect(page.locator(".habit-workspace")).to_be_visible()
        page.screenshot(path=str(ARTIFACTS / "life-habits.png"), full_page=True)

        page.locator('#life-nav [data-life-section="fitness"]').click()
        page.locator('form[data-life-form="fitness"] input[name="activity"]').fill("跑步")
        page.locator('form[data-life-form="fitness"] input[name="minutes"]').fill("30")
        page.locator('form[data-life-form="fitness"] button[type="submit"]').click()
        expect(page.locator(".life-record-list")).to_contain_text("跑步")
        expect(page.locator(".life-dashboard-stats")).to_contain_text("30")

        page.locator('#life-nav [data-life-section="finance"]').click()
        expect(page.locator("#finance-root")).to_be_visible()
        expect(page.locator(".finance-summary-grid")).to_contain_text("本月收入")
        page.locator('.finance-tabs [data-finance-view="transactions"]').click()
        page.locator('form[data-finance-form="transaction"] input[name="amount"]').fill("-28.50")
        page.locator('form[data-finance-form="transaction"] input[name="note"]').fill("生活工作台午餐")
        page.locator('form[data-finance-form="transaction"] button[type="submit"]').click()
        expect(page.locator(".finance-transaction-list")).to_contain_text("生活工作台午餐")

        page.locator('#life-nav [data-life-section="mood"][data-mood-view="timeline"]').click()
        page.locator('form[data-life-form="mood"] select[name="mood"]').select_option("4")
        page.locator('form[data-life-form="mood"] select[name="energy"]').select_option("4")
        page.locator('form[data-life-form="mood"] textarea[name="note"]').fill("今天完成了生活工作台")
        page.locator('form[data-life-form="mood"] button[type="submit"]').click()
        expect(page.locator(".life-mood-list")).to_contain_text("今天完成了生活工作台")
        page.locator('[data-life-action="mood-view"][data-view="calendar"]').click()
        expect(page.locator(".life-calendar-grid")).to_be_visible()
        page.locator('[data-life-action="mood-view"][data-view="search"]').click()
        page.locator('form[data-life-form="mood-search"] input[name="query"]').fill("生活工作台")
        page.locator('form[data-life-form="mood-search"] button[type="submit"]').click()
        expect(page.locator(".life-mood-list")).to_contain_text("今天完成了生活工作台")
        page.locator('[data-life-action="mood-view"][data-view="analysis"]').click()
        expect(page.locator(".life-trend-list")).to_be_visible()
        page.screenshot(path=str(ARTIFACTS / "life-mood.png"), full_page=True)

        page.locator('[data-life-group="discover"] summary').click()
        page.locator('#life-nav [data-life-section="shows"]').click()
        expect(page.locator("[data-watch-shell]")).to_be_visible()
        expect(page.locator("[data-watch-search]")).to_be_visible()
        expect(page.locator('[data-watch-tab="live"]')).to_contain_text("直播")
        expect(page.locator('[data-watch-tab="history"]')).to_contain_text("观看记录")
        watch_config = page.evaluate(
            "() => fetch('/api/v1/life/watch/status', {credentials: 'same-origin'}).then((r) => r.json())"
        )
        assert watch_config["version"] == "2.24.1", watch_config
        expect(page.locator("[data-watch-recommend]").first).to_be_visible()
        first_poster = page.locator("[data-watch-recommend] img").first
        expect(first_poster).to_be_visible()
        page.wait_for_function(
            """() => {
              const image = document.querySelector('[data-watch-recommend] img');
              return Boolean(image && image.complete && image.naturalWidth > 0);
            }""",
            timeout=20_000,
        )
        assert first_poster.evaluate("(image) => image.complete && image.naturalWidth > 0")
        page.locator("[data-watch-sources]").first.click()
        expect(page.locator("[data-watch-source-form]")).to_be_visible()
        expect(page.locator("[data-watch-source-form]")).to_contain_text("Apple CMS")
        page.locator('[data-watch-close="sources"]').click()
        page.screenshot(path=str(ARTIFACTS / "life-shows.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="networkidle")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        expect(page.locator("[data-watch-shell]")).to_be_visible()
        page.screenshot(path=str(ARTIFACTS / "life-shows-mobile.png"), full_page=True)
        page.set_viewport_size({"width": 1440, "height": 1000})

        page.locator('#life-nav [data-life-section="home"]').click()
        expect(page.locator(".life-dashboard-stats")).to_contain_text("分钟")
        expect(page.locator(".life-dashboard-stats")).to_contain_text("本月结余")
        expect(page.locator(".life-dashboard-stats")).to_contain_text("不错")

        page.locator('[data-life-group="discover"] summary').click()
        page.locator('#life-nav [data-life-section="trends"]').click()
        expect(page.locator(".life-source-strip")).to_be_visible(timeout=40000)
        page.screenshot(path=str(ARTIFACTS / "life-trends.png"), full_page=True)
        page.locator('#life-nav [data-life-section="news"]').click()
        expect(page.locator(".life-source-strip")).to_be_visible(timeout=40000)
        page.screenshot(path=str(ARTIFACTS / "life-news.png"), full_page=True)
        page.locator('[data-life-group="record"] summary').click()
        page.locator('#life-nav [data-life-section="finance"]').click()
        expect(page.locator("#finance-root")).to_contain_text("记账")
        expect(page.locator(".finance-summary-grid")).to_contain_text("本月收入")
        expect(page).to_have_url(f"{BASE_URL}/app#/life?section=finance")

        page.reload(wait_until="networkidle")
        expect(page.locator("#life-nav")).to_be_visible()
        expect(page.locator("#finance-root")).to_contain_text("记账")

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
