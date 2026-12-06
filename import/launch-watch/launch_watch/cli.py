"""CLI and interactive live TUI entry point."""

from __future__ import annotations

import argparse
import json
import select
import sys
import termios
import time
import tty
from datetime import datetime, timezone

from launch_watch.render import render_dashboard
from launch_watch.source import DEFAULT_TTL, get_launches, updated_label


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="launch-watch",
        description="Show the most recent rocket launches in Europe/Oslo time.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Print the launch list once and exit.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON and exit (for Waybar, Quickshell).",
    )
    parser.add_argument(
        "--hud",
        action="store_true",
        help="Use compact borderless HUD layout (ideal for Omarchy underlay).",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_TTL,
        help=(
            "Refresh interval in seconds, also the cache TTL "
            f"(default: {DEFAULT_TTL} = two hours)."
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=3,
        help="How many recent launches to show (default: 3).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass the on-disk cache and refetch immediately.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use only the cached snapshot (no network).",
    )
    return parser.parse_args(argv)


def _run_live(
    *,
    hud: bool,
    interval: int,
    limit: int,
    force: bool,
    offline: bool,
) -> int:
    fd = sys.stdin.fileno()
    old_attrs = termios.tcgetattr(fd) if sys.stdin.isatty() else None
    next_refresh = 0.0
    force_next = force
    launches: list = []
    stale = False
    error: str | None = None

    try:
        if old_attrs is not None:
            tty.setcbreak(fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()

        while True:
            now_mono = time.monotonic()
            if now_mono >= next_refresh:
                launches, stale, error = get_launches(
                    limit=limit,
                    ttl=max(60, interval),
                    force=force_next,
                    offline=offline,
                )
                force_next = False
                next_refresh = time.monotonic() + max(30, interval)

            sys.stdout.write("\x1b[H\x1b[J")
            sys.stdout.write(
                render_dashboard(
                    launches,
                    hud=hud,
                    live=True,
                    interval=interval,
                    stale=stale,
                    error=error,
                )
            )
            sys.stdout.flush()

            # 1s tick so countdowns stay honest and keys respond immediately.
            if old_attrs is not None:
                rlist, _, _ = select.select([sys.stdin], [], [], 1.0)
                if rlist:
                    ch = sys.stdin.read(1).lower()
                    if ch in ("q", "\x03"):
                        break
                    if ch == "r":
                        next_refresh = 0.0
                        force_next = True
                    elif ch == "h":
                        hud = not hud
            else:
                time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        if old_attrs is not None:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    if args.json:
        launches, stale, error = get_launches(
            limit=args.limit,
            ttl=max(60, args.interval),
            force=args.force,
            offline=args.offline,
        )
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "timezone": "Europe/Oslo",
            "stale": stale,
            "error": error,
            "updated": updated_label(),
            "launches": [item.to_dict() for item in launches],
        }
        print(json.dumps(payload, indent=2))
        return 0

    if args.once or not sys.stdout.isatty():
        launches, stale, error = get_launches(
            limit=args.limit,
            ttl=max(60, args.interval),
            force=args.force,
            offline=args.offline,
        )
        print(
            render_dashboard(
                launches,
                hud=args.hud,
                live=False,
                interval=args.interval,
                stale=stale,
                error=error,
            )
        )
        return 0

    return _run_live(
        hud=args.hud,
        interval=args.interval,
        limit=args.limit,
        force=args.force,
        offline=args.offline,
    )
