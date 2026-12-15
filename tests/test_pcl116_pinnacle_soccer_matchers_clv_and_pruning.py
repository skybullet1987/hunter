#!/usr/bin/env python3
"""
PCL-116: Dominus Shadow-to-Live Alpha Audit, Fix & Pre-Screened Expansion Test Suite
====================================================================================
Covers all 4 Owner-approved PCL-116 buckets:
  A. Existing high-potential track matchers & plumbing (`0` live numerical config edits):
     - Unicode `NFKD` ASCII de-accenting across `deaccent_ascii_text`, `normalize_team_label`,
       `_norm_w9_entity`, and `tennis_player_name_matches`.
     - `T10A` residual de-vig standard-error (`hw = 0.002/0.004`) removing double vig subtraction
       + `sportsMarketType` spread/total sign-aware matching + Women's/Youth squad tier guard.
     - `T10C` `"interest-rates"` & `"central-banks"` niche Gamma hydration + SNB support.
     - `T11G` `_us_wx_active` hydration + `"between K-(K+1)°F"` (`K >= k_ge`) `NO`-only dominance.
     - `_post_maker_shadow_quote` UTC-day deduped `signals_seen` (without fill double-counting).
     - `"T4G_ESPORTS_MAP_WINNER"` in `PAUSED_LIVE_SHADOW_SUBENGINES`.
     - `R0` maker `volume24hr < $100` dead-book skip + 2-strike `6h` `TAPE_ZERO_VOL` cooldown.
  B. Shadow-vs-live parity telemetry:
     - Pre-kickoff (`game_start_ts - 60s`) & pre-expiry (`end_ts - 900s`) `CLV` freeze + `markout_1h_bps`.
     - Subsequent-cycle-only L2 bid-cross `live_parity_mirror` (`EARLY_TP_MAKER` / `NEG_EV_SALVAGE_*`)
       preserving canonical hold-to-settlement `closed_trades` (`0` Goodharting).
  C. Fleet hygiene (`PAUSED_PCL116_SHADOW_TRACKS`: 18 tracks paused -> `40` active / `53` paused / `93` total,
     preserving `DSR` `n_trials = 93` + orphan HTTP feed gating).
  D. New pre-screened shadow track `T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER` (`?withSpecials=false` +
     `?primaryOnly=true`, 3-way Power de-vig + strict `.5`-hook totals/spreads + knockout/push vetoes).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, List, Tuple
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import evaluate_barbell_graduation as ebg  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    TRACK_ORACLE_FAMILY,
    deaccent_ascii_text,
    evaluate_shadow_live_parity_tp_trigger,
    evaluate_t10a_pinnacle_multi_sport_sharp_maker,
    evaluate_t10b_pinnacle_soccer_3way_and_total_maker,
    tennis_player_name_matches,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    resolve_non_r0_macro_factor_direction,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

T10B_TID = "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER"


def _bk(token_id: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=token_id,
        bids=[(round(bid, 4), sz)],
        asks=[(round(ask, 4), sz)],
        ts=ts,
    )


def _pair_books(yt: str, nt: str, y_bid: float, y_ask: float, sz: float = 400.0, ts: float = 1_800_000_000.0) -> Tuple[L2BookSnapshot, L2BookSnapshot]:
    return (
        _bk(yt, y_bid, y_ask, sz=sz, ts=ts),
        _bk(nt, round(1.0 - y_ask, 4), round(1.0 - y_bid, 4), sz=sz, ts=ts),
    )


class TestPCL116PinnacleSoccerMatchersCLVAndPruning(unittest.TestCase):
    def test_01_six_file_registry_lockstep_and_shadow_only_isolation(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(set(TRACK_IDS)), 111)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        self.assertEqual(len(ebg.TRACK_SPECS), 111)
        self.assertIn(T10B_TID, TRACK_IDS)
        self.assertEqual(BARBELL_TRACK_TO_LIVE_SLEEVE[T10B_TID], "BARBELL_T10B_PINNACLE_SOCCER")
        self.assertIn("BARBELL_T10B_PINNACLE_SOCCER", GRADUATED_BARBELL_SLEEVES)
        self.assertNotIn("BARBELL_T10B_PINNACLE_SOCCER", PURE_R0_CORE_SLEEVES)
        self.assertIn(T10B_TID, BARBELL_LIVE_ELIGIBLE_SPECS)
        self.assertIn(T10B_TID, ebg.TRACK_SPECS)
        self.assertIn(T10B_TID, ebg.TRACK_INTRODUCED_UTC)
        self.assertEqual(TRACK_ORACLE_FAMILY.get(T10B_TID), "PINNACLE_BOOK")
        self.assertNotIn(T10B_TID, bsa.PAUSED_LIVE_SHADOW_TRACKS)  # Repaired & unpaused in PCL-158 shadow re-trial

        # Strictly shadow-only in live config (`0` edits to config/polymarket_strategy_and_risk.json)
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        self.assertNotIn(T10B_TID, live_grad)

        # Macro-factor router routes T10B to SPORTS:SOCCER (never misclassified as WEATHER ICAO like Kairat/Kiel)
        fac, d_side = resolve_non_r0_macro_factor_direction({
            "track_id": T10B_TID,
            "sleeve": "BARBELL_T10B_PINNACLE_SOCCER",
            "event_id": "soc_99",
            "cluster_id": "PIN_SOC:2026-12-10:soc_99",
            "factor_key": "PIN_SOCCER:soc_99",
            "question": "Will FC Kairat win on 2026-12-10?",
            "side": "YES",
        })
        self.assertEqual(fac, "SPORTS:SOCCER:SOC_99")
        self.assertEqual(d_side, "YES")

        suite_rel = "tests/test_pcl116_pinnacle_soccer_matchers_clv_and_pruning.py"
        self.assertIn(suite_rel, DEPLOY_MANIFEST)
        self.assertIn(suite_rel, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_18_track_pruning_honest_dsr_and_t4g_subengine_parity(self) -> None:
        self.assertEqual(len(bsa.PAUSED_ZERO_SIGNAL_R0_TRACKS), 16)
        self.assertEqual(len(bsa.PAUSED_PCL116_SHADOW_TRACKS), 17)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        active_n = len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertEqual(active_n, 30)

        ebg_src = (REPO_ROOT / "scripts" / "evaluate_barbell_graduation.py").read_text(encoding="utf-8")
        for tid in bsa.PAUSED_PCL116_SHADOW_TRACKS:
            self.assertIn(tid, TRACK_IDS, "Pruned tracks MUST remain in TRACK_IDS for honest DSR n_trials!")
            if tid in (
                bsa.REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS
                - bsa.PAUSED_PCL173_SHADOW_TRACKS
                - bsa.PAUSED_PCL178_SHADOW_TRACKS
                - bsa.PAUSED_PCL183_SHADOW_TRACKS
                - bsa.PAUSED_PCL185_SHADOW_TRACKS
            ):
                self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(f'"{tid}"', ebg_src)

        self.assertIn("T4G_ESPORTS_MAP_WINNER", bsa.PAUSED_LIVE_SHADOW_SUBENGINES)
        rep = ebg.evaluate_barbell_graduation(
            {
                "schema": "dominus_barbell_shadow_v1",
                "started_ts": 1_800_000_000.0,
                "updated_ts": 1_800_100_000.0,
                "nav_usd": 1000.0,
                "cycle_count": 10,
                "feed_health": {"books_requested": 100, "books_fetched": 98, "paused_tracks": sorted(bsa.PAUSED_LIVE_SHADOW_TRACKS)},
                "tracks": {},
            },
            now_ts=1_800_100_000.0,
            n_boot=50,
        )
        self.assertEqual(rep["silence_ttl_summary"]["dsr_n_trials"], 111)

    def test_03_nfkd_deaccenting_t10a_vig_se_and_spread_matcher(self) -> None:
        self.assertEqual(deaccent_ascii_text("Atlético Madrid"), "Atletico Madrid")
        self.assertEqual(deaccent_ascii_text("Viktoria Plzeň"), "Viktoria Plzen")
        self.assertEqual(deaccent_ascii_text("FK Bodø/Glimt"), "FK Bodo/Glimt")
        self.assertEqual(bsa.normalize_team_label("FC Viktoria Plzeň", strip_club_tokens=True), "viktoria plzen")
        self.assertTrue(bsa.BarbellShadowArena._w9_team_matches("Atlético Madrid", "Club Atletico de Madrid"))
        self.assertFalse(bsa.BarbellShadowArena._w9_team_matches("Arsenal (W)", "Arsenal FC"))
        self.assertTrue(tennis_player_name_matches("Jakub Menšík", "J. Mensik"))
        self.assertTrue(tennis_player_name_matches("Sebastián Báez", "Sebastian Baez"))
        self.assertFalse(tennis_player_name_matches("D. Novak", "J. Novak"))

        # T10A residual de-vig SE unlocks +280 bps true maker edge at $1,000 Pinnacle limit
        yb, nb = _pair_books("yt", "nt", 0.46, 0.49)
        c10a = evaluate_t10a_pinnacle_multi_sport_sharp_maker(
            sport="BASKETBALL",
            market_kind="SPREAD",
            league_name="NBA",
            date_tag="2026-12-10",
            event_id="nba_1",
            market_id="m_nba_sp",
            question="Spread: Celtics (-4.5)",
            pinnacle_matchup_id="5551",
            pinnacle_odds_yes=+100.0,
            pinnacle_odds_no=-112.0,  # Power devig p_yes ~ 0.499 -> NO fair ~ 0.501; test +320 bps YES edge instead
            pinnacle_limit_usd=2000.0,
            yes_book=_bk("yt", 0.45, 0.47),
            no_book=_bk("nt", 0.53, 0.55),
            tte_days=0.8,
            fees_enabled=False,
            fee_type="none",
            line_points=-4.5,
        )
        self.assertIsNotNone(c10a)
        self.assertEqual(c10a["side"], "YES")

        # Sign-aware T10A spread matching when outcomes order is [Away, Home] while question names Home (-4.5)
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_ts = 1_800_000_000.0
            pin_snap = {
                "BASKETBALL": [{
                    "sport": "BASKETBALL",
                    "kind": "SPREAD",
                    "matchup_id": "9001",
                    "home": "Boston Celtics",
                    "away": "Los Angeles Lakers",
                    "league": "NBA",
                    "start_ts": now_ts + 20000.0,
                    "date_ymd": "2026-12-10",
                    "home_points": -4.5,
                    "odds_home": -125.0,
                    "odds_away": +110.0,
                    "limit_usd": 3000.0,
                }],
            }
            ev = {
                "id": "ev_nba",
                "title": "Lakers vs. Celtics",
                "markets": [{
                    "id": "m_sp_1",
                    "question": "Spread: Celtics (-4.5)",
                    "sportsMarketType": "spreads",
                    "outcomes": json.dumps(["Lakers", "Celtics"]),
                    "clobTokenIds": json.dumps(["yt_sp", "nt_sp"]),
                    "feesEnabled": False,
                    "feeType": "none",
                }],
            }
            # Outcome 0 is Lakers (+4.5) -> Pinnacle away (+110 -> ~46.5% fair). Book prices Lakers YES at 0.41/0.43 -> YES maker edge!
            b_y, b_n = _pair_books("yt_sp", "nt_sp", 0.41, 0.43, ts=now_ts)
            arena._cycle_track_diag = {}
            arena._eval_t10a_pinnacle_multi_sport(
                pinnacle_snap=pin_snap,
                events=[ev],
                books={"yt_sp": b_y, "nt_sp": b_n},
                now_ts=now_ts,
            )
            self.assertEqual(arena._cycle_track_diag.get("T10A", {}).get("matched"), 1)
            rqs = arena.state["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]["resting_quotes"]
            self.assertEqual(len(rqs), 1)
            q_rec = next(iter(rqs.values()))
            self.assertAlmostEqual(q_rec["line_points"], 4.5, places=2)

    def test_04_t10b_compact_pinnacle_soccer_3way_total_and_settlement_vetoes(self) -> None:
        now_ts = 1_800_000_000.0
        seen_urls: List[str] = []

        def _fake_http(url: str, timeout: float = 8.0) -> Any:
            seen_urls.append(url)
            if "matchups?withSpecials=false" in url:
                return [
                    {
                        "id": 7701,
                        "parentId": None,
                        "isLive": False,
                        "type": "matchup",
                        "startTime": "2026-12-27T15:00:00Z",
                        "league": {"name": "England - Premier League"},
                        "participants": [
                            {"name": "AFC Bournemouth", "alignment": "home"},
                            {"name": "FC Viktoria Plzeň", "alignment": "away"},
                        ],
                    },
                    {
                        "id": 7702,
                        "parentId": None,
                        "isLive": False,
                        "type": "matchup",
                        "startTime": "2026-12-27T15:00:00Z",
                        "league": {"name": "Esoccer Battle - 8 mins"},
                        "participants": [
                            {"name": "Team A", "alignment": "home"},
                            {"name": "Team B", "alignment": "away"},
                        ],
                    },
                ]
            return [
                {
                    "matchupId": 7701,
                    "period": 0,
                    "isAlternate": False,
                    "type": "moneyline",
                    "limits": [{"type": "maxRiskStake", "amount": 2500}],
                    "prices": [
                        {"designation": "home", "price": -125},
                        {"designation": "draw", "price": +275},
                        {"designation": "away", "price": +340},
                    ],
                },
                {
                    "matchupId": 7701,
                    "period": 0,
                    "isAlternate": False,
                    "type": "total",
                    "limits": [{"type": "maxRiskStake", "amount": 2000}],
                    "prices": [
                        {"designation": "over", "points": 2.5, "price": -115},
                        {"designation": "under", "points": 2.5, "price": -101},
                    ],
                },
                {
                    # Integer 3.0 push line MUST be rejected
                    "matchupId": 7701,
                    "period": 0,
                    "isAlternate": False,
                    "type": "total",
                    "limits": [{"type": "maxRiskStake", "amount": 2000}],
                    "prices": [
                        {"designation": "over", "points": 3.0, "price": +120},
                        {"designation": "under", "points": 3.0, "price": -138},
                    ],
                },
            ]

        # Anchor now_ts 24h before 2026-12-27T15:00:00Z
        ref_ts = bsa.parse_iso_ts("2026-12-26T15:00:00Z")
        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            rows = bsa.fetch_pinnacle_soccer_primary_snapshot(ref_ts)
        self.assertEqual(len(seen_urls), 2)
        self.assertTrue(any("withSpecials=false" in u for u in seen_urls))
        self.assertTrue(any("primaryOnly=true" in u for u in seen_urls))
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["kind"] for r in rows}, {"SOCCER_3WAY_ML", "TOTAL"})

        # Knockout / advance / integer-push settlement-rule mismatches MUST fail closed
        yb, nb = _pair_books("yt", "nt", 0.45, 0.47)
        self.assertIsNone(
            evaluate_t10b_pinnacle_soccer_3way_and_total_maker(
                market_kind="SOCCER_3WAY_ML",
                league_name="UEFA Cup",
                date_tag="2026-12-27",
                event_id="ev1",
                market_id="m_ko",
                question="Will Bournemouth advance to the next round?",
                pinnacle_matchup_id="7701",
                pinnacle_limit_usd=2500.0,
                target_outcome="HOME",
                pinnacle_odds_home=-125.0,
                pinnacle_odds_draw=+275.0,
                pinnacle_odds_away=+340.0,
                yes_book=yb,
                no_book=nb,
                tte_days=1.0,
                fees_enabled=False,
                fee_type="none",
            )
        )
        self.assertIsNone(
            evaluate_t10b_pinnacle_soccer_3way_and_total_maker(
                market_kind="TOTAL",
                league_name="EPL",
                date_tag="2026-12-27",
                event_id="ev1",
                market_id="m_push",
                question="Bournemouth vs Viktoria Plzen: O/U 2.25",
                pinnacle_matchup_id="7701",
                pinnacle_limit_usd=2500.0,
                pinnacle_odds_yes=-110.0,
                pinnacle_odds_no=-110.0,
                line_points=2.25,
                yes_book=yb,
                no_book=nb,
                tte_days=1.0,
                fees_enabled=False,
                fee_type="none",
            )
        )

        # End-to-end _eval_t10b_pinnacle_soccer matches accented Viktoria Plzeň & posts 0%-fee maker quote + steam cancel
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            soc_ev = {
                "id": "soc_7701",
                "title": "Bournemouth vs. Viktoria Plzen",
                "ml_markets": [
                    {
                        "id": "m_home",
                        "question": "Will Bournemouth win on 2026-12-27?",
                        "groupItemTitle": "Bournemouth",
                        "outcomes": json.dumps(["Yes", "No"]),
                        "clobTokenIds": json.dumps(["yt_h", "nt_h"]),
                        "feesEnabled": False,
                        "feeType": "none",
                    },
                    {
                        "id": "m_draw",
                        "question": "Will Bournemouth vs. Viktoria Plzen end in a draw?",
                        "groupItemTitle": "Draw",
                        "outcomes": json.dumps(["Yes", "No"]),
                        "clobTokenIds": json.dumps(["yt_d", "nt_d"]),
                        "feesEnabled": False,
                        "feeType": "none",
                    },
                    {
                        "id": "m_away",
                        "question": "Will Viktoria Plzen win on 2026-12-27?",
                        "groupItemTitle": "Viktoria Plzen",
                        "outcomes": json.dumps(["Yes", "No"]),
                        "clobTokenIds": json.dumps(["yt_a", "nt_a"]),
                        "feesEnabled": False,
                        "feeType": "none",
                    },
                ],
                "submarkets": [
                    {
                        "id": "m_ou25",
                        "question": "Bournemouth vs. Viktoria Plzen: O/U 2.5",
                        "sportsMarketType": "totals",
                        "outcomes": json.dumps(["Over", "Under"]),
                        "clobTokenIds": json.dumps(["yt_o", "nt_o"]),
                        "feesEnabled": False,
                        "feeType": "none",
                    }
                ],
            }
            # Home fair ~53.1%; quote Home YES book at 0.48 / 0.50 -> maker edge > 250 bps!
            bh_y, bh_n = _pair_books("yt_h", "nt_h", 0.48, 0.50, ts=ref_ts)
            bd_y, bd_n = _pair_books("yt_d", "nt_d", 0.24, 0.26, ts=ref_ts)
            ba_y, ba_n = _pair_books("yt_a", "nt_a", 0.20, 0.22, ts=ref_ts)
            bo_y, bo_n = _pair_books("yt_o", "nt_o", 0.51, 0.53, ts=ref_ts)
            books = {
                "yt_h": bh_y, "nt_h": bh_n,
                "yt_d": bd_y, "nt_d": bd_n,
                "yt_a": ba_y, "nt_a": ba_n,
                "yt_o": bo_y, "nt_o": bo_n,
            }
            arena._cycle_track_diag = {}
            arena._eval_t10b_pinnacle_soccer(
                pinnacle_soccer_rows=rows,
                soccer_paired_events=[soc_ev],
                books=books,
                now_ts=ref_ts,
            )
            self.assertEqual(arena._cycle_track_diag.get("T10B", {}).get("matched"), 4)
            tr_10b = arena.state["tracks"][T10B_TID]
            self.assertEqual(len(tr_10b["resting_quotes"]), 1)
            self.assertEqual(tr_10b["signals_seen"], 1)

            # Adverse Pinnacle steam drop cancels T10B resting quote BEFORE a crossed ask can pick it off!
            arena._pinnacle_fair_prob_map["m_home"] = (0.44, ref_ts + 30.0)
            books_crossed = dict(books)
            books_crossed["yt_h"] = _bk("yt_h", 0.43, 0.45, ts=ref_ts + 30.0)
            arena._process_resting_quotes(books_crossed, ref_ts + 30.0)
            self.assertEqual(len(tr_10b["resting_quotes"]), 0)
            self.assertEqual(len(tr_10b["open_positions"]), 0)

    def test_05_t10c_tags_t11g_between_dominance_and_maker_signals_dedup(self) -> None:
        queried_slugs: List[str] = []

        def _fake_w9_gamma(url: str, timeout: float = 7.0) -> Any:
            for part in url.split("&"):
                if part.startswith("tag_slug="):
                    queried_slugs.append(part.split("=", 1)[1])
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_w9_gamma):
            bsa.fetch_gamma_wave9_niche_events(1_800_000_000.0)
        self.assertIn("interest-rates", queried_slugs)
        self.assertIn("central-banks", queried_slugs)

        # T11G narrow `between 68-69°F` bracket dominated by Kalshi `CLI >= 68°F` (`BUY NO` only!)
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_ts = bsa.parse_iso_ts("2026-12-09T14:00:00Z")
            k_wx = [{
                "station": "KAUS",
                "date_ymd": "2026-12-09",
                "strike_type": "greater_or_equal",
                "floor_strike": 68.0,
                "cap_strike": None,
                "ticker": "KXHIGHAUS-26DEC09-T68",
                "yes_bid": 0.22,
                "yes_ask": 0.25,
            }]
            wx_mkts = [
                {
                    "id": "m_aus_bw",
                    "_event_id": "ev_aus",
                    "question": "Will the highest temperature in Austin be between 68-69°F on December 9?",
                    "endDate": "2026-12-10T06:00:00Z",
                    "outcomes": json.dumps(["Yes", "No"]),
                    "clobTokenIds": json.dumps(["yt_bw", "nt_bw"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
                {
                    "id": "m_aus_lo",
                    "_event_id": "ev_aus",
                    "question": "Will the highest temperature in Austin be 62°F or below on December 9?",
                    "endDate": "2026-12-10T06:00:00Z",
                    "outcomes": json.dumps(["Yes", "No"]),
                    "clobTokenIds": json.dumps(["yt_lo", "nt_lo"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
            ]
            # PM prices `between 68-69°F` YES at 0.34/0.36 (NO at 0.64/0.66), while Kalshi CLI >= 68 is only 0.22/0.25!
            by_bw, bn_bw = _pair_books("yt_bw", "nt_bw", 0.34, 0.36, ts=now_ts)
            by_lo, bn_lo = _pair_books("yt_lo", "nt_lo", 0.40, 0.42, ts=now_ts)
            books = {"yt_bw": by_bw, "nt_bw": bn_bw, "yt_lo": by_lo, "nt_lo": bn_lo}
            arena._cycle_track_diag = {}
            arena._eval_t11g_weather_cli_vs_metar(
                kalshi_weather_rows=k_wx,
                weather_pool=wx_mkts,
                metar_obs={"KAUS": {"2026-12-09": {"max_c": 15.0, "has_maintenance": False}}},
                iowa_cli_stats={"KAUS": {"prob_discount": 0.015}},
                books=books,
                now_ts=now_ts,
            )
            tr_11g = arena.state["tracks"]["T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE"]
            self.assertEqual(len(tr_11g["resting_quotes"]), 1)
            self.assertEqual(tr_11g["signals_seen"], 1)
            q_11g = next(iter(tr_11g["resting_quotes"].values()))
            self.assertEqual(q_11g["market_id"], "m_aus_bw")
            self.assertEqual(q_11g["side"], "NO")

            # When resting quote fills on same UTC day (non-adverse ask touch), `signals_seen` MUST stay 1 (never double-counted!)
            books_fill = dict(books)
            books_fill["nt_bw"] = _bk("nt_bw", 0.64, q_11g["limit_px"], ts=now_ts + 60.0)
            arena._process_resting_quotes(books_fill, now_ts + 60.0)
            self.assertEqual(len(tr_11g["open_positions"]), 1)
            self.assertEqual(tr_11g["signals_seen"], 1)

    def test_06_r0_tape_zero_vol_prefilter_and_two_strike_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            r0_tid = "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE"
            now_ts = 1_800_000_000.0
            cond_dead = "0x" + ("a" * 64)
            books = {"tok_a": _bk("tok_a", 0.45, 0.48, ts=now_ts)}

            # 1) Explicit volume24hr < $100 prefilter skips posting
            dead_cand = {
                "track": r0_tid,
                "market_id": "m_dead_v24",
                "condition_id": "0x" + ("b" * 64),
                "cluster_id": "R0_26:dead",
                "token_id": "tok_a",
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.46,
                "entry_px": 0.46,
                "shares": 10.0,
                "notional_usd": 4.6,
                "volume24hr": 12.5,
            }
            self.assertFalse(arena._route_r0_candidate(dead_cand, books=books, now_ts=now_ts))
            self.assertEqual(arena.state["tracks"][r0_tid]["r0_tape_diag"]["ZERO_VOL_PREFILTER_SKIP"], 1)

            # 2) Two consecutive `TAPE_ZERO_VOL` TTL expirations trigger 6h cooldown
            base_cand = {
                "track": r0_tid,
                "market_id": "m_zv_1",
                "condition_id": cond_dead,
                "cluster_id": "R0_26:zv1",
                "token_id": "tok_a",
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "quote_ttl_sec": 900.0,
                "limit_px": 0.46,
                "entry_px": 0.46,
                "shares": 10.0,
                "notional_usd": 4.6,
            }
            for strike_idx in range(2):
                t_post = now_ts + strike_idx * 1000.0
                self.assertTrue(arena._route_r0_candidate(dict(base_cand), books=books, now_ts=t_post))
                arena._process_r0_resting_quotes(
                    books,
                    t_post + 905.0,
                    trades_by_condition={cond_dead: []},
                )
            # 3rd attempt within 6h is blocked by cooldown!
            self.assertFalse(arena._route_r0_candidate(dict(base_cand), books=books, now_ts=now_ts + 3000.0))
            self.assertEqual(arena.state["tracks"][r0_tid]["r0_tape_diag"]["ZERO_VOL_COOLDOWN_SKIP"], 1)
            # After +6h (21600s), cooldown expires cleanly
            self.assertTrue(arena._route_r0_candidate(dict(base_cand), books=books, now_ts=now_ts + 25000.0))

    def test_07_pre_kickoff_clv_freeze_and_subsequent_cycle_live_parity_mirror(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tid = "T8B_KALSHI_TENNIS_SHARP_ORACLE"
            t0 = 1_800_000_000.0
            gs_ts = t0 + 7200.0  # Kickoff in 2h
            tr = arena.state["tracks"][tid]
            tr["open_positions"]["8B_MK_m1_YES"] = {
                "pos_key": "8B_MK_m1_YES",
                "market_id": "m_ten_1",
                "cluster_id": "KTEN:ATP:2026-12-09:ev1",
                "token_id": "yt_ten",
                "side": "YES",
                "entry_px": 0.50,
                "entry_px_15x": 0.504,
                "shares": 20.0,
                "notional_usd": 10.0,
                "p_model": 0.56,
                "p_side_model": 0.56,
                "opened_ts": t0,
                "game_start_ts": gs_ts,
                "end_ts": gs_ts + 10800.0,
            }

            # At T+3700s (still 3500s BEFORE kickoff): Kalshi sharp line moved to 0.57, book is 0.57/0.59
            t1 = t0 + 3700.0
            arena._record_live_fair_prob("m_ten_1", 0.57, t1, tid)
            books_t1 = {"yt_ten": _bk("yt_ten", 0.57, 0.59, ts=t1)}
            arena._refresh_open_positions_clv(books=books_t1, now_ts=t1)
            pos = tr["open_positions"]["8B_MK_m1_YES"]
            self.assertAlmostEqual(pos["clv_bps_live"], 700.0, places=1)
            self.assertAlmostEqual(pos["markout_1h_bps"], 700.0, places=1)
            # Mirror quote MUST rest on Cycle 1 (`CONVERGED_PROFIT_TAKE` at 0.58) and NOT instant-fill!
            self.assertIn("_mirror_exit_quote", pos)
            self.assertFalse(bool(pos.get("mirror_exit_filled")))
            self.assertEqual(len(tr.get("live_parity_mirror_closed") or []), 0)

            # Cycle 2 (T+3745s, still pre-kickoff): live bid rises to 0.58 -> crosses resting mirror sell_px=0.58!
            t2 = t1 + 45.0
            arena._record_live_fair_prob("m_ten_1", 0.58, t2, tid)
            books_t2 = {"yt_ten": _bk("yt_ten", 0.58, 0.60, ts=t2)}
            arena._refresh_open_positions_clv(books=books_t2, now_ts=t2)
            self.assertTrue(bool(pos.get("mirror_exit_filled")))
            self.assertAlmostEqual(pos["mirror_exit_px"], 0.58, places=4)
            self.assertAlmostEqual(pos["mirror_pnl_usd"], 1.60, places=4)
            self.assertEqual(len(tr["live_parity_mirror_closed"]), 1)
            # Canonical open position is STILL open for honest Gamma $0/$1 settlement!
            self.assertIn("8B_MK_m1_YES", tr["open_positions"])

            # Cycle 3 (In-play at gs_ts + 1800s): player loses, live book collapses to 0.01/0.02!
            # Pre-kickoff CLV (+800 bps) MUST remain frozen and NEVER be overwritten with -4850 bps!
            t3 = gs_ts + 1800.0
            books_inplay = {"yt_ten": _bk("yt_ten", 0.01, 0.02, ts=t3)}
            arena._refresh_open_positions_clv(books=books_inplay, now_ts=t3)
            self.assertTrue(bool(pos.get("clv_frozen")))
            self.assertAlmostEqual(pos["clv_close_p_side"], 0.58, places=4)
            self.assertAlmostEqual(pos["clv_bps_live"], 800.0, places=1)

            # Settle canonically to $0.00 -> closed trade retains +800 bps pre-kickoff CLV while mirror shows +$1.60!
            settled = arena._settle_open_positions(
                t3 + 3600.0,
                {
                    "m_ten_1": {
                        "id": "m_ten_1",
                        "closed": True,
                        "umaResolutionStatus": "resolved",
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0", "1"]),
                    }
                },
            )
            self.assertEqual(settled, 1)
            self.assertEqual(tr["closed_trades"][0]["clv_bps"], 800.0)
            self.assertEqual(tr["closed_trades"][0]["realized_pnl_usd"], -10.0)

            rep = ebg.evaluate_barbell_graduation(arena.state, now_ts=t3 + 3600.0, n_boot=50)
            t_rep = rep["tracks"][tid]
            self.assertEqual(t_rep["avg_clv_bps"], 800.0)
            self.assertEqual(t_rep["live_parity_mirror"]["exits"], 1)
            self.assertAlmostEqual(t_rep["live_parity_mirror"]["net_pnl_1x_usd"], 1.60, places=2)
            md = ebg.render_scorecard_markdown(rep)
            self.assertIn("## 6. Live-Parity Early-TP / Salvage Mirror & Pre-Kickoff CLV Telemetry", md)

    def test_08_pure_lf_line_endings_on_all_pcl116_files(self) -> None:
        checked = (
            "src/directional_alpha/barbell_shadow_strategies.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl116_pinnacle_soccer_matchers_clv_and_pruning.py",
        )
        for rel in checked:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}!")


if __name__ == "__main__":
    unittest.main()
