#!/usr/bin/env python3
"""
DOMINUS — Read-Only Wave B Barbell Shadow Arena Graduation Scorecard
(`scripts/evaluate_barbell_graduation.py`).

Strictly read-only, zero-credential, pure-stdlib statistical evaluator for
`barbell_shadow_state.json` (local `--state-path`, stdin `-`, or remote
`--remote kraken-finland` via read-only `ssh cat` pipe).

Computes per Barbell track:
  - Elapsed shadow hours/days, closed trade count, W/L/flat, win rate, open & resting counts
  - Independent cluster count (grouped by `cluster_id` / `factor_key` / `market_id`,
    with legacy `CRYPTO_IV:<ASSET>:<market_id>` asset-date canonicalization)
  - 1x net PnL, 1.5x-slippage net PnL, 1x & 1.5x profit factor, leave-best-cluster-out PnL,
    Brier Skill Score (`BSS`), and max trade/cluster drawdown (1x & 1.5x)
  - Deterministic Politis-Romano stationary / cluster-level paired bootstrap 95% CI
    for BOTH 1x and 1.5x slippage net PnL (total & per-cluster mean)
  - Explicit per-gate PASS / PENDING / FAIL checklist (elapsed window, independent clusters,
    1x & 1.5x positive PnL, profit factor, bootstrap 95% CI lower bound > 0, LBO > 0,
    BSS, drawdown bound, and global + per-track feed health)
  - Single capped live canary sizing envelope (`2.0%–3.0%` NAV per clip under isolated
    UTC daily loss circuit breaker) ONLY for live-wired tracks passing every gate
    (otherwise `HOLD_SHADOW`).

Never writes to `data/polymarket/`, `config/`, or remote hosts.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    from src.directional_alpha.barbell_shadow_strategies import (
        DEFAULT_GRAD_MIN_CLUSTERS,
        DEFAULT_VIRTUAL_NAV_USD,
        GRAD_MIN_BSS,
        S1_GRAD_MIN_FILLS,
        S4A_GRAD_MIN_EVENTS,
        TRACK_IDS as _STRATEGY_TRACK_IDS,
    )
except Exception:  # pragma: no cover - defensive fallback for standalone execution
    DEFAULT_GRAD_MIN_CLUSTERS = 50
    DEFAULT_VIRTUAL_NAV_USD = 1000.0
    GRAD_MIN_BSS = 0.05
    S1_GRAD_MIN_FILLS = 100
    S4A_GRAD_MIN_EVENTS = 15
    _STRATEGY_TRACK_IDS = (
        "S4A_DISPUTED_COMPLETE_SET_MERGE",
        "S3_IPO_ANCHORED_FIRST_PRICER",
        "S2_NEGRISK_PRESPLIT_YES",
        "S1_INPLAY_DELAY_MM",
        "T2B_SPORTS_SHARP_ANCHOR",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "T2D_MENTIONS_AND_HAWKES_COUNTS",
        "T3A_HRRR_WEATHER_NO",
        "T3B_P4_PREMATURE_UMA_PANIC",
    )

try:
    from scripts.barbell_shadow_arena import (
        PAUSED_LIVE_SHADOW_TRACKS,
        PAUSED_PCL173_SHADOW_TRACKS,
        PAUSED_PCL178_SHADOW_TRACKS,
        PAUSED_PCL183_SHADOW_TRACKS,
        PAUSED_PCL185_SHADOW_TRACKS,
        REPAIRED_PCL157_UNPAUSED_SHADOW_TRACKS,
        REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS,
        S4A_RETIRED_STRUCTURAL,
    )
except Exception:  # pragma: no cover - defensive fallback
    S4A_RETIRED_STRUCTURAL = False
    REPAIRED_PCL157_UNPAUSED_SHADOW_TRACKS = frozenset({
        "T2B_SPORTS_SHARP_ANCHOR",
        "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
        "T4H_KALSHI_ORACLE_LAG",
        "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX",
        "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
        "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX",
        "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
    })
    PAUSED_PCL173_SHADOW_TRACKS = frozenset({
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
    })
    REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS = frozenset({
        "S4A_DISPUTED_COMPLETE_SET_MERGE",
        "R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK",
        "R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK",
        "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK",
    })
    PAUSED_PCL178_SHADOW_TRACKS = frozenset({
        "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
        "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX",
        "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
        "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
        "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
        "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
        "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
    })
    PAUSED_PCL183_SHADOW_TRACKS = frozenset({
        "T2B_SPORTS_SHARP_ANCHOR",
        "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
    })
    PAUSED_PCL185_SHADOW_TRACKS = frozenset({
        "T4B_STRIKE_LADDER_CONVEXITY_RV",
        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
        "T4H_KALSHI_ORACLE_LAG",
        "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
    })
    PAUSED_LIVE_SHADOW_TRACKS = (
        (frozenset({
        "S1_INPLAY_DELAY_MM",
        "S2_NEGRISK_PRESPLIT_YES",
        "S3_IPO_ANCHORED_FIRST_PRICER",
        "S4A_DISPUTED_COMPLETE_SET_MERGE",
        "T2D_MENTIONS_AND_HAWKES_COUNTS",
        "T2G_ALTCOIN_CONSERVATIVE_VOL_NO",
        "T3A_HRRR_WEATHER_NO",
        "T3A_GLOBAL_ENSEMBLE_WEATHER_NO",
        "T3B_P4_PREMATURE_UMA_PANIC",
        "T3C_SIBLING_LIQUIDITY_VACUUM",
        "T4D_FAVORITE_LONGSHOT_BIAS_NO",
        "T4E_SPORTS_HEAVY_FAV_MAKER",
        "T4F_LIVE_SCOREBOARD_WINPROB",
        "T4H_KALSHI_ORACLE_LAG",
        "T5C_SPORTS_ALT_LINE_CURVE_RV",
        "T5I_NEGRISK_ELIMINATION_SPILLOVER",
        "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
        "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
        "R0_07_DOWN_BARRIER_MONOTONICITY_BOX",
        "R0_09_CROSS_HORIZON_BARRIER_INCLUSION_BOX",
        "R0_10_EARTHQUAKE_COUNT_THRESHOLD_LADDER_BOX",
        "R0_12_MACRO_RATE_THRESHOLD_DOMINANCE_BOX",
        "R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET",
        "R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX",
        "R0_15_FED_DECISION_PARTITION_COMPLETE_BOX",
        "R0_17_COUNT_PARTITION_DISJOINT_NO_PAIR_BOX",
        "R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY",
        "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX",
        "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
        "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX",
        "R0_27_ORNN_SETTLED_SUM_ARITHMETIC_FLOOR_LOCK",
        "R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK",
        "R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK",
        "R0_32_EXACT_CROSS_EVENT_DUPLICATE_PARITY_BOX",
        "T2B_SPORTS_SHARP_ANCHOR",
        "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
        "T5A_SMART_MONEY_COHORT_FLOW",
        "T5D_ORNN_ASIAN_AVG_COMPUTE",
        "T5E_FED_SOFR_AND_SUM_CONVOLUTION",
        "T5F_MULTI_VERTICAL_ACCUMULATORS",
        "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV",
        "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV",
        "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV",
        "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
        "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV",
        "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
        "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV",
        "R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX",
        "R0_11_ORNN_COMPUTE_STRIKE_MONOTONICITY_BOX",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T4G_ESPORTS_BO3_MATH_RV",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
        "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK",
        "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
        "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
        "R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK",
        "T2E_EQUITY_COMMODITY_IV_NO",
        "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
        "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE",
        "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
        "T4I_CLOSING_HOUR_DRIFT",
        "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
        "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
        "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
        "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE",
        "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
        "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
        "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
        "R0_06_UP_BARRIER_MONOTONICITY_BOX",
        "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
        "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
        "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
        "R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY",
        "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
        "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
        "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
    }) - REPAIRED_PCL157_UNPAUSED_SHADOW_TRACKS) | PAUSED_PCL173_SHADOW_TRACKS
    ) - REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS | PAUSED_PCL178_SHADOW_TRACKS | PAUSED_PCL183_SHADOW_TRACKS | PAUSED_PCL185_SHADOW_TRACKS

try:
    from src.polymarket_research.r0_shadow_tournament_models import (
        R0_TOURNAMENT_TRACK_IDS,
        R0_TRACK_REQUIRED_FEEDS,
    )
except Exception:  # pragma: no cover - defensive fallback
    R0_TOURNAMENT_TRACK_IDS = ()
    R0_TRACK_REQUIRED_FEEDS = {}

try:
    from src.polymarket_research.sleeve_registry import BARBELL_TRACK_TO_LIVE_SLEEVE
except Exception:  # pragma: no cover - defensive fallback
    BARBELL_TRACK_TO_LIVE_SLEEVE = {
        "T2B_SPORTS_SHARP_ANCHOR": "BARBELL_T2B_SPORTS_SHARP",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS": "BARBELL_T2C_DERIBIT_IV",
        "S4A_DISPUTED_COMPLETE_SET_MERGE": "BARBELL_S4A_DISPUTED_MERGE",
    }

SCORECARD_SCHEMA = "dominus_barbell_graduation_scorecard_v1"
DEFAULT_LOCAL_STATE_PATH = REPO_ROOT / "data" / "barbell_shadow_arena" / "barbell_shadow_state.json"
DEFAULT_REMOTE_HOST = "kraken-finland"
DEFAULT_REMOTE_STATE_PATH = "/home/skybullet1987/quant_pipeline/data/barbell_shadow_arena/barbell_shadow_state.json"

# Canonical default graduation thresholds (aligned with Day-7 horizon & barbell_shadow_strategies.py)
DEFAULT_MIN_ELAPSED_HOURS: float = 168.0  # 7.0 full calendar days
DEFAULT_SILENCE_SOAK_HOURS: float = 72.0  # 3.0d grace window for newly launched tracks
DEFAULT_SILENCE_AUDIT_HOURS: float = 168.0  # 7.0d clean zero-signal -> Stage 3 AUDIT_PARSER
DEFAULT_SILENCE_PAUSE_HOURS: float = 336.0  # 14.0d clean zero-signal -> Stage 5 PAUSE_CANDIDATE
DEFAULT_MIN_PROFIT_FACTOR: float = 1.35

# PCL-112: Verified UTC launch dates for post-boot shadow waves so newly launched tracks report
# honest `track_elapsed_hours` (`SOAKING` when < 72h) instead of false `AUDIT_PARSER` alerts from
# the global arena `started_ts`. Applied ONLY when `tr["first_seen_ts"]` is absent AND
# `started_ts < introduced_ts <= updated_ts` (never distorts synthetic unit-test timestamps!).
_WAVE4_UTC = "2026-12-06T00:00:00Z"  # PCL-073 (T6A..T6E)
_WAVE5_UTC = "2026-12-06T00:00:00Z"  # PCL-076 (T7A..T7F)
_WAVE6_UTC = "2026-12-07T00:00:00Z"  # PCL-077 (R0_01..R0_32)
_WAVE7_UTC = "2026-12-07T20:22:24Z"  # PCL-092 (R0_33..R0_35, T8A..T8D)
_WAVE8_UTC = "2026-12-07T23:08:33Z"  # PCL-095 (R0_36, T9E/T9J/T9K/T9L)
_WAVE9_UTC = "2026-12-08T17:26:00Z"  # PCL-110 (T10A/T10C/T11G/T12C)
_WAVE10_UTC = "2026-12-09T04:15:00Z"  # PCL-116 (T10B Compact Pinnacle Global Soccer)
_WAVE11_UTC = "2026-12-10T21:45:00Z"  # PCL-134 (R0_37, R0_38, T13A Zero-Fee R0 & DN Range-Gamma)
_WAVE12_UTC = "2026-12-11T01:35:00Z"  # PCL-137 (R0_39, R0_40 NegRisk Fav Convert & Cross-Market Implication)
_WAVE13_UTC = "2026-12-11T04:30:00Z"  # PCL-139 (R0_41..R0_44 Sub-Period/Team Corridors, NR Tail Convert, Cross-Structure Parity & Hedged LP Reward Shield)

# PCL-157 (`2026-12-13T07:10:00Z`): Clean post-repair re-trial cohort epoch for models whose
# trade-selection/date-matching/execution/pricing bugs were repaired, plus non-sports CLV censoring fix.
# Applied strictly when `0 < started_ts < epoch_ts <= updated_ts` so historical records stay 100% intact on disk,
# `dsr_n_trials == 102` stays untouched, and synthetic unit-test fixtures are never distorted.
PCL157_SHADOW_REPAIR_EPOCH_TS: float = 1797145800.0
PCL174_SHADOW_REPAIR_EPOCH_TS: float = 1797265200.0
SHADOW_REPAIR_EPOCH_TS_BY_TRACK: Dict[str, float] = {
    "T2B_SPORTS_SHARP_ANCHOR": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "T4H_KALSHI_ORACLE_LAG": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX": PCL157_SHADOW_REPAIR_EPOCH_TS,
    "S4A_DISPUTED_COMPLETE_SET_MERGE": PCL174_SHADOW_REPAIR_EPOCH_TS,
    "R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK": PCL174_SHADOW_REPAIR_EPOCH_TS,
    "R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK": PCL174_SHADOW_REPAIR_EPOCH_TS,
    "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK": PCL174_SHADOW_REPAIR_EPOCH_TS,
}

TRACK_INTRODUCED_UTC: Dict[str, str] = {
    **{tid: _WAVE4_UTC for tid in _STRATEGY_TRACK_IDS if tid.startswith("T6")},
    **{tid: _WAVE5_UTC for tid in _STRATEGY_TRACK_IDS if tid.startswith("T7")},
    **{
        tid: _WAVE6_UTC
        for tid in _STRATEGY_TRACK_IDS
        if tid.startswith("R0_")
        and tid[:5] not in (
            "R0_33", "R0_34", "R0_35", "R0_36", "R0_37", "R0_38",
            "R0_39", "R0_40", "R0_41", "R0_42", "R0_43", "R0_44",
        )
    },
    "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE": _WAVE7_UTC,
    "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX": _WAVE7_UTC,
    "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX": _WAVE7_UTC,
    "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE": _WAVE7_UTC,
    "T8B_KALSHI_TENNIS_SHARP_ORACLE": _WAVE7_UTC,
    "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE": _WAVE7_UTC,
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": _WAVE7_UTC,
    "R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK": _WAVE8_UTC,
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE": _WAVE8_UTC,
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV": _WAVE8_UTC,
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS": _WAVE8_UTC,
    "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK": _WAVE8_UTC,
    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": _WAVE9_UTC,
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER": _WAVE10_UTC,
    "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE": _WAVE9_UTC,
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE": _WAVE9_UTC,
    "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK": _WAVE9_UTC,
    "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX": _WAVE11_UTC,
    "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX": _WAVE11_UTC,
    "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR": _WAVE11_UTC,
    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT": _WAVE12_UTC,
    "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX": _WAVE12_UTC,
    "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX": _WAVE13_UTC,
    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT": _WAVE13_UTC,
    "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX": _WAVE13_UTC,
    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": _WAVE13_UTC,
    "T15C_ISOLATED_NHL_SHARP_MAKER": "2026-12-13 15:40:00 UTC",
    "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER": "2026-12-14 13:00:00 UTC",
    "T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER": "2026-12-14 21:15:00 UTC",
    "T15E_ISOLATED_SOCCER_ML_SHARP_MAKER": "2026-12-15 12:30:00 UTC",
    "T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER": "2026-12-15 12:30:00 UTC",
    "T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER": "2026-12-15 15:30:00 UTC",
    "T17C_KALSHI_CDF_AND_FED_RATES_MAKER": "2026-12-15 15:30:00 UTC",
    "T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER": "2026-12-15 15:30:00 UTC",
    "T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER": "2026-12-15 15:30:00 UTC",
}
DEFAULT_MIN_BSS_R2: float = float(GRAD_MIN_BSS)  # >= 0.05 for directional R2/T3 tracks
DEFAULT_MAX_DRAWDOWN_PCT_NAV: float = 15.0
DEFAULT_MAX_STALE_SEC: float = 1800.0
DEFAULT_MIN_BOOK_FETCH_RATIO: float = 0.70
DEFAULT_BOOTSTRAP_SAMPLES: int = 2000
DEFAULT_BOOTSTRAP_SEED: int = 20261129
DEFAULT_LIVE_NAV_USD: float = 210.26  # Reconciled on-chain floor NAV anchor (`AGENTS.md`)

# Canary envelope bounds (`config/polymarket_strategy_and_risk.json` / `D-014` isolated UTC breaker)
CANARY_MIN_CLIP_NAV_PCT: float = 0.020
CANARY_DEFAULT_CLIP_NAV_PCT: float = 0.025
CANARY_MAX_CLIP_NAV_PCT: float = 0.030
CANARY_MAX_OPEN_SLOTS: int = 2
CANARY_MAX_DAILY_NET_LOSS_CAP_USD: float = 7.50
CANARY_MAX_DAILY_GROSS_LOSS_CAP_USD: float = 12.00
CANARY_MAX_DAILY_LOSSES_PER_SLEEVE: int = 3

TRACK_IDS: Tuple[str, ...] = tuple(_STRATEGY_TRACK_IDS)

TRACK_SPECS: Dict[str, Dict[str, Any]] = {
    "S4A_DISPUTED_COMPLETE_SET_MERGE": {
        "tier": "Tier-1 R0",
        "min_clusters": S4A_GRAD_MIN_EVENTS,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": False,
        "min_bss": 0.0,
        "require_zero_losses": True,
        "retired_structural": S4A_RETIRED_STRUCTURAL,
        "required_feeds": ("core",),
    },
    "S3_IPO_ANCHORED_FIRST_PRICER": {
        "tier": "Tier-1 MM",
        "min_clusters": DEFAULT_GRAD_MIN_CLUSTERS,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": False,
        "min_bss": 0.0,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "reward_pools"),
    },
    "S2_NEGRISK_PRESPLIT_YES": {
        "tier": "Tier-1 MM",
        "min_clusters": DEFAULT_GRAD_MIN_CLUSTERS,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": False,
        "min_bss": 0.0,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "S1_INPLAY_DELAY_MM": {
        "tier": "Tier-1 MM",
        "min_clusters": S1_GRAD_MIN_FILLS,
        "sample_unit": "fills",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": False,
        "min_bss": 0.0,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "espn"),
    },
    "T2B_SPORTS_SHARP_ANCHOR": {
        "tier": "Tier-2 R2",
        "min_clusters": 25,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "espn"),
    },
    "T2C_DERIBIT_IV_AND_MACRO_LADDERS": {
        "tier": "Tier-2 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "deribit"),
    },
    "T2D_MENTIONS_AND_HAWKES_COUNTS": {
        "tier": "Tier-2 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "xtracker"),
    },
    "T2E_EQUITY_COMMODITY_IV_NO": {
        "tier": "Tier-2 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T2G_ALTCOIN_CONSERVATIVE_VOL_NO": {
        "tier": "Tier-2 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T3A_HRRR_WEATHER_NO": {
        "tier": "Tier-3 R2",
        "min_clusters": DEFAULT_GRAD_MIN_CLUSTERS,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "hrrr"),
    },
    "T3A_GLOBAL_ENSEMBLE_WEATHER_NO": {
        "tier": "Tier-3 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T3B_P4_PREMATURE_UMA_PANIC": {
        "tier": "Tier-3 R2",
        "min_clusters": DEFAULT_GRAD_MIN_CLUSTERS,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T3C_SIBLING_LIQUIDITY_VACUUM": {
        "tier": "Tier-3 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T3E_LIVE_METAR_WEATHER_LOCK": {
        "tier": "Tier-3 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY": {
        "tier": "Tier-4 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T4B_STRIKE_LADDER_CONVEXITY_RV": {
        "tier": "Tier-4 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T4C_MIDRANGE_DERIBIT_IV_SKEW": {
        "tier": "Tier-4 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "deribit"),
    },
    "T4D_FAVORITE_LONGSHOT_BIAS_NO": {
        "tier": "Tier-4 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T4E_SPORTS_HEAVY_FAV_MAKER": {
        "tier": "Tier-4 R2",
        "min_clusters": 25,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "espn"),
    },
    "T4F_LIVE_SCOREBOARD_WINPROB": {
        "tier": "Tier-4 R2",
        "min_clusters": 25,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "espn"),
    },
    "T4G_ESPORTS_BO3_MATH_RV": {
        "tier": "Tier-4 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T4H_KALSHI_ORACLE_LAG": {
        "tier": "Tier-4 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T4I_CLOSING_HOUR_DRIFT": {
        "tier": "Tier-4 R2",
        "min_clusters": 25,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    # PCL-056 Wave-3 Profit-Prioritized Net-New Tournament Expansion
    "T5A_SMART_MONEY_COHORT_FLOW": {
        "tier": "Tier-5 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE": {
        "tier": "Tier-5 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T5C_SPORTS_ALT_LINE_CURVE_RV": {
        "tier": "Tier-5 RV",
        "min_clusters": 25,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T5D_ORNN_ASIAN_AVG_COMPUTE": {
        "tier": "Tier-5 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T5E_FED_SOFR_AND_SUM_CONVOLUTION": {
        "tier": "Tier-5 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T5F_MULTI_VERTICAL_ACCUMULATORS": {
        "tier": "Tier-5 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV": {
        "tier": "Tier-5 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "deribit"),
    },
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES": {
        "tier": "Tier-5 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T5I_NEGRISK_ELIMINATION_SPILLOVER": {
        "tier": "Tier-5 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY": {
        "tier": "Tier-5 R2",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV": {
        "tier": "Tier-6 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV": {
        "tier": "Tier-6 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV": {
        "tier": "Tier-6 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV": {
        "tier": "Tier-6 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV": {
        "tier": "Tier-6 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV": {
        "tier": "Tier-7 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV": {
        "tier": "Tier-7 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE": {
        "tier": "Tier-7 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV": {
        "tier": "Tier-7 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV": {
        "tier": "Tier-7 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "deribit"),
    },
    "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV": {
        "tier": "Tier-7 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "deribit"),
    },
    # PCL-091 Wave-7 Uncorrelated Kalshi Extended & Tennis Tree Shadow Expansion (4 tracks)
    "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE": {
        "tier": "Tier-8 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T8B_KALSHI_TENNIS_SHARP_ORACLE": {
        "tier": "Tier-8 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE": {
        "tier": "Tier-8 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": {
        "tier": "Tier-8 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    # PCL-095 Wave-8 High-ROI Uncorrelated Shadow Tracks (4 Barbell tracks; R0_36 auto-added below)
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE": {
        "tier": "Tier-9 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV": {
        "tier": "Tier-9 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS": {
        "tier": "Tier-9 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "deribit"),
    },
    "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK": {
        "tier": "Tier-9 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    # PCL-109 Wave-9 High-EV Orthogonal Shadow Expansion + PCL-116 Compact Pinnacle Soccer (5 tracks)
    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": {
        "tier": "Tier-10 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER": {
        "tier": "Tier-10 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE": {
        "tier": "Tier-10 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE": {
        "tier": "Tier-11 RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK": {
        "tier": "Tier-12 Meta",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR": {
        "tier": "Tier-13 DN-RV",
        "min_clusters": 15,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "deribit"),
    },
    "T15C_ISOLATED_NHL_SHARP_MAKER": {
        "tier": "Tier-15 Colab-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "espn"),
    },
    "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER": {
        "tier": "Tier-16 Macro-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER": {
        "tier": "Tier-15 Colab-Options-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T15E_ISOLATED_SOCCER_ML_SHARP_MAKER": {
        "tier": "Tier-15 Colab-Soccer-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "espn"),
    },
    "T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER": {
        "tier": "Tier-15 Colab-Equity-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER": {
        "tier": "Tier-17 Deribit-Equiv-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T17C_KALSHI_CDF_AND_FED_RATES_MAKER": {
        "tier": "Tier-17 Deribit-Equiv-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER": {
        "tier": "Tier-17 Deribit-Equiv-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core",),
    },
    "T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER": {
        "tier": "Tier-17 Deribit-Equiv-RV",
        "min_clusters": 20,
        "sample_unit": "clusters",
        "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
        "require_bss": True,
        "min_bss": DEFAULT_MIN_BSS_R2,
        "require_zero_losses": False,
        "retired_structural": False,
        "required_feeds": ("core", "deribit"),
    },
    # PCL-077 Wave-6 + PCL-091/092/095/134/137 Pure-R0 Riskless Arbitrage Shadow Expansion (40 tracks: R0_01..R0_40)
    **{
        _r0_tid: {
            "tier": "Tier-1 R0",
            "min_clusters": S4A_GRAD_MIN_EVENTS,
            "sample_unit": "clusters",
            "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
            "require_bss": False,
            "min_bss": 0.0,
            "require_zero_losses": True,
            "retired_structural": False,
            "required_feeds": R0_TRACK_REQUIRED_FEEDS.get(_r0_tid, ("core",)),
        }
        for _r0_tid in R0_TOURNAMENT_TRACK_IDS
    },
}

_LEGACY_CRYPTO_CLUSTER_RE = re.compile(r"^CRYPTO_IV:([A-Za-z0-9]+):(\d+)$")
_ISO_DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9._@-]+$")
_SAFE_POSIX_PATH_RE = re.compile(r"^[A-Za-z0-9_./-]+$")
_SENSITIVE_ENV_TOKENS = ("PRIVATE_KEY", "SECRET", "PASSPHRASE", "MNEMONIC", "EXECUTION_LIVE_CONFIRMED")


class ScorecardIsolationError(RuntimeError):
    """Raised on unsafe write targets or invalid remote arguments."""


def strip_sensitive_env_inplace() -> int:
    removed = 0
    for k in list(os.environ.keys()):
        ku = k.upper()
        if ku.startswith(("POLY_", "POLYGON_", "HYPERLIQUID_")) or any(t in ku for t in _SENSITIVE_ENV_TOKENS):
            os.environ.pop(k, None)
            removed += 1
    os.environ["PAA_SIGNING_DISABLED"] = "1"
    return removed


def assert_safe_report_output_path(path: Path) -> None:
    rp = Path(path).resolve()
    blocked_roots = (
        (REPO_ROOT / "data" / "polymarket").resolve(),
        (REPO_ROOT / "config").resolve(),
        (REPO_ROOT / "src").resolve(),
    )
    for root in blocked_roots:
        try:
            rp.relative_to(root)
            raise ScorecardIsolationError(f"Blocked write inside protected path: {rp}")
        except ValueError:
            continue


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        v = float(val)
        return v if math.isfinite(v) else float(default)
    except (TypeError, ValueError):
        return float(default)


def _sf_opt(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        v = float(val)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _si(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return int(default)
    try:
        v = float(val)
        return int(v) if math.isfinite(v) else int(default)
    except (TypeError, ValueError):
        return int(default)


def _utc_iso(ts: Optional[float]) -> str:
    if ts is None or not math.isfinite(ts) or ts <= 0.0:
        return "UNKNOWN"
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _extract_utc_date(rec: Mapping[str, Any]) -> Optional[str]:
    for key in ("expiry_date_tag", "closed_utc", "opened_utc"):
        raw = str(rec.get(key) or "").strip()
        m = _ISO_DATE_PREFIX_RE.match(raw)
        if m:
            return m.group(1)
    for ts_key in ("closed_ts", "opened_ts"):
        ts = _sf_opt(rec.get(ts_key))
        if ts is not None and ts > 0.0:
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
    return None


def resolve_cluster_key(
    rec: Mapping[str, Any],
    idx: int,
    *,
    normalize_legacy_crypto: bool = True,
) -> Tuple[str, str, bool]:
    """
    Returns `(canonical_cluster_id, raw_cluster_id, was_legacy_normalized)`.
    Priority: `cluster_id` -> `factor_key` -> `market_id` -> `event_id` -> `UNCLUSTERED:<idx>`.
    Legacy `CRYPTO_IV:<ASSET>:<market_id>` entries (predating expiry-date clustering) are
    canonicalized to `CRYPTO_IV:<ASSET>:<YYYY-MM-DD>` when a valid date is available so
    same-day same-asset strikes are never overcounted as independent clusters.
    """
    raw_cid = str(rec.get("cluster_id") or "").strip()
    if raw_cid:
        if normalize_legacy_crypto:
            m = _LEGACY_CRYPTO_CLUSTER_RE.match(raw_cid)
            if m:
                asset = m.group(1).upper()
                d_tag = _extract_utc_date(rec)
                if d_tag:
                    return f"CRYPTO_IV:{asset}:{d_tag}", raw_cid, True
        return raw_cid, raw_cid, False

    for fallback_key in ("factor_key", "market_id", "event_id"):
        val = str(rec.get(fallback_key) or "").strip()
        if val:
            return val, val, False
    syn = f"UNCLUSTERED:{idx}"
    return syn, syn, False


def resolve_trade_pnls(rec: Mapping[str, Any]) -> Tuple[Optional[float], Optional[float], bool]:
    """
    Returns `(pnl_1x, pnl_15x, estimated_15x)` for a closed trade record.
    Uses recorded `realized_pnl_15x_usd` whenever finite; otherwise falls back to
    recomputing from `entry_px_15x` / `entry_px + 0.005` or a conservative penalty.
    """
    pnl_1x = _sf_opt(rec.get("realized_pnl_usd"))
    if pnl_1x is None:
        return None, None, False

    pnl_15x = _sf_opt(rec.get("realized_pnl_15x_usd"))
    if pnl_15x is not None:
        return round(pnl_1x, 6), round(pnl_15x, 6), False

    notional = _sf_opt(rec.get("notional_usd"))
    outcome = _sf_opt(rec.get("outcome"))
    px_15x = _sf_opt(rec.get("entry_px_15x"))
    px_1x = _sf_opt(rec.get("entry_px"))

    if notional is not None and notional > 0.0 and outcome is not None and 0.0 <= outcome <= 1.0:
        if px_15x is not None and 0.0 < px_15x < 1.0:
            est = (notional / px_15x) * outcome - notional
            return round(pnl_1x, 6), round(est, 6), True
        if px_1x is not None and 0.0 < px_1x < 1.0:
            stressed_px = min(0.999, px_1x + 0.005)
            est = (notional / stressed_px) * outcome - notional
            return round(pnl_1x, 6), round(est, 6), True

    # Conservative fallback when price/notional metadata is absent
    est = pnl_1x * 0.85 if pnl_1x > 0.0 else pnl_1x * 1.15
    return round(pnl_1x, 6), round(est, 6), True


def compute_max_drawdown(pnls: Sequence[float]) -> float:
    """Peak-to-trough drawdown from initial equity 0.0 over chronologically ordered PnLs."""
    cum = 0.0
    peak = 0.0
    max_dd = 0.0
    for val in pnls:
        v = _sf(val, 0.0)
        cum += v
        if cum > peak:
            peak = cum
        dd = peak - cum
        if dd > max_dd:
            max_dd = dd
    return round(max_dd, 4)


def compute_profit_factor(pnls: Sequence[float], *, cap: float = 99.0) -> Tuple[float, float, float, bool]:
    """Returns `(profit_factor_capped, gross_win, gross_loss, is_infinite_pf)`."""
    gw = 0.0
    gl = 0.0
    for val in pnls:
        v = _sf(val, 0.0)
        if v > 1e-9:
            gw += v
        elif v < -1e-9:
            gl += abs(v)
    if gl > 1e-9:
        return round(min(cap, gw / gl), 3), round(gw, 4), round(gl, 4), False
    if gw > 1e-9:
        return float(cap), round(gw, 4), 0.0, True
    return 0.0, 0.0, 0.0, False


def compute_brier_skill_score(rows: Sequence[Tuple[float, float, float]]) -> Optional[float]:
    """`BSS = 1 - BS_model / BS_market` over `(p_model, p_market_entry, outcome_0_1)` rows."""
    if not rows:
        return None
    bs_m = sum((pm - y) ** 2 for pm, _, y in rows) / len(rows)
    bs_ref = sum((pk - y) ** 2 for _, pk, y in rows) / len(rows)
    if bs_ref <= 1e-9:
        return 0.0
    return round(1.0 - (bs_m / bs_ref), 4)


def _derive_track_seed(base_seed: int, track_id: str) -> int:
    digest = hashlib.sha256(f"{int(base_seed)}:{track_id}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def stationary_cluster_bootstrap_ci(
    cluster_pnls_1x: Sequence[float],
    cluster_pnls_15x: Sequence[float],
    *,
    n_boot: int = DEFAULT_BOOTSTRAP_SAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    avg_block_len: Optional[float] = None,
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """
    Deterministic paired Politis-Romano (1994) stationary block bootstrap at the
    chronologically ordered independent-cluster level.

    Shares identical resampled index paths across 1x and 1.5x net PnL series so
    paired 1x vs 1.5x comparisons have zero relative Monte Carlo jitter. When
    `avg_block_len == 1.0`, this reduces identically to i.i.d. cluster bootstrap.
    """
    vals_1x = [float(v) for v in cluster_pnls_1x]
    vals_15x = [float(v) for v in cluster_pnls_15x]
    m = len(vals_1x)
    if m != len(vals_15x):
        raise ValueError("cluster_pnls_1x and cluster_pnls_15x must have equal length")

    if m < 2:
        return {
            "available": False,
            "method": "stationary_cluster_bootstrap",
            "n_clusters": m,
            "n_boot": int(n_boot),
            "seed": int(seed),
            "avg_block_len": 1.0,
            "alpha": float(alpha),
            "total_1x_lo_usd": None,
            "total_1x_hi_usd": None,
            "mean_1x_lo_usd": None,
            "mean_1x_hi_usd": None,
            "total_15x_lo_usd": None,
            "total_15x_hi_usd": None,
            "mean_15x_lo_usd": None,
            "mean_15x_hi_usd": None,
            "p_positive_1x": None,
            "p_positive_15x": None,
        }

    b_count = max(200, int(n_boot))
    if avg_block_len is not None:
        eff_block = max(1.0, min(float(m), float(avg_block_len)))
    else:
        eff_block = 1.0 if m < 4 else round(min(5.0, float(m) ** (1.0 / 3.0)), 3)
    p_new = min(1.0, max(1e-6, 1.0 / eff_block))

    rng = random.Random(int(seed))
    totals_1x: List[float] = []
    totals_15x: List[float] = []
    pos_1x = 0
    pos_15x = 0

    for _ in range(b_count):
        idx = rng.randrange(m)
        s1 = 0.0
        s15 = 0.0
        for step in range(m):
            if step > 0:
                if p_new >= 1.0 or rng.random() < p_new:
                    idx = rng.randrange(m)
                else:
                    idx = (idx + 1) % m
            s1 += vals_1x[idx]
            s15 += vals_15x[idx]
        totals_1x.append(s1)
        totals_15x.append(s15)
        if s1 > 0.0:
            pos_1x += 1
        if s15 > 0.0:
            pos_15x += 1

    totals_1x.sort()
    totals_15x.sort()
    half_a = max(1e-6, min(0.49, float(alpha) / 2.0))
    lo_i = max(0, min(b_count - 1, int(math.floor(half_a * (b_count - 1)))))
    hi_i = max(0, min(b_count - 1, int(math.ceil((1.0 - half_a) * (b_count - 1)))))

    t1_lo, t1_hi = totals_1x[lo_i], totals_1x[hi_i]
    t15_lo, t15_hi = totals_15x[lo_i], totals_15x[hi_i]

    return {
        "available": True,
        "method": "stationary_cluster_bootstrap",
        "n_clusters": m,
        "n_boot": b_count,
        "seed": int(seed),
        "avg_block_len": round(eff_block, 3),
        "alpha": float(alpha),
        "total_1x_lo_usd": round(t1_lo, 4),
        "total_1x_hi_usd": round(t1_hi, 4),
        "mean_1x_lo_usd": round(t1_lo / m, 5),
        "mean_1x_hi_usd": round(t1_hi / m, 5),
        "total_15x_lo_usd": round(t15_lo, 4),
        "total_15x_hi_usd": round(t15_hi, 4),
        "mean_15x_lo_usd": round(t15_lo / m, 5),
        "mean_15x_hi_usd": round(t15_hi / m, 5),
        "p_positive_1x": round(pos_1x / b_count, 4),
        "p_positive_15x": round(pos_15x / b_count, 4),
    }


def evaluate_feed_health(
    state: Mapping[str, Any],
    *,
    now_ts: float,
    max_stale_sec: float = DEFAULT_MAX_STALE_SEC,
    min_book_fetch_ratio: float = DEFAULT_MIN_BOOK_FETCH_RATIO,
) -> Dict[str, Any]:
    """Evaluates daemon freshness plus global & per-feed telemetry health."""
    updated_ts = _sf_opt(state.get("updated_ts"))
    updated_age_sec: Optional[float] = None
    stale = True
    if updated_ts is not None and updated_ts > 0.0:
        updated_age_sec = round(max(0.0, float(now_ts) - updated_ts), 1)
        stale = updated_age_sec > float(max_stale_sec)

    fh = state.get("feed_health")
    fh_map = fh if isinstance(fh, Mapping) else {}
    core_issues: List[str] = []

    if updated_age_sec is None:
        core_issues.append("MISSING_UPDATED_TS")
    elif stale:
        core_issues.append(f"STALE_STATE({updated_age_sec:.0f}s>{max_stale_sec:.0f}s)")

    if not fh_map:
        core_issues.append("MISSING_FEED_HEALTH")

    events_total = _si(fh_map.get("events_total"), 0)
    books_req = _si(fh_map.get("books_requested"), 0)
    books_fetched = _si(fh_map.get("books_fetched"), 0)
    book_ratio = round(books_fetched / books_req, 4) if books_req > 0 else 0.0

    if fh_map:
        if events_total <= 0:
            core_issues.append("EVENTS_TOTAL_ZERO")
        if books_req <= 0 or books_fetched <= 0:
            core_issues.append("CLOB_BOOKS_EMPTY")
        elif book_ratio < float(min_book_fetch_ratio):
            core_issues.append(f"CLOB_FETCH_RATIO_LOW({book_ratio:.2f}<{min_book_fetch_ratio:.2f})")

    deribit_ccys = fh_map.get("deribit_ccys") if isinstance(fh_map.get("deribit_ccys"), Sequence) and not isinstance(fh_map.get("deribit_ccys"), (str, bytes)) else []
    espn_games = _si(fh_map.get("espn_games"), 0)
    xtracker_windows = _si(fh_map.get("xtracker_windows"), 0)
    hrrr_stations = _si(fh_map.get("hrrr_stations"), 0)
    reward_pools = _si(fh_map.get("reward_pools"), 0)

    raw_paused = fh_map.get("paused_tracks")
    if raw_paused is None:
        raw_paused = state.get("paused_tracks")
    if isinstance(raw_paused, Sequence) and not isinstance(raw_paused, (str, bytes)):
        paused_set = {str(x).strip() for x in raw_paused if str(x).strip()} & set(PAUSED_LIVE_SHADOW_TRACKS)
    else:
        paused_set = set(PAUSED_LIVE_SHADOW_TRACKS)

    active_required_feeds = {"core"}
    for _tid, _sp in TRACK_SPECS.items():
        if _tid in paused_set or bool(_sp.get("retired_structural")):
            continue
        for _fk in (_sp.get("required_feeds") or ()):
            active_required_feeds.add(str(_fk))

    feeds_ok = {
        "core": len(core_issues) == 0,
        "espn": espn_games > 0,
        "deribit": len(deribit_ccys) >= 1,
        "xtracker": xtracker_windows > 0,
        "hrrr": hrrr_stations > 0,
        "reward_pools": reward_pools > 0,
    }
    pruned_feeds = sorted(fk for fk in feeds_ok.keys() if fk not in active_required_feeds)
    feed_issues = {
        "core": list(core_issues),
        "espn": [] if feeds_ok["espn"] else ["ESPN_GAMES_ZERO"],
        "deribit": [] if feeds_ok["deribit"] else ["DERIBIT_CCYS_EMPTY"],
        "xtracker": [] if feeds_ok["xtracker"] else ["XTRACKER_WINDOWS_ZERO"],
        "hrrr": [] if feeds_ok["hrrr"] else ["HRRR_STATIONS_ZERO"],
        "reward_pools": [] if feeds_ok["reward_pools"] else ["REWARD_POOLS_ZERO"],
    }
    active_feeds_ok = all(feeds_ok[fk] for fk in sorted(active_required_feeds) if fk in feeds_ok)

    return {
        "ok": active_feeds_ok,
        "core_ok": feeds_ok["core"],
        "stale": stale,
        "updated_age_sec": updated_age_sec,
        "max_stale_sec": float(max_stale_sec),
        "book_fetch_ratio": book_ratio,
        "events_total": events_total,
        "books_fetched": books_fetched,
        "books_requested": books_req,
        "feeds_ok": feeds_ok,
        "active_required_feeds": sorted(active_required_feeds),
        "pruned_feeds": pruned_feeds,
        "paused_tracks": sorted(paused_set),
        "feed_issues": feed_issues,
        "raw": dict(fh_map),
    }


REGIME_MIN_OPEN_SPAN_HOURS: float = 48.0
_EULER_MASCHERONI: float = 0.5772156649015329


def _std_norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))


def _std_norm_ppf(p: float) -> float:
    """Acklam's rational approximation to inverse standard normal CDF (max err < 1.15e-9)."""
    pf = max(1e-12, min(1.0 - 1e-12, float(p)))
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    p_low = 0.02425
    p_high = 1.0 - p_low
    if pf < p_low:
        q = math.sqrt(-2.0 * math.log(pf))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if pf <= p_high:
        q = pf - 0.5
        r = q * q
        return (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    q = math.sqrt(-2.0 * math.log(1.0 - pf))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    )


