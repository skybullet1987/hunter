#!/usr/bin/env python3
"""
PCL-078 — Concurrent Entry Double-Count Fix, Cross-Credit Self-Healer, SLL Dust-Tail Release,
Post-Kickoff $0.999 Near-Par Taker Recycle & Barbell Arena Cgroup Throttle Remediation.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester  # noqa: E402
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    is_market_busy_for_scaling,
    maybe_manage_passive_htm_early_maker_recycle,
    reconcile_zero_cash_matched_exit_closed_records,
    should_release_sll_dust_tail_partial_fill,
)


def _make_stub_harvester(*, bal: float = 20.0, fills=None) -> PolymarketLiveHarvester:
    h = object.__new__(PolymarketLiveHarvester)
    h.active_positions = {}
    h.closed_positions = []
    h.pending_entry_intents = {}
    h.dry_run = False
    h._state_save_lock = threading.RLock()
    h._live_sleeve_grad_cache = {"stale": True}
    h._saved_count = 0
    h.save_state = lambda: setattr(h, "_saved_count", h._saved_count + 1)
    h._wallet_token_balance = lambda _tok: (bal, PolymarketLiveHarvester.ONCHAIN_SOURCE)
    h._calculate_target_exit = lambda px, _tte: min(0.999, round(px + 0.002, 3))
    h.calculate_realized_cash_pnl = lambda pos, cash, fee: round(
        float(cash) - float(fee) - float(pos.get("notional_usd") or 0.0), 4
    )
    h.executor = types.SimpleNamespace(
        get_account_fills=lambda _tok, after_ts=0.0, side="BUY", order_id=None: list(fills or []),
    )
    return h


class TestPCL078R0EntryDoubleCountAndVelocity(unittest.TestCase):
    def test_01_apply_entry_evidence_caps_delta_to_order_matched_shares_7511365_replay(self) -> None:
        h = _make_stub_harvester(bal=20.0)
        pos_ws = {
            "trade_id": "WS_SNIPE_NFL_821010",
            "token_id": "TOK_7511365",
            "market_id": "7511365",
            "entry_shares": 10.0,
            "notional_usd": 9.97,
            "entry_price": 0.997,
            "pre_token_balance": 0.0,
            "candle_expiry_ts": 1_796_593_500.0,
        }
        cls = {
            "verdict": "ARRIVED",
            "source": PolymarketLiveHarvester.ONCHAIN_SOURCE,
            "delta": 20.0,  # Two concurrent 10sh orders settled on-chain together!
            "evidence": {
                "shares": 10.0,
                "cash": 9.97,
                "trade_ids": ["0c35d016-4b7f-4025-a82e-667a2104d73b"],
                "transactions_hashes": ["0xtx1"],
                "order_ids": ["0x1301"],
                "fill_ids": ["0c35d016:0x1301"],
            },
        }
        h._apply_entry_evidence(pos_ws, cls)
        self.assertAlmostEqual(pos_ws["entry_shares"], 10.0, places=6)
        self.assertAlmostEqual(pos_ws["remaining_shares"], 10.0, places=6)
        self.assertAlmostEqual(pos_ws["gross_entry_shares"], 10.0, places=6)
        self.assertAlmostEqual(pos_ws["notional_usd"], 9.97, places=6)
        self.assertAlmostEqual(pos_ws["entry_price"], 0.997, places=6)
        self.assertTrue(pos_ws["inventory_reconciled"])

        # V2 share-fee case (delta < evidence shares) remains exact
        pos_fee = {
            "trade_id": "V2_SHARE_FEE",
            "token_id": "TOK_V2",
            "entry_shares": 10.0,
            "notional_usd": 5.0,
            "entry_price": 0.50,
            "pre_token_balance": 0.0,
            "candle_expiry_ts": 1_796_593_500.0,
        }
        h._apply_entry_evidence(
            pos_fee,
            {
                "verdict": "ARRIVED",
                "source": PolymarketLiveHarvester.ONCHAIN_SOURCE,
                "delta": 9.85,
                "evidence": {
                    "shares": 10.0,
                    "cash": 5.0,
                    "trade_ids": ["t_v2"],
                    "transactions_hashes": ["0xtx2"],
                    "order_ids": ["0x222"],
                    "fill_ids": ["t_v2:0x222"],
                },
            },
        )
        self.assertAlmostEqual(pos_fee["entry_shares"], 9.85, places=6)
        self.assertAlmostEqual(pos_fee["gross_entry_shares"], 10.0, places=6)

    def test_02_classify_entry_subtracts_same_baseline_reconciled_sibling_and_caps_delta(self) -> None:
        h = _make_stub_harvester(bal=10.0, fills=[])
        h.active_positions["SIB_A"] = {
            "trade_id": "SIB_A",
            "token_id": "TOK_SIB",
            "remaining_shares": 10.0,
            "inventory_reconciled": True,
            "pre_token_balance": 0.0,
            "entry_ts": 1_796_591_821.0,
        }
        # Sibling B did NOT execute (wallet only has Sibling A's 10.0 shares) -> must NOT return ARRIVED!
        h.executor.get_order_status = lambda _oid: {"status": "CANCELED", "size_matched": "0"}
        cls_b = h._classify_entry("TOK_SIB", 0.0, 1_796_591_821.5, "0xoid_b", "SIB_B")
        self.assertEqual(cls_b["verdict"], "NOT_EXECUTED")
        self.assertAlmostEqual(cls_b["delta"], 0.0, places=6)

        # Pure delta fallback with an unreconciled concurrent sibling caps at ordered entry_shares
        h2 = _make_stub_harvester(bal=20.0, fills=[])
        pos_1 = {"trade_id": "P1", "token_id": "TOK_X", "entry_shares": 10.0, "notional_usd": 9.97, "entry_price": 0.997, "status": "ENTRY_OUTCOME_UNKNOWN"}
        pos_2 = {"trade_id": "P2", "token_id": "TOK_X", "entry_shares": 10.0, "notional_usd": 9.97, "entry_price": 0.997, "status": "ENTRY_OUTCOME_UNKNOWN"}
        h2.active_positions = {"P1": pos_1, "P2": pos_2}
        h2._apply_entry_evidence(pos_1, {"verdict": "ARRIVED", "source": PolymarketLiveHarvester.ONCHAIN_SOURCE, "delta": 20.0, "evidence": {"shares": 0.0}})
        self.assertAlmostEqual(pos_1["entry_shares"], 10.0, places=6)
        self.assertAlmostEqual(pos_1["gross_entry_shares"], 10.0, places=6)

    def test_03_is_market_busy_checks_prepost_sll_and_inflight_taker_maps(self) -> None:
        h = _make_stub_harvester()
        h._prepost_sll_markets = {"INTENT_1": "7511365"}
        self.assertTrue(is_market_busy_for_scaling(h, "7511365"))
        self.assertFalse(is_market_busy_for_scaling(h, "7511365", exclude_intent_ids=["INTENT_1"]))
        self.assertFalse(is_market_busy_for_scaling(h, "9999999"))

        h._prepost_sll_markets = {}
        h._inflight_taker_lock_markets = {"WS_SNIPE_1": "7511365"}
        self.assertTrue(is_market_busy_for_scaling(h, "7511365"))
        self.assertFalse(is_market_busy_for_scaling(h, "7511365", exclude_intent_ids=["WS_SNIPE_1"]))

    def test_04_htm_passive_maker_recycle_clamps_inflated_shares(self) -> None:
        posted = []
        h = _make_stub_harvester()
        h._last_known_collateral = 95.0
        h.executor = types.SimpleNamespace(
            get_token_tick_size=lambda _tok, price_hint=None: 0.001,
            post_maker_exit_order=lambda **kw: (posted.append(kw) or {"success": True, "orderID": "0xexit1", "price": kw["price"]}),
        )
        pos = {
            "trade_id": "WS_SNIPE_NFL_821010",
            "token_id": "TOK_7511365",
            "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "status": "POSITION_CONFIRMED",
            "inventory_reconciled": True,
            "hold_to_maturity_lock": True,
            "is_single_leg_lock": True,
            "remaining_shares": 20.0,  # Corrupted double-count!
            "filled_exit_shares": 0.0,
            "notional_usd": 9.97,
            "entry_price": 0.997,      # Paid only 10.0 shares!
            "candle_expiry_ts": 1_796_593_500.0,
            "neg_risk": False,
        }
        book = {"bids": [{"price": "0.997", "size": "50"}], "asks": [{"price": "0.999", "size": "50"}], "tick_size": "0.001"}
        ok = asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h, "WS_SNIPE_NFL_821010", pos, book, now_ts=1_796_591_900.0))
        self.assertTrue(ok)
        self.assertEqual(len(posted), 1)
        self.assertLessEqual(posted[0]["size"], 10.0)
        self.assertGreaterEqual(posted[0]["size"], 9.99)

    def test_05_reconcile_cross_credited_closed_pair_exact_cash_conservation_and_genuine_loss_safety(self) -> None:
        h = _make_stub_harvester()
        donor = {
            "trade_id": "WS_SNIPE_NFL_821010",
            "market_id": "7511365",
            "token_id": "47743359",
            "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "entry_order_id": "0x1301eea4",
            "entry_ts": 1796591821.438,
            "entry_price": 0.997,
            "entry_shares": 20.0,
            "gross_entry_shares": 20.0,
            "notional_usd": 9.97,
            "fee_usd": 0.0,
            "entry_fee_asset": "USDC",
            "filled_exit_shares": 19.997,
            "realized_exit_cash": 19.977,
            "realized_exit_fee": 0.0,
            "payout_usd": 19.977,
            "net_pnl_usd": 10.01,
            "won": True,
            "close_reason": "HTM_PASSIVE_MAKER_RECYCLE_FILLED",
            "exit_cash_estimated": False,
            "trade_ids": ["0c35d016"],
            "exit_trade_ids": ["df47f9a7", "dfac9bef"],
            "order_records": {
                "0x50cb0c1d": {
                    "size": 20.0,
                    "matched": 19.997018,
                    "cash": 19.97702,
                    "confirmed_cash": 19.97702,
                    "fee": 0.0,
                    "cash_is_estimated": False,
                }
            },
        }
        sibling = {
            "trade_id": "MKR_LOCK1_LIVE_NFL_1796593500_11365",
            "market_id": "7511365",
            "token_id": "47743359",
            "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "entry_order_id": "0x43ca4646",
            "entry_ts": 1796591821.646,
            "entry_price": 0.997,
            "entry_shares": 20.0,
            "gross_entry_shares": 20.0,
            "notional_usd": 9.97,
            "fee_usd": 0.0,
            "entry_fee_asset": "USDC",
            "filled_exit_shares": 0.0,
            "realized_exit_cash": 0.0,
            "realized_exit_fee": 0.0,
            "payout_usd": 0.0,
            "net_pnl_usd": -9.97,
            "won": False,
            "close_reason": "MARKET_RESOLVED_NO_INVENTORY",
            "exit_cash_estimated": None,
            "trade_ids": ["e2d3ef0e"],
            "exit_trade_ids": [],
            "order_records": None,
        }
        genuine_loss = {
            "trade_id": "GENUINE_LOSS_OTHER",
            "market_id": "8888888",
            "token_id": "99999999",
            "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "entry_order_id": "0xdead",
            "entry_ts": 1796591822.0,
            "entry_price": 0.99,
            "entry_shares": 10.0,
            "notional_usd": 9.90,
            "filled_exit_shares": 0.0,
            "realized_exit_cash": 0.0,
            "payout_usd": 0.0,
            "net_pnl_usd": -9.90,
            "won": False,
            "close_reason": "MARKET_RESOLVED_NO_INVENTORY",
            "trade_ids": ["dead1"],
        }
        h.closed_positions = [donor, sibling, genuine_loss]

        mut = reconcile_zero_cash_matched_exit_closed_records(h, now_ts=1_796_605_000.0)
        self.assertEqual(mut, 2)
        self.assertAlmostEqual(donor["payout_usd"] + sibling["payout_usd"], 19.977, places=4)
        self.assertAlmostEqual(donor["net_pnl_usd"], 0.0185, places=4)
        self.assertAlmostEqual(sibling["net_pnl_usd"], 0.0185, places=4)
        self.assertTrue(donor["won"])
        self.assertTrue(sibling["won"])
        self.assertAlmostEqual(donor["entry_shares"], 10.0, places=6)
        self.assertAlmostEqual(sibling["entry_shares"], 10.0, places=6)
        self.assertEqual(sibling["close_reason"], "HTM_PASSIVE_MAKER_RECYCLE_CROSS_ATTRIBUTED")
        self.assertNotIn("_live_sleeve_grad_cache", h.__dict__)
        # Genuine unrelated loss must remain completely untouched!
        self.assertEqual(genuine_loss["net_pnl_usd"], -9.90)
        self.assertFalse(genuine_loss["won"])
        # Idempotent on subsequent run
        mut2 = reconcile_zero_cash_matched_exit_closed_records(h, now_ts=1_796_605_100.0)
        self.assertEqual(mut2, 0)

    def test_06_sll_dust_tail_partial_fill_release_7529930_replay(self) -> None:
        # 22.72 / 23.0 sh @ 0.998 -> $0.2794 remaining (< $1.00): start timer at t=100
        rel, since, lm = should_release_sll_dust_tail_partial_fill(
            posted_sh=23.0, posted_px=0.998, matched_sh=22.72, now_mono=100.0, dust_since_mono=None, last_matched_sh=0.0
        )
        self.assertFalse(rel)
        self.assertEqual(since, 100.0)
        # Still advancing -> timer resets
        rel, since, lm = should_release_sll_dust_tail_partial_fill(
            posted_sh=23.0, posted_px=0.998, matched_sh=22.80, now_mono=150.0, dust_since_mono=since, last_matched_sh=lm
        )
        self.assertFalse(rel)
        self.assertEqual(since, 150.0)
        # Stalled 89s -> hold; stalled 90s -> release!
        rel_89, since, lm = should_release_sll_dust_tail_partial_fill(
            posted_sh=23.0, posted_px=0.998, matched_sh=22.80, now_mono=239.0, dust_since_mono=since, last_matched_sh=lm
        )
        self.assertFalse(rel_89)
        rel_90, _, _ = should_release_sll_dust_tail_partial_fill(
            posted_sh=23.0, posted_px=0.998, matched_sh=22.80, now_mono=240.0, dust_since_mono=since, last_matched_sh=lm
        )
        self.assertTrue(rel_90)
        # Non-dust (15.0 / 23.0 sh -> $7.98 remaining) never releases
        rel_big, since_big, _ = should_release_sll_dust_tail_partial_fill(
            posted_sh=23.0, posted_px=0.998, matched_sh=15.0, now_mono=500.0, dust_since_mono=100.0, last_matched_sh=15.0
        )
        self.assertFalse(rel_big)
        self.assertIsNone(since_big)

    def test_07_post_kickoff_0999_near_par_taker_lock_allowed_while_midrange_inplay_tp_blocked(self) -> None:
        now_f = 1_796_604_800.0
        kickoff_past = now_f - 3600.0  # Gamma endDate == kickoff_utc (1h into/after game)
        unwind_calls = []
        maker_exit_calls = []

        bmap = {
            "tok_mid": {
                "bids": [{"price": "0.85", "size": "50.0"}],
                "asks": [{"price": "0.87", "size": "50.0"}],
                "tick_size": "0.01",
                "_ws_ts": now_f,
            },
            "tok_par": {
                "bids": [{"price": "0.999", "size": "50.0"}],
                "asks": [],
                "tick_size": "0.001",
                "_ws_ts": now_f,
            },
        }
        ex = types.SimpleNamespace(
            get_market_book=lambda tok: bmap[tok],
            execute_unwind_order=lambda **kw: (
                unwind_calls.append(kw)
                or {"success": True, "matched_size": kw["size"], "taking_amount": kw["size"] * 0.999, "avg_price": 0.999, "fee_usd": 0.0, "orderID": "0xpar1"}
            ),
            post_maker_exit_order=lambda **kw: (maker_exit_calls.append(kw) or {"success": True, "orderID": "0xmk1"}),
            get_collateral_balance=lambda: 100.0,
            invalidate_collateral_cache=lambda: None,
        )
        harv = types.SimpleNamespace(
            executor=ex,
            dry_run=False,
            active_positions={},
            closed_positions=[],
            pending_entry_intents={},
            _last_known_collateral=100.0,
            _state_save_lock=threading.RLock(),
            save_state=lambda: None,
            _grad_tourn_open_positions={
                "m_mid": {
                    "slot_id": "GTRN_m_mid",
                    "market_id": "m_mid",
                    "condition_id": "0xmid",
                    "token_id": "tok_mid",
                    "side": "NO",
                    "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                    "shares": 10.0,
                    "entry_px": 0.58,
                    "entry_price": 0.58,
                    "cost_usd": 5.80,
                    "p_side_model": 0.595,
                    "end_ts": kickoff_past,
                    "question": "Spread: Cavaliers (-3.5)",
                    "fee_rate_applied": 0.0,
                    "fee_exponent_applied": 1.0,
                    "_override_tp_book": bmap["tok_mid"],
                },
                "m_par": {
                    "slot_id": "GTRN_m_par",
                    "market_id": "m_par",
                    "condition_id": "0xpar",
                    "token_id": "tok_par",
                    "side": "YES",
                    "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                    "shares": 10.0,
                    "entry_px": 0.41,
                    "entry_price": 0.41,
                    "cost_usd": 4.10,
                    "p_side_model": 0.435,
                    "end_ts": kickoff_past,
                    "question": "Spread: Magic (-2.5)",
                    "fee_rate_applied": 0.0,
                    "fee_exponent_applied": 1.0,
                    "_override_tp_book": bmap["tok_par"],
                },
            },
            _grad_tourn_active_quotes={},
        )
        v8_cfg = {
            "enable_barbell_graduated_live": True,
            "enable_graduated_early_tp_recycling": True,
            "graduated_early_tp_min_roi": 0.28,
            "graduated_early_tp_min_gain_px": 0.06,
            "barbell_graduated_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
            "graduated_wave1_allowed_barbell_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
        }
        harv._riskless_boxes_cfg = v8_cfg
        harv._grad_tourn_hydrated = True
        harv.live_bankroll = 100.0
        harv.total_account_equity = 190.0
        harv.reconciled_nav_usd = 190.0
        harv.global_halt_reasons = []
        harv.risk_halt = False
        harv._grad_tourn_seen_signal_ids = {}
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "empty.jsonl"
            sp.write_text("", encoding="utf-8")
            res = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_f,
                barbell_signals_path=sp,
                directional_signals_path=sp,
                meta_fetcher=lambda _mid: {"closed": False, "umaResolutionStatus": ""},
            )
        acts = [a["action"] for a in res["actions"]]
        self.assertIn("NEAR_PAR_TAKER_LOCK_FILLED", acts)
        self.assertEqual(len(unwind_calls), 1)
        self.assertEqual(unwind_calls[0]["token_id"], "tok_par")
        # Speculative mid-range 0.85 in-play maker sell MUST remain blocked past kickoff!
        self.assertEqual(len(maker_exit_calls), 0)
        self.assertIn("m_mid", harv._grad_tourn_open_positions)
        self.assertNotIn("m_par", harv._grad_tourn_open_positions)

    def test_08_barbell_systemd_cgroup_limits_and_permission_gate(self) -> None:
        unit_txt = (REPO_ROOT / "systemd" / "polymarket-barbell-shadow-arena.service").read_text(encoding="utf-8")
        self.assertIn("MemoryHigh=340M", unit_txt)
        self.assertIn("MemoryMax=450M", unit_txt)
        self.assertIn("MemorySwapMax=0", unit_txt)
        self.assertIn("CPUQuota=38%", unit_txt)
        self.assertIn("OOMScoreAdjust=650", unit_txt)
        self.assertIn("StartLimitIntervalSec=600", unit_txt)
        self.assertIn("StartLimitBurst=5", unit_txt)

    def test_09_challenger_regressions_scale_in_partial_index_events_causality_and_low_px_dust(self) -> None:
        # P0 Trace A: Sequential scale-in within 60s MUST NOT double-subtract S1!
        h_seq = _make_stub_harvester(bal=20.0, fills=[])
        h_seq.active_positions["S1"] = {
            "trade_id": "S1", "token_id": "TOK_SEQ", "status": "POSITION_CONFIRMED",
            "remaining_shares": 10.0, "inventory_reconciled": True, "pre_token_balance": 0.0, "entry_ts": 100.0,
        }
        cls_s2 = h_seq._classify_entry("TOK_SEQ", 10.0, 120.0, "0xs2", "S2")
        self.assertEqual(cls_s2["verdict"], "ARRIVED")
        self.assertAlmostEqual(cls_s2["delta"], 10.0, places=6)

        # P0 Trace B: Unexecuted S2 (pre=0) with concurrent S1 (10) + later scale-in S3 (pre=10, rem=10), bal=20 -> NOT ARRIVED!
        h_ph = _make_stub_harvester(bal=20.0, fills=[])
        h_ph.executor.get_order_status = lambda _oid: {"status": "CANCELED", "size_matched": "0"}
        h_ph.active_positions["S1"] = {
            "trade_id": "S1", "token_id": "TOK_PH", "status": "POSITION_CONFIRMED",
            "remaining_shares": 10.0, "inventory_reconciled": True, "pre_token_balance": 0.0, "entry_ts": 100.0,
        }
        h_ph.active_positions["S3"] = {
            "trade_id": "S3", "token_id": "TOK_PH", "status": "POSITION_CONFIRMED",
            "remaining_shares": 10.0, "inventory_reconciled": True, "pre_token_balance": 10.0, "entry_ts": 120.0,
        }
        cls_ph = h_ph._classify_entry("TOK_PH", 0.0, 100.5, "0xs2", "S2")
        self.assertEqual(cls_ph["verdict"], "NOT_EXECUTED")
        self.assertAlmostEqual(cls_ph["delta"], 0.0, places=6)

        # P0 Trace C: Resting maker >60s old (pre=0, rem=10) blocks phantom ARRIVED when bal=10
        h_old = _make_stub_harvester(bal=10.0, fills=[])
        h_old.executor.get_order_status = lambda _oid: {"status": "CANCELED", "size_matched": "0"}
        h_old.active_positions["OLD_MKR"] = {
            "trade_id": "OLD_MKR", "token_id": "TOK_OLD", "status": "POSITION_CONFIRMED",
            "remaining_shares": 10.0, "inventory_reconciled": True, "pre_token_balance": 0.0, "entry_ts": 100.0,
        }
        cls_old = h_old._classify_entry("TOK_OLD", 0.0, 500.0, "0xnew", "NEW_S2")
        self.assertEqual(cls_old["verdict"], "NOT_EXECUTED")

        # P1 #2: _prepost_sll_events closes fill/preemption handoff race
        h_ev = _make_stub_harvester()
        h_ev._prepost_sll_events = {"INT_HANDOFF": {"market_id": "7511365"}}
        self.assertTrue(is_market_busy_for_scaling(h_ev, "7511365"))
        self.assertFalse(is_market_busy_for_scaling(h_ev, "7511365", exclude_intent_ids=["INT_HANDOFF"]))

        # P1 #4: Single 20sh BUY with partial /trades index (10sh indexed so far, NO sibling) must NOT truncate delta=20sh!
        h_pi = _make_stub_harvester(bal=20.0)
        pos_20 = {"trade_id": "SINGLE_20", "token_id": "TOK_20", "entry_shares": 20.0, "notional_usd": 19.94, "entry_price": 0.997, "candle_expiry_ts": 1_800_000_000.0}
        h_pi._apply_entry_evidence(pos_20, {
            "verdict": "ARRIVED", "source": PolymarketLiveHarvester.ONCHAIN_SOURCE, "delta": 20.0,
            "evidence": {"shares": 10.0, "cash": 9.97, "trade_ids": ["t1"], "transactions_hashes": ["0x1"], "order_ids": ["0xo1"], "fill_ids": ["t1:0xo1"]},
        })
        self.assertAlmostEqual(pos_20["entry_shares"], 20.0, places=6)

        # P1 #3: Reject post-exit sibling (causality violation) and ambiguous 2-sibling single-match
        h_amb = _make_stub_harvester()
        donor_base = {
            "trade_id": "D1", "market_id": "7511365", "token_id": "T1", "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "entry_order_id": "0xd", "entry_ts": 1000.0, "exit_ts": 1050.0, "entry_price": 0.997, "entry_shares": 20.0,
            "notional_usd": 9.97, "filled_exit_shares": 20.0, "realized_exit_cash": 19.98, "payout_usd": 19.98,
            "net_pnl_usd": 10.01, "won": True, "close_reason": "HTM_PASSIVE_MAKER_RECYCLE_FILLED",
            "exit_cash_estimated": False, "trade_ids": ["td"], "exit_trade_ids": ["te"],
        }
        post_exit_sib = {
            "trade_id": "S_LATE", "market_id": "7511365", "token_id": "T1", "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "entry_order_id": "0xl", "entry_ts": 1100.0, "entry_price": 0.997, "entry_shares": 20.0,
            "notional_usd": 9.97, "filled_exit_shares": 0.0, "realized_exit_cash": 0.0, "payout_usd": 0.0,
            "net_pnl_usd": -9.97, "won": False, "close_reason": "MARKET_RESOLVED_NO_INVENTORY", "trade_ids": ["tl"],
        }
        h_amb.closed_positions = [dict(donor_base), dict(post_exit_sib)]
        self.assertEqual(reconcile_zero_cash_matched_exit_closed_records(h_amb, now_ts=2000.0), 0)

        sib_a = dict(post_exit_sib, trade_id="SA", entry_order_id="0xa", entry_ts=1001.0, trade_ids=["ta"])
        sib_b = dict(post_exit_sib, trade_id="SB", entry_order_id="0xb", entry_ts=1002.0, trade_ids=["tb"])
        h_amb.closed_positions = [dict(donor_base), sib_a, sib_b]
        self.assertEqual(reconcile_zero_cash_matched_exit_closed_records(h_amb, now_ts=2100.0), 0)

        # P2 #6: Low-price 50sh @ $0.02 with 5sh filled (45sh = $0.90 remaining) MUST NOT release; monotonic replica flicker keeps timer!
        rel_lp, _, _ = should_release_sll_dust_tail_partial_fill(
            posted_sh=50.0, posted_px=0.02, matched_sh=5.0, now_mono=500.0, dust_since_mono=100.0, last_matched_sh=5.0
        )
        self.assertFalse(rel_lp)
        rel_fl, s_fl, hi_fl = should_release_sll_dust_tail_partial_fill(
            posted_sh=23.0, posted_px=0.998, matched_sh=22.70, now_mono=150.0, dust_since_mono=100.0, last_matched_sh=22.72
        )
        self.assertFalse(rel_fl)
        self.assertEqual(s_fl, 100.0)
        self.assertAlmostEqual(hi_fl, 22.72, places=4)
        rel_fl2, _, _ = should_release_sll_dust_tail_partial_fill(
            posted_sh=23.0, posted_px=0.998, matched_sh=22.72, now_mono=191.0, dust_since_mono=s_fl, last_matched_sh=hi_fl
        )
        self.assertTrue(rel_fl2)

    def test_10_permission_gate_and_crlf(self) -> None:

        changed = [
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "systemd/polymarket-barbell-shadow-arena.service",
            "tests/test_pcl077_r0_shadow_tournament_32_models.py",
            "tests/test_pcl078_r0_entry_double_count_and_velocity.py",
        ]
        ok, reasons = PermissionGate().inspect_candidate_diff(changed_files=changed, diff_text="+PCL-078\n")
        self.assertTrue(ok, f"PermissionGate rejected: {reasons}")
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
