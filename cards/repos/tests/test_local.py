"""The local half: checkouts found by remote URL, read with git (temporary repos), agents read from a fake /proc."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from repos import local

ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          env=ENV).stdout.strip()


def make_repo(path, remote):
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "remote", "add", "origin", remote)
    (path / "file").write_text("1\n")
    git(path, "add", "file")
    git(path, "commit", "-qm", "one")
    git(path, "update-ref", "refs/remotes/origin/main", "HEAD")
    return git(path, "rev-parse", "HEAD")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src = self.root / "src"
        self.src.mkdir()

    def scan(self, **kwargs):
        return local.scan("someone", self.src, **kwargs)


class Urls(unittest.TestCase):
    def test_remote_urls(self):
        for url in ("https://github.com/Someone/alpha.git", "git@github.com:someone/alpha.git",
                    "ssh://git@github.com/someone/alpha", "https://github.com/someone/alpha/"):
            self.assertEqual(local.repo_name(url, "someone"), "alpha", url)
        for url in ("https://github.com/other/alpha.git", "https://gitlab.com/someone/alpha.git", ""):
            self.assertIsNone(local.repo_name(url, "someone"), url)


class Porcelain(unittest.TestCase):
    def test_paths_of_every_kind_of_entry(self):
        out = "\0".join([
            "# branch.head main",
            "1 .M N... 100644 100644 100644 aaa bbb a file",
            "2 R. N... 100644 100644 100644 aaa bbb R100 new name", "old name",
            "u UU N... 100644 100644 100644 100644 aaa bbb ccc clash",
            "? untracked dir/", "! ignored", ""])
        self.assertEqual(local.dirty_paths(out), ["a file", "new name", "clash", "untracked dir/"])


class Scan(Base):
    def test_finds_checkouts_by_remote_url_whatever_the_folder_is_called(self):
        make_repo(self.src / "old-folder-name", "https://github.com/someone/alpha.git")
        make_repo(self.src / "scratch" / "beta", "git@github.com:someone/beta.git")
        make_repo(self.src / "scratch" / "beta-not", "https://github.com/other/gamma.git")
        found = self.scan()
        self.assertEqual(sorted(found), ["alpha", "beta"])

    def test_reads_branches_head_and_commit_time(self):
        sha = make_repo(self.src / "alpha", "https://github.com/someone/alpha.git")
        git(self.src / "alpha", "branch", "codex/work")
        info = self.scan()["alpha"]
        self.assertEqual(sorted(info["branches"]), ["codex/work", "main"])
        self.assertEqual(info["branches"]["main"], sha)
        self.assertGreater(info["last_commit"], 0)
        self.assertEqual(info["dirty_mtime"], None)

    def test_a_linked_worktree_belongs_to_its_repository(self):
        make_repo(self.src / "alpha", "https://github.com/someone/alpha.git")
        git(self.src / "alpha", "worktree", "add", "-q", str(self.src / "alpha-task"), "-b", "task")
        (self.src / "alpha-task" / "new").write_text("x")
        found = self.scan()
        self.assertEqual(sorted(found), ["alpha"])
        self.assertEqual(sorted(found["alpha"]["paths"]),
                         [str(self.src / "alpha"), str(self.src / "alpha-task")])
        self.assertIsNotNone(found["alpha"]["dirty_mtime"])

    def test_dirty_age_comes_from_the_changed_files(self):
        make_repo(self.src / "alpha", "https://github.com/someone/alpha.git")
        target = self.src / "alpha" / "file"
        target.write_text("2\n")
        os.utime(target, (5000, 5000))
        self.assertEqual(self.scan()["alpha"]["dirty_mtime"], 5000)

    def test_a_workspace_with_a_separate_git_dir(self):
        git_dir = self.root / "workspace.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(git_dir)], check=True, env=ENV)
        for args in (("config", "core.bare", "false"), ("config", "core.worktree", str(self.src)),
                     ("config", "status.showUntrackedFiles", "no"),
                     ("remote", "add", "origin", "https://github.com/someone/workspace.git")):
            subprocess.run(["git", "--git-dir", str(git_dir), *args], check=True, env=ENV)
        info = self.scan(extra_git_dirs=[git_dir])["workspace"]
        self.assertEqual(info["paths"], [str(self.src)])
        self.assertEqual(info["dirty_mtime"], None)

    def test_reading_leaves_the_index_alone(self):
        make_repo(self.src / "alpha", "https://github.com/someone/alpha.git")
        os.utime(self.src / "alpha" / "file", (5000, 5000))  # a plain `git status` would rewrite the index
        index = self.src / "alpha" / ".git" / "index"
        os.utime(index, (6000, 6000))
        self.scan()
        self.assertEqual(index.stat().st_mtime, 6000)


class Sync(Base):
    def setUp(self):
        super().setUp()
        self.repo = self.src / "alpha"
        self.first = make_repo(self.repo, "https://github.com/someone/alpha.git")

    def commit(self, message="more"):
        (self.repo / "file").write_text((self.repo / "file").read_text() + "x\n")
        git(self.repo, "commit", "-qam", message)
        return git(self.repo, "rev-parse", "HEAD")

    def sync(self, remote):
        return local.sync_state(self.scan()["alpha"], "main", remote)

    def test_states(self):
        self.assertEqual(self.sync(self.first), "")
        self.assertEqual(self.sync("f" * 40), "behind")  # a commit this clone has never seen
        second = self.commit()
        self.assertEqual(self.sync(self.first), "ahead")
        git(self.repo, "reset", "-q", "--hard", self.first)
        self.assertEqual(self.sync(second), "behind")
        self.commit("a different one")
        self.assertEqual(self.sync(second), "diverged")

    def test_a_push_newer_than_the_cache_is_not_reported(self):
        self.commit()
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertEqual(self.sync(self.first), "")

    def test_unpushed_commits_in_a_second_clone_are_reported(self):
        second = self.src / "beta"
        git(self.src, "clone", "-q", str(self.repo), str(second))
        git(second, "remote", "set-url", "origin", "https://github.com/someone/alpha.git")
        (second / "file").write_text("more\n")
        git(second, "commit", "-qam", "only here")
        self.assertEqual(self.sync(self.first), "ahead")

    def test_without_the_local_default_branch_there_is_nothing_to_compare(self):
        self.assertEqual(local.sync_state(self.scan()["alpha"], "trunk", self.first), "")


class Agents(Base):
    def setUp(self):
        super().setUp()
        self.proc = self.root / "proc"
        self.proc.mkdir()
        (self.proc / "self").mkdir()
        self.repos = {
            "alpha": {"paths": [str(self.src / "alpha"), str(self.src / "alpha-task")]},
            "scratch": {"paths": [str(self.src / "scratch")]},
            "beta": {"paths": [str(self.src / "scratch" / "beta")]},
            "workspace": {"paths": [str(self.src)]},
        }

    def process(self, pid, comm, cwd, *argv):
        entry = self.proc / str(pid)
        entry.mkdir()
        (entry / "comm").write_text(comm + "\n")
        (entry / "cmdline").write_bytes(b"".join(a.encode() + b"\0" for a in (comm, *argv)))
        os.symlink(cwd, entry / "cwd")

    def agents(self):
        return local.agents(self.repos, self.src, proc=self.proc)

    def test_cwd_maps_to_the_innermost_checkout(self):
        self.process(1, "claude", self.src / "alpha-task" / "deep")
        self.process(2, "codex", self.src / "scratch" / "beta")
        self.process(3, "grok", self.src / "scratch" / "experiment")
        self.assertEqual(self.agents(), {"alpha": ["claude"], "beta": ["codex"], "scratch": ["grok"]})

    def test_the_workspace_counts_only_at_its_top(self):
        self.process(1, "claude", self.src / "not-a-repo")
        self.assertEqual(self.agents(), {})
        self.process(2, "codex", self.src)
        self.assertEqual(self.agents(), {"workspace": ["codex"]})

    def test_a_path_argument_counts_but_a_prompt_that_names_a_repo_does_not(self):
        home = self.root / "home"
        self.process(1, "codex", home, "-C", str(self.src / "alpha"))
        self.process(2, "grok", home, "--cwd=" + str(self.src / "scratch" / "beta"))
        self.process(3, "claude", home, "-p", f"fix {self.src}/scratch please")
        self.assertEqual(self.agents(), {"alpha": ["codex"], "beta": ["grok"]})

    def test_other_processes_and_helpers_do_not_count(self):
        self.process(1, "bash", self.src / "alpha")
        self.process(2, "grok-bot", self.src / "alpha")
        self.process(3, "codex-code-mode", self.src / "alpha")
        self.process(4, "claude", self.src / "alpha", "--chrome-native-host")
        self.assertEqual(self.agents(), {})


if __name__ == "__main__":
    unittest.main()
