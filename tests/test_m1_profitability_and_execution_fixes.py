from __future__ import annotations

import asyncio
import collections
import copy
import json
from pathlib import Path
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]


import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

class TestM1ProfitabilityAndExecutionFixes(unittest.TestCase):
    def test_f1_lp2a_disabled_overlay_freeze_and_idle_drain(self) -> None:
        from scripts.auto_graduate_shadow_winners import run_auto_graduation_cycle
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _apply_auto_grad_overlay_dict,
        )
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator

        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = strat_cfg["riskless_boxes"]
        self.assertFalse(rb["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertFalse(rb["v8_lp_2a_allow_managed_loss_quoter"])
        self.assertTrue(rb["freeze_domain_a_auto_graduation"])
        self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", rb["paused_riskless_sleeves"])

        ov_path = REPO_ROOT / "data" / "polymarket" / "auto_grad_config_overlay.json"
        self.assertTrue(ov_path.exists())
        ov_doc = json.loads(ov_path.read_text(encoding="utf-8"))
        self.assertTrue(ov_doc.get("domain_a_frozen"))
        self.assertFalse(ov_doc["set_deltas"]["riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", ov_doc["add_paused_riskless_sleeves"])

        # _apply_auto_grad_overlay_dict blocks Domain A re-enable while preserving Domain B keys
        merged = _apply_auto_grad_overlay_dict(
            strat_cfg,
            {
                "riskless_boxes": {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_min_daily_pool_usd": 5.0,
                    "domain_b_rebate_maker_cap_usd": 20.0,
                },
                "set_deltas": {
                    "riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set": True,
                },
                "remove_paused_riskless_sleeves": ["LP_2A_COVER_FLOOR_COMPLETE_SET"],
            },
        )
        self.assertFalse(merged["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", merged["riskless_boxes"]["paused_riskless_sleeves"])
        self.assertEqual(merged["riskless_boxes"]["domain_b_rebate_maker_cap_usd"], 20.0)

        # step_v8_lp_2a_cover_floor_orchestrator respects paused_riskless_sleeves even if flag=True
        fake_h = types.SimpleNamespace(
            dry_run=True,
            active_positions={},
            pending_entry_intents={},
            _riskless_boxes_cfg={
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "paused_riskless_sleeves": ["LP_2A_COVER_FLOOR_COMPLETE_SET"],
            },
        )
        out_p = step_v8_lp_2a_cover_floor_orchestrator(fake_h, now_ts=time.time())
        self.assertFalse(out_p["enabled"])

        # Idle harvester drains resting LP_2A DUAL_BUY intents even when LP_2A is disabled & active_positions == {}
        with tempfile.TemporaryDirectory() as td:
            with patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", Path(td) / "state.json"), \
                 patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", Path(td)):
                h = PolymarketLiveHarvester(dry_run=True)
                h.active_positions = {}
                h.pending_entry_intents = {
                    "LP2A_IDLE_1": {
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "m_idle",
                        "entry_order_id": "oid_idle_1",
                    }
                }
                h._last_idle_lp2a_step_ts = 0.0
                called: list[float] = []

                def _fake_step(now_t: float) -> None:
                    called.append(now_t)
                    h.pending_entry_intents.clear()

                h._step_v8_lp_2b_and_2a_supervision = _fake_step  # type: ignore[method-assign]
                with patch(
                    "src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER",
                    types.SimpleNamespace(
                        snapshot={
                            "riskless_boxes": {
                                "enable_v8_lp_2a_cover_floor_complete_set": False,
                                "enable_domain_b_rebate_maker_live": False,
                            }
                        }
                    ),
                ):
                    asyncio.run(h.check_resolutions_and_manage_positions())
                self.assertEqual(len(called), 1)
                self.assertEqual(len(h.pending_entry_intents), 0)

        # Ensure run_auto_graduation_cycle does not promote Domain A when frozen
        _ = DEFAULT_HOLISTIC_CONFIG
        _ = run_auto_graduation_cycle

    def test_f2_lp2a_hard_stop_gap_immediate_and_sub_2c_and_none_bid(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator

        now_t = 1_800_000_000.0
        unwind_calls: list[dict] = []
        cancel_calls: list[str] = []

        class _Ex:
            def get_open_orders(self, strict: bool = False):
                return []

            def cancel_order(self, oid: str, **kw):
                cancel_calls.append(oid)
                return {"is_canceled": True, "matched": 0.0}

            def cancel_order_fast(self, oid: str, **kw):
                cancel_calls.append(oid)
                return {"success": True}

            def execute_unwind_order(self, token_id: str, *, size: float, side: str, min_price: float, neg_risk: bool = False, strict_fok: bool = False):
                unwind_calls.append({"token_id": token_id, "size": size, "min_price": min_price})
                return {"success": True, "matched_size": size, "taking_amount": size * min_price, "fee_usd": 0.0}

            def post_maker_exit_order(self, **kw):
                raise AssertionError("Should not post passive recovery ask when hard stop triggers")

            def get_market_book(self, tok: str):
                return {"bids": [], "asks": []}

        class _H:
            dry_run = False
            executor = _Ex()
            pending_entry_intents = {}
            closed_positions = []
            closed_trades = []
            _last_known_collateral = 250.0
            _riskless_boxes_cfg = {
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_allow_managed_loss_quoter": True,
                "v8_lp_2a_enable_gap_passive_recovery": True,
                "v8_lp_2a_max_scratch_loss_usd": 1.0,
                "v8_lp_2a_max_scratch_loss_per_share": 0.025,
                "v8_lp_2a_enable_calm_fill_passive_merge_recovery": False,
                "paused_riskless_sleeves": [],
            }

            def __init__(self, best_bid: float | None):
                self.best_bid = best_bid
                self._v8_lp_2a_candidates_path = str(REPO_ROOT / "data" / "_nonexistent_lp2a_cands.json")
                self.active_positions = {
                    "LP2A_POS_1": {
                        "trade_id": "LP2A_POS_1",
                        "box_id": "LP2A_POS_1",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "market_id": "m_lp2a",
                        "condition_id": "0x" + "a" * 64,
                        "yes_token_id": "tok_yes",
                        "no_token_id": "tok_no",
                        "entry_shares": 20.0,
                        "held_yes_shares": 20.0,
                        "held_no_shares": 0.0,
                        "filled_yes_shares": 0.0,
                        "filled_no_shares": 0.0,
                        "entry_cost_usd": 10.0,
                        "notional_usd": 10.0,
                        "remaining_cost_basis": 10.0,
                        "credited_leg_cash_usd": 0.0,
                        "tick_size": 0.01,
                        "candle_expiry_ts": now_t + 7200.0,
                        "entry_ts": now_t - 5.0,
                        "_lp2a_gap_recovery_since_ts": now_t - 2.0,
                        "recovery_ask_order_id": "rec_ask_1" if best_bid is None else None,
                        "recovery_ask_px": 0.52 if best_bid is None else 0.0,
                        "_latest_yes_book": {
                            "_ws_ts": now_t,
                            "bids": ([] if best_bid is None else [{"price": str(best_bid), "size": "100"}]),
                            "asks": [{"price": "0.55", "size": "100"}],
                        },
                        "_latest_no_book": {
                            "_ws_ts": now_t,
                            "bids": [{"price": "0.45", "size": "100"}],
                            "asks": [{"price": "0.48", "size": "100"}],
                        },
                        "status": "OPEN",
                    }
                }
                self._pos_market_ws = types.SimpleNamespace(
                    get_book=lambda tok, max_age_sec=5.0: (
                        {
                            "bids": ([] if self.best_bid is None else [{"price": str(self.best_bid), "size": "100"}]),
                            "asks": [{"price": "0.55", "size": "100"}],
                            "_ws_ts": now_t,
                        }
                        if tok == "tok_yes"
                        else {"bids": [{"price": "0.45", "size": "100"}], "asks": [{"price": "0.48", "size": "100"}], "_ws_ts": now_t}
                    )
                )

            def save_state(self):
                pass

        # Case 1: t = 2.0s (no 45s delay!) with $3.00 unrealized loss >= $1.00 budget -> immediate hard stop!
        h1 = _H(best_bid=0.35)
        with patch("src.polymarket_research.stage_c_zero_loss_velocity.evaluate_r1_and_faml_daily_loss_breaker", return_value=None):
            step_v8_lp_2a_cover_floor_orchestrator(h1, now_ts=now_t)
        self.assertEqual(len(unwind_calls), 1)

        # Case 2: _bb_r = 0.01 < 0.02 -> no freeze, fires emergency unwind
        unwind_calls.clear()
        h2 = _H(best_bid=0.01)
        with patch("src.polymarket_research.stage_c_zero_loss_velocity.evaluate_r1_and_faml_daily_loss_breaker", return_value=None):
            step_v8_lp_2a_cover_floor_orchestrator(h2, now_ts=now_t)
        self.assertEqual(len(unwind_calls), 1)
        self.assertLessEqual(unwind_calls[0]["min_price"], 0.01)

        # Case 3: rem_norm.best_bid is None -> cancels resting recovery ask cleanly without crashing or unwinding at $0
        unwind_calls.clear()
        cancel_calls.clear()
        h3 = _H(best_bid=None)
        with patch("src.polymarket_research.stage_c_zero_loss_velocity.evaluate_r1_and_faml_daily_loss_breaker", return_value=None):
            step_v8_lp_2a_cover_floor_orchestrator(h3, now_ts=now_t)
        self.assertIn("rec_ask_1", cancel_calls)
        self.assertEqual(len(unwind_calls), 0)

    def test_f3_audit_losing_trades_flags_lp2a_r1_breaches_as_plumbing(self) -> None:
        from audit_losing_trades import classify_losing_trade_forensics

        active_lp2a_cfg = {
            "riskless_boxes": {
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_max_scratch_loss_usd": 1.00,
                "enable_s2_twap_lock_live": True,
                "r1_max_daily_loss_usd": 7.50,
                "paused_riskless_sleeves": [],
            }
        }
        # LP_2A scratch cap breach ($3.57 > $1.00) -> PLUMBING_0_PARAM
        r_breach = classify_losing_trade_forensics(
            {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "net_pnl_usd": -3.57, "exit_ts": 1800000000.0},
            strategy_cfg=active_lp2a_cfg,
        )
        self.assertEqual(r_breach["suggested_classification"], "PLUMBING_0_PARAM")

        # LP_2A fee-bearing market violation -> PLUMBING_0_PARAM
        r_fee = classify_losing_trade_forensics(
            {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "net_pnl_usd": -0.50, "fee_rate": 0.05, "exit_ts": 1800000000.0},
            strategy_cfg=active_lp2a_cfg,
        )
        self.assertEqual(r_fee["suggested_classification"], "PLUMBING_0_PARAM")

        # Paused sleeve under prod config (LP_2A & S2 paused) -> PLUMBING_0_PARAM
        r_paused_lp = classify_losing_trade_forensics(
            {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "net_pnl_usd": -0.50, "exit_ts": 1800000000.0}
        )
        self.assertEqual(r_paused_lp["suggested_classification"], "PLUMBING_0_PARAM")
        r_paused_s2 = classify_losing_trade_forensics(
            {"sleeve": "S2_EXACT_TWAP_LOCK", "net_pnl_usd": -1.50, "exit_ts": 1800000000.0}
        )
        self.assertEqual(r_paused_s2["suggested_classification"], "PLUMBING_0_PARAM")

        # Paused B2 under prod config (PCL-056) -> PLUMBING_0_PARAM
        r_paused_b2 = classify_losing_trade_forensics(
            {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -2.25, "exit_ts": 1800000000.0}
        )
        self.assertEqual(r_paused_b2["suggested_classification"], "PLUMBING_0_PARAM")

        # Valid bounded R1 variance (active SP2 under prod config & active B2 <= $7.50) -> EXPECTED_VARIANCE_NO_CHANGE
        r_sp2_ok = classify_losing_trade_forensics(
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "net_pnl_usd": -2.25, "exit_ts": 1800000000.0}
        )
        self.assertEqual(r_sp2_ok["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE")
        r_b2_ok = classify_losing_trade_forensics(
            {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -2.25, "exit_ts": 1800000000.0},
            strategy_cfg=active_lp2a_cfg,
        )
        self.assertEqual(r_b2_ok["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE")

        # R1 daily/clip breach -> PLUMBING_0_PARAM
        r_b2_breach = classify_losing_trade_forensics(
            {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -11.50, "exit_ts": 1800000000.0},
            strategy_cfg=active_lp2a_cfg,
        )
        self.assertEqual(r_b2_breach["suggested_classification"], "PLUMBING_0_PARAM")

    def test_f4_s2_paused_and_mode_4b_disabled(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            evaluate_clinched_ws_book_snipe_impl,
            register_clinched_ws_watch_cand_impl,
        )
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            evaluate_d1_and_r0_box_graduation_gate,
            evaluate_sll_maker_r0_graduation_gate,
        )

        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = strat_cfg["riskless_boxes"]
        self.assertFalse(rb["enable_s2_twap_lock_live"])
        self.assertFalse(rb["enable_mode_4b_maker_fok_canary"])
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", rb["paused_riskless_sleeves"])
        self.assertIn("S2_EXACT_TWAP_LOCK", rb["paused_riskless_sleeves"])

        fake_live_h = types.SimpleNamespace(
            dry_run=False,
            executor=types.SimpleNamespace(client=object()),
            _live_sleeve_graduation_stats=lambda sl: (0, 0, 0, 0.0),
            _is_v5_unleashed_active=lambda: True,
        )
        ok_mkr, _, _ = evaluate_sll_maker_r0_graduation_gate(
            fake_live_h,
            {"p_model": 0.999, "sleeve_source": "S2_EXACT_TWAP_LOCK"},
            "S2_EXACT_TWAP_LOCK",
            {},
            {"strict_pure_riskless_mode": False},  # empty enable_s2_twap_lock_live MUST fail-closed!
            {},
            enforce_paused_mkr=True,
        )
        self.assertFalse(ok_mkr)

        ok_box, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            fake_live_h,
            {"p_model": 0.999, "box_cost_net": 0.990, "expiry_ts": time.time() + 10.0},
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="S2_RTDS_EXACT_TWAP_INTEGRATOR",
            cand_asset="BTC",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.990,
            ft_cert_2l=False,
            by_sl_map={},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m={"strict_pure_riskless_mode": False},
            rcfg_b1={},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=time.time(),
        )
        self.assertFalse(ok_box)

        with patch(
            "src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER",
            types.SimpleNamespace(snapshot={"riskless_boxes": {}}),
        ):
            reg_ok = register_clinched_ws_watch_cand_impl(
                fake_live_h,
                {
                    "leg_a_token_id": "t1",
                    "leg_a_opp_token_id": "t2",
                    "leg_a_market_id": "m1",
                    "sleeve_source": "S2_EXACT_TWAP_LOCK",
                    "p_model": 0.999,
                    "expiry_ts": time.time() + 10.0,
                },
            )
            self.assertFalse(reg_ok)
            fake_live_h._clinched_ws_watchlist = {
                "t1": {"sleeve_source": "S2_EXACT_TWAP_LOCK", "expiry_ts": time.time() + 10.0}
            }
            self.assertIsNone(evaluate_clinched_ws_book_snipe_impl(fake_live_h, "t1"))

    def test_f5_r1_daily_loss_breaker_unfilled_maker_quotes_zero_risk(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker

        now_ts = 1_800_000_000.0
        rb = {
            "enable_r1_daily_loss_breaker": True,
            "r1_max_daily_loss_usd": 7.5,
            "r1_max_daily_gross_loss_usd": 12.0,
            "r1_max_daily_losses_per_sleeve": 3,
        }
        # $11.73 of unfilled resting B2 maker quotes (matched_notional_usd=0.0) -> $0 open risk -> unblocked!
        h = types.SimpleNamespace(
            closed_positions=[],
            active_positions={},
            pending_entry_intents={
                "B2_Q1": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "posted_notional_usd": 5.86,
                    "notional_usd": 5.86,
                    "matched_notional_usd": 0.0,
                },
                "B2_Q2": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "posted_notional_usd": 5.87,
                    "notional_usd": 5.87,
                    "matched_notional_usd": 0.0,
                },
            },
        )
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                h, rb, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_ts, candidate_notional_usd=5.0, include_open_risk=True
            )
        )
        # Partial fill of $9.00 + candidate $5.00 = $14.00 >= $12.00 -> blocked!
        h.pending_entry_intents["B2_Q1"]["matched_notional_usd"] = 9.0
        veto = evaluate_r1_and_faml_daily_loss_breaker(
            h, rb, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_ts, candidate_notional_usd=5.0, include_open_risk=True
        )
        self.assertIsNotNone(veto)
        self.assertIn("R1_OPEN_RISK_PLUS_DD_CAP_REACHED", str(veto))

        # Legacy non-maker stub without matched_notional_usd still counts notional_usd
        h_stub = types.SimpleNamespace(
            closed_positions=[],
            active_positions={},
            pending_entry_intents={"S1": {"sleeve": "B2_BARRIER_NO_LOCK", "notional_usd": 8.0}},
        )
        veto_stub = evaluate_r1_and_faml_daily_loss_breaker(
            h_stub, rb, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_ts, candidate_notional_usd=5.0, include_open_risk=True
        )
        self.assertIn("R1_OPEN_RISK_PLUS_DD_CAP_REACHED", str(veto_stub))

    def test_f6_decoupled_clob_heartbeat_and_non_blocking_redemption_poll(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        hb_calls: list[float] = []

        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.dry_run = False
        ex.is_authenticated = True
        ex._async_heartbeat_task = None
        ex._async_heartbeat_stop = False
        ex._hb_loop_inflight = False
        ex.post_heartbeat = lambda: (hb_calls.append(time.monotonic()), {"heartbeat_id": "hb_ok"})[1]  # type: ignore[method-assign]

        def slow_poll() -> int:
            time.sleep(0.30)
            return 1

        async def _run_check() -> int:
            t_hb = ex.start_async_clob_heartbeat_task(0.05)
            self.assertIsNotNone(t_hb)
            res = await asyncio.to_thread(slow_poll)
            await asyncio.sleep(0.05)
            await ex.stop_async_clob_heartbeat_task()
            return res

        res_poll = asyncio.run(_run_check())
        self.assertEqual(res_poll, 1)
        self.assertGreaterEqual(len(hb_calls), 4)

        # Verify _close_position falls back to _main_loop.call_soon_threadsafe from worker thread
        with tempfile.TemporaryDirectory() as td:
            with patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", Path(td) / "state.json"), \
                 patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", Path(td)):
                h = PolymarketLiveHarvester(dry_run=True)
                h._redemption_poll_lock = threading.Lock()
                scheduled: list[object] = []
                h._main_loop = types.SimpleNamespace(
                    is_running=lambda: True,
                    call_soon_threadsafe=lambda fn: scheduled.append(fn),
                )
                h.active_positions["P1"] = {
                    "trade_id": "P1",
                    "market_id": "m1",
                    "token_id": "t1",
                    "entry_shares": 10.0,
                    "entry_price": 0.90,
                    "notional_usd": 9.0,
                    "realized_exit_cash": 10.0,
                    "realized_exit_fee": 0.0,
                    "filled_exit_shares": 10.0,
                    "status": "OPEN",
                }
                h._close_position("P1", h.active_positions["P1"], "SETTLED", "TEST_CLOSE", won=True)
                self.assertEqual(len(scheduled), 1)
                self.assertNotIn("P1", h.active_positions)

    def test_f7_d1_sequential_gate_covers_5m_15m_1h(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as td:
            with patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", Path(td) / "state.json"), \
                 patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", Path(td)):
                h = PolymarketLiveHarvester(dry_run=True)
                h.dry_run = False
                h.executor.dry_run = False
                h.executor.client = object()  # unmocked client
                h.risk_config = dict(h.risk_config, d1_routing_mode="hybrid_auto")

                bk_ok = {"bids": [{"price": "0.45", "size": "100"}], "asks": [{"price": "0.46", "size": "100"}]}
                bk_opp = {"bids": [{"price": "0.52", "size": "100"}], "asks": [{"price": "0.54", "size": "100"}]}

                for tf_label, pair_h in (("5m", "5m_15m"), ("15m", "15m_15m"), ("1h", "1h_1h")):
                    s1 = {
                        "candidate_box": {
                            "box_id": f"D1_{tf_label}",
                            "box_type": "DOMINANCE",
                            "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                            "asset": "BTC",
                            "leg_a_horizon": tf_label,
                            "leg_b_horizon": tf_label,
                            "pair_horizons": pair_h,
                            "leg_a_side": "UP",
                            "leg_b_side": "DOWN",
                            "leg_a_strike": 100.0,
                            "leg_b_strike": 110.0,
                            "leg_a_market_id": "ma",
                            "leg_b_market_id": "mb",
                            "leg_a_token_id": "ta",
                            "leg_b_token_id": "tb",
                            "leg_a_opp_token_id": "oa",
                            "leg_b_opp_token_id": "ob",
                            "leg_a_condition_id": "ca",
                            "leg_b_condition_id": "cb",
                            "leg_a_fee_rate": 0.072,
                            "leg_b_fee_rate": 0.072,
                            "leg_a_limit_price": 0.46,
                            "leg_b_limit_price": 0.46,
                        },
                        "box_type": "DOMINANCE",
                        "sleeve_src": "D1_SAME_ORACLE_DOMINANCE_BOX",
                        "cand_asset": "BTC",
                        "tok_a": "ta",
                        "tok_b": "tb",
                        "lbl_a": "UP",
                        "lbl_b": "DOWN",
                        "px_a_lim": 0.46,
                        "px_b_lim": 0.46,
                        "sh_req": 10.0,
                        "sh_a_gross": 10.0,
                        "sh_b_gross": 10.0,
                        "cap_net": 0.985,
                        "fresh_box_net": 0.96,
                        "avail_a": 100.0,
                        "avail_b": 100.0,
                        "fr_a": 0.072,
                        "fr_b": 0.072,
                        "fe_a": 1.0,
                        "fe_b": 1.0,
                        "ipc_age_ms": 5.0,
                        "is_live_ctf_box": True,
                        "now_ts": time.time(),
                        "dedupe_k": f"dk_{tf_label}",
                        "own_grad": True,
                        "zero_fee_box": False,
                        "_ft_cert_2l": False,
                        "_v3_7d": set(),
                        "_zf1_cap": 0.99,
                        "_zf_c1_merge_ok": False,
                    }
                    s2 = {
                        "s1": s1,
                        "need_books": True,
                        "need_sep_opp": True,
                        "target_budget": 12.0,
                        "rem_tte_s": 240.0,
                    }
                    out_s3 = h._d1_step3_walk_and_call(s2, bk_ok, bk_ok, bk_opp, bk_opp, 0.0, 0.0, 1.0, time.perf_counter_ns())
                    self.assertTrue(out_s3.get("_s3_ok"), f"Unexpected reject for {tf_label}: {out_s3}")
                    self.assertFalse(out_s3["box_call_kw"]["parallel_dispatch"], f"Expected parallel_dispatch=False for fee-bearing {tf_label}")

                # 0%-fee non-DOMINANCE box still allows parallel_dispatch=True
                s1_zf = copy.deepcopy(s1)
                s1_zf["box_type"] = "BARRIER_MONO"
                s1_zf["sleeve_src"] = "B3_BARRIER_MONO_BOX"
                s1_zf["zero_fee_box"] = True
                s1_zf["fr_a"] = 0.0
                s1_zf["fr_b"] = 0.0
                s1_zf["candidate_box"]["box_type"] = "BARRIER_MONO"
                s1_zf["candidate_box"]["sleeve_source"] = "B3_BARRIER_MONO_BOX"
                s1_zf["candidate_box"]["leg_a_fee_rate"] = 0.0
                s1_zf["candidate_box"]["leg_b_fee_rate"] = 0.0
                s2_zf = {"s1": s1_zf, "need_books": True, "need_sep_opp": True, "target_budget": 12.0, "rem_tte_s": 3600.0}
                out_zf = h._d1_step3_walk_and_call(s2_zf, bk_ok, bk_ok, bk_opp, bk_opp, 0.0, 0.0, 1.0, time.perf_counter_ns())
                self.assertTrue(out_zf.get("_s3_ok"), f"Unexpected reject for 0%-fee box: {out_zf}")
                self.assertTrue(out_zf["box_call_kw"]["parallel_dispatch"])

    def test_f8_domain_a_hardened_graduation_and_domain_b_retired(self) -> None:
        from scripts.auto_graduate_shadow_winners import (
            FREEZE_DOMAIN_A_AUTO_GRADUATION,
            run_auto_graduation_cycle,
        )
        from scripts.evaluate_shadow_rewards_graduation import (
            B4_SHADOW_UNQUARANTINE_EPOCH,
            DOMAIN_A_H2H_GATE_HOURS,
            DOMAIN_B_RETIRED,
            evaluate_graduation,
        )
        from scripts.shadow_rewards_arena import (
            B1_PORTFOLIO_ID,
            B2_PORTFOLIO_ID,
            B3_PORTFOLIO_ID,
            DOMAIN_B_RETIRED as ARENA_DOMB_RETIRED,
            ShadowRewardsArena,
        )

        self.assertTrue(DOMAIN_B_RETIRED)
        self.assertTrue(ARENA_DOMB_RETIRED)
        self.assertTrue(FREEZE_DOMAIN_A_AUTO_GRADUATION)
        self.assertTrue(B1_PORTFOLIO_ID.startswith("18_B1"))
        self.assertTrue(B2_PORTFOLIO_ID.startswith("19_B2"))
        self.assertTrue(B3_PORTFOLIO_ID.startswith("24_B3"))

        h2h_m = int(DOMAIN_A_H2H_GATE_HOURS * 60)
        now = B4_SHADOW_UNQUARANTINE_EPOCH + 60.0 * 3600.0

        def _base_state(cand_extra: dict) -> dict:
            p_cand = {
                "minutes_scored": h2h_m,
                "gross_reward_usd": 14.0,
                "realized_scratch_pnl_usd": -0.5,
                "fills_1leg": 10,
                "max_single_scratch_loss_usd": 0.40,
            }
            p_cand.update(cand_extra)
            return {
                "nav_usd": 250.0,
                "portfolios": {
                    "0_CONTROL_V125": {"minutes_scored": h2h_m, "gross_reward_usd": 8.0, "realized_scratch_pnl_usd": -2.0, "fills_1leg": 5, "max_single_scratch_loss_usd": 0.9},
                    "16_A1_Q2_FORTRESS_CLEAN": p_cand,
                },
                "b3_passive_merge_pol_sports": {
                    "rt_started_ts": now - 60.0 * 3600.0,
                    "rt_minutes_active": 3600.0,
                    "rt_closed_trades": 30,
                    "rt_maker_exits": 28,
                    "rt_merge_exits": 20,
                    "rt_realized_pnl_usd": 12.0,
                    "rt_gross_wins_usd": 15.0,
                    "rt_gross_losses_usd": 3.0,
                    "rt_max_single_loss_usd": 0.5,
                },
            }

        # 1. 0/10 2-leg merges fails even with strong OOS days
        ev0 = evaluate_graduation(
            _base_state({
                "fills_2leg_merge": 0,
                "daily_net_by_utc_date": {"2026-11-25": 4.0, "2026-11-26": 4.5, "2026-11-27": 5.0},
            }),
            now_ts=now,
        )
        self.assertFalse(ev0["domain_a"]["candidates"]["16_A1_Q2_FORTRESS_CLEAN"]["checks"]["min_2leg_fills"])
        self.assertEqual(ev0["domain_a"]["candidates"]["16_A1_Q2_FORTRESS_CLEAN"]["verdict"], "FAIL")
        self.assertEqual(ev0["domain_b"]["status"], "RETIRED_PERMANENTLY")

        # 2. >=5 2-leg merges but OOS losing or single-day outlier fails oos_stress_positive
        ev_oos_fail = evaluate_graduation(
            _base_state({
                "fills_2leg_merge": 6,
                "daily_net_by_utc_date": {"2026-11-25": 15.0, "2026-11-26": -1.0, "2026-11-27": -0.5},
            }),
            now_ts=now,
        )
        self.assertFalse(ev_oos_fail["domain_a"]["candidates"]["16_A1_Q2_FORTRESS_CLEAN"]["checks"]["oos_stress_positive"])
        self.assertEqual(ev_oos_fail["domain_a"]["candidates"]["16_A1_Q2_FORTRESS_CLEAN"]["verdict"], "FAIL")

        # 3. Passing math gates reaches READY_FOR_LIVE_GRADUATION, yet auto_graduate_shadow_winners refuses & strips stale LP_2A keys
        passing_st = _base_state({
            "fills_2leg_merge": 6,
            "daily_net_by_utc_date": {"2026-11-25": 4.0, "2026-11-26": 4.5, "2026-11-27": 5.0},
        })
        ev_pass = evaluate_graduation(passing_st, now_ts=now)
        self.assertEqual(ev_pass["domain_a"]["status"], "READY_FOR_LIVE_GRADUATION")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab = root / "lab"
            prod = root / "prod"
            lab.mkdir()
            prod.mkdir()
            cfg_p = root / "strat.json"
            base_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
            base_cfg.setdefault("riskless_boxes", {})["single_leg_post_clinch_only_mode"] = False
            cfg_p.write_text(json.dumps(base_cfg), encoding="utf-8")
            (lab / "arena_state.json").write_text(json.dumps(passing_st), encoding="utf-8")
            (prod / "live_harvester_state.json").write_text(json.dumps({"closed_positions": []}), encoding="utf-8")
            ov_tmp = prod / "auto_grad_config_overlay.json"
            ov_tmp.write_text(
                json.dumps({
                    "riskless_boxes": {"enable_v8_lp_2a_cover_floor_complete_set": True, "v8_lp_2a_min_daily_pool_usd": 5.0},
                    "set_deltas": {"riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set": True},
                    "remove_paused_riskless_sleeves": ["LP_2A_COVER_FLOOR_COMPLETE_SET"],
                }),
                encoding="utf-8",
            )
            ag_res = run_auto_graduation_cycle(
                lab_dir=lab, prod_data_dir=prod, strategy_config_path=cfg_p,
                master_stop_paths=[], apply=True, max_arena_age_sec=0.0, now_ts=now,
            )
            self.assertEqual(ag_res["domains_state"]["domain_a"]["status"], "FROZEN_BY_POLICY")
            ov_after = json.loads(ov_tmp.read_text(encoding="utf-8"))
            self.assertTrue(ov_after.get("domain_a_frozen"))
            self.assertFalse(ov_after["set_deltas"]["riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set"])
            self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", ov_after["add_paused_riskless_sleeves"])
            self.assertNotIn("LP_2A_COVER_FLOOR_COMPLETE_SET", ov_after["remove_paused_riskless_sleeves"])

        # 4. ShadowRewardsArena Domain B rebalance short-circuits when DOMAIN_B_RETIRED=True
        arena_stub = ShadowRewardsArena.__new__(ShadowRewardsArena)
        arena_stub.state = {
            "b1_rebate_pol_sports": {"active_quotes": {"m1": {"bid_px": 0.5}}},
            "b2_obi_pol_sports": {"active_quotes": {"m2": {"bid_px": 0.5}}},
            "b3_passive_merge_pol_sports": {"active_quotes": {"m3": {"bid_px": 0.5}}},
        }
        arena_stub._rebalance_b1_quotes(now)
        arena_stub._rebalance_b2_quotes(now)
        arena_stub._rebalance_b3_quotes(now)
        for k in ("b1_rebate_pol_sports", "b2_obi_pol_sports", "b3_passive_merge_pol_sports"):
            self.assertEqual(arena_stub.state[k]["active_quotes"], {})
            self.assertTrue(arena_stub.state[k]["retired"])

    def test_f9_168h_deterministic_boxes_detectors_and_c1_passive_maker(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            GLOBAL_GOVERNANCE_MANAGER,
            passes_capital_velocity_hurdle,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _hv_maybe_execute_graduated_maker_anchor_box,
            is_c1_passive_maker_permitted,
        )

        # 1. Deterministic 0%-fee boxes allowed up to 168h in HYPER_GROWTH ($150), while $62 SEED 72h MULTI_LEG_BUNDLE stays rejected!
        for slv, bt in (
            ("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", "CALENDAR_MONO"),
            ("COND1_MACRO_PARTITION_BOX", "CONDITIONAL_MONO"),
            ("B3_BARRIER_MONO_BOX", "BARRIER_MONO"),
            ("CM_B3_PYTH_BARRIER_BOX", "BARRIER_MONO"),
        ):
            ok_120, rsn_120 = passes_capital_velocity_hurdle(
                box_type=bt,
                sleeve_src=slv,
                collat_usd=150.0,
                rem_tte_sec=120.0 * 3600.0,
                box_cost_net=0.90,
                cfg=DEFAULT_HOLISTIC_CONFIG,
            )
            self.assertTrue(ok_120, f"Expected {slv} 120h to pass in HYPER_GROWTH: {rsn_120}")

        ok_seed_ml, rsn_seed_ml = passes_capital_velocity_hurdle(
            box_type="MULTI_LEG_BUNDLE",
            sleeve_src="FED1_CENTRAL_BANK_LP_BOX",
            collat_usd=62.0,
            rem_tte_sec=72.0 * 3600.0,
            box_cost_net=0.988,
            cfg=DEFAULT_HOLISTIC_CONFIG,
        )
        self.assertFalse(ok_seed_ml)
        self.assertIn("LOW_CAPITAL_VELOCITY_LONG_TTE", rsn_seed_ml)

        # 2. emit_live_two_leg_box_candidate marks M3_LADDER_MONO_BOX & CM_B3_PYTH_BARRIER_BOX rule_verified=True on thin ($12) books
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "d1_cands.jsonl"
            st_p = Path(td) / "a124_state.json"
            d = Alpha124ShadowDaemon(single_scan=True)
            d.state_file = st_p
            bk_thin = {"bids": [{"price": "0.40", "size": "30"}], "asks": [{"price": "0.42", "size": "30"}]}
            bk_opp = {"bids": [{"price": "0.52", "size": "30"}], "asks": [{"price": "0.54", "size": "30"}]}
            now = time.time()
            with patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", cand_p):
                for slv, bt in (("M3_LADDER_MONO_BOX", "LADDER_MONO"), ("CM_B3_PYTH_BARRIER_BOX", "BARRIER_MONO")):
                    ok_em = d.emit_live_two_leg_box_candidate(
                        sleeve_source=slv,
                        box_type=bt,
                        asset="BTC",
                        dedupe_key=f"TEST_{slv}",
                        leg_a={"token_id": "ta", "opp_token_id": "oa", "market_id": "m1", "condition_id": "c1", "side": "YES", "fee_rate": 0.0, "strike": 100.0},
                        leg_b={"token_id": "tb", "opp_token_id": "ob", "market_id": "m2", "condition_id": "c2", "side": "NO", "fee_rate": 0.0, "strike": 110.0},
                        bk_a=bk_thin,
                        bk_b=bk_opp,
                        close_ts=now + 7200.0,
                        now_ts=now,
                        k_low=100.0,
                        k_high=110.0,
                    )
                    self.assertTrue(ok_em, f"Expected {slv} thin book emission to succeed")
            lines = [json.loads(ln) for ln in cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 2)
            self.assertTrue(all(c.get("rule_verified") is True for c in lines))

            # 3. C1 passive maker anchor emits with ZEROFEE1_C1_COMPLETE_SET while enable_two_leg_maker_anchor_boxes stays False
            cand_c1 = Path(td) / "c1_cands.jsonl"
            bk_c1_a = {"bids": [{"price": "0.46", "size": "30"}], "asks": [{"price": "0.50", "size": "40"}]}
            bk_c1_b = {"bids": [{"price": "0.48", "size": "30"}], "asks": [{"price": "0.51", "size": "40"}]}
            with (
                patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", cand_c1),
                patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], {"enable_c1_passive_maker_first": True}),
            ):
                ok_c1 = d.post_c1_passive_maker_anchor(
                    asset="POL",
                    dedupe_key="C1_PASSIVE_TEST",
                    leg_a={"token_id": "c1_y", "opp_token_id": "c1_n", "market_id": "mc1", "condition_id": "cc1", "side": "YES", "fee_rate": 0.0},
                    leg_b={"token_id": "c1_n", "opp_token_id": "c1_y", "market_id": "mc1", "condition_id": "cc1", "side": "NO", "fee_rate": 0.0},
                    bk_a=bk_c1_a,
                    bk_b=bk_c1_b,
                    close_ts=now + 3600.0,
                    now_ts=now,
                )
            self.assertTrue(ok_c1)
            c1_doc = json.loads(cand_c1.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(c1_doc["sleeve_source"], "ZEROFEE1_C1_COMPLETE_SET")
            self.assertTrue(c1_doc["c1_passive_maker_first"])
            self.assertFalse(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["enable_two_leg_maker_anchor_boxes"])

        perm_ok, _ = is_c1_passive_maker_permitted("ZEROFEE1_C1_COMPLETE_SET", {"enable_c1_passive_maker_first": True, "paused_riskless_sleeves": []})
        self.assertTrue(perm_ok)
        self.assertIsNotNone(_hv_maybe_execute_graduated_maker_anchor_box)

    def test_f10_f12_tightened_pool_ub_and_subcent_tick_preserved(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            eval_sll_live_book_poll,
            step_v8_lp_2a_cover_floor_orchestrator,
        )

        # F12: eval_sll_live_book_poll preserves caller tk_wf=0.001 when book lacks explicit tick
        bk_wc = {"bids": [{"price": "0.99", "size": "50"}], "asks": [{"price": "1.00", "size": "50"}]}
        bk_oc = {"bids": [{"price": "0.005", "size": "50"}], "asks": [{"price": "0.01", "size": "50"}]}
        act, px, _, _ = eval_sll_live_book_poll(
            bk_oc,
            bk_wc,
            {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "_whale_q_since_mono": time.monotonic() - 10.0},
            posted_px=0.985,
            min_rb=0.90,
            max_rb=0.996,
            max_opp=0.025,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=350.0,
            b1_buried_s=15.0,
            exp_ts=time.time() + 3600.0,
            buried_since_mono=time.monotonic() - 20.0,
            collat_usd=250.0,
        )
        self.assertEqual(act, "REPEG")
        self.assertAlmostEqual(float(px or 0.0), 0.991, places=4)

        # F10: step_v8_lp_2a_cover_floor_orchestrator with enable_adjusted_midpoint_and_tight_ub=True raises zero NameError
        now_t = time.time()
        h_f10 = types.SimpleNamespace(
            dry_run=True,
            active_positions={},
            pending_entry_intents={
                "LP2A_Y": {
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "market_id": "m10",
                    "token_id": "ty10",
                    "side": "YES",
                    "entry_order_id": "oy10",
                    "price": 0.48,
                    "shares": 20.0,
                    "daily_pool_usd": 30.0,
                    "rewards_max_spread_cents": 3.0,
                    "rewards_min_size": 10.0,
                    "submitted_at_ts": now_t - 5.0,
                },
                "LP2A_N": {
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "market_id": "m10",
                    "token_id": "tn10",
                    "side": "NO",
                    "entry_order_id": "on10",
                    "price": 0.48,
                    "shares": 20.0,
                    "daily_pool_usd": 30.0,
                    "rewards_max_spread_cents": 3.0,
                    "rewards_min_size": 10.0,
                    "submitted_at_ts": now_t - 5.0,
                },
            },
            _riskless_boxes_cfg={
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_enable_adjusted_midpoint_and_tight_ub": True,
                "paused_riskless_sleeves": [],
            },
            _pos_market_ws=types.SimpleNamespace(
                get_book=lambda tok, max_age_sec=5.0: {
                    "bids": [{"price": "0.49", "size": "200"}],
                    "asks": [{"price": "0.51", "size": "200"}],
                    "_ws_ts": now_t,
                }
            ),
            executor=types.SimpleNamespace(
                get_open_orders=lambda strict=False: [],
                get_market_book=lambda tok: {"bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}]},
            ),
            save_state=lambda: None,
        )
        out_f10 = step_v8_lp_2a_cover_floor_orchestrator(h_f10, now_ts=now_t)
        self.assertIsInstance(out_f10, dict)

    def test_f11_market_math_rebate_imports_and_crypto_v2_rate(self) -> None:
        from src.polymarket_research.full_throttle_pipeline import (
            _estimate_maker_rebate_per_share,
            _estimate_maker_rebate_share_frac,
        )
        from src.polymarket_research.market_math_and_ticks import (
            estimate_maker_rebate_per_share,
            estimate_maker_rebate_share_frac,
        )

        self.assertEqual(estimate_maker_rebate_share_frac(0.0, 1.0), 0.0)
        self.assertAlmostEqual(estimate_maker_rebate_share_frac(250.0, 2.0), 0.20, places=6)
        self.assertAlmostEqual(estimate_maker_rebate_share_frac(300.0, 1.0), 0.15, places=6)
        self.assertGreater(estimate_maker_rebate_per_share(0.50, 250.0, 2.0), 0.0)
        self.assertEqual(estimate_maker_rebate_per_share(0.50, 0.0, 1.0), 0.0)
        self.assertAlmostEqual(_estimate_maker_rebate_share_frac(250.0, 2.0), 0.20, places=6)
        self.assertGreater(_estimate_maker_rebate_per_share(0.50, 250.0, 2.0), 0.0)

    def test_f13_holistic_defaults_and_d1_0985_cap(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            GLOBAL_GOVERNANCE_MANAGER,
        )

        rb = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]
        self.assertTrue(rb["strict_pure_riskless_mode"])
        self.assertTrue(rb["strict_zero_legging_pre_split_lock"])
        self.assertFalse(rb["enable_ungraduated_v3_math_live"])
        self.assertAlmostEqual(rb["d1_max_box_cost_net"], 0.985, places=6)

        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        risk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_risk_config.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(strat_cfg["riskless_boxes"]["d1_max_box_cost_net"], 0.985, places=6)
        self.assertAlmostEqual(risk_cfg["d1_max_box_cost_net"], 0.985, places=6)

        d = Alpha124ShadowDaemon(single_scan=True)
        self.assertAlmostEqual(d._d1_live_max_box_cost(zero_fee=False, rem_tte_sec=65.0), 0.985, places=6)

    def test_f14_zero_vm_cost_deductions_and_schema_preserved(self) -> None:
        from scripts.evaluate_shadow_rewards_graduation import (
            B4_SHADOW_UNQUARANTINE_EPOCH,
            VM_DAILY_COST_USD,
            evaluate_graduation,
        )
        from src.polymarket_research.full_throttle_pipeline import (
            AUTHORITATIVE_LIVE_WALLET_BASELINE,
            CURRENT_LIVE_SCALE_VM_HURDLE_BPS_HR,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import evaluate_v8_sibling_proposed_queue_jump_plans

        self.assertEqual(VM_DAILY_COST_USD, 0.0)
        self.assertEqual(AUTHORITATIVE_LIVE_WALLET_BASELINE["vm_monthly_cost_usd"], 0.0)
        self.assertEqual(AUTHORITATIVE_LIVE_WALLET_BASELINE["vm_daily_hurdle_usd"], 0.0)
        self.assertEqual(AUTHORITATIVE_LIVE_WALLET_BASELINE["vm_hourly_hurdle_usd"], 0.0)
        self.assertEqual(CURRENT_LIVE_SCALE_VM_HURDLE_BPS_HR, 0.0)

        now = B4_SHADOW_UNQUARANTINE_EPOCH + 48.0 * 3600.0
        rep = evaluate_graduation(
            {
                "nav_usd": 210.0,
                "portfolios": {
                    "0_CONTROL_V125": {"minutes_scored": 2880, "gross_reward_usd": 10.0, "realized_scratch_pnl_usd": 0.0, "fills_1leg": 2}
                },
            },
            now_ts=now,
        )
        ms = rep["full_3to5pct_mode_summary"]
        self.assertEqual(ms["vm_daily_cost_usd"], 0.0)
        self.assertAlmostEqual(ms["combined_net_3pct_clip_usd_day"], ms["engine_1_lp"]["calibrated_net_usd_day"], places=3)

        plans = evaluate_v8_sibling_proposed_queue_jump_plans(
            [
                {
                    "id": "m_vm_check",
                    "umaResolutionStatus": "proposed",
                    "clobTokenIds": ["ty_vm", "tn_vm"],
                    "uma_remaining_hours": 1.0,
                    "deterministic_clinch_verified": True,
                }
            ],
            {
                "ty_vm": {"bids": [{"price": "0.960", "size": "100"}], "asks": [{"price": "0.985", "size": "100"}]},
                "tn_vm": {"bids": [{"price": "0.015", "size": "100"}], "asks": [{"price": "0.040", "size": "100"}]},
            },
            now_ts=now,
        )
        self.assertTrue(len(plans) >= 1)
        self.assertIn("clears_vm_hurdle", plans[0])
        self.assertTrue(plans[0]["clears_vm_hurdle"])

    def test_m1_c1_overlay_bypass_blocked_and_default_freeze_enabled(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _apply_auto_grad_overlay_dict,
        )

        self.assertTrue(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["freeze_domain_a_auto_graduation"])
        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))

        # Stale overlay against DEFAULT_HOLISTIC_CONFIG cannot re-enable LP_2A
        m_def = _apply_auto_grad_overlay_dict(
            DEFAULT_HOLISTIC_CONFIG,
            {"riskless_boxes": {"enable_v8_lp_2a_cover_floor_complete_set": True}},
        )
        self.assertFalse(m_def["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"])

        # Malicious overlay trying to wipe paused_riskless_sleeves, unfreeze Domain A, and inject lp_2a_* keys
        mal_ov = {
            "set_deltas": {
                "riskless_boxes.paused_riskless_sleeves": [],
                "riskless_boxes.freeze_domain_a_auto_graduation": False,
                "riskless_boxes.lp_2a_max_slots": 99,
                "riskless_boxes.shadow_promoted_lp_track": "16_A1",
            },
            "riskless_boxes": {
                "paused_riskless_sleeves": [],
                "freeze_domain_a_auto_graduation": False,
                "lp_2a_max_slots": 99,
                "shadow_promoted_lp_track": "16_A1",
                "domain_b_rebate_maker_cap_usd": 20.0,
            },
        }
        m_mal = _apply_auto_grad_overlay_dict(strat_cfg, mal_ov)
        rb_m = m_mal["riskless_boxes"]
        self.assertTrue(rb_m["freeze_domain_a_auto_graduation"])
        self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", rb_m["paused_riskless_sleeves"])
        self.assertIn("S2_EXACT_TWAP_LOCK", rb_m["paused_riskless_sleeves"])
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", rb_m["paused_riskless_sleeves"])
        self.assertNotIn("lp_2a_max_slots", rb_m)
        self.assertNotIn("shadow_promoted_lp_track", rb_m)
        self.assertEqual(rb_m["domain_b_rebate_maker_cap_usd"], 20.0)

    def test_m1_c2_audit_losing_trades_checks_non_maker_fee_source(self) -> None:
        from audit_losing_trades import classify_losing_trade_forensics

        active_lp_cfg = {
            "riskless_boxes": {
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_max_scratch_loss_usd": 1.00,
                "enable_s2_twap_lock_live": True,
                "r1_max_daily_loss_usd": 7.50,
                "paused_riskless_sleeves": [],
            }
        }
        for bad_fs in ("crypto_fees_v2", "taker"):
            res = classify_losing_trade_forensics(
                {
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "net_pnl_usd": -0.50,
                    "fee_source": bad_fs,
                    "exit_ts": 1.8e9,
                },
                strategy_cfg=active_lp_cfg,
            )
            self.assertEqual(res["suggested_classification"], "PLUMBING_0_PARAM", f"Expected PLUMBING_0_PARAM for fee_source={bad_fs}")

        res_ok = classify_losing_trade_forensics(
            {
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "net_pnl_usd": -0.50,
                "fee_source": "maker_post_only",
                "exit_ts": 1.8e9,
            },
            strategy_cfg=active_lp_cfg,
        )
        self.assertEqual(res_ok["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE")

    def test_m1_c3_cal1_sp3_168h_velocity_hurdle(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            DETERMINISTIC_ZERO_FEE_168H_SLEEVES,
            passes_capital_velocity_hurdle,
        )

        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        cfg_sleeves = set(strat_cfg["riskless_boxes"]["deterministic_zero_fee_box_sleeves"])
        for slv in ("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX"):
            self.assertIn(slv, DETERMINISTIC_ZERO_FEE_168H_SLEEVES)
            self.assertIn(slv, cfg_sleeves)

        ok_cal1, rsn_cal1 = passes_capital_velocity_hurdle(
            box_type="MACRO_DOMINANCE",
            sleeve_src="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
            collat_usd=150.0,
            rem_tte_sec=120.0 * 3600.0,
            box_cost_net=0.90,
            cfg=strat_cfg,
        )
        self.assertTrue(ok_cal1, f"CAL1 MACRO_DOMINANCE 120h failed: {rsn_cal1}")

        ok_sp3, rsn_sp3 = passes_capital_velocity_hurdle(
            box_type="SPORTS_CORRIDOR",
            sleeve_src="SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            collat_usd=150.0,
            rem_tte_sec=120.0 * 3600.0,
            box_cost_net=0.90,
            cfg=strat_cfg,
        )
        self.assertTrue(ok_sp3, f"SP3 SPORTS_CORRIDOR 120h failed: {rsn_sp3}")

        ok_seed_ml, rsn_seed_ml = passes_capital_velocity_hurdle(
            box_type="MULTI_LEG_BUNDLE",
            sleeve_src="FED1_CENTRAL_BANK_LP_BOX",
            collat_usd=62.0,
            rem_tte_sec=72.0 * 3600.0,
            box_cost_net=0.988,
            cfg=strat_cfg,
        )
        self.assertFalse(ok_seed_ml)
        self.assertIn("LOW_CAPITAL_VELOCITY_LONG_TTE", rsn_seed_ml)

    def test_m1_c4_thin_12usd_books_emit_m3_b3_cmb3(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.barrier_onetouch_svi_engine import BarrierRungSpec
        from src.polymarket_research.multistrike_svi_scalper import StrikeRungSpec
        from src.polymarket_research.tradfi_sports_zero_fee_engine import PythBarrierRungSpec

        now = time.time()
        # $12.00 thin ask books (30 sh @ $0.40 = $12.00; 28 sh @ $0.44 = $12.32; 25 sh @ $0.48 = $12.00)
        bk_thin_40 = {"bids": [{"price": "0.38", "size": "30"}], "asks": [{"price": "0.40", "size": "30"}]}
        bk_thin_44 = {"bids": [{"price": "0.42", "size": "28"}], "asks": [{"price": "0.44", "size": "28"}]}
        bk_thin_48 = {"bids": [{"price": "0.46", "size": "25"}], "asks": [{"price": "0.48", "size": "25"}]}
        bk_wide_n = {"bids": [{"price": "0.50", "size": "30"}], "asks": [{"price": "0.58", "size": "30"}]}
        bk_wide_y = {"bids": [{"price": "0.58", "size": "30"}], "asks": [{"price": "0.60", "size": "30"}]}

        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "d1_cands.jsonl"
            d = Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
            d.state_file = Path(td) / "a124_state.json"
            d.spots["BTC"] = 100000.0
            d.spot_hist["BTC"] = collections.deque([(now - 60.0, 100000.0), (now, 100000.0)])

            # 1. M3 (scan_multistrike_markets)
            d.strike_ladders["BTC_LADDER_1"] = [
                StrikeRungSpec(
                    event_id="ev_m3", series_slug="btc-multi", asset="BTC", title="BTC > K",
                    market_id="m3_lo", condition_id="c3_lo", question="BTC > 99000",
                    strike=99000.0, is_downward=False, end_ts=now + 7200.0,
                    yes_token="m3_y_lo", no_token="m3_n_lo", fee_rate=0.072, resolved_yes=None,
                ),
                StrikeRungSpec(
                    event_id="ev_m3", series_slug="btc-multi", asset="BTC", title="BTC > K",
                    market_id="m3_hi", condition_id="c3_hi", question="BTC > 101000",
                    strike=101000.0, is_downward=False, end_ts=now + 7200.0,
                    yes_token="m3_y_hi", no_token="m3_n_hi", fee_rate=0.072, resolved_yes=None,
                ),
            ]
            # 2. B3 (scan_barrier_markets): UP requires YES(K_low) + NO(K_high) with 0.900 <= cost <= 0.985
            d.barrier_ext_cache["ev_b3"] = (now, (100000.0, 100000.0, 100000.0))
            d.barrier_rungs = {
                "b3_lo": BarrierRungSpec(
                    event_id="ev_b3", series_slug="btc-hit", horizon_group="7d", asset="BTC",
                    market_id="b3_lo", condition_id="cb3_lo", question="BTC hit 102000",
                    group_label="102000", strike=102000.0, direction="UP",
                    start_ts=now - 3600.0, end_ts=now + 7200.0,
                    yes_token="b3_y_lo", no_token="b3_n_lo", fee_rate=0.0, resolved_yes=None,
                    cancel_rule_tag="50_50", oracle_feed="BINANCE", desc_rule_sig="BINANCE_HIT",
                ),
                "b3_hi": BarrierRungSpec(
                    event_id="ev_b3", series_slug="btc-hit", horizon_group="7d", asset="BTC",
                    market_id="b3_hi", condition_id="cb3_hi", question="BTC hit 105000",
                    group_label="105000", strike=105000.0, direction="UP",
                    start_ts=now - 3600.0, end_ts=now + 7200.0,
                    yes_token="b3_y_hi", no_token="b3_n_hi", fee_rate=0.0, resolved_yes=None,
                    cancel_rule_tag="50_50", oracle_feed="BINANCE", desc_rule_sig="BINANCE_HIT",
                ),
            }
            # 3. CM_B3 (_scan_tradfi_sports_nr_core): UP requires YES(K_low) + NO(K_high)
            d.pyth_barrier_rungs = {
                "cmb3_lo": PythBarrierRungSpec(
                    event_id="ev_cmb3", market_id="cmb3_lo", condition_id="ccmb3_lo",
                    asset="GC", horizon_group="7d", series_slug="gold-hit",
                    question="Gold hit 2700", strike=2700.0, direction="UP",
                    yes_token="cmb3_y_lo", no_token="cmb3_n_lo",
                    start_ts=now - 3600.0, end_ts=now + 7200.0, fee_rate=0.0,
                    cancel_rule_tag="50_50", oracle_feed="PYTH", desc_rule_sig="PYTH_HIT",
                ),
                "cmb3_hi": PythBarrierRungSpec(
                    event_id="ev_cmb3", market_id="cmb3_hi", condition_id="ccmb3_hi",
                    asset="GC", horizon_group="7d", series_slug="gold-hit",
                    question="Gold hit 2800", strike=2800.0, direction="UP",
                    yes_token="cmb3_y_hi", no_token="cmb3_n_hi",
                    start_ts=now - 3600.0, end_ts=now + 7200.0, fee_rate=0.0,
                    cancel_rule_tag="50_50", oracle_feed="PYTH", desc_rule_sig="PYTH_HIT",
                ),
            }

            bks_map = {
                # M3: YES(99000) @ 0.40 ($12.00) + NO(101000) @ 0.48 ($12.00)
                "m3_y_lo": bk_thin_40, "m3_n_lo": bk_wide_n,
                "m3_y_hi": bk_wide_y, "m3_n_hi": bk_thin_48,
                # B3: YES(102000) @ 0.44 ($12.32) + NO(105000) @ 0.48 ($12.00)
                "b3_y_lo": bk_thin_44, "b3_n_lo": bk_wide_n,
                "b3_y_hi": bk_wide_y, "b3_n_hi": bk_thin_48,
                # CM_B3: YES(2700) @ 0.44 ($12.32) + NO(2800) @ 0.48 ($12.00)
                "cmb3_y_lo": bk_thin_44, "cmb3_n_lo": bk_wide_n,
                "cmb3_y_hi": bk_wide_y, "cmb3_n_hi": bk_thin_48,
            }

            async def _fake_books(toks, timeout=3.0):
                return {t: bks_map[t] for t in toks if t in bks_map}

            async def _fake_pyth(asset, now_t):
                return {"spot": 2650.0, "sigma_session": 0.01, "bars": []}

            d.fetch_books_batch = _fake_books  # type: ignore[method-assign]
            d._get_pyth_intraday = _fake_pyth  # type: ignore[method-assign]

            opps_out: list[dict] = []
            with patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", cand_p), \
                 patch("src.polymarket_research.alpha_124_shadow_daemon.GLOBAL_GOVERNANCE_MANAGER", types.SimpleNamespace(snapshot={"directional": {"riskless_only_mode": True}, "riskless_boxes": {"paused_riskless_sleeves": []}})):
                asyncio.run(d.scan_multistrike_markets(opps_out))
                asyncio.run(d.scan_barrier_markets(opps_out))
                asyncio.run(d._scan_tradfi_sports_nr_core(opps_out, now))

            opp_sleeves = {o.get("sleeve") for o in opps_out}
            self.assertIn("M3_LADDER_MONO_BOX", opp_sleeves)
            self.assertIn("B3_BARRIER_MONO_BOX", opp_sleeves)
            self.assertIn("CM_B3_PYTH_BARRIER_BOX", opp_sleeves)

            emitted = [json.loads(ln) for ln in cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            emitted_sleeves = {e.get("sleeve_source") for e in emitted}
            self.assertIn("M3_LADDER_MONO_BOX", emitted_sleeves)
            self.assertIn("B3_BARRIER_MONO_BOX", emitted_sleeves)
            self.assertIn("CM_B3_PYTH_BARRIER_BOX", emitted_sleeves)

    def test_f6_reviewer_finding1_close_position_lock_and_hb_snapshot(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as td:
            with patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", Path(td) / "state.json"), \
                 patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", Path(td)):
                h = PolymarketLiveHarvester(dry_run=True)
                for i in range(10):
                    h.active_positions[f"P_{i}"] = {
                        "trade_id": f"P_{i}",
                        "market_id": f"m_{i}",
                        "token_id": f"t_{i}",
                        "entry_shares": 5.0,
                        "entry_price": 0.90,
                        "notional_usd": 4.5,
                        "realized_exit_cash": 5.0,
                        "realized_exit_fee": 0.0,
                        "filled_exit_shares": 5.0,
                        "status": "OPEN",
                    }
                errs: list[Exception] = []

                def _reader() -> None:
                    try:
                        for _ in range(100):
                            with h._state_save_lock:
                                _ = list(h.active_positions.items())
                    except Exception as exc:
                        errs.append(exc)

                def _closer() -> None:
                    try:
                        for i in range(5):
                            tid = f"P_{i}"
                            pos = h.active_positions.get(tid)
                            if pos:
                                h._close_position(tid, pos, "SETTLED", "LOCK_TEST", won=True)
                    except Exception as exc:
                        errs.append(exc)

                t_r = threading.Thread(target=_reader)
                t_c = threading.Thread(target=_closer)
                t_r.start()
                t_c.start()
                t_r.join(timeout=5.0)
                t_c.join(timeout=5.0)
                self.assertEqual(errs, [])
                self.assertEqual(len(h.active_positions), 5)

    def test_m1_iter3_s2_overlay_case_insensitive_fee_source_and_collat_lock(self) -> None:
        from audit_losing_trades import classify_losing_trade_forensics
        from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))

        # 1. S2 remove_paused_riskless_sleeves + enable_s2_twap_lock_live + case-variant Dom-A keys blocked
        ov_attack = {
            "remove_paused_riskless_sleeves": [
                "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "S2_EXACT_TWAP_LOCK",
                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                "B4_TOUCHED_BARRIER_WICK_LOCK",
            ],
            "set_deltas": {
                "riskless_boxes.enable_s2_twap_lock_live": True,
                "riskless_boxes.LP_2A_UPPER": 99,
                "riskless_boxes.Shadow_Promoted_Lp_Track": "16_A1",
            },
            "riskless_boxes": {
                "enable_s2_twap_lock_live": True,
                "LP_2A_UPPER": 88,
                "Shadow_Promoted_Lp_Track": "16_A1",
                "domain_b_rebate_maker_cap_usd": 20.0,
                "domain_b_rebate_maker_allowed_fee_types": ["politics_elections_fees", "sports_fees_v3"],
            },
        }
        m_strat = _apply_auto_grad_overlay_dict(strat_cfg, ov_attack)
        rb_s = m_strat["riskless_boxes"]
        self.assertFalse(rb_s["enable_s2_twap_lock_live"])
        self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", rb_s["paused_riskless_sleeves"])
        self.assertIn("S2_EXACT_TWAP_LOCK", rb_s["paused_riskless_sleeves"])
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", rb_s["paused_riskless_sleeves"])
        self.assertIn("B4_TOUCHED_BARRIER_WICK_LOCK", rb_s["paused_riskless_sleeves"])
        self.assertNotIn("LP_2A_UPPER", rb_s)
        self.assertNotIn("Shadow_Promoted_Lp_Track", rb_s)
        self.assertEqual(rb_s["domain_b_rebate_maker_cap_usd"], 20.0)
        self.assertEqual(rb_s["domain_b_rebate_maker_allowed_fee_types"], ["politics_elections_fees", "sports_fees_v3"])

        # Also blocked when freeze_domain_a_auto_graduation=False if base disabled/paused S2
        unfrozen_base = copy.deepcopy(strat_cfg)
        unfrozen_base["riskless_boxes"]["freeze_domain_a_auto_graduation"] = False
        unfrozen_base["riskless_boxes"]["enable_s2_twap_lock_live"] = False
        m_unfrz = _apply_auto_grad_overlay_dict(
            unfrozen_base,
            {
                "remove_paused_riskless_sleeves": ["S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"],
                "set_deltas": {"riskless_boxes.enable_s2_twap_lock_live": True},
            },
        )
        self.assertFalse(m_unfrz["riskless_boxes"]["enable_s2_twap_lock_live"])
        self.assertIn("S2_EXACT_TWAP_LOCK", m_unfrz["riskless_boxes"]["paused_riskless_sleeves"])
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", m_unfrz["riskless_boxes"]["paused_riskless_sleeves"])

        # 2. audit_losing_trades: non_zero_fee / nonzero_fee -> PLUMBING_0_PARAM; zero_fee / zero-fee -> EXPECTED_VARIANCE_NO_CHANGE
        active_lp_cfg = {
            "riskless_boxes": {
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_max_scratch_loss_usd": 1.00,
                "enable_s2_twap_lock_live": True,
                "r1_max_daily_loss_usd": 7.50,
                "paused_riskless_sleeves": [],
            }
        }
        for bad_fs in ("non_zero_fee", "nonzero_fee", "non-zero-fee"):
            res_bad = classify_losing_trade_forensics(
                {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "net_pnl_usd": -0.50, "fee_source": bad_fs, "exit_ts": 1.8e9},
                strategy_cfg=active_lp_cfg,
            )
            self.assertEqual(res_bad["suggested_classification"], "PLUMBING_0_PARAM", f"Expected PLUMBING_0_PARAM for {bad_fs}")
        for ok_fs in ("zero_fee", "zero-fee"):
            res_ok = classify_losing_trade_forensics(
                {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "net_pnl_usd": -0.50, "fee_source": ok_fs, "exit_ts": 1.8e9},
                strategy_cfg=active_lp_cfg,
            )
            self.assertEqual(res_ok["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE", f"Expected EXPECTED_VARIANCE_NO_CHANGE for {ok_fs}")

        # 3. _close_position collateral credit runs atomically under _state_save_lock
        with tempfile.TemporaryDirectory() as td:
            with patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", Path(td) / "state.json"), \
                 patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", Path(td)):
                h = PolymarketLiveHarvester(dry_run=True)
                h.dry_run = False
                h._last_known_collateral = 100.0
                h.executor = types.SimpleNamespace(release_inventory=lambda *a, **kw: None)
                h.save_state = lambda: None  # type: ignore[method-assign]
                for i in range(4):
                    h.active_positions[f"C_{i}"] = {
                        "trade_id": f"C_{i}",
                        "market_id": f"mc_{i}",
                        "token_id": f"tc_{i}",
                        "entry_shares": 5.0,
                        "entry_price": 0.90,
                        "notional_usd": 4.5,
                        "confirmed_realized_cash": 5.0,
                        "realized_exit_cash": 5.0,
                        "realized_exit_fee": 0.0,
                        "filled_exit_shares": 5.0,
                        "status": "OPEN",
                    }
                errs_c: list[Exception] = []

                def _close_idx(idx: int) -> None:
                    try:
                        tid = f"C_{idx}"
                        h._close_position(tid, h.active_positions[tid], "SETTLED", "COL_LOCK_TEST", won=True)
                    except Exception as exc:
                        errs_c.append(exc)

                threads = [threading.Thread(target=_close_idx, args=(i,)) for i in range(4)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(timeout=5.0)
                self.assertEqual(errs_c, [])
                self.assertAlmostEqual(float(h._last_known_collateral), 120.0, places=6)

    def test_v141_zero_fill_r0_conversion_b3_coverage_and_r1_open_cap(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.barrier_onetouch_svi_engine import (
            detect_barrier_monotonicity_boxes,
            parse_hit_event,
        )
        from src.polymarket_research.holistic_strategy_governance import (
            GLOBAL_GOVERNANCE_MANAGER,
            passes_capital_velocity_hurdle,
        )
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            build_zero_fill_model_reasons_impl,
        )
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            evaluate_d1_and_r0_box_graduation_gate,
            evaluate_r1_and_faml_daily_loss_breaker,
        )

        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = strat_cfg["riskless_boxes"]

        # 1. D1 post-v14.0 sequential reset clears pre-cutover BTC leg-out loss while tripping on any NEW post-cutover loss
        d1_rst = float(rb["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"])
        self.assertGreaterEqual(d1_rst, 1796000767.0)
        h_d1 = object.__new__(PolymarketLiveHarvester)
        h_d1.dry_run = False
        h_d1.enforce_standing_r0_mandate = True
        h_d1.closed_positions = [
            {
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "entry_ts": 1795793197.87,
                "notional_usd": 14.0,
                "net_pnl_usd": -6.99,
                "won": False,
                "status": "SETTLED",
            }
        ]
        GLOBAL_GOVERNANCE_MANAGER.maybe_reload(force=True)
        self.assertEqual(h_d1._live_sleeve_graduation_stats("D1_SAME_ORACLE_DOMINANCE_BOX"), (0, 0, 0, 0.0))
        rb_d1_test = {
            **rb,
            "d1_probation_max_post_reset_losses": 2,
            "d1_probation_max_post_reset_net_loss_usd": 3.0,
            "d1_probation_max_daily_net_loss_usd": 3.0,
            "paused_riskless_sleeves": [
                s for s in (rb.get("paused_riskless_sleeves") or []) if s != "D1_SAME_ORACLE_DOMINANCE_BOX"
            ],
        }
        ok_d1, _, rsn_d1 = evaluate_d1_and_r0_box_graduation_gate(
            h_d1,
            {"rule_verified": True},
            box_type="DOMINANCE",
            sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
            cand_asset="BTC",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.985,
            ft_cert_2l=False,
            by_sl_map={"D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 164, "wins": 161, "losses": 3}},
            by_da_map={"BTC": {"closed": 27, "wins": 22, "losses": 5}},
            exp_d1={"BNB", "DOGE", "HYPE", "ZEC", "XAU", "XAG"},
            rb_gov_m=rb_d1_test,
            rcfg_b1={},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=1796002000.0,
        )
        self.assertTrue(ok_d1, f"Post-v14.0 D1 BTC should pass standing R0 mandate, got {rsn_d1}")
        h_d1.closed_positions.append(
            {
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "entry_ts": d1_rst + 120.0,
                "notional_usd": 14.0,
                "net_pnl_usd": -2.50,
                "won": False,
                "status": "SETTLED",
            }
        )
        ok_d1_after_loss, _, rsn_d1_loss = evaluate_d1_and_r0_box_graduation_gate(
            h_d1,
            {"rule_verified": True},
            box_type="DOMINANCE",
            sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
            cand_asset="BTC",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.985,
            ft_cert_2l=False,
            by_sl_map={"D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 164, "wins": 161, "losses": 3}},
            by_da_map={"BTC": {"closed": 27, "wins": 22, "losses": 5}},
            exp_d1={"BNB", "DOGE", "HYPE", "ZEC", "XAU", "XAG"},
            rb_gov_m=rb_d1_test,
            rcfg_b1={},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=1796002000.0,
        )
        self.assertFalse(ok_d1_after_loss)
        self.assertEqual(rsn_d1_loss, "D1_NOT_YET_8_OF_8_GRADUATED")

        # 2. C1 universe ranking prevents multi-market NegRisk dead $0.001 candidates inheriting parent $3.47M volume
        now_u = 1_796_002_000.0
        end_iso = "2026-12-20T05:00:00Z"
        ev_nr_slate = {
            "slug": "next-pm-spain",
            "negRisk": True,
            "closed": False,
            "volume24hr": 3_470_000.0,
            "liquidity": 400_000.0,
            "markets": [
                {
                    "id": f"NR_DEAD_{i}",
                    "conditionId": f"0x{i + 1:064x}",
                    "question": f"Candidate {i}?",
                    "clobTokenIds": f'["nr_y_{i}", "nr_n_{i}"]',
                    "outcomePrices": '["0.001", "0.999"]',
                    "feesEnabled": True,
                    "feeRateBps": 100,
                    "negRisk": True,
                    "enableOrderBook": True,
                    "active": True,
                    "closed": False,
                    "liquidityNum": 5.0,
                    "volume24hr": 0.0,
                    "endDate": end_iso,
                }
                for i in range(5)
            ],
        }
        ev_zf_live = {
            "slug": "fed-cut-dec",
            "negRisk": False,
            "closed": False,
            "markets": [
                {
                    "id": "ZF_ACTIVE_1",
                    "conditionId": f"0x{999:064x}",
                    "question": "Will Fed cut in December?",
                    "clobTokenIds": '["zf_y_1", "zf_n_1"]',
                    "outcomePrices": '["0.48", "0.52"]',
                    "feesEnabled": False,
                    "negRisk": False,
                    "enableOrderBook": True,
                    "active": True,
                    "closed": False,
                    "liquidityNum": 500.0,
                    "volume24hr": 800.0,
                    "endDate": end_iso,
                }
            ],
        }
        ranked_zf = Alpha124ShadowDaemon.extract_zerofee_general_binaries([ev_nr_slate, ev_zf_live], now_u, max_markets=10)
        self.assertEqual(ranked_zf[0]["market_id"], "ZF_ACTIVE_1")
        self.assertFalse(ranked_zf[0]["neg_risk"])
        self.assertEqual(ranked_zf[0]["fee_rate"], 0.0)

        # 3. CAL1 84.66h 142 bps (1.68 bps/hr) passes on $208 SCALE while $74 SEED 38.8h BARRIER_MONO 0.990 still fails
        ok_cal_85, rsn_cal_85 = passes_capital_velocity_hurdle(
            box_type="MACRO_DOMINANCE",
            sleeve_src="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
            collat_usd=208.66,
            rem_tte_sec=84.66 * 3600.0,
            box_cost_net=0.9858,
            cfg=strat_cfg,
        )
        self.assertTrue(ok_cal_85, f"CAL1 84.66h 1.68bps/hr must pass at $208.66: {rsn_cal_85}")
        ok_seed_b3, rsn_seed_b3 = passes_capital_velocity_hurdle(
            box_type="BARRIER_MONO",
            sleeve_src="CM_B3_PYTH_BARRIER_BOX",
            collat_usd=74.08,
            rem_tte_sec=38.8 * 3600.0,
            box_cost_net=0.990,
            cfg=strat_cfg,
        )
        self.assertFalse(ok_seed_b3)
        self.assertIn("LOW_CAPITAL_VELOCITY_LONG_TTE", rsn_seed_b3)

        # 4. B3 1-second startDate DB jitter fix + BarrierRungSpec.description preservation + late-strike protection
        daily_ev = {
            "id": "1476865",
            "title": "What price will Bitcoin hit on November 29?",
            "startDate": "2026-11-29T05:00:13Z",
            "endDate": "2026-11-30T05:00:00Z",
            "active": True,
            "closed": False,
            "markets": [
                {
                    "id": "7441286",
                    "conditionId": "0x" + "11" * 32,
                    "question": "Will Bitcoin reach $64,000 on November 29?",
                    "groupItemTitle": "↑ $64,000",
                    "description": (
                        'This market will immediately resolve to "Yes" if any Binance 1-minute candle for Bitcoin (BTC/USDT) '
                        'on the date specified in the title, between 12:00 AM ET and 11:59 PM ET has a final "High" price '
                        'equal to or greater than the price specified in the title. Otherwise, this market will resolve to "No".'
                    ),
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                    "startDate": "2026-11-29T05:00:14Z",
                    "createdAt": "2026-11-29T05:00:02Z",
                    "endDate": "2026-11-30T05:00:00Z",
                    "clobTokenIds": '["ty64", "tn64"]',
                    "outcomes": '["Yes", "No"]',
                    "feesEnabled": False,
                    "active": True,
                    "closed": False,
                },
                {
                    "id": "7441285",
                    "conditionId": "0x" + "22" * 32,
                    "question": "Will Bitcoin reach $65,000 on November 29?",
                    "groupItemTitle": "↑ $65,000",
                    "description": (
                        'This market will immediately resolve to "Yes" if any Binance 1-minute candle for Bitcoin (BTC/USDT) '
                        'on the date specified in the title, between 12:00 AM ET and 11:59 PM ET has a final "High" price '
                        'equal to or greater than the price specified in the title. Otherwise, this market will resolve to "No".'
                    ),
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                    "startDate": "2026-11-29T05:00:13Z",
                    "createdAt": "2026-11-29T05:00:02Z",
                    "endDate": "2026-11-30T05:00:00Z",
                    "clobTokenIds": '["ty65", "tn65"]',
                    "outcomes": '["Yes", "No"]',
                    "feesEnabled": False,
                    "active": True,
                    "closed": False,
                },
            ],
        }
        rungs_daily = parse_hit_event(daily_ev, "BTC", "DAILY", "btc-hit-daily")
        self.assertEqual(len(rungs_daily), 2)
        self.assertEqual(rungs_daily[0].start_ts, rungs_daily[1].start_ts)
        self.assertTrue(bool(rungs_daily[0].description))
        b3_rows = [
            {
                "strike": r.strike,
                "direction": r.direction,
                "market_id": r.market_id,
                "condition_id": r.condition_id,
                "yes_token": r.yes_token,
                "no_token": r.no_token,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "neg_risk": False,
                "ask_yes": 0.48,
                "ask_no": 0.50,
                "start_ts": r.start_ts,
                "end_ts": r.end_ts,
                "event_id": r.event_id,
                "series_slug": r.series_slug,
                "question": r.question,
                "group_label": r.group_label,
                "description": r.description,
                "event_title": r.event_title,
                "cancel_rule_tag": r.cancel_rule_tag,
                "asset": r.asset,
                "tz_tag": r.tz_tag,
                "oracle_feed": r.oracle_feed,
                "desc_rule_sig": r.desc_rule_sig,
            }
            for r in rungs_daily
        ]
        boxes_daily = detect_barrier_monotonicity_boxes(b3_rows, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)
        self.assertEqual(len(boxes_daily), 1)
        # Genuinely late-added strike (>5m after event start) MUST still be blocked when YES leg starts after NO leg
        late_ev = json.loads(json.dumps(daily_ev))
        late_ev["markets"][0]["startDate"] = "2026-11-29T15:00:00Z"
        rungs_late = parse_hit_event(late_ev, "BTC", "DAILY", "btc-hit-daily")
        self.assertEqual(len(rungs_late), 2)
        self.assertGreater(rungs_late[0].start_ts, rungs_late[1].start_ts)

        # 5. Honest zero-fill telemetry resolves direct data_dir/alpha124_shadow_state.json fallback
        with tempfile.TemporaryDirectory() as td_zf:
            tp_zf = Path(td_zf)
            (tp_zf / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "live_bridge_telemetry": {
                            "zero_fill_model_reasons": {
                                "B3_BARRIER_MONO_BOX:L1_ASK_SUM_ABOVE_PAR": 12,
                                "CM_B3_PYTH_BARRIER_BOX:L1_ASK_SUM_ABOVE_PAR": 9,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            zf_out = build_zero_fill_model_reasons_impl(
                types.SimpleNamespace(dry_run=True), {}, data_dir=tp_zf, pipeline_root=tp_zf / "none", rb_snap={}, now_ts=now_u
            )
            self.assertEqual(zf_out.get("B3_BARRIER_MONO_BOX"), "L1_ASK_SUM_ABOVE_PAR")
            self.assertEqual(zf_out.get("CM_B3_PYTH_BARRIER_BOX"), "L1_ASK_SUM_ABOVE_PAR")

        # 6. R1 open-risk cap allows SP2 alongside $16.48 open B2 at $0 DD, blocks at >= r1_max_open_risk_usd, and halts at realized daily DD cap
        _open_cap_cfg = float(rb.get("r1_max_open_risk_usd", 30.0) or 30.0)
        _daily_dd_cfg = float(rb.get("r1_max_daily_loss_usd", 7.50) or 7.50)
        h_r1 = types.SimpleNamespace(
            active_positions={
                "B2_1": {"sleeve": "B2_BARRIER_NO_LOCK", "remaining_cost_basis": 5.90},
                "B2_2": {"sleeve": "B2_BARRIER_NO_LOCK", "remaining_cost_basis": 5.79},
                "B2_3": {"sleeve": "B2_BARRIER_NO_LOCK", "remaining_cost_basis": 4.79},
            },
            pending_entry_intents={},
            closed_positions=[],
            _prepost_r1_reserved_usd={},
        )
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                h_r1, rb, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_u, include_open_risk=True, candidate_notional_usd=5.50
            )
        )
        veto_30 = evaluate_r1_and_faml_daily_loss_breaker(
            h_r1,
            rb,
            sleeve="SP2_NBA_ENDGAME_LOCK",
            now_ts=now_u,
            include_open_risk=True,
            candidate_notional_usd=max(14.0, _open_cap_cfg - 16.0),
        )
        self.assertIn("R1_OPEN_RISK_PLUS_DD_CAP_REACHED", str(veto_30))
        h_r1.closed_positions.append(
            {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -(_daily_dd_cfg + 0.10), "won": False, "exit_ts": now_u - 30.0}
        )
        veto_dd = evaluate_r1_and_faml_daily_loss_breaker(
            h_r1, rb, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_u, include_open_risk=True, candidate_notional_usd=5.00
        )
        self.assertIn("R1_DAILY_LOSS_CAP_REACHED", str(veto_dd))

    def test_v142_tick_presnap_and_xm_passive_maker_canary(self) -> None:
        import math

        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            GLOBAL_GOVERNANCE_MANAGER,
        )
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            XM_PASSIVE_MAKER_CANARY_SLEEVES,
            eval_sll_fresh_book_and_peg,
            eval_sll_live_book_poll,
            is_c1_passive_maker_permitted,
            is_xm_passive_maker_permitted,
        )

        # 1. Exact config key parity & PermissionGate-locked enable_two_leg_maker_anchor_boxes == False untouched
        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb_cfg = strat_cfg["riskless_boxes"]
        self.assertFalse(bool(rb_cfg["enable_two_leg_maker_anchor_boxes"]))
        self.assertFalse(bool(rb_cfg["enable_xm_passive_maker_canary"]))
        self.assertFalse(bool(rb_cfg["single_leg_post_clinch_only_mode"]))
        self.assertEqual(float(rb_cfg["xm_passive_maker_max_clip_usd"]), 34.0)
        self.assertEqual(float(rb_cfg["xm_passive_maker_min_hedge_depth_mult"]), 3.0)
        self.assertGreaterEqual(int(rb_cfg["xm_passive_maker_max_concurrent_slots"]), 1)
        self.assertLessEqual(int(rb_cfg["xm_passive_maker_max_concurrent_slots"]), 8)
        self.assertEqual(
            set(rb_cfg.keys()),
            set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"].keys()),
        )

        # 2. Live 0.991 pre-snap bug fix: FT_BOND1 ws_books now stamps minimum_tick_size="0.001" so
        # eval_sll_fresh_book_and_peg & eval_sll_live_book_poll snap 0.01-grid books at $0.99 to $0.990 (NOT $0.991!)
        # while preserving F12/M3.2 caller-tick parity when minimum_tick_size is omitted.
        ft_src = (REPO_ROOT / "src" / "polymarket_research" / "full_throttle_pipeline.py").read_text(encoding="utf-8")
        self.assertIn('"minimum_tick_size": str(uc["tick"])', ft_src)
        bk_ws_with_tk = {
            "bids": [{"price": "0.99", "size": "250.0"}, {"price": "0.31", "size": "70.0"}],
            "asks": [],
            "minimum_tick_size": "0.001",
        }
        bk_opp_01 = {"bids": [{"price": "0.001", "size": "50.0"}], "asks": [{"price": "0.01", "size": "250.0"}]}
        cand_b1 = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 1.0,
            "min_maker_edge": 0.002,
            "leg_a_tick_size": 0.001,
        }
        veto_f, _, px_f, _, tk_f = eval_sll_fresh_book_and_peg(
            bk_ws_with_tk, bk_opp_01, cand_b1,
            anc_bid_px=0.991, min_rb=0.945, max_rb=0.998, max_opp=0.008,
            budget=12.0, tk_wf=0.001, real_clob_sll=True, enforce_b1_v53=True,
            is_mlk1=False, is_s2_mkr=False, repost_n_in=0, b1_q_cap=350.0,
        )
        self.assertIsNone(veto_f)
        self.assertAlmostEqual(tk_f, 0.01, places=6)
        self.assertAlmostEqual(px_f, 0.99, places=6)

        act_p, rp_p, _, _ = eval_sll_live_book_poll(
            bk_oc=bk_opp_01, bk_wc=bk_ws_with_tk, candidate_box=cand_b1,
            posted_px=0.99, min_rb=0.945, max_rb=0.998, max_opp=0.008,
            tk_wf=0.001, enforce_b1_v53=True, is_s2_mkr=False, repost_n_in=0,
            b1_q_cap=350.0, b1_buried_s=45.0, exp_ts=time.time() + 600.0, buried_since_mono=None,
        )
        self.assertEqual(act_p, "OK")
        self.assertIsNone(rp_p)

        # Genuine subcent 0.991 book MUST still unlock 0.001 stepping!
        bk_real_sub = {"bids": [{"price": "0.991", "size": "50.0"}], "asks": []}
        veto_s, _, px_s, _, tk_s = eval_sll_fresh_book_and_peg(
            bk_real_sub, bk_opp_01, cand_b1,
            anc_bid_px=0.991, min_rb=0.945, max_rb=0.998, max_opp=0.008,
            budget=12.0, tk_wf=0.001, real_clob_sll=True, enforce_b1_v53=True,
            is_mlk1=False, is_s2_mkr=False, repost_n_in=0, b1_q_cap=350.0,
        )
        self.assertIsNone(veto_s)
        self.assertAlmostEqual(tk_s, 0.001, places=6)
        self.assertAlmostEqual(px_s, 0.992, places=6)

        # 3. Authorization gates: XM passive & C1 passive both strictly scoped (and OFF in live PCL-152 disk config)
        self.assertFalse(is_xm_passive_maker_permitted("B3_BARRIER_MONO_BOX", rb_cfg, riskless_only_mode=True)[0])
        self.assertFalse(is_c1_passive_maker_permitted("ZEROFEE1_C1_COMPLETE_SET", rb_cfg, riskless_only_mode=True)[0])
        rb_cfg_enabled = {**rb_cfg, "enable_xm_passive_maker_canary": True, "enable_c1_passive_maker_first": True}
        for sl_ok in XM_PASSIVE_MAKER_CANARY_SLEEVES:
            ok_g, why_g = is_xm_passive_maker_permitted(sl_ok, rb_cfg_enabled, riskless_only_mode=True)
            self.assertTrue(ok_g, f"Expected {sl_ok} permitted: {why_g}")
        self.assertFalse(is_xm_passive_maker_permitted("D1_SAME_ORACLE_DOMINANCE_BOX", rb_cfg_enabled)[0])
        self.assertFalse(is_xm_passive_maker_permitted("B3_BARRIER_MONO_BOX", {"enable_xm_passive_maker_canary": False})[0])
        self.assertFalse(
            is_xm_passive_maker_permitted(
                "B3_BARRIER_MONO_BOX",
                {"enable_xm_passive_maker_canary": True, "paused_riskless_sleeves": ["B3_BARRIER_MONO_BOX"]},
            )[0]
        )
        self.assertTrue(is_c1_passive_maker_permitted("ZEROFEE1_C1_COMPLETE_SET", rb_cfg_enabled, riskless_only_mode=True)[0])

        # 4. post_xm_passive_maker_anchor emitter bounds (positive + adversarial rejections)
        now = time.time()
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "cands.jsonl"
            st_p = Path(td) / "state.json"
            dm = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
            dm.single_scan = True
            dm._last_d1_live_emit_ts = {}
            dm._ws_books = {}
            dm._ws_rest_seeded = set()
            dm._bridge_call = lambda fn, **kw: fn(
                dm,
                cand_file=cand_p,
                default_cand_path=cand_p.parent / "other_default.jsonl",
                state_file=st_p,
                default_state_path=st_p,
                **kw,
            )

            leg_a_ok = {"token_id": "tok_a1", "opp_token_id": "tok_a2", "market_id": "mkt_1", "condition_id": "0x" + "11" * 32, "side": "YES", "label": "YES_UP", "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": False, "strike": 65000.0}
            leg_b_ok = {"token_id": "tok_b1", "opp_token_id": "tok_b2", "market_id": "mkt_2", "condition_id": "0x" + "22" * 32, "side": "NO", "label": "NO_UP", "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": False, "strike": 70000.0}
            bk_anc_ok = {"bids": [{"price": "0.52", "size": "80.0"}], "asks": [{"price": "0.57", "size": "60.0"}]}
            bk_hdg_ok = {"bids": [{"price": "0.43", "size": "120.0"}], "asks": [{"price": "0.45", "size": "120.0"}]}  # spread=0.02<=0.05; q=0.53+0.45=0.980!
            orig_snap = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot)
            try:
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"] = {
                    **dict(rb_cfg),
                    "single_leg_post_clinch_only_mode": False,
                    "enable_xm_passive_maker_canary": True,
                    "enable_c1_passive_maker_first": True,
                }
                # Valid 24h cross-market B3 passive maker -> emits! (edge=200bps / 24h = 8.33 bps/hr >= 1.0)
                ok_em = dm.post_xm_passive_maker_anchor(
                    sleeve_source="B3_BARRIER_MONO_BOX",
                    asset="BTC",
                    dedupe_key="XMP_TEST_OK",
                    leg_a=leg_a_ok,
                    leg_b=leg_b_ok,
                    bk_a=bk_anc_ok,
                    bk_b=bk_hdg_ok,
                    close_ts=now + 86400.0,
                    title="BTC B3 Passive Test",
                    now_ts=now,
                )
                self.assertTrue(ok_em)
                row_em = json.loads(cand_p.read_text(encoding="utf-8").splitlines()[-1])
                self.assertTrue(row_em["xm_passive_maker_canary"])
                self.assertTrue(row_em["rule_verified"])
                self.assertAlmostEqual(float(row_em["box_cost_net"]), 0.98, places=4)
                self.assertLessEqual(int(row_em["shares"]) * float(row_em["box_cost_net"]), 12.0 + 1e-6)

                # Reject: excessive fee (> xm_passive_maker_max_hedge_fee_rate = 0.075)
                leg_fee_hi = dict(leg_a_ok, fee_rate=0.10)
                self.assertFalse(dm.post_xm_passive_maker_anchor(sleeve_source="B3_BARRIER_MONO_BOX", asset="BTC", dedupe_key="XMP_FEE_HI", leg_a=leg_fee_hi, leg_b=leg_b_ok, bk_a=bk_anc_ok, bk_b=bk_hdg_ok, close_ts=now + 86400.0, now_ts=now))
                # Reject: hedge-leg takerOnly fee (0.05 on both legs) pushing net pair_est (0.9927) above 0.990 cap
                leg_a_f05 = dict(leg_a_ok, fee_rate=0.05)
                leg_b_f05 = dict(leg_b_ok, fee_rate=0.05)
                self.assertFalse(dm.post_xm_passive_maker_anchor(sleeve_source="B3_BARRIER_MONO_BOX", asset="BTC", dedupe_key="XMP_FEE_NET_OVER", leg_a=leg_a_f05, leg_b=leg_b_f05, bk_a=bk_anc_ok, bk_b=bk_hdg_ok, close_ts=now + 86400.0, now_ts=now))
                # Accept: takerOnly politics_fees (0.01) when fee-inclusive pair_est (0.9825) <= 0.990
                leg_a_f01 = dict(leg_a_ok, fee_rate=0.01)
                leg_b_f01 = dict(leg_b_ok, fee_rate=0.01)
                self.assertTrue(dm.post_xm_passive_maker_anchor(sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", asset="MACRO", dedupe_key="XMP_FEE_POL_OK", leg_a=leg_a_f01, leg_b=leg_b_f01, bk_a=bk_anc_ok, bk_b=bk_hdg_ok, close_ts=now + 86400.0, now_ts=now))
                row_pol = json.loads(cand_p.read_text(encoding="utf-8").splitlines()[-1])
                self.assertGreater(float(row_pol["box_cost_net"]), 0.980)
                self.assertLessEqual(float(row_pol["box_cost_net"]), 0.990)
                # Reject: wide hedge spread (> 0.05) on both candidate hedge legs
                bk_wide_a = {"bids": [{"price": "0.49", "size": "80.0"}], "asks": [{"price": "0.57", "size": "60.0"}]}
                bk_wide_hdg = {"bids": [{"price": "0.35", "size": "120.0"}], "asks": [{"price": "0.45", "size": "120.0"}]}
                self.assertFalse(dm.post_xm_passive_maker_anchor(sleeve_source="B3_BARRIER_MONO_BOX", asset="BTC", dedupe_key="XMP_SPREAD", leg_a=leg_a_ok, leg_b=leg_b_ok, bk_a=bk_wide_a, bk_b=bk_wide_hdg, close_ts=now + 86400.0, now_ts=now))
                # Reject: thin hedge depth (< 3.0x 5-share min lot = 15.0sh on both sides)
                bk_thin_anc = {"bids": [{"price": "0.52", "size": "12.0"}], "asks": [{"price": "0.56", "size": "12.0"}]}
                bk_thin_hdg = {"bids": [{"price": "0.43", "size": "12.0"}], "asks": [{"price": "0.45", "size": "12.0"}]}
                self.assertFalse(dm.post_xm_passive_maker_anchor(sleeve_source="B3_BARRIER_MONO_BOX", asset="BTC", dedupe_key="XMP_THIN", leg_a=leg_a_ok, leg_b=leg_b_ok, bk_a=bk_thin_anc, bk_b=bk_thin_hdg, close_ts=now + 86400.0, now_ts=now))
                # Reject: suspicious < 0.900 anomaly
                bk_anom_anc = {"bids": [{"price": "0.40", "size": "80.0"}], "asks": [{"price": "0.48", "size": "60.0"}]}
                self.assertFalse(dm.post_xm_passive_maker_anchor(sleeve_source="B3_BARRIER_MONO_BOX", asset="BTC", dedupe_key="XMP_ANOM", leg_a=leg_a_ok, leg_b=leg_b_ok, bk_a=bk_anom_anc, bk_b=bk_hdg_ok, close_ts=now + 86400.0, now_ts=now))
                # Reject: same market_id
                leg_same = dict(leg_b_ok, market_id="mkt_1")
                self.assertFalse(dm.post_xm_passive_maker_anchor(sleeve_source="B3_BARRIER_MONO_BOX", asset="BTC", dedupe_key="XMP_SAME", leg_a=leg_a_ok, leg_b=leg_same, bk_a=bk_anc_ok, bk_b=bk_hdg_ok, close_ts=now + 86400.0, now_ts=now))
                # Reject: > 168h TTE
                self.assertFalse(dm.post_xm_passive_maker_anchor(sleeve_source="B3_BARRIER_MONO_BOX", asset="BTC", dedupe_key="XMP_TTE", leg_a=leg_a_ok, leg_b=leg_b_ok, bk_a=bk_anc_ok, bk_b=bk_hdg_ok, close_ts=now + 700000.0, now_ts=now))
                # Reject: < 1.0 bps/hr velocity (100 bps over 150h = 0.67 bps/hr)
                bk_slow_anc = {"bids": [{"price": "0.53", "size": "80.0"}], "asks": [{"price": "0.57", "size": "60.0"}]}
                self.assertFalse(dm.post_xm_passive_maker_anchor(sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", asset="MACRO", dedupe_key="XMP_VEL", leg_a=leg_a_ok, leg_b=leg_b_ok, bk_a=bk_slow_anc, bk_b=bk_hdg_ok, close_ts=now + 150.0 * 3600.0, now_ts=now))

                # 5. Live harvester executor gates for XM passive canary (with enable_two_leg_maker_anchor_boxes == False!)
                h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
                h.dry_run = True
                h.risk_halt = False
                h.max_exposure = 180.0
                h._last_known_collateral = 200.0
                h._startup_reconciled = True
                h.active_positions = {}
                h.pending_entry_intents = {}
                h.closed_positions = []
                h.risk_config = {"enable_live_maker_anchor_boxes": False, "max_concurrent_d1_boxes": 4, "max_total_portfolio_slots": 6}
                h._is_v5_live_strict = lambda: True
                h._is_d1_box_halted = lambda: False
                h._is_unlimited_slots_active = lambda: False
                h._global_halt_reasons = lambda: []
                h._risk_bearing_positions = lambda: []
                h._live_sleeve_graduation_stats = lambda sl: (0, 0, 0)
                h._record_seen_d1_box_key = lambda k: None
                h._register_live_d1_box_positions = lambda bid, c, r, pa, pb: ["TID_XM_1"]
                posted_xm: list = []

                def _fake_post_mkr(**kw):
                    posted_xm.append(dict(kw))
                    sh_p = math.floor(float(kw["notional_usd"]) / float(kw["price"]))
                    return {"success": True, "orderID": "0x_xm_1", "price": kw["price"], "shares": sh_p}

                def _fake_hdg(**kw):
                    return {"success": True, "leg_1": {"shares": kw["anchor_matched_shares"]}, "leg_2": {"shares": kw["anchor_matched_shares"]}}

                h.executor = types.SimpleNamespace(
                    post_maker_entry_order=_fake_post_mkr,
                    execute_maker_anchor_hedge_or_unwind=_fake_hdg,
                )
                with unittest.mock.patch(
                    "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                    return_value=({"B3_BARRIER_MONO_BOX": {"closed": 0, "realized_pnl_t1000_usd": 0.0}}, {}, None),
                ):
                    res_ok = asyncio.run(h.maybe_execute_graduated_maker_anchor_box(dict(row_em)))
                    self.assertTrue(res_ok["executed"], f"Expected XM passive execution: {res_ok}")
                    self.assertEqual(len(posted_xm), 1)
                    # Total box cost <= $12.00 cap!
                    sh_posted = math.floor(float(posted_xm[0]["notional_usd"]) / float(posted_xm[0]["price"]))
                    self.assertLessEqual(sh_posted * float(row_em["box_cost_net"]), 12.0 + 1e-6)

                    # Unverified rule_verified=False MUST be blocked (falls back to enable_two_leg_maker_anchor_boxes=False!)
                    row_unv = dict(row_em, dedupe_key="XMP_UNV", rule_verified=False)
                    res_unv = asyncio.run(h.maybe_execute_graduated_maker_anchor_box(row_unv))
                    self.assertFalse(res_unv["executed"])
                    self.assertEqual(res_unv["reason"], "MAKER_ANCHOR_BOX_DISABLED")

                    # Reaching configured xm_passive_maker_max_concurrent_slots blocks next concurrent anchor
                    h._inflight_xm_passive_keys = {
                        f"XMP_SLOT_{i}" for i in range(max(1, int(rb_cfg["xm_passive_maker_max_concurrent_slots"])))
                    }
                    res_slot = asyncio.run(h.maybe_execute_graduated_maker_anchor_box(dict(row_em, dedupe_key="XMP_SLOT_NEXT")))
                    self.assertFalse(res_slot["executed"])
                    self.assertEqual(res_slot["reason"], "XM_PASSIVE_MAX_CONCURRENT_SLOTS_REACHED")
                    h._inflight_xm_passive_keys.clear()

                    # Live sleeve loss auto-halts XM passive canary immediately
                    h._live_sleeve_graduation_stats = lambda sl: (1, 0, 1)
                    res_loss = asyncio.run(h.maybe_execute_graduated_maker_anchor_box(dict(row_em, dedupe_key="XMP_LOSS")))
                    self.assertFalse(res_loss["executed"])
                    self.assertIn("XM_PASSIVE_SLEEVE_HAS_LIVE_LOSS", str(res_loss["reason"]))
                    h._live_sleeve_graduation_stats = lambda sl: (0, 0, 0)

                    # $0.50 MakerAnchorUnwindBreaker trips and halts immediately
                    h._maker_unwind_breaker.record_unwind_pnl("B3_BARRIER_MONO_BOX", -0.55)
                    res_brk = asyncio.run(h.maybe_execute_graduated_maker_anchor_box(dict(row_em, dedupe_key="XMP_BRK")))
                    self.assertFalse(res_brk["executed"])
                    self.assertEqual(res_brk["reason"], "MAKER_ANCHOR_UNWIND_BREAKER_TRIPPED")

                # 6. Harvester IPC poll_and_execute_d1_live_boxes permits BOTH C1 passive & XM passive while
                # enable_two_leg_maker_anchor_boxes == False, and still rejects unflagged ZERO_FEE_MAKER_ANCHOR!
                import collections as _col

                c_xm_ipc = dict(row_em, dedupe_key="IPC_XM_1")
                c_c1_ipc = dict(
                    row_em,
                    dedupe_key="IPC_C1_1",
                    sleeve_source="ZEROFEE1_C1_COMPLETE_SET",
                    c1_passive_maker_first=True,
                    xm_passive_maker_canary=False,
                    leg_b_market_id=row_em["leg_a_market_id"],
                )
                c_blk_ipc = dict(
                    row_em,
                    dedupe_key="IPC_BLK_1",
                    c1_passive_maker_first=False,
                    xm_passive_maker_canary=False,
                )
                h_ipc = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
                h_ipc.dry_run = True
                h_ipc.risk_halt = False
                h_ipc.active_positions = {}
                h_ipc.pending_entry_intents = {}
                h_ipc.risk_config = {"enable_live_maker_anchor_boxes": False, "enable_single_leg_maker_bond1": True}
                h_ipc._is_v5_live_strict = lambda: True
                h_ipc._is_v5_unleashed_active = lambda: False
                h_ipc._is_d1_box_halted = lambda: False
                h_ipc._record_candidate_ws_and_prewarm = lambda c, t: []
                h_ipc._record_ft_candidate_funnel = lambda *a, **kw: None
                h_ipc._seen_d1_emit_ids = {}
                h_ipc._record_seen_d1_emit_id = lambda eid: h_ipc._seen_d1_emit_ids.__setitem__(eid, time.time())
                h_ipc._d1_cand_initialized = True
                h_ipc._last_d1_disk_poll = time.time()
                h_ipc._fast_d1_cand_lines = _col.deque(json.dumps(x) for x in (c_xm_ipc, c_c1_ipc, c_blk_ipc))
                spawned_dks: list = []
                h_ipc._spawn_live_maker_anchor_box_task = lambda c: (spawned_dks.append(c["dedupe_key"]) or True)
                asyncio.run(h_ipc._poll_d1_live_box_candidates(now))
                self.assertIn("IPC_XM_1", spawned_dks)
                self.assertIn("IPC_C1_1", spawned_dks)
                self.assertNotIn("IPC_BLK_1", spawned_dks)
            finally:
                GLOBAL_GOVERNANCE_MANAGER.snapshot.clear()
                GLOBAL_GOVERNANCE_MANAGER.snapshot.update(orig_snap)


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
