#!/usr/bin/env python3
"""
bundle_polymarket_full_codebase.py
==================================
Generates the complete, UN-TRUNCATED (full docstrings, mathematical formulas, comments,
systemd units, risk config, live v3.9.3 stack, Alpha-124 11-sleeve ecosystem, WFO/backtesters,
live daily projections engine, and unit test suites) Polymarket codebase review bundles:

  1. `polymarket_full_codebase_v4.py` & `polymarket_full_codebase_v4.txt`
     -> Complete 100% un-stripped single-file master codebase with exact 1-based TOC (unrestricted file size per D-016).
  2. `polymarket_alpha124_all_in_one.py` & `polymarket_alpha124_all_in_one.txt`
     -> Companion bundle of the Alpha-124 11-Sleeve Expansion + Live Projections + Tests
        (pairs with `polymarket_all_in_one.txt`, unrestricted file size per D-016).
"""

from __future__ import annotations

import ast
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(PIPELINE_ROOT))
from scripts.bundle_polymarket_all_in_one import transform_module

FULL_OUTPUT_PY = PIPELINE_ROOT / "polymarket_full_codebase_v4.py"
FULL_OUTPUT_TXT = PIPELINE_ROOT / "polymarket_full_codebase_v4.txt"

ALPHA124_OUTPUT_PY = PIPELINE_ROOT / "polymarket_alpha124_all_in_one.py"
ALPHA124_OUTPUT_TXT = PIPELINE_ROOT / "polymarket_alpha124_all_in_one.txt"

CORE_V393_MODULES: List[Tuple[str, str]] = [
    # 1. CENTRALIZED RISK & GOVERNANCE CONFIGS + ALL PRODUCTION/SHADOW SYSTEMD UNITS
    ("config/polymarket_risk_config.json", "Centralized Risk & Sizing Limits ($12 min, 15% dynamic, $110 slot-2 gate)"),
    ("config/polymarket_strategy_and_risk.json", "v5.3 Unified Hot-Reloadable Strategy, Routing & Dual-Budget Governance Config"),
    ("systemd/polymarket-live-harvester.service", "Live Harvester v5.3 systemd Unit"),
    ("systemd/polymarket-alpha124-shadow.service", "Alpha-124 Multi-Sleeve Unified Shadow Daemon systemd Unit"),
    ("systemd/polymarket-recorder.service", "Consolidated uvloop BTC+ETH+SOL+XAU Terminal Recorder systemd Unit"),
    ("systemd/polymarket-recorder-eth.service", "ETH Dual-Feed / Chainlink-TWAP Terminal Recorder systemd Unit"),
    ("systemd/polymarket-recorder-sol.service", "SOL Dual-Feed / Chainlink-TWAP Terminal Recorder systemd Unit"),
    ("systemd/polymarket-recorder-xrp.service", "XRP Dual-Feed / Chainlink-TWAP Terminal Recorder systemd Unit"),
    ("systemd/polymarket-trader.service", "Forward Paper Trader systemd Unit"),
    ("systemd/polymarket-exp316-shadow.service", "EXP-316 Macro Strike Convergence Shadow systemd Unit"),

    # 2. CORE v5.3 LIVE GOVERNANCE, EXECUTION, HARVESTING & STREAMING STACK
    ("src/polymarket_research/holistic_strategy_governance.py", "v5.3 HotReloadConfigManager, ev_terminal_twap_t5 Exit Supervisor & Velocity/Kelly Engine"),
    ("src/polymarket_research/polymarket_live_harvester.py", "v5.3 Live Harvester: Authoritative Chainlink Open, Dual-Budget Risk, Phase-4 Book Walk, Unified Exit Supervisor"),
    ("src/polymarket_research/polymarket_live_executor.py", "CLOB L2 + R01 Multi-Wallet (EOA/PolyProxy/GnosisSafe/DepositWallet sig_type=3) + NegRiskAdapter Redeemer"),
    ("src/polymarket_research/riskless_machine_gun_engine.py", "v5.5.0 Riskless Machine-Gun Engine (Relayer V2 Batch Merge, Verified m=1 Convert, Multi-Leg & Overround)"),
    ("src/polymarket_research/riskless_protocol_v2_expansion.py", "v5.5.0 Protocol V2 & Zero-Loss Frontier Expansion (NR_M1 Dead-Seed, RT_MONO1 Scalar Ladders, Velocity Scorer)"),
    ("src/polymarket_research/polymarket_ws_streams.py", "Sub-ms CLOB Market, Perps Lead-Lag & Authenticated User L2 WebSocket Trackers"),
    ("src/polymarket_research/polymarket_direct_feeds.py", "Official NBA/NHL/MLB Direct LiveData Push Adapters & Dual-Source Reconcilers"),
    ("src/polymarket_research/latency_trace.py", "Zero-Allocation Hot-Path Microsecond Latency Tracer & Stage Breakdown Telemetry"),
    ("src/polymarket_research/economic_attribution_ledger.py", "Stage B Opportunity Funnel, Sub-ms Competitor Decay Curve & Reconciled Attribution Engine"),
    ("src/polymarket_research/stage_c_zero_loss_velocity.py", "Stage C Pure-Riskless Velocity Recycler, Pre-Split Quarantine & Clinched Dead-Leg Split-to-Sell"),
    ("src/polymarket_research/execution_control_plane.py", "Unified Execution Control Plane, NAV-Scaled Rollback & R0/R1 Policy Enforcement"),
    ("src/polymarket_research/market_math_and_ticks.py", "Canonical V2 Taker Fee Curves, Maker Rebates & Tick Quantization Math"),
    ("src/polymarket_research/r0_shadow_tournament_models.py", "PCL-077 Wave-6 32-Model Pure-R0 Riskless Arbitrage Shadow Tournament Engine"),
    ("src/polymarket_research/sleeve_registry.py", "Canonical Disjoint Sleeve Registry & Riskless/Guarded Classification Metadata"),
    ("src/polymarket_research/domain_b_rebate_maker_live.py", "Domain B Rebate Maker Live Adapter (Retired per PCL-039)"),
    ("src/polymarket_research/tournament_graduation_evaluator.py", "v14.3 Wave B Barbell & Directional Alpha Shadow Graduation Gate Evaluators (PCL-041)"),
    ("src/polymarket_research/graduated_tournament_live_executor.py", "v14.3 Live Execution Bridge for Auto-Graduated Barbell & Directional Winners (PCL-041)"),
    ("src/polymarket_research/synthetic_maker_quoter.py", "Stage D v5.9.0 Continuous #1 FIFO Synthetic Maker Quoter, Sub-50ms WS Shield & $0.50 Unwind Breaker"),
    ("src/polymarket_research/polymarket_terminal_recorder.py", "Sub-ms Binance/Coinbase/Chainlink-TWAP Shock & Authoritative openPrice SHM Recorder"),
    ("src/polymarket_research/deribit_svi_surface.py", "Deribit SVI Options Volatility Surface & Breeden-Litzenberger Density Engine"),
    ("src/polymarket_research/polymarket_paper_trader.py", "Forward Paper Trader & Production-Parity Simulation Engine"),

    # 3. ON-CHAIN COLLATERAL, ALLOWANCES & ACCOUNT TOOLS
    ("src/polymarket_research/check_polymarket_balance.py", "Polygon pUSD + USDC.e Collateral Balance Checker"),
    ("src/polymarket_research/verify_onchain_allowances.py", "ERC-20/ERC-1155 Proxy & Exchange Allowance Verifier"),
    ("src/polymarket_research/redeem_settled_positions.py", "CTF Settled Position Redemption CLI"),
    ("src/polymarket_research/setup_polymarket_account.py", "CLOB L2 API Key & Proxy Credential Generator"),

    # 4. AUTONOMOUS POST-TRADE FORENSICS & PURGED WALK-FORWARD OPTIMIZER
    ("audit_losing_trades.py", "Autonomous Post-Trade Forensic Auditor & Daemon Health Verifier"),
    ("scripts/honest_purged_wfo_optimizer.py", "Zero-Lookahead Purged WFO & Genuine Refit CPCV(6,2) Optimizer"),
]

