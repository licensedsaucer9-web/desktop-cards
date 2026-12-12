"""Where a reading is kept, how long it stays good, and when a failed attempt may be retried.

Every entry is keyed by service, place and day count, so one place's reading can never be shown
for another. MET's terms set the pace: 30 minutes between fetches for Nordic coordinates and three
hours elsewhere, and never before their `Expires` header says so, so `Expires` can lengthen the
wait but not shorten it (a skewed local clock would otherwise refetch on every poll). A failure backs
off the same way, longer on a 429 or when the server sends `Retry-After`. A little jitter keeps
retries from lining up.
"""

from __future__ import annotations

import json
import os
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VERSION = 2

# Roughly MET's Nordic coverage (Norway, Sweden, Finland, Denmark, Iceland at the edges).
NORDIC = (54.0, 72.0, 4.0, 32.0)

# Provider terms: MET is cached for half an hour in the Nordics and three hours elsewhere;
# Open-Meteo allows a short cache, and ten minutes is plenty for a desktop widget.
TTL = {"met": {"nordic": 1800, "other": 10800}, "open-meteo": {"nordic": 600, "other": 600}}
BACKOFF = {"nordic": 1800, "other": 10800}
JITTER = 0.1


def is_nordic(latitude: float, longitude: float) -> bool:
    lat_min, lat_max, lon_min, lon_max = NORDIC
    return lat_min <= latitude <= lat_max and lon_min <= longitude <= lon_max


def ttl_for(service: str, latitude: float, longitude: float) -> int:
    table = TTL.get(service, TTL["met"])
    return table["nordic" if is_nordic(latitude, longitude) else "other"]


def backoff_for(
    latitude: float, longitude: float, retry_after: int | None = None, status: int | None = None
) -> int:
    """Seconds before another attempt: the regional minimum, or Retry-After when that is longer.

    A 429 that names no time waits twice the minimum: we were told we ask too often.
    """
    base = BACKOFF["nordic" if is_nordic(latitude, longitude) else "other"]
    if status == 429 and not retry_after:
        base *= 2
    if retry_after:
        base = max(base, int(retry_after))
    # Jitter only ever lengthens the wait, so a Retry-After minimum is never undercut.
    return max(60, int(base * random.uniform(1.0, 1.0 + JITTER)), int(retry_after or 0))


def cache_path() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "weather" / "cache.json"


def key(service: str, place_key: str, days: int) -> str:
    return f"{service}:{place_key}:{max(1, days)}"


def now() -> float:
    return datetime.now(timezone.utc).timestamp()


def _read() -> dict[str, Any]:
    try:
        raw = json.loads(cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict) or raw.get("version") != VERSION:
        return {}
    entries = raw.get("entries")
    return entries if isinstance(entries, dict) else {}


def _write(entries: dict[str, Any]) -> None:
    """Best effort: a cache that cannot be written is a slow card, not an error on the desktop."""
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": VERSION, "entries": entries}, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def read_entry(entry_key: str) -> dict[str, Any] | None:
    """A usable entry for this key, or None when there is nothing worth serving."""
    entry = _read().get(entry_key)
    return entry if isinstance(entry, dict) else None


def has_payload(entry: dict[str, Any] | None) -> bool:
    """Whether this entry holds a reading, as opposed to only the memory of a failed attempt."""
    payload = (entry or {}).get("payload")
    return isinstance(payload, dict) and bool(payload.get("days"))


def save_entry(entry_key: str, payload: dict[str, Any], meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Store a fresh reading together with the headers that say when it may be refetched."""
    entries = _read()
    entry = {
        "fetched_at": now(),
        "payload": payload,
        "expires": (meta or {}).get("expires"),
        "last_modified": (meta or {}).get("last_modified"),
        "retry_at": None,
        "error": None,
    }
    entry["payload"] = {**payload, "stale": False, "error": None}
    entries[entry_key] = entry
    _write(entries)
    return entry


def mark_attempt(entry_key: str, message: str, retry_at: float) -> None:
    """Remember a failed attempt, keeping any reading it already had for the same place."""
    entries = _read()
    entry = entries.get(entry_key)
    if not isinstance(entry, dict):
        entry = {"fetched_at": None, "payload": None, "expires": None, "last_modified": None}
    entry.update({"retry_at": retry_at, "error": message})
    entries[entry_key] = entry
    _write(entries)


def fresh(entry: dict[str, Any], ttl: int) -> bool:
    """True while the entry is inside our TTL or the server's Expires, whichever ends later."""
    fetched_at = entry.get("fetched_at")
    if not isinstance(fetched_at, (int, float)):
        return False
    if now() - fetched_at < ttl:
        return True
    expires = entry.get("expires")
    return isinstance(expires, (int, float)) and now() < expires


def waiting(entry: dict[str, Any]) -> float:
    """Seconds left before a failed attempt may be retried; 0 when it may be tried now."""
    retry_at = entry.get("retry_at")
    if not isinstance(retry_at, (int, float)):
        return 0.0
    return max(0.0, retry_at - now())
