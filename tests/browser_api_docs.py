from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _wait_for_port(port: int, timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=.25):
                return
        except OSError:
            time.sleep(.1)
    raise RuntimeError(f"API docs server did not start on {port}")


def main() -> None:
    evidence = Path(os.environ["API_DOCS_VISUAL_ROOT"])
    evidence.mkdir(parents=True, exist_ok=True)
    from app.main import create_app

    port = 8134
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    )
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    _wait_for_port(port)
    report: dict[str, object] = {
        "viewports": {},
        "console_errors": [],
        "page_errors": [],
        "http_errors": [],
    }

    try:
        with sync_playwright() as playwright:
            executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE", "")
            if not executable:
                candidates = sorted(
                    Path.home().glob(
                        "AppData/Local/ms-playwright/chromium_headless_shell-*"
                        "/chrome-headless-shell-win64/chrome-headless-shell.exe"
                    )
                )
                if candidates:
                    executable = str(candidates[-1])
            browser = playwright.chromium.launch(
                headless=True,
                **({"executable_path": executable} if executable else {}),
            )

            for width, height, name in (
                (1440, 1000, "desktop"),
                (390, 844, "mobile"),
            ):
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()
                page.on(
                    "console",
                    lambda message: report["console_errors"].append(message.text)
                    if message.type == "error"
                    else None,
                )
                page.on(
                    "pageerror",
                    lambda error: report["page_errors"].append(str(error)),
                )
                page.on(
                    "response",
                    lambda response: report["http_errors"].append(
                        {"status": response.status, "url": response.url}
                    )
                    if response.status >= 400
                    else None,
                )
                page.goto(
                    f"http://127.0.0.1:{port}/docs",
                    wait_until="networkidle",
                )
                page.wait_for_selector(".swagger-ui .opblock", timeout=20_000)
                page.wait_for_timeout(800)
                assert page.title() == "API 文档 · NovaFlow"
                assert page.locator(".api-docs-hero h1").is_visible()
                assert (
                    page.locator(".api-docs-hero h1").inner_text()
                    == "NovaFlow Developer API"
                )
                button_widths = page.locator(".api-docs-hero-actions a").evaluate_all(
                    "(nodes) => nodes.map((node) => node.getBoundingClientRect().width)"
                )
                assert len(button_widths) == 2
                assert abs(button_widths[0] - button_widths[1]) <= 1
                assert page.locator("[data-api-tag]").count() >= 8
                assert int(page.locator("[data-operation-count]").inner_text()) > 100
                assert page.locator(".opblock-tag").count() >= 1
                assert page.locator(".opblock").count() >= 1
                assert page.evaluate("typeof window.StudyForgeApiDocs === 'object'")
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth - window.innerWidth"
                )
                assert overflow <= 1, (name, overflow)
                page.screenshot(
                    path=str(evidence / f"{name}-api-docs-hero.png"),
                    full_page=False,
                )

                page.locator("[data-health-toggle]").click()
                page.wait_for_timeout(250)
                assert page.locator("[data-health-panel]").is_visible()
                assert page.locator("[data-health-result]").inner_text() == "正常"
                assert page.locator("[data-health-version]").inner_text() == "0.1.0"
                page.locator("[data-health-close]").click()
                assert not page.locator("[data-health-panel]").is_visible()

                if width == 1440:
                    page.locator("[data-api-tag]").nth(1).click()
                    page.wait_for_timeout(700)
                    page.locator(".opblock-summary").first.click()
                    page.wait_for_timeout(500)
                    assert page.get_by_text("在线调试", exact=True).first.is_visible()
                    page.locator(".opblock-summary").first.click()
                    page.wait_for_timeout(300)
                    page.screenshot(
                        path=str(evidence / "desktop-endpoint-open.png"),
                        full_page=False,
                    )
                    search = page.locator(".operation-filter-input")
                    search.fill("health")
                    page.wait_for_timeout(500)
                    visible_paths = page.locator(".opblock-summary-path:visible").all_inner_texts()
                    assert visible_paths
                    assert all("health" in path for path in visible_paths), visible_paths
                    page.fill(".operation-filter-input", "")
                else:
                    page.locator("#api-reference").scroll_into_view_if_needed()
                    page.wait_for_timeout(500)
                    page.screenshot(
                        path=str(evidence / "mobile-api-reference.png"),
                        full_page=False,
                    )

                report["viewports"][name] = {
                    "overflow": overflow,
                    "tags": page.locator(".opblock-tag").count(),
                    "operations_visible": page.locator(".opblock").count(),
                }
                context.close()

            for width, height, name in (
                (1440, 1000, "guide-desktop"),
                (390, 844, "guide-mobile"),
            ):
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()
                page.on(
                    "console",
                    lambda message: report["console_errors"].append(message.text)
                    if message.type == "error"
                    else None,
                )
                page.on(
                    "pageerror",
                    lambda error: report["page_errors"].append(str(error)),
                )
                page.on(
                    "response",
                    lambda response: report["http_errors"].append(
                        {"status": response.status, "url": response.url}
                    )
                    if response.status >= 400
                    else None,
                )
                page.goto(
                    f"http://127.0.0.1:{port}/guide",
                    wait_until="networkidle",
                )
                assert "Developer API" in page.title()
                assert "NovaFlow Developer API" in page.locator(".guide-hero h1").inner_text()
                assert page.locator(".guide-content > section").count() >= 8
                assert "使用前需要准备什么" in page.locator(".guide-content").inner_text()
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth - window.innerWidth"
                )
                assert overflow <= 1, (name, overflow)
                page.screenshot(
                    path=str(evidence / f"{name}-guide.png"),
                    full_page=False,
                )
                report["viewports"][name] = {"overflow": overflow}
                context.close()
            browser.close()
    finally:
        server.should_exit = True
        server_thread.join(timeout=10)

    (evidence / "api-docs-visual-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
