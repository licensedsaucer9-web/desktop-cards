"""The one card surface in shell.qml: where it is anchored and which cards it holds."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

def braced(text, opener):
    """The body of every `opener {...}` block, matched brace by brace."""
    bodies = []
    for match in re.finditer(r"\b%s\s*\{" % re.escape(opener), text):
        depth, end = 1, match.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        bodies.append(text[match.end():end - 1])
    return bodies


class Columns(unittest.TestCase):
    """Where the cards land inside the surface is covered by common/layout/tests (qmltestrunner)."""

    def setUp(self):
        qml = re.sub(r"//.*", "", (ROOT / "shell.qml").read_text())
        windows = braced(qml, "PanelWindow")
        self.assertEqual(len(windows), 1, "one surface holds every column")
        self.window = windows[0]

    def test_surface_spans_the_free_height_in_the_bottom_right_corner(self):
        anchors = braced(self.window, "anchors")[0]
        self.assertEqual(sorted(re.findall(r"(\w+): true", anchors)), ["bottom", "right", "top"])
        margins = dict(re.findall(r"(\w+): (.+)", braced(self.window, "margins")[0]))
        self.assertEqual(margins, {side: "Theme.margin" for side in ("top", "bottom", "right")})
        self.assertIn("implicitWidth: board.usedWidth", self.window)

    def test_surface_avoids_the_bar_without_reserving_space(self):
        self.assertIn("exclusionMode: ExclusionMode.Normal", self.window)
        self.assertIn("exclusiveZone: 0", self.window)

    def test_every_card_is_in_exactly_one_group(self):
        board = braced(self.window, "CardColumns")[0]
        self.assertIn("columnWidth: Theme.width", board)
        self.assertIn("gap: Theme.gap", board)
        ids = re.findall(r"\w+Card \{ id: (\w+) \}", board)
        groups = re.search(r"groups: \[(.+)\]\n", board).group(1)
        self.assertEqual(sorted(re.findall(r"\w+", groups)), sorted(ids))
        self.assertEqual(len(ids), len(re.findall(r"\w+Card\b(?=\s*\{)", board)))
        self.assertTrue(groups.endswith("[activityCard, reposCard]"), "repos stays at the bottom of the second column")


if __name__ == "__main__":
    unittest.main()
