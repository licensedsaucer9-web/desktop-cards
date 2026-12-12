"""CLI entry point: `python3 -m weather --json` for the card, plain text otherwise."""

from __future__ import annotations

import argparse
import json

from weather.render import render
from weather.source import DEFAULT_TTL, get_weather


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="weather",
        description="Current weather and a short outlook for the desktop card.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON and exit (for Quickshell).",
    )
    parser.add_argument(
        "--offline", action="store_true", help="Use only the cached reading (no network)."
    )
    parser.add_argument(
        "--force", action="store_true", help="Bypass the cache and refetch now."
    )
    parser.add_argument(
        "--place", default="Oslo", help="Place to look up (default: Oslo)."
    )
    parser.add_argument(
        "--days", type=int, default=5, help="Days in the strip (default: 5)."
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_TTL,
        help=f"Cache TTL in seconds (default: {DEFAULT_TTL}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload, stale, error = get_weather(
        args.place,
        days=args.days,
        ttl=max(60, args.interval),
        force=args.force,
        offline=args.offline,
    )

    if args.json:
        out = dict(payload or {"place": args.place})
        out["stale"] = stale
        out["error"] = error
        print(json.dumps(out, indent=2))
        return 0

    if payload is None:
        print(error or "no data")
        return 1
    print(render(payload, stale=stale or bool(payload.get("stale"))))
    return 0
