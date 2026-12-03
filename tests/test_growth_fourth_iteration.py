from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.deps import get_container
from app.main import create_app


LOCAL_TZ = timezone(timedelta(hours=8))


def _practice(
    client: TestClient,
    point: str,
    correctness: list[bool],
) -> tuple[str, list[str]]:
    run = uuid.uuid4().hex[:8]
    question_ids: list[str] = []
    for index in range(len(correctness)):
        question = client.post(
            "/api/v1/exam/bank/questions",
            json={
                "kind": "wrong",
                "question_text": f"第四轮成长行动验证 {point} {run}-{index}",
                "reference_answer": "使用真实作答证据",
                "analysis": "页面打开和自述不能代替真实作答。",
                "knowledge_points": [point],
            },
        )
        assert question.status_code == 200, question.text
        question_ids.append(question.json()["question"]["id"])
    first_question_id = question_ids[0]
    attempt_ids: list[str] = []
    for index, correct in enumerate(correctness):
        event_id = f"growth4-{run}-{index}"
        response = client.post(
            "/api/v1/exam/attempts",
            json={
                "question_id": question_ids[index],
                "answer_text": "真实证据" if correct else "尚未掌握",
                "is_correct": correct,
                "event_id": event_id,
            },
        )
        assert response.status_code == 200, response.text
        attempt_ids.append(event_id)
    return first_question_id, attempt_ids


