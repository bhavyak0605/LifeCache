"""Evidence-grounded RAG Memory Assistant with an evidence-only date path and optional, output-checked Ollama support."""

import logging
import re

import httpx
from sqlalchemy.orm import Session, joinedload

from app.api.events import serialize_event
from app.config import get_settings
from app.intelligence.date_parser import parse_date_windows
from app.intelligence.evidence_timeline import answer_date_question
from app.intelligence.retrieval import RankedMemoryHit, hybrid_search_memories
from app.models.event import Event, EventMemory
from app.schemas.assistant import AssistantAskResponse, CitationItem

logger = logging.getLogger("lifecache.assistant")


def _try_ollama_answer(question: str, evidence_context: str) -> str | None:
    """Call local Ollama (qwen2.5:3b) if running; return None cleanly if unavailable."""
    settings = get_settings()
    prompt = (
        "You are LifeCache, a strictly factual personal memory assistant.\n"
        "Answer the user's question using ONLY the memory evidence below.\n"
        "Rules:\n"
        "1. Never invent dates, people, locations, restaurants, or events not explicitly stated.\n"
        "2. Cite supporting memories inline using [M1], [M2], etc.\n"
        "3. If the evidence does not establish the answer, explicitly say so.\n"
        "4. Keep the response concise and distinguish confirmed facts from inferences.\n\n"
        f"MEMORY EVIDENCE:\n{evidence_context}\n\n"
        f"QUESTION: {question}\n"
        "ANSWER:"
    )

    try:
        base_url = settings.OLLAMA_BASE_URL.rstrip("/").replace("://localhost", "://127.0.0.1")
        with httpx.Client(
            timeout=httpx.Timeout(
                connect=0.4,
                read=float(settings.OLLAMA_TIMEOUT_SECONDS),
                write=2.0,
                pool=1.0,
            )
        ) as client:
            resp = client.post(
                f"{base_url}/api/generate",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.1},
                },
            )
            if resp.status_code == 200:
                text = (resp.json().get("response") or "").strip()
                if text:
                    return text
    except Exception as exc:
        logger.debug("Ollama unavailable (%s); using deterministic grounded synthesizer.", exc)
    return None


def _llm_answer_is_grounded(answer: str, evidence_context: str, evidence_count: int) -> bool:
    """Reject LLM text that cites missing evidence or introduces years/times not in the evidence."""
    cited = [int(n) for n in re.findall(r"\[M(\d+)\]", answer)]
    if not cited or any(n < 1 or n > evidence_count for n in cited):
        return False
    evidence_lower = evidence_context.lower()
    for year in re.findall(r"\b20\d{2}\b", answer):
        if year not in evidence_lower:
            return False
    for clock in re.findall(r"\b\d{1,2}:\d{2}\b", answer):
        if clock not in evidence_lower and clock.lstrip("0") not in evidence_lower:
            return False
    return True


def _synthesize_deterministic_answer(
    question: str,
    hits: list[RankedMemoryHit],
    related_events: list[Event],
) -> tuple[str, list[str], list[str]]:
    """Deterministic answer built directly from retrieved memory records (no invented content)."""
    confirmed_facts: list[str] = []
    inferences: list[str] = []

    for idx, hit in enumerate(hits, start=1):
        mem = hit.memory
        dt = (mem.captured_at or mem.created_at)
        date_str = dt.strftime("%b %d, %Y %H:%M") if dt else "unknown timestamp"
        excerpt = (mem.content or mem.extracted_text or mem.image_description or mem.file_name).strip()
        excerpt_short = " ".join(excerpt.split())[:180]
        confirmed_facts.append(
            f"[M{idx}] ({mem.source_type}, {mem.file_name}, {date_str}): {excerpt_short}"
        )

    for ev in related_events[:3]:
        inferences.append(
            f"Event grouping '{ev.title}' ({ev.confidence_label} heuristic confidence, {len(ev.memory_links)} item(s)) links related records."
        )

    lead_lines = [
        f"Based on {len(hits)} retrieved memory record(s) in your LifeCache:"
    ]
    for fact in confirmed_facts[:4]:
        lead_lines.append(f"- {fact}")

    if related_events:
        ev_titles = ", ".join(f"'{e.title}'" for e in related_events[:2])
        lead_lines.append(f"\nAssociated reconstructed event(s): {ev_titles}.")

    return "\n".join(lead_lines), confirmed_facts, inferences


