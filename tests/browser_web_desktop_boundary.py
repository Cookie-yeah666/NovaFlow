from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def main() -> None:
    port = _free_port()
    data_dir = ARTIFACTS / "browser-cloud-boundary-data"
    env = {
        **os.environ,
        "STUDYFORGE_RUNTIME_ROLE": "cloud",
        "STUDYFORGE_DATA_DIR": str(data_dir),
        "PYTHONUTF8": "1",
    }
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    errors: list[str] = []
    try:
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/v1/health",
                    timeout=1,
                ) as response:
                    if response.status == 200:
                        break
            except Exception:
                time.sleep(0.2)
        else:
            raise RuntimeError("cloud server did not start")

        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
            except Exception:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "console",
                lambda message: errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.goto(f"http://127.0.0.1:{port}/app", wait_until="networkidle")
            if page.locator("#login-form").count():
                with page.expect_navigation(wait_until="networkidle"):
                    page.locator("#login-form button[type=submit]").click()
            expect(page.locator("body")).to_have_attribute("data-runtime-role", "cloud")
            for label in [
                "AI 对话",
                "计划日历",
                "资料知识库",
                "练习与错题",
                "文献研究",
                "实验数据与科研工作台",
                "成长档案",
            ]:
                expect(page.locator(".main-nav")).to_contain_text(label)

            page.locator('[data-view="ai-chat"]').click()
            expect(page.locator(".ai-view-mode-bar")).to_be_visible()
            expect(page.locator(".ai-cloud-workspace-notice")).to_contain_text(
                "2 核"
            )
            expect(page.locator(".agent-workspace-shell")).to_have_count(0)

            page.locator("#desktop-download-button").click()
            expect(page.locator(".desktop-download-dialog")).to_be_visible()
            expect(page.locator(".desktop-download-dialog")).to_contain_text(
                "Desktop 安装包尚未发布"
            )
            page.screenshot(
                path=str(ARTIFACTS / "browser-cloud-desktop-download.png"),
                full_page=False,
                animations="disabled",
            )
            page.locator(".desktop-download-close").click()

            page.locator('[data-view="data"]').click()
            expect(page.locator(".desktop-science-demo")).to_be_visible()
            expect(page.locator(".desktop-science-demo")).to_contain_text(
                "科研计算在 Desktop 中执行"
            )

            page.set_viewport_size({"width": 1024, "height": 768})
            page.reload(wait_until="networkidle")
            expect(page.locator("body")).to_have_attribute("data-runtime-role", "cloud")
            expect(page.locator(".main-nav")).to_be_visible()
            assert not errors, errors
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=10)
    print("web desktop boundary browser smoke passed")


if __name__ == "__main__":
    main()
