"""What GitHub knows about every repository: one `gh api graphql` query, cached.

A good answer is reused for TTL seconds. After a failure nothing is tried again for BACKOFF seconds, and the
last good answer (with the time it was fetched) is served meanwhile. Both are kept in one cache file.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

TTL = 900
BACKOFF = 900
TIMEOUT = 20
VERSION = 1

# GraphQL's `issues` leaves pull requests out (REST's open_issues_count does not).
QUERY = """
query($login: String!, $cursor: String) {
  repositoryOwner(login: $login) {
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name isPrivate isArchived pushedAt
        defaultBranchRef { name }
        refs(refPrefix: "refs/heads/", first: 100) { nodes { name target { oid } } }
        pullRequests(states: OPEN, first: 20) { nodes { number headRefName } }
        issues(states: OPEN) { totalCount }
      }
    }
  }
}
"""


class FetchError(Exception):
    pass


def parse(node: dict) -> dict:
    return {
        "name": node["name"],
        "private": node["isPrivate"],
        "archived": node["isArchived"],
        "pushed_at": node["pushedAt"] or "",
        "default": (node["defaultBranchRef"] or {}).get("name", ""),
        "branches": {ref["name"]: ref["target"]["oid"] for ref in node["refs"]["nodes"]},
        "prs": [{"number": pr["number"], "head": pr["headRefName"]} for pr in node["pullRequests"]["nodes"]],
        "issues": node["issues"]["totalCount"],
    }


def fetch(login: str) -> list[dict]:
    repos: list[dict] = []
    cursor = None
    while True:
        command = ["gh", "api", "graphql", "-f", "query=" + QUERY, "-f", "login=" + login]
        if cursor:
            command += ["-f", "cursor=" + cursor]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT)
            if done.returncode != 0:
                lines = done.stderr.strip().splitlines()
                raise FetchError(lines[0] if lines else "gh failed")
            found = json.loads(done.stdout)["data"]["repositoryOwner"]["repositories"]
            repos += [parse(node) for node in found["nodes"]]
            if not found["pageInfo"]["hasNextPage"]:
                break
            cursor = found["pageInfo"]["endCursor"]
        except FileNotFoundError as error:
            raise FetchError("gh is not installed") from error
        except subprocess.TimeoutExpired as error:
            raise FetchError("GitHub did not answer in time") from error
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise FetchError("unexpected answer from GitHub") from error
    if not repos:
        raise FetchError("GitHub listed no repositories")
    return repos


def cache_path() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "repos-card" / "cache.json"


def _load(login: str) -> dict:
    try:
        raw = json.loads(cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict) or raw.get("version") != VERSION or raw.get("login") != login:
        return {}
    return raw


def _save(state: dict) -> None:
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def get_repos(login: str, now: float) -> tuple[list | None, float | None, str | None]:
    """(repositories, when they were fetched, why they could not be refreshed)."""
    state = _load(login)
    repos, fetched = state.get("repos"), state.get("fetched")
    failed, error = state.get("failed"), state.get("error")
    # 0 <= : a clock set back must not freeze the cache.
    if failed is not None and 0 <= now - failed < BACKOFF:
        return repos, fetched, error
    if failed is None and fetched is not None and 0 <= now - fetched < TTL:
        return repos, fetched, None
    state = {"version": VERSION, "login": login, "repos": repos, "fetched": fetched}
    try:
        repos, fetched, error = fetch(login), now, None
        state.update(repos=repos, fetched=fetched)
    except FetchError as failure:
        error = str(failure)
        state.update(failed=now, error=error)
    _save(state)
    return repos, fetched, error
