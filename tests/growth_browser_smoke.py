from __future__ import annotations

import base64
import os
import re
from pathlib import Path
import uuid

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)
BASE_URL = os.environ.get(
    "STUDYFORGE_GROWTH_BASE_URL",
    "http://127.0.0.1:8101",
)
APP_URL = (
    BASE_URL.rstrip("/")
    if BASE_URL.rstrip("/").endswith("/app")
    else f"{BASE_URL.rstrip('/')}/app"
)


def json_fetch(page, path: str, method: str = "GET", payload: dict | None = None):
    return page.evaluate(
        """async ({ path, method, payload }) => {
            const response = await fetch(path, {
                method,
                headers: { 'Content-Type': 'application/json' },
                body: payload === null ? undefined : JSON.stringify(payload),
            });
            const body = await response.json();
            return { status: response.status, body };
        }""",
        {"path": path, "method": method, "payload": payload},
    )


def open_authenticated_growth(page, url: str) -> None:
    page.goto(url, wait_until="domcontentloaded")
    try:
        page.wait_for_selector("#growth-archive", state="visible", timeout=15_000)
        return
    except PlaywrightTimeoutError:
        login = json_fetch(
            page,
            "/api/v1/experience/login",
            "POST",
            {"student_id": "2527405091", "password": "740591"},
        )
        assert login["status"] == 200, login
        base, marker, fragment = url.partition("#")
        retry_url = f"{base}&login_retry=1" + (
            f"{marker}{fragment}" if marker else ""
        )
        page.goto(retry_url, wait_until="domcontentloaded")
        page.wait_for_selector("#growth-archive", state="visible", timeout=15_000)


