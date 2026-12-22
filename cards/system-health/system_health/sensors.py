"""Reads the sensors: `nvidia-smi` for the graphics card, sysfs and /proc for everything else.

A reading that is not available is None; nothing here raises.
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

HWMON = Path("/sys/class/hwmon")
THERMAL = Path("/sys/class/thermal")
MEMINFO = Path("/proc/meminfo")
PROC = Path("/proc")

GPU_FIELDS = {  # our name: nvidia-smi's
    "temp": "temperature.gpu",
    "fan": "fan.speed",
    "power": "power.draw",
    "power_limit": "power.limit",
    "vram_used": "memory.used",
    "vram_total": "memory.total",
}
GPU_TIMEOUT = 3  # seconds; it normally answers in well under 0.1

NOT_RESPONDING = "not responding"
DRIVER_MISMATCH = "driver mismatch"  # the driver was updated under a running system: a restart fixes it
SMI_FAILED = "nvidia-smi failed"


def _number(text: str) -> float | None:
    """'40.16' -> 40.16; '[N/A]', '[Not Supported]', '[GPU is lost]' -> None."""
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _stuck_file() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "desktop-cards-nvidia-smi.pid"


def _still_stuck() -> bool:
    """Whether the nvidia-smi that timed out last time is still there, in spite of having been killed."""
    try:
        pid = int(_stuck_file().read_text())
        return (PROC / str(pid) / "comm").read_text().strip() == "nvidia-smi"
    except (OSError, ValueError):
        return False


def read_gpu(timeout: float = GPU_TIMEOUT) -> dict | None:
    """The first NVIDIA card's readings, {"error": why} when it cannot be read, None without `nvidia-smi`.

    When a card drops off the bus, nvidia-smi can hang in the kernel where not even SIGKILL ends it. So it is never
    waited for after the timeout (subprocess.run would), and no new one is started while the old one lingers.
    """
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return None
    if _still_stuck():
        return {"error": NOT_RESPONDING}
    command = [smi, "--query-gpu=" + ",".join(GPU_FIELDS.values()), "--format=csv,noheader,nounits"]
    try:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, errors="replace")
    except OSError:
        return {"error": SMI_FAILED}
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.stdout.close()
        try:
            _stuck_file().write_text(str(process.pid))
        except OSError:
            pass
        return {"error": NOT_RESPONDING}
    return parse_gpu(output, process.returncode)


def parse_gpu(output: str, returncode: int = 0) -> dict:
    """nvidia-smi's first CSV line as numbers, or {"error": why}."""
    lines = output.strip().splitlines()
    cells = [cell.strip() for cell in lines[0].split(",")] if lines else []
    if returncode == 0 and len(cells) == len(GPU_FIELDS):
        readings = dict(zip(GPU_FIELDS, map(_number, cells)))
        if any(value is not None for value in readings.values()):
            return readings
    text = output.lower()
    if "version mismatch" in text:
        return {"error": DRIVER_MISMATCH}
    if any(sign in text for sign in ("device handle", "no devices were found", "is lost")):
        return {"error": NOT_RESPONDING}
    return {"error": SMI_FAILED}


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _millidegrees(path: Path) -> float | None:
    value = _number(_read(path))
    return None if value is None else value / 1000


def _hwmon_temps(chips: tuple[str, ...], labels: tuple[str, ...]) -> list[float]:
    """Temperatures of every chip with one of these names (hwmon numbers change between boots, names do not)."""
    temps = []
    for chip in sorted(HWMON.glob("hwmon*")):
        if _read(chip / "name") not in chips:
            continue
        for label in chip.glob("temp*_label"):
            if _read(label) in labels:
                temps.append(_millidegrees(label.with_name(label.name.replace("_label", "_input"))))
    return [temp for temp in temps if temp is not None]


def read_cpu_temp() -> float | None:
    """The processor package: Intel's coretemp or AMD's k10temp, else the kernel's package thermal zone."""
    temps = _hwmon_temps(("coretemp", "k10temp"), ("Package id 0", "Tctl"))
    if not temps:
        zones = [_millidegrees(zone / "temp") for zone in THERMAL.glob("thermal_zone*")
                 if _read(zone / "type") == "x86_pkg_temp"]
        temps = [temp for temp in zones if temp is not None]
    return max(temps, default=None)


def read_nvme_temp() -> float | None:
    """The hottest NVMe drive."""
    return max(_hwmon_temps(("nvme",), ("Composite",)), default=None)


def read_memory() -> dict[str, int | None]:
    """RAM and swap in KiB. `available` counts the caches the kernel can give back; MemFree would not."""
    values = {}
    for line in _read(MEMINFO).splitlines():
        name, _, rest = line.partition(":")
        amount = rest.split()
        if amount and amount[0].isdigit():
            values[name] = int(amount[0])
    return {"total": values.get("MemTotal"), "available": values.get("MemAvailable"),
            "swap_total": values.get("SwapTotal"), "swap_free": values.get("SwapFree")}
