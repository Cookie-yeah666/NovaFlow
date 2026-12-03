from fastapi.testclient import TestClient

from app.main import create_app


def test_first_request_creates_anonymous_session() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/experience/me")

    assert response.status_code == 200
    assert response.json()["anonymous"] is True
    assert response.json()["user_id"]
    assert response.cookies.get("studyforge_sid")
    assert "Max-Age=31536000" in response.headers["set-cookie"]


def test_two_guests_receive_different_identities() -> None:
    app = create_app()
    with TestClient(app) as first, TestClient(app, cookies={}) as second:
        first_user = first.get("/api/v1/experience/me").json()
        second_user = second.get("/api/v1/experience/me").json()

    assert first_user["user_id"] != second_user["user_id"]


def test_reset_is_scoped_to_the_current_guest() -> None:
    app = create_app()
    with TestClient(app) as first, TestClient(app, cookies={}) as second:
        first_user = first.get("/api/v1/experience/me").json()
        second.get("/api/v1/experience/me")
        response = first.post("/api/v1/experience/reset")

    assert response.status_code == 200
    assert response.json()["owner_id"] == first_user["user_id"]
