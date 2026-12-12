"""The weather card (WeatherCard.qml) only reads fields that `weather --json` produces."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD.parents[1] / "common"))
sys.path.insert(0, str(CARD / "tests"))
sys.path.insert(0, str(CARD))

import qml_contract  # noqa: E402
from weather import cli  # noqa: E402
from test_weather import payload  # noqa: E402


class Contract(unittest.TestCase):
    def test_qml_reads_only_fields_the_json_has(self):
        with mock.patch.object(cli, "get_weather", return_value=(payload(), False, None)), \
                mock.patch("builtins.print") as printed:
            cli.main(["--json"])
        produced = json.loads(printed.call_args[0][0])
        roots = [r"modelData", r"info", r"header", r"current", r"today", r"src\.value"]
        missing = qml_contract.qml_reads(CARD / "WeatherCard.qml", roots) \
            - qml_contract.json_keys(produced)
        self.assertEqual(missing, set())

    def test_the_panel_reads_only_fields_the_producer_prints(self):
        with mock.patch("builtins.print") as printed:
            cli.main(["--options"])
        options = json.loads(printed.call_args[0][0])

        hit = {"id": 1, "name": "Ulaanbaatar", "region": "Ulaanbaatar, Mongolia",
               "latitude": 47.9, "longitude": 106.9, "timezone": "Asia/Ulaanbaatar"}
        with mock.patch.object(cli.openmeteo, "search_places", return_value=[hit]), \
                mock.patch("builtins.print") as printed:
            cli.main(["--search-place", "Ulan Bator"])
        search = json.loads(printed.call_args[0][0])

        roots = [r"panel\.options", r"modelData"]
        missing = qml_contract.qml_reads(CARD / "OptionsPanel.qml", roots) \
            - (qml_contract.json_keys(options) | qml_contract.json_keys(search))
        self.assertEqual(missing, set())


class Interaction(unittest.TestCase):
    """Only the options panel may take input; the stack itself stays click-through and keyboard-less."""

    def test_the_stack_is_never_interactive(self):
        shell = (CARD.parents[1] / "shell.qml").read_text(encoding="utf-8")
        self.assertIn("mask: Region {}", shell)
        self.assertIn("keyboardFocus: WlrKeyboardFocus.None", shell)

    def test_the_panel_takes_the_keyboard_only_while_open(self):
        panel = (CARD / "OptionsPanel.qml").read_text(encoding="utf-8")
        self.assertIn("keyboardFocus: panel.open ? WlrKeyboardFocus.Exclusive", panel)

    def test_every_shell_interpolation_is_quoted(self):
        panel = (CARD / "OptionsPanel.qml").read_text(encoding="utf-8")
        self.assertIn('setter.pending = flag + " " + panel.quote(String(key))', panel)
        self.assertNotIn('flag + " \'" + key', panel)
        self.assertIn('panel.base + "--search-place " + panel.quote(finder.query)', panel)


if __name__ == "__main__":
    unittest.main()
