"""Map point to address lines (reverse geocoding) and typed address to map points (search), for the address form.

Two geocoders, chosen per request:
- Nominatim (OpenStreetMap), when NOMINATIM_USER_AGENT is set. Its usage policy is followed in code:
  our own User-Agent on every call; at most 1 request per second for the whole server (one lock spaces the calls);
  every answer cached (a point to about 11 m, a query by its words), so a dragged pin or a repeated search does
  not call again; and the attribution "© OpenStreetMap contributors" returned with every result for the page to show.
  The browser never calls Nominatim itself: the server owns the user agent, the rate and the cache.
- Offline, when the key is empty (local runs and every test), when Nominatim fails, or when it is busy for more
  than a few seconds. It knows the 6 city centres and the 30 public landmarks in data/landmarks.json, so it names
  the nearest known place and says plainly that the user types the street and pincode themselves.
Both answer in the same shape, and each place says whether Twiggy delivers there (addresses.service_area).
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict

import httpx

from ..config import Settings
from ..schemas import GeoPlace, GeoResult
from ..server_timing import external
from . import landmarks
from .addresses import service_area
from .geo import CITY_CENTRES, haversine_km, normalize_city

log = logging.getLogger("twiggy.geocode")
OSM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"
OFFLINE_ATTRIBUTION = "Known places from OpenStreetMap, © OpenStreetMap contributors (ODbL)"
MIN_INTERVAL_S = 1.0   # Nominatim's policy: at most 1 request per second
MAX_WAIT_S = 3.0       # a caller waits this long for its turn, then gets the offline answer
CACHE_SIZE = 2000

_lock = threading.Lock()
_last_call = 0.0
_cache: OrderedDict[tuple, list[dict]] = OrderedDict()
_clock = time.monotonic  # replaced in tests
_sleep = time.sleep


def _cache_get(key: tuple) -> list[dict] | None:
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    return None


def _cache_put(key: tuple, value: list[dict]) -> None:
    _cache[key] = value
    _cache.move_to_end(key)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)


def _http_get(url: str, params: dict, user_agent: str) -> object:
    """One Nominatim call (replaced in tests: no test ever reaches the network)."""
    with external():  # 3 s at most: past that the caller gets the offline answer (landmarks), never a hang
        r = httpx.get(url, params=params, timeout=3.0, headers={"User-Agent": user_agent, "Accept-Language": "en"})
    r.raise_for_status()
    return r.json()


def _nominatim(settings: Settings, path: str, params: dict) -> object | None:
    """Rate limited to 1 request per second across the server. None when busy or failing (the caller falls back)."""
    global _last_call
    if not _lock.acquire(timeout=MAX_WAIT_S):
        return None
    try:
        wait = MIN_INTERVAL_S - (_clock() - _last_call)
        if wait > 0:
            _sleep(wait)
        try:
            return _http_get(settings.nominatim_base_url.rstrip("/") + path, {**params, "format": "jsonv2"},
                             settings.nominatim_user_agent.strip())
        except Exception as e:  # noqa: BLE001 - any failure means "use the offline answer"
            log.warning("nominatim %s failed: %s", path, type(e).__name__)
            return None
        finally:
            _last_call = _clock()
    finally:
        _lock.release()


def _place(settings: Settings, lat: float, lng: float, label: str, street: str = "", area: str = "",
           pincode: str = "", place_city: str = "") -> GeoPlace:
    s = service_area(lat, lng, settings.delivery_radius_km)
    pin = "".join(ch for ch in pincode if ch.isdigit())
    return GeoPlace(lat=round(lat, 6), lng=round(lng, 6), label=label, street=street, area=area,
                    pincode=pin if len(pin) == 6 and pin[0] != "0" else "", city=s["city"],
                    place_city=place_city, inside=s["inside"], km_from_centre=s["km_from_centre"],
                    nearest_city=s["nearest_city"])


def _from_osm(settings: Settings, item: dict) -> GeoPlace:
    a = item.get("address") or {}
    street = " ".join(x for x in (a.get("house_number"), a.get("road")) if x)
    area = a.get("suburb") or a.get("neighbourhood") or a.get("quarter") or a.get("city_district") or ""
    town = a.get("city") or a.get("town") or a.get("village") or a.get("state_district") or ""
    label = item.get("name") or ", ".join(x for x in (street, area, town) if x) or item.get("display_name", "")
    return _place(settings, float(item["lat"]), float(item["lon"]), label[:120], street[:200], area[:120],
                  a.get("postcode", ""), town[:80])


def _result(settings: Settings, source: str, places: list[GeoPlace], note: str = "") -> GeoResult:
    return GeoResult(source=source, attribution=OSM_ATTRIBUTION if source == "nominatim" else OFFLINE_ATTRIBUTION,
                     note=note, places=places, served_cities=list(CITY_CENTRES), radius_km=settings.delivery_radius_km)


OFFLINE_NOTE = ("Approximate: the nearest place we know. Type your street, building and pincode below; the pin on "
                "the map is what the rider follows.")


def _offline_reverse(settings: Settings, lat: float, lng: float) -> GeoResult:
    s = service_area(lat, lng, settings.delivery_radius_km)
    city = s["nearest_city"]
    near = min(landmarks.presets(city), key=lambda lm: haversine_km(lm["lat"], lm["lng"], lat, lng), default=None)
    if near is not None and haversine_km(near["lat"], near["lng"], lat, lng) <= 3:
        place = _place(settings, lat, lng, f"Near {near['name']}", area=near["area"], place_city=city)
    else:
        # outside every city we serve, the offline data does not know the town: never name the nearest city as if
        # the pin were in it
        place = _place(settings, lat, lng, f"{city} area" if s["inside"] else "Pinned point",
                       place_city=city if s["inside"] else "")
    return _result(settings, "offline", [place], OFFLINE_NOTE)


def reverse(settings: Settings, lat: float, lng: float) -> GeoResult:
    key = ("r", round(lat, 4), round(lng, 4))
    if settings.nominatim_user_agent.strip():
        hit = _cache_get(key)
        if hit is None:
            data = _nominatim(settings, "/reverse", {"lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "zoom": 18,
                                                     "addressdetails": 1})
            if isinstance(data, dict) and "lat" in data:
                hit = [data]
                _cache_put(key, hit)
        if hit:
            p = _from_osm(settings, hit[0])
            # keep the user's own point: the geocoder's answer names the nearest building, not where the pin is
            p = p.model_copy(update={"lat": round(lat, 6), "lng": round(lng, 6),
                                     **{k: v for k, v in _place(settings, lat, lng, "").model_dump().items()
                                        if k in ("city", "inside", "km_from_centre", "nearest_city")}})
            return _result(settings, "nominatim", [p], "From OpenStreetMap. Check the building and flat number.")
    return _offline_reverse(settings, lat, lng)


def _city_of(word: str) -> str | None:
    try:
        return normalize_city(word)
    except ValueError:
        return None


def _offline_search(settings: Settings, q: str, city: str | None) -> GeoResult:
    words = [w for w in q.lower().replace(",", " ").split() if len(w) > 1]
    named = {c for c in map(_city_of, words) if c}  # "Bangalore", "bombay" ... name a city
    rest = [w for w in words if not _city_of(w)]
    found: list[GeoPlace] = [_place(settings, *CITY_CENTRES[c], f"City centre, {c}", place_city=c)
                             for c in CITY_CENTRES if c in named]
    for lm in landmarks.presets(city):
        text = f"{lm['name']} {lm['area']} {lm['city']}".lower()
        if (named and lm["city"] not in named) or not (rest or named):
            continue
        if all(w in text for w in rest):
            found.append(_place(settings, lm["lat"], lm["lng"], lm["name"], area=lm["area"], place_city=lm["city"]))
    note = ("Street-level search is not configured on this server, so only city centres and well-known places "
            "are found. Pick the closest one, then drag the pin to your door.")
    return _result(settings, "offline", found[:6], note)


def search(settings: Settings, q: str, city: str | None = None) -> GeoResult:
    q = " ".join(q.split())[:120]
    try:
        city = normalize_city(city) if city else None
    except ValueError:
        city = None
    key = ("s", q.lower(), city)
    if settings.nominatim_user_agent.strip():
        hit = _cache_get(key)
        if hit is None:
            query = q if not city or city.lower() in q.lower() else f"{q}, {city}"
            data = _nominatim(settings, "/search", {"q": query, "countrycodes": "in", "limit": 6, "addressdetails": 1})
            if isinstance(data, list):
                hit = data
                _cache_put(key, hit)
        if hit is not None:
            return _result(settings, "nominatim", [_from_osm(settings, i) for i in hit if "lat" in i],
                           "From OpenStreetMap.")
    return _offline_search(settings, q, city)
