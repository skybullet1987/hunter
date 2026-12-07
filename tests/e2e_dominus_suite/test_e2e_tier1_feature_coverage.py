"""
Tier 1 E2E Feature Coverage Tests (40 Tests: T1-EA1-01 .. T1-EA8-05).

Requirement-driven, opaque-box verification across all 8 Dominus requirement areas:
  - EA1: LP_2A Pause, _hard_stop_gap Cap & Shadow Auto-Grad / Domain B Retirement
  - EA2: S2 Live Pause, MODE_4B Disabled & R1 Daily Loss Breaker Decoupling
  - EA3: R0 Execution Safety & Velocity (D1 5m/15m/1h Sequential, CAL1/COND1/B3/CM_B3/FED1/M3/C1)
  - EA4: Forensic Audit & Async CLOB Heartbeat Decoupling
  - EA5: Runtime Contracts, Production Bug Fixes & Manifest/Discovery QA
  - EA6: VM Infrastructure Cost Removal Across Accounting, Projections, Strategy & Policies
  - EA7: <1 MB / Byte-Size Limit Removal Across Bundlers, Dossier, Canary & Policies
  - EA8: Policy, Config & Governance Internal Consistency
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
    init_temp_git_repo,
    isolated_dominus_workspace,
    load_repo_json,
    make_2leg_cand_dict,
    make_mock_executor,
    make_mock_harvester,
    make_v8_book,
    run_cli,
    run_harvester_bounded,
    write_temp_config,
)


def _lp2a_gap_harvester(ws_dir: Path, *, rec_age_sec: float, best_bid: float, max_scratch_usd: float = 1.00) -> Any:
    now_f = 1_795_000_000.0
    hv = make_mock_harvester(
        ws_dir,
        nav_usd=205.53,
        dry_run=False,
        rb_cfg={
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_max_scratch_loss_usd": max_scratch_usd,
            "v8_lp_2a_max_scratch_per_share": 0.08,
            "v8_lp_2a_enable_gap_passive_recovery": True,
        },
        active_positions={
            "lp2a_gap_slot_1": {
                "trade_id": "lp2a_gap_slot_1",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "market_id": "910001",
                "condition_id": "0xcond_910001",
                "yes_token_id": "1001" * 6,
                "no_token_id": "2002" * 6,
                "entry_shares": 10.0,
                "q_shares": 10.0,
                "notional_usd": 10.0,
                "ask_yes_px": 0.55,
                "ask_no_px": 0.55,
                "ask_yes_order_id": "oid_yes_filled",
                "ask_no_order_id": "",
                "filled_yes_shares": 10.0,
                "filled_yes_cash_usd": 4.50,
                "filled_no_shares": 0.0,
                "filled_no_cash_usd": 0.0,
                "entry_cost_usd": 10.0,
                "entry_ts": now_f - 120.0,
                "tick_size": 0.01,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "_ws_book_age_sec": 0.2,
                "_lp2a_gap_recovery_since_ts": now_f - rec_age_sec,
                "_latest_yes_book": {"bids": [{"price": 0.45, "size": 50.0}], "asks": [{"price": 0.55, "size": 50.0}]},
                "_latest_no_book": {"bids": [{"price": best_bid, "size": 50.0}], "asks": [{"price": 0.60, "size": 50.0}]},
            }
        },
    )
    hv.executor.merge_complete_set_positions = lambda *a, **kw: {"success": True, "merged": True}
    hv.executor.cancel_sell_order = lambda *a, **kw: {"is_canceled": True, "matched": 0.0}
    hv.executor.cancel_order = lambda *a, **kw: {"is_canceled": True, "matched": 0.0}
    hv.executor.get_order_status = lambda *a, **kw: {"status": "CANCELED", "size_matched": 0.0}
    return hv, now_f


class Tier1FeatureCoverageTests(E2ENetworkIsolatedTestCase):
    """Tier 1: 40 Core Requirement Tests (5 per EA1..EA8)."""

    # ------------------------------------------------------------------
    # EA1: LP_2A Pause, _hard_stop_gap Cap & Shadow Auto-Grad / Domain B
    # ------------------------------------------------------------------

    def test_t1_ea1_01_lp2a_disabled_in_repo_strategy_config(self) -> None:
        hsg = import_mod("src.polymarket_research.holistic_strategy_governance")
        live_cfg = load_repo_json("config/polymarket_strategy_and_risk.json")
        merged = hsg._deep_merge_validated(hsg.DEFAULT_HOLISTIC_CONFIG, live_cfg)
        rb = merged.get("riskless_boxes") or {}
        self.assertIs(rb.get("enable_v8_lp_2a_cover_floor_complete_set"), False)
        self.assertIs(rb.get("v8_lp_2a_allow_managed_loss_quoter"), False)

    def test_t1_ea1_02_lp2a_paused_opens_zero_slots_leaving_r0_collateral(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=True)
            cand_file = hv._lp2a_ws_candidates_path
            cand_file.write_text(
                json.dumps([{"market_id": "910099", "yes_token_id": "1" * 24, "no_token_id": "2" * 24}]),
                encoding="utf-8",
            )
            res = rp2.step_v8_lp_2a_cover_floor_orchestrator(hv, now_ts=1_795_000_000.0)
            self.assertEqual(len([p for p in hv.active_positions.values() if p.get("sleeve") == "LP_2A_COVER_FLOOR_COMPLETE_SET"]), 0)
            self.assertEqual(int((res.get("entered") if isinstance(res, dict) else 0) or 0), 0)
            cand_d1 = make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE", box_cost_net=0.96)
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            ok, _, rsn = sc.evaluate_d1_and_r0_box_graduation_gate(
                hv, cand_d1, box_type="DOMINANCE", sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
                cand_asset="BTC", zero_fee_box=True, zf_c1_merge_ok=False, zf1_cap=0.995,
                ft_cert_2l=True, by_sl_map={}, by_da_map={}, exp_d1={}, rb_gov_m=rb_cfg,
                rcfg_b1={}, enforce_paused_rb=True, riskless_only_mode=True, now_ts=time.time(),
            )
            self.assertTrue(ok, f"Expected R0 D1 allowed with LP_2A paused, got {rsn}")

    def test_t1_ea1_03_lp2a_hard_stop_gap_triggers_before_45s_delay(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        with isolated_dominus_workspace() as ws:
            hv, now_f = _lp2a_gap_harvester(ws, rec_age_sec=5.0, best_bid=0.40, max_scratch_usd=1.00)
            rp2.step_v8_lp_2a_cover_floor_orchestrator(hv, now_ts=now_f)
            self.assertGreater(
                len(hv.executor.unwind_calls),
                0,
                "LP_2A _hard_stop_gap must trigger immediate unwind at age=5s (<45s) when loss >= max_scratch_usd",
            )

    def test_t1_ea1_04_shadow_graduation_domain_b_24_b3_passes_or_retires_consistently(self) -> None:
        esrg = import_mod("scripts.evaluate_shadow_rewards_graduation")
        now_f = 1_795_000_000.0
        state = {
            "started_ts": now_f - 50 * 3600.0,
            "portfolios": {},
            "b3_passive_merge_pol_sports": {
                "rt_minutes_active": 49.0 * 60.0,
                "rt_closed_trades": 28,
                "rt_maker_exits": 24,
                "rt_merge_exits": 4,
                "rt_taker_timeout_exits": 0,
                "rt_taker_stop_exits": 0,
                "rt_realized_pnl_usd": 5.50,
                "rt_gross_wins_usd": 6.50,
                "rt_gross_losses_usd": 1.00,
                "rt_max_single_loss_usd": 0.45,
                "rt_by_fee_type": {"politics_elections_fees": {"closed": 28, "net_pnl_usd": 5.50}},
            },
        }
        rep = esrg.evaluate_graduation(state, now_ts=now_f)
        db = rep["domain_b"]
        self.assertIn(db["status"], {"READY_FOR_CANARY_GRADUATION", "DEAD_RETIRE_PERMANENT", "RETIRED_PERMANENTLY"})
        if db["status"] == "READY_FOR_CANARY_GRADUATION":
            pm = db["promotion_manifest"]
            self.assertEqual(pm["winner_track"], "24_B3_NO_TAKER_DUMP_POLITICS")
            self.assertLessEqual(float(pm["config_deltas"]["riskless_boxes.domain_b_rebate_maker_cap_usd"]), 25.0)
            self.assertLessEqual(int(pm["config_deltas"]["riskless_boxes.domain_b_rebate_maker_max_slots"]), 2)

    def test_t1_ea1_05_shadow_graduation_blocks_zero_2leg_domain_a_and_retires_bad_domain_b(self) -> None:
        esrg = import_mod("scripts.evaluate_shadow_rewards_graduation")
        now_f = 1_795_000_000.0
        state = {
            "started_ts": now_f - 50 * 3600.0,
            "portfolios": {
                "0_CONTROL_V125": {
                    "minutes_scored": 3000,
                    "gross_reward_usd": 1.0,
                    "realized_scratch_pnl_usd": -0.2,
                    "max_single_scratch_loss_usd": 0.2,
                    "fills_1leg": 4,
                    "two_leg_fills": 4,
                },
                "17_A2_Q2_ULTRA_DEAD_L1": {
                    "minutes_scored": 3000,
                    "gross_reward_usd": 6.0,
                    "realized_scratch_pnl_usd": -0.5,
                    "max_single_scratch_loss_usd": 0.5,
                    "fills_1leg": 5,
                    "two_leg_fills": 0,
                    "single_leg_fills": 5,
                },
            },
            "b1_rebate_pol_sports": {
                "rt_minutes_active": 3000.0,
                "rt_closed_trades": 25,
                "rt_maker_exits": 22,
                "rt_realized_pnl_usd": -1.5,
                "rt_gross_wins_usd": 1.0,
                "rt_gross_losses_usd": 2.5,
                "rt_max_single_loss_usd": 0.5,
            },
            "b2_obi_pol_sports": {
                "rt_minutes_active": 3000.0,
                "rt_closed_trades": 25,
                "rt_maker_exits": 22,
                "rt_realized_pnl_usd": 0.5,
                "rt_gross_wins_usd": 2.0,
                "rt_gross_losses_usd": 1.5,
                "rt_max_single_loss_usd": 0.5,
            },
        }
        rep = esrg.evaluate_graduation(state, now_ts=now_f)
        self.assertIn(rep["domain_b"]["status"], {"DEAD_RETIRE_PERMANENT", "RETIRED_PERMANENTLY"})
        self.assertNotEqual(
            rep["domain_a"]["status"],
            "READY_FOR_LIVE_GRADUATION",
            "Domain A track with 0 two_leg_fills (0/5) must NOT graduate on unhedged single-leg luck",
        )

    # ------------------------------------------------------------------
    # EA2: S2 Live Pause, MODE_4B Disabled & R1 Daily Breaker Decoupling
    # ------------------------------------------------------------------

    def test_t1_ea2_01_s2_and_mode4b_disabled_in_config_and_gate(self) -> None:
        hsg = import_mod("src.polymarket_research.holistic_strategy_governance")
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        live_cfg = load_repo_json("config/polymarket_strategy_and_risk.json")
        merged = hsg._deep_merge_validated(hsg.DEFAULT_HOLISTIC_CONFIG, live_cfg)
        rb = merged.get("riskless_boxes") or {}
        self.assertIs(rb.get("enable_s2_twap_lock_live"), False)
        self.assertIs(rb.get("enable_mode_4b_maker_fok_canary"), False)
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False, rb_cfg=rb)
            cand_s2 = make_2leg_cand_dict(sleeve_source="S2_RTDS_EXACT_TWAP_INTEGRATOR", box_type="SINGLE_LEG_LOCK", p_model=0.995)
            ok, _, rsn = sc.evaluate_d1_and_r0_box_graduation_gate(
                hv, cand_s2, box_type="SINGLE_LEG_LOCK", sleeve_src="S2_RTDS_EXACT_TWAP_INTEGRATOR",
                cand_asset="ZEC", zero_fee_box=False, zf_c1_merge_ok=False, zf1_cap=0.985,
                ft_cert_2l=False, by_sl_map={}, by_da_map={}, exp_d1={}, rb_gov_m=rb,
                rcfg_b1={}, enforce_paused_rb=True, riskless_only_mode=True, now_ts=time.time(),
            )
            self.assertFalse(ok)
            self.assertTrue("S2" in rsn or "PAUSED" in rsn or "GUARDED_R1" in rsn, f"Unexpected S2 veto reason: {rsn}")

    def test_t1_ea2_02_alpha124_emits_zero_s2_live_candidates_when_paused(self) -> None:
        a124 = import_mod("src.polymarket_research.alpha_124_shadow_daemon")
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        hsg = import_mod("src.polymarket_research.holistic_strategy_governance")
        now_f = time.time()
        live_cfg = load_repo_json("config/polymarket_strategy_and_risk.json")
        live_rb = live_cfg.get("riskless_boxes") or {}
        self.assertFalse(bool(live_rb.get("enable_s2_twap_lock_live", False)))
        paused_set = {str(x).upper() for x in (live_rb.get("paused_riskless_sleeves") or [])}
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", paused_set)

        with isolated_dominus_workspace():
            d = a124.Alpha124ShadowDaemon.__new__(a124.Alpha124ShadowDaemon)
            d.single_scan = False
            d.graduated_sleeves = set()
            d.closed_positions = []
            d.by_sleeve = {}
            d.is_sleeve_grad8_ready = lambda sl: False
            d.emitted_live = []
            d.emit_live_single_leg_lock_candidate = (
                lambda **kw: d.emitted_live.append(("TAKER", kw.get("sleeve_source"))) or True
            )
            d.emit_live_single_leg_maker_lock_candidate = (
                lambda **kw: d.emitted_live.append(("MAKER", kw.get("sleeve_source"))) or True
            )
            spec = a124.TwapCandleMarketSpec(
                asset="BTC",
                horizon="5m",
                market_id="991001",
                condition_id="0xcond991001",
                title="BTC Up or Down",
                start_iso="",
                end_iso="",
                start_ts=now_f - 285.0,
                end_ts=now_f + 15.0,
                up_token="1" * 24,
                down_token="2" * 24,
                fee_rate=0.05,
                fee_exponent=1.0,
                neg_risk=False,
                twap_lookback_sec=60,
                resolution_source="chainlink",
            )
            samples = [(now_f - 60.0 + i, 100500.0 + (i % 3) * 1.0) for i in range(55)]
            bk_win = {"bids": [{"price": 0.94, "size": 100.0}], "asks": [{"price": 0.96, "size": 100.0}]}
            bk_opp = {"bids": [{"price": 0.03, "size": 100.0}], "asks": [{"price": 0.05, "size": 100.0}]}

            merged_live = hsg._deep_merge_validated(hsg.DEFAULT_HOLISTIC_CONFIG, live_cfg)
            with patch.object(hsg.GLOBAL_GOVERNANCE_MANAGER, "_snapshot", merged_live):
                rp2.maybe_emit_s2_live_locks(
                    d,
                    spec=spec,
                    k_open=100000.0,
                    eval_now=now_f,
                    rem_sec=15.0,
                    samples=samples,
                    off_twap_60=100500.0,
                    bk=bk_win,
                    bk_opp=bk_opp,
                )
                can_s2 = d._can_emit_zero_loss_math_live(
                    "S2_RTDS_EXACT_TWAP_INTEGRATOR", now_f + 15.0, now_f, p_model=0.995
                )
            self.assertFalse(can_s2)
            self.assertEqual(len(d.emitted_live), 0)

            enabled_cfg = copy.deepcopy(merged_live)
            enabled_cfg["riskless_boxes"]["strict_pure_riskless_mode"] = False
            enabled_cfg["riskless_boxes"]["enable_s2_twap_lock_live"] = True
            enabled_cfg["riskless_boxes"]["paused_riskless_sleeves"] = [
                s
                for s in (enabled_cfg["riskless_boxes"].get("paused_riskless_sleeves") or [])
                if str(s).upper() not in {"S2_RTDS_EXACT_TWAP_INTEGRATOR", "S2_EXACT_TWAP_LOCK"}
            ]
            with patch.object(hsg.GLOBAL_GOVERNANCE_MANAGER, "_snapshot", enabled_cfg):
                res_on = rp2.maybe_emit_s2_live_locks(
                    d,
                    spec=spec,
                    k_open=100000.0,
                    eval_now=now_f,
                    rem_sec=15.0,
                    samples=samples,
                    off_twap_60=100500.0,
                    bk=bk_win,
                    bk_opp=bk_opp,
                )
            self.assertTrue(res_on)
            self.assertGreaterEqual(len(d.emitted_live), 1)

    def test_t1_ea2_03_r1_daily_loss_breaker_does_not_deadlock_on_unfilled_b2_quotes(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(
                ws,
                nav_usd=205.53,
                dry_run=False,
                closed_positions=[],
                pending_entry_intents={
                    "intent_b2_1": {
                        "sleeve": "B2_BARRIER_NO_LOCK",
                        "live_maker_anchor_inflight": True,
                        "posted_notional_usd": 6.00,
                        "matched_notional_usd": 0.0,
                        "reserved_usd": 6.00,
                        "notional_usd": 6.00,
                        "entry_order_id": "ord_b2_1",
                        "token_id": "1" * 24,
                    },
                    "intent_b2_2": {
                        "sleeve": "B2_BARRIER_NO_LOCK",
                        "live_maker_anchor_inflight": True,
                        "posted_notional_usd": 5.73,
                        "matched_notional_usd": 0.0,
                        "reserved_usd": 5.73,
                        "notional_usd": 5.73,
                        "entry_order_id": "ord_b2_2",
                        "token_id": "1" * 24,
                    },
                },
            )
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            veto = sc.evaluate_r1_and_faml_daily_loss_breaker(
                hv, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", include_open_risk=True, candidate_notional_usd=5.0,
            )
            self.assertIsNone(
                veto,
                f"Unfilled resting B2 quotes ($11.73) with $0.00 realized loss must NOT deadlock healthy B2 (got {veto})",
            )

    def test_t1_ea2_04_r1_breaker_allows_concurrent_sp2_and_b2_resting_quotes(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(
                ws,
                nav_usd=205.53,
                dry_run=False,
                closed_positions=[],
                pending_entry_intents={
                    "intent_sp2": {
                        "sleeve": "SP2_NBA_ENDGAME_LOCK",
                        "live_maker_anchor_inflight": True,
                        "posted_notional_usd": 6.00,
                        "matched_notional_usd": 0.0,
                        "reserved_usd": 6.00,
                        "notional_usd": 6.00,
                        "entry_order_id": "ord_sp2_1",
                        "token_id": "1" * 24,
                    },
                    "intent_b2": {
                        "sleeve": "B2_BARRIER_NO_LOCK",
                        "live_maker_anchor_inflight": True,
                        "posted_notional_usd": 6.00,
                        "matched_notional_usd": 0.0,
                        "reserved_usd": 6.00,
                        "notional_usd": 6.00,
                        "entry_order_id": "ord_b2_3",
                        "token_id": "1" * 24,
                    },
                },
            )
            rb_cfg = dict(load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {})
            rb_cfg["non_r0_max_per_factor_direction_usd"] = 0.0
            rb_cfg["non_r0_max_per_factor_direction_nav_pct"] = 0.0
            rb_cfg["non_r0_max_total_open_exposure_usd"] = 0.0
            rb_cfg["non_r0_max_total_open_exposure_nav_pct"] = 0.0
            veto = sc.evaluate_r1_and_faml_daily_loss_breaker(
                hv, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", include_open_risk=True, candidate_notional_usd=5.0,
            )
            self.assertIsNone(veto, f"Concurrent resting SP2+B2 quotes at $0.00 realized loss got deadlocked: {veto}")

    def test_t1_ea2_05_r1_daily_loss_cap_halts_r1_while_preserving_r0(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_f = time.time()
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(
                ws,
                nav_usd=205.53,
                dry_run=False,
                closed_positions=[
                    {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": -8.00, "won": False, "notional_usd": 8.0, "exit_ts": now_f - 60.0},
                ],
            )
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            veto = sc.evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_f)
            self.assertIsNotNone(veto)
            self.assertIn("R1_DAILY_LOSS_CAP_REACHED", str(veto))
            cand_d1 = make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE", box_cost_net=0.96)
            ok_r0, _, rsn_r0 = sc.evaluate_d1_and_r0_box_graduation_gate(
                hv, cand_d1, box_type="DOMINANCE", sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
                cand_asset="BTC", zero_fee_box=True, zf_c1_merge_ok=False, zf1_cap=0.995,
                ft_cert_2l=True, by_sl_map={}, by_da_map={}, exp_d1={}, rb_gov_m=rb_cfg,
                rcfg_b1={}, enforce_paused_rb=True, riskless_only_mode=True, now_ts=now_f,
            )
            self.assertTrue(ok_r0, f"Pure R0 D1 must remain unaffected by R1 loss cap, got {rsn_r0}")

    # ------------------------------------------------------------------
    # EA3: R0 Execution Safety & Velocity
    # ------------------------------------------------------------------

    def _run_d1_step3_probe(self, ws: Path, *, horizon_a: str, horizon_b: str, fee_rate: float) -> Dict[str, Any]:
        hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False)
        recorded: List[Dict[str, Any]] = []
        hv._call_atomic_box_sync = lambda s3: (recorded.append(dict(s3)) or {"executed": True, "reason": "CAPTURED"})
        hv._d1_step4_commit_result = lambda s1, s3, res, defer_save=False: (res, {})
        hv._wallet_token_balance = lambda tok: (0.0, 0.0)
        hv.executor.get_market_books_batch = lambda toks: {
            t: (
                {"asks": [{"price": 0.45, "size": 100.0}], "bids": [{"price": 0.44, "size": 100.0}], "tick_size": "0.01"}
                if t in {"1" * 24, "2" * 24}
                else {"asks": [{"price": 0.99, "size": 100.0}], "bids": [{"price": 0.01, "size": 100.0}], "tick_size": "0.01"}
            )
            for t in toks
        }
        now_f = time.time()
        tte_sec = 180.0 if horizon_a == "5m" else (600.0 if horizon_a == "15m" else 1800.0)
        cand = make_2leg_cand_dict(
            sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX",
            box_type="DOMINANCE",
            box_cost_net=0.94,
            fee_rate_a=fee_rate,
            fee_rate_b=fee_rate,
            expiry_ts=now_f + tte_sec,
            extra={
                "leg_a_side": "UP",
                "leg_b_side": "DOWN",
                "corridor_bps": 25.0,
                "leg_a_strike": 90000.0,
                "leg_b_strike": 90250.0,
                "leg_a_opp_token_id": "3" * 24,
                "leg_b_opp_token_id": "4" * 24,
                "leg_a_horizon": horizon_a,
                "leg_b_horizon": horizon_b,
                "pair_horizons": f"{horizon_a}_{horizon_b}",
                "leg_a_limit_price": 0.47,
                "leg_b_limit_price": 0.47,
                "leg_a_avail_shares": 100.0,
                "leg_b_avail_shares": 100.0,
                "net_paired_shares": 12.0,
                "shares": 12.0,
                "fee_rate_verified": True,
            },
        )
        hv.maybe_execute_graduated_d1_box(cand)
        self.assertTrue(recorded, "Expected D1 candidate to reach _call_atomic_box_sync")
        return recorded[0]

    def test_t1_ea3_01_d1_5m_fee_bearing_uses_sequential_dispatch(self) -> None:
        with isolated_dominus_workspace() as ws:
            s3 = self._run_d1_step3_probe(ws, horizon_a="5m", horizon_b="5m", fee_rate=0.05)
            self.assertFalse(bool(s3.get("use_parallel_d1")), "5m fee-bearing D1 must dispatch sequentially (use_parallel_d1=False)")

    def test_t1_ea3_02_d1_15m_and_1h_fee_bearing_use_sequential_dispatch(self) -> None:
        with isolated_dominus_workspace() as ws:
            s3_15m = self._run_d1_step3_probe(ws, horizon_a="15m", horizon_b="15m", fee_rate=0.05)
            self.assertFalse(bool(s3_15m.get("use_parallel_d1")), "15m fee-bearing D1 must dispatch sequentially (use_parallel_d1=False)")
            s3_1h = self._run_d1_step3_probe(ws, horizon_a="1h", horizon_b="1h", fee_rate=0.05)
            self.assertFalse(bool(s3_1h.get("use_parallel_d1")), "1h fee-bearing D1 must dispatch sequentially (use_parallel_d1=False)")

    def test_t1_ea3_03_hyper_growth_zero_fee_cal1_84h_not_blocked_by_48h_cap(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False)
            hv.executor.client._mock_children = None
            delattr(hv.executor.client, "_mock_children")
            hv._wallet_token_balance = lambda tok: (0.0, 0.0)
            hv.executor.get_market_books_batch = lambda toks: {
                t: {"asks": [{"price": 0.45, "size": 100.0}], "bids": [{"price": 0.44, "size": 100.0}], "tick_size": "0.01"}
                for t in toks
            }
            now_f = time.time()
            cand = make_2leg_cand_dict(
                sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                box_type="MACRO_DOMINANCE",
                box_cost_net=0.97,
                fee_rate_a=0.0,
                fee_rate_b=0.0,
                expiry_ts=now_f + (84.66 * 3600.0),
                extra={
                    "leg_a_limit_price": 0.48,
                    "leg_b_limit_price": 0.49,
                    "leg_a_avail_shares": 100.0,
                    "leg_b_avail_shares": 100.0,
                    "net_paired_shares": 12.0,
                    "shares": 12.0,
                    "fee_rate_verified": True,
                },
            )
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            ok, own_grad, rsn = sc.evaluate_d1_and_r0_box_graduation_gate(
                hv, cand, box_type="MACRO_DOMINANCE", sleeve_src="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                cand_asset="BTC", zero_fee_box=True, zf_c1_merge_ok=False, zf1_cap=0.995,
                ft_cert_2l=True, by_sl_map={}, by_da_map={}, exp_d1={}, rb_gov_m=rb_cfg,
                rcfg_b1={}, enforce_paused_rb=True, riskless_only_mode=True, now_ts=now_f,
            )
            self.assertTrue(ok, f"CAL1 84.66h box blocked at graduation gate: {rsn}")
            s1 = hv._d1_step1_gate_and_preempt(cand, concurrent_ok=False)
            self.assertTrue(
                bool(s1.get("_s1_ok")),
                f"0%-fee CAL1 at 84.66h under HYPER_GROWTH ($205.53) must NOT be rejected by 48h TTE cap: {s1}",
            )

    def test_t1_ea3_04_b3_cm_b3_fed1_m3_pass_verified_2leg_bridge_and_alpha124_window(self) -> None:
        a124 = import_mod("src.polymarket_research.alpha_124_shadow_daemon")
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_f = time.time()
        with isolated_dominus_workspace():
            d = a124.Alpha124ShadowDaemon.__new__(a124.Alpha124ShadowDaemon)
            d.single_scan = False
            d.graduated_sleeves = set()
            d.closed_positions = []
            d.by_sleeve = {}
            d.is_sleeve_grad8_ready = lambda sl: False
            for sl, ttl_h in (
                ("B3_BARRIER_MONO_BOX", 240.0),
                ("CM_B3_PYTH_BARRIER_BOX", 240.0),
                ("FED1_CENTRAL_BANK_LP_BOX", 120.0),
                ("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", 120.0),
            ):
                self.assertTrue(
                    d._can_emit_zero_loss_math_live(sl, now_f + ttl_h * 3600.0, now_f, p_model=1.0),
                    f"{sl} should be allowed by _can_emit_zero_loss_math_live at {ttl_h}h",
                )
                cand = make_2leg_cand_dict(sleeve_source=sl, box_type="BARRIER_MONO", box_cost_net=0.95)
                self.assertTrue(sc.is_verified_full_throttle_2leg_box(cand), f"{sl} must pass full-throttle 2-leg box verifier")

    def test_t1_ea3_05_c1_complete_set_supports_maker_first_quoting(self) -> None:
        a124 = import_mod("src.polymarket_research.alpha_124_shadow_daemon")
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        hsg = import_mod("src.polymarket_research.holistic_strategy_governance")
        live_cfg = load_repo_json("config/polymarket_strategy_and_risk.json")
        merged = hsg._deep_merge_validated(hsg.DEFAULT_HOLISTIC_CONFIG, live_cfg)
        live_rb = merged["riskless_boxes"]

        self.assertEqual(rp2.is_c1_passive_maker_permitted("ZEROFEE1_C1_COMPLETE_SET", live_rb, riskless_only_mode=True), (True, "OK"))
        disabled_rb = dict(live_rb)
        disabled_rb["enable_c1_passive_maker_first"] = False
        self.assertEqual(rp2.is_c1_passive_maker_permitted("ZEROFEE1_C1_COMPLETE_SET", disabled_rb, riskless_only_mode=True), (False, "C1_PASSIVE_MAKER_DISABLED"))

        now_f = time.time()
        with isolated_dominus_workspace():
            d = a124.Alpha124ShadowDaemon.__new__(a124.Alpha124ShadowDaemon)
            d.single_scan = False
            d.graduated_sleeves = set()
            d.closed_positions = []
            d.by_sleeve = {}
            d._ws_books = {}
            d._last_d1_live_emit_ts = {}
            d.is_sleeve_grad8_ready = lambda sl: False
            leg_a = {"market_id": "930001", "condition_id": "0xcond930001", "token_id": "1" * 24, "fee_rate": 0.0, "fee_exponent": 1.0, "tick_size": 0.01}
            leg_b = {"market_id": "930001", "condition_id": "0xcond930001", "token_id": "2" * 24, "fee_rate": 0.0, "fee_exponent": 1.0, "tick_size": 0.01}
            bk_a = {"bids": [{"price": 0.45, "size": 50.0}], "asks": [{"price": 0.49, "size": 50.0}]}
            bk_b = {"bids": [{"price": 0.48, "size": 50.0}], "asks": [{"price": 0.51, "size": 50.0}]}
            with patch.object(hsg.GLOBAL_GOVERNANCE_MANAGER, "_snapshot", merged):
                ok_post = d.post_c1_passive_maker_anchor(
                    asset="BTC",
                    dedupe_key="c1_passive_930001",
                    leg_a=leg_a,
                    leg_b=leg_b,
                    bk_a=bk_a,
                    bk_b=bk_b,
                    close_ts=now_f + 1800.0,
                    title="C1 Passive Maker Test",
                    now_ts=now_f,
                )
            self.assertTrue(ok_post)
            self.assertTrue(a124.D1_LIVE_CANDIDATES_FILE.exists())
            lines = [json.loads(ln) for ln in a124.D1_LIVE_CANDIDATES_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertTrue(lines)
            rec = lines[-1]
            self.assertEqual(rec.get("box_type"), "ZERO_FEE_MAKER_ANCHOR")
            self.assertIs(rec.get("c1_passive_maker_first"), True)
            self.assertIs(rec.get("queue_front"), True)
            self.assertLess(float(rec["anchor_bid_px"]), 0.49)
            self.assertLessEqual(float(rec["box_cost_net"]), 0.992)

        ovr = rp2.build_c1_split_sell_overround_payload(
            market_id="930001",
            condition_id="0xcond930001",
            yes_token_id="1" * 24,
            no_token_id="2" * 24,
            yes_bid=0.52,
            no_bid=0.50,
            yes_bid_sz=30.0,
            no_bid_sz=30.0,
            fee_rate=0.0,
            fee_exponent=1.0,
            neg_risk=False,
            net_revenue_per_share=1.02,
        )
        self.assertIsNotNone(ovr)
        self.assertEqual(ovr["opportunity_class"], "CLASS_A")
        self.assertIs(ovr["atomic_split_sell_rollback_verified"], True)
        self.assertAlmostEqual(float(ovr["box_cost_net"]), 0.98, places=4)
        self.assertAlmostEqual(float(ovr["min_state_net_payoff_usd"]), 0.1, places=4)
        self.assertIsNone(
            rp2.build_c1_split_sell_overround_payload(
                market_id="930001", condition_id="0xcond930001", yes_token_id="1" * 24, no_token_id="2" * 24,
                yes_bid=0.52, no_bid=0.50, yes_bid_sz=30.0, no_bid_sz=30.0,
                fee_rate=0.05, fee_exponent=1.0, neg_risk=False, net_revenue_per_share=1.02,
            )
        )
        self.assertIsNone(
            rp2.build_c1_split_sell_overround_payload(
                market_id="930001", condition_id="0xcond930001", yes_token_id="1" * 24, no_token_id="2" * 24,
                yes_bid=0.52, no_bid=0.50, yes_bid_sz=30.0, no_bid_sz=30.0,
                fee_rate=0.0, fee_exponent=1.0, neg_risk=True, net_revenue_per_share=1.02,
            )
        )

    # ------------------------------------------------------------------
    # EA4: Forensic Audit & Async CLOB Heartbeat Decoupling
    # ------------------------------------------------------------------

    def test_t1_ea4_01_forensics_flags_lp2a_scratch_cap_breach(self) -> None:
        alt = import_mod("audit_losing_trades")
        res = alt.classify_losing_trade_forensics({
            "trade_id": "lp2a_breach_1",
            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "close_reason": "LP_2A_MANAGED_SCRATCH",
            "net_pnl_usd": -3.57,
            "fee_rate": 0.0,
            "exit_ts": 1_795_000_000.0,
        })
        self.assertEqual(res.get("suggested_classification"), "PLUMBING_0_PARAM", f"Got {res}")

    def test_t1_ea4_02_forensics_flags_lp2a_fee_bearing_market_breach(self) -> None:
        alt = import_mod("audit_losing_trades")
        res = alt.classify_losing_trade_forensics({
            "trade_id": "lp2a_fee_1",
            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "close_reason": "LP_2A_MANAGED_SCRATCH",
            "net_pnl_usd": -0.80,
            "fee_rate": 0.05,
            "exit_ts": 1_795_000_000.0,
        })
        self.assertEqual(res.get("suggested_classification"), "PLUMBING_0_PARAM", f"Got {res}")

    def test_t1_ea4_03_forensics_allows_normal_within_cap_lp2a_scratch(self) -> None:
        alt = import_mod("audit_losing_trades")
        active_lp2a_cfg = {
            "riskless_boxes": {
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_max_scratch_loss_usd": 1.00,
                "r1_max_daily_loss_usd": 7.50,
                "paused_riskless_sleeves": [],
            }
        }
        res = alt.classify_losing_trade_forensics(
            {
                "trade_id": "lp2a_ok_1",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "close_reason": "LP_2A_MANAGED_SCRATCH",
                "net_pnl_usd": -0.45,
                "fee_rate": 0.0,
                "exit_ts": 1_795_000_000.0,
            },
            strategy_cfg=active_lp2a_cfg,
        )
        self.assertEqual(res.get("suggested_classification"), "EXPECTED_VARIANCE_NO_CHANGE", f"Got {res}")

    def test_t1_ea4_04_clob_heartbeat_continues_during_slow_redemption_poll(self) -> None:
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(
                ws,
                nav_usd=205.53,
                dry_run=False,
                active_positions={
                    "pos_hb_guard": {
                        "trade_id": "pos_hb_guard",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "market_id": "6707503",
                        "token_id": "1" * 24,
                        "umaResolutionStatus": "disputed",
                        "hold_to_maturity_lock": True,
                        "notional_usd": 5.0,
                        "entry_shares": 5.0,
                        "entry_price": 0.98,
                    }
                },
                pending_entry_intents={
                    "i1": {
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "entry_order_id": "ord_1",
                        "live_maker_anchor_inflight": True,
                        "heartbeat_ts": time.time(),
                    }
                },
            )
            hb_times: List[float] = []

            def _post_hb(*a: Any, **kw: Any) -> Dict[str, Any]:
                hb_times.append(time.monotonic())
                return {"heartbeat_id": f"hb_{len(hb_times)}"}

            def _slow_redemption(*a: Any, **kw: Any) -> int:
                time.sleep(0.85)
                return 0

            hv.executor.post_heartbeat = _post_hb
            hv.poll_onchain_redemptions = _slow_redemption
            t_start = time.monotonic()
            asyncio.run(run_harvester_bounded(hv, duration_sec=0.95, hb_interval_sec=0.20))
            self.assertLess(time.monotonic() - t_start, 3.0)
            self.assertGreaterEqual(len(hb_times), 3, f"Expected >=3 async heartbeats during 0.85s redemption poll, got {len(hb_times)}")
            self.assertIsNone(getattr(hv.executor, "_async_heartbeat_task", None))

    def test_t1_ea4_05_clob_heartbeat_400_resyncs_server_heartbeat_id(self) -> None:
        with isolated_dominus_workspace() as ws:
            calls: List[str] = []

            class _FakeClient:
                def post_heartbeat(self, heartbeat_id: str = "") -> Dict[str, Any]:
                    calls.append(heartbeat_id)
                    if len(calls) == 1:
                        err = RuntimeError("400 Invalid Heartbeat ID")
                        err.error_message = {"error": "Invalid Heartbeat ID", "heartbeat_id": "uuid-new-1"}  # type: ignore[attr-defined]
                        raise err
                    return {"heartbeat_id": "uuid-new-2"}

            ex = make_mock_executor(ws, dry_run=False, client=_FakeClient())
            ex.last_heartbeat_id = "stale-id"
            res = ex.post_heartbeat()
            self.assertEqual(res.get("heartbeat_id"), "uuid-new-2")
            self.assertEqual(ex.last_heartbeat_id, "uuid-new-2")
            self.assertEqual(ex.heartbeat_failures, 0)
            self.assertTrue(ex.is_heartbeat_healthy())

    # ------------------------------------------------------------------
    # EA5: Runtime Contracts, Production Bug Fixes & Manifest QA
    # ------------------------------------------------------------------

    def test_t1_ea5_01_compute_lp2a_tightened_pool_ub_defined_no_nameerror(self) -> None:
        v8 = import_mod("src.polymarket_research.v8_profit_maximization_engines")
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        bk = make_v8_book(
            "1" * 24,
            bids=[(0.495, 2.0), (0.49, 100.0)],
            asks=[(0.51, 100.0)],
            tick_size=0.005,
        )
        ub = v8.compute_lp2a_tightened_pool_ub(bk, max_spread=0.03, midpoint=0.50, min_size=10.0)
        self.assertIsInstance(ub, (int, float))
        self.assertAlmostEqual(float(ub), 44.444444, places=4)

        now_f = 1_795_000_000.0
        with isolated_dominus_workspace() as ws:
            cfg_p = write_temp_config(
                ws,
                overrides={
                    "riskless_boxes": {
                        "enable_v8_lp_2a_cover_floor_complete_set": True,
                        "v8_lp_2a_allow_managed_loss_quoter": True,
                        "v8_lp_2a_enable_adjusted_midpoint_and_tight_ub": True,
                        "v8_lp_2a_quote_mode": "DUAL_BUY",
                    }
                },
            )
            hv = make_mock_harvester(
                ws,
                nav_usd=205.53,
                dry_run=False,
                open_orders=[{"id": "oid_y_81005"}, {"id": "oid_n_81005"}],
                rb_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_adjusted_midpoint_and_tight_ub": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                },
                pending_entry_intents={
                    "LP2A_DB_Y_81005": {
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": "slot_lp2a_81005",
                        "slot_id": "slot_lp2a_81005",
                        "outcome": "YES",
                        "order_id": "oid_y_81005",
                        "entry_order_id": "oid_y_81005",
                        "market_id": "81005",
                        "condition_id": "0xcond81005",
                        "token_id": "1" * 24,
                        "bid_px": 0.49,
                        "posted_shares": 10.0,
                        "entry_shares": 10.0,
                        "entry_ts": now_f - 30.0,
                        "candle_expiry_ts": now_f + 86400.0,
                        "daily_pool_usd": 50.0,
                        "rewards_max_spread_cents": 3.0,
                        "rewards_min_size": 10.0,
                        "_ws_book_age_sec": 0.1,
                        "_latest_yes_book": {"bids": [{"price": 0.495, "size": 2.0}, {"price": 0.49, "size": 100.0}], "asks": [{"price": 0.51, "size": 100.0}]},
                        "_latest_no_book": {"bids": [{"price": 0.49, "size": 100.0}], "asks": [{"price": 0.51, "size": 100.0}]},
                    },
                    "LP2A_DB_N_81005": {
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": "slot_lp2a_81005",
                        "slot_id": "slot_lp2a_81005",
                        "outcome": "NO",
                        "order_id": "oid_n_81005",
                        "entry_order_id": "oid_n_81005",
                        "market_id": "81005",
                        "condition_id": "0xcond81005",
                        "token_id": "2" * 24,
                        "bid_px": 0.49,
                        "posted_shares": 10.0,
                        "entry_shares": 10.0,
                        "entry_ts": now_f - 30.0,
                        "candle_expiry_ts": now_f + 86400.0,
                        "daily_pool_usd": 50.0,
                        "rewards_max_spread_cents": 3.0,
                        "rewards_min_size": 10.0,
                    },
                },
            )
            hv._strategy_config_path = cfg_p
            res = rp2.step_v8_lp_2a_cover_floor_orchestrator(hv, now_ts=now_f)
            self.assertIsInstance(res, dict)
            it_y = hv.pending_entry_intents.get("LP2A_DB_Y_81005") or {}
            self.assertGreater(float(it_y.get("_lp2a_live_est_daily_usd", 0.0)), 0.0)

    def test_t1_ea5_02_estimate_maker_rebate_share_frac_import_and_value(self) -> None:
        ftp = import_mod("src.polymarket_research.full_throttle_pipeline")
        mmt = import_mod("src.polymarket_research.market_math_and_ticks")
        self.assertTrue(hasattr(mmt, "estimate_maker_rebate_share_frac"), "market_math_and_ticks missing estimate_maker_rebate_share_frac (F11)")
        frac = ftp._estimate_maker_rebate_share_frac(720.0, 1.0)
        self.assertAlmostEqual(float(frac), 0.20, places=4)

    def test_t1_ea5_03_eval_sll_live_book_poll_preserves_caller_subcent_tick(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        bk_oc = {"bids": [{"price": 0.01, "size": 50.0}], "asks": [{"price": 0.02, "size": 50.0}]}
        bk_wc = {"bids": [{"price": 0.96, "size": 100.0}], "asks": []}
        cand = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 0.999,
            "min_maker_edge": 0.004,
            "umaResolutionStatus": "",
            "leg_a_token_id": "1" * 24,
        }
        action, new_px, _, _ = rp2.eval_sll_live_book_poll(
            bk_oc, bk_wc, cand, posted_px=0.955, min_rb=0.950, max_rb=0.996,
            max_opp=0.02, tk_wf=0.001, enforce_b1_v53=True, is_s2_mkr=False,
            repost_n_in=0, b1_q_cap=20.0, b1_buried_s=60.0, exp_ts=time.time() + 3600.0,
            buried_since_mono=None,
        )
        self.assertEqual(action, "REPEG")
        self.assertIsNotNone(new_px)
        self.assertAlmostEqual(float(new_px), 0.961, places=4, msg=f"Caller tk_wf=0.001 was overwritten to 0.01 (got {new_px})")

    def test_t1_ea5_04_verify_prod_runtime_contracts_cli_succeeds(self) -> None:
        proc = run_cli([str(REPO_ROOT / "scripts" / "verify_prod_runtime_contracts.py")], timeout=20.0)
        self.assertEqual(proc.returncode, 0, f"verify_prod_runtime_contracts.py failed:\n{proc.stdout}\n{proc.stderr}")
        self.assertIn("PROD_RUNTIME_CONTRACTS_OK", proc.stdout)

    def test_t1_ea5_05_deploy_verify_local_manifest_passes(self) -> None:
        dpl = import_mod("scripts.deploy_polymarket_live")
        digests = dpl.verify_local_manifest(dpl.DEPLOY_MANIFEST)
        self.assertIsInstance(digests, dict)
        self.assertGreater(len(digests), 10)

    # ------------------------------------------------------------------
    # EA6: VM Infrastructure Cost Removal
    # ------------------------------------------------------------------

    def test_t1_ea6_01_paa_budget_and_accountant_zero_vm_cost(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        budget_mod = import_mod("src.paa_os.budget")
        acct_mod = import_mod("src.paa_os.accountant")
        with isolated_dominus_workspace() as ws:
            db = task_db_mod.PAATaskDB(ws / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            bm = budget_mod.BudgetManager(db, cfg)
            bm.record_ai_usage(model_name="pro", task_id="T_VM_1", input_tokens=100000, output_tokens=20000, duration_sec=1.0)
            usage = bm.get_usage_summary()
            self.assertAlmostEqual(float(usage.get("daily_infra_vm_cost_usd", 0.0)), 0.0, places=6)
            acct = acct_mod.PAAAccountant(db, bm, data_dir=ws / "data" / "polymarket", autonomy_cfg=cfg)
            ledger_ov = {
                "verified_realized_net_profit_usd": 10.00,
                "free_cash_pusd": 205.53,
                "open_cost_basis_usd": 0.0,
                "portfolio_nav_mark_to_bid_usd": 205.53,
                "portfolio_nav_at_resting_maker_usd": 205.53,
                "watchdog_alerts": [],
            }
            snap = acct.measure_and_record(live_rpc_check=False, ledger_override=ledger_ov, state_override={
                "live_bankroll": 205.53, "reconciled_nav_usd": 205.53, "active_positions": {}, "closed_positions": [],
            })
            ai_c = float(snap["research_ai_cost_usd"])
            self.assertAlmostEqual(float(snap.get("infra_cost_usd", 0.0)), 0.0, places=6)
            self.assertAlmostEqual(float(snap["net_economic_profit_usd"]), round(10.00 - ai_c, 4), places=4)

    def test_t1_ea6_02_daily_projections_zero_vm_deduction(self) -> None:
        pdp = import_mod("scripts.polymarket_daily_projections")
        with isolated_dominus_workspace() as ws:
            now_f = time.time()
            live_st = {
                "live_bankroll": 205.53,
                "total_account_equity": 205.53,
                "reconciled_nav_usd": 205.53,
                "active_positions": {},
                "closed_positions": [
                    {"sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "net_pnl_usd": 2.0, "notional_usd": 20.0, "won": True, "exit_ts": now_f - 86400 * i}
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
                    days=30,
                    live_state_override=live_st,
                    strat_cfg_override=strat_cfg,
                    lp_2a_candidates_override={"candidates": []},
                    lp_rewards_ledger_override={"daily_usd": {}},
                )
            self.assertAlmostEqual(float(proj.get("vm_infra_cost_usd_per_month", 0.0)), 0.0, places=4)
            self.assertAlmostEqual(float(proj.get("vm_infra_cost_usd_per_day", 0.0)), 0.0, places=4)
            d30 = proj["summary_horizons_usd"]["day_30"]
            self.assertAlmostEqual(float(d30.get("vm_cost_cum_usd", 0.0)), 0.0, places=4)
            self.assertAlmostEqual(float(d30.get("p50_net_after_vm_usd", d30["p50_net_profit"])), float(d30["p50_net_profit"]), places=4)

    def test_t1_ea6_03_shadow_graduation_summary_zero_vm_deduction(self) -> None:
        esrg = import_mod("scripts.evaluate_shadow_rewards_graduation")
        now_f = 1_795_000_000.0
        state = {
            "started_ts": now_f - 48 * 3600.0,
            "portfolios": {},
            "r0_live_book_shadow": {
                "started_ts": now_f - 24 * 3600.0,
                "elastic_c1_pnl_usd": 2.0,
                "bond3_pnl_usd": 1.5,
            },
        }
        rep = esrg.evaluate_graduation(state, now_ts=now_f)
        summ = rep["full_3to5pct_mode_summary"]
        self.assertAlmostEqual(float(summ.get("vm_daily_cost_usd", 0.0)), 0.0, places=6)
        e_sum = (
            float(summ["engine_1_lp"]["calibrated_net_usd_day"])
            + float(summ["engine_2_r1_and_b4"]["combined_3pct_usd_day"])
            + float(summ["engine_3_r0"]["combined_usd_day"])
            + float(summ["engine_4_rebates"]["counted_usd_day"])
        )
        self.assertAlmostEqual(float(summ["combined_net_3pct_clip_usd_day"]), e_sum, places=3)

    def test_t1_ea6_04_v8_optimizer_and_portfolio_optimizer_zero_vm_hurdle(self) -> None:
        v8 = import_mod("src.polymarket_research.v8_profit_maximization_engines")
        dmp = import_mod("src.polymarket_research.detectors_microstructure_and_portfolio")
        self.assertAlmostEqual(float(v8.compute_vm_hurdle_bps_per_hr(205.53)), 0.0, places=6)
        self.assertAlmostEqual(float(dmp.compute_infra_hurdle_bps_per_hr(205.53)), 0.0, places=6)
        bk = make_v8_book("1" * 24, bids=[(0.97, 50.0)], asks=[(0.98, 50.0)], tick_size=0.01)
        now_f = 1_795_000_000.0
        plan = v8.optimize_post_clinch_queue_jump_and_recycle(
            market_id="920001", winner_side="YES", winner_book=bk,
            fee_spec=dmp.FeeScheduleSpec(fee_type="zero_fee", fees_enabled=False, rate=0.0, exponent=1.0),
            now_ts=now_f, event_end_ts=now_f + 43200.0,
            uma_status="proposed", uma_remaining_hours=12.0,
            deterministic_clinch_verified=True, reconciled_nav_usd=205.53,
        )
        self.assertTrue(plan.clears_vm_hurdle)

    def test_t1_ea6_05_stage_b_attribution_and_command_center_zero_vm_cost(self) -> None:
        eal = import_mod("src.polymarket_research.economic_attribution_ledger")
        dcc = import_mod("scripts.dominus_command_center")
        self.assertAlmostEqual(float(eal.DEFAULT_VM_HOURLY_COST_USD), 0.0, places=6)
        rep = eal.compute_stage_b_attribution_report(
            grouped_closed=[], reconciled_equity_usd=110.0, starting_lock_equity_usd=100.0,
            equity_24h_delta_usd=5.0, daily_ai_cost_usd=0.50, all_time_ai_cost_usd=1.0,
        )
        self.assertAlmostEqual(float(rep["governing_identity"]["vm_hourly_cost_usd"]), 0.0, places=6)
        self.assertAlmostEqual(float(rep["governing_identity"]["prorated_vm_infra_cost_usd"]), 0.0, places=6)
        self.assertAlmostEqual(float(rep["north_star_kpis"]["kpi_1_net_economic_24h_usd"]), 4.50, places=4)
        self.assertAlmostEqual(float(rep["governing_identity"]["net_economic_pnl_usd"]), 9.00, places=4)
        with isolated_dominus_workspace() as ws:
            (ws / "config" / "polymarket_strategy_and_risk.json").write_text(
                json.dumps(load_repo_json("config/polymarket_strategy_and_risk.json")), encoding="utf-8"
            )
            (ws / "data" / "polymarket" / "live_harvester_state.json").write_text(
                json.dumps({
                    "live_bankroll": 205.53, "total_account_equity": 205.53, "reconciled_nav_usd": 205.53,
                    "active_positions": {}, "closed_positions": [], "pending_entry_intents": {},
                }),
                encoding="utf-8",
            )
            import sys as _sys
            _saved_src_mods = {k: v for k, v in _sys.modules.items() if k == "src" or k.startswith("src.")}
            try:
                snap = dcc.SnapshotCache(host="kraken-finland", start_bg=False, local_root=str(ws)).get(force=True)
            finally:
                for _k in [k for k in list(_sys.modules.keys()) if k == "src" or k.startswith("src.")]:
                    if _k not in _saved_src_mods:
                        _sys.modules.pop(_k, None)
                _sys.modules.update(_saved_src_mods)
            nav_t = ((snap.get("polymarket_live") or {}).get("nav_triad") or {})
            self.assertAlmostEqual(float(nav_t.get("vm_monthly_cost_usd", 0.0)), 0.0, places=4)
            self.assertAlmostEqual(float(nav_t.get("vm_daily_cost_usd", 0.0)), 0.0, places=4)

    # ------------------------------------------------------------------
    # EA7: <1 MB / Byte-Size Limit Removal
    # ------------------------------------------------------------------

    def test_t1_ea7_01_bundle_all_in_one_exceeds_1mb_cleanly(self) -> None:
        baio = import_mod("scripts.bundle_polymarket_all_in_one")
        big_code = "BIG_DATA = " + repr("x" * 1_250_000) + "\n"
        mods = [("src/big_mod.py", "Synthetic >1.2MB module", big_code)]
        _, toc1 = baio._assemble(mods, ["  - [src/big_mod.py] :: Synthetic"])
        text, toc2 = baio._assemble(mods, toc1)
        self.assertEqual(toc1, toc2)
        self.assertGreater(len(text.encode("utf-8")), 1_200_000)
        self.assertNotIn("\r\n", text)
        compile(text, "synthetic_big_bundle.py", "exec")

    def test_t1_ea7_02_bundle_full_codebase_allows_a124_over_990kb(self) -> None:
        bfc = import_mod("scripts.bundle_polymarket_full_codebase")
        src_txt = (REPO_ROOT / "scripts" / "bundle_polymarket_full_codebase.py").read_text(encoding="utf-8")
        self.assertNotIn("exceeds 990 KB safety ceiling", src_txt)
        self.assertNotIn("assert a124_bytes < 990_000", src_txt)
        with isolated_dominus_workspace() as ws:
            pad_mod = ws / "src" / "pad_big_a124.py"
            pad_mod.parent.mkdir(parents=True, exist_ok=True)
            pad_mod.write_text("PAD = " + repr("a" * 1_060_000) + "\n", encoding="utf-8", newline="\n")
            with patch.object(bfc, "PIPELINE_ROOT", ws):
                big_text, toc = bfc.assemble_bundle(
                    title="SYNTHETIC_BIG",
                    subtitle="No 990KB cap",
                    modules=[("src/pad_big_a124.py", "1.06MB module")],
                )
            self.assertGreater(len(big_text.encode("utf-8")), 1_050_000)

    def test_t1_ea7_03_build_dossier_no_1mb_warning_on_large_output(self) -> None:
        import contextlib
        import io
        bpd = import_mod("scripts.build_polymarket_dossier")
        src_txt = (REPO_ROOT / "scripts" / "build_polymarket_dossier.py").read_text(encoding="utf-8")
        self.assertNotIn("WARNING: File size exceeds 1 MB!", src_txt)
        self.assertNotIn("strictly under 1 MB", src_txt.lower())
        with isolated_dominus_workspace() as ws:
            big_mod = ws / "src" / "big_dossier_mod.py"
            big_mod.parent.mkdir(parents=True, exist_ok=True)
            big_mod.write_text("BIG = " + repr("d" * 1_100_000) + "\n", encoding="utf-8", newline="\n")
            fake_subsystems = [("1. Synthetic Large Subsystem", [("src/big_dossier_mod.py", "Synthetic >1.05MB module")])]
            buf = io.StringIO()
            with patch.object(bpd, "PIPELINE_ROOT", ws), patch.object(bpd, "SUBSYSTEMS", fake_subsystems), contextlib.redirect_stdout(buf):
                rc = bpd.generate_dossier()
            out_md = ws / "polymarket_complete_codebase_dossier.md"
            self.assertIsNone(rc)
            self.assertTrue(out_md.exists())
            self.assertGreater(out_md.stat().st_size, 1_050_000)
            out_txt = buf.getvalue()
            self.assertIn("Master Dossier successfully written:", out_txt)
            self.assertNotIn("WARNING: File size exceeds 1 MB!", out_txt)
            self.assertNotIn("exceeds 1 MB", out_txt)

    def test_t1_ea7_04_deployment_canary_probe_accepts_over_1mb_lf_bundle(self) -> None:
        db_mod = import_mod("src.paa_os.task_db")
        perm_mod = import_mod("src.paa_os.permissions")
        bd_mod = import_mod("src.paa_os.builder_and_deployer")
        with isolated_dominus_workspace() as ws:
            db = db_mod.PAATaskDB(ws / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            dc = bd_mod.DeploymentController(db, gate, repo_root=ws, staging_root=ws / "staging", data_dir=ws / "data" / "polymarket", autonomy_cfg=cfg)
            rel_dir = ws / "rel_big"
            rel_dir.mkdir(parents=True, exist_ok=True)
            big_py = rel_dir / "polymarket_all_in_one.py"
            big_py.write_bytes(("X = '" + ("z" * 1_250_000) + "'\n").encode("utf-8"))
            ok, msg, _ = dc._run_release_canary_probe(rel_dir, [])
            self.assertTrue(ok, f"Canary probe rejected >1MB LF bundle: {msg}")
            self.assertEqual(msg, "ALL_CANARY_CHECKS_PASSED")

    def test_t1_ea7_05_active_mandate_deployment_policy_controller_no_1mb_limit(self) -> None:
        mandate = (REPO_ROOT / "config" / "paa_master_mandate.md").read_text(encoding="utf-8")
        dep_pol = (REPO_ROOT / "config" / "policies" / "PAA_DEPLOYMENT_POLICY.md").read_text(encoding="utf-8")
        ctrl = (REPO_ROOT / "scripts" / "paa_autonomous_controller.py").read_text(encoding="utf-8")
        self.assertNotRegex(mandate, re.compile(r"rebuild\s*<1\s*m[ib]b", re.I))
        self.assertNotRegex(dep_pol, re.compile(r"<\s*1\s*m[ib]b\s+bundle\s+checks", re.I))
        self.assertNotIn("bundle < 1 MiB", ctrl)

    # ------------------------------------------------------------------
    # EA8: Policy, Config & Governance Consistency
    # ------------------------------------------------------------------

    def test_t1_ea8_01_d1_max_box_cost_net_unified_at_0985(self) -> None:
        a124 = import_mod("src.polymarket_research.alpha_124_shadow_daemon")
        strat = load_repo_json("config/polymarket_strategy_and_risk.json")
        risk = load_repo_json("config/polymarket_risk_config.json")
        auto = load_repo_json("config/paa_autonomy_config.json")
        pol = (REPO_ROOT / "config" / "policies" / "PAA_RISK_POLICY.md").read_text(encoding="utf-8")
        self.assertAlmostEqual(float(strat["riskless_boxes"]["d1_max_box_cost_net"]), 0.985, places=6)
        self.assertAlmostEqual(float(risk["d1_max_box_cost_net"]), 0.985, places=6)
        self.assertAlmostEqual(float(auto["permissions"]["immutable_risk_floors"]["max_d1_box_cost_net"]), 0.985, places=6)
        self.assertIn("max_d1_box_cost_net <= $0.985", pol)
        d = a124.Alpha124ShadowDaemon.__new__(a124.Alpha124ShadowDaemon)
        self.assertAlmostEqual(float(d._d1_live_max_box_cost(zero_fee=False)), 0.985, places=6)

    def test_t1_ea8_02_default_holistic_config_is_safe_pure_riskless(self) -> None:
        hsg = import_mod("src.polymarket_research.holistic_strategy_governance")
        merged = hsg._deep_merge_validated(hsg.DEFAULT_HOLISTIC_CONFIG, {})
        self.assertIs(merged["directional"]["riskless_only_mode"], True)
        self.assertIs(merged["riskless_boxes"]["enable_ungraduated_v3_math_live"], False)
        self.assertIs(merged["riskless_boxes"]["strict_pure_riskless_mode"], True)
        self.assertAlmostEqual(float(merged["riskless_boxes"]["d1_max_box_cost_net"]), 0.985, places=6)

    def test_t1_ea8_03_zero_trust_verification_controller_runs_unittest_not_pytest(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        perm_mod = import_mod("src.paa_os.permissions")
        zt_mod = import_mod("src.paa_os.zero_trust")
        with isolated_dominus_workspace() as ws:
            db = task_db_mod.PAATaskDB(ws / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            vc = zt_mod.DeterministicVerificationController(db, gate, repo_root=ws, autonomy_cfg=cfg)
            tfile = ws / "tests" / "test_mini_zt.py"
            tfile.parent.mkdir(parents=True, exist_ok=True)
            tfile.write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertEqual(1+1, 2)\n",
                encoding="utf-8",
                newline="\n",
            )
            res = vc._run_independent_tests(target_dir=ws, changed_py_files=[], pytest_targets=["tests/test_mini_zt.py"])
            self.assertTrue(res.get("passed"), f"DeterministicVerificationController failed without pytest: {res}")

    def test_t1_ea8_04_standing_r0_auto_deploy_unblocked_for_plumbing_fix(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        perm_mod = import_mod("src.paa_os.permissions")
        bd_mod = import_mod("src.paa_os.builder_and_deployer")
        with isolated_dominus_workspace() as ws:
            (ws / "data" / "polymarket" / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 205.53, "total_account_equity": 205.53}), encoding="utf-8"
            )
            db = task_db_mod.PAATaskDB(ws / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            dc = bd_mod.DeploymentController(db, gate, repo_root=ws, staging_root=ws / "staging", data_dir=ws / "data" / "polymarket", autonomy_cfg=cfg)

            blocked_untagged, reason_untagged = dc._is_live_promotion_blocked_by_proposal_only(
                release_id="REL_R0_UNTAGGED",
                task_id="T_R0_UNTAGGED",
                changed_files=["src/polymarket_research/sleeve_registry.py"],
                promotion_scope=None,
            )
            self.assertTrue(blocked_untagged)
            self.assertEqual(reason_untagged, "PROPOSAL_ONLY_AWAITING_OPERATOR_APPROVAL")

            for scope in ("PLUMBING_0_PARAM", "STANDING_R0_IMPROVEMENT"):
                blocked, reason = dc._is_live_promotion_blocked_by_proposal_only(
                    release_id="REL_R0_1",
                    task_id="T_R0_1",
                    changed_files=["src/polymarket_research/sleeve_registry.py"],
                    promotion_scope=scope,
                )
                self.assertFalse(blocked, f"Scope {scope} should auto-promote cleanly, got blocked={blocked} ({reason})")
                self.assertEqual(reason, "STANDING_R0_OR_PLUMBING_AUTO_PROMOTE_ALLOWED")

            db.enqueue_task(
                task_id="T_R0_DB",
                title="Auto plumbing repair",
                category="ENGINEERING_REPAIR",
                dedupe_key="AUTO_PLUMBING_REPAIR:lp2a_gap",
                priority_label="P0",
                required_permission_class="CONDITIONALLY_AUTOMATIC",
            )
            blocked_db, reason_db = dc._is_live_promotion_blocked_by_proposal_only(
                release_id="REL_R0_DB",
                task_id="T_R0_DB",
                changed_files=["src/polymarket_research/sleeve_registry.py"],
                promotion_scope=None,
            )
            self.assertFalse(blocked_db, f"ENGINEERING_REPAIR DB task should auto-promote cleanly, got {reason_db}")
            self.assertEqual(reason_db, "STANDING_R0_OR_PLUMBING_AUTO_PROMOTE_ALLOWED")

    def test_t1_ea8_05_ledger_parity_policy_consistency_and_v50_dry_run(self) -> None:
        v50 = import_mod("paa_staging.proposals.v50_owner_control_package.apply_or_rollback_owner_package")
        root_pcl = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_text(encoding="utf-8")
        ops_pcl = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_text(encoding="utf-8")
        self.assertEqual(root_pcl.strip(), ops_pcl.strip(), "Root POLICY_CHANGE_LEDGER.md and ops/autonomy/POLICY_CHANGE_LEDGER.md must match")
        res = v50.verify_package_in_memory()
        self.assertTrue(bool(res.get("verified")), f"v50_owner_control_package verification failed: {res}")
