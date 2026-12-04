"""REST endpoints for hybrid memory search and grounded AI assistant Q&A."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.intelligence.rag_assistant import answer_question
from app.intelligence.retrieval import hybrid_search_memories
from app.schemas.assistant import (
    AssistantAskRequest,
    AssistantAskResponse,
    SearchHit,
    SearchRequest,
    SearchResponse,
)
from app.services.ingestion_service import serialize_memory
from app.utils.auth import get_current_user_id

router = APIRouter(tags=["Search & Assistant"])


@router.post("/search", response_model=SearchResponse)
def search_memories(
    payload: SearchRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Search user memories across semantic, visual CLIP, keyword, temporal, and event signals."""
    intent, hits = hybrid_search_memories(
        db=db,
        user_id=user_id,
        query=payload.query,
        source_type=payload.source_type,
        date_from=payload.date_from,
        date_to=payload.date_to,
        event_id=payload.event_id,
        limit=payload.limit,
    )
    return SearchResponse(
        query=payload.query,
        parsed_filters=intent.to_dict(),
        total_hits=len(hits),
        hits=[
            SearchHit(
                memory=serialize_memory(h.memory),
                score=h.score,
                matched_signals=h.matched_signals,
                snippet=h.snippet,
            )
            for h in hits
        ],
    )


@router.post("/assistant/ask", response_model=AssistantAskResponse)
def ask_assistant(
    payload: AssistantAskRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Ask a natural-language question answered strictly from retrieved memory evidence."""
    return answer_question(
        db=db,
        user_id=user_id,
        question=payload.question,
        top_k=payload.top_k,
        use_llm=payload.use_llm,
    )
