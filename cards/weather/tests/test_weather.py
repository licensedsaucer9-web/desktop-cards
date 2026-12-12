"""Formatting, the Open-Meteo payload, the renderer, dispatch and the cache — with no network."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.error import URLError

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD))

from weather import cli, config, models, render, source  # noqa: E402


def forecast(days: int = 5) -> dict:
    """One recorded Open-Meteo response, trimmed to the five days the card shows."""
    return {
        "latitude": 59.91273,
        "longitude": 10.74609,
        "timezone": "Europe/Oslo",
        "current": {
            "time": "2026-12-12T12:45",
            "temperature_2m": -0.5,
            "apparent_temperature": -3.6,
            "relative_humidity_2m": 79,
            "wind_speed_10m": 2.9,
            "weather_code": 2,
            "is_day": 1,
        },
        "daily": {
            "time": ["2026-12-12", "2026-12-13", "2026-12-14", "2026-12-15", "2026-12-16"][:days],
            "weather_code": [3, 71, 86, 51, 51][:days],
            "temperature_2m_max": [-0.3, -4.0, -0.2, 0.1, 4.8][:days],
            "temperature_2m_min": [-5.7, -6.5, -5.7, -3.7, -3.6][:days],
            "sunrise": [
                "2026-12-12T09:09", "2026-12-13T09:10", "2026-12-14T09:11",
                "2026-12-15T09:12", "2026-12-16T09:14",
            ][:days],
            "sunset": [
                "2026-12-12T15:11", "2026-12-13T15:11", "2026-12-14T15:11",
                "2026-12-15T15:10", "2026-12-16T15:10",
            ][:days],
        },
    }


def payload(days: int = 5) -> dict:
    data = models.build_payload(
        forecast(days), place="Oslo", region="Oslo, Norway", latitude=59.9, longitude=10.7
    )
    data.update({"service": "open-meteo", "source": "open-meteo.com", "place_key": "oslo"})
    return data


class Wording(unittest.TestCase):
    def test_known_code(self):
        self.assertEqual(models.describe(2), ("Partly", "Partly cloudy"))
        self.assertEqual(models.describe(95), ("Storm", "Thunderstorm"))

    def test_clear_night_reads_as_night(self):
        self.assertEqual(models.describe(0, is_day=False), ("Clear", "Clear night"))
        self.assertEqual(models.describe(0), ("Clear", "Clear sky"))

    def test_unknown_code_says_unknown_instead_of_guessing(self):
        self.assertEqual(models.describe(123), ("—", "Unknown"))
        self.assertEqual(models.describe(None), ("—", "Unknown"))

    def test_hhmm(self):
        self.assertEqual(models.hhmm("2026-12-12T09:09"), "09:09")
        self.assertEqual(models.hhmm("2026-12-12"), "")
        self.assertEqual(models.hhmm(None), "")

    def test_weekday_is_english_whatever_the_locale(self):
        self.assertEqual(models.weekday("2026-12-12"), "Sat")
        self.assertEqual(models.weekday("2026-12-13"), "Sun")
        self.assertEqual(models.weekday("nonsense"), "")


class Payload(unittest.TestCase):
    def test_rounds_temperatures_and_formats_times(self):
        data = payload()
        self.assertEqual(data["current"]["temperature_c"], 0)      # -0.5
        self.assertEqual(data["current"]["feels_like_c"], -4)      # -3.6
        self.assertEqual(data["current"]["wind_kmh"], 3)
        self.assertEqual(data["updated"], "12:45")
        self.assertEqual(data["today"], {"high_c": 0, "low_c": -6, "sunrise": "09:09", "sunset": "15:11"})

    def test_days_are_labelled_today_then_weekdays(self):
        data = payload()
        self.assertEqual([day["label"] for day in data["days"]], ["Today", "Sun", "Mon", "Tue", "Wed"])
        self.assertEqual(data["days"][1]["short"], "Snow")
        self.assertEqual(data["days"][0]["condition"], "Overcast")

    def test_limit_shortens_the_strip(self):
        self.assertEqual(len(payload(3)["days"]), 3)

    def test_incomplete_response_raises(self):
        with self.assertRaises(ValueError):
            models.build_payload({}, place="Oslo")
        with self.assertRaises(ValueError):
            models.build_payload({"current": {"temperature_2m": 1}}, place="Oslo")

    def test_render_mentions_the_place_and_the_reading(self):
        text = render.render(payload())
        self.assertIn("Oslo · Oslo, Norway", text)
        self.assertIn("Partly cloudy", text)
        self.assertIn("Today", text)
        self.assertNotIn("stale", text)
        self.assertIn("stale", render.render(payload(), stale=True))


class Isolated(unittest.TestCase):
    """A throwaway config and cache directory: no test touches the real desktop's choices."""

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


