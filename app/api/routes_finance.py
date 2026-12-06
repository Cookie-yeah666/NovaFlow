from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
from app.finance.models import (
    AccountCreate,
    BudgetCreate,
    CategoryCreate,
    FinanceError,
    PayeeCreate,
    TagCreate,
    TransactionCreate,
)


router = APIRouter(prefix="/finance", tags=["Finance"])


class PatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NamedPatch(PatchRequest):
    name: str
    note: str | None = None


def _service():
    return get_container().finance


def _raise(exc: FinanceError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


@router.get("/overview")
def overview(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    budget_id: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().overview(user, month, budget_id)


@router.get("/budgets")
def list_budgets(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return _service().list_budgets(user)


@router.post("/budgets")
def create_budget(
    payload: BudgetCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().create_budget(user, payload)


@router.get("/budgets/{budget_id}")
def get_budget(
    budget_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_budget(user, budget_id)
    except FinanceError as exc:
        _raise(exc)


@router.patch("/budgets/{budget_id}")
def update_budget(
    budget_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_budget(user, budget_id, payload)
    except FinanceError as exc:
        _raise(exc)


@router.delete("/budgets/{budget_id}")
def delete_budget(
    budget_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        if not _service().delete_budget(user, budget_id):
            raise HTTPException(status_code=404, detail={"message": "账本不存在"})
    except FinanceError as exc:
        _raise(exc)
    return {"deleted": True}


@router.get("/account-groups")
def list_account_groups(
    budget_id: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_account_groups(user, budget_id)


@router.post("/account-groups")
def create_account_group(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_account_group(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/accounts")
def list_accounts(
    budget_id: str | None = None,
    include_closed: bool = False,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_accounts(user, budget_id, include_closed)


@router.post("/accounts")
def create_account(
    payload: AccountCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_account(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/accounts/{account_id}")
def get_account(
    account_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_account(user, account_id)
    except FinanceError as exc:
        _raise(exc)


@router.patch("/accounts/{account_id}")
def update_account(
    account_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_account(user, account_id, payload)
    except FinanceError as exc:
        _raise(exc)


@router.delete("/accounts/{account_id}")
def delete_account(
    account_id: str,
    reassign_to: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        deleted = _service().delete_account(user, account_id, reassign_to)
    except FinanceError as exc:
        _raise(exc)
    if not deleted:
        raise HTTPException(status_code=404, detail={"message": "账户不存在"})
    return {"deleted": True}


@router.get("/category-groups")
def list_category_groups(
    budget_id: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_category_groups(user, budget_id)


@router.post("/category-groups")
def create_category_group(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_category_group(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/categories")
def list_categories(
    budget_id: str,
    include_hidden: bool = False,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_categories(user, budget_id, include_hidden)


@router.post("/categories")
def create_category(
    payload: CategoryCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_category(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/categories/{category_id}")
def get_category(
    category_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_category(user, category_id)
    except FinanceError as exc:
        _raise(exc)


@router.patch("/categories/{category_id}")
def update_category(
    category_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_category(user, category_id, payload)
    except FinanceError as exc:
        _raise(exc)


@router.delete("/categories/{category_id}")
def delete_category(
    category_id: str,
    reassign_to: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        deleted = _service().delete_category(user, category_id, reassign_to)
    except FinanceError as exc:
        _raise(exc)
    if not deleted:
        raise HTTPException(status_code=404, detail={"message": "分类不存在"})
    return {"deleted": True}


@router.get("/payees")
def list_payees(
    budget_id: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_payees(user, budget_id)


@router.post("/payees")
def create_payee(
    payload: PayeeCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_payee(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/payees/{payee_id}")
def get_payee(
    payee_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_payee(user, payee_id)
    except FinanceError as exc:
        _raise(exc)


@router.patch("/payees/{payee_id}")
def update_payee(
    payee_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_payee(user, payee_id, payload)
    except FinanceError as exc:
        _raise(exc)


@router.delete("/payees/{payee_id}")
def delete_payee(
    payee_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_payee(user, payee_id):
        raise HTTPException(status_code=404, detail={"message": "收款方不存在"})
    return {"deleted": True}


@router.get("/tags")
def list_tags(
    budget_id: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_tags(user, budget_id)


@router.post("/tags")
def create_tag(
    payload: TagCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_tag(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/tags/{tag_id}")
def get_tag(
    tag_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_tag(user, tag_id)
    except FinanceError as exc:
        _raise(exc)


@router.patch("/tags/{tag_id}")
def update_tag(
    tag_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_tag(user, tag_id, payload)
    except FinanceError as exc:
        _raise(exc)


@router.delete("/tags/{tag_id}")
def delete_tag(
    tag_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_tag(user, tag_id):
        raise HTTPException(status_code=404, detail={"message": "标签不存在"})
    return {"deleted": True}


@router.post("/transactions")
def create_transaction(
    payload: TransactionCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_transaction(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/transactions")
def list_transactions(
    budget_id: str | None = None,
    account_id: str | None = None,
    category_id: str | None = None,
    payee_id: str | None = None,
    tag_id: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    cleared: bool | None = None,
    reconciled: bool | None = None,
    query: str = "",
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_transactions(
        user,
        {
            "budget_id": budget_id,
            "account_id": account_id,
            "category_id": category_id,
            "payee_id": payee_id,
            "tag_id": tag_id,
            "date_from": date_from,
            "date_to": date_to,
            "cleared": cleared,
            "reconciled": reconciled,
            "query": query,
            "limit": limit,
            "offset": offset,
        },
    )


@router.post("/transactions/bulk")
def bulk_transactions(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().bulk_transactions(
            user,
            str(payload.get("action") or ""),
            [str(value) for value in payload.get("ids", [])],
            payload.get("patch") or {},
        )
    except FinanceError as exc:
        _raise(exc)


@router.post("/transactions/merge")
def merge_transactions(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().merge_transactions(
            user,
            str(payload.get("survivor_id") or ""),
            [str(value) for value in payload.get("duplicate_ids", [])],
        )
    except FinanceError as exc:
        _raise(exc)


@router.post("/transactions/import/preview")
def preview_transaction_import(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().preview_import(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.post("/transactions/import/commit")
def commit_transaction_import(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().commit_import(
            user,
            str(payload.get("session_id") or ""),
            bool(payload.get("include_duplicates", False)),
        )
    except FinanceError as exc:
        _raise(exc)


@router.get("/transactions/{transaction_id}")
def get_transaction(
    transaction_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_transaction(user, transaction_id)
    except FinanceError as exc:
        _raise(exc)


@router.patch("/transactions/{transaction_id}")
def update_transaction(
    transaction_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_transaction(user, transaction_id, payload)
    except FinanceError as exc:
        _raise(exc)


@router.delete("/transactions/{transaction_id}")
def delete_transaction(
    transaction_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        deleted = _service().delete_transaction(user, transaction_id)
    except FinanceError as exc:
        _raise(exc)
    if not deleted:
        raise HTTPException(status_code=404, detail={"message": "交易不存在"})
    return {"deleted": True}


@router.post("/transfers")
def create_transfer(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_transfer(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.post("/accounts/{account_id}/reconciliation/lock")
def lock_reconciliation(
    account_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().lock_reconciliation(
            user,
            account_id,
            payload.get("statement_balance"),
        )
    except FinanceError as exc:
        _raise(exc)


@router.post("/transactions/{transaction_id}/unlock")
def unlock_transaction(
    transaction_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().unlock_transaction(user, transaction_id)
    except FinanceError as exc:
        _raise(exc)


@router.get("/rules")
def list_rules(
    budget_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_rules(user, budget_id)


@router.post("/rules")
def create_rule(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_rule(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/rules/{rule_id}")
def get_rule(
    rule_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_rule(user, rule_id)
    except FinanceError as exc:
        _raise(exc)


@router.post("/rules/{rule_id}/test")
def test_rule(
    rule_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().test_rule(user, rule_id, payload)
    except FinanceError as exc:
        _raise(exc)


@router.post("/rules/{rule_id}/apply/{transaction_id}")
def apply_rule(
    rule_id: str,
    transaction_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().apply_rule_to_transaction(user, rule_id, transaction_id)
    except FinanceError as exc:
        _raise(exc)


@router.delete("/rules/{rule_id}")
def delete_rule(
    rule_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_rule(user, rule_id):
        raise HTTPException(status_code=404, detail={"message": "规则不存在"})
    return {"deleted": True}


@router.get("/schedules")
def list_schedules(
    budget_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_schedules(user, budget_id)


@router.post("/schedules")
def create_schedule(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_schedule(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.delete("/schedules/{schedule_id}")
def delete_schedule(
    schedule_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_schedule(user, schedule_id):
        raise HTTPException(status_code=404, detail={"message": "定时交易不存在"})
    return {"deleted": True}


@router.post("/schedules/{schedule_id}/post")
def post_schedule(
    schedule_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().post_schedule(user, schedule_id)
    except FinanceError as exc:
        _raise(exc)


@router.get("/export/json")
def export_finance_json(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().export_backup(user)


@router.post("/import/json")
def import_finance_json(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().restore_backup(user, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_finance_backup", "message": str(exc)},
        ) from exc


@router.get("/export/transactions.csv")
def export_transactions_csv(
    budget_id: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> Response:
    return Response(
        content=_service().export_transactions_csv(user, budget_id),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="novaflow-finance.csv"'
        },
    )


@router.get("/reports")
def list_reports(
    budget_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_reports(user, budget_id)


@router.get("/budget-months/{month}")
def get_budget_month(
    month: str,
    budget_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().budget_month(user, budget_id, month)
    except FinanceError as exc:
        _raise(exc)


@router.put("/budget-months/{month}/categories/{category_id}")
def set_budget_month_category(
    month: str,
    category_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().set_budget_allocation(
            user,
            str(payload.get("budget_id") or ""),
            month,
            category_id,
            payload.get("amount"),
        )
    except FinanceError as exc:
        _raise(exc)


@router.post("/reports")
def create_report(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_report(user, payload)
    except FinanceError as exc:
        _raise(exc)


@router.get("/reports/summary")
def report_summary(
    budget_id: str,
    start_on: str,
    end_on: str,
    group_by: str = "category",
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().report_summary(
            user,
            budget_id,
            start_on,
            end_on,
            group_by,
        )
    except (FinanceError, ValueError) as exc:
        if isinstance(exc, FinanceError):
            _raise(exc)
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_report_range", "message": str(exc)},
        ) from exc


@router.delete("/reports/{report_id}")
def delete_report(
    report_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_report(user, report_id):
        raise HTTPException(status_code=404, detail={"message": "报表不存在"})
    return {"deleted": True}


@router.get("/bank-sync/providers")
def bank_sync_providers(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().bank_providers(user)


@router.post("/bank-sync/{provider}/sync")
def sync_bank_provider(
    provider: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().sync_bank_provider(
            user,
            provider,
            str(payload.get("budget_id") or ""),
        )
    except (FinanceError, ValueError) as exc:
        if isinstance(exc, FinanceError):
            _raise(exc)
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_bank_provider", "message": str(exc)},
        ) from exc
