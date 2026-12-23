"""What this machine knows: the checkouts under ~/src, found by their origin URL, and the agents working in them.

Read-only. Nothing is fetched, and git runs with --no-optional-locks: the card polls while agents commit, and
must never hold a repository's index lock.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

AGENTS = ("claude", "codex", "grok")
HELPERS = {"--chrome-native-host"}  # an agent binary that is running but not working on anything
TIMEOUT = 15
WALK_LIMIT = 500  # files looked at inside one untracked folder


def git(git_args: list[str], *args: str) -> str | None:
    """Output of a git command, or None when it failed."""
    try:
        done = subprocess.run(["git", "--no-optional-locks", *git_args, *args], capture_output=True,
                              text=True, errors="replace", timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def repo_name(url: str, owner: str) -> str | None:
    """The repository a remote URL points at, if it is one of `owner`'s on GitHub."""
    match = re.match(r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
                     r"([^/]+)/([^/]+?)(?:\.git)?/?$", url.strip())
    if not match or match.group(1).lower() != owner.lower():
        return None
    return match.group(2)


def dirty_paths(porcelain: str) -> list[str]:
    """Paths named by `git status --porcelain=v2 -z`."""
    paths = []
    entries = iter(porcelain.split("\0"))
    for entry in entries:
        kind = entry[:1]
        if kind == "1":
            paths.append(entry.split(" ", 8)[8])
        elif kind == "2":
            paths.append(entry.split(" ", 9)[9])
            next(entries, None)  # the old name is its own field
        elif kind == "u":
            paths.append(entry.split(" ", 10)[10])
        elif kind == "?":
            paths.append(entry[2:])
    return paths


def _newest(root: Path, names: list[str]) -> float:
    newest = 0.0
    for name in names:
        path = root / name
        files = [path]
        if name.endswith("/"):
            for folder, _, found in os.walk(path):
                files += [Path(folder, f) for f in found]
                if len(files) > WALK_LIMIT:
                    break
        for file in files[:WALK_LIMIT]:
            try:
                newest = max(newest, file.lstat().st_mtime)
            except OSError:  # deleted: its folder says when
                try:
                    newest = max(newest, file.parent.stat().st_mtime)
                except OSError:
                    pass
    return newest


def _worktrees(git_args: list[str]) -> list[Path]:
    listing = git(git_args, "worktree", "list", "--porcelain")
    paths = []
    for block in (listing or "").split("\n\n"):
        lines = block.splitlines()
        if lines and lines[0].startswith("worktree ") and "bare" not in lines \
                and not any(line.startswith("prunable") for line in lines):
            paths.append(Path(lines[0][len("worktree "):]))
    return paths


def _read(git_args: list[str], main_worktree: Path | None) -> dict:
    """Branches, worktrees and uncommitted changes of one repository."""
    info = {"git": git_args, "paths": [], "branches": {}, "tracking": {}, "last_commit": 0,
            "dirty_mtime": None, "failed": False}
    refs = git(git_args, "for-each-ref", "--format=%(refname) %(objectname) %(committerdate:unix)",
               "refs/heads", "refs/remotes/origin")
    if refs is None:
        info["failed"] = True
    for line in (refs or "").splitlines():
        ref, sha, date = line.rsplit(" ", 2)
        if ref.startswith("refs/heads/"):
            info["branches"][ref[len("refs/heads/"):]] = sha
            info["last_commit"] = max(info["last_commit"], int(date or 0))
        else:
            info["tracking"][ref[len("refs/remotes/origin/"):]] = sha

    worktrees = _worktrees(git_args)
    if main_worktree is not None:  # a separate git dir lists itself, not the folder it manages
        worktrees = [main_worktree] + [w for w in worktrees if str(w) != git_args[1] and w != main_worktree]
    for path in worktrees:
        if not path.is_dir():
            continue
        info["paths"].append(str(path))
        where = [*git_args, "--work-tree", str(path)] if path == main_worktree else ["-C", str(path)]
        out = git(where, "status", "--porcelain=v2", "-z")
        if out is None:
            info["failed"] = True
            continue
        changed = dirty_paths(out)
        if changed:
            info["dirty_mtime"] = max(info["dirty_mtime"] or 0.0, _newest(path, changed))
    # Merging a second clone adds to the fields above; this keeps what belongs to this one.
    info["clones"] = [{"git": git_args, "branches": dict(info["branches"]), "tracking": info["tracking"]}]
    return info


