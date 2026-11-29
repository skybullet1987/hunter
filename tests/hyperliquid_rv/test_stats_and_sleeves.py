"""M2-A pure-stdlib unit & integration test suite (F-05 universe, F-06 stats & regimes)."""

from __future__ import annotations

import ast
import copy
import json
import math
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.data.pit_store import PitBar, PitStore  # noqa: E402
from src.hyperliquid_rv.exchange.specs import AssetSpec, ExchangeSpecsRegistry, FeeSchedule  # noqa: E402
from src.hyperliquid_rv.research.regimes import (  # noqa: E402
    AdaptiveThresholdConfig,
    BpvConfig,
    CorrelationBreakdownConfig,
    HmmConfig,
    OnlineGaussianHmmFilter,
    REGIME_CORRELATION_BREAKDOWN,
    REGIME_CRISIS_JUMP,
    compute_adaptive_thresholds,
    compute_causal_bpv_series,
    compute_causal_correlation_series,
    detect_regime,
    detect_regimes,
    evaluate_regime,
    evaluate_regimes,
)
from src.hyperliquid_rv.research.stats import (  # noqa: E402
    KalmanHedgeRatioFilter,
    adf_test,
    align_pit_panel,
    analyze_candidate,
    bayesian_shrinkage_hedge_ratio,
    cholesky_spd,
    engle_granger_test,
    extract_pca_residuals,
    fit_causal_pca_model,
    generalized_eigen_symmetric,
    hurst_exponent,
    johansen_test,
    kalman_hedge_ratio_series,
    kpss_test,
    mat_mul,
    mat_transpose,
    ols_hedge_ratio,
    ou_half_life,
    pca_factor_residuals,
    rolling_ols_hedge_ratios,
    run_kalman_hedge_ratio,
    score_pca_residuals,
    svd_thin,
    symmetric_jacobi_eigen,
    tls_hedge_ratio,
    variance_ratio,
    variance_ratio_test,
)
from src.hyperliquid_rv.research.backtest_sim import (  # noqa: E402
    BacktestConfig,
    BacktestTradeRecord,
    SimulatedFill,
    check_margin_and_liquidation,
    estimate_l2_slippage,
    evaluate_liquidation_state,
    run_pair_backtest,
    simulate_order_fill,
    simulate_pair_trade,
    simulate_signals_backtest,
    validate_sim_fill,
)
from src.hyperliquid_rv.research.sleeves import (  # noqa: E402
    SleeveSignal,
    SleeveSpec,
    _prepare_causal_data,
    evaluate_funding_aware_sleeve,
    filter_signal_by_fee_hurdle,
    generate_all_sleeve_signals,
    generate_signals,
    generate_sleeve_signals,
    get_sleeve_spec,
    list_all_sleeve_ids,
    list_baseline_sleeve_ids,
    list_rv_sleeve_ids,
    resolve_sleeve_id,
    validate_sleeve_signal,
)
from src.hyperliquid_rv.research.universe import (  # noqa: E402
    PairCandidate,
    _map_asset_ctxs,
    build_basket_candidate,
    classify_asset_metadata,
    discover_baskets,
    discover_candidates,
    discover_pairs,
    evaluate_universe,
    rank_candidates,
    screen_universe,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402


FIXTURES_DIR = REPO_ROOT / "tests" / "hyperliquid_rv" / "e2e" / "fixtures"
LIVE_PIT_DB = REPO_ROOT / "data" / "hyperliquid_rv" / "pit_store.sqlite"
BASE_TS_MS = 1_700_002_800_000
HOUR_MS = 3_600_000


def _load_fixture(name: str):
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def _build_fixture_panel(
    coins: tuple[str, ...],
    start_bar: int = 0,
    end_bar: int = 299,
    *,
    aliases: dict[str, str] | None = None,
    volume_overrides: dict[str, float] | None = None,
) -> dict[str, list[PitBar]]:
    regimes = _load_fixture("hl_market_regimes.json")
    books = regimes["l2_books"]["normal"]
    panel: dict[str, list[PitBar]] = {}
    for coin in coins:
        src = (aliases or {}).get(coin, coin)
        candles = regimes["candles"][src]
        fundings = regimes["funding_history"][src]
        book = books.get(src) or books["ETH"]
        bids = book["levels"][0]
        asks = book["levels"][1]
        bid_depth = sum(float(x["px"]) * float(x["sz"]) for x in bids[:5])
        ask_depth = sum(float(x["px"]) * float(x["sz"]) for x in asks[:5])
        ref_bid = float(bids[0]["px"])
        ref_ask = float(asks[0]["px"])
        half_rel = max(0.0001, (ref_ask - ref_bid) / max(1e-9, ref_bid + ref_ask))

        bars: list[PitBar] = []
        for idx in range(start_bar, end_bar + 1):
            c = candles[idx]
            f = fundings[idx]
            px = float(c["c"])
            bar_close = int(c["T"]) + 1
            vlm = volume_overrides[coin] if (volume_overrides and coin in volume_overrides) else float(c["v"])
            bars.append(
                PitBar(
                    ts_ms=int(c["t"]),
                    coin=coin,
                    open=float(c["o"]),
                    high=float(c["h"]),
                    low=float(c["l"]),
                    close=px,
                    volume=vlm,
                    mark_px=px,
                    oracle_px=px,
                    funding_rate=float(f["fundingRate"]),
                    open_interest=50_000.0,
                    best_bid=px * (1.0 - half_rel),
                    best_ask=px * (1.0 + half_rel),
                    bid_depth_usd=bid_depth,
                    ask_depth_usd=ask_depth,
                    event_ts_ms=bar_close,
                    receipt_ts_ms=bar_close + 25,
                )
            )
        panel[coin] = bars
    return panel


def _make_synth_future_bars(
    ref_bars: list[PitBar],
    coin: str,
    start_idx: int,
    end_idx: int,
    *,
    base_px: float = 12.0,
    phase_scale: float = 0.005,
) -> list[PitBar]:
    return [
        PitBar(
            ref_bars[idx].ts_ms,
            coin,
            base_px,
            base_px * 1.01,
            base_px * 0.99,
            base_px * (1.0 + phase_scale * math.sin(idx + 0.1 * len(coin))),
            5e3,
            base_px,
            base_px,
            0.0,
            1e5,
            base_px * 0.999,
            base_px * 1.001,
            5e4,
            5e4,
            ref_bars[idx].event_ts_ms,
            ref_bars[idx].receipt_ts_ms,
        )
        for idx in range(start_idx, end_idx + 1)
    ]


class TestF05UniverseDiscovery(unittest.TestCase):
    """F-05: Dynamic Pair & Multi-Leg Basket Discovery."""

    def test_pair_candidate_interface_contract(self) -> None:
        cand = PairCandidate("BTC-ETH", ("BTC", "ETH"), (0.5, -0.5), 0.9, 0.01, 10.0, 1e8, 0.05, True)
        self.assertEqual(cand.pair_id, "BTC-ETH")
        self.assertEqual(cand.legs, ("BTC", "ETH"))
        self.assertEqual(cand.weights, (0.5, -0.5))
        self.assertTrue(cand.eligible)

        tax = classify_asset_metadata(["BTC", "ARB", "UNKNOWN_TICKER"])
        self.assertNotEqual(tax["BTC"], tax["ARB"])
        self.assertEqual(tax["UNKNOWN_TICKER"].sector, "other")

    def test_excludes_delisted_and_only_isolated_policy(self) -> None:
        perp_meta, asset_ctxs = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel = _build_fixture_panel(
            ("BTC", "ETH", "SOL", "XRP", "MATIC", "XTEN"),
            0,
            299,
            aliases={"MATIC": "ETH", "XTEN": "XRP"},
        )
        screened_default = screen_universe(specs=specs, asset_ctxs=asset_ctxs, panel=panel)
        coins_default = {a.coin for a in screened_default}
        self.assertNotIn("MATIC", coins_default)
        self.assertNotIn("XTEN", coins_default)
        self.assertTrue({"BTC", "ETH", "SOL", "XRP"}.issubset(coins_default))

        screened_iso = screen_universe(specs=specs, asset_ctxs=asset_ctxs, panel=panel, include_isolated=True)
        coins_iso = {a.coin for a in screened_iso}
        self.assertNotIn("MATIC", coins_iso)
        self.assertIn("XTEN", coins_iso)

    def test_adv_oi_spread_and_min_bars_screening(self) -> None:
        perp_meta, asset_ctxs = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel = _build_fixture_panel(
            ("ETH", "SOL", "THIN"),
            0,
            299,
            aliases={"THIN": "SOL"},
            volume_overrides={"THIN": 1.0},
        )
        # Wide spread injection on SOL
        sol_last = panel["SOL"][-1]
        panel["SOL"][-1] = PitBar(
            ts_ms=sol_last.ts_ms,
            coin="SOL",
            open=sol_last.open,
            high=sol_last.high,
            low=sol_last.low,
            close=sol_last.close,
            volume=sol_last.volume,
            mark_px=sol_last.mark_px,
            oracle_px=sol_last.oracle_px,
            funding_rate=sol_last.funding_rate,
            open_interest=10.0,
            best_bid=sol_last.close * 0.98,
            best_ask=sol_last.close * 1.02,
            bid_depth_usd=500.0,
            ask_depth_usd=500.0,
            event_ts_ms=sol_last.event_ts_ms,
            receipt_ts_ms=sol_last.receipt_ts_ms,
        )
        screened = screen_universe(specs=specs, asset_ctxs=asset_ctxs, panel=panel, min_adv_usd=100_000.0)
        coins = {a.coin for a in screened}
        self.assertIn("ETH", coins)
        self.assertNotIn("THIN", coins)
        self.assertNotIn("SOL", coins)

    def test_pairs_vs_baskets_scoring_and_weight_neutrality(self) -> None:
        perp_meta, asset_ctxs = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP", "SPUR1", "SPUR2"), 0, 299)
        pairs = discover_pairs(specs=specs, asset_ctxs=asset_ctxs, panel=panel, as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS)
        eth_sol = next(c for c in pairs if set(c.legs) == {"ETH", "SOL"})
        spur = next(c for c in pairs if set(c.legs) == {"SPUR1", "SPUR2"})
        self.assertTrue(eth_sol.eligible)
        self.assertFalse(spur.eligible)
        self.assertGreater(eth_sol.score, spur.score)

        baskets = discover_baskets(specs=specs, asset_ctxs=asset_ctxs, panel=panel, as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS)
        elig_b = [b for b in baskets if b.eligible]
        self.assertGreaterEqual(len(elig_b), 1)
        for b in elig_b:
            self.assertGreaterEqual(len(b.legs), 3)
            self.assertEqual(len(b.weights), len(b.legs))
            self.assertLessEqual(abs(sum(b.weights)), 1e-12)
            self.assertAlmostEqual(sum(abs(w) for w in b.weights), 1.0, places=6)

        c1 = PairCandidate("BTC-ETH", ("BTC", "ETH"), (0.5, -0.5), 1.25, 0.01, 8.0, 50_000_000.0, 0.2, True)
        c2 = PairCandidate("ETH-SOL", ("ETH", "SOL"), (0.5, -0.5), 1.25, 0.01, 8.0, 50_000_000.0, 0.2, True)
        self.assertEqual([x.pair_id for x in rank_candidates([c1, c2])], [x.pair_id for x in rank_candidates([c2, c1])])

    def test_causal_pit_invariance_universe_screening(self) -> None:
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        regimes = _load_fixture("hl_market_regimes.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit_univ.sqlite")
            cutoff_t = int(regimes["candles"]["ETH"][99]["T"]) + 1
            rows = []
            for coin in ("BTC", "ETH", "SOL"):
                for idx, c in enumerate(regimes["candles"][coin][:120]):
                    close_ts = int(c["T"]) + 1
                    vol = "10.0" if (coin == "SOL" and idx < 100) else ("10000000.0" if coin == "SOL" else c["v"])
                    rows.append(
                        {
                            "interval": "1h",
                            "coin": coin,
                            "t": int(c["t"]),
                            "T": int(c["T"]),
                            "o": c["o"],
                            "h": c["h"],
                            "l": c["l"],
                            "c": c["c"],
                            "v": vol,
                            "n": 50,
                            "bar_close_ts_ms": close_ts,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": close_ts + 10,
                        }
                    )
            store.upsert_candles(rows)
            before = discover_candidates(store, specs, as_of_ts_ms=cutoff_t)

            # Mutate future SOL bar > cutoff_t
            c_fut = regimes["candles"]["SOL"][119]
            store.upsert_candles(
                [
                    {
                        "interval": "1h",
                        "coin": "SOL",
                        "t": int(c_fut["t"]),
                        "T": int(c_fut["T"]),
                        "o": c_fut["o"],
                        "h": c_fut["h"],
                        "l": c_fut["l"],
                        "c": "9999.0",
                        "v": "999999999.0",
                        "n": 9999,
                        "bar_close_ts_ms": int(c_fut["T"]) + 1,
                        "event_ts_ms": int(c_fut["T"]) + 1,
                        "receipt_ts_ms": int(c_fut["T"]) + 11,
                    }
                ]
            )
            after = discover_candidates(store, specs, as_of_ts_ms=cutoff_t)
            self.assertEqual(before, after)

    def test_live_pit_store_smoke_universe_discovery(self) -> None:
        if not LIVE_PIT_DB.is_file():
            self.skipTest("data/hyperliquid_rv/pit_store.sqlite not present")
        store = PitStore(LIVE_PIT_DB)
        # Verify both current window and historical 60-day-ago window without L2/ctx snapshots
        pairs_now = discover_pairs(store=store, coins=("BTC", "ETH", "SOL", "AVAX", "LINK"), interval="1h", as_of_ts_ms=1795107600000)
        baskets_now = discover_baskets(store=store, coins=("BTC", "ETH", "SOL", "AVAX", "LINK"), interval="1h", as_of_ts_ms=1795107600000)
        pairs_60d = discover_pairs(store=store, coins=("BTC", "ETH", "SOL", "AVAX", "LINK"), interval="1h", as_of_ts_ms=1789923600000)
        self.assertGreaterEqual(len(pairs_now), 10)
        self.assertGreaterEqual(len(baskets_now), 1)
        self.assertGreaterEqual(len(pairs_60d), 10)

    def test_pit_store_default_as_of_none_discovery_works(self) -> None:
        regimes = _load_fixture("hl_market_regimes.json")
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit_default_none.sqlite")
            rows = []
            for coin in ("BTC", "ETH", "SOL"):
                for c in regimes["candles"][coin][:80]:
                    close_ts = int(c["T"]) + 1
                    rows.append(
                        {
                            "interval": "1h",
                            "coin": coin,
                            "t": int(c["t"]),
                            "T": int(c["T"]),
                            "o": c["o"],
                            "h": c["h"],
                            "l": c["l"],
                            "c": c["c"],
                            "v": str(float(c["v"]) * 10.0) if coin == "XRP" else c["v"],
                            "n": 50,
                            "bar_close_ts_ms": close_ts,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": close_ts + 10,
                        }
                    )
            store.upsert_candles(rows)
            univ = evaluate_universe(store=store, specs=specs)
            self.assertGreaterEqual(len(univ), 3)
            pairs = discover_pairs(store=store, specs=specs, coins=("BTC", "ETH"))
            self.assertEqual(len(pairs), 1)
            self.assertGreater(pairs[0].history_bars, 0)

    def test_map_asset_ctxs_positional_mismatch_guard(self) -> None:
        specs = {
            "BTC": AssetSpec("BTC", 0, "perp", "", 5, 40, False, False, 0),
            "SPOOF": AssetSpec("SPOOF", 1, "perp", "", 3, 20, False, False, 0),
            "RAWPOS": AssetSpec("RAWPOS", 2, "perp", "", 3, 20, False, False, 0),
        }
        ctxs = [
            {"coin": "BTC", "dayNtlVlm": "500000000"},
            {"coin": "OTHER", "dayNtlVlm": "100000"},
            {"dayNtlVlm": "250000", "openInterest": "1000"},
        ]
        mapped = _map_asset_ctxs(ctxs, specs)
        self.assertIn("BTC", mapped)
        self.assertNotIn("SPOOF", mapped)
        self.assertIn("RAWPOS", mapped)
        self.assertEqual(mapped["RAWPOS"]["dayNtlVlm"], "250000")

    def test_nonfinite_l2_depth_oi_crossed_book_and_short_history_guards(self) -> None:
        base_panel = _build_fixture_panel(("ETH", "SOL"), 0, 79)

        def _override_last(bars: list[PitBar], coin: str, **kw: float) -> list[PitBar]:
            b = bars[-1]
            data = {
                "ts_ms": b.ts_ms,
                "coin": coin,
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "mark_px": b.mark_px,
                "oracle_px": b.oracle_px,
                "funding_rate": b.funding_rate,
                "open_interest": b.open_interest,
                "best_bid": b.best_bid,
                "best_ask": b.best_ask,
                "bid_depth_usd": b.bid_depth_usd,
                "ask_depth_usd": b.ask_depth_usd,
                "event_ts_ms": b.event_ts_ms,
                "receipt_ts_ms": b.receipt_ts_ms,
            }
            data.update(kw)
            return list(bars[:-1]) + [PitBar(**data)]

        bad_panel = {
            "NAN_BDEP": _override_last([PitBar(b.ts_ms, "NAN_BDEP", b.open, b.high, b.low, b.close, b.volume, b.mark_px, b.oracle_px, b.funding_rate, b.open_interest, b.best_bid, b.best_ask, b.bid_depth_usd, b.ask_depth_usd, b.event_ts_ms, b.receipt_ts_ms) for b in base_panel["ETH"]], "NAN_BDEP", bid_depth_usd=float("nan")),
            "INF_DEP": _override_last([PitBar(b.ts_ms, "INF_DEP", b.open, b.high, b.low, b.close, b.volume, b.mark_px, b.oracle_px, b.funding_rate, b.open_interest, b.best_bid, b.best_ask, b.bid_depth_usd, b.ask_depth_usd, b.event_ts_ms, b.receipt_ts_ms) for b in base_panel["ETH"]], "INF_DEP", bid_depth_usd=float("inf"), ask_depth_usd=float("inf")),
            "NAN_OI": _override_last([PitBar(b.ts_ms, "NAN_OI", b.open, b.high, b.low, b.close, b.volume, b.mark_px, b.oracle_px, b.funding_rate, b.open_interest, b.best_bid, b.best_ask, b.bid_depth_usd, b.ask_depth_usd, b.event_ts_ms, b.receipt_ts_ms) for b in base_panel["ETH"]], "NAN_OI", open_interest=float("nan")),
            "CROSSED": _override_last([PitBar(b.ts_ms, "CROSSED", b.open, b.high, b.low, b.close, b.volume, b.mark_px, b.oracle_px, b.funding_rate, b.open_interest, b.best_bid, b.best_ask, b.bid_depth_usd, b.ask_depth_usd, b.event_ts_ms, b.receipt_ts_ms) for b in base_panel["ETH"]], "CROSSED", best_bid=3100.0, best_ask=3090.0),
        }
        res = {a.coin: a for a in evaluate_universe(panel=bad_panel)}
        self.assertFalse(res["NAN_BDEP"].eligible)
        self.assertIn("invalid_l2_depth", res["NAN_BDEP"].exclusion_reasons)
        self.assertTrue(math.isfinite(res["NAN_BDEP"].book_depth_usd))

        self.assertFalse(res["INF_DEP"].eligible)
        self.assertIn("invalid_l2_depth", res["INF_DEP"].exclusion_reasons)
        self.assertTrue(math.isfinite(res["INF_DEP"].book_depth_usd))

        self.assertFalse(res["NAN_OI"].eligible)
        self.assertIn("invalid_oi", res["NAN_OI"].exclusion_reasons)

        self.assertFalse(res["CROSSED"].eligible)
        self.assertIn("crossed_book", res["CROSSED"].exclusion_reasons)

        # min_history_bars < 12 must not raise uncaught StatsError
        short_panel = {
            "BTC": base_panel["ETH"][:8],
            "ETH": base_panel["ETH"][:8],
            "SOL": base_panel["SOL"][:8],
        }
        short_pairs = discover_pairs(panel=short_panel, min_history_bars=5)
        self.assertGreaterEqual(len(short_pairs), 1)
        for p in short_pairs:
            self.assertFalse(p.eligible)
            self.assertIn("insufficient_aligned_bars", p.exclusion_reasons)
        short_basket = build_basket_candidate(("BTC", "ETH", "SOL"), panel=short_panel, min_history_bars=5)
        self.assertFalse(short_basket.eligible)
        self.assertIn("insufficient_aligned_bars", short_basket.exclusion_reasons)

    def test_l2_future_snapshot_leak_guard_as_of_none_vs_effective_cutoff(self) -> None:
        regimes = _load_fixture("hl_market_regimes.json")
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit_l2_future_leak.sqlite")
            rows = []
            max_ts = 0
            for c in regimes["candles"]["BTC"][:60]:
                close_ts = int(c["T"]) + 1
                rcpt_ts = close_ts + 10
                max_ts = max(max_ts, close_ts, rcpt_ts)
                rows.append(
                    {
                        "interval": "1h",
                        "coin": "BTC",
                        "t": int(c["t"]),
                        "T": int(c["T"]),
                        "o": c["o"],
                        "h": c["h"],
                        "l": c["l"],
                        "c": c["c"],
                        "v": c["v"],
                        "n": 50,
                        "bar_close_ts_ms": close_ts,
                        "event_ts_ms": close_ts,
                        "receipt_ts_ms": rcpt_ts,
                    }
                )
            store.upsert_candles(rows)

            fut_l2_ts = max_ts + 40 * HOUR_MS
            store.upsert_l2_snapshots(
                [
                    {
                        "coin": "BTC",
                        "ts_ms": fut_l2_ts,
                        "best_bid": 50000.0,
                        "best_ask": 50050.0,
                        "bid_depth_usd": 50.0,
                        "ask_depth_usd": 50.0,
                        "event_ts_ms": fut_l2_ts,
                        "receipt_ts_ms": fut_l2_ts + 5,
                    }
                ]
            )

            res_none = evaluate_universe(store, specs, as_of_ts_ms=None)
            res_explicit = evaluate_universe(store, specs, as_of_ts_ms=max_ts)
            self.assertEqual(res_none, res_explicit)
            self.assertEqual(len(res_none), 1)
            self.assertTrue(res_none[0].eligible)
            self.assertFalse(res_none[0].has_causal_l2)
            self.assertNotIn("thin_book", res_none[0].exclusion_reasons)

    def test_evaluate_universe_vs_discover_pairs_and_baskets_l2_consistency(self) -> None:
        regimes = _load_fixture("hl_market_regimes.json")
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit_l2_consistency.sqlite")
            rows = []
            max_close_ts = 0
            max_ts = 0
            last_close_by_coin: dict[str, float] = {}
            for coin in ("BTC", "ETH", "SOL", "XRP"):
                for c in regimes["candles"][coin][:80]:
                    close_ts = int(c["T"]) + 1
                    rcpt_ts = close_ts + 25
                    max_close_ts = max(max_close_ts, close_ts)
                    max_ts = max(max_ts, rcpt_ts)
                    last_close_by_coin[coin] = float(c["c"])
                    rows.append(
                        {
                            "interval": "1h",
                            "coin": coin,
                            "t": int(c["t"]),
                            "T": int(c["T"]),
                            "o": c["o"],
                            "h": c["h"],
                            "l": c["l"],
                            "c": c["c"],
                            "v": str(float(c["v"]) * 10.0) if coin == "XRP" else c["v"],
                            "n": 50,
                            "bar_close_ts_ms": close_ts,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": rcpt_ts,
                        }
                    )
            store.upsert_candles(rows)

            # L2 arrives after last bar_close_ts_ms (so bar join has 0 depth) but <= effective_as_of (max_ts)
            l2_ts = max_close_ts + 10
            l2_rcpt = max_close_ts + 15
            l2_rows = []
            for coin in ("BTC", "ETH", "SOL", "XRP"):
                px = last_close_by_coin[coin]
                depth = 50.0 if coin == "SOL" else 50_000.0
                l2_rows.append(
                    {
                        "coin": coin,
                        "ts_ms": l2_ts,
                        "best_bid": px * 0.9995,
                        "best_ask": px * 1.0005,
                        "bid_depth_usd": depth,
                        "ask_depth_usd": depth,
                        "event_ts_ms": l2_ts,
                        "receipt_ts_ms": l2_rcpt,
                    }
                )
            store.upsert_l2_snapshots(l2_rows)

            eval_none = evaluate_universe(store, specs, as_of_ts_ms=None)
            eval_exp = evaluate_universe(store, specs, as_of_ts_ms=max_ts)
            self.assertEqual(eval_none, eval_exp)

            by_coin = {a.coin: a for a in eval_none}
            self.assertFalse(by_coin["SOL"].eligible)
            self.assertTrue(by_coin["SOL"].has_causal_l2)
            self.assertIn("thin_book", by_coin["SOL"].exclusion_reasons)
            for healthy in ("BTC", "ETH", "XRP"):
                self.assertTrue(by_coin[healthy].eligible)
                self.assertTrue(by_coin[healthy].has_causal_l2)

            pairs = discover_pairs(store, specs, as_of_ts_ms=None)
            sol_pairs = [p for p in pairs if "SOL" in p.legs]
            self.assertEqual(len(sol_pairs), 3)
            for p in sol_pairs:
                self.assertFalse(p.eligible)
                self.assertIn("SOL:thin_book", p.exclusion_reasons)
                expected_spread = by_coin[p.legs[0]].spread_bps + by_coin[p.legs[1]].spread_bps
                self.assertAlmostEqual(p.spread_bps, expected_spread, places=9)

            baskets = discover_baskets(store, specs, as_of_ts_ms=None)
            self.assertGreaterEqual(len(baskets), 1)
            for b in baskets:
                self.assertNotIn("SOL", b.legs)

    def test_future_coin_lookahead_invariance_coins_none(self) -> None:
        regimes = _load_fixture("hl_market_regimes.json")
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit_future_coin.sqlite")
            rows = []
            t_as_of = 0
            for coin in ("BTC", "ETH", "SOL", "XRP"):
                for c in regimes["candles"][coin][:80]:
                    close_ts = int(c["T"]) + 1
                    rcpt_ts = close_ts + 10
                    t_as_of = max(t_as_of, rcpt_ts)
                    rows.append(
                        {
                            "interval": "1h",
                            "coin": coin,
                            "t": int(c["t"]),
                            "T": int(c["T"]),
                            "o": c["o"],
                            "h": c["h"],
                            "l": c["l"],
                            "c": c["c"],
                            "v": str(float(c["v"]) * 10.0) if coin == "XRP" else c["v"],
                            "n": 50,
                            "bar_close_ts_ms": close_ts,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": rcpt_ts,
                        }
                    )
            store.upsert_candles(rows)

            snap_eval = evaluate_universe(store, specs, as_of_ts_ms=t_as_of)
            snap_screen = screen_universe(store, specs, as_of_ts_ms=t_as_of)
            snap_pairs = discover_pairs(store, specs, as_of_ts_ms=t_as_of)
            snap_baskets = discover_baskets(store, specs, as_of_ts_ms=t_as_of)
            self.assertGreaterEqual(len(snap_baskets), 1)
            snap_cands = discover_candidates(store, specs, as_of_ts_ms=t_as_of)

            # Insert FUTURECOIN strictly after t_as_of
            fut_rows = []
            for idx, c in enumerate(regimes["candles"]["ETH"][80:140], start=1):
                fut_t = t_as_of + idx * HOUR_MS
                fut_close = fut_t + HOUR_MS
                fut_rows.append(
                    {
                        "interval": "1h",
                        "coin": "FUTURECOIN",
                        "t": fut_t,
                        "T": fut_close - 1,
                        "o": c["o"],
                        "h": c["h"],
                        "l": c["l"],
                        "c": c["c"],
                        "v": c["v"],
                        "n": 50,
                        "bar_close_ts_ms": fut_close,
                        "event_ts_ms": fut_close,
                        "receipt_ts_ms": fut_close + 10,
                    }
                )
            store.upsert_candles(fut_rows)

            self.assertEqual(snap_eval, evaluate_universe(store, specs, as_of_ts_ms=t_as_of))
            self.assertEqual(snap_screen, screen_universe(store, specs, as_of_ts_ms=t_as_of))
            self.assertEqual(snap_pairs, discover_pairs(store, specs, as_of_ts_ms=t_as_of))
            self.assertEqual(snap_baskets, discover_baskets(store, specs, as_of_ts_ms=t_as_of))
            self.assertEqual(snap_cands, discover_candidates(store, specs, as_of_ts_ms=t_as_of))


class TestF06StatisticalEngines(unittest.TestCase):
    """F-06: Pure-Python Statistical, Cointegration, Hedge-Ratio & PCA Engines."""

    def test_linalg_cholesky_jacobi_svd_generalized_eigen(self) -> None:
        rng = random.Random(42)
        # 5x5 SPD Cholesky
        M = [[rng.gauss(0.0, 1.0) for _ in range(5)] for _ in range(8)]
        A = mat_mul(mat_transpose(M), M)
        L, jit = cholesky_spd(A)
        self.assertEqual(jit, 0.0)
        LLt = mat_mul(L, mat_transpose(L))
        max_err = max(abs(LLt[i][j] - A[i][j]) for i in range(5) for j in range(5))
        self.assertLess(max_err, 1e-12)

        # Near-singular Cholesky triggers jitter cleanly
        sing = [[1.0, 1.0], [1.0, 1.0]]
        L_s, jit_s = cholesky_spd(sing)
        self.assertGreater(jit_s, 0.0)
        self.assertEqual(len(L_s), 2)

        # 10x10 symmetric Jacobi
        M10 = [[rng.gauss(0.0, 1.0) for _ in range(10)] for _ in range(15)]
        C10 = mat_mul(mat_transpose(M10), M10)
        ev1, V1 = symmetric_jacobi_eigen(C10)
        ev2, V2 = symmetric_jacobi_eigen(C10)
        self.assertEqual(ev1, ev2)
        self.assertEqual(V1, V2)
        self.assertEqual(ev1, sorted(ev1, reverse=True))
        AV = mat_mul(C10, V1)
        V_lam = [[V1[r][c] * ev1[c] for c in range(10)] for r in range(10)]
        eig_err = max(abs(AV[i][j] - V_lam[i][j]) for i in range(10) for j in range(10))
        self.assertLess(eig_err, 1e-10)

        # Ill-conditioned 50x4 SVD
        U0 = [[rng.gauss(0.0, 1.0) for _ in range(4)] for _ in range(50)]
        scales = [1.0, 1e-2, 1e-4, 1e-6]
        A50 = [[U0[r][c] * scales[c] for c in range(4)] for r in range(50)]
        U_s, sig_s, Vt_s = svd_thin(A50)
        Sig_mat = [[sig_s[i] if i == j else 0.0 for j in range(4)] for i in range(4)]
        recon = mat_mul(mat_mul(U_s, Sig_mat), Vt_s)
        svd_err = max(abs(recon[r][c] - A50[r][c]) for r in range(50) for c in range(4))
        self.assertLess(svd_err, 1e-10)

        # Generalized eigen A V = B V Lambda
        B5 = [[A[i][j] + (0.5 if i == j else 0.0) for j in range(5)] for i in range(5)]
        gev, GV = generalized_eigen_symmetric(A, B5)
        VtBV = mat_mul(mat_transpose(GV), mat_mul(B5, GV))
        orth_err = max(abs(VtBV[i][j] - (1.0 if i == j else 0.0)) for i in range(5) for j in range(5))
        self.assertLess(orth_err, 1e-10)

        # Rank-deficient PSD B and B=0 must route cleanly through subspace-whitening fallback
        U4 = [
            [0.5, 0.5, 0.5, 0.5],
            [0.5, -0.5, 0.5, -0.5],
            [0.5, 0.5, -0.5, -0.5],
            [0.5, -0.5, -0.5, 0.5],
        ]
        D4 = [[4.0 if i == j == 0 else (1.0 if i == j == 1 else 0.0) for j in range(4)] for i in range(4)]
        B_rank2 = mat_mul(mat_mul(U4, D4), mat_transpose(U4))
        A4 = [[1.0 if i == j else 0.2 for j in range(4)] for i in range(4)]
        evals_rd, _ = generalized_eigen_symmetric(A4, B_rank2)
        self.assertLess(max(evals_rd), 10.0)
        for got, exp in zip(evals_rd, [0.8, 0.4, 0.0, 0.0]):
            self.assertAlmostEqual(got, exp, places=10)

        B_zero = [[0.0] * 4 for _ in range(4)]
        evals_zero, _ = generalized_eigen_symmetric(A4, B_zero)
        self.assertEqual(evals_zero, [0.0, 0.0, 0.0, 0.0])

    def test_engle_granger_recovers_cointegration_vs_spurious_walks(self) -> None:
        rng = random.Random(101)
        x = [100.0]
        for _ in range(299):
            x.append(x[-1] + rng.gauss(0.0, 0.5))
        z = [0.0]
        for _ in range(299):
            z.append(0.85 * z[-1] + rng.gauss(0.0, 0.4))
        y = [5.0 + 2.0 * xi + zi for xi, zi in zip(x, z)]

        eg = engle_granger_test(y, x)
        self.assertTrue(eg.valid)
        self.assertLess(eg.p_value, 0.05)
        self.assertLess(abs(eg.hedge_ratio - 2.0), 0.15)
        adf = adf_test(z)
        self.assertLess(adf.p_value, 0.05)

        rng2 = random.Random(102)
        rng3 = random.Random(103)
        rw1 = [100.0]
        rw2 = [100.0]
        for _ in range(299):
            rw1.append(rw1[-1] + rng2.gauss(0.0, 0.5))
            rw2.append(rw2[-1] + rng3.gauss(0.0, 0.5))
        eg_sp = engle_granger_test(rw1, rw2)
        self.assertGreater(eg_sp.p_value, 0.10)

    def test_johansen_3leg_basket_recovery_vs_independent_walks(self) -> None:
        rng = random.Random(202)
        T = 350
        y2 = [100.0]
        y3 = [100.0]
        e = [0.0]
        for _ in range(T - 1):
            y2.append(y2[-1] + rng.gauss(0.0, 0.6))
            y3.append(y3[-1] + rng.gauss(0.0, 0.6))
            e.append(0.65 * e[-1] + rng.gauss(0.0, 0.3))
        y1 = [0.6 * a + 0.4 * b + err for a, b, err in zip(y2, y3, e)]

        joh = johansen_test([y1, y2, y3], det_order=0, k_ar_diff=1)
        self.assertTrue(joh.valid)
        self.assertGreaterEqual(joh.cointegration_rank, 1)
        self.assertGreater(joh.trace_stats[0], joh.trace_crit_95[0])

        # Independent random walks
        rng_rw = random.Random(909)
        r1 = [100.0]
        r2 = [100.0]
        r3 = [100.0]
        for _ in range(T - 1):
            r1.append(r1[-1] + rng_rw.gauss(0.0, 0.6))
            r2.append(r2[-1] + rng_rw.gauss(0.0, 0.6))
            r3.append(r3[-1] + rng_rw.gauss(0.0, 0.6))
        joh_rw = johansen_test([r1, r2, r3], det_order=0, k_ar_diff=1)
        self.assertEqual(joh_rw.cointegration_rank, 0)

    def test_kpss_hurst_variance_ratio_ou_vs_random_walk(self) -> None:
        rng = random.Random(303)
        ou = [0.0]
        rw = [0.0]
        for _ in range(399):
            ou.append(0.80 * ou[-1] + rng.gauss(0.0, 1.0))
            rw.append(rw[-1] + rng.gauss(0.0, 1.0))

        self.assertTrue(kpss_test(ou).is_stationary)
        self.assertLess(hurst_exponent(ou), 0.45)
        vr_ou = variance_ratio_test(ou, q=4, input_kind="levels")
        self.assertLess(vr_ou.vr, 0.85)
        self.assertLess(vr_ou.z_heteroscedastic, -2.0)
        ou_res = ou_half_life(ou)
        self.assertTrue(ou_res.is_mean_reverting)
        self.assertGreater(ou_res.half_life_bars, 1.5)
        self.assertLess(ou_res.half_life_bars, 6.0)

        self.assertFalse(kpss_test(rw).is_stationary)
        self.assertGreaterEqual(hurst_exponent(rw), 0.42)
        self.assertGreaterEqual(variance_ratio(rw, lag=4), 0.80)

        # Edge cases: explosive b=1.05 and oscillatory b=-0.3
        exp_series = [1.0]
        osc_series = [1.0]
        for _ in range(40):
            exp_series.append(1.05 * exp_series[-1] + 0.01)
            osc_series.append(-0.3 * osc_series[-1] + 0.001)
        self.assertFalse(ou_half_life(exp_series).is_mean_reverting)
        self.assertEqual(ou_half_life(osc_series).regime_status, "OSCILLATORY_FAST_MR")

    def test_mackinnon_adf_empirical_size_monte_carlo(self) -> None:
        rng = random.Random(777)
        rejects = 0
        trials = 400
        T = 200
        for _ in range(trials):
            rw = [0.0]
            for _ in range(T - 1):
                rw.append(rw[-1] + rng.gauss(0.0, 1.0))
            if adf_test(rw, max_lags=0, regression="c", autolag=None).is_stationary_5pct:
                rejects += 1
        emp_size = rejects / trials
        self.assertGreaterEqual(emp_size, 0.025)
        self.assertLessEqual(emp_size, 0.085)

    def test_kalman_filter_convergence_and_qr_stability_under_regime_shift(self) -> None:
        rng = random.Random(205)
        x = [100.0 + rng.gauss(0.0, 2.0) for _ in range(400)]
        y = [
            (1.5 if i < 200 else 2.6) * x[i] + rng.gauss(0.0, 0.5)
            for i in range(400)
        ]
        betas = kalman_hedge_ratio_series(y, x, adaptive_qr=True, delta=1e-3, obs_var_init=1.0)
        self.assertEqual(len(betas), 400)
        self.assertTrue(all(math.isfinite(b) and abs(b) < 100.0 for b in betas))
        self.assertLess(abs(betas[199] - 1.5), 0.25)
        self.assertLess(abs(betas[-1] - 2.6), 0.25)

        # Causal PIT invariance: mutating bars > 200 cannot alter betas[:201]
        y_mut = list(y)
        x_mut = list(x)
        for i in range(201, 400):
            y_mut[i] *= 50.0
            x_mut[i] *= 0.05
        betas_mut = kalman_hedge_ratio_series(y_mut, x_mut, adaptive_qr=True, delta=1e-3, obs_var_init=1.0)
        self.assertEqual(betas[:201], betas_mut[:201])

        # Strict causal PIT invariance with warmup_bars=30: mutating t_fut inside or after warmup
        steps_w0 = run_kalman_hedge_ratio(y[:80], x[:80], warmup_bars=30)
        y_fut25 = list(y[:80])
        y_fut25[25] = 5000.0
        steps_w_mut25 = run_kalman_hedge_ratio(y_fut25, x[:80], warmup_bars=30)
        self.assertEqual(steps_w0[:25], steps_w_mut25[:25])

        y_fut35 = list(y[:80])
        y_fut35[35] = 5000.0
        steps_w_mut35 = run_kalman_hedge_ratio(y_fut35, x[:80], warmup_bars=30)
        self.assertEqual(steps_w0[:35], steps_w_mut35[:35])

        # Long-horizon covariance floor/cap stability
        kf = KalmanHedgeRatioFilter(adaptive_qr=True, min_cov_floor=1e-8, max_cov_cap=1e4)
        for i in range(1000):
            st = kf.step(y[i % 400], x[i % 400])
            self.assertTrue(all(d >= 1e-8 for d in st.state_cov_diag))
            self.assertGreaterEqual(st.obs_var, kf.min_obs_var)
            self.assertLessEqual(st.obs_var, kf.max_obs_var)

    def test_ols_vs_tls_vs_bayesian_shrinkage_beta(self) -> None:
        rng = random.Random(404)
        # Errors-in-variables: true beta = 2.0, noise in both x_obs and y_obs
        z_true = [rng.gauss(0.0, 5.0) for _ in range(300)]
        x_obs = [z + rng.gauss(0.0, 1.5) for z in z_true]
        y_obs = [2.0 * z + rng.gauss(0.0, 1.5) for z in z_true]
        b_ols = ols_hedge_ratio(y_obs, x_obs)
        b_tls = tls_hedge_ratio(y_obs, x_obs)
        self.assertLess(abs(b_tls - 2.0), abs(b_ols - 2.0))
        # TLS reciprocity
        b_tls_rev = tls_hedge_ratio(x_obs, y_obs)
        self.assertAlmostEqual(b_tls * b_tls_rev, 1.0, places=9)

        # Bayesian shrinkage pulls noisy small sample toward prior_betas=[1.0]
        x_small = [1.0, 2.0, 3.0, 4.0, 5.0]
        y_small = [2.2, 4.9, 5.1, 8.8, 12.1]
        ols_s = float(ols_hedge_ratio(y_small, x_small))
        bayes_s = bayesian_shrinkage_hedge_ratio(y_small, x_small, prior_betas=[1.0], prior_precision=50.0)
        self.assertGreater(bayes_s.betas[0], 1.0)
        self.assertLess(bayes_s.betas[0], ols_s)

        # Rolling OLS causal invariance
        y_long = [2.0 * xi + rng.gauss(0.0, 0.2) for xi in x_obs[:100]]
        rols_a = rolling_ols_hedge_ratios(y_long, x_obs[:100], window=30, min_periods=15)
        y_long_mut = list(y_long)
        for idx in range(61, 100):
            y_long_mut[idx] += 500.0
        rols_b = rolling_ols_hedge_ratios(y_long_mut, x_obs[:100], window=30, min_periods=15)
        self.assertEqual(rols_a.betas[:61], rols_b.betas[:61])

    def test_pca_factor_residuals_extraction_and_stationarity(self) -> None:
        rng = random.Random(505)
        T = 300
        f1 = [rng.gauss(0.0, 0.02) for _ in range(T)]
        f2 = [rng.gauss(0.0, 0.015) for _ in range(T)]
        load1 = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5]
        load2 = [0.2, -0.3, 0.5, -0.4, 0.1, -0.2]
        ret_mat = [
            [load1[j] * f1[t] + load2[j] * f2[t] + rng.gauss(0.0, 0.002) for j in range(6)]
            for t in range(T)
        ]
        pca_res = pca_factor_residuals(ret_mat, n_components=2, series_axis="cols_are_vars")
        self.assertEqual(pca_res.eigenvalues, sorted(pca_res.eigenvalues, reverse=True))
        self.assertGreater(sum(pca_res.explained_variance_ratio[:2]), 0.70)
        self.assertLessEqual(sum(pca_res.explained_variance_ratio), 1.0 + 1e-9)

        coins = ("C0", "C1", "C2", "C3", "C4", "C5")
        model = fit_causal_pca_model(ret_mat[:200], coins, n_factors=2)
        oos_eps = extract_pca_residuals(model, ret_mat[200:])
        self.assertEqual(len(oos_eps), 100)
        scores = score_pca_residuals(model, extract_pca_residuals(model, ret_mat[:200]))
        self.assertEqual(len(scores), 6)

    def test_live_pit_store_stats_integration_smoke(self) -> None:
        if not LIVE_PIT_DB.is_file():
            self.skipTest("data/hyperliquid_rv/pit_store.sqlite not present")
        store = PitStore(LIVE_PIT_DB)
        panel = store.get_panel(["BTC", "ETH", "SOL"], "1h", 1795107600000, 300)
        aligned = align_pit_panel(panel, coins=("BTC", "ETH", "SOL"), as_of_ts_ms=1795107600000)
        self.assertEqual(len(aligned.timestamps_ms), 300)
        eth = [aligned.closes[t][1] for t in range(300)]
        sol = [aligned.closes[t][2] for t in range(300)]
        eg = engle_granger_test(eth, sol)
        joh = johansen_test(aligned.log_closes, series_axis="cols_are_vars")
        pca_m = fit_causal_pca_model(aligned.returns, aligned.coins, n_factors=1)
        self.assertTrue(math.isfinite(eg.p_value))
        self.assertTrue(joh.valid)
        self.assertGreater(pca_m.explained_variance_ratios[0], 0.5)

        cand = PairCandidate("ETH-SOL", ("ETH", "SOL"), (0.5, -0.5), 0.8, eg.p_value, 12.0, 1e8, 0.0, True)
        summary = analyze_candidate(cand, panel, as_of_ts_ms=1795107600000)
        self.assertTrue(math.isfinite(summary.zscore))

    def test_degenerate_nan_inf_constant_and_collinear_edge_cases(self) -> None:
        const_a = [100.0] * 120
        const_b = [50.0] * 120
        self.assertFalse(engle_granger_test(const_a, const_b).valid)
        self.assertFalse(ou_half_life(const_a).valid)
        self.assertFalse(hurst_exponent(const_a).valid)

        with self.assertRaises(ValueError):
            engle_granger_test([100.0] * 40 + [float("nan")] + [100.0] * 39, [50.0] * 80)
        with self.assertRaises(ValueError):
            engle_granger_test([100.0] * 40 + [-1.0] + [100.0] * 39, [50.0] * 80)
        with self.assertRaises(ValueError):
            adf_test([100.0] * 5)


