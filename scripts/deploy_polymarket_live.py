#!/usr/bin/env python3
"""
deploy_polymarket_live.py
=========================
Safe, atomic, flat-inventory-aware production deployment CLI for Dominus Polymarket
(`kraken-finland:/home/skybullet1987/quant_pipeline`).

Modes:
  1. `--check` (default, 100% read-only):
     - Compiles all local production & test Python modules and validates JSON configs.
     - Computes SHA-256 digests of the deployment manifest and compares against
       `kraken-finland:/home/skybullet1987/quant_pipeline` (read-only SSH inspection).
     - Reports live service status, open position count, pending Maker intents, and
       exactly which files differ.
  2. `--apply` (explicit operator opt-in):
     - Uploads the deployment manifest to an isolated staging directory on `kraken-finland`
       and runs the remote `pytest` gate BEFORE touching `/home/skybullet1987/quant_pipeline`.
     - Creates a timestamped backup tarball of all target files on `kraken-finland`.
     - Atomically installs updated `config/`, `src/polymarket_research/`, `tests/`, and `scripts/`
       files (`config/polymarket_strategy_and_risk.json` hot-reloads immediately in <2s).
     - Restarts `polymarket-alpha124-shadow.service` (`systemctl --user`) immediately, and
       restarts `polymarket-live-harvester.service` immediately if inventory is flat (`0` open
       positions and `0` non-maker inflight orders) — or arms `paa_flat_harvester_redeploy_once.py`
       automatically if a live box/carry position is currently open (unless `--force-restart` is set).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import py_compile
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REMOTE_HOST = "kraken-finland"
DEFAULT_REMOTE_ROOT = "/home/skybullet1987/quant_pipeline"

DEPLOY_MANIFEST: Tuple[str, ...] = (
    "audit_losing_trades.py",
    "polymarket_live_executor.py",
    "polymarket_all_in_one.py",
    "polymarket_all_in_one.txt",
    "docs/DOMINUS_MASTER_ROADMAP.md",
    ".agents/skills/trade-forensics/SKILL.md",
    ".agents/skills/dominus-profit-orchestrator/SKILL.md",
    "pytest.ini",
    "AGENTS.md",
    "LIVE_TRADING_MANDATE.md",
    "POLICY_AND_PERFORMANCE_AUDIT.md",
    "POLICY_CHANGE_LEDGER.md",
    "DAILY_COMMAND_CENTER_REPORT.md",
    "DECISIONS.md",
    "DEPLOYMENT_STATUS.md",
    "EXPERIMENT_REGISTRY.md",
    # "FULL_THROTTLE_DASHBOARD.md" is regenerated every 15m on kraken-finland by
    # polymarket-full-throttle-sweep.timer; excluded to preserve live telemetry and prevent false drift.
    "FULL_THROTTLE_STRATEGY_AND_PROJECTIONS_REPORT.md",
    "LATENCY_BASELINE.md",
    "OWNER_CONTROL_MATRIX.md",
    "POLICY_AUDIT.md",
    "POLICY_PROFIT_IMPACT.md",
    "POLICY_REMEDIATION_PLAN.md",
    "POLYMARKET_ONCHAIN_MOF_AUDIT.md",
    "PROFIT_IDEAS_V8_REPORT.md",
    "PROFIT_SCORECARD.md",
    "PROJECT_STATE.md",
    "QA_AND_RELEASE_READINESS_V8.md",
    "QA_EVIDENCE.md",
    "RESTRICTION_REGISTER.md",
    "SYSTEM_AUDIT_BASELINE.md",
    "TASK_LEDGER.md",
    "UNIVERSE_COVERAGE_AUDIT.md",
    "VENUE_CAPABILITY_MATRIX.md",
    "paa_staging/proposals/v50_owner_control_package/01_permissions_pol05_scope_ttl_and_binary_guard.patch",
    "paa_staging/proposals/v50_owner_control_package/02_builder_and_deployer_pol07_uma_restart.patch",
    "paa_staging/proposals/v50_owner_control_package/03_autonomy_config_and_budget_pol10_vm_cost.patch",
    "paa_staging/proposals/v50_owner_control_package/APPLY_AND_ROLLBACK.md",
    "paa_staging/proposals/v50_owner_control_package/apply_or_rollback_owner_package.py",
    "paa_staging/proposals/v50_owner_control_package/proposal_manifest.json",
    "paa_staging/proposals/v50_governance_permissions_hardening/APPLY_AND_ROLLBACK.md",
    "paa_staging/proposals/v50_governance_permissions_hardening/apply_or_rollback_governance_package.py",
    "paa_staging/proposals/v50_governance_permissions_hardening/patches/01_permissions_wire_immutable_floors_v50.patch.json",
    "paa_staging/proposals/v50_governance_permissions_hardening/patches/02_autonomy_config_align_box_floors_v50.patch.json",
    "paa_staging/proposals/v60_restriction_remediation_package/APPLY_AND_ROLLBACK.md",
    "paa_staging/proposals/v7_riskless_maximization/APPLY_AND_ROLLBACK.md",
    "paa_staging/proposals/v7_riskless_maximization/CROSS_VENUE_V7_ROI_AND_CAPABILITY_REPORT.md",
    "paa_staging/proposals/v7_riskless_maximization/README.md",
    "paa_staging/proposals/v7_riskless_maximization/apply_or_rollback_v7_package.py",
    "paa_staging/proposals/v7_riskless_maximization/patches/cross_venue_shadow_deployment_gates_v7.patch.json",
    "paa_staging/proposals/v7_riskless_maximization/patches/cross_venue_unblock_and_certification_v7.patch.json",
    "systemd/99-dominus-lowlatency.conf",
    "systemd/paa-system-supervisor.service",
    "systemd/paa-system-supervisor.timer",
    "systemd/polymarket-live-harvester.service",
    "systemd/polymarket-recorder.service",
    "systemd/polymarket-recorder-bnb.service",
    "systemd/polymarket-recorder-doge.service",
    "systemd/polymarket-recorder-eth.service",
    "systemd/polymarket-recorder-hype.service",
    "systemd/polymarket-recorder-sol.service",
    "systemd/polymarket-recorder-xrp.service",
    "systemd/polymarket-alpha124-shadow.service",
    "systemd/polymarket-exp316-shadow.service",
    "systemd/polymarket-shadow.env.template",
    "systemd/polymarket-trader.service",
    "systemd/polymarket-cross-venue-shadow.logrotate",
    "systemd/polymarket-paa-6h-eval.service",
    "systemd/polymarket-paa-6h-eval.timer",
    "systemd/polymarket-paa-daily-report.service",
    "systemd/polymarket-paa-daily-report.timer",
    "systemd/polymarket-paa-director-event.path",
    "systemd/polymarket-paa-director.service",
    "systemd/polymarket-paa-director.timer",
    "systemd/polymarket-paa-hourly-opt.service",
    "systemd/polymarket-paa-hourly-opt.timer",
    "systemd/polymarket-paa-monitor.service",
    "systemd/polymarket-paa-monitor.timer",
    "systemd/polymarket-paa-supervisor.service",
    "systemd/polymarket-paa-supervisor.timer",
    "systemd/polymarket-paa-watchdog.service",
    "systemd/polymarket-paa-watchdog.timer",
    "systemd/polymarket-paa-weekly-review.service",
    "systemd/polymarket-paa-weekly-review.timer",
    "systemd/polymarket-telemetry-compactor.service",
    "systemd/polymarket-telemetry-compactor.timer",
    "systemd/polymarket-cross-venue-shadow.service",
    "systemd/polymarket-cross-venue-shadow-watchdog.service",
    "systemd/polymarket-cross-venue-shadow-watchdog.timer",
    "systemd/polymarket-full-throttle-sweep.service",
    "systemd/polymarket-full-throttle-sweep.timer",
    "systemd/polymarket-shadow-rewards-arena.service",
    "systemd/polymarket-barbell-shadow-arena.service",
    "systemd/polymarket-shadow-auto-graduator.service",
    "systemd/polymarket-shadow-auto-graduator.timer",
    "systemd/polymarket-live-harvester.service.d/90-v50-tuning.conf",
    "systemd/polymarket-alpha124-shadow.service.d/90-v50-tuning.conf",
    "systemd/polymarket-recorder.service.d/90-v50-tuning.conf",
    "systemd/polymarket-recorder-eth.service.d/90-v50-tuning.conf",
    "systemd/polymarket-full-throttle-sweep.service.d/90-v50-tuning.conf",
    "config/polymarket_risk_config.json",
    "config/polymarket_strategy_and_risk.json",
    "config/polymarket_external_cashflows.json",
    "config/paa_autonomy_config.json",
    "config/paa_master_mandate.md",
    "config/policies/PAA_AUTONOMY_POLICY.md",
    "config/policies/PAA_DEPLOYMENT_POLICY.md",
    "config/policies/PAA_MISSION.md",
    "config/policies/PAA_RISK_POLICY.md",
    "config/policies/PAA_VERIFICATION_POLICY.md",
    "src/paa_os/__init__.py",
    "src/paa_os/accountant.py",
    "src/paa_os/agent_runtime.py",
    "src/paa_os/budget.py",
    "src/paa_os/builder_and_deployer.py",
    "src/paa_os/director.py",
    "src/paa_os/monitor.py",
    "src/paa_os/optimizer.py",
    "src/paa_os/permissions.py",
    "src/paa_os/profit_orchestrator.py",
    "src/paa_os/researcher.py",
    "src/paa_os/task_db.py",
    "src/paa_os/zero_trust.py",
    "src/polymarket_research/__init__.py",
    "src/polymarket_research/holistic_strategy_governance.py",
    "src/polymarket_research/latency_trace.py",
    "src/polymarket_research/economic_attribution_ledger.py",
    "src/polymarket_research/stage_c_zero_loss_velocity.py",
    "src/polymarket_research/synthetic_maker_quoter.py",
    "src/polymarket_research/polymarket_ws_streams.py",
    "src/polymarket_research/polymarket_direct_feeds.py",
    "src/polymarket_research/polymarket_terminal_recorder.py",
    "src/polymarket_research/exact_twap_lock_engine.py",
    "src/polymarket_research/orderflow_wfo_simulators.py",
    "src/polymarket_research/polymarket_live_executor.py",
    "src/polymarket_research/polymarket_live_harvester.py",
    "src/polymarket_research/honest_riskless_backtester.py",
    "src/polymarket_research/riskless_expansion_v6_engines.py",
    "src/polymarket_research/riskless_machine_gun_engine.py",
    "src/polymarket_research/riskless_protocol_v2_expansion.py",
    "src/polymarket_research/same_oracle_dominance_box.py",
    "src/polymarket_research/macro_counting_ctf_engine.py",
    "src/polymarket_research/tradfi_sports_zero_fee_engine.py",
    "src/polymarket_research/weather_metar_engine.py",
    "src/polymarket_research/uma_nba_endgame_engine.py",
    "src/polymarket_research/riskless_frontier_v2_engine.py",
    "src/polymarket_research/riskless_frontier_v3_engine.py",
    "src/polymarket_research/riskless_frontier_v4_engine.py",
    "src/polymarket_research/alpha_124_shadow_daemon.py",
    "src/polymarket_research/barrier_onetouch_svi_engine.py",
    "src/polymarket_research/cross_venue_connectors.py",
    "src/polymarket_research/cross_venue_dry_run_protocol.py",
    "src/polymarket_research/cross_venue_l2_and_baskets.py",
    "src/polymarket_research/cross_venue_riskless_shadow.py",
    "src/polymarket_research/cross_venue_shadow_deployment_gates.py",
    "src/polymarket_research/cross_venue_telemetry_and_watchdog.py",
    "src/polymarket_research/cross_venue_unblock_and_certification.py",
    "src/polymarket_research/deribit_svi_surface.py",
    "src/polymarket_research/detectors_complete_set_and_negrisk.py",
    "src/polymarket_research/detectors_logical_and_specialized.py",
    "src/polymarket_research/detectors_microstructure_and_portfolio.py",
    "src/polymarket_research/directional_wfo_shadow_sleeves.py",
    "src/polymarket_research/exp316_macro_strike_shadow.py",
    "src/polymarket_research/full_throttle_pipeline.py",
    "src/polymarket_research/full_universe_discovery.py",
    "src/polymarket_research/market_proposition_graph.py",
    "src/polymarket_research/multistrike_svi_scalper.py",
    "src/polymarket_research/net_alpha_opportunity_engine.py",
    "src/polymarket_research/polymarket_paper_trader.py",
    "src/polymarket_research/r3_pure_r0_models.py",
    "src/polymarket_research/r0_shadow_tournament_models.py",
    "src/polymarket_research/universal_arb_verifier.py",
    "src/polymarket_research/check_polymarket_balance.py",
    "src/polymarket_research/redeem_settled_positions.py",
    "src/polymarket_research/v6_restriction_and_capital_allocator.py",
    "src/polymarket_research/order_sizing_experiments.py",
    "src/polymarket_research/riskless_fast_feeds.py",
    "src/polymarket_research/v7_models_backtest_harness.py",
    "src/polymarket_research/v7_models_ctf_capital_recycler.py",
    "src/polymarket_research/v7_models_frechet_and_ladders.py",
    "src/polymarket_research/v7_models_zero_loss_maker.py",
    "src/polymarket_research/v7_ms_shedding_engine.py",
    "src/polymarket_research/v7_polytope_marginal_arb.py",
    "src/polymarket_research/v7_xv_cross_venue_strategy_engine.py",
    "src/polymarket_research/v8_profit_maximization_engines.py",
    "src/polymarket_research/sleeve_registry.py",
    "src/polymarket_research/market_math_and_ticks.py",
    "src/polymarket_research/execution_control_plane.py",
    "src/polymarket_research/domain_b_rebate_maker_live.py",
    "src/polymarket_research/tournament_graduation_evaluator.py",
    "src/polymarket_research/graduated_tournament_live_executor.py",
    "src/polymarket_research/execute_approvals.py",
    "src/polymarket_research/monitor_live_trades.py",
    "src/polymarket_research/setup_polymarket_account.py",
    "src/polymarket_research/verify_onchain_allowances.py",
    "src/polymarket_research/pm_hwr_001/audit_and_baseline.py",
    "src/polymarket_research/pm_hwr_001/audit_exp303_simulation.py",
    "src/polymarket_research/pm_hwr_001/backtest_engine.py",
    "src/polymarket_research/pm_hwr_001/shock_grid_sweep.py",
    "src/polymarket_research/pm_hwr_001/statistical_evaluation.py",
    "src/ontario_viability/__init__.py",
    "src/ontario_viability/models.py",
    "src/ontario_viability/telemetry_store.py",
    "src/ontario_viability/ca_crypto_arb_engine.py",
    "src/ontario_viability/on_event_and_sports_engine.py",
    "scripts/alpha124_status.py",
    "scripts/audit_telemetry_batch.py",
    "scripts/backtest_alpha_124.py",
    "scripts/benchmark_polymarket_13stage_latency.py",
    "scripts/build_polymarket_dossier.py",
    "scripts/bundle_polymarket_all_in_one.py",
    "scripts/bundle_polymarket_full_codebase.py",
    "scripts/generate_full_throttle_dashboard.py",
    "scripts/honest_purged_wfo_optimizer.py",
    "scripts/latency_trace_report.py",
    "scripts/manage_services.sh",
    "scripts/paa_autonomous_controller.py",
    "scripts/paa_cli.py",
    "scripts/paa_emergency_stop.sh",
    "scripts/paa_flat_harvester_redeploy_once.py",
    "scripts/polymarket_daily_projections.py",
    "scripts/polymarket_scorecard_snapshot.py",
    "scripts/polymarket_telemetry_compactor.py",
    "scripts/evaluate_shadow_rewards_graduation.py",
    "scripts/auto_graduate_shadow_winners.py",
    "scripts/barbell_shadow_arena.py",
    "scripts/evaluate_barbell_graduation.py",
    "scripts/shadow_rewards_arena.py",
    "scripts/verify_prod_runtime_contracts.py",
    "scripts/reload_production_daemons.py",
    "scripts/run_dominus_full_throttle.py",
    "scripts/run_paa_acceptance_certification.py",
    "scripts/run_paa_zero_trust_certification.py",
    "scripts/run_polymarket_harvester.sh",
    "scripts/shadow_telemetry_monitor.py",
    "scripts/sweep_full_universe_registry.py",
    "scripts/check_polymarket_region_latency.py",
    "scripts/dominus_command_center.py",
    "scripts/weekly_wfo_governance.py",
    "scripts/shadow_cross_venue_riskless_probe.py",
    "scripts/deploy_cross_venue_shadow.py",
    "scripts/launch_finland_browser.ps1",
    "scripts/gcp_nl_cost_and_latency_cutover.sh",
    "scripts/run_v6_counterfactual_opportunity_audit.py",
    "scripts/run_sizing_experiments.py",
    "scripts/ontario_viability_collector.py",
    "scripts/scan_v8_live_profit_opportunities.py",
    "scripts/watch_and_reload_post_settlement.py",
    "scripts/workspace_lock.py",
    "scripts/deploy_polymarket_live.py",
    "tests/__init__.py",
    "tests/conftest.py",
    "tests/unittest_fixture_bridge.py",
    "tests/pytest.py",
    "tests/numpy.py",
    "tests/pandas.py",
    "tests/test_action4_production_connectors_and_adversarial.py",
    "tests/test_action4_shadow_service_and_gates.py",
    "tests/test_alpha_124_oracles.py",
    "tests/test_apex_v51_adversarial_and_wfo.py",
    "tests/test_apex_v52_ws_microstructure_and_canary.py",
    "tests/test_apex_v5_fixes_and_parity.py",
    "tests/test_cloud_spend_egress_and_probe_hardening.py",
    "tests/test_cross_venue_riskless_shadow.py",
    "tests/test_detectors_complete_set_and_negrisk.py",
    "tests/test_detectors_logical_and_specialized.py",
    "tests/test_detectors_microstructure_and_portfolio.py",
    "tests/test_dominus_profit_orchestrator.py",
    "tests/test_directional_alpha_data.py",
    "tests/test_directional_alpha_live_signals.py",
    "tests/test_directional_alpha_microstructure.py",
    "tests/test_directional_alpha_novel.py",
    "tests/test_directional_alpha_prob_portfolio.py",
    "tests/test_directional_alpha_red_team.py",
    "tests/test_directional_alpha_strategies.py",
    "tests/test_directional_alpha_universe.py",
    "tests/test_directional_alpha_validation.py",
    "tests/test_directional_wfo_shadow_sleeves.py",
    "tests/test_experiments_polymarket.py",
    "tests/test_forensic_audit_v6_fixes.py",
    "tests/test_full_throttle_pipeline_and_dashboard.py",
    "tests/test_full_universe_discovery.py",
    "tests/test_latency_trace.py",
    "tests/test_live_ops_command_center_and_projections.py",
    "tests/test_m2_pure_r0_models.py",
    "tests/test_maker_queue_and_uma_fixes.py",
    "tests/test_ontario_viability.py",
    "tests/test_orderflow_hardening.py",
    "tests/test_paa_autonomy_os.py",
    "tests/test_paa_profit_and_accounting_upgrades.py",
    "tests/test_paa_zero_trust_and_dashboard.py",
    "tests/test_phase0_reliability_fixes.py",
    "tests/test_phase1_and_dry_run_protocol.py",
    "tests/test_phase4_latency_optimizations.py",
    "tests/test_polymarket_execution_parity.py",
    "tests/test_polymarket_executor.py",
    "tests/test_polymarket_live_e2e_diagnostic.py",
    "tests/test_polymarket_live_micro_order.py",
    "tests/test_polymarket_live_qa.py",
    "tests/test_polymarket_post_loss_sizing_and_purge.py",
    "tests/test_polymarket_refinements_production.py",
    "tests/test_polymarket_sleeve2_mutual_exclusion.py",
    "tests/test_polymarket_wfo_5fixes.py",
    "tests/test_priority0_live_leak_fixes.py",
    "tests/test_profit_max_phase_ab.py",
    "tests/test_qa_audit_remediation_invariants.py",
    "tests/test_qa_boost_audit_remediation.py",
    "tests/test_qa_flawless_riskless_hardening.py",
    "tests/test_riskless_cleanup_optimizations.py",
    "tests/test_riskless_frontier_v3.py",
    "tests/test_riskless_frontier_v4.py",
    "tests/test_riskless_machine_gun.py",
    "tests/test_riskless_paa_fill_rate_uplift.py",
    "tests/test_riskless_protocol_v2_and_paa.py",
    "tests/test_riskless_remediation_and_8_new_engines.py",
    "tests/test_round3_adversarial_invariants.py",
    "tests/test_stage_b_economic_attribution.py",
    "tests/test_stage_c_zero_loss_velocity.py",
    "tests/test_universal_arb_verifier_and_graph.py",
    "tests/test_v33_microstructure.py",
    "tests/test_v36_forensic_remediation.py",
    "tests/test_v395_sleeve1_all_tracks.py",
    "tests/test_v50_alpha124_threadpool_and_bond1_stalk_fix.py",
    "tests/test_v50_cross_venue_double_zero_and_mof_fixes.py",
    "tests/test_v50_derive_and_probable_connectors.py",
    "tests/test_v50_governance_qa_fixes.py",
    "tests/test_v50_holistic_overhaul.py",
    "tests/test_v50_models_questions_audit_fixes.py",
    "tests/test_v50_paa_emergency_and_governance.py",
    "tests/test_v51_catalog_expansion_and_qa.py",
    "tests/test_v52_daytime_riskless_turnover.py",
    "tests/test_v5_section7_risk_invariants.py",
    "tests/test_v530_forensic_plumbing_fixes.py",
    "tests/test_v531_qa_audit_fixes.py",
    "tests/test_v550_zero_loss_frontier_and_velocity.py",
    "tests/test_v560_fill_rate_and_profit_growth.py",
    "tests/test_v570_ms_velocity_and_ws_sniper.py",
    "tests/test_v580_sharded_ws_d1fast_pusd_and_direct_feeds.py",
    "tests/test_v590_fast_cancel_ws_hedge_and_synthetic_maker.py",
    "tests/test_v60_restriction_reassessment_and_allocator.py",
    "tests/test_v6_sizing_experiments.py",
    "tests/test_v6_portfolio_risk_allocator.py",
    "tests/test_v6_full_system_qa.py",
    "tests/test_v6_system_optimizations.py",
    "tests/test_v6_expansion_shadow_wiring.py",
    "tests/test_v61_ms_reduction.py",
    "tests/test_v61_riskless_qa_fixes.py",
    "tests/test_v62_feeds_and_ws_upgrades.py",
    "tests/test_v62_latency_and_async_d1.py",
    "tests/test_v62_shadow_engines_and_systemd.py",
    "tests/test_v62_stage_c_and_bridge_upgrades.py",
    "tests/test_v63_riskless_profit_unblock.py",
    "tests/test_v64_c1_pair_6997741_forensic_fixes.py",
    "tests/test_v65_cross_venue_audit_fixes.py",
    "tests/test_v65_novel_riskless_and_venue_fixes.py",
    "tests/test_v65_pm_riskless_audit_fixes.py",
    "tests/test_v65_restore_and_ops_fixes.py",
    "tests/test_v66_max_profit_riskless_unlock.py",
    "tests/test_v7_cross_venue_arb.py",
    "tests/test_v7_models_riskless_arb.py",
    "tests/test_v7_ms_shedding_latency.py",
    "tests/test_v8_exec_audit_fixes.py",
    "tests/test_v8_harvester_and_executor_qa.py",
    "tests/test_v8_pipeline_and_v7_models_qa.py",
    "tests/test_v8_profit_maximization_engines.py",
    "tests/test_v82_bond1_scale_fanout_and_bid_cap.py",
    "tests/test_v83_harvester_machine_gun_fixes.py",
    "tests/test_v83_live_ops_audit_fixes.py",
    "tests/test_v83_models_parsers_lp2a_stageg.py",
    "tests/test_v83_riskless_machine_gun_and_sizing.py",
    "tests/test_v83_riskless_machine_gun_governance.py",
    "tests/test_v9_gatling_sizing_and_fanout.py",
    "tests/test_v9_harvester_ws_and_latency.py",
    "tests/test_v9_bridge_and_engine_synergy.py",
    "tests/test_v9_infra_and_deploy_manifest.py",
    "tests/test_v1015_pcl030_faml_r1_and_stageg_retire.py",
    "tests/test_v1026_lp2a_air_pocket_wall_and_recovery.py",
    "tests/test_v112_lp_rewards_maximization.py",
    "tests/test_r0r1_b2_sp2_s2_v12_3.py",
    "tests/test_v12_3_adversarial_audit.py",
    "tests/test_v124_lp2b_b2_multisport_wiring.py",
    "tests/test_v125_priority1_priority2_fortress_and_r1_fixes.py",
    "tests/test_v12_9_growth_and_plumbing.py",
    "tests/test_v12_10_p0_p2_bugfixes_and_qa.py",
    "tests/test_wave0_and_b4_shadow_unquarantine.py",
    "tests/test_shadow_rewards_arena.py",
    "tests/test_shadow_rewards_graduation.py",
    "tests/test_auto_graduation_and_domain_b_live.py",
    "tests/test_order_management_and_accounting_sync.py",
    "tests/test_shadow_prod_parity_and_autograd_e2e.py",
    "tests/test_invariants_math_ticks_fees_sleeves.py",
    "tests/test_zero_trust_forensic_audit.py",
    "tests/test_pcl037_profit_maximization_and_leak_fixes.py",
    "tests/test_pcl038_boost_kkt_rotation_and_nav_scaling.py",
    "tests/test_barbell_shadow_arena.py",
    "tests/test_dominus_command_center.py",
    "tests/test_e2e_dominus_r0_acceptance.py",
    "tests/test_lp2a_v12_3_fortress_scaling.py",
    "tests/test_lp2a_v12_6_deep_book_and_hydration.py",
    "tests/test_lp2a_v12_8_ws_seed_book_depth_fix.py",
    "tests/test_m1_profitability_and_execution_fixes.py",
    "tests/test_m1_remediation_deliverables.py",
    "tests/test_m2_policy_vm_cost_and_size_limit_removal.py",
    "tests/test_r0_r1_quarantine_recovery_audit.py",
    "tests/test_v105_velocity_and_bottleneck_fixes.py",
    "tests/test_v106_non_bond1_r0_unlocks.py",
    "tests/test_v109_boost_live_leaks_and_cpu.py",
    "tests/test_v110_all_six_profit_and_bottleneck_fixes.py",
    "tests/test_v113_exchange_v3_lp2a_safety_and_ram.py",
    "tests/test_v115_rewards_boost_five_levers.py",
    "tests/test_v116_quad_step_in_and_recenter.py",
    "tests/test_v120_defensive_behind_l1_fortress_lp.py",
    "tests/test_v124_adversarial_profit_audit.py",
    "tests/test_v124_lagrange_kkt_and_equity_scaling.py",
    "tests/test_v124_multisport_sp2_endgame.py",
    "tests/test_v12_8_5_bond1_dispute_guards.py",
    "tests/test_tier5_adversarial_hardening.py",
    "tests/test_pcl040_r0_funnel_bond1_r1_caps.py",
    "tests/test_pcl041_tournament_auto_promotion_and_live_bridge.py",
    "tests/test_pcl044_r0_fill_unblock_graduation_and_memory_caps.py",
    "tests/test_pcl046_d1_unblock_and_v3_plumbing.py",
    "tests/test_b2_resting_self_starvation_fix.py",
    "tests/test_track3_bond1_queue_and_wall_churn.py",
    "tests/test_outbid_churn_d1_freshness_v3_and_cpu.py",
    "tests/test_sp2_fill_conversion_audit_fixes.py",
    "tests/test_pcl047_ram_hardening.py",
    "tests/test_s2_permanent_retirement.py",
    "tests/test_t2c_pregrad_readiness_and_v3_fixes.py",
    "tests/test_d1_live_probation_circuit_breaker.py",
    "tests/test_t2b_pregrad_hardening_and_d1_forensics.py",
    "tests/test_b2_fill_conversion_fixes.py",
    "tests/test_sp2_bond1_velocity_and_order_version.py",
    "tests/test_nov20_fees_sub200k_rebate_and_dec14_api.py",
    "tests/test_tier1_tier2_nex_t4d_t4b_t2d_t3e_pruning.py",
    "tests/test_pcl056_t5_tournament_expansion.py",
    "tests/test_pcl057_t5_and_t4h_fixes.py",
    "tests/test_pcl058_utilization_and_t5_schema_fixes.py",
    "tests/test_pcl059_b2_direction_correlation_guard.py",
    "tests/test_pcl062_r0_leaks_phase2_sp2_tradfi_b2.py",
    "tests/test_pcl063_anti_wipeout_relayer_key_and_a8_lp.py",
    "tests/test_r1_t4c_skew_and_shadow_pruning.py",
    "tests/test_r1_r2_graduated_bridge_and_scenario_wall.py",
    "tests/test_r3_r0_unlock_s2_presplit_and_lp2b_hardening.py",
    "tests/test_turbo_early_tp_t2b_spreads_and_config.py",
    "tests/test_pcl069_exec_accounting_kelly_ev_exit.py",
    "tests/test_pcl069_r0_unblocks_sp2_and_scenario_wall.py",
    "tests/test_pcl069_barbell_zero_signal_and_alpha_feeds.py",
    "tests/test_pcl070_profit_multipliers_esports_metar_t4c_t5a.py",
    "tests/test_pcl072_s2_nr3_hardening_and_weather_cap.py",
    "tests/test_pcl073_t6_tournament_expansion.py",
    "tests/test_m1_monitor_lifecycle_and_db_retention.py",
    "tests/test_m2_early_tp_s2nr3_and_r0_fixes.py",
    "tests/test_pcl074_weather_oracle_early_tp_bond1_and_accounting.py",
    "tests/test_dominus_audit_repairs_20261206.py",
    "tests/test_pcl076_t7_creative_tournament_expansion.py",
    "tests/test_pcl077_r0_shadow_tournament_32_models.py",
    "tests/test_pcl078_r0_entry_double_count_and_velocity.py",
    "tests/test_pcl079_tp_churn_settlement_taker_and_telemetry.py",
    "tests/test_pcl080_t4c_bl_fair_prob_and_track_isolation.py",
    "tests/test_pcl081_cross_date_range_r0_anchor_and_ft_uma.py",
    "tests/test_pcl082_workspace_lock_and_selective_canary.py",
    "tests/test_pcl083_maker_churn_zero_fees_and_r0_final.py",
    "tests/test_pcl086_tp_renewal_buried_backoff_and_shadow_leaks.py",
    "tests/test_pcl087_legacy_paused_settlement_breaker_isolation.py",
    "tests/test_pcl088_t7c_matching_prop_budget_and_t2_fair_probs.py",
    "tests/test_pcl089_r0_soccer_totals_ufc_and_exit_reprice.py",
    "tests/test_pcl090_t5b_subengine_wfo_and_t5h_tightening.py",
    "tests/test_pcl091_auto_canary_wave1_allowlist_and_promoted_sync.py",
    "tests/test_pcl091_r0_maker_anchor_hygiene_and_signal_dedup.py",
    "tests/test_pcl092_wave7_six_new_shadow_tracks.py",
    "tests/test_pcl094_r0_settlement_parity_and_wave7_unlocks.py",
    "tests/test_pcl095_top5_fastloop_dsr_and_wave8_tracks.py",
    "tests/test_pcl096_hydration_horizon_priority_and_token_quota.py",
    "tests/test_pcl097_deploy_shadow_no_harvester_restart.py",
    "tests/test_pcl098_harvester_io_cache_freshness_and_sll_prepost.py",
    "tests/test_pcl099_t5b_inplay_fair_probs_open_pin_and_sw_log.py",
    "tests/test_pcl100_sub5_slot_ws_cpu_sll_sem_and_pinned_fp.py",
    "tests/test_pcl101_pending_quote_pinning_and_cycle_signal_freshness.py",
    "tests/test_pcl102_profit_accelerator_kelly_breaker_runner_and_canaries.py",
    "tests/test_pcl103_fast_refresh_pcl102_canaries_and_fair_probs.py",
    "tests/test_pcl104_t4g_map_pause_oracle_salvage_and_disagree_veto.py",
    "tests/test_pcl105_t8a_cs2_tags_t5j_t9j_fp_and_sports_event_cap.py",
    "tests/test_pcl106_high_sharpe_scaleback_and_salvage_delayed_reconcile.py",
    "tests/test_pcl107_shadow_pruning_pinned_gamma_t7e_and_tp_backoff.py",
    "tests/test_pcl108_inv_comp_merge_and_gtrn_pledge_guard.py",
    "tests/test_pcl109_wave9_pinnacle_kalshi_cli_meta_and_clv.py",
    "tests/test_pcl112_r0_intracycle_fill_and_silence_ttl.py",
    "tests/test_pcl113_hotpath_cpu_and_pinned_noncrypto_hydration.py",
    "tests/test_pcl114_redemption_rpc_backoff_and_maker_fp_ttl.py",
    "tests/test_pcl115_shadow_unblocks_and_pinned_fast_refresh.py",
    "tests/test_pcl116_pinnacle_soccer_matchers_clv_and_pruning.py",
    "tests/test_pcl117_redemption_reconcile_and_nr2_precision.py",
    "tests/test_pcl118_t2c_t2e_sub12h_fair_prob_parity.py",
    "tests/test_pcl121_r0_null_volume24hr_prefilter.py",
    "tests/test_pcl123_dust_strike_and_subcent_repeg_fixes.py",
    "tests/test_pcl124_unwind_fee_1000bps_fix.py",
    "tests/test_pcl125_prepost_r1_sports_scenario_wall_fix.py",
    "tests/test_pcl126_scenario_wall_headroom_floor_fix.py",
    "tests/test_pcl128_exit_and_velocity_fixes.py",
    "tests/test_pcl128_r0_sp2_and_dust_slot_fixes.py",
    "tests/test_pcl129_crypto_event_slots_and_sp2_over_lock.py",
    "tests/test_pcl131_t4c_skew_and_t2e_trading_days.py",
    "tests/test_pcl131_range_delta_scenario_wall.py",
    "tests/test_pcl132_r0_cash_floor_and_sw_polish.py",
    "tests/test_pcl130_t5b_shadow_pruning_and_feed_gate.py",
    "tests/test_overhaul_m1_risk_and_r0_unblock.py",
    "tests/test_overhaul_m2_r0_execution.py",
    "tests/test_overhaul_m3_hedged_alpha_and_exits.py",
    "tests/test_overhaul_m4_deploy_and_autograd.py",
    "tests/test_pcl134_shadow_pruning_cpu_and_wave10_r0_dn.py",
    "tests/test_pcl135_dn_smile_r0_velocity_t4b_maker_and_wfo.py",
    "tests/test_pcl136_t4c_unpause_t8d_match_tte_and_dn_wall.py",
    "tests/test_pcl137_r0_models_velocity_and_new_paths.py",
    "tests/test_pcl137_reward_shield_c1_and_multisport_clinch.py",
    "tests/test_pcl137_harvester_d1_nr2_and_clinch_velocity.py",
    "tests/test_pcl138_r0_37_40_live_convert_and_t4b_maker_canary.py",
    "tests/test_pcl139_r0_revenue_maximization_and_wave12_paths.py",
    "tests/test_pcl140_swarm_profit_and_bottleneck_overhaul.py",
    "tests/test_pcl141_r0_44_cross_condition_and_b3_depth_autotrim.py",
    "tests/test_pcl143_r0_ws_top30_sharded_scanner.py",
    "tests/test_pcl144_tournament_pruning_and_reward_pools_sync.py",
    "tests/test_pcl145_fast_turnover_t4i_snapback_and_polymarket_focus.py",
    "tests/test_pcl146_safeguard_redemption_dn_buried_and_watchlist.py",
    "tests/test_pcl147_r0_residual_recovery_chase_oracle_and_c1.py",
    "tests/test_pcl148_oracle_retention_r0_precheck_d1_unwind_and_audit.py",
    "tests/test_pcl149_r0_ws_freshness_obi_buried_tick_fixes.py",
    "tests/test_pcl150_r0_prop_tennis_parsers_and_pruning.py",
    "tests/test_pcl151_r0_box_residual_false_positive_and_t8d_pause_parity.py",
    "tests/test_pcl152_single_leg_post_clinch_only_lockdown.py",
    "tests/test_pcl153_v11_dual_bucket_positive_clv_policy_overhaul.py",
    "tests/test_pcl154_fast_safeguard_holding_resync_and_clear.py",
    "tests/test_colab_glassbox_upgrades_abc.py",
    "tests/test_pcl157_hwm_spike_guard_and_nav_crypto_delta_cap.py",
    "tests/test_pcl158_shadow_model_repairs_and_retrial.py",
    "tests/test_pcl159_t5g_and_r0_barrier_deadline_and_sub12h_plumbing.py",
    "tests/test_pcl160_t2c_t5g_maker_parity.py",
    "tests/test_colab_shadow_discovery_engine.py",
    "tests/test_pcl161_colab_t15c_nhl_shadow_track.py",
    "tests/test_pcl161_t2c_tte_kalshi_cpu_monitor_and_v11_projections.py",
    "tests/test_pcl163_t5g_own_track_isolation_and_sub2h_parity.py",
    "tests/test_pcl164_alpha124_cpu_polybolt_and_t5g_post_rollover.py",
    "tests/test_pcl165_d1_probation_ws_and_cpu_gating.py",
    "tests/test_pcl166_recorder_d1fast_dedup_and_paused_rest_trim.py",
    "tests/test_pcl167_sp4_repeg_parity_and_d1_pause.py",
    "tests/test_pcl168_alpha124_cpu_and_regex_cache.py",
    "tests/test_pcl169_pol28_tte_stop_loss_parity_and_audit.py",
    "tests/test_pcl170_maintenance_halt_monitor_and_audit_parity.py",
    "tests/test_pcl171_tournament_master_t16a_r024_clv_and_pruning.py",
    "tests/test_pcl172_t_maker_tape_fills_t15c_telemetry_and_r0_pruning.py",
    "tests/test_pcl173_espn_today_t16a_macro_t2b_tape_and_pruning.py",
    "tests/test_pcl174_harvester_r0_leaks_and_idle_parking.py",
    "tests/test_pcl174_bucket2_complement_merge_exit.py",
    "tests/test_pcl174_negrisk_3leg_and_direct_metar_oracles.py",
    "tests/test_pcl174_arena_s4a_r0_push_and_rewards.py",
    "tests/test_pcl175_bucket2_delta_offset_priority.py",
    "tests/test_pcl176_sp2_endgame_ceiling_and_queue_hold.py",
    "tests/test_pcl177_r0_idle_parking_emitter_and_0999_short_uma.py",
    "tests/test_pcl178_r0_pruning_and_t15a_unit_safe_shadow.py",
    "tests/test_pcl179_v2_complement_merge_settlement_and_p1_velocity.py",
    "tests/test_pcl180_v2_merge_parity_and_cross_date_hedged_exempt.py",
    "tests/test_pcl181_repeg_ws_tick_sync_and_precheck.py",
    "tests/test_pcl182_nfl_prp1_mkr_cap_precheck_vel_and_audit.py",
    "tests/test_pcl183_phase2_r0_dispute_v2_merge_and_wave4_shadow.py",
    "tests/test_pcl184_uma_deep_sweep_history_and_dispute_meta.py",
    "tests/test_pcl185_wave17_deribit_equiv_shadow_tracks.py",
    "tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py",
    "tests/test_pcl187_adjacent_range_boundary_and_t4c_rearm.py",
    "tests/test_pcl188_kalshi_cdf_frechet_and_spx_range.py",
    "tests/test_pcl189_recorder_liveness_lp2b_and_t17c_fixes.py",
    "tests/test_pcl190_idle_parking_bucket2_anti_churn.py",
    "tests/test_pcl191_deribit_altcoin_selector_and_t2c_parity.py",
)

# v13.0 Tier-0 local Windows/dev deployed-model comprehensive QA gate (62+ suites).
# Runs BEFORE upload in `run_apply` (solving the D-010 swapless remote-pytest blindspot).
LOCAL_DEPLOYED_MODELS_QA_GATE: Tuple[str, ...] = (
    "tests/test_invariants_math_ticks_fees_sleeves.py",
    "tests/test_m1_profitability_and_execution_fixes.py",
    "tests/test_m1_remediation_deliverables.py",
    "tests/test_m2_policy_vm_cost_and_size_limit_removal.py",
    "tests/test_order_management_and_accounting_sync.py",
    "tests/test_shadow_prod_parity_and_autograd_e2e.py",
    "tests/test_auto_graduation_and_domain_b_live.py",
    "tests/test_shadow_rewards_arena.py",
    "tests/test_shadow_rewards_graduation.py",
    "tests/test_wave0_and_b4_shadow_unquarantine.py",
    "tests/test_v125_priority1_priority2_fortress_and_r1_fixes.py",
    "tests/test_v12_9_growth_and_plumbing.py",
    "tests/test_v12_10_p0_p2_bugfixes_and_qa.py",
    "tests/test_v112_lp_rewards_maximization.py",
    "tests/test_v124_lp2b_b2_multisport_wiring.py",
    "tests/test_phase0_reliability_fixes.py",
    "tests/test_v1026_lp2a_air_pocket_wall_and_recovery.py",
    "tests/test_r0r1_b2_sp2_s2_v12_3.py",
    "tests/test_v12_3_adversarial_audit.py",
    "tests/test_v531_qa_audit_fixes.py",
    "tests/test_polymarket_executor.py",
    "tests/test_pcl037_profit_maximization_and_leak_fixes.py",
    "tests/test_pcl038_boost_kkt_rotation_and_nav_scaling.py",
    "tests/test_tier5_adversarial_hardening.py",
    "tests/test_pcl040_r0_funnel_bond1_r1_caps.py",
    "tests/test_pcl041_tournament_auto_promotion_and_live_bridge.py",
    "tests/test_pcl044_r0_fill_unblock_graduation_and_memory_caps.py",
    "tests/test_pcl046_d1_unblock_and_v3_plumbing.py",
    "tests/test_b2_resting_self_starvation_fix.py",
    "tests/test_track3_bond1_queue_and_wall_churn.py",
    "tests/test_outbid_churn_d1_freshness_v3_and_cpu.py",
    "tests/test_sp2_fill_conversion_audit_fixes.py",
    "tests/test_pcl047_ram_hardening.py",
    "tests/test_s2_permanent_retirement.py",
    "tests/test_t2c_pregrad_readiness_and_v3_fixes.py",
    "tests/test_d1_live_probation_circuit_breaker.py",
    "tests/test_t2b_pregrad_hardening_and_d1_forensics.py",
    "tests/test_b2_fill_conversion_fixes.py",
    "tests/test_sp2_bond1_velocity_and_order_version.py",
    "tests/test_nov20_fees_sub200k_rebate_and_dec14_api.py",
    "tests/test_tier1_tier2_nex_t4d_t4b_t2d_t3e_pruning.py",
    "tests/test_pcl056_t5_tournament_expansion.py",
    "tests/test_pcl057_t5_and_t4h_fixes.py",
    "tests/test_pcl058_utilization_and_t5_schema_fixes.py",
    "tests/test_pcl059_b2_direction_correlation_guard.py",
    "tests/test_pcl062_r0_leaks_phase2_sp2_tradfi_b2.py",
    "tests/test_pcl063_anti_wipeout_relayer_key_and_a8_lp.py",
    "tests/test_r1_t4c_skew_and_shadow_pruning.py",
    "tests/test_r1_r2_graduated_bridge_and_scenario_wall.py",
    "tests/test_r3_r0_unlock_s2_presplit_and_lp2b_hardening.py",
    "tests/test_turbo_early_tp_t2b_spreads_and_config.py",
    "tests/test_pcl069_exec_accounting_kelly_ev_exit.py",
    "tests/test_pcl069_r0_unblocks_sp2_and_scenario_wall.py",
    "tests/test_pcl069_barbell_zero_signal_and_alpha_feeds.py",
    "tests/test_pcl070_profit_multipliers_esports_metar_t4c_t5a.py",
    "tests/test_pcl072_s2_nr3_hardening_and_weather_cap.py",
    "tests/test_pcl073_t6_tournament_expansion.py",
    "tests/test_paa_autonomy_os.py",
    "tests/test_dominus_profit_orchestrator.py",
    "tests/test_m1_monitor_lifecycle_and_db_retention.py",
    "tests/test_m2_early_tp_s2nr3_and_r0_fixes.py",
    "tests/test_pcl074_weather_oracle_early_tp_bond1_and_accounting.py",
    "tests/test_dominus_audit_repairs_20261206.py",
    "tests/test_pcl076_t7_creative_tournament_expansion.py",
    "tests/test_pcl077_r0_shadow_tournament_32_models.py",
    "tests/test_pcl078_r0_entry_double_count_and_velocity.py",
    "tests/test_pcl079_tp_churn_settlement_taker_and_telemetry.py",
    "tests/test_pcl080_t4c_bl_fair_prob_and_track_isolation.py",
    "tests/test_pcl081_cross_date_range_r0_anchor_and_ft_uma.py",
    "tests/test_pcl082_workspace_lock_and_selective_canary.py",
    "tests/test_pcl083_maker_churn_zero_fees_and_r0_final.py",
    "tests/test_pcl086_tp_renewal_buried_backoff_and_shadow_leaks.py",
    "tests/test_pcl087_legacy_paused_settlement_breaker_isolation.py",
    "tests/test_pcl088_t7c_matching_prop_budget_and_t2_fair_probs.py",
    "tests/test_pcl089_r0_soccer_totals_ufc_and_exit_reprice.py",
    "tests/test_pcl090_t5b_subengine_wfo_and_t5h_tightening.py",
    "tests/test_pcl091_auto_canary_wave1_allowlist_and_promoted_sync.py",
    "tests/test_pcl091_r0_maker_anchor_hygiene_and_signal_dedup.py",
    "tests/test_pcl092_wave7_six_new_shadow_tracks.py",
    "tests/test_pcl094_r0_settlement_parity_and_wave7_unlocks.py",
    "tests/test_pcl095_top5_fastloop_dsr_and_wave8_tracks.py",
    "tests/test_pcl096_hydration_horizon_priority_and_token_quota.py",
    "tests/test_pcl097_deploy_shadow_no_harvester_restart.py",
    "tests/test_pcl098_harvester_io_cache_freshness_and_sll_prepost.py",
    "tests/test_pcl099_t5b_inplay_fair_probs_open_pin_and_sw_log.py",
    "tests/test_pcl100_sub5_slot_ws_cpu_sll_sem_and_pinned_fp.py",
    "tests/test_pcl101_pending_quote_pinning_and_cycle_signal_freshness.py",
    "tests/test_pcl102_profit_accelerator_kelly_breaker_runner_and_canaries.py",
    "tests/test_pcl103_fast_refresh_pcl102_canaries_and_fair_probs.py",
    "tests/test_pcl104_t4g_map_pause_oracle_salvage_and_disagree_veto.py",
    "tests/test_pcl105_t8a_cs2_tags_t5j_t9j_fp_and_sports_event_cap.py",
    "tests/test_pcl106_high_sharpe_scaleback_and_salvage_delayed_reconcile.py",
    "tests/test_pcl107_shadow_pruning_pinned_gamma_t7e_and_tp_backoff.py",
    "tests/test_pcl108_inv_comp_merge_and_gtrn_pledge_guard.py",
    "tests/test_pcl109_wave9_pinnacle_kalshi_cli_meta_and_clv.py",
    "tests/test_pcl112_r0_intracycle_fill_and_silence_ttl.py",
    "tests/test_pcl113_hotpath_cpu_and_pinned_noncrypto_hydration.py",
    "tests/test_pcl114_redemption_rpc_backoff_and_maker_fp_ttl.py",
    "tests/test_pcl115_shadow_unblocks_and_pinned_fast_refresh.py",
    "tests/test_pcl116_pinnacle_soccer_matchers_clv_and_pruning.py",
    "tests/test_pcl117_redemption_reconcile_and_nr2_precision.py",
    "tests/test_pcl118_t2c_t2e_sub12h_fair_prob_parity.py",
    "tests/test_pcl121_r0_null_volume24hr_prefilter.py",
    "tests/test_pcl123_dust_strike_and_subcent_repeg_fixes.py",
    "tests/test_pcl124_unwind_fee_1000bps_fix.py",
    "tests/test_pcl125_prepost_r1_sports_scenario_wall_fix.py",
    "tests/test_pcl126_scenario_wall_headroom_floor_fix.py",
    "tests/test_pcl128_exit_and_velocity_fixes.py",
    "tests/test_pcl128_r0_sp2_and_dust_slot_fixes.py",
    "tests/test_pcl129_crypto_event_slots_and_sp2_over_lock.py",
    "tests/test_pcl131_t4c_skew_and_t2e_trading_days.py",
    "tests/test_pcl131_range_delta_scenario_wall.py",
    "tests/test_pcl132_r0_cash_floor_and_sw_polish.py",
    "tests/test_pcl130_t5b_shadow_pruning_and_feed_gate.py",
    "tests/test_overhaul_m1_risk_and_r0_unblock.py",
    "tests/test_overhaul_m2_r0_execution.py",
    "tests/test_overhaul_m3_hedged_alpha_and_exits.py",
    "tests/test_overhaul_m4_deploy_and_autograd.py",
    "tests/test_pcl134_shadow_pruning_cpu_and_wave10_r0_dn.py",
    "tests/test_pcl135_dn_smile_r0_velocity_t4b_maker_and_wfo.py",
    "tests/test_pcl136_t4c_unpause_t8d_match_tte_and_dn_wall.py",
    "tests/test_pcl137_r0_models_velocity_and_new_paths.py",
    "tests/test_pcl137_reward_shield_c1_and_multisport_clinch.py",
    "tests/test_pcl137_harvester_d1_nr2_and_clinch_velocity.py",
    "tests/test_pcl138_r0_37_40_live_convert_and_t4b_maker_canary.py",
    "tests/test_pcl139_r0_revenue_maximization_and_wave12_paths.py",
    "tests/test_pcl140_swarm_profit_and_bottleneck_overhaul.py",
    "tests/test_pcl141_r0_44_cross_condition_and_b3_depth_autotrim.py",
    "tests/test_pcl143_r0_ws_top30_sharded_scanner.py",
    "tests/test_pcl144_tournament_pruning_and_reward_pools_sync.py",
    "tests/test_pcl145_fast_turnover_t4i_snapback_and_polymarket_focus.py",
    "tests/test_pcl146_safeguard_redemption_dn_buried_and_watchlist.py",
    "tests/test_pcl147_r0_residual_recovery_chase_oracle_and_c1.py",
    "tests/test_pcl148_oracle_retention_r0_precheck_d1_unwind_and_audit.py",
    "tests/test_pcl149_r0_ws_freshness_obi_buried_tick_fixes.py",
    "tests/test_pcl150_r0_prop_tennis_parsers_and_pruning.py",
    "tests/test_pcl151_r0_box_residual_false_positive_and_t8d_pause_parity.py",
    "tests/test_pcl152_single_leg_post_clinch_only_lockdown.py",
    "tests/test_pcl153_v11_dual_bucket_positive_clv_policy_overhaul.py",
    "tests/test_pcl154_fast_safeguard_holding_resync_and_clear.py",
    "tests/test_colab_glassbox_upgrades_abc.py",
    "tests/test_pcl157_hwm_spike_guard_and_nav_crypto_delta_cap.py",
    "tests/test_pcl158_shadow_model_repairs_and_retrial.py",
    "tests/test_pcl159_t5g_and_r0_barrier_deadline_and_sub12h_plumbing.py",
    "tests/test_pcl160_t2c_t5g_maker_parity.py",
    "tests/test_colab_shadow_discovery_engine.py",
    "tests/test_pcl161_colab_t15c_nhl_shadow_track.py",
    "tests/test_pcl161_t2c_tte_kalshi_cpu_monitor_and_v11_projections.py",
    "tests/test_pcl163_t5g_own_track_isolation_and_sub2h_parity.py",
    "tests/test_pcl164_alpha124_cpu_polybolt_and_t5g_post_rollover.py",
    "tests/test_pcl165_d1_probation_ws_and_cpu_gating.py",
    "tests/test_pcl166_recorder_d1fast_dedup_and_paused_rest_trim.py",
    "tests/test_pcl167_sp4_repeg_parity_and_d1_pause.py",
    "tests/test_pcl168_alpha124_cpu_and_regex_cache.py",
    "tests/test_pcl169_pol28_tte_stop_loss_parity_and_audit.py",
    "tests/test_pcl170_maintenance_halt_monitor_and_audit_parity.py",
    "tests/test_pcl171_tournament_master_t16a_r024_clv_and_pruning.py",
    "tests/test_pcl172_t_maker_tape_fills_t15c_telemetry_and_r0_pruning.py",
    "tests/test_pcl173_espn_today_t16a_macro_t2b_tape_and_pruning.py",
    "tests/test_pcl174_harvester_r0_leaks_and_idle_parking.py",
    "tests/test_pcl174_bucket2_complement_merge_exit.py",
    "tests/test_pcl174_negrisk_3leg_and_direct_metar_oracles.py",
    "tests/test_pcl174_arena_s4a_r0_push_and_rewards.py",
    "tests/test_pcl175_bucket2_delta_offset_priority.py",
    "tests/test_pcl176_sp2_endgame_ceiling_and_queue_hold.py",
    "tests/test_pcl177_r0_idle_parking_emitter_and_0999_short_uma.py",
    "tests/test_pcl178_r0_pruning_and_t15a_unit_safe_shadow.py",
    "tests/test_pcl179_v2_complement_merge_settlement_and_p1_velocity.py",
    "tests/test_pcl180_v2_merge_parity_and_cross_date_hedged_exempt.py",
    "tests/test_pcl181_repeg_ws_tick_sync_and_precheck.py",
    "tests/test_pcl182_nfl_prp1_mkr_cap_precheck_vel_and_audit.py",
    "tests/test_pcl183_phase2_r0_dispute_v2_merge_and_wave4_shadow.py",
    "tests/test_pcl184_uma_deep_sweep_history_and_dispute_meta.py",
    "tests/test_pcl185_wave17_deribit_equiv_shadow_tracks.py",
    "tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py",
    "tests/test_pcl187_adjacent_range_boundary_and_t4c_rearm.py",
    "tests/test_pcl188_kalshi_cdf_frechet_and_spx_range.py",
    "tests/test_zero_trust_forensic_audit.py",
    "tests/test_pcl189_recorder_liveness_lp2b_and_t17c_fixes.py",
    "tests/test_pcl190_idle_parking_bucket2_anti_churn.py",
    "tests/test_pcl191_deribit_altcoin_selector_and_t2c_parity.py",
)

REMOTE_PYTEST_GATE: Tuple[str, ...] = tuple(
    rel for rel in DEPLOY_MANIFEST
    if rel.startswith("tests/test_")
    and rel not in (
        "tests/test_polymarket_live_e2e_diagnostic.py",
        "tests/test_polymarket_live_qa.py",
        "tests/test_barbell_shadow_arena.py",
        "tests/test_r0_r1_quarantine_recovery_audit.py",
    )
)
REMOTE_UNITTEST_GATE: Tuple[str, ...] = REMOTE_PYTEST_GATE

TEXT_NORM_SUFFIXES: Tuple[str, ...] = (".py", ".json", ".sh", ".ps1", ".service", ".timer", ".path", ".txt", ".md", ".patch", ".ini", ".conf", ".logrotate", ".template")

CROSS_VENUE_RUNTIME_PATHS: Tuple[str, ...] = (
    "src/polymarket_research/cross_venue_connectors.py",
    "src/polymarket_research/cross_venue_dry_run_protocol.py",
    "src/polymarket_research/cross_venue_l2_and_baskets.py",
    "src/polymarket_research/cross_venue_riskless_shadow.py",
    "src/polymarket_research/cross_venue_shadow_deployment_gates.py",
    "src/polymarket_research/cross_venue_telemetry_and_watchdog.py",
    "src/polymarket_research/cross_venue_unblock_and_certification.py",
    "src/polymarket_research/v7_xv_cross_venue_strategy_engine.py",
    "src/polymarket_research/riskless_expansion_v6_engines.py",
    "src/polymarket_research/honest_riskless_backtester.py",
    "scripts/shadow_cross_venue_riskless_probe.py",
    "scripts/deploy_cross_venue_shadow.py",
)

# Units whose multi-day certification uptime MUST NEVER be disturbed by drop-in reconciliation.
PROTECTED_UPTIME_UNITS: Tuple[str, ...] = (
    "polymarket-cross-venue-shadow.service",
)

# Units retired per Owner PCL-030 (Polymarket-only profit focus; never auto-enabled on deploy).
RETIRED_AUTO_ENABLE_SYSTEMD_UNITS: Tuple[str, ...] = (
    "polymarket-cross-venue-shadow.service",
    "polymarket-cross-venue-shadow-watchdog.service",
    "polymarket-cross-venue-shadow-watchdog.timer",
    "polymarket-directional-alpha-shadow.service",
    "polymarket-shadow-rewards-arena.service",
)

PAA_TIMER_SERVICE_UNITS: Tuple[str, ...] = (
    "polymarket-paa-6h-eval.service",
    "polymarket-paa-daily-report.service",
    "polymarket-paa-director.service",
    "polymarket-paa-hourly-opt.service",
    "polymarket-paa-monitor.service",
    "polymarket-paa-supervisor.service",
    "polymarket-paa-watchdog.service",
    "polymarket-paa-weekly-review.service",
)

_PAA_LOW_PRIO_DROPIN = (
    "# DOMINUS v9.0 2-vCPU Low-Priority PAA Timer Drop-In (reconciled by deploy_polymarket_live.py --apply)\n"
    "[Service]\n"
    "CPUAffinity=\n"
    "Nice=15\n"
    "CPUWeight=25\n"
    "IOWeight=25\n"
    "MemorySwapMax=0\n"
)

USER_SYSTEMD_TUNING_DROPINS: Dict[str, str] = {
    "polymarket-live-harvester.service": (
        "# DOMINUS v9.0 2-vCPU Priority Hierarchy Drop-In (reconciled by deploy_polymarket_live.py --apply)\n"
        "# Unpins CPUAffinity across both vCPUs and guarantees 33x-80x cgroup CPU share over background units.\n"
        "[Service]\n"
        "CPUAffinity=\n"
        "Nice=-10\n"
        "CPUWeight=2000\n"
        "IOWeight=1000\n"
        "MemoryHigh=750M\n"
        "MemoryMax=950M\n"
        "MemorySwapMax=0\n"
    ),
    "polymarket-alpha124-shadow.service": (
        "# DOMINUS v9.0 2-vCPU Subordinate Shadow Drop-In (reconciled by deploy_polymarket_live.py --apply)\n"
        "[Service]\n"
        "CPUAffinity=\n"
        "Nice=10\n"
        "CPUWeight=40\n"
        "CPUQuota=40%\n"
        "IOWeight=100\n"
        "MemoryHigh=850M\n"
        "MemoryMax=1050M\n"
        "MemorySwapMax=0\n"
    ),
    "polymarket-recorder.service": (
        "# DOMINUS v9.0 2-vCPU Consolidated Recorder Drop-In (reconciled by deploy_polymarket_live.py --apply)\n"
        "# Unpinned across both vCPUs (zero CPUAffinity=0 single-core pin).\n"
        "[Service]\n"
        "CPUAffinity=\n"
        "Nice=5\n"
        "CPUWeight=60\n"
        "IOWeight=80\n"
        "MemoryHigh=420M\n"
        "MemoryMax=512M\n"
        "MemorySwapMax=0\n"
    ),
    "polymarket-recorder-eth.service": (
        "# DOMINUS v9.0 2-vCPU Secondary ETH Recorder Drop-In (reconciled by deploy_polymarket_live.py --apply)\n"
        "# Unpinned across both vCPUs (eliminates legacy CPUAffinity=0 / CPUWeight=10000 pin).\n"
        "[Service]\n"
        "CPUAffinity=\n"
        "Nice=5\n"
        "CPUWeight=60\n"
        "IOWeight=80\n"
        "MemoryMax=512M\n"
        "MemorySwapMax=0\n"
    ),
    "polymarket-full-throttle-sweep.service": (
        "# DOMINUS v9.0 2-vCPU Low-Priority Sweep Drop-In (reconciled by deploy_polymarket_live.py --apply)\n"
        "[Service]\n"
        "CPUAffinity=\n"
        "Nice=15\n"
        "CPUWeight=25\n"
        "CPUQuota=35%\n"
        "IOWeight=25\n"
        "MemoryHigh=320M\n"
        "MemoryMax=384M\n"
        "MemorySwapMax=0\n"
        "TimeoutStartSec=840\n"
    ),
    **{u: _PAA_LOW_PRIO_DROPIN for u in PAA_TIMER_SERVICE_UNITS},
}

STALE_CPU_PIN_CLEANUP_UNITS: Tuple[str, ...] = (
    "polymarket-live-harvester.service",
    "polymarket-alpha124-shadow.service",
    "polymarket-recorder.service",
    "polymarket-recorder-eth.service",
    "polymarket-recorder-sol.service",
    "polymarket-recorder-xrp.service",
    "polymarket-full-throttle-sweep.service",
    "polymarket-exp316-shadow.service",
    "polymarket-telemetry-compactor.service",
    "polymarket-trader.service",
)


ALWAYS_SYNC_SYSTEMD_UNITS: Tuple[str, ...] = (
    "polymarket-recorder.service",
    "polymarket-alpha124-shadow.service",
    "polymarket-directional-alpha-shadow.service",
    "polymarket-live-harvester.service",
    "polymarket-exp316-shadow.service",
    "polymarket-paa-6h-eval.service",
    "polymarket-paa-6h-eval.timer",
    "polymarket-paa-daily-report.service",
    "polymarket-paa-daily-report.timer",
    "polymarket-paa-director-event.path",
    "polymarket-paa-director.service",
    "polymarket-paa-director.timer",
    "polymarket-paa-hourly-opt.service",
    "polymarket-paa-hourly-opt.timer",
    "polymarket-paa-monitor.service",
    "polymarket-paa-monitor.timer",
    "polymarket-paa-supervisor.service",
    "polymarket-paa-supervisor.timer",
    "polymarket-paa-watchdog.service",
    "polymarket-paa-watchdog.timer",
    "polymarket-paa-weekly-review.service",
    "polymarket-paa-weekly-review.timer",
    "polymarket-telemetry-compactor.service",
    "polymarket-telemetry-compactor.timer",
    "polymarket-cross-venue-shadow.service",
    "polymarket-cross-venue-shadow-watchdog.service",
    "polymarket-cross-venue-shadow-watchdog.timer",
    "polymarket-full-throttle-sweep.service",
    "polymarket-full-throttle-sweep.timer",
    "polymarket-shadow-rewards-arena.service",
    "polymarket-barbell-shadow-arena.service",
    "polymarket-shadow-auto-graduator.service",
    "polymarket-shadow-auto-graduator.timer",
)


def compute_cross_venue_code_changed(
    manifest: Tuple[str, ...],
    pre_hashes: Dict[str, object],
    local_digests: Dict[str, str],
) -> bool:
    """Returns True ONLY when actual cross-venue runtime code changed (never tests, docs, or unrelated systemd files)."""
    cv_runtime_set = set(CROSS_VENUE_RUNTIME_PATHS)
    return any(
        rel in cv_runtime_set and pre_hashes.get(rel) != local_digests.get(rel)
        for rel in manifest
    )


def should_restart_cross_venue_shadow(
    *,
    cv_changed: bool,
    cv_is_active: bool,
    unit_exists: bool,
) -> bool:
    """
    Stage G uptime invariant: NEVER restart `polymarket-cross-venue-shadow.service` unless
    its actual runtime code (`CROSS_VENUE_RUNTIME_PATHS`) changed.
    """
    return bool(cv_changed) and bool(cv_is_active) and bool(unit_exists)


BARBELL_RUNTIME_PATHS: Tuple[str, ...] = (
    "scripts/barbell_shadow_arena.py",
    "src/directional_alpha/barbell_shadow_strategies.py",
)

# Shadow-only runtime files kept outside `DEPLOY_MANIFEST` per RT-10 isolation,
# while still verified, diffed, backed up, and synced alongside `DEPLOY_MANIFEST`.
SHADOW_AUX_DEPLOY_PATHS: Tuple[str, ...] = (
    "src/directional_alpha/barbell_shadow_strategies.py",
)

ALL_DEPLOY_PATHS: Tuple[str, ...] = tuple(dict.fromkeys((*DEPLOY_MANIFEST, *SHADOW_AUX_DEPLOY_PATHS)))


def compute_barbell_code_changed(
    manifest: Tuple[str, ...],
    pre_hashes: Dict[str, object],
    local_digests: Dict[str, str],
) -> bool:
    """Returns True when barbell shadow runtime code changed."""
    bb_runtime_set = set(BARBELL_RUNTIME_PATHS)
    return any(
        rel in bb_runtime_set and pre_hashes.get(rel) != local_digests.get(rel)
        for rel in manifest
    )


def should_restart_barbell_shadow(
    *,
    barbell_changed: bool,
    changed_units: set[str] | Tuple[str, ...] | List[str],
    unit_exists: bool,
) -> bool:
    """
    Restarts `polymarket-barbell-shadow-arena.service` cleanly whenever its runtime code
    or synced unit/drop-in changed, while respecting `PROTECTED_UPTIME_UNITS` and
    `RETIRED_AUTO_ENABLE_SYSTEMD_UNITS`.
    """
    unit_name = "polymarket-barbell-shadow-arena.service"
    if unit_name in PROTECTED_UPTIME_UNITS or unit_name in RETIRED_AUTO_ENABLE_SYSTEMD_UNITS:
        return False
    return bool(unit_exists) and (bool(barbell_changed) or unit_name in set(changed_units))


_NON_LIVE_RUNTIME_PREFIXES: Tuple[str, ...] = (
    "tests/",
    "docs/",
    "paa_staging/",
    ".agents/",
    "src/directional_alpha/",
    "src/ontario_viability/",
    "ops/",
)

_NON_LIVE_RUNTIME_EXACT: frozenset[str] = frozenset({
    "pytest.ini",
    "polymarket_all_in_one.py",
    "scripts/barbell_shadow_arena.py",
    "scripts/evaluate_barbell_graduation.py",
    "scripts/shadow_rewards_arena.py",
    "scripts/evaluate_shadow_rewards_graduation.py",
    "scripts/deploy_polymarket_live.py",
    "scripts/workspace_lock.py",
    "scripts/bundle_polymarket_all_in_one.py",
    "scripts/bundle_polymarket_full_codebase.py",
    "scripts/shadow_cross_venue_riskless_probe.py",
    "scripts/deploy_cross_venue_shadow.py",
    "scripts/ontario_viability_collector.py",
    "scripts/dominus_command_center.py",
    "scripts/polymarket_scorecard_snapshot.py",
    "scripts/generate_full_throttle_dashboard.py",
    "scripts/launch_finland_browser.ps1",
    "scripts/gcp_nl_cost_and_latency_cutover.sh",
})

_HARVESTER_NON_RUNTIME_EXACT: frozenset[str] = _NON_LIVE_RUNTIME_EXACT | frozenset({
    "scripts/polymarket_daily_projections.py",
    "scripts/alpha124_status.py",
    "scripts/backtest_alpha_124.py",
})


def _compute_service_code_changed(
    manifest: Tuple[str, ...],
    pre_hashes: Dict[str, object],
    local_digests: Dict[str, str],
    *,
    non_runtime_prefixes: Tuple[str, ...],
    non_runtime_exact: frozenset[str],
    owned_systemd_prefixes: Tuple[str, ...],
) -> bool:
    """
    Fail-closed change detector: returns True unless every changed manifest path is
    strictly within the explicitly proven non-runtime set for the target service.
    """
    for rel in manifest:
        if pre_hashes.get(rel) == local_digests.get(rel):
            continue
        if rel.endswith((".md", ".txt")):
            continue
        if any(rel.startswith(pfx) for pfx in non_runtime_prefixes):
            continue
        if rel in non_runtime_exact:
            continue
        if rel.startswith("systemd/"):
            if any(rel.startswith(opfx) for opfx in owned_systemd_prefixes):
                return True
            continue
        return True
    return False


def compute_harvester_code_changed(
    manifest: Tuple[str, ...],
    pre_hashes: Dict[str, object],
    local_digests: Dict[str, str],
) -> bool:
    """Returns True unless every changed manifest path is proven outside live harvester runtime."""
    return _compute_service_code_changed(
        manifest,
        pre_hashes,
        local_digests,
        non_runtime_prefixes=_NON_LIVE_RUNTIME_PREFIXES,
        non_runtime_exact=_HARVESTER_NON_RUNTIME_EXACT,
        owned_systemd_prefixes=(
            "systemd/polymarket-live-harvester.service",
            "systemd/polymarket-live-harvester.service.d/",
        ),
    )


def compute_alpha124_code_changed(
    manifest: Tuple[str, ...],
    pre_hashes: Dict[str, object],
    local_digests: Dict[str, str],
) -> bool:
    """Returns True unless every changed manifest path is proven outside alpha-124 runtime."""
    return _compute_service_code_changed(
        manifest,
        pre_hashes,
        local_digests,
        non_runtime_prefixes=_NON_LIVE_RUNTIME_PREFIXES,
        non_runtime_exact=_NON_LIVE_RUNTIME_EXACT,
        owned_systemd_prefixes=(
            "systemd/polymarket-alpha124-shadow.service",
            "systemd/polymarket-alpha124-shadow.service.d/",
        ),
    )


def should_restart_alpha124_shadow(
    *,
    alpha124_changed: bool,
    changed_units: set[str] | Tuple[str, ...] | List[str],
    unit_exists: bool,
    force_restart: bool = False,
    is_active: bool = True,
) -> bool:
    """Restarts `polymarket-alpha124-shadow.service` only when runtime code/unit changed, inactive, or forced."""
    unit_name = "polymarket-alpha124-shadow.service"
    if not unit_exists or unit_name in RETIRED_AUTO_ENABLE_SYSTEMD_UNITS:
        return False
    return bool(force_restart) or (not bool(is_active)) or bool(alpha124_changed) or (unit_name in set(changed_units))


def should_restart_live_harvester(
    *,
    harvester_changed: bool,
    changed_units: set[str] | Tuple[str, ...] | List[str],
    force_restart: bool = False,
    is_active: bool = True,
) -> bool:
    """
    Restarts `polymarket-live-harvester.service` (or arms flat-book watcher) only when
    live harvester/config/shared runtime code or its systemd unit changed, inactive, or forced.
    """
    return (
        bool(force_restart)
        or (not bool(is_active))
        or bool(harvester_changed)
        or ("polymarket-live-harvester.service" in set(changed_units))
    )


def sync_remote_systemd_base_units(
    repo_systemd_dir: Path,
    user_sysd: Path,
    *,
    always_sync: Tuple[str, ...] = ALWAYS_SYNC_SYSTEMD_UNITS,
    cv_changed: bool = False,
    cv_is_active: bool = True,
    need_daemon_reload_fn=None,
) -> set[str]:
    """
    Syncs tracked `.service`/`.timer`/`.path` base units into `user_sysd` while strictly
    protecting `PROTECTED_UPTIME_UNITS` (`polymarket-cross-venue-shadow.service`): when
    `not cv_changed` and the protected unit is active (or already installed), never overwrite
    `u_dst` and never mark `u_name` in `changed_units`.
    """
    changed_units: set[str] = set()
    if not user_sysd.exists() or not repo_systemd_dir.exists():
        return changed_units
    always_sync_set = set(always_sync)
    protected = set(PROTECTED_UPTIME_UNITS)
    for u_src in sorted(repo_systemd_dir.iterdir()):
        if not u_src.is_file():
            continue
        u_name = u_src.name
        if not u_name.endswith((".service", ".timer", ".path")):
            continue
        u_dst = user_sysd / u_name
        try:
            if u_dst.is_symlink() and str(u_dst.resolve()) == "/dev/null":
                continue
        except OSError:
            pass
        if u_name in protected and not cv_changed and (cv_is_active or u_dst.exists()):
            continue
        if u_name in always_sync_set or u_dst.exists():
            try:
                if u_dst.is_symlink() and u_dst.resolve() == u_src.resolve():
                    continue
            except OSError:
                pass
            if u_name not in protected and need_daemon_reload_fn is not None:
                if bool(need_daemon_reload_fn(u_name)):
                    changed_units.add(u_name)
            if (not u_dst.exists()) or u_src.read_bytes() != u_dst.read_bytes():
                shutil.copy2(u_src, u_dst)
                changed_units.add(u_name)
    return changed_units


def reconcile_user_systemd_dropins(
    user_sysd: Path,
    *,
    backup_dir: Optional[Path] = None,
    tuning_dropins: Optional[Dict[str, str]] = None,
    stale_pin_units: Tuple[str, ...] = STALE_CPU_PIN_CLEANUP_UNITS,
) -> List[str]:
    """
    Reconciles user-scope `.service.d/90-v50-tuning.conf` drop-ins and removes legacy
    single-core `50-cpu-pin.conf` pins while strictly preserving `PROTECTED_UPTIME_UNITS`.
    Returns sorted list of unit names whose drop-in configuration changed.
    """
    if not user_sysd.exists():
        return []
    specs = USER_SYSTEMD_TUNING_DROPINS if tuning_dropins is None else tuning_dropins
    protected = set(PROTECTED_UPTIME_UNITS)
    reconciled: set[str] = set()

    for u_name in stale_pin_units:
        if u_name in protected:
            continue
        pin_fp = user_sysd / f"{u_name}.d" / "50-cpu-pin.conf"
        if pin_fp.exists():
            if backup_dir is not None:
                b_dst = backup_dir / f"{u_name}.d" / "50-cpu-pin.conf"
                b_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(pin_fp, b_dst)
            pin_fp.unlink()
            reconciled.add(u_name)

    for u_name, content in sorted(specs.items()):
        if u_name in protected:
            continue
        target_bytes = content.replace("\r\n", "\n").encode("utf-8")
        drop_dir = user_sysd / f"{u_name}.d"
        drop_fp = drop_dir / "90-v50-tuning.conf"
        cur_bytes = drop_fp.read_bytes().replace(b"\r\n", b"\n") if drop_fp.exists() else None
        if cur_bytes != target_bytes:
            if drop_fp.exists() and backup_dir is not None:
                b_dst = backup_dir / f"{u_name}.d" / "90-v50-tuning.conf"
                b_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(drop_fp, b_dst)
            drop_dir.mkdir(parents=True, exist_ok=True)
            drop_fp.write_bytes(target_bytes)
            reconciled.add(u_name)

    return sorted(reconciled)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_local_manifest(manifest: Tuple[str, ...] = DEPLOY_MANIFEST) -> Dict[str, str]:
    """Validates syntax/JSON/governance floors of every file in `manifest` and returns `{rel_path: sha256}`."""
    digests: Dict[str, str] = {}
    for rel in manifest:
        fp = PROJECT_ROOT / rel
        if not fp.exists():
            raise FileNotFoundError(f"Missing local manifest file: {fp}")
        raw = fp.read_bytes()
        norm_raw = raw.replace(b"\r\n", b"\n") if rel.endswith(TEXT_NORM_SUFFIXES) else raw
        if rel.endswith(".json"):
            parsed = json.loads(norm_raw.decode("utf-8"))
            if rel.endswith("polymarket_strategy_and_risk.json"):
                if not parsed.get("directional", {}).get("riskless_only_mode", False):
                    raise ValueError("Refusing deploy: directional.riskless_only_mode MUST be True in polymarket_strategy_and_risk.json")
                rc = parsed.get("risk_controller") or {}
                if float(rc.get("hard_ruin_floor_usd", 0.0) or 0.0) < 42.0 - 1e-6:
                    raise ValueError(f"Refusing deploy: hard_ruin_floor_usd {rc.get('hard_ruin_floor_usd')} < 42.0")
                if "riskless_hard_ruin_floor_usd" in rc and float(rc.get("riskless_hard_ruin_floor_usd", 0.0) or 0.0) < 30.0 - 1e-6:
                    raise ValueError(f"Refusing deploy: riskless_hard_ruin_floor_usd {rc.get('riskless_hard_ruin_floor_usd')} < 30.0")
                rb = parsed.get("riskless_boxes") or {}
                paused_rb = {str(s).strip().upper() for s in (rb.get("paused_riskless_sleeves") or []) if str(s).strip()}
                if "MKR_REWARD_LOCKED_CARRY" in paused_rb and bool(rb.get("enable_reward_locked_carry_live_bridge", False)):
                    raise ValueError("Refusing deploy: MKR_REWARD_LOCKED_CARRY paused contradicts enable_reward_locked_carry_live_bridge=True")
                if ("S2_RTDS_EXACT_TWAP_INTEGRATOR" in paused_rb or "S2_EXACT_TWAP_LOCK" in paused_rb) and bool(rb.get("enable_s2_twap_lock_live", False)):
                    raise ValueError("Refusing deploy: S2 paused contradicts enable_s2_twap_lock_live=True")
            elif rel.endswith("paa_autonomy_config.json"):
                perm = parsed.get("permissions") or {}
                if not perm.get("ontario_restriction_enforced", False) or not perm.get("proposal_only_live_promotion", False):
                    raise ValueError("Refusing deploy: PAA Zero-Trust ontario_restriction_enforced and proposal_only_live_promotion MUST remain True")
        elif rel.endswith(".py"):
            py_compile.compile(str(fp), doraise=True)
            if b"\r\n" in raw:
                raise ValueError(f"Refusing deploy: CRLF line endings detected in {rel} (must be LF)")
        elif rel.endswith(".sh") and b"\r\n" in raw:
            raise ValueError(f"Refusing deploy: CRLF line endings detected in {rel} (must be LF)")
        digests[rel] = _sha256_bytes(norm_raw)
    return digests


def _resolve_python_executable() -> str:
    """Resolve a directly runnable Python binary (handles LibreOffice Windows where sys.executable is a directory)."""
    import shutil

    p = Path(sys.executable)
    if p.is_file():
        return str(p)
    for cand in (
        p.parent / "python.exe",
        p / "bin" / "python.exe",
        p.parent / "python3",
        p.parent / "python",
    ):
        if cand.is_file():
            return str(cand)
    found = shutil.which("python") or shutil.which("python3")
    if found:
        return found
    return sys.executable


def run_local_deployed_models_qa_gate(
    test_targets: Tuple[str, ...] = LOCAL_DEPLOYED_MODELS_QA_GATE,
    *,
    timeout_sec: float = 120.0,
) -> Dict[str, object]:
    """
    Executes the Tier-0 deployed-model stdlib `unittest` suite locally (with `PYTHONDONTWRITEBYTECODE=1`
    and `PYTHONPATH=<root>;<root>/tests`) BEFORE any code is uploaded to swapless `kraken-finland`.
    Prevents untested regressions from bypassing the D-010 swapless remote-pytest skip.
    """
    import os

    existing = [t for t in test_targets if (PROJECT_ROOT / t).exists()]
    if not existing:
        return {"ran": 0, "ok": True, "targets": []}
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": f"{PROJECT_ROOT}{os.pathsep}{PROJECT_ROOT / 'tests'}",
    }
    py_exe = _resolve_python_executable()
    t0 = time.time()
    for target in existing:
        proc = subprocess.run(
            [py_exe, "-m", "unittest", target],
            cwd=str(PROJECT_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if proc.returncode != 0:
            elapsed = round(time.time() - t0, 2)
            err_tail = (proc.stderr or "").strip()[-1800:]
            out_tail = (proc.stdout or "").strip()[-600:]
            raise RuntimeError(
                f"Local Tier-0 deployed-models QA gate FAILED on {target} ({elapsed}s):\n"
                f"[stderr]\n{err_tail}\n[stdout tail]\n{out_tail}"
            )
    elapsed = round(time.time() - t0, 2)
    return {"ran": len(existing), "ok": True, "elapsed_sec": elapsed, "targets": existing}


def build_manifest_tar_gz(manifest: Tuple[str, ...] = DEPLOY_MANIFEST) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel in manifest:
            fp = PROJECT_ROOT / rel
            data = fp.read_bytes().replace(b"\r\n", b"\n") if rel.endswith(TEXT_NORM_SUFFIXES) else fp.read_bytes()
            info = tarfile.TarInfo(name=rel)
            info.size = len(data)
            info.mtime = int(fp.stat().st_mtime)
            info.mode = 0o755 if rel.startswith("scripts/") and rel.endswith((".py", ".sh")) else 0o644
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def inspect_remote_state(host: str, remote_root: str, manifest: Tuple[str, ...]) -> Dict[str, object]:
    probe_py = (
        "import hashlib, json, os, pathlib, subprocess\n"
        f"root = pathlib.Path({remote_root!r})\n"
        f"manifest = {list(manifest)!r}\n"
        f"norm_sfx = {TEXT_NORM_SUFFIXES!r}\n"
        f"dropin_specs = {USER_SYSTEMD_TUNING_DROPINS!r}\n"
        f"stale_pin_units = {list(STALE_CPU_PIN_CLEANUP_UNITS)!r}\n"
        "hashes = {}\n"
        "for rel in manifest:\n"
        "    p = root / rel\n"
        "    if p.exists():\n"
        "        b = p.read_bytes().replace(b'\\r\\n', b'\\n') if rel.endswith(norm_sfx) else p.read_bytes()\n"
        "        hashes[rel] = hashlib.sha256(b).hexdigest()\n"
        "    else:\n"
        "        hashes[rel] = None\n"
        "user_sysd = pathlib.Path.home() / '.config/systemd/user'\n"
        "dropin_drift = []\n"
        "if user_sysd.exists():\n"
        "    for u_n in stale_pin_units:\n"
        "        if (user_sysd / f'{u_n}.d' / '50-cpu-pin.conf').exists():\n"
        "            dropin_drift.append(f'{u_n}.d/50-cpu-pin.conf(STALE_PIN)')\n"
        "    for u_n, exp_txt in sorted(dropin_specs.items()):\n"
        "        dfp = user_sysd / f'{u_n}.d' / '90-v50-tuning.conf'\n"
        "        cur_b = dfp.read_bytes().replace(b'\\r\\n', b'\\n') if dfp.exists() else None\n"
        "        if cur_b != exp_txt.encode('utf-8'):\n"
        "            dropin_drift.append(f'{u_n}.d/90-v50-tuning.conf')\n"
        "env = {**os.environ, 'XDG_RUNTIME_DIR': f'/run/user/{os.getuid()}'}\n"
        "svcs = {}\n"
        "for s in ('polymarket-live-harvester.service', 'polymarket-alpha124-shadow.service', 'polymarket-directional-alpha-shadow.service', 'polymarket-barbell-shadow-arena.service', 'polymarket-recorder.service', 'polymarket-cross-venue-shadow.service', 'polymarket-full-throttle-sweep.timer'):\n"
        "    r = subprocess.run(['systemctl', '--user', 'is-active', s], env=env, capture_output=True, text=True)\n"
        "    svcs[s] = r.stdout.strip() or r.stderr.strip()\n"
        "st_p = root / 'data/polymarket/live_harvester_state.json'\n"
        "st = json.loads(st_p.read_text(encoding='utf-8')) if st_p.exists() else {}\n"
        "act = st.get('active_positions') or {}\n"
        "pend = st.get('pending_entry_intents') or {}\n"
        "print(json.dumps({'hashes': hashes, 'services': svcs, 'dropin_drift': dropin_drift, 'active_positions': len(act), "
        "'pending_maker_intents': sum(1 for v in pend.values() if isinstance(v, dict) and v.get('live_maker_anchor_inflight')), "
        "'pending_other_intents': sum(1 for v in pend.values() if isinstance(v, dict) and not v.get('live_maker_anchor_inflight')), "
        "'live_bankroll': st.get('live_bankroll'), 'risk_halt': st.get('risk_halt')}))\n"
    )
    proc = subprocess.run(
        ["ssh", host, f"{remote_root}/venv/bin/python -"],
        input=probe_py,
        capture_output=True,
        text=True,
        timeout=25,
        check=True,
    )
    return json.loads(proc.stdout.strip().splitlines()[-1])


def run_check(host: str, remote_root: str) -> int:
    deploy_paths = ALL_DEPLOY_PATHS
    print("[1/2] Validating local syntax, JSON governance, and zero-loss guardrails...")
    verify_local_manifest(deploy_paths)
    norm_local: Dict[str, str] = {}
    for rel in deploy_paths:
        fp = PROJECT_ROOT / rel
        b = fp.read_bytes().replace(b"\r\n", b"\n") if rel.endswith(TEXT_NORM_SUFFIXES) else fp.read_bytes()
        norm_local[rel] = _sha256_bytes(b)
    print(f"      OK ({len(deploy_paths)} manifest+shadow files validated).")

    print(f"[2/2] Inspecting remote state on {host}:{remote_root} (read-only)...")
    rem = inspect_remote_state(host, remote_root, deploy_paths)
    rem_hashes = rem.get("hashes") or {}
    changed: List[str] = [rel for rel in deploy_paths if rem_hashes.get(rel) != norm_local[rel]]
    dropin_drift = list(rem.get("dropin_drift") or [])

    print(f"      Services: {rem.get('services')}")
    print(
        f"      Harvester: bankroll=${rem.get('live_bankroll')} | risk_halt={rem.get('risk_halt')} | "
        f"active_positions={rem.get('active_positions')} | maker_intents={rem.get('pending_maker_intents')}"
    )
    if dropin_drift:
        print(f"      User systemd drop-ins to reconcile ({len(dropin_drift)}): {', '.join(dropin_drift[:8])}{' ...' if len(dropin_drift) > 8 else ''}")
    print(f"      Changed/new files to deploy ({len(changed)}/{len(deploy_paths)}):")
    for rel in changed:
        tag = "NEW" if rem_hashes.get(rel) is None else "MODIFIED"
        print(f"        - [{tag}] {rel}")
    if not changed and not dropin_drift:
        print("        (Remote production tree and user systemd drop-ins match local manifest 100%.)")
    return 0


def summarize_harvester_restart_hygiene(
    pre_state: Dict[str, object],
    post_state: Dict[str, object],
) -> Dict[str, object]:
    """
    Gate 7 post-restart verification helper:
      1. Confirms all pre-restart open `GTRN_*` / `GRADUATED_TOURNAMENT` positions re-hydrated
         (or cleanly moved to `closed_positions` if settled during restart).
      2. Confirms resting Early-TP `SELL` (`exit_order_id`) orders on open `GTRN_*` positions
         were preserved rather than stripped.
      3. Confirms zero pre-restart `GTRN_Q_*` BUY `(intent_id, order_id)` pairs remained orphaned
         across the graceful shutdown boundary.
    """
    pre_act = pre_state.get("active_positions") if isinstance(pre_state.get("active_positions"), dict) else {}
    post_act = post_state.get("active_positions") if isinstance(post_state.get("active_positions"), dict) else {}
    post_closed_raw = post_state.get("closed_positions") if isinstance(post_state.get("closed_positions"), list) else []
    post_closed_ids = {
        str(rec.get("trade_id") or "").strip()
        for rec in post_closed_raw
        if isinstance(rec, dict) and str(rec.get("trade_id") or "").strip()
    }

    def _is_gtrn_pos(k: object, v: object) -> bool:
        if str(k).startswith("GTRN_"):
            return True
        return isinstance(v, dict) and str(v.get("box_type") or "").strip().upper() == "GRADUATED_TOURNAMENT"

    pre_gtrn = {str(k): v for k, v in pre_act.items() if _is_gtrn_pos(k, v)}
    post_gtrn = {str(k): v for k, v in post_act.items() if _is_gtrn_pos(k, v)}

    missing_gtrn_ids = sorted(set(pre_gtrn.keys()) - set(post_gtrn.keys()) - post_closed_ids)

    pre_exit_oids = {
        k: str(v.get("exit_order_id") or "").strip()
        for k, v in pre_gtrn.items()
        if isinstance(v, dict) and str(v.get("exit_order_id") or "").strip()
    }
    post_exit_oids = {
        k: str(v.get("exit_order_id") or "").strip()
        for k, v in post_gtrn.items()
        if isinstance(v, dict) and str(v.get("exit_order_id") or "").strip()
    }
    missing_exit_oids = sorted(
        f"{k}:{oid}"
        for k, oid in pre_exit_oids.items()
        if k in post_gtrn and not post_exit_oids.get(k)
    )

    def _gtrn_q_pairs(st_obj: Dict[str, object]) -> set[tuple[str, str]]:
        pend = st_obj.get("pending_entry_intents") if isinstance(st_obj.get("pending_entry_intents"), dict) else {}
        out: set[tuple[str, str]] = set()
        for pk, pv in pend.items():
            if not isinstance(pv, dict):
                continue
            if str(pk).startswith("GTRN_Q_") or (
                str(pv.get("box_type") or "").strip().upper() == "GRADUATED_TOURNAMENT"
                and bool(pv.get("graduated_quote_inflight"))
            ):
                oid = str(pv.get("order_id") or "").strip()
                if oid:
                    out.add((str(pk), oid))
        return out

    pre_q_pairs = _gtrn_q_pairs(pre_state)
    post_q_pairs = _gtrn_q_pairs(post_state)
    orphaned_pre_restart_gtrn_q = sorted(f"{k}:{oid}" for k, oid in (pre_q_pairs & post_q_pairs))

    ok = (not missing_gtrn_ids) and (not missing_exit_oids) and (not orphaned_pre_restart_gtrn_q)
    return {
        "ok": ok,
        "pre_gtrn_count": len(pre_gtrn),
        "post_gtrn_count": len(post_gtrn),
        "missing_gtrn_ids": missing_gtrn_ids,
        "pre_exit_order_count": len(pre_exit_oids),
        "post_exit_order_count": len(post_exit_oids),
        "missing_exit_oids": missing_exit_oids,
        "pre_gtrn_q_count": len(pre_q_pairs),
        "post_gtrn_q_count": len(post_q_pairs),
        "orphaned_pre_restart_gtrn_q": orphaned_pre_restart_gtrn_q,
    }


def run_apply(
    host: str,
    remote_root: str,
    *,
    force_restart: bool = False,
    skip_remote_pytest: bool = False,
    skip_local_qa: bool = False,
    lock_wait_sec: float = 300.0,
    lock_owner: str = "deploy_polymarket_live",
) -> int:
    try:
        from scripts.workspace_lock import workspace_deploy_lock
    except ModuleNotFoundError:
        from workspace_lock import workspace_deploy_lock  # type: ignore[no-redef]

    with workspace_deploy_lock(
        owner=lock_owner,
        reason=f"deploy --apply to {host}:{remote_root}",
        wait_sec=float(lock_wait_sec),
    ):
        return _run_apply_unlocked(
            host,
            remote_root,
            force_restart=force_restart,
            skip_remote_pytest=skip_remote_pytest,
            skip_local_qa=skip_local_qa,
        )


def _run_apply_unlocked(
    host: str,
    remote_root: str,
    *,
    force_restart: bool = False,
    skip_remote_pytest: bool = False,
    skip_local_qa: bool = False,
) -> int:
    deploy_paths = ALL_DEPLOY_PATHS
    local_digests = verify_local_manifest(deploy_paths)
    if not skip_local_qa:
        print(f"[0/4] Running mandatory local Tier-0 deployed-models QA gate ({len(LOCAL_DEPLOYED_MODELS_QA_GATE)} suites)...")
        qa_res = run_local_deployed_models_qa_gate(LOCAL_DEPLOYED_MODELS_QA_GATE)
        print(f"      LOCAL_QA_GATE_OK ({qa_res.get('ran')} suites passed in {qa_res.get('elapsed_sec')}s).")
    pre_rem = inspect_remote_state(host, remote_root, deploy_paths)
    pre_hashes = pre_rem.get("hashes") or {}
    _cv_runtime_markers = ("cross_venue_", "v7_xv_")
    cv_code_changed = (
        compute_cross_venue_code_changed(deploy_paths, pre_hashes, local_digests)
        if _cv_runtime_markers
        else False
    )
    rec_code_changed = (
        pre_hashes.get("src/polymarket_research/polymarket_terminal_recorder.py")
        != local_digests.get("src/polymarket_research/polymarket_terminal_recorder.py")
    )
    da_code_changed = any(
        rel.startswith(("src/directional_alpha/", "scripts/directional_alpha/"))
        and pre_hashes.get(rel) != local_digests.get(rel)
        for rel in deploy_paths
    )
    barbell_code_changed = compute_barbell_code_changed(deploy_paths, pre_hashes, local_digests)
    harvester_code_changed = compute_harvester_code_changed(deploy_paths, pre_hashes, local_digests)
    alpha124_code_changed = compute_alpha124_code_changed(deploy_paths, pre_hashes, local_digests)
    tar_bytes = build_manifest_tar_gz(deploy_paths)
    ts_tag = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    deploy_release_tag = f"v50_deploy_{ts_tag}"
    # Disk-backed staging directory (never /tmp tmpfs RAM on the 3.8 GiB VM!)
    stage_dir = f"{remote_root}/.deploy_stage_{ts_tag}"
    backup_tar = f"{remote_root}/backups/polymarket_predeploy_{ts_tag}.tar.gz"

    print(f"[1/4] Uploading {len(tar_bytes):,} B staged bundle to {host}:{stage_dir} (disk-backed) and running swap-aware gate...")
    stage_cmd = (
        f"set -e; trap 'rm -rf {stage_dir}' EXIT; mkdir -p {stage_dir}/systemd {stage_dir}/docs; "
        f"cp -r {remote_root}/src {remote_root}/config {remote_root}/tests {remote_root}/scripts {stage_dir}/; "
        f"if [ -d {remote_root}/docs ]; then cp -r {remote_root}/docs/* {stage_dir}/docs/ 2>/dev/null || true; fi; "
        f"if [ -d {remote_root}/systemd ]; then cp -r {remote_root}/systemd/* {stage_dir}/systemd/ 2>/dev/null || true; fi; "
        f"find {stage_dir} -name '__pycache__' -exec rm -rf {{}} + 2>/dev/null || true; "
        f"tar -xzf - -C {stage_dir}; "
        f"cd {stage_dir} && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH={stage_dir} {remote_root}/venv/bin/python -c "
        + shlex.quote(
            "import json, os, pathlib, py_compile, sys\n"
            f"skip_pt = {bool(skip_remote_pytest)!r}\n"
            "swap_kb = 0\n"
            "mem_kb = 8_388_608\n"
            "try:\n"
            "    for _ln in pathlib.Path('/proc/meminfo').read_text().splitlines():\n"
            "        if _ln.startswith('SwapTotal:'):\n"
            "            swap_kb = int(_ln.split()[1])\n"
            "        elif _ln.startswith('MemTotal:'):\n"
            "            mem_kb = int(_ln.split()[1])\n"
            "except Exception:\n"
            "    swap_kb = 0\n"
            "if skip_pt or swap_kb == 0 or mem_kb <= 4_718_592:\n"
            f"    st_root = pathlib.Path({stage_dir!r})\n"
            "    sys.path.insert(0, str(st_root))\n"
            "    from scripts.deploy_polymarket_live import ALL_DEPLOY_PATHS as _dm\n"
            "    for _rel in _dm:\n"
            "        _fp = st_root / _rel\n"
            "        if _rel.endswith('.py'):\n"
            "            py_compile.compile(str(_fp), doraise=True)\n"
            "        elif _rel.endswith('.json'):\n"
            "            json.loads(_fp.read_text(encoding='utf-8'))\n"
            "    _sc = json.loads((st_root / 'config/polymarket_strategy_and_risk.json').read_text(encoding='utf-8'))\n"
            "    assert bool((_sc.get('directional') or {}).get('riskless_only_mode')), 'riskless_only_mode must be True'\n"
            "    import subprocess as _sp_rc\n"
            "    _rc_p = _sp_rc.run([sys.executable, str(st_root / 'scripts/verify_prod_runtime_contracts.py')], cwd=str(st_root), env={**os.environ, 'PYTHONPATH': str(st_root), 'PYTHONDONTWRITEBYTECODE': '1'}, capture_output=True, text=True, timeout=30)\n"
            "    if _rc_p.returncode != 0:\n"
            "        raise RuntimeError(f'PROD_RUNTIME_CONTRACTS_FAILED: {_rc_p.stdout}\\n{_rc_p.stderr}')\n"
            "    print((_rc_p.stdout or '').strip())\n"
            "    print(f'SWAPLESS_SAFE_STAGE_GATE_OK: verified {len(_dm)} files + Tier-1 prod contracts (<50 MiB RSS, SwapTotal=0)')\n"
            "    raise SystemExit(0)\n"
            "sys.meta_path[:] = [f for f in sys.meta_path if 'editable' not in type(f).__name__.lower()]\n"
            f"sys.path[:] = [p for p in sys.path if os.path.normpath(p) != os.path.normpath({remote_root!r})]\n"
            f"sys.path.insert(0, {stage_dir!r})\n"
            "import subprocess as _sp_ut\n"
            f"_ut_p = _sp_ut.run([sys.executable, '-m', 'unittest', {', '.join(repr(t) for t in REMOTE_PYTEST_GATE)}], cwd={stage_dir!r}, env={{**os.environ, 'PYTHONPATH': f'{stage_dir}:{stage_dir}/tests', 'PYTHONDONTWRITEBYTECODE': '1'}})\n"
            "raise SystemExit(_ut_p.returncode)\n"
        )
    )
    subprocess.run(["ssh", host, stage_cmd], input=tar_bytes, timeout=600, check=True)

    print(f"[2/4] Creating atomic rollback backup at {host}:{backup_tar}...")
    import base64 as _b64_dm, zlib as _zlib_dm
    _dm_z_b64 = _b64_dm.b64encode(_zlib_dm.compress("\n".join(deploy_paths).encode("utf-8"))).decode("ascii")
    install_cmd = (
        f"set -e; mkdir -p {remote_root}/backups; "
        f"cd {remote_root} && "
        f"python3 -c \"import base64,zlib; print(zlib.decompress(base64.b64decode('{_dm_z_b64}')).decode())\" "
        f"| tar -czf {backup_tar} --ignore-failed-read -T -; "
        f"test -s {backup_tar} && tar -tzf {backup_tar} >/dev/null; "
        f"tar -xzf - -C {remote_root}"
    )
    subprocess.run(["ssh", host, install_cmd], input=tar_bytes, timeout=60, check=True)

    print("[3/4] Syncing systemd user units/drop-ins/timers, restarting recorder/shadow, & checking Harvester restart safety...")
    dropin_backup_dir = f"{remote_root}/backups/systemd_user_dropins_{ts_tag}"
    restart_py = (
        "import json, os, pathlib, shutil, subprocess, sys, time\n"
        f"root = pathlib.Path({remote_root!r})\n"
        "sys.path.insert(0, str(root))\n"
        "from scripts.deploy_polymarket_live import (\n"
        "    ALWAYS_SYNC_SYSTEMD_UNITS,\n"
        "    RETIRED_AUTO_ENABLE_SYSTEMD_UNITS,\n"
        "    reconcile_user_systemd_dropins,\n"
        "    should_restart_alpha124_shadow,\n"
        "    should_restart_barbell_shadow,\n"
        "    should_restart_cross_venue_shadow,\n"
        "    should_restart_live_harvester,\n"
        "    summarize_harvester_restart_hygiene,\n"
        "    sync_remote_systemd_base_units,\n"
        ")\n"
        f"force = {bool(force_restart)!r}\n"
        f"rec_changed = {bool(rec_code_changed)!r}\n"
        f"cv_changed = {bool(cv_code_changed)!r}\n"
        f"barbell_changed = {bool(barbell_code_changed)!r}\n"
        f"harvester_changed = {bool(harvester_code_changed)!r}\n"
        f"alpha124_changed = {bool(alpha124_code_changed)!r}\n"
        "env = {**os.environ, 'XDG_RUNTIME_DIR': f'/run/user/{os.getuid()}'}\n"
        "user_sysd = pathlib.Path.home() / '.config/systemd/user'\n"
        "r_cv = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-cross-venue-shadow.service'], env=env, capture_output=True, text=True)\n"
        "cv_is_active = (r_cv.stdout.strip() == 'active')\n"
        "changed_units = set()\n"
        "reconciled_dropins = []\n"
        "always_sync = set(ALWAYS_SYNC_SYSTEMD_UNITS)\n"
        "def _check_nd(u_n: str) -> bool:\n"
        "    r_nd = subprocess.run(['systemctl', '--user', 'show', '-p', 'NeedDaemonReload', '--value', u_n], env=env, capture_output=True, text=True)\n"
        "    return r_nd.stdout.strip() == 'yes'\n"
        "if user_sysd.exists():\n"
        "    changed_units = sync_remote_systemd_base_units(\n"
        "        root / 'systemd',\n"
        "        user_sysd,\n"
        "        always_sync=ALWAYS_SYNC_SYSTEMD_UNITS,\n"
        "        cv_changed=cv_changed,\n"
        "        cv_is_active=cv_is_active,\n"
        "        need_daemon_reload_fn=_check_nd,\n"
        "    )\n"
        f"    reconciled_dropins = reconcile_user_systemd_dropins(user_sysd, backup_dir=pathlib.Path({dropin_backup_dir!r}))\n"
        "    changed_units.update(reconciled_dropins)\n"
        "    subprocess.run(['systemctl', '--user', 'daemon-reload'], env=env, check=True)\n"
        "    _paa_master_stop = (root / 'data/polymarket/paa/PAA_MASTER_STOP').exists() or (root / 'PAA_MASTER_STOP').exists()\n"
        "    retired_auto = set(RETIRED_AUTO_ENABLE_SYSTEMD_UNITS)\n"
        "    if not _paa_master_stop:\n"
        "        for t_name in sorted(x for x in always_sync if x.endswith(('.timer', '.path')) and x not in retired_auto):\n"
        "            if not (user_sysd / t_name).exists():\n"
        "                continue\n"
        "            r_sh = subprocess.run(['systemctl', '--user', 'show', '-p', 'ActiveState,SubState', '--value', t_name], env=env, capture_output=True, text=True)\n"
        "            pts = [x.strip() for x in r_sh.stdout.splitlines() if x.strip()]\n"
        "            a_st = pts[0] if len(pts) >= 1 else ''\n"
        "            s_st = pts[1] if len(pts) >= 2 else ''\n"
        "            if a_st != 'active':\n"
        "                subprocess.run(['systemctl', '--user', 'enable', '--now', t_name], env=env, check=False)\n"
        "            elif t_name in changed_units or (t_name.endswith('.timer') and s_st == 'elapsed'):\n"
        "                subprocess.run(['systemctl', '--user', 'restart', t_name], env=env, check=False)\n"
        "    if rec_changed or 'polymarket-recorder.service' in changed_units:\n"
        "        subprocess.run(['systemctl', '--user', 'restart', 'polymarket-recorder.service'], env=env, check=True)\n"
        "    if 'polymarket-exp316-shadow.service' in changed_units:\n"
        "        r_exp = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-exp316-shadow.service'], env=env, capture_output=True, text=True)\n"
        "        if r_exp.stdout.strip() == 'active':\n"
        "            subprocess.run(['systemctl', '--user', 'restart', 'polymarket-exp316-shadow.service'], env=env, check=True)\n"
        "if should_restart_cross_venue_shadow(\n"
        "    cv_changed=cv_changed,\n"
        "    cv_is_active=cv_is_active,\n"
        "    unit_exists=(user_sysd / 'polymarket-cross-venue-shadow.service').exists(),\n"
        "):\n"
        "    subprocess.run(['systemctl', '--user', 'restart', 'polymarket-cross-venue-shadow.service'], env=env, check=True)\n"
        "r_da = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-directional-alpha-shadow.service'], env=env, capture_output=True, text=True)\n"
        f"da_changed = {bool(da_code_changed)!r}\n"
        "if (da_changed and r_da.stdout.strip() == 'active') or 'polymarket-directional-alpha-shadow.service' in changed_units:\n"
        "    if (user_sysd / 'polymarket-directional-alpha-shadow.service').exists():\n"
        "        subprocess.run(['systemctl', '--user', 'restart', 'polymarket-directional-alpha-shadow.service'], env=env, check=True)\n"
        "if should_restart_barbell_shadow(\n"
        "    barbell_changed=barbell_changed,\n"
        "    changed_units=changed_units,\n"
        "    unit_exists=(user_sysd / 'polymarket-barbell-shadow-arena.service').exists(),\n"
        "):\n"
        "    subprocess.run(['systemctl', '--user', 'restart', 'polymarket-barbell-shadow-arena.service'], env=env, check=True)\n"
        "_kill_switch_on = (root / 'data/polymarket/KILL_SWITCH').exists() or (root / 'KILL_SWITCH').exists()\n"
        "s1_pre = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-alpha124-shadow.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "alpha124_restarted = False\n"
        "if (not _kill_switch_on) and should_restart_alpha124_shadow(\n"
        "    alpha124_changed=alpha124_changed,\n"
        "    changed_units=changed_units,\n"
        "    unit_exists=(user_sysd / 'polymarket-alpha124-shadow.service').exists(),\n"
        "    force_restart=force,\n"
        "    is_active=(s1_pre == 'active'),\n"
        "):\n"
        "    subprocess.run(['systemctl', '--user', 'restart', 'polymarket-alpha124-shadow.service'], env=env, check=True)\n"
        "    alpha124_restarted = True\n"
        "st_p = root / 'data/polymarket/live_harvester_state.json'\n"
        "st = json.loads(st_p.read_text(encoding='utf-8')) if st_p.exists() else {}\n"
        "act = st.get('active_positions') or {}\n"
        "from scripts.paa_flat_harvester_redeploy_once import _safe_to_restart\n"
        "restart_hygiene = None\n"
        "s2_pre = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-live-harvester.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "if _kill_switch_on:\n"
        "    mode = 'SKIPPED_KILL_SWITCH_ACTIVE'\n"
        "elif not should_restart_live_harvester(\n"
        "    harvester_changed=harvester_changed,\n"
        "    changed_units=changed_units,\n"
        "    force_restart=force,\n"
        "    is_active=(s2_pre == 'active'),\n"
        "):\n"
        "    mode = 'SKIPPED_NO_HARVESTER_CODE_CHANGE'\n"
        "elif force or (s2_pre != 'active') or _safe_to_restart(st):\n"
        "    subprocess.run(['systemctl', '--user', 'restart', 'polymarket-live-harvester.service'], env=env, check=True)\n"
        "    time.sleep(3.5)\n"
        "    post_st = json.loads(st_p.read_text(encoding='utf-8')) if st_p.exists() else {}\n"
        "    restart_hygiene = summarize_harvester_restart_hygiene(st, post_st)\n"
        "    if not restart_hygiene.get('ok'):\n"
        "        raise RuntimeError(f'Post-restart GTRN hygiene failed: {restart_hygiene}')\n"
        "    mode = 'RESTARTED_IMMEDIATELY'\n"
        "else:\n"
        f"    subprocess.Popen([str(root / 'venv/bin/python'), str(root / 'scripts/paa_flat_harvester_redeploy_once.py'), {deploy_release_tag!r}], "
        "env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)\n"
        "    mode = f'ARMED_FLAT_BOOK_WATCHER(active_positions={len(act)})'\n"
        "s1 = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-alpha124-shadow.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "s2 = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-live-harvester.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "if mode in ('RESTARTED_IMMEDIATELY', 'SKIPPED_NO_HARVESTER_CODE_CHANGE') and s2 != 'active':\n"
        "    raise RuntimeError(f'polymarket-live-harvester.service not active post-restart: {s2}')\n"
        "s3 = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-recorder.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "s4 = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-cross-venue-shadow.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "s5 = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-full-throttle-sweep.timer'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "s6 = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-directional-alpha-shadow.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "s7 = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-barbell-shadow-arena.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "print(json.dumps({'harvester_deploy_mode': mode, 'harvester_code_changed': harvester_changed, 'alpha124_code_changed': alpha124_changed, 'alpha124_restarted': alpha124_restarted, 'alpha124_shadow': s1, 'live_harvester': s2, 'recorder': s3, 'cross_venue_shadow': s4, 'full_throttle_timer': s5, 'directional_alpha_shadow': s6, 'barbell_shadow_arena': s7, 'changed_units': sorted(changed_units), 'reconciled_dropins': reconciled_dropins, 'harvester_restart_hygiene': restart_hygiene, 'backup': "
        f"{backup_tar!r}"
        "}))\n"
    )
    res = subprocess.run(
        ["ssh", host, f"{remote_root}/venv/bin/python -"],
        input=restart_py,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    print(f"[4/4] Deploy complete: {res.stdout.strip()}")
    return 0


def run_rollback(
    host: str,
    remote_root: str,
    *,
    backup_tar: str,
    force_restart: bool = False,
) -> int:
    """
    Gate 7 atomic rollback from a remote `backups/polymarket_predeploy_*.tar.gz` archive.
    Verifies archive readability, restores files, executes Tier-1 `verify_prod_runtime_contracts.py`,
    reloads systemd user units, and restarts harvester safely with GTRN hygiene verification.
    """
    b_path = str(backup_tar or "").strip()
    if not b_path or not b_path.endswith(".tar.gz"):
        raise ValueError(f"Invalid rollback backup tarball path: {backup_tar!r}")
    q_tar = shlex.quote(b_path if b_path.startswith("/") else f"{remote_root}/{b_path}")
    print(f"[1/3] Verifying & restoring rollback tarball {q_tar} on {host}:{remote_root}...")
    restore_cmd = (
        f"set -e; cd {shlex.quote(remote_root)} && "
        f"test -s {q_tar} && tar -tzf {q_tar} >/dev/null && "
        f"tar -xzf {q_tar} -C {shlex.quote(remote_root)} && "
        f"PYTHONDONTWRITEBYTECODE=1 {shlex.quote(remote_root)}/venv/bin/python scripts/verify_prod_runtime_contracts.py"
    )
    chk = subprocess.run(["ssh", host, restore_cmd], capture_output=True, text=True, timeout=60, check=True)
    print(f"      {(chk.stdout or '').strip()}")

    print("[2/3] Reloading systemd user units & safely restarting services...")
    rb_py = (
        "import json, os, pathlib, subprocess, sys, time\n"
        f"root = pathlib.Path({remote_root!r})\n"
        "sys.path.insert(0, str(root))\n"
        "from scripts.deploy_polymarket_live import (\n"
        "    ALWAYS_SYNC_SYSTEMD_UNITS,\n"
        "    reconcile_user_systemd_dropins,\n"
        "    summarize_harvester_restart_hygiene,\n"
        "    sync_remote_systemd_base_units,\n"
        ")\n"
        "from scripts.paa_flat_harvester_redeploy_once import _safe_to_restart\n"
        f"force = {bool(force_restart)!r}\n"
        "env = {**os.environ, 'XDG_RUNTIME_DIR': f'/run/user/{os.getuid()}'}\n"
        "user_sysd = pathlib.Path.home() / '.config/systemd/user'\n"
        "if user_sysd.exists():\n"
        "    sync_remote_systemd_base_units(root / 'systemd', user_sysd, always_sync=ALWAYS_SYNC_SYSTEMD_UNITS)\n"
        "    reconcile_user_systemd_dropins(user_sysd)\n"
        "    subprocess.run(['systemctl', '--user', 'daemon-reload'], env=env, check=True)\n"
        "subprocess.run(['systemctl', '--user', 'restart', 'polymarket-alpha124-shadow.service'], env=env, check=True)\n"
        "st_p = root / 'data/polymarket/live_harvester_state.json'\n"
        "st = json.loads(st_p.read_text(encoding='utf-8')) if st_p.exists() else {}\n"
        "hygiene = None\n"
        "_kill_switch_on = (root / 'data/polymarket/KILL_SWITCH').exists() or (root / 'KILL_SWITCH').exists()\n"
        "if _kill_switch_on:\n"
        "    mode = 'SKIPPED_KILL_SWITCH_ACTIVE'\n"
        "elif force or _safe_to_restart(st):\n"
        "    subprocess.run(['systemctl', '--user', 'restart', 'polymarket-live-harvester.service'], env=env, check=True)\n"
        "    time.sleep(3.5)\n"
        "    post_st = json.loads(st_p.read_text(encoding='utf-8')) if st_p.exists() else {}\n"
        "    hygiene = summarize_harvester_restart_hygiene(st, post_st)\n"
        "    mode = 'RESTARTED_IMMEDIATELY'\n"
        "else:\n"
        "    subprocess.Popen([str(root / 'venv/bin/python'), str(root / 'scripts/paa_flat_harvester_redeploy_once.py'), 'rollback'], "
        "env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)\n"
        "    mode = 'ARMED_FLAT_BOOK_WATCHER'\n"
        "s2 = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-live-harvester.service'], env=env, capture_output=True, text=True).stdout.strip()\n"
        "print(json.dumps({'rollback_mode': mode, 'live_harvester': s2, 'harvester_restart_hygiene': hygiene}))\n"
    )
    rb_res = subprocess.run(["ssh", host, f"{remote_root}/venv/bin/python -"], input=rb_py, capture_output=True, text=True, timeout=60, check=True)
    print(f"[3/3] Rollback complete: {rb_res.stdout.strip()}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Safe atomic deployer for Dominus Polymarket production services.")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--check", "--dry-run", dest="check", action="store_true", help="Read-only preflight validation and remote SHA-256 diff (default).")
    grp.add_argument("--apply", action="store_true", help="Stage, swap-aware gate, backup, install, and gracefully reload services.")
    grp.add_argument("--rollback", metavar="REMOTE_BACKUP_TAR", help="Restore a verified backups/polymarket_predeploy_*.tar.gz archive on the remote host.")
    ap.add_argument("--host", default=DEFAULT_REMOTE_HOST, help="SSH host alias (default: kraken-finland).")
    ap.add_argument("--remote-root", default=DEFAULT_REMOTE_ROOT, help="Remote pipeline directory.")
    ap.add_argument("--force-restart", action="store_true", help="Restart live harvester immediately even if positions are open.")
    ap.add_argument("--skip-remote-pytest", action="store_true", help="Force lightweight syntax/JSON stage gate instead of remote pytest.")
    ap.add_argument("--skip-local-qa", action="store_true", help="Skip local Tier-0 deployed-models unittest gate (emergency rollback only).")
    ap.add_argument("--lock-wait-sec", type=float, default=300.0, help="Seconds to wait for ops/autonomy/state/workspace_deploy.lock before failing (default: 300).")
    ap.add_argument("--lock-owner", default="deploy_polymarket_live", help="Logical owner label written into workspace_deploy.lock.")
    args = ap.parse_args()

    if args.rollback:
        return run_rollback(
            args.host,
            args.remote_root,
            backup_tar=args.rollback,
            force_restart=args.force_restart,
        )
    if args.apply:
        return run_apply(
            args.host,
            args.remote_root,
            force_restart=args.force_restart,
            skip_remote_pytest=args.skip_remote_pytest,
            skip_local_qa=args.skip_local_qa,
            lock_wait_sec=args.lock_wait_sec,
            lock_owner=args.lock_owner,
        )
    return run_check(args.host, args.remote_root)


if __name__ == "__main__":
    raise SystemExit(main())
