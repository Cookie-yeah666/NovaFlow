import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_shell_loads_local_native_watch_assets() -> None:
    shell = (ROOT / "static" / "index.html").read_text(encoding="utf-8")

    assert "/static/features/watch/watch.css" in shell
    assert "/static/features/watch/watch-data.js" in shell
    assert "/static/features/watch/index.js" in shell
    assert "cdn.jsdelivr.net" not in shell


def test_shell_does_not_load_the_same_script_twice() -> None:
    shell = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r'<script[^>]+src="([^"]+)"', shell)

    assert len(scripts) == len(set(scripts))
    assert scripts.count("/static/vendor/mpegts/mpegts.js") == 1
    assert (
        scripts.count("/static/features/watch/live-transport.js?v=20261205-1")
        == 1
    )


def test_life_workspace_delegates_shows_to_native_watch_module() -> None:
    life = (ROOT / "static" / "life.js").read_text(encoding="utf-8")

    assert "window.StudyForgeWatch" in life
    assert 'data-life-form="show"' not in life


def test_native_watch_shell_has_search_results_detail_and_onboarding() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )
    adapter = (ROOT / "static" / "features" / "watch" / "watch-data.js").read_text(
        encoding="utf-8"
    )

    for selector in (
        "data-watch-search",
        "data-watch-results",
        "data-watch-card",
        "data-watch-detail",
        "data-watch-sources",
    ):
        assert selector in script
    assert "NATIVE_BASE = '/api/v1/life/watch'" in adapter
    assert "/subscriptions" in adapter
    assert "未配置点播源" in script


def test_native_watch_uses_novaflow_visual_language_and_mobile_rules() -> None:
    css = (ROOT / "static" / "features" / "watch" / "watch.css").read_text(
        encoding="utf-8"
    )

    assert "--watch-paper" in css
    assert "@media (max-width: 760px)" in css
    assert ".watch-card-grid" in css
    assert "min-width: 0" in css


def test_native_watch_loads_local_hls_and_exposes_player_history_live_views() -> None:
    shell = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )
    adapter = (ROOT / "static" / "features" / "watch" / "watch-data.js").read_text(
        encoding="utf-8"
    )

    assert "/static/vendor/hls/hls.min.js" in shell
    assert (ROOT / "static" / "vendor" / "hls" / "hls.min.js").is_file()
    assert "data-watch-video" in script
    assert "data-watch-history" in script
    assert "data-watch-live" in script
    assert "data-watch-switch-source" in script
    assert "saveProgress" in adapter
    assert "indexedDB.open" in adapter


def test_native_watch_loads_local_http_flv_player() -> None:
    shell = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "/static/vendor/mpegts/mpegts.js" in shell
    assert (ROOT / "static" / "vendor" / "mpegts" / "mpegts.js").is_file()
    assert "window.mpegts" in script
    assert "NovaWatchLiveTransport" in script


def test_native_watch_has_static_only_pwa() -> None:
    shell = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    manifest = (ROOT / "static" / "watch-manifest.webmanifest").read_text(
        encoding="utf-8"
    )
    worker = (ROOT / "static" / "watch-sw.js").read_text(encoding="utf-8")
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert 'rel="manifest" href="/static/watch-manifest.webmanifest"' in shell
    assert "/watch-sw.js" in script
    assert '"name": "NovaFlow 追剧"' in manifest
    assert "/static/features/watch/watch.css" in worker
    assert "/api/v1/life/watch" not in worker


def test_native_player_has_direct_to_proxy_fallback_and_episode_navigation() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "/api/v1/life/watch/proxy?url=" in script
    assert "Hls" in script
    assert "data-watch-prev-episode" in script
    assert "data-watch-next-episode" in script
    assert "autoplayNext" in script


def test_watch_ui_uses_account_scoped_state_api() -> None:
    adapter = (ROOT / "static" / "features" / "watch" / "watch-data.js").read_text(
        encoding="utf-8"
    )
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    for method in (
        "state",
        "saveSource",
        "updateSource",
        "deleteSource",
        "importLocal",
        "clearHistory",
        "saveLiveFavorite",
    ):
        assert method in adapter
    assert "data.state()" in script
    assert "/api/v1/life/watch" in adapter


