#!/usr/bin/env python3
"""
PCL-171 — Daily Tournament Master Pass:
  1. `R0_24`/`R0_25` Esports Abbreviation & 1-of-2 Elimination Parser Repair (`18/18` live handicaps).
  2. Dead Zero-Oracle Behavioral Pruning (`PAUSED_PCL171_SHADOW_TRACKS`: `T4I`, `T5J`, `T9L` -> `57` paused / `47` active of `104`).
  3. `T10A` & Arena-Wide Integrity Fixes:
       - Empty-book `BOOK_MID` CLV hallucination guard (`spread <= 0.15`, never overwrite sharp external oracle).
       - Pre-kickoff sports freeze in `_refresh_live_parity_tp_mirror` (`gs_ts - 60s` cancels stale pregame TP).
       - `T10A` Shin-devig parity in `_eval_t10a_pinnacle_multi_sport`.
  4. `T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER`: Strictly shadow-only `0%`-fee Kalshi `/events` Macro & Politics
     maker track (`FED`, `CPI_MOM`/`CPI_YOY`/`CPI_CORE` exact CDF->PMF diffing + dominance tail bound,
     `GDP`/`U3`/`PAYROLLS`/`JOBLESS`/`RECESSION`, and `<=150d` `FRENCH_PRES`).
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    TRACK_ORACLE_FAMILY,
    derive_kalshi_cpi_pmf_bounds,
    devig_shin_probabilities,
    evaluate_t16a_kalshi_macro_politics_sharp_maker,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
import src.polymarket_research.r0_shadow_tournament_models as r0m  # noqa: E402
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

TEST_REL = "tests/test_pcl171_tournament_master_t16a_r024_clv_and_pruning.py"
T16A_TID = "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER"


def _bk(tid: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    b = round(max(0.001, min(0.994, bid)), 4)
    a = round(max(b + 0.001, min(0.999, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)],
        asks=[(a, sz), (round(min(0.999, a + 0.01), 4), sz)],
        ts=ts,
    )


class TestPCL171TournamentMasterT16AR024ClvAndPruning(unittest.TestCase):
    def test_01_registry_slot_budget_and_shadow_only(self) -> None:
        self.assertEqual(len(TRACK_IDS), 104)
        self.assertEqual(len(set(TRACK_IDS)), 104)
        self.assertEqual(len(ebg.TRACK_SPECS), 104)
        self.assertIn(T16A_TID, TRACK_IDS)
        self.assertEqual(TRACK_ORACLE_FAMILY.get(T16A_TID), "KALSHI_BOOK")
        self.assertIn(T16A_TID, ebg.TRACK_SPECS)
        self.assertIn(T16A_TID, ebg.TRACK_INTRODUCED_UTC)
        self.assertNotIn(T16A_TID, BARBELL_LIVE_ELIGIBLE_SPECS)
        self.assertNotIn(T16A_TID, bsa.PAUSED_LIVE_SHADOW_TRACKS)

        expected_pruned = {
            "T4I_CLOSING_HOUR_DRIFT",
            "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
            "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
        }
        self.assertEqual(bsa.PAUSED_PCL171_SHADOW_TRACKS, expected_pruned)
        for tid in expected_pruned:
            self.assertIn(tid, TRACK_IDS, "Pruned tracks MUST remain in TRACK_IDS for honest DSR n_trials!")
            self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)

        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 72)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 32)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        self.assertNotIn(T16A_TID, live_grad)

        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertTrue(arena._needs_macro_fed_events_feed())
            self.assertFalse(arena._needs_movie_events_feed())

        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_r0_24_25_esports_abbrev_and_elimination_parser(self) -> None:
        # Consonant/alnum subsequence tags observed live on Polymarket Gamma
        for abbr, full in (
            ("MZP", "Metizport"),
            ("BMB", "BASEMENT BOYS"),
            ("MGC", "magic"),
            ("KSM", "KUUSAMO.gg"),
            ("PckCp", "PuckChamp"),
            ("LVLUP", "Level UP"),
            ("4P", "4Pirates"),
        ):
            self.assertTrue(r0m._esports_abbrev_matches_team(abbr, full), f"{abbr} should match {full}")
        # Fail-closed guard: unrelated tags must NOT match
        self.assertFalse(r0m._esports_abbrev_matches_team("MZP", "Fire Flux Esports"))
        self.assertFalse(r0m._esports_abbrev_matches_team("TS.A", "MODUS"))

        # End-to-end R0_24 box with `"Game Handicap: TS.A (-1.5) vs MODUS (+1.5)"` (`outs = ["Spirit Academy", "MODUS"]`)
        now_ts = 1_800_000_000.0
        ev = {
            "id": "1555916",
            "title": "Dota 2: Spirit Academy vs MODUS (BO3) - CIS Battle",
            "startTime": "2027-01-15T12:00:00Z",
            "markets": [
                {
                    "id": "m_ml",
                    "conditionId": "0xml",
                    "question": "Dota 2: Spirit Academy vs MODUS (BO3)",
                    "outcomes": '["Spirit Academy", "MODUS"]',
                    "clobTokenIds": '["tok_ml_y", "tok_ml_n"]',
                    "sportsMarketType": "moneyline",
                    "gameStartTime": "2027-01-15T12:00:00Z",
                    "endDate": "2027-01-15T16:00:00Z",
                    "feesEnabled": False,
                    "active": True,
                    "closed": False,
                    "acceptingOrders": True,
                },
                {
                    "id": "m_hc",
                    "conditionId": "0xhc",
                    "question": "Game Handicap: TS.A (-1.5) vs MODUS (+1.5)",
                    "outcomes": '["Spirit Academy", "MODUS"]',
                    "clobTokenIds": '["tok_hc_y", "tok_hc_n"]',
                    "sportsMarketType": "map_handicap",
                    "gameStartTime": "2027-01-15T12:00:00Z",
                    "endDate": "2027-01-15T16:00:00Z",
                    "feesEnabled": False,
                    "active": True,
                    "closed": False,
                    "acceptingOrders": True,
                },
            ],
        }
        # YES(Spirit ML) @ 0.62 + NO(TS.A -1.5) @ 0.34 = 0.96 <= 0.992 -> R0_24 box must emit!
        books = {
            "tok_ml_y": _bk("tok_ml_y", 0.60, 0.62, ts=now_ts),
            "tok_ml_n": _bk("tok_ml_n", 0.38, 0.40, ts=now_ts),
            "tok_hc_y": _bk("tok_hc_y", 0.64, 0.66, ts=now_ts),
            "tok_hc_n": _bk("tok_hc_n", 0.32, 0.34, ts=now_ts),
        }
        out = r0m.evaluate_r0_esports_boxes(
            [ev],
            books,
            now_ts=now_ts,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        c24 = out.get("R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE") or []
        self.assertEqual(len(c24), 1)
        self.assertEqual(c24[0]["sub_engine"], "ESPORTS_MATCH_DOM_HANDICAP_BOX")

    def test_03_clv_empty_book_guard_mirror_prekickoff_freeze_and_t10a_shin_parity(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tr = arena.state["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]

            # (a) Reproduces T10A #11 (La Paz 2): empty `$0.02/$0.99` book (`mid=0.505`) MUST NOT fabricate +2950 bps CLV
            tr["open_positions"]["10A_EMPTY"] = {
                "market_id": "7785038",
                "cluster_id": "PIN:TENNIS:2026-12-13:1552413",
                "side": "YES",
                "token_id": "TOK_EMPTY",
                "entry_px": 0.21,
                "entry_px_15x": 0.214,
                "shares": 40.0,
                "notional_usd": 8.40,
                "p_model": 0.23656,
                "opened_ts": now_ts - 600.0,
                "game_start_ts": now_ts + 1800.0,
                "end_ts": now_ts + 86400.0,
            }
            # (b) Existing sharp PINNACLE_BOOK CLV MUST NOT be overwritten by BOOK_MID fallback
            tr["open_positions"]["10A_SHARP"] = {
                "market_id": "7785039",
                "cluster_id": "PIN:TENNIS:2026-12-13:1552414",
                "side": "YES",
                "token_id": "TOK_TIGHT",
                "entry_px": 0.45,
                "entry_px_15x": 0.454,
                "shares": 20.0,
                "notional_usd": 9.00,
                "p_model": 0.49,
                "opened_ts": now_ts - 600.0,
                "game_start_ts": now_ts + 1800.0,
                "end_ts": now_ts + 86400.0,
                "clv_close_source": "PINNACLE_BOOK",
                "clv_close_p_side": 0.48,
                "clv_bps_live": 300.0,
            }
            # (c) In-play sports position (past game_start_ts - 60s): mirror TP MUST freeze & drop resting quote!
            tr["open_positions"]["10A_INPLAY"] = {
                "market_id": "7720313",
                "cluster_id": "PIN:CRICKET:2026-12-13:1538714",
                "side": "YES",
                "token_id": "TOK_INPLAY",
                "entry_px": 0.78,
                "entry_px_15x": 0.784,
                "shares": 25.0,
                "notional_usd": 19.50,
                "p_model": 0.806,
                "opened_ts": now_ts - 3600.0,
                "game_start_ts": now_ts - 300.0,  # Already in-play!
                "end_ts": now_ts + 86400.0,
                "_mirror_exit_quote": {"sell_px": 0.84, "reason": "FAIR_OVERSHOOT_LOCK", "order_ts": now_ts - 120.0},
            }

            books = {
                "TOK_EMPTY": _bk("TOK_EMPTY", 0.02, 0.99, ts=now_ts),
                "TOK_TIGHT": _bk("TOK_TIGHT", 0.54, 0.56, ts=now_ts),
                "TOK_INPLAY": _bk("TOK_INPLAY", 0.86, 0.88, ts=now_ts),
            }
            arena._refresh_open_positions_clv(books=books, now_ts=now_ts)

            self.assertIsNone(tr["open_positions"]["10A_EMPTY"].get("clv_bps_live"))
            self.assertEqual(tr["open_positions"]["10A_SHARP"]["clv_close_source"], "PINNACLE_BOOK")
            self.assertEqual(tr["open_positions"]["10A_SHARP"]["clv_bps_live"], 300.0)
            self.assertNotIn("_mirror_exit_quote", tr["open_positions"]["10A_INPLAY"])
            self.assertFalse(bool(tr["open_positions"]["10A_INPLAY"].get("mirror_exit_filled")))
            self.assertEqual(len(tr.get("live_parity_mirror_closed") or []), 0)

            # (d) T10A Shin devig parity in `_eval_t10a_pinnacle_multi_sport`
            oy, on = -400.0, 280.0
            py_r = bsa.american_odds_to_implied_prob(oy)
            pn_r = bsa.american_odds_to_implied_prob(on)
            assert py_r is not None and pn_r is not None
            expected_shin = devig_shin_probabilities((py_r, pn_r), max_overround=0.09)[0]
            ev_pin = {
                "id": "99001",
                "title": "NHL: Bruins vs Sabres",
                "markets": [{
                    "id": "m_shin",
                    "question": "Bruins vs. Sabres",
                    "outcomes": '["Bruins", "Sabres"]',
                    "clobTokenIds": '["tok_sy", "tok_sn"]',
                    "sportsMarketType": "moneyline",
                    "feesEnabled": False,
                    "endDate": "2027-01-16T00:00:00Z",
                }],
            }
            pin_snap = {
                "HOCKEY": [{
                    "kind": "MONEYLINE",
                    "matchup_id": "pm1",
                    "league": "NHL",
                    "home": "Boston Bruins",
                    "away": "Buffalo Sabres",
                    "odds_home": oy,
                    "odds_away": on,
                    "limit_usd": 5000.0,
                    "start_ts": now_ts + 7200.0,
                    "date_ymd": "2027-01-15",
                }]
            }
            arena._eval_t10a_pinnacle_multi_sport(
                pinnacle_snap=pin_snap,
                events=[ev_pin],
                books={"tok_sy": _bk("tok_sy", 0.72, 0.74, ts=now_ts), "tok_sn": _bk("tok_sn", 0.26, 0.28, ts=now_ts)},
                now_ts=now_ts,
            )
            self.assertIn("m_shin", arena._pinnacle_fair_prob_map)
            self.assertAlmostEqual(arena._pinnacle_fair_prob_map["m_shin"][0], expected_shin, places=4)

    def test_04_t16a_cpi_pmf_bounds_and_evaluator_guards(self) -> None:
        # Real Dec 2026 Core CPI Kalshi survival ladder S(k) = P(X > k)
        core_ladder = {
            0.0: (0.92, 0.93),
            0.1: (0.62, 0.63),
            0.2: (0.15, 0.16),
            0.3: (0.03, 0.04),
        }
        b_lo = derive_kalshi_cpi_pmf_bounds(bucket_kind="LOWER_TAIL", strike_pct=0.0, ladder_quotes=core_ladder)
        self.assertIsNotNone(b_lo)
        self.assertAlmostEqual(b_lo[0], 0.07, places=4)
        self.assertAlmostEqual(b_lo[1], 0.08, places=4)

        b_01 = derive_kalshi_cpi_pmf_bounds(bucket_kind="EXACT", strike_pct=0.1, ladder_quotes=core_ladder)
        self.assertIsNotNone(b_01)
        self.assertAlmostEqual(b_01[0], 0.29, places=4)
        self.assertAlmostEqual(b_01[1], 0.31, places=4)
        self.assertEqual(b_01[2], "CPI_PMF_DIFF")

        b_04_dom = derive_kalshi_cpi_pmf_bounds(bucket_kind="EXACT", strike_pct=0.4, ladder_quotes=core_ladder)
        self.assertIsNotNone(b_04_dom)
        self.assertEqual(b_04_dom[2], "CPI_UPPER_DOM_BOUND")
        self.assertAlmostEqual(b_04_dom[1], 0.04, places=4)

        # Inverted survival curve must fail closed
        bad_ladder = {0.0: (0.30, 0.31), 0.1: (0.60, 0.62)}
        self.assertIsNone(derive_kalshi_cpi_pmf_bounds(bucket_kind="EXACT", strike_pct=0.1, ladder_quotes=bad_ladder))

        # Evaluator enforces <= 150d TTE, D-001 dispute block, and strictly 0%-fee POST_ONLY_MAKER
        yb = _bk("YT", 0.07, 0.12)
        nb = _bk("NT", 0.88, 0.93)
        self.assertIsNone(
            evaluate_t16a_kalshi_macro_politics_sharp_maker(
                sub_domain="FRENCH_PRES", series_tag="KXFRENCHPRES", event_code="28US",
                event_id="E1", market_id="M1", question="2028 Election?", kalshi_ticker="KX-1",
                p_yes_lo=0.11, p_yes_hi=0.13, yes_book=yb, no_book=nb,
                tte_days=700.0, fees_enabled=True, fee_type="politics_elections_fees",
            )
        )
        self.assertIsNone(
            evaluate_t16a_kalshi_macro_politics_sharp_maker(
                sub_domain="CPI_MOM", series_tag="KXCPI", event_code="26DEC",
                event_id="E1", market_id="M1", question="Dec CPI -0.2%?", kalshi_ticker="KXCPI-26DEC",
                p_yes_lo=0.11, p_yes_hi=0.13, yes_book=yb, no_book=nb,
                tte_days=30.0, fees_enabled=True, fee_type="economics_fees", uma_status="disputed",
            )
        )
        cand = evaluate_t16a_kalshi_macro_politics_sharp_maker(
            sub_domain="CPI_MOM", series_tag="KXCPI", event_code="26DEC",
            event_id="E1", market_id="M1", question="Will December 2026 CPI MoM be -0.2%?",
            kalshi_ticker="KXCPI-26DEC", p_yes_lo=0.11, p_yes_hi=0.13,
            yes_book=yb, no_book=nb, tte_days=30.0, fees_enabled=True, fee_type="economics_fees",
            pricing_method="CPI_PMF_DIFF",
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["track"], T16A_TID)
        self.assertEqual(cand["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(cand["side"], "YES")
        self.assertEqual(cand["cluster_id"], "KMAC:CPI_MOM:26DEC")
        self.assertEqual(cand["sub_engine"], "KMAC_CPI_MOM_MAKER")

    def test_05_t16a_arena_e2e_shadow_only_fifo_fill_and_steam_cancel(self) -> None:
        now_ts = 1_797_252_000.0  # 2026-12-14 UTC
        kmp_snap = {
            "FED": [{
                "series": "KXFEDDECISION", "domain": "FED", "event_ticker": "KXFEDDECISION-27JAN",
                "ticker": "KXFEDDECISION-27JAN-H25", "fed_bucket": "hike_25",
                "yes_bid": 0.72, "yes_ask": 0.73, "close_ts": now_ts + 44 * 86400.0,
            }],
            "CPI_MOM": [
                {"series": "KXCPI", "domain": "CPI_MOM", "event_ticker": "KXCPI-26DEC", "ticker": "KXCPI-26DEC-T-0.3",
                 "strike_type": "greater", "floor_strike": -0.3, "yes_bid": 0.97, "yes_ask": 0.98},
                {"series": "KXCPI", "domain": "CPI_MOM", "event_ticker": "KXCPI-26DEC", "ticker": "KXCPI-26DEC-T-0.2",
                 "strike_type": "greater", "floor_strike": -0.2, "yes_bid": 0.85, "yes_ask": 0.86},
            ],
            "FRENCH_PRES": [{
                "series": "KXFRENCHPRES", "domain": "FRENCH_PRES", "event_ticker": "KXFRENCHPRES-27",
                "ticker": "KXFRENCHPRES-27-MLEP", "sub_title": "Marine Le Pen",
                "yes_bid": 0.47, "yes_ask": 0.48, "close_ts": now_ts + 125 * 86400.0,
            }],
        }
        events = [
            {
                "id": "770451", "title": "Fed Decision in January?", "endDate": "2027-01-28T04:59:00Z",
                "markets": [{
                    "id": "m_fed", "groupItemTitle": "25 bps increase",
                    "question": "Will the Fed increase interest rates by 25 bps after the January 2027 meeting?",
                    "clobTokenIds": '["fy", "fn"]', "endDate": "2027-01-28T04:59:00Z",
                    "feesEnabled": True, "feeType": "economics_fees",
                }],
            },
            {
                "id": "1540480", "title": "December Inflation US - Monthly", "endDate": "2027-01-13T03:59:00Z",
                "markets": [{
                    "id": "m_cpi", "groupItemTitle": "-0.2%",
                    "question": "Will December 2026 CPI MoM be -0.2% (negative)?",
                    "clobTokenIds": '["cy", "cn"]', "endDate": "2027-01-13T03:59:00Z",
                    "feesEnabled": True, "feeType": "economics_fees",
                }],
            },
            # Foreign inflation must be rejected!
            {
                "id": "1412581", "title": "December Inflation Canada - Monthly", "endDate": "2027-01-13T03:59:00Z",
                "markets": [{
                    "id": "m_can", "groupItemTitle": "-0.2%",
                    "question": "Will Canada's monthly inflation be -0.2% in December?",
                    "clobTokenIds": '["cany", "cann"]', "endDate": "2027-01-13T03:59:00Z",
                    "feesEnabled": True, "feeType": "economics_fees",
                }],
            },
            # French Presidential winner matches; First Round must be rejected!
            {
                "id": "79987", "title": "Next French Presidential Election", "endDate": "2027-04-19T03:59:00Z",
                "markets": [{
                    "id": "m_fr", "groupItemTitle": "Marine Le Pen",
                    "question": "Will Marine Le Pen win the 2027 French presidential election?",
                    "clobTokenIds": '["fry", "frn"]', "endDate": "2027-04-19T03:59:00Z",
                    "feesEnabled": True, "feeType": "politics_elections_fees",
                }],
            },
            {
                "id": "1178436", "title": "French Presidential Election First Round Winner", "endDate": "2027-04-18T03:59:00Z",
                "markets": [{
                    "id": "m_fr1", "groupItemTitle": "Marine Le Pen",
                    "question": "Will Marine Le Pen win the first round of the 2027 French presidential election?",
                    "clobTokenIds": '["fr1y", "fr1n"]', "endDate": "2027-04-18T03:59:00Z",
                    "feesEnabled": True, "feeType": "politics_elections_fees",
                }],
            },
        ]
        books = {
            "fy": _bk("fy", 0.77, 0.79, ts=now_ts), "fn": _bk("fn", 0.21, 0.23, ts=now_ts),
            "cy": _bk("cy", 0.06, 0.11, ts=now_ts), "cn": _bk("cn", 0.89, 0.94, ts=now_ts),
            "cany": _bk("cany", 0.06, 0.11, ts=now_ts), "cann": _bk("cann", 0.89, 0.94, ts=now_ts),
            "fry": _bk("fry", 0.40, 0.45, ts=now_ts), "frn": _bk("frn", 0.55, 0.60, ts=now_ts),
            "fr1y": _bk("fr1y", 0.40, 0.45, ts=now_ts), "fr1n": _bk("fr1n", 0.55, 0.60, ts=now_ts),
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            arena._eval_t16a_kalshi_macro_politics(kalshi_macro_pol_snap=kmp_snap, events=events, books=books, now_ts=now_ts)
            tr = arena.state["tracks"][T16A_TID]
            # Matched Fed (NO), CPI_MOM (YES), French Pres (YES); rejected Canada & French First Round; 0 live signals
            self.assertIn("16A_MK_m_fed_NO", tr["resting_quotes"])
            self.assertIn("16A_MK_m_cpi_YES", tr["resting_quotes"])
            self.assertIn("16A_MK_m_fr_YES", tr["resting_quotes"])
            self.assertNotIn("m_can", arena._live_fair_probs_by_track)
            self.assertNotIn("m_fr1", arena._live_fair_probs_by_track)
            sig_path = Path(td) / "live_graduated_signals.jsonl"
            self.assertFalse(sig_path.exists() and sig_path.read_text(encoding="utf-8").strip())

            # Next cycle: m_cpi ask drops to limit (FIFO fill!), while m_fr Kalshi fair drops -> steam cancel!
            arena._kalshi_t16a_fair_prob_map["m_fr"] = (0.41, now_ts + 60.0)
            books_next = dict(books)
            lim_cpi = tr["resting_quotes"]["16A_MK_m_cpi_YES"]["limit_px"]
            books_next["cy"] = _bk("cy", max(0.01, lim_cpi - 0.005), lim_cpi, ts=now_ts + 60.0)
            arena._process_resting_quotes(books_next, now_ts + 60.0)
            self.assertIn("16A_MK_m_cpi_YES", tr["open_positions"])
            self.assertNotIn("16A_MK_m_fr_YES", tr["resting_quotes"])
            self.assertNotIn("16A_MK_m_fr_YES", tr["open_positions"])

    def test_06_lf_ast_uniqueness_ledger_parity_and_permission_gate(self) -> None:
        root_ledger = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ops_ledger = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_ledger, ops_ledger, "POLICY_CHANGE_LEDGER mirror drift detected")
        self.assertNotIn(b"\r\n", root_ledger)

        # AST uniqueness check on strategies file (prevent duplicate def regressions)
        tree = ast.parse((REPO_ROOT / "src" / "directional_alpha" / "barbell_shadow_strategies.py").read_text(encoding="utf-8"))
        top_defs = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
        self.assertEqual(top_defs.count("derive_kalshi_cpi_pmf_bounds"), 1)
        self.assertEqual(top_defs.count("evaluate_t16a_kalshi_macro_politics_sharp_maker"), 1)

        touched = [
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
        ]
        diff_lines = []
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
            diff_lines.append("+" + rel)
        ok, violations = PermissionGate().inspect_candidate_diff(touched, "\n".join(diff_lines))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")


if __name__ == "__main__":
    unittest.main()
