#!/usr/bin/env python3
"""
Unit & Integration Tests for `src/directional_alpha/live_shadow_signals.py` (`Phase 2`).

Verifies:
  1. All 7 locked roadmap sleeves (`M_internal = 1` per sleeve, exact mathematical formulas,
     `HOLD_TO_SETTLEMENT` vs `PRE_RESOLUTION_EXIT`, `YES` vs `NO` contract polarity).
  2. Hard safety & microstructure invariants:
     - `PERM_KMIA_D001_PROTECTED_LOCK` (`6707502` & `6707503` hard-blocked).
     - `D-006` ASOS `$` sensor maintenance veto & `±0.55°C` rounding cushion on weather.
     - `FIND-RT02-002` `volume_usd >= $5,000` + genuine two-sided L2 depth & spread gates.
     - `ZERO_FEE_LIVE_L2_OBI_SNAPBACK__PRE_EXIT` strict `feesEnabled == False` (`0%` fee) gate.
     - `RT-04` `"Other"` / placeholder `YES` block.
  3. Cold-start CLOB `/prices-history` read-only bootstrapper enabling Cycle-1 `dp_4h` & shock signals.
  4. Swapless `D-010` memory bound (`<= 500` LRU markets x `<= 64` obs, `< 15 MiB` RSS delta).
  5. End-to-end multi-cycle integration inside `ForwardShadowRunner` (`shadow_runner.py`).
  6. Zero-Trust `PermissionGate.inspect_candidate_diff(...) == (True, [])` across owned files.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.append(str(SRC_DIR))

from src.directional_alpha.execution_microstructure import (
    derive_complement_l2_book,
    resolve_fee_schedule,
)
from src.directional_alpha.live_shadow_signals import (
    LOCKED_SLEEVE_IDS,
    SLEEVE_HYP007R_AUGMENTED_NO_HOLD,
    SLEEVE_HYP012R_UPSPIKE_HOLD,
    SLEEVE_HYP018_POLARITY_HOLD,
    SLEEVE_HYP023_WEATHER_HOLD,
    SLEEVE_P1_OVERREACTION_HOLD,
    SLEEVE_P3_SHOCK_HOLD,
    SLEEVE_ZERO_FEE_L2_OBI_PRE_EXIT,
    LiveDirectionalSignalSuite,
    LiveSignalConfig,
    enrich_watchlist_metadata_from_gamma,
    parse_narrow_temperature_bucket_celsius,
)
from src.directional_alpha.shadow_runner import (
    ForwardShadowRunner,
    ShadowConfig,
    measure_process_rss_mib,
    reclaim_unused_heap,
)
from src.paa_os.permissions import PermissionGate


BASE_TS = 1_795_000_000.0


def _make_yes_book(
    mid_px: float,
    spread_px: float = 0.01,
    bid_sizes: List[float] | None = None,
    ask_sizes: List[float] | None = None,
) -> Dict[str, Any]:
    b_sizes = bid_sizes or [300.0, 250.0, 200.0, 150.0, 150.0]
    a_sizes = ask_sizes or [300.0, 250.0, 200.0, 150.0, 150.0]
    best_bid = round(max(0.01, mid_px - 0.5 * spread_px), 4)
    best_ask = round(min(0.99, mid_px + 0.5 * spread_px), 4)
    bids = [
        {"price": round(max(0.005, best_bid - 0.01 * i), 4), "size": float(sz)}
        for i, sz in enumerate(b_sizes)
    ]
    asks = [
        {"price": round(min(0.995, best_ask + 0.01 * i), 4), "size": float(sz)}
        for i, sz in enumerate(a_sizes)
    ]
    return {"bids": bids, "asks": asks, "tick_size": 0.01, "min_order_size": 5.0}


def _make_snap(
    market_id: str = "900001",
    *,
    event_id: str = "EV_900",
    category: str = "politics",
    question: str = "Will Senate pass budget bill before December 15?",
    slug: str = "senate-pass-budget-dec-15",
    mid_px: float = 0.45,
    spread_px: float = 0.01,
    volume_usd: float = 25_000.0,
    liquidity_usd: float = 4_000.0,
    fees_enabled: bool = False,
    fee_type: str = "zero_fee",
    end_ts: float = BASE_TS + 72.0 * 3600.0,
    bid_sizes: List[float] | None = None,
    ask_sizes: List[float] | None = None,
    extra: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    yes_book = _make_yes_book(mid_px, spread_px=spread_px, bid_sizes=bid_sizes, ask_sizes=ask_sizes)
    no_book = derive_complement_l2_book(yes_book)
    best_bid = yes_book["bids"][0]["price"]
    best_ask = yes_book["asks"][0]["price"]
    bid_5c = sum(x["price"] * x["size"] for x in yes_book["bids"] if x["price"] >= best_bid - 0.05 + 1e-9)
    ask_5c = sum(x["price"] * x["size"] for x in yes_book["asks"] if x["price"] <= best_ask + 0.05 + 1e-9)
    sched = resolve_fee_schedule(
        market_meta={"feeType": fee_type, "feesEnabled": fees_enabled, "question": question},
        category=category,
        fees_enabled=fees_enabled,
    )
    snap: Dict[str, Any] = {
        "market_id": market_id,
        "condition_id": f"0xcond_{market_id}",
        "event_id": event_id,
        "slug": slug,
        "question": question,
        "category": category,
        "yes_token_id": f"tok_yes_{market_id}",
        "no_token_id": f"tok_no_{market_id}",
        "fee_schedule": sched,
        "fee_rate": sched.fee_rate,
        "fee_exponent": sched.fee_exponent,
        "fees_enabled": sched.fees_enabled,
        "tick_size": 0.01,
        "volume_usd": volume_usd,
        "liquidity_usd": liquidity_usd,
        "uma_resolution_status": "open",
        "closed": False,
        "end_ts": end_ts,
        "yes_book": yes_book,
        "no_book": no_book,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "mid_px": round(0.5 * (best_bid + best_ask), 6),
        "spread_px": round(best_ask - best_bid, 6),
        "l1_bid_usd": round(best_bid * yes_book["bids"][0]["size"], 4),
        "l1_ask_usd": round(best_ask * yes_book["asks"][0]["size"], 4),
        "bid_5c_usd": round(bid_5c, 4),
        "ask_5c_usd": round(ask_5c, 4),
        "obi_5c": round((bid_5c - ask_5c) / max(1e-6, bid_5c + ask_5c), 4),
    }
    if extra:
        snap.update(extra)
    return snap


class TestDirectionalAlphaLiveShadowSignals(unittest.TestCase):
    def test_locked_sleeve_registry_and_gamma_enrichment(self) -> None:
        self.assertEqual(len(LOCKED_SLEEVE_IDS), 7)
        suite = LiveDirectionalSignalSuite()
        self.assertEqual(len(suite.as_strategy_functions()), 7)

        enr = enrich_watchlist_metadata_from_gamma(
            {
                "question": "Will the Fed NOT cut rates in December?",
                "slug": "fed-not-cut-dec",
                "volumeNum": 18500.0,
                "feesEnabled": False,
                "negRisk": False,
                "endDate": "2026-12-18T19:00:00Z",
            },
            {"totalMarketCount": 1},
        )
        self.assertTrue(enr["has_negation"])
        self.assertFalse(enr["is_other_or_placeholder"])
        self.assertEqual(enr["volume_usd"], 18500.0)
        self.assertIsNotNone(enr["end_ts"])

    def test_sleeve1_p3_liquidity_shock_snapback_hold_and_thin_book_guard(self) -> None:
        suite = LiveDirectionalSignalSuite()
        suite.set_clock_epoch(BASE_TS)
        suite.seed_market_history(
            "900101",
            [(BASE_TS - 3600 + 600 * i, 0.44) for i in range(5)],
            now_epoch=BASE_TS,
        )
        # Sharp upward single-step dislocation +11c -> BUY NO HOLD_TO_SETTLEMENT
        snap = _make_snap("900101", mid_px=0.55, spread_px=0.01, volume_usd=18_000.0)
        intents = suite.eval_p3_liquidity_shock_snapback_hold(snap, [])
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].strategy_id, SLEEVE_P3_SHOCK_HOLD)
        self.assertEqual(intents[0].side_label, "NO")
        self.assertEqual(intents[0].exit_policy, "HOLD_TO_SETTLEMENT")
        self.assertGreaterEqual(intents[0].notional_usd, 4.0)

        # Thin-book (< $5k volume) must be strictly rejected (`FIND-RT02-002`)
        suite.seed_market_history(
            "900102",
            [(BASE_TS - 3600 + 600 * i, 0.44) for i in range(5)],
            now_epoch=BASE_TS,
        )
        thin_snap = _make_snap("900102", mid_px=0.55, spread_px=0.01, volume_usd=1_200.0)
        self.assertEqual(suite.eval_p3_liquidity_shock_snapback_hold(thin_snap, []), [])

    def test_sleeve2_p1_short_overreaction_reversion_hold(self) -> None:
        suite = LiveDirectionalSignalSuite()
        suite.set_clock_epoch(BASE_TS)
        # Calm 4h baseline around 0.50, then abrupt -14c drop on TTE=72h -> BUY YES HOLD
        pts = [
            (BASE_TS - 14400, 0.50),
            (BASE_TS - 10800, 0.505),
            (BASE_TS - 7200, 0.495),
            (BASE_TS - 3600, 0.50),
            (BASE_TS - 2400, 0.50),
            (BASE_TS - 1800, 0.50),
            (BASE_TS - 600, 0.43),
        ]
        suite.seed_market_history("900201", pts, now_epoch=BASE_TS)
        snap = _make_snap("900201", mid_px=0.36, spread_px=0.01, end_ts=BASE_TS + 72 * 3600.0)
        intents = suite.eval_p1_short_overreaction_reversion_hold(snap, [])
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].strategy_id, SLEEVE_P1_OVERREACTION_HOLD)
        self.assertEqual(intents[0].side_label, "YES")
        self.assertEqual(intents[0].exit_policy, "HOLD_TO_SETTLEMENT")

        # Near-expiry (< 24h TTE) jump must NOT be faded
        suite.seed_market_history("900202", pts, now_epoch=BASE_TS)
        short_tte = _make_snap("900202", mid_px=0.36, spread_px=0.01, end_ts=BASE_TS + 8 * 3600.0)
        self.assertEqual(suite.eval_p1_short_overreaction_reversion_hold(short_tte, []), [])

    def test_sleeve3_hyp012r_cold_bootstrap_and_exact_continuous_shrinkage(self) -> None:
        suite = LiveDirectionalSignalSuite()
        suite.set_clock_epoch(BASE_TS)
        watchlist = [
            {
                "market_id": "900301",
                "yes_token_id": "tok_yes_900301",
            },
            # KMIA must be skipped automatically even if in watchlist
            {
                "market_id": "6707503",
                "yes_token_id": "tok_kmia_blocked",
            },
        ]

        def _fake_clob_fetcher(url: str) -> Dict[str, Any]:
            self.assertIn("https://clob.polymarket.com/prices-history?", url)
            self.assertNotIn("tok_kmia_blocked", url)
            # 4 hours ago price was 0.30; rose steadily to 0.50 -> dp_4h = +0.22 at live mid 0.52
            return {
                "history": [
                    {"t": int(BASE_TS - 14400), "p": 0.30},
                    {"t": int(BASE_TS - 10800), "p": 0.36},
                    {"t": int(BASE_TS - 7200), "p": 0.42},
                    {"t": int(BASE_TS - 3600), "p": 0.47},
                    {"t": int(BASE_TS - 900), "p": 0.50},
                ]
            }

        boot = asyncio.run(
            suite.bootstrap_from_clob_prices_history(watchlist, now_epoch=BASE_TS, fetcher=_fake_clob_fetcher)
        )
        self.assertEqual(boot["seeded_markets"], 1)

        snap = _make_snap(
            "900301",
            category="geopolitics",
            question="Will summit joint communique be signed in Geneva?",
            mid_px=0.52,
            spread_px=0.01,
            fees_enabled=False,
        )
        intents = suite.eval_hyp012r_zero_param_up_spike_fade_hold(snap, [])
        self.assertEqual(len(intents), 1)
        intent = intents[0]
        self.assertEqual(intent.strategy_id, SLEEVE_HYP012R_UPSPIKE_HOLD)
        self.assertEqual(intent.side_label, "NO")
        self.assertEqual(intent.exit_policy, "HOLD_TO_SETTLEMENT")
        # Exact formula check: p_hat = 0.52 - 0.35 * max(0, (0.52 - 0.30) - 0.12) = 0.52 - 0.035 = 0.485
        self.assertAlmostEqual(intent.model_p_yes_true, 0.485, places=4)

    def test_sleeve4_hyp007r_augmented_contender_no_and_other_veto(self) -> None:
        suite = LiveDirectionalSignalSuite()
        suite.set_clock_epoch(BASE_TS)

        named_snap = _make_snap(
            "900401",
            event_id="EV_POPE",
            category="culture",
            question="Will Cardinal Zuppi be elected the next Pope?",
            mid_px=0.14,
            spread_px=0.01,
            fees_enabled=True,
            fee_type="culture_fees",
            extra={
                "neg_risk": True,
                "neg_risk_augmented": True,
                "event_market_count": 8,
            },
        )
        intents = suite.eval_hyp007r_augmented_contender_no_hold(named_snap, [])
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].strategy_id, SLEEVE_HYP007R_AUGMENTED_NO_HOLD)
        self.assertEqual(intents[0].side_label, "NO")
        self.assertEqual(intents[0].exit_policy, "HOLD_TO_SETTLEMENT")
        self.assertAlmostEqual(intents[0].model_p_yes_true, 0.14 * 0.62, places=4)

        # Placeholder / "Other" leg must NEVER trigger
        other_snap = _make_snap(
            "900402",
            event_id="EV_POPE",
            category="culture",
            question="Will another person be elected the next Pope?",
            mid_px=0.14,
            spread_px=0.01,
            extra={
                "neg_risk": True,
                "neg_risk_augmented": True,
                "event_market_count": 8,
                "group_item_title": "Other",
            },
        )
        self.assertEqual(suite.eval_hyp007r_augmented_contender_no_hold(other_snap, []), [])

    def test_sleeve5_hyp023_weather_d001_kmia_lock_and_d006_cushions(self) -> None:
        # Verify narrow bucket parser handles °F ranges, °C single-degree, and rejects open tails
        self.assertIsNotNone(parse_narrow_temperature_bucket_celsius("Will NYC high be 68°F to 69°F on Nov 14?"))
        self.assertIsNotNone(parse_narrow_temperature_bucket_celsius("Will London high temperature be 14°C on Nov 14?"))
        self.assertIsNone(parse_narrow_temperature_bucket_celsius("Will NYC high be 70°F or higher on Nov 14?"))

        suite = LiveDirectionalSignalSuite()
        suite.set_clock_epoch(BASE_TS)

        # 1. D-001 KMIA hard lock check on 6707503 & 6707502
        for kmia_id in ("6707503", "6707502"):
            kmia_snap = _make_snap(
                kmia_id,
                category="weather",
                question="Will Miami KMIA temperature be 82°F to 83°F on November 7?",
                mid_px=0.14,
                extra={"weather_forecast_c": 24.0},
            )
            self.assertEqual(suite.evaluate_market(kmia_snap, []), [])

        # 2. D-006 ASOS `$` maintenance flag hard veto
        suite.set_weather_forecast(
            "EGLL",
            forecast_high_c=11.0,
            metar_raw="METAR EGLL 121250Z 24010KT 9999 FEW035 10/06 Q1018 RMK AO2 $",
        )
        maint_snap = _make_snap(
            "900501",
            category="weather",
            question="Will London EGLL highest temperature be 15°C on Nov 14?",
            mid_px=0.15,
            fees_enabled=True,
            fee_type="weather_fees",
        )
        self.assertEqual(suite.eval_hyp023_weather_horizon_rounding_hold(maint_snap, []), [])

        # 3. D-006 ±0.55°C cushion veto when forecast is too close to narrow bucket [14.5°C, 15.5°C]
        suite.set_weather_forecast("KLGA", forecast_high_c=15.8, has_maintenance_flag=False)
        too_close_snap = _make_snap(
            "900502",
            category="weather",
            question="Will NYC KLGA highest temperature be 15°C on Nov 14?",
            mid_px=0.16,
            fees_enabled=True,
            fee_type="weather_fees",
        )
        self.assertEqual(suite.eval_hyp023_weather_horizon_rounding_hold(too_close_snap, []), [])

        # 4. Clean forecast well outside ±0.55°C cushion (forecast 11.2°C vs 15°C narrow bucket) -> BUY NO HOLD
        suite.set_weather_forecast("KLGA", forecast_high_c=11.2, has_maintenance_flag=False)
        valid_wx_snap = _make_snap(
            "900503",
            category="weather",
            question="Will NYC KLGA highest temperature be 15°C on Nov 14?",
            mid_px=0.16,
            spread_px=0.01,
            fees_enabled=True,
            fee_type="weather_fees",
        )
        intents = suite.eval_hyp023_weather_horizon_rounding_hold(valid_wx_snap, [])
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].strategy_id, SLEEVE_HYP023_WEATHER_HOLD)
        self.assertEqual(intents[0].side_label, "NO")
        self.assertEqual(intents[0].exit_policy, "HOLD_TO_SETTLEMENT")
        self.assertLessEqual(intents[0].notional_usd, 30.96)  # Respects weather Q_cap* = $30.96

    def test_sleeve6_hyp018_semantic_polarity_aware_hold(self) -> None:
        suite = LiveDirectionalSignalSuite()
        suite.set_clock_epoch(BASE_TS)

        neg_snap = _make_snap(
            "900601",
            category="geopolitics",
            question="Will NATO NOT invoke Article 5 before January 1?",
            mid_px=0.905,
            spread_px=0.01,
            fees_enabled=False,
        )
        intents = suite.eval_hyp018_semantic_polarity_aware_hold(neg_snap, [])
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].strategy_id, SLEEVE_HYP018_POLARITY_HOLD)
        self.assertEqual(intents[0].side_label, "YES")
        self.assertEqual(intents[0].exit_policy, "HOLD_TO_SETTLEMENT")
        self.assertGreater(intents[0].model_p_yes_true, 0.94)

        # Non-negated affirmative question at 90.5c must NOT trigger HYP-018 status-quo polarity sleeve
        aff_snap = _make_snap(
            "900602",
            category="geopolitics",
            question="Will NATO hold annual summit before January 1?",
            mid_px=0.905,
            spread_px=0.01,
            fees_enabled=False,
        )
        self.assertEqual(suite.eval_hyp018_semantic_polarity_aware_hold(aff_snap, []), [])

    def test_sleeve7_zero_fee_live_l2_obi_snapback_pre_exit_fee_and_category_gates(self) -> None:
        suite = LiveDirectionalSignalSuite()
        suite.set_clock_epoch(BASE_TS)

        # Seed prior calm midpoints at 0.54, then dip to 0.49 with heavy Top-5 YES bid support
        suite.seed_market_history(
            "900701",
            [(BASE_TS - 600 + 120 * i, 0.54) for i in range(4)],
            now_epoch=BASE_TS,
        )
        zero_fee_geo = _make_snap(
            "900701",
            category="geopolitics",
            question="Will UN Security Council pass ceasefire resolution this month?",
            mid_px=0.49,
            spread_px=0.01,
            fees_enabled=False,
            fee_type="zero_fee",
            bid_sizes=[500.0, 400.0, 350.0, 300.0, 250.0],
            ask_sizes=[150.0, 120.0, 100.0, 80.0, 80.0],
        )
        intents = suite.eval_zero_fee_live_l2_obi_snapback_pre_exit(zero_fee_geo, [])
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].strategy_id, SLEEVE_ZERO_FEE_L2_OBI_PRE_EXIT)
        self.assertEqual(intents[0].side_label, "YES")
        self.assertEqual(intents[0].exit_policy, "PRE_RESOLUTION_EXIT")

        # Identical L2 setup with Protocol V2 fees enabled MUST be strictly rejected!
        suite.seed_market_history(
            "900702",
            [(BASE_TS - 600 + 120 * i, 0.54) for i in range(4)],
            now_epoch=BASE_TS,
        )
        fee_bearing_pol = _make_snap(
            "900702",
            category="politics",
            question="Will Prime Minister win confidence vote?",
            mid_px=0.49,
            spread_px=0.01,
            fees_enabled=True,
            fee_type="politics_fees",
            bid_sizes=[500.0, 400.0, 350.0, 300.0, 250.0],
            ask_sizes=[150.0, 120.0, 100.0, 80.0, 80.0],
        )
        self.assertEqual(suite.eval_zero_fee_live_l2_obi_snapback_pre_exit(fee_bearing_pol, []), [])

    def test_bounded_ring_buffers_and_swapless_memory_budget(self) -> None:
        reclaim_unused_heap()
        rss_before = measure_process_rss_mib()
        suite = LiveDirectionalSignalSuite(
            LiveSignalConfig(max_markets=500, max_obs_per_market=64, max_events_tracked=250)
        )
        for m_idx in range(650):
            mid = f"MKT_{m_idx:04d}"
            pts = [(BASE_TS - 7200 + 60 * k, 0.30 + 0.002 * (k % 25)) for k in range(85)]
            suite.seed_market_history(mid, pts, now_epoch=BASE_TS)

        telem = suite.get_sleeve_telemetry()
        self.assertEqual(telem["ring_buffer_markets"], 500)
        self.assertLessEqual(telem["total_buffered_observations"], 500 * 64)
        self.assertLess(telem["estimated_suite_buffer_kib"], 6_000.0)

        reclaim_unused_heap()
        rss_after = measure_process_rss_mib()
        if rss_before > 0.0 and rss_after > 0.0:
            self.assertLess(rss_after - rss_before, 15.0)

    def test_end_to_end_forward_shadow_runner_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_live_suite_shadow.sqlite3"
            suite = LiveDirectionalSignalSuite(LiveSignalConfig(virtual_bankroll_usd=500.0))
            suite.set_clock_epoch(BASE_TS)
            suite.seed_market_history(
                "910001",
                [(BASE_TS - 3600 + 600 * i, 0.45) for i in range(5)],
                now_epoch=BASE_TS,
            )

            cfg = ShadowConfig(db_path=db_path, starting_virtual_bankroll_usd=500.0)
            runner = ForwardShadowRunner(config=cfg, strategies=suite.as_strategy_functions())
            try:
                snap_m1 = _make_snap(
                    "910001",
                    category="geopolitics",
                    question="Will peace treaty draft be published before Dec 30?",
                    mid_px=0.56,
                    spread_px=0.01,
                    fees_enabled=False,
                )
                snap_m2 = _make_snap(
                    "910002",
                    category="politics",
                    question="Will Congress NOT shut down the government in December?",
                    mid_px=0.905,
                    spread_px=0.01,
                    fees_enabled=False,
                )
                watchlist = [
                    {k: v for k, v in snap_m1.items() if k not in ("yes_book", "no_book")},
                    {k: v for k, v in snap_m2.items() if k not in ("yes_book", "no_book")},
                ]
                books = {
                    "910001": snap_m1["yes_book"],
                    "910002": snap_m2["yes_book"],
                }

                suite.ingest_watchlist_context(watchlist, books, now_epoch=BASE_TS)
                c0 = runner.step_cycle(0, watchlist, books, now_epoch=BASE_TS)
                self.assertEqual(c0["valid_two_sided_books"], 2)
                self.assertEqual(c0["orders_submitted"], 2)
                self.assertEqual(c0["fills_recorded"], 2)
                self.assertEqual(c0["open_positions"], 2)

                # Verify ring-buffer deduplication: calling 7 sleeve functions in cycle 0 appended only 1 live point!
                self.assertEqual(len(suite._rings["910001"].obs), 6)  # 5 seeded + 1 live cycle-0 point

                # Advance Cycle 1
                suite.set_clock_epoch(BASE_TS + 60.0)
                c1 = runner.step_cycle(1, watchlist, books, now_epoch=BASE_TS + 60.0)
                self.assertEqual(c1["open_positions"], 2)

                report = runner.generate_run_report([c0, c1])
                strat_ids = {row["strategy_id"] for row in report["strategy_positions_summary"]}
                self.assertEqual(strat_ids, {SLEEVE_P3_SHOCK_HOLD, SLEEVE_HYP018_POLARITY_HOLD})
            finally:
                runner.close()

    def test_permission_gate_zero_trust_compliance(self) -> None:
        owned_rel_paths = [
            "src/directional_alpha/live_shadow_signals.py",
            "tests/test_directional_alpha_live_signals.py",
            "src/directional_alpha/strategy_families.py",
            "src/directional_alpha/ml_and_bayesian_models.py",
            "scripts/directional_alpha/run_core_strategy_experiments.py",
            "tests/test_directional_alpha_strategies.py",
            "docs/directional_alpha/CORE_STRATEGY_EXPERIMENTS.md",
        ]
        chunks: List[str] = []
        for rel in owned_rel_paths:
            full = REPO_ROOT / rel
            self.assertTrue(full.exists(), f"Missing owned file: {rel}")
            added_body = "\n".join("+" + line for line in full.read_text(encoding="utf-8").splitlines())
            chunks.append(f"diff --git a/{rel} b/{rel}\n+++ b/{rel}\n{added_body}")

        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(
            changed_files=owned_rel_paths,
            diff_text="\n".join(chunks),
        )
        self.assertTrue(ok, f"PermissionGate violations detected: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
