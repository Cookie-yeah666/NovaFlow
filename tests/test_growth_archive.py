from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.growth.store import local_date
from app.main import create_app


def _completed_task(client: TestClient, title: str = "完成线性代数复习") -> dict:
    task = client.post(
        "/api/v1/learning/tasks",
        json={
            "tasks": [
                {
                    "title": title,
                    "detail": "复盘特征值与特征向量",
                    "duration_min": 45,
                    "priority": "high",
                    "start_date": "2026-11-27",
                    "due_date": "2026-11-27",
                }
            ]
        },
    ).json()["items"][0]
    response = client.patch(
        f"/api/v1/learning/tasks/{task['id']}",
        json={"status": "completed"},
    )
    assert response.status_code == 200
    return response.json()


def test_growth_dashboard_uses_real_events_and_is_idempotent() -> None:
    with TestClient(create_app()) as client:
        task = _completed_task(client)
        client.post(
            "/api/v1/learning/activity/reading",
            json={"document_id": "growth-doc", "page": 1, "char_count": 420},
        )

        first = client.get("/api/v1/growth/dashboard?range=30")
        assert first.status_code == 200, first.text
        first_data = first.json()
        second = client.get("/api/v1/growth/dashboard?range=30").json()

        events = client.get("/api/v1/growth/events?preset=all&limit=100").json()

    assert first_data["metrics"]["tasks_completed"] >= 1
    assert first_data["metrics"]["reading_documents"] >= 1
    assert first_data["metrics"]["active_days"] >= 1
    assert any(item["source_record_id"] == task["id"] for item in events["items"])
    assert second["level"]["xp"] == first_data["level"]["xp"]
    assert second["metrics"]["tasks_completed"] == first_data["metrics"]["tasks_completed"]
    assert [item["occurred_at"] for item in events["items"]] == sorted(
        [item["occurred_at"] for item in events["items"]],
        reverse=True,
    )


def test_practice_repair_goal_achievement_and_calendar() -> None:
    today = date.fromisoformat(local_date(None))
    range_start = (today - timedelta(days=30)).isoformat()
    range_end = today.isoformat()
    with TestClient(create_app()) as client:
        imported = client.post(
            "/api/v1/exam/bank/questions",
            json={
                "kind": "wrong",
                "question_text": "独立事件的定义是什么？",
                "reference_answer": "联合概率等于边缘概率乘积",
                "analysis": "P(AB)=P(A)P(B)",
                "knowledge_points": ["独立事件"],
            },
        ).json()
        question_id = imported["question"]["id"]
        client.post(
            "/api/v1/exam/attempts",
            json={
                "question_id": question_id,
                "answer_text": "不知道",
                "is_correct": False,
                "event_id": "growth-wrong-attempt",
            },
        )
        client.post(
            "/api/v1/exam/attempts",
            json={
                "question_id": question_id,
                "answer_text": "联合概率等于边缘概率乘积",
                "is_correct": True,
                "event_id": "growth-correct-attempt",
            },
        )

        goal = client.post(
            "/api/v1/growth/goals",
            json={
                "title": "本周修复 1 道错题",
                "metric": "mistakes_fixed",
                "period_type": "custom",
                "range_start": range_start,
                "range_end": range_end,
                "target_value": 1,
            },
        )
        dashboard = client.get("/api/v1/growth/dashboard").json()
        achievements = client.get("/api/v1/growth/achievements").json()
        goals = client.get("/api/v1/growth/goals").json()
        calendar = client.get("/api/v1/growth/calendar?year=2026").json()
        capabilities = client.get("/api/v1/growth/capabilities").json()

    assert goal.status_code == 200, goal.text
    assert dashboard["metrics"]["mistakes_fixed"] >= 1
    assert any(item["achievement_key"] == "mistake_fixer" for item in achievements["items"] if item["unlocked"])
    assert any(item["status"] == "completed" for item in goals["items"])
    assert calendar["active_days"] >= 1
    assert any(
        point["name"] == "独立事件"
        for subject in capabilities["subjects"]
        for point in subject["points"]
    )


