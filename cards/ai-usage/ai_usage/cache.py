"""Disk cache for provider usage snapshots."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ai_usage.models import ProviderUsage, parse_iso_or_epoch


def cache_path() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "ai-usage" / "cache.json"


def load_cache() -> dict[str, ProviderUsage]:
    path = cache_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, ProviderUsage] = {}
    for key, val in raw.items():
        if isinstance(val, dict):
            try:
                out[key] = ProviderUsage.from_dict(val)
            except (KeyError, TypeError):
                continue
    return out


def save_cache(entries: dict[str, ProviderUsage]) -> None:
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {k: v.to_dict() for k, v in entries.items()}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def _failures_path() -> Path:
    return cache_path().with_name("failures.json")


def load_failures() -> dict[str, dict[str, Any]]:
    """Providers whose last fetch failed: {name: {"at": iso time, "result": what it returned}}."""
    try:
        raw = json.loads(_failures_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def save_failures(failures: dict[str, dict[str, Any]]) -> None:
    path = _failures_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("failures.tmp")
        tmp.write_text(json.dumps(failures, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def age_seconds(entry: ProviderUsage, now: datetime | None = None) -> float | None:
    dt = parse_iso_or_epoch(entry.fetched_at)
    if dt is None:
        return None
    ref = now or datetime.now(timezone.utc)
    return max(0.0, (ref - dt).total_seconds())
