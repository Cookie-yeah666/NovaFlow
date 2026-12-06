from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from app.finance.bank_sync.base import BankProvider, BankTransaction


class SimpleFinProvider(BankProvider):
    provider_id = "simplefin"
    label = "SimpleFIN"

    def normalize(
        self,
        payload: dict[str, Any],
        *,
        account_external_id: str = "",
    ) -> list[BankTransaction]:
        rows: list[BankTransaction] = []
        for account in payload.get("accounts") or []:
            account_id = str(account.get("id") or account_external_id)
            for item in account.get("transactions") or []:
                try:
                    amount = Decimal(str(item.get("amount")))
                except (InvalidOperation, TypeError):
                    continue
                posted = item.get("posted")
                if isinstance(posted, (int, float)):
                    occurred_on = datetime.fromtimestamp(
                        int(posted), tz=timezone.utc
                    ).date().isoformat()
                else:
                    occurred_on = str(posted or item.get("transacted_at") or "")[:10]
                if not occurred_on:
                    continue
                rows.append(
                    BankTransaction(
                        external_id=str(item.get("id") or ""),
                        occurred_on=occurred_on,
                        amount_minor=int(amount * 100),
                        payee=str(item.get("description") or item.get("payee") or "")[:120],
                        memo=str(item.get("memo") or "")[:1000],
                        account_external_id=account_id,
                    )
                )
        return rows
