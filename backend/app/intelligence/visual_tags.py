"""Automatic visual tags ("food", "people posing together", ...) for photos.

Uses the CLIP image embedding that is already stored for every photo, compared with a fixed
list of everyday scene descriptions (zero-shot). Nothing is trained and nothing is uploaded.

These tags are GUESSES about what a picture shows, so every place they appear labels them as
automatic guesses. A tag is only produced when the best match is clearly ahead of the rest.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

# (text prompt given to CLIP, short phrase shown to the user)
LABELS: list[tuple[str, str]] = [
    ("a photo of a group of friends posing together", "people posing together"),
    ("a selfie of a person", "a selfie"),
    ("a photo of a couple", "a couple"),
    ("a photo of a family", "a family"),
    ("a photo of food on a table", "food"),
    ("a photo of a restaurant or cafe", "a restaurant or cafe"),
    ("a photo of a birthday party or celebration", "a celebration"),
    ("a photo of a wedding", "a wedding"),
    ("a photo of a beach or the sea", "a beach or sea"),
    ("a photo of mountains and a landscape", "mountains or a landscape"),
    ("a photo of trees, a forest or a garden", "trees and greenery"),
    ("a photo of flowers", "flowers"),
    ("a photo of a city street with buildings", "a city street"),
    ("a photo of a temple or a monument", "a temple or monument"),
    ("a photo of the sky at sunset", "the sky or a sunset"),
    ("a photo of a night scene with lights", "a night scene"),
    ("a photo of a classroom or a lecture hall", "a classroom or lecture"),
    ("a photo of a stage, a presentation or a conference", "a stage or presentation"),
    ("a photo of a laptop on a desk", "a laptop or desk"),
    ("a photo of a car, a bike or a road trip", "a vehicle or road trip"),
    ("a photo of a railway station or an airport", "a station or airport"),
    ("a photo of a pet, a dog or a cat", "a pet"),
    ("a photo of a concert or a live show", "a concert or live show"),
    ("a photo of a sports match or a stadium", "a sports event"),
    ("a photo of a market or a shopping mall", "a market or shopping"),
    ("a photo of playing cards, a board game or a video game", "a game"),
    ("a screenshot of a chat conversation", "a chat screenshot"),
    ("a screenshot of a mobile app", "an app screenshot"),
    ("a photo of a document, a ticket or a receipt", "a document or ticket"),
    ("a meme or a poster with text", "a meme or poster"),
]

SCALE = 100.0  # CLIP's usual logit scale
MIN_COSINE = 0.20  # the best match must be at least this similar to the image
MIN_PROBABILITY = 0.30  # and clearly ahead of the other labels
TOP_N = 4

_LABEL_VECTORS: list[Any] | None = None


def rank_labels(
    sims: list[float],
    labels: list[tuple[str, str]] = LABELS,
    min_cos: float = MIN_COSINE,
    min_prob: float = MIN_PROBABILITY,
) -> tuple[str, float] | None:
    """Pick the best label from cosine similarities, or None when no label is convincing."""
    if not sims or len(sims) != len(labels):
        return None
    best = max(range(len(sims)), key=lambda i: sims[i])
    top = max(sims)
    exps = [math.exp(SCALE * (s - top)) for s in sims]
    prob = exps[best] / sum(exps)
    if sims[best] < min_cos or prob < min_prob:
        return None
    return labels[best][1], prob


def _label_vectors() -> list[Any]:
    global _LABEL_VECTORS
    if _LABEL_VECTORS is None:
        from app.intelligence.embeddings import get_embedding_manager

        manager = get_embedding_manager()
        _LABEL_VECTORS = [manager.encode_clip_text(prompt) for prompt, _ in LABELS]
    return _LABEL_VECTORS


def tag_for_embedding(image_embedding: Any) -> tuple[str, float] | None:
    from app.intelligence.similarity import cosine_similarity

    if image_embedding is None:
        return None
    sims = [float(cosine_similarity(vec, image_embedding)) for vec in _label_vectors()]
    return rank_labels(sims)


def summarize_visual_tags(items: list[Any]) -> str | None:
    """One sentence such as: 'Visual tags (automatic guesses, may be wrong): food (3), ...'."""
    visual = [m for m in items if getattr(m, "source_type", None) in {"photo", "screenshot"}]
    if not visual:
        return None
    counts: Counter[str] = Counter()
    tagged = 0
    for m in visual:
        result = tag_for_embedding(getattr(m, "image_embedding", None))
        if result:
            counts[result[0]] += 1
            tagged += 1
    if not counts:
        return None
    top = ", ".join(f"{label} ({n})" for label, n in counts.most_common(TOP_N))
    return (
        f"Visual tags (automatic guesses from the images, may be wrong; {tagged} of "
        f"{len(visual)} image(s) matched): {top}."
    )
