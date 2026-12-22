"""The warning thresholds: the defaults, overridden per value by ~/.config/desktop-cards/system-health.json."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

# A reading above `warn` turns yellow, above `critical` red; null (None) switches that step off.
# Temperatures are in °C, the rest in percent of the total (gpu_power: of the power limit).
DEFAULTS: dict[str, dict[str, float | None]] = {
    "gpu_temp": {"warn": 80, "critical": 90},
    "gpu_power": {"warn": 95, "critical": None},  # a busy card runs at its limit by design, so never red
    "vram": {"warn": 90, "critical": 97},
    "cpu_temp": {"warn": 85, "critical": 95},
    "nvme_temp": {"warn": 70, "critical": 80},
    "ram": {"warn": 85, "critical": 95},
    "swap": {"warn": 50, "critical": 80},
}


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "desktop-cards" / "system-health.json"


def _is_limit(value) -> bool:
    if value is None:
        return True
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def load() -> tuple[dict[str, dict[str, float | None]], str]:
    """The thresholds, and what was wrong with the file ('' when nothing was). Bad values keep their default."""
    limits = {key: dict(steps) for key, steps in DEFAULTS.items()}
    try:
        raw = json.loads(config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return limits, ""
    except (OSError, ValueError):
        return limits, "system-health.json could not be read; using the defaults"
    if not isinstance(raw, dict):
        return limits, "system-health.json does not contain an object; using the defaults"
    bad = []
    for key, steps in raw.items():
        if key not in limits or not isinstance(steps, dict):
            bad.append(key)
            continue
        for step, value in steps.items():
            if step in limits[key] and _is_limit(value):
                limits[key][step] = value
            else:
                bad.append(f"{key}.{step}")
    return limits, f"system-health.json: ignored {', '.join(bad)}" if bad else ""


def level(value: float | None, steps: dict[str, float | None]) -> str:
    """'ok', 'warn' or 'critical' for a reading; an unknown reading is 'ok' (there is nothing to warn about)."""
    if value is None:
        return "ok"
    if steps["critical"] is not None and value > steps["critical"]:
        return "critical"
    if steps["warn"] is not None and value > steps["warn"]:
        return "warn"
    return "ok"
