"""Open-Meteo responses turned into the display-ready payload the card reads.

Everything the card shows is decided here: temperatures become whole degrees, times
become HH:MM strings in the place's own zone, and WMO codes become words. The QML
never parses a date or formats a number, so these rules live in one place and are
tested in one place.
"""

from __future__ import annotations

from datetime import date
from typing import Any

# WMO 4677 codes, the set Open-Meteo reports: code -> (short word for the strip, full text).
WMO: dict[int, tuple[str, str]] = {
    0: ("Clear", "Clear sky"),
    1: ("Mostly clear", "Mainly clear"),
    2: ("Partly", "Partly cloudy"),
    3: ("Cloudy", "Overcast"),
    45: ("Fog", "Fog"),
    48: ("Fog", "Depositing rime fog"),
    51: ("Drizzle", "Light drizzle"),
    53: ("Drizzle", "Drizzle"),
    55: ("Drizzle", "Dense drizzle"),
    56: ("Sleet", "Light freezing drizzle"),
    57: ("Sleet", "Freezing drizzle"),
    61: ("Rain", "Light rain"),
    63: ("Rain", "Rain"),
    65: ("Rain", "Heavy rain"),
    66: ("Sleet", "Light freezing rain"),
    67: ("Sleet", "Freezing rain"),
    71: ("Snow", "Light snow"),
    73: ("Snow", "Snow"),
    75: ("Snow", "Heavy snow"),
    77: ("Snow", "Snow grains"),
    80: ("Showers", "Light showers"),
    81: ("Showers", "Showers"),
    82: ("Showers", "Violent showers"),
    85: ("Snow", "Light snow showers"),
    86: ("Snow", "Snow showers"),
    95: ("Storm", "Thunderstorm"),
    96: ("Storm", "Thunderstorm with hail"),
    99: ("Storm", "Heavy thunderstorm with hail"),
}

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def describe(code: Any, is_day: bool = True) -> tuple[str, str]:
    """The short and long wording for a weather code; unknown codes say so, they never guess."""
    try:
        key = int(code)
    except (TypeError, ValueError):
        return "—", "Unknown"
    short, text = WMO.get(key, ("—", "Unknown"))
    if key == 0 and not is_day:
        return short, "Clear night"
    return short, text


def hhmm(stamp: Any) -> str:
    """'2026-12-12T09:09' -> '09:09'; anything without a clock (a date-only stamp) -> ''."""
    if not isinstance(stamp, str) or "T" not in stamp:
        return ""
    return stamp.split("T", 1)[1][:5]


def weekday(of: str) -> str:
    """'2026-12-12' -> 'Fri', in English whatever the machine's locale is."""
    try:
        return WEEKDAYS[date.fromisoformat(of).weekday()]
    except (TypeError, ValueError):
        return ""


def _whole(value: Any, fallback: int = 0) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return fallback


def build_payload(
    raw: dict[str, Any],
    *,
    place: str,
    region: str = "",
    latitude: float | None = None,
    longitude: float | None = None,
    stale: bool = False,
    error: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """The whole card payload from one Open-Meteo forecast response.

    Raises ValueError when the response has no current reading or no daily rows, so a
    malformed answer becomes a visible error instead of a card full of zeros.
    """
    current = raw.get("current") or {}
    daily = raw.get("daily") or {}
    dates = daily.get("time") or []
    if not current or not dates:
        raise ValueError("incomplete forecast")

    highs = daily.get("temperature_2m_max") or []
    lows = daily.get("temperature_2m_min") or []
    codes = daily.get("weather_code") or []
    sunrises = daily.get("sunrise") or []
    sunsets = daily.get("sunset") or []

    is_day = bool(current.get("is_day", 1))
    short, text = describe(current.get("weather_code"), is_day)

    days: list[dict[str, Any]] = []
    count = min(len(dates), len(highs), len(lows))
    if limit is not None:
        count = min(count, max(1, limit))
    for index in range(count):
        day_short, day_text = describe(
            codes[index] if index < len(codes) else None, True
        )
        days.append(
            {
                "date": dates[index],
                "weekday": weekday(dates[index]),
                "label": "Today" if index == 0 else weekday(dates[index]),
                "high_c": _whole(highs[index]),
                "low_c": _whole(lows[index]),
                "condition": day_text,
                "short": day_short,
            }
        )

    observed = hhmm(current.get("time"))
    return {
        "place": place,
        "region": region,
        "latitude": latitude if latitude is not None else raw.get("latitude"),
        "longitude": longitude if longitude is not None else raw.get("longitude"),
        "timezone": raw.get("timezone", ""),
        "updated": observed,
        "stale": bool(stale),
        "error": error,
        "current": {
            "temperature_c": _whole(current.get("temperature_2m")),
            "feels_like_c": _whole(current.get("apparent_temperature")),
            "condition": text,
            "short": short,
            "wind_kmh": _whole(current.get("wind_speed_10m")),
            "humidity": _whole(current.get("relative_humidity_2m")),
            "is_day": is_day,
        },
        "today": {
            "high_c": _whole(highs[0]) if highs else 0,
            "low_c": _whole(lows[0]) if lows else 0,
            "sunrise": hhmm(sunrises[0]) if sunrises else "",
            "sunset": hhmm(sunsets[0]) if sunsets else "",
        },
        "days": days,
    }
