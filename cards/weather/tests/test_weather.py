"""Formatting, the payloads, dispatch and the cache — with no network."""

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

from weather import cache, cli, config, models, net, render, source  # noqa: E402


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


def payload(days: int = 5, place: str = "Oslo") -> dict:
    data = models.build_payload(
        forecast(days), place=place, region="Oslo, Norway", latitude=59.9, longitude=10.7
    )
    data.update(
        {
            "service": "open-meteo",
            "source": "Data from Open-Meteo",
            "place_key": "oslo",
            "auto": {"active": False, "fallback": False, "reason": None},
        }
    )
    return data


LORENSKOG = {
    "name": "Lorenskog",
    "region": "Viken, Norway",
    "latitude": 59.9309,
    "longitude": 10.9537,
    "timezone": "Europe/Oslo",
}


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
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        entry = cache.read_entry(cache.key("met", "oslo", 5))
        self.assertEqual(entry["payload"]["place"], "Oslo")
        self.assertTrue(cache.fresh(entry, 600))

    def test_corrupt_cache_is_ignored(self):
        cache.cache_path().parent.mkdir(parents=True, exist_ok=True)
        cache.cache_path().write_text("{not json", encoding="utf-8")
        self.assertIsNone(cache.read_entry("met:oslo:5"))

    def test_a_cache_entry_without_days_is_not_a_reading(self):
        cache.save_entry(cache.key("met", "oslo", 5), {"place": "Oslo"})
        entry = cache.read_entry(cache.key("met", "oslo", 5))
        self.assertFalse(cache.has_payload(entry))

    def test_the_key_carries_service_place_and_days(self):
        self.assertNotEqual(cache.key("met", "oslo", 5), cache.key("met", "oslo", 2))
        self.assertNotEqual(cache.key("met", "oslo", 5), cache.key("open-meteo", "oslo", 5))
        self.assertNotEqual(cache.key("met", "oslo", 5), cache.key("met", "bergen", 5))

    def test_ttl_follows_the_provider_and_the_region(self):
        self.assertEqual(cache.ttl_for("met", 63.43, 10.39), 1800)
        self.assertEqual(cache.ttl_for("met", 47.91, 106.88), 10800)
        self.assertEqual(cache.ttl_for("open-meteo", 63.43, 10.39), 600)
        self.assertFalse(cache.is_nordic(47.91, 106.88))

    def test_a_failure_backs_off_for_the_region(self):
        nordic = cache.backoff_for(63.43, 10.39)
        elsewhere = cache.backoff_for(47.91, 106.88)
        self.assertGreaterEqual(nordic, 1800 * 0.9)
        self.assertGreaterEqual(elsewhere, 10800 * 0.9)
        self.assertGreater(elsewhere, nordic)
        self.assertGreaterEqual(cache.backoff_for(63.43, 10.39, retry_after=7200), 7200)

    def test_a_past_expiry_does_not_cut_our_ttl_short(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload(), {"expires": cache.now() - 1})
        entry = cache.read_entry(cache.key("met", "oslo", 5))
        self.assertTrue(cache.fresh(entry, 1800))

    def test_an_expires_in_the_future_keeps_the_reading(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload(), {"expires": cache.now() + 600})
        entry = cache.read_entry(cache.key("met", "oslo", 5))
        self.assertTrue(cache.fresh(entry, 1))


