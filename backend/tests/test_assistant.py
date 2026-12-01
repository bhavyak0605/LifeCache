"""Tests for Phase 5 hybrid search, RAG assistant grounding, and hallucination prevention."""

from io import BytesIO
from PIL import Image, ImageDraw


def _make_photo(text_label: str) -> bytes:
    img = Image.new("RGB", (480, 220), color=(30, 80, 120))
    draw = ImageDraw.Draw(img)
    draw.text((20, 80), text_label, fill=(255, 255, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _seed_scenario(test_client):
    # 1. College entrepreneurship event items (Feb 2026)
    test_client.post(
        "/api/memories/upload",
        data={"captured_at": "2026-02-14T09:15:00Z"},
        files=[("files", ("Screenshot_registration.png", _make_photo("Entrepreneurship Summit Registration Confirmed"), "image/png"))],
    )
    test_client.post(
        "/api/memories/upload",
        data={"captured_at": "2026-02-14T10:30:00Z", "note_text": "Photo from the Entrepreneurship Summit pitch competition at Campus Auditorium"},
        files=[("files", ("campus_pitch_photo.jpg", _make_photo("Startup Pitch Stage"), "image/jpeg"))],
    )
    test_client.post(
        "/api/memories/note",
        json={
            "title": "Organizer Meeting",
            "content": "Met with Ananya Sharma from Startup Cell during the college Entrepreneurship Summit in Mumbai.",
            "captured_at": "2026-02-14T13:00:00Z",
        },
    )

    # 2. Separate restaurant visit later that evening
    test_client.post(
        "/api/memories/note",
        json={
            "title": "Dinner after event",
            "content": "Visited Blue Basil Bistro restaurant in Bandra after the college event for dinner.",
            "captured_at": "2026-02-14T20:15:00Z",
        },
    )

    rec = test_client.post("/api/events/reconstruct", json={"force_rebuild": True})
    assert rec.status_code == 200


def test_hybrid_search_and_grounded_assistant(test_client):
    _seed_scenario(test_client)

    # 1. Hybrid search with month + media type
    search_resp = test_client.post(
        "/api/search",
        json={"query": "Show me the photographs from Entrepreneurship Summit in February"},
    )
    assert search_resp.status_code == 200
    sdata = search_resp.json()
    assert sdata["total_hits"] >= 1
    assert sdata["parsed_filters"]["target_month"] == 2
    assert "photo" in sdata["parsed_filters"]["preferred_source_types"]

    # 2. Ask about college event last February
    ask1 = test_client.post(
        "/api/assistant/ask",
        json={"question": "What happened during my college event last February?", "use_llm": False},
    )
    assert ask1.status_code == 200
    a1 = ask1.json()
    assert a1["sufficient_evidence"] is True
    assert a1["evidence_status"] == "grounded"
    assert a1["generation_mode"] == "deterministic_grounded"
    assert len(a1["citations"]) >= 1
    assert len(a1["confirmed_facts"]) >= 1
    assert "Entrepreneurship Summit" in a1["answer"] or "Startup Cell" in a1["answer"]

    # 3. Ask about restaurant visited
    ask2 = test_client.post(
        "/api/assistant/ask",
        json={"question": "Which restaurant did I visit after my college event?", "use_llm": False},
    )
    assert ask2.status_code == 200
    a2 = ask2.json()
    assert a2["sufficient_evidence"] is True
    assert "Blue Basil Bistro" in a2["answer"]

    # 4. Ask about something completely absent -> must refuse to hallucinate
    ask3 = test_client.post(
        "/api/assistant/ask",
        json={"question": "What flight did I take to Paris in 2024?", "use_llm": False},
    )
    assert ask3.status_code == 200
    a3 = ask3.json()
    assert a3["sufficient_evidence"] is False
    assert a3["evidence_status"] == "insufficient_evidence"
    assert a3["citations"] == []
    assert "do not establish" in a3["answer"].lower()
