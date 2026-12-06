from __future__ import annotations

from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.finance.rules_engine import apply_rule, evaluate_rule
from app.finance.schedule_engine import next_occurrence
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
        json={"name": "自动化账本"},
    ).json()
    account = client.post(
        "/api/v1/finance/accounts",
        json={"budget_id": budget["id"], "name": "现金"},
    ).json()
    group = client.post(
        "/api/v1/finance/category-groups",
        json={"budget_id": budget["id"], "name": "餐饮", "kind": "expense"},
    ).json()
    category = client.post(
        "/api/v1/finance/categories",
        json={"budget_id": budget["id"], "group_id": group["id"], "name": "咖啡"},
    ).json()
    return {
        "budget": budget["id"],
        "account": account["id"],
        "category": category["id"],
    }


def test_rule_all_conditions_are_required() -> None:
    rule = {
        "match": "all",
        "conditions": [
            {"field": "payee", "op": "contains", "value": "咖啡"},
            {"field": "amount", "op": "greater_than", "value": 3000},
        ],
    }
    assert evaluate_rule(rule, {"payee": "校园咖啡", "amount_minor": 3500})
    assert not evaluate_rule(rule, {"payee": "校园咖啡", "amount_minor": 2500})


def test_rule_any_condition_and_ordered_actions() -> None:
    rule = {
        "match": "any",
        "conditions": [
            {"field": "note", "op": "contains", "value": "报销"},
            {"field": "payee", "op": "equals", "value": "校园咖啡"},
        ],
        "actions": [
            {"field": "note", "value": "自动分类"},
            {"field": "cleared", "value": True},
            {"field": "note", "value": "已完成"},
        ],
    }
    transaction = {"payee": "校园咖啡", "note": "", "cleared": False}
    assert evaluate_rule(rule, transaction)
    assert apply_rule(rule, transaction) == {
        "payee": "校园咖啡",
        "note": "已完成",
        "cleared": True,
    }


def test_monthly_schedule_uses_next_valid_month_day() -> None:
    assert next_occurrence(
        date(2026, 1, 31),
        {"unit": "month", "interval": 1},
        date(2026, 2, 1),
    ) == date(2026, 2, 28)


def test_schedule_respects_end_date() -> None:
    assert next_occurrence(
        date(2026, 12, 20),
        {"unit": "month", "interval": 1, "end_on": "2026-12-31"},
        date(2027, 1, 1),
    ) is None


def test_rule_and_schedule_crud_with_apply_preview() -> None:
    owner = f"automation-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        rule_response = client.post(
            "/api/v1/finance/rules",
            json={
                "budget_id": scope["budget"],
                "name": "咖啡分类",
                "match_mode": "all",
                "conditions": [
                    {"field": "payee", "op": "contains", "value": "咖啡"}
                ],
                "actions": [
                    {"field": "category_id", "value": scope["category"]},
                    {"field": "cleared", "value": True},
                ],
            },
        )
        assert rule_response.status_code == 200, rule_response.text
        rule = rule_response.json()

        preview = client.post(
            f"/api/v1/finance/rules/{rule['id']}/test",
            json={"payee": "校园咖啡", "amount_minor": -2500, "cleared": False},
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["matched"] is True
        assert preview.json()["result"]["category_id"] == scope["category"]

        schedule_response = client.post(
            "/api/v1/finance/schedules",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["account"],
                "name": "早餐",
                "next_on": "2026-12-06",
                "frequency": {"unit": "week", "interval": 1},
                "template": {
                    "amount": "-12.00",
                    "category_id": scope["category"],
                },
            },
        )
        assert schedule_response.status_code == 200, schedule_response.text
        assert client.get(
            f"/api/v1/finance/schedules?budget_id={scope['budget']}"
        ).json()["items"][0]["name"] == "早餐"


def test_enabled_rules_apply_automatically_on_transaction_create() -> None:
    owner = f"automation-auto-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        client.post(
            "/api/v1/finance/rules",
            json={
                "budget_id": scope["budget"],
                "name": "咖啡自动分类",
                "match_mode": "all",
                "conditions": [
                    {"field": "payee", "op": "contains", "value": "咖啡"}
                ],
                "actions": [
                    {"field": "category_id", "value": scope["category"]},
                    {"field": "cleared", "value": True},
                ],
            },
        )
        payee = client.post(
            "/api/v1/finance/payees",
            json={"budget_id": scope["budget"], "name": "校园咖啡"},
        ).json()
        transaction = client.post(
            "/api/v1/finance/transactions",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["account"],
                "occurred_on": "2026-12-05",
                "amount": "-12.00",
                "payee_id": payee["id"],
            },
        ).json()
        assert transaction["category_id"] == scope["category"]
        assert transaction["cleared"] is True


def test_post_schedule_creates_transaction_and_advances_next_date() -> None:
    owner = f"automation-post-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        schedule = client.post(
            "/api/v1/finance/schedules",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["account"],
                "name": "每周咖啡",
                "next_on": "2026-12-05",
                "frequency": {"unit": "week", "interval": 1},
                "template": {
                    "amount": "-12.00",
                    "category_id": scope["category"],
                    "note": "定时早餐",
                },
            },
        ).json()
        posted = client.post(
            f"/api/v1/finance/schedules/{schedule['id']}/post"
        )
        assert posted.status_code == 200, posted.text
        assert posted.json()["transaction"]["note"] == "定时早餐"
        schedules = client.get(
            f"/api/v1/finance/schedules?budget_id={scope['budget']}"
        ).json()["items"]
        assert schedules[0]["next_on"] == "2026-12-12"


def test_rule_and_schedule_reject_foreign_category_reference() -> None:
    owner = f"automation-sec-a-{uuid4().hex[:8]}"
    other = f"automation-sec-b-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
    with _client(other) as other_client:
        other_scope = _scope(other_client)
    with _client(owner) as client:
        rule = client.post(
            "/api/v1/finance/rules",
            json={
                "budget_id": scope["budget"],
                "name": "非法规则",
                "conditions": [
                    {"field": "payee", "op": "contains", "value": "咖啡"}
                ],
                "actions": [
                    {"field": "category_id", "value": other_scope["category"]}
                ],
            },
        )
        assert rule.status_code == 404
        assert rule.json()["detail"]["code"] == "category_not_found"

        schedule = client.post(
            "/api/v1/finance/schedules",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["account"],
                "name": "非法定时交易",
                "next_on": "2026-12-05",
                "frequency": {"unit": "week", "interval": 1},
                "template": {
                    "amount": "-12.00",
                    "category_id": other_scope["category"],
                },
            },
        )
        assert schedule.status_code == 404
        assert schedule.json()["detail"]["code"] == "category_not_found"
