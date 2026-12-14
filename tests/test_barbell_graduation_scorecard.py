"""Unit tests for Read-Only Wave B Barbell Graduation Scorecard (`test_barbell_graduation_scorecard.py`)."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts.evaluate_barbell_graduation import (
    CANARY_MAX_CLIP_NAV_PCT,
    CANARY_MIN_CLIP_NAV_PCT,
    SCORECARD_SCHEMA,
    TRACK_IDS,
    ScorecardIsolationError,
    assert_safe_report_output_path,
    compute_max_drawdown,
    evaluate_barbell_graduation,
    load_state_from_remote,
    main as cli_main,
    render_scorecard_markdown,
    resolve_cluster_key,
    resolve_trade_pnls,
    stationary_cluster_bootstrap_ci,
)


def _healthy_feed_health() -> dict:
    return {
        "events_total": 60,
        "disputed_found": 0,
        "disputed_universe_total": 55,
        "books_requested": 700,
        "books_fetched": 650,
        "deribit_ccys": ["BTC", "ETH"],
        "espn_games": 80,
        "espn_games_with_odds": 65,
        "espn_leagues": ["NBA", "NHL", "NFL"],
        "sports_moneyline_events": 200,
        "sports_matched_games": 50,
        "crypto_iv_candidates": 40,
        "us_weather_candidates": 12,
        "zero_fee_ladder_events": 10,
        "xtracker_windows": 4,
        "hrrr_stations": 10,
        "reward_pools": 900,
    }


def _make_state(
    tracks: dict,
    *,
    elapsed_hours: float = 170.0,
    stale_sec: float = 30.0,
    nav_usd: float = 1000.0,
    feed_health: dict | None = None,
) -> tuple[dict, float]:
    started_ts = 1_795_926_600.0
    updated_ts = started_ts + elapsed_hours * 3600.0
    now_ts = updated_ts + stale_sec
    state = {
        "schema": "dominus_barbell_shadow_v1",
        "started_ts": started_ts,
        "started_utc": "2026-11-29 04:30:00 UTC",
        "updated_ts": updated_ts,
        "updated_utc": "2026-12-06 06:30:00 UTC",
        "nav_usd": nav_usd,
        "cycle_count": 5100,
        "rss_mib": 108.5,
        "s1_delay_histogram": {"0s": 500, "1s": 200},
        "feed_health": _healthy_feed_health() if feed_health is None else feed_health,
        "tracks": tracks,
    }
    return state, now_ts


def _make_winning_track_trades(
    prefix: str,
    n_clusters: int,
    *,
    win_pnl: float = 8.0,
    win_pnl_15x: float = 7.2,
    loss_pnl: float = -4.0,
    loss_pnl_15x: float = -4.3,
    loss_every: int = 6,
    base_ts: float = 1_795_950_000.0,
) -> list[dict]:
    rows = []
    for i in range(n_clusters):
        is_loss = (loss_every > 0) and (i % loss_every == loss_every - 1)
        rows.append({
            "cluster_id": f"{prefix}:C{i:03d}",
            "factor_key": f"{prefix}:F{i:03d}",
            "market_id": f"{100000 + i}",
            "opened_ts": base_ts + i * 3600.0,
            "closed_ts": base_ts + i * 3600.0 + 1800.0,
            "realized_pnl_usd": loss_pnl if is_loss else win_pnl,
            "realized_pnl_15x_usd": loss_pnl_15x if is_loss else win_pnl_15x,
            "p_model": 0.78,
            "entry_px": 0.62,
            "entry_px_15x": 0.628,
            "notional_usd": 20.0,
            "outcome": 0.0 if is_loss else 1.0,
            "veto_flagged": False,
        })
    return rows


class TestBarbellGraduationScorecard(unittest.TestCase):
    def test_cluster_aggregation_and_legacy_crypto_normalization(self) -> None:
        # Priority order: cluster_id -> factor_key -> market_id -> event_id -> UNCLUSTERED
        self.assertEqual(resolve_cluster_key({"cluster_id": "SPORT:NBA_1", "factor_key": "F", "market_id": "M"}, 0)[0], "SPORT:NBA_1")
        self.assertEqual(resolve_cluster_key({"cluster_id": "", "factor_key": "WX:KLGA:2026-12-01", "market_id": "M"}, 1)[0], "WX:KLGA:2026-12-01")
        self.assertEqual(resolve_cluster_key({"market_id": "777123"}, 2)[0], "777123")
        self.assertEqual(resolve_cluster_key({"event_id": "1437276"}, 3)[0], "1437276")
        self.assertEqual(resolve_cluster_key({}, 4)[0], "UNCLUSTERED:4")

        # Legacy T2C CRYPTO_IV:<ASSET>:<market_id> collapses same-day strikes into 1 independent cluster
        legacy_t2c = [
            {
                "cluster_id": "CRYPTO_IV:BTC:7441293",
                "factor_key": "CRYPTO:BTC",
                "market_id": "7441293",
                "closed_ts": 1_796_015_777.0,
                "closed_utc": "2026-11-30 05:16:17 UTC",
                "realized_pnl_usd": 4.30,
                "realized_pnl_15x_usd": 4.00,
            },
            {
                "cluster_id": "CRYPTO_IV:BTC:7441294",
                "factor_key": "CRYPTO:BTC",
                "market_id": "7441294",
                "closed_ts": 1_796_015_777.0,
                "closed_utc": "2026-11-30 05:16:17 UTC",
                "realized_pnl_usd": 5.20,
                "realized_pnl_15x_usd": 4.90,
            },
            {
                "cluster_id": "CRYPTO_IV:BTC:2026-12-01",
                "factor_key": "CRYPTO:BTC",
                "market_id": "7468912",
                "closed_ts": 1_796_101_867.0,
                "closed_utc": "2026-12-01 05:11:07 UTC",
                "realized_pnl_usd": 5.30,
                "realized_pnl_15x_usd": 4.85,
            },
        ]
        state, now_ts = _make_state({"T2C_DERIBIT_IV_AND_MACRO_LADDERS": {"closed_trades": legacy_t2c, "open_positions": {}, "resting_quotes": {}}})
        rep_norm = evaluate_barbell_graduation(state, now_ts=now_ts, n_boot=400)
        t2c = rep_norm["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]
        self.assertEqual(t2c["closed_trades"], 3)
        self.assertEqual(t2c["true_clusters"], 2)
        self.assertEqual(t2c["raw_clusters"], 3)
        self.assertEqual(t2c["independent_clusters"], 2)
        self.assertEqual(t2c["raw_cluster_count"], 3)
        self.assertEqual(t2c["legacy_collapsed_trades"], 2)
        self.assertTrue(any("LEGACY_CRYPTO_CLUSTERS_COLLAPSED:3raw->2true" in w for w in t2c["data_quality_warnings"]))
        self.assertAlmostEqual(t2c["net_pnl_1x_usd"], 14.8, places=4)
        self.assertAlmostEqual(t2c["net_pnl_15x_usd"], 13.75, places=4)

        # Also verify opened_ts fallback when closed_ts/closed_utc are absent
        c_open_only, raw_open_only, was_leg = resolve_cluster_key(
            {"cluster_id": "CRYPTO_IV:ETH:999999", "opened_ts": 1_796_000_000.0}, 0
        )
        self.assertTrue(was_leg)
        self.assertEqual(raw_open_only, "CRYPTO_IV:ETH:999999")
        self.assertEqual(c_open_only, "CRYPTO_IV:ETH:2026-11-30")

        rep_raw = evaluate_barbell_graduation(state, now_ts=now_ts, n_boot=400, normalize_legacy_crypto=False)
        self.assertEqual(rep_raw["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["true_clusters"], 3)

    def test_slippage_15x_fallbacks_and_positive_1x_negative_15x_fail(self) -> None:
        # 1. Exact recorded value preserved
        p1, p15, est = resolve_trade_pnls({"realized_pnl_usd": 10.0, "realized_pnl_15x_usd": 8.5})
        self.assertEqual((p1, p15, est), (10.0, 8.5, False))

        # 2. Recomputed from entry_px_15x when realized_pnl_15x_usd absent
        p1, p15, est = resolve_trade_pnls({"realized_pnl_usd": 10.0, "entry_px_15x": 0.80, "notional_usd": 40.0, "outcome": 1.0})
        self.assertTrue(est)
        self.assertAlmostEqual(p15, 10.0, places=4)

        # 3. Recomputed from entry_px + 0.005 haircut when entry_px_15x absent
        p1, p15, est = resolve_trade_pnls({"realized_pnl_usd": 10.0, "entry_px": 0.80, "notional_usd": 40.0, "outcome": 1.0})
        self.assertTrue(est)
        self.assertLess(p15, 10.0)

        # 4. Conservative multiplier fallback when no prices exist
        p1, p15, est = resolve_trade_pnls({"realized_pnl_usd": 10.0})
        self.assertEqual((p1, p15, est), (10.0, 8.5, True))

        # 5. Track with positive 1x PnL but negative 1.5x-slippage PnL MUST FAIL and HOLD_SHADOW
        trades = _make_winning_track_trades(
            "SPORT", 26, win_pnl=1.20, win_pnl_15x=0.30, loss_pnl=-2.00, loss_pnl_15x=-2.50, loss_every=5
        )
        state, now_ts = _make_state({"T2B_SPORTS_SHARP_ANCHOR": {"closed_trades": trades, "open_positions": {}, "resting_quotes": {}}})
        rep = evaluate_barbell_graduation(state, now_ts=now_ts, n_boot=400)
        t2b = rep["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
        self.assertGreater(t2b["net_pnl_1x_usd"], 0.0)
        self.assertLess(t2b["net_pnl_15x_usd"], 0.0)
        self.assertEqual(t2b["gates"]["net_pnl_1x_positive"]["status"], "PASS")
        self.assertEqual(t2b["gates"]["net_pnl_15x_positive"]["status"], "FAIL")
        self.assertEqual(t2b["gates"]["bootstrap_ci95_positive"]["status"], "FAIL")
        self.assertEqual(t2b["verdict"], "FAIL")
        self.assertEqual(t2b["recommended_action"], "HOLD_SHADOW")
        self.assertIsNone(rep["selected_canary"])

    def test_deterministic_stationary_bootstrap_ci_and_monotonicity(self) -> None:
        c1x = [5.0, 4.2, -1.5, 6.1, 3.8, 5.4, -2.0, 4.9, 6.3, 3.5, 5.1, 4.7]
        c15x = [v - 0.6 for v in c1x]
        b1 = stationary_cluster_bootstrap_ci(c1x, c15x, n_boot=1000, seed=12345)
        b2 = stationary_cluster_bootstrap_ci(c1x, c15x, n_boot=1000, seed=12345)
        self.assertEqual(b1, b2)
        self.assertTrue(b1["available"])
        self.assertGreater(b1["total_1x_lo_usd"], 0.0)
        self.assertGreater(b1["total_15x_lo_usd"], 0.0)
        # Paired path sharing guarantees 1.5x bounds <= 1x bounds when c15x <= c1x elementwise
        self.assertLessEqual(b1["total_15x_lo_usd"], b1["total_1x_lo_usd"])
        self.assertLessEqual(b1["total_15x_hi_usd"], b1["total_1x_hi_usd"])
        self.assertLessEqual(b1["total_1x_lo_usd"], b1["total_1x_hi_usd"])

        # avg_block_len=1.0 (i.i.d. cluster bootstrap) works and stays deterministic
        b_iid = stationary_cluster_bootstrap_ci(c1x, c15x, n_boot=500, seed=99, avg_block_len=1.0)
        self.assertEqual(b_iid["avg_block_len"], 1.0)
        self.assertGreater(b_iid["total_15x_lo_usd"], 0.0)

        # n < 2 returns available=False with None bounds (no NaN)
        b_small = stationary_cluster_bootstrap_ci([10.0], [9.5], n_boot=500, seed=99)
        self.assertFalse(b_small["available"])
        self.assertIsNone(b_small["total_1x_lo_usd"])
        self.assertIsNone(b_small["total_15x_lo_usd"])

    def test_drawdown_chronological_trade_and_cluster(self) -> None:
        self.assertEqual(compute_max_drawdown([10.0, -4.0, -5.0, 20.0, -12.0, 5.0]), 12.0)
        # Initial loss counts as drawdown from starting 0.0
        self.assertEqual(compute_max_drawdown([-15.0, -5.0, 10.0]), 20.0)
        self.assertEqual(compute_max_drawdown([]), 0.0)

    def test_gate_verdicts_pass_pending_fail_and_single_canary_rule(self) -> None:
        # Both T2B and T2C pass all gates; T3A also passes stats but is NOT live-wired; S4A is retired!
        t2b_trades = _make_winning_track_trades("SPORT", 28, win_pnl=9.0, win_pnl_15x=8.4, loss_pnl=-3.5, loss_pnl_15x=-3.7, loss_every=7)
        t2c_trades = _make_winning_track_trades("CRYPTO_IV:BTC", 22, win_pnl=5.5, win_pnl_15x=5.0, loss_pnl=-2.5, loss_pnl_15x=-2.7, loss_every=10)
        t3a_trades = _make_winning_track_trades("WX:KLGA", 52, win_pnl=4.5, win_pnl_15x=4.1, loss_pnl=-2.0, loss_pnl_15x=-2.1, loss_every=10)
        t2d_pending = _make_winning_track_trades("COUNT", 5, win_pnl=6.0, win_pnl_15x=5.5, loss_every=0)

        state, now_ts = _make_state(
            {
                "T2B_SPORTS_SHARP_ANCHOR": {"closed_trades": t2b_trades, "open_positions": {"k1": {}}, "resting_quotes": {}},
                "T2C_DERIBIT_IV_AND_MACRO_LADDERS": {"closed_trades": t2c_trades, "open_positions": {}, "resting_quotes": {}},
                "T3A_HRRR_WEATHER_NO": {"closed_trades": t3a_trades, "open_positions": {}, "resting_quotes": {}},
                "T2D_MENTIONS_AND_HAWKES_COUNTS": {"closed_trades": t2d_pending, "open_positions": {}, "resting_quotes": {}},
            },
            elapsed_hours=170.0,
        )
        rep = evaluate_barbell_graduation(state, now_ts=now_ts, live_nav_usd=210.26, n_boot=600)

        self.assertEqual(rep["portfolio_decision"], "PROMOTE_SINGLE_CAPPED_CANARY")
        self.assertIsNotNone(rep["selected_canary"])
        # Exactly ONE live canary promoted; the other passing live-wired track is standby
        promoted = [tid for tid, t in rep["tracks"].items() if t["recommended_action"] == "PROMOTE_SINGLE_CAPPED_CANARY"]
        standby = [tid for tid, t in rep["tracks"].items() if t["recommended_action"] == "HOLD_SHADOW_STANDBY_ONE_CANARY_RULE"]
        self.assertEqual(len(promoted), 1)
        self.assertEqual(len(standby), 1)
        self.assertEqual(set(promoted + standby), {"T2B_SPORTS_SHARP_ANCHOR", "T2C_DERIBIT_IV_AND_MACRO_LADDERS"})

        env = rep["selected_canary"]
        self.assertGreaterEqual(env["clip_nav_pct"], CANARY_MIN_CLIP_NAV_PCT)
        self.assertLessEqual(env["clip_nav_pct"], CANARY_MAX_CLIP_NAV_PCT)
        self.assertLessEqual(env["max_clip_usd"], round(210.26 * 0.03 + 0.01, 2))
        self.assertEqual(env["utc_daily_loss_breaker"]["scope"], "ISOLATED_GRAD_TOURN_UTC_DAILY")

        # T3A passed statistical gates but is shadow-only -> PASS_NEEDS_LIVE_ADAPTER & HOLD_SHADOW
        self.assertEqual(rep["tracks"]["T3A_HRRR_WEATHER_NO"]["verdict"], "PASS_NEEDS_LIVE_ADAPTER")
        self.assertEqual(rep["tracks"]["T3A_HRRR_WEATHER_NO"]["recommended_action"], "HOLD_SHADOW")
        self.assertIsNone(rep["tracks"]["T3A_HRRR_WEATHER_NO"]["canary_envelope"])

        # T2D has only 5/50 clusters -> PENDING & HOLD_SHADOW
        self.assertEqual(rep["tracks"]["T2D_MENTIONS_AND_HAWKES_COUNTS"]["verdict"], "PENDING")
        self.assertEqual(rep["tracks"]["T2D_MENTIONS_AND_HAWKES_COUNTS"]["recommended_action"], "HOLD_SHADOW")

        # PCL-174: S4A unpaused strictly in binary same-condition TAKER_INSTANT_MERGE mode -> PENDING while soaking
        s4a = rep["tracks"]["S4A_DISPUTED_COMPLETE_SET_MERGE"]
        self.assertEqual(s4a["verdict"], "PENDING")
        self.assertEqual(s4a["gates"]["structural_viability"]["status"], "PASS")
        self.assertEqual(s4a["recommended_action"], "HOLD_SHADOW")

        # BSS gate enforces >= 0.05 on directional tracks (e.g. BSS=0.037 fails!)
        low_bss_trades = _make_winning_track_trades("SPORT", 26, win_pnl=8.0, win_pnl_15x=7.5, loss_every=6)
        for row in low_bss_trades:
            row["p_model"] = 0.625  # barely above market 0.62 -> BSS < 0.05
            row["entry_px"] = 0.62
        state_bss, now_bss = _make_state(
            {"T2B_SPORTS_SHARP_ANCHOR": {"closed_trades": low_bss_trades, "open_positions": {}, "resting_quotes": {}}},
            elapsed_hours=170.0,
        )
        rep_bss = evaluate_barbell_graduation(state_bss, now_ts=now_bss, n_boot=400)
        t2b_bss = rep_bss["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
        self.assertLess(t2b_bss["bss"], 0.05)
        self.assertEqual(t2b_bss["gates"]["brier_skill_score"]["threshold"], 0.05)
        self.assertEqual(t2b_bss["gates"]["brier_skill_score"]["status"], "FAIL")
        self.assertEqual(t2b_bss["verdict"], "FAIL")
        self.assertIsNone(rep_bss["selected_canary"])

        # Data-quality warning detection for S2 zero-fill MTM and duplicate market IDs
        dq_state, dq_now = _make_state(
            {
                "S2_NEGRISK_PRESPLIT_YES": {
                    "closed_trades": [
                        {"cluster_id": "S2_NR:1", "event_id": "1", "filled_legs": 0, "realized_pnl_usd": -0.20, "realized_pnl_15x_usd": -0.35}
                    ],
                    "open_positions": {},
                    "resting_quotes": {},
                },
                "T2B_SPORTS_SHARP_ANCHOR": {
                    "closed_trades": [
                        {"cluster_id": "SPORT:1", "market_id": "6902913", "realized_pnl_usd": 5.0, "realized_pnl_15x_usd": 4.8},
                        {"cluster_id": "SPORT:1", "market_id": "6902913", "realized_pnl_usd": 4.0, "realized_pnl_15x_usd": 3.8},
                    ],
                    "open_positions": {},
                    "resting_quotes": {},
                },
            },
            elapsed_hours=62.8,
        )
        rep_dq = evaluate_barbell_graduation(dq_state, now_ts=dq_now, n_boot=200)
        self.assertIn("S2_ZERO_FILL_MTM_TRADES:1", rep_dq["tracks"]["S2_NEGRISK_PRESPLIT_YES"]["data_quality_warnings"])
        self.assertIn("DUPLICATE_MARKET_CLOSED_TRADES:1", rep_dq["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["data_quality_warnings"])

        # If elapsed < 168h (e.g., Day 2.6 = 62.8h), even strong T2B/T2C must remain PENDING / HOLD_SHADOW
        state_early, now_early = _make_state(
            {"T2B_SPORTS_SHARP_ANCHOR": {"closed_trades": t2b_trades, "open_positions": {}, "resting_quotes": {}}},
            elapsed_hours=62.8,
        )
        rep_early = evaluate_barbell_graduation(state_early, now_ts=now_early, n_boot=400)
        self.assertEqual(rep_early["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["gates"]["elapsed_window"]["status"], "PENDING")
        self.assertEqual(rep_early["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["verdict"], "PENDING")
        self.assertIsNone(rep_early["selected_canary"])
        self.assertEqual(rep_early["portfolio_decision"], "HOLD_SHADOW_ALL")

    def test_drawdown_and_feed_health_failure_gates(self) -> None:
        # 1. Drawdown > 15% of $1,000 shadow NAV triggers FAIL_DRAWDOWN
        dd_trades = _make_winning_track_trades("SPORT", 25, win_pnl=10.0, win_pnl_15x=9.5, loss_every=0)
        # Inject consecutive -$90 losses (total -$180 drawdown = 18% > 15%)
        for k in range(2):
            dd_trades.append({
                "cluster_id": f"SPORT:CRASH{k}",
                "closed_ts": 1_796_200_000.0 + k * 600.0,
                "realized_pnl_usd": -90.0,
                "realized_pnl_15x_usd": -90.0,
                "p_model": 0.70,
                "entry_px": 0.60,
                "outcome": 0.0,
            })
        state_dd, now_dd = _make_state({"T2B_SPORTS_SHARP_ANCHOR": {"closed_trades": dd_trades, "open_positions": {}, "resting_quotes": {}}})
        rep_dd = evaluate_barbell_graduation(state_dd, now_ts=now_dd, n_boot=400)
        t2b_dd = rep_dd["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
        self.assertEqual(t2b_dd["gates"]["drawdown_bound"]["status"], "FAIL")
        self.assertEqual(t2b_dd["verdict"], "FAIL_DRAWDOWN")
        self.assertEqual(t2b_dd["recommended_action"], "HOLD_SHADOW")

        # 2. Broken ESPN feed fails T2B feed_health gate while leaving Deribit T2C feed_health PASS
        bad_fh = _healthy_feed_health()
        bad_fh["espn_games"] = 0
        state_fh, now_fh = _make_state(
            {
                "T2B_SPORTS_SHARP_ANCHOR": {"closed_trades": _make_winning_track_trades("SPORT", 26), "open_positions": {}, "resting_quotes": {}},
                "T2C_DERIBIT_IV_AND_MACRO_LADDERS": {"closed_trades": _make_winning_track_trades("CRYPTO_IV:BTC", 21), "open_positions": {}, "resting_quotes": {}},
            },
            feed_health=bad_fh,
        )
        rep_fh = evaluate_barbell_graduation(state_fh, now_ts=now_fh, n_boot=400)
        self.assertEqual(rep_fh["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["gates"]["feed_health"]["status"], "FAIL")
        self.assertEqual(rep_fh["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["verdict"], "FAIL_FEED_UNHEALTHY")
        self.assertEqual(rep_fh["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["gates"]["feed_health"]["status"], "PASS")
        self.assertEqual(rep_fh["selected_canary"]["track_id"], "T2C_DERIBIT_IV_AND_MACRO_LADDERS")

        # 3. Stale state fails ALL tracks' feed_health gate
        state_stale, now_stale = _make_state({}, stale_sec=3600.0)
        rep_stale = evaluate_barbell_graduation(state_stale, now_ts=now_stale, n_boot=200)
        self.assertTrue(rep_stale["feed_health"]["stale"])
        self.assertEqual(rep_stale["portfolio_decision"], "HOLD_SHADOW_FEED_UNHEALTHY")
        self.assertEqual(rep_stale["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["gates"]["feed_health"]["status"], "FAIL")

    def test_malformed_and_empty_state_handling_strict_json(self) -> None:
        # Completely malformed root
        rep_none = evaluate_barbell_graduation(None, now_ts=1_796_152_000.0, n_boot=200)
        self.assertEqual(rep_none["portfolio_decision"], "HOLD_SHADOW_INVALID_STATE")
        self.assertEqual(len(rep_none["tracks"]), len(TRACK_IDS))
        json.dumps(rep_none, allow_nan=False)

        # Partially corrupted tracks, NaN/Inf/string values, list-typed open_positions
        corrupt = {
            "schema": "dominus_barbell_shadow_v1",
            "started_ts": 1_795_926_600.0,
            "updated_ts": 1_796_152_600.0,
            "nav_usd": -50.0,  # invalid -> fallback to 1000
            "feed_health": _healthy_feed_health(),
            "tracks": {
                "T2B_SPORTS_SHARP_ANCHOR": {
                    "open_positions": [{"id": "x"}],
                    "resting_quotes": "corrupt_str",
                    "closed_trades": [
                        "not_a_dict",
                        {"realized_pnl_usd": float("nan")},
                        {"realized_pnl_usd": "not_a_num"},
                        {"cluster_id": "SPORT:OK1", "realized_pnl_usd": 5.0, "realized_pnl_15x_usd": 4.5, "closed_ts": 1_796_000_000.0},
                    ],
                },
                "T2C_DERIBIT_IV_AND_MACRO_LADDERS": "corrupt_track_entry",
                "T3A_HRRR_WEATHER_NO": {"closed_trades": "not_a_list"},
            },
        }
        rep_c = evaluate_barbell_graduation(corrupt, now_ts=1_796_152_630.0, n_boot=200)
        self.assertEqual(rep_c["virtual_nav_usd"], 1000.0)
        t2b = rep_c["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
        self.assertEqual(t2b["closed_trades"], 1)
        self.assertEqual(t2b["open_positions"], 1)
        self.assertTrue(any("SKIPPED_MALFORMED_TRADES:3" in w for w in t2b["data_quality_warnings"]))
        self.assertTrue(any("MALFORMED_TRACK_OBJECT" in w for w in rep_c["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["data_quality_warnings"]))
        self.assertTrue(any("MALFORMED_CLOSED_TRADES" in w for w in rep_c["tracks"]["T3A_HRRR_WEATHER_NO"]["data_quality_warnings"]))
        # Must serialize cleanly under strict RFC-8259 JSON (no NaN / Infinity)
        encoded = json.dumps(rep_c, allow_nan=False)
        self.assertIn(SCORECARD_SCHEMA, encoded)
        md = render_scorecard_markdown(rep_c)
        self.assertIn("T2B_SPORTS_SHARP_ANCHOR", md)

    def test_cli_smoke_local_remote_and_isolation_guards(self) -> None:
        t2b_trades = _make_winning_track_trades("SPORT", 26)
        state, now_ts = _make_state(
            {"T2B_SPORTS_SHARP_ANCHOR": {"closed_trades": t2b_trades, "open_positions": {}, "resting_quotes": {}}},
            elapsed_hours=170.0,
        )

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            st_file = td_p / "barbell_shadow_state.json"
            st_file.write_text(json.dumps(state), encoding="utf-8", newline="\n")
            json_out = td_p / "scorecard.json"
            md_out = td_p / "scorecard.md"

            buf_json = io.StringIO()
            with mock.patch("sys.stdout", buf_json):
                rc = cli_main([
                    "--state-path", str(st_file),
                    "--as-of-ts", str(now_ts),
                    "--bootstrap-samples", "300",
                    "--format", "json",
                    "--json-out", str(json_out),
                    "--md-out", str(md_out),
                ])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf_json.getvalue())
            self.assertEqual(parsed["schema"], SCORECARD_SCHEMA)
            self.assertEqual(parsed["portfolio_decision"], "PROMOTE_SINGLE_CAPPED_CANARY")
            self.assertEqual(parsed["selected_canary"]["track_id"], "T2B_SPORTS_SHARP_ANCHOR")
            self.assertTrue(json_out.exists())
            self.assertTrue(md_out.exists())
            self.assertNotIn(b"\r\n", json_out.read_bytes())
            self.assertNotIn(b"\r\n", md_out.read_bytes())

            # Markdown stdout mode
            buf_md = io.StringIO()
            with mock.patch("sys.stdout", buf_md):
                rc2 = cli_main(["--state-path", str(st_file), "--as-of-ts", "state", "--bootstrap-samples", "300", "--format", "markdown"])
            self.assertEqual(rc2, 0)
            self.assertIn("# Dominus Wave B", buf_md.getvalue())
            self.assertIn("PROMOTE_SINGLE_CAPPED_CANARY", buf_md.getvalue())

        # Mocked read-only SSH remote fetch smoke test
        fake_proc = mock.Mock(returncode=0, stdout=json.dumps(state), stderr="")
        with mock.patch("scripts.evaluate_barbell_graduation.subprocess.run", return_value=fake_proc) as m_run:
            loaded = load_state_from_remote("kraken-finland")
            self.assertEqual(loaded["schema"], "dominus_barbell_shadow_v1")
            cmd_called = m_run.call_args[0][0]
            self.assertEqual(cmd_called[0], "ssh")
            self.assertIn("BatchMode=yes", cmd_called)
            self.assertTrue(cmd_called[-1].startswith("cat -- "))

        # Isolation guards block protected writes and shell injection in remote args
        with self.assertRaises(ScorecardIsolationError):
            assert_safe_report_output_path(Path("data/polymarket/forbidden.json"))
        with self.assertRaises(ScorecardIsolationError):
            assert_safe_report_output_path(Path("config/forbidden.json"))
        with self.assertRaises(ScorecardIsolationError):
            load_state_from_remote("kraken-finland; rm -rf /")
        with self.assertRaises(ScorecardIsolationError):
            load_state_from_remote("kraken-finland", "/tmp/../etc/passwd")


if __name__ == "__main__":
    unittest.main()
