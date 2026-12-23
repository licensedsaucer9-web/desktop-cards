"""Provider registry and parallel fetcher with cache fallback."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable

from ai_usage.cache import age_seconds, load_cache, load_failures, save_cache, save_failures
from ai_usage.models import ProviderUsage, parse_iso_or_epoch
from ai_usage.providers import agy, claude, codex, freebuff, grok

FetchFn = Callable[[bool], ProviderUsage]

PROVIDERS: dict[str, tuple[FetchFn, int]] = {
    "claude": (claude.fetch, 30),
    "codex": (codex.fetch, 30),
    "grok": (grok.fetch, 60),
    "agy": (agy.fetch, agy.MIN_REFRESH_SECONDS),
    "freebuff": (freebuff.fetch, 60),
}


OLD_READING_SECONDS = 15 * 60
FAILURE_BACKOFF_SECONDS = 300  # the card asks every minute; a failing API or CLI is asked this often


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _recent_failure(entry: object) -> ProviderUsage | None:
    """The result of a failed fetch that is still too recent to repeat."""
    try:
        at = parse_iso_or_epoch(entry["at"])
        if at is None or not 0 <= (_now() - at).total_seconds() < FAILURE_BACKOFF_SECONDS:
            return None
        return ProviderUsage.from_dict(entry["result"])
    except (KeyError, TypeError):
        return None


def _with_fallback(res: ProviderUsage, good: ProviderUsage | None) -> ProviderUsage:
    """After a failed fetch, prefer the last good snapshot (marked stale) if there is nothing newer."""
    if good is None or good.error:
        return res
    if res.error:
        why = res.error
    elif res.stale:  # a provider's own local fallback: keep it only if it is the newer of the two
        ours, theirs = parse_iso_or_epoch(res.fetched_at), parse_iso_or_epoch(good.fetched_at)
        if theirs is None or (ours is not None and ours >= theirs):
            return res
        why = str(res.extra.get("api_fallback_reason") or "fetch failed")
    else:
        return res
    fallback = ProviderUsage.from_dict(good.to_dict())
    fallback.stale = True
    fallback.extra["last_error"] = why
    return fallback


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


def _newer(prev: ProviderUsage | None, res: ProviderUsage) -> bool:
    if prev is None or prev.error:
        return False
    before, after = age_seconds(prev), age_seconds(res)
    return before is not None and after is not None and before < after


def fetch_all(
    selected: list[str] | None = None,
    force: bool = False,
    offline: bool = False,
) -> list[ProviderUsage]:
    names = selected or list(PROVIDERS.keys())
    names = [n for n in names if n in PROVIDERS]
    cached = load_cache()
    failures = {} if offline else load_failures()  # offline "failures" say nothing about the providers
    results: dict[str, ProviderUsage] = {}
    to_fetch: list[str] = []

    for name in names:
        _, min_ttl = PROVIDERS[name]
        prev = cached.get(name)
        failed = None if force else _recent_failure(failures.get(name))
        if failed is not None:
            results[name] = _with_fallback(failed, prev)
        elif (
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
                if res.error or res.stale:
                    failures[name] = {"at": _now().isoformat(), "result": res.to_dict()}
                else:
                    failures.pop(name, None)
                prev = cached.get(name)
                if offline and not res.error and _newer(prev, res):
                    res = prev  # the newest session log can be older than the last API answer
                results[name] = _with_fallback(res, prev)
        if not offline:
            save_failures(failures)

    merged = dict(cached)
    for name, res in results.items():
        if not res.error and not res.stale:  # a stale fallback is a copy of what is already saved
            merged[name] = res
    save_cache(merged)

    out = [results[n] for n in names if n in results]
    for item in out:  # after saving: these depend on the time of reading, not on the reading
        annotate_age(item)
    return out
