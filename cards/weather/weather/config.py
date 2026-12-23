"""The card's options: which service, which place, and any places you picked yourself.

The CLI, the options panel and the card all go through this module, so they can never
disagree about what is selected. Curated places carry their own coordinates and zone so the
first run needs no network at all; a place found with the search is stored next to them, so
it keeps working even when the geocoder is unreachable later.

The Automatic choice is a place reference like any other (`"place": "auto"`), kept separate from
`manual`, so switching back to a manual place restores the one that was chosen before. A file that
cannot be read (bad JSON, bytes that are not UTF-8) degrades to the defaults and leaves a message
for the panel instead of a traceback, and a save that fails raises `ConfigError` so the panel can
show it.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

AUTO = "auto"

DEFAULT: dict[str, Any] = {
    "service": "met",
    "place": "trondheim",
    "manual": "trondheim",
    "places": {},
}

SERVICES: list[dict[str, str]] = [
    # The footer text, worded the way each service asks to be credited.
    {"key": "met", "label": "yr.no (MET Norway)", "source": "Data from MET Norway"},
    {"key": "open-meteo", "label": "Open-Meteo", "source": "Data from Open-Meteo"},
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

_last_error = ""


class ConfigError(Exception):
    """The options could not be saved; the caller shows it instead of pretending they were."""


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "desktop-cards" / "weather.json"


def load_error() -> str:
    """Why the last `load()` fell back to defaults, or '' when it read the file cleanly."""
    return _last_error


def _read() -> dict[str, Any]:
    global _last_error
    _last_error = ""
    try:
        raw = json.loads(config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError:
        _last_error = "weather.json is not valid UTF-8; using the defaults"
        return {}
    except json.JSONDecodeError:
        _last_error = "weather.json is not valid JSON; using the defaults"
        return {}
    except OSError as exc:
        _last_error = f"weather.json could not be read: {exc.strerror or exc}; using the defaults"
        return {}
    if not isinstance(raw, dict):
        _last_error = "weather.json does not contain an object; using the defaults"
        return {}
    return raw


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
        "name": str(value.get("name") or "").strip() or "?",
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
    wanted = raw.get("service")
    service_key = wanted if wanted in [s["key"] for s in SERVICES] else DEFAULT["service"]
    place = raw.get("place") if isinstance(raw.get("place"), str) and raw.get("place") else DEFAULT["place"]
    manual = raw.get("manual") if isinstance(raw.get("manual"), str) and raw.get("manual") else DEFAULT["manual"]
    if place != AUTO:
        manual = place
    return {"service": service_key, "place": place, "manual": manual, "places": saved_places()}


def manual_place(options: dict[str, Any] | None = None) -> str:
    """The place to fall back to when Automatic fails: the last manual choice, else Trondheim."""
    options = options or load()
    return options.get("manual") or DEFAULT["manual"]


def save(options: dict[str, Any]) -> dict[str, Any]:
    """Write the options, returning what was actually stored. Raises ConfigError when it cannot."""
    merged = {key: value for key, value in load().items()}
    if load_error():  # saving would replace every place in it with the defaults
        raise ConfigError(f"not saved, fix the file first: {load_error()}")
    for key, value in options.items():
        if value or key == "places":
            merged[key] = value
    path = config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        raise ConfigError(f"could not save weather.json: {exc.strerror or exc}") from exc
    return merged


def select_place(reference: str) -> dict[str, Any]:
    """Save a place key, or Automatic; a manual choice is remembered for the way back."""
    if reference == AUTO:
        return save({"place": AUTO})
    return save({"place": reference, "manual": reference})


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
    places = all_places()
    # The best match over every place wins: "Santiago" is not Santiago de Compostela if both are saved.
    for name_of in (lambda e: e["key"], lambda e: e["name"], lambda e: e["name"].split()[0]):
        for entry in places:
            if name_of(entry).casefold() == wanted:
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


def _same_place(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Two records for the same spot, even if the provider worded the region differently."""
    return (
        left["name"].casefold() == right["name"].casefold()
        and abs(left["latitude"] - right["latitude"]) < 0.01
        and abs(left["longitude"] - right["longitude"]) < 0.01
    )


def remember_place(record: dict[str, Any]) -> str:
    """Store a found place and select it, returning the key it was stored under.

    Choosing the same spot again (the geocoder sometimes words the region differently) reuses
    its key and updates the wording instead of adding `paris-3`, `paris-4`, ...
    """
    clean = _record(record)
    if not clean:
        raise LookupError("place without coordinates")
    key = slug(clean["name"], clean["region"])
    stored = saved_places()
    for existing_key, existing in stored.items():
        if _same_place(existing, clean):
            key = existing_key
            break
    else:
        if key in stored:
            counter = 2
            while stored.get(f"{key}-{counter}", clean) != clean:
                counter += 1
            key = f"{key}-{counter}"
    stored[key] = clean
    save({"places": stored, "place": key, "manual": key})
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
