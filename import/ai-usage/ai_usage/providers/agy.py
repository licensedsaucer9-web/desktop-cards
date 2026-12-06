"""Antigravity (agy) usage provider via `agy -p /usage --output-format json`."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ai_usage.models import ProviderUsage, QuotaWindow, clamp_pct

MIN_REFRESH_SECONDS = 300  # Avoid spamming `agy -p /usage` on short TUI ticks


def _find_agy() -> str | None:
    found = shutil.which("agy")
    if found:
        return found
    for candidate in (
        Path.home() / ".local" / "share" / "mise" / "installs" / "antigravity-cli" / "latest" / "agy",
        Path.home() / ".local" / "bin" / "agy",
    ):
        if candidate.exists():
            return str(candidate)
    return None


def fetch(offline: bool = False) -> ProviderUsage:
    if offline:
        return ProviderUsage(
            provider="agy",
            display_name="AGY",
            source="offline",
            error="Offline mode (skipped agy -p /usage)",
        )

    binary = _find_agy()
    if not binary:
        return ProviderUsage(
            provider="agy",
            display_name="AGY",
            source="agy-cli",
            error="`agy` binary not found in PATH",
        )

    try:
        proc = subprocess.run(
            [binary, "-p", "/usage", "--output-format", "json"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return ProviderUsage(
            provider="agy",
            display_name="AGY",
            source="agy-cli",
            error=f"agy /usage failed: {exc}",
        )

    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = msg[-1] if msg else f"exit code {proc.returncode}"
        return ProviderUsage(
            provider="agy",
            display_name="AGY",
            source="agy-cli",
            error=f"agy error: {detail[:120]}",
        )

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return ProviderUsage(
            provider="agy",
            display_name="AGY",
            source="agy-cli",
            error=f"Invalid JSON from agy: {exc}",
        )

    groups = ((payload.get("command") or {}).get("data") or {}).get("groups") or []
    windows: list[QuotaWindow] = []
    for group in groups:
        gname = group.get("name") or "Models"
        for bucket in group.get("buckets") or []:
            frac = bucket.get("remaining_fraction")
            if frac is None:
                continue
            rem = clamp_pct(float(frac) * 100.0)
            used = clamp_pct(100.0 - rem)
            win_type = bucket.get("window") or "weekly"
            short_group = gname.replace(" Models", "").strip()
            windows.append(
                QuotaWindow(
                    label=f"{short_group} ({win_type})",
                    used_pct=used,
                    remaining_pct=rem,
                    resets_at=bucket.get("reset_time"),
                    window_label=win_type,
                )
            )

    if not windows:
        return ProviderUsage(
            provider="agy",
            display_name="AGY",
            source="agy-cli",
            error="No quota buckets returned by agy /usage",
        )

    return ProviderUsage(
        provider="agy",
        display_name="AGY",
        windows=windows,
        source="agy-cli",
    )
