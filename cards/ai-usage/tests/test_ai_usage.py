"""Unit tests for ai-usage models, local parsers, and rendering."""

from __future__ import annotations

import json
import os
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from ai_usage.models import (
    ProviderUsage,
    QuotaWindow,
    clamp_pct,
    format_reset,
    format_window_duration,
)
from ai_usage.providers import agy, codex, freebuff, grok
from ai_usage.render import render_dashboard


class ModelsTests(unittest.TestCase):
    def test_format_reset_countdown_and_clock(self) -> None:
        now = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
        target = "2026-12-06T12:30:00Z"
        countdown, clock = format_reset(target, now=now)
        self.assertEqual(countdown, "2h 30m")
        self.assertTrue(len(clock) > 0)

    def test_format_reset_days(self) -> None:
        now = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
        target = "2026-12-08T13:00:00Z"
        countdown, _ = format_reset(target, now=now)
        self.assertEqual(countdown, "2d 3h")

    def test_window_duration(self) -> None:
        self.assertEqual(format_window_duration(18000), "5h")
        self.assertEqual(format_window_duration(604800), "7d")
        self.assertEqual(format_window_duration(2592000), "30d")

    def test_clamp_pct(self) -> None:
        self.assertEqual(clamp_pct(-5), 0.0)
        self.assertEqual(clamp_pct(104.2), 100.0)
        self.assertEqual(clamp_pct(49.44), 49.4)


# A real line from ~/.grok/logs/unified.jsonl (grok 1.0.106), verbatim.
GROK_BILLING_LINE = (
    '{"ts":"2026-12-11T12:06:08.642Z","src":"shell","pid":106110,"ver":"1.0.106","lvl":"info",'
    '"msg":"billing: fetched credits config","ctx":{"config":{"creditUsagePercent":28.0,'
    '"currentPeriod":{"type":"USAGE_PERIOD_TYPE_WEEKLY","start":"2026-12-08T05:10:21.794+00:00",'
    '"end":"2026-12-15T05:10:21.794+00:00"},"prepaidBalance":{"val":49},"isUnifiedBillingUser":true,'
    '"billingPeriodStart":"2026-12-08T05:10:21.794+00:00","billingPeriodEnd":"2026-12-15T05:10:21.794+00:00",'
    '"historyLen":0},"onDemandEnabled":null,"subscriptionTier":"SuperGrok"}}'
)


class GrokTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "logs").mkdir()
        env = mock.patch.dict("os.environ", {"FULCRUM_GROK_METER_DIR": str(self.root), "GROK_HOME": str(self.root)})
        env.start()
        self.addCleanup(env.stop)

    def test_a_billing_line_far_from_the_end_of_the_log_is_still_found(self) -> None:
        filler = ('{"msg":"inference_done","pad":"' + "x" * 1000 + '"}\n') * 1500
        (self.root / "logs" / "unified.jsonl").write_text(GROK_BILLING_LINE + "\n" + filler, encoding="utf-8")
        self.assertEqual(grok.fetch().windows[0].used_pct, 28.0)

    def test_a_reading_without_a_timestamp_is_not_dated_now(self) -> None:
        # Invented: a meter file whose plan lacks fetchedAt. updatedAt is when the hook ran, not the billing read.
        (self.root / "latest.json").write_text(
            json.dumps({"plan": {"usedPct": 10, "leftPct": 90}, "updatedAt": "2026-12-13T08:08:08Z"}), encoding="utf-8")
        self.assertEqual(grok.fetch().fetched_at, "")


