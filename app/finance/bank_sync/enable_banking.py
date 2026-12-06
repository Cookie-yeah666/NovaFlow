from __future__ import annotations

from app.finance.bank_sync.gocardless import GoCardlessProvider


class EnableBankingProvider(GoCardlessProvider):
    provider_id = "enable_banking"
    label = "Enable Banking"
