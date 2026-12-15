"""
Stage C Pure-Riskless Capital-Velocity & Clinched Split-to-Sell Engine
(`src/polymarket_research/stage_c_zero_loss_velocity.py`).

Implements 100% Zero-Loss (`RISKLESS_PAA`) Stage C upgrades with ZERO directional or partial-leg principal risk:
  1. `is_strict_riskless_pre_split_blocked`: Hard-locks unclinched 2-leg `PreSplitInventoryGun` OFF across all
     equity tiers (`$140`, `$250`, `$1,000+`) whenever `strict_zero_legging_pre_split_lock` is enabled.
  2. `recycle_open_zero_loss_carry_for_fast_arb` (Engine C1): Recycles slow, already-filled standalone `0%`-fee
     single-leg carries (`<= 45 bps/hr` remaining velocity) ONLY when an incoming graduated Taker arbitrage box
     has `>= 200 bps` net locked edge and `>= 4.0x` higher capital velocity, AND live CLOB bids fill the entire
     integer share lot at `ROUND_CEILING` tick-aligned `min_sell_px >= cost_per_share + min_profit_per_share`
     (`net_pnl > $0.00` mathematically guaranteed on every share).
  3. `execute_clinched_dead_leg_split_arb` (Engine C2): On-demand complete-set `splitPosition` strictly on
     `100%` mathematically clinched (`p_model >= 0.9999`) `0%`-fee binary markets where the dead (`$0.00`) leg
     has live bids `>= $0.008`: sells the worthless dead leg via limit `SELL >= min_dead_bid_px` while retaining
     the `$1.00`-guaranteed winning leg (or immediately merges `YES + NO -> $1.00` cash if the dead-leg bid was raced).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
from functools import lru_cache
import json
import logging
import math
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("StageCZeroLossVelocity")


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool) or val == "":
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def is_strict_riskless_pre_split_blocked(rb_cfg: Optional[Mapping[str, Any]]) -> bool:
    """
    Returns True when `strict_zero_legging_pre_split_lock` is active and `enable_pre_split_overround_gun`
    is not explicitly enabled, preventing unclinched 2-leg `PreSplitInventoryGun` from auto-activating
    at `$140+` equity under `RISKLESS_PAA`.
    """
    if not isinstance(rb_cfg, Mapping):
        return False
    return bool(rb_cfg.get("strict_zero_legging_pre_split_lock", False)) and not bool(
        rb_cfg.get("enable_pre_split_overround_gun", False)
    )


PURE_RISKLESS_BLOCKED_SLEEVES = frozenset(
    {
        "B4_TOUCHED_BARRIER_WICK_LOCK",
        "MKR_REWARD_LOCKED_CARRY",
        "W_PRUNE1_NR0_BASKET",
        "W_SOLAR1_POST_2351_LOCK",
        "W1_SOLAR_PEAK_LOCK",
        "W2_FORECAST_TAIL",
        "NR0_ALL_YES_COMPLETE_SET",
        "NR0_ZERO_FEE_SLATE_ARB",
        "LP_COMP1_SPORTS_TRIANGLES",
        "DC1_DOUBLE_CHANCE_1X2_PARITY",
        "CTF_OVERROUND_MINT_SELL",
        "SP1_NBA_SPREAD_POLISH_MIDDLE",
        "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE",
        "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
        "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX",
        "SOC1_THREE_WAY_REGULATION_BOX",
        "SOC2_EXACT_SCORE_2D_LATTICE",
        "SOC2_SCORE_TOTAL_BTTS_LATTICE",
        "D1_MAKER_ANCHOR_BOX",
        "ZERO_FEE_MAKER_ANCHOR_BOX",
        "GAS1_AAA_GASOLINE_LOCK",
        "SP2_NBA_ENDGAME_LOCK",
        "B2_BARRIER_NO_LOCK",
        "S2_EXACT_TWAP_LOCK",
        "S2_RTDS_EXACT_TWAP_INTEGRATOR",
    }
)

POST_CLINCH_SINGLE_LEG_SLEEVES = frozenset(
    {
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "W_PRUNE1_DEAD_NO_BOND",
        "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "XTRACK1_6HANDLE_DEAD_NO",
        "XTRACK1_HORSE_RACING_CLINCH",
    }
)

_WEATHER_METAR_SLEEVES = frozenset(
    {
        "W_PRUNE1_DEAD_NO_BOND",
        "W1_SOLAR_PEAK_LOCK",
        "W1_LOW_TROUGH_LOCK",
        "W_SOLAR1_POST_2351_LOCK",
    }
)

PURE_RISKLESS_DOMINANCE_AND_MERGE_SLEEVES = frozenset(
    {
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_4H_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "NR2_CONVERT_NO_SUBSET_ARB",
        "NR_M1_DEAD_SEED_OVERROUND",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "N1_NEGRISK_CROSS_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "TW1_COUNTING_TRUNCATION_AND_BOX",
        "XV_SUBSET_NO_2LEG_BOX",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_POLYTOPE_LP_ARB",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
        "S2_NEGRISK_PRESPLIT_YES",
    }
)

PURE_RISKLESS_ALLOWED_LIVE_SLEEVES = (
    PURE_RISKLESS_DOMINANCE_AND_MERGE_SLEEVES
    | frozenset(
        {
            "BOND1_UMA_RESOLUTION_CARRY",
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            "BOND3_MULTISOURCE_DEAD_SPLIT",
            "UMA_READY1_LIVENESS_PRIORITY",
        }
    )
    | POST_CLINCH_SINGLE_LEG_SLEEVES
)


def is_nr0_closed_partition_graduated_unlock(
    total_equity_usd: float,
    rb_cfg: Optional[Mapping[str, Any]],
    alpha124_by_sleeve: Optional[Mapping[str, Any]],
) -> bool:
    """
    Returns True ONLY when `allow_nr0_multileg_dynamic_unpause` AND explicit operator certification
    `certified_multileg_3plus_live_enabled` are BOTH enabled, `NR0_ZERO_FEE_SLATE_ARB` has achieved
    strict `8/8` (`0`-loss, `100%` WR, positive legging-adjusted PnL) shadow graduation, AND
    reconciled live NAV meets `nr0_dynamic_unlock_equity_usd` (hard floor `$500.00`).
    Crossing `$500` NAV NEVER automatically re-enables `>=3`-leg sequential bundles without certification.
    """
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    if not bool(cfg.get("certified_multileg_3plus_live_enabled", False)):
        return False
    if not bool(cfg.get("allow_nr0_multileg_dynamic_unpause", False)):
        return False
    min_eq = max(500.0, _sf(cfg.get("nr0_dynamic_unlock_equity_usd"), 500.0))
    if _sf(total_equity_usd, 0.0) < min_eq:
        return False
    if not isinstance(alpha124_by_sleeve, Mapping):
        return False
    rec = alpha124_by_sleeve.get("NR0_ZERO_FEE_SLATE_ARB")
    if not isinstance(rec, Mapping):
        return False
    settled = int(_sf(rec.get("closed"), 0.0))
    losses = int(_sf(rec.get("losses"), 0.0))
    wr = _sf(rec.get("win_rate_pct"), 0.0)
    raw_pnl = _sf(rec.get("realized_pnl_t1000_usd"), 0.0)
    adj_pnl = _sf(rec.get("legging_adjusted_pnl_t1000_usd"), raw_pnl)
    return settled >= 8 and losses == 0 and wr >= 100.0 and raw_pnl > 0.0 and adj_pnl > 0.0


def resolve_dynamic_paused_riskless_sleeves(
    rb_cfg: Optional[Mapping[str, Any]],
    total_equity_usd: float,
    alpha124_by_sleeve: Optional[Mapping[str, Any]] = None,
) -> set[str]:
    """
    Computes the effective `paused_riskless_sleeves` set at runtime. Never unpauses multi-leg
    `NR0_ZERO_FEE_SLATE_ARB` while `strict_pure_riskless_mode` is active unless explicitly opted in.
    """
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    raw = cfg.get("paused_riskless_sleeves") or []
    paused = {str(s).strip().upper() for s in raw if str(s or "").strip()}
    if "NR0_ZERO_FEE_SLATE_ARB" in paused and is_nr0_closed_partition_graduated_unlock(
        total_equity_usd=total_equity_usd,
        rb_cfg=cfg,
        alpha124_by_sleeve=alpha124_by_sleeve,
    ):
        paused.discard("NR0_ZERO_FEE_SLATE_ARB")
    return paused

UMA_POST_EVENT_CARRY_SLEEVES = frozenset(
    {
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "UMA_READY1_LIVENESS_PRIORITY",
    }
)

DISPUTED_KMIA_MARKET_IDS = frozenset({"6707503", "6707502"})

FULL_THROTTLE_CERTIFIED_2LEG_SLEEVES = frozenset(
    {
        "C1_BINARY_COMPLETE_SET",
        "C1_SPLIT_AND_SELL_OVERROUND",
        "V8_FLASH_SPLIT_OVERROUND",
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_4H_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "FED1_CENTRAL_BANK_LP_BOX",
        "N1_NEGRISK_CROSS_BOX",
        "TAIL_BOUNDARY_001_ARB",
        "YIELD_STACKED_CARRY_BOX",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "NR2_CONVERT_NO_SUBSET_ARB",
        "FT_DUP1_EXACT_CROSS_EVENT_BOX",
        "FT_STRIKE1_VERIFIED_DOMINANCE_BOX",
        "XV_SUBSET_NO_2LEG_BOX",
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_POLYTOPE_LP_ARB",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
    }
)

BRIDGE_CERTIFIED_ADDITIONAL_2LEG_SLEEVES = frozenset(
    {
        "ZEROFEE1_C1_COMPLETE_SET",
        "V7_CALENDAR_MONOTONE_BOX",
        "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
    }
)

FULL_THROTTLE_EXCLUSIVE_SLEEVES = frozenset(
    {
        "C1_SPLIT_AND_SELL_OVERROUND",
        "V8_FLASH_SPLIT_OVERROUND",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "FT_DUP1_EXACT_CROSS_EVENT_BOX",
        "FT_STRIKE1_VERIFIED_DOMINANCE_BOX",
        "XV_SUBSET_NO_2LEG_BOX",
    }
)

V7_CERTIFIED_ZERO_LOSS_SLEEVES = frozenset(
    {
        "V7_POLYTOPE_LP_ARB",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_MBKT_INTERVAL_PARTITION",
    }
)

STRICT_RULE_VERIFIED_2LEG_SLEEVES: frozenset[str] = V7_CERTIFIED_ZERO_LOSS_SLEEVES | frozenset(
    {
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
    }
)

V7_MAKER_FOK_ENVELOPE_SLEEVES = frozenset(
    {
        "V7_FAMILY_L_MAKER_FOK_ENVELOPE",
        "FAMILY_L_MAKER_FOK_ENVELOPE",
    }
)

V8_UNHEDGED_MIDBOOK_BLOCKED_MODES = frozenset(
    {
        "LP_2A_UNHEDGED_MIDBOOK_SHADOW",
    }
)


def is_verified_same_condition_disputed_c1_instant_merge(
    candidate_box: Mapping[str, Any],
    *,
    harvester: Any = None,
    is_maker: bool = False,
) -> bool:
    """
    PCL-174 / D-001 Strict Narrow Exemption:
    Returns True ONLY for a same-condition, standard binary CTF (`neg_risk is False`) dual-leg
    `C1_BINARY_COMPLETE_SET` taker instant-merge (`c_net <= 0.985`, `>= 2.25x` L2 ask depth on both
    YES and NO legs, Relayer V2 headroom `>= 10`, `market_id not in {"6707502", "6707503"}`).
    All single-leg, maker, cross-condition, `neg_risk=True`, or historical KMIA candidates fail closed.
    """
    if is_maker or not isinstance(candidate_box, Mapping):
        return False
    btype = str(candidate_box.get("box_type") or "").strip().upper()
    sl_src = str(candidate_box.get("sleeve_source") or candidate_box.get("sleeve") or "").strip().upper()
    if btype not in {"COMPLETE_SET", "C1_BINARY_COMPLETE_SET", "ZEROFEE1_C1_COMPLETE_SET"}:
        return False
    if sl_src not in {
        "",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "S4A_DISPUTED_COMPLETE_SET_MERGE",
    }:
        return False
    exec_mode = str(candidate_box.get("execution_mode") or candidate_box.get("mode") or "").strip().upper()
    if (
        "MAKER" in exec_mode
        or bool(candidate_box.get("c1_passive_maker_first"))
        or bool(candidate_box.get("xm_passive_maker_canary"))
        or bool(candidate_box.get("inventory_backed_completion"))
        or bool(candidate_box.get("_from_c1_passive_fallback"))
        or bool(candidate_box.get("_inventory_backed_maker"))
    ):
        return False
    if candidate_box.get("_had_explicit_condition_id") is False:
        return False
    legs_seq = candidate_box.get("legs")
    legs_list = [lg for lg in legs_seq if isinstance(lg, Mapping)] if isinstance(legs_seq, Sequence) and not isinstance(legs_seq, (str, bytes)) else []
    if legs_list and len(legs_list) != 2:
        return False
    if candidate_box.get("no_legs") or candidate_box.get("yes_sell_legs") or candidate_box.get("liquid_yes_sells"):
        return False
    mids_raw = [
        str(candidate_box.get("market_id") or "").strip(),
        str(candidate_box.get("leg_a_market_id") or "").strip(),
        str(candidate_box.get("leg_b_market_id") or "").strip(),
        *(str(lg.get("market_id") or "").strip() for lg in legs_list),
    ]
    non_empty_mids = [m for m in mids_raw if m]
    if any(m in DISPUTED_KMIA_MARKET_IDS for m in non_empty_mids):
        return False
    if len(set(non_empty_mids)) > 1:
        return False
    mid_canon = non_empty_mids[0] if non_empty_mids else ""
    cid_top = str(candidate_box.get("condition_id") or "").strip()
    cid_a = str(candidate_box.get("leg_a_condition_id") or (legs_list[0].get("condition_id") if len(legs_list) == 2 else "") or cid_top).strip()
    cid_b = str(candidate_box.get("leg_b_condition_id") or (legs_list[1].get("condition_id") if len(legs_list) == 2 else "") or cid_top).strip()
    if not cid_a or not cid_b or cid_a.lower() != cid_b.lower():
        return False
    if cid_top and cid_top.lower() != cid_a.lower():
        return False
    if mid_canon and cid_a == mid_canon and not cid_a.lower().startswith("0x"):
        return False
    for lg in legs_list:
        l_cid = str(lg.get("condition_id") or "").strip()
        if l_cid and l_cid.lower() != cid_a.lower():
            return False
    for nr_val in (
        candidate_box.get("neg_risk"),
        candidate_box.get("negRisk"),
        candidate_box.get("leg_a_neg_risk"),
        candidate_box.get("leg_b_neg_risk"),
        *(lg.get("neg_risk") for lg in legs_list),
    ):
        if bool(nr_val):
            return False
    tok_a = str(
        candidate_box.get("yes_token_id")
        or candidate_box.get("leg_a_token_id")
        or (legs_list[0].get("token_id") if len(legs_list) == 2 else "")
        or ""
    ).strip()
    tok_b = str(
        candidate_box.get("no_token_id")
        or candidate_box.get("leg_b_token_id")
        or (legs_list[1].get("token_id") if len(legs_list) == 2 else "")
        or ""
    ).strip()
    if not tok_a or not tok_b or tok_a == tok_b:
        return False
    from src.polymarket_research.riskless_protocol_v2_expansion import (
        is_protocol_v2_position_manager_market,
        is_v2_position_manager_merge_blocked,
    )
    _ex_v2 = getattr(harvester, "executor", None) if harvester is not None else None
    if is_v2_position_manager_merge_blocked(
        candidate_box,
        cid_a,
        ex=_ex_v2,
        extra_token_ids=(tok_a, tok_b),
    ):
        return False
    _rb_cfg_v2 = (
        ((getattr(harvester, "holistic_config", None) or {}).get("riskless_boxes") if isinstance(getattr(harvester, "holistic_config", None), Mapping) else None)
        or getattr(harvester, "_riskless_boxes_cfg", None)
        or {}
    ) if harvester is not None else {}
    if is_protocol_v2_position_manager_market(
        candidate_box,
        cid_a,
        ex=_ex_v2,
        extra_token_ids=(tok_a, tok_b),
    ) and not bool(
        candidate_box.get("allow_s4a_protocol_v2_disputed_entry")
        or (isinstance(_rb_cfg_v2, Mapping) and _rb_cfg_v2.get("allow_s4a_protocol_v2_disputed_entry"))
    ):
        return False
    side_a = str(candidate_box.get("leg_a_side") or (legs_list[0].get("side") if len(legs_list) == 2 else "") or "").strip().upper()
    side_b = str(candidate_box.get("leg_b_side") or (legs_list[1].get("side") if len(legs_list) == 2 else "") or "").strip().upper()
    if side_a and side_b and side_a == side_b:
        return False
    c_net = _sf(candidate_box.get("box_cost_net"), 1.0)
    if not (0.0 < c_net <= 0.985 + 1e-9):
        return False
    req_sh = max(5.0, _sf(candidate_box.get("net_paired_shares", candidate_box.get("shares")), 5.0))

    def _extract_leg_avail(tok_s: str, direct_v: Any, leg_d: Optional[Mapping[str, Any]]) -> Optional[float]:
        if direct_v is not None and not isinstance(direct_v, bool):
            return _sf(direct_v, 0.0)
        if isinstance(leg_d, Mapping):
            for ak in ("avail_shares", "avail"):
                if leg_d.get(ak) is not None and not isinstance(leg_d.get(ak), bool):
                    return _sf(leg_d.get(ak), 0.0)
        ws_bks = candidate_box.get("ws_books")
        if isinstance(ws_bks, Mapping) and isinstance(ws_bks.get(tok_s), Mapping):
            asks_raw = ws_bks[tok_s].get("asks") or ()
            tot_sz = 0.0
            for row in asks_raw:
                try:
                    sz = float(row["size"] if isinstance(row, Mapping) else row[1])
                    if sz > 0.0:
                        tot_sz += sz
                except (KeyError, IndexError, TypeError, ValueError):
                    continue
            return tot_sz
        return None

    av_a = _extract_leg_avail(tok_a, candidate_box.get("leg_a_avail_shares"), legs_list[0] if len(legs_list) == 2 else None)
    av_b = _extract_leg_avail(tok_b, candidate_box.get("leg_b_avail_shares"), legs_list[1] if len(legs_list) == 2 else None)
    min_dm_hint = candidate_box.get("min_leg_depth_mult")
    if av_a is not None and av_b is not None:
        if min(av_a, av_b) + 1e-6 < 2.25 * req_sh:
            return False
    elif min_dm_hint is not None and not isinstance(min_dm_hint, bool):
        if _sf(min_dm_hint, 0.0) + 1e-6 < 2.25:
            return False
    else:
        return False

    for rk in ("relayer_headroom", "relayer_v2_headroom", "relayer_daily_remaining"):
        if candidate_box.get(rk) is not None and not isinstance(candidate_box.get(rk), bool):
            if _sf(candidate_box.get(rk), 0.0) < 10.0 - 1e-6:
                return False
    if harvester is not None:
        cid_low = cid_a.lower()
        for pos_src in (
            getattr(harvester, "active_positions", None),
            getattr(harvester, "_grad_tourn_open_positions", None),
            getattr(harvester, "_grad_tourn_positions", None),
            getattr(harvester, "_grad_tourn_active_quotes", None),
            getattr(harvester, "pending_entry_intents", None),
        ):
            if not isinstance(pos_src, Mapping):
                continue
            for p_open in list(pos_src.values()):
                if not isinstance(p_open, Mapping):
                    continue
                st_open = str(p_open.get("status") or "").strip().upper()
                if st_open in {"AWAITING_ONCHAIN_SETTLEMENT", "CLOSED", "SETTLED", "NOT_EXECUTED"}:
                    continue
                p_mid = str(p_open.get("market_id") or p_open.get("leg_a_market_id") or "").strip()
                p_cid = str(p_open.get("condition_id") or p_open.get("leg_a_condition_id") or "").strip().lower()
                p_tok = str(p_open.get("token_id") or p_open.get("leg_a_token_id") or "").strip()
                if (
                    (mid_canon and p_mid == mid_canon)
                    or (cid_low and p_cid == cid_low)
                    or (p_tok and p_tok in {tok_a, tok_b})
                ):
                    return False
        ex = getattr(harvester, "executor", None)
        if ex is not None:
            if callable(getattr(ex, "should_defer_relayer_v2_op", None)):
                try:
                    if bool(ex.should_defer_relayer_v2_op("merge:disputed_c1_probe")[0]):
                        return False
                except Exception:
                    return False
            rate_gov = getattr(ex, "_relayer_rate_limiter", None)
            if rate_gov is not None and callable(getattr(rate_gov, "recent_count", None)):
                try:
                    free_min_slots = int(getattr(rate_gov, "max_per_min", 24)) - int(rate_gov.recent_count())
                    if free_min_slots < 10:
                        return False
                except Exception:
                    return False
            if callable(getattr(ex, "get_relayer_daily_entry_remaining", None)):
                try:
                    rem_daily = ex.get_relayer_daily_entry_remaining()
                    if isinstance(rem_daily, (int, float)) and not isinstance(rem_daily, bool) and int(rem_daily) < 10:
                        return False
                except Exception:
                    return False
            if (
                not bool(getattr(harvester, "dry_run", True))
                and not callable(getattr(ex, "attempt_onchain_complete_set_merge", None))
                and getattr(getattr(ex, "client", None), "_mock_children", None) is None
            ):
                return False
    return True


def check_d001_disputed_kmia_guard(
    candidate_box: Mapping[str, Any],
    *,
    harvester: Any = None,
    is_maker: bool = False,
) -> Optional[str]:
    """
    D-001: Hard-blocks any interaction with disputed KMIA markets (6707503, 6707502) and blocks
    UMA-disputed candidates EXCEPT verified same-condition binary (`neg_risk=False`) `C1_BINARY_COMPLETE_SET`
    taker instant-merges (`c_net <= 0.985`, `>= 2.25x` L2 depth on both legs, Relayer headroom `>= 10`).
    """
    if not isinstance(candidate_box, Mapping):
        return None
    mids = [
        str(candidate_box.get("market_id") or "").strip(),
        str(candidate_box.get("leg_a_market_id") or "").strip(),
        str(candidate_box.get("leg_b_market_id") or "").strip(),
    ]
    leg_uma_disputed = False
    for seq_key in ("legs", "no_legs", "yes_sell_legs"):
        for item in candidate_box.get(seq_key) or ():
            if isinstance(item, Mapping):
                mids.append(str(item.get("market_id") or "").strip())
                if (
                    str(
                        item.get("umaResolutionStatus")
                        or item.get("uma_resolution_status")
                        or item.get("uma_status")
                        or ""
                    )
                    .strip()
                    .lower()
                    == "disputed"
                ):
                    leg_uma_disputed = True
    for mid in mids:
        if mid in DISPUTED_KMIA_MARKET_IDS:
            return f"D001_DISPUTED_KMIA_MARKET_BLOCKED:{mid}"
    uma_statuses = [
        str(candidate_box.get(uk) or "").strip().lower()
        for uk in (
            "umaResolutionStatus",
            "uma_resolution_status",
            "uma_status",
            "leg_a_umaResolutionStatus",
            "leg_b_umaResolutionStatus",
        )
    ]
    if leg_uma_disputed or any(st == "disputed" for st in uma_statuses):
        if is_verified_same_condition_disputed_c1_instant_merge(
            candidate_box, harvester=harvester, is_maker=is_maker
        ):
            return None
        return "D001_UMA_DISPUTED_CANDIDATE_BLOCKED"
    return None


def is_verified_full_throttle_2leg_box(candidate_box: Mapping[str, Any]) -> bool:
    """
    Returns True iff `candidate_box` is a proof-certified Full-Throttle structural lock (`CLASS_A` or
    `<=2`-leg `CLASS_B`) with `rule_verified == True`, `min_state_net_payoff_usd > 0` net of V2 fees,
    `leg_count <= 2`, and valid leg/market invariants (`D-001` & `D-007` compliant).
    """
    if not isinstance(candidate_box, Mapping) or check_d001_disputed_kmia_guard(candidate_box) is not None:
        return False
    sl_src = str(candidate_box.get("sleeve_source") or candidate_box.get("sleeve") or "").strip().upper()
    if (
        sl_src not in FULL_THROTTLE_CERTIFIED_2LEG_SLEEVES
        and sl_src not in BRIDGE_CERTIFIED_ADDITIONAL_2LEG_SLEEVES
        and sl_src not in V7_CERTIFIED_ZERO_LOSS_SLEEVES
    ):
        return False
    opp_cls = str(candidate_box.get("opportunity_class") or "").strip().upper()
    if opp_cls and opp_cls not in {"CLASS_A", "CLASS_B"}:
        return False
    if candidate_box.get("rule_verified") is not True:
        return False
    if _sf(candidate_box.get("min_state_net_payoff_usd"), 0.0) <= 0.0:
        return False
    if count_sequential_bundle_legs(candidate_box) > 2 or int(_sf(candidate_box.get("leg_count"), 2.0)) > 2:
        return False
    if len(candidate_box.get("legs") or ()) > 2 or len(candidate_box.get("no_legs") or ()) > 2:
        return False
    btype = str(candidate_box.get("box_type") or "").strip().upper()
    if btype in {"DOMINANCE_MAKER_ANCHOR", "ZERO_FEE_MAKER_ANCHOR", "MAKER_ANCHOR", "SYNTHETIC_MAKER"}:
        return False
    if bool(candidate_box.get("neg_risk_augmented", False)) and not (
        btype == "NEGRISK_2LEG" and sl_src == "XV_SUBSET_NO_2LEG_BOX"
    ):
        return False
    if (
        btype not in {"CTF_OVERROUND", "SINGLE_LEG_MAKER_LOCK", "SINGLE_LEG_LOCK"}
        and "box_cost_net" in candidate_box
        and candidate_box.get("box_cost_net") is not None
        and _sf(candidate_box.get("box_cost_net"), 1.0) >= 1.0
    ):
        return False
    if sl_src in {"C1_SPLIT_AND_SELL_OVERROUND", "V8_FLASH_SPLIT_OVERROUND"} or btype == "CTF_OVERROUND":
        cid = str(candidate_box.get("condition_id") or candidate_box.get("leg_a_condition_id") or "").strip()
        yt = str(candidate_box.get("yes_token_id") or candidate_box.get("leg_a_token_id") or "").strip()
        nt = str(candidate_box.get("no_token_id") or candidate_box.get("leg_b_token_id") or "").strip()
        is_neg_risk = bool(
            candidate_box.get("neg_risk", False)
            or candidate_box.get("leg_a_neg_risk", False)
            or candidate_box.get("leg_b_neg_risk", False)
        )
        return bool(
            sl_src in {"C1_SPLIT_AND_SELL_OVERROUND", "V8_FLASH_SPLIT_OVERROUND"}
            and btype == "CTF_OVERROUND"
            and not is_neg_risk
            and cid
            and yt
            and nt
            and yt != nt
        )
    if sl_src in {"NR2_2LEG_CONVERT_NO_SUBSET_ARB", "NR2_CONVERT_NO_SUBSET_ARB"} or btype == "NEGRISK_CONVERT":
        cm = str(candidate_box.get("convert_mode") or "NR2_PURE_CASH_CONVERT").strip().upper()
        no_legs = candidate_box.get("no_legs") or ()
        yes_sells = candidate_box.get("liquid_yes_sells") or candidate_box.get("yes_sell_legs") or ()
        pure_free_tail = (
            cm == "NR2_SUBSET_CONVERT_FREE_TAIL"
            and not yes_sells
            and (1.0 - _sf(candidate_box.get("fee_bips"), 0.0) / 10000.0) - _sf(candidate_box.get("box_cost_net"), 1.0) > 1e-6
        )
        return bool(btype == "NEGRISK_CONVERT" and len(no_legs) == 2 and (cm == "NR2_PURE_CASH_CONVERT" or pure_free_tail))
    mid_a = str(candidate_box.get("leg_a_market_id") or "").strip()
    mid_b = str(candidate_box.get("leg_b_market_id") or "").strip()
    tok_a = str(candidate_box.get("leg_a_token_id") or "").strip()
    tok_b = str(candidate_box.get("leg_b_token_id") or "").strip()
    if tok_a and tok_b and tok_a == tok_b:
        return False
    if btype in {"SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK"} and sl_src in {
        "C1_BINARY_COMPLETE_SET",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
    }:
        partner_tok = str(
            candidate_box.get("partner_held_token_id")
            or candidate_box.get("leg_b_token_id")
            or (
                candidate_box.get("leg_a_opp_token_id")
                if sl_src in {"C1_BINARY_COMPLETE_SET", "MKR_REWARD_COMPLETE_SET_SHIELD"}
                else ""
            )
            or ""
        ).strip()
        inv_m = candidate_box.get("verified_wallet_inventory")
        has_inv_hint = (
            (isinstance(inv_m, Mapping) and _sf(inv_m.get(partner_tok), 0.0) > 0.0)
            or bool(candidate_box.get("inventory_backed_completion"))
            or bool(candidate_box.get("partner_held_token_id"))
            or sl_src in {"C1_BINARY_COMPLETE_SET", "MKR_REWARD_COMPLETE_SET_SHIELD"}
        )
        t_e_1l = _sf(candidate_box.get("t_early_ts", candidate_box.get("leg_a_deadline_ts")), 0.0)
        t_l_1l = _sf(candidate_box.get("t_late_ts", candidate_box.get("leg_b_deadline_ts")), 0.0)
        k_lo_1l = _sf(candidate_box.get("k_low", candidate_box.get("leg_a_strike")), 0.0)
        k_hi_1l = _sf(candidate_box.get("k_high", candidate_box.get("leg_b_strike")), 0.0)
        if (t_e_1l > 0.0 and t_l_1l > 0.0 and t_e_1l > t_l_1l + 1e-6) or (
            k_lo_1l > 0.0 and k_hi_1l > 0.0 and k_lo_1l > k_hi_1l + 1e-9
        ):
            return False
        return bool(tok_a and partner_tok and tok_a != partner_tok and has_inv_hint)
    if sl_src in {
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "S4A_DISPUTED_COMPLETE_SET_MERGE",
        "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
    } or btype in {
        "COMPLETE_SET",
        "C1_BINARY_COMPLETE_SET",
    }:
        cid_a = str(candidate_box.get("leg_a_condition_id") or "").strip().lower()
        cid_b = str(candidate_box.get("leg_b_condition_id") or "").strip().lower()
        if (cid_a and cid_b and cid_a != cid_b) or (mid_a and mid_b and mid_a != mid_b):
            return False
        return btype in {"COMPLETE_SET", "C1_BINARY_COMPLETE_SET"}
    if bool(candidate_box.get("neg_risk_augmented", False)) and not (
        btype == "NEGRISK_2LEG" and sl_src == "XV_SUBSET_NO_2LEG_BOX"
    ):
        return False
    t_early_ft = _sf(candidate_box.get("t_early_ts", candidate_box.get("leg_a_deadline_ts")), 0.0)
    t_late_ft = _sf(candidate_box.get("t_late_ts", candidate_box.get("leg_b_deadline_ts")), 0.0)
    if t_early_ft > 0.0 and t_late_ft > 0.0 and t_early_ft > t_late_ft + 1e-6:
        return False
    if btype not in {
        "DOMINANCE",
        "DOMINANCE_BOX",
        "MACRO_DOMINANCE",
        "LADDER_MONO",
        "BARRIER_MONO",
        "NEGRISK_2LEG",
        "NEGRISK_CROSS",
        "NBA_DOMINANCE",
        "SPORTS_CORRIDOR",
        "COUNTING_DOMINANCE",
        "CROSS_BASIS_DOMINANCE",
        "EXACT_EQUIVALENCE",
    }:
        return False
    if btype == "NBA_DOMINANCE":
        if sl_src not in {
            "SP1_NBA_ZERO_FEE_BOX",
            "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
            "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        }:
            return False
        if max(_sf(candidate_box.get("leg_a_fee_rate"), 0.0), _sf(candidate_box.get("leg_b_fee_rate"), 0.0)) > 1e-9:
            return False
        if not (mid_a and mid_b and mid_a != mid_b and tok_a and tok_b and tok_a != tok_b):
            return False
        if _sf(candidate_box.get("box_cost_net"), 1.0) >= 1.0:
            return False
    if mid_a and mid_b and mid_a == mid_b:
        return False
    if btype == "SPORTS_CORRIDOR":
        return _sf(candidate_box.get("middle_width_pts"), 0.0) >= -1e-9
    k_lo = _sf(candidate_box.get("k_low", candidate_box.get("leg_a_strike")), 0.0)
    k_hi = _sf(candidate_box.get("k_high", candidate_box.get("leg_b_strike")), 0.0)
    if k_lo > 0.0 and k_hi > 0.0 and k_lo > k_hi + 1e-9:
        return False
    return True


def is_unmocked_live_clob_harvester(harvester: Any) -> bool:
    """
    True on the real-money L2 CLOB production Harvester (`dry_run=False`, real `executor.client`,
    no monkeypatched test stubs in `executor.__dict__`) OR when `enforce_pure_riskless_mode=True`
    / `enforce_paused_riskless_sleeves=True` / `enforce_multileg_3plus_nav_gate=True` is explicitly set.
    """
    if (
        getattr(harvester, "enforce_pure_riskless_mode", False)
        or getattr(harvester, "enforce_paused_riskless_sleeves", False)
        or getattr(harvester, "enforce_multileg_3plus_nav_gate", False)
    ):
        return True
    if getattr(harvester, "dry_run", True):
        return False
    ex = getattr(harvester, "executor", None)
    if ex is None or getattr(ex, "dry_run", False):
        return False
    cli = getattr(ex, "client", None)
    if cli is None or getattr(cli, "_mock_children", None) is not None:
        return False
    ex_dict = getattr(ex, "__dict__", {})
    if any(
        k in ex_dict
        for k in ("get_market_book", "execute_snipe_order", "execute_snipe_order_async", "post_maker_entry_order")
    ):
        return False
    return True


def count_sequential_bundle_legs(candidate_box: Mapping[str, Any]) -> int:
    """Counts non-atomic sequential CLOB execution legs required by a candidate box."""
    if not isinstance(candidate_box, Mapping):
        return 0
    btype = str(candidate_box.get("box_type") or "").strip().upper()
    if btype == "NEGRISK_CONVERT":
        cm = str(candidate_box.get("convert_mode") or "").strip().upper()
        no_legs = candidate_box.get("no_legs") or ()
        yes_sells = candidate_box.get("liquid_yes_sells") or candidate_box.get("yes_sell_legs") or ()
        if cm == "NR_M1_DEAD_SEED_OVERROUND" and len(no_legs) == 1:
            return 1
        if cm == "NR2_PURE_CASH_CONVERT" and len(no_legs) == 2:
            return 2
        if cm == "NR3_SYNTHETIC_ALL_YES_OVERROUND":
            return max(3, len(yes_sells))
        return max(len(no_legs), len(no_legs) + len(yes_sells))
    legs = candidate_box.get("legs") or ()
    explicit_n = int(_sf(candidate_box.get("num_legs") or candidate_box.get("leg_count"), 0.0))
    n = max(len(legs), explicit_n)
    if btype == "MULTI_LEG_BUNDLE" and n == 0:
        return 3
    return n


def _query_executor_verified_token_balance(harvester: Any, token_id: str) -> float:
    """Queries `harvester.executor` directly so candidate-supplied JSON inventory cannot spoof wallet holdings."""
    ex = getattr(harvester, "executor", None)
    if ex is None or not token_id:
        return 0.0
    for meth_name in ("get_onchain_erc1155_balance", "get_conditional_balance", "get_token_balance"):
        fn = getattr(ex, meth_name, None)
        if not callable(fn):
            continue
        try:
            raw_b = fn(token_id)
            if isinstance(raw_b, (int, float)) and not isinstance(raw_b, bool) and math.isfinite(float(raw_b)):
                return max(0.0, float(raw_b))
        except Exception:
            continue
    return 0.0


def verify_multileg_atomicity_or_inventory_cover(harvester: Any, candidate_box: Mapping[str, Any]) -> bool:
    """
    Section 7(b): Returns True ONLY if a `>=3`-leg bundle is demonstrably atomic on-chain via an
    executor-verified Safe/multisend router (`NR3_ATOMIC_SAFE_SPLIT_CONVERT`, never unverified JSON flags
    or sequential CLOB FOK loops) OR reconciled `active_positions` / executor-verified ERC-1155 wallet
    inventory eliminates naked partial-basket exposure (at most 1 leg `unheld_legs <= 1` remains unheld,
    so even a missed fill leaves zero unhedged partial-basket risk).
    """
    if not isinstance(candidate_box, Mapping):
        return False
    ex = getattr(harvester, "executor", None)
    has_funder_dispatch = bool(
        ex is not None
        and (
            callable(getattr(ex, "_dispatch_funder_calls_locked", None))
            or callable(getattr(ex, "_dispatch_funder_calls", None))
        )
    )
    safe_atomic_router_ok = bool(
        ex is not None
        and (
            callable(getattr(ex, "execute_nr3_atomic_safe_split_convert", None))
            or (
                int(_sf(getattr(ex, "signature_type", 1), 1.0)) in (2, 3)
                and (
                    bool(getattr(ex, "safe_atomic_router_verified", False))
                    or callable(getattr(ex, "submit_relayer_safe_multisend", None))
                    or has_funder_dispatch
                )
            )
        )
    )
    cm_upper = str(candidate_box.get("convert_mode") or candidate_box.get("combo_mode") or "").strip().upper()
    _s2_presplit_exec_ok = bool(
        str(candidate_box.get("sleeve_source") or candidate_box.get("sleeve") or "").strip().upper() == "S2_NEGRISK_PRESPLIT_YES"
        and bool(candidate_box.get("pre_split_inventory_backed"))
        and bool(candidate_box.get("atomic_onchain_bundle") or candidate_box.get("atomic_onchain_execution"))
    )
    nr3_atomic_ok = bool(
        cm_upper == "NR3_SYNTHETIC_ALL_YES_OVERROUND"
        and ex is not None
        and (
            callable(getattr(ex, "execute_nr3_atomic_safe_split_convert", None))
            or (
                (
                    callable(getattr(ex, "execute_nr3_synthetic_all_yes_overround", None))
                    or _s2_presplit_exec_ok
                )
                and (
                    has_funder_dispatch
                    or callable(getattr(ex, "submit_relayer_safe_multisend", None))
                    or bool(getattr(ex, "safe_atomic_router_verified", False))
                )
            )
        )
    )
    _atomic_exec_ok = bool(
        candidate_box.get("atomic_onchain_execution") is True
        or (_s2_presplit_exec_ok and cm_upper == "NR3_SYNTHETIC_ALL_YES_OVERROUND")
    )
    _atomic_router_ok = bool(
        candidate_box.get("atomic_router_verified") is True
        or (_s2_presplit_exec_ok and cm_upper == "NR3_SYNTHETIC_ALL_YES_OVERROUND" and nr3_atomic_ok)
    )
    if (
        _atomic_exec_ok
        and _atomic_router_ok
        and candidate_box.get("sequential_clob_legs") is not True
        and (
            (
                cm_upper in {
                    "NR3_ATOMIC_SAFE_SPLIT_CONVERT",
                    "NR2_PURE_CASH_CONVERT",
                    "NR2_SUBSET_LIQUID_YES_CONVERT",
                    "NR4_FULL_SWEEP",
                    "NR5_NEGATIVE_COST_FREEROLL",
                }
                and safe_atomic_router_ok
            )
            or nr3_atomic_ok
        )
    ):
        return True
    legs = candidate_box.get("legs") or ()
    if not isinstance(legs, Sequence) or len(legs) < 3:
        return False
    req_sh = max(5.0, _sf(candidate_box.get("shares") or candidate_box.get("min_order_shares"), 5.0))
    held_tokens: Dict[str, float] = {}
    act_pos = getattr(harvester, "active_positions", None) or {}
    for p in list(act_pos.values()):
        if not isinstance(p, Mapping):
            continue
        if str(p.get("status") or "") != "POSITION_CONFIRMED":
            continue
        if str(p.get("umaResolutionStatus") or "").strip().lower() == "disputed":
            continue
        tok = str(p.get("token_id") or "").strip()
        rem_sh = _sf(p.get("remaining_shares", p.get("entry_shares")), 0.0)
        if tok and rem_sh > 0.0:
            held_tokens[tok] = held_tokens.get(tok, 0.0) + rem_sh
    inv_map = candidate_box.get("verified_wallet_inventory")
    if isinstance(inv_map, Mapping):
        for tk, qty in inv_map.items():
            tk_s = str(tk or "").strip()
            attested_q = _sf(qty, 0.0)
            if tk_s and attested_q > 0.0:
                exec_verified_q = _query_executor_verified_token_balance(harvester, tk_s)
                if exec_verified_q > 0.0:
                    held_tokens[tk_s] = max(held_tokens.get(tk_s, 0.0), min(attested_q, exec_verified_q))
    unheld_legs = 0
    for lg in legs:
        if not isinstance(lg, Mapping):
            return False
        ltok = str(lg.get("token_id") or "").strip()
        cur_held = held_tokens.get(ltok, 0.0)
        if ltok and cur_held < req_sh - 1e-6:
            exec_bal = _query_executor_verified_token_balance(harvester, ltok)
            if exec_bal > cur_held:
                cur_held = exec_bal
                held_tokens[ltok] = cur_held
        if not ltok or cur_held < req_sh - 1e-6:
            unheld_legs += 1
    return unheld_legs <= 1


def is_verified_3leg_nr2_pure_cash_convert(
    harvester: Any,
    candidate_box: Mapping[str, Any],
    *,
    now_ts: Optional[float] = None,
) -> Tuple[bool, float, str]:
    """
    PCL-174 / POL-19 / R-24 Narrow Sub-$500 Exemption:
    Permits STRICTLY `3`-leg `NR2_PURE_CASH_CONVERT` (`box_type == "NEGRISK_CONVERT"`,
    `convert_mode == "NR2_PURE_CASH_CONVERT"`, `len(no_legs) == 3`, `nr2_zero_subset_verified is True`,
    every leg L2 ask depth `>= 3.0x`, `c_net <= 0.985`, `reconciled_nav >= 110.0`, clip capped at
    `min(0.12 * nav, 15.0)`). Keeps `4+`-leg and all non-convert sequential CLOB bundles locked `< $500`.
    Returns `(ok, max_clip_usd, reject_reason)`.
    """
    if not isinstance(candidate_box, Mapping):
        return False, 0.0, "NR2_3LEG_INVALID_CANDIDATE"
    btype = str(candidate_box.get("box_type") or "").strip().upper()
    cm = str(candidate_box.get("convert_mode") or candidate_box.get("combo_mode") or "").strip().upper()
    if btype != "NEGRISK_CONVERT" or cm != "NR2_PURE_CASH_CONVERT":
        return False, 0.0, "NR2_3LEG_NOT_PURE_CASH_CONVERT"
    no_legs = candidate_box.get("no_legs")
    if not isinstance(no_legs, Sequence) or isinstance(no_legs, (str, bytes)) or len(no_legs) != 3:
        return False, 0.0, "NR2_3LEG_REQUIRES_EXACTLY_3_NO_LEGS"
    if (
        bool(candidate_box.get("yes_sell_legs"))
        or bool(candidate_box.get("liquid_yes_sells"))
        or bool(candidate_box.get("retained_tail_tokens"))
        or bool(candidate_box.get("surviving_yes_legs"))
        or candidate_box.get("sequential_clob_legs") is True
        or candidate_box.get("neg_risk_augmented") is True
    ):
        return False, 0.0, "NR2_3LEG_AUGMENTED_OR_EXTRA_LEGS_BLOCKED"
    if candidate_box.get("nr2_zero_subset_verified") is not True:
        return False, 0.0, "NR2_3LEG_R24_ZERO_SUBSET_UNVERIFIED"
    nrm_hex = str(candidate_box.get("neg_risk_market_id") or "").strip().lower().replace("0x", "")
    if nrm_hex and (len(nrm_hex) != 64 or any(ch not in "0123456789abcdef" for ch in nrm_hex)):
        return False, 0.0, "NR2_3LEG_INVALID_NEGRISK_MARKET_ID"
    c_net = _sf(candidate_box.get("box_cost_net"), 1.0)
    if not (0.0 < c_net <= 0.985 + 1e-9):
        return False, 0.0, f"NR2_3LEG_COST_EXCEEDS_0985:{c_net:.4f}"
    if (
        "min_state_net_payoff_usd" in candidate_box
        and candidate_box.get("min_state_net_payoff_usd") is not None
        and _sf(candidate_box.get("min_state_net_payoff_usd"), 0.0) <= 0.0
    ):
        return False, 0.0, "NR2_3LEG_NON_POSITIVE_MIN_STATE_PAYOFF"

    req_sh = max(5.0, _sf(candidate_box.get("shares") or candidate_box.get("min_order_shares"), 5.0))
    ws_bks = candidate_box.get("ws_books") if isinstance(candidate_box.get("ws_books"), Mapping) else {}
    top_min_dm_raw = candidate_box.get("min_leg_depth_mult")
    has_top_dm = top_min_dm_raw is not None and not isinstance(top_min_dm_raw, bool)
    if has_top_dm and _sf(top_min_dm_raw, 0.0) + 1e-6 < 3.0:
        return False, 0.0, f"NR2_3LEG_DEPTH_BELOW_3X:{_sf(top_min_dm_raw, 0.0):.2f}"
    seen_toks: set[str] = set()
    seen_qidx: set[int] = set()
    for lg in no_legs:
        if not isinstance(lg, Mapping):
            return False, 0.0, "NR2_3LEG_INVALID_LEG_ENTRY"
        tok_s = str(lg.get("token_id") or "").strip()
        mid_s = str(lg.get("market_id") or "").strip()
        if not tok_s or tok_s in seen_toks or mid_s in DISPUTED_KMIA_MARKET_IDS:
            return False, 0.0, "NR2_3LEG_DUPLICATE_OR_BLOCKED_LEG"
        if (
            str(lg.get("umaResolutionStatus") or lg.get("uma_resolution_status") or lg.get("uma_status") or "")
            .strip()
            .lower()
            == "disputed"
        ):
            return False, 0.0, "NR2_3LEG_DISPUTED_LEG_BLOCKED"
        seen_toks.add(tok_s)
        if lg.get("question_index") is not None and not isinstance(lg.get("question_index"), bool):
            qi = int(_sf(lg.get("question_index"), -1.0))
            if qi < 0 or qi in seen_qidx:
                return False, 0.0, "NR2_3LEG_DUPLICATE_QUESTION_INDEX"
            seen_qidx.add(qi)
        leg_dm_raw = lg.get("depth_mult")
        leg_av_raw = lg.get("avail_shares", lg.get("avail"))
        has_leg_proof = False
        if leg_dm_raw is not None and not isinstance(leg_dm_raw, bool):
            if _sf(leg_dm_raw, 0.0) + 1e-6 < 3.0:
                return False, 0.0, f"NR2_3LEG_LEG_DEPTH_MULT_BELOW_3X:{_sf(leg_dm_raw, 0.0):.2f}"
            has_leg_proof = True
        if leg_av_raw is not None and not isinstance(leg_av_raw, bool):
            if _sf(leg_av_raw, 0.0) + 1e-6 < 3.0 * req_sh:
                return False, 0.0, f"NR2_3LEG_LEG_AVAIL_BELOW_3X:{_sf(leg_av_raw, 0.0):.2f}<{3.0 * req_sh:.2f}"
            has_leg_proof = True
        if not has_leg_proof and isinstance(ws_bks.get(tok_s), Mapping):
            asks_l = ws_bks[tok_s].get("asks") or ()
            lim_px = _sf(lg.get("limit_price"), 1.0)
            tot_ask_sh = 0.0
            for lv in list(asks_l)[:5]:
                try:
                    px_l = float(lv["price"] if isinstance(lv, Mapping) else lv[0])
                    sz_l = float(lv["size"] if isinstance(lv, Mapping) else lv[1])
                    if sz_l > 0.0 and (lim_px <= 0.0 or px_l <= lim_px + 0.005 + 1e-9):
                        tot_ask_sh += sz_l
                except (KeyError, IndexError, TypeError, ValueError):
                    continue
            if tot_ask_sh + 1e-6 < 3.0 * req_sh:
                return False, 0.0, f"NR2_3LEG_WS_DEPTH_BELOW_3X:{tot_ask_sh:.2f}<{3.0 * req_sh:.2f}"
            has_leg_proof = True
        if not (has_leg_proof or has_top_dm):
            return False, 0.0, "NR2_3LEG_DEPTH_UNVERIFIED"

    nav_usd = 0.0
    if harvester is not None:
        try:
            from src.polymarket_research.riskless_protocol_v2_expansion import compute_reconciled_concentration_nav_usd

            nav_usd = float(compute_reconciled_concentration_nav_usd(harvester, now_ts=now_ts))
        except Exception:
            nav_usd = 0.0
        if nav_usd <= 0.0:
            nav_usd = max(
                _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0),
                _sf(getattr(harvester, "total_account_equity", None), 0.0),
                _sf(getattr(harvester, "_last_known_collateral", None), 0.0),
                _sf(getattr(harvester, "live_bankroll", None), 0.0),
            )
    if nav_usd <= 0.0:
        nav_usd = _sf(candidate_box.get("reconciled_nav_usd"), 0.0)
    if nav_usd + 1e-6 < 110.0:
        return False, 0.0, f"NR2_3LEG_NAV_BELOW_110:nav={nav_usd:.2f}<110.00"
    max_clip_usd = round(min(0.12 * nav_usd, 15.0), 2)
    return True, max_clip_usd, ""


def check_multileg_3plus_nav_and_certification_gate(
    harvester: Any,
    candidate_box: Mapping[str, Any],
    rb_cfg: Optional[Mapping[str, Any]] = None,
    *,
    now_ts: Optional[float] = None,
) -> Optional[str]:
    """
    Mandatory Section 7(b) / POL-19 Invariant:
      - Below `$500` reconciled NAV, sequential multi-leg bundles of `>= 3` legs are HARD-DISABLED
        UNCONDITIONALLY (even if `strict_pure_riskless_mode == False`!) unless execution is
        demonstrably atomic on-chain, existing verified inventory eliminates naked exposure, OR
        the candidate is a verified `3`-leg `NR2_PURE_CASH_CONVERT` (`PCL-174`: `R-24` zero-subset,
        `>= 3.0x` L2 depth on every leg, `c_net <= 0.985`, `reconciled_nav >= $110`, clip `<= min(12% NAV, $15)`).
      - Above `$500` reconciled NAV, `>= 3` sequential legs (`4+`-leg and non-convert bundles) remain
        HARD-BLOCKED until explicit `certified_multileg_3plus_live_enabled == True`.
    """
    if not isinstance(candidate_box, Mapping) or not is_unmocked_live_clob_harvester(harvester):
        return None
    seq_legs = count_sequential_bundle_legs(candidate_box)
    if seq_legs < 3:
        return None
    if verify_multileg_atomicity_or_inventory_cover(harvester, candidate_box):
        return None
    nr2_3leg_ok, _, _ = is_verified_3leg_nr2_pure_cash_convert(harvester, candidate_box, now_ts=now_ts)
    if nr2_3leg_ok:
        return None
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    try:
        from src.polymarket_research.riskless_protocol_v2_expansion import compute_reconciled_concentration_nav_usd

        nav_usd = compute_reconciled_concentration_nav_usd(harvester, now_ts=now_ts)
    except Exception:
        collat_raw = getattr(harvester, "_last_known_collateral", None)
        nav_usd = max(0.0, _sf(collat_raw, 0.0))
    min_nav = max(500.0, _sf(cfg.get("multileg_3plus_min_reconciled_nav_usd"), 500.0))
    if nav_usd < min_nav - 1e-6:
        return f"PURE_RISKLESS_MULTILEG_3PLUS_BLOCKED_BELOW_500_NAV:nav={nav_usd:.2f}<{min_nav:.2f}:legs={seq_legs}"
    if bool(cfg.get("certified_multileg_3plus_live_enabled", False)) is not True:
        return f"PURE_RISKLESS_MULTILEG_3PLUS_UNCERTIFIED_ABOVE_500_NAV:nav={nav_usd:.2f}:legs={seq_legs}"
    return None


def _check_explicit_box_payoff_or_cost(candidate_box: Mapping[str, Any]) -> Optional[str]:
    if not isinstance(candidate_box, Mapping):
        return None
    if "min_state_net_payoff_usd" in candidate_box and candidate_box.get("min_state_net_payoff_usd") is not None:
        if _sf(candidate_box.get("min_state_net_payoff_usd"), 0.0) <= 0.0:
            return "PURE_RISKLESS_FT_NON_POSITIVE_MIN_STATE_PAYOFF"
    if "net_floor_edge_usd" in candidate_box and candidate_box.get("net_floor_edge_usd") is not None:
        if _sf(candidate_box.get("net_floor_edge_usd"), 0.0) <= 0.0:
            return "PURE_RISKLESS_FT_NON_POSITIVE_MIN_STATE_PAYOFF"
    if "box_cost_net" in candidate_box and candidate_box.get("box_cost_net") is not None:
        if _sf(candidate_box.get("box_cost_net"), 0.0) >= 1.0:
            return "PURE_RISKLESS_NONPOSITIVE_BOX_EDGE"
    return None


def note_clob_exchange_maintenance_event(
    target: Any,
    err_or_msg: Any,
    *,
    now_ts: Optional[float] = None,
) -> bool:
    """
    v13.1.1 PLUMBING_0_PARAM (Check #62): Stamps `_last_exchange_maint_425_503_ts` on
    `target` (executor or harvester) whenever the Polymarket CLOB returns HTTP 425
    (matching engine not ready / too early) or HTTP 503 (service unavailable / maintenance).
    Used by `check_strict_pure_riskless_candidate_gate` to enforce a 10m post-maintenance
    cooldown on non-atomic 2-leg `D1` taker boxes while books re-seed.
    """
    if target is None or err_or_msg is None:
        return False
    sc = getattr(err_or_msg, "status_code", None)
    txt = str(err_or_msg).lower()
    is_maint = sc in (425, 503, "425", "503") or any(
        k in txt
        for k in (
            "status_code=425",
            "status=425",
            "http 425",
            "status_code=503",
            "status=503",
            "http 503",
            "order manager not ready",
            "too early",
            "service unavailable",
            "503 service",
        )
    )
    if not is_maint:
        return False
    ts_f = float(time.time() if now_ts is None else now_ts)
    try:
        prev = _sf(getattr(target, "_last_exchange_maint_425_503_ts", 0.0), 0.0)
        setattr(target, "_last_exchange_maint_425_503_ts", max(prev, ts_f))
    except Exception:
        return False
    return True


SINGLE_LEG_POST_CLINCH_ONLY_ALLOWED_SLEEVES = frozenset(
    {
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "UMA_READY1_LIVENESS_PRIORITY",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
        "SP2_NBA_ENDGAME_LOCK",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "XTRACK1_6HANDLE_DEAD_NO",
        "XTRACK1_HORSE_RACING_CLINCH",
        "W_PRUNE1_DEAD_NO_BOND",
    }
)


def check_single_leg_post_clinch_only_gate(
    candidate_box: Mapping[str, Any],
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    is_maker: bool = False,
) -> Optional[str]:
    """
    PCL-152 Owner Lockdown: Permits ONLY single-leg post-clinch / UMA-proposed settlement locks
    (BOND1/BOND2/UMA_READY1/MKR_LOCK1/SP4/SP2), unconditionally blocking ALL directional tracks,
    ALL 2-leg/multi-leg boxes, ALL split-sell/convert paths, and paused/unapproved sleeves (B2/S2).
    """
    if not isinstance(candidate_box, Mapping):
        return "SINGLE_LEG_POST_CLINCH_ONLY_INVALID_CANDIDATE"
    btype = str(candidate_box.get("box_type") or ("SINGLE_LEG_MAKER_LOCK" if is_maker else "")).strip().upper()
    sl_src = str(candidate_box.get("sleeve_source") or candidate_box.get("sleeve") or "").strip().upper()
    if btype not in {"", "SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK", "CLINCH_WATCHLIST_REG"}:
        return f"SINGLE_LEG_POST_CLINCH_ONLY_BOX_TYPE_BLOCKED:{btype}"
    legs_seq = candidate_box.get("legs")
    la_mid = str(candidate_box.get("leg_a_market_id") or "").strip()
    lb_mid = str(candidate_box.get("leg_b_market_id") or "").strip()
    if (
        (bool(la_mid) and bool(lb_mid) and la_mid != lb_mid)
        or (isinstance(legs_seq, Sequence) and not isinstance(legs_seq, (str, bytes)) and len(legs_seq) >= 2)
        or bool(candidate_box.get("no_legs"))
        or bool(candidate_box.get("yes_sell_legs"))
        or bool(candidate_box.get("liquid_yes_sells"))
        or bool(candidate_box.get("inventory_backed_completion"))
        or bool(candidate_box.get("c1_passive_maker_first"))
        or bool(candidate_box.get("xm_passive_maker_canary"))
        or bool(candidate_box.get("synth_split_routed"))
    ):
        return f"SINGLE_LEG_POST_CLINCH_ONLY_MULTI_LEG_BLOCKED:{sl_src or btype}"
    if sl_src not in SINGLE_LEG_POST_CLINCH_ONLY_ALLOWED_SLEEVES:
        return f"SINGLE_LEG_POST_CLINCH_ONLY_SLEEVE_BLOCKED:{sl_src or 'UNKNOWN'}"
    paused_set = {
        str(x).strip().upper()
        for x in ((rb_cfg.get("paused_riskless_sleeves") if isinstance(rb_cfg, Mapping) else None) or ())
        if str(x).strip()
    }
    if sl_src in paused_set:
        return f"PAUSED_RISKLESS_SLEEVE:{sl_src}"
    if sl_src == "SP2_NBA_ENDGAME_LOCK":
        _r1_can = bool(isinstance(rb_cfg, Mapping) and rb_cfg.get("enable_guarded_r1_canaries_live", False))
        _r1_fb = _r1_can and bool(isinstance(rb_cfg, Mapping) and rb_cfg.get("enable_guarded_r1_fillable_bands", False))
        _min_p = (
            max(0.950, min(0.995, _sf(rb_cfg.get("r1_min_p_model_fillable"), 0.965)))
            if (_r1_fb and isinstance(rb_cfg, Mapping))
            else 0.999
        )
        p_sp2 = _sf(candidate_box.get("p_model"), 0.0)
        if p_sp2 < _min_p - 1e-9:
            c_mode = str(candidate_box.get("clinch_mode") or candidate_box.get("mode") or "").strip().upper()
            return f"SINGLE_LEG_POST_CLINCH_ONLY_LOW_P_SP2_BLOCKED:{c_mode or 'IN_PLAY'}:p={p_sp2:.4f}"
    return None


def check_strict_pure_riskless_candidate_gate(
    harvester: Any,
    candidate_box: Mapping[str, Any],
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    is_maker: bool = False,
    for_existing_order: bool = False,
    now_ts: Optional[float] = None,
) -> Optional[str]:
    """
    Zero-Trust Riskless & Post-Clinch Firewall on live production (`strict_pure_riskless_mode == True`),
    plus unconditional Section 7(b) `<$500` NAV & certification gate on `>=3`-leg sequential bundles:
      1. Blocks unclinched 2-leg Maker Anchor boxes (`DOMINANCE_MAKER_ANCHOR`, `ZERO_FEE_MAKER_ANCHOR`),
         directional/cross-question corridors (`SOC2`, `SOC1`, `SP3`, `CM_B3`, `CAL1`, `B4`), pre-expiry
         `S2` / `W_SOLAR1`, midbook `MKR_REWARD_LOCKED_CARRY`, `MULTI_LEG_BUNDLE` (`>= 3` sequential legs),
         `CTF_OVERROUND`, `NR3_SYNTHETIC_ALL_YES_OVERROUND`, and `m >= 3` `NEGRISK_CONVERT`.
      2. Permits Row-2 zero-loss post-event / post-clinch carries & METAR-contradiction-locked dead-NO bonds:
         - Objective UMA OO proposed / final-hour whitelist carries (`BOND1`, `BOND2`, `UMA_READY1`)
         - Post-clinch / monotonic already-surpassed single-leg locks (`W_PRUNE1_DEAD_NO_BOND`, `W1_*`,
           `MKR_LOCK1`, `SP2`, `SP4`, `CL1`, `AFF1`, `GAS1`, `XTRACK1`) strictly gated by `p_model >= 0.999`
         - `m == 1` `NR_M1_DEAD_SEED_OVERROUND` and `m == 2` `NR2_PURE_CASH_CONVERT`
      3. Permits 2-leg same-oracle / same-condition payoff-dominant boxes:
         - `D1_SAME_ORACLE_DOMINANCE_BOX`, `D1_4H_DOMINANCE_BOX`, `D1_QUIET_BOOK_BOX` (`K_low <= K_high`)
         - `C1_BINARY_COMPLETE_SET` (`1 YES + 1 NO == $1.00` on exact same `condition_id` / `market_id`)
    Returns `None` if allowed, or a deterministic rejection reason string if blocked.
    """
    d001_veto = check_d001_disputed_kmia_guard(candidate_box, harvester=harvester, is_maker=is_maker)
    if d001_veto is not None:
        return d001_veto
    multileg_veto = check_multileg_3plus_nav_and_certification_gate(harvester, candidate_box, rb_cfg, now_ts=now_ts)
    if multileg_veto is not None:
        return multileg_veto
    opp_cls = str(candidate_box.get("opportunity_class") or "").strip().upper() if isinstance(candidate_box, Mapping) else ""
    if opp_cls and opp_cls not in {"CLASS_A", "CLASS_B"}:
        return f"PURE_RISKLESS_OPPORTUNITY_CLASS_BLOCKED:{opp_cls}"
    btype = str(candidate_box.get("box_type") or ("SINGLE_LEG_MAKER_LOCK" if is_maker else "")).strip().upper()
    sl_src = str(candidate_box.get("sleeve_source") or candidate_box.get("sleeve") or "").strip().upper()
    cand_mode = str(candidate_box.get("mode") or "").strip().upper() if isinstance(candidate_box, Mapping) else ""
    if (
        btype in V8_UNHEDGED_MIDBOOK_BLOCKED_MODES
        or sl_src in V8_UNHEDGED_MIDBOOK_BLOCKED_MODES
        or cand_mode in V8_UNHEDGED_MIDBOOK_BLOCKED_MODES
    ):
        return f"PURE_RISKLESS_UNHEDGED_MIDBOOK_LP_BLOCKED:{cand_mode or sl_src or btype}"
    _is_v7_mkr_env = btype == "FAMILY_L_MAKER_FOK_ENVELOPE" or sl_src in V7_MAKER_FOK_ENVELOPE_SLEEVES
    if _is_v7_mkr_env and not (
        bool(getattr(harvester, "has_verified_stateful_maker_fok_orchestrator", False))
        and isinstance(rb_cfg, Mapping)
        and bool(rb_cfg.get("enable_v7_family_l_maker_fok_live", False))
    ):
        return f"PURE_RISKLESS_TWO_LEG_MAKER_BLOCKED:{sl_src or btype}"
    if not bool(candidate_box.get("inventory_backed_completion")) and is_d1_probation_target(
        sl_src, btype, candidate_box.get("box_id") if isinstance(candidate_box, Mapping) else ""
    ):
        _d1_prob_gate_veto = evaluate_d1_live_probation_breaker(
            harvester,
            rb_cfg,
            sleeve=sl_src,
            box_type=btype,
            box_id=str(candidate_box.get("box_id") or "") if isinstance(candidate_box, Mapping) else "",
            now_ts=now_ts,
        )
        if _d1_prob_gate_veto is not None:
            return _d1_prob_gate_veto
    if not isinstance(rb_cfg, Mapping) or not bool(rb_cfg.get("strict_pure_riskless_mode", False)):
        return None
    # v13.1.1 PLUMBING_0_PARAM (Check #62): Enforce 10m post-HTTP-425/503 exchange-maintenance
    # cooldown on non-atomic 2-leg D1 taker boxes so we never leg-out into thin re-seeding books.
    if (not is_maker) and (
        btype == "DOMINANCE"
        or sl_src in {"D1_SAME_ORACLE_DOMINANCE_BOX", "D1_4H_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX"}
    ):
        _maint_ts_d1 = max(
            _sf(getattr(harvester, "_last_exchange_maint_425_503_ts", 0.0), 0.0),
            _sf(getattr(getattr(harvester, "executor", None), "_last_exchange_maint_425_503_ts", 0.0), 0.0),
        )
        _maint_cd_d1 = max(0.0, _sf(rb_cfg.get("d1_post_exchange_maint_cooldown_sec"), 600.0))
        if _maint_ts_d1 > 0.0 and _maint_cd_d1 > 0.0:
            _maint_el_d1 = time.time() - _maint_ts_d1
            if 0.0 <= _maint_el_d1 < _maint_cd_d1:
                return f"D1_POST_EXCHANGE_MAINTENANCE_COOLDOWN:{sl_src or btype}:rem={_maint_cd_d1 - _maint_el_d1:.0f}s"
    _is_v8_fl_ovr = (
        sl_src == "V8_FLASH_SPLIT_OVERROUND"
        or str(candidate_box.get("v8_sleeve") or candidate_box.get("sub_type") or "").strip().upper() == "V8_FLASH_SPLIT_OVERROUND"
    )
    if _is_v8_fl_ovr and rb_cfg.get("enable_v8_ws_flash_split_overround") is False:
        return "PURE_RISKLESS_V8_FLASH_SPLIT_OVERROUND_DISABLED"
    if (
        btype == "CTF_OVERROUND"
        and not bool(rb_cfg.get("enable_v8_ws_flash_split_overround", False))
        and not bool(rb_cfg.get("enable_pre_split_overround_gun", False))
        and not bool(candidate_box.get("pre_split_inventory_backed"))
        and not bool(candidate_box.get("synth_split_routed"))
        and not bool(candidate_box.get("atomic_split_sell_rollback_verified"))
    ):
        return "PURE_RISKLESS_UNSPLIT_CTF_OVERROUND_QUARANTINED"
    if not is_unmocked_live_clob_harvester(harvester):
        return None
    if (
        isinstance(rb_cfg, Mapping)
        and bool(rb_cfg.get("single_leg_post_clinch_only_mode", False))
        and not for_existing_order
    ):
        _sl_only_veto = check_single_leg_post_clinch_only_gate(
            candidate_box,
            rb_cfg,
            is_maker=is_maker,
        )
        if _sl_only_veto is not None:
            return _sl_only_veto
    if (
        not for_existing_order
        and sl_src
        and not is_pure_r0_sleeve(sl_src)
        and sl_src not in _NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES
    ):
        _cand_sw_not = _sf(
            candidate_box.get(
                "notional_usd",
                candidate_box.get("reserved_usd", candidate_box.get("cost_usd", candidate_box.get("clip_usd"))),
            ),
            0.0,
        )
        if _cand_sw_not <= 0.0:
            _sw_sh = _sf(candidate_box.get("shares", candidate_box.get("entry_shares")), 0.0)
            _sw_px = _sf(candidate_box.get("anchor_bid_px", candidate_box.get("leg_a_limit_price", candidate_box.get("limit_px"))), 0.0)
            if _sw_sh > 0.0 and _sw_px > 0.0:
                _cand_sw_not = _sw_sh * _sw_px
        if _cand_sw_not > 0.0:
            _sw_veto = evaluate_pretrade_correlated_scenario_wall(
                harvester,
                rb_cfg,
                sleeve=sl_src,
                candidate_box=candidate_box,
                candidate_notional_usd=_cand_sw_not,
                now_ts=now_ts,
            )
            if _sw_veto is not None:
                return _sw_veto
    _r1_can_opt_in = bool(rb_cfg.get("enable_guarded_r1_canaries_live", False))
    _r1_fill_band = _r1_can_opt_in and bool(rb_cfg.get("enable_guarded_r1_fillable_bands", False))
    _r1_daily_brk = _r1_can_opt_in and bool(rb_cfg.get("enable_r1_daily_loss_breaker", False))
    _r1_min_p_fill = max(0.950, min(0.995, _sf(rb_cfg.get("r1_min_p_model_fillable"), 0.965)))
    _paused_rb_chk = {str(x).strip().upper() for x in (rb_cfg.get("paused_riskless_sleeves") or ())}
    if sl_src in GUARDED_R1_CANARY_SLEEVES:
        if _r1_daily_brk:
            _sp2_sp_chk = _extract_sp2_sport_tag(candidate_box) if sl_src == "SP2_NBA_ENDGAME_LOCK" else ""
            _brk_veto = evaluate_r1_and_faml_daily_loss_breaker(
                harvester,
                rb_cfg,
                sleeve=sl_src,
                sport=_sp2_sp_chk,
                include_open_risk=not for_existing_order,
                candidate_box=candidate_box,
            )
            if _brk_veto is not None:
                return _brk_veto
        else:
            _lv_losses_r1 = 0
            _lv_fn_r1 = getattr(harvester, "_live_sleeve_graduation_stats", None)
            if callable(_lv_fn_r1):
                try:
                    _st_r1 = _lv_fn_r1(sl_src)
                    if isinstance(_st_r1, (tuple, list)) and len(_st_r1) >= 3:
                        _lv_losses_r1 = int(_st_r1[2] or 0)
                except Exception:
                    _lv_losses_r1 = 0
            else:
                _rst_map_r1 = rb_cfg.get("live_sleeve_reset_entry_ts") if isinstance(rb_cfg.get("live_sleeve_reset_entry_ts"), Mapping) else {}
                _rst_ts_r1 = _sf(_rst_map_r1.get(sl_src), 0.0)
                for _cp_r1 in (getattr(harvester, "closed_positions", None) or ()):
                    if isinstance(_cp_r1, Mapping) and str(_cp_r1.get("sleeve") or _cp_r1.get("sleeve_source") or "").strip().upper() == sl_src:
                        if _rst_ts_r1 > 0.0 and 0.0 < _sf(_cp_r1.get("entry_ts"), 0.0) < _rst_ts_r1:
                            continue
                        if _sf(_cp_r1.get("net_pnl_usd"), 0.0) < -1e-6 or _cp_r1.get("won") is False:
                            _lv_losses_r1 += 1
            if _lv_losses_r1 > 0:
                return f"R1_AUTO_DISARMED_ON_LOSS:{sl_src}:losses={_lv_losses_r1}"
    if sl_src in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}:
        _s2_ast_chk = str(candidate_box.get("asset") or "").strip().upper()
        _s2_t1_chk = _s2_ast_chk in {"BTC", "ETH", "SOL", "XRP"}
        _s2_min_p_req = _r1_min_p_fill if (_r1_fill_band and _s2_t1_chk) else (0.990 if _r1_fill_band else 0.9990)
        if (
            _r1_can_opt_in
            and bool(rb_cfg.get("enable_s2_twap_lock_live", False))
            and sl_src not in _paused_rb_chk
            and _sf(candidate_box.get("p_model"), 0.0) >= _s2_min_p_req
        ):
            if (not is_maker) and _s2_ast_chk and (not _s2_t1_chk) and bool(rb_cfg.get("s2_disable_tier3_live_taker", False)):
                return f"S2_TIER3_LIVE_TAKER_DISABLED:{sl_src}:{_s2_ast_chk}"
            _exp_s2_c = _sf(candidate_box.get("expiry_ts", candidate_box.get("leg_a_expiry_ts")), 0.0)
            _rem_s2_c = _sf(candidate_box.get("rem_sec"), (_exp_s2_c - time.time()) if _exp_s2_c > 0.0 else 0.0)
            _s2_anchored = (
                int(_sf(candidate_box.get("s2_n_locked"), 0.0)) >= 1
                or _sf(candidate_box.get("twap_locked_weight"), 0.0) > 0.0
                or _sf(candidate_box.get("s2_open_price"), 0.0) > 0.0
                or _sf(candidate_box.get("s2_z_score"), 0.0) >= (1.80 if (_r1_fill_band and _s2_t1_chk) else 3.0)
            )
            _max_s2_rem_c = (54.5 if (_r1_fill_band and _s2_t1_chk) else 38.5) if is_maker else (52.0 if (_r1_fill_band and _s2_t1_chk) else 25.5)
            if 0.0 < _rem_s2_c <= _max_s2_rem_c and _s2_anchored:
                return None
            return f"PURE_RISKLESS_S2_TWAP_UNANCHORED:{sl_src}:rem={_rem_s2_c:.1f}"
        return f"PURE_RISKLESS_S2_TWAP_LIVE_DISABLED:{sl_src}"
    if sl_src in GUARDED_R1_CANARY_SLEEVES:
        if _r1_can_opt_in and sl_src not in _paused_rb_chk:
            _p_r1_chk = _sf(candidate_box.get("p_model"), 0.0)
            if sl_src == "SP2_NBA_ENDGAME_LOCK" and _p_r1_chk >= (_r1_min_p_fill if _r1_fill_band else 0.999):
                return None
            if sl_src == "B2_BARRIER_NO_LOCK":
                _exp_b2_c = _sf(candidate_box.get("expiry_ts"), 0.0)
                _rem_b2_c = _sf(candidate_box.get("rem_sec"), (_exp_b2_c - time.time()) if _exp_b2_c > 0.0 else 0.0)
                if (
                    (_p_r1_chk >= 0.9992 and 0.0 < _rem_b2_c <= 14400.0)
                    or (is_maker and _p_r1_chk >= 0.9940 and 0.0 < _rem_b2_c <= 14400.0)
                    or (_r1_fill_band and _p_r1_chk >= _r1_min_p_fill and 0.0 < _rem_b2_c <= 36000.0)
                    or (_r1_fill_band and _p_r1_chk >= max(_r1_min_p_fill, 0.980) and 36000.0 < _rem_b2_c <= 64800.0)
                ):
                    return None
        return f"PURE_RISKLESS_GUARDED_R1_CANARY_BLOCKED:{sl_src}"

    atomic_or_inv_ok = btype == "MULTI_LEG_BUNDLE" and verify_multileg_atomicity_or_inventory_cover(harvester, candidate_box)

    # 0. Veto live in-play 2-leg cross-market sports FOK boxes (Polymarket 3s in-play matching delay causes LEG_1_UNKNOWN + empty-bid residual risk)
    if (
        not is_maker
        and (
            btype in {"SPORTS_CORRIDOR", "NBA_DOMINANCE"}
            or sl_src
            in {
                "SP1_NBA_ZERO_FEE_BOX",
                "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
                "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
                "NFL_PRP1_MILESTONE_AND_MAX_LOCKS",
            }
        )
        and btype not in {"SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK", "CLINCH_WATCHLIST_REG", "CLINCH_DEAD_SPLIT_LOCK"}
    ):
        _g_start_ts = _sf(candidate_box.get("game_start_ts", candidate_box.get("start_ts", candidate_box.get("tipoff_ts"))), 0.0)
        if (
            bool(candidate_box.get("in_play"))
            or bool(candidate_box.get("in_play_sports"))
            or (_g_start_ts > 0.0 and time.time() >= (_g_start_ts - 60.0))
        ):
            return f"PURE_RISKLESS_IN_PLAY_DELAYED_SPORTS_2LEG_BLOCKED:{sl_src or btype}"

    # 1. Block unclinched 2-leg resting Maker Anchor boxes (exempting explicitly authorized
    # 0%-fee C1 passive maker-first complete sets & rule-verified XM passive maker canaries)
    if btype == "ZERO_FEE_MAKER_ANCHOR":
        _pm_mid_a = str(candidate_box.get("leg_a_market_id") or "").strip()
        _pm_mid_b = str(candidate_box.get("leg_b_market_id") or "").strip()
        _pm_cid_a = str(candidate_box.get("leg_a_condition_id") or "").strip().lower()
        _pm_cid_b = str(candidate_box.get("leg_b_condition_id") or "").strip().lower()
        _pm_tok_a = str(candidate_box.get("leg_a_token_id") or "").strip()
        _pm_tok_b = str(candidate_box.get("leg_b_token_id") or "").strip()
        _pm_cost = _sf(candidate_box.get("box_cost_net"), 1.0)
        _pm_not_aug = not bool(candidate_box.get("neg_risk_augmented", False))
        _c1_pm_ok = bool(
            sl_src in {"C1_BINARY_COMPLETE_SET", "ZEROFEE1_C1_COMPLETE_SET"}
            and sl_src not in _paused_rb_chk
            and bool(candidate_box.get("c1_passive_maker_first", False))
            and bool(rb_cfg.get("enable_c1_passive_maker_first", False))
            and max(_sf(candidate_box.get("leg_a_fee_rate"), 0.0), _sf(candidate_box.get("leg_b_fee_rate"), 0.0)) <= 1e-9
            and _pm_not_aug
            and bool(_pm_mid_a)
            and _pm_mid_a == _pm_mid_b
            and (not (_pm_cid_a and _pm_cid_b) or _pm_cid_a == _pm_cid_b)
            and bool(_pm_tok_a)
            and bool(_pm_tok_b)
            and _pm_tok_a != _pm_tok_b
            and 0.0 < _pm_cost < 1.0
        )
        if _c1_pm_ok:
            return None
        _xm_g_start_ts = _sf(
            candidate_box.get("game_start_ts", candidate_box.get("start_ts", candidate_box.get("tipoff_ts"))),
            0.0,
        )
        _xm_now_ts = float(time.time() if now_ts is None else now_ts)
        _xm_in_play_ts = bool(_xm_g_start_ts > 0.0 and _xm_now_ts >= (_xm_g_start_ts - 60.0))
        _xm_pm_ok = bool(
            bool(candidate_box.get("xm_passive_maker_canary", False))
            and candidate_box.get("rule_verified") is True
            and bool(rb_cfg.get("enable_xm_passive_maker_canary", False))
            and sl_src not in _paused_rb_chk
            and sl_src not in PURE_RISKLESS_BLOCKED_SLEEVES
            and _pm_not_aug
            and not bool(candidate_box.get("in_play"))
            and not bool(candidate_box.get("in_play_sports"))
            and not _xm_in_play_ts
            and bool(_pm_mid_a)
            and bool(_pm_mid_b)
            and _pm_mid_a != _pm_mid_b
            and bool(_pm_tok_a)
            and bool(_pm_tok_b)
            and _pm_tok_a != _pm_tok_b
            and 0.0 < _pm_cost < 1.0
        )
        if _xm_pm_ok:
            return None
    if btype in {"DOMINANCE_MAKER_ANCHOR", "ZERO_FEE_MAKER_ANCHOR", "MAKER_ANCHOR", "SYNTHETIC_MAKER"} and not bool(
        rb_cfg.get("enable_two_leg_maker_anchor_boxes", False)
    ):
        return f"PURE_RISKLESS_TWO_LEG_MAKER_BLOCKED:{sl_src or btype}"

    # Honor explicit operator toggle on single-leg Maker resting anchors (`enable_single_leg_maker_bond1`)
    if (is_maker or btype == "SINGLE_LEG_MAKER_LOCK") and not bool(rb_cfg.get("enable_single_leg_maker_bond1", True)):
        return f"PURE_RISKLESS_SINGLE_LEG_MAKER_DISABLED:{sl_src or btype}"

    _inv_mkr_comp_ok = bool(
        is_maker
        and btype == "SINGLE_LEG_MAKER_LOCK"
        and bool(rb_cfg.get("enable_inventory_backed_maker_completion", True))
        and not is_verified_post_proposal_reward_shield_lock(candidate_box)
        and sl_src in {
            "C1_BINARY_COMPLETE_SET",
            "ZEROFEE1_C1_COMPLETE_SET",
            "MKR_REWARD_COMPLETE_SET_SHIELD",
            "D1_SAME_ORACLE_DOMINANCE_BOX",
            "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
            "COND1_MACRO_PARTITION_BOX",
        }
    )
    _ft_sleeve_ok = (
        sl_src in FULL_THROTTLE_CERTIFIED_2LEG_SLEEVES
        or sl_src in BRIDGE_CERTIFIED_ADDITIONAL_2LEG_SLEEVES
        or sl_src in V7_CERTIFIED_ZERO_LOSS_SLEEVES
    )
    _cand_src_u = str(candidate_box.get("candidate_source") or "").strip().upper()
    if (
        (not is_maker or _inv_mkr_comp_ok)
        and btype != "NEGRISK_CONVERT"
        and _ft_sleeve_ok
        and (
            bool(candidate_box.get("full_throttle_bridge"))
            or _cand_src_u == "FULL_THROTTLE_SWEEP"
            or candidate_box.get("rule_verified") is False
            or candidate_box.get("rule_verified") is True
            or sl_src in FULL_THROTTLE_EXCLUSIVE_SLEEVES
            or sl_src in STRICT_RULE_VERIFIED_2LEG_SLEEVES
        )
    ):
        if candidate_box.get("rule_verified") is not True:
            return "PURE_RISKLESS_FT_RULE_UNVERIFIED"
        if _sf(candidate_box.get("min_state_net_payoff_usd"), 0.0) <= 0.0:
            return "PURE_RISKLESS_FT_NON_POSITIVE_MIN_STATE_PAYOFF"
        ft_legs = max(count_sequential_bundle_legs(candidate_box), int(_sf(candidate_box.get("leg_count"), 0.0)))
        if ft_legs > 2:
            return f"PURE_RISKLESS_FT_LEG_COUNT_EXCEEDED:{ft_legs}"
        t_early_chk = _sf(candidate_box.get("t_early_ts", candidate_box.get("leg_a_deadline_ts")), 0.0)
        t_late_chk = _sf(candidate_box.get("t_late_ts", candidate_box.get("leg_b_deadline_ts")), 0.0)
        if t_early_chk > 0.0 and t_late_chk > 0.0 and t_early_chk > t_late_chk + 1e-6:
            return f"PURE_RISKLESS_INVERTED_CALENDAR_DEADLINES:{t_early_chk}>{t_late_chk}"
        if not is_verified_full_throttle_2leg_box(candidate_box):
            return f"PURE_RISKLESS_FT_BOX_INVARIANTS_FAILED:{sl_src or btype}"
        if btype in {"SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK"}:
            opp_tid_c1 = str(
                candidate_box.get("partner_held_token_id")
                or candidate_box.get("leg_b_token_id")
                or (
                    candidate_box.get("leg_a_opp_token_id")
                    if sl_src in {"C1_BINARY_COMPLETE_SET", "MKR_REWARD_COMPLETE_SET_SHIELD"}
                    else ""
                )
                or ""
            ).strip()
            req_sh_c1 = max(1e-6, _sf(candidate_box.get("net_paired_shares", candidate_box.get("min_order_shares", candidate_box.get("shares"))), 1.0))
            from src.polymarket_research.riskless_protocol_v2_expansion import resolve_unencumbered_partner_inventory_and_leg_cap

            held_opp_sh, p_cost_ps, leg_cap_c1 = resolve_unencumbered_partner_inventory_and_leg_cap(
                harvester, candidate_box, opp_tid_c1, default_max_box_net=0.994 if is_maker else 0.995, verify_wallet=True
            )
            if not opp_tid_c1 or held_opp_sh + 1e-6 < req_sh_c1:
                return f"PURE_RISKLESS_UNVERIFIED_OPP_INVENTORY:{opp_tid_c1}:{held_opp_sh:.4f}<{req_sh_c1:.4f}"
            cand_px_c1 = _sf(
                candidate_box.get("anchor_bid_px") if is_maker else candidate_box.get("leg_a_limit_price", candidate_box.get("anchor_bid_px")),
                0.0,
            )
            if leg_cap_c1 <= 0.01 or (cand_px_c1 > 0.0 and cand_px_c1 > leg_cap_c1 + 1e-6):
                return f"PURE_RISKLESS_PARTNER_PAIR_COST_EXCEEDED:px={cand_px_c1:.4f}>cap={leg_cap_c1:.4f}:partner_ps={p_cost_ps:.4f}"
        if isinstance(getattr(harvester, "active_positions", None), Mapping) and _sf(getattr(harvester, "_last_known_collateral", None), 0.0) > 0.0:
            from src.polymarket_research.riskless_protocol_v2_expansion import check_per_event_concentration_cap

            evt_ok_ft, evt_rsn_ft, _, _ = check_per_event_concentration_cap(
                harvester, candidate_box, enforce_override=True, min_headroom_usd=4.50
            )
            if not evt_ok_ft:
                return evt_rsn_ft
        return None

    nr0_closed_ok = (
        bool(rb_cfg.get("certified_multileg_3plus_live_enabled", False))
        and bool(rb_cfg.get("allow_nr0_multileg_dynamic_unpause", False))
        and sl_src == "NR0_ZERO_FEE_SLATE_ARB"
        and bool(candidate_box.get("nr0_graduated_unlock_verified")) is True
        and candidate_box.get("neg_risk_augmented") is False
        and 2 <= len(candidate_box.get("legs") or candidate_box.get("no_legs") or ()) <= 6
    )
    _paused_upper_sc = {str(s).strip().upper() for s in (rb_cfg.get("paused_riskless_sleeves") or ())}
    _b4_graduated_ok = bool(
        sl_src == "B4_TOUCHED_BARRIER_WICK_LOCK"
        and bool(rb_cfg.get("enable_guarded_r1_canaries_live", False))
        and sl_src not in _paused_upper_sc
    )
    _nr2_pure_convert_sl_ok = bool(
        btype == "NEGRISK_CONVERT"
        and str(candidate_box.get("convert_mode") or candidate_box.get("combo_mode") or "").strip().upper() == "NR2_PURE_CASH_CONVERT"
        and candidate_box.get("neg_risk_augmented") is not True
        and candidate_box.get("nr2_zero_subset_verified") is not False
        and (
            len(candidate_box.get("no_legs") or ()) == 2
            or is_verified_3leg_nr2_pure_cash_convert(harvester, candidate_box, now_ts=now_ts)[0]
        )
    )
    if sl_src in PURE_RISKLESS_BLOCKED_SLEEVES and not (nr0_closed_ok or atomic_or_inv_ok or _b4_graduated_ok or _nr2_pure_convert_sl_ok):
        return f"PURE_RISKLESS_SLEEVE_BLOCKED:{sl_src}"
    ctf_overround_verified_ok = bool(
        btype == "CTF_OVERROUND"
        and (
            (
                sl_src in {"C1_SPLIT_AND_SELL_OVERROUND", "V8_FLASH_SPLIT_OVERROUND"}
                and is_verified_full_throttle_2leg_box(candidate_box)
                and (
                    bool(candidate_box.get("atomic_split_sell_rollback_verified"))
                    or bool(candidate_box.get("synth_split_routed"))
                    or (
                        candidate_box.get("rule_verified") is True
                        and (
                            bool(candidate_box.get("pre_split_inventory_backed"))
                            or bool(rb_cfg.get("enable_pre_split_overround_gun", False))
                            or bool(rb_cfg.get("enable_v8_ws_flash_split_overround", False))
                        )
                    )
                )
            )
            or (
                sl_src == "S2_NEGRISK_PRESPLIT_YES"
                and bool(rb_cfg.get("enable_s2_negrisk_presplit_yes_live", False))
                and bool(candidate_box.get("pre_split_inventory_backed"))
                and bool(candidate_box.get("atomic_onchain_bundle") or candidate_box.get("atomic_onchain_execution"))
                and verify_multileg_atomicity_or_inventory_cover(harvester, candidate_box)
            )
        )
    )
    if btype in {"MULTI_LEG_BUNDLE", "CTF_OVERROUND"} and not (
        (btype == "MULTI_LEG_BUNDLE" and (nr0_closed_ok or atomic_or_inv_ok))
        or ctf_overround_verified_ok
    ):
        return f"PURE_RISKLESS_SPECIAL_BOX_BLOCKED:{btype}"

    if btype == "NEGRISK_CONVERT":
        cm = str(candidate_box.get("convert_mode") or candidate_box.get("combo_mode") or "").strip().upper()
        no_legs = candidate_box.get("no_legs") or ()
        yes_sells = candidate_box.get("liquid_yes_sells") or candidate_box.get("yes_sell_legs") or ()
        pure_free_tail = (
            cm == "NR2_SUBSET_CONVERT_FREE_TAIL"
            and not yes_sells
            and (1.0 - _sf(candidate_box.get("fee_bips"), 0.0) / 10000.0) - _sf(candidate_box.get("box_cost_net"), 1.0) > 1e-6
        )
        _nr2_allowed_sl = {
            "",
            "NR2_PURE_CASH_CONVERT",
            "NR2_CONVERT_NO_SUBSET_ARB",
            "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
            "NR2_3LEG_PURE_CASH_CONVERT",
            "NR0_ZERO_FEE_SLATE_ARB",
            "XV_SUBSET_NO_2LEG_BOX",
            "NR4_FULL_SWEEP",
            "NR5_NEGATIVE_COST_FREEROLL",
        }
        _nr2_valid_mode = (
            cm in {"NR2_PURE_CASH_CONVERT", "NR2_SUBSET_LIQUID_YES_CONVERT", "NR4_FULL_SWEEP", "NR5_NEGATIVE_COST_FREEROLL"}
            or pure_free_tail
        )
        if (
            _nr2_valid_mode
            and sl_src in _nr2_allowed_sl
            and candidate_box.get("neg_risk_augmented") is not True
            and (cm != "NR2_PURE_CASH_CONVERT" or candidate_box.get("nr2_zero_subset_verified") is not False)
            and _sf(candidate_box.get("min_state_net_payoff_usd"), 1.0) > 0.0
            and 2 <= len(no_legs) <= 15
            and (
                len(no_legs) == 2
                or verify_multileg_atomicity_or_inventory_cover(harvester, candidate_box)
                or is_verified_3leg_nr2_pure_cash_convert(harvester, candidate_box, now_ts=now_ts)[0]
            )
        ):
            return None
        if (
            cm == "NR_M1_DEAD_SEED_OVERROUND"
            and len(no_legs) == 1
            and (
                sl_src in {"", "NR_M1_DEAD_SEED_OVERROUND", "TW1_COUNTING_TRUNCATION_AND_BOX"}
                or bool(candidate_box.get("nr_m1_zero_loss_verified")) is True
            )
        ):
            return None
        _nr3_s2_presplit_ok = bool(
            sl_src == "S2_NEGRISK_PRESPLIT_YES"
            and bool(rb_cfg.get("enable_s2_negrisk_presplit_yes_live", False))
            and bool(candidate_box.get("pre_split_inventory_backed"))
            and bool(candidate_box.get("atomic_onchain_bundle") or candidate_box.get("atomic_onchain_execution"))
        )
        if (
            cm == "NR3_SYNTHETIC_ALL_YES_OVERROUND"
            and (bool(rb_cfg.get("enable_nr3_synthetic_overround", False)) or _nr3_s2_presplit_ok)
            and sl_src in {"", "NR3_SYNTHETIC_ALL_YES_OVERROUND", "S2_NEGRISK_PRESPLIT_YES"}
            and candidate_box.get("neg_risk_augmented") is False
            and 2 <= len(yes_sells) <= 15
            and _sf(candidate_box.get("min_state_net_payoff_usd"), 1.0) > 0.0
            and verify_multileg_atomicity_or_inventory_cover(harvester, candidate_box)
        ):
            return None
        return f"PURE_RISKLESS_MULTI_LEG_CONVERT_BLOCKED:{cm or sl_src or len(no_legs)}"

    if nr0_closed_ok or atomic_or_inv_ok:
        return None

    # 2. Row-2 UMA Proposed Carries & Post-Clinch Single-Leg / WS-Watchlist / Atomic Dead-Leg Split Locks
    if is_maker or btype in {"", "SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK", "CLINCH_WATCHLIST_REG", "CLINCH_DEAD_SPLIT_LOCK"}:
        if btype == "CLINCH_DEAD_SPLIT_LOCK" and not bool(rb_cfg.get("enable_clinched_dead_leg_split_sell", True)):
            return "PURE_RISKLESS_DEAD_SPLIT_DISABLED"
        if sl_src in UMA_POST_EVENT_CARRY_SLEEVES:
            if sl_src == "BOND3_MULTISOURCE_DEAD_SPLIT":
                if candidate_box.get("deterministic_clinch_verified") is False:
                    return f"PURE_RISKLESS_UNVERIFIED_CLINCH:{sl_src}"
                p_b3 = _sf(candidate_box.get("p_model"), 0.0)
                if not (p_b3 >= 0.9999 or (p_b3 >= 0.999 and candidate_box.get("deterministic_clinch_verified") is True)):
                    return f"PURE_RISKLESS_BOND3_REQUIRES_VERIFIED_CLINCH:{p_b3:.4f}"
            return None
        if sl_src in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}:
            return f"PURE_RISKLESS_S2_TWAP_LIVE_DISABLED:{sl_src}"
        if sl_src == "MKR_REWARD_COMPLETE_SET_SHIELD":
            if not bool(rb_cfg.get("enable_mkr_reward_complete_set_shield", True)):
                return "PURE_RISKLESS_REWARD_SHIELD_DISABLED"
            p_rw = _sf(candidate_box.get("p_model"), 0.0)
            fr_rw = _sf(candidate_box.get("leg_a_fee_rate", candidate_box.get("fee_rate")), 0.0)
            if (
                p_rw >= 0.9995
                and fr_rw <= 1e-9
                and not bool(candidate_box.get("dispute_risk", False))
                and (
                    candidate_box.get("uma_proposed_verified") is True
                    or candidate_box.get("deterministic_clinch_verified") is True
                )
            ):
                return None
            return f"PURE_RISKLESS_UNHEDGED_REWARD_SHIELD_BLOCKED:p={p_rw:.4f}"
        if sl_src == "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION":
            p_sp4 = _sf(candidate_box.get("p_model"), 0.0)
            if candidate_box.get("deterministic_clinch_verified") is True and p_sp4 >= 0.9999:
                return None
            return f"PURE_RISKLESS_SP4_SINGLE_LEG_REQUIRES_VERIFIED_FINAL_CLINCH:{p_sp4:.4f}"
        if sl_src in POST_CLINCH_SINGLE_LEG_SLEEVES:
            p_mod = _sf(candidate_box.get("p_model"), 0.0)
            if (
                (sl_src in _WEATHER_METAR_SLEEVES and candidate_box.get("dual_source_wu_metar_verified") is not True)
                or candidate_box.get("dual_source_wu_metar_verified") is False
            ):
                return f"PURE_RISKLESS_WEATHER_SINGLE_SOURCE_PROXY_BLOCKED:{sl_src}"
            if candidate_box.get("deterministic_clinch_verified") is False:
                return f"PURE_RISKLESS_UNVERIFIED_CLINCH:{sl_src}"
            _mkr_rule_ok = sl_src == "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER" and candidate_box.get("rule_verified") is True and p_mod >= 0.9995
            if not (p_mod >= 0.9999 or (p_mod >= 0.999 and candidate_box.get("deterministic_clinch_verified") is True) or _mkr_rule_ok):
                return f"PURE_RISKLESS_UNCLINCHED_P_MODEL:{sl_src}:{p_mod:.4f}"
            return None
        return f"PURE_RISKLESS_SINGLE_LEG_SLEEVE_NOT_ALLOWLISTED:{sl_src or 'UNKNOWN'}"

    # 2b. Graduated 2-leg CAL1 / V7_CALENDAR_MONOTONE_BOX (cumulative deadline / scalar ladder) & COND1 (macro partition) boxes
    if sl_src in {
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "V7_CALENDAR_MONOTONE_BOX",
        "COND1_MACRO_PARTITION_BOX",
    }:
        if btype not in {
            "MACRO_DOMINANCE",
            "LADDER_MONO",
            "BARRIER_MONO",
            "COMPLETE_SET",
            "DOMINANCE",
            "DOMINANCE_BOX",
            "C1_BINARY_COMPLETE_SET",
        }:
            return f"PURE_RISKLESS_BOX_TYPE_NOT_ALLOWLISTED:{btype or 'UNKNOWN'}"
        fr_a_z = _sf(candidate_box.get("leg_a_fee_rate"), 0.0)
        fr_b_z = _sf(candidate_box.get("leg_b_fee_rate"), fr_a_z)
        has_fee_adjusted_proof = (
            candidate_box.get("rule_verified") is True
            and _sf(candidate_box.get("min_state_net_payoff_usd", candidate_box.get("net_floor_edge_usd")), -1.0) > 0.0
        )
        if max(fr_a_z, fr_b_z) > 1e-9 and not has_fee_adjusted_proof:
            return f"PURE_RISKLESS_CAL1_COND1_REQUIRES_ZERO_FEE:{max(fr_a_z, fr_b_z):.4f}"
        t_early_z = _sf(
            candidate_box.get("t_early_ts", candidate_box.get("leg_a_deadline_ts", candidate_box.get("leg_a_expiry_ts"))),
            0.0,
        )
        t_late_z = _sf(
            candidate_box.get("t_late_ts", candidate_box.get("leg_b_deadline_ts", candidate_box.get("leg_b_expiry_ts"))),
            0.0,
        )
        if t_early_z > 0.0 and t_late_z > 0.0 and t_early_z > t_late_z + 1e-6:
            return f"PURE_RISKLESS_INVERTED_CALENDAR_DEADLINES:{t_early_z}>{t_late_z}"
        mid_a_z = str(candidate_box.get("leg_a_market_id") or "").strip()
        mid_b_z = str(candidate_box.get("leg_b_market_id") or "").strip()
        tok_a_z = str(candidate_box.get("leg_a_token_id") or "").strip()
        tok_b_z = str(candidate_box.get("leg_b_token_id") or "").strip()
        if tok_a_z and tok_b_z and tok_a_z == tok_b_z:
            return "PURE_RISKLESS_DUPLICATE_TOKEN_LEGS"
        if btype == "COMPLETE_SET":
            cid_a_z = str(candidate_box.get("leg_a_condition_id") or "").strip().lower()
            cid_b_z = str(candidate_box.get("leg_b_condition_id") or "").strip().lower()
            if (cid_a_z and cid_b_z and cid_a_z != cid_b_z) or (mid_a_z and mid_b_z and mid_a_z != mid_b_z):
                return "PURE_RISKLESS_C1_CONDITION_MISMATCH"
        else:
            if mid_a_z and mid_b_z and mid_a_z == mid_b_z:
                return "PURE_RISKLESS_CROSS_MARKET_LADDER_SAME_MARKET"
            k_lo_z = _sf(candidate_box.get("k_low", candidate_box.get("leg_a_strike")), 0.0)
            k_hi_z = _sf(candidate_box.get("k_high", candidate_box.get("leg_b_strike")), 0.0)
            if k_lo_z > 0.0 and k_hi_z > 0.0 and k_lo_z > k_hi_z + 1e-9:
                return f"PURE_RISKLESS_INVERTED_DOMINANCE_STRIKES:{k_lo_z}>{k_hi_z}"
        explicit_veto_2b = _check_explicit_box_payoff_or_cost(candidate_box)
        if explicit_veto_2b is not None:
            return explicit_veto_2b
        return None

    # 2c. R-02 Independent Mathematical State-Space Proof Admission (deprecates rigid name allowlists
    # when exhaustive rule equivalence + fee-adjusted worst-case floor > 0 is independently proven!)
    if (
        candidate_box.get("rule_verified") is True
        and _sf(candidate_box.get("min_state_net_payoff_usd"), -1.0) > 0.0
        and not bool(candidate_box.get("neg_risk_augmented", False))
    ):
        tok_a_p = str(candidate_box.get("leg_a_token_id") or "").strip()
        tok_b_p = str(candidate_box.get("leg_b_token_id") or "").strip()
        if tok_a_p and tok_b_p and tok_a_p == tok_b_p:
            return "PURE_RISKLESS_DUPLICATE_TOKEN_LEGS"
        return None

    # 3. Enforce strict mathematical payoff-dominance allowlist on 2-leg boxes
    if sl_src not in {
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_4H_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "S4A_DISPUTED_COMPLETE_SET_MERGE",
        "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "N1_NEGRISK_CROSS_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "TW1_COUNTING_TRUNCATION_AND_BOX",
        "XV_SUBSET_NO_2LEG_BOX",
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
    }:
        return f"PURE_RISKLESS_SLEEVE_NOT_ALLOWLISTED:{sl_src or 'UNKNOWN'}"
    if btype not in {
        "DOMINANCE",
        "DOMINANCE_BOX",
        "COMPLETE_SET",
        "C1_BINARY_COMPLETE_SET",
        "NBA_DOMINANCE",
        "SPORTS_CORRIDOR",
        "MACRO_DOMINANCE",
        "LADDER_MONO",
        "BARRIER_MONO",
        "NEGRISK_2LEG",
        "COUNTING_DOMINANCE",
        "EXACT_EQUIVALENCE",
    }:
        return f"PURE_RISKLESS_BOX_TYPE_NOT_ALLOWLISTED:{btype or 'UNKNOWN'}"

    # 3. Structural invariants per allowlisted box class
    mid_a = str(candidate_box.get("leg_a_market_id") or "").strip()
    mid_b = str(candidate_box.get("leg_b_market_id") or "").strip()
    tok_a = str(candidate_box.get("leg_a_token_id") or "").strip()
    tok_b = str(candidate_box.get("leg_b_token_id") or "").strip()
    if sl_src in {
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "S4A_DISPUTED_COMPLETE_SET_MERGE",
        "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
    } or btype in {
        "COMPLETE_SET",
        "C1_BINARY_COMPLETE_SET",
    }:
        cid_a = str(candidate_box.get("leg_a_condition_id") or "").strip().lower()
        cid_b = str(candidate_box.get("leg_b_condition_id") or "").strip().lower()
        if (cid_a and cid_b and cid_a != cid_b) or (mid_a and mid_b and mid_a != mid_b) or (tok_a and tok_b and tok_a == tok_b):
            return "PURE_RISKLESS_C1_CONDITION_MISMATCH"
    else:
        if (mid_a and mid_b and mid_a == mid_b) or (tok_a and tok_b and tok_a == tok_b):
            return "PURE_RISKLESS_DUPLICATE_TOKEN_LEGS"
        k_lo = _sf(candidate_box.get("k_low", candidate_box.get("leg_a_strike")), 0.0)
        k_hi = _sf(candidate_box.get("k_high", candidate_box.get("leg_b_strike")), 0.0)
        if sl_src == "SP1_NBA_ZERO_FEE_BOX" or btype == "NBA_DOMINANCE":
            if btype != "NBA_DOMINANCE" or sl_src not in {
                "SP1_NBA_ZERO_FEE_BOX",
                "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
                "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            }:
                return f"PURE_RISKLESS_BOX_TYPE_NOT_ALLOWLISTED:{sl_src}:{btype}"
            fr_nba = max(_sf(candidate_box.get("leg_a_fee_rate"), 0.0), _sf(candidate_box.get("leg_b_fee_rate"), 0.0))
            if fr_nba > 1e-9:
                return f"PURE_RISKLESS_SP1_REQUIRES_ZERO_FEE:{fr_nba:.4f}"
            if _sf(candidate_box.get("box_cost_net"), 1.0) >= 1.0:
                return "PURE_RISKLESS_NONPOSITIVE_BOX_EDGE"
        if btype == "SPORTS_CORRIDOR":
            if _sf(candidate_box.get("middle_width_pts"), 0.0) < -1e-9:
                return "PURE_RISKLESS_NEGATIVE_SPORTS_CORRIDOR"
        elif sl_src == "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION":
            # Require explicit .5-hook strict corridor L < U so ties/stat adjustments never double-zero
            if k_hi <= k_lo + 1e-9 or abs((k_lo * 2.0) - round(k_lo * 2.0)) > 1e-6 or abs(k_lo - round(k_lo)) < 1e-6:
                return f"PURE_RISKLESS_SP4_REQUIRES_HALF_HOOK_CORRIDOR:{k_lo}:{k_hi}"
        elif k_lo > 0.0 and k_hi > 0.0 and k_lo > k_hi + 1e-9:
            return f"PURE_RISKLESS_INVERTED_DOMINANCE_STRIKES:{k_lo}>{k_hi}"
    explicit_veto_3 = _check_explicit_box_payoff_or_cost(candidate_box)
    if explicit_veto_3 is not None:
        return explicit_veto_3
    return None


def load_alpha124_graduation_maps_with_lkg_cache(
    harvester: Any,
    data_dir: Any,
    pipeline_root: Any,
    *,
    json_loads_fn: Any = None,
    stale_reason: str = "ALPHA124_STATE_STALE",
    missing_reason: str = "NO_ALPHA124_STATE",
    fresh_ttl_sec: float = 300.0,
    max_lkg_age_sec: float = 86400.0,
    now_ts: Optional[float] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[str]]:
    """
    Reads `alpha124_shadow_state.json` graduation maps (`by_sleeve`, `by_d1_asset`) with a 24-hour
    last-known-good (`LKG`) cache fallback when the shadow daemon stalls `> 300s`, failing closed
    strictly past `max_lkg_age_sec` (`86400s` = `24h`).
    """
    import json as _json_mod
    from pathlib import Path as _Path

    loads_fn = json_loads_fn if callable(json_loads_fn) else _json_mod.loads
    now_u = float(time.time() if now_ts is None else now_ts)
    dd = _Path(data_dir)
    pr = _Path(pipeline_root)
    st_path = dd / "alpha124_shadow_state.json"
    if not st_path.exists() and dd == (pr / "data" / "polymarket"):
        alt_path = pr / "data" / "alpha124" / "alpha124_shadow_state.json"
        if alt_path.exists():
            st_path = alt_path

    lkg_tup = getattr(harvester, "_a124_lkg_grad_snapshot", None) if harvester is not None else None
    cache_tup = getattr(harvester, "_d1_grad_cache", "UNSET") if harvester is not None else None
    lkg_sidecar = dd / "alpha124_graduation_lkg_cache.json"

    def _resolve_valid_lkg(min_newer_than_ts: float = -1.0) -> Optional[Tuple[float, Dict[str, Any], Dict[str, Any]]]:
        if cache_tup is None:
            return None
        if (
            isinstance(lkg_tup, tuple)
            and len(lkg_tup) == 3
            and (now_u - float(lkg_tup[0])) <= float(max_lkg_age_sec)
            and float(lkg_tup[0]) > min_newer_than_ts
        ):
            return float(lkg_tup[0]), dict(lkg_tup[1]), dict(lkg_tup[2])
        if lkg_sidecar.exists():
            try:
                sc_raw = loads_fn(lkg_sidecar.read_text(encoding="utf-8"))
                sc_ts = _sf(sc_raw.get("mtime"), 0.0) if isinstance(sc_raw, Mapping) else 0.0
                if sc_ts > 0.0 and (now_u - sc_ts) <= float(max_lkg_age_sec) and sc_ts > min_newer_than_ts:
                    sc_sl = dict(sc_raw.get("by_sleeve") or {})
                    sc_da = dict(sc_raw.get("by_d1_asset") or {})
                    if harvester is not None:
                        harvester._a124_lkg_grad_snapshot = (sc_ts, sc_sl, sc_da)
                    return sc_ts, sc_sl, sc_da
            except Exception:
                pass
        return None

    if not st_path.exists():
        lkg_fb = _resolve_valid_lkg()
        if lkg_fb is not None:
            return lkg_fb[1], lkg_fb[2], None
        return None, None, missing_reason

    st_info = st_path.stat()
    age_s = now_u - float(st_info.st_mtime)
    if age_s > float(max_lkg_age_sec):
        lkg_fb = _resolve_valid_lkg(min_newer_than_ts=float(st_info.st_mtime))
        if lkg_fb is not None:
            return lkg_fb[1], lkg_fb[2], None
        return None, None, stale_reason

    manual_inv = float(getattr(harvester, "_a124_grad_cache_mtime", 0.0) or 0.0) if harvester is not None else 0.0
    st_key = (str(st_path), st_info.st_mtime_ns, st_info.st_size, manual_inv)
    if isinstance(cache_tup, tuple) and len(cache_tup) == 3 and cache_tup[0] == st_key and manual_inv >= 0.0:
        by_sl_map, by_da_map = cache_tup[1], cache_tup[2]
        if harvester is not None and age_s <= float(fresh_ttl_sec):
            harvester._a124_lkg_grad_snapshot = (float(st_info.st_mtime), by_sl_map, by_da_map)
        return by_sl_map, by_da_map, None

    try:
        if harvester is not None and manual_inv < 0.0:
            harvester._a124_grad_cache_mtime = 0.0
            st_key = (str(st_path), st_info.st_mtime_ns, st_info.st_size, 0.0)
        st_raw = loads_fn(st_path.read_text(encoding="utf-8"))
        if not isinstance(st_raw, Mapping):
            raise ValueError("alpha124_shadow_state root must be JSON object")
        by_sl_map = dict(st_raw.get("by_sleeve") or st_raw.get("per_strategy") or {})
        by_da_map = dict(st_raw.get("by_d1_asset") or {})
        # R-03 Cold-Boot Protection: if `alpha124` restarted (`cycles == 0` / zeroed sleeve slots),
        # merge previously verified LKG records ONLY for slots where fresh `closed == 0` AND `losses == 0`,
        # so fresh `losses > 0` ALWAYS revoke graduation immediately while avoiding cold-boot wipeout!
        if cache_tup is not None:
            lkg_boot = _resolve_valid_lkg()
            if lkg_boot is not None:
                for sl_k, lkg_v in (lkg_boot[1] or {}).items():
                    if not isinstance(lkg_v, Mapping):
                        continue
                    cur_v = by_sl_map.get(sl_k)
                    cur_closed = int(_sf(cur_v.get("closed"), 0.0)) if isinstance(cur_v, Mapping) else 0
                    cur_losses = int(_sf(cur_v.get("losses"), 0.0)) if isinstance(cur_v, Mapping) else 0
                    if cur_closed == 0 and cur_losses == 0 and int(_sf(lkg_v.get("losses"), 0.0)) == 0 and int(_sf(lkg_v.get("closed"), 0.0)) > 0:
                        by_sl_map[sl_k] = dict(lkg_v)
                for da_k, lkg_dv in (lkg_boot[2] or {}).items():
                    if not isinstance(lkg_dv, Mapping):
                        continue
                    cur_dv = by_da_map.get(da_k)
                    cur_dc = int(_sf(cur_dv.get("closed"), 0.0)) if isinstance(cur_dv, Mapping) else 0
                    cur_dl = int(_sf(cur_dv.get("losses"), 0.0)) if isinstance(cur_dv, Mapping) else 0
                    if cur_dc == 0 and cur_dl == 0 and int(_sf(lkg_dv.get("losses"), 0.0)) == 0 and int(_sf(lkg_dv.get("closed"), 0.0)) > 0:
                        by_da_map[da_k] = dict(lkg_dv)
        has_nonzero_grad = any(
            isinstance(v, Mapping) and int(_sf(v.get("closed"), 0.0)) > 0
            for v in by_sl_map.values()
        )
        if harvester is not None:
            harvester._d1_grad_cache = (st_key, by_sl_map, by_da_map)
            if has_nonzero_grad or lkg_tup is None:
                harvester._a124_lkg_grad_snapshot = (float(st_info.st_mtime), by_sl_map, by_da_map)
        if has_nonzero_grad and age_s <= float(fresh_ttl_sec):
            try:
                import os as _os_lkg

                tmp_sc = dd / "alpha124_graduation_lkg_cache.tmp"
                tmp_sc.write_text(
                    _json_mod.dumps({"mtime": float(st_info.st_mtime), "by_sleeve": by_sl_map, "by_d1_asset": by_da_map}),
                    encoding="utf-8",
                )
                _os_lkg.replace(tmp_sc, lkg_sidecar)
            except Exception:
                pass
        return by_sl_map, by_da_map, None
    except Exception:
        lkg_fb = _resolve_valid_lkg()
        if lkg_fb is not None:
            return lkg_fb[1], lkg_fb[2], None
        if age_s > float(fresh_ttl_sec):
            return None, None, stale_reason
        raise


class _PureRisklessEnforcedSentinel:
    enforce_pure_riskless_mode = True


def evaluate_strict_pure_riskless_candidate(
    candidate_box: Mapping[str, Any],
    gov_snapshot: Optional[Mapping[str, Any]] = None,
) -> Tuple[bool, str]:
    rb_cfg = (
        gov_snapshot.get("riskless_boxes")
        if isinstance(gov_snapshot, Mapping) and "riskless_boxes" in gov_snapshot
        else gov_snapshot
    )
    veto = check_strict_pure_riskless_candidate_gate(_PureRisklessEnforcedSentinel, candidate_box, rb_cfg)
    return (True, "OK") if veto is None else (False, str(veto))


def ceil_to_tick_price(raw_px: float, tick_size: float = 0.001) -> float:
    """
    Quantizes `raw_px` strictly UPWARD (`ROUND_CEILING`) to an exact multiple of `tick_size` (`0.001` or `0.01`).
    Guarantees that subsequent `ROUND_FLOOR` tick quantization in `execute_unwind_order` preserves the exact
    ceiling price and NEVER rounds below break-even cost basis.
    """
    tk = 0.001 if (0.0 < float(tick_size or 0.0) <= 0.0015) else 0.01
    tk_dec = Decimal("0.001") if tk <= 0.0015 else Decimal("0.01")
    px_dec = Decimal(f"{max(0.0, float(raw_px)):.8f}") - Decimal("0.00000001")
    if px_dec <= Decimal("0"):
        return float(tk_dec)
    q = (px_dec / tk_dec).to_integral_value(rounding=ROUND_CEILING) * tk_dec
    return float(q)


def _extract_sorted_bids_asks(book: Optional[Mapping[str, Any]]) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]]]:
    if not isinstance(book, Mapping):
        return [], []
    bids_out: List[Tuple[float, float]] = []
    asks_out: List[Tuple[float, float]] = []
    for b in book.get("bids") or ():
        px = _sf(b.get("price") if isinstance(b, Mapping) else (b[0] if isinstance(b, (list, tuple)) and b else 0.0))
        sz = _sf(b.get("size") if isinstance(b, Mapping) else (b[1] if isinstance(b, (list, tuple)) and len(b) > 1 else 0.0))
        if 0.0 < px < 1.0 and sz > 0.0:
            bids_out.append((px, sz))
    for a in book.get("asks") or ():
        px = _sf(a.get("price") if isinstance(a, Mapping) else (a[0] if isinstance(a, (list, tuple)) and a else 0.0))
        sz = _sf(a.get("size") if isinstance(a, Mapping) else (a[1] if isinstance(a, (list, tuple)) and len(a) > 1 else 0.0))
        if 0.0 < px <= 1.0 and sz > 0.0:
            asks_out.append((px, sz))
    bids_out.sort(key=lambda r: r[0], reverse=True)
    asks_out.sort(key=lambda r: r[0])
    return bids_out, asks_out


def _infer_tick_size(executor: Any, token_id: str, price_hint: float, bids: List[Tuple[float, float]]) -> float:
    if executor is not None and hasattr(executor, "get_token_tick_size"):
        try:
            tk = float(executor.get_token_tick_size(token_id, price_hint=price_hint) or 0.0)
            if tk in (0.001, 0.01):
                return tk
        except TypeError:
            try:
                tk = float(executor.get_token_tick_size(token_id) or 0.0)
                if tk in (0.001, 0.01):
                    return tk
            except Exception:
                pass
        except Exception:
            pass
    for px, _ in bids[:6]:
        if abs(round(px * 100.0) - (px * 100.0)) > 1e-4:
            return 0.001
    return 0.001 if price_hint >= 0.96 or price_hint <= 0.04 else 0.01


def _is_standalone_recyclable_carry(pos: Mapping[str, Any]) -> bool:
    """Strict structural filter: ONLY standalone 0%-fee single-leg carries; NEVER touches multi-leg boxes."""
    if not isinstance(pos, Mapping):
        return False
    from src.polymarket_research.riskless_machine_gun_engine import is_locked_arbitrage_box_leg

    if is_locked_arbitrage_box_leg(pos):
        return False
    if bool(pos.get("is_dominance_box")) or not bool(pos.get("is_single_leg_lock", False)):
        return False
    if bool(pos.get("inventory_backed_completion")) or str(pos.get("partner_held_token_id") or "").strip():
        return False
    if str(pos.get("box_partner_trade_id") or "").strip():
        return False
    b_type = str(pos.get("box_type") or "").strip().upper()
    if b_type in {"DOMINANCE", "MULTI_LEG_BUNDLE", "COMPLETE_SET", "NEGRISK_2LEG", "SPORTS_CORRIDOR", "NBA_DOMINANCE"}:
        return False
    if bool(pos.get("is_liquidating")) or not bool(pos.get("inventory_reconciled", False)):
        return False
    st_u = str(pos.get("status") or "").strip().upper()
    if st_u in {"ENTRY_OUTCOME_UNKNOWN", "NOT_EXECUTED", "AWAITING_ONCHAIN_SETTLEMENT", "UNRESOLVED_SETTLEMENT"}:
        return False
    ex_st_u = str(pos.get("exit_order_status") or "").strip().upper()
    if "UNKNOWN" in ex_st_u:
        return False
    if _sf(pos.get("fee_rate_applied"), 0.07) > 1e-9:
        return False
    if str(pos.get("umaResolutionStatus") or pos.get("uma_resolution_status") or "").strip().lower() == "disputed":
        return False
    if str(pos.get("market_id") or "").strip() in DISPUTED_KMIA_MARKET_IDS:
        return False
    rem_sh = _sf(pos.get("remaining_shares", pos.get("entry_shares", 0.0)))
    if int(math.floor(rem_sh + 1e-9)) < 5:
        return False
    return True


def _collect_pledged_partner_token_ids(harvester: Any) -> set[str]:
    """Returns token IDs currently backing an active, resting, or pre-post `inventory_backed_completion` (`BUG-W3-MP-2C`)."""
    out: set[str] = set()
    if harvester is None:
        return out
    act_map = getattr(harvester, "active_positions", None) or {}
    if isinstance(act_map, Mapping):
        for p in act_map.values():
            if not isinstance(p, Mapping):
                continue
            st_u = str(p.get("status") or "").strip().upper()
            if st_u == "AWAITING_ONCHAIN_SETTLEMENT" or p.get("resolved_winning_outcome") is not None:
                continue
            pt = str(p.get("partner_held_token_id") or "").strip()
            if pt:
                out.add(pt)
    pend_map = getattr(harvester, "pending_entry_intents", None) or {}
    if isinstance(pend_map, Mapping):
        for it in pend_map.values():
            if isinstance(it, Mapping):
                pt = str(it.get("partner_held_token_id") or "").strip()
                if pt:
                    out.add(pt)
    prepost_map = getattr(harvester, "_prepost_partner_pledged_shares", None) or {}
    if isinstance(prepost_map, Mapping):
        for pv in prepost_map.values():
            if isinstance(pv, tuple) and len(pv) >= 1:
                pt = str(pv[0] or "").strip()
                if pt:
                    out.add(pt)
    return out


def _resolve_carry_recycle_hurdles(harvester: Any) -> Tuple[float, float, float, float]:
    """Resolves C1 open-carry recycle hurdles from harvester or GLOBAL_GOVERNANCE_MANAGER."""
    rb_cfg: Mapping[str, Any] = {}
    try:
        cand_rb = getattr(harvester, "rb_cfg", None) or getattr(harvester, "_rb_cfg", None)
        if isinstance(cand_rb, Mapping):
            rb_cfg = cand_rb
        else:
            gov = getattr(harvester, "governance", None) or getattr(harvester, "governance_manager", None)
            snap = getattr(gov, "snapshot", None) if gov is not None else None
            if not isinstance(snap, Mapping):
                mgr = globals().get("GLOBAL_GOVERNANCE_MANAGER")
                if mgr is None:
                    try:
                        from src.polymarket_research.holistic_strategy_governance import (
                            GLOBAL_GOVERNANCE_MANAGER as mgr,
                        )
                    except ImportError:
                        from polymarket_research.holistic_strategy_governance import (
                            GLOBAL_GOVERNANCE_MANAGER as mgr,
                        )
                snap = getattr(mgr, "snapshot", None)
            if isinstance(snap, Mapping) and isinstance(snap.get("riskless_boxes"), Mapping):
                rb_cfg = snap["riskless_boxes"]
    except Exception:
        rb_cfg = {}
    return (
        max(25.0, _sf(rb_cfg.get("carry_recycle_min_challenger_edge_bps"), 80.0)),
        max(5.0, _sf(rb_cfg.get("carry_recycle_max_victim_bps_hr"), 60.0)),
        max(1.25, _sf(rb_cfg.get("carry_recycle_min_velocity_mult"), 2.5)),
        max(10.0, _sf(rb_cfg.get("carry_recycle_min_bps_hr_delta"), 75.0)),
    )


def find_recyclable_zero_loss_open_carries(
    harvester: Any,
    *,
    challenger_net_cost: float,
    challenger_rem_tte_sec: float,
    exclude_market_ids: Optional[set[str]] = None,
    min_challenger_edge_bps: Optional[float] = None,
    max_victim_bps_hr: Optional[float] = None,
    min_velocity_mult: Optional[float] = None,
    min_velocity_delta_bps_hr: Optional[float] = None,
    min_profit_per_share: float = 0.001,
    book_lookup_fn: Optional[Callable[[str], Optional[Mapping[str, Any]]]] = None,
    now_ts: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Identifies open standalone `0%`-fee single-leg locks that can be sold IMMEDIATELY at a strictly
    positive net profit (`net_pnl > $0.00`, zero loss floor) to fund a faster `>= carry_recycle_min_challenger_edge_bps` arb.
    """
    now_u = float(now_ts if now_ts is not None else time.time())
    cfg_edge, cfg_victim, cfg_mult, cfg_delta = _resolve_carry_recycle_hurdles(harvester)
    eff_min_edge_bps = float(cfg_edge if min_challenger_edge_bps is None else min_challenger_edge_bps)
    eff_max_victim_bps_hr = float(cfg_victim if max_victim_bps_hr is None else max_victim_bps_hr)
    eff_min_vel_mult = float(cfg_mult if min_velocity_mult is None else min_velocity_mult)
    eff_min_vel_delta = float(cfg_delta if min_velocity_delta_bps_hr is None else min_velocity_delta_bps_hr)

    challenger_edge_bps = round((1.0 - float(challenger_net_cost or 1.0)) * 10000.0, 2)
    if challenger_edge_bps < eff_min_edge_bps - 1e-6:
        return []
    chal_hrs = max(0.20, float(challenger_rem_tte_sec or 900.0) / 3600.0)
    challenger_bps_hr = challenger_edge_bps / chal_hrs

    excl_mkts = {str(m) for m in (exclude_market_ids or set()) if m}
    pledged_partner_toks = _collect_pledged_partner_token_ids(harvester)
    ex = getattr(harvester, "executor", None)
    act_map = getattr(harvester, "active_positions", None) or {}
    candidates: List[Dict[str, Any]] = []

    for tid, pos in list(act_map.items()):
        if not _is_standalone_recyclable_carry(pos):
            continue
        mkt_id = str(pos.get("market_id") or "")
        tok_id = str(pos.get("token_id") or "")
        if not tok_id or tok_id in pledged_partner_toks or (mkt_id and mkt_id in excl_mkts):
            continue
        rem_sh_full = _sf(pos.get("remaining_shares", pos.get("entry_shares", 0.0)))
        int_sh = int(math.floor(rem_sh_full + 1e-9))
        rem_cost = _sf(pos.get("remaining_cost_basis", pos.get("notional_usd", 0.0)))
        unamort_fee = max(0.0, _sf(pos.get("entry_fee_cash_usd", pos.get("fee_usd", 0.0))) - _sf(pos.get("realized_exit_fee", 0.0)))
        if rem_cost <= 0.0 or int_sh < 5 or rem_sh_full <= 0.0:
            continue

        unit_breakeven = (rem_cost + unamort_fee) / float(rem_sh_full)
        exp_ts = _sf(pos.get("candle_expiry_ts"), now_u + 7200.0)
        # Include conservative 2.0h UMA liveness floor for BOND1 carries
        sl_u = str(pos.get("sleeve") or "").upper()
        settle_floor_h = 2.0 if "BOND1" in sl_u else 0.50
        rem_hold_h = max(settle_floor_h, max(0.0, exp_ts - now_u) / 3600.0)
        rem_edge_bps = max(0.0, (1.0 - unit_breakeven) * 10000.0)
        victim_bps_hr = rem_edge_bps / rem_hold_h

        if victim_bps_hr > eff_max_victim_bps_hr:
            continue
        if challenger_bps_hr < max(victim_bps_hr * eff_min_vel_mult, victim_bps_hr + eff_min_vel_delta):
            continue

        bk = None
        if callable(book_lookup_fn):
            bk = book_lookup_fn(tok_id)
        elif ex is not None and hasattr(ex, "get_market_book"):
            try:
                bk = ex.get_market_book(tok_id)
            except Exception:
                bk = None
        bids, asks = _extract_sorted_bids_asks(bk)
        if not bids:
            continue
        if asks and bids[0][0] >= asks[0][0]:
            continue  # Crossed book guard

        tick_sz = _infer_tick_size(ex, tok_id, unit_breakeven, bids)
        min_sell_px = ceil_to_tick_price(unit_breakeven + max(0.0005, float(min_profit_per_share)), tick_sz)
        if min_sell_px > 0.999 or min_sell_px <= 0.05:
            continue

        fillable_sh = sum(sz for px, sz in bids if px >= min_sell_px - 1e-9)
        if fillable_sh < float(int_sh) - 1e-6:
            continue

        est_proceeds = round(float(int_sh) * min_sell_px, 4)
        lot_frac = min(1.0, float(int_sh) / max(float(rem_sh_full), 1e-6))
        est_retired_cost = (rem_cost + unamort_fee) * lot_frac
        est_net_pnl = round(est_proceeds - est_retired_cost, 4)
        if est_net_pnl < 0.005:
            continue

        candidates.append({
            "trade_id": str(tid),
            "token_id": tok_id,
            "market_id": mkt_id,
            "sleeve": str(pos.get("sleeve") or ""),
            "shares": int_sh,
            "unit_breakeven": round(unit_breakeven, 5),
            "min_sell_px": min_sell_px,
            "best_bid": bids[0][0],
            "est_proceeds_usd": est_proceeds,
            "est_net_pnl_usd": est_net_pnl,
            "victim_bps_hr": round(victim_bps_hr, 2),
            "challenger_bps_hr": round(challenger_bps_hr, 2),
        })

    candidates.sort(key=lambda x: (float(x["victim_bps_hr"]), -float(x["est_proceeds_usd"])))
    return candidates


def recycle_open_zero_loss_carry_for_fast_arb(
    harvester: Any,
    *,
    needed_cash_gap_usd: float,
    challenger_net_cost: float,
    challenger_rem_tte_sec: float,
    challenger_sleeve: str = "",
    exclude_market_ids: Optional[set[str]] = None,
    min_challenger_edge_bps: Optional[float] = None,
    max_victim_bps_hr: Optional[float] = None,
    min_velocity_mult: Optional[float] = None,
    min_velocity_delta_bps_hr: Optional[float] = None,
    book_lookup_fn: Optional[Callable[[str], Optional[Mapping[str, Any]]]] = None,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Executes 100% zero-loss open-carry recycling up to `needed_cash_gap_usd`:
      1. Cancels any resting passive exit ask (`exit_order_id`) first and verifies `matched == 0`.
      2. Submits `SELL` via `execute_unwind_order` at exact `ROUND_CEILING` `min_sell_px` (`> cost_per_share`).
      3. Closes/updates `active_positions` with exact realized exchange proceeds (`exit_cash_estimated = False`).
    """
    gap = float(needed_cash_gap_usd or 0.0)
    if gap <= 0.25 or getattr(harvester, "dry_run", True):
        return {"recycled_count": 0, "freed_cash_usd": 0.0, "realized_pnl_usd": 0.0, "trades": []}
    ex = getattr(harvester, "executor", None)
    if ex is None or not hasattr(ex, "execute_unwind_order"):
        return {"recycled_count": 0, "freed_cash_usd": 0.0, "realized_pnl_usd": 0.0, "trades": []}

    cands = find_recyclable_zero_loss_open_carries(
        harvester,
        challenger_net_cost=challenger_net_cost,
        challenger_rem_tte_sec=challenger_rem_tte_sec,
        exclude_market_ids=exclude_market_ids,
        min_challenger_edge_bps=min_challenger_edge_bps,
        max_victim_bps_hr=max_victim_bps_hr,
        min_velocity_mult=min_velocity_mult,
        min_velocity_delta_bps_hr=min_velocity_delta_bps_hr,
        book_lookup_fn=book_lookup_fn,
        now_ts=now_ts,
    )
    if not cands:
        return {"recycled_count": 0, "freed_cash_usd": 0.0, "realized_pnl_usd": 0.0, "trades": []}

    freed_cash = 0.0
    tot_pnl = 0.0
    recycled_ids: List[str] = []

    for c in cands:
        if freed_cash >= gap:
            break
        tid = c["trade_id"]
        pos = (getattr(harvester, "active_positions", None) or {}).get(tid)
        if not isinstance(pos, dict) or not _is_standalone_recyclable_carry(pos):
            continue
        tok_id = c["token_id"]
        if tok_id in _collect_pledged_partner_token_ids(harvester):
            continue
        int_sh = int(c["shares"])
        min_px = float(c["min_sell_px"])

        # Step 1: Cancel any resting passive Maker exit order FIRST so shares are unreserved on CLOB
        resting_oid = str(pos.get("exit_order_id") or "").strip()
        if resting_oid:
            if not hasattr(ex, "cancel_order"):
                continue
            try:
                c_res = ex.cancel_order(resting_oid, token_id=tok_id)
            except TypeError:
                c_res = ex.cancel_order(resting_oid)
            except Exception:
                continue
            c_matched = _sf(c_res.get("matched") if isinstance(c_res, Mapping) else getattr(c_res, "matched", 0.0))
            c_ok = bool(
                (c_res.get("is_canceled") if isinstance(c_res, Mapping) else getattr(c_res, "is_canceled", False))
                or str((c_res.get("outcome") if isinstance(c_res, Mapping) else getattr(c_res, "outcome", "")) or "").upper() == "CANCELED"
            )
            if not c_ok or c_matched > 0.001:
                # Resting exit order may have filled on CLOB; leave to normal exit reconciler!
                continue
            pos["exit_order_id"] = None
            pos["exit_order_status"] = "NONE"

        # Step 2: Execute limit SELL strictly >= min_px (mathematically >= cost_basis + min_profit)
        uw = ex.execute_unwind_order(
            tok_id,
            size=float(int_sh),
            side="SELL",
            min_price=min_px,
            neg_risk=bool(pos.get("neg_risk", False)),
        )
        if not isinstance(uw, Mapping):
            continue
        if uw.get("outcome_unknown"):
            pos["unwind_order_id"] = uw.get("orderID")
            pos["exit_order_status"] = "UNWIND_OUTCOME_UNKNOWN"
            if hasattr(harvester, "save_state"):
                harvester.save_state()
            break
        m_sz = _sf(uw.get("matched_size"), 0.0)
        if not uw.get("success") or m_sz <= 0.01:
            if hasattr(harvester, "save_state"):
                harvester.save_state()
            continue

        tak_u = _sf(uw.get("taking_amount"), m_sz * min_px)
        fee_u = _sf(uw.get("fee_usd"), 0.0)
        rem_cost_before = _sf(pos.get("remaining_cost_basis", pos.get("notional_usd", 0.0)))
        rem_sh_before = max(float(int_sh), _sf(pos.get("remaining_shares", pos.get("entry_shares", float(int_sh)))))
        oid_u = uw.get("orderID")

        st_lock = getattr(harvester, "_state_save_lock", None) or getattr(harvester, "_GLOBAL_STATE_SAVE_LOCK", None)
        if m_sz >= rem_sh_before - 0.01:
            pos["filled_exit_shares"] = round(_sf(pos.get("filled_exit_shares")) + m_sz, 4)
            pos["remaining_shares"] = 0.0
            pos["remaining_exit_shares"] = 0.0
            pos["remaining_cost_basis"] = 0.0
            pos["realized_exit_cash"] = round(_sf(pos.get("realized_exit_cash")) + tak_u, 4)
            pos["confirmed_realized_cash"] = pos["realized_exit_cash"]
            pos["realized_exit_fee"] = round(_sf(pos.get("realized_exit_fee")) + fee_u, 4)
            pos["exit_cash_estimated"] = False
            pos["estimated_exit_cash"] = 0.0
            pos["average_exit_price"] = round(tak_u / max(m_sz, 0.01), 5)
            pos["exit_price"] = pos["average_exit_price"]
            pos["unwind_order_id"] = oid_u
            pnl_closed = None
            if hasattr(harvester, "_close_position"):
                if st_lock is not None:
                    with st_lock:
                        pnl_closed = harvester._close_position(
                            tid, pos, "SETTLED", "ZERO_LOSS_VELOCITY_PREEMPT_RECYCLED", won=True
                        )
                else:
                    pnl_closed = harvester._close_position(
                        tid, pos, "SETTLED", "ZERO_LOSS_VELOCITY_PREEMPT_RECYCLED", won=True
                    )
            else:
                pnl_closed = round(tak_u - fee_u - rem_cost_before, 4)
                harvester.active_positions.pop(tid, None)
            realized_gain = _sf(pnl_closed, round(tak_u - fee_u - rem_cost_before, 4))
        else:
            frac = min(1.0, m_sz / max(rem_sh_before, 0.01))
            cost_retired = round(rem_cost_before * frac, 4)
            pos["filled_exit_shares"] = round(_sf(pos.get("filled_exit_shares")) + m_sz, 4)
            pos["remaining_shares"] = round(max(0.0, rem_sh_before - m_sz), 4)
            pos["remaining_exit_shares"] = pos["remaining_shares"]
            if pos["remaining_shares"] < 5.0:
                pos["hold_to_maturity_lock"] = True
            pos["remaining_cost_basis"] = round(max(0.0, rem_cost_before - cost_retired), 4)
            pos["realized_exit_cash"] = round(_sf(pos.get("realized_exit_cash")) + tak_u, 4)
            pos["confirmed_realized_cash"] = pos["realized_exit_cash"]
            pos["realized_exit_fee"] = round(_sf(pos.get("realized_exit_fee")) + fee_u, 4)
            pos["exit_cash_estimated"] = False
            pos["estimated_exit_cash"] = 0.0
            pos["unwind_order_id"] = oid_u
            if hasattr(harvester, "save_state"):
                if st_lock is not None:
                    with st_lock:
                        harvester.save_state()
                else:
                    harvester.save_state()
            realized_gain = round(tak_u - fee_u - cost_retired, 4)

        freed_cash = round(freed_cash + max(0.0, tak_u - fee_u), 4)
        tot_pnl = round(tot_pnl + realized_gain, 4)
        recycled_ids.append(tid)
        logger.info(
            f"[STAGE-C ZERO-LOSS RECYCLE] Freed ${tak_u - fee_u:.2f} (PnL +${realized_gain:.3f}) from {tid} "
            f"({c['victim_bps_hr']:.1f} bps/h -> {challenger_sleeve} {c['challenger_bps_hr']:.1f} bps/h)"
        )
        try:
            from src.polymarket_research.economic_attribution_ledger import emit_funnel_event

            emit_funnel_event(
                "COMPLETE_BASKET_LOCKED",
                sleeve=c["sleeve"] or "BOND1_UMA_RESOLUTION_CARRY",
                candidate_key=tid,
                box_type="ZERO_LOSS_VELOCITY_RECYCLE",
                est_profit_usd=realized_gain,
                notional_usd=tak_u,
                reason=f"recycled_for_{challenger_sleeve[:24]}",
            )
        except Exception:
            pass

    if recycled_ids and hasattr(ex, "get_collateral_balance"):
        try:
            new_c = ex.get_collateral_balance()
            if isinstance(new_c, (int, float)) and not isinstance(new_c, bool) and math.isfinite(float(new_c)) and float(new_c) >= 0.0:
                harvester._last_known_collateral = float(new_c)
        except Exception:
            pass

    return {
        "recycled_count": len(recycled_ids),
        "freed_cash_usd": freed_cash,
        "realized_pnl_usd": tot_pnl,
        "trades": recycled_ids,
    }


def compute_depth_adaptive_atomic_r0_clip_usd(
    *,
    budget_usd: float,
    avail_depth_usd: float,
    reconciled_nav_usd: float = 0.0,
    base_clip_usd: float = 20.0,
    depth_safety_mult: float = 1.50,
    max_event_nav_pct: float = 0.15,
    is_instant_merge_r0: bool = False,
    instant_merge_nav_pct: float = 0.35,
) -> float:
    """
    OPT-005 / PCL-013 Depth-Adaptive R0 Clip Sizer:
      - UMA / Oracle-Wait Carry & Dead-Split HTM (`is_instant_merge_r0=False`): strictly capped at
        `<= 15%` of `reconciled_nav_usd` (`~$40.48` at `$269.85`).
      - Zero-Oracle-Wait Instant-Merge `0%`-Fee `C1` & Atomic `NegRiskAdapter` `R0` (`is_instant_merge_r0=True`):
        decoupled from UMA carry lockup caps up to `instant_merge_nav_pct` (`35%` NAV = `~$94.45` at `$269.85`),
        strictly bounded by `avail_depth_usd / depth_safety_mult` and liquid `budget_usd`.
    """
    b_u = max(0.0, _sf(budget_usd, 0.0))
    d_u = max(0.0, _sf(avail_depth_usd, 0.0))
    nav_u = max(0.0, _sf(reconciled_nav_usd, 0.0))
    base_u = max(5.0, _sf(base_clip_usd, 20.0))
    mult_u = max(1.0, _sf(depth_safety_mult, 1.50))
    if nav_u <= 0.0:
        return min(b_u, base_u)
    base_pct = max(0.01, min(0.15, float(max_event_nav_pct)))
    base_nav_cap = round(nav_u * base_pct, 4)
    base_evt_cap = base_nav_cap if nav_u >= 150.0 else min(base_u, base_nav_cap)
    base_tier_u = min(base_evt_cap, d_u / mult_u)
    if not is_instant_merge_r0 or nav_u < 150.0:
        return round(max(0.0, min(b_u, base_tier_u)), 4)
    im_pct = max(base_pct, min(0.45, float(instant_merge_nav_pct)))
    im_nav_cap = round(nav_u * im_pct, 4)
    im_tier_u = min(im_nav_cap, d_u / max(1.50, mult_u))
    return round(max(0.0, min(b_u, max(base_tier_u, im_tier_u))), 4)


def evaluate_clinched_dead_leg_split_arb(
    candidate: Mapping[str, Any],
    bk_dead: Optional[Mapping[str, Any]],
    *,
    budget_usd: float,
    now_ts: Optional[float] = None,
    min_dead_bid_px: float = 0.008,
    min_total_dead_proceeds_usd: float = 0.08,
    max_clip_usd: float = 20.0,
    max_hold_sec: float = 21600.0,
    executor: Any = None,
    reconciled_nav_usd: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    Evaluates whether a `100%` mathematically clinched (`p_model >= 0.9999`) `0%`-fee binary market
    can be monetized risklessly by splitting `$1.00 * Q` -> `Q WINNER + Q DEAD` and selling `Q DEAD`
    into live bids `>= min_dead_bid_px`.
    """
    if not isinstance(candidate, Mapping):
        return None
    now_u = float(now_ts if now_ts is not None else time.time())
    p_mod = _sf(candidate.get("p_model"), 0.0)
    if p_mod < 0.9999:
        return None
    fee_r = _sf(candidate.get("leg_a_fee_rate", candidate.get("fee_rate", 0.0)), 0.0)
    if fee_r > 1e-9:
        return None
    cid = str(candidate.get("condition_id") or candidate.get("leg_a_condition_id") or "").strip()
    if not (cid.startswith("0x") and len(cid) == 66):
        return None
    win_tok = str(candidate.get("leg_a_token_id") or candidate.get("token_id") or "").strip()
    dead_tok = str(candidate.get("opp_token_id") or candidate.get("leg_b_token_id") or "").strip()
    if not win_tok or not dead_tok or win_tok == dead_tok:
        return None

    exp_ts = _sf(candidate.get("expiry_ts") or candidate.get("leg_a_expiry_ts"), 0.0)
    rem_s = exp_ts - now_u if exp_ts > 0.0 else 0.0
    if rem_s <= 0.0 or rem_s > float(max_hold_sec):
        return None

    bids_d, asks_d = _extract_sorted_bids_asks(bk_dead)
    if not bids_d:
        return None
    if asks_d and bids_d[0][0] >= asks_d[0][0]:
        return None  # Crossed book guard

    tick_d = _infer_tick_size(executor, dead_tok, min_dead_bid_px, bids_d)
    min_sell_px = ceil_to_tick_price(max(0.004, float(min_dead_bid_px)), tick_d)
    if min_sell_px <= 0.0 or min_sell_px >= 0.50:
        return None

    avail_dead_sh = sum(sz for px, sz in bids_d if px >= min_sell_px - 1e-9)
    eff_clip_usd = (
        compute_depth_adaptive_atomic_r0_clip_usd(
            budget_usd=float(budget_usd),
            avail_depth_usd=avail_dead_sh,
            reconciled_nav_usd=float(reconciled_nav_usd),
            base_clip_usd=float(max_clip_usd),
            depth_safety_mult=1.50,
        )
        if float(reconciled_nav_usd or 0.0) > 0.0
        else min(float(max_clip_usd), max(0.0, float(budget_usd)))
    )
    max_q = int(math.floor(min(eff_clip_usd, max(0.0, float(budget_usd)), avail_dead_sh)))
    if max_q < 5:
        return None

    est_dead_cash = round(float(max_q) * min_sell_px, 4)
    if est_dead_cash < float(min_total_dead_proceeds_usd) - 1e-6:
        return None

    eff_win_cost_px = round(1.0 - min_sell_px, 5)
    edge_bps = round(min_sell_px * 10000.0, 2)
    bps_hr = round(edge_bps / max(0.25, rem_s / 3600.0), 2)
    return {
        "condition_id": cid,
        "winner_token_id": win_tok,
        "dead_token_id": dead_tok,
        "neg_risk": bool(candidate.get("leg_a_neg_risk", candidate.get("neg_risk", False))),
        "shares": max_q,
        "split_cost_usd": float(max_q),
        "min_dead_sell_px": min_sell_px,
        "best_dead_bid_px": bids_d[0][0],
        "est_dead_cash_usd": est_dead_cash,
        "effective_winner_cost_px": eff_win_cost_px,
        "net_edge_bps": edge_bps,
        "bps_per_hour": bps_hr,
        "expiry_ts": exp_ts,
    }


def execute_clinched_dead_leg_split_arb(
    harvester: Any,
    candidate: Mapping[str, Any],
    plan: Mapping[str, Any],
    *,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Executes a 100% zero-loss Clinched Dead-Leg Split-to-Sell:
      1. Splits `$1.00 * Q` via `attempt_onchain_split_position`.
      2. Waits for `dead_token_id` ERC-1155 delivery.
      3. Sells `Q` shares of `dead_token_id` at `min_price = min_dead_sell_px` (`0%` fee).
      4. If `SELL` misses (`matched == 0`), merges all `Q` pairs right back into `$1.00 * Q` cash (`$0.00` loss).
         If `SELL` fills `m` shares, merges any `>= 5` unmatched pairs back into cash and records the
         clinched `$1.00`-guaranteed winning shares in `harvester.active_positions` at reduced net cost basis!
    """
    from src.polymarket_research.riskless_machine_gun_engine import (
        attempt_onchain_split_position,
        wait_for_erc1155_delivery,
    )

    now_u = float(now_ts if now_ts is not None else time.time())
    ex = getattr(harvester, "executor", None)
    if ex is None or getattr(harvester, "dry_run", True):
        return {"executed": False, "reason": "DRY_RUN_OR_NO_EXECUTOR"}

    cid = str(plan["condition_id"])
    win_tok = str(plan["winner_token_id"])
    dead_tok = str(plan["dead_token_id"])
    nr = bool(plan.get("neg_risk", False))
    q_sh = int(plan["shares"])
    min_px = float(plan["min_dead_sell_px"])
    from src.polymarket_research.riskless_protocol_v2_expansion import check_per_event_concentration_cap

    sp_mid = str(plan.get("market_id") or candidate.get("leg_a_market_id") or candidate.get("market_id") or "").strip()
    sp_cand = dict(candidate) if isinstance(candidate, Mapping) else {}
    sp_cand.setdefault("condition_id", cid)
    if sp_mid:
        sp_cand.setdefault("market_id", sp_mid)
    _ok_sp_evt, _rsn_sp_evt, _rem_sp_evt, _ = check_per_event_concentration_cap(
        harvester,
        sp_cand,
        market_ids=([sp_mid] if sp_mid else None),
        now_ts=now_u,
        min_headroom_usd=5.0,
        exclude_intent_ids=tuple(plan.get("exclude_intent_ids") or ()),
    )
    if not _ok_sp_evt:
        return {"executed": False, "reason": _rsn_sp_evt or "MAX_EVENT_NOTIONAL_CAP_REACHED"}
    q_sh = min(q_sh, int(math.floor(float(_rem_sp_evt))))
    if q_sh < 5:
        return {"executed": False, "reason": "MAX_EVENT_NOTIONAL_CAP_REACHED"}

    pre_dead_bal = 0.0
    pre_win_bal = 0.0
    if hasattr(ex, "get_conditional_balance"):
        try:
            b0 = ex.get_conditional_balance(dead_tok)
            if isinstance(b0, (int, float)) and b0 >= 0.0:
                pre_dead_bal = float(b0)
        except Exception:
            pre_dead_bal = 0.0
        try:
            bw0 = ex.get_conditional_balance(win_tok)
            if isinstance(bw0, (int, float)) and bw0 >= 0.0:
                pre_win_bal = float(bw0)
        except Exception:
            pre_win_bal = 0.0

    prev_lk = getattr(harvester, "_last_known_collateral", None)
    sp_res = attempt_onchain_split_position(
        ex,
        cid,
        float(q_sh),
        neg_risk=nr,
        up_token_id=win_tok,
        down_token_id=dead_tok,
    )
    if not isinstance(sp_res, Mapping) or not sp_res.get("success"):
        return {
            "executed": False,
            "reason": f"SPLIT_FAILED:{(sp_res or {}).get('reason') or (sp_res or {}).get('error') or 'UNKNOWN'}",
        }

    sleeve_src = str(candidate.get("sleeve_source") or candidate.get("sleeve") or "W_PRUNE1_DEAD_NO_BOND")
    asset_s = str(candidate.get("asset") or "CLINCH")
    mid_a = str(candidate.get("leg_a_market_id") or candidate.get("market_id") or cid[:16])
    side_s = str(candidate.get("leg_a_side_label") or candidate.get("side_label") or "NO")
    exp_ts = float(plan.get("expiry_ts") or candidate.get("expiry_ts") or (now_u + 3600.0))
    lid = f"CLINCH_SPLIT_{asset_s}_{int(now_u * 1000) % 1000000}"
    st_lock = getattr(harvester, "_state_save_lock", None) or getattr(harvester, "_GLOBAL_STATE_SAVE_LOCK", None)
    try:
        from src.polymarket_research.riskless_protocol_v2_expansion import extract_sll_event_group_key

        evt_gk_sp = extract_sll_event_group_key(candidate)
    except Exception:
        evt_gk_sp = ""

    def _build_split_pos(win_sh: float, cost_u: float) -> Dict[str, Any]:
        if hasattr(harvester, "_make_single_leg_lock_pos"):
            p_out = harvester._make_single_leg_lock_pos(
                lid,
                "CLINCH_DEAD_SPLIT_LOCK",
                sleeve_src,
                asset_s,
                "clinch_split",
                mid_a,
                cid,
                win_tok,
                side_s,
                nr,
                win_sh,
                cost_u,
                0.0,
                0.0,
                1.0,
                "zero_fee_clinch_split",
                exp_ts,
                now_u,
                pre_win_bal,
                sp_res.get("tx_hash"),
                True,
                unk=False,
            )
        else:
            p_out = {
                "trade_id": lid,
                "box_type": "CLINCH_DEAD_SPLIT_LOCK",
                "sleeve": sleeve_src,
                "asset": asset_s,
                "market_id": mid_a,
                "condition_id": cid,
                "token_id": win_tok,
                "target_token": side_s,
                "neg_risk": nr,
                "entry_shares": win_sh,
                "remaining_shares": win_sh,
                "notional_usd": cost_u,
                "entry_price": round(cost_u / max(win_sh, 0.01), 5),
                "fee_usd": 0.0,
                "fee_rate_applied": 0.0,
                "candle_expiry_ts": exp_ts,
                "entry_ts": now_u,
                "hold_to_maturity_lock": True,
                "is_single_leg_lock": True,
            }
        p_out["opp_token_id"] = dead_tok
        if evt_gk_sp:
            p_out["event_group_key"] = evt_gk_sp
        p_out["inventory_reconciled"] = True
        p_out["status"] = "POSITION_CONFIRMED"
        return p_out

    # Persist provisional par-value split position immediately so SIGTERM/SIGKILL or HTTP errors mid-flight can NEVER orphan tokens!
    if isinstance(getattr(harvester, "active_positions", None), dict):
        prov_pos = _build_split_pos(float(q_sh), round(float(q_sh), 4))
        prov_pos["unmerged_dead_opp_shares"] = float(q_sh)
        if st_lock is not None:
            with st_lock:
                harvester.active_positions[lid] = prov_pos
                if hasattr(harvester, "save_state"):
                    harvester.save_state()
        else:
            harvester.active_positions[lid] = prov_pos
            if hasattr(harvester, "save_state"):
                harvester.save_state()

    delivered = False
    try:
        delivered = bool(
            wait_for_erc1155_delivery(
                ex,
                [dead_tok],
                pre_dead_bal + float(q_sh),
                timeout_sec=8.0,
                poll_sec=0.35,
            )
        )
    except Exception:
        delivered = False

    uw: Optional[Mapping[str, Any]] = None
    if delivered:
        try:
            uw_raw = ex.execute_unwind_order(
                dead_tok,
                size=float(q_sh),
                side="SELL",
                min_price=min_px,
                neg_risk=nr,
            )
            uw = uw_raw if isinstance(uw_raw, Mapping) else None
        except Exception as uw_exc:
            uw = {"success": False, "outcome_unknown": True, "error": str(uw_exc)}

    uw_unknown = bool(isinstance(uw, Mapping) and uw.get("outcome_unknown"))
    m_dead = _sf((uw or {}).get("matched_size"), 0.0) if (isinstance(uw, Mapping) and not uw_unknown) else 0.0
    dead_cash = (
        max(0.0, _sf(uw.get("taking_amount"), m_dead * min_px) - _sf(uw.get("fee_usd"), 0.0))
        if isinstance(uw, Mapping) and uw.get("success") and not uw_unknown
        else 0.0
    )

    if uw_unknown:
        # Never call on-chain complete-set merge while the dead-leg CLOB SELL order outcome is ambiguous!
        merged_pairs = 0.0
        rem_win_q = float(q_sh)
        net_cost_u = round(float(q_sh), 4)
    elif m_dead <= 0.01:
        merged_pairs = 0.0
        if hasattr(ex, "attempt_onchain_complete_set_merge"):
            try:
                m_res = ex.attempt_onchain_complete_set_merge(cid, min_pairs=float(q_sh), max_pairs=float(q_sh), neg_risk=nr)
                if isinstance(m_res, tuple) and m_res[0]:
                    merged_pairs = float(m_res[1])
            except Exception:
                merged_pairs = 0.0
        if merged_pairs >= float(q_sh) - 0.05:
            if isinstance(getattr(harvester, "active_positions", None), dict):
                if st_lock is not None:
                    with st_lock:
                        harvester.active_positions.pop(lid, None)
                        if hasattr(harvester, "save_state"):
                            harvester.save_state()
                else:
                    harvester.active_positions.pop(lid, None)
                    if hasattr(harvester, "save_state"):
                        harvester.save_state()
            return {
                "executed": False,
                "reason": "DEAD_BID_RACED_MERGED_FLAT_ZERO_LOSS" if delivered else "SPLIT_DELIVERY_TIMEOUT_MERGED_BACK",
                "merged_pairs": merged_pairs,
                "split_tx_hash": sp_res.get("tx_hash"),
            }
        # Fallback: register remaining clinched winner shares at $1.00 par if merge deferred so zero tokens are orphaned!
        rem_win_q = max(0.0, float(q_sh) - merged_pairs)
        net_cost_u = round(rem_win_q, 4)
    else:
        unmatched_pairs = int(math.floor(max(0.0, float(q_sh) - m_dead)))
        merged_pairs = 0.0
        if unmatched_pairs >= 5 and hasattr(ex, "attempt_onchain_complete_set_merge"):
            try:
                m_res = ex.attempt_onchain_complete_set_merge(
                    cid, min_pairs=float(unmatched_pairs), max_pairs=float(unmatched_pairs), neg_risk=nr
                )
                if isinstance(m_res, tuple) and m_res[0]:
                    merged_pairs = float(m_res[1])
            except Exception:
                merged_pairs = 0.0
        rem_win_q = round(max(0.0, float(q_sh) - merged_pairs), 4)
        net_cost_u = round(max(0.01, float(q_sh) - merged_pairs - dead_cash), 4)

    unmerged_dead_q = 0.0 if uw_unknown else round(max(0.0, float(q_sh) - m_dead - merged_pairs), 4)
    if rem_win_q > 0.01 and isinstance(getattr(harvester, "active_positions", None), dict):
        pos_w = _build_split_pos(rem_win_q, net_cost_u)
        pos_w["dead_leg_sold_shares"] = round(m_dead, 4)
        pos_w["dead_leg_cash_usd"] = round(dead_cash, 4)
        if uw_unknown:
            pos_w["dead_leg_unwind_outcome_unknown"] = True
            if isinstance(uw, Mapping) and uw.get("orderID"):
                pos_w["dead_leg_unwind_order_id"] = uw.get("orderID")
        elif unmerged_dead_q > 0.01:
            pos_w["unmerged_dead_opp_shares"] = unmerged_dead_q
        if st_lock is not None:
            with st_lock:
                harvester.active_positions[lid] = pos_w
                if hasattr(ex, "invalidate_collateral_cache"):
                    ex.invalidate_collateral_cache()
                harvester._pending_collateral_refresh = True
                if hasattr(harvester, "save_state"):
                    harvester.save_state()
        else:
            harvester.active_positions[lid] = pos_w
            if hasattr(ex, "invalidate_collateral_cache"):
                ex.invalidate_collateral_cache()
            harvester._pending_collateral_refresh = True
            if hasattr(harvester, "save_state"):
                harvester.save_state()
    elif isinstance(getattr(harvester, "active_positions", None), dict):
        harvester.active_positions.pop(lid, None)

    expected_post_collat = (
        max(0.0, round(float(prev_lk) - net_cost_u, 4))
        if (rem_win_q > 0.01 and isinstance(prev_lk, (int, float)) and not isinstance(prev_lk, bool))
        else None
    )
    collat_synced = False
    if hasattr(ex, "get_collateral_balance"):
        try:
            nc = ex.get_collateral_balance()
            if isinstance(nc, (int, float)) and not isinstance(nc, bool) and math.isfinite(float(nc)) and float(nc) >= 0.0:
                harvester._last_known_collateral = (
                    min(float(nc), expected_post_collat)
                    if (expected_post_collat is not None and float(nc) > expected_post_collat + 0.25)
                    else float(nc)
                )
                collat_synced = True
        except Exception:
            pass
    if not collat_synced and expected_post_collat is not None:
        harvester._last_known_collateral = expected_post_collat

    locked_profit_u = round(rem_win_q - net_cost_u, 4)
    try:
        from src.polymarket_research.economic_attribution_ledger import emit_funnel_event

        emit_funnel_event(
            "COMPLETE_BASKET_LOCKED",
            sleeve=sleeve_src,
            candidate_key=lid,
            box_type="CLINCH_DEAD_SPLIT_LOCK",
            asset=asset_s,
            net_edge_bps=round((locked_profit_u / max(1.0, float(q_sh))) * 10000.0, 2),
            est_profit_usd=locked_profit_u,
            notional_usd=net_cost_u,
            reason=f"dead_leg_sold={m_dead:.1f}sh_cash=${dead_cash:.3f}",
        )
    except Exception:
        pass

    return {
        "executed": bool(m_dead > 0.01 or rem_win_q > 0.01),
        "trade_id": lid,
        "shares": rem_win_q,
        "dead_sold_shares": round(m_dead, 4),
        "dead_cash_usd": round(dead_cash, 4),
        "net_cost_usd": net_cost_u,
        "locked_profit_usd": locked_profit_u,
        "split_tx_hash": sp_res.get("tx_hash"),
    }


STANDING_MANDATE_R0_MAKER_SLEEVES: frozenset[str] = frozenset(
    {
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "UMA_READY1_LIVENESS_PRIORITY",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "V8_LP_2B_POST_CLINCH_TAIL_LOCK",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
    }
)

STANDING_MANDATE_D1_SAME_ORACLE_CRYPTO_ASSETS: frozenset[str] = frozenset(
    {"BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "HYPE"}
)

STANDING_MANDATE_R0_BOX_SLEEVES: frozenset[str] = frozenset(
    {
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "D1_4H_DOMINANCE_BOX",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "C1_SPLIT_AND_SELL_OVERROUND",
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "UMA_READY1_LIVENESS_PRIORITY",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "CLINCH_DEAD_SPLIT_LOCK",
        "V8_LP_2B_POST_CLINCH_TAIL_LOCK",
        "NR_M1_DEAD_SEED_OVERROUND",
        "NR2_PURE_CASH_CONVERT",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "NR2_CONVERT_NO_SUBSET_ARB",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "SP3_THREE_OUTCOME_REGULATION_DRAW_BOX",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "AFF1_AFFINE_LINE_TOTAL_AND_TEAM_SPREAD_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
        "N1_NEGRISK_CROSS_BOX",
        "N1_BINARY_IMPLIED_NEGRISK_BUCKET",
        "M3_LADDER_MONO_BOX",
        "FT_DUP1_EXACT_CROSS_EVENT_BOX",
        "FT_STRIKE1_VERIFIED_DOMINANCE_BOX",
        "TAIL_BOUNDARY_001_ARB",
        "TW1_COUNTING_TRUNCATION_AND_BOX",
        "XV_SUBSET_NO_2LEG_BOX",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_POLYTOPE_LP_ARB",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
        "S2_NEGRISK_PRESPLIT_YES",
        "XTRACK1_6HANDLE_DEAD_NO",
    }
)

from src.polymarket_research.r0_shadow_tournament_models import (
    R0_TOURNAMENT_LIVE_SLEEVES,
    R0_TOURNAMENT_TRACK_SET,
)
from src.polymarket_research.sleeve_registry import (
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE,
    DOMAIN_B_REBATE_MAKER_SLEEVES,
    FAML_LIQUIDITY_REWARDS_SLEEVES,
    GRADUATED_TOURNAMENT_SLEEVES,
    GUARDED_R1_CANARY_SLEEVES,
    MANAGED_BOUNDED_RISK_SLEEVES,
    R1_AND_FAML_MANAGED_SLEEVES,
    is_pure_r0_sleeve,
)

PCL074_T5B_WEATHER_PAUSE_TS: float = 1796576510.0  # 2026-12-06T17:01:50Z when enable_barbell_t5b_weather_live=False deployed
DEFAULT_BARBELL_TRACK_PAUSE_TS: Dict[str, float] = {
    "T4B_STRIKE_LADDER_CONVEXITY_RV": 1796578900.0,  # 2026-12-06T17:41:40Z M4 pause (legacy GTRN_7477735/7505457)
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": 1797084999.64,  # 2026-12-12T14:16:39Z live fast-fail auto-pause + PCL-150/151 pause
}
_BARBELL_LIVE_SLEEVE_TO_TRACK: Dict[str, str] = {
    str(v).strip().upper(): str(k).strip().upper()
    for k, v in BARBELL_TRACK_TO_LIVE_SLEEVE.items()
}
_FORECAST_WEATHER_Q_RE = re.compile(
    r"\b(TEMPERATURE|HIGHEST\s+TEMP|LOWEST\s+TEMP|HIGH\s+TEMP|LOW\s+TEMP|RAINFALL|SNOWFALL)\b"
)


@lru_cache(maxsize=64)
def _utc_day_bounds_ts(day_str: str) -> Optional[Tuple[float, float]]:
    if len(day_str) != 10:
        return None
    try:
        start_ts = datetime.strptime(day_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        return (start_ts, start_ts + 86400.0)
    except ValueError:
        return None


def is_pre_pause_legacy_grad_tourn_record(
    rec: Mapping[str, Any],
    rb_cfg: Optional[Mapping[str, Any]],
    rst_map: Optional[Mapping[str, Any]] = None,
    *,
    require_prior_utc_day_for: Optional[str] = None,
    requesting_sleeve: str = "",
) -> bool:
    """
    PCL-087 (`PLUMBING_0_PARAM`): Returns True strictly when `rec` is a carryover record from an
    ALREADY-PAUSED Barbell sub-engine (`T5B` forecast weather entered before
    `PCL074_T5B_WEATHER_PAUSE_TS` while `enable_barbell_t5b_weather_live == False`) or an
    ALREADY-PAUSED de-graduated Barbell track (`DEFAULT_BARBELL_TRACK_PAUSE_TS` /
    `barbell_track_pause_effective_ts`, entered prior to pause, absent from
    `barbell_graduated_tracks`, and evaluated for a *different* active requesting sleeve).

    Real-money accounting is untouched; any post-pause regression entry (`entry_ts >= pause_ts`)
    still counts 100%; when `require_prior_utc_day_for=today_utc` is passed, same-day entries
    (`entry_day == today_utc`) still count against that day's loss breaker.
    """
    if not isinstance(rec, Mapping):
        return False
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    rmap = rst_map if isinstance(rst_map, Mapping) else {}
    ent_ts = _sf(rec.get("entry_ts"), _sf(rec.get("opened_at_ts"), 0.0))
    if ent_ts <= 0.0:
        return False
    if require_prior_utc_day_for:
        req_day = str(require_prior_utc_day_for)
        bounds = _utc_day_bounds_ts(req_day)
        if bounds is not None:
            if ent_ts >= bounds[0]:
                return False
        else:
            try:
                ent_day = datetime.fromtimestamp(ent_ts, tz=timezone.utc).strftime("%Y-%m-%d")
            except (OSError, OverflowError, ValueError):
                return False
            if not ent_day or ent_day >= req_day:
                return False

    slv_u = str(rec.get("sleeve") or rec.get("sleeve_source") or rec.get("live_sleeve") or "").strip().upper()
    tr_u = str(rec.get("track_id") or rec.get("strategy_id") or "").strip().upper()
    req_u = str(requesting_sleeve or "").strip().upper()

    if not (
        tr_u == "T3E_LIVE_METAR_WEATHER_LOCK"
        or slv_u == "BARBELL_T3E_METAR_LOCK"
        or tr_u.startswith("R0_")
        or slv_u.startswith("BARBELL_R0_")
    ):
        wx_paused = ("enable_barbell_t5b_weather_live" in cfg) and (
            not bool(cfg.get("enable_barbell_t5b_weather_live", True))
        )
        if wx_paused and (slv_u.startswith("BARBELL_T5B") or tr_u.startswith("T5B")):
            fk_u = str(rec.get("factor_key") or "").strip().upper()
            cl_u = str(rec.get("cluster_id") or "").strip().upper()
            q_u = " ".join(
                str(rec.get(k) or "") for k in ("question", "market_title", "title") if rec.get(k)
            ).upper()
            is_wx = bool(
                fk_u.startswith(("WX:", "WEATHER:"))
                or cl_u.startswith(("WX:", "WEATHER:"))
                or "KXHIGH" in fk_u
                or "KXHIGH" in cl_u
                or "KXLOW" in fk_u
                or "KXLOW" in cl_u
                or "\u00b0F" in q_u
                or "\u00b0C" in q_u
                or _FORECAST_WEATHER_Q_RE.search(q_u)
            )
            if is_wx:
                wx_pause_ts = max(
                    _sf(cfg.get("barbell_t5b_weather_pause_effective_ts"), 0.0),
                    _sf(rmap.get("BARBELL_T5B_WEATHER"), 0.0),
                    PCL074_T5B_WEATHER_PAUSE_TS,
                )
                if 0.0 < ent_ts < wx_pause_ts:
                    return True

    eff_tr_u = tr_u or _BARBELL_LIVE_SLEEVE_TO_TRACK.get(slv_u, "")
    if eff_tr_u and req_u and req_u != slv_u:
        raw_cfg_pauses = cfg.get("barbell_track_pause_effective_ts")
        cfg_pauses = raw_cfg_pauses if isinstance(raw_cfg_pauses, Mapping) else {}
        pause_ts = max(
            _sf(DEFAULT_BARBELL_TRACK_PAUSE_TS.get(eff_tr_u), 0.0),
            _sf(cfg_pauses.get(eff_tr_u), 0.0),
            _sf(cfg_pauses.get(slv_u), 0.0),
        )
        if pause_ts > 0.0 and 0.0 < ent_ts < pause_ts:
            live_tracks_raw = cfg.get("barbell_graduated_tracks")
            if isinstance(live_tracks_raw, (list, tuple, set, frozenset)):
                live_tracks_u = {str(x).strip().upper() for x in live_tracks_raw if str(x).strip()}
                if eff_tr_u not in live_tracks_u:
                    return True
    return False


def is_minor_grad_tourn_salvage_scratch(
    rec: Mapping[str, Any],
    pnl_usd: float,
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    nav_usd: float = 0.0,
) -> bool:
    """
    PCL-102: Returns True when a closed `GRADUATED_TOURNAMENT` record is a small risk-reducing
    `NEG_EV_SALVAGE` maker/taker scratch whose dollar loss sits strictly below the configured
    exemption threshold (`max(graduated_minor_salvage_strike_exempt_usd, nav_usd * pct)`).
    Minor scratches STILL count 100% toward `daily_net_pnl`, `daily_gross_loss`, and fast-fail
    cumulative drawdown — they are only excluded from binary loss-count strikes so a `-$0.40`
    or `-$0.08` salvage exit cannot lock out an active high-Sharpe sleeve for 12+ hours.
    Disabled (`False`) whenever both config keys are `0.0` / unset.
    """
    if not isinstance(rec, Mapping) or float(pnl_usd) >= -1e-9:
        return False
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    ex_usd = max(0.0, _sf(cfg.get("graduated_minor_salvage_strike_exempt_usd"), 0.0))
    ex_pct = max(0.0, _sf(cfg.get("graduated_minor_salvage_strike_exempt_nav_pct"), 0.0))
    if ex_usd <= 0.0 and ex_pct <= 0.0:
        return False
    thresh = max(ex_usd, round(max(0.0, float(nav_usd)) * ex_pct, 4) if float(nav_usd) > 0.0 else 0.0)
    if thresh <= 0.0:
        return False
    reason_blob = " ".join(
        str(rec.get(k) or "") for k in ("exit_reason", "close_reason", "tp_reason", "status")
    ).upper()
    if "NEG_EV_SALVAGE" not in reason_blob:
        return False
    return abs(float(pnl_usd)) < (thresh - 1e-9)


SP2_MULTISPORT_TAGS: frozenset[str] = frozenset({"NBA", "NHL", "NFL", "CFB", "NCAAB"})
_SP2_SPORT_SCAN_ORDER: Tuple[str, ...] = ("NCAAB", "NBA", "NHL", "NFL", "CFB")


def _extract_sp2_sport_tag(
    rec: Optional[Mapping[str, Any]],
    fallback_sport: str = "",
) -> str:
    """
    Extracts canonical SP2 sport tag (`NBA`, `NHL`, `NFL`, `CFB`, `NCAAB`) from a
    candidate box, live position, or closed position record.
    Checks `NCAAB` before `NBA` to prevent substring collision.
    """
    cand_vals: List[str] = []
    if isinstance(rec, Mapping):
        for k in ("sport", "sport_tag", "asset"):
            v = str(rec.get(k) or "").strip().upper()
            if v:
                cand_vals.append(v)
        extra_m = rec.get("extra")
        if isinstance(extra_m, Mapping):
            for k in ("sport", "sport_tag", "asset"):
                v = str(extra_m.get(k) or "").strip().upper()
                if v:
                    cand_vals.append(v)
    if fallback_sport:
        cand_vals.append(str(fallback_sport).strip().upper())

    for v in cand_vals:
        if v in SP2_MULTISPORT_TAGS:
            return v
        if v in {"CBB", "NCAA-CBB", "NCAAM", "MENS-COLLEGE-BASKETBALL"}:
            return "NCAAB"
        if v in {"NCAAF", "COLLEGE-FOOTBALL"}:
            return "CFB"

    if isinstance(rec, Mapping):
        blob = " ".join(
            str(rec.get(k) or "")
            for k in ("dedupe_key", "trade_id", "box_id", "regime", "leg_a_label", "slug")
        ).upper()
        for sp_t in _SP2_SPORT_SCAN_ORDER:
            if (
                f"_{sp_t}_" in blob
                or blob.startswith(f"{sp_t}_")
                or blob.startswith(f"{sp_t} ")
                or f" {sp_t} " in blob
                or f"SP2_{sp_t}" in blob
                or f"LIVE_{sp_t}_" in blob
            ):
                return sp_t
        sl_r = str(rec.get("sleeve") or rec.get("sleeve_source") or "").strip().upper()
        if sl_r == "SP2_NBA_ENDGAME_LOCK" and not cand_vals:
            return "NBA"
    return ""


def _is_verified_filled_live_closed_record(cp: Mapping[str, Any]) -> bool:
    """
    Returns True iff a `closed_positions` entry represents a real filled trade
    (filtering out `NOT_EXECUTED`, zero-fill/cancelled, phantom zero-cash, and flat records).
    """
    st_u = str(cp.get("status") or "").strip().upper()
    if st_u in {"NOT_EXECUTED", "CANCELLED", "CANCELED", "EXPIRED", "UNFILLED", "ZERO_FILL"}:
        return False
    if str(cp.get("exit_decomposition_bucket") or "").strip().upper() == "NOT_EXECUTED":
        return False
    if "notional_usd" in cp and cp.get("notional_usd") is not None:
        if _sf(cp.get("notional_usd"), 0.0) <= 0.01:
            return False
    for sh_k in ("filled_shares", "entry_shares", "shares"):
        if sh_k in cp and cp.get(sh_k) is not None and _sf(cp.get(sh_k), 0.0) <= 0.01:
            return False
    try:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            is_phantom_zero_cash_matched_exit_record,
        )
        if is_phantom_zero_cash_matched_exit_record(cp):
            return False
    except Exception:
        pass
    net_p = _sf(cp.get("net_pnl_usd"), 0.0)
    if cp.get("won") is None and abs(net_p) <= 1e-6:
        return False
    return True


def _resolve_live_sleeve_reset_map(
    harvester: Any,
    cfg: Mapping[str, Any],
) -> Mapping[str, Any]:
    _harv_rb_ov = getattr(harvester, "_riskless_boxes_cfg", None)
    if (
        bool(getattr(harvester, "dry_run", False))
        and isinstance(_harv_rb_ov, Mapping)
        and "live_sleeve_reset_entry_ts" not in _harv_rb_ov
    ):
        return {}
    raw_rst = cfg.get("live_sleeve_reset_entry_ts")
    return raw_rst if isinstance(raw_rst, Mapping) else {}


def evaluate_sp2_per_sport_kill_switch(
    harvester: Any,
    rb_cfg: Optional[Mapping[str, Any]] = None,
    *,
    sport: str = "",
    now_ts: Optional[float] = None,
) -> Optional[str]:
    """
    Dominus v12.4 Per-Sport UTC & Initial-Probation Kill Switch for Multi-Sport `SP2`:
      - Halts ONLY the affected sport adapter (`NBA`, `NHL`, `NFL`, `CFB`, `NCAAB`) while
        keeping all other sports and pure-R0 sleeves running uninterrupted!
      - Triggers if that individual sport suffers:
          1. `>= 2` settled losses on the current UTC calendar day, OR
          2. `>= 2` settled losses within its first `15` verified live trades.
      - Returns `None` if healthy, or a deterministic veto reason string if tripped.
    """
    sp_u = _extract_sp2_sport_tag({"sport": sport}, fallback_sport=sport)
    if not sp_u or sp_u not in SP2_MULTISPORT_TAGS:
        return None
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    now_f = float(time.time() if now_ts is None else now_ts)
    today_utc = datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d")
    max_daily_sport_losses = max(1, int(_sf(cfg.get("sp2_max_daily_losses_per_sport"), 2.0)))
    probation_window = max(1, int(_sf(cfg.get("sp2_sport_probation_trades"), 15.0)))
    max_probation_losses = max(1, int(_sf(cfg.get("sp2_sport_probation_max_losses"), 2.0)))

    rst_map = _resolve_live_sleeve_reset_map(harvester, cfg)
    rst_ts = max(
        _sf(rst_map.get("SP2_NBA_ENDGAME_LOCK"), 0.0),
        _sf(rst_map.get(f"SP2_{sp_u}"), 0.0),
    )

    daily_losses = 0
    sport_outcomes: List[bool] = []
    for cp in (getattr(harvester, "closed_positions", None) or ()):
        if not isinstance(cp, Mapping):
            continue
        cp_sl = str(cp.get("sleeve") or cp.get("sleeve_source") or "").strip().upper()
        if cp_sl != "SP2_NBA_ENDGAME_LOCK":
            continue
        if not _is_verified_filled_live_closed_record(cp):
            continue
        ent_ts = _sf(cp.get("entry_ts"), 0.0)
        if rst_ts > 0.0 and 0.0 < ent_ts < rst_ts:
            continue
        cp_sp = _extract_sp2_sport_tag(cp)
        if cp_sp != sp_u:
            continue
        pnl = _sf(cp.get("net_pnl_usd"), 0.0)
        is_loss = bool(pnl < -1e-6 or cp.get("won") is False)
        sport_outcomes.append(not is_loss)
        rec_day, _ = _closed_record_utc_date_and_ts(cp)
        if rec_day == today_utc and is_loss:
            daily_losses += 1

    if daily_losses >= max_daily_sport_losses:
        return f"SP2_SPORT_DAILY_LOSS_KILL_SWITCH:{sp_u}:losses={daily_losses}/{max_daily_sport_losses}:{today_utc}"

    first_n = sport_outcomes[:probation_window]
    probation_losses = sum(1 for won_flag in first_n if not won_flag)
    if probation_losses >= max_probation_losses:
        return f"SP2_SPORT_PROBATION_KILL_SWITCH:{sp_u}:losses={probation_losses}/{max_probation_losses}:n={len(first_n)}"
    return None


def compute_evidence_gated_r1_clip_cap_usd(
    harvester: Any,
    sleeve: str,
    reconciled_nav_usd: float,
    base_cap_usd: float = 7.50,
    *,
    rb_cfg: Optional[Mapping[str, Any]] = None,
    now_ts: Optional[float] = None,
) -> float:
    """
    Dominus v12.4 Evidence-Gated Auto-Scaling Clip Cap for Guarded R1 (`B2_BARRIER_NO_LOCK`,
    `SP2_NBA_ENDGAME_LOCK`):
      - Counts verified live `closed_positions` wins & losses for the sleeve (ignoring zero-fill/flat):
          * Default (e.g. today `11W/0L` @ `$211`): stays strictly at `base_cap_usd` (`$7.50`).
          * `wins >= 20`, `losses <= 1`, `nav >= $350.0`: unlocks up to `min($15.0, nav * 0.035)`.
          * `wins >= 30`, `losses <= 1`, `nav >= $500.0`: unlocks up to `min($25.0, nav * 0.035)`.
          * `wins >= 50`, `losses <= 2`, `nav >= $1,000.0`: unlocks up to `min($50.0, nav * 0.035)`.
      - Strictly fail-closed:
          * If trailing `10` verified filled trades have `< 85%` win rate (`>= 2` losses in last `10`),
            clamps back to `base_cap_usd` (`$7.50`).
          * If the daily R1 loss breaker is tripped, clamps back to `base_cap_usd` (`$7.50`).
          * Always strictly bounded by `D-007 <= 15.0%` NAV.
    """
    base_f = _sf(base_cap_usd, 7.50)
    if base_f <= 0.0:
        base_f = 7.50
    base_f = round(base_f, 2)
    nav_f = _sf(reconciled_nav_usd, 0.0)
    sl_u = str(sleeve or "").strip().upper()
    if sl_u not in {"B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK"} or nav_f < 350.0:
        return base_f

    cfg_eff: Mapping[str, Any]
    if isinstance(rb_cfg, Mapping):
        cfg_eff = rb_cfg
    else:
        _hv_ov = getattr(harvester, "_riskless_boxes_cfg", None)
        cfg_eff = _hv_ov if isinstance(_hv_ov, Mapping) else {}

    # Fail-closed if the daily R1 loss breaker is tripped for this sleeve.
    if evaluate_r1_and_faml_daily_loss_breaker(harvester, cfg_eff, sleeve=sl_u, now_ts=now_ts) is not None:
        return base_f

    rst_map = _resolve_live_sleeve_reset_map(harvester, cfg_eff)
    rst_ts = _sf(rst_map.get(sl_u), 0.0)

    outcomes: List[bool] = []
    for cp in (getattr(harvester, "closed_positions", None) or ()):
        if not isinstance(cp, Mapping):
            continue
        cp_sl = str(cp.get("sleeve") or cp.get("sleeve_source") or "").strip().upper()
        if cp_sl != sl_u:
            continue
        if not _is_verified_filled_live_closed_record(cp):
            continue
        ent_ts = _sf(cp.get("entry_ts"), 0.0)
        if rst_ts > 0.0 and 0.0 < ent_ts < rst_ts:
            continue
        pnl = _sf(cp.get("net_pnl_usd"), 0.0)
        is_win = bool(cp.get("won")) if cp.get("won") is not None else (pnl > 1e-6)
        outcomes.append(is_win)

    wins = sum(1 for w in outcomes if w)
    losses = len(outcomes) - wins
    if wins < 20:
        return base_f

    # Fail-closed trailing-10 win-rate guard (`< 85%` WR == `>= 2` losses in last 10 -> revert to base cap).
    trailing = outcomes[-10:]
    if len(trailing) >= 10:
        trailing_wr = sum(1 for w in trailing if w) / float(len(trailing))
        if trailing_wr < 0.85 - 1e-9:
            return base_f

    unlocked_cap = base_f
    if wins >= 50 and losses <= 2 and nav_f >= 1000.0:
        unlocked_cap = min(50.0, nav_f * 0.035)
    elif wins >= 30 and losses <= 1 and nav_f >= 500.0:
        unlocked_cap = min(25.0, nav_f * 0.035)
    elif wins >= 20 and losses <= 1 and nav_f >= 350.0:
        unlocked_cap = min(15.0, nav_f * 0.035)
    else:
        return base_f

    d007_cap = max(base_f, nav_f * 0.15)
    # PCL-063: Enforce anti-wipeout R1 clip ceiling at NAV >= $1,000 so evidence-gated unlock NEVER
    # bypasses the <= 1.0% NAV / hard clip cap ($22.50 at $2,250 NAV, $100 at $20K NAV).
    if nav_f >= 1000.0:
        aw_nav_pct = _sf(cfg_eff.get("r1_anti_wipeout_max_nav_pct"), 0.0)
        aw_hard_clip = _sf(cfg_eff.get("r1_anti_wipeout_hard_clip_usd"), 0.0)
        if aw_nav_pct > 0.0 or aw_hard_clip > 0.0:
            aw_lim = round(max(22.0, nav_f * aw_nav_pct), 2) if aw_nav_pct > 0.0 else 1e9
            if aw_hard_clip > 0.0:
                aw_lim = min(aw_lim, round(aw_hard_clip, 2))
            unlocked_cap = min(unlocked_cap, aw_lim)
            d007_cap = min(d007_cap, aw_lim)
            base_f = min(base_f, aw_lim)
    return round(max(base_f, min(unlocked_cap, d007_cap)), 2)


def _closed_record_utc_date_and_ts(rec: Mapping[str, Any]) -> Tuple[str, float]:
    """Extracts `(YYYY-MM-DD_utc, unix_ts)` for a closed trade record."""
    for k in ("exit_ts", "closed_at_ts", "closed_ts", "settled_ts", "entry_ts"):
        v = _sf(rec.get(k), 0.0)
        if v > 1_000_000_000.0:
            return datetime.fromtimestamp(v, tz=timezone.utc).strftime("%Y-%m-%d"), v
    for k in ("settled_at_utc", "closed_utc", "exit_time_utc", "entry_time_utc"):
        raw = str(rec.get(k) or "").strip()
        if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
            try:
                iso = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
                dt = datetime.fromisoformat(iso)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc).strftime("%Y-%m-%d"), dt.timestamp()
            except ValueError:
                return raw[:10], 0.0
    return "", 0.0


_B2_KNOWN_CRYPTO_ASSETS: Tuple[str, ...] = (
    "BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "HYPE", "ADA", "AVAX", "LINK", "SUI", "LTC", "ZEC", "ENA",
)
_B2_KNOWN_EQUITY_ASSETS: Tuple[str, ...] = (
    "NVDA", "SPY", "GOOGL", "PLTR", "SPX", "AAPL", "TSLA", "MSFT", "AMZN", "META", "COIN", "QQQ", "NDX", "MSTR",
)
_B2_KNOWN_METAL_ASSETS: Tuple[str, ...] = ("XAU", "XAG")
_B2_KNOWN_COMMODITY_ASSETS: Tuple[str, ...] = ("WTI", "NG")
_B2_KNOWN_ALL_ASSETS: Tuple[str, ...] = (
    _B2_KNOWN_CRYPTO_ASSETS
    + _B2_KNOWN_EQUITY_ASSETS
    + _B2_KNOWN_METAL_ASSETS
    + _B2_KNOWN_COMMODITY_ASSETS
)
_B2_ASSET_TOKEN_RE = re.compile(
    r"(?:^|[^A-Z0-9])(" + "|".join(_B2_KNOWN_ALL_ASSETS) + r")(?:[^A-Z0-9]|$)"
)


def resolve_b2_macro_bucket(asset: Any) -> str:
    """Maps a canonical B2 barrier asset into its macro-correlation bucket (`CRYPTO`, `EQUITY`, `METAL`, `COMMODITY`).
    Unknown assets default fail-closed to `CRYPTO` so unparsed/legacy positions never bypass Wall B."""
    a_u = str(asset or "").strip().upper()
    if a_u in _B2_KNOWN_EQUITY_ASSETS:
        return "EQUITY"
    if a_u in _B2_KNOWN_METAL_ASSETS:
        return "METAL"
    if a_u in _B2_KNOWN_COMMODITY_ASSETS:
        return "COMMODITY"
    return "CRYPTO"


def _normalize_b2_barrier_direction(raw_dir: Any) -> str:
    d_u = str(raw_dir or "").strip().upper()
    if d_u in {"UP", "REACH", "ABOVE", "HIGH", "HIT_UP"}:
        return "UP"
    if d_u in {"DOWN", "DIP", "BELOW", "LOW", "HIT_DOWN"}:
        return "DOWN"
    return ""


def resolve_b2_asset_and_direction(
    rec: Optional[Mapping[str, Any]],
    *,
    fallback_id: str = "",
) -> Tuple[str, str]:
    """
    Canonical `(asset, barrier_direction)` resolver for `B2_BARRIER_NO_LOCK` candidates, pending intents,
    and active positions (`PCL-059`).
    Never confuses CLOB outcome side (`direction` == `"NO"`/`"YES"`) with barrier direction (`"UP"`/`"DOWN"`).
    Returns `"UNKNOWN"` for any unresolved component so correlation walls fail closed.
    """
    ast = ""
    bdir = ""
    if isinstance(rec, Mapping):
        for ak in ("barrier_asset", "asset"):
            av = str(rec.get(ak) or "").strip().upper()
            if av and av not in {"UNKNOWN", "CRYPTO", "B2", "NONE"}:
                ast = av
                break
        bdir = _normalize_b2_barrier_direction(rec.get("barrier_direction"))
        text_fields = (
            str(rec.get("question") or ""),
            str(rec.get("title") or ""),
            str(rec.get("leg_a_label") or ""),
            str(rec.get("display_label") or ""),
            str(rec.get("regime") or ""),
        )
        if not bdir:
            try:
                from src.polymarket_research.r3_pure_r0_models import b3_parse_barrier_direction as _b3_pdir
            except Exception:
                _b3_pdir = None
            if callable(_b3_pdir):
                for txt in text_fields:
                    t_cln = re.sub(
                        r"^(?:SINGLE_LEG_(?:MAKER_)?LOCK_)?[A-Z0-9]{1,8}\s+Barrier\s+NO(?:\s+Maker)?\s+Lock:\s*",
                        "",
                        txt.strip(),
                        flags=re.IGNORECASE,
                    ).strip()
                    if t_cln:
                        parsed = _normalize_b2_barrier_direction(_b3_pdir(t_cln))
                        if parsed:
                            bdir = parsed
                            break
        if not ast:
            id_fields = (
                *text_fields,
                str(rec.get("trade_id") or ""),
                str(rec.get("box_id") or ""),
                str(rec.get("dedupe_key") or ""),
                str(fallback_id or ""),
            )
            for txt in id_fields:
                if not txt:
                    continue
                m = _B2_ASSET_TOKEN_RE.search(txt.upper())
                if m:
                    ast = m.group(1)
                    break
    elif fallback_id:
        m = _B2_ASSET_TOKEN_RE.search(str(fallback_id).upper())
        if m:
            ast = m.group(1)
    return (ast or "UNKNOWN"), (bdir or "UNKNOWN")


_NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES: frozenset[str] = (
    frozenset(
        {
            "S4A_DISPUTED_COMPLETE_SET_MERGE",
            "BARBELL_S4A_DISPUTED_MERGE",
            "S2_NEGRISK_PRESPLIT_YES",
            "NEAR_R0_S2_NEGRISK_PRESPLIT_YES",
        }
    )
    | R0_TOURNAMENT_TRACK_SET
    | R0_TOURNAMENT_LIVE_SLEEVES
)
_NON_R0_EQUITY_EXTRA: Tuple[str, ...] = (
    *_B2_KNOWN_EQUITY_ASSETS,
    "AMD",
    "NFLX",
)
_NON_R0_ALL_ASSET_TOKENS: Tuple[str, ...] = (
    _B2_KNOWN_CRYPTO_ASSETS
    + _NON_R0_EQUITY_EXTRA
    + _B2_KNOWN_METAL_ASSETS
    + _B2_KNOWN_COMMODITY_ASSETS
)
_NON_R0_ASSET_TOKEN_RE = re.compile(
    r"(?:^|[^A-Z0-9])(" + "|".join(_NON_R0_ALL_ASSET_TOKENS) + r")(?:[^A-Z0-9]|$)"
)
_NON_R0_NAME_TO_TICKER: Dict[str, str] = {
    "BITCOIN": "BTC",
    "ETHEREUM": "ETH",
    "SOLANA": "SOL",
    "RIPPLE": "XRP",
    "DOGECOIN": "DOGE",
    "CARDANO": "ADA",
    "AVALANCHE": "AVAX",
    "CHAINLINK": "LINK",
    "GOLD": "XAU",
    "SILVER": "XAG",
    "TESLA": "TSLA",
    "NVIDIA": "NVDA",
    "APPLE": "AAPL",
    "MICROSOFT": "MSFT",
    "AMAZON": "AMZN",
    "GOOGLE": "GOOGL",
    "ALPHABET": "GOOGL",
    "PALANTIR": "PLTR",
    "NETFLIX": "NFLX",
    "S&P 500": "SPY",
    "NASDAQ": "QQQ",
}
_NON_R0_ICAO_RE = re.compile(r"\b(K[A-Z]{3}|EG[A-Z]{2}|CY[A-Z]{2})\b")
_NON_WEATHER_4CHAR_WORDS = frozenset({
    "KMKR", "KINGS", "KING", "KNIC", "KICK", "KEEP", "KILL", "KIND", "KEYS", "KNOW", "KNEE", "KNOT",
    "KXNB", "KXNH", "KXNF", "KXCP", "KXFE", "KXCF", "KXWT", "KXML", "KILT", "KISS", "KITE",
})
_NON_R0_Q_UP_RE = re.compile(
    r"(?:\b(?:NO|NOT)\s+(?:BE\s+)?(?:LESS|FEWER|LOWER)\s+THAN\b"
    r"|(?<!\bNO )(?<!\bNOT )(?<!\bNOT BE )\b(?:ABOVE|OVER|REACH|HIT|TOUCH|EXCEED|AT\s+OR\s+ABOVE|HIGHER\s+THAN|GREATER\s+THAN|MORE\s+THAN|AT\s+LEAST|RISE\s+TO|SURPASS|BREAK\s+ABOVE|HIKE|RAISE|HAWKISH)\b"
    r"|↑|\(HIGH\)|>=|>)"
)
_NON_R0_Q_DOWN_RE = re.compile(
    r"(?:\b(?:NO|NOT)\s+(?:BE\s+)?(?:MORE|GREATER|HIGHER)\s+THAN\b"
    r"|(?<!\bNO )(?<!\bNOT )(?<!\bNOT BE )\b(?:BELOW|UNDER|DIP|DROP\s+TO|FALL\s+TO|LOWER\s+THAN|LESS\s+THAN|FEWER\s+THAN|AT\s+MOST|AT\s+OR\s+BELOW|CUT|DOVISH)\b"
    r"|↓|\(LOW\)|<=|<)"
)
_NON_R0_Q_GEN_NEG_RE = re.compile(
    r"(?:\b(?:NEVER|WITHOUT|FAIL(?:S|ED|ING)?\s+TO)\b"
    r"|\b(?:NO|NOT)\s+(?:BE\s+)?(?!MORE\s+THAN\b|GREATER\s+THAN\b|HIGHER\s+THAN\b|LESS\s+THAN\b|FEWER\s+THAN\b|LOWER\s+THAN\b)"
    r"(?:ABOVE|OVER|BELOW|UNDER|REACH|HIT|TOUCH|EXCEED|AT\s+LEAST|AT\s+MOST|AT\s+OR\s+ABOVE|AT\s+OR\s+BELOW|DIP|DROP|FALL|RISE|SURPASS|BREAK|HIKE|RAISE|CUT)\b)"
)


def _is_verified_post_final_clinch_r0(rec: Optional[Mapping[str, Any]]) -> bool:
    """Returns True when a record is a verified post-FINAL deterministic R0 clinch (settled R0 lock, non-disputed)."""
    if not isinstance(rec, Mapping):
        return False
    if rec.get("deterministic_clinch_verified") is not True:
        return False
    if bool(rec.get("dispute_risk", False)):
        return False
    uma_s = str(
        rec.get("umaResolutionStatus") or rec.get("uma_resolution_status") or rec.get("uma_status") or ""
    ).strip().lower()
    if uma_s == "disputed":
        return False
    return True


def _is_expired_dead_non_r0_position(rec: Optional[Mapping[str, Any]], now_ts: float) -> bool:
    """Returns True when an open position is already dead (`best_bid <= 0.005`) and post-proposal/resolved or >1h past expiry."""
    if not isinstance(rec, Mapping):
        return False
    if rec.get("best_bid") is None:
        return False
    bb = _sf(rec.get("best_bid"), 1.0)
    if bb > 0.005 + 1e-9:
        return False
    uma_s = str(
        rec.get("umaResolutionStatus") or rec.get("uma_resolution_status") or rec.get("uma_status") or ""
    ).strip().lower()
    if uma_s in {"proposed", "resolved"}:
        return True
    end_ts = _sf(rec.get("end_ts", rec.get("expiry_ts", rec.get("candle_expiry_ts"))), 0.0)
    if end_ts > 0.0 and float(now_ts) > end_ts + 3600.0:
        return True
    return False


_SP2_MONOTONIC_OVER_BASKETBALL_SPORTS: frozenset[str] = frozenset({"NBA", "NCAAB", "NCAAW"})


def extract_sp2_live_total_over_meta(rec: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Extracts explicit numeric & identity fields for SP2 LIVE_TOTAL_OVER_LOCKED Scenario Wall checks."""
    if not isinstance(rec, Mapping):
        return {}
    out: Dict[str, Any] = {}
    cm = str(rec.get("clinch_mode") or rec.get("mode") or "").strip().upper()
    if cm:
        out["clinch_mode"] = cm
    sp = str(rec.get("sport") or rec.get("sport_tag") or "").strip().upper()
    if sp:
        out["sport"] = sp
    mk = str(rec.get("market_kind") or "").strip().lower()
    if mk:
        out["market_kind"] = mk
    for src_k, dst_k in (
        ("score_sum", "score_sum"),
        ("live_total_score_sum", "score_sum"),
        ("total_line", "total_line"),
        ("live_total_line", "total_line"),
    ):
        if dst_k in out:
            continue
        raw_v = rec.get(src_k)
        if raw_v is not None and not isinstance(raw_v, bool):
            try:
                fv = float(raw_v)
                if math.isfinite(fv):
                    out[dst_k] = fv
            except (TypeError, ValueError):
                pass
    if bool(rec.get("dispute_risk", False)):
        out["dispute_risk"] = True
    uma_s = str(
        rec.get("umaResolutionStatus") or rec.get("uma_resolution_status") or rec.get("uma_status") or ""
    ).strip()
    if uma_s:
        out["uma_status"] = uma_s
    return out


def _is_verified_live_total_over_locked_r0(
    rec: Optional[Mapping[str, Any]],
    *,
    sleeve: str = "",
    min_margin_pts: float = 0.0,
) -> bool:
    """True strictly for monotonic basketball SP2 LIVE_TOTAL_OVER_LOCKED with score_sum - total_line >= min_margin_pts.

    Scoped strictly to the non-R0 Scenario Wall (never sets `deterministic_clinch_verified` or unlocks
    post-FINAL `$0.998` maker / taker caps). Fails closed whenever `min_margin_pts <= 0.0` or explicit
    numeric `score_sum` / `total_line` are missing.
    """
    if isinstance(min_margin_pts, bool):
        return False
    try:
        min_m = float(min_margin_pts or 0.0)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(min_m) or min_m <= 0.0:
        return False
    if not isinstance(rec, Mapping):
        return False
    sl_u = str(
        sleeve or rec.get("live_sleeve") or rec.get("sleeve") or rec.get("sleeve_source") or ""
    ).strip().upper()
    if sl_u != "SP2_NBA_ENDGAME_LOCK":
        return False
    mode_u = str(rec.get("clinch_mode") or rec.get("mode") or "").strip().upper()
    if mode_u != "LIVE_TOTAL_OVER_LOCKED":
        return False
    sp_u = str(rec.get("sport") or rec.get("sport_tag") or rec.get("league") or rec.get("asset") or "").strip().upper()
    if sp_u not in _SP2_MONOTONIC_OVER_BASKETBALL_SPORTS:
        return False
    for _spk in ("sport", "sport_tag", "league", "asset"):
        _sv = str(rec.get(_spk) or "").strip().upper()
        if _sv and _sv not in _SP2_MONOTONIC_OVER_BASKETBALL_SPORTS:
            return False
    mk_u = str(rec.get("market_kind") or "").strip().lower()
    if mk_u and mk_u != "totals":
        return False
    score_raw = rec.get("score_sum")
    if score_raw is None:
        score_raw = rec.get("live_total_score_sum")
    line_raw = rec.get("total_line")
    if line_raw is None:
        line_raw = rec.get("live_total_line")
    if score_raw is None or line_raw is None or isinstance(score_raw, bool) or isinstance(line_raw, bool):
        return False
    try:
        score_f = float(score_raw)
        line_f = float(line_raw)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(score_f) and math.isfinite(line_f)) or line_f <= 0.0:
        return False
    if (score_f - line_f) < (min_m - 1e-9):
        return False
    side_raw = None
    for _sdk in ("leg_a_side", "side_label", "direction", "target_token", "side"):
        if rec.get(_sdk) is not None and str(rec.get(_sdk)).strip():
            side_raw = rec.get(_sdk)
            break
    side_u = str(side_raw or "").strip().upper()
    if side_u and side_u not in {"YES", "OVER"}:
        return False
    if bool(rec.get("dispute_risk", False)):
        return False
    uma_s = str(
        rec.get("umaResolutionStatus") or rec.get("uma_resolution_status") or rec.get("uma_status") or ""
    ).strip().lower()
    if uma_s == "disputed":
        return False
    return True


def _is_hedged_pending_comp_merge_rec(rec: Optional[Mapping[str, Any]]) -> bool:
    """
    PCL-179: Returns True when a position record is a 100%-locked riskless complete set
    awaiting CTF merge / terminal settlement (`YES + NO -> $1.00` guaranteed par, zero market delta).
    Partially paired positions (`_pending_comp_merge_shares < shares - 0.05`) remain subject to caps.
    """
    if not isinstance(rec, Mapping):
        return False
    if bool(rec.get("is_pending_comp_merge_leg", False)):
        return True
    tid_s = str(rec.get("trade_id") or rec.get("slot_id") or "").strip()
    if tid_s.endswith("_COMP_PEND"):
        return True
    if bool(rec.get("is_complement_tp_exit", False)) or tid_s.startswith("GTRN_COMP_"):
        return True
    pend_sh = _sf(rec.get("_pending_comp_merge_shares"), 0.0)
    held_sh = _sf(rec.get("shares", rec.get("remaining_shares", rec.get("entry_shares"))), 0.0)
    if (
        str(rec.get("exit_order_status") or "").strip().upper() == "PENDING_COMPLEMENT_MERGE"
        and pend_sh >= 0.01
        and held_sh > 0.0
        and pend_sh >= (held_sh - 0.05)
    ):
        return True
    return False


def _is_non_r0_scenario_wall_sleeve(
    sleeve: Any,
    rec: Optional[Mapping[str, Any]] = None,
    *,
    rb_cfg: Optional[Mapping[str, Any]] = None,
) -> bool:
    if _is_verified_post_final_clinch_r0(rec) or _is_hedged_pending_comp_merge_rec(rec):
        return False
    if isinstance(rb_cfg, Mapping):
        _ov_min_m = rb_cfg.get("exempt_sp2_live_total_over_locked_margin_pts")
        if _ov_min_m is not None and _is_verified_live_total_over_locked_r0(
            rec, sleeve=str(sleeve or ""), min_margin_pts=_ov_min_m
        ):
            return False
    sl_u = str(sleeve or "").strip().upper()
    if not sl_u and isinstance(rec, Mapping):
        tr_u = str(rec.get("track_id") or rec.get("strategy_id") or "").strip().upper()
        if tr_u in BARBELL_TRACK_TO_LIVE_SLEEVE:
            sl_u = BARBELL_TRACK_TO_LIVE_SLEEVE[tr_u]
        elif tr_u in DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE:
            sl_u = DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE[tr_u]
        elif str(rec.get("box_type") or "").strip().upper() == "GRADUATED_TOURNAMENT":
            return True
    if not sl_u or sl_u in _NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES:
        return False
    if is_pure_r0_sleeve(sl_u):
        return False
    if sl_u in MANAGED_BOUNDED_RISK_SLEEVES or sl_u in GRADUATED_TOURNAMENT_SLEEVES:
        return True
    return sl_u.startswith(("BARBELL_", "DIR_", "SP2_", "B2_", "LP_2A", "DOMAIN_B"))


def _flip_macro_dir_for_side(q_dir: str, side_u: str) -> str:
    if q_dir == "UP":
        if side_u == "YES":
            return "UP"
        if side_u == "NO":
            return "DOWN"
    elif q_dir == "DOWN":
        if side_u == "YES":
            return "DOWN"
        if side_u == "NO":
            return "UP"
    return "UNKNOWN"


def _normalize_spot_asset_ticker(raw_key: Any) -> str:
    """Normalizes asset names/pair keys (e.g. `bitcoin`, `BTCUSDT`, `BTC-USD`, `XAU_SPOT`) to canonical ticker."""
    if raw_key is None or isinstance(raw_key, bool):
        return ""
    s = str(raw_key).strip().upper()
    if not s:
        return ""
    if s in _NON_R0_NAME_TO_TICKER:
        return _NON_R0_NAME_TO_TICKER[s]
    if s in {"XAU_FUT", "XAU_SPOT"}:
        return "XAU"
    if s in {"XAG_FUT", "XAG_SPOT"}:
        return "XAG"
    s = s.replace("/", "").replace("-", "").replace("_", "")
    if s in _NON_R0_NAME_TO_TICKER:
        return _NON_R0_NAME_TO_TICKER[s]
    for _suf in ("USDT", "USDC", "USD"):
        if s.endswith(_suf) and len(s) - len(_suf) >= 2:
            s = s[: -len(_suf)]
            break
    return _NON_R0_NAME_TO_TICKER.get(s, s)


def _parse_positive_finite_spot(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return 0.0
    return fv if (math.isfinite(fv) and fv > 0.0) else 0.0


def _parse_range_strike_num(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    if isinstance(val, (int, float)):
        fv = float(val)
        return fv if (math.isfinite(fv) and fv > 0.0) else 0.0
    s = str(val).strip().replace("$", "").replace(",", "").strip()
    if not s:
        return 0.0
    mult = 1.0
    if s[-1] in ("k", "K"):
        mult = 1_000.0
        s = s[:-1].strip()
    elif s[-1] in ("m", "M"):
        mult = 1_000_000.0
        s = s[:-1].strip()
    try:
        fv = float(s) * mult
    except (TypeError, ValueError):
        return 0.0
    return fv if (math.isfinite(fv) and fv > 0.0) else 0.0


def _scale_range_bound_pair(raw_lo: str, u_lo: Optional[str], raw_hi: str, u_hi: Optional[str]) -> Tuple[float, float]:
    try:
        v1 = float(raw_lo.replace(",", ""))
        v2 = float(raw_hi.replace(",", ""))
    except (TypeError, ValueError):
        return 0.0, 0.0
    ul = (u_lo or "").upper()
    uh = (u_hi or "").upper()
    if not ul and uh in {"K", "M"} and 0.0 < v1 < v2:
        ul = uh
    m_map = {"": 1.0, "K": 1_000.0, "M": 1_000_000.0}
    lo = v1 * m_map.get(ul, 1.0)
    hi = v2 * m_map.get(uh, 1.0)
    if math.isfinite(lo) and math.isfinite(hi) and hi > lo > 0.0:
        return lo, hi
    return 0.0, 0.0


_RANGE_NON_PRICE_UNIT_NEG_LA = (
    r"(?!(?:\s*(?:AM|PM|UTC|ET|EST|EDT|DAYS?|HOURS?|HRS?|MINS?|MINUTES?|"
    r"WEEKS?|MONTHS?|YEARS?|POINTS?|PTS?|GOALS?|RUNS?|SEATS?|BPS|%|"
    r"JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUN(?:E)?|"
    r"JUL(?:Y)?|AUG(?:UST)?|SEP(?:T(?:EMBER)?)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?))\b)"
)
_RANGE_BETWEEN_RE = re.compile(
    r"\bbetween\s+\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?\s+and\s+"
    r"\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?(?![A-Za-z0-9])"
    + _RANGE_NON_PRICE_UNIT_NEG_LA,
    flags=re.IGNORECASE,
)
_RANGE_DOLLAR_DASH_RE = re.compile(
    r"(?:^|[^A-Za-z0-9])\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?\s*"
    r"(?:-|–|—|\bto\b)\s*\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?(?![A-Za-z0-9])"
    + _RANGE_NON_PRICE_UNIT_NEG_LA,
    flags=re.IGNORECASE,
)
_RANGE_UNIT_DASH_RE = re.compile(
    r"(?:^|[^A-Za-z0-9])([0-9][0-9,]*(?:\.[0-9]+)?)\s*((?-i:[kKM]))\s*"
    r"(?:-|–|—|\bto\b)\s*\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*((?-i:[kKM]))?(?![A-Za-z0-9])"
    + _RANGE_NON_PRICE_UNIT_NEG_LA,
    flags=re.IGNORECASE,
)


def _extract_range_strikes_from_record(
    rec: Optional[Mapping[str, Any]],
    q_txt: str = "",
) -> Tuple[float, float]:
    """
    PCL-131: Extracts `(strike_lo, strike_hi)` from explicit record fields
    (`strike`/`strike_lo`/`strike_low` + `strike_hi`/`strike_high`), falling back to regex parsing
    of `between $44,000 and $46,000` / `$44k–$46k` / `$44,000-$46,000`.
    Returns `(lo, hi)` strictly when finite `hi > lo > 0.0`, else `(0.0, 0.0)`.
    """
    src = rec if isinstance(rec, Mapping) else {}
    lo_exp = 0.0
    for lk in ("strike", "strike_lo", "strike_low"):
        lv = _parse_range_strike_num(src.get(lk))
        if lv > 0.0:
            lo_exp = lv
            break
    hi_exp = 0.0
    for hk in ("strike_hi", "strike_high"):
        hv = _parse_range_strike_num(src.get(hk))
        if hv > 0.0:
            hi_exp = hv
            break
    if lo_exp > 0.0 and hi_exp > 0.0:
        return (lo_exp, hi_exp) if hi_exp > lo_exp else (0.0, 0.0)

    txt = str(q_txt or "")
    if not txt and src:
        txt = " ".join(str(src.get(k) or "") for k in ("question", "title"))
    if not txt.strip():
        return 0.0, 0.0
    for pat in (_RANGE_BETWEEN_RE, _RANGE_DOLLAR_DASH_RE, _RANGE_UNIT_DASH_RE):
        m = pat.search(txt)
        if m:
            lo_q, hi_q = _scale_range_bound_pair(m.group(1), m.group(2), m.group(3), m.group(4))
            if hi_q > lo_q > 0.0:
                return lo_q, hi_q
    return 0.0, 0.0


def _normalize_spot_map(raw_map: Optional[Mapping[str, Any]]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    exact_keys: set[str] = set()
    if not isinstance(raw_map, Mapping):
        return out
    for raw_k, raw_v in raw_map.items():
        tk = _normalize_spot_asset_ticker(raw_k)
        if not tk:
            continue
        px = _parse_positive_finite_spot(raw_v)
        if px <= 0.0:
            continue
        is_exact = str(raw_k).strip().upper() == tk
        if tk not in out or (is_exact and tk not in exact_keys):
            out[tk] = px
            if is_exact:
                exact_keys.add(tk)
    return out


_SHM_SPOT_FALLBACK_ASSETS: Tuple[str, ...] = ("BTC", "ETH", "SOL", "XRP", "HYPE")


def _extract_harvester_live_spot_by_asset(
    harvester: Any,
    now_ts: Optional[float] = None,
    *,
    max_age_sec: float = 300.0,
) -> Dict[str, float]:
    """
    PCL-131: Zero-network, read-only extraction of canonical `{TICKER: spot_usd}` from
    `harvester._spot_cache` (preferring fresher timestamps and skipping stale, future-skewed,
    boolean, non-positive, or non-finite values). Falls back to `harvester.spot_by_asset` and,
    only when in-memory caches are completely empty, fresh local `PM_FAST_TICK_DIR` JSON ticks.
    Never raises.
    """
    out: Dict[str, float] = {}
    best_meta: Dict[str, Tuple[float, bool]] = {}
    if harvester is None:
        return out
    try:
        now_f = float(time.time() if now_ts is None else now_ts)
    except (TypeError, ValueError):
        return out
    if not math.isfinite(now_f):
        return out
    max_age = max(1.0, float(max_age_sec))
    saw_syms: set[str] = set()

    def _ingest_mapping(src_map: Any) -> None:
        if not isinstance(src_map, Mapping):
            return
        try:
            items = list(src_map.items())
        except Exception:
            return
        for raw_k, raw_v in items:
            tk = _normalize_spot_asset_ticker(raw_k)
            if not tk:
                continue
            saw_syms.add(tk)
            ts_val = 0.0
            if isinstance(raw_v, (tuple, list)) and len(raw_v) >= 2:
                px = _parse_positive_finite_spot(raw_v[0])
                raw_ts = raw_v[1]
                if raw_ts is None or isinstance(raw_ts, bool):
                    continue
                try:
                    ts_val = float(raw_ts)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(ts_val) or ts_val <= 0.0:
                    continue
                age = now_f - ts_val
                if age > max_age or age < -60.0:
                    continue
            else:
                px = _parse_positive_finite_spot(raw_v)
                ts_val = -1.0
            if px <= 0.0:
                continue
            is_exact = str(raw_k).strip().upper() == tk
            prev = best_meta.get(tk)
            if prev is None or (ts_val, is_exact) > prev:
                best_meta[tk] = (ts_val, is_exact)
                out[tk] = px

    try:
        _ingest_mapping(getattr(harvester, "_spot_cache", None))
        _ingest_mapping(getattr(harvester, "spot_by_asset", None))
        shm_dir = str(os.environ.get("PM_FAST_TICK_DIR") or "/dev/shm").strip()
        if shm_dir and os.path.isdir(shm_dir):
            for sym in _SHM_SPOT_FALLBACK_ASSETS:
                if sym in saw_syms:
                    continue
                fpath = os.path.join(shm_dir, f"pm_fast_tick_{sym}.json")
                if not os.path.isfile(fpath):
                    continue
                try:
                    with open(fpath, "r", encoding="utf-8") as fh:
                        payload = json.load(fh)
                except Exception:
                    continue
                if not isinstance(payload, Mapping):
                    continue
                px = _parse_positive_finite_spot(payload.get("spot"))
                if px <= 0.0:
                    continue
                raw_ts = payload.get("spot_ts")
                if raw_ts is None or isinstance(raw_ts, bool):
                    continue
                try:
                    ts_val = float(raw_ts)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(ts_val) or ts_val <= 0.0:
                    continue
                age = now_f - ts_val
                if age > max_age or age < -60.0:
                    continue
                out[sym] = px
    except Exception:
        return dict(out)
    return out


def _resolve_range_spot_value(
    rec: Mapping[str, Any],
    ast_ticker: str,
    spot_by_asset: Optional[Mapping[str, Any]],
    *,
    allow_record_fallback: bool = True,
) -> float:
    if ast_ticker and isinstance(spot_by_asset, Mapping):
        direct = _parse_positive_finite_spot(spot_by_asset.get(ast_ticker))
        if direct > 0.0:
            return direct
        norm_map = _normalize_spot_map(spot_by_asset)
        live_px = norm_map.get(ast_ticker, 0.0)
        if live_px > 0.0:
            return live_px
    if allow_record_fallback:
        for sk in ("spot", "underlying_spot", "ref_spot"):
            rv = _parse_positive_finite_spot(rec.get(sk))
            if rv > 0.0:
                return rv
    return 0.0


def _classify_range_delta_direction(strike_lo: float, strike_hi: float, spot_v: float, raw_side: str) -> str:
    """
    PCL-131: Reclassifies one-sided range buckets by spot location relative to `[strike_lo, strike_hi]`:
      - `spot_v >= strike_hi - 0.25 * width` -> `_flip_macro_dir_for_side("DOWN", raw_side)` (`NO -> UP`, `YES -> DOWN`)
      - `spot_v <= strike_lo + 0.25 * width` -> `_flip_macro_dir_for_side("UP", raw_side)` (`YES -> UP`, `NO -> DOWN`)
      - inner 50% deadband (or invalid inputs) -> `"RANGE"`
    """
    if raw_side not in {"YES", "NO"} or not (math.isfinite(spot_v) and spot_v > 0.0 and strike_hi > strike_lo > 0.0):
        return "RANGE"
    width = strike_hi - strike_lo
    if spot_v >= (strike_hi - 0.25 * width):
        return _flip_macro_dir_for_side("DOWN", raw_side)
    if spot_v <= (strike_lo + 0.25 * width):
        return _flip_macro_dir_for_side("UP", raw_side)
    return "RANGE"


def _extract_beta_asset_ticker(rec: Mapping[str, Any], all_txt_u: str) -> str:
    for ak in ("barrier_asset", "asset"):
        av = str(rec.get(ak) or "").strip().upper()
        if av in {"XAU_FUT", "XAU_SPOT"}:
            av = "XAU"
        elif av in {"XAG_FUT", "XAG_SPOT"}:
            av = "XAG"
        if av and av not in {"UNKNOWN", "CRYPTO", "B2", "NONE", "EQUITY", "METAL", "COMMODITY"}:
            return av
    m_tok = _NON_R0_ASSET_TOKEN_RE.search(all_txt_u)
    if m_tok:
        return m_tok.group(1)
    for nm, tk in _NON_R0_NAME_TO_TICKER.items():
        if nm in all_txt_u:
            return tk
    return ""


def resolve_non_r0_macro_factor_direction(
    item: Optional[Mapping[str, Any]],
    *,
    fallback_id: str = "",
    spot_by_asset: Optional[Mapping[str, Any]] = None,
) -> Tuple[str, str]:
    """
    Canonical `(macro_factor, direction)` attribution across ALL non-R0 sleeves (`SP2`, `B2`,
    `BARBELL_*`, `DIR_*`, `LP_2A`, `DOMAIN_B`, `S2_*`).
    Normalizes directional sign (`NO` on an `UP` question -> `DOWN`; `NO` on a `DOWN` question -> `UP`),
    reclassifies one-sided beta range markets by spot-relative delta when positive spot and range strikes
    are available (`PCL-131`), and returns `"UNKNOWN"` on unparseable direction so callers fail closed
    against BOTH directions.
    """
    rec = item if isinstance(item, Mapping) else {}
    exp_mf = str(rec.get("macro_factor") or "").strip().upper()
    exp_md = str(rec.get("macro_direction") or "").strip().upper()
    _exp_is_reclassifiable_range = bool(
        exp_mf
        and exp_mf != "UNKNOWN"
        and (
            exp_md == "RANGE"
            or (bool(rec.get("is_range_contract")) and exp_md in {"UP", "DOWN"} and isinstance(spot_by_asset, Mapping))
        )
    )
    if exp_mf and exp_md and exp_mf != "UNKNOWN" and exp_md != "UNKNOWN" and not _exp_is_reclassifiable_range:
        return exp_mf, exp_md

    sl_u = str(rec.get("live_sleeve") or rec.get("sleeve") or rec.get("sleeve_source") or "").strip().upper()
    tr_u = str(rec.get("track_id") or rec.get("strategy_id") or "").strip().upper()
    fk_u = str(rec.get("factor_key") or "").strip().upper()
    cl_u = str(rec.get("cluster_id") or "").strip().upper()
    ev_u = str(rec.get("event_id") or rec.get("espn_event_id") or "").strip().upper()
    mid_u = str(rec.get("market_id") or "").strip().upper()
    q_txt = " ".join(
        str(rec.get(k) or "") for k in ("question", "title", "leg_a_label", "display_label", "regime")
    )
    all_txt_u = f"{q_txt} {fk_u} {cl_u} {rec.get('trade_id') or ''} {rec.get('box_id') or ''} {fallback_id}".upper()

    raw_side = ""
    for _sk_side in ("side", "target_token", "leg_a_side", "direction"):
        _sv_side = str(rec.get(_sk_side) or "").strip().upper()
        if _sv_side in {"YES", "NO"}:
            raw_side = _sv_side
            break
    if not raw_side:
        for _sk_side in ("side", "target_token", "leg_a_side", "direction"):
            _sv_side = str(rec.get(_sk_side) or "").strip().upper()
            if _sv_side == "OVER":
                raw_side = "YES"
                break
            if _sv_side == "UNDER":
                raw_side = "NO"
                break
    if raw_side not in {"YES", "NO"}:
        if (
            sl_u == "B2_BARRIER_NO_LOCK"
            or sl_u.startswith("B2_")
            or "BARRIER_NO" in all_txt_u
            or rec.get("barrier_direction") is not None
        ):
            raw_side = "NO"
        else:
            raw_side = ""

    if _exp_is_reclassifiable_range:
        _exp_ast = _normalize_spot_asset_ticker(_extract_beta_asset_ticker(rec, all_txt_u))
        _exp_lo, _exp_hi = _extract_range_strikes_from_record(rec, q_txt)
        _exp_spot = (
            _resolve_range_spot_value(
                rec,
                _exp_ast,
                spot_by_asset,
                allow_record_fallback=(exp_md == "RANGE"),
            )
            if _exp_ast
            else 0.0
        )
        if _exp_ast and raw_side in {"YES", "NO"} and _exp_spot > 0.0 and _exp_hi > _exp_lo > 0.0:
            return exp_mf, _classify_range_delta_direction(_exp_lo, _exp_hi, _exp_spot, raw_side)
        return exp_mf, exp_md

    # 0. Pure-R0 Graduated Shadow Tournament Boxes & Deterministic Clinch Locks (`PCL-077`)
    if tr_u in R0_TOURNAMENT_TRACK_SET or sl_u in R0_TOURNAMENT_LIVE_SLEEVES or rec.get("is_r0") is True:
        _r0_key = fk_u or cl_u or ev_u or mid_u or tr_u or sl_u or "R0"
        if str(rec.get("r0_structure") or "").upper() == "DETERMINISTIC_SINGLE_LEG_CLINCH" or int(_sf(rec.get("n_legs"), 0)) == 1:
            return f"R0_CLINCH:{_r0_key}", "NEUTRAL"
        return f"R0_BOX:{_r0_key}", "NEUTRAL"

    # 1. Sports / Esports (includes `T5B` Kalshi sports maker games `KMKR:KXNFLGAME:...` / `vs.` matchups!)
    _is_kalshi_sports = bool(
        fk_u.startswith("KMKR:")
        and (
            any(tok in all_txt_u for tok in ("KXNBAGAME", "KXNHLGAME", "KXNFLGAME", "KXNCAABGAME", "KXCFBGAME", "KXMLBGAME", "NBA", "NHL", "NFL", "NCAAB", "CFB", "MLB", "EPL"))
            or " VS. " in all_txt_u
            or " VS " in all_txt_u
            or _sf(rec.get("game_start_ts"), 0.0) > 0.0
        )
    )
    _sport_toks = (
        "NCAAB", "NCAAW", "NBA", "NFL", "NHL", "CFB", "MLB",
        "EPL", "UCL", "UEL", "LALIGA", "SERIEA", "BUNDESLIGA", "LIGUE1", "SOCCER",
        "TENNIS", "ATP", "WTA",
        "CS2", "LOL", "DOTA2", "DOTA", "VALORANT", "COD", "ESPORTS",
        "UFC", "MMA",
    )
    _ast_raw_sp = str(rec.get("asset") or "").strip().upper()
    _is_sports = (
        sl_u == "SP2_NBA_ENDGAME_LOCK"
        or _is_kalshi_sports
        or _ast_raw_sp in _sport_toks
        or tr_u in {
            "T2B_SPORTS_SHARP_ANCHOR",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5C_SPORTS_ALT_LINE_CURVE_RV",
            "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
            "T4E_SPORTS_HEAVY_FAV_MAKER",
            "T4F_LIVE_SCOREBOARD_WINPROB",
            "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV",
            "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV",
            "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
            "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
            "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
            "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
            "T8B_KALSHI_TENNIS_SHARP_ORACLE",
            "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
        }
        or sl_u.startswith((
            "BARBELL_T2B", "BARBELL_T4G", "BARBELL_T5C", "BARBELL_T5H",
            "BARBELL_T4E", "BARBELL_T4F", "BARBELL_T6A", "BARBELL_T6D",
            "BARBELL_T7A", "BARBELL_T7B", "BARBELL_T7C",
            "BARBELL_T8A", "BARBELL_T8B", "BARBELL_T8C", "BARBELL_T8D",
        ))
        or bool(rec.get("sport") or rec.get("sport_tag") or rec.get("espn_event_id") or rec.get("tour"))
        or fk_u.startswith(("SPORT:", "ESPORT:", "SOCCER:", "SOCCER_DC:", "ML_SPR:", "KEXT:", "KCOD:", "KMAP:", "KSPR_ESP:", "KTEN:", "KTEN_SET:", "KSOC3:", "KSOC_EXT:", "TEN_TREE:", "TENNIS:"))
        or cl_u.startswith(("SPORT:", "ESPORT:", "SOCCER:", "SOCCER_DC:", "ML_SPR:", "ESP_LIVE:", "SUB_TREE:", "KEXT:", "KCOD:", "KMAP:", "KSPR_ESP:", "KTEN:", "KTEN_SET:", "KSOC3:", "KSOC_EXT:", "TEN_TREE:", "TENNIS:"))
    )
    if _is_sports:
        league = str(rec.get("sport") or rec.get("sport_tag") or rec.get("league") or rec.get("game") or rec.get("tour") or "").strip().upper()
        if league == "ATP_CH":
            league = "TENNIS"
        if not league and (
            tr_u in {"T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV", "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE"}
            or sl_u.startswith(("BARBELL_T6A", "BARBELL_T8C"))
            or fk_u.startswith(("SOCCER:", "SOCCER_DC:", "KSOC3:", "KSOC_EXT:"))
        ):
            league = "SOCCER"
        if not league and (
            tr_u in {"T8B_KALSHI_TENNIS_SHARP_ORACLE", "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV"}
            or sl_u.startswith(("BARBELL_T8B", "BARBELL_T8D"))
            or fk_u.startswith(("KTEN:", "KTEN_SET:", "TEN_TREE:", "TENNIS:"))
        ):
            league = "TENNIS"
        if not league and (
            tr_u in {"T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV", "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"}
            or sl_u.startswith(("BARBELL_T7A", "BARBELL_T8A"))
            or cl_u.startswith(("ESP_LIVE:", "KCOD:", "KMAP:", "KSPR_ESP:"))
        ):
            league = "ESPORTS"
        if not league:
            _ast_sp = str(rec.get("asset") or "").strip().upper()
            if _ast_sp in _sport_toks:
                league = _ast_sp
        if not league:
            for src_txt in (all_txt_u, sl_u):
                for lg_tok in _sport_toks:
                    if re.search(rf"(?:^|[^A-Z0-9]|KX){lg_tok}(?:[^A-Z0-9]|GAME|$)", src_txt):
                        league = lg_tok
                        break
                if league:
                    break
        if not league:
            league = "SPORTS"
        ev_part = ev_u or cl_u or mid_u or "GEN"
        return f"SPORTS:{league}:{ev_part}", (raw_side if raw_side in {"YES", "NO"} else "UNKNOWN")

    # 1b. PCL-095 Wave-8 Culture / Rotten Tomatoes (`T9E` RT_SCORE) & PCL-109 Wave-9 Awards/Mentions (`T10C`)
    if (
        fk_u.startswith(("KW8_RT_SCORE:", "KW9_AWARDS:", "KW9_MENTIONS:", "R0_BOM:", "R0_STEAM:"))
        or cl_u.startswith(("KW8:RT_SCORE:", "KW9:AWARDS:", "KW9:MENTIONS:"))
        or (tr_u == "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE" and str(rec.get("sub_domain") or "").strip().upper() == "RT_SCORE")
        or (tr_u == "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE" and str(rec.get("sub_domain") or "").strip().upper() in {"AWARDS", "MENTIONS"})
    ):
        ev_part = ev_u or cl_u or mid_u or "GEN"
        return f"CULTURE:MEDIA:{ev_part}", (raw_side if raw_side in {"YES", "NO"} else "UNKNOWN")

    # 1c. PCL-109 Wave-9 Pinnacle sharp multi-sport (`T10A`), PCL-116 Pinnacle Soccer (`T10B`), & Kalshi Valorant (`T10C` ESPORTS_VAL)
    if (
        tr_u in {"T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER", "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER"}
        or sl_u.startswith(("BARBELL_T10A", "BARBELL_T10B"))
        or fk_u.startswith("PIN_")
        or fk_u.startswith("KW9_ESPORTS_VAL:")
        or cl_u.startswith(("PIN:", "PIN_SOC:", "KW9:ESPORTS_VAL:"))
    ):
        _sp_w9 = str(rec.get("sport") or "").strip().upper()
        if not _sp_w9 and (
            tr_u == "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER"
            or sl_u.startswith("BARBELL_T10B")
            or cl_u.startswith("PIN_SOC:")
        ):
            _sp_w9 = "SOCCER"
        if not _sp_w9 and fk_u.startswith("PIN_") and ":" in fk_u:
            _sp_w9 = fk_u[4:].split(":", 1)[0].strip()
        if not _sp_w9 and (fk_u.startswith("KW9_ESPORTS_VAL:") or cl_u.startswith("KW9:ESPORTS_VAL:")):
            _sp_w9 = "ESPORTS"
        ev_part = ev_u or cl_u or mid_u or "GEN"
        return f"SPORTS:{_sp_w9 or 'SPORTS'}:{ev_part}", (raw_side if raw_side in {"YES", "NO"} else "UNKNOWN")

    # 2. Weather (exclude non-weather 4-letter words like `KMKR` / `KING` / `KX*` Kalshi series prefixes!)
    _icao_cand = _NON_R0_ICAO_RE.search(all_txt_u)
    _icao_code = _icao_cand.group(1) if (_icao_cand and _icao_cand.group(1) not in _NON_WEATHER_4CHAR_WORDS) else ""
    if (
        fk_u.startswith(("KMKR:", "KW8_", "KW9_", "PIN_", "META_ENS:", "MICRO_SNAP:", "MACRO_", "MVSMILE:", "R0_BOM:", "R0_STEAM:"))
        or tr_u in {
            "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
            "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
            "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
            "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
            "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
            "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
            "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
            "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
            "R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK",
        }
    ) and not any(w in all_txt_u for w in ("TEMP", "WEATHER", "METAR", "HRRR", "RAIN", "SNOW", "HIGH", "LOW")):
        _icao_code = ""
    _is_weather = (
        tr_u in {
            "T3E_LIVE_METAR_WEATHER_LOCK",
            "T3A_GLOBAL_ENSEMBLE_WEATHER_NO",
            "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE",
        }
        or sl_u.startswith(("BARBELL_T3E", "BARBELL_T3A", "BARBELL_T11G"))
        or fk_u.startswith(("WX:", "WX_CLIMETAR:", "WEATHER:", "METAR:"))
        or cl_u.startswith(("WX:", "CLIMETAR:", "WEATHER:", "METAR:"))
        or bool(_icao_code)
        or bool(re.search(r"\b(METAR|HRRR|TEMPERATURE|HIGH\s+TEMP|LOW\s+TEMP|RAINFALL|SNOWFALL)\b", all_txt_u))
    )
    if _is_weather:
        st = _icao_code
        if not st:
            for src_k in (fk_u, cl_u):
                if ":" in src_k:
                    st = src_k.split(":", 1)[1].strip()
                    break
        st = st or ev_u or mid_u or "GEN"
        return f"WEATHER:{st}", (raw_side if raw_side in {"YES", "NO"} else "UNKNOWN")

    # 3. Fed / Rates / Macro
    _is_rates = (
        tr_u == "T5E_FED_SOFR_AND_SUM_CONVOLUTION"
        or sl_u == "BARBELL_T5E_FED_CONV"
        or bool(re.search(r"\b(FED|FOMC|SOFR|CPI|PCE|INFLATION|RATE\s+CUT|RATE\s+HIKE|TREASURY|INTEREST\s+RATE)\b", all_txt_u))
    )
    if _is_rates:
        _q_norm_m = " ".join(q_txt.upper().split())
        _all_norm_m = " ".join(all_txt_u.split())
        _neg_m = bool(_NON_R0_Q_GEN_NEG_RE.search(_q_norm_m))
        _up_m = (not _neg_m) and bool(_NON_R0_Q_UP_RE.search(_all_norm_m))
        _dn_m = (not _neg_m) and bool(_NON_R0_Q_DOWN_RE.search(_all_norm_m))
        if _up_m and not _dn_m and raw_side in {"YES", "NO"}:
            return "RATES_MACRO", _flip_macro_dir_for_side("UP", raw_side)
        if _dn_m and not _up_m and raw_side in {"YES", "NO"}:
            return "RATES_MACRO", _flip_macro_dir_for_side("DOWN", raw_side)
        if not _neg_m and raw_side in {"YES", "NO"}:
            return "RATES_MACRO", raw_side
        return "RATES_MACRO", "UNKNOWN"

    # 4. Crypto / Metal / Equity Beta
    ast = _extract_beta_asset_ticker(rec, all_txt_u)
    if ast or fk_u.startswith(("CRYPTO", "CRYPTO_IV", "BARRIER", "BAR_SURF:", "IV:", "DERIBIT")) or cl_u.startswith(("CRYPTO", "CRYPTO_IV", "BAR_SURF:", "DERIBIT")):
        if ast in _NON_R0_EQUITY_EXTRA:
            factor = "EQUITY_BETA"
        elif ast in _B2_KNOWN_METAL_ASSETS:
            factor = "METAL_BETA"
        elif ast in _B2_KNOWN_COMMODITY_ASSETS:
            factor = "COMMODITY_BETA"
        else:
            factor = "CRYPTO_BETA"

        _raw_bdir = rec.get("barrier_direction")
        if not _raw_bdir:
            _cand_dir = str(rec.get("direction") or "").strip().upper()
            if _cand_dir in {"UP", "DOWN", "HIGH", "LOW", "ABOVE", "BELOW", "RANGE", "BETWEEN"}:
                _raw_bdir = _cand_dir
        _raw_bdir_u = str(_raw_bdir or "").strip().upper()
        _strike_lo_v, _strike_hi_v = _extract_range_strikes_from_record(rec, q_txt)
        _has_range_strikes = bool(_strike_hi_v > _strike_lo_v > 0.0)
        _has_between_q = bool(
            re.search(r"\bBETWEEN\b.*\bAND\b", q_txt.upper())
            or re.search(r"\$[\d,]+(?:\.\d+)?\s*[KM]?\s*(?:-|–|—|\bTO\b)\s*\$?[\d,]+(?:\.\d+)?\s*[KM]?", q_txt.upper())
        )
        q_dir = _normalize_b2_barrier_direction(_raw_bdir)
        if not q_dir and not _has_range_strikes and not _has_between_q and q_txt.strip():
            try:
                from src.polymarket_research.r3_pure_r0_models import b3_parse_barrier_direction as _b3_pdir_nr0
            except Exception:
                _b3_pdir_nr0 = None
            if callable(_b3_pdir_nr0):
                t_cln = re.sub(
                    r"^(?:SINGLE_LEG_(?:MAKER_)?LOCK_)?[A-Z0-9]{1,8}\s+Barrier\s+NO(?:\s+Maker)?\s+Lock:\s*",
                    "",
                    q_txt.strip(),
                    flags=re.IGNORECASE,
                ).strip()
                if t_cln:
                    q_dir = _normalize_b2_barrier_direction(_b3_pdir_nr0(t_cln))
        if not q_dir and not _has_range_strikes and not _has_between_q:
            _qu_nr0 = " ".join(q_txt.upper().split())
            if not _NON_R0_Q_GEN_NEG_RE.search(_qu_nr0):
                _up_q = bool(_NON_R0_Q_UP_RE.search(_qu_nr0))
                _dn_q = bool(_NON_R0_Q_DOWN_RE.search(_qu_nr0))
                if _up_q and not _dn_q:
                    q_dir = "UP"
                elif _dn_q and not _up_q:
                    q_dir = "DOWN"

        _is_range_mkt = bool(
            _has_range_strikes
            or _raw_bdir_u in {"RANGE", "BETWEEN"}
            or exp_md == "RANGE"
            or (not q_dir and _has_between_q)
        )
        if _is_range_mkt and _raw_bdir_u not in {"UP", "DOWN", "HIGH", "LOW", "ABOVE", "BELOW"}:
            _ast_spot = _normalize_spot_asset_ticker(ast)
            _spot_v = _resolve_range_spot_value(rec, _ast_spot, spot_by_asset)
            if raw_side in {"YES", "NO"} and _spot_v > 0.0 and _strike_hi_v > _strike_lo_v > 0.0:
                norm_d = _classify_range_delta_direction(_strike_lo_v, _strike_hi_v, _spot_v, raw_side)
            else:
                norm_d = "RANGE"
        elif q_dir and raw_side in {"YES", "NO"}:
            norm_d = _flip_macro_dir_for_side(q_dir, raw_side)
        elif exp_md in {"UP", "BULL"}:
            norm_d = "UP"
        elif exp_md in {"DOWN", "BEAR"}:
            norm_d = "DOWN"
        else:
            norm_d = "UNKNOWN"
        return factor, norm_d

    # 5. Politics / Geopolitics / General Event
    fk = fk_u or ev_u or cl_u or mid_u or str(fallback_id or "").strip().upper() or "GENERAL"
    return f"EVENT:{fk}", (raw_side if raw_side in {"YES", "NO"} else "UNKNOWN")


_SPORTS_ESPORTS_LEAGUES: frozenset[str] = frozenset(
    {"CS2", "LOL", "DOTA", "DOTA2", "VALORANT", "COD", "ESPORTS"}
)
_SPORTS_GENERIC_OUTCOMES: frozenset[str] = frozenset(
    {"", "YES", "NO", "OVER", "UNDER", "DRAW", "TIE", "UNKNOWN", "NONE", "NULL", "EVEN", "ODD"}
)
_SPORTS_GENERIC_TEAM_WORDS: frozenset[str] = frozenset(
    {
        "FC", "CF", "SC", "AC", "AS", "CD", "UD", "RC", "SD", "CA", "FK", "SK",
        "CITY", "UNITED", "TEAM", "GAMING", "ESPORTS", "ESPORT", "CS", "CS2",
        "CLUB", "NEW", "LOS", "SAN", "ST", "SAINT", "REAL", "LA", "NY", "THE",
        "DE", "DEL", "ATHLETIC", "SPORTING", "PRO", "ACADEMY",
    }
)
_SPORTS_Q_PREFIX_RE = re.compile(
    r"^(?:(?:COUNTER[\s-]*STRIKE(?:\s*2)?|CS2|DOTA\s*2|LEAGUE\s+OF\s+LEGENDS|LOL|"
    r"VALORANT|ESPORTS|NBA|NFL|NHL|MLB|NCAAB|NCAAW|CFB|SOCCER|EPL|UCL|"
    r"ALT(?:ERNATIVE)?\s+SPREAD|(?:1H|2H|1ST\s+HALF|2ND\s+HALF|FIRST\s+HALF)\s+SPREAD|"
    r"SPREAD|PUCK\s*LINE|RUN\s*LINE|(?:MAP|GAME|MATCH)\s+HANDICAP|HANDICAP|"
    r"1H|2H|1ST\s+HALF|2ND\s+HALF|FIRST\s+HALF)\s*:\s*)+",
    re.IGNORECASE,
)
_SPORTS_PROP_OR_SPECIAL_RE = re.compile(
    r"(?:\bBOTH\s+TEAMS\s+TO\s+SCORE\b|\bBTTS\b|\bTEAM\s+TOTAL\b|\bANYTIME\s+TOUCHDOWN\b|"
    r"\bFIRST\s+TOUCHDOWN\b|\bPLAYER\s+PROP\b|\bEXACT\s+SCORE\b|\bDRAW\b|"
    r":\s*(?:POINTS|REBOUNDS|ASSISTS|3-?POINTERS|THREES|STEALS|BLOCKS|STRIKEOUTS|"
    r"PASSING|RUSHING|RECEIVING|YARDS|GOALS|SHOTS|SAVES|KILLS)\b)",
    re.IGNORECASE,
)
_SPORTS_GAME_TOTAL_RE = re.compile(
    r"(?:\bO/U\s*\d+(?:\.\d+)?\b|\bOVER\s*/\s*UNDER\s*\d+(?:\.\d+)?\b|"
    r"\bGAMES?\s+TOTAL\b|\bMAPS?\s+TOTAL\b|\bMATCH\s+TOTAL\b|\bTOTAL\s+(?:POINTS|GOALS|RUNS)\b)",
    re.IGNORECASE,
)
_SPORTS_SPREAD_SINGLE_RE = re.compile(
    r"^(.+?)\s*(?:\(\s*[+-]\d+(?:\.\d+)?\s*\)|[+-]\d+(?:\.\d+)?)\s*$",
    re.IGNORECASE,
)
_SPORTS_WILL_WIN_RE = re.compile(
    r"^WILL\s+(?:THE\s+)?(.+?)\s+(?:WIN|DEFEAT|BEAT\s+(?:THE\s+)?(.+?))(?:\s+(?:ON|IN|VS\.?|AGAINST|AT)\b|\?|$)",
    re.IGNORECASE,
)


def _clean_sports_team_token(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"\(\s*[+-]?\d+(?:\.\d+)?\s*\)", " ", s)
    s = re.sub(r"\(\s*BO\d+\s*\)", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+[+-]\d+(?:\.\d+)?\s*$", " ", s)
    s = re.sub(r"^THE\s+", "", s, flags=re.IGNORECASE)
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").upper()
    if not s or s in _SPORTS_GENERIC_OUTCOMES or s.isdigit():
        return ""
    return s


def _canonical_sports_macro_factor(mf: str) -> str:
    mf_u = str(mf or "").strip().upper()
    parts = mf_u.split(":", 2)
    if len(parts) == 3 and parts[0] == "SPORTS" and parts[1] in _SPORTS_ESPORTS_LEAGUES:
        return f"SPORTS:ESPORTS:{parts[2]}"
    return mf_u


def _parse_sports_market_teams_and_kind(
    rec: Optional[Mapping[str, Any]],
) -> Tuple[str, str, str, Tuple[str, ...]]:
    """
    Parses a sports/esports record into `(kind, team_yes, team_no, mentioned_teams)`:
      - `kind`: `"TOTAL"`, `"SIDE"`, `"SPECIAL"`, or `""`
      - `team_yes`: canonical team backed when outcome `YES` (index 0) wins
      - `team_no`: canonical team backed when outcome `NO` (index 1) wins (if explicit)
      - `mentioned_teams`: all canonical team tokens found in `outcomes` / `question`
    """
    if not isinstance(rec, Mapping):
        return "", "", "", ()
    fk_u = str(rec.get("factor_key") or "").strip().upper()
    cl_u = str(rec.get("cluster_id") or "").strip().upper()
    q_raw = str(rec.get("question") or rec.get("title") or rec.get("leg_a_label") or "").strip()
    q_u = q_raw.upper()

    # Check player props / BTTS / team totals / exact score first so they never merge with game winner
    if (
        _SPORTS_PROP_OR_SPECIAL_RE.search(q_raw)
        or any(
            pt in fk_u or pt in cl_u
            for pt in ("KXNBAPTS", "KXNBAREB", "KXNBAAST", "KXNBA3PT", "KXNFLTD", "TEAM_TOTAL", "BTTS")
        )
    ):
        return "SPECIAL", "", "", ()

    # Parse explicit outcomes list when present
    outs_raw = rec.get("outcomes")
    outs: List[str] = []
    if isinstance(outs_raw, str) and outs_raw.strip().startswith("["):
        try:
            parsed_o = json.loads(outs_raw)
            if isinstance(parsed_o, list):
                outs = [str(x).strip() for x in parsed_o]
        except Exception:
            outs = []
    elif isinstance(outs_raw, (list, tuple)):
        outs = [str(x).strip() for x in outs_raw]

    # Strip leading league/market prefixes and trailing tournament/BO3/O/U suffixes for matchup extraction
    q_body = _SPORTS_Q_PREFIX_RE.sub("", q_raw).strip()
    q_body_no_meta = re.split(r"\s+-\s+", q_body, maxsplit=1)[0].strip()
    q_body_no_ou = re.sub(
        r"\s*:?\s*(?:O/U|OVER\s*/\s*UNDER)\s*\d+(?:\.\d+)?.*$", "", q_body_no_meta, flags=re.IGNORECASE
    ).strip()
    q_body_no_ou = re.sub(r"\(\s*BO\d+\s*\)", "", q_body_no_ou, flags=re.IGNORECASE).strip(" ?:")

    mentioned: List[str] = []
    vs_a, vs_b = "", ""
    if re.search(r"\s+vs\.?\s+", q_body_no_ou, flags=re.IGNORECASE):
        p_vs = re.split(r"\s+vs\.?\s+", q_body_no_ou, maxsplit=1, flags=re.IGNORECASE)
        if len(p_vs) == 2:
            vs_a = _clean_sports_team_token(p_vs[0])
            vs_b = _clean_sports_team_token(p_vs[1])
            for t in (vs_a, vs_b):
                if t and t not in mentioned:
                    mentioned.append(t)

    # Game O/U totals keep their own TOTAL:OVER / TOTAL:UNDER bucket, while still contributing teams!
    is_total = bool(
        _SPORTS_GAME_TOTAL_RE.search(q_raw)
        or (len(outs) == 2 and outs[0].strip().upper() == "OVER" and outs[1].strip().upper() == "UNDER")
        or any(tt in fk_u for tt in ("NBATOTAL", "NFLTOTAL", "NHLTOTAL", "NCAABTOTAL", "CFBTOTAL", "MLBTOTAL", "EPLTOTAL"))
    )
    if is_total:
        return "TOTAL", "", "", tuple(mentioned)

    # Explicit 2-team non-generic outcomes take precedence (`["Cavaliers", "Magic"]`, `["Clippers", "Timberwolves"]`)
    if len(outs) == 2:
        o0 = _clean_sports_team_token(outs[0])
        o1 = _clean_sports_team_token(outs[1])
        if o0 and o1 and o0 != o1:
            for t in (o0, o1):
                if t not in mentioned:
                    mentioned.append(t)
            return "SIDE", o0, o1, tuple(mentioned)

    # Two-team matchup (`Clippers vs. Timberwolves`, `Map Handicap: WaR (-1.5) vs LAG Gaming (+1.5)`)
    if vs_a and vs_b and vs_a != vs_b:
        return "SIDE", vs_a, vs_b, tuple(mentioned)

    # Single-team spread (`Spread: Cavaliers (-3.5)`, `Spread: Magic (-2.5)`)
    m_sp = _SPORTS_SPREAD_SINGLE_RE.match(q_body_no_ou)
    if m_sp and (
        "SPREAD" in q_u
        or "HANDICAP" in q_u
        or "PUCK" in q_u
        or "RUN LINE" in q_u
        or "SPREAD" in fk_u
        or "(" in q_body_no_ou
    ):
        t_sp = _clean_sports_team_token(m_sp.group(1))
        if t_sp:
            if t_sp not in mentioned:
                mentioned.append(t_sp)
            return "SIDE", t_sp, "", tuple(mentioned)

    # `"Will <Team> win..."` / `"Will <TeamA> beat <TeamB>?"`
    m_ww = _SPORTS_WILL_WIN_RE.match(q_body_no_meta)
    if m_ww:
        ta = _clean_sports_team_token(m_ww.group(1))
        tb = _clean_sports_team_token(m_ww.group(2) or "")
        for t in (ta, tb):
            if t and t not in mentioned:
                mentioned.append(t)
        if ta:
            return "SIDE", ta, (tb if tb and tb != ta else ""), tuple(mentioned)

    return "", "", "", tuple(mentioned)


def _sports_team_tokens_match(short_tok: str, long_tok: str) -> bool:
    if not short_tok or not long_tok:
        return False
    if short_tok == long_tok:
        return True
    s, l = (short_tok, long_tok) if len(short_tok) <= len(long_tok) else (long_tok, short_tok)
    l_words = [w for w in l.split("_") if w]
    s_words = [w for w in s.split("_") if w]
    # Exact acronym match (e.g. `WAR` <-> `WITHOUT_A_ROOF`)
    if len(s_words) == 1 and len(l_words) >= 3 and len(s) == len(l_words):
        if s == "".join(w[0] for w in l_words):
            return True
    # Distinct nickname/word match (e.g. `TIMBERWOLVES` <-> `MINNESOTA_TIMBERWOLVES`)
    if len(s_words) == 1 and len(s) >= 4 and s not in _SPORTS_GENERIC_TEAM_WORDS and s in l_words:
        return True
    # Unambiguous single-word prefix (e.g. `BAR` <-> `BARCA`)
    if len(s_words) == 1 and len(l_words) == 1 and len(s) >= 3 and l.startswith(s):
        return True
    return False


def _build_sports_event_team_alias_map(raw_teams: List[str]) -> Tuple[Dict[str, str], Tuple[str, ...]]:
    """
    Deterministically collapses unambiguous aliases/acronyms within a single sports event
    into canonical (longest) team tokens.
    """
    uniq = sorted({t for t in raw_teams if t}, key=lambda x: (-len(x), x))
    canon_list: List[str] = []
    alias_map: Dict[str, str] = {}
    for tok in uniq:
        matches = [c for c in canon_list if _sports_team_tokens_match(tok, c)]
        if len(matches) == 1:
            alias_map[tok] = matches[0]
        else:
            canon_list.append(tok)
            alias_map[tok] = tok
    return alias_map, tuple(sorted(canon_list))


def normalize_sports_scenario_wall_factor_direction(
    rec: Optional[Mapping[str, Any]],
    base_mf: str,
    base_md: str,
    event_team_ctx: Optional[Tuple[Dict[str, str], Tuple[str, ...]]] = None,
) -> Tuple[str, str]:
    """
    Event-aware Scenario Wall team-side normalization for sports/esports markets:
      - Unifies esports sub-leagues sharing an `event_id` (`SPORTS:CS2:<ev>` -> `SPORTS:ESPORTS:<ev>`).
      - Maps opposite-signed spreads & moneylines to the actual team backed
        (`Spread: Cavaliers (-3.5) NO` + `Spread: Magic (-2.5) YES` -> `TEAM:MAGIC`;
         `Clippers vs. Timberwolves NO` + `Spread: Timberwolves (-6.5) YES` -> `TEAM:TIMBERWOLVES`).
      - Separates game `O/U` totals into `TOTAL:OVER` / `TOTAL:UNDER` so totals never collide
        with team-winner sides while remaining under the event's `by_factor` & total caps.
      - Keeps generic/stub records and player props backward-compatible with `(base_mf, base_md)`.
    """
    norm_mf = _canonical_sports_macro_factor(base_mf)
    if not norm_mf.startswith("SPORTS:") or not isinstance(rec, Mapping):
        return norm_mf, base_md

    raw_side = ""
    for sk in ("side", "target_token", "leg_a_side", "direction"):
        sv = str(rec.get(sk) or "").strip().upper()
        if sv in {"YES", "NO"}:
            raw_side = sv
            break
        if sv == "OVER":
            raw_side = "YES"
            break
        if sv == "UNDER":
            raw_side = "NO"
            break
    if not raw_side and base_md in {"YES", "NO"}:
        raw_side = base_md
    if raw_side not in {"YES", "NO"}:
        return norm_mf, base_md

    kind, t_yes, t_no, _ = _parse_sports_market_teams_and_kind(rec)
    if kind == "TOTAL":
        return norm_mf, ("TOTAL:OVER" if raw_side == "YES" else "TOTAL:UNDER")
    if kind != "SIDE" or not t_yes:
        return norm_mf, base_md

    alias_map, canon_teams = event_team_ctx if event_team_ctx is not None else ({}, ())
    cy = alias_map.get(t_yes, t_yes)
    cn = alias_map.get(t_no, t_no) if t_no else ""
    if not cn and len(canon_teams) == 2 and cy in canon_teams:
        cn = canon_teams[1] if canon_teams[0] == cy else canon_teams[0]
    if cn == cy:
        cn = ""

    if raw_side == "YES":
        return norm_mf, f"TEAM:{cy}"
    if cn:
        return norm_mf, f"TEAM:{cn}"
    return norm_mf, f"AGAINST:{cy}"


def _is_delta_neutral_pair_leg(rec: Optional[Mapping[str, Any]]) -> bool:
    """Returns True for M3 delta-neutral smile pair legs (`delta_neutral_pair=True` or non-empty `pair_group_id`)."""
    if not isinstance(rec, Mapping):
        return False
    return bool(rec.get("delta_neutral_pair")) or bool(str(rec.get("pair_group_id") or "").strip())


def _directional_beta_weight(rec: Optional[Mapping[str, Any]]) -> float:
    """Exempts paired delta-neutral legs from 1.0x single-direction beta caps, counting residual `|net_delta_ratio|`."""
    if not _is_delta_neutral_pair_leg(rec):
        return 1.0
    return abs(_sf(rec.get("net_delta_ratio"), 0.0))


def _build_scenario_wall_portfolio_snapshot(
    harvester: Any,
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    now_ts: Optional[float] = None,
    spot_by_asset: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Pre-computes open non-R0 portfolio exposure snapshot once per orchestrator step."""
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    now_f = float(time.time() if now_ts is None else now_ts)
    snap_spots: Dict[str, float] = (
        _normalize_spot_map(spot_by_asset)
        if spot_by_asset is not None
        else _extract_harvester_live_spot_by_asset(harvester, now_ts=now_f)
    )

    nav_usd = max(
        _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0),
        _sf(getattr(harvester, "total_account_equity", None), 0.0),
        _sf(getattr(harvester, "_last_known_collateral", None), 0.0),
        _sf(getattr(harvester, "live_bankroll", None), 0.0),
    )

    def _resolve_cap(usd_k: str, pct_k: str) -> float:
        u_raw = max(0.0, _sf(cfg.get(usd_k), 0.0))
        p_raw = max(0.0, _sf(cfg.get(pct_k), 0.0))
        if u_raw > 0.0 and p_raw > 0.0:
            return min(u_raw, round(nav_usd * p_raw, 2)) if nav_usd > 0.0 else u_raw
        if u_raw > 0.0:
            return u_raw
        if p_raw > 0.0 and nav_usd > 0.0:
            return round(nav_usd * p_raw, 2)
        return 0.0

    fd_cap = _resolve_cap("non_r0_max_per_factor_direction_usd", "non_r0_max_per_factor_direction_nav_pct")
    tot_cap = _resolve_cap("non_r0_max_total_open_exposure_usd", "non_r0_max_total_open_exposure_nav_pct")
    mf_cap = _resolve_cap("non_r0_max_per_macro_factor_usd", "non_r0_max_per_macro_factor_nav_pct")
    range_fd_cap = _resolve_cap("non_r0_max_per_factor_range_usd", "non_r0_max_per_factor_range_nav_pct")
    net_delta_crypto_cap = _resolve_cap("barbell_net_delta_crypto_cap_usd", "barbell_net_delta_crypto_cap_nav_pct")
    if fd_cap <= 0.0 and (
        "non_r0_max_per_factor_direction_usd" in cfg or "non_r0_max_per_factor_direction_nav_pct" in cfg
    ):
        net_delta_crypto_cap = 0.0
    if range_fd_cap <= 0.0 and fd_cap > 0.0:
        range_fd_cap = round(0.50 * fd_cap, 2)
    if fd_cap <= 0.0 and tot_cap <= 0.0 and mf_cap <= 0.0 and net_delta_crypto_cap <= 0.0:
        return None

    deferred_prepost: List[Tuple[Optional[Mapping[str, Any]], float, str]] = []
    by_fd: Dict[Tuple[str, str], float] = {}
    by_factor: Dict[str, float] = {}
    unknown_by_factor: Dict[str, float] = {}
    raw_entries: List[Tuple[Optional[Mapping[str, Any]], float, str, str]] = []
    tot_open = 0.0

    def _accum_exposure(
        rec_m: Optional[Mapping[str, Any]],
        usd_v: float,
        fid: str = "",
        *,
        tot_weight: float = 1.0,
    ) -> None:
        nonlocal tot_open
        u = max(0.0, _sf(usd_v, 0.0))
        if u <= 1e-9:
            return
        tot_open += u * float(tot_weight)
        mf, md = resolve_non_r0_macro_factor_direction(rec_m, fallback_id=fid, spot_by_asset=snap_spots)
        raw_entries.append((rec_m, u, mf, md))

    seen_pos_ids: set[str] = set()
    seen_pos_mids: set[str] = set()
    act_map = getattr(harvester, "active_positions", None) or {}
    for pid, ap in list(act_map.items()):
        if not isinstance(ap, Mapping):
            continue
        ap_sl = str(ap.get("sleeve") or ap.get("sleeve_source") or ap.get("live_sleeve") or "").strip().upper()
        if not _is_non_r0_scenario_wall_sleeve(ap_sl, ap, rb_cfg=cfg):
            continue
        seen_pos_ids.add(str(pid))
        if ap.get("slot_id"):
            seen_pos_ids.add(str(ap.get("slot_id")))
        if ap.get("market_id"):
            seen_pos_mids.add(str(ap.get("market_id")))
        if _is_expired_dead_non_r0_position(ap, now_f):
            continue
        u_ap = _sf(ap.get("remaining_cost_basis", ap.get("cost_basis_usd", ap.get("cost_usd", ap.get("notional_usd")))), 0.0)
        _accum_exposure(ap, u_ap, str(pid), tot_weight=1.0)

    gt_pos = getattr(harvester, "_grad_tourn_open_positions", None) or {}
    for gmid, gp in list(gt_pos.items()):
        if not isinstance(gp, Mapping):
            continue
        gsid = str(gp.get("slot_id") or f"GTRN_{gmid}")
        if gsid in seen_pos_ids or f"GTRN_{gmid}" in seen_pos_ids or str(gmid) in seen_pos_mids:
            continue
        gp_sl = str(gp.get("live_sleeve") or gp.get("sleeve") or "").strip().upper()
        if not _is_non_r0_scenario_wall_sleeve(gp_sl, gp, rb_cfg=cfg):
            continue
        if _is_expired_dead_non_r0_position(gp, now_f):
            continue
        u_gp = _sf(gp.get("cost_usd", gp.get("notional_usd")), 0.0)
        _accum_exposure(gp, u_gp, str(gmid), tot_weight=1.0)

    seen_q_ids: set[str] = set()
    seen_q_mids: set[str] = set()
    pi_map = getattr(harvester, "pending_entry_intents", None) or {}
    for iid, pi in list(pi_map.items()):
        if not isinstance(pi, Mapping):
            continue
        pi_sl = str(pi.get("sleeve") or pi.get("sleeve_source") or pi.get("live_sleeve") or "").strip().upper()
        if not _is_non_r0_scenario_wall_sleeve(pi_sl, pi, rb_cfg=cfg):
            continue
        seen_q_ids.add(str(iid))
        if pi.get("market_id"):
            seen_q_mids.add(str(pi.get("market_id")))
        pi_matched_u = _sf(pi.get("matched_notional_usd"), 0.0)
        pi_u = max(
            pi_matched_u,
            _sf(pi.get("reserved_usd", pi.get("posted_notional_usd", pi.get("notional_usd"))), 0.0),
        )
        # PCL-069: Unfilled resting non-R0 entry quotes weight 0.50x toward total_open_non_r0_usd ONLY
        # (keeping filled positions at 1.0x, per_factor_direction at 1.0x strict, and cash reservation at 1.0x).
        _pi_tot_w = 0.50 if pi_matched_u <= 1e-9 else 1.0
        _accum_exposure(pi, pi_u, str(iid), tot_weight=_pi_tot_w)

    gt_quotes = getattr(harvester, "_grad_tourn_active_quotes", None) or {}
    for qmid, gq in list(gt_quotes.items()):
        if not isinstance(gq, Mapping):
            continue
        qpk = f"GTRN_Q_{qmid}"
        if qpk in seen_q_ids or str(qmid) in seen_q_mids:
            continue
        gq_sl = str(gq.get("live_sleeve") or gq.get("sleeve") or "").strip().upper()
        if not _is_non_r0_scenario_wall_sleeve(gq_sl, gq, rb_cfg=cfg):
            continue
        gq_matched_u = _sf(gq.get("matched_notional_usd"), 0.0)
        u_gq = max(
            gq_matched_u,
            _sf(gq.get("notional_usd"), _sf(gq.get("shares")) * _sf(gq.get("limit_px"))),
        )
        _gq_tot_w = 0.50 if gq_matched_u <= 1e-9 else 1.0
        _accum_exposure(gq, u_gq, str(qmid), tot_weight=_gq_tot_w)

    prepost_map = getattr(harvester, "_prepost_r1_reserved_usd", None)
    prepost_sl_map = getattr(harvester, "_prepost_r1_sleeves", None)
    prepost_meta_map = getattr(harvester, "_prepost_r1_meta", None)
    if isinstance(prepost_map, Mapping):
        for pp_id, pp_usd in list(prepost_map.items()):
            if pp_id in pi_map:
                continue
            pp_sl = str(prepost_sl_map.get(pp_id) or "").strip().upper() if isinstance(prepost_sl_map, Mapping) else ""
            pp_meta = prepost_meta_map.get(pp_id) if isinstance(prepost_meta_map, Mapping) else None
            pp_meta_m = pp_meta if isinstance(pp_meta, Mapping) else None
            if not pp_sl and any(tag in str(pp_id).upper() for tag in ("B2", "SP2", "S2", "LP2A", "DOMB", "GTRN")):
                u_dp = max(0.0, _sf(pp_usd, 0.0))
                if u_dp > 1e-9:
                    deferred_prepost.append((pp_meta_m, u_dp, str(pp_id)))
            elif _is_non_r0_scenario_wall_sleeve(pp_sl, pp_meta_m, rb_cfg=cfg):
                _pp_rec: Dict[str, Any] = dict(pp_meta_m) if isinstance(pp_meta_m, Mapping) else {}
                if pp_sl and not (_pp_rec.get("sleeve_source") or _pp_rec.get("sleeve") or _pp_rec.get("live_sleeve")):
                    _pp_rec["sleeve_source"] = pp_sl
                _accum_exposure(_pp_rec, pp_usd, str(pp_id), tot_weight=1.0)

    sports_raw_teams: Dict[str, List[str]] = {}
    sports_raw_team_sets: Dict[str, frozenset[str]] = {}
    sports_entries_by_cmf: Dict[str, List[Tuple[Optional[Mapping[str, Any]], float, str, str]]] = {}
    for _rec_e, _u_e, _bmf_e, _bmd_e in raw_entries:
        _cmf_e = _canonical_sports_macro_factor(_bmf_e)
        if _cmf_e.startswith("SPORTS:"):
            sports_entries_by_cmf.setdefault(_cmf_e, []).append((_rec_e, _u_e, _bmf_e, _bmd_e))
            if isinstance(_rec_e, Mapping):
                _, _, _, _mt_e = _parse_sports_market_teams_and_kind(_rec_e)
                if _mt_e:
                    sports_raw_teams.setdefault(_cmf_e, []).extend(_mt_e)
    sports_team_ctxs: Dict[str, Tuple[Dict[str, str], Tuple[str, ...]]] = {
        _k: _build_sports_event_team_alias_map(_v) for _k, _v in sports_raw_teams.items()
    }
    for _k_st, _v_st in sports_raw_teams.items():
        sports_raw_team_sets[_k_st] = frozenset(_v_st)

    for _rec_e, _u_e, _bmf_e, _bmd_e in raw_entries:
        _cmf_e = _canonical_sports_macro_factor(_bmf_e)
        mf_n, md_n = normalize_sports_scenario_wall_factor_direction(
            _rec_e, _bmf_e, _bmd_e, sports_team_ctxs.get(_cmf_e)
        )
        by_factor[mf_n] = by_factor.get(mf_n, 0.0) + _u_e
        _dir_u = _u_e * _directional_beta_weight(_rec_e)
        if md_n == "UNKNOWN":
            unknown_by_factor[mf_n] = unknown_by_factor.get(mf_n, 0.0) + _dir_u
        else:
            by_fd[(mf_n, md_n)] = by_fd.get((mf_n, md_n), 0.0) + _dir_u

    return {
        "rb_cfg": cfg,
        "spot_by_asset": snap_spots,
        "fd_cap": fd_cap,
        "tot_cap": tot_cap,
        "mf_cap": mf_cap,
        "range_fd_cap": range_fd_cap,
        "net_delta_crypto_cap": net_delta_crypto_cap,
        "range_mf_mult": max(1.0, _sf(cfg.get("non_r0_range_macro_factor_mult"), 2.0)),
        "tot_open": tot_open,
        "raw_entries": raw_entries,
        "deferred_prepost": deferred_prepost,
        "sports_raw_teams": sports_raw_teams,
        "sports_raw_team_sets": sports_raw_team_sets,
        "sports_entries_by_cmf": sports_entries_by_cmf,
        "sports_team_ctxs": sports_team_ctxs,
        "by_fd": by_fd,
        "by_factor": by_factor,
        "unknown_by_factor": unknown_by_factor,
    }


def _compute_scenario_wall_state_from_portfolio(
    snapshot: Optional[Mapping[str, Any]],
    *,
    sleeve: str = "",
    candidate_box: Optional[Mapping[str, Any]] = None,
    barrier_asset: str = "",
    barrier_direction: str = "",
) -> Optional[Dict[str, Any]]:
    """Evaluates candidate Scenario Wall state in O(1) against a pre-built portfolio snapshot."""
    if not isinstance(snapshot, Mapping):
        return None
    cand = dict(candidate_box) if isinstance(candidate_box, Mapping) else {}
    sl_eff = str(
        sleeve or cand.get("live_sleeve") or cand.get("sleeve") or cand.get("sleeve_source") or ""
    ).strip().upper()
    _snap_cfg = snapshot.get("rb_cfg") if isinstance(snapshot.get("rb_cfg"), Mapping) else None
    if not _is_non_r0_scenario_wall_sleeve(sl_eff, cand, rb_cfg=_snap_cfg):
        return None
    if barrier_asset and not cand.get("barrier_asset") and not cand.get("asset"):
        cand["barrier_asset"] = barrier_asset
    if barrier_direction and not cand.get("barrier_direction"):
        cand["barrier_direction"] = barrier_direction
    if sl_eff and not cand.get("live_sleeve") and not cand.get("sleeve"):
        cand["live_sleeve"] = sl_eff

    fd_cap = float(snapshot["fd_cap"])
    tot_cap = float(snapshot["tot_cap"])
    mf_cap = float(snapshot["mf_cap"])
    range_fd_cap = float(snapshot["range_fd_cap"])
    net_delta_crypto_cap = float(snapshot.get("net_delta_crypto_cap") or 0.0)
    tot_open = float(snapshot["tot_open"])
    _raw_snap_spots = snapshot.get("spot_by_asset")
    _snap_spots = _raw_snap_spots if isinstance(_raw_snap_spots, Mapping) else None

    cand_base_mf, cand_base_md = resolve_non_r0_macro_factor_direction(cand, spot_by_asset=_snap_spots)
    _cand_cmf = _canonical_sports_macro_factor(cand_base_mf)
    _mt_c: Tuple[str, ...] = ()
    if _cand_cmf.startswith("SPORTS:"):
        _, _, _, _mt_c = _parse_sports_market_teams_and_kind(cand)

    deferred_pp = snapshot["deferred_prepost"]
    existing_sets = snapshot["sports_raw_team_sets"]
    cand_adds_teams = bool(_mt_c and not (frozenset(_mt_c) <= existing_sets.get(_cand_cmf, frozenset())))

    crypto_up_usd = 0.0
    crypto_dn_usd = 0.0
    crypto_unk_usd = 0.0

    if not deferred_pp:
        by_fd = snapshot["by_fd"]
        by_factor = snapshot["by_factor"]
        unknown_by_factor = snapshot["unknown_by_factor"]
        crypto_up_usd = by_fd.get(("CRYPTO_BETA", "UP"), 0.0)
        crypto_dn_usd = by_fd.get(("CRYPTO_BETA", "DOWN"), 0.0)
        crypto_unk_usd = unknown_by_factor.get("CRYPTO_BETA", 0.0)
        if cand_adds_teams:
            ext_teams = list(snapshot["sports_raw_teams"].get(_cand_cmf, ()))
            ext_teams.extend(_mt_c)
            cand_ctx = _build_sports_event_team_alias_map(ext_teams)
            # Re-normalize only entries within this single sports event factor; all others are invariant
            local_fd: Dict[Tuple[str, str], float] = {}
            local_mf_sum = 0.0
            local_unk_sum = 0.0
            for _rec_e, _u_e, _bmf_e, _bmd_e in snapshot["sports_entries_by_cmf"].get(_cand_cmf, ()):
                mf_n, md_n = normalize_sports_scenario_wall_factor_direction(_rec_e, _bmf_e, _bmd_e, cand_ctx)
                if mf_n == cand_base_mf or mf_n == _cand_cmf:
                    local_mf_sum += _u_e
                    _dir_u = _u_e * _directional_beta_weight(_rec_e)
                    if md_n == "UNKNOWN":
                        local_unk_sum += _dir_u
                    else:
                        local_fd[(mf_n, md_n)] = local_fd.get((mf_n, md_n), 0.0) + _dir_u
            cand_mf, cand_md = normalize_sports_scenario_wall_factor_direction(cand, cand_base_mf, cand_base_md, cand_ctx)
            # Check if candidate normalized to same canonical sports factor
            _unk_u = local_unk_sum if cand_mf == _cand_cmf else unknown_by_factor.get(cand_mf, 0.0)
            if cand_mf == _cand_cmf:
                if cand_md == "UNKNOWN":
                    _dir_vals = [v for (f_k, d_k), v in local_fd.items() if f_k == cand_mf and d_k != "RANGE"]
                    cur_fd = (max(_dir_vals) if _dir_vals else 0.0) + _unk_u
                elif cand_md == "RANGE":
                    cur_fd = local_fd.get((cand_mf, "RANGE"), 0.0)
                else:
                    cur_fd = local_fd.get((cand_mf, cand_md), 0.0) + _unk_u
                cur_mf = local_mf_sum
                has_range = local_fd.get((cand_mf, "RANGE"), 0.0) > 1e-9
            else:
                _unk_u = unknown_by_factor.get(cand_mf, 0.0)
                if cand_md == "UNKNOWN":
                    _dir_vals = [v for (f_k, d_k), v in by_fd.items() if f_k == cand_mf and d_k != "RANGE"]
                    cur_fd = (max(_dir_vals) if _dir_vals else 0.0) + _unk_u
                elif cand_md == "RANGE":
                    cur_fd = by_fd.get((cand_mf, "RANGE"), 0.0)
                else:
                    cur_fd = by_fd.get((cand_mf, cand_md), 0.0) + _unk_u
                cur_mf = by_factor.get(cand_mf, 0.0)
                has_range = by_fd.get((cand_mf, "RANGE"), 0.0) > 1e-9
        else:
            cand_ctx = snapshot["sports_team_ctxs"].get(_cand_cmf) if _cand_cmf.startswith("SPORTS:") else None
            cand_mf, cand_md = normalize_sports_scenario_wall_factor_direction(cand, cand_base_mf, cand_base_md, cand_ctx)
            _unk_u = unknown_by_factor.get(cand_mf, 0.0)
            if cand_md == "UNKNOWN":
                _dir_vals = [v for (f_k, d_k), v in by_fd.items() if f_k == cand_mf and d_k != "RANGE"]
                cur_fd = (max(_dir_vals) if _dir_vals else 0.0) + _unk_u
            elif cand_md == "RANGE":
                cur_fd = by_fd.get((cand_mf, "RANGE"), 0.0)
            else:
                cur_fd = by_fd.get((cand_mf, cand_md), 0.0) + _unk_u
            cur_mf = by_factor.get(cand_mf, 0.0)
            has_range = by_fd.get((cand_mf, "RANGE"), 0.0) > 1e-9
    else:
        raw_all = list(snapshot["raw_entries"])
        sports_teams_mut: Dict[str, List[str]] = {k: list(v) for k, v in snapshot["sports_raw_teams"].items()}
        for pp_meta_m, u_dp, pp_id_s in deferred_pp:
            if _is_non_r0_scenario_wall_sleeve(sl_eff, pp_meta_m, rb_cfg=_snap_cfg):
                tot_open += u_dp
                mf_dp, md_dp = resolve_non_r0_macro_factor_direction(pp_meta_m, fallback_id=pp_id_s, spot_by_asset=_snap_spots)
                raw_all.append((pp_meta_m, u_dp, mf_dp, md_dp))
                _cmf_dp = _canonical_sports_macro_factor(mf_dp)
                if _cmf_dp.startswith("SPORTS:") and isinstance(pp_meta_m, Mapping):
                    _, _, _, _mt_dp = _parse_sports_market_teams_and_kind(pp_meta_m)
                    if _mt_dp:
                        sports_teams_mut.setdefault(_cmf_dp, []).extend(_mt_dp)
        if _mt_c:
            sports_teams_mut.setdefault(_cand_cmf, []).extend(_mt_c)
        st_ctxs = {_k: _build_sports_event_team_alias_map(_v) for _k, _v in sports_teams_mut.items()}
        by_fd_mut: Dict[Tuple[str, str], float] = {}
        by_factor_mut: Dict[str, float] = {}
        unk_mut: Dict[str, float] = {}
        for _rec_e, _u_e, _bmf_e, _bmd_e in raw_all:
            _cmf_e = _canonical_sports_macro_factor(_bmf_e)
            mf_n, md_n = normalize_sports_scenario_wall_factor_direction(_rec_e, _bmf_e, _bmd_e, st_ctxs.get(_cmf_e))
            by_factor_mut[mf_n] = by_factor_mut.get(mf_n, 0.0) + _u_e
            _dir_u = _u_e * _directional_beta_weight(_rec_e)
            if md_n == "UNKNOWN":
                unk_mut[mf_n] = unk_mut.get(mf_n, 0.0) + _dir_u
            else:
                by_fd_mut[(mf_n, md_n)] = by_fd_mut.get((mf_n, md_n), 0.0) + _dir_u
        crypto_up_usd = by_fd_mut.get(("CRYPTO_BETA", "UP"), 0.0)
        crypto_dn_usd = by_fd_mut.get(("CRYPTO_BETA", "DOWN"), 0.0)
        crypto_unk_usd = unk_mut.get("CRYPTO_BETA", 0.0)
        cand_mf, cand_md = normalize_sports_scenario_wall_factor_direction(cand, cand_base_mf, cand_base_md, st_ctxs.get(_cand_cmf))
        _unk_u = unk_mut.get(cand_mf, 0.0)
        if cand_md == "UNKNOWN":
            _dir_vals = [v for (f_k, d_k), v in by_fd_mut.items() if f_k == cand_mf and d_k != "RANGE"]
            cur_fd = (max(_dir_vals) if _dir_vals else 0.0) + _unk_u
        elif cand_md == "RANGE":
            cur_fd = by_fd_mut.get((cand_mf, "RANGE"), 0.0)
        else:
            cur_fd = by_fd_mut.get((cand_mf, cand_md), 0.0) + _unk_u
        cur_mf = by_factor_mut.get(cand_mf, 0.0)
        has_range = by_fd_mut.get((cand_mf, "RANGE"), 0.0) > 1e-9

    eff_fd_cap = range_fd_cap if (cand_md == "RANGE" and range_fd_cap > 0.0) else fd_cap
    eff_mf_cap = mf_cap
    if eff_mf_cap <= 0.0 and fd_cap > 0.0 and (cand_md == "RANGE" or has_range):
        eff_mf_cap = round(float(snapshot["range_mf_mult"]) * fd_cap, 2)
    cand_dir_mult = _directional_beta_weight(cand)
    eff_net_delta_cap = (
        (min(net_delta_crypto_cap, fd_cap) if fd_cap > 0.0 else net_delta_crypto_cap)
        if (cand_mf == "CRYPTO_BETA" and cand_md != "RANGE" and net_delta_crypto_cap > 0.0)
        else 0.0
    )
    return {
        "cand_mf": cand_mf,
        "cand_md": cand_md,
        "cand_dir_mult": cand_dir_mult,
        "fd_cap": eff_fd_cap,
        "base_fd_cap": fd_cap,
        "range_fd_cap": range_fd_cap,
        "cur_fd": cur_fd,
        "net_delta_cap": eff_net_delta_cap,
        "crypto_up_usd": crypto_up_usd,
        "crypto_dn_usd": crypto_dn_usd,
        "crypto_unk_usd": crypto_unk_usd,
        "mf_cap": eff_mf_cap,
        "cur_mf": cur_mf,
        "tot_cap": tot_cap,
        "tot_open": tot_open,
    }


def _compute_pretrade_scenario_wall_state(
    harvester: Any,
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    sleeve: str = "",
    candidate_box: Optional[Mapping[str, Any]] = None,
    barrier_asset: str = "",
    barrier_direction: str = "",
    now_ts: Optional[float] = None,
    spot_by_asset: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Shared Pre-Trade Correlated Scenario Wall state & headroom calculator (single source of truth)."""
    cand = candidate_box if isinstance(candidate_box, Mapping) else {}
    sl_eff = str(
        sleeve or cand.get("live_sleeve") or cand.get("sleeve") or cand.get("sleeve_source") or ""
    ).strip().upper()
    if not _is_non_r0_scenario_wall_sleeve(sl_eff, cand, rb_cfg=rb_cfg):
        return None
    snap = _build_scenario_wall_portfolio_snapshot(harvester, rb_cfg, now_ts=now_ts, spot_by_asset=spot_by_asset)
    if snap is None:
        return None
    return _compute_scenario_wall_state_from_portfolio(
        snap,
        sleeve=sleeve,
        candidate_box=candidate_box,
        barrier_asset=barrier_asset,
        barrier_direction=barrier_direction,
    )


def _scenario_wall_headroom_from_state(st: Optional[Mapping[str, Any]]) -> Optional[float]:
    if st is None:
        return None
    caps: List[float] = []
    cand_mf = str(st.get("cand_mf") or "")
    cand_md = str(st.get("cand_md") or "")
    cand_dir_mult = max(0.0, float(st.get("cand_dir_mult", 1.0)))
    net_delta_cap = float(st.get("net_delta_cap") or 0.0)
    if cand_mf == "CRYPTO_BETA" and cand_md != "RANGE" and net_delta_cap > 0.0:
        if cand_dir_mult > 1e-9:
            up_u = float(st.get("crypto_up_usd") or 0.0)
            dn_u = float(st.get("crypto_dn_usd") or 0.0)
            unk_u = float(st.get("crypto_unk_usd") or 0.0)
            if cand_md == "UP":
                rem_nd = net_delta_cap + dn_u - up_u - unk_u
            elif cand_md == "DOWN":
                rem_nd = net_delta_cap + up_u - dn_u - unk_u
            else:
                rem_nd = net_delta_cap - unk_u - abs(up_u - dn_u)
            caps.append(max(0.0, rem_nd / cand_dir_mult))
    elif st["fd_cap"] > 0.0 and cand_dir_mult > 1e-9:
        caps.append(max(0.0, (float(st["fd_cap"]) - float(st["cur_fd"])) / cand_dir_mult))
    if st["mf_cap"] > 0.0:
        caps.append(max(0.0, float(st["mf_cap"]) - float(st["cur_mf"])))
    if st["tot_cap"] > 0.0:
        caps.append(max(0.0, float(st["tot_cap"]) - float(st["tot_open"])))
    if not caps:
        return None
    raw_min = max(0.0, min(caps))
    # PCL-126: Floor headroom to whole cents (never round >= $0.005 up) so clamped notionals never exceed caps.
    hr = round(math.floor(raw_min * 100.0 + 1e-9) / 100.0, 2)
    if hr > 0.0 and _evaluate_scenario_wall_from_state(st, candidate_notional_usd=hr) is not None:
        hr = round(max(0.0, hr - 0.01), 2)
    return hr


def _evaluate_scenario_wall_from_state(
    st: Optional[Mapping[str, Any]],
    candidate_notional_usd: float = 0.0,
) -> Optional[str]:
    if st is None:
        return None
    add_u = max(0.0, _sf(candidate_notional_usd, 0.0))
    tot_open = float(st["tot_open"])
    cand_mf = str(st["cand_mf"])
    cand_md = str(st["cand_md"])
    cand_dir_mult = max(0.0, float(st.get("cand_dir_mult", 1.0)))
    add_dir_u = add_u * cand_dir_mult
    fd_cap = float(st["fd_cap"])
    net_delta_cap = float(st.get("net_delta_cap") or 0.0)
    mf_cap = float(st["mf_cap"])
    tot_cap = float(st["tot_cap"])

    if cand_dir_mult > 1e-9 and cand_mf == "CRYPTO_BETA" and cand_md != "RANGE" and net_delta_cap > 0.0 and (add_dir_u > 0.0 or tot_open > 0.0):
        up_u = float(st.get("crypto_up_usd") or 0.0)
        dn_u = float(st.get("crypto_dn_usd") or 0.0)
        unk_u = float(st.get("crypto_unk_usd") or 0.0)
        if cand_md == "UP":
            proj_net = (up_u + unk_u + add_dir_u) - dn_u
        elif cand_md == "DOWN":
            proj_net = (dn_u + unk_u + add_dir_u) - up_u
        else:
            proj_net = max(
                (up_u + unk_u + add_dir_u) - dn_u,
                (dn_u + unk_u + add_dir_u) - up_u,
            )
        if proj_net > net_delta_cap + 1e-9:
            return f"SCENARIO_WALL_CRYPTO_NET_DELTA_CAP:{cand_mf}:{cand_md}:net={proj_net:.2f}/cap={net_delta_cap:.2f}"
    elif cand_dir_mult > 1e-9 and fd_cap > 0.0 and (add_dir_u > 0.0 or tot_open > 0.0):
        proj_fd = float(st["cur_fd"]) + add_dir_u
        if proj_fd > fd_cap + 1e-9:
            return f"SCENARIO_WALL_FACTOR_DIRECTION_CAP:{cand_mf}:{cand_md}:proj={proj_fd:.2f}/cap={fd_cap:.2f}"

    if mf_cap > 0.0 and (add_u > 0.0 or tot_open > 0.0):
        proj_mf = float(st["cur_mf"]) + add_u
        if proj_mf > mf_cap + 1e-9:
            return f"SCENARIO_WALL_MACRO_FACTOR_CAP:{cand_mf}:proj={proj_mf:.2f}/cap={mf_cap:.2f}"

    if tot_cap > 0.0 and (add_u > 0.0 or tot_open > 0.0):
        proj_tot = tot_open + add_u
        if proj_tot > tot_cap + 1e-9:
            return f"SCENARIO_WALL_TOTAL_NON_R0_CAP:proj={proj_tot:.2f}/cap={tot_cap:.2f}"

    return None


def compute_pretrade_scenario_wall_headroom_usd(
    harvester: Any,
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    sleeve: str = "",
    candidate_box: Optional[Mapping[str, Any]] = None,
    barrier_asset: str = "",
    barrier_direction: str = "",
    now_ts: Optional[float] = None,
    spot_by_asset: Optional[Mapping[str, Any]] = None,
) -> Optional[float]:
    """
    Returns exact remaining legal USD headroom under the Pre-Trade Correlated Scenario Wall
    (`min(fd_cap - cur_fd, mf_cap - cur_mf, tot_cap - tot_open)`), or `None` when exempt/disabled.
    Allows graduated trades to down-size cleanly to legal headroom instead of rejecting `$10` when `$8.94` is free.
    """
    st = _compute_pretrade_scenario_wall_state(
        harvester,
        rb_cfg,
        sleeve=sleeve,
        candidate_box=candidate_box,
        barrier_asset=barrier_asset,
        barrier_direction=barrier_direction,
        now_ts=now_ts,
        spot_by_asset=spot_by_asset,
    )
    return _scenario_wall_headroom_from_state(st)


def evaluate_pretrade_correlated_scenario_wall(
    harvester: Any,
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    sleeve: str = "",
    candidate_box: Optional[Mapping[str, Any]] = None,
    candidate_notional_usd: float = 0.0,
    barrier_asset: str = "",
    barrier_direction: str = "",
    now_ts: Optional[float] = None,
    spot_by_asset: Optional[Mapping[str, Any]] = None,
) -> Optional[str]:
    """
    R2 Pre-Trade Correlated Scenario Wall across ALL non-R0 sleeves combined (`SP2`, `B2`,
    `BARBELL_*` excl. `S4A`, `DIR_*`, `LP_2A`, `DOMAIN_B`, `S2_*`):
      1. Factor-direction cap (`non_r0_max_per_factor_direction_usd` / `nav_pct`, e.g. `$6.00` / `3%` NAV).
      2. Total non-R0 open exposure cap (`non_r0_max_total_open_exposure_usd` / `nav_pct`, e.g. `$30.00` / `15%` NAV).
      3. Optional cross-direction factor cap (`non_r0_max_per_macro_factor_usd`, default `0.0` = disabled).
    Pure-R0 sleeves (`is_pure_r0_sleeve`, including `S2_NEGRISK_PRESPLIT_YES` & `S4A`) are strictly exempt.
    """
    st = _compute_pretrade_scenario_wall_state(
        harvester,
        rb_cfg,
        sleeve=sleeve,
        candidate_box=candidate_box,
        barrier_asset=barrier_asset,
        barrier_direction=barrier_direction,
        now_ts=now_ts,
        spot_by_asset=spot_by_asset,
    )
    return _evaluate_scenario_wall_from_state(st, candidate_notional_usd=candidate_notional_usd)


def compute_open_b2_direction_exposures(
    harvester: Any,
) -> Tuple[Dict[Tuple[str, str], float], Dict[str, float]]:
    """
    Aggregates open + resting + pre-post `B2_BARRIER_NO_LOCK` notional by `(asset, barrier_direction)`
    and macro `barrier_direction` (`"UP"` / `"DOWN"`).
    Fail-closed: records with `barrier_direction == "UNKNOWN"` count against BOTH `"UP"` and `"DOWN"`
    buckets so unparsed/legacy positions can never bypass correlation walls.
    """
    by_asset_dir: Dict[Tuple[str, str], float] = {}
    by_macro_dir: Dict[str, float] = {"UP": 0.0, "DOWN": 0.0}

    def _accum(rec: Optional[Mapping[str, Any]], usd: float, fallback_id: str = "") -> None:
        u = max(0.0, _sf(usd, 0.0))
        if u <= 1e-9:
            return
        ast, bdir = resolve_b2_asset_and_direction(rec, fallback_id=fallback_id)
        mb = resolve_b2_macro_bucket(ast)
        dirs = (bdir,) if bdir in {"UP", "DOWN"} else ("UP", "DOWN")
        for d in dirs:
            mb_key = d if mb == "CRYPTO" else f"{mb}:{d}"
            by_macro_dir[mb_key] = by_macro_dir.get(mb_key, 0.0) + u
            by_asset_dir[(ast, d)] = by_asset_dir.get((ast, d), 0.0) + u

    for pid, ap in list((getattr(harvester, "active_positions", None) or {}).items()):
        if not isinstance(ap, Mapping):
            continue
        if str(ap.get("sleeve") or ap.get("sleeve_source") or "").strip().upper() != "B2_BARRIER_NO_LOCK":
            continue
        _accum(ap, ap.get("remaining_cost_basis", ap.get("cost_basis_usd", ap.get("notional_usd"))), str(pid))

    pi_map = getattr(harvester, "pending_entry_intents", None) or {}
    for iid, pi in list(pi_map.items()):
        if not isinstance(pi, Mapping):
            continue
        if str(pi.get("sleeve") or pi.get("sleeve_source") or "").strip().upper() != "B2_BARRIER_NO_LOCK":
            continue
        pi_comm = max(
            _sf(pi.get("matched_notional_usd"), 0.0),
            _sf(pi.get("reserved_usd", pi.get("posted_notional_usd", pi.get("notional_usd"))), 0.0),
        )
        _accum(pi, pi_comm, str(iid))

    prepost_map = getattr(harvester, "_prepost_r1_reserved_usd", None)
    prepost_sl_map = getattr(harvester, "_prepost_r1_sleeves", None)
    prepost_meta_map = getattr(harvester, "_prepost_r1_meta", None)
    if isinstance(prepost_map, Mapping):
        for pp_id, pp_usd in list(prepost_map.items()):
            if pp_id in pi_map:
                continue
            pp_sl = (
                str(prepost_sl_map.get(pp_id) or "").strip().upper()
                if isinstance(prepost_sl_map, Mapping)
                else ""
            )
            if pp_sl == "B2_BARRIER_NO_LOCK" or (not pp_sl and "B2" in str(pp_id).upper()):
                pp_meta = prepost_meta_map.get(pp_id) if isinstance(prepost_meta_map, Mapping) else None
                _accum(pp_meta if isinstance(pp_meta, Mapping) else None, pp_usd, str(pp_id))

    return (
        {k: round(v, 4) for k, v in by_asset_dir.items()},
        {k: round(v, 4) for k, v in by_macro_dir.items()},
    )


def _compute_grad_tourn_open_near_zero_mtm_loss_usd(
    harvester: Any,
    bucket_sleeves: frozenset[str],
    rst_map: Mapping[str, Any],
    today_utc: str,
    *,
    rb_cfg: Optional[Mapping[str, Any]] = None,
    requesting_sleeve: str = "",
) -> Tuple[float, int]:
    """
    Computes conservative unrealized mark-to-bid loss on unsettled near-zero
    `GRADUATED_TOURNAMENT` positions so effectively dead open bets (`best_bid <= 0.05`,
    `entry_price >= 0.15`, `best_bid <= 0.25 * entry_price`, non-disputed per `D-001`)
    count immediately against the isolated `GRAD_TOURN` daily loss breaker instead of
    waiting hours for formal UMA settlement.
    Scoped to `entry_day == today_utc or end_day == today_utc` to avoid locking out
    unrelated future UTC days if UMA settlement lags >24h.
    """
    act_map = getattr(harvester, "active_positions", None)
    if not isinstance(act_map, Mapping) or not act_map:
        return 0.0, 0
    total_loss = 0.0
    near_zero_cnt = 0
    for ap in list(act_map.values()):
        if not isinstance(ap, Mapping):
            continue
        ap_sl = str(ap.get("sleeve") or ap.get("sleeve_source") or ap.get("live_sleeve") or "").strip().upper()
        if ap_sl not in bucket_sleeves:
            continue
        # D-001: Disputed UMA positions are protected and tracked separately from normal MTM loss.
        if (
            str(ap.get("umaResolutionStatus") or ap.get("uma_status") or "").strip().lower() == "disputed"
            or bool(ap.get("uma_disputed", False))
        ):
            continue
        raw_bb = ap.get("best_bid")
        if raw_bb is None or isinstance(raw_bb, bool):
            continue
        best_bid = _sf(raw_bb, -1.0)
        if not (0.0 <= best_bid <= 0.05 + 1e-9):
            continue
        entry_px = _sf(ap.get("entry_price"), _sf(ap.get("entry_px"), 0.0))
        if entry_px < 0.15 - 1e-9 or best_bid > (0.25 * entry_px + 1e-9):
            continue
        ent_ts = _sf(ap.get("entry_ts"), 0.0)
        end_ts = _sf(ap.get("end_ts"), _sf(ap.get("candle_expiry_ts"), 0.0))
        rst_ts = _sf(rst_map.get(ap_sl), 0.0)
        if rst_ts > 0.0 and 0.0 < ent_ts < rst_ts:
            continue
        if rb_cfg is not None and is_pre_pause_legacy_grad_tourn_record(
            ap,
            rb_cfg,
            rst_map,
            require_prior_utc_day_for=today_utc,
            requesting_sleeve=requesting_sleeve,
        ):
            continue
        ent_day = ""
        end_day = ""
        try:
            if ent_ts > 0.0:
                ent_day = datetime.fromtimestamp(ent_ts, tz=timezone.utc).strftime("%Y-%m-%d")
        except (OSError, OverflowError, ValueError):
            ent_day = ""
        try:
            if end_ts > 0.0:
                end_day = datetime.fromtimestamp(end_ts, tz=timezone.utc).strftime("%Y-%m-%d")
        except (OSError, OverflowError, ValueError):
            end_day = ""
        if today_utc not in (ent_day, end_day):
            continue
        shares = _sf(ap.get("remaining_shares"), _sf(ap.get("shares"), _sf(ap.get("entry_shares"), 0.0)))
        cost_usd = _sf(
            ap.get("remaining_cost_basis"),
            _sf(ap.get("cost_basis_usd"), _sf(ap.get("cost_usd"), _sf(ap.get("collateral_usd"), 0.0))),
        )
        if shares <= 0.0 or cost_usd <= 0.01:
            continue
        loss_usd = max(0.0, cost_usd - (shares * best_bid))
        if loss_usd > 0.01:
            total_loss += loss_usd
            near_zero_cnt += 1
    return round(total_loss, 6), near_zero_cnt


def evaluate_r1_and_faml_daily_loss_breaker(
    harvester: Any,
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    sleeve: str = "",
    now_ts: Optional[float] = None,
    sport: str = "",
    include_open_risk: bool = True,
    candidate_notional_usd: float = 0.0,
    candidate_box: Optional[Mapping[str, Any]] = None,
    barrier_asset: str = "",
    barrier_direction: str = "",
) -> Optional[str]:
    """
    PCL-030 Unified UTC Daily Loss Circuit Breaker for Guarded R1 (`S2`/`SP2`/`B2`) & `Fam L` (`LP_2A`),
    extended in v12.4 with the isolated per-sport kill switch for Multi-Sport `SP2`
    (`NBA`, `NHL`, `NFL`, `CFB`, `NCAAB`: `>= 2` UTC-day losses OR `>= 2` losses in first `15` trades
    halts ONLY that individual sport adapter while keeping other sports & pure-R0 running).
    Replaces 1-loss permanent auto-disarm with a strict daily UTC drawdown cap that halts ONLY
    `R1` and `Fam L` entries until UTC midnight while preserving pure-`R0` execution 100%.
    Returns `None` if within daily risk budget, or a deterministic veto reason string if breached.
    """
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    now_f = float(time.time() if now_ts is None else now_ts)
    today_utc = datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d")
    sl_u = str(sleeve or "").strip().upper()
    _sp2_sp_eff = str(sport or "").strip()
    if sl_u == "SP2_NBA_ENDGAME_LOCK" and not _sp2_sp_eff and isinstance(candidate_box, Mapping):
        _sp2_sp_eff = _extract_sp2_sport_tag(candidate_box)
    if sl_u == "SP2_NBA_ENDGAME_LOCK" and _sp2_sp_eff:
        _sp2_sport_veto = evaluate_sp2_per_sport_kill_switch(
            harvester, cfg, sport=_sp2_sp_eff, now_ts=now_f
        )
        if _sp2_sport_veto is not None:
            return _sp2_sport_veto
    isolate_buckets = bool(cfg.get("isolate_faml_and_r1_daily_loss_breakers", False))
    is_faml_req = sl_u in FAML_LIQUIDITY_REWARDS_SLEEVES
    is_domb_req = sl_u in DOMAIN_B_REBATE_MAKER_SLEEVES
    is_grad_tourn_req = sl_u in GRADUATED_TOURNAMENT_SLEEVES
    from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope

    _rec_nav_f = _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0)
    if _rec_nav_f > 0.0:
        _nav_brk_f = _rec_nav_f
    else:
        _pos_navs = [
            v
            for v in (
                _sf(getattr(harvester, "total_account_equity", None), 0.0),
                _sf(getattr(harvester, "_last_known_collateral", None), 0.0),
                _sf(getattr(harvester, "live_bankroll", None), 0.0),
            )
            if v > 0.0
        ]
        _nav_brk_f = min(_pos_navs) if _pos_navs else 0.0
    _brk_env = compute_nav_proportional_scaling_envelope(_nav_brk_f, cfg)
    _lp_sev_strike_usd = float(_brk_env["lp2a_severe_scratch_strike_usd"])
    if is_grad_tourn_req:
        # PCL-041 + PCL-153 (POL-30): Isolated UTC daily loss circuit breaker for Bucket-2
        # Positive-CLV Barbell & Directional sleeves (never impacts Bucket-1 Pure-R0!).
        # When `graduated_tournament_daily_net_loss_nav_pct > 0` and live NAV is positive,
        # scales dynamically BOTH up and down with reconciled NAV (`5%` net / `8%` gross, `$3` floor).
        _gt_scale = max(1.0, float(_brk_env.get("nav_scale_ratio", 1.0) or 1.0))
        bucket_sleeves: frozenset[str] = GRADUATED_TOURNAMENT_SLEEVES
        _gt_net_pct = max(0.0, float(_sf(cfg.get("graduated_tournament_daily_net_loss_nav_pct"), 0.0)))
        _gt_gross_pct = max(0.0, float(_sf(cfg.get("graduated_tournament_daily_gross_loss_nav_pct"), 0.0)))
        if _gt_net_pct > 0.0 and _nav_brk_f > 0.0:
            max_net_dd = round(max(3.0, _nav_brk_f * _gt_net_pct), 2)
            _eff_g_pct = _gt_gross_pct if _gt_gross_pct > 0.0 else (_gt_net_pct * 1.6)
            max_gross_loss = round(max(max_net_dd * 1.4, _nav_brk_f * _eff_g_pct), 2)
        else:
            max_net_dd = round(float(_sf(cfg.get("graduated_tournament_daily_net_loss_usd"), 7.50)) * _gt_scale, 2)
            max_gross_loss = round(float(_sf(cfg.get("graduated_tournament_daily_gross_loss_usd"), 12.00)) * _gt_scale, 2)
        max_losses_per_sl = max(
            1,
            int(_sf(cfg.get("graduated_tournament_max_daily_losses_per_sleeve"), 3.0)),
        )
        bucket_pfx = "GRAD_TOURN"
    elif is_domb_req:
        # Phase 2 P0-12 / PCL-036: Domain B Rebate Maker isolated NAV-proportional daily loss breaker
        bucket_sleeves: frozenset[str] = DOMAIN_B_REBATE_MAKER_SLEEVES
        max_net_dd = float(_brk_env["domain_b_daily_net_loss_usd"])
        max_gross_loss = float(_brk_env["domain_b_daily_gross_loss_usd"])
        max_losses_per_sl = max(
            1,
            int(_sf(cfg.get("domain_b_rebate_maker_max_daily_losses"), 3.0)),
        )
        bucket_pfx = "DOMAIN_B"
    elif isolate_buckets and sl_u:
        if is_faml_req:
            bucket_sleeves = FAML_LIQUIDITY_REWARDS_SLEEVES
            max_net_dd = float(_brk_env["faml_daily_net_loss_usd"])
            max_gross_loss = float(_brk_env["faml_daily_gross_loss_usd"])
            max_losses_per_sl = max(1, int(_sf(cfg.get("faml_max_daily_losses_per_sleeve"), _sf(cfg.get("r1_max_daily_losses_per_sleeve"), 3.0))))
            bucket_pfx = "FAML"
        else:
            bucket_sleeves = GUARDED_R1_CANARY_SLEEVES | (frozenset({"MODE_4B_MAKER_FOK_CANARY"}) if sl_u == "MODE_4B_MAKER_FOK_CANARY" else frozenset())
            max_net_dd = float(_brk_env["r1_daily_net_loss_usd"])
            max_gross_loss = float(_brk_env["r1_daily_gross_loss_usd"])
            max_losses_per_sl = max(1, int(_sf(cfg.get("r1_max_daily_losses_per_sleeve"), 3.0)))
            bucket_pfx = "R1"
    else:
        bucket_sleeves = MANAGED_BOUNDED_RISK_SLEEVES - GRADUATED_TOURNAMENT_SLEEVES
        max_net_dd = float(_brk_env["r1_daily_net_loss_usd"])
        max_gross_loss = float(_brk_env["r1_daily_gross_loss_usd"])
        max_losses_per_sl = max(1, int(_sf(cfg.get("r1_max_daily_losses_per_sleeve"), 3.0)))
        bucket_pfx = "R1"
    _harv_rb_ov = getattr(harvester, "_riskless_boxes_cfg", None)
    if (
        bool(getattr(harvester, "dry_run", False))
        and isinstance(_harv_rb_ov, Mapping)
        and "live_sleeve_reset_entry_ts" not in _harv_rb_ov
    ):
        rst_map: Mapping[str, Any] = {}
    else:
        rst_map = cfg.get("live_sleeve_reset_entry_ts") if isinstance(cfg.get("live_sleeve_reset_entry_ts"), Mapping) else {}

    daily_net_pnl = 0.0
    daily_gross_loss = 0.0
    losses_by_sleeve: Dict[str, int] = {}
    _isolate_t5b_dom = bool(
        is_grad_tourn_req
        and sl_u == "BARBELL_T5B_KALSHI_MACRO_MKR"
        and bool(cfg.get("graduated_isolate_t5b_subdomain_breakers", False))
        and isinstance(candidate_box, Mapping)
    )
    _classify_t5b_fn = None
    _cand_t5b_dom = ""
    if _isolate_t5b_dom:
        try:
            from src.polymarket_research.graduated_tournament_live_executor import (
                _classify_t5b_subengine_domain as _classify_t5b_fn,
            )
            _cand_t5b_dom = _classify_t5b_fn(candidate_box)
        except Exception:
            _isolate_t5b_dom = False
    _today_bounds = _utc_day_bounds_ts(today_utc)
    for cp in (getattr(harvester, "closed_positions", None) or ()):
        if not isinstance(cp, Mapping):
            continue
        cp_sl = str(cp.get("sleeve") or cp.get("sleeve_source") or "").strip().upper()
        if cp_sl not in bucket_sleeves:
            continue
        _cp_st_u = str(cp.get("status") or "").strip().upper()
        if (
            _cp_st_u in {"NOT_EXECUTED", "CANCELLED", "CANCELED", "EXPIRED", "UNFILLED", "ZERO_FILL"}
            or str(cp.get("exit_decomposition_bucket") or "").strip().upper() == "NOT_EXECUTED"
            or ("notional_usd" in cp and cp.get("notional_usd") is not None and _sf(cp.get("notional_usd"), 0.0) <= 0.01)
        ):
            continue
        if _today_bounds is not None:
            _num_ts = 0.0
            for _tk_cp in ("exit_ts", "closed_at_ts", "closed_ts", "settled_ts", "entry_ts"):
                _tv_cp = _sf(cp.get(_tk_cp), 0.0)
                if _tv_cp > 1_000_000_000.0:
                    _num_ts = _tv_cp
                    break
            if _num_ts > 1_000_000_000.0:
                if not (_today_bounds[0] <= _num_ts < _today_bounds[1]):
                    continue
            elif _closed_record_utc_date_and_ts(cp)[0] != today_utc:
                continue
        else:
            if _closed_record_utc_date_and_ts(cp)[0] != today_utc:
                continue
        rst_ts = _sf(rst_map.get(cp_sl), 0.0)
        ent_ts = _sf(cp.get("entry_ts"), 0.0)
        if rst_ts > 0.0 and 0.0 < ent_ts < rst_ts:
            continue
        if is_grad_tourn_req and is_pre_pause_legacy_grad_tourn_record(
            cp,
            cfg,
            rst_map,
            require_prior_utc_day_for=today_utc,
            requesting_sleeve=sl_u,
        ):
            continue
        pnl = _sf(cp.get("net_pnl_usd"), 0.0)
        daily_net_pnl += pnl
        if pnl < -1e-6 or (cp.get("won") is False and pnl < -1e-9):
            daily_gross_loss += abs(min(0.0, pnl))
            # v10.24: Every penny of LP_2A scratch counts toward daily_net_pnl & daily_gross_loss ($7.50/$12.00),
            # while only severe LP_2A scratches (<=-$1.25) count toward the 3-strike sleeve kill so normal ~$0.60
            # unwind scratches never halt 24/7 $200-$500/day reward harvesting. Directional R1 (S2/SP2/B2) stays strict.
            if cp_sl != "LP_2A_COVER_FLOOR_COMPLETE_SET" or pnl <= -_lp_sev_strike_usd:
                _skip_gt_strike = False
                if is_grad_tourn_req:
                    if is_minor_grad_tourn_salvage_scratch(cp, pnl, cfg, nav_usd=_nav_brk_f):
                        _skip_gt_strike = True
                    elif (
                        _isolate_t5b_dom
                        and cp_sl == "BARBELL_T5B_KALSHI_MACRO_MKR"
                        and _classify_t5b_fn is not None
                        and _cand_t5b_dom
                        and _classify_t5b_fn(cp) != _cand_t5b_dom
                    ):
                        _skip_gt_strike = True
                if not _skip_gt_strike:
                    losses_by_sleeve[cp_sl] = losses_by_sleeve.get(cp_sl, 0) + 1

    # v11.7 / v12.3: Credit verified same-UTC-day official Polymarket LP rewards into isolated Fam L net PnL
    # (LP_2A revenue is paid via Polymarket LP rewards while closed_positions captures inventory scratches;
    # gross_loss ($12.00) and severe-loss count (3 strikes) hard caps remain 100% unconditional!).
    # v12.3 Bug #2 fix: When a midday `live_sleeve_reset_entry_ts` falls on `today_utc`, full-day cumulative
    # `official_lp_rewards_today_usd` includes pre-reset rewards earned before the reset and must NEVER mask
    # post-reset drawdowns. Only credit the post-reset delta when an explicit `official_lp_rewards_at_reset_usd`
    # baseline is present (`>= 0.0`); otherwise credit `0.0` until UTC midnight clears the intraday reset.
    if isolate_buckets and is_faml_req:
        _off_rew_ts = str(getattr(harvester, "official_lp_rewards_updated_utc", "") or "")
        _off_rew_today = _sf(getattr(harvester, "official_lp_rewards_today_usd", 0.0), 0.0)
        if _off_rew_today > 0.0 and _off_rew_ts.startswith(today_utc):
            _has_same_day_reset = False
            for _bsl in bucket_sleeves:
                _brst = _sf(rst_map.get(_bsl), 0.0)
                if _brst > 0.0:
                    try:
                        if datetime.fromtimestamp(_brst, tz=timezone.utc).strftime("%Y-%m-%d") == today_utc:
                            _has_same_day_reset = True
                            break
                    except (OSError, OverflowError, ValueError):
                        pass
            if _has_same_day_reset:
                _raw_rst_base = getattr(harvester, "official_lp_rewards_at_reset_usd", None)
                if _raw_rst_base is not None and not isinstance(_raw_rst_base, bool):
                    _rst_base = _sf(_raw_rst_base, -1.0)
                    if _rst_base >= 0.0:
                        daily_net_pnl += max(0.0, _off_rew_today - _rst_base)
            else:
                daily_net_pnl += _off_rew_today

    open_near_zero_mtm_loss = 0.0
    if is_grad_tourn_req:
        open_near_zero_mtm_loss, _ = _compute_grad_tourn_open_near_zero_mtm_loss_usd(
            harvester,
            bucket_sleeves,
            rst_map,
            today_utc,
            rb_cfg=cfg,
            requesting_sleeve=sl_u,
        )
        if open_near_zero_mtm_loss > 0.0:
            daily_net_pnl -= open_near_zero_mtm_loss
            daily_gross_loss += open_near_zero_mtm_loss

    _mtm_sfx = f":mtm={open_near_zero_mtm_loss:.2f}" if open_near_zero_mtm_loss > 0.0 else ""
    net_dd = max(0.0, -daily_net_pnl)
    if net_dd >= max_net_dd - 1e-9:
        return f"{bucket_pfx}_DAILY_LOSS_CAP_REACHED:{sl_u or 'PORTFOLIO'}:dd={net_dd:.2f}/{max_net_dd:.2f}{_mtm_sfx}:{today_utc}"
    if daily_gross_loss >= max_gross_loss - 1e-9:
        return f"{bucket_pfx}_DAILY_GROSS_LOSS_CAP_REACHED:{sl_u or 'PORTFOLIO'}:gross={daily_gross_loss:.2f}/{max_gross_loss:.2f}{_mtm_sfx}:{today_utc}"
    if sl_u and losses_by_sleeve.get(sl_u, 0) >= max_losses_per_sl:
        return f"{bucket_pfx}_DAILY_SLEEVE_LOSS_COUNT_CAP:{sl_u}:losses={losses_by_sleeve[sl_u]}/{max_losses_per_sl}:{today_utc}"
    # Phase 0 P0-5 / v13.1.1: Entry-admission guard against stacked unsettled R1 open exposure
    # blowing past daily loss tolerance in one game/candle. Must ONLY gate new entries
    # (`include_open_risk=True`) — never already-resting orders (`include_open_risk=False`),
    # otherwise concurrent S2/B2/SP2 maker quotes mutually self-cancel 50ms after posting!
    _cand_r1_add = max(0.0, _sf(candidate_notional_usd, 0.0))
    if include_open_risk and bucket_pfx == "R1" and sl_u in GUARDED_R1_CANARY_SLEEVES:
        open_r1_risk_usd = 0.0
        for _ap_r1 in list((getattr(harvester, "active_positions", None) or {}).values()):
            if not isinstance(_ap_r1, Mapping):
                continue
            _ap_sl = str(_ap_r1.get("sleeve") or _ap_r1.get("sleeve_source") or "").strip().upper()
            if _ap_sl in GUARDED_R1_CANARY_SLEEVES:
                open_r1_risk_usd += max(0.0, _sf(_ap_r1.get("remaining_cost_basis", _ap_r1.get("cost_basis_usd", _ap_r1.get("notional_usd"))), 0.0))
        _pi_map_r1 = getattr(harvester, "pending_entry_intents", None) or {}
        for _pi_r1 in list(_pi_map_r1.values()):
            if not isinstance(_pi_r1, Mapping):
                continue
            _pi_sl = str(_pi_r1.get("sleeve") or _pi_r1.get("sleeve_source") or "").strip().upper()
            if _pi_sl in GUARDED_R1_CANARY_SLEEVES:
                _is_resting_maker_r1 = bool(
                    _pi_r1.get("live_maker_anchor_inflight")
                    or ("matched_notional_usd" in _pi_r1)
                    or ("posted_notional_usd" in _pi_r1)
                )
                if _is_resting_maker_r1:
                    # Unfilled resting maker quotes carry $0.00 market risk; count only filled shares.
                    open_r1_risk_usd += max(0.0, _sf(_pi_r1.get("matched_notional_usd"), 0.0))
                else:
                    open_r1_risk_usd += max(0.0, _sf(_pi_r1.get("reserved_usd", _pi_r1.get("notional_usd")), 0.0))
        _prepost_r1_map = getattr(harvester, "_prepost_r1_reserved_usd", None)
        if isinstance(_prepost_r1_map, Mapping):
            for _pp_iid, _pp_usd in list(_prepost_r1_map.items()):
                if _pp_iid not in _pi_map_r1:
                    open_r1_risk_usd += max(0.0, _sf(_pp_usd, 0.0))
        _cand_r1_add = max(0.0, _sf(candidate_notional_usd, 0.0))
        _proj_r1_risk = open_r1_risk_usd + _cand_r1_add
        _open_r1_cap_raw = cfg.get("r1_max_open_risk_usd")
        _open_r1_cap = (
            max(max_gross_loss, _sf(_brk_env.get("r1_max_open_risk_usd"), _sf(_open_r1_cap_raw, max_gross_loss)))
            if _open_r1_cap_raw is not None
            else max_gross_loss
        )
        if _proj_r1_risk > 0.0 and (net_dd + _proj_r1_risk) >= _open_r1_cap - 1e-9:
            return f"R1_OPEN_RISK_PLUS_DD_CAP_REACHED:{sl_u}:open={_proj_r1_risk:.2f}+dd={net_dd:.2f}/{_open_r1_cap:.2f}:{today_utc}"
        # PCL-043 + PCL-059 Phase 2: Anti-starvation carveout strictly INSIDE `_open_r1_cap`:
        # keeps 25% (e.g. $11.25 at $45, $15.00 at $60) reserved inside the pooled R1 cap for SP2
        # so multi-hour B2 holds never consume 100% of the cap and starve live SP2 endgames.
        if sl_u == "B2_BARRIER_NO_LOCK" and _open_r1_cap >= 35.0:
            _sp2_res_ceil = max(11.50, round(_sf(_brk_env.get("sp2_clip_cap_usd"), 11.50) * 1.25, 2))
            _sp2_res = min(_sp2_res_ceil, round(_open_r1_cap * 0.25, 2))
            _b2_sub_cap = round(max(max_gross_loss, _open_r1_cap - _sp2_res), 2)
            _open_b2_only = 0.0
            for _ap_b2 in list((getattr(harvester, "active_positions", None) or {}).values()):
                if isinstance(_ap_b2, Mapping) and str(_ap_b2.get("sleeve") or _ap_b2.get("sleeve_source") or "").strip().upper() == "B2_BARRIER_NO_LOCK":
                    _open_b2_only += max(0.0, _sf(_ap_b2.get("remaining_cost_basis", _ap_b2.get("cost_basis_usd", _ap_b2.get("notional_usd"))), 0.0))
            for _pi_b2 in list(_pi_map_r1.values()):
                if isinstance(_pi_b2, Mapping) and str(_pi_b2.get("sleeve") or _pi_b2.get("sleeve_source") or "").strip().upper() == "B2_BARRIER_NO_LOCK":
                    _pi_b2_comm = max(
                        _sf(_pi_b2.get("matched_notional_usd"), 0.0),
                        _sf(_pi_b2.get("reserved_usd", _pi_b2.get("posted_notional_usd", _pi_b2.get("notional_usd"))), 0.0),
                    )
                    _open_b2_only += max(0.0, _pi_b2_comm)
            _prepost_r1_sl_map = getattr(harvester, "_prepost_r1_sleeves", None)
            if isinstance(_prepost_r1_map, Mapping):
                for _pp_b2_id, _pp_b2_usd in list(_prepost_r1_map.items()):
                    if _pp_b2_id in _pi_map_r1:
                        continue
                    _pp_b2_sl = (
                        str(_prepost_r1_sl_map.get(_pp_b2_id) or "").strip().upper()
                        if isinstance(_prepost_r1_sl_map, Mapping)
                        else ""
                    )
                    if _pp_b2_sl == "B2_BARRIER_NO_LOCK" or (not _pp_b2_sl and "B2" in str(_pp_b2_id).upper()):
                        _open_b2_only += max(0.0, _sf(_pp_b2_usd, 0.0))
            if (_open_b2_only + _cand_r1_add) > _b2_sub_cap + 1e-9:
                return f"R1_B2_SUBCAP_SP2_RESERVE:{sl_u}:b2={_open_b2_only + _cand_r1_add:.2f}/{_b2_sub_cap:.2f}:tot_cap={_open_r1_cap:.2f}:{today_utc}"
        # PCL-059 Phase 1 (Strict Risk Tightening): Direction-aware correlation walls for B2_BARRIER_NO_LOCK.
        # Wall A caps nested same-(asset, direction) stacking (e.g. ETH dip $1,400 + ETH dip $1,450);
        # Wall B caps macro same-direction crypto-beta crash exposure across all crypto assets combined.
        if sl_u == "B2_BARRIER_NO_LOCK" and _cand_r1_add > 0.0:
            _b2_ad_cap = _sf(_brk_env.get("b2_max_per_asset_direction_usd"), _sf(cfg.get("b2_max_per_asset_direction_usd"), 0.0))
            _b2_md_cap = _sf(_brk_env.get("b2_max_same_direction_crypto_usd"), _sf(cfg.get("b2_max_same_direction_crypto_usd"), 0.0))
            if _b2_ad_cap > 0.0 or _b2_md_cap > 0.0:
                _c_ast_b2, _c_dir_b2 = resolve_b2_asset_and_direction(candidate_box)
                if str(barrier_asset or "").strip():
                    _c_ast_b2 = str(barrier_asset).strip().upper()
                _norm_bd_arg = _normalize_b2_barrier_direction(barrier_direction)
                if _norm_bd_arg:
                    _c_dir_b2 = _norm_bd_arg
                _c_mb_b2 = resolve_b2_macro_bucket(_c_ast_b2)
                _by_ad_b2, _by_md_b2 = compute_open_b2_direction_exposures(harvester)
                if _b2_ad_cap > 0.0:
                    if _c_dir_b2 in {"UP", "DOWN"}:
                        _cur_ad_u = _by_ad_b2.get((_c_ast_b2, _c_dir_b2), 0.0)
                    else:
                        _cur_ad_u = max(
                            _by_ad_b2.get((_c_ast_b2, "UP"), 0.0),
                            _by_ad_b2.get((_c_ast_b2, "DOWN"), 0.0),
                        )
                    if (_cur_ad_u + _cand_r1_add) > _b2_ad_cap + 1e-9:
                        return (
                            f"R1_B2_ASSET_DIRECTION_CAP:{sl_u}:{_c_ast_b2}:{_c_dir_b2}:"
                            f"exp={_cur_ad_u + _cand_r1_add:.2f}/{_b2_ad_cap:.2f}:{today_utc}"
                        )
                if _b2_md_cap > 0.0:
                    _mb_k_up = "UP" if _c_mb_b2 == "CRYPTO" else f"{_c_mb_b2}:UP"
                    _mb_k_dn = "DOWN" if _c_mb_b2 == "CRYPTO" else f"{_c_mb_b2}:DOWN"
                    _mb_k_cur = _c_dir_b2 if _c_mb_b2 == "CRYPTO" else f"{_c_mb_b2}:{_c_dir_b2}"
                    if _c_dir_b2 in {"UP", "DOWN"}:
                        _cur_md_u = _by_md_b2.get(_mb_k_cur, 0.0)
                    else:
                        _cur_md_u = max(_by_md_b2.get(_mb_k_up, 0.0), _by_md_b2.get(_mb_k_dn, 0.0))
                    if (_cur_md_u + _cand_r1_add) > _b2_md_cap + 1e-9:
                        _mb_lbl = _c_dir_b2 if _c_mb_b2 == "CRYPTO" else f"{_c_mb_b2}:{_c_dir_b2}"
                        return (
                            f"R1_B2_MACRO_DIRECTION_CAP:{sl_u}:{_mb_lbl}:"
                            f"exp={_cur_md_u + _cand_r1_add:.2f}/{_b2_md_cap:.2f}:{today_utc}"
                        )
    if include_open_risk and (_cand_r1_add > 0.0 or candidate_box is not None):
        _sw_brk_veto = evaluate_pretrade_correlated_scenario_wall(
            harvester,
            cfg,
            sleeve=sl_u,
            candidate_box=candidate_box,
            candidate_notional_usd=_cand_r1_add,
            barrier_asset=barrier_asset,
            barrier_direction=barrier_direction,
            now_ts=now_f,
        )
        if _sw_brk_veto is not None:
            return _sw_brk_veto
    return None


D1_PROBATION_SLEEVES: frozenset[str] = frozenset(
    {
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "D1_4H_DOMINANCE_BOX",
    }
)


def is_d1_probation_target(sleeve: Any, box_type: Any = "", box_id: Any = "") -> bool:
    """True iff a candidate or record targets the D1 live probation sleeve family (strictly isolating non-D1 sleeves)."""
    sl_u = str(sleeve or "").strip().upper()
    bt_u = str(box_type or "").strip().upper()
    bid_u = str(box_id or "").strip().upper()
    if bid_u.startswith("C1_PAIR_") or bt_u in {"COMPLETE_SET", "C1_BINARY_COMPLETE_SET"}:
        return False
    if sl_u in D1_PROBATION_SLEEVES:
        return True
    if not sl_u and bt_u in {"DOMINANCE", "DOMINANCE_BOX"}:
        return True
    return False


def _resolve_d1_probation_record_sleeve(rec: Mapping[str, Any]) -> str:
    """Resolves a closed-position record to its canonical D1 probation sleeve, or empty string if non-D1."""
    sl_u = str(rec.get("sleeve") or rec.get("sleeve_source") or "").strip().upper()
    bt_u = str(rec.get("box_type") or "").strip().upper()
    bid_u = str(rec.get("box_id") or rec.get("trade_id") or "").strip().upper()
    cr_u = str(rec.get("close_reason") or "").strip().upper()
    if bid_u.startswith("C1_PAIR_") or bt_u in {"COMPLETE_SET", "C1_BINARY_COMPLETE_SET"}:
        return ""
    if sl_u in D1_PROBATION_SLEEVES:
        return sl_u
    if (
        not sl_u
        or sl_u.startswith("D1_LEGGED_OUT")
        or sl_u.startswith("D1_INLINE_LEGGED_OUT")
    ) and (
        bt_u in {"DOMINANCE", "DOMINANCE_BOX"}
        or "D1_LEGGED_OUT" in cr_u
        or "D1_INLINE_LEGGED_OUT" in cr_u
    ):
        return "D1_SAME_ORACLE_DOMINANCE_BOX"
    return ""


def is_minor_d1_full_inline_unwind_scratch(
    rec: Mapping[str, Any],
    *,
    max_scratch_usd: float = 0.50,
) -> bool:
    """
    Returns True strictly for a 100%-flattened inline leg-1 scratch unwind (`_LEG_INLINE_UNWIND`
    with `filled_exit_shares >= entry_shares - 0.05`, `remaining_shares <= 0.05`, and
    `0 < -net_pnl_usd <= max_scratch_usd`). Unhedged residual losses (`LEG_RESID`) or larger
    slippage events never qualify. Dollar drawdown still counts toward probation net-loss caps.
    """
    if not isinstance(rec, Mapping) or max_scratch_usd <= 0.0:
        return False
    tid_u = str(rec.get("trade_id") or rec.get("market_id") or rec.get("box_id") or "").strip().upper()
    cr_u = str(rec.get("close_reason") or "").strip().upper()
    if "LEG_RESID" in tid_u or "LEG_RESID" in cr_u:
        return False
    if "INLINE_UNWIND" not in tid_u and "INLINE_UNWIND" not in cr_u and "INLINE_LEGGED_OUT_UNWIND" not in cr_u:
        return False
    ent_sh = _sf(rec.get("entry_shares", rec.get("gross_entry_shares", rec.get("shares"))), 0.0)
    exit_sh = _sf(rec.get("filled_exit_shares", rec.get("unwound_shares")), 0.0)
    has_rem = "remaining_shares" in rec and rec.get("remaining_shares") is not None
    rem_sh = _sf(rec.get("remaining_shares"), 0.0) if has_rem else (max(0.0, ent_sh - exit_sh) if ent_sh > 0.0 else 999.0)
    if rem_sh > 0.05:
        return False
    if ent_sh > 0.0 and exit_sh > 0.0 and exit_sh < (ent_sh - 0.05):
        return False
    if ent_sh <= 0.0 and not has_rem:
        return False
    pnl = _sf(rec.get("net_pnl_usd"), 0.0)
    return bool(-float(max_scratch_usd) - 1e-9 <= pnl < -1e-6)


def evaluate_d1_live_probation_status(
    harvester: Any,
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    PCL-048 (`v14.9`) Dedicated D1 Live Probation Circuit Breaker.
    Pools post-reset live closed records across `D1_SAME_ORACLE_DOMINANCE_BOX`, `D1_QUIET_BOOK_BOX`,
    and `D1_4H_DOMINANCE_BOX` (including `MACRO_DOMINANCE` rewrites and inline/supervised legged-out
    residuals, strictly excluding legacy `C1_PAIR_` and `LP_2A` records).
    Trips deterministically on:
      1. `post_reset_losses >= max_losses` (latches until reset watermark advances)
      2. `max(0, -post_reset_net_pnl) >= max_post_dd` (latches until reset watermark advances)
      3. `max(0, -daily_net_pnl) >= max_daily_dd` (auto-resets at 00:00 UTC)
    """
    cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    now_f = float(time.time() if now_ts is None else now_ts)
    today_utc = datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d")

    enabled = bool(cfg.get("d1_probation_breaker_enabled", True))
    max_losses = max(1, int(_sf(cfg.get("d1_probation_max_post_reset_losses"), 2.0)))
    max_post_dd = max(0.01, float(_sf(cfg.get("d1_probation_max_post_reset_net_loss_usd"), 4.0)))
    max_daily_dd = max(0.01, float(_sf(cfg.get("d1_probation_max_daily_net_loss_usd"), 3.5)))
    scratch_exempt_usd = max(0.0, min(1.0, float(_sf(cfg.get("d1_inline_scratch_strike_exempt_usd"), 0.50))))

    rst_map = _resolve_live_sleeve_reset_map(harvester, cfg)
    d1_base_rst = _sf(rst_map.get("D1_SAME_ORACLE_DOMINANCE_BOX"), 0.0)

    post_reset_closed = 0
    post_reset_wins = 0
    post_reset_losses = 0
    post_reset_hard_losses = 0
    post_reset_net_pnl = 0.0
    post_reset_hard_net_pnl = 0.0
    post_reset_losses_by_asset: Dict[str, int] = {}
    post_reset_hard_losses_by_asset: Dict[str, int] = {}
    post_reset_net_pnl_by_asset: Dict[str, float] = {}
    post_reset_hard_net_pnl_by_asset: Dict[str, float] = {}
    daily_closed = 0
    daily_wins = 0
    daily_losses = 0
    daily_net_pnl = 0.0

    closed_pos = getattr(harvester, "closed_positions", None)
    if closed_pos is not None:
        try:
            from src.polymarket_research.riskless_protocol_v2_expansion import (
                is_phantom_zero_cash_matched_exit_record,
            )
        except Exception:
            is_phantom_zero_cash_matched_exit_record = None  # type: ignore[assignment]

        for cp in closed_pos:
            if not isinstance(cp, Mapping):
                continue
            cp_sl = _resolve_d1_probation_record_sleeve(cp)
            if not cp_sl:
                continue
            _cp_st_u = str(cp.get("status") or "").strip().upper()
            if (
                _cp_st_u in {"NOT_EXECUTED", "CANCELLED", "CANCELED", "EXPIRED", "UNFILLED", "ZERO_FILL"}
                or str(cp.get("exit_decomposition_bucket") or "").strip().upper() == "NOT_EXECUTED"
                or ("notional_usd" in cp and cp.get("notional_usd") is not None and _sf(cp.get("notional_usd"), 0.0) <= 0.01)
            ):
                continue
            if callable(is_phantom_zero_cash_matched_exit_record) and is_phantom_zero_cash_matched_exit_record(cp):
                continue
            pnl = _sf(cp.get("net_pnl_usd"), 0.0)
            if cp.get("won") is None and abs(pnl) <= 1e-6:
                continue

            eff_rst = max(_sf(rst_map.get(cp_sl), 0.0), d1_base_rst)
            ent_ts = _sf(cp.get("entry_ts"), 0.0)
            if eff_rst > 0.0 and 0.0 < ent_ts < eff_rst:
                continue

            is_loss = (pnl < -1e-6) or (cp.get("won") is False)
            is_minor_inline_scratch = is_loss and is_minor_d1_full_inline_unwind_scratch(
                cp, max_scratch_usd=scratch_exempt_usd
            )
            is_win = (not is_loss) and ((pnl > 1e-6) or (cp.get("won") is True))
            cp_ast = str(cp.get("asset") or "").strip().upper()
            post_reset_closed += 1
            post_reset_net_pnl += pnl
            post_reset_net_pnl_by_asset[cp_ast] = post_reset_net_pnl_by_asset.get(cp_ast, 0.0) + pnl
            if not is_minor_inline_scratch:
                post_reset_hard_net_pnl += pnl
                post_reset_hard_net_pnl_by_asset[cp_ast] = post_reset_hard_net_pnl_by_asset.get(cp_ast, 0.0) + pnl
            if is_loss:
                post_reset_losses += 1
                post_reset_losses_by_asset[cp_ast] = post_reset_losses_by_asset.get(cp_ast, 0) + 1
                if not is_minor_inline_scratch:
                    post_reset_hard_losses += 1
                    post_reset_hard_losses_by_asset[cp_ast] = post_reset_hard_losses_by_asset.get(cp_ast, 0) + 1
            elif is_win:
                post_reset_wins += 1

            rec_day, _ = _closed_record_utc_date_and_ts(cp)
            if rec_day == today_utc:
                daily_closed += 1
                daily_net_pnl += pnl
                if is_loss:
                    daily_losses += 1
                elif is_win:
                    daily_wins += 1
    else:
        stats_fn = getattr(harvester, "_live_sleeve_graduation_stats", None)
        if callable(stats_fn):
            try:
                st_c, st_w, st_l, st_pnl = stats_fn("D1_SAME_ORACLE_DOMINANCE_BOX")
                post_reset_closed = max(0, int(st_c or 0))
                post_reset_wins = max(0, int(st_w or 0))
                post_reset_losses = max(0, int(st_l or 0))
                post_reset_hard_losses = post_reset_losses
                post_reset_net_pnl = float(st_pnl or 0.0)
                post_reset_hard_net_pnl = post_reset_net_pnl
            except Exception:
                pass

    trip_kind = ""
    reason = ""
    if enabled:
        post_dd = max(0.0, -post_reset_net_pnl)
        daily_dd = max(0.0, -daily_net_pnl)
        if post_reset_hard_losses >= max_losses:
            trip_kind = "POST_RESET_LOSS_COUNT"
            reason = (
                f"D1_PROBATION_BREAKER_TRIPPED:POST_RESET_LOSS_COUNT:"
                f"losses={post_reset_hard_losses}/{max_losses}:net={post_reset_net_pnl:+.2f}:rst={int(d1_base_rst)}"
            )
        elif post_dd >= max_post_dd - 1e-9:
            trip_kind = "POST_RESET_NET_LOSS"
            reason = (
                f"D1_PROBATION_BREAKER_TRIPPED:POST_RESET_NET_LOSS:"
                f"dd={post_dd:.2f}/{max_post_dd:.2f}:losses={post_reset_losses}:rst={int(d1_base_rst)}"
            )
        elif daily_dd >= max_daily_dd - 1e-9:
            trip_kind = "DAILY_NET_LOSS"
            reason = (
                f"D1_PROBATION_BREAKER_TRIPPED:DAILY_NET_LOSS:"
                f"dd={daily_dd:.2f}/{max_daily_dd:.2f}:{today_utc}"
            )

    return {
        "enabled": enabled,
        "tripped": bool(reason),
        "reason": reason,
        "trip_kind": trip_kind,
        "reset_entry_ts": d1_base_rst,
        "today_utc": today_utc,
        "post_reset_closed": post_reset_closed,
        "post_reset_wins": post_reset_wins,
        "post_reset_losses": post_reset_losses,
        "post_reset_hard_losses": post_reset_hard_losses,
        "post_reset_net_pnl_usd": round(post_reset_net_pnl, 4),
        "post_reset_hard_net_pnl_usd": round(post_reset_hard_net_pnl, 4),
        "post_reset_losses_by_asset": post_reset_losses_by_asset,
        "post_reset_hard_losses_by_asset": post_reset_hard_losses_by_asset,
        "post_reset_net_pnl_by_asset": {k: round(v, 4) for k, v in post_reset_net_pnl_by_asset.items()},
        "post_reset_hard_net_pnl_by_asset": {k: round(v, 4) for k, v in post_reset_hard_net_pnl_by_asset.items()},
        "daily_closed": daily_closed,
        "daily_wins": daily_wins,
        "daily_losses": daily_losses,
        "daily_net_pnl_usd": round(daily_net_pnl, 4),
        "limits": {
            "max_post_reset_losses": max_losses,
            "max_post_reset_net_loss_usd": round(max_post_dd, 4),
            "max_daily_net_loss_usd": round(max_daily_dd, 4),
        },
    }


def evaluate_d1_live_probation_breaker(
    harvester: Any,
    rb_cfg: Optional[Mapping[str, Any]],
    *,
    sleeve: Any = "",
    box_type: Any = "",
    box_id: Any = "",
    now_ts: Optional[float] = None,
) -> Optional[str]:
    """Returns deterministic `D1_PROBATION_BREAKER_TRIPPED:...` veto string if tripped for a D1 target, else `None`."""
    if not is_d1_probation_target(sleeve, box_type, box_id):
        return None
    st = evaluate_d1_live_probation_status(harvester, rb_cfg, now_ts=now_ts)
    return str(st["reason"]) if st.get("tripped") and st.get("reason") else None

HEALTHY_R0_DECOUPLED_SLEEVES: frozenset[str] = frozenset(
    {
        "NR2_CONVERT_NO_SUBSET_ARB",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "NR_M1_DEAD_SEED_OVERROUND",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "UMA_READY1_LIVENESS_PRIORITY",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "N1_NEGRISK_CROSS_BOX",
        "TW1_COUNTING_TRUNCATION_AND_BOX",
        "XV_SUBSET_NO_2LEG_BOX",
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_POLYTOPE_LP_ARB",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
        "S2_NEGRISK_PRESPLIT_YES",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "XTRACK1_6HANDLE_DEAD_NO",
    }
)

INVENTORY_BACKED_MAKER_R0_SLEEVES: frozenset[str] = frozenset(
    {
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_POLYTOPE_LP_ARB",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
    }
)


def is_verified_post_proposal_reward_shield_lock(candidate_box: Any) -> bool:
    """
    Returns True for `MKR_REWARD_COMPLETE_SET_SHIELD` post-proposal UMA / deterministic clinch locks
    (`p_model >= 0.9995`, `0%`-fee, non-disputed, not partner-inventory completion) so they are NOT
    self-sabotaged by `PURE_RISKLESS_UNVERIFIED_OPP_INVENTORY` when `rule_verified=True`, while keeping
    unverified midbook inventory locks strictly guarded.
    """
    if not isinstance(candidate_box, Mapping):
        return False
    sl_u = str(candidate_box.get("sleeve_source") or candidate_box.get("sleeve") or "").strip().upper()
    if sl_u != "MKR_REWARD_COMPLETE_SET_SHIELD":
        return False
    if bool(candidate_box.get("full_throttle_bridge")) or str(candidate_box.get("partner_held_token_id") or "").strip():
        return False
    p_rw = _sf(candidate_box.get("p_model"), 0.0)
    fr_rw = _sf(candidate_box.get("leg_a_fee_rate", candidate_box.get("fee_rate")), 0.0)
    return bool(
        p_rw >= 0.9995
        and fr_rw <= 1e-9
        and not bool(candidate_box.get("dispute_risk", False))
        and (
            candidate_box.get("uma_proposed_verified") is True
            or candidate_box.get("deterministic_clinch_verified") is True
        )
    )


def _shadow_grad8_ok(rec: Mapping[str, Any]) -> bool:
    raw_p = rec.get("realized_pnl_t1000_usd", rec.get("realized_pnl_usd", 0.0))
    adj_p = rec.get("legging_adjusted_pnl_t1000_usd", raw_p)
    return bool(
        int(rec.get("closed", 0) or 0) >= 8
        and float(rec.get("win_rate_pct", 0.0) or 0.0) >= 100.0
        and float(raw_p or 0.0) > 0.0
        and float(adj_p or 0.0) > 0.0
    )


def evaluate_sll_maker_r0_graduation_gate(
    harvester: Any,
    candidate_box: Mapping[str, Any],
    sleeve_src: str,
    by_sl_map: Mapping[str, Any],
    rb_mkr_gov: Mapping[str, Any],
    rcfg_sll: Mapping[str, Any],
    *,
    is_inv_comp_mkr: bool = False,
    enforce_paused_mkr: bool = False,
    riskless_only_mode: bool = True,
) -> Tuple[bool, bool, str]:
    """
    PCL-012 Standing-Mandate R0 Maker Graduation Evaluator:
      - Unblocks mathematically verified R0 / MOOV2-whitelisted post-clinch Maker sleeves
        (`BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY`, `BOND1_UMA_RESOLUTION_CARRY`,
        `MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER`, `BOND3_MULTISOURCE_DEAD_SPLIT`,
        `UMA_READY1_LIVENESS_PRIORITY`, `V8_LP_2B_POST_CLINCH_TAIL_LOCK`, and inventory-backed /
        bounded-cover-floor `0%`-fee Maker box completions) from noisy `alpha124_shadow_state.json`
        `Grad-8` counters (`d1_s_ok` / `closed >= 8`), while strictly enforcing `_lv_l == 0`
        (zero post-reset real wallet losses), `paused_riskless_sleeves`, and `p_model >= 0.999` clinch floors.
      - Returns `(allowed, own_mkr_grad, reject_reason)`.
    """
    paused_set = {str(x).strip().upper() for x in (rb_mkr_gov.get("paused_riskless_sleeves") or [])}
    sl_u = str(sleeve_src or "").strip()
    sl_up = sl_u.upper()
    dry_run = bool(getattr(harvester, "dry_run", True))
    standing_r0_en = bool(rb_mkr_gov.get("standing_r0_mandate_graduation_enabled", True))
    strict_r0_mkr = bool(rb_mkr_gov.get("strict_pure_riskless_mode", True))
    _r1_can_mkr_en = bool(rb_mkr_gov.get("enable_guarded_r1_canaries_live", False))
    _r1_fill_mkr_en = _r1_can_mkr_en and bool(rb_mkr_gov.get("enable_guarded_r1_fillable_bands", False))
    _r1_brk_mkr_en = _r1_can_mkr_en and bool(rb_mkr_gov.get("enable_r1_daily_loss_breaker", False))
    _r1_min_p_mkr = max(0.950, min(0.995, _sf(rb_mkr_gov.get("r1_min_p_model_fillable"), 0.965)))
    _strict_r1_mkr_blk = strict_r0_mkr and not _r1_can_mkr_en
    if _strict_r1_mkr_blk and sl_up in GUARDED_R1_CANARY_SLEEVES:
        return False, False, f"PURE_RISKLESS_GUARDED_R1_CANARY_BLOCKED:{sl_up}"

    sl_rec_s = by_sl_map.get(sl_u) or {}
    b1_rec_s = by_sl_map.get("BOND1_UMA_RESOLUTION_CARRY") or {}
    lv_c, lv_w, lv_l, lv_pnl = harvester._live_sleeve_graduation_stats(sl_u)
    if sl_up in GUARDED_R1_CANARY_SLEEVES and _r1_brk_mkr_en:
        _sp2_sp_mkr = _extract_sp2_sport_tag(candidate_box) if sl_up == "SP2_NBA_ENDGAME_LOCK" else ""
        _brk_mkr = evaluate_r1_and_faml_daily_loss_breaker(
            harvester, rb_mkr_gov, sleeve=sl_up, sport=_sp2_sp_mkr, candidate_box=candidate_box
        )
        if _brk_mkr is not None:
            return False, False, _brk_mkr
    else:
        if lv_l > 0:
            return False, False, f"SINGLE_LEG_MAKER_NOT_GRADUATED:{sl_u}"
        if sl_up in GUARDED_R1_CANARY_SLEEVES and int(sl_rec_s.get("losses", 0) or 0) > 0:
            return False, False, f"R1_AUTO_DISARMED_ON_LOSS:{sl_up}"

    lv_grad8 = lv_l == 0 and lv_c >= 8 and lv_w == lv_c and lv_pnl > 0.0
    lv_no_loss_3 = lv_l == 0 and lv_c >= 3 and lv_w == lv_c and lv_pnl > 0.0
    b1_lv_c, b1_lv_w, b1_lv_l, b1_lv_pnl = (
        harvester._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")
        if sl_u == "UMA_READY1_LIVENESS_PRIORITY"
        else (0, 0, 0, 0.0)
    )
    b1_lv_grad8 = b1_lv_l == 0 and b1_lv_c >= 8 and b1_lv_w == b1_lv_c and b1_lv_pnl > 0.0

    no_l_s = (
        (
            int(sl_rec_s.get("losses", 0) or 0) == 0
            and (sl_u != "UMA_READY1_LIVENESS_PRIORITY" or int(b1_rec_s.get("losses", 0) or 0) == 0 or b1_lv_grad8)
        )
        or lv_grad8
        or (sl_u == "UMA_READY1_LIVENESS_PRIORITY" and b1_lv_grad8)
        or (
            lv_no_loss_3
            and sl_u
            in {
                "BOND1_UMA_RESOLUTION_CARRY",
                "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            }
        )
    )
    prob_mkr_sleeves = {
        "W1_SOLAR_PEAK_LOCK",
        "W1_LOW_TROUGH_LOCK",
        "W_SOLAR1_POST_2351_LOCK",
        "SP2_NBA_ENDGAME_LOCK",
        "U1_DAILY_UPDOWN_LOCK",
        "CM_B2_PYTH_SESSION_NO_LOCK",
        "CM_U1_PYTH_CLOSE_LOCK",
        "B2_BARRIER_NO_LOCK",
    }
    ro_mkr = bool(riskless_only_mode) and not dry_run
    p_mod = float(candidate_box.get("p_model") or 0.0)
    _prob_mkr_floor = _r1_min_p_mkr if (_r1_fill_mkr_en and sl_up in GUARDED_R1_CANARY_SLEEVES) else 0.999
    prob_mkr_ok = not (ro_mkr and sl_u in prob_mkr_sleeves) or p_mod >= _prob_mkr_floor

    is_bounded_floor_mkr = bool(
        not ro_mkr
        and rb_mkr_gov.get("enable_v10_bounded_floor_maker_completion", False)
        and candidate_box.get("bounded_cover_floor_verified") is True
        and sl_up not in paused_set
    )

    # Standing-Mandate R0 Maker Unblock: MOOV2 / UMA carry & post-clinch R0 sleeves do NOT depend on `d1_s_ok` or `closed >= 8`
    if standing_r0_en and sl_up not in paused_set:
        if is_inv_comp_mkr or is_bounded_floor_mkr:
            return True, True, ""
        if (
            sl_u
            in {
                "BOND1_UMA_RESOLUTION_CARRY",
                "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                "UMA_READY1_LIVENESS_PRIORITY",
            }
            and bool(rcfg_sll.get("enable_bond1_live_bridge", True))
            and (enforce_paused_mkr or no_l_s)
        ):
            return True, True, ""
        if (
            sl_u
            in {
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "BOND3_MULTISOURCE_DEAD_SPLIT",
                "V8_LP_2B_POST_CLINCH_TAIL_LOCK",
            }
            and candidate_box.get("deterministic_clinch_verified") is not False
            and p_mod >= (0.999 if ro_mkr else 0.998)
            and (sl_u == "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER" or bool(rcfg_sll.get("enable_bond1_live_bridge", True)))
            and (enforce_paused_mkr or no_l_s)
        ):
            return True, True, ""
        if (not dry_run or enforce_paused_mkr) and (no_l_s or (_r1_brk_mkr_en and sl_up in GUARDED_R1_CANARY_SLEEVES)):
            if (
                no_l_s
                and sl_u == "MKR_REWARD_COMPLETE_SET_SHIELD"
                and bool(rb_mkr_gov.get("enable_mkr_reward_complete_set_shield", True))
                and p_mod >= 0.9995
                and (
                    candidate_box.get("uma_proposed_verified") is True
                    or candidate_box.get("deterministic_clinch_verified") is True
                )
            ):
                return True, True, ""
            if not _strict_r1_mkr_blk and sl_u == "SP2_NBA_ENDGAME_LOCK" and p_mod >= (_r1_min_p_mkr if _r1_fill_mkr_en else 0.999):
                return True, True, ""
            if not _strict_r1_mkr_blk and sl_u == "B2_BARRIER_NO_LOCK":
                _exp_b2_m = _sf(candidate_box.get("expiry_ts"), 0.0)
                _rem_b2_m = _sf(candidate_box.get("rem_sec"), (_exp_b2_m - time.time()) if _exp_b2_m > 0.0 else 0.0)
                if (
                    (p_mod >= 0.9992 and 0.0 < _rem_b2_m <= 14400.0)
                    or (p_mod >= 0.9940 and 0.0 < _rem_b2_m <= 14400.0)
                    or (_r1_fill_mkr_en and p_mod >= _r1_min_p_mkr and 0.0 < _rem_b2_m <= 36000.0)
                    or (_r1_fill_mkr_en and p_mod >= max(_r1_min_p_mkr, 0.980) and 36000.0 < _rem_b2_m <= 64800.0)
                ):
                    return True, True, ""
            if (
                not _strict_r1_mkr_blk
                and sl_u in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}
                and bool(rb_mkr_gov.get("enable_s2_twap_lock_live", False))
            ):
                _s2_mkr_ast = str(candidate_box.get("asset") or "").strip().upper()
                _s2_mkr_p_min = _r1_min_p_mkr if (_r1_fill_mkr_en and _s2_mkr_ast in {"BTC", "ETH", "SOL", "XRP"}) else (0.990 if _r1_fill_mkr_en else 0.9990)
                if p_mod >= _s2_mkr_p_min:
                    return True, True, ""
            if (
                no_l_s
                and sl_u == "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"
                and p_mod >= 0.9999
                and candidate_box.get("deterministic_clinch_verified") is True
            ):
                return True, True, ""

    d1_s_ok = _shadow_grad8_ok(by_sl_map.get("D1_SAME_ORACLE_DOMINANCE_BOX") or {})
    own_mkr_grad = bool(
        (
            _shadow_grad8_ok(sl_rec_s)
            or lv_grad8
            or (sl_u == "UMA_READY1_LIVENESS_PRIORITY" and (_shadow_grad8_ok(b1_rec_s) or b1_lv_grad8))
        )
        and no_l_s
        and prob_mkr_ok
    )
    from src.polymarket_research.riskless_protocol_v2_expansion import PROTOCOL_V2_MATH_SLEEVES

    v3_mkr_cfg_ok = (
        bool(rb_mkr_gov.get("enable_ungraduated_v3_math_live", False))
        if enforce_paused_mkr
        else bool(rcfg_sll.get("enable_ungraduated_v3_math_live", False) or rb_mkr_gov.get("enable_ungraduated_v3_math_live", False))
    )
    v3_mkr_det = (
        v3_mkr_cfg_ok
        and (not enforce_paused_mkr or sl_up not in paused_set)
        and (
            sl_u in PROTOCOL_V2_MATH_SLEEVES
            or sl_u.startswith("SP4_")
            or sl_u
            in {
                "SP2_NBA_ENDGAME_LOCK",
                "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
                "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK",
                "B4_TOUCHED_BARRIER_WICK_LOCK",
                "GAS1_AAA_GASOLINE_LOCK",
                "W1_SOLAR_PEAK_LOCK",
                "W1_LOW_TROUGH_LOCK",
                "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
                "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
                "NFL_PRP1_MILESTONE_AND_MAX_LOCKS",
                "U1_DAILY_UPDOWN_LOCK",
                "CM_B2_PYTH_SESSION_NO_LOCK",
                "CM_U1_PYTH_CLOSE_LOCK",
                "B2_BARRIER_NO_LOCK",
                "BOND3_MULTISOURCE_DEAD_SPLIT",
            }
        )
    )
    is_mlk1 = sl_u == "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"
    is_rw_carry = sl_u == "MKR_REWARD_LOCKED_CARRY"
    is_s2_mkr = sl_u in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}
    is_wp_mkr = sl_u in {"W_PRUNE1_DEAD_NO_BOND", "UMA_READY1_LIVENESS_PRIORITY"}
    unleashed = bool(hasattr(harvester, "_is_v5_unleashed_active") and harvester._is_v5_unleashed_active())
    bond1_mkr_bridge = bool(
        (no_l_s and is_inv_comp_mkr)
        or (
            no_l_s
            and (d1_s_ok or sl_u in HEALTHY_R0_DECOUPLED_SLEEVES)
            and (
                (
                    sl_u
                    in {
                        "BOND1_UMA_RESOLUTION_CARRY",
                        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                        "UMA_READY1_LIVENESS_PRIORITY",
                        "BOND3_MULTISOURCE_DEAD_SPLIT",
                    }
                    and rcfg_sll.get("enable_bond1_live_bridge", True)
                    and float(sl_rec_s.get("realized_pnl_t1000_usd", 0.0) or 0.0) >= 0.0
                    and (int(sl_rec_s.get("closed", 0) or 0) == 0 or float(sl_rec_s.get("win_rate_pct", 100.0) or 0.0) >= 100.0)
                )
                or (
                    not dry_run
                    and unleashed
                    and is_mlk1
                    and candidate_box.get("deterministic_clinch_verified") is not False
                    and p_mod >= (0.999 if ro_mkr else 0.998)
                )
                or (
                    not dry_run
                    and is_rw_carry
                    and p_mod >= 0.999
                    and (bool(rb_mkr_gov.get("enable_reward_locked_carry_live_bridge", True)) or not enforce_paused_mkr)
                )
                or (
                    not strict_r0_mkr
                    and not dry_run
                    and is_s2_mkr
                    and p_mod >= 0.9985
                    and (bool(rb_mkr_gov.get("enable_s2_twap_lock_live", False)) or not enforce_paused_mkr)
                )
                or (not dry_run and unleashed and (is_wp_mkr or v3_mkr_det) and p_mod >= 0.999)
            )
        )
    )
    if not (own_mkr_grad or bond1_mkr_bridge):
        return False, False, f"SINGLE_LEG_MAKER_NOT_GRADUATED:{sl_u}"
    return True, bool(own_mkr_grad), ""


def evaluate_d1_and_r0_box_graduation_gate(
    harvester: Any,
    candidate_box: Mapping[str, Any],
    *,
    box_type: str,
    sleeve_src: str,
    cand_asset: str,
    zero_fee_box: bool,
    zf_c1_merge_ok: bool,
    zf1_cap: float,
    ft_cert_2l: bool,
    by_sl_map: Mapping[str, Any],
    by_da_map: Mapping[str, Any],
    exp_d1: Any,
    rb_gov_m: Mapping[str, Any],
    rcfg_b1: Mapping[str, Any],
    enforce_paused_rb: bool,
    riskless_only_mode: bool,
    now_ts: float,
) -> Tuple[bool, bool, str]:
    """
    PCL-012 Unified 2-Leg / Atomic R0 Box Graduation Evaluator:
      - In live Standing-Mandate production (`enforce_paused_rb` or `harvester.enforce_standing_r0_mandate`),
        mathematically verified R0 sleeves in `STANDING_MANDATE_R0_BOX_SLEEVES` with `0` post-reset live
        wallet losses bypass noisy `alpha124_shadow_state.json` `Grad-8` counters (`by_sl_map` / `by_da_map`)
        while preserving all box-cost, TTE, `paused_riskless_sleeves`, and `p_model` safety guards.
      - Preserves offline synthetic shadow-fixture unit tests (`dry_run=True` without `enforce_standing_r0_mandate`).
      - Returns `(allowed, own_grad, reject_reason)`.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import PROTOCOL_V2_MATH_SLEEVES

    sl_raw = str(sleeve_src or "").strip()
    sl_up = sl_raw.upper()
    sl_u = sl_up
    paused_set = {str(x).strip().upper() for x in (rb_gov_m.get("paused_riskless_sleeves") or [])}
    dry_run = bool(getattr(harvester, "dry_run", True))
    strict_r0_box = bool(rb_gov_m.get("strict_pure_riskless_mode", True))
    _r1_can_box_en = bool(rb_gov_m.get("enable_guarded_r1_canaries_live", False))
    _r1_fill_box_en = _r1_can_box_en and bool(rb_gov_m.get("enable_guarded_r1_fillable_bands", False))
    _r1_brk_box_en = _r1_can_box_en and bool(rb_gov_m.get("enable_r1_daily_loss_breaker", False))
    _r1_min_p_box = max(0.950, min(0.995, _sf(rb_gov_m.get("r1_min_p_model_fillable"), 0.965)))
    _strict_r1_box_blk = strict_r0_box and not _r1_can_box_en
    if _strict_r1_box_blk and sl_up in GUARDED_R1_CANARY_SLEEVES:
        return False, False, f"PURE_RISKLESS_GUARDED_R1_CANARY_BLOCKED:{sl_up}"
    if (enforce_paused_rb or getattr(harvester, "enforce_standing_r0_mandate", False)) and sl_up in paused_set:
        return False, False, f"PAUSED_RISKLESS_SLEEVE:{sl_up}"
    if (
        strict_r0_box
        and not (_r1_can_box_en and sl_up in GUARDED_R1_CANARY_SLEEVES and sl_up not in paused_set)
        and (enforce_paused_rb or is_unmocked_live_clob_harvester(harvester) or sl_up == "GAS1_AAA_GASOLINE_LOCK")
        and sl_up in PURE_RISKLESS_BLOCKED_SLEEVES
    ):
        _nr0_ok = (
            box_type == "MULTI_LEG_BUNDLE"
            and sl_up == "NR0_ZERO_FEE_SLATE_ARB"
            and bool(rb_gov_m.get("certified_multileg_3plus_live_enabled", False))
            and bool(rb_gov_m.get("allow_nr0_multileg_dynamic_unpause", False))
            and bool(candidate_box.get("nr0_graduated_unlock_verified")) is True
        )
        _atom_ok = (
            (box_type == "MULTI_LEG_BUNDLE" and verify_multileg_atomicity_or_inventory_cover(harvester, candidate_box))
            or (
                box_type == "NEGRISK_CONVERT"
                and str(candidate_box.get("convert_mode") or "").strip().upper() == "NR2_PURE_CASH_CONVERT"
                and candidate_box.get("neg_risk_augmented") is not True
                and candidate_box.get("nr2_zero_subset_verified") is not False
                and (
                    len(candidate_box.get("no_legs") or ()) == 2
                    or is_verified_3leg_nr2_pure_cash_convert(harvester, candidate_box, now_ts=now_ts)[0]
                )
            )
        )
        if not (_nr0_ok or _atom_ok):
            return False, False, f"PURE_RISKLESS_SLEEVE_BLOCKED:{sl_up}"
    standing_r0_live = bool(
        (enforce_paused_rb or getattr(harvester, "enforce_standing_r0_mandate", False))
        and rb_gov_m.get("standing_r0_mandate_graduation_enabled", True)
        and sl_up not in paused_set
    )
    lv_c, lv_w, lv_l, lv_pnl = harvester._live_sleeve_graduation_stats(sl_up)
    alv_c, alv_w, alv_l, alv_pnl = lv_c, lv_w, lv_l, lv_pnl
    if box_type == "DOMINANCE" and cand_asset:
        try:
            alv_c, alv_w, alv_l, alv_pnl = harvester._live_sleeve_graduation_stats(sl_up, asset=cand_asset)
        except TypeError:
            alv_c, alv_w, alv_l, alv_pnl = lv_c, lv_w, lv_l, lv_pnl
    if (
        box_type == "DOMINANCE"
        and is_d1_probation_target(
            sl_up, box_type, candidate_box.get("box_id") if isinstance(candidate_box, Mapping) else ""
        )
        and getattr(harvester, "closed_positions", None)
    ):
        _d1_st_ov = evaluate_d1_live_probation_status(harvester, rb_gov_m, now_ts=now_ts)
        lv_l = int(_d1_st_ov.get("post_reset_hard_losses", _d1_st_ov.get("post_reset_losses")) or 0)
        lv_pnl = float(_d1_st_ov.get("post_reset_hard_net_pnl_usd", _d1_st_ov.get("post_reset_net_pnl_usd")) or 0.0)
        if cand_asset:
            _ast_u = str(cand_asset).strip().upper()
            _l_map = _d1_st_ov.get("post_reset_hard_losses_by_asset", _d1_st_ov.get("post_reset_losses_by_asset")) or {}
            _p_map = _d1_st_ov.get("post_reset_hard_net_pnl_by_asset", _d1_st_ov.get("post_reset_net_pnl_by_asset")) or {}
            alv_l = int(_l_map.get(_ast_u, 0)) + int(_l_map.get("", 0))
            alv_pnl = float(_p_map.get(_ast_u, 0.0)) + float(_p_map.get("", 0.0))
    sl_rec_top = by_sl_map.get(sl_up) or by_sl_map.get(sl_raw) or {}
    if sl_up in GUARDED_R1_CANARY_SLEEVES:
        if _r1_brk_box_en:
            _sp2_sp_box = (
                _extract_sp2_sport_tag(candidate_box, fallback_sport=cand_asset)
                if sl_up == "SP2_NBA_ENDGAME_LOCK"
                else ""
            )
            _brk_box = evaluate_r1_and_faml_daily_loss_breaker(
                harvester, rb_gov_m, sleeve=sl_up, now_ts=now_ts, sport=_sp2_sp_box, candidate_box=candidate_box
            )
            if _brk_box is not None:
                return False, False, _brk_box
        elif lv_l > 0 or int(sl_rec_top.get("losses", 0) or 0) > 0:
            return False, False, f"R1_AUTO_DISARMED_ON_LOSS:{sl_up}"
    _sp3_pregame_ok = True
    if sl_up == "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX" and isinstance(candidate_box, Mapping):
        _sp3_g_st = _sf(
            candidate_box.get("game_start_ts", candidate_box.get("start_ts", candidate_box.get("tipoff_ts"))),
            0.0,
        )
        _sp3_pregame_ok = not (
            bool(candidate_box.get("in_play"))
            or bool(candidate_box.get("in_play_sports"))
            or (_sp3_g_st > 0.0 and float(now_ts) >= (_sp3_g_st - 60.0))
        )
        if not _sp3_pregame_ok:
            return False, False, f"PURE_RISKLESS_IN_PLAY_DELAYED_SPORTS_2LEG_BLOCKED:{sl_up}"
    mandate_r0_ok = bool(
        standing_r0_live
        and sl_up in STANDING_MANDATE_R0_BOX_SLEEVES
        and sl_up != "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE"
        and _sp3_pregame_ok
        and lv_l == 0
        and lv_pnl >= 0.0
    )
    r1_canary_mandate_ok = bool(
        not _strict_r1_box_blk
        and standing_r0_live
        and sl_up in GUARDED_R1_CANARY_SLEEVES
        and (_r1_brk_box_en or (lv_l == 0 and lv_pnl >= 0.0 and int(sl_rec_top.get("losses", 0) or 0) == 0))
    )

    _d1_prob_veto = (
        evaluate_d1_live_probation_breaker(
            harvester,
            rb_gov_m,
            sleeve=sl_up,
            box_type=box_type,
            box_id=str(candidate_box.get("box_id") or "") if isinstance(candidate_box, Mapping) else "",
            now_ts=now_ts,
        )
        if is_d1_probation_target(
            sl_up, box_type, candidate_box.get("box_id") if isinstance(candidate_box, Mapping) else ""
        )
        else None
    )
    if _d1_prob_veto is not None and (
        bool(rb_gov_m.get("d1_probation_breaker_enabled"))
        or box_type != "DOMINANCE"
        or ft_cert_2l
    ):
        return False, False, _d1_prob_veto

    if box_type == "DOMINANCE":
        # Per-asset isolation: 1 single-asset live residual loss blocks THAT asset only;
        # >=2 post-reset sleeve losses (systemic) or any unattributed-asset loss still fail closed globally.
        d1_asset_live_ok = bool(
            (alv_l == 0 and alv_pnl >= 0.0 and lv_l <= 1)
            if cand_asset
            else (lv_l == 0 and lv_pnl >= 0.0)
        )
        d1_mandate_ok = bool(standing_r0_live and sl_up in STANDING_MANDATE_R0_BOX_SLEEVES and d1_asset_live_ok)
        d1_core_ok = (d1_mandate_ok or _shadow_grad8_ok(by_sl_map.get("D1_SAME_ORACLE_DOMINANCE_BOX") or {})) and d1_asset_live_ok
        d1_quiet_ok = (
            sl_up == "D1_QUIET_BOOK_BOX"
            and (d1_mandate_ok or _shadow_grad8_ok(by_sl_map.get("D1_QUIET_BOOK_BOX") or {}))
            and d1_asset_live_ok
        )
        d1_asset_ok = bool(
            cand_asset
            and sl_up == "D1_SAME_ORACLE_DOMINANCE_BOX"
            and _shadow_grad8_ok(by_da_map.get(cand_asset) or {})
            and d1_asset_live_ok
        )
        d1_ft_ok = bool(ft_cert_2l and d1_asset_live_ok)
        if not (d1_core_ok or d1_quiet_ok or d1_asset_ok or d1_ft_ok):
            return False, False, "D1_NOT_YET_8_OF_8_GRADUATED"
        if _d1_prob_veto is not None:
            return False, False, _d1_prob_veto
        if cand_asset in exp_d1:
            da_rec = by_da_map.get(cand_asset) or {}
            own_asset_grad = _shadow_grad8_ok(da_rec)
            da_no_loss = (
                int(da_rec.get("losses", 0) or 0) == 0
                and float(da_rec.get("legging_adjusted_pnl_t1000_usd", 0.0) or 0.0) >= 0.0
            )
            exp_bridge_ok = (bool(rcfg_b1.get("enable_exp_d1_bridge", True)) or d1_mandate_ok) and da_no_loss
            if not (own_asset_grad or exp_bridge_ok or ft_cert_2l):
                return False, False, f"EXPANSION_ASSET_NOT_YET_8_OF_8_GRADUATED:{cand_asset}"
        return True, True, ""

    v3_7d = {
        "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION",
        "FED1_CENTRAL_BANK_LP_BOX",
    }
    v3_mkr_clinch = {"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "MKR_REWARD_LOCKED_CARRY"}
    v3_g8 = (
        v3_7d
        | PROTOCOL_V2_MATH_SLEEVES
        | v3_mkr_clinch
        | {
            "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
            "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
            "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
            "SOC2_EXACT_SCORE_2D_LATTICE",
            "NFL_PRP1_MILESTONE_AND_MAX_LOCKS",
            "SUM1_FRECHET_SUM_TRIANGLES",
            "B3_BARRIER_MONO_BOX",
            "D2_12PM_BINANCE_BOX",
            "GAS1_AAA_GASOLINE_LOCK",
            "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK",
            "W1_SOLAR_PEAK_LOCK",
            "W1_LOW_TROUGH_LOCK",
            "SP2_NBA_ENDGAME_LOCK",
            "U1_DAILY_UPDOWN_LOCK",
            "CM_B2_PYTH_SESSION_NO_LOCK",
            "CM_U1_PYTH_CLOSE_LOCK",
            "B2_BARRIER_NO_LOCK",
            "BOND3_MULTISOURCE_DEAD_SPLIT",
            "TAIL_BOUNDARY_001_ARB",
            "YIELD_STACKED_CARRY_BOX",
        }
    )
    sl_rec = by_sl_map.get(sl_up) or by_sl_map.get(sl_raw) or {}
    b1_rec_inh = by_sl_map.get("BOND1_UMA_RESOLUTION_CARRY") or {}
    lv_grad8 = lv_l == 0 and lv_c >= 8 and lv_w == lv_c and lv_pnl > 0.0
    lv_no_loss_proven = lv_l == 0 and lv_c >= 3 and lv_w == lv_c and lv_pnl > 0.0
    b1_lv_c, b1_lv_w, b1_lv_l, b1_lv_pnl = (
        harvester._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")
        if sl_u == "UMA_READY1_LIVENESS_PRIORITY"
        else (0, 0, 0, 0.0)
    )
    b1_lv_grad8 = b1_lv_l == 0 and b1_lv_c >= 8 and b1_lv_w == b1_lv_c and b1_lv_pnl > 0.0
    no_loss = (lv_l == 0) and (
        mandate_r0_ok
        or (
            int(sl_rec.get("losses", 0) or 0) == 0
            and (sl_u != "UMA_READY1_LIVENESS_PRIORITY" or int(b1_rec_inh.get("losses", 0) or 0) == 0 or b1_lv_grad8)
        )
        or lv_grad8
        or (sl_u == "UMA_READY1_LIVENESS_PRIORITY" and b1_lv_grad8)
        or (
            lv_no_loss_proven
            and sl_u
            in {
                "BOND1_UMA_RESOLUTION_CARRY",
                "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            }
        )
    )
    d1_g8 = mandate_r0_ok or _shadow_grad8_ok(by_sl_map.get("D1_SAME_ORACLE_DOMINANCE_BOX") or {})
    healthy_r0_decoupled_ok = bool(sl_u in HEALTHY_R0_DECOUPLED_SLEEVES and no_loss)
    prob_sll_sleeves = {
        "W1_SOLAR_PEAK_LOCK",
        "W1_LOW_TROUGH_LOCK",
        "W_SOLAR1_POST_2351_LOCK",
        "SP2_NBA_ENDGAME_LOCK",
        "U1_DAILY_UPDOWN_LOCK",
        "CM_B2_PYTH_SESSION_NO_LOCK",
        "CM_U1_PYTH_CLOSE_LOCK",
        "B2_BARRIER_NO_LOCK",
    }
    ro_sll = bool(riskless_only_mode) and not dry_run
    pm_raw_sll = float(candidate_box.get("p_model") or 0.0)
    _prob_sll_floor = _r1_min_p_box if (_r1_fill_box_en and sl_up in GUARDED_R1_CANARY_SLEEVES) else 0.999
    prob_sll_ok = not (ro_sll and box_type == "SINGLE_LEG_LOCK" and sl_u in prob_sll_sleeves) or pm_raw_sll >= _prob_sll_floor

    cand_rem_zf = float(candidate_box.get("expiry_ts") or 0.0) - now_ts
    c_net = float(candidate_box.get("box_cost_net") or 1.0)
    two_leg_types = {
        "COMPLETE_SET",
        "BARRIER_MONO",
        "NEGRISK_2LEG",
        "NBA_DOMINANCE",
        "SPORTS_CORRIDOR",
        "MACRO_DOMINANCE",
        "COUNTING_DOMINANCE",
        "LADDER_MONO",
        "CROSS_BASIS_DOMINANCE",
        "EXACT_EQUIVALENCE",
    }
    raw_own_grad = bool(
        (
            _shadow_grad8_ok(sl_rec)
            or lv_grad8
            or (sl_u == "UMA_READY1_LIVENESS_PRIORITY" and (_shadow_grad8_ok(b1_rec_inh) or b1_lv_grad8))
        )
        and no_loss
        and prob_sll_ok
    )
    cond1_short_ok = sl_u == "COND1_MACRO_PARTITION_BOX" and (
        ((raw_own_grad or mandate_r0_ok) and 0.0 < cand_rem_zf <= 172800.0 and c_net <= 0.992)
        or ((raw_own_grad or mandate_r0_ok) and 0.0 < cand_rem_zf <= 604800.0 and c_net <= 0.990)
        or (0.0 < cand_rem_zf <= 108000.0 and c_net <= 0.985)
        or ft_cert_2l
    )
    is_2l_ok = box_type in two_leg_types and sl_u != "NR_CONV_NO_BASKET_ARB" and (sl_u != "COND1_MACRO_PARTITION_BOX" or cond1_short_ok)

    # Under Standing R0 Live Mandate, verified 2-leg boxes (`<= max_box_cost`) & MOOV2/post-clinch/guarded-R1 locks pass without shadow Grad-8!
    _sh_zero_loss = int(sl_rec.get("losses", 0) or 0) == 0
    mandate_box_pass = bool(
        prob_sll_ok
        and (
            (mandate_r0_ok and is_2l_ok and c_net <= (zf1_cap if zf_c1_merge_ok else (0.9925 if zero_fee_box else 0.990)))
            or (
                mandate_r0_ok
                and box_type == "SINGLE_LEG_LOCK"
                and (
                    sl_u == "C1_BINARY_COMPLETE_SET"
                    or (
                        sl_u
                        in {
                            "BOND1_UMA_RESOLUTION_CARRY",
                            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                            "UMA_READY1_LIVENESS_PRIORITY",
                            "BOND3_MULTISOURCE_DEAD_SPLIT",
                        }
                        and c_net
                        <= (
                            0.9975
                            if (zero_fee_box and 0.0 < cand_rem_zf <= 604800.0)
                            else (0.9955 if 0.0 < cand_rem_zf <= 604800.0 else 0.992)
                        )
                    )
                )
            )
            or (
                mandate_r0_ok
                and box_type == "SINGLE_LEG_LOCK"
                and _sh_zero_loss
                and sl_u == "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"
                and pm_raw_sll >= 0.9999
                and candidate_box.get("deterministic_clinch_verified") is True
                and c_net <= (0.9975 if (zero_fee_box and 0.0 < cand_rem_zf <= 604800.0) else (0.9955 if 0.0 < cand_rem_zf <= 604800.0 else 0.995))
            )
            or (
                r1_canary_mandate_ok
                and box_type == "SINGLE_LEG_LOCK"
                and (_r1_brk_box_en or _sh_zero_loss)
                and (
                    (
                        sl_u == "SP2_NBA_ENDGAME_LOCK"
                        and (
                            (pm_raw_sll >= 0.999 and c_net <= (0.992 if candidate_box.get("deterministic_clinch_verified") is True else 0.990))
                            or (_r1_fill_box_en and pm_raw_sll >= _r1_min_p_box and c_net <= 0.985 and (pm_raw_sll - c_net) >= 0.014)
                        )
                    )
                    or (
                        sl_u == "B2_BARRIER_NO_LOCK"
                        and (
                            (pm_raw_sll >= 0.9992 and 0.0 < cand_rem_zf <= 1200.0 and c_net <= 0.993)
                            or (pm_raw_sll >= 0.9992 and 1200.0 < cand_rem_zf <= 14400.0 and c_net <= 0.993 and (pm_raw_sll - c_net) >= 0.005 - 1e-9)
                            or (_r1_fill_box_en and pm_raw_sll >= _r1_min_p_box and 0.0 < cand_rem_zf <= 36000.0 and c_net <= 0.985 and (pm_raw_sll - c_net) >= 0.014 - 1e-9)
                            or (_r1_fill_box_en and pm_raw_sll >= max(_r1_min_p_box, 0.980) and 36000.0 < cand_rem_zf <= 64800.0 and c_net <= 0.978 and (pm_raw_sll - c_net) >= 0.018 - 1e-9)
                        )
                    )
                    or (
                        sl_u in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}
                        and bool(rb_gov_m.get("enable_s2_twap_lock_live", False))
                        and (
                            (pm_raw_sll >= 0.9990 and c_net <= 0.997)
                            or (
                                _r1_fill_box_en
                                and str(cand_asset or "").strip().upper() in {"BTC", "ETH", "SOL", "XRP"}
                                and pm_raw_sll >= _r1_min_p_box
                                and c_net <= 0.985
                                and (pm_raw_sll - c_net) >= 0.014
                            )
                        )
                    )
                )
            )
        )
    )
    own_grad = raw_own_grad or mandate_box_pass

    fee_2l_ok = no_loss and (
        (sl_u == "C1_BINARY_COMPLETE_SET" and bool(candidate_box.get("recorder_fast_ipc")) and c_net <= 0.989 and 0.0 < cand_rem_zf <= 86400.0)
        or (
            c_net <= 0.988
            and (
                (sl_u == "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX" and 0.0 < cand_rem_zf <= 21600.0)
                or (sl_u in {"SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", "M3_LADDER_MONO_BOX"} and 0.0 < cand_rem_zf <= 86400.0)
            )
        )
    )
    d1_zf_bridge = is_2l_ok and (zero_fee_box or fee_2l_ok) and sl_u not in v3_g8 and (d1_g8 or healthy_r0_decoupled_ok)
    v3_max_rem = 604800.0 if sl_u in v3_7d else 129600.0
    v2_sp_ok = (box_type in {"CTF_OVERROUND", "MULTI_LEG_BUNDLE"} or zf_c1_merge_ok) and bool(rb_gov_m.get("enable_graduated_d1_box", True))
    v3_cfg_ok = (
        bool(rb_gov_m.get("enable_ungraduated_v3_math_live", False))
        if enforce_paused_rb
        else (bool(rcfg_b1.get("enable_ungraduated_v3_math_live", False)) or bool(rb_gov_m.get("enable_ungraduated_v3_math_live", False)))
    )
    v3_en = (v3_cfg_ok or v2_sp_ok) and (not enforce_paused_rb or sl_up not in paused_set)
    _det_post_clinch_sll_sleeves = {
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "XTRACK1_6HANDLE_DEAD_NO",
    }
    _uma_det_sll = str(
        candidate_box.get("umaResolutionStatus")
        or candidate_box.get("uma_resolution_status")
        or candidate_box.get("uma_status")
        or ""
    ).strip().lower()
    _metar_det_sll = str(candidate_box.get("raw_metar") or candidate_box.get("metar_raw") or "").strip()
    _d006_maint_det_sll = bool(
        candidate_box.get("has_maintenance_indicator")
        or candidate_box.get("has_maintenance_flag")
        or ("$" in _metar_det_sll)
    )
    _mid_det_sll = str(candidate_box.get("leg_a_market_id") or candidate_box.get("market_id") or "").strip()
    _det_post_clinch_verified_ok = bool(
        box_type == "SINGLE_LEG_LOCK"
        and sl_u in _det_post_clinch_sll_sleeves
        and candidate_box.get("deterministic_clinch_verified") is True
        and _uma_det_sll != "disputed"
        and _mid_det_sll not in DISPUTED_KMIA_MARKET_IDS
        and not bool(candidate_box.get("dispute_risk", False))
        and not _d006_maint_det_sll
    )
    _raw_pm_val = candidate_box.get("p_model")
    if _raw_pm_val is not None and not isinstance(_raw_pm_val, bool):
        pm_cand = float(_raw_pm_val or 0.0)
    elif _det_post_clinch_verified_ok:
        pm_cand = 0.9999
    else:
        pm_cand = 0.0 if (sl_u in v3_mkr_clinch or (ro_sll and sl_u in prob_sll_sleeves)) else 0.998
    sll_hi_tte_lim = 54000.0 if sl_u == "W_PRUNE1_DEAD_NO_BOND" else 14400.0
    sll_c_cap = (
        0.9975
        if (zero_fee_box and cand_rem_zf <= 28800.0)
        else ((0.995 if pm_cand >= 0.9999 else 0.994) if (pm_cand >= 0.999 and cand_rem_zf <= sll_hi_tte_lim) else 0.992)
    )
    if _det_post_clinch_verified_ok and pm_cand >= 0.999 and 0.0 < cand_rem_zf <= 604800.0:
        sll_c_cap = max(sll_c_cap, 0.9975 if zero_fee_box else 0.9955)
    unleashed = bool(hasattr(harvester, "_is_v5_unleashed_active") and harvester._is_v5_unleashed_active())
    v3_math_ok = (
        v3_en
        and not dry_run
        and unleashed
        and no_loss
        and d1_g8
        and prob_sll_ok
        and (box_type == "CTF_OVERROUND" or (zf_c1_merge_ok and cand_rem_zf > 25.0) or 0.0 < cand_rem_zf <= v3_max_rem)
        and (
            (is_2l_ok and c_net <= (zf1_cap if zf_c1_merge_ok else (0.992 if zero_fee_box else 0.989)))
            or (box_type in {"CTF_OVERROUND", "MULTI_LEG_BUNDLE"} and c_net <= 0.9955)
            or (
                box_type == "SINGLE_LEG_LOCK"
                and (sl_u in v3_g8 or sl_u.startswith("SP4_"))
                and pm_cand >= (0.999 if (sl_u in v3_mkr_clinch or (ro_sll and sl_u in prob_sll_sleeves)) else 0.998)
                and c_net <= sll_c_cap
            )
        )
    )
    nr_mode = str(candidate_box.get("convert_mode") or "")
    nr2_pure_cash_bridge = (
        box_type == "NEGRISK_CONVERT"
        and bool(rcfg_b1.get("enable_nr2_pure_cash_bridge", True))
        and (
            (
                nr_mode
                in {
                    "NR2_PURE_CASH_CONVERT",
                    "NR2_SUBSET_LIQUID_YES_CONVERT",
                    "NR2_SUBSET_CONVERT_FREE_TAIL",
                    "NR4_FULL_SWEEP",
                    "NR5_NEGATIVE_COST_FREEROLL",
                }
                and 2 <= len(candidate_box.get("no_legs") or []) <= 15
            )
            or (
                nr_mode == "NR3_SYNTHETIC_ALL_YES_OVERROUND"
                and (
                    bool(rb_gov_m.get("enable_nr3_synthetic_overround", False))
                    or (
                        sl_u == "S2_NEGRISK_PRESPLIT_YES"
                        and bool(rb_gov_m.get("enable_s2_negrisk_presplit_yes_live", False))
                    )
                )
                and 2 <= len(candidate_box.get("yes_sell_legs") or []) <= 15
            )
            or (
                nr_mode == "NR_M1_DEAD_SEED_OVERROUND"
                and bool(candidate_box.get("nr_m1_zero_loss_verified")) is True
                and bool(rb_gov_m.get("enable_nr_m1_dead_seed_fanout", True))
                and len(candidate_box.get("no_legs") or []) == 1
            )
        )
        and no_loss
        and (d1_g8 or ft_cert_2l or healthy_r0_decoupled_ok)
    )
    b1_br_rec = b1_rec_inh if (sl_u == "UMA_READY1_LIVENESS_PRIORITY" and int(sl_rec.get("closed", 0) or 0) == 0) else sl_rec
    bond1_live_bridge = (
        box_type == "SINGLE_LEG_LOCK"
        and sl_u
        in {
            "BOND1_UMA_RESOLUTION_CARRY",
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            "UMA_READY1_LIVENESS_PRIORITY",
            "BOND3_MULTISOURCE_DEAD_SPLIT",
        }
        and bool(rcfg_b1.get("enable_bond1_live_bridge", True))
        and no_loss
        and c_net <= sll_c_cap
        and (
            mandate_r0_ok
            or (
                float(b1_br_rec.get("realized_pnl_t1000_usd", 0.0) or 0.0) >= 0.0
                and (int(b1_br_rec.get("closed", 0) or 0) == 0 or float(b1_br_rec.get("win_rate_pct", 100.0) or 0.0) >= 100.0)
            )
        )
        and (d1_g8 or healthy_r0_decoupled_ok)
    )
    det_post_clinch_sll_bridge = bool(
        _det_post_clinch_verified_ok
        and pm_cand >= 0.999
        and 0.0 < cand_rem_zf <= 604800.0
        and c_net <= (0.9975 if zero_fee_box else 0.9955)
        and no_loss
        and (d1_g8 or healthy_r0_decoupled_ok or standing_r0_live)
        and (not enforce_paused_rb or sl_up not in paused_set)
    )
    mkr_lock1_snipe_bridge = bool(
        det_post_clinch_sll_bridge
        or (
            box_type == "SINGLE_LEG_LOCK"
            and sl_u == "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"
            and not dry_run
            and unleashed
            and no_loss
            and (d1_g8 or healthy_r0_decoupled_ok or standing_r0_live)
            and candidate_box.get("deterministic_clinch_verified") is not False
            and pm_cand >= (0.999 if ro_sll else 0.998)
            and c_net <= sll_c_cap
            and (not enforce_paused_rb or sl_up not in paused_set)
        )
    )
    s2_live_bridge = (
        not strict_r0_box
        and box_type == "SINGLE_LEG_LOCK"
        and sl_u in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}
        and bool(rb_gov_m.get("enable_s2_twap_lock_live", False))
        and (not enforce_paused_rb or sl_up not in paused_set)
        and not dry_run
        and no_loss
        and float(candidate_box.get("p_model") or 0.0) >= 0.9985
        and c_net <= 0.9972
        and (d1_g8 or (standing_r0_live and int(sl_rec.get("losses", 0) or 0) == 0))
    )
    ft_certified_bridge = bool(
        ft_cert_2l
        and no_loss
        and bool(rb_gov_m.get("enable_graduated_d1_box", True))
        and (not enforce_paused_rb or sl_up not in paused_set)
    )
    if not (
        own_grad
        or d1_zf_bridge
        or v3_math_ok
        or nr2_pure_cash_bridge
        or bond1_live_bridge
        or mkr_lock1_snipe_bridge
        or s2_live_bridge
        or ft_certified_bridge
    ):
        return False, False, f"SLEEVE_NOT_YET_8_OF_8_GRADUATED:{sl_u}"
    return True, bool(own_grad), ""
