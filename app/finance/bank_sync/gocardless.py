from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from app.finance.bank_sync.base import BankProvider, BankTransaction


class GoCardlessProvider(BankProvider):
    provider_id = "gocardless"
    label = "GoCardless"

    def normalize(
        self,
        payload: dict[str, Any],
        *,
        account_external_id: str = "",
    ) -> list[BankTransaction]:
        rows: list[BankTransaction] = []
        for item in payload.get("booked") or payload.get("transactions") or []:
            amount_payload = item.get("transactionAmount") or {}
            try:
                amount = Decimal(
                    str(
                        amount_payload.get("amount")
                        if isinstance(amount_payload, dict)
                        else amount_payload
                        or item.get("amount")
                    )
                )
            except (InvalidOperation, TypeError):
                continue
            rows.append(
                BankTransaction(
                    external_id=str(item.get("transactionId") or item.get("id") or ""),
                    occurred_on=str(
                        item.get("bookingDate")
                        or item.get("valueDate")
                        or item.get("date")
                        or ""
                    )[:10],
                    amount_minor=int(amount * 100),
                    payee=str(
                        item.get("creditorName")
                        or item.get("debtorName")
                        or ""
                    )[:120],
                    memo=str(
                        item.get("remittanceInformationUnstructured")
                        or item.get("additionalInformation")
                        or ""
                    )[:1000],
                    account_external_id=account_external_id,
                )
            )
        return [row for row in rows if row.occurred_on]
