from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def wait_for(predicate, label: str, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"timed out waiting for {label}")


def taskkill_tree(pid: int) -> None:
    subprocess.run(
        ["taskkill", "/PID", str(pid), "/T"],
        check=False,
        capture_output=True,
    )
    time.sleep(3)
    if subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}"],
        check=False,
        capture_output=True,
        text=True,
    ).stdout.find(str(pid)) >= 0:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            check=False,
            capture_output=True,
        )


def scan_install_directory(path: Path) -> list[str]:
    blocked: list[str] = []
    for item in path.rglob("*"):
        if not item.is_file():
            continue
        name = item.name.casefold()
        if (
            name in {
                "master.json",
                "auth.db",
                "agent.db",
                "exams.db",
                "learning.db",
                "library.db",
                "literature.db",
                "sync.db",
            }
            or name.endswith((".db-wal", ".db-shm", ".sqlite", ".sqlite3"))
            or "studyforge_data" in {part.casefold() for part in item.parts}
        ):
            blocked.append(item.relative_to(path).as_posix())
    return blocked


def main() -> None:
    parser = argparse.ArgumentParser(description="Install and smoke test Desktop")
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()

    installer = args.installer.resolve()
    root = args.root.resolve()
    install_dir = root / "app"
    data_dir = root / "user-data"
    evidence = root / "evidence"
    if root.exists():
        raise SystemExit(f"refusing to reuse test root: {root}")
    evidence.mkdir(parents=True)

    installed = subprocess.run(
        [
            str(installer),
            "/S",
            f"/D={install_dir}",
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if installed.returncode != 0 or not install_dir.is_dir():
        raise SystemExit(f"installer failed: {installed.returncode}")

    blocked_files = scan_install_directory(install_dir)
    if blocked_files:
        raise SystemExit(f"installed files contain user data: {blocked_files}")

    executable = install_dir / "studyforge-desktop.exe"
    if not executable.is_file():
        raise SystemExit("installed Desktop executable is missing")

    account = "desktop-smoke-user"
    display_name = "桌面内测用户"
    password = "DesktopSmoke-2026!"
    report: dict[str, object] = {
        "installer": str(installer),
        "install_dir": str(install_dir),
        "data_dir": str(data_dir),
        "installed_forbidden_files": blocked_files,
        "account_setup": "NOT_TESTED",
        "login": "NOT_TESTED",
        "module_views": {},
        "console_errors": [],
        "http_errors": [],
    }

    def launch(port: int) -> tuple[subprocess.Popen, Path]:
        handshake = data_dir / "runtime" / "handshake.json"
        handshake.unlink(missing_ok=True)
        environment = os.environ.copy()
        environment["STUDYFORGE_DESKTOP_DATA_DIR"] = str(data_dir)
        environment["WEBVIEW2_USER_DATA_FOLDER"] = str(root / "webview-data")
        environment["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
            f"--remote-debugging-port={port}"
        )
        process = subprocess.Popen([str(executable)], env=environment)
        wait_for(handshake.is_file, "Desktop runtime handshake", timeout=45)
        return process, handshake

    process, _handshake = launch(9241)
    try:
        with sync_playwright() as playwright:
            for _ in range(30):
                try:
                    browser = playwright.chromium.connect_over_cdp(
                        "http://127.0.0.1:9241"
                    )
                    break
                except Exception:
                    time.sleep(0.5)
            else:
                raise RuntimeError("WebView2 CDP did not start")

            page = browser.contexts[0].pages[0]
            page.on(
                "console",
                lambda event: report["console_errors"].append(event.text)
                if event.type == "error"
                else None,
            )
            page.on(
                "pageerror",
                lambda error: report["console_errors"].append(str(error)),
            )
            page.on(
                "response",
                lambda response: report["http_errors"].append(
                    {"status": response.status, "url": response.url}
                )
                if response.status >= 400
                else None,
            )
            cdp = page.context.new_cdp_session(page)
            cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
            page.wait_for_timeout(5000)
            wait_for(
                lambda: page.locator("#login-form").count() == 1,
                "first-run setup gate",
            )
            assert page.locator("#login-form").count() == 1
            assert "创建本机学习账号" in page.locator("#login-form").inner_text()
            assert page.locator("#login-student-id").input_value() == ""
            assert page.locator("#login-password").input_value() == ""
            assert page.locator("#login-password-confirm").input_value() == ""
            page.screenshot(path=str(evidence / "first-run.png"))

            setup_result = page.evaluate(
                """
                async ({account, displayName, password}) => {
                  const token = window.__STUDYFORGE_RUNTIME_TOKEN__;
                  const response = await fetch('/api/v1/experience/setup', {
                    method: 'POST',
                    headers: {
                      'Content-Type': 'application/json',
                      'X-StudyForge-Runtime-Token': token,
                      'X-StudyForge-Runtime-Request': '1'
                    },
                    body: JSON.stringify({
                      student_id: account,
                      display_name: displayName,
                      password
                    })
                  });
                  return {status: response.status, body: await response.json()};
                }
                """,
                {
                    "account": account,
                    "displayName": display_name,
                    "password": password,
                },
            )
            assert setup_result["status"] == 200
            report["account_setup"] = "PASS"

            page.reload(wait_until="domcontentloaded")
            wait_for(
                lambda: page.evaluate(
                    "document.querySelector('#loading-state')?.hidden === true"
                ),
                "authenticated bootstrap",
            )
            assert page.locator("#login-form").count() == 0
            report["login"] = "PASS"

            api_results = page.evaluate(
                """
                async () => {
                  const api = window.StudyForge.api;
                  const task = await api('/api/v1/learning/tasks', {
                    method: 'POST',
                    body: {tasks: [{
                      title: '桌面候选版任务持久化',
                      detail: '隔离安装验收',
                      duration_min: 15
                    }]}
                  });
                  const course = await api('/api/v1/learning/courses', {
                    method: 'POST',
                    body: {
                      name: '候选版验收课程',
                      weekday: 1,
                      start_time: '09:00',
                      end_time: '09:45'
                    }
                  });
                  const library = await api('/api/v1/learning/libraries', {
                    method: 'POST',
                    body: {name: '候选版验收错题本', subject: '计算机基础'}
                  });
                  const encoded = btoa(unescape(encodeURIComponent(
                    '# 候选版资料\\n\\n这是隔离安装后的本地资料。'
                  )));
                  const document = await api('/api/v1/library/documents', {
                    method: 'POST',
                    body: {
                      filename: '候选版验收资料.md',
                      kind: 'course',
                      content_base64: encoded
                    }
                  });
                  const workspace = await api('/api/v1/agent/workspaces', {
                    method: 'POST',
                    body: {name: '候选版 Agent 验收', permission: 'approval'}
                  });
                  await api(`/api/v1/agent/workspaces/${workspace.id}/file`, {
                    method: 'PUT',
                    body: {path: 'smoke.txt', content: 'isolated-agent-file'}
                  });
                  const readBack = await api(
                    `/api/v1/agent/workspaces/${workspace.id}/file?path=smoke.txt`
                  );
                  const terminal = await api(
                    `/api/v1/agent/workspaces/${workspace.id}/terminal`,
                    {
                      method: 'POST',
                      body: {
                        command: 'python -V',
                        timeout_ms: 10000
                      }
                    }
                  );
                  const science = await api('/api/v1/science/projects', {
                    method: 'POST',
                    body: {
                      name: '候选版科研验收',
                      description: '隔离安装验收',
                      subject: '物理',
                      experiment_type: 'other'
                    }
                  });
                  const growth = await api('/api/v1/growth/dashboard?range=30');
                  return {
                    task: task.items[0].title,
                    course: course.name,
                    library: library.name,
                    document: document.filename,
                    workspace: workspace.name,
                    file: readBack.content,
                    terminal: {
                      success: terminal.success,
                      stdout: terminal.stdout.trim(),
                      mode: terminal.executionMode
                    },
                    science: science.name,
                    growth_ready: Boolean(growth)
                  };
                }
                """
            )
            report["core_services"] = api_results
            assert api_results["task"] == "桌面候选版任务持久化"
            assert api_results["file"] == "isolated-agent-file"
            assert api_results["terminal"]["success"] is True
            assert api_results["terminal"]["stdout"].strip().startswith("Python 3.12")

            upload_headers: dict[str, str] = {}
            upload_status: dict[str, int] = {}

            def capture_upload(request) -> None:
                if (
                    request.method == "POST"
                    and request.url.endswith("/api/v1/library/documents")
                ):
                    upload_headers.update(request.headers)

            def capture_upload_response(response) -> None:
                if (
                    response.request.method == "POST"
                    and response.url.endswith("/api/v1/library/documents")
                ):
                    upload_status["status"] = response.status
                    try:
                        upload_status["body"] = response.text()[:500]
                    except Exception:
                        pass

            page.on("request", capture_upload)
            page.on("response", capture_upload_response)
            page.locator('.nav-item[data-view="knowledge"]').click()
            wait_for(
                lambda: page.locator("#library-file").count() == 1,
                "knowledge import input",
            )
            page.wait_for_timeout(800)
            page.locator("#library-file").set_input_files(
                {
                    "name": "桌面进度上传验收.md",
                    "mimeType": "text/markdown",
                    "buffer": "# 桌面上传验收\n\nXHR 必须携带本地 Runtime 安全头。".encode(
                        "utf-8"
                    ),
                }
            )
            page.locator("#library-file").dispatch_event("change")
            wait_for(
                lambda: upload_status.get("status") is not None,
                "token-aware XHR document upload",
                timeout=30,
            )
            assert upload_status.get("status") == 200, upload_status
            assert upload_headers.get("x-studyforge-runtime-token")
            assert upload_headers.get("x-studyforge-runtime-request") == "1"
            report["xhr_upload_auth"] = "PASS"
            data_nav = page.locator('.nav-item[data-view="data"]')
            internship_nav = page.locator('.nav-item[data-view="internships"]')
            if data_nav.count() == 1 and data_nav.first.is_visible():
                data_nav.click()
                wait_for(
                    lambda: page.evaluate(
                        "document.querySelector('.science-workbench') !== null"
                    ),
                    "data workspace",
                )
                report["data_workspace_visible"] = "PASS"
            if internship_nav.count() == 1 and internship_nav.first.is_visible():
                internship_nav.click()
                wait_for(
                    lambda: page.evaluate(
                        "document.querySelector('.internship-hub') !== null"
                    ),
                    "internship workspace",
                )
                report["internship_workspace_visible"] = "PASS"

            for view in (
                "today",
                "ai-chat",
                "calendar",
                "knowledge",
                "practice",
                "literature",
                "career",
            ):
                nav = page.locator(f'.nav-item[data-view="{view}"]')
                if nav.count() != 1:
                    report["module_views"][view] = "NOT_TESTED"
                    continue
                nav.click()
                page.wait_for_timeout(800)
                report["module_views"][view] = "PASS"

            page.screenshot(path=str(evidence / "authenticated.png"))
            expected_http_errors = [
                item
                for item in report["http_errors"]
                if item["status"] == 404
                and item["url"].endswith("/api/v1/auth/capabilities")
            ]
            unexpected_http_errors = [
                item
                for item in report["http_errors"]
                if item not in expected_http_errors
            ]
            report["expected_http_errors"] = expected_http_errors
            report["unexpected_http_errors"] = unexpected_http_errors
            assert not unexpected_http_errors
            console_errors = [
                event
                for event in report["console_errors"]
                if not event.startswith("Failed to load resource:")
            ]
            report["console_errors"] = console_errors
            assert console_errors == []
            browser.close()
    finally:
        taskkill_tree(process.pid)

    # Reinstall over the same target to exercise an in-place upgrade.
    upgraded = subprocess.run(
        [str(installer), "/S", f"/D={install_dir}"],
        check=False,
        capture_output=True,
    )
    assert upgraded.returncode == 0
    process, _handshake = launch(9242)
    try:
        with sync_playwright() as playwright:
            for _ in range(30):
                try:
                    browser = playwright.chromium.connect_over_cdp(
                        "http://127.0.0.1:9242"
                    )
                    break
                except Exception:
                    time.sleep(0.5)
            else:
                raise RuntimeError("upgraded WebView2 CDP did not start")
            page = browser.contexts[0].pages[0]
            wait_for(
                lambda: page.evaluate("Boolean(window.StudyForge?.api)"),
                "upgraded app bootstrap",
            )
            login_status = page.evaluate(
                """
                async ({account, password}) => {
                  const token = window.__STUDYFORGE_RUNTIME_TOKEN__;
                  const response = await fetch('/api/v1/experience/login', {
                    method: 'POST',
                    headers: {
                      'Content-Type': 'application/json',
                      'X-StudyForge-Runtime-Token': token,
                      'X-StudyForge-Runtime-Request': '1'
                    },
                    body: JSON.stringify({student_id: account, password})
                  });
                  return response.status;
                }
                """,
                {"account": account, "password": password},
            )
            assert login_status == 200
            page.reload(wait_until="domcontentloaded")
            wait_for(
                lambda: page.evaluate("Boolean(window.StudyForge?.api)"),
                "upgraded authenticated bootstrap",
            )
            tasks = page.evaluate(
                "async () => (await window.StudyForge.api('/api/v1/learning/tasks')).items"
            )
            report["upgrade"] = "PASS"
            report["persisted_tasks"] = [item["title"] for item in tasks]
            assert any(
                item["title"] == "桌面候选版任务持久化" for item in tasks
            )
            browser.close()
    finally:
        taskkill_tree(process.pid)

    # Uninstall the program and verify user data remains outside the install root.
    uninstaller = install_dir / "uninstall.exe"
    uninstalled = subprocess.run(
        [str(uninstaller), "/S"],
        check=False,
        capture_output=True,
    )
    time.sleep(8)
    report["uninstall"] = "PASS" if uninstalled.returncode == 0 else "BLOCKED"
    report["data_preserved_after_uninstall"] = (data_dir / "learning.db").is_file()
    assert report["uninstall"] == "PASS"
    assert report["data_preserved_after_uninstall"] is True

    (evidence / "install-smoke.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
