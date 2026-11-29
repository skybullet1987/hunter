"""
Tier 1 Opaque-Box E2E Tests: Capital, Sizing, Risk, Execution & SHA-256 Ledger (F-10..F-14).

Milestones:
- F-10, F-11: M3 (max dependency <= M3)
- F-12, F-13, F-14: M4 (max dependency <= M4)
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402


def _make_sample_bars(coins: tuple[str, ...], start_bar: int = 0, end_bar: int = 120) -> dict[str, list]:
    PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
    regimes = harness.load_fixture("hl_market_regimes.json")
    books = regimes["l2_books"]["normal"]
    out: dict[str, list] = {}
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


class TestTier1F10CapitalCompounding(unittest.TestCase):
    """Tier 1 happy-path tests for F-10: Capital, Leverage & Compounding Optimizer ($250-$5,000)."""

    def test_f10_allocation_plan_ladder_250_to_5000(self) -> None:
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        for equity in (250.0, 500.0, 1000.0, 2500.0, 5000.0):
            plan = sizing_mod.build_allocation_plan(
                equity_usd=equity,
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                weights=(-0.5, 0.5),
                expected_return_bps=28.0,
                spread_vol_bps=45.0,
                specs=specs,
            )
            self.assertIsInstance(plan, AllocationPlan)
            self.assertEqual(plan.equity_usd, equity)
            self.assertEqual(plan.pair_id, "ETH-SOL")
            self.assertTrue(plan.allowed, f"Expected allowed plan at ${equity}: {plan.reject_reason}")
            self.assertGreater(plan.leverage, 0.0)
            self.assertGreater(plan.max_loss_usd, 0.0)
            self.assertGreaterEqual(plan.correlation_penalty, 0.0)
            self.assertTrue(all(abs(n) >= 10.0 for n in plan.leg_notionals_usd))

    def test_f10_sizing_methods_kelly_vol_target_risk_parity_correlation(self) -> None:
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        k_small_vol = sizing_mod.fractional_kelly_leverage(expected_edge_bps=30.0, vol_bps=40.0, kelly_fraction=0.25, max_leverage=5.0)
        k_high_vol = sizing_mod.fractional_kelly_leverage(expected_edge_bps=30.0, vol_bps=80.0, kelly_fraction=0.25, max_leverage=5.0)
        self.assertGreater(k_small_vol, 0.0)
        self.assertLessEqual(k_small_vol, 5.0)
        self.assertGreater(k_small_vol, k_high_vol)

        vt = sizing_mod.vol_target_notional(equity_usd=1000.0, target_vol_annual=0.15, asset_vol_annual=0.30, max_leverage=3.0)
        self.assertGreater(vt, 0.0)
        self.assertLessEqual(vt, 3000.0)

        rp_weights = sizing_mod.risk_parity_weights({"ETH": 0.40, "SOL": 0.80})
        self.assertAlmostEqual(sum(rp_weights.values()), 1.0, places=6)
        self.assertGreater(rp_weights["ETH"], rp_weights["SOL"])

        corr_low = sizing_mod.correlation_adjusted_scale(avg_cross_corr=0.1)
        corr_high = sizing_mod.correlation_adjusted_scale(avg_cross_corr=0.8)
        self.assertGreater(corr_low, corr_high)

    def test_f10_compounding_scenarios_conservative_base_aggressive(self) -> None:
        comp_mod = harness.require_contract("portfolio.compounding", milestone="M3")
        results = comp_mod.simulate_compounding_scenarios(
            starting_capitals=(250.0, 1000.0, 5000.0),
            horizon_days=90,
            seed=42,
        )
        for scenario in ("conservative", "base", "aggressive"):
            self.assertIn(scenario, results)
            for cap in (250.0, 1000.0, 5000.0):
                row = results[scenario][cap]
                self.assertIn("terminal_median_usd", row)
                self.assertIn("p95_max_drawdown", row)
                self.assertIn("ruin_probability", row)
                self.assertGreaterEqual(row["ruin_probability"], 0.0)
                self.assertLessEqual(row["ruin_probability"], 1.0)
                self.assertTrue(math.isfinite(row["terminal_median_usd"]))
        self.assertGreaterEqual(
            results["aggressive"][1000.0]["p95_max_drawdown"],
            results["conservative"][1000.0]["p95_max_drawdown"],
        )

    def test_f10_empirical_min_viable_capital_with_min_notional(self) -> None:
        comp_mod = harness.require_contract("portfolio.compounding", milestone="M3")
        mvc = comp_mod.estimate_min_viable_capital(
            min_leg_notional_usd=10.0,
            legs_per_pair=2,
            max_concurrent_pairs=2,
            max_leverage=2.0,
            safety_buffer_mult=2.0,
        )
        self.assertGreaterEqual(mvc, 20.0)
        self.assertLessEqual(mvc, 5000.0)

    def test_f10_run_compounding_study_cli_and_artifact(self) -> None:
        cli_path = harness.require_cli("run_compounding_study.py", milestone="M3")
        doc_path = harness.require_artifact("docs/hyperliquid_rv/CAPITAL_AND_LEVERAGE_STUDY.md", milestone="M3")

        with harness.isolated_workspace() as ws:
            out_json = ws / "data" / "compounding_study.json"
            res = harness.run_cli(cli_path, ["--output-json", str(out_json)], cwd=ws)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertTrue(out_json.is_file())
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertIn("scenarios", data)
            self.assertIn("min_viable_capital_usd", data)

        doc_text = doc_path.read_text(encoding="utf-8")
        self.assertGreaterEqual(len(doc_text), 1000)
        for token in ("conservative", "base", "aggressive", "250", "5,000", "ruin"):
            self.assertRegex(doc_text, f"(?i){token}")


class TestTier1F11PortfolioRisk(unittest.TestCase):
    """Tier 1 happy-path tests for F-11: Portfolio Risk Manager & Circuit Breakers."""

    def test_f11_approve_entry_compliant_plan_running(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        DataQualityReport = harness.require_contract("data.quality", "DataQualityReport", milestone="M1")

        rm = RiskManager()
        plan = AllocationPlan(
            equity_usd=1000.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(-200.0, 200.0),
            leverage=0.4,
            max_loss_usd=30.0,
            correlation_penalty=0.1,
            allowed=True,
            reject_reason="",
        )
        dq = DataQualityReport(is_healthy=True, stale_coins=(), seq_gaps=(), max_clock_skew_ms=10, crossed_books=())
        state = {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "gross_exposure_usd": 0.0, "net_exposure_usd": 0.0, "open_pairs": {}, "data_quality": dq}
        res = rm.approve_entry(plan, state)
        self.assertIsInstance(res, RiskCheckResult)
        self.assertTrue(res.allowed)
        self.assertEqual(res.state, "RUNNING")
        self.assertEqual(res.breaches, ())

    def test_f11_enforces_gross_net_pair_and_asset_caps(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")

        rm = RiskManager(max_gross_leverage=2.0, max_net_fraction=0.25, max_pair_fraction=0.50, max_asset_fraction=0.50)
        oversized = AllocationPlan(
            equity_usd=1000.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(-1500.0, 1500.0),
            leverage=3.0,
            max_loss_usd=150.0,
            correlation_penalty=0.0,
            allowed=True,
            reject_reason="",
        )
        res = rm.approve_entry(oversized, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "gross_exposure_usd": 0.0, "net_exposure_usd": 0.0, "open_pairs": {}})
        self.assertFalse(res.allowed)
        self.assertGreaterEqual(len(res.breaches), 1)

    def test_f11_enforces_cross_pair_correlation_and_funding_bleed(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")

        rm = RiskManager(max_cross_pair_corr=0.75, max_funding_bleed_bps_hr=5.0)
        plan = AllocationPlan(
            equity_usd=1000.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(-150.0, 150.0),
            leverage=0.3,
            max_loss_usd=20.0,
            correlation_penalty=0.2,
            allowed=True,
            reject_reason="",
        )
        res_bad = rm.approve_entry(
            plan,
            {
                "equity_usd": 1000.0,
                "peak_equity_usd": 1000.0,
                "gross_exposure_usd": 300.0,
                "net_exposure_usd": 0.0,
                "open_pairs": {"BTC-ETH": {"corr": 0.90}},
                "expected_funding_bleed_bps_hr": 12.0,
            },
        )
        self.assertFalse(res_bad.allowed)
        self.assertGreaterEqual(len(res_bad.breaches), 1)

    def test_f11_transitions_degraded_and_halted_on_drawdown_or_stale_feed(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        DataQualityReport = harness.require_contract("data.quality", "DataQualityReport", milestone="M1")

        rm = RiskManager(degraded_drawdown_pct=0.05, halt_drawdown_pct=0.12)
        plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 15.0, 0.0, True, "")

        res_deg = rm.approve_entry(plan, {"equity_usd": 930.0, "peak_equity_usd": 1000.0, "gross_exposure_usd": 0.0, "net_exposure_usd": 0.0, "open_pairs": {}})
        self.assertIn(res_deg.state, ("DEGRADED", "HALTED"))

        stale_dq = DataQualityReport(is_healthy=False, stale_coins=("ETH",), seq_gaps=(), max_clock_skew_ms=0, crossed_books=())
        res_halt = rm.approve_entry(plan, {"equity_usd": 850.0, "peak_equity_usd": 1000.0, "gross_exposure_usd": 0.0, "net_exposure_usd": 0.0, "open_pairs": {}, "data_quality": stale_dq})
        self.assertFalse(res_halt.allowed)
        self.assertEqual(res_halt.state, "HALTED")

    def test_f11_dead_man_switch_triggers_flat_only_cancel_actions(self) -> None:
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")

        rm = RiskManager()
        rm.trigger_dead_man_switch(reason="heartbeat_timeout")
        plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 15.0, 0.0, True, "")
        res = rm.approve_entry(plan, {"equity_usd": 1000.0, "peak_equity_usd": 1000.0, "gross_exposure_usd": 0.0, "net_exposure_usd": 0.0, "open_pairs": {}})
        self.assertFalse(res.allowed)
        self.assertEqual(res.state, "HALTED")
        self.assertTrue(any("CANCEL" in a.upper() or "FLAT" in a.upper() for a in res.required_actions))


class TestTier1F12SignalsTradeThesis(unittest.TestCase):
    """Tier 1 happy-path tests for F-12: Signal Engine & Explicit TradeThesis Contract."""

    def test_f12_emit_valid_trade_thesis_all_fields(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "SOL"), 0, 120)

        thesis = sig_mod.build_trade_thesis(
            sleeve_id="sleeve_2_kalman_pairs",
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            panel=bars,
            specs=specs,
            notional_usd=400.0,
            zscore=-2.4,
            hedge_ratio=20.0,
            expected_gross_edge_bps=35.0,
        )
        self.assertIsInstance(thesis, TradeThesis)
        for field in (
            "thesis_id", "sleeve_id", "pair_id", "legs", "target_sizes",
            "hedge_ratio", "entry_z", "target_z", "stop_z", "time_stop_sec",
            "max_exposure_usd", "expected_net_edge_bps", "created_ts_ms",
        ):
            self.assertTrue(hasattr(thesis, field), f"Missing TradeThesis field: {field}")
        self.assertGreater(thesis.time_stop_sec, 0)
        self.assertGreater(thesis.max_exposure_usd, 0.0)
        self.assertGreater(thesis.expected_net_edge_bps, 0.0)
        self.assertGreater(thesis.created_ts_ms, 0)

    def test_f12_expected_net_edge_deducts_fees_funding_slippage(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        FeeSchedule = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")

        fees = FeeSchedule.from_user_fees(harness.load_fixture("hl_user_fees.json"))
        net_edge = sig_mod.compute_expected_net_edge_bps(
            gross_edge_bps=30.0,
            fee_schedule=fees,
            maker_legs=2,
            taker_legs=2,
            expected_funding_bps=-2.0,
            expected_slippage_bps=3.0,
        )
        # 2*1.5 + 2*4.5 = 12.0 bps fees -> 30 - 12 - 2 - 3 = 13.0 bps
        self.assertAlmostEqual(net_edge, 13.0, places=6)

    def test_f12_quantizes_target_sizes_via_m1_precision(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        quantize_size = harness.require_contract("exchange.specs", "quantize_size", milestone="M1")

        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "SOL", "XRP"), 0, 80)

        thesis = sig_mod.build_trade_thesis(
            sleeve_id="sleeve_1_cointegration",
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            panel=bars,
            specs=specs,
            notional_usd=400.0,
            zscore=2.3,
            hedge_ratio=20.0,
            expected_gross_edge_bps=32.0,
        )
        self.assertIsNotNone(thesis)
        for leg, sz in zip(thesis.legs, thesis.target_sizes):
            spec = specs.get_spec(leg)
            q_sz = float(quantize_size(abs(sz), spec.sz_decimals))
            self.assertAlmostEqual(abs(sz), q_sz, places=8)
            self.assertGreaterEqual(abs(sz) * bars[leg][-1].close, 10.0)

    def test_f12_supports_pairs_and_multi_leg_baskets(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("BTC", "ETH", "SOL"), 0, 80)

        basket_thesis = sig_mod.build_trade_thesis(
            sleeve_id="sleeve_9_multi_asset_basket",
            pair_id="BTC-ETH-SOL",
            legs=("BTC", "ETH", "SOL"),
            panel=bars,
            specs=specs,
            notional_usd=600.0,
            zscore=2.2,
            hedge_ratio=1.0,
            expected_gross_edge_bps=35.0,
            weights=(-0.5, 0.25, 0.25),
        )
        self.assertIsNotNone(basket_thesis)
        self.assertEqual(len(basket_thesis.legs), 3)
        self.assertEqual(len(basket_thesis.target_sizes), 3)

    def test_f12_suppresses_entry_when_net_edge_non_positive(self) -> None:
        sig_mod = harness.require_contract("execution.signals", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        bars = _make_sample_bars(("ETH", "SOL"), 0, 80)

        thesis = sig_mod.build_trade_thesis(
            sleeve_id="sleeve_1_cointegration",
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            panel=bars,
            specs=specs,
            notional_usd=400.0,
            zscore=2.1,
            hedge_ratio=20.0,
            expected_gross_edge_bps=4.0,  # below round-trip fee hurdle
        )
        self.assertIsNone(thesis)


class TestTier1F13ExecutionStateMachine(unittest.TestCase):
    """Tier 1 happy-path tests for F-13: Hyperliquid-Native Execution & Legging State Machine."""

    def test_f13_pair_execution_state_happy_path_lifecycle(self) -> None:
        sm_mod = harness.require_contract("execution.state_machine", milestone="M4")
        PairExecutionState = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")

        sm = sm_mod.PairExecutionStateMachine(thesis_id="th-001", pair_id="ETH-SOL")
        self.assertEqual(sm.state, PairExecutionState.INIT)
        sm.on_leg1_submitted(cloid="0x00000000000000000000000000000011")
        self.assertEqual(sm.state, PairExecutionState.LEG1_SUBMITTED)
        sm.on_leg1_filled(filled_sz=0.10)
        self.assertEqual(sm.state, PairExecutionState.LEG1_FILLED)
        sm.on_hedging_submitted(cloid="0x00000000000000000000000000000012")
        self.assertEqual(sm.state, PairExecutionState.HEDGING)
        sm.on_hedged(filled_sz=2.0)
        self.assertEqual(sm.state, PairExecutionState.HEDGED)
        sm.on_exiting()
        self.assertEqual(sm.state, PairExecutionState.EXITING)
        sm.on_flat()
        self.assertEqual(sm.state, PairExecutionState.FLAT)

    def test_f13_supports_alo_ioc_gtc_and_reduce_only(self) -> None:
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.MockHyperliquidServer() as srv:
            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            for tif in ("Alo", "Ioc", "Gtc"):
                res = router.submit_order(coin="ETH", is_buy=True, px=1990.0 if tif != "Ioc" else 2000.5, sz=0.05, tif=tif, reduce_only=False)
                self.assertEqual(res["status"], "ok")
            ro = router.submit_order(coin="ETH", is_buy=False, px=2000.0, sz=0.05, tif="Ioc", reduce_only=True)
            self.assertEqual(ro["status"], "ok")

            ex_reqs = [r["body"] for r in srv.requests if r["path"] == "/exchange" and r["body"].get("action", {}).get("type") == "order"]
            self.assertEqual(len(ex_reqs), 4)
            tifs_sent = [r["action"]["orders"][0]["t"]["limit"]["tif"] for r in ex_reqs]
            self.assertEqual(tifs_sent, ["Alo", "Ioc", "Gtc", "Ioc"])
            self.assertTrue(ex_reqs[-1]["action"]["orders"][0]["r"])

    def test_f13_deterministic_cloid_idempotency(self) -> None:
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            c1 = router.deterministic_cloid(thesis_id="th-123", leg="ETH", side="B")
            c2 = router.deterministic_cloid(thesis_id="th-123", leg="ETH", side="B")
            self.assertEqual(c1, c2)
            self.assertEqual(len(c1), 34)
            self.assertTrue(c1.startswith("0x"))

            # Existing cloid in acct_1000 openOrders must suppress duplicate submission
            existing_cloid = "0x00000000000000000000000000000001"
            res = router.submit_idempotent_order(
                user="0x1111000000000000000000000000000000001000",
                coin="ETH",
                is_buy=True,
                px=1995.0,
                sz=0.05,
                tif="Alo",
                cloid=existing_cloid,
            )
            self.assertTrue(res.get("deduplicated"))
            ex_posts = [r for r in srv.requests if r["path"] == "/exchange"]
            self.assertEqual(len(ex_posts), 0)

    def test_f13_funding_aware_leg_sequencing(self) -> None:
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        order = list(
            exec_mod.sequence_legs_by_funding(
                legs=("ETH", "SOL"),
                target_sizes=(-0.1, 2.0),
                funding_rates={"ETH": 0.0008, "SOL": 0.0008},
            )
        )
        self.assertEqual(len(order), 2)
        self.assertEqual(set(order), {"ETH", "SOL"})
        self.assertNotEqual(order[0], order[1])

        order_flipped = list(
            exec_mod.sequence_legs_by_funding(
                legs=("ETH", "SOL"),
                target_sizes=(-0.1, 2.0),
                funding_rates={"ETH": -0.0008, "SOL": -0.0008},
            )
        )
        self.assertEqual(order_flipped, list(reversed(order)))

    def test_f13_rate_limit_budget_and_ws_reconnect_recovery(self) -> None:
        exec_mod = harness.require_contract("execution.executor", milestone="M4")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            router = exec_mod.HyperliquidExecutor(specs=specs, exchange_url=srv.exchange_url, info_url=srv.info_url, testnet=True)
            snap = router.recover_after_ws_reconnect(user="0x1111000000000000000000000000000000001000")
            self.assertIn("open_orders", snap)
            self.assertIn("recent_fills", snap)
            self.assertGreaterEqual(len(snap["open_orders"]), 1)
            self.assertGreaterEqual(router.rate_limiter.available_tokens(), 0.0)


class TestTier1F14LedgerReconciler(unittest.TestCase):
    """Tier 1 happy-path tests for F-14: Persistent SHA-256 Ledger & Exchange Reconciliation."""

    def test_f14_append_only_sha256_hash_chained_jsonl(self) -> None:
        EventJournal = harness.require_contract("ledger.journal", "EventJournal", milestone="M4")
        with harness.isolated_workspace() as ws:
            jpath = ws / "state" / "journal.jsonl"
            journal = EventJournal(jpath)
            e1 = journal.append({"type": "DEPOSIT", "amount_usd": 1000.0})
            e2 = journal.append({"type": "FILL", "coin": "ETH", "sz": 0.25, "px": 2000.0, "fee_usd": 0.075})
            self.assertEqual(e2["prev_hash"], e1["entry_hash"])
            self.assertEqual(len(e2["entry_hash"]), 64)
            self.assertTrue(journal.verify_chain())

    def test_f14_double_entry_ledger_snapshot_conservation(self) -> None:
        AccountingLedger = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M4")
        LedgerSnapshot = harness.require_contract("ledger.accounting", "LedgerSnapshot", milestone="M4")

        ledger = AccountingLedger(initial_cash_usd=1000.0)
        ledger.record_fill(fill_id="f-1", coin="ETH", side="B", sz=0.25, px=2000.0, fee_usd=0.075, realized_pnl_usd=0.0)
        ledger.record_funding(funding_id="fund-1", coin="ETH", usdc_delta=-0.025)
        snap = ledger.snapshot(mark_prices={"ETH": 2020.0}, ts_ms=1700006400000, journal_head_hash="0" * 64)
        self.assertIsInstance(snap, LedgerSnapshot)
        self.assertAlmostEqual(snap.realized_pnl_usd, 0.0, places=6)
        self.assertAlmostEqual(snap.unrealized_pnl_usd, 5.0, places=6)
        self.assertAlmostEqual(snap.cash_usd, 999.90, places=6)
        self.assertAlmostEqual(snap.equity_usd, 1004.90, places=6)
        self.assertAlmostEqual(snap.equity_usd, snap.cash_usd + snap.unrealized_pnl_usd, places=6)
        self.assertAlmostEqual(snap.fees_paid_usd, 0.075, places=6)
        self.assertAlmostEqual(snap.funding_net_usd, -0.025, places=6)

    def test_f14_deterministic_journal_replay_parity(self) -> None:
        EventJournal = harness.require_contract("ledger.journal", "EventJournal", milestone="M4")
        AccountingLedger = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M4")

        with harness.isolated_workspace() as ws:
            jpath = ws / "state" / "replay_journal.jsonl"
            journal = EventJournal(jpath)
            journal.append({"type": "DEPOSIT", "amount_usd": 1000.0})
            journal.append({"type": "FILL", "fill_id": "1", "coin": "ETH", "side": "B", "sz": 0.25, "px": 2000.0, "fee_usd": 0.075, "realized_pnl_usd": 0.0})
            journal.append({"type": "FUNDING", "funding_id": "1", "coin": "ETH", "usdc_delta": -0.025})

            snap1 = AccountingLedger.replay_from_journal(jpath, mark_prices={"ETH": 2010.0})
            snap2 = AccountingLedger.replay_from_journal(jpath, mark_prices={"ETH": 2010.0})
            self.assertEqual(snap1, snap2)

    def test_f14_reconciler_match_against_mock_server(self) -> None:
        reconcile_mod = harness.require_contract("ledger.reconciler", milestone="M4")
        ReconciliationReport = harness.require_contract("ledger.reconciler", "ReconciliationReport", milestone="M4")
        AccountingLedger = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M4")

        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            ledger = AccountingLedger.from_exchange_profile_seed(
                cash_usd=1000.0,
                positions={"ETH": 0.25, "SOL": -5.0},
                open_order_oids=(800000001,),
            )
            rep = reconcile_mod.reconcile_with_exchange(
                ledger=ledger,
                info_url=srv.info_url,
                user="0x1111000000000000000000000000000000001000",
            )
            self.assertIsInstance(rep, ReconciliationReport)
            self.assertEqual(rep.status, "MATCH")
            self.assertLess(abs(rep.cash_diff_usd), 1e-6)
            self.assertEqual(len(rep.position_diffs), 0)
            self.assertEqual(len(rep.open_order_diffs), 0)

    def test_f14_ops_cli_status_reconcile_and_replay(self) -> None:
        ops_cli = harness.require_cli("ops_cli.py", milestone="M4")
        with harness.isolated_workspace() as ws:
            with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
                for subcmd in ("status", "reconcile", "replay"):
                    res = harness.run_cli(
                        ops_cli,
                        [subcmd, "--info-url", srv.info_url, "--state-dir", str(ws / "state")],
                        cwd=ws,
                    )
                    self.assertEqual(res.returncode, 0, msg=f"{subcmd} failed: {res.stderr}")


if __name__ == "__main__":
    unittest.main()
