"""Unit tests for theme_card."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from theme_card import cli


class FormatThemeNameTests(unittest.TestCase):
    def test_formats_hyphenated_slugs(self):
        self.assertEqual(cli.format_theme_name("tokyo-night"), "Tokyo Night")
        self.assertEqual(cli.format_theme_name("moonfang"), "Moonfang")
        self.assertEqual(cli.format_theme_name("c-b-r-p-n-k-d"), "C B R P N K D")
        self.assertEqual(cli.format_theme_name("01"), "01")
        self.assertEqual(cli.format_theme_name(""), "Unknown")


class ParseCreatorFromRemoteTests(unittest.TestCase):
    def test_parses_https_and_ssh_urls(self):
        self.assertEqual(
            cli.parse_creator_from_remote("https://github.com/OldJobobo/omarchy-moonfang-theme.git"),
            "OldJobobo",
        )
        self.assertEqual(
            cli.parse_creator_from_remote("https://github.com/dhh/omarchy-diablo-dreams-theme"),
            "dhh",
        )
        self.assertEqual(
            cli.parse_creator_from_remote("git@github.com:Grenish/omarchy-akane-theme.git"),
            "Grenish",
        )
        self.assertEqual(cli.parse_creator_from_remote(""), "")


class FormatDurationTests(unittest.TestCase):
    def test_hour_scale_durations(self):
        self.assertEqual(cli.format_duration(4680), "1h 18m")
        self.assertEqual(cli.format_duration(7207), "2h 0m")
        self.assertEqual(cli.format_duration(90), "1m")
        self.assertEqual(cli.format_duration(30), "<1m")
        self.assertEqual(cli.format_duration(0), "<1m")
        self.assertEqual(cli.format_duration(90000), "1d 1h")
        self.assertEqual(cli.format_duration(None), "")


class NextCycleTests(unittest.TestCase):
    def test_reads_next_elapse_from_list_timers_json(self):
        payload = json.dumps([{"next": 1_797_000_000_000_000, "left": 0, "unit": "omarchy-theme-rotate.timer"}])
        completed = mock.Mock(returncode=0, stdout=payload)
        with mock.patch.object(cli.subprocess, "run", return_value=completed) as run:
            self.assertEqual(cli.timer_next_epoch(), 1_797_000_000.0)
        command = run.call_args[0][0]
        self.assertEqual(command[:4], ["systemctl", "--user", "list-timers", "omarchy-theme-rotate.timer"])

    def test_no_timer_or_unreadable_output(self):
        cases = [
            mock.Mock(returncode=0, stdout="[]\n"),
            mock.Mock(returncode=1, stdout=""),
            mock.Mock(returncode=0, stdout="not json"),
        ]
        for completed in cases:
            with mock.patch.object(cli.subprocess, "run", return_value=completed):
                self.assertIsNone(cli.timer_next_epoch())
        with mock.patch.object(cli.subprocess, "run", side_effect=FileNotFoundError):
            self.assertIsNone(cli.timer_next_epoch())

    def test_seconds_until_next_cycle(self):
        self.assertEqual(cli.next_cycle_seconds(next_epoch=lambda: 1000.4, now=lambda: 400.0), 600)
        self.assertEqual(cli.next_cycle_seconds(next_epoch=lambda: None, now=lambda: 400.0), None)
        self.assertEqual(cli.next_cycle_seconds(next_epoch=lambda: 100.0, now=lambda: 400.0), 0)


class GetThemeInfoTests(unittest.TestCase):
    def test_resolves_git_cloned_user_theme(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "state"
            user_themes = root / "user_themes"
            stock_themes = root / "stock_themes"
            (state / "omarchy" / "current").mkdir(parents=True)
            (state / "omarchy" / "current" / "theme.name").write_text("moonfang\n", encoding="utf-8")
            (user_themes / "moonfang" / ".git").mkdir(parents=True)

            info = cli.get_theme_info(
                state_home=state,
                user_themes_dir=user_themes,
                stock_themes_dir=stock_themes,
                remote_lookup=lambda _: "https://github.com/OldJobobo/omarchy-moonfang-theme.git",
                cycle_seconds_lookup=lambda: None,
            )
            self.assertEqual(info, {"slug": "moonfang", "name": "Moonfang", "creator": "OldJobobo", "next_cycle": ""})

    def test_reports_time_to_next_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "state"
            (state / "omarchy" / "current").mkdir(parents=True)
            (state / "omarchy" / "current" / "theme.name").write_text("tidekeep\n", encoding="utf-8")
            info = cli.get_theme_info(
                state_home=state,
                user_themes_dir=root / "user_themes",
                stock_themes_dir=root / "stock_themes",
                cycle_seconds_lookup=lambda: 4680,
            )
            self.assertEqual(info["next_cycle"], "1h 18m")

    def test_resolves_local_and_stock_themes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "state"
            user_themes = root / "user_themes"
            stock_themes = root / "stock_themes"
            (state / "omarchy" / "current").mkdir(parents=True)

            (user_themes / "my-custom").mkdir(parents=True)
            (state / "omarchy" / "current" / "theme.name").write_text("my-custom\n", encoding="utf-8")
            info_local = cli.get_theme_info(
                state_home=state,
                user_themes_dir=user_themes,
                stock_themes_dir=stock_themes,
                cycle_seconds_lookup=lambda: None,
            )
            self.assertEqual(
                info_local,
                {"slug": "my-custom", "name": "My Custom", "creator": "Local", "next_cycle": ""},
            )

            (stock_themes / "catppuccin").mkdir(parents=True)
            (state / "omarchy" / "current" / "theme.name").write_text("catppuccin\n", encoding="utf-8")
            info_stock = cli.get_theme_info(
                state_home=state,
                user_themes_dir=user_themes,
                stock_themes_dir=stock_themes,
                cycle_seconds_lookup=lambda: None,
            )
            self.assertEqual(
                info_stock,
                {"slug": "catppuccin", "name": "Catppuccin", "creator": "Omarchy", "next_cycle": ""},
            )

    def test_cli_json_output(self):
        sample = {"slug": "lumon", "name": "Lumon", "creator": "OldJobobo", "next_cycle": "1h 18m"}
        with mock.patch.object(cli, "get_theme_info", return_value=sample), \
                mock.patch("builtins.print") as printed:
            rc = cli.main(["--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(printed.call_args[0][0]), sample)


if __name__ == "__main__":
    unittest.main()
