from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.main import create_app


def _user(user_id: str) -> AuthUser:
    return AuthUser(
        user_id=user_id,
        username=user_id,
        name=user_id,
        role="student",
        anonymous=False,
    )


def _client(user_id: str) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: _user(user_id)
    return TestClient(app)


def _scope(client: TestClient) -> dict[str, str]:
    budget = client.post(
        "/api/v1/finance/budgets",
        json={"name": "交易测试账本"},
    ).json()
    cash = client.post(
        "/api/v1/finance/accounts",
        json={"budget_id": budget["id"], "name": "现金", "account_type": "cash"},
    ).json()
    bank = client.post(
        "/api/v1/finance/accounts",
        json={"budget_id": budget["id"], "name": "银行卡", "account_type": "checking"},
    ).json()
    group = client.post(
        "/api/v1/finance/category-groups",
        json={"budget_id": budget["id"], "name": "日常", "kind": "expense"},
    ).json()
    food = client.post(
        "/api/v1/finance/categories",
        json={"budget_id": budget["id"], "group_id": group["id"], "name": "餐饮"},
    ).json()
    transport = client.post(
        "/api/v1/finance/categories",
        json={"budget_id": budget["id"], "group_id": group["id"], "name": "交通"},
    ).json()
    payee = client.post(
        "/api/v1/finance/payees",
        json={"budget_id": budget["id"], "name": "食堂"},
    ).json()
    tag = client.post(
        "/api/v1/finance/tags",
        json={"budget_id": budget["id"], "name": "午餐"},
    ).json()
    return {
        "budget": budget["id"],
        "cash": cash["id"],
        "bank": bank["id"],
        "food": food["id"],
        "transport": transport["id"],
        "payee": payee["id"],
        "tag": tag["id"],
    }


def test_create_split_transaction_updates_balance_and_tags() -> None:
    owner = f"tx-a-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        response = client.post(
            "/api/v1/finance/transactions",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["cash"],
                "occurred_on": "2026-12-05",
                "amount": "-100.00",
                "payee_id": scope["payee"],
                "note": "午餐和打车",
                "cleared": True,
                "tag_ids": [scope["tag"]],
                "splits": [
                    {"category_id": scope["food"], "amount": "-70.00"},
                    {"category_id": scope["transport"], "amount": "-30.00"},
                ],
            },
        )
        assert response.status_code == 200, response.text
        transaction = response.json()
        assert transaction["amount_minor"] == -10000
        assert [item["amount_minor"] for item in transaction["splits"]] == [-7000, -3000]
        assert transaction["tags"][0]["name"] == "午餐"
        assert client.get(f"/api/v1/finance/accounts/{scope['cash']}").json()["balance_minor"] == -10000


def test_transfer_creates_two_balanced_transactions() -> None:
    owner = f"tx-b-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        response = client.post(
            "/api/v1/finance/transfers",
            json={
                "budget_id": scope["budget"],
                "from_account_id": scope["bank"],
                "to_account_id": scope["cash"],
                "amount": "100.00",
                "occurred_on": "2026-12-05",
                "note": "取现",
            },
        )
        assert response.status_code == 200, response.text
        transactions = response.json()["transactions"]
        assert sum(item["amount_minor"] for item in transactions) == 0
        assert {item["account_id"] for item in transactions} == {scope["bank"], scope["cash"]}
        assert transactions[0]["transfer_group_id"] == transactions[1]["transfer_group_id"]


def test_reconciled_transaction_is_edit_locked_until_unlock() -> None:
    owner = f"tx-c-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        transaction = client.post(
            "/api/v1/finance/transactions",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["cash"],
                "occurred_on": "2026-12-05",
                "amount": "-10.00",
                "category_id": scope["food"],
                "cleared": True,
            },
        ).json()
        locked = client.post(
            "/api/v1/finance/accounts/"
            f"{scope['cash']}/reconciliation/lock",
            json={"statement_balance": "-10.00"},
        )
        assert locked.status_code == 200, locked.text
        blocked = client.patch(
            f"/api/v1/finance/transactions/{transaction['id']}",
            json={"note": "不能修改"},
        )
        assert blocked.status_code == 409
        assert blocked.json()["detail"]["code"] == "transaction_reconciled"

        unlocked = client.post(
            f"/api/v1/finance/transactions/{transaction['id']}/unlock"
        )
        assert unlocked.status_code == 200, unlocked.text
        edited = client.patch(
            f"/api/v1/finance/transactions/{transaction['id']}",
            json={"note": "已解锁"},
        )
        assert edited.status_code == 200
        assert edited.json()["note"] == "已解锁"


def test_transaction_is_owner_isolated_and_can_be_deleted() -> None:
    owner = f"tx-d-{uuid4().hex[:8]}"
    other = f"tx-e-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        transaction = client.post(
            "/api/v1/finance/transactions",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["cash"],
                "occurred_on": "2026-12-05",
                "amount": "25.00",
            },
        ).json()
        assert client.delete(
            f"/api/v1/finance/transactions/{transaction['id']}"
        ).status_code == 200
        assert client.get(
            f"/api/v1/finance/transactions/{transaction['id']}"
        ).status_code == 404

    with _client(other) as client:
        assert client.get(
            f"/api/v1/finance/transactions/{transaction['id']}"
        ).status_code == 404
