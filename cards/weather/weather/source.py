"""Pick the configured service and place, fetch, and keep one cached reading on disk.

The card asks for the default; the options panel and the CLI pass a service or a place
explicitly. A reading is keyed by service, place and day count, so a failure for the newly chosen
place can never show the previous place's weather. Freshness follows the provider's terms: MET's
own `Expires` header and the regional TTL in `cache.py`; a failure records when another attempt is
allowed, so a 429 or an outage does not turn into a request every thirty seconds.
"""

from __future__ import annotations

import json
import urllib.error
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from weather import cache, config, geoip, met, net, openmeteo

PROVIDERS = {"met": met.fetch, "open-meteo": openmeteo.fetch}

# Kept for callers that want the old default; the real TTL is per service and place (cache.ttl_for).
DEFAULT_TTL = cache.TTL["open-meteo"]["nordic"]

NETWORK_TROUBLE = (
    net.Failed,
    urllib.error.URLError,
    TimeoutError,
    OSError,
    EOFError,
    json.JSONDecodeError,
    LookupError,
    KeyError,
    TypeError,
    ValueError,
    AttributeError,  # valid JSON of the wrong shape, e.g. a list where an object belongs
)


def _known_manual_place(options: dict[str, Any]) -> dict[str, Any]:
    """The manual place without asking the network, else the default."""
    return config.curated_place(config.manual_place(options)) or config.curated_place(config.DEFAULT["manual"])


def _auto_place(options: dict[str, Any], offline: bool = False) -> tuple[dict[str, Any], dict[str, Any]]:
    """(place, what the header should say) for Automatic, falling back to the manual place."""
    if offline:
        remembered = geoip.cached(max_age=None)
        if remembered:
            return remembered, {"active": True, "fallback": False, "reason": None}
        return _known_manual_place(options), {"active": True, "fallback": True, "reason": "offline"}
    try:
        place = geoip.locate()
        return place, {"active": True, "fallback": False, "reason": None}
    except NETWORK_TROUBLE as exc:
        reason = str(exc) or exc.__class__.__name__
        fallback = config.manual_place(options)
        try:
            place = config.resolve_place(fallback)
        except NETWORK_TROUBLE:
            place = _known_manual_place(options)
        return place, {"active": True, "fallback": True, "reason": reason}


def _stamp_now(payload: dict[str, Any]) -> str:
    """The fetch time as HH:MM where the place is, which is what `updated` now means."""
    try:
        zone = ZoneInfo(payload.get("timezone") or "UTC")
    except (KeyError, ValueError):
        zone = timezone.utc
    return datetime.now(zone).strftime("%H:%M")


def _with_place(payload: dict[str, Any], place: dict[str, Any]) -> dict[str, Any]:
    """The resolved place's name and coordinates, whichever reference asked for it."""
    return {
        **payload,
        "place": place.get("name") or payload.get("place") or "",
        "region": place.get("region") or payload.get("region") or "",
        "latitude": place.get("latitude"),
        "longitude": place.get("longitude"),
        "timezone": place.get("timezone") or payload.get("timezone") or "",
    }


