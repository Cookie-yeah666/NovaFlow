from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def test_app_shell_hides_unfinished_module_entries_and_runtime_badge() -> None:
    with TestClient(create_app()) as client:
        page = client.get("/app").text
        styles = client.get("/static/styles.css").text

    assert 'data-view="data"' in page
    assert 'data-view="data" hidden' not in page
    assert "实验与数据处理" in page
    assert 'data-view="internships" hidden' in page
    assert ".desktop-runtime-chip" in styles
    assert "display: none !important;" in styles


def test_immersive_reader_covers_sidebar_and_keeps_annotation_column_readable() -> None:
    with TestClient(create_app()) as client:
        styles = client.get("/static/styles.css").text

    assert "body.is-immersive-open .sidebar" in styles
    assert "inset: 14px;" in styles
    assert "grid-template-columns: minmax(0, 1fr) minmax(280px, 320px);" in styles
    assert ".reader-layout.is-immersive .reader-library" in styles


def test_literature_uses_unified_model_settings_and_plain_language_tools() -> None:
    with TestClient(create_app()) as client:
        script = client.get("/static/features/literature/index.js").text
        app_script = client.get("/static/app.js").text

    assert "core().openModelSettings" in script
    assert "统一模型设置" in script
    assert "导出引用（BibTeX）" in script
    assert "导出引用（RIS）" in script
    assert "保存阅读进度" in script
    assert "核验来源与撤稿状态" in script
    assert "openModelSettings," in app_script


def test_ai_conversation_title_uses_longer_source_text() -> None:
    with TestClient(create_app()) as client:
        script = client.get("/static/app.js").text

    assert "question.slice(0, 28)" in script
    assert "joined.slice(0, 64)" in script
    assert ".slice(0, 64);" in script
    assert "slice(0, 36)" not in script