def compute_regime_split_holdout(
    clusters: Sequence[Mapping[str, Any]],
    *,
    min_clusters: int = 4,
    min_open_span_hours: float = REGIME_MIN_OPEN_SPAN_HOURS,
) -> Dict[str, Any]:
    """
    Chronological 50/50 out-of-sample regime-split holdout (`PCL-095`):
      - Orders independent clusters by earliest **`min_opened_ts`** (fallback `max_closed_ts`),
        NOT `max_closed_ts`, so staggered-expiry trades opened during one crash burst
        (e.g. `T4C` Dec 2–4) cannot bleed into both halves!
      - Requires `>= min_clusters` (default `4`) to evaluate (`available=False` -> `PENDING`).
      - Passes iff BOTH `first_half_15x_usd > 0` AND `second_half_15x_usd > 0`.
      - Flags `single_regime_burst_warning=True` when `>= min_clusters` clusters all have positive
        `min_opened_ts` spanning strictly less than `min_open_span_hours` (`48h`).
    """
    items = [c for c in (clusters or ()) if isinstance(c, Mapping)]
    n = len(items)
    if n < max(2, int(min_clusters)):
        return {
            "available": False,
            "n_clusters": n,
            "first_half_n": 0,
            "second_half_n": 0,
            "first_half_15x_usd": None,
            "second_half_15x_usd": None,
            "both_halves_positive": False,
            "opened_span_hours": 0.0,
            "single_regime_burst_warning": False,
        }

    def _sort_key(c: Mapping[str, Any]) -> Tuple[float, float, str]:
        o_ts = _sf(c.get("min_opened_ts"), 0.0)
        c_ts = _sf(c.get("max_closed_ts"), 0.0)
        primary = o_ts if o_ts > 0.0 else c_ts
        return (primary, c_ts, str(c.get("cluster_id") or ""))

    ordered = sorted(items, key=_sort_key)
    mid = n // 2
    first = ordered[:mid]
    second = ordered[mid:]
    p1 = round(sum(_sf(c.get("pnl_15x"), 0.0) for c in first), 4)
    p2 = round(sum(_sf(c.get("pnl_15x"), 0.0) for c in second), 4)
    open_ts_vals = [_sf(c.get("min_opened_ts"), 0.0) for c in ordered if _sf(c.get("min_opened_ts"), 0.0) > 0.0]
    if len(open_ts_vals) >= 2:
        span_h = round(max(0.0, (max(open_ts_vals) - min(open_ts_vals)) / 3600.0), 2)
        burst_warn = span_h < float(min_open_span_hours)
    else:
        span_h = 0.0
        burst_warn = False
    return {
        "available": True,
        "n_clusters": n,
        "first_half_n": len(first),
        "second_half_n": len(second),
        "first_half_15x_usd": p1,
        "second_half_15x_usd": p2,
        "both_halves_positive": bool(p1 > 0.0 and p2 > 0.0),
        "opened_span_hours": span_h,
        "single_regime_burst_warning": bool(burst_warn),
    }


