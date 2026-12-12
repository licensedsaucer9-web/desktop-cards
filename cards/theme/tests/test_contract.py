"""The theme card (ThemeCard.qml) only reads fields that `theme_card --json` produces."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD.parents[1] / "common"))
sys.path.insert(0, str(CARD))

import qml_contract  # noqa: E402
from theme_card import cli  # noqa: E402


class Contract(unittest.TestCase):
    def test_qml_reads_only_fields_the_json_has(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"XDG_STATE_HOME": tmp, "XDG_CONFIG_HOME": tmp}), \
                mock.patch.object(cli, "next_cycle_seconds", return_value=4680), \
                mock.patch("builtins.print") as printed:
            cli.main(["--json"])
        produced = json.loads(printed.call_args[0][0])
        missing = qml_contract.qml_reads(CARD / "ThemeCard.qml", [r"info", r"src\.value"]) \
            - qml_contract.json_keys(produced)
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
