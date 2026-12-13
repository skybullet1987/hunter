"""
DOMINUS v14.3 (`PCL-041`) — Wave B Barbell & Directional Alpha Shadow Graduation Evaluators
(`src/polymarket_research/tournament_graduation_evaluator.py`).

Pure stdlib, zero-credential, read-only statistical graduation gates consumed by
`scripts/auto_graduate_shadow_winners.py` (every 30m on `kraken-finland`):

  1. Wave B Barbell Shadow Arena (`data/barbell_shadow_arena/barbell_shadow_state.json`):
     - Prod-wired auto-graduation contenders:
       * `T2B_SPORTS_SHARP_ANCHOR` (`>= 25` independent `SPORT:event_id` games, PF >= 1.35,
         1.5x slippage > 0, bootstrap CI95_lo > 0, BSS >= 0.03, leave-best-cluster-out > 0)
       * `T2C_DERIBIT_IV_AND_MACRO_LADDERS` (`>= 20` independent asset/date clusters, PF >= 1.35,
         1.5x slippage > 0, bootstrap CI95_lo > 0, BSS >= 0.03, leave-best-cluster-out > 0)
       * `S4A_DISPUTED_COMPLETE_SET_MERGE` (pure-R0 instant CTF merge: `>= 15` events, 0 losses,
         1.5x slippage > 0)
     - All other Barbell tracks (`T2D`, `T3A`, `T3B`, `S1`, `S2`, `S3`) are reported for visibility
       without live auto-promotion until dedicated live execution adapters exist.

  2. Directional Alpha Shadow Engine (`data/directional_alpha/shadow_research.sqlite3`):
     - Prod-wired auto-graduation contenders:
       * `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`
       * `P1_SHORT_OVERREACTION_REVERSION__HOLD`
     - Strict objective gate per sleeve:
       * `>= 14.0` days elapsed
       * `>= 25` closed trades (`status IN ('CLOSED_EXIT', 'SETTLED_WIN', 'SETTLED_LOSS')`)
       * `>= 10` distinct markets (prevents single-market overfitting)
       * `realized_net_pnl_usd > 0.0`
       * `profit_factor >= 1.50`
       * `leave_best_trade_out_net_usd > 0.0` (anti-outlier guard)
       * `bootstrap CI95_lo > 0.0` across market-clustered closed trades
     - Failed/negative sleeves (`ZERO_FEE_LIVE_L2_OBI_SNAPBACK__PRE_EXIT`, `HYP_007R_*`) are
       explicitly excluded from live auto-promotion.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
from pathlib import Path
import random
import re
import sqlite3
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.polymarket_research.r0_shadow_tournament_models import (
    PROMOTED_LIQUID_R0_TRACKS,
    PROMOTED_LIQUID_R0_TRACK_SET,
    R0_TOURNAMENT_TRACK_IDS,
)
from src.polymarket_research.sleeve_registry import (
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE,
)

# Wave B Barbell auto-graduation thresholds (clustered by independent event/date)
BARBELL_LIVE_ELIGIBLE_SPECS: Dict[str, Dict[str, Any]] = {
    "T2B_SPORTS_SHARP_ANCHOR": {
        "min_clusters": 25,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T2C_DERIBIT_IV_AND_MACRO_LADDERS": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "S4A_DISPUTED_COMPLETE_SET_MERGE": {
        "min_clusters": 15,
        "min_pf": 99.0,
        "min_bss": -1.0,
        "require_zero_losses": True,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.050,
        "scaled_nav_pct": 0.080,
    },
    "T2E_EQUITY_COMMODITY_IV_NO": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T2G_ALTCOIN_CONSERVATIVE_VOL_NO": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T3A_GLOBAL_ENSEMBLE_WEATHER_NO": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T2D_MENTIONS_AND_HAWKES_COUNTS": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T3C_SIBLING_LIQUIDITY_VACUUM": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T3E_LIVE_METAR_WEATHER_LOCK": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4B_STRIKE_LADDER_CONVEXITY_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4C_MIDRANGE_DERIBIT_IV_SKEW": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4D_FAVORITE_LONGSHOT_BIAS_NO": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4E_SPORTS_HEAVY_FAV_MAKER": {
        "min_clusters": 25,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4F_LIVE_SCOREBOARD_WINPROB": {
        "min_clusters": 25,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4G_ESPORTS_BO3_MATH_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4H_KALSHI_ORACLE_LAG": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T4I_CLOSING_HOUR_DRIFT": {
        "min_clusters": 25,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    # PCL-056 Wave-3 Profit-Prioritized Net-New Tournament Expansion
    "T5A_SMART_MONEY_COHORT_FLOW": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5C_SPORTS_ALT_LINE_CURVE_RV": {
        "min_clusters": 25,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5D_ORNN_ASIAN_AVG_COMPUTE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5E_FED_SOFR_AND_SUM_CONVOLUTION": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5F_MULTI_VERTICAL_ACCUMULATORS": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5I_NEGRISK_ELIMINATION_SPILLOVER": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    # PCL-074 Wave-5 Creative High-Velocity Profit-Maximizing Tournament Expansion
    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    # PCL-091 Wave-7 Uncorrelated Kalshi Extended & Tennis Tree Shadow Expansion (4 tracks)
    "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T8B_KALSHI_TENNIS_SHARP_ORACLE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    # PCL-095 Wave-8 High-ROI Uncorrelated Shadow Expansion (4 tracks; shadow-only until promoted)
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    # PCL-109 Wave-9 High-EV Orthogonal Shadow Expansion + PCL-116 Compact Pinnacle Soccer (5 tracks; shadow-only until promoted)
    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.025,
        "scaled_nav_pct": 0.040,
    },
    "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK": {
        "min_clusters": 20,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR": {
        "min_clusters": 15,
        "min_pf": 1.35,
        "min_bss": 0.03,
        "require_zero_losses": False,
        "require_lbo_positive": True,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.050,
    },
    "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR": {
        "min_clusters": 10,
        "min_pf": 1.35,
        "min_bss": 0.02,
        "require_zero_losses": False,
        "require_lbo_positive": False,
        "canary_nav_pct": 0.030,
        "scaled_nav_pct": 0.045,
    },
    # PCL-077 Wave-6 + PCL-091/095/134/137/139/140 Pure-R0 Riskless Arbitrage Shadow Expansion (R0_01..R0_44; `0` losses required!)
    **{
        _r0_tid: {
            "min_clusters": 15,
            "min_pf": 99.0,
            "min_bss": -1.0,
            "require_zero_losses": True,
            "require_lbo_positive": True,
            "canary_nav_pct": 0.040,
            "scaled_nav_pct": 0.070,
            **(
                {"max_station_nav_pct": 0.15}
                if _r0_tid == "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX"
                else {}
            ),
        }
        for _r0_tid in R0_TOURNAMENT_TRACK_IDS
    },
}

# Directional Alpha auto-graduation thresholds (only positive-PF hold sleeves wired)
DEFAULT_MIN_CLV_BPS_NON_R0 = 100.0
PCL157_SHADOW_REPAIR_EPOCH_TS: float = 1797145800.0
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
}
DIRECTIONAL_LIVE_ELIGIBLE_SLEEVES: Tuple[str, ...] = (
    "P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD",
    "P1_SHORT_OVERREACTION_REVERSION__HOLD",
)
DIRECTIONAL_MIN_DAYS_ELAPSED = 14.0
DIRECTIONAL_MIN_CLOSED_TRADES = 25
DIRECTIONAL_MIN_DISTINCT_MARKETS = 10
DIRECTIONAL_MIN_PROFIT_FACTOR = 1.50
DIRECTIONAL_CANARY_NAV_PCT = 0.030
DIRECTIONAL_SCALED_NAV_PCT = 0.050


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        f = float(val)
        return f if math.isfinite(f) else float(default)
    except (TypeError, ValueError):
        return float(default)


def _parse_iso_ts(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else 0.0
    s = str(val).strip()
    if not s:
        return 0.0
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def bootstrap_ci95_lo(values: Sequence[float], *, n_boot: int = 1000, seed: int = 20261130) -> float:
    """Deterministic cluster/market bootstrap 5th-percentile lower bound on mean PnL."""
    n = len(values)
    if n < 2:
        return -999.0
    rng = random.Random(seed + n)
    vals = [float(v) for v in values]
    means: List[float] = []
    for _ in range(max(200, int(n_boot))):
        s = 0.0
        for _ in range(n):
            s += vals[rng.randrange(n)]
        means.append(s / n)
    means.sort()
    idx = max(0, min(len(means) - 1, int(0.05 * len(means))))
    return round(means[idx], 6)


def compute_brier_skill_score(rows: Sequence[Tuple[float, float, float]]) -> float:
    """Brier Skill Score comparing `(p_model, p_market, outcome_0_1)` against Polymarket entry price."""
    if not rows:
        return 0.0
    bs_m = sum((pm - y) ** 2 for pm, _, y in rows) / len(rows)
    bs_ref = sum((pk - y) ** 2 for _, pk, y in rows) / len(rows)
    if bs_ref <= 1e-9:
        return 0.0
    return round(1.0 - (bs_m / bs_ref), 4)


def evaluate_barbell_tournament_graduation(
    barbell_state: Optional[Mapping[str, Any]],
    *,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Evaluates all Wave B Barbell tracks in `barbell_shadow_state.json` and emits deterministic
    auto-promotion verdicts for prod-wired tracks (`T2B`, `T2C`, `S4A`).
    """
    now_f = float(time.time() if now_ts is None else now_ts)
    if not isinstance(barbell_state, Mapping):
        return {
            "status": "NO_STATE",
            "hours_elapsed": 0.0,
            "updated_age_sec": None,
            "stale": True,
            "ready_tracks": [],
            "tracks": {},
        }

    started_ts = _sf(barbell_state.get("started_ts"), now_f)
    updated_ts = _sf(barbell_state.get("updated_ts"), 0.0)
    hours_el = round(max(0.0, (now_f - started_ts) / 3600.0), 2) if started_ts > 0 else 0.0
    upd_age = round(max(0.0, now_f - updated_ts), 1) if updated_ts > 0 else None
    stale = bool(upd_age is None or upd_age > 1800.0)
    tracks_raw_in = barbell_state.get("tracks") if isinstance(barbell_state.get("tracks"), Mapping) else {}
    tracks_raw: Dict[str, Any] = dict(tracks_raw_in)
    if tracks_raw and "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR" not in tracks_raw:
        tracks_raw["DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"] = {}

    out_tracks: Dict[str, Dict[str, Any]] = {}
    ready_tracks: List[str] = []

    for tid, tr in tracks_raw.items():
        if not isinstance(tr, Mapping):
            continue
        raw_closed_all = [c for c in (tr.get("closed_trades") or []) if isinstance(c, Mapping)]
        _tr_epoch = float(SHADOW_REPAIR_EPOCH_TS_BY_TRACK.get(tid, 0.0) or 0.0)
        _use_tr_epoch = bool(_tr_epoch > 0.0 and started_ts > 0.0 and started_ts < _tr_epoch <= updated_ts)
        _use_clv_epoch = bool(started_ts > 0.0 and started_ts < PCL157_SHADOW_REPAIR_EPOCH_TS <= updated_ts)
        if _use_tr_epoch:
            closed = [
                c for c in raw_closed_all
                if not (0.0 < (_sf(c.get("opened_ts"), 0.0) or _sf(c.get("closed_ts"), 0.0)) < _tr_epoch)
            ]
        else:
            closed = raw_closed_all
        archived_pre_repair_n = len(raw_closed_all) - len(closed)
        open_n = len(tr.get("open_positions") or {}) if isinstance(tr.get("open_positions"), Mapping) else 0
        resting_n = len(tr.get("resting_quotes") or {}) if isinstance(tr.get("resting_quotes"), Mapping) else 0

        by_cluster: Dict[str, float] = {}
        by_cluster_15x: Dict[str, float] = {}
        wins, losses = 0, 0
        gross_win, gross_loss = 0.0, 0.0
        brier_rows: List[Tuple[float, float, float]] = []
        clv_vals: List[float] = []

        for rec in closed:
            cid = str(rec.get("cluster_id") or rec.get("market_id") or "").strip() or f"T_{len(by_cluster)}"
            # PCL-048 [P0-2]: Collapse legacy pre-PCL-044 per-market `CRYPTO_IV:<ASSET>:<numeric_mid>`
            # cluster IDs to daily `CRYPTO_IV:<ASSET>:<YYYY-MM-DD>` so same-day multi-strike bets are 1 cluster.
            _m_legacy_iv = re.match(r"^CRYPTO_IV:([A-Za-z0-9_-]+):(\d+)$", cid)
            if _m_legacy_iv:
                _iv_asset = _m_legacy_iv.group(1).upper()
                _iv_day = ""
                for _dt_k in ("closed_utc", "opened_utc"):
                    _dt_raw = str(rec.get(_dt_k) or "").strip()
                    if len(_dt_raw) >= 10 and _dt_raw[4:5] == "-" and _dt_raw[7:8] == "-":
                        _iv_day = _dt_raw[:10]
                        break
                if not _iv_day:
                    for _ts_k in ("closed_ts", "opened_ts"):
                        _ts_v = _sf(rec.get(_ts_k), 0.0)
                        if _ts_v > 1_000_000_000.0:
                            _iv_day = datetime.fromtimestamp(_ts_v, tz=timezone.utc).strftime("%Y-%m-%d")
                            break
                if _iv_day:
                    cid = f"CRYPTO_IV:{_iv_asset}:{_iv_day}"
            pnl = _sf(rec.get("realized_pnl_usd"))
            pnl_15x = _sf(rec.get("realized_pnl_15x_usd"), pnl)
            by_cluster[cid] = by_cluster.get(cid, 0.0) + pnl
            by_cluster_15x[cid] = by_cluster_15x.get(cid, 0.0) + pnl_15x
            if pnl > 1e-9:
                wins += 1
                gross_win += pnl
            elif pnl < -1e-9:
                losses += 1
                gross_loss += abs(pnl)
            if rec.get("outcome") in (0, 1, 0.0, 1.0) and rec.get("p_model") is not None and rec.get("entry_px") is not None:
                brier_rows.append((_sf(rec["p_model"]), _sf(rec["entry_px"]), _sf(rec["outcome"])))
            _clv_cand = rec.get("clv_bps")
            if _use_clv_epoch:
                _rsn_r = str(rec.get("exit_reason") or "")
                _ep_r = _sf(rec.get("entry_px"), -1.0)
                _cl_ts_r = _sf(rec.get("closed_ts"), 0.0)
                if _clv_cand is None and 0.001 <= _ep_r <= 0.999 and _rsn_r.startswith(("EARLY_RECYCLE_", "TIME_RECYCLE_")):
                    _ex_r = _sf(rec.get("clv_close_p_side"), _sf(rec.get("exit_px"), -1.0))
                    if 0.005 <= _ex_r <= 0.995:
                        _clv_cand = round((_ex_r - _ep_r) * 10000.0, 2)
                elif (
                    _clv_cand is not None
                    and _sf(rec.get("game_start_ts"), 0.0) <= 0.0
                    and 0.0 < _cl_ts_r < PCL157_SHADOW_REPAIR_EPOCH_TS
                ):
                    _clv_cand = rec.get("markout_1h_bps")
            if _clv_cand is not None and not isinstance(_clv_cand, bool):
                _cv_f = _sf(_clv_cand, float("nan"))
                if math.isfinite(_cv_f):
                    clv_vals.append(_cv_f)

        n_trades = len(closed)
        clv_n = len(clv_vals)
        avg_clv_bps: Optional[float] = round(sum(clv_vals) / clv_n, 2) if clv_n > 0 else None
        n_clusters = len(by_cluster)
        tot_pnl = round(sum(by_cluster.values()), 4)
        tot_pnl_15x = round(sum(by_cluster_15x.values()), 4)
        pf = round(gross_win / max(1e-6, gross_loss), 3) if gross_loss > 1e-9 else (99.0 if gross_win > 1e-9 else 0.0)
        wr = round(100.0 * wins / max(1, wins + losses), 1)
        cluster_vals = list(by_cluster.values())
        ci95 = bootstrap_ci95_lo(cluster_vals) if n_clusters >= 2 else -999.0
        lbo_pnl = round(tot_pnl - max(cluster_vals), 4) if n_clusters >= 2 else 0.0
        bss = compute_brier_skill_score(brier_rows) if brier_rows else 0.0

        spec = BARBELL_LIVE_ELIGIBLE_SPECS.get(tid)
        live_wired = spec is not None and tid in BARBELL_TRACK_TO_LIVE_SLEEVE
        if live_wired and spec is not None:
            req_n = int(spec["min_clusters"])
            min_clv_req = float(spec.get("min_clv_bps", DEFAULT_MIN_CLV_BPS_NON_R0))
            _clv_ok = (
                True
                if (spec["require_zero_losses"] or clv_n == 0)
                else (avg_clv_bps is not None and avg_clv_bps >= min_clv_req)
            )
            checks = {
                "min_clusters_met": n_clusters >= req_n,
                "pnl_positive": tot_pnl > 0.0,
                "stress_15x_positive": tot_pnl_15x > 0.0,
                "pf_ok": (losses == 0 and tot_pnl > 0.0) if spec["require_zero_losses"] else (pf >= float(spec["min_pf"])),
                "ci95_lo_positive": True if spec["require_zero_losses"] else (ci95 > 0.0),
                "bss_ok": True if float(spec["min_bss"]) < 0.0 else (bss >= float(spec["min_bss"])),
                "leave_best_cluster_out_positive": (lbo_pnl > 0.0) if spec["require_lbo_positive"] else True,
                "clv_positive_ok": _clv_ok,
            }
            if not checks["min_clusters_met"]:
                verdict = "COLLECTING"
            elif all(checks.values()):
                verdict = "READY_FOR_CANARY_GRADUATION"
                ready_tracks.append(tid)
            else:
                verdict = "FAIL_KEEP_SHADOW"
            manifest = (
                {
                    "domain": "BARBELL_WAVE_B",
                    "track_id": tid,
                    "live_sleeve": BARBELL_TRACK_TO_LIVE_SLEEVE[tid],
                    "canary_nav_pct": float(spec["canary_nav_pct"]),
                    "scaled_nav_pct": float(spec["scaled_nav_pct"]),
                }
                if verdict == "READY_FOR_CANARY_GRADUATION"
                else None
            )
        else:
            req_n = 50
            checks = {"live_adapter_wired": False}
            verdict = "OBSERVATION_ONLY"
            manifest = None

        out_tracks[tid] = {
            "track": tid,
            "live_wired": live_wired,
            "live_sleeve": BARBELL_TRACK_TO_LIVE_SLEEVE.get(tid, ""),
            "open_positions": open_n,
            "resting_quotes": resting_n,
            "n_trades": n_trades,
            "n_clusters": n_clusters,
            "required_clusters": req_n,
            "wins": wins,
            "losses": losses,
            "win_rate_pct": wr,
            "realized_pnl_usd": tot_pnl,
            "stress_15x_pnl_usd": tot_pnl_15x,
            "profit_factor": pf,
            "ci95_lo_cluster_usd": ci95,
            "leave_best_cluster_out_usd": lbo_pnl,
            "bss": bss,
            "clv_n": clv_n,
            "avg_clv_bps": avg_clv_bps,
            "archived_pre_repair_trades": archived_pre_repair_n,
            "checks": checks,
            "verdict": verdict,
            "promotion_manifest": manifest,
        }

    top_st = (
        "READY_FOR_CANARY_GRADUATION"
        if ready_tracks
        else ("COLLECTING" if any(t["verdict"] == "COLLECTING" for t in out_tracks.values()) else "NO_GRADUATION")
    )
    return {
        "status": top_st,
        "hours_elapsed": hours_el,
        "updated_age_sec": upd_age,
        "stale": stale,
        "ready_tracks": ready_tracks,
        "tracks": out_tracks,
    }


