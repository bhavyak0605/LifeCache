"""Weighted multi-signal Event Reconstruction Engine with DBSCAN clustering and cohesion guards."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any

import numpy as np
from sklearn.cluster import DBSCAN
from sqlalchemy.orm import Session, joinedload

from app.config import Settings, get_settings
from app.intelligence.similarity import (
    cosine_similarity,
    entity_overlap_score,
    geo_similarity,
    temporal_similarity,
)
from app.models.event import Event, EventMemory
from app.models.memory import Memory

logger = logging.getLogger("lifecache.events")


@dataclass
class PairwiseSignal:
    temporal_score: float
    semantic_score: float
    entity_score: float
    geo_score: float
    cross_modal_score: float
    weighted_score: float
    can_link: bool
    shared_entities: list[str] = field(default_factory=list)
    distance_km: float | None = None
    time_diff_hours: float | None = None
    reasons: list[str] = field(default_factory=list)


def _memory_entity_sets(memory: Memory) -> tuple[set[str], set[str]]:
    entities_dict = (memory.metadata_json or {}).get("entities") or {}
    entity_tokens: set[str] = set()
    for key in ("people", "locations", "organizations", "event_names", "activities"):
        for val in entities_dict.get(key) or []:
            cleaned = str(val).strip().lower()
            if cleaned:
                entity_tokens.add(cleaned)
    keywords = {
        str(k).strip().lower()
        for k in (entities_dict.get("keywords") or [])
        if str(k).strip()
    }
    return entity_tokens, keywords


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_pairwise_signals(
    mem_a: Memory,
    mem_b: Memory,
    settings: Settings | None = None,
    link_threshold: float = 0.36,
) -> PairwiseSignal:
    """Compute multi-modal pairwise similarity and anti-false-merge cohesion decision."""
    cfg = settings or get_settings()

    dt_a = _ensure_utc(mem_a.captured_at or mem_a.created_at)
    dt_b = _ensure_utc(mem_b.captured_at or mem_b.created_at)
    t_score = temporal_similarity(dt_a, dt_b)
    diff_hours = round(abs((dt_a - dt_b).total_seconds()) / 3600.0, 2) if (dt_a and dt_b) else None

    # Text semantic similarity (384-d) and visual similarity (512-d)
    text_sim = cosine_similarity(mem_a.text_embedding, mem_b.text_embedding)
    img_sim = cosine_similarity(mem_a.image_embedding, mem_b.image_embedding)

    # Combine available semantic modalities without penalizing cross-modal doc-image pairs
    semantic_candidates = [s for s in (text_sim, img_sim) if s > 0.0]
    sem_score = max(semantic_candidates) if semantic_candidates else 0.0
    if text_sim > 0.0 and img_sim > 0.0:
        sem_score = (0.65 * text_sim) + (0.35 * img_sim)

    ent_a, kw_a = _memory_entity_sets(mem_a)
    ent_b, kw_b = _memory_entity_sets(mem_b)
    ent_score, shared_entities = entity_overlap_score(ent_a, ent_b, kw_a, kw_b)

    g_score, dist_km = geo_similarity(mem_a.latitude, mem_a.longitude, mem_b.latitude, mem_b.longitude)

    # Adaptive normalization over active weights when GPS or image modalities are absent
    active_weights = {
        "temporal": cfg.WEIGHT_TEMPORAL,
        "semantic": cfg.WEIGHT_SEMANTIC,
        "entity": cfg.WEIGHT_ENTITY,
    }
    active_scores = {
        "temporal": t_score,
        "semantic": sem_score,
        "entity": ent_score,
    }
    if dist_km is not None:
        active_weights["geo"] = cfg.WEIGHT_GEO
        active_scores["geo"] = g_score

    weight_sum = sum(active_weights.values()) or 1.0
    weighted = sum(active_weights[k] * active_scores[k] for k in active_weights) / weight_sum

    # Anti-false-merge guard: NEVER link unrelated memories solely due to same-day timestamp!
    has_content_corroboration = (
        sem_score >= 0.30
        or ent_score >= 0.16
        or (g_score >= 0.65 and t_score >= 0.45)
    )
    # Also veto linking if both have GPS coordinates and they are > 5 km apart with weak semantic link
    far_apart_veto = dist_km is not None and dist_km > 5.0 and ent_score < 0.35

    can_link = (weighted >= link_threshold) and has_content_corroboration and not far_apart_veto

    reasons: list[str] = []
    if diff_hours is not None and t_score >= 0.35:
        reasons.append(f"Captured within {diff_hours:.1f} hours")
    if sem_score >= 0.30:
        reasons.append(f"Semantic similarity {sem_score:.2f}")
    if shared_entities:
        reasons.append(f"Shared context: {', '.join(shared_entities[:4])}")
    if dist_km is not None and g_score >= 0.4:
        reasons.append(f"Location within {dist_km:.2f} km")

    return PairwiseSignal(
        temporal_score=round(t_score, 4),
        semantic_score=round(sem_score, 4),
        entity_score=round(ent_score, 4),
        geo_score=round(g_score, 4),
        cross_modal_score=round(img_sim, 4),
        weighted_score=round(weighted, 4),
        can_link=can_link,
        shared_entities=shared_entities,
        distance_km=dist_km,
        time_diff_hours=diff_hours,
        reasons=reasons,
    )


def _confidence_label(score: float) -> str:
    if score >= 0.70:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


def _derive_event_title(memories: list[Memory]) -> str:
    """Choose a grounded event title strictly from extracted event names, orgs, locations, or filenames."""
    event_names: Counter[str] = Counter()
    orgs: Counter[str] = Counter()
    locations: Counter[str] = Counter()
    keywords: Counter[str] = Counter()

    for m in memories:
        entities = (m.metadata_json or {}).get("entities") or {}
        for item in entities.get("event_names") or []:
            event_names[item] += 1
        for item in entities.get("organizations") or []:
            orgs[item] += 1
        for item in entities.get("locations") or []:
            locations[item] += 1
        for item in entities.get("keywords") or []:
            if len(item) >= 4:
                keywords[item] += 1

    if event_names:
        return event_names.most_common(1)[0][0]
    if orgs and locations:
        return f"{orgs.most_common(1)[0][0]} — {locations.most_common(1)[0][0]}"
    if orgs:
        return f"{orgs.most_common(1)[0][0]} Activity"
    if locations:
        return f"Visit to {locations.most_common(1)[0][0]}"
    if keywords:
        top_words = [w.capitalize() for w, _ in keywords.most_common(2)]
        return " ".join(top_words) + " Memory"

    # Fallback to clean filename stem of earliest memory
    first_name = memories[0].file_name.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").strip()
    return first_name.title() if first_name else "Personal Memory"


def _derive_event_location(memories: list[Memory]) -> str | None:
    locations: Counter[str] = Counter()
    gps_points: list[tuple[float, float]] = []
    for m in memories:
        entities = (m.metadata_json or {}).get("entities") or {}
        for loc in entities.get("locations") or []:
            locations[loc] += 1
        if m.latitude is not None and m.longitude is not None:
            gps_points.append((m.latitude, m.longitude))

    if locations:
        return locations.most_common(1)[0][0]
    if gps_points:
        avg_lat = sum(p[0] for p in gps_points) / len(gps_points)
        avg_lon = sum(p[1] for p in gps_points) / len(gps_points)
        return f"GPS ({avg_lat:.4f}, {avg_lon:.4f})"
    return None


def _build_event_summary_and_evidence(
    memories: list[Memory],
    signals: list[PairwiseSignal],
    start_time: datetime | None,
    end_time: datetime | None,
    location: str | None,
) -> tuple[str, float, list[dict[str, Any]]]:
    """Generate a factual summary, heuristic confidence, and explanation items."""
    type_counts = Counter(m.source_type for m in memories)
    parts_desc = ", ".join(f"{count} {stype}{'s' if count > 1 else ''}" for stype, count in type_counts.items())

    people: list[str] = []
    orgs: list[str] = []
    seen_p: set[str] = set()
    seen_o: set[str] = set()
    for m in memories:
        entities = (m.metadata_json or {}).get("entities") or {}
        for p in entities.get("people") or []:
            if p.lower() not in seen_p:
                seen_p.add(p.lower())
                people.append(p)
        for o in entities.get("organizations") or []:
            if o.lower() not in seen_o:
                seen_o.add(o.lower())
                orgs.append(o)

    summary_bits = [f"Reconstructed from {len(memories)} memory item{'s' if len(memories) > 1 else ''} ({parts_desc})."]
    if start_time is not None:
        date_str = start_time.strftime("%b %d, %Y")
        summary_bits.append(f"Timeframe: {date_str}.")
    if location:
        summary_bits.append(f"Location: {location}.")
    if orgs:
        summary_bits.append(f"Organizations: {', '.join(orgs[:4])}.")
    if people:
        summary_bits.append(f"People mentioned: {', '.join(people[:4])}.")

    summary = " ".join(summary_bits)

    evidence: list[dict[str, Any]] = []
    if len(memories) == 1:
        confidence = 0.45
        evidence.append({
            "signal": "standalone_memory",
            "detail": f"Single {memories[0].source_type} memory ('{memories[0].file_name}') with no strongly linked companions.",
            "score": 0.45,
        })
        return summary, confidence, evidence

    linked_signals = [s for s in signals if s.can_link] or signals
    avg_weighted = sum(s.weighted_score for s in linked_signals) / len(linked_signals)
    avg_temporal = sum(s.temporal_score for s in linked_signals) / len(linked_signals)
    avg_semantic = sum(s.semantic_score for s in linked_signals) / len(linked_signals)
    avg_entity = sum(s.entity_score for s in linked_signals) / len(linked_signals)
    geo_signals = [s for s in linked_signals if s.distance_km is not None]

    confidence = round(min(0.95, max(0.30, avg_weighted + (0.04 * min(len(memories) - 1, 4)))), 3)

    if avg_temporal >= 0.35:
        evidence.append({
            "signal": "temporal_proximity",
            "detail": "Memories were captured within a close time window.",
            "score": round(avg_temporal, 3),
        })
    if avg_semantic >= 0.30:
        evidence.append({
            "signal": "semantic_similarity",
            "detail": "Extracted text and/or visual embeddings show strong topical similarity.",
            "score": round(avg_semantic, 3),
        })
    shared_all: list[str] = []
    for s in linked_signals:
        for ent in s.shared_entities:
            if ent not in shared_all:
                shared_all.append(ent)
    if shared_all:
        evidence.append({
            "signal": "shared_entities",
            "detail": f"Shared entities/keywords across items: {', '.join(shared_all[:6])}.",
            "score": round(avg_entity, 3),
        })
    if geo_signals:
        avg_geo = sum(s.geo_score for s in geo_signals) / len(geo_signals)
        max_dist = max(s.distance_km or 0.0 for s in geo_signals)
        evidence.append({
            "signal": "geographical_proximity",
            "detail": f"EXIF GPS coordinates fall within {max_dist:.2f} km.",
            "score": round(avg_geo, 3),
        })

    if not evidence:
        evidence.append({
            "signal": "combined_similarity",
            "detail": "Grouped using combined multi-signal scoring.",
            "score": confidence,
        })

    return summary, confidence, evidence


def reconstruct_events_for_user(
    db: Session,
    user_id: str,
    force_rebuild: bool = False,
    link_threshold: float = 0.36,
) -> tuple[list[Event], int]:
    """Cluster user's memories into reconstructed events using DBSCAN + cohesion guards."""
    settings = get_settings()

    if force_rebuild:
        db.query(Event).filter(Event.user_id == user_id).delete(synchronize_session=False)
        db.commit()
        locked_memory_ids: set[str] = set()
    else:
        # Remove only AI-generated (unedited) events; preserve user-edited events and their memories
        unedited_events = (
            db.query(Event)
            .filter(Event.user_id == user_id, Event.is_user_edited.is_(False))
            .all()
        )
        for ev in unedited_events:
            db.delete(ev)
        db.commit()

        preserved_links = (
            db.query(EventMemory.memory_id)
            .join(Event, Event.id == EventMemory.event_id)
            .filter(Event.user_id == user_id, Event.is_user_edited.is_(True))
            .all()
        )
        locked_memory_ids = {row[0] for row in preserved_links}

    memories = (
        db.query(Memory)
        .filter(Memory.user_id == user_id, Memory.processing_status == "completed")
        .order_by(Memory.captured_at.asc(), Memory.created_at.asc())
        .all()
    )
    candidates = [m for m in memories if m.id not in locked_memory_ids]

    if not candidates:
        existing = (
            db.query(Event)
            .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
            .filter(Event.user_id == user_id)
            .order_by(Event.start_time.desc())
            .all()
        )
        return existing, 0

    n = len(candidates)
    dist_matrix = np.ones((n, n), dtype=float)
    np.fill_diagonal(dist_matrix, 0.0)
    pair_cache: dict[tuple[int, int], PairwiseSignal] = {}

    for i in range(n):
        for j in range(i + 1, n):
            sig = compute_pairwise_signals(
                candidates[i],
                candidates[j],
                settings=settings,
                link_threshold=link_threshold,
            )
            pair_cache[(i, j)] = sig
            if sig.can_link:
                dist = max(0.0, 1.0 - sig.weighted_score)
                dist_matrix[i, j] = dist
                dist_matrix[j, i] = dist

    eps = max(0.05, 1.0 - link_threshold)
    clustering = DBSCAN(eps=eps, min_samples=1, metric="precomputed")
    labels = clustering.fit_predict(dist_matrix)

    clusters: dict[int, list[int]] = {}
    for idx, label in enumerate(labels):
        clusters.setdefault(int(label), []).append(idx)

    for cluster_indices in clusters.values():
        cluster_memories = [candidates[i] for i in cluster_indices]
        cluster_memories.sort(key=lambda m: _ensure_utc(m.captured_at or m.created_at) or datetime.min.replace(tzinfo=timezone.utc))

        cluster_signals: list[PairwiseSignal] = []
        for a_pos in range(len(cluster_indices)):
            for b_pos in range(a_pos + 1, len(cluster_indices)):
                i, j = sorted((cluster_indices[a_pos], cluster_indices[b_pos]))
                cluster_signals.append(pair_cache[(i, j)])

        times = [
            _ensure_utc(m.captured_at or m.created_at)
            for m in cluster_memories
            if (m.captured_at or m.created_at) is not None
        ]
        start_time = min(times) if times else None
        end_time = max(times) if times else None

        title = _derive_event_title(cluster_memories)
        location = _derive_event_location(cluster_memories)
        summary, confidence, evidence = _build_event_summary_and_evidence(
            cluster_memories, cluster_signals, start_time, end_time, location
        )

        event = Event(
            user_id=user_id,
            title=title,
            summary=summary,
            start_time=start_time,
            end_time=end_time,
            location=location,
            confidence=confidence,
            confidence_label=_confidence_label(confidence),
            evidence=evidence,
            is_user_edited=False,
        )
        db.add(event)
        db.flush()

        for idx in cluster_indices:
            mem = candidates[idx]
            if len(cluster_indices) == 1:
                rel = 1.0
            else:
                peer_scores = [
                    pair_cache[tuple(sorted((idx, other)))].weighted_score
                    for other in cluster_indices
                    if other != idx
                ]
                rel = round(max(peer_scores) if peer_scores else confidence, 3)

            db.add(
                EventMemory(
                    event_id=event.id,
                    memory_id=mem.id,
                    relevance_score=min(1.0, max(0.1, rel)),
                )
            )

    db.commit()

    all_events = (
        db.query(Event)
        .options(joinedload(Event.memory_links).joinedload(EventMemory.memory))
        .filter(Event.user_id == user_id)
        .order_by(Event.start_time.desc(), Event.created_at.desc())
        .all()
    )
    return all_events, len(candidates)
