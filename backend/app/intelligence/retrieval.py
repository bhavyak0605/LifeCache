"""Hybrid memory retrieval engine combining semantic, CLIP visual, keyword, temporal, metadata, and event signals."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
from typing import Any

from sqlalchemy.orm import Session, joinedload

from app.intelligence.embeddings import get_embedding_manager
from app.intelligence.entity_extractor import extract_entities_and_keywords
from app.intelligence.similarity import cosine_similarity
from app.models.event import Event, EventMemory
from app.models.memory import Memory


_MONTH_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_QUERY_STOPWORDS = {
    "what", "when", "where", "which", "who", "how", "did", "do", "does", "was", "were",
    "the", "a", "an", "in", "on", "at", "to", "for", "from", "of", "my", "me", "i",
    "about", "during", "after", "before", "show", "tell", "find", "related", "these",
    "those", "that", "this", "is", "are", "with", "and", "or", "last", "past",
    "happened", "attend", "attended", "visit", "visited", "save", "saved", "appear",
    "records", "event", "events", "memories", "memory",
}


@dataclass
class QueryIntent:
    raw_query: str
    tokens: list[str] = field(default_factory=list)
    preferred_source_types: list[str] = field(default_factory=list)
    target_month: int | None = None
    target_year: int | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tokens": self.tokens,
            "preferred_source_types": self.preferred_source_types,
            "target_month": self.target_month,
            "target_year": self.target_year,
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "date_to": self.date_to.isoformat() if self.date_to else None,
        }


@dataclass
class RankedMemoryHit:
    memory: Memory
    score: float
    matched_signals: list[str]
    snippet: str


def parse_query_intent(query: str, now: datetime | None = None) -> QueryIntent:
    """Extract temporal windows, media type requests, and informative tokens from a query."""
    ref_now = now or datetime.now(timezone.utc)
    lower = query.lower()

    # Source type preferences
    preferred_types: list[str] = []
    if any(w in lower for w in ("photo", "photos", "photograph", "photographs", "picture", "pictures")):
        preferred_types.append("photo")
    if any(w in lower for w in ("screenshot", "screenshots", "confirmation", "receipt")):
        preferred_types.append("screenshot")
    if any(w in lower for w in ("document", "documents", "pdf", "pdfs", "schedule", "file")):
        preferred_types.append("document")
    if any(w in lower for w in ("note", "notes", "memo")):
        preferred_types.append("note")

    # Temporal hints
    date_from: datetime | None = None
    date_to: datetime | None = None
    target_month: int | None = None
    target_year: int | None = None

    if "yesterday" in lower:
        yday = (ref_now - timedelta(days=1)).date()
        date_from = datetime(yday.year, yday.month, yday.day, tzinfo=timezone.utc)
        date_to = date_from + timedelta(days=1)
    elif "today" in lower:
        tday = ref_now.date()
        date_from = datetime(tday.year, tday.month, tday.day, tzinfo=timezone.utc)
        date_to = date_from + timedelta(days=1)
    elif "last weekend" in lower:
        # Most recent Saturday-Sunday
        days_since_sun = (ref_now.weekday() + 1) % 7
        sun = (ref_now - timedelta(days=days_since_sun or 7)).date()
        sat = sun - timedelta(days=1)
        date_from = datetime(sat.year, sat.month, sat.day, tzinfo=timezone.utc)
        date_to = datetime(sun.year, sun.month, sun.day, 23, 59, 59, tzinfo=timezone.utc)
    elif "last month" in lower:
        first_this_month = datetime(ref_now.year, ref_now.month, 1, tzinfo=timezone.utc)
        last_month_end = first_this_month - timedelta(seconds=1)
        date_from = datetime(last_month_end.year, last_month_end.month, 1, tzinfo=timezone.utc)
        date_to = first_this_month

    for m_name, m_num in _MONTH_MAP.items():
        if re.search(rf"\b{m_name}\b", lower):
            target_month = m_num
            break

    year_match = re.search(r"\b(20\d{2})\b", lower)
    if year_match:
        target_year = int(year_match.group(1))

    raw_tokens = re.findall(r"[a-zA-Z0-9']+", lower)
    tokens: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        if len(tok) >= 2 and tok not in _QUERY_STOPWORDS and tok not in _MONTH_MAP and tok not in seen:
            seen.add(tok)
            tokens.append(tok)

    return QueryIntent(
        raw_query=query,
        tokens=tokens,
        preferred_source_types=preferred_types,
        target_month=target_month,
        target_year=target_year,
        date_from=date_from,
        date_to=date_to,
    )


def _memory_searchable_text(memory: Memory) -> str:
    parts = [
        memory.file_name or "",
        memory.content or "",
        memory.extracted_text or "",
        memory.image_description or "",
    ]
    entities = (memory.metadata_json or {}).get("entities") or {}
    for key in ("people", "locations", "organizations", "event_names", "activities", "dates_times"):
        vals = entities.get(key) or []
        if vals:
            parts.append(" ".join(str(v) for v in vals))

    for link in memory.event_links or []:
        if link.event is not None:
            parts.append(link.event.title or "")
            parts.append(link.event.location or "")
            parts.append(link.event.summary or "")

    return "\n".join(p for p in parts if p).strip()


def _build_snippet(memory: Memory, query_tokens: list[str]) -> str:
    text = (memory.content or memory.extracted_text or memory.image_description or memory.file_name or "").strip()
    if not text:
        return memory.file_name
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in lines:
        low = ln.lower()
        if any(tok in low for tok in query_tokens):
            return ln[:240]
    return " ".join(lines)[:240]


def hybrid_search_memories(
    db: Session,
    user_id: str,
    query: str,
    source_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    event_id: str | None = None,
    limit: int = 10,
) -> tuple[QueryIntent, list[RankedMemoryHit]]:
    """Run hybrid retrieval across semantic vectors, CLIP image space, keywords, metadata, time, and events."""
    intent = parse_query_intent(query)
    eff_date_from = date_from or intent.date_from
    eff_date_to = date_to or intent.date_to

    q = (
        db.query(Memory)
        .options(joinedload(Memory.event_links).joinedload(EventMemory.event))
        .filter(Memory.user_id == user_id, Memory.processing_status == "completed")
    )
    if source_type:
        q = q.filter(Memory.source_type == source_type)
    if event_id:
        q = q.join(EventMemory, EventMemory.memory_id == Memory.id).filter(EventMemory.event_id == event_id)

    candidates = q.all()
    if not candidates:
        return intent, []

    emb_mgr = get_embedding_manager()
    query_text_vec = emb_mgr.encode_text(query)
    query_clip_vec = emb_mgr.encode_clip_text(query)
    query_entities = extract_entities_and_keywords(query).all_entity_tokens()

    # Precompute document frequencies across candidate corpus for IDF-weighted keyword ranking
    searchable_by_id: dict[str, str] = {}
    searchable_tokens_by_id: dict[str, set[str]] = {}
    doc_freq: dict[str, int] = {tok: 0 for tok in intent.tokens}

    for mem in candidates:
        searchable = _memory_searchable_text(mem).lower()
        searchable_by_id[mem.id] = searchable
        toks = set(re.findall(r"[a-zA-Z0-9']+", searchable))
        searchable_tokens_by_id[mem.id] = toks
        for q_tok in intent.tokens:
            if q_tok in toks or q_tok in searchable:
                doc_freq[q_tok] = doc_freq.get(q_tok, 0) + 1

    import math
    n_docs = max(1, len(candidates))
    token_weights = {
        q_tok: math.log(1.0 + (n_docs / (1.0 + doc_freq.get(q_tok, 0))))
        for q_tok in intent.tokens
    }
    total_token_weight = sum(token_weights.values()) or 1.0

    # Step 1: score individual memories
    direct_scores: dict[str, tuple[float, list[str]]] = {}
    matched_event_ids: dict[str, float] = {}

    for mem in candidates:
        signals: list[str] = []
        mem_dt = mem.captured_at or mem.created_at
        if mem_dt and mem_dt.tzinfo is None:
            mem_dt = mem_dt.replace(tzinfo=timezone.utc)

        # Hard date range filter if explicitly requested
        if eff_date_from and mem_dt and mem_dt < eff_date_from:
            continue
        if eff_date_to and mem_dt and mem_dt > eff_date_to:
            continue

        # 1. Text semantic similarity
        sem_text = cosine_similarity(query_text_vec, mem.text_embedding)
        if sem_text >= 0.25:
            signals.append("semantic_text")

        # 2. Visual CLIP similarity (for photos/screenshots)
        sem_clip = cosine_similarity(query_clip_vec, mem.image_embedding) if mem.image_embedding else 0.0
        if sem_clip >= 0.22:
            signals.append("clip_visual")

        # 3. IDF-weighted keyword overlap
        searchable = searchable_by_id[mem.id]
        searchable_tokens = searchable_tokens_by_id[mem.id]
        token_hits = [tok for tok in intent.tokens if tok in searchable_tokens or tok in searchable]
        matched_weight = sum(token_weights.get(tok, 1.0) for tok in token_hits)
        kw_score = (matched_weight / total_token_weight) if intent.tokens else 0.0
        if token_hits:
            signals.append("keyword")

        # 4. Entity match
        mem_entities_dict = (mem.metadata_json or {}).get("entities") or {}
        mem_ent_tokens: set[str] = set()
        for k in ("people", "locations", "organizations", "event_names", "activities"):
            for v in mem_entities_dict.get(k) or []:
                mem_ent_tokens.add(str(v).lower())
        ent_overlap = len(query_entities.intersection(mem_ent_tokens))
        ent_score = min(1.0, ent_overlap * 0.4)
        if ent_overlap > 0:
            signals.append("entity")

        # 5. Temporal month/year match boost
        time_boost = 0.0
        if intent.target_month is not None and mem_dt is not None:
            if mem_dt.month == intent.target_month and (
                intent.target_year is None or mem_dt.year == intent.target_year
            ):
                time_boost = 0.14
                signals.append("timestamp")

        # 6. Media source_type preference boost (only adds meaningful boost when content matches)
        type_boost = 0.0
        if intent.preferred_source_types and mem.source_type in intent.preferred_source_types:
            type_boost = 0.12
            signals.append("source_type")

        combined = (
            (0.38 * sem_text)
            + (0.17 * sem_clip)
            + (0.30 * kw_score)
            + (0.15 * ent_score)
            + time_boost
            + (type_boost if (kw_score > 0 or sem_text >= 0.25 or sem_clip >= 0.22 or time_boost > 0) else 0.0)
        )
        combined = round(min(1.0, combined), 4)
        direct_scores[mem.id] = (combined, signals)

        # Track strongly matched events for sibling event-context expansion
        if combined >= 0.28:
            for link in mem.event_links or []:
                prev = matched_event_ids.get(link.event_id, 0.0)
                if combined > prev:
                    matched_event_ids[link.event_id] = combined

    # Step 2: event-based retrieval expansion (e.g., "Show me the photographs from my college event")
    hits: list[RankedMemoryHit] = []
    for mem in candidates:
        if mem.id not in direct_scores:
            continue
        score, signals = direct_scores[mem.id]
        sig_list = list(signals)

        # Boost sibling memories belonging to a strongly matched event
        best_event_boost = 0.0
        for link in mem.event_links or []:
            ev_strength = matched_event_ids.get(link.event_id, 0.0)
            if ev_strength >= 0.28:
                boost = 0.18 * ev_strength
                if intent.preferred_source_types and mem.source_type in intent.preferred_source_types:
                    boost += 0.14
                best_event_boost = max(best_event_boost, boost)

        if best_event_boost > 0 and score < 0.75:
            score = round(min(1.0, max(score, best_event_boost) + (0.5 * best_event_boost if score > 0.15 else 0.0)), 4)
            if "event_context" not in sig_list:
                sig_list.append("event_context")

        # Keep only hits with actual signal (avoid returning total noise)
        if score >= 0.16 or (intent.target_month is not None and "timestamp" in sig_list):
            hits.append(
                RankedMemoryHit(
                    memory=mem,
                    score=score,
                    matched_signals=sig_list,
                    snippet=_build_snippet(mem, intent.tokens),
                )
            )

    hits.sort(key=lambda h: h.score, reverse=True)
    return intent, hits[:limit]
