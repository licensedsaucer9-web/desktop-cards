"""The MET Norway provider and the daylight calculation it uses."""

from __future__ import annotations

import sys
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD))

from weather import met, sun  # noqa: E402

TRONDHEIM = {
    "name": "Trondheim",
    "region": "Norway",
    "latitude": 63.4305,
    "longitude": 10.3951,
    "timezone": "Europe/Oslo",
}


def entry(stamp: str, temperature: float, symbol: str, wind: float = 1.2, feels: float | None = -6.4) -> dict:
    details = {
        "air_temperature": temperature,
        "relative_humidity": 88.0,
        "wind_speed": wind,
    }
    if feels is not None:
        details["apparent_air_temperature"] = feels
    return {
        "time": stamp,
        "data": {
            "instant": {"details": details},
            "next_1_hours": {"summary": {"symbol_code": symbol}, "details": {}},
            "next_6_hours": {"summary": {"symbol_code": symbol}, "details": {}},
        },
    }


def response() -> dict:
    return {
        "type": "Feature",
        "properties": {
            "meta": {"updated_at": "2026-12-12T11:27:53Z"},
            "timeseries": [
                entry("2026-12-12T09:00:00Z", -5.2, "partlycloudy_day"),
                entry("2026-12-12T12:00:00Z", -4.1, "partlycloudy_day"),
                entry("2026-12-12T18:00:00Z", -7.9, "clearsky_night"),
                entry("2026-12-13T12:00:00Z", -3.0, "snow_day"),
            ],
        },
    }


class Symbols(unittest.TestCase):
    def test_day_and_night_suffixes_share_one_entry(self):
        self.assertEqual(met.describe_symbol("partlycloudy_day"), ("Partly", "Partly cloudy"))
        self.assertEqual(met.describe_symbol("partlycloudy_night"), ("Partly", "Partly cloudy"))
        self.assertEqual(met.describe_symbol("clearsky_polartwilight"), ("Clear", "Clear sky"))

    def test_thunder_and_sleet_variants_are_named(self):
        self.assertEqual(met.describe_symbol("rainandthunder"), ("Storm", "Rain and thunder"))
        self.assertEqual(met.describe_symbol("heavysleetshowers_day"), ("Sleet", "Heavy sleet showers"))

    def test_unknown_or_missing_symbol_says_so(self):
        self.assertEqual(met.describe_symbol("volcanicash_day"), ("—", "Unknown"))
        self.assertEqual(met.describe_symbol(None), ("—", "Unknown"))

    def test_night_is_not_daylight(self):
        self.assertFalse(met.is_daylight("clearsky_night"))
        self.assertTrue(met.is_daylight("clearsky_day"))


class Payload(unittest.TestCase):
    def test_current_reading_is_converted_to_local_time_and_kmh(self):
        data = met.build_payload(response(), TRONDHEIM)
        current = data["current"]
        self.assertEqual(data["place"], "Trondheim")
        self.assertEqual(data["service"], "met")
        self.assertEqual(data["source"], "met.no")
        self.assertEqual(data["updated"], "10:00")          # 09:00 UTC, Oslo in December
        self.assertEqual(current["temperature_c"], -5)
        self.assertEqual(current["feels_like_c"], -6)
        self.assertEqual(current["wind_kmh"], 4)            # 1.2 m/s
        self.assertEqual(current["humidity"], 88)
        self.assertEqual(current["condition"], "Partly cloudy")
        self.assertTrue(current["is_day"])

    def test_days_group_by_local_date_with_a_midday_condition(self):
        data = met.build_payload(response(), TRONDHEIM)
        self.assertEqual([day["label"] for day in data["days"]], ["Today", "Sun"])
        self.assertEqual(data["days"][0]["high_c"], -4)
        self.assertEqual(data["days"][0]["low_c"], -8)
        self.assertEqual(data["days"][0]["short"], "Partly")
        self.assertEqual(data["days"][1]["condition"], "Snow")

    def test_today_repeats_the_first_day_and_adds_the_daylight_window(self):
        data = met.build_payload(response(), TRONDHEIM)
        self.assertEqual(data["today"]["high_c"], data["days"][0]["high_c"])
        self.assertRegex(data["today"]["sunrise"], r"^\d\d:\d\d$")
        self.assertRegex(data["today"]["sunset"], r"^\d\d:\d\d$")

    def test_an_empty_forecast_raises(self):
        with self.assertRaises(ValueError):
            met.build_payload({"properties": {"timeseries": []}}, TRONDHEIM)


class Search(unittest.TestCase):
    """The geocoder behind the panel's place search (recorded response, no network)."""

    HIT = {
        "id": 2028462,
        "name": "Ulaanbaatar",
        "admin1": "Ulaanbaatar",
        "country": "Mongolia",
        "latitude": 47.90771,
        "longitude": 106.88324,
        "timezone": "Asia/Ulaanbaatar",
    }

    def test_hits_become_place_records(self):
        import weather.openmeteo as openmeteo
        with mock.patch.object(openmeteo, "_get_json", return_value={"results": [self.HIT]}):
            hits = openmeteo.search_places("Ulan Bator")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["name"], "Ulaanbaatar")
        self.assertEqual(hits[0]["region"], "Ulaanbaatar, Mongolia")
        self.assertEqual(hits[0]["timezone"], "Asia/Ulaanbaatar")
        self.assertEqual(hits[0]["id"], 2028462)

    def test_no_hits_is_an_empty_list(self):
        import weather.openmeteo as openmeteo
        with mock.patch.object(openmeteo, "_get_json", return_value={}):
            self.assertEqual(openmeteo.search_places("Atlantis"), [])

    def test_lookup_by_id(self):
        import weather.openmeteo as openmeteo
        with mock.patch.object(openmeteo, "_get_json", return_value=self.HIT):
            place = openmeteo.place_by_id(2028462)
        self.assertEqual(place["name"], "Ulaanbaatar")
        self.assertEqual(place["latitude"], 47.90771)

    def test_unknown_id_raises(self):
        import weather.openmeteo as openmeteo
        with mock.patch.object(openmeteo, "_get_json", return_value={}):
            with self.assertRaises(LookupError):
                openmeteo.place_by_id(1)


class Daylight(unittest.TestCase):
    def test_matches_the_known_oslo_times(self):
        # Open-Meteo reports 09:09 and 15:11 for Oslo on this date; a minute either way is fine.
        sunrise, sunset = sun.sun_times(date(2026, 12, 12), 59.9139, 10.7522, "Europe/Oslo")
        self.assertIn(sunrise, {"09:08", "09:09", "09:10"})
        self.assertIn(sunset, {"15:10", "15:11", "15:12"})

    def test_polar_night_has_no_times(self):
        self.assertEqual(sun.sun_times(date(2026, 12, 21), 69.6492, 18.9553, "Europe/Oslo"), ("", ""))


if __name__ == "__main__":
    unittest.main()
