"""
PCL-057 Unit Tests: Verification of T5A-T5J Wave-3 live fixes & T4H range-vs-above guard.
Pure stdlib unittest, zero live network calls, deterministic.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401

import scripts.barbell_shadow_arena as bsa
from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    parse_earthquake_question,
)


def _mk_book(tid: str, bid: float, ask: float, size: float = 500.0, ts: float = 1796350000.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=((round(bid, 4), size),),
        asks=((round(ask, 4), size),),
        ts=ts,
    )


class TestPCL057EarthquakeParser(unittest.TestCase):
    def test_weekly_polymarket_earthquake_formats(self) -> None:
        title_55 = "How many 5.5 or above earthquakes worldwide November 30 - December 6?"
        cases = [
            (f"{title_55} Will there be ≤6 earthquakes of 5.5 or above magnitude worldwide?", (5.5, 0, 6)),
            (f"{title_55} Will there be 7 earthquakes of 5.5 or above magnitude worldwide?", (5.5, 7, 7)),
            (f"{title_55} Will there be 13 earthquakes of 5.5 or above magnitude worldwide?", (5.5, 13, 13)),
            (f"{title_55} Will there be more than 13 earthquakes of 5.5 or above magnitude worldwide?", (5.5, 14, None)),
            ("Will there be 0 earthquakes of 6.5 or above magnitude worldwide?", (6.5, 0, 0)),
            ("Will there be 1 earthquake of 6.5 or above magnitude worldwide?", (6.5, 1, 1)),
            ("Will there be more than 5 earthquakes of 6.5 or above magnitude worldwide?", (6.5, 6, None)),
            ("Will there be fewer than 5 earthquakes of magnitude 7.0 or higher worldwide?", (7.0, 0, 4)),
            ("Will there be between 5 and 7 earthquakes of magnitude 7.0 or higher worldwide?", (7.0, 5, 7)),
            ("Will there be 8-10 earthquakes of 5.5+ magnitude worldwide?", (5.5, 8, 10)),
            ("Will there be 10+ earthquakes of 5.5+ magnitude worldwide?", (5.5, 10, None)),
        ]
        for q, expected in cases:
            with self.subTest(q=q):
                self.assertEqual(parse_earthquake_question(q), expected)

    def test_rejects_single_occurrence_and_decimal_plus_false_positive(self) -> None:
        bad = [
            "How strong of an earthquake will occur worldwide by December 31? Will a 6.5+ earthquake occur worldwide by December 31?",
            "Will a 7.0+ earthquake occur worldwide by December 31?",
            "Magnitude 6.5+ earthquake in LA before 2027?",
            "Will California experience a 7.0 or above magnitude earthquake in 2026?",
            "Will the highest-magnitude earthquake in 2026 be 8.0 - 8.1?",
        ]
        for q in bad:
            with self.subTest(q=q):
                self.assertIsNone(parse_earthquake_question(q))


class TestPCL057T4HAndWave3ArenaFixes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.out_dir = Path(self._tmp.name)
        self.arena = bsa.BarbellShadowArena(out_dir=self.out_dir, nav_usd=1000.0)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_t4h_excludes_crypto_range_market_against_kalshi_greater(self) -> None:
        now_ts = 1796350000.0  # ~2026-12-04 02:06 UTC
        end_iso = "2026-12-05T17:00:00Z"
        end_ts = bsa.parse_iso_ts(end_iso)
        m_range = {
            "id": "m_btc_range",
            "question": "Will the price of Bitcoin be between $58,000 and $60,000 on December 5?",
            "endDate": end_iso,
            "clobTokenIds": json.dumps(["yt_rng", "nt_rng"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 50000.0,
            "feesEnabled": False,
        }
        m_above = {
            "id": "m_btc_above",
            "question": "Will the price of Bitcoin be above $58,000 on December 5?",
            "endDate": end_iso,
            "clobTokenIds": json.dumps(["yt_abv", "nt_abv"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 50000.0,
            "feesEnabled": False,
        }
        books = {
            "yt_rng": _mk_book("yt_rng", 0.14, 0.16, ts=now_ts),
            "nt_rng": _mk_book("nt_rng", 0.84, 0.86, ts=now_ts),
            "yt_abv": _mk_book("yt_abv", 0.54, 0.56, ts=now_ts),
            "nt_abv": _mk_book("nt_abv", 0.44, 0.46, ts=now_ts),
        }
        kalshi_snap = {
            "weather": [],
            "sports": [],
            "price": [{
                "asset": "BTC",
                "series": "KXBTC",
                "ticker": "KXBTC-26DEC05-T58000",
                "strike_type": "greater",
                "floor_strike": 58000.0,
                "close_ts": end_ts,
                "date_ymd": "2026-12-05",
                "yes_bid": 0.66,
                "yes_ask": 0.68,
            }],
        }
        self.arena.run_cycle_with_data(
            now_ts=now_ts,
            top_events=[],
            newest_markets=[],
            disputed_markets=[],
            books=books,
            deribit_snap={},
            espn_games=[],
            xtracker_windows=[],
            hrrr_max_c={},
            reward_pools={},
            clob_delays={},
            crypto_markets=[m_range, m_above],
            kalshi_snap=kalshi_snap,
        )
        open_4h = self.arena.state["tracks"]["T4H_KALSHI_ORACLE_LAG"]["open_positions"]
        self.assertNotIn("4H_m_btc_range_YES", open_4h)
        self.assertNotIn("4H_m_btc_range_NO", open_4h)
        self.assertIn("4H_m_btc_above_YES", open_4h)
        self.assertEqual(self.arena._cycle_track_diag["T4H"].get("px_range_excluded"), 1)

    def test_t5b_kalshi_macro_requests_limit_100_and_parses_near_fomc(self) -> None:
        now_ts = 1796350000.0
        seen_urls = []

        def _fake_http(url: str, *args, **kwargs):
            seen_urls.append(url)
            if "series_ticker=KXFEDDECISION" in url:
                return {
                    "markets": [{
                        "event_ticker": "KXFEDDECISION-26DEC",
                        "ticker": "KXFEDDECISION-26DEC-H0",
                        "title": "Fed Decision Dec 2026",
                        "yes_sub_title": "Maintains rate",
                        "yes_bid_dollars": "0.5800",
                        "yes_ask_dollars": "0.6000",
                        "close_time": "2026-12-10T18:59:00Z",
                    }]
                }
            return {"markets": []}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_kalshi_t5b_macro_and_ext_sports(now_ts)

        fed_urls = [u for u in seen_urls if "series_ticker=KXFEDDECISION" in u]
        self.assertEqual(len(fed_urls), 1)
        self.assertIn("limit=100", fed_urls[0])
        fed_rows = [r for r in snap["macro"] if r["kind"] == "FED"]
        self.assertEqual(len(fed_rows), 1)
        self.assertEqual(fed_rows[0]["fed_bucket"], "hold")

    def test_t5c_alt_trees_skips_inplay_games_before_cap(self) -> None:
        now_ts = 1796350000.0
        past_gs = "2026-12-04 00:00:00+00"
        future_gs = "2026-12-05 18:00:00+00"

        def _mk_ev(idx: int, gs: str) -> dict:
            mkts = [
                {
                    "id": f"m_{idx}_{k}",
                    "question": f"Spread: TeamA (-{k}.5)",
                    "groupItemTitle": f"Spread -{k}.5",
                    "sportsMarketType": "spreads",
                    "gameStartTime": gs,
                    "bestBid": 0.48,
                    "bestAsk": 0.50,
                    "clobTokenIds": json.dumps([f"y_{idx}_{k}", f"n_{idx}_{k}"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "volumeNum": 10000.0,
                }
                for k in range(1, 7)
            ]
            return {
                "id": f"ev_{idx}",
                "title": f"TeamA{idx} vs. TeamB{idx}",
                "tags": [{"slug": "nfl"}],
                "endDate": "2026-12-06T00:00:00Z",
                "markets": mkts,
            }

        raw_games = [_mk_ev(i, past_gs) for i in range(8)] + [_mk_ev(8, future_gs), _mk_ev(9, future_gs)]

        def _fake_http(url: str, *args, **kwargs):
            if "tag_slug=games" in url:
                return raw_games
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_gamma_sports_alt_trees_and_combat(now_ts)

        ids = [e["id"] for e in snap["alt_trees"]]
        self.assertEqual(ids, ["ev_8", "ev_9"])

    def test_t5f_weekly_worldwide_quake_lock_fires_and_ignores_local(self) -> None:
        now_ts = bsa.parse_iso_ts("2026-12-04T03:00:00Z")
        end_iso = "2026-12-06T23:59:00Z"
        quake_evs = [
            {
                "id": "1469934",
                "title": "How many 5.5 or above earthquakes worldwide November 30 - December 6?",
                "endDate": end_iso,
                "markets": [{
                    "id": "7402461",
                    "question": "Will there be ≤6 earthquakes of 5.5 or above magnitude worldwide?",
                    "clobTokenIds": json.dumps(["yt_q6", "nt_q6"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "volumeNum": 8500.0,
                    "feesEnabled": False,
                }],
            },
            {
                "id": "339789",
                "title": "Magnitude 6.5+ earthquake in LA before 2027?",
                "endDate": end_iso,
                "markets": [{
                    "id": "1845358",
                    "question": "Magnitude 6.5+ earthquake in LA before 2027?",
                    "clobTokenIds": json.dumps(["yt_la", "nt_la"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "volumeNum": 9000.0,
                    "feesEnabled": False,
                }],
            },
        ]
        # 8 real M5.5+ quakes already occurred since Nov 30 -> `≤6` is deterministically NO (`p_no = 0.995`)!
        t_base = bsa.parse_iso_ts("2026-12-01T12:00:00Z")
        usgs = [(t_base + i * 3600.0, 5.7) for i in range(8)]
        books = {
            "yt_q6": _mk_book("yt_q6", 0.08, 0.10, ts=now_ts),
            "nt_q6": _mk_book("nt_q6", 0.89, 0.91, ts=now_ts),
            "yt_la": _mk_book("yt_la", 0.08, 0.10, ts=now_ts),
            "nt_la": _mk_book("nt_la", 0.89, 0.91, ts=now_ts),
        }
        self.arena.run_cycle_with_data(
            now_ts=now_ts,
            top_events=[],
            newest_markets=[],
            disputed_markets=[],
            books=books,
            deribit_snap={},
            espn_games=[],
            xtracker_windows=[],
            hrrr_max_c={},
            reward_pools={},
            clob_delays={},
            usgs_quakes=usgs,
            earthquake_events=quake_evs,
        )
        open_5f = self.arena.state["tracks"]["T5F_MULTI_VERTICAL_ACCUMULATORS"]["open_positions"]
        self.assertIn("5F_7402461_NO", open_5f)
        self.assertNotIn("5F_1845358_YES", open_5f)
        self.assertNotIn("5F_1845358_NO", open_5f)

    def test_t5a_resolves_smart_money_markets_outside_top_events(self) -> None:
        now_ts = 1796350000.0
        cid = "0x575d41dd1659790a3d92bcd3c078d5d6a9f0f5d16c9a828e600cc85d1d08ea37"
        sm_mkt = {
            "id": "m_sm_1",
            "conditionId": cid,
            "question": "Will X happen before Dec 15?",
            "endDate": "2026-12-15T23:59:00Z",
            "clobTokenIds": json.dumps(["yt_sm", "nt_sm"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 15000.0,
            "feesEnabled": False,
        }
        books = {
            "yt_sm": _mk_book("yt_sm", 0.44, 0.46, ts=now_ts),
            "nt_sm": _mk_book("nt_sm", 0.54, 0.56, ts=now_ts),
        }
        cohorts = {
            cid: {
                "condition_id": cid,
                "side": "YES",
                "n_specialists": 3,
                "cohort_notional_usd": 4500.0,
                "cohort_avg_entry_px": 0.45,
                "cohort_avg_roi": 0.35,
                "category": "politics",
            }
        }
        self.arena.run_cycle_with_data(
            now_ts=now_ts,
            top_events=[],
            newest_markets=[],
            disputed_markets=[],
            books=books,
            deribit_snap={},
            espn_games=[],
            xtracker_windows=[],
            hrrr_max_c={},
            reward_pools={},
            clob_delays={},
            smart_money_cohorts=cohorts,
            smart_money_markets=[sm_mkt],
        )
        t5a_diag = self.arena._cycle_track_diag["T5A"]
        self.assertNotIn("not_in_meta", t5a_diag)
        self.assertNotIn("no_book", t5a_diag)
        self.assertTrue("passed" in t5a_diag or "chase_or_edge" in t5a_diag)


if __name__ == "__main__":
    unittest.main()
