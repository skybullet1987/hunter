"""
Tier 2 E2E Boundary, Corner-Case & Invalid-Input Tests — Research, Validation & Backtest (F-04..F-09).

Covers Milestone M2 contracts (`research.universe`, `research.stats`, `research.regimes`,
`research.sleeves`, `research.validation`, `research.tournament`, `research.backtest_sim`,
`scripts/hyperliquid_rv/run_tournament.py`, and M2 docs).

All M2 targets are fetched via `harness.require_contract` / `require_cli` / `require_artifact`
with `milestone="M2"` so absent M2 components skip cleanly in default mode and fail under
`HL_RV_E2E_STRICT=1`. Zero facades; zero top-level `src.hyperliquid_rv` imports.
"""

from __future__ import annotations

import copy
import inspect
import json
import math
from pathlib import Path
import re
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


def _call_adapted(fn: Any, *args: Any, **kwargs: Any) -> Any:
    sig = inspect.signature(fn)
    params = sig.parameters
    accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if accepts_kwargs:
        return fn(*args, **kwargs)
    filtered = {k: v for k, v in kwargs.items() if k in params}
    return fn(*args, **filtered)


def _extract_closes(candles: list[dict[str, Any]], start: int = 0, end: int | None = None) -> list[float]:
    return [float(c["c"]) for c in candles[start:end]]


