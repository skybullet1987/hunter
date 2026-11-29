"""Comprehensive pure-stdlib unit tests for M3: F-10 (Sizing & Compounding) and F-11 (Portfolio Risk Manager)."""

from __future__ import annotations

import ast
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.data.quality import DataQualityReport  # noqa: E402
from src.hyperliquid_rv.exchange.client import ExchangeClient  # noqa: E402
from src.hyperliquid_rv.exchange.specs import AssetSpec, ExchangeSpecsRegistry, FeeSchedule  # noqa: E402
from src.hyperliquid_rv.portfolio.compounding import (  # noqa: E402
    assert_anti_martingale,
    compute_break_even_edge_bps,
    estimate_min_viable_capital,
    run_compounding_study,
    simulate_compounding_scenarios,
    simulate_compounding_stress,
    simulate_empirical_m2_track,
    verify_no_martingale,
)
from src.hyperliquid_rv.portfolio.risk_manager import (  # noqa: E402
    DeadManSwitchCommand,
    RiskCheckResult,
    RiskConfig,
    RiskManager,
)
from src.hyperliquid_rv.portfolio.sizing import (  # noqa: E402
    AllocationPlan,
    build_allocation_plan,
    compute_allocation_plan,
    correlation_adjusted_scale,
    fractional_kelly_leverage,
    risk_parity_weights,
    size_position,
    vol_target_notional,
)
from src.hyperliquid_rv.research.backtest_sim import BacktestTradeRecord  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from tests.hyperliquid_rv.e2e import harness  # noqa: E402


def _load_specs() -> ExchangeSpecsRegistry:
    perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
    return ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)


@dataclass(frozen=True)
class _DummyTradeThesis:
    thesis_id: str
    sleeve_id: str
    pair_id: str
    legs: tuple[str, ...]
    target_sizes: tuple[float, ...]
    hedge_ratio: float
    entry_z: float
    target_z: float
    stop_z: float
    time_stop_sec: int
    max_exposure_usd: float
    expected_net_edge_bps: float
    created_ts_ms: int


class _DummySigner:
    def sign_l1_action(
        self,
        action,
        nonce_ms,
        *,
        is_mainnet=False,
        vault_address=None,
        expires_after_ms=None,
    ):
        _ = (action, nonce_ms, is_mainnet, vault_address, expires_after_ms)
        return {"r": "0x1", "s": "0x2", "v": 27}


