"""Cross-domain ports owned by the literature domain."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LiteratureEvidencePort(Protocol):
    """Read-only summary consumed by the study workspace.

    The study domain must not read the literature store directly.  It may only
    use this method to render project evidence counts and source-linked items.
    """

    def evidence(self, owner_id: str) -> dict[str, Any]:
        """Return paper/note counts and source-linked evidence items."""
