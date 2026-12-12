"""The options: defaults, what survives a round trip, and what the panel is told."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD))

from weather import config, source  # noqa: E402


class Options(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        env = {
            "XDG_CONFIG_HOME": str(Path(self.home.name) / "config"),
            "XDG_CACHE_HOME": str(Path(self.home.name) / "cache"),
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_defaults_are_yr_and_trondheim_sentrum(self):
        self.assertEqual(config.load(), {"service": "met", "place": "trondheim"})
        entry = config.service("met")
        self.assertEqual(entry["label"], "yr.no (MET Norway)")
        place = config.curated_place("trondheim")
        self.assertEqual(place["name"], "Trondheim")
        self.assertEqual(place["timezone"], "Europe/Oslo")

    def test_a_saved_choice_survives_a_reload(self):
        config.save({"service": "open-meteo", "place": "oslo"})
        self.assertEqual(config.load(), {"service": "open-meteo", "place": "oslo"})

    def test_an_unknown_service_falls_back_to_yr(self):
        config.config_path().parent.mkdir(parents=True, exist_ok=True)
        config.config_path().write_text(json.dumps({"service": "nope", "place": "oslo"}), encoding="utf-8")
        self.assertEqual(config.load()["service"], "met")

    def test_a_corrupt_file_is_ignored(self):
        config.config_path().parent.mkdir(parents=True, exist_ok=True)
        config.config_path().write_text("}{", encoding="utf-8")
        self.assertEqual(config.load(), config.DEFAULT)

    def test_places_match_by_key_or_name(self):
        for reference in ("oslo", "Oslo", "  OSLO  "):
            self.assertEqual(config.curated_place(reference)["key"], "oslo")

    def test_the_panel_payload_names_the_selection_and_the_choices(self):
        options = source.options_payload()
        self.assertEqual(options["service"]["key"], "met")
        self.assertEqual(options["place"]["name"], "Trondheim")
        self.assertEqual([entry["key"] for entry in options["services"]], ["met", "open-meteo"])
        self.assertIn("trondheim", [place["key"] for place in options["places"]])
        self.assertEqual(options["defaults"], {"service": "met", "place": "trondheim"})


if __name__ == "__main__":
    unittest.main()
