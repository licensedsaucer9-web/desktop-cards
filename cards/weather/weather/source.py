"""Open-Meteo fetcher with an on-disk cache.

Open-Meteo needs no key: the free endpoint is for non-commercial use with attribution
("Weather data by Open-Meteo.com", CC BY 4.0). Its model refreshes about every fifteen
minutes, so a ten-minute cache keeps the card current without spending requests; the
panel re-runs every 30 s and is served from that cache.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from weather.models import build_payload

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
DEFAULT_TTL = 600
USER_AGENT = "desktop-cards-weather/0.1"

CURRENT_FIELDS = (
    "temperature_2m,apparent_temperature,relative_humidity_2m,"
    "wind_speed_10m,weather_code,is_day"
)
DAILY_FIELDS = "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset"


def cache_path() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "weather" / "cache.json"


def _get_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def geocode(place: str, timeout: float = 20.0) -> tuple[str, str, float, float]:
    """(name, region, latitude, longitude) for a place name, or LookupError if it is unknown."""
    query = urllib.parse.urlencode(
        {"name": place, "count": 1, "language": "en", "format": "json"}
    )
    payload = _get_json(f"{GEOCODE_URL}?{query}", timeout)
    hits = payload.get("results") or []
    if not hits:
        raise LookupError(f"unknown place: {place}")
    hit = hits[0]
    region = ", ".join(bit for bit in (hit.get("admin1"), hit.get("country")) if bit)
    return (
        hit.get("name") or place,
        region,
        float(hit["latitude"]),
        float(hit["longitude"]),
    )


def fetch_forecast(
    latitude: float, longitude: float, days: int, timeout: float = 20.0
) -> dict[str, Any]:
    query = urllib.parse.urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": CURRENT_FIELDS,
            "daily": DAILY_FIELDS,
            "timezone": "auto",  # the place's own clock, so no time-zone maths in QML
            "forecast_days": max(1, days),
        }
    )
    return _get_json(f"{FORECAST_URL}?{query}", timeout)


def write_cache(payload: dict[str, Any]) -> None:
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "payload": payload,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        tmp.replace(path)
    except OSError:
        pass


def _age_seconds(stamp: Any) -> float | None:
    if not isinstance(stamp, str):
        return None
    try:
        then = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - then).total_seconds())


def read_cache() -> tuple[dict[str, Any] | None, str | None, float | None]:
    """(payload, fetched_at, age) from disk, or (None, None, None) if unusable."""
    try:
        raw = json.loads(cache_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None, None
    payload = raw.get("payload")
    if not isinstance(payload, dict) or not payload.get("days"):
        return None, None, None
    fetched_at = raw.get("fetched_at")
    return payload, fetched_at, _age_seconds(fetched_at)


def get_weather(
    place: str = "Oslo",
    days: int = 5,
    ttl: int = DEFAULT_TTL,
    force: bool = False,
    offline: bool = False,
) -> tuple[dict[str, Any] | None, bool, str | None]:
    """(payload, stale, error), never raising for weather or network trouble.

    A cached reading is always better than a blank card: when a refresh fails, the last
    reading comes back marked stale with the reason, and the card shows both.
    """
    cached, _fetched_at, age = read_cache()
    same_place = bool(cached) and (cached.get("place") or "").casefold() == place.casefold()

    if offline:
        if cached:
            return {**cached, "stale": True, "error": None}, True, None
        return None, False, "offline and nothing cached"

    if same_place and not force and age is not None and age < ttl:
        return {**cached, "stale": False, "error": None}, False, None

    try:
        label, region, latitude, longitude = geocode(place)
        raw = fetch_forecast(latitude, longitude, days)
        payload = build_payload(
            raw,
            place=label,
            region=region,
            latitude=latitude,
            longitude=longitude,
            limit=days,
        )
        write_cache(payload)
        return payload, False, None
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        json.JSONDecodeError,
        LookupError,
        KeyError,
        ValueError,
    ) as exc:
        message = str(exc) or exc.__class__.__name__
        if cached:
            return {**cached, "stale": True, "error": message}, True, message
        return None, False, message
