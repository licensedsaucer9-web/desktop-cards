"""Launch Library 2 (thespacedevs) fetcher with a disk cache.

Two endpoints are merged: ``/previous/`` (what has already flown) and
``/upcoming/`` (what is still ahead). The panel shows the most recent launches
with an outcome label, so a handful of past records always stays in the cache.

LL2 allows ~15 anonymous requests per hour. Outcome labels are derived locally
from the cached snapshot every time the panel re-runs, so the network TTL can
be generous: two hours by default.
"""

from __future__ import annotations

import http.client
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
# A snapshot with one endpoint missing is retried sooner, but not on every 30 s run.
PARTIAL_RETRY = 900
USER_AGENT = "launch-watch/0.1 (+https://github.com/)"

# How far ahead the card looks. Anything further out is usually still a
# placeholder date, and the panel would just be noise.
UPCOMING_HORIZON_DAYS = 14

# Everything a fetch can raise for a network, body or decoding problem. A bad
# or truncated response must fall back to the cache, not crash the panel.
FETCH_ERRORS = (
    urllib.error.URLError,
    TimeoutError,
    OSError,
    json.JSONDecodeError,
    http.client.HTTPException,
    UnicodeDecodeError,
)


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


def _key(launch: Launch) -> str:
    return launch.id or f"{launch.net}|{launch.name}"


def _describe(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 429:
            return "Rate limited by Launch Library 2 (15 req/h)"
        return f"HTTP {exc.code} from Launch Library 2"
    return f"Request failed: {exc}"


def fetch_remote(
    recent_limit: int = 6,
    upcoming_limit: int = 30,
    timeout: float = 20.0,
    errors: list[Exception] | None = None,
) -> list[Launch]:
    """Merge past and upcoming launches, newest first.

    Deduplicated by id: LL2 leaves a launch in ``/upcoming/`` for a while after
    it flies, so the same record comes back from both endpoints. One endpoint
    failing is survivable as long as the other returns something; pass ``errors``
    to learn about it.
    """
    merged: dict[str, Launch] = {}
    errors = [] if errors is None else errors

    for url, depth in ((API_PREVIOUS, recent_limit), (API_UPCOMING, upcoming_limit)):
        try:
            batch = _fetch_endpoint(url, depth, timeout)
        except FETCH_ERRORS as exc:
            errors.append(exc)
            continue
        for launch in batch:
            merged.setdefault(_key(launch), launch)

    if not merged and errors:
        raise errors[0]
    return sorted(merged.values(), key=lambda item: item.net_epoch, reverse=True)


def write_cache(launches: list[Launch], error: str | None = None) -> None:
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "error": error,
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


def failure_path() -> Path:
    """Where the last whole-fetch failure is recorded, beside the cache."""
    return cache_path().with_name("failed_attempt.json")


def write_failure(error: str) -> None:
    """Remember a failed attempt so the panel's 30 s polling does not re-request."""
    path = failure_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"failed_at": datetime.now(timezone.utc).isoformat(), "error": error}),
            encoding="utf-8",
        )
    except OSError:
        pass


def read_failure() -> tuple[float | None, str | None]:
    """(seconds since the failed attempt, error) or (None, None) if there is none."""
    try:
        raw = json.loads(failure_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    failed_at = parse_iso(raw.get("failed_at") if isinstance(raw, dict) else None)
    if failed_at is None:
        return None, None
    age = (datetime.now(timezone.utc) - failed_at).total_seconds()
    return max(0.0, age), raw.get("error") or "Request failed"


def clear_failure() -> None:
    try:
        failure_path().unlink(missing_ok=True)
    except OSError:
        pass


def cached_error() -> str | None:
    """Why the snapshot on disk is incomplete, or None."""
    try:
        return json.loads(cache_path().read_text(encoding="utf-8")).get("error")
    except (OSError, json.JSONDecodeError):
        return None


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

    partial = cached_error()
    if partial:
        ttl = min(ttl, PARTIAL_RETRY)
    if not force and cached and age is not None and age <= ttl:
        return select(cached, limit), partial is not None, partial

    # A failed attempt is not retried for PARTIAL_RETRY, so the panel's polling
    # cannot exhaust the rate limit. Forcing a refresh still goes to the network.
    if not force:
        since_failure, failed_error = read_failure()
        if since_failure is not None and since_failure < PARTIAL_RETRY:
            if cached:
                return select(cached, limit), True, failed_error
            return [], False, failed_error

    errors: list[Exception] = []
    try:
        # Fetch deeper than we display so the cache keeps enough history to
        # keep the list filled for the whole two-hour TTL.
        fresh = fetch_remote(recent_limit=max(limit, 6), errors=errors)
    except FETCH_ERRORS as exc:
        error = _describe(exc)
        write_failure(error)
        if cached:
            return select(cached, limit), True, error
        return [], False, error

    if not fresh:
        message = "No launches returned"
        write_failure(message)
        if cached:
            return select(cached, limit), True, message
        return [], False, message

    clear_failure()

    error = _describe(errors[0]) if errors else None
    if error:
        # One endpoint failed: keep what the cache knew about its launches.
        known = {_key(item) for item in fresh}
        fresh = fresh + [item for item in cached if _key(item) not in known]
        fresh.sort(key=lambda item: item.net_epoch, reverse=True)

    write_cache(fresh, error)
    return select(fresh, limit), error is not None, error
