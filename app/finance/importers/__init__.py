from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ParsedTransaction:
    occurred_on: str
    amount_minor: int
    payee: str = ""
    memo: str = ""
    external_id: str = ""

    def fingerprint(self) -> str:
        payload = "\x1f".join(
            [
                self.occurred_on,
                str(self.amount_minor),
                self.payee,
                self.memo,
                self.external_id,
            ]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def as_dict(self) -> dict:
        return asdict(self)
