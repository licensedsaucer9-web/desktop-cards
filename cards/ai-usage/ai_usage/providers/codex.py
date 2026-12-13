"""Codex CLI usage provider (wham/usage API with local session JSONL fallback)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ai_usage.models import (
    ProviderUsage,
    QuotaWindow,
    clamp_pct,
    format_window_duration,
)

USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"


def _codex_dir() -> Path:
    for env in ("CODEX_HOME", "OMARCHY_AGENT_CODEX_HOME"):
        val = os.environ.get(env)
        if val:
            return Path(val)
    return Path.home() / ".codex"


def _load_auth() -> tuple[str | None, str | None]:
    auth_file = _codex_dir() / "auth.json"
    if not auth_file.exists():
        return None, None
    data = json.loads(auth_file.read_text(encoding="utf-8"))
    tokens = data.get("tokens") or {}
    return tokens.get("access_token"), tokens.get("account_id")


def _api_window(label_prefix: str, win: Any) -> QuotaWindow | None:
    if not isinstance(win, dict) or win.get("used_percent") is None:
        return None
    used = clamp_pct(float(win["used_percent"]))
    rem = clamp_pct(100.0 - used)
    dur = format_window_duration(win.get("limit_window_seconds"))
    resets = win.get("reset_at")
    return QuotaWindow(
        label=f"{dur} {label_prefix}".strip(),
        used_pct=used,
        remaining_pct=rem,
        resets_at=str(resets) if resets is not None else None,
        window_label=dur,
    )


def _fetch_api(token: str, account_id: str | None) -> ProviderUsage:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "codex-cli",
    }
    if account_id:
        headers["ChatGPT-Account-Id"] = account_id
    req = urllib.request.Request(USAGE_URL, headers=headers)
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    rate = data.get("rate_limit") or {}
    windows: list[QuotaWindow] = []
    for key, prefix in (("primary_window", "limit"), ("secondary_window", "secondary")):
        w = _api_window(prefix, rate.get(key))
        if w is not None:
            windows.append(w)

    if not windows:
        raise ValueError("No quota windows in the answer")

    extra: dict[str, Any] = {}
    credits = data.get("credits") or {}
    if credits.get("has_credits") or credits.get("balance") is not None:
        extra["credits_balance"] = credits.get("balance")
        extra["unlimited"] = bool(credits.get("unlimited"))

    return ProviderUsage(
        provider="codex",
        display_name="Codex",
        plan=data.get("plan_type"),
        windows=windows,
        source="wham-api",
        extra=extra,
    )


def _session_window(label_prefix: str, win: Any) -> QuotaWindow | None:
    if not isinstance(win, dict) or win.get("used_percent") is None:
        return None
    used = clamp_pct(float(win["used_percent"]))
    rem = clamp_pct(100.0 - used)
    dur = format_window_duration(win.get("window_minutes", 0) * 60)
    resets = win.get("resets_at")
    return QuotaWindow(
        label=f"{dur} {label_prefix}".strip(),
        used_pct=used,
        remaining_pct=rem,
        resets_at=str(resets) if resets is not None else None,
        window_label=dur,
    )


def _fetch_local_session() -> ProviderUsage | None:
    sessions_dir = _codex_dir() / "sessions"
    if not sessions_dir.exists():
        return None
    files = sorted(
        sessions_dir.glob("**/*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for path in files[:10]:
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if "rate_limits" not in line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = obj.get("payload")
            if not isinstance(payload, dict):
                continue
            rl = payload.get("rate_limits")
            if not isinstance(rl, dict):
                continue
            windows: list[QuotaWindow] = []
            for key, prefix in (("primary", "limit"), ("secondary", "secondary")):
                w = _session_window(prefix, rl.get(key))
                if w is not None:
                    windows.append(w)
            if windows:
                return ProviderUsage(
                    provider="codex",
                    display_name="Codex",
                    plan=rl.get("plan_type"),
                    windows=windows,
                    source="local-session",
                    fetched_at=datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
                )
    return None


def fetch(offline: bool = False) -> ProviderUsage:
    api_err: str | None = None
    api_failed = False
    if not offline:
        try:
            token, account_id = _load_auth()
            if token:
                return _fetch_api(token, account_id)
            api_err = "No access_token in ~/.codex/auth.json"
        except urllib.error.HTTPError as exc:
            api_err = f"HTTP {exc.code} from Codex usage API"
            api_failed = True
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            api_err = f"Codex API failed: {exc}"
            api_failed = True

    local = _fetch_local_session()
    if local is not None:
        if api_err:
            local.extra["api_fallback_reason"] = api_err
        local.stale = api_failed
        return local

    return ProviderUsage(
        provider="codex",
        display_name="Codex",
        source="codex",
        error=api_err or "No Codex auth or local session rate_limits found",
    )
