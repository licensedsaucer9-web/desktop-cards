"""Grok CLI usage provider (reads local fulcrum-grok-meter cache & ~/.grok/logs/unified.jsonl).

Both are records of the last time the Grok CLI itself asked xAI for billing; nothing here asks xAI.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ai_usage.models import (
    ProviderUsage,
    QuotaWindow,
    clamp_pct,
    parse_iso_or_epoch,
)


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


def _plan_from_log_line(line: str) -> tuple[dict[str, Any], str | None] | None:
    try:
        obj = json.loads(line)
        ctx = obj.get("ctx")
        config = ctx["config"]
        used = float(config["creditUsagePercent"])
        period = config.get("currentPeriod") or {}
        period_type = str(period.get("type") or "").replace("USAGE_PERIOD_TYPE_", "").lower()
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    plan = {
        "tier": ctx.get("subscriptionTier"),
        "usedPct": used,
        "leftPct": clamp_pct(100.0 - used),
        "periodType": period_type or "weekly",
        "periodEnd": period.get("end") or config.get("billingPeriodEnd"),
        "prepaidBalanceUsd": _val(config.get("prepaidBalance")),
        "onDemandCapUsd": _val(config.get("onDemandCap")),
        "onDemandUsedUsd": _val(config.get("onDemandUsed")),
    }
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


def fetch(offline: bool = False) -> ProviderUsage:
    del offline  # 100% local reader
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
        # Grok's billing config reports prepaidBalance in cents despite the *Usd key in fulcrum-grok-meter.
        extra["prepaid_usd"] = round(float(chosen["prepaidBalanceUsd"]) / 100.0, 2)
    if chosen.get("onDemandUsedUsd") is not None:
        extra["ondemand_used_usd"] = round(float(chosen["onDemandUsedUsd"]) / 100.0, 2)
    if chosen.get("onDemandCapUsd") is not None:
        extra["ondemand_cap_usd"] = round(float(chosen["onDemandCapUsd"]) / 100.0, 2)

    return ProviderUsage(
        provider="grok",
        display_name="Grok",
        plan=chosen.get("tier"),
        windows=windows,
        source=source,
        fetched_at=chosen_ts or "",  # unknown age, never "now"
        extra=extra,
    )
