from fastapi.testclient import TestClient

from app.main import create_app


def test_focus_session_records_preset_and_actual_minutes() -> None:
    with TestClient(create_app()) as client:
        client.post(
            "/api/v1/demo/focus/start",
            json={"task_title": "完成注意力讲义", "planned_minutes": 25},
        )
        stopped = client.post(
            "/api/v1/demo/focus/stop",
            json={"elapsed_seconds": 1500},
        ).json()
        history = client.get("/api/v1/demo/bootstrap").json()["focus_history"]

    assert stopped["added_minutes"] == 25
    assert history[0]["task"] == "完成注意力讲义"
    assert history[0]["planned_minutes"] == 25
    assert history[0]["actual_minutes"] == 25
    assert history[0]["phase"] == "focus"
