from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".test-artifacts" / "finance"
BASE_URL = os.environ.get("FINANCE_BROWSER_BASE_URL", "http://127.0.0.1:8101")


def _login(page) -> None:
    overlay = page.locator("#page-overlay.login-overlay")
    if overlay.count() and overlay.is_visible():
        page.locator("#login-student-id").fill("admin123")
        page.locator("#login-password").fill("88888888")
        if page.locator("#login-password-confirm").count():
            page.locator("#login-password-confirm").fill("88888888")
        page.locator('#page-overlay button[type="submit"]').click()
        expect(overlay).to_be_hidden()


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
        page.goto(f"{BASE_URL}/app", wait_until="networkidle")
        _login(page)
        page.locator('[data-workspace-mode="life"]').click()
        page.locator('[data-life-group="record"] summary').click()
        page.locator('#life-nav [data-life-section="finance"]').click()

        expect(page.locator("#finance-root")).to_be_visible()
        expect(page.locator("#finance-root")).to_contain_text("记账")
        expect(page.locator(".finance-summary-grid")).to_contain_text("本月收入")
        for label in ("概览", "预算", "账户", "交易", "自动化", "报表", "工具"):
            expect(page.locator(".finance-tabs")).to_contain_text(label)

        page.screenshot(path=str(ARTIFACTS / "finance-overview.png"), full_page=True)
        page.locator('.finance-tabs [data-finance-view="budget"]').click()
        expect(page.locator(".finance-budget-table")).to_be_visible()
        page.locator('form[data-finance-form="category-group"] input[name="name"]').fill("浏览器日常")
        page.locator('form[data-finance-form="category-group"] button[type="submit"]').click()
        expect(page.locator('form[data-finance-form="category"] select[name="group_id"]')).to_contain_text("浏览器日常")
        page.locator('form[data-finance-form="category"] select[name="group_id"]').select_option(label="浏览器日常")
        page.locator('form[data-finance-form="category"] input[name="name"]').fill("浏览器餐饮")
        page.locator('form[data-finance-form="category"] button[type="submit"]').click()
        budget_input = page.locator('.finance-budget-row').filter(has_text="浏览器餐饮").locator('input[name="amount"]')
        expect(budget_input).to_be_visible()
        budget_input.fill("500.00")
        budget_input.press("Enter")
        expect(page.locator('.finance-budget-row').filter(has_text="浏览器餐饮").locator('input[name="amount"]')).to_have_value("500.00")
        page.screenshot(path=str(ARTIFACTS / "finance-budget.png"), full_page=True)
        page.locator('.finance-tabs [data-finance-view="accounts"]').click()
        expect(page.locator(".finance-account-grid")).to_be_visible()
        page.locator('form[data-finance-form="account"] input[name="name"]').fill("浏览器现金")
        page.locator('form[data-finance-form="account"] button[type="submit"]').click()
        expect(page.locator(".finance-account-grid")).to_contain_text("浏览器现金")
        page.locator('.finance-tabs [data-finance-view="transactions"]').click()
        expect(page.locator('form[data-finance-form="transaction"]')).to_be_visible()
        page.locator('form[data-finance-form="transaction"] input[name="amount"]').fill("-28.50")
        page.locator('form[data-finance-form="transaction"] select[name="account_id"]').select_option(label="浏览器现金")
        page.locator('form[data-finance-form="transaction"] select[name="category_id"]').select_option(label="浏览器餐饮")
        page.locator('form[data-finance-form="transaction"] input[name="note"]').fill("浏览器验收午餐")
        page.locator('form[data-finance-form="transaction"] button[type="submit"]').click()
        expect(page.locator(".finance-transaction-list")).to_contain_text("浏览器验收午餐")
        page.locator('.finance-tabs [data-finance-view="reports"]').click()
        expect(page.locator(".finance-summary-grid")).to_contain_text("本月支出")

        page.set_viewport_size({"width": 390, "height": 844})
        page.locator('.finance-tabs [data-finance-view="overview"]').click()
        expect(page.locator("#finance-root")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        page.screenshot(path=str(ARTIFACTS / "finance-mobile.png"), full_page=True)
        browser.close()

    if console_errors or failed_responses:
        raise AssertionError(
            "Browser errors:\n"
            + "\n".join(console_errors + failed_responses)
        )


if __name__ == "__main__":
    main()
