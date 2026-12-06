from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


ROOT = Path(__file__).resolve().parents[1]


def test_pwa_manifest_and_service_worker_are_served_with_safe_mime_types() -> None:
    client = TestClient(app)

    manifest = client.get("/static/watch-manifest.webmanifest")
    worker = client.get("/watch-sw.js")

    assert manifest.status_code == 200
    assert "json" in manifest.headers["content-type"]
    assert manifest.json()["start_url"].startswith("/app#/life")
    assert worker.status_code == 200
    assert "javascript" in worker.headers["content-type"]


def test_watch_service_worker_precaches_only_existing_static_assets() -> None:
    worker = (ROOT / "static" / "watch-sw.js").read_text(encoding="utf-8")

    assert "url.pathname.startsWith('/static/')" in worker
    assert "/api/" not in worker
    for asset in (
        "/static/features/watch/index.js",
        "/static/vendor/hls/hls.min.js",
        "/static/vendor/mux/mux.min.js",
        "/static/vendor/mpegts/mpegts.js",
    ):
        assert asset in worker
        assert (ROOT / asset.removeprefix("/")).is_file()


def test_native_watch_has_no_iframe_or_remote_player_shell() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "<iframe" not in script
    assert "cdn.jsdelivr.net" not in script
    assert "NovaWatch" in script
