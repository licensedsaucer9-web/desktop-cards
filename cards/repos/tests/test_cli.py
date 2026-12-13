"""Where the repos producer looks for git directories kept apart from their worktree."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from repos import cli


class ExtraGitDirs(unittest.TestCase):
    def test_named_by_environment(self):
        env = {"REPOS_CARD_EXTRA_GIT_DIRS": os.pathsep.join(["~/one.git", "/two.git", ""])}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(cli.extra_git_dirs(), [Path.home() / "one.git", Path("/two.git")])

    def test_empty_environment_means_none(self):
        with mock.patch.dict(os.environ, {"REPOS_CARD_EXTRA_GIT_DIRS": ""}):
            self.assertEqual(cli.extra_git_dirs(), [])

    def test_discovered_under_local_share(self):
        with tempfile.TemporaryDirectory() as home:
            share = Path(home) / ".local" / "share"
            share.mkdir(parents=True)
            (share / "b.git").mkdir()
            (share / "a.git").mkdir()
            (share / "not-a-repo").mkdir()
            env = {k: v for k, v in os.environ.items() if k != "REPOS_CARD_EXTRA_GIT_DIRS"}
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(Path, "home", return_value=Path(home)):
                self.assertEqual(cli.extra_git_dirs(), [share / "a.git", share / "b.git"])


if __name__ == "__main__":
    unittest.main()
