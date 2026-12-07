#!/usr/bin/env python3
"""
Milestone 2 Regression & Adversarial Test Suite (`tests/test_m2_early_tp_s2nr3_and_r0_fixes.py`):
  1. BUG-2:
     - Early-TP 1s boundary post/cancel thrash fix (`CONVERGED_PROFIT_TAKE` at `live_bid == ep + 0.02`
       stays resting unless `live_bid < ep + 0.01`; deterministic `T3E` buffer preserved).
     - Post-cancel cooldown on boundary/ask-drift cancels (`:1946-1951`) blocks rapid re-post thrash
       and is cleanly removed when the position closes.
     - `NEG_EV_SALVAGE_MAKER` / `NEG_EV_SALVAGE_MAKER_PARTIAL` attribution preserved across ALL 6
       close / partial-fill / settlement paths (`1726, 1739, 1872, 1902, 1980, 1990`).
  2. BUG-3:
     - `riskless_machine_gun_engine.py:2290` `id` fallback + `FAK_DELAYED_PENDING` (not `RESTING_TP_MAKER`),
       Phase 1.5 preserves it without TP cancel, refreshes `best_bid`, and closes ONLY via fail-closed
       `MATCHED`/`FILLED` or explicit numeric `ERC-1155 <= 0.05` past grace window (never on `None`/exception),
       even when `enable_s2_negrisk_presplit_yes_live = False`.
  3. BUG-7:
     - `collect_all_tracked_order_ids()` keeps protecting `entry_order_id`s, while
       `UnifiedExecutionCoordinator.build_oversight_snapshot()` counts active/unfilled orders only.
  4. R0 Funnel & Convert Precision:
     - `execute_negrisk_subset_convert_arb_impl` `no_legs` (`0.0001`-tick / `sh=6,7,9` + `sc % 25 == 0`)
       AND `yes_sells` (`is_verified_m1` & `yes_sells` CLOB 4-dec `takerAmount` / 2-dec `makerAmount` quantization).
     - `polymarket_live_harvester.py` `BOND1` `#1`-ranked queue preservation, stale intent / event-cap
       cleanup (`MAX_EVENT_NOTIONAL_CAP_REACHED`), and `SP3` / `CAL1` / `COND1` non-`D1` depth & TTE handling.
"""
from __future__ import annotations

import asyncio
import json
import math
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.polymarket_research.execution_control_plane import (
    UnifiedExecutionCoordinator,
    collect_all_tracked_order_ids,
)
from src.polymarket_research.graduated_tournament_live_executor import (
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import (
    PolymarketLiveHarvester,
)
from src.polymarket_research.riskless_machine_gun_engine import (
    execute_negrisk_subset_convert_arb_impl,
    quantize_negrisk_convert_fok_buy_legs,
    quantize_negrisk_convert_fok_sell_leg,
)


def _mk_m2_harv(*, now_ts: float, dry_run: bool = True, bankroll: float = 200.0, rb_override: dict | None = None):
    disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
    if rb_override:
        disk_cfg["riskless_boxes"].update(rb_override)
    merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)

    class _StubEx:
        def __init__(self) -> None:
            self.dry_run = dry_run
            self.auth_mode = "DRY_RUN" if dry_run else "AUTHENTICATED_L2"
            self.exit_posts: list = []
            self.canceled: list = []
            self.released: list = []
            self.order_statuses: dict = {}
            self.fill_summaries: dict = {}
            self.cancel_results: dict = {}
            self.erc_bals: dict = {}

        def get_collateral_balance(self, **kw):
            return bankroll

        def post_maker_exit_order(self, **kw):
            self.exit_posts.append(dict(kw))
            oid = f"OID_TP_{len(self.exit_posts)}"
            self.order_statuses[oid] = {"status": "LIVE", "matched": 0.0}
            return {"success": True, "orderID": oid, "price": kw.get("price"), "size": kw.get("size")}

        def get_order_status(self, oid):
            return dict(self.order_statuses.get(oid, {"status": "LIVE", "matched": 0.0}))

        def get_order_fill_summary(self, oid, tok=""):
            return dict(self.fill_summaries.get(oid, {}))

        def cancel_order(self, oid, **kw):
            self.canceled.append(oid)
            return dict(self.cancel_results.get(oid, {"is_canceled": True, "matched": 0.0}))

        def release_inventory(self, *, reservation_id: str = "", **kw):
            self.released.append(reservation_id)

        def get_onchain_erc1155_balance(self, tok):
            return self.erc_bals.get(str(tok))

    ex = _StubEx()
    harv = types.SimpleNamespace(
        dry_run=dry_run,
        executor=ex,
        holistic_config=merged,
        _riskless_boxes_cfg=dict(merged["riskless_boxes"]),
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        total_account_equity=bankroll,
        reconciled_nav_usd=bankroll,
        risk_halt=False,
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        closed_positions_history=[],
        _grad_tourn_open_positions={},
        _grad_tourn_active_quotes={},
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_last_state_save_ts=now_ts,
        _ws_books={},
        _books_by_token={},
        _save_state=lambda: None,
        save_state=lambda: None,
    )
    return harv, ex


