"""Tests for evidence rules, time-window clustering and factual event titles (no database)."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.intelligence import event_reconstruction as er
from app.intelligence import evidence_timeline as et

# offline + deterministic
et._place_label = lambda lat, lon, allow_online=False: None
et._visual_tag_sentence = lambda items: None

T0 = datetime(2026, 11, 8, 19, 0, tzinfo=timezone.utc)


def mem(i, minutes, entities=None, lat=None, lon=None, source="gallery", kind="photo", text=None):
    return SimpleNamespace(
        id=f"m{i}",
        source_type=kind,
        file_name=f"IMG_{i}.jpg",
        captured_at=T0 + timedelta(minutes=minutes),
        created_at=T0,
        latitude=lat,
        longitude=lon,
        extracted_text=text,
        content=None,
        image_description=None,
        image_embedding=None,
        metadata_json={"timestamp_source": source, "entities": entities or {}},
        event_links=[],
    )


def always_link(a, b):
    return er.PairwiseSignal(0.9, 0.9, 0.0, 0.0, 0.0, 0.8, True)


def never_link(a, b):
    return er.PairwiseSignal(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, False)


def test_single_item_is_not_an_event():
    assert er.meets_event_rules([mem(1, 0)]) is False


def test_two_items_are_not_an_event():
    assert er.meets_event_rules([mem(1, 0), mem(2, 30)]) is False


def test_burst_within_ten_minutes_is_not_an_event():
    burst = [mem(i, 0) for i in range(20)]  # 20 items captured in the same minute
    assert er.meets_event_rules(burst) is False


def test_three_items_over_ten_minutes_is_an_event():
    assert er.meets_event_rules([mem(1, 0), mem(2, 6), mem(3, 12)]) is True


def test_clusters_only_link_items_close_in_time():
    ms = [mem(1, 0), mem(2, 20), mem(3, 40), mem(4, 60 * 24 * 5)]  # last one is 5 days later
    clusters, cache = er.cluster_by_time_window(ms, always_link)
    sizes = sorted(len(c) for c in clusters)
    assert sizes == [1, 3]
    assert (0, 3) not in cache  # far-apart pairs are never even compared


def test_unlinked_items_stay_separate():
    ms = [mem(1, 0), mem(2, 20), mem(3, 40)]
    clusters, _ = er.cluster_by_time_window(ms, never_link)
    assert sorted(len(c) for c in clusters) == [1, 1, 1]


def test_title_uses_event_name_only_when_two_items_share_it():
    shared = {"event_names": ["Entrepreneurship Summit"]}
    # OCR often drops spaces: the name must still be found inside the items' own text
    ms = [mem(1, 0, shared, text="College EntrepreneurshipSummit 2026"), mem(2, 20, shared, text="Entrepreneurship Summit schedule"), mem(3, 40)]
    title, note = er._derive_event_title(ms, ms[0].captured_at, ms[-1].captured_at, None)
    assert title == "Entrepreneurship Summit"

    lone = [mem(1, 0, shared), mem(2, 20), mem(3, 40)]
    title, _ = er._derive_event_title(lone, lone[0].captured_at, lone[-1].captured_at, None)
    assert "Entrepreneurship" not in title  # a single mention is not trusted


def test_title_falls_back_to_date_and_place_not_invented_words():
    ms = [mem(1, 0), mem(2, 20), mem(3, 40)]
    title, note = er._derive_event_title(ms, ms[0].captured_at, ms[-1].captured_at, "Pune, Maharashtra")
    assert title == "Evening of Sun 8 Nov 2026 \u00b7 Pune, Maharashtra"
    assert "Memory" not in title and "date and place" in note


def test_multi_day_title():
    a, b = mem(1, 0), mem(2, 60 * 30)
    title, _ = er._derive_event_title([a, b], a.captured_at, b.captured_at, None)
    assert title == "8 Nov \u2013 10 Nov 2026"


def test_upload_time_items_are_unreliable():
    assert er._has_reliable_time(mem(1, 0, source="upload_time")) is False
    assert er._has_reliable_time(mem(1, 0, source="gallery")) is True


def test_event_name_not_written_in_the_items_is_never_used():
    # The stored entity says "Entrepreneurship Summit" but the photos contain no such text
    # (for example it came from a keyword list or a file name): it must not become the title.
    fake = {"event_names": ["Entrepreneurship Summit"], "keywords": ["keynote", "pitch"]}
    ms = [mem(1, 0, fake), mem(2, 20, fake), mem(3, 40, fake)]
    title, note = er._derive_event_title(ms, ms[0].captured_at, ms[-1].captured_at, None)
    assert "Entrepreneurship" not in title
    assert title.startswith("Evening of Sun 8 Nov 2026")


def test_long_quiet_gap_splits_an_event():
    ms = [mem(1, 0), mem(2, 10), mem(3, 20), mem(4, 60 * 7), mem(5, 60 * 7 + 10), mem(6, 60 * 7 + 20)]
    parts = er.split_on_gaps(ms)
    assert [len(p) for p in parts] == [3, 3]
    assert all(er.meets_event_rules(p) for p in parts)
