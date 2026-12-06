from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".test-artifacts" / "watch-product"
BASE_URL = os.environ.get("STUDYFORGE_BROWSER_BASE", "http://127.0.0.1:8102")


def login_if_needed(page) -> None:
    overlay = page.locator("#page-overlay.login-overlay")
    if not overlay.count() or not overlay.is_visible():
        return
    page.locator("#login-student-id").fill("admin123")
    if page.locator("#login-display-name").count():
        page.locator("#login-display-name").fill("NovaFlow Demo")
    page.locator("#login-password").fill("88888888")
    if page.locator("#login-password-confirm").count():
        page.locator("#login-password-confirm").fill("88888888")
    page.locator('#page-overlay button[type="submit"]').click()
    expect(overlay).to_be_hidden()


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    unexpected_failures: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.add_init_script(
            "navigator.serviceWorker?.getRegistrations().then("
            "(items) => Promise.all(items.map((item) => item.unregister())))"
        )
        page.route(
            "**/api/v1/life/watch/recommendations**",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=(
                    '{"source":"douban","items":['
                    '{"id":"product-1","title":"原生追剧验收示例",'
                    '"cover":"/static/favicon.svg","rating":"9.1","is_tv":true}]}'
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
        page.on("pageerror", lambda error: console_errors.append(str(error)))
        page.on(
            "response",
            lambda response: unexpected_failures.append(
                f"{response.status} {response.request.method} {response.url}"
            )
            if response.status >= 400
            else None,
        )

        manifest = page.request.get(f"{BASE_URL}/static/watch-manifest.webmanifest")
        worker = page.request.get(f"{BASE_URL}/watch-sw.js")
        assert manifest.ok and manifest.json()["short_name"] == "追剧"
        assert worker.ok and "addEventListener('fetch'" in worker.text()

        page.goto(f"{BASE_URL}/app", wait_until="networkidle")
        login_if_needed(page)
        page.goto(f"{BASE_URL}/app#/life?section=shows", wait_until="networkidle")

        shell = page.locator("[data-watch-shell]")
        expect(shell).to_be_visible(timeout=20000)
        expect(page.locator("[data-watch-recommend]").first).to_be_visible(
            timeout=20000
        )
        poster = page.locator("[data-watch-recommend] img").first
        page.wait_for_function(
            "(image) => image.complete && image.naturalWidth > 0",
            arg=poster.element_handle(),
            timeout=20000,
        )

        page.locator("button[data-watch-theme]").click()
        expect(shell).to_have_attribute("data-watch-theme", "dark")
        page.locator("[data-watch-about]").click()
        expect(page.locator('[data-watch-close="about"]')).to_be_visible()
        page.locator('[data-watch-close="about"]').click()

        page.locator("[data-watch-sources]").first.click()
        expect(page.locator("[data-watch-source-form]")).to_be_visible()
        expect(page.locator("[data-watch-image-mode]")).to_be_visible()
        page.locator('[data-watch-close="sources"]').click()
        page.screenshot(path=str(ARTIFACTS / "watch-product-desktop.png"), full_page=True)

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="networkidle")
        expect(shell).to_be_visible(timeout=20000)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        page.screenshot(path=str(ARTIFACTS / "watch-product-mobile.png"), full_page=True)
        browser.close()

    if console_errors:
        raise AssertionError("Console errors:\n" + "\n".join(console_errors))
    if unexpected_failures:
        raise AssertionError("HTTP failures:\n" + "\n".join(unexpected_failures))


if __name__ == "__main__":
    main()
