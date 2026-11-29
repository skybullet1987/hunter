"""
Unit Tests for Directional Alpha Statistical Validation & Anti-Overfitting Suite
(`tests/test_directional_alpha_validation.py`).

Verifies analytical reference identities and adversarial edge cases across:
  - 3-way chronological split with open-contract boundary purging & embargoing,
  - Event-cluster bootstrap CIs (`B >= 2,000`) vs naive i.i.d. correlation inflation (`RT-06`),
  - Benjamini-Hochberg FDR, Holm-Bonferroni FWER, and Bailey-Lopez de Prado DSR,
  - `CPCV(6, 2)` + `PBO` overfitting detection and `±20%/±50%` parameter perturbation cliffs,
  - `1.0x/1.5x/2.0x/3.0x` transaction-cost stress & exact break-even bps,
  - Mandatory baselines (Market Zero-Edge, Naive Buy-NO, Buy-Favorite, Random Entry),
  - Leakage detectors (`RT-01` post-clinch, `RT-02` midpoint fabrication, `RT-03` missing fees),
  - All 16 Section 5 profitability metrics, combined portfolio `15%` cluster cap, and
    strict 5-label Deliverable C classification gated on `@red-team` sign-off.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import math
import random
from pathlib import Path
import sys
import unittest

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from src.directional_alpha.statistical_validation import (
    DEFAULT_GLOBAL_TRAIN_END_TS,
    DEFAULT_GLOBAL_VAL_END_TS,
    DELIVERABLE_C_LABELS,
    StrategyCandidateInput,
    TradeObservation,
    benjamini_hochberg_fdr,
    classify_strategy_deliverable_c,
    cluster_bootstrap_ci,
    compute_cpcv_and_pbo,
    compute_section5_metrics,
    deflated_sharpe_ratio,
    detect_leakage_and_integrity_violations,
    evaluate_combined_portfolio,
    evaluate_cost_stress_and_breakeven,
    evaluate_parameter_stability_surface,
    evaluate_simple_baselines,
    expected_max_sharpe_null,
    holm_bonferroni_correction,
    normalize_trade_record,
    purged_three_way_split,
    reprice_trades_under_2026_v2_fee_regime,
    sample_moments_skew_kurtosis,
    validate_all_candidates_and_build_leaderboard,
)


def _make_trade(
    idx: int,
    *,
    strategy_id: str = "STRAT_A",
    event_id: str = "EVT_1",
    category: str = "Politics",
    entry_ts: float = 1_700_000_000.0,
    exit_ts: float = 1_700_003_600.0,
    side: str = "NO",
    entry_price: float = 0.80,
    market_mid: float = 0.79,
    model_prob: float = 0.88,
    won: int = 1,
    notional_usd: float = 10.0,
    fees_usd: float = 0.0,
    spread_slip_usd: float = 0.125,
    clinch_ts: float | None = None,
    fee_rate_bps: float = 0.0,
    data_quality_class: str = "OBSERVED_EXECUTABLE_L2",
) -> TradeObservation:
    shares = notional_usd / entry_price
    exit_px = 1.0 if won == 1 else 0.0
    gross = shares * (exit_px - market_mid)
    net = gross - fees_usd - spread_slip_usd
    return normalize_trade_record(
        {
            "trade_id": f"{strategy_id}_T{idx:04d}",
            "strategy_id": strategy_id,
            "market_id": f"MKT_{idx:04d}",
            "event_id": event_id,
            "category": category,
            "side": side,
            "exit_type": "SETTLEMENT",
            "entry_ts": entry_ts,
            "exit_ts": exit_ts,
            "entry_price": entry_price,
            "exit_price": exit_px,
            "market_mid_entry": market_mid,
            "model_prob_entry": model_prob,
            "outcome_binary": won,
            "notional_usd": notional_usd,
            "shares": shares,
            "gross_pnl_usd": gross,
            "fees_usd": fees_usd,
            "spread_slippage_cost_usd": spread_slip_usd,
            "net_pnl_usd": net,
            "available_depth_usd": 400.0,
            "clinch_ts": clinch_ts,
            "fee_rate_bps": fee_rate_bps,
            "data_quality_class": data_quality_class,
        }
    )


class TestDirectionalAlphaValidation(unittest.TestCase):
    def test_purged_three_way_split_eliminates_boundary_leakage(self) -> None:
        base_ts = 1_750_000_000.0
        trades = []
        for i in range(40):
            t_in = base_ts + i * 3600.0
            # Make trade 19 (at train_end_ts) stay open for 10 hours across the Train->Val boundary!
            # Make trade 29 (at val_end_ts) stay open for 10 hours across the Val->Holdout boundary!
            dur = 36000.0 if i in (18, 19, 28, 29) else 1800.0
            trades.append(
                _make_trade(
                    i,
                    event_id=f"EV_{i}",
                    entry_ts=t_in,
                    exit_ts=t_in + dur,
                )
            )

        res = purged_three_way_split(trades, train_frac=0.50, val_frac=0.25, embargo_sec=3600.0)
        self.assertTrue(res.zero_boundary_overlap)
        self.assertGreaterEqual(res.purged_train_val_count, 2)
        self.assertGreaterEqual(res.purged_val_holdout_count, 2)
        # Strict inequality checks: zero Train trade exits after train_end_ts; zero Val trade exits after val_end_ts
        for t in res.train:
            self.assertLessEqual(t.exit_ts, res.train_end_ts)
        for t in res.validation:
            self.assertGreaterEqual(t.entry_ts, res.train_end_ts + 3600.0)
            self.assertLessEqual(t.exit_ts, res.val_end_ts)
        for t in res.holdout:
            self.assertGreaterEqual(t.entry_ts, res.val_end_ts + 3600.0)

    def test_cluster_bootstrap_catches_intra_event_correlation_inflation(self) -> None:
        # 4 macro events, 25 correlated contracts per event = 100 trades!
        # 3 events win (+1.0 net per contract) and 1 event loses (-2.2 net per contract): total = +20.0
        # Naive i.i.d. sees N=100 with low per-trade SE; cluster bootstrap sees K=4 events!
        trades = []
        base_ts = 1_750_000_000.0
        idx = 0
        for ev_idx, won_flag in enumerate((1, 1, 1, 0)):
            for _k in range(25):
                idx += 1
                trades.append(
                    _make_trade(
                        idx,
                        event_id=f"ELECTION_{ev_idx}",
                        category="Politics",
                        entry_ts=base_ts + ev_idx * 86400.0,
                        exit_ts=base_ts + ev_idx * 86400.0 + 7200.0,
                        entry_price=0.72,
                        market_mid=0.71,
                        model_prob=0.80,
                        won=won_flag,
                        notional_usd=10.0,
                        spread_slip_usd=0.14,
                    )
                )

        ci = cluster_bootstrap_ci(trades, n_boot=2500, seed=42)
        self.assertEqual(ci["n_trades"], 100)
        self.assertEqual(ci["n_clusters"], 4)
        # Cluster SE must be ~sqrt(25) = 5.0x larger than naive i.i.d. SE!
        self.assertGreater(ci["se_inflation_vs_iid"], 4.2)
        # With only 4 clusters (one large loser), 95% cluster CI lower bound MUST be negative (< 0)!
        self.assertLess(ci["total_net_pnl_ci95"][0], 0.0)

    def test_benjamini_hochberg_and_holm_analytical_reference(self) -> None:
        p_vals = {
            "H1": 0.001,
            "H2": 0.008,
            "H3": 0.039,
            "H4": 0.041,
            "H5": 0.200,
        }
        bh = benjamini_hochberg_fdr(p_vals, alpha=0.05, total_trials_m=5)
        # Exact analytical BH step-up q-values:
        # H5: 0.200 * 5/5 = 0.200
        # H4: min(0.200, 0.041 * 5/4) = 0.05125
        # H3: min(0.05125, 0.039 * 5/3 = 0.065) = 0.05125
        # H2: min(0.05125, 0.008 * 5/2 = 0.020) = 0.020
        # H1: min(0.020, 0.001 * 5/1 = 0.005) = 0.005
        self.assertAlmostEqual(bh["H1"]["bh_q_value"], 0.005, places=6)
        self.assertAlmostEqual(bh["H2"]["bh_q_value"], 0.020, places=6)
        self.assertAlmostEqual(bh["H3"]["bh_q_value"], 0.05125, places=6)
        self.assertAlmostEqual(bh["H4"]["bh_q_value"], 0.05125, places=6)
        self.assertAlmostEqual(bh["H5"]["bh_q_value"], 0.200, places=6)
        self.assertTrue(bh["H1"]["passes_fdr"])
        self.assertTrue(bh["H2"]["passes_fdr"])
        self.assertFalse(bh["H3"]["passes_fdr"])

        holm = holm_bonferroni_correction(p_vals, alpha=0.05, total_trials_m=5)
        # Exact Holm step-down adjusted p-values:
        # H1: 0.001 * 5 = 0.005
        # H2: max(0.005, 0.008 * 4 = 0.032) = 0.032
        # H3: max(0.032, 0.039 * 3 = 0.117) = 0.117
        # H4: max(0.117, 0.041 * 2 = 0.082) = 0.117
        # H5: max(0.117, 0.200 * 1 = 0.200) = 0.200
        self.assertAlmostEqual(holm["H1"]["holm_adjusted_p"], 0.005, places=6)
        self.assertAlmostEqual(holm["H2"]["holm_adjusted_p"], 0.032, places=6)
        self.assertAlmostEqual(holm["H3"]["holm_adjusted_p"], 0.117, places=6)
        self.assertAlmostEqual(holm["H4"]["holm_adjusted_p"], 0.117, places=6)
        self.assertAlmostEqual(holm["H5"]["holm_adjusted_p"], 0.200, places=6)

    def test_deflated_sharpe_ratio_mertens_se_skew_and_trial_penalty(self) -> None:
        rng = random.Random(12345)
        # Large near-Gaussian sample: skew ~ 0, Pearson kurtosis ~ 3.0
        gauss_rets = [rng.gauss(0.25, 1.0) for _ in range(500)]
        mu, sd, skew, kurt = sample_moments_skew_kurtosis(gauss_rets)
        sr = mu / sd
        expected_se = math.sqrt((1.0 - skew * sr + 0.25 * (kurt - 1.0) * sr * sr) / 499.0)

        dsr_single = deflated_sharpe_ratio(gauss_rets, num_trials_m=1)
        self.assertAlmostEqual(dsr_single["sharpe_std_error"], expected_se, places=5)
        self.assertEqual(dsr_single["expected_max_null_sr0"], 0.0)
        self.assertGreater(dsr_single["dsr"], 0.999)

        # Penalize across M = 500 trials: SR_0 rises and DSR drops strictly
        dsr_500 = deflated_sharpe_ratio(gauss_rets[:60], num_trials_m=500)
        dsr_1_short = deflated_sharpe_ratio(gauss_rets[:60], num_trials_m=1)
        self.assertGreater(expected_max_sharpe_null(500, 0.15), expected_max_sharpe_null(10, 0.15))
        self.assertLess(dsr_500["dsr"], dsr_1_short["dsr"])

        # Negative-skew wipeout return stream (19 small wins of +0.05, 1 wipeout of -0.80 -> negative skew, high kurtosis)
        neg_skew_rets = ([0.05] * 19 + [-0.80]) * 4  # 80 observations
        _, _, sk_neg, ku_neg = sample_moments_skew_kurtosis(neg_skew_rets)
        self.assertLess(sk_neg, -3.0)
        self.assertGreater(ku_neg, 12.0)
        dsr_wipeout = deflated_sharpe_ratio(neg_skew_rets, num_trials_m=50)
        self.assertLess(dsr_wipeout["dsr"], 0.25)

    def test_cpcv_and_pbo_distinguish_true_alpha_from_noise_mining(self) -> None:
        base_ts = 1_750_000_000.0
        rng = random.Random(2026)

        # Pure noise: 10 zero-mean random variants across 120 time steps -> PBO should sit near 0.50 (>= 0.25)
        noise_variants = {}
        for v in range(10):
            seq = []
            for i in range(120):
                won = 1 if rng.random() < 0.50 else 0
                seq.append(
                    _make_trade(
                        i,
                        strategy_id=f"NOISE_{v}",
                        event_id=f"NEV_{i}",
                        entry_ts=base_ts + i * 7200.0,
                        exit_ts=base_ts + i * 7200.0 + 1800.0,
                        entry_price=0.50,
                        market_mid=0.50,
                        model_prob=0.50,
                        won=won,
                        spread_slip_usd=0.05,
                    )
                )
            noise_variants[f"NOISE_{v}"] = seq

        cpcv_noise = compute_cpcv_and_pbo(noise_variants, n_groups=6, k_test_groups=2, embargo_sec=3600.0)
        self.assertEqual(cpcv_noise["n_combinations"], 15)
        self.assertIsNotNone(cpcv_noise["pbo"])
        self.assertGreaterEqual(cpcv_noise["pbo"], 0.25)

        # True dominant alpha variant vs 5 inferior variants -> IS winner consistently ranks top OOS (PBO == 0.0)
        signal_variants = dict(noise_variants)
        strong_seq = []
        for i in range(120):
            won = 1 if (i % 5 != 0) else 0  # 80% true win rate at 0.55 ask!
            strong_seq.append(
                _make_trade(
                    i,
                    strategy_id="TRUE_ALPHA",
                    event_id=f"NEV_{i}",
                    entry_ts=base_ts + i * 7200.0,
                    exit_ts=base_ts + i * 7200.0 + 1800.0,
                    entry_price=0.55,
                    market_mid=0.54,
                    model_prob=0.80,
                    won=won,
                    spread_slip_usd=0.10,
                )
            )
        signal_variants["TRUE_ALPHA"] = strong_seq
        cpcv_sig = compute_cpcv_and_pbo(signal_variants, n_groups=6, k_test_groups=2, embargo_sec=3600.0)
        self.assertEqual(cpcv_sig["pbo"], 0.0)
        self.assertEqual(cpcv_sig["prob_oos_loss"], 0.0)

    def test_cost_stress_breakeven_and_leakage_detectors(self) -> None:
        # 10 trades: notional=$10, gross=$1.50, fees=$0.10, spread_slip=$0.40 -> net_1x = $1.00/trade ($10 total on $100 notional)
        trades = [
            normalize_trade_record(
                {
                    "trade_id": f"C_{i}",
                    "strategy_id": "COST_TEST",
                    "market_id": f"M_{i}",
                    "event_id": f"E_{i}",
                    "category": "Weather",
                    "side": "NO",
                    "entry_ts": 1_750_000_000.0 + i * 86400.0,
                    "exit_ts": 1_750_000_000.0 + i * 86400.0 + 3600.0,
                    "entry_price": 0.50,
                    "exit_price": 1.0,
                    "market_mid_entry": 0.48,
                    "model_prob_entry": 0.65,
                    "outcome_binary": 1,
                    "notional_usd": 10.0,
                    "shares": 20.0,
                    "gross_pnl_usd": 1.50,
                    "fees_usd": 0.10,
                    "spread_slippage_cost_usd": 0.40,
                    "net_pnl_usd": 1.00,
                    "data_quality_class": "OBSERVED_EXECUTABLE_L2",
                }
            )
            for i in range(10)
        ]
        cost = evaluate_cost_stress_and_breakeven(trades)
        # Net(1.0x) = 10.0; Net(2.0x) = 10*(1.50 - 0.10 - 0.80) = 6.0; Net(3.0x) = 10*(1.50 - 0.10 - 1.20) = 2.0
        self.assertAlmostEqual(cost["stress_grid"]["1.0x"]["net_pnl_usd"], 10.0, places=4)
        self.assertAlmostEqual(cost["stress_grid"]["2.0x"]["net_pnl_usd"], 6.0, places=4)
        self.assertAlmostEqual(cost["stress_grid"]["3.0x"]["net_pnl_usd"], 2.0, places=4)
        # Break-even spread multiplier: (15.0 - 1.0) / 4.0 = 3.50x; extra slippage = ($10 / $100) * 10,000 = 1000 bps
        self.assertAlmostEqual(cost["breakeven_spread_multiplier"], 3.50, places=4)
        self.assertAlmostEqual(cost["breakeven_extra_slippage_bps"], 1000.0, places=3)

        # Integrity / Leakage Checks (RT-01, RT-02, RT-03)
        leaky_trade = _make_trade(
            99,
            entry_ts=1_750_010_000.0,
            exit_ts=1_750_020_000.0,
            clinch_ts=1_750_005_000.0,  # Entered AFTER public clinch!
            entry_price=0.50,
            market_mid=0.50,
            spread_slip_usd=0.0,
            fees_usd=0.0,
            fee_rate_bps=200.0,
            data_quality_class="OBSERVED_TRADE_OR_CLOB_SERIES",
        )
        viols = detect_leakage_and_integrity_violations([leaky_trade])
        self.assertTrue(any("RT01_POST_CLINCH_LOOKAHEAD" in v for v in viols))
        self.assertTrue(any("RT02_ZERO_FRICTION_MIDPOINT_FABRICATION" in v for v in viols))
        self.assertTrue(any("RT03_FEE_ENABLED_TAKER_ZERO_FEE" in v for v in viols))

    def test_parameter_perturbation_cliff_and_baselines(self) -> None:
        base_ts = 1_750_000_000.0

        def _spike_evaluator(params: dict[str, float]) -> list[TradeObservation]:
            #Profitable ONLY at exact z == 1.0; loses money on ±20% neighbors!
            is_center = abs(params["z"] - 1.0) < 0.05
            return [
                _make_trade(
                    i,
                    event_id=f"S_{i}",
                    entry_ts=base_ts + i * 3600.0,
                    exit_ts=base_ts + i * 3600.0 + 900.0,
                    won=1 if is_center else 0,
                )
                for i in range(15)
            ]

        stab = evaluate_parameter_stability_surface({"z": 1.0}, _spike_evaluator)
        self.assertTrue(stab["is_spike_overfit"])

        # Baselines verification on skilled strategy
        skilled_trades = [
            _make_trade(
                i,
                event_id=f"B_{i}",
                entry_ts=base_ts + i * 86400.0,
                exit_ts=base_ts + i * 86400.0 + 3600.0,
                side="NO",
                entry_price=0.62,
                market_mid=0.60,
                model_prob=0.82,
                won=1 if (i % 5 != 0) else 0,
                spread_slip_usd=0.20,
            )
            for i in range(40)
        ]
        base_cmp = evaluate_simple_baselines(skilled_trades, random_mc_draws=300, seed=7)
        self.assertGreater(base_cmp["strategy_vs_market_scoring"]["brier_skill_score"], 0.05)
        self.assertGreater(base_cmp["strategy_vs_market_scoring"]["log_loss_improvement"], 0.02)
        self.assertTrue(base_cmp["random_entry_cost_drag"]["beats_random_95pct"])

    def test_end_to_end_leaderboard_and_red_team_hard_gate(self) -> None:
        base_ts = 1_740_000_000.0
        strong_trades = []
        for i in range(160):
            # 160 independent daily weather/politics/economics clusters across 5+ months
            won = 1 if (i % 4 != 0) else 0  # 75% WR buying at 0.56 ask (0.55 mid) -> positive net EV & 1.5x cost survival
            cat = ("Weather", "Politics", "Economics", "Sports")[i % 4]
            strong_trades.append(
                _make_trade(
                    i,
                    strategy_id="STRAT_STRONG",
                    event_id=f"IND_EVENT_{i:04d}",
                    category=cat,
                    entry_ts=base_ts + i * 43200.0,
                    exit_ts=base_ts + i * 43200.0 + 7200.0,
                    side="NO",
                    entry_price=0.56,
                    market_mid=0.55,
                    model_prob=0.75,
                    won=won,
                    notional_usd=10.0,
                    spread_slip_usd=0.18,
                )
            )

        losing_trades = [
            _make_trade(
                i,
                strategy_id="STRAT_LOSER",
                event_id=f"LOSE_EVENT_{i:04d}",
                category="Crypto",
                entry_ts=base_ts + i * 43200.0,
                exit_ts=base_ts + i * 43200.0 + 3600.0,
                side="YES",
                entry_price=0.60,
                market_mid=0.58,
                model_prob=0.65,
                won=1 if (i % 3 == 0) else 0,
                notional_usd=10.0,
                fees_usd=0.25,
                spread_slip_usd=0.33,
                fee_rate_bps=150.0,
            )
            for i in range(120)
        ]

        # 1. With red_team_status="PENDING", STRAT_STRONG MUST NOT be classified as "Validated out of sample"!
        cand_pending = StrategyCandidateInput(
            strategy_id="STRAT_STRONG",
            family="Calibration",
            pillar="Pillar 2",
            description="Calibrated domain forecast vs crowd",
            mechanism="PROBABILITY_EDGE",
            trades=strong_trades,
            red_team_status="PENDING",
            num_internal_variants_tested=4,
        )
        cand_loser = StrategyCandidateInput(
            strategy_id="STRAT_LOSER",
            family="FeeChurn",
            pillar="Pillar 1",
            description="High-fee taker momentum",
            mechanism="TRADING_EDGE",
            trades=losing_trades,
            red_team_status="CLEARED",
            num_internal_variants_tested=4,
        )
        cand_await = StrategyCandidateInput(
            strategy_id="STRAT_AWAIT",
            family="ExternalFeed",
            pillar="Pillar 2",
            description="Unpopulated archive hypothesis",
            mechanism="PROBABILITY_EDGE",
            trades=[],
            awaiting_data=True,
        )

        lb_pending = validate_all_candidates_and_build_leaderboard(
            [cand_pending, cand_loser, cand_await],
            embargo_sec=3600.0,
            n_boot=2000,
        )
        by_id_pending = {e["strategy_id"]: e for e in lb_pending["leaderboard"]}
        self.assertEqual(by_id_pending["STRAT_STRONG"]["classification"], "Promising but preliminary")
        self.assertEqual(by_id_pending["STRAT_LOSER"]["classification"], "Rejected")
        self.assertEqual(by_id_pending["STRAT_AWAIT"]["classification"], "Awaiting data")

        # 2. Once @red-team clears STRAT_STRONG with zero fatal flaws, it graduates to "Validated out of sample"!
        cand_cleared = StrategyCandidateInput(
            strategy_id="STRAT_STRONG",
            family="Calibration",
            pillar="Pillar 2",
            description="Calibrated domain forecast vs crowd",
            mechanism="PROBABILITY_EDGE",
            trades=strong_trades,
            red_team_status="CLEARED",
            num_internal_variants_tested=4,
        )
        lb_cleared = validate_all_candidates_and_build_leaderboard(
            [cand_cleared, cand_loser, cand_await],
            embargo_sec=3600.0,
            n_boot=2000,
        )
        by_id_cleared = {e["strategy_id"]: e for e in lb_cleared["leaderboard"]}
        self.assertEqual(by_id_cleared["STRAT_STRONG"]["classification"], "Validated out of sample")
        for e in lb_cleared["leaderboard"]:
            self.assertIn(e["classification"], DELIVERABLE_C_LABELS)

        # Verify all 16 Section 5 keys exist on both strategy and combined portfolio
        s5 = by_id_cleared["STRAT_STRONG"]["combined_oos_metrics"]
        for req_key in (
            "gross_pnl_usd",
            "net_pnl_usd",
            "avg_net_profit_per_trade_usd",
            "win_rate",
            "avg_win_usd",
            "avg_loss_usd",
            "ev_per_trade_usd",
            "capital_utilization_pct",
            "profit_per_dollar_day",
            "max_drawdown_usd",
            "cvar_95_trade_usd",
            "sharpe_daily_annualized",
            "sortino_daily_annualized",
            "executable_opportunity_frequency_per_day",
            "available_capacity_per_trade_usd",
            "cluster_bootstrap_95ci",
            "oos_sample_size",
            "cost_sensitivity",
        ):
            self.assertIn(req_key, s5)

        # Verify combined portfolio 15% per-cluster cap enforcement on simultaneous correlated trades
        corr_trades = [
            _make_trade(1, strategy_id="S1", event_id="SAME_EVENT", entry_ts=base_ts, exit_ts=base_ts + 7200.0, notional_usd=60.0),
            _make_trade(2, strategy_id="S2", event_id="SAME_EVENT", entry_ts=base_ts + 10.0, exit_ts=base_ts + 7200.0, notional_usd=60.0),
        ]
        comb = evaluate_combined_portfolio(
            {"S1": [corr_trades[0]], "S2": [corr_trades[1]]},
            bankroll_usd=500.0,
            per_cluster_cap_frac=0.15,  # Max $75.00 total across SAME_EVENT!
        )
        self.assertEqual(comb["accepted_portfolio_trades"], 2)
        # First trade gets $60.00, second trade gets scaled down to remaining $15.00 ($60 + $15 = $75 <= 15% of $500)!
        self.assertLessEqual(comb["section5_metrics"]["oos_sample_size"]["n_clusters"], 1)

    def test_simulated_trade_no_side_polarity_and_v2_repricing(self) -> None:
        # Verify @strategy-lab SimulatedTrade dict normalization on NO side:
        # p_yes_market = 0.20 => NO side mid = 0.80; resolved_outcome_yes = 0 => NO won (outcome_binary = 1)
        sim_raw = {
            "strategy_id": "CORE_NO_LONGSHOT",
            "market_id": "mkt_901",
            "cluster_key": "EVT_WEATHER_2026_10_15",
            "category": "weather",
            "side": "NO",
            "exit_mode": "HOLD_TO_SETTLEMENT",
            "entry_ts": 1_760_500_000.0,
            "exit_ts": 1_760_540_000.0,
            "settlement_ts": 1_760_540_000.0,
            "p_yes_market": 0.20,
            "p_yes_model": 0.14,
            "pi_side_model": 0.86,
            "entry_ask": 0.81,
            "entry_exec_price": 0.815,
            "exit_exec_price": 1.0,
            "shares": 12.2699,
            "capital_committed_usd": 10.0,
            "resolved_outcome_yes": 0,
            "gross_pnl_usd": 12.2699 * (1.0 - 0.80),
            "total_fees_usd": 0.0,  # Simulate an undercharged fee record to test V2 repricing
            "total_slippage_usd": 12.2699 * (0.815 - 0.80),
            "net_pnl_usd": 12.2699 * (1.0 - 0.815),
            "available_capacity_usd": 145.0,
            "data_quality_class": "ESTIMATED_SPREAD_ADJUSTED",
        }
        obs = normalize_trade_record(sim_raw)
        self.assertEqual(obs.side, "NO")
        self.assertEqual(obs.outcome_binary, 1)
        self.assertAlmostEqual(obs.market_mid_entry, 0.80, places=5)
        self.assertAlmostEqual(obs.model_prob_entry, 0.86, places=5)
        self.assertAlmostEqual(obs.entry_price, 0.815, places=5)
        self.assertAlmostEqual(obs.available_depth_usd, 145.0, places=4)
        self.assertAlmostEqual(obs.gross_pnl_usd - obs.fees_usd - obs.spread_slippage_cost_usd, obs.net_pnl_usd, places=5)

        repriced, shortfall_usd, undercharged_cnt = reprice_trades_under_2026_v2_fee_regime([obs])
        # Weather V2 curved fee rate = 0.05 * 0.815 * (1 - 0.815) * shares > 0
        expected_fee = 12.2699 * 0.05 * 0.815 * (1.0 - 0.815)
        self.assertEqual(undercharged_cnt, 1)
        self.assertAlmostEqual(shortfall_usd, expected_fee, places=5)
        self.assertAlmostEqual(repriced[0].fees_usd, expected_fee, places=5)
        self.assertAlmostEqual(repriced[0].net_pnl_usd, obs.net_pnl_usd - expected_fee, places=5)

    def test_red_team_advisory2_min_lot_v2_sentinel_and_void_dispute_payouts(self) -> None:
        # 1. RT-09: Sub-5.0-share scaling rejection on $48.81 / small cluster cap at 85c entry price
        t_high_px = normalize_trade_record(
            {
                "trade_id": "T_85C",
                "strategy_id": "S_FAV",
                "market_id": "mkt_85c",
                "event_id": "EVT_85C",
                "category": "politics",
                "side": "NO",
                "entry_ts": 1_795_000_000.0,
                "exit_ts": 1_795_010_000.0,
                "entry_price": 0.85,
                "market_mid_entry": 0.84,
                "model_prob_entry": 0.90,
                "outcome_binary": 1.0,
                "notional_usd": 10.0,
                "shares": 10.0 / 0.85,
                "fees_usd": 0.06,
                "spread_slippage_cost_usd": 0.12,
            }
        )
        # With $20 bankroll and 15% cap ($3.00 max_cluster_usd), $3.00 / $0.85 = 3.52 shares < 5.0 CLOB min lot!
        comb_sub_lot = evaluate_combined_portfolio({"S_FAV": [t_high_px]}, bankroll_usd=20.0, per_cluster_cap_frac=0.15)
        self.assertEqual(comb_sub_lot["accepted_portfolio_trades"], 0)
        self.assertEqual(comb_sub_lot["skipped_min_lot"], 1)

        # With $48.81 bankroll and 15% cap ($7.321), $7.321 / $0.85 = 8.6129 -> quantized to exact 8.61 shares >= 5.0!
        comb_valid_lot = evaluate_combined_portfolio({"S_FAV": [t_high_px]}, bankroll_usd=48.807132, per_cluster_cap_frac=0.15)
        self.assertEqual(comb_valid_lot["accepted_portfolio_trades"], 1)
        self.assertAlmostEqual(comb_valid_lot["section5_metrics"]["gross_pnl_usd"], 8.61 * (1.0 - 0.84), places=3)

        # 2. RT-03: V2 `1000.0` sentinel (`base_fee = 1000`) uses 0.04 politics curve, NOT 0.10!
        t_sentinel = normalize_trade_record(
            {
                "trade_id": "T_V2_1000",
                "strategy_id": "S_POL",
                "market_id": "mkt_pol_v2",
                "event_id": "EVT_POL",
                "category": "politics",
                "side": "YES",
                "entry_ts": 1_795_000_000.0,
                "exit_ts": 1_795_020_000.0,
                "entry_price": 0.51,
                "market_mid_entry": 0.50,
                "model_prob_entry": 0.60,
                "outcome_binary": 1.0,
                "notional_usd": 10.20,
                "shares": 20.0,
                "fees_usd": 0.0,
                "taker_base_fee_bps": 1000.0,
            }
        )
        rep_pol, pol_shortfall, _ = reprice_trades_under_2026_v2_fee_regime([t_sentinel])
        self.assertAlmostEqual(pol_shortfall, 20.0 * 0.04 * 0.51 * 0.49, places=5)
        base_pol = evaluate_simple_baselines(rep_pol)
        # Naive Buy-NO at ask_c = 0.51 for $10.20 => 20 shares, loses $10.20 + 0.04*20*0.51*0.49 = -$10.3999 (NOT 0.10 fee -$10.4999)
        self.assertAlmostEqual(
            base_pol["naive_unconditional_buy_no"]["net_pnl_usd"],
            -(10.20 + 20.0 * 0.04 * 0.51 * 0.49),
            places=3,
        )

        # 3. RT-04 / RT-14: Continuous 0.50 void & 0.00 UMA disputed floor payouts
        t_void = normalize_trade_record(
            {
                "trade_id": "T_VOID",
                "market_id": "mkt_void",
                "category": "sports",
                "side": "YES",
                "entry_price": 0.90,
                "market_mid_entry": 0.89,
                "model_prob_entry": 0.92,
                "resolved_outcome_yes": -1,
                "is_void_or_50_50": True,
                "notional_usd": 9.0,
                "shares": 10.0,
            }
        )
        t_disp = normalize_trade_record(
            {
                "trade_id": "T_DISP",
                "market_id": "mkt_disp",
                "category": "weather",
                "side": "NO",
                "entry_price": 0.80,
                "market_mid_entry": 0.79,
                "model_prob_entry": 0.85,
                "resolved_outcome_yes": -1,
                "is_disputed_or_frozen": True,
                "notional_usd": 8.0,
                "shares": 10.0,
            }
        )
        self.assertAlmostEqual(t_void.outcome_binary or 0.0, 0.50, places=5)
        self.assertTrue(t_void.is_void_50_50)
        self.assertAlmostEqual(t_disp.outcome_binary if t_disp.outcome_binary is not None else -1.0, 0.0, places=5)
        self.assertTrue(t_disp.uma_disputed)

        base_vd = evaluate_simple_baselines([t_void, t_disp])
        self.assertEqual(base_vd["market_implied_zero_edge"]["n_settled"], 2)
        # Buying the 89c YES favorite on a 50-50 void AND 79c NO favorite on a 0.0 dispute BOTH lose money!
        self.assertLess(base_vd["naive_unconditional_buy_favorite"]["net_pnl_usd"], 0.0)
        # On a standalone UMA-disputed market, BOTH Buy-NO and Buy-Favorite pay 0.00 conservative floor!
        base_disp_only = evaluate_simple_baselines([t_disp])
        self.assertLess(base_disp_only["naive_unconditional_buy_no"]["net_pnl_usd"], 0.0)
        self.assertLess(base_disp_only["naive_unconditional_buy_favorite"]["net_pnl_usd"], 0.0)
        self.assertGreater(DEFAULT_GLOBAL_VAL_END_TS, DEFAULT_GLOBAL_TRAIN_END_TS)

    def test_heterogeneous_cluster_size_z_standardized_dsr_rt14(self) -> None:
        # Regression test for FIND-RT14-001: tiny-sample (G=5) zero-loss trials with extreme raw SR
        # must NOT inflate cross-trial Var[{SR_m}] and crush DSR to 0.0 on a powered G=120 t~3.5 strategy!
        base_ts = 1_780_000_000.0
        rng = random.Random(20261114)
        powered_trades = []
        for idx in range(200):
            t0 = base_ts + idx * 100_000.0
            win = (idx % 10) not in (2, 7)  # 80% win rate -> strong t-stat on ~100 OOS clusters
            powered_trades.append(
                _make_trade(
                    idx,
                    strategy_id="POWERED_HOLD",
                    event_id=f"EVT_POW_{idx}",
                    entry_ts=t0,
                    exit_ts=t0 + 3600.0,
                    entry_price=0.52,
                    market_mid=0.50,
                    model_prob=0.72,
                    won=1 if win else 0,
                    notional_usd=10.0,
                    fees_usd=0.05,
                    spread_slip_usd=0.10,
                )
            )
        tiny_outlier_trades = []
        for idx in range(10):
            t0 = base_ts + idx * 2_000_000.0
            # Tiny OOS sample (G=5) with nearly constant +$9.00 wins -> raw per-cluster SR ~ +40.0!
            tiny_outlier_trades.append(
                _make_trade(
                    500 + idx,
                    strategy_id="TINY_G5_OUTLIER",
                    event_id=f"EVT_TINY_{idx}",
                    entry_ts=t0,
                    exit_ts=t0 + 3600.0,
                    entry_price=0.51 + rng.uniform(0.0, 0.002),
                    market_mid=0.50,
                    model_prob=0.95,
                    won=1,
                    notional_usd=10.0,
                    fees_usd=0.02,
                    spread_slip_usd=0.05,
                )
            )
        noise_cands = []
        for k in range(12):
            nt = []
            for idx in range(60):
                t0 = base_ts + idx * 330_000.0
                nt.append(
                    _make_trade(
                        1000 + k * 100 + idx,
                        strategy_id=f"NOISE_{k}",
                        event_id=f"EVT_N_{k}_{idx}",
                        entry_ts=t0,
                        exit_ts=t0 + 3600.0,
                        entry_price=0.51,
                        market_mid=0.50,
                        model_prob=0.52,
                        won=1 if rng.random() < 0.50 else 0,
                        notional_usd=10.0,
                        fees_usd=0.05,
                        spread_slip_usd=0.10,
                    )
                )
            noise_cands.append(StrategyCandidateInput(strategy_id=f"NOISE_{k}", family="NOISE", pillar="P1", mechanism="HOLD", description="noise", trades=nt))

        lb = validate_all_candidates_and_build_leaderboard(
            [
                StrategyCandidateInput(
                    strategy_id="POWERED_HOLD",
                    family="SHOCK",
                    pillar="P3",
                    mechanism="HOLD",
                    description="powered",
                    trades=powered_trades,
                    red_team_status="CLEARED",
                ),
                StrategyCandidateInput(
                    strategy_id="TINY_G5_OUTLIER",
                    family="WEATHER",
                    pillar="P2",
                    mechanism="HOLD",
                    description="tiny",
                    trades=tiny_outlier_trades,
                    red_team_status="CLEARED",
                ),
                *noise_cands,
            ],
            embargo_sec=600.0,
            n_boot=400,
            seed=77,
        )
        by_id = {r["strategy_id"]: r for r in lb["leaderboard"]}
        dsr_pow = by_id["POWERED_HOLD"]["multiple_testing"]["deflated_sharpe_ratio"]["dsr"]
        self.assertGreater(dsr_pow, 0.85)


if __name__ == "__main__":
    unittest.main()
