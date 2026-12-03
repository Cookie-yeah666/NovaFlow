from __future__ import annotations

import os
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)


def main() -> None:
    run_id = str(int(time.time()))
    project_name = f"Science Workbench Browser {run_id}"
    port = os.environ.get("SCIENCE_TEST_PORT", "8125")
    base_url = f"http://127.0.0.1:{port}"
    app_url = f"{base_url}/app"
    dataset_path = ARTIFACTS / f"science-browser-{run_id}.csv"
    research_path = ARTIFACTS / f"science-notes-{run_id}.md"
    dataset_path.write_text(
        "I,U,sigma_U\n1,2.02,0.02\n2,4.01,0.02\n3,5.98,0.02\n4,8.03,0.02\n5,10.01,0.02\n",
        encoding="utf-8",
    )
    research_path.write_text(
        "# 实验记录\n\n仪器分辨率 0.02 V。每个电流点重复测量五次。",
        encoding="utf-8",
    )
    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_responses: list[tuple[int, str]] = []
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
        except Exception:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error" and "Failed to load resource" not in message.text
            else None,
        )
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "response",
            lambda response: failed_responses.append(
                (response.status, response.url)
            )
            if response.status >= 400 else None,
        )
        page.goto(app_url, wait_until="domcontentloaded")
        page.wait_for_timeout(1800)
        if page.locator("#login-form").count():
            page.evaluate("document.querySelector('#page-overlay')?.remove()")
        created_project = page.evaluate(
            """async ({ name }) => {
                const response = await fetch('/api/v1/science/projects', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        name,
                        experiment_type: 'physics',
                        subject: '物理',
                        objective: '验证欧姆定律并计算不确定度',
                        description: '电流与电压重复测量',
                        metadata: {conditions: '室温，仪器分辨率 0.02 V'},
                    }),
                });
                return {status: response.status, body: await response.json()};
            }""",
            {"name": project_name},
        )
        assert created_project["status"] == 200, created_project
        project_id = created_project["body"]["id"]
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        if page.locator("#login-form").count():
            page.evaluate("document.querySelector('#page-overlay')?.remove()")
        page.locator('.nav-item[data-view="data"]').click()
        expect(page.locator(".science-workbench")).to_be_visible(timeout=20_000)
        page.wait_for_function(
            "() => window.ScienceWorkbench?.state?.ready === true",
            timeout=20_000,
        )
        page.evaluate(
            "(id) => window.ScienceWorkbench.openDeepLink({project: id})",
            project_id,
        )
        expect(page.locator(".science-project-select")).to_be_visible(timeout=20_000)
        expect(page.locator(".science-project-head")).to_contain_text(
            project_name,
            timeout=20_000,
        )
        page.locator('[data-science-action="tab"][data-science-tab="data"]').first.click()

        page.locator("#science-dataset-file").set_input_files(str(dataset_path))
        expect(page.locator('.science-list-row[data-science-action="select-dataset"]').filter(has_text="science-browser").first).to_be_visible(timeout=20_000)
        expect(page.locator(".science-table")).to_be_visible(timeout=20_000)
        page.locator("#science-preprocess-type").select_option("drop_duplicates")
        page.locator('[data-science-action="run-preprocess"]').click()
        expect(page.locator(".science-version").filter(has_text="v2")).to_be_visible(timeout=20_000)
        page.locator('[data-science-action="view-version-diff"]').first.click()
        expect(page.locator(".science-card").filter(has_text="v2 处理差异").first).to_be_visible(timeout=20_000)

        for tab in ("quality", "plan", "compute", "figures", "runs", "research", "reports", "recycle", "overview"):
            page.locator(f'[data-science-action="tab"][data-science-tab="{tab}"]').first.click()
            expect(page.locator(".science-workbench")).to_be_visible()

        page.locator('[data-science-action="tab"][data-science-tab="research"]').first.click()
        page.locator("#science-asset-file").set_input_files(str(research_path))
        expect(page.locator(".science-list-row").filter(has_text="science-notes").first).to_be_visible(timeout=20_000)

        page.locator('[data-science-action="tab"][data-science-tab="plan"]').first.click()
        page.locator("#science-plan-use-ai").uncheck()
        page.locator("#science-plan-context").fill("仪器误差 0.02 V，重复测量")
        page.locator('[data-science-action="generate-plan"]').click()
        expect(page.locator(".science-plan-card").first).to_be_visible(timeout=20_000)
        assert page.locator(".science-plan-card").count() >= 3
        plan_checks = page.locator('[id^="science-plan-selected-"]')
        for index in range(plan_checks.count()):
            plan_checks.nth(index).uncheck()
        plan_checks.first.check()
        page.locator('[data-science-action="save-plan"]').click()
        expect(page.locator(".science-card").filter(has_text="分析方案版本历史")).to_contain_text("v1", timeout=20_000)

        page.locator('[data-science-action="tab"][data-science-tab="compute"]').first.click()
        page.locator('[data-science-action="select-method"][data-method-id="linear_regression"]').click()
        page.locator('[data-science-param="x_columns"]').select_option(["I"])
        page.locator('[data-science-param="y_column"]').select_option("U")
        page.locator('#science-method-form button[type="submit"]').click()
        expect(page.locator(".science-pill").filter(has_text="已完成").first).to_be_visible(timeout=20_000)

        page.locator('[data-science-action="tab"][data-science-tab="runs"]').first.click()
        expect(page.locator(".science-card").filter(has_text="Analysis Run")).to_be_visible(timeout=20_000)
        expect(page.locator(".science-list-row").filter(has_text="一元/多元线性回归").first).to_be_visible(timeout=20_000)

        page.locator('[data-science-action="tab"][data-science-tab="figures"]').first.click()
        page.locator("#science-figure-type").select_option("scatter")
        page.locator("#science-figure-x").select_option("I")
        page.locator("#science-figure-y").select_option("U")
        page.locator("#science-figure-title").fill("Browser Ohm Law")
        page.locator('[data-science-action="generate-figure"]').click()
        expect(page.locator(".js-plotly-plot")).to_be_visible(timeout=20_000)
        page.screenshot(path=str(ARTIFACTS / "science-workbench-desktop.png"), full_page=True)

        page.locator('[data-science-action="tab"][data-science-tab="reports"]').first.click()
        page.locator("#science-report-type").select_option("full")
        page.locator("#science-report-format").select_option("docx")
        page.locator("[data-report-run]").first.check()
        with page.expect_download(timeout=30_000) as download_info:
            page.locator('[data-science-action="create-report"]').click()
        download_info.value.save_as(ARTIFACTS / f"{project_name}.docx")
        expect(page.locator(".science-list-row").filter(has_text=project_name).first).to_be_visible(timeout=20_000)
        page.locator('[data-science-action="view-report"]').first.click()
        expect(page.locator(".science-modal").filter(has_text="关联 Analysis Run")).to_be_visible()
        page.locator('[data-science-action="close-report"]').click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator('[data-science-action="delete-report"]').first.click()
        expect(page.locator('[data-science-report-id]')).to_have_count(0, timeout=20_000)
        page.locator('[data-science-action="tab"][data-science-tab="recycle"]').first.click()
        expect(page.locator(".science-list-row").filter(has_text="report").first).to_be_visible(timeout=20_000)
        page.locator('[data-science-action="restore-recycle"][data-entity-type="report"]').first.click()
        expect(page.locator('[data-science-action="restore-recycle"][data-entity-type="report"]')).to_have_count(0, timeout=20_000)

        page.locator('[data-science-action="tab"][data-science-tab="data"]').first.click()
        page.locator("details").filter(has_text="直接粘贴表格").locator("summary").click()
        page.locator("#science-paste-text").fill("x,y\n1,2\n2,4\n3,6")
        page.locator('[data-science-action="import-paste"]').click()
        expect(page.locator('.science-list-row[data-science-action="select-dataset"]').filter(has_text="粘贴数据").first).to_be_visible(timeout=20_000)
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator('[data-science-action="delete-dataset"]').click()
        expect(page.locator('.science-list-row[data-science-action="select-dataset"]').filter(has_text="粘贴数据")).to_have_count(0, timeout=20_000)
        page.locator('[data-science-action="tab"][data-science-tab="recycle"]').first.click()
        expect(page.locator(".science-list-row").filter(has_text="粘贴数据").first).to_be_visible(timeout=20_000)
        page.locator('[data-science-action="restore-recycle"][data-entity-type="dataset"]').first.click()
        expect(page.locator('[data-science-action="restore-recycle"][data-entity-type="dataset"]')).to_have_count(0, timeout=20_000)

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        if page.locator("#login-form").count():
            page.evaluate("document.querySelector('#page-overlay')?.remove()")
        page.locator(".mobile-menu").click()
        page.locator('.nav-item[data-view="data"]').click()
        page.evaluate(
            "(id) => window.ScienceWorkbench.openDeepLink({project: id})",
            project_id,
        )
        expect(page.locator(".science-tabs")).to_be_visible(timeout=20_000)
        page.wait_for_timeout(500)
        page.screenshot(path=str(ARTIFACTS / "science-workbench-mobile.png"), full_page=True)
        assert not page_errors, page_errors
        forbidden = [item for item in console_errors if "favicon" not in item.lower()]
        assert not forbidden, forbidden
        unexpected = [
            item for item in failed_responses
            if not item[1].endswith("/api/v1/auth/capabilities")
            and "favicon" not in item[1].lower()
        ]
        assert not unexpected, unexpected
        browser.close()
    print(f"browser-science-pass project={project_name}")


if __name__ == "__main__":
    main()