def _expected_max_sr(n_trials: int, sr_var: float) -> float:
    """Bailey & López de Prado (2014) expected maximum Sharpe across `M` independent trials."""
    m = max(1, int(n_trials))
    v = max(0.0, float(sr_var))
    if m <= 1 or v <= 0.0:
        return 0.0
    z1 = _std_norm_ppf(1.0 - 1.0 / float(m))
    z2 = _std_norm_ppf(1.0 - 1.0 / (float(m) * math.e))
    return math.sqrt(v) * ((1.0 - _EULER_MASCHERONI) * z1 + _EULER_MASCHERONI * z2)


def _dsr_from_moments(
    sr: float,
    n: int,
    skew: float,
    kurt: float,
    n_trials: int,
    sr_var: float,
) -> Tuple[float, float, float]:
    sr0 = _expected_max_sr(n_trials, sr_var)
    rad = max(0.05, 1.0 - skew * sr + 0.25 * (kurt - 1.0) * sr * sr)
    z_dsr = ((sr - sr0) * math.sqrt(max(1.0, float(n - 1)))) / math.sqrt(rad)
    z_dsr = max(-12.0, min(12.0, z_dsr))
    return (round(sr0, 5), round(z_dsr, 4), round(_std_norm_cdf(z_dsr), 5))


def _one_sided_t_pvalue(t_stat: float, df: int) -> float:
    """Conservative Wallace/Peizer-Pratt Student-t one-sided upper-tail p-value (`H0: mean <= 0`)."""
    t = float(t_stat)
    d = max(1.0, float(df))
    if not math.isfinite(t):
        return 0.0 if t > 0 else 1.0
    if abs(t) < 1e-12:
        return 0.5
    sign = 1.0 if t >= 0.0 else -1.0
    ta = abs(t)
    # Exact df=1 Cauchy & df=2 closed form; accurate Wallace transform for df >= 3
    if df <= 1:
        p_upper = 0.5 - math.atan(ta) / math.pi
    elif df == 2:
        p_upper = 0.5 * (1.0 - ta / math.sqrt(ta * ta + 2.0))
    else:
        z_eff = math.sqrt(d * math.log1p((ta * ta) / d)) * (1.0 - 1.0 / (4.0 * d))
        p_upper = 1.0 - _std_norm_cdf(z_eff)
    return max(1e-12, min(1.0, p_upper if sign > 0 else (1.0 - p_upper)))


