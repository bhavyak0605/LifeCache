"""Turn GPS coordinates into a human place name ("Pune, Maharashtra", "Mumbai, India").

Lookup order for one coordinate cell (rounded to 0.01 degrees, about 1 km):
  1. In-memory cache, backed by ``backend/data/geocode_cache.json`` so names survive restarts.
  2. Offline city list, if the optional ``geonamescache`` package is installed
     (``pip install geonamescache``). Nothing leaves the machine.
  3. OpenStreetMap Nominatim, only when ``allow_online`` is true and
     ``LIFECACHE_GEOCODING_ONLINE`` is not 0/false/no. Only the rounded coordinates are sent.
  4. The nearest offline city when it is within 150 km, shown as "near <city>".
If nothing works the function returns None and callers show the raw coordinates instead.
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from pathlib import Path

logger = logging.getLogger("lifecache.places")

_CACHE_FILE = Path(__file__).resolve().parents[2] / "data" / "geocode_cache.json"
_CACHE: dict[str, str] = {}
_CACHE_LOADED = False
_LOCK = threading.Lock()
_ONLINE_LOCK = threading.Lock()
_LAST_ONLINE_CALL = [0.0]

# (latitude, longitude, city, country) loaded lazily from geonamescache; [] when unavailable.
_CITIES: list[tuple[float, float, str, str]] | None = None

NEAR_KM = 25.0
FAR_KM = 150.0


def _cell_key(lat: float, lon: float) -> str:
    return f"{round(lat, 2):.2f},{round(lon, 2):.2f}"


def _load_cache() -> None:
    global _CACHE_LOADED
    if _CACHE_LOADED:
        return
    _CACHE_LOADED = True
    try:
        if _CACHE_FILE.exists():
            data = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _CACHE.update({str(k): str(v) for k, v in data.items() if v})
    except Exception:  # noqa: BLE001
        logger.warning("Could not read geocode cache; starting empty.")


def _save_cache() -> None:
    try:
        _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_FILE.write_text(json.dumps(_CACHE, ensure_ascii=False, indent=0), encoding="utf-8")
    except Exception:  # noqa: BLE001
        logger.debug("Could not write geocode cache.")


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def _load_cities() -> list[tuple[float, float, str, str]]:
    global _CITIES
    if _CITIES is not None:
        return _CITIES
    try:
        import geonamescache  # type: ignore

        gc = geonamescache.GeonamesCache()
        countries = gc.get_countries()
        _CITIES = [
            (
                float(c["latitude"]),
                float(c["longitude"]),
                str(c["name"]),
                str((countries.get(c.get("countrycode")) or {}).get("name") or c.get("countrycode") or ""),
            )
            for c in gc.get_cities().values()
        ]
    except Exception:  # noqa: BLE001
        _CITIES = []
    return _CITIES


def _nearest_city(lat: float, lon: float) -> tuple[str, str, float] | None:
    best: tuple[str, str, float] | None = None
    for c_lat, c_lon, name, country in _load_cities():
        if abs(c_lat - lat) > 2.0 or abs(c_lon - lon) > 2.5:
            continue
        d = _haversine_km(lat, lon, c_lat, c_lon)
        if best is None or d < best[2]:
            best = (name, country, d)
    return best


def _online_enabled() -> bool:
    return os.getenv("LIFECACHE_GEOCODING_ONLINE", "1").strip().lower() not in {"0", "false", "no", "off"}


def _online_name(lat: float, lon: float) -> str | None:
    if not _online_enabled():
        return None
    try:
        import httpx

        with _ONLINE_LOCK:  # Nominatim's usage policy: at most one request per second
            wait = 1.1 - (time.monotonic() - _LAST_ONLINE_CALL[0])
            if wait > 0:
                time.sleep(wait)
            _LAST_ONLINE_CALL[0] = time.monotonic()
        response = httpx.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={
                "format": "jsonv2",
                "lat": f"{round(lat, 2):.2f}",
                "lon": f"{round(lon, 2):.2f}",
                "zoom": 12,
                "accept-language": "en",
            },
            headers={"User-Agent": "LifeCache/1.0 (personal memory app)"},
            timeout=4.0,
        )
        response.raise_for_status()
        return format_nominatim_address(response.json().get("address") or {})
    except Exception as exc:  # noqa: BLE001
        logger.debug("Online reverse geocoding failed: %s", exc)
        return None


def format_nominatim_address(addr: dict) -> str | None:
    locality = (
        addr.get("city")
        or addr.get("town")
        or addr.get("village")
        or addr.get("suburb")
        or addr.get("county")
        or addr.get("state_district")
    )
    state = addr.get("state")
    country = addr.get("country")
    parts: list[str] = []
    if locality:
        parts.append(str(locality))
    if state and state != locality:
        parts.append(str(state))
    if country and str(addr.get("country_code", "")).lower() != "in":
        parts.append(str(country))
    return ", ".join(parts) if parts else None


def place_name(lat: float | None, lon: float | None, allow_online: bool = False) -> str | None:
    """Best available place name for a coordinate, or None if it cannot be determined."""
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    key = _cell_key(lat, lon)
    with _LOCK:
        _load_cache()
        cached = _CACHE.get(key)
    if cached:
        return cached

    nearest = _nearest_city(lat, lon)
    if nearest and nearest[2] <= NEAR_KM:
        name = f"{nearest[0]}, {nearest[1]}" if nearest[1] else nearest[0]
        with _LOCK:
            _CACHE[key] = name
            _save_cache()
        return name

    if allow_online:
        online = _online_name(lat, lon)
        if online:
            with _LOCK:
                _CACHE[key] = online
                _save_cache()
            return online

    if nearest and nearest[2] <= FAR_KM:
        return f"near {nearest[0]}" + (f", {nearest[1]}" if nearest[1] else "")
    return None
