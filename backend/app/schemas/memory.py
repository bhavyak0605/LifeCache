"""Pydantic schemas for memory endpoints."""

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class MemoryEventSummary(BaseModel):
    event_id: str
    title: str
    relevance_score: float


class MemoryResponse(BaseModel):
    id: str
    user_id: str
    source_type: str
    file_name: str
    mime_type: str
    file_size_bytes: int
    content: str | None = None
    extracted_text: str | None = None
    image_description: str | None = None
    captured_at: datetime | None = None
    latitude: float | None = None
    longitude: float | None = None
    location_name: str | None = None  # e.g. "Pune, Maharashtra"; None when unknown
    has_text_embedding: bool = False
    has_image_embedding: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
    processing_status: str
    processing_error: str | None = None
    file_url: str
    events: list[MemoryEventSummary] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class MemoryUploadItemResult(BaseModel):
    file_name: str
    status: str
    memory: MemoryResponse | None = None
    error: str | None = None


class MemoryUploadResponse(BaseModel):
    total_files: int
    succeeded: int
    failed: int
    results: list[MemoryUploadItemResult]


class MemoryListResponse(BaseModel):
    total: int
    items: list[MemoryResponse]


class NoteCreateRequest(BaseModel):
    title: str = Field(default="Personal Note", min_length=1, max_length=120)
    content: str = Field(..., min_length=1, max_length=50000)
    captured_at: datetime | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
