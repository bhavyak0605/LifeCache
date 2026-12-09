"""REST endpoints for memory upload, retrieval, reprocessing, and deletion."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models.event import EventMemory
from app.models.memory import Memory
from app.schemas.memory import (
    MemoryListResponse,
    MemoryResponse,
    MemoryUploadResponse,
    NoteCreateRequest,
)
from app.services.ingestion_service import IngestionService, known_asset_ids, serialize_memory
from app.services.storage_service import StorageService
from app.utils.auth import get_current_user_id

router = APIRouter(prefix="/memories", tags=["Memories"])


def _get_ai_processor():
    # Imported lazily so Phase 2 ingestion works cleanly before and after Phase 3 AI setup
    try:
        from app.intelligence.pipeline import get_memory_intelligence_pipeline

        return get_memory_intelligence_pipeline()
    except ImportError:
        return None


@router.post("/upload", response_model=MemoryUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_memories(
    files: list[UploadFile] = File(...),
    captured_at: Optional[datetime] = Form(default=None),
    note_text: Optional[str] = Form(default=None),
    # Sent by the automatic gallery scan. Used only when the file itself has no EXIF time/GPS,
    # and asset_id lets the server skip photos it already has.
    asset_id: Optional[str] = Form(default=None, max_length=200),
    device_captured_at: Optional[datetime] = Form(default=None),
    device_latitude: Optional[float] = Form(default=None, ge=-90.0, le=90.0),
    device_longitude: Optional[float] = Form(default=None, ge=-180.0, le=180.0),
    device_time_source: Optional[str] = Form(default=None, max_length=40),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Upload one or more photos, screenshots, PDFs, notes, or audio files."""
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one file must be provided.",
        )

    service = IngestionService()
    ai_processor = _get_ai_processor()
    results = []

    for upload in files:
        raw_bytes = await upload.read()
        item_result = service.ingest_file(
            db=db,
            user_id=user_id,
            filename=upload.filename or "memory",
            raw_bytes=raw_bytes,
            override_captured_at=captured_at,
            note_text=note_text,
            ai_processor=ai_processor,
            asset_id=asset_id,
            device_captured_at=device_captured_at,
            device_latitude=device_latitude,
            device_longitude=device_longitude,
            device_time_source=device_time_source,
        )
        results.append(item_result)

    succeeded = sum(1 for r in results if r.status == "completed")
    failed = len(results) - succeeded
    return MemoryUploadResponse(
        total_files=len(results),
        succeeded=succeeded,
        failed=failed,
        results=results,
    )


class KnownAssetsRequest(BaseModel):
    asset_ids: list[str] = Field(default_factory=list)


