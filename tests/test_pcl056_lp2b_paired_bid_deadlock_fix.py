"""PCL-056 regression tests: LP_2B paired-bid PENDING_ENTRY_INTENTS deadlock fix & B2 live pause."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import types
import unittest
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
import tests  # noqa: E402, F401

from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    manage_v8_lp_2b_post_clinch_tail_lock,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_stub_harvester(*, active_positions=None, pending_entry_intents=None, rb_cfg=None, executor=None):
    h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
    h.dry_run = False
    h.hold_to_maturity = True
    h.active_positions = dict(active_positions or {})
    h.pending_entry_intents = dict(pending_entry_intents or {})
    h._riskless_boxes_cfg = dict(rb_cfg or {})
    h._inflight_maker_anchor_keys = set()
    h._inflight_phase3a_maker_ids = set()
    h._inflight_directional_entry_ids = set()
    h.risk_halt = False
    h.global_halt_reasons = []
    h.executor = executor
    h.save_state = mock.MagicMock()
    h.live_bankroll = 192.53
    h.total_account_equity = 192.53
    h.closed_positions = []
    return h


class TestPcl056Lp2bDeadlockAndB2Pause(unittest.TestCase):
    def test_01_active_supervised_lp2b_paired_bid_does_not_trip_global_halt(self) -> None:
        now_f = time.time()
        h = _make_stub_harvester(
            active_positions={
                "LOCK1_LIVE_SPY_1796418000_80971": {
                    "trade_id": "LOCK1_LIVE_SPY_1796418000_80971",
                    "token_id": "tok_spy_no",
                    "remaining_shares": 10.0,
                    "status": "FILLED",
                    "exit_order_status": "DETERMINISTIC_TERMINAL_HOLD",
                }
            },
            pending_entry_intents={
                "LP2B_PB_LOCK1_LIVE_SPY_1796418000_80971": {
                    "trade_id": "LP2B_PB_LOCK1_LIVE_SPY_1796418000_80971",
                    "parent_trade_id": "LOCK1_LIVE_SPY_1796418000_80971",
                    "sleeve": "LP_2B_POST_CLINCH_TAIL_LOCK",
                    "box_type": "LP_2B_PAIRED_BID",
                    "token_id": "tok_spy_no",
                    "order_id": "0x552afd",
                    "entry_order_id": "0x552afd",
                    "entry_ts": now_f - 10.0,
                    "heartbeat_ts": now_f - 10.0,
                    "live_maker_anchor_inflight": True,
                }
            },
            rb_cfg={
                "enable_v8_lp_2b_post_clinch_tail_lock": True,
                "v8_lp_2b_enable_paired_bid_for_qmin": True,
            },
        )
        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt",
            return_value=[],
        ), mock.patch(
            "src.polymarket_research.market_math_and_ticks.is_scheduled_polymarket_maintenance_window",
            return_value=(False, ""),
        ):
            reasons = h._global_halt_reasons()
        self.assertEqual(reasons, [])

        # Once the parent closes (or paired bids are disabled), it is flagged for reconciliation
        h.active_positions.clear()
        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt",
            return_value=[],
        ), mock.patch(
            "src.polymarket_research.market_math_and_ticks.is_scheduled_polymarket_maintenance_window",
            return_value=(False, ""),
        ):
            reasons_orphan = h._global_halt_reasons()
        self.assertIn("PENDING_ENTRY_INTENTS:LP2B_PB_LOCK1_LIVE_SPY_1796418000_80971", reasons_orphan)

    def test_02_startup_reconciliation_clears_orphaned_lp2b_pb_intent_and_unhalts(self) -> None:
        zombie_intent = {
            "trade_id": "LP2B_PB_LOCK1_LIVE_SPY_1796418000_80971",
            "parent_trade_id": "LOCK1_LIVE_SPY_1796418000_80971",
            "sleeve": "LP_2B_POST_CLINCH_TAIL_LOCK",
            "box_type": "LP_2B_PAIRED_BID",
            "market_id": "7580971",
            "condition_id": "0xaeb67c",
            "token_id": "tok_spy_no",
            "target_token": "NO",
            "order_id": "0x552afd",
            "entry_order_id": "0x552afd",
            "bid_px": 0.99,
            "posted_shares": 20.0,
            "reserved_usd": 19.8,
            "notional_usd": 19.8,
            "live_maker_anchor_inflight": True,
            "entry_ts": 1796418387.5747805,
            "heartbeat_ts": 1796418387.5747805,
        }
        seen_classify_args = []

        fake_ex = types.SimpleNamespace(
            is_authenticated=True,
            reservations_trusted=True,
            get_collateral_balance=lambda: 192.53,
            get_open_orders=lambda strict=True: [],
            get_order_status=lambda oid: {"id": oid, "status": "CANCELED", "size_matched": "0"},
            rebuild_reservations_from_exchange=mock.MagicMock(),
            reservation_records={},
        )
        h = _make_stub_harvester(
            active_positions={},
            pending_entry_intents={"LP2B_PB_LOCK1_LIVE_SPY_1796418000_80971": dict(zombie_intent)},
            rb_cfg={
                "enable_v8_lp_2b_post_clinch_tail_lock": True,
                "v8_lp_2b_enable_paired_bid_for_qmin": False,
            },
            executor=fake_ex,
        )
        h.risk_halt = True
        h.global_halt_reasons = ["PENDING_ENTRY_INTENTS:LP2B_PB_LOCK1_LIVE_SPY_1796418000_80971"]
        h._strict_open_orders = lambda: []

        def _fake_classify(token_id, pre_bal, submitted_ts, entry_order_id, exclude_tid, **_kw):
            seen_classify_args.append((token_id, pre_bal, submitted_ts, entry_order_id, exclude_tid))
            return {"verdict": "NOT_EXECUTED", "proof": "TERMINAL_ZERO_FILL_ORDER_STATUS", "balance": 0.0, "source": "POLYGON_ONCHAIN_ERC1155"}

        h._classify_entry = _fake_classify
        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt",
            return_value=[],
        ), mock.patch(
            "src.polymarket_research.market_math_and_ticks.is_scheduled_polymarket_maintenance_window",
            return_value=(False, ""),
        ):
            h.reconcile_with_exchange()

        self.assertEqual(len(seen_classify_args), 1)
        tok, pre_b, sub_ts, oid, ex_tid = seen_classify_args[0]
        self.assertEqual(tok, "tok_spy_no")
        self.assertEqual(pre_b, 0.0)
        # Must use entry_ts fallback, NOT time.time()!
        self.assertAlmostEqual(sub_ts, 1796418387.5747805, places=3)
        self.assertEqual(oid, "0x552afd")
        self.assertEqual(h.pending_entry_intents, {})
        self.assertFalse(h.risk_halt)
        self.assertEqual(h.global_halt_reasons, [])

    def test_03_recover_pending_intent_credits_parent_shares_in_pre_bal_when_parent_still_open(self) -> None:
        parent_tid = "LOCK1_LIVE_SPY_1796418000_80971"
        pb_tid = f"LP2B_PB_{parent_tid}"
        h = _make_stub_harvester(
            active_positions={
                parent_tid: {
                    "trade_id": parent_tid,
                    "token_id": "tok_spy_no",
                    "remaining_shares": 10.0,
                    "lp2b_paired_bid_order_id": "0x552afd",
                }
            },
            pending_entry_intents={
                pb_tid: {
                    "trade_id": pb_tid,
                    "parent_trade_id": parent_tid,
                    "sleeve": "LP_2B_POST_CLINCH_TAIL_LOCK",
                    "box_type": "LP_2B_PAIRED_BID",
                    "token_id": "tok_spy_no",
                    "order_id": "0x552afd",
                    "entry_order_id": "0x552afd",
                    "entry_ts": 1796418387.5747805,
                }
            },
            rb_cfg={
                "enable_v8_lp_2b_post_clinch_tail_lock": True,
                "v8_lp_2b_enable_paired_bid_for_qmin": False,
            },
        )
        captured_pre_bal = []

        def _fake_classify(token_id, pre_bal, submitted_ts, entry_order_id, exclude_tid, **_kw):
            captured_pre_bal.append(pre_bal)
            return {"verdict": "NOT_EXECUTED", "proof": "RESTING_ENTRY_CANCELED_ZERO_FILL"}

        h._classify_entry = _fake_classify
        res = manage_v8_lp_2b_post_clinch_tail_lock(h, now_ts=1796418450.0)
        self.assertTrue(res["enabled"])
        self.assertEqual(captured_pre_bal, [10.0])
        self.assertEqual(h.pending_entry_intents, {})
        self.assertNotIn("lp2b_paired_bid_order_id", h.active_positions[parent_tid])

    def test_04_manage_lp2b_sweeps_orphan_even_when_active_positions_empty(self) -> None:
        pb_tid = "LP2B_PB_LOCK1_LIVE_SPY_1796418000_80971"
        h = _make_stub_harvester(
            active_positions={},
            pending_entry_intents={
                pb_tid: {
                    "trade_id": pb_tid,
                    "parent_trade_id": "LOCK1_LIVE_SPY_1796418000_80971",
                    "sleeve": "LP_2B_POST_CLINCH_TAIL_LOCK",
                    "box_type": "LP_2B_PAIRED_BID",
                    "token_id": "tok_spy_no",
                    "order_id": "0x552afd",
                    "entry_ts": 1796418387.5747805,
                }
            },
            rb_cfg={
                "enable_v8_lp_2b_post_clinch_tail_lock": False,
                "v8_lp_2b_enable_paired_bid_for_qmin": False,
            },
        )
        h._classify_entry = lambda *_a, **_kw: {"verdict": "NOT_EXECUTED", "proof": "TERMINAL_ZERO_FILL_ORDER_STATUS"}
        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt",
            return_value=[],
        ), mock.patch(
            "src.polymarket_research.market_math_and_ticks.is_scheduled_polymarket_maintenance_window",
            return_value=(False, ""),
        ):
            res = manage_v8_lp_2b_post_clinch_tail_lock(h, now_ts=1796418500.0)
        self.assertFalse(res["enabled"])
        self.assertEqual(h.pending_entry_intents, {})

    def test_05_live_config_pauses_b2_and_disables_lp2b_paired_bid(self) -> None:
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertIn("B2_BARRIER_NO_LOCK", rb["paused_riskless_sleeves"])
        self.assertFalse(bool(rb["v8_lp_2b_enable_paired_bid_for_qmin"]))
        self.assertTrue(bool(rb["enable_v8_lp_2b_post_clinch_tail_lock"]))
        self.assertNotIn("SP2_NBA_ENDGAME_LOCK", rb["paused_riskless_sleeves"])


if __name__ == "__main__":
    unittest.main()
