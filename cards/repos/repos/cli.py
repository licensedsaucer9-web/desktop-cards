"""`python -m repos --json`: cached GitHub data joined with a fresh look at this machine."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from repos import github, local, status

OWNER = "licensedsaucer9-web"
SRC = Path.home() / "src"


def extra_git_dirs() -> list[Path]:
    """Git directories kept apart from their worktree (e.g. a workspace
    repository whose worktree holds other repositories).

    Named explicitly by REPOS_CARD_EXTRA_GIT_DIRS (os.pathsep-separated)
    when set; otherwise discovered as `*.git` directories directly under
    ~/.local/share. Non-repositories among them are ignored by the scan.
    """
    named = os.environ.get("REPOS_CARD_EXTRA_GIT_DIRS")
    if named is not None:
        return [Path(p).expanduser() for p in named.split(os.pathsep) if p]
    share = Path.home() / ".local" / "share"
    return sorted(share.glob("*.git")) if share.is_dir() else []


def _age(seconds: float) -> str:
    minutes = int(max(0, seconds) // 60)
    if minutes < 60:
        return f"{minutes} min old"
    if minutes < 48 * 60:
        return f"{minutes // 60} h old"
    return f"{minutes // 1440} d old"


def payload(now: float) -> dict:
    repos, fetched, error = github.get_repos(OWNER, now)
    table = []
    if repos:
        checkouts = local.scan(OWNER, SRC, extra_git_dirs=extra_git_dirs())
        for repo in repos:
            info = checkouts.get(repo["name"])
            if info:
                info["sync"] = local.sync_state(info, repo["default"], repo["branches"].get(repo["default"], ""))
        table = status.rows(repos, checkouts, local.agents(checkouts, SRC), now)
    return {
        "updated": status.when(fetched, now).removeprefix("today ") if fetched else "",
        "stale": bool(error and repos),
        "age": _age(now - fetched) if error and fetched else "",
        "error": error or "",
        "total": len(table),
        "counts": status.counts(table),
        "rows": table,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="repos", description="Status of every GitHub repository.")
    parser.add_argument("--json", action="store_true", help="print JSON (the only output there is)")
    parser.parse_args(argv)
    os.environ["GIT_OPTIONAL_LOCKS"] = "0"
    print(json.dumps(payload(time.time()), indent=2))
    return 0
