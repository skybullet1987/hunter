"""Unit tests for Agent H — Novel Alpha Research Laboratory (`@novel-alpha`).

Compatible with both `.venv` Python 3.12 and stdlib-only LibreOffice Python 3.12.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.append(str(REPO_ROOT / "src"))

from directional_alpha.novel_alpha_lab import (  # noqa: E402
    CausalTick,
    DEFAULT_HYPOTHESIS_REGISTRY_JSON,
    DEFAULT_NOVEL_RESULTS_JSON,
    NovelContractSeries,
    build_base_hypothesis_catalog,
    exp_hyp001_deadline_term_lag,
    exp_hyp005_negrisk_sum_excess_no,
    exp_hyp018_semantic_polarity_asymmetry,
    exp_hyp027_ensemble_disagreement_abstention,
    extract_deadline_ordinal,
    extract_numeric_threshold,
    simulate_directional_trade,
)
from directional_alpha.statistical_validation import (  # noqa: E402
    detect_leakage_and_integrity_violations,
    normalize_trade_record,
)


def _make_contract(
    market_id: str = "m1",
    event_id: str = "ev1",
    category: str = "politics",
    question: str = "Will Candidate X announce by June 2026?",
    has_negation: bool = False,
    neg_risk: bool = False,
    yes_payout: float = 0.0,
    no_payout: float = 1.0,
    is_void_50_50: bool = False,
    is_disputed: bool = False,
    fee_rate: float = 0.04,
    fee_exponent: float = 1.0,
    fees_enabled: bool = True,
    prices: tuple[tuple[float, float], ...] = (
        (1780000000.0, 0.10),
        (1780003600.0, 0.10),
        (1780007200.0, 0.09),
        (1780010800.0, 0.08),
        (1780014400.0, 0.07),
    ),
    safe_cutoff_ts: float = 1780100000.0,
) -> NovelContractSeries:
    created_ts = prices[0][0] - 3600.0
    ticks = [
        CausalTick(
            ts=ts,
            p_yes=px,
            sec_since_created=max(0.0, ts - created_ts),
            sec_to_safe_cutoff=max(0.0, safe_cutoff_ts - ts),
            life_frac=min(0.99, max(0.01, (ts - created_ts) / max(1.0, safe_cutoff_ts - created_ts))),
            quality_class="HIGH_DENSITY",
        )
        for ts, px in prices
    ]
    first_ext = None
    for tk in ticks:
        if tk.p_yes <= 0.015 or tk.p_yes >= 0.985:
            first_ext = tk.ts
            break
    return NovelContractSeries(
        market_id=market_id,
        event_id=event_id,
        event_slug=f"slug-{event_id}",
        market_slug=f"slug-{market_id}",
        condition_id=f"cond-{market_id}",
        cluster_id=f"cluster-{event_id}",
        category=category,
        subcategory="general",
        question=question,
        has_negation=has_negation,
        semantic_type="NEGATED_PROPOSITION" if has_negation else "STANDARD_AFFIRMATIVE",
        neg_risk=neg_risk,
        is_other_or_placeholder=False,
        resolution_source="Associated Press",
        created_ts=created_ts,
        scheduled_end_ts=safe_cutoff_ts + 3600.0,
        closed_ts=safe_cutoff_ts + 7200.0,
        effective_cutoff_ts=safe_cutoff_ts,
        safe_decision_cutoff_ts=safe_cutoff_ts,
        duration_hours=(safe_cutoff_ts - created_ts) / 3600.0,
        volume_usd=25000.0,
        liquidity_usd=5000.0,
        fees_enabled=fees_enabled,
        fee_type="politics_fees" if fees_enabled else "zero_fee",
        fee_rate=fee_rate if fees_enabled else 0.0,
        fee_exponent=fee_exponent,
        maker_rebate_rate=0.25 if fees_enabled else 0.0,
        tick_size=0.01,
        min_order_size=5.0,
        yes_payout=yes_payout,
        no_payout=no_payout,
        is_void_50_50=is_void_50_50,
        is_disputed=is_disputed,
        ticks=ticks,
        causal_first_extreme_ts=first_ext,
        extracted_threshold=extract_numeric_threshold(question),
        extracted_deadline_rank=extract_deadline_ordinal(question, safe_cutoff_ts + 3600.0),
    )


class TestNovelAlphaLab(unittest.TestCase):
    def test_hypothesis_catalog_completeness_and_scoring(self) -> None:
        catalog = build_base_hypothesis_catalog()
        self.assertGreaterEqual(len(catalog), 28)

        seen_ids = set()
        mechanisms = set()
        families = set()
        required_fields = {
            "hypothesis_id",
            "code_name",
            "strategy_id",
            "title",
            "family",
            "profit_mechanism",
            "target_categories",
            "expected_economic_significance",
            "testability",
            "dataset_availability",
            "implementation_effort",
            "priority_score",
            "hypothesis_statement",
            "novelty_vs_dominus",
            "falsification_criterion",
            "status",
            "measured_evidence",
        }

        for h in catalog:
            self.assertTrue(required_fields.issubset(h.keys()))
            self.assertNotIn(h["hypothesis_id"], seen_ids)
            seen_ids.add(h["hypothesis_id"])
            self.assertIn(h["profit_mechanism"], ("PROBABILITY_EDGE", "TRADING_EDGE"))
            mechanisms.add(h["profit_mechanism"])
            families.add(h["family"])
            for score_key in (
                "expected_economic_significance",
                "testability",
                "dataset_availability",
                "implementation_effort",
            ):
                self.assertGreaterEqual(int(h[score_key]), 1)
                self.assertLessEqual(int(h[score_key]), 5)

        self.assertEqual(mechanisms, {"PROBABILITY_EDGE", "TRADING_EDGE"})
        self.assertEqual(len(families), 7)
        tested_count = sum(1 for h in catalog if h["empirically_tested_in_lab"])
        self.assertGreaterEqual(tested_count, 15)

    def test_causal_entry_guard_and_pre_resolution_exit_friction(self) -> None:
        c = _make_contract(
            prices=(
                (1780000000.0, 0.45),
                (1780003600.0, 0.56),
                (1780007200.0, 0.992),  # Post-clinch extreme tick
                (1780099900.0, 0.995),  # Within 100s of safe_decision_cutoff_ts
            ),
            yes_payout=1.0,
            no_payout=0.0,
            safe_cutoff_ts=1780100000.0,
        )
        # Early pre-clinch ticks are strictly causal
        self.assertTrue(c.is_entry_causal_at(0, min_rem_sec=600.0))
        # Post-clinch extreme tick (0.992 >= 0.985) and near-cutoff tick are blocked at entry (`RT-01`)
        self.assertFalse(c.is_entry_causal_at(2, min_rem_sec=600.0))
        self.assertFalse(c.is_entry_causal_at(3, min_rem_sec=600.0))

        # Pre-resolution exit from tick 0 hits target on tick 1 and pays BOTH entry + exit spread & V2 fees
        tr = simulate_directional_trade(
            c,
            0,
            "YES",
            0.62,
            "TEST_PRE_EXIT",
            desired_notional_usd=15.0,
            exit_mode="PRE_RESOLUTION_EXIT",
            target_edge_capture_frac=0.50,
            max_hold_hours=24.0,
        )
        self.assertIsNotNone(tr)
        assert tr is not None
        self.assertEqual(tr["exit_type"], "PRE_RESOLUTION_EXIT")
        self.assertGreaterEqual(tr["shares"], 5.0)
        self.assertGreaterEqual(tr["notional_usd"], 1.0)
        self.assertGreater(tr["fees_usd"], 0.0)
        self.assertGreater(tr["spread_slippage_cost_usd"], 0.0)
        # Exact accounting identity check
        reconciled = round(tr["gross_pnl_usd"] - tr["fees_usd"] - tr["spread_slippage_cost_usd"], 5)
        self.assertAlmostEqual(reconciled, round(tr["net_pnl_usd"], 5), places=4)

    def test_void_50_50_and_disputed_d009_settlement_realism(self) -> None:
        void_c = _make_contract(
            market_id="m_void",
            yes_payout=0.50,
            no_payout=0.50,
            is_void_50_50=True,
        )
        tr_void = simulate_directional_trade(void_c, 0, "NO", 0.04, "TEST_VOID", exit_mode="HOLD_TO_SETTLEMENT")
        self.assertIsNotNone(tr_void)
        assert tr_void is not None
        # Bought ~90c NO, settled at 0.50 void -> must record realistic negative loss (`RT-04`)
        self.assertAlmostEqual(tr_void["exit_price"], 0.50, places=6)
        self.assertLess(tr_void["net_pnl_usd"], 0.0)

        disp_c = _make_contract(
            market_id="m_disp",
            yes_payout=0.00,
            no_payout=0.00,
            is_disputed=True,
        )
        tr_disp = simulate_directional_trade(disp_c, 0, "NO", 0.04, "TEST_DISP", exit_mode="HOLD_TO_SETTLEMENT")
        self.assertIsNotNone(tr_disp)
        assert tr_disp is not None
        # Disputed conservative floor (`D-009`) values unresolved disputed shares at 0.00
        self.assertAlmostEqual(tr_disp["exit_price"], 0.00, places=6)
        self.assertLess(tr_disp["net_pnl_usd"], -tr_disp["notional_usd"] + 0.01)

    def test_novel_detectors_term_lag_negrisk_polarity_and_ensemble(self) -> None:
        # 1. HYP-001 Deadline term lag
        front = _make_contract(
            market_id="t_jun",
            event_id="ev_term",
            question="Will Rate Cut happen by June 2026?",
            prices=(
                (1779990000.0, 0.30),
                (1780000000.0, 0.31),
                (1780007200.0, 0.42),  # +12c front surge over 4h lookback
                (1780010800.0, 0.45),
                (1780014400.0, 0.46),
            ),
            safe_cutoff_ts=1782000000.0,
        )
        back = _make_contract(
            market_id="t_dec",
            event_id="ev_term",
            question="Will Rate Cut happen by December 2026?",
            prices=(
                (1779990000.0, 0.43),
                (1780000000.0, 0.43),
                (1780007200.0, 0.44),  # Lagging back leg (spread = +2c <= 4c)
                (1780010800.0, 0.54),
                (1780014400.0, 0.55),
            ),
            safe_cutoff_ts=1795000000.0,
        )
        term_trades = exp_hyp001_deadline_term_lag([front, back])
        self.assertEqual(len(term_trades), 1)
        self.assertEqual(term_trades[0]["market_id"], "t_dec")
        self.assertEqual(term_trades[0]["side"], "YES")

        # 2. HYP-005 NegRisk sum-of-parts excess secondary NO
        nr_a = _make_contract(
            market_id="nr1",
            event_id="ev_nr",
            neg_risk=True,
            prices=(
                (1779990000.0, 0.48),
                (1780000000.0, 0.49),
                (1780007200.0, 0.58),
                (1780010800.0, 0.60),
            ),
        )
        nr_b = _make_contract(
            market_id="nr2",
            event_id="ev_nr",
            neg_risk=True,
            prices=(
                (1779990000.0, 0.32),
                (1780000000.0, 0.32),
                (1780007200.0, 0.31),
                (1780010800.0, 0.28),
            ),
        )
        nr_c = _make_contract(
            market_id="nr3",
            event_id="ev_nr",
            neg_risk=True,
            prices=(
                (1779990000.0, 0.20),
                (1780000000.0, 0.20),
                (1780007200.0, 0.20),
                (1780010800.0, 0.14),
            ),
        )
        nr_trades = exp_hyp005_negrisk_sum_excess_no([nr_a, nr_b, nr_c])
        self.assertGreaterEqual(len(nr_trades), 1)
        self.assertEqual(nr_trades[0]["side"], "NO")

        # 3. HYP-018 Semantic polarity inversion
        neg_c = _make_contract(
            market_id="m_neg",
            event_id="ev_neg",
            question="Will Country X NOT invade Country Y in 2026?",
            has_negation=True,
            yes_payout=1.0,
            no_payout=0.0,
            prices=((1780000000.0, 0.78), (1780003600.0, 0.80), (1780007200.0, 0.82), (1780010800.0, 0.84), (1780014400.0, 0.85)),
        )
        aff_c = _make_contract(
            market_id="m_aff",
            event_id="ev_aff",
            question="Will Celebrity Z run for Senate in 2026?",
            has_negation=False,
            yes_payout=0.0,
            no_payout=1.0,
            prices=((1780000000.0, 0.08), (1780003600.0, 0.08), (1780007200.0, 0.07), (1780010800.0, 0.06)),
        )
        pol_trades = exp_hyp018_semantic_polarity_asymmetry([neg_c, aff_c])
        by_mid = {t["market_id"]: t["side"] for t in pol_trades}
        self.assertEqual(by_mid.get("m_neg"), "YES")
        self.assertEqual(by_mid.get("m_aff"), "NO")

        # 4. HYP-027 Conviction ensemble vs unfiltered
        ens_cons, ens_unfilt = exp_hyp027_ensemble_disagreement_abstention(
            [neg_c, aff_c], train_end_ts=1770000000.0, min_consensus_models=2, max_ensemble_std=0.08
        )
        self.assertGreaterEqual(len(ens_unfilt), len(ens_cons))

    def test_persisted_json_artifacts_and_integrity_zero_violations(self) -> None:
        self.assertTrue(DEFAULT_HYPOTHESIS_REGISTRY_JSON.exists(), "hypothesis_registry.json missing")
        self.assertTrue(DEFAULT_NOVEL_RESULTS_JSON.exists(), "novel_alpha_results.json missing")

        reg = json.loads(DEFAULT_HYPOTHESIS_REGISTRY_JSON.read_text(encoding="utf-8"))
        res = json.loads(DEFAULT_NOVEL_RESULTS_JSON.read_text(encoding="utf-8"))

        self.assertGreaterEqual(reg["total_novel_hypotheses"], 28)
        self.assertGreaterEqual(res["total_strategies_tested"], 15)
        self.assertGreaterEqual(res["total_parameter_trials_m"], 40)

        for strat in res["strategies"]:
            self.assertEqual(strat["integrity_violations"], [], f"Integrity violation in {strat['strategy_id']}")
            obs = [normalize_trade_record(t, default_strategy_id=strat["strategy_id"]) for t in strat["trades"]]
            self.assertEqual(detect_leakage_and_integrity_violations(obs), [])

    def test_zero_trust_permission_gate_on_owned_files(self) -> None:
        from paa_os.permissions import PermissionGate

        owned_paths = [
            "src/directional_alpha/novel_alpha_lab.py",
            "scripts/directional_alpha/run_novel_alpha_experiments.py",
            "tests/test_directional_alpha_novel.py",
            "data/directional_alpha/hypothesis_registry.json",
            "data/directional_alpha/novel_alpha_results.json",
            "docs/directional_alpha/B_DIRECTIONAL_ALPHA_HYPOTHESIS_REGISTRY.md",
        ]
        existing = [p for p in owned_paths if (REPO_ROOT / p).exists()]
        diff_lines = []
        for p in existing:
            diff_lines.append(f"+++ b/{p}")
            for line in (REPO_ROOT / p).read_text(encoding="utf-8").splitlines():
                diff_lines.append(f"+{line}")
        ok, violations = PermissionGate().inspect_candidate_diff(existing, "\n".join(diff_lines))
        self.assertTrue(ok, f"PermissionGate blocked owned files: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
