from __future__ import annotations

import base64
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.deps import get_container
from app.growth.store import GrowthStore, local_date
from app.main import create_app


LOCAL_TZ = timezone(timedelta(hours=8))


def _me(client: TestClient) -> dict:
    response = client.get("/api/v1/experience/me")
    assert response.status_code == 200
    return response.json()


def _owner(client: TestClient) -> str:
    user = _me(client)
    return user.get("student_id") or user.get("username") or user["user_id"]


def _task(client: TestClient, title: str, *, start: str = "2026-11-24") -> dict:
    response = client.post(
        "/api/v1/learning/tasks",
        json={
            "tasks": [
                {
                    "title": title,
                    "detail": "第三轮成长档案验证",
                    "duration_min": 30,
                    "priority": "medium",
                    "start_date": start,
                    "due_date": "2026-11-27",
                }
            ]
        },
    )
    assert response.status_code == 200, response.text
    task = response.json()["items"][0]
    completed = client.patch(
        f"/api/v1/learning/tasks/{task['id']}",
        json={"status": "completed"},
    )
    assert completed.status_code == 200
    return completed.json()


def _focus(client: TestClient) -> dict:
    started = client.post(
        "/api/v1/learning/focus/start",
        json={"planned_min": 10},
    )
    assert started.status_code == 200, started.text
    focus_id = started.json()["item"]["id"]
    stopped = client.post(
        f"/api/v1/learning/focus/{focus_id}/stop",
        json={"completed": True, "elapsed_seconds": 600},
    )
    assert stopped.status_code == 200, stopped.text
    return stopped.json()["item"]


def _document_and_note(client: TestClient, name: str) -> tuple[dict, dict]:
    content = base64.b64encode(
        f"# {name}\n\n第三轮资料阅读与笔记验证。".encode("utf-8")
    ).decode("ascii")
    document = client.post(
        "/api/v1/library/documents",
        json={
            "filename": f"{name}.md",
            "kind": "course",
            "content_base64": content,
        },
    )
    assert document.status_code == 200, document.text
    doc = document.json()
    annotation = client.post(
        f"/api/v1/library/documents/{doc['document_id']}/annotations",
        json={
            "page": 1,
            "quote": "真实学习证据",
            "note": "这条笔记用于验证精确深链。",
            "mode": "note",
        },
    )
    assert annotation.status_code == 200, annotation.text
    return doc, annotation.json()


def _practice(
    client: TestClient,
    *,
    point: str,
    prefix: str,
    correctness: list[bool],
) -> tuple[str, list[str]]:
    question_ids: list[str] = []
    for index in range(len(correctness)):
        question = client.post(
            "/api/v1/exam/bank/questions",
            json={
                "kind": "wrong",
                "question_text": f"{prefix}：怎样验证知识点 {point}？第 {index + 1} 题",
                "reference_answer": "使用真实证据",
                "analysis": "连续记录每次作答。",
                "knowledge_points": [point],
            },
        )
        assert question.status_code == 200, question.text
        question_ids.append(question.json()["question"]["id"])
    question_id = question_ids[0]
    attempt_ids: list[str] = []
    for index, correct in enumerate(correctness):
        event_id = f"{prefix}-attempt-{index}"
        response = client.post(
            "/api/v1/exam/attempts",
            json={
                "question_id": question_ids[index],
                "answer_text": "真实证据" if correct else "猜测",
                "is_correct": correct,
                "event_id": event_id,
            },
        )
        assert response.status_code == 200, response.text
        attempt_ids.append(event_id)
    return question_id, attempt_ids


def _event_by_source(client: TestClient, source_id: str) -> dict:
    client.get("/api/v1/growth/dashboard")
    events = client.get("/api/v1/growth/events?preset=all&limit=100").json()
    return next(item for item in events["items"] if item["source_record_id"] == source_id)


