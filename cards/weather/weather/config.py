"""The card's options: which service, which place, and any places you picked yourself.

The CLI, the options panel and the card all go through this module, so they can never
disagree about what is selected. Curated places carry their own coordinates and zone so the
first run needs no network at all; a place found with the search is stored next to them, so
it keeps working even when the geocoder is unreachable later.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

DEFAULT: dict[str, Any] = {"service": "met", "place": "trondheim", "places": {}}

SERVICES: list[dict[str, str]] = [
    {"key": "met", "label": "yr.no (MET Norway)", "source": "met.no"},
    {"key": "open-meteo", "label": "Open-Meteo", "source": "open-meteo.com"},
]

# Trondheim first: it is the default, and it is the only place the card needs to
# know without asking a geocoder.
PLACES: list[dict[str, Any]] = [
    {"key": "trondheim", "name": "Trondheim", "region": "Norway",
     "latitude": 63.4305, "longitude": 10.3951, "timezone": "Europe/Oslo"},
    {"key": "oslo", "name": "Oslo", "region": "Norway",
     "latitude": 59.9139, "longitude": 10.7522, "timezone": "Europe/Oslo"},
    {"key": "bergen", "name": "Bergen", "region": "Norway",
     "latitude": 60.3913, "longitude": 5.3221, "timezone": "Europe/Oslo"},
    {"key": "tromso", "name": "Tromsø", "region": "Norway",
     "latitude": 69.6492, "longitude": 18.9553, "timezone": "Europe/Oslo"},
    {"key": "stavanger", "name": "Stavanger", "region": "Norway",
     "latitude": 58.9700, "longitude": 5.7331, "timezone": "Europe/Oslo"},
]


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "desktop-cards" / "weather.json"


def _read() -> dict[str, Any]:
    try:
        raw = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _record(value: Any) -> dict[str, Any] | None:
    """A stored place, if it still has the numbers the forecast needs."""
    if not isinstance(value, dict):
        return None
    try:
        latitude = float(value["latitude"])
        longitude = float(value["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    return {
        "name": str(value.get("name") or "?"),
        "region": str(value.get("region") or ""),
        "latitude": latitude,
        "longitude": longitude,
        "timezone": str(value.get("timezone") or "UTC"),
    }


def saved_places() -> dict[str, dict[str, Any]]:
    """Places the panel's search has stored, keyed by their slug."""
    raw = _read().get("places")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for key, value in raw.items():
        record = _record(value)
        if isinstance(key, str) and key and record:
            out[key] = record
    return out


def load() -> dict[str, Any]:
    """The saved options, or the defaults; an unreadable file never stops the card."""
    raw = _read()
    service_key = raw.get("service") if raw.get("service") in {s["key"] for s in SERVICES} else DEFAULT["service"]
    place = raw.get("place") if isinstance(raw.get("place"), str) and raw.get("place") else DEFAULT["place"]
    return {"service": service_key, "place": place, "places": saved_places()}


def save(options: dict[str, Any]) -> dict[str, Any]:
    """Write the options, returning what was actually stored."""
    merged = load()
    for key, value in options.items():
        if value:
            merged[key] = value
    path = config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass
    return merged


def service(key: str) -> dict[str, str]:
    for entry in SERVICES:
        if entry["key"] == key:
            return entry
    raise LookupError(f"unknown service: {key}")


def all_places() -> list[dict[str, Any]]:
    """The built-in places first, then whatever was found with the search."""
    stored = saved_places()
    return [dict(entry) for entry in PLACES] + [
        {"key": key, **record} for key, record in stored.items()
    ]


def curated_place(reference: str) -> dict[str, Any] | None:
    """A place we already know, matched by key or by name (case-insensitive)."""
    wanted = reference.strip().casefold()
    for entry in all_places():
        names = (entry["key"].casefold(), entry["name"].casefold(), entry["name"].split()[0].casefold())
        if wanted in names:
            return entry
    return None


def slug(name: str, region: str = "") -> str:
    """A short stable key for a found place, e.g. 'ulaanbaatar-ulaanbaatar'."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    parts = [part for part in re.split(r"[^a-z0-9]+", ascii_name.casefold()) if part]
    key = "-".join(parts) or "place"
    if any(entry["key"] == key for entry in PLACES):
        ascii_region = unicodedata.normalize("NFKD", region).encode("ascii", "ignore").decode("ascii")
        extra = [part for part in re.split(r"[^a-z0-9]+", ascii_region.casefold()) if part]
        key = "-".join([key, *extra]) or key
    return key


def remember_place(record: dict[str, Any]) -> str:
    """Store a found place and select it, returning the key it was stored under."""
    clean = _record(record)
    if not clean:
        raise LookupError("place without coordinates")
    key = slug(clean["name"], clean["region"])
    stored = saved_places()
    if key in stored and stored[key] != clean:
        counter = 2
        while stored.get(f"{key}-{counter}", clean) != clean:
            counter += 1
        key = f"{key}-{counter}"
    stored[key] = clean
    save({"places": stored, "place": key})
    return key


def resolve_place(reference: str) -> dict[str, Any]:
    """(name, region, latitude, longitude, timezone) for a key, a name, or anything geocodable."""
    found = curated_place(reference)
    if found:
        return found
    from weather import openmeteo  # imported here so the curated list needs no module cycle

    name, region, latitude, longitude, timezone = openmeteo.geocode(reference)
    return {
        "key": reference.strip().casefold(),
        "name": name,
        "region": region,
        "latitude": latitude,
        "longitude": longitude,
        "timezone": timezone or "UTC",
    }