def main() -> None:
    run_id = uuid.uuid4().hex[:8]
    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_responses: list[str] = []
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
        except Exception:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "response",
            lambda response: failed_responses.append(
                f"{response.status} {response.request.method} {response.url}"
            )
            if response.status >= 400
            else None,
        )
        page.goto(APP_URL, wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        login = json_fetch(
            page,
            "/api/v1/experience/login",
            "POST",
            {"student_id": "2527405091", "password": "740591"},
        )
        assert login["status"] == 200, login

        task = json_fetch(
            page,
            "/api/v1/learning/tasks",
            "POST",
            {
                "tasks": [
                    {
                        "title": "完成成长档案验收任务",
                        "detail": "检查真实学习事件、目标和报告",
                        "duration_min": 45,
                        "priority": "high",
                        "start_date": "2026-11-27",
                        "due_date": "2026-11-27",
                    }
                ]
            },
        )
        assert task["status"] == 200, task
        task_id = task["body"]["items"][0]["id"]
        completed = json_fetch(
            page,
            f"/api/v1/learning/tasks/{task_id}",
            "PATCH",
            {"status": "completed"},
        )
        assert completed["status"] == 200, completed
        document = json_fetch(
            page,
            "/api/v1/library/documents",
            "POST",
            {
                "filename": f"growth-reader-{run_id}.md",
                "kind": "course",
                "content_base64": base64.b64encode(
                    ("# 成长阅读\n\n第三轮深链验收内容。" + run_id).encode("utf-8")
                ).decode("ascii"),
            },
        )
        assert document["status"] == 200, document
        document_id = document["body"]["document_id"]
        note = json_fetch(
            page,
            f"/api/v1/library/documents/{document_id}/annotations",
            "POST",
            {
                "page": 1,
                "quote": "第三轮深链验收内容",
                "note": "成长档案精确打开这条笔记。",
                "mode": "note",
            },
        )
        assert note["status"] == 200, note
        note_id = note["body"]["annotation_id"]
        reading = json_fetch(
            page,
            "/api/v1/learning/activity/reading",
            "POST",
            {"document_id": document_id, "page": 1, "char_count": 640},
        )
        assert reading["status"] == 200, reading
        focus_start = json_fetch(
            page,
            "/api/v1/learning/focus/start",
            "POST",
            {"planned_min": 10},
        )
        assert focus_start["status"] == 200, focus_start
        focus_id = focus_start["body"]["item"]["id"]
        focus_stop = json_fetch(
            page,
            f"/api/v1/learning/focus/{focus_id}/stop",
            "POST",
            {"completed": True, "elapsed_seconds": 600},
        )
        assert focus_stop["status"] == 200, focus_stop

        course = json_fetch(
            page,
            "/api/v1/learning/courses",
            "POST",
            {"name": "成长档案验收课程", "weekday": 4, "start_time": "10:00", "end_time": "11:40"},
        )
        assert course["status"] == 200, course
        material = json_fetch(
            page,
            f"/api/v1/learning/courses/{course['body']['id']}/materials",
            "POST",
            {"title": "验收学习笔记", "content": "把真实学习过程整理成可回查的证据链。"},
        )
        assert material["status"] == 200, material

        point_name = f"学习证据-{run_id}"
        question_ids: list[str] = []
        for index, correct in enumerate((False, False, False)):
            question = json_fetch(
                page,
                "/api/v1/exam/bank/questions",
                "POST",
                {
                    "kind": "wrong",
                    "question_text": f"成长档案如何避免虚构掌握度？{run_id}-{index}",
                    "reference_answer": "只使用真实作答证据",
                    "analysis": "浏览次数不能代表掌握。",
                    "knowledge_points": [point_name],
                },
            )
            assert question["status"] == 200, question
            question_ids.append(question["body"]["question"]["id"])
        question_id = question_ids[0]
        for index, correct in enumerate((False, False, False)):
            attempt = json_fetch(
                page,
                "/api/v1/exam/attempts",
                "POST",
                {
                    "question_id": question_ids[index],
                    "answer_text": "真实作答证据" if correct else "还没有作答",
                    "is_correct": correct,
                },
            )
            assert attempt["status"] == 200, attempt

        print("growth browser: fixtures ready", flush=True)
        open_authenticated_growth(
            page,
            f"{APP_URL}?growth={run_id}#/career",
        )
        print("growth browser: overview opened", flush=True)
        expect(page.locator("#login-form")).to_have_count(0, timeout=15_000)
        expect(page.locator("#growth-archive")).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-tab")).to_have_count(7)
        expect(page.locator(".growth-metric-card")).to_have_count(6)
        expect(page.locator(".growth-feedback-card")).to_contain_text("本周")
        expect(page.locator(".growth-active-breakdown")).to_contain_text("本周活跃")
        expect(page.locator(".growth-active-breakdown")).to_contain_text("本月活跃")
        expect(page.locator(".growth-next-steps")).to_be_visible()
        weak_recommendation = page.locator(
            ".growth-recommendation-card",
            has_text=point_name,
        ).first
        expect(weak_recommendation).to_be_visible(timeout=15_000)
        expect(weak_recommendation).to_contain_text("3 道不同题目")
        expect(weak_recommendation).to_contain_text("完成条件")
        weak_recommendation.locator("[data-growth-recommendation-accept]").click()
        page.wait_for_timeout(800)
        completed_action_attempt = json_fetch(
            page,
            "/api/v1/exam/attempts",
            "POST",
            {
                "question_id": question_id,
                "answer_text": "行动开始后的真实作答",
                "is_correct": True,
            },
        )
        assert completed_action_attempt["status"] == 200, completed_action_attempt
        open_authenticated_growth(
            page,
            f"{APP_URL}?action-complete={run_id}#/career",
        )
        expect(page.locator("#growth-archive")).to_be_visible(timeout=15_000)
        actions = json_fetch(page, "/api/v1/growth/actions?include_completed=true")
        assert actions["status"] == 200, actions
        linked_action = next(
            item
            for item in actions["body"]["items"]
            if item.get("knowledge_point") == point_name
        )
        assert linked_action["status"] == "completed"
        assert linked_action["completion_source"] == "learning_evidence"
        expect(page.locator(".growth-metric-card").first).to_be_visible(timeout=15_000)
        page.screenshot(
            path=str(ARTIFACTS / "growth-overview.png"),
            full_page=True,
            animations="disabled",
        )
        page.locator('[data-growth-metric="tasks_completed"]').click()
        expect(page.locator(".growth-metric-definition")).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-metric-results")).to_be_visible()
        expect(page.locator(".growth-activity-item").first).to_be_visible()
        page.locator("[data-growth-metric-back]").click()
        expect(page.locator(".growth-metric-grid")).to_be_visible()

        page.locator('.growth-tab[data-growth-tab="footprint"]').click()
        expect(page.locator("#growth-event-filter")).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-activity-item").first).to_be_visible(timeout=15_000)
        page.locator(".growth-activity-item").first.click()
        expect(page.locator(".growth-detail-drawer")).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-detail-drawer")).to_contain_text("原始内容可回查")
        page.keyboard.press("Escape")
        expect(page.locator(".growth-detail-drawer")).to_have_count(0, timeout=15_000)
        page.locator('.growth-tab[data-growth-tab="capability"]').click()
        expect(page.locator(".growth-point-card").first).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-weak-panel")).to_contain_text("建议关注")
        expect(page.locator(".growth-cap-trend")).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-cap-trend-chart")).to_be_visible()
        page.locator('[data-growth-capability-range="7"]').click()
        expect(page.locator(".growth-cap-trend-points button").first).to_be_visible(timeout=15_000)
        page.wait_for_timeout(800)
        page.locator("[data-growth-self-edit]").first.click()
        self_form = page.locator("[data-growth-self-form]")
        expect(self_form).to_be_visible()
        self_form.locator('[name="assessment"]').select_option("mastered")
        self_form.locator('[name="note"]').fill("能独立解释，但仍保留系统证据判断。")
        self_form.locator('button[type="submit"]').click()
        expect(page.locator(".growth-point-head").first).to_contain_text("自评：我认为已经掌握", timeout=15_000)
        page.screenshot(
            path=str(ARTIFACTS / "growth-capability.png"),
            full_page=True,
            animations="disabled",
        )

        page.locator('.growth-tab[data-growth-tab="achievements"]').click()
        expect(page.locator(".growth-achievement-card")).to_have_count(19, timeout=15_000)
        page.screenshot(
            path=str(ARTIFACTS / "growth-achievements.png"),
            full_page=True,
            animations="disabled",
        )

        page.locator('.growth-tab[data-growth-tab="goals"]').click()
        expect(page.locator("#growth-goal-form")).to_be_visible(timeout=15_000)
        page.locator('#growth-goal-form [name="title"]').fill("本周修复 1 道错题")
        page.locator('#growth-goal-form [name="metric"]').select_option("mistakes_fixed")
        page.locator('#growth-goal-form [name="target_value"]').fill("1")
        page.locator('#growth-goal-form button[type="submit"]').click()
        expect(page.locator(".growth-goal-card", has_text="本周修复 1 道错题").first).to_be_visible(timeout=15_000)
        page.wait_for_timeout(1000)
        page.locator('#growth-goal-form [name="goal_kind"]').select_option("knowledge_ability")
        expect(page.locator("#growth-goal-form [data-growth-ability-criteria]")).to_be_visible()
        page.evaluate(
            """({ point, title }) => {
                const form = document.querySelector('#growth-goal-form');
                form.elements.goal_kind.value = 'knowledge_ability';
                form.elements.goal_kind.dispatchEvent(
                    new Event('change', { bubbles: true })
                );
                form.elements.title.value = title;
                form.elements.knowledge_point_value.value = `题库练习::${point}`;
                form.elements.min_samples.value = '5';
                form.elements.capability_target.value = '90';
                form.requestSubmit();
            }""",
            {"point": point_name, "title": f"提高 {point_name} 正确率"},
        )
        ability_goal = page.locator(
            ".growth-goal-card",
            has_text=f"提高 {point_name} 正确率",
        ).first
        expect(ability_goal).to_be_visible(timeout=15_000)
        expect(ability_goal).to_contain_text("证据不足")
        ability_goal.locator("[data-growth-goal-pause]").click()
        expect(
            page.locator(".growth-goal-card", has_text=f"提高 {point_name} 正确率").first
        ).to_contain_text("已暂停", timeout=15_000)
        paused_goal = page.locator(
            ".growth-goal-card",
            has_text=f"提高 {point_name} 正确率",
        ).first
        paused_goal.locator("[data-growth-goal-resume]").click()
        resumed_goal = page.locator(
            ".growth-goal-card",
            has_text=f"提高 {point_name} 正确率",
        ).first
        expect(resumed_goal).to_contain_text("证据不足", timeout=15_000)
        resumed_goal.locator("[data-growth-goal-history]").click()
        expect(page.locator(".growth-goal-history")).to_contain_text("暂停目标", timeout=15_000)
        expect(page.locator(".growth-goal-history")).to_contain_text("恢复目标")
        page.screenshot(
            path=str(ARTIFACTS / "growth-goals.png"),
            full_page=True,
            animations="disabled",
        )
        print("growth browser: recommendations and goals verified", flush=True)

        page.locator('.growth-tab[data-growth-tab="portfolio"]').click()
        expect(page.locator(".growth-portfolio-candidates")).to_be_visible(timeout=15_000)
        portfolio_count_before = page.locator(".growth-portfolio-card").count()
        first_candidate = page.locator(".growth-portfolio-candidates article").first
        first_candidate.locator("[data-portfolio-candidate-task]").select_option(task_id)
        first_candidate.locator("[data-growth-portfolio-add]").click()
        expect(page.locator(".growth-portfolio-card")).to_have_count(
            portfolio_count_before + 1,
            timeout=15_000,
        )
        expect(page.locator(".growth-portfolio-task").first).to_be_visible()
        second_candidate = page.locator(".growth-portfolio-candidates article").first
        second_candidate.locator("[data-growth-portfolio-add]").click()
        expect(page.locator(".growth-portfolio-card")).to_have_count(
            portfolio_count_before + 2,
            timeout=15_000,
        )
        portfolio_ids_before = page.locator(".growth-portfolio-card").evaluate_all(
            "(cards) => cards.map((card) => card.dataset.growthPortfolioCard)"
        )
        page.evaluate(
            """() => {
                const cards = [...document.querySelectorAll('.growth-portfolio-card')];
                const dataTransfer = new DataTransfer();
                cards[1].dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer }));
                cards[0].dispatchEvent(new DragEvent('dragover', { bubbles: true, dataTransfer }));
                cards[0].dispatchEvent(new DragEvent('drop', { bubbles: true, dataTransfer }));
                cards[1].dispatchEvent(new DragEvent('dragend', { bubbles: true, dataTransfer }));
            }"""
        )
        page.wait_for_timeout(2000)
        portfolio_ids_after = page.locator(".growth-portfolio-card").evaluate_all(
            "(cards) => cards.map((card) => card.dataset.growthPortfolioCard)"
        )
        assert portfolio_ids_after [0] == portfolio_ids_before[1]
        page.locator("#growth-portfolio-filter [name=preset]").select_option("7d")
        page.locator("#growth-portfolio-filter [name=query]").fill("验收")
        page.locator("#growth-portfolio-filter button[type=submit]").click()
        expect(page.locator(".growth-portfolio-card").first).to_be_visible(timeout=15_000)
        page.screenshot(
            path=str(ARTIFACTS / "growth-portfolio.png"),
            full_page=True,
            animations="disabled",
        )

        page.evaluate("(url) => window.StudyForgeNavigate(url)", f"#/today?task={task_id}")
        expect(page.locator(".task-detail-overlay")).to_be_visible(timeout=15_000)
        page.locator(".task-detail-overlay [data-close-overlay]").last.click()
        page.evaluate("(url) => window.StudyForgeNavigate(url)", f"#/today?focus={focus_id}")
        expect(page.locator(".focus-detail-overlay")).to_be_visible(timeout=15_000)
        page.locator(".focus-detail-overlay [data-close-overlay]").last.click()
        page.evaluate(
            "(url) => window.StudyForgeNavigate(url)",
            f"#/knowledge?doc={document_id}&page=1&annotation={note_id}",
        )
        expect(page.locator(".view-page-knowledge")).to_be_visible(timeout=15_000)
        expect(page.locator(f'[data-annotation-card="{note_id}"]')).to_have_class(
            re.compile("is-deep-linked"),
            timeout=15_000,
        )
        page.evaluate(
            "(url) => window.StudyForgeNavigate(url)",
            f"#/practice?mode=questionBank&question={question_id}",
        )
        expect(page.locator("#exam-edit-question")).to_be_visible(timeout=15_000)
        page.locator('[data-exam-action="close-edit"]').first.click()
        page.evaluate("() => window.StudyForgeNavigate('#/career')")
        expect(page.locator("#growth-archive")).to_be_visible(timeout=15_000)

        page.locator('.growth-tab[data-growth-tab="reports"]').click()
        expect(page.locator("#growth-report-form")).to_be_visible(timeout=15_000)
        report_types = page.locator('#growth-report-form [name="report_type"] option').evaluate_all(
            "(options) => options.map((option) => option.value)"
        )
        assert "last_7_days" in report_types
        assert "last_30_days" in report_types
        assert "last_90_days" in report_types
        page.locator('#growth-report-form [name="report_type"]').select_option("last_30_days")
        page.locator('#growth-report-form [name="title"]').fill("成长档案验收阶段报告")
        page.locator('#growth-report-form button[type="submit"]').click()
        report_card = page.locator(".growth-report-card", has_text="成长档案验收阶段报告").first
        expect(report_card).to_be_visible(timeout=20_000)
        expect(report_card.locator(".growth-stage-summary")).to_be_visible()
        expect(report_card.locator(".growth-stage-summary")).to_contain_text("能力变化知识点")
        expect(report_card).to_contain_text("最近 30 天阶段回顾")
        with page.expect_download() as download:
            report_card.locator('[data-growth-report-export][data-format="pdf"]').click()
        assert download.value.suggested_filename.endswith(".pdf")
        page.screenshot(
            path=str(ARTIFACTS / "growth-reports.png"),
            full_page=True,
            animations="disabled",
        )
        print("growth browser: stage review verified", flush=True)

        page.locator('.growth-tab[data-growth-tab="footprint"]').click()
        page.locator("#growth-event-filter [name=type]").select_option("task_completed")
        page.locator("#growth-event-filter button[type=submit]").click()
        expect(page.locator(".growth-activity-item").first).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-activity-copy small").first).to_contain_text("完成任务")
        page.locator("#growth-event-filter [name=type]").select_option("")
        page.locator("#growth-event-filter button[type=submit]").click()

        page.locator('.growth-tab[data-growth-tab="overview"]').click()
        page.locator('[data-growth-range="7"]').click()
        expect(page.locator(".growth-trend-chart")).to_be_visible(timeout=15_000)

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#growth-archive")).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-metric-card").first).to_be_visible(timeout=15_000)
        expect(page.locator(".growth-tab")).to_have_count(7)
        page.screenshot(
            path=str(ARTIFACTS / "growth-mobile.png"),
            full_page=False,
            animations="disabled",
        )

        guest_context = browser.new_context(viewport={"width": 1280, "height": 900})
        guest_page = guest_context.new_page()
        guest_page.goto(
            f"{APP_URL}?empty={run_id}#/career",
            wait_until="domcontentloaded",
        )
        guest_page.evaluate("document.querySelector('#page-overlay')?.remove()")
        expect(guest_page.locator("#growth-archive")).to_be_visible(timeout=15_000)
        expect(guest_page.locator(".growth-empty").first).to_be_visible(timeout=15_000)
        expect(guest_page.locator(".growth-metric-card").first).to_contain_text("暂无记录")
        guest_page.screenshot(
            path=str(ARTIFACTS / "growth-empty.png"),
            full_page=True,
            animations="disabled",
        )
        guest_context.close()

        assert not console_errors, (console_errors, failed_responses)
        assert not page_errors, page_errors
        assert not failed_responses, failed_responses
        browser.close()
        print(
            "growth browser smoke passed:",
            [path.name for path in sorted(ARTIFACTS.glob("growth-*.png"))],
        )


if __name__ == "__main__":
    main()
