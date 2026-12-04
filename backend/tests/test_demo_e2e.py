"""End-to-end test over the synthetic sample_data dataset via /api/demo/seed."""


def test_demo_seed_end_to_end_workflow(test_client):
    seed_resp = test_client.post("/api/demo/seed")
    assert seed_resp.status_code == 201
    seed = seed_resp.json()
    assert seed["imported_memories"] == 6
    assert seed["failed_memories"] == 0
    assert seed["reconstructed_events"] == 2

    events = seed["events"]
    counts = sorted(e["memory_count"] for e in events)
    assert counts == [1, 5]

    summit = next(e for e in events if e["memory_count"] == 5)
    restaurant = next(e for e in events if e["memory_count"] == 1)

    assert "Entrepreneurship" in summit["title"] or "Summit" in summit["title"]
    assert "restaurant_dinner_bandra.jpg" in [m["memory"]["file_name"] for m in restaurant["memories"]]

    # Ask grounded questions on the seeded sample dataset
    q1 = test_client.post(
        "/api/assistant/ask",
        json={"question": "What happened during my college event last February?", "use_llm": False},
    )
    assert q1.status_code == 200
    a1 = q1.json()
    assert a1["sufficient_evidence"] is True
    assert len(a1["citations"]) >= 2

    q2 = test_client.post(
        "/api/assistant/ask",
        json={"question": "Which restaurant did I visit?", "use_llm": False},
    )
    assert q2.status_code == 200
    a2 = q2.json()
    assert a2["sufficient_evidence"] is True
    assert any(
        "restaurant" in c["file_name"].lower() or "spice garden" in c["excerpt"].lower()
        for c in a2["citations"]
    )
