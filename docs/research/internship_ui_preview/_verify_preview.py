from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parent
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 1080}, device_scale_factor=1)
    errors = []
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.goto("http://127.0.0.1:8765/", wait_until="networkidle")

    assert "实习招聘前端方向对比" in page.title()
    assert page.locator('[data-scheme-panel="a"]').is_visible()
    assert page.locator('[data-job-list="a"] .a-job').count() == 6
    page.screenshot(path=ARTIFACTS / "scheme-a.png", full_page=True)

    page.locator('[data-scheme-target="b"]').click()
    assert page.locator('[data-scheme-panel="b"]').is_visible()
    assert page.locator('[data-job-list="b"] .b-job').count() == 6
    page.screenshot(path=ARTIFACTS / "scheme-b.png", full_page=True)

    page.locator('[data-scheme-target="c"]').click()
    assert page.locator('[data-scheme-panel="c"]').is_visible()
    assert page.locator('[data-job-list="c"] .c-job').count() == 6
    page.screenshot(path=ARTIFACTS / "scheme-c.png", full_page=True)

    image_widths = page.locator(".evidence-card img").evaluate_all(
        "images => images.map(image => image.naturalWidth)"
    )
    assert all(width > 0 for width in image_widths), image_widths

    page.goto("http://127.0.0.1:8765/collectors.html", wait_until="networkidle")
    assert page.locator(".collector-table tbody tr").count() == 17
    page.screenshot(path=ARTIFACTS / "collectors.png", full_page=True)

    mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
    mobile.goto("http://127.0.0.1:8765/?scheme=c", wait_until="networkidle")
    assert not mobile.locator(".c-sidebar").is_visible()
    assert mobile.locator('[data-job-list="c"] .c-job').count() > 0
    mobile.screenshot(path=ARTIFACTS / "mobile-c.png", full_page=True)

    browser.close()

if errors:
    raise AssertionError(f"Console errors: {errors}")

print("preview-ok schemes=3 collectors=17 mobile=ok")
