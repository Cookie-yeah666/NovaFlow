"""Browser smoke check: a chosen folder receives a real write and undo."""

from __future__ import annotations

import os

from playwright.sync_api import expect, sync_playwright


def main() -> None:
    url = os.getenv("NOVAFLOW_TEST_URL", "http://127.0.0.1:8100/app")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH", "/usr/bin/chromium"),
            headless=True,
            args=["--no-sandbox"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url, wait_until="domcontentloaded")
        page.locator("#login-student-id").fill("admin123")
        page.locator("#login-password").fill("88888888")
        page.locator('#page-overlay button[type="submit"]').click()
        expect(page.locator("#page-overlay")).to_be_hidden()
        page.locator('#learning-nav [data-view="ai-chat"]').click()
        page.locator('[data-ai-mode="agent"]').first.click()
        expect(page.locator(".browser-agent-view")).to_be_visible()

        # OPFS is a real File System Access implementation. Only the picker is
        # substituted because headless Chromium cannot operate a native picker.
        page.evaluate("""async () => {
          const root = await navigator.storage.getDirectory();
          const folder = await root.getDirectoryHandle('agent-browser-check', {create: true});
          window.__testAgentFolder = folder;
          window.showDirectoryPicker = async () => ({
            name: 'agent-browser-check', kind: 'directory',
            queryPermission: async () => 'granted',
            requestPermission: async () => 'granted',
            getDirectoryHandle: (...args) => folder.getDirectoryHandle(...args),
            getFileHandle: (...args) => folder.getFileHandle(...args),
            removeEntry: (...args) => folder.removeEntry(...args),
            entries: () => folder.entries(),
          });
        }""")
        page.locator("[data-browser-agent-folder]").click()
        page.locator("#browser-agent-input").fill(
            "请在左面创建名为111.txt的文件，内容为“成功了！”"
        )
        page.locator("#browser-agent-form").evaluate(
            "(form) => form.requestSubmit()"
        )
        expect(page.locator(".browser-agent-pending")).to_contain_text("成功了！")
        page.locator("[data-browser-agent-apply]").click()
        expect(page.locator('[data-browser-agent-file="111.txt"]')).to_be_visible()
        actual = page.evaluate("""async () => (
          await (await window.__testAgentFolder.getFileHandle('111.txt')).getFile()
        ).text()""")
        assert actual == "成功了！", actual

        page.locator("#browser-agent-editor").fill("更新后的内容")
        page.locator("[data-browser-agent-save]").click()
        expect(page.locator(".browser-agent-pending")).to_contain_text("更新后的内容")
        page.locator("[data-browser-agent-apply]").click()
        expect(page.locator(".browser-agent-pending")).to_have_count(0)
        expect(page.locator("#browser-agent-editor")).to_have_value("更新后的内容")
        updated = page.evaluate("""async () => (
          await (await window.__testAgentFolder.getFileHandle('111.txt')).getFile()
        ).text()""")
        assert updated == "更新后的内容", updated
        page.locator("[data-browser-agent-undo]").first.click()
        expect(page.locator("#browser-agent-editor")).to_have_value("成功了！")
        restored = page.evaluate("""async () => (
          await (await window.__testAgentFolder.getFileHandle('111.txt')).getFile()
        ).text()""")
        assert restored == "成功了！", restored
        page.locator("[data-browser-agent-undo]").last.click()
        expect(page.locator('[data-browser-agent-file="111.txt"]')).to_have_count(0)
        gone = page.evaluate("""async () => {
          try { await window.__testAgentFolder.getFileHandle('111.txt'); return false; }
          catch (error) { return error.name === 'NotFoundError'; }
        }""")
        assert gone
        page.locator('[data-agent-browser-environment="server"]').click()
        expect(page.locator('.agent-workspace-shell')).to_be_visible()
        page.locator('[data-agent-browser-environment="local"]').click()
        expect(page.locator('.browser-agent-view')).to_be_visible()
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
