"""
v11.6 Quadratic Score Optimizer (Levers #1 + #2) — Regression & Adversarial QA Test Suite:
  1. Governance config parity & strict validator bounds for all 5 v11.6 parameters + preserved hard safety invariants.
  2. Lever #1 (Safe In-Spread Penny-Step): boosts quadratic score on wide calm DUAL_BUY spreads while obeying
     `<= best_ask - 2 ticks`, `<= mid - 1 tick`, `bY + bN <= 0.98`, `w1 >= -0.015`, and legacy L1 behavior when off.
  3. Adversarial air-pocket & scratch-floor firewall: refuses to step in on thin books or breach `-$0.015/sh`.
  4. Weather safety firewall: blocks in-spread step-in on weather pools (even without pre-populated cluster_key)
     while allowing calm non-weather pools on the exact same book.
  5. Lever #2 (Zero-Relayer Quad Midpoint Re-Centering): re-centers drifted DUAL_BUY slots (`quad < 45%` or
     asymmetry `>= max(2c, 35%*v)`) with 0 Relayer calls and updates order IDs, bid prices, and live yield telemetry.
  6. Adversarial self-laddering & self-unwind illusion prevention: strips own resting DUAL_BUY bids/mirror-asks
     from public L2 books so stepped-in quotes NEVER self-ladder (`0.46->0.47->0.48`) AND immediately cancel if
     external walls drop below the floor.
  7. Adversarial re-center guards: cash-headroom gate, thin-wall gate, weather no-step-in during re-center,
     cancel race-fill promotion without double-post, and 60s anti-churn check throttle.
  8. Candidate exporter parity (`evaluate_and_export_v8_lp_cover_floor_candidates`): steps in on calm wide spreads
     and blocks step-in on weather markets.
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
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict
from unittest import mock

from src.polymarket_research.detectors_microstructure_and_portfolio import BookLevel, FeeScheduleSpec
from src.polymarket_research.full_throttle_pipeline import InstrumentOrderBook, PeerModuleBridge
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _strip_own_dual_buy_book,
    evaluate_v8_lp_2a_entry_books_and_cover_floor,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    evaluate_lp_reward_and_rebate_market,
)
from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config/polymarket_strategy_and_risk.json"


def _mk_v8_book(token_id: str, bids, asks, tick: float = 0.01) -> V8NormalizedBook:
    return V8NormalizedBook(
        token_id=token_id,
        bids=tuple((float(p), float(s)) for p, s in bids),
        asks=tuple((float(p), float(s)) for p, s in asks),
        tick_size=tick,
    )


def _seed_dual_buy_slot(
    h: _DummyHarvester,
    ex: _FakeDualBuyExecutor,
    *,
    now_f: float,
    b_yes: float,
    b_no: float,
    q_sh: float = 20.0,
    pool: float = 65.0,
    max_sp_c: float = 6.5,
    question: str = "Will PSOE win the second-most seats in Toledo?",
    slug: str = "psoe-toledo-seats",
    cluster_key: str = "",
    last_repeg_ts: float = 0.0,
) -> None:
    shared = {
        "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "quote_mode": "DUAL_BUY",
        "lp2a_slot_id": "LP2A_DB_TEST1",
        "market_id": "MKT_DB_1",
        "condition_id": "0xCOND_DB_1",
        "yes_token_id": "Y_DB",
        "no_token_id": "N_DB",
        "posted_shares": float(q_sh),
        "entry_shares": float(q_sh),
        "daily_pool_usd": float(pool),
        "rewards_max_spread_cents": float(max_sp_c),
        "managed_faml_quoter": True,
        "question": question,
        "slug": slug,
        "cluster_key": cluster_key,
        "created_ts": now_f - 600.0,
        "entry_ts": now_f - 600.0,
        "heartbeat_ts": now_f - 5.0,
        "candle_expiry_ts": now_f + 86400.0 * 5.0,
        "_lp2a_last_repeg_ts": float(last_repeg_ts),
    }
    h.pending_entry_intents["LP2A_DB_TEST1_YES"] = {
        **shared,
        "trade_id": "LP2A_DB_TEST1_YES",
        "outcome": "YES",
        "token_id": "Y_DB",
        "opp_token_id": "N_DB",
        "order_id": "OID_Y_OLD",
        "entry_order_id": "OID_Y_OLD",
        "bid_px": float(b_yes),
        "anchor_bid_px": float(b_yes),
        "notional_usd": round(q_sh * b_yes, 4),
        "posted_notional_usd": round(q_sh * b_yes, 4),
    }
    h.pending_entry_intents["LP2A_DB_TEST1_NO"] = {
        **shared,
        "trade_id": "LP2A_DB_TEST1_NO",
        "outcome": "NO",
        "token_id": "N_DB",
        "opp_token_id": "Y_DB",
        "order_id": "OID_N_OLD",
        "entry_order_id": "OID_N_OLD",
        "bid_px": float(b_no),
        "anchor_bid_px": float(b_no),
        "notional_usd": round(q_sh * b_no, 4),
        "posted_notional_usd": round(q_sh * b_no, 4),
    }
    ex.order_statuses["OID_Y_OLD"] = {"status": "LIVE", "matched": 0.0, "is_open": True}
    ex.order_statuses["OID_N_OLD"] = {"status": "LIVE", "matched": 0.0, "is_open": True}


class TestV116QuadStepInAndRecenter(unittest.TestCase):
    def test_01_governance_config_and_validator_bounds(self):
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        def_rb = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]
        self.assertEqual(set(rb.keys()), set(def_rb.keys()))

        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        m_rb = merged["riskless_boxes"]
        self.assertIsInstance(m_rb["v8_lp_2a_enable_calm_in_spread_step_in"], bool)
        self.assertIn(int(m_rb["v8_lp_2a_in_spread_max_step_ticks"]), (0, 1, 2, 3))
        self.assertIsInstance(m_rb["v8_lp_2a_enable_quad_recenter"], bool)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_quad_recenter_min_eff"]), 0.45)
        self.assertLessEqual(float(m_rb["v8_lp_2a_quad_recenter_min_eff"]), 0.65)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_quad_recenter_cooldown_sec"]), 120.0)
        self.assertLessEqual(float(m_rb["v8_lp_2a_quad_recenter_cooldown_sec"]), 300.0)

        # Hard safety invariants untouched
        self.assertTrue(bool(merged["directional"]["riskless_only_mode"]))
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_cluster_nav_pct"]), 0.15)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_scratch_loss_usd"]), 1.50)
        self.assertLessEqual(float(m_rb["faml_max_daily_loss_usd"]), 7.50)

        # Out-of-bounds validation MUST fail closed
        for bad in (
            {"v8_lp_2a_in_spread_max_step_ticks": 4},
            {"v8_lp_2a_in_spread_max_step_ticks": -1},
            {"v8_lp_2a_quad_recenter_min_eff": 0.95},
            {"v8_lp_2a_quad_recenter_min_eff": 0.05},
            {"v8_lp_2a_quad_recenter_cooldown_sec": 10.0},
            {"v8_lp_2a_quad_recenter_cooldown_sec": 3600.0},
        ):
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad}"):
                _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), {"riskless_boxes": bad})

    def test_02_lever1_calm_wide_spread_step_in_boosts_quad_efficiency_and_respects_flags(self):
        fee0 = FeeScheduleSpec(fee_type="zero", fees_enabled=False, rate=0.0, exponent=1.0)
        # Wide calm spread 0.47/0.53 (6c spread, v=6.5c, deep 500sh wall at 0.47)
        yb_w = _mk_v8_book("Y", [(0.47, 500.0), (0.46, 500.0)], [(0.53, 500.0), (0.54, 500.0)])
        nb_w = _mk_v8_book("N", [(0.47, 500.0), (0.46, 500.0)], [(0.53, 500.0), (0.54, 500.0)])

        ev_l1 = evaluate_lp_reward_and_rebate_market(
            market_id="M_WIDE",
            condition_id="C_WIDE",
            yes_book=yb_w,
            no_book=nb_w,
            fee_spec=fee0,
            daily_pool_usd=65.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=6.5,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            allow_in_spread_step_in=False,
            in_spread_max_step_ticks=2,
        )
        ev_step = evaluate_lp_reward_and_rebate_market(
            market_id="M_WIDE",
            condition_id="C_WIDE",
            yes_book=yb_w,
            no_book=nb_w,
            fee_spec=fee0,
            daily_pool_usd=65.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=6.5,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            allow_in_spread_step_in=True,
            in_spread_max_step_ticks=2,
        )
        self.assertIsNotNone(ev_l1)
        self.assertIsNotNone(ev_step)
        # Legacy flag off stays strictly at L1 (0.47 / 0.47)
        self.assertAlmostEqual(ev_l1.recommended_bid_px, 0.47, places=4)
        self.assertAlmostEqual(ev_l1.recommended_bid_no_px, 0.47, places=4)
        # Step-in active steps +1c to 0.48 / 0.48 (bounded by w1 >= -0.015, <= best_ask - 2tk, bY+bN <= 0.98)
        self.assertAlmostEqual(ev_step.recommended_bid_px, 0.48, places=4)
        self.assertAlmostEqual(ev_step.recommended_bid_no_px, 0.48, places=4)
        self.assertLessEqual(ev_step.recommended_bid_px + ev_step.recommended_bid_no_px, 0.98 + 1e-9)
        self.assertGreaterEqual(ev_step.worst_case_single_fill_pnl_per_share, -0.015 - 1e-9)
        # Quadratic score jumps by ~65% (29.0% -> 47.9%)!
        self.assertGreater(ev_step.our_q_min_score, ev_l1.our_q_min_score * 1.55)

        # 4c spread (0.48/0.52, v=4.5c): jumps 30.9% -> 60.5% (+96% Q_min!) at 0.49/0.49
        yb_4 = _mk_v8_book("Y4", [(0.48, 500.0)], [(0.52, 500.0)])
        nb_4 = _mk_v8_book("N4", [(0.48, 500.0)], [(0.52, 500.0)])
        ev_4 = evaluate_lp_reward_and_rebate_market(
            market_id="M_4C",
            condition_id="C_4C",
            yes_book=yb_4,
            no_book=nb_4,
            fee_spec=fee0,
            daily_pool_usd=50.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=4.5,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            allow_in_spread_step_in=True,
            in_spread_max_step_ticks=2,
        )
        self.assertIsNotNone(ev_4)
        self.assertAlmostEqual(ev_4.recommended_bid_px, 0.49, places=4)
        self.assertAlmostEqual(ev_4.recommended_bid_no_px, 0.49, places=4)
        self.assertGreater(ev_4.our_q_min_score / 20.0, 0.58)

        # Tight 2c spread (0.49/0.51): MUST NOT step ahead of 0.49
        yb_t = _mk_v8_book("YT", [(0.49, 500.0)], [(0.51, 500.0)])
        nb_t = _mk_v8_book("NT", [(0.49, 500.0)], [(0.51, 500.0)])
        ev_t = evaluate_lp_reward_and_rebate_market(
            market_id="M_TIGHT",
            condition_id="C_TIGHT",
            yes_book=yb_t,
            no_book=nb_t,
            fee_spec=fee0,
            daily_pool_usd=50.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=4.5,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            allow_in_spread_step_in=True,
            in_spread_max_step_ticks=2,
        )
        self.assertIsNotNone(ev_t)
        self.assertAlmostEqual(ev_t.recommended_bid_px, 0.49, places=4)
        self.assertAlmostEqual(ev_t.recommended_bid_no_px, 0.49, places=4)

    def test_03_lever1_adversarial_air_pocket_and_scratch_floor_firewall(self):
        fee0 = FeeScheduleSpec(fee_type="zero", fees_enabled=False, rate=0.0, exponent=1.0)
        # Thin top bid (2sh @ 0.47, then cliff to 0.45 x 500) -> unw ~ 0.452/sh.
        # Stepping to 0.48 would give w1 = -0.028 < -0.015 -> MUST REFUSE step-in!
        yb_air = _mk_v8_book("YA", [(0.47, 2.0), (0.45, 500.0)], [(0.53, 500.0)])
        nb_air = _mk_v8_book("NA", [(0.47, 2.0), (0.45, 500.0)], [(0.53, 500.0)])
        ev_air = evaluate_lp_reward_and_rebate_market(
            market_id="M_AIR",
            condition_id="C_AIR",
            yes_book=yb_air,
            no_book=nb_air,
            fee_spec=fee0,
            daily_pool_usd=80.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=6.5,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            allow_in_spread_step_in=True,
            in_spread_max_step_ticks=2,
        )
        self.assertIsNotNone(ev_air)
        self.assertLessEqual(ev_air.recommended_bid_px, 0.46 + 1e-9, "Must not step ahead of thin top bid into air pocket")
        self.assertGreaterEqual(ev_air.worst_case_single_fill_pnl_per_share, -0.015 - 1e-9)

        # Even on deep 0.46/0.54 (8c spread), max_step=2 MUST NOT step +2c to 0.48 because 0.46-0.48 = -0.020 < -0.015!
        yb_8 = _mk_v8_book("Y8", [(0.46, 500.0)], [(0.54, 500.0)])
        nb_8 = _mk_v8_book("N8", [(0.46, 500.0)], [(0.54, 500.0)])
        ev_8 = evaluate_lp_reward_and_rebate_market(
            market_id="M_8C",
            condition_id="C_8C",
            yes_book=yb_8,
            no_book=nb_8,
            fee_spec=fee0,
            daily_pool_usd=90.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=6.5,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            allow_in_spread_step_in=True,
            in_spread_max_step_ticks=2,
        )
        self.assertIsNotNone(ev_8)
        self.assertAlmostEqual(ev_8.recommended_bid_px, 0.47, places=4)
        self.assertAlmostEqual(ev_8.recommended_bid_no_px, 0.47, places=4)
        self.assertGreaterEqual(ev_8.worst_case_single_fill_pnl_per_share, -0.015 - 1e-9)

    def test_04_lever1_weather_firewall_blocks_step_in_on_weather_allows_calm(self):
        now_f = 1_795_520_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        wide_y = {"best_bid": 0.47, "best_ask": 0.53, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.47, "size": 500.0}, {"price": 0.46, "size": 500.0}, {"price": 0.45, "size": 500.0}, {"price": 0.44, "size": 500.0}], "asks": [{"price": 0.53, "size": 500.0}]}
        wide_n = {"best_bid": 0.47, "best_ask": 0.53, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.47, "size": 500.0}, {"price": 0.46, "size": 500.0}, {"price": 0.45, "size": 500.0}, {"price": 0.44, "size": 500.0}], "asks": [{"price": 0.53, "size": 500.0}]}
        h = _DummyHarvester(ex, cfg={}, books={"Y_W": wide_y, "N_W": wide_n}, now_ts=now_f)
        try:
            # Weather market WITHOUT pre-populated cluster_key -> MUST still stay at L1 0.47/0.47!
            cand_wx = {
                "market_id": "MKT_WX_FIREWALL",
                "condition_id": "0xWXFW",
                "yes_token_id": "Y_W",
                "no_token_id": "N_W",
                "daily_pool_usd": 65.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 6.5,
                "managed_faml_quoter": True,
                "end_ts": now_f + 86400.0 * 2.0,
                "question": "Will the highest temperature in London be 7°C on November 26?",
                "slug": "highest-temperature-in-london-7c-nov26",
            }
            ok_wx, meta_wx = evaluate_v8_lp_2a_entry_books_and_cover_floor(
                h,
                cand_wx,
                now_ts=now_f,
                q_shares=20,
                min_rew_sz=20.0,
                allow_managed_loss=True,
                managed_min_floor_ps=-0.015,
                strict_calm_mode=True,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                enable_calm_in_spread_step_in=True,
                in_spread_max_step_ticks=2,
            )
            self.assertTrue(ok_wx, f"Expected weather L1 quote to pass, got {meta_wx}")
            self.assertAlmostEqual(float(meta_wx["b_yes"]), 0.47, places=4, msg="Weather MUST NOT penny-step ahead of best_bid")
            self.assertAlmostEqual(float(meta_wx["b_no"]), 0.47, places=4)

            # Calm non-weather market on the exact same wide book -> MUST step in to 0.48/0.48!
            cand_calm = {
                **cand_wx,
                "market_id": "MKT_CALM_STEP",
                "condition_id": "0xCALMS",
                "question": "Will PSOE win the second-most seats in Toledo?",
                "slug": "psoe-toledo-seats",
            }
            ok_cm, meta_cm = evaluate_v8_lp_2a_entry_books_and_cover_floor(
                h,
                cand_calm,
                now_ts=now_f,
                q_shares=20,
                min_rew_sz=20.0,
                allow_managed_loss=True,
                managed_min_floor_ps=-0.015,
                strict_calm_mode=True,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                enable_calm_in_spread_step_in=True,
                in_spread_max_step_ticks=2,
            )
            self.assertTrue(ok_cm, f"Expected calm step-in to pass, got {meta_cm}")
            self.assertAlmostEqual(float(meta_cm["b_yes"]), 0.48, places=4)
            self.assertAlmostEqual(float(meta_cm["b_no"]), 0.48, places=4)
        finally:
            h.cleanup()

    def test_05_lever2_quad_recenter_re_centers_drifted_slot_zero_relayer(self):
        now_f = 1_795_530_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=True)  # Even with Relayer deferred, 0 Relayer needed!
        # Book midpoint drifted to 0.52 (bids 0.49 / asks 0.55 on YES; bids 0.45 / asks 0.51 on NO).
        # Our resting orders are stale at bY=0.47, bN=0.47 (sY=5c -> quad = ((6.5-5)/6.5)^2 = 5.3% < 45%!).
        books = {
            "Y_DB": {"best_bid": 0.49, "best_ask": 0.55, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 400.0}, {"price": 0.47, "size": 20.0}, {"price": 0.46, "size": 400.0}, {"price": 0.45, "size": 400.0}, {"price": 0.44, "size": 400.0}], "asks": [{"price": 0.55, "size": 400.0}]},
            "N_DB": {"best_bid": 0.45, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.47, "size": 20.0}, {"price": 0.45, "size": 400.0}, {"price": 0.44, "size": 400.0}, {"price": 0.43, "size": 400.0}, {"price": 0.42, "size": 400.0}], "asks": [{"price": 0.51, "size": 400.0}]},
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.015,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_block_weather_markets": False,
            "v8_lp_2a_defensive_behind_l1_ticks": 0,
            "v8_lp_2a_min_bid_wall_3c_shares": 100.0,
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_calm_in_spread_step_in": True,
            "v8_lp_2a_in_spread_max_step_ticks": 2,
            "v8_lp_2a_enable_quad_recenter": True,
            "v8_lp_2a_quad_recenter_min_eff": 0.45,
            "v8_lp_2a_quad_recenter_cooldown_sec": 120.0,
            "v8_lp_2a_max_concurrent_slots": 1,
            "paused_riskless_sleeves": [],
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[], books=books, now_ts=now_f)
        _seed_dual_buy_slot(h, ex, now_f=now_f, b_yes=0.47, b_no=0.47, q_sh=20.0, pool=65.0, max_sp_c=6.5)
        try:
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            # Cancelled old resting pair + reposted centered stepped-in pair (0.50 / 0.46) with 0 Relayer ops!
            self.assertEqual(len(ex.split_calls), 0)
            self.assertEqual(len(ex.merge_calls), 0)
            self.assertEqual({c[0] for c in ex.cancel_calls}, {"OID_Y_OLD", "OID_N_OLD"})
            self.assertEqual(len(ex.entry_batch_calls), 1)
            it_y = h.pending_entry_intents["LP2A_DB_TEST1_YES"]
            it_n = h.pending_entry_intents["LP2A_DB_TEST1_NO"]
            self.assertNotEqual(it_y["order_id"], "OID_Y_OLD")
            self.assertNotEqual(it_n["order_id"], "OID_N_OLD")
            self.assertAlmostEqual(float(it_y["bid_px"]), 0.50, places=4)
            self.assertAlmostEqual(float(it_n["bid_px"]), 0.46, places=4)
            self.assertAlmostEqual(float(it_y["_lp2a_last_repeg_ts"]), now_f, places=2)
            self.assertGreater(float(it_y["_lp2a_live_est_daily_usd"]), 1.0)
        finally:
            h.cleanup()

    def test_06_adversarial_no_self_laddering_and_external_wall_pull_detection(self):
        now_f = 1_795_540_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        # External book is 0.46/0.54 (v=6.5c). We stepped +1c to 0.47/0.47 (20sh), so our OWN 20sh appears
        # at best_bid=0.47 and mirror best_ask=0.53! Even though quad_eff = 29% < 45%, we MUST NOT self-ladder to 0.48!
        books_self = {
            "Y_DB": {"best_bid": 0.47, "best_ask": 0.53, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.47, "size": 20.0}, {"price": 0.46, "size": 500.0}], "asks": [{"price": 0.53, "size": 20.0}, {"price": 0.54, "size": 500.0}]},
            "N_DB": {"best_bid": 0.47, "best_ask": 0.53, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.47, "size": 20.0}, {"price": 0.46, "size": 500.0}], "asks": [{"price": 0.53, "size": 20.0}, {"price": 0.54, "size": 500.0}]},
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.015,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_block_weather_markets": False,
            "v8_lp_2a_defensive_behind_l1_ticks": 0,
            "v8_lp_2a_min_bid_wall_3c_shares": 100.0,
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_calm_in_spread_step_in": True,
            "v8_lp_2a_in_spread_max_step_ticks": 2,
            "v8_lp_2a_enable_quad_recenter": True,
            "v8_lp_2a_quad_recenter_min_eff": 0.45,
            "v8_lp_2a_quad_recenter_cooldown_sec": 120.0,
            "v8_lp_2a_max_concurrent_slots": 1,
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[], books=books_self, now_ts=now_f)
        _seed_dual_buy_slot(h, ex, now_f=now_f, b_yes=0.47, b_no=0.47, q_sh=20.0, pool=80.0, max_sp_c=6.5, last_repeg_ts=now_f - 300.0)
        try:
            # Verify helper strips own bid + mirror ask cleanly
            nb_in = _mk_v8_book("Y_DB", [(0.47, 20.0), (0.46, 500.0)], [(0.53, 20.0), (0.54, 500.0)])
            nb_ext = _strip_own_dual_buy_book(nb_in, own_bid_px=0.47, own_bid_sz=20.0, own_mirror_ask_px=0.53, own_mirror_ask_sz=20.0)
            self.assertAlmostEqual(nb_ext.best_bid, 0.46, places=4)
            self.assertAlmostEqual(nb_ext.best_ask, 0.54, places=4)

            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(ex.cancel_calls, [], "MUST NOT self-ladder ahead of own stepped-in 0.47 bid!")
            self.assertEqual(ex.entry_batch_calls, [])
            self.assertAlmostEqual(float(h.pending_entry_intents["LP2A_DB_TEST1_YES"]["bid_px"]), 0.47, places=4)
            self.assertAlmostEqual(float(h.pending_entry_intents["LP2A_DB_TEST1_YES"]["_lp2a_last_quad_check_ts"]), now_f, places=2)

            # Now external makers pull the 0.46 wall down to 0.44 while our own 20sh@0.47 sits alone!
            # Real unwind floor is 0.44 - 0.47 = -0.030 < -0.020 -> MUST pull exposed quote immediately!
            now_f2 = now_f + 10.0
            h._ws_books["Y_DB"] = {"best_bid": 0.47, "best_ask": 0.53, "tick_size": 0.01, "_ws_ts": now_f2, "ts": now_f2, "bids": [{"price": 0.47, "size": 20.0}, {"price": 0.44, "size": 500.0}], "asks": [{"price": 0.53, "size": 20.0}, {"price": 0.54, "size": 500.0}]}
            h._ws_books["N_DB"] = {"best_bid": 0.47, "best_ask": 0.53, "tick_size": 0.01, "_ws_ts": now_f2, "ts": now_f2, "bids": [{"price": 0.47, "size": 20.0}, {"price": 0.46, "size": 500.0}], "asks": [{"price": 0.53, "size": 20.0}, {"price": 0.54, "size": 500.0}]}
            ex.books = dict(h._ws_books)
            res2 = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f2)
            self.assertEqual(h.pending_entry_intents, {}, f"Must cancel exposed stepped-in quote when external wall drops! res={res2}")
            self.assertEqual({c[0] for c in ex.cancel_calls}, {"OID_Y_OLD", "OID_N_OLD"})
        finally:
            h.cleanup()

    def test_07_adversarial_recenter_cash_wall_weather_and_race_fill_guards(self):
        now_f = 1_795_550_000.0
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.015,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_block_weather_markets": False,
            "v8_lp_2a_defensive_behind_l1_ticks": 0,
            "v8_lp_2a_min_bid_wall_3c_shares": 100.0,
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_calm_in_spread_step_in": True,
            "v8_lp_2a_in_spread_max_step_ticks": 2,
            "v8_lp_2a_enable_quad_recenter": True,
            "v8_lp_2a_quad_recenter_min_eff": 0.45,
            "v8_lp_2a_quad_recenter_cooldown_sec": 120.0,
            "v8_lp_2a_max_concurrent_slots": 1,
            "paused_riskless_sleeves": [],
        }
        drifted_books = {
            "Y_DB": {"best_bid": 0.49, "best_ask": 0.55, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 400.0}, {"price": 0.46, "size": 400.0}, {"price": 0.45, "size": 400.0}, {"price": 0.44, "size": 400.0}], "asks": [{"price": 0.55, "size": 400.0}]},
            "N_DB": {"best_bid": 0.45, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.45, "size": 400.0}, {"price": 0.44, "size": 400.0}, {"price": 0.43, "size": 400.0}, {"price": 0.42, "size": 400.0}], "asks": [{"price": 0.51, "size": 400.0}]},
        }

        _unpause_lp2a = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "paused_riskless_sleeves": [],
        }

        # (a) Insufficient free cash for +$0.40 extra notional (0.47+0.47=0.94 -> 0.50+0.46=0.96)
        ex_low = _FakeDualBuyExecutor(collat=19.20, rl_defer=False)  # pend_cash = 18.80 -> free = $0.40 < $0.40 + $1.00!
        h_low = _DummyHarvester(ex_low, cfg=cfg, cands=[], books=drifted_books, now_ts=now_f)
        _seed_dual_buy_slot(h_low, ex_low, now_f=now_f, b_yes=0.47, b_no=0.47, q_sh=20.0, pool=65.0, max_sp_c=6.5)
        try:
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_lp2a):
                step_v8_lp_2a_cover_floor_orchestrator(h_low, now_ts=now_f)
            self.assertEqual(ex_low.cancel_calls, [], "Must NOT re-center when free cash < extra_notional + $1.00")
            self.assertEqual(ex_low.entry_batch_calls, [])
        finally:
            h_low.cleanup()

        # (b) Thin external bid wall (< 80sh) blocks re-center
        thin_books = {
            "Y_DB": {"best_bid": 0.49, "best_ask": 0.55, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 65.0}, {"price": 0.45, "size": 400.0}, {"price": 0.44, "size": 400.0}, {"price": 0.43, "size": 400.0}], "asks": [{"price": 0.55, "size": 400.0}]},
            "N_DB": {"best_bid": 0.45, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.45, "size": 400.0}, {"price": 0.44, "size": 400.0}, {"price": 0.43, "size": 400.0}, {"price": 0.42, "size": 400.0}], "asks": [{"price": 0.51, "size": 400.0}]},
        }
        ex_thin = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        h_thin = _DummyHarvester(ex_thin, cfg=cfg, cands=[], books=thin_books, now_ts=now_f)
        _seed_dual_buy_slot(h_thin, ex_thin, now_f=now_f, b_yes=0.47, b_no=0.47, q_sh=20.0, pool=65.0, max_sp_c=6.5)
        try:
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_lp2a):
                step_v8_lp_2a_cover_floor_orchestrator(h_thin, now_ts=now_f)
            self.assertEqual(ex_thin.cancel_calls, [], "Must NOT re-center when bid wall < max(2.5*q, 80)")
            self.assertEqual(ex_thin.entry_batch_calls, [])
        finally:
            h_thin.cleanup()

        # (c1) Anti-churn + 60s check throttle: on mid=0.52, weather L1 (0.49/0.45) only lifts Q_min +21.5% (<+25%)
        # over single-sided Q/3 floor (23.9% -> 29.0%), so it MUST skip churn and stamp _lp2a_last_quad_check_ts!
        ex_wx_skip = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        h_wx_skip = _DummyHarvester(ex_wx_skip, cfg=cfg, cands=[], books=drifted_books, now_ts=now_f)
        _seed_dual_buy_slot(
            h_wx_skip,
            ex_wx_skip,
            now_f=now_f,
            b_yes=0.47,
            b_no=0.47,
            q_sh=20.0,
            pool=65.0,
            max_sp_c=6.5,
            question="Will the highest temperature in Shanghai be 13°C on November 26?",
            slug="highest-temperature-in-shanghai-13c",
            cluster_key="",
        )
        try:
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_lp2a):
                step_v8_lp_2a_cover_floor_orchestrator(h_wx_skip, now_ts=now_f)
            self.assertEqual(ex_wx_skip.cancel_calls, [], "Anti-churn must skip <+25% Q_min lift")
            self.assertEqual(ex_wx_skip.entry_batch_calls, [])
            self.assertAlmostEqual(
                float(h_wx_skip.pending_entry_intents["LP2A_DB_TEST1_YES"].get("_lp2a_last_quad_check_ts") or 0.0),
                now_f,
                places=2,
            )
        finally:
            h_wx_skip.cleanup()

        # (c2) Larger weather drift (mid=0.53, 0.51/0.55 & 0.45/0.49, max_sp=4.5c -> +53% Q_min lift):
        # weather slot re-centers ONLY to L1 (0.51 / 0.45), NEVER stepping ahead of best_bid to 0.52 / 0.46!
        drifted_wx_books = {
            "Y_DB": {"best_bid": 0.51, "best_ask": 0.55, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.51, "size": 200.0}, {"price": 0.50, "size": 60.0}, {"price": 0.46, "size": 60.0}, {"price": 0.45, "size": 60.0}], "asks": [{"price": 0.55, "size": 200.0}]},
            "N_DB": {"best_bid": 0.45, "best_ask": 0.49, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.45, "size": 200.0}, {"price": 0.44, "size": 60.0}, {"price": 0.43, "size": 60.0}], "asks": [{"price": 0.49, "size": 200.0}]},
        }
        ex_wx = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        h_wx = _DummyHarvester(ex_wx, cfg=cfg, cands=[], books=drifted_wx_books, now_ts=now_f)
        _seed_dual_buy_slot(
            h_wx,
            ex_wx,
            now_f=now_f,
            b_yes=0.46,
            b_no=0.46,
            q_sh=20.0,
            pool=65.0,
            max_sp_c=4.5,
            question="Will the highest temperature in Shanghai be 13°C on November 26?",
            slug="highest-temperature-in-shanghai-13c",
            cluster_key="",
        )
        try:
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_lp2a):
                step_v8_lp_2a_cover_floor_orchestrator(h_wx, now_ts=now_f)
            self.assertEqual(len(ex_wx.entry_batch_calls), 1)
            self.assertAlmostEqual(float(h_wx.pending_entry_intents["LP2A_DB_TEST1_YES"]["bid_px"]), 0.51, places=4)
            self.assertAlmostEqual(float(h_wx.pending_entry_intents["LP2A_DB_TEST1_NO"]["bid_px"]), 0.45, places=4)
        finally:
            h_wx.cleanup()

        # (d) Race fill detected during cancel -> promotes/unwinds cleanly WITHOUT double-posting new batch!
        ex_race = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        orig_cancel = ex_race.cancel_order

        def _race_cancel(oid: str, *, token_id: str = "", side: str = "", **kwargs):
            res_c = orig_cancel(oid, token_id=token_id, side=side, **kwargs)
            if oid == "OID_Y_OLD":
                res_c["matched"] = 20.0
            return res_c

        ex_race.cancel_order = _race_cancel  # type: ignore[method-assign]
        h_race = _DummyHarvester(ex_race, cfg=cfg, cands=[], books=drifted_books, now_ts=now_f)
        _seed_dual_buy_slot(h_race, ex_race, now_f=now_f, b_yes=0.47, b_no=0.47, q_sh=20.0, pool=65.0, max_sp_c=6.5)
        try:
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_lp2a):
                step_v8_lp_2a_cover_floor_orchestrator(h_race, now_ts=now_f)
            self.assertEqual(ex_race.entry_batch_calls, [], "MUST NOT repost new DUAL_BUY batch after cancel race fill!")
            self.assertEqual(h_race.pending_entry_intents, {})
            self.assertGreaterEqual(len(ex_race.unwind_calls), 1, "Race-filled single leg must unwind cleanly")
        finally:
            h_race.cleanup()

    def test_08_candidate_exporter_applies_step_in_to_calm_and_blocks_weather(self):
        now_f = 1_795_560_000.0
        end_iso = (datetime.now(timezone.utc) + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        events = [
            {
                "id": "EV_CALM",
                "title": "Toledo Election",
                "markets": [
                    {
                        "id": "MKT_EXP_CALM",
                        "conditionId": "0xEXPC",
                        "question": "Will PSOE win the second-most seats in Toledo?",
                        "slug": "psoe-toledo-seats",
                        "clobTokenIds": json.dumps(["YT_CALM", "NT_CALM"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "endDate": end_iso,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 6.5,
                        "clobRewards": [{"rewardsDailyRate": 65.0}],
                        "orderPriceMinTickSize": 0.01,
                    }
                ],
            },
            {
                "id": "EV_WX",
                "title": "London Weather",
                "markets": [
                    {
                        "id": "MKT_EXP_WX",
                        "conditionId": "0xEXPW",
                        "question": "Will the highest temperature in London be 7°C on November 30?",
                        "slug": "highest-temperature-in-london-7c-nov30",
                        "clobTokenIds": json.dumps(["YT_WX", "NT_WX"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "endDate": end_iso,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 6.5,
                        "clobRewards": [{"rewardsDailyRate": 65.0}],
                        "orderPriceMinTickSize": 0.01,
                    }
                ],
            },
        ]
        books = {
            tok: InstrumentOrderBook(
                instrument_id=tok,
                bids=(BookLevel(price=0.47, size=500.0), BookLevel(price=0.46, size=500.0)),
                asks=(BookLevel(price=0.53, size=500.0), BookLevel(price=0.54, size=500.0)),
                min_order_size=5.0,
                tick_size=0.01,
                book_timestamp_sec=now_f,
            )
            for tok in ("YT_CALM", "NT_CALM", "YT_WX", "NT_WX")
        }
        bridge = PeerModuleBridge()
        with tempfile.TemporaryDirectory() as tmp:
            out_p = Path(tmp) / "cands.json"
            res = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                books,
                out_path=out_p,
                reconciled_nav_usd=263.94,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.015,
                strict_calm_mode=True,
                min_entry_midpoint=0.15,
                max_entry_midpoint=0.85,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                enable_calm_in_spread_step_in=True,
                in_spread_max_step_ticks=2,
                now_ts=now_f,
            )
            cands_out = (res.get("payload") or {}).get("candidates") or []
            by_mid = {str(c["market_id"]): c for c in cands_out}
            self.assertIn("MKT_EXP_CALM", by_mid)
            self.assertIn("MKT_EXP_WX", by_mid)
            # Calm pool steps inside to 0.48/0.48; Weather pool stays strictly at L1 0.47/0.47!
            self.assertAlmostEqual(float(by_mid["MKT_EXP_CALM"]["bid_yes_px"]), 0.48, places=4)
            self.assertAlmostEqual(float(by_mid["MKT_EXP_CALM"]["bid_no_px"]), 0.48, places=4)
            self.assertAlmostEqual(float(by_mid["MKT_EXP_WX"]["bid_yes_px"]), 0.47, places=4)
            self.assertAlmostEqual(float(by_mid["MKT_EXP_WX"]["bid_no_px"]), 0.47, places=4)
            self.assertGreater(float(by_mid["MKT_EXP_CALM"]["our_q_min_score"]), float(by_mid["MKT_EXP_WX"]["our_q_min_score"]) * 1.5)

    def test_09_v117_passive_recovery_180s_absolute_cap_and_45s_dollar_stop_kill_bag_holding(self):
        now_f = 1_795_570_000.0
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_max_scratch_loss_per_share": 0.015,
            "v8_lp_2a_max_scratch_loss_usd": 1.50,
            "v8_lp_2a_enable_gap_passive_recovery": True,
            "v8_lp_2a_enable_calm_fill_passive_merge_recovery": False,
            "paused_riskless_sleeves": [],
        }

        def _mk_pos(ts0: float, *, bid_y: float, ask_y: float, cost: float = 13.86) -> Dict[str, Any]:
            return {
                "trade_id": "LP2A_REC_TEST",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "market_id": "MKT_REC",
                "condition_id": "0xREC",
                "yes_token_id": "Y_REC",
                "no_token_id": "N_REC",
                "entry_shares": 22.0,
                "held_yes_shares": 22.0,
                "held_no_shares": 0.0,
                "remaining_shares": 22.0,
                "filled_yes_shares": 0.0,
                "filled_yes_cash_usd": 0.0,
                "filled_no_shares": 0.0,
                "filled_no_cash_usd": 0.0,
                "entry_cost_usd": cost,
                "remaining_cost_basis": cost,
                "credited_leg_cash_usd": 0.0,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
                "neg_risk": False,
                "managed_faml_quoter": True,
                "entry_ts": ts0 - 10.0,
                "candle_expiry_ts": ts0 + 86400.0 * 3.0,
                "_latest_yes_book": {"_ws_ts": ts0, "bids": [{"price": str(bid_y), "size": "500"}], "asks": [{"price": str(ask_y), "size": "500"}]},
                "_latest_no_book": {"_ws_ts": ts0, "bids": [{"price": str(round(1.0 - ask_y, 2)), "size": "500"}], "asks": [{"price": str(round(1.0 - bid_y, 2)), "size": "500"}]},
            }

        _unpause_rec = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "paused_riskless_sleeves": [],
        }

        # (a) Wide flickering spread (5c spread, so _tight_ts NEVER starts!) with <=2c/sh & <$1.50 loss rests at T+0,
        # then MUST hard-stop at T+185s via 180s absolute hold cap!
        ex_a = _FakeDualBuyExecutor(collat=200.0, rl_defer=False)
        h_a = _DummyHarvester(ex_a, cfg=cfg, cands=[], books={}, now_ts=now_f)
        pos_a = _mk_pos(now_f, bid_y=0.58, ask_y=0.63, cost=13.20)  # loss = (0.60-0.58)*22 = $0.44 < $1.50 & 2c < 2.5c/sh
        h_a.active_positions["LP2A_REC_TEST"] = pos_a
        try:
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_rec):
                step_v8_lp_2a_cover_floor_orchestrator(h_a, now_ts=now_f)
                self.assertIn("LP2A_REC_TEST", h_a.active_positions)
                self.assertEqual(len(ex_a.unwind_calls), 0)
                # At T+185s, even with wide 5c spread (_tight_ts=0), 180s absolute hold cap MUST fire FAK exit!
                pos_a["_latest_yes_book"]["_ws_ts"] = now_f + 185.0
                pos_a["_latest_no_book"]["_ws_ts"] = now_f + 185.0
                ex_a.books["Y_REC"] = {"best_bid": 0.58}
                res_a = step_v8_lp_2a_cover_floor_orchestrator(h_a, now_ts=now_f + 185.0)
            self.assertEqual(len(res_a["closed"]), 1)
            self.assertEqual(res_a["closed"][0]["close_reason"], "LP_2A_GAP_EMERGENCY_STOP_UNWOUND")
            self.assertEqual(h_a.active_positions, {})
        finally:
            h_a.cleanup()

        # (b) v12.11 Immediate hard-stop on >=$1.50 unrealized loss (loss = (0.63-0.54)*22 = $1.98 >= $1.50)!
        ex_b = _FakeDualBuyExecutor(collat=200.0, rl_defer=False)
        h_b = _DummyHarvester(ex_b, cfg=cfg, cands=[], books={}, now_ts=now_f)
        pos_b = _mk_pos(now_f, bid_y=0.54, ask_y=0.59, cost=13.86)  # loss = (0.63-0.54)*22 = $1.98 >= $1.50
        h_b.active_positions["LP2A_REC_TEST"] = pos_b
        try:
            ex_b.books["Y_REC"] = {"best_bid": 0.54}
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_rec):
                res_b = step_v8_lp_2a_cover_floor_orchestrator(h_b, now_ts=now_f)
            self.assertEqual(len(res_b["closed"]), 1)
            self.assertEqual(res_b["closed"][0]["close_reason"], "LP_2A_GAP_EMERGENCY_STOP_UNWOUND")
        finally:
            h_b.cleanup()

    def test_10_v117_pre_metar_weather_24h_zero_loss_exit_shield_preserves_calm_slots(self):
        now_f = 1_795_580_000.0
        books = {
            "Y_DB": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 400.0}], "asks": [{"price": 0.52, "size": 400.0}]},
            "N_DB": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 400.0}], "asks": [{"price": 0.52, "size": 400.0}]},
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_weather_min_tte_hours": 26.0,
            "v8_lp_2a_weather_short_tte_max_neg_floor": 0.005,
            "v8_lp_2a_exit_min_tte_sec": 3600.0,
            "v8_lp_2a_max_concurrent_slots": 1,
        }
        # Weather slot aged down to 20h TTE (<= 24h pre-METAR cutoff) -> MUST cancel cleanly at $0.00 loss!
        ex_wx = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        h_wx = _DummyHarvester(ex_wx, cfg=cfg, cands=[], books=books, now_ts=now_f)
        _seed_dual_buy_slot(
            h_wx, ex_wx, now_f=now_f, b_yes=0.48, b_no=0.48,
            question="Will the highest temperature in Shanghai be 13°C on November 25?",
            slug="highest-temperature-in-shanghai-13c",
        )
        for iv in h_wx.pending_entry_intents.values():
            iv["candle_expiry_ts"] = now_f + 20.0 * 3600.0
        try:
            step_v8_lp_2a_cover_floor_orchestrator(h_wx, now_ts=now_f)
            self.assertEqual(h_wx.pending_entry_intents, {}, "Weather slot <24h TTE must auto-cancel at $0 loss before METAR")
            self.assertEqual({c[0] for c in ex_wx.cancel_calls}, {"OID_Y_OLD", "OID_N_OLD"})
        finally:
            h_wx.cleanup()

        # Calm non-weather slot at 20h TTE -> MUST stay open!
        ex_cm = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        h_cm = _DummyHarvester(ex_cm, cfg=cfg, cands=[], books=books, now_ts=now_f)
        _seed_dual_buy_slot(h_cm, ex_cm, now_f=now_f, b_yes=0.48, b_no=0.48)
        for iv in h_cm.pending_entry_intents.values():
            iv["candle_expiry_ts"] = now_f + 20.0 * 3600.0
        try:
            step_v8_lp_2a_cover_floor_orchestrator(h_cm, now_ts=now_f)
            self.assertEqual(len(h_cm.pending_entry_intents), 2, "Non-weather calm slot at 20h TTE must stay open")
            self.assertEqual(ex_cm.cancel_calls, [])
        finally:
            h_cm.cleanup()

    def test_11_v117_faml_breaker_credits_same_day_official_rewards_only_and_keeps_gross_and_strike_caps(self):
        from types import SimpleNamespace
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker

        now_f = 1_795_500_000.0  # 2026-11-24 UTC
        cfg = {
            "isolate_faml_and_r1_daily_loss_breakers": True,
            "faml_max_daily_loss_usd": 7.50,
            "faml_max_daily_gross_loss_usd": 12.00,
            "faml_max_daily_losses_per_sleeve": 3,
            "r1_max_daily_loss_usd": 7.50,
            "r1_max_daily_gross_loss_usd": 12.00,
            "r1_max_daily_losses_per_sleeve": 3,
        }
        # 10 small -$0.80 scratches = -$8.00 net / $8.00 gross / 0 severe strikes (>-1.25)
        small_scratches = [
            {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "settled_at_utc": "2026-11-24T04:00:00Z", "net_pnl_usd": -0.80, "won": False}
            for _ in range(10)
        ]
        # (a) Same-day verified +$3.50 official LP rewards -> true net_dd = $4.50 < $7.50 -> ALLOWED!
        h_ok = SimpleNamespace(
            dry_run=False,
            closed_positions=list(small_scratches),
            official_lp_rewards_today_usd=3.50,
            official_lp_rewards_updated_utc="2026-11-24T05:48:00Z",
        )
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(h_ok, cfg, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_f))

        # (b) Stale YESTERDAY rewards -> MUST NOT credit -> BLOCKED ($8.00 >= $7.50)!
        h_stale = SimpleNamespace(
            dry_run=False,
            closed_positions=list(small_scratches),
            official_lp_rewards_today_usd=10.00,
            official_lp_rewards_updated_utc="2026-11-23T23:59:00Z",
        )
        veto_st = evaluate_r1_and_faml_daily_loss_breaker(h_stale, cfg, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_f)
        self.assertIn("FAML_DAILY_LOSS_CAP_REACHED", str(veto_st or ""))

        # (c) Gross loss >= $12.00 STILL hard-stops even with +$30 official rewards!
        gross_scratches = [
            {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "settled_at_utc": "2026-11-24T04:00:00Z", "net_pnl_usd": -0.80, "won": False}
            for _ in range(16)  # -$12.80 gross
        ]
        h_gross = SimpleNamespace(
            dry_run=False,
            closed_positions=gross_scratches,
            official_lp_rewards_today_usd=30.00,
            official_lp_rewards_updated_utc="2026-11-24T05:48:00Z",
        )
        veto_gr = evaluate_r1_and_faml_daily_loss_breaker(h_gross, cfg, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_f)
        self.assertIn("FAML_DAILY_GROSS_LOSS_CAP_REACHED", str(veto_gr or ""))

        # (d) 3 severe (<=-$1.25) strikes STILL hard-stops even with +$30 official rewards!
        severe_3 = [
            {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "settled_at_utc": "2026-11-24T04:00:00Z", "net_pnl_usd": -1.40, "won": False}
            for _ in range(3)
        ]
        h_str = SimpleNamespace(
            dry_run=False,
            closed_positions=severe_3,
            official_lp_rewards_today_usd=30.00,
            official_lp_rewards_updated_utc="2026-11-24T05:48:00Z",
        )
        veto_str = evaluate_r1_and_faml_daily_loss_breaker(h_str, cfg, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_f)
        self.assertIn("FAML_DAILY_SLEEVE_LOSS_COUNT_CAP", str(veto_str or ""))

        # (e) Directional R1 (S2_EXACT_TWAP_LOCK) NEVER gets official LP rewards credit!
        r1_losses = [
            {"sleeve": "S2_EXACT_TWAP_LOCK", "settled_at_utc": "2026-11-24T04:00:00Z", "net_pnl_usd": -4.00, "won": False}
            for _ in range(2)
        ]
        h_r1 = SimpleNamespace(
            dry_run=False,
            closed_positions=r1_losses,
            official_lp_rewards_today_usd=20.00,
            official_lp_rewards_updated_utc="2026-11-24T05:48:00Z",
        )
        veto_r1 = evaluate_r1_and_faml_daily_loss_breaker(h_r1, cfg, sleeve="S2_EXACT_TWAP_LOCK", now_ts=now_f)
        self.assertIn("R1_DAILY_LOSS_CAP_REACHED", str(veto_r1 or ""))


if __name__ == "__main__":
    unittest.main()
