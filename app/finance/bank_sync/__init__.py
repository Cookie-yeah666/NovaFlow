from __future__ import annotations

from app.finance.bank_sync.akahu import AkahuProvider
from app.finance.bank_sync.enable_banking import EnableBankingProvider
from app.finance.bank_sync.gocardless import GoCardlessProvider
from app.finance.bank_sync.pluggy import PluggyProvider
from app.finance.bank_sync.simplefin import SimpleFinProvider


PROVIDERS = {
    "enable_banking": EnableBankingProvider(),
    "gocardless": GoCardlessProvider(),
    "simplefin": SimpleFinProvider(),
    "akahu": AkahuProvider(),
    "pluggy": PluggyProvider(),
}


def provider_by_name(name: str):
    normalized = name.strip().lower().replace("-", "_")
    provider = PROVIDERS.get(normalized)
    if provider is None:
        raise ValueError(f"unknown bank provider: {name}")
    return provider
