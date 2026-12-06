from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_finance_workspace_assets_are_registered() -> None:
    html = (ROOT / "static" / "index.html").read_text("utf-8")
    assert "/static/features/life/finance/index.js" in html
    assert "/static/features/life/finance/finance.css" in html
    for view in (
        "overview",
        "budget",
        "accounts",
        "transactions",
        "automation",
        "reports",
        "tools",
    ):
        assert f"/static/features/life/finance/views/{view}.js" in html


def test_life_workspace_delegates_finance_to_native_module() -> None:
    source = (ROOT / "static" / "life.js").read_text("utf-8")
    assert "StudyForgeFinance?.mount" in source
    assert "StudyForgeFinance?.render" in source


def test_finance_assets_use_real_api_only() -> None:
    source = (ROOT / "static" / "features" / "life" / "finance" / "index.js").read_text(
        "utf-8"
    )
    assert "/api/v1/finance" in (
        ROOT / "static" / "features" / "life" / "finance" / "api.js"
    ).read_text("utf-8")
    assert "Math.random" not in source
