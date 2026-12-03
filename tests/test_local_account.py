from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import reset_settings_cache
from app.deps import reset_container
from app.main import create_app


def test_seeded_account_login_profile_and_preferences_persist() -> None:
    with TestClient(create_app()) as client:
        bad = client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "wrong"},
        )
        login = client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "740591"},
        )
        me = client.get("/api/v1/experience/me")
        updated = client.patch(
            "/api/v1/experience/me",
            json={"display_name": "陈昱麒", "major": "计算机科学与技术"},
        )
        preferences = client.put(
            "/api/v1/experience/preferences",
            json={
                "visible_workspaces": ["today", "calendar", "practice", "career"],
                "workspace_order": ["today", "practice", "calendar", "career"],
                "today_layout": {
                    "focus_action": {
                        "visible": True,
                        "order": 1,
                        "width": 3,
                        "height": 1,
                    }
                },
                "view_copy": {
                    "calendar": {
                        "title": "我的学习周",
                        "subtitle": "只保留今天要看的内容",
                        "title_visible": True,
                        "subtitle_visible": False,
                    }
                },
                "hidden_example_courses": ["course-dl"],
                "exam_countdown_mode": "all",
            },
        )
        reloaded = client.get("/api/v1/experience/preferences")

    assert bad.status_code == 401
    assert login.status_code == 200
    assert login.json()["student_id"] == "2527405091"
    assert me.json()["anonymous"] is False
    assert updated.json()["major"] == "计算机科学与技术"
    assert preferences.status_code == 200
    assert reloaded.json()["visible_workspaces"] == ["today", "calendar", "practice", "career"]
    assert reloaded.json()["workspace_order"][:4] == ["today", "practice", "calendar", "career"]
    assert reloaded.json()["today_layout"]["focus_action"]["width"] == 3
    assert reloaded.json()["view_copy"]["calendar"]["title"] == "我的学习周"
    assert reloaded.json()["hidden_example_courses"] == ["course-dl"]
    assert reloaded.json()["exam_countdown_mode"] == "all"


def test_logged_in_wrong_book_survives_reload() -> None:
    with TestClient(create_app()) as client:
        client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "740591"},
        )
        created = client.post(
            "/api/v1/learning/libraries",
            json={"name": "持久化错题本", "subject": "数学"},
        )
        reloaded = client.get("/api/v1/learning/libraries")

    assert created.status_code == 200
    assert any(item["name"] == "持久化错题本" for item in reloaded.json()["items"])


def test_first_run_local_setup_creates_one_non_shared_account(
    tmp_path,
    monkeypatch,
) -> None:
    from app.main import reset_account_store

    with monkeypatch.context() as patch:
        patch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / "desktop-data"))
        patch.delenv("STUDYFORGE_LOCAL_DEMO_STUDENT_ID", raising=False)
        patch.delenv("STUDYFORGE_LOCAL_DEMO_PASSWORD", raising=False)
        patch.delenv("STUDYFORGE_LOCAL_DEMO_DISPLAY_NAME", raising=False)
        reset_account_store()
        reset_container()
        reset_settings_cache()
        try:
            with TestClient(create_app()) as client:
                status = client.get("/api/v1/experience/setup-status")
                created = client.post(
                    "/api/v1/experience/setup",
                    json={
                        "student_id": "local-learner",
                        "password": "local-password-2026",
                        "display_name": "本机学习者",
                    },
                )
                completed = client.get("/api/v1/experience/setup-status")
                duplicate = client.post(
                    "/api/v1/experience/setup",
                    json={
                        "student_id": "another-user",
                        "password": "another-password-2026",
                        "display_name": "另一个用户",
                    },
                )
                me = client.get("/api/v1/experience/me")

            assert status.json() == {"allowed": True, "required": True}
            assert created.status_code == 200
            assert created.json()["display_name"] == "本机学习者"
            assert completed.json() == {"allowed": True, "required": False}
            assert duplicate.status_code == 409
            assert me.json()["display_name"] == "本机学习者"
        finally:
            reset_account_store()
            reset_container()
            reset_settings_cache()
    reset_account_store()
    reset_container()
    reset_settings_cache()
