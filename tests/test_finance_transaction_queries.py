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
        json={"name": "查询账本"},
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
    payee = client.post(
        "/api/v1/finance/payees",
        json={"budget_id": budget["id"], "name": "一食堂"},
    ).json()
    tag = client.post(
        "/api/v1/finance/tags",
        json={"budget_id": budget["id"], "name": "工作日"},
    ).json()
    return {
        "budget": budget["id"],
        "account": account["id"],
        "category": category["id"],
        "payee": payee["id"],
        "tag": tag["id"],
    }


def _transaction(
    client: TestClient,
    scope: dict[str, str],
    **overrides: object,
) -> dict:
    payload = {
        "budget_id": scope["budget"],
        "account_id": scope["account"],
        "occurred_on": "2026-12-05",
        "amount": "-20.00",
        "category_id": scope["category"],
        "payee_id": scope["payee"],
        **overrides,
    }
    response = client.post("/api/v1/finance/transactions", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_filter_matches_payee_note_or_tag() -> None:
    owner = f"query-a-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        lunch = _transaction(client, scope, note="午饭", tag_ids=[scope["tag"]])
        _transaction(client, scope, note="晚饭", amount="-30.00")

        result = client.get(
            "/api/v1/finance/transactions",
            params={"budget_id": scope["budget"], "query": "午饭"},
        ).json()
        assert [item["id"] for item in result["items"]] == [lunch["id"]]

        result = client.get(
            "/api/v1/finance/transactions",
            params={"budget_id": scope["budget"], "query": "一食堂"},
        ).json()
        assert result["total"] == 2

        result = client.get(
            "/api/v1/finance/transactions",
            params={"budget_id": scope["budget"], "tag_id": scope["tag"]},
        ).json()
        assert [item["id"] for item in result["items"]] == [lunch["id"]]


def test_pagination_and_cleared_filter() -> None:
    owner = f"query-b-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        first = _transaction(client, scope, occurred_on="2026-12-01", cleared=True)
        second = _transaction(client, scope, occurred_on="2026-12-02", cleared=False)

        page = client.get(
            "/api/v1/finance/transactions",
            params={
                "budget_id": scope["budget"],
                "limit": 1,
                "offset": 1,
            },
        ).json()
        assert page["total"] == 2
        assert [item["id"] for item in page["items"]] == [first["id"]]

        cleared = client.get(
            "/api/v1/finance/transactions",
            params={"budget_id": scope["budget"], "cleared": True},
        ).json()
        assert [item["id"] for item in cleared["items"]] == [first["id"]]
        assert second["id"] not in {item["id"] for item in cleared["items"]}


def test_bulk_update_and_delete() -> None:
    owner = f"query-c-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        first = _transaction(client, scope)
        second = _transaction(client, scope)

        updated = client.post(
            "/api/v1/finance/transactions/bulk",
            json={
                "action": "update",
                "ids": [first["id"], second["id"]],
                "patch": {"cleared": True},
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["updated"] == 2
        assert client.get(
            f"/api/v1/finance/transactions/{first['id']}"
        ).json()["cleared"] is True

        deleted = client.post(
            "/api/v1/finance/transactions/bulk",
            json={"action": "delete", "ids": [second["id"]]},
        )
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] == 1


def test_merge_preserves_survivor_and_deletes_duplicate() -> None:
    owner = f"query-d-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        survivor = _transaction(client, scope, note="保留", cleared=False)
        duplicate = _transaction(
            client,
            scope,
            note="重复",
            cleared=True,
            tag_ids=[scope["tag"]],
        )

        result = client.post(
            "/api/v1/finance/transactions/merge",
            json={
                "survivor_id": survivor["id"],
                "duplicate_ids": [duplicate["id"]],
            },
        )
        assert result.status_code == 200, result.text
        assert result.json()["merged"] == 1
        merged = client.get(
            f"/api/v1/finance/transactions/{survivor['id']}"
        ).json()
        assert merged["cleared"] is True
        assert merged["tags"][0]["name"] == "工作日"
        assert client.get(
            f"/api/v1/finance/transactions/{duplicate['id']}"
        ).status_code == 404


def test_merge_moves_duplicate_splits_to_survivor() -> None:
    owner = f"query-split-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        second_group = client.post(
            "/api/v1/finance/category-groups",
            json={"budget_id": scope["budget"], "name": "交通", "kind": "expense"},
        ).json()
        transport = client.post(
            "/api/v1/finance/categories",
            json={
                "budget_id": scope["budget"],
                "group_id": second_group["id"],
                "name": "打车",
            },
        ).json()
        survivor = _transaction(client, scope, amount="-100.00")
        duplicate = _transaction(
            client,
            scope,
            amount="-100.00",
            category_id=None,
            splits=[
                {"category_id": scope["category"], "amount": "-70.00"},
                {"category_id": transport["id"], "amount": "-30.00"},
            ],
        )

        client.post(
            "/api/v1/finance/transactions/merge",
            json={
                "survivor_id": survivor["id"],
                "duplicate_ids": [duplicate["id"]],
            },
        )
        merged = client.get(
            f"/api/v1/finance/transactions/{survivor['id']}"
        ).json()
        assert [item["amount_minor"] for item in merged["splits"]] == [-7000, -3000]