class TestF06CausalRegimeDetector(unittest.TestCase):
    """F-06: Strictly Causal Regime Detector Tests."""

    def test_hmm_2state_and_3state_vol_switching_and_deterministic_ordering(self) -> None:
        rng = random.Random(301)
        rets = (
            [rng.gauss(0.0, 0.004) for _ in range(120)]
            + [rng.gauss(0.0, 0.030) for _ in range(100)]
            + [rng.gauss(0.0, 0.004) for _ in range(120)]
        )
        for n_st in (2, 3):
            states = OnlineGaussianHmmFilter.filter_series(rets, config=HmmConfig(n_states=n_st))
            self.assertEqual(len(states), len(rets))
            for st in states:
                self.assertAlmostEqual(sum(st.state_probs), 1.0, places=9)
                for i in range(1, len(st.emission_sigmas)):
                    self.assertGreater(st.emission_sigmas[i], st.emission_sigmas[i - 1])
            crisis_p = sum(s.state_probs[-1] for s in states[135:220]) / 85.0
            rec_p = sum(s.state_probs[-1] for s in states[260:340]) / 80.0
            self.assertGreater(crisis_p, 0.70)
            self.assertLess(rec_p, 0.15)

    def test_bpv_jump_detector_separates_jumps_from_continuous_diffusion(self) -> None:
        rng = random.Random(302)
        rets = [rng.gauss(0.0, 0.008) for _ in range(120)]
        bpv_clean = compute_causal_bpv_series([rets], config=BpvConfig())
        self.assertLess(bpv_clean[80].jump_z_stat, 2.5)

        rets_jump = list(rets)
        rets_jump[80] = 0.08
        bpv_jump = compute_causal_bpv_series([rets_jump], config=BpvConfig())
        self.assertTrue(bpv_jump[80].is_jump)
        self.assertGreater(bpv_jump[80].relative_jump_ratio, 0.25)
        self.assertGreater(bpv_jump[80].jump_z_stat, 2.5)

    def test_correlation_breakdown_and_crash_herding_detection(self) -> None:
        rng = random.Random(303)
        # 1. Decoupling test
        ra, rb = [], []
        for t in range(250):
            f = rng.gauss(0.0, 0.01)
            if t < 150:
                ra.append(f + rng.gauss(0.0, 0.003))
                rb.append(f + rng.gauss(0.0, 0.003))
            else:
                ra.append(f + rng.gauss(0.0, 0.01))
                rb.append(-f + rng.gauss(0.0, 0.01))
        corrs = compute_causal_correlation_series([ra, rb], config=CorrelationBreakdownConfig())
        self.assertFalse(corrs[140].is_decoupling_breakdown)
        self.assertTrue(corrs[200].is_decoupling_breakdown)

        # 2. Crash-herding test (moderate calm -> high-vol systemic co-movement)
        ha, hb, hc = [], [], []
        for t in range(220):
            if t < 150:
                f = rng.gauss(0.0, 0.0045)
                ha.append(f + rng.gauss(0.0, 0.004))
                hb.append(f + rng.gauss(0.0, 0.004))
                hc.append(f + rng.gauss(0.0, 0.004))
            else:
                f = rng.gauss(0.0, 0.024)
                ha.append(f + rng.gauss(0.0, 0.002))
                hb.append(f + rng.gauss(0.0, 0.002))
                hc.append(f + rng.gauss(0.0, 0.002))
        herd_stats = compute_causal_correlation_series([ha, hb], extra_panel_returns=[hc])
        self.assertTrue(herd_stats[170].is_crash_herding)
        self.assertTrue(herd_stats[170].is_breakdown)

        # 3. Calm high-correlation control (low vol, no vol spike)
        ca, cb = [], []
        for _ in range(220):
            f = rng.gauss(0.0, 0.003)
            ca.append(f + rng.gauss(0.0, 0.0005))
            cb.append(f + rng.gauss(0.0, 0.0005))
        calm_stats = compute_causal_correlation_series([ca, cb])
        self.assertFalse(calm_stats[190].is_crash_herding)

    def test_adaptive_z_thresholds_respect_tier0_fee_floor(self) -> None:
        fees = FeeSchedule()
        hmm_calm = OnlineGaussianHmmFilter(HmmConfig()).step(0.002)
        bpv_ok = compute_causal_bpv_series([[0.002] * 30])[-1]
        calm_ret = [0.002 + 0.001 * math.sin(i * 0.5) for i in range(30)]
        corr_ok = compute_causal_correlation_series([calm_ret, calm_ret])[-1]

        th_narrow_maker = compute_adaptive_thresholds(2.0, hmm_calm, bpv_ok, corr_ok, "LOW_VOL_MR", fee_schedule=fees, maker_legs=4, taker_legs=0)
        self.assertGreaterEqual(th_narrow_maker.entry_z, 4.0)

        th_narrow_taker = compute_adaptive_thresholds(2.0, hmm_calm, bpv_ok, corr_ok, "LOW_VOL_MR", fee_schedule=fees, maker_legs=0, taker_legs=4)
        self.assertGreaterEqual(th_narrow_taker.entry_z, 10.0)
        self.assertFalse(th_narrow_taker.tradable)

        th_wide = compute_adaptive_thresholds(30.0, hmm_calm, bpv_ok, corr_ok, "LOW_VOL_MR", fee_schedule=fees, maker_legs=4, taker_legs=0)
        self.assertTrue(th_wide.tradable)
        self.assertGreater(th_wide.expected_net_edge_bps, 0.0)

        corr_bad = compute_causal_correlation_series([[0.01 * ((-1) ** i) for i in range(40)], [0.01 for _ in range(40)]])[-1]
        th_bad = compute_adaptive_thresholds(30.0, hmm_calm, bpv_ok, corr_bad, REGIME_CORRELATION_BREAKDOWN, AdaptiveThresholdConfig(), fee_schedule=fees)
        self.assertFalse(th_bad.tradable)
        self.assertTrue(bool(th_bad.halt_reason))

    def test_strict_causal_pit_lookahead_invariance(self) -> None:
        panel_orig = _build_fixture_panel(("BTC", "ETH", "SOL"), 0, 299)
        panel_mut = copy.deepcopy(panel_orig)
        for idx in range(180, 300):
            b_eth = panel_mut["ETH"][idx]
            b_sol = panel_mut["SOL"][idx]
            mult_e = 50.0 if idx % 2 == 0 else 0.02
            mult_s = 0.02 if idx % 2 == 0 else 50.0
            panel_mut["ETH"][idx] = PitBar(
                b_eth.ts_ms, "ETH", b_eth.open * mult_e, b_eth.high * mult_e, b_eth.low * mult_e, b_eth.close * mult_e,
                b_eth.volume, b_eth.mark_px * mult_e, b_eth.oracle_px * mult_e, b_eth.funding_rate, b_eth.open_interest,
                b_eth.best_bid * mult_e, b_eth.best_ask * mult_e, b_eth.bid_depth_usd, b_eth.ask_depth_usd, b_eth.event_ts_ms, b_eth.receipt_ts_ms,
            )
            panel_mut["SOL"][idx] = PitBar(
                b_sol.ts_ms, "SOL", b_sol.open * mult_s, b_sol.high * mult_s, b_sol.low * mult_s, b_sol.close * mult_s,
                b_sol.volume, b_sol.mark_px * mult_s, b_sol.oracle_px * mult_s, b_sol.funding_rate, b_sol.open_interest,
                b_sol.best_bid * mult_s, b_sol.best_ask * mult_s, b_sol.bid_depth_usd, b_sol.ask_depth_usd, b_sol.event_ts_ms, b_sol.receipt_ts_ms,
            )

        snaps_orig = evaluate_regimes(panel_orig, pair=("ETH", "SOL"))
        snaps_mut = evaluate_regimes(panel_mut, pair=("ETH", "SOL"))
        self.assertEqual(snaps_orig[:180], snaps_mut[:180])

    def test_fixture_regime_transitions_and_invalid_input_rejection(self) -> None:
        panel = _build_fixture_panel(("BTC", "ETH", "SOL"), 0, 539)
        labels = detect_regimes(panel, pair=("ETH", "SOL"))
        self.assertEqual(len(labels), 540)
        self.assertNotEqual(set(labels[60:299]), set(labels[320:419]))

        reg_calm = detect_regime({c: bars[:300] for c, bars in panel.items()}, pair=("ETH", "SOL"))
        reg_break = detect_regime({c: bars[120:420] for c, bars in panel.items()}, pair=("ETH", "SOL"))
        reg_rec = detect_regime(panel, pair=("ETH", "SOL"))
        self.assertNotEqual(reg_calm, reg_break)
        self.assertNotEqual(reg_break, reg_rec)

        for bad in (float("nan"), float("inf"), 0.0, -5.0):
            s_a = [100.0 + i * 0.1 for i in range(40)]
            s_b = [50.0 + i * 0.05 for i in range(40)]
            s_a[20] = bad
            with self.assertRaises(ValueError):
                detect_regimes(s_a, s_b)
        with self.assertRaises(ValueError):
            detect_regimes([100.0] * 10, [50.0] * 10)

    def test_zero_plateau_crash_jump_2state_bar0_and_3leg_weighted_basket_regimes(self) -> None:
        # 1. Zero-return plateau followed by -10% crash must flag is_jump=True & CRISIS_JUMP
        zero_rets = [0.0] * 40
        bpv_zero = compute_causal_bpv_series([zero_rets, zero_rets])
        self.assertFalse(bpv_zero[-1].is_jump)

        crash_rets = [0.0] * 40 + [-0.10]
        bpv_crash = compute_causal_bpv_series([crash_rets, crash_rets])[-1]
        self.assertTrue(bpv_crash.is_jump)
        self.assertGreater(bpv_crash.jump_z_stat, 2.5)

        px_a = [100.0] * 41 + [100.0 * math.exp(-0.10)]
        px_b = [100.0] * 41 + [100.0 * math.exp(-0.10)]
        snaps_crash = evaluate_regimes(px_a, px_b)
        self.assertEqual(snaps_crash[-1].regime_label, REGIME_CRISIS_JUMP)

        # 2. 2-state bar-0 init_sigmas matches HmmConfig(n_states=2) length & multipliers
        snaps_2st = evaluate_regimes(px_a, px_b, hmm_config=HmmConfig(n_states=2))
        self.assertEqual(len(snaps_2st[0].hmm.emission_sigmas), 2)
        self.assertEqual(snaps_2st[0].hmm.emission_sigmas, snaps_2st[1].hmm.emission_sigmas)

        # 3. 3-leg weighted basket uses all leg weights (leg 2 changes spread_rets / thresholds)
        rng = random.Random(606)
        n_b = 60
        ts0 = BASE_TS_MS
        panel_3 = {
            "L0": [
                PitBar(ts0 + i * HOUR_MS, "L0", 100.0, 100.0, 100.0, 100.0 * math.exp(0.002 * math.sin(i)), 1000.0, 100.0, 100.0, 0.0, 1000.0, 99.9, 100.1, 1e4, 1e4, ts0 + (i + 1) * HOUR_MS, ts0 + (i + 1) * HOUR_MS)
                for i in range(n_b)
            ],
            "L1": [
                PitBar(ts0 + i * HOUR_MS, "L1", 100.0, 100.0, 100.0, 100.0 * math.exp(0.002 * math.sin(i)), 1000.0, 100.0, 100.0, 0.0, 1000.0, 99.9, 100.1, 1e4, 1e4, ts0 + (i + 1) * HOUR_MS, ts0 + (i + 1) * HOUR_MS)
                for i in range(n_b)
            ],
            "L2": [
                PitBar(ts0 + i * HOUR_MS, "L2", 100.0, 100.0, 100.0, 100.0 * math.exp(0.002 * math.sin(i) + rng.gauss(0.0, 0.03)), 1000.0, 100.0, 100.0, 0.0, 1000.0, 99.9, 100.1, 1e4, 1e4, ts0 + (i + 1) * HOUR_MS, ts0 + (i + 1) * HOUR_MS)
                for i in range(n_b)
            ],
        }
        cand_w_zero_l2 = PairCandidate("L0-L1-L2", ("L0", "L1", "L2"), (0.5, -0.5, 0.0), 0.5, 0.01, 10.0, 1e6, 0.0, True)
        cand_w_active_l2 = PairCandidate("L0-L1-L2", ("L0", "L1", "L2"), (0.5, -0.25, -0.25), 0.5, 0.01, 10.0, 1e6, 0.0, True)
        s_z = evaluate_regimes(panel_3, pair=cand_w_zero_l2)
        s_a = evaluate_regimes(panel_3, pair=cand_w_active_l2)
        self.assertGreater(s_a[-1].thresholds.expected_gross_edge_bps, s_z[-1].thresholds.expected_gross_edge_bps)


