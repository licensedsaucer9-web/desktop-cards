"""Entry point for `python3 -m theme_card`."""
import sys

from .cli import main

raise SystemExit(main(sys.argv[1:]))
