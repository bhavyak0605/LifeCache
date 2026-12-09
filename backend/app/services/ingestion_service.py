"""Memory ingestion pipeline: validation, private storage, metadata extraction, and AI dispatch."""

from datetime import datetime, timezone
import hashlib
import logging
import uuid

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.event import Event, EventMemory
from app.models.memory import Memory
from app.schemas.memory import (
    MemoryEventSummary,
    MemoryResponse,
    MemoryUploadItemResult,
    NoteCreateRequest,
)
from app.services.metadata_service import extract_file_metadata
from app.services.storage_service import StorageService
from app.utils.file_security import FileValidationError, validate_upload_file

logger = logging.getLogger("lifecache.ingestion")

# Per-user index of already-ingested items: {"asset:<gallery id>" | "sha:<sha256>": memory_id}.
# Built lazily with one query, then kept up to date, so automatic gallery scans can skip
# duplicates without re-querying the whole table for every upload.
_DEDUPE_INDEX: dict[str, dict[str, str]] = {}


def _dedupe_index(db: Session, user_id: str) -> dict[str, str]:
    index = _DEDUPE_INDEX.get(user_id)
    if index is None:
        index = {}
        rows = (
            db.query(Memory.id, Memory.metadata_json)
            .filter(Memory.user_id == user_id, Memory.processing_status == "completed")
            .all()
        )
        for memory_id, meta in rows:
            meta = meta or {}
            if meta.get("asset_id"):
                index[f"asset:{meta['asset_id']}"] = memory_id
            if meta.get("sha256"):
                index[f"sha:{meta['sha256']}"] = memory_id
        _DEDUPE_INDEX[user_id] = index
    return index


def _forget_dedupe_index(user_id: str) -> None:
    _DEDUPE_INDEX.pop(user_id, None)


def known_asset_ids(db: Session, user_id: str, asset_ids: list[str]) -> list[str]:
    """Which of these gallery asset ids are really stored on the server right now.

    The index is rebuilt from the database on every call, so this stays correct even if
    memories were deleted or the database was reset since the phone last scanned.
    """
    _forget_dedupe_index(user_id)
    index = _dedupe_index(db, user_id)
    return [a for a in asset_ids if f"asset:{a}" in index]


def serialize_memory(memory: Memory, resolve_online: bool = False) -> MemoryResponse:
    """Convert a Memory ORM object into an API-safe MemoryResponse.

    ``resolve_online`` lets a single-memory view look up a place name online; list views only
    use names that are already cached or available offline, so they stay fast.
    """
    settings = get_settings()
    location_name = None
    if memory.latitude is not None and memory.longitude is not None:
        try:
            from app.intelligence.places import place_name

            location_name = place_name(memory.latitude, memory.longitude, allow_online=resolve_online)
        except Exception:  # noqa: BLE001
            location_name = None
    events = []
    for link in memory.event_links or []:
        if link.event is not None:
            events.append(
                MemoryEventSummary(
                    event_id=link.event.id,
                    title=link.event.title,
                    relevance_score=round(float(link.relevance_score), 3),
                )
            )

    return MemoryResponse(
        id=memory.id,
        user_id=memory.user_id,
        source_type=memory.source_type,
        file_name=memory.file_name,
        mime_type=memory.mime_type,
        file_size_bytes=memory.file_size_bytes,
        content=memory.content,
        extracted_text=memory.extracted_text,
        image_description=memory.image_description,
        captured_at=memory.captured_at,
        latitude=memory.latitude,
        longitude=memory.longitude,
        location_name=location_name,
        has_text_embedding=memory.text_embedding is not None,
        has_image_embedding=memory.image_embedding is not None,
        metadata=memory.metadata_json or {},
        processing_status=memory.processing_status,
        processing_error=memory.processing_error,
        file_url=f"{settings.API_PREFIX}/memories/{memory.id}/file",
        events=events,
        created_at=memory.created_at,
        updated_at=memory.updated_at,
    )


