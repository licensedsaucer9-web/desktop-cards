"""Shared by every card's contract test: the JSON fields a card's QML reads must exist in what its producer prints.

A card reads fields as `modelData.x`, `info.book.title`, `src.value.launches`...; this finds those names in the QML
and checks them against the keys of real producer output, so a renamed or dropped field fails a test, not the desktop.
"""
import re
from pathlib import Path

IGNORED = {"length", "toFixed"}  # JavaScript members, not JSON fields


def qml_reads(qml_path, roots):
    """Field names read below any of the `roots` (regex fragments such as r'modelData' or r'src\\.value')."""
    text = Path(qml_path).read_text(encoding="utf-8")
    found = set()
    for root in roots:
        for match in re.finditer(rf"\b{root}((?:\.[A-Za-z_][A-Za-z0-9_]*)+)", text):
            found.update(match.group(1).split(".")[1:])
    return found - IGNORED


def json_keys(value):
    """Every object key anywhere in a JSON-like value."""
    keys = set()
    if isinstance(value, dict):
        for key, item in value.items():
            keys.add(key)
            keys |= json_keys(item)
    elif isinstance(value, list):
        for item in value:
            keys |= json_keys(item)
    return keys