def answer_question(
    db: Session,
    user_id: str,
    question: str,
    top_k: int = 6,
    use_llm: bool = True,
) -> AssistantAskResponse:
    """Run hybrid retrieval + evidence verification + grounded answer generation."""
    settings = get_settings()

    # Questions that name explicit dates are answered deterministically from stored
    # capture times: no semantic guessing and no LLM, so nothing can be invented.
    date_windows = parse_date_windows(question)
    if date_windows:
        return answer_date_question(db=db, user_id=user_id, question=question, windows=date_windows)

    intent, hits = hybrid_search_memories(
        db=db,
        user_id=user_id,
        query=question,
        limit=top_k,
    )

    # Filter to genuinely grounded hits (either lexical/entity match or strong semantic/visual match)
    strong_hits = [
        h for h in hits
        if (
            "keyword" in h.matched_signals
            or "entity" in h.matched_signals
            or "event_context" in h.matched_signals
            or h.score >= 0.34
        )
    ]

    if not strong_hits:
        return AssistantAskResponse(
            question=question,
            answer=(
                "The available memories do not establish an answer to this question. "
                "No imported photos, screenshots, documents, or notes contain sufficient matching evidence."
            ),
            sufficient_evidence=False,
            evidence_status="insufficient_evidence",
            generation_mode="deterministic_grounded",
            confirmed_facts=[],
            inferences=[],
            citations=[],
            related_events=[],
        )

    # Collect related events
    event_ids: list[str] = []
    for hit in strong_hits:
        for link in hit.memory.event_links or []:
            if link.event_id not in event_ids:
                event_ids.append(link.event_id)

    related_events: list[Event] = []
    if event_ids:
        related_events = (
            db.query(Event)
            .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
            .filter(Event.user_id == user_id, Event.id.in_(event_ids))
            .all()
        )

    citations: list[CitationItem] = []
    evidence_lines: list[str] = []
    for idx, hit in enumerate(strong_hits, start=1):
        mem = hit.memory
        first_link = mem.event_links[0] if mem.event_links else None
        ev_id = first_link.event_id if first_link else None
        ev_title = first_link.event.title if (first_link and first_link.event) else None
        excerpt = hit.snippet or mem.file_name

        citations.append(
            CitationItem(
                memory_id=mem.id,
                file_name=mem.file_name,
                source_type=mem.source_type,
                captured_at=mem.captured_at or mem.created_at,
                excerpt=excerpt,
                relevance_score=hit.score,
                file_url=f"{settings.API_PREFIX}/memories/{mem.id}/file",
                event_id=ev_id,
                event_title=ev_title,
            )
        )
        dt_str = (mem.captured_at or mem.created_at).isoformat() if (mem.captured_at or mem.created_at) else "unknown"
        evidence_lines.append(
            f"[M{idx}] type={mem.source_type} | file={mem.file_name} | captured_at={dt_str} | "
            f"event={ev_title or 'none'} | content={excerpt}"
        )

    det_answer, confirmed_facts, inferences = _synthesize_deterministic_answer(
        question=question,
        hits=strong_hits,
        related_events=related_events,
    )

    generation_mode = "deterministic_grounded"
    final_answer = det_answer
    if use_llm:
        llm_answer = _try_ollama_answer(question, "\n".join(evidence_lines))
        if llm_answer and _llm_answer_is_grounded(llm_answer, "\n".join(evidence_lines), len(evidence_lines)):
            final_answer = llm_answer
            generation_mode = "ollama"
        elif llm_answer:
            logger.warning("Discarded ungrounded LLM answer; using deterministic grounded answer.")

    return AssistantAskResponse(
        question=question,
        answer=final_answer,
        sufficient_evidence=True,
        evidence_status="grounded",
        generation_mode=generation_mode,
        confirmed_facts=confirmed_facts,
        inferences=inferences,
        citations=citations,
        related_events=[serialize_event(e) for e in related_events],
    )
