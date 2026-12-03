from fastapi.testclient import TestClient

from app.main import create_app


def test_home_uses_independent_studyforge_brand() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "NovaFlow" in response.text
    assert "创新集成学习空间" in response.text
    assert "知行" not in response.text
    assert "校园事务" not in response.text


def test_health_identifies_studyforge() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["app"] == "NovaFlow · 学研闭环 Copilot"
    assert response.json()["status"] == "ok"