def test_metric_drilldown_matches_cards_filters_and_paginates() -> None:
    with TestClient(create_app()) as client:
        first = _task(client, "第三轮统计任务一")
        second = _task(client, "第三轮统计任务二")
        focus = _focus(client)
        dashboard = client.get("/api/v1/growth/dashboard").json()
        tasks = client.get(
            "/api/v1/growth/metrics/tasks_completed?preset=all&limit=1&offset=0"
        )
        focus_detail = client.get(
            "/api/v1/growth/metrics/focus_minutes?preset=all"
        )
        today_tasks = client.get(
            "/api/v1/growth/metrics/tasks_completed?preset=today"
        )
        all_events = client.get(
            "/api/v1/growth/events?preset=all&limit=100"
        ).json()

    assert tasks.status_code == 200, tasks.text
    task_data = tasks.json()
    assert task_data["card_total"] == dashboard["metrics"]["tasks_completed"]
    assert task_data["filtered_total"] == task_data["total"]
    assert len(task_data["items"]) == 1
    assert {item["source_record_id"] for item in task_data["items"]} <= {
        first["id"],
        second["id"],
    }
    assert focus_detail.status_code == 200
    assert focus_detail.json()["total_value"] >= 10
    assert sum(
        item["metadata"]["actual_min"] for item in focus_detail.json()["items"]
    ) == focus_detail.json()["total_value"]
    assert today_tasks.status_code == 200
    assert today_tasks.json()["filtered_total"] >= 2
    assert focus["id"] in {
        item["source_record_id"]
        for item in all_events["items"]
    }


def test_precise_source_locators_and_ownership() -> None:
    app = create_app()
    with TestClient(app) as first, TestClient(app, cookies={}) as second:
        task = _task(first, "深链任务")
        focus = _focus(first)
        document, note = _document_and_note(first, "growth-deep-link")
        first.post(
            "/api/v1/learning/activity/reading",
            json={
                "document_id": document["document_id"],
                "page": 1,
                "char_count": 120,
            },
        )
        _, attempts = _practice(
            first,
            point="深链知识点",
            prefix="deep-link",
            correctness=[False, True],
        )
        course = first.post(
            "/api/v1/learning/courses",
            json={"name": "深链课程", "weekday": 4},
        ).json()
        material = first.post(
            f"/api/v1/learning/courses/{course['id']}/materials",
            json={"title": "深链课程笔记", "content": "课程资料深链验证。"},
        ).json()
        science_project = first.post(
            "/api/v1/science/projects",
            json={
                "name": "深链科研项目",
                "description": "验证科研报告深链",
                "subject": "物理",
                "experiment_type": "physics",
            },
        )
        assert science_project.status_code == 200, science_project.text
        science_project_data = science_project.json()
        science_report = first.post(
            f"/api/v1/science/projects/{science_project_data['id']}/reports",
            json={
                "report_type": "quality",
                "title": "深链质量报告",
                "output_format": "md",
            },
        )
        assert science_report.status_code == 200, science_report.text
        task_event = _event_by_source(first, task["id"])
        focus_event = _event_by_source(first, focus["id"])
        doc_event = _event_by_source(first, document["document_id"])
        note_event = _event_by_source(first, note["annotation_id"])
        exam_event = _event_by_source(first, attempts[-1])
        material_event = _event_by_source(first, material["id"])
        science_event = _event_by_source(first, science_report.json()["id"])
        locators = {
            name: first.get(f"/api/v1/growth/events/{event['id']}/locator")
            for name, event in {
                "task": task_event,
                "focus": focus_event,
                "document": doc_event,
                "note": note_event,
                "exam": exam_event,
                "material": material_event,
                "science_report": science_event,
            }.items()
        }
        forbidden = second.get(
            f"/api/v1/growth/events/{task_event['id']}/locator"
        )
        first.delete(f"/api/v1/learning/tasks/{task['id']}")
        first.get("/api/v1/growth/dashboard")
        stale = first.get(
            f"/api/v1/growth/events/{task_event['id']}/locator"
        )

    assert all(response.status_code == 200 for response in locators.values())
    assert locators["task"].json()["url"] == f"#/today?task={task['id']}"
    assert locators["focus"].json()["url"] == f"#/today?focus={focus['id']}"
    assert "doc=" + document["document_id"] in locators["document"].json()["url"]
    assert "annotation=" + note["annotation_id"] in locators["note"].json()["url"]
    assert "question=" in locators["exam"].json()["url"]
    assert "material=" + material["id"] in locators["material"].json()["url"]
    assert "report=" + science_report.json()["id"] in locators["science_report"].json()["url"]
    assert forbidden.status_code == 404
    assert stale.status_code == 200
    assert stale.json()["available"] is False


