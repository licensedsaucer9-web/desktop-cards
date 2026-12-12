"""MET Norway's Locationforecast — the data behind yr.no — in the card's payload shape.

MET's terms ask every client to identify itself with a contact in the User-Agent and to
respect their caching headers; the card's ten-minute cache is well inside both. Times come
back in UTC, so they are converted to the place's zone here and the QML never sees a `Z`.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from weather import sun
from weather.models import WEEKDAYS

FORECAST_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
# The address is what MET asks for: an app name plus somewhere they can reach a person.
USER_AGENT = "desktop-cards-weather/0.1 (https://github.com/licensedsaucer9-web/desktop-cards)"

# MET symbol_code stems -> (short word for the strip, full text). The _day/_night/_polartwilight
# suffix is stripped before the lookup, so one entry covers all three.
SYMBOLS: dict[str, tuple[str, str]] = {
    "clearsky": ("Clear", "Clear sky"),
    "fair": ("Fair", "Fair"),
    "partlycloudy": ("Partly", "Partly cloudy"),
    "cloudy": ("Cloudy", "Cloudy"),
    "fog": ("Fog", "Fog"),
    "lightrain": ("Rain", "Light rain"),
    "rain": ("Rain", "Rain"),
    "heavyrain": ("Rain", "Heavy rain"),
    "lightrainshowers": ("Showers", "Light showers"),
    "rainshowers": ("Showers", "Showers"),
    "heavyrainshowers": ("Showers", "Heavy showers"),
    "lightrainandthunder": ("Storm", "Light rain and thunder"),
    "rainandthunder": ("Storm", "Rain and thunder"),
    "heavyrainandthunder": ("Storm", "Heavy rain and thunder"),
    "lightrainshowersandthunder": ("Storm", "Light showers and thunder"),
    "rainshowersandthunder": ("Storm", "Showers and thunder"),
    "heavyrainshowersandthunder": ("Storm", "Heavy showers and thunder"),
    "lightsleet": ("Sleet", "Light sleet"),
    "sleet": ("Sleet", "Sleet"),
    "heavysleet": ("Sleet", "Heavy sleet"),
    "lightsleetshowers": ("Sleet", "Light sleet showers"),
    "sleetshowers": ("Sleet", "Sleet showers"),
    "heavysleetshowers": ("Sleet", "Heavy sleet showers"),
    "lightsleetandthunder": ("Storm", "Light sleet and thunder"),
    "sleetandthunder": ("Storm", "Sleet and thunder"),
    "heavysleetandthunder": ("Storm", "Heavy sleet and thunder"),
    "lightsnow": ("Snow", "Light snow"),
    "snow": ("Snow", "Snow"),
    "heavysnow": ("Snow", "Heavy snow"),
    "lightsnowshowers": ("Snow", "Light snow showers"),
    "snowshowers": ("Snow", "Snow showers"),
    "heavysnowshowers": ("Snow", "Heavy snow showers"),
    "lightsnowandthunder": ("Storm", "Light snow and thunder"),
    "snowandthunder": ("Storm", "Snow and thunder"),
    "heavysnowandthunder": ("Storm", "Heavy snow and thunder"),
}


def describe_symbol(symbol: Any) -> tuple[str, str]:
    """(short, text) for a MET symbol code; an unknown code says so instead of guessing."""
    if not isinstance(symbol, str) or not symbol:
        return "—", "Unknown"
    stem = symbol.split("_", 1)[0]
    return SYMBOLS.get(stem, ("—", "Unknown"))


def is_daylight(symbol: Any) -> bool:
    """Whether a symbol code describes the day half; polartwilight counts as day for the icon colour."""
    if not isinstance(symbol, str):
        return True
    return not symbol.endswith("_night")


def _parse(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _symbol_of(data: dict[str, Any]) -> str:
    for window in ("next_1_hours", "next_6_hours", "next_12_hours"):
        block = data.get(window) or {}
        code = ((block.get("summary") or {}).get("symbol_code")) or ""
        if code:
            return code
    return ""


def _whole(value: Any, fallback: int = 0) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return fallback


def build_payload(
    raw: dict[str, Any], place: dict[str, Any], limit: int = 5
) -> dict[str, Any]:
    """Turn one Locationforecast response into the payload the card reads."""
    series = ((raw.get("properties") or {}).get("timeseries")) or []
    if not series:
        raise ValueError("empty forecast")

    zone = ZoneInfo(place.get("timezone") or "UTC")
    first = series[0].get("data") or {}
    details = (first.get("instant") or {}).get("details") or {}
    symbol = _symbol_of(first)
    short, text = describe_symbol(symbol)

    temperature = _whole(details.get("air_temperature"))
    feels = details.get("apparent_air_temperature")

    # One bucket per local day: the high and low cover every forecast entry that day, and the
    # condition is the one nearest midday, which is what "the weather that day" means to a reader.
    buckets: dict[Any, list[tuple[datetime, dict[str, Any]]]] = {}
    for entry in series:
        stamp = entry.get("time")
        if not isinstance(stamp, str):
            continue
        local = _parse(stamp).astimezone(zone)
        buckets.setdefault(local.date(), []).append((local, entry.get("data") or {}))

    days: list[dict[str, Any]] = []
    for index, (day, entries) in enumerate(sorted(buckets.items())[: max(1, limit)]):
        temperatures = [
            (entry.get("instant") or {}).get("details", {}).get("air_temperature")
            for _local, entry in entries
        ]
        temperatures = [t for t in temperatures if isinstance(t, (int, float))]
        noon = min(entries, key=lambda pair: abs((pair[0].hour * 60 + pair[0].minute) - 12 * 60))
        day_short, day_text = describe_symbol(_symbol_of(noon[1]))
        days.append(
            {
                "date": day.isoformat(),
                "weekday": WEEKDAYS[day.weekday()],
                "label": "Today" if index == 0 else WEEKDAYS[day.weekday()],
                "high_c": _whole(max(temperatures)) if temperatures else temperature,
                "low_c": _whole(min(temperatures)) if temperatures else temperature,
                "condition": day_text,
                "short": day_short,
            }
        )

    sunrise, sunset = sun.sun_times(
        sorted(buckets)[0] if buckets else datetime.now(zone).date(),
        float(place["latitude"]),
        float(place["longitude"]),
        place.get("timezone") or "UTC",
    )

    return {
        "place": place.get("name") or "",
        "region": place.get("region") or "",
        "latitude": place.get("latitude"),
        "longitude": place.get("longitude"),
        "timezone": place.get("timezone") or "",
        "updated": _parse(series[0]["time"]).astimezone(zone).strftime("%H:%M"),
        "stale": False,
        "error": None,
        "service": "met",
        "source": "met.no",
        "current": {
            "temperature_c": temperature,
            "feels_like_c": _whole(feels, temperature) if feels is not None else temperature,
            "condition": text,
            "short": short,
            "wind_kmh": _whole(float(details.get("wind_speed") or 0) * 3.6),
            "humidity": _whole(details.get("relative_humidity")),
            "is_day": is_daylight(symbol),
        },
        "today": {
            "high_c": days[0]["high_c"] if days else temperature,
            "low_c": days[0]["low_c"] if days else temperature,
            "sunrise": sunrise,
            "sunset": sunset,
        },
        "days": days,
    }


def fetch(place: dict[str, Any], days: int = 5, timeout: float = 20.0) -> dict[str, Any]:
    query = urllib.parse.urlencode(
        {"lat": round(float(place["latitude"]), 4), "lon": round(float(place["longitude"]), 4)}
    )
    request = urllib.request.Request(
        f"{FORECAST_URL}?{query}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = json.loads(response.read().decode("utf-8"))
    return build_payload(raw, place, limit=days)