class ProvidersTests(unittest.TestCase):
    def test_grok_reads_meter_and_prefers_newer_log(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            meter_dir = root / "meter"
            grok_dir = root / "grok"
            (grok_dir / "logs").mkdir(parents=True)
            meter_dir.mkdir(parents=True)

            (meter_dir / "latest.json").write_text(
                json.dumps(
                    {
                        "plan": {
                            "tier": "SuperGrok",
                            "usedPct": 23,
                            "leftPct": 77,
                            "periodType": "weekly",
                            "periodEnd": "2026-12-15T05:10:21Z",
                            "fetchedAt": "2026-12-11T10:00:00Z",
                        }
                    }
                ),
                encoding="utf-8",
            )
            (grok_dir / "logs" / "unified.jsonl").write_text(GROK_BILLING_LINE + "\n", encoding="utf-8")

            with mock.patch.dict(
                "os.environ",
                {"FULCRUM_GROK_METER_DIR": str(meter_dir), "GROK_HOME": str(grok_dir)},
            ):
                res = grok.fetch()

            self.assertEqual(res.provider, "grok")
            self.assertEqual(res.plan, "SuperGrok")
            self.assertEqual(res.source, "grok-log")
            self.assertEqual(res.windows[0].remaining_pct, 72.0)
            self.assertEqual(res.windows[0].label, "weekly plan")
            self.assertEqual(res.windows[0].resets_at, "2026-12-15T05:10:21.794+00:00")
            self.assertEqual(res.fetched_at, "2026-12-11T12:06:08.642Z")
            # the unit is unverified, so the number is passed on as logged and not shown as money
            self.assertEqual(res.extra, {"prepaid_balance_raw": 49})
            self.assertNotIn("prepaid", render_dashboard([res]))

    def test_codex_local_session_fallback(self) -> None:
        with TemporaryDirectory() as tmp:
            codex_dir = Path(tmp) / ".codex"
            sess_dir = codex_dir / "sessions" / "2026" / "12" / "06"
            sess_dir.mkdir(parents=True)
            (sess_dir / "rollout-1.jsonl").write_text(
                json.dumps(
                    {
                        "type": "event_msg",
                        "payload": {
                            "rate_limits": {
                                "plan_type": "free",
                                "primary": {
                                    "used_percent": 3.0,
                                    "window_minutes": 43200,
                                    "resets_at": 1799138855,
                                },
                            }
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with mock.patch.dict("os.environ", {"CODEX_HOME": str(codex_dir)}):
                res = codex.fetch(offline=True)

            self.assertEqual(res.provider, "codex")
            self.assertEqual(res.plan, "free")
            self.assertEqual(res.windows[0].remaining_pct, 97.0)
            self.assertEqual(res.windows[0].window_label, "30d")

    def test_codex_fallback_after_an_api_failure_is_marked_stale(self) -> None:
        line = {"payload": {"rate_limits": {"primary": {"used_percent": 3.0, "window_minutes": 300}}}}
        with TemporaryDirectory() as tmp:
            sessions = Path(tmp) / "sessions"
            sessions.mkdir()
            (sessions / "rollout-1.jsonl").write_text(json.dumps(line), encoding="utf-8")
            os.utime(sessions / "rollout-1.jsonl", (1_700_000_000, 1_700_000_000))
            (Path(tmp) / "auth.json").write_text(json.dumps({"tokens": {"access_token": "t"}}), encoding="utf-8")
            expired = urllib.error.HTTPError("u", 401, "expired", None, None)
            with mock.patch.dict("os.environ", {"CODEX_HOME": tmp}), \
                    mock.patch("urllib.request.urlopen", side_effect=expired):
                res = codex.fetch()
                (Path(tmp) / "auth.json").unlink()
                no_login = codex.fetch()
        self.assertFalse(no_login.stale)  # the log is the designed source without a token
        self.assertTrue(res.stale)
        self.assertIsNone(res.error)
        self.assertIn("401", res.extra["api_fallback_reason"])
        self.assertTrue(res.fetched_at.startswith("2023-11-14"), res.fetched_at)  # the log's age, not now

    def test_codex_and_freebuff_answers_without_figures_are_errors(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'{"rate_limit": null}'  # invented shape
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "auth.json").write_text(json.dumps({"tokens": {"access_token": "t"}}), encoding="utf-8")
            with mock.patch.dict("os.environ", {"CODEX_HOME": tmp}), \
                    mock.patch("urllib.request.urlopen", return_value=response):
                self.assertIn("No quota windows", codex.fetch().error)
        response.__enter__.return_value.read.return_value = b"{}"
        with mock.patch.object(freebuff, "_load_token", return_value="tok"), \
                mock.patch("urllib.request.urlopen", return_value=response):
            self.assertIn("No freebucks", freebuff.fetch().error)

    def test_agy_parses_json_output(self) -> None:
        sample = {
            "status": "SUCCESS",
            "command": {
                "name": "usage",
                "data": {
                    "groups": [
                        {
                            "name": "Gemini Models",
                            "buckets": [
                                {
                                    "window": "weekly",
                                    "remaining_fraction": 0.95,
                                    "reset_time": "2026-12-13T09:43:40Z",
                                }
                            ],
                        }
                    ]
                },
            },
        }
        fake_proc = mock.Mock(returncode=0, stdout=json.dumps(sample), stderr="")
        with mock.patch("ai_usage.providers.agy._find_agy", return_value="/usr/bin/agy"):
            with mock.patch("subprocess.run", return_value=fake_proc):
                res = agy.fetch()

        self.assertIsNone(res.error)
        self.assertEqual(res.windows[0].remaining_pct, 95.0)
        self.assertEqual(res.windows[0].label, "Gemini (weekly)")


class FreebuffTests(unittest.TestCase):
    SESSION = {
        "freebucks": {"balance": 110, "wallet": {"balance": 5},
                      "daily": {"limit": 105, "spent": 21, "remaining": 84, "resetAt": "2026-12-06T23:00:00.000Z"}},
        "freeWindows": {"dayUsed": 1, "dayLimit": 5, "weekUsed": 0, "weekLimit": 14, "monthUsed": 10,
                        "monthLimit": 40, "dayResetAt": "2026-12-07T08:00:00.000Z",
                        "monthResetAt": "2027-01-01T08:00:00.000Z"},
        "rateLimitsByModel": {
            "a": {"poolLabel": "Premium", "limit": 5, "recentCount": 1, "windowHours": 24, "resetAt": "2026-12-07T08:00:00.000Z"},
            "b": {"poolLabel": "Premium", "limit": 5, "recentCount": 3, "windowHours": 24, "resetAt": "2026-12-07T08:00:00.000Z"},
        },
        "subscription": {"tierId": None},
    }

    def test_parse_session(self) -> None:
        windows, extra, plan = freebuff.parse_session(self.SESSION)
        by_label = {w.label: w for w in windows}
        self.assertEqual(plan, "free")
        self.assertEqual(extra, {"freebucks": 84, "freebucks_wallet": 5})  # daily remainder, wallet apart
        self.assertEqual(list(by_label), ["daily freebucks"])  # one line; the other windows are not shown
        self.assertEqual(by_label["daily freebucks"].remaining_pct, 80.0)
        self.assertEqual(by_label["daily freebucks"].resets_at, "2026-12-06T23:00:00.000Z")

    def test_parse_session_tolerates_missing_parts(self) -> None:
        windows, extra, plan = freebuff.parse_session({})
        self.assertEqual((windows, extra, plan), ([], {}, "free"))

    def test_fetch_without_login(self) -> None:
        with mock.patch.object(freebuff, "_load_token", return_value=None):
            result = freebuff.fetch()
        self.assertIn("Not logged in", result.error)

    def test_fetch_reads_the_session_endpoint(self) -> None:
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(FreebuffTests.SESSION).encode()

        with mock.patch.object(freebuff, "_load_token", return_value="tok"), \
                mock.patch("urllib.request.urlopen", return_value=Response()) as opened:
            result = freebuff.fetch()
        request = opened.call_args[0][0]
        self.assertEqual(request.get_header("Authorization"), "Bearer tok")
        self.assertIsNone(result.error)
        self.assertEqual(result.extra["freebucks"], 84)


class RenderTests(unittest.TestCase):
    def test_render_standard_and_hud(self) -> None:
        items = [
            ProviderUsage(
                provider="claude",
                display_name="Claude",
                plan="max",
                windows=[
                    QuotaWindow(
                        label="5h session",
                        used_pct=51.0,
                        remaining_pct=49.0,
                        resets_at="2026-12-06T12:30:00Z",
                    )
                ],
            )
        ]
        full = render_dashboard(items, hud=False, live=True)
        hud = render_dashboard(items, hud=True, live=True)
        self.assertIn("Claude", full)
        self.assertIn("49.0%", full)
        self.assertIn("AI USAGE", hud)


    def test_an_expired_window_shows_no_percentage(self) -> None:
        item = ProviderUsage(
            provider="grok", display_name="Grok", as_of="as of Fri 13:06",
            windows=[QuotaWindow(label="weekly plan", used_pct=28.0, remaining_pct=72.0, expired=True)],
        )
        for hud in (False, True):
            out = render_dashboard([item], hud=hud)
            self.assertNotIn("72", out)
            self.assertIn("reset since last reading", out)
            self.assertIn("as of Fri 13:06", out)


if __name__ == "__main__":
    unittest.main()
