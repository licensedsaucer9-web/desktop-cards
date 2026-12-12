"""CLI entry point: `python3 -m weather --json` for the card, options for the panel."""

from __future__ import annotations

import argparse
import json

from weather import config
from weather.render import render
from weather.source import DEFAULT_TTL, get_weather, options_payload


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="weather",
        description="Current weather and a short outlook for the desktop card.",
    )
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON and exit.")
    parser.add_argument("--offline", action="store_true", help="Use only the cached reading (no network).")
    parser.add_argument("--force", action="store_true", help="Bypass the cache and refetch now.")
    parser.add_argument("--place", default=None, help="Place to read for, instead of the saved one.")
    parser.add_argument("--service", choices=[entry["key"] for entry in config.SERVICES], default=None,
                        help="Service to read from, instead of the saved one.")
    parser.add_argument("--days", type=int, default=5, help="Days in the strip (default: 5).")
    parser.add_argument("--interval", type=int, default=DEFAULT_TTL,
                        help=f"Cache TTL in seconds (default: {DEFAULT_TTL}).")
    parser.add_argument("--options", action="store_true", help="Print the choices and the selection as JSON.")
    parser.add_argument("--set-service", choices=[entry["key"] for entry in config.SERVICES], default=None,
                        help="Save the service to use from now on.")
    parser.add_argument("--set-place", default=None, help="Save the place to use from now on.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    if args.set_service or args.set_place or args.options:
        if args.set_service or args.set_place:
            config.save(
                {
                    key: value
                    for key, value in (("service", args.set_service), ("place", args.set_place))
                    if value
                }
            )
        print(json.dumps(options_payload(), indent=2))
        return 0

    payload, stale, error = get_weather(
        args.place,
        days=args.days,
        ttl=max(60, args.interval),
        force=args.force,
        offline=args.offline,
        service=args.service,
    )

    if args.json:
        out = dict(payload or {"place": args.place or config.load()["place"]})
        out["stale"] = stale
        out["error"] = error
        print(json.dumps(out, indent=2))
        return 0

    if payload is None:
        print(error or "no data")
        return 1
    print(render(payload, stale=stale or bool(payload.get("stale"))))
    return 0
