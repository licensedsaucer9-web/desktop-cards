"""Grok CLI usage provider.

Asks the billing endpoint the Grok CLI itself uses for ``/usage``, with the CLI's stored key, renewing it if it has
expired or is refused (see ``grok_auth``; can be turned off). If that fails, falls back to what the CLI last fetched: ~/.grok/logs/unified.jsonl and the
fulcrum-grok-meter cache.
"""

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
    parse_iso_or_epoch,
)
from ai_usage.providers import grok_auth

BILLING_URL = "https://cli-chat-proxy.grok.com/v1/billing?format=credits"
USER_AGENT = "desktop-cards-ai-usage"


def _grok_dir() -> Path:
    for env in ("GROK_HOME", "OMARCHY_AGENT_GROK_HOME"):
        val = os.environ.get(env)
        if val:
            return Path(val)
    return Path.home() / ".grok"


def _meter_file() -> Path:
    base = os.environ.get("FULCRUM_GROK_METER_DIR")
    if base:
        return Path(base) / "latest.json"
    return Path.home() / ".fulcrum-grok-meter" / "latest.json"


def _read_meter_cache() -> tuple[dict[str, Any] | None, str | None]:
    path = _meter_file()
    if not path.exists():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    plan = data.get("plan") if isinstance(data, dict) else None
    if not isinstance(plan, dict):
        return None, None
    return plan, plan.get("fetchedAt")


def _val(raw: Any) -> Any:
    """Money fields are logged as {"val": N}."""
    return raw.get("val") if isinstance(raw, dict) else None


def _plan_from_config(config: dict[str, Any], tier: str | None) -> dict[str, Any]:
    """The billing ``config`` object, as answered by the endpoint and as logged by the CLI."""
    used = float(config["creditUsagePercent"])
    period = config.get("currentPeriod") or {}
    period_type = str(period.get("type") or "").replace("USAGE_PERIOD_TYPE_", "").lower()
    return {
        "tier": tier,
        "usedPct": used,
        "leftPct": clamp_pct(100.0 - used),
        "periodType": period_type or "weekly",
        "periodEnd": period.get("end") or config.get("billingPeriodEnd"),
        "prepaidBalanceUsd": _val(config.get("prepaidBalance")),
        "onDemandCapUsd": _val(config.get("onDemandCap")),
        "onDemandUsedUsd": _val(config.get("onDemandUsed")),
    }


def _plan_from_log_line(line: str) -> tuple[dict[str, Any], str | None] | None:
    try:
        obj = json.loads(line)
        ctx = obj.get("ctx")
        plan = _plan_from_config(ctx["config"], ctx.get("subscriptionTier"))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return plan, obj.get("ts")


def _read_unified_log() -> tuple[dict[str, Any] | None, str | None]:
    """The last billing record. The whole log is scanned: these lines are rare and can be far from the end."""
    found: tuple[dict[str, Any] | None, str | None] = (None, None)
    try:
        with (_grok_dir() / "logs" / "unified.jsonl").open(encoding="utf-8", errors="ignore") as f:
            for line in f:
                if "billing: fetched credits config" in line:
                    found = _plan_from_log_line(line) or found
    except OSError:
        pass
    return found


def _local_reading() -> ProviderUsage:
    """What the CLI last fetched, dated when it did."""
    meter_plan, meter_ts = _read_meter_cache()
    log_plan, log_ts = _read_unified_log()

    chosen = meter_plan
    source = "grok-meter"
    chosen_ts = meter_ts

    if log_plan is not None:
        m_dt = parse_iso_or_epoch(meter_ts)
        l_dt = parse_iso_or_epoch(log_ts)
        if chosen is None or (l_dt is not None and (m_dt is None or l_dt > m_dt)):
            chosen = log_plan
            source = "grok-log"
            chosen_ts = log_ts

    if not chosen:
        return ProviderUsage(
            provider="grok",
            display_name="Grok",
            source="grok-local",
            error="No Grok billing data found in ~/.fulcrum-grok-meter or ~/.grok/logs/unified.jsonl",
        )

    return _usage(chosen, source, chosen_ts or "")  # unknown age, never "now"


