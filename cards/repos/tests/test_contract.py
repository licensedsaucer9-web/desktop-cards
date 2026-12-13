"""The repos card and its table only read fields that `repos --json` produces; only the table takes input."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

CARD = Path(__file__).resolve().parents[1]
ROOT = CARD.parents[1]
sys.path.insert(0, str(ROOT / "common"))
sys.path.insert(0, str(CARD / "tests"))
sys.path.insert(0, str(CARD))

import qml_contract  # noqa: E402
from fixtures import node  # noqa: E402
from repos import cli, github, local  # noqa: E402

PARSED = [github.parse(node("alpha", issues=1))]


def produced(repos=PARSED, fetched=1000, error=None, now=1060):
    with mock.patch.object(github, "get_repos", return_value=(repos, fetched, error)), \
            mock.patch.object(local, "scan", return_value={}), \
            mock.patch.object(local, "agents", return_value={}), \
            mock.patch.object(cli.time, "time", return_value=now), \
            mock.patch("builtins.print") as printed:
        cli.main(["--json"])
    return json.loads(printed.call_args[0][0])


class Contract(unittest.TestCase):
    def assert_reads(self, qml, roots):
        missing = qml_contract.qml_reads(CARD / qml, roots) - qml_contract.json_keys(produced())
        self.assertEqual(missing, set())

    def test_the_card(self):
        self.assert_reads("ReposCard.qml", [r"info", r"card\.info", r"src\.value"])

    def test_the_table(self):
        self.assert_reads("ReposPanel.qml", [r"modelData", r"panel\.info"])


class Payload(unittest.TestCase):
    def test_counts_and_rows(self):
        out = produced()
        self.assertEqual(out["counts"], {"synced": 0, "working": 0, "stale": 1})
        self.assertEqual((out["total"], len(out["rows"]), out["stale"], out["error"]), (1, 1, False, ""))

    def test_an_old_reading_says_how_old(self):
        out = produced(error="offline", now=1000 + 3 * 3600)
        self.assertEqual((out["stale"], out["age"]), (True, "3 h old"))

    def test_nothing_to_show(self):
        out = produced(repos=None, fetched=None, error="offline")
        self.assertEqual((out["error"], out["rows"], out["updated"]), ("offline", [], ""))


class Surfaces(unittest.TestCase):
    def test_both_stacks_are_click_through_and_follow_peek_and_hide(self):
        shell = (ROOT / "shell.qml").read_text(encoding="utf-8")
        for line in ("mask: Region {}", "keyboardFocus: WlrKeyboardFocus.None",
                     "layer: Theme.peeking ? WlrLayer.Overlay : WlrLayer.Bottom", "visible: !Theme.hidden"):
            self.assertEqual(shell.count(line), 2, line)

    def test_the_table_takes_the_keyboard_only_while_open_and_closes_on_escape(self):
        panel = (CARD / "ReposPanel.qml").read_text(encoding="utf-8")
        self.assertIn("keyboardFocus: panel.open ? WlrKeyboardFocus.Exclusive", panel)
        self.assertIn("Keys.onEscapePressed: panel.close()", panel)


if __name__ == "__main__":
    unittest.main()
