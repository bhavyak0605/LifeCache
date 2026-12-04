"""Pydantic schemas for hybrid search and RAG assistant endpoints."""

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field

from app.schemas.event import EventResponse
from app.schemas.memory import MemoryResponse


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    source_type: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    event_id: str | None = None
    limit: int = Field(default=10, ge=1, le=50)


class SearchHit(BaseModel):
    memory: MemoryResponse
    score: float
    matched_signals: list[str] = Field(default_factory=list)
    snippet: str = ""


class SearchResponse(BaseModel):
    query: str
    parsed_filters: dict[str, Any] = Field(default_factory=dict)
    total_hits: int
    hits: list[SearchHit]


class AssistantAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=6, ge=1, le=20)
    use_llm: bool = True


class CitationItem(BaseModel):
    memory_id: str
    file_name: str
    source_type: str
    captured_at: datetime | None = None
    excerpt: str
    relevance_score: float
    file_url: str
    event_id: str | None = None
    event_title: str | None = None


class AssistantAskResponse(BaseModel):
    question: str
    answer: str
    sufficient_evidence: bool
    evidence_status: str
    generation_mode: str
    confirmed_facts: list[str] = Field(default_factory=list)
    inferences: list[str] = Field(default_factory=list)
    citations: list[CitationItem] = Field(default_factory=list)
    related_events: list[EventResponse] = Field(default_factory=list)