ALPHA124_EXPANSION_MODULES: List[Tuple[str, str]] = [
    # 5. ALPHA-124 14-SLEEVE MATHEMATICAL ORACLES, v4.0 NET-ALPHA ENGINE & UNIFIED SHADOW DAEMON
    ("src/polymarket_research/directional_wfo_shadow_sleeves.py", "v3.9.5 WFO Graduation Shadow Sleeves (SLEEVE_HYBRID_ZSPLIT_SHADOW & SLEEVE_BTC_5M_SNIPER_SHADOW)"),
    ("src/polymarket_research/orderflow_wfo_simulators.py", "v4.0 100ms Micro-Clip 4-Step Cascade Replay, D1 Latency-Skew WFO & Legging-Drag Parity Engine"),
    ("src/polymarket_research/net_alpha_opportunity_engine.py", "v4.0 Quote-Survival, Adaptive Maker/Taker Router, C1 Complete-Set & Capital-Efficiency Auction Engine"),
    ("src/polymarket_research/weather_metar_engine.py", "Option #1: 68-City Aviation METAR/SPECI + TAF Prior + 10s Sync Poll + W3 Weather Slate Arb"),
    ("src/polymarket_research/barrier_onetouch_svi_engine.py", "Option #2: Reflection-Principle Jump-SVI First-Passage One-Touch Barrier Pricer (Finalized 1m Wick Rule)"),
    ("src/polymarket_research/multistrike_svi_scalper.py", "Option #4: Deribit SVI Digital Pricer + Multi-Strike Ladder Monotonicity Box Scanner"),
    ("src/polymarket_research/same_oracle_dominance_box.py", "Option #7 (D1): Same-Oracle 15m vs 5m Chainlink 60s-TWAP Structural Dominance Box Engine"),
    ("src/polymarket_research/exact_twap_lock_engine.py", "Option #8 (S2): Final-45s 5m/15m Chainlink 60s-TWAP Kemna-Vorst Asian Variance + Student-t(df=5) Integral Lock"),
    ("src/polymarket_research/tradfi_sports_zero_fee_engine.py", "Zero-Fee Pyth Commodities/Metals/Equities (CM_B3/B2/U1), B4 Wick Lock, NBA Polish-Middle (SP1) & NegRisk (NR0)"),
    ("src/polymarket_research/macro_counting_ctf_engine.py", "Phase-2 Multi-Vertical Structural & Oracle Engine (TW1 xtracker, FED1 125-State LP, COND1 Oil-Senate, CTF Overround, AAA Gas, D2 12PM)"),
    ("src/polymarket_research/uma_nba_endgame_engine.py", "Evergreen On-Chain UMA Resolution Bond Harvester (BOND1) & 0%-Fee Live NBA Final-2m/Post-Buzzer Sniper (SP2)"),
    ("src/polymarket_research/riskless_frontier_v2_engine.py", "Riskless Frontier v2 Engine (NR2 Subset Convert + Free Tail, SP4 NBA Props, BOND2 Whitelisted MOOv2, SOC1 3-Way Soccer, LP1 Implication Matrix, API1 BO3 Esports)"),
    ("src/polymarket_research/riskless_frontier_v3_engine.py", "Riskless Frontier v3 Engine (NFL Exact Margin/Spread, Subperiod Clinch, Deadline Ladder, Tennis Retirement-Safe Corridor, Multi-Sport Post-Review Clinch)"),
    ("src/polymarket_research/riskless_frontier_v4_engine.py", "Riskless Frontier v4 Evergreen Engine (AFF1 Subperiod Collapse, SOC2 83-State Lattice, NFL_PRP1 Locks, SUM1 Frechet Triangles, CRY_INC1 Binance Inclusion, MKR_LOCK1)"),
    ("src/polymarket_research/alpha_124_shadow_daemon.py", "Unified Multi-Vertical Shadow Daemon (Crypto, Weather METAR/HKO, Pyth Commodities/Metals/Equities, Sports, UMA Bonds, Frontier v2/v3/v4)"),
    # EXP-316 (isolated separate service) is bundled in the full codebase (see EXP316_MODULES).

    # 6. LIVE DAY-BY-DAY PROJECTIONS & TELEMETRY SCORECARDS
    # (backtest_alpha_124.py, alpha124_status.py, polymarket_daily_projections.py, and
    # polymarket_scorecard_snapshot.py live in EXP316_MODULES -> polymarket_full_codebase_v4.py.)
]

