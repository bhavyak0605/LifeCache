"""Similarity metrics across temporal, semantic, entity, and geographical signals."""

from datetime import datetime, timezone
import math
from typing import Sequence


def cosine_similarity(vec_a: Sequence[float] | None, vec_b: Sequence[float] | None) -> float:
    """Compute normalized cosine similarity mapped to [0.0, 1.0] for retrieval/scoring."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(float(a) * float(b) for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(float(a) * float(a) for a in vec_a))
    norm_b = math.sqrt(sum(float(b) * float(b) for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    raw = dot / (norm_a * norm_b)
    return max(0.0, min(1.0, raw))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in kilometers."""
    r_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def temporal_similarity(
    dt_a: datetime | None,
    dt_b: datetime | None,
    half_life_hours: float = 18.0,
) -> float:
    """Exponential decay temporal proximity in [0.0, 1.0]."""
    if dt_a is None or dt_b is None:
        return 0.0
    a = dt_a if dt_a.tzinfo is not None else dt_a.replace(tzinfo=timezone.utc)
    b = dt_b if dt_b.tzinfo is not None else dt_b.replace(tzinfo=timezone.utc)
    diff_hours = abs((a - b).total_seconds()) / 3600.0
    if diff_hours > 24 * 14:
        return 0.0
    return math.exp(-math.log(2.0) * (diff_hours / half_life_hours))


def geo_similarity(
    lat_a: float | None,
    lon_a: float | None,
    lat_b: float | None,
    lon_b: float | None,
    scale_km: float = 1.5,
) -> tuple[float, float | None]:
    """Return (geo_similarity in [0, 1], distance_km or None)."""
    if lat_a is None or lon_a is None or lat_b is None or lon_b is None:
        return 0.0, None
    dist = haversine_km(lat_a, lon_a, lat_b, lon_b)
    score = math.exp(-dist / scale_km)
    return max(0.0, min(1.0, score)), round(dist, 3)


def entity_overlap_score(
    entities_a: set[str],
    entities_b: set[str],
    keywords_a: set[str] | None = None,
    keywords_b: set[str] | None = None,
) -> tuple[float, list[str]]:
    """Compute entity + keyword overlap score and shared items list."""
    shared_entities = sorted(entities_a.intersection(entities_b))
    union_entities = entities_a.union(entities_b)
    ent_jaccard = (len(shared_entities) / len(union_entities)) if union_entities else 0.0

    shared_kw: list[str] = []
    kw_jaccard = 0.0
    if keywords_a and keywords_b:
        shared_kw = sorted(keywords_a.intersection(keywords_b))
        union_kw = keywords_a.union(keywords_b)
        kw_jaccard = len(shared_kw) / len(union_kw) if union_kw else 0.0

    # Entities carry stronger signal than general keywords
    combined = min(1.0, (0.7 * ent_jaccard) + (0.3 * kw_jaccard) + (0.15 * min(len(shared_entities), 3)))
    evidence_items = shared_entities if shared_entities else shared_kw[:5]
    return round(combined, 4), evidence_items
