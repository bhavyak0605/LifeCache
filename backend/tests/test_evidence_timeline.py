"""Tests for deterministic date parsing and evidence-only timeline answers (no DB needed)."""

from datetime import datetime
from types import SimpleNamespace

from app.intelligence import evidence_timeline as et
from app.intelligence.date_parser import parse_date_windows
from app.intelligence.evidence_timeline import render_timeline_answer, select_items_for_windows

# Keep every test offline and deterministic: no network place lookups and no image model.
# Individual tests below replace these again where they test that behaviour.
et._place_label = lambda lat, lon, allow_online=False: None
et._visual_tag_sentence = lambda items: None

NOW = datetime(2026, 12, 3, 19, 54)


def mem(i, when, kind="photo", name=None, lat=None, lon=None, text=None, source="exif", events=None):
    return SimpleNamespace(
        id=f"m{i}",
        source_type=kind,
        file_name=name or f"IMG_{i}.jpg",
        captured_at=when,
        latitude=lat,
        longitude=lon,
        extracted_text=text,
        content=None,
        metadata_json={"timestamp_source": source},
        event_links=events or [],
    )


def answer(question, memories):
    windows = parse_date_windows(question, NOW)
    items, excluded = select_items_for_windows(memories, windows)
    return render_timeline_answer(windows, items, excluded), windows


# ---------- parser ----------

def test_two_separate_days_are_two_windows():
    ws = parse_date_windows("what was I doing on 8th and 10th November of this year", NOW)
    assert [w.start for w in ws] == [datetime(2026, 11, 8), datetime(2026, 11, 10)]


def test_week_of_month_windows():
    ws = parse_date_windows("1st and 2nd week of May this year", NOW)
    assert (ws[0].start, ws[0].end) == (datetime(2026, 5, 1), datetime(2026, 5, 8))
    assert (ws[1].start, ws[1].end) == (datetime(2026, 5, 8), datetime(2026, 5, 15))


def test_modal_may_is_not_a_month():
    assert parse_date_windows("what may happen tomorrow", NOW) == []


def test_topical_question_without_dates_has_no_windows():
    assert parse_date_windows("where is the restaurant I visited after the hackathon", NOW) == []


def test_invalid_date_is_flagged_not_guessed():
    ws = parse_date_windows("31st november", NOW)
    assert len(ws) == 1 and ws[0].valid is False


# ---------- evidence-only answers ----------

def test_no_data_says_so_for_each_date():
    res, _ = answer("what was I doing on 8th and 10th November", [])
    assert "No data found for 8 November 2026." in res.text
    assert "No data found for 10 November 2026." in res.text
    assert res.any_data is False


def test_partial_data_one_date_has_items_other_does_not():
    ms = [mem(1, datetime(2026, 11, 8, 10, 12)), mem(2, datetime(2026, 11, 8, 10, 14))]
    res, _ = answer("what was I doing on 8th and 10th November", ms)
    assert res.any_data is True
    assert "2 item(s) found" in res.text
    assert "No data found for 10 November 2026." in res.text
    assert "No other data found for 8 November 2026." in res.text


def test_two_photos_do_not_become_an_event():
    ms = [mem(1, datetime(2026, 11, 8, 10, 12)), mem(2, datetime(2026, 11, 8, 10, 14))]
    res, _ = answer("what did I do on 8 November", ms)
    assert "Not enough evidence to reconstruct an event" in res.text
    assert res.qualifying_event_ids == set()


def test_only_stored_facts_are_reported():
    ms = [mem(1, datetime(2026, 11, 8, 10, 12), lat=18.52043, lon=73.85674, text="Ticket 42   Pune")]
    res, _ = answer("8 november", ms)
    assert "GPS 18.5204, 73.8567" in res.text
    assert 'text found: "Ticket 42 Pune"' in res.text
    for invented in ("party", "dinner", "friends", "trip", "restaurant"):
        assert invented not in res.text.lower()


def test_upload_time_items_are_never_placed_on_a_date():
    ms = [mem(1, datetime(2026, 12, 3, 9, 0), source="upload_time")]
    res, _ = answer("what did I do today", ms)
    assert res.any_data is False
    assert "no reliable capture date" in res.text


def test_gap_is_reported():
    ms = [mem(1, datetime(2026, 11, 8, 9, 0)), mem(2, datetime(2026, 11, 8, 18, 30))]
    res, _ = answer("8 november", ms)
    assert "No data found between 09:00 and 18:30." in res.text


def test_real_event_requires_three_items_and_ten_minutes():
    ev = SimpleNamespace(event_id="e1", event=SimpleNamespace(title="College fest"))
    ms = [mem(i, datetime(2026, 11, 8, 10, 0) + (datetime(2026, 1, 1, 0, 10) - datetime(2026, 1, 1)) * i, events=[ev]) for i in range(3)]
    res, _ = answer("8 november", ms)
    assert "e1" in res.qualifying_event_ids
    assert "College fest" in res.text