class Cache(Isolated):
    def test_round_trip(self):
        source.write_cache(payload())
        cached, fetched_at, age = source.read_cache()
        self.assertEqual(cached["place"], "Oslo")
        self.assertIsNotNone(fetched_at)
        self.assertLess(age, 5)

    def test_corrupt_cache_is_ignored(self):
        source.cache_path().parent.mkdir(parents=True, exist_ok=True)
        source.cache_path().write_text("{not json", encoding="utf-8")
        self.assertEqual(source.read_cache(), (None, None, None))

    def test_cache_without_days_is_ignored(self):
        source.write_cache({"place": "Oslo"})
        self.assertEqual(source.read_cache(), (None, None, None))


def fresh_stamp(seconds_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


class Dispatch(Isolated):
    def setUp(self):
        super().setUp()
        self.met = mock.MagicMock(side_effect=lambda place, days: payload())
        self.openmeteo = mock.MagicMock(side_effect=lambda place, days: payload())
        patcher = mock.patch.object(source, "PROVIDERS", {"met": self.met, "open-meteo": self.openmeteo})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_default_is_yr_at_trondheim_sentrum(self):
        data, stale, error = source.get_weather()
        self.assertFalse(stale)
        self.assertIsNone(error)
        self.met.assert_called_once()
        place = self.met.call_args[0][0]
        self.assertEqual(place["name"], "Trondheim")
        self.assertAlmostEqual(place["latitude"], 63.4305)
        self.assertEqual(data["service"], "met")
        self.assertEqual(data["source"], "met.no")

    def test_a_saved_service_and_place_are_used(self):
        config.save({"service": "open-meteo", "place": "bergen"})
        source.get_weather()
        self.openmeteo.assert_called_once()
        self.met.assert_not_called()
        self.assertEqual(self.openmeteo.call_args[0][0]["name"], "Bergen")

    def test_a_fresh_cache_is_served_without_the_network(self):
        source.write_cache(payload())
        data, stale, error = source.get_weather("Oslo", service="open-meteo")
        self.assertEqual(data["place"], "Oslo")
        self.assertFalse(stale)
        self.assertIsNone(error)
        self.openmeteo.assert_not_called()
        self.met.assert_not_called()

    def test_each_service_has_its_own_cache_entry(self):
        source.write_cache(payload())                      # open-meteo, Oslo, just now
        source.get_weather("Oslo", service="open-meteo")   # cached
        self.openmeteo.assert_not_called()
        source.get_weather("Oslo", service="met")          # different service: refetch
        self.met.assert_called_once()

    def test_force_refetches(self):
        source.write_cache(payload())
        source.get_weather("Oslo", force=True, service="open-meteo")
        self.openmeteo.assert_called_once()

    def test_offline_serves_the_cache_marked_stale(self):
        source.write_cache(payload())
        data, stale, error = source.get_weather("Oslo", offline=True)
        self.assertEqual(data["place"], "Oslo")
        self.assertTrue(stale)
        self.assertIsNone(error)

    def test_offline_without_cache_reports_it(self):
        data, stale, error = source.get_weather(offline=True)
        self.assertIsNone(data)
        self.assertFalse(stale)
        self.assertEqual(error, "offline and nothing cached")

    def test_a_failed_refresh_keeps_the_last_reading(self):
        source.write_cache(payload())
        self.met.side_effect = URLError("offline")
        data, stale, error = source.get_weather(service="met")
        self.assertEqual(data["place"], "Oslo")
        self.assertTrue(stale)
        self.assertIn("offline", error)

    def test_no_cache_and_no_network_reports_the_reason(self):
        self.met.side_effect = URLError("no route")
        data, stale, error = source.get_weather()
        self.assertIsNone(data)
        self.assertFalse(stale)
        self.assertIn("no route", error)

    def test_unknown_place_says_so(self):
        self.met.side_effect = LookupError("unknown place: Atlantis")
        data, _, error = source.get_weather("Atlantis")
        self.assertIsNone(data)
        self.assertEqual(error, "unknown place: Atlantis")


class Cli(Isolated):
    def test_json_includes_stale_and_error_even_on_failure(self):
        with mock.patch.object(cli, "get_weather", return_value=(None, False, "no data")), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--json"]), 0)
        out = json.loads(printed.call_args[0][0])
        self.assertEqual(out["place"], "trondheim")
        self.assertFalse(out["stale"])
        self.assertEqual(out["error"], "no data")

    def test_text_mode_fails_loudly_without_data(self):
        with mock.patch.object(cli, "get_weather", return_value=(None, False, "no data")), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main([]), 1)
        self.assertIn("no data", printed.call_args[0][0])

    def test_ttl_is_never_below_a_minute(self):
        with mock.patch.object(cli, "get_weather", return_value=(payload(), False, None)) as get, \
                mock.patch("builtins.print"):
            cli.main(["--json", "--interval", "5"])
        self.assertEqual(get.call_args.kwargs["ttl"], 60)

    def test_options_report_the_defaults(self):
        with mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--options"]), 0)
        options = json.loads(printed.call_args[0][0])
        self.assertEqual(options["service"]["key"], "met")
        self.assertEqual(options["service"]["label"], "yr.no (MET Norway)")
        self.assertEqual(options["place"]["key"], "trondheim")
        self.assertEqual(options["place"]["name"], "Trondheim")
        self.assertEqual([p["key"] for p in options["places"]][0], "trondheim")

    def test_set_place_saves_the_choice(self):
        with mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--set-place", "tromso"]), 0)
        self.assertEqual(config.load()["place"], "tromso")
        self.assertEqual(json.loads(printed.call_args[0][0])["place"]["key"], "tromso")

    def test_search_prints_the_hits(self):
        hits = [{"id": 2028462, "name": "Ulaanbaatar", "region": "Ulaanbaatar, Mongolia",
                 "latitude": 47.9, "longitude": 106.9, "timezone": "Asia/Ulaanbaatar"}]
        with mock.patch.object(cli.openmeteo, "search_places", return_value=hits), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--search-place", "Ulan Bator"]), 0)
        out = json.loads(printed.call_args[0][0])
        self.assertEqual(out["query"], "Ulan Bator")
        self.assertEqual(out["results"][0]["id"], 2028462)
        self.assertIsNone(out["error"])

    def test_search_reports_network_trouble_in_the_json(self):
        with mock.patch.object(cli.openmeteo, "search_places", side_effect=OSError("offline")), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--search-place", "Oslo"]), 0)
        out = json.loads(printed.call_args[0][0])
        self.assertEqual(out["results"], [])
        self.assertIn("offline", out["error"])

    def test_set_place_id_stores_the_hit_and_selects_it(self):
        hit = {"id": 2028462, "name": "Ulaanbaatar", "region": "Ulaanbaatar, Mongolia",
               "latitude": 47.9, "longitude": 106.9, "timezone": "Asia/Ulaanbaatar"}
        with mock.patch.object(cli.openmeteo, "place_by_id", return_value=hit), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--set-place-id", "2028462"]), 0)
        self.assertEqual(config.load()["place"], "ulaanbaatar")
        options = json.loads(printed.call_args[0][0])
        self.assertEqual(options["place"]["name"], "Ulaanbaatar")

    def test_set_place_can_be_any_place_name(self):
        hit = {"id": 1, "name": "Ulaanbaatar", "region": "Ulaanbaatar, Mongolia",
               "latitude": 47.9, "longitude": 106.9, "timezone": "Asia/Ulaanbaatar"}
        with mock.patch.object(cli.openmeteo, "search_places", return_value=[hit]) as search, \
                mock.patch("builtins.print"):
            self.assertEqual(cli.main(["--set-place", "Ulan Bator"]), 0)
        search.assert_called_once()
        self.assertEqual(config.load()["place"], "ulaanbaatar")

    def test_set_place_id_reports_an_unknown_id(self):
        with mock.patch.object(cli.openmeteo, "place_by_id", side_effect=LookupError("unknown place id: 1")), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--set-place-id", "1"]), 1)
        self.assertIn("unknown place id", json.loads(printed.call_args[0][0])["error"])

    def test_set_service_saves_the_choice(self):
        with mock.patch("builtins.print"):
            cli.main(["--set-service", "open-meteo"])
        self.assertEqual(config.load()["service"], "open-meteo")


if __name__ == "__main__":
    unittest.main()
