"""Provider registry and parallel fetcher with cache fallback."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable

from ai_usage.cache import age_seconds, load_cache, save_cache
from ai_usage.models import ProviderUsage, parse_iso_or_epoch
from ai_usage.providers import agy, claude, codex, freebuff, grok

FetchFn = Callable[[bool], ProviderUsage]

PROVIDERS: dict[str, tuple[FetchFn, int]] = {
    "claude": (claude.fetch, 30),
    "codex": (codex.fetch, 30),
    "grok": (grok.fetch, 10),
    "agy": (agy.fetch, agy.MIN_REFRESH_SECONDS),
    "freebuff": (freebuff.fetch, 60),
}


OLD_READING_SECONDS = 15 * 60


def annotate_age(item: ProviderUsage, now: datetime | None = None) -> None:
    """Say when an old reading was taken, and mark windows that have reset since (their figures no longer apply)."""
    now = now or datetime.now(timezone.utc)
    taken = parse_iso_or_epoch(item.fetched_at)
    for win in item.windows:
        reset = parse_iso_or_epoch(win.resets_at)
        win.expired = reset is not None and reset <= now and (taken is None or taken < reset)
    item.as_of = ""
    if not item.windows:
        return
    if taken is None:
        item.as_of = "age unknown"
    elif (age := (now - taken).total_seconds()) > OLD_READING_SECONDS:
        local = taken.astimezone()
        if local.date() == now.astimezone().date():
            when = local.strftime("%H:%M")
        elif age < 6 * 86400:
            when = local.strftime("%a %H:%M")
        else:
            when = local.strftime("%-d %b")
        item.as_of = f"as of {when}"


def fetch_all(
    selected: list[str] | None = None,
    force: bool = False,
    offline: bool = False,
) -> list[ProviderUsage]:
    names = selected or list(PROVIDERS.keys())
    names = [n for n in names if n in PROVIDERS]
    cached = load_cache()
    results: dict[str, ProviderUsage] = {}
    to_fetch: list[str] = []

    for name in names:
        _, min_ttl = PROVIDERS[name]
        prev = cached.get(name)
        if (
            not force
            and prev is not None
            and not prev.error
            and (age := age_seconds(prev)) is not None
            and age < min_ttl
        ):
            results[name] = prev
        else:
            to_fetch.append(name)

    if to_fetch:
        with ThreadPoolExecutor(max_workers=len(to_fetch)) as pool:
            futures = {
                pool.submit(PROVIDERS[name][0], offline): name for name in to_fetch
            }
            for fut in as_completed(futures):
                name = futures[fut]
                try:
                    res = fut.result()
                except Exception as exc:  # noqa: BLE001
                    res = ProviderUsage(
                        provider=name,
                        display_name=name.upper(),
                        error=f"Unexpected error: {exc}",
                    )
                if res.error and name in cached and not cached[name].error:
                    fallback = ProviderUsage.from_dict(cached[name].to_dict())
                    fallback.stale = True
                    fallback.extra["last_error"] = res.error
                    results[name] = fallback
                else:
                    results[name] = res

    merged = dict(cached)
    for name, res in results.items():
        if not res.error and not res.stale:  # a stale fallback is a copy of what is already saved
            merged[name] = res
    save_cache(merged)

    out = [results[n] for n in names if n in results]
    for item in out:  # after saving: these depend on the time of reading, not on the reading
        annotate_age(item)
    return out
