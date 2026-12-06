from __future__ import annotations

from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.finance.reports import (
    BreakdownRow,
    report_cash_flow,
    report_net_worth,
    report_spending,
)
from app.main import create_app


def _client(owner: str) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        user_id=owner,
        username=owner,
        name=owner,
        role="student",
        anonymous=False,
    )
    return TestClient(app)


def _tx(
    amount: int,
    occurred_on: str = "2026-12-05",
    *,
    transfer: str = "",
    category_group: str = "日常",
    category: str = "餐饮",
) -> dict:
    return {
        "amount_minor": amount,
        "occurred_on": occurred_on,
        "transfer_group_id": transfer,
        "category_group": category_group,
        "category": category,
        "payee": "食堂",
    }


def test_cash_flow_excludes_transfers() -> None:
    points = report_cash_flow(
        [
            _tx(100000, category_group="收入", category="兼职"),
            _tx(-2850),
            _tx(-50000, transfer="transfer-1"),
            _tx(50000, transfer="transfer-1"),
        ],
        date(2026, 12, 1),
        date(2026, 12, 31),
        "month",
    )

    assert points[0].income_minor == 100000
    assert points[0].expense_minor == 2850
    assert points[0].net_minor == 97150


def test_spending_groups_by_category_group() -> None:
    rows = report_spending(
        [_tx(-2000), _tx(-850), _tx(1000, category_group="收入")],
        {},
        "category_group",
    )
    assert rows == [BreakdownRow(key="日常", amount_minor=2850)]


def test_net_worth_uses_account_opening_and_period_transactions() -> None:
    points = report_net_worth(
        [_tx(-2850, "2026-12-15")],
        [
            {"id": "cash", "name": "现金", "opening_minor": 100000, "on_budget": True},
            {"id": "loan", "name": "贷款", "opening_minor": -50000, "on_budget": False},
        ],
        date(2026, 12, 31),
    )
    assert points[-1].balance_minor == 47150


def test_saved_report_crud_and_summary_api() -> None:
    owner = f"report-{uuid4().hex[:8]}"
    with _client(owner) as client:
        budget = client.post(
            "/api/v1/finance/budgets",
            json={"name": "报表账本"},
        ).json()
        report = client.post(
            "/api/v1/finance/reports",
            json={
                "budget_id": budget["id"],
                "name": "本月分类",
                "report_type": "spending",
                "config": {
                    "start_on": "2026-12-01",
                    "end_on": "2026-12-31",
                    "group_by": "category",
                },
            },
        )
        assert report.status_code == 200, report.text
        report_id = report.json()["id"]
        assert len(
            client.get(
                f"/api/v1/finance/reports?budget_id={budget['id']}"
            ).json()["items"]
        ) == 1
        summary = client.get(
            "/api/v1/finance/reports/summary",
            params={
                "budget_id": budget["id"],
                "start_on": "2026-12-01",
                "end_on": "2026-12-31",
            },
        )
        assert summary.status_code == 200, summary.text
        assert summary.json()["cash_flow"][0]["income_minor"] == 0
        assert client.delete(
            f"/api/v1/finance/reports/{report_id}"
        ).status_code == 200
