"""
Tier 2 E2E Boundary, Corner & Negative-Input Tests (40 Tests: T2-EA1-01 .. T2-EA8-05).

Covers exact boundary values, dead-bid books, missing/corrupt inputs,
threshold edges, and security/governance negative enforcement across EA1..EA8.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
from pathlib import Path
import re
import time
from types import SimpleNamespace
from typing import Any, Dict, List
import unittest
from unittest.mock import patch

from tests.e2e_dominus_suite.e2e_harness import (
    E2ENetworkIsolatedTestCase,
    REPO_ROOT,
    import_mod,
    isolated_dominus_workspace,
    load_repo_json,
    make_2leg_cand_dict,
    make_mock_executor,
    make_mock_harvester,
    make_v8_book,
    run_harvester_bounded,
)
from tests.e2e_dominus_suite.test_e2e_tier1_feature_coverage import _lp2a_gap_harvester


class Tier2BoundaryAndCornerTests(E2ENetworkIsolatedTestCase):
    """Tier 2: 40 Boundary, Corner & Negative-Input Tests (5 per EA1..EA8)."""

    # ------------------------------------------------------------------
    # EA1 Boundaries
    # ------------------------------------------------------------------

    def test_t2_ea1_01_lp2a_dead_bid_book_below_002_does_not_freeze(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        with isolated_dominus_workspace() as ws:
            hv, now_f = _lp2a_gap_harvester(ws, rec_age_sec=200.0, best_bid=0.019, max_scratch_usd=1.00)
            hv.active_positions["lp2a_gap_slot_1"]["_latest_no_book"] = {
                "bids": [{"price": 0.019, "size": 50.0}],
                "asks": [{"price": 0.99, "size": 50.0}],
            }
            rp2.step_v8_lp_2a_cover_floor_orchestrator(hv, now_ts=now_f)
            pos_after = hv.active_positions.get("lp2a_gap_slot_1") or {}
            # Must evacuate via unwind/close or explicitly detach as sub-min dust rather than freeze with 0 unwinds
            self.assertNotEqual(str(pos_after.get("status_note") or ""), "LP_2A_GAP_PASSIVE_RECOVERY_RESTING")
            acted = bool(
                len(hv.executor.unwind_calls) > 0
                or not pos_after
                or bool(pos_after.get("_lp2a_unsellable_dust_hold_to_expiry"))
                or str(pos_after.get("status_note") or "") == "LP_2A_SUB_MIN_DUST_HOLD_TO_EXPIRY"
            )
            self.assertTrue(
                acted,
                "Dead-bid book (_bb_r=0.019 < 0.02 at age=200s) must evacuate/unwind or detach rather than freeze with 0 unwinds",
            )

    def test_t2_ea1_02_lp2a_hard_stop_threshold_099_vs_101_at_age_01s(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        # Below $1.00 cap: (0.56 - 0.54) * 49 = $0.98 unrealized loss at age=0.1s -> NO emergency unwind
        with isolated_dominus_workspace() as ws1:
            hv1, now_f1 = _lp2a_gap_harvester(ws1, rec_age_sec=0.1, best_bid=0.54, max_scratch_usd=1.00)
            hv1._riskless_boxes_cfg["v8_lp_2a_max_scratch_loss_per_share"] = 0.005
            hv1.governance_snapshot["riskless_boxes"]["v8_lp_2a_max_scratch_loss_per_share"] = 0.005
            p1 = hv1.active_positions["lp2a_gap_slot_1"]
            p1.update({
                "entry_shares": 49.0, "q_shares": 49.0, "notional_usd": 49.0,
                "entry_cost_usd": 49.0, "filled_yes_shares": 49.0, "filled_yes_cash_usd": 49.0 * 0.449,
            })
            rp2.step_v8_lp_2a_cover_floor_orchestrator(hv1, now_ts=now_f1)
            self.assertEqual(len(hv1.executor.unwind_calls), 0, "Should not emergency-unwind below $1.00 scratch cap at 0.1s")
        # Above $1.00 cap: (0.56 - 0.54) * 51 = $1.02 unrealized loss at age=0.1s -> MUST emergency unwind
        with isolated_dominus_workspace() as ws2:
            hv2, now_f2 = _lp2a_gap_harvester(ws2, rec_age_sec=0.1, best_bid=0.54, max_scratch_usd=1.00)
            hv2._riskless_boxes_cfg["v8_lp_2a_max_scratch_loss_per_share"] = 0.005
            hv2.governance_snapshot["riskless_boxes"]["v8_lp_2a_max_scratch_loss_per_share"] = 0.005
            p2 = hv2.active_positions["lp2a_gap_slot_1"]
            p2.update({
                "entry_shares": 51.0, "q_shares": 51.0, "notional_usd": 51.0,
                "entry_cost_usd": 51.0, "filled_yes_shares": 51.0, "filled_yes_cash_usd": 51.0 * 0.449,
            })
            rp2.step_v8_lp_2a_cover_floor_orchestrator(hv2, now_ts=now_f2)
            self.assertGreater(len(hv2.executor.unwind_calls), 0, "Must immediately emergency-unwind at loss >= $1.00 even at age=0.1s")

    def test_t2_ea1_03_lp2a_disabled_merges_legacy_zero_excess_pair_cleanly(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        now_f = 1_795_000_000.0
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(
                ws,
                nav_usd=205.53,
                dry_run=True,
                rb_cfg={"enable_v8_lp_2a_cover_floor_complete_set": False, "v8_lp_2a_allow_managed_loss_quoter": False},
                active_positions={
                    "lp2a_legacy_pair": {
                        "trade_id": "lp2a_legacy_pair",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "910002",
                        "condition_id": "0xcond_910002",
                        "yes_token_id": "1003" * 6,
                        "no_token_id": "2004" * 6,
                        "entry_shares": 10.0,
                        "q_shares": 10.0,
                        "notional_usd": 10.0,
                        "ask_yes_px": 0.55,
                        "ask_no_px": 0.55,
                        "ask_yes_order_id": "oid_y_1",
                        "ask_no_order_id": "oid_n_1",
                        "filled_yes_shares": 0.0,
                        "filled_no_shares": 0.0,
                        "entry_cost_usd": 10.0,
                        "entry_ts": now_f - 100.0,
                        "tick_size": 0.01,
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "_ws_book_age_sec": 0.2,
                        "_latest_yes_book": {"bids": [{"price": 0.45, "size": 50.0}], "asks": [{"price": 0.55, "size": 50.0}]},
                        "_latest_no_book": {"bids": [{"price": 0.45, "size": 50.0}], "asks": [{"price": 0.55, "size": 50.0}]},
                    }
                },
            )
            hv.executor.cancel_sell_order = lambda *a, **kw: {"is_canceled": True, "matched": 0.0}
            hv.executor.cancel_order = lambda *a, **kw: {"is_canceled": True, "matched": 0.0}
            hv.executor.merge_complete_set_positions = lambda *a, **kw: {"success": True, "merged": True}
            rp2.step_v8_lp_2a_cover_floor_orchestrator(hv, now_ts=now_f)
            self.assertNotIn("lp2a_legacy_pair", hv.active_positions)
            self.assertEqual(len(hv.executor.unwind_calls), 0)

    def test_t2_ea1_04_domain_a_blocks_under_48h_or_excess_loss_or_high_scratch(self) -> None:
        esrg = import_mod("scripts.evaluate_shadow_rewards_graduation")
        now_f = 1_795_000_000.0
        base_ctrl = {"minutes_scored": 3000, "gross_reward_usd": 1.0, "realized_scratch_pnl_usd": 0.0, "max_single_scratch_loss_usd": 0.1, "fills_1leg": 1}
        # Case 1: 47.99h -> COLLECTING
        rep_coll = esrg.evaluate_graduation({
            "started_ts": now_f - 48 * 3600.0,
            "portfolios": {
                "0_CONTROL_V125": base_ctrl,
                "17_A2_Q2_ULTRA_DEAD_L1": {"minutes_scored": int(47.98 * 60), "gross_reward_usd": 8.0, "realized_scratch_pnl_usd": -0.2, "max_single_scratch_loss_usd": 0.2, "fills_1leg": 5},
            },
        }, now_ts=now_f)
        self.assertEqual(rep_coll["domain_a"]["candidates"]["17_A2_Q2_ULTRA_DEAD_L1"]["verdict"], "COLLECTING")
        self.assertIsNone(rep_coll["domain_a"]["promotion_manifest"])
        # Case 2: single_loss = 1.51 (> 1.50) or scratch_ratio = 31% (>= 30%) -> FAIL
        rep_fail = esrg.evaluate_graduation({
            "started_ts": now_f - 50 * 3600.0,
            "portfolios": {
                "0_CONTROL_V125": base_ctrl,
                "17_A2_Q2_ULTRA_DEAD_L1": {"minutes_scored": 3000, "gross_reward_usd": 10.0, "realized_scratch_pnl_usd": -3.1, "max_single_scratch_loss_usd": 1.51, "fills_1leg": 5},
            },
        }, now_ts=now_f)
        self.assertEqual(rep_fail["domain_a"]["candidates"]["17_A2_Q2_ULTRA_DEAD_L1"]["verdict"], "FAIL")
        self.assertIsNone(rep_fail["domain_a"]["promotion_manifest"])

    def test_t2_ea1_05_auto_grad_respects_kill_switch_and_safeguard_rollback(self) -> None:
        agsw = import_mod("scripts.auto_graduate_shadow_winners")
        now_f = 1_795_000_000.0
        with isolated_dominus_workspace() as ws:
            lab = ws / "data" / "shadow_rewards_lab"
            pm = ws / "data" / "polymarket"
            cfg_p = ws / "config" / "polymarket_strategy_and_risk.json"
            cfg_p.write_text(json.dumps(load_repo_json("config/polymarket_strategy_and_risk.json")), encoding="utf-8")
            (lab / "arena_state.json").write_text(json.dumps({"started_ts": now_f - 3600.0, "portfolios": {}}), encoding="utf-8")
            os.utime(lab / "arena_state.json", (now_f, now_f))
            kill_p = pm / "KILL_SWITCH"
            kill_p.write_text("STOP\n", encoding="utf-8")
            res_kill = agsw.run_auto_graduation_cycle(
                lab_dir=lab, prod_data_dir=pm, strategy_config_path=cfg_p,
                master_stop_paths=[kill_p], apply=True, now_ts=now_f,
            )
            self.assertEqual(res_kill["status"], "SKIPPED_MASTER_STOP")
            kill_p.unlink()

            # Accounting safeguard blocks Phase B promotions while preserving Phase A rollbacks
            (pm / "paa").mkdir(parents=True, exist_ok=True)
            (pm / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json").write_text(json.dumps({"active": True}), encoding="utf-8")
            (lab / "auto_graduation_state.json").write_text(
                json.dumps({
                    "domains": {
                        "domain_b": {
                            "status": "GRADUATED_CANARY",
                            "graduated_at_ts": now_f - 1000.0,
                            "previous_config_values": {"riskless_boxes.enable_domain_b_rebate_maker_live": False},
                        }
                    }
                }),
                encoding="utf-8",
            )
            (pm / "live_harvester_state.json").write_text(
                json.dumps({
                    "closed_positions": [
                        {"sleeve": "DOMAIN_B_REBATE_MAKER", "entry_ts": now_f - 500.0, "exit_ts": now_f - 10.0, "net_pnl_usd": -2.0, "won": False},
                    ]
                }),
                encoding="utf-8",
            )
            res_sg = agsw.run_auto_graduation_cycle(
                lab_dir=lab, prod_data_dir=pm, strategy_config_path=cfg_p,
                master_stop_paths=[], apply=True, now_ts=now_f,
            )
            self.assertTrue(bool(res_sg.get("safety_halt_reasons")), f"Expected safety_halt_reasons populated, got {res_sg}")
            self.assertEqual(res_sg["domains_state"]["domain_b"]["status"], "ROLLED_BACK")

    # ------------------------------------------------------------------
    # EA2 Boundaries
    # ------------------------------------------------------------------

    def test_t2_ea2_01_manifest_verifier_rejects_paused_s2_with_enabled_flag(self) -> None:
        dpl = import_mod("scripts.deploy_polymarket_live")
        with isolated_dominus_workspace() as ws:
            bad_cfg = load_repo_json("config/polymarket_strategy_and_risk.json")
            bad_cfg["riskless_boxes"]["enable_s2_twap_lock_live"] = True
            paused = list(bad_cfg["riskless_boxes"].get("paused_riskless_sleeves") or [])
            if "S2_RTDS_EXACT_TWAP_INTEGRATOR" not in paused:
                paused.append("S2_RTDS_EXACT_TWAP_INTEGRATOR")
            bad_cfg["riskless_boxes"]["paused_riskless_sleeves"] = paused
            tmp_strat = ws / "config" / "polymarket_strategy_and_risk.json"
            tmp_strat.write_text(json.dumps(bad_cfg), encoding="utf-8")
            with patch.object(dpl, "PROJECT_ROOT", ws):
                with self.assertRaises(ValueError):
                    dpl.verify_local_manifest(("config/polymarket_strategy_and_risk.json",))

    def test_t2_ea2_02_s2_rejected_on_market_disagreement_or_pause(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False)
            cand = make_2leg_cand_dict(
                sleeve_source="S2_EXACT_TWAP_LOCK", box_type="SINGLE_LEG_LOCK",
                p_model=0.98, extra={"eff_px": 0.67, "rem_sec": 30.0, "s2_n_locked": 3},
            )
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            ok, _, rsn = sc.evaluate_d1_and_r0_box_graduation_gate(
                hv, cand, box_type="SINGLE_LEG_LOCK", sleeve_src="S2_EXACT_TWAP_LOCK",
                cand_asset="BTC", zero_fee_box=False, zf_c1_merge_ok=False, zf1_cap=0.985,
                ft_cert_2l=False, by_sl_map={}, by_da_map={}, exp_d1={}, rb_gov_m=rb_cfg,
                rcfg_b1={}, enforce_paused_rb=True, riskless_only_mode=True, now_ts=time.time(),
            )
            self.assertFalse(ok)
            self.assertNotEqual(rsn, "")

    def test_t2_ea2_03_r1_sleeve_3_loss_count_cap_blocks_only_offending_sleeve(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_f = time.time()
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(
                ws,
                nav_usd=205.53,
                dry_run=False,
                closed_positions=[
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -0.50, "won": False, "notional_usd": 5.0, "exit_ts": now_f - 30.0},
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -0.50, "won": False, "notional_usd": 5.0, "exit_ts": now_f - 20.0},
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -0.50, "won": False, "notional_usd": 5.0, "exit_ts": now_f - 10.0},
                ],
            )
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            veto_b2 = sc.evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_f)
            self.assertIn("R1_DAILY_SLEEVE_LOSS_COUNT_CAP:B2_BARRIER_NO_LOCK", str(veto_b2))
            veto_sp2 = sc.evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_f)
            self.assertIsNone(veto_sp2, f"Healthy SP2 (0 losses) should remain unblocked, got {veto_sp2}")

    def test_t2_ea2_04_r1_gross_loss_boundary_1199_vs_1200(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_f = time.time()
        rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
        with isolated_dominus_workspace() as ws:
            hv_ok = make_mock_harvester(
                ws, nav_usd=205.53, dry_run=False,
                closed_positions=[
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": 15.0, "won": True, "notional_usd": 15.0, "exit_ts": now_f - 40.0},
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -6.00, "won": False, "notional_usd": 6.0, "exit_ts": now_f - 20.0},
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -5.99, "won": False, "notional_usd": 6.0, "exit_ts": now_f - 10.0},
                ],
            )
            self.assertIsNone(sc.evaluate_r1_and_faml_daily_loss_breaker(hv_ok, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_f))
            hv_hit = make_mock_harvester(
                ws, nav_usd=205.53, dry_run=False,
                closed_positions=[
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": 15.0, "won": True, "notional_usd": 15.0, "exit_ts": now_f - 40.0},
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -6.00, "won": False, "notional_usd": 6.0, "exit_ts": now_f - 20.0},
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -6.00, "won": False, "notional_usd": 6.0, "exit_ts": now_f - 10.0},
                ],
            )
            veto = sc.evaluate_r1_and_faml_daily_loss_breaker(hv_hit, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_f)
            self.assertIn("R1_DAILY_GROSS_LOSS_CAP_REACHED", str(veto))

    def test_t2_ea2_05_r1_breaker_ignores_phantom_not_executed_closed_records(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_f = time.time()
        rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(
                ws, nav_usd=205.53, dry_run=False,
                closed_positions=[
                    {"sleeve": "B2_BARRIER_NO_LOCK", "status": "NOT_EXECUTED", "net_pnl_usd": -10.0, "won": False, "exit_ts": now_f - 20.0},
                    {"sleeve": "B2_BARRIER_NO_LOCK", "status": "CANCELLED", "net_pnl_usd": -10.0, "won": False, "exit_ts": now_f - 15.0},
                    {"sleeve": "B2_BARRIER_NO_LOCK", "notional_usd": 0.0, "net_pnl_usd": -10.0, "won": False, "exit_ts": now_f - 10.0},
                ],
            )
            self.assertIsNone(sc.evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_f))

    # ------------------------------------------------------------------
    # EA3 Boundaries
    # ------------------------------------------------------------------

    def test_t2_ea3_01_d1_sequential_aborts_cleanly_with_zero_leg2_order_on_leg1_reject(self) -> None:
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False)
            hv.executor.client._mock_children = None
            delattr(hv.executor.client, "_mock_children")
            hv._wallet_token_balance = lambda tok: (0.0, 0.0)
            opp_a, opp_b = "3" * 24, "4" * 24

            def _books(toks: List[str]) -> Dict[str, Any]:
                out_books: Dict[str, Any] = {}
                for t in toks:
                    if t in {opp_a, opp_b}:
                        out_books[t] = {"asks": [{"price": 0.55, "size": 100.0}], "bids": [{"price": 0.54, "size": 100.0}], "tick_size": "0.01"}
                    else:
                        out_books[t] = {"asks": [{"price": 0.45, "size": 100.0}], "bids": [{"price": 0.44, "size": 100.0}], "tick_size": "0.01"}
                return out_books

            hv.executor.get_market_books_batch = _books
            calls: List[Dict[str, Any]] = []

            def _mock_atomic(**kw: Any) -> Dict[str, Any]:
                calls.append(kw)
                return {"success": False, "executed": False, "reason": "LEG1_THIN_FOK_REJECTED", "leg2_submitted": False}

            cand = make_2leg_cand_dict(
                sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE", box_cost_net=0.94,
                fee_rate_a=0.05, fee_rate_b=0.05, expiry_ts=time.time() + 600.0,
                extra={"leg_a_horizon": "15m", "leg_b_horizon": "15m", "pair_horizons": "15m_15m",
                       "leg_a_side": "UP", "leg_b_side": "DOWN", "leg_a_strike": 90000.0, "leg_b_strike": 91000.0,
                       "corridor_bps": 110.0, "strike_sources_verified": True,
                       "leg_a_opp_token_id": opp_a, "leg_b_opp_token_id": opp_b,
                       "leg_a_limit_price": 0.47, "leg_b_limit_price": 0.47, "net_paired_shares": 12.0, "shares": 12.0, "fee_rate_verified": True},
            )
            with patch.object(type(hv.executor), "execute_atomic_dominance_box", side_effect=_mock_atomic):
                self.assertNotIn("execute_atomic_dominance_box", hv.executor.__dict__)
                out = hv.maybe_execute_graduated_d1_box(cand)
            self.assertFalse(bool(out.get("executed")))
            self.assertNotEqual(out.get("reason"), "ANTI_BOX_COMPLEMENT_UNVERIFIED:MISSING_OPP_TOKENS")
            self.assertTrue(calls, f"Expected execute_atomic_dominance_box to be invoked, got out={out}")
            self.assertIn("parallel_dispatch", calls[0])
            self.assertIs(bool(calls[0]["parallel_dispatch"]), False)
            self.assertEqual(out.get("reason"), "LEG1_THIN_FOK_REJECTED")

    def test_t2_ea3_02_d1_15m_fee_bearing_box_cost_0986_rejected(self) -> None:
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False)
            hv.executor.client._mock_children = None
            delattr(hv.executor.client, "_mock_children")
            hv._wallet_token_balance = lambda tok: (0.0, 0.0)
            opp_a, opp_b = "3" * 24, "4" * 24

            def _books(toks: List[str]) -> Dict[str, Any]:
                out_books: Dict[str, Any] = {}
                for t in toks:
                    if t in {opp_a, opp_b}:
                        out_books[t] = {"asks": [{"price": 0.53, "size": 100.0}], "bids": [{"price": 0.50, "size": 100.0}], "tick_size": "0.01"}
                    else:
                        out_books[t] = {"asks": [{"price": 0.481, "size": 100.0}], "bids": [{"price": 0.47, "size": 100.0}], "tick_size": "0.01"}
                return out_books

            hv.executor.get_market_books_batch = _books
            placed: List[Any] = []
            hv._call_atomic_box_sync = lambda s3: (placed.append(s3) or {"success": True, "executed": True})
            cand = make_2leg_cand_dict(
                sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE", box_cost_net=0.986,
                fee_rate_a=0.05, fee_rate_b=0.05, expiry_ts=time.time() + 600.0,
                extra={"leg_a_horizon": "15m", "leg_b_horizon": "15m",
                       "leg_a_side": "UP", "leg_b_side": "DOWN", "leg_a_strike": 90000.0, "leg_b_strike": 91000.0,
                       "corridor_bps": 110.0, "strike_sources_verified": True,
                       "leg_a_opp_token_id": opp_a, "leg_b_opp_token_id": opp_b,
                       "leg_a_limit_price": 0.481, "leg_b_limit_price": 0.481,
                       "max_box_cost_net": 0.985, "net_paired_shares": 12.0, "shares": 12.0, "fee_rate_verified": True},
            )
            out = hv.maybe_execute_graduated_d1_box(cand)
            self.assertFalse(bool(out.get("executed")))
            self.assertEqual(len(placed), 0)
            reason = str(out.get("reason") or "")
            self.assertNotIn("MISSING_OPP_TOKENS", reason)
            self.assertIn("FRESH_BOOK_WALK_REJECT", reason)

    def test_t2_ea3_03_cal1_with_kmia_6707503_or_nonzero_fee_blocked(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False)
            cand_kmia = make_2leg_cand_dict(
                sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                box_type="MACRO_DOMINANCE",
                market_id_a="6707503",
                expiry_ts=time.time() + 84.66 * 3600.0,
            )
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            veto_strict = sc.check_strict_pure_riskless_candidate_gate(hv, cand_kmia, rb_cfg)
            self.assertIsNotNone(veto_strict)
            self.assertIn("D001", str(veto_strict))
            s1 = hv._d1_step1_gate_and_preempt(cand_kmia, concurrent_ok=False)
            self.assertFalse(bool(s1.get("_s1_ok")))
            self.assertIn("D001", str(s1.get("reason", "")))

    def test_t2_ea3_04_b3_cm_b3_m3_reject_cost_over_1_or_unverified_rules(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        for sl in ("B3_BARRIER_MONO_BOX", "CM_B3_PYTH_BARRIER_BOX", "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"):
            c_cost = make_2leg_cand_dict(sleeve_source=sl, box_cost_net=1.005, min_state_net_payoff_usd=-0.05)
            self.assertFalse(sc.is_verified_full_throttle_2leg_box(c_cost), f"{sl} cost=1.005 must fail")
            c_unv = make_2leg_cand_dict(sleeve_source=sl, box_cost_net=0.95, rule_verified=False)
            self.assertFalse(sc.is_verified_full_throttle_2leg_box(c_unv), f"{sl} rule_verified=False must fail")

    def test_t2_ea3_05_multileg_4leg_sequential_quarantined_below_500_nav(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=499.99, dry_run=False)
            cand = make_2leg_cand_dict(
                sleeve_source="NR0_ZERO_FEE_SLATE_ARB", box_type="MULTI_LEG_BUNDLE",
                leg_count=4, extra={"is_atomic_onchain": False, "inventory_backed": False},
            )
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            veto = sc.check_multileg_3plus_nav_and_certification_gate(hv, cand, rb_cfg)
            self.assertIsNotNone(veto, "4-leg sequential bundle at NAV=$499.99 (<$500 D-007) must be quarantined")

    # ------------------------------------------------------------------
    # EA4 Boundaries
    # ------------------------------------------------------------------

    def test_t2_ea4_01_forensics_lp2a_exact_100_vs_101_boundary(self) -> None:
        alt = import_mod("audit_losing_trades")
        active_lp2a_cfg = {
            "riskless_boxes": {
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_max_scratch_loss_usd": 1.00,
                "r1_max_daily_loss_usd": 7.50,
                "paused_riskless_sleeves": [],
            }
        }
        r_ok = alt.classify_losing_trade_forensics(
            {
                "trade_id": "lp2a_b_100", "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "close_reason": "LP_2A_MANAGED_SCRATCH", "net_pnl_usd": -1.00, "fee_rate": 0.0, "exit_ts": 1_795_000_000.0,
            },
            strategy_cfg=active_lp2a_cfg,
        )
        r_bad = alt.classify_losing_trade_forensics(
            {
                "trade_id": "lp2a_b_101", "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "close_reason": "LP_2A_MANAGED_SCRATCH", "net_pnl_usd": -1.01, "fee_rate": 0.0, "exit_ts": 1_795_000_000.0,
            },
            strategy_cfg=active_lp2a_cfg,
        )
        self.assertEqual(r_ok.get("suggested_classification"), "EXPECTED_VARIANCE_NO_CHANGE")
        self.assertEqual(r_bad.get("suggested_classification"), "PLUMBING_0_PARAM")

    def test_t2_ea4_02_forensics_r0_post_lock_breach_006_flagged_plumbing(self) -> None:
        alt = import_mod("audit_losing_trades")
        res = alt.classify_losing_trade_forensics({
            "trade_id": "r0_breach_1", "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
            "pure_riskless": True, "net_pnl_usd": -0.06, "exit_ts": alt.RISKLESS_PAA_LOCK_TS + 100.0,
        })
        self.assertEqual(res.get("suggested_classification"), "PLUMBING_0_PARAM")

    def test_t2_ea4_03_corrupt_audit_state_file_recovers_cleanly(self) -> None:
        alt = import_mod("audit_losing_trades")
        with isolated_dominus_workspace() as ws:
            pm = ws / "data" / "polymarket"
            st_f = pm / "forensic_audit_state.json"
            st_f.write_text("{CORRUPT_JSON!!!", encoding="utf-8")
            st = alt.load_audit_state(pm)
            self.assertIsInstance(st, dict)
            self.assertIn("audited_trades", st)

    def test_t2_ea4_04_three_consecutive_heartbeat_failures_mark_unhealthy(self) -> None:
        with isolated_dominus_workspace() as ws:
            class _FailClient:
                def post_heartbeat(self, heartbeat_id: str = "") -> Dict[str, Any]:
                    raise ConnectionError("CLOB unreachable")

            ex = make_mock_executor(ws, dry_run=False, client=_FailClient())
            ex.last_heartbeat_id = "hb_init"
            for i in range(1, 4):
                res = ex.post_heartbeat()
                self.assertEqual(res.get("failures"), i)
            self.assertEqual(ex.last_heartbeat_id, "")
            self.assertFalse(ex.is_heartbeat_healthy())

    def test_t2_ea4_05_flat_harvester_does_not_spam_clob_heartbeat(self) -> None:
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False, active_positions={}, pending_entry_intents={})
            hv.executor.last_heartbeat_id = ""
            calls: List[int] = []
            hv.executor.post_heartbeat = lambda *a, **kw: (calls.append(1) or {"heartbeat_id": "hb"})
            asyncio.run(run_harvester_bounded(hv, duration_sec=0.35, hb_interval_sec=0.08))
            self.assertEqual(len(calls), 0, f"Flat harvester spammed {len(calls)} CLOB heartbeats")
            self.assertIsNone(getattr(hv.executor, "_async_heartbeat_task", None))

    # ------------------------------------------------------------------
    # EA5 Boundaries
    # ------------------------------------------------------------------

    def test_t2_ea5_01_compute_lp2a_tightened_pool_ub_empty_book_returns_zero(self) -> None:
        v8 = import_mod("src.polymarket_research.v8_profit_maximization_engines")
        bk = make_v8_book("1" * 24, bids=[], asks=[], tick_size=0.01)
        self.assertAlmostEqual(float(v8.compute_lp2a_tightened_pool_ub(bk, max_spread=0.03, midpoint=0.50)), 0.0, places=6)
        self.assertAlmostEqual(float(v8.compute_lp2a_tightened_pool_ub(None, max_spread=0.03, midpoint=0.50)), 0.0, places=6)
        bk_valid = make_v8_book("1" * 24, bids=[(0.49, 50.0)], asks=[(0.51, 50.0)], tick_size=0.01)
        self.assertAlmostEqual(float(v8.compute_lp2a_tightened_pool_ub(bk_valid, max_spread=0.03, midpoint=None)), 0.0, places=6)
        self.assertAlmostEqual(float(v8.compute_lp2a_tightened_pool_ub(bk_valid, max_spread=0.0, midpoint=0.50)), 0.0, places=6)

    def test_t2_ea5_02_estimate_maker_rebate_share_frac_zero_fee_and_sports(self) -> None:
        ftp = import_mod("src.polymarket_research.full_throttle_pipeline")
        mmt = import_mod("src.polymarket_research.market_math_and_ticks")
        self.assertTrue(hasattr(mmt, "estimate_maker_rebate_share_frac"), "estimate_maker_rebate_share_frac missing (F11)")
        self.assertAlmostEqual(float(ftp._estimate_maker_rebate_share_frac(0.0, 1.0)), 0.0, places=6)
        self.assertAlmostEqual(
            float(ftp._estimate_maker_rebate_share_frac(300.0, 1.0)),
            float(mmt.canonical_rebate_rate_for_fee_type("sports_fees_v3")),
            places=4,
        )

    def test_t2_ea5_03_eval_sll_live_book_poll_respects_explicit_coarse_01_pin(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        bk_oc = {"bids": [{"price": 0.01, "size": 50.0}], "asks": [{"price": 0.02, "size": 50.0}]}
        bk_wc = {"bids": [{"price": 0.96, "size": 100.0}], "asks": [{"price": 0.99, "size": 100.0}]}
        cand = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 0.999, "min_maker_edge": 0.004, "leg_a_token_id": "1" * 24}
        action, new_px, _, _ = rp2.eval_sll_live_book_poll(
            bk_oc, bk_wc, cand, posted_px=0.95, min_rb=0.94, max_rb=0.99,
            max_opp=0.02, tk_wf=0.001, enforce_b1_v53=True, is_s2_mkr=False,
            repost_n_in=0, b1_q_cap=20.0, b1_buried_s=60.0, exp_ts=time.time() + 3600.0,
            buried_since_mono=None, coarse_01_pinned=True,
        )
        self.assertEqual(action, "REPEG")
        self.assertAlmostEqual(float(new_px), 0.97, places=4)

    def test_t2_ea5_04_executor_pins_neg_risk_and_coarse_tick_never_clobbered(self) -> None:
        with isolated_dominus_workspace() as ws:
            ex = make_mock_executor(ws, dry_run=True)
            ex.prewarm_token_market_cache("tok_pin", neg_risk=True, tick_size=0.01)
            ex.prewarm_token_market_cache("tok_pin", neg_risk=None, tick_size=None)
            ex._enforced_tick_override_until = {"tok_pin": (0.01, time.monotonic() + 600.0)}
            ex._tick_size_cache["tok_pin"] = 0.01
            ex.update_ws_tick_size("tok_pin", 0.001, respect_clob_400=True)
            self.assertIs(ex._neg_risk_cache.get("tok_pin"), True)
            self.assertAlmostEqual(float(ex._tick_size_cache.get("tok_pin", 0.0)), 0.01, places=4)

    def test_t2_ea5_05_verify_local_manifest_fails_closed_on_crlf_or_non_riskless(self) -> None:
        dpl = import_mod("scripts.deploy_polymarket_live")
        with isolated_dominus_workspace() as ws:
            bad_py = ws / "bad_crlf.py"
            bad_py.write_bytes(b"x = 1\r\ny = 2\r\n")
            with patch.object(dpl, "PROJECT_ROOT", ws):
                with self.assertRaises(ValueError):
                    dpl.verify_local_manifest(("bad_crlf.py",))

    # ------------------------------------------------------------------
    # EA6 Boundaries
    # ------------------------------------------------------------------

    def test_t2_ea6_01_accountant_ignores_legacy_vm_cost_on_negative_pnl(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        budget_mod = import_mod("src.paa_os.budget")
        acct_mod = import_mod("src.paa_os.accountant")
        with isolated_dominus_workspace() as ws:
            db = task_db_mod.PAATaskDB(ws / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = copy.deepcopy(load_repo_json("config/paa_autonomy_config.json"))
            cfg.setdefault("budget", {})["prorated_vm_hourly_cost_usd"] = 0.0343
            bm = budget_mod.BudgetManager(db, cfg)
            bm.get_usage_summary = lambda: {
                "all_time_ai_cost_usd": 0.50,
                "daily_ai_cost_usd": 0.50,
                "daily_infra_vm_cost_usd": 0.8223,
                "daily_total_ops_cost_usd": 1.3223,
            }
            acct = acct_mod.PAAAccountant(db, bm, data_dir=ws / "data" / "polymarket", autonomy_cfg=cfg)
            snap = acct.measure_and_record(
                live_rpc_check=False,
                ledger_override={
                    "verified_realized_net_profit_usd": -5.00,
                    "free_cash_pusd": 205.53,
                    "open_cost_basis_usd": 0.0,
                    "portfolio_nav_mark_to_bid_usd": 205.53,
                    "portfolio_nav_at_resting_maker_usd": 205.53,
                    "watchdog_alerts": [],
                },
                state_override={"live_bankroll": 205.53, "reconciled_nav_usd": 205.53, "active_positions": {}, "closed_positions": []},
            )
            self.assertAlmostEqual(float(snap["net_economic_profit_usd"]), -5.50, places=4)

    def test_t2_ea6_02_projections_tiny_bankroll_positive_050_day_stays_positive(self) -> None:
        pdp = import_mod("scripts.polymarket_daily_projections")
        now_f = time.time()
        with isolated_dominus_workspace() as ws:
            live_st = {
                "live_bankroll": 30.00,
                "total_account_equity": 30.00,
                "reconciled_nav_usd": 30.00,
                "active_positions": {},
                "closed_positions": [
                    {"sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "net_pnl_usd": 0.50, "notional_usd": 10.0, "won": True, "exit_ts": now_f - 86400 * i}
                    for i in range(1, 8)
                ],
            }
            strat_cfg = load_repo_json("config/polymarket_strategy_and_risk.json")
            with (
                patch.object(pdp, "LIVE_STATE_FILE", ws / "data" / "polymarket" / "live_harvester_state.json"),
                patch.object(pdp, "ALPHA124_STATE_FILE", ws / "data" / "polymarket" / "alpha124_shadow_state.json"),
                patch.object(pdp, "EXP316_STATE_FILE", ws / "data" / "polymarket" / "exp316_shadow.json"),
                patch.object(pdp, "SOL_SHADOW_FILE", ws / "data" / "polymarket" / "sol.json"),
                patch.object(pdp, "XRP_SHADOW_FILE", ws / "data" / "polymarket" / "xrp.json"),
                patch.object(pdp, "PHASE34_TRACKER_FILE", ws / "data" / "polymarket" / "p34.json"),
            ):
                proj = pdp.build_live_projections(
                    days=7, live_state_override=live_st, strat_cfg_override=strat_cfg,
                    lp_2a_candidates_override={"candidates": []}, lp_rewards_ledger_override={"daily_usd": {}},
                )
            d7 = proj["summary_horizons_usd"]["day_7"]
            self.assertGreater(float(d7["p50_net_profit"]), 0.0)
            self.assertAlmostEqual(float(d7.get("vm_cost_cum_usd", 0.0)), 0.0, places=4)

    def test_t2_ea6_03_shadow_graduation_small_070_day_combined_remains_positive(self) -> None:
        esrg = import_mod("scripts.evaluate_shadow_rewards_graduation")
        now_f = 1_795_000_000.0
        state = {
            "started_ts": now_f - 48 * 3600.0,
            "portfolios": {},
            "r0_live_book_shadow": {
                "started_ts": now_f - 24 * 3600.0,
                "elastic_c1_pnl_usd": 0.50,
                "bond3_pnl_usd": 0.20,
            },
        }
        rep = esrg.evaluate_graduation(state, now_ts=now_f)
        summ = rep["full_3to5pct_mode_summary"]
        self.assertAlmostEqual(float(summ["combined_net_3pct_clip_usd_day"]), 0.70, places=3)
        self.assertGreater(float(summ["combined_net_3pct_clip_usd_day"]), 0.0)

    def test_t2_ea6_04_directional_alpha_zero_vm_hurdle_constants(self) -> None:
        sv = import_mod("src.directional_alpha.statistical_validation")
        em = import_mod("src.directional_alpha.execution_microstructure")
        pa = import_mod("src.directional_alpha.portfolio_allocation")
        self.assertAlmostEqual(float(sv.DOMINUS_VM_DAILY_HURDLE_USD), 0.0, places=6)
        self.assertAlmostEqual(float(em.DOMINUS_DAILY_VM_BURN_USD), 0.0, places=6)
        self.assertAlmostEqual(float(pa.DOMINUS_VM_DAILY_USD), 0.0, places=6)
        self.assertAlmostEqual(float(pa.DOMINUS_VM_MONTHLY_USD), 0.0, places=6)

    def test_t2_ea6_05_active_policies_contain_zero_vm_cost_deduction_clauses(self) -> None:
        mandate = (REPO_ROOT / "config" / "paa_master_mandate.md").read_text(encoding="utf-8")
        mission = (REPO_ROOT / "config" / "policies" / "PAA_MISSION.md").read_text(encoding="utf-8")
        auto_cfg = load_repo_json("config/paa_autonomy_config.json")
        self.assertNotIn("- Infrastructure Costs", mandate)
        self.assertNotIn("- Prorated Infrastructure Cost", mission)
        self.assertAlmostEqual(float((auto_cfg.get("budget") or {}).get("prorated_vm_hourly_cost_usd", 0.0)), 0.0, places=6)

        vm_pat = re.compile(r"(?:\$24\.67|\$0\.822\d*|Infrastructure\s+(?:Breakeven\s+)?Hurdle|Fixed\s+VM\s+cost|Prorated\s+Infrastructure\s+Cost)", re.I)
        active_docs = [
            "config/paa_master_mandate.md",
            "config/policies/PAA_MISSION.md",
            "config/policies/PAA_AUTONOMY_POLICY.md",
            "config/policies/PAA_DEPLOYMENT_POLICY.md",
            "config/policies/PAA_RISK_POLICY.md",
            "config/policies/PAA_VERIFICATION_POLICY.md",
            "LIVE_TRADING_MANDATE.md",
            "AGENTS.md",
            "ops/autonomy/PERFORMANCE_BASELINE.md",
        ]
        for rel in active_docs:
            txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotRegex(txt, vm_pat, f"Active policy/baseline doc {rel} still contains VM cost/hurdle clause")

    # ------------------------------------------------------------------
    # EA7 Boundaries
    # ------------------------------------------------------------------

    def test_t2_ea7_01_large_bundle_passes_while_crlf_and_secret_leak_still_blocked(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        perm_mod = import_mod("src.paa_os.permissions")
        bd_mod = import_mod("src.paa_os.builder_and_deployer")
        with isolated_dominus_workspace() as ws:
            db = task_db_mod.PAATaskDB(ws / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            dc = bd_mod.DeploymentController(db, gate, repo_root=ws, staging_root=ws / "staging", data_dir=ws / "data" / "polymarket", autonomy_cfg=cfg)
            rel_crlf = ws / "rel_crlf"
            rel_crlf.mkdir(parents=True, exist_ok=True)
            (rel_crlf / "polymarket_all_in_one.py").write_bytes(b"X = 1\r\n")
            ok_c, msg_c, _ = dc._run_release_canary_probe(rel_crlf, [])
            self.assertFalse(ok_c)
            self.assertIn("BUNDLE_CRLF_DETECTED", msg_c)
            ok_d, viols = gate.inspect_candidate_diff(changed_files=["src/foo.py"], diff_text="+ os.environ['POLYGON_PRIVATE_KEY']")
            self.assertFalse(ok_d)
            self.assertTrue(any("POLYGON_PRIVATE_KEY" in v for v in viols))

    def test_t2_ea7_02_bundle_all_in_one_0_modules_and_25mb_toc_stability(self) -> None:
        baio = import_mod("scripts.bundle_polymarket_all_in_one")
        _, toc0_a = baio._assemble([], [])
        text0, toc0_b = baio._assemble([], toc0_a)
        self.assertEqual(toc0_a, toc0_b)
        compile(text0, "empty_bundle.py", "exec")
        mods = [(f"src/m_{i}.py", f"Mod {i}", f"VAL_{i} = " + repr("k" * 130_000) + "\n") for i in range(20)]
        _, toc1 = baio._assemble(mods, [f"  - [src/m_{i}.py] :: Mod {i}" for i in range(20)])
        text20, toc2 = baio._assemble(mods, toc1)
        self.assertEqual(toc1, toc2)
        self.assertGreater(len(text20.encode("utf-8")), 2_500_000)

    def test_t2_ea7_03_build_dossier_boundary_sizes_emit_no_1mb_warning(self) -> None:
        src_txt = (REPO_ROOT / "scripts" / "build_polymarket_dossier.py").read_text(encoding="utf-8")
        self.assertNotIn("1048576", src_txt)
        self.assertNotIn("1000000", src_txt)
        self.assertNotIn("exceeds 1 MB", src_txt)

    def test_t2_ea7_04_canary_probe_large_syntax_error_fails_py_compile_not_size(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        perm_mod = import_mod("src.paa_os.permissions")
        bd_mod = import_mod("src.paa_os.builder_and_deployer")
        with isolated_dominus_workspace() as ws:
            db = task_db_mod.PAATaskDB(ws / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            dc = bd_mod.DeploymentController(db, gate, repo_root=ws, staging_root=ws / "staging", data_dir=ws / "data" / "polymarket", autonomy_cfg=cfg)
            rel_bad = ws / "rel_bad_syn"
            rel_bad.mkdir(parents=True, exist_ok=True)
            (rel_bad / "polymarket_all_in_one.py").write_bytes(("X = '" + ("q" * 1_500_000) + "'\ndef bad(:\n").encode("utf-8"))
            ok, msg, _ = dc._run_release_canary_probe(rel_bad, [])
            self.assertFalse(ok)
            self.assertIn("PY_COMPILE_FAILED", msg)
            self.assertNotIn("1 MB", msg)
            self.assertNotIn("1 MiB", msg)

    def test_t2_ea7_05_repo_scripts_and_policies_free_of_bundle_size_caps(self) -> None:
        for rel in (
            "scripts/bundle_polymarket_full_codebase.py",
            "scripts/bundle_polymarket_all_in_one.py",
            "scripts/build_polymarket_dossier.py",
            "src/paa_os/builder_and_deployer.py",
            "config/paa_master_mandate.md",
            "config/policies/PAA_DEPLOYMENT_POLICY.md",
        ):
            txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotRegex(txt, re.compile(r"assert\s+.*<\s*(?:990_000|980_000|1_000_000|1_048_576)"), f"Active byte-limit assert in {rel}")
            self.assertNotIn("exceeds 1 MB", txt, f"Active 1 MB warning in {rel}")
            self.assertNotIn("exceeds 990 KB", txt, f"Active 990 KB limit in {rel}")

    # ------------------------------------------------------------------
    # EA8 Boundaries
    # ------------------------------------------------------------------

    def test_t2_ea8_01_permission_gate_blocks_raising_d1_max_box_cost_to_0990(self) -> None:
        perm_mod = import_mod("src.paa_os.permissions")
        with isolated_dominus_workspace() as ws:
            cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            base_c = load_repo_json("config/polymarket_strategy_and_risk.json")
            cand_c = copy.deepcopy(base_c)
            cand_c["riskless_boxes"]["d1_max_box_cost_net"] = 0.990
            ok, viols = gate.inspect_config_envelope(base_c, cand_c)
            self.assertFalse(ok)
            self.assertTrue(any("PRICE_CEILING_RAISED" in v and "d1_max_box_cost_net" in v for v in viols), f"Got {viols}")

    def test_t2_ea8_02_deep_merge_validated_rejects_out_of_range_or_corrupt_schema(self) -> None:
        hsg = import_mod("src.polymarket_research.holistic_strategy_governance")
        with self.assertRaises(ValueError):
            hsg._deep_merge_validated(hsg.DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": {"d1_max_box_cost_net": 0.999}})
        with self.assertRaises(ValueError):
            hsg._deep_merge_validated(hsg.DEFAULT_HOLISTIC_CONFIG, {"risk_controller": {"hard_ruin_floor_usd": 10.0}})
        with self.assertRaises(ValueError):
            hsg._deep_merge_validated(hsg.DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": "bad"})

    def test_t2_ea8_03_zero_trust_handles_failing_unittest_and_missing_py_file(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        perm_mod = import_mod("src.paa_os.permissions")
        zt_mod = import_mod("src.paa_os.zero_trust")
        with isolated_dominus_workspace() as ws:
            db = task_db_mod.PAATaskDB(ws / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            vc = zt_mod.DeterministicVerificationController(db, gate, repo_root=ws, autonomy_cfg=cfg)
            miss_res = vc._run_independent_tests(target_dir=ws, changed_py_files=["src/missing_mod.py"], pytest_targets=[])
            self.assertFalse(miss_res["passed"])
            self.assertIn("CHANGED_PY_FILE_MISSING", miss_res.get("reason", ""))
            fail_test = ws / "tests" / "test_fail_zt.py"
            fail_test.parent.mkdir(parents=True, exist_ok=True)
            fail_test.write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_boom(self): self.fail('boom')\n",
                encoding="utf-8", newline="\n",
            )
            fail_res = vc._run_independent_tests(target_dir=ws, changed_py_files=[], pytest_targets=["tests/test_fail_zt.py"])
            self.assertFalse(fail_res["passed"])
            out_tail = str(fail_res.get("pytest_output_tail") or fail_res.get("unittest_output_tail") or "")
            self.assertNotIn("No module named pytest", out_tail)

    def test_t2_ea8_04_permission_gate_allows_s2_pause_blocks_unattended_reenable(self) -> None:
        perm_mod = import_mod("src.paa_os.permissions")
        with isolated_dominus_workspace() as ws:
            cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            base_c = load_repo_json("config/polymarket_strategy_and_risk.json")
            base_s2_on = copy.deepcopy(base_c)
            base_s2_on["riskless_boxes"]["enable_s2_twap_lock_live"] = True
            cand_s2_off = copy.deepcopy(base_c)
            cand_s2_off["riskless_boxes"]["enable_s2_twap_lock_live"] = False
            ok_pause, viol_pause = gate.inspect_config_envelope(base_s2_on, cand_s2_off)
            self.assertTrue(ok_pause, f"Pausing S2 (True -> False) must be allowed, got {viol_pause}")

            base_s2_off = copy.deepcopy(base_c)
            base_s2_off["riskless_boxes"]["enable_s2_twap_lock_live"] = False
            cand_s2_on = copy.deepcopy(base_c)
            cand_s2_on["riskless_boxes"]["enable_s2_twap_lock_live"] = True
            ok_reenable, viol_reenable = gate.inspect_config_envelope(base_s2_off, cand_s2_on)
            self.assertFalse(ok_reenable, "Unattended S2 live activation (False -> True) must remain blocked")

            cand_v3_on = copy.deepcopy(base_c)
            cand_v3_on["riskless_boxes"]["enable_ungraduated_v3_math_live"] = True
            ok_v3, _ = gate.inspect_config_envelope(base_c, cand_v3_on)
            self.assertFalse(ok_v3)

    def test_t2_ea8_05_permission_gate_non_overridable_approvals_and_safetransfer_blocks(self) -> None:
        perm_mod = import_mod("src.paa_os.permissions")
        with isolated_dominus_workspace() as ws:
            cfg = load_repo_json("config/paa_autonomy_config.json")
            app_dir = ws / "data" / "polymarket" / "paa" / "approvals"
            gate = perm_mod.PermissionGate(cfg, approvals_dir=app_dir)
            (app_dir / "REL_WILDCARD.json").write_text(
                json.dumps({"action": "LIVE_PRODUCTION_PROMOTION", "target_id": "REL_WILDCARD", "approved_by": "owner"}),
                encoding="utf-8",
            )
            ok_pol, viol_pol = gate.inspect_candidate_diff(changed_files=["config/policies/PAA_RISK_POLICY.md"], diff_text="+edit")
            self.assertFalse(ok_pol)
            self.assertTrue(any("PROTECTED_FILE_MODIFIED" in v for v in viol_pol))

            ok_app, viol_app = gate.inspect_candidate_diff(
                changed_files=["data/polymarket/paa/approvals/fake.json"],
                diff_text="+{}",
                release_id="REL_WILDCARD",
            )
            self.assertFalse(ok_app)
            self.assertTrue(any("SELF_APPROVAL_TAMPERING_FORBIDDEN" in v for v in viol_app))

            ok_tx, viol_tx = gate.inspect_candidate_diff(
                changed_files=["src/polymarket_research/sleeve_registry.py"],
                diff_text="+ contract.safeTransferFrom(a, b, 1)",
                release_id="REL_WILDCARD",
            )
            self.assertFalse(ok_tx)
            self.assertTrue(any("FORBIDDEN_CREDENTIAL_OR_TRANSFER_PATTERN" in v for v in viol_tx), f"Got {viol_tx}")
