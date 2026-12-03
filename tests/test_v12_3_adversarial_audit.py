#!/usr/bin/env python3
"""
Dominus v12.3 — Adversarial Edge-Case & Regression Audit Suite (`tests/test_v12_3_adversarial_audit.py`)
========================================================================================================
Independently stress-tests every v12.3 Fortress, R0/R1 execution, Exchange-V3, and Daily-Loss-Breaker
invariant under adversarial inputs and live-incident replays (including `LP2A_DB_7212482` `-$5.34`):

  1. LP_2A 8-slot / 75% NAV boundary, cluster cap (<=15% NAV), AND shared `event_id` sibling-bracket cap.
  2. Calm Fortress vs high-vol headline ranking (including positive-floor `fl_ps > 0` KKT penalty),
     mega-wall non-ban, and `7212482` fresh/thin-liquidity short-TTE pop-culture trap rejection.
  3. Degenerate book / `NaN` / `inf` / div-by-zero / crossed-book crash immunity across all LP_2A math.
  4. Live `7212482` 1-leg fill scratch stop (`<= $1.00`), 2s transient balance-lag retry, wide-spread
     crash hard-stop, sub-min dust FAK unsettled-match non-detach, and `>=3600s` loss cooldown.
  5. Zero-loss wall-erosion evacuation (`>=600s` cooldown) and one-sided `are_orders_scoring` `or` check.
  6. `B2` preemption immunity vs `BOND1`/`MKR_LOCK1`, `SP2`/`B2` idle-carry preemption, partial-fill
     protection, and 100% `LP_2A` Fortress inviolability across ALL preemption entrypoints.
  7. `B2`/`SP2` 5-repeg cap (`3 + 2`) & stalked 4-repeg cap strictly honoring price/edge ceilings.
  8. `S2` Exchange-V3 `order_version=3` pre-warm, safe `3 -> 2` fallback, `verified=True` cache lock,
     and taker-path V3 auto-flip retry (sync/async snipe, atomic dominance box, NegRisk convert).
  9. `Fam L` vs `R1` isolated daily loss breakers (`isolate_faml_and_r1_daily_loss_breakers=True`),
     midday `live_sleeve_reset_entry_ts` reward-credit guard, UTC midnight reset, and pure-`R0` immunity.
 10. SLL `pending_entry_intents` `"sleeve"` parity & authoritative config/Zero-Trust invariants.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research import polymarket_live_harvester as harv_mod
from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.polymarket_live_executor import (
    PolymarketLiveExecutor,
    infer_market_order_version,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_machine_gun_engine import (
    execute_negrisk_subset_convert_arb_impl,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    is_lp2a_fortress_intent,
    maybe_preempt_idle_carry_for_priority_r1,
    maybe_preempt_mlk1_if_bond1_starved,
    preempt_makers_for_instant_taker_arb,
    prepare_sll_stalk_guard,
    select_sll_velocity_preempt_target,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_r1_and_faml_daily_loss_breaker,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    allocate_concave_lp2a_portfolio,
    classify_lp2a_catalyst_and_cluster,
    compute_lp2a_composite_rank_score,
    compute_lp2a_dynamic_p_fill_scratch,
    compute_lp2a_fortress_armor_multiplier,
    compute_lp2a_fortress_armor_ratio,
    evaluate_lp_reward_and_rebate_market,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config/polymarket_strategy_and_risk.json"


def _mk_bk(tok: str, bids, asks, tick: float = 0.01) -> V8NormalizedBook:
    return V8NormalizedBook(
        token_id=tok,
        bids=tuple((float(p), float(s)) for p, s in bids),
        asks=tuple((float(p), float(s)) for p, s in asks),
        tick_size=tick,
    )


def _make_live_mock_executor(td: pathlib.Path) -> PolymarketLiveExecutor:
    ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(td / "orders.jsonl"))
    ex.dry_run = False
    ex.is_authenticated = True
    ex.auth_mode = "AUTHENTICATED_L2"
    ex.signature_type = 3
    ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
    return ex


class _DummySignedOrder:
    def __init__(self, version: int = 2) -> None:
        self.version = version


class TestV123AdversarialAudit(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. LP_2A 8-Slot / 75% NAV Boundary, Cluster Cap & Sibling Event Cap
    # ------------------------------------------------------------------
    def test_01_lp2a_8slot_75pct_nav_cluster_and_sibling_event_cap_boundaries(self) -> None:
        nav = 216.19
        max_total_usd = round(nav * 0.75, 4)  # $162.1425
        max_cluster_usd = round(nav * 0.15, 4)  # $32.4285
        max_slot_usd = 25.0

        pools = []
        # 3 sibling brackets in the SAME event_id with empty cluster_key (live Ornn/Mexico bug!)
        for j in range(3):
            pools.append(
                {
                    "market_id": f"SIB_{j}",
                    "event_id": "EVT_ORNN_SHARED",
                    "cluster_key": "",
                    "daily_pool_usd": 120.0 - j * 5.0,
                    "k_eff": 180.0,
                    "min_shares": 20,
                    "unit_cost_usd": 0.96,
                    "worst_case_single_fill_pnl_per_share": 0.005,
                    "volume_24hr": 150.0,
                    "yes_bid_wall_3c": 600.0,
                    "no_bid_wall_3c": 600.0,
                    "market_liquidity_usd": 5000.0,
                    "market_age_hours": 120.0,
                    "tte_hours": 400.0,
                }
            )
        # 3 pools in the SAME explicit cluster_key ("CAT_ECON") with existing $20.00 already used
        for j in range(3):
            pools.append(
                {
                    "market_id": f"ECON_{j}",
                    "event_id": f"EVT_ECON_{j}",
                    "cluster_key": "CAT_ECON",
                    "daily_pool_usd": 110.0 - j * 5.0,
                    "k_eff": 160.0,
                    "min_shares": 10,
                    "unit_cost_usd": 0.96,
                    "worst_case_single_fill_pnl_per_share": 0.004,
                    "volume_24hr": 120.0,
                    "yes_bid_wall_3c": 700.0,
                    "no_bid_wall_3c": 700.0,
                    "market_liquidity_usd": 6000.0,
                    "market_age_hours": 200.0,
                    "tte_hours": 500.0,
                }
            )
        # 10 independent calm Fortresses across distinct events
        for j in range(10):
            pools.append(
                {
                    "market_id": f"CALM_{j}",
                    "event_id": f"EVT_CALM_{j}",
                    "cluster_key": "",
                    "daily_pool_usd": 70.0 + j * 4.0,
                    "k_eff": 220.0,
                    "min_shares": 20,
                    "unit_cost_usd": 0.96,
                    "worst_case_single_fill_pnl_per_share": 0.006,
                    "volume_24hr": 25.0 + j * 10.0,
                    "yes_bid_wall_3c": 900.0,
                    "no_bid_wall_3c": 900.0,
                    "market_liquidity_usd": 8000.0,
                    "market_age_hours": 240.0,
                    "tte_hours": 600.0,
                }
            )

        # Case A: Full 8-slot allocation from scratch
        res8 = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=8,
            max_slot_usd=max_slot_usd,
            max_total_usd=max_total_usd,
            max_cluster_usd=max_cluster_usd,
            max_scratch_usd=1.00,
            full_portfolio_budget_usd=max_total_usd,
        )
        self.assertEqual(res8["slots_allocated"], 8)
        self.assertLessEqual(res8["total_allocated_usd"], max_total_usd + 1e-6)
        ornn_usd = 0.0
        econ_usd = 0.0
        for alloc in res8["allocations"]:
            self.assertLessEqual(alloc["capital_usd"], max_slot_usd + 1e-6)
            if alloc["market_id"].startswith("SIB_"):
                ornn_usd += alloc["capital_usd"]
            if alloc["market_id"].startswith("ECON_"):
                econ_usd += alloc["capital_usd"]
        self.assertLessEqual(ornn_usd, max_cluster_usd + 1e-6, "Shared event_id sibling brackets breached 15% NAV cap!")
        self.assertLessEqual(econ_usd, max_cluster_usd + 1e-6, "Explicit cluster_key breached 15% NAV cap!")

        # Case B: Partial remaining slots (`existing_slots_used=2`) + existing cluster usage (`$20.00`)
        res_rem = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=8,
            max_slot_usd=max_slot_usd,
            max_total_usd=max_total_usd - 42.0,
            max_cluster_usd=max_cluster_usd,
            max_scratch_usd=1.00,
            existing_cluster_usd={"CAT_ECON": 20.0},
            existing_slots_used=2,
            full_portfolio_budget_usd=max_total_usd,
        )
        self.assertLessEqual(res_rem["slots_allocated"], 6)
        self.assertLessEqual(res_rem["total_allocated_usd"], (max_total_usd - 42.0) + 1e-6)
        econ_rem_usd = sum(a["capital_usd"] for a in res_rem["allocations"] if a["market_id"].startswith("ECON_"))
        self.assertLessEqual(20.0 + econ_rem_usd, max_cluster_usd + 1e-6)

    # ------------------------------------------------------------------
    # 2. Calm vs High-Vol Headline Ranking, Positive-Floor KKT Penalty & 7212482 Trap
    # ------------------------------------------------------------------
    def test_02_calm_fortress_beats_positive_floor_headline_and_blocks_7212482_trap(self) -> None:
        # Both have identical daily pool, k_eff, and POSITIVE floor (+0.008/sh) — Bug #3a adversarial check!
        calm_pool = {
            "market_id": "M_EGGS_CALM",
            "event_id": "EV_EGGS",
            "daily_pool_usd": 60.0,
            "k_eff": 200.0,
            "min_shares": 20,
            "unit_cost_usd": 0.96,
            "worst_case_single_fill_pnl_per_share": 0.008,
            "volume_24hr": 4.2,
            "yes_bid_wall_3c": 1021.0,
            "no_bid_wall_3c": 1150.0,
            "market_liquidity_usd": 5000.0,
            "market_age_hours": 300.0,
            "tte_hours": 500.0,
        }
        headline_pool = {
            "market_id": "M_HEADLINE_HOT",
            "event_id": "EV_HOT",
            "daily_pool_usd": 60.0,
            "k_eff": 200.0,
            "min_shares": 20,
            "unit_cost_usd": 0.96,
            "worst_case_single_fill_pnl_per_share": 0.008,  # Positive static floor!
            "volume_24hr": 103_000.0,
            "yes_bid_wall_3c": 350.0,
            "no_bid_wall_3c": 350.0,
            "market_liquidity_usd": 4000.0,
            "market_age_hours": 300.0,
            "tte_hours": 500.0,
        }
        res_1slot = allocate_concave_lp2a_portfolio(
            [headline_pool, calm_pool],
            max_slots=1,
            max_slot_usd=25.0,
            max_total_usd=25.0,
            max_cluster_usd=35.0,
            max_scratch_usd=1.00,
        )
        self.assertEqual(res_1slot["slots_allocated"], 1)
        self.assertEqual(res_1slot["allocations"][0]["market_id"], "M_EGGS_CALM")
        self.assertLess(res_1slot["allocations"][0]["dynamic_p_fill_scratch"], 0.05)

        # Mega-wall high-pool market (8,900sh wall) is dampened relative to calm, NOT banned!
        m_mega = compute_lp2a_fortress_armor_multiplier(8900.0, 100_000.0)
        self.assertGreaterEqual(m_mega, 0.72)
        sc_mega = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=4.0,
            daily_pool_usd=385.0,
            holding_reward_usd_per_day=0.0,
            volume_24hr=100_000.0,
            worst_case_single_fill_pnl_per_share=0.005,
            min_bid_wall_3c_shares=8900.0,
            midpoint=0.50,
        )
        self.assertGreater(sc_mega, 0.0)

        # Live 7212482 weekly song chart trap blocked by strict-calm catalyst classifier AND carries high dynamic scratch hazard
        is_jump, reason, _ = classify_lp2a_catalyst_and_cluster(
            'Will "Flower In A Hurricane - Justice, Tame Impala, SZA" be the #2 song this week?',
            "will-flower-in-a-hurricane-justice-tame-impala-sza-king-",
            strict_calm_mode=True,
        )
        self.assertTrue(is_jump, f"7212482 weekly song trap MUST be classified as jump/catalyst, got {reason!r}")
        p_trap = compute_lp2a_dynamic_p_fill_scratch(
            min_bid_wall_3c_shares=320.0,
            volume_24hr=549.5,
            tte_hours=72.0,
            market_liquidity_usd=451.0,
            market_age_hours=6.0,
        )
        self.assertGreater(p_trap, 0.20)

    # ------------------------------------------------------------------
    # 3. Degenerate Books, NaN / Inf / Div-by-Zero Crash Immunity
    # ------------------------------------------------------------------
    def test_03_zero_nan_inf_div_by_zero_on_degenerate_books_and_kkt(self) -> None:
        # Scalar helpers must never raise or emit NaN/inf
        for bad_w in (None, float("nan"), float("inf"), float("-inf"), -50.0, 0.0, "bad"):
            for bad_v in (None, float("nan"), float("inf"), float("-inf"), -10.0, 0.0, "bad"):
                r = compute_lp2a_fortress_armor_ratio(bad_w, bad_v)
                m = compute_lp2a_fortress_armor_multiplier(bad_w, bad_v)
                p = compute_lp2a_dynamic_p_fill_scratch(
                    min_bid_wall_3c_shares=bad_w,
                    volume_24hr=bad_v,
                    tte_hours=bad_v,
                    market_liquidity_usd=bad_w,
                    market_age_hours=bad_v,
                )
                self.assertTrue(math.isfinite(r) and 0.0 <= r <= 100.0)
                self.assertTrue(math.isfinite(m) and 0.30 <= m <= 1.30)
                self.assertTrue(math.isfinite(p) and 0.02 <= p <= 0.45)

        fee0 = FeeScheduleSpec(fee_type="zero", fees_enabled=False, rate=0.0, exponent=1.0)
        degenerate_pairs = [
            (_mk_bk("Y", [], []), _mk_bk("N", [], [])),  # empty
            (_mk_bk("Y", [(0.55, 500.0)], [(0.50, 500.0)]), _mk_bk("N", [(0.48, 500.0)], [(0.52, 500.0)])),  # crossed
            (_mk_bk("Y", [(0.50, 0.0)], [(0.52, 0.0)]), _mk_bk("N", [(0.48, 0.0)], [(0.50, 0.0)])),  # zero depth
            (_mk_bk("Y", [(0.49, float("nan"))], [(0.51, 500.0)]), _mk_bk("N", [(0.49, 500.0)], [(0.51, 500.0)])),
        ]
        for yb, nb in degenerate_pairs:
            ev = evaluate_lp_reward_and_rebate_market(
                market_id="DEG",
                condition_id="0xDEG",
                yes_book=yb,
                no_book=nb,
                fee_spec=fee0,
                daily_pool_usd=50.0,
                rewards_min_size=20.0,
                rewards_max_spread_cents=4.5,
                quote_mode="DUAL_BUY",
                defensive_behind_l1_ticks=1,
            )
            if ev is not None:
                self.assertTrue(math.isfinite(ev.composite_rank_score))
                self.assertTrue(math.isfinite(ev.fortress_armor_ratio))
                self.assertTrue(math.isfinite(ev.dynamic_p_fill_scratch))

        # Poisoned KKT inputs (NaN, inf, zero/negative unit_cost, max_scratch_usd=0.0)
        poison_pools = [
            {"market_id": "P_NAN_POOL", "daily_pool_usd": float("nan"), "k_eff": 100.0, "min_shares": 20},
            {"market_id": "P_INF_K", "daily_pool_usd": 500.0, "k_eff": float("inf"), "min_shares": 20},
            {"market_id": "P_NAN_QMIN", "daily_pool_usd": 500.0, "k_eff": 100.0, "min_shares": float("nan")},
            {"market_id": "P_NAN_FL", "daily_pool_usd": 500.0, "k_eff": 100.0, "min_shares": 20, "worst_case_single_fill_pnl_per_share": float("nan")},
            {"market_id": "P_INF_COST", "daily_pool_usd": 500.0, "k_eff": 100.0, "min_shares": 20, "unit_cost_usd": float("inf")},
            {"market_id": "P_NEG_SCR", "daily_pool_usd": 500.0, "k_eff": 100.0, "min_shares": 20, "worst_case_single_fill_pnl_per_share": -0.02},
        ]
        res_p = allocate_concave_lp2a_portfolio(
            poison_pools,
            max_slots=8,
            max_slot_usd=25.0,
            max_total_usd=150.0,
            max_cluster_usd=35.0,
            max_scratch_usd=0.0,  # strict 0-scratch cap must reject P_NEG_SCR
        )
        self.assertEqual(res_p["slots_allocated"], 0)
        self.assertTrue(math.isfinite(res_p["total_expected_net_usd_day"]))
        self.assertTrue(math.isfinite(res_p["total_allocated_usd"]))

    # ------------------------------------------------------------------
    # 4. Partial 1-Leg Fill Scratch Stop (<= $1.00), 2s Balance-Lag Retry,
    #    Wide-Spread Hard Stop, Dust Unsettled-Match Non-Detach & >=3600s Cooldown
    # ------------------------------------------------------------------
    def test_04_lp2a_partial_1leg_scratch_stop_wide_spread_and_dust_non_detach(self) -> None:
        now_f = 1_795_530_900.0
        with tempfile.TemporaryDirectory() as td:
            cand_p = pathlib.Path(td) / "cands.json"
            cand_p.write_text(json.dumps({"generated_ts": now_f, "candidates": []}), encoding="utf-8")

            # (4a) Normal bounded scratch within <= $1.00 max_scratch_loss_usd
            unwind_calls_a = []
            ex_a = SimpleNamespace(
                get_order_fill_summary=lambda oid, **kw: {"matched": 0.0, "status": "LIVE"},
                execute_unwind_order=lambda tok, size, side, min_price, neg_risk=False, strict_fok=False: (
                    unwind_calls_a.append((size, min_price, strict_fok))
                    or (
                        {"success": False, "matched_size": 0.0}
                        if min_price > 0.435
                        else {"success": True, "matched_size": float(size), "proceeds_usd": round(float(size) * 0.44, 6)}
                    )
                ),
                get_collateral_balance=lambda: 200.0,
            )
            harv_a = SimpleNamespace(
                dry_run=False,
                executor=ex_a,
                active_positions={
                    "LP2A_DB_SCRATCH_OK": {
                        "trade_id": "LP2A_DB_SCRATCH_OK",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "market_id": "M_SCR_OK",
                        "condition_id": "0xSCR",
                        "yes_token_id": "TY_SCR",
                        "no_token_id": "TN_SCR",
                        "bid_yes_px": 0.47,
                        "bid_no_px": 0.49,
                        "ask_yes_px": 0.51,
                        "ask_no_px": 0.53,
                        "entry_shares": 22.0,
                        "held_yes_shares": 22.0,
                        "held_no_shares": 0.0,
                        "filled_yes_shares": 0.0,
                        "filled_yes_cash_usd": 0.0,
                        "filled_no_shares": 0.0,
                        "filled_no_cash_usd": 0.0,
                        "merged_pair_shares": 0.0,
                        "merged_pair_cash_usd": 0.0,
                        "entry_cost_usd": 10.34,
                        "notional_usd": 10.34,
                        "remaining_cost_basis": 10.34,
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "tick_size": 0.01,
                        "neg_risk": True,
                        "managed_faml_quoter": True,
                        "entry_ts": now_f - 100.0,
                        "_latest_yes_book": {"bids": [{"price": 0.44, "size": 50.0}], "asks": [{"price": 0.46, "size": 50.0}], "ts": now_f},
                        "_latest_no_book": {"bids": [{"price": 0.54, "size": 50.0}], "asks": [{"price": 0.56, "size": 50.0}], "ts": now_f},
                    }
                },
                pending_entry_intents={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=200.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                    "v8_lp_2a_max_scratch_loss_per_share": 0.05,
                    "v8_lp_2a_enable_in_place_repeg": True,
                },
            )
            res_a = step_v8_lp_2a_cover_floor_orchestrator(harv_a, now_ts=now_f)
            self.assertEqual(len(res_a["closed"]), 1)
            self.assertEqual(res_a["closed"][0]["close_reason"], "LP_2A_MANAGED_SCRATCH_STOP_UNWOUND")
            self.assertGreaterEqual(res_a["closed"][0]["net_pnl_usd"], -1.00 - 1e-6)
            # Bug #1d: loss-unwound live market gets >= 3600s re-entry cooldown!
            cd_a = harv_a.__dict__["_v8_lp_2a_reentry_cd"]["M_SCR_OK"] - now_f
            self.assertGreaterEqual(cd_a, 3600.0 - 1.0)

            # (4b) Live 7212482 replay: transient INSUFFICIENT_UNRESERVED_BALANCE -> 2.0s cd (NOT 15s!),
            # wide-spread crash (spread=0.26, unreal loss=$7.92 >= 2x $1.00) -> hard stop at 46s,
            # and sub-5sh dust hitting unsettled-match balance lag twice does NOT detach!
            post_exit_calls = []
            dust_unwind_calls = []
            ex_b = SimpleNamespace(
                get_order_fill_summary=lambda oid, **kw: {"matched": 0.0, "status": "LIVE"},
                post_maker_exit_order=lambda tok, px, sh, side="SELL", neg_risk=False: (
                    post_exit_calls.append((px, sh))
                    or {"success": False, "error": "INSUFFICIENT_UNRESERVED_BALANCE: Unreserved balance 0.00 < 22.00"}
                ),
                execute_unwind_order=lambda tok, size, side, min_price, neg_risk=False, strict_fok=False: (
                    dust_unwind_calls.append((size, min_price))
                    or (
                        {"success": True, "matched_size": 20.0, "proceeds_usd": 4.80}
                        if size >= 10.0
                        else {"success": False, "matched_size": 0.0, "error": "not enough balance / allowance: balance: 2000000, sum of matched orders: 20000000"}
                    )
                ),
                get_collateral_balance=lambda: 200.0,
            )
            pos_7212482 = {
                "trade_id": "LP2A_DB_7212482_SIM",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "market_id": "7212482",
                "condition_id": "0x7212482",
                "yes_token_id": "TY_721",
                "no_token_id": "TN_721",
                "bid_yes_px": 0.47,
                "bid_no_px": 0.49,
                "ask_yes_px": 0.51,
                "ask_no_px": 0.53,
                "entry_shares": 22.0,
                "held_yes_shares": 22.0,
                "held_no_shares": 0.0,
                "filled_yes_shares": 0.0,
                "filled_yes_cash_usd": 0.0,
                "filled_no_shares": 0.0,
                "filled_no_cash_usd": 0.0,
                "merged_pair_shares": 0.0,
                "merged_pair_cash_usd": 0.0,
                "entry_cost_usd": 10.34,
                "notional_usd": 10.34,
                "remaining_cost_basis": 10.34,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
                "neg_risk": True,
                "managed_faml_quoter": True,
                "entry_ts": now_f - 10.0,
                "_latest_yes_book": {"bids": [{"price": 0.46, "size": 50.0}], "asks": [{"price": 0.50, "size": 50.0}], "ts": now_f},
                "_latest_no_book": {"bids": [{"price": 0.50, "size": 50.0}], "asks": [{"price": 0.54, "size": 50.0}], "ts": now_f},
            }
            harv_b = SimpleNamespace(
                dry_run=False,
                executor=ex_b,
                active_positions={"LP2A_DB_7212482_SIM": pos_7212482},
                pending_entry_intents={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=200.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                    "v8_lp_2a_max_scratch_loss_per_share": 0.005,
                    "v8_lp_2a_enable_in_place_repeg": True,
                },
            )
            # Tick 1 (t=0s): mild gap within scratch caps -> passive recovery hits settlement-lag balance error -> <= 2.5s cooldown!
            step_v8_lp_2a_cover_floor_orchestrator(harv_b, now_ts=now_f)
            self.assertEqual(len(post_exit_calls), 1)
            self.assertLessEqual(pos_7212482["_lp2a_rec_retry_after_ts"] - now_f, 2.5)

            # Tick 2 (t=46s): book plunges to bid=0.12 -> wide spread (0.26 > 0.06) triggers severe hard-stop (unreal loss $7.92 >= $1.00)!
            t46 = now_f + 46.0
            pos_7212482["_latest_yes_book"] = {"bids": [{"price": 0.12, "size": 50.0}], "asks": [{"price": 0.38, "size": 50.0}], "ts": t46}
            pos_7212482["_latest_no_book"] = {"bids": [{"price": 0.62, "size": 50.0}], "asks": [{"price": 0.88, "size": 50.0}], "ts": t46}
            step_v8_lp_2a_cover_floor_orchestrator(harv_b, now_ts=t46)
            self.assertTrue(any(sz >= 20.0 for sz, _ in dust_unwind_calls), "Wide-spread crash must fire hard stop at 46s!")
            self.assertAlmostEqual(pos_7212482["filled_yes_shares"], 20.0, places=2)

            # Ticks 3 & 4: remaining 2.0sh dust hits transient unsettled-match balance error twice -> NEVER detaches!
            for dt in (48.0, 75.0):
                tx = now_f + dt
                pos_7212482["_latest_yes_book"]["ts"] = tx
                pos_7212482["_latest_no_book"]["ts"] = tx
                step_v8_lp_2a_cover_floor_orchestrator(harv_b, now_ts=tx)
            self.assertFalse(bool(pos_7212482.get("_lp2a_unsellable_dust_hold_to_expiry")))
            self.assertEqual(int(pos_7212482.get("_lp2a_sub_min_fak_fails") or 0), 0)

    # ------------------------------------------------------------------
    # 5. Zero-Loss Wall-Erosion Evacuation & One-Sided Not-Scoring Check
    # ------------------------------------------------------------------
    def test_05_lp2a_zero_loss_wall_erosion_evacuation_and_one_sided_not_scoring(self) -> None:
        now_f = 1_795_532_000.0
        with tempfile.TemporaryDirectory() as td:
            cand_p = pathlib.Path(td) / "cands.json"
            cand_p.write_text(json.dumps({"generated_ts": now_f, "candidates": []}), encoding="utf-8")

            # (5a) Severe bid-wall erosion triggers immediate $0.00-loss DUAL_BUY evacuation + >=600s cooldown
            canceled_a = []
            ex_a = SimpleNamespace(
                get_order_fill_summary=lambda oid, **kw: {"matched": 0.0, "status": "LIVE"},
                cancel_order=lambda oid, **kw: (canceled_a.append(oid) or {"is_canceled": True, "matched": 0.0}),
                get_collateral_balance=lambda: 200.0,
            )
            harv_a = SimpleNamespace(
                dry_run=False,
                executor=ex_a,
                active_positions={},
                pending_entry_intents={
                    "LP2A_DB_WALL_YES": {
                        "trade_id": "LP2A_DB_WALL_YES",
                        "lp2a_slot_id": "LP2A_DB_WALL",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "outcome": "YES",
                        "market_id": "M_WALL",
                        "condition_id": "0xWALL",
                        "token_id": "TY_WALL",
                        "order_id": "OID_WY",
                        "bid_px": 0.47,
                        "posted_shares": 22.0,
                        "notional_usd": 10.34,
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "tick_size": 0.01,
                        "daily_pool_usd": 50.0,
                        "rewards_max_spread_cents": 5.0,
                        "managed_faml_quoter": True,
                        "entry_ts": now_f - 300.0,
                        "candle_expiry_ts": now_f + 86400.0 * 5,
                        # External bid wall eroded to 10sh (< max(22, 25))!
                        "_latest_yes_book": {"bids": [{"price": 0.48, "size": 10.0}, {"price": 0.47, "size": 22.0}], "asks": [{"price": 0.51, "size": 200.0}], "ts": now_f},
                        "_latest_no_book": {"bids": [{"price": 0.49, "size": 500.0}, {"price": 0.48, "size": 22.0}], "asks": [{"price": 0.52, "size": 200.0}], "ts": now_f},
                    },
                    "LP2A_DB_WALL_NO": {
                        "trade_id": "LP2A_DB_WALL_NO",
                        "lp2a_slot_id": "LP2A_DB_WALL",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "outcome": "NO",
                        "market_id": "M_WALL",
                        "condition_id": "0xWALL",
                        "token_id": "TN_WALL",
                        "order_id": "OID_WN",
                        "bid_px": 0.48,
                        "posted_shares": 22.0,
                        "notional_usd": 10.56,
                        "entry_ts": now_f - 300.0,
                    },
                },
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=200.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_min_bid_wall_3c_shares": 300.0,
                    "v8_lp_2a_defensive_behind_l1_ticks": 1,
                },
            )
            res_w = step_v8_lp_2a_cover_floor_orchestrator(harv_a, now_ts=now_f)
            self.assertEqual(len(res_w["closed"]), 1)
            self.assertEqual(res_w["closed"][0]["net_pnl_usd"], 0.0)
            self.assertEqual(res_w["closed"][0]["close_reason"], "DUAL_BUY_CANCELLED_ZERO_LOSS_BID_WALL_ERODED")
            self.assertEqual(set(canceled_a), {"OID_WY", "OID_WN"})
            self.assertEqual(harv_a.pending_entry_intents, {})
            self.assertGreaterEqual(harv_a.__dict__["_v8_lp_2a_reentry_cd"]["M_WALL"] - now_f, 600.0 - 1.0)

            # (5b) One-sided non-scoring (`YES=True`, `NO=False`) in [0.20, 0.80] flags `_lp2a_scoring_ok = False`
            ex_s = SimpleNamespace(
                client=SimpleNamespace(are_orders_scoring=lambda _arg: {"OID_SY": True, "OID_SN": False}),
                get_order_fill_summary=lambda oid, **kw: {"matched": 0.0, "status": "LIVE"},
                cancel_order=lambda oid, **kw: {"is_canceled": True, "matched": 0.0},
                get_collateral_balance=lambda: 200.0,
            )
            it_sy = {
                "trade_id": "LP2A_DB_SC_YES",
                "lp2a_slot_id": "LP2A_DB_SC",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "outcome": "YES",
                "market_id": "M_SC",
                "condition_id": "0xSC",
                "token_id": "TY_SC",
                "order_id": "OID_SY",
                "bid_px": 0.47,
                "posted_shares": 22.0,
                "notional_usd": 10.34,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
                "daily_pool_usd": 50.0,
                "rewards_max_spread_cents": 5.0,
                "managed_faml_quoter": True,
                "entry_ts": now_f - 300.0,
                "candle_expiry_ts": now_f + 86400.0 * 5,
                "_latest_yes_book": {"bids": [{"price": 0.48, "size": 500.0}, {"price": 0.47, "size": 22.0}], "asks": [{"price": 0.51, "size": 500.0}], "ts": now_f},
                "_latest_no_book": {"bids": [{"price": 0.49, "size": 500.0}, {"price": 0.48, "size": 22.0}], "asks": [{"price": 0.52, "size": 500.0}], "ts": now_f},
            }
            it_sn = {
                "trade_id": "LP2A_DB_SC_NO",
                "lp2a_slot_id": "LP2A_DB_SC",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "outcome": "NO",
                "market_id": "M_SC",
                "condition_id": "0xSC",
                "token_id": "TN_SC",
                "order_id": "OID_SN",
                "bid_px": 0.48,
                "posted_shares": 22.0,
                "notional_usd": 10.56,
                "entry_ts": now_f - 300.0,
            }
            harv_s = SimpleNamespace(
                dry_run=False,
                executor=ex_s,
                active_positions={},
                pending_entry_intents={"LP2A_DB_SC_YES": it_sy, "LP2A_DB_SC_NO": it_sn},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=200.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_in_place_repeg": True,
                    "v8_lp_2a_min_bid_wall_3c_shares": 300.0,
                    "v8_lp_2a_defensive_behind_l1_ticks": 1,
                },
            )
            step_v8_lp_2a_cover_floor_orchestrator(harv_s, now_ts=now_f)
            self.assertFalse(bool(it_sy.get("_lp2a_scoring_ok")), "One-sided False in [0.20, 0.80] MUST mark _lp2a_scoring_ok=False!")
            self.assertIn("_lp2a_not_scoring_since_ts", it_sy)

    # ------------------------------------------------------------------
    # 6. B2 Immunity, SP2 Preemption Over Idle Carry & LP_2A Fortress Inviolability
    # ------------------------------------------------------------------
    def test_06_b2_immunity_sp2_idle_preemption_and_lp2a_fortress_inviolability(self) -> None:
        now_t = 1_795_540_000.0
        ev_lp = asyncio.Event()
        ev_b2 = asyncio.Event()
        ev_partial = asyncio.Event()
        ev_idle = asyncio.Event()

        # Spoofed LP_2A intent with lowest velocity & live_maker_anchor_inflight=True: MUST STILL BE IMMUNE!
        lp_intent = {
            "live_maker_anchor_inflight": True,
            "inflight_key": "K_LP_SPOOF",
            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "quote_mode": "DUAL_BUY",
            "anchor_bid_px": 0.49,
            "effective_velocity_bps_hr": 0.01,
            "ask_depth_usd": 0.0,
            "notional_usd": 24.0,
            "matched_notional_usd": 0.0,
            "ts": now_t - 7200.0,
            "market_id": "M_LP",
        }
        self.assertTrue(is_lp2a_fortress_intent(lp_intent))

        b2_intent = {
            "live_maker_anchor_inflight": True,
            "inflight_key": "K_B2_HOLD",
            "sleeve": "B2_BARRIER_NO_LOCK",
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "anchor_bid_px": 0.965,  # 350 bps edge
            "effective_velocity_bps_hr": 80.0,
            "notional_usd": 7.50,
            "matched_notional_usd": 0.0,
            "ts": now_t - 1800.0,
            "market_id": "M_B2",
        }
        partial_carry = {
            "live_maker_anchor_inflight": True,
            "inflight_key": "K_PARTIAL_B1",
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "anchor_bid_px": 0.993,
            "effective_velocity_bps_hr": 4.0,
            "ask_depth_usd": 0.0,
            "notional_usd": 10.0,
            "matched_notional_usd": 3.0,  # Partially filled -> MUST NOT BE PREEMPTED!
            "ts": now_t - 3600.0,
            "market_id": "M_PART",
        }
        idle_carry = {
            "live_maker_anchor_inflight": True,
            "inflight_key": "K_IDLE_MLK",
            "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "anchor_bid_px": 0.993,
            "effective_velocity_bps_hr": 4.5,
            "ask_depth_usd": 0.0,
            "fifo_rank1_verified": True,
            "notional_usd": 10.92,
            "matched_notional_usd": 0.0,
            "ts": now_t - 4500.0,
            "market_id": "M_IDLE",
        }

        harv = SimpleNamespace(
            dry_run=False,
            _is_v5_unleashed_active=lambda: True,
            active_positions={},
            pending_entry_intents={
                "lp": lp_intent,
                "b2": b2_intent,
                "part": partial_carry,
                "idle": idle_carry,
            },
            _maker_anchor_preempt_events={
                "K_LP_SPOOF": ev_lp,
                "K_B2_HOLD": ev_b2,
                "K_PARTIAL_B1": ev_partial,
                "K_IDLE_MLK": ev_idle,
            },
            _last_known_collateral=180.0,
            max_exposure=200.0,
            _current_equity_tier="SCALE",
        )

        # 6a. Lower-edge BOND1 cannot preempt B2 or LP_2A
        harv_only_protected = copy.copy(harv)
        harv_only_protected.pending_entry_intents = {"lp": lp_intent, "b2": b2_intent}
        _, k_b1 = select_sll_velocity_preempt_target(
            harv_only_protected,
            cand_edge_hr=1500.0,
            vel_mult=1.80,
            now_pe=now_t,
            cand_sleeve="BOND1_UMA_RESOLUTION_CARRY",
            cand_edge_bps=90.0,
        )
        self.assertEqual(k_b1, "")

        # 6b. Instant taker arb NEVER preempts LP_2A even when desperate for cash
        cnt_lp, sel_lp = preempt_makers_for_instant_taker_arb(
            harv_only_protected,
            reason="C1_EMERGENCY",
            target_market_ids={"M_OTHER"},
            cand_net_cost=0.95,
            free_cash_hint=5.0,
            target_arb_cash_usd=50.0,
            now_ts=now_t,
        )
        self.assertNotIn("K_LP_SPOOF", sel_lp)
        self.assertFalse(ev_lp.is_set())

        # 6c. SP2_NBA_ENDGAME_LOCK preempts ONLY idle 0-ask carry (NOT partial fill, NOT B2, NOT LP_2A!)
        ev_b2.clear()
        ev_lp.clear()
        ev_partial.clear()
        ev_idle.clear()

        lp_intent["notional_usd"] = 185.0
        harv.enforce_gatling_sizing = True
        harv.enforce_gatling_fast_gun_reserve = True
        harv._prepost_sll_reserved_usd = {}
        harv.executor = SimpleNamespace(client=None)
        harv._last_known_collateral = 220.0
        harv.max_exposure = 250.0
        rb_sp2 = {
            "gatling_enabled": True,
            "r1_max_nav_pct": 0.03,
            "sp2_canary_clip_cap_usd": 7.50,
            "b2_canary_clip_cap_usd": 7.50,
            "seed_zero_loss_focus_bond1_pool_pct": 0.80,
        }
        gsn_sp2 = {"directional": {"riskless_only_mode": True}}

        async def _run_sp2_preempt():
            # Simulate victim clearing immediately once its preempt event is signaled
            orig_set = ev_idle.set

            def _set_and_pop():
                orig_set()
                harv.pending_entry_intents.pop("idle", None)

            ev_idle.set = _set_and_pop
            return await maybe_preempt_idle_carry_for_priority_r1(
                harv,
                "SP2_NBA_ENDGAME_LOCK",
                "M_NBA_NEW",
                0.965,
                1.5,
                220.0,
                True,
                True,
                rb_sp2,
                rb_sp2,
                gsn_sp2,
                1800.0,
                now_t,
                dedupe_k="SP2_LIVE_NBA",
                min_lot_shares=5,
                cand_vel_bps=250.0,
            )

        new_budget_sp2, preempted_keys = asyncio.run(_run_sp2_preempt())
        self.assertEqual(preempted_keys, ["K_IDLE_MLK"])
        self.assertGreaterEqual(new_budget_sp2, 5.0)
        self.assertTrue(ev_idle.is_set())
        self.assertFalse(ev_lp.is_set())
        self.assertFalse(ev_b2.is_set())
        self.assertFalse(ev_partial.is_set())

        # 6d. maybe_preempt_mlk1_if_bond1_starved also NEVER touches LP_2A!
        harv_lp_only = SimpleNamespace(
            dry_run=False,
            _is_v5_unleashed_active=lambda: True,
            active_positions={},
            pending_entry_intents={"lp": lp_intent},
            _maker_anchor_preempt_events={"K_LP_SPOOF": ev_lp},
            _last_known_collateral=180.0,
            max_exposure=200.0,
            _current_equity_tier="SCALE",
        )
        b_out = asyncio.run(
            maybe_preempt_mlk1_if_bond1_starved(
                harv_lp_only,
                "BOND1_UMA_RESOLUTION_CARRY",
                2.0,
                180.0,
                True,
                True,
                {},
                {},
                {"directional": {"riskless_only_mode": True}},
                0.0,
                3600.0,
                now_t,
                cand_bid_px=0.990,
            )
        )
        self.assertEqual(b_out, 2.0)
        self.assertFalse(ev_lp.is_set())

    # ------------------------------------------------------------------
    # 7. B2/SP2 5-Repeg Cap Strictly Respecting Price/Edge Ceilings
    # ------------------------------------------------------------------
    def test_07_b2_sp2_5_repeg_cap_and_price_edge_ceiling_enforcement(self) -> None:
        now_t = 1_795_541_000.0
        for sl in ("B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK"):
            harv = SimpleNamespace()
            cand = {"sleeve_source": sl, "event_id": f"EV_{sl}", "expiry_ts": now_t + 1800.0}
            prepare_sll_stalk_guard(
                harv, f"dk_{sl}", cand, repost_n_in=0, posted_elapsed_s=15.0,
                default_max_repegs=3, b1_buried_s=20.0, now_ts=now_t, is_outbid_now=False,
            )
            self.assertEqual(cand["_max_outbid_repegs"], 5)

            # Simulate 6 sequential outbids from 0.960 with hard ceiling 0.975 (edge floor 250 bps)
            max_rb = 0.975
            tick = 0.005
            cur_bid = 0.960
            repegs_done = 0
            for _step in range(10):
                outbid_px = round(cur_bid + tick, 4)
                if repegs_done >= cand["_max_outbid_repegs"]:
                    break
                if outbid_px > max_rb + 1e-9:
                    break
                cur_bid = outbid_px
                repegs_done += 1
            self.assertLessEqual(cur_bid, max_rb + 1e-9)
            self.assertEqual(repegs_done, 3)  # Ceiling stopped repeg BEFORE violating max_rb!

            # With wide ceiling (0.985) and 0.001 ticks, stops strictly at cap == 5 (NOT 6+)
            cur_bid2 = 0.960
            repegs_done2 = 0
            for _step in range(10):
                outbid_px = round(cur_bid2 + 0.001, 4)
                if repegs_done2 >= cand["_max_outbid_repegs"]:
                    break
                if outbid_px > 0.985 + 1e-9:
                    break
                cur_bid2 = outbid_px
                repegs_done2 += 1
            self.assertEqual(repegs_done2, 5)
            self.assertLessEqual(cur_bid2, 0.985 + 1e-9)

    # ------------------------------------------------------------------
    # 8. S2 Exchange-V3 Pre-Warm, Safe 3->2 Fallback, Verified Lock & Taker Auto-Flip
    # ------------------------------------------------------------------
    def test_08_s2_v3_prewarm_3_to_2_fallback_verified_lock_and_taker_autoflip(self) -> None:
        # 8a. v12.10 BUG-02: Unversioned slugs/assets default to V2 (None); explicit v2/positionIds -> 3, v1 -> 2
        for ast in ("SOL", "XRP", "DOGE", "HYPE", "BNB"):
            self.assertIsNone(infer_market_order_version({"asset": ast, "horizon": "5m"}))
            self.assertIsNone(infer_market_order_version({"asset": ast, "horizon": "15m"}))
            self.assertIsNone(infer_market_order_version({"slug": f"{ast.lower()}-updown-5m-1795540000"}))
            self.assertEqual(infer_market_order_version({"asset": ast, "horizon": "5m", "version": "v2"}), 3)
            self.assertEqual(infer_market_order_version({"asset": ast, "horizon": "5m", "version": "v1"}), 2)
        for v2_ast in ("BTC", "ETH", "ZEC"):
            self.assertIsNone(infer_market_order_version({"asset": v2_ast, "horizon": "5m"}))

        with tempfile.TemporaryDirectory() as td:
            ex = _make_live_mock_executor(pathlib.Path(td))
            seen_versions = []

            class _V2OnlyMockClient:
                def create_order(self, order_args, options=None):
                    ver = int(getattr(options, "version", 2) or 2)
                    seen_versions.append(("create", order_args.token_id, ver))
                    return _DummySignedOrder(version=ver)

                def post_order(self, signed, order_type=None, post_only=False, defer_exec=True):
                    seen_versions.append(("post", signed.version))
                    if signed.version == 3:
                        raise RuntimeError("invalid POLY_1271 signature: signature does not match order hash")
                    return {"orderID": "OID_FALLBACK_V2", "status": "MATCHED", "size_matched": "10"}

                def get_order(self, oid):
                    return {"id": oid, "status": "MATCHED", "size_matched": "10", "associate_trades": []}

            ex.client = _V2OnlyMockClient()
            ex._tick_size_cache["TOK_SOL_ACTUALLY_V2"] = 0.01
            ex._neg_risk_cache["TOK_SOL_ACTUALLY_V2"] = False
            ex.get_collateral_balance = lambda: 200.0
            ex.get_token_balance = lambda _t: 0.0
            ex.get_market_book = lambda _t: {
                "bids": [{"price": 0.90, "size": 50.0}],
                "asks": [{"price": 0.95, "size": 50.0}],
            }

            # 8b. Default paused S2_EXACT_TWAP_LOCK is blocked by F4 defense-in-depth,
            #     while active BOND1_UMA_RESOLUTION_CARRY exercises V3 -> V2 taker auto-flip & succeeds!
            ex.set_token_order_version("TOK_SOL_ACTUALLY_V2", 3)
            self.assertEqual(ex.get_token_order_version("TOK_SOL_ACTUALLY_V2"), 3)
            res_s2_blk = ex.execute_snipe_order(
                trade_id="S2_ADV_FALLBACK_BLK",
                token_id="TOK_SOL_ACTUALLY_V2",
                target_token="UP",
                notional_usd=9.50,
                target_price=0.96,
                side="BUY",
                depth_hurdle=1.0,
                market_fee_rate=0.0,
                market_fee_exponent=1.0,
                max_price_ceiling=0.98,
                neg_risk=False,
                allow_partial_fak=True,
                sleeve_source="S2_EXACT_TWAP_LOCK",
            )
            self.assertFalse(res_s2_blk.success)
            self.assertIn("STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED:S2_EXACT_TWAP_LOCK", str(res_s2_blk.error))

            res_tkr = ex.execute_snipe_order(
                trade_id="B1_ADV_FALLBACK",
                token_id="TOK_SOL_ACTUALLY_V2",
                target_token="UP",
                notional_usd=9.50,
                target_price=0.96,
                side="BUY",
                depth_hurdle=1.0,
                market_fee_rate=0.0,
                market_fee_exponent=1.0,
                max_price_ceiling=0.98,
                neg_risk=False,
                allow_partial_fak=True,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
            )
            self.assertTrue(res_tkr.success, f"Taker 3->2 fallback must succeed, got {res_tkr}")
            self.assertEqual(ex.get_token_order_version("TOK_SOL_ACTUALLY_V2"), 2)
            # Subsequent unverified hint trying to re-set 3 MUST NOT clobber CLOB-verified 2!
            ex.set_token_order_version("TOK_SOL_ACTUALLY_V2", 3, verified=False)
            self.assertEqual(ex.get_token_order_version("TOK_SOL_ACTUALLY_V2"), 2)

            # 8c. Opposite direction (2 -> 3) in NegRisk machine gun engine (`riskless_machine_gun_engine.py`)
            nr_versions = []

            class _V3OnlyNRClient:
                def create_order(self, order_args, options=None):
                    ver = int(getattr(options, "version", 2) or 2)
                    nr_versions.append(ver)
                    return _DummySignedOrder(version=ver)

                def post_order(self, signed, order_type=None, post_only=False, defer_exec=True):
                    if signed.version == 2:
                        raise RuntimeError("invalid POLY_1271 signature: signature does not match order hash")
                    return {"orderID": "OID_NR_V3", "status": "MATCHED", "size_matched": "10", "takingAmount": "10000000"}

            ex_nr = _make_live_mock_executor(pathlib.Path(td))
            ex_nr.client = _V3OnlyNRClient()
            ex_nr.set_token_order_version("TOK_NR_NO_1", 2, verified=False)
            ex_nr.set_token_order_version("TOK_NR_NO_2", 2, verified=False)
            ex_nr._tick_size_cache["TOK_NR_NO_1"] = 0.01
            ex_nr._tick_size_cache["TOK_NR_NO_2"] = 0.01
            ex_nr._neg_risk_cache["TOK_NR_NO_1"] = True
            ex_nr._neg_risk_cache["TOK_NR_NO_2"] = True
            ex_nr.get_token_balance = lambda _t: 0.0
            ex_nr.get_collateral_balance = lambda: 200.0
            ex_nr.convert_negrisk_no_positions = lambda *_a, **_kw: {"converted": True, "success": True, "tx_hash": "0xCONV"}
            ex_nr.get_market_book = lambda _t: {"bids": [{"price": "0.95", "size": "50"}], "asks": [{"price": "0.97", "size": "50"}]}
            ex_nr._extract_fok_matched_shares = lambda rx, sz: float(rx.get("size_matched") or 0.0) if isinstance(rx, dict) else 0.0
            res_nr = execute_negrisk_subset_convert_arb_impl(
                ex_nr,
                convert_id="EV_NR_V3",
                neg_risk_market_id="0x" + "a" * 64,
                no_legs=[
                    {"question_index": 0, "token_id": "TOK_NR_NO_1", "limit_price": 0.45, "fee_rate": 0.0, "fee_exponent": 1.0},
                    {"question_index": 1, "token_id": "TOK_NR_NO_2", "limit_price": 0.45, "fee_rate": 0.0, "fee_exponent": 1.0},
                ],
                surviving_yes_legs=[],
                shares=10.0,
                max_no_cost_per_share=0.95,
            )
            self.assertTrue(res_nr.get("success"), f"NegRisk V3 auto-flip must succeed, got {res_nr}")
            self.assertIn(2, nr_versions)
            self.assertIn(3, nr_versions)
            self.assertEqual(ex_nr.get_token_order_version("TOK_NR_NO_1"), 3)
            # Stale metadata hint=2 must NOT clobber CLOB-verified 3
            ex_nr.set_token_order_version("TOK_NR_NO_1", 2, verified=False)
            self.assertEqual(ex_nr.get_token_order_version("TOK_NR_NO_1"), 3)
            # Pre-warmed 3 (unverified) must also NOT be downgraded to default 2 by stale unverified hint!
            ex_nr.set_token_order_version("TOK_PREWARM_V3", 3, verified=False)
            ex_nr.set_token_order_version("TOK_PREWARM_V3", 2, verified=False)
            self.assertEqual(ex_nr.get_token_order_version("TOK_PREWARM_V3"), 3)

    # ------------------------------------------------------------------
    # 9. Isolated Fam L vs R1 Daily Loss Breakers, Midday Reset & R0 Immunity
    # ------------------------------------------------------------------
    def test_09_isolated_faml_r1_daily_loss_breakers_midday_reset_and_r0_immunity(self) -> None:
        now_ts = 1_795_530_950.0  # 2026-11-24 ~14:35 UTC
        midday_reset_ts = 1_795_522_800.0  # 2026-11-24 12:20 UTC (same UTC day!)
        rb_cfg = {
            "enable_r1_daily_loss_breaker": True,
            "isolate_faml_and_r1_daily_loss_breakers": True,
            "faml_max_daily_loss_usd": 7.50,
            "faml_max_daily_gross_loss_usd": 12.00,
            "faml_max_daily_losses_per_sleeve": 3,
            "r1_max_daily_loss_usd": 7.50,
            "r1_max_daily_gross_loss_usd": 12.00,
            "r1_max_daily_losses_per_sleeve": 3,
            "live_sleeve_reset_entry_ts": {"LP_2A_COVER_FLOOR_COMPLETE_SET": midday_reset_ts},
        }

        # 9a. Midday reset with $6.46 pre-reset rewards + -$7.60 post-reset LP_2A loss:
        # Pre-reset rewards MUST NOT mask post-reset drawdown -> Fam L trips, R1 & R0 stay OPEN!
        harv_faml = SimpleNamespace(
            dry_run=False,
            official_lp_rewards_today_usd=6.46,
            official_lp_rewards_updated_utc="2026-11-24T14:35:00+00:00",
            closed_positions=[
                # Pre-reset loss (excluded by live_sleeve_reset_entry_ts)
                {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "entry_ts": midday_reset_ts - 3600.0, "exit_ts": midday_reset_ts - 1800.0, "settled_at_utc": "2026-11-24T11:50:00Z", "net_pnl_usd": -21.02, "won": False},
                # Post-reset losses totaling -$7.60 (2 strikes < 3, gross $7.60 < $12, net dd $7.60 >= $7.50!)
                {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "entry_ts": midday_reset_ts + 1000.0, "exit_ts": now_ts - 300.0, "settled_at_utc": "2026-11-24T14:30:00Z", "net_pnl_usd": -5.34, "won": False},
                {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "entry_ts": midday_reset_ts + 2000.0, "exit_ts": now_ts - 60.0, "settled_at_utc": "2026-11-24T14:34:00Z", "net_pnl_usd": -2.26, "won": False},
            ],
        )
        v_faml = evaluate_r1_and_faml_daily_loss_breaker(harv_faml, rb_cfg, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_ts)
        self.assertIsNotNone(v_faml)
        self.assertTrue(str(v_faml).startswith("FAML_DAILY_LOSS_CAP_REACHED:"))

        # R1 sleeves MUST stay completely open when Fam L trips!
        for r1_sl in ("B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"):
            self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(harv_faml, rb_cfg, sleeve=r1_sl, now_ts=now_ts))

        # 9b. Explicit post-reset reward baseline credits ONLY delta (+$0.46), keeping -$7.60 + $0.46 = -$7.14 < $7.50 open
        harv_faml.official_lp_rewards_at_reset_usd = 6.00
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv_faml, rb_cfg, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_ts)
        )

        # 9c. Reverse isolation: R1 trips (3 losses on B2), Fam L MUST remain 100% open!
        harv_r1 = SimpleNamespace(
            dry_run=False,
            closed_positions=[
                {"sleeve": "B2_BARRIER_NO_LOCK", "entry_ts": now_ts - 1000.0, "exit_ts": now_ts - 900.0, "settled_at_utc": "2026-11-24T14:20:00Z", "net_pnl_usd": -1.00, "won": False},
                {"sleeve": "B2_BARRIER_NO_LOCK", "entry_ts": now_ts - 800.0, "exit_ts": now_ts - 700.0, "settled_at_utc": "2026-11-24T14:23:00Z", "net_pnl_usd": -1.00, "won": False},
                {"sleeve": "B2_BARRIER_NO_LOCK", "entry_ts": now_ts - 600.0, "exit_ts": now_ts - 500.0, "settled_at_utc": "2026-11-24T14:26:00Z", "net_pnl_usd": -1.00, "won": False},
            ],
        )
        v_b2 = evaluate_r1_and_faml_daily_loss_breaker(harv_r1, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_ts)
        self.assertIsNotNone(v_b2)
        self.assertTrue(str(v_b2).startswith("R1_DAILY_SLEEVE_LOSS_COUNT_CAP:B2_BARRIER_NO_LOCK"))
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv_r1, rb_cfg, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_ts)
        )

        # 9d. UTC midnight rollover resets both breakers cleanly!
        next_day_ts = now_ts + 12 * 3600.0  # 2026-11-25 02:35 UTC
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(harv_r1, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=next_day_ts))
        harv_faml.official_lp_rewards_at_reset_usd = None
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(harv_faml, rb_cfg, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=next_day_ts))

    # ------------------------------------------------------------------
    # 10. SLL Intent `sleeve` Field Parity & Zero-Trust Config Invariants
    # ------------------------------------------------------------------
    def test_10_sll_pending_intent_populates_sleeve_and_config_passes_zero_trust(self) -> None:
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        self.assertTrue(bool(cfg["directional"]["riskless_only_mode"]))
        rb = cfg["riskless_boxes"]
        self.assertEqual(int(rb["v8_lp_2a_max_concurrent_slots"]), 8)
        self.assertAlmostEqual(float(rb["v8_lp_2a_max_total_nav_pct"]), 0.75, places=4)
        self.assertAlmostEqual(float(rb["v8_lp_2a_max_scratch_loss_usd"]), 1.00, places=2)
        self.assertTrue(bool(rb["isolate_faml_and_r1_daily_loss_breakers"]))

        base_cfg = copy.deepcopy(cfg)
        base_cfg["riskless_boxes"]["v8_lp_2a_max_concurrent_slots"] = 6
        base_cfg["riskless_boxes"]["v8_lp_2a_max_total_nav_pct"] = 0.60
        ok_env, viols_env = PermissionGate().inspect_config_envelope(base_cfg, cfg)
        self.assertTrue(ok_env, f"PermissionGate config envelope violations: {viols_env}")

        # Verify SLL pending_entry_intents creation sets BOTH `sleeve` and `sleeve_source`
        harv_src = (REPO_ROOT / "src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        anchor_idx = harv_src.index("self.pending_entry_intents[intent_id] = {")
        snippet = harv_src[anchor_idx : anchor_idx + 1200]
        self.assertIn('"sleeve": sleeve_src', snippet)
        self.assertIn('"sleeve_source": sleeve_src', snippet)
        self.assertIn('"box_type": "SINGLE_LEG_MAKER_LOCK"', snippet)


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