def test_future_date_is_labelled():
    res, _ = answer("what did I do on 8th December", [])
    assert "in the future" in res.text


# ---------- short factual summary ----------

def test_summary_counts_span_and_honest_about_plain_photos():
    ms = [mem(i, datetime(2026, 12, 5, 19, 20 + (i // 4), 5 * i)) for i in range(7)]
    for m in ms:
        m.image_description = "Photograph (1600x2133)."
    res, _ = answer("what was i doing on 5th december 2026", ms)
    assert "Summary: 7 photos captured between 19:20 and 19:21." in res.text
    assert "No location data was recorded" in res.text
    assert "nothing more can be said about what they show" in res.text


def test_summary_uses_text_entities_and_gps_from_the_data():
    a = mem(1, datetime(2026, 11, 8, 10, 12), kind="screenshot", name="s.png", text="Ticket confirmation Hackathon Pune", lat=18.52, lon=73.85)
    a.metadata_json["entities"] = {"locations": ["Pune"], "event_names": ["Hackathon"]}
    b = mem(2, datetime(2026, 11, 8, 10, 40))
    res, _ = answer("8 november", [a, b])
    assert "1 screenshot and 1 photo" in res.text
    assert 'Text found in them: "Ticket confirmation Hackathon Pune".' in res.text
    assert "places: Pune" in res.text and "events: Hackathon" in res.text
    assert "recorded for 1 of 2 item(s)" in res.text


# ---------- ranges and real-world file names ----------

def test_day_range_is_one_window_with_per_day_results():
    q = "can you tell me what was i doing or where was i from 8th to 12th november"
    ws = parse_date_windows(q, NOW)
    assert len(ws) == 1
    assert (ws[0].start, ws[0].end) == (datetime(2026, 11, 8), datetime(2026, 11, 13))
    ms = [mem(1, datetime(2026, 11, 9, 14, 0)), mem(2, datetime(2026, 11, 11, 18, 5), lat=18.5, lon=73.8)]
    res, _ = answer(q, ms)
    assert "9 November 2026" in res.text and "11 November 2026" in res.text
    assert "No data found for: 8 November 2026, 10 November 2026, 12 November 2026." in res.text


def test_comma_list_stays_separate_days():
    ws = parse_date_windows("8th and 10th November", NOW)
    assert len(ws) == 2


# ---------- place names, visual tags, placeholder descriptions ----------


def test_generic_description_placeholders_are_ignored():
    assert et._is_generic_description("Photograph (1600x2133) with GPS (22.7447, 83.9492).")
    assert et._is_generic_description("Photograph (2133x1600).")
    assert not et._is_generic_description("Two people standing in front of a banner at a hackathon.")


def test_summary_shows_place_name_not_coordinates(monkeypatch):
    monkeypatch.setattr(et, "_place_label", lambda lat, lon, allow_online=False: "Pune, Maharashtra")
    monkeypatch.setattr(et, "_visual_tag_sentence", lambda items: None)
    ms = [mem(1, datetime(2026, 11, 8, 19, 28), lat=18.52, lon=73.85), mem(2, datetime(2026, 11, 8, 20, 1))]
    for m in ms:
        m.image_description = "Photograph (1600x2133) with GPS (18.52, 73.85)."
    res, _ = answer("8 november", ms)
    assert "Location was recorded for 1 of 2 item(s): Pune, Maharashtra." in res.text
    assert "Descriptions:" not in res.text
    assert "GPS 18.5200" not in res.text


def test_summary_includes_labelled_visual_tags(monkeypatch):
    monkeypatch.setattr(et, "_place_label", lambda lat, lon, allow_online=False: None)
    monkeypatch.setattr(et, "_visual_tag_sentence", lambda items: "Visual tags (automatic guesses from the images, may be wrong; 2 of 2 image(s) matched): food (2).")
    ms = [mem(1, datetime(2026, 11, 8, 19, 28)), mem(2, datetime(2026, 11, 8, 20, 1))]
    res, _ = answer("8 november", ms)
    assert "automatic guesses" in res.text and "food (2)" in res.text
    assert "nothing more can be said" not in res.text


def test_summary_across_midnight_names_both_days():
    ms = [mem(1, datetime(2026, 12, 5, 19, 18)), mem(2, datetime(2026, 12, 6, 12, 33))]
    summary = et.summarize_items(ms)
    assert "captured between 5 Dec 19:18 and 6 Dec 12:33" in summary


def test_entities_not_found_in_the_items_text_are_not_reported_as_mentioned():
    a = mem(1, datetime(2026, 12, 5, 19, 18))
    a.metadata_json["entities"] = {"event_names": ["Entrepreneurship Summit"], "locations": ["Pune"]}
    b = mem(2, datetime(2026, 12, 5, 19, 40), text="Dinner at Pune station")
    b.metadata_json["entities"] = {"locations": ["Pune"]}
    summary = et.summarize_items([a, b])
    assert "Entrepreneurship" not in summary  # nothing in the items' text says so
    assert "places: Pune" in summary          # but "Pune" really is written in item b