class Dispatch(Isolated):
    def setUp(self):
        super().setUp()
        self.met = mock.MagicMock(return_value=(payload(), {}))
        self.openmeteo = mock.MagicMock(return_value=(payload(), {}))
        patcher = mock.patch.object(
            source, "PROVIDERS", {"met": self.met, "open-meteo": self.openmeteo}
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_default_is_yr_at_trondheim(self):
        data, stale, error = source.get_weather()
        self.assertFalse(stale)
        self.assertIsNone(error)
        self.met.assert_called_once()
        place = self.met.call_args[0][0]
        self.assertEqual(place["name"], "Trondheim")
        self.assertAlmostEqual(place["latitude"], 63.4305)
        self.assertEqual(data["service"], "met")
        self.assertEqual(data["source"], "Data from MET Norway")
        self.assertFalse(data["auto"]["active"])
        self.assertRegex(data["updated"], r"^\d\d:\d\d$")

    def test_a_saved_service_and_place_are_used(self):
        config.save({"service": "open-meteo", "place": "bergen"})
        source.get_weather()
        self.openmeteo.assert_called_once()
        self.met.assert_not_called()
        self.assertEqual(self.openmeteo.call_args[0][0]["name"], "Bergen")

    def test_a_fresh_cache_is_served_without_the_network(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        data, stale, error = source.get_weather("Oslo")
        self.assertEqual(data["place"], "Oslo")
        self.assertFalse(stale)
        self.assertIsNone(error)
        self.met.assert_not_called()

    def test_each_service_has_its_own_cache_entry(self):
        cache.save_entry(cache.key("open-meteo", "oslo", 5), payload())
        source.get_weather("Oslo", service="open-meteo")
        self.openmeteo.assert_not_called()
        source.get_weather("Oslo", service="met")
        self.met.assert_called_once()

    def test_days_are_part_of_the_cache_key(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        source.get_weather("Oslo", days=2)
        self.met.assert_called_once()
        self.assertEqual(self.met.call_args.args[1], 2)

    def test_force_refetches(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        source.get_weather("Oslo", force=True)
        self.met.assert_called_once()

    def test_offline_serves_the_cache_marked_stale(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        data, stale, error = source.get_weather("Oslo", offline=True)
        self.assertEqual(data["place"], "Oslo")
        self.assertTrue(stale)
        self.assertIsNone(error)

    def test_offline_without_a_reading_for_this_place_reports_it(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        data, stale, error = source.get_weather("Bergen", offline=True)
        self.assertIsNone(data)
        self.assertFalse(stale)
        self.assertIn("nothing cached", error)

    def test_a_failed_refresh_keeps_the_last_reading_for_the_same_place(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        self.met.side_effect = URLError("offline")
        data, stale, error = source.get_weather("Oslo", force=True)
        self.assertEqual(data["place"], "Oslo")
        self.assertTrue(stale)
        self.assertIn("offline", error)

    def test_a_failed_refresh_never_shows_another_places_reading(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        self.met.side_effect = URLError("offline")
        data, stale, error = source.get_weather("Bergen")
        self.assertIsNone(data)
        self.assertFalse(stale)
        self.assertIn("offline", error)

    def test_a_failure_is_not_retried_before_the_backoff_ends(self):
        self.met.side_effect = URLError("offline")
        source.get_weather("Oslo")
        self.met.reset_mock()
        data, stale, error = source.get_weather("Oslo")
        self.met.assert_not_called()
        self.assertIsNone(data)
        self.assertFalse(stale)
        self.assertIn("offline", error)

    def test_after_the_backoff_the_next_attempt_is_made(self):
        self.met.side_effect = URLError("offline")
        source.get_weather("Oslo")
        raw = json.loads(cache.cache_path().read_text(encoding="utf-8"))
        for entry in raw["entries"].values():
            entry["retry_at"] = 0
        cache.cache_path().write_text(json.dumps(raw), encoding="utf-8")
        self.met.reset_mock()
        self.met.side_effect = None
        self.met.return_value = (payload(), {})
        source.get_weather("Oslo")
        self.met.assert_called_once()

    def test_a_cached_reading_survives_a_backoff_and_is_marked_stale(self):
        cache.save_entry(cache.key("met", "oslo", 5), payload())
        self.met.side_effect = URLError("offline")
        source.get_weather("Oslo", force=True)
        self.met.reset_mock()
        data, stale, error = source.get_weather("Oslo")
        self.met.assert_not_called()
        self.assertTrue(stale)
        self.assertEqual(data["place"], "Oslo")
        self.assertIn("offline", error)

    def test_a_retry_after_is_honoured(self):
        self.met.side_effect = net.Failed("HTTP 429 Too Many Requests", 429, retry_after=3600)
        source.get_weather("Oslo")
        entry = cache.read_entry(cache.key("met", "oslo", 5))
        self.assertGreaterEqual(entry["retry_at"] - cache.now(), 3590)

    def test_a_conditional_request_reuses_the_cached_reading_on_304(self):
        cache.save_entry(
            cache.key("met", "oslo", 5), payload(), {"last_modified": "Sat, 12 Dec 2026 11:00:00 GMT"}
        )
        before = cache.read_entry(cache.key("met", "oslo", 5))["fetched_at"]
        self.met.side_effect = net.NotModified({"expires": cache.now() + 1800, "last_modified": None,
                                                "retry_after": None})
        data, stale, error = source.get_weather("Oslo", force=True)
        self.assertEqual(data["place"], "Oslo")
        self.assertFalse(stale)
        self.assertIsNone(error)
        sent = self.met.call_args.kwargs["conditional"]
        self.assertEqual(sent["last_modified"], "Sat, 12 Dec 2026 11:00:00 GMT")
        self.assertGreaterEqual(cache.read_entry(cache.key("met", "oslo", 5))["fetched_at"], before)

    def test_automatic_uses_the_detected_place(self):
        config.select_place(config.AUTO)
        with mock.patch("weather.geoip.locate", return_value=LORENSKOG):
            data, stale, error = source.get_weather()
        self.assertIsNone(error)
        self.assertEqual(self.met.call_args.args[0]["name"], "Lorenskog")
        self.assertEqual(data["place"], "Lorenskog")
        self.assertTrue(data["auto"]["active"])
        self.assertFalse(data["auto"]["fallback"])

    def test_automatic_falls_back_to_the_manual_place_visibly(self):
        config.save({"place": config.AUTO, "manual": "oslo"})
        with mock.patch("weather.geoip.locate", side_effect=OSError("no route")):
            data, _stale, error = source.get_weather()
        self.assertEqual(self.met.call_args.args[0]["name"], "Oslo")
        self.assertEqual(data["place"], "Oslo")
        self.assertTrue(data["auto"]["fallback"])
        self.assertIn("automatic location unavailable", error)

    def test_automatic_falls_back_to_trondheim_without_a_manual_place(self):
        config.select_place(config.AUTO)
        with mock.patch("weather.geoip.locate", side_effect=LookupError("no answer")):
            data, _stale, _error = source.get_weather()
        self.assertEqual(data["place"], "Trondheim")
        self.assertTrue(data["auto"]["fallback"])

    def test_automatic_never_overwrites_the_manual_choice(self):
        config.select_place("oslo")
        config.select_place(config.AUTO)
        with mock.patch("weather.geoip.locate", return_value=LORENSKOG):
            source.get_weather()
        loaded = config.load()
        self.assertEqual((loaded["place"], loaded["manual"]), (config.AUTO, "oslo"))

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

    def test_the_cache_ttl_is_left_to_the_provider_by_default(self):
        with mock.patch.object(cli, "get_weather", return_value=(payload(), False, None)) as get, \
                mock.patch("builtins.print"):
            cli.main(["--json"])
        self.assertIsNone(get.call_args.kwargs["ttl"])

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

    def test_set_place_automatic_is_saved_without_a_geocoder(self):
        config.select_place("oslo")
        with mock.patch.object(cli.openmeteo, "search_places") as search, \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--set-place", "auto"]), 0)
        search.assert_not_called()
        self.assertEqual(config.load()["place"], config.AUTO)
        self.assertEqual(config.load()["manual"], "oslo")
        self.assertTrue(json.loads(printed.call_args[0][0])["auto"]["selected"])

    def test_a_failed_save_is_reported_and_fails_the_command(self):
        with mock.patch.object(config, "save", side_effect=config.ConfigError("disk full")), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--set-service", "open-meteo"]), 1)
        self.assertIn("disk full", json.loads(printed.call_args[0][0])["error"])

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

    def test_set_place_with_no_match_reports_the_input_not_an_index_error(self):
        before = config.load()
        with mock.patch.object(cli.openmeteo, "search_places", return_value=[]), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--set-place", "Atlantis"]), 1)
        error = json.loads(printed.call_args[0][0])["error"]
        self.assertEqual(error, "unknown place: Atlantis")
        self.assertEqual(config.load(), before)  # nothing half-saved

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
