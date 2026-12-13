#!/usr/bin/env python3
"""
polymarket_daily_projections.py
===============================
Live Day-by-Day Equity, Net Profit & Phased Sleeve Graduation Projection Engine
(v4.2 Post-Purge Clean Roster Edition — Zero Quarantined Sleeves).

Dynamically anchors Day 0 to the REAL live collateral balance and closed trade ledger in
`data/polymarket/live_harvester_state.json`, tracks real-time shadow graduation progress
across all active non-quarantined sleeves in:
  - `data/alpha124/alpha124_shadow_state.json` (`D1`, `D1_QUIET`, `D1_4H`, `W1`, `W3`, `B2`, `M3`, `N1`, `U1`, `S5M`, `C1`, `S2`)
  - `data/polymarket/state_shadow_sol_v392.json` (`SLEEVE_SOL_V392_SHADOW`)
  - `data/polymarket/shadow_phase3_4_tracker.jsonl` (`SHADOW_PHASE3A_MAKER`)
  - `data/exp316/exp316_shadow_state.json` (`EXP316_TRACK_A_LATE_LOCK`)

Strictly excludes all quarantined/retired sleeves (`M4_SHOCK_STRIKE_CATCHUP`, `W2_ENSEMBLE_VALUE`,
`W2_MAKER_OVERROUND`, `M1_SVI_MAKER_SCALP`, `M2_STRIKE_CONVERGENCE`, `P1_PREOPEN_MAKER_STRADDLE`,
`B1_CONVEX_TAIL_YES`, and `SLEEVE_XRP_V392_SHADOW`), and enforces empirical CLOB L1/L2 depth caps:
  - P25 Conservative (Finland ~295ms RTT + variance/drawdown haircut)
  - P50 Base         (Current Finland VM + empirical D1/SOL/Phase3A/W1/B2 caps)
  - P75 Upside       (Low-latency <15ms non-restricted EU execution + full active roster)

Writes atomic JSON output to `data/polymarket/live_daily_projections.json` and prints a
human-readable day-by-day table for CLI / scheduled telemetry checks.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PIPELINE_ROOT = Path(__file__).resolve().parent.parent
LIVE_STATE_FILE = PIPELINE_ROOT / "data" / "polymarket" / "live_harvester_state.json"
_ALPHA124_PRIMARY_CANDIDATES = (
    PIPELINE_ROOT / "data" / "alpha124" / "alpha124_shadow_state.json",
    PIPELINE_ROOT / "data" / "polymarket" / "alpha124_shadow_state.json",
)
_ALPHA124_MIRROR_CANDIDATE = PIPELINE_ROOT / "data" / "polymarket" / "alpha124_shadow_state_mirror.json"
_DEFAULT_ALPHA124_STATE_FILE = (
    _ALPHA124_PRIMARY_CANDIDATES[0]
    if _ALPHA124_PRIMARY_CANDIDATES[0].exists()
    else _ALPHA124_PRIMARY_CANDIDATES[1]
)
ALPHA124_STATE_FILE = _DEFAULT_ALPHA124_STATE_FILE
EXP316_STATE_FILE = PIPELINE_ROOT / "data" / "exp316" / "exp316_shadow_state.json"
SOL_SHADOW_FILE = PIPELINE_ROOT / "data" / "polymarket" / "state_shadow_sol_v392.json"
XRP_SHADOW_FILE = PIPELINE_ROOT / "data" / "polymarket" / "state_shadow_xrp_v392.json"
PHASE34_TRACKER_FILE = PIPELINE_ROOT / "data" / "polymarket" / "shadow_phase3_4_tracker.jsonl"
RISK_CONFIG_FILE = PIPELINE_ROOT / "config" / "polymarket_risk_config.json"
STRATEGY_RISK_CONFIG_FILE = PIPELINE_ROOT / "config" / "polymarket_strategy_and_risk.json"
UNIVERSE_COVERAGE_FILE = PIPELINE_ROOT / "data" / "universe" / "coverage_snapshot.json"
FULL_THROTTLE_DASHBOARD_FILE = PIPELINE_ROOT / "data" / "full_throttle" / "pipeline" / "dashboard_latest.json"
_POLYMARKET_DATA_DIR = Path(os.getenv("POLYMARKET_DATA_DIR", "").strip() or (PIPELINE_ROOT / "data" / "polymarket"))
LP_REWARDS_LEDGER_FILE = _POLYMARKET_DATA_DIR / "lp_rewards_ledger.json"
OUTPUT_JSON_FILE = Path(
    os.getenv("PM_DAILY_PROJECTIONS_FILE", "").strip() or (_POLYMARKET_DATA_DIR / "live_daily_projections.json")
)

# VM infrastructure cost removed from projections & hurdles per R3
FINLAND_VM_COST_USD_PER_MONTH = 0.0
FINLAND_VM_COST_USD_PER_DAY = 0.0

QUARANTINED_SLEEVES = frozenset({
    "M4_SHOCK_STRIKE_CATCHUP",
    "W2_ENSEMBLE_VALUE",
    "W2_MAKER_OVERROUND",
    "M1_SVI_MAKER_SCALP",
    "M2_STRIKE_CONVERGENCE",
    "P1_PREOPEN_MAKER_STRADDLE",
    "B1_CONVEX_TAIL_YES",
    "B4_TOUCHED_BARRIER_WICK_LOCK",
    "ZERO_FEE_MAKER_ANCHOR_BOX",
    "SLEEVE_XRP_V392_SHADOW",
    "D1_MAKER_ANCHOR_BOX",
    "ZF_INTRADAY_MAKER_BOX",
    "SHADOW_PHASE3A_MAKER",
    "NR_CONV_NO_BASKET_ARB",
    "V8_FLASH_SPLIT_OVERROUND",
    "V8FLOVR_FLASH_OVERROUND",
    "BARBELL_T2E_EQUITY_IV",
    "BARBELL_T4G_ESPORTS_BO3",
    "BARBELL_T5B_KALSHI_MACRO_MKR",
    "BARBELL_T5H_COMBAT_TREES",
    "BARBELL_T2B_LONGSHOT_NO",
    "BARBELL_T2B_LONGSHOT_BIAS_NO",
})

DIRECTIONAL_ONLY_SLEEVES = frozenset({
    "SLEEVE_SOL_V392_SHADOW",
    "S5M_CHAINLINK_SNIPER",
    "S4H_CHAINLINK_CONVERGENCE",
    "U1_DAILY_UPDOWN_LOCK",
    "B2_BARRIER_NO_LOCK",
    "CM_SHOCK_PYTH_CATALYST",
    "EXP316_TRACK_A_LATE_LOCK",
})


GRADUATION_SPECS: List[Dict[str, Any]] = [
    {
        "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
        "wave": "Wave 1 (Live Graduated)",
        "target_day": 1,
        "min_days": 0.25,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 13.5,
        "l1_daily_pnl_cap_usd": 140.0,
    },
    {
        "sleeve": "D1_QUIET_BOOK_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 3,
        "min_days": 0.25,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 65.0,
    },
    {
        "sleeve": "D1_4H_DOMINANCE_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 0.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 60.0,
    },
    {
        "sleeve": "C1_BINARY_COMPLETE_SET",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 0.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "NR2_CONVERT_NO_SUBSET_ARB",
        "wave": "Wave 1 (m=2 Atomic Convert)",
        "target_day": 4,
        "min_days": 0.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "M3_LADDER_MONO_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "B3_BARRIER_MONO_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "D1_MAKER_ANCHOR_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 0.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 45.0,
    },
    {
        "sleeve": "N1_NEGRISK_CROSS_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 20.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "W3_WEATHER_SLATE_ARB",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "CM_B3_PYTH_BARRIER_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "SP1_NBA_ZERO_FEE_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "ZF_INTRADAY_MAKER_BOX",
        "wave": "Wave 1 (Fast-Track Maker Box 8/8)",
        "target_day": 4,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 92.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "NR0_ZERO_FEE_SLATE_ARB",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 4,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "ZERO_FEE_MAKER_ANCHOR_BOX",
        "wave": "Wave 1 (Fast-Track Maker Box)",
        "target_day": 5,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 92.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "CTF_OVERROUND_MINT_SELL",
        "wave": "Wave 1 (Instant Mint-Sell 8/8)",
        "target_day": 4,
        "min_days": 0.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "TW1_COUNTING_TRUNCATION_AND_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 5,
        "min_days": 1.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "FED1_CENTRAL_BANK_LP_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 6,
        "min_days": 2.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "COND1_MACRO_PARTITION_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 6,
        "min_days": 2.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "D2_12PM_BINANCE_BOX",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 5,
        "min_days": 1.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "GAS1_AAA_GASOLINE_LOCK",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 6,
        "min_days": 2.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 20.0,
    },
    {
        "sleeve": "MKR_REWARD_LOCKED_CARRY",
        "wave": "Wave 1 (Fast-Track 8/8)",
        "target_day": 6,
        "min_days": 2.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 20.0,
    },
    {
        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
        "wave": "Wave 1 (Live Graduated 8/8)",
        "target_day": 1,
        "min_days": 0.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 45.25,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 25.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 25.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 25.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "SOC2_EXACT_SCORE_2D_LATTICE",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 20.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 25.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 20.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "wave": "Wave 1 (Liquid-Guarded Live)",
        "target_day": 1,
        "min_days": 0.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 22.0,
        "l1_daily_pnl_cap_usd": 20.0,
    },
    {
        "sleeve": "SP4_MULTISPORT_CORRIDOR_DOMINANCE_BOX",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 25.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "LP2_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 25.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "NR1_CLOSED_PARTITION_COMPLETE_SET",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 25.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "CRY_INC1_INTRADAY_STRIKE_INCLUSION_BOX",
        "wave": "Wave 1 (0-Loss Math Live)",
        "target_day": 1,
        "min_days": 1.0,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 25.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "SP2_NBA_ENDGAME_LOCK",
        "wave": "Wave 2 (Day 7 NBA Endgame)",
        "target_day": 7,
        "min_days": 3.0,
        "min_settled": 15,
        "min_wr_pct": 93.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 45.0,
    },
    {
        "sleeve": "W1_LOW_TROUGH_LOCK",
        "wave": "Wave 2 (Day 8 METAR Low)",
        "target_day": 8,
        "min_days": 4.0,
        "min_settled": 15,
        "min_wr_pct": 88.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 40.0,
    },
    {
        "sleeve": "SLEEVE_SOL_V392_SHADOW",
        "wave": "Wave 2 (Day 5 SOL)",
        "target_day": 5,
        "min_days": 1.5,
        "min_settled": 30,
        "min_wr_pct": 85.0,
        "source": "sol_shadow",
        "stage1_ticket_usd": 12.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "SHADOW_PHASE3A_MAKER",
        "wave": "Wave 2 (Day 6 Maker)",
        "target_day": 6,
        "min_days": 2.0,
        "min_settled": 25,
        "min_wr_pct": 80.0,
        "source": "phase3a_shadow",
        "stage1_ticket_usd": 14.0,
        "l1_daily_pnl_cap_usd": 32.0,
    },
    {
        "sleeve": "W1_SOLAR_PEAK_LOCK",
        "wave": "Wave 2 (Day 8 METAR)",
        "target_day": 8,
        "min_days": 5.0,
        "min_settled": 20,
        "min_wr_pct": 86.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 95.0,
    },
    {
        "sleeve": "B2_BARRIER_NO_LOCK",
        "wave": "Wave 2 (Day 8 Barrier)",
        "target_day": 8,
        "min_days": 5.0,
        "min_settled": 25,
        "min_wr_pct": 88.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 55.0,
    },
    {
        "sleeve": "CM_B2_PYTH_SESSION_NO_LOCK",
        "wave": "Wave 2 (Day 9 Pyth 0%-Fee)",
        "target_day": 9,
        "min_days": 5.0,
        "min_settled": 25,
        "min_wr_pct": 88.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 45.0,
    },
    {
        "sleeve": "CM_U1_PYTH_CLOSE_LOCK",
        "wave": "Wave 2 (Day 10 Pyth Close)",
        "target_day": 10,
        "min_days": 5.0,
        "min_settled": 25,
        "min_wr_pct": 88.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "EXP316_TRACK_A_LATE_LOCK",
        "wave": "Wave 2 (Day 10 Strike)",
        "target_day": 10,
        "min_days": 5.0,
        "min_settled": 25,
        "min_wr_pct": 80.0,
        "source": "exp316",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "U1_DAILY_UPDOWN_LOCK",
        "wave": "Wave 3 (Day 15 Daily)",
        "target_day": 15,
        "min_days": 10.0,
        "min_settled": 20,
        "min_wr_pct": 85.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "S5M_CHAINLINK_SNIPER",
        "wave": "Wave 3 (Day 15 5m)",
        "target_day": 15,
        "min_days": 7.0,
        "min_settled": 35,
        "min_wr_pct": 82.0,
        "source": "alpha124",
        "stage1_ticket_usd": 14.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "S4H_CHAINLINK_CONVERGENCE",
        "wave": "Wave 3 (Day 14 4h)",
        "target_day": 14,
        "min_days": 7.0,
        "min_settled": 25,
        "min_wr_pct": 85.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 30.0,
    },
    {
        "sleeve": "CM_SHOCK_PYTH_CATALYST",
        "wave": "Wave 3 (Day 16 Macro Jump)",
        "target_day": 16,
        "min_days": 10.0,
        "min_settled": 25,
        "min_wr_pct": 82.0,
        "source": "alpha124",
        "stage1_ticket_usd": 14.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "S2_EXACT_TWAP_LOCK",
        "wave": "Wave 1 (Live Bridged S2MKR)",
        "target_day": 1,
        "min_days": 0.25,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 14.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "S2_RTDS_EXACT_TWAP_INTEGRATOR",
        "wave": "Wave 1 (Live Bridged S2MKR)",
        "target_day": 1,
        "min_days": 0.25,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 14.0,
        "l1_daily_pnl_cap_usd": 35.0,
    },
    {
        "sleeve": "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "wave": "Wave 1 (Live BOND2 Carry)",
        "target_day": 1,
        "min_days": 0.25,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 16.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "UMA_READY1_LIVENESS_PRIORITY",
        "wave": "Wave 1 (Live BOND1 Inherited)",
        "target_day": 1,
        "min_days": 0.25,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 18.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "W_PRUNE1_DEAD_NO_BOND",
        "wave": "Wave 1 (Live METAR Ratchet)",
        "target_day": 1,
        "min_days": 0.25,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
    {
        "sleeve": "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
        "wave": "Wave 1 (Live Zero-Loss Math)",
        "target_day": 2,
        "min_days": 0.5,
        "min_settled": 8,
        "min_wr_pct": 100.0,
        "source": "alpha124",
        "stage1_ticket_usd": 15.0,
        "l1_daily_pnl_cap_usd": 25.0,
    },
]


def _load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _load_alpha124_state() -> Dict[str, Any]:
    """Load Alpha-124 state cleanly while never overwriting populated primary sections with sparse mirror snapshots."""
    if ALPHA124_STATE_FILE != _DEFAULT_ALPHA124_STATE_FILE:
        return _load_json(ALPHA124_STATE_FILE)
    primary_path = next((p for p in _ALPHA124_PRIMARY_CANDIDATES if p.exists()), ALPHA124_STATE_FILE)
    primary = _load_json(primary_path)
    mirror = _load_json(_ALPHA124_MIRROR_CANDIDATE) if _ALPHA124_MIRROR_CANDIDATE.exists() else {}
    if not isinstance(primary, dict) or not primary:
        return mirror if isinstance(mirror, dict) else {}
    if not isinstance(mirror, dict) or not mirror:
        return primary
    merged = dict(primary)
    for k, mv in mirror.items():
        pv = merged.get(k)
        if k not in merged or pv is None or pv == {} or pv == []:
            merged[k] = mv
        elif isinstance(pv, dict) and isinstance(mv, dict):
            # Fill missing subkeys only; never clobber richer primary sleeve telemetry with sparse mirror rows.
            combined = dict(mv)
            combined.update(pv)
            merged[k] = combined
    return merged


def _load_phase3a_summary(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"closed": 0, "wins": 0, "pnl_usd": 0.0}
    closed = 0
    wins = 0
    pnl = 0.0
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if rec.get("status") != "RESOLVED":
                    continue
                if str(rec.get("event_type") or "") != "SHADOW_PHASE3A_MAKER_RESOLVED":
                    continue
                closed += 1
                p = float(rec.get("shadow_net_pnl_usd") or 0.0)
                pnl += p
                if p > 0.0 or rec.get("won") is True:
                    wins += 1
    except Exception:
        pass
    return {"closed": closed, "wins": wins, "pnl_usd": round(pnl, 2)}


def _parse_iso(ts_str: Optional[str]) -> Optional[datetime]:
    if not ts_str:
        return None
    try:
        return datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
    except Exception:
        return None


def compute_v393_ticket_size(
    equity: float,
    seed_threshold: float = 88.0,
    seed_ticket: float = 12.0,
    dynamic_pct: float = 0.18,
    scale_up_threshold: float = 110.0,
    scale_up_pct: float = 0.22,
    max_cap: float = 200.0,
    min_smooth_floor: float = 66.67,
) -> float:
    """Exact smooth dynamic sizing curve matching `config/polymarket_risk_config.json` & `polymarket_live_harvester.py`."""
    if equity < 48.0:
        return 0.0
    if equity < min_smooth_floor:
        return round(seed_ticket, 2)
    if equity < scale_up_threshold:
        return round(min(max_cap, max(seed_ticket, equity * dynamic_pct)), 2)
    return round(min(max_cap, equity * scale_up_pct), 2)


def compute_v540_ticket_size(equity: float, max_cap: float = 200.0) -> float:
    """Exact v5.4.1 blended directional ticket size (BTC 1.0x + ETH 0.85x + SOL 0.85x = 0.90x blend)."""
    if equity < 42.0:
        return 0.0
    if equity < 98.0:
        pct = 0.22
    elif equity < 253.0:
        pct = 0.26
    elif equity < 1003.0:
        pct = 0.22
    else:
        pct = 0.16
    return round(min(max_cap, max(10.0, equity * pct * 0.90)), 2)


compute_v541_ticket_size = compute_v540_ticket_size


def _depth_decay(ticket_usd: float, knee_usd: float = 65.0) -> float:
    """Smooth L2 orderbook slippage compression factor as ticket size grows above knee_usd."""
    if ticket_usd <= 20.0:
        return 1.0
    return max(0.58, 1.0 / (1.0 + 0.35 * ((ticket_usd - 20.0) / max(20.0, knee_usd))))


def _box_concurrency_mult(equity: float) -> float:
    """
    Models working-capital & velocity expansion from Seed (<=24h lockup, >=8 bps/hr, 1-2 active boxes)
    to Institutional (10 concurrent box slots, <=72h velocity), calibrated to Alpha-124 T1000 empirical
    live-book realization ($408.29 / 8.47d = $48.20/d raw -> ~$24.13/d P50 live capture after competition).
    """
    if equity < 98.0:
        return 1.00
    if equity < 253.0:
        return 1.00 + 0.32 * ((equity - 98.0) / 155.0)
    if equity < 1003.0:
        return 1.32 + 0.48 * ((equity - 253.0) / 750.0)
    return min(2.35, 1.80 + 0.55 * min(1.0, (equity - 1003.0) / 2000.0))


def _wilson_lcb_pct(wins: int, n: int, z: float = 1.2816) -> float:
    """One-sided ~90% Wilson score lower confidence bound on win rate (in percent)."""
    if n <= 0:
        return 0.0
    p = max(0.0, min(1.0, wins / float(n)))
    z2 = z * z
    denom = 1.0 + z2 / n
    center = p + z2 / (2.0 * n)
    rad = z * ((p * (1.0 - p) / n + z2 / (4.0 * n * n)) ** 0.5)
    return round(100.0 * max(0.0, (center - rad) / denom), 2)


STRICT_PURE_RISKLESS_LIVE_SLEEVES = frozenset(
    {
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_4H_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "C1_BINARY_COMPLETE_SET",
        "NR2_CONVERT_NO_SUBSET_ARB",
    }
)


def _is_riskless_only_mode_configured(strategy_cfg: Optional[Dict[str, Any]] = None) -> bool:
    cfg = strategy_cfg if isinstance(strategy_cfg, dict) else _load_json(STRATEGY_RISK_CONFIG_FILE)
    dir_cfg = cfg.get("directional") if isinstance(cfg, dict) else None
    if isinstance(dir_cfg, dict) and "riskless_only_mode" in dir_cfg:
        return bool(dir_cfg.get("riskless_only_mode"))
    return False


def _is_strict_pure_riskless_configured(strategy_cfg: Optional[Dict[str, Any]] = None) -> bool:
    cfg = strategy_cfg if isinstance(strategy_cfg, dict) else _load_json(STRATEGY_RISK_CONFIG_FILE)
    rb_cfg = cfg.get("riskless_boxes") if isinstance(cfg, dict) else None
    if isinstance(rb_cfg, dict) and "strict_pure_riskless_mode" in rb_cfg:
        return bool(rb_cfg.get("strict_pure_riskless_mode")) and not bool(
            rb_cfg.get("enable_single_leg_maker_bond1", True)
        )
    return False


def simulate_single_day_net_pnl(
    day_idx: int,
    equity_start: float,
    scenario: str,
    scale_up_threshold: float = 98.0,
    shadow_by_sleeve: Optional[Dict[str, Dict[str, Any]]] = None,
    sol_shadow: Optional[Dict[str, Any]] = None,
    phase3a_shadow: Optional[Dict[str, Any]] = None,
    exp316_t1k: Optional[Dict[str, Any]] = None,
    riskless_only: Optional[bool] = None,
    strict_pure_riskless: Optional[bool] = None,
    live_config_gates: Optional[Dict[str, Any]] = None,
    live_funnel_metrics: Optional[Dict[str, Any]] = None,
) -> Tuple[float, Dict[str, float], str]:
    """
    Computes empirically grounded single-day net profit (USD):
      - When `riskless_only=True` (default when `directional.riskless_only_mode == true` in
        `config/polymarket_strategy_and_risk.json`), models the exact `v5.7.1` Pure Riskless
        5-Engine Velocity Curve (`0` unhedged directional trades):
          1. `BOND1_and_BOND2_uma_resolution_carry`: Event-diversified highest-velocity-first `BOND1`
             Maker/Taker + `BOND2` Official-Source Pre-Proposal + `W_PRUNE1` Routine-METAR Dead-NO.
          2. `S2_rtds_twap_and_clinch_locks`: `S2` Taker + Tier-1 (`BTC`/`ETH`/`SOL`/`XRP`) `T-28s`
             `S2MKR` + `MKR_LOCK1` / `SP2` / `CL1` WebSocket Clinch Sniper.
          3. `D1_same_oracle_and_quiet_boxes`: `D1` Same-Oracle & Quiet Boxes with `<70ms` Selective
             Batch Cancel-on-Arb (`>=200 bps` full-clip sweep).
          4. `V3_zero_loss_math_and_c1_merge_boxes`: `SP1`, `TEN1`, `CAL1`, `COND1`, `NR_M1` Convert,
             and `~2.5s` instant on-chain `CTF.mergePositions` `C1` Complete Sets.
          5. `dynamic_tier_unlock_sleeves`: Auto-unlocks `MKR_REWARD_LOCKED_CARRY` at `>=$125` and
             `PreSplitOverroundGunEngine` at `>=$140`.
      - When `riskless_only=False`, preserves legacy `v5.4.1` blended directional + riskless curve.
    """
    is_pure_riskless = _is_riskless_only_mode_configured() if riskless_only is None else bool(riskless_only)
    is_strict_math_only = (
        is_pure_riskless
        and (_is_strict_pure_riskless_configured() if strict_pure_riskless is None else bool(strict_pure_riskless))
    )
    cmult = _box_concurrency_mult(equity_start)

    if is_strict_math_only:
        taker_race_mult_s = {
            "P25_CONSERVATIVE": 0.52,
            "P50_BASE_FINLAND": 1.00,
            "P75_LONDON_UPSIDE": 1.82,
        }[scenario]
        # Calibrated strictly to empirical 3W/0L live (+$12.72) + 51W/0L Alpha-124 shadow (+$256.88 / 14.45d = $17.78/d @ $1,000)
        # with 100% of free liquid cash (0% locked in BOND1/S2/carries) and 0 blocked IPC head-of-line noise.
        d1_cap_s = 60.0 if equity_start < 98.0 else (120.0 if equity_start < 253.0 else (160.0 if equity_start < 1003.0 else 220.0))
        t_d1_s = min(d1_cap_s, max(10.0, equity_start * 0.88))
        d1_fills_s = 0.92 * taker_race_mult_s * (1.0 + 0.42 * (cmult - 1.0))
        cap_d1_s = {"P25_CONSERVATIVE": 10.5, "P50_BASE_FINLAND": 19.5, "P75_LONDON_UPSIDE": 36.0}[scenario]
        pnl_d1_s = min(cap_d1_s, t_d1_s * d1_fills_s * (0.0245 * _depth_decay(t_d1_s, knee_usd=85.0)))

        # Opportunistic 2-leg C1 Complete-Set Gasless Merge + m=2 NegRisk NO-Subset Convert ONLY (all single-leg & cross-question corridors = $0)
        zf_cap_s = 55.0 if equity_start < 98.0 else (105.0 if equity_start < 253.0 else 155.0)
        t_zf_s = min(zf_cap_s, max(10.0, equity_start * 0.65))
        zf_fills_s = 0.16 * taker_race_mult_s * cmult
        cap_zf_s = {"P25_CONSERVATIVE": 2.5, "P50_BASE_FINLAND": 4.5, "P75_LONDON_UPSIDE": 8.5}[scenario]
        pnl_zf_s = min(cap_zf_s, t_zf_s * zf_fills_s * (0.0145 * _depth_decay(t_zf_s, knee_usd=80.0)))

        breakdown_s: Dict[str, float] = {
            "BOND1_and_BOND2_uma_resolution_carry": 0.0,
            "S2_rtds_twap_and_clinch_locks": 0.0,
            "D1_same_oracle_and_quiet_boxes": round(pnl_d1_s, 2),
            "V3_zero_loss_math_and_c1_merge_boxes": round(pnl_zf_s, 2),
            "dynamic_tier_unlock_sleeves": 0.0,
        }
        if equity_start >= 1003.0:
            ms_s = "INSTITUTIONAL_MATH_RISKLESS (>=$1,003): Depth-Capped D1 Same-Oracle + C1 Merge + m=2 NR2 Convert ($220 Box Cap)"
        elif equity_start >= 253.0:
            ms_s = "SCALE_MATH_RISKLESS ($253-$1,003): $120-$160 D1/C1/NR2(m=2) Payoff-Dominance Only (0 Single-Leg Carries)"
        elif equity_start >= 98.0:
            ms_s = "GROWTH_MATH_RISKLESS ($98-$253): $120 D1 Cap + C1 Instant Merge + m=2 NR2 Convert (100% Unencumbered Cash)"
        else:
            ms_s = "SEED_MATH_RISKLESS (<$98): Pure Payoff-Dominance D1 + C1 Merge + m=2 NR2 (0 UMA/Single-Leg Dispute Exposure)"
        return round(sum(breakdown_s.values()), 2), breakdown_s, ms_s

    if is_pure_riskless:
        taker_race_mult = {
            "P25_CONSERVATIVE": 0.55,
            "P50_BASE_FINLAND": 1.00,
            "P75_LONDON_UPSIDE": 1.72,
        }[scenario]
        maker_vel_mult = {
            "P25_CONSERVATIVE": 0.58,
            "P50_BASE_FINLAND": 1.00,
            "P75_LONDON_UPSIDE": 1.50,
        }[scenario]

        # Working-capital-conserving v5.2 Full-Throttle allocation:
        # Total concurrent resting + split capital <= 92% of reconciled floor NAV (D-009) and
        # <= 15% per correlated event/weather station (D-006) across up to 6 uncorrelated event slots.
        gates = live_config_gates if isinstance(live_config_gates, dict) else {}
        fm = live_funnel_metrics if isinstance(live_funnel_metrics, dict) else {}
        has_emp = bool(fm.get("has_empirical_evidence", False))
        enforce_gates = bool(has_emp or gates.get("enforce_without_empirical", False))

        allow_reward_carry = bool(gates.get("reward_carry_live_enabled", True)) if enforce_gates else True
        allow_pre_split = bool(gates.get("pre_split_gun_live_enabled", True)) if enforce_gates else True
        allow_cross_venue = bool(gates.get("cross_venue_live_enabled", True)) if enforce_gates else True
        allow_nr3 = bool(gates.get("nr3_atomic_live_enabled", True)) if enforce_gates else True
        s2_twap_enabled = bool(gates.get("s2_twap_live_enabled", True)) if enforce_gates else True

        if equity_start >= 200.0 and enforce_gates:
            _fg_cap_sim = min(22.0, float(gates.get("fast_gun_reserve_cap_usd") or 22.0), max(2.0, 0.085 * equity_start))
            active_wc_pool = max(10.0, equity_start - _fg_cap_sim)
        else:
            active_wc_pool = max(10.0, equity_start * 0.92)
        rw_notional = (
            min(75.0, max(18.0, equity_start * 0.16))
            if (equity_start >= 125.0 and allow_reward_carry)
            else 0.0
        )
        ps_lot = (
            min(60.0, max(15.0, equity_start * 0.12))
            if (equity_start >= 140.0 and allow_pre_split)
            else 0.0
        )
        xv_lot = (
            min(110.0, max(25.0, equity_start * 0.15))
            if (equity_start >= 253.0 and allow_cross_venue)
            else 0.0
        )
        nr3_lot = (
            min(140.0, max(35.0, equity_start * 0.14))
            if (equity_start >= 500.0 and allow_nr3)
            else 0.0
        )

        # Empirical utilization, maker fill-rate & taker capture multipliers:
        # Only engage empirical friction calibration when live funnel/trade telemetry exists so synthetic
        # seed stress tests (`closed_positions=[]`, no funnel) retain pure theoretical capacity bounds.
        if has_emp:
            obs_util = float(fm.get("observed_deployed_ratio") or 0.0)
            w72_turn = float(fm.get("w72h_daily_turnover_ratio") or 0.0)
            min_tier_util = 0.50 if equity_start >= 200.0 else 0.28
            base_util = min(0.82, max(min_tier_util, obs_util, min(0.72, w72_turn * 0.42)))
            util_mult = {
                "P25_CONSERVATIVE": min(0.75, max(0.34 if equity_start >= 200.0 else 0.24, base_util * 0.76)) / 0.92,
                "P50_BASE_FINLAND": min(0.86, max(0.56 if equity_start >= 200.0 else 0.30, base_util * 1.18)) / 0.92,
                "P75_LONDON_UPSIDE": min(0.92, max(0.74 if equity_start >= 200.0 else 0.55, base_util * 1.55)) / 0.92,
            }[scenario]

            m_posted = float(fm.get("maker_posted") or 0.0)
            m_filled = float(fm.get("maker_filled") or 0.0)
            if m_posted >= 20.0:
                obs_m_fill_rate = min(0.85, max(0.03, m_filled / m_posted))
                maker_capture_mult = {
                    "P25_CONSERVATIVE": max(0.42, min(0.85, 0.40 + 1.50 * obs_m_fill_rate)),
                    "P50_BASE_FINLAND": max(0.68, min(1.05, 0.62 + 1.80 * obs_m_fill_rate)),
                    "P75_LONDON_UPSIDE": max(0.92, min(1.22, 0.85 + 2.00 * obs_m_fill_rate)),
                }[scenario]
            else:
                maker_capture_mult = {
                    "P25_CONSERVATIVE": 0.54,
                    "P50_BASE_FINLAND": 0.82,
                    "P75_LONDON_UPSIDE": 1.06,
                }[scenario]

            t_eval = float(fm.get("taker_evaluated") or 0.0)
            t_exec = float(fm.get("taker_executed") or 0.0)
            if t_eval >= 20.0:
                raw_tcr = min(1.0, max(0.0, t_exec / t_eval))
                taker_capture_mult = {
                    "P25_CONSERVATIVE": max(0.18, min(0.55, raw_tcr * 0.65 + 0.18)),
                    "P50_BASE_FINLAND": max(0.42, min(0.78, raw_tcr * 0.90 + 0.40)),
                    "P75_LONDON_UPSIDE": max(0.68, min(0.95, raw_tcr + 0.52)),
                }[scenario]
            else:
                taker_capture_mult = {
                    "P25_CONSERVATIVE": 0.22,
                    "P50_BASE_FINLAND": 0.48,
                    "P75_LONDON_UPSIDE": 0.76,
                }[scenario]

            ws_watch = float(fm.get("ws_watch_tokens") or 0.0)
            ws_emits = float(fm.get("ws_snipe_emitted") or 0.0)
            s2_base_gate = (
                {"P25_CONSERVATIVE": 0.12, "P50_BASE_FINLAND": 0.20, "P75_LONDON_UPSIDE": 0.28}[scenario]
                if not s2_twap_enabled
                else 1.0
            )
            if ws_watch >= 10.0 and ws_emits <= 0.0:
                s2_capture_mult = s2_base_gate * (0.65 if scenario == "P75_LONDON_UPSIDE" else 0.35)
            else:
                s2_capture_mult = s2_base_gate
        else:
            util_mult = 1.0
            maker_capture_mult = 1.0
            taker_capture_mult = 1.0
            s2_capture_mult = (
                {"P25_CONSERVATIVE": 0.28, "P50_BASE_FINLAND": 0.35, "P75_LONDON_UPSIDE": 0.45}[scenario]
                if (not s2_twap_enabled and enforce_gates)
                else 1.0
            )

        # 1. Event-Diversified 606-Market UMA BOND1 (18s independent loop, 0% maker + <1h taker) + BOND2 + W_PRUNE1
        _sll_tte_s = float(gates.get("sll_liquid_zero_ask_max_tte_sec") or 0.0) if enforce_gates else 0.0
        _carry_tte_boost = 1.15 if _sll_tte_s >= 43200.0 else 1.0
        carry_pool = min(240.0, max(10.0, active_wc_pool - rw_notional - ps_lot - 0.50 * xv_lot)) * min(1.0, util_mult * _carry_tte_boost)
        carry_time_share = 0.86  # 14% intraday duty-cycle deducted when <70ms Cancel-on-Arb preempts makers
        carry_turns = 1.85 * carry_time_share * maker_vel_mult * maker_capture_mult * (1.0 + 0.30 * (cmult - 1.0))
        cap_carry_r = {"P25_CONSERVATIVE": 7.5, "P50_BASE_FINLAND": 13.5, "P75_LONDON_UPSIDE": 22.0}[scenario]
        pnl_carry_r = min(
            cap_carry_r,
            carry_pool * carry_turns * (0.0058 * _depth_decay(carry_pool * 0.20, knee_usd=85.0)),
        )

        # 2. Live WS Clinch Sniper & Guarded R1 Locks (B2_BARRIER_NO_LOCK / SP2_NBA_ENDGAME_LOCK / MKR_LOCK1; paused S2 TWAP = $0)
        t_clinch = min(65.0, max(6.5, equity_start * 0.24))
        clinch_fills = 1.65 * (0.50 * maker_vel_mult + 0.50 * taker_race_mult) * (1.0 + 0.25 * (cmult - 1.0))
        cap_s2 = {"P25_CONSERVATIVE": 6.5, "P50_BASE_FINLAND": 12.0, "P75_LONDON_UPSIDE": 21.0}[scenario]
        pnl_s2 = min(cap_s2, t_clinch * clinch_fills * (0.0105 * _depth_decay(t_clinch, knee_usd=70.0))) * s2_capture_mult
        if enforce_gates and not s2_twap_enabled and bool(gates.get("guarded_r1_live_enabled", False)):
            _r1_pct_g = min(0.05, max(0.01, float(gates.get("r1_max_nav_pct") or 0.03)))
            _b2_cap_g = float(gates.get("b2_canary_clip_cap_usd") or 7.50)
            _sp2_cap_g = float(gates.get("sp2_canary_clip_cap_usd") or 7.50)
            _avg_r1_cap_g = 0.5 * (_b2_cap_g + _sp2_cap_g)
            _eff_r1_clip = min(_avg_r1_cap_g, max(5.0, equity_start * _r1_pct_g))
            if equity_start > 260.0:
                _eff_r1_clip = min(max(_avg_r1_cap_g, equity_start * _r1_pct_g), max(5.0, equity_start * _r1_pct_g))
            _r1_open_g = max(15.0, float(gates.get("r1_max_open_risk_usd") or 30.0))
            _r1_conc_m = min(1.50, max(0.80, _r1_open_g / 30.0)) ** 0.40
            _r1_fills_d = {"P25_CONSERVATIVE": 1.4, "P50_BASE_FINLAND": 2.4, "P75_LONDON_UPSIDE": 4.2}[scenario] * _r1_conc_m
            _r1_ev_d = {"P25_CONSERVATIVE": 0.014, "P50_BASE_FINLAND": 0.022, "P75_LONDON_UPSIDE": 0.030}[scenario]
            _pnl_r1_guarded = min(cap_s2, _eff_r1_clip * _r1_fills_d * _r1_ev_d * _depth_decay(_eff_r1_clip, knee_usd=55.0))
            pnl_s2 = max(pnl_s2, _pnl_r1_guarded)

        # 3. D1 Same-Oracle & Quiet-Book Boxes (9 crypto + XAU/XAG with <70ms Selective Batch Cancel-on-Arb)
        d1_cap_r = 60.0 if equity_start < 98.0 else (120.0 if equity_start < 253.0 else (165.0 if equity_start < 1003.0 else 220.0))
        taker_util_mult = min(1.0, util_mult * 1.15) if has_emp else 1.0
        t_d1_r = min(d1_cap_r, max(7.3, equity_start * 0.42)) * taker_util_mult
        d1_fills_r = 1.45 * taker_race_mult * taker_capture_mult * (1.0 + 0.38 * (cmult - 1.0))
        cap_d1_r = {"P25_CONSERVATIVE": 15.0, "P50_BASE_FINLAND": 28.5, "P75_LONDON_UPSIDE": 52.0}[scenario]
        pnl_d1_r = min(cap_d1_r, t_d1_r * d1_fills_r * (0.0215 * _depth_decay(t_d1_r, knee_usd=75.0)))

        # 4. Full-Throttle CLASS_A/B 2-Leg Bridge (FT_DUP1, FT_STRIKE1, CAL1 168h ladders, COND1, NR2 m=2)
        #    + 1,200 Zero-Fee General Binaries (>=15 bps C1/ZEROFEE1 + passive maker-first + $0-gas Relayer V2 mergePositions)
        zf_cap_r = 55.0 if equity_start < 98.0 else (110.0 if equity_start < 253.0 else 165.0)
        t_zf_r = min(zf_cap_r, max(7.3, equity_start * 0.32)) * taker_util_mult
        _pm_zf_w = (
            0.30
            if (enforce_gates and (bool(gates.get("c1_passive_maker_first_enabled", False)) or bool(gates.get("xm_passive_maker_canary_enabled", False))))
            else 0.18
        )
        zf_capture_blend = (_pm_zf_w * maker_capture_mult + (1.0 - _pm_zf_w) * taker_capture_mult) if has_emp else 1.0
        zf_fills_r = 2.65 * (0.35 * maker_vel_mult + 0.65 * taker_race_mult) * zf_capture_blend * cmult
        cap_zf_r = {"P25_CONSERVATIVE": 12.0, "P50_BASE_FINLAND": 22.5, "P75_LONDON_UPSIDE": 38.0}[scenario]
        pnl_zf_r = min(cap_zf_r, t_zf_r * zf_fills_r * (0.0145 * _depth_decay(t_zf_r, knee_usd=80.0)))

        # 5. Dynamic Equity-Gated Riskless Unlocks ($125 MKR_REWARD/Family L + $140 Pre-Split Gun + $250 SCALE + $500 NR3+)
        pnl_unlock = 0.0
        if rw_notional > 0.0:
            pnl_unlock += rw_notional * 0.0135 * maker_vel_mult * maker_capture_mult
        if ps_lot > 0.0:
            ps_cycles = 2.10 * (0.40 * maker_vel_mult + 0.60 * taker_race_mult)
            cap_ps = {"P25_CONSERVATIVE": 8.0, "P50_BASE_FINLAND": 14.5, "P75_LONDON_UPSIDE": 25.0}[scenario]
            pnl_unlock += min(cap_ps, ps_lot * ps_cycles * (0.0115 * _depth_decay(ps_lot, knee_usd=75.0)))
        if xv_lot > 0.0:
            cap_xv = {"P25_CONSERVATIVE": 5.5, "P50_BASE_FINLAND": 10.5, "P75_LONDON_UPSIDE": 18.0}[scenario]
            pnl_unlock += min(cap_xv, xv_lot * 1.35 * maker_vel_mult * (0.0110 * _depth_decay(xv_lot, knee_usd=95.0)))
        if nr3_lot > 0.0:
            cap_nr3 = {"P25_CONSERVATIVE": 6.5, "P50_BASE_FINLAND": 12.5, "P75_LONDON_UPSIDE": 22.0}[scenario]
            pnl_unlock += min(cap_nr3, nr3_lot * 1.15 * taker_race_mult * taker_capture_mult * (0.0140 * _depth_decay(nr3_lot, knee_usd=95.0)))

        breakdown_r: Dict[str, float] = {
            "BOND1_and_BOND2_uma_resolution_carry": round(pnl_carry_r, 2),
            "S2_rtds_twap_and_clinch_locks": round(pnl_s2, 2),
            "D1_same_oracle_and_quiet_boxes": round(pnl_d1_r, 2),
            "V3_zero_loss_math_and_c1_merge_boxes": round(pnl_zf_r, 2),
            "dynamic_tier_unlock_sleeves": round(pnl_unlock, 2),
        }
        if equity_start >= 1003.0 and (allow_reward_carry or allow_pre_split or allow_cross_venue):
            milestone_r = "INSTITUTIONAL_RISKLESS (>=$1,003): Full-Throttle 100% Polymarket Stack ($165-$220 Caps + Atomic NR3+)"
        elif equity_start >= 500.0 and (allow_pre_split or allow_cross_venue or nr3_lot > 0.0):
            milestone_r = "MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + R0_44 Large LP Pools + Pre-Split Gun"
        elif equity_start >= 253.0:
            if not allow_cross_venue and not allow_pre_split:
                milestone_r = (
                    "SCALE_RISKLESS ($253-$500): Empirically Calibrated 100% Polymarket Cash Velocity "
                    "(Pre-Split & S2 TWAP Gated)"
                )
            else:
                milestone_r = "SCALE_RISKLESS ($253-$500): 100% Polymarket Focus + $120 D1/C1 Caps + Sharded WS Top-30"
        elif equity_start >= 140.0 and (allow_pre_split or allow_reward_carry):
            milestone_r = "TIER_2_UNLOCKED (>=$140): Pre-Split Atomic Overround Gun + MKR_REWARD/Family L + Full-Throttle 2-Leg"
        elif equity_start >= 125.0 and allow_reward_carry:
            milestone_r = "TIER_1_UNLOCKED ($125-$140): MKR_REWARD_LOCKED_CARRY + Family L Hedged Maker ($140 Pre-Split Next)"
        elif equity_start >= 125.0:
            milestone_r = "SEED_CALIBRATED_RISKLESS ($125+): Active Live Riskless Carry/D1/C1 (Expansion Sleeves Config-Gated)"
        else:
            milestone_r = "SEED_FULL_THROTTLE_RISKLESS (<$125): 606-UMA 18s BOND1 + 1,200-Bin 15bps C1 Merge + FT CLASS_A/B + D1"
        return round(sum(breakdown_r.values()), 2), breakdown_r, milestone_r

    fills_dir_base = {
        "P25_CONSERVATIVE": 0.85,
        "P50_BASE_FINLAND": 1.35,
        "P75_LONDON_UPSIDE": 1.95,
    }[scenario]
    ev_per_ticket_base = {
        "P25_CONSERVATIVE": 0.145,
        "P50_BASE_FINLAND": 0.182,
        "P75_LONDON_UPSIDE": 0.210,
    }[scenario]
    kelly_geom_drag = {
        "P25_CONSERVATIVE": 0.91,
        "P50_BASE_FINLAND": 0.95,
        "P75_LONDON_UPSIDE": 0.97,
    }[scenario]
    box_mult = {
        "P25_CONSERVATIVE": 0.62,
        "P50_BASE_FINLAND": 1.00,
        "P75_LONDON_UPSIDE": 1.42,
    }[scenario]

    t_v541 = compute_v541_ticket_size(equity_start)
    slot_mult = 1.28 if equity_start >= 253.0 else (1.15 if equity_start >= 150.0 else 1.00)
    eff_dir_fills = fills_dir_base * slot_mult
    ev_dir = ev_per_ticket_base * kelly_geom_drag * _depth_decay(t_v541, knee_usd=65.0)
    cap_dir = {"P25_CONSERVATIVE": 55.0, "P50_BASE_FINLAND": 95.0, "P75_LONDON_UPSIDE": 145.0}[scenario]
    pnl_dir = min(cap_dir, t_v541 * eff_dir_fills * ev_dir)

    # 2. D1 Same-Oracle & Quiet-Book Boxes (62W/0L combined, ~5 min hold, 90% cash allowance, 2-dec FOK quantizer)
    d1_cap = 60.0 if equity_start < 98.0 else (120.0 if equity_start < 253.0 else (150.0 if equity_start < 1003.0 else 220.0))
    t_d1 = min(d1_cap, max(14.0, equity_start * 0.48))
    d1_fills = 1.95 * box_mult * (1.0 + 0.45 * (cmult - 1.0))
    cap_d1 = {"P25_CONSERVATIVE": 24.0, "P50_BASE_FINLAND": 38.0, "P75_LONDON_UPSIDE": 58.0}[scenario]
    pnl_d1 = min(cap_d1, t_d1 * d1_fills * (0.031 * _depth_decay(t_d1, knee_usd=75.0)))

    # 3. Unleashed 0-Loss Mathematical Partition & Sports Boxes (live from Day 1 via _can_emit_zero_loss_math_live)
    zf_cap = (
        60.0
        if equity_start < 98.0
        else (max(60.0, equity_start * 0.40) if equity_start < 253.0 else (120.0 if equity_start < 1003.0 else 150.0))
    )
    t_zf = min(zf_cap, max(14.0, equity_start * 0.36))
    zf_fills = 1.20 * box_mult * cmult
    cap_zf = {"P25_CONSERVATIVE": 16.0, "P50_BASE_FINLAND": 26.0, "P75_LONDON_UPSIDE": 40.0}[scenario]
    pnl_zf = min(cap_zf, t_zf * zf_fills * (0.0235 * _depth_decay(t_zf, knee_usd=80.0)))

    # 4. Dual-Queue BOND1 UMA Carry (23W/0L shadow, 4W/0L live) + Liquid-Guarded MKR_LOCK1 (<=1 slot, <=90s)
    carry_cap = 45.25 if equity_start < 98.0 else (85.0 if equity_start < 253.0 else (130.0 if equity_start < 1003.0 else 180.0))
    t_carry = min(carry_cap, equity_start * 0.42)
    carry_fills = 2.10 * box_mult * (1.0 + 0.55 * (cmult - 1.0))
    cap_carry = {"P25_CONSERVATIVE": 6.5, "P50_BASE_FINLAND": 11.0, "P75_LONDON_UPSIDE": 17.0}[scenario]
    pnl_carry = min(cap_carry, t_carry * carry_fills * 0.0082)

    breakdown: Dict[str, float] = {
        "v541_high_z_directional_sniper": round(pnl_dir, 2),
        "D1_same_oracle_and_quiet_boxes": round(pnl_d1, 2),
        "V3_zero_loss_math_partition_boxes": round(pnl_zf, 2),
        "BOND1_and_liquid_MKR_LOCK1_carry": round(pnl_carry, 2),
    }

    if equity_start >= 1003.0:
        milestone = "INSTITUTIONAL (>=$1,003): 4 Dir Slots ($160-$200 Cap) + 10 Box Slots ($150-$220 L1 Depth Cap)"
    elif equity_start >= 253.0:
        milestone = "SCALE ($253-$1,003): 4 Dir Slots (22% Ticket) + $120-$150 Box Cap + 88% BOND1"
    elif equity_start >= 150.0:
        milestone = "HYPER_GROWTH 3-Slot (>=$150): 3 Crypto Dir Slots (26% Ticket) + $120 D1 Cap + 48h Velocity"
    elif equity_start >= 98.0:
        milestone = "HYPER_GROWTH ($98-$150): 26% Dir Ticket + $120 D1 / 40% ZF Box Cap + 48h Velocity"
    else:
        milestone = "UNLEASHED_LAUNCH (<$98): v5.4.1 High-Z Sniper + 90% D1 ($60) + 0-Loss Math Boxes + 78% BOND1"

    total_day_pnl = round(sum(breakdown.values()), 2)
    return total_day_pnl, breakdown, milestone


def estimate_single_day_trade_activity(
    equity_start: float,
    scenario: str,
    breakdown: Dict[str, float],
    *,
    is_strict_math_only: bool = False,
) -> Dict[str, Any]:
    """
    Estimates completed R0 economic trades/day (by sleeve bucket and total) and daily notional turnover USD
    from per-sleeve net PnL and SCALE/GROWTH/SEED clip geometry ($13-$32 carry clips, $14-$22 D1 boxes,
    $20-$95 C1/NR2 instant-merge clips).
    """
    eq = max(25.0, float(equity_start or 25.0))
    carry_pnl = max(0.0, float(breakdown.get("BOND1_and_BOND2_uma_resolution_carry", breakdown.get("BOND1_and_liquid_MKR_LOCK1_carry", 0.0)) or 0.0))
    clinch_pnl = max(0.0, float(breakdown.get("S2_rtds_twap_and_clinch_locks", 0.0) or 0.0))
    d1_pnl = max(0.0, float(breakdown.get("D1_same_oracle_and_quiet_boxes", 0.0) or 0.0))
    zf_pnl = max(0.0, float(breakdown.get("V3_zero_loss_math_and_c1_merge_boxes", breakdown.get("V3_zero_loss_math_partition_boxes", 0.0)) or 0.0))
    unl_pnl = max(0.0, float(breakdown.get("dynamic_tier_unlock_sleeves", 0.0) or 0.0))

    carry_clip = 18.5 if eq >= 200.0 else (14.0 if eq >= 100.0 else 10.5)
    d1_clip = min(48.0, 17.5 if eq >= 200.0 else (13.5 if eq >= 100.0 else 9.5)) * (1.18 if eq >= 500.0 else 1.0)
    zf_clip = min(85.0, 29.0 if eq >= 200.0 else (18.0 if eq >= 100.0 else 12.0)) * (1.25 if eq >= 500.0 else 1.0)

    # Average realized net edge per completed R0 trade (~62 bps on carry/clinch, ~295 bps on D1 box, ~95 bps on C1/NR2/CAL1)
    carry_edge_u = max(0.08, carry_clip * 0.0062)
    clinch_edge_u = max(0.10, (carry_clip * 0.90) * 0.0078)
    d1_edge_u = max(0.28, d1_clip * 0.0285)
    zf_edge_u = max(0.18, zf_clip * 0.0092)
    unl_edge_u = max(0.35, min(95.0, eq * 0.14) * 0.0115)

    n_carry = 0.0 if is_strict_math_only else ((carry_pnl / carry_edge_u) + (clinch_pnl / clinch_edge_u))
    n_d1 = d1_pnl / d1_edge_u
    n_zf = (zf_pnl / zf_edge_u) + (unl_pnl / unl_edge_u)
    tot_f = max(0.0, n_carry + n_d1 + n_zf)
    tot_i = max(1 if (carry_pnl + clinch_pnl + d1_pnl + zf_pnl + unl_pnl) > 0.05 else 0, int(round(tot_f)))
    notional_u = round(n_carry * carry_clip + n_d1 * d1_clip + n_zf * zf_clip, 2)
    return {
        "daily_trades_est": round(tot_f, 1),
        "daily_trades_int": tot_i,
        "carry_and_clinch_trades": round(n_carry, 1),
        "d1_dominance_boxes": round(n_d1, 1),
        "c1_negrisk_and_math_boxes": round(n_zf, 1),
        "daily_notional_usd": notional_u,
    }


def compute_live_equity_and_rates(
    live_st: Dict[str, Any],
    fallback_equity: float = 75.84,
) -> Dict[str, Any]:
    """
    Computes true cash-conserving portfolio equity, locked riskless box floor equity,
    and box-grouped economic trade win rates from `live_harvester_state.json`.
    """
    raw_total_eq = float(live_st.get("total_account_equity") or 0.0)
    _raw_br_val = live_st.get("live_bankroll") if live_st.get("live_bankroll") is not None else live_st.get("bankroll")
    raw_bankroll = float(_raw_br_val or 0.0)
    has_live_balance = (
        ("total_account_equity" in live_st and live_st.get("total_account_equity") is not None)
        or _raw_br_val is not None
    )

    active_pos = live_st.get("active_positions")
    active_legs = list(active_pos.values()) if isinstance(active_pos, dict) else []
    open_cost_val = 0.0
    box_legs_by_id: Dict[str, List[Dict[str, Any]]] = {}
    non_box_val = 0.0

    for leg in active_legs:
        if not isinstance(leg, dict):
            continue
        notional = float(leg.get("remaining_cost_basis", leg.get("notional_usd", 0.0)) or 0.0)
        partner_closed = leg.get("_closed_partner_leg")
        if (
            leg.get("is_dominance_box")
            and isinstance(partner_closed, dict)
            and float(partner_closed.get("payout_usd", 0.0) or 0.0) <= 0.01
        ):
            leg_val = max(
                float(leg.get("expected_terminal_payout_usd") or leg.get("entry_shares") or 0.0),
                notional + float(partner_closed.get("notional_usd", 0.0) or 0.0),
            )
            open_cost_val += leg_val
            non_box_val += leg_val
            continue

        cash_fee = 0.0
        if leg.get("is_dominance_box") or leg.get("is_single_leg_lock"):
            fee_asset = str(leg.get("entry_fee_asset") or "").upper()
            if fee_asset != "SHARES":
                cash_fee = float(leg.get("entry_fee_cash_usd") or leg.get("fee_usd") or 0.0)
            elif (
                leg.get("inventory_reconciled")
                and float(leg.get("fee_usd", 0.0) or 0.0) == 0.0
                and float(leg.get("fee_rate_applied", 0.0) or 0.0) > 0.0
                and float(leg.get("entry_shares", 0.0) or 0.0) > 0.0
                and float(leg.get("entry_shares", 0.0) or 0.0)
                >= float(leg.get("gross_entry_shares") or leg.get("entry_shares") or 0.0) - 0.02
            ):
                sh_l = float(leg["entry_shares"])
                rpx = notional / sh_l
                if 0.0 < rpx < 1.0:
                    fr_l = float(leg.get("fee_rate_applied") or 0.0)
                    fe_l = float(leg.get("fee_exponent_applied") or 1.0)
                    cash_fee = round(sh_l * fr_l * ((rpx * (1.0 - rpx)) ** fe_l), 4)

        leg_cost = notional + cash_fee
        open_cost_val += leg_cost
        bid_k = str(leg.get("box_id") or "").strip()
        if leg.get("is_dominance_box") and bid_k:
            box_legs_by_id.setdefault(bid_k, []).append(leg)
        else:
            non_box_val += leg_cost

    locked_maker_usd = 0.0
    stale_unverified_collat_drop_usd = 0.0
    collat_excludes_maker = (
        live_st.get("collateral_includes_resting_maker") is False
        or str(live_st.get("collateral_source") or "").upper() == "CLOB_BALANCE_API"
    )
    if isinstance(live_st.get("pending_entry_intents"), dict):
        for intent in live_st["pending_entry_intents"].values():
            if not isinstance(intent, dict):
                continue
            if collat_excludes_maker and (
                intent.get("live_maker_anchor_inflight")
                or intent.get("maker_wire_inflight")
                or intent.get("entry_order_id")
            ):
                locked_maker_usd += max(0.0, float(intent.get("notional_usd") or 0.0))
            if intent.get("live_maker_anchor_inflight"):
                matched_u = max(0.0, float(intent.get("matched_notional_usd") or 0.0))
                drop_u = max(0.0, float(intent.get("collat_drop_usd") or 0.0))
                hb_ts = float(intent.get("heartbeat_ts") or 0.0)
                surp_ts = float(intent.get("_collat_surplus_ts") or intent.get("ts") or 0.0)
                if drop_u > matched_u + 1e-6 and surp_ts > 0.0 and (hb_ts - surp_ts) >= 25.0:
                    stale_unverified_collat_drop_usd += drop_u - matched_u

    if has_live_balance:
        reconstructed_eq = raw_bankroll + open_cost_val + locked_maker_usd
        adj_raw_total_eq = max(0.0, raw_total_eq - stale_unverified_collat_drop_usd)
        live_equity = max(adj_raw_total_eq, reconstructed_eq)
    else:
        live_equity = float(fallback_equity)

    def _is_unhedged_residual_leg(p: Dict[str, Any]) -> bool:
        return (
            bool(p.get("is_legged_out_residual"))
            or str(p.get("box_type") or "").upper() == "MULTI_LEG_RESIDUAL"
            or "_UNWRESID_" in str(p.get("trade_id") or "")
        )

    def _is_uma_disputed_position(p: Dict[str, Any]) -> bool:
        if not isinstance(p, dict):
            return False
        if bool(p.get("uma_disputed") or p.get("is_uma_disputed") or p.get("disputed")):
            return True
        for k_st in ("umaResolutionStatus", "uma_resolution_status", "uma_status", "resolution_status"):
            if "disput" in str(p.get(k_st) or "").strip().lower():
                return True
        return False

    def _is_floor_haircut_leg(p: Dict[str, Any]) -> bool:
        return _is_unhedged_residual_leg(p) or _is_uma_disputed_position(p)

    has_floor_haircut = any(isinstance(x, dict) and _is_floor_haircut_leg(x) for x in active_legs)
    box_floor_val = 0.0
    for b_legs in box_legs_by_id.values():
        if len(b_legs) >= 2 and not any(_is_floor_haircut_leg(x) for x in b_legs):
            paired_sh = min(float(x.get("remaining_shares", x.get("entry_shares", 0.0)) or 0.0) for x in b_legs)
            box_floor_val += max(paired_sh, sum(float(x.get("remaining_cost_basis", x.get("notional_usd", 0.0)) or 0.0) for x in b_legs))
        else:
            box_floor_val += sum(
                0.0 if _is_floor_haircut_leg(x) else float(x.get("remaining_cost_basis", x.get("notional_usd", 0.0)) or 0.0)
                for x in b_legs
            )

    non_box_floor_val = 0.0
    for leg in active_legs:
        if not isinstance(leg, dict):
            continue
        bid_k = str(leg.get("box_id") or "").strip()
        if leg.get("is_dominance_box") and bid_k:
            continue
        if _is_floor_haircut_leg(leg):
            continue
        notional = float(leg.get("remaining_cost_basis", leg.get("notional_usd", 0.0)) or 0.0)
        if leg.get("is_single_leg_lock") or str(leg.get("box_type") or "").upper() == "SINGLE_LEG_LOCK" or str(leg.get("trade_id") or "").startswith(("WS_SNIPE_", "LOCK1_", "MKR_LOCK1_")):
            rem_sh = float(leg.get("remaining_shares", leg.get("entry_shares", 0.0)) or 0.0)
            non_box_floor_val += max(notional, rem_sh)
        else:
            non_box_floor_val += notional

    raw_floor_sum = raw_bankroll + non_box_floor_val + box_floor_val + locked_maker_usd
    locked_floor_equity = (
        (raw_floor_sum if has_floor_haircut else max(live_equity, raw_floor_sum))
        if has_live_balance
        else live_equity
    )
    hwm_equity = max(float(live_st.get("high_water_mark_equity") or 0.0), live_equity)

    closed_live = [t for t in (live_st.get("closed_positions") or []) if isinstance(t, dict)]
    box_counts: Dict[str, int] = {}
    for t in closed_live:
        bk = str(t.get("box_id") or "").strip()
        if bk:
            box_counts[bk] = box_counts.get(bk, 0) + 1

    econ_groups: Dict[str, Dict[str, Any]] = {}
    for idx, t in enumerate(closed_live):
        raw_p = t.get("realized_pnl_usd")
        if raw_p is None:
            raw_p = t.get("net_pnl_usd")
        if raw_p is not None:
            leg_pnl = float(raw_p)
        else:
            leg_pnl = (
                float(t.get("realized_exit_cash", 0.0) or 0.0)
                - float(t.get("notional_usd", 0.0) or 0.0)
                - float(t.get("fee_usd", 0.0) or 0.0)
            )
        bk = str(t.get("box_id") or "").strip()
        is_grouped_box = bool(bk) and (bool(t.get("is_dominance_box")) or box_counts.get(bk, 0) > 1)
        g_key = f"BOX::{bk}" if is_grouped_box else f"TRD::{idx}::{t.get('trade_id') or idx}"
        grp = econ_groups.setdefault(g_key, {"pnl": 0.0, "any_won_flag": False, "legs": 0})
        grp["pnl"] += leg_pnl
        grp["legs"] += 1
        if t.get("won") is True:
            grp["any_won_flag"] = True

    econ_total = len(econ_groups)
    econ_wins = sum(
        1
        for g in econ_groups.values()
        if g["pnl"] > 0.0 or (abs(g["pnl"]) <= 1e-9 and g["any_won_flag"])
    )
    econ_wr_pct = round(100.0 * econ_wins / econ_total, 2) if econ_total > 0 else 0.0

    return {
        "live_equity": live_equity,
        "locked_floor_equity": locked_floor_equity,
        "liquid_working_cash_usd": round(raw_bankroll + box_floor_val, 4) if has_live_balance else round(live_equity, 4),
        "frozen_single_leg_cost_usd": round(non_box_val, 4) if has_live_balance else 0.0,
        "hwm_equity": hwm_equity,
        "closed_legs_count": len(closed_live),
        "economic_trades_count": econ_total,
        "economic_wins": econ_wins,
        "economic_win_rate_pct": econ_wr_pct,
    }


def compute_post_pcl141_full_fleet_projections(
    anchor_nav_usd: float,
    strat_cfg: Optional[Dict[str, Any]] = None,
    *,
    days: int = 90,
    start_date: Optional[Any] = None,
    strict_pure_riskless: bool = False,
) -> Dict[str, Any]:
    """
    Post-`PCL-141` Full-Fleet Multi-Engine Daily Compounding Model (Non-Cash Model Projection):
      Models all 5 live deployed engines on `kraken-finland` with explicit L1/L2 CLOB depth
      saturation knees and daily dollar ceilings (so `% / day` sits in the `5%-10%+/day`
      operating band at `$135-$250` NAV — matching `2026-12-11 05:45-14:30 UTC` realized
      `+$3.4536 / 8.75h = +$9.47/day` (`+6.86%/day`) — and tapers sub-linearly as NAV scales
      past `$253` -> `$500` -> `$1,000+`):
        1. `d1_and_xm_passive_boxes_usd`: Sub-35ms WS `D1` + standing-R0 `SP3`/`SP1_NBA` +
           `PCL-141` `3.0x` elastic auto-trimmed `B3`/`CM_B3`/`CAL1` maker boxes.
        2. `promoted_r0_22_tracks_and_negrisk_convert_usd`: `22` promoted `BARBELL_R0_01..R0_43`
           Pure-R0 tracks (`R0_39`/`R0_42` `<5s` `NegRiskAdapter.convertPositions` + tracked
           `$0.00`-cost freeroll `YES` asks, `R0_26` `300s` auto-renewing UFC/sports corridors).
        3. `r0_44_cross_condition_lp_reward_shield_usd`: `PCL-141` cross-condition `R0_44`
           (`646` live active CLOB sampling pools + sibling NegRisk / strike / deadline hedges)
           + `20%-25%` V2 midrange maker fee rebates (`min_size=50` pools unlock at `>=$143` NAV).
        4. `clinch_bond1_bond3_mkr_lock1_usd`: Post-clinch `$0.997-$0.999` velocity sweeper
           with `PCL-140` `<=20s` congested-wall fast eviction.
        5. `vetted_barbell_maker_and_dn_smile_usd`: Active `0%`-fee maker `T4B` (`5`-share floor,
           `5.0d` TTE), `DELTA_NEUTRAL_CRYPTO_SMILE_PAIR` / `T13A`, `T2C`, `T8D`, `T9K`, and
           `T12C`-sharp-contradiction-vetoed `T4C` (`P25` applies `0.31x` variance/drawdown
           haircut bounded by the `$7.50/day` UTC loss circuit breaker; `$0` if `strict_pure_riskless`).
    """
    rb = (strat_cfg.get("riskless_boxes") or {}) if isinstance(strat_cfg, dict) else {}
    bb_live = bool(rb.get("enable_barbell_graduated_live", True)) and not strict_pure_riskless
    grad_tracks = [str(t) for t in (rb.get("barbell_graduated_tracks") or ()) if t]
    r0_prom_n = sum(1 for t in grad_tracks if t.startswith("R0_")) or 22
    r0_scale_factor = min(1.10, max(0.75, float(r0_prom_n) / 22.0))

    base_dt = start_date if start_date is not None else datetime.now(timezone.utc).date()
    nav0 = round(max(10.0, float(anchor_nav_usd or 138.16)), 2)
    scenarios = ("P25_CONSERVATIVE", "P50_BASE_FINLAND", "P75_ACTIVE_DISPERSION")
    eq_map = {sc: nav0 for sc in scenarios}
    targets = (140, 150, 200, 250, 253, 500, 1000, 2500, 5000, 10000)
    eta_map: Dict[str, Dict[str, Any]] = {f"usd_{m}": {} for m in targets}
    dt0_s = base_dt.isoformat()
    for m in targets:
        if nav0 >= float(m) - 1e-6:
            for sk in ("p25", "p50", "p75"):
                eta_map[f"usd_{m}"][f"{sk}_day"] = 0
                eta_map[f"usd_{m}"][f"{sk}_date_utc"] = dt0_s

    def _fleet_day(eq_s: float, sc: str) -> Tuple[float, float, Dict[str, float], str]:
        sc_m = {
            "P25_CONSERVATIVE": (0.53, 0.52, 0.31),
            "P50_BASE_FINLAND": (1.00, 1.00, 1.00),
            "P75_ACTIVE_DISPERSION": (1.76, 1.78, 1.86),
        }[sc]
        m_r0_box, m_rw, m_bb = sc_m

        # 1. D1 WS + Elastic-Trimmed XM_PASSIVE (B3 / CM_B3 / SP3 / SP1_NBA / CAL1)
        p_d1 = min(175.0, eq_s * 0.42)
        c_d1 = {"P25_CONSERVATIVE": 14.0, "P50_BASE_FINLAND": 26.0, "P75_ACTIVE_DISPERSION": 46.0}[sc]
        u_d1 = min(c_d1, p_d1 * 0.0390 * m_r0_box * _depth_decay(p_d1 * 0.35, knee_usd=95.0))

        # 2. 22 Promoted Pure-R0 Tracks (R0_39/R0_42 <5s NegRisk Convert + Free-Tail YES + R0_26 300s UFC/Sports)
        p_r0 = min(230.0, eq_s * 0.55)
        c_r0 = {"P25_CONSERVATIVE": 16.0, "P50_BASE_FINLAND": 30.0, "P75_ACTIVE_DISPERSION": 52.0}[sc]
        u_r0 = min(c_r0, p_r0 * 0.0292 * r0_scale_factor * m_r0_box * _depth_decay(p_r0 * 0.35, knee_usd=120.0))

        # 3. R0_44 Cross-Condition Hedged LP Reward Shield + V2 Midrange Maker Rebates (min_size=50 unlocks >=$143)
        p_rw = min(185.0, eq_s * 0.35)
        ms50_mult = 1.16 if eq_s >= 143.0 else 1.00
        c_rw = {"P25_CONSERVATIVE": 11.0, "P50_BASE_FINLAND": 21.0, "P75_ACTIVE_DISPERSION": 36.0}[sc]
        u_rw = min(c_rw, p_rw * 0.0300 * ms50_mult * m_rw * _depth_decay(p_rw * 0.40, knee_usd=110.0))

        # 4. Post-Clinch $0.997-$0.999 Velocity Sweeper (BOND1 / BOND3 / MKR_LOCK1, <=20s wall eviction)
        p_cl = min(220.0, eq_s * 0.45)
        c_cl = {"P25_CONSERVATIVE": 8.5, "P50_BASE_FINLAND": 15.0, "P75_ACTIVE_DISPERSION": 25.0}[sc]
        u_cl = min(c_cl, p_cl * 0.0172 * m_r0_box * _depth_decay(p_cl * 0.30, knee_usd=115.0))

        # 5. Vetted 0%-Fee Maker & Delta-Neutral Barbell (T4B / DN_SMILE / T13A / T2C / T8D / T9K / Vetoed T4C)
        if bb_live:
            p_bb = min(195.0, eq_s * 0.45)
            c_bb = {"P25_CONSERVATIVE": 9.0, "P50_BASE_FINLAND": 24.0, "P75_ACTIVE_DISPERSION": 44.0}[sc]
            u_bb = min(c_bb, p_bb * 0.0342 * m_bb * _depth_decay(p_bb * 0.30, knee_usd=105.0))
        else:
            u_bb = 0.0

        # 6. >=$500 Atomic Multileg NegRisk NR3+ Unlock
        u_nr3 = 0.0
        if eq_s >= 500.0:
            p_nr3 = min(150.0, eq_s * 0.16)
            c_nr3 = {"P25_CONSERVATIVE": 4.5, "P50_BASE_FINLAND": 8.5, "P75_ACTIVE_DISPERSION": 15.0}[sc]
            u_nr3 = min(c_nr3, p_nr3 * 0.036 * m_r0_box * _depth_decay(p_nr3, knee_usd=120.0))

        bd = {
            "d1_and_xm_passive_boxes_usd": round(u_d1, 2),
            "promoted_r0_22_tracks_and_negrisk_convert_usd": round(u_r0, 2),
            "r0_44_cross_condition_lp_reward_shield_usd": round(u_rw, 2),
            "clinch_bond1_bond3_mkr_lock1_usd": round(u_cl, 2),
            "vetted_barbell_maker_and_dn_smile_usd": round(u_bb, 2),
            "atomic_multileg_nr3_unlock_usd": round(u_nr3, 2),
        }
        pure_r0_tot = round(u_d1 + u_r0 + u_rw + u_cl + u_nr3, 2)
        tot = round(sum(bd.values()), 2)
        if eq_s >= 1000.0:
            ms_lbl = "INSTITUTIONAL_FLEET (>=$1,000): 100% Polymarket L1/L2 Depth-Tapered R0+Barbell + Atomic NR3 + WS Top-30"
        elif eq_s >= 500.0:
            ms_lbl = "MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell"
        elif eq_s >= 250.0:
            ms_lbl = "SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield"
        elif eq_s >= 143.0:
            ms_lbl = "HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks"
        else:
            ms_lbl = "HYPER_GROWTH_LAUNCH ($100-$143): PCL-141 Cross-Cond R0_44 + Elastic B3/CM_B3 + T4B 5sh Maker"
        return tot, pure_r0_tot, bd, ms_lbl

    sim_days = max(int(days), 365)
    rows: List[Dict[str, Any]] = []
    horizons: Dict[str, Dict[str, Any]] = {}
    for d in range(1, sim_days + 1):
        dt_s = (base_dt + timedelta(days=d - 1)).isoformat()
        r: Dict[str, Any] = {"day": d, "date_utc": dt_s}
        for sc in scenarios:
            sk = sc.split("_")[0].lower()
            eq_prev = eq_map[sc]
            tot_d, r0_only_d, bd_d, ms_d = _fleet_day(eq_prev, sc)
            pct_d = round(100.0 * tot_d / max(1.0, eq_prev), 2)
            eq_next = round(eq_prev + tot_d, 2)
            eq_map[sc] = eq_next
            r[f"{sk}_start_equity_usd"] = eq_prev
            r[f"{sk}_daily_pnl_usd"] = tot_d
            r[f"{sk}_pure_r0_daily_pnl_usd"] = r0_only_d
            r[f"{sk}_daily_return_pct"] = pct_d
            r[f"{sk}_end_equity_usd"] = eq_next
            r[f"{sk}_cum_net_profit_usd"] = round(eq_next - nav0, 2)
            if sc == "P50_BASE_FINLAND":
                r["p50_engine_breakdown_usd"] = bd_d
                r["active_regime_and_milestone"] = ms_d
            for m in targets:
                mk = f"usd_{m}"
                if f"{sk}_day" not in eta_map[mk] and eq_next >= float(m):
                    eta_map[mk][f"{sk}_day"] = d
                    eta_map[mk][f"{sk}_date_utc"] = dt_s
        if d <= int(days):
            rows.append(r)
        if d in (1, 3, 7, 10, 14, 21, 30, 60, 90, 180, 365):
            horizons[f"day_{d}"] = dict(r)

    return {
        "model_tag": "v10.1_post_pcl141_full_fleet_depth_tapered",
        "non_guaranteed_disclaimer": (
            "Model projection (not guaranteed profit): Engines 1-4 are Pure-R0 payoff-dominance/atomic-convert "
            "arbitrage constrained by live CLOB L1/L2 depth and fill probability; Engine 5 (non-R0 Barbell maker / "
            "delta-neutral smile) carries bounded model variance guarded by the $7.50/day UTC circuit breaker."
        ),
        "anchor_nav_usd": nav0,
        "empirical_intraday_validation": {
            "window_utc": "2026-12-11 05:45 -> 14:30 UTC (8.75h post-PCL-139/140)",
            "start_nav_usd": 134.7038,
            "end_nav_usd": 138.1574,
            "realized_and_mtm_gain_usd": 3.4536,
            "annualized_24h_pace_usd_per_day": 9.47,
            "annualized_24h_pace_pct_per_day": 7.03,
        },
        "day_1_daily_return_pct_band": {
            "p25_conservative_pct": rows[0]["p25_daily_return_pct"] if rows else 0.0,
            "p50_base_pct": rows[0]["p50_daily_return_pct"] if rows else 0.0,
            "p75_active_dispersion_pct": rows[0]["p75_daily_return_pct"] if rows else 0.0,
            "p50_pure_r0_only_usd": rows[0]["p50_pure_r0_daily_pnl_usd"] if rows else 0.0,
            "p50_total_fleet_usd": rows[0]["p50_daily_pnl_usd"] if rows else 0.0,
        },
        "milestone_eta_days": eta_map,
        "summary_horizons": horizons,
        "day_by_day_schedule": rows,
    }


def compute_v11_dual_bucket_projections(
    anchor_nav_usd: float,
    strat_cfg: Optional[Dict[str, Any]] = None,
    *,
    days: int = 90,
    start_date: Optional[Any] = None,
    strict_pure_riskless: bool = False,
) -> Dict[str, Any]:
    """
    DOMINUS v11.0 (`PCL-153`..`PCL-161`) Honest Dual-Bucket Positive-CLV Geometric Compounding Model:
      Replaces the stale `PCL-141` model (which attributed `$6.30/d` to `POL-29`-disabled 2-leg `R0_*`
      maker-anchor / `R0_44` / `XM_PASSIVE` boxes) with actual deployed live architecture:
        - Bucket 1 — Deterministic `R0` Base (`<= 88%` NAV pool, always-on):
          Single-leg post-clinch & UMA-proposed locks (`BOND1`/`BOND2`/`MKR_LOCK1`/`SP4`/`SP2`) plus
          strictly atomic `<5s` `C1`/`NR2` and tight `1`-loss / `$2/d` `D1` probation (`~0.15%-0.65%/d`
          at `$125-$250` NAV, scaling smoothly with depth knees).
        - Bucket 2 — Positive-CLV Geometric Growth Engine (`<= 45%` NAV pool, `16%` NAV crypto net-delta
          cap, `0.50x` Fractional Kelly, strict `0%`-fee `POST_ONLY_MAKER`, `<= 48h` binary exit parity,
          dynamic `-5%` NAV daily breaker & `10%/20%` HWM throttle):
          Active tracks (`T4C`, `T2C` <= 3.5d, `T5G` w/ Binance 1m wick curve). Explicitly deducts
          geometric variance drag `0.5 * sigma^2` to report honest `E[log(1 + r)]` compounding alongside
          a separate uncorrelated-pipeline upside reference (`+1-2` `POL-27` non-crypto graduates).
    """
    rb = (strat_cfg.get("riskless_boxes") or {}) if isinstance(strat_cfg, dict) else {}
    bb_live = (
        bool(rb.get("enable_barbell_graduated_live", True))
        and not bool(rb.get("single_leg_post_clinch_only_mode", False))
        and not strict_pure_riskless
    )
    if strat_cfg is None:
        grad_tracks = [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        ]
    else:
        grad_tracks = [str(t) for t in (rb.get("barbell_graduated_tracks") or ()) if t]
    b2_tracks = [t for t in grad_tracks if not t.startswith("R0_")]
    _raw_t2c_tte = rb.get("barbell_t2c_max_tte_days", 3.5)
    t2c_tte_d = 3.5 if _raw_t2c_tte is None else float(_raw_t2c_tte)
    if not math.isfinite(t2c_tte_d):
        t2c_tte_d = 3.5
    t2c_active_mult = 1.0 if (t2c_tte_d >= 2.5 and "T2C_DERIBIT_IV_AND_MACRO_LADDERS" in b2_tracks) else 0.35
    b2_count = len(b2_tracks)
    non_crypto_b2 = sum(
        1
        for t in b2_tracks
        if t not in {
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
        }
    )

    base_dt = start_date if start_date is not None else datetime.now(timezone.utc).date()
    try:
        _nav_raw = 127.0 if anchor_nav_usd is None else float(anchor_nav_usd)
    except (TypeError, ValueError):
        _nav_raw = 127.0
    if not math.isfinite(_nav_raw):
        _nav_raw = 127.0
    nav0 = round(max(10.0, _nav_raw), 2)
    scenarios = ("P25_CONSERVATIVE", "P50_BASE_V11", "P75_ACTIVE_DISPERSION")
    eq_map = {sc: nav0 for sc in scenarios}
    targets = (150, 200, 250, 500, 1000, 2500, 5000, 10000)
    eta_map: Dict[str, Dict[str, Any]] = {f"usd_{m}": {} for m in targets}
    dt0_s = base_dt.isoformat()
    for m in targets:
        if nav0 >= float(m) - 1e-6:
            for sk in ("p25", "p50", "p75"):
                eta_map[f"usd_{m}"][f"{sk}_day"] = 0
                eta_map[f"usd_{m}"][f"{sk}_date_utc"] = dt0_s

    def _v11_day(eq_s: float, sc: str) -> Tuple[float, float, float, Dict[str, float], str]:
        sc_params = {
            "P25_CONSERVATIVE": (0.50, 0.0110, 0.0180),
            "P50_BASE_V11": (1.00, 0.0310, 0.0245),
            "P75_ACTIVE_DISPERSION": (1.85, 0.0560, 0.0340),
        }[sc]
        m_b1, b2_base_rate, sigma_d = sc_params

        # Bucket 1: Single-leg post-clinch (`BOND1`/`MKR_LOCK1`/`SP4`/`SP2`) + atomic `C1`/`NR2` + guarded `D1`
        b1_clinch = round(m_b1 * min(4.20, 0.0022 * min(eq_s, 500.0) + 0.0009 * max(0.0, eq_s - 500.0)), 2)
        b1_atomic = round(m_b1 * min(3.80, 0.0011 * min(eq_s, 600.0) + 0.0005 * max(0.0, eq_s - 600.0)), 2)
        b1_nr3 = round(m_b1 * min(3.50, 0.0032 * max(0.0, eq_s - 500.0)), 2) if eq_s >= 500.0 else 0.0
        b1_total = round(b1_clinch + b1_atomic + b1_nr3, 2)

        # Bucket 2: Positive-CLV 0%-fee maker (`T4C`, `T2C` <=3.5d, `T5G`) with L1/L2 depth taper past $450 NAV
        # and honest geometric variance drag (-0.5 * sigma^2).
        if bb_live and b2_count > 0:
            breadth = 0.0
            if "T4C_MIDRANGE_DERIBIT_IV_SKEW" in b2_tracks:
                breadth += 0.72
            if "T2C_DERIBIT_IV_AND_MACRO_LADDERS" in b2_tracks:
                breadth += 0.18 * t2c_active_mult
            if "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV" in b2_tracks:
                breadth += 0.10
            if breadth <= 0.0:
                breadth = min(1.0, 0.35 * b2_count)
            uncorr_boost = min(0.55, 0.28 * non_crypto_b2)
            eff_sigma = sigma_d / math.sqrt(1.0 + 0.55 * non_crypto_b2)
            geom_rate = max(0.0, (b2_base_rate * (breadth + uncorr_boost)) - 0.5 * (eff_sigma ** 2))
            eff_cap_eq = min(eq_s, 450.0) + 0.38 * max(0.0, min(eq_s, 1500.0) - 450.0) + 0.08 * max(0.0, eq_s - 1500.0)
            b2_cap_usd = {"P25_CONSERVATIVE": 10.0, "P50_BASE_V11": 24.0, "P75_ACTIVE_DISPERSION": 46.0}[sc]
            b2_total = round(min(b2_cap_usd, eff_cap_eq * geom_rate), 2) if geom_rate > 0.0 else 0.0
        else:
            b2_total = 0.0

        tot = round(b1_total + b2_total, 2)
        b2_suffix = (
            f" + B2 T4C/T2C(<={t2c_tte_d:.1f}d)/T5G 0%-Maker"
            if (bb_live and b2_count > 0)
            else " (Bucket 1 R0 Only)"
        )
        if eq_s < 250.0:
            regime = f"HYPER_GROWTH_V11 ($100-$250): B1 Post-Clinch/Atomic{b2_suffix}"
        elif eq_s < 500.0:
            regime = f"SCALE_V11 ($250-$500): Proportional 16% Delta{b2_suffix}"
        elif eq_s < 1000.0:
            regime = f"MULTILEG_ATOMIC_V11 ($500-$1,000): >=3-Leg Atomic NR3{b2_suffix}"
        else:
            regime = f"INSTITUTIONAL_V11 ($1,000+): Single-Venue L1/L2 Depth Plateau{b2_suffix}"

        bdown = {
            "bucket1_post_clinch_usd": b1_clinch,
            "bucket1_atomic_c1_nr2_d1_usd": b1_atomic,
            "bucket1_nr3_multileg_usd": b1_nr3,
            "bucket2_positive_clv_maker_usd": b2_total,
        }
        return tot, b1_total, b2_total, bdown, regime

    rows: List[Dict[str, Any]] = []
    sim_days = max(max(1, int(days)), 365)
    horizons: Dict[str, Dict[str, Any]] = {}
    for d in range(1, sim_days + 1):
        d_iso = (base_dt + timedelta(days=d - 1)).isoformat()
        day_rec: Dict[str, Any] = {"day": d, "date_utc": d_iso}
        for sc, sk in (
            ("P25_CONSERVATIVE", "p25"),
            ("P50_BASE_V11", "p50"),
            ("P75_ACTIVE_DISPERSION", "p75"),
        ):
            eq_s = eq_map[sc]
            pnl_d, b1_d, b2_d, bdown_d, regime_s = _v11_day(eq_s, sc)
            eq_e = round(eq_s + pnl_d, 2)
            eq_map[sc] = eq_e
            day_rec[f"{sk}_start_equity_usd"] = eq_s
            day_rec[f"{sk}_daily_pnl_usd"] = pnl_d
            day_rec[f"{sk}_bucket1_r0_daily_pnl_usd"] = b1_d
            day_rec[f"{sk}_bucket2_clv_daily_pnl_usd"] = b2_d
            day_rec[f"{sk}_daily_return_pct"] = round((pnl_d / max(10.0, eq_s)) * 100.0, 2)
            day_rec[f"{sk}_end_equity_usd"] = eq_e
            day_rec[f"{sk}_cum_net_profit_usd"] = round(eq_e - nav0, 2)
            if sk == "p50":
                day_rec["p50_engine_breakdown_usd"] = bdown_d
                day_rec["active_regime_and_milestone"] = regime_s
            for m in targets:
                if f"{sk}_day" not in eta_map[f"usd_{m}"] and eq_e >= float(m) - 1e-6:
                    eta_map[f"usd_{m}"][f"{sk}_day"] = d
                    eta_map[f"usd_{m}"][f"{sk}_date_utc"] = d_iso
        if d <= int(days):
            rows.append(day_rec)
        if d in (1, 3, 7, 10, 14, 21, 30, 60, 90, 180, 365):
            horizons[f"day_{d}"] = dict(day_rec)

    d1_ref = rows[0] if rows else horizons.get("day_1", {})
    return {
        "model_tag": "dominus_v11_dual_bucket_positive_clv_v1",
        "supersedes": "post_pcl141_full_fleet_v1",
        "non_guaranteed_disclaimer": (
            "Forward projections are non-guaranteed geometric compounding estimates (`E[log(1+r)]`) anchored to "
            "reconciled live NAV and active v11.0 Dual-Bucket config (`Bucket 1` post-clinch/atomic R0 + "
            "`Bucket 2` 0%-fee positive-CLV maker `T4C`/`T2C`/`T5G`, `16%` NAV crypto delta cap, `-5%` daily "
            "breaker, `10%/20%` HWM throttle). VM costs excluded per R3."
        ),
        "anchor_nav_usd": nav0,
        "active_bucket2_tracks": b2_tracks,
        "t2c_max_tte_days": t2c_tte_d,
        "day_1_daily_return_pct_band": {
            "p25_conservative_pct": d1_ref.get("p25_daily_return_pct", 0.0),
            "p50_base_pct": d1_ref.get("p50_daily_return_pct", 0.0),
            "p75_active_dispersion_pct": d1_ref.get("p75_daily_return_pct", 0.0),
            "p50_bucket1_r0_usd": d1_ref.get("p50_bucket1_r0_daily_pnl_usd", 0.0),
            "p50_bucket2_clv_usd": d1_ref.get("p50_bucket2_clv_daily_pnl_usd", 0.0),
            "p50_total_fleet_usd": d1_ref.get("p50_daily_pnl_usd", 0.0),
        },
        "milestone_eta_days": eta_map,
        "summary_horizons": horizons,
        "day_by_day_schedule": rows,
    }


def _simulate_cash_horizon(
    start_cash: float,
    days_n: int,
    scale_up_thr: float,
    *,
    strict_pure_riskless: bool = False,
    start_date: Optional[Any] = None,
    live_config_gates: Optional[Dict[str, Any]] = None,
    live_funnel_metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    scenarios = ("P25_CONSERVATIVE", "P50_BASE_FINLAND", "P75_LONDON_UPSIDE")
    eq_map = {sc: float(start_cash) for sc in scenarios}
    cum_tr_map = {sc: 0.0 for sc in scenarios}
    cum_not_p50 = 0.0
    base_dt = start_date if start_date is not None else datetime.now(timezone.utc).date()
    out: Dict[str, Dict[str, Any]] = {}
    for d in range(1, max(days_n, 365) + 1):
        p50_day = 0.0
        day_tr_map: Dict[str, float] = {}
        p50_not_d = 0.0
        for sc in scenarios:
            pnl_d, bdown_h, _ = simulate_single_day_net_pnl(
                d,
                max(10.0, eq_map[sc]),
                sc,
                scale_up_threshold=scale_up_thr,
                riskless_only=True,
                strict_pure_riskless=strict_pure_riskless,
                live_config_gates=live_config_gates,
                live_funnel_metrics=live_funnel_metrics,
            )
            act_h = estimate_single_day_trade_activity(
                max(10.0, eq_map[sc]),
                sc,
                bdown_h,
                is_strict_math_only=strict_pure_riskless,
            )
            eq_map[sc] = round(eq_map[sc] + pnl_d, 2)
            cum_tr_map[sc] += float(act_h["daily_trades_est"])
            day_tr_map[sc] = float(act_h["daily_trades_est"])
            if sc == "P50_BASE_FINLAND":
                p50_day = pnl_d
                p50_not_d = float(act_h["daily_notional_usd"])
                cum_not_p50 += p50_not_d
        if d in (1, 4, 7, 10, 14, 21, 30, 60, 90, 180, 365):
            vm_cum = 0.0
            p25_net = round(eq_map["P25_CONSERVATIVE"] - float(start_cash), 2)
            p50_net = round(eq_map["P50_BASE_FINLAND"] - float(start_cash), 2)
            p75_net = round(eq_map["P75_LONDON_UPSIDE"] - float(start_cash), 2)
            out[f"day_{d}"] = {
                "date_utc": (base_dt + timedelta(days=d - 1)).isoformat(),
                "p25_equity": eq_map["P25_CONSERVATIVE"],
                "p50_equity": eq_map["P50_BASE_FINLAND"],
                "p75_equity": eq_map["P75_LONDON_UPSIDE"],
                "p50_daily_pnl": p50_day,
                "p25_daily_trades": round(day_tr_map["P25_CONSERVATIVE"], 1),
                "p50_daily_trades": round(day_tr_map["P50_BASE_FINLAND"], 1),
                "p75_daily_trades": round(day_tr_map["P75_LONDON_UPSIDE"], 1),
                "p25_cum_trades": int(round(cum_tr_map["P25_CONSERVATIVE"])),
                "p50_cum_trades": int(round(cum_tr_map["P50_BASE_FINLAND"])),
                "p75_cum_trades": int(round(cum_tr_map["P75_LONDON_UPSIDE"])),
                "p50_daily_notional_usd": round(p50_not_d, 2),
                "p50_cum_notional_usd": round(cum_not_p50, 2),
                "p25_net_profit": p25_net,
                "p50_net_profit": p50_net,
                "p75_net_profit": p75_net,
                "vm_cost_cum_usd": vm_cum,
                "p25_net_after_vm_usd": p25_net,
                "p50_net_after_vm_usd": p50_net,
                "p75_net_after_vm_usd": p75_net,
            }
    return out


def _compute_cash_milestone_etas(
    start_cash: float,
    scale_up_thr: float,
    *,
    strict_pure_riskless: bool = False,
    max_days: int = 540,
    start_date: Optional[Any] = None,
    live_config_gates: Optional[Dict[str, Any]] = None,
    live_funnel_metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    scenarios = ("P25_CONSERVATIVE", "P50_BASE_FINLAND", "P75_LONDON_UPSIDE")
    targets = (100, 150, 250, 253, 500, 1000, 2500, 5000, 10000)
    eta_map: Dict[str, Dict[str, Any]] = {f"usd_{m}": {} for m in targets}
    eq_map = {sc: float(start_cash) for sc in scenarios}
    base_dt = start_date if start_date is not None else datetime.now(timezone.utc).date()
    dt0_str = base_dt.isoformat()
    for m in targets:
        if float(start_cash) >= float(m) - 1e-6:
            mk = f"usd_{m}"
            for short_k in ("p25", "p50", "p75"):
                eta_map[mk][f"{short_k}_day"] = 0
                eta_map[mk][f"{short_k}_date_utc"] = dt0_str
    for d in range(1, max_days + 1):
        dt_str = (base_dt + timedelta(days=d - 1)).isoformat()
        for sc in scenarios:
            pnl_d, _, _ = simulate_single_day_net_pnl(
                d,
                max(10.0, eq_map[sc]),
                sc,
                scale_up_threshold=scale_up_thr,
                riskless_only=True,
                strict_pure_riskless=strict_pure_riskless,
                live_config_gates=live_config_gates,
                live_funnel_metrics=live_funnel_metrics,
            )
            eq_map[sc] = round(eq_map[sc] + pnl_d, 2)
            short_k = sc.split("_")[0].lower()
            for m in targets:
                mk = f"usd_{m}"
                if f"{short_k}_day" not in eta_map[mk] and eq_map[sc] >= float(m):
                    eta_map[mk][f"{short_k}_day"] = d
                    eta_map[mk][f"{short_k}_date_utc"] = dt_str
    return eta_map


_RETIRED_DIRECTIONAL_MARKERS = ("SLEEVE_1", "SOC2", "LATTICE", "DIRECTIONAL", "OFI", "MEAN_REV")
_QUARANTINED_RUNRATE_MARKERS = _RETIRED_DIRECTIONAL_MARKERS + (
    "V8_FLASH",
    "V8FLOVR",
    "QUARANTINED",
    "MANUAL_WRITEOFF",
    "UMA_DISPUTE",
)
_DISPUTED_KMIA_MARKET_IDS = frozenset({"6707502", "6707503"})


def _parse_record_ts(rec: Dict[str, Any]) -> float:
    for key in (
        "settled_at_utc",
        "closed_at",
        "closed_ts",
        "close_ts",
        "exit_ts",
        "resolution_seen_at_ts",
        "timestamp",
        "updated_at",
        "entry_ts",
        "entry_time_utc",
    ):
        val = rec.get(key)
        if val is None or val == "":
            continue
        if isinstance(val, (int, float)):
            fval = float(val)
            if fval > 0.0:
                return fval
            continue
        if isinstance(val, str):
            sval = val.strip()
            try:
                fval = float(sval)
                if fval > 0.0:
                    return fval
            except ValueError:
                pass
            try:
                dt = datetime.fromisoformat(sval.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.timestamp()
            except ValueError:
                continue
    return 0.0


def classify_attribution_bucket(sleeve_id: str) -> str:
    """Classifies a non-quarantined live sleeve into `R0`, `R1`, or `REWARDS`."""
    s = str(sleeve_id or "").strip().upper()
    if any(k in s for k in ("LP_2A", "LP_2B", "MKR_REWARD", "LP_REWARD", "FAM_L")):
        return "REWARDS"
    if s.startswith("BARBELL_R0_") or s.startswith("R0_"):
        return "R0"
    if s.startswith(("BARBELL_", "DIR_")) or any(
        k in s for k in ("S2_", "B2_", "SP2_", "U1_", "EXP316", "GUARDED_R1", "DELTA_NEUTRAL")
    ):
        return "R1"
    return "R0"


def merge_live_riskless_funnel(live_st: Dict[str, Any]) -> Dict[str, Any]:
    """
    Merges `live_riskless_funnel` (WS watch/snipe metrics) with `ft_live_funnel` /
    `_ft_live_funnel` / `full_throttle_funnel` (maker_posted/filled & taker_evaluated/executed)
    so a truthy `live_riskless_funnel` never masks `ft_live_funnel` counters with zeros.
    """
    merged: Dict[str, Any] = {}
    counter_keys = (
        "maker_posted",
        "maker_spawned",
        "maker_filled",
        "taker_evaluated",
        "taker_executed",
        "ws_watch_tokens",
        "ws_snipe_emitted",
        "candidates_received",
        "resting_maker_slots",
    )
    for fk in ("full_throttle_funnel", "_ft_live_funnel", "ft_live_funnel", "live_riskless_funnel"):
        sub = live_st.get(fk)
        if not isinstance(sub, dict):
            continue
        for k, v in sub.items():
            if k in counter_keys:
                try:
                    merged[k] = max(int(merged.get(k) or 0), int(v or 0))
                except Exception:
                    merged.setdefault(k, v)
            elif k not in merged or not merged[k]:
                merged[k] = v
    return merged


def _sum_lp_rewards_in_window(
    lp_rewards_ledger: Optional[Dict[str, Any]],
    ref_ts: float,
    days_span: float,
) -> Tuple[float, int]:
    """Sums verified official Polymarket LP rewards (`lp_rewards_ledger.json`) inside `[ref_date - days_span + 1, ref_date]`."""
    if not isinstance(lp_rewards_ledger, dict):
        return 0.0, 0
    daily_map = lp_rewards_ledger.get("daily_usd")
    if not isinstance(daily_map, dict) or not daily_map:
        return 0.0, 0
    ref_dt = datetime.fromtimestamp(ref_ts, tz=timezone.utc).date()
    n_days = max(1, int(round(days_span)))
    cutoff_dt = ref_dt - timedelta(days=n_days - 1)
    tot = 0.0
    obs = 0
    for d_str, val in daily_map.items():
        try:
            d_obj = datetime.strptime(str(d_str).strip()[:10], "%Y-%m-%d").date()
            if cutoff_dt <= d_obj <= ref_dt:
                tot += float(val or 0.0)
                obs += 1
        except Exception:
            continue
    return round(tot, 4), obs


def compute_empirical_realized_runrate(
    live_st: Dict[str, Any],
    anchor_nav_usd: float,
    *,
    now_ts: Optional[float] = None,
    lp_rewards_ledger: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Computes empirical realized pure-riskless live cash run-rates over trailing 24h / 72h / 7d windows
    from `live_harvester_state.json`, strictly excluding retired directional/lattice strategies and
    non-executed zero-fill records (VM cost removed per R3).
    Includes explicit `R0 / R1 / Rewards (Gross - LP_2A Scratches = Net)` attribution per window.
    """
    ref_ts = float(now_ts) if now_ts is not None else datetime.now(timezone.utc).timestamp()
    nav0 = max(1.0, float(anchor_nav_usd or 1.0))
    closed = [c for c in (live_st.get("closed_positions") or []) if isinstance(c, dict)]

    windows_sec = (("window_24h", 86400.0), ("window_72h", 259200.0), ("window_7d", 604800.0))
    stats: Dict[str, Dict[str, Any]] = {
        k: {
            "closed_records": 0,
            "filled_wins": 0,
            "filled_losses": 0,
            "realized_pnl_usd": 0.0,
            "filled_notional_usd": 0.0,
            "fees_paid_usd": 0.0,
            "days_span": secs / 86400.0,
            "r0_pnl_usd": 0.0,
            "r0_trades": 0,
            "r1_pnl_usd": 0.0,
            "r1_trades": 0,
            "rewards_scratch_pnl_usd": 0.0,
            "rewards_trades": 0,
        }
        for k, secs in windows_sec
    }

    excluded_non_recurring = 0
    legging_unwind_records = 0
    for rec in closed:
        status_u = str(rec.get("status") or "").strip().upper()
        if status_u in {"NOT_EXECUTED", "ZERO_FILL_IGNORED", "CANCELLED"}:
            continue
        sh_raw = rec.get("shares") if rec.get("shares") is not None else (rec.get("entry_shares") if rec.get("entry_shares") is not None else rec.get("filled_shares"))
        if sh_raw is not None and float(sh_raw or 0.0) <= 0.0:
            excluded_non_recurring += 1
            continue
        if (
            bool(rec.get("is_legged_out_residual"))
            or str(rec.get("box_type") or "").upper() == "MULTI_LEG_RESIDUAL"
            or "_LEG_RESID" in str(rec.get("trade_id") or "")
        ):
            legging_unwind_records += 1
            continue
        sid = str(rec.get("strategy_id") or rec.get("sleeve") or rec.get("alpha_id") or rec.get("reason") or "")
        sid_u = sid.upper()
        if sid_u in QUARANTINED_SLEEVES or any(m in sid_u for m in _QUARANTINED_RUNRATE_MARKERS):
            excluded_non_recurring += 1
            continue
        mid = str(rec.get("market_id") or rec.get("condition_id") or "").strip()
        rec_blob_u = " ".join(
            str(rec.get(k) or "") for k in ("question", "title", "slug", "reason", "umaResolutionStatus")
        ).upper()
        if (
            mid in _DISPUTED_KMIA_MARKET_IDS
            or bool(rec.get("uma_disputed"))
            or bool(rec.get("is_disputed_kmia"))
            or ("DISPUT" in rec_blob_u and "KMIA" in rec_blob_u)
            or ("KMIA" in rec_blob_u and ("NOV 7" in rec_blob_u or "6707502" in rec_blob_u or "6707503" in rec_blob_u))
        ):
            excluded_non_recurring += 1
            continue
        ts_val = _parse_record_ts(rec)
        if ts_val <= 0.0:
            continue
        age_s = ref_ts - ts_val
        if age_s < -300.0:
            continue
        pnl = float(rec.get("net_pnl_usd") or rec.get("realized_pnl_usd") or rec.get("pnl_usd") or 0.0)
        notional = float(rec.get("notional_usd") or rec.get("cost_usd") or 0.0)
        fee = float(rec.get("fee_usd") or rec.get("fees_paid_usd") or rec.get("realized_exit_fee") or 0.0)
        bucket = classify_attribution_bucket(sid_u or str(rec.get("box_type") or ""))
        for k, secs in windows_sec:
            if age_s <= secs:
                b = stats[k]
                b["closed_records"] += 1
                b["realized_pnl_usd"] += pnl
                b["filled_notional_usd"] += notional
                b["fees_paid_usd"] += fee
                if bucket == "REWARDS":
                    b["rewards_scratch_pnl_usd"] += pnl
                    b["rewards_trades"] += 1
                elif bucket == "R1":
                    b["r1_pnl_usd"] += pnl
                    b["r1_trades"] += 1
                else:
                    b["r0_pnl_usd"] += pnl
                    b["r0_trades"] += 1
                if pnl > 1e-6:
                    b["filled_wins"] += 1
                elif pnl < -1e-6:
                    b["filled_losses"] += 1

    out_windows: Dict[str, Dict[str, Any]] = {}
    for k, _ in windows_sec:
        b = stats[k]
        span_d = b["days_span"]
        pnl_u = round(b["realized_pnl_usd"], 4)
        avg_d = round(pnl_u / span_d, 4)
        net_vm_d = avg_d
        bps_hr = round((avg_d / nav0) * 10000.0 / 24.0, 2)
        rew_gross, rew_days_obs = _sum_lp_rewards_in_window(lp_rewards_ledger, ref_ts, span_d)
        rew_denom = float(max(1, rew_days_obs)) if rew_days_obs > 0 else span_d
        r0_tot = round(b["r0_pnl_usd"], 4)
        r1_tot = round(b["r1_pnl_usd"], 4)
        rew_scr_tot = round(b["rewards_scratch_pnl_usd"], 4)
        rew_net_tot = round(rew_gross + rew_scr_tot, 4)
        r0_avg_d = round(r0_tot / span_d, 4)
        r1_avg_d = round(r1_tot / span_d, 4)
        rew_gross_avg_d = round(rew_gross / rew_denom, 4) if rew_days_obs > 0 else 0.0
        rew_scr_avg_d = round(rew_scr_tot / span_d, 4)
        rew_net_avg_d = round(rew_gross_avg_d + rew_scr_avg_d, 4)
        comb_before_vm_d = round(r0_avg_d + r1_avg_d + rew_net_avg_d, 4)
        comb_after_vm_d = comb_before_vm_d
        out_windows[k] = {
            "closed_records": b["closed_records"],
            "filled_wins": b["filled_wins"],
            "filled_losses": b["filled_losses"],
            "realized_pnl_usd": pnl_u,
            "filled_notional_usd": round(b["filled_notional_usd"], 2),
            "avg_daily_trades": round(b["closed_records"] / span_d, 2),
            "avg_daily_notional_usd": round(b["filled_notional_usd"] / span_d, 2),
            "fees_paid_usd": round(b["fees_paid_usd"], 4),
            "avg_daily_pnl_usd": avg_d,
            "implied_bps_per_hr": bps_hr,
            "net_after_vm_daily_usd": net_vm_d,
            "clears_vm_hurdle": bool(avg_d >= 0.0),
            "bucket_breakdown": {
                "r0_realized_pnl_usd": r0_tot,
                "r0_avg_daily_usd": r0_avg_d,
                "r0_trades": int(b["r0_trades"]),
                "r1_realized_pnl_usd": r1_tot,
                "r1_avg_daily_usd": r1_avg_d,
                "r1_trades": int(b["r1_trades"]),
                "rewards_gross_usd": rew_gross,
                "rewards_gross_avg_daily_usd": rew_gross_avg_d,
                "rewards_days_observed": int(rew_days_obs),
                "rewards_scratch_pnl_usd": rew_scr_tot,
                "rewards_scratch_avg_daily_usd": rew_scr_avg_d,
                "rewards_trades": int(b["rewards_trades"]),
                "rewards_net_usd": rew_net_tot,
                "rewards_net_avg_daily_usd": rew_net_avg_d,
                "combined_daily_before_vm_usd": comb_before_vm_d,
                "combined_net_after_vm_daily_usd": comb_after_vm_d,
            },
        }

    w7d_avg = out_windows["window_7d"]["avg_daily_pnl_usd"]
    status_quo_horizons = {}
    for hd in (1, 7, 14, 30):
        gross = round(w7d_avg * hd, 2)
        vm_c = 0.0
        status_quo_horizons[f"day_{hd}"] = {
            "gross_equity_usd": round(nav0 + gross, 2),
            "gross_profit_usd": gross,
            "vm_cost_cum_usd": vm_c,
            "net_after_vm_usd": gross,
        }

    return {
        **out_windows,
        "excluded_non_recurring_records": excluded_non_recurring,
        "legging_unwind_records_segregated": legging_unwind_records,
        "trailing_7d_status_quo_daily_usd": w7d_avg,
        "vm_hurdle_daily_usd": 0.0,
        "status_quo_linear_30d_baseline": status_quo_horizons,
        "v62_target_vs_status_quo_note": (
            "Trailing 72h SCALE baseline realized +$2.48/d (+$4.64 on Nov 17); v10.3 (PCL-015/PCL-016) unlocks elastic D1 "
            "unwind-depth sizing, 1800s sticky SLL Maker hold, 35% C1/NR2 instant-merge clips, and <5s Alpha-124 coverage."
        ),
    }


