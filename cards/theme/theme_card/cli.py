"""Read the active Omarchy theme name and resolve its creator."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse


def format_theme_name(slug: str) -> str:
    """Match `omarchy-theme-current`: title-case hyphen-separated words."""
    if not slug:
        return "Unknown"
    return re.sub(r"(^|-)([a-z])", lambda m: m.group(1) + m.group(2).upper(), slug).replace("-", " ")


def parse_creator_from_remote(url: str) -> str:
    """Extract the repository owner from an HTTPS or SSH git remote URL."""
    url = url.strip()
    if not url:
        return ""
    if "://" in url:
        path = urlparse(url).path.strip("/")
    elif ":" in url:
        path = url.split(":", 1)[1].strip("/")
    else:
        return ""
    parts = [p for p in path.split("/") if p]
    return parts[0] if len(parts) >= 2 else ""


def git_remote_origin(theme_dir: Path) -> str:
    """Return origin remote URL for a git-cloned theme directory, or empty string."""
    try:
        res = subprocess.run(
            ["git", "-C", str(theme_dir), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


TIMER_UNIT = "omarchy-theme-rotate.timer"


def timer_next_epoch(unit: str = TIMER_UNIT) -> float | None:
    """Epoch seconds of the rotation timer's next elapse, or None when it is not scheduled."""
    try:
        res = subprocess.run(
            ["systemctl", "--user", "list-timers", unit, "--no-pager", "-o", "json"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode != 0:
            return None
        entries = json.loads(res.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("unit") != unit:
            continue
        nxt = entry.get("next")
        if isinstance(nxt, (int, float)) and nxt > 0:
            return nxt / 1_000_000  # systemd prints microseconds since the epoch
    return None


def next_cycle_seconds(*, next_epoch=timer_next_epoch, now=time.time) -> int | None:
    """Seconds until the next scheduled rotation, or None when no timer is due."""
    nxt = next_epoch()
    if nxt is None:
        return None
    return max(0, round(nxt - now()))


def format_duration(seconds: int | None) -> str:
    """Compact hour-scale duration for the card: 4680 -> '1h 18m'."""
    if seconds is None:
        return ""
    if seconds < 60:
        return "<1m"
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def resolve_creator(
    slug: str,
    *,
    user_themes_dir: Path | None = None,
    stock_themes_dir: Path | None = None,
    remote_lookup=git_remote_origin,
) -> str:
    """Resolve the theme creator from its user git clone, local dir, or stock dir."""
    if not slug:
        return ""
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    user_dir = (user_themes_dir or (config_home / "omarchy" / "themes")) / slug
    stock_dir = (stock_themes_dir or Path("/usr/share/omarchy/themes")) / slug

    if user_dir.exists():
        if (user_dir / ".git").exists():
            creator = parse_creator_from_remote(remote_lookup(user_dir))
            return creator or "Local"
        return "Local"
    if stock_dir.exists():
        return "Omarchy"
    return ""


def get_theme_info(
    *,
    state_home: Path | None = None,
    user_themes_dir: Path | None = None,
    stock_themes_dir: Path | None = None,
    remote_lookup=git_remote_origin,
    cycle_seconds_lookup=None,
) -> dict[str, str]:
    """Return slug, display name, creator and time to the next rotation for the active theme."""
    base_state = state_home or Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    theme_name_path = base_state / "omarchy" / "current" / "theme.name"
    try:
        slug = theme_name_path.read_text(encoding="utf-8").strip()
    except OSError:
        slug = ""
    seconds = (cycle_seconds_lookup or next_cycle_seconds)()
    return {
        "slug": slug,
        "name": format_theme_name(slug),
        "creator": resolve_creator(
            slug,
            user_themes_dir=user_themes_dir,
            stock_themes_dir=stock_themes_dir,
            remote_lookup=remote_lookup,
        ),
        "next_cycle": format_duration(seconds),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show current Omarchy theme name and creator.")
    parser.add_argument("--json", action="store_true", help="Output JSON for desktop-cards.")
    args = parser.parse_args(argv)
    info = get_theme_info()
    if args.json:
        print(json.dumps(info))
    else:
        creator = f" by {info['creator']}" if info["creator"] else ""
        cycle = f" · next in {info['next_cycle']}" if info["next_cycle"] else ""
        print(f"{info['name']}{creator}{cycle}")
    return 0
