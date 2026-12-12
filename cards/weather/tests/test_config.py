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
        loaded = config.load()
        self.assertEqual((loaded["service"], loaded["place"], loaded["places"]), ("met", "trondheim", {}))
        entry = config.service("met")
        self.assertEqual(entry["label"], "yr.no (MET Norway)")
        place = config.curated_place("trondheim")
        self.assertEqual(place["name"], "Trondheim")
        self.assertEqual(place["timezone"], "Europe/Oslo")

    def test_a_saved_choice_survives_a_reload(self):
        config.save({"service": "open-meteo", "place": "oslo"})
        loaded = config.load()
        self.assertEqual((loaded["service"], loaded["place"]), ("open-meteo", "oslo"))

    def test_an_unknown_service_falls_back_to_yr(self):
        config.config_path().parent.mkdir(parents=True, exist_ok=True)
        config.config_path().write_text(json.dumps({"service": "nope", "place": "oslo"}), encoding="utf-8")
        self.assertEqual(config.load()["service"], "met")

    def test_a_corrupt_file_is_ignored(self):
        config.config_path().parent.mkdir(parents=True, exist_ok=True)
        config.config_path().write_text("}{", encoding="utf-8")
        self.assertEqual(config.load(), config.DEFAULT)

    def test_a_searched_place_is_stored_and_selected(self):
        key = config.remember_place(
            {
                "name": "Ulaanbaatar",
                "region": "Ulaanbaatar, Mongolia",
                "latitude": 47.90771,
                "longitude": 106.88324,
                "timezone": "Asia/Ulaanbaatar",
            }
        )
        self.assertEqual(key, "ulaanbaatar")
        self.assertEqual(config.load()["place"], key)
        self.assertEqual(config.resolve_place(key)["latitude"], 47.90771)
        self.assertIn(key, [place["key"] for place in config.all_places()])
        self.assertIn(key, [place["key"] for place in source.options_payload()["places"]])

    def test_picking_the_second_place_of_a_name_again_does_not_duplicate_it(self):
        france = {"name": "Paris", "region": "France", "latitude": 48.85, "longitude": 2.35}
        texas = {"name": "Paris", "region": "Texas, United States", "latitude": 33.66, "longitude": -95.56}
        config.remember_place(france)
        first = config.remember_place(texas)
        self.assertEqual(config.remember_place(texas), first)
        self.assertEqual(sorted(config.saved_places()), ["paris", "paris-2"])

    def test_a_searched_place_survives_without_the_geocoder(self):
        config.remember_place(
            {"name": "Tromsø", "region": "Tromsø, Norway", "latitude": 69.65, "longitude": 18.96,
             "timezone": "Europe/Oslo"}
        )
        with mock.patch("weather.openmeteo.search_places", side_effect=OSError("offline")):
            found = config.resolve_place("tromsø")   # matched by name, no network needed
        self.assertEqual(found["name"], "Tromsø")
        self.assertEqual(found["timezone"], "Europe/Oslo")

    def test_a_stored_record_without_coordinates_is_ignored(self):
        path = config.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"place": "broken", "places": {"broken": {"name": "Broken"}}}), encoding="utf-8")
        self.assertEqual(config.saved_places(), {})

    def test_places_match_by_key_or_name(self):
        for reference in ("oslo", "Oslo", "  OSLO  "):
            self.assertEqual(config.curated_place(reference)["key"], "oslo")

    def test_the_panel_payload_names_the_selection_and_the_choices(self):
        options = source.options_payload()
        self.assertEqual(options["service"]["key"], "met")
        self.assertEqual(options["place"]["name"], "Trondheim")
        self.assertEqual([entry["key"] for entry in options["services"]], ["met", "open-meteo"])
        self.assertIn("trondheim", [place["key"] for place in options["places"]])
        self.assertEqual((options["defaults"]["service"], options["defaults"]["place"]), ("met", "trondheim"))


if __name__ == "__main__":
    unittest.main()
