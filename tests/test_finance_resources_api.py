from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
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


def _budget(client: TestClient, name: str = "生活账本") -> dict:
    response = client.post(
        "/api/v1/finance/budgets",
        json={"name": name, "currency": "CNY"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_budget_account_and_group_crud_with_isolation() -> None:
    owner = f"resources-a-{uuid4().hex[:8]}"
    other = f"resources-b-{uuid4().hex[:8]}"
    with _client(owner) as client:
        budget = _budget(client)
        group_response = client.post(
            "/api/v1/finance/account-groups",
            json={"budget_id": budget["id"], "name": "现金"},
        )
        assert group_response.status_code == 200, group_response.text
        group = group_response.json()

        created = client.post(
            "/api/v1/finance/accounts",
            json={
                "budget_id": budget["id"],
                "group_id": group["id"],
                "name": "  现金  ",
                "account_type": "cash",
                "on_budget": True,
            },
        )
        assert created.status_code == 200, created.text
        account = created.json()
        assert account["name"] == "现金"
        assert account["balance_minor"] == 0
        assert account["opening_balance"] == "0.00"

        updated = client.patch(
            f"/api/v1/finance/accounts/{account['id']}",
            json={"name": "钱包", "note": "日常现金"},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["name"] == "钱包"
        assert updated.json()["note"] == "日常现金"

    with _client(other) as client:
        assert client.get(f"/api/v1/finance/accounts/{account['id']}").status_code == 404
        assert client.get(f"/api/v1/finance/budgets/{budget['id']}").status_code == 404


def test_category_payee_and_tag_crud() -> None:
    owner = f"resources-c-{uuid4().hex[:8]}"
    with _client(owner) as client:
        budget = _budget(client)
        group_response = client.post(
            "/api/v1/finance/category-groups",
            json={"budget_id": budget["id"], "name": "日常", "kind": "expense"},
        )
        group = group_response.json()
        category_response = client.post(
            "/api/v1/finance/categories",
            json={
                "budget_id": budget["id"],
                "group_id": group["id"],
                "name": "餐饮",
            },
        )
        assert category_response.status_code == 200, category_response.text
        category = category_response.json()
        assert client.patch(
            f"/api/v1/finance/categories/{category['id']}",
            json={"name": "吃饭", "rollover": False},
        ).json()["name"] == "吃饭"

        payee = client.post(
            "/api/v1/finance/payees",
            json={"budget_id": budget["id"], "name": "食堂"},
        ).json()
        tag = client.post(
            "/api/v1/finance/tags",
            json={"budget_id": budget["id"], "name": "日常", "color": "#123456"},
        ).json()

        assert client.get(f"/api/v1/finance/payees/{payee['id']}").json()["name"] == "食堂"
        assert client.get(f"/api/v1/finance/tags/{tag['id']}").json()["color"] == "#123456"
        assert len(client.get(f"/api/v1/finance/categories?budget_id={budget['id']}").json()["items"]) == 1


def test_delete_account_with_transactions_requires_reassignment() -> None:
    owner = f"resources-d-{uuid4().hex[:8]}"
    with _client(owner) as client:
        budget = _budget(client)
        account = client.post(
            "/api/v1/finance/accounts",
            json={"budget_id": budget["id"], "name": "银行卡"},
        ).json()
        replacement = client.post(
            "/api/v1/finance/accounts",
            json={"budget_id": budget["id"], "name": "新银行卡"},
        ).json()

        service = get_container().finance
        service.ensure_migrated_for_owner(owner)
        with service.store.transaction() as db:
            db.execute(
                """
                INSERT INTO finance_transactions(
                    id, owner_id, budget_id, account_id, occurred_on, amount_minor,
                    currency_decimals, note, created_at, updated_at
                ) VALUES('tx-account-in-use', ?, ?, ?, '2026-12-05', -100, 2, '', 'now', 'now')
                """,
                (owner, budget["id"], account["id"]),
            )

        conflict = client.delete(f"/api/v1/finance/accounts/{account['id']}")
        assert conflict.status_code == 409, conflict.text
        assert conflict.json()["detail"]["code"] == "account_in_use"

        moved = client.delete(
            f"/api/v1/finance/accounts/{account['id']}?reassign_to={replacement['id']}"
        )
        assert moved.status_code == 200, moved.text
        assert client.get(f"/api/v1/finance/accounts/{account['id']}").status_code == 404


def test_update_rejects_group_from_another_owner() -> None:
    owner = f"resources-sec-a-{uuid4().hex[:8]}"
    other = f"resources-sec-b-{uuid4().hex[:8]}"
    with _client(owner) as client:
        budget = _budget(client)
        account = client.post(
            "/api/v1/finance/accounts",
            json={"budget_id": budget["id"], "name": "我的现金"},
        ).json()
    with _client(other) as other_client:
        other_budget = _budget(other_client, "另一个账本")
        other_group = other_client.post(
            "/api/v1/finance/account-groups",
            json={"budget_id": other_budget["id"], "name": "另一个分组"},
        ).json()
    with _client(owner) as client:
        response = client.patch(
            f"/api/v1/finance/accounts/{account['id']}",
            json={"group_id": other_group["id"]},
        )
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "account_group_not_found"


def test_update_category_rejects_group_from_another_owner() -> None:
    owner = f"resources-sec-c-{uuid4().hex[:8]}"
    other = f"resources-sec-d-{uuid4().hex[:8]}"
    with _client(owner) as client:
        budget = _budget(client)
        group = client.post(
            "/api/v1/finance/category-groups",
            json={"budget_id": budget["id"], "name": "我的日常"},
        ).json()
        category = client.post(
            "/api/v1/finance/categories",
            json={
                "budget_id": budget["id"],
                "group_id": group["id"],
                "name": "我的餐饮",
            },
        ).json()
    with _client(other) as other_client:
        other_budget = _budget(other_client, "另一个账本")
        other_group = other_client.post(
            "/api/v1/finance/category-groups",
            json={
                "budget_id": other_budget["id"],
                "name": "另一个日常",
                "kind": "expense",
            },
        ).json()
    with _client(owner) as client:
        response = client.patch(
            f"/api/v1/finance/categories/{category['id']}",
            json={"group_id": other_group["id"]},
        )
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "category_group_not_found"
