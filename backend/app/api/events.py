"""REST endpoints for event reconstruction, inspection, editing, merging, and splitting."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.intelligence.event_reconstruction import (
    _confidence_label,
    reconstruct_events_for_user,
)
from app.models.event import Event, EventMemory
from app.models.memory import Memory
from app.schemas.event import (
    EventListResponse,
    EventMemoryItem,
    EventMergeRequest,
    EventResponse,
    EventSplitRequest,
    EventSplitResponse,
    EventUpdateRequest,
    ReconstructRequest,
    ReconstructResponse,
)
from app.services.ingestion_service import serialize_memory
from app.utils.auth import get_current_user_id

router = APIRouter(prefix="/events", tags=["Events"])


def serialize_event(event: Event) -> EventResponse:
    """Serialize an Event ORM instance with its linked memories sorted chronologically."""
    links = sorted(
        [lnk for lnk in (event.memory_links or []) if lnk.memory is not None],
        key=lambda l: (l.memory.captured_at or l.memory.created_at),
    )
    items = [
        EventMemoryItem(
            memory=serialize_memory(lnk.memory),
            relevance_score=round(float(lnk.relevance_score), 3),
        )
        for lnk in links
    ]
    return EventResponse(
        id=event.id,
        user_id=event.user_id,
        title=event.title,
        summary=event.summary,
        start_time=event.start_time,
        end_time=event.end_time,
        location=event.location,
        confidence=round(float(event.confidence), 3),
        confidence_label=event.confidence_label or _confidence_label(float(event.confidence)),
        evidence=event.evidence if isinstance(event.evidence, list) else [],
        is_user_edited=event.is_user_edited,
        memory_count=len(items),
        memories=items,
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


def _get_user_event_or_404(db: Session, event_id: str, user_id: str) -> Event:
    event = (
        db.query(Event)
        .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
        .filter(Event.id == event_id, Event.user_id == user_id)
        .first()
    )
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    return event


@router.get("", response_model=EventListResponse)
def list_events(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """List reconstructed events for the current user."""
    events = (
        db.query(Event)
        .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
        .filter(Event.user_id == user_id)
        .order_by(desc(Event.start_time), desc(Event.created_at))
        .all()
    )
    return EventListResponse(total=len(events), items=[serialize_event(e) for e in events])


@router.get("/{event_id}", response_model=EventResponse)
def get_event(
    event_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Get a single event with its timeline of memories and reconstruction evidence."""
    event = _get_user_event_or_404(db, event_id, user_id)
    return serialize_event(event)


@router.post("/reconstruct", response_model=ReconstructResponse)
def reconstruct_events(
    payload: ReconstructRequest = ReconstructRequest(),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Run the cross-modal event reconstruction engine on the user's processed memories."""
    events, clustered_count = reconstruct_events_for_user(
        db=db,
        user_id=user_id,
        force_rebuild=payload.force_rebuild,
        link_threshold=payload.link_threshold,
    )
    return ReconstructResponse(
        reconstructed_events=len(events),
        total_memories_clustered=clustered_count,
        events=[serialize_event(e) for e in events],
    )


@router.patch("/{event_id}", response_model=EventResponse)
def update_event(
    event_id: str,
    payload: EventUpdateRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Allow users to correct an event's title, summary, dates, location, or associated memories."""
    event = _get_user_event_or_404(db, event_id, user_id)

    if payload.title is not None:
        event.title = payload.title.strip()
    if payload.summary is not None:
        event.summary = payload.summary.strip()
    if payload.start_time is not None:
        event.start_time = payload.start_time
    if payload.end_time is not None:
        event.end_time = payload.end_time
    if payload.location is not None:
        event.location = payload.location.strip() or None

    if payload.memory_ids is not None:
        valid_memories = (
            db.query(Memory)
            .filter(Memory.user_id == user_id, Memory.id.in_(payload.memory_ids))
            .all()
        )
        valid_ids = {m.id for m in valid_memories}
        missing = set(payload.memory_ids) - valid_ids
        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or unauthorized memory_ids: {', '.join(sorted(missing))}",
            )
        if not valid_memories:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="An event must retain at least one memory.",
            )

        db.query(EventMemory).filter(EventMemory.event_id == event.id).delete(synchronize_session=False)
        for mem in valid_memories:
            db.add(EventMemory(event_id=event.id, memory_id=mem.id, relevance_score=1.0))

    event.is_user_edited = True
    db.commit()
    db.refresh(event)
    return serialize_event(_get_user_event_or_404(db, event_id, user_id))


