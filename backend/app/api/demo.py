"""Demonstration mode endpoint that imports the synthetic sample_data files through the real pipeline."""

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.events import serialize_event
from app.database import get_db
from app.models.memory import Memory
from app.intelligence.event_reconstruction import reconstruct_events_for_user
from app.intelligence.pipeline import get_memory_intelligence_pipeline
from app.services.ingestion_service import IngestionService
from app.utils.auth import get_current_user_id

router = APIRouter(prefix="/demo", tags=["Demo"])

_SAMPLE_DATA_DIR = Path(__file__).resolve().parent.parent.parent.parent / "sample_data"

_SAMPLE_TIMESTAMPS = {
    "2026-02-14_entrepreneurship_summit_schedule.pdf": datetime(2026, 2, 14, 9, 45, tzinfo=timezone.utc),
    "2026-02-14_organizer_meeting_note.txt": datetime(2026, 2, 14, 15, 30, tzinfo=timezone.utc),
    "Screenshot_20260214_091500_registration.png": datetime(2026, 2, 14, 9, 15, tzinfo=timezone.utc),
}


def _delete_sample_memories(db: Session, user_id: str) -> int:
    """Delete only memories that were imported from sample_data (tagged is_sample)."""
    ingestion = IngestionService()
    rows = db.query(Memory).filter(Memory.user_id == user_id).all()
    sample = [m for m in rows if (m.metadata_json or {}).get("is_sample")]
    for memory in sample:
        ingestion.delete_memory(db=db, memory=memory)
    return len(sample)


@router.delete("/sample", status_code=status.HTTP_200_OK)
def delete_sample_dataset(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Remove the synthetic sample memories and rebuild events. Your own photos are untouched."""
    removed = _delete_sample_memories(db, user_id)
    reconstruct_events_for_user(db=db, user_id=user_id, force_rebuild=True)
    return {"status": "sample_removed", "deleted_memories": removed}


@router.post("/seed", status_code=status.HTTP_201_CREATED)
def seed_demo_dataset(
    reset_existing: bool = True,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Ingest all synthetic sample_data files using the real AI pipeline and reconstruct events."""
    if not _SAMPLE_DATA_DIR.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="sample_data directory not found.",
        )

    files = sorted(p for p in _SAMPLE_DATA_DIR.rglob("*") if p.is_file())
    if not files:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No sample files found inside sample_data/.",
        )

    ingestion = IngestionService()
    if reset_existing:
        # Only previously loaded SAMPLE memories are replaced; the user's own photos are kept.
        _delete_sample_memories(db, user_id)

    ai_pipeline = get_memory_intelligence_pipeline()
    imported = 0
    failed = 0
    for path in files:
        res = ingestion.ingest_file(
            db=db,
            user_id=user_id,
            filename=path.name,
            raw_bytes=path.read_bytes(),
            override_captured_at=_SAMPLE_TIMESTAMPS.get(path.name),
            ai_processor=ai_pipeline,
            extra_metadata={"is_sample": True},
        )
        if res.status == "completed":
            imported += 1
        else:
            failed += 1

    events, clustered = reconstruct_events_for_user(
        db=db,
        user_id=user_id,
        force_rebuild=True,
    )

    return {
        "status": "seeded",
        "imported_memories": imported,
        "failed_memories": failed,
        "reconstructed_events": len(events),
        "total_memories_clustered": clustered,
        "events": [serialize_event(e) for e in events],
    }
