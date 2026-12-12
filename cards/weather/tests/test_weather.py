"""Producer tests: formatting, the payload, the renderer and every cache branch, with no network."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.error import URLError

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD))

from weather import cli, models, render, source  # noqa: E402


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
    return models.build_payload(
        forecast(days), place="Oslo", region="Oslo, Norway", latitude=59.9, longitude=10.7
    )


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


class Cache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(source, "cache_path", lambda: Path(self.tmp.name) / "cache.json")
        patcher.start()
        self.addCleanup(patcher.stop)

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


class GetWeather(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(source, "cache_path", lambda: Path(self.tmp.name) / "cache.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_fresh_cache_is_served_without_the_network(self):
        with mock.patch.object(source, "read_cache", return_value=(payload(), fresh_stamp(30), 30.0)):
            with mock.patch.object(source, "geocode", side_effect=AssertionError("network")), \
                    mock.patch.object(source, "fetch_forecast", side_effect=AssertionError("network")):
                data, stale, error = source.get_weather("Oslo")
        self.assertEqual(data["place"], "Oslo")
        self.assertFalse(stale)
        self.assertIsNone(error)

    def test_force_refetches_over_a_fresh_cache(self):
        with mock.patch.object(source, "read_cache", return_value=(payload(), fresh_stamp(10), 10.0)), \
                mock.patch.object(source, "geocode", return_value=("Oslo", "Oslo, Norway", 59.9, 10.7)), \
                mock.patch.object(source, "fetch_forecast", return_value=forecast()), \
                mock.patch.object(source, "write_cache") as written:
            data, stale, error = source.get_weather("Oslo", force=True)
        self.assertEqual(data["place"], "Oslo")
        self.assertFalse(stale)
        written.assert_called_once()

    def test_a_different_place_refetches(self):
        with mock.patch.object(source, "read_cache", return_value=(payload(), fresh_stamp(10), 10.0)), \
                mock.patch.object(source, "geocode", return_value=("Bergen", "Vestland, Norway", 60.4, 5.3)), \
                mock.patch.object(source, "fetch_forecast", return_value=forecast()), \
                mock.patch.object(source, "write_cache"):
            data, _, _ = source.get_weather("Bergen")
        self.assertEqual(data["place"], "Bergen")

    def test_offline_serves_the_cache_marked_stale(self):
        with mock.patch.object(source, "read_cache", return_value=(payload(), fresh_stamp(10), 10.0)):
            data, stale, error = source.get_weather("Oslo", offline=True)
        self.assertEqual(data["place"], "Oslo")
        self.assertTrue(stale)
        self.assertIsNone(error)

    def test_offline_without_cache_reports_it(self):
        with mock.patch.object(source, "read_cache", return_value=(None, None, None)):
            data, stale, error = source.get_weather("Oslo", offline=True)
        self.assertIsNone(data)
        self.assertFalse(stale)
        self.assertEqual(error, "offline and nothing cached")

    def test_failed_refresh_keeps_the_last_reading(self):
        with mock.patch.object(source, "read_cache", return_value=(payload(), fresh_stamp(4000), 4000.0)), \
                mock.patch.object(source, "geocode", side_effect=URLError("offline")), \
                mock.patch.object(source, "write_cache"):
            data, stale, error = source.get_weather("Oslo")
        self.assertEqual(data["place"], "Oslo")
        self.assertTrue(stale)
        self.assertIn("offline", error)

    def test_no_cache_and_no_network_reports_the_reason(self):
        with mock.patch.object(source, "read_cache", return_value=(None, None, None)), \
                mock.patch.object(source, "geocode", side_effect=URLError("no route")):
            data, stale, error = source.get_weather("Oslo")
        self.assertIsNone(data)
        self.assertFalse(stale)
        self.assertIn("no route", error)

    def test_unknown_place_says_so(self):
        with mock.patch.object(source, "read_cache", return_value=(None, None, None)), \
                mock.patch.object(source, "geocode", side_effect=LookupError("unknown place: Atlantis")):
            data, _, error = source.get_weather("Atlantis")
        self.assertIsNone(data)
        self.assertEqual(error, "unknown place: Atlantis")


class Cli(unittest.TestCase):
    def test_json_includes_stale_and_error_even_on_failure(self):
        with mock.patch.object(cli, "get_weather", return_value=(None, False, "no data")), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--json"]), 0)
        out = json.loads(printed.call_args[0][0])
        self.assertEqual(out["place"], "Oslo")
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


if __name__ == "__main__":
    unittest.main()