@router.post("/{event_id}/merge", response_model=EventResponse)
def merge_events(
    event_id: str,
    payload: EventMergeRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Merge one or more source events into the target event."""
    target = _get_user_event_or_404(db, event_id, user_id)
    source_ids = [sid for sid in payload.source_event_ids if sid != event_id]
    if not source_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one distinct source event ID to merge.",
        )

    sources = (
        db.query(Event)
        .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
        .filter(Event.user_id == user_id, Event.id.in_(source_ids))
        .all()
    )
    if len(sources) != len(set(source_ids)):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more source events were not found.",
        )

    existing_mem_ids = {lnk.memory_id for lnk in target.memory_links}
    all_times = [t for t in (target.start_time, target.end_time) if t is not None]

    for src in sources:
        if src.start_time:
            all_times.append(src.start_time)
        if src.end_time:
            all_times.append(src.end_time)
        if not target.location and src.location:
            target.location = src.location

        for lnk in src.memory_links:
            if lnk.memory_id not in existing_mem_ids:
                existing_mem_ids.add(lnk.memory_id)
                db.add(
                    EventMemory(
                        event_id=target.id,
                        memory_id=lnk.memory_id,
                        relevance_score=lnk.relevance_score,
                    )
                )
        db.delete(src)

    if payload.title:
        target.title = payload.title.strip()
    if all_times:
        target.start_time = min(all_times)
        target.end_time = max(all_times)
    target.is_user_edited = True
    evidence = list(target.evidence) if isinstance(target.evidence, list) else []
    evidence.append({
        "signal": "user_merge",
        "detail": f"User merged {len(sources)} event(s) into this event.",
        "score": 1.0,
    })
    target.evidence = evidence

    db.commit()
    return serialize_event(_get_user_event_or_404(db, target.id, user_id))


@router.post("/{event_id}/split", response_model=EventSplitResponse)
def split_event(
    event_id: str,
    payload: EventSplitRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Split selected memories from an existing event into a new event."""
    original = _get_user_event_or_404(db, event_id, user_id)
    current_links = {lnk.memory_id: lnk for lnk in original.memory_links}
    move_ids = [mid for mid in payload.memory_ids if mid in current_links]

    if not move_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="None of the specified memory_ids belong to this event.",
        )
    if len(move_ids) >= len(current_links):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot move all memories out of the original event; at least one must remain.",
        )

    moved_memories = [current_links[mid].memory for mid in move_ids if current_links[mid].memory is not None]
    moved_times = [m.captured_at or m.created_at for m in moved_memories]

    new_event = Event(
        user_id=user_id,
        title=(payload.new_title or f"{original.title} (Split)").strip(),
        summary=f"Split from '{original.title}' with {len(moved_memories)} memory item(s).",
        start_time=min(moved_times) if moved_times else original.start_time,
        end_time=max(moved_times) if moved_times else original.end_time,
        location=original.location,
        confidence=1.0,
        confidence_label="high",
        evidence=[{
            "signal": "user_split",
            "detail": f"Split by user from event '{original.title}'.",
            "score": 1.0,
        }],
        is_user_edited=True,
    )
    db.add(new_event)
    db.flush()

    for mid in move_ids:
        db.delete(current_links[mid])
        db.add(EventMemory(event_id=new_event.id, memory_id=mid, relevance_score=1.0))

    remaining_memories = [
        lnk.memory for mid, lnk in current_links.items() if mid not in set(move_ids) and lnk.memory is not None
    ]
    rem_times = [m.captured_at or m.created_at for m in remaining_memories]
    if rem_times:
        original.start_time = min(rem_times)
        original.end_time = max(rem_times)
    original.is_user_edited = True

    db.commit()
    return EventSplitResponse(
        original_event=serialize_event(_get_user_event_or_404(db, original.id, user_id)),
        new_event=serialize_event(_get_user_event_or_404(db, new_event.id, user_id)),
    )
