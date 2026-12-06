from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.finance.bank_sync import provider_by_name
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


def test_simplefin_normalizes_negative_amount_and_imported_id() -> None:
    rows = provider_by_name("simplefin").normalize(
        {
            "accounts": [
                {
                    "id": "account-1",
                    "transactions": [
                        {
                            "id": "simplefin-1",
                            "posted": 1796428800,
                            "amount": "-28.50",
                            "description": "CAMPUS CAFE",
                            "memo": "lunch",
                        }
                    ],
                }
            ]
        }
    )
    assert rows[0].amount_minor == -2850
    assert rows[0].external_id == "simplefin-1"
    assert rows[0].account_external_id == "account-1"


def test_gocardless_normalizes_booking_date_and_decimal_amount() -> None:
    rows = provider_by_name("gocardless").normalize(
        {
            "booked": [
                {
                    "transactionId": "gc-1",
                    "bookingDate": "2026-12-05",
                    "transactionAmount": {"amount": "-12.30", "currency": "CNY"},
                    "creditorName": "Canteen",
                    "remittanceInformationUnstructured": "meal",
                }
            ]
        },
        account_external_id="acct-gc",
    )
    assert rows[0].occurred_on == "2026-12-05"
    assert rows[0].amount_minor == -1230
    assert rows[0].payee == "Canteen"


def test_unconfigured_provider_never_reports_sync_success() -> None:
    owner = f"bank-{uuid4().hex[:8]}"
    with _client(owner) as client:
        budget = client.post(
            "/api/v1/finance/budgets",
            json={"name": "银行账本"},
        ).json()
        result = client.post(
            "/api/v1/finance/bank-sync/gocardless/sync",
            json={"budget_id": budget["id"]},
        )
        assert result.status_code == 200
        assert result.json()["status"] == "not_configured"
        assert result.json()["imported"] == 0
        providers = client.get("/api/v1/finance/bank-sync/providers").json()
        assert {item["id"] for item in providers["items"]} == {
            "enable_banking",
            "gocardless",
            "simplefin",
            "akahu",
            "pluggy",
        }
