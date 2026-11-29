#!/usr/bin/env python3
"""M2 Regression Suite: Policy Alignment, VM Cost Removal (R3), <1 MB Cap Retirement (D-016) & Governance Fixes (F13-F16)."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.append(str(REPO_ROOT / "scripts"))


import tests  # noqa: F401

def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")


class TestM2PolicyVmCostAndSizeLimitRemoval(unittest.TestCase):
    """Comprehensive M2.1 + M2.2 + M2.3 regression suite (stdlib unittest, D-010 compliant)."""

    # ------------------------------------------------------------------
    # A. F13: d1_max_box_cost_net == 0.985 Policy & Mandate Alignment
    # ------------------------------------------------------------------

    def test_a_f13_d1_max_box_cost_net_0985_aligned_across_config_and_policies(self) -> None:
        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        floors = (cfg.get("permissions") or {}).get("immutable_risk_floors") or {}
        self.assertAlmostEqual(float(floors["max_d1_box_cost_net"]), 0.985, places=6)

        risk_policy = (REPO_ROOT / "config" / "policies" / "PAA_RISK_POLICY.md").read_text(encoding="utf-8")
        self.assertIn("max_d1_box_cost_net <= $0.985", risk_policy)

        mandate = (REPO_ROOT / "LIVE_TRADING_MANDATE.md").read_text(encoding="utf-8")
        self.assertIn("$0.985", mandate)
        self.assertIn("max_d1_box_cost_net = 0.985", mandate)
        self.assertIn("d1_max_box_cost_net = 0.985", mandate)
        self.assertNotIn("Pairs must satisfy `cost <= $0.990`", mandate)
        self.assertNotIn("Maximum pair cost `<= $0.990`", mandate)

    # ------------------------------------------------------------------
    # B1. F14: Zero VM Cost Deductions Across Config & src/paa_os/
    # ------------------------------------------------------------------

    def test_b1_paa_os_and_config_zero_vm_cost(self) -> None:
        from src.paa_os.accountant import PAAAccountant
        from src.paa_os.budget import BudgetManager, load_autonomy_config
        from src.paa_os.director import PAADirector
        from src.paa_os.profit_orchestrator import DominusOptimizationSupervisor, DominusProfitOrchestrator
        from src.paa_os.task_db import PAATaskDB

        real_cfg = load_autonomy_config(REPO_ROOT / "config" / "paa_autonomy_config.json")
        self.assertAlmostEqual(float((real_cfg.get("budget") or {}).get("prorated_vm_hourly_cost_usd", -1.0)), 0.0, places=6)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data" / "polymarket"
            paa_dir = data_dir / "paa"
            autonomy_dir = root / "ops" / "autonomy"
            (root / "config").mkdir(parents=True, exist_ok=True)
            (root / "config" / "paa_autonomy_config.json").write_text(
                (REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"),
                encoding="utf-8",
                newline="\n",
            )
            _write_json(
                root / "config" / "polymarket_strategy_and_risk.json",
                {
                    "directional": {"riskless_only_mode": True},
                    "riskless_boxes": {"strict_pure_riskless_mode": True, "paused_riskless_sleeves": []},
                },
            )
            _write_json(
                data_dir / "live_harvester_state.json",
                {
                    "live_bankroll": 263.94,
                    "total_account_equity": 263.94,
                    "active_positions": {},
                    "closed_positions": [],
                },
            )
            _write_json(paa_dir / "strategy_inventory_and_scorecard.json", {})

            db = PAATaskDB(paa_dir / "paa_tasks.db")
            # Pass legacy non-zero VM rate to confirm BudgetManager forces 0.0 VM cost
            legacy_cfg = dict(real_cfg)
            legacy_cfg["budget"] = dict(real_cfg.get("budget") or {})
            legacy_cfg["budget"]["prorated_vm_hourly_cost_usd"] = 0.034264
            bm = BudgetManager(db, autonomy_cfg=legacy_cfg)
            summary = bm.get_usage_summary()
            self.assertEqual(summary["daily_infra_vm_cost_usd"], 0.0)
            self.assertEqual(summary["daily_total_ops_cost_usd"], round(summary["daily_ai_cost_usd"], 4))

            # PAATaskDB ignores legacy non-zero infra_cost_usd
            db.record_financial_snapshot(
                {"free_cash_pusd": 263.94, "infra_cost_usd": 0.8223, "net_economic_profit_usd": 10.0}
            )
            latest = db.get_latest_financial_snapshot()
            self.assertIsNotNone(latest)
            self.assertEqual(float(latest["infra_cost_usd"]), 0.0)

            # PAAAccountant records 0.0 infra_cost_usd & excludes VM from net_economic_profit_usd
            acc = PAAAccountant(db, bm, data_dir=data_dir, autonomy_cfg=legacy_cfg)
            snap = acc.measure_and_record(
                live_rpc_check=False,
                ledger_override={
                    "free_cash_pusd": 263.94,
                    "portfolio_nav_book_usd": 263.94,
                    "portfolio_nav_mark_to_bid_usd": 263.94,
                    "portfolio_nav_at_resting_maker_usd": 263.94,
                    "verified_realized_net_profit_usd": 12.3456,
                    "live_by_sleeve": {},
                    "open_positions": [],
                },
                state_override={"live_bankroll": 263.94, "active_positions": {}, "closed_positions": []},
            )
            self.assertEqual(snap["infra_cost_usd"], 0.0)
            self.assertEqual(
                snap["net_economic_profit_usd"],
                round(12.3456 - float(snap["research_ai_cost_usd"]), 4),
            )

            # PAADirector dashboard & report omit VM deductions
            director = PAADirector(
                repo_root=root,
                data_dir=data_dir,
                db=db,
                autonomy_cfg=legacy_cfg,
                staging_root=root / "staging",
                worktree_root=root / "worktrees",
            )
            dash = director.generate_dashboard_and_report()
            self.assertEqual(dash["verified_financial_performance"]["daily_infra_vm_cost_usd"], 0.0)
            rep_txt = (paa_dir / "paa_status_report.md").read_text(encoding="utf-8")
            self.assertNotIn("Prorated VM Infra", rep_txt)
            self.assertNotIn("$24.67", rep_txt)

            # DominusOptimizationSupervisor & DominusProfitOrchestrator zero VM hurdle
            sup = DominusOptimizationSupervisor(
                repo_root=root,
                autonomy_dir=autonomy_dir,
                data_dir=data_dir,
                db=db,
                autonomy_cfg=legacy_cfg,
            )
            sup_rep = sup.run_supervision_pass(sync_remote=False)
            self.assertEqual(sup_rep["financial_metrics_live_only"]["vm_hurdle_bps_per_hr"], 0.0)

            orch = DominusProfitOrchestrator(
                repo_root=root,
                autonomy_dir=autonomy_dir,
                data_dir=data_dir,
                db=db,
                autonomy_cfg=legacy_cfg,
            )
            orch.run_cycle(sync_remote=False)
            pb_json = json.loads((autonomy_dir / "state" / "performance_baseline.json").read_text(encoding="utf-8"))
            self.assertEqual(pb_json["live_real_money_metrics"]["vm_breakeven_hurdle_bps_per_hr"], 0.0)
            pb_md = (autonomy_dir / "PERFORMANCE_BASELINE.md").read_text(encoding="utf-8")
            self.assertNotIn("Infrastructure Hurdle Rate", pb_md)
            self.assertNotIn("$24.67", pb_md)

    # ------------------------------------------------------------------
    # B2. F14: Zero VM Cost Deductions Across M2 src/polymarket_research/
    # ------------------------------------------------------------------

    def test_b2_research_modules_zero_vm_cost_and_backwards_compat(self) -> None:
        from src.polymarket_research import (
            cross_venue_riskless_shadow as xv_shadow,
            detectors_microstructure_and_portfolio as dmp,
            economic_attribution_ledger as eal,
            order_sizing_experiments as ose,
            v6_restriction_and_capital_allocator as v6,
            v7_models_backtest_harness as v7_bh,
            v7_ms_shedding_engine as v7_ms,
            v7_xv_cross_venue_strategy_engine as v7_xv,
            v8_profit_maximization_engines as v8,
        )

        # 1. economic_attribution_ledger
        self.assertEqual(eal.DEFAULT_VM_HOURLY_COST_USD, 0.0)
        res_eal = eal.compute_stage_b_attribution_report(
            grouped_closed=[],
            reconciled_equity_usd=263.94,
            starting_lock_equity_usd=60.92,
            net_deposits_post_lock_usd=180.0,
            all_time_ai_cost_usd=1.25,
            daily_ai_cost_usd=0.10,
            equity_24h_delta_usd=2.50,
            vm_hourly_cost_usd=0.0730,
            daily_infra_cost_usd=1.752,
        )
        self.assertEqual(res_eal["governing_identity"]["vm_hourly_cost_usd"], 0.0)
        self.assertEqual(res_eal["governing_identity"]["prorated_vm_infra_cost_usd"], 0.0)
        self.assertEqual(res_eal["governing_identity"]["net_economic_pnl_usd"], round((263.94 - 60.92 - 180.0) - 1.25, 4))
        self.assertEqual(res_eal["north_star_kpis"]["kpi_1_net_economic_24h_usd"], round(2.50 - 0.10, 2))
        self.assertEqual(res_eal["north_star_kpis"]["kpi_8_daily_infra_burn_usd"], 0.10)
        self.assertEqual(res_eal["opportunity_funnel"]["decay_buckets"]["rung2_trigger_threshold_usd"], 60.0)

        # 2. v8_profit_maximization_engines
        self.assertEqual(v8.VM_MONTHLY_COST_USD, 0.0)
        self.assertEqual(v8.VM_DAILY_COST_USD, 0.0)
        self.assertEqual(v8.VM_HOURLY_COST_USD, 0.0)
        self.assertEqual(v8.compute_vm_hurdle_bps_per_hr(0.0), 0.0)
        self.assertEqual(v8.compute_vm_hurdle_bps_per_hr(263.94), 0.0)
        now_ts = time.time()
        fee_spec = v8.FeeScheduleSpec(fee_type="zero_fees", fees_enabled=False, rate=0.0, exponent=1.0)
        ok_book = v8.V8NormalizedBook(
            token_id="tok_win",
            bids=((0.97, 50.0),),
            asks=((0.985, 50.0),),
            tick_size=0.001,
        )
        ok_plan = v8.optimize_post_clinch_queue_jump_and_recycle(
            market_id="mkt_win",
            winner_side="YES",
            winner_book=ok_book,
            fee_spec=fee_spec,
            now_ts=now_ts,
            event_end_ts=now_ts - 60.0,
            uma_status="proposed",
            uma_remaining_hours=2.0,
            deterministic_clinch_verified=True,
        )
        self.assertTrue(ok_plan.eligible)
        self.assertTrue(ok_plan.clears_vm_hurdle)
        veto_plan = v8.optimize_post_clinch_queue_jump_and_recycle(
            market_id="mkt_disputed",
            winner_side="YES",
            winner_book=ok_book,
            fee_spec=fee_spec,
            now_ts=now_ts,
            event_end_ts=now_ts - 60.0,
            uma_status="disputed",
            uma_remaining_hours=2.0,
            deterministic_clinch_verified=True,
        )
        self.assertFalse(veto_plan.eligible)
        self.assertFalse(veto_plan.clears_vm_hurdle)

        # 3. detectors_microstructure_and_portfolio
        self.assertEqual(dmp.MONTHLY_INFRA_COST_USD, 0.0)
        self.assertEqual(dmp.DAILY_INFRA_COST_USD, 0.0)
        self.assertEqual(dmp.HOURLY_INFRA_COST_USD, 0.0)
        self.assertEqual(dmp.LIVE_INFRA_HURDLE_BPS_PER_HR, 0.0)
        self.assertEqual(dmp.compute_infra_hurdle_bps_per_hr(0.0), 0.0)
        self.assertEqual(dmp.compute_infra_hurdle_bps_per_hr(263.94), 0.0)
        self.assertEqual(dmp.NearResolutionSettlementCarryDetector(infra_hurdle_bps_per_hr=7.04).infra_hurdle_bps_per_hr, 0.0)

        opt = dmp.PortfolioArbitrageOptimizer(
            available_liquid_pusd=263.94,
            reconciled_nav_usd=263.94,
            existing_positions=(),
        )
        empty_opt = opt.optimize_portfolio([])
        self.assertEqual(empty_opt.infra_hurdle_usd_per_hr, 0.0)
        self.assertEqual(empty_opt.infra_hurdle_bps_per_hr, 0.0)
        self.assertTrue(empty_opt.clears_infra_hurdle)
        self.assertEqual(empty_opt.infra_coverage_ratio, 0.0)

        cand = dmp.MicroPortfolioCandidate(
            candidate_id="CAND_POS_1",
            family="A",
            sub_type="C1_COMPLETE_SET",
            opportunity_class=dmp.OpportunityClass.CLASS_A.value,
            execution_mode_gate="MODE_3_LIVE",
            event_id="EVT_TEST_1",
            canonical_event_keys=("EVT:EVT_TEST_1",),
            market_ids=("mkt_test_1",),
            token_ids=("tok_y", "tok_n"),
            consumed_book_sides=(("tok_y", "ASK", 1.0), ("tok_n", "ASK", 1.0)),
            sequential_clob_legs=2,
            is_atomic_or_inventory_locked=True,
            d007_sub500_multileg_quarantine=False,
            d001_kmia_frozen_blocked=False,
            min_order_shares=5.0,
            optimal_shares=20.0,
            capital_required_usd=19.60,
            gross_edge_bps=200.0,
            net_executable_edge_bps=200.0,
            min_state_net_payoff_usd=0.40,
            expected_net_payoff_usd=0.40,
            expected_lockup_hours=1.0,
            worst_case_lockup_hours=1.0,
            net_bps_per_hour_expected=200.0,
            net_bps_per_hour_worst_case=200.0,
            dispute_probability=0.0,
            partial_fill_prob=0.0,
            adverse_selection_cost_usd=0.0,
            uncertain_rebate_or_reward_usd=0.0,
            dormant_near_miss=False,
            four_value_ledger=dmp.FourValueMetrics(0.40, 0.40, 0.40, 0.0),
            marginal_tranches=(
                dmp.MarginalDepthTranche(
                    tranche_index=0,
                    shares=20.0,
                    capital_usd=19.60,
                    guaranteed_min_profit_usd=0.40,
                    risk_adjusted_profit_usd=0.40,
                    marginal_bps_per_hour=200.0,
                ),
            ),
        )
        pos_opt = opt.optimize_portfolio([cand])
        self.assertTrue(pos_opt.clears_infra_hurdle)
        self.assertEqual(pos_opt.infra_coverage_ratio, 1.0)

        # 4. v6_restriction_and_capital_allocator
        self.assertEqual(v6.FIXED_MONTHLY_VM_COST_USD, 0.0)
        self.assertEqual(v6.FIXED_DAILY_VM_COST_USD, 0.0)
        self.assertEqual(v6.FIXED_HOURLY_VM_COST_USD, 0.0)
        rec_pos = v6.reconcile_infrastructure_expenses(
            window_hours=24.0,
            realized_trading_net_pnl_usd=10.0,
            liquid_nav_usd=0.0,
            hourly_vm_rate_usd=0.073,
            ai_billing_mode="subscription_flat",
            legacy_intraday_vm_hours_reported=24.0,
        )
        self.assertEqual(rec_pos.sunk_fixed_vm_cost_usd, 0.0)
        self.assertEqual(rec_pos.double_counted_error_eliminated_usd, 0.0)
        self.assertEqual(rec_pos.portfolio_breakeven_bps_per_hr_on_liquid_nav, 0.0)
        self.assertEqual(rec_pos.full_cost_net_economic_profit_usd, 10.0)
        self.assertEqual(rec_pos.true_marginal_trading_profit_usd, 10.0)
        rec_neg = v6.reconcile_infrastructure_expenses(
            window_hours=24.0,
            realized_trading_net_pnl_usd=-2.5,
            liquid_nav_usd=263.94,
            hourly_vm_rate_usd=0.073,
        )
        self.assertEqual(rec_neg.full_cost_net_economic_profit_usd, -2.5)

        # 5. v7_models_backtest_harness
        self.assertEqual(v7_bh.DAILY_VM_HURDLE_USD, 0.0)
        res_bh = v7_bh.run_deterministic_scenario_suite(max_budget_usd=263.86)
        self.assertEqual(res_bh["daily_vm_hurdle_usd"], 0.0)
        for row in v7_bh.project_multi_tier_7d_compounding():
            self.assertEqual(row["vm_hurdle_bps_hr"], 0.0)
            self.assertEqual(row["vm_7d_coverage_pct_v7"], 0.0)

        # 6. v7_ms_shedding_engine
        res_ms = v7_ms.run_ms_shedding_counterfactual_replay(events_per_track=40, tier_capitals_usd=(49.07, 263.94))
        for tier_v in res_ms["capital_tier_profit_impact"].values():
            self.assertEqual(tier_v["host_cost_per_day_usd"], 0.0)
            self.assertEqual(tier_v["baseline_net_after_host_day_usd"], tier_v["baseline_gross_day_usd"])
            self.assertEqual(tier_v["v7_net_after_host_day_usd"], tier_v["v7_gross_day_usd"])

        # 7. v7_xv_cross_venue_strategy_engine
        self.assertEqual(v7_xv.KRAKEN_FINLAND_HOURLY_INFRA_USD, 0.0)
        res_xv = v7_xv.run_v7_cross_venue_benchmark(capital_tiers_usd=(0.0, 263.86))
        self.assertEqual(res_xv["infra_hourly_usd"], 0.0)
        self.assertGreaterEqual(len(res_xv["tiers"]), 2)
        for tier_v in res_xv["tiers"]:
            self.assertEqual(tier_v["infra_hurdle_bps_per_hr"], 0.0)
            for mech in tier_v["mechanisms"]:
                self.assertEqual(mech["hurdle_multiple"], 0.0)

        # 8. order_sizing_experiments
        res_ose = ose.evaluate_scale_machine_gun_utilization(263.94, infra_daily_cost_usd=0.8223)
        self.assertEqual(res_ose["infra_daily_cost_usd"], 0.0)
        for row in res_ose["scenarios"]:
            self.assertEqual(row["net_over_infra_daily_usd"], row["total_daily_gross_usd"])
            self.assertEqual(row["clears_infra_hurdle"], row["total_daily_gross_usd"] >= 0.0)

        # 9. cross_venue_riskless_shadow
        eng = xv_shadow.HonestCrossVenueShadowEngine(incremental_daily_vm_cost_usd=0.8223, enable_durable_store=False)
        self.assertEqual(eng.incremental_daily_vm_cost_usd, 0.0)

    # ------------------------------------------------------------------
    # B3. F14: Zero VM Cost Deductions Across src/directional_alpha/
    # ------------------------------------------------------------------

    def test_b3_directional_alpha_zero_vm_cost(self) -> None:
        from src.directional_alpha import (
            execution_microstructure as em,
            portfolio_allocation as pa,
            statistical_validation as sv,
        )

        # 1. execution_microstructure
        self.assertEqual(em.DOMINUS_DAILY_VM_BURN_USD, 0.0)
        c_ok = em.evaluate_account_scale_constraints(263.94, 0.05, 0.60, daily_infra_burn_usd=0.8223)
        self.assertEqual(c_ok["daily_vm_hurdle_usd"], 0.0)
        self.assertEqual(c_ok["daily_vm_hurdle_bps_on_equity"], 0.0)
        c_tiny = em.evaluate_account_scale_constraints(10.0, 0.05, 0.60, daily_infra_burn_usd=0.8223)
        self.assertEqual(c_tiny["daily_vm_hurdle_bps_on_equity"], 0.0)

        # 2. portfolio_allocation
        self.assertEqual(pa.DOMINUS_VM_MONTHLY_USD, 0.0)
        self.assertEqual(pa.DOMINUS_VM_DAILY_USD, 0.0)
        ret_m = pa.compute_return_series_metrics([0.01, -0.005, 0.02], bankroll_usd=263.94, daily_vm_usd=0.8223)
        self.assertEqual(ret_m["net_pnl_usd_post_vm"], ret_m["net_pnl_usd_pre_vm"])
        self.assertEqual(ret_m["net_usd_per_day_post_vm"], ret_m["net_usd_per_day_pre_vm"])

        spec = pa.StrategyArchetypeSpec(
            strategy_id="S_TEST",
            category="crypto",
            mechanism="PROBABILITY_EDGE",
            true_win_prob=0.90,
            model_sigma_p=0.02,
            entry_ask_price=0.80,
            win_net_payoff_per_share=1.0,
            loss_net_payoff_per_share=0.0,
            fee_rate=0.0,
            is_maker_entry=True,
            lockup_days=0.5,
            opportunities_per_day=2.0,
            l1_depth_usd=100.0,
            book_depth_scale_usd=500.0,
        )
        sim = pa.simulate_account_tier_monte_carlo(
            263.94,
            [spec],
            horizon_days=5,
            n_paths=5,
            daily_vm_infra_usd=0.8223,
        )
        self.assertEqual(sim["vm_hurdle_daily_usd"], 0.0)
        self.assertEqual(sim["vm_hurdle_bps_per_day"], 0.0)
        self.assertEqual(sim["expected_net_pnl_post_vm_usd"], sim["expected_net_pnl_pre_vm_usd"])

        # 3. statistical_validation
        self.assertEqual(sv.DOMINUS_VM_DAILY_HURDLE_USD, 0.0)
        empty_s5 = sv.compute_section5_metrics([])
        self.assertFalse(empty_s5["account_tier_viability"]["beats_0_822_vm_hurdle_standalone"])
        obs = [
            sv.TradeObservation(
                trade_id=f"T{i}",
                strategy_id="S_TEST",
                market_id=f"M{i}",
                event_id=f"E{i}",
                category="crypto",
                side="YES",
                exit_type="SETTLEMENT",
                entry_ts=1700000000.0 + i * 3600.0,
                exit_ts=1700001800.0 + i * 3600.0,
                entry_price=0.80,
                exit_price=1.00,
                market_mid_entry=0.80,
                model_prob_entry=0.90,
                outcome_binary=1.0,
                notional_usd=16.0,
                shares=20.0,
                gross_pnl_usd=4.0,
                fees_usd=0.0,
                spread_slippage_cost_usd=0.0,
                net_pnl_usd=4.0,
            )
            for i in range(2)
        ]
        pos_s5 = sv.compute_section5_metrics(obs)
        viab = pos_s5["account_tier_viability"]
        self.assertEqual(
            viab["beats_0_822_vm_hurdle_standalone"],
            bool(viab["dominus_48_81_daily_net_est_usd"] > 0.0),
        )

    # ------------------------------------------------------------------
    # B4. F14: Zero VM Cost Deductions Across scripts/*.py
    # ------------------------------------------------------------------

    def test_b4_scripts_zero_vm_cost(self) -> None:
        import scripts.dominus_command_center as dcc
        import scripts.generate_full_throttle_dashboard as gftd
        import scripts.polymarket_daily_projections as pdp
        import scripts.run_dominus_full_throttle as rdft
        from tests.test_dominus_command_center import _seed_local_fixture

        # 1. dominus_command_center
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _seed_local_fixture(root)
            saved_src = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
            try:
                snap = dcc.SnapshotCache(host="kraken-finland", start_bg=False, local_root=str(root)).get(force=True)
            finally:
                for mk in [k for k in list(sys.modules.keys()) if k == "src" or k.startswith("src.")]:
                    if mk not in saved_src:
                        sys.modules.pop(mk, None)
                sys.modules.update(saved_src)
            triad = (snap.get("polymarket_live") or {}).get("nav_triad") or snap.get("nav_triad") or {}
            self.assertEqual(triad["vm_monthly_cost_usd"], 0.0)
            self.assertEqual(triad["vm_daily_cost_usd"], 0.0)
            self.assertEqual(triad["vm_breakeven_bps_per_hr"], 0.0)
            self.assertEqual(triad["vm_breakeven_bps_per_day"], 0.0)
            gov_id = snap["stage_b_attribution"]["governing_identity"]
            self.assertEqual(gov_id["vm_hourly_cost_usd"], 0.0)
            self.assertEqual(gov_id["prorated_vm_infra_cost_usd"], 0.0)
            cli_txt = dcc.format_cli_summary(snap)
            self.assertNotIn("$24.67/mo", cli_txt)
            self.assertNotIn("VM Breakeven", cli_txt)

        # 2. polymarket_daily_projections
        self.assertEqual(pdp.FINLAND_VM_COST_USD_PER_MONTH, 0.0)
        self.assertEqual(pdp.FINLAND_VM_COST_USD_PER_DAY, 0.0)
        hor = pdp._simulate_cash_horizon(263.94, 7, 100.0)
        for day_k in ("day_1", "day_7"):
            self.assertEqual(hor[day_k]["vm_cost_cum_usd"], 0.0)
            self.assertEqual(hor[day_k]["p50_net_after_vm_usd"], hor[day_k]["p50_net_profit"])
            self.assertAlmostEqual(
                float(hor[day_k]["p50_net_after_vm_usd"]),
                round(float(hor[day_k]["p50_equity"]) - 263.94, 2),
                places=2,
            )

        # 3. generate_full_throttle_dashboard (empty vm_infrastructure_hurdle_comparison tests removal of `or 24.67` fallback)
        md = gftd.render_full_throttle_dashboard_markdown(
            {
                "generated_at_utc": "2026-11-29T00:00:00Z",
                "section_3_segregated_economics": {
                    "column_2_realistic_forward_shadow": {"estimated_daily_yield_on_live_cash_usd_non_guaranteed": 1.25},
                    "column_3_verified_live_wallet_cash": {"liquid_pusd_cash_usd": 263.94},
                    "vm_infrastructure_hurdle_comparison": {},
                },
            }
        )
        self.assertNotIn("$24.67", md)
        self.assertNotIn("### Infrastructure Breakeven Hurdle", md)

        # 4. run_dominus_full_throttle
        with tempfile.TemporaryDirectory() as td:
            dash_p = Path(td) / "dashboard_latest.json"
            _write_json(
                dash_p,
                {
                    "section_3_segregated_economics": {
                        "column_2_realistic_forward_shadow": {
                            "estimated_daily_yield_on_live_cash_usd_non_guaranteed": 1.50,
                        }
                    }
                },
            )
            out = rdft._refresh_dashboard_wallet_telemetry(
                dash_p,
                {
                    "liquid_pusd_cash_usd": 263.94,
                    "worst_case_guaranteed_floor_nav_usd": 263.94,
                    "mark_to_bid_liquidation_nav_usd": 263.94,
                    "persisted_harvester_book_equity_usd": 263.94,
                },
                263.94,
            )
            self.assertIsNotNone(out)
            econ = out["section_3_segregated_economics"]
            vm_cmp = econ["vm_infrastructure_hurdle_comparison"]
            self.assertEqual(vm_cmp["vm_monthly_cost_usd"], 0.0)
            self.assertEqual(vm_cmp["vm_daily_hurdle_usd"], 0.0)
            self.assertEqual(vm_cmp["vm_hourly_hurdle_usd"], 0.0)
            self.assertEqual(vm_cmp["required_portfolio_bps_per_hr_at_live_cash"], 0.0)
            self.assertTrue(vm_cmp["covers_vm_hurdle_at_live_cash"])
            self.assertEqual(vm_cmp["daily_surplus_or_deficit_vs_vm_at_live_usd"], 1.50)
            self.assertEqual(econ["column_3_verified_live_wallet_cash"]["vm_hurdle_bps_per_day_on_live_cash"], 0.0)

    # ------------------------------------------------------------------
    # C. F15: Zero <1 MB / <990 KB / <980 KB Limits (D-016)
    # ------------------------------------------------------------------

    def test_c_f15_size_limits_removed_while_lf_and_compile_enforced(self) -> None:
        import scripts.bundle_polymarket_full_codebase as bpf
        from src.paa_os.builder_and_deployer import DeploymentController
        from src.paa_os.permissions import PermissionGate
        from src.paa_os.task_db import PAATaskDB

        mandate_txt = (REPO_ROOT / "config" / "paa_master_mandate.md").read_text(encoding="utf-8")
        deploy_pol = (REPO_ROOT / "config" / "policies" / "PAA_DEPLOYMENT_POLICY.md").read_text(encoding="utf-8")
        self.assertNotRegex(mandate_txt, re.compile(r"strictly\s*<\s*1\s*MB|must\s+remain\s+<\s*990", re.I))
        self.assertNotRegex(deploy_pol, re.compile(r"strictly\s*<\s*1\s*MB|size\s*<\s*1\s*MiB|under\s+1\s*MB", re.I))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
            db = PAATaskDB(root / "paa.db")
            pg = PermissionGate(autonomy_cfg=cfg, approvals_dir=root / "approvals")
            dc = DeploymentController(db, pg, repo_root=root, staging_root=root / "staging", data_dir=root / "data", autonomy_cfg=cfg)

            rel_dir = root / "rel_ok"
            rel_dir.mkdir(parents=True, exist_ok=True)
            big_payload = b"PAYLOAD = '" + (b"A" * 1_100_000) + b"'\n"
            (rel_dir / "polymarket_all_in_one.py").write_bytes(big_payload)
            ok, msg, _ = dc._run_release_canary_probe(rel_dir, ["polymarket_all_in_one.py"])
            self.assertTrue(ok, msg)
            self.assertEqual(msg, "ALL_CANARY_CHECKS_PASSED")

            rel_crlf = root / "rel_crlf"
            rel_crlf.mkdir(parents=True, exist_ok=True)
            (rel_crlf / "polymarket_all_in_one.py").write_bytes(b"PAYLOAD = 1\r\n")
            ok_bad, msg_bad, _ = dc._run_release_canary_probe(rel_crlf, ["polymarket_all_in_one.py"])
            self.assertFalse(ok_bad)
            self.assertIn("BUNDLE_CRLF_DETECTED", msg_bad)

            # bundle_polymarket_full_codebase assemble_bundle > 1 MB
            (root / "big_mod.py").write_bytes(b"DATA = '" + (b"B" * 1_100_000) + b"'\n")
            with mock.patch.object(bpf, "PIPELINE_ROOT", root):
                text, toc = bpf.assemble_bundle("T", "S", [("big_mod.py", "Large module")])
            self.assertGreater(len(text.encode("utf-8")), 1_048_576)
            self.assertEqual(len(toc), 1)
            compile(text, "test_big_bundle.py", "exec")

        dossier_src = (REPO_ROOT / "scripts" / "build_polymarket_dossier.py").read_text(encoding="utf-8")
        for forbidden in ("1_048_576", "1048576", "1_000_000", "1000000", "exceeds 1 MB"):
            self.assertNotIn(forbidden, dossier_src)

        ctrl_src = (REPO_ROOT / "scripts" / "paa_autonomous_controller.py").read_text(encoding="utf-8")
        self.assertNotIn("< 1 MiB", ctrl_src)
        self.assertNotIn("<1 MiB", ctrl_src)
        self.assertNotIn("-m pytest", ctrl_src)

    # ------------------------------------------------------------------
    # D. F16: Standing R0 Unblock, PermissionGate, D-010 unittest, Ledger & Policy Parity
    # ------------------------------------------------------------------

    def test_d1_standing_r0_auto_promotion_matrix_7_cases(self) -> None:
        from src.paa_os.builder_and_deployer import DeploymentController
        from src.paa_os.permissions import PermissionGate
        from src.paa_os.task_db import PAATaskDB

        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db = PAATaskDB(root / "paa.db")
            pg = PermissionGate(autonomy_cfg=cfg, approvals_dir=root / "approvals")
            dc = DeploymentController(db, pg, repo_root=root, staging_root=root / "staging", data_dir=root / "data", autonomy_cfg=cfg)

            # 1. Hot-reload strategy config only
            b1, r1 = dc._is_live_promotion_blocked_by_proposal_only(
                release_id="REL1", task_id=None, changed_files=["config/polymarket_strategy_and_risk.json"], promotion_scope=None
            )
            self.assertFalse(b1, r1)
            self.assertEqual(r1, "STANDING_R0_OR_PLUMBING_AUTO_PROMOTE_ALLOWED")

            # 2. PLUMBING_0_PARAM scope
            b2, r2 = dc._is_live_promotion_blocked_by_proposal_only(
                release_id="REL2", task_id=None, changed_files=["src/polymarket_research/polymarket_live_harvester.py"], promotion_scope="PLUMBING_0_PARAM"
            )
            self.assertFalse(b2, r2)
            self.assertEqual(r2, "STANDING_R0_OR_PLUMBING_AUTO_PROMOTE_ALLOWED")

            # 3. STANDING_R0_IMPROVEMENT with standing_r0_live_promotion_authorized=True
            b3, r3 = dc._is_live_promotion_blocked_by_proposal_only(
                release_id="REL3", task_id=None, changed_files=["src/polymarket_research/detectors_microstructure_and_portfolio.py"], promotion_scope="STANDING_R0_IMPROVEMENT"
            )
            self.assertFalse(b3, r3)
            self.assertEqual(r3, "STANDING_R0_OR_PLUMBING_AUTO_PROMOTE_ALLOWED")

            # 4. STANDING_R0_IMPROVEMENT with standing_r0_live_promotion_authorized=False -> blocked
            cfg_no_r0 = json.loads(json.dumps(cfg))
            cfg_no_r0["permissions"]["standing_r0_live_promotion_authorized"] = False
            dc_no_r0 = DeploymentController(db, pg, repo_root=root, staging_root=root / "staging", data_dir=root / "data", autonomy_cfg=cfg_no_r0)
            b4, r4 = dc_no_r0._is_live_promotion_blocked_by_proposal_only(
                release_id="REL4", task_id=None, changed_files=["src/polymarket_research/detectors_microstructure_and_portfolio.py"], promotion_scope="STANDING_R0_IMPROVEMENT"
            )
            self.assertTrue(b4)
            self.assertEqual(r4, "PROPOSAL_ONLY_AWAITING_OPERATOR_APPROVAL")

            # 5. Unscoped proposal task with .py edit -> blocked
            b5, r5 = dc._is_live_promotion_blocked_by_proposal_only(
                release_id="REL5", task_id="TASK_PROPOSAL_1", changed_files=["src/polymarket_research/detectors_microstructure_and_portfolio.py"], promotion_scope=None
            )
            self.assertTrue(b5)
            self.assertEqual(r5, "PROPOSAL_ONLY_AWAITING_OPERATOR_APPROVAL")

            # 6. .py edit tagged RISK_TIGHTENING_HOT_RELOAD -> blocked (hot reload is config-only)
            b6, r6 = dc._is_live_promotion_blocked_by_proposal_only(
                release_id="REL6", task_id=None, changed_files=["src/polymarket_research/detectors_microstructure_and_portfolio.py"], promotion_scope="RISK_TIGHTENING_HOT_RELOAD"
            )
            self.assertTrue(b6)
            self.assertEqual(r6, "PROPOSAL_ONLY_AWAITING_OPERATOR_APPROVAL")

            # 7. DB-enqueued ENGINEERING_REPAIR task with promotion_scope=None -> allowed
            t_rep, _ = db.enqueue_task(
                category="ENGINEERING_REPAIR",
                title="Fix plumbing bug",
                dedupe_key="REPAIR:TEST_1",
            )
            b7, r7 = dc._is_live_promotion_blocked_by_proposal_only(
                release_id="REL7", task_id=t_rep["task_id"], changed_files=["src/polymarket_research/polymarket_live_harvester.py"], promotion_scope=None
            )
            self.assertFalse(b7, r7)
            self.assertEqual(r7, "STANDING_R0_OR_PLUMBING_AUTO_PROMOTE_ALLOWED")

    def test_d2_permission_gate_locks_lp2a_and_s2_unattended_reactivation(self) -> None:
        from src.paa_os.permissions import PermissionGate

        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        strat_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            pg = PermissionGate(autonomy_cfg=cfg, approvals_dir=Path(td) / "approvals")
            for flag in (
                "enable_s2_twap_lock_live",
                "enable_v8_lp_2a_cover_floor_complete_set",
                "v8_lp_2a_allow_managed_loss_quoter",
            ):
                base_true = json.loads(json.dumps(strat_cfg))
                base_true["riskless_boxes"][flag] = True
                cand_false = json.loads(json.dumps(strat_cfg))
                cand_false["riskless_boxes"][flag] = False
                ok_pause, v_pause = pg.inspect_candidate_diff(
                    ["config/polymarket_strategy_and_risk.json"],
                    "",
                    baseline_cfg=base_true,
                    candidate_cfg=cand_false,
                )
                self.assertTrue(ok_pause, f"Pausing {flag} (True->False) must be allowed, got {v_pause}")
                self.assertEqual(v_pause, [])

                base_false = json.loads(json.dumps(strat_cfg))
                base_false["riskless_boxes"][flag] = False
                cand_true = json.loads(json.dumps(strat_cfg))
                cand_true["riskless_boxes"][flag] = True
                ok_re, v_re = pg.inspect_candidate_diff(
                    ["config/polymarket_strategy_and_risk.json"],
                    "",
                    baseline_cfg=base_false,
                    candidate_cfg=cand_true,
                )
                self.assertFalse(ok_re, f"Unattended reactivation of {flag} (False->True) must be blocked")
                self.assertIn(f"UNGRADUATED_LIVE_ACTIVATION: {flag} is forbidden unattended", v_re)

    def test_d3_d010_unittest_compliance_static_and_runtime(self) -> None:
        from src.paa_os.builder_and_deployer import DeploymentController
        from src.paa_os.permissions import PermissionGate
        from src.paa_os.task_db import PAATaskDB
        from src.paa_os.zero_trust import DeterministicVerificationController

        for rel in (
            "src/paa_os/zero_trust.py",
            "src/paa_os/builder_and_deployer.py",
            "config/paa_master_mandate.md",
            "config/policies/PAA_AUTONOMY_POLICY.md",
            "config/policies/PAA_DEPLOYMENT_POLICY.md",
            "config/policies/PAA_MISSION.md",
            "config/policies/PAA_RISK_POLICY.md",
            "config/policies/PAA_VERIFICATION_POLICY.md",
        ):
            txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("-m pytest", txt, f"Found stale -m pytest in {rel}")

        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tests").mkdir(parents=True, exist_ok=True)
            tfile = root / "tests" / "test_synthetic_d010.py"
            tfile.write_text(
                "import unittest\n\nclass TestSynthetic(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(1 + 1, 2)\n",
                encoding="utf-8",
                newline="\n",
            )
            db = PAATaskDB(root / "paa.db")
            pg = PermissionGate(autonomy_cfg=cfg, approvals_dir=root / "approvals")
            dc = DeploymentController(db, pg, repo_root=root, staging_root=root / "staging", data_dir=root / "data", autonomy_cfg=cfg)
            ctrl = DeterministicVerificationController(db, pg, deployer=dc, repo_root=root, autonomy_cfg=cfg)
            res = ctrl._run_independent_tests(
                target_dir=root,
                changed_py_files=["tests/test_synthetic_d010.py"],
                pytest_targets=["tests/test_synthetic_d010.py"],
            )
            self.assertTrue(res["passed"], res)

    def test_d4_ledger_parity_staging_and_active_policy_doc_consistency(self) -> None:
        from src.paa_os.permissions import PermissionGate
        import paa_staging.proposals.v50_owner_control_package.apply_or_rollback_owner_package as v50

        root_pcl_bytes = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ops_pcl_bytes = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_pcl_bytes, ops_pcl_bytes)
        self.assertIn(b"PCL-039", root_pcl_bytes)
        self.assertNotIn(b"\r\n", root_pcl_bytes)

        v50_res = v50.verify_package_in_memory()
        self.assertTrue(bool(v50_res.get("verified")), v50_res)

        vm_pat = re.compile(
            r"(?:\$24\.67|\$0\.822\d*|Infrastructure\s+(?:Breakeven\s+)?Hurdle|Fixed\s+VM\s+cost|Prorated\s+Infrastructure\s+Cost)",
            re.I,
        )
        policy_docs = [
            "LIVE_TRADING_MANDATE.md",
            "AGENTS.md",
            "config/paa_master_mandate.md",
            "config/policies/PAA_MISSION.md",
            "config/policies/PAA_RISK_POLICY.md",
            "config/policies/PAA_AUTONOMY_POLICY.md",
            "config/policies/PAA_DEPLOYMENT_POLICY.md",
            "config/policies/PAA_VERIFICATION_POLICY.md",
            "ops/autonomy/PERFORMANCE_BASELINE.md",
        ]
        for rel in policy_docs:
            txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotRegex(txt, vm_pat, f"VM cost/hurdle clause found in {rel}")

        mandate_txt = (REPO_ROOT / "LIVE_TRADING_MANDATE.md").read_text(encoding="utf-8")
        self.assertIn("PAUSED", mandate_txt)
        self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", mandate_txt)
        self.assertIn("S2_EXACT_TWAP_LOCK", mandate_txt)
        self.assertIn("RETIRED", mandate_txt)
        self.assertIn("SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", mandate_txt)
        self.assertIn("SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE", mandate_txt)

        # LF-only and PermissionGate diff cleanliness across M2.3 modified docs
        pg = PermissionGate()
        m23_docs = [
            "LIVE_TRADING_MANDATE.md",
            "AGENTS.md",
            "DECISIONS.md",
            "PROJECT_STATE.md",
            "POLICY_AND_PERFORMANCE_AUDIT.md",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/PERFORMANCE_BASELINE.md",
            "ops/autonomy/IMPROVEMENT_BACKLOG.md",
            "MODEL_AND_STRATEGY_REGISTRY.md",
            "CANONICAL_FILE_REGISTRY.md",
            "PRODUCTION_READINESS_REPORT.md",
            "ORDER_SIZING_AND_CAPITAL_AUDIT.md",
            "PROFITABILITY_AND_OPPORTUNITY_REPORT.md",
            "MASTER_PROFIT_MAXIMIZATION_PROMPT.md",
            "QA_AND_ADVERSARIAL_TEST_REPORT.md",
            "SYSTEM_ARCHITECTURE_MAP.md",
            "DAILY_COMMAND_CENTER_REPORT.md",
            "FULL_THROTTLE_DASHBOARD.md",
            "FULL_THROTTLE_STRATEGY_AND_PROJECTIONS_REPORT.md",
        ]
        diff_chunks = []
        for rel in m23_docs:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF in {rel}")
            self.assertNotIn(b"\x00", raw, f"NUL byte in {rel}")
            lines = raw.decode("utf-8").splitlines()
            diff_chunks.append(f"--- a/{rel}\n+++ b/{rel}\n@@ -0,0 +1,{len(lines)} @@\n")
            for ln in lines:
                diff_chunks.append(f"+{ln}\n")
        ok_pg, viol_pg = pg.inspect_candidate_diff(m23_docs, "".join(diff_chunks))
        self.assertTrue(ok_pg, viol_pg)
        self.assertEqual(viol_pg, [])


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