EXP316_MODULES: List[Tuple[str, str]] = [
    ("scripts/polymarket_daily_projections.py", "Live-Anchored Day-by-Day (D1..D30) Compounding & Sleeve Graduation Tracker"),
    ("scripts/polymarket_scorecard_snapshot.py", "Unified 8-Service Health, Live Equity & Shadow Graduation Snapshot"),
    ("scripts/backtest_alpha_124.py", "Zero-Lookahead Walk-Forward Calibration & Empirical Backtester for Alpha-124"),
    ("scripts/alpha124_status.py", "Live Alpha-124 Multi-Sleeve Scorecard & Orderbook Opportunity Inspector"),
    ("src/polymarket_research/exp316_macro_strike_shadow.py", "EXP-316 Isolated Multi-Strike Convergence Shadow Engine"),
    ("src/polymarket_research/honest_riskless_backtester.py", "v6.0 Honest CLOB L2 Execution Kernel, Zero-Lookahead Harness & CompactCandidateL2Recorder"),
    ("src/polymarket_research/riskless_expansion_v6_engines.py", "v6.0 8-Sleeve Riskless Expansion Engine (XV Subset-NO, 0.001 Tail, BOND3, CAD/USD FX, Deribit USDC, Halftime, PreConv NR3, Yield Box)"),
    ("src/polymarket_research/riskless_fast_feeds.py", "v6.2 $0/mo Fast Feeds: Pyth Hermes, Scoped Polygon Logs WS, Hyperliquid/Coinbase/Deribit WS, Macro RSS/EDGAR & Live CAD/USD FX"),
    ("src/polymarket_research/v7_models_backtest_harness.py", "v7.0 Riskless Model Backtest Harness & L2 Replay Verifier"),
    ("src/polymarket_research/v7_models_ctf_capital_recycler.py", "v7.0 CTF Merge/Convert Capital Velocity & Inventory Recycler"),
    ("src/polymarket_research/v7_models_frechet_and_ladders.py", "v7.0 Frechet Bounds, Multi-Bucket Interval Partitions & NegRisk L2 Convert"),
    ("src/polymarket_research/v7_models_zero_loss_maker.py", "v7.0 Zero-Loss Family-L Maker+FOK Envelope Shadow Engine"),
    ("src/polymarket_research/v7_ms_shedding_engine.py", "v7.0 Sub-ms Pre-Sign Dead Opportunity Shedder & Hot-Path Latency Engine"),
    ("src/polymarket_research/v7_polytope_marginal_arb.py", "v7.0 Marginal Polytope Cutting-Plane LP & Worst-State Arb Verifier"),
    ("src/polymarket_research/v7_xv_cross_venue_strategy_engine.py", "v7.0 Cross-Venue Lead-Lag & CA-ON Regulated Strategy Engine"),
    ("src/polymarket_research/v8_profit_maximization_engines.py", "v8.0 6-Engine Riskless Profit Maximization Suite (Queue-Jump HTM, Synth-Split Router, LP Reward Arb, Structural Scan, NR Clinch Recycler, Overround Split)"),
    ("src/polymarket_research/r3_pure_r0_models.py", "R3 Pure-R0 Market Models Helper (Hit-Price Discovery, Range-vs-Above Zero-Gap Projections, Live Frechet Conjunction Extractor)"),
    # 7. FULL-UNIVERSE DETECTORS, PROPOSITION GRAPH, ALLOCATOR, CROSS-VENUE, PAA OS, ONTARIO & DIRECTIONAL ALPHA
    ("src/polymarket_research/detectors_complete_set_and_negrisk.py", "Universal Complete-Set & NegRisk Detector Suite"),
    ("src/polymarket_research/detectors_logical_and_specialized.py", "Logical Implication & Specialized Arbitrage Detector Suite"),
    ("src/polymarket_research/detectors_microstructure_and_portfolio.py", "Microstructure & Portfolio Arbitrage Detector Suite"),
    ("src/polymarket_research/full_throttle_pipeline.py", "Full-Throttle Polymarket Discovery & Orchestration Pipeline"),
    ("src/polymarket_research/full_universe_discovery.py", "Full Polymarket Universe Scanner & Metadata Cache"),
    ("src/polymarket_research/market_proposition_graph.py", "Market Proposition DAG & Coherence Analyzer"),
    ("src/polymarket_research/universal_arb_verifier.py", "Universal Arbitrary-State Payoff Dominance Verifier"),
    ("src/polymarket_research/v6_restriction_and_capital_allocator.py", "v6.0 Restriction Reassessment & Fractional Kelly Allocator"),
    ("src/polymarket_research/order_sizing_experiments.py", "Order Sizing & Impact Simulation Utilities"),
    ("src/polymarket_research/execute_approvals.py", "One-Time ERC-20 & ERC-1155 Exchange Approvals Helper"),
    ("src/polymarket_research/monitor_live_trades.py", "Live Trade Tape & Inventory Telemetry Monitor"),
    ("src/polymarket_research/cross_venue_connectors.py", "6-Venue Cross-Venue Normalized Market & Quote Connectors"),
    ("src/polymarket_research/cross_venue_dry_run_protocol.py", "Cross-Venue L2 Replay & Dry-Run Protocol Verifier"),
    ("src/polymarket_research/cross_venue_l2_and_baskets.py", "Cross-Venue L2 Depth Walk & Combinatorial Basket Engine"),
    ("src/polymarket_research/cross_venue_riskless_shadow.py", "Cross-Venue 168h Stage G Riskless Shadow Daemon"),
    ("src/polymarket_research/cross_venue_shadow_deployment_gates.py", "Cross-Venue Protected Deployment & CA-ON Geofence Gates"),
    ("src/polymarket_research/cross_venue_telemetry_and_watchdog.py", "Cross-Venue Telemetry Aggregator & Double-Zero Watchdog"),
    ("src/polymarket_research/cross_venue_unblock_and_certification.py", "Cross-Venue Readiness Certification & Unblock Report Generator"),
    ("src/polymarket_research/pm_hwr_001/audit_and_baseline.py", "PM-HWR-001 Shock Latency Audit Baseline"),
    ("src/polymarket_research/pm_hwr_001/audit_exp303_simulation.py", "PM-HWR-001 Exp303 Simulation Auditor"),
    ("src/polymarket_research/pm_hwr_001/backtest_engine.py", "PM-HWR-001 Backtest Engine"),
    ("src/polymarket_research/pm_hwr_001/shock_grid_sweep.py", "PM-HWR-001 Shock Grid Sweep"),
    ("src/polymarket_research/pm_hwr_001/statistical_evaluation.py", "PM-HWR-001 Statistical Evaluation"),
    ("src/paa_os/__init__.py", "PAA Autonomous Operating System Package Root"),
    ("src/paa_os/permissions.py", "PAA Zero-Trust PermissionGate, Diff Audit & Credential Stripper"),
    ("src/paa_os/task_db.py", "PAA Durable SQLite WAL Task Queue & Verification Ledger"),
    ("src/paa_os/budget.py", "PAA Daily AI & VM Cost Budget Manager"),
    ("src/paa_os/accountant.py", "PAA On-Chain pUSD & ERC-1155 Reconciler"),
    ("src/paa_os/monitor.py", "PAA Independent Monitor & Tier-2 Supervisor"),
    ("src/paa_os/director.py", "PAA Orchestrator, Forensics & Status Dashboard Generator"),
    ("src/paa_os/optimizer.py", "PAA Strategy Optimizer & Closed Box Grouper"),
    ("src/paa_os/researcher.py", "PAA Research Hypothesis Pipeline"),
    ("src/paa_os/zero_trust.py", "PAA Stateless Context & Deterministic Verifier"),
    ("src/paa_os/agent_runtime.py", "PAA Isolated Worker Runtime"),
    ("src/paa_os/builder_and_deployer.py", "PAA Worktree Builder & Canary Deployer"),
    ("src/paa_os/profit_orchestrator.py", "Dominus Continuous 6-Hour Profit Optimization Orchestrator & Atomic Mission Lock"),
    ("src/ontario_viability/__init__.py", "CA-ON Regulated Venue Viability Package Root"),
    ("src/ontario_viability/models.py", "CA-ON Venue Capability & Fee Models"),
    ("src/ontario_viability/telemetry_store.py", "CA-ON Viability Telemetry Store"),
    ("src/ontario_viability/ca_crypto_arb_engine.py", "CA-ON Regulated Crypto Arbitrage Engine"),
    ("src/ontario_viability/on_event_and_sports_engine.py", "CA-ON Event & Sports Arb Engine"),
    ("scripts/scan_v8_live_profit_opportunities.py", "v8.0 Live Riskless Profit Opportunity & Edge Scanner"),
    ("src/directional_alpha/__init__.py", "Directional Alpha Research & Shadow Package"),
    ("src/directional_alpha/data_engineering.py", "Directional Alpha Dataset Engineering"),
    ("src/directional_alpha/execution_microstructure.py", "Directional Alpha Execution Microstructure"),
    ("src/directional_alpha/live_shadow_signals.py", "Directional Alpha Live Shadow Signals"),
    ("src/directional_alpha/ml_and_bayesian_models.py", "Directional Alpha Bayesian/ML Models"),
    ("src/directional_alpha/novel_alpha_lab.py", "Directional Alpha Novel Signal Lab"),
    ("src/directional_alpha/portfolio_allocation.py", "Directional Alpha Portfolio Allocation"),
    ("src/directional_alpha/probability_and_payoff.py", "Directional Alpha Probability & Payoff"),
    ("src/directional_alpha/shadow_runner.py", "Directional Alpha Forward Shadow Runner"),
    ("src/directional_alpha/statistical_validation.py", "Directional Alpha Statistical Validation"),
    ("src/directional_alpha/strategy_families.py", "Directional Alpha Strategy Families"),
    ("src/directional_alpha/universe_discovery.py", "Directional Alpha Universe Discovery"),
]

