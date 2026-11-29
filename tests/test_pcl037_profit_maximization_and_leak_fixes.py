"""
Regression & adversarial test suite for PCL-037 (v13.3 Live Profit Maximization & Leak Elimination):
  1. LP_2A exporter respects `v8_lp_2a_min_est_daily_yield_usd` (fixes hardcoded $0.50 floor that dropped
     $200/d Howard Lutnick mkt=7179306 at $0.482/d) and unlocks deep ultra-calm Fortresses with 20sh ahead.
  2. `passes_lp2a_fortress_calm_hard_gate` blocks short-TTE (<48h) active resolution cliffs (vol >= $2.5k/d)
     on entry while preserving calm multi-week Fortresses and blocking $1,632 Ornn H200 (< $2,000 liq).
  3. Live LP_2A restart `MISSING_BID` debounce requires 2 consecutive ambiguous misses on real live harvesters
     before evacuating preserved slots (still immediate on explicit CANCELED or empty oid).
  4. `verify_cross_market_2leg_unwind_bid_depth(..., fee_bearing=True)` enforces <= 3c unwind slip & >= 1.25x
     bid depth, while 5m fee-bearing DOMINANCE boxes force sequential thinner-leg-first, <= 0.985 walk cap,
     <= 5% NAV clip cap, and stepped residual FAK slippage (0.01 + 0.02*retries).
  5. Single-leg locks (`S2_RTDS`, `S2_EXACT`, `B2_BARRIER`, `SP2_NBA`) are exempt from 2-leg D1
     `ASSET_LEGGING_COOLDOWN`, protected from `EQUITY_STEP_UP_UPSIZE` preemption, and `B2`/`SP2` get >= 6
     outbid repegs; disabled `W_PRUNE1` no longer spams `CLINCH_WATCHLIST_REG` IPC events.
"""

from __future__ import annotations

import copy
import inspect
import json
import threading
import types
import unittest
from pathlib import Path
from typing import Any, Dict

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.detectors_microstructure_and_portfolio import InstrumentOrderBook
from src.polymarket_research.full_throttle_pipeline import PeerModuleBridge
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    evaluate_v8_lp_2a_entry_books_and_cover_floor,
    is_cross_sleeve_legging_cd_exempt,
    step_v8_lp_2a_cover_floor_orchestrator,
    sync_pending_intents_on_collateral_refresh,
    verify_cross_market_2leg_unwind_bid_depth,
)
from src.polymarket_research.v8_profit_maximization_engines import passes_lp2a_fortress_calm_hard_gate

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"


def _mk_book(bids, asks, now_ts: float) -> Dict[str, Any]:
    return {
        "best_bid": float(bids[0][0]) if bids else 0.0,
        "best_ask": float(asks[0][0]) if asks else 1.0,
        "tick_size": 0.01,
        "_ws_ts": now_ts,
        "ts": now_ts,
        "bids": [{"price": str(p), "size": str(s)} for p, s in bids],
        "asks": [{"price": str(p), "size": str(s)} for p, s in asks],
    }


