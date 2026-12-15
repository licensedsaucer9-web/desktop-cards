"""The MET Norway provider, its symbols, its comfort temperature, and the daylight it leans on."""

from __future__ import annotations

import csv
import importlib
import json
import os
import sys
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD))

from weather import geoip, met, net, openmeteo, sun  # noqa: E402

TRONDHEIM = {
    "name": "Trondheim",
    "region": "Norway",
    "latitude": 63.4305,
    "longitude": 10.3951,
    "timezone": "Europe/Oslo",
}


def entry(stamp: str, temperature: float, symbol: str, wind: float = 1.2) -> dict:
    """One timeseries entry exactly as Locationforecast compact sends it: no apparent temperature."""
    return {
        "time": stamp,
        "data": {
            "instant": {
                "details": {
                    "air_temperature": temperature,
                    "relative_humidity": 88.0,
                    "wind_speed": wind,
                }
            },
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


def legend() -> list[str]:
    """MET's own symbol list: github.com/metno/weathericons, weather/legend.csv (one ID has a stray space)."""
    with open(CARD / "tests" / "data" / "met_legend.csv", encoding="utf-8", newline="") as handle:
        return [row["Symbol ID"].strip() for row in csv.DictReader(handle)]


class Symbols(unittest.TestCase):
    def test_every_symbol_in_mets_legend_has_words(self):
        stems = legend()
        self.assertGreaterEqual(len(stems), 41)
        unknown = [stem for stem in stems if met.describe_symbol(f"{stem}_day")[1] == "Unknown"]
        self.assertEqual(unknown, [])

    def test_only_the_two_single_s_aliases_are_outside_the_legend(self):
        self.assertEqual(set(met.SYMBOLS) - set(legend()),
                         {"lightsleetshowersandthunder", "lightsnowshowersandthunder"})

    def test_the_thunder_showers_that_used_to_be_unknown_are_named(self):
        self.assertEqual(met.describe_symbol("sleetshowersandthunder_day"),
                         ("Storm", "Sleet showers and thunder"))
        self.assertEqual(met.describe_symbol("snowshowersandthunder_day"),
                         ("Storm", "Snow showers and thunder"))
        self.assertEqual(met.describe_symbol("lightsnowshowersandthunder_night"),
                         ("Storm", "Light snow showers and thunder"))

    def test_day_and_night_suffixes_share_one_entry(self):
        self.assertEqual(met.describe_symbol("partlycloudy_day"), ("Partly", "Partly cloudy"))
        self.assertEqual(met.describe_symbol("partlycloudy_night"), ("Partly", "Partly cloudy"))
        self.assertEqual(met.describe_symbol("clearsky_polartwilight"), ("Clear", "Clear sky"))

    def test_unknown_or_missing_symbol_says_so(self):
        self.assertEqual(met.describe_symbol("volcanicash_day"), ("—", "Unknown"))
        self.assertEqual(met.describe_symbol(None), ("—", "Unknown"))

    def test_night_is_not_daylight(self):
        self.assertFalse(met.is_daylight("clearsky_night"))
        self.assertTrue(met.is_daylight("clearsky_day"))


class Comfort(unittest.TestCase):
    def test_calm_and_humid_is_warmer_than_windy(self):
        calm = met.apparent_temperature(-5.2, 0.0, 88)
        windy = met.apparent_temperature(-5.2, 12.0, 88)
        self.assertLess(windy, calm)
        self.assertLess(calm, -5)          # still below the dry temperature in the cold

    def test_matches_the_formula_at_a_known_point(self):
        # T + 0.33e - 0.70v - 4.00, e = 0.88 * 6.105 * exp(17.27 * -5.2 / 232.5)
        self.assertEqual(met.apparent_temperature(-5.2, 1.2, 88), -9)

    def test_heat_still_reads_hotter_than_the_air(self):
        self.assertGreater(met.apparent_temperature(28.0, 0.5, 70), 28)


class Payload(unittest.TestCase):
    def test_current_reading_is_converted_to_local_time_and_kmh(self):
        data = met.build_payload(response(), TRONDHEIM)
        current = data["current"]
        self.assertEqual(data["place"], "Trondheim")
        self.assertEqual(data["service"], "met")
        self.assertEqual(data["source"], "Data from MET Norway")
        self.assertEqual(current["temperature_c"], -5)
        self.assertEqual(current["wind_kmh"], 4)            # 1.2 m/s
        self.assertEqual(current["humidity"], 88)
        self.assertEqual(current["condition"], "Partly cloudy")
        self.assertTrue(current["is_day"])

    def test_feels_like_is_computed_not_copied_from_the_air_temperature(self):
        data = met.build_payload(response(), TRONDHEIM)
        self.assertEqual(data["current"]["feels_like_c"], -9)
        self.assertNotEqual(data["current"]["feels_like_c"], data["current"]["temperature_c"])

    def test_updated_is_the_fetch_time_not_the_first_forecast_hour(self):
        data = met.build_payload(response(), TRONDHEIM)
        self.assertRegex(data["updated"], r"^\d\d:\d\d$")
        self.assertNotEqual(data["updated"], "10:00")       # the first series entry, in local time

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


class Request(unittest.TestCase):
    """The request itself: identification, caching headers, and a 304 passed back to the caller."""

    def sent_user_agent(self, contact=None):
        """The header MET would receive with WEATHER_CONTACT set to `contact` (None: unset)."""
        self.addCleanup(importlib.reload, met)  # leave the module as the rest of the suite found it
        with mock.patch.dict("os.environ"):
            os.environ.pop("WEATHER_CONTACT", None)
            if contact is not None:
                os.environ["WEATHER_CONTACT"] = contact
            importlib.reload(met)
        body = json.dumps(response()).encode("utf-8")
        with mock.patch.object(met.net, "get", return_value=(body, {})) as get:
            met.fetch(TRONDHEIM, 5)
        return get.call_args.args[1]["User-Agent"]

    def test_the_default_user_agent_gives_the_public_repository_as_contact(self):
        for unset in (None, "", "   "):
            with self.subTest(contact=unset):
                self.assertEqual(
                    self.sent_user_agent(unset),
                    "desktop-cards-weather/1.0 (contact: https://github.com/licensedsaucer9-web/desktop-cards)",
                )

    def test_a_contact_in_the_environment_replaces_the_default(self):
        agent = self.sent_user_agent("someone@example.org")
        self.assertEqual(agent, "desktop-cards-weather/1.0 (contact: someone@example.org)")

    def test_the_contact_is_sent_to_met_only(self):
        # ipwho.is is told the public address and nothing else; a personal contact must not follow.
        self.sent_user_agent("someone@example.org")
        for module in (geoip, openmeteo):
            self.addCleanup(importlib.reload, module)
            with mock.patch.dict("os.environ", {"WEATHER_CONTACT": "someone@example.org"}):
                importlib.reload(module)
            self.assertNotIn("someone@example.org", module.USER_AGENT)

    def test_fetch_returns_the_body_with_its_cache_headers(self):
        body = json.dumps(response()).encode("utf-8")
        meta = {"expires": 1000.0, "last_modified": "Sat, 12 Dec 2026 11:27:53 GMT", "retry_after": None}
        with mock.patch.object(met.net, "get", return_value=(body, meta)) as get:
            payload, headers = met.fetch(TRONDHEIM, 5)
        self.assertEqual(payload["current"]["temperature_c"], -5)
        self.assertEqual(headers["last_modified"], "Sat, 12 Dec 2026 11:27:53 GMT")
        self.assertIsNone(get.call_args.kwargs.get("conditional"))

    def test_fetch_sends_if_modified_since_and_passes_304_up(self):
        with mock.patch.object(met.net, "get", side_effect=net.NotModified({"expires": None,
                                                                           "last_modified": "x",
                                                                           "retry_after": None})) as get:
            with self.assertRaises(net.NotModified):
                met.fetch(TRONDHEIM, 5, conditional={"last_modified": "Sat, 12 Dec 2026 11:27:53 GMT"})
        self.assertEqual(get.call_args.args[3]["last_modified"], "Sat, 12 Dec 2026 11:27:53 GMT")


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

    def test_hits_missing_a_coordinate_are_skipped(self):
        # A hit without longitude must not raise KeyError (the CLI does not catch it).
        import weather.openmeteo as openmeteo
        no_longitude = {k: v for k, v in self.HIT.items() if k != "longitude"}
        no_latitude = {k: v for k, v in self.HIT.items() if k != "latitude"}
        with mock.patch.object(openmeteo, "_get_json", return_value={"results": [no_longitude, no_latitude, self.HIT]}):
            hits = openmeteo.search_places("Ulan Bator")
        self.assertEqual([hit["name"] for hit in hits], ["Ulaanbaatar"])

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

    def test_id_missing_longitude_raises(self):
        import weather.openmeteo as openmeteo
        hit = {k: v for k, v in self.HIT.items() if k != "longitude"}
        with mock.patch.object(openmeteo, "_get_json", return_value=hit):
            with self.assertRaises(LookupError):
                openmeteo.place_by_id(2028462)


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
