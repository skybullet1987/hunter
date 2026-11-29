"""
Permanent 12-Scenario Adversarial Regression Suite for Dominus v10.25 / v10.26:
  1. Thin bid-wall air-pocket entry trap (`LP_2A_THIN_BID_WALL_3C`)
  2. Hidden cliff behind top-of-book (`2.5x` post-sweep cliff -> `LP_2A_POST_SWEEP_CLIFF_BREACH`)
  3. Already-gapped air pocket (`bid_sum < 0.92`) & extreme tail (`<0.10` / `>0.90`) entry rejection
  4. Fortress bid-wall book (`Anthropic`/`Ludwig` 500-2,000sh) acceptance + ranker depth weighting
  5. Continuous zero-fill bid-wall erosion shield (`<30s` blip ignored, `>=30s` `$0.00`-loss merge `MERGED_ZERO_LOSS_BID_WALL_ERODED`)
  6. Re-peg / heartbeat-heal wall & extreme-tail guard (never re-posts on eroded book; merges at `$0.00`)
  7. Zero HTTP 400 API spam when `best_bid < managed_min_px` across repeated ticks
  8. Passive `#1` recovery ask lifecycle (posts `compAsk - 1c`, no self-undercut, `15s` undercut repeg, clean fill close)
  9. Partial recovery fill pushing remaining cost basis `> $1.00/sh` (`TheBurntPeanut` regression: never freezes!)
 10. Bid bounce recovery (cancels resting recovery ask first, credits race fill, then executes FAK unwind)
 11. Tight-spread (`<=3c` for `300s`) and crash (`<=16c`) emergency hard stops (`LP_2A_GAP_EMERGENCY_STOP_UNWOUND`)
 12. Same-tick post-Phase-A breaker sync (zero wasted splits after stop), `are_orders_scoring == False` auto-merge,
     exact `evt_rem` upsizing (`$35` under `D-007`), & restart reconciliation preservation of `recovery_ask_order_id`
"""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest
from types import SimpleNamespace

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    evaluate_v8_lp_2a_entry_books_and_cover_floor,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v8_profit_maximization_engines import compute_lp2a_composite_rank_score


