"""The system health card (SystemHealthCard.qml) only reads fields that `system_health --json` produces."""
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
from system_health import cli, sensors  # noqa: E402


class Contract(unittest.TestCase):
    def test_qml_reads_only_fields_the_json_has(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}), \
                mock.patch.object(sensors, "read_gpu", return_value=None), \
                mock.patch.object(sensors, "read_cpu_temp", return_value=50), \
                mock.patch.object(sensors, "read_nvme_temp", return_value=None), \
                mock.patch.object(sensors, "read_memory", return_value=dict.fromkeys(
                    ("total", "available", "swap_total", "swap_free"))), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--json"]), 0)
        produced = json.loads(printed.call_args[0][0])
        reads = qml_contract.qml_reads(CARD / "SystemHealthCard.qml", [r"line\.row", r"row", r"src\.value"])
        self.assertLessEqual({"rows", "label", "percent", "value", "level", "note"}, reads)
        self.assertEqual(reads - qml_contract.json_keys(produced), set())


if __name__ == "__main__":
    unittest.main()
