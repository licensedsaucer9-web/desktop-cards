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
            )
            self.assertEqual(info, {"slug": "moonfang", "name": "Moonfang", "creator": "OldJobobo"})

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
            )
            self.assertEqual(info_local, {"slug": "my-custom", "name": "My Custom", "creator": "Local"})

            (stock_themes / "catppuccin").mkdir(parents=True)
            (state / "omarchy" / "current" / "theme.name").write_text("catppuccin\n", encoding="utf-8")
            info_stock = cli.get_theme_info(
                state_home=state,
                user_themes_dir=user_themes,
                stock_themes_dir=stock_themes,
            )
            self.assertEqual(info_stock, {"slug": "catppuccin", "name": "Catppuccin", "creator": "Omarchy"})

    def test_cli_json_output(self):
        sample = {"slug": "lumon", "name": "Lumon", "creator": "OldJobobo"}
        with mock.patch.object(cli, "get_theme_info", return_value=sample), \
                mock.patch("builtins.print") as printed:
            rc = cli.main(["--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(printed.call_args[0][0]), sample)


if __name__ == "__main__":
    unittest.main()
