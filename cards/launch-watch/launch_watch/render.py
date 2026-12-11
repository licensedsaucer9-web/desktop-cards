"""ANSI / TUI rendering: one condensed line per launch."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone

from launch_watch.models import Launch, format_countdown, format_elapsed
from launch_watch.source import updated_label

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
CYAN = "\x1b[36m"
WHITE = "\x1b[37m"

DATE_WIDTH = 10
CLOCK_WIDTH = 5
OUTCOME_WIDTH = 9

OUTCOME_COLORS = {
    "launched": GREEN,
    "delayed": YELLOW,
    "cancelled": RED,
    "scheduled": DIM,
}


def outcome_color(kind: str) -> str:
    return OUTCOME_COLORS.get(kind, DIM)


def _label(item: Launch) -> str:
    """'Falcon 9 · NROL-53' — vehicle identifies the operator, so it is not named."""
    return " · ".join(part for part in (item.short_rocket, item.mission) if part)


def _interval_label(interval: int) -> str:
    if interval >= 3600 and interval % 3600 == 0:
        return f"{interval // 3600}h"
    return f"{interval}s"


def _line(item: Launch, now: datetime, width: int) -> str:
    flag = item.flag or "  "
    date = item.oslo_date_label().ljust(DATE_WIDTH)
    clock = item.oslo_clock().rjust(CLOCK_WIDTH)

    head = f" {flag}  {date} {clock}  "
    # Reserve one column so the outcome never butts against a full-width label.
    room = max(8, width - len(head) - OUTCOME_WIDTH - 1)
    label = _label(item)
    if len(label) > room:
        label = label[: room - 1] + "…"

    kind = item.outcome(now)
    colour = outcome_color(kind)
    # Past rows name their outcome, future rows count down to T-0, and a launch
    # whose T-0 has just gone by keeps counting up on the day it was due. All
    # are left-aligned in the same column, so the T- prefix and the first letter
    # of "launched" start at one shared x rather than two ragged edges.
    if kind == "scheduled":
        text = format_countdown(item.countdown_seconds(now))
    elif kind == "today":
        # A date-only record has no clock to count from, so it just says today.
        text = format_elapsed(item.elapsed_seconds(now)) if item.exact else "today"
    else:
        text = kind
    text = text.ljust(OUTCOME_WIDTH)
    return (
        f"{head}{WHITE}{label.ljust(room)}{RESET} "
        f"{colour}{text}{RESET}"
    )


def render_dashboard(
    launches: list[Launch],
    *,
    hud: bool = False,
    live: bool = False,
    interval: int = 7200,
    refreshing: bool = False,
    stale: bool = False,
    error: str | None = None,
    updated: str | None = None,
    now: datetime | None = None,
) -> str:
    now = now or datetime.now(timezone.utc)
    cols = shutil.get_terminal_size((80, 24)).columns
    width = min(cols - 1, 52 if hud else 68)

    lines: list[str] = []

    if live and hud:
        lines.append(f"{DIM}[r] refresh  [h] full  [q] quit{RESET}")
    elif live:
        lines.append(
            f"{DIM}[r] refresh now  [h] hud mode  [q] quit  · "
            f"auto {_interval_label(interval)}{RESET}"
        )

    if error:
        lines.append(f" {RED}✗ {error}{RESET}")
    # Not an elif: a failed fetch that still falls back to cached rows is both
    # an error and a stale snapshot, and hiding one of those misleads.
    if stale:
        lines.append(f" {YELLOW}stale snapshot{RESET}")

    if not launches:
        lines.append(f" {DIM}No launches yet{RESET}")
        return "\n".join(lines)

    for item in launches:
        lines.append(_line(item, now, width))

    stamp = updated if updated is not None else updated_label()
    lines.append(f" {DIM}{'updated ' + stamp if stamp else 'loading…'}{RESET}")

    return "\n".join(lines)
