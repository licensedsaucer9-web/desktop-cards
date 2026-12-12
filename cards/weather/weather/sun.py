"""Sunrise and sunset from coordinates, for the MET provider.

MET's forecast has no daylight window (it lives in a separate product there), and asking a
second endpoint for it would double the requests for one line of text. The NOAA solar
equations are accurate to a minute or two at these latitudes, which is all the card shows.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ZENITH = 90.833  # official sunrise/sunset: the sun's upper limb, with refraction


def _minutes_utc(n: int, latitude: float, longitude: float) -> tuple[float | None, float | None]:
    """(sunrise, sunset) as minutes after 00:00 UTC, or (None, None) for polar day/night."""
    gamma = 2 * math.pi / 365 * (n - 1 + 0.5)
    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )
    lat = math.radians(latitude)
    try:
        cos_ha = math.cos(math.radians(ZENITH)) / (math.cos(lat) * math.cos(decl)) - math.tan(lat) * math.tan(decl)
    except ZeroDivisionError:
        return None, None
    if not -1 <= cos_ha <= 1:
        return None, None
    ha = math.degrees(math.acos(cos_ha))
    sunrise = 720 - 4 * (longitude + ha) - eqtime
    sunset = 720 - 4 * (longitude - ha) - eqtime
    return sunrise % 1440, sunset % 1440


def sun_times(day: date, latitude: float, longitude: float, zone: str) -> tuple[str, str]:
    """('09:09', '15:11') in the place's own zone, or ('', '') when the sun never rises or sets."""
    rise, settle = _minutes_utc(day.timetuple().tm_yday, latitude, longitude)
    if rise is None or settle is None:
        return "", ""
    tz = ZoneInfo(zone)
    midnight = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    return (
        (midnight + timedelta(minutes=rise)).astimezone(tz).strftime("%H:%M"),
        (midnight + timedelta(minutes=settle)).astimezone(tz).strftime("%H:%M"),
    )
