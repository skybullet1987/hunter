"""
Tier 3 E2E Pairwise Cross-Feature Combination Tests (10 Tests: T3-01 .. T3-10).

Tests pairwise interactions across R1/R2/R3 requirements (EA1..EA8) in
isolated temporary workspaces with zero outbound network or live mutations.
"""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
import time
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
    make_mock_harvester,
    no_outbound_network,
    run_harvester_bounded,
)
from tests.e2e_dominus_suite.test_e2e_tier1_feature_coverage import _lp2a_gap_harvester


class Tier3CrossFeatureCombinationTests(E2ENetworkIsolatedTestCase):
    """Tier 3: 10 Pairwise Cross-Feature Combination Tests."""

    def test_t3_01_lp2a_pause_unlocks_collateral_for_c1_d1_and_cal1_84h(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_f = time.time()
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False)
            hv.executor.client._mock_children = None
            delattr(hv.executor.client, "_mock_children")
            hv._v8_lp_2a_candidates_path.write_text(
                json.dumps([
                    {
                        "market_id": "910099",
                        "condition_id": "0xca_910099",
                        "yes_token_id": "1" * 24,
                        "no_token_id": "2" * 24,
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "opportunity_class": "CLASS_A",
                        "daily_pool_usd": 100.0,
                        "rewards_min_size": 5.0,
                        "our_quote_shares": 10.0,
                        "end_ts": now_f + 72000.0,
                    }
                ]),
                encoding="utf-8",
            )
            res_lp = rp2.step_v8_lp_2a_cover_floor_orchestrator(hv, now_ts=now_f)
            self.assertIs(res_lp.get("enabled"), False, f"Expected LP_2A disabled, got {res_lp}")
            self.assertEqual(int((res_lp.get("entered") if isinstance(res_lp, dict) else 0) or 0), 0)
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            for sl, bt, cost, exp_h in (
                ("C1_BINARY_COMPLETE_SET", "COMPLETE_SET", 0.96, 12.0),
                ("D1_SAME_ORACLE_DOMINANCE_BOX", "DOMINANCE", 0.96, 0.5),
                ("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", "MACRO_DOMINANCE", 0.97, 84.66),
            ):
                cand = make_2leg_cand_dict(
                    sleeve_source=sl, box_type=bt, box_cost_net=cost,
                    expiry_ts=now_f + exp_h * 3600.0,
                    extra={"leg_a_condition_id": "0xsame", "leg_b_condition_id": "0xsame"} if bt == "COMPLETE_SET" else None,
                )
                ok, _, rsn = sc.evaluate_d1_and_r0_box_graduation_gate(
                    hv, cand, box_type=bt, sleeve_src=sl, cand_asset="BTC", zero_fee_box=True,
                    zf_c1_merge_ok=(bt == "COMPLETE_SET"), zf1_cap=0.995, ft_cert_2l=True,
                    by_sl_map={}, by_da_map={}, exp_d1={}, rb_gov_m=rb_cfg, rcfg_b1={},
                    enforce_paused_rb=True, riskless_only_mode=True, now_ts=now_f,
                )
                self.assertTrue(ok, f"{sl} failed gate with LP_2A paused: {rsn}")
            cal_s1 = hv._d1_step1_gate_and_preempt(
                make_2leg_cand_dict(
                    sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                    box_type="MACRO_DOMINANCE", box_cost_net=0.97,
                    expiry_ts=now_f + 84.66 * 3600.0,
                ),
                concurrent_ok=False,
            )
            self.assertTrue(bool(cal_s1.get("_s1_ok")), f"CAL1 84.66h blocked under HYPER_GROWTH: {cal_s1}")

    def test_t3_02_lp2a_hard_stop_triggers_early_and_forensics_flags_cap_breach(self) -> None:
        rp2 = import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        alt = import_mod("audit_losing_trades")
        with isolated_dominus_workspace() as ws:
            hv, now_f = _lp2a_gap_harvester(ws, rec_age_sec=12.0, best_bid=0.33, max_scratch_usd=1.00)
            rp2.step_v8_lp_2a_cover_floor_orchestrator(hv, now_ts=now_f)
            self.assertGreater(len(hv.executor.unwind_calls), 0, "Expected immediate <45s LP_2A unwind")
            cls_res = alt.classify_losing_trade_forensics({
                "trade_id": "lp2a_gap_slot_1",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "close_reason": "LP_2A_MANAGED_SCRATCH",
                "net_pnl_usd": -2.20,
                "fee_rate": 0.0,
                "exit_ts": now_f,
            })
            self.assertEqual(cls_res.get("suggested_classification"), "PLUMBING_0_PARAM")

    def test_t3_03_b2_resting_quotes_unblocked_and_heartbeat_survives_redemption_stall(self) -> None:
        sc = import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(
                ws,
                nav_usd=205.53,
                dry_run=False,
                active_positions={
                    "pos_hb_303": {
                        "trade_id": "pos_hb_303",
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
                    "b2_1": {
                        "sleeve": "B2_BARRIER_NO_LOCK",
                        "live_maker_anchor_inflight": True,
                        "posted_notional_usd": 11.73,
                        "matched_notional_usd": 0.0,
                        "reserved_usd": 11.73,
                        "notional_usd": 11.73,
                        "entry_order_id": "ord_b2",
                        "token_id": "1" * 24,
                        "heartbeat_ts": time.time(),
                    }
                },
            )
            rb_cfg = load_repo_json("config/polymarket_strategy_and_risk.json").get("riskless_boxes") or {}
            self.assertIsNone(sc.evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", candidate_notional_usd=5.0))
            hb_times: List[float] = []
            red_windows: List[Tuple[float, float]] = []

            def _hb(*a, **kw):
                hb_times.append(time.monotonic())
                return {"heartbeat_id": f"hb_{len(hb_times)}"}

            def _poll_red(*a, **kw):
                t0 = time.monotonic()
                time.sleep(0.75)
                t1 = time.monotonic()
                red_windows.append((t0, t1))
                return 0

            hv.executor.post_heartbeat = _hb
            hv.poll_onchain_redemptions = _poll_red
            asyncio.run(run_harvester_bounded(hv, duration_sec=0.90, hb_interval_sec=0.15))
            self.assertGreaterEqual(len(red_windows), 1, "Expected poll_onchain_redemptions to execute at least once")
            self.assertGreaterEqual(len(hb_times), 3, f"Expected >=3 CLOB heartbeats, got {hb_times}")
            hb_during_stall = sum(
                1 for ts in hb_times if any(t0 < ts < t1 for t0, t1 in red_windows)
            )
            max_hb_gap = max((b - a for a, b in zip(hb_times, hb_times[1:])), default=999.0)
            self.assertGreaterEqual(
                hb_during_stall,
                2,
                f"Expected >=2 async heartbeats during 0.75s redemption stall; hb_times={hb_times}, red_windows={red_windows}",
            )
            self.assertLessEqual(
                max_hb_gap,
                0.45,
                f"Heartbeat stalled ({max_hb_gap:.3f}s > 0.45s); hb_times={hb_times}, red_windows={red_windows}",
            )

    def test_t3_04_s2_pause_passes_both_permission_gate_and_manifest_verifier(self) -> None:
        perm_mod = import_mod("src.paa_os.permissions")
        dpl = import_mod("scripts.deploy_polymarket_live")
        with isolated_dominus_workspace() as ws:
            auto_cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(auto_cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            base_c = load_repo_json("config/polymarket_strategy_and_risk.json")
            base_s2_on = copy.deepcopy(base_c)
            base_s2_on["riskless_boxes"]["enable_s2_twap_lock_live"] = True
            cand_c = copy.deepcopy(base_c)
            cand_c["riskless_boxes"]["enable_s2_twap_lock_live"] = False
            paused = set(cand_c["riskless_boxes"].get("paused_riskless_sleeves") or [])
            paused.add("S2_EXACT_TWAP_LOCK")
            cand_c["riskless_boxes"]["paused_riskless_sleeves"] = sorted(paused)
            ok_pg, viols = gate.inspect_config_envelope(base_s2_on, cand_c)
            self.assertTrue(ok_pg, f"PermissionGate blocked S2 pause: {viols}")
            digests = dpl.verify_local_manifest(("config/polymarket_strategy_and_risk.json", "config/paa_autonomy_config.json"))
            self.assertEqual(len(digests), 2)

    def test_t3_05_d1_15m_fee_bearing_enforces_0985_cap_and_sequential_routing(self) -> None:
        a124 = import_mod("src.polymarket_research.alpha_124_shadow_daemon")
        d = a124.Alpha124ShadowDaemon.__new__(a124.Alpha124ShadowDaemon)
        self.assertAlmostEqual(float(d._d1_live_max_box_cost(zero_fee=False)), 0.985, places=6)
        with isolated_dominus_workspace() as ws:
            hv = make_mock_harvester(ws, nav_usd=205.53, dry_run=False)
            hv._wallet_token_balance = lambda tok: (0.0, 0.0)
            captured: List[Dict[str, Any]] = []
            hv._call_atomic_box_sync = lambda s3: (captured.append(dict(s3)) or {"executed": True})
            hv._d1_step4_commit_result = lambda s1, s3, res, defer_save=False: (res, {})
            # 0.98696 fee-adjusted net box cost (0.962 + 2 * 0.05 * 0.481 * 0.519) rejected at 0.985 cap
            hv.executor.get_market_books_batch = lambda toks: {
                t: (
                    {"asks": [{"price": 0.481, "size": 100.0}], "bids": [{"price": 0.47, "size": 100.0}], "tick_size": "0.01"}
                    if t in {"1" * 24, "2" * 24}
                    else {"asks": [{"price": 0.99, "size": 100.0}], "bids": [{"price": 0.01, "size": 100.0}], "tick_size": "0.01"}
                )
                for t in toks
            }
            c_hi = make_2leg_cand_dict(
                sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE", box_cost_net=0.987,
                fee_rate_a=0.05, fee_rate_b=0.05, expiry_ts=time.time() + 600.0,
                extra={"leg_a_side": "UP", "leg_b_side": "DOWN", "corridor_bps": 25.0, "leg_a_strike": 90000.0, "leg_b_strike": 90250.0,
                       "leg_a_opp_token_id": "3" * 24, "leg_b_opp_token_id": "4" * 24,
                       "leg_a_horizon": "15m", "leg_b_horizon": "15m", "leg_a_limit_price": 0.481, "leg_b_limit_price": 0.481,
                       "max_box_cost_net": 0.985, "net_paired_shares": 12.0, "shares": 12.0, "fee_rate_verified": True},
            )
            out_hi = hv.maybe_execute_graduated_d1_box(c_hi)
            self.assertFalse(bool(out_hi.get("executed")), f"Expected 0.98696 box rejected at 0.985 cap, got {out_hi}")
            self.assertIn("FRESH_BOOK_WALK_REJECT", str(out_hi.get("reason") or ""))
            self.assertEqual(len(captured), 0)
            # 0.94 accepted & sequential
            hv.executor.get_market_books_batch = lambda toks: {
                t: (
                    {"asks": [{"price": 0.47, "size": 100.0}], "bids": [{"price": 0.46, "size": 100.0}], "tick_size": "0.01"}
                    if t in {"1" * 24, "2" * 24}
                    else {"asks": [{"price": 0.99, "size": 100.0}], "bids": [{"price": 0.01, "size": 100.0}], "tick_size": "0.01"}
                )
                for t in toks
            }
            c_ok = make_2leg_cand_dict(
                sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE", box_cost_net=0.94,
                fee_rate_a=0.05, fee_rate_b=0.05, expiry_ts=time.time() + 600.0,
                extra={"leg_a_side": "UP", "leg_b_side": "DOWN", "corridor_bps": 25.0, "leg_a_strike": 90000.0, "leg_b_strike": 90250.0,
                       "leg_a_opp_token_id": "3" * 24, "leg_b_opp_token_id": "4" * 24,
                       "leg_a_horizon": "15m", "leg_b_horizon": "15m", "leg_a_limit_price": 0.47, "leg_b_limit_price": 0.47,
                       "max_box_cost_net": 0.985, "net_paired_shares": 12.0, "shares": 12.0, "fee_rate_verified": True},
            )
            hv.maybe_execute_graduated_d1_box(c_ok)
            self.assertTrue(captured)
            self.assertFalse(bool(captured[0].get("use_parallel_d1")))

    def test_t3_06_default_holistic_overlay_and_permission_gate_crypto_fees_block(self) -> None:
        hsg = import_mod("src.polymarket_research.holistic_strategy_governance")
        perm_mod = import_mod("src.paa_os.permissions")
        with isolated_dominus_workspace() as ws:
            cfg_p = ws / "config" / "polymarket_strategy_and_risk.json"
            ov_p = ws / "data" / "polymarket" / "auto_grad_config_overlay.json"
            cfg_p.write_text(json.dumps(hsg.DEFAULT_HOLISTIC_CONFIG), encoding="utf-8")
            ov_p.write_text(json.dumps({
                "riskless_boxes": {"domain_b_rebate_maker_allowed_fee_types": ["politics_elections_fees"]}
            }), encoding="utf-8")
            mgr = hsg.HotReloadConfigManager(config_path=cfg_p, overlay_path=ov_p, poll_interval_sec=0.0)
            snap = mgr.snapshot
            self.assertIs(snap["directional"]["riskless_only_mode"], True)
            self.assertIs(snap["riskless_boxes"]["enable_ungraduated_v3_math_live"], False)
            self.assertEqual(snap["riskless_boxes"]["domain_b_rebate_maker_allowed_fee_types"], ["politics_elections_fees"])

            auto_cfg = load_repo_json("config/paa_autonomy_config.json")
            gate = perm_mod.PermissionGate(auto_cfg, approvals_dir=ws / "data" / "polymarket" / "paa" / "approvals")
            bad_cand = copy.deepcopy(snap)
            bad_cand["riskless_boxes"]["enable_domain_b_rebate_maker_live"] = True
            bad_cand["riskless_boxes"]["domain_b_rebate_maker_allowed_fee_types"] = ["politics_elections_fees", "crypto_fees"]
            ok, viols = gate.inspect_config_envelope(snap, bad_cand)
            self.assertFalse(ok, f"Expected toxic crypto_fees blocked by PermissionGate, got {viols}")

    def test_t3_07_vm_cost_removed_across_graduation_and_projections(self) -> None:
        esrg = import_mod("scripts.evaluate_shadow_rewards_graduation")
        pdp = import_mod("scripts.polymarket_daily_projections")
        now_f = 1_795_000_000.0
        with isolated_dominus_workspace() as ws:
            rep = esrg.evaluate_graduation({
                "started_ts": now_f - 48 * 3600.0,
                "portfolios": {},
                "r0_live_book_shadow": {"started_ts": now_f - 24 * 3600.0, "elastic_c1_pnl_usd": 0.75, "bond3_pnl_usd": 0.0},
            }, now_ts=now_f)
            self.assertAlmostEqual(float(rep["full_3to5pct_mode_summary"]["combined_net_3pct_clip_usd_day"]), 0.75, places=3)
            live_st = {
                "live_bankroll": 205.53, "total_account_equity": 205.53, "reconciled_nav_usd": 205.53,
                "active_positions": {},
                "closed_positions": [
                    {"sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "net_pnl_usd": 0.75, "notional_usd": 15.0, "won": True, "exit_ts": time.time() - 86400 * i}
                    for i in range(1, 8)
                ],
            }
            with (
                patch.object(pdp, "LIVE_STATE_FILE", ws / "data" / "polymarket" / "live_harvester_state.json"),
                patch.object(pdp, "ALPHA124_STATE_FILE", ws / "data" / "polymarket" / "alpha124_shadow_state.json"),
                patch.object(pdp, "EXP316_STATE_FILE", ws / "data" / "polymarket" / "exp316_shadow.json"),
                patch.object(pdp, "SOL_SHADOW_FILE", ws / "data" / "polymarket" / "sol.json"),
                patch.object(pdp, "XRP_SHADOW_FILE", ws / "data" / "polymarket" / "xrp.json"),
                patch.object(pdp, "PHASE34_TRACKER_FILE", ws / "data" / "polymarket" / "p34.json"),
            ):
                proj = pdp.build_live_projections(
                    days=7, live_state_override=live_st,
                    strat_cfg_override=load_repo_json("config/polymarket_strategy_and_risk.json"),
                    lp_2a_candidates_override={"candidates": []}, lp_rewards_ledger_override={"daily_usd": {}},
                )
            self.assertAlmostEqual(float(proj.get("vm_infra_cost_usd_per_month", 0.0)), 0.0, places=4)
            self.assertAlmostEqual(float(proj["summary_horizons_usd"]["day_7"].get("vm_cost_cum_usd", 0.0)), 0.0, places=4)
            self.assertGreater(float(proj["summary_horizons_usd"]["day_7"]["p50_net_profit"]), 0.0)

    def test_t3_08_zero_vm_cost_across_budget_accountant_director_and_orchestrator(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        budget_mod = import_mod("src.paa_os.budget")
        acct_mod = import_mod("src.paa_os.accountant")
        dir_mod = import_mod("src.paa_os.director")
        with isolated_dominus_workspace() as ws:
            pm = ws / "data" / "polymarket"
            db = task_db_mod.PAATaskDB(pm / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            bm = budget_mod.BudgetManager(db, cfg)
            bm.record_ai_usage(model_name="flash", task_id="T_DIR_1", input_tokens=10000, output_tokens=2000, duration_sec=0.5)
            usage = bm.get_usage_summary()
            self.assertAlmostEqual(float(usage.get("daily_infra_vm_cost_usd", 0.0)), 0.0, places=6)
            self.assertAlmostEqual(
                float(usage.get("daily_total_ops_cost_usd", 0.0)),
                round(float(usage.get("daily_ai_cost_usd", 0.0)), 4),
                places=4,
            )
            acct = acct_mod.PAAAccountant(db, bm, data_dir=pm, autonomy_cfg=cfg)
            snap = acct.measure_and_record(
                live_rpc_check=False,
                ledger_override={
                    "verified_realized_net_profit_usd": 12.00, "free_cash_pusd": 205.53,
                    "open_cost_basis_usd": 0.0, "portfolio_nav_mark_to_bid_usd": 205.53,
                    "portfolio_nav_at_resting_maker_usd": 205.53, "watchdog_alerts": [],
                },
                state_override={"live_bankroll": 205.53, "reconciled_nav_usd": 205.53, "active_positions": {}, "closed_positions": []},
            )
            self.assertAlmostEqual(float(snap.get("daily_infra_vm_cost_usd", 0.0)), 0.0, places=6)
            self.assertAlmostEqual(float(snap.get("infra_cost_usd", 0.0)), 0.0, places=6)
            self.assertAlmostEqual(
                float(snap["net_economic_profit_usd"]),
                12.00 - float(snap.get("research_ai_cost_usd") or 0.0),
                places=4,
            )
            self.assertGreater(float(snap["net_economic_profit_usd"]), 11.90)
            director = dir_mod.PAADirector(repo_root=ws, data_dir=pm, db=db, autonomy_cfg=cfg, staging_root=ws / "staging", worktree_root=ws / "wt")
            dash = director.generate_dashboard_and_report()
            vf = dash["verified_financial_performance"]
            self.assertAlmostEqual(float(vf.get("daily_infra_vm_cost_usd", 0.0)), 0.0, places=6)
            self.assertAlmostEqual(float(vf["net_economic_profit_after_ops_usd"]), float(snap["net_economic_profit_usd"]), places=4)

    def test_t3_09_worktree_builder_unittest_and_deployer_13mb_standing_r0(self) -> None:
        task_db_mod = import_mod("src.paa_os.task_db")
        budget_mod = import_mod("src.paa_os.budget")
        perm_mod = import_mod("src.paa_os.permissions")
        bd_mod = import_mod("src.paa_os.builder_and_deployer")
        with isolated_dominus_workspace() as ws:
            repo_dir = init_temp_git_repo(
                ws / "repo",
                initial_files={
                    "polymarket_all_in_one.py": "VAL = 1\n",
                    "src/polymarket_research/sleeve_registry.py": "def ok(): return True\n",
                    "tests/test_r0_smoke.py": "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertTrue(True)\n",
                },
            )
            (repo_dir / "data" / "polymarket" / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 205.53, "total_account_equity": 205.53}), encoding="utf-8"
            )
            db = task_db_mod.PAATaskDB(repo_dir / "data" / "polymarket" / "paa" / "paa_tasks.db")
            cfg = load_repo_json("config/paa_autonomy_config.json")
            bm = budget_mod.BudgetManager(db, cfg)
            gate = perm_mod.PermissionGate(cfg, approvals_dir=repo_dir / "data" / "polymarket" / "paa" / "approvals")
            builder = bd_mod.GitWorktreeBuilder(db, bm, repo_root=repo_dir, worktree_root=ws / "wt", autonomy_cfg=cfg)
            dc = bd_mod.DeploymentController(db, gate, repo_root=repo_dir, staging_root=ws / "staging", data_dir=repo_dir / "data" / "polymarket", autonomy_cfg=cfg)

            def _apply(wt: Path) -> None:
                (wt / "polymarket_all_in_one.py").write_bytes(("BIG = '" + ("b" * 1_300_000) + "'\n").encode("utf-8"))
                (wt / "src/polymarket_research/sleeve_registry.py").write_text("def ok(): return True\n", encoding="utf-8", newline="\n")

            cand = builder.build_and_commit_candidate(
                task_id="T_E2E_309",
                commit_message="R0 plumbing + 1.3MB bundle",
                apply_fn=_apply,
                pytest_targets=["tests/test_r0_smoke.py"],
            )
            cand["promotion_scope"] = "STANDING_R0_IMPROVEMENT"
            self.assertTrue(cand["worktree_qa"]["passed"])
            rel = dc.release_candidate(candidate=cand, promote_to_live_files=True)
            self.assertTrue(rel.get("canary_passed"), f"Canary failed on 1.3MB bundle: {rel}")
            self.assertEqual(rel.get("state"), "DEPLOYED_VERIFIED", f"Standing R0 failed to deploy: {rel}")
            self.assertEqual(rel.get("target_env"), "live_promoted", f"Standing R0 failed to promote live: {rel}")
            self.assertEqual((rel.get("evidence") or {}).get("live_promotion_status"), "PROMOTED_AND_VERIFIED")

    def test_t3_10_network_guard_and_forensic_invariants_isolate_live_repo(self) -> None:
        alt = import_mod("audit_losing_trades")
        import urllib.request
        with self.assertRaises(RuntimeError) as ctx:
            urllib.request.urlopen("https://gamma-api.polymarket.com/markets", timeout=1)
        self.assertIn("E2E_NETWORK_BLOCKED", str(ctx.exception))
        anoms = alt.inspect_live_riskless_invariants({
            "live_bankroll": 205.53,
            "total_account_equity": 205.53,
            "reconciled_nav_usd": 205.53,
            "active_positions": {},
            "risk_halt": False,
        })
        self.assertEqual(anoms, [])
        halted_anoms = alt.inspect_live_riskless_invariants({
            "live_bankroll": 205.53,
            "active_positions": {},
            "risk_halt": True,
        })
        self.assertTrue(len(halted_anoms) > 0, "Expected anomaly when risk_halt=True")
        self.assertTrue(any(a.get("code") == "RISK_HALT_ACTIVE" for a in halted_anoms), halted_anoms)
        self.assertTrue(any(a.get("suggested_classification") == "PLUMBING_0_PARAM" for a in halted_anoms), halted_anoms)
