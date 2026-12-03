from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for_server(url: str) -> None:
    for _ in range(80):
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"server did not start: {url}")


def run() -> None:
    port = free_port()
    env = os.environ.copy()
    env.update(
        {
            "STUDYFORGE_DATA_DIR": tempfile.mkdtemp(prefix="studyforge-flag-off-"),
            "STUDYFORGE_INTERNSHIP_HUB_ENABLED": "false",
            "STUDYFORGE_JUDGE_DEMO_SEED_ENABLED": "false",
            "STUDYFORGE_AUTH_ENABLED": "false",
            "PYTHONPATH": str(ROOT),
        }
    )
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
            "--log-level",
            "warning",
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_for_server(f"http://127.0.0.1:{port}/api/v1/health")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                executable_path=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            )
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            page.goto(
                f"http://127.0.0.1:{port}/app#/internships",
                wait_until="networkidle",
            )

            expect(page.locator(".internship-hub")).to_have_count(0)
            assert page.evaluate("location.hash") == "#/today"
            browser.close()

        try:
            urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/v1/internships/categories",
                timeout=3,
            )
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("disabled internship API must not be exposed")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    run()
