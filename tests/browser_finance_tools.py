from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".test-artifacts" / "finance-tools"
BASE_URL = os.environ.get("FINANCE_BROWSER_BASE_URL", "http://127.0.0.1:8101")


def _login(page) -> None:
    overlay = page.locator("#page-overlay.login-overlay")
    if overlay.count() and overlay.is_visible():
        page.locator("#login-student-id").fill("admin123")
        page.locator("#login-password").fill("88888888")
        page.locator('#page-overlay button[type="submit"]').click()
        expect(overlay).to_be_hidden()


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: errors.append(message.text)
            if message.type == "error"
            else None,
        )
        page.goto(f"{BASE_URL}/app", wait_until="networkidle")
        _login(page)
        page.locator('[data-workspace-mode="life"]').click()
        page.locator('[data-life-group="record"] summary').click()
        page.locator('#life-nav [data-life-section="finance"]').click()
        expect(page.locator("#finance-root")).to_be_visible()
        expect(page.locator(".finance-summary-grid")).to_be_visible()

        page.locator('.finance-tabs [data-finance-view="automation"]').click()
        expect(page.locator('form[data-finance-form="rule"]')).to_be_visible()
        expect(page.locator('form[data-finance-form="schedule"]')).to_be_visible()
        page.locator('form[data-finance-form="rule"] input[name="name"]').fill("浏览器咖啡规则")
        page.locator('form[data-finance-form="rule"] input[name="payee_contains"]').fill("咖啡")
        page.locator('form[data-finance-form="rule"] button[type="submit"]').click()
        expect(page.locator(".finance-automation-list").first).to_contain_text("浏览器咖啡规则")

        page.locator('.finance-tabs [data-finance-view="reports"]').click()
        expect(page.locator(".finance-summary-grid")).to_contain_text("净值")
        page.locator('form[data-finance-form="report"] input[name="name"]').fill("浏览器月报")
        page.locator('form[data-finance-form="report"] button[type="submit"]').click()
        expect(page.locator(".finance-automation-list").last).to_contain_text("浏览器月报")

        page.locator('.finance-tabs [data-finance-view="tools"]').click()
        expect(page.locator('form[data-finance-form="import"]')).to_be_visible()
        expect(page.locator(".finance-bank-grid")).to_contain_text("GoCardless")
        page.screenshot(path=str(ARTIFACTS / "finance-tools.png"), full_page=True)
        browser.close()
    if errors:
        raise AssertionError("Browser errors:\n" + "\n".join(errors))


if __name__ == "__main__":
    main()
