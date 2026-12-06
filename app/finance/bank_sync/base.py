from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BankTransaction:
    external_id: str
    occurred_on: str
    amount_minor: int
    payee: str = ""
    memo: str = ""
    account_external_id: str = ""


class BankProvider:
    provider_id = ""
    label = ""

    def normalize(
        self,
        payload: dict[str, Any],
        *,
        account_external_id: str = "",
    ) -> list[BankTransaction]:
        raise NotImplementedError

    def status(self) -> dict[str, Any]:
        return {
            "id": self.provider_id,
            "label": self.label,
            "status": "not_configured",
        }
