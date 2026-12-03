from __future__ import annotations

from pydantic import BaseModel


class KnowledgeChunk(BaseModel):
    chunk_id: str
    doc_id: str
    doc_title: str
    chapter: str
    doc_number: str | None = None
    category: str
    chunk_index: int
    content: str


class RetrievalResult(BaseModel):
    chunk_id: str
    doc_id: str
    doc_title: str
    chapter: str
    doc_number: str | None = None
    category: str
    chunk_index: int
    content: str
    vector_score: float = 0.0
    keyword_score: float = 0.0
    coverage: float = 0.0
    fusion_score: float = 0.0
    score: float = 0.0
