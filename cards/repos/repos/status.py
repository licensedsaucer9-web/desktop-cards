"""One row per repository. Precedence: working (blue) over stale (orange) over synced (green); a working row
still lists what would have made it stale."""

from __future__ import annotations

from datetime import datetime

RECENT = 2 * 3600  # uncommitted changes touched within this long mean somebody is working on them


def when(epoch: float, now: float) -> str:
    if not epoch:
        return "—"
    then, today = datetime.fromtimestamp(epoch), datetime.fromtimestamp(now)
    days = (today.date() - then.date()).days
    if days == 0:
        return f"today {then:%H:%M}"
    if days == 1:
        return f"yesterday {then:%H:%M}"
    label = f"{then.day} {then:%b}"
    return label if then.year == today.year else f"{label} {then.year}"


def _epoch(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def row(repo: dict, info: dict | None, running: list[str], now: float) -> dict:
    """`info` is the local checkout (with its `sync` state), None when there is none."""
    working, stale = [], []
    if running:
        working.append(", ".join(sorted(set(running))) + " running")
    if info:
        if info["failed"]:
            stale.append("local git check failed")
        if info["dirty_mtime"] is not None:
            recent = now - info["dirty_mtime"] < RECENT
            (working if recent else stale).append("uncommitted changes")
        if info["sync"]:
            relation = {"ahead": "ahead of", "behind": "behind", "diverged": "diverged from"}[info["sync"]]
            stale.append(f"{relation} origin/{repo['default']}")
    prs = repo["prs"]
    if prs:
        numbers = ", ".join(f"#{pr['number']}" for pr in prs)
        stale.append(f"{'PR' if len(prs) == 1 else 'PRs'} {numbers} open")
    if repo["issues"]:
        stale.append(f"{repo['issues']} issue{'' if repo['issues'] == 1 else 's'}")

    branches = set(repo["branches"]) | set(info["branches"] if info else ())
    extra = sorted(branches - {repo["default"]} - {pr["head"] for pr in prs})
    if extra and repo["default"]:
        label = f"{'branch' if len(extra) == 1 else 'branches'} {', '.join(extra)}"
        stale.append(f"archived with {label}" if repo["archived"] else label)

    state = "working" if working else "stale" if stale else "synced"
    notes = working + stale + ([] if info else ["no local checkout"])
    last = int(max(_epoch(repo["pushed_at"]), info["last_commit"] if info else 0))
    return {
        "name": repo["name"],
        "visibility": "private" if repo["private"] else "public",
        "last_event_at": last,
        "last_event": when(last, now),
        "status": state,
        "notes": ", ".join(notes),
    }


def rows(repos: list[dict], checkouts: dict, running: dict, now: float) -> list[dict]:
    out = [row(r, checkouts.get(r["name"]), running.get(r["name"], []), now) for r in repos]
    return sorted(out, key=lambda r: (-r["last_event_at"], r["name"]))


def counts(table: list[dict]) -> dict:
    return {state: sum(r["status"] == state for r in table) for state in ("synced", "working", "stale")}
