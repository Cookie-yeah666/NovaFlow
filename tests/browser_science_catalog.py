from __future__ import annotations

import io
import os
import time
from pathlib import Path

from docx import Document
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)


def main() -> None:
    run_id = str(int(time.time()))
    port = os.environ.get("SCIENCE_CATALOG_TEST_PORT", "8140")
    base_url = f"http://127.0.0.1:{port}"

    textbook = ARTIFACTS / f"planck-textbook-{run_id}.txt"
    textbook.write_text(
        "大学物理实验讲义\n"
        "光电效应与普朗克常数测量\n"
        "截止电压满足 eU0 = hf - W0。以 U0 对 f 作直线，斜率等于 h/e。\n",
        encoding="utf-8",
    )
    template = ARTIFACTS / f"planck-template-{run_id}.docx"
    document = Document()
    document.add_heading("大学物理实验报告", level=0)
    document.add_heading("实验原理", level=1)
    document.add_paragraph("{{principle}}")
    document.add_heading("数据处理", level=1)
    document.add_paragraph("{{result}}")
    document.save(template)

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
        page.goto(f"{base_url}/app", wait_until="domcontentloaded")
        page.wait_for_timeout(1800)
        if page.locator("#login-form").count():
            page.evaluate("document.querySelector('#page-overlay')?.remove()")
        expect(page.locator(".nav-item").first).to_be_visible(timeout=20_000)

        page.evaluate("() => window.StudyForgeNavigate('#/data')")
        expect(page.locator(".science-workbench")).to_be_visible(timeout=20_000)
        expect(page.locator(".science-surface-tab")).to_have_count(2, timeout=20_000)
        expect(page.locator("#science-catalog-query")).to_be_visible()
        expect(page.locator(".science-catalog-directory")).to_contain_text("0102003")
        expect(page.locator(".science-catalog-results")).to_contain_text("大学物理实验")
        page.screenshot(
            path=str(ARTIFACTS / "science-catalog-default.png"),
            full_page=True,
            animations="disabled",
        )

        page.locator("#science-catalog-query").fill("普朗咳常数")
        page.locator("#science-catalog-search button[type=submit]").click()
        planck = page.locator(".science-experiment-row", has_text="普朗克常数测量").first
        expect(planck).to_be_visible(timeout=20_000)
        expect(planck).to_contain_text("别名匹配")
        planck.click()

        expect(page.get_by_role("heading", name="普朗克常数测量")).to_be_visible()
        expect(page.locator(".science-principle-section")).to_contain_text("光电效应")
        expect(page.locator(".science-detail-anchors button")).to_have_count(6)
        expect(page.locator('[data-science-action="start-experiment-ai"]')).to_be_visible()
        expect(page.locator(".science-experiment-requirements, .science-requirements-section")).to_be_visible()
        expect(page.locator(".science-diagram img")).to_have_count(2)
        worksheet = page.locator(".science-planck-worksheet")
        expect(worksheet).to_be_visible()
        expect(worksheet.locator("tbody tr")).to_have_count(3)
        worksheet.get_by_role("button", name="新增一行").click()
        expect(worksheet.locator("tbody tr")).to_have_count(4)
        worksheet.locator(".science-planck-row-delete").last.click()
        expect(worksheet.locator("tbody tr")).to_have_count(3)
        first_row = worksheet.locator("tbody tr").first
        first_row.locator('[data-planck-field="wavelength_nm"]').fill("577.0")
        expect(first_row.locator("[data-planck-frequency]")).to_have_text("5.1957")
        first_row.locator('[data-planck-field="stopping_voltage_v"]').fill("0.438")
        worksheet.get_by_role("button", name="载入示例数据").click()
        expect(worksheet.locator("tbody tr")).to_have_count(25, timeout=20_000)
        worksheet.get_by_role("button", name="计算并重新绘图").click()
        expect(worksheet.locator(".science-planck-result")).to_be_visible(
            timeout=30_000
        )
        expect(worksheet.locator(".science-planck-stat")).to_have_count(4)
        expect(worksheet.locator(".science-planck-result")).to_contain_text("R²")
        chart_src = page.locator("#science-figure-stopping-voltage-plot img").get_attribute(
            "src"
        )
        assert chart_src and chart_src.startswith("blob:")
        worksheet.screenshot(
            path=str(ARTIFACTS / "science-planck-editable-worksheet.png"),
            animations="disabled",
        )
        page.set_viewport_size({"width": 1440, "height": 2000})
        page.evaluate(
            "document.querySelector('.science-detail-nav')?.style.setProperty('position', 'static')"
        )
        page.locator("#science-figures").scroll_into_view_if_needed()
        page.locator("#science-figures").screenshot(
            path=str(ARTIFACTS / "science-planck-figure-and-table.png"),
            animations="disabled",
        )
        page.locator("#science-figure-stopping-voltage-plot img").screenshot(
            path=str(ARTIFACTS / "science-planck-chart.png"),
            animations="disabled",
        )
        page.locator(".science-planck-grouped-data").screenshot(
            path=str(ARTIFACTS / "science-planck-data-table.png"),
            animations="disabled",
        )
        page.evaluate(
            "document.querySelector('.science-detail-nav')?.style.removeProperty('position')"
        )
        page.set_viewport_size({"width": 1440, "height": 1000})
        expect(page.locator(".science-discussion-list details")).to_have_count(5)
        page.locator('[data-science-action="detail-anchor"][data-anchor="science-apparatus"]').click()
        page.wait_for_timeout(500)
        page.screenshot(
            path=str(ARTIFACTS / "science-experiment-apparatus.png"),
            full_page=False,
            animations="disabled",
        )

        page.locator("#science-textbook-file").set_input_files(str(textbook))
        expect(page.locator(".science-textbook-note")).to_be_visible(timeout=20_000)
        page.locator('[data-science-action="extract-textbook"]').click()
        expect(page.locator(".science-textbook-excerpts details").first).to_be_visible(
            timeout=20_000
        )
        page.locator('[data-science-action="summarize-textbook"]').click()
        expect(page.locator(".science-ai-progress-scroll")).to_contain_text(
            "普朗克",
            timeout=20_000,
        )
        page.screenshot(
            path=str(ARTIFACTS / "science-experiment-catalog.png"),
            full_page=True,
            animations="disabled",
        )

        page.locator('[data-science-action="surface"][data-science-surface="templates"]').click()
        expect(page.locator("#science-catalog-query")).to_have_count(0)
        page.locator("#science-template-file").set_input_files(str(template))
        template_card = page.locator(".science-template-card").first
        expect(template_card).to_be_visible(timeout=20_000)
        expect(template_card).to_contain_text("DOCX 严格保真")
        expect(page.locator(".science-slot-list")).to_contain_text("principle")
        expect(page.locator(".science-template-tabs")).to_contain_text("公开模板库")
        expect(page.locator(".science-template-tabs")).to_contain_text("我的常用模板")
        page.screenshot(
            path=str(ARTIFACTS / "science-template-center.png"),
            full_page=True,
            animations="disabled",
        )

        page.locator('[data-science-action="open-generation"]').click()
        form = page.locator("#science-generation-form")
        expect(form).to_be_visible()
        form.locator('[name="experiment_slug"]').select_option("planck-constant")
        form.locator('[name="use_ai"]').uncheck()
        form.locator('[name="max_tokens"]').fill("2048")
        form.locator('button[type="submit"]').click()
        expect(page.locator(".science-progress-window")).to_contain_text(
            "validating",
            timeout=30_000,
        )
        expect(page.locator(".science-generation-actions a")).to_be_visible(timeout=20_000)
        page.screenshot(
            path=str(ARTIFACTS / "science-generation-progress.png"),
            full_page=True,
            animations="disabled",
        )
        page.locator('[data-science-action="close-generation"]').click()

        page.set_viewport_size({"width": 390, "height": 844})
        page.locator('[data-science-action="surface"][data-science-surface="catalog"]').click()
        expect(page.locator("#science-catalog-query")).to_be_visible()
        page.screenshot(
            path=str(ARTIFACTS / "science-catalog-mobile.png"),
            full_page=False,
            animations="disabled",
        )

        assert not console_errors, console_errors
        assert not page_errors, page_errors
        unexpected = [
            item for item in failed_responses
            if not item[1].endswith("/api/v1/auth/capabilities")
        ]
        assert not unexpected, unexpected
        browser.close()
        print("science experiment catalog browser passed")


if __name__ == "__main__":
    main()