class TestM2APermissionGateAndPurity(unittest.TestCase):
    """Verify Zero-Trust PermissionGate & Pure-Python 3.12 Stdlib AST Purity."""

    def test_pure_stdlib_imports_and_permission_gate(self) -> None:
        forbidden_pkgs = {"numpy", "scipy", "pandas", "statsmodels", "sklearn", "catboost", "hmmlearn", "fcntl", "tests.numpy"}
        target_files = [
            "src/hyperliquid_rv/research/__init__.py",
            "src/hyperliquid_rv/research/universe.py",
            "src/hyperliquid_rv/research/stats.py",
            "src/hyperliquid_rv/research/regimes.py",
            "tests/hyperliquid_rv/test_stats_and_sleeves.py",
        ]
        for rel in target_files:
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden_pkgs, f"Forbidden import {alias.name} in {rel}")
                        self.assertNotIn(alias.name, forbidden_pkgs)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden_pkgs, f"Forbidden import {node.module} in {rel}")
                    self.assertNotIn(node.module, forbidden_pkgs)

        all_files = target_files + ["docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md"]
        diff_lines = ["+" + line for rel in all_files for line in (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()]
        ok, violations = PermissionGate().inspect_candidate_diff(all_files, "\n".join(diff_lines))
        self.assertTrue(ok, msg=f"PermissionGate rejected M2-A diff: {violations}")
        self.assertEqual(violations, [])


class TestF07TournamentSleeves(unittest.TestCase):
    """F-07: 13 RV/Overlay Sleeves + 4 Baselines Unit & Causality Tests."""

    def test_registry_contracts_and_9_plus_sleeves_and_baselines(self) -> None:
        rv_ids = list_rv_sleeve_ids()
        base_ids = list_baseline_sleeve_ids()
        self.assertGreaterEqual(len(rv_ids), 9)
        self.assertGreaterEqual(len(base_ids), 2)
        self.assertEqual(len(set(rv_ids) & set(base_ids)), 0)
        self.assertEqual(len(list_all_sleeve_ids()), len(rv_ids) + len(base_ids))

        for required in (
            "sleeve_1_cointegration",
            "sleeve_2_kalman_pairs",
            "sleeve_3_adaptive_zscore_mr",
            "sleeve_4_pca_factor_residual",
            "sleeve_5_ml_pair_selection",
            "sleeve_6_regime_dependent_pairs",
            "sleeve_7_lead_lag_rv",
            "sleeve_8_funding_aware",
            "sleeve_9_multi_asset_basket",
            "sleeve_10_market_neutral_mom_rev",
            "sleeve_11_funding_carry_arb",
            "sleeve_12_basis_carry",
            "sleeve_13_directional_overlay",
        ):
            self.assertIn(required, rv_ids)
            spec = get_sleeve_spec(required)
            self.assertIsInstance(spec, SleeveSpec)

        self.assertEqual(resolve_sleeve_id("traditional_cointegration"), "sleeve_1_cointegration")
        self.assertEqual(resolve_sleeve_id("kalman_pairs"), "sleeve_2_kalman_pairs")
        with self.assertRaises(ValueError):
            resolve_sleeve_id("NONEXISTENT_SLEEVE")
        with self.assertRaises(ValueError):
            resolve_sleeve_id("")

        with self.assertRaises(ValueError):
            SleeveSignal(
                ts_ms=BASE_TS_MS,
                sleeve_id="sleeve_1_cointegration",
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_weights=(0.5,),
                zscore=1.0,
                expected_edge_bps=10.0,
                expected_hold_hours=4.0,
                confidence=0.5,
                regime_label="CALM",
            )
        valid_sig = SleeveSignal(
            ts_ms=BASE_TS_MS,
            sleeve_id="sleeve_1_cointegration",
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            target_weights=(-0.5, 0.5),
            zscore=2.0,
            expected_edge_bps=12.0,
            expected_hold_hours=8.0,
            confidence=0.8,
            regime_label="CALM",
        )
        self.assertTrue(validate_sleeve_signal(valid_sig))
        self.assertFalse(filter_signal_by_fee_hurdle(5.9, round_trip_fee_bps=6.0))
        self.assertTrue(filter_signal_by_fee_hurdle(6.5, round_trip_fee_bps=6.0))

    def test_each_sleeve_and_baseline_emits_valid_signals_on_fixture(self) -> None:
        panel = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 539)
        for sid in list_all_sleeve_ids():
            r1 = generate_sleeve_signals(sid, panel)
            r2 = generate_sleeve_signals(sid, panel)
            self.assertEqual(r1, r2, f"Non-deterministic output in {sid}")
            self.assertGreater(len(r1), 0, f"Empty output in {sid}")
            for sig in r1:
                self.assertEqual(sig.sleeve_id, sid)
                self.assertTrue(validate_sleeve_signal(sig))
                self.assertLessEqual(math.fsum(abs(w) for w in sig.target_weights), 1.0 + 1e-6)
                if sid in ("sleeve_9_multi_asset_basket", "sleeve_10_market_neutral_mom_rev", "sleeve_8_funding_aware", "sleeve_11_funding_carry_arb", "sleeve_12_basis_carry"):
                    self.assertLessEqual(abs(math.fsum(sig.target_weights)), 1e-6)

    def test_sleeve_5_causal_ml_no_leakage_and_bayesian_scoring(self) -> None:
        panel = _build_fixture_panel(("ETH", "SOL"), 0, 299)
        t_cut = 160
        cutoff_ts = panel["ETH"][t_cut].ts_ms
        mut_panel = copy.deepcopy(panel)
        for idx in range(t_cut + 1, len(mut_panel["ETH"])):
            be = mut_panel["ETH"][idx]
            bs = mut_panel["SOL"][idx]
            mut_panel["ETH"][idx] = PitBar(
                be.ts_ms, "ETH", be.open * 4.0, be.high * 4.0, be.low * 4.0, be.close * 4.0,
                be.volume, be.mark_px * 4.0, be.oracle_px * 4.0, be.funding_rate, be.open_interest,
                be.best_bid * 4.0, be.best_ask * 4.0, be.bid_depth_usd, be.ask_depth_usd, be.event_ts_ms, be.receipt_ts_ms,
            )
            mut_panel["SOL"][idx] = PitBar(
                bs.ts_ms, "SOL", bs.open * 0.25, bs.high * 0.25, bs.low * 0.25, bs.close * 0.25,
                bs.volume, bs.mark_px * 0.25, bs.oracle_px * 0.25, bs.funding_rate, bs.open_interest,
                bs.best_bid * 0.25, bs.best_ask * 0.25, bs.bid_depth_usd, bs.ask_depth_usd, bs.event_ts_ms, bs.receipt_ts_ms,
            )

        orig_pre = [s for s in generate_sleeve_signals("sleeve_5_ml_pair_selection", panel) if s.ts_ms <= cutoff_ts]
        mut_pre = [s for s in generate_sleeve_signals("sleeve_5_ml_pair_selection", mut_panel) if s.ts_ms <= cutoff_ts]
        trunc_pre = generate_sleeve_signals("sleeve_5_ml_pair_selection", {c: v[: t_cut + 1] for c, v in panel.items()})
        self.assertEqual(orig_pre, mut_pre)
        self.assertEqual(orig_pre, trunc_pre)
        self.assertTrue(any(s.regime_label == "ML_BAYESIAN_ACTIVE" for s in orig_pre))

    def test_sleeve_6_regime_gating_suppresses_in_breakdown_and_crisis(self) -> None:
        panel = _build_fixture_panel(("ETH", "SOL"), 0, 539)
        sigs = generate_sleeve_signals("sleeve_6_regime_dependent_pairs", panel)
        calm_active = [s for s in sigs[:250] if any(abs(w) > 0.0 for w in s.target_weights)]
        breakdown_sigs = [
            s for s in sigs
            if s.regime_label in (REGIME_CORRELATION_BREAKDOWN, REGIME_CRISIS_JUMP)
        ]
        self.assertGreater(len(calm_active), 0)
        self.assertGreater(len(breakdown_sigs), 0)
        for s in breakdown_sigs:
            self.assertEqual(s.target_weights, (0.0, 0.0))

    def test_sleeve_7_lead_lag_and_cascade_dislocation(self) -> None:
        rng = random.Random(707)
        btc_bars: list[PitBar] = []
        sol_bars: list[PitBar] = []
        p_btc = 60_000.0
        p_sol = 150.0
        r_prev = 0.0
        for i in range(90):
            r_btc = 0.06 if i == 75 else rng.gauss(0.0, 0.004)
            # SOL lags BTC by 1 bar with strong positive coupling
            r_sol = 0.8 * r_prev + rng.gauss(0.0, 0.002)
            p_btc *= math.exp(r_btc)
            p_sol *= math.exp(r_sol)
            r_prev = r_btc
            ts = BASE_TS_MS + i * HOUR_MS
            btc_bars.append(PitBar(ts, "BTC", p_btc, p_btc, p_btc, p_btc, 1e4, p_btc, p_btc, 0.0, 1e6, p_btc * 0.9999, p_btc * 1.0001, 1e5, 1e5, ts + HOUR_MS, ts + HOUR_MS))
            sol_bars.append(PitBar(ts, "SOL", p_sol, p_sol, p_sol, p_sol, 1e4, p_sol, p_sol, 0.0, 1e6, p_sol * 0.9999, p_sol * 1.0001, 1e5, 1e5, ts + HOUR_MS, ts + HOUR_MS))
        sigs = generate_sleeve_signals("sleeve_7_lead_lag_rv", {"BTC": btc_bars, "SOL": sol_bars})
        shock_sig = next(s for s in sigs if s.ts_ms == BASE_TS_MS + 75 * HOUR_MS)
        w_map = dict(zip(shock_sig.legs, shock_sig.target_weights))
        self.assertGreater(w_map["SOL"], 0.0)
        self.assertLess(w_map["BTC"], 0.0)
        self.assertGreater(shock_sig.expected_edge_bps, 0.0)

    def test_sleeve_8_funding_carry_and_basis_isolation(self) -> None:
        panel_flip = _build_fixture_panel(("ETH", "SOL"), 420, 539)
        s8 = evaluate_funding_aware_sleeve(panel_flip)
        w8 = dict(zip(s8.legs, s8.target_weights))
        self.assertLess(w8["ETH"], 0.0)
        self.assertGreater(w8["SOL"], 0.0)
        self.assertGreater(s8.expected_edge_bps, 0.0)

        # Isolated basis sleeve stays flat when mark == oracle
        s12 = generate_sleeve_signals("sleeve_12_basis_carry", panel_flip)
        for s in s12:
            self.assertEqual(s.target_weights, (0.0, 0.0))

        # Isolated basis sleeve activates when mark diverges significantly from oracle
        basis_panel = {
            "ETH": [
                PitBar(BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0, 2002.0, 1998.0, 2000.0, 1e3, 2008.0, 2000.0, 0.0, 1e5, 1999.8, 2000.2, 1e5, 1e5, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS)
                for i in range(60)
            ],
            "SOL": [
                PitBar(BASE_TS_MS + i * HOUR_MS, "SOL", 100.0, 100.1, 99.9, 100.0, 1e3, 99.8, 100.0, 0.0, 1e5, 99.99, 100.01, 1e5, 1e5, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS)
                for i in range(60)
            ],
        }
        s12_active = generate_sleeve_signals("sleeve_12_basis_carry", basis_panel)
        self.assertLess(dict(zip(s12_active[-1].legs, s12_active[-1].target_weights))["ETH"], 0.0)

        # Isolated funding sleeve stays flat inside 6.0 bps fee hurdle
        tiny_fr = {
            "ETH": [PitBar(BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0, 2000.0, 2000.0, 2000.0, 1e3, 2000.0, 2000.0, 0.000005, 1e5, 1999.8, 2000.2, 1e5, 1e5, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS) for i in range(60)],
            "SOL": [PitBar(BASE_TS_MS + i * HOUR_MS, "SOL", 100.0, 100.0, 100.0, 100.0, 1e3, 100.0, 100.0, -0.000005, 1e5, 99.99, 100.01, 1e5, 1e5, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS) for i in range(60)],
        }
        for s in generate_sleeve_signals("sleeve_11_funding_carry_arb", tiny_fr):
            self.assertEqual(s.target_weights, (0.0, 0.0))

    def test_sleeve_9_multi_leg_basket_johansen_sector_factor_neutral(self) -> None:
        panel = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 299)
        sigs = generate_sleeve_signals("sleeve_9_multi_asset_basket", panel)
        self.assertGreater(len(sigs), 0)
        for s in sigs:
            self.assertGreaterEqual(len(s.legs), 3)
            self.assertLessEqual(abs(math.fsum(s.target_weights)), 1e-9)

        # <3 coins suppresses basket cleanly
        self.assertEqual(generate_sleeve_signals("sleeve_9_multi_asset_basket", _build_fixture_panel(("BTC", "ETH"), 0, 80)), [])

    def test_universal_lookahead_canary_all_sleeves_and_baselines(self) -> None:
        panel = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 320)
        t_cut = 160
        cutoff_ts = panel["ETH"][t_cut].ts_ms
        mut = copy.deepcopy(panel)
        for coin in ("ETH", "SOL"):
            for idx in range(t_cut + 1, len(mut[coin])):
                b = mut[coin][idx]
                mut[coin][idx] = PitBar(
                    b.ts_ms, coin, b.open * 10.0, b.high * 10.0, b.low * 10.0, b.close * 10.0,
                    b.volume, b.mark_px * 10.0, b.oracle_px * 10.0, b.funding_rate * -5.0, b.open_interest,
                    b.best_bid * 10.0, b.best_ask * 10.0, b.bid_depth_usd, b.ask_depth_usd,
                    b.event_ts_ms, b.receipt_ts_ms,
                )
        for sid in list_all_sleeve_ids():
            a = [s for s in generate_sleeve_signals(sid, panel) if s.ts_ms <= cutoff_ts]
            b = [s for s in generate_sleeve_signals(sid, mut) if s.ts_ms <= cutoff_ts]
            self.assertEqual(a, b, f"Future mutation leaked into {sid}")

    def test_m2a_caveat_empty_extra_coin_and_zero_dispersion_guards(self) -> None:
        panel_with_empty = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 120)
        panel_with_empty["ARB"] = []
        sigs = generate_all_sleeve_signals(panel_with_empty)
        self.assertGreater(len(sigs), 0)

        flat_panel = {
            c: [
                PitBar(BASE_TS_MS + i * HOUR_MS, c, 100.0, 100.0, 100.0, 100.0, 1000.0, 100.0, 100.0, 0.0, 5e4, 99.99, 100.01, 5e4, 5e4, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS)
                for i in range(90)
            ]
            for c in ("BTC", "ETH", "SOL", "XRP")
        }
        for s in generate_signals(flat_panel):
            self.assertTrue(all(abs(w) == 0.0 for w in s.target_weights))
            self.assertTrue(math.isfinite(s.zscore))

    def test_future_listed_coin_preserves_prefix_signals_without_cutoff(self) -> None:
        panel = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 239)
        t_cut = 160
        t_cut_ts = panel["ETH"][t_cut].ts_ms
        t_end_ts = panel["ETH"][-1].ts_ms

        panel_with_new = copy.deepcopy(panel)
        panel_with_new["NEW_FUTURE_COIN"] = [
            PitBar(
                panel["ETH"][idx].ts_ms, "NEW_FUTURE_COIN",
                12.0, 12.2, 11.8, 12.0 * (1.0 + 0.005 * math.sin(idx)),
                5e3, 12.0, 12.0, 0.0, 1e5, 11.99, 12.01, 5e4, 5e4,
                panel["ETH"][idx].event_ts_ms, panel["ETH"][idx].receipt_ts_ms,
            )
            for idx in range(t_cut + 1, t_cut + 60)
        ]

        checked_sleeves = (
            "sleeve_1_cointegration",
            "sleeve_2_kalman_pairs",
            "sleeve_4_pca_factor_residual",
            "sleeve_5_ml_pair_selection",
            "sleeve_8_funding_aware",
            "sleeve_9_multi_asset_basket",
            "sleeve_10_market_neutral_mom_rev",
            "sleeve_13_directional_overlay",
            "baseline_gatev_ssd",
        )
        for sid in checked_sleeves:
            base_pre = [s for s in generate_sleeve_signals(sid, panel) if s.ts_ms <= t_cut_ts]
            no_asof_pre = [s for s in generate_sleeve_signals(sid, panel_with_new) if s.ts_ms <= t_cut_ts]
            end_asof_pre = [
                s for s in generate_sleeve_signals(sid, panel_with_new, as_of_ts_ms=t_end_ts)
                if s.ts_ms <= t_cut_ts
            ]
            self.assertGreater(len(base_pre), 0, f"Expected signals <= t_cut for {sid}")
            self.assertEqual(base_pre, no_asof_pre, f"Late listing broke {sid} with as_of_ts_ms=None")
            self.assertEqual(base_pre, end_asof_pre, f"Late listing broke {sid} with as_of_ts_ms=t_end")

        # Incomplete basket leg must still suppress cleanly
        self.assertEqual(
            generate_sleeve_signals("sleeve_9_multi_asset_basket", {"BTC": panel["BTC"], "SOL": []}),
            [],
        )

    def test_offset_multi_future_coins_and_cluster_preserve_prefix_signals(self) -> None:
        panel = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 239)
        ref = panel["ETH"]
        t_end_ts = ref[-1].ts_ms

        checked_sleeves = (
            "sleeve_1_cointegration",
            "sleeve_4_pca_factor_residual",
            "sleeve_8_funding_aware",
            "sleeve_9_multi_asset_basket",
        )
        base_sigs = {sid: generate_sleeve_signals(sid, panel) for sid in checked_sleeves}

        # 1) offset_mid (6 bars apart <= min_gain), 2) offset_tail (tail-aligned),
        # 3) cluster_6 (mixed head/tail offsets), 4) cluster_12 (K=12 short coins)
        variants: list[tuple[str, dict[str, list[PitBar]], int, tuple[str, ...], bool]] = []

        v_mid = copy.deepcopy(panel)
        v_mid["NEW_A"] = _make_synth_future_bars(ref, "NEW_A", 155, 219, base_px=12.0)
        v_mid["NEW_B"] = _make_synth_future_bars(ref, "NEW_B", 161, 219, base_px=9.0)
        variants.append(("offset_mid", v_mid, ref[154].ts_ms, ("sleeve_1_cointegration", "sleeve_8_funding_aware", "sleeve_9_multi_asset_basket"), True))

        v_tail = copy.deepcopy(panel)
        v_tail["NEW_T1"] = _make_synth_future_bars(ref, "NEW_T1", 175, 239, base_px=11.0)
        v_tail["NEW_T2"] = _make_synth_future_bars(ref, "NEW_T2", 181, 239, base_px=7.5)
        variants.append(("offset_tail", v_tail, ref[154].ts_ms, ("sleeve_1_cointegration", "sleeve_8_funding_aware", "sleeve_9_multi_asset_basket"), False))

        v_cluster6 = copy.deepcopy(panel)
        for cname, s_idx, e_idx, bpx in (
            ("NEW_C0", 150, 219, 10.0),
            ("NEW_C1", 155, 219, 11.0),
            ("NEW_C2", 158, 225, 12.0),
            ("NEW_C3", 161, 239, 13.0),
            ("NEW_C4", 161, 239, 14.0),
            ("NEW_C5", 167, 239, 15.0),
        ):
            v_cluster6[cname] = _make_synth_future_bars(ref, cname, s_idx, e_idx, base_px=bpx)
        variants.append(("cluster_6", v_cluster6, ref[149].ts_ms, checked_sleeves, True))

        v_cluster12 = copy.deepcopy(panel)
        for k in range(12):
            cname = f"NEW_K{k:02d}"
            v_cluster12[cname] = _make_synth_future_bars(ref, cname, 161 + k, 219 + (k % 20), base_px=6.0 + k)
        variants.append(("cluster_12", v_cluster12, ref[160].ts_ms, ("sleeve_1_cointegration", "sleeve_8_funding_aware", "sleeve_9_multi_asset_basket"), False))

        for name, v_panel, t_pre_ts, sids, check_end in variants:
            d = _prepare_causal_data(v_panel)
            self.assertIsNotNone(d, name)
            assert d is not None
            self.assertEqual(d.coins, ("BTC", "ETH", "SOL", "XRP"), name)
            self.assertEqual(len(d.timestamps_ms), 240, name)
            for sid in sids:
                base_pre = [s for s in base_sigs[sid] if s.ts_ms <= t_pre_ts]
                none_pre = [s for s in generate_sleeve_signals(sid, v_panel) if s.ts_ms <= t_pre_ts]
                self.assertGreater(len(base_pre), 0, f"{name} empty base_pre for {sid}")
                self.assertEqual(base_pre, none_pre, f"{name} broke {sid} with as_of_ts_ms=None")
                if check_end:
                    end_pre = [
                        s for s in generate_sleeve_signals(sid, v_panel, as_of_ts_ms=t_end_ts)
                        if s.ts_ms <= t_pre_ts
                    ]
                    self.assertEqual(base_pre, end_pre, f"{name} broke {sid} with as_of_ts_ms=t_end")

    def test_shifted_right_rogue_coins_preserve_healthy_universe_and_prefix_signals(self) -> None:
        from src.hyperliquid_rv.research.sleeves import _prepare_causal_data

        panel = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 239)
        t0_ts = panel["BTC"][0].ts_ms
        t_239_open = panel["BTC"][-1].ts_ms
        t_239_rc = panel["BTC"][-1].receipt_ts_ms

        def _make_shifted_bars(coin: str, start_idx: int, end_idx: int, base_px: float, seed_off: int) -> list[PitBar]:
            bars: list[PitBar] = []
            for idx in range(start_idx, end_idx + 1):
                ts = t0_ts + idx * HOUR_MS
                close_ts = ts + HOUR_MS
                px = base_px * math.exp(0.015 * math.sin(0.17 * idx + seed_off))
                bars.append(
                    PitBar(
                        ts,
                        coin,
                        px,
                        px * 1.01,
                        px * 0.99,
                        px,
                        1e5,
                        px,
                        px,
                        0.0,
                        1e6,
                        px * 0.9999,
                        px * 1.0001,
                        1e5,
                        1e5,
                        close_ts,
                        close_ts,
                    )
                )
            return bars

        # 1) 4 healthy (0..239) + 2 shifted-right rogue coins (250 bars @ 150..399)
        p_rogue = copy.deepcopy(panel)
        p_rogue["ROGUE_1"] = _make_shifted_bars("ROGUE_1", 150, 399, 20.0, 1)
        p_rogue["ROGUE_2"] = _make_shifted_bars("ROGUE_2", 150, 399, 30.0, 2)
        d_rogue = _prepare_causal_data(p_rogue)
        self.assertIsNotNone(d_rogue)
        assert d_rogue is not None
        self.assertEqual(d_rogue.coins, ("BTC", "ETH", "SOL", "XRP"))
        self.assertEqual(len(d_rogue.timestamps_ms), 240)
        for sid in (
            "sleeve_1_cointegration",
            "sleeve_4_pca_factor_residual",
            "sleeve_8_funding_aware",
            "sleeve_9_multi_asset_basket",
        ):
            pre_cut = generate_sleeve_signals(sid, p_rogue, as_of_ts_ms=t_239_rc)
            pre_none = [s for s in generate_sleeve_signals(sid, p_rogue) if s.ts_ms <= t_239_open]
            self.assertGreater(len(pre_cut), 0, sid)
            self.assertEqual(pre_cut, pre_none, f"Shifted-right rogue broke causality for {sid}")

        # 2) Asymmetric healthy (240, 235, 225, 210) + 2 rogue (225@160..384 and 250@150..399)
        asym_base = {
            "BTC": panel["BTC"],
            "ETH": panel["ETH"][5:],
            "SOL": panel["SOL"][15:],
            "XRP": panel["XRP"][30:],
        }
        s1_asym_base = generate_sleeve_signals("sleeve_1_cointegration", asym_base)
        self.assertGreater(len(s1_asym_base), 0)
        for s_idx, e_idx in ((160, 384), (150, 399)):
            p_asym = copy.deepcopy(asym_base)
            p_asym["ROGUE_1"] = _make_shifted_bars("ROGUE_1", s_idx, e_idx, 18.0, 3)
            p_asym["ROGUE_2"] = _make_shifted_bars("ROGUE_2", s_idx, e_idx, 24.0, 4)
            d_asym = _prepare_causal_data(p_asym)
            self.assertIsNotNone(d_asym)
            assert d_asym is not None
            self.assertEqual(d_asym.coins, ("BTC", "ETH", "SOL", "XRP"))
            self.assertEqual(len(d_asym.timestamps_ms), 210)
            s1_none_pre = [s for s in generate_sleeve_signals("sleeve_1_cointegration", p_asym) if s.ts_ms <= t_239_open]
            self.assertEqual(s1_asym_base, s1_none_pre)

        # 3) Combined: 4 healthy + 2 shifted-right rogue + 6 short tail coins
        p_comb = copy.deepcopy(p_rogue)
        for k in range(6):
            p_comb[f"SHORT_{k}"] = _make_shifted_bars(f"SHORT_{k}", 180, 239, 5.0 + k, 10 + k)
        d_comb = _prepare_causal_data(p_comb)
        self.assertIsNotNone(d_comb)
        assert d_comb is not None
        self.assertEqual(d_comb.coins, ("BTC", "ETH", "SOL", "XRP"))
        self.assertEqual(len(d_comb.timestamps_ms), 240)

        # 4) Disjoint equal-length clusters retain the larger cluster
        p_disjoint = {
            "BTC": panel["BTC"][:100],
            "ETH": panel["ETH"][:100],
            "AVAX": _make_shifted_bars("AVAX", 100, 199, 30.0, 20),
            "SOL": panel["SOL"][100:200],
            "XRP": panel["XRP"][100:200],
        }
        d_disj = _prepare_causal_data(p_disjoint)
        self.assertIsNotNone(d_disj)
        assert d_disj is not None
        self.assertEqual(d_disj.coins, ("AVAX", "SOL", "XRP"))
        self.assertEqual(len(d_disj.timestamps_ms), 100)

    def test_staggered_start_with_future_listed_coin_preserves_prefix_signals(self) -> None:
        full = _build_fixture_panel(("BTC", "ETH", "SOL"), 0, 239)
        t_cut = 160
        t_cut_ts = full["BTC"][t_cut].ts_ms
        t_end_ts = full["BTC"][-1].ts_ms

        staggered = {
            "BTC": full["BTC"],
            "ETH": full["ETH"][5:],
            "SOL": full["SOL"][10:],
        }
        staggered_with_new = copy.deepcopy(staggered)
        staggered_with_new["NEW_FUTURE_COIN"] = [
            PitBar(
                full["ETH"][idx].ts_ms,
                "NEW_FUTURE_COIN",
                12.0,
                12.2,
                11.8,
                12.0 * (1.0 + 0.005 * math.sin(idx)),
                5e3,
                12.0,
                12.0,
                0.0,
                1e5,
                11.99,
                12.01,
                5e4,
                5e4,
                full["ETH"][idx].event_ts_ms,
                full["ETH"][idx].receipt_ts_ms,
            )
            for idx in range(t_cut + 1, t_cut + 60)
        ]

        for sid in ("sleeve_1_cointegration", "sleeve_8_funding_aware", "sleeve_9_multi_asset_basket"):
            base_pre = [s for s in generate_sleeve_signals(sid, staggered) if s.ts_ms <= t_cut_ts]
            none_pre = [s for s in generate_sleeve_signals(sid, staggered_with_new) if s.ts_ms <= t_cut_ts]
            end_pre = [
                s for s in generate_sleeve_signals(sid, staggered_with_new, as_of_ts_ms=t_end_ts)
                if s.ts_ms <= t_cut_ts
            ]
            self.assertGreater(len(base_pre), 0, f"Expected staggered signals <= t_cut for {sid}")
            self.assertEqual(base_pre, none_pre, f"Staggered late listing broke {sid} with as_of_ts_ms=None")
            self.assertEqual(base_pre, end_pre, f"Staggered late listing broke {sid} with as_of_ts_ms=t_end")

        # Co-listed future pair must also both be pruned cleanly
        staggered_with_two = copy.deepcopy(staggered_with_new)
        staggered_with_two["NEW_FUTURE_COIN_2"] = [
            PitBar(
                full["ETH"][idx].ts_ms,
                "NEW_FUTURE_COIN_2",
                8.0,
                8.1,
                7.9,
                8.0 * (1.0 + 0.004 * math.cos(idx)),
                5e3,
                8.0,
                8.0,
                0.0,
                1e5,
                7.99,
                8.01,
                5e4,
                5e4,
                full["ETH"][idx].event_ts_ms,
                full["ETH"][idx].receipt_ts_ms,
            )
            for idx in range(t_cut + 1, t_cut + 60)
        ]
        s1_base = [s for s in generate_sleeve_signals("sleeve_1_cointegration", staggered) if s.ts_ms <= t_cut_ts]
        s1_two = [s for s in generate_sleeve_signals("sleeve_1_cointegration", staggered_with_two) if s.ts_ms <= t_cut_ts]
        self.assertEqual(s1_base, s1_two)

    def test_deep_staggered_base_coins_alone_and_with_future_clusters(self) -> None:
        full = _build_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 239)
        deep_base = {
            "BTC": full["BTC"],
            "ETH": full["ETH"][15:],
            "SOL": full["SOL"][20:],
        }
        t_cut_ts = full["BTC"][159].ts_ms
        t_end_ts = full["BTC"][-1].ts_ms

        d_base = _prepare_causal_data(deep_base)
        self.assertIsNotNone(d_base)
        assert d_base is not None
        self.assertEqual(d_base.coins, ("BTC", "ETH", "SOL"))
        self.assertEqual(len(d_base.timestamps_ms), 220)
        self.assertEqual(d_base.timestamps_ms[0], full["SOL"][20].ts_ms)
        self.assertEqual(d_base.timestamps_ms[-1], full["BTC"][239].ts_ms)

        deep_colisted = copy.deepcopy(deep_base)
        deep_colisted["NEW_A"] = _make_synth_future_bars(full["ETH"], "NEW_A", 161, 219, base_px=12.0)
        deep_colisted["NEW_B"] = _make_synth_future_bars(full["ETH"], "NEW_B", 161, 219, base_px=8.0)

        deep_offset = copy.deepcopy(deep_base)
        deep_offset["NEW_A"] = _make_synth_future_bars(full["ETH"], "NEW_A", 160, 219, base_px=12.0)
        deep_offset["NEW_B"] = _make_synth_future_bars(full["ETH"], "NEW_B", 162, 219, base_px=8.0)

        checked = (
            "sleeve_1_cointegration",
            "sleeve_4_pca_factor_residual",
            "sleeve_8_funding_aware",
            "sleeve_9_multi_asset_basket",
        )
        base_sigs = {sid: generate_sleeve_signals(sid, deep_base) for sid in checked}
        for v_name, v_panel in (("deep_colisted", deep_colisted), ("deep_offset", deep_offset)):
            d_v = _prepare_causal_data(v_panel)
            self.assertIsNotNone(d_v, v_name)
            assert d_v is not None
            self.assertEqual(d_v.coins, ("BTC", "ETH", "SOL"), v_name)
            self.assertEqual(len(d_v.timestamps_ms), 220, v_name)
            self.assertEqual(d_v.timestamps_ms, d_base.timestamps_ms, v_name)
            for sid in checked:
                base_pre = [s for s in base_sigs[sid] if s.ts_ms <= t_cut_ts]
                none_pre = [s for s in generate_sleeve_signals(sid, v_panel) if s.ts_ms <= t_cut_ts]
                end_pre = [
                    s for s in generate_sleeve_signals(sid, v_panel, as_of_ts_ms=t_end_ts)
                    if s.ts_ms <= t_cut_ts
                ]
                self.assertGreater(len(base_pre), 0, f"{v_name} empty base_pre for {sid}")
                self.assertEqual(base_pre, none_pre, f"{v_name} broke {sid} with as_of_ts_ms=None")
                self.assertEqual(base_pre, end_pre, f"{v_name} broke {sid} with as_of_ts_ms=t_end")

        # Incomplete explicit candidate (0 or 1 causal bar on FUT) must return [] without KeyError
        panel_fut = copy.deepcopy(full)
        panel_fut["FUT"] = _make_synth_future_bars(full["ETH"], "FUT", 100, 120, base_px=15.0)
        cand_3 = PairCandidate("BTC-ETH-FUT", ("BTC", "ETH", "FUT"), (0.4, 0.4, -0.8), 1.0, 0.01, 10.0, 1e6, 0.0, True)
        cand_4 = PairCandidate("BTC-ETH-SOL-FUT", ("BTC", "ETH", "SOL", "FUT"), (0.25, 0.25, -0.25, -0.25), 1.0, 0.01, 10.0, 1e6, 0.0, True)
        for fut_cutoff in (full["ETH"][99].receipt_ts_ms, full["ETH"][100].receipt_ts_ms):
            self.assertEqual(
                generate_sleeve_signals("sleeve_4_pca_factor_residual", panel_fut, as_of_ts_ms=fut_cutoff, candidate=cand_3),
                [],
            )
            self.assertEqual(
                generate_sleeve_signals("sleeve_9_multi_asset_basket", panel_fut, as_of_ts_ms=fut_cutoff, candidate=cand_4),
                [],
            )

        # sleeve_9 min_legs=3 passthrough: 3-coin (240, 240, 60) retains all 3 legs (60 bars),
        # while 4-coin (240, 240, 240, 60) prunes the 60-bar coin and keeps 3 x 240 bars.
        p3_short = {"BTC": full["BTC"], "ETH": full["ETH"], "SOL": full["SOL"][180:]}
        d3 = _prepare_causal_data(p3_short, min_legs=3)
        self.assertIsNotNone(d3)
        assert d3 is not None
        self.assertEqual(d3.coins, ("BTC", "ETH", "SOL"))
        self.assertEqual(len(d3.timestamps_ms), 60)
        s9_3 = generate_sleeve_signals("sleeve_9_multi_asset_basket", p3_short, warmup_bars=24)
        self.assertGreater(len(s9_3), 0)
        self.assertTrue(all(s.legs == ("BTC", "ETH", "SOL") for s in s9_3))

        p4_short = {"BTC": full["BTC"], "ETH": full["ETH"], "XRP": full["XRP"], "SOL": full["SOL"][180:]}
        d4 = _prepare_causal_data(p4_short, min_legs=3)
        self.assertIsNotNone(d4)
        assert d4 is not None
        self.assertEqual(d4.coins, ("BTC", "ETH", "XRP"))
        self.assertEqual(len(d4.timestamps_ms), 240)

        # Raw-dict event_ts_ms fallback uses bar_close_ts_ms / T+1 when event_ts_ms is absent
        raw_panel = {
            "BTC": [
                {"ts_ms": 1_000 + i * 1_000, "T": 1_999 + i * 1_000, "close": 100.0 + i, "volume": 10.0}
                for i in range(5)
            ],
            "ETH": [
                {"ts_ms": 1_000 + i * 1_000, "bar_close_ts_ms": 2_000 + i * 1_000, "close": 50.0 + i, "volume": 10.0}
                for i in range(5)
            ],
        }
        d_raw_mid = _prepare_causal_data(raw_panel, as_of_ts_ms=4_500)
        self.assertIsNotNone(d_raw_mid)
        assert d_raw_mid is not None
        # Bars 0,1,2 close at 2000,3000,4000 <= 4500; bar 3 (ts=4000, close=5000) must be excluded
        self.assertEqual(d_raw_mid.timestamps_ms, (1_000, 2_000, 3_000))

    def test_sleeve_9_basket_switch_resets_state_and_max_coins_1_guard(self) -> None:
        # Construct 5-coin panel where AVAX-BTC-ETH-SOL hits |z|>=1.6 at bar 35,
        # then LINK overtakes SOL in 24h volume at bar 36 with sub-threshold / opposite-sign z.
        rng = random.Random(909)
        coins = ("AVAX", "BTC", "ETH", "LINK", "SOL")
        panel: dict[str, list[PitBar]] = {c: [] for c in coins}
        for i in range(45):
            ts = BASE_TS_MS + i * HOUR_MS
            p_btc = 60_000.0 * math.exp(0.004 * math.sin(i * 0.3) + rng.gauss(0.0, 0.005))
            p_eth = 2_000.0 * math.exp(0.004 * math.sin(i * 0.3) + rng.gauss(0.0, 0.005))
            p_avax = 30.0 * math.exp(0.004 * math.sin(i * 0.3) + rng.gauss(0.0, 0.006))
            p_sol = 100.0 * math.exp(0.004 * math.sin(i * 0.3) + rng.gauss(0.0, 0.005))
            p_link = 15.0 * math.exp(0.004 * math.sin(i * 0.3) + rng.gauss(0.0, 0.005))
            if i == 35:
                p_avax *= 1.03  # 1.6 <= |z| < 4.5 on AVAX-BTC-ETH-SOL -> pos_dir = -1
            elif i >= 36:
                p_avax *= 0.998  # sub-threshold negative z on new basket AVAX-BTC-ETH-LINK
            vol_map = {
                "AVAX": 1e6,
                "BTC": 1e6,
                "ETH": 1e6,
                "SOL": 1e5 if i < 36 else 1e2,
                "LINK": 1e2 if i < 36 else 1e8,
            }
            px_map = {"AVAX": p_avax, "BTC": p_btc, "ETH": p_eth, "LINK": p_link, "SOL": p_sol}
            for c in coins:
                px = px_map[c]
                panel[c].append(PitBar(ts, c, px, px * 1.001, px * 0.999, px, vol_map[c], px, px, 0.0, 1e5, px * 0.9999, px * 1.0001, 1e5, 1e5, ts, ts))

        sigs = generate_sleeve_signals("sleeve_9_multi_asset_basket", panel, warmup_bars=24, refit_stride=12)
        bar35 = next(s for s in sigs if s.ts_ms == BASE_TS_MS + 35 * HOUR_MS)
        bar36 = next(s for s in sigs if s.ts_ms == BASE_TS_MS + 36 * HOUR_MS)
        self.assertEqual(bar35.legs, ("AVAX", "BTC", "ETH", "SOL"))
        self.assertTrue(any(abs(w) > 0.0 for w in bar35.target_weights))
        self.assertEqual(bar36.legs, ("AVAX", "BTC", "ETH", "LINK"))
        self.assertLess(abs(bar36.zscore), 1.6)
        self.assertEqual(bar36.target_weights, (0.0, 0.0, 0.0, 0.0))

        # max_coins=1 must never raise IndexError on any sleeve or baseline
        for sid in list_all_sleeve_ids():
            res = generate_sleeve_signals(sid, panel, max_coins=1)
            if sid in list_rv_sleeve_ids():
                if sid != "sleeve_13_directional_overlay":
                    self.assertEqual(res, [], f"Expected empty signals for {sid} with max_coins=1")
                else:
                    self.assertGreater(len(res), 0)
                    self.assertTrue(all(len(s.legs) == 1 for s in res))
            else:
                self.assertIsInstance(res, list)


