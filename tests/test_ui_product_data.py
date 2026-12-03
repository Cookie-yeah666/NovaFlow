from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.config import get_settings
from app.deps import get_container
from app.learning.store import LearningStore
from app.main import create_app


LOCAL_TZ = ZoneInfo("Asia/Shanghai")


def _insert_focus(
    store: LearningStore,
    owner_id: str,
    *,
    local_start: datetime,
    actual_min: int,
    completed: bool = True,
) -> str:
    focus_id = f"focus-{uuid.uuid4().hex[:10]}"
    started = local_start.astimezone(timezone.utc).isoformat(timespec="seconds")
    ended = (
        local_start + timedelta(minutes=actual_min)
    ).astimezone(timezone.utc).isoformat(timespec="seconds")
    with store._connect() as db:
        db.execute(
            """
            INSERT INTO learning_focus
                (id, owner_id, task_id, mode, planned_min, started_at,
                 ended_at, actual_min, completed)
            VALUES (?, ?, NULL, 'pomodoro', ?, ?, ?, ?, ?)
            """,
            (
                focus_id,
                owner_id,
                actual_min,
                started,
                ended,
                actual_min,
                int(completed),
            ),
        )
    return focus_id


def test_focus_today_uses_local_start_date_across_midnight() -> None:
    store = LearningStore(get_settings().learning_db_path)
    owner = f"focus-local-{uuid.uuid4().hex[:8]}"
    target = date(2026, 11, 28)
    _insert_focus(
        store,
        owner,
        local_start=datetime.combine(
            target - timedelta(days=1),
            time(23, 50),
            LOCAL_TZ,
        ),
        actual_min=8,
    )
    _insert_focus(
        store,
        owner,
        local_start=datetime.combine(target, time(0, 10), LOCAL_TZ),
        actual_min=7,
    )
    _insert_focus(
        store,
        owner,
        local_start=datetime.combine(target, time(23, 50), LOCAL_TZ),
        actual_min=15,
    )
    _insert_focus(
        store,
        owner,
        local_start=datetime.combine(target + timedelta(days=1), time(0, 5), LOCAL_TZ),
        actual_min=6,
    )

    assert store.focus_today_minutes(owner, today=target) == 22


def test_early_exit_counts_actual_minutes_but_not_completed_session_metric() -> None:
    store = LearningStore(get_settings().learning_db_path)
    owner = f"focus-exit-{uuid.uuid4().hex[:8]}"
    target = date(2026, 11, 28)
    focus_id = _insert_focus(
        store,
        owner,
        local_start=datetime.combine(target, time(10, 0), LOCAL_TZ),
        actual_min=3,
        completed=False,
    )

    assert store.focus_today_minutes(owner, today=target) == 3
    assert store.get_focus(focus_id, owner)["completed"] == 0


def test_task_risk_levels_follow_priority_and_due_date() -> None:
    with TestClient(create_app()) as client:
        login = client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "740591"},
        )
        assert login.status_code == 200
        today = date.today()
        created = client.post(
            "/api/v1/learning/tasks",
            json={
                "tasks": [
                    {
                        "title": "已逾期",
                        "duration_min": 20,
                        "priority": "low",
                        "start_date": (today - timedelta(days=2)).isoformat(),
                        "due_date": (today - timedelta(days=1)).isoformat(),
                    },
                    {
                        "title": "今天截止",
                        "duration_min": 20,
                        "priority": "medium",
                        "start_date": today.isoformat(),
                        "due_date": today.isoformat(),
                    },
                    {
                        "title": "本周关注",
                        "duration_min": 20,
                        "priority": "medium",
                        "start_date": today.isoformat(),
                        "due_date": (today + timedelta(days=3)).isoformat(),
                    },
                    {
                        "title": "时间较远",
                        "duration_min": 20,
                        "priority": "low",
                        "start_date": today.isoformat(),
                        "due_date": (today + timedelta(days=12)).isoformat(),
                    },
                ]
            },
        )
        assert created.status_code == 200, created.text
        items = client.get("/api/v1/learning/tasks").json()["items"]

    by_title = {item["title"]: item for item in items}
    assert by_title["已逾期"]["risk_level"] == "critical"
    assert by_title["今天截止"]["risk_level"] == "critical"
    assert by_title["本周关注"]["risk_level"] == "warning"
    assert by_title["时间较远"]["risk_level"] == "safe"


def test_site_history_is_persisted_and_separate_from_study_events() -> None:
    with TestClient(create_app()) as client:
        login = client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "740591"},
        )
        assert login.status_code == 200
        recorded = client.post(
            "/api/v1/learning/activity/site-view",
            json={"view": "calendar", "label": "计划日历"},
        )
        history = client.get("/api/v1/learning/activity/site-history")

    assert recorded.status_code == 200
    assert history.status_code == 200
    first = history.json()["items"][0]
    assert first["view"] == "calendar"
    assert first["label"] == "计划日历"
    assert "event_type" not in first
