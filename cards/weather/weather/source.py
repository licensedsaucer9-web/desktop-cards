"""Pick the configured service and place, fetch, and keep one cached reading on disk.

The card asks for the default; the options panel and the CLI pass a service or a place
explicitly. Every service costs requests, so a reading is reused for ten minutes and a
refused refresh keeps the last good one, marked stale, rather than blanking the card.
"""

from __future__ import annotations

import json
import os
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from weather import config, met, openmeteo

DEFAULT_TTL = 600
PROVIDERS = {"met": met.fetch, "open-meteo": openmeteo.fetch}


def cache_path() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "weather" / "cache.json"


def write_cache(payload: dict[str, Any]) -> None:
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {"fetched_at": datetime.now(timezone.utc).isoformat(), "payload": payload},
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
    place: str | None = None,
    days: int = 5,
    ttl: int = DEFAULT_TTL,
    force: bool = False,
    offline: bool = False,
    service: str | None = None,
) -> tuple[dict[str, Any] | None, bool, str | None]:
    """(payload, stale, error), never raising for weather, network or configuration trouble."""
    options = config.load()
    service_key = service or options["service"]
    reference = (place or options["place"]).strip() or config.DEFAULT["place"]

    cached, _fetched_at, age = read_cache()
    same_reading = (
        bool(cached)
        and cached.get("service") == service_key
        and cached.get("place_key") == reference.casefold()
    )

    if offline:
        if cached:
            return {**cached, "stale": True, "error": None}, True, None
        return None, False, "offline and nothing cached"

    if same_reading and not force and age is not None and age < ttl:
        return {**cached, "stale": False, "error": None}, False, None

    try:
        entry = config.service(service_key)
        resolved = config.resolve_place(reference)
        payload = PROVIDERS[service_key](resolved, days)
        payload.update(
            {
                "service": service_key,
                "source": entry["source"],
                "place_key": reference.casefold(),
            }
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
        TypeError,
        ValueError,
    ) as exc:
        message = str(exc) or exc.__class__.__name__
        if cached:
            return {**cached, "stale": True, "error": message}, True, message
        return None, False, message


def options_payload() -> dict[str, Any]:
    """What the options panel shows: the choices, and what is selected right now."""
    current = config.load()
    chosen_place = config.curated_place(current["place"]) or {
        "key": current["place"],
        "name": current["place"],
        "region": "",
    }
    return {
        "service": config.service(current["service"]),
        "place": {
            "key": chosen_place.get("key"),
            "name": chosen_place.get("name"),
            "region": chosen_place.get("region", ""),
        },
        "services": [dict(entry) for entry in config.SERVICES],
        "places": [
            {"key": place["key"], "name": place["name"], "region": place["region"]}
            for place in config.all_places()
        ],
        "defaults": dict(config.DEFAULT),
    }