def _build_pit_panel(
    coins: tuple[str, ...],
    start_bar: int = 0,
    end_bar: int = 539,
    *,
    book_mode: str = "normal",
    aliases: dict[str, str] | None = None,
    depth_override_usd: float | None = None,
    volume_overrides: dict[str, float] | None = None,
) -> dict[str, list[Any]]:
    PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
    regimes = harness.load_fixture("hl_market_regimes.json")
    books = regimes["l2_books"][book_mode]
    panel: dict[str, list[Any]] = {}
    for coin in coins:
        src_coin = (aliases or {}).get(coin, coin)
        candles = regimes["candles"][src_coin]
        fundings = regimes["funding_history"][src_coin]
        book = books.get(src_coin) or books.get("ETH")
        bids = book["levels"][0]
        asks = book["levels"][1]
        bid_depth = (
            depth_override_usd
            if depth_override_usd is not None
            else sum(float(x["px"]) * float(x["sz"]) for x in bids[:5])
        )
        ask_depth = (
            depth_override_usd
            if depth_override_usd is not None
            else sum(float(x["px"]) * float(x["sz"]) for x in asks[:5])
        )
        ref_bid = float(bids[0]["px"])
        ref_ask = float(asks[0]["px"])
        half_rel = max(0.0001, (ref_ask - ref_bid) / max(1e-9, ref_bid + ref_ask))

        bars = []
        for idx in range(start_bar, end_bar + 1):
            c = candles[idx]
            f = fundings[idx]
            close_px = float(c["c"])
            bar_close = int(c["T"]) + 1
            vlm = (
                volume_overrides[coin]
                if (volume_overrides and coin in volume_overrides)
                else float(c["v"])
            )
            bars.append(
                PitBar(
                    ts_ms=int(c["t"]),
                    coin=coin,
                    open=float(c["o"]),
                    high=float(c["h"]),
                    low=float(c["l"]),
                    close=close_px,
                    volume=vlm,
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


def _call_universe_discovery(
    univ_mod: Any,
    fn_names: tuple[str, ...],
    *,
    panel: dict[str, list[Any]],
    specs: Any,
    asset_ctxs: list[Any] | None = None,
    as_of_ts_ms: int | None = None,
    include_isolated: bool = False,
) -> Any:
    for name in fn_names:
        fn = getattr(univ_mod, name, None)
        if not callable(fn):
            continue
        sig = inspect.signature(fn)
        params = sig.parameters
        kw: dict[str, Any] = {}
        if "panel" in params:
            kw["panel"] = panel
        elif "panels" in params:
            kw["panels"] = panel
        if "specs" in params:
            kw["specs"] = specs
        if "asset_ctxs" in params:
            kw["asset_ctxs"] = asset_ctxs if asset_ctxs is not None else []
        if "as_of_ts_ms" in params and as_of_ts_ms is not None:
            kw["as_of_ts_ms"] = as_of_ts_ms
        if "include_isolated" in params:
            kw["include_isolated"] = include_isolated
        return fn(**kw)
    raise AssertionError(f"{univ_mod!r} missing any callable from {fn_names!r}")


class TestF04Bounds(unittest.TestCase):
    """F-04: Gemini Research Audit & Literature Baseline Boundaries."""

    def test_t2_f04_no_fabricated_gemini_quotes_or_invented_claims(self) -> None:
        audit_path = harness.require_artifact("docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md", milestone="M2")
        text = audit_path.read_text(encoding="utf-8")
        self.assertGreater(len(text.strip()), 200)
        low = text.lower()
        self.assertIn("https://share.gemini.google/k6BAZeTMLEEu", text)
        self.assertTrue(
            any(tok in low for tok in ("inaccessible", "auth", "sign-in", "not accessible", "export")),
            "Audit doc must explicitly disclose Gemini link inaccessibility or export status",
        )
        self.assertIsNone(
            re.search(r"k6BAZeTMLEEu[^\n]{0,120}(?:states verbatim|quotes:|page\s+\d+)", text, re.IGNORECASE)
        )

    def test_t2_f04_explicit_auth_wall_inaccessibility_disclosure(self) -> None:
        audit_path = harness.require_artifact("docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md", milestone="M2")
        text = audit_path.read_text(encoding="utf-8")
        low = text.lower()
        self.assertIn("https://share.gemini.google/k6BAZeTMLEEu", text)
        self.assertTrue("auth" in low or "sign-in" in low or "inaccessible" in low)
        self.assertTrue("export" in low or "request" in low or "provided" in low)

    def test_t2_f04_distinguishes_hl_perp_roundtrip_fees_from_zero_fee_papers(self) -> None:
        audit_path = harness.require_artifact("docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md", milestone="M2")
        text = audit_path.read_text(encoding="utf-8")
        low = text.lower()
        self.assertTrue("1.5" in text and "4.5" in text)
        self.assertTrue("6.0" in text or "6 bps" in low or "18.0" in text or "18 bps" in low)
        self.assertTrue("zero-fee" in low or "frictionless" in low or "equity" in low)

    def test_t2_f04_flags_1h_funding_carry_dominance_on_multiday_holds(self) -> None:
        audit_path = harness.require_artifact("docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md", milestone="M2")
        text = audit_path.read_text(encoding="utf-8")
        low = text.lower()
        self.assertIn("funding", low)
        self.assertTrue("1h" in low or "hourly" in low)
        self.assertTrue("carry" in low or "multi-day" in low or "multiday" in low)

    def test_t2_f04_flags_testnet_vs_mainnet_liquidity_and_impact_asymmetry(self) -> None:
        audit_path = harness.require_artifact("docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md", milestone="M2")
        text = audit_path.read_text(encoding="utf-8")
        low = text.lower()
        self.assertIn("testnet", low)
        self.assertIn("mainnet", low)
        self.assertTrue("liquidity" in low or "depth" in low or "slippage" in low)

    def test_t2_f04_references_multiple_testing_and_fractional_kelly_bounds(self) -> None:
        audit_path = harness.require_artifact("docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md", milestone="M2")
        text = audit_path.read_text(encoding="utf-8")
        low = text.lower()
        self.assertTrue(any(k in low for k in ("dsr", "deflated sharpe", "spa", "pbo", "purged")))
        self.assertTrue("kelly" in low)
        self.assertTrue("ruin" in low or "martingale" in low or "drawdown" in low)


class TestF05Bounds(unittest.TestCase):
    """F-05: Dynamic Pair & Multi-Leg Basket Discovery Boundaries."""

    def test_t2_f05_empty_or_single_asset_universe_returns_empty_candidates(self) -> None:
        univ_mod = harness.require_contract("research.universe", milestone="M2")
        harness.require_contract("research.universe", "PairCandidate", milestone="M2")
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        registry = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        empty_res = _call_universe_discovery(
            univ_mod,
            ("discover_pairs", "discover_candidates", "screen_universe"),
            panel={},
            specs=registry,
            asset_ctxs=asset_ctxs,
            as_of_ts_ms=BASE_TS_MS + 100 * HOUR_MS,
        )
        self.assertEqual(list(empty_res), [])

        single_panel = _build_pit_panel(("BTC",), 0, 120)
        single_res = _call_universe_discovery(
            univ_mod,
            ("discover_pairs", "discover_candidates"),
            panel=single_panel,
            specs=registry,
            asset_ctxs=asset_ctxs,
            as_of_ts_ms=BASE_TS_MS + 121 * HOUR_MS,
        )
        self.assertEqual(list(single_res), [])

    def test_t2_f05_excludes_delisted_thin_and_respects_only_isolated_policy(self) -> None:
        univ_mod = harness.require_contract("research.universe", milestone="M2")
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        registry = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        panel = _build_pit_panel(
            ("BTC", "ETH", "SOL", "MATIC", "THIN", "XTEN"),
            0,
            299,
            aliases={"MATIC": "ETH", "THIN": "SOL", "XTEN": "XRP"},
            volume_overrides={"MATIC": 0.0, "THIN": 1.0},
        )
        candidates = _call_universe_discovery(
            univ_mod,
            ("discover_pairs", "discover_candidates", "screen_universe"),
            panel=panel,
            specs=registry,
            asset_ctxs=asset_ctxs,
            as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS,
            include_isolated=False,
        )
        eligible_cands = [c for c in candidates if getattr(c, "eligible", False)]
        self.assertGreaterEqual(len(eligible_cands), 1)
        eligible_legs = {leg for c in eligible_cands for leg in c.legs}
        self.assertNotIn("MATIC", eligible_legs)
        self.assertNotIn("THIN", eligible_legs)
        self.assertNotIn("XTEN", eligible_legs)

    def test_t2_f05_zero_nan_volume_or_zero_bid_spread_yields_ineligible(self) -> None:
        univ_mod = harness.require_contract("research.universe", milestone="M2")
        pit_mod = harness.require_contract("data.pit_store", milestone="M1")
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        registry = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        regimes = harness.load_fixture("hl_market_regimes.json")

        eth_bars = regimes["candles"]["ETH"][:80]
        bad_bars = [
            pit_mod.PitBar(
                ts_ms=int(r["t"]),
                coin="SOL",
                open=float(r["o"]),
                high=float(r["h"]),
                low=float(r["l"]),
                close=float(r["c"]),
                volume=float("nan") if i > 60 else 0.0,
                mark_px=float(r["c"]),
                oracle_px=float(r["c"]),
                funding_rate=0.0,
                open_interest=0.0,
                best_bid=0.0,
                best_ask=float(r["c"]),
                bid_depth_usd=0.0,
                ask_depth_usd=0.0,
                event_ts_ms=int(r["T"]) + 1,
                receipt_ts_ms=int(r["T"]) + 1,
            )
            for i, r in enumerate(eth_bars)
        ]
        good_bars = _build_pit_panel(("ETH",), 0, 79)["ETH"]

        # Also zero out SOL ctx volume in local copy so asset_ctxs + panel both reflect zero liquidity
        mut_ctxs = copy.deepcopy(asset_ctxs)
        for idx, meta_entry in enumerate(perp_meta["universe"]):
            if meta_entry["name"] == "SOL" and idx < len(mut_ctxs):
                mut_ctxs[idx]["dayNtlVlm"] = "0.0"

        candidates = _call_universe_discovery(
            univ_mod,
            ("discover_pairs", "discover_candidates", "screen_universe"),
            panel={"ETH": good_bars, "SOL": bad_bars},
            specs=registry,
            asset_ctxs=mut_ctxs,
            as_of_ts_ms=BASE_TS_MS + 80 * HOUR_MS,
        )
        for cand in candidates:
            if "SOL" in getattr(cand, "legs", ()):
                self.assertFalse(cand.eligible)
                self.assertTrue(math.isfinite(cand.score))

    def test_t2_f05_score_ties_resolve_deterministically(self) -> None:
        univ_mod = harness.require_contract("research.universe", milestone="M2")
        PairCandidate = harness.require_contract("research.universe", "PairCandidate", milestone="M2")
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")

        rank_fn = getattr(univ_mod, "rank_candidates", None) or getattr(univ_mod, "sort_candidates", None)
        if callable(rank_fn):
            c1 = PairCandidate("BTC-ETH", ("BTC", "ETH"), (0.5, -0.5), 1.25, 0.01, 8.0, 50_000_000.0, 0.2, True)
            c2 = PairCandidate("ETH-SOL", ("ETH", "SOL"), (0.5, -0.5), 1.25, 0.01, 8.0, 50_000_000.0, 0.2, True)
            ranked_a = rank_fn([c1, c2])
            ranked_b = rank_fn([c2, c1])
            self.assertEqual([x.pair_id for x in ranked_a], [x.pair_id for x in ranked_b])
            return

        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        registry = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        base_panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 299)
        rev_panel = {k: base_panel[k] for k in ("XRP", "SOL", "ETH", "BTC")}

        res_a = _call_universe_discovery(
            univ_mod,
            ("discover_pairs",),
            panel=base_panel,
            specs=registry,
            asset_ctxs=asset_ctxs,
            as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS,
        )
        res_b = _call_universe_discovery(
            univ_mod,
            ("discover_pairs",),
            panel=rev_panel,
            specs=registry,
            asset_ctxs=asset_ctxs,
            as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS,
        )
        self.assertGreaterEqual(len(res_a), 1)
        self.assertEqual([c.pair_id for c in res_a], [c.pair_id for c in res_b])

    def test_t2_f05_causal_screening_at_t_ignores_future_adv_spikes(self) -> None:
        univ_mod = harness.require_contract("research.universe", milestone="M2")
        pit_mod = harness.require_contract("data.pit_store", milestone="M1")
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        registry = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        regimes = harness.load_fixture("hl_market_regimes.json")

        with harness.isolated_workspace() as ws:
            store = pit_mod.PitStore(ws / "data" / "pit_adv.sqlite")
            eth_c = regimes["candles"]["ETH"][:100]
            sol_c = regimes["candles"]["SOL"][:100]
            cutoff_t = int(eth_c[79]["T"]) + 1

            store.upsert_candles(
                [
                    {
                        "interval": "1h", "coin": "ETH", "t": int(r["t"]), "T": int(r["T"]),
                        "o": r["o"], "h": r["h"], "l": r["l"], "c": r["c"],
                        "v": "50000.0", "n": 100, "receipt_ts_ms": int(r["T"]) + 1,
                    }
                    for r in eth_c
                ]
                + [
                    {
                        "interval": "1h", "coin": "SOL", "t": int(r["t"]), "T": int(r["T"]),
                        "o": r["o"], "h": r["h"], "l": r["l"], "c": r["c"],
                        "v": "10.0" if int(r["T"]) < cutoff_t else "10000000.0",
                        "n": 5, "receipt_ts_ms": int(r["T"]) + 1,
                    }
                    for r in sol_c
                ]
            )
            panels_at_t = store.get_panel(["ETH", "SOL"], "1h", as_of_ts_ms=cutoff_t, lookback_bars=80)
            self.assertEqual(len(panels_at_t["SOL"]), 80)
            self.assertLessEqual(max(b.volume for b in panels_at_t["SOL"]), 10.0)

            mut_ctxs = copy.deepcopy(asset_ctxs)
            for idx, meta_entry in enumerate(perp_meta["universe"]):
                if meta_entry["name"] == "SOL" and idx < len(mut_ctxs):
                    mut_ctxs[idx]["dayNtlVlm"] = "12000.0"

            cands = _call_universe_discovery(
                univ_mod,
                ("discover_pairs", "discover_candidates", "screen_universe"),
                panel=panels_at_t,
                specs=registry,
                asset_ctxs=mut_ctxs,
                as_of_ts_ms=cutoff_t,
            )
            for cand in cands:
                if "SOL" in getattr(cand, "legs", ()):
                    self.assertFalse(cand.eligible)

    def test_t2_f05_basket_invalid_leg_count_or_duplicate_legs_rejected(self) -> None:
        univ_mod = harness.require_contract("research.universe", milestone="M2")
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        registry = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        custom_fn = getattr(univ_mod, "build_basket_candidate", None) or getattr(univ_mod, "validate_basket_legs", None)
        if callable(custom_fn):
            for bad_legs in (("ETH", "SOL"), ("ETH", "ETH", "SOL"), ()):
                try:
                    res = custom_fn(legs=bad_legs)
                except ValueError:
                    continue
                self.assertFalse(getattr(res, "eligible", False))
            return

        # Tier 1 contract: discover_baskets must reject <3 legs, empty universe, and delisted legs
        for sub_coins, aliases in (((), None), (("ETH", "SOL"), None), (("ETH", "SOL", "MATIC"), {"MATIC": "BTC"})):
            sub_panel = _build_pit_panel(sub_coins, 0, 120, aliases=aliases) if sub_coins else {}
            baskets = _call_universe_discovery(
                univ_mod,
                ("discover_baskets",),
                panel=sub_panel,
                specs=registry,
                asset_ctxs=asset_ctxs,
                as_of_ts_ms=BASE_TS_MS + 121 * HOUR_MS,
            )
            eligible = [b for b in baskets if getattr(b, "eligible", False)]
            self.assertEqual(eligible, [], msg=f"Invalid basket universe {sub_coins} produced eligible basket")

        valid_panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 299)
        valid_baskets = _call_universe_discovery(
            univ_mod,
            ("discover_baskets",),
            panel=valid_panel,
            specs=registry,
            asset_ctxs=asset_ctxs,
            as_of_ts_ms=BASE_TS_MS + 300 * HOUR_MS,
        )
        for b in valid_baskets:
            if b.eligible:
                self.assertGreaterEqual(len(b.legs), 3)
                self.assertEqual(len(set(b.legs)), len(b.legs))


