#!/usr/bin/env python3
"""PCL-088: T7C US 1H city/nickname matching, EU soccer TOTAL backfill, prop book budget, and T2C/T2E fair-prob parity tests."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import py_compile
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    evaluate_t2c_deribit_iv_crypto_no,
    evaluate_t2e_equity_commodity_iv_no,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402


def _mk_book(tok: str, bid: float, ask: float, now_ts: float, sz: float = 250.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)], ts=now_ts)


class TestPcl088T7cAndT2Parity(unittest.TestCase):
    def test_01_t7c_us_1h_city_vs_nickname_matching_and_cross_sport_disambiguation(self) -> None:
        now_ts = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc).timestamp()
        gs_iso = "2026-12-08T01:00:00Z"  # 20:00 US/Eastern on 2026-12-07
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._cycle_track_diag = {"T7C": {}}
            arena._cycle_meta_by_mid = {}

            alt_trees = [
                {
                    "id": "ev_nba_chi_bkn",
                    "league": "NBA",
                    "title": "Nets vs. Bulls",
                    "t7b_submarkets": [
                        {
                            "id": "m_1h_sp",
                            "sportsMarketType": "first_half_spreads",
                            "question": "1H Spread: Bulls (-1.5)",
                            "outcomes": '["Bulls", "Nets"]',
                            "clobTokenIds": '["YT_SP", "NT_SP"]',
                            "gameStartTime": gs_iso,
                            "volumeNum": 15000.0,
                            "feesEnabled": True,
                            "feeType": "sports_fees_v2",
                        },
                        {
                            "id": "m_1h_tot",
                            "sportsMarketType": "first_half_totals",
                            "question": "Nets vs. Bulls: 1H O/U 116.5",
                            "outcomes": '["Over", "Under"]',
                            "clobTokenIds": '["YT_TOT", "NT_TOT"]',
                            "gameStartTime": gs_iso,
                            "volumeNum": 15000.0,
                            "feesEnabled": True,
                            "feeType": "sports_fees_v2",
                        },
                    ],
                },
                {
                    "id": "ev_nfl_dal_sea",
                    "league": "NFL",
                    "title": "Cowboys vs. Seahawks",
                    "t7b_submarkets": [
                        {
                            "id": "m_1h_nfl_sp",
                            "sportsMarketType": "first_half_spreads",
                            "question": "1H Spread: Seahawks (-3.5)",
                            "outcomes": '["Seahawks", "Cowboys"]',
                            "clobTokenIds": '["YT_NFL", "NT_NFL"]',
                            "gameStartTime": gs_iso,
                            "volumeNum": 20000.0,
                            "feesEnabled": True,
                            "feeType": "sports_fees_v2",
                        }
                    ],
                },
            ]
            books = {
                "YT_SP": _mk_book("YT_SP", 0.51, 0.53, now_ts),
                "NT_SP": _mk_book("NT_SP", 0.47, 0.49, now_ts),
                "YT_TOT": _mk_book("YT_TOT", 0.50, 0.52, now_ts),
                "NT_TOT": _mk_book("NT_TOT", 0.48, 0.50, now_ts),
                "YT_NFL": _mk_book("YT_NFL", 0.53, 0.55, now_ts),
                "NT_NFL": _mk_book("NT_NFL", 0.45, 0.47, now_ts),
            }
            kalshi_t7c_snap = {
                "nba_ext_props": [],
                "eu_soccer": [],
                "us_1h_lines": [
                    {
                        "series": "KXNBA1HSPREAD",
                        "league": "NBA",
                        "kind": "FIRST_HALF_SPREAD",
                        "event_ticker": "KXNBA1HSPREAD-26DEC07BKNCHI",
                        "ticker": "KXNBA1HSPREAD-26DEC07BKNCHI-CHI1",
                        "game_date_ymd": "2026-12-07",
                        "team0": "Chicago",
                        "team1": "Brooklyn",
                        "fav_team": "Chicago",
                        "pm_line": -1.5,
                        "yes_bid": 0.51,
                        "yes_ask": 0.53,
                    },
                    {
                        "series": "KXNBA1HTOTAL",
                        "league": "NBA",
                        "kind": "FIRST_HALF_TOTAL",
                        "event_ticker": "KXNBA1HTOTAL-26DEC07BKNCHI",
                        "ticker": "KXNBA1HTOTAL-26DEC07BKNCHI-116",
                        "game_date_ymd": "2026-12-07",
                        "team0": "Chicago",
                        "team1": "Brooklyn",
                        "ou_line": 116.5,
                        "yes_bid": 0.50,
                        "yes_ask": 0.52,
                    },
                    {
                        "series": "KXNFL1HSPREAD",
                        "league": "NFL",
                        "kind": "FIRST_HALF_SPREAD",
                        "event_ticker": "KXNFL1HSPREAD-26DEC07DALSEA",
                        "ticker": "KXNFL1HSPREAD-26DEC07DALSEA-SEA3",
                        "game_date_ymd": "2026-12-07",
                        "team0": "Dallas",
                        "team1": "Seattle",
                        "fav_team": "Seattle",
                        "pm_line": -3.5,
                        "yes_bid": 0.53,
                        "yes_ask": 0.55,
                    },
                ],
            }
            arena._eval_t7c_kalshi_extended_oracle(
                kalshi_t7c_snap=kalshi_t7c_snap,
                prop_markets=(),
                alt_trees=alt_trees,
                soccer_paired_events=(),
                books=books,
                now_ts=now_ts,
            )
            diag = arena._cycle_track_diag["T7C"]
            self.assertNotIn("us_1h_unmatched", diag)
            self.assertEqual(diag.get("us_1h_no_edge"), 3)

            # Verify cross-sport & multi-team ambiguity safety + ESPN alias fallback
            self.assertNotIn("bears", [a.lower() for a in bsa._expand_kalshi_us_team_aliases("Chicago", league="NBA")])
            self.assertNotIn("bulls", [a.lower() for a in bsa._expand_kalshi_us_team_aliases("Chicago", league="NFL")])
            self.assertEqual(bsa._expand_kalshi_us_team_aliases("New York", league="NFL"), ["New York"])
            self.assertIn("giants", [a.lower() for a in bsa._expand_kalshi_us_team_aliases("New York G", league="NFL")])
            self.assertIn("lakers", [a.lower() for a in bsa._expand_kalshi_us_team_aliases("Los Angeles L", league="NBA")])
            espn_fallback = [{"home_short": "Bulls", "home_aliases": ["Chicago", "Bulls", "CHI"], "away_aliases": ["Brooklyn", "Nets"]}]
            self.assertIn("CHI", bsa._expand_kalshi_us_team_aliases("Chicago", league="UNK", espn_games=espn_fallback))

    def test_02_eu_soccer_total_sibling_spread_team_backfill_and_fail_closed(self) -> None:
        now_ts = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc).timestamp()

        def _fake_http(url: str, timeout: float = 7.0):
            if "series_ticker=KXLALIGASPREAD" in url:
                return {
                    "markets": [
                        {
                            "event_ticker": "KXLALIGASPREAD-26DEC13RMAOSA",
                            "ticker": "KXLALIGASPREAD-26DEC13RMAOSA-RMA1",
                            "title": "Real Madrid wins by more than 1.5 goals?",
                            "yes_sub_title": "Real Madrid wins by more than 1.5 goals",
                            "floor_strike": 1.5,
                            "yes_bid_dollars": "0.45",
                            "yes_ask_dollars": "0.47",
                        },
                        {
                            "event_ticker": "KXLALIGASPREAD-26DEC13RMAOSA",
                            "ticker": "KXLALIGASPREAD-26DEC13RMAOSA-OSA0",
                            "title": "Osasuna wins by more than 0.5 goals?",
                            "yes_sub_title": "Osasuna wins by more than 0.5 goals",
                            "floor_strike": 0.5,
                            "yes_bid_dollars": "0.14",
                            "yes_ask_dollars": "0.16",
                        },
                        {
                            "event_ticker": "KXLALIGASPREAD-26DEC13AMBIG",
                            "ticker": "KXLALIGASPREAD-26DEC13AMBIG-BAR0",
                            "title": "Barcelona wins by more than 0.5 goals?",
                            "yes_sub_title": "Barcelona wins by more than 0.5 goals",
                            "floor_strike": 0.5,
                            "yes_bid_dollars": "0.52",
                            "yes_ask_dollars": "0.54",
                        },
                    ]
                }
            if "series_ticker=KXLALIGATOTAL" in url:
                return {
                    "markets": [
                        {
                            "event_ticker": "KXLALIGATOTAL-26DEC13RMAOSA",
                            "ticker": "KXLALIGATOTAL-26DEC13RMAOSA-3P5",
                            "title": "Will over 3.5 goals be scored?",
                            "yes_sub_title": "Over 3.5 goals scored",
                            "floor_strike": 3.5,
                            "yes_bid_dollars": "0.52",
                            "yes_ask_dollars": "0.54",
                        },
                        {
                            "event_ticker": "KXLALIGATOTAL-26DEC13AMBIG",
                            "ticker": "KXLALIGATOTAL-26DEC13AMBIG-2P5",
                            "title": "Will over 2.5 goals be scored?",
                            "yes_sub_title": "Over 2.5 goals scored",
                            "floor_strike": 2.5,
                            "yes_bid_dollars": "0.48",
                            "yes_ask_dollars": "0.50",
                        },
                    ]
                }
            return {"markets": []}

        with patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_kalshi_t7c_extended_oracle_snapshot(now_ts, kalshi_sports=())

        eu_totals = [r for r in snap["eu_soccer"] if r.get("kind") == "TOTAL"]
        self.assertEqual(len(eu_totals), 1)
        self.assertEqual(eu_totals[0]["event_ticker"], "KXLALIGATOTAL-26DEC13RMAOSA")
        self.assertEqual({eu_totals[0]["team0"], eu_totals[0]["team1"]}, {"Real Madrid", "Osasuna"})

        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._cycle_track_diag = {"T7C": {}}
            arena._cycle_meta_by_mid = {}
            books = {"YT_T": _mk_book("YT_T", 0.52, 0.54, now_ts), "NT_T": _mk_book("NT_T", 0.46, 0.48, now_ts)}
            soccer_paired = [
                {
                    "id": "ev_rma_osa",
                    "home_team": "Real Madrid",
                    "away_team": "Osasuna",
                    "game_start_ts": datetime(2026, 12, 13, 20, 0, 0, tzinfo=timezone.utc).timestamp(),
                    "submarkets": [
                        {
                            "id": "pm_rma_osa_35",
                            "sportsMarketType": "totals",
                            "question": "Real Madrid vs. Osasuna: O/U 3.5",
                            "outcomes": '["Over", "Under"]',
                            "clobTokenIds": '["YT_T", "NT_T"]',
                            "volumeNum": 30000.0,
                            "feesEnabled": True,
                            "feeType": "sports_fees_v2",
                        }
                    ],
                }
            ]
            arena._eval_t7c_kalshi_extended_oracle(
                kalshi_t7c_snap={"nba_ext_props": [], "us_1h_lines": [], "eu_soccer": eu_totals},
                prop_markets=(),
                alt_trees=(),
                soccer_paired_events=soccer_paired,
                books=books,
                now_ts=now_ts,
            )
            self.assertEqual(arena._cycle_track_diag["T7C"].get("eu_soccer_no_edge"), 1)
            self.assertNotIn("eu_soccer_unmatched", arena._cycle_track_diag["T7C"])

    def test_03_interleave_markets_by_type_prevents_pts_prop_starvation(self) -> None:
        now_ts = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc).timestamp()
        gs_iso = "2026-12-08T01:00:00Z"
        pts_mkts = [
            {"id": f"pts_{i}", "sportsMarketType": "points", "clobTokenIds": f'["YP_{i}", "NP_{i}"]'}
            for i in range(60)
        ]
        reb_mkts = [
            {
                "id": f"reb_{i}",
                "sportsMarketType": "rebounds",
                "question": f"Player {i}: Rebounds O/U 8.5",
                "outcomes": '["Over", "Under"]',
                "clobTokenIds": f'["YR_{i}", "NR_{i}"]',
                "gameStartTime": gs_iso,
                "volumeNum": 5000.0,
            }
            for i in range(10)
        ]
        ast_mkts = [
            {
                "id": f"ast_{i}",
                "sportsMarketType": "assists",
                "question": f"Guard {i}: Assists O/U 5.5",
                "outcomes": '["Over", "Under"]',
                "clobTokenIds": f'["YA_{i}", "NA_{i}"]',
                "gameStartTime": gs_iso,
                "volumeNum": 5000.0,
            }
            for i in range(6)
        ]
        thr_mkts = [
            {
                "id": f"thr_{i}",
                "sportsMarketType": "threes",
                "question": f"Shooter {i}: 3-Pointers O/U 3.5",
                "outcomes": '["Over", "Under"]',
                "clobTokenIds": f'["Y3_{i}", "N3_{i}"]',
                "gameStartTime": gs_iso,
                "volumeNum": 5000.0,
            }
            for i in range(4)
        ]
        all_props = pts_mkts + reb_mkts + ast_mkts + thr_mkts
        interleaved = bsa._interleave_markets_by_type(all_props)[:90]
        by_type = {}
        for m in interleaved:
            t = m["sportsMarketType"]
            by_type[t] = by_type.get(t, 0) + 1
        self.assertEqual(by_type["rebounds"], 10)
        self.assertEqual(by_type["assists"], 6)
        self.assertEqual(by_type["threes"], 4)
        self.assertGreaterEqual(by_type["points"], 50)

        # Feed the first reb market's book and verify T7C props matches cleanly
        books = {"YR_0": _mk_book("YR_0", 0.50, 0.52, now_ts), "NR_0": _mk_book("NR_0", 0.48, 0.50, now_ts)}
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._cycle_track_diag = {"T7C": {}}
            arena._cycle_meta_by_mid = {}
            arena._eval_t7c_kalshi_extended_oracle(
                kalshi_t7c_snap={
                    "nba_ext_props": [{
                        "series": "KXNBAREB",
                        "league": "NBA",
                        "stat_type": "REB",
                        "ticker": "KXNBAREB-26DEC07AAA-P0-9",
                        "event_ticker": "KXNBAREB-26DEC07AAA",
                        "game_date_ymd": "2026-12-07",
                        "player_norm": "player 0",
                        "ou_line": 8.5,
                        "yes_bid": 0.50,
                        "yes_ask": 0.52,
                    }],
                    "us_1h_lines": [],
                    "eu_soccer": [],
                },
                prop_markets=interleaved,
                alt_trees=(),
                soccer_paired_events=(),
                books=books,
                now_ts=now_ts,
            )
            self.assertEqual(arena._cycle_track_diag["T7C"].get("props_no_edge"), 1)
            self.assertNotIn("props_unmatched", arena._cycle_track_diag["T7C"])

    def test_04_t2c_and_t2e_continuous_fair_prob_parity_when_no_signal_fires(self) -> None:
        now_ts = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc).timestamp()
        end_iso = "2026-12-09T15:00:00Z"
        tte_d = (bsa.parse_iso_ts(end_iso) - now_ts) / 86400.0
        deribit_snap = {"ETH": {"spot": 3100.0, "atm_iv": 0.72, "options": [(tte_d, 3500.0, 0.72)]}}
        eq_snap = {"NVDA": {"spot": 140.0, "vol_annual": 0.55}}

        m_2c = {
            "id": "M_2C_HIGH_ASK",
            "question": "Will Ethereum close above $3,500 on December 9?",
            "clobTokenIds": '["Y2C", "N2C"]',
            "outcomes": '["Yes", "No"]',
            "endDate": end_iso,
            "volumeNum": 50000.0,
            "feesEnabled": False,
            "feeType": "zero",
        }
        m_2e = {
            "id": "M_2E_HIGH_ASK",
            "question": "Will NVDA close above $150 on December 9?",
            "clobTokenIds": '["Y2E", "N2E"]',
            "outcomes": '["Yes", "No"]',
            "endDate": end_iso,
            "volumeNum": 5000.0,
            "feesEnabled": False,
            "feeType": "zero",
        }
        # Best NO ask = 0.98 > 0.965 -> strategies return None, yet fair probs must still be persisted!
        books = {
            "Y2C": _mk_book("Y2C", 0.02, 0.03, now_ts),
            "N2C": _mk_book("N2C", 0.97, 0.98, now_ts),
            "Y2E": _mk_book("Y2E", 0.02, 0.03, now_ts),
            "N2E": _mk_book("N2E", 0.97, 0.98, now_ts),
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._cycle_track_diag = {"T2C": {}, "T2E": {}}
            arena._cycle_meta_by_mid = {}

            arena._eval_t2c_iv_and_t3a_market(
                m_2c, eid="ev_2c", books=books, deribit_snap=deribit_snap, hrrr_max_c={}, now_ts=now_ts
            )
            arena._eval_t2e_equity_market(
                m_2e, eid="ev_2e", books=books, equity_vol_snap=eq_snap, now_ts=now_ts
            )
            arena._persist_live_fair_probs(now_ts)
            fp_doc = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))

            # Verify exact mathematical parity with evaluate_t2c / evaluate_t2e at tradable ask
            c_2c = evaluate_t2c_deribit_iv_crypto_no(
                market_id="M_2C_HIGH_ASK", asset="ETH", question=m_2c["question"],
                spot=3100.0, strike=3500.0, iv_annual=0.72, tte_days=tte_d,
                direction="UP", is_expiry_digital=True,
                no_book=_mk_book("N2C", 0.89, 0.90, now_ts),
                volume_usd=50000.0, fees_enabled=False, fee_type="zero",
                min_edge=0.0,
            )
            tte_d_nvda = bsa._us_equity_effective_calendar_tte_days(now_ts, bsa.parse_iso_ts(end_iso), tte_d)
            c_2e = evaluate_t2e_equity_commodity_iv_no(
                market_id="M_2E_HIGH_ASK", ticker="NVDA", question=m_2e["question"],
                spot=140.0, strike=150.0, vol_annual=0.55, tte_days=tte_d_nvda,
                direction="UP", is_expiry_digital=True,
                no_book=_mk_book("N2E", 0.87, 0.88, now_ts),
                volume_usd=5000.0, fees_enabled=False, fee_type="zero",
                min_edge=0.0,
            )
            self.assertIsNotNone(c_2c)
            self.assertIsNotNone(c_2e)
            self.assertAlmostEqual(fp_doc["markets"]["M_2C_HIGH_ASK"]["p_yes"], 1.0 - c_2c["p_model"], places=5)
            self.assertEqual(fp_doc["markets"]["M_2C_HIGH_ASK"]["track_id"], "T2C_DERIBIT_IV_AND_MACRO_LADDERS")
            self.assertAlmostEqual(fp_doc["markets"]["M_2E_HIGH_ASK"]["p_yes"], 1.0 - c_2e["p_model"], places=5)
            self.assertEqual(fp_doc["markets"]["M_2E_HIGH_ASK"]["track_id"], "T2E_EQUITY_COMMODITY_IV_NO")

    def test_05_pure_lf_compile_and_permission_gate(self) -> None:
        from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE

        rel_self = "tests/test_pcl088_t7c_matching_prop_budget_and_t2_fair_probs.py"
        self.assertIn(rel_self, DEPLOY_MANIFEST)
        self.assertIn(rel_self, LOCAL_DEPLOYED_MODELS_QA_GATE)
        files = [
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            rel_self,
        ]
        for rel in files:
            p = REPO_ROOT / rel
            self.assertEqual(p.read_bytes().count(b"\r\n"), 0, f"CRLF detected in {rel}")
            py_compile.compile(str(p), doraise=True)
        allowed, blocked = PermissionGate().inspect_candidate_diff(files, "")
        self.assertTrue(allowed, msg=f"Blocked paths: {blocked}")
        self.assertEqual(blocked, [])


if __name__ == "__main__":
    unittest.main()
