"""Tests for place names and visual tags (pure logic, no model or network needed)."""

import tempfile
from pathlib import Path

from app.intelligence import places
from app.intelligence.visual_tags import LABELS, rank_labels


def _use_fake_cities(monkeypatch_cities):
    places._CITIES = monkeypatch_cities
    places._CACHE.clear()
    places._CACHE_LOADED = True
    places._CACHE_FILE = Path(tempfile.mkdtemp()) / "cache.json"


PUNE = (18.5204, 73.8567, "Pune", "India")
MUMBAI = (19.0760, 72.8777, "Mumbai", "India")


def test_nearest_city_within_25km_is_used_offline():
    _use_fake_cities([PUNE, MUMBAI])
    assert places.place_name(18.53, 73.85, allow_online=False) == "Pune, India"
    assert places.place_name(19.08, 72.88, allow_online=False) == "Mumbai, India"


def test_far_away_point_is_labelled_near_or_unknown():
    _use_fake_cities([PUNE])
    assert places.place_name(19.5, 73.9, allow_online=False) == "near Pune, India"  # ~110 km
    assert places.place_name(28.6, 77.2, allow_online=False) is None  # Delhi, no city listed


def test_invalid_coordinates_return_none():
    _use_fake_cities([PUNE])
    assert places.place_name(None, 73.8) is None
    assert places.place_name(120.0, 10.0) is None


def test_result_is_cached():
    _use_fake_cities([PUNE])
    assert places.place_name(18.52, 73.86) == "Pune, India"
    places._CITIES = []  # even with no city list, the cached name is returned
    assert places.place_name(18.521, 73.861) == "Pune, India"


def test_nominatim_address_formatting():
    f = places.format_nominatim_address
    assert f({"city": "Pune", "state": "Maharashtra", "country": "India", "country_code": "in"}) == "Pune, Maharashtra"
    assert f({"town": "Lonavala", "state": "Maharashtra", "country_code": "in"}) == "Lonavala, Maharashtra"
    assert f({"city": "Paris", "state": "Ile-de-France", "country": "France", "country_code": "fr"}) == "Paris, Ile-de-France, France"
    assert f({}) is None


def test_visual_label_needs_a_clear_winner():
    n = len(LABELS)
    weak = [0.15] * n  # nothing similar enough
    assert rank_labels(weak) is None
    flat = [0.22] * n  # similar to everything, no clear winner
    assert rank_labels(flat) is None
    clear = [0.18] * n
    clear[4] = 0.30  # "food"
    label, prob = rank_labels(clear)
    assert label == "food" and prob > 0.9
