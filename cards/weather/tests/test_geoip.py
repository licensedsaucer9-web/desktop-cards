"""Opt-in IP geolocation: what it accepts, what it rejects, and the six-hour cache."""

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

from weather import geoip, net  # noqa: E402

ANSWER = {
    "ip": "46.46.203.131",
    "success": True,
    "country": "Norway",
    "region": "Viken",
    "city": "Lorenskog",
    "latitude": 59.9309361,
    "longitude": 10.9537011,
    "timezone": {"id": "Europe/Oslo"},
}


class Isolated(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        patcher = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(Path(self.home.name) / "cache")})
        patcher.start()
        self.addCleanup(patcher.stop)


class Detection(Isolated):
    def answer(self, payload):
        return mock.patch.object(geoip.net, "get", return_value=(json.dumps(payload).encode(), {}))

    def test_a_successful_answer_becomes_a_place(self):
        with self.answer(ANSWER):
            place = geoip.detect()
        self.assertEqual(place["name"], "Lorenskog")
        self.assertEqual(place["region"], "Viken, Norway")
        self.assertEqual(place["timezone"], "Europe/Oslo")
        self.assertAlmostEqual(place["latitude"], 59.9309361)

    def test_a_refusal_is_a_lookup_error(self):
        with self.answer({"success": False, "message": "reserved range"}):
            with self.assertRaises(LookupError):
                geoip.detect()

    def test_garbage_is_a_lookup_error(self):
        with mock.patch.object(geoip.net, "get", return_value=(b"<html>nope", {})):
            with self.assertRaises(LookupError):
                geoip.detect()

    def test_an_answer_without_coordinates_is_a_lookup_error(self):
        with self.answer({**ANSWER, "latitude": None}):
            with self.assertRaises(LookupError):
                geoip.detect()

    def test_a_network_failure_is_left_to_the_caller(self):
        with mock.patch.object(geoip.net, "get", side_effect=net.Failed("HTTP 503")):
            with self.assertRaises(net.Failed):
                geoip.detect()


class Remembered(Isolated):
    PLACE = {"name": "Lorenskog", "region": "Viken, Norway", "latitude": 59.93,
             "longitude": 10.95, "timezone": "Europe/Oslo"}

    def test_the_place_is_cached_for_hours(self):
        with mock.patch.object(geoip, "detect", return_value=self.PLACE) as detect:
            self.assertEqual(geoip.locate()["name"], "Lorenskog")
            self.assertEqual(geoip.locate()["name"], "Lorenskog")
        detect.assert_called_once()
        self.assertEqual(geoip.cached()["name"], "Lorenskog")

    def test_an_expired_cache_is_ignored(self):
        with mock.patch.object(geoip, "detect", return_value=self.PLACE):
            geoip.locate()
        raw = json.loads(geoip.cache_path().read_text(encoding="utf-8"))
        raw["fetched_at"] = raw["fetched_at"] - geoip.CACHE_TTL - 1
        geoip.cache_path().write_text(json.dumps(raw), encoding="utf-8")
        self.assertIsNone(geoip.cached())

    def test_force_asks_again(self):
        with mock.patch.object(geoip, "detect", return_value=self.PLACE) as detect:
            geoip.locate()
            geoip.locate(force=True)
        self.assertEqual(detect.call_count, 2)


if __name__ == "__main__":
    unittest.main()
