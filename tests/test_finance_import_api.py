from __future__ import annotations

import base64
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
        json={"name": "导入账本"},
    ).json()
    account = client.post(
        "/api/v1/finance/accounts",
        json={"budget_id": budget["id"], "name": "银行卡"},
    ).json()
    return {"budget": budget["id"], "account": account["id"]}


def test_import_preview_does_not_write_until_commit() -> None:
    owner = f"import-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        content = "日期,金额,摘要,交易号\n2026-12-05,-28.50,午饭,a-1\n".encode()
        preview = client.post(
            "/api/v1/finance/transactions/import/preview",
            json={
                "budget_id": scope["budget"],
                "account_id": scope["account"],
                "format": "csv",
                "filename": "alipay.csv",
                "content_base64": base64.b64encode(content).decode(),
                "mapping": {
                    "date": "日期",
                    "amount": "金额",
                    "payee": "摘要",
                    "external_id": "交易号",
                },
            },
        )
        assert preview.status_code == 200, preview.text
        data = preview.json()
        assert data["summary"]["new"] == 1
        assert client.get(
            "/api/v1/finance/transactions",
            params={"budget_id": scope["budget"]},
        ).json()["total"] == 0

        committed = client.post(
            "/api/v1/finance/transactions/import/commit",
            json={"session_id": data["session_id"]},
        )
        assert committed.status_code == 200, committed.text
        assert committed.json()["imported"] == 1
        assert client.get(
            "/api/v1/finance/transactions",
            params={"budget_id": scope["budget"]},
        ).json()["total"] == 1


def test_import_preview_marks_duplicate_by_external_id() -> None:
    owner = f"import-dupe-{uuid4().hex[:8]}"
    with _client(owner) as client:
        scope = _scope(client)
        content = "date,amount,payee,id\n2026-12-05,-10.00,coffee,x-1\n".encode()
        body = {
            "budget_id": scope["budget"],
            "account_id": scope["account"],
            "format": "csv",
            "filename": "bank.csv",
            "content_base64": base64.b64encode(content).decode(),
            "mapping": {
                "date": "date",
                "amount": "amount",
                "payee": "payee",
                "external_id": "id",
            },
        }
        first = client.post(
            "/api/v1/finance/transactions/import/preview", json=body
        ).json()
        client.post(
            "/api/v1/finance/transactions/import/commit",
            json={"session_id": first["session_id"]},
        )
        second = client.post(
            "/api/v1/finance/transactions/import/preview", json=body
        ).json()
        assert second["summary"]["duplicate"] == 1
        assert second["summary"]["new"] == 0