class TestF10SizingAndCompounding(unittest.TestCase):
    """F-10 unit tests: sizing primitives, constraints, dual-track compounding & anti-martingale."""

    def test_allocation_ladder_250_to_5000_and_6leg_rejection(self) -> None:
        specs = _load_specs()
        for eq in (250.0, 500.0, 1000.0, 2000.0, 3500.0, 5000.0):
            plan = build_allocation_plan(
                equity_usd=eq,
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                weights=(-0.5, 0.5),
                expected_return_bps=28.0,
                spread_vol_bps=45.0,
                specs=specs,
            )
            self.assertTrue(plan.allowed, msg=plan.reject_reason)
            self.assertEqual(len(plan.leg_notionals_usd), 2)
            self.assertTrue(all(abs(x) >= 10.0 for x in plan.leg_notionals_usd))

        # $250 with 20% cap across 6 legs = $8.33/leg < $10.00 -> rejected
        bad_6leg = compute_allocation_plan(
            equity_usd=250.0,
            pair_id="6LEG",
            legs=("BTC", "ETH", "SOL", "XRP", "ARB", "THIN"),
            expected_return_bps=12.0,
            spread_vol_bps=60.0,
            specs=specs,
            max_pair_gross_pct=0.20,
        )
        self.assertFalse(bad_6leg.allowed)
        self.assertIn("BELOW_MIN_LEG_NOTIONAL", bad_6leg.reject_reason)

    def test_specs_delisted_only_isolated_and_sz_decimals_quantization(self) -> None:
        specs = _load_specs()
        delisted = size_position(
            equity_usd=1000.0,
            pair_id="MATIC-ETH",
            legs=("MATIC", "ETH"),
            specs=specs,
        )
        self.assertFalse(delisted.allowed)
        self.assertIn("ASSET_DELISTED", delisted.reject_reason)

        xten_cross = size_position(
            equity_usd=1000.0,
            pair_id="XTEN-SOL",
            legs=("XTEN", "SOL"),
            specs=specs,
            margin_mode="cross",
        )
        self.assertFalse(xten_cross.allowed)
        self.assertIn("ONLY_ISOLATED", xten_cross.reject_reason)

        xten_iso = size_position(
            equity_usd=1000.0,
            pair_id="XTEN-SOL",
            legs=("XTEN", "SOL"),
            specs=specs,
            margin_mode="isolated",
        )
        self.assertTrue(xten_iso.allowed)

        # XRP has szDecimals=0 (integer lots)
        xrp_plan = build_allocation_plan(
            equity_usd=250.0,
            pair_id="SOL-XRP",
            legs=("SOL", "XRP"),
            specs=specs,
            ref_prices={"SOL": 50.0, "XRP": 0.95},
        )
        self.assertTrue(xrp_plan.allowed)
        xrp_sz = abs(xrp_plan.leg_notionals_usd[1]) / 0.95
        self.assertAlmostEqual(xrp_sz, round(xrp_sz), places=6)

    def test_sizing_primitives_and_invalid_inputs_non_crashing(self) -> None:
        self.assertEqual(fractional_kelly_leverage(0.0, 40.0), 0.0)
        self.assertEqual(fractional_kelly_leverage(-10.0, 40.0), 0.0)
        self.assertEqual(fractional_kelly_leverage(20.0, 0.0), 0.0)
        k1 = fractional_kelly_leverage(30.0, 40.0, 0.25, 5.0)
        k2 = fractional_kelly_leverage(30.0, 80.0, 0.25, 5.0)
        self.assertGreater(k1, k2)

        vt = vol_target_notional(1000.0, 0.15, 0.30, 3.0)
        self.assertAlmostEqual(vt, 500.0, places=6)

        rp = risk_parity_weights({"ETH": 0.40, "SOL": 0.80})
        self.assertAlmostEqual(sum(rp.values()), 1.0, places=6)
        self.assertGreater(rp["ETH"], rp["SOL"])

        self.assertGreater(correlation_adjusted_scale(0.0), correlation_adjusted_scale(0.95))
        self.assertGreaterEqual(correlation_adjusted_scale(0.95), correlation_adjusted_scale(1.0))

        for bad_eq in (0.0, -100.0, float("nan"), float("inf")):
            p = build_allocation_plan(bad_eq, "ETH-SOL", ("ETH", "SOL"))
            self.assertFalse(p.allowed)

    def test_break_even_distinguishes_per_leg_vs_gross_pair_notional(self) -> None:
        alo = compute_break_even_edge_bps(maker_legs=4, taker_legs=0, slippage_bps=0.20, leverage=1.5)
        ioc = compute_break_even_edge_bps(maker_legs=0, taker_legs=4, slippage_bps=2.50, leverage=1.5)
        self.assertAlmostEqual(alo["rt_fee_bps_per_leg"], 6.0, places=6)
        self.assertAlmostEqual(alo["rt_fee_bps_gross_pair"], 3.0, places=6)
        self.assertAlmostEqual(ioc["rt_fee_bps_per_leg"], 18.0, places=6)
        self.assertAlmostEqual(ioc["rt_fee_bps_gross_pair"], 9.0, places=6)
        self.assertGreater(ioc["break_even_edge_bps"], alo["break_even_edge_bps"])

    def test_compounding_dual_track_stress_and_anti_martingale(self) -> None:
        scenarios = simulate_compounding_scenarios(
            starting_capitals=(250.0, 500.0, 1000.0, 2000.0, 3500.0, 5000.0),
            horizon_days=90,
            seed=42,
            n_paths=150,
        )
        for cap in (250.0, 1000.0, 5000.0):
            self.assertGreaterEqual(
                scenarios["aggressive"][cap]["p95_max_drawdown"],
                scenarios["conservative"][cap]["p95_max_drawdown"],
            )
            self.assertGreaterEqual(
                scenarios["aggressive"][cap]["ruin_probability"],
                scenarios["conservative"][cap]["ruin_probability"],
            )

        stress = simulate_compounding_stress(
            starting_capitals=(250.0, 1000.0, 5000.0),
            leverage_grid=(1.0, 2.0, 5.0, 10.0),
            spread_divergence_mult=4.0,
            simultaneous_leg_shock=True,
            n_paths=120,
        )
        self.assertGreater(stress["ruin_prob_at_max_leverage"], 0.0)

        emp = simulate_empirical_m2_track(
            starting_capitals=(250.0, 1000.0, 5000.0),
            n_paths=100,
        )
        if emp["available"]:
            self.assertFalse(emp["holdout_passed"])
            self.assertEqual(emp["retained_sleeves"], [])
            self.assertGreater(emp["spa_pvalue"], 0.5)
            self.assertGreater(emp["pbo"], 0.5)

        self.assertAlmostEqual(estimate_min_viable_capital(10.0, 2, 2, 2.0, 2.0), 40.0, places=6)
        self.assertAlmostEqual(estimate_min_viable_capital(10.0, 2, 2, 1.0, 2.0), 80.0, places=6)

        good_plans = [
            build_allocation_plan(eq, "ETH-SOL", ("ETH", "SOL"), peak_equity_usd=1000.0, prior_trade_pnl_usd=-50.0)
            for eq in (1000.0, 850.0, 700.0)
        ]
        self.assertTrue(verify_no_martingale(good_plans))
        bad_plans = [
            AllocationPlan(1000.0, "ETH-SOL", (-200.0, 200.0), 0.4, 20.0, 0.0, True, ""),
            AllocationPlan(800.0, "ETH-SOL", (-600.0, 600.0), 1.5, 90.0, 0.0, True, ""),
        ]
        self.assertFalse(assert_anti_martingale(bad_plans))

        sample_trades = [
            BacktestTradeRecord(
                trade_id=f"t{i}",
                sleeve_id="s3",
                pair_id="ETH-SOL",
                entry_ts_ms=1700000000000 + i * 3600_000,
                exit_ts_ms=1700000000000 + (i + 2) * 3600_000,
                gross_pnl_usd=6.0 if i % 3 != 0 else -3.0,
                fee_usd=0.3,
                funding_usd=0.0,
                slippage_usd=0.1,
                net_pnl_usd=(6.0 if i % 3 != 0 else -3.0) - 0.4,
                notional_usd=400.0,
                max_adverse_excursion_usd=5.0,
                exit_reason="target",
            )
            for i in range(12)
        ]
        study = run_compounding_study(sample_trades, capitals=(250.0, 1000.0, 5000.0), n_paths=100)
        self.assertIn("base", study)

    def test_anti_martingale_loss_to_scratch_and_integer_lot_quantization(self) -> None:
        specs = _load_specs()

        # Loss-to-scratch transition under peak drawdown must remain strictly non-escalating
        p950 = build_allocation_plan(
            950.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=28.0, spread_vol_bps=45.0,
            peak_equity_usd=1000.0, prior_trade_pnl_usd=-50.0,
        )
        p949 = build_allocation_plan(
            949.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=28.0, spread_vol_bps=45.0,
            peak_equity_usd=1000.0, prior_trade_pnl_usd=0.0,
        )
        self.assertTrue(p950.allowed and p949.allowed)
        self.assertTrue(verify_no_martingale([p950, p949]))

        p1000 = build_allocation_plan(
            1000.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=28.0, spread_vol_bps=45.0,
            prior_trade_pnl_usd=-100.0,
        )
        p900 = build_allocation_plan(
            900.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=28.0, spread_vol_bps=45.0,
            peak_equity_usd=1000.0, prior_trade_pnl_usd=0.0,
        )
        self.assertTrue(p1000.allowed and p900.allowed)
        self.assertTrue(verify_no_martingale([p1000, p900]))

        # Integer-lot XRP-XTEN quantization must not silently raise leverage on equity dip
        q1 = build_allocation_plan(
            250.0, "XRP-XTEN", ("XRP", "XTEN"), expected_return_bps=28.0, spread_vol_bps=45.0,
            specs=specs, margin_mode="isolated", ref_prices={"XRP": 10.0, "XTEN": 10.0}, peak_equity_usd=250.0,
        )
        q2 = build_allocation_plan(
            249.5, "XRP-XTEN", ("XRP", "XTEN"), expected_return_bps=28.0, spread_vol_bps=45.0,
            specs=specs, margin_mode="isolated", ref_prices={"XRP": 10.0, "XTEN": 10.0}, peak_equity_usd=250.0,
        )
        self.assertTrue(verify_no_martingale([q1, q2]))

        # When stepping down integer lots drops below $10/leg, post-quantization escalation rejects cleanly
        q_rej = build_allocation_plan(
            249.5, "XRP-XTEN", ("XRP", "XTEN"), expected_return_bps=28.0, spread_vol_bps=45.0,
            specs=specs, margin_mode="isolated", ref_prices={"XRP": 25.0, "XTEN": 25.0},
            peak_equity_usd=250.0,
        )
        self.assertFalse(q_rej.allowed)
        self.assertIn("ANTI_MARTINGALE_QUANTIZATION_ESCALATION", q_rej.reject_reason)

    def test_sizing_fail_closed_nan_inf_non_numeric_and_non_positive_confidence(self) -> None:
        specs = _load_specs()
        bad_kwargs_list = [
            {"funding_bleed_bps_hr": float("nan")},
            {"funding_bleed_bps_hr": float("inf")},
            {"funding_bleed_bps_hr": "bad"},
            {"expected_hold_hours": float("nan")},
            {"expected_hold_hours": -1.0},
            {"peak_equity_usd": float("nan")},
            {"peak_equity_usd": "bad"},
            {"prior_trade_pnl_usd": float("nan")},
            {"prior_trade_pnl_usd": "bad"},
            {"prior_leverage": float("nan")},
            {"prior_leverage": "bad"},
            {"confidence": 0.0},
            {"confidence": -0.5},
            {"confidence": float("nan")},
            {"confidence": "bad"},
            {"min_leg_notional_usd": float("nan")},
            {"min_leg_notional_usd": "bad"},
            {"max_pair_gross_pct": float("nan")},
            {"max_pair_gross_pct": "bad"},
            {"per_leg_notional_usd": float("nan")},
            {"per_leg_notional_usd": "bad"},
            {"max_leverage": float("nan")},
            {"max_leverage": "bad"},
            {"avg_cross_corr": float("nan")},
            {"avg_cross_corr": "bad"},
            {"expected_return_bps": float("nan")},
            {"spread_vol_bps": float("nan")},
        ]
        for kw in bad_kwargs_list:
            plan = build_allocation_plan(1000.0, "ETH-SOL", ("ETH", "SOL"), specs=specs, **kw)
            self.assertFalse(plan.allowed, msg=f"Expected rejection for {kw!r}")
            self.assertTrue(len(plan.reject_reason) > 0, msg=f"Missing reject_reason for {kw!r}")

    def test_taker_fees_invalid_ref_prices_and_post_quantization_directional_imbalance(self) -> None:
        specs = _load_specs()
        # Alo maker RT is 3.0 bps gross (5.0 bps allowed); Ioc/taker RT is 9.0 bps gross (5.0 bps rejected, 12.0 bps allowed)
        p_alo = build_allocation_plan(1000.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=5.0, order_type="Alo")
        p_ioc_low = build_allocation_plan(1000.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=5.0, order_type="Ioc")
        p_taker_low = build_allocation_plan(1000.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=5.0, is_taker=True)
        p_ioc_ok = build_allocation_plan(1000.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=12.0, order_type="Ioc")
        self.assertTrue(p_alo.allowed)
        self.assertFalse(p_ioc_low.allowed)
        self.assertFalse(p_taker_low.allowed)
        self.assertTrue(p_ioc_ok.allowed)

        # Invalid leg reference prices reject fail-closed rather than skipping quantization
        for bad_px in (float("nan"), float("inf"), 0.0, -5.0, "bad"):
            p_px = build_allocation_plan(
                1000.0, "XRP-ETH", ("XRP", "ETH"), specs=specs, ref_prices={"XRP": bad_px, "ETH": 2000.0},
            )
            self.assertFalse(p_px.allowed)
            self.assertIn("INVALID_REFERENCE_PRICE", p_px.reject_reason)

        # Small account XRP-ETH neutral weights step down heavier ETH leg to avoid 21% directional skew
        p_bal = build_allocation_plan(
            250.0, "XRP-ETH", ("XRP", "ETH"), weights=(-0.5, 0.5), specs=specs,
            ref_prices={"XRP": 25.0, "ETH": 2000.0},
        )
        self.assertTrue(p_bal.allowed, msg=p_bal.reject_reason)
        gross_bal = sum(abs(x) for x in p_bal.leg_notionals_usd)
        self.assertLessEqual(abs(sum(p_bal.leg_notionals_usd)) / gross_bal, 0.10)
        self.assertTrue(all(abs(x) >= 10.0 for x in p_bal.leg_notionals_usd))

        # Unbalanceable coarse integer lots reject cleanly
        p_unbal = build_allocation_plan(
            250.0, "XRP-XTEN", ("XRP", "XTEN"), weights=(-0.5, 0.5), specs=specs, margin_mode="isolated",
            ref_prices={"XRP": 25.0, "XTEN": 18.0},
        )
        self.assertFalse(p_unbal.allowed)
        self.assertIn("POST_QUANTIZATION_DIRECTIONAL_IMBALANCE", p_unbal.reject_reason)

    def test_track_a_dynamic_schema_binding_and_isolated_margin_containment(self) -> None:
        from scripts.hyperliquid_rv.run_compounding_study import _render_study_markdown, build_study_payload

        t_orig = REPO_ROOT / "data" / "hyperliquid_rv" / "tournament_results.json"
        if t_orig.is_file():
            raw = json.loads(t_orig.read_text(encoding="utf-8"))
            raw["metadata"]["n_coins"] = 42
            raw["metadata"]["n_bars"] = 4800
            raw["wfo_summary"]["n_folds"] = 60
            raw["sleeve_metrics"]["sleeve_3_adaptive_zscore_mr"]["train_net_pnl_usd"] = 5000.0
            raw["sleeve_metrics"]["sleeve_3_adaptive_zscore_mr"]["val_net_pnl_usd"] = 1000.0
            raw["wfo_summary"]["per_sleeve_fold_net_pnl_usd"]["sleeve_3_adaptive_zscore_mr"] = [10.0, 20.0, 30.0]

            with tempfile.TemporaryDirectory() as td:
                mod_path = Path(td) / "mod_tournament.json"
                mod_path.write_text(json.dumps(raw), encoding="utf-8")
                emp_base = simulate_empirical_m2_track(t_orig, starting_capitals=(1000.0,), n_paths=60)
                emp_mod = simulate_empirical_m2_track(mod_path, starting_capitals=(1000.0,), n_paths=60)
                self.assertAlmostEqual(emp_mod["sleeve_3_train_net_usd"], 5000.0, places=6)
                self.assertAlmostEqual(emp_mod["sleeve_3_val_net_usd"], 1000.0, places=6)
                self.assertAlmostEqual(emp_mod["sleeve_3_wfo_sum_usd"], 60.0, places=6)
                self.assertNotAlmostEqual(
                    emp_mod["pools"]["empirical_sleeve3_full_sample"][1000.0]["terminal_median_usd"],
                    emp_base["pools"]["empirical_sleeve3_full_sample"][1000.0]["terminal_median_usd"],
                    places=2,
                )

                payload = build_study_payload(capitals=(250.0, 1000.0), n_paths=60, tournament_json=mod_path)
                md = _render_study_markdown(payload)
                self.assertIn("`42` coins, `4,800` 1h bars, `60` WFO folds", md)
                self.assertIn("Min-Notional Skip %", md)
                self.assertIn("Non-Jump Conditional Edge", md)

        # Isolated margin caps liquidation loss to single-pair isolated margin vs full cross wipeout
        sc_iso = simulate_compounding_scenarios(
            starting_capitals=(1000.0,), horizon_days=90, seed=42, spread_divergence_mult=3.0,
            simultaneous_leg_shock=True, n_paths=120, margin_mode="isolated", mmf=0.1667,
        )
        sc_cross = simulate_compounding_scenarios(
            starting_capitals=(1000.0,), horizon_days=90, seed=42, spread_divergence_mult=3.0,
            simultaneous_leg_shock=True, n_paths=120, margin_mode="cross", mmf=0.1667,
        )
        self.assertGreater(
            sc_iso["aggressive"][1000.0]["terminal_median_usd"],
            sc_cross["aggressive"][1000.0]["terminal_median_usd"],
        )

    def test_spot_and_hip3_fee_gating_partial_ref_prices_and_custom_passing_markdown(self) -> None:
        from scripts.hyperliquid_rv.run_compounding_study import _render_study_markdown, build_study_payload

        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        spot_meta, _ = harness.load_fixture("hl_spot_meta.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta, spot_meta=spot_meta)

        # Spot fees: 4.0 bps maker (8.0 bps 2-leg RT), 7.0 bps taker (14.0 bps 2-leg RT)
        spot_alo_neg = build_allocation_plan(
            1000.0, "PURR-@5", ("PURR/USDC", "@5"), expected_return_bps=5.0, spread_vol_bps=35.0,
            specs=specs, order_type="Alo", ref_prices={"PURR/USDC": 0.082, "@5": 20.0},
        )
        self.assertFalse(spot_alo_neg.allowed)
        self.assertEqual(spot_alo_neg.reject_reason, "NON_POSITIVE_EXPECTED_EDGE")

        spot_ioc_neg = build_allocation_plan(
            1000.0, "PURR-@5", ("PURR/USDC", "@5"), expected_return_bps=11.0, spread_vol_bps=35.0,
            specs=specs, order_type="Ioc", ref_prices={"PURR/USDC": 0.082, "@5": 20.0},
        )
        self.assertFalse(spot_ioc_neg.allowed)
        self.assertEqual(spot_ioc_neg.reject_reason, "NON_POSITIVE_EXPECTED_EDGE")

        spot_alo_pos = build_allocation_plan(
            1000.0, "PURR-@5", ("PURR/USDC", "@5"), expected_return_bps=12.0, spread_vol_bps=35.0,
            specs=specs, order_type="Alo", ref_prices={"PURR/USDC": 0.082, "@5": 20.0},
        )
        self.assertTrue(spot_alo_pos.allowed, msg=spot_alo_pos.reject_reason)

        # HIP-3 deployer_fee_scale=2.0 -> 3.0 bps/side Alo -> 6.0 bps RT
        hip3_specs = ExchangeSpecsRegistry(
            perps={},
            spots={},
            hip3_perps={
                "xyz:HI1": AssetSpec("xyz:HI1", 110001, "hip3_perp", "xyz", 2, 10, False, False, 0, deployer_fee_scale=2.0),
                "xyz:HI2": AssetSpec("xyz:HI2", 110002, "hip3_perp", "xyz", 2, 10, False, False, 0, deployer_fee_scale=2.0),
            },
            margin_tables={},
            fee_schedule=FeeSchedule(),
            perp_dex_names=("xyz",),
        )
        hip3_neg = build_allocation_plan(
            1000.0, "HI1-HI2", ("xyz:HI1", "xyz:HI2"), expected_return_bps=5.0, spread_vol_bps=35.0,
            specs=hip3_specs, order_type="Alo", ref_prices={"xyz:HI1": 100.0, "xyz:HI2": 100.0},
        )
        self.assertFalse(hip3_neg.allowed)
        self.assertEqual(hip3_neg.reject_reason, "NON_POSITIVE_EXPECTED_EDGE")

        hip3_pos = build_allocation_plan(
            1000.0, "HI1-HI2", ("xyz:HI1", "xyz:HI2"), expected_return_bps=8.0, spread_vol_bps=35.0,
            specs=hip3_specs, order_type="Alo", ref_prices={"xyz:HI1": 100.0, "xyz:HI2": 100.0},
        )
        self.assertTrue(hip3_pos.allowed, msg=hip3_pos.reject_reason)

        # Core perp remains 3.0 bps Alo / 9.0 bps Ioc unchanged
        core_alo = build_allocation_plan(
            1000.0, "ETH-SOL", ("ETH", "SOL"), expected_return_bps=5.0, spread_vol_bps=35.0,
            specs=specs, order_type="Alo", ref_prices={"ETH": 2000.0, "SOL": 100.0},
        )
        self.assertTrue(core_alo.allowed, msg=core_alo.reject_reason)

        # Partial ref_prices must reject fail-closed rather than leaving one leg unquantized
        p_partial = build_allocation_plan(
            1000.0, "XRP-ETH", ("XRP", "ETH"), specs=specs, ref_prices={"ETH": 2000.0},
        )
        self.assertFalse(p_partial.allowed)
        self.assertEqual(p_partial.reject_reason, "MISSING_REFERENCE_PRICE:XRP")

        # Custom passing --tournament-json renders consistent Markdown without contradictory negative prose
        t_orig = REPO_ROOT / "data" / "hyperliquid_rv" / "tournament_results.json"
        if t_orig.is_file():
            raw = json.loads(t_orig.read_text(encoding="utf-8"))
            raw["holdout_passed"] = True
            raw["retained_sleeves"] = ["sleeve_3_adaptive_zscore_mr"]
            raw["sleeve_metrics"]["sleeve_3_adaptive_zscore_mr"]["train_net_pnl_usd"] = 5000.0
            raw["sleeve_metrics"]["sleeve_3_adaptive_zscore_mr"]["val_net_pnl_usd"] = 2500.0
            raw["sleeve_metrics"]["sleeve_3_adaptive_zscore_mr"]["dsr"] = 0.91
            raw["wfo_summary"]["per_sleeve_fold_net_pnl_usd"]["sleeve_3_adaptive_zscore_mr"] = [100.0] * 12
            with tempfile.TemporaryDirectory() as td:
                pass_json = Path(td) / "pass_tournament.json"
                pass_json.write_text(json.dumps(raw), encoding="utf-8")
                payload = build_study_payload(capitals=(250.0, 1000.0), n_paths=60, tournament_json=pass_json)
                md = _render_study_markdown(payload)
                self.assertNotIn("Zero retained sleeves passed M2 holdout gates", md)
                self.assertNotIn("0.910 < 0.75", md)
                self.assertIn("DSR = 0.910 >= 0.75", md)
                self.assertIn("holdout_passed = True", md)
                self.assertIn("Holdout gates passed", md)


class TestF11All13RiskControls(unittest.TestCase):
    """Verify all 13 portfolio risk controls (happy path + breach rejection)."""

    def test_controls_1_to_4_gross_net_pair_asset_and_specs(self) -> None:
        specs = _load_specs()
        rm = RiskManager(
            max_gross_leverage=2.0,
            max_net_fraction=0.25,
            max_pair_fraction=0.50,
            max_asset_fraction=0.40,
            max_concurrent_pairs=2,
        )
        ok = AllocationPlan(1000.0, "ETH-SOL", (-200.0, 200.0), 0.4, 20.0, 1.0, True, "")
        self.assertTrue(rm.approve_entry(ok, {"equity_usd": 1000.0, "specs": specs}).allowed)

        # 1. Gross breach
        bad_gross = AllocationPlan(1000.0, "ETH-SOL", (-1200.0, 1200.0), 2.4, 100.0, 0.0, True, "")
        self.assertIn("GROSS_EXPOSURE_LIMIT", rm.approve_entry(bad_gross, {"equity_usd": 1000.0}).breaches)

        # 2. Net & Net Beta breach
        bad_net = AllocationPlan(1000.0, "ETH-SOL", (300.0, 50.0), 0.35, 30.0, 0.0, True, "")
        r_net = rm.approve_entry(bad_net, {"equity_usd": 1000.0, "net_beta_usd": 100.0})
        self.assertIn("NET_EXPOSURE_LIMIT", r_net.breaches)
        self.assertIn("NET_BETA_LIMIT", r_net.breaches)

        # 3. Pair & Max Concurrent Pairs breach
        bad_pair = AllocationPlan(1000.0, "ETH-SOL", (-300.0, 300.0), 0.6, 30.0, 0.0, True, "")
        self.assertIn("PAIR_EXPOSURE_LIMIT", rm.approve_entry(bad_pair, {"equity_usd": 1000.0}).breaches)
        r_conc = rm.approve_entry(
            ok,
            {"equity_usd": 1000.0, "open_pairs": {"BTC-ETH": {"gross_notional_usd": 100.0}, "SOL-XRP": {"gross_notional_usd": 100.0}}},
        )
        self.assertIn("MAX_CONCURRENT_PAIRS", r_conc.breaches)

        # 4. Per-asset & specs (MATIC delisted, XTEN cross-only)
        bad_asset = AllocationPlan(1000.0, "ETH-SOL", (-450.0, 450.0), 0.9, 40.0, 0.0, True, "")
        self.assertIn("ASSET_EXPOSURE_LIMIT:ETH", rm.approve_entry(bad_asset, {"equity_usd": 1000.0}).breaches)

        matic = AllocationPlan(1000.0, "MATIC-ETH", (-100.0, 100.0), 0.2, 20.0, 0.0, True, "")
        self.assertIn("ASSET_DELISTED:MATIC", rm.approve_entry(matic, {"equity_usd": 1000.0, "specs": specs}).breaches)

        xten = AllocationPlan(1000.0, "XTEN-SOL", (-100.0, 100.0), 0.2, 20.0, 0.0, True, "")
        self.assertIn(
            "ONLY_ISOLATED_CROSS_FORBIDDEN:XTEN",
            rm.approve_entry(xten, {"equity_usd": 1000.0, "specs": specs, "margin_mode": "cross"}).breaches,
        )

    def test_controls_5_to_8_corr_funding_margin_and_two_thirds_mm(self) -> None:
        accounts = harness.load_fixture("hl_accounts.json")
        specs = _load_specs()
        rm = RiskManager(max_cross_pair_corr=0.75, max_funding_bleed_bps_hr=5.0, max_margin_utilization=0.65)
        plan = AllocationPlan(1000.0, "ETH-SOL", (-150.0, 150.0), 0.3, 20.0, 1.0, True, "")

        # 5. Cross-pair corr & cluster cap
        r_corr = rm.approve_entry(
            plan,
            {"equity_usd": 1000.0, "open_pairs": {"BTC-ETH": {"corr": 0.90, "gross_notional_usd": 600.0}}},
        )
        self.assertFalse(r_corr.allowed)
        self.assertTrue(any("CROSS_PAIR_CORRELATION_LIMIT" in b for b in r_corr.breaches))
        self.assertIn("CORRELATED_CLUSTER_EXPOSURE_LIMIT", r_corr.breaches)

        # 6. 1h & 24h funding bleed
        r_fund = rm.approve_entry(
            plan,
            {"equity_usd": 1000.0, "expected_funding_bleed_bps_hr": 8.0, "daily_funding_bleed_bps": 192.0, "hourly_funding_usd": -10.0},
        )
        self.assertFalse(r_fund.allowed)
        self.assertTrue(any("FUNDING_BLEED_HOURLY_BUDGET" in b for b in r_fund.breaches))
        self.assertIn("FUNDING_BLEED_EQUITY_BUDGET", r_fund.breaches)

        # 7. Margin utilization
        r_mrg = rm.approve_entry(plan, {"equity_usd": 1000.0, "margin_used_usd": 640.0})
        self.assertIn("MARGIN_UTILIZATION_LIMIT", r_mrg.breaches)

        # 8. 2/3 MM cross backstop vs XTEN isolated containment
        r_iso = rm.approve_entry(
            plan,
            {"equity_usd": 900.0, "clearinghouse_state": accounts["acct_backstop_liq_isolated"]["clearinghouseState"], "specs": specs},
        )
        self.assertFalse(r_iso.allowed)
        self.assertTrue(any("ISOLATED_LIQ_RISK:XTEN" in b for b in r_iso.breaches))
        self.assertFalse(rm._hard_halt_latched)

        r_cross = rm.approve_entry(
            plan,
            {"equity_usd": 25.0, "clearinghouse_state": accounts["acct_backstop_liq_cross"]["clearinghouseState"], "specs": specs},
        )
        self.assertFalse(r_cross.allowed)
        self.assertEqual(r_cross.state, "HALTED")
        self.assertIn("BACKSTOP_LIQUIDATION_BREACH", r_cross.breaches)
        self.assertTrue(rm._hard_halt_latched)

    def test_controls_9_to_13_liquidity_divergence_regime_dq_and_anti_martingale(self) -> None:
        rm = RiskManager()
        plan = AllocationPlan(1000.0, "ETH-SOL", (-150.0, 150.0), 0.3, 20.0, 0.0, True, "")

        # 9. Liquidity collapse & spread blowout
        r_liq = rm.approve_entry(plan, {"equity_usd": 1000.0, "min_l2_depth_usd": 60.0, "spread_blowout_mult": 7.0})
        self.assertFalse(r_liq.allowed)
        self.assertTrue(any("LIQUIDITY_COLLAPSE" in b for b in r_liq.breaches))
        self.assertTrue(any("SPREAD_BLOWOUT" in b for b in r_liq.breaches))

        # 10. Spread divergence & MAE stop
        r_div = rm.approve_entry(
            plan,
            {"equity_usd": 1000.0, "open_pairs": {"ETH-SOL": {"zscore": 4.2, "stop_z": 3.5, "mae_usd": 150.0}}},
        )
        self.assertFalse(r_div.allowed)
        self.assertIn("SPREAD_DIVERGENCE_STOP:ETH-SOL", r_div.breaches)
        self.assertIn("MAE_STOP_BREACH:ETH-SOL", r_div.breaches)

        # 11. Regime shift
        for reg in ("CRISIS_JUMP", "CORRELATION_BREAKDOWN", "crisis"):
            rm_local = RiskManager()
            r_reg = rm_local.approve_entry(plan, {"equity_usd": 1000.0, "regime_label": reg})
            self.assertFalse(r_reg.allowed)

        # 12. Data quality & WS outage
        bad_dq = DataQualityReport(False, ("ETH",), ("SOL",), 6500, ("BTC",))
        r_dq = RiskManager().approve_entry(plan, {"equity_usd": 1000.0, "data_quality": bad_dq, "ws_connected": False})
        self.assertEqual(r_dq.state, "HALTED")
        self.assertIn("DATA_QUALITY_UNHEALTHY", r_dq.breaches)
        self.assertIn("EXCHANGE_OR_WS_OUTAGE", r_dq.breaches)

        # 13. Anti-martingale
        r_mart = RiskManager().approve_entry(
            AllocationPlan(900.0, "ETH-SOL", (-300.0, 300.0), 1.5, 50.0, 0.0, True, ""),
            {
                "equity_usd": 900.0,
                "peak_equity_usd": 1000.0,
                "prior_leverage": 1.0,
                "prior_notional_usd": 200.0,
                "is_averaging_down": True,
                "open_pair_unrealized_pnl": {"ETH-SOL": -25.0},
            },
        )
        self.assertFalse(r_mart.allowed)
        self.assertIn("MARTINGALE_AVERAGING_DOWN_FORBIDDEN", r_mart.breaches)
        self.assertIn("POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN", r_mart.breaches)
        self.assertIn("ANTI_MARTINGALE_NOTIONAL_ESCALATION_FORBIDDEN", r_mart.breaches)


class TestF11CircuitBreakerAndDeadManSwitch(unittest.TestCase):
    """Hysteresis, cooldown, latched reset, and MockHyperliquidServer scheduleCancel quota tests."""

    def test_hysteresis_cooldown_and_latched_halt_reset(self) -> None:
        rm = RiskManager(
            degraded_drawdown_pct=0.05,
            halt_drawdown_pct=0.12,
            recover_drawdown_pct=0.025,
            halt_cooldown_ms=300_000,
            min_healthy_recovery_checks=2,
        )
        plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 15.0, 0.0, True, "")

        # Trip HALTED at 15% DD at t=1_000_000
        r_halt = rm.approve_entry(plan, {"equity_usd": 850.0, "peak_equity_usd": 1000.0, "ts_ms": 1_000_000})
        self.assertEqual(r_halt.state, "HALTED")
        self.assertFalse(r_halt.allowed)

        # Inside cooldown -> remains HALTED even at 0% DD
        r_early = rm.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_100_000})
        self.assertEqual(r_early.state, "HALTED")
        self.assertFalse(r_early.allowed)

        # After cooldown, partial recovery at 4% DD (> 2.5% recover_drawdown_pct) -> stays DEGRADED, not RUNNING
        r_partial = rm.approve_entry(plan, {"equity_usd": 960.0, "peak_equity_usd": 1000.0, "ts_ms": 1_400_000})
        self.assertEqual(r_partial.state, "DEGRADED")

        # Full recovery requires min_healthy_recovery_checks=2 checks
        r_chk1 = rm.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_401_000})
        self.assertEqual(r_chk1.state, "DEGRADED")
        r_chk2 = rm.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_402_000})
        self.assertEqual(r_chk2.state, "RUNNING")
        self.assertTrue(r_chk2.allowed)

        # Dead-man switch MUST NOT auto-clear; requires operator_ack=True
        rm.trigger_dead_man_switch("test_latch", now_ms=1_500_000)
        with self.assertRaises(ValueError):
            rm.clear_dead_man_switch(operator_ack=False)
        r_still = rm.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 2_000_000})
        self.assertEqual(r_still.state, "HALTED")
        rm.reset_circuit_breaker(operator_ack=True, reason="operator_verified")
        self.assertEqual(rm.state, "RUNNING")

    def test_second_halt_cooldown_and_entry_validation_edge_cases(self) -> None:
        specs = _load_specs()
        plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 10.0, 0.0, True, "")

        # 1. Second-halt cooldown under RiskConfig.conservative() (min_healthy_recovery_checks=3)
        rm_cons = RiskManager(RiskConfig.conservative())
        self.assertEqual(
            rm_cons.approve_entry(plan, {"equity_usd": 850.0, "peak_equity_usd": 1000.0, "ts_ms": 1_000_000}).state,
            "HALTED",
        )
        self.assertEqual(
            rm_cons.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_300_000}).state,
            "DEGRADED",
        )
        self.assertEqual(
            rm_cons.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_301_000}).state,
            "DEGRADED",
        )
        r_run = rm_cons.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_302_000})
        self.assertEqual(r_run.state, "RUNNING")
        self.assertIsNone(rm_cons._halt_ts_ms)

        # Second halt at t=5_000_000 must record new halt timestamp and enforce 300s cooldown
        self.assertEqual(
            rm_cons.approve_entry(plan, {"equity_usd": 850.0, "peak_equity_usd": 1000.0, "ts_ms": 5_000_000}).state,
            "HALTED",
        )
        self.assertEqual(rm_cons._halt_ts_ms, 5_000_000)
        r_second_cool = rm_cons.approve_entry(
            plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 5_001_000}
        )
        self.assertEqual(r_second_cool.state, "HALTED")
        self.assertFalse(r_second_cool.allowed)

        # 2. Second-halt cooldown via intermediate-DD DEGRADED -> RUNNING recovery (min_healthy_recovery_checks=1)
        rm_int = RiskManager(
            degraded_drawdown_pct=0.05,
            halt_drawdown_pct=0.12,
            recover_drawdown_pct=0.025,
            halt_cooldown_ms=300_000,
            min_healthy_recovery_checks=1,
        )
        rm_int.approve_entry(plan, {"equity_usd": 850.0, "peak_equity_usd": 1000.0, "ts_ms": 1_000_000})
        self.assertEqual(
            rm_int.approve_entry(plan, {"equity_usd": 970.0, "peak_equity_usd": 1000.0, "ts_ms": 1_300_000}).state,
            "DEGRADED",
        )
        self.assertEqual(
            rm_int.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_301_000}).state,
            "RUNNING",
        )
        self.assertIsNone(rm_int._halt_ts_ms)
        rm_int.approve_entry(plan, {"equity_usd": 850.0, "peak_equity_usd": 1000.0, "ts_ms": 5_000_000})
        r_int_cool = rm_int.approve_entry(
            plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 5_001_000}
        )
        self.assertEqual(r_int_cool.state, "HALTED")
        self.assertFalse(r_int_cool.allowed)

        # 3. AllocationPlan leg-count mismatch must fail closed (never fall back to 5x IM on XTEN)
        bad_mismatch = AllocationPlan(1000.0, "XTEN-SOL", (-300.0, 50.0, 0.0), 0.35, 20.0, 0.0, True, "")
        r_mm = RiskManager().approve_entry(
            bad_mismatch,
            {"equity_usd": 1000.0, "margin_used_usd": 760.0, "margin_mode": "isolated", "specs": specs},
        )
        self.assertFalse(r_mm.allowed)
        self.assertIn("INVALID_ALLOCATION_PLAN:LEG_COUNT_MISMATCH", r_mm.breaches)

        # 4. Non-iterable TradeThesis.target_sizes must fail closed without raising TypeError
        bad_noniter = SimpleNamespace(
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            target_sizes=123,
            max_exposure_usd=300.0,
            expected_net_edge_bps=10.0,
            stop_z=3.5,
        )
        r_ni = RiskManager().gate_trade_thesis(
            bad_noniter, {"equity_usd": 1000.0, "ref_prices": {"ETH": 2000.0, "SOL": 100.0}}
        )
        self.assertFalse(r_ni.allowed)
        self.assertIn("INVALID_TRADE_THESIS:INVALID_target_sizes", r_ni.breaches)

    def test_empty_leg_notionals_clearinghouse_nan_and_zero_equity_cooldown(self) -> None:
        specs = _load_specs()

        # 1. Empty or falsy AllocationPlan.leg_notionals_usd with allowed=True must fail closed
        for bad_ntls in ((), [], "", b"", 0, False, None, {}):
            bad_plan = AllocationPlan(1000.0, "XTEN-SOL", bad_ntls, 0.35, 20.0, 0.0, True, "")  # type: ignore[arg-type]
            r_bad = RiskManager().approve_entry(
                bad_plan,
                {"equity_usd": 1000.0, "margin_used_usd": 760.0, "margin_mode": "isolated", "specs": specs},
            )
            self.assertFalse(r_bad.allowed, msg=f"Bypass for leg_notionals_usd={bad_ntls!r}: {r_bad}")
            self.assertTrue(
                any(b.startswith("INVALID_ALLOCATION_PLAN:") for b in r_bad.breaches),
                msg=f"Unexpected breaches for {bad_ntls!r}: {r_bad.breaches}",
            )

        # Rejected plans with empty leg_notionals_usd=() preserve PLAN_REJECTED:<reason>
        rej_plan = AllocationPlan(1000.0, "ETH-SOL", (), 0.0, 0.0, 0.0, False, "NON_POSITIVE_EXPECTED_EDGE")
        r_rej = RiskManager().approve_entry(rej_plan, {"equity_usd": 1000.0})
        self.assertFalse(r_rej.allowed)
        self.assertIn("PLAN_REJECTED:NON_POSITIVE_EXPECTED_EDGE", r_rej.breaches)

        # 2. clearinghouse_state with NaN/Inf/non-numeric strings must fail closed without raising
        ok_plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 10.0, 0.0, True, "")
        bad_ch_states = [
            {"marginSummary": {"accountValue": "NaN"}, "crossMaintenanceMarginUsed": "100.0", "assetPositions": []},
            {"marginSummary": {"accountValue": "10.0"}, "crossMaintenanceMarginUsed": "NaN", "assetPositions": []},
            {"marginSummary": {"accountValue": "Inf"}, "crossMaintenanceMarginUsed": "100.0", "assetPositions": []},
            {"marginSummary": {"accountValue": "-Inf"}, "crossMaintenanceMarginUsed": "100.0", "assetPositions": []},
            {"marginSummary": {"accountValue": "not_a_num"}, "crossMaintenanceMarginUsed": "100.0", "assetPositions": []},
            {"marginSummary": {"accountValue": None}, "crossMaintenanceMarginUsed": "100.0", "assetPositions": []},
            {
                "marginSummary": {"accountValue": "1000.0"},
                "crossMaintenanceMarginUsed": "10.0",
                "assetPositions": [
                    {
                        "position": {
                            "coin": "XTEN",
                            "szi": "1000.0",
                            "positionValue": "NaN",
                            "leverage": {"type": "isolated", "rawUsd": "100.0"},
                        }
                    }
                ],
            },
            "not_a_mapping",
        ]
        for ch in bad_ch_states:
            r_ch = RiskManager().approve_entry(ok_plan, {"equity_usd": 1000.0, "clearinghouse_state": ch, "specs": specs})
            self.assertFalse(r_ch.allowed, msg=f"Fail-open for clearinghouse_state={ch!r}: {r_ch}")
            self.assertIn(r_ch.state, ("DEGRADED", "HALTED"))
            self.assertIn("NON_FINITE_RISK_METRIC:clearinghouse_state", r_ch.breaches)

        # 3. equity_usd <= 0.0 halt (and non-mapping early return) must enforce halt_cooldown_ms on recovery
        for bad_eq in (0.0, -50.0, float("nan")):
            rm_eq = RiskManager(RiskConfig.conservative())
            r_eq0 = rm_eq.approve_entry(ok_plan, {"equity_usd": bad_eq, "ts_ms": 1_000_000})
            self.assertEqual(r_eq0.state, "HALTED")
            self.assertFalse(r_eq0.allowed)
            self.assertEqual(rm_eq._halt_ts_ms, 1_000_000)

            r_rec_early = rm_eq.approve_entry(ok_plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_001_000})
            self.assertEqual(r_rec_early.state, "HALTED")
            self.assertFalse(r_rec_early.allowed)

            # After 300_000ms cooldown, recovers into DEGRADED (conservative requires 3 checks)
            r_rec_after = rm_eq.approve_entry(ok_plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_300_000})
            self.assertEqual(r_rec_after.state, "DEGRADED")

        # Non-mapping portfolio_state after a timestamped call also records _halt_ts_ms and enforces cooldown
        rm_nm = RiskManager(RiskConfig.conservative())
        rm_nm.approve_entry(ok_plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_000_000})
        r_nm = rm_nm.approve_entry(ok_plan, "invalid_state")  # type: ignore[arg-type]
        self.assertEqual(r_nm.state, "HALTED")
        self.assertEqual(rm_nm._halt_ts_ms, 1_000_000)
        r_nm_early = rm_nm.approve_entry(ok_plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_001_000})
        self.assertEqual(r_nm_early.state, "HALTED")
        self.assertFalse(r_nm_early.allowed)

    def test_dead_man_schedule_cancel_quota_and_mock_server_dispatch(self) -> None:
        specs = _load_specs()
        rm = RiskManager()
        base_ts = int(time.time() * 1000)

        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            def _transport(url, payload, timeout):
                _ = url
                import urllib.request
                req = urllib.request.Request(
                    srv.exchange_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=float(timeout)) as resp:
                    return int(resp.status), dict(resp.headers), resp.read()

            ex = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=harness.load_fixture("hl_accounts.json")["acct_1000"]["user"],
                signer=_DummySigner(),
                transport=_transport,
            )

            cmd1 = rm.recommend_schedule_cancel(base_ts, has_open_orders=True)
            self.assertIsInstance(cmd1, DeadManSwitchCommand)
            self.assertEqual(cmd1.action, "ARM")
            self.assertGreaterEqual(cmd1.cancel_time_ms, base_ts + 5000)

            res = ex.schedule_cancel(cmd1.cancel_time_ms)
            self.assertEqual(res.get("status"), "ok")
            rm.record_schedule_cancel_sent(base_ts, cmd1.cancel_time_ms)

            # Within valid window -> NONE (avoids burning 10/day quota)
            cmd_wait = rm.recommend_schedule_cancel(base_ts + 10_000, has_open_orders=True)
            self.assertEqual(cmd_wait.action, "NONE")

            # Simulate exhausting non-emergency budget (8 of 10 used -> reserves 2 for emergency)
            for i in range(7):
                rm.record_schedule_cancel_sent(base_ts + 11_000 + i, base_ts + 70_000)
            cmd_reserved = rm.recommend_schedule_cancel(base_ts + 50_000, has_open_orders=True)
            self.assertEqual(cmd_reserved.action, "NONE")
            self.assertEqual(cmd_reserved.triggers_remaining_today, 2)

            # Emergency halt still has 2 reserved triggers
            rm.trigger_dead_man_switch("halt_now", now_ms=base_ts + 55_000)
            cmd_emg = rm.recommend_schedule_cancel(base_ts + 55_000, has_open_orders=True)
            self.assertEqual(cmd_emg.action, "CANCEL_NOW")