def test_week_month_year_active_days_share_one_rule(monkeypatch) -> None:
    with TestClient(create_app()) as client:
        owner = _owner(client)
        store = GrowthStore(get_container().settings.learning_db_path)
        today = datetime.now(LOCAL_TZ)
        week_dates = [
            (today - timedelta(days=offset)).replace(
                hour=2,
                minute=0,
                second=0,
                microsecond=0,
            )
            for offset in range(min(2, today.weekday() + 1))
        ]
        week_start = (today - timedelta(days=today.weekday())).date()
        month_date = next(
            (
                candidate
                for day in range(1, today.day + 1)
                if (
                    candidate := today.replace(
                        day=day,
                        hour=2,
                        minute=0,
                        second=0,
                        microsecond=0,
                    ).date()
                    < week_start
                )
            ),
            None,
        )
        old_year = today.replace(
            year=today.year - 1,
            month=12,
            day=31,
            hour=2,
            minute=0,
            second=0,
            microsecond=0,
        )
        events = [
            *((item.isoformat(), f"week-{index}") for index, item in enumerate(week_dates)),
            (old_year.isoformat(), "old-year"),
        ]
        if month_date is not None:
            events.append((month_date.isoformat(), "month"))
        for occurred_at, record_id in events:
            store.upsert_event(
                owner,
                event_type="task_completed",
                source_module="learning",
                source_record_id=f"active-{record_id}",
                title=f"活跃日 {record_id}",
                description="活跃日口径验证",
                occurred_at=occurred_at,
                metadata={},
            )
        summary = store.event_summary(owner)
        monkeypatch.setattr(get_container().growth, "refresh", lambda _owner: {})
        calendar = client.get(
            f"/api/v1/growth/calendar?year={today.year}"
        ).json()

    expected_week_days = len(week_dates)
    expected_month_days = len(
        {
            item.date()
            for item in week_dates
            if item.month == today.month and item.year == today.year
        }
        | ({month_date.date()} if month_date is not None else set())
    )
    expected_year_days = len(
        {item.date() for item in week_dates if item.year == today.year}
        | ({month_date.date()} if month_date is not None else set())
    )
    assert summary["week_active_days"] == expected_week_days
    assert summary["month_active_days"] == expected_month_days
    assert summary["year_active_days"] == expected_year_days
    assert summary["active_days"] == expected_year_days + 1
    assert calendar["week_active_days"] == expected_week_days
    assert calendar["month_active_days"] == expected_month_days
    assert calendar["year_active_days"] == expected_year_days


def test_capability_trends_and_independent_self_assessment() -> None:
    with TestClient(create_app()) as client:
        point = "第三轮极限连续性"
        _practice(
            client,
            point=point,
            prefix="capability-trend",
            correctness=[True, False, True],
        )
        before_xp = client.get("/api/v1/growth/achievements").json()["xp_balance"]
        trend = client.get(
            "/api/v1/growth/capabilities/trends",
            params={"range": "7", "subject": "题库练习", "point": point},
        )
        self_assessment = client.post(
            "/api/v1/growth/self-assessments",
            json={
                "subject": "题库练习",
                "knowledge_point": point,
                "assessment": "mastered",
                "note": "我能在不提示的情况下解释定义。",
            },
        )
        capabilities = client.get("/api/v1/growth/capabilities").json()
        after_xp = client.get("/api/v1/growth/achievements").json()["xp_balance"]
        history = client.get(
            "/api/v1/growth/self-assessments",
            params={"subject": "题库练习", "point": point},
        )

    assert trend.status_code == 200, trend.text
    trend_data = trend.json()
    assert trend_data["summary"]["sample_size"] == 3
    assert trend_data["summary"]["correct_rate"] == 67
    assert trend_data["series"][0]["evidence"][0]["source_url"].startswith("#/practice")
    assert self_assessment.status_code == 200, self_assessment.text
    assert after_xp == before_xp
    selected = next(
        item
        for item in capabilities["available_points"]
        if item["knowledge_point"] == point
    )
    assert selected["self_assessment"]["assessment"] == "mastered"
    assert selected["system_status"] != "mastered"
    assert len(history.json()["items"]) == 1