HARVESTER_TEST_MODULES: List[Tuple[str, str]] = [
    ("tests/test_alpha_124_oracles.py", "Unit Tests: Weather METAR/HKO, Jump-SVI Barrier, Pyth Session/Boxes, NBA Boxes, D1, S2 & Wallet"),
    ("tests/test_polymarket_wfo_5fixes.py", "Unit Tests: WFO 5-Fixes, 95c/98c Two-Tranche Supervisor, Phase-3A/Phase-4 Book Walk & Graduation"),
    ("tests/test_zero_trust_forensic_audit.py", "Unit Tests: Zero-Trust Forensics, Centralized Risk Config, Deterministic Replay & Bundle Sync"),
    ("tests/test_riskless_frontier_v4.py", "Unit Tests: Dynamic-Fee Unblinding & Riskless Frontier v4 Evergreen Sleeves"),
    ("tests/test_v530_forensic_plumbing_fixes.py", "Unit Tests: v5.3.0 Forensic Plumbing & Execution State Machine"),
    ("tests/test_v531_qa_audit_fixes.py", "Unit Tests: v5.3.1 Share-Deducted Fee Parity, Frontier v4 Safety Guards & WS/Recorder Plumbing"),
    ("tests/test_v550_zero_loss_frontier_and_velocity.py", "Unit Tests: v5.5.0 Zero-Loss Frontier, Relayer V2 Batch Merge, Verified m=1 Convert & Velocity"),
    ("tests/test_v560_fill_rate_and_profit_growth.py", "Unit Tests: v5.6.0 Fill-Rate, Profit-Growth, NR_M1 Bridge, WS Clinch Sniper & Sticky FIFO Queue"),
    ("tests/test_v570_ms_velocity_and_ws_sniper.py", "Unit Tests: v5.7.0 Sub-ms Hot-Path Velocity, 450-Token WS Sniper, 2h UMA Recycle & Dynamic Scaling"),
    ("tests/test_v580_sharded_ws_d1fast_pusd_and_direct_feeds.py", "Unit Tests: v5.8.0 4-Shard WS, D1FAST IPC, V2 pUSD Redemption/Wrap & Direct Feeds"),
    ("tests/test_stage_b_economic_attribution.py", "Unit Tests: Stage B Opportunity Funnel, Competitor Decay, Markouts & 10 Institutional KPIs"),
    ("tests/test_stage_c_zero_loss_velocity.py", "Unit Tests: Stage C Zero-Loss Velocity Recycler, Pre-Split Lock & Clinched Split-to-Sell"),
    ("tests/test_priority0_live_leak_fixes.py", "Unit Tests: Priority 0 Live Leaks (Unified Event Cap, UNWRESID Guard, 0%-Fee Plumbing, Stage B & Fast D1 Loop)"),
    ("tests/test_v590_fast_cancel_ws_hedge_and_synthetic_maker.py", "Unit Tests: v5.9.0 1-RTT Fast Cancel, 0-REST WS Fill-to-Hedge, Synthetic Maker Shield & AFF1 Settled Locks"),
    ("tests/test_riskless_remediation_and_8_new_engines.py", "Unit Tests: v6.0 Riskless Remediation, Honest Backtester, CompactCandidateL2Recorder & All 8 New Engines"),
    ("tests/test_action4_production_connectors_and_adversarial.py", "Unit Tests: Action4 Production Connectors & Adversarial"),
    ("tests/test_action4_shadow_service_and_gates.py", "Unit Tests: Action4 Shadow Service & Gates"),
    ("tests/test_cloud_spend_egress_and_probe_hardening.py", "Unit Tests: Cloud Spend Egress & Probe Hardening"),
    ("tests/test_cross_venue_riskless_shadow.py", "Unit Tests: Cross-Venue Riskless Shadow & Certification"),
    ("tests/test_detectors_complete_set_and_negrisk.py", "Unit Tests: Complete-Set & NegRisk Detectors"),
    ("tests/test_detectors_logical_and_specialized.py", "Unit Tests: Logical & Specialized Detectors"),
    ("tests/test_detectors_microstructure_and_portfolio.py", "Unit Tests: Microstructure & Portfolio Detectors"),
    ("tests/test_directional_alpha_data.py", "Unit Tests: Directional Alpha Data"),
    ("tests/test_directional_alpha_live_signals.py", "Unit Tests: Directional Alpha Live Signals"),
    ("tests/test_directional_alpha_microstructure.py", "Unit Tests: Directional Alpha Microstructure"),
    ("tests/test_directional_alpha_novel.py", "Unit Tests: Directional Alpha Novel"),
    ("tests/test_directional_alpha_prob_portfolio.py", "Unit Tests: Directional Alpha Probability & Portfolio"),
    ("tests/test_directional_alpha_red_team.py", "Unit Tests: Directional Alpha Red-Team Suite"),
    ("tests/test_directional_alpha_strategies.py", "Unit Tests: Directional Alpha Strategies"),
    ("tests/test_directional_alpha_universe.py", "Unit Tests: Directional Alpha Universe"),
    ("tests/test_directional_alpha_validation.py", "Unit Tests: Directional Alpha Validation"),
    ("tests/test_directional_wfo_shadow_sleeves.py", "Unit Tests: Directional WFO Shadow Sleeves"),
    ("tests/test_experiments_polymarket.py", "Unit Tests: Polymarket Research Experiments"),
    ("tests/test_forensic_audit_v6_fixes.py", "Unit Tests: v6 Forensic Audit Fixes"),
    ("tests/test_full_throttle_pipeline_and_dashboard.py", "Unit Tests: Full Throttle Pipeline & Dashboard"),
    ("tests/test_full_universe_discovery.py", "Unit Tests: Full Universe Discovery"),
    ("tests/test_latency_trace.py", "Unit Tests: Microsecond Latency Trace"),
    ("tests/test_live_ops_command_center_and_projections.py", "Unit Tests: Live Ops Command Center & Projections"),
    ("tests/test_maker_queue_and_uma_fixes.py", "Unit Tests: Maker Queue & UMA Fixes"),
    ("tests/test_ontario_viability.py", "Unit Tests: CA-ON Viability Engines"),
    ("tests/test_orderflow_hardening.py", "Unit Tests: Orderflow Hardening"),
    ("tests/test_paa_autonomy_os.py", "Unit Tests: PAA OS Core"),
    ("tests/test_paa_profit_and_accounting_upgrades.py", "Unit Tests: PAA Profit & Accounting Upgrades"),
    ("tests/test_paa_zero_trust_and_dashboard.py", "Unit Tests: PAA Zero-Trust & Command Center"),
    ("tests/test_phase0_reliability_fixes.py", "Unit Tests: Phase 0 Reliability Fixes"),
    ("tests/test_phase1_and_dry_run_protocol.py", "Unit Tests: Phase 1 & Dry-Run Protocol"),
    ("tests/test_phase4_latency_optimizations.py", "Unit Tests: Phase 4 Latency Optimizations"),
    ("tests/test_polymarket_execution_parity.py", "Unit Tests: Polymarket Execution Parity"),
    ("tests/test_polymarket_executor.py", "Unit Tests: Polymarket Executor"),
    ("tests/test_polymarket_live_e2e_diagnostic.py", "Unit Tests: Polymarket Live E2E Diagnostic"),
    ("tests/test_polymarket_live_micro_order.py", "Unit Tests: Polymarket Live Micro Order"),
    ("tests/test_polymarket_live_qa.py", "Unit Tests: Polymarket Live QA"),
    ("tests/test_polymarket_post_loss_sizing_and_purge.py", "Unit Tests: Post-Loss Sizing & Purge"),
    ("tests/test_polymarket_refinements_production.py", "Unit Tests: Production Refinements"),
    ("tests/test_polymarket_sleeve2_mutual_exclusion.py", "Unit Tests: Sleeve 2 Mutual Exclusion"),
    ("tests/test_qa_audit_remediation_invariants.py", "Unit Tests: QA Audit Remediation Invariants"),
    ("tests/test_qa_boost_audit_remediation.py", "Unit Tests: QA Boost Audit Remediation"),
    ("tests/test_qa_flawless_riskless_hardening.py", "Unit Tests: Flawless Riskless Hardening"),
    ("tests/test_riskless_cleanup_optimizations.py", "Unit Tests: Riskless Cleanup Optimizations"),
    ("tests/test_riskless_frontier_v3.py", "Unit Tests: Riskless Frontier v3"),
    ("tests/test_riskless_machine_gun.py", "Unit Tests: Riskless Machine Gun"),
    ("tests/test_riskless_paa_fill_rate_uplift.py", "Unit Tests: Riskless PAA Fill Rate Uplift"),
    ("tests/test_riskless_protocol_v2_and_paa.py", "Unit Tests: Protocol v2 & PAA"),
    ("tests/test_round3_adversarial_invariants.py", "Unit Tests: Round 3 Adversarial Invariants"),
    ("tests/test_universal_arb_verifier_and_graph.py", "Unit Tests: Universal Arb Verifier & Graph"),
    ("tests/test_v33_microstructure.py", "Unit Tests: v3.3 Microstructure"),
    ("tests/test_v36_forensic_remediation.py", "Unit Tests: v3.6 Forensic Remediation"),
    ("tests/test_v395_sleeve1_all_tracks.py", "Unit Tests: v3.9.5 Sleeve 1"),
    ("tests/test_v5_section7_risk_invariants.py", "Unit Tests: Section 7 Risk Invariants"),
    ("tests/test_v50_alpha124_threadpool_and_bond1_stalk_fix.py", "Unit Tests: v5.0 Alpha-124 ThreadPool & BOND1 Stalk Fix"),
    ("tests/test_v50_cross_venue_double_zero_and_mof_fixes.py", "Unit Tests: v5.0 Cross-Venue Double-Zero & MOF"),
    ("tests/test_v50_derive_and_probable_connectors.py", "Unit Tests: v5.0 Derive & Probable Connectors"),
    ("tests/test_v50_governance_qa_fixes.py", "Unit Tests: v5.0 Governance, Forensic Dedupe & Staged Permission Checks"),
    ("tests/test_v50_holistic_overhaul.py", "Unit Tests: v5.0 Holistic Overhaul"),
    ("tests/test_v50_models_questions_audit_fixes.py", "Unit Tests: v5.0 Models & Questions Audit Fixes"),
    ("tests/test_v50_paa_emergency_and_governance.py", "Unit Tests: v5.0 PAA Emergency & Owner Governance"),
    ("tests/test_v51_catalog_expansion_and_qa.py", "Unit Tests: v5.1 Catalog Expansion & QA"),
    ("tests/test_v52_daytime_riskless_turnover.py", "Unit Tests: v5.2 Daytime Riskless Turnover"),
    ("tests/test_v60_restriction_reassessment_and_allocator.py", "Unit Tests: v6.0 Restriction Reassessment & Allocator"),
    ("tests/test_v61_ms_reduction.py", "Unit Tests: v6.1 ms Reduction"),
    ("tests/test_v61_riskless_qa_fixes.py", "Unit Tests: v6.1 Riskless QA Fixes"),
    ("tests/test_v62_feeds_and_ws_upgrades.py", "Unit Tests: v6.2 Feeds & WS Upgrades"),
    ("tests/test_v62_latency_and_async_d1.py", "Unit Tests: v6.2 Latency & Async D1"),
    ("tests/test_v62_shadow_engines_and_systemd.py", "Unit Tests: v6.2 Shadow Engines & systemd"),
    ("tests/test_v62_stage_c_and_bridge_upgrades.py", "Unit Tests: v6.2 Stage C & Bridge Upgrades"),
    ("tests/test_v63_riskless_profit_unblock.py", "Unit Tests: v6.3 Riskless Profit Unblock"),
    ("tests/test_v64_c1_pair_6997741_forensic_fixes.py", "Unit Tests: v6.4 C1 Pair 6997741 Forensic Fixes"),
    ("tests/test_v65_cross_venue_audit_fixes.py", "Unit Tests: v6.5 Cross-Venue Audit Fixes"),
    ("tests/test_v65_novel_riskless_and_venue_fixes.py", "Unit Tests: v6.5 Novel Riskless & Venue Fixes"),
    ("tests/test_v65_pm_riskless_audit_fixes.py", "Unit Tests: v6.5 PM Riskless Audit Fixes"),
    ("tests/test_v65_restore_and_ops_fixes.py", "Unit Tests: v6.5 Restore & Ops Fixes"),
    ("tests/test_v66_max_profit_riskless_unlock.py", "Unit Tests: v6.6 Max Profit Riskless Unlock"),
    ("tests/test_v6_expansion_shadow_wiring.py", "Unit Tests: v6.0 Expansion Shadow Wiring"),
    ("tests/test_v6_full_system_qa.py", "Unit Tests: v6.0 Full System QA"),
    ("tests/test_v6_portfolio_risk_allocator.py", "Unit Tests: v6.0 Portfolio Risk Allocator"),
    ("tests/test_v6_sizing_experiments.py", "Unit Tests: v6.0 Sizing Experiments"),
    ("tests/test_v6_system_optimizations.py", "Unit Tests: v6.0 System Optimizations"),
    ("tests/test_v7_cross_venue_arb.py", "Unit Tests: v7.0 Cross-Venue Arb"),
    ("tests/test_v7_models_riskless_arb.py", "Unit Tests: v7.0 Models Riskless Arb"),
    ("tests/test_v7_ms_shedding_latency.py", "Unit Tests: v7.0 ms Shedding Latency"),
    ("tests/test_v8_exec_audit_fixes.py", "Unit Tests: v8.0 Exec Audit & Live Gate Fixes"),
    ("tests/test_v8_harvester_and_executor_qa.py", "Unit Tests: v8.0 Harvester & Executor QA"),
    ("tests/test_v8_pipeline_and_v7_models_qa.py", "Unit Tests: v8.0 Pipeline & v7 Models QA"),
    ("tests/test_v8_profit_maximization_engines.py", "Unit Tests: v8.0 Profit Maximization Engines"),
    ("tests/test_v82_bond1_scale_fanout_and_bid_cap.py", "Unit Tests: v8.2 Continuous Bond1 Fanout, 14-Slot SLL & $0.996 Bid Cap"),
    ("tests/test_v83_harvester_machine_gun_fixes.py", "Unit Tests: v8.3 Harvester, Executor Sweep, Fee Fail-Closed & WS Fixes"),
    ("tests/test_v83_live_ops_audit_fixes.py", "Unit Tests: v8.3 Live Ops Projections, Command Center & Recorder Hygiene Fixes"),
    ("tests/test_v83_models_parsers_lp2a_stageg.py", "Unit Tests: v8.3 Alpha-124 Gating, Parsers, LP_2A, 4A/4D & Stage G Fixes"),
    ("tests/test_v83_riskless_machine_gun_and_sizing.py", "Unit Tests: v8.3 Riskless Machine-Gun Merge, Scarcity & 0.998 Clinch Sizing"),
    ("tests/test_v83_riskless_machine_gun_governance.py", "Unit Tests: v8.3 Riskless Machine-Gun Governance, Bounds, D-005 & Recycle Hurdles"),
    ("tests/test_v9_gatling_sizing_and_fanout.py", "Unit Tests: v9.0 Gatling Sizing, SCALE $22 Reserve, $0.998 Clinch & 0-Ask Fan-Out"),
    ("tests/test_v9_harvester_ws_and_latency.py", "Unit Tests: v9.0 Harvester WS Pre-Sub, L2 Bootstrap, Sub-5-Share FAK & Async Offload"),
    ("tests/test_v9_bridge_and_engine_synergy.py", "Unit Tests: v9.0 Bridge Synergy, Active-Book Clinch, 2-Leg Bundles & D-005 Guard"),
    ("tests/test_v9_infra_and_deploy_manifest.py", "Unit Tests: v9.0 Systemd 2-vCPU Drop-In Hierarchy, Stage G Guard & Command Center Sync"),
    ("tests/test_apex_v51_adversarial_and_wfo.py", "Unit Tests: Apex v5.1 Adversarial & Purged WFO"),
    ("tests/test_apex_v52_ws_microstructure_and_canary.py", "Unit Tests: Apex v5.2 WS Microstructure & Canary"),
    ("tests/test_apex_v5_fixes_and_parity.py", "Unit Tests: Apex v5.0 Fixes & Parity"),
    ("tests/test_auto_graduation_and_domain_b_live.py", "Unit Tests: Auto-Graduation & Domain B Live"),
    ("tests/test_barbell_shadow_arena.py", "Unit Tests: Barbell Shadow Arena"),
    ("tests/test_dominus_command_center.py", "Unit Tests: Dominus Command Center"),
    ("tests/test_dominus_profit_orchestrator.py", "Unit Tests: Dominus Profit Orchestrator"),
    ("tests/test_e2e_dominus_r0_acceptance.py", "Unit Tests: E2E Dominus R0 Acceptance"),
    ("tests/test_invariants_math_ticks_fees_sleeves.py", "Unit Tests: Math, Ticks, Fees & Sleeve Registry Invariants"),
    ("tests/test_lp2a_v12_3_fortress_scaling.py", "Unit Tests: LP_2A v12.3 Fortress Scaling"),
    ("tests/test_lp2a_v12_6_deep_book_and_hydration.py", "Unit Tests: LP_2A v12.6 Deep Book & Hydration"),
    ("tests/test_lp2a_v12_8_ws_seed_book_depth_fix.py", "Unit Tests: LP_2A v12.8 WS Seed Book Depth Fix"),
    ("tests/test_m1_profitability_and_execution_fixes.py", "Unit Tests: M1 Profitability & Execution Fixes"),
    ("tests/test_m1_remediation_deliverables.py", "Unit Tests: M1 Remediation Deliverables"),
    ("tests/test_m2_policy_vm_cost_and_size_limit_removal.py", "Unit Tests: M2 Policy, VM Cost & Size Limit Removal"),
    ("tests/test_m2_pure_r0_models.py", "Unit Tests: M2 Pure R0 Models"),
    ("tests/test_order_management_and_accounting_sync.py", "Unit Tests: Order Management & Accounting Sync"),
    ("tests/test_pcl037_profit_maximization_and_leak_fixes.py", "Unit Tests: PCL-037 Profit Maximization & Leak Fixes"),
    ("tests/test_pcl038_boost_kkt_rotation_and_nav_scaling.py", "Unit Tests: PCL-038 Boost KKT Rotation & NAV Scaling"),
    ("tests/test_profit_max_phase_ab.py", "Unit Tests: Profit Maximization Phase A/B"),
    ("tests/test_r0_r1_quarantine_recovery_audit.py", "Unit Tests: R0/R1 Quarantine Recovery Audit"),
    ("tests/test_r0r1_b2_sp2_s2_v12_3.py", "Unit Tests: R0/R1 B2/SP2/S2 v12.3"),
    ("tests/test_shadow_prod_parity_and_autograd_e2e.py", "Unit Tests: Shadow/Prod Parity & Auto-Grad E2E"),
    ("tests/test_shadow_rewards_arena.py", "Unit Tests: Shadow Rewards Arena"),
    ("tests/test_shadow_rewards_graduation.py", "Unit Tests: Shadow Rewards Graduation"),
    ("tests/test_v1015_pcl030_faml_r1_and_stageg_retire.py", "Unit Tests: v10.15 PCL-030 FamL R1 & Stage G Retire"),
    ("tests/test_v1026_lp2a_air_pocket_wall_and_recovery.py", "Unit Tests: v10.26 LP_2A Air Pocket Wall & Recovery"),
    ("tests/test_v105_velocity_and_bottleneck_fixes.py", "Unit Tests: v10.5 Velocity & Bottleneck Fixes"),
    ("tests/test_v106_non_bond1_r0_unlocks.py", "Unit Tests: v10.6 Non-BOND1 R0 Unlocks"),
    ("tests/test_v109_boost_live_leaks_and_cpu.py", "Unit Tests: v10.9 Boost Live Leaks & CPU"),
    ("tests/test_v110_all_six_profit_and_bottleneck_fixes.py", "Unit Tests: v110 All Six Profit & Bottleneck Fixes"),
    ("tests/test_v112_lp_rewards_maximization.py", "Unit Tests: v112 LP Rewards Maximization"),
    ("tests/test_v113_exchange_v3_lp2a_safety_and_ram.py", "Unit Tests: v113 Exchange V3, LP_2A Safety & RAM"),
    ("tests/test_v115_rewards_boost_five_levers.py", "Unit Tests: v115 Rewards Boost Five Levers"),
    ("tests/test_v116_quad_step_in_and_recenter.py", "Unit Tests: v116 Quad Step-In & Recenter"),
    ("tests/test_v120_defensive_behind_l1_fortress_lp.py", "Unit Tests: v120 Defensive Behind-L1 Fortress LP"),
    ("tests/test_v124_adversarial_profit_audit.py", "Unit Tests: v124 Adversarial Profit Audit"),
    ("tests/test_v124_lagrange_kkt_and_equity_scaling.py", "Unit Tests: v124 Lagrange KKT & Equity Scaling"),
    ("tests/test_v124_lp2b_b2_multisport_wiring.py", "Unit Tests: v124 LP2B/B2 Multi-Sport Wiring"),
    ("tests/test_v124_multisport_sp2_endgame.py", "Unit Tests: v124 Multi-Sport SP2 Endgame"),
    ("tests/test_v125_priority1_priority2_fortress_and_r1_fixes.py", "Unit Tests: v125 Priority 1/2 Fortress & R1 Fixes"),
    ("tests/test_v12_10_p0_p2_bugfixes_and_qa.py", "Unit Tests: v12.10 P0-P2 Bugfixes & QA"),
    ("tests/test_v12_3_adversarial_audit.py", "Unit Tests: v12.3 Adversarial Audit"),
    ("tests/test_v12_8_5_bond1_dispute_guards.py", "Unit Tests: v12.8.5 BOND1 Dispute Guards"),
    ("tests/test_v12_9_growth_and_plumbing.py", "Unit Tests: v12.9 Growth & Plumbing"),
    ("tests/test_wave0_and_b4_shadow_unquarantine.py", "Unit Tests: Wave 0 & B4 Shadow Unquarantine"),
    ("tests/test_tier5_adversarial_hardening.py", "Unit Tests: Tier 5 Adversarial Hardening"),
    ("tests/test_pcl170_maintenance_halt_monitor_and_audit_parity.py", "Unit Tests: PCL-170 Maintenance Halt Monitor & Audit Parity"),
    ("tests/test_pcl174_harvester_r0_leaks_and_idle_parking.py", "Unit Tests: PCL-174 Harvester R0 Leaks, Intra-Event Preemption & Idle-Cash Parking"),
    ("tests/test_pcl174_bucket2_complement_merge_exit.py", "Unit Tests: PCL-174 Race-Free Bucket-2 Complement Buy & Relayer Merge Exit"),
    ("tests/test_pcl174_negrisk_3leg_and_direct_metar_oracles.py", "Unit Tests: PCL-174 2/3-Leg Pure-Cash NR2 & Direct NOAA TGFTP METAR Oracles"),
    ("tests/test_pcl174_arena_s4a_r0_push_and_rewards.py", "Unit Tests: PCL-174 S4A Disputed C1 Merge, R0_28..30 Direct Push & R0_44 Reward Shield"),
    ("tests/test_pcl175_bucket2_delta_offset_priority.py", "Unit Tests: PCL-175 Bucket-2 Net-Delta Offset Candidate Priority"),
    ("tests/test_pcl176_sp2_endgame_ceiling_and_queue_hold.py", "Unit Tests: PCL-176 SP2 Zero-Breach Foul-Boosted NBA Q4 Ceiling & 2-Tick FIFO Queue-Hold"),
    ("tests/test_pcl177_r0_idle_parking_emitter_and_0999_short_uma.py", "Unit Tests: PCL-177 R0 Idle-Cash Parking Emitter Plumbing & <=60m $0.999 Short-UMA Preemptable Parking"),
    ("tests/test_pcl178_r0_pruning_and_t15a_unit_safe_shadow.py", "Unit Tests: PCL-178 R0 Shadow Pruning & T15A v2.1 Unit-Safe Options Barrier Maker"),
    ("tests/test_pcl179_v2_complement_merge_settlement_and_p1_velocity.py", "Unit Tests: PCL-179 Protocol V2 Complement-Merge Guard, Terminal Settlement, Global Halt Fix & P1 Velocity"),
    ("tests/test_pcl180_v2_merge_parity_and_cross_date_hedged_exempt.py", "Unit Tests: PCL-180 Cross-Date Hedged Strike Exemption & Protocol V2 Instant-Merge Parity (S4A/R0_44/C1)"),
    ("tests/test_pcl181_repeg_ws_tick_sync_and_precheck.py", "Unit Tests: PCL-181 Sub-Cent Repeg WS Tick Sync & Pre-Spawn Outbid Precheck"),
    ("tests/test_pcl182_nfl_prp1_mkr_cap_precheck_vel_and_audit.py", "Unit Tests: PCL-182 NFL_PRP1 Yardage 0.999, MKR_LOCK1 Cap, WS Vel Precheck & Audit Window"),
    ("tests/test_pcl183_phase2_r0_dispute_v2_merge_and_wave4_shadow.py", "Unit Tests: PCL-183 NB02 R0 Dispute Shield, First-Mover BOND1, Protocol V2 Router Merge & Wave-4 Shadow Split"),
    ("tests/test_pcl184_uma_deep_sweep_history_and_dispute_meta.py", "Unit Tests: PCL-184 UMA Deep-Sweep Preservation, Gamma Double-Proposed History & Compact Dispute Metadata"),
    ("tests/test_pcl185_wave17_deribit_equiv_shadow_tracks.py", "Unit Tests: PCL-185 Wave-17 Deribit-Equivalent Shadow Tracks (T17A OPRA BL, T17C Kalshi CDF/KXFED, T17E Binance EAPI Metals/Alts, T17F Sub-12h 4V & Fwd Alt)"),
    ("tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py", "Unit Tests: PCL-186 T5G Open Fair-Prob Isolation, Live/Promoted 960s Fair-Prob Retention & Nasdaq OPRA 8.5s/25s Guard"),
    ("tests/test_pcl187_adjacent_range_boundary_and_t4c_rearm.py", "Unit Tests: PCL-187 Signed-Boundary Adjacent Crypto Range Guard & T4C Fast-Fail Re-Arm Preserving UTC Daily Breaker"),
    ("tests/test_pcl188_kalshi_cdf_frechet_and_spx_range.py", "Unit Tests: PCL-188 Kalshi Partition Frechet Survival CDF Bounds, Zero-Bid Tail Retention & SPX Range/Inequality Parser"),
    ("tests/test_pcl189_recorder_liveness_lp2b_and_t17c_fixes.py", "Unit Tests: PCL-189 Recorder Liveness, LP_2B Settle Guard & T17C CPI/Fed Fixes"),
    ("tests/test_pcl190_idle_parking_bucket2_anti_churn.py", "Unit Tests: PCL-190 Bucket-2 Evaluate-First On-Demand Idle-Parking Anti-Churn"),
    ("tests/test_pcl191_deribit_altcoin_selector_and_t2c_parity.py", "Unit Tests: PCL-191 Deribit Altcoin Selector, Quota Rebalancer & T2C 4-Decimal Parity"),
]