class TestM2EarlyTPS2NR3AndR0Fixes(unittest.TestCase):
    def test_01_bug2_early_tp_boundary_hysteresis_and_post_cancel_cooldown_cleanup(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fair_probs.json"
            # Live p_curr = 0.43 -> CONVERGED_PROFIT_TAKE fires at live_bid == ep + 0.02 (0.42 == 0.40 + 0.02)
            fp.write_text(
                json.dumps({"ts": now_f, "markets": {"M_BND": {"p_yes": 0.43, "ts": now_f}}}),
                encoding="utf-8",
            )
            harv, ex = _mk_m2_harv(now_ts=now_f, bankroll=200.0)
            harv._grad_tourn_open_positions["M_BND"] = {
                "slot_id": "GTRN_M_BND_1",
                "market_id": "M_BND",
                "condition_id": "CID_BND",
                "event_id": "EV_BND",
                "source": "BARBELL",
                "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
                "side": "YES",
                "token_id": "TOK_BND",
                "neg_risk": False,
                "shares": 20.0,
                "entry_px": 0.40,
                "cost_usd": 8.0,
                "p_side_model": 0.45,
                "entry_ts": now_f - 100.0,
                "end_ts": now_f + 3600.0 * 4.0,
                "_override_tp_book": {
                    "bids": [{"price": "0.42", "size": "100"}],
                    "asks": [{"price": "0.44", "size": "100"}],
                    "_ws_ts": now_f,
                },
            }

            # Cycle 1: posts CONVERGED_PROFIT_TAKE @ 0.43
            r1 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None)
            self.assertEqual([a["action"] for a in r1["actions"]], ["EARLY_TP_MAKER_POSTED"])
            self.assertEqual(r1["actions"][0]["reason"], "CONVERGED_PROFIT_TAKE")
            self.assertEqual(len(ex.exit_posts), 1)
            oid_1 = harv._grad_tourn_open_positions["M_BND"]["exit_order_id"]

            # Cycle 2 (0.7s later at exact boundary live_bid == 0.42 == ep + 0.02): MUST NOT cancel/thrash!
            harv._grad_tourn_open_positions["M_BND"]["_override_tp_book"]["_ws_ts"] = now_f + 0.7
            r2 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 0.7, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None)
            self.assertEqual(ex.canceled, [])
            self.assertEqual(r2["actions"], [])
            self.assertEqual(harv._grad_tourn_open_positions["M_BND"]["exit_order_id"], oid_1)

            # Cycle 3 (live_bid = 0.41 == ep + 0.01): STILL keeps (strict < ep + 0.01 required!)
            harv._grad_tourn_open_positions["M_BND"]["_override_tp_book"] = {
                "bids": [{"price": "0.41", "size": "100"}],
                "asks": [{"price": "0.44", "size": "100"}],
                "_ws_ts": now_f + 1.4,
            }
            r3 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 1.4, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None)
            self.assertEqual(ex.canceled, [])
            self.assertEqual(r3["actions"], [])

            # Cycle 4 (live_bid drops to 0.409 < ep + 0.01): cancels AND sets post-cancel cooldown!
            harv._grad_tourn_open_positions["M_BND"]["_override_tp_book"] = {
                "bids": [{"price": "0.409", "size": "100"}],
                "asks": [{"price": "0.44", "size": "100"}],
                "_ws_ts": now_f + 2.0,
            }
            r4 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 2.0, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None)
            self.assertEqual([a["action"] for a in r4["actions"]], ["EARLY_TP_MAKER_CANCELED"])
            self.assertEqual(ex.canceled, [oid_1])
            self.assertIn("M_BND", harv._grad_tourn_tp_cancel_cd)

            # Cycle 5 (1s later inside cooldown, even if bid bounces back to 0.42): cooldown prevents 1s thrash!
            harv._grad_tourn_open_positions["M_BND"]["_override_tp_book"] = {
                "bids": [{"price": "0.42", "size": "100"}],
                "asks": [{"price": "0.44", "size": "100"}],
                "_ws_ts": now_f + 3.0,
            }
            fp.write_text(
                json.dumps({"ts": now_f + 3.0, "markets": {"M_BND": {"p_yes": 0.43, "ts": now_f + 3.0}}}),
                encoding="utf-8",
            )
            r5 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 3.0, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None)
            self.assertEqual(r5["actions"], [])
            self.assertEqual(len(ex.exit_posts), 1)

            # When position settles/closes, cooldown entry MUST be cleanly popped!
            r_settle = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_f + 5.0,
                signals_override=[],
                meta_fetcher=lambda _mid: {"closed": True, "outcomes": '["Yes", "No"]', "outcomePrices": '["1.0", "0.0"]'},
            )
            self.assertEqual([a["action"] for a in r_settle["actions"]], ["SETTLED_WIN"])
            self.assertNotIn("M_BND", harv._grad_tourn_tp_cancel_cd)

    def test_02_bug2_neg_ev_salvage_maker_attribution_all_6_paths(self) -> None:
        now_f = 1_800_000_000.0

        def _mk_salvage_pos(mid: str, oid: str) -> dict:
            return {
                "slot_id": f"GTRN_{mid}_1",
                "market_id": mid,
                "condition_id": f"CID_{mid}",
                "event_id": f"EV_{mid}",
                "source": "BARBELL",
                "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
                "side": "YES",
                "token_id": f"TOK_{mid}",
                "neg_risk": False,
                "shares": 20.0,
                "entry_px": 0.40,
                "cost_usd": 8.0,
                "end_ts": now_f + 7200.0,
                "exit_order_id": oid,
                "exit_order_status": "RESTING_TP_MAKER",
                "target_exit_price": 0.35,
                "tp_trigger_bid": 0.34,
                "tp_posted_ts": now_f - 10.0,
                "tp_reason": "NEG_EV_SALVAGE_MAKER",
                "_override_tp_book": {
                    "bids": [{"price": "0.34", "size": "100"}],
                    "asks": [{"price": "0.35", "size": "100"}],
                    "_ws_ts": now_f,
                },
            }

        # Path 3 (1872): Phase 1.5 full fill
        h3, ex3 = _mk_m2_harv(now_ts=now_f, bankroll=100.0)
        h3._grad_tourn_open_positions["M3"] = _mk_salvage_pos("M3", "OID_3")
        ex3.order_statuses["OID_3"] = {"status": "MATCHED", "matched": 20.0}
        r3 = step_v14_graduated_tournament_orchestrator(h3, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None)
        self.assertEqual([a["action"] for a in r3["actions"]], ["NEG_EV_SALVAGE_MAKER"])
        self.assertEqual(h3.closed_positions[0]["close_reason"], "GRAD_TOURN:NEG_EV_SALVAGE_MAKER")

        # Path 4 (1902): Phase 1.5 live incremental partial fill
        h4, ex4 = _mk_m2_harv(now_ts=now_f, bankroll=100.0)
        h4._grad_tourn_open_positions["M4"] = _mk_salvage_pos("M4", "OID_4")
        ex4.order_statuses["OID_4"] = {"status": "LIVE", "matched": 6.0}
        r4 = step_v14_graduated_tournament_orchestrator(h4, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None)
        self.assertEqual([a["action"] for a in r4["actions"]], ["NEG_EV_SALVAGE_MAKER_PARTIAL"])
        self.assertEqual(h4.closed_positions[0]["close_reason"], "GRAD_TOURN:NEG_EV_SALVAGE_MAKER_PARTIAL")

        # Path 5 (1980): Phase 1.5 cancel + full race fill (ask drift triggers cancel)
        h5, ex5 = _mk_m2_harv(now_ts=now_f, bankroll=100.0)
        p5 = _mk_salvage_pos("M5", "OID_5")
        p5["_override_tp_book"]["asks"] = [{"price": "0.33", "size": "100"}]
        h5._grad_tourn_open_positions["M5"] = p5
        ex5.order_statuses["OID_5"] = {"status": "LIVE", "matched": 0.0}
        ex5.cancel_results["OID_5"] = {"is_canceled": True, "matched": 20.0}
        r5 = step_v14_graduated_tournament_orchestrator(h5, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None)
        self.assertEqual([a["action"] for a in r5["actions"]], ["NEG_EV_SALVAGE_MAKER"])
        self.assertEqual(h5.closed_positions[0]["close_reason"], "GRAD_TOURN:NEG_EV_SALVAGE_MAKER")

        # Path 6 (1990): Phase 1.5 cancel + partial race fill
        h6, ex6 = _mk_m2_harv(now_ts=now_f, bankroll=100.0)
        p6 = _mk_salvage_pos("M6", "OID_6")
        p6["_override_tp_book"]["asks"] = [{"price": "0.33", "size": "100"}]
        h6._grad_tourn_open_positions["M6"] = p6
        ex6.order_statuses["OID_6"] = {"status": "LIVE", "matched": 0.0}
        ex6.cancel_results["OID_6"] = {"is_canceled": True, "matched": 5.0}
        r6 = step_v14_graduated_tournament_orchestrator(h6, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None)
        self.assertEqual([a["action"] for a in r6["actions"]], ["NEG_EV_SALVAGE_MAKER_PARTIAL"])
        self.assertEqual(h6.closed_positions[0]["close_reason"], "GRAD_TOURN:NEG_EV_SALVAGE_MAKER_PARTIAL")

        # Path 1 (1726): Phase 1 settlement pre-cancel full race fill
        h1, ex1 = _mk_m2_harv(now_ts=now_f, bankroll=100.0)
        h1._grad_tourn_open_positions["M1"] = _mk_salvage_pos("M1", "OID_1")
        ex1.cancel_results["OID_1"] = {"is_canceled": True, "matched": 20.0}
        r1 = step_v14_graduated_tournament_orchestrator(
            h1, now_ts=now_f, signals_override=[],
            meta_fetcher=lambda _m: {"closed": True, "outcomes": '["Yes", "No"]', "outcomePrices": '["0.0", "1.0"]'},
        )
        self.assertEqual([a["action"] for a in r1["actions"]], ["NEG_EV_SALVAGE_MAKER"])
        self.assertEqual(h1.closed_positions[0]["close_reason"], "GRAD_TOURN:NEG_EV_SALVAGE_MAKER")

        # Path 2 (1739): Phase 1 settlement pre-cancel partial race fill
        h2, ex2 = _mk_m2_harv(now_ts=now_f, bankroll=100.0)
        h2._grad_tourn_open_positions["M2"] = _mk_salvage_pos("M2", "OID_2")
        ex2.cancel_results["OID_2"] = {"is_canceled": True, "matched": 5.0}
        r2 = step_v14_graduated_tournament_orchestrator(
            h2, now_ts=now_f, signals_override=[],
            meta_fetcher=lambda _m: {"closed": True, "outcomes": '["Yes", "No"]', "outcomePrices": '["0.0", "1.0"]'},
        )
        self.assertEqual(h2.closed_positions[0]["close_reason"], "GRAD_TOURN:NEG_EV_SALVAGE_MAKER_PARTIAL")
        self.assertEqual(r2["actions"][0]["action"], "SETTLED_LOSS")

    def test_03_bug3_s2nr3_fail_closed_reconciliation_and_matched_close(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_m2_harv(
            now_ts=now_f,
            dry_run=False,
            bankroll=120.0,
            rb_override={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": False},
        )
        # Hydrate via active_positions (as happens on restart with enable_s2_negrisk_presplit_yes_live=False)
        harv.active_positions["GTRN_S2NR3_7417648_1796562291"] = {
            "slot_id": "GTRN_S2NR3_7417648_1796562291",
            "market_id": "7417648",
            "condition_id": "0x" + "a" * 64,
            "event_id": "1472957",
            "source": "BARBELL",
            "track_id": "S2_NEGRISK_PRESPLIT_YES",
            "live_sleeve": "S2_NEGRISK_PRESPLIT_YES",
            "box_type": "GRADUATED_TOURNAMENT",
            "side": "YES",
            "token_id": str(10**25 + 2),
            "neg_risk": True,
            "shares": 15.0,
            "entry_px": 0.171,
            "cost_usd": 2.565,
            "target_exit_price": 0.18,
            "exit_order_id": "OID_S2_FAK_2",
            "exit_order_status": "FAK_DELAYED_PENDING",
            "entry_ts": now_f - 2.0,
            "end_ts": now_f + 3600.0,
            "_override_tp_book": {"bids": [{"price": "0.18", "size": "50"}], "asks": [{"price": "0.20", "size": "50"}], "_ws_ts": now_f},
        }
        # Within grace window (2s < 5s) + ERC-1155 raises -> MUST fail closed!
        ex.get_onchain_erc1155_balance = lambda tid: (_ for _ in ()).throw(RuntimeError("RPC timeout"))
        r_grace = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None
        )
        self.assertEqual(r_grace["open_positions"], 1)
        self.assertEqual(ex.canceled, [])

        # Order transitions to MATCHED -> closes cleanly and syncs collateral!
        ex.order_statuses["OID_S2_FAK_2"] = {"status": "MATCHED", "size_matched": "15.0", "taking_amount": "2.70"}
        r_m = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f + 3.0, signals_override=[], meta_fetcher=lambda _m: None
        )
        self.assertEqual(r_m["open_positions"], 0)
        self.assertEqual([a["action"] for a in r_m["actions"]], ["S2_NR3_DELAYED_FAK_FILLED"])
        self.assertAlmostEqual(harv.live_bankroll, 120.0 + 2.70, places=3)

    def test_04_bug7_control_plane_active_vs_orphan_shielded_oids(self) -> None:
        harv = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=180.0,
            live_bankroll=180.0,
            total_account_equity=210.0,
            reconciled_nav_usd=210.0,
            active_positions={
                f"P_{i}": {
                    "market_id": f"m_{i}",
                    "token_id": f"t_{i}",
                    "sleeve": "BARBELL_T4B_CONVEXITY_RV",
                    "box_type": "GRADUATED_TOURNAMENT",
                    "entry_order_id": f"oid_entry_{i}",
                    "notional_usd": 5.0,
                }
                for i in range(12)
            },
            pending_entry_intents={},
            _grad_tourn_open_positions={
                f"m_{i}": {"market_id": f"m_{i}", "token_id": f"t_{i}", "entry_order_id": f"oid_entry_{i}"}
                for i in range(12)
            },
            _grad_tourn_active_quotes={},
        )
        tracked = collect_all_tracked_order_ids(harv)
        self.assertEqual(len(tracked), 12)
        cp = UnifiedExecutionCoordinator(harv)
        snap = cp.build_oversight_snapshot(rb_cfg={}, now_ts=1_800_000_000.0)
        self.assertEqual(snap["tracked_order_ids_count"], 0)
        self.assertEqual(snap["tracked_order_ids_by_engine"], {})
        self.assertEqual(snap["orphan_shielded_order_ids_count"], 12)

    def test_05_r0_nr2_no_legs_and_yes_sells_clob_precision(self) -> None:
        # 1. no_legs 0.0001-tick fallback quantization (sh=7, px=0.9805 + 0.0020)
        legs_4d = [
            {"token_id": "n0", "market_id": "m0", "condition_id": "c0", "question_index": 0, "label": "N0", "px": 0.9805, "tick_size": 0.0001, "fee_rate": 0.0, "fee_exponent": 1.0, "fee_ps": 0.0, "share_haircut": 0.0, "gross_shares_req": 7.0},
            {"token_id": "n1", "market_id": "m1", "condition_id": "c1", "question_index": 1, "label": "N1", "px": 0.0020, "tick_size": 0.0001, "fee_rate": 0.0, "fee_exponent": 1.0, "fee_ps": 0.0, "share_haircut": 0.0, "gross_shares_req": 7.0},
        ]
        sh_q, q_legs, _, err_q = quantize_negrisk_convert_fok_buy_legs(legs_4d, 7.0, 0.990)
        self.assertIsNone(err_q)
        self.assertGreaterEqual(sh_q, 5.0)
        for lg in q_legs:
            sc = int(round(lg["gross_shares_req"] * 100.0))
            p1e4 = int(round(lg["px"] * 10000.0))
            self.assertEqual(sc % 25, 0)
            self.assertEqual((sc * p1e4) % 10000, 0)

        # 2. yes_sells 2-decimal makerAmount + <=4-decimal takerAmount quantization
        sz_s1 = quantize_negrisk_convert_fok_sell_leg(11.83, 0.9855)
        self.assertGreaterEqual(sz_s1, 5.0)
        self.assertEqual((int(round(sz_s1 * 100.0)) * 9855) % 100, 0)
        self.assertEqual(int(math.floor(sz_s1 * 100.0)), int(round(sz_s1 * 100.0)))

        sz_s2 = quantize_negrisk_convert_fok_sell_leg(11.83, 0.985)
        self.assertGreaterEqual(sz_s2, 5.0)
        self.assertEqual((int(round(sz_s2 * 100.0)) * 9850) % 100, 0)

        # 3. End-to-end execute_negrisk_subset_convert_arb_impl passes quantized yes_sell size to execute_unwind_order
        unwind_calls: list = []

        class _FakeExec:
            dry_run = False
            is_authenticated = True
            auth_mode = "LIVE"
            signature_type = 1
            client = types.SimpleNamespace(
                create_order=lambda *a, **kw: {},
                post_order=lambda *a, **kw: {},
            )

            def quantize_order_price(self, px, tok, rounding=None):
                return round(float(px), 3)

            def get_token_tick_size(self, tok, price_hint=None):
                return "0.001"

            def get_token_neg_risk(self, tok, nr=True):
                return True

            def _extract_fok_matched_shares(self, rx, gross):
                return float(rx.get("matched", 0.0))

            def attempt_negrisk_convert_positions(self, *a, **kw):
                return {"success": True, "tx_hash": "0xconv"}

            def execute_unwind_order(self, tok, *, size, side, min_price, neg_risk=True):
                unwind_calls.append((tok, size, min_price))
                return {"success": True, "matched_size": size, "price": min_price, "fee_usd": 0.0}

        with mock.patch(
            "src.polymarket_research.riskless_machine_gun_engine.batch_post_fok_orders",
            return_value=[
                ({"orderID": "O1", "matched": 11.83}, None),
                ({"orderID": "O2", "matched": 11.83}, None),
            ],
        ), mock.patch(
            "src.polymarket_research.riskless_machine_gun_engine.wait_for_erc1155_delivery",
            return_value=True,
        ), mock.patch(
            "src.polymarket_research.polymarket_live_executor._safe_create_order",
            return_value={},
        ):
            res_conv = execute_negrisk_subset_convert_arb_impl(
                _FakeExec(),
                convert_id="NR2_YES_SELL_QUANT",
                neg_risk_market_id="0x" + "1" * 64,
                no_legs=[
                    {"token_id": "n0", "market_id": "m0", "condition_id": "c0", "question_index": 0, "limit_price": 0.45, "fee_rate": 0.02},
                    {"token_id": "n1", "market_id": "m1", "condition_id": "c1", "question_index": 1, "limit_price": 0.45, "fee_rate": 0.02},
                ],
                shares=11.0,
                max_no_cost_per_share=0.99,
                liquid_yes_sells=[{"yes_token": "y2", "bid_vwap": 0.995, "min_bid_price": 0.995}],
                sleeve_source="NR2_SUBSET_LIQUID_YES_CONVERT",
            )
        self.assertTrue(res_conv.get("success"), res_conv)
        self.assertEqual(len(unwind_calls), 1)
        _, y_sz_sent, y_px_sent = unwind_calls[0]
        self.assertEqual((int(round(y_sz_sent * 100.0)) * int(round(y_px_sent * 10000.0))) % 100, 0)

    def test_06_r0_sp3_quiet_depth_not_overfiltered_while_d1_kept_strict_and_bond1_event_cap_clean(self) -> None:
        now_f = time.time()
        import src.polymarket_research.polymarket_live_harvester as plh

        with tempfile.TemporaryDirectory() as td:
            (plh.DATA_DIR / "alpha124_shadow_state.json").write_text(
                json.dumps({
                    "by_sleeve": {
                        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX": {"closed": 10, "wins": 10, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 50.0, "legging_adjusted_pnl_t1000_usd": 50.0, "quarantined": False, "grad8_live_promoted": True},
                        "D1_QUIET_BOOK_BOX": {"closed": 10, "wins": 10, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 50.0, "legging_adjusted_pnl_t1000_usd": 50.0, "quarantined": False, "grad8_live_promoted": True},
                    },
                    "by_d1_asset": {"BTC": {"closed": 20, "wins": 20, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 90.0, "legging_adjusted_pnl_t1000_usd": 90.0, "net_pnl_t1000_usd": 90.0}},
                }),
                encoding="utf-8",
            )
            harv = PolymarketLiveHarvester(dry_run=True)
            harv._last_known_collateral = 200.0
            harv.live_bankroll = 200.0
            harv._d1_grad_cache = (
                now_f,
                {
                    "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX": {"closed": 10, "wins": 10, "losses": 0, "win_rate_pct": 100.0, "grad8_live_promoted": True},
                    "D1_QUIET_BOOK_BOX": {"closed": 10, "wins": 10, "losses": 0, "win_rate_pct": 100.0, "grad8_live_promoted": True},
                },
                {},
            )
            harv.executor.get_market_book = lambda tid: {
                "tok_a": {"asks": [{"price": "0.49", "size": "7.0"}], "bids": [{"price": "0.47", "size": "20.0"}]},
                "tok_b": {"asks": [{"price": "0.49", "size": "7.0"}], "bids": [{"price": "0.47", "size": "20.0"}]},
                "opp_a": {"asks": [{"price": "0.53", "size": "20.0"}], "bids": [{"price": "0.51", "size": "20.0"}]},
                "opp_b": {"asks": [{"price": "0.53", "size": "20.0"}], "bids": [{"price": "0.51", "size": "20.0"}]},
            }[tid]
            harv.executor.execute_atomic_dominance_box = lambda **kw: {
                "success": True,
                "shares": kw["shares"],
                "leg_1": {"token_id": "tok_a", "price": 0.49, "matched_shares": kw["shares"], "orderID": "OA"},
                "leg_2": {"token_id": "tok_b", "price": 0.49, "matched_shares": kw["shares"], "orderID": "OB"},
            }
            # 7.0 shares available -> 1.40x for 5 shares:
            # SP3_SPORTS_CORRIDOR_DOMINANCE_BOX MUST succeed (not rejected by 1.50x QUIET_DEPTH_THINNED)!
            sp3_cand = {
                "box_id": "SP3_PREGAME_1",
                "box_type": "DOMINANCE",  # even if mis-tagged DOMINANCE, remaps cleanly to SPORTS_CORRIDOR!
                "sleeve_source": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
                "dedupe_key": "SP3_TEST_1",
                "asset": "NBA",
                "shares": 5.0,
                "box_cost_net": 0.98,
                "leg_a_market_id": "m_sp3_a",
                "leg_b_market_id": "m_sp3_b",
                "leg_a_token_id": "tok_a",
                "leg_b_token_id": "tok_b",
                "leg_a_opp_token_id": "opp_a",
                "leg_b_opp_token_id": "opp_b",
                "leg_a_limit_price": 0.49,
                "leg_b_limit_price": 0.49,
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "expiry_ts": now_f + 3600.0 * 4.0,
                "ts_unix": now_f,
                "ws_books": {
                    "tok_a": {"asks": [{"price": "0.49", "size": "7.0"}], "bids": [{"price": "0.47", "size": "20.0"}]},
                    "tok_b": {"asks": [{"price": "0.49", "size": "7.0"}], "bids": [{"price": "0.47", "size": "20.0"}]},
                    "opp_a": {"asks": [{"price": "0.53", "size": "20.0"}], "bids": [{"price": "0.51", "size": "20.0"}]},
                    "opp_b": {"asks": [{"price": "0.53", "size": "20.0"}], "bids": [{"price": "0.51", "size": "20.0"}]},
                },
            }
            # Direct walk check on _d1_step3_walk_and_call
            s1_sp3 = harv._d1_step1_gate_and_preempt(sp3_cand)
            self.assertTrue(s1_sp3.get("_s1_ok"), s1_sp3)
            self.assertEqual(s1_sp3["box_type"], "SPORTS_CORRIDOR")

            # SP3 with the 7.0-share book succeeds in _d1_step3_walk_and_call!
            s2_sp3 = harv._d1_step2_budget_and_bal_prep(s1_sp3, None, None)
            self.assertTrue(s2_sp3.get("_s2_ok"), s2_sp3)
            s2_sp3["need_books"] = True
            s2_sp3["need_sep_opp"] = True
            s3_sp3 = harv._d1_step3_walk_and_call(
                s2_sp3,
                harv.executor.get_market_book("tok_a"),
                harv.executor.get_market_book("tok_b"),
                harv.executor.get_market_book("opp_a"),
                harv.executor.get_market_book("opp_b"),
                0.0, 0.0, 0.0, 0,
            )
            self.assertTrue(s3_sp3.get("_s3_ok"), s3_sp3)
            harv._d1_release_inflight_slot(s1_sp3["slot_info"])

            # Verify D1_QUIET_BOOK_BOX STILL enforces strict 1.50x QUIET_DEPTH_THINNED (7.0 < 7.5)!
            d1_q_cand = {
                "box_id": "D1_Q_STRICT",
                "box_type": "DOMINANCE",
                "sleeve_source": "D1_QUIET_BOOK_BOX",
                "dedupe_key": "D1Q_STRICT",
                "asset": "BTC",
                "corridor_bps": 15.0,
                "leg_a_strike": 95000.0,
                "leg_b_strike": 95200.0,
                "leg_a_side": "UP",
                "leg_b_side": "DOWN",
                "shares": 5.0,
                "box_cost_net": 0.98,
                "leg_a_market_id": "m_d1_a",
                "leg_b_market_id": "m_d1_b",
                "leg_a_token_id": "tok_a",
                "leg_b_token_id": "tok_b",
                "leg_a_opp_token_id": "opp_a",
                "leg_b_opp_token_id": "opp_b",
                "leg_a_limit_price": 0.49,
                "leg_b_limit_price": 0.49,
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "expiry_ts": now_f + 240.0,
                "ts_unix": now_f,
            }
            s1_d1 = harv._d1_step1_gate_and_preempt(d1_q_cand)
            self.assertTrue(s1_d1.get("_s1_ok"), s1_d1)
            s2_d1 = harv._d1_step2_budget_and_bal_prep(s1_d1, None, None)
            self.assertTrue(s2_d1.get("_s2_ok"), s2_d1)
            s2_d1["need_books"] = True
            s2_d1["need_sep_opp"] = True
            s3_d1 = harv._d1_step3_walk_and_call(
                s2_d1,
                harv.executor.get_market_book("tok_a"),
                harv.executor.get_market_book("tok_b"),
                harv.executor.get_market_book("opp_a"),
                harv.executor.get_market_book("opp_b"),
                0.0, 0.0, 0.0, 0,
            )
            self.assertEqual(s3_d1.get("reason"), "FRESH_BOOK_WALK_REJECT:QUIET_DEPTH_THINNED")
            harv._d1_release_inflight_slot(s1_d1["slot_info"])

            # Verify stale canceled/released intents in pending_entry_intents are purged in poll loop
            cand_file = plh.DATA_DIR / "d1_live_box_candidates.jsonl"
            cand_file.write_text(
                json.dumps({
                    "box_id": "B1_7416534",
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "event_id": "7416530",
                    "dedupe_key": "B1_7416534",
                    "leg_a_market_id": "7416534",
                    "leg_a_token_id": "tok_b1_2",
                    "leg_a_opp_token_id": "opp_b1_2",
                    "anchor_bid_px": 0.994,
                    "ts_unix": now_f,
                    "expiry_ts": now_f + 3600.0,
                }) + "\n",
                encoding="utf-8",
            )
            harv.pending_entry_intents["STALE_CANC_7416532"] = {
                "market_id": "7416532",
                "event_id": "7416530",
                "status": "CANCELED",
                "notional_usd": 30.0,
            }
            spawned: list = []
            harv._spawn_live_maker_anchor_box_task = lambda c: spawned.append(c["box_id"]) or True
            harv.enforce_event_concentration_cap = True
            harv._d1_cand_initialized = True
            harv._last_d1_cand_offset = 0
            harv._last_d1_disk_poll = 0.0
            asyncio.run(harv._poll_d1_live_box_candidates(now_ts=now_f))
            self.assertEqual(spawned, ["B1_7416534"])
            self.assertNotIn("STALE_CANC_7416532", harv.pending_entry_intents)


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    _PM_DATA_ISO = tests.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
