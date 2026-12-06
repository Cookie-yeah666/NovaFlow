from __future__ import annotations

from app.finance.sync import finance_sync_payload, sync_finance_revision
from app.auth.models import AuthUser
from app.finance.models import AccountCreate, BudgetCreate, TransactionCreate
from app.finance.service import FinanceService
from app.finance.store import FinanceStore
from app.sync.service import SyncService
from app.sync.store import SyncStore


def test_transaction_payload_contains_splits_tags_and_transfer_peer() -> None:
    payload = finance_sync_payload(
        {
            "id": "transaction-1",
            "budget_id": "budget-1",
            "account_id": "account-1",
            "amount_minor": -1000,
            "splits": [{"id": "split-1", "amount_minor": -1000}],
            "tags": [{"id": "tag-1", "name": "日常"}],
            "transfer_peer_id": "transaction-2",
            "revision": 3,
        }
    )
    assert payload["entity_type"] == "finance.transaction"
    assert payload["entity_id"] == "transaction-1"
    assert payload["payload"]["splits"]
    assert payload["payload"]["tags"]
    assert payload["payload"]["transfer_peer_id"] == "transaction-2"


def test_divergent_revision_opens_conflict_without_overwrite(tmp_path) -> None:
    sync = SyncService(SyncStore(tmp_path / "sync.db"), device_id="device-a")
    sync.enqueue(
        owner_id="student-a",
        entity_type="finance.transaction",
        entity_id="transaction-1",
        payload={"amount_minor": -1000, "note": "local"},
        idempotency_key="initial-1",
    )

    result = sync_finance_revision(
        sync,
        owner_id="student-a",
        entity_type="finance.transaction",
        entity_id="transaction-1",
        remote_revision=1,
        remote_payload={"amount_minor": -1000, "note": "remote"},
        device_id="device-b",
    )

    assert result["status"] == "conflict"
    conflicts = sync.conflicts("student-a")
    assert conflicts[0]["entity_type"] == "finance.transaction"


def test_equal_revision_payload_is_idempotent(tmp_path) -> None:
    sync = SyncService(SyncStore(tmp_path / "sync.db"), device_id="device-a")
    payload = {"amount_minor": -1000, "note": "same"}
    sync.enqueue(
        owner_id="student-a",
        entity_type="finance.transaction",
        entity_id="transaction-1",
        payload=payload,
        idempotency_key="initial-1",
    )
    result = sync_finance_revision(
        sync,
        owner_id="student-a",
        entity_type="finance.transaction",
        entity_id="transaction-1",
        remote_revision=1,
        remote_payload=payload,
        device_id="device-b",
    )
    assert result["status"] == "equal"


def test_sync_outbox_failure_does_not_roll_back_local_transaction(tmp_path) -> None:
    class BrokenSync:
        def enqueue(self, **_kwargs):
            raise RuntimeError("sync unavailable")

    service = FinanceService(
        FinanceStore(tmp_path / "life.db"),
        sync_service=BrokenSync(),
    )
    user = AuthUser(
        user_id="student-a",
        username="student-a",
        name="student-a",
        role="student",
        anonymous=False,
    )
    budget = service.create_budget(user, BudgetCreate(name="本地账本"))
    account = service.create_account(
        user,
        AccountCreate(budget_id=budget["id"], name="现金"),
    )
    transaction = service.create_transaction(
        user,
        TransactionCreate(
            budget_id=budget["id"],
            account_id=account["id"],
            occurred_on="2026-12-05",
            amount="-10.00",
            note="本地仍然保存",
        ),
    )
    assert transaction["note"] == "本地仍然保存"
