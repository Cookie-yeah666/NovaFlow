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

from app.auth.cloud_service import CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.verification import UnavailableVerificationSender
from app.config import get_settings
from app.deps import reset_container


class CapturingSender:
    is_configured = True

    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(self, **values: str) -> None:
        self.messages.append(values)


def seed_user(email: str, username: str, school_code: str) -> None:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    store = initialize_cloud_auth(settings)
    assert store is not None
    sender = CapturingSender()
    service = CloudAuthService(settings, store, sender)
    service.request_registration_code(channel="email", identifier=email)
    service.confirm_email_registration(
        email=email,
        code=sender.messages[-1]["code"],
        password="CorrectHorseBatteryStaple!",
        display_name=username.replace("_", " ").title(),
        username=username,
        school_code=school_code,
        student_id="2527405091",
        device_name="Playwright",
        platform="web",
    )


def seed_invite() -> str:
    settings = get_settings()
    store = initialize_cloud_auth(settings)
    assert store is not None
    service = CloudAuthService(
        settings,
        store,
        UnavailableVerificationSender(),
    )
    return service.issue_invite_codes(count=1, prefix="BROWSER")[0]["code"]


def main() -> None:
    evidence = Path(os.environ["BATCH4A_VISUAL_ROOT"])
    evidence.mkdir(parents=True, exist_ok=True)
    seed_user("browser-a@example.com", "browser_a", "BROWSER-A")
    seed_user("browser-b@example.com", "browser_b", "BROWSER-B")
    invite_code = seed_invite()
    report: dict[str, object] = {}
    reset_container()
    from app.main import create_app

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host="127.0.0.1",
            port=8129,
            log_level="warning",
        )
    )
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", 8129), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    else:
        raise RuntimeError("visual test server did not start")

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
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        console_errors: list[str] = []
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error"
            else None,
        )
        page.goto("http://127.0.0.1:8129/", wait_until="networkidle")
        page.wait_for_timeout(1100)
        page.evaluate(
            """
            async () => {
              document.documentElement.style.scrollBehavior = 'auto';
              const step = Math.max(420, window.innerHeight * .72);
              for (let y = 0; y <= document.documentElement.scrollHeight; y += step) {
                window.scrollTo(0, y);
                await new Promise((resolve) => setTimeout(resolve, 80));
              }
              window.scrollTo(0, 0);
              await new Promise((resolve) => setTimeout(resolve, 400));
            }
            """
        )
        page.screenshot(path=str(evidence / "portal-desktop.png"), full_page=True)
        page.locator("#capabilities").scroll_into_view_if_needed()
        page.wait_for_timeout(700)
        page.screenshot(path=str(evidence / "portal-capabilities.png"), full_page=False)
        page.locator("#web-desktop").scroll_into_view_if_needed()
        page.wait_for_timeout(700)
        page.screenshot(path=str(evidence / "portal-desktop-section.png"), full_page=False)

        portal_links = page.locator("a").evaluate_all(
            "(nodes) => nodes.map((node) => node.getAttribute('href')).filter(Boolean)"
        )
        report["portal_links"] = portal_links
        assert "/app" in portal_links
        assert "/download" in portal_links
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")

        page.goto("http://127.0.0.1:8129/login?next=%2Fapp", wait_until="networkidle")
        page.screenshot(path=str(evidence / "login-desktop.png"), full_page=True)
        page.locator("#login-identifier").fill("browser-a@example.com")
        page.locator("#login-password").fill("CorrectHorseBatteryStaple!")
        with page.expect_response(
            lambda response: response.url.endswith("/api/v1/auth/login/password")
        ) as login_response_info:
            page.locator("#cloud-login-form button[type=submit]").click()
        login_response = login_response_info.value
        try:
            page.wait_for_url("http://127.0.0.1:8129/app")
        except Exception:
            page.screenshot(
                path=str(evidence / "login-failed.png"),
                full_page=True,
            )
            raise AssertionError(
                f"login failed at {page.url}: "
                f"{page.locator('#auth-message').inner_text()} "
                f"status={login_response.status} "
                f"payload={login_response.request.post_data} "
                f"response={login_response.text()}"
            ) from None
        page.wait_for_selector("#view-root .view-page", timeout=20_000)
        page.wait_for_timeout(1000)
        page.screenshot(path=str(evidence / "app-authenticated.png"), full_page=False)

        created = page.evaluate(
            """
            async () => window.StudyForge.api('/api/v1/learning/tasks', {
              method: 'POST',
              body: {tasks: [{
                title: 'Browser A private task',
                detail: 'A only',
                duration_min: 25,
                priority: 'medium'
              }]}
            })
            """
        )
        assert created["items"][0]["title"] == "Browser A private task"
        page.reload(wait_until="networkidle")
        page.wait_for_selector("#view-root .view-page", timeout=20_000)
        report["refresh_restored_login"] = "/app" in page.url

        cookies = context.cookies("http://127.0.0.1:8129")
        retained = [
            cookie
            for cookie in cookies
            if cookie["name"] in {
                "studyforge_cloud_refresh",
                "studyforge_cloud_csrf",
            }
        ]
        context.clear_cookies()
        context.add_cookies(retained)
        refresh_requests = {"count": 0}
        page.on(
            "request",
            lambda request: refresh_requests.__setitem__(
                "count",
                refresh_requests["count"] + 1,
            )
            if request.url.endswith("/api/v1/auth/refresh")
            else None,
        )
        results = page.evaluate(
            """
            async () => Promise.all([
              window.StudyForgeAuth.request('/api/v1/learning/tasks'),
              window.StudyForgeAuth.request('/api/v1/learning/tasks')
            ])
            """
        )
        assert len(results) == 2
        assert refresh_requests["count"] == 1, refresh_requests
        report["single_flight_refresh_requests"] = refresh_requests["count"]

        page.goto(
            "http://127.0.0.1:8129/login?next=%2Fapp",
            wait_until="networkidle",
        )
        page.wait_for_url("http://127.0.0.1:8129/app")
        report["authenticated_login_page_redirect"] = page.url

        page.locator("#account-settings-button").click()
        page.locator("[data-logout-account]").first.click()
        page.wait_for_url("http://127.0.0.1:8129/")
        page.goto("http://127.0.0.1:8129/app", wait_until="networkidle")
        page.wait_for_url("**/login?next=**")
        report["logout_redirect"] = page.url

        page.locator("#login-identifier").fill("browser-b@example.com")
        page.locator("#login-password").fill("CorrectHorseBatteryStaple!")
        page.locator("#cloud-login-form button[type=submit]").click()
        page.wait_for_url("http://127.0.0.1:8129/app")
        page.wait_for_selector("#view-root .view-page", timeout=20_000)
        b_tasks = page.evaluate(
            """
            async () => (await window.StudyForge.api('/api/v1/learning/tasks')).items
            """
        )
        assert b_tasks == [], b_tasks
        report["second_user_task_count"] = len(b_tasks)

        page.evaluate("async () => window.StudyForgeAuth.logout()")
        page.goto("http://127.0.0.1:8129/register", wait_until="networkidle")
        page.wait_for_timeout(500)
        page.screenshot(path=str(evidence / "register-invite.png"), full_page=True)
        assert page.locator("#register-invite-code").is_enabled()
        assert page.locator("#cloud-register-form button[type=submit]").is_enabled()
        page.locator("#register-invite-code").fill(invite_code)
        page.locator("#register-email").fill("browser-invite@example.com")
        page.locator("#register-display-name").fill("邀请内测浏览器")
        page.locator("#register-username").fill("browser_invite")
        page.locator("#register-password").fill("CorrectHorseBatteryStaple!")
        page.locator("#register-password-confirm").fill("CorrectHorseBatteryStaple!")
        page.locator("#register-terms").check()
        page.locator("#cloud-register-form button[type=submit]").click()
        page.wait_for_url("http://127.0.0.1:8129/app")
        page.wait_for_selector("#view-root .view-page", timeout=20_000)
        report["invitation_registration"] = "success"

        page.goto("http://127.0.0.1:8129/download", wait_until="networkidle")
        page.screenshot(path=str(evidence / "download-center.png"), full_page=True)
        assert "尚未发布" in page.locator("#release-panel").inner_text()

        page.goto("http://127.0.0.1:8129/docs", wait_until="networkidle")
        assert page.locator("h1").inner_text()
        page.goto("http://127.0.0.1:8129/changelog", wait_until="networkidle")
        assert page.locator(".timeline article").count() >= 3

        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=1,
        )
        mobile_page = mobile.new_page()
        mobile_page.goto("http://127.0.0.1:8129/", wait_until="networkidle")
        mobile_page.wait_for_timeout(1100)
        mobile_page.evaluate(
            """
            async () => {
              document.documentElement.style.scrollBehavior = 'auto';
              const step = Math.max(360, window.innerHeight * .72);
              for (let y = 0; y <= document.documentElement.scrollHeight; y += step) {
                window.scrollTo(0, y);
                await new Promise((resolve) => setTimeout(resolve, 60));
              }
              window.scrollTo(0, 0);
              await new Promise((resolve) => setTimeout(resolve, 350));
            }
            """
        )
        mobile_page.screenshot(path=str(evidence / "portal-mobile.png"), full_page=True)
        assert mobile_page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth + 1"
        )
        mobile_page.locator(".nav-toggle").click()
        mobile_page.wait_for_timeout(300)
        assert mobile_page.locator("#mobile-menu").is_visible(), mobile_page.evaluate(
            "() => ({nav: document.querySelector('#site-nav').className, "
            "display: getComputedStyle(document.querySelector('#mobile-menu')).display, "
            "visibility: getComputedStyle(document.querySelector('#mobile-menu')).visibility, "
            "opacity: getComputedStyle(document.querySelector('#mobile-menu')).opacity})"
        )
        mobile_page.goto("http://127.0.0.1:8129/login", wait_until="networkidle")
        mobile_page.screenshot(path=str(evidence / "login-mobile.png"), full_page=True)
        assert mobile_page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth + 1"
        )
        mobile.close()

        reduced = browser.new_context(
            viewport={"width": 1280, "height": 800},
            reduced_motion="reduce",
        )
        reduced_page = reduced.new_page()
        reduced_page.goto("http://127.0.0.1:8129/", wait_until="networkidle")
        report["reduced_motion_stage_unrotated"] = reduced_page.evaluate(
            "getComputedStyle(document.querySelector('.stage-window')).transform === 'none'"
        )
        assert report["reduced_motion_stage_unrotated"] is True
        reduced.close()

        report["console_errors"] = console_errors
        browser.close()

    server.should_exit = True
    server_thread.join(timeout=10)

    report["screenshots"] = sorted(path.name for path in evidence.glob("*.png"))
    (evidence / "browser-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
