from __future__ import annotations

from datetime import date
from pathlib import Path
from time import time_ns

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".test-artifacts" / "life-habits"
TEST_PASSWORD = "StudyForge2527"


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    failed_responses: list[str] = []
    today = date.today().isoformat()
    run_id = str(time_ns())[-8:]
    boolean_name = f"浏览器习惯-{run_id}"
    numerical_name = f"阅读页数-{run_id}"
    edited_numerical_name = f"阅读页数-{run_id}-已编辑"
    delete_name = f"待删除习惯-{run_id}"
    csv_name = f"CSV导入-{run_id}"
    csv_path = ARTIFACTS / f"habitbull-{run_id}.csv"

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: console_errors.append(f"pageerror: {error}"))
        page.on(
            "response",
            lambda response: failed_responses.append(
                f"{response.status} {response.request.method} {response.url}"
            )
            if response.status >= 400
            else None,
        )

        page.goto("http://127.0.0.1:8101/app", wait_until="networkidle")
        page.wait_for_timeout(800)
        overlay = page.locator("#page-overlay.login-overlay")
        if overlay.count() and overlay.is_visible():
            page.locator("#login-student-id").fill("2527405091")
            if page.locator("#login-display-name").count():
                page.locator("#login-display-name").fill("陈昱麒")
            page.locator("#login-password").fill(TEST_PASSWORD)
            if page.locator("#login-password-confirm").count():
                page.locator("#login-password-confirm").fill(TEST_PASSWORD)
            page.locator('#page-overlay button[type="submit"]').click()
            expect(overlay).to_be_hidden()
        page.wait_for_timeout(1200)
        page.evaluate(
            """async () => {
              await fetch('/api/v1/life/habits/preferences', {
                method: 'PUT',
                credentials: 'same-origin',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                  single_click: true,
                  skip_enabled: true,
                  unknown_enabled: false,
                  midnight_delay: false,
                  first_weekday: 0,
                  animations: true,
                  hide_completed: false,
                  oldest_first: false,
                }),
              });
            }"""
        )

        page.locator('[data-workspace-mode="life"]').click()
        page.locator('[data-life-group="record"] summary').click()
        page.locator('#life-nav [data-life-section="habits"]').click()
        expect(page.locator(".habit-workspace")).to_be_visible()
        expect(page.locator(".habit-today-board")).to_be_visible()
        page.locator('[data-habit-mode="history"]').click()

        page.locator('[data-habit-action="new"]').first.click()
        expect(page.locator('[data-habit-form="habit"]')).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator('[data-habit-form="habit"]')).to_be_hidden()

        page.locator('[data-habit-action="new"]').first.click()
        editor = page.locator('[data-habit-form="habit"]')
        expect(editor).to_be_visible()
        editor.locator('input[name="name"]').fill(boolean_name)
        editor.locator('input[name="question"]').fill("今天完成了吗？")
        editor.locator('input[name="category"]').fill("学习")
        editor.locator('select[name="frequency_mode"]').select_option("per_week")
        editor.locator('input[name="frequency_n"]').fill("3")
        editor.locator('input[name="reminder_time"]').fill("07:30")
        editor.locator('button[type="submit"]').click()
        expect(page.locator(".habit-row").filter(has_text=boolean_name)).to_be_visible()

        page.locator('[data-habit-action="new"]').first.click()
        editor = page.locator('[data-habit-form="habit"]')
        editor.locator('select[name="type"]').select_option("numerical")
        editor.locator('input[name="name"]').fill(numerical_name)
        editor.locator('input[name="target_value"]').fill("20")
        editor.locator('input[name="unit"]').fill("页")
        editor.locator('input[name="category"]').fill("学习")
        editor.locator('select[name="frequency_mode"]').select_option("custom")
        editor.locator('input[name="frequency_n"]').fill("5")
        editor.locator('input[name="frequency_d"]').fill("7")
        editor.locator('button[type="submit"]').click()
        expect(page.locator(".habit-row").filter(has_text=numerical_name)).to_be_visible()

        boolean_row = page.locator(".habit-row").filter(has_text=boolean_name).first
        boolean_row.locator(".habit-name-cell").click()
        expect(page.locator(".habit-inspector")).to_contain_text(boolean_name)
        expect(page.locator(".habit-inspector")).to_contain_text("每周 3 次")
        expect(page.locator(".habit-inspector")).to_contain_text("07:30")
        expect(page.locator(".habit-widget")).to_have_count(6)
        expect(boolean_row.locator("[data-entry-date]").first).to_have_attribute(
            "data-entry-date", today
        )
        boolean_row.locator(f'[data-entry-date="{today}"]').click()
        expect(boolean_row.locator(f'[data-entry-date="{today}"]')).to_have_class(
            "habit-day-cell is-yes is-today"
        )
        page.locator('.habit-inspector [data-habit-action="quick-state"][data-state="skip"]').click()
        expect(
            page.locator(".habit-row").filter(has_text=boolean_name).first
            .locator(f'[data-entry-date="{today}"]')
        ).to_have_class("habit-day-cell is-skip is-today")
        page.locator('.habit-inspector [data-habit-action="quick-state"][data-state="yes"]').click()
        current_boolean = page.locator(".habit-row").filter(has_text=boolean_name).first
        expect(
            current_boolean.locator(f'[data-entry-date="{today}"]')
        ).to_have_class("habit-day-cell is-yes is-today")
        current_boolean.locator(f'[data-entry-date="{today}"]').click(button="right")
        entry_editor = page.locator('[data-habit-form="entry"]')
        entry_editor.locator('textarea[name="notes"]').fill("状态与备注联合测试")
        entry_editor.locator('button[type="submit"]').click()
        expect(
            page.locator(".habit-row").filter(has_text=boolean_name).first
            .locator(f'[data-entry-date="{today}"]')
        ).to_have_attribute("title", f"{today} · 状态与备注联合测试")
        page.locator('.habit-inspector [data-habit-action="quick-state"][data-state="skip"]').click()
        page.locator('.habit-inspector [data-habit-action="quick-state"][data-state="yes"]').click()
        expect(
            page.locator(".habit-row").filter(has_text=boolean_name).first
            .locator(f'[data-entry-date="{today}"]')
        ).to_have_attribute("title", f"{today} · 状态与备注联合测试")

        numerical_row = page.locator(".habit-row").filter(has_text=numerical_name).first
        numerical_row.locator(".habit-name-cell").click()
        numeric_cell = numerical_row.locator(f'[data-entry-date="{today}"]')
        numeric_cell.click()
        numeric_form = page.locator('[data-habit-form="entry"]')
        expect(numeric_form).to_be_visible()
        numeric_form.locator('input[name="numeric_value"]').fill("36")
        numeric_form.locator('button[type="submit"]').click()
        expect(numerical_row.locator(f'[data-entry-date="{today}"]')).to_contain_text("36")
        page.locator('[data-habit-action="edit"]').click()
        edit_form = page.locator('[data-habit-form="habit"]')
        edit_form.locator('input[name="name"]').fill(edited_numerical_name)
        edit_form.locator('button[type="submit"]').click()
        expect(page.locator(".habit-row").filter(has_text=edited_numerical_name)).to_be_visible()

        hide_completed = page.locator('[data-habit-pref="hide_completed"]')
        hide_completed.check()
        expect(page.locator(".habit-row")).to_have_count(0)
        expect(page.locator(".habit-empty-board")).to_contain_text("当前筛选下没有习惯")
        expect(page.locator(".habit-title-block")).to_contain_text("已完成 2 / 2 项")
        hide_completed.uncheck()
        expect(page.locator(".habit-row")).to_have_count(2)

        page.locator('[data-habit-search]').fill(edited_numerical_name)
        expect(page.locator(".habit-row")).to_have_count(1)
        page.locator('[data-habit-search]').fill("")
        expect(page.locator(".habit-row").filter(has_text=boolean_name)).to_be_visible()
        for sort in ("name", "score", "status", "color", "manual"):
            page.locator('[data-habit-filter="sort"]').select_option(sort)
            expect(page.locator('[data-habit-filter="sort"]')).to_have_value(sort)
            expect(page.locator(".habit-row")).to_have_count(2)

        page.locator('[data-habit-filter="status"]').select_option("pending")
        expect(page.locator(".habit-row")).to_have_count(0)
        page.locator('[data-habit-filter="status"]').select_option("completed")
        expect(page.locator(".habit-row")).to_have_count(2)
        page.locator('[data-habit-filter="status"]').select_option("all")

        for days in (7, 30, 14):
            page.locator(f'[data-habit-days="{days}"]').click()
            expect(page.locator(f'[data-habit-days="{days}"]')).to_have_class(
                "is-active"
            )
        expect(page.locator(".habit-row").filter(has_text=boolean_name)).to_be_visible()
        page.locator(".habit-table-scroll").evaluate("(element) => element.scrollLeft = 420")
        board_box = page.locator(".habit-board").bounding_box()
        name_box = page.locator(".habit-row .habit-name-cell").first.bounding_box()
        assert board_box is not None and name_box is not None
        assert name_box["x"] >= board_box["x"] - 2
        page.screenshot(path=str(ARTIFACTS / "habits-board.png"), full_page=True)

        page.locator('[data-habit-action="settings"]').click()
        settings = page.locator('[data-habit-form="settings"]')
        expect(settings).to_be_visible()
        settings.locator('input[name="single_click"]').uncheck()
        settings.locator('input[name="unknown_enabled"]').check()
        settings.locator('input[name="oldest_first"]').check()
        settings.locator('select[name="first_weekday"]').select_option("6")
        settings.locator('button[type="submit"]').click()
        expect(settings).to_be_hidden()
        date_order = page.locator(".habit-row").first.locator("[data-entry-date]").evaluate_all(
            "(cells) => cells.map((cell) => cell.dataset.entryDate)"
        )
        assert date_order == sorted(date_order)
        boolean_row = page.locator(".habit-row").filter(has_text=boolean_name).first
        boolean_row.locator(f'[data-entry-date="{today}"]').click()
        entry_editor = page.locator('[data-habit-form="entry"]')
        expect(entry_editor).to_be_visible()
        entry_editor.locator('label:has(input[name="state"][value="unknown"])').click()
        entry_editor.locator('button[type="submit"]').click()
        expect(
            page.locator(".habit-row").filter(has_text=boolean_name).first
            .locator(f'[data-entry-date="{today}"]')
        ).to_have_class("habit-day-cell is-unknown is-today")
        page.locator('.habit-inspector [data-habit-action="quick-state"][data-state="yes"]').click()

        page.locator('[data-habit-action="settings"]').click()
        settings = page.locator('[data-habit-form="settings"]')
        with page.expect_download() as json_download:
            settings.locator('[data-habit-action="export-json"]').click()
        assert json_download.value.suggested_filename.endswith(".json")
        backup_path = ARTIFACTS / f"habits-backup-{run_id}.json"
        json_download.value.save_as(backup_path)
        with page.expect_download() as csv_download:
            settings.locator('[data-habit-action="export-csv"]').click()
        assert csv_download.value.suggested_filename.endswith(".zip")
        settings.locator('[data-habit-action="close-settings"]').first.click()

        page.once("dialog", lambda dialog: dialog.accept("学习生活"))
        page.locator('[data-habit-action="rename-category"][data-category="学习"]').click()
        expect(
            page.locator(".habit-category-row").filter(has_text="学习生活").first
        ).to_be_visible()
        page.locator('[data-habit-filter="category"]').select_option("学习生活")
        expect(page.locator(".habit-row")).to_have_count(2)
        page.locator('[data-habit-filter="category"]').select_option("")

        numerical_drag_row = page.locator(".habit-row").filter(has_text=edited_numerical_name).first
        boolean_drag_row = page.locator(".habit-row").filter(has_text=boolean_name).first
        numerical_drag_row.drag_to(boolean_drag_row)
        expect(page.locator(".habit-row").first).to_contain_text(edited_numerical_name)

        checkboxes = page.locator("[data-habit-select]")
        checkboxes.nth(0).check()
        checkboxes.nth(1).check()
        page.locator('[data-habit-action="bulk-archive"]').click()
        page.locator('[data-habit-filter="status"]').select_option("archived")
        expect(page.locator(".habit-row")).to_have_count(2)
        page.locator("[data-habit-select]").nth(0).check()
        page.locator("[data-habit-select]").nth(1).check()
        page.locator('[data-habit-action="bulk-unarchive"]').click()
        page.locator('[data-habit-filter="status"]').select_option("all")

        page.locator('[data-habit-action="new"]').first.click()
        editor = page.locator('[data-habit-form="habit"]')
        editor.locator('input[name="name"]').fill(delete_name)
        editor.locator('input[name="category"]').fill("临时")
        editor.locator('button[type="submit"]').click()
        delete_row = page.locator(".habit-row").filter(has_text=delete_name).first
        delete_row.locator("[data-habit-select]").check()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator('[data-habit-action="bulk-delete"]').click()
        expect(page.locator(".habit-row").filter(has_text=delete_name)).to_have_count(0)

        page.locator('[data-habit-action="settings"]').click()
        settings = page.locator('[data-habit-form="settings"]')
        settings.locator('[data-habit-import-json]').set_input_files(str(backup_path))
        expect(page.locator("#toast")).to_contain_text("已恢复")

        csv_path.write_text(
            "HabitName,HabitDescription,HabitCategory,Date,Value,Notes\n"
            f"{csv_name},来自 HabitBull,导入测试,{today},1,CSV 导入成功\n",
            encoding="utf-8-sig",
        )
        page.locator('[data-habit-action="settings"]').click()
        settings = page.locator('[data-habit-form="settings"]')
        settings.locator('[data-habit-import]').set_input_files(str(csv_path))
        expect(page.locator("#toast")).to_contain_text("已导入")
        expect(page.locator(".habit-row").filter(has_text=csv_name)).to_be_visible()

        page.evaluate(
            """async ({ booleanName, numericalName }) => {
              const habitList = await fetch('/api/v1/life/habits?days=365', {
                credentials: 'same-origin',
              }).then((response) => response.json());
              const booleanHabit = habitList.items.find((item) => item.name === booleanName);
              const numericalHabit = habitList.items.find((item) => item.name === numericalName);
              const dayString = (offset) => {
                const value = new Date();
                value.setDate(value.getDate() - offset);
                const year = value.getFullYear();
                const month = String(value.getMonth() + 1).padStart(2, '0');
                const day = String(value.getDate()).padStart(2, '0');
                return `${year}-${month}-${day}`;
              };
              const save = (habit, date, payload) => fetch(
                `/api/v1/life/habits/${habit.id}/entries/${date}`,
                {
                  method: 'PUT',
                  credentials: 'same-origin',
                  headers: {'Content-Type': 'application/json'},
                  body: JSON.stringify(payload),
                },
              );
              if (booleanHabit) {
                for (let offset = 1; offset <= 42; offset += 1) {
                  const state = offset % 12 === 0 ? 'no' : offset % 5 === 0 ? 'skip' : 'yes';
                  await save(booleanHabit, dayString(offset), {
                    state,
                    notes: offset % 9 === 0 ? `历史补录 ${offset}` : '',
                  });
                }
              }
              if (numericalHabit) {
                for (let offset = 1; offset <= 35; offset += 1) {
                  await save(numericalHabit, dayString(offset), {
                    state: 'yes',
                    numeric_value: 8 + (offset % 19),
                    notes: '',
                  });
                }
              }
            }""",
            {
                "booleanName": boolean_name,
                "numericalName": edited_numerical_name,
            },
        )
        page.reload(wait_until="networkidle")
        expect(page.locator(".habit-workspace")).to_be_visible()
        page.locator(".habit-row").filter(has_text=boolean_name).first.locator(".habit-name-cell").click()

        page.locator('[data-habit-action="analysis"]').click()
        expect(page.locator(".habit-analysis")).to_be_visible()
        for label in ("总览", "目标", "强度", "完成记录", "日历", "最佳连续", "星期频率"):
            expect(page.locator(".habit-analysis")).to_contain_text(label)
        page.screenshot(path=str(ARTIFACTS / "habits-desktop.png"), full_page=True)
        expect(page.locator(".habit-history-grid button").first).to_be_visible()
        page.locator(".habit-history-grid button").first.click()
        history_editor = page.locator('[data-habit-form="entry"]')
        expect(history_editor).to_be_visible()
        history_editor.locator('textarea[name="notes"]').fill("浏览器历史补录验收")
        history_editor.locator('button[type="submit"]').click()
        expect(page.locator("#toast")).to_contain_text("记录已保存")

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="networkidle")
        expect(page.locator(".habit-workspace")).to_be_visible()
        page.locator('[data-habit-action="settings"]').click()
        persisted = page.locator('[data-habit-form="settings"]')
        expect(persisted.locator('input[name="single_click"]')).not_to_be_checked()
        expect(persisted.locator('input[name="unknown_enabled"]')).to_be_checked()
        expect(persisted.locator('input[name="oldest_first"]')).to_be_checked()
        expect(persisted.locator('select[name="first_weekday"]')).to_have_value("6")
        persisted.locator('[data-habit-action="close-settings"]').first.click()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        page.screenshot(path=str(ARTIFACTS / "habits-mobile.png"), full_page=True)
        page.evaluate(
            """async (runId) => {
              const listed = await fetch('/api/v1/life/habits?days=365', {
                credentials: 'same-origin',
              }).then((response) => response.json());
              const ids = listed.items
                .filter((item) => (
                  item.name.includes('浏览器习惯-') ||
                  item.name.includes('阅读页数-') ||
                  item.name.includes('CSV导入-')
                ))
                .map((item) => item.id);
              if (ids.length) {
                await fetch('/api/v1/life/habits/bulk', {
                  method: 'DELETE',
                  credentials: 'same-origin',
                  headers: {'Content-Type': 'application/json'},
                  body: JSON.stringify({ids}),
                });
              }
            }""",
            run_id,
        )
        browser.close()

    if console_errors:
        raise AssertionError(
            "Browser console errors:\n"
            + "\n".join(console_errors)
            + "\nHTTP failures:\n"
            + "\n".join(failed_responses)
        )


if __name__ == "__main__":
    main()