def test_watch_ui_uses_only_native_runtime_endpoints() -> None:
    adapter = (ROOT / "static" / "features" / "watch" / "watch-data.js").read_text(
        encoding="utf-8"
    )
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "/backend/" not in adapter
    assert "NATIVE_BASE = '/api/v1/life/watch'" in adapter
    assert "/recommendations?" in adapter
    assert "nativeRequest('/subscriptions" in adapter
    assert "/api/v1/life/watch/proxy?url=" in script
    assert "/api/proxy?url=" not in script


def test_watch_search_uses_native_ndjson_stream() -> None:
    adapter = (ROOT / "static" / "features" / "watch" / "watch-data.js").read_text(
        encoding="utf-8"
    )
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "/search/stream" in adapter
    assert "searchStream" in adapter
    assert "data.searchStream" in script
    assert "text/event-stream" not in adapter


def test_search_history_uses_account_state_instead_of_browser_only_storage() -> None:
    adapter = (ROOT / "static" / "features" / "watch" / "watch-data.js").read_text(
        encoding="utf-8"
    )
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "nativeRequest('/search/history')" in adapter
    assert "data-watch-search-history" in script
    assert "data.searchHistory()" in script


def test_source_manager_supports_edit_batch_stats_and_config_transfer() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    for marker in (
        "data-watch-source-edit",
        "data-watch-source-bulk",
        "subscription-stats",
        "data-watch-config-export",
        "data-watch-config-import",
        "data-watch-migrate-legacy",
        "data-watch-action=\"refresh-subscription\"",
    ):
        assert marker in script


def test_watch_product_surface_has_recommendations_favorites_theme_about_and_pwa() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )
    shell = (ROOT / "static" / "index.html").read_text(encoding="utf-8")

    for marker in (
        "data-watch-recommendation-source",
        "'favorites', '收藏'",
        "data-watch-theme",
        "data-watch-about",
        "data-watch-image-mode",
        "customImageProxy",
    ):
        assert marker in script
    assert "/static/watch-manifest.webmanifest" in shell
    assert (ROOT / "static" / "watch-sw.js").is_file()


def test_image_mode_changes_actual_rendered_image_urls() -> None:
    shell = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "/static/features/watch/image-url.js" in shell
    assert "imageUrl(item.cover" in script or "imageUrl(item.pic" in script
    assert "data.proxiedImage(item.cover)" not in script


def test_download_ui_exposes_progress_speed_pause_and_cancel() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    for marker in (
        "data-watch-download-pause",
        "data-watch-download-cancel",
        "createDownloadController",
        "bytesPerSecond",
        "skipSegments: state.skipMark?.segments",
        "adFilter: state.adFilter",
    ):
        assert marker in script


def test_live_epg_renders_program_timeline_and_progress() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "data-watch-epg-timeline" in script
    assert "program.progress" in script
    assert "program.start" in script


def test_watch_favorites_preserve_copyable_share_text() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "data-watch-favorite-share" in script
    assert "data-watch-detail-share" in script
    assert "buildShareText" in script
    assert "navigator.clipboard" in script


def test_custom_douban_categories_can_be_saved_and_applied() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )
    adapter = (ROOT / "static" / "features" / "watch" / "watch-data.js").read_text(
        encoding="utf-8"
    )

    assert "data-watch-category-form" in script
    assert "data-watch-category-index" in script
    assert "douban_categories" in script
    assert "options.tag" in adapter


def test_deleted_point_and_live_sources_can_be_restored() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    assert "data-watch-source-undo" in script
    assert "data-watch-live-undo" in script
    assert "restoreSource" in script


def test_live_sources_support_edit_toggle_and_batch_controls() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )

    for marker in (
        "data-watch-live-toggle",
        "data-watch-live-edit",
        "data-watch-live-bulk",
    ):
        assert marker in script


def test_due_subscriptions_refresh_automatically_but_pause_after_failures() -> None:
    script = (ROOT / "static" / "features" / "watch" / "index.js").read_text(
        encoding="utf-8"
    )
    adapter = (ROOT / "static" / "features" / "watch" / "watch-data.js").read_text(
        encoding="utf-8"
    )

    assert "refreshDueSubscriptions" in script
    assert "fail_streak" in script
    assert "refresh_days" in script
    assert "syncSubscription" in adapter
