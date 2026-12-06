"""The launches card (LaunchWatchCard.qml) only reads fields that `launch-watch --json` produces."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD.parents[1] / "common"))
sys.path.insert(0, str(CARD / "tests"))

import qml_contract  # noqa: E402
from launch_watch import cli  # noqa: E402
from test_launch_watch import make_launch  # noqa: E402


class Contract(unittest.TestCase):
    def test_qml_reads_only_fields_the_json_has(self):
        with mock.patch.object(cli, "get_launches", return_value=([make_launch(minutes_from_now=60)], False, None)), \
                mock.patch("builtins.print") as printed:
            cli.main(["--json"])
        produced = json.loads(printed.call_args[0][0])
        missing = qml_contract.qml_reads(CARD / "LaunchWatchCard.qml", [r"modelData", r"item", r"src\.value"]) \
            - qml_contract.json_keys(produced)
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
