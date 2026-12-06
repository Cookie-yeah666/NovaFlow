from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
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


def _scope(client: TestClient) -> dict[str, str]:
    budget = client.post(
        "/api/v1/finance/budgets",
        json={"name": "预算账本"},
    ).json()
    account = client.post(
        "/api/v1/finance/accounts",
        json={"budget_id": budget["id"], "name": "现金"},
    ).json()
    group = client.post(
        "/api/v1/finance/category-groups",
        json={"budget_id": budget["id"], "name": "日常", "kind": "expense"},
    ).json()
    category = client.post(
        "/api/v1/finance/categories",
        json={"budget_id": budget["id"], "group_id": group["id"], "name": "餐饮"},
    ).json()
    return {
        "budget": budget["id"],
        "account": account["id"],
        "group": group["id"],
        "category": category["id"],
    }


def test_budget_month_updates_allocation_and_computes_activity() -> None:
    owner = f"budget-api-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        updated = client.put(
            f"/api/v1/finance/budget-months/2026-12/categories/{scope['category']}",
            json={
                "budget_id": scope["budget"],
                "amount": "500.00",
            },
        )
        assert updated.status_code == 200, updated.text
        client.post(
            "/api/v1/finance/transactions",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["account"],
                "occurred_on": "2026-12-05",
                "amount": "-128.50",
                "category_id": scope["category"],
            },
        )

        month = client.get(
            "/api/v1/finance/budget-months/2026-12",
            params={"budget_id": scope["budget"]},
        )
        assert month.status_code == 200, month.text
        item = month.json()["categories"][0]
        assert item["category_id"] == scope["category"]
        assert item["budgeted_minor"] == 50000
        assert item["activity_minor"] == -12850
        assert item["available_minor"] == 37150
        assert month.json()["total_available_minor"] == 37150