def test_knowledge_goals_support_process_ability_edit_and_cancel() -> None:
    today = date.fromisoformat(local_date(None))
    range_start = (today - timedelta(days=30)).isoformat()
    range_end = today.isoformat()
    with TestClient(create_app()) as client:
        point = "第三轮概率目标"
        question_id, _ = _practice(
            client,
            point=point,
            prefix="goal-capability",
            correctness=[True, True, False],
        )
        process = client.post(
            "/api/v1/growth/goals",
            json={
                "title": "完成 3 次知识点练习",
                "metric": "knowledge_practice_count",
                "goal_kind": "knowledge_process",
                "subject": "题库练习",
                "knowledge_point": point,
                "period_type": "custom",
                "range_start": range_start,
                "range_end": range_end,
                "target_value": 3,
            },
        )
        assert process.status_code == 200, process.text
        process_goal = process.json()
        ability = client.post(
            "/api/v1/growth/goals",
            json={
                "title": "加权正确率达到 90%",
                "metric": "knowledge_accuracy",
                "goal_kind": "knowledge_ability",
                "subject": "题库练习",
                "knowledge_point": point,
                "period_type": "custom",
                "range_start": range_start,
                "range_end": range_end,
                "target_value": 90,
                "capability_target": 90,
                "min_samples": 3,
            },
        )
        assert ability.status_code == 200, ability.text
        ability_goal = ability.json()
        edited = client.patch(
            f"/api/v1/growth/goals/{ability_goal['id']}",
            json={"title": "加权正确率达到 80%", "capability_target": 80, "target_value": 80},
        )
        cancel = client.patch(
            f"/api/v1/growth/goals/{process_goal['id']}",
            json={"status": "archived"},
        )
        goals_before = client.get("/api/v1/growth/goals").json()
        first_xp = client.get("/api/v1/growth/achievements").json()["xp_balance"]
        for index in range(2):
            client.post(
                "/api/v1/exam/attempts",
                json={
                    "question_id": question_id,
                    "answer_text": "真实证据",
                    "is_correct": True,
                    "event_id": f"goal-capability-extra-{index}",
                },
            )
        goals_after = client.get("/api/v1/growth/goals").json()
        second_xp = client.get("/api/v1/growth/achievements").json()["xp_balance"]
        client.get("/api/v1/growth/goals")
        third_xp = client.get("/api/v1/growth/achievements").json()["xp_balance"]

    assert edited.status_code == 200, edited.text
    assert cancel.json()["status"] == "archived"
    old_process = next(item for item in goals_before["items"] if item["id"] == process_goal["id"])
    assert old_process["status"] == "archived"
    old_ability = next(item for item in goals_before["items"] if item["id"] == ability_goal["id"])
    assert old_ability["progress_state"] in {
        "process_requirement_met",
        "insufficient_evidence",
    }
    completed = next(item for item in goals_after["items"] if item["id"] == ability_goal["id"])
    assert completed["status"] == "completed"
    assert completed["progress_label"] == "已达到建议能力标准"
    assert second_xp > first_xp
    assert third_xp == second_xp