def evaluate_directional_alpha_graduation(
    db_path: Path,
    *,
    now_ts: Optional[float] = None,
    status_doc: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evaluates Directional Alpha shadow sleeves directly from `shadow_research.sqlite3` in read-only mode
    and emits deterministic auto-promotion verdicts for `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD` and
    `P1_SHORT_OVERREACTION_REVERSION__HOLD`.
    """
    now_f = float(time.time() if now_ts is None else now_ts)
    p = Path(db_path)
    if not p.exists():
        return {
            "status": "NO_DB",
            "days_elapsed": 0.0,
            "updated_age_sec": None,
            "stale": True,
            "ready_sleeves": [],
            "sleeves": {},
        }

    upd_age: Optional[float] = None
    if isinstance(status_doc, Mapping):
        u_ts = _parse_iso_ts(status_doc.get("updated_at_utc"))
        if u_ts > 0.0:
            upd_age = round(max(0.0, now_f - u_ts), 1)
    if upd_age is None:
        try:
            upd_age = round(max(0.0, now_f - p.stat().st_mtime), 1)
        except Exception:
            upd_age = None
    stale = bool(upd_age is None or upd_age > 3600.0)

    conn: Optional[sqlite3.Connection] = None
    try:
        try:
            uri = f"file:{p.resolve().as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=3.0)
        except Exception:
            conn = sqlite3.connect(str(p), timeout=3.0)
        conn.row_factory = sqlite3.Row

        # Determine earliest shadow run start across all runs
        min_start_ts = 0.0
        try:
            row_r = conn.execute("SELECT MIN(started_at_utc) AS min_s FROM shadow_runs").fetchone()
            if row_r and row_r["min_s"]:
                min_start_ts = _parse_iso_ts(row_r["min_s"])
        except Exception:
            pass

        rows = conn.execute(
            """
            SELECT strategy_id, market_id, status, opened_at_utc, closed_at_utc,
                   entry_cost_with_fees_usd, realized_net_pnl_usd, unrealized_mtb_pnl_usd
            FROM shadow_positions
            """
        ).fetchall()
    except Exception as exc:
        return {
            "status": f"DB_ERROR:{exc}",
            "days_elapsed": 0.0,
            "updated_age_sec": upd_age,
            "stale": True,
            "ready_sleeves": [],
            "sleeves": {},
        }
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    by_sleeve: Dict[str, List[Mapping[str, Any]]] = {}
    earliest_open = min_start_ts
    for r in rows:
        sid = str(r["strategy_id"] or "").strip()
        if not sid:
            continue
        by_sleeve.setdefault(sid, []).append(dict(r))
        o_ts = _parse_iso_ts(r["opened_at_utc"])
        if o_ts > 0.0 and (earliest_open <= 0.0 or o_ts < earliest_open):
            earliest_open = o_ts

    # Ensure eligible sleeves always appear even if 0 trades yet
    for el_s in DIRECTIONAL_LIVE_ELIGIBLE_SLEEVES:
        by_sleeve.setdefault(el_s, [])

    days_el = round(max(0.0, (now_f - earliest_open) / 86400.0), 2) if earliest_open > 0.0 else 0.0
    out_sleeves: Dict[str, Dict[str, Any]] = {}
    ready_sleeves: List[str] = []

    for sid, s_rows in sorted(by_sleeve.items()):
        open_rows = [r for r in s_rows if str(r.get("status") or "").upper() in ("OPEN", "DISPUTED_HAIRCUITED")]
        closed_rows = [r for r in s_rows if str(r.get("status") or "").upper() not in ("OPEN", "DISPUTED_HAIRCUITED")]
        wins, losses = 0, 0
        gross_win, gross_loss = 0.0, 0.0
        trade_pnls: List[float] = []
        by_mkt: Dict[str, float] = {}
        for r in closed_rows:
            pnl = _sf(r.get("realized_net_pnl_usd"))
            trade_pnls.append(pnl)
            mk = str(r.get("market_id") or "") or f"M_{len(by_mkt)}"
            by_mkt[mk] = by_mkt.get(mk, 0.0) + pnl
            if pnl > 1e-9:
                wins += 1
                gross_win += pnl
            elif pnl < -1e-9:
                losses += 1
                gross_loss += abs(pnl)
        unrl_pnl = round(sum(_sf(r.get("unrealized_mtb_pnl_usd")) for r in open_rows), 4)
        real_pnl = round(sum(trade_pnls), 4)
        n_closed = len(closed_rows)
        n_mkts = len(by_mkt)
        pf = round(gross_win / max(1e-6, gross_loss), 3) if gross_loss > 1e-9 else (99.0 if gross_win > 1e-9 else 0.0)
        wr = round(100.0 * wins / max(1, wins + losses), 1)
        lbo_net = round(real_pnl - max(trade_pnls), 4) if n_closed >= 2 else 0.0
        ci95 = bootstrap_ci95_lo(list(by_mkt.values())) if n_mkts >= 2 else -999.0

        eligible = sid in DIRECTIONAL_LIVE_ELIGIBLE_SLEEVES and sid in DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE
        if eligible:
            checks = {
                "days_met": days_el >= DIRECTIONAL_MIN_DAYS_ELAPSED,
                "min_closed_met": n_closed >= DIRECTIONAL_MIN_CLOSED_TRADES,
                "min_markets_met": n_mkts >= DIRECTIONAL_MIN_DISTINCT_MARKETS,
                "realized_pnl_positive": real_pnl > 0.0,
                "pf_ok": pf >= DIRECTIONAL_MIN_PROFIT_FACTOR,
                "leave_best_trade_out_positive": lbo_net > 0.0,
                "ci95_lo_positive": ci95 > 0.0,
            }
            if not (checks["days_met"] and checks["min_closed_met"] and checks["min_markets_met"]):
                verdict = "COLLECTING"
            elif all(checks.values()):
                verdict = "READY_FOR_CANARY_GRADUATION"
                ready_sleeves.append(sid)
            else:
                verdict = "FAIL_KEEP_SHADOW"
            manifest = (
                {
                    "domain": "DIRECTIONAL_ALPHA",
                    "sleeve_id": sid,
                    "live_sleeve": DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE[sid],
                    "canary_nav_pct": DIRECTIONAL_CANARY_NAV_PCT,
                    "scaled_nav_pct": DIRECTIONAL_SCALED_NAV_PCT,
                }
                if verdict == "READY_FOR_CANARY_GRADUATION"
                else None
            )
        else:
            checks = {"live_eligible": False}
            verdict = "EXCLUDED_NOT_ELIGIBLE"
            manifest = None

        out_sleeves[sid] = {
            "sleeve": sid,
            "live_wired": eligible,
            "live_sleeve": DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE.get(sid, ""),
            "days_elapsed": days_el,
            "required_days": DIRECTIONAL_MIN_DAYS_ELAPSED,
            "open_positions": len(open_rows),
            "closed_trades": n_closed,
            "required_closed": DIRECTIONAL_MIN_CLOSED_TRADES,
            "distinct_markets": n_mkts,
            "required_markets": DIRECTIONAL_MIN_DISTINCT_MARKETS,
            "wins": wins,
            "losses": losses,
            "win_rate_pct": wr,
            "realized_net_pnl_usd": real_pnl,
            "unrealized_mtb_pnl_usd": unrl_pnl,
            "profit_factor": pf,
            "leave_best_trade_out_net_usd": lbo_net,
            "ci95_lo_usd": ci95,
            "checks": checks,
            "verdict": verdict,
            "promotion_manifest": manifest,
        }

    top_st = (
        "READY_FOR_CANARY_GRADUATION"
        if ready_sleeves
        else ("COLLECTING" if any(s["verdict"] == "COLLECTING" for s in out_sleeves.values()) else "NO_GRADUATION")
    )
    return {
        "status": top_st,
        "days_elapsed": days_el,
        "updated_age_sec": upd_age,
        "stale": stale,
        "ready_sleeves": ready_sleeves,
        "sleeves": out_sleeves,
    }


def render_extended_tournaments_markdown(
    barbell_eval: Optional[Mapping[str, Any]],
    directional_eval: Optional[Mapping[str, Any]],
    domains_state: Optional[Mapping[str, Any]] = None,
    *,
    active_live_barbell_tracks: Optional[Sequence[str]] = None,
    active_live_directional_sleeves: Optional[Sequence[str]] = None,
) -> str:
    """Renders Wave B Barbell & Directional Alpha graduation progress tables for Unified Report."""
    lines: List[str] = []
    ds = domains_state if isinstance(domains_state, Mapping) else {}
    bb_live = ds.get("barbell_tracks") if isinstance(ds.get("barbell_tracks"), Mapping) else {}
    dir_live = ds.get("directional_sleeves") if isinstance(ds.get("directional_sleeves"), Mapping) else {}
    bb_cfg_live = {str(x).strip() for x in (active_live_barbell_tracks or ()) if str(x).strip()}
    dir_cfg_live = {str(x).strip() for x in (active_live_directional_sleeves or ()) if str(x).strip()}

    if isinstance(barbell_eval, Mapping):
        lines.extend([
            "",
            "## 4. Wave B Barbell Shadow Arena Auto-Graduation (`PCL-050` Expanded Live-Wired Contenders)",
            f"- **Status:** `{barbell_eval.get('status')}` | **Elapsed:** `{_sf(barbell_eval.get('hours_elapsed')):.1f}h` | **Stale:** `{bool(barbell_eval.get('stale'))}`",
            "- **Auto-Promotion Gate:** `>= 20` independent clusters (`25` for sports/drift, `15` for pure-R0 `S4A`), `PF >= 1.35`, `1.5x > 0`, `CI95_lo > 0`, `BSS >= 0.03`, `LBO > 0` -> Stage-1 Canary (`3%` NAV clip, isolated `$7.50/d` breaker).",
            "",
            "| Track | Live Wired | Clusters | W/L | Realized | 1.5x Stress | PF | BSS | CI95_lo | Gate Verdict | Live State |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for tid, ev in sorted((barbell_eval.get("tracks") or {}).items()):
            dom_st_b = str((bb_live.get(tid) or {}).get("status") or "").strip()
            if dom_st_b in {"GRADUATED", "GRADUATED_CANARY"}:
                lv_st = dom_st_b
            elif tid in bb_cfg_live:
                lv_st = "LIVE_OWNER_PROMOTED"
            else:
                lv_st = dom_st_b or ("ARMED_WAITING" if ev.get("live_wired") else "SHADOW_ONLY")
            lines.append(
                f"| `{tid}` | `{'YES' if ev.get('live_wired') else 'NO'}` | `{ev.get('n_clusters', 0)}/{ev.get('required_clusters', 50)}` "
                f"| `{ev.get('wins', 0)}W/{ev.get('losses', 0)}L` | `${_sf(ev.get('realized_pnl_usd')):+.2f}` "
                f"| `${_sf(ev.get('stress_15x_pnl_usd')):+.2f}` | `{_sf(ev.get('profit_factor')):.2f}` "
                f"| `{_sf(ev.get('bss')):+.3f}` | `{_sf(ev.get('ci95_lo_cluster_usd')):+.2f}` "
                f"| **{ev.get('verdict')}** | `{lv_st}` |"
            )

    if isinstance(directional_eval, Mapping):
        lines.extend([
            "",
            "## 5. Directional Alpha Shadow Auto-Graduation (`P3`, `P1` Wired)",
            f"- **Status:** `{directional_eval.get('status')}` | **Elapsed:** `{_sf(directional_eval.get('days_elapsed')):.1f}d / {DIRECTIONAL_MIN_DAYS_ELAPSED:.0f}d` | **Stale:** `{bool(directional_eval.get('stale'))}`",
            f"- **Auto-Promotion Gate:** `>= {DIRECTIONAL_MIN_DAYS_ELAPSED:.0f}d`, `>= {DIRECTIONAL_MIN_CLOSED_TRADES}` closed trades, `>= {DIRECTIONAL_MIN_DISTINCT_MARKETS}` markets, `PF >= {DIRECTIONAL_MIN_PROFIT_FACTOR:.2f}`, `LBO > 0`, `CI95_lo > 0` -> Stage-1 Canary (`3%` NAV clip, isolated `$7.50/d` breaker).",
            "",
            "| Sleeve | Live Wired | Closed (Mkts) | W/L | Realized | Unrealized | PF | LBO Net | CI95_lo | Gate Verdict | Live State |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for sid, ev in sorted((directional_eval.get("sleeves") or {}).items()):
            dom_st_d = str((dir_live.get(sid) or {}).get("status") or "").strip()
            if dom_st_d in {"GRADUATED", "GRADUATED_CANARY"}:
                lv_st = dom_st_d
            elif sid in dir_cfg_live:
                lv_st = "LIVE_OWNER_PROMOTED"
            else:
                lv_st = dom_st_d or ("ARMED_WAITING" if ev.get("live_wired") else "EXCLUDED")
            lines.append(
                f"| `{sid}` | `{'YES' if ev.get('live_wired') else 'NO'}` | `{ev.get('closed_trades', 0)}/{ev.get('required_closed', 25)} ({ev.get('distinct_markets', 0)}/{ev.get('required_markets', 10)})` "
                f"| `{ev.get('wins', 0)}W/{ev.get('losses', 0)}L` | `${_sf(ev.get('realized_net_pnl_usd')):+.2f}` "
                f"| `${_sf(ev.get('unrealized_mtb_pnl_usd')):+.2f}` | `{_sf(ev.get('profit_factor')):.2f}` "
                f"| `${_sf(ev.get('leave_best_trade_out_net_usd')):+.2f}` | `{_sf(ev.get('ci95_lo_usd')):+.2f}` "
                f"| **{ev.get('verdict')}** | `{lv_st}` |"
            )

    return "\n".join(lines) + ("\n" if lines else "")
