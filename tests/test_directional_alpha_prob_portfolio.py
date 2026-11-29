"""Unit tests for Agent C (`probability_and_payoff.py`) & Agent G (`portfolio_allocation.py`).

Verifies analytical identities, proper scoring decompositions, anti-fabrication guards,
uncertainty-penalized Kelly monotonicity, Polymarket 5-share/$1 lot quantization,
L2 depth capacity concavity, and Train->OOS multi-strategy portfolio optimization.
Compatible with pure Python 3.12 stdlib (`unittest.TestCase`, zero numpy/pandas).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import math
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.append(str(SRC_DIR))

from directional_alpha.portfolio_allocation import (
    DOMINUS_TIER1_CASH_USD,
    DOMINUS_TIER2_CASH_USD,
    DOMINUS_TIER3_CASH_USD,
    StrategyArchetypeSpec,
    compute_strategy_capacity_curve,
    compute_unconditional_and_tail_correlations,
    evaluate_oos_multi_strategy_combination,
    optimize_strategy_weights_qp,
    quantize_and_cap_order,
    simulate_account_tier_monte_carlo,
    solve_exact_discrete_kelly,
    uncertainty_penalized_kelly_binary,
    uncertainty_penalized_kelly_scenarios,
)
from directional_alpha.probability_and_payoff import (
    ExitScenario,
    brier_score,
    brier_skill_score,
    compare_hold_vs_exit,
    compute_polymarket_fee_per_share,
    estimate_epistemic_uncertainty,
    evaluate_barrier_trading_edge,
    evaluate_forecast_calibration,
    evaluate_hold_to_settlement,
    evaluate_pre_resolution_exit,
    expected_calibration_error,
    log_loss,
    log_loss_skill_score,
    optimal_dynamic_exit_rule,
    optimal_entry_threshold,
    resolve_side_probability,
)


class TestProbabilityAndPayoffEngine(unittest.TestCase):
    """Tests Agent C mathematical valuation, scoring, and stopping rules."""

    def test_yes_and_no_hold_to_settlement_identities(self) -> None:
        # YES side exact gross formula: p_true*(1 - p_ask) - (1 - p_true)*p_ask == p_true - p_ask
        val_yes = evaluate_hold_to_settlement(
            p_yes_true=0.64,
            entry_price=0.55,
            lockup_days=3.0,
            side="YES",
            fee_rate=0.0,
            p_uma_dispute=0.0,
            r_opp_per_day=0.0,
        )
        self.assertAlmostEqual(val_yes.gross_probability_edge_per_share, 0.09, places=9)
        self.assertAlmostEqual(val_yes.ev_cash_per_share, 0.09, places=9)
        self.assertAlmostEqual(val_yes.profit_per_dollar_day_cash, (0.09 / 0.55) / 3.0, places=9)

        # NO side symmetric formula: q_true - q_ask where q_true = 1 - p_true
        # If p_yes_true = 0.18 -> q_no_true = 0.82; buying NO at 0.74 -> gross edge = +0.08
        val_no = evaluate_hold_to_settlement(
            p_yes_true=0.18,
            entry_price=0.74,
            lockup_days=2.0,
            side="NO",
            fee_rate=0.0,
            p_uma_dispute=0.005,
            dispute_payout_per_share=0.0,
            dispute_extra_lockup_days=7.0,
            r_opp_per_day=0.005,
        )
        self.assertAlmostEqual(val_no.q_no_true, 0.82, places=9)
        self.assertAlmostEqual(val_no.gross_probability_edge_per_share, 0.08, places=9)
        # UMA dispute haircut reduces expected payout by 0.005 * 0.82 = 0.0041
        self.assertAlmostEqual(val_no.uma_dispute_haircut_per_share, 0.0041, places=9)
        self.assertLess(val_no.ev_econ_per_share, val_no.ev_cash_per_share)

    def test_negated_contract_semantics_and_midpoint_guard(self) -> None:
        # "Will X NOT happen?" where P(X happens) = 0.70 -> P(YES) = 0.30, P(NO) = 0.70
        pi_yes, p_yes, q_no = resolve_side_probability(0.70, side="YES", question_is_negated=True)
        self.assertAlmostEqual(pi_yes, 0.30, places=9)
        self.assertAlmostEqual(p_yes, 0.30, places=9)
        self.assertAlmostEqual(q_no, 0.70, places=9)

        # RT-02: Midpoint fill fabrication without half-spread must raise ValueError
        with self.assertRaises(ValueError):
            evaluate_hold_to_settlement(
                p_yes_true=0.60,
                entry_price=0.50,
                lockup_days=1.0,
                quote_is_midpoint=True,
                assumed_half_spread=0.0,
            )

    def test_negative_skew_tail_warning_on_95c_contracts(self) -> None:
        # RT-08: Buying 95c contract with 96.5% true win prob has severe negative skewness
        val_95 = evaluate_hold_to_settlement(
            p_yes_true=0.965,
            entry_price=0.95,
            lockup_days=1.0,
            side="YES",
            p_uma_dispute=0.002,
        )
        self.assertTrue(val_95.negative_skew_tail_warning)
        self.assertLess(val_95.payoff_skewness, -2.5)
        self.assertAlmostEqual(val_95.worst_case_loss_per_share, -0.95, places=6)

    def test_pre_resolution_exit_forbids_settlement_boundaries_and_reconciles_drag(self) -> None:
        # Passing binary 1.0 or 0.0 settlement endpoints into pre-resolution exit MUST fail
        with self.assertRaises(ValueError):
            evaluate_pre_resolution_exit(
                entry_ask_price=0.45,
                exit_scenarios=[
                    ExitScenario(prob=0.6, exit_bid=1.0, hold_days=0.5, label="illegal_settle"),
                    ExitScenario(prob=0.4, exit_bid=0.0, hold_days=0.5, label="illegal_loss"),
                ],
            )

        # Valid secondary-market exit with passive maker option + unfilled adverse selection
        exit_val = evaluate_pre_resolution_exit(
            entry_ask_price=0.46,
            entry_mid_price=0.45,
            entry_slippage_per_share=0.005,
            fee_rate=0.07,
            exit_scenarios=[
                ExitScenario(
                    prob=0.55,
                    exit_bid=0.54,
                    exit_mid=0.55,
                    hold_days=0.25,
                    passive_maker_fill_prob=0.60,
                    passive_maker_price=0.56,
                    unfilled_fallback_bid=0.52,
                    label="up_move",
                ),
                ExitScenario(
                    prob=0.45,
                    exit_bid=0.39,
                    exit_mid=0.40,
                    hold_days=0.35,
                    exit_slippage_per_share=0.005,
                    label="stop_out",
                ),
            ],
            r_opp_per_day=0.0085,
        )
        # Exact accounting decomposition:
        # ev_cash == gross_mid_drift - round_trip_spread_and_slippage_drag - round_trip_fee_drag
        reconstructed_ev = (
            exit_val.gross_mid_drift_per_share
            - exit_val.round_trip_spread_and_slippage_drag_per_share
            - exit_val.round_trip_fee_drag_per_share
        )
        self.assertAlmostEqual(exit_val.ev_cash_per_share, reconstructed_ev, places=9)
        self.assertGreater(exit_val.adverse_selection_drag_per_share, 0.0)
        self.assertGreater(exit_val.round_trip_fee_drag_per_share, 0.0)

        # Compare barrier exit vs slow hold-to-settlement
        barrier_val = evaluate_barrier_trading_edge(
            entry_ask_price=0.46,
            half_spread=0.01,
            target_exit_bid=0.56,
            stop_exit_bid=0.39,
            timeout_expected_bid=0.49,
            timeout_bid_std=0.03,
            p_target_hit=0.55,
            p_stop_hit=0.20,
            hold_days_target=0.20,
            hold_days_stop=0.15,
            hold_days_timeout=0.50,
            r_opp_per_day=0.005,
        )
        hold_slow = evaluate_hold_to_settlement(
            p_yes_true=0.55,
            entry_price=0.46,
            lockup_days=30.0,
            r_opp_per_day=0.005,
        )
        cmp_res = compare_hold_vs_exit(hold_slow, barrier_val)
        self.assertEqual(cmp_res["optimal_execution_mechanism"], "PRE_RESOLUTION_EXIT")

    def test_proper_scoring_rules_and_murphy_decomposition(self) -> None:
        outcomes = [1, 0, 1, 1, 0, 0, 1, 0, 1, 0]
        market_probs = [0.50] * 10
        good_probs = [0.80, 0.25, 0.75, 0.70, 0.30, 0.20, 0.85, 0.35, 0.65, 0.40]
        bad_probs = [0.20, 0.80, 0.30, 0.25, 0.75, 0.85, 0.30, 0.70, 0.40, 0.65]

        self.assertGreater(brier_skill_score(good_probs, market_probs, outcomes), 0.30)
        self.assertLess(brier_skill_score(bad_probs, market_probs, outcomes), 0.0)

        ll_cmp = log_loss_skill_score(good_probs, market_probs, outcomes)
        self.assertGreater(ll_cmp["info_gain_bits"], 0.15)
        self.assertGreater(ll_cmp["log_loss_skill_score"], 0.15)

        # Murphy (1973) exact algebraic identity when predictions within each bin are constant
        binned_preds = [0.2, 0.2, 0.2, 0.2, 0.2, 0.8, 0.8, 0.8, 0.8, 0.8]
        binned_y = [0, 0, 1, 0, 0, 1, 1, 1, 0, 1]  # empirical freqs match 0.2 and 0.8 exactly!
        cal = expected_calibration_error(binned_preds, binned_y, n_bins=5, strategy="uniform")
        self.assertAlmostEqual(cal["ece"], 0.0, places=9)
        self.assertAlmostEqual(
            cal["brier_from_decomposition"],
            brier_score(binned_preds, binned_y),
            places=9,
        )

        full_rep = evaluate_forecast_calibration(good_probs, market_probs, outcomes, n_bins=5)
        self.assertTrue(full_rep["beats_market_on_BOTH_brier_and_logloss"])

        # RT-04: 50-50 voided contract outcomes (y = 0.50) and p_void_50_50 haircut must score cleanly
        void_outcomes = [1.0, 0.0, 0.5, 1.0, 0.5]
        void_preds = [0.8, 0.2, 0.5, 0.9, 0.5]
        self.assertGreaterEqual(brier_score(void_preds, void_outcomes), 0.0)
        self.assertGreater(log_loss(void_preds, void_outcomes), 0.0)
        cal_void = expected_calibration_error(void_preds, void_outcomes, n_bins=5)
        self.assertAlmostEqual(cal_void["ece"], 0.10, places=6)

        val_void_risk = evaluate_hold_to_settlement(
            p_yes_true=0.95,
            entry_price=0.92,
            lockup_days=1.0,
            p_void_50_50=0.08,  # 8% void rate wipes -42c/sh on a 92c favorite!
            p_uma_dispute=0.01,
        )
        self.assertLess(val_void_risk.ev_cash_per_share, 0.0)

    def test_epistemic_uncertainty_entry_and_dynamic_exit(self) -> None:
        ep_small_n = estimate_epistemic_uncertainty(0.92, effective_n_clusters=8.0)
        ep_large_n = estimate_epistemic_uncertainty(0.92, effective_n_clusters=400.0)
        self.assertGreater(ep_small_n.sigma_p, ep_large_n.sigma_p)
        self.assertGreater(ep_small_n.ci_lower_95, 0.0)
        self.assertLess(ep_small_n.ci_upper_95, 1.0)

        # Noisy small-N forecast fails entry gate while high-precision forecast passes
        gate_noisy = optimal_entry_threshold(
            p_yes_hat=0.60,
            sigma_p=ep_small_n.sigma_p,
            entry_ask_price=0.54,
            lockup_days=2.0,
            sigma_k=1.0,
        )
        gate_sharp = optimal_entry_threshold(
            p_yes_hat=0.60,
            sigma_p=0.015,
            entry_ask_price=0.54,
            lockup_days=2.0,
            sigma_k=1.0,
        )
        self.assertFalse(gate_noisy["passes_entry_gate"])
        self.assertTrue(gate_sharp["passes_entry_gate"])

        # Dynamic exit triggers when bid converges to 0.985 with 14 days still remaining
        dyn_conv = optimal_dynamic_exit_rule(
            current_bid_price=0.985,
            remaining_days_to_settlement=14.0,
            posterior_pi_side=0.992,
            posterior_sigma_p=0.003,
            r_opp_per_day=0.005,
        )
        self.assertTrue(dyn_conv["should_exit_now"])
        self.assertEqual(dyn_conv["decision_reason"], "REMAINING_VELOCITY_BELOW_OPPORTUNITY_COST")


class TestPortfolioAllocationEngine(unittest.TestCase):
    """Tests Agent G uncertainty-penalized Kelly, lot quantization, capacity, and OOS QP."""

    def test_uncertainty_penalized_kelly_monotonicity_and_exactness(self) -> None:
        # At sigma_p = 0, p_uma_dispute = 0, Quarter-Kelly must equal 0.25 * (p - c) / (1 - c)
        k_exact = uncertainty_penalized_kelly_binary(
            p_yes_hat=0.60,
            sigma_p=0.0,
            entry_ask_price=0.50,
            p_uma_dispute=0.0,
            kelly_multiplier=0.25,
            max_fraction_cap=1.0,
        )
        expected_full = (0.60 - 0.50) / (1.0 - 0.50)  # 0.20
        self.assertAlmostEqual(k_exact.plugin_full_kelly_fraction, expected_full, places=6)
        self.assertAlmostEqual(k_exact.recommended_fraction, 0.25 * expected_full, places=6)

        # Monotonic shrinkage toward 0 as Var(p_hat) grows
        sigmas = [0.0, 0.02, 0.05, 0.08, 0.12]
        fracs = [
            uncertainty_penalized_kelly_binary(
                p_yes_hat=0.60,
                sigma_p=s,
                entry_ask_price=0.50,
                p_uma_dispute=0.002,
                kelly_multiplier=0.50,
                max_fraction_cap=1.0,
            ).recommended_fraction
            for s in sigmas
        ]
        for prev_f, next_f in zip(fracs, fracs[1:]):
            self.assertGreaterEqual(prev_f, next_f)
        self.assertEqual(fracs[-1], 0.0)

        # Under realistic noisy SNR (3.5c edge with 6c forecast RMSE), plug-in Full Kelly
        # over-bets into STRICTLY NEGATIVE geometric growth, while UPK stays strictly positive!
        k_noisy = uncertainty_penalized_kelly_binary(
            p_yes_hat=0.535,
            sigma_p=0.06,
            entry_ask_price=0.50,
            p_uma_dispute=0.0,
            kelly_multiplier=0.25,
            ambiguity_z=0.40,
        )
        self.assertLess(k_noisy.expected_log_growth_plugin_under_uncertainty, 0.0)
        self.assertGreater(k_noisy.expected_log_growth_recommended_under_uncertainty, 0.0)
        self.assertGreater(
            k_noisy.expected_log_growth_recommended_under_uncertainty,
            k_noisy.expected_log_growth_plugin_under_uncertainty,
        )

    def test_tier1_48_81_min_lot_quantization_and_capacity_concavity(self) -> None:
        # On $48.81 account, buying an 86c contract requires 5 * $0.86 = $4.30 min lot (8.81% of NAV).
        # A modest 4c edge (p_hat=0.90, sigma_p=0.015) has Quarter-Kelly < $4.30 -> quantization block!
        k_modest = uncertainty_penalized_kelly_binary(
            p_yes_hat=0.90,
            sigma_p=0.015,
            entry_ask_price=0.86,
            kelly_multiplier=0.25,
            max_fraction_cap=0.15,
        )
        q_t1 = quantize_and_cap_order(
            bankroll_usd=DOMINUS_TIER1_CASH_USD,
            free_cash_usd=DOMINUS_TIER1_CASH_USD,
            kelly_result=k_modest,
            pi_side_lcb=0.885,
            entry_ask_price=0.86,
            allow_min_lot_round_up=False,
        )
        self.assertFalse(q_t1.executable)
        self.assertEqual(q_t1.reject_reason, "KELLY_SIZE_BELOW_POLYMARKET_5SH_MIN_LOT")

        # On $500 account, the exact same signal cleanly clears the 5-share ($4.30) minimum lot!
        q_t2 = quantize_and_cap_order(
            bankroll_usd=DOMINUS_TIER2_CASH_USD,
            free_cash_usd=DOMINUS_TIER2_CASH_USD,
            kelly_result=k_modest,
            pi_side_lcb=0.885,
            entry_ask_price=0.86,
            l1_depth_usd=150.0,
            book_depth_scale_usd=500.0,
            allow_min_lot_round_up=False,
        )
        self.assertTrue(q_t2.executable)
        self.assertGreaterEqual(q_t2.final_shares, 5.0)
        self.assertLessEqual(q_t2.final_notional_usd, DOMINUS_TIER2_CASH_USD * 0.15 + 1e-6)

        # Capacity concavity: optimal marginal-zero clip Q_cap* is strictly below breakeven clip Q_be
        cap = compute_strategy_capacity_curve(
            pi_side_lcb=0.58,
            entry_ask_price=0.50,
            l1_depth_usd=40.0,
            book_depth_scale_usd=200.0,
            opportunities_per_day=3.0,
            lockup_days=0.5,
        )
        self.assertGreater(cap["optimal_clip_usd"], 40.0)
        self.assertLess(cap["optimal_clip_usd"], cap["breakeven_clip_usd"])
        self.assertGreater(cap["max_expected_profit_per_clip_usd"], 0.0)

    def test_monte_carlo_tier_simulation_across_scales(self) -> None:
        archetype = StrategyArchetypeSpec(
            strategy_id="TEST_NO_FAVORITE_DRIFT",
            category="Politics",
            mechanism="TRADING_EDGE",
            true_win_prob=0.66,
            model_sigma_p=0.02,
            entry_ask_price=0.45,
            win_net_payoff_per_share=0.58,
            loss_net_payoff_per_share=0.35,
            fee_rate=0.0,
            is_maker_entry=False,
            lockup_days=0.5,
            opportunities_per_day=2.5,
            l1_depth_usd=60.0,
            book_depth_scale_usd=250.0,
        )
        sim_48 = simulate_account_tier_monte_carlo(
            DOMINUS_TIER1_CASH_USD, [archetype], horizon_days=20, n_paths=40, seed=42
        )
        sim_500 = simulate_account_tier_monte_carlo(
            DOMINUS_TIER2_CASH_USD, [archetype], horizon_days=20, n_paths=40, seed=42
        )
        sim_5000 = simulate_account_tier_monte_carlo(
            DOMINUS_TIER3_CASH_USD, [archetype], horizon_days=20, n_paths=40, seed=42
        )
        # R3 / F14: VM cost is excluded from trading opportunity hurdles (0.0 bps/day across tiers)
        self.assertEqual(sim_48["vm_hurdle_bps_per_day"], 0.0)
        self.assertEqual(sim_500["vm_hurdle_bps_per_day"], 0.0)
        self.assertGreater(sim_5000["expected_net_pnl_pre_vm_usd"], sim_500["expected_net_pnl_pre_vm_usd"])

    def test_oos_multi_strategy_combination_and_tail_correlation_detection(self) -> None:
        # Uncorrelated genuinely positive OOS strategies -> combination improves OOS Sharpe & reduces MaxDD
        n_days = 40
        s1_tr = [0.012 if t % 2 == 0 else -0.004 for t in range(n_days)]
        s2_tr = [-0.003 if t % 2 == 0 else 0.011 for t in range(n_days)]
        s3_bad_tr = [-0.006 for _ in range(n_days)]

        s1_oos = [0.011 if t % 2 == 0 else -0.004 for t in range(30)]
        s2_oos = [-0.003 if t % 2 == 0 else 0.010 for t in range(30)]
        s3_bad_oos = [-0.005 for _ in range(30)]

        comb = evaluate_oos_multi_strategy_combination(
            train_daily_returns={"S1_WEATHER": s1_tr, "S2_POLITICS": s2_tr, "S3_LOSER": s3_bad_tr},
            oos_daily_returns={"S1_WEATHER": s1_oos, "S2_POLITICS": s2_oos, "S3_LOSER": s3_bad_oos},
            bankroll_usd=500.0,
        )
        # Loser strategy receives 0 weight in UPK QP
        self.assertAlmostEqual(comb["weights_upk_normalized"]["S3_LOSER"], 0.0, places=4)
        self.assertTrue(comb["genuinely_improves_oos_sharpe_over_train_champion"])

        # Hidden shared-factor crash series: uncorrelated in normal days, crashing together on tail days
        a_ret = [(-0.08 if t % 10 == 0 else (0.01 if t % 2 == 0 else -0.008)) for t in range(50)]
        b_ret = [(-0.075 if t % 10 == 0 else (-0.008 if t % 2 == 0 else 0.01)) for t in range(50)]
        corr_diag = compute_unconditional_and_tail_correlations({"CRYPTO_A": a_ret, "CRYPTO_B": b_ret})
        self.assertGreater(
            corr_diag["downside_tail_corr"]["CRYPTO_A"]["CRYPTO_B"],
            corr_diag["unconditional_corr"]["CRYPTO_A"]["CRYPTO_B"],
        )

    def test_exact_discrete_kelly_respects_singularity(self) -> None:
        # 70% chance of +50%, 30% chance of -80% -> singularity at f = 1 / 0.8 = 1.25
        f_opt = solve_exact_discrete_kelly([(0.50, 0.70), (-0.80, 0.30)], max_fraction=0.99)
        # Exact derivative: 0.7*0.5/(1 + 0.5f) - 0.3*0.8/(1 - 0.8f) = 0 -> 0.35*(1-0.8f)=0.24*(1+0.5f)
        # 0.35 - 0.28f = 0.24 + 0.12f -> 0.40f = 0.11 -> f = 0.275
        self.assertAlmostEqual(f_opt, 0.275, places=6)

    def test_maker_fill_adverse_selection_and_bounded_utilization(self) -> None:
        maker_spec = StrategyArchetypeSpec(
            strategy_id="TEST_PASSIVE_MAKER_WEATHER",
            category="weather",
            mechanism="PROBABILITY_EDGE",
            true_win_prob=0.41,
            model_sigma_p=0.02,
            entry_ask_price=0.35,
            win_net_payoff_per_share=1.0,
            loss_net_payoff_per_share=0.0,
            fee_rate=0.05,
            is_maker_entry=True,
            lockup_days=0.75,
            opportunities_per_day=3.0,
            l1_depth_usd=20.0,
            book_depth_scale_usd=150.0,
            p_uma_dispute=0.005,
            p_void_50_50=0.015,
            maker_fill_prob=0.35,
            maker_adverse_selection_prob_haircut=0.015,
        )
        sim_res = simulate_account_tier_monte_carlo(
            DOMINUS_TIER2_CASH_USD, [maker_spec], horizon_days=20, n_paths=30, seed=7
        )
        self.assertGreater(sim_res["candidate_rejection_rates"]["maker_unfilled_skip_pct"], 10.0)
        self.assertGreaterEqual(sim_res["capital_utilization_pct"], 0.0)
        self.assertLessEqual(sim_res["capital_utilization_pct"], 100.0)

    def test_global_split_anchor_boundary_purging_and_tape_replay(self) -> None:
        from scripts.directional_alpha.run_portfolio_and_payoff_analysis import (
            _extract_trade_rows,
            _replay_combined_trade_tape_on_tier,
        )

        anchor_ts = 1791252025.0
        mock_strategy = {
            "trades": [
                # Clean Train trade (enters and settles strictly before anchor_ts)
                {
                    "entry_ts": anchor_ts - 86400.0,
                    "exit_ts": anchor_ts - 3600.0,
                    "settlement_ts": anchor_ts - 3600.0,
                    "entry_price": 0.40,
                    "capital_usd": 5.0,
                    "net_pnl_usd": 0.50,
                    "cluster_key": "EVT:1",
                },
                # Straddling boundary trade (enters before anchor_ts, settles AFTER anchor_ts -> MUST BE PURGED!)
                {
                    "entry_ts": anchor_ts - 1800.0,
                    "exit_ts": anchor_ts + 7200.0,
                    "settlement_ts": anchor_ts + 7200.0,
                    "entry_price": 0.50,
                    "capital_usd": 5.0,
                    "net_pnl_usd": 2.00,
                    "cluster_key": "EVT:2",
                },
                # Clean OOS trade (enters strictly after anchor_ts)
                {
                    "entry_ts": anchor_ts + 3600.0,
                    "exit_ts": anchor_ts + 14400.0,
                    "settlement_ts": anchor_ts + 14400.0,
                    "entry_price": 0.30,
                    "capital_usd": 6.0,
                    "net_pnl_usd": 0.90,
                    "cluster_key": "EVT:3",
                    "_sid": "S1",
                },
            ]
        }
        tr_clean = _extract_trade_rows(mock_strategy, split_filter="train", global_split_anchor_ts=anchor_ts)
        oos_clean = _extract_trade_rows(mock_strategy, split_filter="oos", global_split_anchor_ts=anchor_ts)
        self.assertEqual(len(tr_clean), 1)
        self.assertEqual(len(oos_clean), 1)
        self.assertLessEqual(tr_clean[0]["settlement_ts"], anchor_ts)
        self.assertGreater(oos_clean[0]["entry_ts"], anchor_ts)

        # Replay on $48.81 with 30c entry (5 shares = $1.50 min lot <= $7.32 15% cap) executes cleanly
        rep_48 = _replay_combined_trade_tape_on_tier(oos_clean, {"S1": 1.0}, DOMINUS_TIER1_CASH_USD)
        self.assertEqual(rep_48["executed_trades"], 1)
        self.assertGreater(rep_48["net_pnl_pre_vm_usd"], 0.0)

    def test_permission_gate_candidate_diff_clean_across_owned_files(self) -> None:
        from paa_os.permissions import PermissionGate

        gate = PermissionGate()
        owned_rel_paths = [
            "src/directional_alpha/probability_and_payoff.py",
            "src/directional_alpha/portfolio_allocation.py",
            "scripts/directional_alpha/run_portfolio_and_payoff_analysis.py",
            "data/directional_alpha/portfolio_allocation_results.json",
            "data/directional_alpha/profit_opportunity_roadmap.json",
            "tests/test_directional_alpha_prob_portfolio.py",
            "docs/directional_alpha/PORTFOLIO_AND_MATHEMATICAL_ALPHA.md",
            "docs/directional_alpha/G_PROFIT_OPPORTUNITY_ROADMAP.md",
        ]
        existing = [p for p in owned_rel_paths if (REPO_ROOT / p).exists()]
        self.assertEqual(len(existing), 8)
        diff_chunks = []
        for rel in existing:
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            added_lines = "\n".join(f"+{line}" for line in text.splitlines())
            single_diff = f"diff --git a/{rel} b/{rel}\n+++ b/{rel}\n{added_lines}"
            ok_i, viol_i = gate.inspect_candidate_diff([rel], single_diff)
            self.assertTrue(ok_i, f"PermissionGate violation in {rel}: {viol_i}")
            diff_chunks.append(single_diff)
        ok, violations = gate.inspect_candidate_diff(existing, "\n".join(diff_chunks))
        self.assertTrue(ok, f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])

    def test_deliverable_g_profit_opportunity_roadmap_invariants(self) -> None:
        import json as _json

        roadmap_path = REPO_ROOT / "data" / "directional_alpha" / "profit_opportunity_roadmap.json"
        roadmap_doc = REPO_ROOT / "docs" / "directional_alpha" / "G_PROFIT_OPPORTUNITY_ROADMAP.md"
        self.assertTrue(roadmap_path.exists())
        self.assertTrue(roadmap_doc.exists())

        rm = _json.loads(roadmap_path.read_text(encoding="utf-8"))
        self.assertEqual(rm["operating_mandate"], "STRICT_RESEARCH_ONLY_NO_LIVE_TRADING")
        self.assertEqual(rm["total_swarm_trials_m"], 96)
        self.assertEqual(rm["classification_overview_m96"]["Validated out of sample"], 2)
        self.assertEqual(rm["classification_overview_m96"]["Promising but preliminary"], 5)
        self.assertEqual(len(rm["prioritized_opportunities_non_rejected"]), 37)
        self.assertEqual(
            len(rm["account_scale_execution_roadmap"]["stage_1_forward_shadow_168h_to_30d"]["candidate_promotion_gates"]),
            7,
        )
        self.assertGreaterEqual(len(rm["next_wave_experiment_backlog"]), 8)
        validated_rows = [
            r for r in rm["prioritized_opportunities_non_rejected"] if r["classification"] == "Validated out of sample"
        ]
        self.assertEqual(
            [r["strategy_id"] for r in validated_rows],
            ["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD", "P1_SHORT_OVERREACTION_REVERSION__HOLD"],
        )
        self.assertAlmostEqual(validated_rows[0]["brier_skill_score"], 0.0927, places=4)
        self.assertAlmostEqual(validated_rows[0]["dsr_value"], 0.8059, places=4)
        self.assertAlmostEqual(validated_rows[1]["dsr_value"], 0.6678, places=4)
        by_sid = {r["strategy_id"]: r for r in rm["prioritized_opportunities_non_rejected"]}
        for pre_sid in ("P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT", "P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT"):
            self.assertEqual(by_sid[pre_sid]["classification"], "Promising but preliminary")
            self.assertEqual(by_sid[pre_sid]["priority_tier_index"], 2)


if __name__ == "__main__":
    unittest.main()
