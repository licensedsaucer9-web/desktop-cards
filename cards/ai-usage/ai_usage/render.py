"""ANSI / TUI rendering for standard and compact HUD modes."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone

from ai_usage.cache import age_seconds
from ai_usage.models import ProviderUsage, QuotaWindow, format_reset

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
BLUE = "\x1b[34m"
CYAN = "\x1b[36m"
WHITE = "\x1b[37m"


def _color_for_remaining(rem_pct: float) -> str:
    if rem_pct <= 15.0:
        return RED
    if rem_pct <= 35.0:
        return YELLOW
    return GREEN


def _bar(rem_pct: float, width: int = 16) -> str:
    filled = round((max(0.0, min(100.0, rem_pct)) / 100.0) * width)
    empty = max(0, width - filled)
    color = _color_for_remaining(rem_pct)
    return f"{color}{'█' * filled}{DIM}{'░' * empty}{RESET}"


def _format_age(secs: float | None) -> str:
    if secs is None:
        return ""
    s = int(secs)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    return f"{s // 3600}h"


def _format_extra(item: ProviderUsage) -> str:
    parts: list[str] = []
    prepaid = item.extra.get("prepaid_usd")
    if prepaid is not None:
        parts.append(f"${float(prepaid):.2f} prepaid")
    freebucks = item.extra.get("freebucks")
    if freebucks is not None:
        wallet = item.extra.get("freebucks_wallet")
        parts.append(f"{freebucks} freebucks" + (f" (+ {wallet})" if wallet else ""))
    bal = item.extra.get("credits_balance")
    if bal is not None:
        parts.append(f"credits: {bal}")
    return " · ".join(parts)


def _format_window_line(
    win: QuotaWindow,
    bar_width: int,
    label_width: int,
    now: datetime,
) -> str:
    if win.expired:
        label = win.label[:label_width].ljust(label_width)
        return f"  {WHITE}{label}{RESET} {DIM}{'░' * bar_width}     —  reset since last reading{RESET}"
    countdown, clock = format_reset(win.resets_at, now=now)
    color = _color_for_remaining(win.remaining_pct)
    pct_str = f"{win.remaining_pct:5.1f}%".rstrip("0").rstrip(".")
    if "." not in pct_str:
        pct_str = f"{int(round(win.remaining_pct)):3d}%"
    else:
        pct_str = f"{win.remaining_pct:5.1f}%"

    reset_part = f"↻ {countdown}"
    if clock:
        reset_part += f" {DIM}({clock}){RESET}"

    label = win.label[:label_width].ljust(label_width)
    return (
        f"  {WHITE}{label}{RESET} "
        f"{_bar(win.remaining_pct, bar_width)} "
        f"{color}{BOLD}{pct_str:>5}{RESET} {DIM}left{RESET}  "
        f"{CYAN}{reset_part}{RESET}"
    )


def render_dashboard(
    items: list[ProviderUsage],
    *,
    hud: bool = False,
    live: bool = False,
    interval: int = 60,
    refreshing: bool = False,
) -> str:
    now = datetime.now(timezone.utc)
    local_now = now.astimezone().strftime("%H:%M:%S")
    cols = shutil.get_terminal_size((80, 24)).columns

    lines: list[str] = []
    if hud:
        bar_width = 10 if cols < 58 else 14
        label_width = 12 if cols < 58 else 15
        status = f" {YELLOW}sync…{RESET}" if refreshing else ""
        lines.append(f"{BOLD}{CYAN}AI USAGE{RESET}  {DIM}{local_now}{RESET}{status}")
        lines.append(f"{DIM}{'─' * min(cols - 1, 52)}{RESET}")
    else:
        bar_width = 14 if cols < 72 else 18
        label_width = 15
        status = f"  {YELLOW}refreshing…{RESET}" if refreshing else ""
        lines.append(
            f"{BOLD}{CYAN}AI Plan Usage{RESET}  {DIM}updated {local_now}{RESET}{status}"
        )
        lines.append(f"{DIM}{'─' * min(cols - 1, 68)}{RESET}")

    for idx, item in enumerate(items):
        plan_badge = f" {DIM}({item.plan}){RESET}" if item.plan else ""
        extra_str = _format_extra(item)
        extra_badge = f"  {DIM}· {extra_str}{RESET}" if extra_str else ""

        age = age_seconds(item, now=now)
        stale_badge = ""
        if item.stale:
            stale_badge = f"  {YELLOW}[stale {_format_age(age)}]{RESET}"
        elif item.as_of:
            stale_badge = f"  {YELLOW}[{item.as_of}]{RESET}"
        elif age is not None and age > 90 and not hud:
            stale_badge = f"  {DIM}[cached {_format_age(age)}]{RESET}"

        lines.append(
            f"{BOLD}{BLUE}{item.display_name}{RESET}{plan_badge}{extra_badge}{stale_badge}"
        )

        if item.error and not item.windows:
            lines.append(f"  {RED}✗ {item.error}{RESET}")
        elif not item.windows:
            lines.append(f"  {DIM}No quota windows reported{RESET}")
        else:
            for win in item.windows:
                lines.append(_format_window_line(win, bar_width, label_width, now))

        if not hud and idx < len(items) - 1:
            lines.append("")

    if live:
        lines.append("")
        if hud:
            lines.append(f"{DIM}[r] refresh  [h] full  [q] quit{RESET}")
        else:
            lines.append(
                f"{DIM}[r] refresh now  [h] hud mode  [q] quit  · auto {interval}s{RESET}"
            )

    return "\n".join(lines)
