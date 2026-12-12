"""Provider terms and failure paths: Expires, backoff, offline, truncated answers."""

from __future__ import annotations

import gzip
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest import mock

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD / "tests"))
sys.path.insert(0, str(CARD))

from test_weather import Isolated, payload  # noqa: E402
from weather import cache, cli, config, geoip, net, source  # noqa: E402

KEY = "met:trondheim:5"


class Providers(Isolated):
    def setUp(self):
        super().setUp()
        self.met = mock.MagicMock(return_value=(payload(), {}))
        patcher = mock.patch.object(source, "PROVIDERS", {"met": self.met, "open-meteo": self.met})
        patcher.start()
        self.addCleanup(patcher.stop)

    def store(self, age: float, expires_in: float) -> None:
        with mock.patch.object(cache, "now", return_value=cache.now() - age):
            cache.save_entry(KEY, payload(), {"expires": cache.now() + age + expires_in})


class Expires(Providers):
    def test_no_refetch_before_expires_even_past_the_ttl(self):
        self.store(age=1900, expires_in=3600)
        _data, stale, _error = source.get_weather()
        self.met.assert_not_called()
        self.assertFalse(stale)

    def test_a_past_expires_from_clock_skew_keeps_the_regional_minimum(self):
        self.met.return_value = (payload(), {"expires": cache.now() - 7200})
        for _poll in range(5):
            source.get_weather()
        self.assertEqual(self.met.call_count, 1)

    def test_refetches_once_both_the_minimum_and_expires_have_passed(self):
        self.store(age=1900, expires_in=-10)
        source.get_weather()
        self.met.assert_called_once()

    def test_a_short_interval_cannot_undercut_mets_minimum(self):
        self.store(age=120, expires_in=-10)
        source.get_weather(ttl=60)
        self.met.assert_not_called()


class GeolocationBackoff(Isolated):
    def locate(self):
        with self.assertRaises(source.NETWORK_TROUBLE):
            geoip.locate()

    def test_a_failure_is_not_retried_on_the_next_poll(self):
        with mock.patch.object(geoip.net, "get", side_effect=net.Failed("HTTP 503", 503)) as get:
            for _poll in range(5):
                self.locate()
        self.assertEqual(get.call_count, 1)

    def test_it_tries_again_after_the_backoff(self):
        with mock.patch.object(geoip.net, "get", return_value=(b'{"success": false}', {})) as get:
            self.locate()
            with mock.patch.object(cache, "now", return_value=cache.now() + 2400):
                self.locate()
        self.assertEqual(get.call_count, 2)

    def test_a_long_retry_after_is_honoured(self):
        failure = net.Failed("HTTP 429", 429, retry_after=86400)
        with mock.patch.object(geoip.net, "get", side_effect=failure) as get:
            self.locate()
            with mock.patch.object(cache, "now", return_value=cache.now() + 80000):
                self.locate()
        self.assertEqual(get.call_count, 1)


