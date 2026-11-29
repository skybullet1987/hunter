"""
v11.5 Rewards Boost (All 5 Levers) Regression & Adversarial Test Suite:
  1. Governance config parity: 8 DUAL_BUY slots, 72% NAV cap, $40 max slot, 0.15-0.85 midpoints,
     18h short-TTE weather floor guard, and preserved hard D-007 / $1.50 scratch / $7.50 daily caps.
  2. Large-slot (`max_slots=8`) concave KKT solver: greedy-incremental + 1-swap stays strictly feasible
     under cluster & budget constraints (never returns empty on cluster collisions) and beats 4-slot EV.
  3. Free zero-Relayer DUAL_BUY rotation (`15m` hold, `1.5x / +$0.75/d`, victim `<= $2.50/d`, apples-to-apples)
     vs strict Relayer SPLIT_SELL rotation (`30m` hold, `4.0x / +$1.50/d`, victim `<= $0.75/d`).
  4. Same-day volatile weather guard (`<18h` TTE + unwind floor `< -$0.0035/sh` skipped; tight-floor or
     `>=18h` multi-day weather and calm non-weather pools allowed).
  5. Wider midpoint band (`0.15-0.85`) admits calm `0.18` midpoint pool while still blocking `0.12` tail.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
import json
import unittest
from pathlib import Path
from typing import Any, Dict

from unittest import mock

from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    allocate_concave_lp2a_portfolio,
)
from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config/polymarket_strategy_and_risk.json"


class TestV115RewardsBoostFiveLevers(unittest.TestCase):
    def test_01_production_config_and_governance_validators_accept_v115_boost_with_hard_safety_intact(self):
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        m_rb = merged["riskless_boxes"]

        self.assertLessEqual(int(m_rb["v8_lp_2a_max_concurrent_slots"]), 8)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_total_nav_pct"]), 0.75)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_slot_usd"]), 40.0)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_min_entry_midpoint"]), 0.15)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_entry_midpoint"]), 0.85)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_weather_min_tte_hours"]), 18.0)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_weather_short_tte_max_neg_floor"]), -0.0035)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_dual_buy_rotation_min_hold_sec"]), 900.0)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_dual_buy_rotation_min_mult"]), 1.5)

        # Hard safety invariants MUST remain untouched
        self.assertTrue(bool(merged["directional"]["riskless_only_mode"]))
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_cluster_nav_pct"]), 0.15)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_scratch_loss_usd"]), 1.50)
        self.assertLessEqual(float(m_rb["faml_max_daily_loss_usd"]), 7.50)
        self.assertTrue(bool(m_rb["v8_lp_2a_strict_calm_mode"]))
        self.assertEqual(str(rb["v8_lp_2a_quote_mode"]), "DUAL_BUY")

    def test_02_kkt_large_8_slot_solver_handles_cluster_collisions_and_beats_4_slots(self):
        # 14 pools: first 3 share cluster CAT_CLASH (cannot all fit under $35 cluster cap!),
        # plus 1 high-yield qmin=32 pool and 10 diverse qmin=20 pools.
        pools = [
            {
                "market_id": f"CLASH_{i}",
                "daily_pool_usd": 60.0,
                "k_eff": 120.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.005,
                "cluster_key": "CAT_CLASH",
            }
            for i in range(3)
        ] + [
            {
                "market_id": "BIG_QMIN32",
                "daily_pool_usd": 120.0,
                "k_eff": 180.0,
                "rewards_min_size": 32.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.002,
                "cluster_key": "CAT_BIG",
            }
        ] + [
            {
                "market_id": f"CALM_{i}",
                "daily_pool_usd": 35.0 + i * 2.0,
                "k_eff": 110.0 + i * 8.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.002,
                "cluster_key": f"CAT_CALM_{i}",
            }
            for i in range(10)
        ]
        res4 = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=4,
            max_slot_usd=25.0,
            max_total_usd=118.0,
            max_cluster_usd=35.4,
            max_scratch_usd=1.50,
        )
        res8 = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=8,
            max_slot_usd=40.0,
            max_total_usd=170.0,
            max_cluster_usd=35.4,
            max_scratch_usd=1.50,
            full_portfolio_budget_usd=170.0,
        )
        # PCL-038 lifts the fair-share lean cap when max_slot_usd >= $20.0 -> 7 higher-utility slots fit;
        # when max_slot_usd < $20.0 (lean cap active), all 8 slots pack simultaneously with shares <= 23.
        self.assertEqual(res8["slots_allocated"], 7)
        self.assertLessEqual(res8["total_allocated_usd"], 170.0 + 1e-6)
        res8_lean = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=8,
            max_slot_usd=19.5,
            max_total_usd=170.0,
            max_cluster_usd=35.4,
            max_scratch_usd=1.50,
            full_portfolio_budget_usd=170.0,
        )
        self.assertEqual(res8_lean["slots_allocated"], 8)
        self.assertLessEqual(res8_lean["total_allocated_usd"], 170.0 + 1e-6)
        for a in res8_lean["allocations"]:
            if a["market_id"] != "BIG_QMIN32":
                self.assertLessEqual(a["shares"], 23)
        # Cluster cap strictly respected: at most 1 CAT_CLASH pool fits ($19.20 <= $35.40 < $38.40)
        clash_used = sum(a["capital_usd"] for a in res8["allocations"] if a["cluster_key"] == "CAT_CLASH")
        self.assertLessEqual(clash_used, 35.4 + 1e-6)
        # Concave 7/8-slot portfolio MUST strictly beat 4-slot cap on expected net daily USD
        self.assertGreater(res8["total_expected_net_usd_day"], res4["total_expected_net_usd_day"] * 1.35)
        self.assertGreater(res8_lean["total_expected_net_usd_day"], res4["total_expected_net_usd_day"] * 1.35)

    def test_03_dual_buy_free_rotation_upgrades_1_dollar_slot_into_high_yield_challenger(self):
        now_f = 1_795_500_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        books = {
            "Y_OLD": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 2500.0}], "asks": [{"price": 0.52, "size": 2500.0}]},
            "N_OLD": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 2500.0}], "asks": [{"price": 0.52, "size": 2500.0}]},
            "Y_NEW": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 120.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 120.0}]},
            "N_NEW": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 120.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 120.0}]},
        }
        cand_new = {
            "market_id": "MKT_NEW_CALM",
            "condition_id": "0xNEW",
            "yes_token_id": "Y_NEW",
            "no_token_id": "N_NEW",
            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "opportunity_class": "CLASS_C",
            "managed_faml_quoter": True,
            "daily_pool_usd": 63.0,
            "conservative_lp_reward_usd_per_day": 5.0,
            "total_yield_usd_per_day": 5.0,
            "rewards_min_size": 20.0,
            "rewards_max_spread_cents": 5.5,
            "our_quote_shares": 20.0,
            "end_ts": now_f + 86400.0 * 6.0,
            "question": "Will PSOE win the second-most seats in Toledo?",
            "slug": "psoe-toledo-seats",
            "rest_book_fresh": True,
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_yield_rotation": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_daily_pool_usd": 12.0,
            "v8_lp_2a_min_est_daily_yield_usd": 0.75,
            "v8_lp_2a_max_concurrent_slots": 1,
            "v8_lp_2a_max_slot_usd": 40.0,
            "v8_lp_2a_max_total_nav_pct": 0.72,
            "v8_lp_2a_rotation_min_hold_sec": 1800.0,
            "v8_lp_2a_rotation_cooldown_sec": 900.0,
            "v8_lp_2a_dual_buy_rotation_min_hold_sec": 900.0,
            "v8_lp_2a_dual_buy_rotation_cooldown_sec": 300.0,
            "v8_lp_2a_dual_buy_rotation_min_mult": 1.5,
            "v8_lp_2a_dual_buy_rotation_min_delta_usd": 0.75,
            "v8_lp_2a_dual_buy_rotation_max_victim_usd": 2.5,
            "v8_lp_2a_min_entry_midpoint": 0.15,
            "v8_lp_2a_max_entry_midpoint": 0.85,
            "paused_riskless_sleeves": [],
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[cand_new], books=books, now_ts=now_f)
        # Seed a resting DUAL_BUY slot held for 950s (>900s DUAL_BUY hold, <1800s SPLIT_SELL hold) earning $1.00/d
        h.pending_entry_intents["LP2A_DB_OLD_YES"] = {
            "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "quote_mode": "DUAL_BUY",
            "lp2a_slot_id": "LP2A_DB_OLD",
            "market_id": "MKT_OLD",
            "condition_id": "0xOLD",
            "token_id": "Y_OLD",
            "yes_token_id": "Y_OLD",
            "no_token_id": "N_OLD",
            "outcome": "YES",
            "order_id": "OID_OLD_Y",
            "posted_shares": 20.0,
            "entry_shares": 20.0,
            "bid_px": 0.48,
            "notional_usd": 9.60,
            "daily_pool_usd": 25.0,
            "rewards_max_spread_cents": 4.5,
            "created_ts": now_f - 950.0,
            "heartbeat_ts": now_f - 5.0,
            "candle_expiry_ts": now_f + 86400.0 * 4.0,
            "_lp2a_live_est_daily_usd": 1.00,
        }
        h.pending_entry_intents["LP2A_DB_OLD_NO"] = {
            "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "quote_mode": "DUAL_BUY",
            "lp2a_slot_id": "LP2A_DB_OLD",
            "market_id": "MKT_OLD",
            "condition_id": "0xOLD",
            "token_id": "N_OLD",
            "yes_token_id": "Y_OLD",
            "no_token_id": "N_OLD",
            "outcome": "NO",
            "order_id": "OID_OLD_N",
            "posted_shares": 20.0,
            "entry_shares": 20.0,
            "bid_px": 0.48,
            "notional_usd": 9.60,
            "daily_pool_usd": 25.0,
            "rewards_max_spread_cents": 4.5,
            "created_ts": now_f - 950.0,
            "heartbeat_ts": now_f - 5.0,
            "candle_expiry_ts": now_f + 86400.0 * 4.0,
            "_lp2a_live_est_daily_usd": 1.00,
        }
        ex.order_statuses["OID_OLD_Y"] = {"status": "LIVE", "matched": 0.0, "is_open": True}
        ex.order_statuses["OID_OLD_N"] = {"status": "LIVE", "matched": 0.0, "is_open": True}
        try:
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            rot_acts = [c for c in (res.get("closed") or []) if c.get("action") == "DUAL_BUY_ZERO_FILL_YIELD_ROTATION"]
            self.assertEqual(len(rot_acts), 1, f"Expected DUAL_BUY zero-Relayer rotation, got {res}")
            self.assertEqual(len(ex.split_calls), 0, "DUAL_BUY rotation must use 0 Relayer splits")
            self.assertEqual(len(ex.merge_calls), 0, "DUAL_BUY rotation must use 0 Relayer merges")
            self.assertIsNotNone(res.get("entered"))
            self.assertEqual(res["entered"]["market_id"], "MKT_NEW_CALM")
        finally:
            h.cleanup()

    def test_04_weather_short_tte_wide_floor_guard_blocks_same_day_trap_allows_tight_and_multiday(self):
        now_f = 1_795_500_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        # Wide-floor same-day weather (10h TTE, thin top bid 0.48x2 -> walks to 0.465 => fl ~ -0.0135/sh < -0.0035) -> MUST SKIP!
        # Tight-floor same-day weather (10h TTE, deep 0.48x250 -> fl ~ 0.000/sh >= -0.0035) -> MUST ALLOW!
        books = {
            "Y_WIDE": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 2.0}, {"price": 0.465, "size": 500.0}], "asks": [{"price": 0.52, "size": 500.0}]},
            "N_WIDE": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 2.0}, {"price": 0.465, "size": 500.0}], "asks": [{"price": 0.52, "size": 500.0}]},
            "Y_TIGHT": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
            "N_TIGHT": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
        }
        cands = [
            {
                "market_id": "MKT_WX_WIDE_10H",
                "condition_id": "0xWXW",
                "yes_token_id": "Y_WIDE",
                "no_token_id": "N_WIDE",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_C",
                "managed_faml_quoter": True,
                "daily_pool_usd": 45.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 4.5,
                "our_quote_shares": 20.0,
                "single_fill_unwind_floor_per_share": -0.010,
                "end_ts": now_f + 3600.0 * 10.0,
                "question": "Will the highest temperature in Chicago be 12C on November 24?",
                "slug": "highest-temperature-in-chicago-12c",
                "rest_book_fresh": True,
            },
            {
                "market_id": "MKT_WX_TIGHT_10H",
                "condition_id": "0xWXT",
                "yes_token_id": "Y_TIGHT",
                "no_token_id": "N_TIGHT",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_C",
                "managed_faml_quoter": True,
                "daily_pool_usd": 20.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 4.5,
                "our_quote_shares": 20.0,
                "single_fill_unwind_floor_per_share": -0.001,
                "end_ts": now_f + 3600.0 * 10.0,
                "question": "Will the highest temperature in Madrid be 8C on November 24?",
                "slug": "highest-temperature-in-madrid-8c",
                "rest_book_fresh": True,
            },
        ]
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_min_daily_pool_usd": 12.0,
            "v8_lp_2a_min_est_daily_yield_usd": 0.50,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_slot_usd": 40.0,
            "v8_lp_2a_max_total_nav_pct": 0.72,
            "v8_lp_2a_weather_min_tte_hours": 18.0,
            "v8_lp_2a_weather_short_tte_max_neg_floor": -0.0035,
            "v8_lp_2a_min_entry_midpoint": 0.15,
            "v8_lp_2a_max_entry_midpoint": 0.85,
            "paused_riskless_sleeves": [],
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=cands, books=books, now_ts=now_f)
        try:
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertIsNotNone(res.get("entered"))
            self.assertEqual(res["entered"]["market_id"], "MKT_WX_TIGHT_10H")
        finally:
            h.cleanup()

    def test_05_wider_midpoint_band_015_085_admits_018_pool_and_blocks_012_tail(self):
        now_f = 1_795_500_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        books = {
            "Y_12": {"best_bid": 0.11, "best_ask": 0.13, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.11, "size": 200.0}], "asks": [{"price": 0.13, "size": 200.0}]},
            "N_12": {"best_bid": 0.87, "best_ask": 0.89, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.87, "size": 200.0}], "asks": [{"price": 0.89, "size": 200.0}]},
            "Y_18": {"best_bid": 0.17, "best_ask": 0.19, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.17, "size": 200.0}, {"price": 0.16, "size": 250.0}, {"price": 0.15, "size": 250.0}, {"price": 0.14, "size": 250.0}], "asks": [{"price": 0.19, "size": 200.0}]},
            "N_18": {"best_bid": 0.81, "best_ask": 0.83, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.81, "size": 200.0}, {"price": 0.80, "size": 250.0}, {"price": 0.79, "size": 250.0}, {"price": 0.78, "size": 250.0}], "asks": [{"price": 0.83, "size": 200.0}]},
        }
        cands = [
            {
                "market_id": "MKT_MID_012",
                "condition_id": "0xM12",
                "yes_token_id": "Y_12",
                "no_token_id": "N_12",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_C",
                "managed_faml_quoter": True,
                "daily_pool_usd": 50.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 5.5,
                "our_quote_shares": 20.0,
                "end_ts": now_f + 86400.0 * 5.0,
                "question": "Will Spain win the 2026 Davis Cup?",
                "slug": "spain-davis-cup",
                "rest_book_fresh": True,
            },
            {
                "market_id": "MKT_MID_018",
                "condition_id": "0xM18",
                "yes_token_id": "Y_18",
                "no_token_id": "N_18",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_C",
                "managed_faml_quoter": True,
                "daily_pool_usd": 45.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 5.5,
                "our_quote_shares": 20.0,
                "end_ts": now_f + 86400.0 * 5.0,
                "question": "Will Vox win the second-most seats in Toledo?",
                "slug": "vox-toledo-seats",
                "rest_book_fresh": True,
            },
        ]
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_min_daily_pool_usd": 12.0,
            "v8_lp_2a_min_est_daily_yield_usd": 0.50,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_slot_usd": 40.0,
            "v8_lp_2a_max_total_nav_pct": 0.72,
            "v8_lp_2a_min_entry_midpoint": 0.15,
            "v8_lp_2a_max_entry_midpoint": 0.85,
            "paused_riskless_sleeves": [],
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=cands, books=books, now_ts=now_f)
        try:
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertIsNotNone(res.get("entered"))
            self.assertEqual(res["entered"]["market_id"], "MKT_MID_018")
        finally:
            h.cleanup()

    def test_06_polish_social_post_on_x_blocked_and_rotation_prefers_highest_yield(self):
        from src.polymarket_research.v8_profit_maximization_engines import classify_lp2a_catalyst_and_cluster

        blk, rsn, ck = classify_lp2a_catalyst_and_cluster(
            "Will Jensen Huang post again on X by November 30?",
            "will-jensen-huang-post-again-on-x-by-november-30",
            strict_calm_mode=True,
        )
        self.assertTrue(blk, f"Expected Jensen Huang X post market blocked, got {rsn}")
        self.assertEqual(ck, "CAT_SOCIAL_POST_COUNT")

        # Verify rotation picks highest-yield challenger even when listed AFTER a weaker qualifying challenger
        now_f = 1_795_500_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        books = {
            "Y_OLD": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 2500.0}], "asks": [{"price": 0.52, "size": 2500.0}]},
            "N_OLD": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 2500.0}], "asks": [{"price": 0.52, "size": 2500.0}]},
            "Y_MED": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 300.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 300.0}]},
            "N_MED": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 300.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 300.0}]},
            "Y_TOP": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 100.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 100.0}]},
            "N_TOP": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 100.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 100.0}]},
        }
        cands = [
            {
                "market_id": "MKT_MED",
                "condition_id": "0xMED",
                "yes_token_id": "Y_MED",
                "no_token_id": "N_MED",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_C",
                "managed_faml_quoter": True,
                "daily_pool_usd": 30.0,
                "conservative_lp_reward_usd_per_day": 2.0,
                "total_yield_usd_per_day": 2.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 5.5,
                "our_quote_shares": 20.0,
                "end_ts": now_f + 86400.0 * 5.0,
                "question": "Will Spain win the 2026 Davis Cup?",
                "slug": "spain-davis-cup",
                "rest_book_fresh": True,
            },
            {
                "market_id": "MKT_TOP",
                "condition_id": "0xTOP",
                "yes_token_id": "Y_TOP",
                "no_token_id": "N_TOP",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_C",
                "managed_faml_quoter": True,
                "daily_pool_usd": 113.0,
                "conservative_lp_reward_usd_per_day": 8.0,
                "total_yield_usd_per_day": 8.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 5.5,
                "our_quote_shares": 20.0,
                "end_ts": now_f + 86400.0 * 5.0,
                "question": "Will PSOE win the second-most seats in Toledo?",
                "slug": "psoe-toledo-seats",
                "rest_book_fresh": True,
            },
        ]
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_yield_rotation": True,
            "v8_lp_2a_enable_concave_kkt_allocation": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_daily_pool_usd": 12.0,
            "v8_lp_2a_min_est_daily_yield_usd": 0.75,
            "v8_lp_2a_max_concurrent_slots": 1,
            "v8_lp_2a_max_slot_usd": 40.0,
            "v8_lp_2a_max_total_nav_pct": 0.72,
            "v8_lp_2a_dual_buy_rotation_min_hold_sec": 900.0,
            "v8_lp_2a_dual_buy_rotation_cooldown_sec": 300.0,
            "v8_lp_2a_dual_buy_rotation_min_mult": 1.5,
            "v8_lp_2a_dual_buy_rotation_min_delta_usd": 0.75,
            "v8_lp_2a_dual_buy_rotation_max_victim_usd": 2.5,
            "v8_lp_2a_min_entry_midpoint": 0.15,
            "v8_lp_2a_max_entry_midpoint": 0.85,
            "paused_riskless_sleeves": [],
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=cands, books=books, now_ts=now_f)
        # Explicit created_ts=None with valid entry_ts tests the explicit-None timestamp guard too!
        for leg, tok, oid in (("YES", "Y_OLD", "OID_O_Y"), ("NO", "N_OLD", "OID_O_N")):
            h.pending_entry_intents[f"LP2A_DB_OLD_{leg}"] = {
                "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "lp2a_slot_id": "LP2A_DB_OLD",
                "market_id": "MKT_OLD",
                "condition_id": "0xOLD",
                "token_id": tok,
                "yes_token_id": "Y_OLD",
                "no_token_id": "N_OLD",
                "outcome": leg,
                "order_id": oid,
                "posted_shares": 20.0,
                "entry_shares": 20.0,
                "bid_px": 0.48,
                "notional_usd": 9.60,
                "daily_pool_usd": 25.0,
                "rewards_max_spread_cents": 4.5,
                "created_ts": None,
                "entry_ts": now_f - 950.0,
                "heartbeat_ts": now_f - 5.0,
                "candle_expiry_ts": now_f + 86400.0 * 4.0,
                "_lp2a_live_est_daily_usd": 0.50,
            }
            ex.order_statuses[oid] = {"status": "LIVE", "matched": 0.0, "is_open": True}
        try:
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertIsNotNone(res.get("entered"))
            self.assertEqual(res["entered"]["market_id"], "MKT_TOP")
        finally:
            h.cleanup()


if __name__ == "__main__":
    unittest.main()
