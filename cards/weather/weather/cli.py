"""CLI entry point: `python3 -m weather --json` for the card, options for the panel."""

from __future__ import annotations

import argparse
import json
import urllib.error

from weather import config, net, openmeteo
from weather.render import render
from weather.source import get_weather, options_payload

NETWORK_TROUBLE = (net.Failed, LookupError, urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError, AttributeError)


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
    parser.add_argument("--interval", type=int, default=None,
                        help="Override the cache TTL in seconds (default: per service and place).")
    parser.add_argument("--options", action="store_true", help="Print the choices and the selection as JSON.")
    parser.add_argument("--set-service", choices=[entry["key"] for entry in config.SERVICES], default=None,
                        help="Save the service to use from now on.")
    parser.add_argument("--set-place", default=None,
                        help="Save a built-in place, another name the geocoder knows, or 'auto'.")
    parser.add_argument("--set-place-id", default=None,
                        help="Save a place from a `--search-place` result by its id.")
    parser.add_argument("--search-place", default=None, metavar="QUERY",
                        help="Find places anywhere in the world and print them as JSON.")
    return parser.parse_args(argv)


def _search(query: str) -> int:
    try:
        results = openmeteo.search_places(query)
        out = {"query": query, "results": results, "error": None}
    except NETWORK_TROUBLE as exc:
        out = {"query": query, "results": [], "error": str(exc) or exc.__class__.__name__}
    print(json.dumps(out, indent=2))
    return 0


def _select(args: argparse.Namespace) -> int:
    """Apply a saved choice, reporting trouble instead of writing a broken one."""
    try:
        if args.set_place_id:
            config.remember_place(openmeteo.place_by_id(args.set_place_id))
        if args.set_place == config.AUTO:
            config.select_place(config.AUTO)
        elif args.set_place:
            known = config.curated_place(args.set_place)
            if known:
                config.select_place(known["key"])
            else:
                hits = openmeteo.search_places(args.set_place, count=1)
                if not hits:
                    raise LookupError(f"unknown place: {args.set_place}")
                config.remember_place(hits[0])
        if args.set_service:
            config.save({"service": args.set_service})
    except config.ConfigError as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 1
    except NETWORK_TROUBLE as exc:
        print(json.dumps({"error": str(exc) or exc.__class__.__name__}, indent=2))
        return 1
    print(json.dumps(options_payload(), indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    if args.search_place:
        return _search(args.search_place)

    if args.set_service or args.set_place or args.set_place_id or args.options:
        if args.set_service or args.set_place or args.set_place_id:
            return _select(args)
        print(json.dumps(options_payload(), indent=2))
        return 0

    header: dict = {}
    payload, stale, error = get_weather(
        args.place,
        days=args.days,
        ttl=None if args.interval is None else max(60, args.interval),
        force=args.force,
        offline=args.offline,
        service=args.service,
        header=header,
    )

    if args.json:
        out = dict(payload or {"place": args.place or config.load()["place"], **header})
        out["stale"] = stale
        out["error"] = error
        print(json.dumps(out, indent=2))
        return 0

    if payload is None:
        print(error or "no data")
        return 1
    print(render(payload, stale=stale or bool(payload.get("stale"))))
    return 0
