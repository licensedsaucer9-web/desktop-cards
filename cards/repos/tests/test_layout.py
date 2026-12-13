"""The two stacks must sit side by side: computed from shell.qml's margins and Theme.qml's measurements."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCREEN_W, SCREEN_H = 1920, 1080


def theme_ints():
    qml = (ROOT / "common" / "Theme.qml").read_text()
    return {name: int(value) for name, value in re.findall(r"readonly property int (\w+): (\d+)", qml)}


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


class Stacks(unittest.TestCase):
    def setUp(self):
        self.theme = theme_ints()
        qml = re.sub(r"//.*", "", (ROOT / "shell.qml").read_text())
        self.windows = braced(qml, "PanelWindow")
        self.assertEqual(len(self.windows), 2, "one surface per stack")

    def value(self, expression):
        """An int from a sum such as `Theme.margin + Theme.width`; anything else fails the test."""
        total = 0
        for term in expression.split("+"):
            name = re.fullmatch(r"\s*Theme\.(\w+)\s*", term)
            self.assertIsNotNone(name, "not a sum of Theme values: " + expression)
            total += self.theme[name.group(1)]
        return total

    def rect(self, window):
        """(left, right, bottom) on the screen. The surface ignores exclusive zones, so margins count from the edge."""
        anchors = braced(window, "anchors")[0]
        self.assertEqual(sorted(re.findall(r"(\w+): true", anchors)), ["bottom", "right"])
        self.assertIn("exclusionMode: ExclusionMode.Ignore", window)
        margins = dict(re.findall(r"(\w+): (.+)", braced(window, "margins")[0]))
        self.assertEqual(sorted(margins), ["bottom", "right"])
        width = self.value(re.search(r"implicitWidth: (.+)", window).group(1))
        right = SCREEN_W - self.value(margins["right"])
        return right - width, right, SCREEN_H - self.value(margins["bottom"])

    def test_first_stack_stays_in_the_corner(self):
        margin, width = self.theme["margin"], self.theme["width"]
        self.assertEqual(self.rect(self.windows[0]),
                         (SCREEN_W - margin - width, SCREEN_W - margin, SCREEN_H - margin))

    def test_second_stack_is_left_of_the_first_and_bottom_aligned(self):
        first, second = (self.rect(window) for window in self.windows)
        self.assertEqual(second[1] + self.theme["gap"], first[0])
        self.assertEqual(second[1] - second[0], first[1] - first[0])
        self.assertEqual(second[2], first[2])

    def test_stacks_space_their_cards_alike_and_grow_upwards(self):
        for window in self.windows:
            layout = braced(window, "ColumnLayout")[0]
            self.assertIn("spacing: Theme.gap", layout)
            self.assertIn("anchors.bottom: parent.bottom", layout)


if __name__ == "__main__":
    unittest.main()
