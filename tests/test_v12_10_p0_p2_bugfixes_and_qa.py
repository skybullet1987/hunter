
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401
import json
import pathlib
import tempfile
import time
import unittest
from types import SimpleNamespace

from src.polymarket_research.polymarket_live_executor import (
    PolymarketLiveExecutor,
    infer_market_order_version,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_per_event_concentration_cap,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    step_v8_lp_2a_cover_floor_orchestrator,
    sync_sll_ample_idle_cash_hold,
)


class TestV1210P0P2BugfixesAndQA(unittest.TestCase):
    """Regression coverage for Dominus v12.10 Package P0, Section 5 upgrades, and Package P2 QA fixes."""

    def test_01_bug01_fifo_rank1_and_0990_ceiling_preserved_on_zero_ask_sp2_b2_bond1(self) -> None:
        now_m = time.monotonic()
        # 1a. SP2 / B2 at FIFO Rank #1 with zero asks and harvester's defaulted 20s hold MUST NOT be killed!
        for sleeve, px, p_mod in (
            ("SP2_NBA_ENDGAME_LOCK", 0.985, 0.988),
            ("B2_BARRIER_NO_LOCK", 0.972, 0.978),
        ):
            cand = {
                "sleeve_source": sleeve,
                "p_model": p_mod,
                "_posted_mono": now_m - 25.0,
                "_dead_book_max_hold_sec": 20.0,
                "_defaulted_dead_book_hold": True,
                "_matched_notional_usd": 0.0,
                "_posted_notional_usd": 6.0,
                "_init_l1_q_usd": 6.0,  # ahead_q = 0.0 -> true FIFO Rank #1!
            }
            bk_w = {"bids": [{"price": str(px), "size": "6.1"}], "asks": [], "minimum_tick_size": "0.001"}
            bk_o = {"bids": [{"price": "0.001", "size": "10"}], "asks": []}
            act, _, _, msg = eval_sll_live_book_poll(
                bk_o, bk_w, cand, px, 0.94, 0.996, 0.05, 0.001,
                True, False, 0, 350.0, 45.0, time.time() + 3600.0, None,
            )
            self.assertNotEqual(act, "BURIED", f"{sleeve} FIFO #1 zero-ask order was killed: {msg}")

        # 1b. BOND1 @ $0.990 on 0.01-tick zero-ask book with defaulted 20s hold MUST preserve _top_01_ceiling_poll!
        cand_b1 = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 0.9985,
            "_posted_mono": now_m - 25.0,
            "_dead_book_max_hold_sec": 20.0,
            "_defaulted_dead_book_hold": True,
            "_matched_notional_usd": 0.0,
            "_posted_notional_usd": 10.0,
            "_init_l1_q_usd": 60.0,  # ahead_q = 50.0 <= b1_q_cap
        }
        bk_w_01 = {"bids": [{"price": "0.99", "size": "61"}], "asks": [], "minimum_tick_size": "0.01"}
        bk_o_01 = {"bids": [{"price": "0.001", "size": "10"}], "asks": []}
        act_b1, _, _, msg_b1 = eval_sll_live_book_poll(
            bk_o_01, bk_w_01, cand_b1, 0.99, 0.94, 0.996, 0.05, 0.01,
            True, False, 0, 350.0, 45.0, time.time() + 3600.0, None,
        )
        self.assertNotEqual(act_b1, "BURIED", f"BOND1 $0.990 0.01-tick ceiling order killed: {msg_b1}")

        # 1c. Explicit test override `_dead_book_max_hold_sec` (WITHOUT `_defaulted_dead_book_hold`) MUST still fast-rotate!
        cand_exp = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 0.995,
            "_posted_mono": now_m - 25.0,
            "_dead_book_max_hold_sec": 20.0,
            "_matched_notional_usd": 0.0,
            "_posted_notional_usd": 10.0,
            "_init_l1_q_usd": 60.0,
        }
        act_exp, _, _, msg_exp = eval_sll_live_book_poll(
            bk_o_01, bk_w_01, cand_exp, 0.99, 0.94, 0.996, 0.05, 0.01,
            True, False, 0, 350.0, 45.0, time.time() + 3600.0, None,
        )
        self.assertEqual(act_exp, "BURIED")
        self.assertEqual(msg_exp, "dead_book_zero_asks_fast_rotate")

        # 1d. sync_sll_ample_idle_cash_hold excludes LP_2A DUAL_BUY intents from SLL slot count cap
        lp_intents = {
            f"LP2A_DB_{i}_Y": {"quote_mode": "DUAL_BUY", "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET", "notional_usd": 5.0}
            for i in range(14)
        }
        harv_idle = SimpleNamespace(dry_run=False, _last_known_collateral=220.0, pending_entry_intents=lp_intents)
        cand_idle = {}
        ok_idle = sync_sll_ample_idle_cash_hold(
            harv_idle, cand_idle, 220.0, {"sll_dead_book_max_hold_sec": 20.0, "_defaulted_dead_book_hold": True},
            {"sll_maker_max_concurrent_slots": 14}, False, False,
        )
        self.assertTrue(ok_idle, "14 LP_2A dual-buy intents must not saturate SLL slot check in sync_sll_ample_idle_cash_hold")

    def test_02_bug02_infer_market_order_version_no_speculative_v3_flip(self) -> None:
        for ast in ("SOL", "XRP", "DOGE", "HYPE", "BNB"):
            self.assertIsNone(infer_market_order_version({"asset": ast, "horizon": "5m"}))
            self.assertIsNone(infer_market_order_version({"slug": f"{ast.lower()}-updown-15m-1795740000"}))
            self.assertEqual(infer_market_order_version({"asset": ast, "version": "v2"}), 3)
            self.assertEqual(infer_market_order_version({"asset": ast, "positionIds": ["0xdeadbeef"]}), 3)
            self.assertEqual(infer_market_order_version({"asset": ast, "version": "v1"}), 2)

    def test_03_bug03_zero_subcent_096_guard_and_b2_subcent_below_096(self) -> None:
        # 3a. BOND1 stale CDN minimum_tick_size="0.001" on 0.01-grid >=0.96 book -> MUST snap to 0.01 / 0.990 (NEVER 0.991!)
        bk_win = {"bids": [{"price": "0.99", "size": "50"}], "asks": [], "minimum_tick_size": "0.001"}
        bk_opp = {"bids": [{"price": "0.005", "size": "10"}], "asks": []}
        veto, _, px, sh, tk = eval_sll_fresh_book_and_peg(
            bk_win, bk_opp, {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 0.999, "min_maker_edge": 0.002},
            0.991, 0.94, 0.996, 0.05, 12.0, 0.001, True, True, False, False, 0, 350.0,
        )
        self.assertIsNone(veto)
        self.assertAlmostEqual(tk, 0.01, places=4)
        self.assertAlmostEqual(px, 0.99, places=4)
        self.assertGreaterEqual(sh, 5)

        # 3a-ii. Explicit caller tk_wf=0.001 when minimum_tick_size is absent MUST preserve 0.001 (`F12`/M3.2 parity)
        bk_win_nometa = {"bids": [{"price": "0.99", "size": "50"}], "asks": []}
        veto_m, _, px_m, sh_m, tk_m = eval_sll_fresh_book_and_peg(
            bk_win_nometa, bk_opp, {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 0.999, "min_maker_edge": 0.002},
            0.991, 0.94, 0.996, 0.05, 12.0, 0.001, True, True, False, False, 0, 350.0,
        )
        self.assertIsNone(veto_m)
        self.assertAlmostEqual(tk_m, 0.001, places=4)
        self.assertAlmostEqual(px_m, 0.991, places=4)
        self.assertGreaterEqual(sh_m, 5)

        # 3b. B2 on explicit 0.001-tick book below 0.96 (best_bid=0.953, max_rb=0.960) -> pegs cleanly to 0.954!
        bk_b2 = {
            "bids": [{"price": "0.953", "size": "40"}],
            "asks": [{"price": "0.965", "size": "40"}],
            "minimum_tick_size": "0.001",
        }
        bk_b2_opp = {"bids": [{"price": "0.035", "size": "20"}], "asks": []}
        veto2, _, px2, sh2, tk2 = eval_sll_fresh_book_and_peg(
            bk_b2, bk_b2_opp, {"sleeve_source": "B2_BARRIER_NO_LOCK", "p_model": 0.98, "min_maker_edge": 0.005},
            0.954, 0.90, 0.960, 0.08, 7.5, 0.001, True, True, False, False, 0, 350.0,
        )
        self.assertIsNone(veto2, f"B2 0.001-tick below 0.96 was falsely vetoed: {veto2}")
        self.assertAlmostEqual(px2, 0.954, places=4)
        self.assertGreaterEqual(sh2, 5)

    def test_04_bug05_and_5b_passive_recovery_zero_fee_be_no_upward_repeg_and_25s_stepdown(self) -> None:
        now_ts = 1_795_732_800.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o.jsonl"))
            post_calls = []
            cancel_calls = []
            ex.post_maker_exit_order = lambda tok, px, sz, side="SELL", **kw: (
                post_calls.append((tok, px, sz)) or {"success": True, "orderID": f"REC_{len(post_calls)}"}
            )
            ex.cancel_order = lambda oid: (cancel_calls.append(oid) or {"is_canceled": True, "matched": 0.0})
            ex.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}

            # Exact 1447965 reproduction: 5% fee, entry $0.60 * 22sh = $13.20, post-fill bid=$0.54, compAsk=$0.62
            pos = {
                "trade_id": "LP2A_DB_1447965_TEST",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "market_id": "1447965",
                "condition_id": "0x1447965",
                "yes_token_id": "Y_1447",
                "no_token_id": "N_1447",
                "entry_shares": 22.0,
                "held_yes_shares": 22.0,
                "held_no_shares": 0.0,
                "entry_cost_usd": 13.20,
                "notional_usd": 13.20,
                "ask_yes_px": 0.65,
                "ask_no_px": 0.40,
                "fee_rate": 0.05,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
                "filled_yes_shares": 0.0,
                "filled_no_shares": 0.0,
                "filled_yes_cash_usd": 0.0,
                "filled_no_cash_usd": 0.0,
                "merged_pair_shares": 0.0,
                "merged_pair_cash_usd": 0.0,
                "_latest_yes_book": {"_ws_ts": now_ts, "bids": [{"price": "0.54", "size": "200"}], "asks": [{"price": "0.62", "size": "100"}]},
                "_latest_no_book": {"_ws_ts": now_ts, "bids": [{"price": "0.38", "size": "200"}], "asks": [{"price": "0.46", "size": "100"}]},
            }
            # Part A (M1 F2): Severe $1.32 gap (bid=0.54 vs BE=0.62) under $1.00 scratch cap triggers immediate emergency stop!
            unw_calls = []
            ex.execute_unwind_order = lambda tok, size, **kw: (unw_calls.append((tok, size, kw)) or {"success": False, "matched_size": 0.0})
            pos_f2 = dict(pos)
            harv_f2 = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={"LP2A_F2_TEST": pos_f2},
                closed_positions=[],
                closed_trades=[],
                pending_entry_intents={},
                _last_known_collateral=198.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                },
            )
            step_v8_lp_2a_cover_floor_orchestrator(harv_f2, now_ts=now_ts)
            self.assertEqual(len(unw_calls), 1)
            unw_calls.clear()
            post_calls.clear()

            # Part B: Mild gap within F2 scratch caps (bid=0.60 vs BE=0.62, compAsk=0.62) posts below taker-inflated BE $0.62
            # without upward repeg at t+16s, then triggers F2 hard stop immediately when bid plunges to $0.54 at t+26s!
            pos["_latest_yes_book"] = {"_ws_ts": now_ts, "bids": [{"price": "0.60", "size": "200"}], "asks": [{"price": "0.62", "size": "100"}]}
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={"LP2A_DB_1447965_TEST": pos},
                closed_positions=[],
                closed_trades=[],
                pending_entry_intents={},
                _last_known_collateral=198.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                    "v8_lp_2a_max_scratch_loss_per_share": 0.01,
                },
            )
            # Tick 1 (t=0): posts below taker-inflated $0.62 ($0.61 = max(bid+1c, min(maker_be $0.60, compAsk-1c)))
            step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(post_calls, [("Y_1447", 0.61, 22.0)])
            self.assertEqual(len(unw_calls), 0)

            # Tick 2 (t+16s): compAsk widens to $0.64 -> MUST NOT re-peg UPWARD!
            pos["_latest_yes_book"] = {"_ws_ts": now_ts + 16.0, "bids": [{"price": "0.60", "size": "200"}], "asks": [{"price": "0.61", "size": "22"}, {"price": "0.64", "size": "100"}]}
            pos["_latest_no_book"]["_ws_ts"] = now_ts + 16.0
            step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 16.0)
            self.assertEqual(len(post_calls), 1, "Must NEVER cancel and re-peg recovery ask upward!")

            # Tick 3 (t+26s): bid drops to $0.54 (-$1.32 > $1.00 cap) -> immediate M1 F2 emergency stop cancels & unwinds!
            pos["_latest_yes_book"] = {"_ws_ts": now_ts + 26.0, "bids": [{"price": "0.54", "size": "200"}], "asks": [{"price": "0.61", "size": "22"}, {"price": "0.64", "size": "100"}]}
            pos["_latest_no_book"]["_ws_ts"] = now_ts + 26.0
            step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 26.0)
            self.assertEqual(len(unw_calls), 1)

    def test_05_bug06_and_07a_settle_lag_retry_and_recovery_fill_cooldown(self) -> None:
        now_ts = 1_795_735_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o.jsonl"))
            ex._cond_bal_sync_ts = {"Y_LAG": time.monotonic()}
            calls = {"n": 0}

            def _fake_unwind(tok, size, **kw):
                calls["n"] += 1
                if calls["n"] == 1:
                    return {
                        "success": False,
                        "matched_size": 0.0,
                        "error": "SELL_INVENTORY_RECONCILIATION_REQUIRED: unreserved 0.00 < requested 22.00",
                    }
                # On retry after cache invalidation, succeed!
                return {"success": True, "matched_size": size, "taking_amount": round(size * 0.49, 4), "fee_usd": 0.0}

            ex.execute_unwind_order = _fake_unwind
            pos = {
                "trade_id": "LP2A_DB_LAG_1",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "market_id": "999001",
                "event_id": "EV_LAG",
                "cluster_key": "CL_LAG",
                "condition_id": "0xLAG1",
                "yes_token_id": "Y_LAG",
                "no_token_id": "N_LAG",
                "entry_shares": 22.0,
                "held_yes_shares": 22.0,
                "held_no_shares": 0.0,
                "entry_cost_usd": 11.0,
                "notional_usd": 11.0,
                "ask_yes_px": 0.52,
                "ask_no_px": 0.50,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
                "filled_yes_shares": 0.0,
                "filled_no_shares": 0.0,
                "filled_yes_cash_usd": 0.0,
                "filled_no_cash_usd": 0.0,
                "merged_pair_shares": 0.0,
                "merged_pair_cash_usd": 0.0,
                "_latest_yes_book": {"_ws_ts": now_ts, "bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}]},
                "_latest_no_book": {"_ws_ts": now_ts, "bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}]},
            }
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={"LP2A_DB_LAG_1": pos},
                closed_positions=[],
                closed_trades=[],
                pending_entry_intents={},
                _last_known_collateral=198.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                },
            )
            res = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(calls["n"], 2, "Transient SELL_INVENTORY_RECONCILIATION_REQUIRED must invalidate cache and retry")
            self.assertNotIn("Y_LAG", ex._cond_bal_sync_ts)
            self.assertEqual(len(res["closed"]), 1)

            # 5b. Loss-making LP_2A_GAP_PASSIVE_RECOVERY_FILLED MUST enforce market & cluster cooldowns in live mode!
            ex2 = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o2.jsonl"))
            ex2.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 22.0, "gross_cash": 10.56, "fee_usd": 0.0, "status": "MATCHED"}
            pos_rec = dict(
                pos,
                trade_id="LP2A_DB_REC_LOSS",
                market_id="999002",
                cluster_key="CL_REC_LOSS",
                recovery_ask_order_id="REC_WIN_1",
                recovery_ask_side="YES",
                recovery_ask_px=0.48,
                _lp2a_used_passive_recovery=True,
                filled_yes_shares=0.0,
                filled_yes_cash_usd=0.0,
            )
            harv2 = SimpleNamespace(
                dry_run=False,
                executor=ex2,
                active_positions={"LP2A_DB_REC_LOSS": pos_rec},
                closed_positions=[],
                closed_trades=[],
                pending_entry_intents={},
                _last_known_collateral=198.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                },
            )
            r2 = step_v8_lp_2a_cover_floor_orchestrator(harv2, now_ts=now_ts)
            self.assertEqual(r2["closed"][0]["close_reason"], "LP_2A_GAP_PASSIVE_RECOVERY_FILLED")
            self.assertGreater(harv2._v8_lp_2a_reentry_cd.get("999002", 0.0), now_ts + 3500.0)
            self.assertGreater(harv2._v8_lp_2a_cluster_reentry_cd.get("CL_REC_LOSS", 0.0), now_ts + 1700.0)

    def test_06_section5a_sp2_multi_market_game_capture_respects_15pct_nav_cap(self) -> None:
        now_ts = time.time()
        # 4 resting SP2 intents ($5.50 each = $22.00) on same NBA game; NAV=$260 -> 15% cap = $39.00!
        pend = {
            f"SP2_INT_{i}": {
                "market_id": f"MKT_NBA_{i}",
                "event_id": "EVT_NBA_GAME_1",
                "notional_usd": 5.50,
                "live_maker_anchor_inflight": True,
                "inflight_key": f"SP2_K_{i}",
            }
            for i in range(4)
        }
        harv = SimpleNamespace(
            active_positions={},
            pending_entry_intents=pend,
            _prepost_sll_events={},
            _last_known_collateral=260.0,
            enforce_event_concentration_cap=True,
            _riskless_boxes_cfg={"sp2_max_concurrent_intents_per_event": 6},
        )
        # 5th SP2 market in same game MUST be allowed (max_slots=6, remaining headroom=$17 >= $5)!
        cand_sp2 = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "event_id": "EVT_NBA_GAME_1",
            "market_id": "MKT_NBA_5",
        }
        ok_sp2, rsn_sp2, rem_sp2, _ = check_per_event_concentration_cap(
            harv, cand_sp2, market_ids=["MKT_NBA_5"], now_ts=now_ts
        )
        self.assertTrue(ok_sp2, f"SP2 5th resting market should pass under 15% NAV cap, got {rsn_sp2}")
        self.assertAlmostEqual(rem_sp2, 17.0, places=2)

        # Non-SP2 (BOND1) MUST still remain capped at 3 concurrent intents!
        cand_b1 = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "event_id": "EVT_NBA_GAME_1",
            "market_id": "MKT_NBA_5",
        }
        ok_b1, rsn_b1, _, _ = check_per_event_concentration_cap(
            harv, cand_b1, market_ids=["MKT_NBA_5"], now_ts=now_ts
        )
        self.assertFalse(ok_b1)
        self.assertEqual(rsn_b1, "MAX_CONCURRENT_PER_EVENT_REACHED")

        # Once dollar exposure hits 15% NAV ($38.50 of $39.00), SP2 MUST STILL BE BLOCKED by D-007!
        pend["SP2_INT_4"] = {
            "market_id": "MKT_NBA_4B",
            "event_id": "EVT_NBA_GAME_1",
            "notional_usd": 16.50,
            "live_maker_anchor_inflight": True,
            "inflight_key": "SP2_K_4B",
        }
        ok_cap, rsn_cap, _, _ = check_per_event_concentration_cap(
            harv, cand_sp2, market_ids=["MKT_NBA_6"], now_ts=now_ts
        )
        self.assertFalse(ok_cap)
        self.assertEqual(rsn_cap, "MAX_EVENT_NOTIONAL_CAP_REACHED")

    def test_07_bug09_fast_safeguard_resync_positive_surplus_only(self) -> None:
        from unittest import mock
        import src.polymarket_research.polymarket_live_harvester as harv_mod

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = pathlib.Path(tmp)
            sg_p = tmp_p / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
            state_fp = tmp_p / "live_harvester_state.json"
            with (
                mock.patch.object(harv_mod, "DATA_DIR", tmp_p),
                mock.patch.object(harv_mod, "STATE_FILE", state_fp),
            ):
                h = PolymarketLiveHarvester(dry_run=True)
            h.state_file = state_fp
            h.dry_run = False
            h.accounting_safeguard_file = sg_p

            # Case A: Positive on-chain LP reward surplus ($198.23 > $195.09) -> MUST trigger fast resync!
            sg_p.write_text(
                json.dumps({"anomalies": ["CASH_LEDGER_MISMATCH:onchain=$198.23_vs_state=$195.09(diff=$3.14>$1.50)"]}),
                encoding="utf-8",
            )
            self.assertTrue(h._maybe_trigger_fast_safeguard_collateral_resync())
            self.assertTrue(getattr(h, "_pending_collateral_refresh", False))
            # Debounced within 5s:
            self.assertFalse(h._maybe_trigger_fast_safeguard_collateral_resync())

            # Case B: Cash deficit ($190.00 < $195.09) -> MUST NOT trigger fast surplus resync!
            h._last_sg_fast_resync_mono = -999.0
            sg_p.write_text(
                json.dumps({"anomalies": ["CASH_LEDGER_MISMATCH:onchain=$190.00_vs_state=$195.09(diff=$5.09>$1.50)"]}),
                encoding="utf-8",
            )
            self.assertFalse(h._maybe_trigger_fast_safeguard_collateral_resync())

            # Case C: CTF share shortfall -> MUST NOT trigger fast surplus resync!
            h._last_sg_fast_resync_mono = -999.0
            sg_p.write_text(
                json.dumps({"anomalies": ["CTF_SHARE_DISCREPANCY:T1:ledger=10.00_vs_onchain=0.00"]}),
                encoding="utf-8",
            )
            self.assertFalse(h._maybe_trigger_fast_safeguard_collateral_resync())

    def test_08_p2_deploy_local_qa_gate_and_audit_remote_sync(self) -> None:
        import audit_losing_trades as alt
        from scripts.deploy_polymarket_live import LOCAL_DEPLOYED_MODELS_QA_GATE, verify_local_manifest

        # Deploy manifest includes new tests & validates CRLF=0 on all .py/.sh files
        digests = verify_local_manifest()
        self.assertIn("tests/test_v12_10_p0_p2_bugfixes_and_qa.py", digests)
        self.assertIn("tests/test_v12_10_p0_p2_bugfixes_and_qa.py", LOCAL_DEPLOYED_MODELS_QA_GATE)

        # Remote audit state merge eliminates Windows/Linux split-brain on already-audited losses!
        with tempfile.TemporaryDirectory() as tmp:
            td = pathlib.Path(tmp)
            orig_st, orig_led, orig_wfo, orig_lk = (
                alt.AUDIT_STATE_FILE,
                alt.AUDIT_LEDGER_FILE,
                alt.WFO_HYPOTHESIS_QUEUE_FILE,
                alt.AUDIT_LOCK_FILE,
            )
            try:
                alt.AUDIT_STATE_FILE = td / "forensic_audit_state.json"
                alt.AUDIT_LEDGER_FILE = td / "forensic_audit_ledger.jsonl"
                alt.WFO_HYPOTHESIS_QUEUE_FILE = td / "wfo_hypothesis_queue.jsonl"
                alt.AUDIT_LOCK_FILE = td / "forensic_audit_state.lock"
                remote_payload = {
                    "service_status": "active",
                    "state": {
                        "status": "RUNNING",
                        "risk_halt": False,
                        "live_bankroll": 198.23,
                        "total_account_equity": 212.16,
                        "active_positions": {},
                        "closed_positions": [
                            {
                                "trade_id": "LP2A_REMOTE_AUDITED_1",
                                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "net_pnl_usd": -0.45,
                                "won": False,
                            }
                        ],
                    },
                    "remote_audit_state": {
                        "audited_trades": {
                            "LP2A_REMOTE_AUDITED_1": {
                                "trade_id": "LP2A_REMOTE_AUDITED_1",
                                "verdict": "EXPECTED_LOSS",
                                "classification": "EXPECTED_VARIANCE_NO_CHANGE",
                                "notes": "Audited on kraken-finland",
                            }
                        }
                    },
                }
                res = alt.scan_trades(remote_override=remote_payload)
                self.assertEqual(res["status"], "ALL_GOOD")
                self.assertEqual(res["uninspected_losses_count"], 0)
                self.assertEqual(res["audit_stats"].get("synced_from_remote"), 1)
            finally:
                alt.AUDIT_STATE_FILE, alt.AUDIT_LEDGER_FILE, alt.WFO_HYPOTHESIS_QUEUE_FILE, alt.AUDIT_LOCK_FILE = (
                    orig_st, orig_led, orig_wfo, orig_lk
                )

    def test_09_option_p1a_dual_buy_mode_b_floor_and_mode_a_cliff_honesty(self) -> None:
        from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _deep_merge_validated,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            evaluate_v8_lp_2a_entry_books_and_cover_floor,
        )
        from src.polymarket_research.v8_profit_maximization_engines import (
            V8NormalizedBook,
            evaluate_lp_reward_and_rebate_market,
            strip_l2_bids_above_price,
        )

        # 9a. Governance & live config lock: calibrated v8_lp_2a_managed_min_floor_per_share = -0.0125
        cfg_raw = json.loads(
            (pathlib.Path(__file__).resolve().parents[1] / "config" / "polymarket_strategy_and_risk.json").read_text(
                encoding="utf-8"
            )
        )
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, cfg_raw)
        self.assertAlmostEqual(float(merged["riskless_boxes"]["v8_lp_2a_managed_min_floor_per_share"]), -0.0125, places=4)

        # 9b. Helper check: Mode B keeps px <= bid, Mode A keeps px < bid
        bk_raw = V8NormalizedBook(
            token_id="T1",
            bids=((0.37, 200.0), (0.36, 150.0), (0.35, 300.0)),
            asks=((0.39, 200.0),),
            tick_size=0.01,
            min_order_size=5.0,
        )
        self.assertEqual([p for p, _ in strip_l2_bids_above_price(bk_raw, 0.36, strict_below=False).bids], [0.36, 0.35])
        self.assertEqual([p for p, _ in strip_l2_bids_above_price(bk_raw, 0.36, strict_below=True).bids], [0.35])

        # 9c. No phantom L1 profit on DUAL_BUY behind-L1: 1%-fee Lindsay Clancy shape (L1=0.37/0.62 -> bid=0.36/0.61)
        yb_1pct = V8NormalizedBook(
            token_id="Y1",
            bids=((0.37, 500.0), (0.36, 500.0), (0.35, 5000.0)),
            asks=((0.39, 500.0),),
            tick_size=0.01,
            min_order_size=5.0,
        )
        nb_1pct = V8NormalizedBook(
            token_id="N1",
            bids=((0.62, 500.0), (0.61, 500.0), (0.60, 5000.0)),
            asks=((0.64, 500.0),),
            tick_size=0.01,
            min_order_size=5.0,
        )
        ev_1pct = evaluate_lp_reward_and_rebate_market(
            market_id="2965188",
            condition_id="0x" + "11" * 32,
            yes_book=yb_1pct,
            no_book=nb_1pct,
            fee_spec=FeeScheduleSpec(fee_type="lp2a", fees_enabled=True, rate=0.01, exponent=1.0),
            daily_pool_usd=174.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=4.5,
            min_live_cover_floor_per_share=-0.0125,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
        )
        self.assertIsNotNone(ev_1pct)
        # Must report honest Mode B floor (~-0.0024/sh), NEVER phantom +0.0076/sh from pre-fill L1!
        self.assertLess(ev_1pct.worst_case_single_fill_pnl_per_share, 0.0)
        self.assertGreater(ev_1pct.worst_case_single_fill_pnl_per_share, -0.004)

        # 9d. Healthy 5%-fee pool passes entry under -0.0125 calibration, while gap-at-bid_side fails!
        now_ts = time.time()
        harv_p1 = SimpleNamespace(dry_run=True, executor=None, _pos_market_ws=None)
        cand_5pct_ok = {
            "market_id": "7330163",
            "condition_id": "0x" + "22" * 32,
            "yes_token_id": "Y5",
            "no_token_id": "N5",
            "question": "Will NVIDIA resume China AI chip shipments by June 30?",
            "slug": "nvidia-china-ai-chips",
            "daily_pool_usd": 400.0,
            "rewards_max_spread_cents": 4.5,
            "fee_rate": 0.05,
            "fee_exponent": 1.0,
            "end_ts": now_ts + 30 * 86400.0,
            "volume_24hr": 500.0,
            "market_liquidity_usd": 25000.0,
            "market_age_hours": 240.0,
            "managed_faml_quoter": True,
            "yes_book": {"_ws_ts": now_ts, "bids": [{"price": "0.27", "size": "500"}, {"price": "0.26", "size": "500"}, {"price": "0.25", "size": "5000"}, {"price": "0.24", "size": "500"}], "asks": [{"price": "0.29", "size": "500"}]},
            "no_book": {"_ws_ts": now_ts, "bids": [{"price": "0.72", "size": "500"}, {"price": "0.71", "size": "500"}, {"price": "0.70", "size": "5000"}, {"price": "0.69", "size": "500"}], "asks": [{"price": "0.74", "size": "500"}]},
        }
        ok_5, info_5 = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv_p1, cand_5pct_ok, now_ts=now_ts, q_shares=20, min_rew_sz=20.0,
            allow_managed_loss=True, managed_min_floor_ps=-0.0125, strict_calm_mode=True,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY", defensive_behind_l1_ticks=1,
            min_bid_wall_3c_shares=500.0, min_below_bid_3c_shares=150.0,
        )
        self.assertTrue(ok_5, f"Healthy 5%-fee Fortress should pass Option P1-A (-0.0125), got {info_5}")
        self.assertLess(float(info_5["unwind_floor_ps"]), -0.008)
        self.assertGreater(float(info_5["unwind_floor_ps"]), -0.0125)

        # 9d2. Same 5%-fee book with EMPTY depth at our bid price (0.26 missing -> unwind drops to 0.25, -0.0205/sh) MUST be rejected!
        cand_5pct_gap = dict(
            cand_5pct_ok,
            yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.27", "size": "500"}, {"price": "0.25", "size": "5000"}], "asks": [{"price": "0.29", "size": "500"}]},
        )
        ok_5g, info_5g = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv_p1, cand_5pct_gap, now_ts=now_ts, q_shares=20, min_rew_sz=20.0,
            allow_managed_loss=True, managed_min_floor_ps=-0.0125, strict_calm_mode=True,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY", defensive_behind_l1_ticks=1,
            min_bid_wall_3c_shares=500.0, min_below_bid_3c_shares=150.0,
        )
        self.assertFalse(ok_5g, f"5%-fee book with empty at-bid depth should fail Mode B floor (-0.0205 < -0.0125), got {info_5g}")

        # 9e. Strict Mode A (`bids < b_side`) 2.5x cliff gate catches hidden post-sweep cliff behind L1 + at-bid depth!
        cand_cliff = dict(
            cand_5pct_ok,
            market_id="9999999",
            fee_rate=0.0,
            # Huge 500sh L1 at 0.49 + 500sh at our bid 0.48, then ONLY 30sh at 0.47 (< 2.5*20=50sh!) and next bid at 0.41 (-7c cliff!)
            yes_book={"_ws_ts": now_ts, "bids": [{"price": "0.49", "size": "500"}, {"price": "0.48", "size": "500"}, {"price": "0.47", "size": "30"}, {"price": "0.41", "size": "500"}], "asks": [{"price": "0.51", "size": "500"}]},
            no_book={"_ws_ts": now_ts, "bids": [{"price": "0.49", "size": "500"}, {"price": "0.48", "size": "500"}, {"price": "0.47", "size": "500"}], "asks": [{"price": "0.51", "size": "500"}]},
        )
        ok_cl, info_cl = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv_p1, cand_cliff, now_ts=now_ts, q_shares=20, min_rew_sz=20.0,
            allow_managed_loss=True, managed_min_floor_ps=-0.0125, strict_calm_mode=True,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY", defensive_behind_l1_ticks=1,
            min_bid_wall_3c_shares=500.0, min_below_bid_3c_shares=0.0,
        )
        self.assertFalse(ok_cl)
        self.assertEqual(info_cl.get("reason"), "LP_2A_POST_SWEEP_CLIFF_BREACH")
        self.assertLess(float(info_cl.get("stress_fl_ps", 0.0)), -0.045)

    def test_10_bug11_503_scoring_and_oo_audit_error_backoff(self) -> None:
        """Verifies v12.12 BUG-11: HTTP 503 errors on are_orders_scoring / get_open_orders back off instead of 1Hz storms."""
        now_ts = 1_795_792_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "o503.jsonl"))
            oo_calls = {"n": 0}
            sc_calls = {"n": 0}

            def _raise_503_oo():
                oo_calls["n"] += 1
                raise RuntimeError("PolyApiException[status_code=503, error_message={'error': 'Trading is currently disabled'}]")

            def _raise_503_sc(_params):
                sc_calls["n"] += 1
                raise RuntimeError("PolyApiException[status_code=503, error_message={'error': 'Trading is currently disabled'}]")

            ex.get_open_orders = _raise_503_oo  # type: ignore[method-assign]
            ex.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}  # type: ignore[method-assign]
            ex.client = SimpleNamespace(are_orders_scoring=_raise_503_sc)
            ex.get_collateral_balance = lambda: 197.58  # type: ignore[method-assign]

            bk_ok = {
                "_ws_ts": now_ts,
                "bids": [{"price": "0.37", "size": "500"}, {"price": "0.36", "size": "500"}, {"price": "0.35", "size": "5000"}],
                "asks": [{"price": "0.39", "size": "500"}],
            }
            bk_no = {
                "_ws_ts": now_ts,
                "bids": [{"price": "0.62", "size": "500"}, {"price": "0.61", "size": "500"}, {"price": "0.60", "size": "5000"}],
                "asks": [{"price": "0.64", "size": "500"}],
            }
            ws_stub = SimpleNamespace(get_book=lambda tok, max_age_sec=5.0: (bk_ok if tok == "Y503" else bk_no))
            leg_y = {
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "lp2a_slot_id": "LP2A_503_1",
                "outcome": "YES",
                "market_id": "2965188",
                "condition_id": "0x" + "53" * 32,
                "token_id": "Y503",
                "order_id": "OID_Y503",
                "entry_order_id": "OID_Y503",
                "bid_px": 0.36,
                "posted_shares": 22.0,
                "notional_usd": 7.92,
                "entry_ts": now_ts - 600.0,
                "rewards_max_spread_cents": 4.5,
                "daily_pool_usd": 174.0,
                "fee_rate": 0.01,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
            }
            leg_n = {**leg_y, "outcome": "NO", "token_id": "N503", "order_id": "OID_N503", "entry_order_id": "OID_N503", "bid_px": 0.61, "notional_usd": 13.42}
            harv = SimpleNamespace(
                dry_run=False,
                executor=ex,
                _pos_market_ws=ws_stub,
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                pending_entry_intents={"LP2A_503_1_Y": leg_y, "LP2A_503_1_N": leg_n},
                _last_known_collateral=197.58,
                _v8_lp_2a_candidates_path=str(pathlib.Path(tmp) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_enable_in_place_repeg": True,
                },
            )
            # Tick 1..5 at 1-second intervals during a 503 outage -> MUST call each endpoint AT MOST ONCE!
            for dt in (0.0, 1.0, 2.0, 3.0, 4.0):
                bk_ok["_ws_ts"] = now_ts + dt
                bk_no["_ws_ts"] = now_ts + dt
                step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + dt)
            self.assertEqual(oo_calls["n"], 1, f"get_open_orders 503 retry storm! called {oo_calls['n']}x in 5s")
            self.assertEqual(sc_calls["n"], 1, f"are_orders_scoring 503 retry storm! called {sc_calls['n']}x in 5s")
            # After 61s, both cadences resume cleanly
            bk_ok["_ws_ts"] = now_ts + 61.0
            bk_no["_ws_ts"] = now_ts + 61.0
            step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 61.0)
            self.assertEqual(oo_calls["n"], 2)
            self.assertEqual(sc_calls["n"], 2)

    def test_11_bug13a_lp2a_unwind_settlement_lag_collateral_guard(self) -> None:
        """Verifies v13.1.2 BUG-13A: stale pre-settlement Polygon RPC after LP_2A unwind preserves expected cash & never double-counts."""
        import asyncio
        from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral

        # Case 1: Pre-buy `_last_known_collateral` ($193.12), Polygon RPC already reflects -$19.50 buy ($173.62)
        #         but lags +$19.25 sell unwind (exact 21:09:59Z 6254929 incident!) -> MUST hold $192.87!
        ex_lag = SimpleNamespace(
            is_authenticated=True,
            auth_mode="LIVE",
            invalidate_collateral_cache=lambda: None,
            get_collateral_balance=lambda *_a, **_kw: 173.621886,
            set_cached_collateral=lambda _b: None,
        )
        harv_lag = SimpleNamespace(
            dry_run=False,
            _last_known_collateral=193.121886,
            live_bankroll=193.121886,
            pending_entry_intents={"LP2A_SLOT_Y": {"box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET"}},
            active_positions={},
        )
        bal_1 = _v8_sync_harvester_collateral(
            harv_lag, ex_lag, delta_dry_run=19.25, pos_cost_usd=19.50, entry_debit_synced=False
        )
        self.assertAlmostEqual(float(bal_1 or 0.0), 192.871886, places=6)
        self.assertAlmostEqual(float(harv_lag._last_known_collateral), 192.871886, places=6)
        self.assertAlmostEqual(float(harv_lag.live_bankroll), 192.871886, places=6)
        self.assertTrue(bool(getattr(harv_lag, "_v8_lp2a_exit_credit_window", None)))

        # Case 2: Post-buy `_last_known_collateral` ($173.62), RPC still returns $173.62 -> MUST hold $192.87!
        harv_post = SimpleNamespace(dry_run=False, _last_known_collateral=173.621886, live_bankroll=173.621886)
        bal_2 = _v8_sync_harvester_collateral(
            harv_post, ex_lag, delta_dry_run=19.25, pos_cost_usd=19.50, entry_debit_synced=True
        )
        self.assertAlmostEqual(float(bal_2 or 0.0), 192.871886, places=6)

        # Case 3: Polygon already settled ($192.87) -> MUST NOT double-count ($212.12 forbidden)!
        ex_settled = SimpleNamespace(
            is_authenticated=True,
            auth_mode="LIVE",
            invalidate_collateral_cache=lambda: None,
            get_collateral_balance=lambda *_a, **_kw: 192.871886,
        )
        harv_s1 = SimpleNamespace(dry_run=False, _last_known_collateral=193.121886, live_bankroll=193.121886)
        self.assertAlmostEqual(
            float(_v8_sync_harvester_collateral(harv_s1, ex_settled, delta_dry_run=19.25, pos_cost_usd=19.50, entry_debit_synced=False) or 0.0),
            192.871886,
            places=6,
        )
        harv_s2 = SimpleNamespace(dry_run=False, _last_known_collateral=173.621886, live_bankroll=173.621886)
        self.assertAlmostEqual(
            float(_v8_sync_harvester_collateral(harv_s2, ex_settled, delta_dry_run=19.25, pos_cost_usd=19.50, entry_debit_synced=True) or 0.0),
            192.871886,
            places=6,
        )

        # Case 4: `_async_refresh_collateral` preserves $192.87 during <10s exact stale RPC read EVEN WITH
        #         resting LP_2A pending_entry_intents, then adopts real buy debit ($152.28) immediately!
        h_ref = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        h_ref.dry_run = False
        h_ref.active_positions = {}
        h_ref.pending_entry_intents = {"LP2A_SLOT_Y": {"box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET"}}
        h_ref._last_known_collateral = 192.871886
        h_ref._last_persisted_collateral = 192.871886
        h_ref._v8_lp2a_exit_credit_window = (time.time(), 192.871886, 173.621886)
        h_ref._last_exit_credit_window = (time.time(), 192.871886)
        h_ref._last_entry_debit_window = None
        h_ref._collateral_sync_seq = 0
        h_ref.save_state = lambda: None  # type: ignore[method-assign]
        h_ref.executor = SimpleNamespace(
            is_authenticated=True,
            auth_mode="LIVE",
            get_collateral_balance=lambda _d=0.0: 173.621886,
            set_cached_collateral=lambda _b: None,
        )
        asyncio.run(h_ref._async_refresh_collateral())
        self.assertAlmostEqual(float(h_ref._last_known_collateral), 192.871886, places=6)
        # Real new buy debit ($152.28 != stale $173.62) MUST be adopted immediately!
        h_ref.executor.get_collateral_balance = lambda _d=0.0: 152.281886
        asyncio.run(h_ref._async_refresh_collateral())
        self.assertAlmostEqual(float(h_ref._last_known_collateral), 152.281886, places=6)

    def test_12_bug13b_lp2a_and_domain_b_block_new_entries_during_global_halt(self) -> None:
        """Verifies v13.1.2 BUG-13B: LP_2A Phase B and Domain B Phase 3 block new entries when risk_halt / global_halt_reasons is active."""
        from unittest.mock import MagicMock
        from src.polymarket_research.domain_b_rebate_maker_live import step_v13_domain_b_rebate_maker_orchestrator
        from src.polymarket_research.riskless_protocol_v2_expansion import _v8_harvester_global_halt_reason

        # MagicMock safety check: default MagicMock must NOT false-positive as halted
        self.assertIsNone(_v8_harvester_global_halt_reason(MagicMock()))
        self.assertEqual(
            _v8_harvester_global_halt_reason(SimpleNamespace(risk_halt=True, global_halt_reasons=["PAA_ACCOUNTING_SAFEGUARD_HALT"])),
            "PAA_ACCOUNTING_SAFEGUARD_HALT",
        )
        self.assertEqual(
            _v8_harvester_global_halt_reason(SimpleNamespace(risk_halt=True, global_halt_reasons=[])),
            "RISK_HALT_ACTIVE",
        )

        now_ts = 1_795_813_810.0
        with tempfile.TemporaryDirectory() as tmp:
            cand_f = pathlib.Path(tmp) / "cands.json"
            cand_f.write_text(json.dumps({"generated_ts": now_ts, "candidates": [{"market_id": "7330163", "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET"}]}), encoding="utf-8")
            posted = {"n": 0}
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / "ohalt.jsonl"))
            ex.post_maker_entry_orders_batch = lambda *_a, **_kw: (posted.__setitem__("n", posted["n"] + 1) or [])  # type: ignore[method-assign]
            harv = SimpleNamespace(
                dry_run=False,
                risk_halt=True,
                global_halt_reasons=["PAA_ACCOUNTING_SAFEGUARD_HALT"],
                executor=ex,
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                pending_entry_intents={},
                _last_known_collateral=192.87,
                _v8_lp_2a_candidates_path=str(cand_f),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "enable_domain_b_rebate_maker_live": True,
                },
            )
            res_lp = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertIsNone(res_lp.get("entered"))
            self.assertIn("GLOBAL_HALT:PAA_ACCOUNTING_SAFEGUARD_HALT", str(res_lp.get("reason") or ""))
            self.assertEqual(posted["n"], 0)

            res_db = step_v13_domain_b_rebate_maker_orchestrator(
                harv,
                candidates=[{
                    "market_id": "9001", "condition_id": "0x" + "11" * 32,
                    "yes_token": "YDB", "no_token": "NDB", "fee_type": "politics",
                    "end_ts": now_ts + 86400.0, "daily_reward_usd": 50.0,
                }],
                now_ts=now_ts,
            )
            self.assertFalse(res_db.get("entered"))
            self.assertEqual(posted["n"], 0)

    def test_13_bug14_lp2a_yield_rotation_blocks_ghost_cancel_when_post_rotation_cash_insufficient(self) -> None:
        """Verifies v13.1.3 BUG-14: Yield rotation NEVER cancels a live earning DUAL_BUY slot when
        signed post-rotation FAML_LP free collateral cannot actually fund the challenger (e.g. R0
        consumed cash down to $10 floor, making signed LP free cash -$10 so freeing $24.25 yields
        only $14.25 < $19.60 needed for a 20-share challenger). When cash IS sufficient post-rotation,
        rotation proceeds and enters the challenger in the same cycle.
        """
        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator

        now_ts = 1_795_884_337.0
        with tempfile.TemporaryDirectory() as tmp:
            cand_f = pathlib.Path(tmp) / "cands_bug14.json"
            cand_doc = {
                "generated_ts": now_ts,
                "candidates": [
                    {
                        "market_id": "2495041",
                        "condition_id": "0x" + "ab" * 32,
                        "yes_token_id": "Y_2495041",
                        "no_token_id": "N_2495041",
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "opportunity_class": "CLASS_C",
                        "managed_faml_quoter": True,
                        "daily_pool_usd": 84.0,
                        "rewards_min_size": 20.0,
                        "our_quote_shares": 20.0,
                        "rewards_max_spread_cents": 4.5,
                        "bid_sum": 0.98,
                        "fee_rate": 0.01,
                        "fee_exponent": 1.0,
                        "tick_size": 0.001,
                        "neg_risk": True,
                        "end_ts": now_ts + 86400.0 * 30.0,
                        "market_liquidity_usd": 50000.0,
                        "volume_24hr": 1500.0,
                        "market_age_hours": 240.0,
                        "total_yield_usd_per_day": 1.80,
                        "conservative_lp_reward_usd_per_day": 1.50,
                        "question": "Will 10Y yield be between 2.6% and 2.8%?",
                        "slug": "10y-yield-2pt6-2pt8",
                    }
                ],
            }
            cand_f.write_text(json.dumps(cand_doc), encoding="utf-8")

            def _make_harvester(*, bond1_reserved_usd: float):
                ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(tmp) / f"b14_{int(bond1_reserved_usd)}.jsonl"))
                cancels = []
                posts = []
                ex.cancel_order_and_verify = lambda oid, **_kw: (cancels.append(oid) or {"is_canceled": True, "matched": 0.0})  # type: ignore[method-assign]
                ex.get_order_status = lambda _oid: {"status": "LIVE", "size_matched": 0.0}  # type: ignore[method-assign]
                ex.post_maker_entry_orders_batch = lambda orders, **_kw: (  # type: ignore[method-assign]
                    posts.extend(orders)
                    or [{"success": True, "orderID": f"OID_NEW_{i}", "matched": 0.0, "price": float(s["price"]), "shares": float(s["size"])} for i, s in enumerate(orders)]
                )
                ex.get_collateral_balance = lambda *_a, **_kw: 205.51  # type: ignore[method-assign]
                ex.get_market_book = lambda tid: books_map.get(str(tid))  # type: ignore[method-assign]

                book_y = {
                    "ts": now_ts,
                    "bids": [
                        {"price": "0.285", "size": "1500"},
                        {"price": "0.275", "size": "2500"},
                        {"price": "0.265", "size": "2500"},
                        {"price": "0.255", "size": "2500"},
                    ],
                    "asks": [{"price": "0.305", "size": "1500"}],
                }
                book_n = {
                    "ts": now_ts,
                    "bids": [
                        {"price": "0.705", "size": "1500"},
                        {"price": "0.695", "size": "2500"},
                        {"price": "0.685", "size": "2500"},
                        {"price": "0.675", "size": "2500"},
                    ],
                    "asks": [{"price": "0.725", "size": "1500"}],
                }
                book_60_y = {
                    "ts": now_ts,
                    "bids": [
                        {"price": "0.320", "size": "1500"},
                        {"price": "0.310", "size": "2500"},
                        {"price": "0.300", "size": "2500"},
                        {"price": "0.290", "size": "2500"},
                    ],
                    "asks": [{"price": "0.340", "size": "1500"}],
                }
                book_60_n = {
                    "ts": now_ts,
                    "bids": [
                        {"price": "0.670", "size": "1500"},
                        {"price": "0.660", "size": "2500"},
                        {"price": "0.650", "size": "2500"},
                        {"price": "0.640", "size": "2500"},
                    ],
                    "asks": [{"price": "0.690", "size": "1500"}],
                }
                book_71_y = {
                    "ts": now_ts,
                    "bids": [
                        {"price": "0.240", "size": "1500"},
                        {"price": "0.230", "size": "2500"},
                        {"price": "0.220", "size": "2500"},
                        {"price": "0.210", "size": "2500"},
                    ],
                    "asks": [{"price": "0.260", "size": "1500"}],
                }
                book_71_n = {
                    "ts": now_ts,
                    "bids": [
                        {"price": "0.750", "size": "1500"},
                        {"price": "0.740", "size": "2500"},
                        {"price": "0.730", "size": "2500"},
                        {"price": "0.720", "size": "2500"},
                    ],
                    "asks": [{"price": "0.770", "size": "1500"}],
                }
                books_map = {
                    "Y_2495041": book_y, "N_2495041": book_n,
                    "Y_6026026": book_60_y, "N_6026026": book_60_n,
                    "Y_7179306": book_71_y, "N_7179306": book_71_n,
                }
                weak_slot = "LP2A_DB_6026026_1795881479"
                pend = {
                    f"{weak_slot}_YES": {
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": weak_slot,
                        "market_id": "6026026",
                        "condition_id": "0x" + "cc" * 32,
                        "token_id": "Y_6026026",
                        "yes_token_id": "Y_6026026",
                        "no_token_id": "N_6026026",
                        "outcome": "YES",
                        "order_id": "OID_WEAK_Y",
                        "bid_px": 0.31,
                        "posted_shares": 25.0,
                        "notional_usd": 7.75,
                        "created_ts": now_ts - 1800.0,
                        "_lp2a_live_est_daily_usd": 0.21,
                    },
                    f"{weak_slot}_NO": {
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": weak_slot,
                        "market_id": "6026026",
                        "condition_id": "0x" + "cc" * 32,
                        "token_id": "N_6026026",
                        "yes_token_id": "Y_6026026",
                        "no_token_id": "N_6026026",
                        "outcome": "NO",
                        "order_id": "OID_WEAK_N",
                        "bid_px": 0.66,
                        "posted_shares": 25.0,
                        "notional_usd": 16.50,
                        "created_ts": now_ts - 1800.0,
                        "_lp2a_live_est_daily_usd": 0.21,
                    },
                    "LP2A_OTHER_YES": {
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": "LP2A_OTHER",
                        "market_id": "7179306",
                        "condition_id": "0x" + "dd" * 32,
                        "token_id": "Y_7179306",
                        "outcome": "YES",
                        "order_id": "OID_OTH_Y",
                        "bid_px": 0.23,
                        "posted_shares": 75.0,
                        "notional_usd": 17.25,
                        "created_ts": now_ts - 1800.0,
                        "_lp2a_live_est_daily_usd": 1.25,
                    },
                    "LP2A_OTHER_NO": {
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": "LP2A_OTHER",
                        "market_id": "7179306",
                        "condition_id": "0x" + "dd" * 32,
                        "token_id": "N_7179306",
                        "outcome": "NO",
                        "order_id": "OID_OTH_N",
                        "bid_px": 0.74,
                        "posted_shares": 75.0,
                        "notional_usd": 55.50,
                        "created_ts": now_ts - 1800.0,
                        "_lp2a_live_est_daily_usd": 1.25,
                    },
                    "BOND1_RESERVE_INTENT": {
                        "box_type": "SINGLE_LEG_MAKER_LOCK",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "market_id": "9990001",
                        "order_id": "OID_BOND1",
                        "notional_usd": bond1_reserved_usd,
                    },
                }
                harv = SimpleNamespace(
                    dry_run=True,
                    risk_halt=False,
                    global_halt_reasons=[],
                    executor=ex,
                    active_positions={},
                    closed_positions=[],
                    closed_trades=[],
                    pending_entry_intents=pend,
                    _last_known_collateral=205.51,
                    live_bankroll=205.51,
                    _v8_lp_2a_candidates_path=str(cand_f),
                    _v8_lp_2a_reentry_cd={},
                    _v8_lp_2a_cluster_reentry_cd={},
                    _lp2a_split_fail_cooldown={},
                    save_state=lambda: None,
                    _ws_books=books_map,
                    _v8_lp_2a_books=books_map,
                    ws_feed=SimpleNamespace(
                        books=books_map,
                        get_book=lambda tid: books_map.get(str(tid)),
                    ),
                    _riskless_boxes_cfg={
                        "enable_v8_lp_2a_cover_floor_complete_set": True,
                        "v8_lp_2a_allow_managed_loss_quoter": True,
                        "v8_lp_2a_quote_mode": "DUAL_BUY",
                        "v8_lp_2a_enable_yield_rotation": True,
                        "v8_lp_2a_dual_buy_rotation_min_hold_sec": 600.0,
                        "v8_lp_2a_dual_buy_rotation_cooldown_sec": 600.0,
                        "v8_lp_2a_dual_buy_rotation_min_mult": 1.5,
                        "v8_lp_2a_dual_buy_rotation_min_delta_usd": 0.40,
                        "v8_lp_2a_dual_buy_rotation_max_victim_usd": 0.75,
                        "v8_lp_2a_max_concurrent_slots": 8,
                        "v8_lp_2a_max_slot_usd": 25.0,
                        "v8_lp_2a_max_total_nav_pct": 0.75,
                        "v8_lp_2a_strict_calm_mode": True,
                        "v8_lp_2a_min_bid_wall_3c_shares": 100.0,
                        "v8_lp_2a_min_below_bid_3c_shares": 100.0,
                        "gatling_fast_gun_reserve_usd": 20.0,
                        "gatling_scale_fast_gun_reserve_max_usd": 22.0,
                    },
                )
                harv.control_plane = UnifiedExecutionCoordinator(harv)
                return harv, cancels, posts

            # Case 1 (exact 16:45Z live reproduction):
            # collat=$205.51, LP_2A=$97.00 ($24.25+$72.75), BOND1=$98.51 -> total_res=$195.51 ->
            # signed LP free = -$10.00. Canceling $24.25 weak slot only yields $14.25 < $19.60 (q=20).
            # MUST NOT ghost-cancel 6026026!
            h_deficit, c_def, p_def = _make_harvester(bond1_reserved_usd=98.51)
            res_def = step_v8_lp_2a_cover_floor_orchestrator(h_deficit, now_ts=now_ts)
            rot_def = [a for a in (res_def.get("closed") or []) if a.get("action") == "DUAL_BUY_ZERO_FILL_YIELD_ROTATION"]
            self.assertEqual(len(rot_def), 0, f"Must NOT ghost-cancel earning slot when post-rotation cash=$14<$19.60: {res_def}")
            self.assertEqual(len(c_def), 0)
            self.assertIn("LP2A_DB_6026026_1795881479_YES", h_deficit.pending_entry_intents)

            # Case 2 (cash sufficient post-rotation):
            # BOND1=$88.51 -> total_res=$185.51 -> signed LP free = $0.00 (< 20 triggers rotation),
            # canceling $24.25 weak slot yields $24.25 >= $19.60 -> MUST rotate AND enter 2495041!
            h_ok, c_ok, p_ok = _make_harvester(bond1_reserved_usd=88.51)
            res_ok = step_v8_lp_2a_cover_floor_orchestrator(h_ok, now_ts=now_ts)
            rot_ok = [a for a in (res_ok.get("closed") or []) if a.get("action") == "DUAL_BUY_ZERO_FILL_YIELD_ROTATION"]
            self.assertEqual(len(rot_ok), 1, f"Expected valid rotation when post-rotation cash=$24>=$19.60: {res_ok}")
            self.assertIsNotNone(res_ok.get("entered"), f"Expected challenger 2495041 to enter after rotation: {res_ok}")
            self.assertEqual(str((res_ok.get("entered") or {}).get("market_id")), "2495041")
            self.assertGreaterEqual(len(p_ok), 2)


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