def _recommendations(client: TestClient, *, dismissed: bool = True) -> list[dict]:
    response = client.get(
        "/api/v1/growth/recommendations",
        params={"limit": 50, "include_dismissed": str(dismissed).lower()},
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _find_recommendation(
    client: TestClient,
    point: str,
    rule_type: str | None = None,
    *,
    dismissed: bool = True,
) -> dict:
    return next(
        item
        for item in _recommendations(client, dismissed=dismissed)
        if item["knowledge_point"] == point
        and (rule_type is None or item["rule_type"] == rule_type)
    )


def test_scenario_evidence_insufficient_is_stable_and_user_state_survives_refresh() -> None:
    with TestClient(create_app()) as client:
        point = f"第四轮证据不足-{uuid.uuid4().hex[:8]}"
        _practice(client, point, [False])

        first = _find_recommendation(client, point, "insufficient_samples")
        repeated = _find_recommendation(client, point, "insufficient_samples")
        same_point = [
            item
            for item in _recommendations(client)
            if item["knowledge_point"] == point
        ]
        ignored = client.patch(
            f"/api/v1/growth/recommendations/{first['id']}",
            json={"status": "ignored"},
        )
        default_after = _recommendations(client, dismissed=False)
        dismissed_after = _recommendations(client, dismissed=True)

    assert first["id"] == repeated["id"]
    assert first["evidence"]["sample_size"] == 1
    assert first["target_url"].startswith("#/practice")
    assert len({item["dedupe_key"] for item in same_point}) == len(same_point)
    assert ignored.status_code == 200, ignored.text
    assert ignored.json()["status"] == "ignored"
    assert all(item["id"] != first["id"] for item in default_after)
    preserved = next(item for item in dismissed_after if item["id"] == first["id"])
    assert preserved["status"] == "ignored"


def test_scenario_weak_point_action_completes_only_from_new_learning_evidence() -> None:
    with TestClient(create_app()) as client:
        point = f"第四轮薄弱知识点-{uuid.uuid4().hex[:8]}"
        question_id, _ = _practice(client, point, [False, False, False])
        recommendation = _find_recommendation(client, point, "low_accuracy")

        accepted = client.post(
            f"/api/v1/growth/recommendations/{recommendation['id']}/action"
        )
        assert accepted.status_code == 200, accepted.text
        action = accepted.json()
        pending = client.get("/api/v1/growth/actions").json()
        pending_item = next(item for item in pending["items"] if item["id"] == action["id"])
        assert pending_item["status"] == "in_progress"

        answer = client.post(
            "/api/v1/exam/attempts",
            json={
                "question_id": question_id,
                "answer_text": "这次有真实作答",
                "is_correct": True,
                "event_id": f"growth4-complete-{uuid.uuid4().hex[:8]}",
            },
        )
        assert answer.status_code == 200, answer.text
        completed = client.get("/api/v1/growth/actions").json()
        completed_item = next(item for item in completed["items"] if item["id"] == action["id"])
        capabilities = client.get("/api/v1/growth/capabilities").json()

    assert recommendation["evidence"]["sample_size"] == 3
    assert recommendation["evidence"]["correct_rate"] == 0
    assert completed_item["status"] == "completed"
    assert completed_item["completion_source"] == "learning_evidence"
    assert completed_item["completion_evidence"]["evidence_count"] >= 1
    assert completed_item["completion_evidence"]["latest_attempt"]["correct"] is True
    selected = next(
        item
        for item in capabilities["available_points"]
        if item["knowledge_point"] == point
    )
    assert selected["sample_size"] == 4


def test_scenario_goal_pause_resume_history_and_completion() -> None:
    with TestClient(create_app()) as client:
        point = f"第四轮目标执行-{uuid.uuid4().hex[:8]}"
        question_id, _ = _practice(client, point, [True, False, True])
        goal = client.post(
            "/api/v1/growth/goals",
            json={
                "title": f"稳定掌握 {point}",
                "metric": "knowledge_accuracy",
                "goal_kind": "knowledge_ability",
                "subject": "题库练习",
                "knowledge_point": point,
                "period_type": "custom",
                "range_start": (datetime.now(LOCAL_TZ).date() - timedelta(days=7)).isoformat(),
                "range_end": (datetime.now(LOCAL_TZ).date() + timedelta(days=14)).isoformat(),
                "target_value": 80,
                "capability_target": 80,
                "min_samples": 3,
            },
        )
        assert goal.status_code == 200, goal.text
        goal_id = goal.json()["id"]
        paused = client.patch(
            f"/api/v1/growth/goals/{goal_id}",
            json={"status": "paused"},
        )
        for index in range(2):
            response = client.post(
                "/api/v1/exam/attempts",
                json={
                    "question_id": question_id,
                    "answer_text": "真实作答",
                    "is_correct": True,
                    "event_id": f"growth4-goal-{uuid.uuid4().hex[:8]}-{index}",
                },
            )
            assert response.status_code == 200
        paused_goals = client.get("/api/v1/growth/goals").json()
        paused_item = next(item for item in paused_goals["items"] if item["id"] == goal_id)
        resumed = client.patch(
            f"/api/v1/growth/goals/{goal_id}",
            json={"status": "active"},
        )
        assert resumed.status_code == 200, resumed.text
        final_goals = client.get("/api/v1/growth/goals").json()
        final_item = next(item for item in final_goals["items"] if item["id"] == goal_id)
        history = client.get(f"/api/v1/growth/goals/{goal_id}/history")

    assert paused.status_code == 200, paused.text
    assert paused_item["execution_state"] == "paused"
    assert paused_item["status"] == "paused"
    assert final_item["status"] == "completed"
    assert final_item["execution_state"] == "capability_met"
    assert history.status_code == 200, history.text
    event_types = [item["event_type"] for item in history.json()["items"]]
    assert "created" in event_types
    assert "paused" in event_types
    assert "resumed" in event_types
    assert "completed" in event_types


def test_scenario_stage_review_real_data_and_confirmed_next_goal() -> None:
    with TestClient(create_app()) as client:
        point = f"第四轮阶段回顾-{uuid.uuid4().hex[:8]}"
        _practice(client, point, [False])
        client.post(
            "/api/v1/growth/self-assessments",
            json={
                "subject": "题库练习",
                "knowledge_point": point,
                "assessment": "learning",
                "note": "我知道还需要练习。",
            },
        )
        course = client.post(
            "/api/v1/learning/courses",
            json={"name": f"第四轮课程-{point}", "weekday": 3},
        ).json()
        material = client.post(
            f"/api/v1/learning/courses/{course['id']}/materials",
            json={"title": "阶段回顾成果", "content": "真实课程材料"},
        ).json()
        added = client.post(
            "/api/v1/growth/portfolio",
            json={
                "source_module": "learning_course_materials",
                "source_record_id": material["id"],
            },
        )
        assert added.status_code == 200, added.text
        report = client.post(
            "/api/v1/growth/reports/generate",
            json={
                "report_type": "last_30_days",
                "title": "第四轮阶段成长回顾",
            },
        )
        assert report.status_code == 200, report.text
        report_data = report.json()
        candidate = report_data["stats"]["next_goal_candidates"][0]
        confirmed = client.post(
            "/api/v1/growth/goals",
            json={
                "title": f"下一阶段补强 {candidate['knowledge_point']}",
                "metric": "knowledge_accuracy",
                "goal_kind": "knowledge_ability",
                "subject": candidate["subject"],
                "knowledge_point": candidate["knowledge_point"],
                "period_type": "custom",
                "range_start": datetime.now(LOCAL_TZ).date().isoformat(),
                "range_end": (datetime.now(LOCAL_TZ).date() + timedelta(days=30)).isoformat(),
                "target_value": candidate["suggested_capability_target"],
                "capability_target": candidate["suggested_capability_target"],
                "min_samples": candidate["suggested_min_samples"],
            },
        )

    stats = report_data["stats"]
    assert stats["metrics"]["exercises_completed"] >= 1
    assert stats["capability_changes"]
    assert stats["self_assessments"]
    assert stats["portfolio_additions"]
    assert stats["system_vs_self"]
    assert "系统能力变化（不含用户自评）" in report_data["markdown"]
    assert "用户自评记录（系统外）" in report_data["markdown"]
    assert candidate["knowledge_point"] == point
    assert confirmed.status_code == 200, confirmed.text


def test_scenario_owner_scope_deleted_source_and_historical_traceability() -> None:
    app = create_app()
    with TestClient(app) as first, TestClient(app, cookies={}) as second:
        point = f"第四轮隔离删除-{uuid.uuid4().hex[:8]}"
        question_id, _ = _practice(first, point, [False])
        recommendation = _find_recommendation(first, point, "insufficient_samples")
        action = first.post(
            f"/api/v1/growth/recommendations/{recommendation['id']}/action"
        )
        assert action.status_code == 200, action.text
        goal = first.post(
            "/api/v1/growth/goals",
            json={
                "title": f"隔离目标 {point}",
                "metric": "knowledge_accuracy",
                "goal_kind": "knowledge_ability",
                "subject": "题库练习",
                "knowledge_point": point,
                "period_type": "custom",
                "range_start": datetime.now(LOCAL_TZ).date().isoformat(),
                "range_end": (datetime.now(LOCAL_TZ).date() + timedelta(days=7)).isoformat(),
                "target_value": 85,
                "capability_target": 85,
                "min_samples": 3,
            },
        ).json()

        second_items = _recommendations(second, dismissed=True)
        forbidden_patch = second.patch(
            f"/api/v1/growth/recommendations/{recommendation['id']}",
            json={"status": "ignored"},
        )
        forbidden_history = second.get(
            f"/api/v1/growth/goals/{goal['id']}/history"
        )
        deleted = first.delete(f"/api/v1/exam/bank/questions/{question_id}")
        assert deleted.status_code == 200, deleted.text
        first.get("/api/v1/growth/dashboard")
        after_caps = first.get("/api/v1/growth/capabilities").json()
        current_after_delete = first.get(
            "/api/v1/growth/recommendations",
            params={"limit": 50, "include_dismissed": "true"},
        ).json()["items"]
        trace = first.get(
            "/api/v1/growth/recommendations",
            params={
                "limit": 50,
                "include_dismissed": "true",
                "include_obsolete": "true",
            },
        ).json()["items"]

    assert all(item["knowledge_point"] != point for item in second_items)
    assert forbidden_patch.status_code == 404
    assert forbidden_history.status_code == 404
    assert all(
        item["knowledge_point"] != point
        for item in after_caps["available_points"]
    )
    assert all(item["id"] != recommendation["id"] for item in current_after_delete)
    historical = next(item for item in trace if item["id"] == recommendation["id"])
    assert historical["knowledge_point"] == point
    assert historical["evidence"]["sample_size"] == 1


def test_scenario_idempotent_multiple_suggestions_and_pagination() -> None:
    with TestClient(create_app()) as client:
        for index in range(3):
            point = f"第四轮多建议-{uuid.uuid4().hex[:8]}-{index}"
            _practice(client, point, [False])
        snapshots = [
            client.get(
                "/api/v1/growth/recommendations",
                params={"limit": 50, "include_dismissed": "true"},
            ).json()["items"]
            for _ in range(4)
        ]
        page_one = client.get(
            "/api/v1/growth/recommendations",
            params={"limit": 1, "offset": 0, "include_dismissed": "true"},
        ).json()
        page_two = client.get(
            "/api/v1/growth/recommendations",
            params={"limit": 1, "offset": 1, "include_dismissed": "true"},
        ).json()

    ids = [[item["id"] for item in snapshot] for snapshot in snapshots]
    assert all(item_ids == ids[0] for item_ids in ids[1:])
    assert len(ids[0]) == len(set(ids[0]))
    assert all(
        len({item["dedupe_key"] for item in snapshot}) == len(snapshot)
        for snapshot in snapshots
    )
    assert len(page_one["items"]) == 1
    assert len(page_two["items"]) == 1
    assert page_one["items"][0]["id"] != page_two["items"][0]["id"]


def test_declining_accuracy_rule_requires_two_real_windows() -> None:
    with TestClient(create_app()) as client:
        point = f"第四轮准确率下降-{uuid.uuid4().hex[:8]}"
        _, attempt_ids = _practice(client, point, [True, True, True, False, False, False])
        settings = get_container().settings
        now = datetime.now(timezone.utc)
        with sqlite3.connect(settings.exams_db_path) as db:
            for index, attempt_id in enumerate(attempt_ids[:3]):
                db.execute(
                    "UPDATE exam_attempt_events SET created_at = ? WHERE id = ?",
                    ((now - timedelta(days=20 - index)).isoformat(), attempt_id),
                )
            for index, attempt_id in enumerate(attempt_ids[3:]):
                db.execute(
                    "UPDATE exam_attempt_events SET created_at = ? WHERE id = ?",
                    ((now - timedelta(days=2 - min(index, 1))).isoformat(), attempt_id),
                )
        declining = _find_recommendation(
            client,
            point,
            "declining_accuracy",
            dismissed=True,
        )

    assert declining["evidence"]["recent_sample_size"] == 3
    assert declining["evidence"]["previous_sample_size"] == 3
    assert declining["evidence"]["recent_correct_rate"] < declining["evidence"]["previous_correct_rate"]
    assert declining["evidence"]["recent_correct_rate"] <= 15