def _load_full_throttle_telemetry() -> Dict[str, Any]:
    cov = _load_json(UNIVERSE_COVERAGE_FILE)
    ftd = _load_json(FULL_THROTTLE_DASHBOARD_FILE)
    univ = cov.get("universe_summary") if isinstance(cov, dict) else {}
    if not isinstance(univ, dict):
        univ = {}
    ft_d = ftd if isinstance(ftd, dict) else {}
    ft_univ = ft_d.get("section_1_universe_coverage") or ft_d.get("universe") or {}
    ft_pg = ft_d.get("section_1b_proposition_graph") or {}
    ft_opp = ft_d.get("section_2_opportunity_metrics") or ft_d.get("opportunity_engine") or {}
    ft_dorm = ft_d.get("section_2c_dormant_opportunity_store") or {}
    ft_mkr = ft_d.get("section_2d_hedged_maker_shadow_quoter") or ft_d.get("hedged_maker_shadow") or {}
    return {
        "total_events": int(univ.get("total_events") or ft_univ.get("total_observable_events") or ft_univ.get("total_events") or 0),
        "total_markets": int(univ.get("total_markets") or ft_univ.get("total_observable_markets") or ft_univ.get("total_markets") or 0),
        "active_orderbook_markets": int(
            univ.get("active_orderbook_markets")
            or ft_univ.get("orderbook_enabled_markets")
            or ft_univ.get("active_orderbook_markets")
            or 0
        ),
        "total_tokens": int(univ.get("total_tokens") or ft_univ.get("total_tradable_outcome_tokens") or ft_univ.get("total_tokens") or 0),
        "proposition_graph_edges": int(ft_pg.get("total_edges") or ft_opp.get("proposition_graph_edges") or 0),
        "rule_trap_blocks": int(ft_opp.get("rule_mismatch_rejections_prevented") or ft_opp.get("rule_trap_blocks") or 0),
        "dormant_near_arbs": int(ft_dorm.get("active_dormant_count") or ft_opp.get("dormant_watchlist_count") or 0),
        "family_l_shadow_pnl_usd": round(
            float(
                ft_mkr.get("net_post_adverse_shadow_pnl_ex_rebate_usd")
                or ft_mkr.get("realized_shadow_pnl_usd")
                or 0.0
            ),
            4,
        ),
    }


