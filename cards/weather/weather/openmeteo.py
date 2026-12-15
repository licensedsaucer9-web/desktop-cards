"""Open-Meteo, the keyless alternative service, in the card's payload shape."""

from __future__ import annotations

import json
import urllib.parse
from typing import Any

from weather import net
from weather.models import build_payload

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
GEOCODE_ID_URL = "https://geocoding-api.open-meteo.com/v1/get"
USER_AGENT = "desktop-cards-weather/1.0"

CURRENT_FIELDS = (
    "temperature_2m,apparent_temperature,relative_humidity_2m,"
    "wind_speed_10m,weather_code,is_day"
)
DAILY_FIELDS = "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset"


def _get_json(url: str, timeout: float) -> Any:
    body, _meta = net.get(url, {"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout)
    return json.loads(body.decode("utf-8"))


def _place(hit: dict[str, Any]) -> dict[str, Any]:
    """One geocoder hit as the record the options and the forecast use."""
    region = ", ".join(bit for bit in (hit.get("admin1"), hit.get("country")) if bit)
    return {
        "id": hit.get("id"),
        "name": hit.get("name") or "",
        "region": region,
        "latitude": float(hit["latitude"]),
        "longitude": float(hit["longitude"]),
        "timezone": hit.get("timezone") or "UTC",
    }


def search_places(query: str, count: int = 8, timeout: float = 20.0) -> list[dict[str, Any]]:
    """Places matching a free-form query, anywhere in the world; [] when nothing matches."""
    params = urllib.parse.urlencode(
        {"name": query, "count": count, "language": "en", "format": "json"}
    )
    payload = _get_json(f"{GEOCODE_URL}?{params}", timeout)
    return [
        _place(hit)
        for hit in payload.get("results") or []
        if hit.get("latitude") is not None and hit.get("longitude") is not None
    ]


def place_by_id(place_id: int | str, timeout: float = 20.0) -> dict[str, Any]:
    """The place a search result identified by id, or LookupError."""
    params = urllib.parse.urlencode({"id": place_id, "language": "en", "format": "json"})
    hit = _get_json(f"{GEOCODE_ID_URL}?{params}", timeout)
    if not isinstance(hit, dict) or hit.get("latitude") is None or hit.get("longitude") is None:
        raise LookupError(f"unknown place id: {place_id}")
    return _place(hit)


def geocode(place: str, timeout: float = 20.0) -> tuple[str, str, float, float, str]:
    """(name, region, latitude, longitude, timezone) for a place name, or LookupError."""
    hits = search_places(place, count=1, timeout=timeout)
    if not hits:
        raise LookupError(f"unknown place: {place}")
    hit = hits[0]
    return (hit["name"] or place, hit["region"], hit["latitude"], hit["longitude"], hit["timezone"])


def fetch(
    place: dict[str, Any],
    days: int = 5,
    timeout: float = 20.0,
    conditional: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(payload, headers) for this place; Open-Meteo sends no caching headers worth keeping."""
    query = urllib.parse.urlencode(
        {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": CURRENT_FIELDS,
            "daily": DAILY_FIELDS,
            "timezone": "auto",
            "forecast_days": max(1, days),
        }
    )
    raw = _get_json(f"{FORECAST_URL}?{query}", timeout)
    payload = build_payload(
        raw,
        place=place.get("name") or "",
        region=place.get("region") or "",
        latitude=place.get("latitude"),
        longitude=place.get("longitude"),
        limit=days,
    )
    payload["service"] = "open-meteo"
    payload["source"] = "Data from Open-Meteo"
    return payload, {}