def _usage(chosen: dict[str, Any], source: str, fetched_at: str) -> ProviderUsage:
    used_raw = chosen.get("usedPct")
    left_raw = chosen.get("leftPct")
    if used_raw is None and left_raw is None:
        return ProviderUsage(
            provider="grok",
            display_name="Grok",
            plan=chosen.get("tier"),
            source=source,
            error="Grok billing record has no percentage fields",
        )

    used = clamp_pct(float(used_raw)) if used_raw is not None else clamp_pct(100.0 - float(left_raw))
    rem = clamp_pct(float(left_raw)) if left_raw is not None else clamp_pct(100.0 - used)
    period_type = str(chosen.get("periodType") or "weekly")
    windows = [
        QuotaWindow(
            label=f"{period_type} plan",
            used_pct=used,
            remaining_pct=rem,
            resets_at=chosen.get("periodEnd"),
            window_label=period_type,
        )
    ]

    extra: dict[str, Any] = {}
    if chosen.get("prepaidBalanceUsd") is not None:
        # Cents, despite the *Usd key: {"val": 49} is $0.49.
        extra["prepaid_usd"] = round(float(chosen["prepaidBalanceUsd"]) / 100.0, 2)
    # The on-demand unit is unverified, so these are passed on as logged, for --json readers only.
    for field, key in (("onDemandUsedUsd", "ondemand_used_raw"), ("onDemandCapUsd", "ondemand_cap_raw")):
        if chosen.get(field) is not None:
            extra[key] = chosen[field]

    return ProviderUsage(
        provider="grok",
        display_name="Grok",
        plan=chosen.get("tier"),
        windows=windows,
        source=source,
        fetched_at=fetched_at,
        extra=extra,
    )


def _load_token() -> str | None:
    """The key of the single login in auth.json."""
    try:
        data = json.loads((_grok_dir() / "auth.json").read_text(encoding="utf-8"))
        [entry] = data.values()
        key = entry["key"]
    except (OSError, AttributeError, KeyError, TypeError, ValueError):
        return None
    return key if isinstance(key, str) and key else None


def _fetch_live(token: str, tier: str | None) -> ProviderUsage:
    req = urllib.request.Request(BILLING_URL, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    req.add_unredirected_header("Authorization", f"Bearer {token}")  # never follows a redirect elsewhere
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    plan = _plan_from_config(data["config"], tier)
    return _usage(plan, "grok-api", datetime.now(timezone.utc).isoformat())


def _fetch_renewing(token: str, tier: str | None) -> ProviderUsage:
    """The live figure, renewing the key at most once: before asking if it has expired, else if it is refused."""
    renewable = grok_auth.enabled()
    trouble = None
    if renewable and grok_auth.expired(_grok_dir()):
        renewable = False
        try:
            token = grok_auth.renew(_grok_dir())
        except grok_auth.RenewError as exc:
            trouble = exc  # still ask: the clock here may be the thing that is wrong
    try:
        try:
            return _fetch_live(token, tier)
        except urllib.error.HTTPError as exc:
            if exc.code != 401 or not renewable:
                raise
            try:
                token = grok_auth.renew(_grok_dir(), rejected=token)
            except grok_auth.RenewError as failure:
                trouble = failure
                raise exc from None
            return _fetch_live(token, tier)
    except Exception as exc:
        exc.renewal = trouble  # type: ignore[attr-defined]
        raise


def fetch(offline: bool = False) -> ProviderUsage:
    local = _local_reading()
    token = None if offline else _load_token()
    if offline:
        reason = "Offline mode"
    elif token is None:
        reason = "No Grok login in auth.json"
    else:
        try:
            return _fetch_renewing(token, local.plan)  # the answer has no tier; the CLI's log does
        except urllib.error.HTTPError as exc:
            reason = f"HTTP {exc.code} from Grok billing API"
            failure = exc
        except Exception as exc:  # noqa: BLE001 - only the type: some messages quote the request headers
            reason = f"Grok billing request failed ({type(exc).__name__})"
            failure = exc
        if renewal := getattr(failure, "renewal", None):
            reason += f"; key not renewed: {renewal}"
    if local.error:
        local.error = f"{reason}; {local.error}"
    else:
        local.stale = True  # so it never replaces a newer snapshot in the cache
        local.extra["api_fallback_reason"] = reason
    return local
