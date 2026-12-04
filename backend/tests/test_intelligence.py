"""Tests for Phase 3 AI intelligence pipeline: entity extraction, similarity, OCR, and embeddings."""

from datetime import datetime, timedelta, timezone
from io import BytesIO

from PIL import Image, ImageDraw
import pytest

from app.intelligence.entity_extractor import extract_entities_and_keywords
from app.intelligence.similarity import (
    cosine_similarity,
    entity_overlap_score,
    geo_similarity,
    haversine_km,
    temporal_similarity,
)


def test_entity_extraction_is_grounded():
    text = (
        "Confirmed registration for Entrepreneurship Summit 2026 on February 14, 2026 at 10:30 AM. "
        "Hosted by Startup Cell at Campus Auditorium, Mumbai. Met with Ananya Sharma after the pitch session."
    )
    entities = extract_entities_and_keywords(text)
    assert any("Entrepreneurship Summit" in e for e in entities.event_names)
    assert any("Startup Cell" in o for o in entities.organizations)
    assert any("Ananya Sharma" in p for p in entities.people)
    assert any("Mumbai" in loc or "Auditorium" in loc for loc in entities.locations)
    assert any("February 14, 2026" in d or "10:30 AM" in d for d in entities.dates_times)
    assert "pitch" in entities.activities


def test_entity_extraction_empty_text():
    entities = extract_entities_and_keywords("   ")
    assert entities.people == []
    assert entities.locations == []
    assert entities.keywords == []


def test_similarity_metrics():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)

    t0 = datetime(2026, 2, 14, 10, 0, tzinfo=timezone.utc)
    t_close = t0 + timedelta(hours=2)
    t_far = t0 + timedelta(days=5)
    assert temporal_similarity(t0, t_close) > 0.9
    assert temporal_similarity(t0, t_far) < 0.05

    # Two nearby Mumbai points (~0.5 km apart) vs Mumbai-Delhi (~1150 km)
    dist_near = haversine_km(19.0760, 72.8777, 19.0790, 72.8800)
    assert dist_near < 1.0
    geo_near, _ = geo_similarity(19.0760, 72.8777, 19.0790, 72.8800)
    geo_far, _ = geo_similarity(19.0760, 72.8777, 28.6139, 77.2090)
    assert geo_near > 0.7
    assert geo_far < 0.01

    ent_score, shared = entity_overlap_score(
        {"entrepreneurship summit", "startup cell", "mumbai"},
        {"entrepreneurship summit", "ananya sharma", "mumbai"},
    )
    assert ent_score > 0.4
    assert "entrepreneurship summit" in shared
    assert "mumbai" in shared


def test_ocr_and_pipeline_ingestion_integration(test_client):
    """Verify OCR engine and pipeline run cleanly through /api/memories/upload."""
    img = Image.new("RGB", (600, 180), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((24, 40), "EVENT PASS - TECH SUMMIT 2026", fill=(0, 0, 0))
    draw.text((24, 90), "Venue: Main Auditorium", fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")

    resp = test_client.post(
        "/api/memories/upload",
        files=[("files", ("Screenshot_pass.png", buf.getvalue(), "image/png"))],
    )
    assert resp.status_code == 201
    mem = resp.json()["results"][0]["memory"]
    assert mem["source_type"] == "screenshot"
    assert mem["has_text_embedding"] is True
    assert mem["has_image_embedding"] is True
    assert "Screenshot" in (mem["image_description"] or "")
