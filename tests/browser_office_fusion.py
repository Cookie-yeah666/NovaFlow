from __future__ import annotations

from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".test-artifacts" / "office-browser"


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
            page.locator("#login-student-id").fill("2025001001")
            if page.locator("#login-display-name").count():
                page.locator("#login-display-name").fill("陈明")
            page.locator("#login-password").fill("NovaFlow2026!")
            if page.locator("#login-password-confirm").count():
                page.locator("#login-password-confirm").fill("NovaFlow2026!")
            page.locator('#page-overlay button[type="submit"]').click()
            expect(login_overlay).to_be_hidden()
        page.wait_for_timeout(1500)
        expect(page.locator('[data-workspace-mode="office"]')).to_be_visible()
        page.locator('[data-workspace-mode="office"]').click()
        expect(page.locator(".office-hero h1")).to_contain_text("办得清楚")
        page.screenshot(path=str(ARTIFACTS / "office-home.png"), full_page=True)

        page.locator('.office-action-grid button[data-office-section="card"]').click()
        expect(page.locator("h2", has_text="校园卡补办")).to_be_visible()
        page.locator('input[name="student_id"]').fill("2025001001")
        page.locator('select[name="campus"]').select_option("独墅湖")
        page.locator('form[data-workflow-type="card_reissue"] button[type="submit"]').click()
        page.wait_for_timeout(500)
        result_card = page.locator(".office-result-card").filter(has_text="校园卡补办")
        if "待确认" in result_card.inner_text():
            page.locator('[data-office-confirm-action="confirm"]').click()
        expect(result_card).to_contain_text("已完成")
        expect(result_card).to_contain_text("CARD")
        page.screenshot(path=str(ARTIFACTS / "office-card-completed.png"), full_page=True)

        page.locator('.office-nav [data-office-section="workorders"]').click()
        expect(page.locator(".office-table")).to_contain_text("校园卡补办")
        expect(page.locator(".office-table")).to_contain_text("已完成")

        page.locator('.office-nav [data-office-section="chat"]').click()
        page.locator("#office-chat-input").fill("奖学金申请需要什么材料")
        page.locator("#office-chat-input").press("Enter")
        expect(page.locator(".office-message").last).to_contain_text("申请材料")
        page.screenshot(path=str(ARTIFACTS / "office-chat.png"), full_page=True)

        page.reload(wait_until="networkidle")
        expect(page.locator("#office-nav")).to_be_visible()
        expect(page.locator(".office-chat-layout")).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="networkidle")
        expect(page.locator(".office-shell")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        page.screenshot(path=str(ARTIFACTS / "office-mobile.png"), full_page=True)

        page.locator("#mobile-menu").click()
        page.locator('[data-workspace-mode="study"]').click()
        expect(page.locator("#learning-nav")).to_be_visible()
        expect(page.locator("#view-root")).to_contain_text("今天")
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.reload(wait_until="networkidle")
        expect(page.locator("#learning-nav")).to_be_visible()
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
