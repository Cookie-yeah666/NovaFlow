from __future__ import annotations

from app.finance.bank_sync.gocardless import GoCardlessProvider


class AkahuProvider(GoCardlessProvider):
    provider_id = "akahu"
    label = "Akahu"