class IngestionService:
    """Handles importing, storing, extracting, and reprocessing memories."""

    def __init__(self, storage: StorageService | None = None):
        self.settings = get_settings()
        self.storage = storage or StorageService()

    def ingest_file(
        self,
        db: Session,
        user_id: str,
        filename: str,
        raw_bytes: bytes,
        override_captured_at: datetime | None = None,
        note_text: str | None = None,
        ai_processor=None,
        asset_id: str | None = None,
        device_captured_at: datetime | None = None,
        device_latitude: float | None = None,
        device_longitude: float | None = None,
        device_time_source: str | None = None,
        extra_metadata: dict | None = None,
    ) -> MemoryUploadItemResult:
        """Validate, store, extract metadata, and run AI processing for one uploaded file.

        ``asset_id`` / ``device_*`` come from the automatic gallery scan: the asset id is used
        to skip duplicates, and the device time/GPS are only used when the file itself
        carries no EXIF time/GPS.
        """
        try:
            validated = validate_upload_file(
                filename=filename,
                content=raw_bytes,
                max_bytes=self.settings.max_upload_bytes,
            )
        except FileValidationError as exc:
            logger.warning("Validation failed for '%s': %s", filename, exc)
            return MemoryUploadItemResult(
                file_name=filename or "unknown",
                status="failed",
                error=str(exc),
            )

        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        index = _dedupe_index(db, user_id)
        existing_id = (index.get(f"asset:{asset_id}") if asset_id else None) or index.get(f"sha:{sha256}")
        if existing_id:
            existing = db.query(Memory).filter(Memory.id == existing_id, Memory.user_id == user_id).first()
            if existing is not None:
                return MemoryUploadItemResult(
                    file_name=existing.file_name,
                    status="completed",
                    memory=serialize_memory(existing),
                )
            index.pop(f"asset:{asset_id}", None)
            index.pop(f"sha:{sha256}", None)

        memory_id = str(uuid.uuid4())
        object_key = self.storage.save_bytes(
            user_id=user_id,
            memory_id=memory_id,
            safe_filename=validated.safe_filename,
            content=raw_bytes,
            mime_type=validated.mime_type,
        )

        memory = Memory(
            id=memory_id,
            user_id=user_id,
            source_type=validated.category if validated.category != "image" else "photo",
            file_name=validated.safe_filename,
            file_path=object_key,
            mime_type=validated.mime_type,
            file_size_bytes=validated.size_bytes,
            content=note_text.strip() if note_text else None,
            processing_status="processing",
        )
        db.add(memory)
        db.commit()
        db.refresh(memory)

        result = self._process_memory_record(
            db=db,
            memory=memory,
            raw_bytes=raw_bytes,
            category=validated.category,
            override_captured_at=override_captured_at,
            ai_processor=ai_processor,
            fallback_captured_at=device_captured_at,
            fallback_latitude=device_latitude,
            fallback_longitude=device_longitude,
            fallback_time_source=device_time_source,
            extra_meta={**(extra_metadata or {}), **({"asset_id": asset_id} if asset_id else {})} or None,
        )
        if result.status == "completed":
            index[f"sha:{sha256}"] = memory_id
            if asset_id:
                index[f"asset:{asset_id}"] = memory_id
        elif asset_id:
            # A failed gallery upload must not leave a broken row behind: the phone shows the
            # error and retries, and repeated retries would otherwise pile up junk memories.
            try:
                self.delete_memory(db=db, memory=memory)
            except Exception:  # noqa: BLE001
                logger.exception("Could not remove failed gallery upload %s", memory_id)
        return result

    def ingest_note(
        self,
        db: Session,
        user_id: str,
        payload: NoteCreateRequest,
        ai_processor=None,
    ) -> Memory:
        """Create and process a text note memory directly."""
        raw_bytes = payload.content.encode("utf-8")
        safe_title = payload.title.strip().replace(" ", "_")[:60]
        filename = f"{safe_title or 'note'}.txt"
        memory_id = str(uuid.uuid4())
        object_key = self.storage.save_bytes(
            user_id=user_id,
            memory_id=memory_id,
            safe_filename=filename,
            content=raw_bytes,
            mime_type="text/plain",
        )

        captured_at = payload.captured_at
        if captured_at is not None and captured_at.tzinfo is None:
            captured_at = captured_at.replace(tzinfo=timezone.utc)

        memory = Memory(
            id=memory_id,
            user_id=user_id,
            source_type="note",
            file_name=filename,
            file_path=object_key,
            mime_type="text/plain",
            file_size_bytes=len(raw_bytes),
            content=payload.content.strip(),
            extracted_text=payload.content.strip(),
            captured_at=captured_at or datetime.now(timezone.utc),
            latitude=payload.latitude,
            longitude=payload.longitude,
            processing_status="processing",
        )
        db.add(memory)
        db.commit()
        db.refresh(memory)

        self._process_memory_record(
            db=db,
            memory=memory,
            raw_bytes=raw_bytes,
            category="note",
            override_captured_at=memory.captured_at,
            ai_processor=ai_processor,
            timestamp_source_hint="user_override" if payload.captured_at else "created_in_app",
        )
        db.refresh(memory)
        return memory

    def reprocess_memory(
        self,
        db: Session,
        memory: Memory,
        ai_processor=None,
    ) -> Memory:
        """Re-run metadata extraction and AI processing on an existing stored memory."""
        raw_bytes = self.storage.read_bytes(memory.file_path)
        ext = "." + memory.file_name.rsplit(".", 1)[-1].lower() if "." in memory.file_name else ".txt"
        category = (
            "image"
            if ext in {".jpg", ".jpeg", ".png", ".webp"}
            else "document"
            if ext == ".pdf"
            else "audio"
            if ext in {".wav", ".mp3", ".m4a"}
            else "note"
        )
        memory.processing_status = "processing"
        memory.processing_error = None
        db.commit()

        self._process_memory_record(
            db=db,
            memory=memory,
            raw_bytes=raw_bytes,
            category=category,
            override_captured_at=memory.captured_at,
            ai_processor=ai_processor,
            timestamp_source_hint=(memory.metadata_json or {}).get("timestamp_source"),
        )
        db.refresh(memory)
        return memory

    def _process_memory_record(
        self,
        db: Session,
        memory: Memory,
        raw_bytes: bytes,
        category: str,
        override_captured_at: datetime | None,
        ai_processor,
        fallback_captured_at: datetime | None = None,
        fallback_latitude: float | None = None,
        fallback_longitude: float | None = None,
        fallback_time_source: str | None = None,
        extra_meta: dict | None = None,
        timestamp_source_hint: str | None = None,
    ) -> MemoryUploadItemResult:
        try:
            extracted = extract_file_metadata(
                filename=memory.file_name,
                category=category,
                mime_type=memory.mime_type,
                content=raw_bytes,
                override_captured_at=override_captured_at,
                fallback_captured_at=fallback_captured_at,
                fallback_latitude=fallback_latitude,
                fallback_longitude=fallback_longitude,
                fallback_time_source=fallback_time_source,
            )
            memory.source_type = extracted.source_type
            if extracted.captured_at is not None:
                memory.captured_at = extracted.captured_at
                ts_source = timestamp_source_hint or extracted.metadata.get("timestamp_source")
            elif memory.captured_at is not None:
                ts_source = timestamp_source_hint or (memory.metadata_json or {}).get("timestamp_source")
            else:
                # No real capture time is known. Store the upload time but flag it, so it is
                # never presented as evidence for a calendar date.
                memory.captured_at = datetime.now(timezone.utc)
                ts_source = "upload_time"
            if extracted.latitude is not None:
                memory.latitude = extracted.latitude
            if extracted.longitude is not None:
                memory.longitude = extracted.longitude
            if extracted.extracted_text:
                memory.extracted_text = extracted.extracted_text
            if category == "note" and memory.content is None and extracted.extracted_text:
                memory.content = extracted.extracted_text

            merged_meta = dict(memory.metadata_json or {})
            merged_meta.update(extracted.metadata)
            if extra_meta:
                merged_meta.update(extra_meta)
            if ts_source:
                merged_meta["timestamp_source"] = ts_source
            memory.metadata_json = merged_meta

            if ai_processor is not None:
                ai_processor.process_memory(memory=memory, raw_bytes=raw_bytes)

            memory.processing_status = "completed"
            memory.processing_error = None
            db.commit()
            db.refresh(memory)
            return MemoryUploadItemResult(
                file_name=memory.file_name,
                status="completed",
                memory=serialize_memory(memory),
            )
        except Exception as exc:
            logger.exception("Processing failed for memory %s (%s)", memory.id, memory.file_name)
            memory.processing_status = "failed"
            memory.processing_error = str(exc)
            db.commit()
            db.refresh(memory)
            return MemoryUploadItemResult(
                file_name=memory.file_name,
                status="failed",
                memory=serialize_memory(memory),
                error=str(exc),
            )

    def delete_memory(self, db: Session, memory: Memory) -> None:
        """Delete a memory record, its stored file, and any orphaned events."""
        linked_event_ids = [link.event_id for link in (memory.event_links or [])]
        object_key = memory.file_path
        _forget_dedupe_index(memory.user_id)
        db.delete(memory)
        db.flush()

        for event_id in linked_event_ids:
            remaining = db.query(EventMemory).filter(EventMemory.event_id == event_id).count()
            if remaining == 0:
                event = db.query(Event).filter(Event.id == event_id).first()
                if event is not None:
                    db.delete(event)

        db.commit()
        self.storage.delete_object(object_key)

    def delete_all_for_user(self, db: Session, user_id: str) -> int:
        """Delete all memories and events for a given user."""
        memories = db.query(Memory).filter(Memory.user_id == user_id).all()
        count = len(memories)
        object_keys = [m.file_path for m in memories]
        _forget_dedupe_index(user_id)

        db.query(Event).filter(Event.user_id == user_id).delete(synchronize_session=False)
        db.query(Memory).filter(Memory.user_id == user_id).delete(synchronize_session=False)
        db.commit()

        for key in object_keys:
            self.storage.delete_object(key)
        return count
