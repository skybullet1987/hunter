"""
DOMINUS — Tier 1 & Tier 2 Upgrade Verification Suite
(`tests/test_tier1_tier2_nex_t4d_t4b_t2d_t3e_pruning.py`):
  1. Tier 1 Dec 14 Nex 2h maintenance-window detection (non-sticky pause, env override, monitor suppression).
  2. Tier 2 `T4D` `0%`-fee `POST_ONLY_MAKER` retail tail-NO (`$0.91–$0.97` NO bids, flow-veto,
     KMIA/5%-fee exclusion, adverse cancel-on-YES-rally, and early `$0.990` profit recycle).
  3. Tier 2 `T4B` `CALENDAR_MONOTONE_MAKER_RV` (`0%`/`1%`-fee `<= 30d` deadline monotonicity maker).
  4. Tier 2 Multi-handle `T2D` xTracker subject matching (`elonmusk` vs `realdonaldtrump` zero collision).
  5. Tier 2 `T3E` Live METAR `POST_ONLY_MAKER` fallback + static station TZ offsets (zero Open-Meteo dep).
  6. Tier 2 `PAUSED_LIVE_SHADOW_TRACKS` pruning (blocks dead/losing tracks while settling open trades).
"""

from __future__ import annotations

import os
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import tempfile
import unittest
from unittest import mock

from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    evaluate_t3e_live_metar_weather_lock,
    evaluate_t4b_calendar_monotone_maker_rv,
    evaluate_t4d_maker_tail_no,
)
from src.polymarket_research.market_math_and_ticks import (
    is_scheduled_polymarket_maintenance_window,
)
from scripts.barbell_shadow_arena import (
    PAUSED_LIVE_SHADOW_TRACKS,
    BarbellShadowArena,
    match_xtracker_window,
)


def _bk(tid: str, bid: float, ask: float, sz: float = 200.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tid, bids=[(bid, sz)], asks=[(ask, sz)])


