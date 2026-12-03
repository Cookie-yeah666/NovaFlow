from __future__ import annotations

import os
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _wait_for_port(port: int, timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"app test server did not start on {port}")


def main() -> None:
    evidence = Path(os.environ["APP_REFINEMENT_ROOT"])
    evidence.mkdir(parents=True, exist_ok=True)
    from app.main import create_app

    port = 8134
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_for_port(port)

    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
            except Exception:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors: list[str] = []
            failed_responses: list[str] = []
            page.on(
                "console",
                lambda message: errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "response",
                lambda response: failed_responses.append(
                    f"{response.status} {response.url}"
                )
                if response.status >= 400
                else None,
            )
            page.goto(f"http://127.0.0.1:{port}/app", wait_until="networkidle")
            expect(page.locator("#login-form")).to_be_visible()
            login = page.evaluate(
                """
                async () => {
                  const response = await fetch('/api/v1/experience/login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                      student_id: '2527405091',
                      password: '740591'
                    })
                  });
                  return { status: response.status, body: await response.text() };
                }
                """
            )
            assert login["status"] == 200, login
            page.reload(wait_until="networkidle")
            expect(page.locator("#login-form")).to_have_count(0, timeout=15_000)

            expect(page.locator('.nav-item[data-view="data"]')).to_be_visible()
            expect(page.locator("#runtime-mode-chip")).to_be_hidden()

            page.locator('.nav-item[data-view="knowledge"]').click()
            expect(page.locator('[data-knowledge-mode="reader"]')).to_be_visible()
            expect(page.locator('[data-knowledge-mode="chat"]')).to_be_visible()
            page.locator('[data-knowledge-mode="chat"]').click()
            expect(page.locator('.knowledge-layout')).to_be_visible(
                timeout=15_000
            )
            page.locator('[data-knowledge-mode="reader"]').click()
            expect(page.locator("[data-load-sample]").first).to_be_visible(
                timeout=15_000
            )
            page.locator("[data-load-sample]").first.click()
            expect(page.locator("[data-toggle-immersive]")).to_be_visible(
                timeout=20_000
            )
            page.locator("[data-toggle-immersive]").click()
            expect(page.locator("body")).to_have_class(
                __import__("re").compile("is-immersive-open")
            )
            assert page.locator(".sidebar").evaluate(
                "(element) => getComputedStyle(element).visibility === 'hidden'"
            )
            assert page.locator(".reader-library").evaluate(
                "(element) => getComputedStyle(element).display === 'none'"
            )
            immersive = page.locator(".reader-layout.is-immersive").bounding_box()
            assert immersive
            assert immersive["x"] <= 15
            assert immersive["width"] >= 1440 - 30
            immersive_layout = page.evaluate(
                """
                () => {
                  const layout = document.querySelector('.reader-layout.is-immersive');
                  const paper = layout.querySelector('.reader-paper').getBoundingClientRect();
                  const annotations = layout.querySelector('.annotation-panel').getBoundingClientRect();
                  return {
                    columns: getComputedStyle(layout).gridTemplateColumns,
                    paper: { x: paper.x, y: paper.y, width: paper.width, height: paper.height },
                    annotations: {
                      x: annotations.x,
                      y: annotations.y,
                      width: annotations.width,
                      height: annotations.height
                    }
                  };
                }
                """
            )
            print(immersive_layout)
            assert immersive_layout["paper"]["x"] < immersive_layout["annotations"]["x"]
            assert abs(immersive_layout["paper"]["y"] - immersive_layout["annotations"]["y"]) < 2
            assert page.evaluate(
                "document.documentElement.scrollWidth - window.innerWidth"
            ) <= 1
            page.screenshot(
                path=str(evidence / "immersive-reader.png"),
                full_page=False,
            )
            page.locator(".immersive-exit").click()
            page.locator('.nav-item[data-view="literature"]').click()
            expect(page.locator("[data-literature-root]")).to_be_visible(
                timeout=15_000
            )
            model_buttons = page.locator("[data-open-model-settings]:visible")
            if model_buttons.count():
                model_buttons.first.click()
                expect(page.locator(".model-settings-workbench")).to_be_visible(
                    timeout=15_000
                )
            print(failed_responses)
            unexpected_responses = [
                response
                for response in failed_responses
                if "/api/v1/auth/capabilities" not in response
            ]
            assert unexpected_responses == [], unexpected_responses
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    main()