def compute_scale_tier_allocation_and_fanout(
    nav_usd: float,
    strat_cfg: Optional[Dict[str, Any]] = None,
    live_state: Optional[Dict[str, Any]] = None,
    lp_2a_candidates_doc: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Computes reconciled SCALE/SEED Fast-Gun reserve (`min($22.00, 0.085 * NAV)` in SCALE tier
    instead of legacy `28%` / `$73.90`), widened slot fan-out (`18-22` quotes), `LP_2A` active
    slots & candidate pool, and live quoting velocity diagnostics.
    """
    nav_f = max(0.0, float(nav_usd or 0.0))
    is_scale_tier = bool(nav_f >= 200.0)
    rb_cfg = (strat_cfg.get("riskless_boxes") or {}) if isinstance(strat_cfg, dict) else {}
    sz_cfg = (strat_cfg.get("sizing_tiers") or {}) if isinstance(strat_cfg, dict) else {}
    st = live_state if isinstance(live_state, dict) else {}
    rl_fn = (st.get("live_riskless_funnel") or {}) if isinstance(st.get("live_riskless_funnel"), dict) else {}

    cfg_fg_cap = float(
        rb_cfg.get("gatling_fast_gun_reserve_usd")
        if rb_cfg.get("gatling_fast_gun_reserve_usd") is not None
        else 22.0
    )
    scale_fg_cap = float(
        rb_cfg.get("gatling_scale_fast_gun_reserve_max_usd")
        if rb_cfg.get("gatling_scale_fast_gun_reserve_max_usd") is not None
        else cfg_fg_cap
    )
    paused_s2_floor = float(rb_cfg.get("paused_s2_reserve_floor_usd") or 2.0)

    explicit_fg = rl_fn.get("fast_gun_reserve_usd")
    if explicit_fg is None:
        explicit_fg = st.get("fast_gun_reserve_usd")

    if is_scale_tier:
        # Ignore legacy pre-v9 28% (`$73.90`) reserve even if `scale_tier_bond1_pool_pct=0.72` or stale state persists.
        if explicit_fg is not None and float(explicit_fg) <= 22.50:
            fg_res_usd = round(max(0.0, float(explicit_fg)), 2)
        else:
            raw_pool_pct = rb_cfg.get("scale_tier_bond1_pool_pct")
            if rb_cfg.get("gatling_scale_fast_gun_reserve_nav_pct") is not None:
                scale_fg_pct = max(0.0, float(rb_cfg.get("gatling_scale_fast_gun_reserve_nav_pct")))
            elif raw_pool_pct is not None and float(raw_pool_pct) >= 0.90:
                scale_fg_pct = max(0.0, 1.0 - float(raw_pool_pct))
            else:
                scale_fg_pct = 0.085
            fg_res_usd = round(min(22.0, cfg_fg_cap, scale_fg_cap, max(paused_s2_floor, nav_f * scale_fg_pct)), 2)
    else:
        if explicit_fg is not None:
            fg_res_usd = round(max(0.0, float(explicit_fg)), 2)
        else:
            mkr_base_frac = (
                float(rb_cfg.get("bond1_free_cash_pct_growth") or 0.88)
                if nav_f >= 100.0
                else float(rb_cfg.get("seed_zero_loss_focus_bond1_pool_pct") or rb_cfg.get("bond1_max_pool_fraction") or 0.80)
            )
            fg_res_usd = round(min(cfg_fg_cap, max(paused_s2_floor, nav_f * max(0.0, 1.0 - mkr_base_frac))), 2)

    maker_pool_cap_usd = round(max(0.0, nav_f - fg_res_usd), 2)
    maker_pool_pct = round(100.0 * maker_pool_cap_usd / max(0.01, nav_f), 2) if nav_f > 0 else 80.0

    sll_maker_max_slots = int(rl_fn.get("sll_maker_max_slots") or rb_cfg.get("sll_maker_max_concurrent_slots") or (22 if is_scale_tier else 14))
    mkr_lock1_max_slots = int(rl_fn.get("mkr_lock1_max_slots") or rb_cfg.get("mkr_lock1_max_concurrent_slots") or (12 if is_scale_tier else 3))
    lp_2a_max_slots = int(rl_fn.get("lp_2a_max_slots") or rb_cfg.get("v8_lp_2a_max_concurrent_slots") or 2)
    max_total_slots = int(sz_cfg.get("max_total_slots") or (26 if is_scale_tier else 18))
    target_quoting_fanout_slots = (
        int(rl_fn.get("target_quoting_fanout_slots") or min(max_total_slots, max(18, sll_maker_max_slots)))
        if is_scale_tier
        else int(rl_fn.get("target_quoting_fanout_slots") or sll_maker_max_slots)
    )

    lp_2a_pos_slot_keys: set[str] = set()
    lp_2a_exit_oids: set[str] = set()
    for _tid_ap, _ap in (st.get("active_positions") or {}).items():
        if isinstance(_ap, dict):
            _sl_ap = " ".join(str(_ap.get(_fk) or "") for _fk in ("strategy_id", "sleeve", "box_type")).upper()
            if "LP_2A" in _sl_ap:
                _mid_ap = str(_ap.get("market_id") or "").strip()
                lp_2a_pos_slot_keys.add(f"mid:{_mid_ap}" if _mid_ap else f"pos:{_tid_ap}")
                for _oid_k in ("ask_yes_order_id", "ask_no_order_id", "exit_order_id", "unwind_order_id"):
                    _oid_v = str(_ap.get(_oid_k) or "").strip()
                    if _oid_v:
                        lp_2a_exit_oids.add(_oid_v)
    lp_2a_active_positions = len(lp_2a_pos_slot_keys)

    active_quoting_slots = 0
    lp_2a_resting_orders = 0
    lp_2a_extra_slot_keys: set[str] = set()
    quoting_notional_usd = 0.0
    weighted_bps_hr_num = 0.0
    for _ik_pi, _pi in (st.get("pending_entry_intents") or {}).items():
        if not isinstance(_pi, dict):
            continue
        if bool(_pi.get("live_maker_anchor_inflight")):
            active_quoting_slots += 1
            _nt = max(0.0, float(_pi.get("posted_notional_usd") or _pi.get("notional_usd") or 0.0))
            quoting_notional_usd += _nt
            _px = float(_pi.get("posted_limit_price") or _pi.get("limit_price") or _pi.get("price") or 0.99)
            _edge_bps = max(0.0, (1.0 - _px) * 10000.0) if 0.0 < _px < 1.0 else 0.0
            _tte_h = max(0.25, float(_pi.get("tte_hours") or _pi.get("expected_hold_hours") or 2.0))
            weighted_bps_hr_num += _nt * (_edge_bps / _tte_h)
            _sl_pi = " ".join(str(_pi.get(_fk) or "") for _fk in ("strategy_id", "sleeve", "box_type")).upper()
            if "LP_2A" in _sl_pi:
                lp_2a_resting_orders += 1
                _oid_pi = str(_pi.get("entry_order_id") or _pi.get("maker_order_id") or _pi.get("order_id") or "").strip()
                _mid_pi = str(_pi.get("market_id") or "").strip()
                if _oid_pi and _oid_pi in lp_2a_exit_oids:
                    continue
                _pi_key = f"mid:{_mid_pi}" if _mid_pi else f"oid:{_oid_pi or _ik_pi}"
                if _pi_key not in lp_2a_pos_slot_keys:
                    lp_2a_extra_slot_keys.add(_pi_key)

    lp_2a_active_slots = max(
        int(rl_fn.get("lp_2a_active_slots") or 0),
        len(lp_2a_pos_slot_keys | lp_2a_extra_slot_keys),
    )
    lp_doc = lp_2a_candidates_doc if isinstance(lp_2a_candidates_doc, dict) else {}
    lp_cands_list = lp_doc.get("candidates")
    lp_2a_candidates_count = (
        len(lp_cands_list)
        if isinstance(lp_cands_list, list)
        else int(lp_doc.get("candidate_count") or lp_doc.get("candidates_count") or 0)
    )

    live_quoting_bps_per_hr = round(weighted_bps_hr_num / quoting_notional_usd, 2) if quoting_notional_usd > 0 else 0.0
    portfolio_quoting_bps_per_hr = (
        round(live_quoting_bps_per_hr * (quoting_notional_usd / max(1.0, nav_f)), 2)
        if nav_f > 0
        else 0.0
    )

    return {
        "tier": "SCALE" if is_scale_tier else ("GROWTH" if nav_f >= 100.0 else "SEED"),
        "fast_gun_reserve_usd": fg_res_usd,
        "maker_pool_cap_usd": maker_pool_cap_usd,
        "maker_pool_pct": maker_pool_pct,
        "sll_maker_max_slots": sll_maker_max_slots,
        "mkr_lock1_max_slots": mkr_lock1_max_slots,
        "lp_2a_max_slots": lp_2a_max_slots,
        "max_total_slots": max_total_slots,
        "target_quoting_fanout_slots": target_quoting_fanout_slots,
        "active_quoting_slots": active_quoting_slots,
        "quoting_notional_usd": round(quoting_notional_usd, 2),
        "lp_2a_active_positions": lp_2a_active_positions,
        "lp_2a_resting_orders": lp_2a_resting_orders,
        "lp_2a_active_slots": lp_2a_active_slots,
        "lp_2a_candidates_count": lp_2a_candidates_count,
        "live_quoting_bps_per_hr": live_quoting_bps_per_hr,
        "portfolio_quoting_bps_per_hr": portfolio_quoting_bps_per_hr,
    }


def build_live_projections(
    days: int = 90,
    fallback_equity: float = 75.84,
    riskless_only: Optional[bool] = None,
    strict_pure_riskless: Optional[bool] = None,
    live_state_override: Optional[Dict[str, Any]] = None,
    strat_cfg_override: Optional[Dict[str, Any]] = None,
    lp_2a_candidates_override: Optional[Dict[str, Any]] = None,
    lp_rewards_ledger_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    live_st = live_state_override if isinstance(live_state_override, dict) else _load_json(LIVE_STATE_FILE)
    a124_st = _load_alpha124_state()
    exp316_st = _load_json(EXP316_STATE_FILE)
    sol_st = _load_json(SOL_SHADOW_FILE)
    xrp_st = _load_json(XRP_SHADOW_FILE)
    p3a_st = _load_phase3a_summary(PHASE34_TRACKER_FILE)
    risk_cfg = _load_json(RISK_CONFIG_FILE)
    strat_cfg = strat_cfg_override if isinstance(strat_cfg_override, dict) else _load_json(STRATEGY_RISK_CONFIG_FILE)
    lp_2a_doc = (
        lp_2a_candidates_override
        if isinstance(lp_2a_candidates_override, dict)
        else _load_json(LIVE_STATE_FILE.parent / "v8_lp_cover_floor_candidates.json")
    )
    lp_rew_doc = (
        lp_rewards_ledger_override
        if isinstance(lp_rewards_ledger_override, dict)
        else _load_json(LIVE_STATE_FILE.parent / "lp_rewards_ledger.json")
    )
    ft_tel = _load_full_throttle_telemetry()
    is_pure_riskless = _is_riskless_only_mode_configured(strat_cfg) if riskless_only is None else bool(riskless_only)
    is_strict_math_only = (
        is_pure_riskless
        and (_is_strict_pure_riskless_configured(strat_cfg) if strict_pure_riskless is None else bool(strict_pure_riskless))
    )

    eq_stats = compute_live_equity_and_rates(live_st, fallback_equity=fallback_equity)
    live_equity = eq_stats["live_equity"]
    locked_floor_equity = eq_stats["locked_floor_equity"]
    liquid_working_cash = eq_stats["liquid_working_cash_usd"]
    frozen_single_leg_cost = eq_stats["frozen_single_leg_cost_usd"]
    hwm_equity = eq_stats["hwm_equity"]
    scale_up_thr = float(risk_cfg.get("scale_up_equity_threshold") or 110.0)

    # D-009 Invariant: Never anchor pure-riskless compounding or milestone ETAs off persisted book equity
    # ($97.89-$99.21) while disputed KMIA ($50.51) is hair-cut in `locked_floor_equity` ($47.38-$48.70).
    compounding_anchor_usd = min(live_equity, locked_floor_equity) if is_pure_riskless else live_equity
    raw_mtm_nav = live_st.get("reconciled_nav_usd")
    mark_to_bid_nav_usd = (
        float(raw_mtm_nav)
        if (raw_mtm_nav is not None and float(raw_mtm_nav) > 0.0 and locked_floor_equity >= live_equity - 0.01)
        else (
            float(raw_mtm_nav)
            if (raw_mtm_nav is not None and float(raw_mtm_nav) < live_equity - 0.01)
            else locked_floor_equity
        )
    )

    closed_econ_n = eq_stats["economic_trades_count"]
    live_wins = eq_stats["economic_wins"]
    live_wr_pct = eq_stats["economic_win_rate_pct"]

    a124_started = _parse_iso(a124_st.get("started_at"))
    shadow_days_elapsed = (
        round(max(0.0, (now_utc - a124_started).total_seconds() / 86400.0), 2)
        if a124_started
        else 1.0
    )

    by_sleeve = a124_st.get("by_sleeve") or {}
    exp316_t1k = (exp316_st.get("tiers") or {}).get("T1000") or {}

    rb_cfg_top = (strat_cfg.get("riskless_boxes") or {}) if isinstance(strat_cfg, dict) else {}
    paused_riskless_set = {
        str(x).upper()
        for x in (rb_cfg_top.get("paused_riskless_sleeves") or [])
        if x
    }
    wprune1_live_enabled = bool(rb_cfg_top.get("enable_wprune1_weather_maker_live", True))
    s2_twap_live_enabled = bool(rb_cfg_top.get("enable_s2_twap_lock_live", False))
    reward_carry_live_enabled = bool(rb_cfg_top.get("enable_reward_locked_carry_live_bridge", False))
    pre_split_gun_live_enabled = bool(rb_cfg_top.get("enable_pre_split_overround_gun", False))
    cross_venue_live_enabled = bool(rb_cfg_top.get("enable_cross_venue_live", False))
    v8_flash_live_enabled = bool(rb_cfg_top.get("enable_v8_ws_flash_split_overround", False))
    strict_fw_enabled = bool(rb_cfg_top.get("strict_pure_riskless_mode", False))

    empirical_rr = compute_empirical_realized_runrate(
        live_st,
        compounding_anchor_usd,
        now_ts=now_utc.timestamp(),
        lp_rewards_ledger=lp_rew_doc,
    )
    _w7d_emp = empirical_rr.get("window_7d") or {}
    _w7d_closed_n = int(_w7d_emp.get("closed_records") or 0)
    _rl_f = merge_live_riskless_funnel(live_st)
    _m_posted_emp = int(_rl_f.get("maker_posted") or _rl_f.get("maker_spawned") or 0)
    _m_filled_emp = int(_rl_f.get("maker_filled") or 0)
    _t_eval_emp = int(_rl_f.get("taker_evaluated") or 0)
    _t_exec_emp = int(_rl_f.get("taker_executed") or 0)
    _ws_watch_emp = int(_rl_f.get("ws_watch_tokens") or 0)
    _ws_snipe_emp = int(_rl_f.get("ws_snipe_emitted") or 0)

    _deployed_cash_usd = 0.0
    for _ap_v in (live_st.get("active_positions") or {}).values():
        if not isinstance(_ap_v, dict):
            continue
        _ap_mid = str(_ap_v.get("market_id") or "").strip()
        if _ap_mid in _DISPUTED_KMIA_MARKET_IDS or str(_ap_v.get("umaResolutionStatus") or "").strip().lower() == "disputed":
            continue
        _deployed_cash_usd += max(0.0, float(_ap_v.get("remaining_cost_basis") or _ap_v.get("notional_usd") or 0.0))
    for _pi_v in (live_st.get("pending_entry_intents") or {}).values():
        if not isinstance(_pi_v, dict):
            continue
        if bool(_pi_v.get("live_maker_anchor_inflight")):
            _deployed_cash_usd += max(0.0, float(_pi_v.get("posted_notional_usd") or _pi_v.get("notional_usd") or 0.0))
    _obs_deployed_ratio = round(min(1.0, _deployed_cash_usd / max(1.0, compounding_anchor_usd)), 4)

    _has_emp_evidence = bool(
        _w7d_closed_n >= 3
        or (_m_posted_emp + _t_eval_emp) >= 10
        or _ws_watch_emp >= 20
    )
    scale_alloc = compute_scale_tier_allocation_and_fanout(
        compounding_anchor_usd,
        strat_cfg=strat_cfg,
        live_state=live_st,
        lp_2a_candidates_doc=lp_2a_doc,
    )
    _maker_fill_rate_pct = round(100.0 * _m_filled_emp / _m_posted_emp, 2) if _m_posted_emp > 0 else None
    _taker_fill_rate_pct = round(100.0 * _t_exec_emp / _t_eval_emp, 2) if _t_eval_emp > 0 else None
    live_config_gates: Dict[str, Any] = {
        "reward_carry_live_enabled": bool(reward_carry_live_enabled and ("MKR_REWARD_LOCKED_CARRY" not in paused_riskless_set)),
        "pre_split_gun_live_enabled": bool(pre_split_gun_live_enabled and ("PRE_SPLIT_OVERROUND_GUN" not in paused_riskless_set)),
        "cross_venue_live_enabled": bool(cross_venue_live_enabled),
        "nr3_atomic_live_enabled": bool(not is_strict_math_only),
        "lp_2a_live_enabled": bool(
            rb_cfg_top.get("enable_v8_lp_2a_cover_floor_complete_set", False)
            and ("LP_2A_COVER_FLOOR_COMPLETE_SET" not in paused_riskless_set)
        ),
        "fast_gun_reserve_cap_usd": float(scale_alloc["fast_gun_reserve_usd"]),
        "s2_twap_live_enabled": bool(
            s2_twap_live_enabled
            and ("S2_EXACT_TWAP_LOCK" not in paused_riskless_set)
            and ("S2_RTDS_EXACT_TWAP_INTEGRATOR" not in paused_riskless_set)
        ),
        "guarded_r1_live_enabled": bool(rb_cfg_top.get("enable_guarded_r1_canaries_live", False)),
        "r1_max_nav_pct": float(rb_cfg_top.get("r1_max_nav_pct", 0.03) or 0.03),
        "b2_canary_clip_cap_usd": float(rb_cfg_top.get("b2_canary_clip_cap_usd", 7.50) or 7.50),
        "sp2_canary_clip_cap_usd": float(rb_cfg_top.get("sp2_canary_clip_cap_usd", 7.50) or 7.50),
        "r1_max_open_risk_usd": float(rb_cfg_top.get("r1_max_open_risk_usd", 30.0) or 30.0),
        "sll_liquid_zero_ask_max_tte_sec": float(rb_cfg_top.get("sll_liquid_zero_ask_max_tte_sec", 43200.0) or 43200.0),
        "c1_passive_maker_first_enabled": bool(rb_cfg_top.get("enable_c1_passive_maker_first", False)),
        "xm_passive_maker_canary_enabled": bool(rb_cfg_top.get("enable_xm_passive_maker_canary", False)),
        "deterministic_zero_fee_box_max_lockup_hours": float(
            rb_cfg_top.get("deterministic_zero_fee_box_max_lockup_hours", 168.0) or 168.0
        ),
    }
    _w72_emp = empirical_rr.get("window_72h") or {}
    _w72_turn_ratio = round(
        float(_w72_emp.get("avg_daily_notional_usd") or 0.0) / max(1.0, float(compounding_anchor_usd)), 4
    )
    live_funnel_metrics: Dict[str, Any] = {
        "has_empirical_evidence": _has_emp_evidence,
        "observed_deployed_ratio": _obs_deployed_ratio,
        "w72h_daily_turnover_ratio": _w72_turn_ratio,
        "maker_posted": _m_posted_emp,
        "maker_filled": _m_filled_emp,
        "taker_evaluated": _t_eval_emp,
        "taker_executed": _t_exec_emp,
        "ws_watch_tokens": _ws_watch_emp,
        "ws_snipe_emitted": _ws_snipe_emp,
        "w7d_avg_daily_pnl_usd": float(_w7d_emp.get("avg_daily_pnl_usd") or 0.0),
        "w72h_avg_daily_pnl_usd": float(_w72_emp.get("avg_daily_pnl_usd") or 0.0),
        "anchor_nav_usd": float(compounding_anchor_usd),
    }

    active_specs = list(GRADUATION_SPECS)
    existing_spec_names = {str(x.get("sleeve") or "").upper() for x in active_specs}
    _v8_bridge_specs = (
        (
            "enable_v8_lp_2a_cover_floor_complete_set",
            "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "Wave 1 (v8 Complete-Set Floor Live)",
            18.0,
            35.0,
        ),
        (
            "enable_v8_lp_2b_post_clinch_tail_lock",
            "LP_2B_POST_CLINCH_TAIL_LOCK",
            "Wave 1 (v8 Post-Clinch Tail Live)",
            18.0,
            35.0,
        ),
        (
            "enable_live_synth_split_router",
            "SYNTH_SPLIT_ROUTER",
            "Wave 1 (v8 Gasless Synth-Split Router)",
            20.0,
            40.0,
        ),
    )
    for toggle_k, v8_sl, v8_wave, v8_tkt, v8_cap in _v8_bridge_specs:
        if (
            bool(rb_cfg_top.get(toggle_k, False))
            and v8_sl not in existing_spec_names
            and v8_sl not in paused_riskless_set
            and v8_sl in by_sleeve
        ):
            active_specs.append(
                {
                    "sleeve": v8_sl,
                    "wave": v8_wave,
                    "target_day": 1,
                    "min_days": 0.25,
                    "min_settled": 8,
                    "min_wr_pct": 100.0,
                    "source": "alpha124",
                    "stage1_ticket_usd": v8_tkt,
                    "l1_daily_pnl_cap_usd": v8_cap,
                }
            )

    grad_tracker: List[Dict[str, Any]] = []
    for sp in active_specs:
        sl = sp["sleeve"]
        sl_u = sl.upper()
        if is_strict_math_only and sl not in STRICT_PURE_RISKLESS_LIVE_SLEEVES:
            continue
        if sl in QUARANTINED_SLEEVES or sl_u in paused_riskless_set:
            continue
        if is_pure_riskless and sl in DIRECTIONAL_ONLY_SLEEVES:
            continue
        if not wprune1_live_enabled and sl_u.startswith("W_PRUNE1"):
            continue
        if not s2_twap_live_enabled and sl_u.startswith("S2_"):
            continue
        if not reward_carry_live_enabled and sl_u == "MKR_REWARD_LOCKED_CARRY":
            continue
        if not v8_flash_live_enabled and ("V8_FLASH" in sl_u or "V8FLOVR" in sl_u):
            continue
        src = sp["source"]
        losses_n = 0
        if src == "sol_shadow":
            closed_n = int(sol_st.get("total_trades_settled") or 0)
            wins_n = int(sol_st.get("winning_trades") or 0)
            losses_n = max(0, closed_n - wins_n)
            open_n = int(sol_st.get("active_open_positions_count") or 0)
            pnl_ref = float(sol_st.get("realized_pnl") or 0.0)
        elif src == "phase3a_shadow":
            closed_n = int(p3a_st.get("closed") or 0)
            wins_n = int(p3a_st.get("wins") or 0)
            losses_n = max(0, closed_n - wins_n)
            open_n = 0
            pnl_ref = float(p3a_st.get("pnl_usd") or 0.0)
        elif src == "exp316":
            closed_n = int(exp316_t1k.get("trades") or 0)
            wins_n = int(exp316_t1k.get("wins") or 0)
            losses_n = max(0, closed_n - wins_n)
            open_n = int(exp316_st.get("active_positions") or 0)
            pnl_ref = float(exp316_t1k.get("net_pnl_usd") or 0.0)
        else:
            sl_data = by_sleeve.get(sl) or {}
            closed_n = int(sl_data.get("closed") or 0)
            wins_n = int(sl_data.get("wins") or 0)
            losses_n = int(sl_data.get("losses") or max(0, closed_n - wins_n))
            open_n = int(sl_data.get("open") or 0)
            pnl_ref = float(sl_data.get("realized_pnl_t1000_usd") or 0.0)

        if sp["min_wr_pct"] >= 100.0 and losses_n > 0 and strict_fw_enabled:
            continue

        wr_pct = round(100.0 * wins_n / closed_n, 2) if closed_n > 0 else 0.0
        wr_lcb90_pct = _wilson_lcb_pct(wins_n, closed_n)
        sample_pct = round(min(100.0, 100.0 * closed_n / sp["min_settled"]), 1)
        time_pct = round(min(100.0, 100.0 * shadow_days_elapsed / sp["min_days"]), 1)
        ready = (
            closed_n >= sp["min_settled"]
            and shadow_days_elapsed >= sp["min_days"]
            and wr_pct >= sp["min_wr_pct"]
            and wr_lcb90_pct >= max(0.0, sp["min_wr_pct"] - 20.0)
            and pnl_ref > 0.0
            and not (sp["min_wr_pct"] >= 100.0 and losses_n > 0)
        )
        grad_tracker.append(
            {
                "sleeve": sl,
                "wave": sp["wave"],
                "source": src,
                "open_now": open_n,
                "settled_now": closed_n,
                "losses_now": losses_n,
                "target_settled": sp["min_settled"],
                "sample_progress_pct": sample_pct,
                "days_elapsed": shadow_days_elapsed,
                "min_days": sp["min_days"],
                "time_progress_pct": time_pct,
                "win_rate_pct": wr_pct,
                "wilson_lcb90_wr_pct": wr_lcb90_pct,
                "target_wr_pct": sp["min_wr_pct"],
                "realized_pnl_t1000_usd": round(pnl_ref, 2),
                "disqualified_by_loss": bool(sp["min_wr_pct"] >= 100.0 and losses_n > 0),
                "ready_for_stage1_micro_live": ready,
            }
        )

    scenarios = ["P25_CONSERVATIVE", "P50_BASE_FINLAND", "P75_LONDON_UPSIDE"]
    eq_track = {sc: compounding_anchor_usd for sc in scenarios}
    cum_trades_track = {sc: 0.0 for sc in scenarios}
    cum_notional_p50 = 0.0
    start_date = now_utc.date()

    sim_horizon = max(days, 540)
    milestone_targets = (100, 150, 250, 253, 500, 1000, 2500, 5000, 10000)
    milestone_eta: Dict[str, Dict[str, Any]] = {f"usd_{m}": {} for m in milestone_targets}
    dt0_anchor_str = start_date.isoformat()
    for m in milestone_targets:
        if float(compounding_anchor_usd) >= float(m) - 1e-6:
            mk = f"usd_{m}"
            for short_k in ("p25", "p50", "p75"):
                milestone_eta[mk][f"{short_k}_day"] = 0
                milestone_eta[mk][f"{short_k}_date_utc"] = dt0_anchor_str
    all_rows: List[Dict[str, Any]] = []
    for d in range(1, sim_horizon + 1):
        dt_str = (start_date + timedelta(days=d - 1)).isoformat()
        row: Dict[str, Any] = {"day": d, "date_utc": dt_str}
        milestone_lbl = ""
        base_breakdown: Dict[str, float] = {}
        base_trade_mix: Dict[str, Any] = {}
        for sc in scenarios:
            eq_prev = eq_track[sc]
            deployable_eq_prev = max(10.0, eq_prev)
            pnl_d, bdown, m_lbl = simulate_single_day_net_pnl(
                d,
                deployable_eq_prev,
                sc,
                scale_up_threshold=scale_up_thr,
                shadow_by_sleeve=by_sleeve,
                sol_shadow=sol_st,
                phase3a_shadow=p3a_st,
                exp316_t1k=exp316_t1k,
                riskless_only=is_pure_riskless,
                strict_pure_riskless=is_strict_math_only,
                live_config_gates=live_config_gates,
                live_funnel_metrics=live_funnel_metrics,
            )
            act_d = estimate_single_day_trade_activity(
                deployable_eq_prev,
                sc,
                bdown,
                is_strict_math_only=is_strict_math_only,
            )
            eq_end = round(eq_prev + pnl_d, 2)
            eq_track[sc] = eq_end
            cum_trades_track[sc] += float(act_d["daily_trades_est"])
            short_k = sc.split("_")[0].lower()  # p25 / p50 / p75
            row[f"{short_k}_daily_pnl_usd"] = pnl_d
            row[f"{short_k}_end_equity_usd"] = eq_end
            row[f"{short_k}_daily_trades"] = act_d["daily_trades_est"]
            row[f"{short_k}_cum_trades"] = int(round(cum_trades_track[sc]))
            for m in milestone_targets:
                mk = f"usd_{m}"
                if f"{short_k}_day" not in milestone_eta[mk] and eq_end >= float(m):
                    milestone_eta[mk][f"{short_k}_day"] = d
                    milestone_eta[mk][f"{short_k}_date_utc"] = dt_str
            if sc == "P50_BASE_FINLAND":
                milestone_lbl = m_lbl
                base_breakdown = bdown
                base_trade_mix = act_d
                cum_notional_p50 += float(act_d["daily_notional_usd"])
                row["p50_daily_notional_usd"] = act_d["daily_notional_usd"]
                row["p50_cum_notional_usd"] = round(cum_notional_p50, 2)
                row["p50_post_vm_daily_net_usd"] = round(pnl_d, 2)
                row["p50_v393_ticket_usd"] = 0.0 if is_pure_riskless else compute_v541_ticket_size(eq_prev)
        row["active_regime_and_milestone"] = milestone_lbl
        row["p50_sleeve_pnl_breakdown_usd"] = base_breakdown
        row["p50_trade_mix_breakdown"] = {
            "carry_and_clinch_trades": base_trade_mix.get("carry_and_clinch_trades", 0.0),
            "d1_dominance_boxes": base_trade_mix.get("d1_dominance_boxes", 0.0),
            "c1_negrisk_and_math_boxes": base_trade_mix.get("c1_negrisk_and_math_boxes", 0.0),
        }
        row["vm_cost_cum_usd"] = 0.0
        for pk in ("p25", "p50", "p75"):
            row[f"{pk}_net_after_vm_usd"] = round(row[f"{pk}_end_equity_usd"] - compounding_anchor_usd, 2)
        all_rows.append(row)

    daily_rows = all_rows[:days]
    has_disputed_haircut = bool(live_equity - locked_floor_equity > 0.05)
    rb_cfg_d = (strat_cfg.get("riskless_boxes") or {}) if isinstance(strat_cfg, dict) else {}
    s2_twap_active = bool(
        is_pure_riskless
        and not is_strict_math_only
        and bool(rb_cfg_d.get("enable_s2_twap_lock_live", False))
        and "S2_EXACT_TWAP_LOCK" not in paused_riskless_set
        and "S2_RTDS_EXACT_TWAP_INTEGRATOR" not in paused_riskless_set
    )
    uncalibrated_ceiling_horizons = _simulate_cash_horizon(
        compounding_anchor_usd,
        min(days, 90),
        scale_up_thr,
        strict_pure_riskless=is_strict_math_only,
        start_date=start_date,
        live_config_gates=None,
        live_funnel_metrics=None,
    )

    disputed_haircut_usd = round(max(0.0, live_equity - locked_floor_equity), 2) if has_disputed_haircut else 0.0
    _proj_bucket_p50: Dict[str, Dict[str, Any]] = {}
    for _hk in (1, 7, 30, 90):
        if _hk <= len(all_rows):
            _hr = all_rows[_hk - 1]
            _hb = _hr.get("p50_sleeve_pnl_breakdown_usd") or {}
            _r0_d = round(
                float(_hb.get("BOND1_and_BOND2_uma_resolution_carry") or 0.0)
                + float(_hb.get("D1_same_oracle_and_quiet_boxes") or 0.0)
                + float(_hb.get("V3_zero_loss_math_and_c1_merge_boxes") or 0.0),
                2,
            )
            _r1_d = round(float(_hb.get("S2_rtds_twap_and_clinch_locks") or 0.0), 2)
            _rew_d = round(float(_hb.get("dynamic_tier_unlock_sleeves") or 0.0), 2)
            _tot_d = round(float(_hr.get("p50_daily_pnl_usd") or (_r0_d + _r1_d + _rew_d)), 2)
            _proj_bucket_p50[f"day_{_hk}"] = {
                "date_utc": _hr.get("date_utc"),
                "p50_end_equity_usd": _hr.get("p50_end_equity_usd"),
                "r0_daily_usd": _r0_d,
                "r1_daily_usd": _r1_d,
                "rewards_and_unlock_daily_usd": _rew_d,
                "total_projected_daily_usd": _tot_d,
                "vm_cost_daily_usd": 0.0,
                "total_net_after_vm_daily_usd": _tot_d,
            }
    _w72_bk = (empirical_rr.get("window_72h") or {}).get("bucket_breakdown") or {}
    _emp_r0_72h_d = float(_w72_bk.get("r0_avg_daily_usd") or 0.0)
    _emp_r1_72h_d = float(_w72_bk.get("r1_avg_daily_usd") or 0.0)
    _r1_clip_now = min(
        0.5 * (float(live_config_gates["b2_canary_clip_cap_usd"]) + float(live_config_gates["sp2_canary_clip_cap_usd"])),
        max(5.0, float(compounding_anchor_usd) * float(live_config_gates["r1_max_nav_pct"])),
    )
    _r1_clip_mult = round(max(1.0, _r1_clip_now / max(5.0, min(7.5, float(compounding_anchor_usd) * 0.03))), 3)
    _r0_tte_mult = 1.25 if float(live_config_gates["sll_liquid_zero_ask_max_tte_sec"]) >= 43200.0 else 1.0
    r0_r1_rewards_attribution = {
        "empirical_windows": {
            wk: (empirical_rr.get(wk) or {}).get("bucket_breakdown") or {}
            for wk in ("window_24h", "window_72h", "window_7d")
        },
        "active_fleet_empirical_baseline": {
            "note": "Active live engines only (R0 + Guarded R1 B2/SP2; strictly excludes paused LP_2A scratches and paused S2 TWAP).",
            "observed_72h_active_r0_plus_r1_daily_usd": round(_emp_r0_72h_d + _emp_r1_72h_d, 4),
            "r1_clip_now_usd": round(_r1_clip_now, 2),
            "r1_clip_scale_mult": _r1_clip_mult,
            "bond1_idle_window_mult": _r0_tte_mult,
            "post_pcl040_empirical_scaled_daily_usd": round(
                max(0.0, _emp_r0_72h_d) * _r0_tte_mult + max(0.0, _emp_r1_72h_d) * _r1_clip_mult,
                4,
            ),
        },
        "lp_rewards_ledger_summary": {
            "today_utc_date": lp_rew_doc.get("today_utc_date"),
            "today_usd": round(float(lp_rew_doc.get("today_usd") or 0.0), 4),
            "yesterday_utc_date": lp_rew_doc.get("yesterday_utc_date"),
            "yesterday_usd": round(float(lp_rew_doc.get("yesterday_usd") or 0.0), 4),
            "trailing_7d_usd": round(float(lp_rew_doc.get("trailing_7d_usd") or 0.0), 4),
            "daily_usd": lp_rew_doc.get("daily_usd") if isinstance(lp_rew_doc.get("daily_usd"), dict) else {},
        },
        "projected_daily_p50_breakdown": _proj_bucket_p50,
    }
    payload = {
        "generated_at_utc": now_utc.isoformat(),
        "model_version": (
            "v6.2.0_strict_pure_riskless_math_dominance_only"
            if is_strict_math_only
            else (
                "v5.2_full_throttle_riskless_velocity"
                if is_pure_riskless
                else "v5.4.1_high_z_sniper_plus_unleashed_zero_loss_boxes"
            )
        ),
        "projection_engine_version": (
            "v8.1_strict_pure_riskless_math_dominance_only"
            if is_strict_math_only
            else (
                "v8.1_full_throttle_riskless_velocity"
                if is_pure_riskless
                else "v8.1_hybrid_sniper_plus_riskless"
            )
        ),
        "schema_version": "8.1",
        "riskless_only_mode": is_pure_riskless,
        "strict_pure_riskless_mode": is_strict_math_only,
        "strict_pure_riskless_firewall_enabled": bool(rb_cfg_d.get("strict_pure_riskless_mode", False)),
        "row2_post_clinch_carries_enabled": bool(rb_cfg_d.get("enable_single_leg_maker_bond1", True)),
        "row2_s2_twap_enabled": s2_twap_active,
        "v8_live_engines": {
            "synth_split_router_enabled": bool(rb_cfg_d.get("enable_live_synth_split_router", False)),
            "lp_2a_cover_floor_complete_set_enabled": bool(rb_cfg_d.get("enable_v8_lp_2a_cover_floor_complete_set", False)),
            "lp_2b_post_clinch_tail_lock_enabled": bool(rb_cfg_d.get("enable_v8_lp_2b_post_clinch_tail_lock", False)),
            "ws_flash_split_overround_enabled": bool(rb_cfg_d.get("enable_v8_ws_flash_split_overround", False)),
            "w_prune1_weather_maker_enabled": wprune1_live_enabled and ("W_PRUNE1_DEAD_NO_BOND" not in paused_riskless_set),
            "s2_twap_lock_enabled": s2_twap_active,
            "reward_locked_carry_live_bridge_enabled": reward_carry_live_enabled and ("MKR_REWARD_LOCKED_CARRY" not in paused_riskless_set),
        },
        "empirical_realized_runrate": empirical_rr,
        "r0_r1_rewards_attribution": r0_r1_rewards_attribution,
        "calibration_diagnostics": {
            "calibrated_mode": (
                "empirical_funnel_and_config_gated"
                if _has_emp_evidence
                else "config_gated_theoretical_capacity"
            ),
            "has_empirical_evidence": bool(_has_emp_evidence),
            "observed_deployed_ratio": _obs_deployed_ratio,
            "maker_posted_obs": _m_posted_emp,
            "maker_filled_obs": _m_filled_emp,
            "maker_fill_rate_pct": _maker_fill_rate_pct,
            "taker_evaluated_obs": _t_eval_emp,
            "taker_executed_obs": _t_exec_emp,
            "taker_fill_rate_pct": _taker_fill_rate_pct,
            "ws_watch_tokens_obs": _ws_watch_emp,
            "ws_snipe_emitted_obs": _ws_snipe_emp,
            "fast_gun_reserve_usd": scale_alloc["fast_gun_reserve_usd"],
            "maker_pool_cap_usd": scale_alloc["maker_pool_cap_usd"],
            "maker_pool_pct": scale_alloc["maker_pool_pct"],
            "sll_maker_max_slots": scale_alloc["sll_maker_max_slots"],
            "mkr_lock1_max_slots": scale_alloc["mkr_lock1_max_slots"],
            "lp_2a_max_slots": scale_alloc["lp_2a_max_slots"],
            "max_total_slots": scale_alloc["max_total_slots"],
            "target_quoting_fanout_slots": scale_alloc["target_quoting_fanout_slots"],
            "active_quoting_slots": scale_alloc["active_quoting_slots"],
            "lp_2a_active_slots": scale_alloc["lp_2a_active_slots"],
            "lp_2a_candidates_count": scale_alloc["lp_2a_candidates_count"],
            "live_quoting_bps_per_hr": scale_alloc["live_quoting_bps_per_hr"],
            "portfolio_quoting_bps_per_hr": scale_alloc["portfolio_quoting_bps_per_hr"],
            "config_gates": dict(live_config_gates),
        },
        "unconstrained_capacity_ceiling_usd": {
            "note": (
                "Uncalibrated 92% utilization theoretical sleeve capacity ceiling "
                "(excludes funnel fill-rate/idle-cash drag and config sleeve toggles)."
            ),
            "horizons": uncalibrated_ceiling_horizons,
        },
        "vm_infra_cost_usd_per_month": 0.0,
        "vm_infra_cost_usd_per_day": 0.0,
        "quarantined_sleeves_excluded": sorted(QUARANTINED_SLEEVES),
        "anchor_live_state": {
            "live_equity_usd": round(compounding_anchor_usd, 2),
            "reconciled_floor_nav_usd": round(locked_floor_equity, 2),
            "mark_to_bid_nav_usd": round(mark_to_bid_nav_usd, 2),
            "persisted_book_equity_usd": round(live_equity, 2),
            "compounding_anchor_equity_usd": round(compounding_anchor_usd, 2),
            "disputed_haircut_active": bool(has_disputed_haircut),
            "disputed_haircut_usd": disputed_haircut_usd,
            "liquid_working_cash_usd": round(liquid_working_cash, 2),
            "frozen_single_leg_cost_usd": round(frozen_single_leg_cost, 2),
            "locked_box_payout_floor_equity_usd": round(locked_floor_equity, 2),
            "high_water_mark_usd": round(hwm_equity, 2),
            "vm_infra_cost_usd_per_day": 0.0,
            "vm_breakeven_bps_per_hr": 0.0,
            "tier": scale_alloc["tier"],
            "fast_gun_reserve_usd": scale_alloc["fast_gun_reserve_usd"],
            "maker_pool_cap_usd": scale_alloc["maker_pool_cap_usd"],
            "maker_pool_pct": scale_alloc["maker_pool_pct"],
            "sll_maker_max_slots": scale_alloc["sll_maker_max_slots"],
            "mkr_lock1_max_slots": scale_alloc["mkr_lock1_max_slots"],
            "lp_2a_max_slots": scale_alloc["lp_2a_max_slots"],
            "max_total_slots": scale_alloc["max_total_slots"],
            "target_quoting_fanout_slots": scale_alloc["target_quoting_fanout_slots"],
            "active_quoting_slots": scale_alloc["active_quoting_slots"],
            "lp_2a_active_slots": scale_alloc["lp_2a_active_slots"],
            "lp_2a_candidates_count": scale_alloc["lp_2a_candidates_count"],
            "live_quoting_bps_per_hr": scale_alloc["live_quoting_bps_per_hr"],
            "portfolio_quoting_bps_per_hr": scale_alloc["portfolio_quoting_bps_per_hr"],
            "riskless_only_mode": is_pure_riskless,
            "strict_pure_riskless_mode": is_strict_math_only,
            "current_v393_ticket_usd": 0.0 if is_pure_riskless else compute_v541_ticket_size(compounding_anchor_usd),
            "current_v540_btc_ticket_usd": 0.0 if is_pure_riskless else round(min(200.0, compounding_anchor_usd * (0.22 if compounding_anchor_usd < 98.0 else 0.26)), 2),
            "current_v540_eth_sol_ticket_usd": 0.0 if is_pure_riskless else round(min(170.0, compounding_anchor_usd * (0.22 if compounding_anchor_usd < 98.0 else 0.26) * 0.85), 2),
            "current_cancel_on_arb_max_sweep_usd": round(min(45.0, max(20.0, compounding_anchor_usd * 0.88)), 2),
            "distance_to_125_reward_carry_unlock_usd": round(max(0.0, 125.0 - compounding_anchor_usd), 2),
            "distance_to_140_presplit_overround_unlock_usd": round(max(0.0, 140.0 - compounding_anchor_usd), 2),
            "distance_to_88_dynamic_sizing_usd": round(max(0.0, 88.0 - compounding_anchor_usd), 2),
            "distance_to_98_hyper_growth_usd": round(max(0.0, 98.0 - compounding_anchor_usd), 2),
            "distance_to_110_slot2_unlock_usd": round(max(0.0, 110.0 - compounding_anchor_usd), 2),
            "distance_to_150_slot3_unlock_usd": round(max(0.0, 150.0 - compounding_anchor_usd), 2),
            "distance_to_253_scale_tier_usd": round(max(0.0, 253.0 - compounding_anchor_usd), 2),
            "distance_to_500_multileg_tier_usd": round(max(0.0, 500.0 - compounding_anchor_usd), 2),
            "distance_to_1003_institutional_tier_usd": round(max(0.0, 1003.0 - compounding_anchor_usd), 2),
            "live_closed_trades": closed_econ_n,
            "live_closed_legs": eq_stats["closed_legs_count"],
            "live_wins": live_wins,
            "live_win_rate_pct": live_wr_pct,
            "alpha124_markets_monitored": a124_st.get("markets_monitored", {}),
            "alpha124_catalog_counts": a124_st.get("catalog_counts", {}),
            "alpha124_open_shadow_positions": a124_st.get("open_positions_count", 0),
            "alpha124_resting_maker_bids": a124_st.get("pending_maker_orders_count", 0),
            "full_throttle_universe_telemetry": ft_tel,
            "sol_shadow_settled": sol_st.get("total_trades_settled", 0),
            "sol_shadow_win_rate_pct": sol_st.get("win_rate_pct", 0.0),
            "phase3a_maker_settled": p3a_st.get("closed", 0),
            "xrp_shadow_settled": xrp_st.get("total_trades_settled", 0),
        },
        "summary_horizons_usd": {
            f"day_{k}": {
                "date_utc": all_rows[k - 1]["date_utc"],
                "p25_equity": all_rows[k - 1]["p25_end_equity_usd"],
                "p50_equity": all_rows[k - 1]["p50_end_equity_usd"],
                "p75_equity": all_rows[k - 1]["p75_end_equity_usd"],
                "p50_daily_pnl": all_rows[k - 1]["p50_daily_pnl_usd"],
                "p25_daily_trades": all_rows[k - 1]["p25_daily_trades"],
                "p50_daily_trades": all_rows[k - 1]["p50_daily_trades"],
                "p75_daily_trades": all_rows[k - 1]["p75_daily_trades"],
                "p25_cum_trades": all_rows[k - 1]["p25_cum_trades"],
                "p50_cum_trades": all_rows[k - 1]["p50_cum_trades"],
                "p75_cum_trades": all_rows[k - 1]["p75_cum_trades"],
                "p50_daily_notional_usd": all_rows[k - 1]["p50_daily_notional_usd"],
                "p50_cum_notional_usd": all_rows[k - 1]["p50_cum_notional_usd"],
                "p25_net_profit": round(all_rows[k - 1]["p25_end_equity_usd"] - compounding_anchor_usd, 2),
                "p50_net_profit": round(all_rows[k - 1]["p50_end_equity_usd"] - compounding_anchor_usd, 2),
                "p75_net_profit": round(all_rows[k - 1]["p75_end_equity_usd"] - compounding_anchor_usd, 2),
                "vm_cost_cum_usd": 0.0,
                "p25_net_after_vm_usd": round(all_rows[k - 1]["p25_end_equity_usd"] - compounding_anchor_usd, 2),
                "p50_net_after_vm_usd": round(all_rows[k - 1]["p50_end_equity_usd"] - compounding_anchor_usd, 2),
                "p75_net_after_vm_usd": round(all_rows[k - 1]["p75_end_equity_usd"] - compounding_anchor_usd, 2),
            }
            for k in (1, 4, 7, 10, 14, 21, 30, 60, 90, 180, 365)
            if k <= len(all_rows)
        },
        "milestone_eta_days": milestone_eta,
        "current_reconciled_floor_scenarios_usd": {
            "disputed_haircut_active": bool(has_disputed_haircut),
            "disputed_haircut_usd": disputed_haircut_usd,
            "base_reconciled_liquid_cash_usd": {
                "starting_liquid_cash_usd": round(compounding_anchor_usd, 2),
                "horizons": _simulate_cash_horizon(
                    compounding_anchor_usd,
                    days,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                    live_config_gates=live_config_gates,
                    live_funnel_metrics=live_funnel_metrics,
                ),
                "milestone_eta_days": _compute_cash_milestone_etas(
                    compounding_anchor_usd,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                    live_config_gates=live_config_gates,
                    live_funnel_metrics=live_funnel_metrics,
                ),
            },
            "favorable_disputed_recovery_usd": {
                "starting_liquid_cash_usd": round(compounding_anchor_usd + disputed_haircut_usd, 2),
                "horizons": _simulate_cash_horizon(
                    compounding_anchor_usd + disputed_haircut_usd,
                    days,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                    live_config_gates=live_config_gates,
                    live_funnel_metrics=live_funnel_metrics,
                ),
                "milestone_eta_days": _compute_cash_milestone_etas(
                    compounding_anchor_usd + disputed_haircut_usd,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                    live_config_gates=live_config_gates,
                    live_funnel_metrics=live_funnel_metrics,
                ),
            },
        },
        "post_nov14_miami_scenarios_usd": {
            "favorable_86_87f_payout_52usd": {
                "starting_liquid_cash_usd": round(compounding_anchor_usd + (52.00 if has_disputed_haircut else 0.0), 2),
                "horizons": _simulate_cash_horizon(
                    compounding_anchor_usd + (52.00 if has_disputed_haircut else 0.0),
                    days,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                    live_config_gates=live_config_gates,
                    live_funnel_metrics=live_funnel_metrics,
                ),
                "milestone_eta_days": _compute_cash_milestone_etas(
                    compounding_anchor_usd + (52.00 if has_disputed_haircut else 0.0),
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                    live_config_gates=live_config_gates,
                    live_funnel_metrics=live_funnel_metrics,
                ),
            },
            "adverse_zero_payout_0usd": {
                "starting_liquid_cash_usd": round(compounding_anchor_usd, 2),
                "requires_circuit_breaker_floor_ack_below_48usd": bool(compounding_anchor_usd < 48.0),
                "horizons": _simulate_cash_horizon(
                    compounding_anchor_usd,
                    days,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                    live_config_gates=live_config_gates,
                    live_funnel_metrics=live_funnel_metrics,
                ),
                "milestone_eta_days": _compute_cash_milestone_etas(
                    compounding_anchor_usd,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                    live_config_gates=live_config_gates,
                    live_funnel_metrics=live_funnel_metrics,
                ),
            },
        },
        "production_reconciled_48_70_floor_reference_usd": {
            "adverse_floor_48_70_usd": {
                "starting_floor_nav_usd": 48.70,
                "horizons": _simulate_cash_horizon(
                    48.70,
                    days,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                ),
                "milestone_eta_days": _compute_cash_milestone_etas(
                    48.70,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                ),
            },
            "favorable_kmia_100_70_usd": {
                "starting_floor_nav_usd": 100.70,
                "horizons": _simulate_cash_horizon(
                    100.70,
                    days,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                ),
                "milestone_eta_days": _compute_cash_milestone_etas(
                    100.70,
                    scale_up_thr,
                    strict_pure_riskless=is_strict_math_only,
                    start_date=start_date,
                ),
            },
        },
        "p75_jurisdiction_compliance_note": (
            "Host geography is permanently fixed on kraken-finland (GCP europe-north1-b) per Decision D-013 because UK and "
            "surrounding EU regions are Polymarket geo-blocked. Per D-014 and Owner Directive, secondary cross-venue Stage G "
            "venues are permanently retired so 100% of host CPU, RAM, and capital focus exclusively on Polymarket (~30ms-tolerant "
            "FIFO #1 0%-fee Maker locks/rebates, sharded WS Top-30 R0_39/R0_42/R0_44 slates, cross-strike D1/CAL1/COND1/SP3 boxes, "
            "and >=$500 atomic CTF/NegRisk multi-leg conversions)."
        ),
        "live_riskless_funnel": live_st.get("live_riskless_funnel", {}),
        "sleeve_graduation_live_tracker": grad_tracker,
        "day_by_day_schedule": daily_rows,
        "post_pcl141_full_fleet_projections": compute_post_pcl141_full_fleet_projections(
            compounding_anchor_usd,
            strat_cfg=strat_cfg,
            days=days,
            start_date=start_date,
            strict_pure_riskless=is_strict_math_only,
        ),
        "v11_dual_bucket_projections": compute_v11_dual_bucket_projections(
            compounding_anchor_usd,
            strat_cfg=strat_cfg,
            days=days,
            start_date=start_date,
            strict_pure_riskless=is_strict_math_only,
        ),
    }
    return payload


def write_live_projections_atomic(days: int = 90) -> Dict[str, Any]:
    payload = build_live_projections(days=days)
    OUTPUT_JSON_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUTPUT_JSON_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, OUTPUT_JSON_FILE)
    return payload


def print_human_scorecard(payload: Dict[str, Any]) -> None:
    anc = payload["anchor_live_state"]
    print(f"=== DOMINUS POLYMARKET LIVE DAY-BY-DAY PROJECTIONS [{payload.get('model_version')}] ({payload['generated_at_utc']}) ===")
    if payload.get("riskless_only_mode"):
        print(
            f"Anchor Floor NAV: ${anc['reconciled_floor_nav_usd']:.2f} "
            f"(MTM ${anc['mark_to_bid_nav_usd']:.2f} | Book ${anc['persisted_book_equity_usd']:.2f} | HWM ${anc['high_water_mark_usd']:.2f}) | "
            f"Live Epoch: {anc['live_wins']}W/{anc['live_closed_trades'] - anc['live_wins']}L ({anc['live_win_rate_pct']:.1f}% WR) | "
            f"To $125 Reward: ${anc['distance_to_125_reward_carry_unlock_usd']:.2f} | "
            f"To $140 Pre-Split: ${anc['distance_to_140_presplit_overround_unlock_usd']:.2f}"
        )
    else:
        print(
            f"Anchor Live Equity: ${anc['live_equity_usd']:.2f} (HWM ${anc['high_water_mark_usd']:.2f}) | "
            f"Live Epoch: {anc['live_wins']}W/{anc['live_closed_trades'] - anc['live_wins']}L ({anc['live_win_rate_pct']:.1f}% WR) | "
            f"To $88 Dynamic: ${anc['distance_to_88_dynamic_sizing_usd']:.2f} | To $110 Slot-2: ${anc['distance_to_110_slot2_unlock_usd']:.2f}"
        )
    emp = payload.get("empirical_realized_runrate") or {}
    w7d = emp.get("window_7d") or {}
    w24 = emp.get("window_24h") or {}
    if emp:
        print(
            f"Empirical Trailing 7d Riskless: {w7d.get('filled_wins', 0)}W/{w7d.get('filled_losses', 0)}L "
            f"${float(w7d.get('realized_pnl_usd', 0.0)):+.2f} (${float(w7d.get('avg_daily_pnl_usd', 0.0)):+.2f}/d) | "
            f"24h: ${float(w24.get('realized_pnl_usd', 0.0)):+.2f} | "
            f"Row2: BOND1={bool(payload.get('row2_post_clinch_carries_enabled'))} "
            f"S2_TWAP={bool(payload.get('row2_s2_twap_enabled'))}"
        )
    print("\n--- Clean Active Shadow Sleeve Graduation Readiness (Quarantined Sleeves Excluded) ---")
    for g in payload["sleeve_graduation_live_tracker"]:
        status_tag = "READY" if g["ready_for_stage1_micro_live"] else "WAIT "
        print(
            f"  [{status_tag}] {g['sleeve']:28s} | {g['wave']:22s} | Settled={g['settled_now']:2d}/{g['target_settled']:2d} "
            f"(Open={g['open_now']:2d}) | WR={g['win_rate_pct']:6.1f}% (req>={g['target_wr_pct']:5.1f}%) | "
            f"Ref PnL=${g['realized_pnl_t1000_usd']:+7.2f}"
        )
    sched = payload["day_by_day_schedule"]
    print(f"\n--- {len(sched)}-Day Reconciled-Floor-Anchored Pure-R0 Compounding Schedule (kraken-finland D-013, Non-Cash Model) ---")
    print("Day | Date       | P25 Eq ($) | P50 Base Eq ($) | P50 Trd/d (Cum) | P50 Day PnL | P50 Net PnL | P75 Active ($) | Active Regime / Graduation Milestone")
    print("-" * 149)
    for r in sched[:30]:
        print(
            f"D{r['day']:02d} | {r['date_utc']} | ${r['p25_end_equity_usd']:9.2f} | "
            f"${r['p50_end_equity_usd']:14.2f} | {r.get('p50_daily_trades', 0.0):5.1f} ({r.get('p50_cum_trades', 0):4d})   | "
            f"${r['p50_daily_pnl_usd']:+10.2f} | ${r.get('p50_net_profit', 0.0):+10.2f} | "
            f"${r['p75_end_equity_usd']:14.2f} | {r['active_regime_and_milestone']}"
        )
    ff = payload.get("post_pcl141_full_fleet_projections") or {}
    ff_rows = ff.get("day_by_day_schedule") or []
    if ff_rows:
        b1 = ff.get("day_1_daily_return_pct_band") or {}
        print(
            f"\n--- Post-PCL-141 Full-Fleet Compounding Schedule (22 Promoted R0 + Cross-Cond R0_44 + Elastic B3/CM_B3 + Vetted Barbell) ---\n"
            f"Day-1 Return Band on ${ff.get('anchor_nav_usd', 0.0):.2f} NAV: "
            f"P25={b1.get('p25_conservative_pct', 0.0):+.2f}%/d | "
            f"P50={b1.get('p50_base_pct', 0.0):+.2f}%/d (${b1.get('p50_total_fleet_usd', 0.0):+.2f}/d, Pure-R0=${b1.get('p50_pure_r0_only_usd', 0.0):+.2f}/d) | "
            f"P75={b1.get('p75_active_dispersion_pct', 0.0):+.2f}%/d"
        )
        print("Day | Date       | P25 Eq ($) | P50 Fleet Eq ($) | P50 %/Day | P50 Day PnL | P75 Active ($) | Active Fleet Milestone")
        print("-" * 135)
        for fr in ff_rows[:30]:
            print(
                f"D{fr['day']:02d} | {fr['date_utc']} | ${fr['p25_end_equity_usd']:9.2f} | "
                f"${fr['p50_end_equity_usd']:15.2f} | {fr['p50_daily_return_pct']:+7.2f}%  | "
                f"${fr['p50_daily_pnl_usd']:+10.2f} | ${fr['p75_end_equity_usd']:14.2f} | {fr['active_regime_and_milestone']}"
            )
    v11 = payload.get("v11_dual_bucket_projections") or {}
    v11_rows = v11.get("day_by_day_schedule") or []
    if v11_rows:
        vb = v11.get("day_1_daily_return_pct_band") or {}
        print(
            f"\n--- DOMINUS v11.0 Honest Dual-Bucket Geometric Projections (Bucket 1 Post-Clinch/Atomic R0 + Bucket 2 Positive-CLV Maker) ---\n"
            f"Day-1 Geometric Band on ${v11.get('anchor_nav_usd', 0.0):.2f} NAV: "
            f"P25={vb.get('p25_conservative_pct', 0.0):+.2f}%/d | "
            f"P50={vb.get('p50_base_pct', 0.0):+.2f}%/d (${vb.get('p50_total_fleet_usd', 0.0):+.2f}/d: "
            f"B1=${vb.get('p50_bucket1_r0_usd', 0.0):+.2f}/d + B2=${vb.get('p50_bucket2_clv_usd', 0.0):+.2f}/d) | "
            f"P75={vb.get('p75_active_dispersion_pct', 0.0):+.2f}%/d"
        )
        print("Day | Date       | P25 Eq ($) | P50 v11 Eq ($) | P50 %/Day | P50 B1+B2   | P75 Active ($) | Active v11.0 Milestone")
        print("-" * 135)
        for vr in v11_rows[:30]:
            print(
                f"D{vr['day']:02d} | {vr['date_utc']} | ${vr['p25_end_equity_usd']:9.2f} | "
                f"${vr['p50_end_equity_usd']:14.2f} | {vr['p50_daily_return_pct']:+7.2f}%  | "
                f"${vr['p50_daily_pnl_usd']:+10.2f} | ${vr['p75_end_equity_usd']:14.2f} | {vr['active_regime_and_milestone']}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Live Polymarket Day-by-Day Projections & Graduation Tracker")
    parser.add_argument("--days", type=int, default=90, help="Projection horizon in days")
    parser.add_argument("--json-only", action="store_true", help="Print JSON payload instead of ASCII table")
    args = parser.parse_args()
    payload = write_live_projections_atomic(days=args.days)
    if args.json_only:
        print(json.dumps(payload, indent=2))
    else:
        print_human_scorecard(payload)


if __name__ == "__main__":
    main()
