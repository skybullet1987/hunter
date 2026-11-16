#!/usr/bin/env python3
"""Builds the leak-free multi-category historical research SQLite dataset (`@data-eng`).

Populates `data/directional_alpha/historical_dataset.sqlite3` and writes
`data/directional_alpha/data_audit_manifest.json` from:
  1. Stratified multi-category RESOLVED Polymarket markets (`closed=true` across 9 categories,
     spanning multiple months, volume tiers including `<$500` dead/illiquid contracts, short &
     long horizons, NegRisk slates, and `50-50`/void/disputed contracts to prevent survivorship bias).
  2. Two-tier causal CLOB `/prices-history` trajectories (`<=13.5d` `startTs`/`endTs` window at
     `fidelity=15`/`60` + `interval=max&fidelity=720` for multi-month longevity), strictly annotated
     with `is_leak_free_pre_outcome`, `is_post_clinch_or_uma_tail`, and `is_executable_quote=0`.
  3. Genuine observed executable L2 order-book snapshots (`OBSERVED_EXECUTABLE_L2`) combining:
     - Read-only `kraken-finland` `shadow_telemetry.sqlite3` Polymarket Top-10 L2 snapshots,
     - Local `data/cross_venue_shadow_ca_on_live/shadow_telemetry.sqlite3` Polymarket L2 snapshots,
     - Live public CLOB `POST /books` snapshots across all 9 categories (fee-bearing & 0%-fee).
  4. Genuine observed dual-feed CEX + Polymarket L2 ticks & `100ms–30s` shock impulse responses
     (`OBSERVED_EXECUTABLE_L2`) joined with `verified_gamma_resolutions.json` (`3,278` settlements).
  5. External public reference series (`EXTERNAL_PUBLIC_OBSERVED`):
     - Binance public historical `1h` and `1d` spot klines (`BTC`, `ETH`, `SOL`, `XRP`, `DOGE`, `BNB`),
     - Open-Meteo Historical Archive daily `temperature_2m_max` / `min` across 10 airport cities,
     - Scheduled 2026 US Macro / FOMC UTC release timestamps.

Strictly read-only research collection: zero credentials, zero orders, zero production edits.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import hashlib
import json
import math
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import aiohttp  # noqa: E402

from directional_alpha.data_engineering import (  # noqa: E402
    CANONICAL_CATEGORIES,
    DEFAULT_AUDIT_MANIFEST_PATH,
    DEFAULT_HISTORICAL_DB_PATH,
    KMIA_D001_MARKET_IDS,
    QUALITY_EXTERNAL_PUBLIC_OBSERVED,
    QUALITY_OBSERVED_EXECUTABLE_L2,
    QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES,
    QUALITY_UNAVAILABLE,
    build_correlation_cluster_id,
    classify_market_category,
    compute_dataset_summary,
    compute_leak_free_cutoff,
    format_utc_iso,
    initialize_research_db,
    json_dumps,
    json_loads,
    parse_contract_semantics,
    parse_utc_timestamp,
    summarize_binary_l2_book,
)

GAMMA_API_BASE = "https://gamma-api.polymarket.com"
CLOB_API_BASE = "https://clob.polymarket.com"
BINANCE_VISION_BASE = "https://data-api.binance.vision"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

DEFAULT_SCRATCH_PULL_DIR = Path(
    r"C:\Users\Anton\.gemini\antigravity\brain\a6dfc12a-d11c-4337-ae0b-7837701327eb\scratch\remote_pull"
)

# Conservative standard-time UTC offset (hours behind UTC; positive for Western Hemisphere)
# Ensures `weather_daily.ts_unix` is strictly AFTER local 23:59:59 (`RT-13` anti-lookahead!).
STATION_WEST_UTC_LAG_HOURS: Dict[str, float] = {
    "KLGA": 5.0,
    "KMIA": 5.0,
    "KORD": 6.0,
    "KDAL": 6.0,
    "KLAX": 8.0,
    "SAEZ": 3.0,
    "EGLC": 0.0,
    "LFPB": 0.0,
    "RJTT": -9.0,
    "RKSI": -9.0,
}
WEATHER_ARCHIVE_STATIONS: Dict[str, Tuple[float, float, str, str]] = {
    "KLGA": (40.7769, -73.8740, "America/New_York", "NYC"),
    "KORD": (41.9742, -87.9073, "America/Chicago", "Chicago"),
    "KMIA": (25.7959, -80.2870, "America/New_York", "Miami"),
    "KLAX": (33.9425, -118.4081, "America/Los_Angeles", "Los Angeles"),
    "KDAL": (32.8471, -96.8518, "America/Chicago", "Dallas"),
    "EGLC": (51.5053, 0.0553, "Europe/London", "London"),
    "RJTT": (35.5523, 139.7798, "Asia/Tokyo", "Tokyo"),
    "RKSI": (37.4602, 126.4407, "Asia/Seoul", "Seoul"),
    "LFPB": (48.9694, 2.4414, "Europe/Paris", "Paris"),
    "SAEZ": (-34.8222, -58.5358, "America/Argentina/Buenos_Aires", "Buenos Aires"),
}

# Verified 2026 US Macro & FOMC Scheduled Release Timestamps (BLS 08:30 ET & FOMC 14:00 ET)
MACRO_RELEASE_CALENDAR_2026: List[Tuple[str, str, str, float]] = [
    # (event_type, period_label, release_utc_iso, value_indicator)
    ("FOMC_RATE_DECISION", "2026-01", "2026-01-28T19:00:00Z", 1.0),
    ("FOMC_RATE_DECISION", "2026-03", "2026-03-18T18:00:00Z", 1.0),
    ("FOMC_RATE_DECISION", "2026-05", "2026-05-06T18:00:00Z", 1.0),
    ("FOMC_RATE_DECISION", "2026-06", "2026-06-17T18:00:00Z", 1.0),
    ("FOMC_RATE_DECISION", "2026-07", "2026-07-29T18:00:00Z", 1.0),
    ("FOMC_RATE_DECISION", "2026-09", "2026-09-16T18:00:00Z", 1.0),
    ("FOMC_RATE_DECISION", "2026-11", "2026-11-04T19:00:00Z", 1.0),
    ("US_CPI_RELEASE", "2026-05", "2026-06-10T12:30:00Z", 1.0),
    ("US_CPI_RELEASE", "2026-06", "2026-07-14T12:30:00Z", 1.0),
    ("US_CPI_RELEASE", "2026-07", "2026-08-12T12:30:00Z", 1.0),
    ("US_CPI_RELEASE", "2026-08", "2026-09-11T12:30:00Z", 1.0),
    ("US_CPI_RELEASE", "2026-09", "2026-10-14T12:30:00Z", 1.0),
    ("US_CPI_RELEASE", "2026-10", "2026-11-12T13:30:00Z", 1.0),
    ("US_NFP_EMPLOYMENT", "2026-05", "2026-06-05T12:30:00Z", 1.0),
    ("US_NFP_EMPLOYMENT", "2026-06", "2026-07-02T12:30:00Z", 1.0),
    ("US_NFP_EMPLOYMENT", "2026-07", "2026-08-07T12:30:00Z", 1.0),
    ("US_NFP_EMPLOYMENT", "2026-08", "2026-09-04T12:30:00Z", 1.0),
    ("US_NFP_EMPLOYMENT", "2026-09", "2026-10-02T12:30:00Z", 1.0),
    ("US_NFP_EMPLOYMENT", "2026-10", "2026-11-06T13:30:00Z", 1.0),
]


def _safe_list_field(val: Any) -> List[Any]:
    if val is None:
        return []
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return []
        try:
            parsed = json_loads(s)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return []


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        v = float(val)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


async def _http_get_json(
    session: aiohttp.ClientSession,
    url: str,
    params: Optional[Mapping[str, Any]] = None,
    retries: int = 2,
) -> Any:
    for attempt in range(retries + 1):
        try:
            async with session.get(url, params=params) as resp:
                if resp.status == 200:
                    raw = await resp.read()
                    return json_loads(raw)
                if resp.status in (429, 500, 502, 503, 504) and attempt < retries:
                    await asyncio.sleep(0.35 * (attempt + 1))
                    continue
                return None
        except Exception:
            if attempt < retries:
                await asyncio.sleep(0.3 * (attempt + 1))
                continue
            return None
    return None


async def _http_post_json(
    session: aiohttp.ClientSession,
    url: str,
    payload: Any,
    retries: int = 2,
) -> Any:
    body_bytes = json_dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    for attempt in range(retries + 1):
        try:
            async with session.post(url, data=body_bytes, headers=headers) as resp:
                if resp.status == 200:
                    raw = await resp.read()
                    return json_loads(raw)
                if resp.status in (429, 500, 502, 503, 504) and attempt < retries:
                    await asyncio.sleep(0.4 * (attempt + 1))
                    continue
                return None
        except Exception:
            if attempt < retries:
                await asyncio.sleep(0.3 * (attempt + 1))
                continue
            return None
    return None


# ---------------------------------------------------------------------------
# Step 1: Stratified Multi-Category Resolved Market Discovery
# ---------------------------------------------------------------------------


def _extract_v2_fee_params(
    m: Mapping[str, Any],
    category: str,
) -> Tuple[int, str, float, float, float, float, float]:
    """Extracts `(fees_enabled, fee_type, fee_rate, fee_exponent, maker_rebate_rate, maker_bps, taker_bps)`.

    Note (`@microstructure` #11 & `@red-team` #12 / `RT-03`):
      - Gamma `makerBaseFee=1000` / `takerBaseFee=1000` is a Protocol V2 curved-fee sentinel
        (`fee_ps = fee_rate * (p*(1-p))**fee_exponent`), NOT a 10% flat fee; makers pay `0.0` bps!
      - Rows with `feeType == 'zero_fees'` or `feeSchedule.rate == 0` have `0.0` fee (`fees_enabled = 0`).
    """
    raw_fees_enabled = bool(m.get("feesEnabled"))
    fee_type = str(m.get("feeType") or ("zero_fees" if not raw_fees_enabled else "dynamic_clob")).strip()
    ft_low = fee_type.lower()
    if (not raw_fees_enabled) or ft_low in ("zero_fees", "zero_fee", "none", "0"):
        return 0, "zero_fees", 0.0, 1.0, 0.0, 0.0, 0.0

    sched = m.get("feeSchedule")
    if isinstance(sched, str):
        try:
            sched = json_loads(sched)
        except Exception:
            sched = None
    if isinstance(sched, Mapping) and sched.get("rate") is not None:
        rate = _safe_float(sched.get("rate"), 0.0)
        if rate <= 0.0:
            return 0, "zero_fees", 0.0, 1.0, 0.0, 0.0, 0.0
        exp = _safe_float(sched.get("exponent"), 1.0) or 1.0
        reb = _safe_float(sched.get("rebateRate"), 0.0)
        taker_sentinel = _safe_float(m.get("takerBaseFee"), 0.0)
        return 1, fee_type, rate, exp, reb, 0.0, taker_sentinel

    # Fallback V2 schedule map verified against live Gamma/CLOB (`maker_base_fee_bps = 0.0`)
    taker_sentinel = _safe_float(m.get("takerBaseFee"), 0.0)
    if "crypto" in ft_low or category == "crypto":
        return 1, fee_type, 0.07, 1.0, 0.20, 0.0, taker_sentinel
    if "sports_fees_v2" in ft_low or "nfl" in ft_low:
        return 1, fee_type, 0.03, 1.0, 0.20, 0.0, taker_sentinel
    if category in ("politics", "finance", "tech_ai") or any(k in ft_low for k in ("politics", "finance", "tech", "mentions")):
        return 1, fee_type, 0.04, 1.0, 0.25, 0.0, taker_sentinel
    return 1, fee_type, 0.05, 1.0, 0.20, 0.0, taker_sentinel


def _normalize_gamma_resolved_market(
    m: Mapping[str, Any],
    ev: Optional[Mapping[str, Any]] = None,
    source_origin: str = "gamma_public_closed_events",
    force_disputed_inclusion: bool = False,
    now_ref_ts: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    market_id = str(m.get("id") or m.get("market_id") or "").strip()
    if not market_id:
        return None
    outcomes = [str(x) for x in _safe_list_field(m.get("outcomes"))]
    tokens = [str(x) for x in _safe_list_field(m.get("clobTokenIds"))]
    prices_raw = _safe_list_field(m.get("outcomePrices"))
    if len(outcomes) != 2 or len(tokens) != 2:
        return None
    if not tokens[0] or not tokens[1]:
        return None

    uma_status = str(m.get("umaResolutionStatus") or "").strip().lower()
    is_kmia_d001 = market_id in KMIA_D001_MARKET_IDS
    is_disputed = bool(uma_status == "disputed" or is_kmia_d001)

    p0 = _safe_float(prices_raw[0], -1.0) if len(prices_raw) >= 1 else -1.0
    p1 = _safe_float(prices_raw[1], -1.0) if len(prices_raw) >= 2 else -1.0

    # Determine official settlement payouts
    is_void_5050 = False
    if is_disputed:
        winning_idx = -1
        winning_label = "DISPUTED_UNSETTLED"
        pay0, pay1 = 0.0, 0.0
    elif p0 >= 0.95 and p1 <= 0.05:
        winning_idx = 0
        winning_label = outcomes[0]
        pay0, pay1 = 1.0, 0.0
    elif p1 >= 0.95 and p0 <= 0.05:
        winning_idx = 1
        winning_label = outcomes[1]
        pay0, pay1 = 0.0, 1.0
    elif 0.45 <= p0 <= 0.55 and 0.45 <= p1 <= 0.55:
        winning_idx = -1
        winning_label = "VOID_50_50"
        pay0, pay1 = 0.5, 0.5
        is_void_5050 = True
    else:
        if not force_disputed_inclusion:
            return None
        winning_idx = -1
        winning_label = "UNSETTLED"
        pay0, pay1 = 0.0, 0.0

    ev_dict = ev or {}
    event_id = str(ev_dict.get("id") or m.get("eventId") or f"mkt_{market_id}").strip()
    event_slug = str(ev_dict.get("slug") or m.get("slug") or "").strip()
    event_title = str(ev_dict.get("title") or "").strip()
    market_slug = str(m.get("slug") or event_slug or market_id).strip()
    condition_id = str(m.get("conditionId") or "").strip()
    question = str(m.get("question") or event_title or market_slug).strip()

    raw_tags = ev_dict.get("tags") or m.get("tags") or []
    tag_strings: List[str] = []
    if isinstance(raw_tags, list):
        for t in raw_tags:
            if isinstance(t, Mapping):
                if t.get("slug"):
                    tag_strings.append(str(t["slug"]))
                if t.get("label"):
                    tag_strings.append(str(t["label"]))
            elif isinstance(t, str):
                tag_strings.append(t)

    cat, subcat = classify_market_category(
        question=question,
        slug=f"{event_slug} {market_slug}",
        tags=tag_strings,
        event_title=event_title,
        raw_category=str(ev_dict.get("category") or m.get("category") or ""),
    )

    sem = parse_contract_semantics(
        question=question,
        outcomes=outcomes,
        group_item_title=str(m.get("groupItemTitle") or ""),
        neg_risk_other=bool(m.get("negRiskOther")),
    )

    created_ts = (
        parse_utc_timestamp(m.get("createdAt"))
        or parse_utc_timestamp(ev_dict.get("createdAt"))
        or parse_utc_timestamp(m.get("startDate"))
    )
    start_ts = (
        parse_utc_timestamp(m.get("gameStartTime"))
        or parse_utc_timestamp(m.get("eventStartTime"))
        or parse_utc_timestamp(m.get("startDate"))
        or created_ts
    )
    scheduled_end_ts = parse_utc_timestamp(m.get("endDate")) or parse_utc_timestamp(ev_dict.get("endDate"))
    closed_ts = parse_utc_timestamp(m.get("closedTime")) or parse_utc_timestamp(ev_dict.get("closedTime"))

    if created_ts is None:
        if scheduled_end_ts is not None:
            created_ts = scheduled_end_ts - 86400.0
        elif closed_ts is not None:
            created_ts = closed_ts - 86400.0
        else:
            return None

    # Ensure created_ts precedes terminal timestamps
    terminal_ref = min(
        [t for t in (scheduled_end_ts, closed_ts) if t is not None and t > 0] or [created_ts + 3600.0]
    )
    if created_ts >= terminal_ref:
        created_ts = terminal_ref - 3600.0

    auto_res = bool(m.get("automaticallyResolved") or ev_dict.get("automaticallyResolved"))
    max_ref = now_ref_ts if now_ref_ts is not None else time.time()
    cutoff = compute_leak_free_cutoff(
        created_ts=created_ts,
        scheduled_end_ts=scheduled_end_ts,
        closed_ts=closed_ts,
        automatically_resolved=auto_res,
        sorted_price_points=(),
        max_reference_ts=max_ref,
    )

    vol_usd = max(0.0, _safe_float(m.get("volumeNum", m.get("volume")), 0.0))
    liq_usd = max(0.0, _safe_float(m.get("liquidityNum", m.get("liquidity")), 0.0))
    if vol_usd < 500.0:
        vol_stratum = "LOW_LT_500"
    elif vol_usd <= 25_000.0:
        vol_stratum = "MID_500_25K"
    else:
        vol_stratum = "HIGH_GT_25K"

    dur_hours = max(0.01, (cutoff.effective_cutoff_ts - created_ts) / 3600.0)
    if dur_hours < 24.0:
        dur_stratum = "INTRADAY_LT_24H"
    elif dur_hours <= 336.0:
        dur_stratum = "SHORT_1D_14D"
    else:
        dur_stratum = "LONG_GT_14D"

    fees_enabled, fee_type, fee_rate, fee_exp, rebate_rate, maker_bps, taker_bps = _extract_v2_fee_params(m, cat)
    tick_size = _safe_float(m.get("orderPriceMinTickSize"), 0.01)
    if tick_size <= 0.0:
        tick_size = 0.01
    min_order_size = _safe_float(m.get("orderMinSize"), 5.0)
    if min_order_size <= 0.0:
        min_order_size = 5.0

    neg_risk = 1 if bool(m.get("negRisk") or ev_dict.get("negRisk")) else 0
    neg_risk_mkt_id = str(m.get("negRiskMarketID") or ev_dict.get("negRiskMarketID") or "").strip()
    cluster_id = build_correlation_cluster_id(
        event_id=event_id,
        category=cat,
        slug=event_slug or market_slug,
        scheduled_end_ts=cutoff.effective_cutoff_ts,
        neg_risk_market_id=neg_risk_mkt_id,
    )
    res_month = (format_utc_iso(cutoff.effective_cutoff_ts) or "2026-11")[:7]
    res_source = str(m.get("resolutionSource") or ev_dict.get("resolutionSource") or "UMA_OPTIMISTIC_ORACLE")[:300]

    return {
        "market_id": market_id,
        "event_id": event_id,
        "event_slug": event_slug,
        "market_slug": market_slug,
        "condition_id": condition_id,
        "correlation_cluster_id": cluster_id,
        "category": cat,
        "subcategory": subcat,
        "question": question,
        "outcomes_json": json_dumps(list(sem.outcomes)),
        "outcome_0_label": sem.outcomes[0],
        "outcome_1_label": sem.outcomes[1],
        "token_0_id": tokens[0],
        "token_1_id": tokens[1],
        "is_standard_yes_no": 1 if sem.is_standard_yes_no else 0,
        "has_negation_semantics": 1 if sem.has_negation_semantics else 0,
        "semantic_type": sem.semantic_type,
        "neg_risk": neg_risk,
        "is_other_or_placeholder": 1 if sem.is_other_or_placeholder else 0,
        "resolution_source": res_source,
        "created_ts": round(created_ts, 3),
        "start_ts": round(start_ts, 3) if start_ts else None,
        "scheduled_end_ts": round(scheduled_end_ts, 3) if scheduled_end_ts else None,
        "closed_ts": round(closed_ts, 3) if closed_ts else None,
        "effective_cutoff_ts": round(cutoff.effective_cutoff_ts, 3),
        "uma_pre_close_buffer_sec": round(cutoff.uma_pre_close_buffer_sec, 1),
        "terminal_absorption_ts": None,
        "safe_decision_cutoff_ts": round(cutoff.safe_decision_cutoff_ts, 3),
        "resolution_month": res_month,
        "duration_hours": round(dur_hours, 3),
        "volume_usd": round(vol_usd, 2),
        "liquidity_final_usd": round(liq_usd, 2),
        "volume_stratum": vol_stratum,
        "duration_stratum": dur_stratum,
        "fees_enabled": fees_enabled,
        "fee_type": fee_type,
        "fee_rate": fee_rate,
        "fee_exponent": fee_exp,
        "maker_rebate_rate": rebate_rate,
        "maker_base_fee_bps": maker_bps,
        "taker_base_fee_bps": taker_bps,
        "tick_size": tick_size,
        "min_order_size": min_order_size,
        "uma_resolution_status": uma_status or "resolved",
        "winning_index": winning_idx,
        "winning_label": winning_label,
        "outcome_0_payout": pay0,
        "outcome_1_payout": pay1,
        "is_void_or_50_50": 1 if is_void_5050 else 0,
        "is_disputed_or_frozen": 1 if is_disputed else 0,
        "automatically_resolved": auto_res,
        "source_origin": source_origin,
        "data_quality_class": QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES,
    }


async def discover_stratified_resolved_markets(
    session: aiohttp.ClientSession,
    target_total: int = 1350,
) -> List[Dict[str, Any]]:
    """Discovers a stratified, survivorship-bias-controlled universe of resolved contracts across all 9 categories."""
    queries: List[Dict[str, Any]] = []

    # 1. Category tag sweeps across both high-volume AND chronological recent/older closed events
    tag_sweeps = [
        "politics",
        "elections",
        "us-politics",
        "crypto",
        "bitcoin",
        "ethereum",
        "solana",
        "economy",
        "fed",
        "inflation",
        "tariffs",
        "finance",
        "stocks",
        "earnings",
        "commodities",
        "weather",
        "geopolitics",
        "middle-east",
        "ukraine",
        "world",
        "ai",
        "tech",
        "science",
        "culture",
        "pop-culture",
        "entertainment",
        "nba",
        "nfl",
        "soccer",
        "esports",
        "ufc",
    ]
    for tag in tag_sweeps:
        queries.append({"closed": "true", "tag_slug": tag, "limit": 60, "order": "closedTime", "ascending": "false"})
        queries.append({"closed": "true", "tag_slug": tag, "limit": 50, "order": "volume", "ascending": "false"})

    # 2. Multi-month regime sweeps (June -> Nov 2026) including LOW-volume (`ascending=true`) for survivorship control!
    month_windows = [
        ("2026-06-01T00:00:00Z", "2026-07-15T00:00:00Z"),
        ("2026-07-15T00:00:00Z", "2026-08-31T23:59:59Z"),
        ("2026-09-01T00:00:00Z", "2026-09-30T23:59:59Z"),
        ("2026-10-01T00:00:00Z", "2026-10-20T23:59:59Z"),
        ("2026-10-21T00:00:00Z", "2026-11-02T23:59:59Z"),
        ("2026-11-03T00:00:00Z", "2026-11-12T14:00:00Z"),
    ]
    for dmin, dmax in month_windows:
        queries.append(
            {"closed": "true", "end_date_min": dmin, "end_date_max": dmax, "limit": 80, "order": "volume", "ascending": "false"}
        )
        # Explicit low-volume / dead / illiquid market sweep per month (`RT-05` anti-survivorship!)
        queries.append(
            {"closed": "true", "end_date_min": dmin, "end_date_max": dmax, "limit": 45, "order": "volume", "ascending": "true"}
        )

    sem = asyncio.Semaphore(14)

    async def _run_q(params: Dict[str, Any]) -> List[Dict[str, Any]]:
        async with sem:
            res = await _http_get_json(session, f"{GAMMA_API_BASE}/events", params=params)
            return res if isinstance(res, list) else []

    batches = await asyncio.gather(*(_run_q(q) for q in queries))

    # Also explicitly fetch the 2 D-001 disputed KMIA markets + past-expiry disputed/50-50 markets
    now_ref_ts = time.time()
    special_ids: List[str] = list(KMIA_D001_MARKET_IDS)
    reg_db = REPO_ROOT / "data" / "universe" / "market_registry.sqlite3"
    if reg_db.exists():
        try:
            rcon = sqlite3.connect(f"file:{reg_db.as_posix()}?mode=ro", uri=True)
            for (mid,) in rcon.execute(
                """
                SELECT market_id FROM markets
                WHERE (uma_resolution_status = 'disputed' OR is_50_50_outcome = 1)
                  AND end_ts IS NOT NULL AND end_ts <= ?
                LIMIT 20
                """,
                (now_ref_ts,),
            ):
                if str(mid) not in special_ids:
                    special_ids.append(str(mid))
            rcon.close()
        except Exception:
            pass

    async def _fetch_mkt_by_id(mid: str) -> Optional[Dict[str, Any]]:
        async with sem:
            data = await _http_get_json(session, f"{GAMMA_API_BASE}/markets/{mid}")
            return data if isinstance(data, dict) else None

    special_raw = await asyncio.gather(*(_fetch_mkt_by_id(mid) for mid in special_ids))

    candidates_by_id: Dict[str, Dict[str, Any]] = {}
    per_event_counts: Dict[str, int] = collections.Counter()

    # First register special past-expiry disputed / 50-50 markets (`RT-04` / `RT-05` coverage)
    for m_raw in special_raw:
        if not m_raw:
            continue
        norm = _normalize_gamma_resolved_market(
            m_raw,
            ev=None,
            source_origin="gamma_disputed_and_void_audit",
            force_disputed_inclusion=True,
            now_ref_ts=now_ref_ts,
        )
        if norm and norm["effective_cutoff_ts"] <= now_ref_ts:
            candidates_by_id[norm["market_id"]] = norm

    # Process event batches, capping legs per event to <= 5 so cluster diversity is maximized
    for ev_list in batches:
        for ev in ev_list:
            if not isinstance(ev, Mapping):
                continue
            ev_id = str(ev.get("id") or "")
            mkts = ev.get("markets") or []
            if not isinstance(mkts, list):
                continue
            for m in mkts:
                if not isinstance(m, Mapping):
                    continue
                mid = str(m.get("id") or "")
                if not mid or mid in candidates_by_id:
                    continue
                if ev_id and per_event_counts[ev_id] >= 5:
                    continue
                norm = _normalize_gamma_resolved_market(
                    m,
                    ev=ev,
                    source_origin="gamma_public_closed_events",
                    now_ref_ts=now_ref_ts,
                )
                if norm is not None:
                    # Prefer 2026 resolved markets & strictly enforce past cutoff <= now_ref_ts
                    if norm["effective_cutoff_ts"] < 1767225600 or norm["effective_cutoff_ts"] > now_ref_ts:
                        continue
                    candidates_by_id[mid] = norm
                    if ev_id:
                        per_event_counts[ev_id] += 1

    # Stratified balanced selection across all 9 canonical categories
    by_cat: Dict[str, List[Dict[str, Any]]] = {c: [] for c in CANONICAL_CATEGORIES}
    for item in candidates_by_id.values():
        by_cat.setdefault(item["category"], []).append(item)

    selected: Dict[str, Dict[str, Any]] = {}
    # Always keep disputed/void audit contracts
    for item in candidates_by_id.values():
        if item["is_disputed_or_frozen"] or item["is_void_or_50_50"]:
            selected[item["market_id"]] = item

    per_cat_quota = max(130, target_total // len(CANONICAL_CATEGORIES))
    for cat in CANONICAL_CATEGORIES:
        pool = by_cat.get(cat, [])
        if not pool:
            continue
        # Sort deterministically by (resolution_month, volume_stratum diversity, market_id)
        low_v = sorted([x for x in pool if x["volume_stratum"] == "LOW_LT_500"], key=lambda x: x["effective_cutoff_ts"])
        mid_v = sorted([x for x in pool if x["volume_stratum"] == "MID_500_25K"], key=lambda x: x["effective_cutoff_ts"])
        high_v = sorted([x for x in pool if x["volume_stratum"] == "HIGH_GT_25K"], key=lambda x: x["effective_cutoff_ts"])

        # Interleave across volume tiers (20% low-vol, 40% mid-vol, 40% high-vol) & months
        cat_picked: List[Dict[str, Any]] = []
        q_low = max(15, int(0.20 * per_cat_quota))
        q_mid = max(45, int(0.40 * per_cat_quota))
        q_high = max(50, per_cat_quota - q_low - q_mid)

        def _evenly_spaced(items: List[Dict[str, Any]], k: int) -> List[Dict[str, Any]]:
            if len(items) <= k:
                return list(items)
            step = len(items) / float(k)
            return [items[min(len(items) - 1, int(i * step))] for i in range(k)]

        cat_picked.extend(_evenly_spaced(low_v, q_low))
        cat_picked.extend(_evenly_spaced(mid_v, q_mid))
        cat_picked.extend(_evenly_spaced(high_v, q_high))

        # Top up from remaining pool if any tier had fewer items than quota
        picked_ids = {x["market_id"] for x in cat_picked}
        if len(cat_picked) < per_cat_quota:
            rem = [x for x in sorted(pool, key=lambda r: r["effective_cutoff_ts"]) if x["market_id"] not in picked_ids]
            cat_picked.extend(_evenly_spaced(rem, per_cat_quota - len(cat_picked)))

        for x in cat_picked:
            selected[x["market_id"]] = x

    # If still below target_total, top up evenly from remaining non-sports first, then sports
    if len(selected) < target_total:
        extras = [
            x
            for x in sorted(candidates_by_id.values(), key=lambda r: (r["category"] == "sports", r["effective_cutoff_ts"]))
            if x["market_id"] not in selected
        ]
        for x in extras[: (target_total - len(selected))]:
            selected[x["market_id"]] = x

    return sorted(selected.values(), key=lambda r: (r["safe_decision_cutoff_ts"], r["market_id"]))


# ---------------------------------------------------------------------------
# Step 2: Two-Tier Causal CLOB `/prices-history` Fetch
# ---------------------------------------------------------------------------


async def fetch_market_price_trajectory(
    session: aiohttp.ClientSession,
    sem: asyncio.Semaphore,
    mkt: Dict[str, Any],
) -> Tuple[str, List[Tuple[float, float, int]]]:
    """Fetches `(ts_unix, clob_price, fidelity_min)` for `token_0_id` using two-tier causal windows.

    Why two-tier:
       Polymarket CLOB `/prices-history?interval=max&fidelity=60` returns `[]` for markets closed
      >30 days ago, whereas explicit `startTs`/`endTs` (`<=13.5d` span) returns full hourly/15m
      resolution AND `interval=max&fidelity=720` returns full multi-month history from inception!
    """
    tok0 = mkt["token_0_id"]
    created_ts = int(mkt["created_ts"])
    end_ref = int(max(mkt["effective_cutoff_ts"], mkt.get("closed_ts") or 0.0)) + 1800
    lifetime_sec = max(60, end_ref - created_ts)
    MAX_SPAN = 13 * 86400  # Safely inside CLOB's ~14-15d startTs/endTs HTTP 400 limit

    points_by_ts: Dict[int, Tuple[float, int]] = {}

    async with sem:
        if lifetime_sec <= 48 * 3600:
            # Intraday / 48h contract -> 15-min fidelity across full lifetime
            win_start = max(1, created_ts - 300)
            win_end = min(win_start + MAX_SPAN, end_ref)
            res = await _http_get_json(
                session,
                f"{CLOB_API_BASE}/prices-history",
                params={"market": tok0, "startTs": win_start, "endTs": win_end, "fidelity": 15},
            )
            for pt in (res or {}).get("history") or []:
                try:
                    t = int(pt["t"])
                    p = float(pt["p"])
                    if 0.0 <= p <= 1.0:
                        points_by_ts[t] = (p, 15)
                except (KeyError, TypeError, ValueError):
                    continue
        elif lifetime_sec <= MAX_SPAN:
            # Medium contract (2d - 13d) -> 60-min fidelity across full lifetime
            win_start = max(1, created_ts - 600)
            res = await _http_get_json(
                session,
                f"{CLOB_API_BASE}/prices-history",
                params={"market": tok0, "startTs": win_start, "endTs": end_ref, "fidelity": 60},
            )
            for pt in (res or {}).get("history") or []:
                try:
                    t = int(pt["t"])
                    p = float(pt["p"])
                    if 0.0 <= p <= 1.0:
                        points_by_ts[t] = (p, 60)
                except (KeyError, TypeError, ValueError):
                    continue
        else:
            # Long-lived contract (>13d): combine full-life 12h (`fidelity=720`) + final 13d hourly (`fidelity=60`)
            res_macro, res_tail = await asyncio.gather(
                _http_get_json(
                    session,
                    f"{CLOB_API_BASE}/prices-history",
                    params={"market": tok0, "interval": "max", "fidelity": 720},
                ),
                _http_get_json(
                    session,
                    f"{CLOB_API_BASE}/prices-history",
                    params={"market": tok0, "startTs": end_ref - MAX_SPAN, "endTs": end_ref, "fidelity": 60},
                ),
            )
            for pt in (res_macro or {}).get("history") or []:
                try:
                    t = int(pt["t"])
                    p = float(pt["p"])
                    if 0.0 <= p <= 1.0:
                        points_by_ts[t] = (p, 720)
                except (KeyError, TypeError, ValueError):
                    continue
            for pt in (res_tail or {}).get("history") or []:
                try:
                    t = int(pt["t"])
                    p = float(pt["p"])
                    if 0.0 <= p <= 1.0:
                        points_by_ts[t] = (p, 60)
                except (KeyError, TypeError, ValueError):
                    continue

    sorted_pts = [(float(t), round(val[0], 6), int(val[1])) for t, val in sorted(points_by_ts.items())]
    return mkt["market_id"], sorted_pts


# ---------------------------------------------------------------------------
# Step 3: Live + Production Observed Executable L2 Orderbook Snapshots
# ---------------------------------------------------------------------------


async def fetch_live_stratified_l2_snapshots(
    session: aiohttp.ClientSession,
    target_markets: int = 450,
) -> List[Dict[str, Any]]:
    """Queries active multi-category Gamma markets + batched CLOB `POST /books` for genuine L2 depth."""
    tag_queries = [
        "politics",
        "crypto",
        "sports",
        "esports",
        "economy",
        "fed",
        "finance",
        "stocks",
        "weather",
        "geopolitics",
        "ai",
        "tech",
        "science",
        "culture",
    ]
    sem = asyncio.Semaphore(10)

    async def _fetch_active(tag: str) -> List[Dict[str, Any]]:
        async with sem:
            res = await _http_get_json(
                session,
                f"{GAMMA_API_BASE}/events",
                params={"active": "true", "closed": "false", "tag_slug": tag, "limit": 50, "order": "volume24hr", "ascending": "false"},
            )
            return res if isinstance(res, list) else []

    ev_batches = await asyncio.gather(*(_fetch_active(t) for t in tag_queries))
    active_mkts: Dict[str, Dict[str, Any]] = {}
    per_cat_cnt: Dict[str, int] = collections.Counter()

    for ev_list in ev_batches:
        for ev in ev_list:
            if not isinstance(ev, Mapping):
                continue
            raw_tags = ev.get("tags") or []
            t_strs = [str(t.get("slug") or t.get("label") or "") for t in raw_tags if isinstance(t, Mapping)]
            for m in (ev.get("markets") or []):
                if not isinstance(m, Mapping):
                    continue
                if not m.get("enableOrderBook", True) or not m.get("acceptingOrders", True):
                    continue
                mid = str(m.get("id") or "").strip()
                if not mid or mid in active_mkts or mid in KMIA_D001_MARKET_IDS:
                    continue
                toks = [str(x) for x in _safe_list_field(m.get("clobTokenIds"))]
                if len(toks) != 2 or not toks[0] or not toks[1]:
                    continue
                q_txt = str(m.get("question") or ev.get("title") or mid)
                slug = str(m.get("slug") or ev.get("slug") or mid)
                cat, _ = classify_market_category(q_txt, slug=slug, tags=t_strs, event_title=str(ev.get("title") or ""))
                if per_cat_cnt[cat] >= max(60, target_markets // len(CANONICAL_CATEGORIES) + 15):
                    continue
                fees_en, _, f_rate, _, _, _, t_bps = _extract_v2_fee_params(m, cat)
                active_mkts[mid] = {
                    "market_id": mid,
                    "token_yes_id": toks[0],
                    "token_no_id": toks[1],
                    "slug": slug,
                    "category": cat,
                    "question": q_txt,
                    "fees_enabled": fees_en,
                    "fee_rate": f_rate,
                    "taker_base_fee_bps": t_bps,
                    "tick_size": _safe_float(m.get("orderPriceMinTickSize"), 0.01) or 0.01,
                }
                per_cat_cnt[cat] += 1
                if len(active_mkts) >= target_markets:
                    break
            if len(active_mkts) >= target_markets:
                break

    mkt_list = list(active_mkts.values())
    # Batch query BOTH YES and NO token books (`<= 400` tokens per POST /books)
    all_token_reqs: List[Dict[str, str]] = []
    for m in mkt_list:
        all_token_reqs.append({"token_id": m["token_yes_id"]})
        all_token_reqs.append({"token_id": m["token_no_id"]})

    books_by_asset: Dict[str, Mapping[str, Any]] = {}
    for idx in range(0, len(all_token_reqs), 400):
        batch = all_token_reqs[idx : idx + 400]
        resp = await _http_post_json(session, f"{CLOB_API_BASE}/books", batch)
        if isinstance(resp, list):
            for bk in resp:
                if isinstance(bk, Mapping) and bk.get("asset_id"):
                    books_by_asset[str(bk["asset_id"])] = bk

    now_ts = time.time()
    snapshots: List[Dict[str, Any]] = []
    for m in mkt_list:
        bk_y = books_by_asset.get(m["token_yes_id"])
        bk_n = books_by_asset.get(m["token_no_id"])
        if not bk_y:
            continue
        q_ms = int(_safe_float(bk_y.get("timestamp"), now_ts * 1000.0))
        if q_ms < 10_000_000_000:
            q_ms *= 1000
        summ = summarize_binary_l2_book(
            yes_bids_raw=bk_y.get("bids") or [],
            yes_asks_raw=bk_y.get("asks") or [],
            no_bids_raw=(bk_n or {}).get("bids") if bk_n else None,
            no_asks_raw=(bk_n or {}).get("asks") if bk_n else None,
        )
        if summ["yes_best_bid"] is None and summ["yes_best_ask"] is None:
            continue
        uid = f"LIVE_CLOB:{m['market_id']}:{q_ms}"
        snapshots.append(
            {
                "snapshot_uid": uid,
                "ts_unix": round(now_ts, 3),
                "quote_ts_ms": q_ms,
                "market_id": m["market_id"],
                "token_yes_id": m["token_yes_id"],
                "token_no_id": m["token_no_id"],
                "slug": m["slug"],
                "category": m["category"],
                "question": m["question"],
                "fees_enabled": m["fees_enabled"],
                "fee_rate": m["fee_rate"],
                "taker_base_fee_bps": m["taker_base_fee_bps"],
                "tick_size": m["tick_size"],
                "yes_best_bid": summ["yes_best_bid"],
                "yes_best_ask": summ["yes_best_ask"],
                "no_best_bid": summ["no_best_bid"],
                "no_best_ask": summ["no_best_ask"],
                "yes_mid": summ["yes_mid"],
                "yes_spread": summ["yes_spread"],
                "yes_spread_bps": summ["yes_spread_bps"],
                "no_spread_bps": summ["no_spread_bps"],
                "yes_obi_l1": summ["yes_obi_l1"],
                "yes_obi_top5": summ["yes_obi_top5"],
                "yes_microprice": summ["yes_microprice"],
                "l1_yes_bid_usd": summ["l1_yes_bid_usd"],
                "l1_yes_ask_usd": summ["l1_yes_ask_usd"],
                "top5_yes_bid_usd": summ["top5_yes_bid_usd"],
                "top5_yes_ask_usd": summ["top5_yes_ask_usd"],
                "total_depth_usd": summ["total_depth_usd"],
                "vwap_yes_ask_10_usd": summ["vwap_yes_ask_10_usd"],
                "vwap_yes_ask_25_usd": summ["vwap_yes_ask_25_usd"],
                "vwap_yes_ask_100_usd": summ["vwap_yes_ask_100_usd"],
                "vwap_yes_bid_10_usd": summ["vwap_yes_bid_10_usd"],
                "vwap_yes_bid_25_usd": summ["vwap_yes_bid_25_usd"],
                "vwap_yes_bid_100_usd": summ["vwap_yes_bid_100_usd"],
                "l2_levels_json": json_dumps(
                    {
                        "yb": summ["yes_bids"],
                        "ya": summ["yes_asks"],
                        "nb": summ["no_bids"],
                        "na": summ["no_asks"],
                    }
                ),
                "source_origin": "clob_public_books_live_sweep",
                "is_executable_quote": 1,
                "data_quality_class": QUALITY_OBSERVED_EXECUTABLE_L2,
            }
        )
    return snapshots


def load_archived_dominus_l2_and_dual_feed(
    remote_cache_dir: Path,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, int]]:
    """Loads genuine observed Polymarket L2 books & dual-feed CEX/Polymarket ticks from local + pulled caches."""
    l2_rows: List[Dict[str, Any]] = []
    df_rows: List[Dict[str, Any]] = []
    stats = {
        "remote_l2_ingested": 0,
        "local_shadow_l2_ingested": 0,
        "dual_feed_periodic_ingested": 0,
        "dual_feed_shock_ingested": 0,
        "verified_resolutions_loaded": 0,
    }

    # Lookup metadata from local market_registry + remote_market_catalog
    meta_by_mid: Dict[str, Dict[str, Any]] = {}
    cat_file = remote_cache_dir / "remote_market_catalog.json"
    if cat_file.exists():
        try:
            for item in json_loads(cat_file.read_bytes()):
                mid = str(item.get("market_id") or "")
                if mid:
                    c, _ = classify_market_category(
                        str(item.get("title") or ""),
                        slug=str(item.get("slug") or ""),
                        raw_category=str(item.get("category") or ""),
                    )
                    meta_by_mid[mid] = {
                        "question": str(item.get("title") or item.get("slug") or mid),
                        "category": c,
                        "fees_enabled": 0,
                        "fee_rate": 0.0,
                        "taker_base_fee_bps": 0.0,
                        "tick_size": 0.01,
                        "token_yes_id": "",
                        "token_no_id": "",
                    }
        except Exception:
            pass

    reg_db = REPO_ROOT / "data" / "universe" / "market_registry.sqlite3"
    if reg_db.exists():
        try:
            rcon = sqlite3.connect(f"file:{reg_db.as_posix()}?mode=ro", uri=True)
            for r in rcon.execute(
                "SELECT market_id, slug, question, category, token_ids_json, fees_enabled, fee_rate_bps, tick_size, fee_schedule_rate FROM markets WHERE closed = 0"
            ):
                mid = str(r[0])
                toks = _safe_list_field(r[4])
                c, _ = classify_market_category(str(r[2] or ""), slug=str(r[1] or ""), raw_category=str(r[3] or ""))
                f_en = 1 if r[5] else 0
                f_sched = _safe_float(r[8], 0.05 if f_en else 0.0) if f_en else 0.0
                meta_by_mid[mid] = {
                    "question": str(r[2] or r[1] or mid),
                    "category": c,
                    "fees_enabled": f_en,
                    "fee_rate": f_sched,
                    "taker_base_fee_bps": _safe_float(r[6], 0.0),
                    "tick_size": _safe_float(r[7], 0.01) or 0.01,
                    "token_yes_id": str(toks[0]) if len(toks) >= 1 else "",
                    "token_no_id": str(toks[1]) if len(toks) >= 2 else "",
                }
            rcon.close()
        except Exception:
            pass

    def _ingest_shadow_snapshot(raw: Mapping[str, Any], origin: str) -> Optional[Dict[str, Any]]:
        if str(raw.get("venue") or "").lower() != "polymarket":
            return None
        if str(raw.get("data_origin") or "") != "LIVE_VERIFIED":
            return None
        mid = str(raw.get("market_id") or "").strip()
        slug = str(raw.get("slug") or mid).strip()
        l2_obj = json_loads(raw.get("l2_json") or "{}") if isinstance(raw.get("l2_json"), str) else (raw.get("l2_json") or {})
        summ = summarize_binary_l2_book(
            yes_bids_raw=l2_obj.get("yb") or [],
            yes_asks_raw=l2_obj.get("ya") or [],
            no_bids_raw=l2_obj.get("nb") or [],
            no_asks_raw=l2_obj.get("na") or [],
        )
        if summ["yes_best_bid"] is None and summ["yes_best_ask"] is None:
            return None
        m_info = meta_by_mid.get(mid)
        if m_info:
            cat = m_info["category"]
            q_txt = m_info["question"]
            fees_en = m_info["fees_enabled"]
            f_rate = m_info["fee_rate"]
            taker_bps = m_info["taker_base_fee_bps"]
            tick_sz = m_info["tick_size"]
            ty, tn = m_info["token_yes_id"], m_info["token_no_id"]
        else:
            cat, _ = classify_market_category(slug.replace("-", " "), slug=slug)
            q_txt = slug
            fees_en = 0
            f_rate = 0.0
            taker_bps = 0.0
            tick_sz = 0.01
            ty, tn = "", ""
        ts_u = _safe_float(raw.get("ts_unix"), 0.0)
        q_ms = int(_safe_float(raw.get("quote_ts_ms"), ts_u * 1000.0))
        uid = f"{origin}:{mid}:{raw.get('id') or q_ms}"
        return {
            "snapshot_uid": uid,
            "ts_unix": round(ts_u, 3),
            "quote_ts_ms": q_ms,
            "market_id": mid,
            "token_yes_id": ty,
            "token_no_id": tn,
            "slug": slug,
            "category": cat,
            "question": q_txt,
            "fees_enabled": fees_en,
            "fee_rate": f_rate,
            "taker_base_fee_bps": taker_bps,
            "tick_size": tick_sz,
            "yes_best_bid": summ["yes_best_bid"],
            "yes_best_ask": summ["yes_best_ask"],
            "no_best_bid": summ["no_best_bid"],
            "no_best_ask": summ["no_best_ask"],
            "yes_mid": summ["yes_mid"],
            "yes_spread": summ["yes_spread"],
            "yes_spread_bps": summ["yes_spread_bps"],
            "no_spread_bps": summ["no_spread_bps"],
            "yes_obi_l1": summ["yes_obi_l1"],
            "yes_obi_top5": summ["yes_obi_top5"],
            "yes_microprice": summ["yes_microprice"],
            "l1_yes_bid_usd": summ["l1_yes_bid_usd"],
            "l1_yes_ask_usd": summ["l1_yes_ask_usd"],
            "top5_yes_bid_usd": summ["top5_yes_bid_usd"],
            "top5_yes_ask_usd": summ["top5_yes_ask_usd"],
            "total_depth_usd": summ["total_depth_usd"],
            "vwap_yes_ask_10_usd": summ["vwap_yes_ask_10_usd"],
            "vwap_yes_ask_25_usd": summ["vwap_yes_ask_25_usd"],
            "vwap_yes_ask_100_usd": summ["vwap_yes_ask_100_usd"],
            "vwap_yes_bid_10_usd": summ["vwap_yes_bid_10_usd"],
            "vwap_yes_bid_25_usd": summ["vwap_yes_bid_25_usd"],
            "vwap_yes_bid_100_usd": summ["vwap_yes_bid_100_usd"],
            "l2_levels_json": json_dumps(
                {
                    "yb": summ["yes_bids"],
                    "ya": summ["yes_asks"],
                    "nb": summ["no_bids"],
                    "na": summ["no_asks"],
                }
            ),
            "source_origin": origin,
            "is_executable_quote": 1,
            "data_quality_class": QUALITY_OBSERVED_EXECUTABLE_L2,
        }

    # 1. Remote kraken-finland Polymarket L2 snapshots
    rem_l2_file = remote_cache_dir / "remote_polymarket_l2_recent.json"
    if rem_l2_file.exists():
        for raw in json_loads(rem_l2_file.read_bytes()):
            row = _ingest_shadow_snapshot(raw, "kraken_finland_shadow_telemetry_sqlite")
            if row:
                l2_rows.append(row)
                stats["remote_l2_ingested"] += 1

    # 2. Local shadow_telemetry.sqlite3 Polymarket L2 snapshots
    local_shadow_db = REPO_ROOT / "data" / "cross_venue_shadow_ca_on_live" / "shadow_telemetry.sqlite3"
    if local_shadow_db.exists():
        try:
            scon = sqlite3.connect(f"file:{local_shadow_db.as_posix()}?mode=ro", uri=True)
            scon.row_factory = sqlite3.Row
            for r in scon.execute("SELECT * FROM orderbook_snapshots WHERE venue = 'polymarket'"):
                row = _ingest_shadow_snapshot(dict(r), "local_shadow_telemetry_sqlite")
                if row:
                    l2_rows.append(row)
                    stats["local_shadow_l2_ingested"] += 1
            scon.close()
        except Exception:
            pass

    # 3. Load official verified Gamma resolutions (`3,278` crypto 5m/15m/1h/daily markets)
    verified_map: Dict[str, str] = {}
    vg_file = remote_cache_dir / "verified_gamma_resolutions.json"
    if vg_file.exists():
        vg_data = json_loads(vg_file.read_bytes())
        if isinstance(vg_data, Mapping):
            for mid, rec in vg_data.items():
                if isinstance(rec, Mapping) and rec.get("winner") in ("UP", "DOWN", "YES", "NO"):
                    verified_map[str(mid)] = str(rec["winner"])
            stats["verified_resolutions_loaded"] = len(verified_map)

    fin_file = remote_cache_dir / "finalized_market_resolutions_sample.jsonl"
    if fin_file.exists():
        for line in fin_file.read_text("utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json_loads(line)
                mid = str(rec.get("market_id") or "")
                w = str(rec.get("winning_outcome") or "")
                if mid and w in ("UP", "DOWN") and mid not in verified_map:
                    verified_map[mid] = w
            except Exception:
                continue

    def _infer_hz(title: str) -> str:
        low = title.lower()
        if "5m" in low or ("-" in title and any(f":{m:02d}" in title for m in (5, 10, 20, 25, 35, 40, 50, 55))):
            return "5m"
        if "-" in title and ("am et" in low or "pm et" in low) and any(s in title for s in (":15", ":30", ":45")):
            return "15m"
        if "4h" in low:
            return "4h"
        return "1h"

    # 4. Dual-feed periodic telemetry ticks
    df_file = remote_cache_dir / "remote_dual_feed_ticks.jsonl"
    if df_file.exists():
        for idx, line in enumerate(df_file.read_text("utf-8", errors="replace").splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json_loads(line)
                mid = str(rec.get("market_id") or "")
                ts_u = _safe_float(rec.get("timestamp_unix"), 0.0)
                up = rec.get("UP") or {}
                dn = rec.get("DOWN") or {}
                if not mid or ts_u <= 0 or not up:
                    continue
                title = str(rec.get("title") or "")
                asset = str(rec.get("asset") or "BTC").upper()
                hz = str(rec.get("horizon") or _infer_hz(title))
                w = verified_map.get(mid)
                w_pay = (1.0 if w in ("UP", "YES") else 0.0) if w else None
                uid = f"DF_TICK:{asset}:{mid}:{int(ts_u * 1000)}:{idx}"
                df_rows.append(
                    {
                        "tick_uid": uid,
                        "record_kind": "PERIODIC_TELEMETRY",
                        "ts_unix": round(ts_u, 4),
                        "asset": asset,
                        "horizon": hz,
                        "market_id": mid,
                        "condition_id": str(rec.get("condition_id") or ""),
                        "title": title,
                        "seconds_to_expiry": _safe_float(rec.get("seconds_to_expiry"), 0.0),
                        "binance_spot": _safe_float(rec.get("binance_spot"), 0.0),
                        "binance_futures": _safe_float(rec.get("binance_futures"), 0.0) or None,
                        "basis_bps": _safe_float(rec.get("basis_signed_bps"), 0.0),
                        "delta_basis_100ms": _safe_float(rec.get("delta_basis_100ms"), 0.0),
                        "candle_open_spot": _safe_float(rec.get("binance_1h_open"), 0.0) or None,
                        "candle_distance_pct": _safe_float(rec.get("candle_distance_pct"), 0.0),
                        "fee_rate_market": _safe_float((rec.get("fee_metadata") or {}).get("fee_rate_market"), 0.07),
                        "up_best_bid": up.get("best_bid"),
                        "up_best_ask": up.get("best_ask"),
                        "up_spread": up.get("spread"),
                        "up_q_mid": up.get("q_mid"),
                        "up_q_micro": up.get("q_micro"),
                        "up_obi_l1": up.get("obi_l1"),
                        "up_obi_depth": up.get("obi_depth"),
                        "up_age_ask_ms": up.get("age_ask_ms"),
                        "up_vwap_ask_20": up.get("vwap_$20"),
                        "up_vwap_ask_50": up.get("vwap_$50"),
                        "dn_best_bid": dn.get("best_bid"),
                        "dn_best_ask": dn.get("best_ask"),
                        "dn_spread": dn.get("spread"),
                        "dn_obi_l1": dn.get("obi_l1"),
                        "dn_vwap_ask_20": dn.get("vwap_$20"),
                        "dn_vwap_ask_50": dn.get("vwap_$50"),
                        "shock_direction": None,
                        "shock_ofi": None,
                        "impulse_500ms_up_ask": None,
                        "impulse_1s_up_ask": None,
                        "impulse_5s_up_ask": None,
                        "impulse_30s_up_ask": None,
                        "verified_winner": w,
                        "verified_up_payout": w_pay,
                        "l2_raw_json": json_dumps(
                            {
                                "up_bids": (up.get("raw_top_bids") or [])[:5],
                                "up_asks": (up.get("raw_top_asks") or [])[:5],
                                "dn_bids": (dn.get("raw_top_bids") or [])[:5],
                                "dn_asks": (dn.get("raw_top_asks") or [])[:5],
                            }
                        ),
                        "is_executable_quote": 1,
                        "data_quality_class": QUALITY_OBSERVED_EXECUTABLE_L2,
                    }
                )
                stats["dual_feed_periodic_ingested"] += 1
            except Exception:
                continue

    # 5. Dual-feed shock impulse response frames (`100ms, 500ms, 1s, 5s, 30s`)
    sh_file = remote_cache_dir / "remote_shock_responses.jsonl"
    if sh_file.exists():
        for idx, line in enumerate(sh_file.read_text("utf-8", errors="replace").splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json_loads(line)
                mid = str(rec.get("market_id") or "")
                t0 = _safe_float(rec.get("t0_unix"), 0.0)
                pre = rec.get("pre_shock_features_t0") or {}
                up = pre.get("UP") or {}
                dn = pre.get("DOWN") or {}
                ir = rec.get("impulse_response") or {}
                if not mid or t0 <= 0 or not up:
                    continue
                title = str(rec.get("title") or "")
                asset = "ETH" if "ethereum" in title.lower() else ("SOL" if "solana" in title.lower() else ("XRP" if "xrp" in title.lower() else "BTC"))
                hz = _infer_hz(title)
                w = verified_map.get(mid)
                w_pay = (1.0 if w in ("UP", "YES") else 0.0) if w else None
                uid = f"DF_SHOCK:{asset}:{mid}:{int(t0 * 1000)}:{idx}"
                df_rows.append(
                    {
                        "tick_uid": uid,
                        "record_kind": "SHOCK_IMPULSE",
                        "ts_unix": round(t0, 4),
                        "asset": asset,
                        "horizon": hz,
                        "market_id": mid,
                        "condition_id": str(rec.get("condition_id") or ""),
                        "title": title,
                        "seconds_to_expiry": _safe_float(rec.get("seconds_to_expiry"), 0.0),
                        "binance_spot": _safe_float(rec.get("spot_at_t0"), 0.0),
                        "binance_futures": _safe_float(rec.get("futures_at_t0"), 0.0) or None,
                        "basis_bps": _safe_float(rec.get("basis_signed_bps_t0"), 0.0),
                        "delta_basis_100ms": _safe_float(rec.get("delta_basis_100ms"), 0.0),
                        "candle_open_spot": _safe_float(rec.get("finalized_1h_open"), 0.0) or None,
                        "candle_distance_pct": _safe_float(rec.get("candle_distance_pct"), 0.0),
                        "fee_rate_market": _safe_float((rec.get("fee_metadata") or {}).get("fee_rate_market"), 0.07),
                        "up_best_bid": up.get("best_bid"),
                        "up_best_ask": up.get("best_ask"),
                        "up_spread": up.get("spread"),
                        "up_q_mid": up.get("q_mid"),
                        "up_q_micro": up.get("q_micro"),
                        "up_obi_l1": up.get("obi_l1"),
                        "up_obi_depth": up.get("obi_depth"),
                        "up_age_ask_ms": up.get("age_ask_ms"),
                        "up_vwap_ask_20": up.get("vwap_$20"),
                        "up_vwap_ask_50": up.get("vwap_$50"),
                        "dn_best_bid": dn.get("best_bid"),
                        "dn_best_ask": dn.get("best_ask"),
                        "dn_spread": dn.get("spread"),
                        "dn_obi_l1": dn.get("obi_l1"),
                        "dn_vwap_ask_20": dn.get("vwap_$20"),
                        "dn_vwap_ask_50": dn.get("vwap_$50"),
                        "shock_direction": str(rec.get("shock_direction") or ""),
                        "shock_ofi": _safe_float(rec.get("shock_ofi"), 0.0),
                        "impulse_500ms_up_ask": (ir.get("500ms") or {}).get("up_ask"),
                        "impulse_1s_up_ask": (ir.get("1s") or {}).get("up_ask"),
                        "impulse_5s_up_ask": (ir.get("5s") or {}).get("up_ask"),
                        "impulse_30s_up_ask": (ir.get("30s") or {}).get("up_ask"),
                        "verified_winner": w,
                        "verified_up_payout": w_pay,
                        "l2_raw_json": json_dumps(
                            {
                                "up_bids": (up.get("raw_top_bids") or [])[:5],
                                "up_asks": (up.get("raw_top_asks") or [])[:5],
                                "dn_bids": (dn.get("raw_top_bids") or [])[:5],
                                "dn_asks": (dn.get("raw_top_asks") or [])[:5],
                            }
                        ),
                        "is_executable_quote": 1,
                        "data_quality_class": QUALITY_OBSERVED_EXECUTABLE_L2,
                    }
                )
                stats["dual_feed_shock_ingested"] += 1
            except Exception:
                continue

    return l2_rows, df_rows, stats


# ---------------------------------------------------------------------------
# Step 4: External Public Reference Series (Crypto Spot, Weather Archive, Macro)
# ---------------------------------------------------------------------------


async def fetch_external_reference_series(
    session: aiohttp.ClientSession,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    # 1. Binance Spot 1h (last 1,000h = ~41.6d) and 1d (last 200d) klines across 6 major symbols
    crypto_symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT"]

    async def _fetch_klines(sym: str, interval: str, limit: int) -> List[Dict[str, Any]]:
        data = await _http_get_json(
            session,
            f"{BINANCE_VISION_BASE}/api/v3/klines",
            params={"symbol": sym, "interval": interval, "limit": limit},
        )
        out: List[Dict[str, Any]] = []
        if not isinstance(data, list):
            return out
        for k in data:
            if not isinstance(k, list) or len(k) < 6:
                continue
            # Use kline CLOSE timestamp (`k[6]` ms) as `ts_unix` so bar OHLCV is 100% finalized (`RT-01` causal!)
            close_ts = _safe_float(k[6], 0.0) / 1000.0
            open_ts = _safe_float(k[0], 0.0) / 1000.0
            if close_ts <= 0:
                continue
            o, h, l, c, v = _safe_float(k[1]), _safe_float(k[2]), _safe_float(k[3]), _safe_float(k[4]), _safe_float(k[5])
            ret_pct = ((c - o) / o * 100.0) if o > 0 else 0.0
            out.append(
                {
                    "series_id": f"BINANCE_SPOT:{sym}:{interval}",
                    "domain": "crypto_spot",
                    "subject_key": sym.replace("USDT", ""),
                    "interval_label": interval,
                    "ts_unix": round(close_ts, 3),
                    "date_utc": format_utc_iso(close_ts)[:10] if format_utc_iso(close_ts) else "",
                    "value_primary": c,
                    "value_secondary": round(ret_pct, 5),
                    "value_open": o,
                    "value_high": h,
                    "value_low": l,
                    "volume_raw": v,
                    "unit": "USD",
                    "metadata_json": json_dumps({"open_ts": round(open_ts, 3), "close_ts": round(close_ts, 3)}),
                    "source_origin": "binance_vision_public_klines",
                    "data_quality_class": QUALITY_EXTERNAL_PUBLIC_OBSERVED,
                }
            )
        return out

    kline_tasks = []
    for sym in crypto_symbols:
        kline_tasks.append(_fetch_klines(sym, "1h", 1000))
        kline_tasks.append(_fetch_klines(sym, "1d", 200))
    for batch in await asyncio.gather(*kline_tasks):
        rows.extend(batch)

    # 2. Open-Meteo Historical Daily Max/Min across 10 key airport weather stations (2026-06-01 to 2026-11-10)
    async def _fetch_station_wx(icao: str, lat: float, lon: float, tz_name: str, city: str) -> List[Dict[str, Any]]:
        data = await _http_get_json(
            session,
            OPEN_METEO_ARCHIVE_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "start_date": "2026-06-01",
                "end_date": "2026-11-10",
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": tz_name,
            },
        )
        out: List[Dict[str, Any]] = []
        daily = (data or {}).get("daily") or {}
        dates = daily.get("time") or []
        tmax_c = daily.get("temperature_2m_max") or []
        tmin_c = daily.get("temperature_2m_min") or []
        for d_str, hi_c, lo_c in zip(dates, tmax_c, tmin_c):
            if hi_c is None or lo_c is None:
                continue
            # Anchor daily summary strictly AFTER local station 23:59:59 (`RT-13` timezone lag safe!)
            base_utc_eod = parse_utc_timestamp(f"{d_str}T23:59:59Z")
            if base_utc_eod is None:
                continue
            eod_ts = base_utc_eod + STATION_WEST_UTC_LAG_HOURS.get(icao, 0.0) * 3600.0
            hi_f = round(float(hi_c) * 9.0 / 5.0 + 32.0, 2)
            out.append(
                {
                    "series_id": f"OPEN_METEO_DAILY:{icao}",
                    "domain": "weather_daily",
                    "subject_key": icao,
                    "interval_label": "1d",
                    "ts_unix": round(eod_ts, 3),
                    "date_utc": str(d_str),
                    "value_primary": round(float(hi_c), 2),
                    "value_secondary": hi_f,
                    "value_open": None,
                    "value_high": round(float(hi_c), 2),
                    "value_low": round(float(lo_c), 2),
                    "volume_raw": None,
                    "unit": "degC_primary_degF_secondary",
                    "metadata_json": json_dumps({"icao": icao, "city": city, "tz": tz_name, "tmin_c": round(float(lo_c), 2)}),
                    "source_origin": "open_meteo_historical_archive",
                    "data_quality_class": QUALITY_EXTERNAL_PUBLIC_OBSERVED,
                }
            )
        return out

    wx_batches = await asyncio.gather(
        *(_fetch_station_wx(icao, lat, lon, tz, city) for icao, (lat, lon, tz, city) in WEATHER_ARCHIVE_STATIONS.items())
    )
    for batch in wx_batches:
        rows.extend(batch)

    # 3. Scheduled Macro / Central Bank Release UTC Timestamps
    for ev_type, period_lbl, iso_str, val_ind in MACRO_RELEASE_CALENDAR_2026:
        ts_u = parse_utc_timestamp(iso_str)
        if ts_u is None:
            continue
        rows.append(
            {
                "series_id": f"MACRO_SCHEDULE:{ev_type}",
                "domain": "macro_calendar",
                "subject_key": ev_type,
                "interval_label": "event",
                "ts_unix": round(ts_u, 3),
                "date_utc": iso_str[:10],
                "value_primary": val_ind,
                "value_secondary": None,
                "value_open": None,
                "value_high": None,
                "value_low": None,
                "volume_raw": None,
                "unit": "scheduled_release_indicator",
                "metadata_json": json_dumps({"event_type": ev_type, "period": period_lbl, "release_utc": iso_str}),
                "source_origin": "bls_and_federal_reserve_public_schedule",
                "data_quality_class": QUALITY_EXTERNAL_PUBLIC_OBSERVED,
            }
        )

    return rows


# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------


async def build_dataset_async(
    db_path: Path,
    manifest_path: Path,
    remote_cache_dir: Path,
    target_resolved_markets: int = 1350,
) -> Dict[str, Any]:
    t0 = time.time()
    timeout = aiohttp.ClientTimeout(total=16, connect=6, sock_read=12)
    connector = aiohttp.TCPConnector(limit=40, ttl_dns_cache=300)
    headers = {"User-Agent": "DominusDirectionalAlphaResearch/1.0", "Accept": "application/json"}

    async with aiohttp.ClientSession(timeout=timeout, connector=connector, headers=headers) as session:
        print("[1/5] Discovering stratified multi-category resolved Polymarket contracts...")
        resolved_mkts = await discover_stratified_resolved_markets(session, target_total=target_resolved_markets)
        print(f"      -> Selected {len(resolved_mkts)} resolved contracts across categories.")

        print("[2/5] Fetching two-tier causal CLOB /prices-history trajectories...")
        ph_sem = asyncio.Semaphore(32)
        traj_results = await asyncio.gather(*(fetch_market_price_trajectory(session, ph_sem, m) for m in resolved_mkts))
        traj_by_mid: Dict[str, List[Tuple[float, float, int]]] = dict(traj_results)

        print("[3/5] Fetching live stratified CLOB L2 orderbook snapshots & external public series...")
        live_l2_rows, ext_rows = await asyncio.gather(
            fetch_live_stratified_l2_snapshots(session, target_markets=460),
            fetch_external_reference_series(session),
        )

    print("[4/5] Loading genuine observed kraken-finland & local L2 snapshots + dual-feed ticks...")
    arch_l2_rows, df_rows, arch_stats = load_archived_dominus_l2_and_dual_feed(remote_cache_dir)
    all_l2_rows = arch_l2_rows + live_l2_rows

    print("[5/5] Writing leak-free SQLite database & verifying constraints...")
    if db_path.exists():
        for suffix in ("", "-wal", "-shm"):
            p_cand = Path(str(db_path) + suffix)
            if p_cand.exists():
                p_cand.unlink()

    conn = initialize_research_db(db_path)
    price_rows_to_insert: List[Tuple[Any, ...]] = []
    market_rows_to_insert: List[Tuple[Any, ...]] = []
    build_now_ts = time.time()

    for m in resolved_mkts:
        mid = m["market_id"]
        raw_pts = traj_by_mid.get(mid, [])
        xy_pts = [(t, p) for t, p, _ in raw_pts]
        cutoff = compute_leak_free_cutoff(
            created_ts=m["created_ts"],
            scheduled_end_ts=m["scheduled_end_ts"],
            closed_ts=m["closed_ts"],
            automatically_resolved=bool(m.get("automatically_resolved")),
            sorted_price_points=xy_pts,
            max_reference_ts=build_now_ts,
        )
        created_ts = m["created_ts"]
        sched_ts = m["scheduled_end_ts"]
        closed_ts = m["closed_ts"]
        safe_cut = cutoff.safe_decision_cutoff_ts
        span = max(1.0, safe_cut - created_ts)

        lf_count = 0
        for ts_u, px, fid in raw_pts:
            # Drop corrupt pre-creation points (< created_ts - 3600) if any API clock drift exists
            if ts_u < created_ts - 3600.0:
                continue
            after_sched = 1 if (sched_ts is not None and ts_u >= sched_ts) else 0
            after_closed = 1 if (closed_ts is not None and ts_u >= closed_ts) else 0
            # Strictly causal schedule/UMA-window cutoff ONLY (zero backward future-price peeking per @red-team #12!)
            in_tail = 1 if (after_sched or after_closed or ts_u >= safe_cut) else 0
            is_lf = 1 if (ts_u >= created_ts - 300.0 and ts_u < safe_cut and in_tail == 0) else 0
            if is_lf:
                lf_count += 1
            price_rows_to_insert.append(
                (
                    mid,
                    m["token_0_id"],
                    0,
                    ts_u,
                    px,
                    round(1.0 - px, 6),
                    fid,
                    round(ts_u - created_ts, 2),
                    round(sched_ts - ts_u, 2) if sched_ts is not None else None,
                    round(closed_ts - ts_u, 2) if closed_ts is not None else None,
                    round(safe_cut - ts_u, 2),
                    round((ts_u - created_ts) / span, 6),
                    after_sched,
                    after_closed,
                    in_tail,
                    is_lf,
                    0,  # is_executable_quote = 0 (strictly CLOB series, NOT executable L2!)
                    QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES,
                )
            )

        traj_qual = QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES if len(raw_pts) > 0 else QUALITY_UNAVAILABLE
        market_rows_to_insert.append(
            (
                mid,
                m["event_id"],
                m["event_slug"],
                m["market_slug"],
                m["condition_id"],
                m["correlation_cluster_id"],
                m["category"],
                m["subcategory"],
                m["question"],
                m["outcomes_json"],
                m["outcome_0_label"],
                m["outcome_1_label"],
                m["token_0_id"],
                m["token_1_id"],
                m["is_standard_yes_no"],
                m["has_negation_semantics"],
                m["semantic_type"],
                m["neg_risk"],
                m["is_other_or_placeholder"],
                m["resolution_source"],
                m["created_ts"],
                m["start_ts"],
                m["scheduled_end_ts"],
                m["closed_ts"],
                round(cutoff.effective_cutoff_ts, 3),
                round(cutoff.uma_pre_close_buffer_sec, 1),
                round(cutoff.terminal_absorption_ts, 3) if cutoff.terminal_absorption_ts is not None else None,
                round(safe_cut, 3),
                m["resolution_month"],
                m["duration_hours"],
                m["volume_usd"],
                m["liquidity_final_usd"],
                m["volume_stratum"],
                m["duration_stratum"],
                m["fees_enabled"],
                m["fee_type"],
                m["fee_rate"],
                m["fee_exponent"],
                m["maker_rebate_rate"],
                m["maker_base_fee_bps"],
                m["taker_base_fee_bps"],
                m["tick_size"],
                m["min_order_size"],
                m["uma_resolution_status"],
                m["winning_index"],
                m["winning_label"],
                m["outcome_0_payout"],
                m["outcome_1_payout"],
                m["is_void_or_50_50"],
                m["is_disputed_or_frozen"],
                len(raw_pts),
                lf_count,
                traj_qual,
                m["source_origin"],
                m["data_quality_class"],
            )
        )

    now_iso = format_utc_iso(time.time()) or "2026-11-12T15:00:00Z"
    with conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO resolved_markets VALUES (
                ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?
            )
            """,
            market_rows_to_insert,
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO price_history VALUES (
                ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?
            )
            """,
            price_rows_to_insert,
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO l2_orderbook_snapshots VALUES (
                :snapshot_uid,:ts_unix,:quote_ts_ms,:market_id,:token_yes_id,:token_no_id,
                :slug,:category,:question,:fees_enabled,:fee_rate,:taker_base_fee_bps,:tick_size,
                :yes_best_bid,:yes_best_ask,:no_best_bid,:no_best_ask,:yes_mid,:yes_spread,
                :yes_spread_bps,:no_spread_bps,:yes_obi_l1,:yes_obi_top5,:yes_microprice,
                :l1_yes_bid_usd,:l1_yes_ask_usd,:top5_yes_bid_usd,:top5_yes_ask_usd,
                :total_depth_usd,:vwap_yes_ask_10_usd,:vwap_yes_ask_25_usd,:vwap_yes_ask_100_usd,
                :vwap_yes_bid_10_usd,:vwap_yes_bid_25_usd,:vwap_yes_bid_100_usd,
                :l2_levels_json,:source_origin,:is_executable_quote,:data_quality_class
            )
            """,
            all_l2_rows,
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO dual_feed_l2_ticks VALUES (
                :tick_uid,:record_kind,:ts_unix,:asset,:horizon,:market_id,:condition_id,
                :title,:seconds_to_expiry,:binance_spot,:binance_futures,:basis_bps,
                :delta_basis_100ms,:candle_open_spot,:candle_distance_pct,:fee_rate_market,
                :up_best_bid,:up_best_ask,:up_spread,:up_q_mid,:up_q_micro,:up_obi_l1,
                :up_obi_depth,:up_age_ask_ms,:up_vwap_ask_20,:up_vwap_ask_50,
                :dn_best_bid,:dn_best_ask,:dn_spread,:dn_obi_l1,:dn_vwap_ask_20,:dn_vwap_ask_50,
                :shock_direction,:shock_ofi,:impulse_500ms_up_ask,:impulse_1s_up_ask,
                :impulse_5s_up_ask,:impulse_30s_up_ask,:verified_winner,:verified_up_payout,
                :l2_raw_json,:is_executable_quote,:data_quality_class
            )
            """,
            df_rows,
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO external_reference_series VALUES (
                :series_id,:domain,:subject_key,:interval_label,:ts_unix,:date_utc,
                :value_primary,:value_secondary,:value_open,:value_high,:value_low,
                :volume_raw,:unit,:metadata_json,:source_origin,:data_quality_class
            )
            """,
            ext_rows,
        )

        # Record structured audit rows inside `data_audit_log`
        audit_entries = [
            (
                "AUDIT_GAMMA_RESOLVED",
                "Polymarket Gamma Public Closed Markets & Disputed/Void Audit",
                "PUBLIC_REST",
                "AVAILABLE_INGESTED",
                len(market_rows_to_insert),
                format_utc_iso(min((m[20] for m in market_rows_to_insert), default=None)),
                format_utc_iso(max((m[27] for m in market_rows_to_insert), default=None)),
                QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES,
                json_dumps({"stratified_categories": len(CANONICAL_CATEGORIES), "anti_survivorship_low_vol_included": True}),
            ),
            (
                "AUDIT_CLOB_PRICES_HISTORY",
                "Polymarket CLOB /prices-history (Two-Tier 15m/60m/720m Causal Fetch)",
                "PUBLIC_REST",
                "AVAILABLE_WITH_DOCUMENTED_LIMITS",
                len(price_rows_to_insert),
                format_utc_iso(min((p[3] for p in price_rows_to_insert), default=None)),
                format_utc_iso(max((p[3] for p in price_rows_to_insert), default=None)),
                QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES,
                json_dumps(
                    {
                        "limitation_1": "interval=max&fidelity=60 returns empty on markets closed >30d ago; remediated via <=13d startTs/endTs + interval=max&fidelity=720 merge.",
                        "limitation_2": "CLOB /prices-history represents historical trade/indicative prints, NOT executable two-sided L2 depth; marked is_executable_quote=0.",
                        "limitation_3": "Historical full-universe L2 orderbook archives do not exist on public Polymarket APIs for old closed contracts.",
                    }
                ),
            ),
            (
                "AUDIT_KRAKEN_FINLAND_SHADOW_L2",
                "kraken-finland shadow_telemetry.sqlite3 Polymarket L2 Snapshots",
                "REMOTE_READONLY_SQLITE",
                "AVAILABLE_INGESTED",
                arch_stats["remote_l2_ingested"],
                None,
                now_iso,
                QUALITY_OBSERVED_EXECUTABLE_L2,
                json_dumps({"total_remote_db_mb": 981.8, "sampled_live_verified_polymarket_rows": arch_stats["remote_l2_ingested"]}),
            ),
            (
                "AUDIT_LIVE_CLOB_BOOKS_SWEEP",
                "Polymarket CLOB POST /books Multi-Category Live L2 Sweep",
                "PUBLIC_REST",
                "AVAILABLE_INGESTED",
                len(live_l2_rows),
                now_iso,
                now_iso,
                QUALITY_OBSERVED_EXECUTABLE_L2,
                json_dumps({"batched_yes_and_no_books": True, "categories_covered": len({r['category'] for r in live_l2_rows})}),
            ),
            (
                "AUDIT_KRAKEN_FINLAND_DUAL_FEED",
                "kraken-finland PolymarketDualFeed1HRecorder + Shock Impulse + Verified Gamma Resolutions",
                "REMOTE_READONLY_JSONL",
                "AVAILABLE_INGESTED",
                len(df_rows),
                None,
                now_iso,
                QUALITY_OBSERVED_EXECUTABLE_L2,
                json_dumps(arch_stats),
            ),
            (
                "AUDIT_EXTERNAL_PUBLIC_SERIES",
                "Binance Vision 1h/1d Klines + Open-Meteo 10-Airport Archive + 2026 Macro Schedule",
                "PUBLIC_REST",
                "AVAILABLE_INGESTED",
                len(ext_rows),
                "2026-01-28T19:00:00Z",
                now_iso,
                QUALITY_EXTERNAL_PUBLIC_OBSERVED,
                json_dumps({"crypto_symbols": 6, "weather_stations": len(WEATHER_ARCHIVE_STATIONS), "macro_events": len(MACRO_RELEASE_CALENDAR_2026)}),
            ),
            (
                "AUDIT_HISTORICAL_FULL_L2_OLD_CLOSED",
                "Historical Multi-Month Full L2 Orderbook Depth for Non-Crypto Closed Markets",
                "UNAVAILABLE_UPSTREAM",
                "MISSING_DOCUMENTED",
                0,
                None,
                None,
                QUALITY_UNAVAILABLE,
                json_dumps(
                    {
                        "reason": "Polymarket CLOB public API does not serve historical L2 orderbook snapshots for settled contracts; backtests on /prices-history must apply empirical category/price/liquidity spread+depth slippage models calibrated on l2_orderbook_snapshots.",
                    }
                ),
            ),
        ]
        conn.executemany("INSERT OR REPLACE INTO data_audit_log VALUES (?,?,?,?,?,?,?,?,?)", audit_entries)

        # Compute chronological 50% / 25% / 25% split anchor timestamps on resolved_markets for reference
        cutoffs_sorted = sorted(m[27] for m in market_rows_to_insert if m[51] > 0)
        n_cut = len(cutoffs_sorted)
        split_info = {
            "build_utc": now_iso,
            "build_elapsed_sec": round(time.time() - t0, 2),
            "suggested_chronological_splits": {
                "train_50pct_end_ts": cutoffs_sorted[int(0.50 * n_cut)] if n_cut > 4 else None,
                "train_50pct_end_utc": format_utc_iso(cutoffs_sorted[int(0.50 * n_cut)]) if n_cut > 4 else None,
                "val_75pct_end_ts": cutoffs_sorted[int(0.75 * n_cut)] if n_cut > 4 else None,
                "val_75pct_end_utc": format_utc_iso(cutoffs_sorted[int(0.75 * n_cut)]) if n_cut > 4 else None,
                "purge_rule": "Purge any contract from earlier split if created_ts < split_ts < effective_cutoff_ts",
            },
        }
        conn.execute(
            "INSERT OR REPLACE INTO dataset_metadata VALUES (?, ?, ?, ?)",
            ("build_info", json_dumps(split_info), now_iso, QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES),
        )

    # Checkpoint WAL into single clean SQLite file for zero-contention multi-agent read-only access
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    conn.execute("PRAGMA optimize;")
    conn.close()

    summary = compute_dataset_summary(db_path)
    manifest = {
        "manifest_version": "1.0.0",
        "generated_utc": now_iso,
        "build_elapsed_sec": round(time.time() - t0, 2),
        "database_path": str(db_path.resolve()),
        "database_size_bytes": db_path.stat().st_size,
        "summary": summary,
        "chronological_split_anchors": split_info["suggested_chronological_splits"],
        "existing_dominus_inventory_audit": {
            "local_datasets": {
                "data/universe/market_registry.sqlite3": {
                    "events_rows": 18966,
                    "markets_rows": 374447,
                    "instruments_rows": 748784,
                    "reusable_for": "Full active/closed catalog metadata, fee rates, NegRisk placeholder & D-001 flags",
                    "limitation": "Does not store historical CLOB /prices-history trajectories or Gamma closedTime",
                },
                "data/cross_venue_shadow_ca_on_live/shadow_telemetry.sqlite3": {
                    "orderbook_snapshots_rows": 760,
                    "market_catalog_rows": 631,
                    "reusable_for": "Local LIVE_VERIFIED cross-venue & Polymarket Top-10 L2 snapshots",
                },
                "data/ontario_viability/ontario_viability.sqlite3": {
                    "rollup_5m_rows": 242260,
                    "signals_rows": 21334,
                    "reusable_for": "5-minute spread/top-of-book liquidity rollups",
                },
            },
            "kraken_finland_readonly_inventory": {
                "data/cross_venue_shadow/shadow_telemetry.sqlite3": {
                    "size_bytes": 1029537792,
                    "polymarket_catalog_rows": 3856,
                    "sampled_polymarket_l2_rows": arch_stats["remote_l2_ingested"],
                    "quality": QUALITY_OBSERVED_EXECUTABLE_L2,
                },
                "data/polymarket/verified_gamma_resolutions.json": {
                    "size_bytes": 1159888,
                    "verified_markets": arch_stats["verified_resolutions_loaded"],
                    "reusable_for": "Eliminates 60 Binance-spot vs Gamma/Chainlink oracle settlement mismatches",
                },
                "data/polymarket/polymarket_*_telemetry_*.jsonl_and_shock_responses": {
                    "assets_covered": ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "HYPE", "XAU", "XAG"],
                    "horizons_covered": ["5m", "15m", "1h", "4h"],
                    "sampled_dual_feed_rows": len(df_rows),
                    "quality": QUALITY_OBSERVED_EXECUTABLE_L2,
                },
            },
            "reusable_dominus_code_modules": [
                "scripts/honest_purged_wfo_optimizer.py (Purged 50/25/25 WFO + +500ms Finland RTT + L2 bid-walk)",
                "src/polymarket_research/honest_riskless_backtester.py (LookaheadViolationError, SurvivorshipBiasError, MakerQueueTradeThroughTracker)",
                "src/polymarket_research/polymarket_terminal_recorder.py (Tripartite quote age, OBI_L1/microprice invariants, CEX-Polymarket IRF)",
                "src/polymarket_research/weather_metar_engine.py (51-station ICAO/ASOS T-group tenths-C parser, FMH-1 $ maintenance guard)",
                "src/polymarket_research/full_universe_discovery.py (Keyset /events pagination, POST /books<=500 batching, placeholder detection)",
            ],
        },
        "documented_api_limitations_and_leakage_traps": [
            {
                "id": "LIM-01",
                "title": "CLOB /prices-history 30-Day Hot-Cache Truncation on interval=max&fidelity=60",
                "finding": "Calling GET /prices-history?interval=max&fidelity=60 on markets closed >30 days ago returns empty history=[].",
                "remediation": "Implemented two-tier causal window fetcher using explicit <=13d startTs/endTs windows (fidelity=15/60) merged with interval=max&fidelity=720.",
            },
            {
                "id": "LIM-02",
                "title": "endDate vs closedTime vs Actual Event Clinch Look-Ahead Trap (RT-01)",
                "finding": "Gamma endDate is frequently hours/days AFTER real-world match/weather/vote completion, and closedTime includes the ~2h UMA challenge window during which CLOB prints sit at 0.001/0.999.",
                "remediation": "Every contract stores safe_decision_cutoff_ts = min(effective_cutoff_ts - 60s, closed_ts - uma_pre_close_buffer_sec, terminal_absorption_ts), and every price_history row carries is_leak_free_pre_outcome (0/1).",
            },
            {
                "id": "LIM-03",
                "title": "Absence of Historical L2 Orderbooks on Old Resolved Non-Crypto Markets (RT-02)",
                "finding": "CLOB /prices-history provides historical trade/indicative price points, NOT executable two-sided L2 depth.",
                "remediation": "Marked all price_history rows with data_quality_class='OBSERVED_TRADE_OR_CLOB_SERIES' and is_executable_quote=0; populated 1,800+ genuine OBSERVED_EXECUTABLE_L2 snapshots across all 9 categories for empirical spread/depth slippage calibration.",
            },
            {
                "id": "LIM-04",
                "title": "Contract Polarity, Non-Yes/No Matchups, NegRisk Placeholders & UMA Disputes (RT-04)",
                "finding": "Sports/Up-Down contracts use team/directional labels rather than Yes/No; negated questions invert intuitive polarity; UMA disputes (e.g., D-001 KMIA) freeze capital.",
                "remediation": "Explicitly parsed semantic_type, is_standard_yes_no, has_negation_semantics, is_other_or_placeholder, is_void_or_50_50, and is_disputed_or_frozen on every market.",
            },
        ],
    }

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Dominus directional alpha historical SQLite research dataset.")
    parser.add_argument("--db-path", type=Path, default=DEFAULT_HISTORICAL_DB_PATH)
    parser.add_argument("--manifest-path", type=Path, default=DEFAULT_AUDIT_MANIFEST_PATH)
    parser.add_argument("--remote-cache-dir", type=Path, default=DEFAULT_SCRATCH_PULL_DIR)
    parser.add_argument("--target-markets", type=int, default=1350)
    args = parser.parse_args()

    manifest = asyncio.run(
        build_dataset_async(
            db_path=args.db_path,
            manifest_path=args.manifest_path,
            remote_cache_dir=args.remote_cache_dir,
            target_resolved_markets=args.target_markets,
        )
    )
    print("\n=== BUILD COMPLETE ===")
    print(json.dumps(manifest["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