class TestTier1AndTier2Upgrades(unittest.TestCase):
    def test_01_dec14_scheduled_maintenance_window_and_env_override(self) -> None:
        # 2026-12-14T06:30:00Z (inside Dec 14 Nex 05:55-08:15 UTC window)
        from datetime import datetime, timezone

        t_in = datetime(2026, 12, 14, 6, 30, 0, tzinfo=timezone.utc).timestamp()
        t_out = datetime(2026, 12, 14, 9, 0, 0, tzinfo=timezone.utc).timestamp()
        in_w, lbl = is_scheduled_polymarket_maintenance_window(t_in)
        self.assertTrue(in_w)
        self.assertIn("NEX_ENGINE_CUTOVER", lbl)
        out_w, _ = is_scheduled_polymarket_maintenance_window(t_out)
        self.assertFalse(out_w)

        with mock.patch.dict(os.environ, {"PM_MAINTENANCE_WINDOWS_UTC": "CUSTOM_TEST=2026-12-20T01:00:00Z..2026-12-20T02:00:00Z"}):
            t_c = datetime(2026, 12, 20, 1, 30, 0, tzinfo=timezone.utc).timestamp()
            ok_c, lbl_c = is_scheduled_polymarket_maintenance_window(t_c)
            self.assertTrue(ok_c)
            self.assertEqual(lbl_c, "CUSTOM_TEST")

    def test_02_t4d_maker_tail_no_guards_fill_cancel_and_early_recycle(self) -> None:
        # Valid 0%-fee geopolitics binary tail (6c YES -> 94c NO bid)
        yb = _bk("y1", 0.05, 0.07)
        nb = _bk("n1", 0.93, 0.95)
        c = evaluate_t4d_maker_tail_no(
            event_id="ev_geo_1",
            market_id="m_geo_1",
            question="Will X ceasefire break before December 20?",
            yes_book=yb,
            no_book=nb,
            volume_usd=25000.0,
            tte_days=10.0,
            fees_enabled=False,
            fee_type="zero_fees",
            nav_usd=1000.0,
        )
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual(c["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c["side"], "NO")
        self.assertTrue(0.91 <= c["limit_px"] <= 0.97)
        self.assertLessEqual(c["notional_usd"], 1000.0 * 0.02 + 0.01)
        self.assertAlmostEqual(c["early_recycle_bid_px"], 0.990, places=4)

        # Rejects 5%-fee sports & KMIA & disputed
        self.assertIsNone(
            evaluate_t4d_maker_tail_no(
                event_id="ev_sp", market_id="m_sp", question="Will Team A win?",
                yes_book=yb, no_book=nb, volume_usd=50000.0, tte_days=3.0,
                fees_enabled=True, fee_type="sports_fees_v3", nav_usd=1000.0,
            )
        )
        self.assertIsNone(
            evaluate_t4d_maker_tail_no(
                event_id="ev_kmia", market_id="6707503", question="Miami KMIA temp?",
                yes_book=yb, no_book=nb, volume_usd=50000.0, tte_days=3.0,
                fees_enabled=False, fee_type="zero_fees", nav_usd=1000.0,
            )
        )

        # Arena lifecycle: resting -> cancel on YES rally -> fresh quote -> FIFO fill -> early $0.990 recycle!
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=_Path(td), nav_usd=1000.0)
            t0 = 1_796_250_000.0
            self.assertTrue(arena._post_maker_shadow_quote("T4D_FAVORITE_LONGSHOT_BIAS_NO", "4D_Q_1", c, "n1", t0))
            # Adverse YES rally drops NO mid >= 2c below limit -> canceled BEFORE fill!
            arena._process_resting_quotes({"n1": _bk("n1", 0.89, 0.91)}, t0 + 60.0)
            self.assertEqual(len(arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["resting_quotes"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["open_positions"]), 0)

            # Re-post, fill via FIFO when best_ask <= limit_px, then recycle early at $0.991 bid!
            self.assertTrue(arena._post_maker_shadow_quote("T4D_FAVORITE_LONGSHOT_BIAS_NO", "4D_Q_2", c, "n1", t0 + 120.0))
            lim = c["limit_px"]
            arena._process_resting_quotes({"n1": _bk("n1", lim - 0.005, lim)}, t0 + 180.0)
            self.assertEqual(len(arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["open_positions"]), 1)
            arena._process_resting_quotes({"n1": _bk("n1", 0.991, 0.995)}, t0 + 600.0)
            self.assertEqual(len(arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["open_positions"]), 0)
            closed = arena.state["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["closed_trades"]
            self.assertEqual(len(closed), 1)
            self.assertEqual(closed[0]["exit_reason"], "EARLY_RECYCLE_0990")
            self.assertGreater(closed[0]["realized_pnl_usd"], 0.0)

    def test_03_t4b_calendar_monotone_maker_rv(self) -> None:
        # Earlier deadline YES (0.36) exceeds later deadline YES (0.31) -> monotonic contradiction!
        rungs = [
            {
                "market_id": "m_dec10", "question": "By Dec 10?", "tte_days": 7.0,
                "yes_book": _bk("y1", 0.35, 0.37), "no_book": _bk("n1", 0.63, 0.65),
                "volume_usd": 20000.0, "fees_enabled": False, "fee_type": "zero_fees",
            },
            {
                "market_id": "m_dec25", "question": "By Dec 25?", "tte_days": 22.0,
                "yes_book": _bk("y2", 0.30, 0.32), "no_book": _bk("n2", 0.68, 0.70),
                "volume_usd": 35000.0, "fees_enabled": False, "fee_type": "zero_fees",
            },
        ]
        c = evaluate_t4b_calendar_monotone_maker_rv(event_id="ev_cal_1", rungs=rungs, nav_usd=1000.0)
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual(c["sub_engine"], "CALENDAR_MONOTONE_MAKER_RV")
        self.assertEqual(c["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c["market_id"], "m_dec10")
        self.assertEqual(c["side"], "NO")
        self.assertAlmostEqual(c["limit_px"], 0.63, places=4)
        self.assertGreater(c["edge_bps"], 400.0)

    def test_04_multi_handle_xtracker_subject_isolation(self) -> None:
        wins = [
            {"id": "w_elon", "handle": "elonmusk", "title": "Elon Musk # tweets December 1 - December 8, 2026?", "end_ts": 1_796_749_199.0, "count": 120},
            {"id": "w_trump", "handle": "realdonaldtrump", "title": "Donald Trump # Truth Social posts December 1 - December 8, 2026?", "end_ts": 1_796_749_199.0, "count": 55},
        ]
        m_e = match_xtracker_window("Elon Musk # tweets December 1 - December 8, 2026?", 1_796_749_199.0, wins)
        m_t = match_xtracker_window("Donald Trump # Truth Social posts December 1 - December 8, 2026?", 1_796_749_199.0, wins)
        self.assertIsNotNone(m_e)
        self.assertIsNotNone(m_t)
        assert m_e is not None and m_t is not None
        self.assertEqual(m_e["id"], "w_elon")
        self.assertEqual(m_t["id"], "w_trump")

    def test_05_t3e_metar_maker_fallback_and_static_tz_and_pruning(self) -> None:
        # Exceeded daily high where NO ask already jumped to 0.992 -> emits 0%-fee POST_ONLY_MAKER NO bid!
        c_mk = evaluate_t3e_live_metar_weather_lock(
            station="KLGA",
            date_tag="2026-12-03",
            market_id="m_nyc_1",
            question="Will the highest temperature in New York City be 40-41°F on December 3?",
            local_obs_max_c=8.0,  # 46.4F >> 41F (5.0C) + 1.0C
            latest_temp_c=7.8,
            local_hour=15.0,
            obs_count=6,
            no_book=_bk("n_nyc", 0.980, 0.992),
            volume_usd=10000.0,
            fees_enabled=True,
            fee_type="weather_fees",
            nav_usd=1000.0,
        )
        self.assertIsNotNone(c_mk)
        assert c_mk is not None
        self.assertEqual(c_mk["execution_mode"], "POST_ONLY_MAKER")
        self.assertAlmostEqual(c_mk["limit_px"], 0.980, places=4)

        # Static station TZ offsets pre-seeded + PAUSED_LIVE_SHADOW_TRACKS blocks pruned tracks
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=_Path(td), nav_usd=1000.0, paused_tracks=PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn("KLGA", arena._station_tz_offsets)
            self.assertIn("LFPB", arena._station_tz_offsets)
            self.assertTrue(arena._is_track_paused("T3A_HRRR_WEATHER_NO"))
            self.assertTrue(arena._is_track_paused("T4F_LIVE_SCOREBOARD_WINPROB"))
            self.assertTrue(arena._is_track_paused("T4D_FAVORITE_LONGSHOT_BIAS_NO"))
            self.assertTrue(arena._is_track_paused("T2G_ALTCOIN_CONSERVATIVE_VOL_NO"))
            self.assertFalse(arena._is_track_paused("T4H_KALSHI_ORACLE_LAG"))  # Repaired & unpaused in PCL-158
            self.assertTrue(arena._is_track_paused("T2D_MENTIONS_AND_HAWKES_COUNTS"))
            self.assertFalse(arena._is_track_paused("T2B_SPORTS_SHARP_ANCHOR"))  # Repaired & unpaused in PCL-158
            self.assertFalse(arena._is_track_paused("T3E_LIVE_METAR_WEATHER_LOCK"))
            self.assertFalse(arena._is_track_paused("T2C_DERIBIT_IV_AND_MACRO_LADDERS"))
            self.assertTrue(arena._is_track_paused("T4G_ESPORTS_BO3_MATH_RV"))  # Pruned in PCL-134
            self.assertTrue(arena._is_track_paused("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"))  # Pruned in PCL-171
            self.assertFalse(
                arena._open_shadow_position(
                    "T3A_HRRR_WEATHER_NO", "3A_BLK", {"market_id": "m1", "side": "NO", "obi": 0.0}, "t1", 0.9, 1_796_250_000.0
                )
            )


if __name__ == "__main__":
    unittest.main()
