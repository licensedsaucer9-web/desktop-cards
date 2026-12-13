"""Data models and formatting helpers for AI provider usage."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class QuotaWindow:
    """A single rate-limit or plan quota window."""

    label: str
    used_pct: float
    remaining_pct: float
    resets_at: str | None = None
    window_label: str | None = None
    note: str | None = None
    expired: bool = False  # reset since the reading was taken: the percentages are the old period's

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProviderUsage:
    """Normalized usage snapshot for one AI provider."""

    provider: str
    display_name: str
    plan: str | None = None
    windows: list[QuotaWindow] = field(default_factory=list)
    source: str = "unknown"
    fetched_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    stale: bool = False
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    as_of: str = ""  # set on output when the reading is old enough to need saying

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["windows"] = [w.to_dict() for w in self.windows]
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProviderUsage:
        windows = [QuotaWindow(**w) for w in data.get("windows", [])]
        return cls(
            provider=data["provider"],
            display_name=data.get("display_name", data["provider"]),
            plan=data.get("plan"),
            windows=windows,
            source=data.get("source", "cache"),
            fetched_at=data.get("fetched_at", ""),
            stale=data.get("stale", False),
            error=data.get("error"),
            extra=data.get("extra", {}),
        )


def parse_iso_or_epoch(value: str | int | float | None) -> datetime | None:
    """Parse an ISO-8601 timestamp or Unix epoch seconds into a UTC datetime."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None
    s = str(value).strip()
    if not s:
        return None
    if s.isdigit():
        return parse_iso_or_epoch(int(s))
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def format_reset(resets_at: str | None, now: datetime | None = None) -> tuple[str, str]:
    """Return (countdown_str, local_clock_str) for a reset timestamp."""
    dt = parse_iso_or_epoch(resets_at)
    if dt is None:
        return ("—", "")
    ref = now or datetime.now(timezone.utc)
    secs = int((dt - ref).total_seconds())
    local_dt = dt.astimezone()
    if local_dt.date() == ref.astimezone().date():
        clock = local_dt.strftime("%H:%M")
    else:
        clock = local_dt.strftime("%a %H:%M")

    if secs <= 0:
        return ("resetting", clock)
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return (f"{days}d {hours}h", clock)
    if hours > 0:
        return (f"{hours}h {mins}m", clock)
    return (f"{mins}m", clock)


def format_window_duration(seconds: int | float | None) -> str:
    """Format a window duration in seconds into a compact label like 5h, 7d, 30d."""
    if not seconds:
        return "quota"
    secs = int(seconds)
    if secs % 86400 == 0:
        return f"{secs // 86400}d"
    if secs >= 86400:
        return f"{round(secs / 86400)}d"
    if secs >= 3600:
        return f"{round(secs / 3600)}h"
    return f"{max(1, round(secs / 60))}m"


def clamp_pct(value: float) -> float:
    return max(0.0, min(100.0, round(float(value), 1)))