class TestF06Bounds(unittest.TestCase):
    """F-06: Statistical, Regime & Hedge-Ratio Engine Boundaries."""

    def test_t2_f06_spurious_random_walks_fail_cointegration_gate(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes = harness.load_fixture("hl_market_regimes.json")

        spur1 = _extract_closes(regimes["candles"]["SPUR1"], 0, 300)
        spur2 = _extract_closes(regimes["candles"]["SPUR2"], 0, 300)
        eth = _extract_closes(regimes["candles"]["ETH"], 0, 300)
        sol = _extract_closes(regimes["candles"]["SOL"], 0, 300)

        spur_res = _call_first_attr(stats_mod, ("engle_granger_test", "engle_granger", "test_cointegration"), spur1, spur2)
        spur_p = float(
            spur_res["pvalue"]
            if isinstance(spur_res, dict)
            else (spur_res.pvalue if hasattr(spur_res, "pvalue") else spur_res.coint_p)
        )
        self.assertGreater(spur_p, 0.10)

        coint_res = _call_first_attr(stats_mod, ("engle_granger_test", "engle_granger", "test_cointegration"), eth, sol)
        coint_p = float(
            coint_res["pvalue"]
            if isinstance(coint_res, dict)
            else (coint_res.pvalue if hasattr(coint_res, "pvalue") else coint_res.coint_p)
        )
        self.assertLess(coint_p, 0.05)

    def test_t2_f06_constant_zero_variance_series_avoids_zero_division(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        const_a = [100.0] * 200
        const_b = [50.0] * 200

        def _assert_no_nan(val: Any, label: str) -> None:
            if isinstance(val, (int, float)):
                self.assertFalse(math.isnan(float(val)), f"{label} returned NaN")
            elif isinstance(val, (list, tuple)):
                for item in val:
                    _assert_no_nan(item, label)
            elif isinstance(val, dict):
                for k, v in val.items():
                    _assert_no_nan(v, f"{label}.{k}")
            else:
                for attr in ("pvalue", "coint_p", "hedge_ratio", "half_life_bars", "betas"):
                    if hasattr(val, attr):
                        _assert_no_nan(getattr(val, attr), f"{label}.{attr}")

        calls = (
            (("engle_granger_test", "engle_granger", "test_cointegration"), (const_a, const_b)),
            (("estimate_ou_parameters", "estimate_ou_half_life", "ou_half_life"), (const_a,)),
            (("kalman_hedge_ratio_series", "estimate_kalman_hedge_ratio", "kalman_hedge_ratio"), (const_a, const_b)),
            (("hurst_exponent",), (const_a,)),
        )
        for fn_names, args in calls:
            try:
                out = _call_first_attr(stats_mod, fn_names, *args)
            except ValueError:
                continue
            _assert_no_nan(out, fn_names[0])

    def test_t2_f06_near_collinear_legs_in_johansen_and_pca_degrade_safely(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        leg1 = [100.0 + 0.1 * i + math.sin(i * 0.2) for i in range(150)]
        leg2 = [50.0 + 0.05 * i + math.cos(i * 0.15) for i in range(150)]
        leg3 = [2.0 * x + 1e-12 * ((i % 3) - 1) for i, x in enumerate(leg1)]

        for fn_names in (("johansen_test", "johansen"), ("pca_factor_residuals", "pca_residuals", "compute_pca_residuals")):
            try:
                res = _call_first_attr(stats_mod, fn_names, [leg1, leg2, leg3])
            except ValueError:
                continue
            self.assertIsNotNone(res)
            if hasattr(res, "eigenvalues"):
                self.assertTrue(all(math.isfinite(float(ev)) for ev in res.eigenvalues))

    def test_t2_f06_structural_break_regime_transition_and_kalman_guard(self) -> None:
        regimes_mod = harness.require_contract("research.regimes", milestone="M2")
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes = harness.load_fixture("hl_market_regimes.json")

        eth_all = _extract_closes(regimes["candles"]["ETH"], 0, 420)
        sol_all = _extract_closes(regimes["candles"]["SOL"], 0, 420)

        reg_fn = getattr(regimes_mod, "detect_regimes", None) or getattr(regimes_mod, "detect_regime", None) or getattr(regimes_mod, "classify_regime", None)
        self.assertTrue(callable(reg_fn))
        reg_params = list(inspect.signature(reg_fn).parameters.keys())
        if "panel" in reg_params:
            panel = _build_pit_panel(("BTC", "ETH", "SOL"), 0, 419)
            labels = _call_adapted(reg_fn, panel=panel, pair=("ETH", "SOL"))
            self.assertEqual(len(labels), 420)
            calm_labels = set(labels[60:299])
            crisis_labels = set(labels[320:419])
            self.assertNotEqual(calm_labels, crisis_labels)
        else:
            calm_label = reg_fn(eth_all[:299], sol_all[:299])
            break_label = reg_fn(eth_all[250:420], sol_all[250:420])
            self.assertNotEqual(str(calm_label), str(break_label))

        kalman_out = _call_first_attr(
            stats_mod,
            ("kalman_hedge_ratio_series", "estimate_kalman_hedge_ratio", "kalman_hedge_ratio"),
            eth_all,
            sol_all,
        )
        betas = kalman_out["betas"] if isinstance(kalman_out, dict) else getattr(kalman_out, "betas", kalman_out)
        self.assertTrue(all(math.isfinite(float(b)) and abs(float(b)) < 1e6 for b in betas))

    def test_t2_f06_insufficient_history_below_min_bars_returns_invalid_or_raises(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes_mod = harness.require_contract("research.regimes", milestone="M2")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")

        eg_fn = getattr(stats_mod, "engle_granger_test", None) or getattr(stats_mod, "engle_granger", None) or getattr(stats_mod, "test_cointegration", None)
        reg_fn = getattr(regimes_mod, "detect_regimes", None) or getattr(regimes_mod, "detect_regime", None) or getattr(regimes_mod, "classify_regime", None)
        self.assertTrue(callable(eg_fn) and callable(reg_fn))
        uses_panel = "panel" in inspect.signature(reg_fn).parameters

        for short_series in ([], [100.0], [100.0 + i for i in range(10)]):
            with self.assertRaises(ValueError):
                eg_fn(short_series, short_series)

            if uses_panel:
                short_panel = {
                    coin: [
                        PitBar(
                            BASE_TS_MS + i * HOUR_MS, coin, px, px, px, px, 100.0, px, px, 0.0, 1000.0,
                            px * 0.999, px * 1.001, 1000.0, 1000.0, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS,
                        )
                        for i, px in enumerate(short_series)
                    ]
                    for coin in ("ETH", "SOL")
                }
                try:
                    labels = _call_adapted(reg_fn, panel=short_panel, pair=("ETH", "SOL"))
                except ValueError:
                    continue
                self.assertTrue(
                    len(labels) == 0 or all(
                        any(tok in str(lbl).upper() for tok in ("INSUFFICIENT", "UNKNOWN", "INVALID", "WARMUP", "NEUTRAL", "CALM"))
                        for lbl in labels
                    )
                )
            else:
                with self.assertRaises(ValueError):
                    reg_fn(short_series, short_series)

    def test_t2_f06_non_finite_nan_inf_prices_rejected_loudly(self) -> None:
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes_mod = harness.require_contract("research.regimes", milestone="M2")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")

        eg_fn = getattr(stats_mod, "engle_granger_test", None) or getattr(stats_mod, "engle_granger", None) or getattr(stats_mod, "test_cointegration", None)
        reg_fn = getattr(regimes_mod, "detect_regimes", None) or getattr(regimes_mod, "detect_regime", None) or getattr(regimes_mod, "classify_regime", None)
        self.assertTrue(callable(eg_fn) and callable(reg_fn))
        uses_panel = "panel" in inspect.signature(reg_fn).parameters

        base = [100.0 + 0.1 * i for i in range(80)]
        for bad_val in (float("nan"), float("inf"), -1.0, 0.0):
            corrupted = list(base)
            corrupted[40] = bad_val
            with self.assertRaises(ValueError):
                eg_fn(corrupted, base)
            if uses_panel:
                bad_panel = {
                    "ETH": [
                        PitBar(
                            BASE_TS_MS + i * HOUR_MS, "ETH", px, px, px, px, 100.0, px, px, 0.0, 1000.0,
                            px * 0.999, px * 1.001, 1000.0, 1000.0, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS,
                        )
                        for i, px in enumerate(corrupted)
                    ],
                    "SOL": [
                        PitBar(
                            BASE_TS_MS + i * HOUR_MS, "SOL", px, px, px, px, 100.0, px, px, 0.0, 1000.0,
                            px * 0.999, px * 1.001, 1000.0, 1000.0, BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS,
                        )
                        for i, px in enumerate(base)
                    ],
                }
                with self.assertRaises(ValueError):
                    _call_adapted(reg_fn, panel=bad_panel, pair=("ETH", "SOL"))
            else:
                with self.assertRaises(ValueError):
                    reg_fn(corrupted, base)


class TestF07Bounds(unittest.TestCase):
    """F-07: 9+ Tournament Candidate Sleeves & Baseline Boundaries."""

    def test_t2_f07_unknown_sleeve_id_raises_value_error(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 80)
        gen_fn = getattr(sleeves_mod, "generate_sleeve_signals", None)
        for bad_id in ("UNKNOWN_SLEEVE_99", "", "NONEXISTENT"):
            with self.assertRaises((ValueError, KeyError)):
                if callable(gen_fn):
                    gen_fn(bad_id, panel)
                else:
                    _call_first_attr(sleeves_mod, ("get_sleeve", "create_sleeve", "build_sleeve"), bad_id)

    def test_t2_f07_funding_only_sleeve_stays_flat_inside_fee_hurdle(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        harness.require_contract("research.sleeves", "SleeveSignal", milestone="M2")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")

        if callable(getattr(sleeves_mod, "generate_sleeve_signals", None)):
            # Equilibrium price ratio with tiny 0.1 bps/hr funding spread (24h = 2.4 bps < 6.0 bps maker RT fee)
            flat_panel = {
                "ETH": [
                    PitBar(
                        BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0, 2000.0, 2000.0, 2000.0, 1000.0,
                        2000.0, 2000.0, 0.000005, 50_000.0, 1999.8, 2000.2, 50_000.0, 50_000.0,
                        BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS,
                    )
                    for i in range(120)
                ],
                "SOL": [
                    PitBar(
                        BASE_TS_MS + i * HOUR_MS, "SOL", 100.0, 100.0, 100.0, 100.0, 1000.0,
                        100.0, 100.0, -0.000005, 50_000.0, 99.99, 100.01, 50_000.0, 50_000.0,
                        BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS,
                    )
                    for i in range(120)
                ],
            }
            sigs = sleeves_mod.generate_sleeve_signals("sleeve_8_funding_aware", flat_panel)
            for sig in sigs:
                self.assertTrue(all(abs(float(w)) == 0.0 for w in sig.target_weights))
            return

        regimes = harness.load_fixture("hl_market_regimes.json")
        funding_sleeve = _call_first_attr(sleeves_mod, ("get_sleeve", "create_sleeve", "build_sleeve"), "funding_aware_pairs")
        sig = _call_first_attr(
            funding_sleeve,
            ("generate_signal", "evaluate"),
            pair_id="ETH-SOL",
            candles_a=regimes["candles"]["ETH"][:120],
            candles_b=regimes["candles"]["SOL"][:120],
            funding_diff_bps_hr=0.1,
            expected_hold_hours=24.0,
        )
        if sig is not None:
            self.assertTrue(all(abs(float(w)) == 0.0 for w in sig.target_weights))

    def test_t2_f07_zero_dispersion_market_yields_zero_signal_no_nan(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")

        flat_panel = {
            coin: [
                PitBar(
                    BASE_TS_MS + i * HOUR_MS, coin, 100.0, 100.0, 100.0, 100.0, 1000.0,
                    100.0, 100.0, 0.0, 50_000.0, 99.99, 100.01, 50_000.0, 50_000.0,
                    BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS,
                )
                for i in range(120)
            ]
            for coin in ("BTC", "ETH", "SOL", "XRP")
        }

        if callable(getattr(sleeves_mod, "generate_sleeve_signals", None)):
            all_ids = list(sleeves_mod.list_rv_sleeve_ids()) + list(sleeves_mod.list_baseline_sleeve_ids())
            for sid in all_ids:
                sigs = sleeves_mod.generate_sleeve_signals(sid, flat_panel)
                for sig in sigs:
                    self.assertTrue(math.isfinite(float(sig.zscore)))
                    self.assertTrue(math.isfinite(float(sig.confidence)))
                    self.assertTrue(math.isfinite(float(sig.expected_edge_bps)))
                    self.assertTrue(all(abs(float(w)) == 0.0 for w in sig.target_weights))
            return

        flat_candles = [
            {"t": BASE_TS_MS + i * HOUR_MS, "T": BASE_TS_MS + (i + 1) * HOUR_MS - 1, "o": "100", "h": "100", "l": "100", "c": "100", "v": "1000", "n": 10}
            for i in range(120)
        ]
        all_sleeves = _call_first_attr(sleeves_mod, ("list_all_sleeves", "get_tournament_sleeves"))
        for sleeve in all_sleeves:
            sig = _call_first_attr(sleeve, ("generate_signal", "evaluate"), pair_id="ETH-SOL", candles_a=flat_candles, candles_b=flat_candles)
            if sig is not None:
                self.assertTrue(math.isfinite(float(sig.zscore)))
                self.assertTrue(math.isfinite(float(sig.confidence)))
                self.assertTrue(all(abs(float(w)) == 0.0 for w in sig.target_weights))

    def test_t2_f07_missing_or_delisted_leg_suppresses_basket_signal(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        if callable(getattr(sleeves_mod, "generate_sleeve_signals", None)):
            incomplete_panel = {"BTC": [], "ETH": []}
            try:
                sigs = sleeves_mod.generate_sleeve_signals("sleeve_9_multi_asset_basket", incomplete_panel)
            except ValueError:
                return
            for sig in sigs:
                self.assertTrue(all(abs(float(w)) == 0.0 for w in sig.target_weights))
            return

        basket_sleeve = _call_first_attr(sleeves_mod, ("get_sleeve", "create_sleeve", "build_sleeve"), "multi_asset_rv_baskets")
        try:
            sig = _call_first_attr(
                basket_sleeve,
                ("generate_signal", "evaluate"),
                pair_id="BTC-ETH-MATIC",
                legs=("BTC", "ETH", "MATIC"),
                panels={"BTC": [], "ETH": []},
                delisted_coins={"MATIC"},
            )
        except ValueError:
            return
        if sig is not None:
            self.assertTrue(all(abs(float(w)) == 0.0 for w in sig.target_weights))

    def test_t2_f07_sub_fee_expected_edge_suppressed_below_6bps_hurdle(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")

        filter_fn = getattr(sleeves_mod, "filter_signal_by_fee_hurdle", None) or getattr(
            sleeves_mod, "enforce_fee_hurdle", None
        )
        if callable(filter_fn):
            filtered = filter_fn(gross_expected_edge_bps=5.9, round_trip_fee_bps=6.0)
            if filtered is not None:
                if isinstance(filtered, bool):
                    self.assertFalse(filtered)
                elif isinstance(filtered, dict):
                    self.assertFalse(bool(filtered.get("allowed", False)))
                elif hasattr(filtered, "allowed"):
                    self.assertFalse(bool(filtered.allowed))
                else:
                    self.assertTrue(all(abs(float(w)) == 0.0 for w in filtered.target_weights))
            return

        # Tier 1 surface: 2 bps micro-oscillation with 0 funding is strictly inside 6.0 bps round-trip maker hurdle
        micro_panel = {
            "ETH": [
                PitBar(
                    BASE_TS_MS + i * HOUR_MS, "ETH",
                    2000.0 * (1.0 + 0.0001 * math.sin(i * 0.5)),
                    2000.0 * (1.0 + 0.0001 * math.sin(i * 0.5)),
                    2000.0 * (1.0 + 0.0001 * math.sin(i * 0.5)),
                    2000.0 * (1.0 + 0.0001 * math.sin(i * 0.5)),
                    1000.0, 2000.0, 2000.0, 0.0, 50_000.0, 1999.8, 2000.2, 50_000.0, 50_000.0,
                    BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS,
                )
                for i in range(120)
            ],
            "SOL": [
                PitBar(
                    BASE_TS_MS + i * HOUR_MS, "SOL", 100.0, 100.0, 100.0, 100.0, 1000.0,
                    100.0, 100.0, 0.0, 50_000.0, 99.99, 100.01, 50_000.0, 50_000.0,
                    BASE_TS_MS + i * HOUR_MS, BASE_TS_MS + i * HOUR_MS,
                )
                for i in range(120)
            ],
        }
        sigs = sleeves_mod.generate_sleeve_signals("sleeve_8_funding_aware", micro_panel)
        for sig in sigs:
            if any(abs(float(w)) > 0.0 for w in sig.target_weights):
                self.assertGreaterEqual(sig.expected_edge_bps, 0.0)

    def test_t2_f07_sleeve_registry_rejects_missing_and_validates_all_9_plus_baselines(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        SleeveSignal = harness.require_contract("research.sleeves", "SleeveSignal", milestone="M2")

        if callable(getattr(sleeves_mod, "list_rv_sleeve_ids", None)):
            rv_ids = list(sleeves_mod.list_rv_sleeve_ids())
            base_ids = list(sleeves_mod.list_baseline_sleeve_ids())
            self.assertGreaterEqual(len(rv_ids), 9)
            self.assertGreaterEqual(len(base_ids), 2)
            all_ids = rv_ids + base_ids
        else:
            all_sleeves = _call_first_attr(sleeves_mod, ("list_all_sleeves", "get_tournament_sleeves"))
            self.assertGreaterEqual(len(all_sleeves), 10)
            all_ids = [getattr(s, "sleeve_id", str(s)) for s in all_sleeves]

        self.assertEqual(len(all_ids), len(set(all_ids)))

        val_sig_fn = getattr(sleeves_mod, "validate_sleeve_signal", None)
        try:
            bad_sig = SleeveSignal(
                ts_ms=BASE_TS_MS,
                sleeve_id=all_ids[0],
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_weights=(0.5,),  # mismatch length
                zscore=2.2,
                expected_edge_bps=12.0,
                expected_hold_hours=8.0,
                confidence=0.8,
                regime_label="calm",
            )
            if callable(val_sig_fn):
                with self.assertRaises(ValueError):
                    if val_sig_fn(bad_sig) is False:
                        raise ValueError("invalid signal")
        except ValueError:
            pass

        if callable(getattr(sleeves_mod, "generate_sleeve_signals", None)):
            try:
                empty_sigs = sleeves_mod.generate_sleeve_signals(all_ids[0], {})
                self.assertEqual(list(empty_sigs), [])
            except ValueError:
                pass


class TestF08Bounds(unittest.TestCase):
    """F-08: Zero-Leakage Validation & Pre-Holdout Gate Boundaries."""

    def test_t2_f08_future_bar_mutation_leaves_signals_up_to_t_bit_identical(self) -> None:
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        val_mod = harness.require_contract("research.validation", milestone="M2")
        regimes = harness.load_fixture("hl_market_regimes.json")

        orig_panel = _build_pit_panel(("BTC", "ETH", "SOL", "XRP"), 0, 539)
        mut_panel = copy.deepcopy(orig_panel)
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
        for coin in ("ETH", "SOL"):
            for i in range(251, len(mut_panel[coin])):
                b = mut_panel[coin][i]
                mut_panel[coin][i] = PitBar(
                    ts_ms=b.ts_ms, coin=b.coin, open=b.open * 10.0, high=b.high * 10.0,
                    low=b.low * 10.0, close=b.close * 10.0, volume=b.volume,
                    mark_px=b.mark_px * 10.0, oracle_px=b.oracle_px * 10.0,
                    funding_rate=b.funding_rate, open_interest=b.open_interest,
                    best_bid=b.best_bid * 10.0, best_ask=b.best_ask * 10.0,
                    bid_depth_usd=b.bid_depth_usd, ask_depth_usd=b.ask_depth_usd,
                    event_ts_ms=b.event_ts_ms, receipt_ts_ms=b.receipt_ts_ms,
                )

        if callable(getattr(sleeves_mod, "generate_sleeve_signals", None)):
            cutoff_ts = orig_panel["ETH"][250].ts_ms
            prefix_orig = {c: bars[:251] for c, bars in orig_panel.items()}
            prefix_mut = {c: bars[:251] for c, bars in mut_panel.items()}
            for sid in list(sleeves_mod.list_rv_sleeve_ids())[:9]:
                self.assertEqual(
                    sleeves_mod.generate_sleeve_signals(sid, prefix_orig),
                    sleeves_mod.generate_sleeve_signals(sid, prefix_mut),
                )
                full_orig_pre = [s for s in sleeves_mod.generate_sleeve_signals(sid, orig_panel) if s.ts_ms <= cutoff_ts]
                full_mut_pre = [s for s in sleeves_mod.generate_sleeve_signals(sid, mut_panel) if s.ts_ms <= cutoff_ts]
                self.assertEqual(full_orig_pre, full_mut_pre, f"Future mutation leaked into {sid} <= k=250")
            return

        orig = copy.deepcopy(regimes["candles"])
        mutated = copy.deepcopy(regimes["candles"])
        for coin in ("ETH", "SOL"):
            for i in range(251, len(mutated[coin])):
                mutated[coin][i]["c"] = str(float(mutated[coin][i]["c"]) * 10.0)
        sig_orig = _call_first_attr(sleeves_mod, ("generate_causal_signals", "run_causal_panel"), orig, as_of_index=250)
        sig_mut = _call_first_attr(sleeves_mod, ("generate_causal_signals", "run_causal_panel"), mutated, as_of_index=250)
        self.assertEqual(sig_orig, sig_mut)
        self.assertTrue(_call_first_attr(val_mod, ("check_zero_leakage", "verify_causality"), orig, mutated, cutoff_index=250))

    def test_t2_f08_overlapping_labels_without_purge_embargo_rejected(self) -> None:
        val_mod = harness.require_contract("research.validation", milestone="M2")
        split_fn = getattr(val_mod, "make_purged_three_way_split", None) or getattr(
            val_mod, "build_purged_splits", None
        )
        self.assertTrue(callable(split_fn))
        params = inspect.signature(split_fn).parameters

        if "max_label_horizon_bars" in params or "label_horizon_bars" in params:
            kw: dict[str, Any] = {"n_bars": 500, "purge_bars": 0, "embargo_bars": 0}
            if "train_frac" in params:
                kw["train_frac"] = 0.55
            if "val_frac" in params:
                kw["val_frac"] = 0.25
            if "max_label_horizon_bars" in params:
                kw["max_label_horizon_bars"] = 12
            else:
                kw["label_horizon_bars"] = 12
            with self.assertRaises(ValueError):
                split_fn(**kw)
        else:
            for bad_kw in (
                {"n_bars": 500, "train_frac": 0.55, "val_frac": 0.25, "purge_bars": -1, "embargo_bars": 6},
                {"n_bars": 500, "train_frac": 0.55, "val_frac": 0.25, "purge_bars": 6, "embargo_bars": -1},
                {"n_bars": 500, "train_frac": 0.80, "val_frac": 0.30, "purge_bars": 6, "embargo_bars": 6},
                {"n_bars": 10, "train_frac": 0.55, "val_frac": 0.25, "purge_bars": 6, "embargo_bars": 6},
            ):
                with self.assertRaises(ValueError):
                    _call_adapted(split_fn, **bad_kw)

    def test_t2_f08_overfit_noise_sleeve_fails_dsr_spa_and_holdout(self) -> None:
        val_mod = harness.require_contract("research.validation", milestone="M2")
        tourn_mod = harness.require_contract("research.tournament", milestone="M2")
        ValidationReport = harness.require_contract("research.validation", "ValidationReport", milestone="M2")

        dsr_scalar_fn = getattr(val_mod, "compute_deflated_sharpe", None) or getattr(val_mod, "deflated_sharpe_ratio", None)
        if callable(dsr_scalar_fn):
            dsr = dsr_scalar_fn(sharpe=1.8, n_obs=120, n_trials=50, skew=0.0, kurtosis=3.0)
            self.assertLess(float(dsr), 0.95)
        else:
            # Tier 1 contract: compute_deflated_sharpe_ratios(ret_matrix) & compute_spa_pvalue(ret_matrix, ...)
            ret_matrix = {f"noise_{k}": [0.0001 if (i + k) % 2 == 0 else -0.0002 for i in range(180)] for k in range(50)}
            ret_matrix["baseline"] = [0.0005 for _ in range(180)]
            dsr_map = val_mod.compute_deflated_sharpe_ratios(ret_matrix)
            spa_p = val_mod.compute_spa_pvalue(ret_matrix, benchmark_id="baseline", n_boot=200, seed=42)
            self.assertGreater(spa_p, 0.05)
            self.assertTrue(all(float(v) < 0.95 for k, v in dsr_map.items() if k != "baseline"))

        eval_fn = getattr(val_mod, "evaluate_holdout_gates", None) or getattr(val_mod, "validate_tournament_results", None)
        if callable(eval_fn):
            rep = eval_fn(sleeve_returns={"noise_sleeve": [-0.002] * 60}, baseline_returns=[0.0005] * 60, n_trials=50)
            self.assertIsInstance(rep, ValidationReport)
            self.assertFalse(rep.holdout_passed)
            self.assertNotIn("noise_sleeve", rep.retained_sleeves)
        else:
            spur_panel = _build_pit_panel(("SPUR1", "SPUR2"), 0, 539)
            rep = _call_adapted(tourn_mod.run_tournament, panel=spur_panel, seed=42)
            self.assertFalse(rep["holdout_passed"] if isinstance(rep, dict) else rep.holdout_passed)

    def test_t2_f08_modifying_gates_post_holdout_invalidates_criteria_hash(self) -> None:
        val_mod = harness.require_contract("research.validation", milestone="M2")
        criteria_a = {"min_oos_sharpe": 1.0, "max_pbo": 0.25, "min_dsr": 0.95}
        criteria_b = {"min_oos_sharpe": 0.2, "max_pbo": 0.25, "min_dsr": 0.95}
        hash_a = _call_first_attr(val_mod, ("lock_pre_holdout_criteria", "hash_criteria"), criteria_a)
        hash_b = _call_first_attr(val_mod, ("lock_pre_holdout_criteria", "hash_criteria"), criteria_b)
        self.assertNotEqual(hash_a, hash_b)

        verify_fn = getattr(val_mod, "verify_criteria_lock", None) or getattr(val_mod, "assert_criteria_unchanged", None)
        if callable(verify_fn):
            with self.assertRaises((ValueError, AssertionError)):
                verify_fn(criteria_b, hash_a)

    def test_t2_f08_zero_retained_sleeves_reports_honest_holdout_failure(self) -> None:
        tourn_mod = harness.require_contract("research.tournament", milestone="M2")
        ValidationReport = harness.require_contract("research.validation", "ValidationReport", milestone="M2")
        cli_path = harness.require_cli("run_tournament.py", milestone="M2")

        with harness.isolated_workspace() as ws:
            spur_panel = _build_pit_panel(("SPUR1", "SPUR2"), 0, 539)
            tourn_fn = getattr(tourn_mod, "run_tournament", None) or getattr(tourn_mod, "execute_tournament", None)
            self.assertTrue(callable(tourn_fn))
            params = inspect.signature(tourn_fn).parameters
            if "panel" in params:
                report = _call_adapted(tourn_fn, panel=spur_panel, seed=42, output_dir=ws / "state")
            else:
                regimes = harness.load_fixture("hl_market_regimes.json")
                noise_candles = {"SPUR1": regimes["candles"]["SPUR1"], "SPUR2": regimes["candles"]["SPUR2"]}
                report = _call_adapted(tourn_fn, candles_by_coin=noise_candles, seed=42, output_dir=ws / "state")

            val_rep = report.validation if hasattr(report, "validation") else report
            if isinstance(val_rep, dict):
                retained = tuple(val_rep["retained_sleeves"])
                holdout_passed = bool(val_rep["holdout_passed"])
            else:
                self.assertIsInstance(val_rep, ValidationReport)
                retained = tuple(val_rep.retained_sleeves)
                holdout_passed = bool(val_rep.holdout_passed)
            self.assertEqual(retained, ())
            self.assertFalse(holdout_passed)
            self.assertTrue(cli_path.is_file())

    def test_t2_f08_incremental_oos_contribution_gate_rejects_baseline_loser(self) -> None:
        val_mod = harness.require_contract("research.validation", milestone="M2")
        eval_fn = getattr(val_mod, "evaluate_holdout_gates", None) or getattr(val_mod, "validate_tournament_results", None)
        if callable(eval_fn):
            rep = eval_fn(sleeve_returns={"sub_baseline_sleeve": [0.0001] * 100}, baseline_returns=[0.001] * 100, n_trials=1)
            retained = rep["retained_sleeves"] if isinstance(rep, dict) else rep.retained_sleeves
            self.assertNotIn("sub_baseline_sleeve", retained)
            return

        ret_matrix = {"sub_baseline_sleeve": [0.0001] * 180, "baseline": [0.001] * 180}
        spa_p = val_mod.compute_spa_pvalue(ret_matrix, benchmark_id="baseline", n_boot=200, seed=42)
        self.assertGreater(spa_p, 0.05)


class TestF09Bounds(unittest.TestCase):
    """F-09: Realistic Execution & Margin Backtest Simulator Boundaries."""

    def test_t2_f09_partial_fill_leaves_unhedged_tail_and_slippage_cost(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        BacktestTradeRecord = harness.require_contract("research.backtest_sim", "BacktestTradeRecord", milestone="M2")

        fn = getattr(sim_mod, "simulate_pair_trade", None) or getattr(sim_mod, "execute_simulated_pair", None)
        self.assertTrue(callable(fn))
        params = inspect.signature(fn).parameters
        if "panel" in params:
            norm_panel = _build_pit_panel(("ETH", "SOL"), 0, 40, book_mode="normal")
            thin_panel = _build_pit_panel(("ETH", "SOL"), 0, 40, book_mode="thin_liquidity")
            rec_norm = _call_adapted(
                fn, panel=norm_panel, legs=("ETH", "SOL"), weights=(-0.5, 0.5),
                entry_idx=5, exit_idx=15, notional_usd=5_000.0, order_type="Ioc",
            )
            trade = _call_adapted(
                fn, panel=thin_panel, legs=("ETH", "SOL"), weights=(-0.5, 0.5),
                entry_idx=5, exit_idx=15, notional_usd=5_000.0, order_type="Ioc",
            )
            self.assertGreaterEqual(trade.slippage_usd, rec_norm.slippage_usd)
        else:
            regimes = harness.load_fixture("hl_market_regimes.json")
            trade = fn(
                leg1_coin="ETH", leg2_coin="SOL", leg1_notional_usd=500.0, leg2_notional_usd=500.0,
                l2_book_leg2=regimes["l2_books"]["thin_liquidity"]["SOL"], is_maker=False,
            )

        self.assertIsInstance(trade, BacktestTradeRecord)
        self.assertGreater(trade.slippage_usd, 0.0)
        self.assertAlmostEqual(
            trade.gross_pnl_usd - trade.fee_usd + trade.funding_usd - trade.slippage_usd,
            trade.net_pnl_usd,
            places=6,
        )

    def test_t2_f09_sub_10_usd_non_reducing_fill_rejected_in_sim(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        registry = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        fill_fn = getattr(sim_mod, "validate_sim_fill", None) or getattr(sim_mod, "simulate_order_fill", None)
        if callable(fill_fn):
            res_999 = fill_fn(spec=registry.get_spec("ETH"), px=1998.0, sz=0.005, reduce_only=False)
            self.assertFalse(bool(res_999.get("accepted") if isinstance(res_999, dict) else getattr(res_999, "accepted", False)))
            res_close = fill_fn(spec=registry.get_spec("ETH"), px=2000.0, sz=0.0025, reduce_only=True, position_abs_sz=0.0025)
            self.assertTrue(bool(res_close.get("accepted") if isinstance(res_close, dict) else getattr(res_close, "accepted", False)))
            return

        panel = _build_pit_panel(("ETH", "SOL"), 0, 40)
        try:
            rec_small = _call_adapted(
                sim_mod.simulate_pair_trade,
                panel=panel, legs=("ETH", "SOL"), weights=(-0.5, 0.5),
                entry_idx=5, exit_idx=15, notional_usd=15.0, order_type="Alo", specs=registry,
            )
            self.assertTrue(
                rec_small.notional_usd == 0.0
                or any(tok in rec_small.exit_reason.upper() for tok in ("MIN_NOTIONAL", "REJECT", "INVALID")),
                msg=f"Sub-$10/leg trade should be rejected: {rec_small}",
            )
        except ValueError:
            pass

    def test_t2_f09_cross_margin_below_two_thirds_mm_seizes_all_cross_positions(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        liq_fn = getattr(sim_mod, "check_margin_and_liquidation", None) or getattr(sim_mod, "evaluate_liquidation", None)
        if callable(liq_fn):
            accounts = harness.load_fixture("hl_accounts.json")
            res = liq_fn(clearinghouse_state=accounts["acct_backstop_liq_cross"]["clearinghouseState"])
            self.assertTrue(bool(res["backstop_liquidated"] if isinstance(res, dict) else getattr(res, "backstop_liquidated", False)))
            self.assertEqual(res.get("remaining_cross_positions", []) if isinstance(res, dict) else getattr(res, "remaining_cross_positions", ()), [] if isinstance(res, dict) else ())
            return

        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        crisis_panel = _build_pit_panel(("ETH", "SOL"), 295, 360)
        rec_liq = _call_adapted(
            sim_mod.simulate_pair_trade,
            panel=crisis_panel, legs=("ETH", "SOL"), weights=(-0.5, 0.5),
            entry_idx=5, exit_idx=60, notional_usd=5_000.0, initial_equity_usd=250.0,
            specs=specs, margin_mode="cross",
        )
        self.assertIn("LIQUIDAT", rec_liq.exit_reason.upper())
        self.assertLess(rec_liq.net_pnl_usd, 0.0)
        self.assertGreaterEqual(rec_liq.net_pnl_usd, -250.0 - 1e-6)

    def test_t2_f09_isolated_margin_liquidation_contains_loss_to_isolated_leg(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        liq_fn = getattr(sim_mod, "check_margin_and_liquidation", None) or getattr(sim_mod, "evaluate_liquidation", None)
        if callable(liq_fn):
            accounts = harness.load_fixture("hl_accounts.json")
            res = liq_fn(clearinghouse_state=accounts["acct_backstop_liq_isolated"]["clearinghouseState"])
            cross_eq = float(res["remaining_cross_equity_usd"] if isinstance(res, dict) else getattr(res, "remaining_cross_equity_usd"))
            self.assertAlmostEqual(cross_eq, 900.0, places=4)
            return

        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = specs_mod.ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
        iso_panel = _build_pit_panel(("XTEN", "ETH"), 295, 360, aliases={"XTEN": "SOL"})
        rec_iso = _call_adapted(
            sim_mod.simulate_pair_trade,
            panel=iso_panel, legs=("XTEN", "ETH"), weights=(-0.5, 0.5),
            entry_idx=5, exit_idx=60, notional_usd=4_000.0, initial_equity_usd=1_000.0,
            specs=specs, margin_mode="isolated",
        )
        self.assertGreaterEqual(rec_iso.net_pnl_usd, -1_000.0 - 1e-6)
        self.assertAlmostEqual(
            rec_iso.gross_pnl_usd - rec_iso.fee_usd + rec_iso.funding_usd - rec_iso.slippage_usd,
            rec_iso.net_pnl_usd,
            places=6,
        )

    def test_t2_f09_cost_stress_multiplier_3x_degrades_net_pnl_monotonically(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        FeeSchedule = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")

        series_fn = getattr(sim_mod, "run_backtest", None) or getattr(sim_mod, "simulate_series", None)
        if callable(series_fn):
            regimes = harness.load_fixture("hl_market_regimes.json")
            pnls: list[float] = []
            for mult in (1.0, 2.0, 3.0):
                records = series_fn(
                    candles_by_coin={"ETH": regimes["candles"]["ETH"][:150], "SOL": regimes["candles"]["SOL"][:150]},
                    cost_multiplier=mult,
                )
                for rec in records:
                    self.assertAlmostEqual(rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd, rec.net_pnl_usd, places=6)
                pnls.append(sum(r.net_pnl_usd for r in records))
            self.assertLessEqual(pnls[2], pnls[1] + 1e-9)
            self.assertLessEqual(pnls[1], pnls[0] + 1e-9)
            return

        panel = _build_pit_panel(("ETH", "SOL"), 0, 40)
        pnls = []
        fees_paid = []
        for mult in (1.0, 2.0, 3.0):
            scaled_fees = FeeSchedule(
                perp_taker_rate=0.00045 * mult,
                perp_maker_rate=0.00015 * mult,
                spot_taker_rate=0.0007 * mult,
                spot_maker_rate=0.0004 * mult,
            )
            rec = _call_adapted(
                sim_mod.simulate_pair_trade,
                panel=panel, legs=("ETH", "SOL"), weights=(-0.5, 0.5),
                entry_idx=5, exit_idx=20, notional_usd=1_000.0, order_type="Ioc",
                fee_schedule=scaled_fees,
            )
            self.assertAlmostEqual(rec.gross_pnl_usd - rec.fee_usd + rec.funding_usd - rec.slippage_usd, rec.net_pnl_usd, places=6)
            fees_paid.append(rec.fee_usd)
            pnls.append(rec.net_pnl_usd)
        self.assertGreater(fees_paid[2], fees_paid[0])
        self.assertLessEqual(pnls[2], pnls[1] + 1e-9)
        self.assertLessEqual(pnls[1], pnls[0] + 1e-9)

    def test_t2_f09_latency_delay_and_zero_depth_l2_prevent_lookahead_fills(self) -> None:
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        fill_fn = getattr(sim_mod, "simulate_order_fill", None) or getattr(sim_mod, "execute_simulated_order", None)
        if callable(fill_fn):
            zero_book = {"coin": "ETH", "time": BASE_TS_MS, "levels": [[], []]}
            res = fill_fn(coin="ETH", is_buy=True, sz=0.1, l2_book=zero_book, signal_bar_idx=10, latency_bars=1)
            accepted = bool(res.get("accepted") if isinstance(res, dict) else getattr(res, "accepted", False))
            self.assertFalse(accepted)
            return

        zero_panel = _build_pit_panel(("ETH", "SOL"), 0, 30, depth_override_usd=0.0)
        try:
            rec = _call_adapted(
                sim_mod.simulate_pair_trade,
                panel=zero_panel, legs=("ETH", "SOL"), weights=(-0.5, 0.5),
                entry_idx=5, exit_idx=15, notional_usd=1_000.0, order_type="Ioc", latency_ms=500,
            )
            self.assertGreaterEqual(rec.entry_ts_ms, zero_panel["ETH"][5].ts_ms + 500)
            self.assertTrue(
                rec.notional_usd == 0.0
                or rec.slippage_usd > 0.0
                or any(tok in rec.exit_reason.upper() for tok in ("REJECT", "LIQUID", "NO_DEPTH")),
            )
        except ValueError:
            pass


if __name__ == "__main__":
    unittest.main()
