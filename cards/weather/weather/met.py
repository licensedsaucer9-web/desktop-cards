"""MET Norway's Locationforecast — the data behind yr.no — in the card's payload shape.

MET's terms ask every client to identify itself with a contact in the User-Agent, to honour their
caching headers, and not to refetch before they say the data is stale; the cache module enforces
the last two, and the User-Agent names this card plus a contact: the repository, or `WEATHER_CONTACT` when set. The
compact response has no apparent temperature and no daylight window, so the first is computed from
temperature, wind and humidity (the Australian BoM formula) and the second from the sun's position.
Times come back in UTC, so they are converted here and the QML never sees a `Z`.
"""

from __future__ import annotations

import json
import math
import os
import urllib.parse
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from weather import net, sun
from weather.models import WEEKDAYS

FORECAST_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"

# MET wants an app name plus somewhere a person can be reached. The public repository is that place by
# default; WEATHER_CONTACT replaces it (a fork, or an address you would rather MET wrote to).
APP = "desktop-cards-weather/1.0"
REPOSITORY = "https://github.com/licensedsaucer9-web/desktop-cards"
CONTACT = os.environ.get("WEATHER_CONTACT", "").strip() or REPOSITORY
USER_AGENT = f"{APP} (contact: {CONTACT})"

# MET symbol_code stems -> (short word for the strip, full text). The _day/_night/_polartwilight
# suffix is stripped before the lookup, so one entry covers all three. The tests walk MET's
# legend.csv (a copy is in tests/data) to prove every code it lists is covered.
SYMBOLS: dict[str, tuple[str, str]] = {
    "clearsky": ("Clear", "Clear sky"),
    "fair": ("Fair", "Fair"),
    "partlycloudy": ("Partly", "Partly cloudy"),
    "cloudy": ("Cloudy", "Cloudy"),
    "fog": ("Fog", "Fog"),
    "lightrain": ("Rain", "Light rain"),
    "lightrainshowers": ("Showers", "Light showers"),
    "rain": ("Rain", "Rain"),
    "rainshowers": ("Showers", "Showers"),
    "heavyrain": ("Rain", "Heavy rain"),
    "heavyrainshowers": ("Showers", "Heavy showers"),
    "lightrainandthunder": ("Storm", "Light rain and thunder"),
    "lightrainshowersandthunder": ("Storm", "Light showers and thunder"),
    "rainandthunder": ("Storm", "Rain and thunder"),
    "rainshowersandthunder": ("Storm", "Showers and thunder"),
    "heavyrainandthunder": ("Storm", "Heavy rain and thunder"),
    "heavyrainshowersandthunder": ("Storm", "Heavy showers and thunder"),
    "lightsleet": ("Sleet", "Light sleet"),
    "lightsleetshowers": ("Sleet", "Light sleet showers"),
    "sleet": ("Sleet", "Sleet"),
    "sleetshowers": ("Sleet", "Sleet showers"),
    "heavysleet": ("Sleet", "Heavy sleet"),
    "heavysleetshowers": ("Sleet", "Heavy sleet showers"),
    "lightsleetandthunder": ("Storm", "Light sleet and thunder"),
    "lightsleetshowersandthunder": ("Storm", "Light sleet showers and thunder"),
    "sleetandthunder": ("Storm", "Sleet and thunder"),
    "sleetshowersandthunder": ("Storm", "Sleet showers and thunder"),
    "heavysleetandthunder": ("Storm", "Heavy sleet and thunder"),
    "heavysleetshowersandthunder": ("Storm", "Heavy sleet showers and thunder"),
    "lightsnow": ("Snow", "Light snow"),
    "lightsnowshowers": ("Snow", "Light snow showers"),
    "snow": ("Snow", "Snow"),
    "snowshowers": ("Snow", "Snow showers"),
    "heavysnow": ("Snow", "Heavy snow"),
    "heavysnowshowers": ("Snow", "Heavy snow showers"),
    "lightsnowandthunder": ("Storm", "Light snow and thunder"),
    "lightsnowshowersandthunder": ("Storm", "Light snow showers and thunder"),
    "snowandthunder": ("Storm", "Snow and thunder"),
    "snowshowersandthunder": ("Storm", "Snow showers and thunder"),
    "heavysnowandthunder": ("Storm", "Heavy snow and thunder"),
    "heavysnowshowersandthunder": ("Storm", "Heavy snow showers and thunder"),
}
# MET's own codes for these two have a double s (see their legend.csv); both spellings are accepted.
SYMBOLS["lightssleetshowersandthunder"] = SYMBOLS["lightsleetshowersandthunder"]
SYMBOLS["lightssnowshowersandthunder"] = SYMBOLS["lightsnowshowersandthunder"]

SYMBOL_STEMS = tuple(SYMBOLS)


def describe_symbol(symbol: Any) -> tuple[str, str]:
    """(short, text) for a MET symbol code; an unknown code says so instead of guessing."""
    if not isinstance(symbol, str) or not symbol:
        return "—", "Unknown"
    stem = symbol.split("_", 1)[0]
    return SYMBOLS.get(stem, ("—", "Unknown"))


def apparent_temperature(temperature_c: float, wind_ms: float, humidity: float) -> int:
    """What the air feels like, from temperature, wind and humidity (Australian BoM formula).

    The compact forecast carries no apparent temperature, and reporting the dry temperature as
    "feels like" was simply false. This is the standard shade temperature including evaporative
    cooling: e = RH/100 * 6.105 * exp(17.27 T / (237.7 + T)); AT = T + 0.33 e - 0.70 v - 4.00.
    """
    vapour = (humidity / 100.0) * 6.105 * math.exp(17.27 * temperature_c / (237.7 + temperature_c))
    return round(temperature_c + 0.33 * vapour - 0.70 * wind_ms - 4.00)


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
    wind_ms = float(details.get("wind_speed") or 0)
    humidity = _whole(details.get("relative_humidity"))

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
        # When the reading was fetched (the cache keeps this stamp), not the first forecast hour:
        # the card must never claim fresher data than it has.
        "updated": datetime.now(zone).strftime("%H:%M"),
        "stale": False,
        "error": None,
        "service": "met",
        "source": "Data from MET Norway",
        "current": {
            "temperature_c": temperature,
            "feels_like_c": apparent_temperature(float(details.get("air_temperature") or 0), wind_ms, humidity),
            "condition": text,
            "short": short,
            "wind_kmh": _whole(wind_ms * 3.6),
            "humidity": humidity,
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


def fetch(
    place: dict[str, Any],
    days: int = 5,
    timeout: float = net.TIMEOUT,
    conditional: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(payload, caching headers) for this place; raises net.NotModified on a 304."""
    query = urllib.parse.urlencode(
        {"lat": round(float(place["latitude"]), 4), "lon": round(float(place["longitude"]), 4)}
    )
    body, meta = net.get(
        f"{FORECAST_URL}?{query}",
        {"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout,
        conditional,
    )
    return build_payload(json.loads(body.decode("utf-8")), place, limit=days), meta
