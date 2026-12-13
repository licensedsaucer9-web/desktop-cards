"""Claude Code usage provider (reads OAuth token from ~/.claude/.credentials.json)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ai_usage.models import ProviderUsage, QuotaWindow, clamp_pct

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"


def _claude_dir() -> Path:
    for env in ("CLAUDE_CONFIG_DIR", "OMARCHY_AGENT_CLAUDE_HOME"):
        val = os.environ.get(env)
        if val:
            return Path(val)
    return Path.home() / ".claude"


def _load_credentials() -> tuple[str | None, str | None]:
    cred_file = _claude_dir() / ".credentials.json"
    if not cred_file.exists():
        return None, None
    data = json.loads(cred_file.read_text(encoding="utf-8"))
    oauth = data.get("claudeAiOauth") or {}
    token = oauth.get("accessToken")
    sub = oauth.get("subscriptionType")
    return token, sub


def _parse_window(label: str, raw: Any, window_label: str | None = None) -> QuotaWindow | None:
    if not isinstance(raw, dict):
        return None
    util = raw.get("utilization_precise")
    if util is None:
        util = raw.get("utilization")
    if util is None:
        return None
    used = clamp_pct(float(util))
    rem = clamp_pct(100.0 - used)
    return QuotaWindow(
        label=label,
        used_pct=used,
        remaining_pct=rem,
        resets_at=raw.get("resets_at"),
        window_label=window_label,
    )


def fetch(offline: bool = False) -> ProviderUsage:
    try:
        token, sub = _load_credentials()
    except (OSError, json.JSONDecodeError) as exc:
        return ProviderUsage(
            provider="claude",
            display_name="Claude",
            source="credentials",
            error=f"Credentials error: {exc}",
        )

    if not token:
        return ProviderUsage(
            provider="claude",
            display_name="Claude",
            source="credentials",
            error="No OAuth token in ~/.claude/.credentials.json",
        )

    if offline:
        return ProviderUsage(
            provider="claude",
            display_name="Claude",
            plan=sub,
            source="offline",
            error="Offline mode (no local quota cache)",
        )

    req = urllib.request.Request(
        USAGE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-code/2.1.0",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return ProviderUsage(
            provider="claude",
            display_name="Claude",
            plan=sub,
            source="oauth-api",
            error=f"HTTP {exc.code} from Anthropic usage API",
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return ProviderUsage(
            provider="claude",
            display_name="Claude",
            plan=sub,
            source="oauth-api",
            error=f"Request failed: {exc}",
        )

    windows: list[QuotaWindow] = []
    for key, label, wlabel in (
        ("five_hour", "5h session", "5h"),
        ("seven_day", "7d weekly", "7d"),
        ("seven_day_sonnet", "7d sonnet", "7d"),
        ("seven_day_opus", "7d opus", "7d"),
        ("seven_day_oauth_apps", "7d oauth", "7d"),
    ):
        win = _parse_window(label, data.get(key), wlabel)
        if win is not None:
            windows.append(win)

    if not windows:
        return ProviderUsage(
            provider="claude",
            display_name="Claude",
            plan=sub,
            source="oauth-api",
            error="No quota windows in the Anthropic usage answer",
        )

    extra: dict[str, Any] = {}
    extra_usage = data.get("extra_usage")
    if isinstance(extra_usage, dict) and extra_usage.get("is_enabled"):
        extra["extra_usage_used"] = extra_usage.get("used_credits")
        extra["extra_usage_limit"] = extra_usage.get("monthly_limit")

    return ProviderUsage(
        provider="claude",
        display_name="Claude",
        plan=sub,
        windows=windows,
        source="oauth-api",
        extra=extra,
    )
