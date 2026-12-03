from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main_module
from app.config import Settings
from app.main import create_app


ROOT = Path(__file__).resolve().parents[1]


def test_hidden_feature_shell_is_present_but_not_visible() -> None:
    page = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

    assert 'id="internship-opportunity-category"' not in page
    internship_script = (
        ROOT / "static" / "features" / "internships" / "index.js"
    ).read_text(encoding="utf-8")
    assert 'id="internship-opportunity-category"' in internship_script
    assert 'data-view="internships"' in page
    assert "internships.hub" in script
    assert "StudyForgeInternships" in script
    assert "data-first-run-guide" in internship_script
    assert "data-preferences-form" in internship_script
    assert "data-clear-intent" in internship_script
    assert "data-load-more" in internship_script


def test_internship_assets_are_served() -> None:
    with TestClient(create_app()) as client:
        script = client.get("/static/features/internships/index.js")
        styles = client.get("/static/features/internships/internships.css")

    assert script.status_code == 200
    assert styles.status_code == 200


def test_p0_navigation_does_not_expose_application_board() -> None:
    script = (ROOT / "static" / "features" / "internships" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "发现" in script
    assert "收藏" in script
    assert 'data-internship-tab="applications"' not in script


def test_disabled_feature_does_not_mount_api_routes(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: Settings(internship_hub_enabled=False),
    )
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/internships/categories")

    assert response.status_code == 404


def test_startup_checks_stale_sync_even_when_web_server_is_running() -> None:
    script = (ROOT / "START_NOVAFLOW.bat").read_text(encoding="utf-8")

    worker_index = script.index("app.internships.worker")
    listener_check = script.index('findstr /r /c:"127.0.0.1:8100')
    assert worker_index < listener_check
    assert "--loop" in script
