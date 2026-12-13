"""Freebuff usage provider (token from the desktop keyring, queried from freebuff's session endpoint).

Freebuff (the free Codebuff CLI) keeps its login in the keyring under service ``freebuff-cli`` (account = the path of
its credentials file), or in ``credentials.json`` itself when no keyring was available. The same call the app makes
for its status line, ``GET /api/v1/freebuff/session``, reports the daily freebucks (shown), and also free-session windows and
per-pool model limits (not shown). Nothing is sent but the bearer token; no session is started.
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ai_usage.models import ProviderUsage, QuotaWindow, clamp_pct

SESSION_URL = "https://www.codebuff.com/api/v1/freebuff/session"
KEYRING_SERVICE = "freebuff-cli"


def _credentials_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "manicode" / "credentials.json"


def _load_token() -> str | None:
    """The auth token: from the credentials file if stored there, else from the keyring."""
    path = _credentials_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    profile = data.get("default") if isinstance(data, dict) else None
    if not isinstance(profile, dict):
        return None
    if profile.get("authToken"):
        return str(profile["authToken"])
    if profile.get("tokenStore") == "keychain":
        try:
            out = subprocess.run(
                ["secret-tool", "lookup", "service", KEYRING_SERVICE, "account", str(path)],
                capture_output=True, text=True, timeout=5, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout.strip() or None
    return None


def _window(label: str, used: Any, limit: Any, resets_at: str | None, window_label: str | None = None,
            note: str | None = None) -> QuotaWindow | None:
    try:
        used_f, limit_f = float(used), float(limit)
    except (TypeError, ValueError):
        return None
    if limit_f <= 0:
        return None
    used_pct = clamp_pct(100.0 * used_f / limit_f)
    return QuotaWindow(label=label, used_pct=used_pct, remaining_pct=clamp_pct(100.0 - used_pct),
                       resets_at=resets_at, window_label=window_label, note=note)


def parse_session(data: dict[str, Any]) -> tuple[list[QuotaWindow], dict[str, Any], str | None]:
    """(windows, extra, plan) from a /freebuff/session response."""
    windows: list[QuotaWindow] = []
    extra: dict[str, Any] = {}

    fb = data.get("freebucks") if isinstance(data.get("freebucks"), dict) else {}
    daily = fb.get("daily") if isinstance(fb.get("daily"), dict) else {}
    win = _window("daily freebucks", daily.get("spent"), daily.get("limit"), daily.get("resetAt"), "1d",
                  note=f"{daily.get('remaining')} of {daily.get('limit')} left")
    if win:
        windows.append(win)
    wallet = fb.get("wallet") if isinstance(fb.get("wallet"), dict) else {}
    if wallet.get("balance") is not None:
        extra["freebucks_wallet"] = wallet["balance"]
    # "balance" is the daily remainder plus the wallet; show them apart: 105 freebucks (+ 5).
    left = daily.get("remaining")
    if left is None and fb.get("balance") is not None:
        left = fb["balance"] - (wallet.get("balance") or 0)
    if left is not None:
        extra["freebucks"] = left

    # Not shown (available in the response if wanted again): freeWindows (free sessions per day/week/month)
    # and rateLimitsByModel (per-pool model limits).

    sub = data.get("subscription") if isinstance(data.get("subscription"), dict) else {}
    plan = sub.get("tierId") or "free"
    return windows, extra, str(plan)


def fetch(offline: bool = False) -> ProviderUsage:
    def failed(message: str, source: str = "freebuff-api") -> ProviderUsage:
        return ProviderUsage(provider="freebuff", display_name="Freebuff", source=source, error=message)

    token = _load_token()
    if not token:
        return failed("Not logged in to freebuff (no token in the keyring or ~/.config/manicode)", "credentials")
    if offline:
        return failed("Offline mode (no local quota cache)", "offline")

    req = urllib.request.Request(
        SESSION_URL,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "ai-usage"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return failed(f"HTTP {exc.code} from freebuff session API")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return failed(f"Request failed: {exc}")
    if not isinstance(data, dict):
        return failed("Unexpected response from freebuff session API")

    windows, extra, plan = parse_session(data)
    if not windows and "freebucks" not in extra:
        return failed("No freebucks figures in the freebuff answer")
    return ProviderUsage(provider="freebuff", display_name="Freebuff", plan=plan, windows=windows,
                         source="freebuff-api", extra=extra)
