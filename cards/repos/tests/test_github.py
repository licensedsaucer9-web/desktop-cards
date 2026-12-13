"""The GitHub half: one gh call, cached 15 minutes, backing off after a failure. gh is always mocked."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixtures import node, page
from repos import github


def done(payload, code=0, stderr=""):
    return subprocess.CompletedProcess([], code, json.dumps(payload), stderr)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.cache = Path(tmp.name)


class Fetch(Base):
    def test_parses_a_repository(self):
        answer = page([node("alpha", private=False, prs=[(8, "fix/x")], issues=6,
                            branches={"main": "1" * 40, "fix/x": "2" * 40})])
        with mock.patch.object(github.subprocess, "run", return_value=done(answer)) as run:
            repos = github.fetch("someone")
        self.assertEqual(run.call_args[0][0][:3], ["gh", "api", "graphql"])
        self.assertTrue(run.call_args[1]["timeout"])
        self.assertEqual(repos, [{
            "name": "alpha", "private": False, "archived": False, "pushed_at": "2026-12-01T10:00:00Z",
            "default": "main", "branches": {"main": "1" * 40, "fix/x": "2" * 40},
            "prs": [{"number": 8, "head": "fix/x"}], "issues": 6,
        }])

    def test_follows_pages(self):
        answers = [done(page([node("a")], cursor="c1")), done(page([node("b")]))]
        with mock.patch.object(github.subprocess, "run", side_effect=answers) as run:
            self.assertEqual([r["name"] for r in github.fetch("someone")], ["a", "b"])
        self.assertIn("cursor=c1", run.call_args[0][0])

    def test_an_empty_repository_has_no_default_branch(self):
        empty = node("new")
        empty["defaultBranchRef"] = None
        empty["refs"] = {"nodes": []}
        with mock.patch.object(github.subprocess, "run", return_value=done(page([empty]))):
            self.assertEqual(github.fetch("someone")[0]["default"], "")

    def test_failures_raise(self):
        bad = [done({}, code=1, stderr="HTTP 502"), done({"data": {"repositoryOwner": None}}),
               done({"errors": [{"message": "rate limited"}], "data": None}), done(page([]))]
        for answer in bad:
            with mock.patch.object(github.subprocess, "run", return_value=answer):
                with self.assertRaises(github.FetchError):
                    github.fetch("someone")
        for error in (FileNotFoundError("gh"), subprocess.TimeoutExpired("gh", 20)):
            with mock.patch.object(github.subprocess, "run", side_effect=error):
                with self.assertRaises(github.FetchError):
                    github.fetch("someone")


class Caching(Base):
    def get(self, now, answer=None, error=None):
        with mock.patch.object(github, "fetch", return_value=answer, side_effect=error) as fetch:
            result = github.get_repos("someone", now=now)
        return result, fetch.call_count

    def test_a_reading_is_reused_for_fifteen_minutes(self):
        self.assertEqual(self.get(1000, ["a"]), ((["a"], 1000, None), 1))
        self.assertEqual(self.get(1000 + 899, ["b"]), ((["a"], 1000, None), 0))
        self.assertEqual(self.get(1000 + 900, ["b"]), ((["b"], 1900, None), 1))

    def test_a_failure_serves_the_old_reading_and_backs_off(self):
        self.get(1000, ["a"])
        boom = github.FetchError("offline")
        self.assertEqual(self.get(2000, error=boom), ((["a"], 1000, "offline"), 1))
        self.assertEqual(self.get(2060, ["b"]), ((["a"], 1000, "offline"), 0))
        self.assertEqual(self.get(2000 + 900, ["b"]), ((["b"], 2900, None), 1))

    def test_a_failure_with_nothing_cached_also_backs_off(self):
        boom = github.FetchError("offline")
        self.assertEqual(self.get(1000, error=boom), ((None, None, "offline"), 1))
        self.assertEqual(self.get(1060, ["a"]), ((None, None, "offline"), 0))

    def test_a_broken_cache_file_is_ignored(self):
        path = github.cache_path()
        path.parent.mkdir(parents=True)
        path.write_text("[1,", encoding="utf-8")
        self.assertEqual(self.get(1000, ["a"])[1], 1)

    def test_another_account_does_not_get_this_cache(self):
        self.get(1000, ["a"])
        with mock.patch.object(github, "fetch", return_value=["z"]):
            self.assertEqual(github.get_repos("other", now=1001)[0], ["z"])


if __name__ == "__main__":
    unittest.main()
