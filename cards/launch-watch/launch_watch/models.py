"""Launch data model and Oslo-time formatting helpers."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

OSLO_TZ_NAME = "Europe/Oslo"

# T-0 precisions that mean "this clock time is real". Anything coarser gets a
# date-only label, because a Long March with net_precision=DAY is not a 16:50
# launch no matter what the timestamp field says.
EXACT_PRECISIONS = {"SEC", "MIN"}

# LL2 statuses that mean the vehicle actually left the pad. There is no
# "cancelled" status in the feed, so outcomes are derived rather than read.
FLOWN_STATUSES = {"success", "failure", "partial failure", "in flight"}


def oslo_tz() -> ZoneInfo | timezone:
    """Europe/Oslo, falling back to UTC if the tz database is unavailable."""
    try:
        return ZoneInfo(OSLO_TZ_NAME)
    except (KeyError, OSError):
        return timezone.utc


def flag_emoji(code: str | None) -> str:
    """Turn an ISO 3166-1 alpha-2 code into its regional-indicator flag."""
    if not code or len(code) != 2 or not code.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(ch) - ord("A")) for ch in code.upper())


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_offset(seconds: float, sign: str) -> str:
    """Two units at most, so the string stays inside OUTCOME_WIDTH."""
    secs = int(seconds)
    if secs <= 0:
        return f"{sign}0"
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return f"{sign}{days}d {hours:02d}h"
    if hours > 0:
        return f"{sign}{hours}h {mins:02d}m"
    if mins > 0:
        return f"{sign}{mins}m"
    return f"{sign}{secs}s"


def format_countdown(seconds: float) -> str:
    """'T-3d 04h' / 'T-2h 15m' / 'T-8m' / 'T-42s' / 'T-0' for an upcoming T-0.

    Two units at most, so the string stays inside OUTCOME_WIDTH. The 14-day
    horizon caps this at 'T-14d 00h', which is exactly nine characters.
    """
    return _format_offset(seconds, "T-")


def format_elapsed(seconds: float) -> str:
    """'T+2h 15m' for a T-0 that has just passed and is still today's schedule.

    Same shape as format_countdown, so past and future rows share one right-hand
    column; a whole day of slip still caps at 'T+23h 59m' (nine characters).
    """
    return _format_offset(seconds, "T+")


@dataclass
class Launch:
    """One upcoming launch, already normalised for display."""

    id: str
    name: str
    provider: str = ""
    provider_abbrev: str = ""
    rocket: str = ""
    pad: str = ""
    location: str = ""
    country_code: str = ""
    net: str = ""
    net_epoch: float = 0.0
    precision: str = ""
    status_abbrev: str = ""
    status_name: str = ""
    window_start: str | None = None
    window_end: str | None = None
    webcast_live: bool = False
    url: str = ""
    provider_country: str = ""

    @property
    def exact(self) -> bool:
        return self.precision.upper() in EXACT_PRECISIONS

    @property
    def flag(self) -> str:
        """Flag for the operator's country, falling back to the pad's."""
        return flag_emoji(self.provider_country or self.country_code)

    @property
    def short_rocket(self) -> str:
        """'Falcon 9 Block 5' -> 'Falcon 9'. The vehicle implies the operator."""
        return re.sub(r"\s+Block\s+\d+$", "", self.rocket).strip()

    @property
    def mission(self) -> str:
        """Payload name without Launch Library's 'Vehicle | ' prefix."""
        if " | " in self.name:
            return self.name.split(" | ", 1)[1].strip()
        return self.name

    def net_datetime(self) -> datetime | None:
        return parse_iso(self.net)

    def oslo_datetime(self) -> datetime | None:
        dt = self.net_datetime()
        return dt.astimezone(oslo_tz()) if dt else None

    def oslo_date_label(self) -> str:
        """'Mon 7 Dec' (no leading zero on the day, matching hyprland bar style)."""
        dt = self.oslo_datetime()
        if dt is None:
            return "—"
        return f"{dt.strftime('%a')} {dt.day} {dt.strftime('%b')}"

    def oslo_clock(self) -> str:
        """'16:50', or '—' when T-0 is only known to the day."""
        dt = self.oslo_datetime()
        if dt is None or not self.exact:
            return "—"
        return dt.strftime("%H:%M")

    def oslo_label(self) -> str:
        """One-line Oslo timestamp: 'Mon 7 Dec 16:50' or 'Mon 7 Dec'."""
        clock = self.oslo_clock()
        if clock == "—":
            return self.oslo_date_label()
        return f"{self.oslo_date_label()} {clock}"

    def countdown_seconds(self, now: datetime | None = None) -> float:
        ref = now or datetime.now(timezone.utc)
        if not self.net_epoch:
            return 0.0
        return self.net_epoch - ref.timestamp()

    def elapsed_seconds(self, now: datetime | None = None) -> float:
        ref = now or datetime.now(timezone.utc)
        if not self.net_epoch:
            return 0.0
        return ref.timestamp() - self.net_epoch

    def _same_oslo_day(self, ref: datetime) -> bool:
        dt = self.oslo_datetime()
        return dt is not None and dt.date() == ref.astimezone(oslo_tz()).date()

    def outcome(self, now: datetime | None = None) -> str:
        """'launched', 'cancelled', 'delayed', 'today' or 'scheduled'.

        Derived, because Launch Library has no outcome field: a flown status
        means launched, a status naming a delay means delayed, and anything
        still ahead is merely scheduled.

        A T-0 that has just passed stays 'today' until the Oslo date rolls
        over: a window that has only just opened has not slipped yet, and a
        date-only record (no clock time) has no moment to call late. Both are
        what the card showed before, but 'delayed' claimed more than the feed
        knew.
        """
        abbrev = self.status_abbrev.strip().lower()
        name = self.status_name.strip().lower()
        if "cancel" in abbrev or "cancel" in name:
            return "cancelled"
        if abbrev in FLOWN_STATUSES or name in FLOWN_STATUSES:
            return "launched"
        if "delay" in abbrev or "delay" in name:
            return "delayed"
        ref = now or datetime.now(timezone.utc)
        if self.net_epoch and self.net_epoch <= ref.timestamp():
            return "today" if self._same_oslo_day(ref) else "delayed"
        return "scheduled"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["exact"] = self.exact
        d["flag"] = self.flag
        d["short_rocket"] = self.short_rocket
        d["mission"] = self.mission
        d["oslo_date"] = self.oslo_date_label()
        d["oslo_clock"] = self.oslo_clock()
        d["oslo_label"] = self.oslo_label()
        d["outcome"] = self.outcome()
        d["countdown"] = format_countdown(self.countdown_seconds())
        d["elapsed"] = format_elapsed(self.elapsed_seconds())
        return d
