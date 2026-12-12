"""Plain-text rendering for the terminal; the card is the real UI, this is for checking data."""

from __future__ import annotations

from typing import Any


def render(payload: dict[str, Any] | None, stale: bool = False) -> str:
    if not payload:
        return "no data"
    current = payload.get("current") or {}
    today = payload.get("today") or {}
    header = payload.get("place") or ""
    if payload.get("region"):
        header = f"{header} · {payload['region']}"
    lines = [
        header,
        f"{current.get('temperature_c', 0)}°C  {current.get('condition', '')}"
        f"  (feels {current.get('feels_like_c', 0)}°C)",
        f"wind {current.get('wind_kmh', 0)} km/h · humidity {current.get('humidity', 0)}%",
        f"H {today.get('high_c', 0)}°  L {today.get('low_c', 0)}°",
    ]
    if today.get("sunrise"):
        lines[-1] += f" · {today['sunrise']}–{today.get('sunset', '')}"
    lines.append("")
    for day in payload.get("days") or []:
        lines.append(
            f"{day.get('label', ''):>5}  {day.get('high_c', 0):>4}°/{day.get('low_c', 0):>4}°"
            f"  {day.get('condition', '')}"
        )
    lines.append("")
    lines.append("updated " + (payload.get("updated") or "—") + ("  (stale)" if stale else ""))
    return "\n".join(lines)
