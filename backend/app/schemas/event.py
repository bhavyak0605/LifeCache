"""Pydantic schemas for reconstructed events and correction endpoints."""

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field

from app.schemas.memory import MemoryResponse


class EventMemoryItem(BaseModel):
    memory: MemoryResponse
    relevance_score: float


class EventResponse(BaseModel):
    id: str
    user_id: str
    title: str
    summary: str
    start_time: datetime | None = None
    end_time: datetime | None = None
    location: str | None = None
    confidence: float
    confidence_label: str
    confidence_note: str = (
        "Heuristic reconstruction score based on temporal, semantic, entity, and location signals (not a calibrated probability)."
    )
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    is_user_edited: bool = False
    memory_count: int = 0
    memories: list[EventMemoryItem] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class EventListResponse(BaseModel):
    total: int
    items: list[EventResponse]


class ReconstructRequest(BaseModel):
    force_rebuild: bool = False
    link_threshold: float = Field(default=0.36, ge=0.1, le=0.95)


class ReconstructResponse(BaseModel):
    reconstructed_events: int
    total_memories_clustered: int
    events: list[EventResponse]


class EventUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    summary: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    location: str | None = Field(default=None, max_length=255)
    memory_ids: list[str] | None = None


class EventMergeRequest(BaseModel):
    source_event_ids: list[str] = Field(..., min_length=1)
    title: str | None = Field(default=None, min_length=1, max_length=255)


class EventSplitRequest(BaseModel):
    memory_ids: list[str] = Field(..., min_length=1)
    new_title: str | None = Field(default=None, min_length=1, max_length=255)


class EventSplitResponse(BaseModel):
    original_event: EventResponse
    new_event: EventResponse
