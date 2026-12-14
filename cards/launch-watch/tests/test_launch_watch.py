"""Tests for launch-watch.

Standard-library ``unittest`` only: the tool has no runtime dependencies and its
tests should not add any. The network is never touched — the fetcher is stubbed
in every test that would otherwise reach Launch Library.

Run with::

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import http.client
import io
import json
import os
import re
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

# Make ``import launch_watch`` work when run from the repo root via discover.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from launch_watch import source  # noqa: E402
from launch_watch.models import (  # noqa: E402
    Launch,
    format_countdown,
    format_elapsed,
    oslo_tz,
    parse_iso,
)
from launch_watch.render import OUTCOME_WIDTH, render_dashboard  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

def http_error(url: str, code: int, msg: str) -> urllib.error.HTTPError:
    """An HTTPError whose body is already closed, so dropping it does not raise a ResourceWarning."""
    error = urllib.error.HTTPError(url, code, msg, {}, io.BytesIO())
    error.close()
    return error


# 12:00 in Oslo on 11 December 2026 (UTC+1). The day-boundary and T+ cases pass
# this as ``now``, so the tests cannot drift with the wall clock or the season.
NOON_OSLO = datetime(2026, 12, 11, 11, 0, tzinfo=timezone.utc)


def plain(text: str) -> str:
    """Strip colour codes so assertions measure the visible text."""
    return ANSI_RE.sub("", text)


def make_launch(
    *,
    minutes_from_now: float | None = None,
    net: str = "2026-12-05T22:00:00Z",
    **over,
) -> Launch:
    """Build a Launch, optionally pinned relative to now.

    ``minutes_from_now`` is used for anything time-dependent (selection,
    countdowns) so tests never hard-code a wall-clock moment.
    """
    if minutes_from_now is not None:
        moment = datetime.now(timezone.utc) + timedelta(minutes=minutes_from_now)
        net = moment.isoformat().replace("+00:00", "Z")
    over.setdefault("net", net)
    if "net_epoch" not in over:
        parsed = parse_iso(over["net"])
        over["net_epoch"] = parsed.timestamp() if parsed else 0.0
    over.setdefault("id", "id-1")
    over.setdefault("name", "Falcon 9 Block 5 | NROL-132")
    over.setdefault("rocket", "Falcon 9 Block 5")
    return Launch(**over)


class FormatCountdownTests(unittest.TestCase):
    def test_days_and_hours(self):
        self.assertEqual(format_countdown(14 * 86400), "T-14d 00h")
        self.assertEqual(format_countdown(86400 + 4 * 3600), "T-1d 04h")
        self.assertEqual(format_countdown(3 * 86400 + 17 * 3600), "T-3d 17h")

    def test_hours_and_minutes(self):
        self.assertEqual(format_countdown(2 * 3600 + 15 * 60), "T-2h 15m")
        self.assertEqual(format_countdown(3600), "T-1h 00m")
        self.assertEqual(format_countdown(3600 + 5 * 60), "T-1h 05m")

    def test_minutes_then_seconds(self):
        self.assertEqual(format_countdown(59 * 60), "T-59m")
        self.assertEqual(format_countdown(60), "T-1m")
        self.assertEqual(format_countdown(42), "T-42s")

    def test_zero_and_negative_both_read_as_t0(self):
        # A past T-0 is never shown as a countdown, but if it were asked for it
        # must not produce "T--5s".
        self.assertEqual(format_countdown(0), "T-0")
        self.assertEqual(format_countdown(-5), "T-0")

    def test_never_exceeds_the_column(self):
        # The panel gives this column a fixed width; the 14-day horizon is the
        # worst case, so sweep the whole range and check the cap.
        widest = max(
            len(format_countdown(seconds))
            for seconds in range(0, 14 * 86400 + 1, 431)
        )
        self.assertLessEqual(widest, OUTCOME_WIDTH)
        self.assertEqual(len(format_countdown(14 * 86400)), OUTCOME_WIDTH)

    def test_starts_with_t_prefix(self):
        for seconds in (10, 600, 7200, 200000):
            self.assertTrue(format_countdown(seconds).startswith("T-"))


class ElapsedFormatTests(unittest.TestCase):
    def test_mirrors_the_countdown_format(self):
        self.assertEqual(format_elapsed(2 * 3600 + 15 * 60), "T+2h 15m")
        self.assertEqual(format_elapsed(3600), "T+1h 00m")
        self.assertEqual(format_elapsed(59 * 60), "T+59m")
        self.assertEqual(format_elapsed(42), "T+42s")

    def test_zero_and_negative_both_read_as_t0(self):
        self.assertEqual(format_elapsed(0), "T+0")
        self.assertEqual(format_elapsed(-5), "T+0")

    def test_never_exceeds_the_column_within_one_day(self):
        widest = max(len(format_elapsed(seconds)) for seconds in range(0, 86400, 431))
        self.assertLessEqual(widest, OUTCOME_WIDTH)
        self.assertEqual(len(format_elapsed(23 * 3600 + 59 * 60)), OUTCOME_WIDTH)

    def test_elapsed_seconds_counts_up_from_t0(self):
        launch = make_launch(net_epoch=NOON_OSLO.timestamp() - 900)
        self.assertAlmostEqual(launch.elapsed_seconds(now=NOON_OSLO), 900, delta=2)


class OutcomeTests(unittest.TestCase):
    def test_flown_status_means_launched(self):
        for status in ("Success", "Failure", "Partial Failure", "In Flight"):
            with self.subTest(status=status):
                launch = make_launch(minutes_from_now=-90, status_name=status)
                self.assertEqual(launch.outcome(), "launched")

    def test_flown_status_still_wins_when_t0_is_ahead(self):
        # LL2 occasionally reports a status before net catches up.
        launch = make_launch(minutes_from_now=60, status_name="Success")
        self.assertEqual(launch.outcome(), "launched")

    def test_cancelled_is_matched_in_abbrev_or_name(self):
        self.assertEqual(
            make_launch(status_abbrev="Cancel", status_name="Cancelled").outcome(),
            "cancelled",
        )
        self.assertEqual(
            make_launch(status_name="Cancelled - weather").outcome(), "cancelled"
        )

    def test_past_non_flown_on_an_earlier_day_means_delayed(self):
        launch = make_launch(net="2026-12-09T11:00:00Z", status_name="Go")
        self.assertEqual(launch.outcome(now=NOON_OSLO), "delayed")

    def test_future_non_flown_means_scheduled(self):
        launch = make_launch(net="2026-12-11T13:00:00Z", status_name="Go")
        self.assertEqual(launch.outcome(now=NOON_OSLO), "scheduled")

    def test_a_t0_that_just_passed_is_still_today(self):
        launch = make_launch(net="2026-12-11T09:30:00Z", status_name="Go")
        self.assertEqual(launch.outcome(now=NOON_OSLO), "today")

    def test_today_follows_oslo_midnight_not_utc_midnight(self):
        # 00:30 Oslo on the 11th: same Oslo date as the fixed now, although the
        # UTC date still reads the 10th.
        launch = make_launch(net="2026-12-10T23:30:00Z", status_name="Go")
        self.assertEqual(launch.outcome(now=NOON_OSLO), "today")

    def test_the_day_ending_turns_today_into_delayed(self):
        # 23:00 Oslo on the 10th is yesterday's schedule by the fixed now.
        launch = make_launch(net="2026-12-10T22:00:00Z", status_name="Go")
        self.assertEqual(launch.outcome(now=NOON_OSLO), "delayed")

    def test_a_confirmed_delay_wins_even_on_the_day(self):
        for over in ({"status_name": "Delayed"}, {"status_abbrev": "Delay"}):
            with self.subTest(**over):
                launch = make_launch(net="2026-12-11T09:30:00Z", **over)
                self.assertEqual(launch.outcome(now=NOON_OSLO), "delayed")

    def test_status_matching_is_case_insensitive(self):
        self.assertEqual(
            make_launch(minutes_from_now=-30, status_name="SUCCESS").outcome(),
            "launched",
        )

    def test_unknown_status_in_the_past_is_delayed_not_launched(self):
        launch = make_launch(net="2026-12-09T11:00:00Z", status_name="TBD")
        self.assertEqual(launch.outcome(now=NOON_OSLO), "delayed")


class OsloTimeTests(unittest.TestCase):
    def test_utc_evening_rolls_into_the_next_oslo_day(self):
        # 23:25Z in winter is 00:25 the next day in Oslo (UTC+1). This is the
        # Long March 4B case: the card must not show the UTC date.
        launch = make_launch(net="2026-12-09T23:25:00Z", precision="HR")
        self.assertEqual(launch.oslo_date_label(), "Thu 10 Dec")
        self.assertEqual(launch.oslo_clock(), "—")
        self.assertEqual(launch.oslo_label(), "Thu 10 Dec")

    def test_minute_precision_renders_a_clock(self):
        launch = make_launch(net="2026-12-09T23:25:00Z", precision="MIN")
        self.assertTrue(launch.exact)
        self.assertEqual(launch.oslo_clock(), "00:25")
        self.assertEqual(launch.oslo_label(), "Thu 10 Dec 00:25")

    def test_coarse_precision_hides_the_clock(self):
        for precision in ("DAY", "MONTH", "YEAR", ""):
            with self.subTest(precision=precision):
                launch = make_launch(precision=precision)
                self.assertFalse(launch.exact)
                self.assertEqual(launch.oslo_clock(), "—")

    def test_seconds_precision_is_exact(self):
        self.assertTrue(make_launch(precision="SEC").exact)

    def test_summer_offset_is_utc_plus_two(self):
        # 22:30Z in July is 00:30 the next day in Oslo (UTC+2).
        launch = make_launch(net="2026-07-01T22:30:00Z", precision="MIN")
        self.assertEqual(launch.oslo_date_label(), "Thu 2 Jul")
        self.assertEqual(launch.oslo_clock(), "00:30")

    def test_unparseable_net_degrades_to_dashes(self):
        launch = make_launch(net="not-a-date", net_epoch=0)
        self.assertEqual(launch.oslo_date_label(), "—")
        self.assertEqual(launch.oslo_clock(), "—")

    def test_oslo_tz_has_a_fixed_name(self):
        self.assertEqual(str(oslo_tz()), "Europe/Oslo")


class NamingAndFlagTests(unittest.TestCase):
    def test_block_variant_is_stripped(self):
        self.assertEqual(make_launch(rocket="Falcon 9 Block 5").short_rocket, "Falcon 9")

    def test_other_vehicles_are_untouched(self):
        self.assertEqual(make_launch(rocket="Ariane 62").short_rocket, "Ariane 62")
        self.assertEqual(
            make_launch(rocket="Soyuz 2.1b").short_rocket, "Soyuz 2.1b"
        )

    def test_mission_drops_the_vehicle_prefix(self):
        launch = make_launch(name="Falcon 9 Block 5 | NROL-132")
        self.assertEqual(launch.mission, "NROL-132")

    def test_name_without_prefix_is_the_mission(self):
        self.assertEqual(make_launch(name="Unknown Payload").mission, "Unknown Payload")

    def test_flag_prefers_the_operator_country(self):
        # Ariane from Kourou must read French, not French Guianese.
        launch = make_launch(provider_country="FR", country_code="GF")
        self.assertEqual(launch.flag, "🇫🇷")

    def test_flag_falls_back_to_the_pad_country(self):
        launch = make_launch(provider_country="", country_code="US")
        self.assertEqual(launch.flag, "🇺🇸")

    def test_flag_is_empty_for_junk_codes(self):
        for code in ("", "USA", "1A", None):
            with self.subTest(code=code):
                self.assertEqual(make_launch(provider_country=code or "").flag, "")

    def test_flag_accepts_lowercase(self):
        self.assertEqual(make_launch(provider_country="us").flag, "🇺🇸")


class SelectTests(unittest.TestCase):
    def setUp(self):
        self.past_old = make_launch(id="past-old", minutes_from_now=-3 * 24 * 60)
        self.past_mid = make_launch(id="past-mid", minutes_from_now=-120)
        self.past_new = make_launch(id="past-new", minutes_from_now=-60)
        self.next_soon = make_launch(id="next-soon", minutes_from_now=60)
        self.next_mid = make_launch(id="next-mid", minutes_from_now=5 * 24 * 60)
        self.next_far = make_launch(id="next-far", minutes_from_now=15 * 24 * 60)

    def test_rows_run_by_date_oldest_at_the_top(self):
        rows = source.select(
            [
                self.past_old,
                self.next_mid,
                self.past_new,
                self.next_far,
                self.past_mid,
                self.next_soon,
            ],
            limit=3,
        )
        self.assertEqual(
            [item.id for item in rows],
            ["past-old", "past-mid", "past-new", "next-soon", "next-mid"],
        )

    def test_launches_beyond_the_horizon_are_dropped(self):
        rows = source.select([self.next_far], limit=3)
        self.assertEqual(rows, [])

    def test_horizon_boundary_is_inclusive(self):
        at_edge = make_launch(
            id="edge", net_epoch=datetime.now(timezone.utc).timestamp() + 14 * 86400 - 5
        )
        self.assertEqual([item.id for item in source.select([at_edge])], ["edge"])

    def test_limit_only_caps_the_recent_block(self):
        rows = source.select([self.past_old, self.past_new, self.next_soon], limit=1)
        self.assertEqual([item.id for item in rows], ["past-new", "next-soon"])

    def test_rows_without_a_usable_net_are_ignored(self):
        broken = make_launch(id="broken", net="", net_epoch=0)
        self.assertEqual(source.select([broken, self.next_soon]), [self.next_soon])

    def test_empty_input_is_empty_output(self):
        self.assertEqual(source.select([], limit=3), [])


class FetchRemoteTests(unittest.TestCase):
    """The two endpoints merged, deduplicated, and failure-tolerant."""

    def _fake(self, previous, upcoming):
        def endpoint(url, limit, timeout):
            if url == source.API_PREVIOUS:
                if isinstance(previous, Exception):
                    raise previous
                return previous
            if isinstance(upcoming, Exception):
                raise upcoming
            return upcoming

        return endpoint

    def test_merges_both_endpoints_newest_first(self):
        older = make_launch(id="older", minutes_from_now=-600)
        newer = make_launch(id="newer", minutes_from_now=-60)
        ahead = make_launch(id="ahead", minutes_from_now=600)
        with mock.patch.object(
            source, "_fetch_endpoint", side_effect=self._fake([older], [ahead, newer])
        ):
            rows = source.fetch_remote()
        self.assertEqual([item.id for item in rows], ["ahead", "newer", "older"])

    def test_duplicate_ids_collapse_and_the_first_endpoint_wins(self):
        # LL2 keeps a flown launch in /upcoming/ for a while, so the same record
        # arrives twice with different statuses. /previous/ is read first.
        from_prev = make_launch(id="dup", status_name="Success", minutes_from_now=-30)
        from_upcoming = make_launch(id="dup", status_name="Go", minutes_from_now=-30)
        with mock.patch.object(
            source, "_fetch_endpoint", side_effect=self._fake([from_prev], [from_upcoming])
        ):
            rows = source.fetch_remote()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].status_name, "Success")

    def test_one_failing_endpoint_still_returns_the_other(self):
        good = make_launch(id="good", minutes_from_now=-30)
        failure = urllib.error.URLError("boom")
        with mock.patch.object(
            source, "_fetch_endpoint", side_effect=self._fake([good], failure)
        ):
            rows = source.fetch_remote()
        self.assertEqual([item.id for item in rows], ["good"])

    def test_both_endpoints_failing_raises(self):
        failure = urllib.error.URLError("boom")
        with mock.patch.object(
            source, "_fetch_endpoint", side_effect=self._fake(failure, failure)
        ):
            with self.assertRaises(urllib.error.URLError):
                source.fetch_remote()

    def test_records_without_a_net_are_skipped_by_the_parser(self):
        self.assertIsNone(source._normalise({"net": None, "id": "x"}))


class CacheTestCase(unittest.TestCase):
    """Each test gets its own XDG_CACHE_HOME so the real cache is untouched."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self._tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path = source.cache_path()

    def set_fetched_at(self, when: datetime) -> None:
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        payload["fetched_at"] = when.astimezone(timezone.utc).isoformat()
        self.path.write_text(json.dumps(payload), encoding="utf-8")


