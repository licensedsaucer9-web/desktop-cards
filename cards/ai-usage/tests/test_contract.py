"""The AI usage card (AiUsageCard.qml) only reads fields that `ai-usage --json` produces."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD.parents[1] / "common"))

import qml_contract  # noqa: E402
from ai_usage import cli  # noqa: E402
from ai_usage.models import ProviderUsage, QuotaWindow  # noqa: E402


def sample_provider():
    return ProviderUsage(
        provider="x", display_name="X", plan="pro", stale=True, error="e",
        windows=[QuotaWindow(label="5h", used_pct=10.0, remaining_pct=90.0, resets_at="2026-12-07T00:00:00Z")],
        # every extra a provider can set that the card shows
        extra={"prepaid_usd": 1.0, "freebucks": 105, "freebucks_wallet": 5},
    )


class Contract(unittest.TestCase):
    def test_qml_reads_only_fields_the_json_has(self):
        with mock.patch.object(cli, "fetch_all", return_value=[sample_provider()]), \
                mock.patch("builtins.print") as printed:
            cli.main(["--json"])
        produced = json.loads(printed.call_args[0][0])
        self.assertIn("providers", produced)
        missing = qml_contract.qml_reads(CARD / "AiUsageCard.qml", [r"modelData", r"src\.value"]) \
            - qml_contract.json_keys(produced)
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