class TestF09BacktestSimulator(unittest.TestCase):
    """F-09: Causal Execution, Tier-0 Fees, Funding, L2 Slippage & 2/3 MM Liquidation Tests."""

    def test_causal_t_to_t1_execution_and_latency_delay(self) -> None:
        panel = _build_fixture_panel(("ETH", "SOL"), 0, 40)
        with self.assertRaises(ValueError):
            simulate_pair_trade(panel, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0, delay_bars=0)
        rec = simulate_pair_trade(panel, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0, delay_bars=1, latency_ms=250)
        self.assertGreaterEqual(rec.entry_ts_ms, panel["ETH"][6].ts_ms + 250)
        self.assertAlmostEqual(rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd, rec.net_pnl_usd, places=9)

    def test_tier0_maker_1_5bps_and_taker_4_5bps_and_spot_fees(self) -> None:
        panel = _build_fixture_panel(("ETH", "SOL"), 0, 40)
        fees = FeeSchedule()
        rec_m = simulate_pair_trade(panel, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0, order_type="Alo", fee_schedule=fees)
        rec_t = simulate_pair_trade(panel, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0, order_type="Ioc", fee_schedule=fees)
        self.assertAlmostEqual(rec_t.fee_usd / rec_m.fee_usd, 3.0, places=4)

        spot_spec = AssetSpec("ETH/USDC", 10001, "spot", "", 4, 1, False, False, 1)
        f_spot_m = validate_sim_fill(spot_spec, 2000.0, 0.5, is_maker=True, fee_schedule=fees)
        f_spot_t = validate_sim_fill(spot_spec, 2000.0, 0.5, is_maker=False, fee_schedule=fees)
        self.assertAlmostEqual(f_spot_m.fee_usd, 1000.0 * 0.0004, places=6)
        self.assertAlmostEqual(f_spot_t.fee_usd, 1000.0 * 0.0007, places=6)

    def test_hourly_funding_cashflows_oracle_px_isolation(self) -> None:
        panel = {
            "ETH": [PitBar(BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0, 2000.0, 2000.0, 2000.0, 1e3, 2000.0, 2000.0, 0.0008, 1e5, 1999.9, 2000.1, 1e6, 1e6, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS) for i in range(20)],
            "SOL": [PitBar(BASE_TS_MS + i * HOUR_MS, "SOL", 100.0, 100.0, 100.0, 100.0, 1e3, 100.0, 100.0, -0.0008, 1e5, 99.995, 100.005, 1e6, 1e6, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS) for i in range(20)],
        }
        rec = simulate_pair_trade(panel, ("ETH", "SOL"), (-0.5, 0.5), 1, 11, 1_000.0, order_type="Alo")
        self.assertAlmostEqual(rec.gross_pnl_usd, 0.0, places=6)
        # 10 hours * $1,000 * 8 bps/hr = +$8.00
        self.assertAlmostEqual(rec.funding_usd, 8.0, places=2)
        self.assertAlmostEqual(rec.net_pnl_usd, rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd, places=9)

    def test_l2_spread_depth_slippage_and_partial_fills(self) -> None:
        regimes = _load_fixture("hl_market_regimes.json")
        s_norm = estimate_l2_slippage(regimes["l2_books"]["normal"]["ETH"], 500.0)
        s_thin = estimate_l2_slippage(regimes["l2_books"]["thin_liquidity"]["ETH"], 500.0)
        self.assertGreater(s_thin, s_norm)

        # Partial fill capping against thin bar depth
        thin_bar = PitBar(BASE_TS_MS, "ETH", 2000.0, 2002.0, 1998.0, 2000.0, 100.0, 2000.0, 2000.0, 0.0, 1e5, 1995.0, 2005.0, 100.0, 100.0, BASE_TS_MS, BASE_TS_MS)
        fill = simulate_order_fill(coin="ETH", is_buy=True, px=2000.0, sz=1.0, bar=thin_bar, latency_bars=1)
        self.assertTrue(fill.accepted)
        self.assertLess(fill.fill_ratio, 1.0)

        # Empty L2 book rejected
        zero_book = {"coin": "ETH", "time": BASE_TS_MS, "levels": [[], []]}
        rej = simulate_order_fill(coin="ETH", is_buy=True, sz=0.1, l2_book=zero_book, latency_bars=1)
        self.assertFalse(rej.accepted)

    def test_quantize_price_size_and_10_usd_min_notional_with_reduce_only_exempt(self) -> None:
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        eth_spec = specs.get_spec("ETH")
        self.assertFalse(validate_sim_fill(eth_spec, 1998.0, 0.005, reduce_only=False).accepted)
        self.assertTrue(validate_sim_fill(eth_spec, 2000.0, 0.0025, reduce_only=True, position_abs_sz=0.0025).accepted)

        panel = _build_fixture_panel(("XRP", "ETH"), 0, 30)
        rec_small = simulate_pair_trade(panel, ("XRP", "ETH"), (-0.5, 0.5), 5, 15, 15.0, specs=specs)
        self.assertEqual(rec_small.notional_usd, 0.0)
        self.assertIn("REJECT", rec_small.exit_reason)

    def test_cross_vs_isolated_margin_three_zones_and_2_3_mm_liquidation(self) -> None:
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        accounts = _load_fixture("hl_accounts.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        z1 = evaluate_liquidation_state(clearinghouse_state=accounts["acct_1000"]["clearinghouseState"], specs=specs)
        self.assertFalse(z1["book_liquidation"])
        self.assertFalse(z1["backstop_liquidation"])

        z2_state = copy.deepcopy(accounts["acct_backstop_liq_cross"]["clearinghouseState"])
        z2_state["crossMarginSummary"]["accountValue"] = "36.0"
        z2 = evaluate_liquidation_state(clearinghouse_state=z2_state, specs=specs)
        self.assertTrue(z2["book_liquidation"])
        self.assertFalse(z2["backstop_liquidation"])
        self.assertFalse(z2["seizes_all_cross"])

        z3 = check_margin_and_liquidation(clearinghouse_state=accounts["acct_backstop_liq_cross"]["clearinghouseState"], specs=specs)
        self.assertTrue(z3["backstop_liquidation"])
        self.assertTrue(z3["seizes_all_cross"])
        self.assertEqual(z3["remaining_cross_equity_usd"], 0.0)

        iso = evaluate_liquidation_state(clearinghouse_state=accounts["acct_backstop_liq_isolated"]["clearinghouseState"], specs=specs)
        self.assertTrue(iso["isolated_liquidated"])
        self.assertAlmostEqual(iso["remaining_cross_equity_usd"], 900.0, places=4)

    def test_cost_stress_1x_1_5x_2x_3x_monotonic_degradation(self) -> None:
        panel = _build_fixture_panel(("ETH", "SOL"), 0, 150)
        totals: list[float] = []
        for mult in (1.0, 1.5, 2.0, 3.0):
            recs = run_pair_backtest(panel, cost_multiplier=mult)
            self.assertGreater(len(recs), 0)
            for r in recs:
                self.assertAlmostEqual(r.gross_pnl_usd - r.fee_usd + r.funding_usd - r.slippage_usd, r.net_pnl_usd, places=9)
            totals.append(math.fsum(r.net_pnl_usd for r in recs))
        self.assertGreaterEqual(totals[0], totals[1] - 1e-9)
        self.assertGreaterEqual(totals[1], totals[2] - 1e-9)
        self.assertGreaterEqual(totals[2], totals[3] - 1e-9)

    def test_only_isolated_and_delisted_asset_handling_in_backtest(self) -> None:
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel = _build_fixture_panel(("MATIC", "XTEN", "ETH"), 0, 30, aliases={"MATIC": "SOL", "XTEN": "XRP"})
        rec_delisted = simulate_pair_trade(panel, ("MATIC", "ETH"), (-0.5, 0.5), 5, 15, 500.0, specs=specs)
        self.assertEqual(rec_delisted.notional_usd, 0.0)
        self.assertIn("DELISTED", rec_delisted.exit_reason)

        rec_iso_cross = simulate_pair_trade(panel, ("XTEN", "ETH"), (-0.5, 0.5), 5, 15, 500.0, specs=specs, margin_mode="cross")
        self.assertEqual(rec_iso_cross.notional_usd, 0.0)
        self.assertIn("ONLY_ISOLATED", rec_iso_cross.exit_reason)

    def test_mae_tracking_and_pnl_conservation_invariant(self) -> None:
        # ETH drops 10% mid-trade then recovers 12% by exit -> positive net PnL with large MAE
        eth = []
        sol = []
        for i in range(25):
            px_e = 2000.0 * (0.90 if 8 <= i <= 12 else (1.03 if i >= 14 else 1.0))
            px_s = 100.0
            ts = BASE_TS_MS + i * HOUR_MS
            eth.append(PitBar(ts, "ETH", px_e, px_e, px_e, px_e, 1e4, px_e, px_e, 0.0, 1e5, px_e * 0.9999, px_e * 1.0001, 1e6, 1e6, ts, ts))
            sol.append(PitBar(ts, "SOL", px_s, px_s, px_s, px_s, 1e4, px_s, px_s, 0.0, 1e5, px_s * 0.9999, px_s * 1.0001, 1e6, 1e6, ts, ts))
        rec = simulate_pair_trade({"ETH": eth, "SOL": sol}, ("ETH", "SOL"), (0.5, -0.5), 4, 18, 1_000.0, order_type="Alo")
        self.assertGreater(rec.max_adverse_excursion_usd, 40.0)
        self.assertGreater(rec.net_pnl_usd, 0.0)
        self.assertAlmostEqual(rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd, rec.net_pnl_usd, places=9)

    def test_forced_direction_and_empty_or_short_panel_guards(self) -> None:
        self.assertEqual(run_pair_backtest({}), [])
        panel = _build_fixture_panel(("ETH", "SOL"), 420, 539)
        recs = run_pair_backtest(panel, forced_direction={"ETH": 1.0, "SOL": -1.0})
        self.assertGreater(len(recs), 0)
        self.assertLess(math.fsum(r.funding_usd for r in recs), 0.0)

    def test_backtest_config_override_precedence_all_four_functions(self) -> None:
        panel = _build_fixture_panel(("ETH", "SOL"), 0, 120)
        cfg = BacktestConfig(
            delay_bars=2,
            latency_ms=500,
            default_order_type="Alo",
            margin_mode="isolated",
            cost_multiplier=2.0,
        )
        # 1. simulate_order_fill
        bar = panel["ETH"][6]
        f_cfg = simulate_order_fill(coin="ETH", is_buy=True, px=bar.close, sz=0.5, bar=bar, config=cfg)
        f_kw = simulate_order_fill(
            coin="ETH", is_buy=True, px=bar.close, sz=0.5, bar=bar,
            latency_bars=2, latency_ms=500, order_type="Alo", cost_multiplier=2.0,
        )
        self.assertEqual(f_cfg, f_kw)
        f_ovr = simulate_order_fill(coin="ETH", is_buy=True, px=bar.close, sz=0.5, bar=bar, config=cfg, order_type="Ioc")
        self.assertFalse(f_ovr.is_maker)
        self.assertAlmostEqual(f_ovr.fee_usd, f_cfg.fee_usd * 3.0, places=9)

        # 2. simulate_pair_trade
        rec_cfg = simulate_pair_trade(panel, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0, config=cfg)
        rec_kw = simulate_pair_trade(
            panel, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0,
            delay_bars=2, latency_ms=500, order_type="Alo", margin_mode="isolated", cost_multiplier=2.0,
        )
        self.assertEqual(rec_cfg, rec_kw)
        self.assertEqual(rec_cfg.entry_ts_ms, panel["ETH"][7].ts_ms + 500)
        rec_ovr = simulate_pair_trade(panel, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0, config=cfg, delay_bars=1)
        self.assertEqual(rec_ovr.entry_ts_ms, panel["ETH"][6].ts_ms + 500)

        # 3. simulate_signals_backtest
        sigs = generate_sleeve_signals("sleeve_1_cointegration", panel)
        cfg_sig = BacktestConfig(delay_bars=2, default_order_type="Ioc", cost_multiplier=3.0)
        sb_cfg = simulate_signals_backtest(panel, sigs, config=cfg_sig)
        sb_kw = simulate_signals_backtest(panel, sigs, delay_bars=2, order_type="Ioc", cost_multiplier=3.0)
        sb_def = simulate_signals_backtest(panel, sigs)
        self.assertEqual(sb_cfg, sb_kw)
        self.assertGreater(len(sb_cfg), 0)
        self.assertGreater(math.fsum(r.fee_usd for r in sb_cfg), math.fsum(r.fee_usd for r in sb_def) * 5.0)

        # 4. run_pair_backtest
        rb_cfg = run_pair_backtest(panel, config=cfg)
        rb_kw = run_pair_backtest(
            panel, delay_bars=2, latency_ms=500, order_type="Alo", margin_mode="isolated", cost_multiplier=2.0,
        )
        self.assertEqual(rb_cfg, rb_kw)

    def test_ruin_floor_bankruptcy_clamp_zone2_and_time_exit(self) -> None:
        # Case A: Zone 2 BOOK_LIQUIDATION_CROSS with shallow exit depth & 2x costs
        eth_a: list[PitBar] = []
        sol_a: list[PitBar] = []
        for i in range(15):
            ts = BASE_TS_MS + i * HOUR_MS
            px_e = 2000.0 * (1.03 if i >= 7 else 1.0)
            px_s = 100.0
            depth = 20.0 if i >= 7 else 1e6
            vol = 0.05 if i >= 7 else 1e4
            eth_a.append(PitBar(ts, "ETH", px_e, px_e, px_e, px_e, vol, px_e, px_e, 0.0, 1e5, px_e * 0.99, px_e * 1.01, depth, depth, ts, ts))
            sol_a.append(PitBar(ts, "SOL", px_s, px_s, px_s, px_s, vol, px_s, px_s, 0.0, 1e5, px_s * 0.99, px_s * 1.01, depth, depth, ts, ts))
        rec_z2 = simulate_pair_trade(
            {"ETH": eth_a, "SOL": sol_a}, ("ETH", "SOL"), (-0.5, 0.5), 4, 12,
            1_000.0, initial_equity_usd=45.0, order_type="Ioc", cost_multiplier=2.0, margin_mode="cross",
        )
        self.assertEqual(rec_z2.exit_reason, "BOOK_LIQUIDATION_CROSS")
        self.assertGreaterEqual(rec_z2.net_pnl_usd, -45.0 - 1e-9)
        self.assertAlmostEqual(rec_z2.gross_pnl_usd - rec_z2.fee_usd + rec_z2.funding_usd - rec_z2.slippage_usd, rec_z2.net_pnl_usd, places=9)

        # Case B: TIME_EXIT with shallow exit depth & 2x costs
        eth_b: list[PitBar] = []
        sol_b: list[PitBar] = []
        for i in range(15):
            ts = BASE_TS_MS + i * HOUR_MS
            px_e = 2000.0
            px_s = 100.0
            depth = 15.0 if i == 13 else 1e6
            vol = 0.05 if i == 13 else 1e4
            sp_w = 0.01 if i == 13 else 0.0001
            eth_b.append(PitBar(ts, "ETH", px_e, px_e, px_e, px_e, vol, px_e, px_e, 0.0, 1e5, px_e * (1.0 - sp_w), px_e * (1.0 + sp_w), depth, depth, ts, ts))
            sol_b.append(PitBar(ts, "SOL", px_s, px_s, px_s, px_s, vol, px_s, px_s, 0.0, 1e5, px_s * (1.0 - sp_w), px_s * (1.0 + sp_w), depth, depth, ts, ts))
        rec_te = simulate_pair_trade(
            {"ETH": eth_b, "SOL": sol_b}, ("ETH", "SOL"), (-0.5, 0.5), 4, 12,
            1_000.0, initial_equity_usd=45.0, order_type="Ioc", cost_multiplier=2.0, margin_mode="cross",
        )
        self.assertEqual(rec_te.exit_reason, "TIME_EXIT")
        self.assertGreaterEqual(rec_te.net_pnl_usd, -45.0 - 1e-9)
        self.assertAlmostEqual(rec_te.gross_pnl_usd - rec_te.fee_usd + rec_te.funding_usd - rec_te.slippage_usd, rec_te.net_pnl_usd, places=9)

        # Case C: Isolated TIME_EXIT clamps per-leg deficit without eroding profitable leg
        rec_iso = simulate_pair_trade(
            {"ETH": eth_b, "SOL": sol_b}, ("ETH", "SOL"), (-0.5, 0.5), 4, 12,
            1_000.0, initial_equity_usd=45.0, order_type="Ioc", cost_multiplier=2.0, margin_mode="isolated",
        )
        self.assertGreaterEqual(rec_iso.net_pnl_usd, -45.0 - 1e-9)
        self.assertAlmostEqual(rec_iso.gross_pnl_usd - rec_iso.fee_usd + rec_iso.funding_usd - rec_iso.slippage_usd, rec_iso.net_pnl_usd, places=9)

    def test_latency_ms_extra_bars_tail_bounds_no_oob_crash(self) -> None:
        panel = _build_fixture_panel(("ETH", "SOL"), 0, 19)
        sigs = [
            SleeveSignal(panel["ETH"][15].ts_ms, "sleeve_1_cointegration", "ETH-SOL", ("ETH", "SOL"), (-0.5, 0.5), 2.1, 15.0, 4.0, 0.8, "CALM"),
            SleeveSignal(panel["ETH"][17].ts_ms, "sleeve_1_cointegration", "ETH-SOL", ("ETH", "SOL"), (-0.5, 0.5), 2.2, 15.0, 4.0, 0.8, "CALM"),
            SleeveSignal(panel["ETH"][18].ts_ms, "sleeve_1_cointegration", "ETH-SOL", ("ETH", "SOL"), (0.0, 0.0), 0.1, 0.0, 0.0, 0.0, "CALM"),
        ]
        recs = simulate_signals_backtest(panel, sigs, delay_bars=1, latency_ms=2 * HOUR_MS)
        self.assertEqual(len(recs), 1)
        self.assertGreaterEqual(recs[0].entry_ts_ms, panel["ETH"][15].ts_ms + 2 * HOUR_MS)

        panel_long = _build_fixture_panel(("ETH", "SOL"), 0, 49)
        recs_rb = run_pair_backtest(panel_long, delay_bars=1, latency_ms=3 * HOUR_MS)
        recs_fd = run_pair_backtest(panel_long, forced_direction={"ETH": 1.0, "SOL": -1.0}, delay_bars=1, latency_ms=3 * HOUR_MS)
        self.assertGreater(len(recs_fd), 0)
        for r in recs_rb + recs_fd:
            self.assertAlmostEqual(r.gross_pnl_usd - r.fee_usd + r.funding_usd - r.slippage_usd, r.net_pnl_usd, places=9)

    def test_maker_fill_prob_fallback_blend_and_partial_scale(self) -> None:
        panel = _build_fixture_panel(("ETH", "SOL"), 0, 19)
        bar = panel["ETH"][6]
        f_maker = simulate_order_fill(coin="ETH", is_buy=True, px=bar.close, sz=0.5, bar=bar, order_type="Alo")
        f_taker = simulate_order_fill(coin="ETH", is_buy=True, px=bar.close, sz=0.5, bar=bar, order_type="Ioc")

        cfg_blend = BacktestConfig(default_order_type="Alo", maker_fill_prob=0.5, maker_fallback_to_taker=True)
        f_blend = simulate_order_fill(coin="ETH", is_buy=True, px=bar.close, sz=0.5, bar=bar, config=cfg_blend)
        self.assertTrue(f_blend.accepted)
        self.assertAlmostEqual(f_blend.fee_usd, 0.5 * f_maker.fee_usd + 0.5 * f_taker.fee_usd, places=9)
        self.assertAlmostEqual(f_blend.slippage_usd, 0.5 * f_maker.slippage_usd + 0.5 * f_taker.slippage_usd, places=9)

        cfg_part = BacktestConfig(default_order_type="Alo", maker_fill_prob=0.5, maker_fallback_to_taker=False)
        f_part = simulate_order_fill(coin="ETH", is_buy=True, px=bar.close, sz=0.5, bar=bar, config=cfg_part)
        self.assertTrue(f_part.accepted)
        self.assertAlmostEqual(f_part.filled_sz, 0.25, places=6)
        self.assertAlmostEqual(f_part.fill_ratio, 0.5, places=6)

        # $16 * 0.5 = $8 < $10 min notional -> rejected cleanly
        f_small = simulate_order_fill(coin="ETH", is_buy=True, px=2000.0, sz=0.008, bar=bar, config=cfg_part)
        self.assertFalse(f_small.accepted)
        self.assertEqual(f_small.reason, "BELOW_MIN_NOTIONAL")

        # Small $50 pair under Alo + maker_fill_prob=0.5 + fallback=False hits BELOW_MIN_NOTIONAL
        # on partial exit and charges taker exit fee (1.5 bps entry + 4.5 bps exit ~= 6.0 bps)
        rec_small_exit = simulate_pair_trade(panel, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 50.0, config=cfg_part)
        self.assertGreater(rec_small_exit.notional_usd, 0.0)
        self.assertGreater(rec_small_exit.fee_usd / rec_small_exit.notional_usd * 10_000.0, 5.0)

    def test_dead_bar_exit_slippage_match_min_quantized_and_1leg_s13(self) -> None:
        # 1. Dead NO_DEPTH bar on exit incurs non-zero conservative stress slippage
        panel_liq = _build_fixture_panel(("ETH", "SOL"), 0, 20)
        panel_dead = copy.deepcopy(panel_liq)
        b_dead = panel_dead["ETH"][16]
        panel_dead["ETH"][16] = PitBar(
            b_dead.ts_ms, "ETH", b_dead.open, b_dead.high, b_dead.low, b_dead.close,
            0.0, b_dead.mark_px, b_dead.oracle_px, b_dead.funding_rate, b_dead.open_interest,
            b_dead.best_bid, b_dead.best_ask, 0.0, 0.0, b_dead.event_ts_ms, b_dead.receipt_ts_ms,
        )
        rec_liq = simulate_pair_trade(panel_liq, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0, order_type="Ioc")
        rec_dead = simulate_pair_trade(panel_dead, ("ETH", "SOL"), (-0.5, 0.5), 5, 15, 1_000.0, order_type="Ioc")
        self.assertGreater(rec_dead.slippage_usd, rec_liq.slippage_usd)
        self.assertAlmostEqual(rec_dead.gross_pnl_usd - rec_dead.fee_usd + rec_dead.funding_usd - rec_dead.slippage_usd, rec_dead.net_pnl_usd, places=9)

        # 2. match_min re-quantizes adjusted size to sz_decimals
        perp_meta, _ = _load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        panel_thin = _build_fixture_panel(("XRP", "ETH"), 0, 20)
        eb_x = panel_thin["XRP"][6]
        panel_thin["XRP"][6] = PitBar(
            eb_x.ts_ms, "XRP", eb_x.open, eb_x.high, eb_x.low, eb_x.close,
            eb_x.volume, eb_x.mark_px, eb_x.oracle_px, eb_x.funding_rate, eb_x.open_interest,
            eb_x.best_bid, eb_x.best_ask, 100.0, 100.0, eb_x.event_ts_ms, eb_x.receipt_ts_ms,
        )
        rec_mm = simulate_pair_trade(
            panel_thin, ("XRP", "ETH"), (-0.5, 0.5), 5, 15, 1_000.0,
            specs=specs, config=BacktestConfig(hedge_imbalance_mode="match_min"),
        )
        self.assertGreater(rec_mm.notional_usd, 0.0)
        self.assertAlmostEqual(rec_mm.gross_pnl_usd - rec_mm.fee_usd + rec_mm.funding_usd - rec_mm.slippage_usd, rec_mm.net_pnl_usd, places=9)

        # 3. 1-leg sleeve_13_directional_overlay on a 1-coin panel
        eth_up: list[PitBar] = []
        px = 1000.0
        for i in range(60):
            px *= 1.008 if i >= 20 else 1.0005
            ts = BASE_TS_MS + i * HOUR_MS
            eth_up.append(PitBar(ts, "ETH", px, px * 1.002, px * 0.998, px, 1e4, px, px, 0.0, 1e5, px * 0.9999, px * 1.0001, 1e6, 1e6, ts, ts))
        s13_sigs = generate_sleeve_signals("sleeve_13_directional_overlay", {"ETH": eth_up})
        bt_1leg = simulate_signals_backtest({"ETH": eth_up}, s13_sigs)
        self.assertGreater(len(bt_1leg), 0)
        for r in bt_1leg:
            self.assertAlmostEqual(r.gross_pnl_usd - r.fee_usd + r.funding_usd - r.slippage_usd, r.net_pnl_usd, places=9)


class TestM2BIntegrationAndPitSmoke(unittest.TestCase):
    """M2-B integration with real read-only pit_store.sqlite, M2-A caveats & AST purity."""

    def test_live_pit_store_sleeves_and_backtest_smoke(self) -> None:
        if not LIVE_PIT_DB.is_file():
            self.skipTest("data/hyperliquid_rv/pit_store.sqlite not present")
        with tempfile.TemporaryDirectory() as tmp:
            ro_copy = Path(tmp) / "pit_copy.sqlite"
            shutil.copy2(LIVE_PIT_DB, ro_copy)
            store = PitStore(ro_copy)
            coins = ["BTC", "ETH", "SOL", "AVAX", "LINK"]
            # 1. Historical 1h bars (zero-L2 depth fallback)
            panel_1h = store.get_panel(coins, "1h", 1_795_107_600_000, 160)
            sigs = generate_all_sleeve_signals(panel_1h, max_coins=5, max_pairs=2)
            self.assertGreaterEqual(len({s.sleeve_id for s in sigs}), 13)
            bt_1h = run_pair_backtest(panel_1h)
            self.assertGreater(len(bt_1h), 0)
            for rec in bt_1h:
                self.assertAlmostEqual(rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd, rec.net_pnl_usd, places=9)

            # 2. 15m tail bars where real L2 snapshots are causally joined
            panel_15m = store.get_panel(["ETH", "SOL"], "15m", 1_795_110_300_000, 120)
            bt_15m = run_pair_backtest(panel_15m)
            for rec in bt_15m:
                self.assertAlmostEqual(rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd, rec.net_pnl_usd, places=9)

            # 3. Signal backtest bridge on real 1h data
            s1_sigs = [s for s in sigs if s.sleeve_id == "sleeve_1_cointegration"]
            bt_sigs = simulate_signals_backtest(panel_1h, s1_sigs)
            for rec in bt_sigs:
                self.assertAlmostEqual(rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd, rec.net_pnl_usd, places=9)

    def test_mixed_presliced_panel_with_live_pit_store_explicit_cutoff(self) -> None:
        if not LIVE_PIT_DB.is_file():
            self.skipTest("data/hyperliquid_rv/pit_store.sqlite not present")
        with tempfile.TemporaryDirectory() as tmp:
            ro_copy = Path(tmp) / "pit_copy.sqlite"
            shutil.copy2(LIVE_PIT_DB, ro_copy)
            store = PitStore(ro_copy)
            t_cut = 1_795_107_600_000
            panel = store.get_panel(["BTC", "ETH", "SOL"], "1h", t_cut, 100)
            cands = discover_pairs(store, panel=panel, as_of_ts_ms=t_cut)
            self.assertGreater(len(cands), 0)
            sigs = generate_sleeve_signals("sleeve_1_cointegration", panel, candidate=cands[0], as_of_ts_ms=t_cut)
            self.assertGreater(len(sigs), 0)

    def test_pit_store_15m_35_coin_tail_stagger_and_4h_lit_pruning(self) -> None:
        if not LIVE_PIT_DB.is_file():
            self.skipTest("data/hyperliquid_rv/pit_store.sqlite not present")
        from src.hyperliquid_rv.research.sleeves import _prepare_causal_data

        with tempfile.TemporaryDirectory() as tmp:
            ro_copy = Path(tmp) / "pit_copy.sqlite"
            shutil.copy2(LIVE_PIT_DB, ro_copy)
            store = PitStore(ro_copy)

            # 15m lookback_bars=1000: 7 coins have 1 extra bar at tail; all 35 coins retained & aligned identically
            t_cut_15m = 1_795_109_400_000
            d_prev = _prepare_causal_data(store, interval="15m", lookback_bars=1000, as_of_ts_ms=t_cut_15m)
            d_none = _prepare_causal_data(store, interval="15m", lookback_bars=1000, as_of_ts_ms=None)
            self.assertIsNotNone(d_prev)
            self.assertIsNotNone(d_none)
            assert d_prev is not None and d_none is not None
            self.assertEqual(len(d_prev.coins), 35)
            self.assertEqual(d_none.coins, d_prev.coins)
            self.assertEqual(d_none.timestamps_ms, d_prev.timestamps_ms)
            for tail_coin in ("ADA", "FARTCOIN", "INIT", "LTC", "STRK", "SUI", "XPL"):
                self.assertIn(tail_coin, d_none.coins)

            s4_prev = generate_sleeve_signals(
                "sleeve_4_pca_factor_residual", store, interval="15m", lookback_bars=1000, as_of_ts_ms=t_cut_15m, max_coins=35
            )
            s4_none_pre = [
                s for s in generate_sleeve_signals(
                    "sleeve_4_pca_factor_residual", store, interval="15m", lookback_bars=1000, as_of_ts_ms=None, max_coins=35
                )
                if s.ts_ms <= t_cut_15m
            ]
            self.assertGreater(len(s4_prev), 0)
            self.assertEqual(s4_prev, s4_none_pre)

            # 4h lookback_bars=1000 keeps all 35 coins including LIT; lookback_bars=2500 prunes LIT cleanly
            d4_1000 = _prepare_causal_data(store, interval="4h", lookback_bars=1000, as_of_ts_ms=None)
            d4_2500 = _prepare_causal_data(store, interval="4h", lookback_bars=2500, as_of_ts_ms=None)
            self.assertIsNotNone(d4_1000)
            self.assertIsNotNone(d4_2500)
            assert d4_1000 is not None and d4_2500 is not None
            self.assertEqual(len(d4_1000.coins), 35)
            self.assertIn("LIT", d4_1000.coins)
            self.assertEqual(len(d4_2500.coins), 34)
            self.assertNotIn("LIT", d4_2500.coins)
            self.assertEqual(len(d4_2500.timestamps_ms), 2190)

            # Inject synthetic offset short coins (60 and 66 tail bars) on 15m PitStore copy
            s9_base = generate_sleeve_signals(
                "sleeve_9_multi_asset_basket", store, interval="15m", lookback_bars=1000, as_of_ts_ms=None, max_coins=35
            )
            self.assertGreater(len(s9_base), 0)
            btc_ts = store.get_raw_candle_timestamps("BTC", "15m")
            synth_rows = []
            for cname, tail_n, bpx in (("NEW_CO_60", 60, 12.0), ("NEW_CO_66", 66, 9.0)):
                for idx, (open_ts, close_ts) in enumerate(btc_ts[-tail_n:]):
                    px = bpx * (1.0 + 0.005 * math.sin(idx))
                    synth_rows.append(
                        {
                            "interval": "15m",
                            "coin": cname,
                            "ts_ms": open_ts,
                            "bar_close_ts_ms": close_ts,
                            "open": px,
                            "high": px * 1.01,
                            "low": px * 0.99,
                            "close": px,
                            "volume": 5e3,
                            "num_trades": 10,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": close_ts,
                        }
                    )
            store.upsert_candles(synth_rows)

            d_off = _prepare_causal_data(store, interval="15m", lookback_bars=1000, as_of_ts_ms=None)
            self.assertIsNotNone(d_off)
            assert d_off is not None
            self.assertEqual(len(d_off.coins), 35)
            self.assertNotIn("NEW_CO_60", d_off.coins)
            self.assertNotIn("NEW_CO_66", d_off.coins)
            self.assertEqual(d_off.coins, d_none.coins)
            self.assertEqual(len(d_off.timestamps_ms), 1000)
            self.assertEqual(d_off.timestamps_ms, d_none.timestamps_ms)
            self.assertEqual(d_off.closes, d_none.closes)

            s9_off = generate_sleeve_signals(
                "sleeve_9_multi_asset_basket", store, interval="15m", lookback_bars=1000, as_of_ts_ms=None, max_coins=35
            )
            self.assertEqual(s9_off, s9_base)

            # Inject >64-bar (+100 bars) ADA tail stagger into 15m PitStore copy
            ada_ts = store.get_raw_candle_timestamps("ADA", "15m")
            last_open, last_close = ada_ts[-1]
            ada_extra = [
                {
                    "interval": "15m",
                    "coin": "ADA",
                    "ts_ms": last_open + k * 900_000,
                    "bar_close_ts_ms": last_close + k * 900_000,
                    "open": 0.5,
                    "high": 0.51,
                    "low": 0.49,
                    "close": 0.5,
                    "volume": 1e4,
                    "num_trades": 5,
                    "event_ts_ms": last_close + k * 900_000,
                    "receipt_ts_ms": last_close + k * 900_000,
                }
                for k in range(1, 101)
            ]
            store.upsert_candles(ada_extra)
            d_stagger100 = _prepare_causal_data(store, interval="15m", lookback_bars=1000, as_of_ts_ms=None)
            self.assertEqual(d_stagger100, d_none)

            # PitStore as_of_ts_ms=None cutoff honors receipt_ts_ms > bar_close_ts_ms
            tiny_store = PitStore(Path(tmp) / "tiny_receipt.sqlite")
            tiny_rows = []
            for coin, bpx in (("BTC", 50_000.0), ("ETH", 2_500.0)):
                for i in range(40):
                    open_ts = BASE_TS_MS + i * HOUR_MS
                    close_ts = open_ts + HOUR_MS
                    tiny_rows.append(
                        {
                            "interval": "1h",
                            "coin": coin,
                            "ts_ms": open_ts,
                            "bar_close_ts_ms": close_ts,
                            "open": bpx,
                            "high": bpx * 1.01,
                            "low": bpx * 0.99,
                            "close": bpx * (1.0 + 0.002 * i),
                            "volume": 1e4,
                            "num_trades": 5,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": close_ts + 25,
                        }
                    )
            tiny_store.upsert_candles(tiny_rows)
            d_rc_none = _prepare_causal_data(tiny_store, interval="1h", lookback_bars=60, as_of_ts_ms=None)
            d_rc_explicit = _prepare_causal_data(
                tiny_store, interval="1h", lookback_bars=60, as_of_ts_ms=BASE_TS_MS + 40 * HOUR_MS + 25
            )
            self.assertIsNotNone(d_rc_none)
            assert d_rc_none is not None
            self.assertEqual(len(d_rc_none.timestamps_ms), 40)
            self.assertEqual(d_rc_none, d_rc_explicit)

    def test_pit_store_tail_stagger_with_future_coins_and_hash_uri_path(self) -> None:
        from src.hyperliquid_rv.research.sleeves import _prepare_causal_data

        with tempfile.TemporaryDirectory() as tmp:
            hash_dir = Path(tmp) / "pit#dir"
            hash_dir.mkdir(parents=True, exist_ok=True)
            store = PitStore(hash_dir / "pit#store.sqlite")
            panel_base = _build_fixture_panel(("ADA", "BTC", "ETH", "SOL"), 0, 239, aliases={"ADA": "XRP"})
            t0_ts = panel_base["BTC"][0].ts_ms
            rows = []
            for coin in ("BTC", "ETH", "SOL"):
                for b in panel_base[coin]:
                    close_ts = b.ts_ms + HOUR_MS
                    rows.append(
                        {
                            "interval": "1h",
                            "coin": coin,
                            "ts_ms": b.ts_ms,
                            "bar_close_ts_ms": close_ts,
                            "open": b.open,
                            "high": b.high,
                            "low": b.low,
                            "close": b.close,
                            "volume": b.volume,
                            "num_trades": 10,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": close_ts + 25,
                        }
                    )
            # ADA +100 tail bars (0..339) + 2 future coins (150..399)
            for idx in range(340):
                ts = t0_ts + idx * HOUR_MS
                close_ts = ts + HOUR_MS
                px = panel_base["ADA"][idx].close if idx < 240 else 0.55 * (1.0 + 0.01 * math.sin(0.2 * idx))
                rows.append(
                    {
                        "interval": "1h",
                        "coin": "ADA",
                        "ts_ms": ts,
                        "bar_close_ts_ms": close_ts,
                        "open": px,
                        "high": px * 1.01,
                        "low": px * 0.99,
                        "close": px,
                        "volume": 2e5,
                        "num_trades": 10,
                        "event_ts_ms": close_ts,
                        "receipt_ts_ms": close_ts + 25,
                    }
                )
            for cname, bpx, off in (("NEW_1", 12.0, 1.0), ("NEW_2", 8.0, 2.0)):
                for idx in range(150, 400):
                    ts = t0_ts + idx * HOUR_MS
                    close_ts = ts + HOUR_MS
                    px = bpx * (1.0 + 0.01 * math.sin(0.19 * idx + off))
                    rows.append(
                        {
                            "interval": "1h",
                            "coin": cname,
                            "ts_ms": ts,
                            "bar_close_ts_ms": close_ts,
                            "open": px,
                            "high": px * 1.01,
                            "low": px * 0.99,
                            "close": px,
                            "volume": 1e5,
                            "num_trades": 10,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": close_ts + 25,
                        }
                    )
            store.upsert_candles(rows)

            t_239_open = panel_base["BTC"][-1].ts_ms
            t_239_rc = t_239_open + HOUR_MS + 25
            d_cut = _prepare_causal_data(store, interval="1h", lookback_bars=240, as_of_ts_ms=t_239_rc)
            d_none = _prepare_causal_data(store, interval="1h", lookback_bars=240, as_of_ts_ms=None)
            self.assertIsNotNone(d_cut)
            self.assertIsNotNone(d_none)
            assert d_cut is not None and d_none is not None
            self.assertEqual(d_cut.coins, ("ADA", "BTC", "ETH", "SOL"))
            self.assertEqual(len(d_cut.timestamps_ms), 240)
            self.assertEqual(d_none, d_cut)

            s_cut = generate_sleeve_signals(
                "sleeve_1_cointegration", store, interval="1h", lookback_bars=240, as_of_ts_ms=t_239_rc
            )
            s_none_pre = [
                s
                for s in generate_sleeve_signals(
                    "sleeve_1_cointegration", store, interval="1h", lookback_bars=240, as_of_ts_ms=None
                )
                if s.ts_ms <= t_239_open
            ]
            self.assertGreater(len(s_cut), 0)
            self.assertEqual(s_cut, s_none_pre)

            # Verify '#' path PitStore resolves MAX(receipt_ts_ms, bar_close_ts_ms) without fallback loss
            hash_tiny = PitStore(hash_dir / "tiny#receipt.sqlite")
            tiny_rows = []
            for coin, bpx in (("BTC", 50_000.0), ("ETH", 2_500.0)):
                for i in range(40):
                    open_ts = BASE_TS_MS + i * HOUR_MS
                    close_ts = open_ts + HOUR_MS
                    tiny_rows.append(
                        {
                            "interval": "1h",
                            "coin": coin,
                            "ts_ms": open_ts,
                            "bar_close_ts_ms": close_ts,
                            "open": bpx,
                            "high": bpx * 1.01,
                            "low": bpx * 0.99,
                            "close": bpx * (1.0 + 0.002 * i),
                            "volume": 1e4,
                            "num_trades": 5,
                            "event_ts_ms": close_ts,
                            "receipt_ts_ms": close_ts + 25,
                        }
                    )
            hash_tiny.upsert_candles(tiny_rows)
            d_ht_none = _prepare_causal_data(hash_tiny, interval="1h", lookback_bars=60, as_of_ts_ms=None)
            d_ht_exp = _prepare_causal_data(
                hash_tiny, interval="1h", lookback_bars=60, as_of_ts_ms=BASE_TS_MS + 40 * HOUR_MS + 25
            )
            self.assertIsNotNone(d_ht_none)
            assert d_ht_none is not None
            self.assertEqual(len(d_ht_none.timestamps_ms), 40)
            self.assertEqual(d_ht_none, d_ht_exp)

    def test_m2b_ast_purity_and_permission_gate_extended(self) -> None:
        forbidden_pkgs = {"numpy", "scipy", "pandas", "statsmodels", "sklearn", "catboost", "hmmlearn", "fcntl", "tests.numpy"}
        m2_files = [
            "src/hyperliquid_rv/research/__init__.py",
            "src/hyperliquid_rv/research/universe.py",
            "src/hyperliquid_rv/research/stats.py",
            "src/hyperliquid_rv/research/regimes.py",
            "src/hyperliquid_rv/research/sleeves.py",
            "src/hyperliquid_rv/research/backtest_sim.py",
            "tests/hyperliquid_rv/test_stats_and_sleeves.py",
        ]
        for rel in m2_files:
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden_pkgs, f"Forbidden import {alias.name} in {rel}")
                        self.assertNotIn(alias.name, forbidden_pkgs)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden_pkgs, f"Forbidden import {node.module} in {rel}")
                    self.assertNotIn(node.module, forbidden_pkgs)

        diff_lines = ["+" + line for rel in m2_files for line in (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()]
        ok, violations = PermissionGate().inspect_candidate_diff(m2_files, "\n".join(diff_lines))
        self.assertTrue(ok, msg=f"PermissionGate rejected M2-B diff: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
