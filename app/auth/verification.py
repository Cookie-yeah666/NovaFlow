from __future__ import annotations

from typing import Protocol


class VerificationDeliveryUnavailable(RuntimeError):
    """Raised when no real verification provider is configured."""


class VerificationSender(Protocol):
    def send(
        self,
        *,
        channel: str,
        identifier: str,
        code: str,
        purpose: str,
    ) -> None: ...


class UnavailableVerificationSender:
    is_configured = False

    def send(
        self,
        *,
        channel: str,
        identifier: str,
        code: str,
        purpose: str,
    ) -> None:
        del identifier, code, purpose
        raise VerificationDeliveryUnavailable(
            f"{channel} verification delivery is not configured"
        )
