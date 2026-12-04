"""SQLAlchemy ORM model for personal memories."""

from datetime import datetime, timezone
import uuid

from sqlalchemy import DateTime, Float, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base, VectorType


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Memory(Base):
    """Represents a single imported digital memory (photo, screenshot, document, note, audio)."""

    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False, default="application/octet-stream")
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_description: Mapped[str | None] = mapped_column(Text, nullable=True)

    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Keep text (384-d) and image (512-d) embeddings in separate vector columns
    text_embedding: Mapped[list[float] | None] = mapped_column(VectorType(384), nullable=True)
    image_embedding: Mapped[list[float] | None] = mapped_column(VectorType(512), nullable=True)

    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    event_links = relationship(
        "EventMemory",
        back_populates="memory",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_memories_user_captured", "user_id", "captured_at"),
    )