@router.post("/known-assets")
def check_known_assets(
    payload: KnownAssetsRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Tell the phone which gallery photos the server already has (server is the source of truth)."""
    ids = [a for a in payload.asset_ids[:1000] if a and len(a) <= 200]
    return {"known": known_asset_ids(db, user_id, ids)}


@router.delete("/failed", status_code=status.HTTP_200_OK)
def delete_failed_memories(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Remove memories whose processing failed (they hold no usable data). Defined before
    the /{memory_id} routes so 'failed' is not mistaken for an id."""
    failed = (
        db.query(Memory)
        .options(joinedload(Memory.event_links))
        .filter(Memory.user_id == user_id, Memory.processing_status == "failed")
        .all()
    )
    service = IngestionService()
    for memory in failed:
        service.delete_memory(db=db, memory=memory)
    return {"status": "deleted_failed", "deleted_memories": len(failed)}


@router.delete("/undated-photos", status_code=status.HTTP_200_OK)
def delete_undated_photos(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Remove photos/screenshots whose only known date is the import time. They can then be
    re-imported from the gallery with their real date. Documents, audio and notes are kept."""
    rows = (
        db.query(Memory)
        .options(joinedload(Memory.event_links))
        .filter(Memory.user_id == user_id, Memory.source_type.in_(["photo", "screenshot"]))
        .all()
    )
    targets = [m for m in rows if (m.metadata_json or {}).get("timestamp_source") == "upload_time"]
    service = IngestionService()
    for memory in targets:
        service.delete_memory(db=db, memory=memory)
    return {"status": "deleted_undated_photos", "deleted_memories": len(targets)}


@router.post("/note", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
def create_note_memory(
    payload: NoteCreateRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Create a personal text note memory directly."""
    service = IngestionService()
    memory = service.ingest_note(
        db=db,
        user_id=user_id,
        payload=payload,
        ai_processor=_get_ai_processor(),
    )
    return serialize_memory(memory)


@router.get("", response_model=MemoryListResponse)
def list_memories(
    source_type: Optional[str] = Query(default=None),
    processing_status: Optional[str] = Query(default=None),
    event_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """List memories belonging to the current user in reverse chronological order."""
    query = (
        db.query(Memory)
        .options(joinedload(Memory.event_links).joinedload(EventMemory.event))
        .filter(Memory.user_id == user_id)
    )
    if source_type:
        query = query.filter(Memory.source_type == source_type)
    if processing_status:
        query = query.filter(Memory.processing_status == processing_status)
    if event_id:
        query = query.join(EventMemory, EventMemory.memory_id == Memory.id).filter(
            EventMemory.event_id == event_id
        )

    total = query.count()
    items = (
        query.order_by(desc(Memory.captured_at), desc(Memory.created_at))
        .offset(offset)
        .limit(limit)
        .all()
    )
    return MemoryListResponse(total=total, items=[serialize_memory(m) for m in items])


@router.get("/{memory_id}", response_model=MemoryResponse)
def get_memory(
    memory_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Retrieve details for a single memory."""
    memory = (
        db.query(Memory)
        .options(joinedload(Memory.event_links).joinedload(EventMemory.event))
        .filter(Memory.id == memory_id, Memory.user_id == user_id)
        .first()
    )
    if memory is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")
    return serialize_memory(memory, resolve_online=True)


@router.get("/{memory_id}/file")
def get_memory_file(
    memory_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Stream the private stored media file for an authorized user."""
    memory = (
        db.query(Memory)
        .filter(Memory.id == memory_id, Memory.user_id == user_id)
        .first()
    )
    if memory is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")

    storage = StorageService()
    try:
        data = storage.read_bytes(memory.file_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return Response(
        content=data,
        media_type=memory.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{memory.file_name}"',
            "Cache-Control": "private, max-age=300",
        },
    )


@router.post("/{memory_id}/reprocess", response_model=MemoryResponse)
def reprocess_memory(
    memory_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Re-run metadata extraction and AI processing on a memory."""
    memory = (
        db.query(Memory)
        .options(joinedload(Memory.event_links).joinedload(EventMemory.event))
        .filter(Memory.id == memory_id, Memory.user_id == user_id)
        .first()
    )
    if memory is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")

    service = IngestionService()
    updated = service.reprocess_memory(db=db, memory=memory, ai_processor=_get_ai_processor())
    return serialize_memory(updated)


@router.delete("/{memory_id}", status_code=status.HTTP_200_OK)
def delete_memory(
    memory_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Delete a memory and its private stored file."""
    memory = (
        db.query(Memory)
        .options(joinedload(Memory.event_links))
        .filter(Memory.id == memory_id, Memory.user_id == user_id)
        .first()
    )
    if memory is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")

    service = IngestionService()
    service.delete_memory(db=db, memory=memory)
    return {"status": "deleted", "memory_id": memory_id}


@router.delete("", status_code=status.HTTP_200_OK)
def delete_all_memories(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Delete all memories, events, and private files for the current user."""
    service = IngestionService()
    deleted_count = service.delete_all_for_user(db=db, user_id=user_id)
    return {"status": "deleted_all", "deleted_memories": deleted_count}