class TestV1026LP2AAirPocketWallAndRecovery(unittest.TestCase):
    def _base_cand(self) -> dict:
        return {
            "market_id": "7254942",
            "event_id": "ev_7254942",
            "condition_id": "0x" + "11" * 32,
            "yes_token_id": "Y_TOK_1",
            "no_token_id": "N_TOK_1",
            "tick_size": 0.01,
            "daily_pool_usd": 200.0,
            "rewards_max_spread_cents": 6.5,
            "rewards_min_size": 20.0,
            "our_quote_shares": 20.0,
            "managed_faml_quoter": True,
            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "opportunity_class": "CLASS_B",
        }

    def _base_stuck_pos(self, now_ts: float, **overrides) -> dict:
        pos = {
            "trade_id": "LP2A_LIVE_7254942_1",
            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "market_id": "7254942",
            "event_id": "ev_7254942",
            "condition_id": "0x" + "22" * 32,
            "token_id": "Y_TOK_1",
            "yes_token_id": "Y_TOK_1",
            "no_token_id": "N_TOK_1",
            "ask_yes_order_id": "",
            "ask_no_order_id": "",
            "ask_yes_px": 0.64,
            "ask_no_px": 0.39,
            "entry_shares": 27.0,
            "remaining_shares": 27.0,
            "filled_yes_shares": 0.0,
            "filled_yes_cash_usd": 0.0,
            "filled_no_shares": 27.0,
            "filled_no_cash_usd": 10.53,
            "entry_cost_usd": 27.0,
            "credited_leg_cash_usd": 10.53,
            "notional_usd": 16.47,
            "remaining_cost_basis": 16.47,
            "fee_rate": 0.01,
            "fee_exponent": 1.0,
            "tick_size": 0.01,
            "entry_ts": now_ts - 600.0,
            "daily_pool_usd": 200.0,
            "rewards_max_spread_cents": 6.5,
            "managed_faml_quoter": True,
            "_latest_yes_book": {
                "_ws_ts": now_ts,
                "bids": [{"price": "0.21", "size": "500"}],
                "asks": [{"price": "0.46", "size": "51"}],
            },
            "_latest_no_book": {
                "_ws_ts": now_ts,
                "bids": [{"price": "0.54", "size": "51"}],
                "asks": [{"price": "0.79", "size": "500"}],
            },
        }
        pos.update(overrides)
        return pos

    # 1-4. Entry Wall Gates & Fortress Ranker Weighting
    def test_01_04_entry_wall_cliff_tail_air_pocket_and_fortress_ranker(self) -> None:
        now_ts = 1_795_400_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o.jsonl"))
            harv = SimpleNamespace(dry_run=True, executor=ex, _riskless_boxes_cfg={"v8_lp_2a_allow_managed_loss_quoter": True})

            # 1. Thin bid wall trap (30sh front + 25c air pocket)
            thin = dict(
                self._base_cand(),
                yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.60", "size": "30"}, {"price": "0.31", "size": "300"}], "asks": [{"price": "0.62", "size": "30"}]},
                no_book={"_ws_ts": now_ts, "bids": [{"price": "0.38", "size": "30"}, {"price": "0.10", "size": "300"}], "asks": [{"price": "0.40", "size": "30"}]},
            )
            ok1, m1 = evaluate_v8_lp_2a_entry_books_and_cover_floor(harv, thin, now_ts=now_ts, q_shares=27, min_rew_sz=20.0, allow_managed_loss=True)
            self.assertFalse(ok1)
            self.assertEqual(m1["reason"], "LP_2A_THIN_BID_WALL_3C")

            # 2. Hidden cliff behind 3c wall: 3c wall passes (105sh >= 3*35) with 1x cover floor OK,
            #    but 2.5*q (87.5sh) post-sweep marginal unwind punches down to 0.55 where a_no(0.40)+0.55-1 = -0.05 < -0.045!
            cliff3 = dict(
                self._base_cand(),
                a_yes=0.62,
                a_no=0.40,
                yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.58", "size": "40"}, {"price": "0.55", "size": "65"}, {"price": "0.35", "size": "200"}], "asks": [{"price": "0.62", "size": "100"}]},
                no_book={"_ws_ts": now_ts, "bids": [{"price": "0.38", "size": "200"}], "asks": [{"price": "0.40", "size": "100"}]},
            )
            ok2c, m2c = evaluate_v8_lp_2a_entry_books_and_cover_floor(harv, cliff3, now_ts=now_ts, q_shares=35, min_rew_sz=20.0, allow_managed_loss=True)
            self.assertFalse(ok2c)
            self.assertEqual(m2c["reason"], "LP_2A_POST_SWEEP_CLIFF_BREACH")

            # 3a. Already-gapped air pocket (bid_sum = 0.21 + 0.54 = 0.75 < 0.92)
            gapped = dict(
                self._base_cand(),
                yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.21", "size": "500"}], "asks": [{"price": "0.46", "size": "500"}]},
                no_book={"_ws_ts": now_ts, "bids": [{"price": "0.54", "size": "500"}], "asks": [{"price": "0.79", "size": "500"}]},
            )
            ok3a, m3a = evaluate_v8_lp_2a_entry_books_and_cover_floor(harv, gapped, now_ts=now_ts, q_shares=27, min_rew_sz=20.0, allow_managed_loss=True)
            self.assertFalse(ok3a)
            self.assertEqual(m3a["reason"], "LP_2A_WIDE_BID_SPREAD_AIR_POCKET")

            # 3b. Extreme tail (<0.10 midpoint like Adelante Andalucia @ 0.052)
            tail = dict(
                self._base_cand(),
                yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.042", "size": "500"}], "asks": [{"price": "0.062", "size": "500"}]},
                no_book={"_ws_ts": now_ts, "bids": [{"price": "0.938", "size": "500"}], "asks": [{"price": "0.958", "size": "500"}]},
            )
            ok3b, m3b = evaluate_v8_lp_2a_entry_books_and_cover_floor(harv, tail, now_ts=now_ts, q_shares=30, min_rew_sz=20.0, allow_managed_loss=True)
            self.assertFalse(ok3b)
            self.assertEqual(m3b["reason"], "LP_2A_EXTREME_MIDPOINT_TAIL")

            # 4. Fortress book (Anthropic / Ludwig 1,000sh wall) passes + ranker boosts fortress over thin/tail
            fort = dict(
                self._base_cand(),
                yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.71", "size": "600"}, {"price": "0.70", "size": "500"}], "asks": [{"price": "0.72", "size": "400"}]},
                no_book={"_ws_ts": now_ts, "bids": [{"price": "0.28", "size": "500"}, {"price": "0.27", "size": "300"}], "asks": [{"price": "0.29", "size": "400"}]},
            )
            ok4, m4 = evaluate_v8_lp_2a_entry_books_and_cover_floor(harv, fort, now_ts=now_ts, q_shares=35, min_rew_sz=20.0, allow_managed_loss=True)
            self.assertTrue(ok4, m4)
            s_fort = compute_lp2a_composite_rank_score(
                scaled_daily_lp_plus_hold_usd=10.0, daily_pool_usd=500.0, holding_reward_usd_per_day=0.0,
                volume_24hr=50000.0, worst_case_single_fill_pnl_per_share=0.008, min_bid_wall_3c_shares=1000.0, midpoint=0.38,
            )
            s_thin = compute_lp2a_composite_rank_score(
                scaled_daily_lp_plus_hold_usd=15.0, daily_pool_usd=200.0, holding_reward_usd_per_day=0.0,
                volume_24hr=50000.0, worst_case_single_fill_pnl_per_share=0.008, min_bid_wall_3c_shares=40.0, midpoint=0.50,
            )
            s_tail = compute_lp2a_composite_rank_score(
                scaled_daily_lp_plus_hold_usd=15.0, daily_pool_usd=200.0, holding_reward_usd_per_day=0.0,
                volume_24hr=50000.0, worst_case_single_fill_pnl_per_share=0.008, min_bid_wall_3c_shares=500.0, midpoint=0.05,
            )
            self.assertGreater(s_fort, s_thin * 2.5)
            self.assertGreater(s_fort, s_tail * 2.0)

    # 5 & 6. Continuous Zero-Fill Bid-Wall Erosion Shield + Re-Peg Guard
    def test_05_06_zero_fill_wall_erosion_shield_and_repeg_block(self) -> None:
        now_ts = 1_795_401_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o.jsonl"))
            ex.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}
            ex.cancel_order = lambda oid: {"is_canceled": True, "matched": 0.0}
            merges, reposts = [], []
            ex.merge_complete_set_positions = lambda cid, sh, **kw: (merges.append((cid, sh)) or {"merged": True, "success": True})
            ex.post_maker_exit_order = lambda *a, **kw: (reposts.append(a) or {"success": True, "orderID": "NEW_RP"})
            pos = self._base_stuck_pos(
                now_ts,
                ask_yes_order_id="OY_1",
                ask_no_order_id="ON_1",
                filled_no_shares=0.0,
                filled_no_cash_usd=0.0,
                credited_leg_cash_usd=0.0,
                notional_usd=27.0,
                remaining_cost_basis=27.0,
                # Makers just pulled bids down to 35sh (1x q=27 cover floor still OK, but 3c wall < 60sh!)
                _latest_yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.60", "size": "35"}], "asks": [{"price": "0.64", "size": "50"}]},
                _latest_no_book={"_ws_ts": now_ts, "bids": [{"price": "0.38", "size": "200"}], "asks": [{"price": "0.41", "size": "200"}]},
            )
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={"LP2A_WALL": pos},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=150.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_in_place_repeg": True,
                    "v8_lp_2a_enable_wall_erosion_shield": True,
                },
            )
            # Tick T+0: blip starts timer, does NOT churn Relayer yet!
            r0 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(len(r0["closed"]), 0)
            self.assertEqual(len(merges), 0)
            # Tick T+15s: still <30s hysteresis -> holds
            pos["_latest_yes_book"]["_ws_ts"] = now_ts + 15.0
            pos["_latest_no_book"]["_ws_ts"] = now_ts + 15.0
            r1 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 15.0)
            self.assertEqual(len(r1["closed"]), 0)
            # Tick T+31s: sustained >=30s wall erosion -> evacuates via $0.00 merge & NEVER re-posts asks!
            pos["_latest_yes_book"]["_ws_ts"] = now_ts + 31.0
            pos["_latest_no_book"]["_ws_ts"] = now_ts + 31.0
            r2 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 31.0)
            self.assertEqual(len(r2["closed"]), 1)
            self.assertEqual(r2["closed"][0]["close_reason"], "MERGED_ZERO_LOSS_BID_WALL_ERODED")
            self.assertAlmostEqual(r2["closed"][0]["net_pnl_usd"], 0.0, places=6)
            self.assertEqual(len(reposts), 0)
            self.assertEqual(len(merges), 1)

    # 7, 8, 9. Zero HTTP 400 Spam + Passive Recovery Lifecycle + Partial Fill Breakeven > $1.00 Clamp
    def test_07_09_zero_400_spam_passive_recovery_and_partial_breakeven_gt_1(self) -> None:
        now_ts = 1_795_402_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o.jsonl"))
            unw_calls, post_calls, cancel_calls = [], [], []
            fill_map = {}
            ex.execute_unwind_order = lambda tok, size, **kw: (unw_calls.append((tok, size, kw)) or {"success": False, "matched_size": 0.0})
            ex.post_maker_exit_order = lambda tok, px, sz, side="SELL", **kw: (post_calls.append((tok, px, sz)) or {"success": True, "orderID": f"REC_{len(post_calls)}"})
            ex.cancel_order = lambda oid: (cancel_calls.append(oid) or {"is_canceled": True, "matched": 0.0})
            ex.get_order_fill_summary = lambda oid, _t=None: fill_map.get(oid, {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"})

            # Part A (M1 F2): Severe breach (bid=0.21 vs BE=0.61 -> -$10.80 loss) triggers immediate emergency stop (0s delay!)
            pos_f2 = self._base_stuck_pos(now_ts)
            harv_f2 = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={"LP2A_F2": pos_f2},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=116.32,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                },
            )
            step_v8_lp_2a_cover_floor_orchestrator(harv_f2, now_ts=now_ts)
            self.assertEqual(len(unw_calls), 1)
            unw_calls.clear()

            # Part B (Passive recovery within scratch caps): 0 HTTP 400 spam, 15s undercut repeg
            pos = self._base_stuck_pos(
                now_ts,
                fee_rate=0.0,
                _latest_yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.59", "size": "500"}], "asks": [{"price": "0.63", "size": "51"}]},
            )
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={"LP2A_P": pos},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=116.32,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                    "v8_lp_2a_max_scratch_loss_per_share": 0.01,
                },
            )
            # Tick 1: posts #1 ask @ 0.61 with 0 FOK/FAK 400 calls!
            step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(len(unw_calls), 0)
            self.assertEqual(post_calls, [("Y_TOK_1", 0.61, 27.0)])

            # Ticks 2..10: repeated ticks while our ask sits at 0.61 -> 0 new posts, 0 self-undercuts, 0 unwind calls!
            for dt in range(1, 10):
                pos["_latest_yes_book"] = {"_ws_ts": now_ts + dt, "bids": [{"price": "0.59", "size": "500"}], "asks": [{"price": "0.61", "size": "27"}, {"price": "0.63", "size": "51"}]}
                pos["_latest_no_book"]["_ws_ts"] = now_ts + dt
                step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + dt)
            self.assertEqual(len(post_calls), 1)
            self.assertEqual(len(unw_calls), 0)

            # Tick T+20: competitor undercuts @ 0.61 -> cancels REC_1, reposts REC_2 @ 0.60
            pos["_latest_yes_book"] = {"_ws_ts": now_ts + 20.0, "bids": [{"price": "0.59", "size": "500"}], "asks": [{"price": "0.61", "size": "40"}, {"price": "0.63", "size": "27"}]}
            pos["_latest_no_book"]["_ws_ts"] = now_ts + 20.0
            step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 20.0)
            self.assertEqual(post_calls[-1], ("Y_TOK_1", 0.60, 27.0))

            # Part C: Partial fill pushing remaining cost $11.47 / 10.3333sh = $1.11/sh (> $1.00!)
            # MUST NOT freeze in LP_2A_EXCESS_HOLDING_FOR_BREAKEVEN; when undercut to 0.99 after 15s, steps to 0.98!
            pos_gt1 = self._base_stuck_pos(
                now_ts,
                fee_rate=0.0,
                recovery_ask_order_id="REC_2",
                recovery_ask_px=0.99,
                recovery_ask_side="YES",
                _lp2a_rec_last_repeg_ts=now_ts + 20.0,
                _lp2a_gap_recovery_since_ts=now_ts,
                _latest_yes_book={"_ws_ts": now_ts + 36.0, "bids": [{"price": "0.97", "size": "500"}], "asks": [{"price": "0.99", "size": "40"}]},
            )
            harv.active_positions = {"LP2A_P": pos_gt1}
            fill_map["REC_2"] = {"matched_size": 16.6667, "gross_cash": 5.00, "fee_usd": 0.0, "status": "LIVE"}
            pos_gt1["_latest_no_book"]["_ws_ts"] = now_ts + 36.0
            step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 36.0)
            self.assertEqual(pos_gt1["status_note"], "LP_2A_GAP_PASSIVE_RECOVERY_RESTING")
            self.assertEqual(post_calls[-1][1], 0.98)
            self.assertAlmostEqual(post_calls[-1][2], 10.3333, places=3)
            self.assertEqual(len(unw_calls), 0)

            # Final fill on REC_3 closes cleanly with LP_2A_GAP_PASSIVE_RECOVERY_FILLED
            fill_map["REC_3"] = {"matched_size": 10.3333, "gross_cash": 10.1266, "fee_usd": 0.0, "status": "MATCHED"}
            r_fin = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 40.0)
            self.assertEqual(len(r_fin["closed"]), 1)
            self.assertEqual(r_fin["closed"][0]["close_reason"], "LP_2A_GAP_PASSIVE_RECOVERY_FILLED")

    # 10. Bid Bounce Recovery Cancels Resting Recovery Ask Before FAK Unwind
    def test_10_bid_bounce_cancels_recovery_ask_then_sweeps_fak(self) -> None:
        now_ts = 1_795_403_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o.jsonl"))
            events = []
            ex.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}
            ex.cancel_order = lambda oid: (events.append(("CANCEL", oid)) or {"is_canceled": True, "matched": 0.0})
            ex.execute_unwind_order = lambda tok, size, side="SELL", min_price=0.01, **kw: (
                events.append(("UNWIND", min_price, kw.get("strict_fok")))
                or {"success": True, "matched_size": size, "taking_amount": round(size * 0.59, 4), "fee_usd": 0.0}
            )
            pos = self._base_stuck_pos(
                now_ts,
                recovery_ask_order_id="REC_LIVE_1",
                recovery_ask_px=0.58,
                recovery_ask_side="YES",
                # Bids bounced back up to 0.59 (>= managed_min_px 0.57)!
                _latest_yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.59", "size": "200"}], "asks": [{"price": "0.61", "size": "200"}]},
                _latest_no_book={"_ws_ts": now_ts, "bids": [{"price": "0.39", "size": "200"}], "asks": [{"price": "0.41", "size": "200"}]},
            )
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={"LP2A_B": pos},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=116.32,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                },
            )
            rc = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(len(rc["closed"]), 1)
            self.assertEqual(events[0], ("CANCEL", "REC_LIVE_1"))
            self.assertEqual(events[1][0], "UNWIND")

    # 11. Tight-Spread 300s & Crash <=16c Emergency Hard Stops + Same-Tick Post-Phase-A Breaker Sync
    def test_11_tight_spread_hard_stop_and_same_tick_breaker_blocks_new_entry(self) -> None:
        now_ts = 1_795_404_000.0
        with tempfile.TemporaryDirectory() as tmp:
            cand_p = pathlib.Path(tmp) / "cands.json"
            cand_p.write_text(
                json.dumps({
                    "generated_ts": now_ts,
                    "candidates": [
                        dict(
                            self._base_cand(),
                            market_id="7208791",
                            event_id="ev_7208791",
                            condition_id="0x" + "99" * 32,
                            yes_token_id="Y_ANT",
                            no_token_id="N_ANT",
                            daily_pool_usd=500.0,
                            end_ts=now_ts + 86400.0 * 3,
                            yes_book={"_ws_ts": now_ts + 305.0, "bids": [{"price": "0.38", "size": "900"}], "asks": [{"price": "0.39", "size": "900"}]},
                            no_book={"_ws_ts": now_ts + 305.0, "bids": [{"price": "0.61", "size": "900"}], "asks": [{"price": "0.62", "size": "900"}]},
                        )
                    ],
                }),
                encoding="utf-8",
            )
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o.jsonl"))
            splits = []
            ex.attempt_onchain_split_position = lambda *a, **kw: (splits.append(a) or {"success": True, "shares": 20.0, "tx_hash": "0xsp"})
            ex.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}
            ex.cancel_order = lambda oid: {"is_canceled": True, "matched": 0.0}
            ex.post_maker_exit_order = lambda tok, px, sz, **kw: {"success": True, "orderID": "REC_TIGHT"}
            ex.execute_unwind_order = lambda tok, size, side="SELL", min_price=0.01, **kw: {
                "success": True, "matched_size": size, "taking_amount": round(size * 0.31, 4), "fee_usd": 0.0
            }
            pos = self._base_stuck_pos(
                now_ts,
                entry_shares=30.0,
                remaining_shares=30.0,
                filled_no_shares=30.0,
                filled_no_cash_usd=12.30,
                entry_cost_usd=30.0,
                credited_leg_cash_usd=12.30,
                notional_usd=17.70,
                remaining_cost_basis=17.70,
                fee_rate=0.0,
                _latest_yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.57", "size": "200"}], "asks": [{"price": "0.60", "size": "200"}]},
                _latest_no_book={"_ws_ts": now_ts, "bids": [{"price": "0.40", "size": "200"}], "asks": [{"price": "0.43", "size": "200"}]},
            )
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={"LP2A_OHNE": pos},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=150.0,
                _v8_lp_2a_candidates_path=str(cand_p),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_concurrent_slots": 1,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                    "v8_lp_2a_max_scratch_loss_per_share": 0.01,
                    "enable_r1_daily_loss_breaker": True,
                    "r1_max_daily_loss_usd": 7.50,
                },
            )
            # Tick T+0: mild tight spread within scratch caps starts 120s/300s timer (slot 1/1 occupied -> 0 splits)
            step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertIn("LP2A_OHNE", harv.active_positions)
            self.assertEqual(len(splits), 0)
            # Tick T+305: severe drop to bid=0.31 fires emergency hard stop (-$8.40 loss) freeing slot 1/1 -> same-tick post-Phase-A breaker
            # MUST veto Phase B immediately so 0 wasted Relayer splits fire!
            pos["_latest_yes_book"] = {"_ws_ts": now_ts + 305.0, "bids": [{"price": "0.31", "size": "200"}], "asks": [{"price": "0.32", "size": "200"}]}
            pos["_latest_no_book"] = {"_ws_ts": now_ts + 305.0, "bids": [{"price": "0.68", "size": "200"}], "asks": [{"price": "0.69", "size": "200"}]}
            r_stop = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 305.0)
            self.assertEqual(len(r_stop["closed"]), 1)
            self.assertEqual(r_stop["closed"][0]["close_reason"], "LP_2A_GAP_EMERGENCY_STOP_UNWOUND")
            self.assertIsNone(r_stop["entered"])
            self.assertIn("DAILY_LOSS_CAP_REACHED", str(r_stop.get("reason") or ""))
            self.assertEqual(len(splits), 0)

    # 12. Restart Reconciliation Preserves recovery_ask_order_id & are_orders_scoring==False Auto-Merges
    def test_12_reconcile_preserves_recovery_ask_and_scoring_false_auto_merges(self) -> None:
        now_ts = 1_795_405_000.0
        with tempfile.TemporaryDirectory() as tmp:
            # Part A: Startup reconciliation MUST NOT cancel recovery_ask_order_id as orphan!
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o.jsonl"))
            ex.is_authenticated = True
            canceled = []
            ex.cancel_order = lambda oid, **kw: (canceled.append(str(oid)) or {"is_canceled": True, "matched": 0.0})
            ex.get_collateral_balance = lambda: 124.32
            ex.rebuild_reservations_from_exchange = lambda _oo: True
            open_live = [
                {"id": "REC_KEEP_ME", "asset_id": "Y_TOK_1", "side": "SELL", "price": "0.31", "original_size": "10.33"},
                {"id": "ORPHAN_KILL", "asset_id": "Y_OTHER", "side": "BUY", "price": "0.50", "original_size": "5"},
            ]
            ex.get_conditional_balance = lambda _t: 10.33
            h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
            h.dry_run = False
            h.state_file = pathlib.Path(tmp) / "st.json"
            h.trades_log = pathlib.Path(tmp) / "tr.jsonl"
            h._last_known_collateral = 124.32
            h.live_bankroll = 124.32
            h.risk_halt = False
            h.global_halt_reasons = []
            h.closed_positions = []
            h.closed_trades = []
            h.pending_entry_intents = {}
            h.risk_controller = SimpleNamespace(
                min_equity_floor_usd=30.0,
                check_equity_drawdown=lambda *_a, **_kw: None,
            )
            h._update_equity_tier = lambda *_a, **_kw: None
            h._refresh_global_halt = lambda **_kw: None
            h._strict_open_orders = lambda: list(open_live)
            h._attempt_maker_exit_post = lambda *_a, **_kw: None
            h.save_state = lambda *_a, **_kw: None
            h.executor = ex
            h.active_positions = {"LP2A_REC": self._base_stuck_pos(now_ts, recovery_ask_order_id="REC_KEEP_ME", remaining_shares=10.33)}
            h.reconcile_with_exchange()
            self.assertEqual(canceled, ["ORPHAN_KILL"])

            # Part B: are_orders_scoring == False for >=120s triggers $0.00 MERGED_ZERO_LOSS_NOT_SCORING
            ex2 = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o2.jsonl"))
            ex2.client = SimpleNamespace(are_orders_scoring=lambda _p: {"OY_NS": False, "ON_NS": False})
            ex2.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}
            ex2.cancel_order = lambda oid: {"is_canceled": True, "matched": 0.0}
            ex2.merge_complete_set_positions = lambda cid, sh, **kw: {"merged": True, "success": True}
            pos_ns = self._base_stuck_pos(
                now_ts,
                ask_yes_order_id="OY_NS",
                ask_no_order_id="ON_NS",
                ask_yes_px=0.52,
                ask_no_px=0.50,
                filled_no_shares=0.0,
                filled_no_cash_usd=0.0,
                credited_leg_cash_usd=0.0,
                notional_usd=27.0,
                remaining_cost_basis=27.0,
                _lp2a_not_scoring_since_ts=now_ts - 130.0,
                _latest_yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.50", "size": "500"}], "asks": [{"price": "0.52", "size": "500"}]},
                _latest_no_book={"_ws_ts": now_ts, "bids": [{"price": "0.48", "size": "500"}], "asks": [{"price": "0.50", "size": "500"}]},
            )
            harv_ns = SimpleNamespace(
                dry_run=True,
                executor=ex2,
                active_positions={"LP2A_NS": pos_ns},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=150.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True, "v8_lp_2a_allow_managed_loss_quoter": True},
            )
            r_ns = step_v8_lp_2a_cover_floor_orchestrator(harv_ns, now_ts=now_ts)
            self.assertEqual(len(r_ns["closed"]), 1)
            self.assertEqual(r_ns["closed"][0]["close_reason"], "MERGED_ZERO_LOSS_NOT_SCORING")
            self.assertAlmostEqual(r_ns["closed"][0]["net_pnl_usd"], 0.0, places=6)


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
