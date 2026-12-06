from __future__ import annotations

from app.finance.bank_sync.gocardless import GoCardlessProvider


class PluggyProvider(GoCardlessProvider):
    provider_id = "pluggy"
    label = "Pluggy.ai"