def compute_deflated_sharpe_ratio(
    cluster_pnls: Sequence[float],
    *,
    n_trials: int = 1,
    cross_trial_sr_var: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Bailey & López de Prado (2014) **Deflated Sharpe Ratio (`DSR`)** on independent cluster
    1.5x-stressed PnLs, correcting for non-normal skewness/kurtosis and `M = n_trials` selection bias.
    """
    vals = [_sf(v, float("nan")) for v in (cluster_pnls or ())]
    vals = [v for v in vals if math.isfinite(v)]
    n = len(vals)
    m = max(1, int(n_trials))
    if n < 4:
        return {
            "available": False,
            "n_clusters": n,
            "n_trials": m,
            "sample_sr_15x": None,
            "skew_15x": None,
            "kurt_15x": None,
            "sr_var_used": None,
            "sr0_benchmark": None,
            "dsr_z": None,
            "dsr_prob": None,
            "dsr_pass_95": False,
            "t_stat_15x": None,
            "bh_p_value": None,
            "bh_threshold": None,
            "bh_rank": None,
            "bh_fdr_pass": False,
            "zero_variance": False,
        }
    mean_x = sum(vals) / float(n)
    var_x = sum((v - mean_x) ** 2 for v in vals) / float(n - 1)
    null_sr_var = 1.0 / float(max(1, n - 1))
    sr_var = max(null_sr_var, float(cross_trial_sr_var)) if cross_trial_sr_var is not None else null_sr_var
    if var_x <= 1e-12:
        sr = 8.0 if mean_x > 1e-12 else (-8.0 if mean_x < -1e-12 else 0.0)
        skew = 0.0
        kurt = 3.0
        zero_var = True
    else:
        sd = math.sqrt(var_x)
        sr = max(-10.0, min(10.0, mean_x / sd))
        z_scores = [(v - mean_x) / sd for v in vals]
        skew = max(-5.0, min(5.0, sum(z ** 3 for z in z_scores) / float(n)))
        kurt = max(1.0, min(20.0, sum(z ** 4 for z in z_scores) / float(n)))
        zero_var = False

    sr0, z_dsr, dsr_prob = _dsr_from_moments(sr, n, skew, kurt, m, sr_var)
    t_stat = max(-50.0, min(50.0, sr * math.sqrt(float(n))))
    p_val = _one_sided_t_pvalue(t_stat, n - 1)
    return {
        "available": True,
        "n_clusters": n,
        "n_trials": m,
        "sample_sr_15x": round(sr, 5),
        "skew_15x": round(skew, 4),
        "kurt_15x": round(kurt, 4),
        "sr_var_used": round(sr_var, 6),
        "sr0_benchmark": sr0,
        "dsr_z": z_dsr,
        "dsr_prob": dsr_prob,
        "dsr_pass_95": bool(dsr_prob >= 0.95),
        "t_stat_15x": round(t_stat, 4),
        "bh_p_value": round(p_val, 8),
        "bh_threshold": None,
        "bh_rank": None,
        "bh_fdr_pass": False,
        "zero_variance": zero_var,
    }


def apply_multiple_testing_controls(
    tracks_out: Dict[str, Dict[str, Any]],
    *,
    n_trials: int,
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """
    Updates every track's `multiple_testing` block in-place with:
      1. Cross-track empirical SR variance floor for **Bailey-LdP DSR** (`n_trials = M` tracks).
      2. **Benjamini-Hochberg FDR** step-up control (`alpha = 0.05`, denominator `max(n_trials, eligible)`).
    Returns a compact `multiple_testing_summary` dict for top-level scorecard reporting.
    """
    m = max(1, int(n_trials), len(tracks_out))
    a = max(1e-6, min(0.5, float(alpha)))
    eligible_srs: List[float] = []
    eligible_rows: List[Tuple[float, str, Dict[str, Any]]] = []
    for tid, tdoc in tracks_out.items():
        if not isinstance(tdoc, dict):
            continue
        mt = tdoc.get("multiple_testing")
        if not isinstance(mt, dict) or not mt.get("available"):
            continue
        sr_v = mt.get("sample_sr_15x")
        p_v = mt.get("bh_p_value")
        if sr_v is not None and math.isfinite(float(sr_v)):
            eligible_srs.append(float(sr_v))
        if p_v is not None and math.isfinite(float(p_v)):
            eligible_rows.append((float(p_v), str(tid), mt))

    emp_sr_var: Optional[float] = None
    if len(eligible_srs) >= 4:
        mu_sr = sum(eligible_srs) / float(len(eligible_srs))
        emp_sr_var = sum((x - mu_sr) ** 2 for x in eligible_srs) / float(len(eligible_srs) - 1)

    dsr_pass_tracks: List[str] = []
    for tid, tdoc in tracks_out.items():
        if not isinstance(tdoc, dict):
            continue
        mt = tdoc.get("multiple_testing")
        if not isinstance(mt, dict) or not mt.get("available"):
            continue
        n_c = max(4, _si(mt.get("n_clusters"), 4))
        null_var = 1.0 / float(max(1, n_c - 1))
        var_use = max(null_var, emp_sr_var) if emp_sr_var is not None else null_var
        sr0, z_dsr, dsr_prob = _dsr_from_moments(
            float(mt["sample_sr_15x"]),
            n_c,
            float(mt.get("skew_15x") or 0.0),
            float(mt.get("kurt_15x") or 3.0),
            m,
            var_use,
        )
        mt["n_trials"] = m
        mt["sr_var_used"] = round(var_use, 6)
        mt["sr0_benchmark"] = sr0
        mt["dsr_z"] = z_dsr
        mt["dsr_prob"] = dsr_prob
        mt["dsr_pass_95"] = bool(dsr_prob >= 0.95)
        if mt["dsr_pass_95"]:
            dsr_pass_tracks.append(str(tid))

    eligible_rows.sort(key=lambda r: (r[0], r[1]))
    max_pass_rank = 0
    for rank, (pval, _tid, mt) in enumerate(eligible_rows, start=1):
        thr = (float(rank) / float(m)) * a
        mt["bh_rank"] = rank
        mt["bh_threshold"] = round(thr, 8)
        mt["bh_fdr_pass"] = False
        if pval <= thr + 1e-12:
            max_pass_rank = rank
    bh_pass_tracks: List[str] = []
    for rank, (_pval, tid, mt) in enumerate(eligible_rows, start=1):
        if rank <= max_pass_rank:
            mt["bh_fdr_pass"] = True
            bh_pass_tracks.append(tid)

    return {
        "n_trials": m,
        "alpha_fdr": a,
        "eligible_tracks_n": len(eligible_rows),
        "empirical_sr_var": round(emp_sr_var, 6) if emp_sr_var is not None else None,
        "dsr_pass_95_tracks": sorted(dsr_pass_tracks),
        "bh_fdr_pass_tracks": sorted(bh_pass_tracks),
    }


def build_canary_sizing_envelope(
    track_id: str,
    *,
    live_nav_usd: float,
    profit_factor_15x: float,
    worst_dd_pct_nav: float,
) -> Dict[str, Any]:
    """
    Computes a conservative Stage-1 capped live canary sizing envelope (`2.0%–3.0%` NAV
    per clip under the isolated `GRAD_TOURN` UTC daily loss circuit breaker).
    """
    nav = max(10.0, float(live_nav_usd))
    if worst_dd_pct_nav > 8.0:
        clip_pct = CANARY_MIN_CLIP_NAV_PCT
    elif worst_dd_pct_nav <= 5.0 and profit_factor_15x >= 1.75:
        clip_pct = CANARY_MAX_CLIP_NAV_PCT
    else:
        clip_pct = CANARY_DEFAULT_CLIP_NAV_PCT
    clip_pct = max(CANARY_MIN_CLIP_NAV_PCT, min(CANARY_MAX_CLIP_NAV_PCT, clip_pct))

    max_clip_usd = round(nav * clip_pct, 2)
    max_open_slots = CANARY_MAX_OPEN_SLOTS
    max_open_nav_pct = round(min(0.06, clip_pct * max_open_slots), 4)
    max_open_usd = round(nav * max_open_nav_pct, 2)
    daily_net_breaker_usd = round(min(CANARY_MAX_DAILY_NET_LOSS_CAP_USD, nav * 0.035), 2)
    daily_gross_breaker_usd = round(min(CANARY_MAX_DAILY_GROSS_LOSS_CAP_USD, nav * 0.055), 2)

    return {
        "track_id": track_id,
        "live_sleeve": BARBELL_TRACK_TO_LIVE_SLEEVE.get(track_id, ""),
        "stage": "STAGE_1_CAPPED_CANARY",
        "reference_live_nav_usd": round(nav, 2),
        "clip_nav_pct": round(clip_pct, 4),
        "max_clip_usd": max_clip_usd,
        "max_open_slots": max_open_slots,
        "max_open_nav_pct": max_open_nav_pct,
        "max_open_usd": max_open_usd,
        "correlated_factor_cap_nav_pct": 0.15,
        "utc_daily_loss_breaker": {
            "scope": "ISOLATED_GRAD_TOURN_UTC_DAILY",
            "max_daily_net_loss_usd": daily_net_breaker_usd,
            "max_daily_gross_loss_usd": daily_gross_breaker_usd,
            "max_daily_losses_per_sleeve": CANARY_MAX_DAILY_LOSSES_PER_SLEEVE,
            "pure_r0_impact": "NONE_ISOLATED",
        },
        "config_overlay_preview": {
            "riskless_boxes.enable_barbell_graduated_live": True,
            "riskless_boxes.barbell_graduated_tracks": [track_id],
            "riskless_boxes.barbell_track_nav_pct_overrides": {track_id: round(clip_pct, 4)},
        },
    }


def _count_collection(obj: Any) -> Tuple[int, bool]:
    if isinstance(obj, Mapping):
        return len(obj), False
    if isinstance(obj, list):
        return len(obj), False
    if obj is None:
        return 0, False
    return 0, True


def _parse_utc_iso_ts(raw: Optional[str]) -> float:
    s = str(raw or "").strip()
    if not s:
        return 0.0
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return float(dt.timestamp())
    except Exception:
        return 0.0


def classify_track_silence_ttl(
    *,
    track_id: str,
    raw_track: Mapping[str, Any],
    is_paused: bool,
    retired_structural: bool,
    elapsed_hours: float,
    started_ts: float = 0.0,
    updated_ts: float = 0.0,
    open_n: int = 0,
    resting_n: int = 0,
    closed_n: int = 0,
    signals_seen: int = 0,
    ttl_renewals: int = 0,
    soak_hours: float = DEFAULT_SILENCE_SOAK_HOURS,
    audit_hours: float = DEFAULT_SILENCE_AUDIT_HOURS,
    pause_hours: float = DEFAULT_SILENCE_PAUSE_HOURS,
) -> Dict[str, Any]:
    """
    PCL-112: Strictly additive advisory silence TTL classifier (NEVER alters graduation gates,
    verdicts, or `DSR` `n_trials = len(TRACK_IDS)`). Separates brand-new soaking tracks,
    signal-without-fill bottlenecks (`R0` funnel), parser-audit silence (`>=7d`), and Stage-5
    pause candidates (`>=14d`).
    """
    soak_h = max(0.0, float(soak_hours))
    audit_h = max(soak_h, float(audit_hours))
    pause_h = max(audit_h, float(pause_hours))

    eff_start_ts = float(started_ts) if started_ts > 0.0 else 0.0
    first_seen = _sf(raw_track.get("first_seen_ts"), 0.0)
    if first_seen > 0.0 and (updated_ts <= 0.0 or first_seen <= updated_ts):
        eff_start_ts = max(eff_start_ts, first_seen)
    else:
        intro_ts = _parse_utc_iso_ts(TRACK_INTRODUCED_UTC.get(track_id))
        if intro_ts > 0.0 and started_ts > 0.0 and started_ts < intro_ts <= updated_ts:
            eff_start_ts = intro_ts

    if eff_start_ts > 0.0 and updated_ts >= eff_start_ts:
        track_elapsed_h = (updated_ts - eff_start_ts) / 3600.0
    else:
        track_elapsed_h = max(0.0, float(elapsed_hours))

    last_act_ts = _sf(raw_track.get("last_activity_ts"), 0.0)
    raw_closed = raw_track.get("closed_trades")
    if isinstance(raw_closed, list):
        for c in raw_closed:
            if isinstance(c, Mapping) and not bool(c.get("shadow_experiment_only")):
                last_act_ts = max(last_act_ts, _sf(c.get("closed_ts"), 0.0), _sf(c.get("opened_ts"), 0.0))
    for coll_k in ("open_positions", "resting_quotes"):
        coll = raw_track.get(coll_k)
        if isinstance(coll, Mapping):
            for rec in coll.values():
                if isinstance(rec, Mapping) and not bool(rec.get("shadow_experiment_only")):
                    last_act_ts = max(last_act_ts, _sf(rec.get("opened_ts"), 0.0))

    if open_n > 0 or resting_n > 0:
        silent_h = 0.0
    elif last_act_ts > 0.0 and updated_ts >= last_act_ts:
        silent_h = (updated_ts - last_act_ts) / 3600.0
    else:
        silent_h = track_elapsed_h

    has_signal_activity = (signals_seen > 0) or (ttl_renewals > 0) or (resting_n > 0)
    if retired_structural:
        status = "RETIRED_STRUCTURAL"
        action = "RETIRED"
    elif is_paused:
        status = "PAUSED_DRAINING" if open_n > 0 else "PAUSED"
        action = "KEEP_PAUSED"
    elif open_n > 0:
        status = "ACTIVE"
        action = "NONE"
    elif closed_n > 0:
        if silent_h >= pause_h:
            status = "STALE_PAUSE_CANDIDATE"
            action = "PAUSE_TRACK_STAGE5"
        elif silent_h >= audit_h:
            status = "STALE_AUDIT"
            action = "AUDIT_PARSER_STAGE3"
        else:
            status = "ACTIVE"
            action = "NONE"
    elif has_signal_activity:
        if track_elapsed_h >= audit_h:
            status = "SIGNALS_NO_FILLS_AUDIT"
            action = "CHECK_FILL_MODEL_OR_LIQUIDITY"
        else:
            status = "SIGNALS_NO_FILLS"
            action = "NONE"
    else:
        if silent_h >= pause_h:
            status = "PAUSE_CANDIDATE"
            action = "PAUSE_TRACK_STAGE5"
        elif silent_h >= audit_h:
            status = "AUDIT_PARSER"
            action = "AUDIT_PARSER_STAGE3"
        elif track_elapsed_h < soak_h:
            status = "SOAKING"
            action = "WAIT_SOAK"
        else:
            status = "OK_QUIET"
            action = "NONE"

    return {
        "status": status,
        "recommended_ttl_action": action,
        "track_elapsed_hours": round(track_elapsed_h, 2),
        "track_elapsed_days": round(track_elapsed_h / 24.0, 2),
        "silent_hours": round(silent_h, 2),
        "silent_days": round(silent_h / 24.0, 2),
        "last_activity_ts": round(last_act_ts, 3) if last_act_ts > 0.0 else None,
        "last_activity_utc": _utc_iso(last_act_ts) if last_act_ts > 0.0 else None,
        "soak_hours": round(soak_h, 1),
        "audit_hours": round(audit_h, 1),
        "pause_hours": round(pause_h, 1),
        "is_paused": bool(is_paused),
        "dsr_counted": True,
    }


def evaluate_track(
    track_id: str,
    raw_track: Any,
    *,
    elapsed_hours: float,
    virtual_nav_usd: float,
    feed_eval: Mapping[str, Any],
    min_elapsed_hours: float = DEFAULT_MIN_ELAPSED_HOURS,
    min_clusters_override: Optional[int] = None,
    max_drawdown_pct_nav: float = DEFAULT_MAX_DRAWDOWN_PCT_NAV,
    n_boot: int = DEFAULT_BOOTSTRAP_SAMPLES,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    bootstrap_block_len: Optional[float] = None,
    normalize_legacy_crypto: bool = True,
    started_ts: float = 0.0,
    updated_ts: float = 0.0,
    silence_soak_hours: float = DEFAULT_SILENCE_SOAK_HOURS,
    silence_audit_hours: float = DEFAULT_SILENCE_AUDIT_HOURS,
    silence_pause_hours: float = DEFAULT_SILENCE_PAUSE_HOURS,
) -> Dict[str, Any]:
    """Evaluates a single Barbell track and returns complete metrics + gate checklist."""
    spec = TRACK_SPECS.get(
        track_id,
        {
            "tier": "Custom",
            "min_clusters": DEFAULT_GRAD_MIN_CLUSTERS,
            "sample_unit": "clusters",
            "min_pf": DEFAULT_MIN_PROFIT_FACTOR,
            "require_bss": True,
            "min_bss": DEFAULT_MIN_BSS_R2,
            "require_zero_losses": False,
            "retired_structural": False,
            "required_feeds": ("core",),
        },
    )

    warnings: List[str] = []
    if not isinstance(raw_track, Mapping):
        if raw_track is not None:
            warnings.append(f"MALFORMED_TRACK_OBJECT:{type(raw_track).__name__}")
        tr: Mapping[str, Any] = {}
    else:
        tr = raw_track

    raw_open = tr.get("open_positions")
    if isinstance(raw_open, Mapping):
        open_n = sum(1 for v in raw_open.values() if not (isinstance(v, Mapping) and bool(v.get("shadow_experiment_only"))))
        open_bad = False
    else:
        open_n, open_bad = _count_collection(raw_open)
    raw_rest = tr.get("resting_quotes")
    if isinstance(raw_rest, Mapping):
        resting_n = sum(1 for v in raw_rest.values() if not (isinstance(v, Mapping) and bool(v.get("shadow_experiment_only"))))
        rest_bad = False
    else:
        resting_n, rest_bad = _count_collection(raw_rest)
    if open_bad:
        warnings.append("MALFORMED_OPEN_POSITIONS")
    if rest_bad:
        warnings.append("MALFORMED_RESTING_QUOTES")

    raw_closed = tr.get("closed_trades")
    if raw_closed is None:
        closed_list: List[Any] = []
    elif isinstance(raw_closed, list):
        closed_list = [
            it for it in raw_closed
            if not (isinstance(it, Mapping) and bool(it.get("shadow_experiment_only")))
        ]
    else:
        closed_list = []
        warnings.append(f"MALFORMED_CLOSED_TRADES:{type(raw_closed).__name__}")

    # Parse and chronologically order valid closed trades
    parsed_trades: List[Dict[str, Any]] = []
    malformed_trades = 0
    archived_pre_repair_trades = 0
    _track_repair_epoch = float(SHADOW_REPAIR_EPOCH_TS_BY_TRACK.get(track_id, 0.0) or 0.0)
    _apply_track_epoch = bool(
        _track_repair_epoch > 0.0
        and float(started_ts) > 0.0
        and float(started_ts) < _track_repair_epoch <= float(updated_ts)
    )
    _apply_clv_fix_epoch = bool(
        float(started_ts) > 0.0
        and float(started_ts) < PCL157_SHADOW_REPAIR_EPOCH_TS <= float(updated_ts)
    )
    estimated_15x_count = 0
    legacy_collapsed_trades = 0
    raw_cluster_set = set()
    factor_set = set()
    market_set = set()
    market_counts: Dict[str, int] = {}
    s2_zero_fill_mtm_trades = 0

    for idx, item in enumerate(closed_list):
        if not isinstance(item, Mapping):
            malformed_trades += 1
            continue
        closed_ts = _sf(item.get("closed_ts"), 0.0)
        opened_ts = _sf(item.get("opened_ts"), 0.0)
        _trade_ref_ts = opened_ts if opened_ts > 0.0 else closed_ts
        if _apply_track_epoch and 0.0 < _trade_ref_ts < _track_repair_epoch:
            archived_pre_repair_trades += 1
            continue
        pnl_1x, pnl_15x, est_15x = resolve_trade_pnls(item)
        if pnl_1x is None or pnl_15x is None:
            malformed_trades += 1
            continue
        if est_15x:
            estimated_15x_count += 1
        cid, raw_cid, was_legacy = resolve_cluster_key(
            item, idx, normalize_legacy_crypto=normalize_legacy_crypto
        )
        if was_legacy:
            legacy_collapsed_trades += 1
        raw_cluster_set.add(raw_cid)
        fk = str(item.get("factor_key") or "").strip()
        if fk:
            factor_set.add(fk)
        raw_mid = str(item.get("market_id") or "").strip()
        if raw_mid:
            market_counts[raw_mid] = market_counts.get(raw_mid, 0) + 1
        mid = raw_mid or str(item.get("event_id") or "").strip()
        if mid:
            market_set.add(mid)
        if (
            track_id == "S2_NEGRISK_PRESPLIT_YES"
            and item.get("filled_legs") is not None
            and _si(item.get("filled_legs"), -1) == 0
            and abs(pnl_1x) > 1e-6
        ):
            s2_zero_fill_mtm_trades += 1

        _raw_clv_bps = _sf_opt(item.get("clv_bps"))
        if _apply_clv_fix_epoch:
            _rsn_item = str(item.get("exit_reason") or "")
            _ep_item = _sf_opt(item.get("entry_px"))
            if _raw_clv_bps is None and _ep_item is not None and 0.001 <= _ep_item <= 0.999 and _rsn_item.startswith(("EARLY_RECYCLE_", "TIME_RECYCLE_")):
                _ex_item = _sf_opt(item.get("clv_close_p_side"))
                if _ex_item is None:
                    _ex_item = _sf_opt(item.get("exit_px"))
                if _ex_item is not None and 0.005 <= _ex_item <= 0.995:
                    _raw_clv_bps = round((_ex_item - _ep_item) * 10000.0, 2)
            elif (
                _raw_clv_bps is not None
                and _sf(item.get("game_start_ts"), 0.0) <= 0.0
                and 0.0 < closed_ts < PCL157_SHADOW_REPAIR_EPOCH_TS
            ):
                # Exclude pre-PCL-157 T-15m terminal-collapse CLV stamps on non-sports binaries (or use +1h markout if recorded)
                _raw_clv_bps = _sf_opt(item.get("markout_1h_bps"))

        parsed_trades.append({
            "idx": idx,
            "cluster_id": cid,
            "raw_cluster_id": raw_cid,
            "pnl_1x": pnl_1x,
            "pnl_15x": pnl_15x,
            "closed_ts": closed_ts,
            "opened_ts": opened_ts,
            "veto_flagged": bool(item.get("veto_flagged")),
            "outcome": _sf_opt(item.get("outcome")),
            "p_model": _sf_opt(item.get("p_model")),
            "entry_px": _sf_opt(item.get("entry_px")),
            "clv_bps": _raw_clv_bps,
        })

    dup_market_extras = sum(cnt - 1 for cnt in market_counts.values() if cnt > 1)
    if archived_pre_repair_trades > 0:
        warnings.append(f"ARCHIVED_PRE_REPAIR_TRADES:{archived_pre_repair_trades}")
    if malformed_trades > 0:
        warnings.append(f"SKIPPED_MALFORMED_TRADES:{malformed_trades}")
    if estimated_15x_count > 0:
        warnings.append(f"ESTIMATED_15X_SLIPPAGE_TRADES:{estimated_15x_count}")
    if legacy_collapsed_trades > 0:
        warnings.append(f"LEGACY_CRYPTO_CLUSTERS_COLLAPSED:{len(raw_cluster_set)}raw->{len({r['cluster_id'] for r in parsed_trades})}true")
    if dup_market_extras > 0:
        warnings.append(f"DUPLICATE_MARKET_CLOSED_TRADES:{dup_market_extras}")
    if s2_zero_fill_mtm_trades > 0:
        warnings.append(f"S2_ZERO_FILL_MTM_TRADES:{s2_zero_fill_mtm_trades}")

    parsed_trades.sort(key=lambda r: (r["closed_ts"], r["opened_ts"], r["idx"]))

    # Trade-level tallies & cluster aggregation
    wins = 0
    losses = 0
    flats = 0
    veto_flagged_n = 0
    veto_flagged_pnl_1x = 0.0
    brier_rows: List[Tuple[float, float, float]] = []
    cluster_agg: Dict[str, Dict[str, Any]] = {}

    for rec in parsed_trades:
        p1 = rec["pnl_1x"]
        p15 = rec["pnl_15x"]
        if p1 > 1e-9:
            wins += 1
        elif p1 < -1e-9:
            losses += 1
        else:
            flats += 1
        if rec["veto_flagged"]:
            veto_flagged_n += 1
            veto_flagged_pnl_1x += p1
        if (
            rec["outcome"] in (0.0, 1.0)
            and rec["p_model"] is not None
            and rec["entry_px"] is not None
            and 0.0 <= rec["p_model"] <= 1.0
            and 0.0 <= rec["entry_px"] <= 1.0
        ):
            brier_rows.append((rec["p_model"], rec["entry_px"], rec["outcome"]))

        cid = rec["cluster_id"]
        slot = cluster_agg.get(cid)
        if slot is None:
            cluster_agg[cid] = {
                "cluster_id": cid,
                "pnl_1x": p1,
                "pnl_15x": p15,
                "n_trades": 1,
                "max_closed_ts": rec["closed_ts"],
                "min_opened_ts": rec["opened_ts"],
            }
        else:
            slot["pnl_1x"] += p1
            slot["pnl_15x"] += p15
            slot["n_trades"] += 1
            if rec["closed_ts"] > slot["max_closed_ts"]:
                slot["max_closed_ts"] = rec["closed_ts"]
            if rec["opened_ts"] > 0.0 and (slot["min_opened_ts"] <= 0.0 or rec["opened_ts"] < slot["min_opened_ts"]):
                slot["min_opened_ts"] = rec["opened_ts"]

    ordered_clusters = sorted(
        cluster_agg.values(),
        key=lambda c: (c["max_closed_ts"], c["min_opened_ts"], c["cluster_id"]),
    )
    trade_pnls_1x = [r["pnl_1x"] for r in parsed_trades]
    trade_pnls_15x = [r["pnl_15x"] for r in parsed_trades]
    cluster_pnls_1x = [round(c["pnl_1x"], 6) for c in ordered_clusters]
    cluster_pnls_15x = [round(c["pnl_15x"], 6) for c in ordered_clusters]

    n_trades = len(parsed_trades)
    n_clusters = len(ordered_clusters)
    win_rate_pct = round(100.0 * wins / (wins + losses), 2) if (wins + losses) > 0 else 0.0

    net_pnl_1x = round(sum(trade_pnls_1x), 4)
    net_pnl_15x = round(sum(trade_pnls_15x), 4)
    pf_1x, gw_1x, gl_1x, pf_1x_inf = compute_profit_factor(trade_pnls_1x)
    pf_15x, gw_15x, gl_15x, pf_15x_inf = compute_profit_factor(trade_pnls_15x)

    max_trade_dd_1x = compute_max_drawdown(trade_pnls_1x)
    max_trade_dd_15x = compute_max_drawdown(trade_pnls_15x)
    max_cluster_dd_1x = compute_max_drawdown(cluster_pnls_1x)
    max_cluster_dd_15x = compute_max_drawdown(cluster_pnls_15x)
    worst_dd_15x = round(max(max_trade_dd_15x, max_cluster_dd_15x), 4)
    eff_vnav = max(1.0, float(virtual_nav_usd))
    worst_dd_pct_nav = round(100.0 * worst_dd_15x / eff_vnav, 2)
    max_single_cluster_loss_15x = round(max((max(0.0, -v) for v in cluster_pnls_15x), default=0.0), 4)

    lbo_1x = round(net_pnl_1x - max(cluster_pnls_1x), 4) if n_clusters >= 2 else None
    lbo_15x = round(net_pnl_15x - max(cluster_pnls_15x), 4) if n_clusters >= 2 else None
    bss = compute_brier_skill_score(brier_rows)
    _clv_vals = [float(r["clv_bps"]) for r in parsed_trades if r.get("clv_bps") is not None]
    clv_n = len(_clv_vals)
    avg_clv_bps = round(sum(_clv_vals) / clv_n, 2) if clv_n > 0 else None

    # PCL-116: Additive live-parity Early-TP / Salvage mirror & open pre-kickoff CLV telemetry
    _open_clv_vals: List[float] = []
    _mirror_resting_n = 0
    if isinstance(tr.get("open_positions"), Mapping):
        for _op_v in tr["open_positions"].values():
            if not isinstance(_op_v, Mapping) or bool(_op_v.get("shadow_experiment_only")):
                continue
            _cbl = _sf_opt(_op_v.get("clv_bps_live"))
            if _cbl is not None:
                _open_clv_vals.append(_cbl)
            if isinstance(_op_v.get("_mirror_exit_quote"), Mapping):
                _mirror_resting_n += 1
    open_clv_n = len(_open_clv_vals)
    avg_open_clv_bps = round(sum(_open_clv_vals) / open_clv_n, 2) if open_clv_n > 0 else None
    _mirror_rows = tr.get("live_parity_mirror_closed") if isinstance(tr.get("live_parity_mirror_closed"), list) else []
    _m_pnls_1x = [_sf(r.get("mirror_pnl_usd"), 0.0) for r in _mirror_rows if isinstance(r, Mapping)]
    _m_pnls_15x = [_sf(r.get("mirror_pnl_15x_usd"), 0.0) for r in _mirror_rows if isinstance(r, Mapping)]
    _m_wins = sum(1 for v in _m_pnls_1x if v > 0.0)
    _m_losses = sum(1 for v in _m_pnls_1x if v < 0.0)
    live_parity_mirror = {
        "exits": len(_m_pnls_1x),
        "wins": _m_wins,
        "losses": _m_losses,
        "resting_exit_quotes": _mirror_resting_n,
        "net_pnl_1x_usd": round(sum(_m_pnls_1x), 4),
        "net_pnl_15x_usd": round(sum(_m_pnls_15x), 4),
        "open_clv_n": open_clv_n,
        "avg_open_clv_bps": avg_open_clv_bps,
    }

    # PCL-095: Regime-Split Holdout (ordered by earliest `opened_ts` so staggered-expiry
    # single-crash cohorts like Dec 2-4 stay in the same half!) & Deflated Sharpe diagnostics.
    regime_split = compute_regime_split_holdout(list(cluster_agg.values()))
    if regime_split["single_regime_burst_warning"]:
        warnings.append(
            f"SINGLE_REGIME_OPEN_BURST:{regime_split['opened_span_hours']:.1f}h<{REGIME_MIN_OPEN_SPAN_HOURS:.0f}h"
        )
    dsr_info = compute_deflated_sharpe_ratio(cluster_pnls_15x, n_trials=max(1, len(TRACK_IDS)))

    track_seed = _derive_track_seed(bootstrap_seed, track_id)
    boot = stationary_cluster_bootstrap_ci(
        cluster_pnls_1x,
        cluster_pnls_15x,
        n_boot=n_boot,
        seed=track_seed,
        avg_block_len=bootstrap_block_len,
        alpha=0.05,
    )

    # Per-gate PASS / PENDING / FAIL evaluation
    req_hours = max(0.0, float(min_elapsed_hours))
    elapsed_days = round(elapsed_hours / 24.0, 2)
    hours_rem = round(max(0.0, req_hours - elapsed_hours), 2)
    gate_elapsed_status = "PASS" if elapsed_hours >= req_hours else "PENDING"

    req_sample = int(min_clusters_override) if min_clusters_override is not None else int(spec["min_clusters"])
    sample_unit = str(spec["sample_unit"])
    sample_actual = n_trades if sample_unit == "fills" else n_clusters
    gate_clusters_status = "PASS" if sample_actual >= req_sample else "PENDING"

    if n_trades == 0:
        gate_pnl_1x_status = "PENDING"
        gate_pnl_15x_status = "PENDING"
        gate_pf_status = "PENDING"
        gate_dd_status = "PENDING"
    else:
        gate_pnl_1x_status = "PASS" if net_pnl_1x > 0.0 else "FAIL"
        gate_pnl_15x_status = "PASS" if net_pnl_15x > 0.0 else "FAIL"
        if spec["require_zero_losses"]:
            gate_pf_status = "PASS" if (losses == 0 and net_pnl_15x > 0.0) else "FAIL"
        else:
            gate_pf_status = "PASS" if pf_15x >= float(spec["min_pf"]) else "FAIL"
        gate_dd_status = "PASS" if worst_dd_pct_nav <= float(max_drawdown_pct_nav) else "FAIL"

    if not boot["available"]:
        gate_ci_status = "PENDING"
    elif (
        boot["total_1x_lo_usd"] is not None
        and boot["total_15x_lo_usd"] is not None
        and boot["total_1x_lo_usd"] > 0.0
        and boot["total_15x_lo_usd"] > 0.0
    ):
        gate_ci_status = "PASS"
    else:
        gate_ci_status = "FAIL"

    if lbo_15x is None:
        gate_lbo_status = "PENDING"
    else:
        gate_lbo_status = "PASS" if lbo_15x > 0.0 else "FAIL"

    if not spec["require_bss"]:
        gate_bss_status = "PASS"
    elif bss is None:
        gate_bss_status = "PENDING"
    else:
        gate_bss_status = "PASS" if bss >= float(spec["min_bss"]) else "FAIL"

    if not regime_split["available"]:
        gate_regime_status = "PENDING"
    elif regime_split["both_halves_positive"]:
        gate_regime_status = "PASS"
    else:
        gate_regime_status = "FAIL"

    # Feed health gate for this track's required feeds (skipping pruned feeds ONLY for canonical paused tracks)
    track_feed_issues: List[str] = []
    f_issues_map = feed_eval.get("feed_issues") if isinstance(feed_eval.get("feed_issues"), Mapping) else {}
    _paused_fh = set(feed_eval.get("paused_tracks") or ()) & set(PAUSED_LIVE_SHADOW_TRACKS)
    _pruned_fh = set(feed_eval.get("pruned_feeds") or ())
    for fk in spec["required_feeds"]:
        if (track_id in PAUSED_LIVE_SHADOW_TRACKS) and (track_id in _paused_fh) and (str(fk) in _pruned_fh):
            continue
        for iss in f_issues_map.get(fk, ()):
            if iss not in track_feed_issues:
                track_feed_issues.append(str(iss))
    gate_feed_status = "PASS" if not track_feed_issues else "FAIL"

    retired_structural = bool(spec.get("retired_structural", False))
    live_wired = (not retired_structural) and (track_id in BARBELL_TRACK_TO_LIVE_SLEEVE)

    gates: Dict[str, Dict[str, Any]] = {
        "elapsed_window": {
            "status": gate_elapsed_status,
            "actual_hours": round(elapsed_hours, 2),
            "actual_days": elapsed_days,
            "threshold_hours": round(req_hours, 2),
            "threshold_days": round(req_hours / 24.0, 2),
            "hours_remaining": hours_rem,
        },
        "independent_clusters": {
            "status": gate_clusters_status,
            "actual": sample_actual,
            "n_clusters": n_clusters,
            "n_trades": n_trades,
            "threshold": req_sample,
            "unit": sample_unit,
            "legacy_collapsed_trades": legacy_collapsed_trades,
        },
        "net_pnl_1x_positive": {
            "status": gate_pnl_1x_status,
            "actual_usd": net_pnl_1x,
            "threshold_usd": 0.0,
        },
        "net_pnl_15x_positive": {
            "status": gate_pnl_15x_status,
            "actual_usd": net_pnl_15x,
            "threshold_usd": 0.0,
        },
        "profit_factor_15x": {
            "status": gate_pf_status,
            "actual": pf_15x,
            "actual_1x": pf_1x,
            "infinite_15x": pf_15x_inf,
            "threshold": float(spec["min_pf"]),
            "require_zero_losses": bool(spec["require_zero_losses"]),
        },
        "bootstrap_ci95_positive": {
            "status": gate_ci_status,
            "ci95_total_1x_lo_usd": boot["total_1x_lo_usd"],
            "ci95_total_1x_hi_usd": boot["total_1x_hi_usd"],
            "ci95_total_15x_lo_usd": boot["total_15x_lo_usd"],
            "ci95_total_15x_hi_usd": boot["total_15x_hi_usd"],
            "ci95_mean_1x_lo_usd": boot["mean_1x_lo_usd"],
            "ci95_mean_15x_lo_usd": boot["mean_15x_lo_usd"],
            "threshold_usd": 0.0,
        },
        "leave_best_cluster_out_15x": {
            "status": gate_lbo_status,
            "actual_usd": lbo_15x,
            "actual_1x_usd": lbo_1x,
            "threshold_usd": 0.0,
        },
        "brier_skill_score": {
            "status": gate_bss_status,
            "applicable": bool(spec["require_bss"]),
            "actual": bss,
            "threshold": float(spec["min_bss"]),
            "n_scored": len(brier_rows),
        },
        "drawdown_bound": {
            "status": gate_dd_status,
            "worst_dd_15x_usd": worst_dd_15x,
            "worst_dd_pct_nav": worst_dd_pct_nav,
            "max_trade_dd_1x_usd": max_trade_dd_1x,
            "max_trade_dd_15x_usd": max_trade_dd_15x,
            "max_cluster_dd_1x_usd": max_cluster_dd_1x,
            "max_cluster_dd_15x_usd": max_cluster_dd_15x,
            "max_single_cluster_loss_15x_usd": max_single_cluster_loss_15x,
            "threshold_pct_nav": round(float(max_drawdown_pct_nav), 2),
            "threshold_usd": round(eff_vnav * float(max_drawdown_pct_nav) / 100.0, 2),
        },
        "feed_health": {
            "status": gate_feed_status,
            "required_feeds": list(spec["required_feeds"]),
            "issues": track_feed_issues,
        },
        "structural_viability": {
            "status": "FAIL" if retired_structural else "PASS",
            "retired_structural": retired_structural,
            "reason": "S4A_RETIRED_STRUCTURAL_MIRRORED_BINARY_BOOKS" if retired_structural else "ACTIVE",
        },
        "regime_split_holdout_15x": {
            "status": gate_regime_status,
            "available": bool(regime_split["available"]),
            "first_half_n": int(regime_split["first_half_n"]),
            "second_half_n": int(regime_split["second_half_n"]),
            "first_half_15x_usd": regime_split["first_half_15x_usd"],
            "second_half_15x_usd": regime_split["second_half_15x_usd"],
            "opened_span_hours": regime_split["opened_span_hours"],
        },
        "positive_clv": {
            "status": (
                "PASS"
                if (bool(spec["require_zero_losses"]) or clv_n == 0 or (avg_clv_bps is not None and avg_clv_bps >= 100.0))
                else "FAIL"
            ),
            "applicable": (not bool(spec["require_zero_losses"])),
            "clv_n": clv_n,
            "avg_clv_bps": avg_clv_bps,
            "threshold_bps": 100.0,
        },
    }

    all_gates_pass = all(g["status"] == "PASS" for g in gates.values())
    if retired_structural:
        verdict = "RETIRED"
    elif gate_feed_status == "FAIL":
        verdict = "FAIL_FEED_UNHEALTHY"
    elif gate_dd_status == "FAIL":
        verdict = "FAIL_DRAWDOWN"
    elif all_gates_pass:
        verdict = "PASS_GRADUATION_READY" if live_wired else "PASS_NEEDS_LIVE_ADAPTER"
    elif gate_elapsed_status == "PENDING" or gate_clusters_status == "PENDING":
        verdict = "PENDING"
    else:
        verdict = "FAIL"

    pass_cnt = sum(1 for g in gates.values() if g["status"] == "PASS")
    pending_cnt = sum(1 for g in gates.values() if g["status"] == "PENDING")
    fail_cnt = sum(1 for g in gates.values() if g["status"] == "FAIL")

    sig_seen_i = _si(tr.get("signals_seen"), 0)
    ttl_ren_i = _si(tr.get("ttl_renewals"), 0)
    unfilled_map = (
        {str(k): _si(v, 0) for k, v in (tr.get("unfilled_reasons") or {}).items()}
        if isinstance(tr.get("unfilled_reasons"), Mapping)
        else {}
    )
    tape_diag_map = (
        {str(k): _si(v, 0) for k, v in (tr.get("r0_tape_diag") or {}).items()}
        if isinstance(tr.get("r0_tape_diag"), Mapping)
        else {}
    )
    fill_sources_map = (
        {str(k): _si(v, 0) for k, v in (tr.get("fill_sources") or {}).items()}
        if isinstance(tr.get("fill_sources"), Mapping)
        else {}
    )
    is_paused_flag = bool(track_id in PAUSED_LIVE_SHADOW_TRACKS and track_id in _paused_fh)
    silence_ttl = classify_track_silence_ttl(
        track_id=track_id,
        raw_track=tr,
        is_paused=is_paused_flag,
        retired_structural=retired_structural,
        elapsed_hours=elapsed_hours,
        started_ts=started_ts,
        updated_ts=updated_ts,
        open_n=open_n,
        resting_n=resting_n,
        closed_n=n_trades,
        signals_seen=sig_seen_i,
        ttl_renewals=ttl_ren_i,
        soak_hours=silence_soak_hours,
        audit_hours=silence_audit_hours,
        pause_hours=silence_pause_hours,
    )

    return {
        "track_id": track_id,
        "tier": str(spec["tier"]),
        "live_wired": live_wired,
        "live_sleeve": BARBELL_TRACK_TO_LIVE_SLEEVE.get(track_id, "") if not retired_structural else "",
        "retired_structural": retired_structural,
        "elapsed_hours": round(elapsed_hours, 2),
        "elapsed_days": elapsed_days,
        "open_positions": open_n,
        "resting_quotes": resting_n,
        "signals_seen": sig_seen_i,
        "ttl_renewals": ttl_ren_i,
        "unfilled_reasons": unfilled_map,
        "r0_tape_diag": tape_diag_map,
        "fill_sources": fill_sources_map,
        "silence_ttl": silence_ttl,
        "observations": _si(tr.get("observations"), 0),
        "closed_trades": n_trades,
        "wins": wins,
        "losses": losses,
        "flats": flats,
        "win_rate_pct": win_rate_pct,
        "true_clusters": n_clusters,
        "raw_clusters": len(raw_cluster_set),
        "independent_clusters": n_clusters,
        "required_sample": req_sample,
        "sample_unit": sample_unit,
        "raw_cluster_count": len(raw_cluster_set),
        "legacy_collapsed_trades": legacy_collapsed_trades,
        "distinct_factors": len(factor_set),
        "distinct_markets": len(market_set),
        "net_pnl_1x_usd": net_pnl_1x,
        "net_pnl_15x_usd": net_pnl_15x,
        "gross_win_1x_usd": gw_1x,
        "gross_loss_1x_usd": gl_1x,
        "gross_win_15x_usd": gw_15x,
        "gross_loss_15x_usd": gl_15x,
        "profit_factor_1x": pf_1x,
        "profit_factor_1x_infinite": pf_1x_inf,
        "profit_factor_15x": pf_15x,
        "profit_factor_15x_infinite": pf_15x_inf,
        "max_trade_drawdown_1x_usd": max_trade_dd_1x,
        "max_trade_drawdown_15x_usd": max_trade_dd_15x,
        "max_cluster_drawdown_1x_usd": max_cluster_dd_1x,
        "max_cluster_drawdown_15x_usd": max_cluster_dd_15x,
        "worst_drawdown_15x_usd": worst_dd_15x,
        "worst_drawdown_pct_nav": worst_dd_pct_nav,
        "max_single_cluster_loss_15x_usd": max_single_cluster_loss_15x,
        "leave_best_cluster_out_1x_usd": lbo_1x,
        "leave_best_cluster_out_15x_usd": lbo_15x,
        "bss": bss,
        "clv_n": clv_n,
        "avg_clv_bps": avg_clv_bps,
        "open_clv_n": open_clv_n,
        "avg_open_clv_bps": avg_open_clv_bps,
        "live_parity_mirror": live_parity_mirror,
        "veto_flagged_n": veto_flagged_n,
        "veto_flagged_pnl_1x_usd": round(veto_flagged_pnl_1x, 4),
        "bootstrap_ci95": boot,
        "regime_split_15x": regime_split,
        "multiple_testing": dsr_info,
        "gates": gates,
        "gate_counts": {"pass": pass_cnt, "pending": pending_cnt, "fail": fail_cnt, "total": len(gates)},
        "all_gates_pass": all_gates_pass,
        "verdict": verdict,
        "recommended_action": "HOLD_SHADOW",
        "canary_envelope": None,
        "data_quality_warnings": warnings,
    }


def evaluate_barbell_graduation(
    state: Any,
    *,
    now_ts: Optional[float] = None,
    live_nav_usd: float = DEFAULT_LIVE_NAV_USD,
    min_elapsed_hours: float = DEFAULT_MIN_ELAPSED_HOURS,
    min_clusters_override: Optional[int] = None,
    max_drawdown_pct_nav: float = DEFAULT_MAX_DRAWDOWN_PCT_NAV,
    max_stale_sec: float = DEFAULT_MAX_STALE_SEC,
    n_boot: int = DEFAULT_BOOTSTRAP_SAMPLES,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    bootstrap_block_len: Optional[float] = None,
    normalize_legacy_crypto: bool = True,
    source_label: str = "in_memory",
    silence_soak_hours: float = DEFAULT_SILENCE_SOAK_HOURS,
    silence_audit_hours: float = DEFAULT_SILENCE_AUDIT_HOURS,
    silence_pause_hours: float = DEFAULT_SILENCE_PAUSE_HOURS,
) -> Dict[str, Any]:
    """
    Evaluates all Barbell shadow tracks and selects AT MOST ONE capped live canary
    if and only if at least one live-wired track passes every graduation gate.
    """
    now_f = float(time.time() if now_ts is None else now_ts)
    state_warnings: List[str] = []
    if not isinstance(state, Mapping):
        state_warnings.append(f"INVALID_STATE_TYPE:{type(state).__name__}")
        st: Mapping[str, Any] = {}
        state_valid = False
    else:
        st = state
        state_valid = True

    started_ts = _sf(st.get("started_ts"), 0.0)
    updated_ts = _sf(st.get("updated_ts"), 0.0)
    # Use active daemon span (updated_ts - started_ts) so dead downtime never counts as shadow uptime.
    if started_ts > 0.0 and updated_ts >= started_ts:
        elapsed_hours = (updated_ts - started_ts) / 3600.0
    else:
        elapsed_hours = 0.0
        if state_valid:
            state_warnings.append("MISSING_OR_INVALID_TIMESTAMPS")

    virtual_nav = _sf(st.get("nav_usd"), DEFAULT_VIRTUAL_NAV_USD)
    if virtual_nav <= 0.0:
        virtual_nav = DEFAULT_VIRTUAL_NAV_USD
        state_warnings.append("INVALID_NAV_FALLBACK_1000")

    feed_eval = evaluate_feed_health(st, now_ts=now_f, max_stale_sec=max_stale_sec)

    raw_tracks = st.get("tracks")
    if not isinstance(raw_tracks, Mapping):
        if state_valid and raw_tracks is not None:
            state_warnings.append(f"MALFORMED_TRACKS_MAP:{type(raw_tracks).__name__}")
        tracks_map: Mapping[str, Any] = {}
    else:
        tracks_map = raw_tracks

    ordered_ids: List[str] = list(TRACK_IDS)
    for extra_id in sorted(tracks_map.keys()):
        eid = str(extra_id)
        if eid not in ordered_ids:
            ordered_ids.append(eid)

    tracks_out: Dict[str, Dict[str, Any]] = {}
    for tid in ordered_ids:
        tracks_out[tid] = evaluate_track(
            tid,
            tracks_map.get(tid),
            elapsed_hours=elapsed_hours,
            virtual_nav_usd=virtual_nav,
            feed_eval=feed_eval,
            min_elapsed_hours=min_elapsed_hours,
            min_clusters_override=min_clusters_override,
            max_drawdown_pct_nav=max_drawdown_pct_nav,
            n_boot=n_boot,
            bootstrap_seed=bootstrap_seed,
            bootstrap_block_len=bootstrap_block_len,
            normalize_legacy_crypto=normalize_legacy_crypto,
            started_ts=started_ts,
            updated_ts=updated_ts,
            silence_soak_hours=silence_soak_hours,
            silence_audit_hours=silence_audit_hours,
            silence_pause_hours=silence_pause_hours,
        )

    # PCL-112: Aggregate advisory silence TTL triage summary (preserves DSR `n_trials = len(ordered_ids)`)
    ttl_counts: Dict[str, int] = {}
    audit_parser_tracks: List[str] = []
    pause_candidate_tracks: List[str] = []
    stale_audit_tracks: List[str] = []
    stale_pause_tracks: List[str] = []
    sig_nofill_audit_tracks: List[str] = []
    soaking_tracks: List[str] = []
    r0_fill_sources_tot: Dict[str, int] = {}
    r0_tape_diag_tot: Dict[str, int] = {}
    for _tid_s, _to in tracks_out.items():
        _sttl = _to.get("silence_ttl") or {}
        _sv = str(_sttl.get("status") or "UNKNOWN")
        ttl_counts[_sv] = int(ttl_counts.get(_sv, 0)) + 1
        if _sv == "AUDIT_PARSER":
            audit_parser_tracks.append(_tid_s)
        elif _sv == "PAUSE_CANDIDATE":
            pause_candidate_tracks.append(_tid_s)
        elif _sv == "STALE_AUDIT":
            stale_audit_tracks.append(_tid_s)
        elif _sv == "STALE_PAUSE_CANDIDATE":
            stale_pause_tracks.append(_tid_s)
        elif _sv == "SIGNALS_NO_FILLS_AUDIT":
            sig_nofill_audit_tracks.append(_tid_s)
        elif _sv == "SOAKING":
            soaking_tracks.append(_tid_s)
        if _tid_s.startswith("R0_"):
            for _fk_s, _fv_s in (_to.get("fill_sources") or {}).items():
                r0_fill_sources_tot[_fk_s] = int(r0_fill_sources_tot.get(_fk_s, 0)) + int(_fv_s)
            for _dk_s, _dv_s in (_to.get("r0_tape_diag") or {}).items():
                r0_tape_diag_tot[_dk_s] = int(r0_tape_diag_tot.get(_dk_s, 0)) + int(_dv_s)
    silence_ttl_summary = {
        "counts_by_status": dict(sorted(ttl_counts.items())),
        "audit_parser_tracks": audit_parser_tracks,
        "pause_candidate_tracks": pause_candidate_tracks,
        "stale_audit_tracks": stale_audit_tracks,
        "stale_pause_candidate_tracks": stale_pause_tracks,
        "signals_no_fills_audit_tracks": sig_nofill_audit_tracks,
        "soaking_tracks": soaking_tracks,
        "r0_fill_sources_total": dict(sorted(r0_fill_sources_tot.items())),
        "r0_tape_diag_total": dict(sorted(r0_tape_diag_tot.items())),
        "dsr_n_trials": max(1, len(ordered_ids)),
    }

    # PCL-095: Cross-track empirical SR variance DSR update & Benjamini-Hochberg FDR control (`alpha = 0.05`)
    mt_summary = apply_multiple_testing_controls(tracks_out, n_trials=max(1, len(ordered_ids)), alpha=0.05)

    # Select AT MOST ONE capped live canary among live-wired tracks passing all gates
    passing_live = [t for t in tracks_out.values() if t["verdict"] == "PASS_GRADUATION_READY"]
    passing_shadow_only = [t["track_id"] for t in tracks_out.values() if t["verdict"] == "PASS_NEEDS_LIVE_ADAPTER"]

    selected_canary: Optional[Dict[str, Any]] = None
    standby_tracks: List[str] = []
    if passing_live:
        passing_live.sort(
            key=lambda t: (
                -float(t["bootstrap_ci95"]["mean_15x_lo_usd"] or -1e9),
                -float(t["profit_factor_15x"]),
                float(t["worst_drawdown_pct_nav"]),
                t["track_id"],
            )
        )
        winner = passing_live[0]
        envelope = build_canary_sizing_envelope(
            winner["track_id"],
            live_nav_usd=live_nav_usd,
            profit_factor_15x=float(winner["profit_factor_15x"]),
            worst_dd_pct_nav=float(winner["worst_drawdown_pct_nav"]),
        )
        winner["recommended_action"] = "PROMOTE_SINGLE_CAPPED_CANARY"
        winner["canary_envelope"] = envelope
        selected_canary = envelope
        for runner_up in passing_live[1:]:
            runner_up["recommended_action"] = "HOLD_SHADOW_STANDBY_ONE_CANARY_RULE"
            standby_tracks.append(runner_up["track_id"])

    if not state_valid:
        portfolio_decision = "HOLD_SHADOW_INVALID_STATE"
    elif selected_canary is not None:
        portfolio_decision = "PROMOTE_SINGLE_CAPPED_CANARY"
    elif not feed_eval["core_ok"]:
        portfolio_decision = "HOLD_SHADOW_FEED_UNHEALTHY"
    else:
        portfolio_decision = "HOLD_SHADOW_ALL"

    day7_target_ts = started_ts + float(min_elapsed_hours) * 3600.0 if started_ts > 0.0 else None

    # PCL-115: Additive isolated summary for `shadow_experiment_only=True` sub-engines
    # (excluded from parent track canonical graduation metrics to guarantee 1:1 live parity).
    shadow_exp_agg: Dict[str, Dict[str, Any]] = {}
    for _tid_e in ordered_ids:
        _tr_e = tracks_map.get(_tid_e)
        if not isinstance(_tr_e, Mapping):
            continue
        _op_e = _tr_e.get("open_positions")
        if isinstance(_op_e, Mapping):
            for _ov in _op_e.values():
                if isinstance(_ov, Mapping) and bool(_ov.get("shadow_experiment_only")):
                    _se_k = str(_ov.get("sub_engine") or f"{_tid_e}:EXPERIMENT")
                    _b = shadow_exp_agg.setdefault(_se_k, {
                        "sub_engine": _se_k, "parent_track": _tid_e, "closed_trades": 0,
                        "wins": 0, "losses": 0, "net_pnl_usd": 0.0, "net_pnl_15x_usd": 0.0,
                        "gross_win_15x": 0.0, "gross_loss_15x": 0.0, "clusters": set(),
                        "open_positions": 0, "resting_quotes": 0,
                    })
                    _b["open_positions"] += 1
        _rq_e = _tr_e.get("resting_quotes")
        if isinstance(_rq_e, Mapping):
            for _rv in _rq_e.values():
                if isinstance(_rv, Mapping) and bool(_rv.get("shadow_experiment_only")):
                    _se_k = str(_rv.get("sub_engine") or f"{_tid_e}:EXPERIMENT")
                    _b = shadow_exp_agg.setdefault(_se_k, {
                        "sub_engine": _se_k, "parent_track": _tid_e, "closed_trades": 0,
                        "wins": 0, "losses": 0, "net_pnl_usd": 0.0, "net_pnl_15x_usd": 0.0,
                        "gross_win_15x": 0.0, "gross_loss_15x": 0.0, "clusters": set(),
                        "open_positions": 0, "resting_quotes": 0,
                    })
                    _b["resting_quotes"] += 1
        _cl_e = _tr_e.get("closed_trades")
        if isinstance(_cl_e, list):
            for _ci, _cv in enumerate(_cl_e):
                if isinstance(_cv, Mapping) and bool(_cv.get("shadow_experiment_only")):
                    _p1, _p15, _ = resolve_trade_pnls(_cv)
                    if _p1 is None or _p15 is None:
                        continue
                    _se_k = str(_cv.get("sub_engine") or f"{_tid_e}:EXPERIMENT")
                    _b = shadow_exp_agg.setdefault(_se_k, {
                        "sub_engine": _se_k, "parent_track": _tid_e, "closed_trades": 0,
                        "wins": 0, "losses": 0, "net_pnl_usd": 0.0, "net_pnl_15x_usd": 0.0,
                        "gross_win_15x": 0.0, "gross_loss_15x": 0.0, "clusters": set(),
                        "open_positions": 0, "resting_quotes": 0,
                    })
                    _b["closed_trades"] += 1
                    if _p1 > 0.0:
                        _b["wins"] += 1
                    elif _p1 < 0.0:
                        _b["losses"] += 1
                    _b["net_pnl_usd"] += float(_p1)
                    _b["net_pnl_15x_usd"] += float(_p15)
                    if _p15 > 0.0:
                        _b["gross_win_15x"] += float(_p15)
                    elif _p15 < 0.0:
                        _b["gross_loss_15x"] += abs(float(_p15))
                    _b["clusters"].add(str(_cv.get("cluster_id") or _cv.get("market_id") or _ci))
    shadow_experiments_summary: Dict[str, Dict[str, Any]] = {}
    for _se_k in sorted(shadow_exp_agg.keys()):
        _b = shadow_exp_agg[_se_k]
        _nt = int(_b["closed_trades"])
        _gl = float(_b["gross_loss_15x"])
        _gw = float(_b["gross_win_15x"])
        shadow_experiments_summary[_se_k] = {
            "sub_engine": _se_k,
            "parent_track": _b["parent_track"],
            "closed_trades": _nt,
            "wins": int(_b["wins"]),
            "losses": int(_b["losses"]),
            "win_rate_pct": round((100.0 * _b["wins"] / _nt), 1) if _nt > 0 else 0.0,
            "net_pnl_usd": round(float(_b["net_pnl_usd"]), 4),
            "net_pnl_15x_usd": round(float(_b["net_pnl_15x_usd"]), 4),
            "profit_factor_15x": round(_gw / _gl, 3) if _gl > 1e-9 else (99.0 if _gw > 0.0 else 0.0),
            "clusters": len(_b["clusters"]),
            "open_positions": int(_b["open_positions"]),
            "resting_quotes": int(_b["resting_quotes"]),
        }

    return {
        "schema": SCORECARD_SCHEMA,
        "source": source_label,
        "evaluated_ts": round(now_f, 3),
        "evaluated_utc": _utc_iso(now_f),
        "state_schema": str(st.get("schema") or "UNKNOWN"),
        "started_ts": started_ts,
        "started_utc": str(st.get("started_utc") or _utc_iso(started_ts)),
        "updated_ts": updated_ts,
        "updated_utc": str(st.get("updated_utc") or _utc_iso(updated_ts)),
        "day7_target_utc": _utc_iso(day7_target_ts),
        "elapsed_hours": round(elapsed_hours, 2),
        "elapsed_days": round(elapsed_hours / 24.0, 2),
        "hours_to_min_window": round(max(0.0, float(min_elapsed_hours) - elapsed_hours), 2),
        "cycle_count": _si(st.get("cycle_count"), 0),
        "rss_mib": round(_sf(st.get("rss_mib"), 0.0), 2),
        "virtual_nav_usd": round(virtual_nav, 2),
        "reference_live_nav_usd": round(float(live_nav_usd), 2),
        "s1_delay_histogram": dict(st.get("s1_delay_histogram") or {}) if isinstance(st.get("s1_delay_histogram"), Mapping) else {},
        "config": {
            "min_elapsed_hours": round(float(min_elapsed_hours), 2),
            "min_clusters_override": min_clusters_override,
            "max_drawdown_pct_nav": round(float(max_drawdown_pct_nav), 2),
            "max_stale_sec": round(float(max_stale_sec), 1),
            "bootstrap_samples": int(n_boot),
            "bootstrap_seed": int(bootstrap_seed),
            "bootstrap_block_len": bootstrap_block_len,
            "normalize_legacy_crypto": bool(normalize_legacy_crypto),
            "silence_soak_hours": round(float(silence_soak_hours), 1),
            "silence_audit_hours": round(float(silence_audit_hours), 1),
            "silence_pause_hours": round(float(silence_pause_hours), 1),
        },
        "feed_health": feed_eval,
        "multiple_testing_summary": mt_summary,
        "silence_ttl_summary": silence_ttl_summary,
        "shadow_experiments_summary": shadow_experiments_summary,
        "portfolio_decision": portfolio_decision,
        "selected_canary": selected_canary,
        "standby_passing_tracks": standby_tracks,
        "passing_needs_live_adapter": passing_shadow_only,
        "state_warnings": state_warnings,
        "tracks": tracks_out,
    }


def _fmt_ci(lo: Optional[float], hi: Optional[float]) -> str:
    if lo is None or hi is None:
        return "`n<2`"
    return f"`[{lo:+.2f}, {hi:+.2f}]`"


def _fmt_pf(pf: float, inf_flag: bool, n_trades: int) -> str:
    if n_trades == 0:
        return "`--`"
    return "`>=99.0`" if inf_flag else f"`{pf:.2f}`"


def _gate_badge(status: str) -> str:
    if status == "PASS":
        return "P"
    if status == "PENDING":
        return "."
    return "X"


def render_scorecard_markdown(report: Mapping[str, Any]) -> str:
    """Renders a concise, high-signal Markdown graduation scorecard table and checklist."""
    fh = report.get("feed_health") or {}
    cfg = report.get("config") or {}
    tracks = report.get("tracks") or {}

    lines: List[str] = [
        "# Dominus Wave B — Barbell Shadow Arena Graduation Scorecard",
        "",
        (
            f"**Evaluated:** `{report.get('evaluated_utc')}` | "
            f"**State Updated:** `{report.get('updated_utc')}` "
            f"(age `{fh.get('updated_age_sec')}s`, stale=`{fh.get('stale')}`) | "
            f"**Elapsed:** `{report.get('elapsed_hours', 0.0):.2f}h` "
            f"(`Day {report.get('elapsed_days', 0.0):.2f}` / `{cfg.get('min_elapsed_hours', 168.0):.0f}h`; "
            f"target `{report.get('day7_target_utc')}`)"
        ),
        (
            f"**Cycles:** `{report.get('cycle_count')}` | "
            f"**RSS:** `{report.get('rss_mib', 0.0):.1f} MiB` | "
            f"**Shadow NAV:** `${report.get('virtual_nav_usd', 1000.0):.2f}` | "
            f"**Live NAV Ref:** `${report.get('reference_live_nav_usd', DEFAULT_LIVE_NAV_USD):.2f}` | "
            f"**Decision:** **`{report.get('portfolio_decision')}`**"
        ),
        "",
        "## 1. Per-Track Performance, 1.5x Stress & Stationary Cluster Bootstrap 95% CI",
        "",
        (
            "| Track | Wired | Open (`Rest`) | Closed (`W/L`, `WR`) | True (`Raw`) / Req | "
            "1x PnL | **1.5x PnL** | PF (1.5x) | MaxDD (T/C 1.5x) | "
            "CI95 Total 1x | **CI95 Total 1.5x** | BSS | Verdict | Action |"
        ),
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :--- |",
    ]

    for tid, t in tracks.items():
        boot = t.get("bootstrap_ci95") or {}
        ci1 = _fmt_ci(boot.get("total_1x_lo_usd"), boot.get("total_1x_hi_usd"))
        ci15 = _fmt_ci(boot.get("total_15x_lo_usd"), boot.get("total_15x_hi_usd"))
        pf_s = _fmt_pf(_sf(t.get("profit_factor_15x")), bool(t.get("profit_factor_15x_infinite")), _si(t.get("closed_trades")))
        bss_v = t.get("bss")
        bss_s = f"`{bss_v:+.3f}`" if bss_v is not None else "`--`"
        dd_s = f"`${_sf(t.get('max_trade_drawdown_15x_usd')):.2f}`/`${_sf(t.get('max_cluster_drawdown_15x_usd')):.2f}` (`{_sf(t.get('worst_drawdown_pct_nav')):.1f}%`)"
        true_c = _si(t.get("true_clusters", t.get("independent_clusters", 0)))
        raw_c = _si(t.get("raw_clusters", t.get("raw_cluster_count", true_c)))
        cl_note = f"{true_c} ({raw_c}raw)" if raw_c != true_c else f"{true_c}"
        cl_col = f"`{cl_note}/{t.get('required_sample', 50)}`"
        wr_s = f"{_sf(t.get('win_rate_pct')):.0f}%" if (_si(t.get("wins")) + _si(t.get("losses"))) > 0 else "--"
        lines.append(
            f"| `{tid}` | `{'Y' if t.get('live_wired') else 'N'}` | "
            f"`{t.get('open_positions', 0)}` (`{t.get('resting_quotes', 0)}`) | "
            f"`{t.get('closed_trades', 0)}` (`{t.get('wins', 0)}/{t.get('losses', 0)}`, `{wr_s}`) | "
            f"{cl_col} | `${_sf(t.get('net_pnl_1x_usd')):+.2f}` | "
            f"**`${_sf(t.get('net_pnl_15x_usd')):+.2f}`** | {pf_s} | {dd_s} | "
            f"{ci1} | {ci15} | {bss_s} | **{t.get('verdict')}** | `{t.get('recommended_action')}` |"
        )

    lines.extend([
        "",
        "## 2. Per-Gate Checklist (`P`=PASS, `.`=PENDING, `X`=FAIL)",
        "",
        "| Track | Time (7d) | Clusters | 1x>0 | 1.5x>0 | PF>=1.35 | CI95>0 (1x&1.5x) | LBO>0 | Regime | BSS>=0.05 | MaxDD<=15% | Feed | Active | Pass/Pend/Fail |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for tid, t in tracks.items():
        g = t.get("gates") or {}
        gc = t.get("gate_counts") or {}
        lines.append(
            f"| `{tid}` | `{_gate_badge(g['elapsed_window']['status'])}` | "
            f"`{_gate_badge(g['independent_clusters']['status'])}` | "
            f"`{_gate_badge(g['net_pnl_1x_positive']['status'])}` | "
            f"`{_gate_badge(g['net_pnl_15x_positive']['status'])}` | "
            f"`{_gate_badge(g['profit_factor_15x']['status'])}` | "
            f"`{_gate_badge(g['bootstrap_ci95_positive']['status'])}` | "
            f"`{_gate_badge(g['leave_best_cluster_out_15x']['status'])}` | "
            f"`{_gate_badge((g.get('regime_split_holdout_15x') or {}).get('status', 'PENDING'))}` | "
            f"`{_gate_badge(g['brier_skill_score']['status'])}` | "
            f"`{_gate_badge(g['drawdown_bound']['status'])}` | "
            f"`{_gate_badge(g['feed_health']['status'])}` | "
            f"`{_gate_badge(g['structural_viability']['status'])}` | "
            f"`{gc.get('pass', 0)}/{gc.get('pending', 0)}/{gc.get('fail', 0)}` |"
        )

    lines.extend(["", "## 3. Feed Health & Single Capped Live Canary Recommendation"])
    lines.append(
        f"- **Feed Health (`all_ok={fh.get('ok')}`):** "
        f"`books={fh.get('books_fetched', 0)}/{fh.get('books_requested', 0)}` "
        f"(`{100.0 * _sf(fh.get('book_fetch_ratio')):.1f}%`), "
        f"`events={fh.get('events_total', 0)}`, "
        f"`feeds_ok={json.dumps(fh.get('feeds_ok') or {}, sort_keys=True)}`"
    )
    if report.get("s1_delay_histogram"):
        lines.append(f"- **S1 CLOB `seconds_delay` Histogram:** `{json.dumps(report['s1_delay_histogram'], sort_keys=True)}`")

    canary = report.get("selected_canary")
    if isinstance(canary, Mapping):
        brk = canary.get("utc_daily_loss_breaker") or {}
        lines.append(
            f"- **Selected Single Capped Canary:** **`{canary['track_id']}`** -> `{canary['live_sleeve']}` | "
            f"Clip `<= {100.0 * _sf(canary['clip_nav_pct']):.1f}%` NAV (`${_sf(canary['max_clip_usd']):.2f}` at "
            f"`${_sf(canary['reference_live_nav_usd']):.2f}` NAV), max `{canary['max_open_slots']}` slots "
            f"(`<= ${canary['max_open_usd']:.2f}` open), isolated UTC breaker: "
            f"`-${_sf(brk.get('max_daily_net_loss_usd')):.2f}` net / "
            f"`-${_sf(brk.get('max_daily_gross_loss_usd')):.2f}` gross / "
            f"`{brk.get('max_daily_losses_per_sleeve')}` losses."
        )
    else:
        lines.append(
            f"- **Canary Decision:** **`HOLD_SHADOW`** — 0 live-wired tracks pass all gates "
            f"(elapsed `{report.get('elapsed_hours', 0.0):.2f}h` / `{cfg.get('min_elapsed_hours', 168.0):.0f}h`, "
            f"`{report.get('hours_to_min_window', 0.0):.2f}h` remaining to Day-7 window)."
        )

    notes: List[str] = []
    if any(_si(t.get("legacy_collapsed_trades")) > 0 for t in tracks.values()):
        notes.append(
            "Legacy pre-`PCL-044` `CRYPTO_IV:<ASSET>:<market_id>` trades collapsed by UTC date "
            "into independent asset-date clusters (`true_clusters` vs `raw_clusters`)."
        )
    track_warns = [
        f"{tid}=[{', '.join(t.get('data_quality_warnings') or [])}]"
        for tid, t in tracks.items()
        if t.get("data_quality_warnings")
    ]
    if track_warns:
        notes.append(f"Data-quality flags: `{'; '.join(track_warns)}`")
    if report.get("state_warnings"):
        notes.append(f"State warnings: `{', '.join(report['state_warnings'])}`")
    if notes:
        for n in notes:
            lines.append(f"- **Note:** {n}")

    sttl_sum = report.get("silence_ttl_summary")
    if isinstance(sttl_sum, Mapping):
        c_map = sttl_sum.get("counts_by_status") or {}
        lines.extend([
            "",
            "## 4. Silence TTL & R0 Fill Funnel Triage (Advisory — `DSR` `n_trials` Preserved)",
            (
                f"- **Thresholds:** soak `<{cfg.get('silence_soak_hours', DEFAULT_SILENCE_SOAK_HOURS):.0f}h` | "
                f"`AUDIT_PARSER` `>={cfg.get('silence_audit_hours', DEFAULT_SILENCE_AUDIT_HOURS):.0f}h` (7d) | "
                f"`PAUSE_CANDIDATE` `>={cfg.get('silence_pause_hours', DEFAULT_SILENCE_PAUSE_HOURS):.0f}h` (14d) | "
                f"`dsr_n_trials={sttl_sum.get('dsr_n_trials', len(tracks))}`"
            ),
            f"- **Counts:** `{json.dumps(c_map, sort_keys=True)}`",
        ])
        for _lbl, _key in (
            ("Stage-5 `PAUSE_CANDIDATE` (`>=14d` zero-signal)", "pause_candidate_tracks"),
            ("Stage-3 `AUDIT_PARSER` (`7–14d` zero-signal)", "audit_parser_tracks"),
            ("`STALE_PAUSE_CANDIDATE` (`>=14d` since last trade)", "stale_pause_candidate_tracks"),
            ("`STALE_AUDIT` (`7–14d` since last trade)", "stale_audit_tracks"),
            ("`SIGNALS_NO_FILLS_AUDIT` (fill/liquidity bottleneck)", "signals_no_fills_audit_tracks"),
            ("`SOAKING` (`<72h` since launch)", "soaking_tracks"),
        ):
            _arr = sttl_sum.get(_key) or []
            if _arr:
                lines.append(f"- **{_lbl} (`{len(_arr)}`):** `{', '.join(_arr)}`")
        if sttl_sum.get("r0_fill_sources_total") or sttl_sum.get("r0_tape_diag_total"):
            lines.append(
                f"- **R0 Intracycle Tape Telemetry:** "
                f"`fill_sources={json.dumps(sttl_sum.get('r0_fill_sources_total') or {}, sort_keys=True)}` | "
                f"`tape_diag={json.dumps(sttl_sum.get('r0_tape_diag_total') or {}, sort_keys=True)}`"
            )

    sh_exp = report.get("shadow_experiments_summary")
    if isinstance(sh_exp, Mapping) and sh_exp:
        lines.extend([
            "",
            "## 5. Isolated Shadow-Only Experiment Lanes (Excluded from Parent Graduation)",
            "| Sub-Engine | Parent Track | Closed (W/L) | Clusters | Net PnL (1x) | Net PnL (1.5x) | PF 1.5x | Open | Resting |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for _sek in sorted(sh_exp.keys()):
            _ev = sh_exp[_sek]
            lines.append(
                f"| `{_sek}` | `{_ev.get('parent_track')}` | "
                f"`{_ev.get('closed_trades', 0)}` (`{_ev.get('wins', 0)}/{_ev.get('losses', 0)}`) | "
                f"`{_ev.get('clusters', 0)}` | `${_sf(_ev.get('net_pnl_usd')):+.2f}` | "
                f"`${_sf(_ev.get('net_pnl_15x_usd')):+.2f}` | `{_sf(_ev.get('profit_factor_15x')):.2f}` | "
                f"`{_ev.get('open_positions', 0)}` | `{_ev.get('resting_quotes', 0)}` |"
            )

    mirror_rows_md: List[Tuple[str, Mapping[str, Any], Mapping[str, Any]]] = []
    for _mtid, _mt in tracks.items():
        _mobj = _mt.get("live_parity_mirror") if isinstance(_mt, Mapping) else None
        if isinstance(_mobj, Mapping) and (
            _si(_mobj.get("exits")) > 0
            or _si(_mobj.get("resting_exit_quotes")) > 0
            or _si(_mobj.get("open_clv_n")) > 0
            or _si(_mt.get("clv_n")) > 0
        ):
            mirror_rows_md.append((_mtid, _mt, _mobj))
    if mirror_rows_md:
        lines.extend([
            "",
            "## 6. Live-Parity Early-TP / Salvage Mirror & Pre-Kickoff CLV Telemetry (Additive)",
            "| Track | Mirror Exits (W/L) | Resting Exit Quotes | Mirror 1x PnL | Mirror 1.5x PnL | Open CLV (`N`) | Settled CLV (`N`) |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for _mtid, _mt, _mobj in mirror_rows_md:
            _oclv = f"{_sf(_mobj.get('avg_open_clv_bps')):+.1f} bps" if _mobj.get("avg_open_clv_bps") is not None else "--"
            _sclv = f"{_sf(_mt.get('avg_clv_bps')):+.1f} bps" if _mt.get("avg_clv_bps") is not None else "--"
            lines.append(
                f"| `{_mtid}` | `{_si(_mobj.get('exits'))}` (`{_si(_mobj.get('wins'))}/{_si(_mobj.get('losses'))}`) | "
                f"`{_si(_mobj.get('resting_exit_quotes'))}` | `${_sf(_mobj.get('net_pnl_1x_usd')):+.2f}` | "
                f"`${_sf(_mobj.get('net_pnl_15x_usd')):+.2f}` | `{_oclv}` (`{_si(_mobj.get('open_clv_n'))}`) | "
                f"`{_sclv}` (`{_si(_mt.get('clv_n'))}`) |"
            )

    return "\n".join(lines) + "\n"


def load_state_from_file(path: Path) -> Dict[str, Any]:
    if str(path) == "-":
        raw = sys.stdin.read()
    else:
        raw = Path(path).read_text(encoding="utf-8")
    doc = json.loads(raw)
    if not isinstance(doc, dict):
        raise ValueError(f"Expected JSON object at root, got {type(doc).__name__}")
    return doc


def load_state_from_remote(
    remote_host: str,
    remote_path: str = DEFAULT_REMOTE_STATE_PATH,
    *,
    timeout_sec: float = 20.0,
) -> Dict[str, Any]:
    """Strictly read-only SSH stdout pipe (`cat -- <remote_path>`); creates zero temp files."""
    host = str(remote_host or "").strip()
    rpath = str(remote_path or "").strip()
    if not host or not _SAFE_HOST_RE.match(host):
        raise ScorecardIsolationError(f"Unsafe remote host string: {remote_host!r}")
    if not rpath or not _SAFE_POSIX_PATH_RE.match(rpath) or ".." in rpath.split("/"):
        raise ScorecardIsolationError(f"Unsafe remote path string: {remote_path!r}")

    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, f"cat -- {rpath}"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=float(timeout_sec), check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Read-only SSH fetch failed (rc={proc.returncode}): {proc.stderr.strip()}")
    doc = json.loads(proc.stdout)
    if not isinstance(doc, dict):
        raise ValueError(f"Remote state JSON root is {type(doc).__name__}, expected object")
    return doc


def resolve_live_nav_usd(
    *,
    remote_host: Optional[str] = None,
    remote_path: str = DEFAULT_REMOTE_STATE_PATH,
    timeout_sec: float = 10.0,
    fallback_nav_usd: float = DEFAULT_LIVE_NAV_USD,
    max_local_age_sec: float = 86400.0,
) -> float:
    """
    PCL-161: Read-only live reconciled NAV resolver (prefers `authoritative_financial_ledger.json`
    `portfolio_nav_mark_to_bid_usd`, then `live_harvester_state.json` `total_account_equity` /
    `live_bankroll`) so graduation scorecards never display a stale hardcoded NAV reference.
    Enforces a freshness ceiling (`max_local_age_sec`) on local files so month-old checkout
    snapshots never override live NAV or pollute hermetic tests.
    """
    def _extract_nav(doc: Any) -> Optional[float]:
        if not isinstance(doc, Mapping):
            return None
        for k in (
            "portfolio_nav_mark_to_bid_usd",
            "total_account_equity_usd",
            "total_account_equity",
            "reconciled_nav_usd",
            "live_bankroll_usd",
            "live_bankroll",
            "free_cash_pusd",
        ):
            v = _sf(doc.get(k), 0.0)
            if v >= 10.0:
                return round(v, 2)
        return None

    eff_timeout = max(1.0, min(float(timeout_sec or 10.0), 10.0))
    if remote_host:
        host = str(remote_host).strip()
        if host and _SAFE_HOST_RE.match(host):
            # Derive remote repo root from remote_path when possible (falls back to standard prod root)
            r_str = str(remote_path or DEFAULT_REMOTE_STATE_PATH).strip()
            r_root = r_str.split("/data/", 1)[0] if "/data/" in r_str else "/home/skybullet1987/quant_pipeline"
            for rpath in (
                f"{r_root}/data/polymarket/paa/authoritative_financial_ledger.json",
                f"{r_root}/data/polymarket/live_harvester_state.json",
            ):
                try:
                    doc = load_state_from_remote(host, rpath, timeout_sec=eff_timeout)
                    v = _extract_nav(doc)
                    if v is not None:
                        return v
                except Exception:
                    continue
        return round(float(fallback_nav_usd), 2)

    now_local = time.time()
    for lp in (
        REPO_ROOT / "data" / "polymarket" / "paa" / "authoritative_financial_ledger.json",
        REPO_ROOT / "data" / "polymarket" / "live_harvester_state.json",
    ):
        try:
            if not lp.exists():
                continue
            doc = json.loads(lp.read_text(encoding="utf-8"))
            if not isinstance(doc, Mapping):
                continue
            # Check semantic timestamp or file mtime against max_local_age_sec
            ts_fresh: Optional[float] = None
            rec_iso = doc.get("reconciled_at_utc") or doc.get("updated_at_utc")
            if isinstance(rec_iso, str) and rec_iso.strip():
                try:
                    ts_fresh = datetime.fromisoformat(rec_iso.strip().replace("Z", "+00:00")).timestamp()
                except Exception:
                    ts_fresh = None
            if ts_fresh is None:
                ts_fresh = float(lp.stat().st_mtime)
            if float(max_local_age_sec) > 0.0 and (now_local - ts_fresh) > float(max_local_age_sec):
                continue
            v = _extract_nav(doc)
            if v is not None:
                return v
        except Exception:
            continue
    return round(float(fallback_nav_usd), 2)


def main(argv: Optional[Sequence[str]] = None) -> int:
    strip_sensitive_env_inplace()
    parser = argparse.ArgumentParser(
        description="Dominus Wave B Barbell Shadow Arena Read-Only Graduation Scorecard"
    )
    src_grp = parser.add_mutually_exclusive_group()
    src_grp.add_argument(
        "--state-path",
        type=str,
        default=None,
        help="Local path to barbell_shadow_state.json (or '-' for stdin)",
    )
    src_grp.add_argument(
        "--remote",
        type=str,
        default=None,
        help="SSH host alias for read-only snapshot fetch (e.g. kraken-finland)",
    )
    parser.add_argument(
        "--remote-path",
        type=str,
        default=DEFAULT_REMOTE_STATE_PATH,
        help="Remote POSIX path to barbell_shadow_state.json (used with --remote)",
    )
    parser.add_argument("--ssh-timeout", type=float, default=20.0)
    parser.add_argument("--live-nav-usd", type=float, default=None)
    parser.add_argument("--min-hours", type=float, default=DEFAULT_MIN_ELAPSED_HOURS)
    parser.add_argument("--silence-soak-hours", type=float, default=DEFAULT_SILENCE_SOAK_HOURS)
    parser.add_argument("--silence-audit-hours", type=float, default=DEFAULT_SILENCE_AUDIT_HOURS)
    parser.add_argument("--silence-pause-hours", type=float, default=DEFAULT_SILENCE_PAUSE_HOURS)
    parser.add_argument("--min-clusters", type=int, default=None)
    parser.add_argument("--max-drawdown-pct", type=float, default=DEFAULT_MAX_DRAWDOWN_PCT_NAV)
    parser.add_argument("--max-stale-sec", type=float, default=DEFAULT_MAX_STALE_SEC)
    parser.add_argument(
        "--as-of-ts",
        type=str,
        default=None,
        help="Evaluation epoch seconds or 'state' to anchor now_ts=state.updated_ts",
    )
    parser.add_argument("--bootstrap-samples", type=int, default=DEFAULT_BOOTSTRAP_SAMPLES)
    parser.add_argument("--bootstrap-seed", type=int, default=DEFAULT_BOOTSTRAP_SEED)
    parser.add_argument("--bootstrap-block-len", type=float, default=None)
    parser.add_argument(
        "--no-legacy-crypto-normalize",
        action="store_true",
        help="Keep legacy CRYPTO_IV:<ASSET>:<market_id> cluster IDs unmerged",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json", "both"),
        default="markdown",
        help="Stdout output format (default: markdown)",
    )
    parser.add_argument("--json-out", type=str, default=None, help="Optional safe path to write JSON report")
    parser.add_argument("--md-out", type=str, default=None, help="Optional safe path to write Markdown report")
    args = parser.parse_args(argv)

    if args.remote:
        state = load_state_from_remote(args.remote, args.remote_path, timeout_sec=args.ssh_timeout)
        src_label = f"ssh://{args.remote}{args.remote_path}"
    else:
        st_path = Path(args.state_path) if args.state_path else DEFAULT_LOCAL_STATE_PATH
        state = load_state_from_file(st_path)
        src_label = "stdin" if str(st_path) == "-" else str(st_path)

    now_override: Optional[float] = None
    if args.as_of_ts is not None:
        if str(args.as_of_ts).strip().lower() == "state":
            now_override = _sf(state.get("updated_ts"), time.time())
        else:
            now_override = float(args.as_of_ts)

    if args.live_nav_usd is not None:
        resolved_live_nav_usd = float(args.live_nav_usd)
    elif args.remote:
        resolved_live_nav_usd = resolve_live_nav_usd(
            remote_host=args.remote,
            remote_path=args.remote_path,
            timeout_sec=float(args.ssh_timeout),
        )
    elif args.state_path is None:
        resolved_live_nav_usd = resolve_live_nav_usd(remote_host=None)
    else:
        resolved_live_nav_usd = float(DEFAULT_LIVE_NAV_USD)
    report = evaluate_barbell_graduation(
        state,
        now_ts=now_override,
        live_nav_usd=resolved_live_nav_usd,
        min_elapsed_hours=float(args.min_hours),
        min_clusters_override=args.min_clusters,
        max_drawdown_pct_nav=float(args.max_drawdown_pct),
        max_stale_sec=float(args.max_stale_sec),
        n_boot=int(args.bootstrap_samples),
        bootstrap_seed=int(args.bootstrap_seed),
        bootstrap_block_len=args.bootstrap_block_len,
        normalize_legacy_crypto=not bool(args.no_legacy_crypto_normalize),
        source_label=src_label,
        silence_soak_hours=float(args.silence_soak_hours),
        silence_audit_hours=float(args.silence_audit_hours),
        silence_pause_hours=float(args.silence_pause_hours),
    )

    md_text = render_scorecard_markdown(report)
    json_text = json.dumps(report, indent=2, sort_keys=False, allow_nan=False) + "\n"

    if args.json_out:
        jp = Path(args.json_out)
        assert_safe_report_output_path(jp)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json_text, encoding="utf-8", newline="\n")
    if args.md_out:
        mp = Path(args.md_out)
        assert_safe_report_output_path(mp)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(md_text, encoding="utf-8", newline="\n")

    if args.format == "json":
        sys.stdout.write(json_text)
    elif args.format == "both":
        sys.stdout.write(md_text)
        sys.stdout.write("\n```json\n")
        sys.stdout.write(json_text)
        sys.stdout.write("```\n")
    else:
        sys.stdout.write(md_text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