def test_portfolio_references_and_report_export() -> None:
    with TestClient(create_app()) as client:
        course = client.post(
            "/api/v1/learning/courses",
            json={"name": "数据结构", "weekday": 2},
        ).json()
        material = client.post(
            f"/api/v1/learning/courses/{course['id']}/materials",
            json={"title": "图算法复习笔记", "content": "Dijkstra 用于非负权图。"},
        )
        assert material.status_code == 200, material.text
        portfolio = client.get("/api/v1/growth/portfolio").json()
        candidate = next(
            item
            for item in portfolio["candidates"]
            if item["source_record_id"] == material.json()["id"]
        )
        added = client.post(
            "/api/v1/growth/portfolio",
            json={
                "source_module": candidate["source_module"],
                "source_record_id": candidate["source_record_id"],
                "description": "课程学习成果引用",
            },
        )
        assert added.status_code == 200, added.text
        updated = client.patch(
            f"/api/v1/growth/portfolio/{added.json()['id']}",
            json={"is_favorite": True, "is_pinned": True},
        )
        report = client.post(
            "/api/v1/growth/reports/generate",
            json={
                "report_type": "custom",
                "start": "2026-11-20",
                "end": "2026-12-05",
                "title": "阶段学习证据报告",
            },
        )
        assert report.status_code == 200, report.text
        exported = client.post(
            f"/api/v1/growth/reports/{report.json()['id']}/export",
            json={"format": "pdf"},
        )
        materials_after = client.get(
            f"/api/v1/learning/courses/{course['id']}/materials"
        ).json()
        removed = client.delete(f"/api/v1/growth/portfolio/{added.json()['id']}")
        materials_final = client.get(
            f"/api/v1/learning/courses/{course['id']}/materials"
        ).json()

    assert updated.status_code == 200
    assert updated.json()["is_favorite"] == 1
    assert exported.status_code == 200, exported.text
    assert base64.b64decode(exported.json()["content_base64"]).startswith(b"%PDF")
    assert materials_after["items"]
    assert removed.status_code == 200
    assert materials_final["items"]


def test_two_guests_are_isolated_and_concurrent_refresh_does_not_duplicate_xp() -> None:
    app = create_app()
    with TestClient(app) as first, TestClient(app, cookies={}) as second:
        task = _completed_task(first, "用户 A 的私有任务")

        def refresh() -> dict:
            response = first.get("/api/v1/growth/dashboard")
            assert response.status_code == 200, response.text
            return response.json()

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: refresh(), range(4)))
        final_dashboard = first.get("/api/v1/growth/dashboard").json()
        recheck_dashboard = first.get("/api/v1/growth/dashboard").json()
        first_events = first.get("/api/v1/growth/events?preset=all&limit=100").json()
        task_event_id = next(
            item["id"]
            for item in first_events["items"]
            if item["source_record_id"] == task["id"]
        )
        task_xp = [
            item
            for item in first.get("/api/v1/growth/achievements").json()["xp_transactions"]
            if item["event_id"] == task_event_id
        ]
        second_dashboard = second.get("/api/v1/growth/dashboard").json()
        second_events = second.get("/api/v1/growth/events?preset=all&limit=100").json()
        forbidden = second.get(f"/api/v1/growth/events/{first_events['items'][0]['id']}")

    task_events = [
        item for item in first_events["items"] if item["source_record_id"] == task["id"]
    ]
    assert len(task_events) == 1
    assert len(task_xp) == 1
    assert task_xp[0]["amount"] == 10
    assert all(item["level"]["xp"] <= final_dashboard["level"]["xp"] for item in results)
    assert recheck_dashboard["level"]["xp"] == final_dashboard["level"]["xp"]
    assert any(item["source_record_id"] == task["id"] for item in first_events["items"])
    assert second_dashboard["metrics"]["tasks_completed"] == 0
    assert all(item["source_record_id"] != task["id"] for item in second_events["items"])
    assert forbidden.status_code == 404


def test_deleting_source_removes_it_from_counts_and_reverses_xp() -> None:
    with TestClient(create_app()) as client:
        task = _completed_task(client, "准备删除的任务")
        before = client.get("/api/v1/growth/dashboard").json()
        deleted = client.delete(f"/api/v1/learning/tasks/{task['id']}")
        after = client.get("/api/v1/growth/dashboard").json()
        events = client.get("/api/v1/growth/events?preset=all&limit=100").json()

    assert deleted.status_code == 200
    assert after["metrics"]["tasks_completed"] == before["metrics"]["tasks_completed"] - 1
    assert after["level"]["xp"] < before["level"]["xp"]
    matching = next(
        item for item in events["items"] if item["source_record_id"] == task["id"]
    )
    assert matching["source_deleted"] is True


def test_timezone_boundary_and_report_docx_export() -> None:
    from app.growth.store import local_date

    assert local_date("2026-12-31T16:30:00+00:00") == "2027-01-01"
    assert local_date("2026-01-01T15:59:00+00:00") == "2026-01-01"
    with TestClient(create_app()) as client:
        report = client.post(
            "/api/v1/growth/reports/generate",
            json={
                "report_type": "custom",
                "start": "2026-11-01",
                "end": "2026-11-30",
                "title": "跨月边界报告",
            },
        )
        assert report.status_code == 200, report.text
        exported = client.post(
            f"/api/v1/growth/reports/{report.json()['id']}/export",
            json={"format": "docx"},
        )

    assert exported.status_code == 200, exported.text
    assert base64.b64decode(exported.json()["content_base64"]).startswith(b"PK")