_FUTURE_RE = re.compile(r"^(from\s+__future__\s+import\s+[^\n]+)$", flags=re.MULTILINE)


def format_unstripped_module(rel_path: str, code: str) -> str:
    """Preserves 100% of docstrings, formulas, and comments while keeping valid Python syntax."""
    if not rel_path.endswith(".py"):
        var_name = re.sub(r"[^0-9A-Za-z]", "_", Path(rel_path).name).upper()
        safe_code = code.replace("'''", "''' + \"'''\" + r'''")
        return f"# Non-Python configuration / systemd unit embedded verbatim:\n{var_name} = r'''\n{safe_code}\n'''\n\n"
    clean_code = _FUTURE_RE.sub(r"# \1  # (Lifted to top of consolidated bundle)", code)
    if not clean_code.endswith("\n"):
        clean_code += "\n"
    return clean_code + "\n"


def assemble_bundle(
    title: str,
    subtitle: str,
    modules: List[Tuple[str, str]],
    compact_ast: bool = False,
) -> Tuple[str, List[str]]:
    module_data: List[Tuple[str, str, str, str]] = []
    for rel_path, desc in modules:
        full_p = PIPELINE_ROOT / rel_path
        if not full_p.exists():
            raise FileNotFoundError(f"Missing required module for bundle: {full_p}")
        raw = full_p.read_text(encoding="utf-8", errors="replace")
        body = transform_module(rel_path, raw) if compact_ast else format_unstripped_module(rel_path, raw)
        module_data.append((rel_path, desc, raw, body))

    def _pass(toc_lines: List[str]) -> Tuple[str, List[str]]:
        hdr = (
            '"""\n'
            f"{'=' * 88}\n"
            f"{title}\n"
            f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
            f"{subtitle}\n"
            f"Repository: {PIPELINE_ROOT.as_posix()}\n"
            f"{'=' * 88}\n\n"
            "TABLE OF CONTENTS (Exact 1-Based Line Ranges & Raw Module Sizes):\n"
        )
        chunks = [hdr]
        for t_ln in toc_lines:
            chunks.append(t_ln + "\n")
        chunks.append('"""\n\nfrom __future__ import annotations\n\n')

        cur_line = sum(c.count("\n") for c in chunks)
        out_toc: List[str] = []
        for idx, (rel_p, desc, code, body) in enumerate(module_data, 1):
            banner = (
                f"# {'=' * 86}\n"
                f"# [{idx:02d}/{len(module_data):02d}] MODULE: {rel_p}\n"
                f"# PURPOSE: {desc}\n"
                f"# {'=' * 86}\n\n"
            )
            start_ln = cur_line + 1
            end_ln = cur_line + banner.count("\n") + body.count("\n")
            raw_bytes = len(code.encode("utf-8"))
            out_toc.append(
                f"  [{idx:02d}] {rel_p} (Lines {start_ln:,} - {end_ln:,} | {raw_bytes:,} B) :: {desc}"
            )
            chunks.append(banner)
            chunks.append(body)
            cur_line = end_ln
        return "".join(chunks), out_toc

    placeholder = [f"  [{i:02d}] {r} :: {d}" for i, (r, d, _, _) in enumerate(module_data, 1)]
    _, toc1 = _pass(placeholder)
    final_text, toc2 = _pass(toc1)
    assert toc1 == toc2, "TOC line numbers shifted between passes!"
    return final_text, toc2


