from __future__ import annotations

import uuid
from pathlib import Path

from app.deps import get_container


def test_growth_dashboard_is_cached_until_invalidated(monkeypatch) -> None:
    service = get_container().growth
    owner = f"growth-cache-{uuid.uuid4().hex[:8]}"
    calls = {"count": 0}
    original = service.refresh

    def counted(owner_id: str):
        calls["count"] += 1
        return original(owner_id)

    monkeypatch.setattr(service, "refresh", counted)
    service.invalidate_dashboard(owner)

    first = service.dashboard(owner, range_key="30")
    second = service.dashboard(owner, range_key="30")
    assert first["range_end"] == second["range_end"]
    assert calls["count"] == 1

    service.invalidate_dashboard(owner)
    service.dashboard(owner, range_key="30")
    assert calls["count"] == 2


def test_dashboard_includes_site_usage_history_separate_from_study_events() -> None:
    container = get_container()
    owner = f"growth-site-{uuid.uuid4().hex[:8]}"
    container.learning_store.record_site_history(owner, "calendar", "计划日历")

    data = container.growth.dashboard(owner, range_key="30")

    assert data["site_history"][0]["view"] == "calendar"
    assert data["site_history"][0]["label"] == "计划日历"
    assert "event_type" not in data["site_history"][0]


def test_growth_navigation_and_overview_remove_low_frequency_sections() -> None:
    root = Path(__file__).resolve().parents[1]
    script = (root / "static" / "growth.js").read_text(encoding="utf-8")

    for removed in ("能力图谱", "成长目标", "我的作品集"):
        assert f"['capability', '{removed}']" not in script
        assert f"['goals', '{removed}']" not in script
        assert f"['portfolio', '{removed}']" not in script
    for removed in ("下一步学习建议", "正在进行的目标", "最近能力变化", "最近成长动态", "最近成长成果"):
        overview = script.split("function renderOverview()", 1)[1].split("function renderRecommendationCard", 1)[0]
        assert removed not in overview
    assert "网站使用历史记录" in script
    assert "['focus_minutes', '专注分钟'], ['active', '活跃日']" in script
