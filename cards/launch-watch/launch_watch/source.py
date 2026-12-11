"""Launch Library 2 (thespacedevs) fetcher with a disk cache.

Two endpoints are merged: ``/previous/`` (what has already flown) and
``/upcoming/`` (what is still ahead). The panel shows the most recent launches
with an outcome label, so a handful of past records always stays in the cache.

LL2 allows ~15 anonymous requests per hour. Outcome labels are derived locally
from the cached snapshot every time the panel re-runs, so the network TTL can
be generous: two hours by default.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from launch_watch.models import Launch, oslo_tz, parse_iso

API_ROOT = "https://ll.thespacedevs.com/2.3.0/launches"
API_PREVIOUS = f"{API_ROOT}/previous/"
API_UPCOMING = f"{API_ROOT}/upcoming/"
DEFAULT_TTL = 7200
USER_AGENT = "launch-watch/0.1 (+https://github.com/)"

# How far ahead the card looks. Anything further out is usually still a
# placeholder date, and the panel would just be noise.
UPCOMING_HORIZON_DAYS = 14


def cache_path() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "launch-watch" / "cache.json"


def _coerce_epoch(value: str | None, fallback: float = 0.0) -> float:
    dt = parse_iso(value)
    return dt.timestamp() if dt else fallback


def _normalise(raw: dict[str, Any]) -> Launch | None:
    """Turn one LL2 record into a Launch, tolerating any missing block."""
    net = raw.get("net")
    if not net:
        return None

    provider = raw.get("launch_service_provider") or {}
    pad = raw.get("pad") or {}
    location = pad.get("location") or {}
    country = location.get("country") or {}
    rocket = (raw.get("rocket") or {}).get("configuration") or {}
    status = raw.get("status") or {}
    precision = raw.get("net_precision") or {}

    rocket_name = rocket.get("full_name") or rocket.get("name") or ""
    mission = (raw.get("mission") or {}).get("name") or ""
    name = raw.get("name") or mission or "Unknown launch"

    # Nationality follows the operator, not the pad: an Ariane flying from
    # Kourou is French/European, not "French Guiana".
    provider_countries = provider.get("country") or []
    provider_country = ""
    if isinstance(provider_countries, list) and provider_countries:
        provider_country = (provider_countries[0] or {}).get("alpha_2_code") or ""

    return Launch(
        id=str(raw.get("id") or ""),
        name=name,
        provider=provider.get("name") or "",
        provider_abbrev=provider.get("abbrev") or "",
        rocket=rocket_name,
        pad=pad.get("name") or "",
        location=location.get("name") or "",
        country_code=country.get("alpha_2_code") or "",
        net=net,
        net_epoch=_coerce_epoch(net),
        precision=precision.get("abbrev") or "",
        status_abbrev=status.get("abbrev") or "",
        status_name=status.get("name") or "",
        window_start=raw.get("window_start"),
        window_end=raw.get("window_end"),
        webcast_live=bool(raw.get("webcast_live")),
        url=raw.get("url") or "",
        provider_country=provider_country,
    )


def _fetch_endpoint(url: str, limit: int, timeout: float) -> list[Launch]:
    query = urllib.parse.urlencode({"limit": max(1, limit), "mode": "detailed"})
    req = urllib.request.Request(
        f"{url}?{query}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    out: list[Launch] = []
    for raw in payload.get("results") or []:
        launch = _normalise(raw)
        if launch is not None:
            out.append(launch)
    return out


def fetch_remote(
    recent_limit: int = 6, upcoming_limit: int = 30, timeout: float = 20.0
) -> list[Launch]:
    """Merge past and upcoming launches, newest first.

    Deduplicated by id: LL2 leaves a launch in ``/upcoming/`` for a while after
    it flies, so the same record comes back from both endpoints. One endpoint
    failing is survivable as long as the other returns something.
    """
    merged: dict[str, Launch] = {}
    errors: list[Exception] = []

    for url, depth in ((API_PREVIOUS, recent_limit), (API_UPCOMING, upcoming_limit)):
        try:
            batch = _fetch_endpoint(url, depth, timeout)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            errors.append(exc)
            continue
        for launch in batch:
            key = launch.id or f"{launch.net}|{launch.name}"
            merged.setdefault(key, launch)

    if not merged and errors:
        raise errors[0]
    return sorted(merged.values(), key=lambda item: item.net_epoch, reverse=True)


def write_cache(launches: list[Launch]) -> None:
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "launches": [item.to_dict() for item in launches],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        tmp.replace(path)
    except OSError:
        pass


def read_cache() -> tuple[list[Launch], str | None]:
    """Return (launches, fetched_at) from disk, or ([], None) if unusable."""
    path = cache_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], None

    out: list[Launch] = []
    for entry in raw.get("launches") or []:
        if not isinstance(entry, dict) or not entry.get("net"):
            continue
        # Display-only keys written by to_dict; not dataclass fields.
        for derived in ("exact", "flag", "short_rocket", "mission",
                        "oslo_date", "oslo_clock", "oslo_label", "outcome",
                        "countdown", "elapsed"):
            entry.pop(derived, None)
        try:
            out.append(Launch(**entry))
        except TypeError:
            continue
    return out, raw.get("fetched_at")


def updated_label() -> str:
    """'14:32' in Oslo time: when the snapshot was fetched, not when rendered.

    The panel re-runs every thirty seconds but only touches the network every
    two hours, so this has to come from the cache timestamp. Reporting the
    render time would claim the data is fresher than it is.
    """
    _, fetched_at = read_cache()
    dt = parse_iso(fetched_at)
    if dt is None:
        return ""
    return dt.astimezone(oslo_tz()).strftime("%H:%M")


def cache_age_seconds() -> float | None:
    _, fetched_at = read_cache()
    dt = parse_iso(fetched_at)
    if dt is None:
        return None
    return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds())


def select(
    launches: list[Launch], limit: int = 3, now: datetime | None = None
) -> list[Launch]:
    """The most recent launches, then everything due within the horizon.

    Selected at call time rather than at fetch time, so a launch that flies
    between network refreshes still moves up the list on the next local run.
    The result reads as a table by date, oldest at the top and the furthest
    launch into the future at the bottom: the `limit` most recent launches
    (oldest first), then the upcoming ones (soonest first).
    """
    ref = now or datetime.now(timezone.utc)
    now_ts = ref.timestamp()
    horizon = now_ts + UPCOMING_HORIZON_DAYS * 86400

    past = [item for item in launches if 0 < item.net_epoch <= now_ts]
    past.sort(key=lambda item: item.net_epoch, reverse=True)

    soon = [item for item in launches if now_ts < item.net_epoch <= horizon]
    soon.sort(key=lambda item: item.net_epoch)

    return past[:limit][::-1] + soon


def get_launches(
    limit: int = 3,
    *,
    ttl: int = DEFAULT_TTL,
    force: bool = False,
    offline: bool = False,
) -> tuple[list[Launch], bool, str | None]:
    """Return (launches, stale, error).

    Fresh cache within TTL wins without touching the network, so re-running the
    panel every few minutes to refresh outcome labels never burns the LL2 rate
    limit.
    """
    age = cache_age_seconds()
    cached, _ = read_cache()

    if offline:
        if cached:
            return select(cached, limit), age is not None and age > ttl, None
        return [], False, "Offline mode (no cached launches)"

    if not force and cached and age is not None and age <= ttl:
        return select(cached, limit), False, None

    try:
        # Fetch deeper than we display so the cache keeps enough history to
        # keep the list filled for the whole two-hour TTL.
        fresh = fetch_remote(recent_limit=max(limit, 6))
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            error = "Rate limited by Launch Library 2 (15 req/h)"
        else:
            error = f"HTTP {exc.code} from Launch Library 2"
        if cached:
            return select(cached, limit), True, error
        return [], False, error
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        error = f"Request failed: {exc}"
        if cached:
            return select(cached, limit), True, error
        return [], False, error

    if not fresh:
        if cached:
            return select(cached, limit), True, "No launches returned"
        return [], False, "No launches returned"

    write_cache(fresh)
    return select(fresh, limit), False, None