def main() -> None:
    all_modules = CORE_V393_MODULES + ALPHA124_EXPANSION_MODULES + EXP316_MODULES + HARVESTER_TEST_MODULES
    full_text, full_toc = assemble_bundle(
        title="DOMINUS POLYMARKET COMPLETE UNIFIED CODEBASE (v4.0 FULL LIVE + ALPHA-124 11-SLEEVE EDITION)",
        subtitle="100% Un-Truncated Source Code, Mathematical Oracles, Execution Stack, Systemd Units & Unit Tests",
        modules=all_modules,
    )
    # Validate syntax & bytecode across the concatenated header and every formatted module chunk
    # (compiling a single 16+ MB monolithic AST scales quadratically in CPython's PEG parser/symtable).
    hdr_end = full_text.find("# " + ("=" * 86))
    if hdr_end > 0:
        ast.parse(full_text[:hdr_end], filename="polymarket_full_codebase_v4_header.py")
    for rel_p, _ in all_modules:
        raw_code = (PIPELINE_ROOT / rel_p).read_text(encoding="utf-8", errors="replace")
        formatted_chunk = format_unstripped_module(rel_p, raw_code)
        compile("from __future__ import annotations\n" + formatted_chunk, rel_p, "exec")
    FULL_OUTPUT_PY.write_text(full_text, encoding="utf-8", newline="\n")
    FULL_OUTPUT_TXT.write_text(full_text, encoding="utf-8", newline="\n")

    a124_mods = [("systemd/polymarket-alpha124-shadow.service", "Alpha-124 Unified Shadow systemd Unit")] + ALPHA124_EXPANSION_MODULES
    a124_text, a124_toc = assemble_bundle(
        title="DOMINUS POLYMARKET ALPHA-124 EXPANSION + PROJECTIONS + TESTS (COMPANION BUNDLE)",
        subtitle="Pairs with polymarket_all_in_one.txt (no artificial size cap per D-016)",
        modules=a124_mods,
    )
    compile(a124_text, "polymarket_alpha124_all_in_one.py", "exec")
    a124_bytes = len(a124_text.encode("utf-8"))
    ALPHA124_OUTPUT_PY.write_text(a124_text, encoding="utf-8", newline="\n")
    ALPHA124_OUTPUT_TXT.write_text(a124_text, encoding="utf-8", newline="\n")

    full_bytes = FULL_OUTPUT_PY.stat().st_size
    print(f"SUCCESS [1/2]: {FULL_OUTPUT_PY.name} & {FULL_OUTPUT_TXT.name}")
    print(f"  - Modules: {len(all_modules)} | Lines: {len(full_text.splitlines()):,} | Size: {full_bytes:,} B ({full_bytes / 1_000_000:.3f} MB)")
    print(f"SUCCESS [2/2]: {ALPHA124_OUTPUT_PY.name} & {ALPHA124_OUTPUT_TXT.name}")
    print(f"  - Modules: {len(a124_toc)} | Lines: {len(a124_text.splitlines()):,} | Size: {a124_bytes:,} B ({a124_bytes / 1_000_000:.3f} MB)")


if __name__ == "__main__":
    main()
