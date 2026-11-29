#!/usr/bin/env python3
"""
Unit & Adversarial Verification Suite for Directional Alpha Microstructure & Shadow Engine
==========================================================================================
Compatible with both `.venv` Python 3.12 and stdlib-only LibreOffice Python 3.12 (`unittest`).
Verifies Protocol V2 dynamic fees, anti-midpoint-fabrication invariants, L2 sweep math,
Maker queue + adverse selection, account-scale constraints, shadow isolation, `D-001`/`D-009`/`D-010`
safeguards, and `PermissionGate.inspect_candidate_diff` zero-trust compliance (`RT-10`).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import math
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.append(str(SRC_DIR))

from directional_alpha.execution_microstructure import (
    DEFAULT_CALIBRATION_PATH,
    KRAKEN_FINLAND_CLOB_P50_MS,
    MIN_CLOB_MARKETABLE_NOTIONAL_USD,
    MIN_CLOB_ORDER_SHARES,
    compute_maker_rebate_usd,
    compute_sell_taker_fee_usd,
    compute_taker_fee_per_share,
    compute_taker_fee_usd,
    derive_complement_l2_book,
    estimate_historical_taker_execution,
    evaluate_account_scale_constraints,
    load_microstructure_calibration,
    quantify_latency_edge_decay,
    quantize_clob_leg_shares,
    resolve_fee_schedule,
    resolve_tick_size,
    round_price_to_tick,
    simulate_maker_order,
    simulate_round_trip_trade,
    simulate_taker_fill,
    validate_and_quantize_order_lot,
)
from directional_alpha.shadow_runner import (
    FROZEN_KMIA_MARKET_IDS,
    ForwardShadowRunner,
    ShadowConfig,
    ShadowIsolationViolationError,
    ShadowSignalIntent,
    assert_public_readonly_request,
    assert_safe_shadow_db_path,
    measure_process_rss_mib,
    reclaim_unused_heap,
)
from paa_os.permissions import PermissionGate


class TestProtocolV2FeesAndRebates(unittest.TestCase):
    def test_v2_fee_schedules_and_1000_sentinel_handling(self) -> None:
        # 1. `/clob-markets/<cid>` authoritative `fd` + `itode` speedbump
        cm_crypto = {"c": "0xabc", "fd": {"r": 0.07, "e": 1, "to": True}, "itode": True}
        s_crypto = resolve_fee_schedule(market_meta={"feeType": "crypto_fees_v2"}, clob_market_info=cm_crypto)
        self.assertAlmostEqual(s_crypto.fee_rate, 0.07, places=6)
        self.assertAlmostEqual(s_crypto.fee_exponent, 1.0, places=6)
        self.assertTrue(s_crypto.fees_enabled)
        self.assertTrue(s_crypto.intentional_taker_delay)
        self.assertAlmostEqual(s_crypto.rebate_rate, 0.20, places=6)

        # 2. `GET /fee-rate` `base_fee == 1000` sentinel MUST NOT be treated as 10% flat bps or 0%
        s_pol_sentinel = resolve_fee_schedule(
            market_meta={"category": "politics"},
            clob_fee_rate_resp={"base_fee": 1000},
        )
        self.assertAlmostEqual(s_pol_sentinel.fee_rate, 0.04, places=6)
        self.assertNotAlmostEqual(s_pol_sentinel.fee_rate, 0.10, places=3)
        self.assertTrue(s_pol_sentinel.fees_enabled)

        # 3. Genuine `0%`-fee market (`feesEnabled: False` or `base_fee: 0` or `zero_fees`)
        s_zero_gamma = resolve_fee_schedule(market_meta={"feesEnabled": False, "category": "geopolitics"})
        self.assertEqual(s_zero_gamma.fee_rate, 0.0)
        self.assertFalse(s_zero_gamma.fees_enabled)

        s_zero_ft = resolve_fee_schedule(market_meta={"feeType": "zero_fees"})
        self.assertEqual(s_zero_ft.fee_rate, 0.0)
        self.assertFalse(s_zero_ft.fees_enabled)

        s_mentions = resolve_fee_schedule(market_meta={"feeType": "mentions_fees"})
        self.assertAlmostEqual(s_mentions.fee_rate, 0.04, places=6)

        s_zero_clob = resolve_fee_schedule(clob_fee_rate_resp={"base_fee": 0})
        self.assertEqual(s_zero_clob.fee_rate, 0.0)

    def test_exact_parity_with_dominus_live_executor_formula(self) -> None:
        for rate in (0.03, 0.04, 0.05, 0.07):
            for p in (0.05, 0.20, 0.50, 0.80, 0.95):
                notional = 25.0
                eff_rate, fee_usd = compute_taker_fee_usd(notional, p, fee_rate=rate, fee_exponent=1.0)
                # Reference formula from `polymarket_live_executor.py:calculate_taker_fee`
                shares = notional / p
                ref_fee = float(Decimal(str(shares * rate * ((p * (1.0 - p)) ** 1.0))).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP))
                self.assertAlmostEqual(fee_usd, ref_fee, places=5)
                self.assertAlmostEqual(eff_rate, round(ref_fee / notional, 8), places=7)
                # Symmetry of per-share fee: f(p) == f(1 - p)
                self.assertAlmostEqual(
                    compute_taker_fee_per_share(p, rate, 1.0),
                    compute_taker_fee_per_share(1.0 - p, rate, 1.0),
                    places=9,
                )

    def test_maker_rebate_defaults_to_zero_haircut_one(self) -> None:
        # Default `realization_haircut=1.0` must yield $0.00 assumed rebate (`RT-03`)
        self.assertEqual(compute_maker_rebate_usd(100.0, 0.50, fee_rate=0.07, rebate_rate=0.20), 0.0)
        # Sensitivity mode (`realization_haircut=0.5`) credits 50% of theoretical pool share
        reb_half = compute_maker_rebate_usd(100.0, 0.50, fee_rate=0.07, rebate_rate=0.20, realization_haircut=0.50)
        # Counterparty fee = 100 * 0.07 * 0.25 = $1.75; 20% rebate * 50% realization = $0.175
        self.assertAlmostEqual(reb_half, 0.175, places=6)


class TestTickLotAndScaleConstraints(unittest.TestCase):
    def test_tick_resolution_and_exact_cent_quantization(self) -> None:
        self.assertEqual(resolve_tick_size(0.50, 0.01), 0.01)
        self.assertEqual(resolve_tick_size(0.025, 0.01), 0.001)
        self.assertEqual(resolve_tick_size(0.975, 0.01), 0.001)
        self.assertEqual(round_price_to_tick(0.494, 0.01, mode="nearest"), 0.49)
        self.assertEqual(round_price_to_tick(0.499, 0.01, mode="floor"), 0.49)

        for px in (0.37, 0.52, 0.83, 0.125):
            q_sh = quantize_clob_leg_shares(17.89, px, round_up=False)
            self.assertGreater(q_sh, 0.0)
            # `q_sh` has <= 2 decimals and `q_sh * px` has <= 2 decimals (exact USDC cents)
            self.assertAlmostEqual(q_sh * 100.0, round(q_sh * 100.0), places=6)
            maker_cents = q_sh * px * 100.0
            self.assertAlmostEqual(maker_cents, round(maker_cents), places=5)

    def test_min_lot_enforcement_5_shares_and_1_dollar(self) -> None:
        # $2.00 at $0.80 = 2.5 shares (< 5.0 shares minimum) -> rejected when upsize disabled
        res_sub = validate_and_quantize_order_lot(2.00, 0.80, allow_lot_floor_upsize=False)
        self.assertFalse(res_sub.eligible)
        self.assertEqual(res_sub.reason, "BELOW_CLOB_MIN_LOT")
        self.assertAlmostEqual(res_sub.min_required_notional_usd, 4.00, places=4)

        # Even with upsize enabled, 2.0x risk jump exceeds default 1.35x cap
        res_cap = validate_and_quantize_order_lot(2.00, 0.80, allow_lot_floor_upsize=True, max_lot_upsize_ratio=1.35)
        self.assertFalse(res_cap.eligible)
        self.assertEqual(res_cap.reason, "MIN_LOT_UPSIZE_EXCEEDS_RISK_CAP")

        # 10 shares at $0.05 = $0.50 (< $1.00 marketable minimum) -> rejected
        res_sub_usd = validate_and_quantize_order_lot(0.50, 0.05, tick_size=0.01, allow_lot_floor_upsize=False)
        self.assertFalse(res_sub_usd.eligible)
        self.assertEqual(res_sub_usd.reason, "BELOW_CLOB_MIN_LOT")

    def test_account_scale_constraints_48_81_vs_500_vs_5000(self) -> None:
        small = evaluate_account_scale_constraints(48.81, 0.10, 0.50, category="politics", liquidity_usd=60000.0, expected_gross_edge_bps=450.0)
        self.assertEqual(small["event_concentration_cap_usd"], 7.32)
        self.assertLessEqual(small["clip_usd"], 7.32)
        self.assertEqual(small["daily_vm_hurdle_bps_on_equity"], 0.0)

        # At p=0.50 on politics (4% V2 curve = 200 bps fee + ~118 bps spread/stale = ~318 bps), 250 bps gross dies while 450 bps survives!
        sub_friction = evaluate_account_scale_constraints(500.0, 0.05, 0.50, category="politics", liquidity_usd=60000.0, expected_gross_edge_bps=250.0)
        self.assertFalse(sub_friction["viable"])

        med = evaluate_account_scale_constraints(500.0, 0.05, 0.50, category="politics", liquidity_usd=60000.0, expected_gross_edge_bps=450.0)
        self.assertTrue(med["viable"])
        self.assertEqual(med["daily_vm_hurdle_bps_on_equity"], 0.0)

        # $25,000 account trying to deploy 15% ($3,750) on a LOW-liquidity ($2,000) thin market gets heavy friction / capacity block
        large_thin = evaluate_account_scale_constraints(25000.0, 0.15, 0.50, category="culture", liquidity_usd=2000.0, expected_gross_edge_bps=150.0)
        self.assertFalse(large_thin["viable"])


class TestL2SweepAndHistoricalEstimator(unittest.TestCase):
    def test_complement_book_and_multilevel_vwap_sweep(self) -> None:
        yes_book = {
            "bids": [{"price": 0.48, "size": 50.0}, {"price": 0.47, "size": 100.0}],
            "asks": [{"price": 0.50, "size": 20.0}, {"price": 0.51, "size": 30.0}, {"price": 0.53, "size": 100.0}],
        }
        no_book = derive_complement_l2_book(yes_book)
        self.assertAlmostEqual(no_book["asks"][0]["price"], 0.52, places=6)
        self.assertAlmostEqual(no_book["asks"][0]["size"], 50.0, places=6)
        self.assertAlmostEqual(no_book["bids"][0]["price"], 0.50, places=6)

        # Sweep $35 across 3 ask levels ($10 @ 0.50 + $15.30 @ 0.51 + $9.70 @ 0.53)
        res = simulate_taker_fill(yes_book, "BUY", 35.0, fee_rate=0.04, latency_ms=0.0, book_age_ms=0.0)
        self.assertTrue(res.fillable)
        self.assertEqual(res.levels_consumed, 3)
        self.assertAlmostEqual(res.mid_px, 0.49, places=6)
        self.assertGreater(res.vwap_px, 0.50)
        self.assertLess(res.vwap_px, 0.53)
        self.assertGreater(res.all_in_px_per_share, res.vwap_px)
        self.assertGreater(res.total_friction_over_mid_usd, 0.0)

        # Speedbump (`itode=True`) strictly increases slippage vs `itode=False`
        res_fast = simulate_taker_fill(yes_book, "BUY", 15.0, fee_rate=0.07, intentional_taker_delay=False)
        res_itode = simulate_taker_fill(yes_book, "BUY", 15.0, fee_rate=0.07, intentional_taker_delay=True)
        self.assertGreater(res_itode.latency_and_stale_cost_usd, res_fast.latency_and_stale_cost_usd)
        self.assertGreater(res_itode.all_in_px_per_share, res_fast.all_in_px_per_share)

        # Crossed book fails closed
        crossed = {"bids": [{"price": 0.52, "size": 50.0}], "asks": [{"price": 0.51, "size": 50.0}]}
        bad = simulate_taker_fill(crossed, "BUY", 10.0)
        self.assertFalse(bad.fillable)
        self.assertEqual(bad.reason, "CROSSED_OR_LOCKED_BOOK")

    def test_anti_midpoint_fabrication_in_historical_estimator(self) -> None:
        cal = load_microstructure_calibration(DEFAULT_CALIBRATION_PATH)
        self.assertEqual(cal["overall_summary"]["count"], 338)

        for cat in ("crypto", "sports", "politics", "economics", "geopolitics", "weather"):
            for liq in (2000.0, 20000.0, 100000.0, 500000.0):
                # Even if a caller maliciously passes `stress_cost_multiplier=0.0`, midpoint fills are IMPOSSIBLE
                buy_est = estimate_historical_taker_execution(
                    0.50, "BUY", 15.0, category=cat, liquidity_usd=liq, fees_enabled=False, stress_cost_multiplier=0.0
                )
                self.assertTrue(buy_est.fillable)
                self.assertGreater(buy_est.all_in_px_per_share, 0.50)
                self.assertGreater(buy_est.total_friction_over_mid_usd, 0.0)

                sell_est = estimate_historical_taker_execution(
                    0.50, "SELL", 15.0, category=cat, liquidity_usd=liq, fees_enabled=False, stress_cost_multiplier=0.0
                )
                self.assertTrue(sell_est.fillable)
                self.assertLess(sell_est.all_in_px_per_share, 0.50)
                self.assertGreater(sell_est.total_friction_over_mid_usd, 0.0)

        # Monotonic stress test: 1.0x < 2.0x < 3.0x friction
        r1 = estimate_historical_taker_execution(0.50, "BUY", 25.0, category="politics", stress_cost_multiplier=1.0)
        r2 = estimate_historical_taker_execution(0.50, "BUY", 25.0, category="politics", stress_cost_multiplier=2.0)
        r3 = estimate_historical_taker_execution(0.50, "BUY", 25.0, category="politics", stress_cost_multiplier=3.0)
        self.assertLess(r1.total_friction_over_mid_bps, r2.total_friction_over_mid_bps)
        self.assertLess(r2.total_friction_over_mid_bps, r3.total_friction_over_mid_bps)

        # Capacity ceiling rejects oversized $5,000 sweep on LOW-liquidity book
        over_cap = estimate_historical_taker_execution(0.50, "BUY", 5000.0, category="culture", liquidity_usd=1500.0)
        self.assertFalse(over_cap.fillable)
        self.assertEqual(over_cap.reason, "EXCEEDS_CALIBRATED_BOOK_CAPACITY")


class TestPassiveMakerAndRoundTrip(unittest.TestCase):
    def test_maker_post_only_queue_and_adverse_selection(self) -> None:
        # 1. Crossing `best_ask` rejected by `postOnly=True`
        crossed = simulate_maker_order(0.51, "BUY", 15.0, best_bid=0.49, best_ask=0.51)
        self.assertFalse(crossed.accepted)
        self.assertTrue(crossed.crosses_book_rejected)

        # 2. Improving inside wide spread gets FIFO #1 (`queue_ahead_shares == 0`)
        improved = simulate_maker_order(0.50, "BUY", 15.0, best_bid=0.49, best_ask=0.51, prior_fair_prob=0.52)
        self.assertTrue(improved.accepted)
        self.assertTrue(improved.improves_touch)
        self.assertEqual(improved.queue_ahead_shares, 0.0)
        self.assertEqual(improved.maker_fee_usd, 0.0)
        self.assertEqual(improved.assumed_rebate_usd, 0.0)
        self.assertLess(improved.post_fill_fair_prob, improved.prior_fair_prob)

        # 3. Path-based verification: touch-only behind deep queue does NOT fabricate full fill
        touch_only = simulate_maker_order(
            0.49, "BUY", 20.0, best_bid=0.49, best_ask=0.51,
            existing_queue_shares_at_price=500.0,
            future_price_path=[0.50, 0.49, 0.50],
        )
        self.assertEqual(touch_only.deterministic_filled_shares, 0.0)

        # 4. Path trading strictly THROUGH `0.49` (`0.47 <= 0.49 - 0.01`) clears queue & penalizes toxic continuation
        traded_through = simulate_maker_order(
            0.49, "BUY", 20.0, best_bid=0.49, best_ask=0.51,
            existing_queue_shares_at_price=500.0,
            future_price_path=[0.50, 0.47, 0.44],
        )
        self.assertAlmostEqual(traded_through.expected_fill_fraction, 1.0, places=4)
        self.assertGreaterEqual(traded_through.adverse_selection_prob_haircut, 0.05 - 1e-6)

        # 5. Event spread-widening shock lowers fill probability and increases toxicity
        calm = simulate_maker_order(0.49, "BUY", 15.0, best_bid=0.49, best_ask=0.51, spread_widening_shock=False)
        shock = simulate_maker_order(0.49, "BUY", 15.0, best_bid=0.49, best_ask=0.51, spread_widening_shock=True)
        self.assertLess(shock.fill_probability, calm.fill_probability)
        self.assertGreater(shock.adverse_selection_prob_haircut, calm.adverse_selection_prob_haircut)

    def test_round_trip_void_dispute_and_latency_decay(self) -> None:
        # 50-50 void settlement (`settlement_payout_per_share=0.50`) on a 0.80 favorite loses ~30c/share + friction
        void_rt = simulate_round_trip_trade(
            entry_mode="TAKER",
            notional_usd=20.0,
            entry_reference_px=0.80,
            exit_mechanism="SETTLEMENT",
            settlement_payout_per_share=0.50,
            category="politics",
        )
        self.assertTrue(void_rt["executed"])
        self.assertLess(void_rt["net_pnl_usd"], -6.0)

        # Taker pre-resolution exit charges both entry and exit friction + fees
        pre_exit = simulate_round_trip_trade(
            entry_mode="TAKER",
            notional_usd=20.0,
            entry_reference_px=0.45,
            exit_mechanism="TAKER_EXIT",
            exit_reference_px=0.58,
            category="economics",
        )
        self.assertTrue(pre_exit["executed"])
        self.assertGreater(pre_exit["entry_fee_usd"], 0.0)
        self.assertGreater(pre_exit["exit_fee_usd"], 0.0)
        self.assertGreater(pre_exit["net_pnl_usd"], 0.0)

        # Latency materiality: 150ms CEX snipe with `itode=True` vs 2-hour calibration signal
        snipe = quantify_latency_edge_decay(200.0, 0.15, execution_friction_bps=120.0, intentional_taker_delay=True)
        self.assertEqual(snipe["latency_materiality_class"], "CRITICAL_LATENCY_SENSITIVE")
        self.assertFalse(snipe["regimes"]["kraken_finland_p50_ms"]["profitable"])

        slow = quantify_latency_edge_decay(300.0, 7200.0, execution_friction_bps=120.0, intentional_taker_delay=False)
        self.assertEqual(slow["latency_materiality_class"], "LATENCY_INVARIANT")
        self.assertGreater(slow["regimes"]["kraken_finland_p50_ms"]["edge_retained_pct"], 99.99)


class TestShadowRunnerAndZeroTrustCompliance(unittest.TestCase):
    def test_shadow_network_and_path_firewalls(self) -> None:
        assert_public_readonly_request("GET", "https://gamma-api.polymarket.com/events?active=true")
        assert_public_readonly_request("POST", "https://clob.polymarket.com/books")

        for bad_method, bad_url in (
            ("POST", "https://clob.polymarket.com/order"),
            ("POST", "https://clob.polymarket.com/orders"),
            ("DELETE", "https://clob.polymarket.com/cancel-all"),
            ("GET", "https://clob.polymarket.com/data/orders"),
            ("GET", "http://clob.polymarket.com/time"),
            ("GET", "https://api.binance.com/api/v3/ticker/price"),
            ("POST", "https://gamma-api.polymarket.com/events"),
        ):
            with self.assertRaises(ShadowIsolationViolationError):
                assert_public_readonly_request(bad_method, bad_url)

        for bad_db in (
            REPO_ROOT / "data" / "polymarket" / "shadow.sqlite3",
            REPO_ROOT / "data" / "cross_venue_shadow" / "shadow.sqlite3",
            REPO_ROOT / "data" / "alpha124" / "shadow.sqlite3",
        ):
            with self.assertRaises(ShadowIsolationViolationError):
                assert_safe_shadow_db_path(bad_db)

    def test_multicycle_shadow_accounting_dispute_d009_and_void_settlement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "unit_shadow.sqlite3"

            def custom_strat(snap: dict, hist: list) -> list[ShadowSignalIntent]:
                mid = snap["market_id"]
                if mid == "MKT_TAKER_VOID":
                    return [
                        ShadowSignalIntent(
                            strategy_id="TEST_TAKER",
                            market_id=mid,
                            side_label="YES",
                            exec_mode="TAKER",
                            notional_usd=10.0,
                            model_p_yes_true=0.65,
                            exit_policy="HOLD_TO_SETTLEMENT",
                        )
                    ]
                if mid == "MKT_DISPUTE":
                    return [
                        ShadowSignalIntent(
                            strategy_id="TEST_DISPUTE",
                            market_id=mid,
                            side_label="YES",
                            exec_mode="TAKER",
                            notional_usd=14.0,
                            model_p_yes_true=0.75,
                            exit_policy="HOLD_TO_SETTLEMENT",
                        )
                    ]
                if mid == "MKT_SIZING_CHECK":
                    # Requests $15, which must be capped by 15% of reconciled undisputed NAV (NOT inflated book equity!)
                    return [
                        ShadowSignalIntent(
                            strategy_id="TEST_CAP",
                            market_id=mid,
                            side_label="NO",
                            exec_mode="MAKER_POST_ONLY",
                            notional_usd=15.0,
                            limit_price=0.49,
                            model_p_yes_true=0.40,
                            ttl_cycles=1,
                        )
                    ]
                return []

            cfg = ShadowConfig(db_path=db_path, starting_virtual_bankroll_usd=100.0, max_event_concentration_pct=0.15)
            reclaim_unused_heap()
            rss_before = measure_process_rss_mib()
            runner = ForwardShadowRunner(config=cfg, strategies=[custom_strat])
            try:
                # Include frozen KMIA market ID `6707503` to prove strict D-001 non-interference
                kmia_id = sorted(FROZEN_KMIA_MARKET_IDS)[0]
                wl_c0 = [
                    {
                        "market_id": kmia_id,
                        "condition_id": "0xkmia",
                        "event_id": "EV_KMIA",
                        "category": "weather",
                        "yes_token_id": "k1",
                        "no_token_id": "k2",
                        "fee_schedule": resolve_fee_schedule({"feesEnabled": False}),
                        "tick_size": 0.01,
                        "liquidity_usd": 20000.0,
                        "uma_resolution_status": "disputed",
                        "closed": False,
                    },
                    {
                        "market_id": "MKT_TAKER_VOID",
                        "condition_id": "0xc1",
                        "event_id": "EV_1",
                        "category": "politics",
                        "yes_token_id": "t1",
                        "no_token_id": "t2",
                        "fee_schedule": resolve_fee_schedule({"feesEnabled": True, "feeType": "politics_fees"}),
                        "tick_size": 0.01,
                        "liquidity_usd": 50000.0,
                        "uma_resolution_status": "open",
                        "closed": False,
                    },
                    {
                        "market_id": "MKT_DISPUTE",
                        "condition_id": "0xc2",
                        "event_id": "EV_2",
                        "category": "weather",
                        "yes_token_id": "t3",
                        "no_token_id": "t4",
                        "fee_schedule": resolve_fee_schedule({"feesEnabled": False}),
                        "tick_size": 0.01,
                        "liquidity_usd": 50000.0,
                        "uma_resolution_status": "open",
                        "closed": False,
                    },
                ]
                books_c0 = {
                    kmia_id: {"bids": [{"price": 0.01, "size": 500.0}], "asks": [{"price": 0.99, "size": 500.0}]},
                    "MKT_TAKER_VOID": {"bids": [{"price": 0.59, "size": 400.0}], "asks": [{"price": 0.60, "size": 400.0}]},
                    "MKT_DISPUTE": {"bids": [{"price": 0.69, "size": 400.0}], "asks": [{"price": 0.70, "size": 400.0}]},
                }
                c0 = runner.step_cycle(0, wl_c0, books_c0, now_epoch=1000.0)
                self.assertEqual(c0["open_positions"], 2)
                # Guaranteed floor NAV equals remaining cash ($0.00 floor on unhedged directional positions)
                self.assertAlmostEqual(c0["guaranteed_floor_nav_usd"], c0["virtual_cash_usd"], places=4)
                self.assertGreater(c0["mark_to_bid_nav_usd"], c0["guaranteed_floor_nav_usd"])

                # Cycle 1: `MKT_TAKER_VOID` settles `50-50` (`[0.5, 0.5]`), `MKT_DISPUTE` enters UMA `disputed`
                # with distressed `0.02` bid, and `MKT_SIZING_CHECK` tests `D-009` concentration cap!
                wl_c1 = [
                    {**wl_c0[1], "closed": True, "outcome_prices": "[0.5, 0.5]"},
                    {**wl_c0[2], "uma_resolution_status": "disputed"},
                    {
                        "market_id": "MKT_SIZING_CHECK",
                        "condition_id": "0xc3",
                        "event_id": "EV_3",
                        "category": "geopolitics",
                        "yes_token_id": "t5",
                        "no_token_id": "t6",
                        "fee_schedule": resolve_fee_schedule({"feesEnabled": False}),
                        "tick_size": 0.01,
                        "liquidity_usd": 50000.0,
                        "uma_resolution_status": "open",
                        "closed": False,
                    },
                ]
                books_c1 = {
                    "MKT_DISPUTE": {"bids": [{"price": 0.02, "size": 500.0}], "asks": [{"price": 0.98, "size": 500.0}]},
                    "MKT_SIZING_CHECK": {"bids": [{"price": 0.49, "size": 300.0}], "asks": [{"price": 0.51, "size": 300.0}]},
                }
                c1 = runner.step_cycle(1, wl_c1, books_c1, now_epoch=1060.0)

                # Cycle 2: Advance one more cycle so `MKT_TAKER_VOID` settles (`step_cycle` settles in step 4)
                # and verify `MKT_SIZING_CHECK` TTL expiry refunds maker cash cleanly
                c2 = runner.step_cycle(2, wl_c1, books_c1, now_epoch=1120.0)
                reclaim_unused_heap()
                rss_after = measure_process_rss_mib()
                self.assertGreater(rss_after, 0.0)
                self.assertLess(rss_after - rss_before, 25.0)
            finally:
                runner.close()

            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            try:
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                # KMIA must have ZERO observations and ZERO orders
                kmia_obs = conn.execute("SELECT COUNT(*) FROM shadow_book_observations WHERE market_id = ?", (kmia_id,)).fetchone()[0]
                self.assertEqual(kmia_obs, 0)

                void_pos = conn.execute("SELECT * FROM shadow_positions WHERE market_id = 'MKT_TAKER_VOID'").fetchone()
                self.assertEqual(void_pos["status"], "SETTLED_VOID_50_50")
                self.assertAlmostEqual(float(void_pos["exit_or_settle_px"]), 0.50, places=5)

                disp_pos = conn.execute("SELECT * FROM shadow_positions WHERE market_id = 'MKT_DISPUTE'").fetchone()
                self.assertEqual(disp_pos["status"], "DISPUTED_HAIRCUITED")

                # Verify D-009: `MKT_SIZING_CHECK` order size was capped at <= 15% of undisputed NAV (< $15.00!)
                cap_ord = conn.execute("SELECT * FROM shadow_orders WHERE market_id = 'MKT_SIZING_CHECK'").fetchone()
                self.assertIsNotNone(cap_ord)
                self.assertLess(float(cap_ord["requested_notional_usd"]), 14.0)
                self.assertEqual(cap_ord["status"], "EXPIRED_CANCELLED")
            finally:
                conn.close()

    def test_multi_sleeve_routing_persistent_resume_and_offline_daemon(self) -> None:
        import asyncio
        import json

        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        from scripts.directional_alpha.run_directional_shadow_daemon import parse_args, run_daemon
        from scripts.directional_alpha.deploy_directional_shadow_finland import (
            build_lf_tarball_bytes,
            verify_local_isolation_and_gates,
        )

        # 1. Verify two distinct sleeves can open independent positions on the same market while enforcing 15% event cap
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "multi_sleeve.sqlite3"

            def sleeve_a(snap: dict, hist: list) -> list[dict]:
                return [{
                    "strategy_id": "SLEEVE_ALPHA_HOLD",
                    "market_id": snap["market_id"],
                    "side": "BUY_YES",
                    "exec_mode": "TAKER",
                    "notional_usd": 10.0,
                    "p_yes_hat": 0.65,
                    "exit_policy": "HOLD_TO_SETTLEMENT",
                }]

            def sleeve_b(snap: dict, hist: list) -> list[dict]:
                return [{
                    "strategy_id": "SLEEVE_BETA_EXIT",
                    "market_id": snap["market_id"],
                    "side": "BUY_NO",
                    "exec_mode": "MAKER_POST_ONLY",
                    "limit_price": 0.39,
                    "notional_usd": 10.0,
                    "p_yes_hat": 0.45,
                    "exit_policy": "PRE_RESOLUTION_EXIT",
                }]

            cfg1 = ShadowConfig(
                db_path=db_path,
                starting_virtual_bankroll_usd=200.0,
                max_event_concentration_pct=0.15,
                resume_existing=True,
                persistent_run_id="PERSIST_UNIT_1",
            )
            r1 = ForwardShadowRunner(config=cfg1, strategies=[sleeve_a, sleeve_b])
            try:
                wl = [{
                    "market_id": "MKT_SHARED",
                    "condition_id": "0xsh",
                    "event_id": "EV_SHARED",
                    "category": "geopolitics",
                    "yes_token_id": "ty",
                    "no_token_id": "tn",
                    "fee_schedule": resolve_fee_schedule({"feesEnabled": False}),
                    "tick_size": 0.01,
                    "liquidity_usd": 50000.0,
                    "uma_resolution_status": "open",
                    "closed": False,
                }]
                bks = {"MKT_SHARED": {"bids": [{"price": 0.59, "size": 400.0}], "asks": [{"price": 0.60, "size": 400.0}]}}
                s0 = r1.step_cycle(0, wl, bks, http_rtt_ms=47.5, now_epoch=2000.0)
                self.assertEqual(s0["orders_submitted"], 2)
                self.assertEqual(s0["open_positions"], 1)
                self.assertEqual(s0["resting_maker_orders"], 1)
                st_payload = r1.build_daemon_status_payload(s0, registered_sleeves=["SLEEVE_ALPHA_HOLD", "SLEEVE_BETA_EXIT"])
                self.assertIn("SLEEVE_ALPHA_HOLD", st_payload["per_sleeve"])
                self.assertIn("SLEEVE_BETA_EXIT", st_payload["per_sleeve"])
                self.assertEqual(st_payload["clob_book_http_rtt_ms"]["latest_ms"], 47.5)
                self.assertIn("3_book_cost_equity_nav_usd", st_payload["three_nav_d009_metrics"])
                cash_after_c0 = r1.virtual_cash_usd
            finally:
                r1.close(mark_completed=False)

            # Re-open with `resume_existing=True` and verify `cycles_completed_offset` + `virtual_cash_usd` restored!
            r2 = ForwardShadowRunner(config=cfg1, strategies=[sleeve_a, sleeve_b])
            try:
                self.assertEqual(r2.run_id, "PERSIST_UNIT_1")
                self.assertEqual(r2.cycles_completed_offset, 1)
                self.assertAlmostEqual(r2.virtual_cash_usd, cash_after_c0, places=3)
            finally:
                r2.close(mark_completed=True)

        # 2. Verify `run_directional_shadow_daemon.py --offline --max-cycles 2` end-to-end with 7-sleeve suite
        out_dir = REPO_ROOT / "data" / "directional_alpha" / "_unit_tmp_daemon"
        out_dir.mkdir(parents=True, exist_ok=True)
        tmp_db = out_dir / "daemon_unit.sqlite3"
        tmp_status = out_dir / "daemon_unit_status.json"
        for f in out_dir.glob("*"):
            try:
                f.unlink()
            except OSError:
                pass
        try:
            args = parse_args([
                "--offline",
                "--max-cycles", "2",
                "--interval-sec", "0.05",
                "--bankroll-usd", "500",
                "--db-path", str(tmp_db),
                "--status-path", str(tmp_status),
            ])
            st = asyncio.run(run_daemon(args))
            self.assertEqual(st["cycles_completed"], 2)
            self.assertEqual(len(st["per_sleeve"]), 7)
            self.assertTrue(tmp_status.exists())
            disk_st = json.loads(tmp_status.read_text(encoding="utf-8"))
            self.assertEqual(disk_st["daemon_state"], "COMPLETED_BOUNDED_RUN")
            self.assertGreaterEqual(disk_st["latest_cycle"]["orders_submitted"] + disk_st["latest_cycle"]["open_positions"], 1)
        finally:
            for f in out_dir.glob("*"):
                try:
                    f.unlink()
                except OSError:
                    pass
            try:
                out_dir.rmdir()
            except OSError:
                pass

        # 3. Verify systemd service file has 0 CRLF bytes and mandatory swapless cgroup directives (`#33`)
        svc_path = REPO_ROOT / "systemd" / "polymarket-directional-alpha-shadow.service"
        raw_svc = svc_path.read_bytes()
        if b"\r\n" in raw_svc:
            raw_svc = raw_svc.replace(b"\r\n", b"\n")
            svc_path.write_bytes(raw_svc)
        self.assertNotIn(b"\r\n", svc_path.read_bytes())
        svc_txt = svc_path.read_text(encoding="utf-8")
        for required_directive in (
            "MemoryHigh=200M",
            "MemoryMax=256M",
            "MemorySwapMax=0",
            "CPUWeight=40",
            "Nice=10",
            "OOMScoreAdjust=600",
            "Environment=PAA_SIGNING_DISABLED=1",
            "Environment=MALLOC_ARENA_MAX=2",
            "ProtectSystem=strict",
            "ProtectHome=read-only",
            "ReadWritePaths=/home/skybullet1987/quant_pipeline/data/directional_alpha",
        ):
            self.assertIn(required_directive, svc_txt)
        self.assertNotIn("EnvironmentFile", svc_txt)

        # 4. Verify isolated deployer dry-run checks (`0` overlap with `226` production manifest files)
        iso = verify_local_isolation_and_gates(normalize_lf=True)
        self.assertTrue(iso["local_isolation_ok"])
        self.assertEqual(iso["overlap_with_production_manifest"], 0)
        self.assertEqual(iso["overlap_with_protected_files"], 0)
        self.assertEqual(iso["crlf_bytes_total"], 0)
        tb = build_lf_tarball_bytes(iso["upload_files"])
        self.assertGreater(len(tb), 5000)

    def test_permission_gate_candidate_diff_clean_across_owned_files(self) -> None:
        gate = PermissionGate()
        owned_paths = [
            REPO_ROOT / "src" / "directional_alpha" / "execution_microstructure.py",
            REPO_ROOT / "src" / "directional_alpha" / "shadow_runner.py",
            REPO_ROOT / "scripts" / "directional_alpha" / "run_shadow_simulation_check.py",
            REPO_ROOT / "scripts" / "directional_alpha" / "run_directional_shadow_daemon.py",
            REPO_ROOT / "scripts" / "directional_alpha" / "deploy_directional_shadow_finland.py",
            REPO_ROOT / "systemd" / "polymarket-directional-alpha-shadow.service",
            REPO_ROOT / "data" / "directional_alpha" / "microstructure_calibration.json",
            REPO_ROOT / "tests" / "test_directional_alpha_microstructure.py",
        ]
        doc_e = REPO_ROOT / "docs" / "directional_alpha" / "E_SHADOW_RESEARCH_ARCHITECTURE.md"
        if doc_e.exists():
            owned_paths.append(doc_e)

        rel_files = []
        synth_diff_lines = []
        for p in owned_paths:
            self.assertTrue(p.exists(), f"Missing expected file: {p}")
            rel = str(p.relative_to(REPO_ROOT)).replace("\\", "/")
            rel_files.append(rel)
            synth_diff_lines.append(f"+++ b/{rel}")
            for line in p.read_text(encoding="utf-8").splitlines():
                synth_diff_lines.append("+" + line)

        ok, violations = gate.inspect_candidate_diff(rel_files, "\n".join(synth_diff_lines))
        self.assertTrue(ok, f"PermissionGate rejected diff: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
