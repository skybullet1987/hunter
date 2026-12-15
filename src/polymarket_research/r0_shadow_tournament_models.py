"""
DOMINUS — Wave-5 Pure-R0 Riskless Arbitrage Shadow Tournament Engine
(`src/polymarket_research/r0_shadow_tournament_models.py`).

Implements 32 mathematically proven Pure-R0 Riskless Arbitrage & Verified Post-Clinch
models (`R0_01` .. `R0_32`) for 24/7 read-only shadow tournament testing inside
`scripts/barbell_shadow_arena.py` (`polymarket-barbell-shadow-arena.service`).

Unconditional R0 Non-Negative State-Space Payoff Invariant:
  For every candidate emitted by `R0_01`..`R0_32`, across ALL resolution states w in Omega:
      min_{w in Omega} V_T(w) >= $1.00 per equal net share q,
      Net Cost per share (inclusive of Protocol V2/V3 fees + Finland RTT drift) <= $0.985
      ($0.990 on verified 0%-fee schedules; $0.992 on verified post-clinch single-leg locks),
      AND 1.5x Cost-Stress Net Cost per share < $0.9985 (strictly profitable at 1.5x stress).

Hard Operational & Safety Guards:
  1. Pure Python stdlib + `market_math_and_ticks.py` ONLY (< 2 MiB RSS, D-010 swapless safe).
  2. Permanent D-001 KMIA exclusion (`6707502`, `6707503`, `KMIA`, `Miami` weather blocked)
     and universal `umaResolutionStatus != "disputed"` fail-closed check.
  3. Exact Equal-Net-Share L2 Sweep (`q_net_A == q_net_B >= 5.0` shares) AND per-leg CLOB
     marketable minimum notional (`spent_leg >= $1.02 > $1.00` min size) on EVERY leg.
  4. Dual execution modes on 2-leg boxes:
       - `R0_TAKER_BOX`: Immediate L2 dual-ask sweep when `eff_px_1 + eff_px_2 <= max_cost`.
       - `R0_MAKER_ANCHOR_BOX`: Non-buried (`lim_px >= best_bid`) `0%`-fee `POST_ONLY_MAKER`
         anchor on Leg 1 backed by `>= 1.5x` L2 ask depth on Leg 2.
  5. Zero unapproved network hosts, zero credentials, and 100% shadow-only default state.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from src.polymarket_research.market_math_and_ticks import (
    CANONICAL_FEE_SCHEDULES_BPS,
    CANONICAL_REBATE_RATES,
    canonical_tick_size,
    snap_price_to_tick,
)

FROZEN_KMIA_MARKET_IDS: frozenset[str] = frozenset({"6707502", "6707503"})
MIN_ORDER_SHARES: float = 5.0
MIN_LEG_NOTIONAL_USD: float = 1.02  # Strictly above Polymarket CLOB $1.00 marketable BUY floor
DEFAULT_R0_VIRTUAL_NAV_USD: float = 1000.0
DEFAULT_R0_GRAD_MIN_CLUSTERS: int = 15

# Canonical 32 Pure-R0 Shadow Tournament Tracks -> Graduated Live Sleeve Identifiers
# (Disjoint from `PURE_R0_CORE_SLEEVES` to satisfy `verify_prod_runtime_contracts.py`!)
R0_TRACK_TO_LIVE_SLEEVE: Dict[str, str] = {
    # Family I: Cross-Strike, Range-Partition & Path-Inclusion Price Dominance (7)
    "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE": "BARBELL_R0_01_CRYPTO_STRIKE_DOM",
    "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE": "BARBELL_R0_02_EQ_CMDTY_STRIKE_DOM",
    "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX": "BARBELL_R0_03_RANGE_SUBSET_LOW_DOM",
    "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX": "BARBELL_R0_04_RANGE_DISJOINT_HIGH_DOM",
    "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX": "BARBELL_R0_05_CLOSE_TO_HIT_DOM",
    "R0_06_UP_BARRIER_MONOTONICITY_BOX": "BARBELL_R0_06_UP_BARRIER_DOM",
    "R0_07_DOWN_BARRIER_MONOTONICITY_BOX": "BARBELL_R0_07_DOWN_BARRIER_DOM",
    # Family II: Calendar, Horizon & Cumulative Window Inclusion (5)
    "R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX": "BARBELL_R0_08_DEADLINE_CAL_DOM",
    "R0_09_CROSS_HORIZON_BARRIER_INCLUSION_BOX": "BARBELL_R0_09_HORIZON_BARRIER_DOM",
    "R0_10_EARTHQUAKE_COUNT_THRESHOLD_LADDER_BOX": "BARBELL_R0_10_QUAKE_LADDER_DOM",
    "R0_11_ORNN_COMPUTE_STRIKE_MONOTONICITY_BOX": "BARBELL_R0_11_ORNN_STRIKE_DOM",
    "R0_12_MACRO_RATE_THRESHOLD_DOMINANCE_BOX": "BARBELL_R0_12_MACRO_THRESH_DOM",
    # Family III: Closed NegRisk Multi-Outcome Partition & 2-Leg NO Mutual Exclusion (6)
    "R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET": "BARBELL_R0_13_NR_ALL_YES_PAR",
    "R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX": "BARBELL_R0_14_NR_2LEG_NO_BOX",
    "R0_15_FED_DECISION_PARTITION_COMPLETE_BOX": "BARBELL_R0_15_FED_PARTITION_BOX",
    "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX": "BARBELL_R0_16_WX_2LEG_NO_BOX",
    "R0_17_COUNT_PARTITION_DISJOINT_NO_PAIR_BOX": "BARBELL_R0_17_COUNT_2LEG_NO_BOX",
    "R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY": "BARBELL_R0_18_SOCCER_1X2_PAR",
    # Family IV: Sports, Soccer, Esports & Combat Exact Rulebook Dominance (8)
    "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR": "BARBELL_R0_19_ML_SPREAD_DOM",
    "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX": "BARBELL_R0_20_ALT_SPREAD_DOM",
    "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX": "BARBELL_R0_21_ALT_TOTAL_DOM",
    "R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY": "BARBELL_R0_22_SOCCER_AH05_DOM",
    "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX": "BARBELL_R0_23_SOCCER_BTTS_O15_DOM",
    "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE": "BARBELL_R0_24_ESPORTS_MAP_DOM",
    "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX": "BARBELL_R0_25_ESPORTS_POSTM1_PAR",
    "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE": "BARBELL_R0_26_UFC_DIST_DOM",
    # Family V: Deterministic Arithmetic / Physical / Monotonic Post-Clinch Locks (4)
    "R0_27_ORNN_SETTLED_SUM_ARITHMETIC_FLOOR_LOCK": "BARBELL_R0_27_ORNN_FLOOR_LOCK",
    "R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK": "BARBELL_R0_28_USGS_COUNT_LOCK",
    "R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK": "BARBELL_R0_29_XTRACKER_COUNT_LOCK",
    "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK": "BARBELL_R0_30_METAR_STRICT_LOCK",
    # Family VI: Post-Final Official Scoreboard Bond & Cross-Event Proposition Parity (2)
    "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND": "BARBELL_R0_31_FINAL_SCORE_BOND",
    "R0_32_EXACT_CROSS_EVENT_DUPLICATE_PARITY_BOX": "BARBELL_R0_32_CROSS_EVENT_PARITY",
    # PCL-091 Wave-7 Pure-R0 Tennis, Soccer Equivalence & Player-Prop Ladder Dominance (3)
    "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE": "BARBELL_R0_33_TENNIS_SET_DOM",
    "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX": "BARBELL_R0_34_SOCCER_DC_CS_BOX",
    "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX": "BARBELL_R0_35_PROP_LADDER_DOM",
    # PCL-095 Wave-8 Pure-R0 Post-Event Official Actuals Deterministic Lock (1)
    "R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK": "BARBELL_R0_36_BO_STEAM_LOCK",
    # PCL-134 Wave-10 Pure-R0 Zero-Fee Deadline Calendar & Disjoint Crypto Range 2-NO Maker Boxes (2)
    "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX": "BARBELL_R0_37_ZF_DEADLINE_CAL_BOX",
    "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX": "BARBELL_R0_38_CRYPTO_RANGE_2NO_BOX",
    # PCL-137 Wave-11 Pure-R0 NegRisk Favorite-Pair Maker Convert & Cross-Market Implication Maker Boxes (2)
    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
    "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
    # PCL-139 Wave-12 Pure-R0 Sub-Period/Team-Total Corridors, NegRisk Tail Convert, Cross-Structure Parity & Hedged LP Reward Shield (4)
    "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX": "BARBELL_R0_41_SUBPERIOD_TEAM_CORRIDOR",
    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT": "BARBELL_R0_42_NR_SUBSET_TAIL_CONV",
    "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX": "BARBELL_R0_43_STANDALONE_NR_PARITY",
    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": "BARBELL_R0_44_LP_REWARD_CS_SHIELD",
}

R0_TOURNAMENT_TRACK_IDS: Tuple[str, ...] = tuple(R0_TRACK_TO_LIVE_SLEEVE.keys())
R0_TOURNAMENT_TRACK_SET: frozenset[str] = frozenset(R0_TOURNAMENT_TRACK_IDS)
R0_TOURNAMENT_LIVE_SLEEVES: frozenset[str] = frozenset(R0_TRACK_TO_LIVE_SLEEVE.values())

# Overhaul M3 + PCL-138 + PCL-139 + PCL-140: 22 Liquid R0_* Shadow Tracks Cleared for Live R0_TAKER_BOX / R0_MAKER_ANCHOR_BOX Execution
PROMOTED_LIQUID_R0_TRACKS: Tuple[str, ...] = (
    "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
    "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE",
    "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
    "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
    "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
    "R0_06_UP_BARRIER_MONOTONICITY_BOX",
    "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
    "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
    "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
    "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
    "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
    "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
    "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
    "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
    "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
    "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX",
    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
    "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
    "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
    "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
)
PROMOTED_LIQUID_R0_TRACK_SET: frozenset[str] = frozenset(PROMOTED_LIQUID_R0_TRACKS)

# Required feed tags for `scripts/evaluate_barbell_graduation.py` feed-health gating
R0_TRACK_REQUIRED_FEEDS: Dict[str, Tuple[str, ...]] = {
    tid: ("core",) for tid in R0_TOURNAMENT_TRACK_IDS
}
R0_TRACK_REQUIRED_FEEDS["R0_27_ORNN_SETTLED_SUM_ARITHMETIC_FLOOR_LOCK"] = ("core",)
R0_TRACK_REQUIRED_FEEDS["R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK"] = ("core",)
R0_TRACK_REQUIRED_FEEDS["R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK"] = ("core",)
R0_TRACK_REQUIRED_FEEDS["R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK"] = ("core",)
R0_TRACK_REQUIRED_FEEDS["R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND"] = ("core", "espn")


# ---------------------------------------------------------------------------
# Basic Numeric, Fee & Equal-Net-Share L2 Microstructure Primitives
# ---------------------------------------------------------------------------

def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        f = float(val)
        return f if math.isfinite(f) else float(default)
    except (TypeError, ValueError):
        return float(default)


def parse_iso_ts_r0(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else 0.0
    s = str(val).strip()
    if not s:
        return 0.0
    try:
        s_norm = s.replace(" ", "T", 1)
        if re.search(r"[+-]\d{2}$", s_norm):
            s_norm = s_norm + ":00"
        dt = datetime.fromisoformat(s_norm.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def _parse_r0_fee_schedule(
    fee_schedule: Any,
) -> Optional[Tuple[float, float, float]]:
    """Parses dict or JSON-string `feeSchedule` safely, rejecting NaN/Inf/negative values."""
    fs_obj: Any = fee_schedule
    if isinstance(fs_obj, str):
        s_fs = fs_obj.strip()
        if s_fs.startswith("{"):
            try:
                fs_obj = json.loads(s_fs)
            except Exception:
                return None
        else:
            return None
    if not isinstance(fs_obj, Mapping) or fs_obj.get("rate") is None or isinstance(fs_obj.get("rate"), bool):
        return None
    try:
        fs_rate = float(fs_obj["rate"])
        if not math.isfinite(fs_rate) or fs_rate < 0.0:
            return None
        exp_raw = fs_obj.get("exponent", 1.0)
        fs_exp = float(exp_raw if exp_raw is not None else 1.0)
        if not math.isfinite(fs_exp) or fs_exp < 0.5:
            fs_exp = 1.0
        reb_raw = fs_obj.get("rebateRate", fs_obj.get("rebate_rate", 0.0))
        fs_reb = float(reb_raw if reb_raw is not None else 0.0)
        if not math.isfinite(fs_reb) or fs_reb < 0.0:
            fs_reb = 0.0
        return fs_rate, fs_exp, fs_reb
    except (TypeError, ValueError):
        return None


def resolve_r0_fee_params(
    *,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: Optional[str] = None,
    fee_schedule: Any = None,
) -> Tuple[float, float, float, str]:
    """
    Canonical Protocol V2/V3 fee lookup (`P1-02`, `PCL-083` & `PCL-085` hardened):
      - Returns `0.0` when `fees_enabled is False`, or when `fee_type` is explicitly
        `"zero_fee"`/`"zero_fees"` (unless positive finite `fee_schedule` overrides).
      - Evaluates `CANONICAL_FEE_SCHEDULES_BPS` BEFORE honoring a zero `fee_schedule["rate"]` so
        a bogus/NaN `0` schedule can NEVER waive fees on `"crypto_fees"`/`"sports_fees_v3"`, while
        still honoring finite positive dict or JSON-string `fee_schedule` updates.
      - Accepts finite `fee_schedule["rate"] == 0.0` on unrecognized non-`"none"` custom tags, while
        defaulting missing/`"none"`/invalid-NaN schedules conservatively to `500 bps` (`general_fees`).
    """
    if fees_enabled is False:
        return 0.0, 1.0, 0.0, "zero_fee"
    ft = str(fee_type or "").strip().lower() if fee_type is not None else ""
    parsed_fs = _parse_r0_fee_schedule(fee_schedule)
    if ft in ("zero_fee", "zero_fees"):
        if parsed_fs is not None and parsed_fs[0] > 0.0:
            return parsed_fs[0], parsed_fs[1], parsed_fs[2], ft
        return 0.0, 1.0, 0.0, "zero_fee"
    if ft in CANONICAL_FEE_SCHEDULES_BPS:
        bps, exp = CANONICAL_FEE_SCHEDULES_BPS[ft]
        reb = float(CANONICAL_REBATE_RATES.get(ft, 0.20))
        if parsed_fs is not None and parsed_fs[0] > 0.0:
            return parsed_fs[0], parsed_fs[1], (parsed_fs[2] if parsed_fs[2] > 0.0 else reb), ft
        return bps / 10000.0, float(exp), reb, ft
    if parsed_fs is not None:
        fs_rate, fs_exp, fs_reb = parsed_fs
        if fs_rate == 0.0 and ft not in ("", "none"):
            return 0.0, 1.0, 0.0, "zero_fee"
        if fs_rate > 0.0:
            return fs_rate, fs_exp, fs_reb, (ft if ft not in ("", "none") else "gamma_fee_schedule")
    # Conservative 500 bps fallback whenever feeType is omitted or non-canonical without finite feeSchedule
    bps, exp = CANONICAL_FEE_SCHEDULES_BPS.get("general_fees", (500.0, 1.0))
    reb = float(CANONICAL_REBATE_RATES.get("general_fees", 0.25))
    return bps / 10000.0, float(exp), reb, "general_fees"


def compute_r0_buy_eff_px(
    price: float,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
    is_maker: bool = False,
    cost_stress_mult: float = 1.0,
) -> Tuple[float, float]:
    """Exact unclamped Protocol V2 BUY share-haircut effective cost per net share (`P1-03` hardened)."""
    p = max(0.0001, min(0.9999, float(price)))
    if is_maker or fee_rate <= 0.0:
        return p, 0.0
    fee_ps = float(fee_rate) * ((p * (1.0 - p)) ** float(fee_exponent)) * float(cost_stress_mult)
    haircut = fee_ps / max(1e-6, p)
    if haircut >= 0.95:
        return 2.0, fee_ps
    eff_px = p / (1.0 - haircut)
    return eff_px, fee_ps


@dataclass
class ExactNetShareSweep:
    filled: bool
    reason: str
    net_shares: float = 0.0
    gross_shares: float = 0.0
    spent_usd: float = 0.0
    eff_px: float = 0.0
    eff_px_15x: float = 0.0
    vwap_px: float = 0.0
    fee_usd: float = 0.0


def available_l2_net_shares(
    book: Any,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
    max_price: float = 0.985,
    latency_drift_cents: float = 0.15,
) -> float:
    """Computes total net shares available on `book.asks` up to `max_price`."""
    if book is None or not getattr(book, "asks", None) or not getattr(book, "bids", None):
        return 0.0
    if float(book.best_bid) >= float(book.best_ask):
        return 0.0
    tot_net = 0.0
    for px_raw, sz_raw in book.asks:
        px = float(px_raw)
        sz = float(sz_raw)
        if px > max_price + 1e-9 or sz <= 0.0:
            continue
        px_d = min(0.999, px + max(0.0, latency_drift_cents) / 100.0)
        eff_raw, _ = compute_r0_buy_eff_px(px, fee_rate=fee_rate, fee_exponent=fee_exponent)
        eff_px, _ = compute_r0_buy_eff_px(px_d, fee_rate=fee_rate, fee_exponent=fee_exponent)
        net_per_gross = min(px / max(1e-6, eff_raw), px_d / max(1e-6, eff_px))
        tot_net += sz * net_per_gross
    return round(tot_net, 4)


def simulate_l2_buy_exact_net_shares(
    book: Any,
    target_net_shares: float,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
    max_price: float = 0.985,
    latency_drift_cents: float = 0.15,
) -> ExactNetShareSweep:
    """
    Walks live L2 ask levels to acquire EXACTLY `target_net_shares` net of V2 share-haircut fees:
      - Guarantees `net_shares == target_net_shares >= MIN_ORDER_SHARES` (5.0).
      - Guarantees `spent_usd >= MIN_LEG_NOTIONAL_USD` ($1.02 > $1.00 CLOB marketable floor).
      - Computes both 1.0x effective price (with Finland RTT drift) and 1.5x cost-stress price.
    """
    if book is None or not getattr(book, "asks", None) or not getattr(book, "bids", None):
        return ExactNetShareSweep(False, "EMPTY_OR_ONE_SIDED_BOOK")
    if float(book.best_bid) >= float(book.best_ask):
        return ExactNetShareSweep(False, "CROSSED_BOOK")
    q_want = round(float(target_net_shares), 4)
    if q_want < MIN_ORDER_SHARES - 1e-9:
        return ExactNetShareSweep(False, "BELOW_MIN_SHARES")

    rem_net = q_want
    gross_sh = 0.0
    raw_vwap_num = 0.0
    spent = 0.0
    spent_15x = 0.0
    fee_tot = 0.0
    spread = max(0.0, float(book.best_ask) - float(book.best_bid))

    for px_raw, sz_raw in book.asks:
        px = float(px_raw)
        sz = float(sz_raw)
        if px > max_price + 1e-9:
            break
        if sz <= 1e-9:
            continue
        px_d = min(0.999, px + max(0.0, latency_drift_cents) / 100.0)
        eff_raw_lvl, _ = compute_r0_buy_eff_px(
            px, fee_rate=fee_rate, fee_exponent=fee_exponent, is_maker=False, cost_stress_mult=1.0
        )
        eff_lvl, fee_ps = compute_r0_buy_eff_px(
            px_d, fee_rate=fee_rate, fee_exponent=fee_exponent, is_maker=False, cost_stress_mult=1.0
        )
        px_15x = min(0.9995, px + 1.5 * (max(0.0, latency_drift_cents) / 100.0) + 0.25 * spread)
        eff_15x_lvl, _ = compute_r0_buy_eff_px(
            px_15x, fee_rate=fee_rate, fee_exponent=fee_exponent, is_maker=False, cost_stress_mult=1.5
        )
        # Worst-case net-per-gross across [px, px_d] so fills NEVER under-deliver net shares (`P1-03`)
        net_per_gross = min(px / max(1e-6, eff_raw_lvl), px_d / max(1e-6, eff_lvl))
        avail_net = sz * net_per_gross
        take_net = min(rem_net, avail_net)
        take_gross = take_net / max(1e-6, net_per_gross)

        gross_sh += take_gross
        raw_vwap_num += take_gross * px
        spent += take_gross * px_d
        spent_15x += take_net * eff_15x_lvl
        fee_tot += take_gross * fee_ps
        rem_net -= take_net
        if rem_net <= 1e-6:
            break

    gross_sh_lot = math.ceil((gross_sh - 1e-9) * 100.0) / 100.0
    if rem_net > 1e-4 or gross_sh_lot < MIN_ORDER_SHARES - 1e-9:
        return ExactNetShareSweep(False, "INSUFFICIENT_L2_DEPTH")
    lot_scale = gross_sh_lot / max(1e-6, gross_sh)
    spent_adj = spent * lot_scale
    spent_15x_adj = spent_15x * lot_scale
    raw_vwap_adj = raw_vwap_num * lot_scale
    if raw_vwap_adj < MIN_LEG_NOTIONAL_USD - 1e-9 or spent_adj < MIN_LEG_NOTIONAL_USD - 1e-9:
        return ExactNetShareSweep(False, "LEG_BELOW_1USD_MIN_NOTIONAL")

    return ExactNetShareSweep(
        filled=True,
        reason="OK",
        net_shares=q_want,
        gross_shares=round(gross_sh_lot, 4),
        spent_usd=round(spent_adj, 5),
        eff_px=round(spent_adj / q_want, 5),
        eff_px_15x=round(spent_15x_adj / q_want, 5),
        vwap_px=round(raw_vwap_num / max(1e-6, gross_sh), 5),
        fee_usd=round(fee_tot * lot_scale, 5),
    )


# ---------------------------------------------------------------------------
# Common Fail-Closed Guards, Oracle Signatures & Box Builders
# ---------------------------------------------------------------------------

_PLACEHOLDER_OUTCOME_WORDS = (
    "other",
    "placeholder",
    "field",
    "someone else",
    "another ",
    "any other",
    "none of the above",
)


def _parse_json_str_list(val: Any) -> List[str]:
    if isinstance(val, (list, tuple)):
        return [str(x).strip() for x in val]
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                arr = json.loads(s)
                if isinstance(arr, list):
                    return [str(x).strip() for x in arr]
            except Exception:
                return []
    return []


def extract_verified_yes_no_tokens(m: Mapping[str, Any], extract_tokens_fn: Any = None) -> Tuple[str, str]:
    """
    Canonical internal binary outcome polarity guard (`P1-05`):
      - Rejects any market whose `outcomes` are not strictly `{"yes", "no"}` (blocks `["Up", "Down"]`, 2-team, etc.).
      - Explicitly handles `["No", "Yes"]` token-order inversion regardless of caller `extract_tokens_fn`.
    """
    outs = [x.lower() for x in _parse_json_str_list(m.get("outcomes"))]
    if outs not in (["yes", "no"], ["no", "yes"]):
        return "", ""
    toks = _parse_json_str_list(m.get("clobTokenIds"))
    if len(toks) >= 2 and toks[0] and toks[1]:
        return (toks[0], toks[1]) if outs == ["yes", "no"] else (toks[1], toks[0])
    if callable(extract_tokens_fn) and outs == ["yes", "no"]:
        yt, nt = extract_tokens_fn(m)
        return str(yt or "").strip(), str(nt or "").strip()
    return "", ""


_CLASSIFY_DISPUTE_FN: Any = None
_DETERMINISTIC_DEADLINE_HOST_SUFFIXES: Tuple[str, ...] = (
    ".gov",
    "cmegroup.com",
    "theice.com",
    "ice.com",
    "nba.com",
    "nfl.com",
    "mlb.com",
    "nhl.com",
    "uefa.com",
    "fifa.com",
    "premierleague.com",
    "espn.com",
    "atptour.com",
    "wtatennis.com",
    "ufc.com",
    "coingecko.com",
    "coinmarketcap.com",
    "tradingview.com",
)


def _is_deterministic_r0_deadline_oracle(oracle: str) -> bool:
    """
    PCL-183 (`COLAB_R0_UMA_DISPUTE_GUARDRAIL_V1`): Prevents `R0_40` Branch 3 cumulative deadline
    boxes from accepting arbitrary news-media `HOST:*` domains (such as `HOST:www.iranintl.com`).
    Accepts canonical named exchange/data feeds and official `.gov` / exchange / league hosts only.
    """
    tag = str(oracle or "").strip()
    if not tag or tag == "GENERIC" or tag.startswith("EVENT:"):
        return False
    if not tag.startswith("HOST:"):
        return True
    host_low = tag[5:].strip().lower().split(":")[0]
    if not host_low:
        return False
    return any(
        host_low == sfx.lstrip(".") or host_low.endswith(sfx if sfx.startswith(".") else f".{sfx}")
        for sfx in _DETERMINISTIC_DEADLINE_HOST_SUFFIXES
    )


def is_clean_r0_market(
    m: Mapping[str, Any],
    *,
    block_weather_kmia: bool = True,
    reject_placeholders: bool = True,
) -> bool:
    """Universal D-001 KMIA, HKO, dispute, NB02 hard-hazard, orderbook-enabled, and placeholder fail-closed filter (`P1-06` / `PCL-183`)."""
    global _CLASSIFY_DISPUTE_FN
    mid = str(m.get("id") or m.get("market_id") or "").strip()
    if not mid or mid in FROZEN_KMIA_MARKET_IDS:
        return False
    if m.get("closed") is True or m.get("acceptingOrders") is False or m.get("enableOrderBook") is False:
        return False
    uma = str(m.get("umaResolutionStatus") or m.get("uma_status") or "").strip().lower()
    if "disput" in uma:
        return False
    if _CLASSIFY_DISPUTE_FN is None:
        from src.polymarket_research.riskless_protocol_v2_expansion import classify_market_rule_dispute_risk as _cdf
        _CLASSIFY_DISPUTE_FN = _cdf
    if bool(_CLASSIFY_DISPUTE_FN(m).get("hard_dispute_veto")):
        return False
    q = str(m.get("question") or "").lower()
    gt = str(m.get("groupItemTitle") or "").lower()
    et = str(m.get("_event_title") or "").lower()
    slug = str(m.get("slug") or "").lower()
    src = str(m.get("resolutionSource") or m.get("resolution_source") or m.get("_uma_resolution_source") or "").lower()
    meta_blob = f"{q} {gt} {et} {slug} {src}"
    # Global HKO non-METAR oracle block & D-001 KMIA block
    if "hko.gov.hk" in meta_blob or "hong kong observatory" in meta_blob:
        return False
    if block_weather_kmia:
        if "kmia" in meta_blob:
            return False
        if "miami" in meta_blob and any(
            w in meta_blob for w in ("temp", "°", "degree", "fahrenheit", "celsius", "weather", "highest", "lowest")
        ):
            return False
    if reject_placeholders:
        if bool(m.get("negRiskOther")):
            return False
        if gt in ("other", "the field", "field", "none") or any(w in gt for w in _PLACEHOLDER_OUTCOME_WORDS):
            return False
        if any(w in q for w in ("someone else", "any other", "none of the above", "another candidate", "another person")):
            return False
        if re.search(r"\b(?:person|candidate|player|team|company|country|option|party|nominee)\s+[a-z]{1,2}\b", q):
            return False
    return True


def extract_r0_oracle_tag(m: Mapping[str, Any], event_id: str = "") -> str:
    """
    Canonical oracle authority tag ensuring two legs NEVER cross incompatible feeds
    (e.g., Binance Spot vs Perp, Yahoo GC=F vs XAUUSD=X, or Binance vs Pyth).
    """
    src = str(m.get("resolutionSource") or m.get("resolution_source") or m.get("_uma_resolution_source") or "").strip().lower()
    q = str(m.get("question") or "").strip().lower()
    desc = f"{m.get('description') or ''} {m.get('_desc_oracle') or ''}".strip().lower()
    blob = f"{src} {q} {desc}"
    if "binance" in src or "binance" in q:
        if any(w in blob for w in ("fapi.binance", "futures", "perpetual", "perp")):
            return "BINANCE_PERP"
        return "BINANCE_SPOT"
    if "coinbase" in src or "coinbase" in q:
        return "COINBASE"
    if "deribit" in src:
        return "DERIBIT"
    if "pyth" in src or "pyth" in q:
        return "PYTH"
    if "chainlink" in src or "chainlink" in q:
        return "CHAINLINK"
    if "aviationweather.gov" in src:
        m_ic = re.search(r"ids=([a-z0-9]{4})\b", src)
        return f"METAR:{m_ic.group(1).upper()}" if m_ic else "METAR"
    if "hko.gov.hk" in src or "hong kong observatory" in q:
        return "HKO"
    if "ornn" in src or "ornn" in q or "ocpi" in q:
        return "ORNN"
    if "usgs.gov" in src or "usgs" in q:
        return "USGS"
    if "xtracker" in src:
        return "XTRACKER"
    if "nasdaq" in src:
        return "NASDAQ"
    if "nyse" in src:
        return "NYSE"
    if "yahoo" in src:
        if "gc=f" in blob or "si=f" in blob or "cl=f" in blob:
            return "YAHOO_FUT"
        return "YAHOO"
    if src:
        m_host = re.search(r"https?://([^/\s?#]+)", src)
        if m_host:
            return f"HOST:{m_host.group(1)}"
    return f"EVENT:{event_id}" if event_id else "GENERIC"


def infer_r0_order_version(m: Mapping[str, Any]) -> int:
    ver_s = str(m.get("version") or m.get("market_version") or "").strip().lower()
    if ver_s in {"v2", "3", "v3", "exchange_v3", "protocol_v2", "v2_position"}:
        return 3
    if ver_s in {"v1", "2", "ctf"}:
        return 2
    pv = m.get("positionIds")
    if isinstance(pv, (list, tuple)) and len(pv) > 0:
        return 3
    if isinstance(pv, str) and pv.strip() and pv.strip() not in {"[]", "null", "None", "none"}:
        return 3
    return 2


def _extract_leg_vol24_info(m_or_leg: Mapping[str, Any]) -> Tuple[bool, float]:
    """
    Extracts `(has_explicit_vol24, vol24_usd)` preserving fixture compatibility (`PCL-137` Fix B1.1):
      - `has_explicit_vol24 == True` ONLY when `"volume24hr"` was explicitly present & non-null on the
        market/leg dict (so real Gamma `$0`-volume dead wings are deprioritized/skipped while synthetic
        unit-test market dicts omitting `"volume24hr"` or setting `None` remain 100% compatible).
    """
    if "_has_explicit_vol24" in m_or_leg:
        has_exp = bool(m_or_leg.get("_has_explicit_vol24"))
        v_raw = m_or_leg.get("volume24hr")
        if v_raw is None and "volumeNum" in m_or_leg:
            v_raw = m_or_leg.get("volumeNum")
        return has_exp, max(0.0, _sf(v_raw, 0.0))
    if "volume24hr" in m_or_leg and m_or_leg.get("volume24hr") is not None and not isinstance(m_or_leg.get("volume24hr"), bool):
        return True, max(0.0, _sf(m_or_leg.get("volume24hr"), 0.0))
    if "volumeNum" in m_or_leg and m_or_leg.get("volumeNum") is not None and not isinstance(m_or_leg.get("volumeNum"), bool):
        return False, max(0.0, _sf(m_or_leg.get("volumeNum"), 0.0))
    return False, 0.0


def _attach_market_vol24(leg: Dict[str, Any], m: Mapping[str, Any]) -> Dict[str, Any]:
    has_exp, v24 = _extract_leg_vol24_info(m)
    leg["_has_explicit_vol24"] = has_exp
    if has_exp or v24 > 0.0:
        leg["volume24hr"] = v24
    return leg


def compute_r0_velocity_score(cand: Mapping[str, Any]) -> float:
    """
    Deterministic fill-velocity ranker (`PCL-137` Fix B1.1):
      - `TAKER` / `R0_TAKER_BOX`: `1e9 + edge_15x_bps` (`5e8 + edge_15x_bps` if explicit `volume24hr < 100`).
      - `MAKER` / `R0_MAKER_ANCHOR_BOX`: `edge_15x_bps * log1p(max(1.0, eff_vol24)) / (1.0 + 12.0 * max(0.002, ask_gap))`,
        deprioritizing explicit `volume24hr < 100.0` strictly behind `>= 100.0` rungs.
    """
    exec_mode = str(cand.get("execution_mode") or cand.get("r0_execution_mode") or "TAKER").upper()
    is_maker = "MAKER" in exec_mode
    edge_15x = max(1.0, _sf(cand.get("edge_15x_bps"), _sf(cand.get("edge_bps"), 10.0)))
    if "has_explicit_vol24" in cand:
        has_exp_v24 = bool(cand.get("has_explicit_vol24"))
        v24 = max(0.0, _sf(cand.get("volume24hr"), 0.0))
    elif "volume24hr" in cand and cand.get("volume24hr") is not None and not isinstance(cand.get("volume24hr"), bool):
        has_exp_v24 = True
        v24 = max(0.0, _sf(cand.get("volume24hr"), 0.0))
    else:
        has_exp_v24 = False
        v24 = max(0.0, _sf(cand.get("volume24hr"), 0.0))
    is_exp_low_vol = bool(has_exp_v24 and v24 < 100.0 - 1e-9)
    if not is_exp_low_vol and "has_explicit_vol24" not in cand and isinstance(cand.get("legs"), list):
        for lg in cand["legs"]:
            if isinstance(lg, Mapping) and "volume24hr" in lg and lg.get("volume24hr") is not None and not isinstance(lg.get("volume24hr"), bool):
                if _sf(lg.get("volume24hr"), 0.0) < 100.0 - 1e-9:
                    is_exp_low_vol = True
                    break
    if not is_maker:
        return (500_000_000.0 if is_exp_low_vol else 1_000_000_000.0) + edge_15x
    eff_vol24 = v24 if has_exp_v24 else max(250.0, v24)
    if cand.get("anchor_ask_gap") is not None:
        ask_gap = max(0.002, _sf(cand.get("anchor_ask_gap"), 0.02))
    elif cand.get("ask_gap") is not None:
        ask_gap = max(0.002, _sf(cand.get("ask_gap"), 0.02))
    else:
        ask_gap = max(0.002, _sf(cand.get("spread"), 0.02))
    score = edge_15x * math.log1p(max(1.0, eff_vol24)) / (1.0 + 12.0 * max(0.002, ask_gap))
    if is_exp_low_vol:
        return float(score * 1e-6)
    return float(score)


def _r0_better(cand: Optional[Mapping[str, Any]], best: Optional[Mapping[str, Any]]) -> bool:
    """Ranks candidates by deterministic fill-velocity score (`TAKER` > liquid tight-gap `MAKER` > `<$100` wing)."""
    if cand is None:
        return False
    if best is None:
        return True
    return (compute_r0_velocity_score(cand), _sf(cand.get("edge_bps"))) > (
        compute_r0_velocity_score(best),
        _sf(best.get("edge_bps")),
    )


def _is_midrange_fee_bearing_anchor_leg(leg: Mapping[str, Any]) -> bool:
    """True when an `ANCHOR_MAKER` leg is fee-bearing (`fee_rate > 0`) inside midrange `[0.30, 0.70]`."""
    if _sf(leg.get("fee_rate"), 0.0) <= 0.0:
        return False
    px = _sf(leg.get("limit_px"), _sf(leg.get("entry_px"), 0.0))
    return 0.30 - 1e-9 <= px <= 0.70 + 1e-9


def _maker_anchor_net_box_cost_after_rebate(cand: Mapping[str, Any]) -> float:
    """
    Effective net box cost `lim_maker + eff_buy_taker` minus expected V2/V3 maker rebate credit
    on fee-bearing `ANCHOR_MAKER` legs (`rebate_rate * fee_rate * (p*(1-p))^exp`, peaking at `p=0.50`).
    """
    box_eff = _sf(cand.get("box_eff_px"), _sf(cand.get("entry_px"), 1.0))
    legs = cand.get("legs")
    if not isinstance(legs, list) or not legs or not isinstance(legs[0], Mapping):
        return box_eff
    a_lg = legs[0]
    fr = _sf(a_lg.get("fee_rate"), 0.0)
    if fr <= 0.0:
        return box_eff
    fe = max(0.5, _sf(a_lg.get("fee_exponent"), 1.0))
    px = min(0.999, max(0.001, _sf(a_lg.get("limit_px"), _sf(a_lg.get("entry_px"), 0.5))))
    ft_s = str(a_lg.get("fee_type") or cand.get("fee_type") or "").strip().lower()
    reb_mult = float(CANONICAL_REBATE_RATES.get(ft_s, 0.20))
    reb_credit = reb_mult * fr * ((px * (1.0 - px)) ** fe)
    return box_eff - reb_credit


def _r0_better_maker_orientation(
    cand: Optional[Mapping[str, Any]],
    best: Optional[Mapping[str, Any]],
) -> bool:
    """
    PCL-140: Fee-asymmetric 2-leg `R0_MAKER_ANCHOR_BOX` leg-orientation selector (`ANCHOR_MAKER` vs `HEDGE_TAKER`):
      1. Minimizes net box cost `lim_maker + eff_buy_taker` (`box_eff_px`).
      2. Within a `<= 5 bps` (`0.0005`) net-cost tie band, prefers midrange `0.30..0.70` fee-bearing
         legs as `ANCHOR_MAKER` (`0%` maker fee + rebate) over extreme/zero-fee anchors so `HEDGE_TAKER`
         avoids paying peak V2 taker fee at `p=0.50`.
      3. Breaks remaining ties by rebate-adjusted net box cost and `compute_r0_velocity_score`.
    """
    if cand is None:
        return False
    if best is None:
        return True
    c_box = _sf(cand.get("box_eff_px"), _sf(cand.get("entry_px"), 1.0))
    b_box = _sf(best.get("box_eff_px"), _sf(best.get("entry_px"), 1.0))
    if abs(c_box - b_box) > 0.0005 + 1e-9:
        return c_box < b_box
    c_legs = cand.get("legs") if isinstance(cand.get("legs"), list) else []
    b_legs = best.get("legs") if isinstance(best.get("legs"), list) else []
    c_mid_fee = _is_midrange_fee_bearing_anchor_leg(c_legs[0]) if c_legs and isinstance(c_legs[0], Mapping) else False
    b_mid_fee = _is_midrange_fee_bearing_anchor_leg(b_legs[0]) if b_legs and isinstance(b_legs[0], Mapping) else False
    if c_mid_fee != b_mid_fee:
        return c_mid_fee
    c_net = _maker_anchor_net_box_cost_after_rebate(cand)
    b_net = _maker_anchor_net_box_cost_after_rebate(best)
    if abs(c_net - b_net) > 1e-6:
        return c_net < b_net
    return _r0_better(cand, best)


def select_top_k_r0_rungs(
    candidates: Iterable[Optional[Mapping[str, Any]]],
    *,
    max_k: int = 3,
) -> List[Dict[str, Any]]:
    """
    Reusable Top-K (`<= 3`) distinct non-identical-anchor rung collector (`PCL-137` Fix B1.1):
      - Ranks rungs descending by `(compute_r0_velocity_score, edge_bps)`.
      - Enforces distinct anchor `market_id` (and `(market_id|token_id, side)`) so a single wing
        anchor never monopolizes all K slots.
      - Prevents emitting redundant rungs sharing any leg `market_id` with an already-selected
        immediate `R0_TAKER_BOX` / `TAKER` sweep on the same slate/event.
    """
    valid: List[Dict[str, Any]] = [dict(c) for c in candidates if isinstance(c, Mapping)]
    if not valid or max_k <= 0:
        return []
    valid.sort(
        key=lambda c: (compute_r0_velocity_score(c), _sf(c.get("edge_bps"))),
        reverse=True,
    )
    selected: List[Dict[str, Any]] = []
    seen_anchor_keys: Set[Tuple[str, str]] = set()
    seen_anchor_mids: Set[str] = set()
    taker_used_mids: Set[str] = set()
    for c in valid:
        a_mid = str(c.get("market_id") or "").strip()
        a_tok = str(c.get("token_id") or "").strip()
        a_side = str(c.get("side") or "").strip().upper()
        a_key = (a_mid or a_tok, a_side)
        if a_key in seen_anchor_keys or (a_mid and a_mid in seen_anchor_mids):
            continue
        c_mids: Set[str] = {a_mid} if a_mid else set()
        for lg in (c.get("legs") or ()):
            if isinstance(lg, Mapping) and lg.get("market_id"):
                c_mids.add(str(lg["market_id"]).strip())
        if taker_used_mids and (c_mids & taker_used_mids):
            continue
        selected.append(c)
        seen_anchor_keys.add(a_key)
        if a_mid:
            seen_anchor_mids.add(a_mid)
        exec_m = str(c.get("execution_mode") or c.get("r0_execution_mode") or "").upper()
        if "MAKER" not in exec_m:
            taker_used_mids |= c_mids
        if len(selected) >= max_k:
            break
    return selected


def evaluate_r0_multi_leg_box(
    *,
    track_id: str,
    sub_engine: str,
    cluster_id: str,
    factor_key: str,
    event_id: str,
    legs_spec: Sequence[Mapping[str, Any]],
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    max_box_cost_override: Optional[float] = None,
    allow_maker_anchor: bool = True,
    max_maker_ask_gap: float = 0.12,
    max_clip_pct: float = 0.045,
    quote_ttl_sec: float = 300.0,
    game_start_ts: float = 0.0,
    allow_inplay: bool = False,
    extra_fields: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Universal Pure-R0 Equal-Net-Share Box Pricer (`2 <= len(legs_spec) <= 8`):
      1. Evaluates immediate L2 `R0_TAKER_BOX` when `sum(eff_px_i) <= max_box_cost` and `sum(eff_px_15x_i) < 0.9985`.
      2. For 2-leg boxes when `allow_maker_anchor=True`, evaluates non-buried `0%`-fee `R0_MAKER_ANCHOR_BOX`
         on whichever leg yields the highest riskless floor edge with `>= 1.5x` L2 depth on the hedge leg.
    """
    n_legs = len(legs_spec)
    if n_legs < 2 or n_legs > 8:
        return None

    # Distinct market_ids required across all legs
    mids = [str(lg.get("market_id") or "").strip() for lg in legs_spec]
    if len(set(mids)) != n_legs or any(not x or x in FROZEN_KMIA_MARKET_IDS for x in mids):
        return None

    resolved_legs: List[Dict[str, Any]] = []
    all_zero_fee = True
    ask_sum_raw = 0.0
    min_best_ask = 1.0

    for lg in legs_spec:
        uma_lg = str(lg.get("umaResolutionStatus") or lg.get("uma_status") or "").strip().lower()
        if "disput" in uma_lg:
            return None
        bk = lg.get("book")
        tok = str(lg.get("token_id") or "").strip()
        if bk is None or not tok or not getattr(bk, "asks", None) or not getattr(bk, "bids", None):
            return None
        ba = float(bk.best_ask)
        bb = float(bk.best_bid)
        if bb <= 0.0 or ba >= 0.995 or bb >= ba:
            return None
        rate, exp, _, ft_norm = resolve_r0_fee_params(
            fees_enabled=lg.get("fees_enabled"),
            fee_type=lg.get("fee_type"),
            category=lg.get("category"),
            fee_schedule=lg.get("fee_schedule") or lg.get("feeSchedule"),
        )
        if rate > 0.0:
            all_zero_fee = False
        ask_sum_raw += ba
        min_best_ask = min(min_best_ask, ba)
        has_exp_v24, v24_val = _extract_leg_vol24_info(lg)
        resolved_legs.append({
            **dict(lg),
            "token_id": tok,
            "book": bk,
            "fee_rate": rate,
            "fee_exponent": exp,
            "fee_type_norm": ft_norm,
            "best_bid": bb,
            "best_ask": ba,
            "_has_explicit_vol24": has_exp_v24,
            "_vol24_val": v24_val,
        })

    max_cost = (
        float(max_box_cost_override)
        if max_box_cost_override is not None
        else ((0.992 if n_legs == 2 else 0.990) if all_zero_fee else 0.985)
    )
    budget = max(0.0, float(nav_usd) * float(max_clip_pct))
    if factor_headroom_usd is not None:
        budget = min(budget, max(0.0, float(factor_headroom_usd)))
    if budget < n_legs * MIN_LEG_NOTIONAL_USD:
        return None

    # Minimum equal net shares q so EVERY leg clears $1.02 AND 5.0 shares (`P1-08`: `max(0.001, ...)`)
    q_min = max(MIN_ORDER_SHARES, math.ceil((MIN_LEG_NOTIONAL_USD / max(0.001, min_best_ask)) * 100.0) / 100.0)

    # --- Path 1: Immediate Equal-Net-Share L2 Taker Box (`R0_TAKER_BOX`) ---
    if ask_sum_raw <= max_cost + 0.002:
        avail_per_leg = [
            available_l2_net_shares(
                rl["book"],
                fee_rate=rl["fee_rate"],
                fee_exponent=rl["fee_exponent"],
                max_price=min(0.985, rl["best_ask"] + 0.02),
            )
            for rl in resolved_legs
        ]
        q_cap_depth = min(avail_per_leg) if avail_per_leg else 0.0
        q_cap_budget = math.floor((budget / max(0.10, ask_sum_raw)) * 100.0) / 100.0
        q_try = round(min(q_cap_depth, q_cap_budget), 2)
        if q_try >= q_min - 1e-9:
            sweeps = [
                simulate_l2_buy_exact_net_shares(
                    rl["book"],
                    q_try,
                    fee_rate=rl["fee_rate"],
                    fee_exponent=rl["fee_exponent"],
                    max_price=min(0.988, rl["best_ask"] + 0.02),
                )
                for rl in resolved_legs
            ]
            # Strict budget cap (`P1-04`): if deeper L2 + share-haircuts pushed spent > budget, step q_try down!
            if all(s.filled for s in sweeps):
                tot_spent_raw = sum(s.spent_usd for s in sweeps)
                if tot_spent_raw > budget + 1e-6:
                    q_try = math.floor((q_try * (budget / tot_spent_raw) * 0.998) * 100.0) / 100.0
                    if q_try >= q_min - 1e-9:
                        sweeps = [
                            simulate_l2_buy_exact_net_shares(
                                rl["book"],
                                q_try,
                                fee_rate=rl["fee_rate"],
                                fee_exponent=rl["fee_exponent"],
                                max_price=min(0.988, rl["best_ask"] + 0.02),
                            )
                            for rl in resolved_legs
                        ]
                    else:
                        sweeps = []
            if sweeps and all(s.filled for s in sweeps):
                box_eff = sum(s.eff_px for s in sweeps)
                box_eff_15x = sum(s.eff_px_15x for s in sweeps)
                tot_spent = round(sum(s.spent_usd for s in sweeps), 4)
                if box_eff <= max_cost + 1e-9 and box_eff_15x < 0.9985 and tot_spent <= budget + 1e-6:
                    edge = 1.0 - box_eff
                    edge_15x = 1.0 - box_eff_15x
                    legs_out = []
                    for rl, sw in zip(resolved_legs, sweeps):
                        lg_rec: Dict[str, Any] = {
                            "market_id": str(rl["market_id"]),
                            "condition_id": str(rl.get("condition_id") or ""),
                            "event_id": str(rl.get("event_id") or event_id),
                            "question": str(rl.get("question") or "")[:120],
                            "side": str(rl["side"]).upper(),
                            "token_id": rl["token_id"],
                            "neg_risk": bool(rl.get("neg_risk", False)),
                            "order_version": int(rl.get("order_version") or 2),
                            "fee_rate": rl["fee_rate"],
                            "fee_exponent": rl["fee_exponent"],
                            "shares": q_try,
                            "gross_shares": sw.gross_shares,
                            "entry_px": sw.eff_px,
                            "entry_px_15x": sw.eff_px_15x,
                            "vwap_px": sw.vwap_px,
                            "spent_usd": sw.spent_usd,
                            "fee_usd": sw.fee_usd,
                            "end_ts": round(_sf(rl.get("end_ts"), 0.0), 3),
                        }
                        if rl["_has_explicit_vol24"] or rl["_vol24_val"] > 0.0:
                            lg_rec["volume24hr"] = round(rl["_vol24_val"], 2)
                        legs_out.append(lg_rec)
                    l0 = legs_out[0]
                    known_vols = [rl["_vol24_val"] for rl in resolved_legs if rl["_has_explicit_vol24"] or rl["_vol24_val"] > 0.0]
                    min_vol24 = min(known_vols) if known_vols else 0.0
                    any_exp_vol = any(rl["_has_explicit_vol24"] for rl in resolved_legs)
                    worst_spread = max(float(rl["book"].spread) for rl in resolved_legs)
                    leg2_depth_sh = avail_per_leg[1] if len(avail_per_leg) >= 2 else avail_per_leg[0]
                    out: Dict[str, Any] = {
                        "track": track_id,
                        "track_id": track_id,
                        "sub_engine": sub_engine,
                        "is_r0": True,
                        "r0_structure": "MULTI_LEG_BOX",
                        "execution_mode": "R0_TAKER_BOX",
                        "r0_execution_mode": "R0_TAKER_BOX",
                        "market_id": l0["market_id"],
                        "condition_id": l0["condition_id"],
                        "event_id": str(event_id),
                        "cluster_id": str(cluster_id),
                        "factor_key": str(factor_key),
                        "question": " + ".join(f"{lg['side']}({lg['market_id']})" for lg in legs_out)[:130],
                        "side": l0["side"],
                        "token_id": l0["token_id"],
                        "n_legs": n_legs,
                        "legs": legs_out,
                        "min_guaranteed_payout_per_share": 1.0,
                        "p_model": 1.0,
                        "fee_type": "zero_fee" if all_zero_fee else resolved_legs[0]["fee_type_norm"],
                        "fee_rate": 0.0 if all_zero_fee else round(max(rl["fee_rate"] for rl in resolved_legs), 6),
                        "limit_px": round(box_eff, 5),
                        "entry_px": round(box_eff, 5),
                        "entry_px_15x": round(box_eff_15x, 5),
                        "shares": q_try,
                        "notional_usd": tot_spent,
                        "edge_bps": round(edge * 10000.0, 1),
                        "edge_15x_bps": round(edge_15x * 10000.0, 1),
                        "tte_days": round(max(_sf(rl.get("tte_days"), 1.0) for rl in resolved_legs), 3),
                        "end_ts": round(max(_sf(rl.get("end_ts"), 0.0) for rl in resolved_legs), 3),
                        "obi": round(float(resolved_legs[0]["book"].top_k_obi()), 3),
                        "volume24hr": round(min_vol24, 2),
                        "has_explicit_vol24": bool(any_exp_vol),
                        "spread": round(worst_spread, 5),
                        "leg1_ask_depth_shares": round(float(avail_per_leg[0]), 2),
                        "leg2_ask_depth_shares": round(float(leg2_depth_sh), 2),
                    }
                    if game_start_ts > 0.0 and not allow_inplay:
                        out["game_start_ts"] = round(game_start_ts, 3)
                    if allow_inplay:
                        out["allow_inplay"] = True
                    if extra_fields:
                        out.update(dict(extra_fields))
                    return out

    # --- Path 2: Non-Buried 0%-Fee Maker-Anchor 2-Leg Box (`R0_MAKER_ANCHOR_BOX`) ---
    if allow_maker_anchor and n_legs == 2:
        best_mk: Optional[Dict[str, Any]] = None
        for anchor_idx in (0, 1):
            hedge_idx = 1 - anchor_idx
            a_leg = resolved_legs[anchor_idx]
            h_leg = resolved_legs[hedge_idx]
            # PCL-137 Fix B1.1: Skip dead `< $100` explicit-`volume24hr` maker rungs before ranking
            # (preserving 100% compatibility when `"volume24hr"` was omitted/None on synthetic fixtures).
            if (a_leg["_has_explicit_vol24"] and a_leg["_vol24_val"] < 100.0 - 1e-9) or (
                h_leg["_has_explicit_vol24"] and h_leg["_vol24_val"] < 100.0 - 1e-9
            ):
                continue
            bk_a = a_leg["book"]
            bk_h = h_leg["book"]
            if bk_h.spread > 0.06 or float(bk_a.best_bid or 0.0) < 0.05 or bk_a.spread > 0.75:
                continue
            # Estimate hedge taker effective cost at L1+drift first
            h_px_d = min(0.999, h_leg["best_ask"] + 0.0015)
            h_eff_est, _ = compute_r0_buy_eff_px(
                h_px_d, fee_rate=h_leg["fee_rate"], fee_exponent=h_leg["fee_exponent"]
            )
            exp_tk_a = a_leg.get("tick_size")
            tk_b = canonical_tick_size(bk_a.best_bid, exp_tk_a)
            tk_ask = canonical_tick_size(bk_a.best_ask, exp_tk_a)
            max_px_a = max_cost - h_eff_est
            if max_px_a < bk_a.best_bid - 1e-9:
                continue
            # PCL-091: Reject unfillable hollow stub anchors (e.g. $0.50/$0.97 NHL -3.5 alt-lines where
            # `max_px_a` sits > 12c below `best_ask`), preserving `R0_26` UFC wide method books (`PCL-089`).
            eff_max_ask_gap = (
                0.75
                if track_id == "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE"
                else float(max_maker_ask_gap)
            )
            if (bk_a.best_ask - max_px_a) > eff_max_ask_gap + 1e-9:
                continue
            base_cand_px_a = bk_a.best_bid + tk_b if bk_a.spread >= (2.0 * tk_b - 1e-9) else bk_a.best_bid
            if all_zero_fee and (2.0 * tk_b - 1e-9) <= bk_a.spread <= (0.08 + 1e-9):
                # PCL-091 / PCL-140: On 0%-fee 2c-8c spread books, bid up toward `min(best_ask - tick, max_px_a)`
                # (preserving >= 120 bps maker box margin & 1.5x stress < 0.9985); on fee-bearing books,
                # preserve `+1` tick FIFO #1 step-in (`base_cand_px_a`) so `ANCHOR_MAKER` retains its V2 fee savings!
                h_px_15x_est = min(0.9995, h_leg["best_ask"] + 1.5 * 0.0015 + 0.25 * bk_h.spread)
                h_eff_15x_est, _ = compute_r0_buy_eff_px(
                    h_px_15x_est,
                    fee_rate=h_leg["fee_rate"],
                    fee_exponent=h_leg["fee_exponent"],
                    cost_stress_mult=1.5,
                )
                step_cap_px_a = min(
                    bk_a.best_ask - tk_ask,
                    min(max_cost, 0.988) - h_eff_est,
                    0.9950 - h_eff_15x_est,
                )
                cand_px_a = max(base_cand_px_a, step_cap_px_a)
            else:
                cand_px_a = base_cand_px_a
            # Pass `exp_tk_a` (NOT `tk_b`) so zone-boundary `0.04 -> 0.041` snaps to legal `0.04` (`P1-01`)!
            # PCL-137 Fix B1.2: Lift `0.96 -> 0.985` so high-prob (`$0.965-$0.982`) + cheap-tail dominance boxes quote cleanly.
            lim_px_a, _ = snap_price_to_tick(
                min(0.985, bk_a.best_ask - tk_ask, max_px_a, cand_px_a),
                "BUY",
                exp_tk_a,
            )
            # Zero-buried-quote invariant (PCL-070): NEVER post below current best_bid!
            if lim_px_a < 0.02 or lim_px_a < bk_a.best_bid - 1e-9 or lim_px_a >= bk_a.best_ask - 1e-9:
                continue
            min_leg_px_mk = min(lim_px_a, h_leg["best_ask"])
            q_min_mk = max(MIN_ORDER_SHARES, math.ceil((MIN_LEG_NOTIONAL_USD / max(0.001, min_leg_px_mk)) * 100.0) / 100.0)
            avail_h = available_l2_net_shares(
                bk_h,
                fee_rate=h_leg["fee_rate"],
                fee_exponent=h_leg["fee_exponent"],
                max_price=min(0.985, h_leg["best_ask"] + 0.015),
            )
            # PCL-139: Enforce exact shadow-bridge-live L2 hedge depth parity (1.50x zero-fee / 2.25x fee-bearing)
            _req_h_depth_mult = 1.50 if all_zero_fee else 2.25
            q_cap_h = math.floor((avail_h / _req_h_depth_mult) * 100.0) / 100.0
            q_cap_b = math.floor((budget / max(0.10, lim_px_a + h_eff_est)) * 100.0) / 100.0
            q_mk = round(min(q_cap_h, q_cap_b), 2)
            if q_mk < q_min_mk - 1e-9:
                continue
            sw_h = simulate_l2_buy_exact_net_shares(
                bk_h,
                q_mk,
                fee_rate=h_leg["fee_rate"],
                fee_exponent=h_leg["fee_exponent"],
                max_price=min(0.985, h_leg["best_ask"] + 0.015),
            )
            if sw_h.filled and (q_mk * lim_px_a + sw_h.spent_usd) > budget + 1e-6:
                tot_mk_raw = q_mk * lim_px_a + sw_h.spent_usd
                q_mk = math.floor((q_mk * (budget / tot_mk_raw) * 0.998) * 100.0) / 100.0
                if q_mk < q_min_mk - 1e-9:
                    continue
                sw_h = simulate_l2_buy_exact_net_shares(
                    bk_h,
                    q_mk,
                    fee_rate=h_leg["fee_rate"],
                    fee_exponent=h_leg["fee_exponent"],
                    max_price=min(0.985, h_leg["best_ask"] + 0.015),
                )
            tot_mk_notional = round(q_mk * lim_px_a + sw_h.spent_usd, 4)
            if not sw_h.filled or (lim_px_a * q_mk) < MIN_LEG_NOTIONAL_USD - 1e-9 or tot_mk_notional > budget + 1e-6:
                continue
            box_eff_mk = round(lim_px_a + sw_h.eff_px, 5)
            box_eff_mk_15x = round(min(0.992, lim_px_a + 0.003) + sw_h.eff_px_15x, 5)
            if (box_eff_mk > max_cost + 1e-9 or box_eff_mk_15x >= 0.9985) and lim_px_a > bk_a.best_bid + 1e-9:
                # If deeper L2 hedge sweep nudged cost above L1 estimate after stepping up, snap down safely (>= best_bid)
                safe_l2_px_a, _ = snap_price_to_tick(
                    min(0.985, bk_a.best_ask - tk_ask, max_cost - sw_h.eff_px, 0.9984 - 0.003 - sw_h.eff_px_15x),
                    "BUY",
                    exp_tk_a,
                )
                if safe_l2_px_a >= bk_a.best_bid - 1e-9 and (safe_l2_px_a * q_mk) >= MIN_LEG_NOTIONAL_USD - 1e-9:
                    lim_px_a = safe_l2_px_a
                    tot_mk_notional = round(q_mk * lim_px_a + sw_h.spent_usd, 4)
                    box_eff_mk = round(lim_px_a + sw_h.eff_px, 5)
                    box_eff_mk_15x = round(min(0.992, lim_px_a + 0.003) + sw_h.eff_px_15x, 5)
            max_box_cap = round(max_cost, 5)
            if box_eff_mk > max_cost + 1e-9 or box_eff_mk_15x >= 0.9985:
                continue
            edge_mk = 1.0 - box_eff_mk
            legs_mk = [
                {
                    "role": "ANCHOR_MAKER",
                    "market_id": str(a_leg["market_id"]),
                    "condition_id": str(a_leg.get("condition_id") or ""),
                    "event_id": str(a_leg.get("event_id") or event_id),
                    "question": str(a_leg.get("question") or "")[:120],
                    "side": str(a_leg["side"]).upper(),
                    "token_id": a_leg["token_id"],
                    "neg_risk": bool(a_leg.get("neg_risk", False)),
                    "order_version": int(a_leg.get("order_version") or 2),
                    "fee_type": a_leg["fee_type_norm"],
                    "fee_rate": a_leg["fee_rate"],
                    "fee_exponent": a_leg["fee_exponent"],
                    "shares": q_mk,
                    "gross_shares": q_mk,
                    "limit_px": lim_px_a,
                    "entry_px": lim_px_a,
                    "entry_px_15x": round(min(0.992, lim_px_a + 0.003), 5),
                    "spent_usd": round(q_mk * lim_px_a, 5),
                    "fee_usd": 0.0,
                    "end_ts": round(_sf(a_leg.get("end_ts"), 0.0), 3),
                },
                {
                    "role": "HEDGE_TAKER",
                    "market_id": str(h_leg["market_id"]),
                    "condition_id": str(h_leg.get("condition_id") or ""),
                    "event_id": str(h_leg.get("event_id") or event_id),
                    "question": str(h_leg.get("question") or "")[:120],
                    "side": str(h_leg["side"]).upper(),
                    "token_id": h_leg["token_id"],
                    "neg_risk": bool(h_leg.get("neg_risk", False)),
                    "order_version": int(h_leg.get("order_version") or 2),
                    "fee_type": h_leg["fee_type_norm"],
                    "fee_rate": h_leg["fee_rate"],
                    "fee_exponent": h_leg["fee_exponent"],
                    "shares": q_mk,
                    "gross_shares": sw_h.gross_shares,
                    "expected_eff_px": sw_h.eff_px,
                    "max_hedge_eff_px": round(max_box_cap - lim_px_a, 5),
                    "entry_px": sw_h.eff_px,
                    "entry_px_15x": sw_h.eff_px_15x,
                    "spent_usd": sw_h.spent_usd,
                    "fee_usd": sw_h.fee_usd,
                    "end_ts": round(_sf(h_leg.get("end_ts"), 0.0), 3),
                },
            ]
            if a_leg["_has_explicit_vol24"] or a_leg["_vol24_val"] > 0.0:
                legs_mk[0]["volume24hr"] = round(a_leg["_vol24_val"], 2)
            if h_leg["_has_explicit_vol24"] or h_leg["_vol24_val"] > 0.0:
                legs_mk[1]["volume24hr"] = round(h_leg["_vol24_val"], 2)
            known_mk_vols = [
                rl["_vol24_val"] for rl in (a_leg, h_leg) if rl["_has_explicit_vol24"] or rl["_vol24_val"] > 0.0
            ]
            mk_vol24 = min(known_mk_vols) if known_mk_vols else 0.0
            mk_has_exp_vol = bool(a_leg["_has_explicit_vol24"] or h_leg["_has_explicit_vol24"])
            anchor_ask_gap = round(max(0.002, float(bk_a.best_ask) - float(lim_px_a)), 5)
            cand_mk: Dict[str, Any] = {
                "track": track_id,
                "track_id": track_id,
                "sub_engine": f"{sub_engine}_MAKER_ANCHOR",
                "is_r0": True,
                "r0_structure": "MULTI_LEG_BOX",
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
                "market_id": str(a_leg["market_id"]),
                "condition_id": str(a_leg.get("condition_id") or ""),
                "event_id": str(event_id),
                "cluster_id": str(cluster_id),
                "factor_key": str(factor_key),
                "question": f"MKR:{a_leg['side']}({a_leg['market_id']})+HDG:{h_leg['side']}({h_leg['market_id']})"[:130],
                "side": str(a_leg["side"]).upper(),
                "token_id": a_leg["token_id"],
                "hedge_market_id": str(h_leg["market_id"]),
                "hedge_token_id": h_leg["token_id"],
                "hedge_side": str(h_leg["side"]).upper(),
                "hedge_leg": dict(legs_mk[1]),
                "max_box_cost_net": max_box_cap,
                "n_legs": 2,
                "legs": legs_mk,
                "min_guaranteed_payout_per_share": 1.0,
                "p_model": 1.0,
                "fee_type": "zero_fee_maker_anchor",
                "fee_rate": 0.0 if all_zero_fee else round(max(a_leg["fee_rate"], h_leg["fee_rate"]), 6),
                "limit_px": lim_px_a,
                "anchor_ask_gap": anchor_ask_gap,
                "box_eff_px": box_eff_mk,
                "entry_px": box_eff_mk,
                "entry_px_15x": box_eff_mk_15x,
                "shares": q_mk,
                "notional_usd": tot_mk_notional,
                "edge_bps": round(edge_mk * 10000.0, 1),
                "edge_15x_bps": round((1.0 - box_eff_mk_15x) * 10000.0, 1),
                "quote_ttl_sec": float(quote_ttl_sec),
                "tte_days": round(max(_sf(a_leg.get("tte_days"), 1.0), _sf(h_leg.get("tte_days"), 1.0)), 3),
                "end_ts": round(max(_sf(a_leg.get("end_ts"), 0.0), _sf(h_leg.get("end_ts"), 0.0)), 3),
                "obi": round(float(bk_a.top_k_obi()), 3),
                "volume24hr": round(mk_vol24, 2),
                "has_explicit_vol24": mk_has_exp_vol,
                "spread": round(float(bk_h.spread), 5),
                "anchor_spread": round(float(bk_a.spread), 5),
                "hedge_spread": round(float(bk_h.spread), 5),
                "leg2_ask_depth_shares": round(float(avail_h), 2),
            }
            if game_start_ts > 0.0 and not allow_inplay:
                cand_mk["game_start_ts"] = round(game_start_ts, 3)
            if allow_inplay:
                cand_mk["allow_inplay"] = True
            if extra_fields:
                cand_mk.update(dict(extra_fields))
            if _r0_better_maker_orientation(cand_mk, best_mk):
                best_mk = cand_mk
        if best_mk is not None:
            return best_mk

    return None


def evaluate_r0_deterministic_single_leg_lock(
    *,
    track_id: str,
    sub_engine: str,
    market: Mapping[str, Any],
    event_id: str,
    cluster_id: str,
    factor_key: str,
    side: str,
    token_id: str,
    book: Any,
    category: str,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    max_taker_eff_px: float = 0.992,
    max_maker_px: float = 0.993,
    min_edge_bps: float = 80.0,
    max_clip_pct: float = 0.045,
    extra_fields: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Evaluates a 100% mathematically clinched (`p_worst_case == 1.0`) single-leg R0 lock:
      - Verifies D-001 KMIA block & `umaResolutionStatus != "disputed"`.
      - Checks Taker L2 sweep first (`eff_px <= max_taker_eff_px` & `eff_px_15x < 0.9985`),
        falling back to non-buried `0%`-fee `POST_ONLY_MAKER` (`lim_px >= best_bid`, `<= max_maker_px`).
    """
    if not is_clean_r0_market(market):
        return None
    if book is None or not getattr(book, "bids", None):
        return None
    has_asks = bool(getattr(book, "asks", None))
    bb = float(book.best_bid)
    ba = float(book.best_ask) if has_asks else 1.0
    if bb <= 0.0 or bb >= ba or (has_asks and ba <= 0.50) or (not has_asks and bb < 0.50):
        return None
    mid = str(market.get("id") or market.get("market_id") or "")
    side_u = str(side or "YES").upper()
    rate, exp, _, ft_norm = resolve_r0_fee_params(
        fees_enabled=market.get("feesEnabled"),
        fee_type=market.get("feeType"),
        category=category,
        fee_schedule=market.get("feeSchedule") or market.get("fee_schedule"),
    )
    budget = max(0.0, float(nav_usd) * float(max_clip_pct))
    if factor_headroom_usd is not None:
        budget = min(budget, max(0.0, float(factor_headroom_usd)))
    if budget < MIN_LEG_NOTIONAL_USD:
        return None
    end_ts = parse_iso_ts_r0(market.get("endDate"))
    tte_d = max(0.01, (end_ts - now_ts) / 86400.0) if end_ts > now_ts else 0.25

    # 1. Taker sweep if ask is discounted below `max_taker_eff_px`
    exp_tk_m = market.get("orderPriceMinTickSize") or market.get("minimum_tick_size")
    if has_asks and ba <= max_taker_eff_px:
        avail = available_l2_net_shares(book, fee_rate=rate, fee_exponent=exp, max_price=max_taker_eff_px)
        q_min = max(MIN_ORDER_SHARES, math.ceil((MIN_LEG_NOTIONAL_USD / max(0.001, ba)) * 100.0) / 100.0)
        q_try = round(min(avail, math.floor((budget / max(0.05, ba)) * 100.0) / 100.0), 2)
        if q_try >= q_min - 1e-9:
            sw = simulate_l2_buy_exact_net_shares(
                book, q_try, fee_rate=rate, fee_exponent=exp, max_price=max_taker_eff_px
            )
            if sw.filled and sw.spent_usd > budget + 1e-6:
                q_try = math.floor((q_try * (budget / sw.spent_usd) * 0.998) * 100.0) / 100.0
                if q_try >= q_min - 1e-9:
                    sw = simulate_l2_buy_exact_net_shares(
                        book, q_try, fee_rate=rate, fee_exponent=exp, max_price=max_taker_eff_px
                    )
                else:
                    sw = ExactNetShareSweep(False, "OVER_BUDGET")
            if sw.filled and sw.spent_usd <= budget + 1e-6 and sw.eff_px <= max_taker_eff_px + 1e-9 and sw.eff_px_15x < 0.9985:
                edge_bps = (1.0 - sw.eff_px) * 10000.0
                if edge_bps >= float(min_edge_bps):
                    out_tk: Dict[str, Any] = {
                        "track": track_id,
                        "track_id": track_id,
                        "sub_engine": sub_engine,
                        "is_r0": True,
                        "r0_structure": "DETERMINISTIC_SINGLE_LEG_CLINCH",
                        "deterministic_clinch_verified": True,
                        "execution_mode": "TAKER",
                        "r0_execution_mode": "TAKER",
                        "market_id": mid,
                        "condition_id": str(market.get("conditionId") or ""),
                        "event_id": str(event_id or mid),
                        "cluster_id": str(cluster_id),
                        "factor_key": str(factor_key),
                        "question": str(market.get("question") or "")[:130],
                        "side": side_u,
                        "token_id": str(token_id),
                        "p_model": 1.0,
                        "p_yes_fair": 1.0 if side_u == "YES" else 0.0,
                        "fee_type": ft_norm,
                        "limit_px": sw.eff_px,
                        "entry_px": sw.eff_px,
                        "entry_px_15x": sw.eff_px_15x,
                        "shares": q_try,
                        "notional_usd": round(sw.spent_usd, 4),
                        "edge_bps": round(edge_bps, 1),
                        "edge_15x_bps": round((1.0 - sw.eff_px_15x) * 10000.0, 1),
                        "tte_days": round(tte_d, 3),
                        "end_ts": round(end_ts, 3),
                        "obi": round(float(book.top_k_obi()), 3),
                        "volume24hr": round(_sf(market.get("volume24hr") or market.get("volumeNum"), 0.0), 2),
                        "spread": round(max(0.0, ba - bb), 5),
                    }
                    if extra_fields:
                        out_tk.update(dict(extra_fields))
                    return out_tk

    # 2. Non-buried 0%-fee POST_ONLY_MAKER bid (`P1-01`: pass `exp_tk_m`, never zone-locked `tk_b`)
    tk_b = canonical_tick_size(bb, exp_tk_m)
    tk_step = 0.001 if (exp_tk_m is None and bb >= 0.959) else tk_b
    tk_ask = canonical_tick_size(min(0.99, ba), exp_tk_m)
    cand_px = bb + tk_step if (ba - bb) >= (2.0 * tk_step - 1e-9) else bb
    lim_px, _ = snap_price_to_tick(min(max_maker_px, ba - tk_ask, cand_px), "BUY", exp_tk_m)
    if lim_px < 0.50 or lim_px < bb - 1e-9 or lim_px >= ba - 1e-9:
        return None
    edge_mk_bps = (1.0 - lim_px) * 10000.0
    eff_15x_mk = round(min(0.998, lim_px + 0.003), 5)
    if edge_mk_bps < float(min_edge_bps) or eff_15x_mk >= 0.9985:
        return None
    q_mk = round(math.floor((budget / lim_px) * 100.0) / 100.0, 2)
    if q_mk < MIN_ORDER_SHARES or (q_mk * lim_px) < MIN_LEG_NOTIONAL_USD or (q_mk * lim_px) > budget + 1e-6:
        return None
    out_mk: Dict[str, Any] = {
        "track": track_id,
        "track_id": track_id,
        "sub_engine": f"{sub_engine}_MAKER",
        "is_r0": True,
        "r0_structure": "DETERMINISTIC_SINGLE_LEG_CLINCH",
        "deterministic_clinch_verified": True,
        "execution_mode": "POST_ONLY_MAKER",
        "r0_execution_mode": "POST_ONLY_MAKER",
        "market_id": mid,
        "condition_id": str(market.get("conditionId") or ""),
        "event_id": str(event_id or mid),
        "cluster_id": str(cluster_id),
        "factor_key": str(factor_key),
        "question": str(market.get("question") or "")[:130],
        "side": side_u,
        "token_id": str(token_id),
        "p_model": 1.0,
        "p_yes_fair": 1.0 if side_u == "YES" else 0.0,
        "fee_type": "zero_fee_maker",
        "limit_px": lim_px,
        "entry_px": lim_px,
        "entry_px_15x": eff_15x_mk,
        "shares": q_mk,
        "notional_usd": round(q_mk * lim_px, 4),
        "edge_bps": round(edge_mk_bps, 1),
        "edge_15x_bps": round((1.0 - eff_15x_mk) * 10000.0, 1),
        "quote_ttl_sec": 900.0,
        "cancel_on_mid_drop": 0.025,
        "tte_days": round(tte_d, 3),
        "end_ts": round(end_ts, 3),
        "obi": round(float(book.top_k_obi()), 3),
        "volume24hr": round(_sf(market.get("volume24hr") or market.get("volumeNum"), 0.0), 2),
        "spread": round(max(0.0, ba - bb), 5),
    }
    if extra_fields:
        out_mk.update(dict(extra_fields))
    return out_mk


# ---------------------------------------------------------------------------
# Specialized Parsers for the 32 Pure-R0 Tournament Models
# ---------------------------------------------------------------------------

_CRYPTO_SYM_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("BTC", re.compile(r"\b(?:bitcoin|btc)\b", re.I)),
    ("ETH", re.compile(r"\b(?:ethereum|eth)\b", re.I)),
    ("SOL", re.compile(r"\b(?:solana|sol)\b", re.I)),
    ("XRP", re.compile(r"\b(?:ripple|xrp)\b", re.I)),
    ("BNB", re.compile(r"\b(?:binance\s+coin|bnb)\b", re.I)),
    ("DOGE", re.compile(r"\b(?:dogecoin|doge)\b", re.I)),
    ("HYPE", re.compile(r"\b(?:hyperliquid|hype)\b", re.I)),
    ("AVAX", re.compile(r"\b(?:avalanche|avax)\b", re.I)),
    ("LINK", re.compile(r"\b(?:chainlink|link)\b", re.I)),
    ("SUI", re.compile(r"\bsui\b", re.I)),
    ("ADA", re.compile(r"\b(?:cardano|ada)\b", re.I)),
)

_EQ_CMDTY_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("NVDA", re.compile(r"\b(?:nvidia|nvda)\b", re.I)),
    ("TSLA", re.compile(r"\b(?:tesla|tsla)\b", re.I)),
    ("AAPL", re.compile(r"\b(?:apple|aapl)\b", re.I)),
    ("MSFT", re.compile(r"\b(?:microsoft|msft)\b", re.I)),
    ("AMZN", re.compile(r"\b(?:amazon|amzn)\b", re.I)),
    ("GOOGL", re.compile(r"\(\s*googl\s*\)|\bgoogl\b", re.I)),
    ("GOOG", re.compile(r"\(\s*goog\s*\)|\bgoog\b", re.I)),
    ("META", re.compile(r"\b(?:meta\s+platforms|meta\s+stock)\b|\(\s*meta\s*\)", re.I)),
    ("PLTR", re.compile(r"\b(?:palantir|pltr)\b", re.I)),
    ("NFLX", re.compile(r"\b(?:netflix|nflx)\b", re.I)),
    ("COIN", re.compile(r"\bcoinbase\s+(?:global|stock|shares)\b|\(\s*coin\s*\)", re.I)),
    ("MSTR", re.compile(r"\b(?:microstrategy|mstr)\b", re.I)),
    ("SPY", re.compile(r"\bspy\b", re.I)),
    ("SPX", re.compile(r"\b(?:s&p\s*500|spx)\b", re.I)),
    ("QQQ", re.compile(r"\bqqq\b", re.I)),
    ("NDX", re.compile(r"\b(?:nasdaq[\s-]*100|ndx)\b", re.I)),
    ("IXIC", re.compile(r"\b(?:nasdaq\s+composite|ixic)\b", re.I)),
    ("BRENT", re.compile(r"\bbrent(?:\s+crude)?\b", re.I)),
    ("WTI", re.compile(r"\bwti\b|\(\s*cl\s*\)|(?<!brent\s)\bcrude\s+oil\b", re.I)),
    ("NG", re.compile(r"\b(?:natural\s+gas|henry\s+hub)\b", re.I)),
)

_EXCHANGE_PHRASE_STRIP_RE = re.compile(
    r"\b(?:on|at|via|per|from|according\s+to)\s+(?:binance|coinbase|kraken|nasdaq|nyse|deribit|pyth|chainlink|yahoo(?:\s+finance)?|cme)\b",
    re.I,
)
_ETF_OR_FUNDAMENTAL_BAD_RE = re.compile(
    r"\b(?:etf|etfs|gld|slv|ibit|fbtc|ishares|grayscale|inflows?|outflows?|eps|revenue|earnings|dividend|volume|open\s+above|open\s+below|opening\s+price)\b",
    re.I,
)

_DOLLAR_NUM_RE = re.compile(r"\$\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*([km])?\b", re.I)
_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _parse_dollar_values(text: str) -> List[float]:
    out: List[float] = []
    for m in _DOLLAR_NUM_RE.finditer(str(text or "")):
        raw = float(m.group(1).replace(",", ""))
        suf = (m.group(2) or "").lower()
        if suf == "k":
            raw *= 1_000.0
        elif suf == "m":
            raw *= 1_000_000.0
        if raw > 0.0:
            out.append(raw)
    return out


def _detect_asset_symbol(text: str, res_src: str = "", desc: str = "") -> Tuple[str, str]:
    """
    Returns `(asset_symbol, domain: 'CRYPTO' | 'FINANCE' | '')` (`P0-04` hardened):
      - Strips venue attribution phrases (`on Coinbase`, `on Nasdaq`, `via Chainlink`) before matching.
      - Isolates `XAU_FUT` (`GC=F`) vs `XAU_SPOT` (`XAUUSD`), `WTI` vs `BRENT`, `GOOGL` vs `GOOG`, `NDX` vs `IXIC`.
      - Fails closed (`("", "")`) if `>= 2` distinct underlying symbols appear in `text`.
    """
    s_clean = _EXCHANGE_PHRASE_STRIP_RE.sub(" ", str(text or ""))
    sl = s_clean.lower()
    meta_l = f"{sl} {str(res_src or '').lower()} {str(desc or '').lower()}"
    matches: List[Tuple[str, str]] = []

    if re.search(r"\b(?:gold|xau(?:usd)?)\b", sl):
        is_fut = bool(re.search(r"\(\s*gc\s*\)|\bgc=f\b|\bfutures\b|\bcomex\b", meta_l))
        matches.append((("XAU_FUT" if is_fut else "XAU_SPOT"), "FINANCE"))
    if re.search(r"\b(?:silver|xag(?:usd)?)\b", sl):
        is_fut = bool(re.search(r"\(\s*si\s*\)|\bsi=f\b|\bfutures\b|\bcomex\b", meta_l))
        matches.append((("XAG_FUT" if is_fut else "XAG_SPOT"), "FINANCE"))
    for sym, pat in _EQ_CMDTY_PATTERNS:
        if pat.search(s_clean):
            matches.append((sym, "FINANCE"))
    for sym, pat in _CRYPTO_SYM_PATTERNS:
        if pat.search(s_clean):
            matches.append((sym, "CRYPTO"))

    uniq = {(sym, dom) for sym, dom in matches}
    if len(uniq) != 1:
        return "", ""
    return next(iter(uniq))


def parse_r0_price_contract(
    question: str,
    event_title: str = "",
    group_title: str = "",
    *,
    res_src: str = "",
    description: str = "",
    spot_price: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    Classifies a price market cleanly into one of (`P0-01` & `P0-04` hardened):
      - `TERMINAL_ABOVE`: `{S_T > K}` (`strict: bool`)
      - `TERMINAL_BELOW`: `{S_T < K}` (`strict: bool`)
      - `TERMINAL_RANGE`: `{K_lo <= S_T <= K_hi}`
      - `TOUCH_UP`: `{max_{t in W} S_t >= K}`
      - `TOUCH_DOWN`: `{min_{t in W} S_t <= K}`
    Rejects ETFs/inflows/EPS/revenue, multi-asset comparisons, race barriers, and ambiguous below-spot `"hit"`s.
    """
    q = str(question or "").strip()
    et = str(event_title or "").strip()
    gt = str(group_title or "").strip()
    blob = f"{et} {q} {gt}"
    bl = f" {blob.lower()} "
    if _ETF_OR_FUNDAMENTAL_BAD_RE.search(blob):
        return None
    if any(
        w in bl
        for w in (
            "market cap",
            "fdv",
            "dominance",
            "outperform",
            " not ",
            "n't ",
            "never ",
            " first",
            "before $",
            "before dipping",
            "all-time high",
            "all time high",
        )
    ):
        return None
    asset, dom = _detect_asset_symbol(blob, res_src=res_src, desc=description)
    if not asset:
        return None

    ql = q.lower()
    gtl = gt.lower()
    etl = et.lower()
    is_touch = (
        any(w in ql or w in etl for w in ("hit ", "hit $", "reach ", "touch ", "dip to", "dip below"))
        or ("what price will " in etl and (" hit" in etl or " reach" in etl))
        or ("↑" in gt or "↓" in gt)
    )

    if is_touch:
        vals = _parse_dollar_values(gt) or _parse_dollar_values(q)
        if len(vals) != 1:
            return None
        k_val = vals[0]
        # 1. Explicit arrow in groupItemTitle takes absolute priority (`P0-01`)!
        if "↓" in gt and "↑" not in gt:
            if spot_price > 0.0 and k_val >= spot_price * 0.995:
                return None
            return {"kind": "TOUCH_DOWN", "asset": asset, "domain": dom, "strike": k_val}
        if "↑" in gt and "↓" not in gt:
            if spot_price > 0.0 and k_val <= spot_price * 1.005:
                return None
            return {"kind": "TOUCH_UP", "asset": asset, "domain": dom, "strike": k_val}
        if "↑" in gt and "↓" in gt:
            return None
        # 2. Explicit directional verb in question/groupItemTitle
        has_down_verb = bool(re.search(r"\b(?:dip|dips|drop|drops|fall|falls|plunge|low)\b", f"{ql} {gtl}"))
        has_up_only_verb = bool(re.search(r"\b(?:reach|climb|rise|surge|rally|above|high)\b", f"{ql} {gtl}"))
        if has_down_verb and not has_up_only_verb:
            if spot_price > 0.0 and k_val >= spot_price * 0.995:
                return None
            return {"kind": "TOUCH_DOWN", "asset": asset, "domain": dom, "strike": k_val}
        if has_up_only_verb and not has_down_verb:
            if spot_price > 0.0 and k_val <= spot_price * 1.005:
                return None
            return {"kind": "TOUCH_UP", "asset": asset, "domain": dom, "strike": k_val}
        # 3. Bare `"hit $K"` / `"touch $K"` without `"↑"`/`"↓"`/`"reach"`/`"dip"`: REQUIRE live `spot_price > 0`!
        if spot_price > 0.0 and dom == "CRYPTO":
            if k_val > spot_price * 1.01:
                return {"kind": "TOUCH_UP", "asset": asset, "domain": dom, "strike": k_val}
            if k_val < spot_price * 0.99:
                return {"kind": "TOUCH_DOWN", "asset": asset, "domain": dom, "strike": k_val}
        return None

    # Terminal range
    if "between" in ql:
        vals = _parse_dollar_values(q)
        if len(vals) != 2:
            return None
        lo, hi = min(vals), max(vals)
        if hi <= lo:
            return None
        return {"kind": "TERMINAL_RANGE", "asset": asset, "domain": dom, "lo": lo, "hi": hi}

    vals_q = _parse_dollar_values(q)
    if len(vals_q) != 1:
        return None
    k_v = vals_q[0]
    has_above = bool(re.search(r"\b(?:above|over|greater\s+than|higher\s+than|at\s+least|exceed|close\s+above)\b|>=", ql))
    has_below = bool(re.search(r"\b(?:below|under|less\s+than|lower\s+than|at\s+most|close\s+below)\b|<=", ql))
    if has_above == has_below:
        return None
    if has_above:
        strict_gt = not bool(re.search(r"\bat\s+least\b|>=|≥|\bor\s+(?:more|higher|above)\b", ql))
        return {"kind": "TERMINAL_ABOVE", "asset": asset, "domain": dom, "strike": k_v, "strict": strict_gt}
    strict_lt = not bool(re.search(r"\bat\s+most\b|<=|≤|\bor\s+(?:less|lower|below)\b", ql))
    return {"kind": "TERMINAL_BELOW", "asset": asset, "domain": dom, "strike": k_v, "strict": strict_lt}


_DEADLINE_BY_RE = re.compile(
    r"\b(?:by|before|on\s+or\s+before)\s+"
    r"(?:the\s+end\s+of\s+)?"
    r"(?:(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?|"
    r"(20\d{2})-(\d{2})-(\d{2}))",
    re.I,
)


_DEADLINE_STATE_SNAPSHOT_BAD_RE = re.compile(
    r"\b(?:control|controls|hold|holds|lead|leads|be\s+above|be\s+below|be\s+over|be\s+under|be\s+ceo|"
    r"be\s+president|be\s+prime\s+minister|stay\s+|remain\s+|approval|favorability|net\s+worth)\b",
    re.I,
)


def extract_deadline_stem_and_ts(question: str, end_ts: float, ref_year: int = 2026) -> Optional[Tuple[str, str, float]]:
    """
    Masks the exact `"by <Date>"` clause from a cumulative survival question (`P0-11` hardened):
      - Rejects snapshot/reversible predicates (`control`, `be above`, `lead`, `be CEO`, etc.).
      - Parses exact calendar `YYYY-MM-DD` from `_DEADLINE_BY_RE` so rung ordering is verified on BOTH
        parsed prose date AND Gamma `end_ts`.
    """
    q = str(question or "").strip()
    ql = f" {q.lower()} "
    if any(neg in ql for neg in (" not ", "n't ", "never ", "without ", "fail to ")):
        return None
    if any(bad in ql for bad in ("between ", " exactly ", " on ", "hit $", "dip to")):
        return None
    if _DEADLINE_STATE_SNAPSHOT_BAD_RE.search(q):
        return None
    matches = list(_DEADLINE_BY_RE.finditer(q))
    if len(matches) != 1 or end_ts <= 0.0:
        return None
    m = matches[0]
    if m.group(4):
        yr, mon, day = int(m.group(4)), int(m.group(5)), int(m.group(6))
    else:
        mon = _MONTH_MAP.get((m.group(1) or "")[:3].lower(), 0)
        day = int(m.group(2) or 0)
        if m.group(3):
            yr = int(m.group(3))
        else:
            yr = datetime.fromtimestamp(end_ts, tz=timezone.utc).year if end_ts > 0.0 else int(ref_year)
    if not (2024 <= yr <= 2035 and 1 <= mon <= 12 and 1 <= day <= 31):
        return None
    parsed_ymd = f"{yr:04d}-{mon:02d}-{day:02d}"
    stem = (q[: m.start()] + " BY_DATE " + q[m.end() :]).lower()
    stem = re.sub(r"[^a-z0-9_]+", " ", stem)
    stem = " ".join(stem.split())
    if len(stem) < 12:
        return None
    return stem, parsed_ymd, float(end_ts)


def _is_half_hook(line: float) -> bool:
    return abs((abs(float(line)) % 1.0) - 0.5) < 1e-6


def _norm_team(s: str) -> str:
    t = re.sub(r"[^a-z0-9]+", " ", str(s or "").lower())
    return " ".join(t.split())


_CLUB_SUFFIX_STRIP_RE = re.compile(r"^(?:fc|cf|sc|afc)\s+|\s+(?:fc|cf|sc|afc)$", re.I)


def _team_eq(a: str, b: str) -> bool:
    """Strict exact normalized equality (`P0-07`: NEVER substring-match `'Michigan'` into `'Michigan State'`!)."""
    na, nb = _norm_team(a), _norm_team(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    na_c = " ".join(_CLUB_SUFFIX_STRIP_RE.sub("", na).split())
    nb_c = " ".join(_CLUB_SUFFIX_STRIP_RE.sub("", nb).split())
    return bool(na_c and nb_c and len(na_c) >= 4 and na_c == nb_c)


def _question_subject_matches_team(question: str, team: str, opponent: str) -> bool:
    """Extracts `<Subject>` from `'Will <Subject> win/beat/defeat ...?'` and verifies exact match vs `team` != `opponent`."""
    m = re.match(r"^\s*will\s+(.+?)\s+(?:win|beat|defeat)\b", str(question or ""), re.I)
    if not m:
        return False
    subj = m.group(1).strip()
    return _team_eq(subj, team) and not _team_eq(subj, opponent)


_SUBPERIOD_BAD_RE = re.compile(
    r"\b(?:1st|2nd|3rd|4th|first|second|third|fourth)[\s-]+(?:half|quarter|period|set|innings?|map|frame)\b"
    r"|\b(?:f5|(?:first|1st)\s+\d+\s+innings?|series|game\s*[1-7]|doubleheader|team\s+totals?)\b"
    r"|\b(?:1h|2h|1q|2q|3q|4q|1p|2p|3p|q[1-4]|h[12]|p[1-3]|qtr|ot|overtime|halftime|half-time|regulation)\b"
    r"|\b(?:to\s+qualify|advance|lift\s+the\s+trophy|extra\s+time|penalt(?:y|ies)|regulation\s+time|60\s*min|cup|final|trophy|championship)\b",
    re.I,
)

_SPORTS_PROP_BAD_RE = re.compile(
    r"\b(?:rebounds?|assists?|touchdowns?|3-pointers?|threes|yards|receptions?|completions?|rushing|passing|"
    r"hits|home\s+runs?|strikeouts?|shots|saves|corners?|cards?|fouls?|offsides?|aces|double\s+faults?|"
    r"kills?|dragons?|barons?|towers?|inhibitors?)\b",
    re.I,
)


# ---------------------------------------------------------------------------
# Family I Evaluators (`R0_01` .. `R0_07`)
# ---------------------------------------------------------------------------

_R0_MONTH_NUM: Dict[str, int] = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_R0_WEEK_RANGE_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})\s*[-–]\s*(\d{1,2})(?:,?\s*(20\d{2}))?\b",
    re.IGNORECASE,
)
_R0_ON_SINGLE_DAY_RE = re.compile(
    r"\bon\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:,?\s*(20\d{2}))?\b",
    re.IGNORECASE,
)
_R0_IN_MONTH_RE = re.compile(
    r"\bin\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+(20\d{2}))?\b",
    re.IGNORECASE,
)


def infer_barrier_calendar_window_ts(
    question: str,
    end_ts: float,
) -> Optional[Tuple[float, float]]:
    """
    Glass-Box Colab NB01 (`R0_09`): Extracts exact calendar monitoring window `[start_ts, end_ts]`
    from explicit Polymarket touch-barrier prose (`on December 12`, `December 7-13`, `in December`)
    without ever falling back to CMS `createdAt` (`P0-03` safe).
    """
    if end_ts <= 0.0:
        return None
    end_dt = datetime.fromtimestamp(float(end_ts), tz=timezone.utc)
    q = str(question or "")
    m_wk = _R0_WEEK_RANGE_RE.search(q)
    if m_wk:
        mo = _R0_MONTH_NUM.get(m_wk.group(1).lower()[:3], 0)
        d1, d2 = int(m_wk.group(2)), int(m_wk.group(3))
        yr = int(m_wk.group(4)) if m_wk.group(4) else end_dt.year
        if 1 <= mo <= 12 and 1 <= d1 <= d2 <= 31:
            try:
                s_ts = datetime(yr, mo, d1, 0, 0, 0, tzinfo=timezone.utc).timestamp()
                e_ts = max(float(end_ts), datetime(yr, mo, d2, 23, 59, 59, tzinfo=timezone.utc).timestamp())
                return (s_ts, e_ts)
            except ValueError:
                return None
    m_dy = _R0_ON_SINGLE_DAY_RE.search(q)
    if m_dy:
        mo = _R0_MONTH_NUM.get(m_dy.group(1).lower()[:3], 0)
        dy = int(m_dy.group(2))
        yr = int(m_dy.group(3)) if m_dy.group(3) else end_dt.year
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            try:
                s_ts = datetime(yr, mo, dy, 0, 0, 0, tzinfo=timezone.utc).timestamp()
                e_ts = max(float(end_ts), datetime(yr, mo, dy, 23, 59, 59, tzinfo=timezone.utc).timestamp())
                return (s_ts, e_ts)
            except ValueError:
                return None
    m_mo = _R0_IN_MONTH_RE.search(q)
    if m_mo:
        mo = _R0_MONTH_NUM.get(m_mo.group(1).lower()[:3], 0)
        yr = int(m_mo.group(2)) if m_mo.group(2) else end_dt.year
        if 1 <= mo <= 12:
            try:
                last_day = calendar.monthrange(yr, mo)[1]
                s_ts = datetime(yr, mo, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp()
                e_ts = max(float(end_ts), datetime(yr, mo, last_day, 23, 59, 59, tzinfo=timezone.utc).timestamp())
                return (s_ts, e_ts)
            except ValueError:
                return None
    return None


def scan_r0_price_family_models(
    markets: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
    extract_date_fn: Any = None,
    spot_map: Optional[Mapping[str, float]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Evaluates Family I (`R0_01`..`R0_07`) + Cross-Horizon Barrier Inclusion (`R0_09`)
    across all hydrated crypto, equity, commodity, and barrier markets in a single O(G * K^2) pass.
    """
    out: Dict[str, List[Dict[str, Any]]] = {
        "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE": [],
        "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE": [],
        "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX": [],
        "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX": [],
        "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX": [],
        "R0_06_UP_BARRIER_MONOTONICITY_BOX": [],
        "R0_07_DOWN_BARRIER_MONOTONICITY_BOX": [],
        "R0_09_CROSS_HORIZON_BARRIER_INCLUSION_BOX": [],
    }
    parsed_rows: List[Dict[str, Any]] = []
    seen_mids: Set[str] = set()
    smap = dict(spot_map or {})

    for m in markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        mid = str(m.get("id") or "")
        if mid in seen_mids:
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        end_ts = parse_iso_ts_r0(m.get("endDate"))
        tte_d = (end_ts - now_ts) / 86400.0 if end_ts > now_ts else 0.0
        if not (0.04 <= tte_d <= 45.0):
            continue
        q = str(m.get("question") or "")
        et = str(m.get("_event_title") or "")
        gt = str(m.get("groupItemTitle") or "")
        res_src = str(m.get("resolutionSource") or "")
        desc = str(m.get("description") or "")
        sym_pre, _ = _detect_asset_symbol(f"{et} {q} {gt}", res_src=res_src, desc=desc)
        sp_px = _sf(smap.get(sym_pre), 0.0) if sym_pre else 0.0
        pc = parse_r0_price_contract(q, et, gt, res_src=res_src, description=desc, spot_price=sp_px)
        if pc is None:
            continue
        seen_mids.add(mid)
        eid = str(m.get("_event_id") or m.get("eventId") or mid)
        oracle = extract_r0_oracle_tag(m, eid)
        d_ymd = (
            extract_date_fn(q, str(m.get("endDate") or ""), ref_ts=now_ts)
            if callable(extract_date_fn)
            else str(m.get("endDate") or "")[:10]
        )
        # P0-03: NEVER fall back to CMS `createdAt` for barrier monitoring windows!
        # Glass-Box Colab NB01: If Gamma omits `startDate` on explicit calendar barrier markets
        # (`on December 12` / `December 7-13` / `in December`), derive exact prose calendar start.
        start_ts = parse_iso_ts_r0(m.get("startDate") or m.get("_event_start_date"))
        if start_ts <= 0.0 and str(pc.get("kind") or "").startswith("TOUCH_"):
            cal_win = infer_barrier_calendar_window_ts(q, end_ts)
            if cal_win is not None:
                start_ts = float(cal_win[0])
        cat = "crypto" if pc["domain"] == "CRYPTO" else "finance"
        ov = infer_r0_order_version(m)
        has_exp_v24, v24_val = _extract_leg_vol24_info(m)
        parsed_rows.append({
            **pc,
            "m": m,
            "market_id": mid,
            "condition_id": str(m.get("conditionId") or ""),
            "event_id": eid,
            "question": q,
            "oracle": oracle,
            "date_ymd": d_ymd,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "tte_days": tte_d,
            "category": cat,
            "fees_enabled": m.get("feesEnabled"),
            "fee_type": m.get("feeType"),
            "fee_schedule": m.get("feeSchedule") or m.get("fee_schedule"),
            "tick_size": m.get("orderPriceMinTickSize") or m.get("minimum_tick_size"),
            "neg_risk": bool(m.get("negRisk", False)),
            "order_version": ov,
            "volume24hr": v24_val,
            "_has_explicit_vol24": has_exp_v24,
            "yt": yt,
            "nt": nt,
            "yb": books[yt],
            "nb": books[nt],
        })

    def _mk_leg(row: Mapping[str, Any], side: str) -> Dict[str, Any]:
        is_y = side.upper() == "YES"
        lg_d: Dict[str, Any] = {
            "market_id": row["market_id"],
            "condition_id": row["condition_id"],
            "event_id": row["event_id"],
            "question": row["question"],
            "side": "YES" if is_y else "NO",
            "token_id": row["yt"] if is_y else row["nt"],
            "book": row["yb"] if is_y else row["nb"],
            "fees_enabled": row["fees_enabled"],
            "fee_type": row["fee_type"],
            "fee_schedule": row.get("fee_schedule"),
            "tick_size": row.get("tick_size"),
            "category": row["category"],
            "neg_risk": row["neg_risk"],
            "order_version": row["order_version"],
            "_has_explicit_vol24": bool(row.get("_has_explicit_vol24", False)),
            "end_ts": row["end_ts"],
            "tte_days": row["tte_days"],
        }
        if row.get("_has_explicit_vol24") or _sf(row.get("volume24hr"), 0.0) > 0.0:
            lg_d["volume24hr"] = _sf(row.get("volume24hr"), 0.0)
        return lg_d

    def _hr(fkey: str) -> Optional[float]:
        return headroom_fn(fkey) if callable(headroom_fn) else None

    # Group terminal contracts by (asset, domain, oracle, date_ymd)
    term_groups: Dict[Tuple[str, str, str, str], List[Dict[str, Any]]] = {}
    touch_by_asset: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    for r in parsed_rows:
        if r["kind"].startswith("TERMINAL_") and r["date_ymd"]:
            term_groups.setdefault((r["asset"], r["domain"], r["oracle"], r["date_ymd"]), []).append(r)
        elif r["kind"].startswith("TOUCH_"):
            touch_by_asset.setdefault((r["asset"], r["kind"], r["oracle"]), []).append(r)

    # 1. R0_01 / R0_02 / R0_03 / R0_04 on same-date terminal cohorts
    for (asset, dom, _orc, d_ymd), rows in term_groups.items():
        aboves = sorted(
            [r for r in rows if r["kind"] == "TERMINAL_ABOVE"],
            key=lambda x: float(x["strike"]),
        )
        ranges = [r for r in rows if r["kind"] == "TERMINAL_RANGE"]

        # R0_01 (Crypto) & R0_02 (Equity/Commodity) Strike Ladder Dominance
        tid_dom = (
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"
            if dom == "CRYPTO"
            else "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE"
        )
        fkey_dom = f"R0_STRK:{asset}:{d_ymd}"
        cands_dom: List[Dict[str, Any]] = []
        for i in range(len(aboves)):
            for j in range(i + 1, len(aboves)):
                r_lo, r_hi = aboves[i], aboves[j]
                if r_hi["strike"] <= r_lo["strike"] * 1.0005:
                    continue
                # P0-03: Strict exact timestamp equality (<= 1s) so 5-min expiries (300s apart) NEVER pair!
                if abs(r_hi["end_ts"] - r_lo["end_ts"]) > 1.0:
                    continue
                cand = evaluate_r0_multi_leg_box(
                    track_id=tid_dom,
                    sub_engine="TERMINAL_STRIKE_MONOTONE_BOX",
                    cluster_id=fkey_dom,
                    factor_key=fkey_dom,
                    event_id=r_lo["event_id"],
                    legs_spec=[_mk_leg(r_lo, "YES"), _mk_leg(r_hi, "NO")],
                    nav_usd=nav_usd,
                    factor_headroom_usd=_hr(fkey_dom),
                    extra_fields={"asset": asset, "strike": r_lo["strike"], "strike_hi": r_hi["strike"]},
                )
                if cand is not None:
                    cands_dom.append(cand)
        out[tid_dom].extend(select_top_k_r0_rungs(cands_dom, max_k=3))

        # R0_03 (Range subset Above K0, K0 < lo) & R0_04 (Range disjoint Above K3, K3 > hi)
        if ranges and aboves:
            fkey_03 = f"R0_RNGLO:{asset}:{d_ymd}"
            fkey_04 = f"R0_RNGHI:{asset}:{d_ymd}"
            cands_03: List[Dict[str, Any]] = []
            cands_04: List[Dict[str, Any]] = []
            for rng in ranges:
                lo_k, hi_k = float(rng["lo"]), float(rng["hi"])
                for abv in aboves:
                    if abs(abv["end_ts"] - rng["end_ts"]) > 1.0:
                        continue
                    ka = float(abv["strike"])
                    # Strict inequality K_a < lo_k eliminates any boundary-equality ambiguity at S_T == lo_k!
                    if ka < lo_k * 0.9999:
                        c3 = evaluate_r0_multi_leg_box(
                            track_id="R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
                            sub_engine="RANGE_IMPLIES_ABOVE_LOWER_BOX",
                            cluster_id=fkey_03,
                            factor_key=fkey_03,
                            event_id=rng["event_id"],
                            legs_spec=[_mk_leg(rng, "NO"), _mk_leg(abv, "YES")],
                            nav_usd=nav_usd,
                            factor_headroom_usd=_hr(fkey_03),
                            extra_fields={"asset": asset, "strike": ka, "strike_hi": hi_k},
                        )
                        if c3 is not None:
                            cands_03.append(c3)
                    elif ka > hi_k * 1.0001:
                        c4 = evaluate_r0_multi_leg_box(
                            track_id="R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
                            sub_engine="RANGE_DISJOINT_ABOVE_UPPER_BOX",
                            cluster_id=fkey_04,
                            factor_key=fkey_04,
                            event_id=rng["event_id"],
                            legs_spec=[_mk_leg(rng, "NO"), _mk_leg(abv, "NO")],
                            nav_usd=nav_usd,
                            factor_headroom_usd=_hr(fkey_04),
                            extra_fields={"asset": asset, "strike": lo_k, "strike_hi": ka},
                        )
                        if c4 is not None:
                            cands_04.append(c4)
            out["R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX"].extend(select_top_k_r0_rungs(cands_03, max_k=3))
            out["R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX"].extend(select_top_k_r0_rungs(cands_04, max_k=3))

    # 2. R0_06 (UP barrier monotonicity), R0_07 (DOWN barrier monotonicity), R0_09 (Same-strike cross-horizon)
    for (asset, t_kind, orc_t), t_rows in touch_by_asset.items():
        if len(t_rows) < 2 or orc_t == "GENERIC":
            continue
        cands_06_07: List[Dict[str, Any]] = []
        cands_09: List[Dict[str, Any]] = []
        for i in range(len(t_rows)):
            for j in range(len(t_rows)):
                if i == j:
                    continue
                r1, r2 = t_rows[i], t_rows[j]
                if orc_t.startswith("EVENT:") and r1["event_id"] != r2["event_id"]:
                    continue
                if r1["end_ts"] <= 0.0 or r2["end_ts"] <= 0.0:
                    continue
                same_ev_win = (
                    r1["event_id"] == r2["event_id"]
                    and abs(r1["end_ts"] - r2["end_ts"]) <= 1.0
                    and abs(r1["start_ts"] - r2["start_ts"]) <= 1.0
                )
                if not same_ev_win and (r1["start_ts"] <= 0.0 or r2["start_ts"] <= 0.0):
                    continue
                k1, k2 = float(r1["strike"]), float(r2["strike"])

                # R0_09: Directional strike inclusion (`P0-02`) + strict 0s window subset `[start_1, end_1] subset [start_2, end_2]` (`P0-03`)
                dir_strike_ok = (
                    (t_kind == "TOUCH_UP" and k2 <= k1 + 1e-9 and abs(k1 - k2) / max(1e-6, k1) <= 0.0005)
                    or (t_kind == "TOUCH_DOWN" and k2 >= k1 - 1e-9 and abs(k1 - k2) / max(1e-6, k1) <= 0.0005)
                )
                if dir_strike_ok and r1["start_ts"] > 0.0 and r2["start_ts"] > 0.0 and (r2["end_ts"] - r1["end_ts"]) >= 18.0 * 3600.0:
                    if r2["start_ts"] <= r1["start_ts"] and r1["start_ts"] <= now_ts:
                        fkey_09 = f"R0_HBAR:{asset}:{int(round(k1))}"
                        c9 = evaluate_r0_multi_leg_box(
                            track_id="R0_09_CROSS_HORIZON_BARRIER_INCLUSION_BOX",
                            sub_engine="SAME_STRIKE_HORIZON_SUBSET_BOX",
                            cluster_id=fkey_09,
                            factor_key=fkey_09,
                            event_id=r1["event_id"],
                            legs_spec=[_mk_leg(r1, "NO"), _mk_leg(r2, "YES")],
                            nav_usd=nav_usd,
                            factor_headroom_usd=_hr(fkey_09),
                            extra_fields={"asset": asset, "strike": k1},
                        )
                        if c9 is not None:
                            cands_09.append(c9)

                # R0_06: UP barrier K1 < K2, strict 0s window subset `W2 subset W1` (`Hit K2 in W2 => Hit K1 in W1`)
                if t_kind == "TOUCH_UP" and k2 > k1 * 1.001:
                    if same_ev_win or (r1["start_ts"] <= r2["start_ts"] and r2["end_ts"] <= r1["end_ts"]):
                        fkey_06 = f"R0_UPBAR:{asset}:{r1['date_ymd'] or r1['event_id']}"
                        c6 = evaluate_r0_multi_leg_box(
                            track_id="R0_06_UP_BARRIER_MONOTONICITY_BOX",
                            sub_engine="UP_BARRIER_MONOTONE_BOX",
                            cluster_id=fkey_06,
                            factor_key=fkey_06,
                            event_id=r1["event_id"],
                            legs_spec=[_mk_leg(r1, "YES"), _mk_leg(r2, "NO")],
                            nav_usd=nav_usd,
                            factor_headroom_usd=_hr(fkey_06),
                            extra_fields={"asset": asset, "strike": k1, "strike_hi": k2},
                        )
                        if c6 is not None:
                            cands_06_07.append(c6)

                # R0_07: DOWN barrier K1 < K2, strict 0s window subset `W1 subset W2` (`Dip K1 in W1 => Dip K2 in W2`)
                if t_kind == "TOUCH_DOWN" and k2 > k1 * 1.001:
                    if same_ev_win or (r2["start_ts"] <= r1["start_ts"] and r1["end_ts"] <= r2["end_ts"]):
                        fkey_07 = f"R0_DNBAR:{asset}:{r2['date_ymd'] or r2['event_id']}"
                        c7 = evaluate_r0_multi_leg_box(
                            track_id="R0_07_DOWN_BARRIER_MONOTONICITY_BOX",
                            sub_engine="DOWN_BARRIER_MONOTONE_BOX",
                            cluster_id=fkey_07,
                            factor_key=fkey_07,
                            event_id=r2["event_id"],
                            legs_spec=[_mk_leg(r1, "NO"), _mk_leg(r2, "YES")],
                            nav_usd=nav_usd,
                            factor_headroom_usd=_hr(fkey_07),
                            extra_fields={"asset": asset, "strike": k1, "strike_hi": k2},
                        )
                        if c7 is not None:
                            cands_06_07.append(c7)

        tid_b = (
            "R0_06_UP_BARRIER_MONOTONICITY_BOX"
            if t_kind == "TOUCH_UP"
            else "R0_07_DOWN_BARRIER_MONOTONICITY_BOX"
        )
        out[tid_b].extend(select_top_k_r0_rungs(cands_06_07, max_k=3))
        out["R0_09_CROSS_HORIZON_BARRIER_INCLUSION_BOX"].extend(select_top_k_r0_rungs(cands_09, max_k=3))

    # 3. R0_05: Terminal Close > K_close implies One-Touch Hit UP <= K_hit (with 20 bps buffer + explicit identical oracle!)
    for (asset, _dom, orc, _d_ymd), t_list in term_groups.items():
        if orc == "GENERIC" or orc.startswith("EVENT:"):
            continue
        up_touches = touch_by_asset.get((asset, "TOUCH_UP", orc)) or []
        if not up_touches:
            continue
        cands_05: List[Dict[str, Any]] = []
        for r_cl in t_list:
            if r_cl["kind"] != "TERMINAL_ABOVE":
                continue
            for r_ht in up_touches:
                if r_ht["start_ts"] <= 0.0 or r_ht["start_ts"] > now_ts:
                    continue
                if r_cl["end_ts"] < r_ht["start_ts"] or r_cl["end_ts"] > r_ht["end_ts"]:
                    continue
                # Close >= K_close >= K_hit * 1.002 guarantees candle High >= Close >= K_hit!
                if float(r_cl["strike"]) >= float(r_ht["strike"]) * 1.002:
                    fkey_05 = f"R0_CLHIT:{asset}:{r_cl['date_ymd']}"
                    c5 = evaluate_r0_multi_leg_box(
                        track_id="R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
                        sub_engine="CLOSE_IMPLIES_TOUCH_BOX",
                        cluster_id=fkey_05,
                        factor_key=fkey_05,
                        event_id=r_cl["event_id"],
                        legs_spec=[_mk_leg(r_cl, "NO"), _mk_leg(r_ht, "YES")],
                        nav_usd=nav_usd,
                        factor_headroom_usd=_hr(fkey_05),
                        extra_fields={"asset": asset, "strike": float(r_ht["strike"]), "strike_hi": float(r_cl["strike"])},
                    )
                    if c5 is not None:
                        cands_05.append(c5)
        out["R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX"].extend(select_top_k_r0_rungs(cands_05, max_k=3))

    return out


# ---------------------------------------------------------------------------
# Family II Evaluators (`R0_08`, `R0_10`, `R0_11`, `R0_12`)
# ---------------------------------------------------------------------------

def evaluate_r0_08_deadline_survival_event(
    ev: Mapping[str, Any],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    extract_tokens_fn: Any = None,
    return_top_k: bool = False,
) -> Any:
    """`R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX`: `Occurs by T1 => Occurs by T2` (`T1 < T2`, identical stem)."""
    eid = str(ev.get("id") or "")
    if not eid:
        return [] if return_top_k else None
    by_stem: Dict[str, List[Dict[str, Any]]] = {}
    for m in (ev.get("markets") or []):
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        end_ts = parse_iso_ts_r0(m.get("endDate"))
        tte_d = (end_ts - now_ts) / 86400.0
        if not (0.20 <= tte_d <= 60.0):
            continue
        st_res = extract_deadline_stem_and_ts(str(m.get("question") or ""), end_ts)
        if st_res is None:
            continue
        stem, parsed_ymd, _ = st_res
        by_stem.setdefault(stem, []).append({
            "m": m,
            "market_id": str(m.get("id") or ""),
            "condition_id": str(m.get("conditionId") or ""),
            "event_id": eid,
            "question": str(m.get("question") or ""),
            "parsed_ymd": parsed_ymd,
            "end_ts": end_ts,
            "tte_days": tte_d,
            "yt": yt,
            "nt": nt,
            "yb": books[yt],
            "nb": books[nt],
        })

    cands_08: List[Dict[str, Any]] = []
    fkey = f"R0_CAL:{eid}"
    for _stem, rungs in by_stem.items():
        if len(rungs) < 2:
            continue
        rungs.sort(key=lambda x: (x["parsed_ymd"], x["end_ts"]))
        for i in range(len(rungs)):
            for j in range(i + 1, len(rungs)):
                r1, r2 = rungs[i], rungs[j]
                if r2["parsed_ymd"] <= r1["parsed_ymd"] or (r2["end_ts"] - r1["end_ts"]) < 12.0 * 3600.0:
                    continue
                legs = [
                    _attach_market_vol24({
                        "market_id": r1["market_id"], "condition_id": r1["condition_id"], "event_id": eid,
                        "question": r1["question"], "side": "NO", "token_id": r1["nt"], "book": r1["nb"],
                        "fees_enabled": r1["m"].get("feesEnabled"), "fee_type": r1["m"].get("feeType"), "fee_schedule": r1["m"].get("feeSchedule") or r1["m"].get("fee_schedule"),
                        "category": "politics", "neg_risk": bool(r1["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(r1["m"]),
                        "end_ts": r1["end_ts"], "tte_days": r1["tte_days"],
                    }, r1["m"]),
                    _attach_market_vol24({
                        "market_id": r2["market_id"], "condition_id": r2["condition_id"], "event_id": eid,
                        "question": r2["question"], "side": "YES", "token_id": r2["yt"], "book": r2["yb"],
                        "fees_enabled": r2["m"].get("feesEnabled"), "fee_type": r2["m"].get("feeType"), "fee_schedule": r2["m"].get("feeSchedule") or r2["m"].get("fee_schedule"),
                        "category": "politics", "neg_risk": bool(r2["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(r2["m"]),
                        "end_ts": r2["end_ts"], "tte_days": r2["tte_days"],
                    }, r2["m"]),
                ]
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX",
                    sub_engine="DEADLINE_SURVIVAL_MONOTONE_BOX",
                    cluster_id=fkey,
                    factor_key=fkey,
                    event_id=eid,
                    legs_spec=legs,
                    nav_usd=nav_usd,
                    factor_headroom_usd=factor_headroom_usd,
                )
                if cand is not None:
                    cands_08.append(cand)
    top_08 = select_top_k_r0_rungs(cands_08, max_k=3)
    if return_top_k:
        return top_08
    return top_08[0] if top_08 else None


def evaluate_r0_10_earthquake_ladder_event(
    ev: Mapping[str, Any],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_quake_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    extract_tokens_fn: Any = None,
) -> Optional[Dict[str, Any]]:
    """
    `R0_10_EARTHQUAKE_COUNT_THRESHOLD_LADDER_BOX`:
      - Cumulative upper-tail inclusion (`>= K_2` implies `>= K_1` for `K_1 < K_2` at same magnitude)
      - Disjoint integer count brackets `B_i cap B_j == empty` -> `NO_i + NO_j >= $1.00`.
    """
    eid = str(ev.get("id") or "")
    etitle = str(ev.get("title") or "")
    if not eid or not callable(parse_quake_fn):
        return None
    rows: List[Dict[str, Any]] = []
    for m in (ev.get("markets") or []):
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        q_m = str(m.get("question") or "")
        pq = parse_quake_fn(f"{etitle} {q_m}")
        if pq is None:
            continue
        mag, lo_i, hi_i = pq
        # Build count-masked stem so regional submarkets ("in California" vs "in Japan") NEVER cross-pair (`P0-12`)!
        q_stem = re.sub(
            r"\b(?:between\s+\d+\s+and\s+\d+|\d+\s*(?:to|[-–—])\s*\d+|(?:more|fewer|less)\s+than\s+\d+|at\s+(?:least|most)\s+\d+|\d+\s*(?:\+|or\s+more|or\s+fewer|or\s+less))\b",
            " BUCKET ",
            q_m.lower(),
        )
        # Short group labels ("4 to 6", "7 to 9") share the parent event's geographic/window scope
        q_stem_norm = " ".join(re.sub(r"[^a-z]+", " ", q_stem).split())
        end_ts = parse_iso_ts_r0(m.get("endDate") or ev.get("endDate"))
        tte_d = max(0.1, (end_ts - now_ts) / 86400.0) if end_ts > now_ts else 0.0
        if tte_d <= 0.0 or tte_d > 45.0:
            continue
        rows.append({
            "m": m, "market_id": str(m.get("id") or ""), "condition_id": str(m.get("conditionId") or ""),
            "question": q_m, "q_stem": q_stem_norm, "mag": round(float(mag), 2),
            "lo": 0 if lo_i is None else int(lo_i),
            "hi": None if hi_i is None else int(hi_i),
            "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
            "end_ts": end_ts, "tte_days": tte_d,
        })
    if len(rows) < 2:
        return None

    fkey = f"R0_QUAKE:{eid}"
    best: Optional[Dict[str, Any]] = None
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if abs(a["mag"] - b["mag"]) > 1e-4 or abs(a["end_ts"] - b["end_ts"]) > 1.0 or a["q_stem"] != b["q_stem"]:
                continue
            # Case A: Both open-ended upper tails `>= K`
            if a["hi"] is None and b["hi"] is None and a["lo"] != b["lo"]:
                lo_r, hi_r = (a, b) if a["lo"] < b["lo"] else (b, a)
                legs = [
                    {
                        "market_id": lo_r["market_id"], "condition_id": lo_r["condition_id"], "event_id": eid,
                        "question": lo_r["question"], "side": "YES", "token_id": lo_r["yt"], "book": lo_r["yb"],
                        "fees_enabled": lo_r["m"].get("feesEnabled"), "fee_type": lo_r["m"].get("feeType"), "fee_schedule": lo_r["m"].get("feeSchedule") or lo_r["m"].get("fee_schedule"),
                        "category": "culture", "neg_risk": bool(lo_r["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(lo_r["m"]),
                        "end_ts": lo_r["end_ts"], "tte_days": lo_r["tte_days"],
                    },
                    {
                        "market_id": hi_r["market_id"], "condition_id": hi_r["condition_id"], "event_id": eid,
                        "question": hi_r["question"], "side": "NO", "token_id": hi_r["nt"], "book": hi_r["nb"],
                        "fees_enabled": hi_r["m"].get("feesEnabled"), "fee_type": hi_r["m"].get("feeType"), "fee_schedule": hi_r["m"].get("feeSchedule") or hi_r["m"].get("fee_schedule"),
                        "category": "culture", "neg_risk": bool(hi_r["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(hi_r["m"]),
                        "end_ts": hi_r["end_ts"], "tte_days": hi_r["tte_days"],
                    },
                ]
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_10_EARTHQUAKE_COUNT_THRESHOLD_LADDER_BOX",
                    sub_engine="QUAKE_UPPER_TAIL_DOMINANCE_BOX",
                    cluster_id=fkey, factor_key=fkey, event_id=eid, legs_spec=legs,
                    nav_usd=nav_usd, factor_headroom_usd=factor_headroom_usd,
                )
                if _r0_better(cand, best):
                    best = cand
            # Case B: Disjoint integer intervals (`a_hi < b_lo` or `b_hi < a_lo`) -> `NO_a + NO_b >= $1.00`
            a_hi_eff = 10**9 if a["hi"] is None else a["hi"]
            b_hi_eff = 10**9 if b["hi"] is None else b["hi"]
            if a_hi_eff < b["lo"] or b_hi_eff < a["lo"]:
                legs_d = [
                    {
                        "market_id": a["market_id"], "condition_id": a["condition_id"], "event_id": eid,
                        "question": a["question"], "side": "NO", "token_id": a["nt"], "book": a["nb"],
                        "fees_enabled": a["m"].get("feesEnabled"), "fee_type": a["m"].get("feeType"), "fee_schedule": a["m"].get("feeSchedule") or a["m"].get("fee_schedule"),
                        "category": "culture", "neg_risk": bool(a["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(a["m"]),
                        "end_ts": a["end_ts"], "tte_days": a["tte_days"],
                    },
                    {
                        "market_id": b["market_id"], "condition_id": b["condition_id"], "event_id": eid,
                        "question": b["question"], "side": "NO", "token_id": b["nt"], "book": b["nb"],
                        "fees_enabled": b["m"].get("feesEnabled"), "fee_type": b["m"].get("feeType"), "fee_schedule": b["m"].get("feeSchedule") or b["m"].get("fee_schedule"),
                        "category": "culture", "neg_risk": bool(b["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(b["m"]),
                        "end_ts": b["end_ts"], "tte_days": b["tte_days"],
                    },
                ]
                cand_d = evaluate_r0_multi_leg_box(
                    track_id="R0_10_EARTHQUAKE_COUNT_THRESHOLD_LADDER_BOX",
                    sub_engine="QUAKE_DISJOINT_NO_PAIR_BOX",
                    cluster_id=fkey, factor_key=fkey, event_id=eid, legs_spec=legs_d,
                    nav_usd=nav_usd, factor_headroom_usd=factor_headroom_usd,
                )
                if _r0_better(cand_d, best):
                    best = cand_d
    return best


def evaluate_r0_11_ornn_strike_monotonicity(
    ornn_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_ornn_q_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
) -> List[Dict[str, Any]]:
    """`R0_11_ORNN_COMPUTE_STRIKE_MONOTONICITY_BOX`: `0%`-fee Ornn `(gpu, year, month)` strike ladder `K_1 < K_2`."""
    if not callable(parse_ornn_q_fn):
        return []
    by_slate: Dict[Tuple[str, int, int], List[Dict[str, Any]]] = {}
    for ev in ornn_events:
        eid = str(ev.get("id") or "")
        etitle = str(ev.get("title") or "")
        ev_end = parse_iso_ts_r0(ev.get("endDate"))
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                continue
            q_ornn = str(m.get("question") or "")
            ql_ornn = f" {q_ornn.lower()} "
            if "average" not in f"{etitle} {q_ornn}".lower() or " not " in ql_ornn or "n't " in ql_ornn:
                continue
            pq = parse_ornn_q_fn(q_ornn, etitle)
            if pq is None:
                continue
            gpu, yr, mon, strike, direc = pq
            if str(direc).upper() != "UP":
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts_r0(m.get("endDate")) or ev_end
            tte_d = max(0.1, (end_ts - now_ts) / 86400.0) if end_ts > now_ts else 0.0
            if tte_d <= 0.0 or tte_d > 40.0:
                continue
            is_avg = "average" in f"{etitle} {m.get('question') or ''}".lower()
            by_slate.setdefault((gpu, int(yr), int(mon), is_avg), []).append({
                "m": m, "market_id": str(m.get("id") or ""), "condition_id": str(m.get("conditionId") or ""),
                "event_id": eid, "question": str(m.get("question") or ""),
                "strike": float(strike), "end_ts": end_ts, "tte_days": tte_d,
                "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
            })

    results: List[Dict[str, Any]] = []
    for (gpu, yr, mon, _is_avg), rungs in by_slate.items():
        if len(rungs) < 2:
            continue
        rungs.sort(key=lambda x: x["strike"])
        fkey = f"R0_ORNN_DOM:{gpu}:{yr:04d}-{mon:02d}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        best: Optional[Dict[str, Any]] = None
        for i in range(len(rungs)):
            for j in range(i + 1, len(rungs)):
                r1, r2 = rungs[i], rungs[j]
                if r2["strike"] <= r1["strike"] + 1e-4 or abs(r2["end_ts"] - r1["end_ts"]) > 3600.0:
                    continue
                legs = [
                    {
                        "market_id": r1["market_id"], "condition_id": r1["condition_id"], "event_id": r1["event_id"],
                        "question": r1["question"], "side": "YES", "token_id": r1["yt"], "book": r1["yb"],
                        "fees_enabled": r1["m"].get("feesEnabled"), "fee_type": r1["m"].get("feeType"), "fee_schedule": r1["m"].get("feeSchedule") or r1["m"].get("fee_schedule"),
                        "category": "tech", "neg_risk": bool(r1["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(r1["m"]),
                        "end_ts": r1["end_ts"], "tte_days": r1["tte_days"],
                    },
                    {
                        "market_id": r2["market_id"], "condition_id": r2["condition_id"], "event_id": r2["event_id"],
                        "question": r2["question"], "side": "NO", "token_id": r2["nt"], "book": r2["nb"],
                        "fees_enabled": r2["m"].get("feesEnabled"), "fee_type": r2["m"].get("feeType"), "fee_schedule": r2["m"].get("feeSchedule") or r2["m"].get("fee_schedule"),
                        "category": "tech", "neg_risk": bool(r2["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(r2["m"]),
                        "end_ts": r2["end_ts"], "tte_days": r2["tte_days"],
                    },
                ]
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_11_ORNN_COMPUTE_STRIKE_MONOTONICITY_BOX",
                    sub_engine="ORNN_AVERAGE_STRIKE_DOMINANCE_BOX",
                    cluster_id=fkey, factor_key=fkey, event_id=r1["event_id"], legs_spec=legs,
                    nav_usd=nav_usd, factor_headroom_usd=hr,
                    extra_fields={"gpu_code": gpu, "strike": r1["strike"], "strike_hi": r2["strike"]},
                )
                if _r0_better(cand, best):
                    best = cand
        if best is not None:
            results.append(best)
    return results


_MACRO_CMP_THR_RE = re.compile(
    r"(?:\b(above|over|greater\s+than|higher\s+than|more\s+than|at\s+least|below|under|less\s+than|lower\s+than|fewer\s+than|at\s+most)\s*(-?\d+(?:\.\d+)?)\s*(%|k|bps)?\b"
    r"|(?<![a-z0-9])(-?\d+(?:\.\d+)?)\s*(%|k|bps)?\s+\b(or\s+higher|or\s+more|or\s+above|or\s+lower|or\s+less|or\s+below)\b)",
    re.I,
)


def parse_r0_macro_threshold_and_stem(question: str) -> Optional[Tuple[str, float, str]]:
    """
    Self-contained `R0_12` macro parser (`P0-05` hardened):
      - Rejects negations (`not`, `n't`) and range/point buckets (`between`, `exactly`, `X to Y`).
      - Parses signed `-?` thresholds (`-50k` -> `-50000.0`) and masks ONLY the exact matched threshold
        clause so `2-year` vs `10-year`, `U-3` vs `U-6`, and `Q1` vs `Q2` remain intact in `stem`!
    """
    q = str(question or "").strip()
    ql = f" {q.lower()} "
    if any(neg in ql for neg in (" not ", "n't ", "never ")):
        return None
    q_clean = re.sub(
        r"\b(month|year|quarter)[\s-]+over[\s-]+(month|year|quarter)\b",
        lambda m: f"{m.group(1)}_yoy_{m.group(2)}",
        q.lower().replace(",", ""),
    )
    if re.search(r"\b(?:between|exactly)\b", q_clean):
        return None
    if re.search(r"(?<![a-z0-9])-?\d+(?:\.\d+)?%?\s*(?:to|–|—)\s*-?\d+(?:\.\d+)?%?", q_clean):
        return None
    matches = list(_MACRO_CMP_THR_RE.finditer(q_clean))
    if len(matches) != 1:
        return None
    m = matches[0]
    cmp_w = (m.group(1) or m.group(6) or "").lower()
    num_s = m.group(2) or m.group(4) or ""
    unit_s = (m.group(3) or m.group(5) or "").lower()
    val = float(num_s)
    if unit_s == "k":
        val *= 1_000.0
    direc = "less" if any(w in cmp_w for w in ("below", "under", "less", "lower", "fewer", "at most")) else "greater"
    stem = q_clean[: m.start()] + f" CMP_THR_{unit_s} " + q_clean[m.end() :]
    stem = " ".join(re.sub(r"[^a-z0-9_]+", " ", stem).split())
    if len(stem) < 10:
        return None
    return stem, val, direc


def evaluate_r0_12_macro_threshold_event(
    ev: Mapping[str, Any],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_macro_fn: Any = None,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    extract_tokens_fn: Any = None,
) -> Optional[Dict[str, Any]]:
    """`R0_12_MACRO_RATE_THRESHOLD_DOMINANCE_BOX`: Same-event CPI/U3/GDP/Yield threshold ladder dominance."""
    eid = str(ev.get("id") or "")
    if not eid:
        return None
    rows: List[Dict[str, Any]] = []
    for m in (ev.get("markets") or []):
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        q = str(m.get("question") or "")
        pm = parse_r0_macro_threshold_and_stem(q)
        if pm is None:
            continue
        stem, thr, direc = pm
        end_ts = parse_iso_ts_r0(m.get("endDate") or ev.get("endDate"))
        tte_d = max(0.1, (end_ts - now_ts) / 86400.0) if end_ts > now_ts else 0.0
        if tte_d <= 0.0 or tte_d > 45.0:
            continue
        rows.append({
            "m": m, "market_id": str(m.get("id") or ""), "condition_id": str(m.get("conditionId") or ""),
            "question": q, "stem": stem, "thr": float(thr), "dir": direc,
            "end_ts": end_ts, "tte_days": tte_d, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
        })
    if len(rows) < 2:
        return None

    fkey = f"R0_MACRO:{eid}"
    best: Optional[Dict[str, Any]] = None
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if a["stem"] != b["stem"] or abs(a["end_ts"] - b["end_ts"]) > 1.0:
                continue
            if a["dir"] == "greater" and b["dir"] == "greater" and abs(a["thr"] - b["thr"]) > 1e-6:
                lo_r, hi_r = (a, b) if a["thr"] < b["thr"] else (b, a)
                s1, t1, bk1 = "YES", lo_r["yt"], lo_r["yb"]
                s2, t2, bk2 = "NO", hi_r["nt"], hi_r["nb"]
            elif a["dir"] == "less" and b["dir"] == "less" and abs(a["thr"] - b["thr"]) > 1e-6:
                lo_r, hi_r = (a, b) if a["thr"] < b["thr"] else (b, a)
                s1, t1, bk1 = "NO", lo_r["nt"], lo_r["nb"]
                s2, t2, bk2 = "YES", hi_r["yt"], hi_r["yb"]
            else:
                continue
            legs = [
                {
                    "market_id": lo_r["market_id"], "condition_id": lo_r["condition_id"], "event_id": eid,
                    "question": lo_r["question"], "side": s1, "token_id": t1, "book": bk1,
                    "fees_enabled": lo_r["m"].get("feesEnabled"), "fee_type": lo_r["m"].get("feeType"), "fee_schedule": lo_r["m"].get("feeSchedule") or lo_r["m"].get("fee_schedule"),
                    "category": "economics", "neg_risk": bool(lo_r["m"].get("negRisk", False)),
                    "order_version": infer_r0_order_version(lo_r["m"]),
                    "end_ts": lo_r["end_ts"], "tte_days": lo_r["tte_days"],
                },
                {
                    "market_id": hi_r["market_id"], "condition_id": hi_r["condition_id"], "event_id": eid,
                    "question": hi_r["question"], "side": s2, "token_id": t2, "book": bk2,
                    "fees_enabled": hi_r["m"].get("feesEnabled"), "fee_type": hi_r["m"].get("feeType"), "fee_schedule": hi_r["m"].get("feeSchedule") or hi_r["m"].get("fee_schedule"),
                    "category": "economics", "neg_risk": bool(hi_r["m"].get("negRisk", False)),
                    "order_version": infer_r0_order_version(hi_r["m"]),
                    "end_ts": hi_r["end_ts"], "tte_days": hi_r["tte_days"],
                },
            ]
            cand = evaluate_r0_multi_leg_box(
                track_id="R0_12_MACRO_RATE_THRESHOLD_DOMINANCE_BOX",
                sub_engine="MACRO_THRESHOLD_DOMINANCE_BOX",
                cluster_id=fkey, factor_key=fkey, event_id=eid, legs_spec=legs,
                nav_usd=nav_usd, factor_headroom_usd=factor_headroom_usd,
            )
            if _r0_better(cand, best):
                best = cand
    return best


# ---------------------------------------------------------------------------
# Family III Evaluators (`R0_13` .. `R0_18`) — Closed NegRisk & Mutual Exclusion
# ---------------------------------------------------------------------------

_NEGRISK_ALL_NO_RISK_WORDS = (
    "nominate", "appoint", "announce", "acquire", "launch", "release",
    "fire", "resign", "pardon", "indict", "strike", "invade", "visit",
    "say ", "tweet", " by ",
)


def _verify_negrisk_all_yes_exhaustive(
    title_l: str,
    clean_legs: Sequence[Mapping[str, Any]],
    *,
    is_soccer_3w: bool,
    is_fed: bool,
) -> bool:
    """
    Verifies mathematical `sum(YES_i) == 1` exhaustiveness (`P0-06`), blocking any NegRisk event
    that possesses an `"All-NO"` state (e.g. `"Who will X nominate in Dec?"` when nobody is nominated,
    or a partial Fed slice missing hike/50bp tails).
    """
    qs = [str(cl.get("question") or "").lower() for cl in clean_legs]
    if is_soccer_3w:
        n_draw = sum(1 for q in qs if "draw" in q or "tie" in q)
        n_win = sum(1 for q in qs if "win" in q and "draw" not in q and "tie" not in q)
        return len(clean_legs) == 3 and n_draw == 1 and n_win == 2
    if is_fed:
        has_hold = any("no change" in q or "unchanged" in q for q in qs)
        has_cut_tail = any(("50" in q and ("+" in q or "or more" in q)) or ("cut" in q and "any" in q) or ("decrease" in q and ("50" in q or "+" in q or "or more" in q)) for q in qs)
        has_hike_tail = any("hike" in q or "increase" in q or "no change or hike" in q for q in qs)
        return has_hold and has_cut_tail and has_hike_tail
    if any(w in f" {title_l} " for w in _NEGRISK_ALL_NO_RISK_WORDS):
        return False
    # Require explicit closed election/winner contest ("who wins" / "winner" / "election") with all legs "win"
    if any(w in title_l for w in ("win", "winner", "election", "vote", "champion")):
        return all("win" in q for q in qs)
    return False


def evaluate_r0_negrisk_partition_event(
    ev: Mapping[str, Any],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
    return_top_k: bool = False,
) -> Dict[str, Any]:
    """
    Evaluates Family III NegRisk partition & 2-leg mutual-exclusion R0 models on `ev` (`P0-06` hardened):
      - Strictly requires `m.get("negRisk") is True` on every leg & homogeneous `negRiskMarketID`.
      - Enforces `_unfiltered_market_count == len(clean_legs)` and `_verify_negrisk_all_yes_exhaustive`
        before permitting any `ALL_YES` complete-set box (`R0_13`, `R0_15`, `R0_18`).
    """
    out: Dict[str, Dict[str, Any]] = {}
    if not bool(ev.get("negRisk")):
        return out
    eid = str(ev.get("id") or "")
    title = str(ev.get("title") or "")
    tl = title.lower()
    if not eid or "kmia" in tl or "hko.gov.hk" in tl or "hong kong" in tl:
        return out
    if "miami" in tl and any(w in tl for w in ("temp", "°", "degree", "fahrenheit", "celsius", "weather", "high", "low")):
        return out

    raw_mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
    if len(raw_mkts) < 2:
        return out
    unfiltered_cnt = int(ev.get("_unfiltered_market_count") or len(raw_mkts))

    is_augmented = bool(ev.get("negRiskAugmented"))
    is_wx = any(w in tl for w in ("temperature", "highest temp"))
    is_cnt = any(w in tl for w in ("how many", "tweets", "posts", "mentions"))
    is_fed = any(w in tl for w in ("fed decision", "fed interest", "fomc", "rate cut", "ecb ", "bank of japan"))
    is_soccer_3w = (
        len(raw_mkts) == 3
        and unfiltered_cnt == 3
        and not is_augmented
        and any("draw" in str(m.get("question") or "").lower() or "tie" in str(m.get("question") or "").lower() for m in raw_mkts)
        and not _SUBPERIOD_BAD_RE.search(tl)
    )

    cat = (
        "weather" if is_wx else (
            "mentions" if is_cnt else (
                "economics" if is_fed else ("sports" if is_soccer_3w else "politics")
            )
        )
    )

    ev_nrm_id = str(ev.get("negRiskMarketID") or ev.get("neg_risk_market_id") or "").strip().lower()
    clean_legs: List[Dict[str, Any]] = []
    all_present = (unfiltered_cnt == len(raw_mkts))
    min_gs_ts = 0.0
    for m in raw_mkts:
        # P0-06: Strictly require explicit `m.get("negRisk") is True`!
        if m.get("negRisk") is not True:
            all_present = False
            continue
        m_nrm_id = str(m.get("negRiskMarketID") or ev_nrm_id).strip().lower()
        if ev_nrm_id and m_nrm_id != ev_nrm_id:
            all_present = False
            continue
        if not is_clean_r0_market(m, block_weather_kmia=True, reject_placeholders=True):
            all_present = False
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            all_present = False
            continue
        end_ts = parse_iso_ts_r0(m.get("endDate") or ev.get("endDate"))
        tte_d = max(0.05, (end_ts - now_ts) / 86400.0) if end_ts > now_ts else 0.0
        if tte_d <= 0.0 or tte_d > 45.0:
            all_present = False
            continue
        gs = parse_iso_ts_r0(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
        if gs > 0.0:
            min_gs_ts = gs if min_gs_ts <= 0.0 else min(min_gs_ts, gs)
        has_exp_v24, v24_val = _extract_leg_vol24_info(m)
        clean_legs.append({
            "m": m, "market_id": str(m.get("id") or ""), "condition_id": str(m.get("conditionId") or ""),
            "nrm_id": m_nrm_id,
            "question": str(m.get("question") or ""), "end_ts": end_ts, "tte_days": tte_d,
            "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
            "order_version": infer_r0_order_version(m),
            "_has_explicit_vol24": has_exp_v24,
            "volume24hr": v24_val,
            "exp_low_vol": bool(has_exp_v24 and v24_val < 100.0 - 1e-9),
        })

    if len(clean_legs) < 2:
        return out
    distinct_nrm = {cl["nrm_id"] for cl in clean_legs if cl["nrm_id"]}
    if len(distinct_nrm) > 1:
        return out
    if any(cl["nrm_id"] for cl in clean_legs) and not all(cl["nrm_id"] for cl in clean_legs):
        return out
    if is_soccer_3w:
        # Enforce strict pregame buffer (>= 180s before kickoff) on 3-way soccer!
        gs_check = min_gs_ts or clean_legs[0]["end_ts"]
        if gs_check <= 0.0 or (gs_check - now_ts) < 180.0:
            return out

    def _hr(fk: str) -> Optional[float]:
        return headroom_fn(fk) if callable(headroom_fn) else None

    def _leg_dict(cl: Mapping[str, Any], side: str) -> Dict[str, Any]:
        isy = side == "YES"
        return _attach_market_vol24({
            "market_id": cl["market_id"], "condition_id": cl["condition_id"], "event_id": eid,
            "question": cl["question"], "side": side,
            "token_id": cl["yt"] if isy else cl["nt"],
            "book": cl["yb"] if isy else cl["nb"],
            "fees_enabled": cl["m"].get("feesEnabled"), "fee_type": cl["m"].get("feeType"), "fee_schedule": cl["m"].get("feeSchedule") or cl["m"].get("fee_schedule"),
            "category": cat, "neg_risk": True, "order_version": cl["order_version"],
            "end_ts": cl["end_ts"], "tte_days": cl["tte_days"],
        }, cl["m"])

    # 1. Exhaustive ALL_YES Complete Set (`negRiskAugmented == False`, `all_present == True`, `_verify_negrisk_all_yes_exhaustive`, `sum_yes_mids >= 0.90`, `2 <= N <= 6`)
    sum_yes_mids = sum(float(cl["yb"].midpoint) for cl in clean_legs)
    if (
        (not is_augmented)
        and all_present
        and 2 <= len(clean_legs) <= 6
        and len(clean_legs) == len(raw_mkts)
        and sum_yes_mids >= 0.90
        and _verify_negrisk_all_yes_exhaustive(tl, clean_legs, is_soccer_3w=is_soccer_3w, is_fed=is_fed)
    ):
        yes_specs = [_leg_dict(cl, "YES") for cl in clean_legs]
        if is_soccer_3w:
            fk_s = f"R0_SOC1X2:{eid}"
            c_soc = evaluate_r0_multi_leg_box(
                track_id="R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY",
                sub_engine="SOCCER_1X2_ALL_YES_PARITY",
                cluster_id=fk_s, factor_key=fk_s, event_id=eid, legs_spec=yes_specs,
                nav_usd=nav_usd, factor_headroom_usd=_hr(fk_s), allow_maker_anchor=False,
                game_start_ts=min_gs_ts or clean_legs[0]["end_ts"],
            )
            if c_soc:
                out["R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY"] = [c_soc] if return_top_k else c_soc
        elif is_fed:
            fk_f = f"R0_FED:{eid}"
            c_fed = evaluate_r0_multi_leg_box(
                track_id="R0_15_FED_DECISION_PARTITION_COMPLETE_BOX",
                sub_engine="FED_PARTITION_ALL_YES_BOX",
                cluster_id=fk_f, factor_key=fk_f, event_id=eid, legs_spec=yes_specs,
                nav_usd=nav_usd, factor_headroom_usd=_hr(fk_f), allow_maker_anchor=(len(yes_specs) == 2),
            )
            if c_fed:
                out["R0_15_FED_DECISION_PARTITION_COMPLETE_BOX"] = [c_fed] if return_top_k else c_fed
        else:
            fk_13 = f"R0_NR_YES:{eid}"
            c_13 = evaluate_r0_multi_leg_box(
                track_id="R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET",
                sub_engine="NEGRISK_EXHAUSTIVE_ALL_YES_BOX",
                cluster_id=fk_13, factor_key=fk_13, event_id=eid, legs_spec=yes_specs,
                nav_usd=nav_usd, factor_headroom_usd=_hr(fk_13), allow_maker_anchor=(len(yes_specs) == 2),
            )
            if c_13:
                out["R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET"] = [c_13] if return_top_k else c_13

    # 2. 2-Leg `NO_i + NO_j` Mutual-Exclusion Box (`NO_i + NO_j >= $1.00` in ALL states!)
    by_no_ask = sorted(
        clean_legs,
        key=lambda x: (1 if x.get("exp_low_vol") else 0, float(x["nb"].best_ask), -_sf(x.get("volume24hr"), 0.0)),
    )[:8]
    if len(by_no_ask) >= 2:
        if is_wx:
            tid_no, fk_no, sub_no = "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX", f"R0_WXNO:{eid}", "WEATHER_2LEG_NO_BOX"
        elif is_cnt:
            tid_no, fk_no, sub_no = "R0_17_COUNT_PARTITION_DISJOINT_NO_PAIR_BOX", f"R0_CNTNO:{eid}", "COUNT_2LEG_NO_BOX"
        elif is_fed and "R0_15_FED_DECISION_PARTITION_COMPLETE_BOX" not in out:
            tid_no, fk_no, sub_no = "R0_15_FED_DECISION_PARTITION_COMPLETE_BOX", f"R0_FED:{eid}", "FED_2LEG_NO_BOX"
        elif is_soccer_3w and "R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY" not in out:
            tid_no, fk_no, sub_no = "R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY", f"R0_SOC1X2:{eid}", "SOCCER_1X2_2LEG_NO_BOX"
        else:
            tid_no, fk_no, sub_no = "R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX", f"R0_NR2NO:{eid}", "NEGRISK_2LEG_NO_BOX"

        cands_no: List[Dict[str, Any]] = []
        raw_hr_no = _hr(fk_no)
        eff_hr_no: Optional[float] = (
            min(float(nav_usd) * 0.15, max(0.0, float(raw_hr_no)))
            if (is_wx and raw_hr_no is not None)
            else (float(nav_usd) * 0.15 if is_wx else raw_hr_no)
        )
        for i_n in range(len(by_no_ask)):
            for j_n in range(i_n + 1, len(by_no_ask)):
                a, b = by_no_ask[i_n], by_no_ask[j_n]
                if a["nrm_id"] and b["nrm_id"] and a["nrm_id"] != b["nrm_id"]:
                    continue
                c_no = evaluate_r0_multi_leg_box(
                    track_id=tid_no,
                    sub_engine=sub_no,
                    cluster_id=fk_no,
                    factor_key=fk_no,
                    event_id=eid,
                    legs_spec=[_leg_dict(a, "NO"), _leg_dict(b, "NO")],
                    nav_usd=nav_usd,
                    factor_headroom_usd=eff_hr_no,
                    game_start_ts=(min_gs_ts or clean_legs[0]["end_ts"]) if is_soccer_3w else 0.0,
                )
                if c_no is not None:
                    cands_no.append(c_no)
        top_no = select_top_k_r0_rungs(cands_no, max_k=3)
        if top_no:
            out[tid_no] = top_no if return_top_k else top_no[0]

    return out


# ---------------------------------------------------------------------------
# Family IV Evaluators (`R0_19` .. `R0_26`) — Sports, Soccer, Esports & Combat
# ---------------------------------------------------------------------------

_SPREAD_Q_RE = re.compile(r"spread:\s*(.+?)\s*\(([+-]?\d+(?:\.\d+)?)\)", re.I)
_TOTAL_Q_RE = re.compile(r"\b(?:o/u|over/under|total(?:\s+points|\s+goals|\s+maps|\s+rounds)?)\s*([0-9]+(?:\.[0-9]+)?)", re.I)


def _expand_team_norm_tokens(names: Sequence[str]) -> List[str]:
    """Builds deduplicated normalized full + club-stripped team names for team-total filtering."""
    out_n: List[str] = []
    for raw in names:
        nt = _norm_team(raw)
        if not nt:
            continue
        if nt not in out_n:
            out_n.append(nt)
        stripped = " ".join(_CLUB_SUFFIX_STRIP_RE.sub("", nt).split())
        if len(stripped) >= 4 and stripped not in out_n:
            out_n.append(stripped)
    return out_n


_MATCH_TOTAL_SUFFIX_NO_PTS_RE = re.compile(
    r"^(?:total(?:\s+(?:goals|runs))?\s+)?(?:o/u|over/under)\s*[0-9]+(?:\.[0-9]+)?$",
    re.I,
)
_MATCH_TOTAL_SUFFIX_WITH_PTS_RE = re.compile(
    r"^(?:total(?:\s+(?:points|goals|runs))?\s+)?(?:o/u|over/under)\s*[0-9]+(?:\.[0-9]+)?$",
    re.I,
)
_SOCCER_FRIENDLY_BAD_RE = re.compile(
    r"\b(?:friendly|friendlies|exhibition|club\s+friendly)\b",
    re.I,
)


def _has_healthy_three_way_soccer_ml(
    ml_home: Optional[Mapping[str, Any]],
    ml_draw: Optional[Mapping[str, Any]],
    ml_away: Optional[Mapping[str, Any]],
) -> bool:
    """
    Fail-closed 3-way regulation `1X2` check (`PCL-094` `B4`):
    Requires all 3 legs (`Home`, `Draw`, `Away`) present with active `Draw` bids and implied
    `Draw` probability `< 0.52` (preventing 2-way ET/PK knockout mis-pairing and postponed `Draw -> $1` traps).
    """
    if ml_home is None or ml_draw is None or ml_away is None:
        return False
    yb = ml_draw.get("yb")
    nb = ml_draw.get("nb")
    if yb is None or not getattr(yb, "bids", None):
        return False
    nb_asks = getattr(nb, "asks", None) if nb is not None else None
    imp_from_no = (1.0 - float(nb.best_ask)) if nb_asks else 1.0
    draw_px = max(float(yb.best_bid or 0.0), float(yb.midpoint or 0.0), imp_from_no)
    return draw_px < 0.52


def _classify_soccer_abandon_award_rule(m: Mapping[str, Any]) -> Optional[str]:
    """Classifies Gamma soccer mid-match abandonment + awarded-forfeit resolution template (`PCL-094` `B1`)."""
    slim_tag = str(m.get("_abandon_award_rule") or "").strip().upper()
    if slim_tag in ("DIFFERS_50_50", "AWARDED_STANDS"):
        return slim_tag
    dl = " ".join(str(m.get("description") or "").lower().split())
    if not dl:
        return None
    if "result awarded that differs from the score as played" in dl:
        return "DIFFERS_50_50"
    if "based on the awarded result, regardless of the score as played" in dl:
        return "AWARDED_STANDS"
    return None


def _soccer_abandon_award_rules_compatible(m_a: Mapping[str, Any], m_b: Mapping[str, Any]) -> bool:
    ra = _classify_soccer_abandon_award_rule(m_a)
    rb = _classify_soccer_abandon_award_rule(m_b)
    if ra is None or rb is None:
        return False
    return ra == rb


_CANONICAL_ESPORTS_TICKER_ALIASES: Dict[str, Tuple[str, ...]] = {
    "fnc": ("fnatic",),
    "navi": ("natus vincere",),
    "nip": ("ninjas in pyjamas",),
    "vp": ("virtus pro",),
    "c9": ("cloud9", "cloud 9"),
    "100t": ("100 thieves",),
    "blg": ("bilibili",),
    "wbg": ("weibo",),
    "geng": ("gen g",),
    "dk": ("dplus kia", "damwon"),
    "mouz": ("mousesports",),
    "koi": ("movistar koi",),
    "kc": ("karmine corp",),
    "bds": ("team bds",),
}


def _esports_abbrev_matches_team(abbr: str, full_team: str) -> bool:
    """Matches abbreviated LoL/Dota2/CS2/Valorant handicap tags (`'G2'` -> `'G2 Esports'`, `'NAVI'` -> `'Natus Vincere'`, `'FNC'` -> `'Fnatic'`)."""
    if _team_eq(abbr, full_team):
        return True
    ab_clean = re.sub(r"[^A-Za-z0-9]", "", str(abbr or "")).strip()
    ft_raw = str(full_team or "").strip()
    if len(ab_clean) < 2 or not ft_raw:
        return False
    ab_low = ab_clean.lower()
    words = [w for w in re.split(r"[^A-Za-z0-9]+", ft_raw) if w]
    sig_words = [w for w in words if w.lower() not in ("team", "esports", "esport", "gaming", "club", "clan")]
    # Exact match after stripping org suffix (`"G2"` == `"G2 Esports"`, `"FaZe"` == `"FaZe Clan"`, `"T1"` == `"T1 Esports"`)
    if len(sig_words) == 1 and sig_words[0].lower() == ab_low:
        return True
    ft_norm = " ".join(w.lower() for w in (sig_words or words))
    for alias_target in _CANONICAL_ESPORTS_TICKER_ALIASES.get(ab_low, ()):
        if alias_target in ft_norm:
            return True
    if len(ab_low) >= 3 and any(w.lower().startswith(ab_low) for w in (sig_words or words)):
        return True
    # Two-letter syllable blend (`"Natus Vincere"` -> `"navi"`)
    if len(sig_words) == 2 and len(ab_low) == 4 and (sig_words[0][:2] + sig_words[1][:2]).lower() == ab_low:
        return True
    # Acronym from CamelCase capitals (`GamerLegion` -> `GL`) or multi-word initials (`Team Liquid` -> `TL`, `Ninjas in Pyjamas` -> `NIP`)
    caps = "".join(ch for w in (sig_words or words) for ch in w if ch.isupper())
    if len(caps) >= 2 and caps.lower() == ab_low:
        return True
    inits = "".join(w[0] for w in words if w)
    sig_inits = "".join(w[0] for w in sig_words if w)
    no_prep_inits = "".join(w[0] for w in sig_words if w and w.lower() not in ("in", "of", "the", "and"))
    if (
        (len(inits) >= 2 and inits.lower() == ab_low)
        or (len(sig_inits) >= 2 and sig_inits.lower() == ab_low)
        or (len(no_prep_inits) >= 2 and no_prep_inits.lower() == ab_low)
    ):
        return True
    # PCL-171: Ordered consonant/alnum subsequence match (`MZP`->`Metizport`, `BMB`->`BASEMENT BOYS`,
    # `MGC`->`magic`, `KSM`->`KUUSAMO.gg`, `PckCp`->`PuckChamp`, `LVLUP`->`Level UP`, `4P`->`4Pirates`).
    # Requires matching first character and `len(ab_low) >= 2` (or `>= 3` when purely alphabetic) to stay fail-closed.
    ft_alnum = re.sub(r"[^a-z0-9]", "", ft_norm)
    if ft_alnum and ab_low[0] == ft_alnum[0] and (
        len(ab_low) >= 3 or (len(ab_low) == 2 and any(ch.isdigit() for ch in ab_low))
    ):
        if len(ab_low) < len(ft_alnum):
            it = iter(ft_alnum)
            if all(ch in it for ch in ab_low):
                return True
    return False


def _is_full_game_match_total_question(
    question: str,
    team_norms: Sequence[str],
    *,
    allow_total_points_prefix: bool = False,
) -> bool:
    """
    Validates full-game match totals across bare (`'O/U 220.5'`) and matchup-prefixed
    (`'Hornets vs. Raptors: O/U 208.5'`, `'Venezia FC vs. US Sassuolo Calcio: O/U 1.5'`)
    Gamma questions via a strict structural whitelist, unconditionally blocking team totals,
    unlisted player props (`Steals`/`Blocks`/`PRA`), subperiods, and overtime totals (`P0-07`/`P0-08`).
    """
    q = str(question or "").strip()
    if not q or _SUBPERIOD_BAD_RE.search(q) or _SPORTS_PROP_BAD_RE.search(q):
        return False
    check_text = q
    if ":" in q:
        prefix, suffix = q.split(":", 1)
        pfx_l = prefix.strip().lower()
        suf_s = suffix.strip()
        if not suf_s or ":" in suf_s or _SUBPERIOD_BAD_RE.search(pfx_l) or _SPORTS_PROP_BAD_RE.search(pfx_l):
            return False
        allowed_pfx = {"totals", "total", "total goals", "total runs", "over/under"}
        if allow_total_points_prefix:
            allowed_pfx.add("total points")
        if pfx_l in allowed_pfx:
            check_text = suf_s
        elif re.search(r"\bvs\.?\b", prefix, re.I):
            check_text = suf_s
        else:
            return False
    ctl = check_text.lower()
    ct_norm = f" {_norm_team(check_text)} "
    for tn in team_norms:
        if tn and f" {tn} " in ct_norm:
            return False
    pat = _MATCH_TOTAL_SUFFIX_WITH_PTS_RE if allow_total_points_prefix else _MATCH_TOTAL_SUFFIX_NO_PTS_RE
    if not pat.match(ctl):
        return False
    return True


def evaluate_r0_us_sports_and_alt_trees(
    game_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Evaluates pregame (`>= 180s` before kickoff, `.5`-hook ONLY, full-game ONLY) Sports Dominance Boxes:
      - `R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR`: 2-way `YES(A ML) + NO(A -L.5)` (`L >= 0.5`)
      - `R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX`: Same-team `NO(A L_1) + YES(A L_2)` (`L_1 < L_2`, `.5` hooks)
      - `R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX`: `YES(Over T_1) + NO(Over T_2)` (`T_1 < T_2`, `.5` hooks)
    """
    out: Dict[str, List[Dict[str, Any]]] = {
        "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR": [],
        "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX": [],
        "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX": [],
    }
    seen_eids: Set[str] = set()

    def _hr(fk: str) -> Optional[float]:
        return headroom_fn(fk) if callable(headroom_fn) else None

    for ev in game_events:
        eid = str(ev.get("id") or "")
        if not eid or eid in seen_eids:
            continue
        seen_eids.add(eid)
        title = str(ev.get("title") or "")
        lg_hint = str(ev.get("league") or ev.get("league_hint") or "").strip().upper()
        # Exclude MLB / Baseball (5-inning rain-shortened ML vs 9-inning RunLine/Total void asymmetry!)
        if _SUBPERIOD_BAD_RE.search(title) or lg_hint == "MLB" or "baseball" in title.lower():
            continue
        mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping) and is_clean_r0_market(m)]
        if len(mkts) < 2:
            continue

        gs_ts = 0.0
        for m in mkts:
            gs = parse_iso_ts_r0(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            if gs > 0.0:
                gs_ts = gs if gs_ts <= 0.0 else min(gs_ts, gs)
        if gs_ts <= 0.0 or (gs_ts - now_ts) < 180.0:
            continue

        ml_row: Optional[Dict[str, Any]] = None
        spreads: List[Dict[str, Any]] = []
        totals: List[Dict[str, Any]] = []

        # Extract event team tokens from title/ML (stripping league tags like 'NBA: ') so colon-free props never enter `totals` (`P0-07`)
        _clean_title = re.sub(r"^[a-z0-9]{2,12}\s*:\s*", "", title, flags=re.I)
        ev_teams_norm = _expand_team_norm_tokens(
            re.split(r"\s+vs\.?\s+", _clean_title, maxsplit=1, flags=re.I) if " vs" in _clean_title.lower() else ()
        )

        for m in mkts:
            q = str(m.get("question") or "").strip()
            if not q or _SUBPERIOD_BAD_RE.search(q) or _SPORTS_PROP_BAD_RE.search(q):
                continue
            smt = str(m.get("sportsMarketType") or "").strip().lower()
            outs = [str(x).strip() for x in parse_json_list_fn(m.get("outcomes"))]
            yt, nt = extract_tokens_fn(m)
            if len(outs) != 2 or not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts_r0(m.get("endDate")) or (gs_ts + 4.0 * 3600.0)
            tte_d = max(0.05, (end_ts - now_ts) / 86400.0)
            ov = infer_r0_order_version(m)

            if smt == "moneyline" and "draw" not in q.lower() and "tie" not in q.lower() and outs[0].lower() not in ("yes", "no", "over", "under"):
                ml_row = {
                    "m": m, "market_id": str(m.get("id") or ""), "condition_id": str(m.get("conditionId") or ""),
                    "question": q, "outs": outs, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
                    "end_ts": end_ts, "tte_days": tte_d, "ov": ov,
                }
            elif smt == "spreads" or q.lower().startswith("spread:"):
                msp = _SPREAD_Q_RE.search(q)
                if not msp:
                    continue
                q_team = msp.group(1).strip()
                ln = _sf(msp.group(2), 0.0)
                if not _is_half_hook(ln) or not _team_eq(q_team, outs[0]) or _team_eq(outs[0], outs[1]):
                    continue
                spreads.append({
                    "m": m, "market_id": str(m.get("id") or ""), "condition_id": str(m.get("conditionId") or ""),
                    "question": q, "team": outs[0], "opp": outs[1], "line": ln,
                    "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
                    "end_ts": end_ts, "tte_days": tte_d, "ov": ov,
                })
            elif smt == "totals" or (not smt and ("o/u" in q.lower() or "over/under" in q.lower())):
                if outs[0].lower() != "over" or outs[1].lower() != "under":
                    continue
                if not _is_full_game_match_total_question(q, ev_teams_norm, allow_total_points_prefix=True):
                    continue
                mt = _TOTAL_Q_RE.search(q)
                if not mt:
                    continue
                ln_t = _sf(mt.group(1), 0.0)
                if ln_t < 0.5 or not _is_half_hook(ln_t):
                    continue
                totals.append({
                    "m": m, "market_id": str(m.get("id") or ""), "condition_id": str(m.get("conditionId") or ""),
                    "question": q, "line": ln_t,
                    "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
                    "end_ts": end_ts, "tte_days": tte_d, "ov": ov,
                })

        # Post-filter `totals` against `ml_row` team names too if `title` lacked `"vs"`
        if ml_row is not None and totals:
            ml_teams_norm = _expand_team_norm_tokens(ml_row["outs"][:2])
            totals = [
                tr for tr in totals
                if _is_full_game_match_total_question(tr["question"], ml_teams_norm, allow_total_points_prefix=True)
            ]

        # 1. R0_19: 2-Way Moneyline vs Favorite `.5`-Hook Spread (`line <= -0.5`)
        is_two_way_league = lg_hint in ("NBA", "NFL", "CFB", "NCAAB", "NHL")
        if ml_row is not None and spreads and is_two_way_league:
            fk_19 = f"R0_MLSPR:{eid}"
            cands_19: List[Dict[str, Any]] = []
            t0, t1 = ml_row["outs"][0], ml_row["outs"][1]
            for sp in spreads:
                if sp["line"] > -0.5 + 1e-6:
                    continue
                m0 = _team_eq(sp["team"], t0) and _team_eq(sp["opp"], t1)
                m1 = _team_eq(sp["team"], t1) and _team_eq(sp["opp"], t0)
                if m0 == m1:
                    continue
                ml_side = "YES" if m0 else "NO"
                ml_tok = ml_row["yt"] if m0 else ml_row["nt"]
                ml_bk = ml_row["yb"] if m0 else ml_row["nb"]
                # Team covers negative spread (-0.5, -1.5, -3.5...) => Team wins ML!
                legs_19 = [
                    _attach_market_vol24({
                        "market_id": ml_row["market_id"], "condition_id": ml_row["condition_id"], "event_id": eid,
                        "question": ml_row["question"], "side": ml_side, "token_id": ml_tok, "book": ml_bk,
                        "fees_enabled": ml_row["m"].get("feesEnabled"), "fee_type": ml_row["m"].get("feeType"), "fee_schedule": ml_row["m"].get("feeSchedule") or ml_row["m"].get("fee_schedule"),
                        "category": "sports", "neg_risk": bool(ml_row["m"].get("negRisk", False)),
                        "order_version": ml_row["ov"], "end_ts": ml_row["end_ts"], "tte_days": ml_row["tte_days"],
                    }, ml_row["m"]),
                    _attach_market_vol24({
                        "market_id": sp["market_id"], "condition_id": sp["condition_id"], "event_id": eid,
                        "question": sp["question"], "side": "NO", "token_id": sp["nt"], "book": sp["nb"],
                        "fees_enabled": sp["m"].get("feesEnabled"), "fee_type": sp["m"].get("feeType"), "fee_schedule": sp["m"].get("feeSchedule") or sp["m"].get("fee_schedule"),
                        "category": "sports", "neg_risk": bool(sp["m"].get("negRisk", False)),
                        "order_version": sp["ov"], "end_ts": sp["end_ts"], "tte_days": sp["tte_days"],
                    }, sp["m"]),
                ]
                c19 = evaluate_r0_multi_leg_box(
                    track_id="R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
                    sub_engine="ML_VS_FAV_SPREAD_CORRIDOR_BOX",
                    cluster_id=fk_19, factor_key=fk_19, event_id=eid, legs_spec=legs_19,
                    nav_usd=nav_usd, factor_headroom_usd=_hr(fk_19), game_start_ts=gs_ts,
                    extra_fields={"league": lg_hint},
                )
                if c19 is not None:
                    cands_19.append(c19)
            out["R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR"].extend(select_top_k_r0_rungs(cands_19, max_k=3))

        # 2. R0_20: Alt-Spread Corridor (`L_1 < L_2` on same team -> `NO(A, L_1) + YES(A, L_2)`)
        if len(spreads) >= 2:
            fk_20 = f"R0_ALTSPR:{eid}"
            cands_20: List[Dict[str, Any]] = []
            for i in range(len(spreads)):
                for j in range(len(spreads)):
                    if i == j:
                        continue
                    s_lo, s_hi = spreads[i], spreads[j]
                    # Normalize onto s_lo["team"]: if s_hi is framed on opponent (`opp` at `-L`), flip sign & side!
                    if _team_eq(s_lo["team"], s_hi["team"]) and _team_eq(s_lo["opp"], s_hi["opp"]):
                        ln_2 = s_hi["line"]
                        s2_side, s2_tok, s2_bk = "YES", s_hi["yt"], s_hi["yb"]
                    elif _team_eq(s_lo["team"], s_hi["opp"]) and _team_eq(s_lo["opp"], s_hi["team"]):
                        # `Opp covers L_opp` <=> `Team fails -L_opp`, so `NO(Opp, L_opp)` == `YES(Team, -L_opp)`!
                        ln_2 = -s_hi["line"]
                        s2_side, s2_tok, s2_bk = "NO", s_hi["nt"], s_hi["nb"]
                    else:
                        continue
                    if ln_2 <= s_lo["line"] + 0.01:
                        continue
                    legs_20 = [
                        _attach_market_vol24({
                            "market_id": s_lo["market_id"], "condition_id": s_lo["condition_id"], "event_id": eid,
                            "question": s_lo["question"], "side": "NO", "token_id": s_lo["nt"], "book": s_lo["nb"],
                            "fees_enabled": s_lo["m"].get("feesEnabled"), "fee_type": s_lo["m"].get("feeType"), "fee_schedule": s_lo["m"].get("feeSchedule") or s_lo["m"].get("fee_schedule"),
                            "category": "sports", "neg_risk": bool(s_lo["m"].get("negRisk", False)),
                            "order_version": s_lo["ov"], "end_ts": s_lo["end_ts"], "tte_days": s_lo["tte_days"],
                        }, s_lo["m"]),
                        _attach_market_vol24({
                            "market_id": s_hi["market_id"], "condition_id": s_hi["condition_id"], "event_id": eid,
                            "question": s_hi["question"], "side": s2_side, "token_id": s2_tok, "book": s2_bk,
                            "fees_enabled": s_hi["m"].get("feesEnabled"), "fee_type": s_hi["m"].get("feeType"), "fee_schedule": s_hi["m"].get("feeSchedule") or s_hi["m"].get("fee_schedule"),
                            "category": "sports", "neg_risk": bool(s_hi["m"].get("negRisk", False)),
                            "order_version": s_hi["ov"], "end_ts": s_hi["end_ts"], "tte_days": s_hi["tte_days"],
                        }, s_hi["m"]),
                    ]
                    c20 = evaluate_r0_multi_leg_box(
                        track_id="R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
                        sub_engine="ALT_SPREAD_CORRIDOR_DOMINANCE_BOX",
                        cluster_id=fk_20, factor_key=fk_20, event_id=eid, legs_spec=legs_20,
                        nav_usd=nav_usd, factor_headroom_usd=_hr(fk_20), game_start_ts=gs_ts,
                        extra_fields={"league": lg_hint or "SPORTS"},
                    )
                    if c20 is not None:
                        cands_20.append(c20)
            out["R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX"].extend(select_top_k_r0_rungs(cands_20, max_k=3))

        # 3. R0_21: Alt-Total Over/Under Corridor (`T_1 < T_2` -> `YES(Over T_1) + NO(Over T_2)`)
        if len(totals) >= 2:
            totals.sort(key=lambda x: x["line"])
            fk_21 = f"R0_ALTTOT:{eid}"
            cands_21: List[Dict[str, Any]] = []
            for i in range(len(totals)):
                for j in range(i + 1, len(totals)):
                    t_lo, t_hi = totals[i], totals[j]
                    if t_hi["line"] <= t_lo["line"] + 0.01:
                        continue
                    legs_21 = [
                        _attach_market_vol24({
                            "market_id": t_lo["market_id"], "condition_id": t_lo["condition_id"], "event_id": eid,
                            "question": t_lo["question"], "side": "YES", "token_id": t_lo["yt"], "book": t_lo["yb"],
                            "fees_enabled": t_lo["m"].get("feesEnabled"), "fee_type": t_lo["m"].get("feeType"), "fee_schedule": t_lo["m"].get("feeSchedule") or t_lo["m"].get("fee_schedule"),
                            "category": "sports", "neg_risk": bool(t_lo["m"].get("negRisk", False)),
                            "order_version": t_lo["ov"], "end_ts": t_lo["end_ts"], "tte_days": t_lo["tte_days"],
                        }, t_lo["m"]),
                        _attach_market_vol24({
                            "market_id": t_hi["market_id"], "condition_id": t_hi["condition_id"], "event_id": eid,
                            "question": t_hi["question"], "side": "NO", "token_id": t_hi["nt"], "book": t_hi["nb"],
                            "fees_enabled": t_hi["m"].get("feesEnabled"), "fee_type": t_hi["m"].get("feeType"), "fee_schedule": t_hi["m"].get("feeSchedule") or t_hi["m"].get("fee_schedule"),
                            "category": "sports", "neg_risk": bool(t_hi["m"].get("negRisk", False)),
                            "order_version": t_hi["ov"], "end_ts": t_hi["end_ts"], "tte_days": t_hi["tte_days"],
                        }, t_hi["m"]),
                    ]
                    c21 = evaluate_r0_multi_leg_box(
                        track_id="R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
                        sub_engine="ALT_TOTAL_MIDDLE_CORRIDOR_BOX",
                        cluster_id=fk_21, factor_key=fk_21, event_id=eid, legs_spec=legs_21,
                        nav_usd=nav_usd, factor_headroom_usd=_hr(fk_21), game_start_ts=gs_ts,
                        extra_fields={"league": lg_hint or "SPORTS"},
                    )
                    if c21 is not None:
                        cands_21.append(c21)
            out["R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX"].extend(select_top_k_r0_rungs(cands_21, max_k=3))

    return out


def evaluate_r0_soccer_paired_trees(
    soccer_paired_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Evaluates Soccer Regulation R0 Identities across Paired `1X2` + `- More Markets` Trees:
      - `R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY`:
          * `Home ML <=> Home -0.5` & `Home ML <=> NOT(Away +0.5)` (exact 90m regulation identity!)
          * `Home -1.5 subset Home ML` (dominance corridor: `$2.00` on 1-goal win!)
      - `R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX`:
          * `BTTS == YES => Match Over 1.5 == YES` (`NO(BTTS) + YES(Over 1.5)`, `$2.00` on `2-0`/`0-2`/`3-0`!)
          * `Team Total Over k.5 => Match Total Over k.5` (`NO(Team Over k.5) + YES(Match Over k.5)`)
    """
    out: Dict[str, List[Dict[str, Any]]] = {
        "R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY": [],
        "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX": [],
    }

    def _hr(fk: str) -> Optional[float]:
        return headroom_fn(fk) if callable(headroom_fn) else None

    for pair in soccer_paired_events:
        eid = str(pair.get("event_id") or pair.get("id") or pair.get("ml_event_id") or "").strip()
        title = str(pair.get("title") or "")
        if not eid or _SUBPERIOD_BAD_RE.search(title) or _SOCCER_FRIENDLY_BAD_RE.search(title):
            continue
        gs_ts = _sf(pair.get("game_start_ts"), 0.0)
        if gs_ts <= 0.0 or (gs_ts - now_ts) < 180.0:
            continue
        h_team = str(pair.get("home_team") or "").strip()
        a_team = str(pair.get("away_team") or "").strip()
        if not h_team or not a_team:
            continue

        ml_home: Optional[Dict[str, Any]] = None
        ml_away: Optional[Dict[str, Any]] = None
        ml_draw: Optional[Dict[str, Any]] = None
        h_norm, a_norm = _norm_team(h_team), _norm_team(a_team)
        if h_norm == a_norm:
            continue
        for m in (pair.get("ml_markets") or []):
            if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                continue
            q = str(m.get("question") or "")
            ql_m = q.lower()
            if _SUBPERIOD_BAD_RE.search(q) or _SPORTS_PROP_BAD_RE.search(q):
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            if re.search(r"\b(?:draw|tie)\b", ql_m):
                ml_draw = {"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": infer_r0_order_version(m)}
                continue
            ish = _question_subject_matches_team(q, h_team, a_team)
            isa = _question_subject_matches_team(q, a_team, h_team)
            if ish and not isa:
                ml_home = {"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": infer_r0_order_version(m)}
            elif isa and not ish:
                ml_away = {"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": infer_r0_order_version(m)}

        btts_row: Optional[Dict[str, Any]] = None
        match_totals: Dict[float, Dict[str, Any]] = {}
        team_totals: List[Dict[str, Any]] = []
        handicaps: List[Dict[str, Any]] = []

        soc_teams_norm = _expand_team_norm_tokens((h_team, a_team))
        for sm in (pair.get("submarkets") or []):
            if not isinstance(sm, Mapping) or not is_clean_r0_market(sm):
                continue
            q = str(sm.get("question") or "").strip()
            ql = q.lower()
            smt = str(sm.get("sportsMarketType") or "").strip().lower()
            # PCL-157: `_SUBPERIOD_BAD_RE` rejects `"team total"`; strip `"team total(s)"` strictly when classifying
            # full-game `soccer_team_totals` so `R0_23` `Team Total Over k.5 => Match Total Over k.5` is reachable!
            q_sub_chk = re.sub(r"\bteam\s+totals?\b", " ", q, flags=re.I) if (smt == "soccer_team_totals" or "team total" in ql) else q
            if not q or _SUBPERIOD_BAD_RE.search(q_sub_chk) or _SPORTS_PROP_BAD_RE.search(q):
                continue
            outs = [str(x).strip() for x in parse_json_list_fn(sm.get("outcomes"))]
            yt, nt = extract_tokens_fn(sm)
            if len(outs) != 2 or not yt or not nt or yt not in books or nt not in books:
                continue
            ov = infer_r0_order_version(sm)
            sm_eid = str(sm.get("_event_id") or pair.get("more_event_id") or eid)

            if (
                (smt == "both_teams_to_score" or "both teams to score" in ql or bool(re.search(r"\bbtts\b", ql)))
                and outs[0].lower() == "yes"
                and outs[1].lower() == "no"
            ):
                btts_row = {"m": sm, "mid": str(sm.get("id") or ""), "cid": str(sm.get("conditionId") or ""), "eid": sm_eid, "q": q, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov}
            elif (
                (smt == "totals" or (("o/u" in ql or "over/under" in ql or "total goals" in ql) and "team" not in ql))
                and _is_over_under_outcomes(outs)
            ):
                if not _is_full_game_match_total_question(q, soc_teams_norm, allow_total_points_prefix=False):
                    continue
                mt = _TOTAL_Q_RE.search(q)
                if mt:
                    ln = _sf(mt.group(1), 0.0)
                    if _is_half_hook(ln):
                        match_totals[round(ln, 1)] = {"m": sm, "mid": str(sm.get("id") or ""), "cid": str(sm.get("conditionId") or ""), "eid": sm_eid, "q": q, "line": ln, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov}
            elif (smt == "soccer_team_totals" or "team total" in ql) and _is_over_under_outcomes(outs):
                mt = _TOTAL_Q_RE.search(q)
                if mt:
                    ln = _sf(mt.group(1), 0.0)
                    if _is_half_hook(ln):
                        team_totals.append({"m": sm, "mid": str(sm.get("id") or ""), "cid": str(sm.get("conditionId") or ""), "eid": sm_eid, "q": q, "line": ln, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov})
            elif smt == "spreads":
                msp = _SPREAD_Q_RE.search(q)
                if msp:
                    qt, ln = msp.group(1).strip(), _sf(msp.group(2), 0.0)
                    if _is_half_hook(ln) and _team_eq(qt, outs[0]):
                        ish = _team_eq(outs[0], h_team)
                        isa = _team_eq(outs[0], a_team)
                        if ish != isa:
                            handicaps.append({"m": sm, "mid": str(sm.get("id") or ""), "cid": str(sm.get("conditionId") or ""), "eid": sm_eid, "q": q, "is_home": ish, "line": ln, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov})

        def _sleg(r: Mapping[str, Any], side: str, ev_id_ov: str) -> Dict[str, Any]:
            isy = side == "YES"
            return {
                "market_id": r["mid"], "condition_id": r["cid"], "event_id": ev_id_ov,
                "question": r["q"], "side": side, "token_id": r["yt"] if isy else r["nt"],
                "book": r["yb"] if isy else r["nb"],
                "fees_enabled": r["m"].get("feesEnabled"), "fee_type": r["m"].get("feeType"), "fee_schedule": r["m"].get("feeSchedule") or r["m"].get("fee_schedule"),
                "category": "sports", "neg_risk": bool(r["m"].get("negRisk", False)),
                "order_version": r["ov"], "end_ts": gs_ts + 7200.0, "tte_days": max(0.05, (gs_ts - now_ts) / 86400.0),
            }

        # R0_22 (`PCL-094` Cancellation/Postponement Settlement-Parity Hardening):
        # On Polymarket Soccer, postponed/canceled/abandoned fixtures resolve 3-way NegRisk `1X2` to
        # `Draw = YES ($1.00)` / `Home = NO ($0.00)` / `Away = NO ($0.00)`, whereas companion 2-way binary
        # Spreads resolve `50-50` (`$0.50` / `$0.50`). Thus `YES(Team ML) + NO(Team -k.5)` and
        # `YES(Opp ML) + YES(Team +0.5)` pay `$0.00 + $0.50 = $0.50 < $1.00` on cancellation and are BANNED.
        # Only `NO(Team ML) + YES(Team -0.5)` and `NO(Opp ML) + NO(Team +0.5)` pay `$1.00` played AND
        # `$1.50` (`$1.00 + $0.50`) on cancellation; fail closed unless all 3 `1X2` legs exist & `Draw < 0.52`.
        fk_22 = f"R0_SOCAH:{eid}"
        best_22: Optional[Dict[str, Any]] = None
        if _has_healthy_three_way_soccer_ml(ml_home, ml_draw, ml_away):
            for hc in handicaps:
                ml_ref = ml_home if hc["is_home"] else ml_away
                ml_opp = ml_away if hc["is_home"] else ml_home
                cand_pairs: List[Tuple[str, List[Dict[str, Any]]]] = []
                if ml_ref is not None and abs(hc["line"] - (-0.5)) < 1e-6:
                    cand_pairs.append(("SOCCER_ML_EQ_MINUS05_B", [_sleg(ml_ref, "NO", eid), _sleg(hc, "YES", hc["eid"])]))
                elif ml_opp is not None and abs(hc["line"] - 0.5) < 1e-6:
                    # `Team +0.5` == `Draw OR Team` == `NOT(Opponent ML)`; `NO(Opp ML) + NO(Team +0.5)` pays >= $1.00 in all 4 states!
                    cand_pairs.append(("SOCCER_PLUS05_COMP_OPP_ML_B", [_sleg(ml_opp, "NO", eid), _sleg(hc, "NO", hc["eid"])]))
                for sub_n, lpair in cand_pairs:
                    c22 = evaluate_r0_multi_leg_box(
                        track_id="R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY",
                        sub_engine=sub_n, cluster_id=fk_22, factor_key=fk_22, event_id=eid,
                        legs_spec=lpair, nav_usd=nav_usd, factor_headroom_usd=_hr(fk_22), game_start_ts=gs_ts,
                        extra_fields={"league": "SOCCER"},
                    )
                    if _r0_better(c22, best_22):
                        best_22 = c22
        if best_22 is not None:
            out["R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY"].append(best_22)

        # R0_23: BTTS => Over 1.5 (and Over 0.5), plus Team Total Over k.5 => Match Over k.5
        fk_23 = f"R0_BTTS:{eid}"
        best_23: Optional[Dict[str, Any]] = None
        if btts_row is not None:
            for thr_ok in (1.5, 0.5):
                mt_r = match_totals.get(thr_ok)
                if mt_r is not None:
                    c23 = evaluate_r0_multi_leg_box(
                        track_id="R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX",
                        sub_engine="BTTS_IMPLIES_MATCH_OVER_BOX",
                        cluster_id=fk_23, factor_key=fk_23, event_id=eid,
                        legs_spec=[_sleg(btts_row, "NO", btts_row["eid"]), _sleg(mt_r, "YES", mt_r["eid"])],
                        nav_usd=nav_usd, factor_headroom_usd=_hr(fk_23), game_start_ts=gs_ts,
                        extra_fields={"league": "SOCCER"},
                    )
                    if _r0_better(c23, best_23):
                        best_23 = c23
        for tt_r in team_totals:
            mt_same = match_totals.get(round(tt_r["line"], 1))
            if mt_same is not None:
                c23_t = evaluate_r0_multi_leg_box(
                    track_id="R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX",
                    sub_engine="TEAM_TOTAL_IMPLIES_MATCH_TOTAL_BOX",
                    cluster_id=fk_23, factor_key=fk_23, event_id=eid,
                    legs_spec=[_sleg(tt_r, "NO", tt_r["eid"]), _sleg(mt_same, "YES", mt_same["eid"])],
                    nav_usd=nav_usd, factor_headroom_usd=_hr(fk_23), game_start_ts=gs_ts,
                    extra_fields={"league": "SOCCER"},
                )
                if _r0_better(c23_t, best_23):
                    best_23 = c23_t
        if best_23 is not None:
            out["R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX"].append(best_23)

    return out


def evaluate_r0_esports_boxes(
    esports_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Evaluates Esports Pure-R0 Boxes:
      - `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE` (Pregame `>= 180s`):
          * `Team A -1.5` (or `-2.5`) subset `Team A Match Winner` -> `YES(A Match) + NO(A -1.5)`
          * BO3 `Team A -1.5` (2-0) disjoint `Over 2.5 Maps` (2-1 / 1-2) -> `NO(A -1.5) + NO(Over 2.5)`
          * BO5 `Team A -2.5` (3-0) disjoint `Over 3.5 Maps` -> `NO(A -2.5) + NO(Over 3.5)`
      - `R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX` (In-Play BO3 after Map 1 officially settled!):
          * Given Team W won Map 1 (`1-0`):
              - `W covers -1.5 (2-0) <=> W wins Map 2` (`YES/NO` exact 2-leg parity!)
              - `Over 2.5 Maps <=> W loses Map 2` (`YES(Over 2.5) + YES(W Map 2)` & `NO + NO` exact parity!)
    """
    out: Dict[str, List[Dict[str, Any]]] = {
        "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE": [],
        "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX": [],
    }

    def _hr(fk: str) -> Optional[float]:
        return headroom_fn(fk) if callable(headroom_fn) else None

    for ev in esports_events:
        eid = str(ev.get("id") or "")
        title = str(ev.get("title") or "")
        tl = title.lower()
        if not eid or any(w in tl for w in ("grand final", "upper bracket", "advantage")):
            continue
        raw_mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
        all_q_low = " ".join(str(m.get("question") or "").lower() for m in raw_mkts)
        is_bo5 = "bo5" in tl or "best of 5" in tl or "bo5" in all_q_low or "best of 5" in all_q_low
        is_bo3 = ("bo3" in tl or "best of 3" in tl or "bo3" in all_q_low or "best of 3" in all_q_low) and not is_bo5
        if not (is_bo3 or is_bo5):
            continue
        gs_ts = 0.0
        for m in raw_mkts:
            gs = parse_iso_ts_r0(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            if gs > 0.0:
                gs_ts = gs if gs_ts <= 0.0 else min(gs_ts, gs)

        match_ml: Optional[Dict[str, Any]] = None
        map1_settled_winner: str = ""
        map2_ml: Optional[Dict[str, Any]] = None
        map_spreads: List[Dict[str, Any]] = []
        map_totals: Dict[float, Dict[str, Any]] = {}

        for m in raw_mkts:
            q = str(m.get("question") or "").strip()
            ql = q.lower()
            outs = [str(x).strip() for x in parse_json_list_fn(m.get("outcomes"))]
            if len(outs) != 2:
                continue

            # P0-09: Require authoritative `umaResolutionStatus == "resolved"` (NEVER `closed == True` alone!)
            if re.search(r"\b(?:map|game)\s*1\s+winner\b", ql):
                uma_m1 = str(m.get("umaResolutionStatus") or "").strip().lower()
                if uma_m1 == "resolved":
                    pxs = [_sf(x, -1.0) for x in parse_json_list_fn(m.get("outcomePrices"))]
                    if len(pxs) >= 2:
                        if pxs[0] >= 0.99 and pxs[1] <= 0.01:
                            map1_settled_winner = outs[0]
                        elif pxs[1] >= 0.99 and pxs[0] <= 0.01:
                            map1_settled_winner = outs[1]
                continue

            if not is_clean_r0_market(m):
                continue
            yt, nt = extract_tokens_fn(m)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            ov = infer_r0_order_version(m)
            end_ts = parse_iso_ts_r0(m.get("endDate")) or (now_ts + 4.0 * 3600.0)
            smt = str(m.get("sportsMarketType") or "").strip().lower()

            if re.search(r"\b(?:map|game)\s*2\s+winner\b", ql) and outs[0].lower() not in ("yes", "no", "over", "under"):
                map2_ml = {"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "outs": outs, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov, "end_ts": end_ts}
            elif (
                (
                    "map handicap" in ql
                    or "game handicap" in ql
                    or smt in ("map_handicap", "game_handicap")
                    or (any(w in ql for w in ("map", "maps", "game", "games")) and ("handicap" in ql or "spread" in ql))
                )
                and not re.search(r"\b(?:map|game)\s*[1-5]\b|\b(?:rounds?|kills?|towers?|dragons?|barons?|inhibitors?|first)\b", ql)
            ):
                m_hc = re.search(
                    r"(?:handicap|spread):\s*(.+?)\s*\(([+-]?\d+(?:\.\d+)?)\)(?:\s*vs\.?\s*(.+?)\s*\([+-]?\d+(?:\.\d+)?\))?",
                    q,
                    re.I,
                )
                if m_hc:
                    tm_h, ln_h = m_hc.group(1).strip(), _sf(m_hc.group(2), 0.0)
                    tm_opp_q = (m_hc.group(3) or "").strip()
                    def _esp_tm_matches(q_lbl: str, out_lbl: str, other_out_lbl: str) -> bool:
                        if _team_eq(q_lbl, out_lbl):
                            return True
                        return (
                            not _team_eq(q_lbl, other_out_lbl)
                            and _esports_abbrev_matches_team(q_lbl, out_lbl)
                            and not _esports_abbrev_matches_team(q_lbl, other_out_lbl)
                        )

                    hc_match_0 = _esp_tm_matches(tm_h, outs[0], outs[1]) and (
                        not tm_opp_q or _esp_tm_matches(tm_opp_q, outs[1], outs[0])
                    )
                    hc_match_1 = (not hc_match_0) and _esp_tm_matches(tm_h, outs[1], outs[0]) and (
                        not tm_opp_q or _esp_tm_matches(tm_opp_q, outs[0], outs[1])
                    )
                    # PCL-171: Deterministic 1-of-2 elimination fallback when the question explicitly names
                    # BOTH teams (`"Game Handicap: TS.A (-1.5) vs MODUS (+1.5)"`), `tm_opp_q` unambiguously
                    # matches strictly one outcome, and `tm_h` is a non-empty tag that does NOT match that opponent.
                    if not hc_match_0 and not hc_match_1 and tm_opp_q:
                        _tm_h_alnum = re.sub(r"[^A-Za-z0-9]", "", tm_h)
                        if 2 <= len(_tm_h_alnum) <= 12:
                            _opp_is_1 = _esp_tm_matches(tm_opp_q, outs[1], outs[0])
                            _opp_is_0 = _esp_tm_matches(tm_opp_q, outs[0], outs[1])
                            if _opp_is_1 and not _opp_is_0 and not _esp_tm_matches(tm_h, outs[1], outs[0]):
                                hc_match_0 = True
                            elif _opp_is_0 and not _opp_is_1 and not _esp_tm_matches(tm_h, outs[0], outs[1]):
                                hc_match_1 = True
                    if _is_half_hook(ln_h) and abs(ln_h) in (1.5, 2.5):
                        if hc_match_0:
                            map_spreads.append({"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "team": outs[0], "opp": outs[1], "line": ln_h, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov, "end_ts": end_ts})
                        elif hc_match_1:
                            # Outcomes ordered [Underdog, Favorite] while question names Favorite (-1.5):
                            # `nt` is Favorite (`outs[1]`) covering `ln_h`, and `yt` is Underdog (`outs[0]`) covering `-ln_h`!
                            map_spreads.append({"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "team": outs[1], "opp": outs[0], "line": ln_h, "yt": nt, "nt": yt, "yb": books[nt], "nb": books[yt], "ov": ov, "end_ts": end_ts})
            elif (
                (
                    "total maps" in ql
                    or "maps total" in ql
                    or "total games" in ql
                    or "games total" in ql
                    or smt == "totals"
                    or (any(w in ql for w in ("maps", "games")) and ("o/u" in ql or "over/under" in ql))
                )
                and _is_over_under_outcomes(outs)
                and not re.search(r"\b(?:map|game)\s*[1-5]\b|\b(?:rounds?|kills?|towers?|dragons?|barons?|inhibitors?|first)\b", ql)
            ):
                m_tot = re.search(r"([234]\.5)", ql)
                if m_tot:
                    ln_t = float(m_tot.group(1))
                    map_totals[ln_t] = {"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "line": ln_t, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov, "end_ts": end_ts}
            elif smt == "moneyline" and not re.search(r"\b(?:map|game)\s*[1-5]\b", ql) and outs[0].lower() not in ("yes", "no", "over", "under"):
                match_ml = {"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "outs": outs, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov, "end_ts": end_ts}

        # Market-level Bo5 veto: if any market offers +/-2.5 maps or O/U 3.5/4.5, never treat series as Bo3 (`B5`)!
        if any(abs(s["line"]) >= 2.4 for s in map_spreads) or (3.5 in map_totals) or (4.5 in map_totals):
            is_bo3 = False

        def _eleg(r: Mapping[str, Any], side: str, tte_override: Optional[float] = None) -> Dict[str, Any]:
            isy = side == "YES"
            tte = tte_override if tte_override is not None else max(0.05, (r["end_ts"] - now_ts) / 86400.0)
            return {
                "market_id": r["mid"], "condition_id": r["cid"], "event_id": eid,
                "question": r["q"], "side": side, "token_id": r["yt"] if isy else r["nt"],
                "book": r["yb"] if isy else r["nb"],
                "fees_enabled": r["m"].get("feesEnabled"), "fee_type": r["m"].get("feeType"), "fee_schedule": r["m"].get("feeSchedule") or r["m"].get("fee_schedule"),
                "category": "sports", "neg_risk": bool(r["m"].get("negRisk", False)),
                "order_version": r["ov"], "end_ts": r["end_ts"], "tte_days": tte,
            }

        # 1. R0_24: Pregame BO3/BO5 Match vs Map Handicap & Disjoint Over
        if gs_ts > 0.0 and (gs_ts - now_ts) >= 180.0 and not bool(ev.get("_is_inplay", False)):
            fk_24 = f"R0_ESP:{eid}"
            best_24: Optional[Dict[str, Any]] = None
            for sp in map_spreads:
                if sp["line"] > -1.5 + 1e-6:
                    continue
                if match_ml is not None:
                    m0 = _team_eq(sp["team"], match_ml["outs"][0]) and _team_eq(sp["opp"], match_ml["outs"][1])
                    m1 = _team_eq(sp["team"], match_ml["outs"][1]) and _team_eq(sp["opp"], match_ml["outs"][0])
                    if m0 != m1:
                        c24 = evaluate_r0_multi_leg_box(
                            track_id="R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
                            sub_engine="ESPORTS_MATCH_DOM_HANDICAP_BOX",
                            cluster_id=fk_24, factor_key=fk_24, event_id=eid,
                            legs_spec=[_eleg(match_ml, "YES" if m0 else "NO"), _eleg(sp, "NO")],
                            nav_usd=nav_usd, factor_headroom_usd=_hr(fk_24), game_start_ts=gs_ts,
                            extra_fields={"league": "ESPORTS"},
                        )
                        if _r0_better(c24, best_24):
                            best_24 = c24
                # Disjoint sweep vs Over maps: BO3 `-1.5` cap `Over 2.5` == empty; BO5 `-2.5` cap `Over 3.5` == empty!
                disj_tot = map_totals.get(2.5) if (is_bo3 and abs(sp["line"] - (-1.5)) < 1e-6) else (
                    map_totals.get(3.5) if (is_bo5 and abs(sp["line"] - (-2.5)) < 1e-6) else None
                )
                if disj_tot is not None:
                    c24_d = evaluate_r0_multi_leg_box(
                        track_id="R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
                        sub_engine="ESPORTS_SWEEP_DISJOINT_OVER_BOX",
                        cluster_id=fk_24, factor_key=fk_24, event_id=eid,
                        legs_spec=[_eleg(sp, "NO"), _eleg(disj_tot, "NO")],
                        nav_usd=nav_usd, factor_headroom_usd=_hr(fk_24), game_start_ts=gs_ts,
                        extra_fields={"league": "ESPORTS"},
                    )
                    if _r0_better(c24_d, best_24):
                        best_24 = c24_d
            if best_24 is not None:
                out["R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE"].append(best_24)

        # 2. R0_25 (`PCL-094` Inter-Map Forfeit Parity Hardening):
        # Single-map `Game 2 Winner` resolves `50-50` (`$0.50`) on inter-map / pick-ban forfeiture while
        # series markets (`-1.5` & `Over 2.5`) award remaining maps (`2-0` or `1-2`), creating a `$0.50` basis hole.
        # Pairing the TWO series-level contracts after Map 1 (`umaResolutionStatus == "resolved"`) is 100%
        # forfeit- and suspension-safe: once `W` won Map 1 (`1-0`), `W covers -1.5 (2-0) <=> NOT(Over 2.5 Maps)`
        # across all played outcomes (`2-0`, `2-1`, `1-2`), all post-Map-1 forfeits, and 14d suspensions (`$0.50+$0.50=$1.00`)!
        tot25 = map_totals.get(2.5)
        if is_bo3 and map1_settled_winner and tot25 is not None and map_spreads:
            fk_25 = f"R0_PM1:{eid}"
            best_25: Optional[Dict[str, Any]] = None
            cand_25_specs: List[Tuple[str, List[Dict[str, Any]]]] = []
            for sp in map_spreads:
                if abs(sp["line"] - (-1.5)) < 1e-6:
                    if _team_eq(sp["team"], map1_settled_winner):
                        # `NO(W -1.5) + NO(Over 2.5)` pays >= $1.00 across `2-0`, `2-1`, `1-2`, 14d `50-50` suspension,
                        # AND both Gamma forfeit interpretations (`"count as won"` = $1.00; `"<3 games played"` = $2.00)!
                        cand_25_specs.append(("POSTM1_SERIES_HC_OVER25_PARITY_B", [_eleg(sp, "NO", 0.15), _eleg(tot25, "NO", 0.15)]))
                    elif _team_eq(sp["opp"], map1_settled_winner):
                        continue
            for sub_25, lgs_25 in cand_25_specs:
                c25 = evaluate_r0_multi_leg_box(
                    track_id="R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX",
                    sub_engine=sub_25, cluster_id=fk_25, factor_key=fk_25, event_id=eid,
                    legs_spec=lgs_25, nav_usd=nav_usd, factor_headroom_usd=_hr(fk_25),
                    allow_maker_anchor=False, allow_inplay=True,
                    extra_fields={"league": "ESPORTS"},
                )
                if _r0_better(c25, best_25):
                    best_25 = c25
            if best_25 is not None:
                out["R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX"].append(best_25)

    return out


def evaluate_r0_26_ufc_combat_trees(
    ufc_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE`:
      - `{Fighter wins by Decision} subset {Fight goes the distance}` -> `NO(Decision) + YES(Distance)`
      - `{KO/TKO/Submission} cap {Fight goes the distance} == empty` -> `NO(Finish) + NO(Distance)`
      - Round O/U ladder `R_1 < R_2` (`.5`-hooks) -> `YES(Over R_1) + NO(Over R_2)`
    """
    results: List[Dict[str, Any]] = []
    for ev in ufc_events:
        eid = str(ev.get("id") or "")
        if not eid:
            continue
        mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping) and is_clean_r0_market(m)]
        if len(mkts) < 2:
            continue
        gs_ts = 0.0
        for m in mkts:
            gs = parse_iso_ts_r0(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            if gs > 0.0:
                gs_ts = gs if gs_ts <= 0.0 else min(gs_ts, gs)
        if gs_ts <= 0.0 or (gs_ts - now_ts) < 180.0:
            continue

        # P0-10: Strict single-bout isolation — reject multi-fight cards if > 1 moneyline bout exists unless fighter names verified!
        all_ml_rows: List[Dict[str, Any]] = []
        dist_rows: List[Dict[str, Any]] = []
        method_rows: List[Dict[str, Any]] = []
        finish_rows: List[Dict[str, Any]] = []
        round_totals: List[Dict[str, Any]] = []

        for m in mkts:
            q = str(m.get("question") or "").strip()
            ql = q.lower()
            outs_raw = [str(x).strip() for x in parse_json_list_fn(m.get("outcomes"))]
            outs = [x.lower() for x in outs_raw]
            yt, nt = extract_tokens_fn(m)
            if len(outs) != 2 or not yt or not nt or yt not in books or nt not in books:
                continue
            ov = infer_r0_order_version(m)
            end_ts = parse_iso_ts_r0(m.get("endDate")) or (gs_ts + 3.0 * 3600.0)
            smt = str(m.get("sportsMarketType") or "").strip().lower()
            rec = {"m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""), "q": q, "outs": outs_raw, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov, "end_ts": end_ts}

            if outs == ["yes", "no"]:
                if "go the distance" in ql or "goes the distance" in ql:
                    dist_rows.append(rec)
                elif ("by decision" in ql or "by ko" in ql or "by tko" in ql or "by submission" in ql) and "not " not in ql:
                    method_rows.append(rec)
                    if "by ko" in ql or "by tko" in ql or "by submission" in ql:
                        finish_rows.append(rec)
                elif "inside the distance" in ql and "not " not in ql:
                    finish_rows.append(rec)
            elif outs == ["over", "under"] and "round" in ql:
                mr = re.search(r"([1-4]\.5)", ql)
                if mr:
                    rec["line"] = float(mr.group(1))
                    round_totals.append(rec)
            elif (smt == "moneyline" or " vs" in ql) and outs[0] not in ("yes", "no", "over", "under"):
                all_ml_rows.append(rec)

        # Require single unambiguous bout ML (`len(all_ml_rows) == 1`) so multi-fight PPV cards NEVER cross-pair!
        if len(all_ml_rows) != 1:
            continue
        ml_row = all_ml_rows[0]
        f0, f1 = ml_row["outs"][0], ml_row["outs"][1]
        f0_n, f1_n = _norm_team(f0), _norm_team(f1)
        if not f0_n or not f1_n or f0_n == f1_n:
            continue

        def _uleg(r: Mapping[str, Any], side: str) -> Dict[str, Any]:
            isy = side == "YES"
            return _attach_market_vol24({
                "market_id": r["mid"], "condition_id": r["cid"], "event_id": eid,
                "question": r["q"], "side": side, "token_id": r["yt"] if isy else r["nt"],
                "book": r["yb"] if isy else r["nb"],
                "fees_enabled": r["m"].get("feesEnabled"), "fee_type": r["m"].get("feeType"), "fee_schedule": r["m"].get("feeSchedule") or r["m"].get("fee_schedule"),
                "category": "sports", "neg_risk": bool(r["m"].get("negRisk", False)),
                "order_version": r["ov"], "end_ts": r["end_ts"], "tte_days": max(0.05, (gs_ts - now_ts) / 86400.0),
            }, r["m"])

        fk_26 = f"R0_UFC:{eid}"
        hr = headroom_fn(fk_26) if callable(headroom_fn) else None
        cands_26: List[Dict[str, Any]] = []
        pairs: List[Tuple[str, List[Dict[str, Any]]]] = []
        # Safe against Round-2 Technical Decision: KO/TKO/Sub and Full Distance on THIS single-bout event are mutually exclusive!
        if len(dist_rows) == 1:
            dist_row = dist_rows[0]
            for fr in finish_rows:
                m_f0 = _question_subject_matches_team(fr["q"], f0, f1)
                m_f1 = _question_subject_matches_team(fr["q"], f1, f0)
                if m_f0 != m_f1:
                    pairs.append(("UFC_FINISH_DISJOINT_DISTANCE", [_uleg(fr, "NO"), _uleg(dist_row, "NO")]))
        # Safe even on Technical Decision / Draw / No Contest: `{Fighter wins by Method} subset {Fighter wins ML}`!
        for mr_rec in method_rows:
            m_f0 = _question_subject_matches_team(mr_rec["q"], f0, f1)
            m_f1 = _question_subject_matches_team(mr_rec["q"], f1, f0)
            if m_f0 != m_f1:
                pairs.append(("UFC_METHOD_SUBSET_FIGHTER_ML", [_uleg(ml_row, "YES" if m_f0 else "NO"), _uleg(mr_rec, "NO")]))
        round_totals.sort(key=lambda x: x["line"])
        for i in range(len(round_totals)):
            for j in range(i + 1, len(round_totals)):
                if round_totals[j]["line"] > round_totals[i]["line"] + 0.01:
                    pairs.append(("UFC_ROUND_TOTAL_CORRIDOR", [_uleg(round_totals[i], "YES"), _uleg(round_totals[j], "NO")]))

        for sub_u, lgs_u in pairs:
            c26 = evaluate_r0_multi_leg_box(
                track_id="R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
                sub_engine=sub_u, cluster_id=fk_26, factor_key=fk_26, event_id=eid,
                legs_spec=lgs_u, nav_usd=nav_usd, factor_headroom_usd=hr, game_start_ts=gs_ts,
                extra_fields={"league": "UFC"},
            )
            if c26 is not None:
                cands_26.append(c26)
        results.extend(select_top_k_r0_rungs(cands_26, max_k=3))
    return results


# ---------------------------------------------------------------------------
# Family V & VI Evaluators (`R0_27` .. `R0_32`) — Deterministic Locks & Clone Parity
# ---------------------------------------------------------------------------

def evaluate_r0_27_ornn_arithmetic_floor_locks(
    ornn_events: Sequence[Mapping[str, Any]],
    ornn_snap: Mapping[str, Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_ornn_q_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_27_ORNN_SETTLED_SUM_ARITHMETIC_FLOOR_LOCK`:
    Since daily GPU hourly rental prices P_t >= 0, once `realized_sum / N_days > K + 0.01`,
    the monthly average is 100% mathematically guaranteed to exceed strike K even if all
    remaining days of the month settled at $0.00!
    """
    if not ornn_events or not ornn_snap or not callable(parse_ornn_q_fn):
        return []
    today_utc_ymd = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y-%m-%d")
    out: List[Dict[str, Any]] = []
    for ev in ornn_events:
        eid = str(ev.get("id") or "")
        etitle = str(ev.get("title") or "")
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                continue
            q_ornn = str(m.get("question") or "")
            ql_ornn = f" {q_ornn.lower()} "
            if "average" not in f"{etitle} {q_ornn}".lower() or " not " in ql_ornn or "n't " in ql_ornn:
                continue
            pq = parse_ornn_q_fn(q_ornn, etitle)
            if pq is None:
                continue
            gpu, yr, mon, strike, direc = pq
            od = ornn_snap.get(gpu)
            if not isinstance(od, Mapping):
                continue
            ym_pfx = f"{int(yr):04d}-{int(mon):02d}-"
            seen_days: Dict[str, float] = {}
            for d_s, px in (od.get("history") or []):
                ds = str(d_s).strip()
                # P1-07: Strictly finalized prior UTC dates ONLY (`ds < today_utc_ymd`)!
                if ds.startswith(ym_pfx) and ds < today_utc_ymd and _sf(px) > 0.0:
                    seen_days[ds] = _sf(px)
            if not seen_days:
                continue
            n_days = calendar.monthrange(int(yr), int(mon))[1]
            min_possible_avg = sum(seen_days.values()) / float(n_days)
            if min_possible_avg <= float(strike) + 0.01:
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            if not yt or not nt:
                continue
            side = "YES" if str(direc).upper() == "UP" else "NO"
            tok = yt if side == "YES" else nt
            if tok not in books:
                continue
            fkey = f"R0_ORNN_FLR:{gpu}:{int(yr):04d}-{int(mon):02d}"
            hr = headroom_fn(fkey) if callable(headroom_fn) else None
            cand = evaluate_r0_deterministic_single_leg_lock(
                track_id="R0_27_ORNN_SETTLED_SUM_ARITHMETIC_FLOOR_LOCK",
                sub_engine="ORNN_ARITHMETIC_SUM_FLOOR_LOCK",
                market=m, event_id=eid, cluster_id=fkey, factor_key=fkey,
                side=side, token_id=tok, book=books[tok], category="tech",
                now_ts=now_ts, nav_usd=nav_usd, factor_headroom_usd=hr,
                max_taker_eff_px=0.995, max_maker_px=0.995, min_edge_bps=50.0,
                extra_fields={"gpu_code": gpu, "min_possible_avg": round(min_possible_avg, 4), "strike": float(strike)},
            )
            if cand:
                out.append(cand)
    return out


_REGIONAL_QUAKE_BAD_RE = re.compile(
    r"\b(?:california|japan|alaska|taiwan|mexico|turkey|chile|indonesia|philippines|new\s+zealand|"
    r"italy|greece|peru|united\s+states|u\.s\.|asia|europe|pacific)\b",
    re.I,
)
_XTRACKER_DATE_STRIP_RE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}"
    r"(?:\s*(?:[-–—]|to)\s*(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+)?\d{1,2})?"
    r"(?:,?\s*20\d{2})?",
    re.I,
)


def _xtracker_explicit_subject(text: str) -> str:
    tl = str(text or "").lower()
    if "elon musk" in tl or "elonmusk" in tl:
        return "elonmusk"
    if "donald trump" in tl or "realdonaldtrump" in tl or "truth social" in tl:
        return "realdonaldtrump"
    return ""


_R0_MONTH_NUM: Dict[str, int] = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_NON_SOCIAL_RES_SRC_RE = re.compile(
    r"\b(?:usgs\.gov|aviationweather\.gov|noaa\.gov|espn\.com|deribit\.com|binance\.com|boxofficemojo\.com|steampowered\.com|ornn\.com)\b",
    re.I,
)


def _extract_quake_text_utc_start_ts(text: str, end_ts: float, ref_ts: float) -> float:
    """Extracts explicit UTC window start from rulebook prose (`December 8-14`, `in December 2026`, `in 2026`)."""
    s = str(text or "")
    ref_dt = datetime.fromtimestamp(end_ts if end_ts > 0.0 else ref_ts, tz=timezone.utc)
    m_rng = re.search(
        r"\b(?:between\s+|from\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?"
        r"\s*(?:[-–—]|to|and)\s*(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?\b",
        s,
        re.I,
    )
    if m_rng:
        mon1 = _R0_MONTH_NUM.get(m_rng.group(1).lower()[:3], 0)
        day1 = int(m_rng.group(2))
        yr_s = m_rng.group(3) or m_rng.group(6)
        yr = int(yr_s) if yr_s else ref_dt.year
        if not yr_s and mon1 == 12 and ref_dt.month == 1:
            yr -= 1
        try:
            return datetime(yr, mon1, day1, 0, 0, 0, tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    m_mon = re.search(
        r"\bin\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:,?\s*(20\d{2}))?\b",
        s,
        re.I,
    )
    if m_mon:
        mon = _R0_MONTH_NUM.get(m_mon.group(1).lower()[:3], 0)
        yr = int(m_mon.group(2)) if m_mon.group(2) else ref_dt.year
        if not m_mon.group(2) and mon == 12 and ref_dt.month == 1:
            yr -= 1
        try:
            return datetime(yr, mon, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    m_yr = re.search(r"\bin\s+(20\d{2})\b", s, re.I)
    if m_yr:
        return datetime(int(m_yr.group(1)), 1, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp()
    return 0.0


def _parse_binary_single_quake_threshold(text: str) -> Optional[Tuple[float, int, Optional[int]]]:
    """Fallback parser for binary `Will there be a 7.0+ earthquake ...?` (`count >= 1 -> YES`)."""
    s = str(text or "")
    ql = s.lower()
    if "earthquake" not in ql or "how many" in ql or any(w in ql for w in ("no ", "not ", "fewer", "less", "under", "0 earthquake")):
        return None
    mm = re.search(
        r"(?:magnitude\s+(?:of\s+)?([4-8](?:\.\d)?)\s*(?:\+|or\s+(?:above|higher|greater|more))|\b([4-8](?:\.\d)?)\s*\+\s*(?:magnitude\s+)?earthquakes?\b|\b([4-8]\.\d)\s+or\s+(?:above|higher|greater)\s+earthquakes?\b)",
        s,
        re.I,
    )
    if not mm:
        return None
    mag = _sf(mm.group(1) or mm.group(2) or mm.group(3), 0.0)
    if 4.5 <= mag <= 8.5 and re.search(r"\b(?:will\s+there\s+be|be\s+an?|at\s+least\s+one)\b", ql):
        return mag, 1, None
    return None


def parse_noaa_tgftp_metar_txt(
    raw_txt: str,
    *,
    expected_icao: str = "",
    ref_ts: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    PCL-174 Direct-Origin NOAA TGFTP Raw `.TXT` METAR Parser (`D-006` & `D-001` strict):
      - Parses two-line NOAA TGFTP station `.TXT` format (`YYYY/MM/DD HH:MM\\nKORD 141553Z ...`).
      - Permanently blocks `KMIA` and `HKO` (`D-001`).
      - Detects trailing/remark FMH-1 `$` sensor maintenance indicator (`has_maintenance_indicator = True`).
      - Extracts exact `T`-group tenth-degree Celsius remarks (`TsnTTTsnTTT`, `1snTTT` 6h max, `2snTTT` 6h min)
        when present (`sensor_cushion_c = 0.05`), and enforces conservative `±0.55°C` rounding interval
        (`sensor_cushion_c = 0.55`) whenever `T`-group remarks are absent (`D-006`).
    """
    txt = str(raw_txt or "").strip()
    if not txt:
        return None
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    if not lines:
        return None

    obs_ts = 0.0
    ob_line = ""
    m_hdr = re.match(r"^(\d{4})/(\d{2})/(\d{2})\s+(\d{2}):(\d{2})(?::(\d{2}))?$", lines[0])
    if m_hdr and len(lines) >= 2:
        try:
            obs_ts = datetime(
                int(m_hdr.group(1)),
                int(m_hdr.group(2)),
                int(m_hdr.group(3)),
                int(m_hdr.group(4)),
                int(m_hdr.group(5)),
                int(m_hdr.group(6) or 0),
                tzinfo=timezone.utc,
            ).timestamp()
        except ValueError:
            obs_ts = 0.0
        ob_line = " ".join(lines[1:])
    else:
        ob_line = " ".join(lines)

    tokens = ob_line.split()
    if not tokens:
        return None
    idx0 = 1 if tokens[0].upper() in ("METAR", "SPECI") and len(tokens) >= 2 else 0
    icao = tokens[idx0].upper()
    if len(icao) != 4 or not icao.isalnum() or icao in ("KMIA", "HKO"):
        return None
    if expected_icao and icao != str(expected_icao).strip().upper():
        return None

    if obs_ts <= 0.0 and ref_ts is not None and float(ref_ts) > 0.0:
        m_z = re.search(r"\b(\d{2})(\d{2})(\d{2})Z\b", ob_line)
        if m_z:
            ref_dt = datetime.fromtimestamp(float(ref_ts), tz=timezone.utc)
            day_z, hr_z, min_z = int(m_z.group(1)), int(m_z.group(2)), int(m_z.group(3))
            try:
                cand_dt = ref_dt.replace(day=day_z, hour=hr_z, minute=min_z, second=0, microsecond=0)
                if (cand_dt.timestamp() - float(ref_ts)) > 12.0 * 3600.0:
                    prev_m = 12 if cand_dt.month == 1 else (cand_dt.month - 1)
                    prev_y = (cand_dt.year - 1) if cand_dt.month == 1 else cand_dt.year
                    cand_dt = cand_dt.replace(year=prev_y, month=prev_m)
                obs_ts = cand_dt.timestamp()
            except ValueError:
                obs_ts = 0.0

    has_maint = bool("$" in ob_line)
    ob_line_clean = re.sub(r"=+\s*$", "", ob_line).strip()
    rmk_split = re.split(r"\bRMK\b", ob_line_clean, maxsplit=1)
    body_part = rmk_split[0]
    rmk_part = rmk_split[1] if len(rmk_split) > 1 else ""

    body_temp_c: Optional[float] = None
    m_body_t = re.search(r"(?:^|\s)(M?\d{2})/(?:M?\d{2}|//)(?=\s|$)", body_part)
    if m_body_t:
        t_tok = m_body_t.group(1)
        t_val = (-1.0 if t_tok.startswith("M") else 1.0) * float(int(t_tok.lstrip("M")))
        if -80.0 <= t_val <= 62.0:
            body_temp_c = t_val

    has_t_group = False
    t_group_anomaly = False
    t_group_c: Optional[float] = None
    synoptic_6h_max_c: Optional[float] = None
    synoptic_6h_min_c: Optional[float] = None
    if rmk_part:
        m_tg = re.search(r"(?:^|\s)T([01])(\d{3})(?:[01]\d{3})?(?=\s|$|\$)", rmk_part)
        if m_tg:
            tg_v = (-1.0 if m_tg.group(1) == "1" else 1.0) * (int(m_tg.group(2)) / 10.0)
            if -80.0 <= tg_v <= 62.0:
                if body_temp_c is not None and abs(tg_v - body_temp_c) > 0.65 + 1e-9:
                    # D-006: Garbled T-group disagreeing with integer body METAR by > 0.65°C -> reject & taint!
                    t_group_anomaly = True
                    has_maint = True
                else:
                    has_t_group = True
                    t_group_c = round(tg_v, 2)
        if not t_group_anomaly:
            m_6max = re.search(r"(?:^|\s)1([01])(\d{3})(?=\s|$|\$)", rmk_part)
            if m_6max:
                v6x = (-1.0 if m_6max.group(1) == "1" else 1.0) * (int(m_6max.group(2)) / 10.0)
                if -80.0 <= v6x <= 62.0:
                    synoptic_6h_max_c = round(v6x, 2)
            m_6min = re.search(r"(?:^|\s)2([01])(\d{3})(?=\s|$|\$)", rmk_part)
            if m_6min:
                v6n = (-1.0 if m_6min.group(1) == "1" else 1.0) * (int(m_6min.group(2)) / 10.0)
                if -80.0 <= v6n <= 62.0:
                    synoptic_6h_min_c = round(v6n, 2)

    obs_c = t_group_c if (has_t_group and t_group_c is not None) else body_temp_c
    if obs_c is None and not has_maint:
        return None
    sensor_cushion_c = 0.05 if (has_t_group and not has_maint) else 0.55
    eff_c = float(obs_c) if obs_c is not None else -999.0
    return {
        "icao": icao,
        "obs_ts": obs_ts,
        "raw_ob": ob_line,
        "temp_c": round(eff_c, 2) if obs_c is not None else None,
        "body_temp_c": body_temp_c,
        "has_t_group": bool(has_t_group and not has_maint),
        "t_group_anomaly": t_group_anomaly,
        "t_group_c": t_group_c if not has_maint else None,
        "synoptic_6h_max_c": synoptic_6h_max_c if not has_maint else None,
        "synoptic_6h_min_c": synoptic_6h_min_c if not has_maint else None,
        "sensor_cushion_c": sensor_cushion_c,
        "verified_floor_c": round(eff_c - sensor_cushion_c, 4) if (obs_c is not None and not has_maint) else -999.0,
        "has_maintenance_indicator": has_maint,
        "has_maintenance_flag": has_maint,
    }


def evaluate_r0_28_usgs_exceeded_count_locks(
    quake_events: Sequence[Mapping[str, Any]],
    usgs_quakes: Sequence[Any],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_quake_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK` (`P0-03`, `P0-12` & `PCL-174` hardened):
      - Counts ONLY `"status" == "reviewed"` USGS FDSN events inside the market's exact UTC window
        and magnitude threshold (`count_reviewed >= K -> YES = $1.00`, `count_reviewed > hi -> NO = $1.00`),
        while retaining legacy `+0.10` mag / `2h` maturity fallback for untagged 2-tuples.
      - Enforces worldwide scope (zero regional tokens) and explicit rulebook `startDate` or exact prose UTC window.
    """
    if not quake_events or not usgs_quakes or not callable(parse_quake_fn):
        return []

    parsed_quakes: List[Tuple[float, float, bool]] = []
    for item in usgs_quakes:
        if isinstance(item, Mapping):
            props = item.get("properties") if isinstance(item.get("properties"), Mapping) else item
            st = str(props.get("status") or "").strip().lower()
            if st != "reviewed":
                continue
            raw_t = _sf(props.get("time_ts", props.get("ts")), -1.0)
            if raw_t > 0.0:
                q_ts = raw_t
            else:
                t_val = _sf(props.get("time"), -1.0)
                if t_val > 1e11:
                    q_ts = t_val / 1000.0
                elif t_val > 0.0:
                    q_ts = t_val
                else:
                    q_ts = parse_iso_ts_r0(props.get("time"))
            q_mag = _sf(props.get("mag", props.get("magnitude")), -1.0)
            if q_ts > 0.0 and q_mag >= 4.5:
                parsed_quakes.append((q_ts, q_mag, True))
        elif isinstance(item, (tuple, list)) and len(item) >= 3:
            st = str(item[2] or "").strip().lower()
            if st != "reviewed":
                continue
            t_val = _sf(item[0], 0.0)
            q_ts = (t_val / 1000.0) if t_val > 1e11 else t_val
            q_mag = _sf(item[1], -1.0)
            if q_ts > 0.0 and q_mag >= 4.5:
                parsed_quakes.append((q_ts, q_mag, True))
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            q_ts = _sf(item[0], 0.0)
            q_mag = _sf(item[1], -1.0)
            if q_ts > 0.0 and q_mag >= 4.5:
                parsed_quakes.append((q_ts, q_mag, False))

    if not parsed_quakes:
        return []

    out: List[Dict[str, Any]] = []
    for ev in quake_events:
        eid = str(ev.get("id") or "")
        etitle = str(ev.get("title") or "")
        etl = etitle.lower()
        if _REGIONAL_QUAKE_BAD_RE.search(etitle):
            continue
        ev_res_src = str(ev.get("resolutionSource") or "").lower()
        ev_has_global_word = ("worldwide" in etl or "globally" in etl or "global" in etl or "usgs.gov" in ev_res_src)
        ev_start = parse_iso_ts_r0(ev.get("startDate"))
        ev_end = parse_iso_ts_r0(ev.get("endDate"))
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                continue
            q_m = str(m.get("question") or "")
            if _REGIONAL_QUAKE_BAD_RE.search(q_m):
                continue
            m_res_src = str(m.get("resolutionSource") or "").lower()
            m_desc_l = str(m.get("description") or "").lower()
            if _REGIONAL_QUAKE_BAD_RE.search(m_desc_l):
                continue
            is_global_scope = (
                ev_has_global_word
                or "worldwide" in q_m.lower()
                or "globally" in q_m.lower()
                or "usgs.gov" in m_res_src
                or "usgs.gov" in m_desc_l
                or str(m.get("_official_source_tag") or "") == "usgs_fdsn"
            )
            if not is_global_scope:
                continue
            combined_q = f"{etitle} {str(m.get('groupItemTitle') or '')} {q_m}".strip()
            pq = parse_quake_fn(combined_q) or parse_quake_fn(f"{etitle} {q_m}") or _parse_binary_single_quake_threshold(combined_q)
            if pq is None:
                continue
            mag_thr, lo_i, hi_i = pq
            if float(mag_thr) < 4.5 - 1e-6:
                continue
            m_end = parse_iso_ts_r0(m.get("endDate")) or ev_end
            if m_end <= 0.0:
                continue
            m_start_explicit = parse_iso_ts_r0(m.get("startDate")) or ev_start
            txt_start_ts = _extract_quake_text_utc_start_ts(f"{etitle} {q_m}", m_end, float(now_ts))
            if m_start_explicit > 0.0 and txt_start_ts > 0.0 and max(m_start_explicit, txt_start_ts) < m_end:
                win_start_ts = max(m_start_explicit, txt_start_ts)
            elif m_start_explicit > 0.0:
                win_start_ts = m_start_explicit
            elif txt_start_ts > 0.0:
                win_start_ts = txt_start_ts
            else:
                continue
            if m_end <= win_start_ts:
                continue

            strict_cnt = 0
            upper_reviewed_ts = min(float(now_ts), m_end)
            legacy_start = max(win_start_ts, float(now_ts) - 14.0 * 86400.0) + 600.0
            legacy_cut = min(float(now_ts) - 7200.0, m_end - 600.0)
            for q_ts, q_mag, is_rev in parsed_quakes:
                if is_rev:
                    if win_start_ts <= q_ts <= upper_reviewed_ts and q_mag >= float(mag_thr) - 1e-9:
                        strict_cnt += 1
                else:
                    if legacy_cut > legacy_start and legacy_start <= q_ts <= legacy_cut and q_mag >= float(mag_thr) + 0.10 - 1e-9:
                        strict_cnt += 1

            side = ""
            if hi_i is not None and strict_cnt > int(hi_i):
                side = "NO"
            elif hi_i is None and lo_i is not None and int(lo_i) > 0 and strict_cnt >= int(lo_i):
                side = "YES"
            if not side:
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            tok = yt if side == "YES" else nt
            if not tok or tok not in books:
                continue
            fkey = f"R0_USGS_LCK:{eid or m.get('id')}"
            hr = headroom_fn(fkey) if callable(headroom_fn) else None
            cand = evaluate_r0_deterministic_single_leg_lock(
                track_id="R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK",
                sub_engine="USGS_EXCEEDED_COUNT_FLOOR_LOCK",
                market=m, event_id=eid, cluster_id=fkey, factor_key=fkey,
                side=side, token_id=tok, book=books[tok], category="culture",
                now_ts=now_ts, nav_usd=nav_usd, factor_headroom_usd=hr,
                max_taker_eff_px=0.995, max_maker_px=0.995, min_edge_bps=50.0,
                extra_fields={"strict_quake_count": strict_cnt, "mag_threshold": float(mag_thr)},
            )
            if cand:
                out.append(cand)
    return out


def evaluate_r0_29_xtracker_exceeded_count_locks(
    events: Sequence[Mapping[str, Any]],
    xtracker_windows: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    match_xtracker_fn: Any,
    parse_count_bounds_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK` (`P0-13` & `PCL-174` hardened):
      - Matches active Polymarket Elon/social post-count events to exact monotonic XTracker windows.
      - Uses exact `verified_count` (`verified_count >= K -> NO = $1.00` on `< K` and `YES = $1.00` on `>= K`)
        when present, falling back to conservative deletion-buffered `current_count` on open unverified windows.
    """
    if not events or not xtracker_windows or not callable(match_xtracker_fn) or not callable(parse_count_bounds_fn):
        return []
    out: List[Dict[str, Any]] = []
    for ev in events:
        eid = str(ev.get("id") or "")
        etitle = str(ev.get("title") or "")
        ev_subj = _xtracker_explicit_subject(etitle)
        if not ev_subj:
            continue
        ev_end = parse_iso_ts_r0(ev.get("endDate"))
        xw = match_xtracker_fn(etitle, ev_end, xtracker_windows)
        if not isinstance(xw, Mapping):
            continue
        xw_subj = _xtracker_explicit_subject(f"{xw.get('handle') or ''} {xw.get('title') or ''}")
        if xw_subj != ev_subj:
            continue
        ver_raw = xw.get("verified_count", xw.get("verified_floor_count"))
        if ver_raw is not None and not isinstance(ver_raw, bool):
            c_obs = int(_sf(ver_raw, -1))
            if c_obs < 1:
                continue
            c_safe = c_obs
        else:
            c_obs = int(_sf(xw.get("current_count", xw.get("count")), -1))
            if c_obs < 4:
                continue
            xw_end = _sf(xw.get("end_ts"), parse_iso_ts_r0(xw.get("endDate")))
            if 0.0 < xw_end <= float(now_ts):
                c_safe = c_obs
            else:
                del_buf = max(3, int(math.ceil(0.03 * c_obs)))
                c_safe = c_obs - del_buf
        ev_res_l = str(ev.get("resolutionSource") or "").lower()
        ev_desc_l = str(ev.get("description") or "").lower()
        fkey = f"R0_XTRK:{eid}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                continue
            m_res_l = str(m.get("resolutionSource") or "").strip().lower()
            m_desc_l = str(m.get("description") or "").lower()
            if m_res_l and _NON_SOCIAL_RES_SRC_RE.search(m_res_l):
                continue
            has_xtracker_tag = (
                "xtracker" in m_res_l
                or "xtracker" in ev_res_l
                or "xtracker" in m_desc_l
                or "xtracker" in ev_desc_l
                or str(m.get("_official_source_tag") or "") == "xtracker"
                or not m_res_l
                or "x.com" in m_res_l
                or "twitter.com" in m_res_l
                or "truthsocial.com" in m_res_l
            )
            if not has_xtracker_tag:
                continue
            gt_raw = str(m.get("groupItemTitle") or "").strip()
            raw_lbl = gt_raw if gt_raw else str(m.get("question") or "")
            cleaned_lbl = re.sub(r"\b20\d{2}\b", " ", _XTRACKER_DATE_STRIP_RE.sub(" ", raw_lbl))
            b_rng = parse_count_bounds_fn(cleaned_lbl)
            if b_rng is None and gt_raw:
                q_cleaned = re.sub(r"\b20\d{2}\b", " ", _XTRACKER_DATE_STRIP_RE.sub(" ", str(m.get("question") or "")))
                b_rng = parse_count_bounds_fn(q_cleaned)
            if b_rng is None:
                continue
            lo_i, hi_i = b_rng
            side = ""
            if hi_i is not None and c_safe > int(hi_i):
                side = "NO"
            elif hi_i is None and lo_i is not None and int(lo_i) > 0 and c_safe >= int(lo_i):
                side = "YES"
            if not side:
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            tok = yt if side == "YES" else nt
            if not tok or tok not in books:
                continue
            cand = evaluate_r0_deterministic_single_leg_lock(
                track_id="R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK",
                sub_engine="XTRACKER_EXCEEDED_FLOOR_LOCK",
                market=m, event_id=eid, cluster_id=fkey, factor_key=fkey,
                side=side, token_id=tok, book=books[tok], category="mentions",
                now_ts=now_ts, nav_usd=nav_usd, factor_headroom_usd=hr,
                max_taker_eff_px=0.995, max_maker_px=0.995, min_edge_bps=50.0,
                extra_fields={"observed_count": c_obs, "safe_floor_count": c_safe},
            )
            if cand:
                out.append(cand)
    return out


def evaluate_r0_30_metar_strict_exceeded_locks(
    weather_markets: Sequence[Mapping[str, Any]],
    metar_obs: Mapping[str, Mapping[str, Mapping[str, Any]]],
    stations_map: Mapping[str, Any],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_temp_tails_c_fn: Any,
    extract_date_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK` (`D-001`, `D-006` & `PCL-174` hardened):
      - Pure-R0 physical monotonicity lock (`T_max >= T_obs_max` at ANY local hour — zero cooling model!).
      - `D-001`: `KMIA` (`6707502`/`6707503`), `Miami`, `HKO`, and `umaResolutionStatus == "disputed"` hard-blocked.
      - `D-006`: Vetoes any observation/day with FMH-1 `$` maintenance indicator (`has_maintenance_flag` /
        `has_maintenance_indicator` / `$` in `raw_ob`), uses exact tenth-degree `T`-group remarks (`0.05°C` cushion)
        when verified, and enforces mandatory `±0.55°C` rounding cushion whenever `T`-group is absent.
    """
    if not weather_markets or not metar_obs or not callable(parse_temp_tails_c_fn):
        return []
    out: List[Dict[str, Any]] = []
    seen_mids: Set[str] = set()

    for m in weather_markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m, block_weather_kmia=True):
            continue
        mid = str(m.get("id") or "")
        if mid in seen_mids:
            continue
        q = str(m.get("question") or "")
        ql = q.lower()
        if "lowest" in ql or "low temperature" in ql or not ("temperature" in ql or "°f" in ql or "°c" in ql):
            continue
        res_src = str(m.get("resolutionSource") or "").strip()
        if "hko.gov.hk" in res_src.lower() or "hong kong" in ql:
            continue
        m_icao = re.search(
            r"(?:aviationweather\.gov/api/data/metar\?ids=|tgftp\.nws\.noaa\.gov/data/observations/metar/stations/)([A-Z0-9]{4})\b",
            res_src,
            re.I,
        )
        st_code = m_icao.group(1).upper() if m_icao else str(m.get("_metar_icao") or "").strip().upper()
        if not st_code or st_code in ("KMIA", "HKO") or st_code not in stations_map:
            continue
        d_ymd = extract_date_fn(q, str(m.get("endDate") or ""), ref_ts=now_ts) if callable(extract_date_fn) else ""
        if not d_ymd:
            continue
        obs_day = (metar_obs.get(st_code) or {}).get(d_ymd)
        if not isinstance(obs_day, Mapping):
            continue
        # P0-14 / D-006: Fail closed if maintenance indicator key is missing OR True on either schema key, or `$` in raw_ob!
        if "has_maintenance_flag" not in obs_day and "has_maintenance_indicator" not in obs_day:
            continue
        if bool(obs_day.get("has_maintenance_flag", False)) or bool(obs_day.get("has_maintenance_indicator", False)):
            continue
        raw_ob_s = str(obs_day.get("raw_ob") or obs_day.get("rawOb") or "")
        if "$" in raw_ob_s:
            continue
        has_t_grp = bool(obs_day.get("has_t_group", False))
        is_tgftp = str(obs_day.get("source") or "").strip().lower() in ("tgftp", "tgftp_merged")
        obs_cnt = int(_sf(obs_day.get("obs_count"), 1 if is_tgftp else 0))
        if (not is_tgftp and not has_t_grp and obs_cnt < 2) or obs_cnt < 1:
            continue
        loc_h = _sf(obs_day.get("local_hour"), -1.0)
        min_loc_h = 0.25 if (is_tgftp or has_t_grp) else 1.0
        if not (min_loc_h <= loc_h <= 24.0):
            continue
        obs_max_c = _sf(obs_day.get("max_c"), _sf(obs_day.get("temp_c"), -999.0))
        tg_floor_c = -999.0
        tg_raw_c = -999.0
        if has_t_grp and obs_day.get("t_group_max_c", obs_day.get("t_group_c")) is not None:
            tg_raw_c = _sf(obs_day.get("t_group_max_c", obs_day.get("t_group_c")), -999.0)
            if tg_raw_c > -90.0:
                tg_floor_c = tg_raw_c - 0.05
        body_floor_c = -999.0
        body_raw_c = -999.0
        if obs_cnt >= 2 and _sf(obs_day.get("second_max_c"), -999.0) > -90.0:
            body_raw_c = min(obs_max_c, _sf(obs_day.get("second_max_c"), -999.0))
        elif not is_tgftp and obs_cnt >= 2:
            corroborated_c = _sf(obs_day.get("second_max_c"), _sf(obs_day.get("latest_c"), -999.0))
            body_raw_c = min(obs_max_c, corroborated_c)
        elif is_tgftp and not has_t_grp:
            body_raw_c = obs_max_c
        if body_raw_c > -90.0:
            body_floor_c = body_raw_c - 0.55  # D-006 mandatory ±0.55°C unverified cushion on integer body peaks
        verified_floor_c = max(tg_floor_c, body_floor_c)
        if verified_floor_c <= -90.0:
            continue
        used_tg = bool(tg_floor_c >= body_floor_c and tg_floor_c > -90.0)
        sensor_cushion_c = 0.05 if used_tg else 0.55
        eff_raw_c = tg_raw_c if used_tg else body_raw_c
        pt = parse_temp_tails_c_fn(q)
        if pt is None:
            continue
        lo_c, hi_c, _is_lt, is_ut = pt
        is_f_q = bool(re.search(r"°\s*f\b|\b-?\d{1,3}\s*f\b", ql)) and ("°c" not in ql)
        half_bin_plus_safety_c = 0.38 if is_f_q else 0.70
        side = ""
        if is_ut and verified_floor_c >= float(lo_c) + half_bin_plus_safety_c - 1e-9:
            side = "YES"
        elif (not is_ut) and verified_floor_c >= float(hi_c) + half_bin_plus_safety_c - 1e-9:
            side = "NO"
        if not side:
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        tok = yt if side == "YES" else nt
        if not tok or tok not in books:
            continue
        seen_mids.add(mid)
        eid = str(m.get("_event_id") or mid)
        fkey = f"R0_METAR:{st_code}:{d_ymd}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        cand = evaluate_r0_deterministic_single_leg_lock(
            track_id="R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK",
            sub_engine="METAR_ROUNDING_PROOF_EXCEEDED_LOCK",
            market=m, event_id=eid, cluster_id=fkey, factor_key=fkey,
            side=side, token_id=tok, book=books[tok], category="weather",
            now_ts=now_ts, nav_usd=nav_usd, factor_headroom_usd=hr,
            max_taker_eff_px=0.995, max_maker_px=0.995, min_edge_bps=50.0,
            extra_fields={
                "station": st_code,
                "obs_max_c": round(max(obs_max_c, eff_raw_c), 2),
                "has_t_group": has_t_grp,
                "sensor_cushion_c": sensor_cushion_c,
                "verified_floor_c": round(verified_floor_c, 3),
            },
        )
        if cand:
            out.append(cand)
    return out


def evaluate_r0_31_official_final_scoreboard_bonds(
    espn_games: Sequence[Mapping[str, Any]],
    sport_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    match_game_fn: Any,
    resolve_pol_fn: Any,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND`:
    Captures post-FINAL official ESPN completed games (`game_state == "FINAL"`, `>= 3.5h` after kickoff,
    score margin `>= 2` points/goals from threshold, 2-way non-tie leagues, `uma != disputed`).
    """
    if not espn_games or not sport_events:
        return []
    out: List[Dict[str, Any]] = []
    seen_mids: Set[str] = set()

    for g in espn_games:
        if str(g.get("game_state") or "").upper() != "FINAL" or bool(g.get("three_way")):
            continue
        lg = str(g.get("league") or "").upper()
        if lg not in ("NBA", "NFL", "NHL", "MLB", "NCAAB", "CFB"):
            continue
        gs_ts = _sf(g.get("start_ts"), 0.0)
        if gs_ts <= 0.0 or (now_ts - gs_ts) < 3.5 * 3600.0 or (now_ts - gs_ts) > 36.0 * 3600.0:
            continue
        if g.get("home_score") is None or g.get("away_score") is None:
            continue
        hs, as_ = int(g["home_score"]), int(g["away_score"])
        if abs(hs - as_) < 2:
            continue  # Require >= 2 pt/goal margin against single-point stat correction!

        h_norm_g = _norm_team(str(g.get("home_short") or ""))
        a_norm_g = _norm_team(str(g.get("away_short") or ""))
        h_full_g = _norm_team(str(g.get("home_name") or ""))
        a_full_g = _norm_team(str(g.get("away_name") or ""))
        for ev in sport_events:
            if not match_game_fn(str(ev.get("title") or ""), g):
                continue
            eid = str(ev.get("id") or "")
            for m in (ev.get("markets") or []):
                if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                    continue
                mid = str(m.get("id") or "")
                if mid in seen_mids:
                    continue
                q = str(m.get("question") or "").strip()
                if _SUBPERIOD_BAD_RE.search(q) or _SPORTS_PROP_BAD_RE.search(q):
                    continue
                # P0-15: Require explicit `gameStartTime` within 45m of ESPN kickoff (blocks doubleheaders 100%)!
                pm_gs = parse_iso_ts_r0(m.get("gameStartTime"))
                if pm_gs <= 0.0 or abs(pm_gs - gs_ts) > 2700.0:
                    continue
                smt = str(m.get("sportsMarketType") or "").strip().lower()
                outs = [str(x).strip() for x in parse_json_list_fn(m.get("outcomes"))]
                yt, nt = extract_tokens_fn(m)
                if len(outs) != 2 or not yt or not nt:
                    continue

                win_side = ""
                if (
                    smt == "moneyline"
                    and " vs" in q.lower()
                    and "o/u" not in q.lower()
                    and "spread" not in q.lower()
                    and outs[0].lower() not in ("yes", "no", "over", "under")
                ):
                    pol = resolve_pol_fn(
                        outcomes=outs, question=q,
                        home_short=str(g.get("home_short") or ""), home_name=str(g.get("home_name") or ""),
                        away_short=str(g.get("away_short") or ""), away_name=str(g.get("away_name") or ""),
                        p_home=0.80, p_away=0.20,
                        home_aliases=g.get("home_aliases"), away_aliases=g.get("away_aliases"),
                        three_way=False,
                    )
                    if pol is not None:
                        out0_is_home = pol[0] > 0.5
                        home_won = hs > as_
                        win_side = "YES" if (out0_is_home == home_won) else "NO"
                elif smt == "totals" and lg != "MLB" and outs[0].lower() == "over" and outs[1].lower() == "under":
                    if ":" in q and not q.lower().startswith(("totals:", "total:", "over/under:")):
                        continue
                    qn_tot = f" {_norm_team(q)} "
                    if any(tn and f" {tn} " in qn_tot for tn in (h_norm_g, a_norm_g, h_full_g, a_full_g)):
                        continue
                    if "points" in qn_tot and not q.lower().startswith(("total points", "totals:")):
                        continue
                    mt = _TOTAL_Q_RE.search(q)
                    if mt:
                        ln = _sf(mt.group(1), 0.0)
                        tot_pts = hs + as_
                        if _is_half_hook(ln) and abs(tot_pts - ln) >= 2.0:
                            win_side = "YES" if tot_pts > ln else "NO"

                if not win_side:
                    continue
                tok = yt if win_side == "YES" else nt
                if tok not in books:
                    continue
                seen_mids.add(mid)
                fkey = f"R0_FINAL:{lg}:{g.get('event_id') or eid}"
                hr = headroom_fn(fkey) if callable(headroom_fn) else None
                cand = evaluate_r0_deterministic_single_leg_lock(
                    track_id="R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
                    sub_engine="ESPN_POST_FINAL_SCORE_BOND",
                    market=m, event_id=eid, cluster_id=fkey, factor_key=fkey,
                    side=win_side, token_id=tok, book=books[tok], category="sports",
                    now_ts=now_ts, nav_usd=nav_usd, factor_headroom_usd=hr,
                    max_taker_eff_px=0.995, max_maker_px=0.995, min_edge_bps=50.0,
                    extra_fields={"league": lg, "final_score": f"{hs}-{as_}"},
                )
                if cand:
                    out.append(cand)
    return out


_CONTEXT_DEPENDENT_DUP_BAD_RE = re.compile(
    r"\b(?:the\s+match|the\s+game|the\s+fight|the\s+bout|the\s+series|both\s+teams|overtime|"
    r"this\s+match|this\s+game|he\s+|she\s+|his\s+|her\s+|they\s+)\b",
    re.I,
)


def evaluate_r0_32_cross_event_duplicate_parity(
    markets: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_json_list_fn: Any = None,
    extract_tokens_fn: Any = None,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_32_EXACT_CROSS_EVENT_DUPLICATE_PARITY_BOX` (`P0-16` hardened):
    Pairs distinct `conditionId` Yes/No binary markets across distinct events with identical
    sign/symbol-preserving question text (`len < 178`), non-context-dependent subject,
    identical explicit resolution oracle, identical description hash (when present), and `|end_ts_1 - end_ts_2| <= 60s`.
    """
    by_norm_q: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    seen_mids: Set[str] = set()

    for m in markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        mid = str(m.get("id") or "")
        cid = str(m.get("conditionId") or "")
        if not mid or not cid or mid in seen_mids:
            continue
        q = str(m.get("question") or "").strip()
        if len(q) < 20 or len(q) >= 178:
            continue
        ql = q.lower()
        if not ql.startswith(("will ", "does ", "is ", "has ", "did ")) or _CONTEXT_DEPENDENT_DUP_BAD_RE.search(q):
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        end_ts = parse_iso_ts_r0(m.get("endDate"))
        tte_d = (end_ts - now_ts) / 86400.0 if end_ts > now_ts else 0.0
        if not (0.05 <= tte_d <= 45.0):
            continue
        orc = extract_r0_oracle_tag(m, "")
        if orc == "GENERIC" or orc.startswith("EVENT:"):
            continue
        seen_mids.add(mid)
        # Preserve +, -, <, >, <=, >=, $, %, . so signs and inequalities NEVER collide (`P0-16`)!
        norm_q = " ".join(re.sub(r"[^a-z0-9$%.+\-<>≤≥]+", " ", ql).split())
        desc_raw = " ".join(str(m.get("description") or "").lower().split())
        desc_hash = str(m.get("_desc_hash") or (hashlib.sha256(desc_raw.encode("utf-8")).hexdigest()[:16] if desc_raw else ""))
        by_norm_q.setdefault((norm_q, orc), []).append({
            "m": m, "mid": mid, "cid": cid, "eid": str(m.get("_event_id") or mid),
            "q": q, "desc_hash": desc_hash, "end_ts": end_ts, "tte_days": tte_d,
            "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
            "ov": infer_r0_order_version(m),
        })

    results: List[Dict[str, Any]] = []
    for (_nq, _orc), grp in by_norm_q.items():
        if len(grp) < 2:
            continue
        best: Optional[Dict[str, Any]] = None
        for i in range(len(grp)):
            for j in range(i + 1, len(grp)):
                a, b = grp[i], grp[j]
                if a["cid"] == b["cid"] or abs(a["end_ts"] - b["end_ts"]) > 60.0:
                    continue
                if (a["desc_hash"] or b["desc_hash"]) and a["desc_hash"] != b["desc_hash"]:
                    continue
                fk = f"R0_DUP:{min(a['mid'], b['mid'])}:{max(a['mid'], b['mid'])}"
                hr = headroom_fn(fk) if callable(headroom_fn) else None
                for sa, sb in (("YES", "NO"), ("NO", "YES")):
                    legs = [
                        {
                            "market_id": a["mid"], "condition_id": a["cid"], "event_id": a["eid"],
                            "question": a["q"], "side": sa,
                            "token_id": a["yt"] if sa == "YES" else a["nt"],
                            "book": a["yb"] if sa == "YES" else a["nb"],
                            "fees_enabled": a["m"].get("feesEnabled"), "fee_type": a["m"].get("feeType"), "fee_schedule": a["m"].get("feeSchedule") or a["m"].get("fee_schedule"),
                            "category": "politics", "neg_risk": bool(a["m"].get("negRisk", False)),
                            "order_version": a["ov"], "end_ts": a["end_ts"], "tte_days": a["tte_days"],
                        },
                        {
                            "market_id": b["mid"], "condition_id": b["cid"], "event_id": b["eid"],
                            "question": b["q"], "side": sb,
                            "token_id": b["yt"] if sb == "YES" else b["nt"],
                            "book": b["yb"] if sb == "YES" else b["nb"],
                            "fees_enabled": b["m"].get("feesEnabled"), "fee_type": b["m"].get("feeType"), "fee_schedule": b["m"].get("feeSchedule") or b["m"].get("fee_schedule"),
                            "category": "politics", "neg_risk": bool(b["m"].get("negRisk", False)),
                            "order_version": b["ov"], "end_ts": b["end_ts"], "tte_days": b["tte_days"],
                        },
                    ]
                    c32 = evaluate_r0_multi_leg_box(
                        track_id="R0_32_EXACT_CROSS_EVENT_DUPLICATE_PARITY_BOX",
                        sub_engine="EXACT_PROPOSITION_DUPLICATE_BOX",
                        cluster_id=fk, factor_key=fk, event_id=a["eid"],
                        legs_spec=legs, nav_usd=nav_usd, factor_headroom_usd=hr,
                    )
                    if _r0_better(c32, best):
                        best = c32
        if best is not None:
            results.append(best)
    return results


# ---------------------------------------------------------------------------
# PCL-091 Wave-7 Pure-R0 Tracks (`R0_33`, `R0_34`, `R0_35`)
# ---------------------------------------------------------------------------

_TENNIS_BAD_SUBMKT_RE = re.compile(
    r"\b(?:games?|aces?|breaks?|double\s+faults?|tiebreak|tie-break|set\s*[1-5]|"
    r"first\s+set|second\s+set|third\s+set|1st\s+set|2nd\s+set|3rd\s+set|"
    r"exact\s+score|doubles?|mixed|exhibition|points?)\b",
    re.IGNORECASE,
)
_TENNIS_BO5_EXPLICIT_RE = re.compile(r"\b(?:bo5|best\s+of\s+5)\b", re.IGNORECASE)
_TENNIS_BO3_EXPLICIT_RE = re.compile(r"\b(?:bo3|best\s+of\s+3|wta|women'?s?|ladies|challenger)\b", re.IGNORECASE)
_TENNIS_GRAND_SLAM_RE = re.compile(
    r"\b(?:australian\s+open|french\s+open|roland\s+garros|wimbledon|us\s+open)\b",
    re.IGNORECASE,
)
_TENNIS_SET_HC_RE = re.compile(
    r"(?:set\s+(?:handicap|spread)|handicap|spread)\s*:\s*(.+?)\s*\(([+-]?\d+(?:\.\d+)?)\)",
    re.IGNORECASE,
)
_TENNIS_SET_HC_ALT_RE = re.compile(
    r"^\s*(.+?)\s*\(([+-]?\d+(?:\.\d+)?)\s*(?:sets?)?\)\s*(?:vs\.?|v\.?)\s*",
    re.IGNORECASE,
)
_SOCCER_NON_90M_BAD_RE = re.compile(
    r"\b(?:advance|qualify|next\s+round|lift\s+the\s+trophy|extra\s+time|penalt(?:y|ies)|aggregate|to\s+progress)\b",
    re.IGNORECASE,
)
_PROP_NON_FULL_BAD_RE = re.compile(
    r"\b(?:1st\s+quarter|2nd\s+quarter|3rd\s+quarter|4th\s+quarter|[1-4]q|quarter|"
    r"1st\s+half|2nd\s+half|first\s+half|second\s+half|1h|2h|1st\s+period|period|"
    r"first\s+\d+|first\s+basket|first\s+td|first\s+touchdown|double[\s-]double|"
    r"triple[\s-]double|combo|pra|pts\s*\+|reb\s*\+|ast\s*\+|season|series|"
    r"average|avg|most|leader|exact|odd|even|alt\s+combo)\b",
    re.IGNORECASE,
)
_PROP_PLUS_RE = re.compile(r"\b(\d+)\s*\+\s*", re.IGNORECASE)
_PROP_AT_LEAST_RE = re.compile(r"\bat\s+least\s+(\d+)\b", re.IGNORECASE)
_RETIRE_WORD_RE = re.compile(r"\b(?:retir(?:e|ed|ement|es)|walkover)\b", re.IGNORECASE)
_RETIRE_VOID_RE = re.compile(r"\b(?:void(?:ed)?|refund(?:ed)?|cancel(?:ed|led)?|50[\s/\-]+50|resolved\s+50)\b", re.IGNORECASE)


def _is_over_under_outcomes(outs: Sequence[str]) -> bool:
    """Accepts exact `['Over', 'Under']` as well as Gamma line-suffixed `['Over 2.5', 'Under 2.5']`."""
    if len(outs) != 2:
        return False
    o0 = str(outs[0] or "").strip().lower()
    o1 = str(outs[1] or "").strip().lower()
    return bool(
        (o0 == "over" or re.match(r"^over\s+\d+(?:\.\d+)?$", o0))
        and (o1 == "under" or re.match(r"^under\s+\d+(?:\.\d+)?$", o1))
    )


def _tennis_player_tokens(name: str) -> List[str]:
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", str(name or "").lower())
    return [t for t in cleaned.split() if t and t not in ("jr", "sr", "ii", "iii")]


def _tennis_player_eq(a: str, b: str) -> bool:
    """Fail-closed tennis player name match requiring exact surname AND compatible first name/initial."""
    if "/" in str(a) or "/" in str(b):
        return False
    ta = _tennis_player_tokens(a)
    tb = _tennis_player_tokens(b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    # Exact last name required (len >= 2)
    if len(ta[-1]) < 2 or ta[-1] != tb[-1]:
        return False
    if len(ta) == 1 or len(tb) == 1:
        # Surname-only allowed only when unambiguous caller confirms other player differs
        return True
    fa, fb = ta[0], tb[0]
    if fa[0] != fb[0]:
        return False
    if len(fa) == 1 or len(fb) == 1:
        return True
    return fa == fb or fa.startswith(fb) or fb.startswith(fa)


def _classify_tennis_retirement_rule(m: Mapping[str, Any]) -> Optional[str]:
    """
    Classifies ONLY the mid-match `retire/retirement` sentence(s) of a tennis market (never pre-match
    `walkover` or `canceled` 50-50 sentences!) into `'VOID_50_50'` or `'ADVANCE_WINS'`, honoring
    slimmed `_retire_rule` metadata when `description` was stripped.
    """
    slim_tag = str(m.get("_retire_rule") or "").strip().upper()
    if slim_tag in ("VOID_50_50", "ADVANCE_WINS"):
        return slim_tag
    desc = str(m.get("description") or "").strip()
    if not desc:
        return None
    for sent in re.split(r"(?<=[.!?])\s+|\n+", desc):
        sl = sent.lower()
        if not re.search(r"\bretir(?:e|ed|ement|es)\b", sl):
            continue
        if _RETIRE_VOID_RE.search(sent) or re.search(r"\b(?:unequivocally|unconditionally)\s+determined\b", sl):
            return "VOID_50_50"
        if re.search(r"\b(?:advanc(?:e|es|ing)|winner|wins)\b", sl):
            return "ADVANCE_WINS"
    return None


def _tennis_retirement_rules_compatible(m_a: Mapping[str, Any], m_b: Mapping[str, Any], *, require_explicit: bool = False) -> bool:
    """Rejects tennis box legs when retirement settlement rules conflict (or are missing when `require_explicit=True`)."""
    ra = _classify_tennis_retirement_rule(m_a)
    rb = _classify_tennis_retirement_rule(m_b)
    if require_explicit and (ra is None or rb is None):
        return False
    if "ADVANCE_WINS" in (ra, rb) and ra != rb:
        return False
    if ra is not None and rb is not None and ra != rb:
        return False
    return True


def evaluate_r0_33_tennis_set_dominance_boxes(
    tennis_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE` (PCL-091, Pregame `>= 180s`):
      - `Player A -1.5 sets` (and `-2.5 sets` in Bo5) subset `Player A Match Winner`:
          `YES(A Match) + NO(A -1.5) >= $1.00` (`$2.00` on `2-1` in Bo3 / `3-2` in Bo5!).
      - `Player A +1.5 sets` complement `B -1.5` subset `Player B Match Winner`:
          `YES(B Match) + YES(A +1.5) >= $1.00` (`$2.00` on `B` winning `2-1`!).
      - Bo5 ladder dominance: `A -2.5 sets` subset `A -1.5 sets` -> `YES(A -1.5) + NO(A -2.5) >= $1.00`.
      - Confirmed Bo3 disjoint sweep: `A -1.5 sets (2-0)` cap `Over 2.5 sets` == empty -> `NO(A -1.5) + NO(O2.5) >= $1.00`.
      - Bo5 disjoint sweep: `A -2.5 sets (3-0)` cap `Over 3.5 sets` == empty -> `NO(A -2.5) + NO(O3.5) >= $1.00`.
    """
    results: List[Dict[str, Any]] = []
    for ev in tennis_events:
        if not isinstance(ev, Mapping) or bool(ev.get("_is_inplay", False)):
            continue
        eid = str(ev.get("id") or "").strip()
        title = str(ev.get("title") or "").strip()
        tl = title.lower()
        if not eid or "doubles" in tl or "mixed" in tl or "/" in title:
            continue
        raw_mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
        if len(raw_mkts) < 2:
            continue

        is_bo5_explicit = bool(_TENNIS_BO5_EXPLICIT_RE.search(title))
        is_bo3_explicit = bool(_TENNIS_BO3_EXPLICIT_RE.search(title))
        is_gs_men_possible = bool(_TENNIS_GRAND_SLAM_RE.search(title)) and not is_bo3_explicit
        is_safe_bo3 = (not is_bo5_explicit) and (not is_gs_men_possible)

        gs_ts = 0.0
        for m in raw_mkts:
            gs = parse_iso_ts_r0(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            if gs > 0.0:
                gs_ts = gs if gs_ts <= 0.0 else min(gs_ts, gs)
        if gs_ts <= 0.0 or (gs_ts - float(now_ts)) < 180.0:
            continue

        match_ml: Optional[Dict[str, Any]] = None
        set_spreads: List[Dict[str, Any]] = []
        set_totals: Dict[float, Dict[str, Any]] = {}

        for m in raw_mkts:
            if not is_clean_r0_market(m):
                continue
            q = str(m.get("question") or "").strip()
            ql = q.lower()
            outs = [str(x).strip() for x in parse_json_list_fn(m.get("outcomes"))]
            if len(outs) != 2 or "/" in outs[0] or "/" in outs[1]:
                continue
            yt, nt = extract_tokens_fn(m)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            ov = infer_r0_order_version(m)
            end_ts = parse_iso_ts_r0(m.get("endDate")) or (gs_ts + 4.0 * 3600.0)
            smt = str(m.get("sportsMarketType") or "").strip().lower()

            if smt == "moneyline" and not _TENNIS_BAD_SUBMKT_RE.search(q) and outs[0].lower() not in ("yes", "no", "over", "under"):
                match_ml = {
                    "m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""),
                    "q": q, "outs": outs, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
                    "ov": ov, "end_ts": end_ts,
                }
            elif (smt == "tennis_set_handicap" or ("set" in ql and ("handicap" in ql or "spread" in ql))) and not _TENNIS_BAD_SUBMKT_RE.search(q):
                mh = _TENNIS_SET_HC_RE.search(q) or _TENNIS_SET_HC_ALT_RE.search(q)
                if mh:
                    tm_h = mh.group(1).strip()
                    ln_h = _sf(mh.group(2), 0.0)
                    if _is_half_hook(ln_h) and abs(ln_h) in (1.5, 2.5):
                        m_out0 = _tennis_player_eq(tm_h, outs[0])
                        m_out1 = _tennis_player_eq(tm_h, outs[1])
                        if m_out0 and not m_out1:
                            set_spreads.append({
                                "m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""),
                                "q": q, "team": outs[0], "opp": outs[1], "line": ln_h,
                                "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov, "end_ts": end_ts,
                            })
                        elif m_out1 and not m_out0:
                            # Flip line reference to outcomes[0]
                            set_spreads.append({
                                "m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""),
                                "q": q, "team": outs[0], "opp": outs[1], "line": -ln_h,
                                "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov, "end_ts": end_ts,
                            })
                        elif outs[0].lower() == "yes" and outs[1].lower() == "no":
                            set_spreads.append({
                                "m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""),
                                "q": q, "team": tm_h, "opp": "", "line": ln_h,
                                "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt], "ov": ov, "end_ts": end_ts,
                            })
            elif (
                (smt == "tennis_set_totals" or "total sets" in ql or ("sets" in ql and "o/u" in ql))
                and _is_over_under_outcomes(outs)
                and not _TENNIS_BAD_SUBMKT_RE.search(q)
            ):
                mt = re.search(r"\b([234]\.5)\b", ql) or re.search(r"\b([234]\.5)\b", outs[0].lower())
                if mt:
                    ln_t = float(mt.group(1))
                    set_totals[ln_t] = {
                        "m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""),
                        "q": q, "line": ln_t, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
                        "ov": ov, "end_ts": end_ts,
                    }

        if not set_spreads:
            continue
        # If any market explicitly offers +/-2.5 sets or O/U 3.5/4.5, match is Bo5 — never apply Bo3 2.5 disjoint rule!
        if any(abs(s["line"]) >= 2.4 for s in set_spreads) or (3.5 in set_totals) or (4.5 in set_totals):
            is_safe_bo3 = False

        def _tleg(r: Mapping[str, Any], side: str) -> Dict[str, Any]:
            isy = side == "YES"
            tte = max(0.05, (r["end_ts"] - float(now_ts)) / 86400.0)
            return _attach_market_vol24({
                "market_id": r["mid"], "condition_id": r["cid"], "event_id": eid,
                "question": r["q"], "side": side,
                "token_id": r["yt"] if isy else r["nt"],
                "book": r["yb"] if isy else r["nb"],
                "fees_enabled": r["m"].get("feesEnabled"), "fee_type": r["m"].get("feeType"),
                "fee_schedule": r["m"].get("feeSchedule") or r["m"].get("fee_schedule"),
                "category": "sports", "neg_risk": bool(r["m"].get("negRisk", False)),
                "order_version": r["ov"], "end_ts": r["end_ts"], "tte_days": tte,
            }, r["m"])

        fk = f"R0_TENNIS:{eid}"
        hr = headroom_fn(fk) if callable(headroom_fn) else None
        cands_33: List[Dict[str, Any]] = []

        for sp in set_spreads:
            ln = float(sp["line"])
            # PCL-094: Polymarket Tennis `moneyline` resolves mid-match retirement to the advancing player (`$1/$0`)
            # whereas `tennis_set_handicap` resolves mid-match Set-1 retirement `50-50` (`$0.50`), paying `$0.50 < $1.00`!
            # Require explicit, identical retirement rule classification (`require_explicit=True`) before EVER pairing
            # `Match ML` with `Set Handicap` (fail-closed when descriptions conflict or were stripped without parity).
            if match_ml is not None and _tennis_retirement_rules_compatible(match_ml["m"], sp["m"], require_explicit=True):
                a_is_0 = _tennis_player_eq(sp["team"], match_ml["outs"][0])
                a_is_1 = _tennis_player_eq(sp["team"], match_ml["outs"][1])
                if a_is_0 != a_is_1:
                    if sp["opp"]:
                        opp_exp = match_ml["outs"][1] if a_is_0 else match_ml["outs"][0]
                        if not _tennis_player_eq(sp["opp"], opp_exp):
                            continue
                    if ln <= -1.5 + 1e-6:
                        legs_m = [_tleg(match_ml, "YES" if a_is_0 else "NO"), _tleg(sp, "NO")]
                        sub_tag = "TENNIS_MATCH_DOM_SET_HANDICAP"
                    else:
                        legs_m = [_tleg(match_ml, "NO" if a_is_0 else "YES"), _tleg(sp, "YES")]
                        sub_tag = "TENNIS_MATCH_DOM_PLUS_SET_HANDICAP"
                    cand = evaluate_r0_multi_leg_box(
                        track_id="R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
                        sub_engine=sub_tag,
                        cluster_id=fk, factor_key=fk, event_id=eid,
                        legs_spec=legs_m, nav_usd=nav_usd, factor_headroom_usd=hr,
                        game_start_ts=gs_ts, extra_fields={"league": "TENNIS"},
                    )
                    if cand is not None:
                        cands_33.append(cand)

            # Disjoint straight-sets sweep vs Over total sets
            if is_safe_bo3 and abs(ln - (-1.5)) < 1e-6 and 2.5 in set_totals:
                tot25 = set_totals[2.5]
                if _tennis_retirement_rules_compatible(sp["m"], tot25["m"]):
                    cand_d = evaluate_r0_multi_leg_box(
                        track_id="R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
                        sub_engine="TENNIS_BO3_SWEEP_DISJOINT_O25",
                        cluster_id=fk, factor_key=fk, event_id=eid,
                        legs_spec=[_tleg(sp, "NO"), _tleg(tot25, "NO")],
                        nav_usd=nav_usd, factor_headroom_usd=hr,
                        game_start_ts=gs_ts, extra_fields={"league": "TENNIS"},
                    )
                    if cand_d is not None:
                        cands_33.append(cand_d)
            elif abs(ln - (-2.5)) < 1e-6 and 3.5 in set_totals:
                tot35 = set_totals[3.5]
                if _tennis_retirement_rules_compatible(sp["m"], tot35["m"]):
                    cand_d5 = evaluate_r0_multi_leg_box(
                        track_id="R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
                        sub_engine="TENNIS_BO5_SWEEP_DISJOINT_O35",
                        cluster_id=fk, factor_key=fk, event_id=eid,
                        legs_spec=[_tleg(sp, "NO"), _tleg(tot35, "NO")],
                        nav_usd=nav_usd, factor_headroom_usd=hr,
                        game_start_ts=gs_ts, extra_fields={"league": "TENNIS"},
                    )
                    if cand_d5 is not None:
                        cands_33.append(cand_d5)

        # Bo5 same-player set-handicap ladder: A -2.5 subset A -1.5 => YES(A -1.5) + NO(A -2.5) >= $1.00
        for s_lo in set_spreads:
            for s_hi in set_spreads:
                if s_lo["cid"] == s_hi["cid"]:
                    continue
                if abs(s_lo["line"] - (-1.5)) < 1e-6 and abs(s_hi["line"] - (-2.5)) < 1e-6:
                    if _tennis_player_eq(s_lo["team"], s_hi["team"]) and _tennis_retirement_rules_compatible(s_lo["m"], s_hi["m"]):
                        cand_l = evaluate_r0_multi_leg_box(
                            track_id="R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
                            sub_engine="TENNIS_BO5_SET_HANDICAP_LADDER",
                            cluster_id=fk, factor_key=fk, event_id=eid,
                            legs_spec=[_tleg(s_lo, "YES"), _tleg(s_hi, "NO")],
                            nav_usd=nav_usd, factor_headroom_usd=hr,
                            game_start_ts=gs_ts, extra_fields={"league": "TENNIS"},
                        )
                        if cand_l is not None:
                            cands_33.append(cand_l)

        results.extend(select_top_k_r0_rungs(cands_33, max_k=3))
    return results


def evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
    soccer_paired_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX` (PCL-091, Pregame 90m Regulation Only):
      1. Double Chance exact equivalence vs. 1X2 complement:
           * `1X (Home or Draw) <=> NOT(Away Win)` -> `YES(1X)+YES(Away)` & `NO(1X)+NO(Away)`
           * `X2 (Away or Draw) <=> NOT(Home Win)` -> `YES(X2)+YES(Home)` & `NO(X2)+NO(Home)`
           * `12 (Home or Away) <=> NOT(Draw)`     -> `YES(12)+YES(Draw)` & `NO(12)+NO(Draw)`
      2. Clean Sheet exact equivalence vs. opponent Team Total `Over 0.5`:
           * `Team A Clean Sheet <=> NOT(Team B Over 0.5)` -> `YES+YES` & `NO+NO`
      3. Clean Sheet mutual exclusion vs. BTTS:
           * `Team A Clean Sheet` cap `BTTS == YES` == empty -> `NO(BTTS) + NO(A Clean Sheet) >= $1.00`
      4. Match Under `0.5` (`0-0`) inclusion in Clean Sheet:
           * `YES(Match Over 0.5) + YES(A Clean Sheet) >= $1.00`
    """
    results: List[Dict[str, Any]] = []
    for pair in soccer_paired_events:
        if not isinstance(pair, Mapping):
            continue
        eid = str(pair.get("event_id") or pair.get("id") or pair.get("ml_event_id") or "").strip()
        title = str(pair.get("title") or "")
        if not eid or _SUBPERIOD_BAD_RE.search(title) or _SOCCER_NON_90M_BAD_RE.search(title) or _SOCCER_FRIENDLY_BAD_RE.search(title):
            continue
        gs_ts = _sf(pair.get("game_start_ts"), 0.0)
        if gs_ts <= 0.0 or (gs_ts - float(now_ts)) < 180.0:
            continue
        h_team = str(pair.get("home_team") or "").strip()
        a_team = str(pair.get("away_team") or "").strip()
        if not h_team or not a_team or _norm_team(h_team) == _norm_team(a_team):
            continue

        ml_home: Optional[Dict[str, Any]] = None
        ml_away: Optional[Dict[str, Any]] = None
        ml_draw: Optional[Dict[str, Any]] = None
        for m in (pair.get("ml_markets") or []):
            if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                continue
            q = str(m.get("question") or "").strip()
            ql = q.lower()
            if _SUBPERIOD_BAD_RE.search(q) or _SPORTS_PROP_BAD_RE.search(q) or _SOCCER_NON_90M_BAD_RE.search(q):
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            rec = {
                "m": m, "mid": str(m.get("id") or ""), "cid": str(m.get("conditionId") or ""),
                "eid": eid, "q": q, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
                "ov": infer_r0_order_version(m),
                "end_ts": parse_iso_ts_r0(m.get("endDate")) or (gs_ts + 3.0 * 3600.0),
            }
            if re.search(r"\b(?:draw|tie)\b", ql):
                ml_draw = rec
            else:
                ish = _question_subject_matches_team(q, h_team, a_team)
                isa = _question_subject_matches_team(q, a_team, h_team)
                if ish and not isa:
                    ml_home = rec
                elif isa and not ish:
                    ml_away = rec

        dc_rows: Dict[str, Dict[str, Any]] = {}
        cs_home: Optional[Dict[str, Any]] = None
        cs_away: Optional[Dict[str, Any]] = None
        tt_home_05: Optional[Dict[str, Any]] = None
        tt_away_05: Optional[Dict[str, Any]] = None
        btts_row: Optional[Dict[str, Any]] = None
        match_o05: Optional[Dict[str, Any]] = None

        soc_teams_norm = _expand_team_norm_tokens((h_team, a_team))
        _h_toks = _expand_team_norm_tokens((h_team,))
        _a_toks = _expand_team_norm_tokens((a_team,))

        def _soc_has_team(text: str, t_toks: set[str]) -> bool:
            nt_s = f" {_norm_team(text)} "
            return any(len(tok) >= 3 and f" {tok} " in nt_s for tok in t_toks)

        for sm in (pair.get("submarkets") or []):
            if not isinstance(sm, Mapping) or not is_clean_r0_market(sm):
                continue
            q = str(sm.get("question") or "").strip()
            ql = q.lower()
            smt = str(sm.get("sportsMarketType") or "").strip().lower()
            if not q or _SPORTS_PROP_BAD_RE.search(q) or _SOCCER_NON_90M_BAD_RE.search(q):
                continue
            # `_SUBPERIOD_BAD_RE` rejects `"team total"`; allow strictly for full-game `soccer_team_totals`
            q_sub_chk = re.sub(r"\bteam\s+totals?\b", " ", q, flags=re.I) if (smt == "soccer_team_totals" or "team total" in ql) else q
            if _SUBPERIOD_BAD_RE.search(q_sub_chk):
                continue
            outs = [str(x).strip().lower() for x in parse_json_list_fn(sm.get("outcomes"))]
            yt, nt = extract_tokens_fn(sm)
            if len(outs) != 2 or not yt or not nt or yt not in books or nt not in books:
                continue
            sm_eid = str(sm.get("_event_id") or pair.get("more_event_id") or eid)
            rec_s = {
                "m": sm, "mid": str(sm.get("id") or ""), "cid": str(sm.get("conditionId") or ""),
                "eid": sm_eid, "q": q, "yt": yt, "nt": nt, "yb": books[yt], "nb": books[nt],
                "ov": infer_r0_order_version(sm),
                "end_ts": parse_iso_ts_r0(sm.get("endDate")) or (gs_ts + 3.0 * 3600.0),
            }
            if (smt == "both_teams_to_score" or "both teams to score" in ql or bool(re.search(r"\bbtts\b", ql))) and outs == ["yes", "no"]:
                btts_row = rec_s
            elif (smt == "totals" or (("o/u" in ql or "over/under" in ql or "total goals" in ql) and "team" not in ql)) and _is_over_under_outcomes(outs):
                if _is_full_game_match_total_question(q, soc_teams_norm, allow_total_points_prefix=False):
                    mt = _TOTAL_Q_RE.search(q)
                    if mt and abs(_sf(mt.group(1), -1.0) - 0.5) < 1e-6:
                        match_o05 = rec_s
            elif (smt == "soccer_team_totals" or "team total" in ql) and _is_over_under_outcomes(outs):
                mt = _TOTAL_Q_RE.search(q)
                if mt and abs(_sf(mt.group(1), -1.0) - 0.5) < 1e-6:
                    q_head = q.split(":", 1)[0]
                    ish = _soc_has_team(q_head, _h_toks)
                    isa = _soc_has_team(q_head, _a_toks)
                    if ish and not isa:
                        tt_home_05 = rec_s
                    elif isa and not ish:
                        tt_away_05 = rec_s
            elif (smt in ("clean_sheet", "soccer_clean_sheet") or "clean sheet" in ql) and outs == ["yes", "no"]:
                if any(w in ql for w in ("both teams", "either team", "neither")):
                    continue
                q_cs = re.split(r"\bkeep\b|\bclean\s+sheet\b", q, maxsplit=1, flags=re.I)[0]
                ish = _soc_has_team(q_cs, _h_toks)
                isa = _soc_has_team(q_cs, _a_toks)
                if ish and not isa:
                    cs_home = rec_s
                elif isa and not ish:
                    cs_away = rec_s
            elif (smt in ("double_chance", "soccer_double_chance") or "double chance" in ql) and outs == ["yes", "no"]:
                has_draw = bool(re.search(r"\b(?:draw|tie)\b", ql))
                q_body = q.split(":", 1)[1] if ":" in q else q
                ish = _soc_has_team(q_body, _h_toks)
                isa = _soc_has_team(q_body, _a_toks)
                if (ish and not isa and has_draw) or re.search(r"\b1x\b", ql):
                    dc_rows["1X"] = rec_s
                elif (isa and not ish and has_draw) or re.search(r"\bx2\b", ql):
                    dc_rows["X2"] = rec_s
                elif ((ish and isa) or re.search(r"\b12\b", ql)) and not has_draw:
                    dc_rows["12"] = rec_s

        def _sleg(r: Mapping[str, Any], side: str) -> Dict[str, Any]:
            isy = side == "YES"
            tte = max(0.05, (r["end_ts"] - float(now_ts)) / 86400.0)
            return {
                "market_id": r["mid"], "condition_id": r["cid"], "event_id": r["eid"],
                "question": r["q"], "side": side,
                "token_id": r["yt"] if isy else r["nt"],
                "book": r["yb"] if isy else r["nb"],
                "fees_enabled": r["m"].get("feesEnabled"), "fee_type": r["m"].get("feeType"),
                "fee_schedule": r["m"].get("feeSchedule") or r["m"].get("fee_schedule"),
                "category": "sports", "neg_risk": bool(r["m"].get("negRisk", False)),
                "order_version": r["ov"], "end_ts": r["end_ts"], "tte_days": tte,
            }

        fk = f"R0_SOC_DCCS:{eid}"
        hr = headroom_fn(fk) if callable(headroom_fn) else None
        best: Optional[Dict[str, Any]] = None

        def _try_pair(r1: Optional[Dict[str, Any]], s1: str, r2: Optional[Dict[str, Any]], s2: str, sub: str) -> None:
            nonlocal best
            if r1 is None or r2 is None or r1["cid"] == r2["cid"]:
                return
            c = evaluate_r0_multi_leg_box(
                track_id="R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
                sub_engine=sub,
                cluster_id=fk, factor_key=fk, event_id=eid,
                legs_spec=[_sleg(r1, s1), _sleg(r2, s2)],
                nav_usd=nav_usd, factor_headroom_usd=hr,
                game_start_ts=gs_ts, extra_fields={"league": "SOCCER"},
            )
            if _r0_better(c, best):
                best = c

        # 1. Double Chance exact equivalence (`PCL-094` Cancellation/Postponement Parity Hardening):
        # On match cancellation/postponement, 3-way NegRisk `1X2` resolves `Home=NO`, `Away=NO`, `Draw=YES`,
        # whereas 2-way `Double Chance` resolves `50-50` (`$0.50`). Fail closed unless all 3 `1X2` legs exist & `Draw < 0.52`.
        if _has_healthy_three_way_soccer_ml(ml_home, ml_draw, ml_away):
            _try_pair(dc_rows.get("1X"), "NO", ml_away, "NO", "SOCCER_DC_1X_VS_AWAY_PARITY")
            _try_pair(dc_rows.get("X2"), "NO", ml_home, "NO", "SOCCER_DC_X2_VS_HOME_PARITY")
            _try_pair(dc_rows.get("12"), "YES", ml_draw, "YES", "SOCCER_DC_12_VS_DRAW_PARITY")

        # 2. Clean Sheet exact equivalence vs opponent team total Over 0.5 (`B1`: require identical awarded-forfeit rule!)
        if cs_home is not None and tt_away_05 is not None and _soccer_abandon_award_rules_compatible(cs_home["m"], tt_away_05["m"]):
            _try_pair(cs_home, "YES", tt_away_05, "YES", "SOCCER_CS_VS_OPP_O05_PARITY")
            _try_pair(cs_home, "NO", tt_away_05, "NO", "SOCCER_CS_VS_OPP_O05_PARITY")
        if cs_away is not None and tt_home_05 is not None and _soccer_abandon_award_rules_compatible(cs_away["m"], tt_home_05["m"]):
            _try_pair(cs_away, "YES", tt_home_05, "YES", "SOCCER_CS_VS_OPP_O05_PARITY")
            _try_pair(cs_away, "NO", tt_home_05, "NO", "SOCCER_CS_VS_OPP_O05_PARITY")

        # 3. Clean Sheet vs BTTS mutual exclusion (`NO(BTTS) + NO(CS) >= $1.00`; `B1`: require identical awarded-forfeit rule!)
        if btts_row is not None and cs_home is not None and _soccer_abandon_award_rules_compatible(btts_row["m"], cs_home["m"]):
            _try_pair(btts_row, "NO", cs_home, "NO", "SOCCER_BTTS_DISJOINT_CLEAN_SHEET")
        if btts_row is not None and cs_away is not None and _soccer_abandon_award_rules_compatible(btts_row["m"], cs_away["m"]):
            _try_pair(btts_row, "NO", cs_away, "NO", "SOCCER_BTTS_DISJOINT_CLEAN_SHEET")

        # 4. Match Under 0.5 (`0-0`) subset Clean Sheet (`YES(Match O0.5) + YES(CS) >= $1.00`)
        _try_pair(match_o05, "YES", cs_home, "YES", "SOCCER_U05_IMPLIES_CLEAN_SHEET")
        _try_pair(match_o05, "YES", cs_away, "YES", "SOCCER_U05_IMPLIES_CLEAN_SHEET")

        if best is not None:
            results.append(best)
    return results


def evaluate_r0_35_player_prop_monotonicity_boxes(
    prop_markets: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_prop_fn: Any,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX` (PCL-091, Pregame `>= 180s`):
      For the exact same `(league, event_id, player_norm, stat_type, style)` and strict thresholds `L_lo < L_hi`:
        `P(Stat > L_lo) >= P(Stat > L_hi)`  =>  `YES(Stat > L_lo) + NO(Stat > L_hi) >= $1.00`
        (pays `$2.00` middle bonus when `L_lo < Stat <= L_hi`!).
      Never mixes sub-period props, combo stats (`PRA`), or `OU` vs `N+` conventions with differing DNP rules.
    """
    by_ladder: Dict[Tuple[str, str, str, str, str], List[Dict[str, Any]]] = {}
    seen_cids: set[str] = set()
    for m in prop_markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        cid = str(m.get("conditionId") or "").strip()
        mid = str(m.get("id") or "").strip()
        if not mid or not cid or cid in seen_cids:
            continue
        q = str(m.get("question") or "").strip()
        if not q or _PROP_NON_FULL_BAD_RE.search(q):
            continue
        gs_ts = parse_iso_ts_r0(m.get("gameStartTime"))
        if gs_ts <= 0.0 or (gs_ts - float(now_ts)) < 180.0:
            continue
        outs = [str(x).strip().lower() for x in parse_json_list_fn(m.get("outcomes"))]
        if len(outs) != 2 or not (
            (outs[0] == "over" and outs[1] == "under")
            or (outs[0] == "yes" and outs[1] == "no")
        ):
            continue
        smt = str(m.get("sportsMarketType") or "").strip().lower()
        parsed = parse_prop_fn(q, smt) if callable(parse_prop_fn) else None
        if parsed is None:
            continue
        p_norm, st_type, ln = str(parsed[0]), str(parsed[1]).upper(), _sf(parsed[2], -1.0)
        if not p_norm or not st_type or ln < 0.5:
            continue
        ql_prop = q.lower()
        # Fail-closed style split: half-hook `Over`/`Under` O/U vs Gamma `Yes`/`No` O/U (`OU_YN`) vs integer N+ milestone
        # (`PLUS`), preventing cross-convention DNP or inclusive/strict threshold mixing.
        if outs[0] == "over" and _is_half_hook(ln):
            style = "OU"
            eff_ln = round(ln, 2)
        elif outs[0] == "yes" and (_PROP_PLUS_RE.search(q) or _PROP_AT_LEAST_RE.search(q)):
            style = "PLUS"
            eff_ln = round(ln, 2)
        elif (
            outs[0] == "yes"
            and _is_half_hook(ln)
            and (
                "o/u" in ql_prop
                or "over/under" in ql_prop
                or bool(re.search(r"\b(?:over|more\s+than)\s+\d", ql_prop))
            )
            and not re.search(r"(?<!/)\bunder\b", ql_prop)
        ):
            style = "OU_YN"
            eff_ln = round(ln, 2)
        else:
            continue
        yt, nt = extract_tokens_fn(m)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        eid = str(m.get("_event_id") or "").strip()
        if not eid:
            # Require explicit event linkage so two separate games are never paired!
            continue
        lg = str(m.get("_league_hint") or "SPORTS").strip().upper()
        seen_cids.add(cid)
        end_ts = parse_iso_ts_r0(m.get("endDate")) or (gs_ts + 4.5 * 3600.0)
        by_ladder.setdefault((lg, eid, p_norm, st_type, style), []).append({
            "m": m, "mid": mid, "cid": cid, "eid": eid, "q": q, "line": eff_ln,
            "gs_ts": gs_ts, "end_ts": end_ts, "yt": yt, "nt": nt,
            "yb": books[yt], "nb": books[nt], "ov": infer_r0_order_version(m),
        })

    results: List[Dict[str, Any]] = []
    for (lg, eid, p_norm, st_type, style), rungs in by_ladder.items():
        if len(rungs) < 2:
            continue
        rungs.sort(key=lambda r: r["line"])
        fk = f"R0_PROP:{lg}:{eid}:{p_norm}:{st_type}"
        hr = headroom_fn(fk) if callable(headroom_fn) else None
        cands_35: List[Dict[str, Any]] = []
        for i in range(len(rungs)):
            for j in range(i + 1, len(rungs)):
                r_lo, r_hi = rungs[i], rungs[j]
                if r_hi["line"] - r_lo["line"] < 0.5 - 1e-6:
                    continue
                if abs(r_hi["gs_ts"] - r_lo["gs_ts"]) > 300.0:
                    continue
                legs = [
                    _attach_market_vol24({
                        "market_id": r_lo["mid"], "condition_id": r_lo["cid"], "event_id": eid,
                        "question": r_lo["q"], "side": "YES", "token_id": r_lo["yt"], "book": r_lo["yb"],
                        "fees_enabled": r_lo["m"].get("feesEnabled"), "fee_type": r_lo["m"].get("feeType"),
                        "fee_schedule": r_lo["m"].get("feeSchedule") or r_lo["m"].get("fee_schedule"),
                        "category": "sports", "neg_risk": bool(r_lo["m"].get("negRisk", False)),
                        "order_version": r_lo["ov"], "end_ts": r_lo["end_ts"],
                        "tte_days": max(0.05, (r_lo["end_ts"] - float(now_ts)) / 86400.0),
                    }, r_lo["m"]),
                    _attach_market_vol24({
                        "market_id": r_hi["mid"], "condition_id": r_hi["cid"], "event_id": eid,
                        "question": r_hi["q"], "side": "NO", "token_id": r_hi["nt"], "book": r_hi["nb"],
                        "fees_enabled": r_hi["m"].get("feesEnabled"), "fee_type": r_hi["m"].get("feeType"),
                        "fee_schedule": r_hi["m"].get("feeSchedule") or r_hi["m"].get("fee_schedule"),
                        "category": "sports", "neg_risk": bool(r_hi["m"].get("negRisk", False)),
                        "order_version": r_hi["ov"], "end_ts": r_hi["end_ts"],
                        "tte_days": max(0.05, (r_hi["end_ts"] - float(now_ts)) / 86400.0),
                    }, r_hi["m"]),
                ]
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
                    sub_engine=f"PROP_LADDER_{style}_{st_type}",
                    cluster_id=f"R0_PROP:{lg}:{eid}",
                    factor_key=fk, event_id=eid,
                    legs_spec=legs, nav_usd=nav_usd, factor_headroom_usd=hr,
                    game_start_ts=min(r_lo["gs_ts"], r_hi["gs_ts"]),
                    extra_fields={"league": lg, "player_norm": p_norm, "stat_type": st_type, "line_lo": r_lo["line"], "line_hi": r_hi["line"]},
                )
                if cand is not None:
                    cands_35.append(cand)
        results.extend(select_top_k_r0_rungs(cands_35, max_k=3))
    return results


# ---------------------------------------------------------------------------
# PCL-095 Wave-8 Pure-R0 Post-Clinch Box Office Mojo & Steam Peak Lock (`R0_36`)
# ---------------------------------------------------------------------------

_BOM_MONEY_RE = re.compile(r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(million|m|billion|b|k)?\b", re.IGNORECASE)
_BOM_NUM_RE = re.compile(
    r"\b([0-9][0-9,]*(?:\.[0-9]+)?)\s*(million|m|k)?\s+(?:(?:peak|concurrent|simultaneous|active|live|online)\s+){0,3}players?\b",
    re.IGNORECASE,
)
_BOM_ABOVE_RE = re.compile(r"\b(?:above|over|more\s+than|at\s+least|exceed|>\s*|gross\s+over)\b", re.IGNORECASE)
_BOM_BELOW_RE = re.compile(r"\b(?:below|under|less\s+than|fewer\s+than|<\s*)\b", re.IGNORECASE)
_BOM_ROW_RE = re.compile(
    r'class="[^"]*mojo-field-type-release[^"]*"[^>]*>\s*<a[^>]*>([^<]+)</a>.*?'
    r'class="[^"]*mojo-field-type-money[^"]*"[^>]*>\s*\$([0-9][0-9,]*)\s*<',
    re.IGNORECASE | re.DOTALL,
)


def _norm_media_title(s: str) -> str:
    txt = str(s or "").lower()
    txt = re.sub(r"[^a-z0-9\s]+", " ", txt)
    toks = [t for t in txt.split() if t and t not in ("the", "a", "an", "movie", "film")]
    return " ".join(toks)


def parse_box_office_mojo_weekend_html(
    html_text: str,
    *,
    require_actuals: bool = True,
) -> Dict[str, Any]:
    """
    Parses official Box Office Mojo weekend table (`pure stdlib`).
    Strictly fail-closed against studio estimates (`mojo-annotation-isEstimated` rows,
    `<h1>`/title/selected-option or non-`<select>` text mentioning `estimate`/`preliminary`).
    On live BOM actuals pages (e.g. `/weekend/2026W48/`), finalized rows are plain `<tr>`
    without `mojo-annotation-isEstimated`, while individual delayed indie rows carry that
    class and are individually skipped; if `>= 25%` of top-10 rows or `>= 50%` of total rows
    are still marked estimated, the entire chart is rejected as unfinalized.
    """
    raw = str(html_text or "")
    h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", raw, re.IGNORECASE | re.DOTALL)
    heading = re.sub(r"<[^>]+>", " ", h1_m.group(1)).strip() if h1_m else ""
    heading = re.sub(r"\s+", " ", heading)
    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.IGNORECASE | re.DOTALL)
    page_title = re.sub(r"<[^>]+>", " ", title_m.group(1)).strip() if title_m else ""
    # Strip `<select>...</select>` dropdown options (BOM nav always includes a link to `/estimates/`)
    # plus `<script>`/`<style>` blocks before scanning visible text for estimate/preliminary banners.
    no_nav = re.sub(r"<(select|script|style)\b[^>]*>.*?</\1>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    sel_opt_est = bool(
        re.search(
            r"<option\b[^>]*\bselected\b[^>]*>[^<]*(?:estimates?|preliminary)[^<]*</option>",
            raw,
            re.IGNORECASE | re.DOTALL,
        )
    )
    visible_txt = re.sub(r"<[^>]+>", " ", no_nav)
    banner_est = (
        sel_opt_est
        or bool(re.search(r"\bestimates?\b|\bpreliminary\b", heading, re.IGNORECASE))
        or bool(re.search(r"\bestimates?\b|\bpreliminary\b", page_title, re.IGNORECASE))
        or bool(re.search(r"\b(?:studio\s+estimates?|weekend\s+estimates?|preliminary|estimated\s+gross)\b", visible_txt, re.IGNORECASE))
    )
    # Row-level parsing (`<tr>...</tr>`) checks `mojo-annotation-isEstimated` directly on each row.
    tr_blocks = re.findall(r"<tr([^>]*)>(.*?)</tr>", raw, re.IGNORECASE | re.DOTALL)
    total_data_rows = 0
    est_data_rows = 0
    top10_data_rows = 0
    top10_est_rows = 0
    rows: List[Dict[str, Any]] = []
    seen: set[str] = set()
    if tr_blocks:
        for tr_attrs, tr_body in tr_blocks:
            m = _BOM_ROW_RE.search(tr_body)
            if not m:
                continue
            total_data_rows += 1
            row_is_est = (
                "mojo-annotation-isestimated" in str(tr_attrs or "").lower()
                or bool(re.search(r"\b(?:estimate|estimated|preliminary)\b", re.sub(r"<[^>]+>", " ", tr_body), re.IGNORECASE))
            )
            if total_data_rows <= 10:
                top10_data_rows += 1
                if row_is_est:
                    top10_est_rows += 1
            if row_is_est:
                est_data_rows += 1
                if require_actuals:
                    continue
            title_raw = re.sub(r"\s+", " ", m.group(1)).strip()
            title_raw = title_raw.replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')
            tnorm = _norm_media_title(title_raw)
            if not tnorm or len(tnorm) < 3 or tnorm in seen:
                continue
            gross = _sf(m.group(2).replace(",", ""), 0.0)
            if gross <= 0.0:
                continue
            # Extract BOM `weeks in release` count when the standard 3+ money-column table layout is present
            # so `opening weekend` markets never match a week-2/week-3 weekend gross for the same film.
            wk_m = re.findall(
                r'class="[^"]*mojo-field-type-positive_integer[^"]*"[^>]*>\s*([0-9,]+)\s*<',
                tr_body,
                re.IGNORECASE,
            )
            weeks_in_release: Optional[int] = None
            if len(wk_m) >= 3:
                try:
                    w_val = int(wk_m[-1].replace(",", ""))
                    if 1 <= w_val <= 200:
                        weeks_in_release = w_val
                except ValueError:
                    pass
            seen.add(tnorm)
            row_rec: Dict[str, Any] = {
                "title": title_raw[:90],
                "title_norm": tnorm,
                "weekend_gross_usd": round(gross, 2),
                "is_estimated": bool(row_is_est),
            }
            if weeks_in_release is not None:
                row_rec["weeks_in_release"] = weeks_in_release
            rows.append(row_rec)
            if len(rows) >= 40:
                break
    else:
        for m in _BOM_ROW_RE.finditer(no_nav):
            total_data_rows += 1
            title_raw = re.sub(r"\s+", " ", m.group(1)).strip()
            title_raw = title_raw.replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')
            tnorm = _norm_media_title(title_raw)
            if not tnorm or len(tnorm) < 3 or tnorm in seen:
                continue
            gross = _sf(m.group(2).replace(",", ""), 0.0)
            if gross <= 0.0:
                continue
            seen.add(tnorm)
            rows.append({
                "title": title_raw[:90],
                "title_norm": tnorm,
                "weekend_gross_usd": round(gross, 2),
                "is_estimated": False,
            })
            if len(rows) >= 40:
                break

    chart_mostly_est = (
        total_data_rows == 0
        or (top10_data_rows > 0 and (top10_est_rows / top10_data_rows) >= 0.25)
        or (est_data_rows / max(1, total_data_rows)) >= 0.50
    )
    has_est = bool(banner_est or est_data_rows > 0)
    is_actual = bool((not banner_est) and (not chart_mostly_est) and len(rows) > 0)
    if require_actuals and not is_actual:
        return {
            "is_actual": False,
            "has_estimate": has_est,
            "est_rows": est_data_rows,
            "total_rows": total_data_rows,
            "heading": heading[:80],
            "rows": [],
        }
    return {
        "is_actual": is_actual,
        "has_estimate": has_est,
        "est_rows": est_data_rows,
        "total_rows": total_data_rows,
        "heading": heading[:80],
        "rows": rows,
    }


def _parse_money_threshold_usd(question: str) -> Optional[float]:
    m = _BOM_MONEY_RE.search(str(question or ""))
    if not m:
        return None
    val = _sf(m.group(1).replace(",", ""), -1.0)
    if val <= 0.0:
        return None
    unit = (m.group(2) or "").lower()
    if unit in ("billion", "b"):
        return val * 1e9
    if unit in ("million", "m"):
        return val * 1e6
    if unit == "k":
        return val * 1e3
    return val if val >= 100_000.0 else None


def evaluate_r0_36_box_office_and_steam_locks(
    markets: Sequence[Mapping[str, Any]],
    box_office_snap: Mapping[str, Any],
    steam_counts: Mapping[str, int],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    safety_buffer_pct: float = 0.02,
) -> List[Dict[str, Any]]:
    """
    `R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK` (PCL-095, Pure-R0 Deterministic Post-Clinch):
      1. **Box Office Mojo Official Weekend Actuals** (`is_actual == True`, zero estimates!):
         Matches Polymarket weekend domestic box-office binary markets citing `Box Office Mojo`
         after `endDate` (or explicit weekend actual publication) with a mandatory `>= 2%` revision buffer:
           * `actual_gross >= K * 1.02` -> lock `YES` (for `over`/`above`) or `NO` (for `under`/`below`).
           * `actual_gross <= K * 0.98` -> lock `NO` (for `over`/`above`) or `YES` (for `under`/`below`).
      2. **Steam Live Concurrent Players Monotonic Peak Lock** (`api.steampowered.com`):
         Because all-time/monthly/weekly peak concurrent players is monotone non-decreasing, once
         observed `current_players >= K * 1.02`, an `"exceed/reach/over K peak concurrent players"` market
         is irreversibly clinched `YES`! (NEVER locks `NO` on live count prior to window close.)
    """
    buf = max(0.01, float(safety_buffer_pct))
    bo_actual = bool((box_office_snap or {}).get("is_actual"))
    bo_rows = list((box_office_snap or {}).get("rows") or ()) if bo_actual else []
    steam_norm = {_norm_media_title(k): int(v) for k, v in (steam_counts or {}).items() if int(v or 0) > 0}
    if not bo_rows and not steam_norm:
        return []

    results: List[Dict[str, Any]] = []
    seen_mids: set[str] = set()
    for m in markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        mid = str(m.get("id") or "").strip()
        cid = str(m.get("conditionId") or "").strip()
        if not mid or not cid or mid in seen_mids:
            continue
        q = str(m.get("question") or "").strip()
        ql = q.lower()
        desc_l = str(m.get("description") or "").lower()
        src_tag = str(m.get("_official_source_tag") or "").lower()
        if not q or "between" in ql or "worldwide" in ql or "international" in ql or "global" in ql:
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        end_ts = parse_iso_ts_r0(m.get("endDate"))
        tte_d = max(0.02, ((end_ts - float(now_ts)) / 86400.0) if end_ts > float(now_ts) else 0.15)
        eid = str(m.get("_event_id") or mid)
        ov = infer_r0_order_version(m)
        q_norm = _norm_media_title(q)

        # 1. Box Office Mojo official weekend actuals (`>= 2%` buffer; requires explicit BOM source proof)
        if bo_rows and ("box office" in ql or "opening weekend" in ql or "gross" in ql):
            has_bom_src = ("box office mojo" in ql) or ("boxofficemojo" in desc_l) or ("box office mojo" in desc_l) or (src_tag == "box_office_mojo")
            if has_bom_src and ("weekend" in ql):
                # Require weekend period ended (allow up to 14d post-end settlement window)
                if end_ts > 0.0 and float(now_ts) < (end_ts - 6.0 * 3600.0):
                    pass
                else:
                    k_usd = _parse_money_threshold_usd(q)
                    is_abv = bool(_BOM_ABOVE_RE.search(q))
                    is_bel = bool(_BOM_BELOW_RE.search(q))
                    if k_usd and k_usd >= 1_000_000.0 and (is_abv != is_bel):
                        matched_rows = [
                            r for r in bo_rows
                            if len(r["title_norm"]) >= 4 and f" {r['title_norm']} " in f" {q_norm} "
                        ]
                        if len(matched_rows) == 1:
                            mr0 = matched_rows[0]
                            wks_rel = mr0.get("weeks_in_release")
                            if "opening weekend" in ql and wks_rel is not None and int(wks_rel) > 1:
                                continue
                            act_usd = float(mr0["weekend_gross_usd"])
                            win_side = ""
                            if act_usd >= k_usd * (1.0 + buf):
                                win_side = "YES" if is_abv else "NO"
                            elif act_usd <= k_usd * (1.0 - buf):
                                win_side = "NO" if is_abv else "YES"
                            if win_side:
                                fk = f"R0_BOM:{eid}"
                                hr = headroom_fn(fk) if callable(headroom_fn) else None
                                c = evaluate_r0_deterministic_single_leg_lock(
                                    track_id="R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK",
                                    sub_engine="BOX_OFFICE_MOJO_ACTUAL_LOCK",
                                    market=m,
                                    event_id=eid,
                                    cluster_id=fk,
                                    factor_key=fk,
                                    side=win_side,
                                    token_id=yt if win_side == "YES" else nt,
                                    book=books[yt if win_side == "YES" else nt],
                                    category="culture",
                                    now_ts=now_ts,
                                    nav_usd=nav_usd,
                                    factor_headroom_usd=hr,
                                    max_taker_eff_px=0.992,
                                    max_maker_px=0.993,
                                    min_edge_bps=50.0,
                                    extra_fields={
                                        "proof_detail": f"bom_actual=${act_usd:,.0f} vs K=${k_usd:,.0f}",
                                        "bom_actual_usd": round(act_usd, 2),
                                        "threshold_usd": round(k_usd, 2),
                                        "tte_days": round(tte_d, 3),
                                    },
                                )
                                if c is not None:
                                    seen_mids.add(mid)
                                    results.append(c)
                                continue

        # 2. Steam concurrent player monotonic peak YES lock (`current >= K * 1.02`)
        if steam_norm and "steam" in ql and ("concurrent" in ql or "peak" in ql) and "player" in ql:
            if not _BOM_BELOW_RE.search(q) and (_BOM_ABOVE_RE.search(q) or "hit" in ql or "reach" in ql):
                mn = _BOM_NUM_RE.search(q)
                if mn:
                    val = _sf(mn.group(1).replace(",", ""), 0.0)
                    u = (mn.group(2) or "").lower()
                    k_pl = val * (1e6 if u in ("million", "m") else (1e3 if u == "k" else 1.0))
                    if k_pl >= 1000.0:
                        hits = [cnt for gn, cnt in steam_norm.items() if len(gn) >= 4 and f" {gn} " in f" {q_norm} "]
                        if len(hits) == 1 and float(hits[0]) >= k_pl * (1.0 + buf):
                            fk = f"R0_STEAM:{eid}"
                            hr = headroom_fn(fk) if callable(headroom_fn) else None
                            c = evaluate_r0_deterministic_single_leg_lock(
                                track_id="R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK",
                                sub_engine="STEAM_PEAK_EXCEEDED_YES_LOCK",
                                market=m,
                                event_id=eid,
                                cluster_id=fk,
                                factor_key=fk,
                                side="YES",
                                token_id=yt,
                                book=books[yt],
                                category="culture",
                                now_ts=now_ts,
                                nav_usd=nav_usd,
                                factor_headroom_usd=hr,
                                max_taker_eff_px=0.992,
                                max_maker_px=0.993,
                                min_edge_bps=50.0,
                                extra_fields={
                                    "proof_detail": f"steam_cur={hits[0]} >= K={k_pl:.0f}*(1+{buf:.2f})",
                                    "steam_current_players": int(hits[0]),
                                    "threshold_players": round(k_pl, 2),
                                    "tte_days": round(tte_d, 3),
                                },
                            )
                            if c is not None:
                                seen_mids.add(mid)
                                results.append(c)
    return results


def evaluate_r0_37_zero_fee_deadline_calendar_boxes(
    events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX` (PCL-134, Pure-R0 Strict `0%`-Fee Cumulative Deadline Box):
      - Scans verified `0%`-fee politics/geopolitics/macro/tech cumulative deadline ladders (`Occurs by T_1 => Occurs by T_2`).
      - Enforces strict `fee_rate == 0.0` on BOTH legs, identical normalized proposition stem within the same
        event, strictly ordered dates (`parsed_ymd_2 > parsed_ymd_1`, `end_ts_2 - end_ts_1 >= 12h`), and
        prices `NO(by T_1) + YES(by T_2)` (`>= $1.00` across all states; `$2.00` payout in `(T_1, T_2]`).
    """
    if not events or not books:
        return []
    results: List[Dict[str, Any]] = []
    seen_eids: Set[str] = set()
    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        eid = str(ev.get("id") or "").strip()
        if not eid or eid in seen_eids:
            continue
        seen_eids.add(eid)
        by_stem: Dict[str, List[Dict[str, Any]]] = {}
        for m in (ev.get("markets") or ()):
            if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                continue
            rate_m, _, _, _ = resolve_r0_fee_params(
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                category="politics",
                fee_schedule=m.get("feeSchedule") or m.get("fee_schedule"),
            )
            if rate_m > 0.0:
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts_r0(m.get("endDate"))
            tte_d = (end_ts - float(now_ts)) / 86400.0
            if not (0.15 <= tte_d <= 45.0):
                continue
            st_res = extract_deadline_stem_and_ts(str(m.get("question") or ""), end_ts)
            if st_res is None:
                continue
            stem, parsed_ymd, _ = st_res
            by_stem.setdefault(stem, []).append({
                "m": m,
                "market_id": str(m.get("id") or ""),
                "condition_id": str(m.get("conditionId") or ""),
                "event_id": eid,
                "question": str(m.get("question") or ""),
                "parsed_ymd": parsed_ymd,
                "end_ts": end_ts,
                "tte_days": tte_d,
                "yt": yt,
                "nt": nt,
                "yb": books[yt],
                "nb": books[nt],
            })
        fkey = f"R0_ZFCAL:{eid}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        cands_37: List[Dict[str, Any]] = []
        for _stem, rungs in by_stem.items():
            if len(rungs) < 2:
                continue
            rungs.sort(key=lambda x: (x["parsed_ymd"], x["end_ts"]))
            for i in range(len(rungs)):
                for j in range(i + 1, len(rungs)):
                    r1, r2 = rungs[i], rungs[j]
                    if r2["parsed_ymd"] <= r1["parsed_ymd"] or (r2["end_ts"] - r1["end_ts"]) < 12.0 * 3600.0:
                        continue
                    legs = [
                        _attach_market_vol24({
                            "market_id": r1["market_id"],
                            "condition_id": r1["condition_id"],
                            "event_id": eid,
                            "question": r1["question"],
                            "side": "NO",
                            "token_id": r1["nt"],
                            "book": r1["nb"],
                            "fees_enabled": False,
                            "fee_type": "zero_fee",
                            "category": "politics",
                            "neg_risk": bool(r1["m"].get("negRisk", False)),
                            "order_version": infer_r0_order_version(r1["m"]),
                            "end_ts": r1["end_ts"],
                            "tte_days": r1["tte_days"],
                        }, r1["m"]),
                        _attach_market_vol24({
                            "market_id": r2["market_id"],
                            "condition_id": r2["condition_id"],
                            "event_id": eid,
                            "question": r2["question"],
                            "side": "YES",
                            "token_id": r2["yt"],
                            "book": r2["yb"],
                            "fees_enabled": False,
                            "fee_type": "zero_fee",
                            "category": "politics",
                            "neg_risk": bool(r2["m"].get("negRisk", False)),
                            "order_version": infer_r0_order_version(r2["m"]),
                            "end_ts": r2["end_ts"],
                            "tte_days": r2["tte_days"],
                        }, r2["m"]),
                    ]
                    cand = evaluate_r0_multi_leg_box(
                        track_id="R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
                        sub_engine="ZERO_FEE_DEADLINE_CALENDAR_BOX",
                        cluster_id=fkey,
                        factor_key=fkey,
                        event_id=eid,
                        legs_spec=legs,
                        nav_usd=nav_usd,
                        factor_headroom_usd=hr,
                        max_box_cost_override=0.992,
                        allow_maker_anchor=True,
                        extra_fields={
                            "deadline_early_ymd": r1["parsed_ymd"],
                            "deadline_late_ymd": r2["parsed_ymd"],
                        },
                    )
                    if cand is not None:
                        cands_37.append(cand)
        results.extend(select_top_k_r0_rungs(cands_37, max_k=3))
    return results


def evaluate_r0_38_crypto_range_disjoint_no_boxes(
    markets: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX` (PCL-134 + PCL-137 Fix B1.2, Pure-R0 Disjoint Crypto Range 2-NO Box):
      - Pairs two non-overlapping finite crypto range brackets `[L_1, U_1]` and `[L_2, U_2]` on the exact
        same `(asset, oracle_tag, settlement_timestamp)`:
          * Allows adjacent touching boundaries (`r2["lo"] >= r1["hi"] - 1e-9`) when BOTH belong to the exact
            same mutually-exclusive NegRisk event (`r1["event_id"] == r2["event_id"]` and `negRisk == True` on both).
          * Enforces strict `r2["lo"] > r1["hi"] + 1e-6` for non-NegRisk standalone brackets so shared boundary
            ticks can NEVER double-resolve `YES`.
      - Immune to `negRiskAugmented`: BOTH brackets can NEVER resolve `YES` simultaneously, guaranteeing
        `NO_1 + NO_2 >= $1.00` in every state of nature (and paying `$2.00` outside both brackets).
    """
    if not markets or not books:
        return []
    by_slate: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    seen_mids: Set[str] = set()
    for m in markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        mid = str(m.get("id") or "").strip()
        if not mid or mid in seen_mids:
            continue
        seen_mids.add(mid)
        end_ts = parse_iso_ts_r0(m.get("endDate"))
        tte_d = (end_ts - float(now_ts)) / 86400.0
        if not (0.10 <= tte_d <= 14.0):
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        eid = str(m.get("_event_id") or mid)
        pc = parse_r0_price_contract(
            str(m.get("question") or ""),
            str(m.get("_event_title") or ""),
            str(m.get("groupItemTitle") or ""),
            res_src=str(m.get("resolutionSource") or ""),
            description=str(m.get("description") or ""),
        )
        if pc is None or pc.get("kind") != "TERMINAL_RANGE" or pc.get("domain") != "CRYPTO":
            continue
        lo = float(pc["lo"])
        hi = float(pc["hi"])
        if hi <= lo:
            continue
        oracle_tag = extract_r0_oracle_tag(m, eid)
        ts_bucket = int(round(end_ts / 60.0))
        by_slate.setdefault((str(pc["asset"]), oracle_tag, ts_bucket), []).append({
            "m": m,
            "market_id": mid,
            "condition_id": str(m.get("conditionId") or ""),
            "event_id": eid,
            "question": str(m.get("question") or ""),
            "asset": str(pc["asset"]),
            "lo": lo,
            "hi": hi,
            "end_ts": end_ts,
            "tte_days": tte_d,
            "yt": yt,
            "nt": nt,
            "yb": books[yt],
            "nb": books[nt],
        })

    results: List[Dict[str, Any]] = []
    for (asset, _otag, ts_b), rungs in sorted(by_slate.items()):
        if len(rungs) < 2:
            continue
        rungs.sort(key=lambda x: (x["lo"], x["hi"]))
        d_tag = datetime.fromtimestamp(ts_b * 60.0, tz=timezone.utc).strftime("%Y-%m-%d")
        fkey = f"R0_CRNG_2NO:{asset}:{d_tag}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        cands_38: List[Dict[str, Any]] = []
        for i in range(len(rungs)):
            for j in range(i + 1, len(rungs)):
                r1, r2 = rungs[i], rungs[j]
                if abs(r2["end_ts"] - r1["end_ts"]) > 60.0:
                    continue
                nrm_1 = str(r1["m"].get("negRiskMarketID") or "").strip().lower()
                nrm_2 = str(r2["m"].get("negRiskMarketID") or "").strip().lower()
                same_negrisk_ev = (
                    bool(r1["event_id"])
                    and r1["event_id"] == r2["event_id"]
                    and bool(r1["m"].get("negRisk"))
                    and bool(r2["m"].get("negRisk"))
                    and (not (nrm_1 and nrm_2) or nrm_1 == nrm_2)
                )
                if same_negrisk_ev:
                    if r2["lo"] < r1["hi"] - 1e-9:
                        continue
                else:
                    if r2["lo"] <= r1["hi"] + 1e-6:
                        continue
                legs = [
                    _attach_market_vol24({
                        "market_id": r1["market_id"],
                        "condition_id": r1["condition_id"],
                        "event_id": r1["event_id"],
                        "question": r1["question"],
                        "side": "NO",
                        "token_id": r1["nt"],
                        "book": r1["nb"],
                        "fees_enabled": r1["m"].get("feesEnabled"),
                        "fee_type": r1["m"].get("feeType"),
                        "fee_schedule": r1["m"].get("feeSchedule") or r1["m"].get("fee_schedule"),
                        "category": "crypto",
                        "neg_risk": bool(r1["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(r1["m"]),
                        "end_ts": r1["end_ts"],
                        "tte_days": r1["tte_days"],
                    }, r1["m"]),
                    _attach_market_vol24({
                        "market_id": r2["market_id"],
                        "condition_id": r2["condition_id"],
                        "event_id": r2["event_id"],
                        "question": r2["question"],
                        "side": "NO",
                        "token_id": r2["nt"],
                        "book": r2["nb"],
                        "fees_enabled": r2["m"].get("feesEnabled"),
                        "fee_type": r2["m"].get("feeType"),
                        "fee_schedule": r2["m"].get("feeSchedule") or r2["m"].get("fee_schedule"),
                        "category": "crypto",
                        "neg_risk": bool(r2["m"].get("negRisk", False)),
                        "order_version": infer_r0_order_version(r2["m"]),
                        "end_ts": r2["end_ts"],
                        "tte_days": r2["tte_days"],
                    }, r2["m"]),
                ]
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX",
                    sub_engine="CRYPTO_RANGE_DISJOINT_2NO_BOX",
                    cluster_id=fkey,
                    factor_key=fkey,
                    event_id=r1["event_id"],
                    legs_spec=legs,
                    nav_usd=nav_usd,
                    factor_headroom_usd=hr,
                    allow_maker_anchor=True,
                    extra_fields={
                        "asset": asset,
                        "range_1": [r1["lo"], r1["hi"]],
                        "range_2": [r2["lo"], r2["hi"]],
                        "adjacent_negrisk": bool(same_negrisk_ev and abs(r2["lo"] - r1["hi"]) <= 1e-6),
                    },
                )
                if cand is not None:
                    cands_38.append(cand)
        results.extend(select_top_k_r0_rungs(cands_38, max_k=3))
    return results


# ---------------------------------------------------------------------------
# PCL-137 / PCL-138 Wave-11 Pure-R0 NegRisk Favorite-Pair Convert & Cross-Market Implication (`R0_39`, `R0_40`)
# ---------------------------------------------------------------------------

def extract_verified_negrisk_question_index(
    market: Mapping[str, Any],
    neg_risk_market_id: str,
) -> Optional[int]:
    """
    Extracts a contractually verified on-chain `NegRiskAdapter` `_questionIndex` (`0..255`)
    for `convertPositions(bytes32 _marketId, uint256 _indexSet, uint256 _amount)`.
    Fail-closed rules:
      1. Requires a valid 64-hex `neg_risk_market_id`.
      2. Primary proof: 64-hex `questionID` whose upper 31 bytes match `neg_risk_market_id[:62]`,
         yielding `int(qid_hex[62:], 16)` (exact `NegRiskAdapter.getQuestionId` invariant).
      3. Secondary explicit field: non-bool integer `questionIndex` / `question_index` in `[0, 255]`.
      4. Never uses UI `groupItemThreshold` and never guesses fallback indices.
    """
    nrm_hex = str(neg_risk_market_id or "").strip().lower().replace("0x", "")
    if len(nrm_hex) != 64 or any(c not in "0123456789abcdef" for c in nrm_hex):
        return None
    qid_raw = market.get("questionID") or market.get("questionId") or market.get("question_id")
    if qid_raw is not None:
        if isinstance(qid_raw, bool):
            return None
        qid_s = str(qid_raw).strip()
        if qid_s != "":
            qid_hex = qid_s.lower().replace("0x", "")
            if len(qid_hex) != 64 or any(c not in "0123456789abcdef" for c in qid_hex):
                return None
            if qid_hex[:62] != nrm_hex[:62]:
                return None
            return int(qid_hex[62:], 16)
    for k in ("questionIndex", "question_index"):
        v = market.get(k)
        if v is not None and not isinstance(v, bool):
            try:
                iv = int(str(v).strip())
                if 0 <= iv < 256:
                    return iv
            except (TypeError, ValueError):
                pass
    return None


def evaluate_r0_39_negrisk_favorite_pair_maker_convert(
    events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT` (PCL-137, Pure-R0 Multi-Outcome NegRisk 2-NO Maker Convert):
      - Scans closed or augmented `negRisk=True` multi-outcome events (`N >= 3` clean non-placeholder markets)
        for top-volume favorite pairs `(i, j)` where `NO_i + NO_j` satisfies `evaluate_r0_multi_leg_box`.
      - State-Space Proof: Under `NegRiskAdapter` mutual exclusion (`sum_k YES_k(w) <= 1` even when
        `negRiskAugmented=True` or `"All-NO"` occurs), at most one of `{i, j}` can resolve `YES`, so:
            min_{w in Omega} (NO_i(w) + NO_j(w)) >= $1.00
        (paying `$1.00` if `i` or `j` wins, and `$2.00` if any outcome `k not in {i, j}` wins!).
      - Tags `negrisk_instant_convert_eligible=True` (`NegRiskAdapter.convertPositions(m=2)` converts equal
        shares `q` of `(NO_i, NO_j)` atomically into `$1.00 * q` `pUSD` + `q` residual `YES_k` tokens).
    """
    if not events or not books:
        return []
    results: List[Dict[str, Any]] = []
    seen_eids: Set[str] = set()
    for ev in events:
        if not isinstance(ev, Mapping) or not bool(ev.get("negRisk")):
            continue
        eid = str(ev.get("id") or "").strip()
        if not eid or eid in seen_eids:
            continue
        seen_eids.add(eid)
        title = str(ev.get("title") or "")
        tl = title.lower()
        if "kmia" in tl or "hko.gov.hk" in tl or "hong kong" in tl:
            continue
        if "miami" in tl and any(w in tl for w in ("temp", "°", "degree", "fahrenheit", "celsius", "weather", "high", "low")):
            continue
        raw_mkts = [m for m in (ev.get("markets") or ()) if isinstance(m, Mapping)]
        if len(raw_mkts) < 3:
            continue

        is_wx = any(w in tl for w in ("temperature", "highest temp"))
        is_cnt = any(w in tl for w in ("how many", "tweets", "posts", "mentions"))
        is_fed = any(w in tl for w in ("fed decision", "fed interest", "fomc", "rate cut", "ecb ", "bank of japan"))
        cat = "weather" if is_wx else ("mentions" if is_cnt else ("economics" if is_fed else "politics"))

        ev_nrm_id = str(ev.get("negRiskMarketID") or ev.get("neg_risk_market_id") or "").strip().lower()
        clean_legs: List[Dict[str, Any]] = []
        min_gs_ts = 0.0
        for m in raw_mkts:
            if m.get("negRisk") is not True:
                continue
            m_nrm_id = str(m.get("negRiskMarketID") or ev_nrm_id).strip().lower()
            if ev_nrm_id and m_nrm_id != ev_nrm_id:
                continue
            if not is_clean_r0_market(m, block_weather_kmia=True, reject_placeholders=True):
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts_r0(m.get("endDate") or ev.get("endDate"))
            tte_d = (end_ts - float(now_ts)) / 86400.0 if end_ts > float(now_ts) else 0.0
            _q_idx_pre39 = extract_verified_negrisk_question_index(m, m_nrm_id)
            _max_tte_39 = 450.0 if _q_idx_pre39 is not None else 60.0
            if not (0.02 <= tte_d <= _max_tte_39):
                continue
            gs = parse_iso_ts_r0(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            if gs > 0.0:
                min_gs_ts = gs if min_gs_ts <= 0.0 else min(min_gs_ts, gs)
            has_exp_v24, v24_val = _extract_leg_vol24_info(m)
            clean_legs.append({
                "m": m,
                "market_id": str(m.get("id") or ""),
                "condition_id": str(m.get("conditionId") or ""),
                "nrm_id": m_nrm_id,
                "question": str(m.get("question") or ""),
                "end_ts": end_ts,
                "tte_days": tte_d,
                "yt": yt,
                "nt": nt,
                "yb": books[yt],
                "nb": books[nt],
                "order_version": infer_r0_order_version(m),
                "_has_explicit_vol24": has_exp_v24,
                "volume24hr": v24_val,
                "exp_low_vol": bool(has_exp_v24 and v24_val < 100.0 - 1e-9),
            })

        if len(clean_legs) < 3:
            continue
        distinct_nrm = {cl["nrm_id"] for cl in clean_legs if cl["nrm_id"]}
        if len(distinct_nrm) > 1:
            continue
        if any(cl["nrm_id"] for cl in clean_legs) and not all(cl["nrm_id"] for cl in clean_legs):
            continue
        # If event carries a live sports/match kickoff timestamp, enforce >= 180s pregame buffer
        if min_gs_ts > 0.0 and (min_gs_ts - float(now_ts)) < 180.0:
            continue

        # Prioritize liquid favorites (cheapest NO asks = highest YES probabilities, tie-broken by 24h volume)
        fav_legs = sorted(
            clean_legs,
            key=lambda x: (1 if x["exp_low_vol"] else 0, float(x["nb"].best_ask), -_sf(x["volume24hr"], 0.0)),
        )[:8]
        fkey = f"R0_NR39:{eid}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        cands_39: List[Dict[str, Any]] = []
        for i in range(len(fav_legs)):
            for j in range(i + 1, len(fav_legs)):
                a, b = fav_legs[i], fav_legs[j]
                if a["nrm_id"] and b["nrm_id"] and a["nrm_id"] != b["nrm_id"]:
                    continue
                pair_nrm_id = str(a["nrm_id"] or b["nrm_id"] or ev_nrm_id or "").strip().lower()
                q_idx_a = extract_verified_negrisk_question_index(a["m"], pair_nrm_id)
                q_idx_b = extract_verified_negrisk_question_index(b["m"], pair_nrm_id)
                nr_fee_bips = max(
                    0,
                    int(_sf(a["m"].get("negRiskFeeBips") or a["m"].get("negrisk_fee_bips"), 0.0)),
                    int(_sf(b["m"].get("negRiskFeeBips") or b["m"].get("negrisk_fee_bips"), 0.0)),
                    int(_sf(ev.get("negRiskFeeBips") or ev.get("negrisk_fee_bips"), 0.0)),
                )
                leg_a_dict: Dict[str, Any] = {
                    "market_id": a["market_id"],
                    "condition_id": a["condition_id"],
                    "event_id": eid,
                    "question": a["question"],
                    "side": "NO",
                    "token_id": a["nt"],
                    "book": a["nb"],
                    "fees_enabled": a["m"].get("feesEnabled"),
                    "fee_type": a["m"].get("feeType"),
                    "fee_schedule": a["m"].get("feeSchedule") or a["m"].get("fee_schedule"),
                    "tick_size": a["m"].get("orderPriceMinTickSize") or a["m"].get("minimum_tick_size"),
                    "category": cat,
                    "neg_risk": True,
                    "neg_risk_market_id": pair_nrm_id,
                    "neg_risk_fee_bips": nr_fee_bips,
                    "order_version": a["order_version"],
                    "end_ts": a["end_ts"],
                    "tte_days": a["tte_days"],
                }
                if q_idx_a is not None:
                    leg_a_dict["question_index"] = int(q_idx_a)
                leg_b_dict: Dict[str, Any] = {
                    "market_id": b["market_id"],
                    "condition_id": b["condition_id"],
                    "event_id": eid,
                    "question": b["question"],
                    "side": "NO",
                    "token_id": b["nt"],
                    "book": b["nb"],
                    "fees_enabled": b["m"].get("feesEnabled"),
                    "fee_type": b["m"].get("feeType"),
                    "fee_schedule": b["m"].get("feeSchedule") or b["m"].get("fee_schedule"),
                    "tick_size": b["m"].get("orderPriceMinTickSize") or b["m"].get("minimum_tick_size"),
                    "category": cat,
                    "neg_risk": True,
                    "neg_risk_market_id": pair_nrm_id,
                    "neg_risk_fee_bips": nr_fee_bips,
                    "order_version": b["order_version"],
                    "end_ts": b["end_ts"],
                    "tte_days": b["tte_days"],
                }
                if q_idx_b is not None:
                    leg_b_dict["question_index"] = int(q_idx_b)
                legs_spec = [
                    _attach_market_vol24(leg_a_dict, a["m"]),
                    _attach_market_vol24(leg_b_dict, b["m"]),
                ]
                extra_39: Dict[str, Any] = {
                    "negrisk_instant_convert_eligible": True,
                    "convert_m_legs": 2,
                    "negrisk_clean_outcome_count": len(clean_legs),
                    "negrisk_augmented": bool(ev.get("negRiskAugmented", False)),
                    "neg_risk_market_id": pair_nrm_id,
                    "neg_risk_fee_bips": nr_fee_bips,
                }
                if q_idx_a is not None and q_idx_b is not None and q_idx_a != q_idx_b:
                    extra_39["question_indices"] = [int(q_idx_a), int(q_idx_b)]
                    _tail_39: List[Dict[str, Any]] = []
                    for _cl_t in clean_legs:
                        if _cl_t["market_id"] in (a["market_id"], b["market_id"]):
                            continue
                        _t_qi = extract_verified_negrisk_question_index(_cl_t["m"], pair_nrm_id)
                        _t_ask = float(_cl_t["yb"].best_ask) if getattr(_cl_t["yb"], "asks", None) else 0.0
                        if _t_qi is not None and _t_ask >= 0.015:
                            _tail_39.append({
                                "market_id": _cl_t["market_id"],
                                "token_id": _cl_t["yt"],
                                "question_index": int(_t_qi),
                                "ask_px": round(_t_ask, 4),
                            })
                    if _tail_39:
                        _tail_39.sort(key=lambda x: -float(x["ask_px"]))
                        extra_39["free_tail_yes_tokens"] = _tail_39[:6]
                elif max(a["tte_days"], b["tte_days"]) > 60.0:
                    continue
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                    sub_engine="NEGRISK_FAV_2NO_CONVERT_BOX",
                    cluster_id=fkey,
                    factor_key=fkey,
                    event_id=eid,
                    legs_spec=legs_spec,
                    nav_usd=nav_usd,
                    factor_headroom_usd=hr,
                    allow_maker_anchor=True,
                    game_start_ts=min_gs_ts if min_gs_ts > 0.0 else 0.0,
                    extra_fields=extra_39,
                )
                if cand is not None:
                    cands_39.append(cand)
        results.extend(select_top_k_r0_rungs(cands_39, max_k=3))
    return results


_IMPLICATION_NEGATION_OR_AWARD_BAD_RE = re.compile(
    r"\b(?:not|n't|never|miss|fail|eliminat(?:e|ed)|relegat(?:e|ed)|sack(?:ed)?|fir(?:e|ed)|"
    r"mvp|rookie|coach|cy\s+young|heisman|ballon\s+d'?or|golden\s+boot|scoring\s+leader|seed|"
    r"division|regular\s+season|in-season|nba\s+cup|emirates\s+cup|fa\s+cup|efl\s+cup|carabao|"
    r"copa\s+del\s+rey|community\s+shield|super\s+cup|club\s+world\s+cup|preseason|summer\s+league|"
    r"all[\s-]star|eastern\s+conference|western\s+conference|\bafc\b|\bnfc\b|american\s+league|"
    r"national\s+league|wild\s+card|play[\s-]in|group\s+[a-h1-9]|women'?s?|wnba)\b",
    re.I,
)

_IMPLICATION_COMPETITION_PATTERNS: Tuple[Tuple[str, str, re.Pattern[str]], ...] = (
    ("NFL", "TOURNAMENT", re.compile(r"\b(?:super\s+bowl|nfl)\b", re.I)),
    ("NBA", "TOURNAMENT", re.compile(r"\bnba\b", re.I)),
    ("NHL", "TOURNAMENT", re.compile(r"\b(?:stanley\s+cup|nhl)\b", re.I)),
    ("MLB", "TOURNAMENT", re.compile(r"\b(?:world\s+series|mlb)\b", re.I)),
    ("UCL", "TOURNAMENT", re.compile(r"\b(?:uefa\s+champions\s+league|champions\s+league|ucl)\b", re.I)),
    ("FIFA_WC", "TOURNAMENT", re.compile(r"\b(?:fifa\s+world\s+cup|world\s+cup)\b", re.I)),
    ("NCAAB", "TOURNAMENT", re.compile(r"\b(?:ncaa\s+tournament|march\s+madness)\b", re.I)),
    ("CFB", "TOURNAMENT", re.compile(r"\b(?:college\s+football\s+playoff|\bcfp\b|cfb\s+national\s+championship)\b", re.I)),
    ("EPL", "TABLE", re.compile(r"\b(?:english\s+premier\s+league|premier\s+league|\bepl\b)\b", re.I)),
    ("LALIGA", "TABLE", re.compile(r"\bla\s+liga\b", re.I)),
    ("SERIEA", "TABLE", re.compile(r"\bserie\s+a\b", re.I)),
    ("BUNDESLIGA", "TABLE", re.compile(r"\bbundesliga\b", re.I)),
)

_IMPLICATION_TEAM_SUBJ_RE = re.compile(
    r"^\s*will\s+(?:the\s+)?(.+?)\s+(?:win|make|reach|qualify|advance|finish|play\s+in|be\s+(?:the\s+)?(?:\d{4}(?:[-/]\d{2,4})?\s+)?[a-z\s]*champion)\b",
    re.I,
)


def _extract_implication_season_year(blob: str) -> Optional[int]:
    m_span = re.search(r"\b(20\d{2})\s*[-/]\s*(\d{2,4})\b", blob)
    if m_span:
        y2_s = m_span.group(2)
        y2 = int(y2_s) if len(y2_s) == 4 else (int(m_span.group(1)[:2]) * 100 + int(y2_s))
        if 2024 <= y2 <= 2035:
            return y2
    yrs = {int(y) for y in re.findall(r"\b(20\d{2})\b", blob) if 2024 <= int(y) <= 2035}
    if len(yrs) == 1:
        return next(iter(yrs))
    return None


def _parse_r0_40_sports_advancement_contract(
    question: str,
    event_title: str = "",
    group_title: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Parses contractually verified tournament/table advancement propositions (`PCL-137` `R0_40`):
      - `TOURNAMENT`: `CHAMPION (40) => FINALS (30) => SEMIFINALS/CONF_FINALS/FINAL_FOUR (20) => PLAYOFFS/QUARTERFINALS/R16 (10)`
      - `TABLE`: `CHAMPION/TOP_1 (100) => TOP_K (100 - K, 2 <= K <= 10)` within exact same domestic league.
    Fails closed on negations, awards, divisions, conferences, cups, or ambiguous subjects.
    """
    q = str(question or "").strip()
    et = str(event_title or "").strip()
    gt = str(group_title or "").strip()
    blob = f"{et} {q} {gt}"
    if not q or _IMPLICATION_NEGATION_OR_AWARD_BAD_RE.search(blob):
        return None
    if any(w in blob.lower() for w in ("cricket", "rugby", "darts", "snooker", "baseball classic")):
        return None

    matched_comps = [(cid, fam) for cid, fam, pat in _IMPLICATION_COMPETITION_PATTERNS if pat.search(blob)]
    uniq_comps = set(matched_comps)
    if len(uniq_comps) != 1:
        return None
    comp_id, comp_fam = next(iter(uniq_comps))

    m_subj = _IMPLICATION_TEAM_SUBJ_RE.match(q)
    if not m_subj:
        return None
    raw_team = m_subj.group(1).strip()
    team_norm = " ".join(_CLUB_SUFFIX_STRIP_RE.sub("", _norm_team(raw_team)).split())
    if len(team_norm) < 3 or team_norm in ("team", "any team", "a team", "other", "field", "club", "country"):
        return None
    if re.search(r"\b(?:or|and|vs)\b", f" {team_norm} "):
        return None

    ql = q.lower()
    etl = et.lower()
    pred_blob = f"{ql} {etl}"
    stage_rank = 0
    stage_label = ""

    if comp_fam == "TABLE":
        m_topk = re.search(r"\b(?:finish|end)(?:\s+in)?(?:\s+the)?\s+top\s+(\d{1,2})\b", pred_blob)
        is_win = bool(
            re.search(
                r"\bwin\s+(?:the\s+)?(?:20\d{2}(?:[-/]\d{2,4})?\s+)?(?:english\s+)?(?:premier\s+league|epl|la\s+liga|serie\s+a|bundesliga)\b",
                ql,
            )
        )
        if is_win and not m_topk:
            stage_rank = 100
            stage_label = "CHAMPION_TOP_1"
        elif m_topk and not is_win:
            k_top = int(m_topk.group(1))
            if 2 <= k_top <= 10:
                stage_rank = 100 - k_top
                stage_label = f"TOP_{k_top}"
    else:
        is_champ = bool(
            re.search(
                r"\b(?:win\s+(?:the\s+)?(?:20\d{2}(?:[-/]\d{2,4})?\s+)?(?:super\s+bowl(?:\s+[ivxlcdm]+)?|nba\s+(?:finals|championship|title)|"
                r"stanley\s+cup|world\s+series|uefa\s+champions\s+league|champions\s+league|fifa\s+world\s+cup|world\s+cup|"
                r"ncaa\s+tournament|march\s+madness|college\s+football\s+playoff|cfp(?:\s+national\s+championship)?)|"
                r"be\s+(?:the\s+)?(?:20\d{2}(?:[-/]\d{2,4})?\s+)?(?:nba|nfl|nhl|mlb|world\s+series|super\s+bowl|stanley\s+cup)\s+champions?)\b",
                ql,
            )
        )
        is_finals = (not is_champ) and bool(
            re.search(
                r"\b(?:reach|make|advance\s+to|play\s+in|qualify\s+for)\s+(?:the\s+)?(?:20\d{2}(?:[-/]\d{2,4})?\s+)?"
                r"(?:super\s+bowl(?:\s+[ivxlcdm]+)?|nba\s+finals|stanley\s+cup\s+finals?|world\s+series|"
                r"(?:uefa\s+)?champions\s+league\s+final|(?:fifa\s+)?world\s+cup\s+final|national\s+championship(?:\s+game)?)\b",
                ql,
            )
        )
        is_semis = (not is_champ) and (not is_finals) and bool(
            re.search(
                r"\b(?:reach|make|advance\s+to|qualify\s+for)\s+(?:the\s+)?(?:20\d{2}(?:[-/]\d{2,4})?\s+)?"
                r"(?:final\s+four|semi[\s-]?finals|conference\s+finals)\b",
                ql,
            )
        )
        is_playoffs = (not is_champ) and (not is_finals) and (not is_semis) and bool(
            re.search(
                r"\b(?:make|reach|qualify\s+for|advance\s+to)\s+(?:the\s+)?(?:20\d{2}(?:[-/]\d{2,4})?\s+)?"
                r"(?:(?:nfl|nba|nhl|mlb|college\s+football|cfp)\s+)?(?:playoffs|postseason|quarter[\s-]?finals|round\s+of\s+16|knockout\s+stage)\b",
                ql,
            )
        )
        if is_champ:
            stage_rank = 40
            stage_label = "CHAMPION"
        elif is_finals:
            stage_rank = 30
            stage_label = "FINALS"
        elif is_semis:
            stage_rank = 20
            stage_label = "SEMIFINALS"
        elif is_playoffs:
            stage_rank = 10
            stage_label = "PLAYOFFS"

    if stage_rank <= 0:
        return None
    return {
        "comp_id": comp_id,
        "comp_fam": comp_fam,
        "team_norm": team_norm,
        "stage_rank": stage_rank,
        "stage_label": stage_label,
        "season_year": _extract_implication_season_year(blob),
    }


def evaluate_r0_40_cross_market_implication_maker_boxes(
    markets: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
    spot_map: Optional[Mapping[str, float]] = None,
) -> List[Dict[str, Any]]:
    """
    `R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX` (PCL-137, Pure-R0 Cross-Market Logical Implication `A => B` Box):
      Prices `NO(A) + YES(B)` (`min_{w in Omega} (NO(A)(w) + YES(B)(w)) >= $1.00`, `$2.00` middle payout
      when `B` occurs without `A`!) across contractually verified cross-market implication pairs:
        1. Same-Team Championship / Finals / Semifinals / Playoffs / Top-K Table Hierarchy within the
           exact same `(competition, season)` (`rank(A) > rank(B)` => `A subset B`).
        2. Same-Asset / Same-Oracle Nested-Horizon Touch-Barrier Inclusion (`[T_start_A, T_end_A] subseteq [T_start_B, T_end_B]`,
           `T_end_B - T_end_A >= 12h`, and `K_A >= K_B` for `TOUCH_UP` / `K_A <= K_B` for `TOUCH_DOWN`).
        3. Cross-Event Identical-Stem Cumulative Deadline Inclusion (`eid_A != eid_B`, identical explicit
           oracle, `ymd_A < ymd_B`, `end_ts_B - end_ts_A >= 24h`).
    """
    if not markets or not books:
        return []
    smap = dict(spot_map or {})
    seen_mids: Set[str] = set()
    sports_by_key: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    touch_by_key: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    deadline_by_key: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

    def _hr(fk: str) -> Optional[float]:
        return headroom_fn(fk) if callable(headroom_fn) else None

    for m in markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m):
            continue
        mid = str(m.get("id") or "").strip()
        cid = str(m.get("conditionId") or "").strip()
        if not mid or mid in seen_mids:
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        end_ts = parse_iso_ts_r0(m.get("endDate"))
        tte_d = (end_ts - float(now_ts)) / 86400.0 if end_ts > float(now_ts) else 0.0
        if not (0.05 <= tte_d <= 400.0):
            continue
        seen_mids.add(mid)
        q = str(m.get("question") or "").strip()
        et = str(m.get("_event_title") or "").strip()
        gt = str(m.get("groupItemTitle") or "").strip()
        res_src = str(m.get("resolutionSource") or "").strip()
        desc = str(m.get("description") or "").strip()
        eid = str(m.get("_event_id") or m.get("eventId") or mid)
        oracle = extract_r0_oracle_tag(m, "")
        ov = infer_r0_order_version(m)
        base_rec = {
            "m": m,
            "market_id": mid,
            "condition_id": cid,
            "event_id": eid,
            "question": q,
            "oracle": oracle,
            "end_ts": end_ts,
            "tte_days": tte_d,
            "yt": yt,
            "nt": nt,
            "yb": books[yt],
            "nb": books[nt],
            "ov": ov,
        }

        # 1. Sports / League Stage Advancement Hierarchy
        sp_adv = _parse_r0_40_sports_advancement_contract(q, et, gt)
        if sp_adv is not None:
            sports_by_key.setdefault(
                (sp_adv["comp_id"], sp_adv["comp_fam"], sp_adv["team_norm"]),
                [],
            ).append({**base_rec, **sp_adv})
            continue

        # 2. Cross-Horizon Touch-Barrier Joint Inclusion
        sym_pre, _ = _detect_asset_symbol(f"{et} {q} {gt}", res_src=res_src, desc=desc)
        sp_px = _sf(smap.get(sym_pre), 0.0) if sym_pre else 0.0
        pc = parse_r0_price_contract(q, et, gt, res_src=res_src, description=desc, spot_price=sp_px)
        if pc is not None and pc.get("kind") in ("TOUCH_UP", "TOUCH_DOWN") and oracle and oracle != "GENERIC" and not oracle.startswith("EVENT:"):
            start_ts = parse_iso_ts_r0(m.get("startDate") or m.get("_event_start_date"))
            if start_ts > 0.0:
                touch_by_key.setdefault(
                    (str(pc["asset"]), str(pc["kind"]), oracle),
                    [],
                ).append({
                    **base_rec,
                    **pc,
                    "start_ts": start_ts,
                    "category": "crypto" if pc.get("domain") == "CRYPTO" else "finance",
                })
            continue

        # 3. Cross-Event Cumulative Deadline Inclusion (strictly deterministic non-news oracle only)
        if _is_deterministic_r0_deadline_oracle(oracle) and tte_d <= 120.0:
            st_res = extract_deadline_stem_and_ts(q, end_ts)
            if st_res is not None:
                stem, parsed_ymd, _ = st_res
                deadline_by_key.setdefault((stem, oracle), []).append({
                    **base_rec,
                    "parsed_ymd": parsed_ymd,
                })

    def _ileg(rec: Mapping[str, Any], side: str, category: str) -> Dict[str, Any]:
        isy = side.upper() == "YES"
        return _attach_market_vol24({
            "market_id": rec["market_id"],
            "condition_id": rec["condition_id"],
            "event_id": rec["event_id"],
            "question": rec["question"],
            "side": "YES" if isy else "NO",
            "token_id": rec["yt"] if isy else rec["nt"],
            "book": rec["yb"] if isy else rec["nb"],
            "fees_enabled": rec["m"].get("feesEnabled"),
            "fee_type": rec["m"].get("feeType"),
            "fee_schedule": rec["m"].get("feeSchedule") or rec["m"].get("fee_schedule"),
            "tick_size": rec["m"].get("orderPriceMinTickSize") or rec["m"].get("minimum_tick_size"),
            "category": category,
            "neg_risk": bool(rec["m"].get("negRisk", False)),
            "order_version": rec["ov"],
            "end_ts": rec["end_ts"],
            "tte_days": rec["tte_days"],
        }, rec["m"])

    results: List[Dict[str, Any]] = []

    # Evaluate Branch 1: Sports / League Stage Advancement (`A = higher stage => B = lower stage`)
    for (comp_id, _comp_fam, team_norm), rows in sorted(sports_by_key.items()):
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: (-int(r["stage_rank"]), float(r["end_ts"])))
        fkey = f"R0_IMP_SP:{comp_id}:{team_norm.replace(' ', '_')[:24]}"
        hr = _hr(fkey)
        cands_sp: List[Dict[str, Any]] = []
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                ra, rb = rows[i], rows[j]
                if int(ra["stage_rank"]) <= int(rb["stage_rank"]):
                    continue
                if ra["condition_id"] and rb["condition_id"] and ra["condition_id"] == rb["condition_id"]:
                    continue
                ya, yb = ra.get("season_year"), rb.get("season_year")
                if ya is not None and yb is not None and int(ya) != int(yb):
                    continue
                # Earlier stage B cannot settle >14d after later stage A, and both must lie within one <=180d season!
                if rb["end_ts"] > ra["end_ts"] + 14.0 * 86400.0 or abs(ra["end_ts"] - rb["end_ts"]) > 180.0 * 86400.0:
                    continue
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
                    sub_engine="SPORTS_STAGE_ADVANCEMENT_IMPLICATION_BOX",
                    cluster_id=fkey,
                    factor_key=fkey,
                    event_id=ra["event_id"],
                    legs_spec=[_ileg(ra, "NO", "sports"), _ileg(rb, "YES", "sports")],
                    nav_usd=nav_usd,
                    factor_headroom_usd=hr,
                    allow_maker_anchor=True,
                    extra_fields={
                        "implication_type": "SPORTS_ADVANCEMENT",
                        "league": comp_id,
                        "team_norm": team_norm,
                        "stage_a": ra["stage_label"],
                        "stage_b": rb["stage_label"],
                    },
                )
                if cand is not None:
                    cands_sp.append(cand)
        results.extend(select_top_k_r0_rungs(cands_sp, max_k=3))

    # Evaluate Branch 2: Cross-Horizon Touch-Barrier Joint Inclusion (`[T_start_A, T_end_A] subseteq [T_start_B, T_end_B]`)
    for (asset, t_kind, orc), rows in sorted(touch_by_key.items()):
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: (float(r["end_ts"]), float(r["strike"])))
        fkey = f"R0_IMP_BAR:{asset}:{t_kind}"
        hr = _hr(fkey)
        cands_bar: List[Dict[str, Any]] = []
        for i in range(len(rows)):
            for j in range(len(rows)):
                if i == j:
                    continue
                ra, rb = rows[i], rows[j]
                if ra["condition_id"] and rb["condition_id"] and ra["condition_id"] == rb["condition_id"]:
                    continue
                # Require B's monitoring window to strictly contain A's window with >= 12h longer horizon
                if rb["start_ts"] > ra["start_ts"] + 1.0 or ra["end_ts"] > rb["end_ts"] + 1.0:
                    continue
                if (rb["end_ts"] - ra["end_ts"]) < 12.0 * 3600.0:
                    continue
                ka, kb = float(ra["strike"]), float(rb["strike"])
                strike_ok = (ka >= kb * (1.0 - 1e-9)) if t_kind == "TOUCH_UP" else (ka <= kb * (1.0 + 1e-9))
                if not strike_ok:
                    continue
                cat_b = str(ra.get("category") or "crypto")
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
                    sub_engine="CROSS_HORIZON_BARRIER_IMPLICATION_BOX",
                    cluster_id=fkey,
                    factor_key=fkey,
                    event_id=ra["event_id"],
                    legs_spec=[_ileg(ra, "NO", cat_b), _ileg(rb, "YES", cat_b)],
                    nav_usd=nav_usd,
                    factor_headroom_usd=hr,
                    allow_maker_anchor=True,
                    extra_fields={
                        "implication_type": "CROSS_HORIZON_BARRIER",
                        "asset": asset,
                        "barrier_kind": t_kind,
                        "oracle": orc,
                        "strike_a": ka,
                        "strike_b": kb,
                    },
                )
                if cand is not None:
                    cands_bar.append(cand)
        results.extend(select_top_k_r0_rungs(cands_bar, max_k=3))

    # Evaluate Branch 3: Cross-Event Identical-Stem Cumulative Deadline Inclusion (`eid_A != eid_B`)
    for (stem, orc), rows in sorted(deadline_by_key.items()):
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: (r["parsed_ymd"], float(r["end_ts"])))
        stem_hash = hashlib.sha256(f"{orc}:{stem}".encode("utf-8")).hexdigest()[:12]
        fkey = f"R0_IMP_CAL:{stem_hash}"
        hr = _hr(fkey)
        cands_cal: List[Dict[str, Any]] = []
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                ra, rb = rows[i], rows[j]
                if ra["event_id"] == rb["event_id"]:
                    continue
                if ra["condition_id"] and rb["condition_id"] and ra["condition_id"] == rb["condition_id"]:
                    continue
                if rb["parsed_ymd"] <= ra["parsed_ymd"] or (rb["end_ts"] - ra["end_ts"]) < 24.0 * 3600.0:
                    continue
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
                    sub_engine="CROSS_EVENT_DEADLINE_IMPLICATION_BOX",
                    cluster_id=fkey,
                    factor_key=fkey,
                    event_id=ra["event_id"],
                    legs_spec=[_ileg(ra, "NO", "politics"), _ileg(rb, "YES", "politics")],
                    nav_usd=nav_usd,
                    factor_headroom_usd=hr,
                    allow_maker_anchor=True,
                    extra_fields={
                        "implication_type": "CROSS_EVENT_DEADLINE",
                        "oracle": orc,
                        "deadline_early_ymd": ra["parsed_ymd"],
                        "deadline_late_ymd": rb["parsed_ymd"],
                    },
                )
                if cand is not None:
                    cands_cal.append(cand)
        results.extend(select_top_k_r0_rungs(cands_cal, max_k=3))

    return results


# ---------------------------------------------------------------------------
# PCL-139 Wave-12 Pure-R0 Revenue Expansion (`R0_41`..`R0_44`)
# ---------------------------------------------------------------------------

_SUBPERIOD_TOKEN_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("1H", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:1h|1st\s+half|first\s+half)(?=$|[\s:\-\)\]])", re.I)),
    ("2H", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:2h|2nd\s+half|second\s+half)(?=$|[\s:\-\)\]])", re.I)),
    ("1Q", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:1q|q1|1st\s+quarter|first\s+quarter)(?=$|[\s:\-\)\]])", re.I)),
    ("2Q", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:2q|q2|2nd\s+quarter|second\s+quarter)(?=$|[\s:\-\)\]])", re.I)),
    ("3Q", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:3q|q3|3rd\s+quarter|third\s+quarter)(?=$|[\s:\-\)\]])", re.I)),
    ("4Q", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:4q|q4|4th\s+quarter|fourth\s+quarter)(?=$|[\s:\-\)\]])", re.I)),
    ("1P", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:1p|p1|1st\s+period|first\s+period)(?=$|[\s:\-\)\]])", re.I)),
    ("2P", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:2p|p2|2nd\s+period|second\s+period)(?=$|[\s:\-\)\]])", re.I)),
    ("3P", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:3p|p3|3rd\s+period|third\s+period)(?=$|[\s:\-\)\]])", re.I)),
    ("SET1", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:set\s*1|1st\s+set|first\s+set)(?=$|[\s:\-\)\]])", re.I)),
    ("SET2", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:set\s*2|2nd\s+set|second\s+set)(?=$|[\s:\-\)\]])", re.I)),
    ("MAP1", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:map\s*1|game\s*1)(?=$|[\s:\-\)\]])", re.I)),
    ("MAP2", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:map\s*2|game\s*2)(?=$|[\s:\-\)\]])", re.I)),
    ("F5", re.compile(r"(?:(?<=^)|(?<=[\s:\-\(\[]))(?:first\s+5\s+innings|1st\s+5\s+innings|f5)(?=$|[\s:\-\)\]])", re.I)),
)

_PLAYER_PROP_KEYWORD_EXCLUSION_RE = re.compile(
    r"\b(?:rebounds?|assists?|3[\s-]?pointers?|threes?|steals?|blocks?|turnovers?|passing|rushing|"
    r"receiving|touchdowns?|interceptions?|completions?|sacks?|strikeouts?|hits\s+allowed|earned\s+runs|"
    r"shots\s+on\s+goal|saves|aces|double\s+faults|anytime|first\s+basket|double[\s-]?double|triple[\s-]?double)\b",
    re.I,
)

_TEAM_TOTAL_LINE_RE = re.compile(
    r"^\s*(?P<team>[A-Za-z0-9\.\'\-\s]{2,40}?)\s+team\s+total(?:\s+(?:points|goals|runs))?\s*[:\-]?\s*(?:o/u|over/under)\s*(?P<line>\d+(?:\.\d+)?)\s*$",
    re.I,
)
_SUBPERIOD_OU_LINE_RE = re.compile(
    r"(?:o/u|over/under|total(?:\s+(?:points|goals|runs|games|rounds))?)\s*[:\-]?\s*(?P<line>\d+(?:\.\d+)?)\s*$",
    re.I,
)
_SUBPERIOD_SPREAD_RE = re.compile(
    r"spread\s*[:\-]?\s*(?P<team>[A-Za-z0-9\.\'\-\s]{2,40}?)\s*\(\s*(?P<hcap>[+-]\d+(?:\.\d+)?)\s*\)",
    re.I,
)


def _is_half_integer_line(val: float) -> bool:
    return math.isfinite(val) and val > 0.0 and abs((abs(val) * 2.0) % 2.0 - 1.0) < 1e-6


def _extract_subperiod_key(text: str) -> str:
    hits = [code for code, pat in _SUBPERIOD_TOKEN_PATTERNS if pat.search(text)]
    uniq = sorted(set(hits))
    if len(uniq) == 1:
        return uniq[0]
    return "AMBIGUOUS" if len(uniq) > 1 else ""


def _parse_r0_41_corridor_leg(
    m: Mapping[str, Any],
    *,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
) -> Optional[Dict[str, Any]]:
    """
    Parses sub-period game totals (`1H`, `2H`, `1Q`..`4Q`, `1P`..`3P`, `Set 1`, `Map 1`, `F5`),
    team-total O/U ladders (`<Team> Team Total: O/U X.5`), and sub-period `.5` spreads.
    Strictly requires half-point `.5` hooks so integer push states are 100% impossible.
    """
    q = str(m.get("question") or "").strip()
    if not q or _PLAYER_PROP_KEYWORD_EXCLUSION_RE.search(q):
        return None
    outs_raw = parse_json_list_fn(m.get("outcomes")) if callable(parse_json_list_fn) else []
    outs = [str(x).strip() for x in (outs_raw or ())]
    if len(outs) != 2:
        return None
    yt, nt = "", ""
    if callable(extract_tokens_fn):
        try:
            t_pair = extract_tokens_fn(m)
            if isinstance(t_pair, (tuple, list)) and len(t_pair) >= 2:
                yt, nt = str(t_pair[0] or "").strip(), str(t_pair[1] or "").strip()
        except Exception:
            yt, nt = "", ""
    if (not yt or not nt) and callable(parse_json_list_fn):
        raw_tids = parse_json_list_fn(m.get("clobTokenIds"))
        if isinstance(raw_tids, (tuple, list)) and len(raw_tids) >= 2:
            yt, nt = str(raw_tids[0] or "").strip(), str(raw_tids[1] or "").strip()
    if not yt or not nt or yt == nt:
        return None
    o0_l, o1_l = outs[0].lower(), outs[1].lower()
    smt = str(m.get("sportsMarketType") or "").strip().lower()
    p_key = _extract_subperiod_key(q)
    if p_key == "AMBIGUOUS":
        return None

    # 1. Team-Total O/U (`<Team> Team Total: O/U X.5`, either full-game or sub-period)
    q_clean_p = q
    if p_key:
        for _c, _pat in _SUBPERIOD_TOKEN_PATTERNS:
            if _c == p_key:
                q_clean_p = _pat.sub(" ", q_clean_p).strip(" :-\t")
    m_tt = _TEAM_TOTAL_LINE_RE.match(q_clean_p) or _TEAM_TOTAL_LINE_RE.match(q)
    if m_tt or "team_total" in smt:
        if not m_tt:
            return None
        ln = _sf(m_tt.group("line"), 0.0)
        if not _is_half_integer_line(ln):
            return None
        t_norm = _norm_team(m_tt.group("team"))
        if len(t_norm) < 2 or t_norm in ("over", "under", "total", "game", "match"):
            return None
        if o0_l == "over" and o1_l == "under":
            over_tok, under_tok, over_side, under_side = yt, nt, "YES", "NO"
        elif o0_l == "under" and o1_l == "over":
            over_tok, under_tok, over_side, under_side = nt, yt, "NO", "YES"
        else:
            return None
        return {
            "kind": "TEAM_TOTAL_OU",
            "period": p_key or "FULL",
            "team_norm": t_norm,
            "line": round(ln, 2),
            "over_tok": over_tok,
            "under_tok": under_tok,
            "over_side": over_side,
            "under_side": under_side,
        }

    # Remaining branches require an explicit single sub-period marker (`1H`, `1Q`, `2Q`, `1P`, `SET1`, `MAP1`, `F5`)
    if not p_key:
        return None

    # 2. Sub-Period Handicap / Spread (`1H Spread: Team A (-2.5)`)
    m_sp = _SUBPERIOD_SPREAD_RE.search(q)
    if m_sp:
        hcap = _sf(m_sp.group("hcap"), 0.0)
        if not _is_half_integer_line(abs(hcap)):
            return None
        fav_team = _norm_team(m_sp.group("team"))
        o0_n, o1_n = _norm_team(outs[0]), _norm_team(outs[1])
        if not fav_team or not o0_n or not o1_n or o0_n == o1_n:
            return None
        if o0_n == fav_team or fav_team in o0_n or o0_n in fav_team:
            team_a, tok_a, side_a, hcap_a = o0_n, yt, "YES", hcap
            team_b, tok_b, side_b, hcap_b = o1_n, nt, "NO", -hcap
        elif o1_n == fav_team or fav_team in o1_n or o1_n in fav_team:
            team_a, tok_a, side_a, hcap_a = o1_n, nt, "NO", hcap
            team_b, tok_b, side_b, hcap_b = o0_n, yt, "YES", -hcap
        else:
            return None
        return {
            "kind": "SUBPERIOD_SPREAD",
            "period": p_key,
            "arms": (
                {"team_norm": team_a, "hcap": round(hcap_a, 2), "tok": tok_a, "side": side_a},
                {"team_norm": team_b, "hcap": round(hcap_b, 2), "tok": tok_b, "side": side_b},
            ),
        }

    # 3. Sub-Period Game Total O/U (`Rockets vs. Clippers: 1H O/U 115.5`)
    if " vs " not in q.lower() and " vs. " not in q.lower() and ":" not in q:
        return None
    if any(w in q.lower() for w in ("points o/u", "points:", "spread", "handicap", "moneyline", "winner")):
        if "vs" not in q.lower():
            return None
        if "spread" in q.lower() or "handicap" in q.lower():
            return None
    # Reject `Player Name: Points O/U 22.5` (no `vs` before `:`)
    head_before_colon = q.split(":", 1)[0].lower() if ":" in q else q.lower()
    if " vs " not in head_before_colon and " vs. " not in head_before_colon:
        return None
    m_ou = _SUBPERIOD_OU_LINE_RE.search(q)
    if not m_ou:
        return None
    ln_g = _sf(m_ou.group("line"), 0.0)
    if not _is_half_integer_line(ln_g):
        return None
    if o0_l == "over" and o1_l == "under":
        over_tok, under_tok, over_side, under_side = yt, nt, "YES", "NO"
    elif o0_l == "under" and o1_l == "over":
        over_tok, under_tok, over_side, under_side = nt, yt, "NO", "YES"
    else:
        return None
    return {
        "kind": "SUBPERIOD_TOTAL_OU",
        "period": p_key,
        "team_norm": "",
        "line": round(ln_g, 2),
        "over_tok": over_tok,
        "under_tok": under_tok,
        "over_side": over_side,
        "under_side": under_side,
    }


def evaluate_r0_41_subperiod_and_team_total_corridor_boxes(
    events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX` (PCL-139, Pure-R0 Sub-Period & Team-Total Dominance):
      - Evaluates half-integer `.5` O/U dominance ladders (`UNDER(X_high) + OVER(X_low)` for `X_low < X_high`,
        paying `$1.00` outside `(X_low, X_high)` and `$2.00` inside!) across:
          1. Sub-Period Game Totals (`1H`, `2H`, `1Q`..`4Q`, `1P`..`3P`, `Set 1`, `Map 1`, `F5`),
          2. Team-Total O/U Ladders (`<Team> Team Total: O/U X.5`),
          3. Sub-Period Opposite-Team Spread Corridors (`Team A (-S_tight) + Team B (+S_wide)` for `0 < S_tight < S_wide`).
    """
    if not events or not books:
        return []
    results: List[Dict[str, Any]] = []
    seen_eids: Set[str] = set()
    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        eid = str(ev.get("id") or ev.get("ml_event_id") or "").strip()
        if not eid or eid in seen_eids:
            continue
        seen_eids.add(eid)
        raw_mkts = (
            list(ev.get("markets") or ())
            + list(ev.get("submarkets") or ())
            + list(ev.get("t7b_submarkets") or ())
        )
        if len(raw_mkts) < 2:
            continue
        ou_groups: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
        sp_groups: Dict[str, List[Dict[str, Any]]] = {}
        seen_mids: Set[str] = set()
        ev_gs = parse_iso_ts_r0(ev.get("startTime") or ev.get("gameStartTime"))
        for m in raw_mkts:
            if not isinstance(m, Mapping) or not is_clean_r0_market(m):
                continue
            mid = str(m.get("id") or "").strip()
            if not mid or mid in seen_mids:
                continue
            end_ts = parse_iso_ts_r0(m.get("endDate") or ev.get("endDate"))
            tte_d = (end_ts - float(now_ts)) / 86400.0 if end_ts > float(now_ts) else 0.5
            if not (0.005 <= tte_d <= 14.0):
                continue
            gs = parse_iso_ts_r0(m.get("gameStartTime")) or ev_gs
            parsed = _parse_r0_41_corridor_leg(
                m, parse_json_list_fn=parse_json_list_fn, extract_tokens_fn=extract_tokens_fn
            )
            if parsed is None:
                continue
            seen_mids.add(mid)
            ov = infer_r0_order_version(m)
            base_m = {
                "m": m,
                "market_id": mid,
                "condition_id": str(m.get("conditionId") or ""),
                "question": str(m.get("question") or ""),
                "end_ts": end_ts,
                "tte_days": tte_d,
                "gs_ts": gs,
                "ov": ov,
            }
            if parsed["kind"] in ("SUBPERIOD_TOTAL_OU", "TEAM_TOTAL_OU"):
                if parsed["over_tok"] in books and parsed["under_tok"] in books:
                    ou_groups.setdefault(
                        (parsed["kind"], parsed["period"], parsed["team_norm"]),
                        [],
                    ).append({**base_m, **parsed})
            elif parsed["kind"] == "SUBPERIOD_SPREAD":
                a0, a1 = parsed["arms"]
                if a0["tok"] in books and a1["tok"] in books:
                    sp_groups.setdefault(parsed["period"], []).append({**base_m, **parsed})

        fkey = f"R0_SUBCOR:{eid}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        ev_cands: List[Dict[str, Any]] = []

        def _mk_sleg(rec: Mapping[str, Any], tok: str, side: str) -> Dict[str, Any]:
            return _attach_market_vol24({
                "market_id": rec["market_id"],
                "condition_id": rec["condition_id"],
                "event_id": eid,
                "question": rec["question"],
                "side": side,
                "token_id": tok,
                "book": books[tok],
                "fees_enabled": rec["m"].get("feesEnabled"),
                "fee_type": rec["m"].get("feeType"),
                "fee_schedule": rec["m"].get("feeSchedule") or rec["m"].get("fee_schedule"),
                "tick_size": rec["m"].get("orderPriceMinTickSize") or rec["m"].get("minimum_tick_size"),
                "category": "sports",
                "neg_risk": bool(rec["m"].get("negRisk", False)),
                "order_version": rec["ov"],
                "end_ts": rec["end_ts"],
                "tte_days": rec["tte_days"],
            }, rec["m"])

        for (k_kind, period_k, team_k), rows in sorted(ou_groups.items()):
            if len(rows) < 2:
                continue
            rows.sort(key=lambda r: float(r["line"]))
            for i in range(len(rows)):
                for j in range(i + 1, len(rows)):
                    rl, rh = rows[i], rows[j]
                    if float(rh["line"]) <= float(rl["line"]) + 0.25:
                        continue
                    if rl["condition_id"] and rh["condition_id"] and rl["condition_id"] == rh["condition_id"]:
                        continue
                    gs_pair = max(_sf(rl["gs_ts"], 0.0), _sf(rh["gs_ts"], 0.0))
                    is_pregame = (gs_pair <= 0.0) or ((gs_pair - float(now_ts)) >= 180.0)
                    cand = evaluate_r0_multi_leg_box(
                        track_id="R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
                        sub_engine=f"{k_kind}_{period_k}_BOX",
                        cluster_id=f"{fkey}:{period_k}:{team_k or 'TOT'}",
                        factor_key=fkey,
                        event_id=eid,
                        legs_spec=[
                            _mk_sleg(rh, rh["under_tok"], rh["under_side"]),
                            _mk_sleg(rl, rl["over_tok"], rl["over_side"]),
                        ],
                        nav_usd=nav_usd,
                        factor_headroom_usd=hr,
                        allow_maker_anchor=is_pregame,
                        game_start_ts=gs_pair if is_pregame else 0.0,
                        allow_inplay=(not is_pregame),
                        extra_fields={
                            "corridor_kind": k_kind,
                            "period": period_k,
                            "line_low": rl["line"],
                            "line_high": rh["line"],
                        },
                    )
                    if cand is not None and (is_pregame or cand.get("r0_execution_mode") == "R0_TAKER_BOX"):
                        ev_cands.append(cand)

        for period_k, srows in sorted(sp_groups.items()):
            if len(srows) < 2:
                continue
            for i in range(len(srows)):
                for j in range(i + 1, len(srows)):
                    r1, r2 = srows[i], srows[j]
                    if r1["condition_id"] and r2["condition_id"] and r1["condition_id"] == r2["condition_id"]:
                        continue
                    gs_pair = max(_sf(r1["gs_ts"], 0.0), _sf(r2["gs_ts"], 0.0))
                    is_pregame = (gs_pair <= 0.0) or ((gs_pair - float(now_ts)) >= 180.0)
                    for arm1 in r1["arms"]:
                        for arm2 in r2["arms"]:
                            if arm1["team_norm"] == arm2["team_norm"]:
                                continue
                            # Dominance: Team1 (-S_tight) + Team2 (+S_wide) where 0 < S_tight < S_wide -> arm1.hcap < 0 < arm2.hcap and arm1.hcap + arm2.hcap >= 0.5
                            if (float(arm1["hcap"]) + float(arm2["hcap"])) < -1e-6:
                                continue
                            # At least one must be favorite (<0) or both positive/+0.5 handicaps on opposite teams
                            cand_sp = evaluate_r0_multi_leg_box(
                                track_id="R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
                                sub_engine=f"SUBPERIOD_SPREAD_{period_k}_BOX",
                                cluster_id=f"{fkey}:{period_k}:SP",
                                factor_key=fkey,
                                event_id=eid,
                                legs_spec=[
                                    _mk_sleg(r1, arm1["tok"], arm1["side"]),
                                    _mk_sleg(r2, arm2["tok"], arm2["side"]),
                                ],
                                nav_usd=nav_usd,
                                factor_headroom_usd=hr,
                                allow_maker_anchor=is_pregame,
                                game_start_ts=gs_pair if is_pregame else 0.0,
                                allow_inplay=(not is_pregame),
                                extra_fields={
                                    "corridor_kind": "SUBPERIOD_SPREAD",
                                    "period": period_k,
                                    "hcap_a": arm1["hcap"],
                                    "hcap_b": arm2["hcap"],
                                },
                            )
                            if cand_sp is not None and (is_pregame or cand_sp.get("r0_execution_mode") == "R0_TAKER_BOX"):
                                ev_cands.append(cand_sp)

        results.extend(select_top_k_r0_rungs(ev_cands, max_k=3))
    return results


def evaluate_r0_42_negrisk_favorite_triple_and_tail_convert(
    events: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT` (PCL-139, Pure-R0 Verified Atomic Convert + Free-Tail Monetizer):
      - Scans `N >= 4`-outcome `negRisk=True` slates (`0.01 <= tte_d <= 730.0`) where EVERY candidate leg
        carries a contractually verified 31-byte `NegRiskAdapter` `question_index` (`0..255`).
      - Strictly enforces instant-convert cash profitability BEFORE free-tail bonus (`max_box_cost <= (1 - fee_bips) - 0.009`),
        attaches sorted `free_tail_yes_tokens` across the `N - 2` zero-cost residual outcomes for passive `0%`-fee
        `postOnly` SELL monetization, and seamlessly upgrades to `m=3` (`$2.00 * q` `pUSD`) in live execution
        whenever the wallet holds an unboxed 3rd `NO` leg on the same `negRiskMarketID`.
    """
    if not events or not books:
        return []
    results: List[Dict[str, Any]] = []
    seen_eids: Set[str] = set()
    for ev in events:
        if not isinstance(ev, Mapping) or not bool(ev.get("negRisk")):
            continue
        eid = str(ev.get("id") or "").strip()
        if not eid or eid in seen_eids:
            continue
        seen_eids.add(eid)
        tl = str(ev.get("title") or "").lower()
        if "kmia" in tl or "hko.gov.hk" in tl or "hong kong" in tl:
            continue
        if "miami" in tl and any(w in tl for w in ("temp", "°", "degree", "fahrenheit", "celsius", "weather", "high", "low")):
            continue
        raw_mkts = [m for m in (ev.get("markets") or ()) if isinstance(m, Mapping)]
        if len(raw_mkts) < 4:
            continue

        is_wx = any(w in tl for w in ("temperature", "highest temp"))
        is_cnt = any(w in tl for w in ("how many", "tweets", "posts", "mentions"))
        is_fed = any(w in tl for w in ("fed decision", "fed interest", "fomc", "rate cut", "ecb ", "bank of japan"))
        is_cry = any(w in tl for w in ("bitcoin", "ethereum", "solana", "xrp", "btc", "eth"))
        cat = "weather" if is_wx else ("mentions" if is_cnt else ("economics" if is_fed else ("crypto" if is_cry else "politics")))

        ev_nrm_id = str(ev.get("negRiskMarketID") or ev.get("neg_risk_market_id") or "").strip().lower()
        verified_legs: List[Dict[str, Any]] = []
        min_gs_ts = 0.0
        for m in raw_mkts:
            if m.get("negRisk") is not True:
                continue
            m_nrm_id = str(m.get("negRiskMarketID") or ev_nrm_id).strip().lower()
            if not m_nrm_id or (ev_nrm_id and m_nrm_id != ev_nrm_id):
                continue
            if not is_clean_r0_market(m, block_weather_kmia=True, reject_placeholders=True):
                continue
            q_idx = extract_verified_negrisk_question_index(m, m_nrm_id)
            if q_idx is None:
                continue
            yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts_r0(m.get("endDate") or ev.get("endDate"))
            tte_d = (end_ts - float(now_ts)) / 86400.0 if end_ts > float(now_ts) else 0.0
            if not (0.01 <= tte_d <= 730.0):
                continue
            gs = parse_iso_ts_r0(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            if gs > 0.0:
                min_gs_ts = gs if min_gs_ts <= 0.0 else min(min_gs_ts, gs)
            has_exp_v24, v24_val = _extract_leg_vol24_info(m)
            verified_legs.append({
                "m": m,
                "market_id": str(m.get("id") or ""),
                "condition_id": str(m.get("conditionId") or ""),
                "nrm_id": m_nrm_id,
                "q_idx": int(q_idx),
                "question": str(m.get("question") or ""),
                "end_ts": end_ts,
                "tte_days": tte_d,
                "yt": yt,
                "nt": nt,
                "yb": books[yt],
                "nb": books[nt],
                "order_version": infer_r0_order_version(m),
                "_has_explicit_vol24": has_exp_v24,
                "volume24hr": v24_val,
                "exp_low_vol": bool(has_exp_v24 and v24_val < 100.0 - 1e-9),
            })

        if len(verified_legs) < 4:
            continue
        if len({vl["nrm_id"] for vl in verified_legs}) != 1 or len({vl["q_idx"] for vl in verified_legs}) != len(verified_legs):
            continue
        if min_gs_ts > 0.0 and (min_gs_ts - float(now_ts)) < 180.0:
            continue

        ranked_legs = sorted(
            verified_legs,
            key=lambda x: (1 if x["exp_low_vol"] else 0, float(x["nb"].best_ask), -_sf(x["volume24hr"], 0.0)),
        )[:10]
        fkey = f"R0_NR42:{eid}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        cands_42: List[Dict[str, Any]] = []
        for i in range(len(ranked_legs)):
            for j in range(i + 1, len(ranked_legs)):
                a, b = ranked_legs[i], ranked_legs[j]
                if a["q_idx"] == b["q_idx"]:
                    continue
                nr_fee_bips = max(
                    0,
                    int(_sf(a["m"].get("negRiskFeeBips") or a["m"].get("negrisk_fee_bips"), 0.0)),
                    int(_sf(b["m"].get("negRiskFeeBips") or b["m"].get("negrisk_fee_bips"), 0.0)),
                    int(_sf(ev.get("negRiskFeeBips") or ev.get("negrisk_fee_bips"), 0.0)),
                )
                if nr_fee_bips >= 500:
                    continue
                net_conv_unit = 1.0 - (nr_fee_bips / 10000.0)
                cap_42 = round(min(0.991, net_conv_unit - 0.009), 5)
                if cap_42 < 0.90:
                    continue
                tail_list: List[Dict[str, Any]] = []
                tail_yes_val = 0.0
                for tl_rec in verified_legs:
                    if tl_rec["q_idx"] in (a["q_idx"], b["q_idx"]):
                        continue
                    t_ask = float(tl_rec["yb"].best_ask) if getattr(tl_rec["yb"], "asks", None) else 0.0
                    t_bid = float(tl_rec["yb"].best_bid) if getattr(tl_rec["yb"], "bids", None) else 0.0
                    tail_yes_val += max(0.0, t_bid)
                    if t_ask >= 0.015:
                        tail_list.append({
                            "market_id": tl_rec["market_id"],
                            "token_id": tl_rec["yt"],
                            "question_index": int(tl_rec["q_idx"]),
                            "ask_px": round(t_ask, 4),
                        })
                if not tail_list:
                    continue
                tail_list.sort(key=lambda x: -float(x["ask_px"]))
                la_42 = _attach_market_vol24({
                    "market_id": a["market_id"],
                    "condition_id": a["condition_id"],
                    "event_id": eid,
                    "question": a["question"],
                    "side": "NO",
                    "token_id": a["nt"],
                    "book": a["nb"],
                    "fees_enabled": a["m"].get("feesEnabled"),
                    "fee_type": a["m"].get("feeType"),
                    "fee_schedule": a["m"].get("feeSchedule") or a["m"].get("fee_schedule"),
                    "tick_size": a["m"].get("orderPriceMinTickSize") or a["m"].get("minimum_tick_size"),
                    "category": cat,
                    "neg_risk": True,
                    "neg_risk_market_id": a["nrm_id"],
                    "neg_risk_fee_bips": nr_fee_bips,
                    "question_index": int(a["q_idx"]),
                    "order_version": a["order_version"],
                    "end_ts": a["end_ts"],
                    "tte_days": a["tte_days"],
                }, a["m"])
                lb_42 = _attach_market_vol24({
                    "market_id": b["market_id"],
                    "condition_id": b["condition_id"],
                    "event_id": eid,
                    "question": b["question"],
                    "side": "NO",
                    "token_id": b["nt"],
                    "book": b["nb"],
                    "fees_enabled": b["m"].get("feesEnabled"),
                    "fee_type": b["m"].get("feeType"),
                    "fee_schedule": b["m"].get("feeSchedule") or b["m"].get("fee_schedule"),
                    "tick_size": b["m"].get("orderPriceMinTickSize") or b["m"].get("minimum_tick_size"),
                    "category": cat,
                    "neg_risk": True,
                    "neg_risk_market_id": b["nrm_id"],
                    "neg_risk_fee_bips": nr_fee_bips,
                    "question_index": int(b["q_idx"]),
                    "order_version": b["order_version"],
                    "end_ts": b["end_ts"],
                    "tte_days": b["tte_days"],
                }, b["m"])
                cand = evaluate_r0_multi_leg_box(
                    track_id="R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
                    sub_engine="NEGRISK_VERIFIED_TAIL_CONVERT_BOX",
                    cluster_id=fkey,
                    factor_key=fkey,
                    event_id=eid,
                    legs_spec=[la_42, lb_42],
                    nav_usd=nav_usd,
                    factor_headroom_usd=hr,
                    max_box_cost_override=cap_42,
                    allow_maker_anchor=True,
                    game_start_ts=min_gs_ts if min_gs_ts > 0.0 else 0.0,
                    extra_fields={
                        "negrisk_instant_convert_eligible": True,
                        "convert_m_legs": 2,
                        "negrisk_clean_outcome_count": len(verified_legs),
                        "neg_risk_market_id": a["nrm_id"],
                        "neg_risk_fee_bips": nr_fee_bips,
                        "question_indices": [int(a["q_idx"]), int(b["q_idx"])],
                        "free_tail_yes_tokens": tail_list[:6],
                        "free_tail_yes_bid_sum": round(tail_yes_val, 4),
                    },
                )
                if cand is not None:
                    cands_42.append(cand)
        results.extend(select_top_k_r0_rungs(cands_42, max_k=3))
    return results


_R0_43_AMBIGUOUS_TOKEN_RE = re.compile(
    r"\b(?:other|someone\s+else|another|field|none\s+of|any\s+other|placeholder|this\s+market)\b",
    re.I,
)


def _normalize_r0_43_exact_question(q: str) -> str:
    s = re.sub(r"[^a-z0-9$%\.]+", " ", str(q or "").lower()).strip()
    return " ".join(s.split())


def evaluate_r0_43_cross_structure_standalone_negrisk_parity_boxes(
    markets: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
) -> List[Dict[str, Any]]:
    """
    `R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX` (PCL-139, Pure-R0 Standalone-vs-NegRisk Parity):
      - Pairs a standalone binary contract (`negRisk == False`) against the contractually identical
        outcome rung inside a `NegRisk` slate (`negRisk == True`, `cid_A != cid_B`):
          * Branch 1: Exact `(comp_id, comp_fam, team_norm, stage_rank, season_year)` match via
            `_parse_r0_40_sports_advancement_contract` (`season_year` explicitly verified on both).
          * Branch 2: Exact normalized proposition text (`>= 24` chars) + identical explicit oracle +
            `abs(end_ts_A - end_ts_B) <= 18h`.
      - Evaluates BOTH `YES(Standalone) + NO(NegRisk)` and `NO(Standalone) + YES(NegRisk)` (`V_T(w) == $1.00` for all `w`).
    """
    if not markets or not books:
        return []
    standalone_sp: Dict[Tuple[str, str, str, int, int], List[Dict[str, Any]]] = {}
    negrisk_sp: Dict[Tuple[str, str, str, int, int], List[Dict[str, Any]]] = {}
    standalone_exact: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    negrisk_exact: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    seen_mids: Set[str] = set()

    for m in markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m, block_weather_kmia=True, reject_placeholders=True):
            continue
        mid = str(m.get("id") or "").strip()
        cid = str(m.get("conditionId") or "").strip()
        if not mid or not cid or mid in seen_mids:
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt not in books or nt not in books:
            continue
        q = str(m.get("question") or "").strip()
        if not q or _R0_43_AMBIGUOUS_TOKEN_RE.search(q):
            continue
        end_ts = parse_iso_ts_r0(m.get("endDate"))
        tte_d = (end_ts - float(now_ts)) / 86400.0 if end_ts > float(now_ts) else 0.0
        if not (0.02 <= tte_d <= 210.0):
            continue
        seen_mids.add(mid)
        is_nr = bool(m.get("negRisk", False))
        et = str(m.get("_event_title") or "").strip()
        gt = str(m.get("groupItemTitle") or "").strip()
        eid = str(m.get("_event_id") or m.get("eventId") or mid)
        orc = extract_r0_oracle_tag(m, "")
        rec = {
            "m": m,
            "market_id": mid,
            "condition_id": cid,
            "event_id": eid,
            "question": q,
            "oracle": orc,
            "neg_risk": is_nr,
            "end_ts": end_ts,
            "tte_days": tte_d,
            "yt": yt,
            "nt": nt,
            "yb": books[yt],
            "nb": books[nt],
            "ov": infer_r0_order_version(m),
        }
        sp_adv = _parse_r0_40_sports_advancement_contract(q, et, gt)
        if sp_adv is not None and sp_adv.get("season_year") is not None:
            sp_k = (
                str(sp_adv["comp_id"]),
                str(sp_adv["comp_fam"]),
                str(sp_adv["team_norm"]),
                int(sp_adv["stage_rank"]),
                int(sp_adv["season_year"]),
            )
            (negrisk_sp if is_nr else standalone_sp).setdefault(sp_k, []).append(rec)
        q_norm = _normalize_r0_43_exact_question(q)
        if len(q_norm) >= 24 and orc and orc != "GENERIC" and not orc.startswith("EVENT:"):
            (negrisk_exact if is_nr else standalone_exact).setdefault((q_norm, orc), []).append(rec)

    def _pleg(rec: Mapping[str, Any], side: str, cat: str) -> Dict[str, Any]:
        isy = side == "YES"
        return _attach_market_vol24({
            "market_id": rec["market_id"],
            "condition_id": rec["condition_id"],
            "event_id": rec["event_id"],
            "question": rec["question"],
            "side": side,
            "token_id": rec["yt"] if isy else rec["nt"],
            "book": rec["yb"] if isy else rec["nb"],
            "fees_enabled": rec["m"].get("feesEnabled"),
            "fee_type": rec["m"].get("feeType"),
            "fee_schedule": rec["m"].get("feeSchedule") or rec["m"].get("fee_schedule"),
            "tick_size": rec["m"].get("orderPriceMinTickSize") or rec["m"].get("minimum_tick_size"),
            "category": cat,
            "neg_risk": bool(rec["neg_risk"]),
            "order_version": rec["ov"],
            "end_ts": rec["end_ts"],
            "tte_days": rec["tte_days"],
        }, rec["m"])

    results: List[Dict[str, Any]] = []
    seen_pairs: Set[Tuple[str, str]] = set()

    for sp_k in sorted(set(standalone_sp.keys()) & set(negrisk_sp.keys())):
        fkey = f"R0_XNR_SP:{sp_k[0]}:{sp_k[2][:18]}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        cands_k: List[Dict[str, Any]] = []
        for rs in standalone_sp[sp_k]:
            for rn in negrisk_sp[sp_k]:
                if rs["condition_id"] == rn["condition_id"] or abs(rs["end_ts"] - rn["end_ts"]) > 7.0 * 86400.0:
                    continue
                pk = tuple(sorted((rs["market_id"], rn["market_id"])))
                if pk in seen_pairs:
                    continue
                seen_pairs.add(pk)
                for s_st, s_nr in (("YES", "NO"), ("NO", "YES")):
                    c = evaluate_r0_multi_leg_box(
                        track_id="R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
                        sub_engine="SPORTS_STANDALONE_VS_NEGRISK_PARITY_BOX",
                        cluster_id=fkey,
                        factor_key=fkey,
                        event_id=rs["event_id"],
                        legs_spec=[_pleg(rs, s_st, "sports"), _pleg(rn, s_nr, "sports")],
                        nav_usd=nav_usd,
                        factor_headroom_usd=hr,
                        allow_maker_anchor=True,
                        extra_fields={"parity_type": "SPORTS_PROPOSITION", "league": sp_k[0], "team_norm": sp_k[2]},
                    )
                    if c is not None:
                        cands_k.append(c)
        results.extend(select_top_k_r0_rungs(cands_k, max_k=2))

    for ex_k in sorted(set(standalone_exact.keys()) & set(negrisk_exact.keys())):
        q_hash = hashlib.sha256(f"{ex_k[1]}:{ex_k[0]}".encode("utf-8")).hexdigest()[:12]
        fkey = f"R0_XNR_EX:{q_hash}"
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        cands_e: List[Dict[str, Any]] = []
        for rs in standalone_exact[ex_k]:
            for rn in negrisk_exact[ex_k]:
                if rs["condition_id"] == rn["condition_id"] or abs(rs["end_ts"] - rn["end_ts"]) > 18.0 * 3600.0:
                    continue
                pk = tuple(sorted((rs["market_id"], rn["market_id"])))
                if pk in seen_pairs:
                    continue
                seen_pairs.add(pk)
                for s_st, s_nr in (("YES", "NO"), ("NO", "YES")):
                    c = evaluate_r0_multi_leg_box(
                        track_id="R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
                        sub_engine="EXACT_STANDALONE_VS_NEGRISK_PARITY_BOX",
                        cluster_id=fkey,
                        factor_key=fkey,
                        event_id=rs["event_id"],
                        legs_spec=[_pleg(rs, s_st, "politics"), _pleg(rn, s_nr, "politics")],
                        nav_usd=nav_usd,
                        factor_headroom_usd=hr,
                        allow_maker_anchor=True,
                        extra_fields={"parity_type": "EXACT_QUESTION", "oracle": ex_k[1]},
                    )
                    if c is not None:
                        cands_e.append(c)
        results.extend(select_top_k_r0_rungs(cands_e, max_k=2))

    return results


_R0_44_SCALAR_CMP_RE = re.compile(
    r"(?:\b(above|over|greater\s+than|higher\s+than|more\s+than|at\s+least|below|under|less\s+than|lower\s+than|fewer\s+than|at\s+most)\s*(\$)?\s*(-?\d+(?:\.\d+)?)\s*(%|k|m|b|bps)?\b"
    r"|(?<![a-z0-9])(\$)?\s*(-?\d+(?:\.\d+)?)\s*(%|k|m|b|bps)?\s+\b(or\s+higher|or\s+more|or\s+above|or\s+lower|or\s+less|or\s+below)\b)",
    re.I,
)


def _parse_r0_44_scalar_threshold_and_stem(question: str) -> Optional[Tuple[str, float, str]]:
    """
    PCL-141 (`R0_44`): Fail-closed monotone scalar/currency/unit threshold parser (`$`, `%`, `k`, `m`, `b`, `bps`):
      - Rejects negations (`not`, `n't`, `never`, `fail to`), range/point contracts (`between`, `exactly`, `X to Y`),
        and path-dependent barrier phrasing (`dip`, `touch`, `hit $`, `reach $`).
      - Masks ONLY the single matched comparative threshold clause so any asset/tenor/metric differences stay in `stem`.
    """
    q = str(question or "").strip()
    ql = f" {q.lower()} "
    if any(neg in ql for neg in (" not ", "n't ", "never ", "fail to ", "without ")):
        return None
    q_clean = re.sub(
        r"\b(month|year|quarter)[\s-]+over[\s-]+(month|year|quarter)\b",
        lambda m: f"{m.group(1)}_yoy_{m.group(2)}",
        q.lower().replace(",", ""),
    )
    if re.search(r"\b(?:between|exactly|dip|touch)\b", q_clean):
        return None
    if any(bp in q_clean for bp in ("hit $", "reach $")):
        return None
    if re.search(r"(?<![a-z0-9])\$?-?\d+(?:\.\d+)?%?\s*(?:to|–|—)\s*\$?-?\d+(?:\.\d+)?%?", q_clean):
        return None
    matches = list(_R0_44_SCALAR_CMP_RE.finditer(q_clean))
    if len(matches) != 1:
        return None
    mm = matches[0]
    cmp_w = (mm.group(1) or mm.group(8) or "").lower()
    cur_s = (mm.group(2) or mm.group(5) or "").lower()
    num_s = mm.group(3) or mm.group(6) or ""
    unit_s = (mm.group(4) or mm.group(7) or "").lower()
    val = float(num_s)
    if unit_s == "k":
        val *= 1_000.0
    elif unit_s == "m":
        val *= 1_000_000.0
    elif unit_s == "b":
        val *= 1_000_000_000.0
    direc = "less" if any(w in cmp_w for w in ("below", "under", "less", "lower", "fewer", "at most")) else "greater"
    dim_unit = unit_s if unit_s in ("%", "bps") else ""
    stem = q_clean[: mm.start()] + f" CMP_THR_{cur_s}_{dim_unit} " + q_clean[mm.end() :]
    stem = " ".join(re.sub(r"[^a-z0-9_$]+", " ", stem).split())
    if len(stem) < 10:
        return None
    return stem, val, direc


def evaluate_r0_44_hedged_lp_reward_complete_set_shield(
    markets: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    rewards_by_mid: Mapping[str, Any],
    *,
    now_ts: float,
    nav_usd: float = DEFAULT_R0_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    extract_tokens_fn: Any = None,
    watchlist_near_arb_scan: bool = False,
) -> List[Dict[str, Any]]:
    """
    `R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD` (PCL-139 + PCL-140 + PCL-141, Pure-R0 Hedged LP Reward Shield):
      - Resolves the CTF single-condition orderbook mirror contradiction (`bb_YES + ba_NO === 1.0000` on live binary books)
        by hedging the LP-reward-scoring `0%`-fee `postOnly` maker leg (`|midpoint - lim_px_a| <= rewards_max_spread - 0.001`,
        `q >= rewards_min_size`, `daily_pool_usd >= $20`, `0 < rewards_min_size <= 50`) against an INDEPENDENT cross-condition
        Pure-R0 partner (`condition_b != condition_a`, where books are separate and NOT `1 - p` mirrors!):
          * Mode A (`LP_REWARD_NEGRISK_2NO_CONVERT_SHIELD`, `35%` NAV): Verified multi-outcome `NegRisk` `NO_i + NO_j` (`i != j`)
            with `<5s` post-fill `NegRiskAdapter.convertPositions(m=2)` -> `$1.00 pUSD` + zero-cost `free_tail_yes_tokens`.
          * Mode B (`LP_REWARD_DEADLINE_CALENDAR_SHIELD` / `LP_REWARD_STRIKE_DOMINANCE_SHIELD` /
            `LP_REWARD_DISJOINT_RANGE_2NO_SHIELD` / `LP_REWARD_CROSS_STRUCTURE_PARITY_SHIELD`, `15%/25%` NAV, `<=45d` TTE):
            Verified cross-condition dominance or parity (`V_T(w) >= $1.00` across all `w`).
          * Mode C (`LP_REWARD_COMPLETE_SET_MAKER_SHIELD`, `35%` NAV): Single-condition `YES + NO` `<5s` `CTF.mergePositions`
            when non-mirrored/crossed `bb_a + ba_h <= max_cost` holds.
    """
    if not markets or not books or not rewards_by_mid:
        return []

    def _lookup_rw(mid_s: str, cid_s: str) -> Optional[Tuple[float, float, float]]:
        rw_obj = rewards_by_mid.get(mid_s) or rewards_by_mid.get(cid_s) or rewards_by_mid.get(cid_s.lower())
        if not isinstance(rw_obj, Mapping):
            return None
        p_u = _sf(
            rw_obj.get("daily_pool_usd")
            or rw_obj.get("rewards_daily_rate")
            or rw_obj.get("rewardsDailyRate")
            or rw_obj.get("rate_per_day"),
            0.0,
        )
        m_s = _sf(rw_obj.get("rewards_min_size") or rw_obj.get("rewardsMinSize") or rw_obj.get("min_size"), 0.0)
        raw_sp = _sf(rw_obj.get("rewards_max_spread") or rw_obj.get("rewardsMaxSpread"), 0.0)
        sp_c = _sf(rw_obj.get("rewards_max_spread_cents"), (raw_sp * 100.0) if (0.0 < raw_sp <= 0.50) else raw_sp)
        if p_u < 20.0 - 1e-9 or not (0.0 < m_s <= 50.0) or sp_c < 1.5 - 1e-9:
            return None
        return p_u, m_s, sp_c

    def _lookup_post_clinch_rw(mid_s: str, cid_s: str, m_obj: Mapping[str, Any]) -> Optional[Tuple[float, float, float]]:
        rw_obj = rewards_by_mid.get(mid_s) or rewards_by_mid.get(cid_s) or rewards_by_mid.get(cid_s.lower())
        if not isinstance(rw_obj, Mapping):
            return None
        p_u = _sf(
            rw_obj.get("daily_pool_usd")
            or rw_obj.get("rewards_daily_rate")
            or rw_obj.get("rewardsDailyRate")
            or rw_obj.get("rate_per_day"),
            0.0,
        )
        m_s = _sf(
            rw_obj.get("rewards_min_size")
            or rw_obj.get("rewardsMinSize")
            or rw_obj.get("min_size")
            or m_obj.get("rewardsMinSize"),
            0.0,
        )
        raw_sp = _sf(
            rw_obj.get("rewards_max_spread")
            or rw_obj.get("rewardsMaxSpread")
            or m_obj.get("rewardsMaxSpread"),
            0.0,
        )
        sp_c = _sf(rw_obj.get("rewards_max_spread_cents"), (raw_sp * 100.0) if (0.0 < raw_sp <= 0.50) else raw_sp)
        if p_u <= 0.0 or m_s <= 0.0 or sp_c <= 0.0:
            return None
        return p_u, m_s, sp_c

    # ------------------------------------------------------------------
    # Mode D (PCL-174): Post-Clinch / UMA-Proposed Zero-Risk Reward Farming (`POST_CLINCH_REWARD_SHIELD`)
    # ------------------------------------------------------------------
    post_clinch_cands: List[Dict[str, Any]] = []
    if not watchlist_near_arb_scan:
        seen_pc_mids: Set[str] = set()
        pc_rem_by_eid: Dict[str, float] = {}
        evt_cap_pc_usd = round(0.15 * float(nav_usd), 6)
        for m in markets:
            if not isinstance(m, Mapping) or not is_clean_r0_market(m, block_weather_kmia=True, reject_placeholders=True):
                continue
            uma_pc = str(m.get("umaResolutionStatus") or m.get("uma_status") or "").strip().lower()
            if uma_pc != "proposed":
                continue
            mid_pc = str(m.get("id") or m.get("market_id") or "").strip()
            cid_pc = str(m.get("conditionId") or m.get("condition_id") or "").strip()
            if not mid_pc or mid_pc in FROZEN_KMIA_MARKET_IDS or not cid_pc or mid_pc in seen_pc_mids:
                continue
            rw_pc = _lookup_post_clinch_rw(mid_pc, cid_pc, m)
            if rw_pc is None:
                continue
            yt_pc, nt_pc = extract_verified_yes_no_tokens(m, extract_tokens_fn)
            if not yt_pc or not nt_pc or yt_pc == nt_pc:
                continue
            seen_pc_mids.add(mid_pc)
            pool_pc, min_sz_pc, max_sp_c_pc = rw_pc
            max_sp_pc = max_sp_c_pc / 100.0
            yb_pc = coerce_r0_l2_book_view(books.get(yt_pc), yt_pc)
            nb_pc = coerce_r0_l2_book_view(books.get(nt_pc), nt_pc)

            outs_pc = [x.lower() for x in _parse_json_str_list(m.get("outcomes"))]
            pxs_pc = _parse_json_str_list(m.get("outcomePrices"))
            p_yes_gamma: Optional[float] = None
            p_no_gamma: Optional[float] = None
            if len(pxs_pc) >= 2:
                if outs_pc == ["no", "yes"]:
                    p_no_gamma, p_yes_gamma = _sf(pxs_pc[0], -1.0), _sf(pxs_pc[1], -1.0)
                else:
                    p_yes_gamma, p_no_gamma = _sf(pxs_pc[0], -1.0), _sf(pxs_pc[1], -1.0)

            win_side = ""
            win_tok = ""
            win_bk: Any = None
            for s_lbl, s_tok, s_bk, o_bk, p_gam in (
                ("YES", yt_pc, yb_pc, nb_pc, p_yes_gamma),
                ("NO", nt_pc, nb_pc, yb_pc, p_no_gamma),
            ):
                if s_bk is None or not getattr(s_bk, "bids", None) or not getattr(s_bk, "asks", None):
                    continue
                bb_s = float(s_bk.best_bid)
                ba_s = float(s_bk.best_ask)
                if not (0.985 - 1e-9 <= bb_s <= 0.998 + 1e-9) or bb_s >= ba_s or ba_s > 0.9999:
                    continue
                if o_bk is None or (not getattr(o_bk, "bids", None) and not getattr(o_bk, "asks", None)):
                    continue
                if getattr(o_bk, "bids", None) and float(o_bk.best_bid) > 0.03:
                    continue
                if getattr(o_bk, "asks", None) and float(o_bk.best_ask) > 0.05:
                    continue
                if p_gam is not None and 0.0 <= p_gam < 0.90:
                    continue
                win_side, win_tok, win_bk = s_lbl, s_tok, s_bk
                break
            if not win_side or win_bk is None:
                continue

            bb_w = float(win_bk.best_bid)
            ba_w = float(win_bk.best_ask)
            mid_w = 0.5 * (bb_w + ba_w)
            exp_tk_pc = m.get("orderPriceMinTickSize") or m.get("minimum_tick_size")
            tk_pc = canonical_tick_size(bb_w, exp_tk_pc)
            tk_step_pc = 0.001 if (exp_tk_pc is None and bb_w >= 0.959) else tk_pc
            tk_ask_pc = canonical_tick_size(min(0.999, ba_w), exp_tk_pc)
            raw_lim_pc = min(0.998, ba_w - tk_ask_pc, bb_w + tk_step_pc if (ba_w - bb_w) >= (2.0 * tk_step_pc - 1e-9) else bb_w)
            lim_pc, _ = snap_price_to_tick(raw_lim_pc, "BUY", exp_tk_pc)
            if lim_pc < 0.985 - 1e-9 or lim_pc > 0.998 + 1e-9 or lim_pc < bb_w - 1e-9 or lim_pc >= ba_w - 1e-9:
                lim_pc, _ = snap_price_to_tick(bb_w, "BUY", exp_tk_pc)
            if not (0.985 - 1e-9 <= lim_pc <= 0.998 + 1e-9) or lim_pc < bb_w - 1e-9 or lim_pc >= ba_w - 1e-9:
                continue
            if abs(mid_w - lim_pc) > max_sp_pc + 1e-9:
                continue

            eff_eid_pc = str(m.get("_event_id") or m.get("eventId") or "").strip() or mid_pc
            fkey_pc = f"R0_RWPC:{eff_eid_pc}"
            if eff_eid_pc not in pc_rem_by_eid:
                hr_pc = headroom_fn(fkey_pc) if callable(headroom_fn) else None
                pc_rem_by_eid[eff_eid_pc] = (
                    min(evt_cap_pc_usd, max(0.0, float(hr_pc))) if hr_pc is not None else evt_cap_pc_usd
                )
            budget_pc = pc_rem_by_eid[eff_eid_pc]
            q_min_pc = max(
                MIN_ORDER_SHARES,
                float(min_sz_pc),
                math.ceil((MIN_LEG_NOTIONAL_USD / max(0.01, lim_pc)) * 100.0) / 100.0,
            )
            q_max_pc = math.floor((budget_pc / lim_pc) * 100.0) / 100.0
            if q_max_pc < q_min_pc - 1e-9:
                continue
            q_pc = round(q_max_pc, 2)
            not_pc = round(q_pc * lim_pc, 4)
            if not_pc < MIN_LEG_NOTIONAL_USD - 1e-9 or not_pc > budget_pc + 1e-6:
                continue
            pc_rem_by_eid[eff_eid_pc] = max(0.0, budget_pc - not_pc)

            end_ts_pc = parse_iso_ts_r0(m.get("endDate"))
            tte_pc = max(0.02, (end_ts_pc - float(now_ts)) / 86400.0) if end_ts_pc > float(now_ts) else 0.08
            has_v24_pc, v24_pc = _extract_leg_vol24_info(m)
            carry_ps = round(1.0 - lim_pc, 5)
            inband_bid_sh = sum(
                float(bsz)
                for bpx, bsz in (win_bk.bids or ())
                if abs(mid_w - float(bpx)) <= max_sp_pc + 1e-9 and float(bsz) > 0.0
            )
            s_fac = max(0.05, ((max_sp_pc - abs(mid_w - lim_pc)) / max(1e-4, max_sp_pc)) ** 2)
            est_rw_usd = round(pool_pc * (q_pc * s_fac) / max(q_pc, inband_bid_sh + q_pc), 4)
            est_rw_bps = round((est_rw_usd / max(1.0, not_pc)) * 10000.0, 2)

            post_clinch_cands.append({
                "track": "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
                "track_id": "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
                "sub_engine": "POST_CLINCH_REWARD_SHIELD",
                "is_r0": True,
                "r0_structure": "DETERMINISTIC_SINGLE_LEG_CLINCH",
                "deterministic_clinch_verified": True,
                "post_clinch_reward_shield": True,
                "c1_instant_merge_eligible": False,
                "negrisk_instant_convert_eligible": False,
                "execution_mode": "POST_ONLY_MAKER",
                "r0_execution_mode": "POST_ONLY_MAKER",
                "uma_status": "proposed",
                "daily_pool_usd": round(pool_pc, 4),
                "rewards_daily_rate": round(pool_pc, 4),
                "rewards_min_size": round(min_sz_pc, 2),
                "rewards_max_spread_cents": round(max_sp_c_pc, 2),
                "market_id": mid_pc,
                "condition_id": cid_pc,
                "event_id": eff_eid_pc,
                "cluster_id": f"{fkey_pc}:{mid_pc}",
                "factor_key": fkey_pc,
                "question": str(m.get("question") or "")[:130],
                "side": win_side,
                "token_id": win_tok,
                "neg_risk": bool(m.get("negRisk", False)),
                "order_version": infer_r0_order_version(m),
                "min_guaranteed_payout_per_share": 1.0,
                "p_model": 1.0,
                "p_yes_fair": 1.0 if win_side == "YES" else 0.0,
                "fee_type": "zero_fee_maker",
                "fee_rate": 0.0,
                "limit_px": lim_pc,
                "box_eff_px": lim_pc,
                "entry_px": lim_pc,
                "entry_px_15x": lim_pc,
                "redemption_carry_per_share": carry_ps,
                "est_daily_reward_usd": est_rw_usd,
                "est_daily_reward_yield_bps": est_rw_bps,
                "d007_event_cap_pct": 0.15,
                "shares": q_pc,
                "notional_usd": not_pc,
                "edge_bps": round(carry_ps * 10000.0, 1),
                "edge_15x_bps": round(carry_ps * 10000.0, 1),
                "quote_ttl_sec": 600.0,
                "cancel_on_mid_drop": 0.015,
                "tte_days": round(tte_pc, 3),
                "end_ts": round(end_ts_pc, 3),
                "obi": round(float(win_bk.top_k_obi()), 3),
                "volume24hr": round(float(v24_pc), 2),
                "has_explicit_vol24": bool(has_v24_pc),
                "spread": round(float(win_bk.spread), 5),
                "anchor_spread": round(float(win_bk.spread), 5),
            })

    clean_recs: List[Dict[str, Any]] = []
    seen_mids: Set[str] = set()
    for m in markets:
        if not isinstance(m, Mapping) or not is_clean_r0_market(m, block_weather_kmia=True, reject_placeholders=True):
            continue
        mid = str(m.get("id") or "").strip()
        cid = str(m.get("conditionId") or "").strip()
        if not mid or not cid or mid in seen_mids:
            continue
        end_ts = parse_iso_ts_r0(m.get("endDate"))
        if end_ts > 0.0 and end_ts <= float(now_ts):
            continue
        tte_d = (end_ts - float(now_ts)) / 86400.0 if end_ts > float(now_ts) else 1.0
        if tte_d <= 0.02 or tte_d > 730.0:
            continue
        gs = parse_iso_ts_r0(m.get("gameStartTime"))
        if gs > 0.0 and (gs - float(now_ts)) < 180.0:
            continue
        yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
        if not yt or not nt or yt == nt:
            continue
        seen_mids.add(mid)
        yb = books.get(yt)
        nb = books.get(nt)
        has_books = (
            yb is not None
            and nb is not None
            and bool(getattr(yb, "bids", None))
            and bool(getattr(yb, "asks", None))
            and bool(getattr(nb, "bids", None))
            and bool(getattr(nb, "asks", None))
        )
        eid = str(m.get("_event_id") or m.get("eventId") or "").strip()
        et = str(m.get("_event_title") or "").strip()
        ql_all = f"{et} {m.get('question') or ''}".lower()
        is_wx = any(w in ql_all for w in ("temperature", "highest temp", "lowest temp", "metar", "weather"))
        cat_guess = (
            str(m.get("category") or "").strip().lower()
            or ("weather" if is_wx else "politics")
        )
        rate, exp, _, ft_norm = resolve_r0_fee_params(
            fees_enabled=m.get("feesEnabled"),
            fee_type=m.get("feeType"),
            category=cat_guess,
            fee_schedule=m.get("feeSchedule") or m.get("fee_schedule"),
        )
        has_exp_v24, v24_val = _extract_leg_vol24_info(m)
        clean_recs.append({
            "m": m,
            "mid": mid,
            "cid": cid,
            "eid": eid,
            "eff_eid": eid or mid,
            "et": et,
            "q": str(m.get("question") or "").strip(),
            "yt": yt,
            "nt": nt,
            "yb": yb,
            "nb": nb,
            "has_books": has_books,
            "end_ts": end_ts,
            "tte_d": tte_d,
            "gs": gs,
            "is_wx": is_wx,
            "rate": rate,
            "exp": exp,
            "ft_norm": ft_norm,
            "ov": infer_r0_order_version(m),
            "exp_tk": m.get("orderPriceMinTickSize") or m.get("minimum_tick_size"),
            "has_exp_v24": has_exp_v24,
            "v24_val": v24_val,
            "neg_risk": bool(m.get("negRisk", False)),
            "rw": _lookup_rw(mid, cid),
        })

    if not any(r["rw"] is not None and r["has_books"] for r in clean_recs) and not post_clinch_cands:
        return []

    def _eval_rw_maker_hedge_pair(
        ra: Mapping[str, Any],
        a_side: str,
        rh: Mapping[str, Any],
        h_side: str,
        *,
        sub_engine: str,
        fkey: str,
        cluster_id: str,
        c1_instant_merge: bool,
        negrisk_instant_convert: bool,
        max_cost_override: Optional[float] = None,
        extra_fields: Optional[Mapping[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        rw_t = ra["rw"]
        if rw_t is None or not ra["has_books"] or not rh["has_books"]:
            return None
        pool_usd, min_sz, max_sp_c = rw_t
        bk_a = ra["yb"] if a_side == "YES" else ra["nb"]
        bk_h = rh["yb"] if h_side == "YES" else rh["nb"]
        a_tok = ra["yt"] if a_side == "YES" else ra["nt"]
        h_tok = rh["yt"] if h_side == "YES" else rh["nt"]
        rate_h = float(rh["rate"])
        exp_h = float(rh["exp"])
        all_zf = (float(ra["rate"]) <= 0.0 and rate_h <= 0.0)
        base_max = (0.992 if (c1_instant_merge or negrisk_instant_convert) else 0.991) if all_zf else 0.985
        max_cost = min(base_max, float(max_cost_override)) if max_cost_override is not None else base_max
        req_mult = 1.50 if all_zf else 2.25
        max_sp = max_sp_c / 100.0
        exp_tk_a = ra["exp_tk"]
        is_wx_pair = bool(ra["is_wx"] or rh["is_wx"])
        nav_pct = 0.35 if (c1_instant_merge or negrisk_instant_convert) else (0.15 if is_wx_pair else 0.25)
        hr = headroom_fn(fkey) if callable(headroom_fn) else None
        budget = max(0.0, float(nav_usd) * nav_pct)
        if hr is not None:
            budget = min(budget, max(0.0, float(hr)))
        if budget < MIN_LEG_NOTIONAL_USD * 2.0:
            return None

        bb_a, ba_a = float(bk_a.best_bid), float(bk_a.best_ask)
        bb_h, ba_h = float(bk_h.best_bid), float(bk_h.best_ask)
        min_bb_a = 0.05 if c1_instant_merge else 0.02
        max_h_sp = (0.14 if watchlist_near_arb_scan else (0.04 if c1_instant_merge else 0.06))
        if (
            bb_a < min_bb_a
            or ba_a >= 0.990
            or bb_a >= ba_a
            or bb_h <= 0.0
            or ba_h >= (0.992 if watchlist_near_arb_scan else 0.985)
            or float(bk_h.spread) > max_h_sp + 1e-9
        ):
            return None
        if watchlist_near_arb_scan:
            if c1_instant_merge or str(ra["cid"]) == str(rh["cid"]):
                return None
            raw_pair_l1 = round(bb_a + ba_h, 5)
            if raw_pair_l1 > 1.075 + 1e-9:
                return None
            h_eff_wl, _ = compute_r0_buy_eff_px(min(0.999, ba_h + 0.0015), fee_rate=rate_h, fee_exponent=exp_h)
            in_arb_now = bool((bb_a + h_eff_wl) <= max_cost + 1e-9)
            q_wl = max(MIN_ORDER_SHARES, float(min_sz))
            wl_cand: Dict[str, Any] = {
                "track": "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
                "track_id": "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
                "sub_engine": sub_engine,
                "is_r0": True,
                "watchlist_near_arb": True,
                "currently_in_arb": in_arb_now,
                "raw_l1_pair_sum": raw_pair_l1,
                "r0_structure": "MULTI_LEG_BOX",
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
                "c1_instant_merge_eligible": False,
                "negrisk_instant_convert_eligible": bool(negrisk_instant_convert),
                "daily_pool_usd": round(pool_usd, 2),
                "rewards_min_size": round(min_sz, 2),
                "rewards_max_spread_cents": round(max_sp_c, 2),
                "market_id": ra["mid"],
                "condition_id": ra["cid"],
                "event_id": ra["eff_eid"],
                "cluster_id": cluster_id,
                "factor_key": fkey,
                "side": a_side,
                "token_id": a_tok,
                "hedge_market_id": rh["mid"],
                "hedge_condition_id": rh["cid"],
                "hedge_token_id": h_tok,
                "hedge_side": h_side,
                "max_box_cost_net": round(max_cost, 5),
                "shares": round(q_wl, 2),
                "limit_px": round(bb_a, 4),
                "entry_px": round(raw_pair_l1, 5),
                "box_eff_px": round(bb_a + h_eff_wl, 5),
                "edge_bps": round((1.0 - min(0.999, bb_a + h_eff_wl)) * 10000.0, 2),
                "notional_usd": round(q_wl * min(1.0, raw_pair_l1), 4),
                "tte_days": round(max(float(ra["tte_d"]), float(rh["tte_d"])), 3),
                "end_ts": max(float(ra["end_ts"]), float(rh["end_ts"])),
            }
            if extra_fields:
                wl_cand.update(dict(extra_fields))
            return wl_cand
        mid_a_px = 0.5 * (bb_a + ba_a)
        tk_b = canonical_tick_size(bb_a, exp_tk_a)
        tk_ask = canonical_tick_size(ba_a, exp_tk_a)
        h_eff_est, _ = compute_r0_buy_eff_px(min(0.999, ba_h + 0.0015), fee_rate=rate_h, fee_exponent=exp_h)
        max_px_a = max_cost - h_eff_est
        if max_px_a < bb_a - 1e-9:
            return None
        raw_lim_a = min(0.980, ba_a - tk_ask, max_px_a, bb_a + tk_b)
        lim_px_a, _ = snap_price_to_tick(raw_lim_a, "BUY", exp_tk_a)
        if lim_px_a < bb_a - 1e-9 or lim_px_a >= ba_a - 1e-9:
            return None
        rw_band = max(0.005, max_sp - 0.001)
        if abs(mid_a_px - lim_px_a) > rw_band + 1e-9:
            step_rw_a, _ = snap_price_to_tick(min(0.980, ba_a - tk_ask, max_px_a), "BUY", exp_tk_a)
            if step_rw_a < bb_a - 1e-9 or step_rw_a >= ba_a - 1e-9 or abs(mid_a_px - step_rw_a) > rw_band + 1e-9:
                return None
            lim_px_a = step_rw_a

        q_min_rw = max(
            MIN_ORDER_SHARES,
            float(min_sz),
            math.ceil((MIN_LEG_NOTIONAL_USD / max(0.001, min(lim_px_a, ba_h))) * 100.0) / 100.0,
        )
        avail_h = available_l2_net_shares(bk_h, fee_rate=rate_h, fee_exponent=exp_h, max_price=min(0.985, ba_h + 0.015))
        q_cap_h = math.floor((avail_h / req_mult) * 100.0) / 100.0
        q_cap_b = math.floor((budget / max(0.10, lim_px_a + h_eff_est)) * 100.0) / 100.0
        q_mk = round(min(q_cap_h, q_cap_b), 2)
        if q_mk < q_min_rw - 1e-9:
            return None
        sw_h = simulate_l2_buy_exact_net_shares(
            bk_h, q_mk, fee_rate=rate_h, fee_exponent=exp_h, max_price=min(0.985, ba_h + 0.015)
        )
        if not sw_h.filled or (q_mk * lim_px_a) < MIN_LEG_NOTIONAL_USD - 1e-9 or (q_mk * ba_h) < MIN_LEG_NOTIONAL_USD - 1e-9:
            return None
        box_eff = round(lim_px_a + sw_h.eff_px, 5)
        box_eff_15x = round(min(0.992, lim_px_a + 0.003) + sw_h.eff_px_15x, 5)
        if box_eff > max_cost + 1e-9 or box_eff_15x >= 0.9985:
            return None
        tot_not = round(q_mk * lim_px_a + sw_h.spent_usd, 4)
        if tot_not > budget + 1e-6:
            return None

        leg_a_dict = _attach_market_vol24({
            "role": "ANCHOR_MAKER",
            "market_id": ra["mid"],
            "condition_id": ra["cid"],
            "event_id": ra["eff_eid"],
            "question": ra["q"][:120],
            "side": a_side,
            "token_id": a_tok,
            "neg_risk": bool(ra["neg_risk"]),
            "order_version": ra["ov"],
            "fee_type": ra["ft_norm"],
            "fee_rate": float(ra["rate"]),
            "fee_exponent": float(ra["exp"]),
            "shares": q_mk,
            "gross_shares": q_mk,
            "limit_px": lim_px_a,
            "entry_px": lim_px_a,
            "entry_px_15x": round(min(0.992, lim_px_a + 0.003), 5),
            "spent_usd": round(q_mk * lim_px_a, 5),
            "fee_usd": 0.0,
            "end_ts": ra["end_ts"],
        }, ra["m"])
        leg_h_dict = _attach_market_vol24({
            "role": "HEDGE_TAKER",
            "market_id": rh["mid"],
            "condition_id": rh["cid"],
            "event_id": rh["eff_eid"],
            "question": rh["q"][:120],
            "side": h_side,
            "token_id": h_tok,
            "neg_risk": bool(rh["neg_risk"]),
            "order_version": rh["ov"],
            "fee_type": rh["ft_norm"],
            "fee_rate": rate_h,
            "fee_exponent": exp_h,
            "shares": q_mk,
            "gross_shares": sw_h.gross_shares,
            "expected_eff_px": sw_h.eff_px,
            "max_hedge_eff_px": round(max_cost - lim_px_a, 5),
            "entry_px": sw_h.eff_px,
            "entry_px_15x": sw_h.eff_px_15x,
            "spent_usd": sw_h.spent_usd,
            "fee_usd": sw_h.fee_usd,
            "end_ts": rh["end_ts"],
        }, rh["m"])
        if extra_fields:
            if extra_fields.get("neg_risk_market_id"):
                leg_a_dict["neg_risk_market_id"] = extra_fields["neg_risk_market_id"]
                leg_h_dict["neg_risk_market_id"] = extra_fields["neg_risk_market_id"]
            if "neg_risk_fee_bips" in extra_fields:
                leg_a_dict["neg_risk_fee_bips"] = extra_fields["neg_risk_fee_bips"]
                leg_h_dict["neg_risk_fee_bips"] = extra_fields["neg_risk_fee_bips"]
            q_pair_ef = extra_fields.get("question_indices")
            if isinstance(q_pair_ef, (list, tuple)) and len(q_pair_ef) == 2:
                leg_a_dict["question_index"] = int(q_pair_ef[0])
                leg_h_dict["question_index"] = int(q_pair_ef[1])

        end_box = max(float(ra["end_ts"]), float(rh["end_ts"]))
        tte_box = max(float(ra["tte_d"]), float(rh["tte_d"]))
        gs_box = max(float(ra["gs"]), float(rh["gs"]))
        q_lbl = (
            f"RW_CS_MKR:{a_side}+HDG:{h_side}({ra['mid']})"
            if c1_instant_merge
            else f"RW_XCOND_MKR:{a_side}({ra['mid']})+HDG:{h_side}({rh['mid']})"
        )
        cand_rw: Dict[str, Any] = {
            "track": "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
            "track_id": "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
            "sub_engine": sub_engine,
            "is_r0": True,
            "r0_structure": "MULTI_LEG_BOX",
            "execution_mode": "R0_MAKER_ANCHOR_BOX",
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
            "c1_instant_merge_eligible": bool(c1_instant_merge),
            "negrisk_instant_convert_eligible": bool(negrisk_instant_convert),
            "daily_pool_usd": round(pool_usd, 2),
            "rewards_min_size": round(min_sz, 2),
            "rewards_max_spread_cents": round(max_sp_c, 2),
            "market_id": ra["mid"],
            "condition_id": ra["cid"],
            "event_id": ra["eff_eid"],
            "cluster_id": cluster_id,
            "factor_key": fkey,
            "question": q_lbl[:130],
            "side": a_side,
            "token_id": a_tok,
            "hedge_market_id": rh["mid"],
            "hedge_token_id": h_tok,
            "hedge_side": h_side,
            "hedge_leg": dict(leg_h_dict),
            "max_box_cost_net": round(max_cost, 5),
            "n_legs": 2,
            "legs": [leg_a_dict, leg_h_dict],
            "min_guaranteed_payout_per_share": 1.0,
            "p_model": 1.0,
            "fee_type": "zero_fee_maker_anchor" if all_zf else rh["ft_norm"],
            "fee_rate": 0.0 if all_zf else round(rate_h, 6),
            "limit_px": lim_px_a,
            "anchor_ask_gap": round(max(0.002, ba_a - lim_px_a), 5),
            "box_eff_px": box_eff,
            "entry_px": box_eff,
            "entry_px_15x": box_eff_15x,
            "shares": q_mk,
            "notional_usd": tot_not,
            "edge_bps": round((1.0 - box_eff) * 10000.0, 1),
            "edge_15x_bps": round((1.0 - box_eff_15x) * 10000.0, 1),
            "quote_ttl_sec": 300.0,
            "tte_days": round(tte_box, 3),
            "end_ts": round(end_box, 3),
            "obi": round(float(bk_a.top_k_obi()), 3),
            "volume24hr": round(float(ra["v24_val"]), 2),
            "has_explicit_vol24": bool(ra["has_exp_v24"]),
            "spread": round(float(bk_h.spread), 5),
            "anchor_spread": round(float(bk_a.spread), 5),
            "hedge_spread": round(float(bk_h.spread), 5),
            "leg2_ask_depth_shares": round(float(avail_h), 2),
        }
        if gs_box > 0.0:
            cand_rw["game_start_ts"] = round(gs_box, 3)
        if extra_fields:
            cand_rw.update(dict(extra_fields))
        return cand_rw

    def _eval_two_way_dominance(
        r1: Mapping[str, Any],
        s1: str,
        r2: Mapping[str, Any],
        s2: str,
        *,
        sub_engine: str,
        fkey: str,
        cluster_id: str,
        extra_fields: Optional[Mapping[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        if r1["cid"] == r2["cid"]:
            return None
        best_c: Optional[Dict[str, Any]] = None
        if r1["rw"] is not None:
            c_12 = _eval_rw_maker_hedge_pair(
                r1, s1, r2, s2,
                sub_engine=sub_engine, fkey=fkey, cluster_id=cluster_id,
                c1_instant_merge=False, negrisk_instant_convert=False,
                extra_fields=extra_fields,
            )
            if _r0_better_maker_orientation(c_12, best_c):
                best_c = c_12
        if r2["rw"] is not None:
            c_21 = _eval_rw_maker_hedge_pair(
                r2, s2, r1, s1,
                sub_engine=sub_engine, fkey=fkey, cluster_id=cluster_id,
                c1_instant_merge=False, negrisk_instant_convert=False,
                extra_fields=extra_fields,
            )
            if _r0_better_maker_orientation(c_21, best_c):
                best_c = c_21
        return best_c

    candidates: List[Dict[str, Any]] = list(post_clinch_cands)

    # ------------------------------------------------------------------
    # Mode A: Cross-Condition Verified NegRisk 2-NO Instant-Convert LP Reward Shield (35% NAV)
    # ------------------------------------------------------------------
    nr_by_nrm: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    for rec in clean_recs:
        if not rec["neg_risk"]:
            continue
        nrm_id = str(rec["m"].get("negRiskMarketID") or rec["m"].get("neg_risk_market_id") or "").strip().lower()
        q_idx = extract_verified_negrisk_question_index(rec["m"], nrm_id) if nrm_id else None
        if q_idx is not None:
            nr_by_nrm.setdefault(nrm_id, []).append((int(q_idx), rec))

    for nrm_id, q_recs in sorted(nr_by_nrm.items()):
        by_qidx: Dict[int, Dict[str, Any]] = {}
        for qi, rec in q_recs:
            if qi not in by_qidx:
                by_qidx[qi] = rec
        if len(by_qidx) < 3:
            continue
        v_list = sorted(by_qidx.items(), key=lambda kv: kv[0])
        if not any(rec["rw"] is not None and rec["has_books"] for _, rec in v_list):
            continue
        ev_key = v_list[0][1]["eff_eid"]
        fkey_nr = f"R0_RWNR:{ev_key}"
        for qi_a, ra in v_list:
            if ra["rw"] is None or not ra["has_books"]:
                continue
            best_nr_a: Optional[Dict[str, Any]] = None
            for qi_b, rb in v_list:
                if qi_a == qi_b or ra["cid"] == rb["cid"] or not rb["has_books"]:
                    continue
                nr_fee_bips = max(
                    0,
                    int(_sf(ra["m"].get("negRiskFeeBips") or ra["m"].get("negrisk_fee_bips"), 0.0)),
                    int(_sf(rb["m"].get("negRiskFeeBips") or rb["m"].get("negrisk_fee_bips"), 0.0)),
                )
                if nr_fee_bips >= 500:
                    continue
                cap_nr = round(min(0.992, (1.0 - nr_fee_bips / 10000.0) - 0.008), 5)
                tail_list: List[Dict[str, Any]] = []
                for qi_t, rt in v_list:
                    if qi_t in (qi_a, qi_b) or not rt["has_books"]:
                        continue
                    t_ask = float(rt["yb"].best_ask) if getattr(rt["yb"], "asks", None) else 0.0
                    if t_ask >= 0.015:
                        tail_list.append({
                            "market_id": rt["mid"],
                            "token_id": rt["yt"],
                            "question_index": int(qi_t),
                            "ask_px": round(t_ask, 4),
                        })
                tail_list.sort(key=lambda x: -float(x["ask_px"]))
                c_nr = _eval_rw_maker_hedge_pair(
                    ra, "NO", rb, "NO",
                    sub_engine="LP_REWARD_NEGRISK_2NO_CONVERT_SHIELD",
                    fkey=fkey_nr,
                    cluster_id=f"{fkey_nr}:{ra['mid']}",
                    c1_instant_merge=False,
                    negrisk_instant_convert=True,
                    max_cost_override=cap_nr,
                    extra_fields={
                        "convert_m_legs": 2,
                        "negrisk_clean_outcome_count": len(v_list),
                        "neg_risk_market_id": nrm_id,
                        "neg_risk_fee_bips": nr_fee_bips,
                        "question_indices": [int(qi_a), int(qi_b)],
                        "free_tail_yes_tokens": tail_list[:6],
                    },
                )
                if _r0_better_maker_orientation(c_nr, best_nr_a):
                    best_nr_a = c_nr
            if best_nr_a is not None:
                candidates.append(best_nr_a)

    # ------------------------------------------------------------------
    # Mode B: Cross-Condition Dominance & Parity LP Reward Shields (<= 45d TTE)
    # ------------------------------------------------------------------
    dom_recs = [r for r in clean_recs if r["has_books"] and r["tte_d"] <= 45.0]

    # B1 & B2: Same-event cumulative deadline calendars & monotone scalar/macro/Ornn thresholds
    by_eid: Dict[str, List[Dict[str, Any]]] = {}
    for rec in dom_recs:
        if rec["eid"]:
            by_eid.setdefault(rec["eid"], []).append(rec)

    for eid_k, erecs in sorted(by_eid.items()):
        if len(erecs) < 2 or not any(r["rw"] is not None for r in erecs):
            continue
        # B1: Cumulative deadline survival calendar: NO(by T_1) + YES(by T_2) >= $1.00 (T_1 < T_2)
        by_dl_stem: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
        # B2: Monotone scalar threshold: YES(X >= K_lo) + NO(X >= K_hi) (or inverted for "less")
        by_sc_stem: Dict[Tuple[str, str], List[Tuple[float, Dict[str, Any]]]] = {}
        for rec in erecs:
            dl = extract_deadline_stem_and_ts(rec["q"], rec["end_ts"])
            if dl is not None:
                by_dl_stem.setdefault(dl[0], []).append((dl[1], rec))
            sc = _parse_r0_44_scalar_threshold_and_stem(rec["q"])
            if sc is not None:
                by_sc_stem.setdefault((sc[0], sc[2]), []).append((float(sc[1]), rec))

        fkey_ev = f"R0_RWDOM:{eid_k}"
        for _dl_s, dl_rows in sorted(by_dl_stem.items()):
            if len(dl_rows) < 2:
                continue
            dl_rows.sort(key=lambda x: (x[0], float(x[1]["end_ts"])))
            for i in range(len(dl_rows)):
                for j in range(i + 1, len(dl_rows)):
                    ymd1, r1 = dl_rows[i]
                    ymd2, r2 = dl_rows[j]
                    if ymd2 <= ymd1 or (float(r2["end_ts"]) - float(r1["end_ts"])) < 12.0 * 3600.0:
                        continue
                    c_dl = _eval_two_way_dominance(
                        r1, "NO", r2, "YES",
                        sub_engine="LP_REWARD_DEADLINE_CALENDAR_SHIELD",
                        fkey=fkey_ev,
                        cluster_id=f"{fkey_ev}:DL:{r1['mid']}:{r2['mid']}",
                        extra_fields={"deadline_early_ymd": ymd1, "deadline_late_ymd": ymd2},
                    )
                    if c_dl is not None:
                        candidates.append(c_dl)

        for (_sc_s, direc), sc_rows in sorted(by_sc_stem.items()):
            if len(sc_rows) < 2:
                continue
            sc_rows.sort(key=lambda x: x[0])
            for i in range(len(sc_rows)):
                for j in range(i + 1, len(sc_rows)):
                    k_lo, r_lo = sc_rows[i]
                    k_hi, r_hi = sc_rows[j]
                    if k_hi <= k_lo + 1e-6 or abs(float(r_hi["end_ts"]) - float(r_lo["end_ts"])) > 3600.0:
                        continue
                    s_lo, s_hi = ("YES", "NO") if direc == "greater" else ("NO", "YES")
                    c_sc = _eval_two_way_dominance(
                        r_lo, s_lo, r_hi, s_hi,
                        sub_engine="LP_REWARD_STRIKE_DOMINANCE_SHIELD",
                        fkey=fkey_ev,
                        cluster_id=f"{fkey_ev}:SC:{r_lo['mid']}:{r_hi['mid']}",
                        extra_fields={"threshold_low": k_lo, "threshold_high": k_hi, "threshold_dir": direc},
                    )
                    if c_sc is not None:
                        candidates.append(c_sc)

    # B3: Crypto/equity price strike ladders & disjoint range 2-NO brackets via `parse_r0_price_contract`
    by_px_above: Dict[Tuple[str, str, str, int], List[Tuple[float, Dict[str, Any]]]] = {}
    by_px_range: Dict[Tuple[str, str, int], List[Tuple[float, float, Dict[str, Any]]]] = {}
    for rec in dom_recs:
        pc = parse_r0_price_contract(
            rec["q"],
            rec["et"],
            str(rec["m"].get("groupItemTitle") or ""),
            res_src=str(rec["m"].get("resolutionSource") or ""),
            description=str(rec["m"].get("description") or ""),
        )
        if pc is None:
            continue
        otag = extract_r0_oracle_tag(rec["m"], rec["eff_eid"])
        ts_b = int(round(float(rec["end_ts"]) / 60.0))
        kind = str(pc.get("kind") or "")
        asset = str(pc.get("asset") or "")
        if kind in ("TERMINAL_ABOVE", "BARRIER_TOUCH_UP") and pc.get("strike") is not None:
            by_px_above.setdefault((asset, kind, otag, ts_b), []).append((float(pc["strike"]), rec))
        elif kind == "TERMINAL_RANGE" and pc.get("lo") is not None and pc.get("hi") is not None:
            lo_v, hi_v = float(pc["lo"]), float(pc["hi"])
            if hi_v > lo_v:
                by_px_range.setdefault((asset, otag, ts_b), []).append((lo_v, hi_v, rec))

    for (asset, kind, _ot, ts_b), px_rows in sorted(by_px_above.items()):
        if len(px_rows) < 2 or not any(r["rw"] is not None for _, r in px_rows):
            continue
        px_rows.sort(key=lambda x: x[0])
        fkey_px = f"R0_RWPX:{asset}:{ts_b}"
        for i in range(len(px_rows)):
            for j in range(i + 1, len(px_rows)):
                k_lo, r_lo = px_rows[i]
                k_hi, r_hi = px_rows[j]
                if k_hi <= k_lo + 1e-6 or abs(float(r_hi["end_ts"]) - float(r_lo["end_ts"])) > 60.0:
                    continue
                c_px = _eval_two_way_dominance(
                    r_lo, "YES", r_hi, "NO",
                    sub_engine="LP_REWARD_STRIKE_DOMINANCE_SHIELD",
                    fkey=fkey_px,
                    cluster_id=f"{fkey_px}:{kind}:{r_lo['mid']}:{r_hi['mid']}",
                    extra_fields={"asset": asset, "strike_low": k_lo, "strike_high": k_hi},
                )
                if c_px is not None:
                    candidates.append(c_px)

    for (asset, _ot, ts_b), rng_rows in sorted(by_px_range.items()):
        if len(rng_rows) < 2 or not any(r["rw"] is not None for _, _, r in rng_rows):
            continue
        rng_rows.sort(key=lambda x: (x[0], x[1]))
        fkey_rg = f"R0_RWRNG:{asset}:{ts_b}"
        for i in range(len(rng_rows)):
            for j in range(i + 1, len(rng_rows)):
                lo1, hi1, r1 = rng_rows[i]
                lo2, hi2, r2 = rng_rows[j]
                if abs(float(r2["end_ts"]) - float(r1["end_ts"])) > 60.0:
                    continue
                same_nr = bool(r1["eid"] and r1["eid"] == r2["eid"] and r1["neg_risk"] and r2["neg_risk"])
                if (lo2 < hi1 - 1e-9) if same_nr else (lo2 <= hi1 + 1e-6):
                    continue
                c_rg = _eval_two_way_dominance(
                    r1, "NO", r2, "NO",
                    sub_engine="LP_REWARD_DISJOINT_RANGE_2NO_SHIELD",
                    fkey=fkey_rg,
                    cluster_id=f"{fkey_rg}:{r1['mid']}:{r2['mid']}",
                    extra_fields={"asset": asset, "range_1": [lo1, hi1], "range_2": [lo2, hi2]},
                )
                if c_rg is not None:
                    candidates.append(c_rg)

    # B4: Cross-Structure Standalone-vs-NegRisk Exact Parity
    st_sp: Dict[Tuple[str, str, str, int, int], List[Dict[str, Any]]] = {}
    nr_sp: Dict[Tuple[str, str, str, int, int], List[Dict[str, Any]]] = {}
    st_ex: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    nr_ex: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for rec in dom_recs:
        if not rec["q"] or _R0_43_AMBIGUOUS_TOKEN_RE.search(rec["q"]):
            continue
        sp_adv = _parse_r0_40_sports_advancement_contract(rec["q"], rec["et"], str(rec["m"].get("groupItemTitle") or ""))
        if sp_adv is not None and sp_adv.get("season_year") is not None:
            sp_k = (
                str(sp_adv["comp_id"]),
                str(sp_adv["comp_fam"]),
                str(sp_adv["team_norm"]),
                int(sp_adv["stage_rank"]),
                int(sp_adv["season_year"]),
            )
            (nr_sp if rec["neg_risk"] else st_sp).setdefault(sp_k, []).append(rec)
        q_norm = _normalize_r0_43_exact_question(rec["q"])
        orc = extract_r0_oracle_tag(rec["m"], "")
        if len(q_norm) >= 24 and orc and orc != "GENERIC" and not orc.startswith("EVENT:"):
            (nr_ex if rec["neg_risk"] else st_ex).setdefault((q_norm, orc), []).append(rec)

    for sp_k in sorted(set(st_sp.keys()) & set(nr_sp.keys())):
        fkey_sp = f"R0_RWXNR:{sp_k[0]}:{sp_k[2][:18]}"
        for rs in st_sp[sp_k]:
            for rn in nr_sp[sp_k]:
                if abs(float(rs["end_ts"]) - float(rn["end_ts"])) > 7.0 * 86400.0 or (rs["rw"] is None and rn["rw"] is None):
                    continue
                for s_st, s_nr in (("YES", "NO"), ("NO", "YES")):
                    c_p = _eval_two_way_dominance(
                        rs, s_st, rn, s_nr,
                        sub_engine="LP_REWARD_CROSS_STRUCTURE_PARITY_SHIELD",
                        fkey=fkey_sp,
                        cluster_id=f"{fkey_sp}:{rs['mid']}:{rn['mid']}",
                        extra_fields={"parity_type": "SPORTS_PROPOSITION"},
                    )
                    if c_p is not None:
                        candidates.append(c_p)

    for ex_k in sorted(set(st_ex.keys()) & set(nr_ex.keys())):
        qh = hashlib.sha256(f"{ex_k[1]}:{ex_k[0]}".encode("utf-8")).hexdigest()[:12]
        fkey_ex = f"R0_RWXEX:{qh}"
        for rs in st_ex[ex_k]:
            for rn in nr_ex[ex_k]:
                if abs(float(rs["end_ts"]) - float(rn["end_ts"])) > 18.0 * 3600.0 or (rs["rw"] is None and rn["rw"] is None):
                    continue
                for s_st, s_nr in (("YES", "NO"), ("NO", "YES")):
                    c_e = _eval_two_way_dominance(
                        rs, s_st, rn, s_nr,
                        sub_engine="LP_REWARD_CROSS_STRUCTURE_PARITY_SHIELD",
                        fkey=fkey_ex,
                        cluster_id=f"{fkey_ex}:{rs['mid']}:{rn['mid']}",
                        extra_fields={"parity_type": "EXACT_QUESTION", "oracle": ex_k[1]},
                    )
                    if c_e is not None:
                        candidates.append(c_e)

    # ------------------------------------------------------------------
    # Mode C: Single-Condition C1 Complete-Set Fallback (non-mirrored / crossed books & synthetic test parity)
    # ------------------------------------------------------------------
    for rec in ([] if watchlist_near_arb_scan else clean_recs):
        if rec["rw"] is None or not rec["has_books"]:
            continue
        if rec["has_exp_v24"] and float(rec["v24_val"]) < 100.0 - 1e-9:
            continue
        fkey_c1 = f"R0_RWC1:{rec['eff_eid']}"
        best_side_cand: Optional[Dict[str, Any]] = None
        for a_side, h_side in (("YES", "NO"), ("NO", "YES")):
            c_c1 = _eval_rw_maker_hedge_pair(
                rec, a_side, rec, h_side,
                sub_engine="LP_REWARD_COMPLETE_SET_MAKER_SHIELD",
                fkey=fkey_c1,
                cluster_id=fkey_c1,
                c1_instant_merge=True,
                negrisk_instant_convert=False,
            )
            if _r0_better_maker_orientation(c_c1, best_side_cand):
                best_side_cand = c_c1
        if best_side_cand is not None:
            candidates.append(best_side_cand)

    # Deduplicate by `(anchor_market_id, anchor_side)` keeping highest-scoring hedge pairing
    best_by_anchor: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for cand in candidates:
        ak = (str(cand.get("market_id") or ""), str(cand.get("side") or ""))
        prev = best_by_anchor.get(ak)
        if prev is None or (
            compute_r0_velocity_score(cand) + 8.0 * math.log1p(max(0.0, _sf(cand.get("daily_pool_usd"), 0.0))),
            _sf(cand.get("edge_bps"), 0.0),
        ) > (
            compute_r0_velocity_score(prev) + 8.0 * math.log1p(max(0.0, _sf(prev.get("daily_pool_usd"), 0.0))),
            _sf(prev.get("edge_bps"), 0.0),
        ):
            best_by_anchor[ak] = cand

    deduped = list(best_by_anchor.values())
    if watchlist_near_arb_scan:
        deduped.sort(
            key=lambda c: (
                1 if bool(c.get("currently_in_arb")) else 0,
                -_sf(c.get("raw_l1_pair_sum"), 2.0),
                math.log1p(max(0.0, _sf(c.get("daily_pool_usd"), 0.0))),
                1 if bool(c.get("negrisk_instant_convert_eligible")) else 0,
            ),
            reverse=True,
        )
        return deduped[:24]
    deduped.sort(
        key=lambda c: (
            compute_r0_velocity_score(c) + 8.0 * math.log1p(max(0.0, _sf(c.get("daily_pool_usd"), 0.0))),
            _sf(c.get("edge_bps"), 0.0),
        ),
        reverse=True,
    )
    return select_top_k_r0_rungs(deduped, max_k=6)


# ---------------------------------------------------------------------------
# PCL-143: Sub-Second Sharded WebSocket Watchlist & Live Bridge Signal Helpers
#          for Top 15 `R0_44` Cross-Condition Pairs + Top 15 `R0_39`/`R0_42` Slates
# ---------------------------------------------------------------------------

@dataclass
class R0FastL2Book:
    """Zero-dependency L2 book view compatible with all `evaluate_r0_*` evaluators."""

    token_id: str
    bids: List[Tuple[float, float]]
    asks: List[Tuple[float, float]]
    ts: float = 0.0

    @property
    def best_bid(self) -> float:
        return float(self.bids[0][0]) if self.bids else 0.0

    @property
    def best_ask(self) -> float:
        return float(self.asks[0][0]) if self.asks else 1.0

    @property
    def spread(self) -> float:
        if not self.bids or not self.asks:
            return 1.0
        return max(0.0, float(self.asks[0][0]) - float(self.bids[0][0]))

    @property
    def midpoint(self) -> float:
        if self.bids and self.asks:
            return 0.5 * (float(self.bids[0][0]) + float(self.asks[0][0]))
        if self.bids:
            return float(self.bids[0][0])
        if self.asks:
            return float(self.asks[0][0])
        return 0.5

    def top_k_obi(self, k: int = 3) -> float:
        b_sz = sum(float(sz) for _, sz in self.bids[:k])
        a_sz = sum(float(sz) for _, sz in self.asks[:k])
        tot = b_sz + a_sz
        return ((b_sz - a_sz) / tot) if tot > 0.0 else 0.0


def coerce_r0_l2_book_view(raw_book: Any, token_id: str = "", *, max_levels: int = 12) -> Optional[Any]:
    """Converts a WS/REST dict `{'bids': [...], 'asks': [...]}` or `L2BookSnapshot` into an `evaluate_r0_*` book."""
    if raw_book is None:
        return None
    if hasattr(raw_book, "bids") and hasattr(raw_book, "asks") and hasattr(raw_book, "best_bid") and hasattr(raw_book, "best_ask"):
        b_attr = getattr(raw_book, "bids", None)
        a_attr = getattr(raw_book, "asks", None)
        if isinstance(b_attr, (list, tuple)) and isinstance(a_attr, (list, tuple)):
            if (not b_attr or isinstance(b_attr[0], (tuple, list))) and (not a_attr or isinstance(a_attr[0], (tuple, list))):
                return raw_book
    if not isinstance(raw_book, Mapping):
        return None

    def _parse_side(rows: Any, desc: bool) -> List[Tuple[float, float]]:
        out: List[Tuple[float, float]] = []
        if not isinstance(rows, Sequence):
            return out
        for r in rows:
            if isinstance(r, Mapping):
                px = _sf(r.get("price"), 0.0)
                sz = _sf(r.get("size"), 0.0)
            elif isinstance(r, (tuple, list)) and len(r) >= 2:
                px = _sf(r[0], 0.0)
                sz = _sf(r[1], 0.0)
            else:
                continue
            if 0.0 < px < 1.0 and sz > 0.0:
                out.append((round(px, 4), round(sz, 4)))
        out.sort(key=lambda kv: (-kv[0] if desc else kv[0]))
        return out[:max_levels]

    bids = _parse_side(raw_book.get("bids"), desc=True)
    asks = _parse_side(raw_book.get("asks"), desc=False)
    tok_s = str(token_id or raw_book.get("asset_id") or raw_book.get("token_id") or "").strip()
    return R0FastL2Book(token_id=tok_s, bids=bids, asks=asks)


def serialize_compact_l2_seed_book(book: Any, *, max_levels: int = 5) -> Optional[Dict[str, List[Dict[str, str]]]]:
    """Serializes top-K L2 levels into compact CLOB dict format for `seed_book` bootstrap."""
    bk = coerce_r0_l2_book_view(book, max_levels=max_levels)
    if bk is None or (not getattr(bk, "bids", None) and not getattr(bk, "asks", None)):
        return None
    return {
        "bids": [{"price": f"{float(px):.4f}", "size": f"{float(sz):.4f}"} for px, sz in list(bk.bids)[:max_levels]],
        "asks": [{"price": f"{float(px):.4f}", "size": f"{float(sz):.4f}"} for px, sz in list(bk.asks)[:max_levels]],
    }


def build_r0_live_bridge_signal_from_cand(
    cand: Mapping[str, Any],
    *,
    track_id: str,
    books: Mapping[str, Any],
    now_ts: float,
    exec_mode: Optional[str] = None,
    mid: Optional[str] = None,
    cid_s: Optional[str] = None,
    tok: Optional[str] = None,
    cycle_meta_by_mid: Optional[Mapping[str, Mapping[str, Any]]] = None,
    ws_fast_snipe: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Canonical `live_graduated_signals.jsonl` & sub-second Harvester WS fast-queue signal builder
    shared across `BarbellShadowArena` and `eval_ws_r0_top30_slates_impl` (`PCL-143`).
    """
    is_promoted_r0 = track_id in PROMOTED_LIQUID_R0_TRACK_SET
    is_r0_44 = track_id == "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"
    eff_exec_mode = str(exec_mode or cand.get("execution_mode") or "TAKER").upper()
    eff_mid = str(mid if mid is not None else (cand.get("market_id") or "")).strip()
    eff_cid_s = str(cid_s if cid_s is not None else (cand.get("cluster_id") or eff_mid)).strip()
    eff_tok = str(tok if tok is not None else (cand.get("token_id") or "")).strip()
    shares = round(_sf(cand.get("shares"), 0.0), 4)
    eff_cost = _sf(cand.get("box_eff_px"), _sf(cand.get("entry_px"), 1.0))

    vol24 = _sf(cand.get("volume24hr"), 0.0)
    if vol24 <= 0.0 and isinstance(cand.get("legs"), list):
        _leg_vols = [_sf(lg.get("volume24hr"), 0.0) for lg in cand["legs"] if isinstance(lg, Mapping) and "volume24hr" in lg]
        if _leg_vols:
            vol24 = min(_leg_vols)
    if vol24 <= 0.0 and eff_mid and isinstance(cycle_meta_by_mid, Mapping):
        _m_r0_meta = cycle_meta_by_mid.get(eff_mid)
        if isinstance(_m_r0_meta, Mapping):
            vol24 = _sf(_m_r0_meta.get("volume24hr") or _m_r0_meta.get("volumeNum"), 0.0)

    spread = _sf(cand.get("spread"), -1.0)
    if spread < 0.0:
        _legs_sp = [lg for lg in (cand.get("legs") or ()) if isinstance(lg, Mapping)]
        if eff_exec_mode == "R0_MAKER_ANCHOR_BOX" and len(_legs_sp) >= 2:
            _h_tok_sp = str(_legs_sp[1].get("token_id") or "")
            _h_bk_sp = coerce_r0_l2_book_view(books.get(_h_tok_sp), _h_tok_sp) if _h_tok_sp else None
            spread = float(_h_bk_sp.spread) if _h_bk_sp is not None else 0.0
        else:
            _leg_spreads: List[float] = []
            if eff_tok and eff_tok in books:
                _tbk = coerce_r0_l2_book_view(books.get(eff_tok), eff_tok)
                if _tbk is not None:
                    _leg_spreads.append(float(_tbk.spread))
            for _lg in _legs_sp:
                _ltok = str(_lg.get("token_id") or "")
                if _ltok and _ltok in books:
                    _lbk = coerce_r0_l2_book_view(books.get(_ltok), _ltok)
                    if _lbk is not None:
                        _leg_spreads.append(float(_lbk.spread))
            spread = max(_leg_spreads) if _leg_spreads else 0.0

    leg2_depth = _sf(cand.get("leg2_ask_depth_shares"), -1.0)
    if leg2_depth < 0.0 and isinstance(cand.get("legs"), list) and len(cand["legs"]) >= 2:
        _l2_tok = str(cand["legs"][1].get("token_id") or "")
        _l2_bk = coerce_r0_l2_book_view(books.get(_l2_tok), _l2_tok) if _l2_tok else None
        if _l2_bk is not None and getattr(_l2_bk, "asks", None):
            _tot_l2_d = 0.0
            _max_l2_px = float(_l2_bk.best_ask) + 0.02
            for lv in _l2_bk.asks:
                _lv_px = _sf(lv["price"], 0.0) if isinstance(lv, Mapping) else (
                    _sf(lv[0], 0.0) if isinstance(lv, (tuple, list)) and len(lv) >= 2 else _sf(getattr(lv, "price", 0.0), 0.0)
                )
                _lv_sz = _sf(lv["size"], 0.0) if isinstance(lv, Mapping) else (
                    _sf(lv[1], 0.0) if isinstance(lv, (tuple, list)) and len(lv) >= 2 else _sf(getattr(lv, "size", 0.0), 0.0)
                )
                if _lv_px > 0.0 and _lv_sz > 0.0 and _lv_px <= _max_l2_px:
                    _tot_l2_d += _lv_sz
            leg2_depth = _tot_l2_d

    _legs_bridge = [lg for lg in (cand.get("legs") or ()) if isinstance(lg, Mapping)]
    _is_zero_fee_box = (
        _sf(cand.get("fee_rate"), 0.0) == 0.0
        and all(_sf(_lg.get("fee_rate"), 0.0) == 0.0 for _lg in _legs_bridge)
        and (
            bool(_legs_bridge)
            or ("fee_rate" in cand and cand.get("fee_rate") is not None)
            or str(cand.get("fee_type") or "").strip().lower() in ("zero_fee", "zero_fees", "zero_fee_maker_anchor")
        )
    )
    _is_rw44_fast_settle = bool(
        is_r0_44 and (bool(cand.get("c1_instant_merge_eligible")) or bool(cand.get("negrisk_instant_convert_eligible")))
    )
    _max_eff_cost = ((0.992 if _is_rw44_fast_settle else 0.991) if _is_zero_fee_box else 0.985)
    _min_leg2_mult = 1.50 if _is_zero_fee_box else 2.25
    _max_spread = (0.06 if (is_r0_44 and not bool(cand.get("c1_instant_merge_eligible"))) else 0.04)

    if is_promoted_r0:
        _is_pc_rw44 = bool(is_r0_44 and str(cand.get("sub_engine") or "") == "POST_CLINCH_REWARD_SHIELD" and _sf(cand.get("daily_pool_usd"), 0.0) > 0.0)
        if not ((is_r0_44 and _sf(cand.get("daily_pool_usd"), 0.0) >= 20.0 - 1e-9) or _is_pc_rw44):
            if vol24 < 250.0 - 1e-9:
                return None
        if spread > _max_spread + 1e-9:
            return None
        if eff_exec_mode == "R0_MAKER_ANCHOR_BOX":
            if shares <= 0.0 or eff_cost > _max_eff_cost + 1e-9:
                return None
            if leg2_depth < _min_leg2_mult * shares - 1e-6:
                return None
        elif eff_exec_mode == "R0_TAKER_BOX":
            if shares <= 0.0 or eff_cost > _max_eff_cost + 1e-9:
                return None
            if leg2_depth >= 0.0 and leg2_depth < _min_leg2_mult * shares - 1e-6:
                return None
        elif _is_pc_rw44:
            if shares <= 0.0 or not (0.985 - 1e-9 <= eff_cost <= 0.998 + 1e-9):
                return None
            if str(cand.get("uma_status") or "").strip().lower() != "proposed":
                return None

    r0_exec_mode = str(cand.get("r0_execution_mode") or eff_exec_mode).upper()
    side_u = str(cand.get("side") or "YES").upper()
    sig_id_s = (
        f"WSR0_{track_id[:5]}_{eff_mid}_{side_u}_{int(float(now_ts) // 5)}"
        if ws_fast_snipe
        else f"BB_{track_id[:5]}_{eff_mid}_{cand.get('side')}_{int(float(now_ts) // 45)}"
    )
    sig_payload: Dict[str, Any] = {
        "signal_id": sig_id_s,
        "track_id": track_id,
        "market_id": eff_mid,
        "condition_id": str(cand.get("condition_id") or ""),
        "event_id": str(cand.get("event_id") or ""),
        "cluster_id": eff_cid_s,
        "factor_key": str(cand.get("factor_key") or eff_cid_s),
        "question": str(cand.get("question") or "")[:140],
        "side": side_u,
        "token_id": eff_tok,
        "neg_risk": bool(cand.get("neg_risk", False)),
        "order_version": int(_sf(cand.get("order_version"), 2)),
        "uma_status": str(cand.get("uma_status") or ""),
        "execution_mode": eff_exec_mode,
        "r0_execution_mode": r0_exec_mode,
        "r0_structure": str(cand.get("r0_structure") or "SINGLE_LEG_LOCK"),
        "limit_px": _sf(cand.get("limit_px"), _sf(cand.get("entry_px"))),
        "box_eff_px": round(eff_cost, 5),
        "p_side_model": 1.0,
        "edge_bps": _sf(cand.get("edge_bps")),
        "tte_days": round(_sf(cand.get("tte_days")), 3),
        "end_ts": round(_sf(cand.get("end_ts")), 3),
        "fee_rate": _sf(cand.get("fee_rate"), 0.0),
        "fee_exponent": _sf(cand.get("fee_exponent"), 1.0),
        "shares": shares,
        "volume24hr": round(vol24, 2),
        "spread": round(spread, 5),
        "suggested_notional_usd": round(_sf(cand.get("notional_usd"), 10.0), 4),
    }
    if cand.get("sub_engine"):
        sig_payload["sub_engine"] = str(cand["sub_engine"])
    if ws_fast_snipe:
        sig_payload["source"] = "BARBELL"
        sig_payload["ws_fast_snipe"] = True
        sig_payload["emitted_ts"] = round(float(now_ts), 3)
        sig_payload["ttl_sec"] = 35.0
    if leg2_depth >= 0.0:
        sig_payload["leg2_ask_depth_shares"] = round(leg2_depth, 2)
    if eff_exec_mode == "R0_MAKER_ANCHOR_BOX":
        sig_payload["quote_ttl_sec"] = round(min(600.0, max(30.0, _sf(cand.get("quote_ttl_sec"), 300.0))), 1)
        for _hk in ("hedge_market_id", "hedge_token_id", "hedge_side", "max_box_cost_net"):
            if cand.get(_hk) is not None:
                sig_payload[_hk] = cand[_hk]
        if isinstance(cand.get("hedge_leg"), Mapping):
            sig_payload["hedge_leg"] = dict(cand["hedge_leg"])
    elif "MAKER" in eff_exec_mode:
        sig_payload["quote_ttl_sec"] = round(max(60.0, _sf(cand.get("quote_ttl_sec"), 900.0)), 1)
    if isinstance(cand.get("legs"), list) and cand["legs"]:
        sig_payload["legs"] = [dict(lg) for lg in cand["legs"] if isinstance(lg, Mapping)]
    if _sf(cand.get("game_start_ts"), 0.0) > 0.0:
        sig_payload["game_start_ts"] = round(_sf(cand.get("game_start_ts")), 3)
    if bool(cand.get("allow_inplay")):
        sig_payload["allow_inplay"] = True
    if bool(cand.get("negrisk_instant_convert_eligible")):
        sig_payload["negrisk_instant_convert_eligible"] = True
        if cand.get("convert_m_legs") is not None:
            sig_payload["convert_m_legs"] = int(_sf(cand.get("convert_m_legs"), 2))
        if cand.get("neg_risk_market_id"):
            sig_payload["neg_risk_market_id"] = str(cand["neg_risk_market_id"]).strip()
        if isinstance(cand.get("question_indices"), (list, tuple)) and len(cand["question_indices"]) == 2:
            sig_payload["question_indices"] = [int(cand["question_indices"][0]), int(cand["question_indices"][1])]
        if cand.get("neg_risk_fee_bips") is not None:
            sig_payload["neg_risk_fee_bips"] = int(_sf(cand.get("neg_risk_fee_bips"), 0))
        if cand.get("negrisk_clean_outcome_count") is not None:
            sig_payload["negrisk_clean_outcome_count"] = int(_sf(cand.get("negrisk_clean_outcome_count"), 3))
        if isinstance(cand.get("free_tail_yes_tokens"), list) and cand.get("free_tail_yes_tokens"):
            sig_payload["free_tail_yes_tokens"] = [dict(ft) for ft in cand["free_tail_yes_tokens"] if isinstance(ft, Mapping)]
    elif "negrisk_instant_convert_eligible" in cand and cand.get("negrisk_instant_convert_eligible") is False:
        sig_payload["negrisk_instant_convert_eligible"] = False
    if bool(cand.get("c1_instant_merge_eligible")):
        sig_payload["c1_instant_merge_eligible"] = True
    elif "c1_instant_merge_eligible" in cand and cand.get("c1_instant_merge_eligible") is False:
        sig_payload["c1_instant_merge_eligible"] = False
    if bool(cand.get("deterministic_clinch_verified")):
        sig_payload["deterministic_clinch_verified"] = True
    if bool(cand.get("post_clinch_reward_shield")):
        sig_payload["post_clinch_reward_shield"] = True
    for _rw_k in ("rewards_min_size", "daily_pool_usd", "rewards_daily_rate", "rewards_max_spread_cents", "redemption_carry_per_share"):
        if cand.get(_rw_k) is not None:
            sig_payload[_rw_k] = round(_sf(cand.get(_rw_k), 0.0), 5)
    for _ok in ("asset", "gpu_code", "league", "station"):
        if cand.get(_ok):
            sig_payload[_ok] = str(cand[_ok]).strip().upper()
    return sig_payload


_WATCHLIST_MARKET_KEYS: Tuple[str, ...] = (
    "id",
    "conditionId",
    "_event_id",
    "_event_title",
    "question",
    "groupItemTitle",
    "resolutionSource",
    "description",
    "outcomes",
    "clobTokenIds",
    "endDate",
    "startDate",
    "gameStartTime",
    "negRisk",
    "negRiskAugmented",
    "negRiskMarketID",
    "negRiskFeeBips",
    "questionID",
    "feesEnabled",
    "feeType",
    "feeSchedule",
    "orderPriceMinTickSize",
    "minimum_tick_size",
    "volume24hr",
    "volumeNum",
    "umaResolutionStatus",
    "active",
    "closed",
    "acceptingOrders",
    "category",
)


def _slim_watchlist_market(m: Mapping[str, Any], *, event_fallback: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k in _WATCHLIST_MARKET_KEYS:
        if k in m and m[k] is not None:
            val = m[k]
            if k == "description" and isinstance(val, str):
                val = val[:320]
            elif k in ("question", "_event_title") and isinstance(val, str):
                val = val[:180]
            out[k] = val
    if isinstance(event_fallback, Mapping):
        if not out.get("_event_id") and event_fallback.get("id"):
            out["_event_id"] = str(event_fallback["id"])
        if not out.get("_event_title") and event_fallback.get("title"):
            out["_event_title"] = str(event_fallback["title"])[:180]
        if not out.get("negRiskMarketID") and event_fallback.get("negRiskMarketID"):
            out["negRiskMarketID"] = str(event_fallback["negRiskMarketID"])
        if out.get("negRiskFeeBips") is None and event_fallback.get("negRiskFeeBips") is not None:
            out["negRiskFeeBips"] = event_fallback["negRiskFeeBips"]
        if not out.get("endDate") and event_fallback.get("endDate"):
            out["endDate"] = event_fallback["endDate"]
    out.setdefault("active", True)
    out.setdefault("closed", False)
    return out


def build_r0_ws_top30_watchlist_payload(
    *,
    nr_events: Sequence[Mapping[str, Any]],
    r44_markets: Sequence[Mapping[str, Any]],
    books: Mapping[str, Any],
    rewards_by_mid: Mapping[str, Any],
    now_ts: float,
    nav_usd: float,
    extract_tokens_fn: Any = None,
    max_r44_slates: int = 15,
    max_nr_slates: int = 15,
) -> Dict[str, Any]:
    """
    PCL-143: Selects the Top 15 active `R0_44` cross-condition LP reward pairs and Top 15 `R0_39`/`R0_42`
    verified `NegRisk` favorite slates (`<= 30` total slates) for direct sub-second subscription on
    Harvester's 6-shard CLOB WebSocket tracker.
    """
    r44_slates: List[Dict[str, Any]] = []
    nr_slates: List[Dict[str, Any]] = []
    all_tokens_ordered: List[str] = []
    seen_tokens: Set[str] = set()
    seed_books_out: Dict[str, Any] = {}

    def _add_mkt_tokens_and_seeds(m_slim: Mapping[str, Any]) -> Tuple[str, str]:
        yt, nt = extract_verified_yes_no_tokens(m_slim, extract_tokens_fn)
        for t in (yt, nt):
            if t:
                if t not in seen_tokens:
                    seen_tokens.add(t)
                    all_tokens_ordered.append(t)
                if t not in seed_books_out and t in books:
                    sb = serialize_compact_l2_seed_book(books.get(t), max_levels=5)
                    if sb is not None:
                        seed_books_out[t] = sb
        return yt, nt

    # 1. Top 15 `R0_44` Cross-Condition LP Reward Pairs (active arbs + dormant near-arbs within <= 1.075)
    mkt_by_id: Dict[str, Mapping[str, Any]] = {}
    mkts_by_nrm: Dict[str, List[Mapping[str, Any]]] = {}
    for m_r in r44_markets or ():
        if not isinstance(m_r, Mapping):
            continue
        mid_s = str(m_r.get("id") or "").strip()
        if mid_s and mid_s not in mkt_by_id:
            mkt_by_id[mid_s] = m_r
            nrm_s = str(m_r.get("negRiskMarketID") or "").strip().lower()
            if nrm_s and m_r.get("negRisk") is True:
                mkts_by_nrm.setdefault(nrm_s, []).append(m_r)

    if r44_markets and books and rewards_by_mid and max_r44_slates > 0:
        near_r44 = evaluate_r0_44_hedged_lp_reward_complete_set_shield(
            r44_markets,
            books,
            rewards_by_mid,
            now_ts=now_ts,
            nav_usd=max(100.0, float(nav_usd)),
            extract_tokens_fn=extract_tokens_fn,
            watchlist_near_arb_scan=True,
        )
        seen_r44_pairs: Set[Tuple[str, str]] = set()
        for c44 in near_r44:
            if len(r44_slates) >= int(max_r44_slates):
                break
            mid_a = str(c44.get("market_id") or "").strip()
            mid_h = str(c44.get("hedge_market_id") or "").strip()
            if not mid_a or not mid_h or mid_a == mid_h:
                continue
            pk = (mid_a, mid_h)
            if pk in seen_r44_pairs:
                continue
            ma_raw = mkt_by_id.get(mid_a)
            mh_raw = mkt_by_id.get(mid_h)
            if not isinstance(ma_raw, Mapping) or not isinstance(mh_raw, Mapping):
                continue
            seen_r44_pairs.add(pk)
            ma_slim = _slim_watchlist_market(ma_raw)
            mh_slim = _slim_watchlist_market(mh_raw)
            slate_mkts: List[Dict[str, Any]] = [ma_slim, mh_slim]
            # For Mode A NegRisk 2-NO reward shields, include 1 extra verified sibling so N >= 3 holds on standalone slate eval!
            if bool(c44.get("negrisk_instant_convert_eligible")):
                nrm_k = str(c44.get("neg_risk_market_id") or ma_slim.get("negRiskMarketID") or "").strip().lower()
                for sib_m in mkts_by_nrm.get(nrm_k, ()):
                    sib_id = str(sib_m.get("id") or "").strip()
                    if sib_id and sib_id not in (mid_a, mid_h) and is_clean_r0_market(sib_m, block_weather_kmia=True, reject_placeholders=True):
                        if extract_verified_negrisk_question_index(sib_m, nrm_k) is not None:
                            yt_s, nt_s = extract_verified_yes_no_tokens(sib_m, extract_tokens_fn)
                            if yt_s and nt_s and yt_s in books and nt_s in books:
                                slate_mkts.append(_slim_watchlist_market(sib_m))
                                if len(slate_mkts) >= 4:
                                    break
            slate_toks: List[str] = []
            for sm_i in slate_mkts:
                yt_i, nt_i = _add_mkt_tokens_and_seeds(sm_i)
                for ti in (yt_i, nt_i):
                    if ti and ti not in slate_toks:
                        slate_toks.append(ti)
            a_tok = str(c44.get("token_id") or "").strip()
            h_tok = str(c44.get("hedge_token_id") or "").strip()
            cid_a_l = str(ma_slim.get("conditionId") or "").strip().lower()
            rw_entry = {
                "daily_pool_usd": round(_sf(c44.get("daily_pool_usd"), 0.0), 4),
                "rewards_min_size": round(_sf(c44.get("rewards_min_size"), 0.0), 4),
                "rewards_max_spread_cents": round(_sf(c44.get("rewards_max_spread_cents"), 0.0), 4),
            }
            rw_meta_map: Dict[str, Any] = {mid_a: rw_entry}
            if cid_a_l:
                rw_meta_map[cid_a_l] = rw_entry
            r44_slates.append({
                "slate_id": f"RW:{mid_a}:{c44.get('side')}:{mid_h}:{c44.get('hedge_side')}",
                "kind": "R0_44_PAIR",
                "sub_engine": str(c44.get("sub_engine") or ""),
                "daily_pool_usd": rw_entry["daily_pool_usd"],
                "raw_l1_pair_sum": _sf(c44.get("raw_l1_pair_sum"), 1.0),
                "markets": slate_mkts,
                "rewards_by_mid": rw_meta_map,
                "tokens": slate_toks,
                "l1_trigger_pairs": [[a_tok, h_tok, "ANCHOR_BB_PLUS_HEDGE_BA", 0.996]] if (a_tok and h_tok) else [],
            })

    # 2. Top 15 `R0_39` / `R0_42` Verified Multi-Outcome `NegRisk` Favorite Slates
    if nr_events and books and max_nr_slates > 0:
        scored_nr: List[Tuple[Tuple[int, float, float], Dict[str, Any]]] = []
        seen_eids: Set[str] = set()
        for ev in nr_events:
            if not isinstance(ev, Mapping) or not bool(ev.get("negRisk")):
                continue
            eid = str(ev.get("id") or "").strip()
            if not eid or eid in seen_eids:
                continue
            seen_eids.add(eid)
            tl = str(ev.get("title") or "").lower()
            if "kmia" in tl or "hko.gov.hk" in tl or "hong kong" in tl:
                continue
            if "miami" in tl and any(w in tl for w in ("temp", "°", "degree", "fahrenheit", "celsius", "weather", "high", "low")):
                continue
            ev_nrm_id = str(ev.get("negRiskMarketID") or ev.get("neg_risk_market_id") or "").strip().lower()
            leg_rows: List[Dict[str, Any]] = []
            seen_ev_mids: Set[str] = set()
            seen_ev_cids: Set[str] = set()
            seen_ev_toks: Set[str] = set()
            for m in (ev.get("markets") or ()):
                if not isinstance(m, Mapping) or m.get("negRisk") is not True:
                    continue
                _m_id_d = str(m.get("id") or "").strip()
                _c_id_d = str(m.get("conditionId") or "").strip().lower()
                _t_raw_d = m.get("clobTokenIds")
                if isinstance(_t_raw_d, str):
                    try:
                        _t_parsed_d = json.loads(_t_raw_d)
                    except Exception:
                        _t_parsed_d = _t_raw_d
                else:
                    _t_parsed_d = _t_raw_d
                if isinstance(_t_parsed_d, (list, tuple)):
                    _t_key_d = "|".join(str(x).strip() for x in _t_parsed_d if str(x).strip())
                else:
                    _t_key_d = str(_t_parsed_d or "").strip()
                if (
                    (_m_id_d and _m_id_d in seen_ev_mids)
                    or (_c_id_d and _c_id_d in seen_ev_cids)
                    or (_t_key_d and _t_key_d in seen_ev_toks)
                ):
                    continue
                if _m_id_d:
                    seen_ev_mids.add(_m_id_d)
                if _c_id_d:
                    seen_ev_cids.add(_c_id_d)
                if _t_key_d:
                    seen_ev_toks.add(_t_key_d)
                m_nrm_id = str(m.get("negRiskMarketID") or ev_nrm_id).strip().lower()
                if ev_nrm_id and m_nrm_id != ev_nrm_id:
                    continue
                if not is_clean_r0_market(m, block_weather_kmia=True, reject_placeholders=True):
                    continue
                yt, nt = extract_verified_yes_no_tokens(m, extract_tokens_fn)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                yb = coerce_r0_l2_book_view(books.get(yt), yt)
                nb = coerce_r0_l2_book_view(books.get(nt), nt)
                if yb is None or nb is None or not nb.bids or not nb.asks or not yb.asks:
                    continue
                end_ts = parse_iso_ts_r0(m.get("endDate") or ev.get("endDate"))
                tte_d = (end_ts - float(now_ts)) / 86400.0 if end_ts > float(now_ts) else 0.0
                q_idx = extract_verified_negrisk_question_index(m, m_nrm_id)
                max_tte = 730.0 if q_idx is not None else 60.0
                if not (0.02 <= tte_d <= max_tte):
                    continue
                _, v24_val = _extract_leg_vol24_info(m)
                leg_rows.append({
                    "m": m,
                    "yt": yt,
                    "nt": nt,
                    "yb": yb,
                    "nb": nb,
                    "q_idx": q_idx,
                    "nrm_id": m_nrm_id,
                    "vol24": v24_val,
                })
            if len(leg_rows) < 3:
                continue
            if len({lr["nrm_id"] for lr in leg_rows if lr["nrm_id"]}) > 1:
                continue
            ver_q_cnt = sum(1 for lr in leg_rows if lr["q_idx"] is not None)
            has_ver_q = 1 if (ver_q_cnt >= 3 and len({lr["q_idx"] for lr in leg_rows if lr["q_idx"] is not None}) == ver_q_cnt) else 0
            leg_rows.sort(key=lambda lr: (float(lr["nb"].best_ask), -float(lr["vol24"])))
            favs = leg_rows[:4]
            min_2no = 2.0
            for i in range(len(favs)):
                for j in range(i + 1, len(favs)):
                    c_ij = min(
                        float(favs[i]["nb"].best_bid) + float(favs[j]["nb"].best_ask),
                        float(favs[j]["nb"].best_bid) + float(favs[i]["nb"].best_ask),
                    )
                    if c_ij < min_2no:
                        min_2no = c_ij
            if min_2no > 1.085:
                continue
            tails = [
                lr for lr in leg_rows[4:]
                if float(lr["yb"].best_ask) >= 0.015
            ]
            tails.sort(key=lambda lr: -float(lr["yb"].best_ask))
            chosen = favs + tails[:2]
            tot_v24 = sum(max(0.0, float(lr["vol24"])) for lr in chosen)
            scored_nr.append((
                (has_ver_q, -round(min_2no, 5), round(math.log1p(tot_v24), 4)),
                {
                    "eid": eid,
                    "ev": ev,
                    "chosen": chosen,
                    "favs": favs,
                    "min_2no": round(min_2no, 5),
                    "has_ver_q": bool(has_ver_q),
                },
            ))
        scored_nr.sort(key=lambda x: x[0], reverse=True)
        for _, item in scored_nr[: int(max_nr_slates)]:
            ev_raw = item["ev"]
            slim_mkts = [_slim_watchlist_market(lr["m"], event_fallback=ev_raw) for lr in item["chosen"]]
            slate_toks_nr: List[str] = []
            for sm_n in slim_mkts:
                yt_n, nt_n = _add_mkt_tokens_and_seeds(sm_n)
                for tn in (yt_n, nt_n):
                    if tn and tn not in slate_toks_nr:
                        slate_toks_nr.append(tn)
            fav_no_toks = [str(lr["nt"]) for lr in item["favs"] if lr.get("nt")]
            trig_nr: List[List[Any]] = []
            for i in range(len(fav_no_toks)):
                for j in range(i + 1, len(fav_no_toks)):
                    trig_nr.append([fav_no_toks[i], fav_no_toks[j], "MIN_2NO", 0.996])
            nr_slates.append({
                "slate_id": f"NR:{item['eid']}",
                "kind": "NEGRISK_39_42",
                "min_2no_l1_sum": item["min_2no"],
                "verified_qidx": item["has_ver_q"],
                "event": {
                    "id": str(ev_raw.get("id") or item["eid"]),
                    "title": str(ev_raw.get("title") or "")[:180],
                    "negRisk": True,
                    "negRiskAugmented": bool(ev_raw.get("negRiskAugmented", False)),
                    "negRiskMarketID": str(ev_raw.get("negRiskMarketID") or ""),
                    "negRiskFeeBips": ev_raw.get("negRiskFeeBips"),
                    "endDate": ev_raw.get("endDate"),
                    "startTime": ev_raw.get("startTime"),
                    "gameStartTime": ev_raw.get("gameStartTime"),
                    "markets": slim_mkts,
                },
                "tokens": slate_toks_nr,
                "l1_trigger_pairs": trig_nr,
            })

    return {
        "schema_version": "r0_ws_top30_watchlist_v1",
        "updated_ts": round(float(now_ts), 3),
        "r0_44_slate_count": len(r44_slates),
        "negrisk_slate_count": len(nr_slates),
        "total_slate_count": len(r44_slates) + len(nr_slates),
        "token_count": len(all_tokens_ordered),
        "tokens": all_tokens_ordered,
        "slates": r44_slates + nr_slates,
        "seed_books": seed_books_out,
    }
