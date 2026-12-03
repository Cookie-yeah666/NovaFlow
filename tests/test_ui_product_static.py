from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_today_copy_and_controls_match_task_book() -> None:
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

    assert "开启一段专注" in script
    assert "预计 ${" not in script
    assert "下一步" not in script.split("function renderToday()", 1)[1].split("function projectConversationRows", 1)[0]
    assert "today-completed-filter" in script
    assert "today-course-card" in script
    assert "data-add-academic-note" in script


def test_review_plan_generation_and_decorative_rule_are_removed() -> None:
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    styles = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")

    assert "data-plan-exam" not in script
    assert "生成复习计划" not in script
    assert ".action-kicker::before" not in styles
    assert "rgba(201, 85, 60, 0.16) 47px 48px" not in styles
    assert "rgba(201, 85, 60, 0.14) 26px 27px" not in styles


def test_navigation_is_consolidated_to_account_settings_and_desktop() -> None:
    body = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

    assert "实习信息" not in body
    assert "const HIDDEN_WORKSPACES = new Set(['internships'])" in script
    assert "'data',\n  'career'" in script
    assert "renderInternships" not in script
    assert 'id="account-settings-button"' in body
    assert 'id="desktop-download-button"' in body
    assert 'id="workspace-settings-button"' not in body
    assert 'id="model-settings"' not in body
    assert 'id="profile-button"' not in body
    assert "data-account-section=\"profile\"" in script
    assert "data-account-section=\"workspace\"" in script
    assert "data-account-section=\"model\"" in script
    assert "账号与设置" in script
