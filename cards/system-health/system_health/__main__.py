"""Entry point for `python3 -m system_health`."""
import sys

from .cli import main

raise SystemExit(main(sys.argv[1:]))
