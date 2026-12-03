"""Literature research domain."""

from app.literature.ai import LiteratureAI
from app.literature.catalog import PAPER_BY_ID, PAPERS
from app.literature.external import ExternalLiteratureClient
from app.literature.ports import LiteratureEvidencePort
from app.literature.service import LiteratureService
from app.literature.store import LiteratureStore

__all__ = [
    "LiteratureEvidencePort",
    "LiteratureAI",
    "ExternalLiteratureClient",
    "LiteratureService",
    "LiteratureStore",
    "PAPERS",
    "PAPER_BY_ID",
]
