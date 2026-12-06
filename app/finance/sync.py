from __future__ import annotations

from typing import Any

from app.sync.service import SyncConflict, SyncService


def finance_sync_payload(transaction: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "budget_id",
        "account_id",
        "occurred_on",
        "amount_minor",
        "currency_decimals",
        "payee_id",
        "imported_payee",
        "category_id",
        "note",
        "cleared",
        "reconciled",
        "parent_id",
        "transfer_group_id",
        "transfer_peer_id",
        "schedule_id",
        "imported_id",
        "splits",
        "tags",
        "revision",
    )
    payload = {key: transaction.get(key) for key in fields if key in transaction}
    payload.setdefault("splits", [])
    payload.setdefault("tags", [])
    return {
        "entity_type": "finance.transaction",
        "entity_id": str(transaction.get("id") or ""),
        "payload": payload,
    }


def sync_finance_revision(
    sync: SyncService,
    *,
    owner_id: str,
    entity_type: str,
    entity_id: str,
    remote_revision: int,
    remote_payload: dict[str, Any],
    project_id: str = "",
    deleted_at: str = "",
    device_id: str = "",
) -> dict[str, Any]:
    try:
        result = sync.apply_remote(
            owner_id=owner_id,
            entity_type=entity_type,
            entity_id=entity_id,
            remote_revision=remote_revision,
            payload=remote_payload,
            project_id=project_id,
            deleted_at=deleted_at,
            device_id=device_id,
        )
        return {"status": result.get("status", "applied"), "record": result}
    except SyncConflict as exc:
        return {
            "status": "conflict",
            "code": exc.code,
            "message": str(exc),
        }
