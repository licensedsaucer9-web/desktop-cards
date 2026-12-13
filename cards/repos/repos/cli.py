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
WORKSPACE_GIT_DIR = Path.home() / ".local/share/src-workspace.git"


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
        checkouts = local.scan(OWNER, SRC, extra_git_dirs=[WORKSPACE_GIT_DIR])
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
