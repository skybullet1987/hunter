"""PCL-131 regression tests: T4C BL skew damping/capping parity, hot-reload & T2E US-equity trading-day TTE."""
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from datetime import datetime, timezone
import json
import math
import os
import tempfile
import unittest

import scripts.barbell_shadow_arena as bsa
from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    evaluate_t4c_midrange_deribit_iv_skew,
    norm_cdf,
)


def _mk_book(tok: str, bid: float, ask: float, now_ts: float, sz: float = 500.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)], ts=now_ts)


def _flat_above(spot: float, strike: float, iv: float, tte_days: float) -> float:
    t_yr = max(1e-5, tte_days / 365.0)
    sig_rt = max(1e-9, iv * math.sqrt(t_yr))
    d2 = (math.log(spot / strike) - 0.5 * iv * iv * t_yr) / sig_rt
    return norm_cdf(d2)


class TestPCL131T4CSkewAndT2ETradingDays(unittest.TestCase):
    def test_01_default_raw_bl_identity_and_pre_damp_clamping(self) -> None:
        spot, strike, iv, tte = 1471.47, 1400.0, 0.72, 1.0
        # Call-spread FD branch
        p_def_fd = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte, iv_annual=iv,
            iv_lo=0.80, iv_hi=0.64, dk_usd=50.0,
        )
        p_one_fd = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte, iv_annual=iv,
            iv_lo=0.80, iv_hi=0.64, dk_usd=50.0,
            bl_skew_weight=1.0, bl_skew_max_abs=None,
        )
        self.assertIsNotNone(p_def_fd)
        self.assertEqual(p_def_fd, p_one_fd)

        # Zero weight collapses strictly to flat N(d2)
        p_flat = _flat_above(spot, strike, iv, tte)
        p_zero_fd = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte, iv_annual=iv,
            iv_lo=0.80, iv_hi=0.64, dk_usd=50.0,
            bl_skew_weight=0.0, bl_skew_max_abs=None,
        )
        self.assertAlmostEqual(p_zero_fd, p_flat, places=12)

        # Analytic slope branch: raw probability > 1.0 MUST be clamped to 1.0 BEFORE computing adj * w_eff
        p_huge_raw = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte, iv_annual=iv,
            d_sigma_dk=-0.05,
        )
        self.assertEqual(p_huge_raw, 1.0)
        p_huge_half = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte, iv_annual=iv,
            d_sigma_dk=-0.05, bl_skew_weight=0.5, bl_skew_max_abs=None,
        )
        self.assertAlmostEqual(p_huge_half, p_flat + (1.0 - p_flat) * 0.5, places=12)

        # Cap clamps adj symmetrically
        p_huge_cap = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte, iv_annual=iv,
            d_sigma_dk=-0.05, bl_skew_weight=0.5, bl_skew_max_abs=0.03,
        )
        self.assertAlmostEqual(p_huge_cap, min(1.0, p_flat + 0.03), places=12)

        p_neg_cap = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte, iv_annual=iv,
            d_sigma_dk=0.05, bl_skew_weight=0.5, bl_skew_max_abs=0.025,
        )
        self.assertAlmostEqual(p_neg_cap, max(0.0, p_flat - 0.025), places=12)

    def test_02_damped_capped_strategy_parity_single_and_range_strikes(self) -> None:
        now_ts = 1_796_920_000.0
        yb = _mk_book("YT", 0.19, 0.20, now_ts)
        nb = _mk_book("NT", 0.79, 0.80, now_ts)

        # Single strike (ETH spot=1471.47 vs K=1400.0), steep put skew wing FD + analytic slope
        for kw_strat, kw_arena in (
            (
                {"iv_smile_lo": 0.86, "iv_smile_hi": 0.60, "smile_dk_usd": 50.0},
                {"iv_lo": 0.86, "iv_hi": 0.60, "dk_usd": 50.0},
            ),
            (
                {"iv_slope_d_sigma_dK": -0.0022},
                {"d_sigma_dk": -0.0022},
            ),
        ):
            for w, cap in ((1.0, None), (0.5, None), (0.5, 0.02), (0.35, 0.015), (0.0, 0.02)):
                c = evaluate_t4c_midrange_deribit_iv_skew(
                    market_id="7580399",
                    asset="ETH",
                    question="Will Ethereum be above $1,400 on December 11?",
                    spot=1471.47,
                    strike=1400.0,
                    iv_annual=0.72,
                    tte_days=1.0,
                    direction="UP",
                    yes_book=yb,
                    no_book=nb,
                    volume_usd=50_000.0,
                    fees_enabled=False,
                    fee_type=None,
                    min_edge=0.01,
                    max_edge_sanity=0.95,
                    bl_skew_weight=w,
                    bl_skew_max_abs=cap,
                    **kw_strat,
                )
                p_ar = bsa._bl_digital_above_from_smile(
                    spot=1471.47,
                    strike=1400.0,
                    tte_days=1.0,
                    iv_annual=0.72,
                    bl_skew_weight=w,
                    bl_skew_max_abs=cap,
                    **kw_arena,
                )
                self.assertIsNotNone(c, f"missing cand for w={w}, cap={cap}, kw={kw_strat}")
                self.assertEqual(c["side"], "YES")
                self.assertAlmostEqual(c["p_mid_iv"], round(p_ar, 5), places=5)
                if cap is not None:
                    self.assertLessEqual(abs(c["skew_adj_bps"]), cap * 10000.0 + 0.2)

        # Range strike (BTC spot=47200, bucket $46,000-$48,000)
        w_r, cap_r = 0.4, 0.02
        c_rng = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="7580398",
            asset="BTC",
            question="Will Bitcoin be between $46,000 and $48,000 on December 11?",
            spot=47200.0,
            strike=46000.0,
            strike_hi=48000.0,
            iv_annual=0.65,
            tte_days=1.1,
            direction="UP",
            yes_book=yb,
            no_book=nb,
            volume_usd=50_000.0,
            fees_enabled=False,
            fee_type=None,
            min_edge=0.01,
            max_edge_sanity=0.95,
            iv_smile_lo=0.76,
            iv_smile_hi=0.58,
            smile_dk_usd=1000.0,
            iv_hi_annual=0.60,
            iv_hi_smile_lo=0.68,
            iv_hi_smile_hi=0.54,
            hi_smile_dk_usd=1000.0,
            bl_skew_weight=w_r,
            bl_skew_max_abs=cap_r,
        )
        p_lo = bsa._bl_digital_above_from_smile(
            spot=47200.0, strike=46000.0, tte_days=1.1, iv_annual=0.65,
            iv_lo=0.76, iv_hi=0.58, dk_usd=1000.0,
            bl_skew_weight=w_r, bl_skew_max_abs=cap_r,
        )
        p_hi = bsa._bl_digital_above_from_smile(
            spot=47200.0, strike=48000.0, tte_days=1.1, iv_annual=0.60,
            iv_lo=0.68, iv_hi=0.54, dk_usd=1000.0,
            bl_skew_weight=w_r, bl_skew_max_abs=cap_r,
        )
        p_rng_ar = max(0.0, min(1.0, p_lo - p_hi))
        self.assertIsNotNone(c_rng)
        self.assertEqual(c_rng["side"], "YES")
        self.assertAlmostEqual(c_rng["p_mid_iv"], round(p_rng_ar, 5), places=5)

    def test_03_get_t4c_bl_skew_params_hot_reload_and_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cfg_p = td_p / "strategy_cfg.json"
            arena = bsa.BarbellShadowArena(out_dir=td_p / "out", nav_usd=1000.0)
            arena._strategy_config_path = cfg_p
            arena._overlay_path = td_p / "overlay.json"

            # Missing file -> default (1.0, None)
            self.assertEqual(arena._get_t4c_bl_skew_params(), (1.0, None))

            # Missing keys -> default (1.0, None)
            cfg_p.write_text(json.dumps({"riskless_boxes": {}}), encoding="utf-8")
            self.assertEqual(arena._get_t4c_bl_skew_params(), (1.0, None))

            # Set damped + capped params and bump mtime_ns -> hot-reloads immediately
            cfg_p.write_text(
                json.dumps({"riskless_boxes": {"t4c_bl_skew_weight": 0.45, "t4c_bl_skew_max_abs": 0.025}}),
                encoding="utf-8",
            )
            st1 = cfg_p.stat()
            os.utime(cfg_p, ns=(st1.st_atime_ns, st1.st_mtime_ns + 5_000_000_000))
            self.assertEqual(arena._get_t4c_bl_skew_params(), (0.45, 0.025))

            # Out-of-range values clamp strictly to [0.0, 1.0]
            cfg_p.write_text(
                json.dumps({"riskless_boxes": {"t4c_bl_skew_weight": 2.5, "t4c_bl_skew_max_abs": -0.1}}),
                encoding="utf-8",
            )
            st2 = cfg_p.stat()
            os.utime(cfg_p, ns=(st2.st_atime_ns, st2.st_mtime_ns + 10_000_000_000))
            self.assertEqual(arena._get_t4c_bl_skew_params(), (1.0, 0.0))

            # Reset max_abs to null -> None
            cfg_p.write_text(
                json.dumps({"riskless_boxes": {"t4c_bl_skew_weight": 0.0, "t4c_bl_skew_max_abs": None}}),
                encoding="utf-8",
            )
            st3 = cfg_p.stat()
            os.utime(cfg_p, ns=(st3.st_atime_ns, st3.st_mtime_ns + 15_000_000_000))
            self.assertEqual(arena._get_t4c_bl_skew_params(), (0.0, None))

    def test_04_t2e_us_equity_trading_day_tte_scaling_and_metals_untouched(self) -> None:
        # Thu 2026-12-10 17:21:43 UTC (12:21:43 EST) -> Fri 2026-12-11 21:00:00 UTC (16:00:00 EST)
        now_thu = datetime(2026, 12, 10, 17, 21, 43, tzinfo=timezone.utc).timestamp()
        end_fri = datetime(2026, 12, 11, 21, 0, 0, tzinfo=timezone.utc).timestamp()
        cal_tte = (end_fri - now_thu) / 86400.0
        eff_tte = bsa._us_equity_effective_calendar_tte_days(now_thu, end_fri, cal_tte)
        expected_td = (3.0 * 3600.0 + 38.0 * 60.0 + 17.0) / (6.5 * 3600.0) + 1.0
        self.assertAlmostEqual(expected_td, 1.56, places=2)
        self.assertAlmostEqual(eff_tte, expected_td * (365.0 / 252.0), places=4)
        self.assertAlmostEqual(eff_tte, 2.26, places=2)

        # Summer EDT check: Thu 2026-07-09 16:30:00 UTC (12:30 EDT) -> Fri 2026-07-10 20:00:00 UTC (16:00 EDT) = 10h
        now_sum = datetime(2026, 7, 9, 16, 30, 0, tzinfo=timezone.utc).timestamp()
        end_sum = datetime(2026, 7, 10, 20, 0, 0, tzinfo=timezone.utc).timestamp()
        eff_sum = bsa._us_equity_effective_calendar_tte_days(now_sum, end_sum, 1.15)
        self.assertAlmostEqual(eff_sum, (10.0 / 6.5) * (365.0 / 252.0), places=4)

        # Fallback tzinfo matches EST/EDT offsets directly
        fb_tz = bsa._UsEasternFallbackTZ()
        self.assertEqual(datetime(2026, 12, 10, 17, 0, tzinfo=timezone.utc).astimezone(fb_tz).hour, 12)
        self.assertEqual(datetime(2026, 7, 9, 16, 0, tzinfo=timezone.utc).astimezone(fb_tz).hour, 12)

        # Weekend window (0 remaining regular hours, now < end) floors cleanly to 0.005; expired returns fallback
        sat_ts = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        sun_ts = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertAlmostEqual(bsa._us_equity_effective_calendar_tte_days(sat_ts, sun_ts, 1.0), 0.005, places=6)
        self.assertAlmostEqual(bsa._us_equity_effective_calendar_tte_days(end_fri, now_thu, -0.5), -0.5, places=6)

        # Ticker classifier includes US cash equities and excludes 23h metals/commodities/crypto
        for eq_t in ("AAPL", "SPY", "QQQ", "TSLA", "NVDA"):
            self.assertTrue(bsa._is_us_cash_equity_ticker(eq_t), eq_t)
        for non_eq in ("XAU", "XAG", "CL", "GOLD", "SILVER", "OIL", "WTI", "BRENT", "NG", "COPPER", "BTC", "ETH"):
            self.assertFalse(bsa._is_us_cash_equity_ticker(non_eq), non_eq)

        # End-to-end _eval_t2e_equity_market: AAPL 7590775 moves from ~0.692 NO to ~0.53 NO; XAU 7591699 untouched
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            arena = bsa.BarbellShadowArena(out_dir=td_p / "out", nav_usd=1000.0)
            books = {
                "NT_AAPL": _mk_book("NT_AAPL", 0.48, 0.55, now_thu),
                "NT_XAU": _mk_book("NT_XAU", 0.88, 0.90, now_thu),
            }
            eq_snap = {
                "AAPL": {"spot": 344.37, "vol_annual": 0.203},
                "XAU": {"spot": 3660.0, "vol_annual": 0.22},
            }
            m_aapl = {
                "id": "7590775",
                "question": "Will Apple (AAPL) hit (LOW) $340 Week of December 7 2026?",
                "clobTokenIds": '["YT_AAPL", "NT_AAPL"]',
                "outcomes": '["Yes", "No"]',
                "endDate": "2026-12-11T21:00:00Z",
                "volumeNum": 50_000.0,
            }
            m_xau = {
                "id": "7591699",
                "question": "Will Gold (XAUUSD) hit (LOW) $3,600 Week of December 7 2026?",
                "clobTokenIds": '["YT_XAU", "NT_XAU"]',
                "outcomes": '["Yes", "No"]',
                "endDate": "2026-12-11T21:00:00Z",
                "volumeNum": 50_000.0,
            }
            arena._eval_t2e_equity_market(m_aapl, eid="E1", books=books, equity_vol_snap=eq_snap, now_ts=now_thu)
            arena._eval_t2e_equity_market(m_xau, eid="E2", books=books, equity_vol_snap=eq_snap, now_ts=now_thu)

            p_yes_aapl = arena._live_fair_probs_by_track["7590775"]["T2E_EQUITY_COMMODITY_IV_NO"]["p_yes"]
            p_no_aapl = 1.0 - p_yes_aapl
            self.assertAlmostEqual(p_no_aapl, 0.533, delta=0.015)

            p_yes_xau = arena._live_fair_probs_by_track["7591699"]["T2E_EQUITY_COMMODITY_IV_NO"]["p_yes"]
            p_yes_xau_cal = bsa._compute_lognormal_fair_p_yes(
                spot=3660.0, strike=3600.0, strike_hi=None, iv_annual=0.22,
                tte_days=cal_tte, direction="DOWN", is_expiry_digital=False, vol_safety_mult=1.10,
            )
            self.assertAlmostEqual(p_yes_xau, round(max(0.0005, min(0.9995, p_yes_xau_cal)), 5), places=5)

    def test_05_eval_t4c_wires_skew_params_into_live_fair_prob(self) -> None:
        now_ts = datetime(2026, 12, 10, 17, 0, 0, tzinfo=timezone.utc).timestamp()
        end_iso = "2026-12-11T17:00:00Z"
        ds_snap = {"ETH": {"spot": 1471.47, "iv": 0.72}}
        m_eth = {
            "id": "7580399",
            "question": "Will the price of Ethereum be above $1,400 on December 11?",
            "clobTokenIds": '["YT_E", "NT_E"]',
            "outcomes": '["Yes", "No"]',
            "endDate": end_iso,
            "volumeNum": 80_000.0,
        }
        books = {"YT_E": _mk_book("YT_E", 0.72, 0.74, now_ts), "NT_E": _mk_book("NT_E", 0.26, 0.28, now_ts)}
        orig_lookup = bsa.lookup_deribit_iv_and_skew
        bsa.lookup_deribit_iv_and_skew = lambda ds, k, t: (0.72, -0.0022, 0.86, 0.60, 50.0)
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                cfg_p = td_p / "cfg.json"
                cfg_p.write_text(
                    json.dumps({"riskless_boxes": {"t4c_bl_skew_weight": 0.4, "t4c_bl_skew_max_abs": 0.02}}),
                    encoding="utf-8",
                )
                arena = bsa.BarbellShadowArena(out_dir=td_p / "out", nav_usd=1000.0)
                arena._strategy_config_path = cfg_p
                arena._eval_t4c_midrange_deribit_market(m_eth, eid="E_ETH", books=books, deribit_snap=ds_snap, now_ts=now_ts)
                rec_p = arena._live_fair_probs_by_track["7580399"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["p_yes"]
        finally:
            bsa.lookup_deribit_iv_and_skew = orig_lookup
        exp_p = bsa._bl_digital_above_from_smile(
            spot=1471.47, strike=1400.0, tte_days=1.0, iv_annual=0.72,
            d_sigma_dk=-0.0022, iv_lo=0.86, iv_hi=0.60, dk_usd=50.0,
            bl_skew_weight=0.4, bl_skew_max_abs=0.02,
        )
        self.assertAlmostEqual(rec_p, round(max(0.001, min(0.999, exp_p)), 5), places=5)


if __name__ == "__main__":
    unittest.main()
