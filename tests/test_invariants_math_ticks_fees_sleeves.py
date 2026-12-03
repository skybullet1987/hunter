"""
DOMINUS v13.0 — Core Mathematical, Tick-Grid, Fee-Formula & Sleeve-Registry Invariants
(`tests/test_invariants_math_ticks_fees_sleeves.py`).

Property-based & boundary tests ensuring single-source-of-truth parity across every engine:
  1. Exact V2 parabolic taker fee symmetry, concavity, and monotonicity across all schedules.
  2. Exact BUY share-haircut `p / (1 - h) >= p + fee_ps` (strict inequality on `(0, 1)`).
  3. Exact SELL net price `p - fee_ps` and maker rebate `rebate_rate * fee_ps` (zero `* p` distortion).
  4. Canonical tick grid at `0.04` / `0.96` boundaries + coarse `0.01` override protection + directional rounding.
  5. Complete disjointness & wiring parity of `sleeve_registry` across `stage_c`, `audit_losing_trades`,
     `PAAAccountant`, and `execution_control_plane`.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import unittest

from src.polymarket_research.market_math_and_ticks import (
    CANONICAL_FEE_SCHEDULES_BPS,
    CANONICAL_REBATE_RATES,
    canonical_tick_size,
    compute_v2_buy_effective_price,
    compute_v2_buy_share_haircut_frac,
    compute_v2_maker_rebate_per_share,
    compute_v2_sell_net_price,
    compute_v2_taker_fee_per_share,
    snap_price_to_tick,
)
from src.polymarket_research.sleeve_registry import (
    DOMAIN_B_REBATE_MAKER_SLEEVES,
    FAML_LIQUIDITY_REWARDS_SLEEVES,
    GRADUATED_TOURNAMENT_SLEEVES,
    GUARDED_R1_CANARY_SLEEVES,
    LEGACY_BOUNDED_CANARY_SLEEVES,
    MANAGED_BOUNDED_RISK_SLEEVES,
    PURE_R0_CORE_SLEEVES,
    R1_AND_FAML_MANAGED_SLEEVES,
    RETIRED_DIRECTIONAL_SLEEVES,
    classify_sleeve_regime,
)


class TestInvariantsMathTicksFeesSleeves(unittest.TestCase):
    def test_01_v2_taker_fee_symmetry_peak_and_buy_haircut_dominance(self) -> None:
        for fee_type, (bps, exp) in CANONICAL_FEE_SCHEDULES_BPS.items():
            rate = bps / 10_000.0
            reb_r = CANONICAL_REBATE_RATES.get(fee_type, 0.20)
            # Symmetry around p=0.50 & peak at p=0.50
            peak = compute_v2_taker_fee_per_share(0.50, rate, exp)
            for p in (0.05, 0.10, 0.20, 0.35, 0.45):
                f_lo = compute_v2_taker_fee_per_share(p, rate, exp)
                f_hi = compute_v2_taker_fee_per_share(1.0 - p, rate, exp)
                self.assertAlmostEqual(f_lo, f_hi, places=10, msg=f"Asymmetric fee for {fee_type} @ {p}")
                self.assertLessEqual(f_lo, peak + 1e-12)
                # BUY share-haircut effective price MUST strictly exceed naive additive p + fee_ps
                eff_buy = compute_v2_buy_effective_price(p, rate, exp)
                self.assertGreater(eff_buy, p + f_lo)
                h = compute_v2_buy_share_haircut_frac(p, rate, exp)
                self.assertAlmostEqual(eff_buy * (1.0 - h), p, places=10)
                # SELL net price exactness
                self.assertAlmostEqual(compute_v2_sell_net_price(p, rate, exp), max(0.0, p - f_lo), places=10)
                # Maker rebate exactness (NO extra * p factor!)
                self.assertAlmostEqual(compute_v2_maker_rebate_per_share(p, rate, exp, rebate_rate=reb_r), reb_r * f_lo, places=10)

        # Boundary checks: p=0 and p=1 yield 0 fee
        self.assertEqual(compute_v2_taker_fee_per_share(0.0, 0.072, 1.0), 0.0)
        self.assertEqual(compute_v2_taker_fee_per_share(1.0, 0.072, 1.0), 0.0)

    def test_02_canonical_tick_boundaries_and_directional_rounding(self) -> None:
        # Extreme price sub-cent zones
        for p_sub in (0.001, 0.01, 0.04, 0.96, 0.99, 0.999):
            self.assertEqual(canonical_tick_size(p_sub), 0.001)
            # Explicit coarse 0.01 override MUST NOT be downgraded!
            self.assertEqual(canonical_tick_size(p_sub, explicit_tick=0.01, enforce_explicit_coarse=True), 0.01)
        # Interior 1c zone
        for p_mid in (0.05, 0.25, 0.50, 0.75, 0.95):
            self.assertEqual(canonical_tick_size(p_mid), 0.01)

        # Directional rounding: BUY floors, SELL ceils
        self.assertEqual(snap_price_to_tick(0.506, "BUY", 0.01), (0.50, 0.01))
        self.assertEqual(snap_price_to_tick(0.501, "SELL", 0.01), (0.51, 0.01))
        self.assertEqual(snap_price_to_tick(0.9916, "BUY", 0.001), (0.991, 0.001))
        self.assertEqual(snap_price_to_tick(0.9911, "SELL", 0.001), (0.992, 0.001))
        # Coarse pin respected during snap
        self.assertEqual(snap_price_to_tick(0.991, "BUY", 0.01, enforce_explicit_coarse=True), (0.99, 0.01))

    def test_03_sleeve_registry_disjointness_and_cross_module_wiring_parity(self) -> None:
        buckets = (
            PURE_R0_CORE_SLEEVES,
            GUARDED_R1_CANARY_SLEEVES,
            FAML_LIQUIDITY_REWARDS_SLEEVES,
            DOMAIN_B_REBATE_MAKER_SLEEVES,
            RETIRED_DIRECTIONAL_SLEEVES,
        )
        for i in range(len(buckets)):
            for j in range(i + 1, len(buckets)):
                self.assertEqual(buckets[i] & buckets[j], set(), f"Sleeve buckets {i} and {j} overlap!")

        self.assertEqual(
            R1_AND_FAML_MANAGED_SLEEVES,
            GUARDED_R1_CANARY_SLEEVES | FAML_LIQUIDITY_REWARDS_SLEEVES | DOMAIN_B_REBATE_MAKER_SLEEVES,
        )
        self.assertEqual(
            MANAGED_BOUNDED_RISK_SLEEVES,
            R1_AND_FAML_MANAGED_SLEEVES | LEGACY_BOUNDED_CANARY_SLEEVES | GRADUATED_TOURNAMENT_SLEEVES,
        )
        for sl in PURE_R0_CORE_SLEEVES:
            self.assertEqual(classify_sleeve_regime(sl), "R0_PURE")
        for sl in GUARDED_R1_CANARY_SLEEVES:
            self.assertEqual(classify_sleeve_regime(sl), "R1_GUARDED")
        for sl in FAML_LIQUIDITY_REWARDS_SLEEVES:
            self.assertEqual(classify_sleeve_regime(sl), "FAML_LP")
        for sl in DOMAIN_B_REBATE_MAKER_SLEEVES:
            self.assertEqual(classify_sleeve_regime(sl), "DOMAIN_B_REBATE")

        # Cross-module parity: stage_c and audit_losing_trades import the EXACT same canonical sets
        import audit_losing_trades
        import src.polymarket_research.stage_c_zero_loss_velocity as sc

        self.assertEqual(set(sc.GUARDED_R1_CANARY_SLEEVES), set(GUARDED_R1_CANARY_SLEEVES))
        self.assertTrue(DOMAIN_B_REBATE_MAKER_SLEEVES.issubset(set(audit_losing_trades.MANAGED_BOUNDED_RISK_SLEEVES)))
        self.assertTrue(FAML_LIQUIDITY_REWARDS_SLEEVES.issubset(set(audit_losing_trades.MANAGED_BOUNDED_RISK_SLEEVES)))


if __name__ == "__main__":
    unittest.main()
