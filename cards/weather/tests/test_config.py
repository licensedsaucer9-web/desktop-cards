"""The options: defaults, what survives a round trip, Automatic, and unreadable files."""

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

    def write_config(self, content: str | bytes) -> None:
        path = config.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")

    def test_defaults_are_yr_and_trondheim_with_a_manual_place(self):
        loaded = config.load()
        self.assertEqual((loaded["service"], loaded["place"]), ("met", "trondheim"))
        self.assertEqual(loaded["manual"], "trondheim")
        self.assertEqual(loaded["places"], {})
        self.assertEqual(config.load_error(), "")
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
        self.write_config(json.dumps({"service": "nope", "place": "oslo"}))
        self.assertEqual(config.load()["service"], "met")

    def test_a_corrupt_file_falls_back_and_says_why(self):
        self.write_config("}{")
        self.assertEqual(config.load(), {**config.DEFAULT, "places": {}})
        self.assertIn("JSON", config.load_error())

    def test_a_non_utf8_file_does_not_raise(self):
        self.write_config(b'{"place": "osl\xff"}')     # invalid UTF-8, as a hand edit can be
        loaded = config.load()
        self.assertEqual(loaded["place"], config.DEFAULT["place"])
        self.assertIn("UTF-8", config.load_error())

    def test_a_failed_save_is_reported_not_swallowed(self):
        blocker = config.config_path().parent
        blocker.parent.mkdir(parents=True, exist_ok=True)
        blocker.write_text("not a directory", encoding="utf-8")   # mkdir of it must fail
        with self.assertRaises(config.ConfigError):
            config.save({"service": "open-meteo"})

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
        self.assertEqual(config.load()["manual"], key)
        self.assertEqual(config.resolve_place(key)["latitude"], 47.90771)
        self.assertIn(key, [place["key"] for place in config.all_places()])

    def test_picking_the_second_place_of_a_name_again_does_not_duplicate_it(self):
        france = {"name": "Paris", "region": "France", "latitude": 48.85, "longitude": 2.35}
        texas = {"name": "Paris", "region": "Texas, United States", "latitude": 33.66, "longitude": -95.56}
        config.remember_place(france)
        first = config.remember_place(texas)
        self.assertEqual(config.remember_place(texas), first)
        self.assertEqual(sorted(config.saved_places()), ["paris", "paris-2"])

    def test_the_same_spot_with_new_wording_reuses_its_key(self):
        first = {"name": "Lorenskog", "region": "Viken, Norway", "latitude": 59.93, "longitude": 10.95}
        second = {"name": "Lorenskog", "region": "Akershus, Norway", "latitude": 59.9301, "longitude": 10.9502}
        key = config.remember_place(first)
        self.assertEqual(config.remember_place(second), key)
        self.assertEqual(config.remember_place(second), key)          # still no -2, -3, -4
        self.assertEqual(sorted(config.saved_places()), ["lorenskog"])
        self.assertEqual(config.saved_places()[key]["region"], "Akershus, Norway")

    def test_automatic_keeps_the_manual_place_for_the_way_back(self):
        config.select_place("oslo")
        config.select_place(config.AUTO)
        loaded = config.load()
        self.assertEqual(loaded["place"], config.AUTO)
        self.assertEqual(loaded["manual"], "oslo")
        config.select_place("bergen")
        loaded = config.load()
        self.assertEqual((loaded["place"], loaded["manual"]), ("bergen", "bergen"))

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
        self.write_config(json.dumps({"place": "broken", "places": {"broken": {"name": "Broken"}}}))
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
        self.assertFalse(options["auto"]["selected"])
        self.assertEqual(options["auto"]["key"], config.AUTO)
        self.assertEqual(options["error"], "")

    def test_the_panel_shows_automatic_as_selected(self):
        config.select_place(config.AUTO)
        options = source.options_payload()
        self.assertTrue(options["auto"]["selected"])
        self.assertEqual(options["place"]["key"], config.AUTO)
        self.assertEqual(options["manual"], "trondheim")

    def test_saving_never_replaces_a_file_that_could_not_be_read(self):
        broken = '{"places": {"rome": {"name": "Rome", "latitude": 41.9, "longitude": 12.5}},}'
        self.write_config(broken)
        with self.assertRaises(config.ConfigError):
            config.save({"service": "met"})
        self.assertEqual(config.config_path().read_text(), broken)

    def test_an_exact_key_beats_the_first_word_of_another_place(self):
        spot = {"region": "", "timezone": "UTC"}
        self.write_config(json.dumps({"places": {
            "santiago-de-compostela": {"name": "Santiago de Compostela", "latitude": 42.9, "longitude": -8.5, **spot},
            "santiago": {"name": "Santiago", "latitude": -33.5, "longitude": -70.6, **spot}}}))
        self.assertEqual(config.curated_place("santiago")["latitude"], -33.5)
        self.assertEqual(config.curated_place("Santiago de Compostela")["latitude"], 42.9)


if __name__ == "__main__":
    unittest.main()