class NoNetwork(Isolated):
    """urlopen is a tripwire: AssertionError is not network trouble, so nothing swallows it."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(net.urllib.request, "urlopen", side_effect=AssertionError("network"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_offline_automatic_never_touches_the_network(self):
        config.save({"place": config.AUTO, "manual": "atlantis"})
        data, stale, error = source.get_weather(offline=True)
        self.assertIsNone(data)
        self.assertIn("nothing cached", error)

    def test_offline_automatic_serves_the_last_detected_place_however_old(self):
        config.select_place(config.AUTO)
        place = {"name": "Lorenskog", "region": "Norway", "latitude": 59.93, "longitude": 10.95,
                 "timezone": "Europe/Oslo"}
        path = geoip.cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"fetched_at": 0, "place": place}), encoding="utf-8")
        cache.save_entry("met:auto:59.93,10.95:5", payload())
        data, stale, _error = source.get_weather(offline=True)
        self.assertEqual(data["place"], "Lorenskog")
        self.assertTrue(stale)

    def test_options_survive_an_unresolvable_manual_place(self):
        config.save({"place": config.AUTO, "manual": "atlantis"})
        with mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--options"]), 0)
        options = json.loads(printed.call_args[0][0])
        self.assertEqual(options["place"]["name"], "atlantis")
        self.assertTrue(options["auto"]["selected"])


class Response:
    def __init__(self, body: bytes):
        self.body = body
        self.headers = {"Content-Encoding": "gzip"}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


class Truncated(Isolated):
    def urlopen(self, body: bytes):
        return mock.patch.object(net.urllib.request, "urlopen", return_value=Response(body))

    def test_a_truncated_gzip_body_is_a_failed_request(self):
        with self.urlopen(gzip.compress(b'{"a": 1}')[:-8]):
            with self.assertRaises(net.Failed):
                net.get("https://example.invalid", {})

    def test_it_records_a_backoff_instead_of_crashing(self):
        with self.urlopen(gzip.compress(b'{"a": 1}')[:-8]):
            data, _stale, error = source.get_weather()
        self.assertIsNone(data)
        self.assertTrue(error)
        self.assertGreater(cache.waiting(cache.read_entry(KEY)), 0)

    def test_a_failed_search_is_reported_not_raised(self):
        with mock.patch.object(cli.openmeteo, "search_places", side_effect=net.Failed("HTTP 500", 500)), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(cli.main(["--search-place", "Oslo"]), 0)
        self.assertIn("HTTP 500", json.loads(printed.call_args[0][0])["error"])


class RateLimits(Providers):
    def wait_after(self, failure: net.Failed) -> float:
        self.met.side_effect = failure
        with mock.patch.object(cache.random, "uniform", return_value=1.0):
            source.get_weather(force=True)
        return cache.waiting(cache.read_entry(KEY))

    def test_a_429_without_retry_after_waits_longer_than_other_failures(self):
        ordinary = self.wait_after(net.Failed("HTTP 503", 503))
        limited = self.wait_after(net.Failed("HTTP 429", 429))
        self.assertGreater(limited, ordinary + 600)

    def test_a_retry_after_given_as_a_date_is_read(self):
        when = datetime.now(timezone.utc) + timedelta(hours=2)
        meta = net.meta_from({"Retry-After": format_datetime(when, usegmt=True)})
        self.assertAlmostEqual(meta["retry_after"], 7200, delta=5)


class Fallback(Providers):
    def test_json_says_automatic_fell_back_even_without_a_reading(self):
        config.select_place(config.AUTO)
        self.met.side_effect = net.Failed("HTTP 503", 503)
        with mock.patch("weather.geoip.locate", side_effect=OSError("no route")), \
                mock.patch("builtins.print") as printed:
            cli.main(["--json"])
        out = json.loads(printed.call_args[0][0])
        self.assertEqual(out["place"], "Trondheim")
        self.assertTrue(out["auto"]["fallback"])

    def test_the_card_titles_itself_without_a_reading(self):
        card = (CARD / "WeatherCard.qml").read_text(encoding="utf-8")
        self.assertIn("readonly property var header: info ? info : src.value", card)


class Config(Isolated):
    def test_a_service_of_the_wrong_type_falls_back_to_the_default(self):
        path = config.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"service": []}', encoding="utf-8")
        self.assertEqual(config.load()["service"], "met")

    def test_a_saved_place_with_a_blank_name_does_not_crash_the_lookup(self):
        path = config.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"place": "a", "places": {"a": {"name": "   ", "latitude": 1, "longitude": 1}}}),
                        encoding="utf-8")
        self.assertEqual(config.curated_place("a")["name"], "?")


class WrongShape(Isolated):
    """Valid JSON that is not the object the parser expects is a failed request like any other."""

    def test_a_forecast_that_is_not_an_object_backs_off(self):
        with mock.patch.object(net, "get", return_value=(b"[]", {})) as get:
            for service in ("met", "open-meteo"):
                with self.subTest(service=service):
                    get.reset_mock()
                    for _poll in range(5):
                        data, _stale, error = source.get_weather(service=service)
                    self.assertIsNone(data)
                    self.assertTrue(error)
                    self.assertEqual(get.call_count, 1)

    def test_a_malformed_geolocation_answer_falls_back(self):
        config.select_place(config.AUTO)
        answer = b'{"success": true, "city": "X", "latitude": 1, "longitude": 1, "timezone": "UTC"}'
        with mock.patch.object(geoip.net, "get", return_value=(answer, {})), \
                mock.patch.object(source, "PROVIDERS", {"met": mock.MagicMock(return_value=(payload(), {}))}):
            data, _stale, _error = source.get_weather()
        self.assertTrue(data["auto"]["fallback"])

    def test_place_search_reports_an_answer_of_the_wrong_shape(self):
        with mock.patch.object(net, "get", return_value=(b"[]", {})), mock.patch("builtins.print") as printed:
            cli.main(["--search-place", "Oslo"])
        self.assertTrue(json.loads(printed.call_args[0][0])["error"])


if __name__ == "__main__":
    unittest.main()
