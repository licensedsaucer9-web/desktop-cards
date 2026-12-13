"""Which colour a repo gets, the notes that explain it, the counts and the order."""
import datetime
import unittest

from repos import status

NOW = datetime.datetime(2026, 12, 13, 12, 0).timestamp()
SHA = "a" * 40


def remote(name="alpha", **kw):
    base = {"name": name, "private": True, "archived": False, "pushed_at": "2026-12-01T10:00:00Z",
            "default": "main", "branches": {"main": SHA}, "prs": [], "issues": 0}
    return {**base, **kw}


def checkout(**kw):
    base = {"paths": ["/s/alpha"], "branches": {"main": SHA}, "last_commit": 0, "dirty_mtime": None,
            "sync": "", "failed": False}
    return {**base, **kw}


def row(repo=None, info=None, running=()):
    return status.row(repo or remote(), info, list(running), NOW)


class Classify(unittest.TestCase):
    def check(self, got, colour, notes):
        self.assertEqual((got["status"], got["notes"]), (colour, notes))

    def test_green(self):
        self.check(row(info=checkout()), "synced", "")
        self.check(row(), "synced", "no local checkout")
        self.check(row(remote(archived=True), checkout()), "synced", "")

    def test_blue(self):
        self.check(row(info=checkout(), running=["claude", "claude", "codex"]), "working",
                   "claude, codex running")
        self.check(row(info=checkout(dirty_mtime=NOW - 600)), "working", "uncommitted changes")

    def test_blue_outranks_orange_and_keeps_its_reasons(self):
        got = row(remote(issues=1), checkout(), ["grok"])
        self.check(got, "working", "grok running, 1 issue")

    def test_orange(self):
        self.check(row(info=checkout(dirty_mtime=NOW - 3 * 3600)), "stale", "uncommitted changes")
        self.check(row(info=checkout(sync="behind")), "stale", "behind origin/main")
        self.check(row(info=checkout(sync="ahead")), "stale", "ahead of origin/main")
        self.check(row(info=checkout(sync="diverged")), "stale", "diverged from origin/main")
        self.check(row(remote(issues=6, prs=[{"number": 8, "head": "fix/x"}],
                              branches={"main": SHA, "fix/x": SHA})), "stale",
                   "PR #8 open, 6 issues, no local checkout")
        self.check(row(remote(prs=[{"number": 8, "head": "a"}, {"number": 9, "head": "b"}])), "stale",
                   "PRs #8, #9 open, no local checkout")
        self.check(row(info=checkout(branches={"main": SHA, "codex/aim": SHA})), "stale", "branch codex/aim")
        self.check(row(remote(branches={"main": SHA, "b": SHA}), checkout(branches={"main": SHA, "a": SHA})),
                   "stale", "branches a, b")
        self.check(row(remote(archived=True, branches={"main": SHA, "old": SHA}), checkout()), "stale",
                   "archived with branch old")
        self.check(row(info=checkout(failed=True)), "stale", "local git check failed")

    def test_row_fields(self):
        got = row(remote(private=False), checkout())
        self.assertEqual((got["name"], got["visibility"]), ("alpha", "public"))


class LastEvent(unittest.TestCase):
    def test_the_later_of_push_and_local_commit(self):
        pushed = datetime.datetime(2026, 12, 1, 10, tzinfo=datetime.timezone.utc).timestamp()
        self.assertEqual(row()["last_event_at"], int(pushed))
        later = int(NOW - 3600)
        got = row(info=checkout(last_commit=later))
        self.assertEqual((got["last_event_at"], got["last_event"]), (later, "today 11:00"))

    def test_labels(self):
        at = lambda *a: datetime.datetime(*a).timestamp()
        self.assertEqual(status.when(at(2026, 12, 12, 23, 5), NOW), "yesterday 23:05")
        self.assertEqual(status.when(at(2026, 11, 2, 8, 0), NOW), "2 Nov")
        self.assertEqual(status.when(at(2025, 11, 2, 8, 0), NOW), "2 Nov 2025")
        self.assertEqual(status.when(0, NOW), "—")


class Table(unittest.TestCase):
    def test_sorted_by_last_event_and_counts_add_up(self):
        repos = [remote("old", pushed_at="2026-01-01T00:00:00Z"),
                 remote("new", pushed_at="2026-12-10T00:00:00Z", issues=1),
                 remote("mid", pushed_at="2026-06-01T00:00:00Z")]
        rows = status.rows(repos, {}, {"mid": ["codex"]}, NOW)
        self.assertEqual([r["name"] for r in rows], ["new", "mid", "old"])
        self.assertEqual(status.counts(rows), {"synced": 1, "working": 1, "stale": 1})


if __name__ == "__main__":
    unittest.main()