def _candidates(src: Path):
    for folder in (src, src / "scratch"):
        try:
            children = sorted(folder.iterdir())
        except OSError:
            continue
        for child in children:
            if (child / ".git").exists():
                yield child


def scan(owner: str, src: Path, extra_git_dirs: list[Path] | None = None) -> dict[str, dict]:
    """{repository name: what its local checkouts look like}."""
    found: dict[str, dict] = {}
    seen: set[str] = set()

    def add(git_args, common, main_worktree):
        if common in seen:
            return
        seen.add(common)
        name = repo_name(git(git_args, "config", "--get", "remote.origin.url") or "", owner)
        if not name:
            return
        info = _read(git_args, main_worktree)
        if name not in found:
            found[name] = info
            return
        other = found[name]  # a second clone of the same repository
        other["clones"] += info["clones"]
        other["paths"] += info["paths"]
        for branch, sha in info["branches"].items():
            other["branches"].setdefault(branch, sha)
        other["last_commit"] = max(other["last_commit"], info["last_commit"])
        other["failed"] = other["failed"] or info["failed"]
        if info["dirty_mtime"] is not None:
            other["dirty_mtime"] = max(other["dirty_mtime"] or 0.0, info["dirty_mtime"])

    for path in _candidates(src):
        common = git(["-C", str(path)], "rev-parse", "--path-format=absolute", "--git-common-dir")
        if common is None:
            continue
        common = common.strip()
        # A linked worktree is read through its repository, so both are one checkout.
        add(["--git-dir", common] if (path / ".git").is_file() else ["-C", str(path)], common, None)
    for git_dir in extra_git_dirs or []:
        args = ["--git-dir", str(git_dir)]
        tree = git(args, "config", "--get", "core.worktree")
        if tree:
            add(args, str(git_dir), Path(tree.strip()))
    return found


def sync_state(info: dict, default: str, remote_sha: str) -> str:
    """"", "behind", "ahead" or "diverged": the local default branch against GitHub's, the worst of all clones."""
    states = [_clone_state(clone, default, remote_sha) for clone in info["clones"]]
    return max(states, key=("", "behind", "ahead", "diverged").index)


def _clone_state(info: dict, default: str, remote_sha: str) -> str:
    mine = info["branches"].get(default)
    if not mine or not remote_sha or mine == remote_sha:
        return ""
    where = info["git"]
    if git(where, "cat-file", "-e", remote_sha + "^{commit}") is None:
        return "behind"  # GitHub has a commit this clone has never fetched
    if git(where, "merge-base", "--is-ancestor", remote_sha, mine) is not None:
        # Pushed since the cached answer: the tracking ref already has it.
        return "" if info["tracking"].get(default) == mine else "ahead"
    if git(where, "merge-base", "--is-ancestor", mine, remote_sha) is not None:
        return "behind"
    return "diverged"


def agents(repos: dict[str, dict], workspace: Path, proc: Path = Path("/proc")) -> dict[str, list[str]]:
    """{repository name: agents whose working directory, or a path argument, is inside one of its checkouts}.

    Only an argument that is itself a path counts: a prompt that merely mentions a repository does not.
    The workspace folder holds other repositories, so it counts only when named exactly.
    """
    roots = sorted(((path, name) for name, info in repos.items() for path in info["paths"]),
                   key=lambda item: len(item[0]), reverse=True)

    def owner_of(path: str) -> str | None:
        for root, name in roots:
            inside = path.startswith(root + os.sep) and root != str(workspace)
            if path == root or inside:
                return name
        return None

    found: dict[str, list[str]] = {}
    for entry in sorted(proc.iterdir()):
        if not entry.name.isdigit():
            continue
        try:
            comm = (entry / "comm").read_text().strip()
            if comm not in AGENTS:
                continue
            argv = (entry / "cmdline").read_bytes().decode(errors="replace").split("\0")[1:]
            if HELPERS & set(argv):
                continue
            paths = [os.readlink(entry / "cwd")]
        except OSError:  # exited, or not ours to read
            continue
        paths += [a.split("=", 1)[-1].rstrip(os.sep) for a in argv if not any(c.isspace() for c in a)]
        for name in {owner_of(p) for p in paths if p.startswith(os.sep)} - {None}:
            found.setdefault(name, []).append(comm)
    return found