class CacheTests(CacheTestCase):
    def test_round_trip_preserves_fields(self):
        launch = make_launch(id="abc", provider_country="US")
        source.write_cache([launch])
        rows, fetched_at = source.read_cache()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].id, "abc")
        self.assertEqual(rows[0].net, launch.net)
        self.assertIsNotNone(fetched_at)

    def test_derived_display_keys_do_not_break_rehydration(self):
        # to_dict() adds exact/flag/countdown/... which are not dataclass
        # fields; reading them back must not raise TypeError.
        launch = make_launch()
        payload = launch.to_dict()
        for key in ("exact", "flag", "countdown", "elapsed", "outcome", "oslo_date"):
            self.assertIn(key, payload)
        source.write_cache([launch])
        rows, _ = source.read_cache()
        self.assertEqual(rows[0].id, launch.id)

    def test_missing_file_reads_as_empty(self):
        self.assertEqual(source.read_cache(), ([], None))

    def test_corrupt_file_reads_as_empty(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(source.read_cache(), ([], None))

    def test_entries_without_a_net_or_with_unknown_fields_are_skipped(self):
        payload = {
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "launches": [
                {"id": "no-net", "name": "x"},
                {"id": "unknown", "name": "x", "net": "2026-12-05T22:00:00Z", "zzz": 1},
                make_launch(id="keeper").to_dict(),
            ],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        rows, _ = source.read_cache()
        self.assertEqual([item.id for item in rows], ["keeper"])

    def test_write_creates_the_directory(self):
        self.assertFalse(self.path.parent.exists())
        source.write_cache([make_launch()])
        self.assertTrue(self.path.exists())


class UpdatedLabelTests(CacheTestCase):
    def test_empty_without_a_cache(self):
        self.assertEqual(source.updated_label(), "")

    def test_reports_the_fetch_time_in_oslo_not_now(self):
        # The stamp must describe the snapshot, so a cache fetched this morning
        # still reads this morning even though the panel re-runs every 30s.
        fetched = datetime.now(timezone.utc) - timedelta(hours=3)
        source.write_cache([make_launch(minutes_from_now=-900)])
        self.set_fetched_at(fetched)
        expected = fetched.astimezone(oslo_tz()).strftime("%H:%M")
        self.assertEqual(source.updated_label(), expected)
        self.assertNotEqual(
            source.updated_label(),
            datetime.now(timezone.utc).astimezone(oslo_tz()).strftime("%H:%M"),
        )

    def test_age_reflects_the_fetch_time(self):
        source.write_cache([make_launch()])
        self.set_fetched_at(datetime.now(timezone.utc) - timedelta(minutes=42))
        self.assertAlmostEqual(source.cache_age_seconds(), 42 * 60, delta=60)


class GetLaunchesTests(CacheTestCase):
    def setUp(self):
        super().setUp()
        self.launches = [make_launch(id=f"l{i}", minutes_from_now=-i * 60) for i in range(1, 5)]

    def test_fresh_cache_is_used_without_touching_the_network(self):
        source.write_cache(self.launches)
        with mock.patch.object(source, "fetch_remote") as fetch:
            rows, stale, error = source.get_launches(limit=3, ttl=7200)
        fetch.assert_not_called()
        self.assertEqual(len(rows), 3)
        self.assertFalse(stale)
        self.assertIsNone(error)

    def test_expired_cache_triggers_a_fetch(self):
        source.write_cache(self.launches)
        self.set_fetched_at(datetime.now(timezone.utc) - timedelta(hours=5))
        with mock.patch.object(source, "fetch_remote", return_value=self.launches) as fetch:
            source.get_launches(limit=3, ttl=7200)
        fetch.assert_called_once()

    def test_force_bypasses_a_fresh_cache(self):
        source.write_cache(self.launches)
        with mock.patch.object(source, "fetch_remote", return_value=self.launches) as fetch:
            source.get_launches(limit=3, ttl=7200, force=True)
        fetch.assert_called_once()

    def test_offline_never_fetches(self):
        source.write_cache(self.launches)
        with mock.patch.object(source, "fetch_remote") as fetch:
            rows, stale, error = source.get_launches(limit=3, offline=True)
        fetch.assert_not_called()
        self.assertEqual(len(rows), 3)
        self.assertFalse(stale)
        self.assertIsNone(error)

    def test_offline_without_a_cache_reports_it(self):
        rows, stale, error = source.get_launches(offline=True)
        self.assertEqual((rows, stale), ([], False))
        self.assertIn("Offline", error)

    def test_rate_limit_falls_back_to_the_cache_and_marks_it_stale(self):
        source.write_cache(self.launches)
        limited = http_error("url", 429, "Too Many Requests")
        with mock.patch.object(source, "fetch_remote", side_effect=limited):
            rows, stale, error = source.get_launches(limit=3, ttl=7200, force=True)
        self.assertEqual(len(rows), 3)
        self.assertTrue(stale)
        self.assertIn("Rate limited", error)

    def test_network_failure_without_a_cache_reports_the_error(self):
        failure = urllib.error.URLError("no route")
        with mock.patch.object(source, "fetch_remote", side_effect=failure):
            rows, stale, error = source.get_launches(limit=3)
        self.assertEqual(rows, [])
        self.assertFalse(stale)
        self.assertIn("Request failed", error)

    def test_empty_fetch_does_not_overwrite_a_good_cache(self):
        source.write_cache(self.launches)
        self.set_fetched_at(datetime.now(timezone.utc) - timedelta(hours=5))
        with mock.patch.object(source, "fetch_remote", return_value=[]):
            rows, stale, error = source.get_launches(limit=3)
        self.assertEqual(len(rows), 3)
        self.assertTrue(stale)
        self.assertIn("No launches returned", error)
        self.assertEqual(len(source.read_cache()[0]), len(self.launches))

    def test_a_half_failed_fetch_keeps_the_other_half_and_says_so(self):
        upcoming = make_launch(id="next", minutes_from_now=600)
        source.write_cache([*self.launches, upcoming])
        self.set_fetched_at(datetime.now(timezone.utc) - timedelta(hours=5))
        limited = http_error("url", 429, "Too Many Requests")

        def endpoint(url, limit, timeout):
            if url == source.API_UPCOMING:
                raise limited
            return self.launches

        with mock.patch.object(source, "_fetch_endpoint", side_effect=endpoint) as fetch:
            first = source.get_launches(limit=3)
            again = source.get_launches(limit=3)  # the card's next 30 s run
        for rows, stale, error in (first, again):
            self.assertIn("next", [item.id for item in rows])
            self.assertTrue(stale)
            self.assertIn("Rate limited", error)
        self.assertEqual(fetch.call_count, 2)  # one per endpoint: no hammering the 15 req/h limit

        # ...but it retries long before the two-hour TTL is up.
        self.set_fetched_at(datetime.now(timezone.utc) - timedelta(minutes=16))
        with mock.patch.object(source, "_fetch_endpoint", return_value=[upcoming]):
            _, stale, error = source.get_launches(limit=3)
        self.assertEqual((stale, error), (False, None))

    def test_successful_fetch_writes_the_cache(self):
        with mock.patch.object(source, "fetch_remote", return_value=self.launches):
            source.get_launches(limit=3)
        rows, _ = source.read_cache()
        self.assertEqual(len(rows), len(self.launches))
        self.assertNotEqual(source.updated_label(), "")


    def set_failed_at(self, seconds_ago: float) -> None:
        when = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
        path = source.failure_path()
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["failed_at"] = when.isoformat()
        path.write_text(json.dumps(payload), encoding="utf-8")

    def test_failed_attempt_is_not_retried_within_partial_retry(self):
        failure = urllib.error.URLError("boom")
        with mock.patch.object(source, "fetch_remote", side_effect=failure) as fetch:
            for _ in range(5):  # the panel's 30 s polling
                rows, stale, error = source.get_launches(limit=3)
        fetch.assert_called_once()
        self.assertEqual((rows, stale), ([], False))
        self.assertIn("Request failed", error)

    def test_failed_attempt_falls_back_to_cache_and_keeps_its_timestamp(self):
        source.write_cache(self.launches)
        self.set_fetched_at(datetime.now(timezone.utc) - timedelta(hours=5))
        before = source.read_cache()[1]
        with mock.patch.object(source, "fetch_remote", side_effect=urllib.error.URLError("boom")) as fetch:
            source.get_launches(limit=3)
            rows, stale, error = source.get_launches(limit=3)
        fetch.assert_called_once()
        self.assertEqual(len(rows), 3)
        self.assertTrue(stale)
        self.assertIn("Request failed", error)
        self.assertEqual(source.read_cache()[1], before)  # cached launches are not touched

    def test_network_is_tried_again_once_partial_retry_has_passed(self):
        with mock.patch.object(source, "fetch_remote", side_effect=urllib.error.URLError("boom")):
            source.get_launches(limit=3)
        self.set_failed_at(source.PARTIAL_RETRY + 1)
        with mock.patch.object(source, "fetch_remote", return_value=self.launches) as fetch:
            rows, stale, error = source.get_launches(limit=3)
        fetch.assert_called_once()
        self.assertEqual((stale, error), (False, None))

    def test_force_bypasses_a_recorded_failure(self):
        with mock.patch.object(source, "fetch_remote", side_effect=urllib.error.URLError("boom")):
            source.get_launches(limit=3)
        with mock.patch.object(source, "fetch_remote", return_value=self.launches) as fetch:
            source.get_launches(limit=3, force=True)
        fetch.assert_called_once()

    def test_a_successful_fetch_clears_the_recorded_failure(self):
        with mock.patch.object(source, "fetch_remote", side_effect=urllib.error.URLError("boom")):
            source.get_launches(limit=3)
        self.assertTrue(source.failure_path().exists())
        self.set_failed_at(source.PARTIAL_RETRY + 1)
        with mock.patch.object(source, "fetch_remote", return_value=self.launches):
            source.get_launches(limit=3)
        self.assertFalse(source.failure_path().exists())

    def test_empty_fetch_is_recorded_as_a_failed_attempt(self):
        with mock.patch.object(source, "fetch_remote", return_value=[]) as fetch:
            first = source.get_launches(limit=3)
            second = source.get_launches(limit=3)
        fetch.assert_called_once()
        self.assertEqual(first[2], "No launches returned")
        self.assertEqual(second[2], "No launches returned")

    def test_failure_file_lives_in_the_cache_dir(self):
        self.assertEqual(source.failure_path().parent, self.path.parent)

    def _urlopen_reading(self, body):
        """A urlopen stand-in whose response body is ``body`` (bytes, or an exception to raise on read)."""
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        if isinstance(body, Exception):
            resp.read.side_effect = body
        else:
            resp.read.return_value = body
        return mock.patch.object(source.urllib.request, "urlopen", return_value=resp)

    def test_truncated_body_falls_back_to_the_cache(self):
        source.write_cache(self.launches)
        self.set_fetched_at(datetime.now(timezone.utc) - timedelta(hours=5))
        truncated = http.client.IncompleteRead(b'{"results": [', 900)
        with self._urlopen_reading(truncated):
            rows, stale, error = source.get_launches(limit=3)
        self.assertEqual(len(rows), 3)
        self.assertTrue(stale)
        self.assertIn("Request failed", error)

    def test_truncated_body_without_a_cache_reports_instead_of_crashing(self):
        with self._urlopen_reading(http.client.IncompleteRead(b"{", 10)):
            rows, stale, error = source.get_launches(limit=3)
        self.assertEqual((rows, stale), ([], False))
        self.assertIn("Request failed", error)

    def test_undecodable_bytes_fall_back_to_the_cache(self):
        source.write_cache(self.launches)
        self.set_fetched_at(datetime.now(timezone.utc) - timedelta(hours=5))
        with self._urlopen_reading(b"\xff\xfe\xfd"):
            rows, stale, error = source.get_launches(limit=3)
        self.assertEqual(len(rows), 3)
        self.assertTrue(stale)
        self.assertIn("Request failed", error)


class CliTests(CacheTestCase):
    """The command line end to end, against a seeded cache (offline, so no network is possible)."""

    def seed(self):
        rows = [make_launch(minutes_from_now=-m, id=f"past-{m}") for m in (600, 300, 100)]
        rows += [make_launch(minutes_from_now=m, id=f"next-{m}") for m in (60, 120)]
        source.write_cache(rows)

    def run_json(self, *argv):
        import contextlib
        import io

        from launch_watch import cli

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--json", "--offline", *argv])
        self.assertEqual(code, 0)
        return json.loads(out.getvalue())

    def test_limit_reaches_the_selection_and_rows_run_oldest_first(self):
        self.seed()
        ids = [row["id"] for row in self.run_json("--limit", "1")["launches"]]
        self.assertEqual(ids, ["past-100", "next-60", "next-120"])
        ids = [row["id"] for row in self.run_json("--limit", "2")["launches"]]
        self.assertEqual(ids, ["past-300", "past-100", "next-60", "next-120"])

    def test_payload_has_what_the_card_reads(self):
        self.seed()
        data = self.run_json()
        self.assertEqual(data["timezone"], "Europe/Oslo")
        self.assertFalse(data["stale"])
        self.assertIsNone(data["error"])
        self.assertRegex(data["updated"], r"^\d\d:\d\d$")

    def test_offline_without_a_cache_reports_instead_of_crashing(self):
        data = self.run_json()
        self.assertEqual(data["launches"], [])
        self.assertIn("Offline", data["error"])

    def test_piped_output_prints_the_dashboard_once(self):
        import contextlib
        import io

        from launch_watch import cli

        self.seed()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["--offline", "--limit", "1"]), 0)
        self.assertIn("NROL-132", plain(out.getvalue()))


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.launches = [
            make_launch(id="past", minutes_from_now=-90, status_name="Success"),
            make_launch(
                id="future",
                minutes_from_now=1500,
                rocket="Ariane 62",
                name="Ariane 62 | Metop-SG B1",
            ),
        ]

    def render(self, **kwargs) -> list[str]:
        with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
            out = render_dashboard(self.launches, updated="14:21", **kwargs)
        return [line for line in plain(out).splitlines() if line.strip()]

    def test_past_rows_show_an_outcome_and_future_rows_a_countdown(self):
        lines = self.render()
        self.assertRegex(lines[0], r"launched\s*$")
        self.assertRegex(lines[1], r"T-\d")

    def test_a_launch_that_just_passed_reads_as_elapsed(self):
        launch = make_launch(
            id="today", net="2026-12-11T09:00:00Z", precision="MIN", status_name="Go"
        )
        with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
            out = plain(render_dashboard([launch], updated="14:21", now=NOON_OSLO))
        self.assertIn("T+2h 00m", out)

    def test_a_date_only_launch_today_reads_as_today(self):
        # net_precision=DAY means there is no clock to count from, so the row
        # must say "today" rather than invent a T+ value.
        launch = make_launch(
            id="dayonly", net="2026-12-11T00:00:00Z", precision="DAY", status_name="Go"
        )
        with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
            out = plain(render_dashboard([launch], updated="14:21", now=NOON_OSLO))
        self.assertIn("today", out)
        self.assertNotIn("T+", out)

    def test_updated_stamp_is_the_last_line(self):
        lines = self.render()
        self.assertEqual(lines[-1].strip(), "updated 14:21")

    def test_loading_placeholder_before_the_first_fetch(self):
        with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
            out = plain(render_dashboard(self.launches, updated=""))
        self.assertIn("loading…", out)

    def test_lines_fit_the_normal_and_hud_widths(self):
        for hud, limit in ((False, 68), (True, 52)):
            with self.subTest(hud=hud):
                with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
                    out = plain(render_dashboard(self.launches, hud=hud, updated="14:21"))
                self.assertLessEqual(max(len(line) for line in out.splitlines()), limit)

    def test_error_and_stale_markers_are_shown(self):
        with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
            out = plain(
                render_dashboard(
                    self.launches, updated="14:21", stale=True, error="HTTP 500"
                )
            )
        self.assertIn("stale snapshot", out)
        self.assertIn("✗ HTTP 500", out)

    def test_empty_list_renders_a_placeholder(self):
        with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
            out = plain(render_dashboard([], updated="14:21"))
        self.assertIn("No launches yet", out)

    def test_long_labels_are_elided_not_wrapped(self):
        launch = make_launch(
            id="long",
            minutes_from_now=600,
            name="Falcon 9 Block 5 | A mission name that is far too long to fit",
        )
        with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
            out = plain(render_dashboard([launch], updated="14:21"))
        self.assertEqual(len(out.splitlines()), 2)  # row + updated
        self.assertIn("…", out)


class ToDictTests(unittest.TestCase):
    def test_display_fields_are_included_for_the_json_consumer(self):
        payload = make_launch(provider_country="US").to_dict()
        for key in (
            "id",
            "net",
            "net_epoch",
            "flag",
            "short_rocket",
            "mission",
            "oslo_date",
            "oslo_clock",
            "oslo_label",
            "exact",
            "outcome",
            "countdown",
            "elapsed",
        ):
            self.assertIn(key, payload)

    def test_countdown_is_present_only_as_a_string(self):
        payload = make_launch(minutes_from_now=600).to_dict()
        self.assertRegex(payload["countdown"], r"^T-\d")


if __name__ == "__main__":
    unittest.main()
