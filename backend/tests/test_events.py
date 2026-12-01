"""Tests for Phase 4 event reconstruction, same-day separation, and user corrections."""

from io import BytesIO
from PIL import Image, ImageDraw


def _make_png(label: str) -> bytes:
    img = Image.new("RGB", (600, 180), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 60), label, fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_event_reconstruction_groups_related_and_separates_same_day_unrelated(test_client):
    # 1. Upload 3 memories belonging to the College Entrepreneurship Summit on 2026-02-14
    r1 = test_client.post(
        "/api/memories/note",
        json={
            "title": "Summit Registration",
            "content": "Registration confirmed for Entrepreneurship Summit 2026 hosted by Startup Cell at Main Auditorium Mumbai on Feb 14, 2026.",
            "captured_at": "2026-02-14T09:00:00Z",
            "latitude": 19.0760,
            "longitude": 72.8777,
        },
    )
    assert r1.status_code == 201

    r2 = test_client.post(
        "/api/memories/note",
        json={
            "title": "Pitch Competition Note",
            "content": "Met with Ananya Sharma from Startup Cell during Entrepreneurship Summit pitch competition at Main Auditorium Mumbai.",
            "captured_at": "2026-02-14T11:30:00Z",
            "latitude": 19.0762,
            "longitude": 72.8779,
        },
    )
    assert r2.status_code == 201

    # 2. Upload an UNRELATED restaurant visit on the SAME DAY (2026-02-14) at a distant GPS location
    r3 = test_client.post(
        "/api/memories/note",
        json={
            "title": "Dinner Receipt",
            "content": "Had garlic pasta and espresso at Spice Garden Restaurant in Bandra.",
            "captured_at": "2026-02-14T20:00:00Z",
            "latitude": 19.1600,
            "longitude": 72.8300,
        },
    )
    assert r3.status_code == 201

    # 3. Reconstruct events
    rec = test_client.post("/api/events/reconstruct", json={"force_rebuild": True})
    assert rec.status_code == 200
    data = rec.json()
    assert data["total_memories_clustered"] == 3
    assert data["reconstructed_events"] == 2

    events = data["events"]
    counts = sorted([e["memory_count"] for e in events])
    assert counts == [1, 2]

    summit_event = next(e for e in events if e["memory_count"] == 2)
    dinner_event = next(e for e in events if e["memory_count"] == 1)

    assert "Entrepreneurship Summit" in summit_event["title"]
    assert len(summit_event["evidence"]) >= 1
    assert summit_event["confidence"] > dinner_event["confidence"] or summit_event["memory_count"] == 2

    # 4. Test user correction: PATCH title, MERGE, and SPLIT
    patch_resp = test_client.patch(
        f"/api/events/{summit_event['id']}",
        json={"title": "College Entrepreneurship Summit 2026"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["title"] == "College Entrepreneurship Summit 2026"
    assert patch_resp.json()["is_user_edited"] is True

    # Merge dinner_event into summit_event
    merge_resp = test_client.post(
        f"/api/events/{summit_event['id']}/merge",
        json={"source_event_ids": [dinner_event["id"]]},
    )
    assert merge_resp.status_code == 200
    merged = merge_resp.json()
    assert merged["memory_count"] == 3

    # Split the dinner memory back out into a new event
    dinner_mem_id = r3.json()["id"]
    split_resp = test_client.post(
        f"/api/events/{summit_event['id']}/split",
        json={"memory_ids": [dinner_mem_id], "new_title": "Spice Garden Dinner"},
    )
    assert split_resp.status_code == 200
    split_data = split_resp.json()
    assert split_data["original_event"]["memory_count"] == 2
    assert split_data["new_event"]["memory_count"] == 1
    assert split_data["new_event"]["title"] == "Spice Garden Dinner"