class TestPCL037ProfitMaximizationAndLeakFixes(unittest.TestCase):
    def test_01_config_pcl037_calm_fortress_bounds_and_parity(self) -> None:
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertEqual(set(rb.keys()), set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"].keys()))
        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        m_rb = merged["riskless_boxes"]
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_daily_pool_usd"]), 12.0, places=2)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_est_daily_yield_usd"]), 0.25, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_bid_wall_3c_shares"]), 350.0, places=2)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_liquidity_hard_usd"]), 2000.0, places=2)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_entry_midpoint"]), 0.15, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_entry_midpoint"]), 0.85, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_exit_min_midpoint"]), 0.12, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_exit_max_midpoint"]), 0.88, places=3)
        # Hard safety invariants untouched
        self.assertEqual(int(m_rb["v8_lp_2a_defensive_behind_l1_ticks"]), 1)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_below_bid_3c_shares"]), 150.0, places=2)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_scratch_loss_usd"]), 1.00, places=2)
        self.assertTrue(bool(m_rb["v8_lp_2a_enable_domain_a_jump_filter"]))
        self.assertTrue(bool(m_rb["v8_lp_2a_block_weather_markets"]))

    def test_02_short_tte_active_cliff_blocked_on_entry_while_calm_passes(self) -> None:
        # Expiring 24h active event (replay of Macy's balloon mkt=7359699: tte=24h, vol=$9,500) -> blocked on entry
        ok_cliff, rsn_cliff = passes_lp2a_fortress_calm_hard_gate(
            5500.0, 9500.0, market_liquidity_usd=6297.0, market_age_hours=240.0,
            tte_hours=24.0, strict_calm_mode=True, min_liquidity_hard_usd=2000.0, for_entry=True,
        )
        self.assertFalse(ok_cliff)
        self.assertIn("SHORT_TTE_ACTIVE_CLIFF", rsn_cliff)

        # Calm multi-week Fortress (Howard Lutnick mkt=7179306) -> PASS
        ok_lut, _ = passes_lp2a_fortress_calm_hard_gate(
            22700.0, 206.0, market_liquidity_usd=37500.0, market_age_hours=700.0,
            tte_hours=2900.0, strict_calm_mode=True, min_liquidity_hard_usd=2000.0, for_entry=True,
        )
        self.assertTrue(ok_lut)

        # Historical Ornn H200 ($1,632 liq) STILL strictly blocked at $2,000 floor!
        ok_ornn, rsn_ornn = passes_lp2a_fortress_calm_hard_gate(
            600.0, 1070.0, market_liquidity_usd=1631.7, market_age_hours=1320.0,
            tte_hours=140.0, strict_calm_mode=True, min_liquidity_hard_usd=2000.0, for_entry=True,
        )
        self.assertFalse(ok_ornn)
        self.assertIn("THIN_LIQ", rsn_ornn)

    def test_03_lp2a_exporter_respects_config_min_yield_and_deep_calm_20sh_ahead(self) -> None:
        now_ts = 1795806800.0
        end_iso = "2027-03-31T23:59:00Z"
        start_iso = "2026-10-01T00:00:00Z"
        # Deep ultra-calm Fortress (replay of Cybercab mkt=1390948: 25sh at L1, 900sh wall, $45/d pool, $300/d vol)
        y_raw = _mk_book(
            [(0.69, 25.0), (0.68, 450.0), (0.67, 450.0), (0.66, 200.0)],
            [(0.70, 300.0), (0.71, 400.0)],
            now_ts,
        )
        n_raw = _mk_book(
            [(0.30, 300.0), (0.29, 450.0), (0.28, 450.0), (0.27, 200.0)],
            [(0.31, 25.0), (0.32, 450.0)],
            now_ts,
        )
        ev = {
            "id": "ev_cyber",
            "title": "Will Cybercab sell for 30k in 2026?",
            "slug": "cybercab-30k-2026",
            "active": True,
            "closed": False,
            "endDate": end_iso,
            "markets": [{
                "id": "1390948",
                "conditionId": "0x" + "ab" * 32,
                "question": "Will Cybercab sell for 30k in 2026?",
                "slug": "cybercab-30k-2026",
                "clobTokenIds": json.dumps(["TY_CYB", "TN_CYB"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "rewardsDailyRate": 45.0,
                "rewardsMinSize": 20.0,
                "rewardsMaxSpread": 4.5,
                "volume24hr": 300.0,
                "liquidityNum": 5000.0,
                "startDate": start_iso,
                "endDate": end_iso,
                "orderMinSize": 5.0,
                "orderPriceMinTickSize": 0.01,
                "feesEnabled": False,
            }],
        }
        books = {
            "TY_CYB": InstrumentOrderBook.from_raw("TY_CYB", y_raw, market_id="1390948", condition_id="0x" + "ab" * 32, outcome_label="Yes", book_timestamp_sec=now_ts),
            "TN_CYB": InstrumentOrderBook.from_raw("TN_CYB", n_raw, market_id="1390948", condition_id="0x" + "ab" * 32, outcome_label="No", book_timestamp_sec=now_ts),
        }
        bridge = PeerModuleBridge()
        res = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
            [ev], books, out_path=None, reconciled_nav_usd=206.0,
            allow_managed_faml=True, managed_min_floor_per_share=-0.0125,
            strict_calm_mode=True, min_entry_midpoint=0.15, max_entry_midpoint=0.85,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
            block_weather_markets=True, block_domain_a_jump_markets=True,
            defensive_behind_l1_ticks=1, min_bid_wall_3c_shares=350.0,
            max_tte_days=180.0,
            lp2a_cfg={
                "v8_lp_2a_min_daily_pool_usd": 12.0,
                "v8_lp_2a_min_est_daily_yield_usd": 0.25,
                "v8_lp_2a_min_liquidity_hard_usd": 2000.0,
                "v8_lp_2a_min_below_bid_3c_shares": 150.0,
                "v8_lp_2a_enable_domain_a_jump_filter": True,
            },
            now_ts=now_ts,
        )
        self.assertEqual(res["candidate_count"], 1, f"Deep calm Fortress should pass: {res.get('skipped_by_reason')}")

        # Entry gate parity: accepts the exact same 25sh-ahead deep-calm Fortress book!
        harv = types.SimpleNamespace(dry_run=True, _pos_market_ws=None, executor=None)
        cand = dict(res["payload"]["candidates"][0])
        ok_e, meta_e = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv, cand, now_ts=now_ts, q_shares=20, min_rew_sz=20.0,
            allow_managed_loss=True, managed_min_floor_ps=-0.0125,
            strict_calm_mode=True, min_entry_midpoint=0.15, max_entry_midpoint=0.85,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
            block_weather_markets=True, block_domain_a_jump_markets=True,
            defensive_behind_l1_ticks=1, min_bid_wall_3c_shares=350.0,
            min_liquidity_hard_usd=2000.0, min_below_bid_3c_shares=150.0,
            min_daily_pool_usd=12.0,
        )
        self.assertTrue(ok_e, f"Entry gate must match exporter parity: {meta_e}")

        # Active high-vol market ($5,000/d, $100/d pool) with only 25sh ahead MUST still be rejected (< 40sh ahead)!
        cand_hi_vol = dict(cand, volume_24hr=5000.0, daily_pool_usd=100.0)
        ok_hi, meta_hi = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv, cand_hi_vol, now_ts=now_ts, q_shares=20, min_rew_sz=20.0,
            allow_managed_loss=True, managed_min_floor_ps=-0.0125,
            strict_calm_mode=True, min_entry_midpoint=0.15, max_entry_midpoint=0.85,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
            block_weather_markets=True, block_domain_a_jump_markets=True,
            defensive_behind_l1_ticks=1, min_bid_wall_3c_shares=350.0,
            min_liquidity_hard_usd=2000.0, min_below_bid_3c_shares=150.0,
            min_daily_pool_usd=12.0,
        )
        self.assertFalse(ok_hi)
        self.assertEqual(meta_hi.get("reason"), "LP_2A_THIN_AHEAD_QUEUE")

    def test_04_missing_bid_restart_debounce_requires_two_ambiguous_misses_on_live(self) -> None:
        now_ts = 1795806800.0
        y_bk = _mk_book([(0.49, 400.0), (0.48, 400.0), (0.47, 400.0), (0.46, 400.0)], [(0.51, 400.0)], now_ts)
        n_bk = _mk_book([(0.49, 400.0), (0.48, 400.0), (0.47, 400.0), (0.46, 400.0)], [(0.51, 400.0)], now_ts)

        class _FakeLiveClient:
            pass

        class _FakeExec:
            def __init__(self):
                self.client = _FakeLiveClient()
                self.dry_run = False
                self.auth_mode = "LIVE"
                self.is_authenticated = True
                self.canceled = []

            def get_open_orders(self):
                return []  # Simulates 1-poll restart snapshot miss

            def get_order_fill_summary(self, oid, tok):
                return {"status": "UNKNOWN", "matched": 0.0, "cash": 0.0, "fee": 0.0}

            def cancel_order(self, oid):
                self.canceled.append(oid)
                return {"is_canceled": True, "matched": 0.0}

            def get_collateral_balance(self):
                return 200.0

            def post_maker_entry_order(self, *a, **kw):
                return {"success": False, "error": "SIM_REPEG_DECLINED"}

        ex = _FakeExec()
        harv = types.SimpleNamespace(
            dry_run=False,
            executor=ex,
            _last_known_collateral=200.0,
            active_positions={},
            closed_positions=[],
            pending_entry_intents={
                "LP2A_DB_999_YES": {
                    "live_maker_anchor_inflight": True, "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET", "quote_mode": "DUAL_BUY",
                    "lp2a_slot_id": "LP2A_DB_999", "outcome": "YES", "market_id": "999",
                    "condition_id": "0x" + "11" * 32, "token_id": "TY9", "yes_token_id": "TY9", "no_token_id": "TN9",
                    "order_id": "OID_Y9", "entry_order_id": "OID_Y9", "posted_shares": 20.0,
                    "bid_px": 0.48, "anchor_bid_px": 0.48, "notional_usd": 9.6,
                    "daily_pool_usd": 50.0, "rewards_max_spread_cents": 4.5, "managed_faml_quoter": True,
                    "candle_expiry_ts": now_ts + 86400 * 30, "entry_ts": now_ts - 600.0,
                    "_latest_yes_book": y_bk, "_latest_no_book": n_bk, "_ws_book_age_sec": 0.5,
                },
                "LP2A_DB_999_NO": {
                    "live_maker_anchor_inflight": True, "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET", "quote_mode": "DUAL_BUY",
                    "lp2a_slot_id": "LP2A_DB_999", "outcome": "NO", "market_id": "999",
                    "condition_id": "0x" + "11" * 32, "token_id": "TN9", "yes_token_id": "TY9", "no_token_id": "TN9",
                    "order_id": "OID_N9", "entry_order_id": "OID_N9", "posted_shares": 20.0,
                    "bid_px": 0.48, "anchor_bid_px": 0.48, "notional_usd": 9.6,
                    "daily_pool_usd": 50.0, "rewards_max_spread_cents": 4.5, "managed_faml_quoter": True,
                    "candle_expiry_ts": now_ts + 86400 * 30, "entry_ts": now_ts - 600.0,
                    "_latest_yes_book": y_bk, "_latest_no_book": n_bk, "_ws_book_age_sec": 0.5,
                },
            },
        )
        rb_cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_min_bid_wall_3c_shares": 350.0,
            "v8_lp_2a_min_below_bid_3c_shares": 150.0,
            "v8_lp_2a_min_liquidity_hard_usd": 2000.0,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_quad_recenter": False,
        }
        harv._v8_lp_2a_test_rb_cfg = rb_cfg
        harv._v8_lp_2a_candidates_path = Path("/nonexistent/lp2a_cands.json")
        harv.lp_2a_candidates_path = Path("/nonexistent/lp2a_cands.json")
        from unittest.mock import PropertyMock, patch
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        with patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=PropertyMock, return_value={"riskless_boxes": rb_cfg}):
            # Poll 1: ambiguous miss -> MUST NOT immediately wipe out resting LP_2A slot!
            r1 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(len(r1["closed"]), 0)
            self.assertIn("LP2A_DB_999_YES", harv.pending_entry_intents)
            self.assertEqual(harv.pending_entry_intents["LP2A_DB_999_YES"].get("_missing_bid_strikes"), 1)

            # Poll 2 (after 30s audit cadence): 2nd consecutive miss -> NOW evacuates cleanly with MISSING_BID!
            r2 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 35.0)
            self.assertTrue(any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_MISSING_BID" for c in r2["closed"]))

    def test_05_d1_fee_bearing_unwind_depth_and_5m_protections(self) -> None:
        # Thin bid book: only 40sh at 0.48 (within 2c), rest down at 0.37 (replay of mkt=7371581 air pocket!)
        bk_a = {"bids": [{"price": "0.48", "size": "40"}, {"price": "0.37", "size": "200"}]}
        bk_b = {"bids": [{"price": "0.47", "size": "100"}]}
        # Zero-fee 40sh passes at 1.0x depth; fee-bearing 40sh requires 1.25x (50sh) within 3c -> REJECTED!
        self.assertIsNone(verify_cross_market_2leg_unwind_bid_depth(bk_a, bk_b, 40.0, 0.50, 0.48, fresh_box_net=0.98, fee_bearing=False))
        self.assertEqual(
            verify_cross_market_2leg_unwind_bid_depth(bk_a, bk_b, 40.0, 0.50, 0.48, fresh_box_net=0.98, fee_bearing=True),
            "FRESH_BOOK_WALK_REJECT:INSUFFICIENT_UNWIND_BID_DEPTH",
        )
        # Verify 5m fee-bearing sequential + 0.985 walk cap + stepped residual FAK unwind wired in Harvester
        src_step3 = inspect.getsource(PolymarketLiveHarvester._d1_step3_walk_and_call)
        self.assertIn("_is_5m_fee_dom_seq", src_step3)
        self.assertIn("fee_bearing=bool(fr_a > 0.0 or fr_b > 0.0)", src_step3)
        self.assertIn("live_walk_cap = min(live_walk_cap, 0.985)", src_step3)
        src_sup = inspect.getsource(PolymarketLiveHarvester)
        self.assertIn('(0.01 + (0.02 * min(_prior_retries, 3)))', src_sup)

    def test_06_single_leg_legging_exempt_b2_preemption_shield_and_wprune1_ipc_gate(self) -> None:
        # Single-leg locks cannot leg out -> exempt from 2-leg D1 ASSET_LEGGING_COOLDOWN!
        for slv in ("S2_RTDS_EXACT_TWAP_INTEGRATOR", "S2_EXACT_TWAP_LOCK", "B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK"):
            self.assertTrue(is_cross_sleeve_legging_cd_exempt("SINGLE_LEG_LOCK", slv))
            self.assertTrue(is_cross_sleeve_legging_cd_exempt("SINGLE_LEG_MAKER_LOCK", slv))
        # 2-leg D1 dominance boxes STILL respect ASSET_LEGGING_COOLDOWN!
        self.assertFalse(is_cross_sleeve_legging_cd_exempt("DOMINANCE", "D1_SAME_ORACLE_DOMINANCE_BOX"))

        # EQUITY_STEP_UP_UPSIZE must NEVER preempt B2_BARRIER_NO_LOCK or SP2_NBA_ENDGAME_LOCK!
        ev_b2 = threading.Event()
        ev_b1 = threading.Event()
        harv = types.SimpleNamespace(
            dry_run=False,
            executor=None,
            _maker_anchor_preempt_events={"B2_K": ev_b2, "B1_K": ev_b1},
            pending_entry_intents={
                "I_B2": {"live_maker_anchor_inflight": True, "sleeve_source": "B2_BARRIER_NO_LOCK", "notional_usd": 6.0, "inflight_key": "B2_K"},
                "I_B1": {"live_maker_anchor_inflight": True, "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "notional_usd": 6.0, "inflight_key": "B1_K"},
            },
        )
        sync_pending_intents_on_collateral_refresh(harv, 100.0, 200.0)
        self.assertFalse(ev_b2.is_set(), "B2_BARRIER_NO_LOCK must NEVER be preempted by EQUITY_STEP_UP_UPSIZE")
        self.assertTrue(ev_b1.is_set(), "Slow undersized BOND1 should still upsize on equity step-up")

        # B2/SP2 get >= 6 outbid repegs; disabled W_PRUNE1 gated before emit_wprune_clinch_watch_if_allowed
        src_mkr = inspect.getsource(PolymarketLiveHarvester.maybe_execute_graduated_single_leg_maker_lock)
        self.assertIn('if sleeve_src in {"B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK"}:', src_mkr)
        self.assertIn("_base_max_outbid_rp = max(6, _base_max_outbid_rp)", src_mkr)
        src_a124 = inspect.getsource(Alpha124ShadowDaemon)
        self.assertIn("if _wp_watch_ok and (now_s - float(_wp_reg_map.get(b_i.market_id, 0.0) or 0.0)) >= 300.0:", src_a124)
        self.assertIn("if not _emitted_rw_w and _wp_mkr_live_ok and _wp_dual_wu", src_a124)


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
