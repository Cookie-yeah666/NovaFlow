from __future__ import annotations

import html
import re
from typing import Protocol

from pydantic import BaseModel, Field


class SourceFetchError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class RawPosting(BaseModel):
    source_id: str
    source_job_id: str
    category_id: str = "computer"
    company: str
    title: str
    source_url: str
    apply_url: str
    location_raw: str | None = None
    salary_raw: str | None = None
    requirements_text: str | None = None
    description_excerpt: str | None = None
    employment_type: str | None = None
    posted_at_raw: str | None = None
    deadline_raw: str | None = None
    raw: dict = Field(default_factory=dict)


class FetchBatch(BaseModel):
    postings: list[RawPosting] = Field(default_factory=list)
    complete: bool = True
    truncated_reason: str | None = None


class SourceConnector(Protocol):
    source_id: str

    def fetch(self) -> FetchBatch:
        ...


def text_from_html(value: object, limit: int = 12_000) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    decoded = html.unescape(value)
    text = re.sub(r"<script\b.*?</script>", " ", decoded, flags=re.I | re.S)
    text = re.sub(r"<style\b.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    return text[:limit] or None


class RegisteredConnector:
    """Small registry so tests and the worker share stable connector lookup."""

    _connectors: dict[str, type] = {}

    @classmethod
    def register(cls, source_id: str):
        def decorator(connector_type: type) -> type:
            cls._connectors[source_id] = connector_type
            return connector_type

        return decorator

    @classmethod
    def get(cls, source_id: str) -> type | None:
        return cls._connectors.get(source_id)


def get_connector(source, client) -> SourceConnector:
    # Importing the package registers built-in connectors without creating
    # import cycles between catalog.py and each adapter.
    from app.internships.sources import ashby, beisen, greenhouse, jd, lever, shixiseng, smartrecruiters, workday  # noqa: F401

    connector_type = RegisteredConnector.get(source.source_id)
    if connector_type is None:
        raise SourceFetchError(
            "connector_not_found",
            f"没有来源适配器：{source.source_id}",
            retryable=False,
        )
    return connector_type(source, client=client)