def _coords(place: dict[str, Any] | None, entry: dict[str, Any] | None) -> tuple[float, float]:
    for source in (place, (entry or {}).get("payload")):
        if isinstance(source, dict):
            try:
                return float(source["latitude"]), float(source["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
    return 63.4305, 10.3951  # Trondheim: only used to pick a backoff when nothing is known yet


def get_weather(
    place: str | None = None,
    days: int = 5,
    ttl: int | None = None,
    force: bool = False,
    offline: bool = False,
    service: str | None = None,
    header: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, bool, str | None]:
    """(payload, stale, error), never raising for weather, network or configuration trouble.

    `header`, when given, receives the Automatic place and its state, so the card can still title
    itself when there is no reading.
    """
    options = config.load()
    service_key = service or options["service"]
    reference = (place or options["place"]).strip() or config.DEFAULT["place"]
    days = max(1, days)

    auto_info: dict[str, Any] | None = None
    place_error: str | None = None
    resolved: dict[str, Any] | None = None

    if reference == config.AUTO:
        resolved, auto_info = _auto_place(options, offline)
        if header is not None:
            header.update({"place": resolved.get("name") or "", "auto": auto_info})
        if auto_info.get("fallback"):
            place_error = f"automatic location unavailable: {auto_info.get('reason')}"
        place_ref = f"auto:{float(resolved['latitude']):.2f},{float(resolved['longitude']):.2f}"
    else:
        resolved = config.curated_place(reference)
        place_ref = (resolved["key"] if resolved else reference).casefold()

    entry_key = cache.key(service_key, place_ref, days)
    entry = cache.read_entry(entry_key)

    def serve(payload: dict[str, Any], stale: bool, error: str | None) -> tuple[dict[str, Any], bool, str | None]:
        out = _with_place(payload, resolved) if resolved else dict(payload)
        out["auto"] = auto_info or {"active": False, "fallback": False, "reason": None}
        if error:
            out["error"] = error
        return {**out, "stale": stale}, stale, error

    if offline:
        if cache.has_payload(entry):
            return serve(entry["payload"], True, entry.get("error"))
        return None, False, "offline and nothing cached for this place"

    if entry and not force:
        if cache.waiting(entry) > 0:
            reason = entry.get("error") or "waiting before the next attempt"
            if cache.has_payload(entry):
                return serve(entry["payload"], True, reason)
            return None, False, place_error or reason
        latitude, longitude = _coords(resolved, entry)
        regional = cache.ttl_for(service_key, latitude, longitude)
        limit = regional if ttl is None else ttl
        if service_key == "met":
            limit = max(limit, regional)  # MET's minimum is theirs, not ours to shorten
        if cache.fresh(entry, limit):
            return serve(entry["payload"], False, None)

    conditional = None
    if entry and entry.get("last_modified"):
        conditional = {"last_modified": entry["last_modified"]}

    retry_after: int | None = None
    status: int | None = None
    try:
        resolved = resolved or config.resolve_place(reference)
        payload, meta = PROVIDERS[service_key](resolved, days, conditional=conditional)
    except net.NotModified as exc:
        # The server says our copy is still current: keep it, but stamp the check as the fetch.
        if entry and resolved:
            merged = _with_place(entry["payload"], resolved)
            merged["updated"] = _stamp_now(merged)
            cache.save_entry(
                entry_key, merged, {**exc.meta, "last_modified": entry.get("last_modified")}
            )
            return serve(merged, False, place_error)
        message = "server said not modified but nothing was cached"
    except NETWORK_TROUBLE as exc:
        message = str(exc) or exc.__class__.__name__
        retry_after = getattr(exc, "retry_after", None)
        status = getattr(exc, "status", None)
    else:
        payload.update(
            {
                "service": service_key,
                "source": config.service(service_key)["source"],
                "place_key": place_ref,
                "auto": auto_info or {"active": False, "fallback": False, "reason": None},
            }
        )
        payload = _with_place(payload, resolved)
        payload["updated"] = _stamp_now(payload)
        cache.save_entry(entry_key, payload, meta)
        return serve(payload, False, place_error)

    latitude, longitude = _coords(resolved, entry)
    cache.mark_attempt(
        entry_key, message, cache.now() + cache.backoff_for(latitude, longitude, retry_after, status)
    )
    combined = place_error or message
    if cache.has_payload(entry):
        return serve(entry["payload"], True, combined)
    return None, False, combined


def options_payload() -> dict[str, Any]:
    """What the options panel shows: the choices, and what is selected right now."""
    current = config.load()
    automatic = current["place"] == config.AUTO
    if automatic:
        manual = config.manual_place(current)
        # Never geocode just to draw the panel: an unknown name is shown as it was saved.
        chosen_place = config.curated_place(manual) or {"key": manual, "name": manual, "region": ""}
    else:
        chosen_place = config.curated_place(current["place"]) or {
            "key": current["place"],
            "name": current["place"],
            "region": "",
        }
    cached_auto = geoip.cached() if automatic else None
    return {
        "service": config.service(current["service"]),
        "place": {
            "key": config.AUTO if automatic else chosen_place.get("key"),
            "name": chosen_place.get("name"),
            "region": chosen_place.get("region", ""),
        },
        "auto": {
            "key": config.AUTO,
            "selected": automatic,
            "name": (cached_auto or {}).get("name", ""),
        },
        "manual": current["manual"],
        "services": [dict(entry) for entry in config.SERVICES],
        "places": [
            {"key": place["key"], "name": place["name"], "region": place["region"]}
            for place in config.all_places()
        ],
        "defaults": {key: config.DEFAULT[key] for key in ("service", "place")},
        "error": config.load_error(),
    }
