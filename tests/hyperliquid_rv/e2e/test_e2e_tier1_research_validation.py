"""
Tier 1 Opaque-Box E2E Tests: Research, Discovery, Sleeves, Validation & Backtest (F-04..F-09).

Milestone: M2 (max dependency <= M2).
Every M2 module/symbol, CLI, and doc artifact is resolved dynamically via
`harness.require_contract`, `harness.require_cli`, and `harness.require_artifact`
with `milestone="M2"` so unbuilt targets skip cleanly in non-strict mode and fail
loudly under `HL_RV_E2E_STRICT=1`.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402

GEMINI_SHARE_URL = "https://share.gemini.google/k6BAZeTMLEEu"
BASE_TS_MS = 1_700_002_800_000
HOUR_MS = 3_600_000


def _build_pit_panel(
    coins: tuple[str, ...],
    start_bar: int = 0,
    end_bar: int = 539,
    *,
    book_mode: str = "normal",
    aliases: dict[str, str] | None = None,
) -> dict[str, list]:
    """Construct real M1 `PitBar` lists from `hl_market_regimes.json` without creating facades."""
    PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
    regimes = harness.load_fixture("hl_market_regimes.json")
    books = regimes["l2_books"][book_mode]
    panel: dict[str, list] = {}
    for coin in coins:
        src_coin = (aliases or {}).get(coin, coin)
        candles = regimes["candles"][src_coin]
        fundings = regimes["funding_history"][src_coin]
        book = books.get(src_coin) or books.get("ETH")
        bids = book["levels"][0]
        asks = book["levels"][1]
        bid_depth = sum(float(x["px"]) * float(x["sz"]) for x in bids[:5])
        ask_depth = sum(float(x["px"]) * float(x["sz"]) for x in asks[:5])
        ref_bid = float(bids[0]["px"])
        ref_ask = float(asks[0]["px"])
        half_rel = max(0.0001, (ref_ask - ref_bid) / max(1e-9, ref_bid + ref_ask))

        bars = []
        for idx in range(start_bar, end_bar + 1):
            c = candles[idx]
            f = fundings[idx]
            close_px = float(c["c"])
            bar_close = int(c["T"]) + 1
            bars.append(
                PitBar(
                    ts_ms=int(c["t"]),
                    coin=coin,
                    open=float(c["o"]),
                    high=float(c["h"]),
                    low=float(c["l"]),
                    close=close_px,
                    volume=float(c["v"]),
                    mark_px=close_px,
                    oracle_px=close_px,
                    funding_rate=float(f["fundingRate"]),
                    open_interest=50_000.0,
                    best_bid=close_px * (1.0 - half_rel),
                    best_ask=close_px * (1.0 + half_rel),
                    bid_depth_usd=bid_depth,
                    ask_depth_usd=ask_depth,
                    event_ts_ms=bar_close,
                    receipt_ts_ms=bar_close + 25,
                )
            )
        panel[coin] = bars
    return panel


class TestTier1F04GeminiAuditLiterature(unittest.TestCase):
    """Tier 1 happy-path tests for F-04: Gemini Research Audit & Literature Baseline."""

    def _read_audit_doc(self) -> str:
        path = harness.require_artifact("docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md", milestone="M2")
        return path.read_text(encoding="utf-8")

    def test_f04_01_gemini_audit_url_and_inaccessibility_disclosure(self) -> None:
        text = self._read_audit_doc()
        self.assertGreaterEqual(len(text), 1000)
        self.assertIn(GEMINI_SHARE_URL, text)
        self.assertRegex(
            text.lower(),
            r"(inaccessible|auth[- ]?wall|sign[- ]?in|unavailable|cannot be retrieved)",
        )
        self.assertRegex(text.lower(), r"(not fabricated|zero fabricated|without inventing|export)")

    def test_f04_02_gemini_audit_references_ou_optimal_thresholds(self) -> None:
        text = self._read_audit_doc()
        self.assertRegex(text, r"(?i)ornstein[- ]uhlenbeck|\bOU\b")
        self.assertRegex(text, r"(?i)half[- ]?life")
        self.assertRegex(text, r"(?i)(bertram|leung\s*(&|and)\s*li|optimal\s+(entry|exit|threshold))")

    def test_f04_03_gemini_audit_references_kalman_and_pca_methods(self) -> None:
        text = self._read_audit_doc()
        self.assertRegex(text, r"(?i)kalman")
        self.assertRegex(text, r"(?i)(\bpca\b|principal\s+component|factor\s+residual)")

    def test_f04_04_gemini_audit_references_spa_dsr_purged_cv_controls(self) -> None:
        text = self._read_audit_doc()
        self.assertRegex(text, r"(?i)(hansen.*\bspa\b|superior\s+predictive\s+ability|white.*reality\s+check)")
        self.assertRegex(text, r"(?i)(deflated\s+sharpe|\bdsr\b|\bpbo\b|probability\s+of\s+backtest\s+overfitting)")
        self.assertRegex(text, r"(?i)(purged|embargo|walk[- ]forward|\bwfo\b|benjamini|holm|\bfdr\b)")

    def test_f04_05_gemini_audit_references_fractional_kelly_and_hl_rules(self) -> None:
        text = self._read_audit_doc()
        self.assertRegex(text, r"(?i)(fractional\s+kelly|kelly\s+criterion|risk\s+of\s+ruin)")
        self.assertRegex(text, r"(?i)(1\.5\s*bps|4\.5\s*bps|hourly\s+funding|1h\s+funding|\$10)")


class TestTier1F05DynamicPairBasketDiscovery(unittest.TestCase):
    """Tier 1 happy-path tests for F-05: Dynamic Pair & Multi-Leg Basket Discovery."""

    def test_f05_01_screens_universe_by_adv_oi_spread_and_listing_age(self) -> None:
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        PairCandidate = harness.require_contract("research.universe", "PairCandidate", milestone="M2")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel = _build_pit_panel(
            ("BTC", "ETH", "SOL", "XRP", "SPUR1", "SPUR2", "MATIC", "THIN", "XTEN"),
            0,
            299,
            aliases={"MATIC": "ETH", "THIN": "SOL", "XTEN": "XRP"},
        )

        screened = universe_mod.screen_universe(
            specs=specs,
            asset_ctxs=asset_ctxs,
            panel=panel,
            min_adv_usd=100_000.0,
        )
        screened_coins = {c if isinstance(c, str) else getattr(c, "coin", str(c)) for c in screened}
        for coin in ("BTC", "ETH", "SOL", "XRP"):
            self.assertIn(coin, screened_coins)
        self.assertNotIn("MATIC", screened_coins)
        self.assertNotIn("THIN", screened_coins)
        self.assertTrue(hasattr(PairCandidate, "__dataclass_fields__") or hasattr(PairCandidate, "__slots__"))

    def test_f05_02_ranks_eligible_pairs_with_deterministic_score(self) -> None:
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        PairCandidate = harness.require_contract("research.universe", "PairCandidate", milestone="M2")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel = _build_pit_panel(("ETH", "SOL", "SPUR1", "SPUR2"), 0, 299)

        run1 = universe_mod.discover_pairs(specs=specs, asset_ctxs=asset_ctxs, panel=panel, as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS)
        run2 = universe_mod.discover_pairs(specs=specs, asset_ctxs=asset_ctxs, panel=panel, as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS)
        self.assertEqual(run1, run2)
        self.assertGreaterEqual(len(run1), 1)
        for cand in run1:
            self.assertIsInstance(cand, PairCandidate)
            for field in ("pair_id", "legs", "weights", "score", "coint_p", "half_life_bars", "adv_min_usd", "funding_carry_bps_hr", "eligible"):
                self.assertTrue(hasattr(cand, field), f"Missing PairCandidate field {field}")
            self.assertEqual(len(cand.legs), 2)
            self.assertTrue(math.isfinite(cand.score))

        eth_sol = next((c for c in run1 if set(c.legs) == {"ETH", "SOL"}), None)
        spur = next((c for c in run1 if set(c.legs) == {"SPUR1", "SPUR2"}), None)
        self.assertIsNotNone(eth_sol)
        self.assertTrue(eth_sol.eligible)
        if spur is not None:
            self.assertGreater(eth_sol.score, spur.score)

    def test_f05_03_constructs_eligible_multi_leg_basket(self) -> None:
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        PairCandidate = harness.require_contract("research.universe", "PairCandidate", milestone="M2")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 299)

        baskets = universe_mod.discover_baskets(specs=specs, asset_ctxs=asset_ctxs, panel=panel, as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS)
        eligible_baskets = [b for b in baskets if b.eligible]
        self.assertGreaterEqual(len(eligible_baskets), 1)
        b0 = eligible_baskets[0]
        self.assertIsInstance(b0, PairCandidate)
        self.assertGreaterEqual(len(b0.legs), 3)
        self.assertEqual(len(b0.weights), len(b0.legs))
        self.assertLessEqual(abs(sum(b0.weights)), 1e-6)
        self.assertGreater(b0.adv_min_usd, 0.0)

    def test_f05_04_separates_sector_cap_and_leader_laggard_metadata(self) -> None:
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        taxonomy = universe_mod.classify_asset_metadata(["BTC", "ETH", "SOL", "XRP", "ARB"])
        self.assertIn("BTC", taxonomy)
        self.assertIn("ARB", taxonomy)
        self.assertNotEqual(taxonomy["BTC"], taxonomy["ARB"])

    def test_f05_05_excludes_delisted_matic_and_illiquid_thin(self) -> None:
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel = _build_pit_panel(
            ("BTC", "ETH", "SOL", "XRP", "MATIC", "THIN", "XTEN"),
            0,
            299,
            aliases={"MATIC": "ETH", "THIN": "SOL", "XTEN": "XRP"},
        )
        candidates = universe_mod.discover_pairs(specs=specs, asset_ctxs=asset_ctxs, panel=panel, as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS)
        eligible = [cand for cand in candidates if cand.eligible]
        self.assertGreaterEqual(len(eligible), 1)
        for cand in eligible:
            self.assertNotIn("MATIC", cand.legs)
            self.assertNotIn("THIN", cand.legs)
            self.assertNotIn("XTEN", cand.legs)


class TestTier1F06StatsRegimesHedgeRatios(unittest.TestCase):
    """Tier 1 happy-path tests for F-06: Statistical, Regime & Hedge-Ratio Engines."""

    def test_f06_01_engle_granger_and_johansen_detect_eth_sol_cointegration(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes = harness.load_fixture("hl_market_regimes.json")
        eth = [float(c["c"]) for c in regimes["candles"]["ETH"][:300]]
        sol = [float(c["c"]) for c in regimes["candles"]["SOL"][:300]]

        eg = stats_mod.engle_granger_test(eth, sol)
        self.assertLess(eg.pvalue, 0.05)
        self.assertGreater(eg.hedge_ratio, 15.0)
        self.assertLess(eg.hedge_ratio, 25.0)

        joh = stats_mod.johansen_test([eth, sol])
        self.assertGreaterEqual(joh.cointegration_rank, 1)

    def test_f06_02_adf_kpss_hurst_variance_ratio_and_ou_half_life(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes = harness.load_fixture("hl_market_regimes.json")
        spread = [
            float(e["c"]) - 20.0 * float(s["c"])
            for e, s in zip(regimes["candles"]["ETH"][:300], regimes["candles"]["SOL"][:300])
        ]

        adf_res = stats_mod.adf_test(spread)
        kpss_res = stats_mod.kpss_test(spread)
        hurst = stats_mod.hurst_exponent(spread)
        vr = stats_mod.variance_ratio(spread, lag=4)
        ou = stats_mod.estimate_ou_parameters(spread)

        self.assertLess(adf_res.pvalue, 0.05)
        self.assertTrue(kpss_res.is_stationary)
        self.assertGreater(hurst, 0.0)
        self.assertLess(hurst, 0.55)
        self.assertLess(vr, 1.0)
        self.assertGreater(ou.half_life_bars, 1.0)
        self.assertLess(ou.half_life_bars, 30.0)

    def test_f06_03_kalman_ols_tls_track_time_varying_hedge_ratio(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes = harness.load_fixture("hl_market_regimes.json")
        eth = [float(c["c"]) for c in regimes["candles"]["ETH"]]
        sol = [float(c["c"]) for c in regimes["candles"]["SOL"]]

        ols_beta = stats_mod.ols_hedge_ratio(eth[:300], sol[:300])
        tls_beta = stats_mod.tls_hedge_ratio(eth[:300], sol[:300])
        kalman_betas = stats_mod.kalman_hedge_ratio_series(eth, sol)

        self.assertGreater(ols_beta, 15.0)
        self.assertLess(ols_beta, 25.0)
        self.assertGreater(tls_beta, 15.0)
        self.assertLess(tls_beta, 25.0)
        self.assertEqual(len(kalman_betas), 540)
        self.assertTrue(all(math.isfinite(b) for b in kalman_betas))
        self.assertGreater(abs(kalman_betas[-1] - kalman_betas[250]), 1.0)

    def test_f06_04_pca_extracts_factor_residuals_cleanly(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes = harness.load_fixture("hl_market_regimes.json")
        coins = ("BTC", "ETH", "SOL", "SPUR1", "SPUR2", "XRP")
        ret_matrix: list[list[float]] = []
        for coin in coins:
            closes = [float(c["c"]) for c in regimes["candles"][coin][:300]]
            ret_matrix.append([(closes[i] / closes[i - 1]) - 1.0 for i in range(1, len(closes))])

        pca_res = stats_mod.pca_factor_residuals(ret_matrix, n_components=2)
        self.assertTrue(all(ev >= -1e-12 for ev in pca_res.eigenvalues))
        self.assertEqual(pca_res.eigenvalues, sorted(pca_res.eigenvalues, reverse=True))
        self.assertLessEqual(sum(pca_res.explained_variance_ratio), 1.0 + 1e-9)
        self.assertEqual(len(pca_res.residuals), len(coins))

    def test_f06_05_regime_detector_separates_mr_and_correlation_breakdown(self) -> None:
        regimes_mod = harness.require_contract("research.regimes", milestone="M2")
        panel = _build_pit_panel(("BTC", "ETH", "SOL"), 0, 539)
        labels = regimes_mod.detect_regimes(panel, pair=("ETH", "SOL"))
        self.assertEqual(len(labels), 540)
        calm_labels = set(labels[60:299])
        crisis_labels = set(labels[320:419])
        self.assertTrue(any("BREAKDOWN" in str(lbl).upper() or "CRISIS" in str(lbl).upper() or "HIGH_VOL" in str(lbl).upper() for lbl in crisis_labels))
        self.assertNotEqual(calm_labels, crisis_labels)


class TestTier1F07TournamentSleeves(unittest.TestCase):
    """Tier 1 happy-path tests for F-07: 9+ Tournament Candidate Sleeves & Baselines."""

    def test_f07_01_all_nine_rv_sleeves_instantiate_and_emit_signals(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        SleeveSignal = harness.require_contract("research.sleeves", "SleeveSignal", milestone="M2")

        panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 539)
        sleeve_ids = sleeves_mod.list_rv_sleeve_ids()
        self.assertGreaterEqual(len(sleeve_ids), 9)

        for sid in sleeve_ids[:9]:
            sigs = sleeves_mod.generate_sleeve_signals(sid, panel)
            self.assertGreaterEqual(len(sigs), 1, f"Sleeve {sid} produced no signals")
            for sig in sigs:
                self.assertIsInstance(sig, SleeveSignal)
                self.assertEqual(sig.sleeve_id, sid)
                self.assertEqual(len(sig.legs), len(sig.target_weights))
                self.assertGreaterEqual(sig.confidence, 0.0)
                self.assertLessEqual(sig.confidence, 1.0)
                self.assertTrue(math.isfinite(sig.zscore))
                self.assertTrue(math.isfinite(sig.expected_edge_bps))

    def test_f07_02_baselines_and_market_neutral_momentum_reversal_run(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        SleeveSignal = harness.require_contract("research.sleeves", "SleeveSignal", milestone="M2")

        panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 299)
        baseline_ids = sleeves_mod.list_baseline_sleeve_ids()
        self.assertGreaterEqual(len(baseline_ids), 2)
        for bid in baseline_ids:
            sigs = sleeves_mod.generate_sleeve_signals(bid, panel)
            self.assertGreaterEqual(len(sigs), 1)
            for sig in sigs:
                self.assertIsInstance(sig, SleeveSignal)
                self.assertTrue(math.isfinite(sig.expected_edge_bps))

    def test_f07_03_sleeve_8_isolates_funding_carry_in_funding_flip_regime(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        panel = _build_pit_panel(("ETH", "SOL"), 420, 539)
        sigs = sleeves_mod.generate_sleeve_signals("sleeve_8_funding_aware", panel)
        self.assertGreaterEqual(len(sigs), 1)
        last = sigs[-1]
        weights_by_leg = dict(zip(last.legs, last.target_weights))
        self.assertIn("ETH", weights_by_leg)
        self.assertIn("SOL", weights_by_leg)
        self.assertLess(weights_by_leg["ETH"], 0.0)
        self.assertGreater(weights_by_leg["SOL"], 0.0)
        self.assertGreater(last.expected_edge_bps, 0.0)

    def test_f07_04_sleeve_9_emits_dollar_neutral_multi_leg_basket_weights(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 299)
        sigs = sleeves_mod.generate_sleeve_signals("sleeve_9_multi_asset_basket", panel)
        self.assertGreaterEqual(len(sigs), 1)
        last = sigs[-1]
        self.assertGreaterEqual(len(last.legs), 3)
        self.assertEqual(len(last.target_weights), len(last.legs))
        self.assertLessEqual(abs(sum(last.target_weights)), 1e-6)

    def test_f07_05_repeated_runs_yield_bit_identical_sleeve_signals(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 299)
        for sid in sleeves_mod.list_rv_sleeve_ids()[:9]:
            r1 = sleeves_mod.generate_sleeve_signals(sid, panel)
            r2 = sleeves_mod.generate_sleeve_signals(sid, panel)
            self.assertEqual(r1, r2, f"Non-deterministic output in {sid}")


class TestTier1F08ZeroLeakageValidation(unittest.TestCase):
    """Tier 1 happy-path tests for F-08: Zero-Leakage Validation & Pre-Holdout Gates."""

    def test_f08_01_pre_holdout_criteria_hash_locked_before_holdout(self) -> None:
        val_mod = harness.require_contract("research.validation", milestone="M2")
        ValidationReport = harness.require_contract("research.validation", "ValidationReport", milestone="M2")

        criteria = val_mod.default_pre_holdout_criteria()
        expected_hash = hashlib.sha256(json.dumps(criteria, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        locked_hash = val_mod.lock_pre_holdout_criteria(criteria)
        self.assertEqual(len(locked_hash), 64)
        self.assertEqual(locked_hash, expected_hash)
        self.assertTrue(hasattr(ValidationReport, "__dataclass_fields__") or hasattr(ValidationReport, "__slots__"))

    def test_f08_02_purged_embargoed_splits_and_wfo_preserve_chronology(self) -> None:
        val_mod = harness.require_contract("research.validation", milestone="M2")
        splits = val_mod.make_purged_three_way_split(
            n_bars=540,
            train_frac=0.55,
            val_frac=0.25,
            purge_bars=6,
            embargo_bars=6,
        )
        self.assertLess(splits.train_end + 12, splits.val_start)
        self.assertLess(splits.val_end + 12, splits.holdout_start)
        self.assertEqual(splits.holdout_end, 539)

        wfo_folds = val_mod.make_purged_wfo_folds(n_bars=540, train_bars=180, test_bars=60, purge_bars=6, embargo_bars=6)
        self.assertGreaterEqual(len(wfo_folds), 3)
        for fold in wfo_folds:
            self.assertLess(fold.train_end + 12, fold.test_start)

    def test_f08_03_cpcv_pbo_fdr_spa_dsr_compute_finite_metrics(self) -> None:
        val_mod = harness.require_contract("research.validation", milestone="M2")
        ret_matrix = {
            "sleeve_a": [0.002 if i % 3 != 0 else -0.0005 for i in range(180)],
            "sleeve_b": [0.0001 if i % 2 == 0 else -0.0002 for i in range(180)],
            "baseline": [0.0 for _ in range(180)],
        }
        pbo = val_mod.compute_cpcv_pbo(ret_matrix, n_groups=6, purge_bars=2)
        spa_p = val_mod.compute_spa_pvalue(ret_matrix, benchmark_id="baseline", n_boot=200, seed=42)
        dsr = val_mod.compute_deflated_sharpe_ratios(ret_matrix)
        fdr = val_mod.apply_bh_fdr({"sleeve_a": 0.004, "sleeve_b": 0.45})

        self.assertGreaterEqual(pbo, 0.0)
        self.assertLessEqual(pbo, 1.0)
        self.assertGreaterEqual(spa_p, 0.0)
        self.assertLessEqual(spa_p, 1.0)
        self.assertTrue(all(math.isfinite(v) for v in dsr.values()))
        self.assertTrue(fdr["sleeve_a"])
        self.assertFalse(fdr["sleeve_b"])

    def test_f08_04_retained_sleeve_beats_baseline_oos_net_profit(self) -> None:
        tour_mod = harness.require_contract("research.tournament", milestone="M2")
        ValidationReport = harness.require_contract("research.validation", "ValidationReport", milestone="M2")

        panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 539)
        report = tour_mod.run_tournament(panel=panel, seed=42)
        self.assertIsInstance(report, ValidationReport)
        self.assertEqual(len(report.pre_holdout_criteria_hash), 64)
        self.assertTrue(report.holdout_passed)
        self.assertGreaterEqual(len(report.retained_sleeves), 1)
        baseline_net = report.sleeve_metrics.get("baseline_buy_hold_pair", {}).get("oos_net_pnl_usd", 0.0)
        for sid in report.retained_sleeves:
            self.assertGreater(report.sleeve_metrics[sid]["oos_net_pnl_usd"], baseline_net)

    def test_f08_05_run_tournament_cli_emits_validation_report_and_doc(self) -> None:
        cli_path = harness.require_cli("run_tournament.py", milestone="M2")
        doc_path = harness.require_artifact("docs/hyperliquid_rv/TOURNAMENT_REPORT.md", milestone="M2")

        with harness.isolated_workspace() as ws:
            out_json = ws / "data" / "tournament_report.json"
            res = harness.run_cli(cli_path, ["--output-json", str(out_json)], cwd=ws)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertTrue(out_json.is_file())
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            for key in ("pre_holdout_criteria_hash", "sleeve_metrics", "spa_pvalue", "dsr_scores", "pbo", "holdout_passed", "retained_sleeves"):
                self.assertIn(key, payload)

        doc_text = doc_path.read_text(encoding="utf-8")
        self.assertGreaterEqual(len(doc_text), 1000)
        self.assertIn(payload["pre_holdout_criteria_hash"], doc_text)


class TestTier1F09RealisticBacktestSim(unittest.TestCase):
    """Tier 1 happy-path tests for F-09: Realistic Execution & Margin Backtest Simulator."""

    def test_f09_01_applies_tier0_perp_1_5bps_maker_and_4_5bps_taker_fees(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        BacktestTradeRecord = harness.require_contract("research.backtest_sim", "BacktestTradeRecord", milestone="M2")
        FeeSchedule = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")

        fees = FeeSchedule.from_user_fees(harness.load_fixture("hl_user_fees.json"))
        panel = _build_pit_panel(("ETH", "SOL"), 0, 40)

        rec_maker = sim_mod.simulate_pair_trade(
            panel=panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            entry_idx=5,
            exit_idx=15,
            notional_usd=1_000.0,
            order_type="Alo",
            fee_schedule=fees,
        )
        rec_taker = sim_mod.simulate_pair_trade(
            panel=panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            entry_idx=5,
            exit_idx=15,
            notional_usd=1_000.0,
            order_type="Ioc",
            fee_schedule=fees,
        )
        self.assertIsInstance(rec_maker, BacktestTradeRecord)
        self.assertGreaterEqual(rec_maker.fee_usd, 0.25)
        self.assertLessEqual(rec_maker.fee_usd, 0.35)
        self.assertGreaterEqual(rec_taker.fee_usd, 0.85)
        self.assertLessEqual(rec_taker.fee_usd, 0.95)
        self.assertAlmostEqual(rec_taker.fee_usd, 3.0 * rec_maker.fee_usd, delta=0.05)

    def test_f09_02_accrues_hourly_funding_cashflows_against_oracle_px(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        panel = _build_pit_panel(("ETH", "SOL"), 420, 440)

        rec_pos_carry = sim_mod.simulate_pair_trade(
            panel=panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),  # short ETH (+8bps), long SOL (-8bps) -> collects carry
            entry_idx=1,
            exit_idx=11,
            notional_usd=1_000.0,
            order_type="Alo",
        )
        rec_neg_carry = sim_mod.simulate_pair_trade(
            panel=panel,
            legs=("ETH", "SOL"),
            weights=(0.5, -0.5),
            entry_idx=1,
            exit_idx=11,
            notional_usd=1_000.0,
            order_type="Alo",
        )
        self.assertGreater(rec_pos_carry.funding_usd, 0.0)
        self.assertLess(rec_neg_carry.funding_usd, 0.0)

    def test_f09_03_models_l2_spread_depth_slippage_and_latency_delay(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        normal_panel = _build_pit_panel(("ETH", "SOL"), 0, 30, book_mode="normal")
        thin_panel = _build_pit_panel(("ETH", "SOL"), 0, 30, book_mode="thin_liquidity")

        rec_norm = sim_mod.simulate_pair_trade(
            panel=normal_panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            entry_idx=5,
            exit_idx=15,
            notional_usd=2_000.0,
            order_type="Ioc",
            latency_ms=100,
        )
        rec_thin = sim_mod.simulate_pair_trade(
            panel=thin_panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            entry_idx=5,
            exit_idx=15,
            notional_usd=2_000.0,
            order_type="Ioc",
            latency_ms=100,
        )
        self.assertGreater(rec_norm.slippage_usd, 0.0)
        self.assertGreater(rec_thin.slippage_usd, rec_norm.slippage_usd)
        self.assertGreaterEqual(rec_norm.entry_ts_ms, normal_panel["ETH"][5].ts_ms + 100)

    def test_f09_04_backtest_trade_record_conserves_pnl_accounting(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        BacktestTradeRecord = harness.require_contract("research.backtest_sim", "BacktestTradeRecord", milestone="M2")
        panel = _build_pit_panel(("ETH", "SOL"), 0, 40)

        rec = sim_mod.simulate_pair_trade(
            panel=panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            entry_idx=2,
            exit_idx=20,
            notional_usd=1_000.0,
            order_type="Ioc",
        )
        self.assertIsInstance(rec, BacktestTradeRecord)
        expected_net = rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd
        self.assertAlmostEqual(rec.net_pnl_usd, expected_net, places=6)
        self.assertGreater(rec.notional_usd, 0.0)
        self.assertGreaterEqual(rec.max_adverse_excursion_usd, 0.0)

    def test_f09_05_respects_sz_decimals_tick_rounding_and_2_3_mm_liquidation(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        # 1. szDecimals=0 (XRP) + quantize_price specs-aware lot/tick precision check
        calm_panel = _build_pit_panel(("XRP", "ETH"), 0, 40)
        rec_quant = sim_mod.simulate_pair_trade(
            panel=calm_panel,
            legs=("XRP", "ETH"),
            weights=(-0.5, 0.5),
            entry_idx=5,
            exit_idx=15,
            notional_usd=25.0,
            order_type="Alo",
            specs=specs,
        )
        self.assertGreaterEqual(rec_quant.notional_usd, 20.0)
        self.assertLessEqual(rec_quant.notional_usd, 26.0)
        self.assertGreater(abs(rec_quant.notional_usd - 25.0), 0.05)

        # 2. 2/3 MM cross-margin liquidation boundary discrimination
        panel = _build_pit_panel(("ETH", "SOL"), 295, 360)
        rec_safe = sim_mod.simulate_pair_trade(
            panel=panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            entry_idx=5,
            exit_idx=60,
            notional_usd=5_000.0,
            initial_equity_usd=1_500.0,
            specs=specs,
            margin_mode="cross",
        )
        self.assertNotIn("LIQUIDAT", rec_safe.exit_reason.upper())

        rec_liq = sim_mod.simulate_pair_trade(
            panel=panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            entry_idx=5,
            exit_idx=60,
            notional_usd=5_000.0,
            initial_equity_usd=250.0,
            specs=specs,
            margin_mode="cross",
        )
        self.assertIn("LIQUIDAT", rec_liq.exit_reason.upper())
        self.assertLess(rec_liq.net_pnl_usd, 0.0)


if __name__ == "__main__":
    unittest.main()