class TestF11GateTradeThesisAndGovernance(unittest.TestCase):
    """M4 TradeThesis duck-typing, conservative preset, pure-stdlib AST & PermissionGate checks."""

    def test_gate_trade_thesis_and_conservative_preset(self) -> None:
        rm = RiskManager(config=RiskConfig.conservative())
        thesis = _DummyTradeThesis(
            thesis_id="th1",
            sleeve_id="s1",
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            target_sizes=(0.10, -2.0),
            hedge_ratio=20.0,
            entry_z=-2.3,
            target_z=0.0,
            stop_z=-3.5,
            time_stop_sec=3600,
            max_exposure_usd=300.0,
            expected_net_edge_bps=18.0,
            created_ts_ms=1700002800000,
        )
        res_ok = rm.gate_trade_thesis(thesis, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0})
        self.assertIsInstance(res_ok, RiskCheckResult)
        self.assertTrue(res_ok.allowed)

        # Conservative preset halts at 12% DD
        res_dd = rm.gate_trade_thesis(thesis, {"equity_usd": 870.0, "peak_equity_usd": 1000.0})
        self.assertFalse(res_dd.allowed)
        self.assertEqual(res_dd.state, "HALTED")

    def test_risk_manager_trade_thesis_fail_closed_validation(self) -> None:
        rm = RiskManager()
        invalid_theses = [
            SimpleNamespace(pair_id="ETH-SOL"),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), max_exposure_usd=0.0, expected_net_edge_bps=10.0, stop_z=3.5),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), max_exposure_usd=-200.0, expected_net_edge_bps=10.0, stop_z=3.5),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), max_exposure_usd=float("nan"), expected_net_edge_bps=10.0, stop_z=3.5),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), max_exposure_usd=float("inf"), expected_net_edge_bps=10.0, stop_z=3.5),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), max_exposure_usd=300.0, expected_net_edge_bps=float("nan"), stop_z=3.5),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), max_exposure_usd=300.0, expected_net_edge_bps=0.0, stop_z=3.5),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(float("nan"), 2.0), max_exposure_usd=300.0, expected_net_edge_bps=10.0, stop_z=3.5),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), max_exposure_usd=300.0, expected_net_edge_bps=10.0, stop_z=0.0),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), max_exposure_usd=300.0, expected_net_edge_bps=10.0, stop_z=float("nan")),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1,), max_exposure_usd=300.0, expected_net_edge_bps=10.0, stop_z=3.5),
            SimpleNamespace(pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0, 0.5), max_exposure_usd=300.0, expected_net_edge_bps=10.0, stop_z=3.5),
        ]
        for bad_th in invalid_theses:
            res = rm.gate_trade_thesis(bad_th, {"equity_usd": 1000.0, "ref_prices": {"ETH": 2000.0, "SOL": 100.0}})
            self.assertFalse(res.allowed, msg=f"Expected rejection for {bad_th!r}")
            self.assertTrue(len(res.breaches) > 0)

    def test_risk_manager_nan_inf_fail_closed_across_plan_and_portfolio_state(self) -> None:
        bad_plans = [
            AllocationPlan(float("nan"), "ETH-SOL", (-100.0, 100.0), 0.2, 10.0, 0.0, True, ""),
            AllocationPlan(1000.0, "ETH-SOL", (float("nan"), 100.0), 0.2, 10.0, 0.0, True, ""),
            AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), float("nan"), 10.0, 0.0, True, ""),
            AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, float("inf"), 0.0, True, ""),
            AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 10.0, float("nan"), True, ""),
        ]
        for bp in bad_plans:
            res = RiskManager().approve_entry(bp, {"equity_usd": 1000.0})
            self.assertFalse(res.allowed)
            self.assertTrue(any("NON_FINITE_" in b for b in res.breaches), msg=f"Expected NON_FINITE_ in {res.breaches}")

        ok_plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 10.0, 0.0, True, "")
        nan_state_keys = [
            {"drawdown_pct": float("nan")},
            {"peak_equity_usd": float("nan")},
            {"prior_equity_usd": float("inf")},
            {"gross_exposure_usd": float("nan")},
            {"net_exposure_usd": float("nan")},
            {"net_beta_usd": float("nan")},
            {"margin_used_usd": float("nan")},
            {"liq_distance_pct": float("nan")},
            {"l2_depth_usd": float("nan")},
            {"min_l2_depth_usd": float("nan")},
            {"spread_blowout_mult": float("nan")},
            {"bbo_spread_bps": float("nan")},
            {"spread_z": float("nan")},
            {"stop_z": float("nan")},
            {"expected_funding_bleed_bps_hr": float("nan")},
            {"daily_funding_bleed_bps": float("nan")},
            {"hourly_funding_usd": float("nan")},
            {"cross_pair_corr": float("nan")},
            {"prior_leverage": float("nan")},
            {"prior_notional_usd": float("nan")},
            {"open_pair_zscores": {"ETH-SOL": float("nan")}},
            {"open_pair_unrealized_pnl": {"ETH-SOL": float("nan")}},
            {"open_pairs": {"BTC-ETH": {"gross_notional_usd": float("nan")}}},
        ]
        for extra in nan_state_keys:
            st = {"equity_usd": 1000.0, **extra}
            res = RiskManager().approve_entry(ok_plan, st)
            self.assertFalse(res.allowed, msg=f"Expected fail-closed for {extra!r}")
            self.assertIn(res.state, ("DEGRADED", "HALTED"), msg=f"Unexpected state for {extra!r}: {res.state}")
            self.assertTrue(any("NON_FINITE_" in b for b in res.breaches), msg=f"Expected NON_FINITE_ in {res.breaches}")

    def test_risk_manager_effective_leverage_cooldown_and_recovery_ordering(self) -> None:
        specs = _load_specs()
        # Understated AllocationPlan.leverage cannot bypass ASSET_MAX_LEVERAGE or POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN
        r_xten = RiskManager(max_gross_leverage=10.0, max_pair_fraction=10.0, max_asset_fraction=10.0).approve_entry(
            AllocationPlan(500.0, "XTEN-SOL", (-1000.0, 1000.0), 1.0, 50.0, 0.0, True, ""),
            {"equity_usd": 500.0, "specs": specs, "margin_mode": "isolated"},
        )
        self.assertFalse(r_xten.allowed)
        self.assertIn("ASSET_MAX_LEVERAGE:XTEN", r_xten.breaches)

        r_esc = RiskManager(max_pair_fraction=2.0, max_asset_fraction=2.0, max_gross_leverage=5.0).approve_entry(
            AllocationPlan(900.0, "ETH-SOL", (-450.0, 450.0), 0.5, 20.0, 0.0, True, ""),
            {"equity_usd": 900.0, "peak_equity_usd": 1000.0, "prior_leverage": 0.8},
        )
        self.assertFalse(r_esc.allowed)
        self.assertIn("POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN", r_esc.breaches)

        # Timestamped halt cooldown cannot be bypassed by omitting ts_ms
        rm = RiskManager(halt_drawdown_pct=0.12, degraded_drawdown_pct=0.05, halt_cooldown_ms=300_000)
        plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 10.0, 0.0, True, "")
        rm.approve_entry(plan, {"equity_usd": 850.0, "peak_equity_usd": 1000.0, "ts_ms": 1_000_000})
        r_bypass = rm.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0})
        self.assertEqual(r_bypass.state, "HALTED")
        self.assertFalse(r_bypass.allowed)

        # Recovery ordering: post-cooldown HALTED with active funding bleed stays HALTED (does not flip to RUNNING)
        r_fund_halt = rm.approve_entry(
            plan,
            {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "ts_ms": 1_500_000, "expected_funding_bleed_bps_hr": 10.0},
        )
        self.assertEqual(r_fund_halt.state, "HALTED")
        self.assertFalse(r_fund_halt.allowed)

    def test_risk_manager_controls_4_5_6_7_and_schedule_cancel_config_bounds(self) -> None:
        specs = _load_specs()
        # Control 4: duplicate coin accumulation, implicit open_pairs, and portfolio_state["legs"]
        r_dup = RiskManager(max_asset_fraction=0.50, max_pair_fraction=1.0).approve_entry(
            AllocationPlan(1000.0, "ETH-ETH", (-300.0, -300.0), 0.6, 20.0, 0.0, True, ""),
            {"equity_usd": 1000.0},
        )
        self.assertFalse(r_dup.allowed)
        self.assertIn("ASSET_EXPOSURE_LIMIT:ETH", r_dup.breaches)

        r_imp = RiskManager(max_asset_fraction=0.50).approve_entry(
            AllocationPlan(1000.0, "ETH-SOL", (-200.0, 200.0), 0.4, 20.0, 0.0, True, ""),
            {"equity_usd": 1000.0, "open_pairs": {"BTC-ETH": {"gross_notional_usd": 800.0, "leg_notionals_usd": (400.0, -400.0)}}},
        )
        self.assertFalse(r_imp.allowed)
        self.assertIn("ASSET_EXPOSURE_LIMIT:ETH", r_imp.breaches)

        r_nondelim = RiskManager(max_pair_fraction=2.0).approve_entry(
            AllocationPlan(1000.0, "PORTFOLIO1", (-100.0, 100.0), 0.2, 10.0, 0.0, True, ""),
            {"equity_usd": 1000.0, "legs": ("MATIC", "SOL"), "specs": specs},
        )
        self.assertFalse(r_nondelim.allowed)
        self.assertIn("ASSET_DELISTED:MATIC", r_nondelim.breaches)

        # Control 5: cross_corr key in cluster exposure loop
        r_cc = RiskManager().approve_entry(
            AllocationPlan(1000.0, "ETH-SOL", (-150.0, 150.0), 0.3, 20.0, 1.0, True, ""),
            {"equity_usd": 1000.0, "open_pairs": {"BTC-ETH": {"cross_corr": 0.65, "gross_notional_usd": 600.0}}},
        )
        self.assertFalse(r_cc.allowed)
        self.assertIn("CORRELATED_CLUSTER_EXPOSURE_LIMIT", r_cc.breaches)

        # Control 6: explicit daily_funding_bleed_bps: None uses bleed_hr * 24.0
        r_daily_none = RiskManager(max_funding_bleed_bps_hr=10.0, max_daily_funding_bleed_bps=120.0).approve_entry(
            AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 10.0, 0.0, True, ""),
            {"equity_usd": 1000.0, "expected_funding_bleed_bps_hr": 6.0, "daily_funding_bleed_bps": None},
        )
        self.assertFalse(r_daily_none.allowed)
        self.assertTrue(any("FUNDING_BLEED_DAILY_BUDGET" in b for b in r_daily_none.breaches))

        # Control 7: MARGIN_UTILIZATION_LIMIT sets DEGRADED/HALTED and XTEN uses min(ex_lev, spec.max_leverage)
        r_mrg_deg = RiskManager().approve_entry(
            AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 10.0, 0.0, True, ""),
            {"equity_usd": 1000.0, "margin_used_usd": 950.0},
        )
        self.assertFalse(r_mrg_deg.allowed)
        self.assertEqual(r_mrg_deg.state, "DEGRADED")

        r_xten_im = RiskManager().approve_entry(
            AllocationPlan(1000.0, "XTEN-SOL", (-300.0, 50.0), 0.35, 20.0, 0.0, True, ""),
            {"equity_usd": 1000.0, "margin_used_usd": 760.0, "specs": specs, "margin_mode": "isolated"},
        )
        self.assertFalse(r_xten_im.allowed)
        self.assertIn("MARGIN_UTILIZATION_LIMIT", r_xten_im.breaches)

        # scheduleCancel expired window skips redundant DISARM
        rm_sc = RiskManager()
        cmd_arm = rm_sc.recommend_schedule_cancel(1_700_000_000_000, has_open_orders=True)
        self.assertEqual(cmd_arm.action, "ARM")
        rm_sc.record_schedule_cancel_sent(1_700_000_000_000, cmd_arm.cancel_time_ms)
        cmd_exp = rm_sc.recommend_schedule_cancel(cmd_arm.cancel_time_ms + 10_000, has_open_orders=False)
        self.assertEqual(cmd_exp.action, "NONE")
        self.assertIsNone(rm_sc._armed_cancel_until_ms)

        # RiskConfig bounds validation
        with self.assertRaises(ValueError):
            RiskConfig(dead_man_window_ms=10_000, dead_man_refresh_margin_ms=15_000)
        with self.assertRaises(ValueError):
            RiskConfig(max_schedule_cancel_per_day=1, schedule_cancel_emergency_reserve=2)
        with self.assertRaises(ValueError):
            RiskConfig(max_concurrent_pairs=-1)

    def test_pure_stdlib_ast_and_permission_gate(self) -> None:
        forbidden_imports = {"numpy", "pandas", "scipy", "pytest", "fcntl"}
        portfolio_dir = REPO_ROOT / "src" / "hyperliquid_rv" / "portfolio"
        py_files = sorted(portfolio_dir.glob("*.py")) + [
            REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_compounding_study.py",
        ]
        for pyf in py_files:
            tree = ast.parse(pyf.read_text(encoding="utf-8"), filename=str(pyf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden_imports, msg=str(pyf))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden_imports, msg=str(pyf))

        changed_files = [
            "src/hyperliquid_rv/portfolio/__init__.py",
            "src/hyperliquid_rv/portfolio/sizing.py",
            "src/hyperliquid_rv/portfolio/compounding.py",
            "src/hyperliquid_rv/portfolio/risk_manager.py",
            "scripts/hyperliquid_rv/run_compounding_study.py",
            "docs/hyperliquid_rv/CAPITAL_AND_LEVERAGE_STUDY.md",
            "tests/hyperliquid_rv/test_capital_and_risk.py",
        ]
        added_diff = "\n".join(
            f"+{line}"
            for rel in changed_files
            for line in (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
        )
        ok, violations = PermissionGate().inspect_candidate_diff(changed_files, added_diff)
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")


if __name__ == "__main__":
    unittest.main()
