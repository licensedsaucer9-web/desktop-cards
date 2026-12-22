"""Turn the readings into the card's rows. The QML only draws them; every threshold is decided here."""
from __future__ import annotations

import argparse
import json

from . import config, sensors

UNKNOWN = "—"


def _percent(part: float | None, whole: float | None) -> float | None:
    return None if part is None or not whole else 100 * part / whole


def _gib(kib: float) -> str:
    return f"{kib / 1024 ** 2:.1f}"


def _row(key: str, label: str, reading: float | None, value: str, level: str, note: str = "") -> dict:
    """One line of the card. `percent` fills the bar: temperatures use a 0-100 °C scale, None leaves it empty."""
    percent = None if reading is None else round(min(100, max(0, reading)), 1)
    return {"key": key, "label": label, "percent": percent, "value": value, "level": level, "note": note}


def _temp_row(key: str, label: str, temp: float | None, limits: dict, note: str = "") -> dict:
    value = UNKNOWN if temp is None else f"{temp:.0f} °C"
    return _row(key, label, temp, value, config.level(temp, limits[key]), note)


def _gpu_rows(gpu: dict | None, limits: dict) -> list[dict]:
    if gpu is None:
        return []
    if "error" in gpu:  # the same three rows, so the cards around this one do not move
        return [_row("gpu_temp", "GPU", None, UNKNOWN, "critical", "⚠ " + gpu["error"]),
                _row("gpu_power", "GPU power", None, UNKNOWN, "ok"),
                _row("vram", "VRAM", None, UNKNOWN, "ok")]

    fan = "" if gpu["fan"] is None else f"fan {gpu['fan']:.0f}%"

    power, cap = gpu["power"], gpu["power_limit"]
    power_pct = _percent(power, cap)
    power_text = UNKNOWN if power is None else f"{power:.0f} W" if cap is None else f"{power:.0f} / {cap:.0f} W"

    used, total = gpu["vram_used"], gpu["vram_total"]  # MiB
    vram_pct = _percent(used, total)
    vram_text = UNKNOWN if vram_pct is None else f"{_gib(used * 1024)} / {_gib(total * 1024)} GiB"

    return [_temp_row("gpu_temp", "GPU", gpu["temp"], limits, fan),
            _row("gpu_power", "GPU power", power_pct, power_text, config.level(power_pct, limits["gpu_power"])),
            _row("vram", "VRAM", vram_pct, vram_text, config.level(vram_pct, limits["vram"]))]


def _memory_rows(memory: dict, limits: dict) -> list[dict]:
    total, available = memory["total"], memory["available"]
    if not total or available is None:
        ram = _row("ram", "RAM", None, UNKNOWN, "ok")
    else:
        percent = _percent(total - available, total)
        level = config.level(percent, limits["ram"])
        free = f"{_gib(available)} GiB free"
        ram = _row("ram", "RAM", percent, f"{_gib(total - available)} / {_gib(total)} GiB", level,
                   free if level == "ok" else f"⚠ low: {free}")

    swap_total, swap_free = memory["swap_total"], memory["swap_free"]
    if swap_total is None or swap_free is None:
        swap = _row("swap", "Swap", None, UNKNOWN, "ok")
    elif swap_total == 0:
        swap = _row("swap", "Swap", None, "off", "ok")
    else:
        used = swap_total - swap_free
        percent = _percent(used, swap_total)
        swap = _row("swap", "Swap", percent, f"{_gib(used)} / {_gib(swap_total)} GiB",
                    config.level(percent, limits["swap"]))
    return [ram, swap]


def get_health() -> dict:
    limits, config_error = config.load()
    rows = _gpu_rows(sensors.read_gpu(), limits)
    rows.append(_temp_row("cpu_temp", "CPU", sensors.read_cpu_temp(), limits))
    rows.append(_temp_row("nvme_temp", "NVMe", sensors.read_nvme_temp(), limits))
    rows += _memory_rows(sensors.read_memory(), limits)
    return {"rows": rows, "config_error": config_error}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show temperatures, GPU fan and power, VRAM, RAM and swap.")
    parser.add_argument("--json", action="store_true", help="Output JSON for desktop-cards.")
    args = parser.parse_args(argv)
    health = get_health()
    if args.json:
        print(json.dumps(health))
        return 0
    for row in health["rows"]:
        level = "" if row["level"] == "ok" else f"[{row['level']}]"
        print(f"{row['label']:<10} {row['value']:<18} {row['note']} {level}".rstrip())
    if health["config_error"]:
        print(health["config_error"])
    return 0
