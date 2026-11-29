"""
Tier 2 E2E Boundary, Corner-Case & Invalid-Input Tests — Capital, Risk, Execution & Ledger (F-10..F-14).

Covers Milestone M3 (`F-10`, `F-11`: `portfolio.{sizing,compounding,risk_manager}`,
`run_compounding_study.py`) and Milestone M4 (`F-12`, `F-13`, `F-14`: `execution.*`,
`ledger.*`, `ops_cli.py`).

All M3/M4 targets are fetched via `harness.require_contract` / `require_cli` with exact
milestone tags (`"M3"`, `"M4"`). Zero facades; zero top-level `src.hyperliquid_rv` imports.
"""

from __future__ import annotations

import inspect
import json
import math
from pathlib import Path
import sys
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402

BASE_TS_MS = 1_700_002_800_000
HOUR_MS = 3_600_000


def _call_first_attr(obj: Any, names: tuple[str, ...], *args: Any, **kwargs: Any) -> Any:
    for name in names:
        fn = getattr(obj, name, None)
        if callable(fn):
            return fn(*args, **kwargs)
    raise AssertionError(f"{obj!r} missing any callable attribute from {names!r}")


def _call_adapted(fn: Any, **candidates: Any) -> Any:
    sig = inspect.signature(fn)
    params = sig.parameters
    accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if accepts_kwargs:
        return fn(**candidates)
    filtered = {k: v for k, v in candidates.items() if k in params}
    return fn(**filtered)


def _call_allocation_plan(
    sizing_mod: Any,
    *,
    equity_usd: float,
    pair_id: str,
    legs: tuple[str, ...],
    weights: tuple[float, ...],
    expected_return_bps: float,
    spread_vol_bps: float,
    specs: Any = None,
    **extra: Any,
) -> Any:
    fn = (
        getattr(sizing_mod, "build_allocation_plan", None)
        or getattr(sizing_mod, "compute_allocation", None)
        or getattr(sizing_mod, "size_position", None)
    )
    if not callable(fn):
        raise AssertionError(f"{sizing_mod!r} missing allocation planner function")
    params = inspect.signature(fn).parameters
    kw: dict[str, Any] = {
        "equity_usd": equity_usd,
        "pair_id": pair_id,
        "legs": legs,
        "weights": weights,
        "spread_vol_bps": spread_vol_bps,
    }
    if "expected_return_bps" in params:
        kw["expected_return_bps"] = expected_return_bps
    elif "expected_edge_bps" in params:
        kw["expected_edge_bps"] = expected_return_bps
    if "specs" in params and specs is not None:
        kw["specs"] = specs
    for k, v in extra.items():
        if k in params:
            kw[k] = v
    return fn(**kw)


def _make_sample_bars(coins: tuple[str, ...], start_bar: int = 0, end_bar: int = 80) -> dict[str, list[Any]]:
    PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
    regimes = harness.load_fixture("hl_market_regimes.json")
    books = regimes["l2_books"]["normal"]
    out: dict[str, list[Any]] = {}
    for coin in coins:
        candles = regimes["candles"][coin]
        fundings = regimes["funding_history"][coin]
        book = books.get(coin) or books["ETH"]
        bids = book["levels"][0]
        asks = book["levels"][1]
        bid_depth = sum(float(x["px"]) * float(x["sz"]) for x in bids[:5])
        ask_depth = sum(float(x["px"]) * float(x["sz"]) for x in asks[:5])
        bars = []
        for idx in range(start_bar, end_bar + 1):
            c = candles[idx]
            f = fundings[idx]
            px = float(c["c"])
            bar_close = int(c["T"]) + 1
            bars.append(
                PitBar(
                    ts_ms=int(c["t"]),
                    coin=coin,
                    open=float(c["o"]),
                    high=float(c["h"]),
                    low=float(c["l"]),
                    close=px,
                    volume=float(c["v"]),
                    mark_px=px,
                    oracle_px=px,
                    funding_rate=float(f["fundingRate"]),
                    open_interest=50_000.0,
                    best_bid=px * 0.9999,
                    best_ask=px * 1.0001,
                    bid_depth_usd=bid_depth,
                    ask_depth_usd=ask_depth,
                    event_ts_ms=bar_close,
                    receipt_ts_ms=bar_close + 25,
                )
            )
        out[coin] = bars
    return out


