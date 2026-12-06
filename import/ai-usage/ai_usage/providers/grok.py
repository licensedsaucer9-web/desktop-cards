"""Grok CLI usage provider (reads local fulcrum-grok-meter cache & ~/.grok/logs/unified.jsonl)."""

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
    return plan, plan.get("fetchedAt") or data.get("updatedAt")


def _read_unified_log_tail(max_bytes: int = 1024 * 1024) -> tuple[dict[str, Any] | None, str | None]:
    log_path = _grok_dir() / "logs" / "unified.jsonl"
    if not log_path.exists():
        return None, None
    try:
        size = log_path.stat().st_size
        with log_path.open("rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                f.readline()  # discard partial line
            lines = f.read().decode("utf-8", errors="ignore").splitlines()
    except OSError:
        return None, None

    for line in reversed(lines):
        if "billing: fetched credits config" not in line and "creditUsagePercent" not in line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        ctx = obj.get("ctx")
        if isinstance(ctx, str):
            try:
                ctx = json.loads(ctx)
            except json.JSONDecodeError:
                continue
        if not isinstance(ctx, dict):
            continue
        if ctx.get("creditUsagePercent") is None and ctx.get("currentPeriod") is None:
            continue
        used = ctx.get("creditUsagePercent")
        period = ctx.get("currentPeriod") or {}
        tier = ctx.get("subscriptionTier") or ctx.get("tier")
        plan = {
            "tier": tier,
            "usedPct": used,
            "leftPct": clamp_pct(100.0 - float(used)) if used is not None else None,
            "periodType": period.get("periodType") or "weekly",
            "periodEnd": period.get("end") or period.get("periodEnd"),
            "prepaidBalanceUsd": ctx.get("prepaidBalanceUsd"),
            "onDemandCapUsd": ctx.get("onDemandCapUsd"),
            "onDemandUsedUsd": ctx.get("onDemandUsedUsd"),
            "fetchedAt": obj.get("ts"),
        }
        return plan, obj.get("ts")
    return None, None


def fetch(offline: bool = False) -> ProviderUsage:
    del offline  # 100% local reader
    meter_plan, meter_ts = _read_meter_cache()
    log_plan, log_ts = _read_unified_log_tail()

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
        fetched_at=chosen_ts or ProviderUsage(provider="grok", display_name="Grok").fetched_at,
        extra=extra,
    )