def test_portfolio_filters_task_links_and_persistent_order() -> None:
    app = create_app()
    today = datetime.now().astimezone().date().isoformat()
    with TestClient(app) as first, TestClient(app, cookies={}) as second:
        task = _task(first, "作品关联任务")
        second_task = _task(second, "其他用户任务")
        materials = []
        course = first.post(
            "/api/v1/learning/courses",
            json={"name": "第三轮作品课程", "weekday": 3},
        ).json()
        for index in range(2):
            material = first.post(
                f"/api/v1/learning/courses/{course['id']}/materials",
                json={
                    "title": f"第三轮作品笔记 {index}",
                    "content": f"作品集排序验证 {index}",
                },
            )
            assert material.status_code == 200, material.text
            materials.append(material.json())
        first_item = first.post(
            "/api/v1/growth/portfolio",
            json={
                "source_module": "learning_course_materials",
                "source_record_id": materials[0]["id"],
                "related_task_id": task["id"],
            },
        )
        second_item = first.post(
            "/api/v1/growth/portfolio",
            json={
                "source_module": "learning_course_materials",
                "source_record_id": materials[1]["id"],
            },
        )
        forbidden_task = first.patch(
            f"/api/v1/growth/portfolio/{first_item.json()['id']}",
            json={"related_task_id": second_task["id"]},
        )
        reordered = first.post(
            "/api/v1/growth/portfolio/reorder",
            json={"item_ids": [second_item.json()["id"], first_item.json()["id"]]},
        )
        filtered = first.get(
            "/api/v1/growth/portfolio",
            params={
                "preset": "custom",
                    "start": today,
                    "end": today,
                "query": "第三轮作品",
                "source_type": "course_note",
            },
        )
        future = first.get(
            "/api/v1/growth/portfolio",
            params={"preset": "custom", "start": "2099-01-01", "end": "2099-12-31"},
        )
        listed = first.get("/api/v1/growth/portfolio?preset=all").json()

    assert first_item.status_code == 200, first_item.text
    assert second_item.status_code == 200
    assert forbidden_task.status_code == 400
    assert reordered.status_code == 200, reordered.text
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total"] == 2
    assert all(item["related_task"] for item in filtered.json()["items"] if item["id"] == first_item.json()["id"])
    assert future.status_code == 200
    assert future.json()["total"] == 0
    ordered_ids = [item["id"] for item in listed["items"]]
    assert ordered_ids.index(second_item.json()["id"]) < ordered_ids.index(first_item.json()["id"])


def test_report_list_batches_sources_and_paginates(monkeypatch) -> None:
    with TestClient(create_app()) as client:
        task = _task(client, "报告批量来源")
        client.get("/api/v1/growth/dashboard")
        report = client.post(
            "/api/v1/growth/reports/generate",
            json={
                "report_type": "custom",
                "start": datetime.now(LOCAL_TZ).date().isoformat(),
                "end": datetime.now(LOCAL_TZ).date().isoformat(),
                "title": "批量来源报告",
            },
        )
        assert report.status_code == 200, report.text
        page = client.get("/api/v1/growth/reports?limit=1&offset=0")
        store = get_container().growth_store

        def forbidden_get_report(*_args, **_kwargs):
            raise AssertionError("list_reports_page must not call get_report per report")

        monkeypatch.setattr(store, "get_report", forbidden_get_report)
        batched = store.list_reports_page(
            _owner(client),
            limit=10,
            offset=0,
        )

    assert page.status_code == 200
    assert page.json()["limit"] == 1
    assert page.json()["total"] >= 1
    assert batched["items"]
    assert any(
        source["source_record_id"] == task["id"]
        for item in batched["items"]
        for source in item["sources"]
    )


def test_event_ingest_seam_is_idempotent() -> None:
    with TestClient(create_app()) as client:
        owner = _owner(client)
        service = get_container().growth
        payload = {
            "event_type": "note_created",
            "source_module": "future_module",
            "source_record_id": "future-note-1",
            "title": "未来模块笔记",
            "description": "统一事件入口验证",
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "metadata": {},
        }
        first = service.ingest_event(owner, **payload)
        second = service.ingest_event(owner, **payload)
        client.get("/api/v1/growth/dashboard")
        events = service.store.list_events(owner, query="未来模块", limit=100)

    assert first["event"]["id"] == second["event"]["id"]
    assert first["xp_balance"] == second["xp_balance"]
    assert events["total"] == 1
