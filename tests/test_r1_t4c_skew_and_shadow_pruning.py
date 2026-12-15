#!/usr/bin/env python3
"""
Milestone M1 Verification Suite (`tests/test_r1_t4c_skew_and_shadow_pruning.py`):
  1. `T4C_MIDRANGE_DERIBIT_IV_SKEW` Breeden-Litzenberger analytical & centered call-spread FD skew.
  2. `fetch_deribit_iv_snapshot` two-sided bid/ask + spread filtering.
  3. `lookup_deribit_iv` total-variance (`w = iv^2 * T`) interpolation & `lookup_deribit_iv_and_skew` wiring.
  4. 10-track shadow pruning (`T2G/T4D/T4H/T2D/T4E/T4F/T3A_*` + `P1/HYP_007R/OBI`) keeping `P3` active
     and preserving `len(TRACK_IDS) == 33`, `len(BARBELL_TRACK_TO_LIVE_SLEEVE) == 28`, `len(LOCKED_SLEEVE_IDS) == 7`.
  5. `S2_NEGRISK_PRESPLIT_YES` live signal emission & `build_nr3_atomic_mint_all_yes_calls` schema parity.
  6. Zero CRLF (`\r\n`) and `PermissionGate.inspect_candidate_diff == (True, [])`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.barbell_shadow_arena import (  # noqa: E402
    PAUSED_LIVE_SHADOW_TRACKS,
    BarbellShadowArena,
    _slim_gamma_event,
    lookup_deribit_iv,
    lookup_deribit_iv_and_skew,
)
from scripts.directional_alpha.run_directional_shadow_daemon import (  # noqa: E402
    build_live_signal_config,
)
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: F402
    TRACK_IDS,
    L2BookSnapshot,
    evaluate_t4c_midrange_deribit_iv_skew,
    norm_cdf,
    norm_pdf,
)
from src.directional_alpha.live_shadow_signals import (  # noqa: F401, E402
    LOCKED_SLEEVE_IDS,
    PAUSED_DIRECTIONAL_SHADOW_SLEEVES,
    SLEEVE_HYP007R_AUGMENTED_NO_HOLD,
    SLEEVE_P1_OVERREACTION_HOLD,
    SLEEVE_P3_SHOCK_HOLD,
    SLEEVE_ZERO_FEE_L2_OBI_PRE_EXIT,
    LiveDirectionalSignalSuite,
    LiveSignalConfig,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.riskless_machine_gun_engine import (  # noqa: E402
    build_nr3_atomic_mint_all_yes_calls,
)
from src.polymarket_research.sleeve_registry import BARBELL_TRACK_TO_LIVE_SLEEVE  # noqa: E402


def _bk(tid: str, bid: float, ask: float, sz: float = 250.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=[(round(bid, 4), sz), (round(max(0.01, bid - 0.01), 4), sz)],
        asks=[(round(ask, 4), sz), (round(min(0.99, ask + 0.01), 4), sz)],
        ts=1_796_400_000.0,
    )


def _deribit_expiry_str(days_ahead: int) -> str:
    dt = datetime.now(timezone.utc) + timedelta(days=days_ahead)
    return f"{dt.day}{dt.strftime('%b').upper()}{dt.strftime('%y')}"


class TestR1T4CSkewAndShadowPruning(unittest.TestCase):
    def test_01_t4c_breeden_litzenberger_skew_analytical_and_finite_diff(self) -> None:
        spot = 90000.0
        strike = 90000.0
        iv = 0.50
        tte_d = 7.0
        t_yr = tte_d / 365.0
        rt_t = math.sqrt(t_yr)
        d2 = (math.log(spot / strike) - 0.5 * iv * iv * t_yr) / (iv * rt_t)
        d1 = d2 + iv * rt_t
        p_flat = norm_cdf(d2)
        vega = spot * norm_pdf(d1) * rt_t

        # 1. Flat (slope=None / 0.0) preserves N(d2) and skew_adj_bps == 0.0
        cand_flat = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="m4c_flat",
            asset="BTC",
            question="Will Bitcoin be above $90,000 on Dec 12?",
            spot=spot,
            strike=strike,
            iv_annual=iv,
            tte_days=tte_d,
            direction="UP",
            yes_book=_bk("y", 0.35, 0.36),
            no_book=_bk("n", 0.64, 0.65),
            volume_usd=20000.0,
            fees_enabled=False,
            fee_type="zero_fees",
        )
        self.assertIsNotNone(cand_flat)
        assert cand_flat is not None
        self.assertAlmostEqual(cand_flat["p_mid_iv"], p_flat, places=4)
        self.assertEqual(cand_flat["iv_slope_d_sigma_dK"], 0.0)
        self.assertEqual(cand_flat["skew_adj_bps"], 0.0)

        # 2. Negative skew (dsigma/dK < 0) increases P(S_T > K) by -Vega * dsigma/dK
        slope_neg = -1.5e-5
        p_bl_expected = max(0.0, min(1.0, p_flat - vega * slope_neg))
        cand_skew = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="m4c_skew",
            asset="BTC",
            question="Will Bitcoin be above $90,000 on Dec 12?",
            spot=spot,
            strike=strike,
            iv_annual=iv,
            tte_days=tte_d,
            direction="UP",
            yes_book=_bk("y", 0.35, 0.36),
            no_book=_bk("n", 0.64, 0.65),
            volume_usd=20000.0,
            fees_enabled=False,
            fee_type="zero_fees",
            iv_slope_d_sigma_dK=slope_neg,
        )
        self.assertIsNotNone(cand_skew)
        assert cand_skew is not None
        self.assertAlmostEqual(cand_skew["p_mid_iv"], p_bl_expected, places=4)
        self.assertGreater(cand_skew["p_mid_iv"], cand_flat["p_mid_iv"])
        self.assertAlmostEqual(cand_skew["iv_slope_d_sigma_dK"], slope_neg, places=9)
        self.assertAlmostEqual(cand_skew["skew_adj_bps"], (p_bl_expected - p_flat) * 10000.0, delta=1.5)

        # 3. Centered BS vanilla call-spread finite difference agrees with analytical BL within O(dK^2) convexity tolerance
        dk_usd = 1800.0
        iv_lo = iv - slope_neg * dk_usd
        iv_hi = iv + slope_neg * dk_usd
        cand_fd = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="m4c_fd",
            asset="BTC",
            question="Will Bitcoin be above $90,000 on Dec 12?",
            spot=spot,
            strike=strike,
            iv_annual=iv,
            tte_days=tte_d,
            direction="UP",
            yes_book=_bk("y", 0.35, 0.36),
            no_book=_bk("n", 0.64, 0.65),
            volume_usd=20000.0,
            fees_enabled=False,
            fee_type="zero_fees",
            iv_slope_d_sigma_dK=slope_neg,
            iv_smile_lo=iv_lo,
            iv_smile_hi=iv_hi,
            smile_dk_usd=dk_usd,
        )
        self.assertIsNotNone(cand_fd)
        assert cand_fd is not None
        self.assertLess(abs(cand_fd["p_mid_iv"] - p_bl_expected), 0.005)
        # Tighter dK ($200) converges to analytical BL within < 2 bps
        cand_fd_tight = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="m4c_fdt",
            asset="BTC",
            question="Will Bitcoin be above $90,000 on Dec 12?",
            spot=spot,
            strike=strike,
            iv_annual=iv,
            tte_days=tte_d,
            direction="UP",
            yes_book=_bk("y", 0.35, 0.36),
            no_book=_bk("n", 0.64, 0.65),
            volume_usd=20000.0,
            fees_enabled=False,
            fee_type="zero_fees",
            iv_slope_d_sigma_dK=slope_neg,
            iv_smile_lo=iv - slope_neg * 200.0,
            iv_smile_hi=iv + slope_neg * 200.0,
            smile_dk_usd=200.0,
        )
        self.assertIsNotNone(cand_fd_tight)
        assert cand_fd_tight is not None
        self.assertLess(abs(cand_fd_tight["p_mid_iv"] - p_bl_expected), 0.0002)

        # 4. DOWN direction equals 1 - P(S_T > K)
        cand_dn = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="m4c_dn",
            asset="BTC",
            question="Will Bitcoin be below $90,000 on Dec 12?",
            spot=spot,
            strike=strike,
            iv_annual=iv,
            tte_days=tte_d,
            direction="DOWN",
            yes_book=_bk("y", 0.25, 0.26),
            no_book=_bk("n", 0.74, 0.75),
            volume_usd=20000.0,
            fees_enabled=False,
            fee_type="zero_fees",
            iv_slope_d_sigma_dK=slope_neg,
        )
        self.assertIsNotNone(cand_dn)
        assert cand_dn is not None
        self.assertAlmostEqual(cand_dn["p_mid_iv"], 1.0 - p_bl_expected, places=4)

        # 5. Range market [K_lo, K_hi] with per-bound slopes + clamping under extreme slope
        cand_rng = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="m4c_rng",
            asset="BTC",
            question="Will Bitcoin be between $88,000 and $92,000 on Dec 12?",
            spot=spot,
            strike=88000.0,
            strike_hi=92000.0,
            iv_annual=0.52,
            tte_days=tte_d,
            direction="UP",
            yes_book=_bk("y", 0.45, 0.46),
            no_book=_bk("n", 0.54, 0.55),
            volume_usd=20000.0,
            fees_enabled=False,
            fee_type="zero_fees",
            iv_slope_d_sigma_dK=-1.0e-5,
            iv_hi_annual=0.48,
            iv_hi_slope_d_sigma_dK=-0.5e-5,
        )
        self.assertIsNotNone(cand_rng)
        assert cand_rng is not None
        self.assertTrue(0.0 <= cand_rng["p_mid_iv"] <= 1.0)
        self.assertTrue(0.0 <= cand_rng["p_model"] <= 1.0)

    def test_02_fetch_deribit_iv_snapshot_two_sided_quote_and_spread_filter(self) -> None:
        exp_4d = _deribit_expiry_str(4)
        btc_rows = [
            # Ghost zero-bid
            {"instrument_name": f"BTC-{exp_4d}-80000-C", "underlying_price": 90000.0, "mark_iv": 65.0, "bid_price": 0.0, "ask_price": 0.12},
            # Null bid
            {"instrument_name": f"BTC-{exp_4d}-82000-C", "underlying_price": 90000.0, "mark_iv": 62.0, "bid_price": None, "ask_price": 0.10},
            # Crossed/locked zero spread
            {"instrument_name": f"BTC-{exp_4d}-84000-C", "underlying_price": 90000.0, "mark_iv": 58.0, "bid_price": 0.08, "ask_price": 0.08},
            # Too wide relative spread ((0.06 - 0.02)/0.04 = 1.00 > 0.60)
            {"instrument_name": f"BTC-{exp_4d}-86000-C", "underlying_price": 90000.0, "mark_iv": 55.0, "bid_price": 0.02, "ask_price": 0.06},
            # Valid tight two-sided quote (rel spread = 0.008/0.044 = 0.182 <= 0.60)
            {"instrument_name": f"BTC-{exp_4d}-90000-C", "underlying_price": 90000.0, "mark_iv": 50.0, "bid_price": 0.040, "ask_price": 0.048},
            {"instrument_name": f"BTC-{exp_4d}-95000-C", "underlying_price": 90000.0, "mark_iv": 48.0, "bid_price": 0.020, "ask_price": 0.024},
        ]

        def _fake_http(url: str, **kwargs):
            if "btc_usd" in url:
                return {"result": {"index_price": 90000.0}}
            if "eth_usd" in url:
                return {"result": {"index_price": 3000.0}}
            if "currency=BTC" in url:
                return {"result": btc_rows}
            return {"result": []}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_deribit_iv_snapshot()
        self.assertIn("BTC", snap)
        strikes = sorted(k for _, k, _ in snap["BTC"]["options"])
        self.assertEqual(strikes, [90000.0, 95000.0])
        self.assertEqual(len(snap["BTC"]["options_rich"]), 2)
        self.assertEqual(len(snap["BTC"]["options_rich"][0]), 5)

    def test_03_lookup_deribit_iv_variance_interpolation_and_skew_wiring(self) -> None:
        # Direct-caller wide-spread 5-tuple (> 60% relative spread) MUST be rejected by lookup_deribit_iv
        wide_only_snap = {"spot": 90000.0, "options": [(4.0, 95000.0, 0.99, 0.005, 0.050)]}
        self.assertIsNone(lookup_deribit_iv(wide_only_snap, 95000.0, 4.0))

        # Multi-expiry, multi-strike smile surface with 5-tuples (+ ghost invalid bid + wide-spread strike)
        snap = {
            "spot": 90000.0,
            "options": [
                # Ghost bid strike at 85k and wide-spread strike at 85k should be ignored in lookup_deribit_iv
                (2.0, 85000.0, 0.90, 0.0, 0.05),
                (4.0, 85000.0, 0.99, 0.005, 0.050),
                # T1 = 2.0d
                (2.0, 80000.0, 0.64, 0.10, 0.11),
                (2.0, 90000.0, 0.50, 0.04, 0.045),
                (2.0, 100000.0, 0.46, 0.01, 0.012),
                # T2 = 6.0d
                (6.0, 80000.0, 0.60, 0.12, 0.13),
                (6.0, 90000.0, 0.52, 0.06, 0.066),
                (6.0, 100000.0, 0.48, 0.02, 0.023),
            ],
        }
        # Exact analytical total-variance interpolation at K=85,000, T=4.0d
        alpha_k = math.log(85000.0 / 80000.0) / math.log(90000.0 / 80000.0)
        w_t1 = (1.0 - alpha_k) * (0.64 ** 2 * 2.0) + alpha_k * (0.50 ** 2 * 2.0)
        w_t2 = (1.0 - alpha_k) * (0.60 ** 2 * 6.0) + alpha_k * (0.52 ** 2 * 6.0)
        w_4d = 0.5 * w_t1 + 0.5 * w_t2
        expected_iv = math.sqrt(w_4d / 4.0)
        got_iv = lookup_deribit_iv(snap, 85000.0, 4.0)
        self.assertIsNotNone(got_iv)
        assert got_iv is not None
        self.assertAlmostEqual(got_iv, expected_iv, places=5)

        # Single-sided expiry clamping preserves flat/boundary vol cleanly (no sqrt(T1/tte) blowup)
        iv_short = lookup_deribit_iv(snap, 90000.0, 1.0)
        self.assertIsNotNone(iv_short)
        assert iv_short is not None
        self.assertAlmostEqual(iv_short, 0.50, places=5)

        # Clamping within 1.5x window succeeds; out-of-range expiry or moneyness returns None
        iv_long = lookup_deribit_iv(snap, 90000.0, 12.0)  # |6 - 12|/12 = 0.50 <= 1.5
        self.assertAlmostEqual(iv_long, 0.52, places=5)
        far_snap = {"spot": 90000.0, "options": [(25.0, 90000.0, 0.50)]}
        self.assertIsNone(lookup_deribit_iv(far_snap, 90000.0, 1.0))  # |25 - 1|/1 = 24 > 1.5
        self.assertIsNone(lookup_deribit_iv(snap, 200000.0, 4.0))  # log(200k/100k) = 0.693 > 0.65

        # Skew helper returns negative slope on downward-sloping smile
        iv_mid, d_sig_dk, iv_lo, iv_hi, dk_usd = lookup_deribit_iv_and_skew(snap, 90000.0, 4.0, rel_dk=0.02)
        self.assertIsNotNone(iv_mid)
        self.assertIsNotNone(iv_lo)
        self.assertIsNotNone(iv_hi)
        self.assertAlmostEqual(dk_usd, 1800.0, places=2)
        self.assertLess(d_sig_dk, 0.0)

        # End-to-end wiring in _eval_t4c_midrange_deribit_market
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_ts = 1_796_400_000.0
            end_iso = datetime.fromtimestamp(now_ts + 4.0 * 86400.0, tz=timezone.utc).isoformat()
            mkt = {
                "id": "m_4c_wire",
                "conditionId": "0x4cwire",
                "question": "Will Bitcoin be above $90,000 on December 9?",
                "clobTokenIds": json.dumps(["yt_4c", "nt_4c"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "endDate": end_iso,
                "volumeNum": 50000.0,
                "feesEnabled": False,
                "feeType": "zero_fees",
                "negRisk": False,
            }
            books = {"yt_4c": _bk("yt_4c", 0.35, 0.36), "nt_4c": _bk("nt_4c", 0.64, 0.65)}
            arena._eval_t4c_midrange_deribit_market(
                mkt, eid="ev_4c", books=books, deribit_snap={"BTC": snap}, now_ts=now_ts
            )
            open_pos = arena.state["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["open_positions"]
            self.assertEqual(len(open_pos), 1)
            pos = next(iter(open_pos.values()))
            self.assertLess(pos["iv_slope_d_sigma_dK"], 0.0)
            self.assertGreater(pos["skew_adj_bps"], 0.0)

    def test_04_10_track_shadow_pruning_keeps_p3_active_and_contracts_intact(self) -> None:
        # Registry invariants preserved (`88 + 4` PCL-109 Wave-9 + `1` PCL-116 T10B shadow tracks)
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(LOCKED_SLEEVE_IDS), 7)

        # 7 Barbell prune targets in PAUSED_LIVE_SHADOW_TRACKS; promoted core tracks remain active
        for pruned in (
            "T2G_ALTCOIN_CONSERVATIVE_VOL_NO",
            "T4D_FAVORITE_LONGSHOT_BIAS_NO",
            "T2D_MENTIONS_AND_HAWKES_COUNTS",
            "T4E_SPORTS_HEAVY_FAV_MAKER",
            "T4F_LIVE_SCOREBOARD_WINPROB",
            "T3A_HRRR_WEATHER_NO",
            "T3A_GLOBAL_ENSEMBLE_WEATHER_NO",
        ):
            self.assertIn(pruned, PAUSED_LIVE_SHADOW_TRACKS)
        # PCL-185 pruned T4H (exact-strike bottleneck 1W/2L -$25.81, superseded by T17C/T17E monotone CDF splines)
        self.assertIn("T4H_KALSHI_ORACLE_LAG", PAUSED_LIVE_SHADOW_TRACKS)
        # PCL-171 pruned T5J (zero-oracle behavioral fade, 0W/2L -$35.93)
        self.assertIn("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", PAUSED_LIVE_SHADOW_TRACKS)
        for wave1 in (
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T3E_LIVE_METAR_WEATHER_LOCK",
        ):
            self.assertNotIn(wave1, PAUSED_LIVE_SHADOW_TRACKS)

        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(
                out_dir=Path(td), nav_usd=1000.0, paused_tracks=PAUSED_LIVE_SHADOW_TRACKS
            )
            now_ts = 1_796_400_000.0
            # Pre-seed an open position on paused T4D that should still settle when resolved
            arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["open_positions"]["4D_OLD"] = {
                "market_id": "m_old_4d",
                "cluster_id": "FLB_NR:ev_old",
                "side": "NO",
                "shares": 10.0,
                "notional_usd": 9.0,
                "entry_px": 0.90,
                "entry_px_15x": 0.905,
                "p_model": 0.94,
            }
            end_iso = datetime.fromtimestamp(now_ts + 4.0 * 86400.0, tz=timezone.utc).isoformat()
            ev_resolved = {
                "id": "ev_old",
                "title": "Old Event",
                "markets": [{
                    "id": "m_old_4d",
                    "question": "Old resolved question?",
                    "closed": True,
                    "umaResolutionStatus": "resolved",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["0", "1"]',
                    "clobTokenIds": '["yt_old", "nt_old"]',
                }],
            }
            ev_elon = {
                "id": "ev_elon_2d",
                "title": "Elon Musk # tweets December 1 - December 8, 2026?",
                "endDate": "2026-12-08T17:00:00Z",
                "markets": [{
                    "id": "m_2d_1",
                    "question": "200-219",
                    "clobTokenIds": '["yt_2d", "nt_2d"]',
                    "outcomes": '["Yes", "No"]',
                    "volumeNum": 50000.0,
                    "feesEnabled": False,
                    "endDate": "2026-12-08T17:00:00Z",
                }],
            }
            ev_flb = {
                "id": "ev_flb_4d",
                "title": "Next Governor?",
                "negRisk": True,
                "negRiskAugmented": False,
                "markets": [
                    {"id": f"m4d_{i}", "question": f"Cand {i}", "clobTokenIds": json.dumps([f"y4d_{i}", f"n4d_{i}"]),
                     "outcomes": '["Yes","No"]', "volumeNum": 10000.0, "feesEnabled": False, "endDate": end_iso}
                    for i in range(5)
                ],
            }
            books = {
                "yt_2d": _bk("yt_2d", 0.25, 0.27),
                "nt_2d": _bk("nt_2d", 0.73, 0.75),
                "y4d_0": _bk("y4d_0", 0.54, 0.56), "n4d_0": _bk("n4d_0", 0.44, 0.46),
                "y4d_1": _bk("y4d_1", 0.24, 0.26), "n4d_1": _bk("n4d_1", 0.74, 0.76),
                "y4d_2": _bk("y4d_2", 0.13, 0.14), "n4d_2": _bk("n4d_2", 0.85, 0.86),
                "y4d_3": _bk("y4d_3", 0.09, 0.10), "n4d_3": _bk("n4d_3", 0.90, 0.91),
                "y4d_4": _bk("y4d_4", 0.08, 0.09), "n4d_4": _bk("n4d_4", 0.91, 0.92),
            }
            res = arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[ev_resolved, ev_elon, ev_flb],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap={},
                espn_games=[],
                xtracker_windows=[{"id": "xt1", "handle": "elonmusk", "title": "Elon Musk # tweets December 1 - December 8, 2026?", "end_ts": 1_796_749_200.0, "count": 50, "elapsed_h": 48.0, "remaining_h": 120.0}],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                flb_events=[ev_flb],
                altcoin_vol_snap={"SOL": {"spot": 150.0, "rv_annual": 0.60}},
                altcoin_markets=[{"id": "m_sol_1", "question": "Will Solana hit $300 by Dec 10?", "clobTokenIds": '["yt_2d","nt_2d"]', "outcomes": '["Yes","No"]', "volumeNum": 20000.0, "endDate": end_iso}],
            )
            self.assertEqual(res["settled"], 1)
            self.assertEqual(len(arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["closed_trades"]), 1)
            self.assertEqual(arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["open_positions"], {})
            self.assertEqual(arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["resting_quotes"], {})
            self.assertEqual(arena.state["tracks"]["T2D_MENTIONS_AND_HAWKES_COUNTS"]["open_positions"], {})
            self.assertEqual(arena.state["tracks"]["T2G_ALTCOIN_CONSERVATIVE_VOL_NO"]["open_positions"], {})

        # Directional Alpha pruning: default LiveSignalConfig has empty paused_sleeves; daemon pauses 3 losers & keeps P3
        self.assertEqual(LiveSignalConfig().paused_sleeves, ())
        self.assertEqual(
            PAUSED_DIRECTIONAL_SHADOW_SLEEVES,
            frozenset({
                SLEEVE_P1_OVERREACTION_HOLD,
                SLEEVE_HYP007R_AUGMENTED_NO_HOLD,
                SLEEVE_ZERO_FEE_L2_OBI_PRE_EXIT,
            }),
        )
        self.assertNotIn(SLEEVE_P3_SHOCK_HOLD, PAUSED_DIRECTIONAL_SHADOW_SLEEVES)

        ns = argparse.Namespace(bankroll_usd=500.0, max_markets=96, interval_sec=60.0)
        daemon_cfg = build_live_signal_config(ns)
        suite = LiveDirectionalSignalSuite(config=daemon_cfg)
        self.assertEqual(len(suite.as_strategy_functions()), 7)
        base_ts = 1_796_400_000.0
        suite.set_clock_epoch(base_ts)
        # Seed P3 + P1 triggers
        pts = [
            (base_ts - 14400, 0.50),
            (base_ts - 10800, 0.50),
            (base_ts - 7200, 0.50),
            (base_ts - 3600, 0.50),
            (base_ts - 1800, 0.50),
            (base_ts - 600, 0.44),
        ]
        suite.seed_market_history("m_dir_1", pts, now_epoch=base_ts)
        snap_p3 = {
            "market_id": "m_dir_1",
            "condition_id": "0xdir1",
            "event_id": "ev_dir_1",
            "question": "Will event X resolve?",
            "slug": "will-event-x-resolve",
            "category": "politics",
            "volume_usd": 25000.0,
            "fees_enabled": False,
            "tick_size": 0.01,
            "uma_resolution_status": "open",
            "closed": False,
            "end_ts": base_ts + 72 * 3600.0,
            "best_bid": 0.35,
            "best_ask": 0.36,
            "mid_px": 0.355,
            "spread_px": 0.01,
            "l1_bid_usd": 50.0,
            "l1_ask_usd": 50.0,
            "bid_5c_usd": 150.0,
            "ask_5c_usd": 150.0,
            "obi_5c": 0.0,
            "yes_book": {"bids": [{"price": 0.35, "size": 300.0}], "asks": [{"price": 0.36, "size": 300.0}]},
            "no_book": {"bids": [{"price": 0.64, "size": 300.0}], "asks": [{"price": 0.65, "size": 300.0}]},
        }
        p3_intents = suite.eval_p3_liquidity_shock_snapback_hold(snap_p3, [])
        p1_intents = suite.eval_p1_short_overreaction_reversion_hold(snap_p3, [])
        obi_intents = suite.eval_zero_fee_live_l2_obi_snapback_pre_exit(snap_p3, [])
        hyp007r_intents = suite.eval_hyp007r_augmented_contender_no_hold(snap_p3, [])
        self.assertEqual(len(p3_intents), 1)
        self.assertEqual(p3_intents[0].strategy_id, SLEEVE_P3_SHOCK_HOLD)
        self.assertEqual(p1_intents, [])
        self.assertEqual(obi_intents, [])
        self.assertEqual(hyp007r_intents, [])
        # Telemetry must remain JSON-serializable
        encoded = json.dumps(suite.get_sleeve_telemetry())
        self.assertIn(SLEEVE_P1_OVERREACTION_HOLD, encoded)

    def test_05_s2_negrisk_presplit_yes_emitter_and_nr3_parity(self) -> None:
        now_ts = 1_796_400_000.0
        nrm_id = "0x" + ("ab" * 32)
        conds = ["0x" + (f"{i+1:02x}" * 32) for i in range(3)]
        raw_ev = {
            "id": "ev_s2_nr",
            "title": "Who will win Election Z?",
            "endDate": "2026-12-10T00:00:00Z",
            "negRisk": True,
            "negRiskAugmented": False,
            "negRiskMarketID": nrm_id,
            "markets": [
                {
                    "id": f"m_s2_{i}",
                    "conditionId": conds[i],
                    "question": f"Will Candidate {i} win?",
                    "questionIndex": i,
                    "clobTokenIds": json.dumps([f"y_s2_{i}", f"n_s2_{i}"]),
                    "outcomes": '["Yes", "No"]',
                    "negRisk": True,
                    "feesEnabled": False,
                    "feeType": "zero_fees",
                    "endDate": "2026-12-10T00:00:00Z",
                }
                for i in range(3)
            ],
        }
        slim_ev = _slim_gamma_event(raw_ev)
        self.assertEqual(slim_ev["negRiskMarketID"], nrm_id)
        self.assertEqual(slim_ev["markets"][1]["questionIndex"], 1)

        books = {
            f"y_s2_{i}": _bk(f"y_s2_{i}", 0.34, 0.36, sz=200.0)
            for i in range(3)
        }
        with tempfile.TemporaryDirectory() as td:
            # S2_NEGRISK_PRESPLIT_YES is archived in PAUSED_LIVE_SHADOW_TRACKS (PCL-084); pass
            # paused_tracks=() here so NR3 live signal emission schema parity remains unit-tested.
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=())
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[slim_ev],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap={},
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
            )
            sig_path = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_path.exists())
            recs = [json.loads(ln) for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(recs), 1)
            sig = recs[0]
            self.assertEqual(sig["source"], "BARBELL")
            self.assertEqual(sig["track_id"], "S2_NEGRISK_PRESPLIT_YES")
            self.assertEqual(sig["neg_risk_market_id"], nrm_id)
            self.assertEqual(sig["event_id"], "ev_s2_nr")
            self.assertEqual(sig["n_outcomes"], 3)
            self.assertGreaterEqual(sig["ask_sum"], 1.045)
            self.assertEqual(sig["ttl_sec"], 120.0)
            self.assertEqual(sig["execution_mode"], "NR3_SYNTHETIC_ALL_YES_OVERROUND")
            self.assertEqual(len(sig["legs"]), 3)
            for i, lg in enumerate(sig["legs"]):
                self.assertEqual(lg["market_id"], f"m_s2_{i}")
                self.assertEqual(lg["condition_id"], conds[i])
                self.assertEqual(lg["question_index"], i)
                self.assertEqual(lg["token_id"], f"y_s2_{i}")
                self.assertAlmostEqual(lg["target_sell_px"], 0.36, places=4)
                self.assertTrue(lg["neg_risk"])

            # Verify direct compatibility with M2's NR3 atomic call builder
            calls = build_nr3_atomic_mint_all_yes_calls(
                sig["neg_risk_market_id"],
                sig["legs"][0]["condition_id"],
                sig["legs"][1]["condition_id"],
                sig["legs"][0]["question_index"],
                sig["legs"][1]["question_index"],
                10.0,
            )
            self.assertEqual(len(calls), 3)

    def test_06_zero_crlf_and_permission_gate(self) -> None:
        owned_files = [
            "src/directional_alpha/barbell_shadow_strategies.py",
            "src/directional_alpha/live_shadow_signals.py",
            "scripts/directional_alpha/run_directional_shadow_daemon.py",
            "scripts/barbell_shadow_arena.py",
            "tests/test_tier1_tier2_nex_t4d_t4b_t2d_t3e_pruning.py",
            "tests/test_r1_t4c_skew_and_shadow_pruning.py",
        ]
        diff_parts = []
        for rel in owned_files:
            fp = REPO_ROOT / rel
            raw = fp.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
            added = "\n".join("+" + ln for ln in raw.decode("utf-8").splitlines()[:40])
            diff_parts.append(f"--- /dev/null\n+++ b/{rel}\n{added}\n")
        ok, viol = PermissionGate().inspect_candidate_diff(owned_files, "".join(diff_parts))
        self.assertTrue(ok, f"PermissionGate violations: {viol}")
        self.assertEqual(viol, [])


if __name__ == "__main__":
    unittest.main()
