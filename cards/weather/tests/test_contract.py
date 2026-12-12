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
        roots = [r"modelData", r"info", r"current", r"today"]
        missing = qml_contract.qml_reads(CARD / "WeatherCard.qml", roots) \
            - qml_contract.json_keys(produced)
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
