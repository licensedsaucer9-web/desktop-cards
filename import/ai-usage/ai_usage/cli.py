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

from ai_usage.providers import PROVIDERS, fetch_all
from ai_usage.render import render_dashboard


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ai-usage",
        description="Show remaining plan usage and reset times across AI providers.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Print usage once and exit instead of running the live TUI.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON and exit.",
    )
    parser.add_argument(
        "--hud",
        action="store_true",
        help="Use compact borderless HUD layout (ideal for Omarchy underlay).",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=60,
        help="Auto-refresh interval in seconds for live TUI (default: 60).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass provider cache TTLs (including agy) on initial fetch.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use only local files and cached snapshots (no network or agy CLI).",
    )
    parser.add_argument(
        "--providers",
        type=str,
        default="",
        help=f"Comma-separated providers ({','.join(PROVIDERS.keys())}).",
    )
    return parser.parse_args(argv)


def _selected_providers(raw: str) -> list[str] | None:
    if not raw.strip():
        return None
    parts = [p.strip().lower() for p in raw.split(",") if p.strip()]
    unknown = [p for p in parts if p not in PROVIDERS]
    if unknown:
        print(
            f"Unknown provider(s): {', '.join(unknown)}. Available: {', '.join(PROVIDERS)}",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return parts


def _run_live(
    selected: list[str] | None,
    *,
    hud: bool,
    interval: int,
    force: bool,
    offline: bool,
) -> int:
    fd = sys.stdin.fileno()
    old_attrs = termios.tcgetattr(fd) if sys.stdin.isatty() else None
    next_refresh = 0.0
    force_next = force
    items = []

    try:
        if old_attrs is not None:
            tty.setcbreak(fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()

        while True:
            now_mono = time.monotonic()
            if now_mono >= next_refresh:
                if items:
                    sys.stdout.write("\x1b[H\x1b[J")
                    sys.stdout.write(
                        render_dashboard(
                            items,
                            hud=hud,
                            live=True,
                            interval=interval,
                            refreshing=True,
                        )
                    )
                    sys.stdout.flush()
                items = fetch_all(selected, force=force_next, offline=offline)
                force_next = False
                next_refresh = time.monotonic() + max(5, interval)

            sys.stdout.write("\x1b[H\x1b[J")
            sys.stdout.write(
                render_dashboard(
                    items,
                    hud=hud,
                    live=True,
                    interval=interval,
                    refreshing=False,
                )
            )
            sys.stdout.flush()

            # Wait up to 1s so countdowns tick smoothly and keys respond immediately.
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
    selected = _selected_providers(args.providers)

    if args.json:
        items = fetch_all(selected, force=args.force, offline=args.offline)
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "providers": [item.to_dict() for item in items],
        }
        print(json.dumps(payload, indent=2))
        return 0

    if args.once or not sys.stdout.isatty():
        items = fetch_all(selected, force=args.force, offline=args.offline)
        print(render_dashboard(items, hud=args.hud, live=False, interval=args.interval))
        return 0

    return _run_live(
        selected,
        hud=args.hud,
        interval=args.interval,
        force=args.force,
        offline=args.offline,
    )
