"""Where this internet connection is, for the options panel's Automatic choice.

There is no GeoClue on this desktop, so the location comes from the public IP address: ipwho.is
answers keyless over HTTPS and reports the city, region and coordinates its database has for that
address. It therefore sees the public IP and nothing else, which is exactly what the README's
privacy note tells the reader. A wrong answer is expected rather than exceptional (an ISP can
register a whole block in another town, and a VPN exits elsewhere), so the card names the place it
was given and marks it automatic; the caller falls back to the manual place when this fails. A failure is
remembered and not retried until its backoff ends, the same as a failed forecast.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from weather import cache, config, net

URL = "https://ipwho.is/"
USER_AGENT = "desktop-cards-weather/1.0 (desktop card, opt-in IP location)"
CACHE_TTL = 6 * 3600


def cache_path() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "weather" / "geoip.json"


def _place(payload: Any) -> dict[str, Any]:
    """The provider's answer as a place record; anything unusable is a LookupError."""
    if not isinstance(payload, dict) or not payload.get("success", False):
        message = payload.get("message") if isinstance(payload, dict) else None
        raise LookupError(f"geolocation failed: {message or 'no answer'}")
    name = str(payload.get("city") or payload.get("region") or "").strip()
    try:
        latitude = float(payload["latitude"])
        longitude = float(payload["longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise LookupError("geolocation answer has no coordinates") from exc
    if not name:
        raise LookupError("geolocation answer has no place name")
    region = ", ".join(
        bit for bit in (payload.get("region"), payload.get("country")) if isinstance(bit, str) and bit
    )
    zone = ((payload.get("timezone") or {}).get("id")) or "UTC"
    return {
        "name": name,
        "region": region,
        "latitude": latitude,
        "longitude": longitude,
        "timezone": str(zone),
    }


def detect(timeout: float = 10.0) -> dict[str, Any]:
    """Ask the service where this connection is; raises LookupError or a network error."""
    body, _meta = net.get(URL, {"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout)
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LookupError("geolocation answer was not JSON") from exc
    return _place(payload)


def _read() -> dict[str, Any]:
    try:
        raw = json.loads(cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write(record: dict[str, Any]) -> None:
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def cached(max_age: float | None = CACHE_TTL) -> dict[str, Any] | None:
    """The place detected within `max_age` seconds (None: however old), without the network."""
    raw = _read()
    try:
        fetched_at = float(raw["fetched_at"])
        place = raw["place"]
    except (ValueError, KeyError, TypeError):
        return None
    if max_age is not None and cache.now() - fetched_at >= max_age:
        return None
    return place if isinstance(place, dict) and "latitude" in place else None


def locate(force: bool = False, timeout: float = 10.0) -> dict[str, Any]:
    """The connection's place, from the six-hour cache unless `force`; raises when unknown."""
    record = _read()
    if not force:
        remembered = cached()
        if remembered:
            return remembered
        if cache.waiting(record) > 0:
            raise LookupError(record.get("error") or "waiting before the next attempt")
    try:
        place = detect(timeout)
    except (net.Failed, OSError, EOFError, LookupError, ValueError, TypeError, AttributeError) as exc:
        # Nothing is known about where we are, so the card's default (Nordic) minimum applies.
        nordic = config.PLACES[0]
        wait = cache.backoff_for(
            nordic["latitude"], nordic["longitude"],
            getattr(exc, "retry_after", None), getattr(exc, "status", None),
        )
        message = str(exc) or exc.__class__.__name__
        _write({**record, "retry_at": cache.now() + wait, "error": message})
        raise
    _write({"fetched_at": cache.now(), "place": place})
    return place
