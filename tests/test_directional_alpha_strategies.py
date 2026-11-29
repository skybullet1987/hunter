"""Unit & Adversarial Invariant Tests for Core Directional Strategy Families & ML Models.

Verifies:
1. Strict Train-only preprocessing (`RT-07`), calibration monotonicity, and proper scoring rules
   (including continuous `[0.0, 1.0]` void/disputed payouts).
2. Strictly causal delayed feedback in `ContextualHedgeAllocator` (`exit_ts <= current_ts`, `RT-01`).
3. Contract semantics & negation polarity (`"Will X NOT..."`, `ABOVE`/`BELOW`, `Other` placeholder veto, `RT-04`).
4. Causal trajectory sanitization with zero backward future-outcome peeking (`RT-01` / `RT-05`).
5. Continuous settlement redemption (`0.50` on `50-50` void, `0.00` floor on unresolved `disputed`, `D-009`).
6. Realistic taker microstructure execution (`shares >= 5.0`, non-zero spread/slippage, V2 curved fees,
   and clean separation of `HOLD_TO_SETTLEMENT` vs `PRE_RESOLUTION_EXIT`, `RT-02`/`RT-03`/`RT-09`/`RT-12`).
7. Zero integrity violations under `@stat-validator` and `@red-team` audit harnesses.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import math
import unittest
from typing import Dict, List

from src.directional_alpha.ml_and_bayesian_models import (
    BayesianBetaCalibrationModel,
    CausalFeaturePreprocessor,
    ContextualHedgeAllocator,
    GradientBoostedProbTrees,
    IsotonicCalibrator,
    PlattCalibrator,
    RegimeConditionedEnsemble,
    RegularizedLogisticRegression,
    SequentialLogOddsKalman,
    brier_score,
    brier_skill_score,
    confusion_and_classification_metrics,
    expected_calibration_error,
    log_loss,
)
from src.directional_alpha.strategy_families import (
    ExecutionAdapter,
    MarketContractRecord,
    PriceTick,
    WeatherForecastCalibrationStrategy,
    build_default_strategy_catalog,
    parse_contract_semantics,
    run_contextual_bandit_meta_simulation,
    sanitize_causal_trajectory,
    simulate_trade_lifecycle,
)
from src.directional_alpha.statistical_validation import (
    detect_leakage_and_integrity_violations,
    normalize_trade_record,
)
from scripts.directional_alpha.red_team_audit_suite import (
    audit_trade_list_for_adversarial_flaws,
)


def _build_synthetic_contracts() -> List[MarketContractRecord]:
    """Constructs a diverse multi-category synthetic contract panel for unit verification."""
    contracts: List[MarketContractRecord] = []
    base_ts = 1785000000.0
    categories = [
        ("CRYPTO", "btc_spot", 0.07),
        ("SPORTS", "nba", 0.05),
        ("POLITICS", "election", 0.04),
        ("WEATHER", "daily_high", 0.05),
        ("GEOPOLITICS", "diplomacy", 0.00),
        ("ECONOMICS", "cpi", 0.05),
    ]
    for idx in range(24):
        cat, sub, fee_r = categories[idx % len(categories)]
        created = base_ts + idx * 7200.0
        end_ts = created + 86400.0
        # Deterministic realistic drift: low-prob YES longshots mostly resolve NO (0), favorites resolve YES (1)
        is_fav = (idx % 3 == 0)
        outcome_yes = 1 if is_fav else (1 if idx == 23 else 0)
        p0 = 0.88 if is_fav else 0.07
        ticks: List[PriceTick] = []
        for step in range(8):
            ts = created + (step + 1) * 7200.0
            drift = (0.04 if is_fav else -0.02) * (step / 7.0)
            shock = 0.09 if (step == 3 and idx % 4 == 1) else 0.0
            pm = max(0.03, min(0.96, p0 + drift + shock))
            ticks.append(
                PriceTick(
                    ts=ts,
                    p_mid=pm,
                    best_bid_yes=max(0.01, pm - 0.01),
                    best_ask_yes=min(0.99, pm + 0.01),
                    best_bid_no=max(0.01, (1.0 - pm) - 0.01),
                    best_ask_no=min(0.99, (1.0 - pm) + 0.01),
                    bid_depth_usd=350.0,
                    ask_depth_usd=350.0,
                    obi_l1=0.45 if is_fav else -0.45,
                    trade_flow_imbalance=0.35 if is_fav else -0.35,
                    external_spot=98000.0 if cat == "CRYPTO" else None,
                    external_vol_annual=0.55 if cat == "CRYPTO" else None,
                    weather_forecast_c=28.5 if cat == "WEATHER" else None,
                    slate_sum_yes_mid=1.08 if idx % 5 == 0 else 1.00,
                    data_quality_class="OBSERVED_EXECUTABLE_L2",
                )
            )
        q = (
            f"Will BTC be above $95,000 on day {idx}?"
            if cat == "CRYPTO"
            else (
                f"Will Miami high exceed 31°C on day {idx}?"
                if cat == "WEATHER"
                else f"Will candidate {idx} win event {idx}?"
            )
        )
        contracts.append(
            MarketContractRecord(
                market_id=f"mkt_{idx:03d}",
                condition_id=f"cond_{idx:03d}",
                event_id=f"evt_{idx // 2:03d}",
                category=cat,
                subcategory=sub,
                question=q,
                created_ts=created,
                end_ts=end_ts,
                resolved_outcome_yes=outcome_yes,
                yes_settlement_payout=float(outcome_yes),
                no_settlement_payout=float(1 - outcome_yes),
                clinch_ts=end_ts - 600.0,
                fee_rate=fee_r,
                fee_exponent=1.0,
                tick_size=0.01,
                liquidity_usd=1200.0,
                volume_total_usd=5000.0,
                neg_risk=(idx % 5 == 0),
                strike_value=95000.0 if cat == "CRYPTO" else (31.0 if cat == "WEATHER" else None),
                ticks=ticks,
            )
        )
    return contracts


class TestMLAndBayesianModels(unittest.TestCase):
    """Tests pure-Python preprocessing, calibration, Bayesian/ML learners, and causal bandit."""

    def test_proper_scoring_and_continuous_payouts(self) -> None:
        probs = [0.80, 0.20, 0.50]
        outcomes = [1.0, 0.0, 0.5]  # Includes 50-50 void continuous payout
        bs = brier_score(probs, outcomes)
        self.assertAlmostEqual(bs, (0.04 + 0.04 + 0.0) / 3.0, places=6)
        bss = brier_skill_score(probs, [0.5, 0.5, 0.5], outcomes)
        self.assertGreater(bss, 0.5)
        ll = log_loss(probs, outcomes)
        self.assertGreater(ll, 0.0)
        ece = expected_calibration_error(probs, outcomes, n_bins=5)
        self.assertEqual(ece["n_samples"], 3)
        cm = confusion_and_classification_metrics([0.8, 0.1, 0.7, 0.3], [1, 0, 0, 1])
        self.assertEqual(cm["tp"], 1)
        self.assertEqual(cm["tn"], 1)
        self.assertEqual(cm["fp"], 1)
        self.assertEqual(cm["fn"], 1)

    def test_causal_preprocessor_train_only_guard_and_missingness(self) -> None:
        prep = CausalFeaturePreprocessor(
            numeric_cols=["x1", "x2"],
            categorical_cols=["cat"],
        )
        with self.assertRaises(RuntimeError):
            prep.transform_one({"x1": 1.0, "x2": 2.0, "cat": "CRYPTO"})
        with self.assertRaises(ValueError):
            prep.fit([{"x1": 1.0, "x2": 2.0, "cat": "CRYPTO"}], split_tag="FULL_DATASET")

        train_rows = [
            {"x1": 1.0, "x2": None, "cat": "CRYPTO", "entry_ts": 100.0},
            {"x1": 3.0, "x2": 10.0, "cat": "SPORTS", "entry_ts": 200.0},
            {"x1": 5.0, "x2": 20.0, "cat": "CRYPTO", "entry_ts": 300.0},
        ]
        prep.fit(train_rows, split_tag="TRAIN_ONLY")
        self.assertEqual(prep.fit_max_timestamp, 300.0)
        # Transform an OOS row with missing x2 and unseen category
        vec = prep.transform_one({"x1": 3.0, "x2": None, "cat": "UNSEEN_NEW_CAT"})
        self.assertEqual(len(vec), len(prep.output_feature_names))
        self.assertTrue(all(math.isfinite(v) for v in vec))
        # Missing indicator for x2 must be 1.0 and __OTHER__ one-hot must be 1.0
        miss_idx = prep.output_feature_names.index("is_missing_x2")
        other_idx = prep.output_feature_names.index("cat==__OTHER__")
        self.assertEqual(vec[miss_idx], 1.0)
        self.assertEqual(vec[other_idx], 1.0)

    def test_isotonic_and_platt_monotonicity(self) -> None:
        raw_p = [0.025 * i for i in range(1, 38)]
        ys = [1 if p > 0.52 else 0 for p in raw_p]
        iso = IsotonicCalibrator(min_samples=12).fit(raw_p, ys)
        preds_iso = iso.transform(raw_p)
        for a, b in zip(preds_iso, preds_iso[1:]):
            self.assertLessEqual(a, b + 1e-9)

        platt = PlattCalibrator().fit(raw_p, ys)
        preds_platt = platt.transform(raw_p)
        for a, b in zip(preds_platt, preds_platt[1:]):
            self.assertLessEqual(a, b + 1e-9)

    def test_ml_learners_and_causal_bandit_no_future_leakage(self) -> None:
        rows = []
        ys = []
        for i in range(40):
            pm = 0.15 if i % 2 == 0 else 0.85
            y = 0 if i % 2 == 0 else 1
            rows.append(
                {
                    "p_market": pm,
                    "logit_p_market": math.log(pm / (1.0 - pm)),
                    "dz_short": -0.2 if y == 0 else 0.2,
                    "category": "POLITICS" if i % 3 == 0 else "SPORTS",
                }
            )
            ys.append(y)

        bayes = BayesianBetaCalibrationModel().fit(rows, ys)
        pb, sb = bayes.predict_with_uncertainty(rows[1])
        self.assertGreater(pb, 0.65)
        self.assertGreater(sb, 0.0)

        prep = CausalFeaturePreprocessor(["logit_p_market", "dz_short"], ["category"]).fit(rows)
        X = prep.transform(rows)
        lr = RegularizedLogisticRegression(l2_lambda=4.0).fit(
            X, ys, market_probs=[r["p_market"] for r in rows]
        )
        plr, slr = lr.predict_with_uncertainty(X[1], 0.85)
        self.assertGreater(plr, 0.65)
        self.assertGreater(slr, 0.0)

        gbdt = GradientBoostedProbTrees(n_estimators=10, min_samples_leaf=6).fit(
            X, ys, market_probs=[r["p_market"] for r in rows]
        )
        self.assertGreater(gbdt.predict_with_uncertainty(X[1], 0.85)[0], 0.65)

        ens = RegimeConditionedEnsemble(n_trees=8).fit(
            rows, ys, numeric_cols=["logit_p_market", "dz_short"], categorical_cols=["category"]
        )
        det = ens.predict_detailed(rows[1])
        self.assertIn("p_ensemble", det)
        self.assertGreaterEqual(det["ensemble_disagreement"], 0.0)

        kalman = SequentialLogOddsKalman()
        kp, kv, ks = kalman.filter_trajectory([10.0, 20.0, 30.0], [0.40, 0.48, 0.55])
        self.assertEqual(len(kp), 3)
        self.assertGreater(kv[-1], 0.0)
        self.assertGreater(ks[-1], 0.0)

        # ContextualHedgeAllocator: enqueue trade settling at t=500; weights at t=200 MUST remain uniform!
        bandit = ContextualHedgeAllocator(["E1", "E2"], eta=0.5)
        bandit.enqueue_trade_outcome("E1", "CRYPTO", entry_ts=100.0, exit_ts=500.0, net_return_on_notional=0.40)
        w_before = bandit.get_weights("CRYPTO", current_ts=200.0)
        self.assertAlmostEqual(w_before["E1"], 0.5, places=6)
        self.assertAlmostEqual(w_before["E2"], 0.5, places=6)
        w_after = bandit.get_weights("CRYPTO", current_ts=500.0)
        self.assertGreater(w_after["E1"], w_after["E2"])


class TestDirectionalStrategyFamilies(unittest.TestCase):
    """Tests contract semantics, causal sanitization, continuous payouts, and all 18 strategies."""

    def test_contract_semantics_negation_and_placeholder_veto(self) -> None:
        neg_c = MarketContractRecord(
            market_id="m_neg",
            condition_id="c_neg",
            event_id="e_neg",
            category="POLITICS",
            subcategory="policy",
            question="Will Congress NOT pass the budget before Friday?",
            created_ts=1000.0,
            end_ts=5000.0,
            resolved_outcome_yes=1,
        )
        sem_neg = parse_contract_semantics(neg_c)
        self.assertTrue(sem_neg.question_is_negated)
        self.assertEqual(sem_neg.semantics_type, "NEGATED")

        other_c = MarketContractRecord(
            market_id="m_oth",
            condition_id="c_oth",
            event_id="e_oth",
            category="POLITICS",
            subcategory="nominee",
            question="Will another candidate win the primary?",
            created_ts=1000.0,
            end_ts=5000.0,
            resolved_outcome_yes=0,
            neg_risk=True,
            neg_risk_augmented=True,
            outcome_label="Other",
        )
        sem_oth = parse_contract_semantics(other_c)
        self.assertTrue(sem_oth.is_placeholder_or_other)

    def test_sanitize_causal_trajectory_no_future_outcome_peeking(self) -> None:
        # Contract hits 0.993 pre-cutoff then stages a comeback vs stays at 0.993:
        # sanitize_causal_trajectory MUST keep identical pre-cutoff ticks regardless of outcome (`RT-01` / `RT-05`)!
        ticks = [
            PriceTick(ts=100.0, p_mid=0.65),
            PriceTick(ts=200.0, p_mid=0.993),
            PriceTick(ts=300.0, p_mid=0.994),
            PriceTick(ts=950.0, p_mid=0.999, is_post_outcome=True),
        ]
        c_win = MarketContractRecord(
            market_id="m1", condition_id="c1", event_id="e1", category="SPORTS",
            subcategory="nba", question="Will Team A win?", created_ts=0.0, end_ts=1000.0,
            resolved_outcome_yes=1, clinch_ts=900.0, ticks=ticks,
        )
        c_lose = MarketContractRecord(
            market_id="m1", condition_id="c1", event_id="e1", category="SPORTS",
            subcategory="nba", question="Will Team A win?", created_ts=0.0, end_ts=1000.0,
            resolved_outcome_yes=0, clinch_ts=900.0, ticks=ticks,
        )
        clean_w, eff_w = sanitize_causal_trajectory(c_win)
        clean_l, eff_l = sanitize_causal_trajectory(c_lose)
        self.assertEqual(len(clean_w), 3)
        self.assertEqual(len(clean_l), 3)
        self.assertEqual(eff_w, eff_l)

    def test_weather_negated_question_polarity(self) -> None:
        # Question is NEGATED: "Will NYC high NOT exceed 25°C?" while forecast is 30°C!
        # Exceeding 25°C is ~95% likely -> YES ("NOT exceed") is ~5% likely -> Strategy MUST buy NO!
        c = MarketContractRecord(
            market_id="w_neg",
            condition_id="cw_neg",
            event_id="ew_neg",
            category="WEATHER",
            subcategory="daily_high",
            question="Will NYC high temperature NOT exceed 25°C tomorrow?",
            created_ts=1000.0,
            end_ts=90000.0,
            resolved_outcome_yes=0,
            fee_rate=0.05,
            strike_value=25.0,
            ticks=[
                PriceTick(ts=10000.0, p_mid=0.35, weather_forecast_c=30.0),
                PriceTick(ts=20000.0, p_mid=0.32, weather_forecast_c=30.0),
            ],
        )
        sem = parse_contract_semantics(c)
        self.assertTrue(sem.question_is_negated)
        strat = WeatherForecastCalibrationStrategy()
        sigs = strat.generate_signals(c, sem, c.ticks, ExecutionAdapter())
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0].side, "NO")
        self.assertLess(sigs[0].p_yes_model, 0.15)

    def test_continuous_void_and_disputed_settlement_accounting(self) -> None:
        ticks = [
            PriceTick(ts=1000.0, p_mid=0.25, best_bid_no=0.74, best_ask_no=0.76, ask_depth_usd=300.0),
            PriceTick(ts=2000.0, p_mid=0.25, best_bid_no=0.74, best_ask_no=0.76, ask_depth_usd=300.0),
            PriceTick(ts=3000.0, p_mid=0.25, best_bid_no=0.74, best_ask_no=0.76, ask_depth_usd=300.0),
        ]
        void_c = MarketContractRecord(
            market_id="m_void", condition_id="c_v", event_id="e_v", category="POLITICS",
            subcategory="bill", question="Will bill pass?", created_ts=0.0, end_ts=10000.0,
            resolved_outcome_yes=None, yes_settlement_payout=0.50, no_settlement_payout=0.50,
            uma_resolution_status="50-50", fee_rate=0.04, ticks=ticks,
        )
        disp_c = MarketContractRecord(
            market_id="m_disp", condition_id="c_d", event_id="e_d", category="WEATHER",
            subcategory="kmia", question="Will KMIA hit 85F?", created_ts=0.0, end_ts=10000.0,
            resolved_outcome_yes=None, yes_settlement_payout=0.00, no_settlement_payout=0.00,
            uma_resolution_status="disputed", fee_rate=0.05, ticks=ticks,
        )
        catalog = build_default_strategy_catalog()
        naive_no = catalog[0]  # B1_NAIVE_BUY_NO
        adapter = ExecutionAdapter()

        sem_v = parse_contract_semantics(void_c)
        sigs_v = naive_no.generate_signals(void_c, sem_v, ticks, adapter)
        self.assertEqual(len(sigs_v), 1)
        tr_v = simulate_trade_lifecycle(void_c, sem_v, ticks, 10000.0, sigs_v[0], adapter, "HOLD_TO_SETTLEMENT")
        self.assertIsNotNone(tr_v)
        assert tr_v is not None
        self.assertAlmostEqual(tr_v.settlement_payout_per_share, 0.50, places=6)
        self.assertLess(tr_v.net_pnl_usd, 0.0)  # Paid ~0.76, redeemed at 0.50 void

        sem_d = parse_contract_semantics(disp_c)
        sigs_d = naive_no.generate_signals(disp_c, sem_d, ticks, adapter)
        tr_d = simulate_trade_lifecycle(disp_c, sem_d, ticks, 10000.0, sigs_d[0], adapter, "HOLD_TO_SETTLEMENT")
        self.assertIsNotNone(tr_d)
        assert tr_d is not None
        self.assertAlmostEqual(tr_d.settlement_payout_per_share, 0.00, places=6)
        self.assertAlmostEqual(tr_d.max_intra_trade_drawdown_pct, 1.0, places=6)

    def test_full_catalog_hold_and_pre_exit_pass_stat_and_red_team_audits(self) -> None:
        contracts = _build_synthetic_contracts()
        train_c = contracts[:14]
        oos_c = contracts[14:]
        adapter = ExecutionAdapter(cost_stress_multiplier=1.0)
        catalog = build_default_strategy_catalog()
        self.assertEqual(len(catalog), 18)

        for strat in catalog:
            strat.fit(train_c)

        hold_by_strat: Dict[str, list] = {}
        all_trade_dicts: List[dict] = []

        for strat in catalog:
            hold_list = []
            for c in oos_c:
                for mode in ("HOLD_TO_SETTLEMENT", "PRE_RESOLUTION_EXIT"):
                    trades = strat.evaluate_contract(c, adapter, exit_mode=mode, target_notional_usd=6.50)
                    for tr in trades:
                        td = tr.to_dict()
                        all_trade_dicts.append(td)
                        if mode == "HOLD_TO_SETTLEMENT":
                            hold_list.append(tr)
                        else:
                            # RT-12: PRE_RESOLUTION_EXIT never settles at {0.0, 1.0}
                            self.assertGreater(tr.exit_exec_price, 0.0)
                            self.assertLess(tr.exit_exec_price, 1.0)
                        # RT-09 & exact net PnL identity
                        self.assertGreaterEqual(tr.shares, 5.0)
                        self.assertAlmostEqual(
                            tr.gross_pnl_usd - tr.total_fees_usd - tr.total_slippage_usd,
                            tr.net_pnl_usd,
                            places=4,
                        )
            hold_by_strat[strat.strategy_id] = hold_list

        meta_trades = run_contextual_bandit_meta_simulation(hold_by_strat)
        for tr in meta_trades:
            all_trade_dicts.append(tr.to_dict())

        self.assertGreater(len(all_trade_dicts), 10)

        # Verify @stat-validator normalization & leakage detector report ZERO violations
        obs = [normalize_trade_record(d) for d in all_trade_dicts]
        stat_violations = detect_leakage_and_integrity_violations(obs)
        self.assertEqual(stat_violations, [])

        # Verify @red-team trade-level adversarial audit reports ZERO flaws across RT-01..RT-12
        rt_audit = audit_trade_list_for_adversarial_flaws(all_trade_dicts)
        zero_violation_keys = (
            "rt01_post_end_entries",
            "rt01_post_clinch_entries",
            "rt02_zero_slippage_midpoint_taker_fills",
            "rt02_unpenalized_100pct_maker_fills",
            "rt03_undercharged_2026_fee_trades",
            "rt03_subtick_edge_trades",
            "rt04_augmented_placeholder_trades",
            "rt09_tier1_48usd_min_lot_or_cap_violations",
            "rt11_split_boundary_straddles",
            "rt12_pre_exit_settlement_conflations",
        )
        for k in zero_violation_keys:
            self.assertEqual(rt_audit[k], 0, msg=f"Red-team violation {k}={rt_audit[k]}: {rt_audit}")

    def test_permission_gate_candidate_diff_clean_across_owned_files(self) -> None:
        from pathlib import Path
        from src.paa_os.permissions import PermissionGate

        repo_root = Path(__file__).resolve().parents[1]
        owned_rel_paths = [
            "src/directional_alpha/ml_and_bayesian_models.py",
            "src/directional_alpha/strategy_families.py",
            "scripts/directional_alpha/run_core_strategy_experiments.py",
            "tests/test_directional_alpha_strategies.py",
            "docs/directional_alpha/CORE_STRATEGY_EXPERIMENTS.md",
        ]
        existing = [p for p in owned_rel_paths if (repo_root / p).exists()]
        diff_lines: List[str] = []
        for rel_p in existing:
            diff_lines.append(f"+++ b/{rel_p}")
            for line in (repo_root / rel_p).read_text(encoding="utf-8").splitlines():
                diff_lines.append("+" + line)
        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(existing, "\n".join(diff_lines))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
