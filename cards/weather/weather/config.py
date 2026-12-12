"""The card's options: which service, which place.

The CLI, the options panel and the card all go through this module, so they can never
disagree about what is selected. The file is small on purpose: two keys, and the curated
places carry their own coordinates and zone so the first run needs no network at all.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULT = {"service": "met", "place": "trondheim"}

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


def load() -> dict[str, str]:
    """The saved options, or the defaults; an unreadable file never stops the card."""
    try:
        raw = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULT)
    if not isinstance(raw, dict):
        return dict(DEFAULT)
    return {
        "service": raw.get("service") if raw.get("service") in {s["key"] for s in SERVICES} else DEFAULT["service"],
        "place": raw.get("place") if isinstance(raw.get("place"), str) and raw.get("place") else DEFAULT["place"],
    }


def save(options: dict[str, str]) -> dict[str, str]:
    """Write the options, returning what was actually stored."""
    merged = {**load(), **{k: v for k, v in options.items() if v}}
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


def curated_place(reference: str) -> dict[str, Any] | None:
    """A place from the built-in list, matched by key or by name (case-insensitive)."""
    wanted = reference.strip().casefold()
    for entry in PLACES:
        if wanted in (entry["key"].casefold(), entry["name"].casefold(), entry["name"].split()[0].casefold()):
            return dict(entry)
    return None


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
