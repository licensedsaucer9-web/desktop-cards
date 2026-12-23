"""The parts that decide what the card shows when things go wrong: the disk cache, the TTL skip, the stale fallback,
the Claude provider's HTTP handling and the command line."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from ai_usage import cache, cli, providers
from ai_usage.models import ProviderUsage, QuotaWindow
from ai_usage.providers import claude


def iso(seconds_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


def good(name: str, seconds_ago: float = 0, used: float = 40.0) -> ProviderUsage:
    return ProviderUsage(
        provider=name,
        display_name=name.title(),
        windows=[QuotaWindow(label="5h", used_pct=used, remaining_pct=100 - used)],
        fetched_at=iso(seconds_ago),
    )


def failed(name: str, why: str = "boom") -> ProviderUsage:
    return ProviderUsage(provider=name, display_name=name.title(), error=why)


def http_error(url: str, code: int, msg: str) -> urllib.error.HTTPError:
    """An HTTPError whose body is already closed, so dropping it does not raise a ResourceWarning."""
    error = urllib.error.HTTPError(url, code, msg, {}, io.BytesIO())
    error.close()
    return error


class IsolatedCache(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)


class CacheTests(IsolatedCache):
    def test_round_trip(self) -> None:
        cache.save_cache({"claude": good("claude", used=12.5)})
        loaded = cache.load_cache()
        self.assertEqual(loaded["claude"].windows[0].used_pct, 12.5)
        self.assertEqual(cache.cache_path(), self.dir / "ai-usage" / "cache.json")

    def test_missing_file_is_empty(self) -> None:
        self.assertEqual(cache.load_cache(), {})

    def test_corrupt_or_wrongly_shaped_files_are_empty_not_a_crash(self) -> None:
        path = cache.cache_path()
        path.parent.mkdir(parents=True)
        for text in ("{not json", "[1, 2]", '"text"', ""):
            path.write_text(text)
            self.assertEqual(cache.load_cache(), {}, text)

    def test_one_bad_entry_does_not_lose_the_others(self) -> None:
        path = cache.cache_path()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"claude": good("claude").to_dict(), "codex": "garbage", "grok": {"windows": 5}}))
        self.assertEqual(list(cache.load_cache()), ["claude"])

    def test_save_is_atomic_and_leaves_no_temp_file(self) -> None:
        cache.save_cache({"claude": good("claude")})
        self.assertEqual([p.name for p in cache.cache_path().parent.iterdir()], ["cache.json"])

    def test_unwritable_cache_is_ignored(self) -> None:
        with mock.patch.object(Path, "mkdir", side_effect=PermissionError):
            cache.save_cache({"claude": good("claude")})  # must not raise

    def test_age(self) -> None:
        now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
        entry = ProviderUsage(provider="x", display_name="X", fetched_at="2026-12-06T11:59:00+00:00")
        self.assertEqual(cache.age_seconds(entry, now), 60.0)
        self.assertIsNone(cache.age_seconds(ProviderUsage(provider="x", display_name="X", fetched_at="soon"), now))
        future = ProviderUsage(provider="x", display_name="X", fetched_at="2026-12-06T13:00:00+00:00")
        self.assertEqual(cache.age_seconds(future, now), 0.0)  # clock skew never gives a negative age


class FetchAllTests(IsolatedCache):
    def setUp(self) -> None:
        super().setUp()
        self.calls: list[str] = []
        self.outcome: dict[str, object] = {}

        def make(name: str):
            def fetch(offline: bool) -> ProviderUsage:
                self.calls.append(name)
                result = self.outcome[name]
                if isinstance(result, Exception):
                    raise result
                return result  # type: ignore[return-value]
            return fetch

        table = {name: (make(name), 30) for name in ("claude", "codex")}
        patcher = mock.patch.dict(providers.PROVIDERS, table, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_fresh_cache_entry_is_served_without_fetching(self) -> None:
        cache.save_cache({"claude": good("claude", seconds_ago=5, used=11)})
        self.outcome["codex"] = good("codex")
        items = providers.fetch_all()
        self.assertEqual(self.calls, ["codex"])
        self.assertEqual({i.provider: i.windows[0].used_pct for i in items}, {"claude": 11, "codex": 40.0})

    def test_an_expired_entry_is_fetched_again(self) -> None:
        cache.save_cache({"claude": good("claude", seconds_ago=3600, used=11)})
        self.outcome["claude"] = good("claude", used=77)
        [item] = providers.fetch_all(["claude"])
        self.assertEqual(item.windows[0].used_pct, 77)
        self.assertEqual(cache.load_cache()["claude"].windows[0].used_pct, 77)

    def test_force_bypasses_the_ttl(self) -> None:
        cache.save_cache({"claude": good("claude", seconds_ago=1)})
        self.outcome["claude"] = good("claude", used=99)
        [item] = providers.fetch_all(["claude"], force=True)
        self.assertEqual(item.windows[0].used_pct, 99)

    def test_a_cached_error_is_never_served_as_fresh(self) -> None:
        entry = good("claude", seconds_ago=1)
        entry.error = "old failure"
        cache.save_cache({"claude": entry})
        self.outcome["claude"] = good("claude", used=5)
        [item] = providers.fetch_all(["claude"])
        self.assertEqual(self.calls, ["claude"])
        self.assertIsNone(item.error)

    def test_failure_falls_back_to_the_stale_snapshot_and_says_why(self) -> None:
        cache.save_cache({"claude": good("claude", seconds_ago=3600, used=33)})
        self.outcome["claude"] = failed("claude", "HTTP 500")
        [item] = providers.fetch_all(["claude"])
        self.assertTrue(item.stale)
        self.assertIsNone(item.error)
        self.assertEqual(item.windows[0].used_pct, 33)
        self.assertEqual(item.extra["last_error"], "HTTP 500")

    def test_failure_without_a_snapshot_is_reported(self) -> None:
        self.outcome["claude"] = failed("claude", "no token")
        [item] = providers.fetch_all(["claude"])
        self.assertEqual(item.error, "no token")
        self.assertFalse(item.stale)

    def test_a_crashing_provider_becomes_an_error_row_and_the_others_still_run(self) -> None:
        self.outcome["claude"] = RuntimeError("kaboom")
        self.outcome["codex"] = good("codex")
        items = {i.provider: i for i in providers.fetch_all()}
        self.assertIn("kaboom", items["claude"].error)
        self.assertIsNone(items["codex"].error)

    def test_errors_and_stale_copies_never_overwrite_the_good_snapshot(self) -> None:
        cache.save_cache({"claude": good("claude", seconds_ago=3600, used=33)})
        self.outcome["claude"] = failed("claude")
        providers.fetch_all(["claude"])
        saved = cache.load_cache()["claude"]
        self.assertEqual(saved.windows[0].used_pct, 33)
        self.assertFalse(saved.stale)
        self.assertIsNone(saved.error)

    def test_a_failing_provider_is_not_retried_on_every_tick(self) -> None:
        self.outcome["claude"] = failed("claude", "HTTP 429")
        for _ in range(3):
            [item] = providers.fetch_all(["claude"])
            self.assertEqual(item.error, "HTTP 429")  # still reported, never turned into data
        self.assertEqual(self.calls, ["claude"])

    def test_the_backoff_still_serves_the_good_snapshot_as_stale(self) -> None:
        cache.save_cache({"claude": good("claude", seconds_ago=3600, used=33)})
        self.outcome["claude"] = failed("claude", "HTTP 500")
        providers.fetch_all(["claude"])
        [item] = providers.fetch_all(["claude"])
        self.assertEqual(self.calls, ["claude"])
        self.assertEqual((item.stale, item.windows[0].used_pct, item.extra["last_error"]), (True, 33, "HTTP 500"))

    def test_the_backoff_ends_and_force_skips_it(self) -> None:
        self.outcome["claude"] = failed("claude")
        providers.fetch_all(["claude"])
        providers.fetch_all(["claude"], force=True)
        self.assertEqual(len(self.calls), 2)
        later = datetime.now(timezone.utc) + timedelta(seconds=providers.FAILURE_BACKOFF_SECONDS + 1)
        with mock.patch.object(providers, "_now", return_value=later):
            providers.fetch_all(["claude"])
        self.assertEqual(len(self.calls), 3)

    def test_success_clears_the_failure(self) -> None:
        self.outcome["claude"] = failed("claude")
        providers.fetch_all(["claude"])
        self.outcome["claude"] = good("claude")
        providers.fetch_all(["claude"], force=True)
        self.assertEqual(cache.load_failures(), {})

    def test_an_offline_run_does_not_delay_the_next_online_one(self) -> None:
        self.outcome["claude"] = failed("claude", "Offline mode")
        providers.fetch_all(["claude"], offline=True)
        providers.fetch_all(["claude"])
        self.assertEqual(len(self.calls), 2)

    def test_a_stale_local_fallback_backs_off_and_never_replaces_a_newer_snapshot(self) -> None:
        cache.save_cache({"codex": good("codex", seconds_ago=60, used=50)})
        older = good("codex", seconds_ago=86400, used=3)
        older.stale = True
        older.extra["api_fallback_reason"] = "HTTP 401"
        self.outcome["codex"] = older
        for _ in range(2):
            [item] = providers.fetch_all(["codex"])
            self.assertEqual((item.stale, item.windows[0].used_pct), (True, 50))
        self.assertEqual(self.calls, ["codex"])

    def test_an_offline_reading_never_replaces_a_newer_snapshot(self) -> None:
        cache.save_cache({"codex": good("codex", seconds_ago=120, used=90)})
        self.outcome["codex"] = good("codex", seconds_ago=3 * 86400, used=5)
        [item] = providers.fetch_all(["codex"], offline=True)
        self.assertEqual(item.windows[0].used_pct, 90)
        self.assertEqual(cache.load_cache()["codex"].windows[0].used_pct, 90)

    def test_unknown_names_are_ignored_and_order_follows_the_request(self) -> None:
        self.outcome.update(claude=good("claude"), codex=good("codex"))
        items = providers.fetch_all(["codex", "nope", "claude"])
        self.assertEqual([i.provider for i in items], ["codex", "claude"])

    def test_offline_is_passed_to_the_provider(self) -> None:
        seen = []
        table = {"claude": (lambda offline: seen.append(offline) or good("claude"), 30)}
        with mock.patch.dict(providers.PROVIDERS, table, clear=True):
            providers.fetch_all(offline=True)
        self.assertEqual(seen, [True])


class AgeTests(unittest.TestCase):
    """What a reader is told about old readings. `now` is fixed: Sunday 2026-12-13 12:00 UTC."""

    NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)

    def entry(self, fetched_at: str, resets_at: str | None = None) -> ProviderUsage:
        item = good("grok")
        item.fetched_at = fetched_at
        item.windows[0].resets_at = resets_at
        providers.annotate_age(item, now=self.NOW)
        return item

    def local(self, iso_time: str, fmt: str) -> str:
        return datetime.fromisoformat(iso_time).astimezone().strftime(fmt)

    def test_a_recent_reading_needs_no_label(self) -> None:
        self.assertEqual(self.entry("2026-12-13T11:55:00+00:00").as_of, "")

    def test_an_old_reading_says_when_it_was_taken(self) -> None:
        taken = "2026-12-11T12:06:00+00:00"
        self.assertEqual(self.entry(taken).as_of, "as of " + self.local(taken, "%a %H:%M"))
        older = "2026-11-20T12:06:00+00:00"
        self.assertEqual(self.entry(older).as_of, "as of " + self.local(older, "%-d %b"))
        self.assertEqual(self.entry("").as_of, "age unknown")

    def test_a_window_that_reset_after_the_reading_is_expired(self) -> None:
        item = self.entry("2026-12-11T12:00:00+00:00", resets_at="2026-12-12T05:00:00+00:00")
        self.assertTrue(item.windows[0].expired)

    def test_a_window_is_not_expired_before_its_reset_or_when_read_after_it(self) -> None:
        self.assertFalse(self.entry("2026-12-11T12:00:00+00:00", "2026-12-15T05:00:00+00:00").windows[0].expired)
        self.assertFalse(self.entry("2026-12-13T11:59:00+00:00", "2026-12-13T11:00:00+00:00").windows[0].expired)
        self.assertFalse(self.entry("2026-12-11T12:00:00+00:00", None).windows[0].expired)

    def test_fetch_all_labels_its_results_but_not_the_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
            old = good("grok", seconds_ago=3 * 86400)
            old.windows[0].resets_at = iso(86400)
            with mock.patch.dict(providers.PROVIDERS, {"grok": (lambda offline: old, 10)}, clear=True):
                [item] = providers.fetch_all()
            saved = cache.load_cache()["grok"]
        self.assertTrue(item.as_of.startswith("as of "))
        self.assertTrue(item.windows[0].expired)
        self.assertEqual((saved.as_of, saved.windows[0].expired), ("", False))


class ClaudeProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def credentials(self, token: str | None = "tok", plan: str = "max") -> None:
        (self.home / ".credentials.json").write_text(
            json.dumps({"claudeAiOauth": {"accessToken": token, "subscriptionType": plan}}))

    @staticmethod
    def respond(payload: dict):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *exc): return False
            def read(self): return json.dumps(payload).encode()
        return mock.patch("urllib.request.urlopen", return_value=Response())

    def test_no_credentials_file(self) -> None:
        self.assertIn("No OAuth token", claude.fetch().error)

    def test_unreadable_credentials(self) -> None:
        (self.home / ".credentials.json").write_text("{nope")
        self.assertIn("Credentials error", claude.fetch().error)

    def test_offline_never_touches_the_network(self) -> None:
        self.credentials()
        with mock.patch("urllib.request.urlopen") as urlopen:
            result = claude.fetch(offline=True)
        urlopen.assert_not_called()
        self.assertIn("Offline", result.error)
        self.assertEqual(result.plan, "max")

    def test_parses_windows_and_prefers_the_precise_figure(self) -> None:
        self.credentials()
        payload = {
            "five_hour": {"utilization": 10, "utilization_precise": 12.34, "resets_at": "2026-12-06T15:00:00Z"},
            "seven_day": {"utilization": 250},                      # over 100 is clamped
            "seven_day_opus": {"resets_at": "2026-12-07T00:00:00Z"},  # no figure: skipped
            "seven_day_sonnet": "unexpected",                        # wrong type: skipped
            "extra_usage": {"is_enabled": True, "used_credits": 5, "monthly_limit": 50},
        }
        with self.respond(payload) as urlopen:
            result = claude.fetch()
        request = urlopen.call_args[0][0]
        self.assertEqual(request.get_header("Authorization"), "Bearer tok")
        self.assertIsNone(result.error)
        self.assertEqual([w.label for w in result.windows], ["5h session", "7d weekly"])
        self.assertEqual(result.windows[0].used_pct, 12.3)
        self.assertEqual(result.windows[0].remaining_pct, 87.7)
        self.assertEqual(result.windows[1].used_pct, 100.0)
        self.assertEqual(result.windows[1].remaining_pct, 0.0)
        self.assertEqual(result.extra, {"extra_usage_used": 5, "extra_usage_limit": 50})

    def test_extra_usage_only_when_enabled(self) -> None:
        self.credentials()
        with self.respond({"extra_usage": {"is_enabled": False, "used_credits": 5}}):
            self.assertEqual(claude.fetch().extra, {})

    def test_http_errors_and_network_errors_become_error_rows(self) -> None:
        self.credentials()
        http = http_error("u", 429, "slow down")
        with mock.patch("urllib.request.urlopen", side_effect=http):
            self.assertEqual(claude.fetch().error, "HTTP 429 from Anthropic usage API")
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
            self.assertIn("Request failed", claude.fetch().error)
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            self.assertIn("Request failed", claude.fetch().error)

    def test_an_answer_without_any_window_is_an_error_not_an_empty_reading(self) -> None:
        self.credentials()
        with self.respond({"unexpected": True}):  # invented: a changed response shape
            self.assertIn("No quota windows", claude.fetch().error)

    def test_config_dir_override_order(self) -> None:
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/a", "OMARCHY_AGENT_CLAUDE_HOME": "/b"}):
            self.assertEqual(claude._claude_dir(), Path("/a"))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "", "OMARCHY_AGENT_CLAUDE_HOME": "/b"}):
            self.assertEqual(claude._claude_dir(), Path("/b"))


class CliTests(IsolatedCache):
    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(argv))
            except SystemExit as exit_:
                code = int(exit_.code)
        return code, out.getvalue(), err.getvalue()

    def test_json_output_has_what_the_card_reads(self) -> None:
        with mock.patch.object(cli, "fetch_all", return_value=[good("claude", used=25)]) as fetch_all:
            code, out, _ = self.run_cli("--json", "--providers", "claude", "--force", "--offline")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["providers"][0]["provider"], "claude")
        self.assertEqual(data["providers"][0]["windows"][0]["used_pct"], 25)
        self.assertIn("generated_at", data)
        fetch_all.assert_called_once_with(["claude"], force=True, offline=True)

    def test_an_unknown_provider_is_refused_before_any_fetching(self) -> None:
        with mock.patch.object(cli, "fetch_all") as fetch_all:
            code, _, err = self.run_cli("--json", "--providers", "claude,nope")
        self.assertEqual(code, 2)
        self.assertIn("nope", err)
        fetch_all.assert_not_called()

    def test_names_are_trimmed_and_lowercased(self) -> None:
        self.assertEqual(cli._selected_providers(" Claude , GROK "), ["claude", "grok"])
        self.assertIsNone(cli._selected_providers("  "))

    def test_once_prints_the_dashboard(self) -> None:
        with mock.patch.object(cli, "fetch_all", return_value=[good("claude")]):
            code, out, _ = self.run_cli("--once")
        self.assertEqual(code, 0)
        self.assertIn("Claude", out)

    def test_piped_output_does_not_start_the_live_view(self) -> None:
        with mock.patch.object(cli, "fetch_all", return_value=[good("claude")]), \
                mock.patch.object(cli, "_run_live") as live:
            code, out, _ = self.run_cli()  # stdout is a StringIO here, not a tty
        live.assert_not_called()
        self.assertIn("Claude", out)


if __name__ == "__main__":
    unittest.main()