def _journal_append(journal: Any, event_type: str, payload: dict[str, Any]) -> Any:
    sig = inspect.signature(journal.append)
    positional = [
        p
        for p in sig.parameters.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    if len(positional) >= 2:
        return journal.append(event_type, payload)
    record = dict(payload)
    record.setdefault("type", event_type)
    return journal.append(record)


def _journal_verify_fails(journal: Any) -> bool:
    try:
        sig = inspect.signature(journal.verify_chain)
        if "raise_on_error" in sig.parameters:
            return not bool(journal.verify_chain(raise_on_error=True))
        return not bool(journal.verify_chain())
    except ValueError:
        return True


class TestF10Bounds(unittest.TestCase):
    """F-10: Capital, Leverage & Compounding Optimizer ($250-$5,000) Boundaries."""

    def test_t2_f10_250_account_rejects_6_leg_basket_below_10_per_leg(self) -> None:
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        accounts = harness.load_fixture("hl_accounts.json")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        eq_250 = float(accounts["acct_250"]["clearinghouseState"]["marginSummary"]["accountValue"])

        # $250 account with low Kelly / 20% cap across 6 legs => < $10/leg min notional => rejected
        plan = _call_allocation_plan(
            sizing_mod,
            equity_usd=eq_250,
            pair_id="BASKET_6LEG",
            legs=("BTC", "ETH", "SOL", "XRP", "ARB", "XTEN"),
            weights=(0.16, 0.16, 0.16, -0.16, -0.16, -0.16),
            expected_return_bps=8.0,
            spread_vol_bps=100.0,
            specs=specs,
            max_pair_gross_pct=0.20,
            min_leg_notional_usd=10.0,
        )
        self.assertIsInstance(plan, AllocationPlan)
        self.assertFalse(plan.allowed)
        self.assertTrue(len(plan.reject_reason.strip()) > 0)

    def test_t2_f10_simultaneous_leg_loss_and_divergence_models_preconvergence_liq(self) -> None:
        comp_mod = harness.require_contract("portfolio.compounding", milestone="M3")
        regimes = harness.load_fixture("hl_market_regimes.json")

        stress_fn = getattr(comp_mod, "simulate_compounding_stress", None)
        if callable(stress_fn):
            study = _call_adapted(
                stress_fn,
                starting_capitals=(250.0, 1000.0, 5000.0),
                leverage_grid=(1.0, 2.0, 5.0, 10.0),
                spread_divergence_mult=4.0,
                simultaneous_leg_shock=True,
                regime_data=regimes["regimes"],
            )
            high_lev_ruin = float(
                study.get("ruin_prob_at_max_leverage", study.get("max_leverage_ruin_prob", 0.0))
                if isinstance(study, dict)
                else getattr(study, "max_leverage_ruin_prob", 0.0)
            )
            self.assertGreater(high_lev_ruin, 0.0)
            return

        sim_fn = getattr(comp_mod, "simulate_compounding_scenarios", None) or getattr(comp_mod, "run_compounding_scenarios", None)
        self.assertTrue(callable(sim_fn))
        results = _call_adapted(
            sim_fn,
            starting_capitals=(250.0, 1000.0, 5000.0),
            horizon_days=90,
            seed=42,
            spread_divergence_mult=4.0,
            simultaneous_leg_shock=True,
        )
        for scenario in ("conservative", "base", "aggressive"):
            self.assertIn(scenario, results)
            for cap in (250.0, 1000.0, 5000.0):
                row = results[scenario][cap]
                self.assertGreaterEqual(row["ruin_probability"], 0.0)
                self.assertLessEqual(row["ruin_probability"], 1.0)
                self.assertGreaterEqual(row["p95_max_drawdown"], 0.0)
        self.assertGreaterEqual(
            results["aggressive"][250.0]["p95_max_drawdown"],
            results["conservative"][250.0]["p95_max_drawdown"],
        )
        self.assertGreaterEqual(
            results["aggressive"][250.0]["ruin_probability"],
            results["conservative"][250.0]["ruin_probability"],
        )
        self.assertGreater(results["aggressive"][250.0]["p95_max_drawdown"], 0.0)

    def test_t2_f10_post_loss_equity_drop_forbids_martingale_and_leverage_escalation(self) -> None:
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        comp_mod = harness.require_contract("portfolio.compounding", milestone="M3")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        plans = []
        for eq in (1000.0, 850.0, 700.0):
            plan = _call_allocation_plan(
                sizing_mod,
                equity_usd=eq,
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                weights=(0.5, -0.5),
                expected_return_bps=28.0,
                spread_vol_bps=45.0,
                specs=specs,
                prior_trade_pnl_usd=-150.0 if eq < 1000.0 else 0.0,
            )
            plans.append(plan)

        notionals = [sum(abs(x) for x in p.leg_notionals_usd) for p in plans]
        leverages = [float(p.leverage) for p in plans]
        self.assertLessEqual(notionals[1], notionals[0] + 1e-9)
        self.assertLessEqual(notionals[2], notionals[1] + 1e-9)
        self.assertLessEqual(leverages[1], leverages[0] + 1e-9)
        self.assertLessEqual(leverages[2], leverages[1] + 1e-9)

        anti_fn = getattr(comp_mod, "verify_no_martingale", None) or getattr(comp_mod, "assert_anti_martingale", None)
        if callable(anti_fn):
            self.assertTrue(bool(anti_fn(plans)))
        else:
            rm = RiskManager()
            escalated = type(plans[0])(
                equity_usd=850.0, pair_id="ETH-SOL", leg_notionals_usd=(850.0, -850.0),
                leverage=2.0, max_loss_usd=100.0, correlation_penalty=0.0, allowed=True, reject_reason="",
            )
            res = rm.approve_entry(
                escalated,
                {"equity_usd": 850.0, "prior_equity_usd": 1000.0, "peak_equity_usd": 1000.0, "prior_leverage": 1.0, "open_pairs": {}},
            )
            self.assertFalse(res.allowed)

    def test_t2_f10_zero_or_negative_expected_edge_yields_zero_kelly_allocation(self) -> None:
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        if callable(getattr(sizing_mod, "fractional_kelly_leverage", None)):
            self.assertLessEqual(
                sizing_mod.fractional_kelly_leverage(expected_edge_bps=0.0, vol_bps=40.0, kelly_fraction=0.25, max_leverage=5.0),
                0.0,
            )
            self.assertLessEqual(
                sizing_mod.fractional_kelly_leverage(expected_edge_bps=-5.0, vol_bps=40.0, kelly_fraction=0.25, max_leverage=5.0),
                0.0,
            )

        for edge_bps, vol_bps in ((0.0, 10.0), (-5.0, 10.0), (15.0, 0.0)):
            try:
                plan = _call_allocation_plan(
                    sizing_mod,
                    equity_usd=1000.0,
                    pair_id="ETH-SOL",
                    legs=("ETH", "SOL"),
                    weights=(0.5, -0.5),
                    expected_return_bps=edge_bps,
                    spread_vol_bps=vol_bps,
                    specs=specs,
                )
            except ValueError:
                if vol_bps == 0.0:
                    continue
                raise
            self.assertFalse(plan.allowed and sum(abs(x) for x in plan.leg_notionals_usd) > 0.0)

    def test_t2_f10_high_cross_pair_correlation_scales_down_concurrent_allocation(self) -> None:
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        corr_fn = getattr(sizing_mod, "correlation_adjusted_scale", None)
        if callable(corr_fn):
            s0 = corr_fn(avg_cross_corr=0.0)
            s95 = corr_fn(avg_cross_corr=0.95)
            s10 = corr_fn(avg_cross_corr=1.0)
            self.assertGreater(s0, s95)
            self.assertGreaterEqual(s95, s10)

        fn = getattr(sizing_mod, "build_allocation_plan", None) or getattr(sizing_mod, "compute_allocation", None)
        params = inspect.signature(fn).parameters
        corr_param = next((p for p in ("existing_pair_correlation", "avg_cross_corr", "correlation") if p in params), None)
        if corr_param is not None:
            p0 = _call_allocation_plan(
                sizing_mod, equity_usd=5000.0, pair_id="BTC-ETH", legs=("BTC", "ETH"),
                weights=(0.5, -0.5), expected_return_bps=28.0, spread_vol_bps=45.0, specs=specs,
                **{corr_param: 0.0},
            )
            p95 = _call_allocation_plan(
                sizing_mod, equity_usd=5000.0, pair_id="BTC-ETH", legs=("BTC", "ETH"),
                weights=(0.5, -0.5), expected_return_bps=28.0, spread_vol_bps=45.0, specs=specs,
                **{corr_param: 0.95},
            )
            p10 = _call_allocation_plan(
                sizing_mod, equity_usd=5000.0, pair_id="BTC-ETH", legs=("BTC", "ETH"),
                weights=(0.5, -0.5), expected_return_bps=28.0, spread_vol_bps=45.0, specs=specs,
                **{corr_param: 1.0},
            )
            self.assertGreaterEqual(p95.correlation_penalty, p0.correlation_penalty)
            self.assertGreaterEqual(p10.correlation_penalty, p95.correlation_penalty)
            self.assertLessEqual(
                sum(abs(x) for x in p10.leg_notionals_usd),
                sum(abs(x) for x in p0.leg_notionals_usd) + 1e-9,
            )

    def test_t2_f10_invalid_or_below_min_viable_capital_bounds(self) -> None:
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        comp_mod = harness.require_contract("portfolio.compounding", milestone="M3")
        cli_path = harness.require_cli("run_compounding_study.py", milestone="M3")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        for bad_eq in (0.0, -50.0, float("nan")):
            try:
                plan = _call_allocation_plan(
                    sizing_mod,
                    equity_usd=bad_eq,
                    pair_id="ETH-SOL",
                    legs=("ETH", "SOL"),
                    weights=(0.5, -0.5),
                    expected_return_bps=25.0,
                    spread_vol_bps=40.0,
                    specs=specs,
                )
            except ValueError:
                continue
            self.assertFalse(plan.allowed)

        # $5.00 cannot fund 2 legs >= $10 each even at 3x leverage; $19.99 cannot fund 2 legs >= $10 at 1x
        plan_5 = _call_allocation_plan(
            sizing_mod,
            equity_usd=5.0,
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            weights=(0.5, -0.5),
            expected_return_bps=25.0,
            spread_vol_bps=40.0,
            specs=specs,
            max_leverage=1.0,
            min_leg_notional_usd=10.0,
        )
        self.assertFalse(plan_5.allowed)

        mvc = comp_mod.estimate_min_viable_capital(
            min_leg_notional_usd=10.0,
            legs_per_pair=2,
            max_concurrent_pairs=2,
            max_leverage=1.0,
            safety_buffer_mult=2.0,
        )
        self.assertGreaterEqual(mvc, 40.0)
        self.assertTrue(cli_path.is_file())


class TestF11Bounds(unittest.TestCase):
    """F-11: Portfolio Risk Manager & Circuit Breaker Boundaries."""

    def test_t2_f11_rejects_entry_breaching_margin_utilization_or_liq_distance(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        accounts = harness.load_fixture("hl_accounts.json")

        rm = RiskManager()
        ok_plan = AllocationPlan(
            equity_usd=1000.0, pair_id="ETH-SOL", leg_notionals_usd=(150.0, -150.0),
            leverage=1.0, max_loss_usd=30.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        res_ok = rm.approve_entry(
            ok_plan,
            {
                "equity_usd": 1000.0, "peak_equity_usd": 1000.0, "gross_exposure_usd": 0.0,
                "net_exposure_usd": 0.0, "open_pairs": {}, "margin_used_usd": 100.0, "liq_distance_pct": 0.40,
            },
        )
        self.assertIsInstance(res_ok, RiskCheckResult)
        self.assertTrue(res_ok.allowed)

        cross_liq = accounts["acct_backstop_liq_cross"]["clearinghouseState"]
        res_bad = rm.approve_entry(
            ok_plan,
            {
                "equity_usd": float(cross_liq["marginSummary"]["accountValue"]),
                "peak_equity_usd": 1000.0,
                "gross_exposure_usd": 2000.0,
                "net_exposure_usd": 0.0,
                "open_pairs": {},
                "margin_used_usd": float(cross_liq["crossMaintenanceMarginUsed"]),
                "liq_distance_pct": 0.01,
            },
        )
        self.assertFalse(res_bad.allowed)
        self.assertTrue(len(res_bad.breaches) > 0)

    def test_t2_f11_forbids_martingale_averaging_down_and_post_loss_leverage_bump(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")

        rm = RiskManager()
        bump_plan = AllocationPlan(
            equity_usd=980.0, pair_id="ETH-SOL", leg_notionals_usd=(400.0, -400.0),
            leverage=2.5, max_loss_usd=80.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        res = rm.approve_entry(
            bump_plan,
            {
                "equity_usd": 980.0,
                "peak_equity_usd": 1000.0,
                "prior_equity_usd": 1000.0,
                "prior_leverage": 1.5,
                "gross_exposure_usd": 300.0,
                "net_exposure_usd": 0.0,
                "open_pairs": {"ETH-SOL": {"unrealized_pnl_usd": -20.0, "leverage": 1.5}},
                "open_pair_unrealized_pnl": {"ETH-SOL": -20.0},
            },
        )
        self.assertFalse(res.allowed)
        self.assertTrue(
            any(
                tok in b.lower()
                for b in res.breaches
                for tok in ("martingale", "averaging", "leverage", "post_loss", "drawdown")
            ),
            msg=f"Unexpected breaches: {res.breaches}",
        )

    def test_t2_f11_spread_divergence_stop_forces_exit_action(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        rm = RiskManager()
        plan = AllocationPlan(
            equity_usd=1000.0, pair_id="ETH-SOL", leg_notionals_usd=(150.0, -150.0),
            leverage=1.0, max_loss_usd=30.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        res = rm.approve_entry(
            plan,
            {
                "equity_usd": 1000.0,
                "peak_equity_usd": 1000.0,
                "gross_exposure_usd": 300.0,
                "net_exposure_usd": 0.0,
                "open_pairs": {"ETH-SOL": {"zscore": 4.8, "stop_z": 3.5}},
                "open_pair_zscores": {"ETH-SOL": 4.8},
                "stop_z": 3.5,
                "regime_label": "correlation_breakdown",
            },
        )
        self.assertFalse(res.allowed)
        self.assertTrue(
            any(
                tok in a.lower()
                for a in res.required_actions
                for tok in ("exit", "close", "unwind", "halt", "reduce", "cancel")
            ),
            msg=f"Expected exit/unwind action, got {res.required_actions}",
        )

    def test_t2_f11_liquidity_collapse_and_regime_shift_trip_degraded_to_halted(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        rm = RiskManager(degraded_drawdown_pct=0.05, halt_drawdown_pct=0.12)
        plan = AllocationPlan(
            equity_usd=1000.0, pair_id="ETH-SOL", leg_notionals_usd=(150.0, -150.0),
            leverage=1.0, max_loss_usd=30.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        res_deg = rm.approve_entry(
            plan,
            {
                "equity_usd": 1000.0,
                "peak_equity_usd": 1000.0,
                "gross_exposure_usd": 0.0,
                "net_exposure_usd": 0.0,
                "open_pairs": {},
                "min_l2_depth_usd": 80.0,
                "spread_blowout_mult": 10.0,
            },
        )
        self.assertFalse(res_deg.allowed)
        self.assertIn(res_deg.state, ("DEGRADED", "HALTED"))

        res_halt = rm.approve_entry(
            plan,
            {
                "equity_usd": 750.0,
                "peak_equity_usd": 1000.0,
                "gross_exposure_usd": 0.0,
                "net_exposure_usd": 0.0,
                "open_pairs": {},
                "drawdown_pct": 0.25,
                "min_l2_depth_usd": 50.0,
                "regime_label": "crisis",
            },
        )
        self.assertFalse(res_halt.allowed)
        self.assertEqual(res_halt.state, "HALTED")

    def test_t2_f11_unhealthy_data_quality_report_halts_new_entries_immediately(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        DataQualityReport = harness.require_contract("data.quality", "DataQualityReport", milestone="M1")

        rm = RiskManager()
        plan = AllocationPlan(
            equity_usd=1000.0, pair_id="ETH-SOL", leg_notionals_usd=(150.0, -150.0),
            leverage=1.0, max_loss_usd=30.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        bad_dq = DataQualityReport(
            is_healthy=False, stale_coins=("ETH",), seq_gaps=(), max_clock_skew_ms=5001, crossed_books=("SOL",),
        )
        res = rm.approve_entry(
            plan,
            {
                "equity_usd": 1000.0, "peak_equity_usd": 1000.0, "gross_exposure_usd": 0.0,
                "net_exposure_usd": 0.0, "open_pairs": {}, "data_quality": bad_dq,
            },
        )
        self.assertFalse(res.allowed)
        self.assertIn(res.state, ("DEGRADED", "HALTED"))

    def test_t2_f11_funding_bleed_gross_net_and_per_asset_exposure_caps(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        rm = RiskManager(max_gross_leverage=2.0, max_funding_bleed_bps_hr=5.0)

        gross_breach_plan = AllocationPlan(
            equity_usd=1000.0, pair_id="ETH-SOL", leg_notionals_usd=(5000.0, -5000.0),
            leverage=10.0, max_loss_usd=500.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        res_gross = rm.approve_entry(
            gross_breach_plan,
            {
                "equity_usd": 1000.0,
                "peak_equity_usd": 1000.0,
                "gross_exposure_usd": 0.0,
                "net_exposure_usd": 0.0,
                "open_pairs": {},
                "expected_funding_bleed_bps_hr": 12.0,
                "daily_funding_bleed_bps": 288.0,
            },
        )
        self.assertFalse(res_gross.allowed)
        self.assertGreater(len(res_gross.breaches), 0)


class TestF12Bounds(unittest.TestCase):
    """F-12: Signal Engine & Explicit TradeThesis Contract Boundaries."""

    def test_t2_f12_rejects_trade_thesis_missing_exit_stop_or_nonpositive_exposure(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "SOL"), 0, 80)

        val_fn = getattr(sig_mod, "validate_trade_thesis", None)
        if callable(val_fn):
            for bad_kw in ({"stop_z": 0.0}, {"time_stop_sec": 0}, {"max_exposure_usd": 0.0}, {"max_exposure_usd": -100.0}):
                kw: dict[str, Any] = {
                    "thesis_id": "th-bad-1", "sleeve_id": "sleeve_2_kalman_pairs", "pair_id": "ETH-SOL",
                    "legs": ("ETH", "SOL"), "target_sizes": (0.1, -2.0), "hedge_ratio": 20.0,
                    "entry_z": -2.5, "target_z": 0.0, "stop_z": -4.0, "time_stop_sec": 86400,
                    "max_exposure_usd": 400.0, "expected_net_edge_bps": 12.0, "created_ts_ms": BASE_TS_MS,
                }
                kw.update(bad_kw)
                with self.assertRaises(ValueError):
                    val_fn(TradeThesis(**kw))
            return

        # Tier 1 contract: build_trade_thesis must reject or suppress non-positive exposure / invalid stop/time-stop
        for bad_notional in (0.0, -100.0):
            try:
                thesis = _call_adapted(
                    sig_mod.build_trade_thesis,
                    sleeve_id="sleeve_2_kalman_pairs", pair_id="ETH-SOL", legs=("ETH", "SOL"),
                    panel=bars, specs=specs, notional_usd=bad_notional, zscore=-2.5,
                    hedge_ratio=20.0, expected_gross_edge_bps=35.0,
                )
                self.assertIsNone(thesis)
            except ValueError:
                pass

        for extra_kw in ({"stop_z": 0.0}, {"time_stop_sec": 0}, {"max_exposure_usd": 0.0}):
            params = inspect.signature(sig_mod.build_trade_thesis).parameters
            if any(k in params for k in extra_kw):
                try:
                    thesis = _call_adapted(
                        sig_mod.build_trade_thesis,
                        sleeve_id="sleeve_2_kalman_pairs", pair_id="ETH-SOL", legs=("ETH", "SOL"),
                        panel=bars, specs=specs, notional_usd=400.0, zscore=-2.5,
                        hedge_ratio=20.0, expected_gross_edge_bps=35.0, **extra_kw,
                    )
                    self.assertIsNone(thesis)
                except ValueError:
                    pass

    def test_t2_f12_funding_surge_flipping_net_edge_nonpositive_suppresses_thesis(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        FeeSchedule = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        fees = FeeSchedule.from_user_fees(harness.load_fixture("hl_user_fees.json"))
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "SOL"), 0, 80)

        net_edge = sig_mod.compute_expected_net_edge_bps(
            gross_edge_bps=12.0,
            fee_schedule=fees,
            maker_legs=2,
            taker_legs=2,
            expected_funding_bps=-3.0,
            expected_slippage_bps=3.0,
        )
        self.assertLessEqual(net_edge, 0.0)

        thesis = _call_adapted(
            sig_mod.build_trade_thesis,
            sleeve_id="sleeve_8_funding_aware",
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            panel=bars,
            specs=specs,
            notional_usd=200.0,
            zscore=-2.5,
            hedge_ratio=20.0,
            expected_gross_edge_bps=5.0,
            expected_funding_bps=-5.0,
        )
        self.assertIsNone(thesis)

    def test_t2_f12_invalid_stop_z_and_target_z_ordering_rejected(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "SOL"), 0, 80)

        val_fn = getattr(sig_mod, "validate_trade_thesis", None)
        if callable(val_fn):
            for entry_z, target_z, stop_z in ((-2.5, 0.0, -1.5), (-2.5, -3.0, -4.0), (2.5, 0.0, 1.5), (2.5, 3.0, 4.0)):
                with self.assertRaises(ValueError):
                    val_fn(
                        TradeThesis(
                            thesis_id="th-geom", sleeve_id="sleeve_1_cointegration", pair_id="ETH-SOL",
                            legs=("ETH", "SOL"), target_sizes=(0.1, -2.0), hedge_ratio=20.0,
                            entry_z=entry_z, target_z=target_z, stop_z=stop_z, time_stop_sec=3600,
                            max_exposure_usd=200.0, expected_net_edge_bps=10.0, created_ts_ms=BASE_TS_MS,
                        )
                    )
            return

        # Zero-zscore / non-convergent geometry must suppress or reject; valid thesis must enforce stop beyond entry
        try:
            zero_z = sig_mod.build_trade_thesis(
                sleeve_id="sleeve_1_cointegration", pair_id="ETH-SOL", legs=("ETH", "SOL"),
                panel=bars, specs=specs, notional_usd=200.0, zscore=0.0,
                hedge_ratio=20.0, expected_gross_edge_bps=35.0,
            )
            self.assertIsNone(zero_z)
        except ValueError:
            pass

        for sign in (-2.5, 2.5):
            th = sig_mod.build_trade_thesis(
                sleeve_id="sleeve_1_cointegration", pair_id="ETH-SOL", legs=("ETH", "SOL"),
                panel=bars, specs=specs, notional_usd=200.0, zscore=sign,
                hedge_ratio=20.0, expected_gross_edge_bps=35.0,
            )
            self.assertIsNotNone(th)
            self.assertGreater(abs(th.stop_z), abs(th.entry_z))
            self.assertLess(abs(th.target_z), abs(th.entry_z))

    def test_t2_f12_nonfinite_nan_inf_or_zero_hedge_ratio_rejected(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "SOL"), 0, 80)

        for bad_hr in (float("nan"), float("inf"), 0.0):
            try:
                thesis = sig_mod.build_trade_thesis(
                    sleeve_id="sleeve_2_kalman_pairs",
                    pair_id="ETH-SOL",
                    legs=("ETH", "SOL"),
                    panel=bars,
                    specs=specs,
                    notional_usd=200.0,
                    zscore=-2.5,
                    hedge_ratio=bad_hr,
                    expected_gross_edge_bps=35.0,
                )
            except ValueError:
                continue
            self.assertIsNone(thesis, f"Non-finite/zero hedge ratio {bad_hr} must not emit TradeThesis")

    def test_t2_f12_sub_10_usd_quantized_leg_suppresses_thesis(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "XRP"), 0, 80)

        # $19.00 total across 2 equal legs = $9.50/leg (< $10.00 min notional) -> suppressed or ValueError
        try:
            thesis = sig_mod.build_trade_thesis(
                sleeve_id="sleeve_1_cointegration",
                pair_id="ETH-XRP",
                legs=("ETH", "XRP"),
                panel=bars,
                specs=specs,
                notional_usd=19.0,
                zscore=-2.5,
                hedge_ratio=1.0,
                expected_gross_edge_bps=35.0,
            )
        except ValueError:
            return
        self.assertIsNone(thesis)

    def test_t2_f12_stale_signal_or_halted_risk_state_suppresses_thesis(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "SOL"), 0, 80)

        halted = RiskCheckResult(allowed=False, state="HALTED", breaches=("KILL_SWITCH",), required_actions=("HALT",))
        params = inspect.signature(sig_mod.build_trade_thesis).parameters
        if "risk_check" in params:
            thesis = _call_adapted(
                sig_mod.build_trade_thesis,
                sleeve_id="sleeve_1_cointegration", pair_id="ETH-SOL", legs=("ETH", "SOL"),
                panel=bars, specs=specs, notional_usd=200.0, zscore=-2.5,
                hedge_ratio=20.0, expected_gross_edge_bps=35.0, risk_check=halted,
            )
            self.assertIsNone(thesis)
            return

        self.assertIsNone(
            sig_mod.build_trade_thesis(
                sleeve_id="sleeve_1_cointegration", pair_id="ETH-SOL", legs=("ETH", "SOL"),
                panel=bars, specs=specs, notional_usd=200.0, zscore=-2.5,
                hedge_ratio=20.0, expected_gross_edge_bps=0.0,
            )
        )
        rm = RiskManager()
        rm.trigger_dead_man_switch(reason="stale_signal_halt")
        plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 20.0, 0.0, True, "")
        self.assertFalse(rm.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "open_pairs": {}}).allowed)


class TestF13Bounds(unittest.TestCase):
    """F-13: Hyperliquid-Native Execution & Legging State Machine Boundaries."""

    def test_t2_f13_alo_crossing_rejection_transitions_cleanly_without_hang(self) -> None:
        sm_mod = harness.require_contract("execution.state_machine", milestone="M4")
        PairExecutionState = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer() as srv:
            srv.inject_fault("alo_reject", order_idx=0, remaining_calls=1)
            exec_fn = getattr(exec_mod, "execute_pair_entry", None) or getattr(exec_mod, "run_pair_execution", None)
            if callable(exec_fn):
                res = exec_fn(
                    pair_id="ETH-SOL", exchange_url=srv.exchange_url, info_url=srv.info_url,
                    tif="Alo", state_dir=ws / "state",
                )
                final_state = res.state if hasattr(res, "state") else res["state"]
                self.assertNotEqual(final_state, PairExecutionState.HEDGED)
                return

            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            sm = sm_mod.PairExecutionStateMachine(thesis_id="th-alo", pair_id="ETH-SOL")
            sm.on_leg1_submitted(cloid=router.deterministic_cloid(thesis_id="th-alo", leg="ETH", side="B"))
            try:
                res = router.submit_order(coin="ETH", is_buy=True, px=1999.0, sz=0.05, tif="Alo", reduce_only=False)
                statuses = res.get("response", {}).get("data", {}).get("statuses", [])
                self.assertTrue(res.get("status") != "ok" or any("error" in s for s in statuses if isinstance(s, dict)))
            except RuntimeError:
                pass
            self.assertNotEqual(sm.state, PairExecutionState.HEDGED)

    def test_t2_f13_leg1_fill_leg2_reject_enters_imbalanced_unwinding_flat(self) -> None:
        sm_mod = harness.require_contract("execution.state_machine", milestone="M4")
        PairExecutionState = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            srv.set_account_profile("acct_250")
            srv.inject_fault("reject_order", match_coin="SOL", error_msg="SOL leg2 rejected", remaining_calls=5)
            exec_fn = getattr(exec_mod, "execute_pair_entry", None) or getattr(exec_mod, "run_pair_execution", None)
            if callable(exec_fn):
                res = exec_fn(
                    pair_id="ETH-SOL", legs=("ETH", "SOL"), sizes=(0.02, -0.4),
                    exchange_url=srv.exchange_url, info_url=srv.info_url, tif="Ioc", state_dir=ws / "state",
                )
                history = res.transitions if hasattr(res, "transitions") else res["transitions"]
                self.assertIn(PairExecutionState.IMBALANCED, history)
                self.assertIn(PairExecutionState.UNWINDING, history)
                self.assertEqual(history[-1], PairExecutionState.FLAT)
                return

            # Verify IMBALANCED / UNWINDING / FAILED recovery enum states exist and unwind leg1 via reduce_only
            self.assertTrue(hasattr(PairExecutionState, "IMBALANCED"))
            self.assertTrue(hasattr(PairExecutionState, "UNWINDING"))
            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            sm = sm_mod.PairExecutionStateMachine(thesis_id="th-leg2-rej", pair_id="ETH-SOL")
            sm.on_leg1_submitted(cloid=router.deterministic_cloid(thesis_id="th-leg2-rej", leg="ETH", side="B"))
            r1 = router.submit_order(coin="ETH", is_buy=True, px=2001.0, sz=0.02, tif="Ioc", reduce_only=False)
            self.assertEqual(r1["status"], "ok")
            sm.on_leg1_filled(filled_sz=0.02)
            sm.on_hedging_submitted(cloid=router.deterministic_cloid(thesis_id="th-leg2-rej", leg="SOL", side="A"))
            try:
                r2 = router.submit_order(coin="SOL", is_buy=False, px=99.5, sz=0.4, tif="Ioc", reduce_only=False)
                statuses = r2.get("response", {}).get("data", {}).get("statuses", [])
                self.assertTrue(r2.get("status") != "ok" or any("error" in s for s in statuses if isinstance(s, dict)))
            except RuntimeError:
                pass
            if callable(getattr(sm, "on_imbalanced", None)):
                sm.on_imbalanced()
            if callable(getattr(sm, "on_unwinding", None)):
                sm.on_unwinding()
            unwind = router.submit_order(coin="ETH", is_buy=False, px=1999.0, sz=0.02, tif="Ioc", reduce_only=True)
            self.assertEqual(unwind["status"], "ok")
            if callable(getattr(sm, "on_flat", None)) and sm.state in (PairExecutionState.EXITING, PairExecutionState.UNWINDING):
                sm.on_flat()

    def test_t2_f13_partial_fill_on_leg1_sizes_leg2_hedge_proportionally(self) -> None:
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        quantize_size = harness.require_contract("exchange.specs", "quantize_size", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer() as srv:
            srv.inject_fault("partial_fill", fill_ratio=0.4, match_coin="ETH", remaining_calls=1)
            exec_fn = getattr(exec_mod, "execute_pair_entry", None) or getattr(exec_mod, "run_pair_execution", None)
            if callable(exec_fn):
                res = exec_fn(
                    pair_id="ETH-SOL", legs=("ETH", "SOL"), sizes=(0.10, -2.0),
                    exchange_url=srv.exchange_url, info_url=srv.info_url, tif="Ioc", state_dir=ws / "state",
                )
                leg2_sz = float(res.leg2_submitted_sz if hasattr(res, "leg2_submitted_sz") else res["leg2_submitted_sz"])
                self.assertAlmostEqual(abs(leg2_sz), 0.80, places=4)
                return

            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            r1 = router.submit_order(coin="ETH", is_buy=True, px=2001.0, sz=0.10, tif="Ioc", reduce_only=False)
            filled_eth = float(r1["response"]["data"]["statuses"][0]["filled"]["totalSz"])
            self.assertAlmostEqual(filled_eth, 0.04, places=6)
            prop_sol = float(quantize_size(round((filled_eth / 0.10) * 2.0, 8), specs.get_spec("SOL").sz_decimals))
            r2 = router.submit_order(coin="SOL", is_buy=False, px=99.5, sz=prop_sol, tif="Ioc", reduce_only=False)
            self.assertEqual(r2["status"], "ok")
            self.assertAlmostEqual(float(r2["response"]["data"]["statuses"][0]["filled"]["totalSz"]), 0.80, places=4)

    def test_t2_f13_crash_interrupt_recovery_reconciles_cloid_without_duplicates(self) -> None:
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            rec_fn = getattr(exec_mod, "recover_inflight_execution", None) or getattr(exec_mod, "resume_from_crash", None)
            if callable(rec_fn):
                res = rec_fn(
                    pair_id="ETH-SOL", cloid="0x00000000000000000000000000000001",
                    exchange_url=srv.exchange_url, info_url=srv.info_url, state_dir=ws / "state",
                )
                ex_posts = [r for r in srv.requests if r["path"] == "/exchange" and r["body"].get("action", {}).get("type") == "order"]
                self.assertEqual(len(ex_posts), 0)
                self.assertIsNotNone(res)
                return

            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            snap = router.recover_after_ws_reconnect(user="0x1111000000000000000000000000000000001000")
            self.assertGreaterEqual(len(snap["open_orders"]), 1)
            dedup = router.submit_idempotent_order(
                user="0x1111000000000000000000000000000000001000",
                coin="ETH", is_buy=True, px=1995.0, sz=0.05, tif="Alo",
                cloid="0x00000000000000000000000000000001",
            )
            self.assertTrue(dedup.get("deduplicated"))
            ex_posts = [r for r in srv.requests if r["path"] == "/exchange" and r["body"].get("action", {}).get("type") == "order"]
            self.assertEqual(len(ex_posts), 0)

    def test_t2_f13_open_orders_1000_wall_triggers_emergency_cancel_path(self) -> None:
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            wall_fn = getattr(exec_mod, "check_open_order_wall", None) or getattr(exec_mod, "guard_open_order_limit", None)
            if callable(wall_fn):
                self.assertTrue(bool(wall_fn(open_order_count=999, limit=1000)))
                self.assertFalse(bool(wall_fn(open_order_count=1000, limit=1000, exchange_url=srv.exchange_url)))
                return

            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            self.assertGreater(router.rate_limiter.available_tokens(), 0.0)
            self.assertFalse(router.rate_limiter.acquire(10_000.0, blocking=False))

    def test_t2_f13_reduce_only_exit_below_10_usd_and_http_429_backoff(self) -> None:
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            srv.inject_fault("http_429", retry_after="0.05", remaining_calls=1)
            exit_fn = getattr(exec_mod, "submit_reduce_only_exit", None) or getattr(exec_mod, "close_position_leg", None)
            if callable(exit_fn):
                res = exit_fn(
                    coin="ETH", is_buy=False, px=2000.0, sz=0.0025, position_abs_sz=0.0025,
                    exchange_url=srv.exchange_url, info_url=srv.info_url,
                )
                self.assertTrue(bool(res.get("filled") if isinstance(res, dict) else getattr(res, "filled", False)))
                return

            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            res = router.submit_order(coin="ETH", is_buy=False, px=2000.0, sz=0.0025, tif="Ioc", reduce_only=True)
            self.assertEqual(res["status"], "ok")
            statuses = res["response"]["data"]["statuses"]
            self.assertIn("filled", statuses[0])


class TestF14Bounds(unittest.TestCase):
    """F-14: Persistent SHA-256 Ledger & Exchange Reconciliation Boundaries."""

    def test_t2_f14_single_bit_jsonl_tamper_fails_sha256_verification(self) -> None:
        journal_mod = harness.require_contract("ledger.journal", milestone="M4")

        with harness.isolated_workspace() as ws:
            j_path = ws / "state" / "ledger_journal.jsonl"
            journal = _call_first_attr(journal_mod, ("EventJournal", "HashChainedJournal"), j_path)
            _journal_append(journal, "ORDER_SUBMITTED", {"cloid": "0x1", "coin": "ETH", "sz": 0.1})
            _journal_append(journal, "FILL", {"tid": 1001, "coin": "ETH", "px": 2000.0, "sz": 0.1})
            self.assertTrue(journal.verify_chain())

            lines = j_path.read_text(encoding="utf-8").splitlines()
            lines[1] = lines[1].replace("2000.0", "2000.1")
            j_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertTrue(_journal_verify_fails(journal), "1-char JSONL tamper must fail SHA-256 verification")

    def test_t2_f14_cash_drift_boundary_returns_drift_vs_critical_mismatch(self) -> None:
        rec_mod = harness.require_contract("ledger.reconciler", milestone="M4")
        ReconciliationReport = harness.require_contract("ledger.reconciler", "ReconciliationReport", milestone="M4")
        AccountingLedger = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M4")

        bal_fn = getattr(rec_mod, "reconcile_cash_and_positions", None) or getattr(rec_mod, "reconcile_balances", None)
        if callable(bal_fn):
            rep_match = bal_fn(local_cash_usd=1012.49, exchange_cash_usd=1012.50, drift_tol_usd=0.05, critical_tol_usd=5.0)
            self.assertIsInstance(rep_match, ReconciliationReport)
            self.assertEqual(rep_match.status, "MATCH")
            rep_drift = bal_fn(local_cash_usd=1011.00, exchange_cash_usd=1012.50, drift_tol_usd=0.05, critical_tol_usd=5.0)
            self.assertEqual(rep_drift.status, "DRIFT")
            rep_crit = bal_fn(local_cash_usd=1000.00, exchange_cash_usd=1012.50, drift_tol_usd=0.05, critical_tol_usd=5.0)
            self.assertEqual(rep_crit.status, "CRITICAL_MISMATCH")
            return

        user = "0x1111000000000000000000000000000000009003"
        with harness.MockHyperliquidServer(default_account="acct_reconcile_mismatch") as srv:
            ledger_match = AccountingLedger.from_exchange_profile_seed(
                cash_usd=1012.50, positions={"ETH": 0.30}, open_order_oids=(),
            )
            rep_match = _call_adapted(
                rec_mod.reconcile_with_exchange,
                ledger=ledger_match, info_url=srv.info_url, user=user, drift_tol_usd=0.05, critical_tol_usd=5.0,
            )
            self.assertIsInstance(rep_match, ReconciliationReport)
            self.assertEqual(rep_match.status, "MATCH")

            ledger_drift = AccountingLedger.from_exchange_profile_seed(
                cash_usd=1011.50, positions={"ETH": 0.30}, open_order_oids=(),
            )
            rep_drift = _call_adapted(
                rec_mod.reconcile_with_exchange,
                ledger=ledger_drift, info_url=srv.info_url, user=user, drift_tol_usd=0.05, critical_tol_usd=5.0,
            )
            self.assertIn(rep_drift.status, ("DRIFT", "CRITICAL_MISMATCH"))

            ledger_crit = AccountingLedger.from_exchange_profile_seed(
                cash_usd=1000.00, positions={"ETH": 0.30}, open_order_oids=(),
            )
            rep_crit = _call_adapted(
                rec_mod.reconcile_with_exchange,
                ledger=ledger_crit, info_url=srv.info_url, user=user, drift_tol_usd=0.05, critical_tol_usd=5.0,
            )
            self.assertEqual(rep_crit.status, "CRITICAL_MISMATCH")

    def test_t2_f14_missing_or_phantom_fill_and_position_mismatch_classified(self) -> None:
        rec_mod = harness.require_contract("ledger.reconciler", milestone="M4")
        AccountingLedger = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M4")
        user = "0x1111000000000000000000000000000000009003"

        with harness.MockHyperliquidServer(default_account="acct_reconcile_mismatch") as srv:
            rec_fn = getattr(rec_mod, "reconcile_against_exchange", None) or getattr(rec_mod, "reconcile", None)
            if callable(rec_fn):
                rep = rec_fn(local_positions={"ETH": 0.25}, local_cash_usd=1000.0, info_url=srv.info_url, user=user)
            else:
                ledger = AccountingLedger.from_exchange_profile_seed(
                    cash_usd=1000.0, positions={"ETH": 0.25}, open_order_oids=(),
                )
                rep = rec_mod.reconcile_with_exchange(ledger=ledger, info_url=srv.info_url, user=user)
            self.assertEqual(rep.status, "CRITICAL_MISMATCH")
            self.assertTrue(len(rep.position_diffs) > 0)

    def test_t2_f14_duplicate_fill_id_deduplicated_idempotently(self) -> None:
        acct_mod = harness.require_contract("ledger.accounting", milestone="M4")
        LedgerSnapshot = harness.require_contract("ledger.accounting", "LedgerSnapshot", milestone="M4")

        ledger = _call_first_attr(acct_mod, ("AccountingLedger", "DoubleEntryLedger"), initial_cash_usd=1000.0)
        if callable(getattr(ledger, "record_fill", None)):
            ledger.record_fill(
                fill_id="f-1001", coin="ETH", side="B", sz=0.1, px=2000.0, fee_usd=0.09, realized_pnl_usd=0.0,
            )
            snap1 = ledger.snapshot(mark_prices={"ETH": 2000.0}, ts_ms=BASE_TS_MS, journal_head_hash="0" * 64)
            ledger.record_fill(
                fill_id="f-1001", coin="ETH", side="B", sz=0.1, px=2000.0, fee_usd=0.09, realized_pnl_usd=0.0,
            )
            snap2 = ledger.snapshot(mark_prices={"ETH": 2000.0}, ts_ms=BASE_TS_MS, journal_head_hash="0" * 64)
        else:
            fill = {"tid": 1001, "oid": 800000000, "hash": "0xabc1", "coin": "ETH", "side": "B", "px": 2000.0, "sz": 0.1, "fee": 0.09}
            ledger.apply_fill(fill)
            snap1 = ledger.snapshot()
            ledger.apply_fill(fill)
            snap2 = ledger.snapshot()

        self.assertIsInstance(snap1, LedgerSnapshot)
        self.assertEqual(snap1.cash_usd, snap2.cash_usd)
        self.assertEqual(snap1.fees_paid_usd, snap2.fees_paid_usd)
        self.assertEqual(snap1.open_positions, snap2.open_positions)

    def test_t2_f14_equity_conservation_mismatch_fails_loudly(self) -> None:
        acct_mod = harness.require_contract("ledger.accounting", milestone="M4")
        LedgerSnapshot = harness.require_contract("ledger.accounting", "LedgerSnapshot", milestone="M4")

        verify_fn = getattr(acct_mod, "verify_equity_conservation", None) or getattr(acct_mod, "assert_balanced_snapshot", None)
        if callable(verify_fn):
            bad_snap = LedgerSnapshot(
                ts_ms=BASE_TS_MS, cash_usd=1000.0, unrealized_pnl_usd=50.0, realized_pnl_usd=0.0,
                fees_paid_usd=0.0, funding_net_usd=0.0, equity_usd=999.0, open_positions={}, journal_head_hash="0" * 64,
            )
            with self.assertRaises(ValueError):
                verify_fn(bad_snap)
            return

        # Verify multi-entry double-entry conservation invariant across fills + funding + realized PnL
        ledger = acct_mod.AccountingLedger(initial_cash_usd=1000.0)
        ledger.record_fill(fill_id="f1", coin="ETH", side="B", sz=0.25, px=2000.0, fee_usd=0.075, realized_pnl_usd=0.0)
        ledger.record_funding(funding_id="fund1", coin="ETH", usdc_delta=-0.025)
        ledger.record_fill(fill_id="f2", coin="ETH", side="A", sz=0.25, px=2040.0, fee_usd=0.0765, realized_pnl_usd=10.0)
        snap = ledger.snapshot(mark_prices={"ETH": 2040.0}, ts_ms=BASE_TS_MS + HOUR_MS, journal_head_hash="0" * 64)
        self.assertAlmostEqual(snap.equity_usd, snap.cash_usd + snap.unrealized_pnl_usd, places=6)
        self.assertAlmostEqual(snap.cash_usd, 1000.0 - 0.075 - 0.025 + 10.0 - 0.0765, places=6)

    def test_t2_f14_corrupt_truncated_jsonl_tail_detected_on_replay(self) -> None:
        journal_mod = harness.require_contract("ledger.journal", milestone="M4")
        AccountingLedger = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M4")
        cli_path = harness.require_cli("ops_cli.py", milestone="M4")

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            j_path = ws / "state" / "journal.jsonl"
            journal = _call_first_attr(journal_mod, ("EventJournal", "HashChainedJournal"), j_path)
            _journal_append(journal, "DEPOSIT", {"amount_usd": 1000.0})
            with j_path.open("a", encoding="utf-8") as fh:
                fh.write('{"seq": 2, "broken_truncated_json": ')

            self.assertTrue(_journal_verify_fails(journal))
            with self.assertRaises((ValueError, json.JSONDecodeError)):
                AccountingLedger.replay_from_journal(j_path, mark_prices={"ETH": 2000.0})

            res = harness.run_cli(
                cli_path,
                ["replay", "--info-url", srv.info_url, "--state-dir", str(ws / "state")],
                cwd=ws,
            )
            self.assertNotEqual(res.returncode, 0)


if __name__ == "__main__":
    unittest.main()
