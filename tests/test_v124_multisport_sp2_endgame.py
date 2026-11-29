#!/usr/bin/env python3
"""
Unit & Adversarial Tests for Dominus v12.4 Multi-Sport SP2 Endgame Engine
=========================================================================
Covers all 5 sports (NBA, NHL, NFL, CFB, NCAAB), live-like ESPN JSON fixtures,
rate-limited fail-closed multi-sport fetcher, college/pro team disambiguation traps,
3-way regulation/spread/subperiod/women's vetoes, OT vetoes, stale feed rejection,
and 100% backward compatibility with legacy NBA SP2 functions.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import io
import json
import unittest
from unittest import mock

from src.polymarket_research.tradfi_sports_zero_fee_engine import (
    NbaGameSpec,
    NbaOutcomeLeg,
)
from src.polymarket_research.uma_nba_endgame_engine import (
    ESPN_MULTISPORT_SCOREBOARD_URLS,
    MULTISPORT_SUPPORTED_SPORTS,
    POLYMARKET_MULTISPORT_SERIES_SLUGS,
    LiveNbaGameState,
    LiveSportGameState,
    clear_multisport_scoreboard_cache,
    evaluate_multisport_endgame_locks,
    evaluate_nba_endgame_locks,
    evaluate_single_sport_game_endgame_prob,
    fetch_espn_multisport_scoreboards_sync,
    infer_multisport_tag,
    match_multisport_market_to_game,
    match_nba_live_game,
    parse_espn_nba_scoreboard,
    parse_espn_sport_scoreboard,
    verify_uma_against_nba_live,
)


def _espn_event(
    *,
    event_id: str,
    date_iso: str,
    state: str,
    completed: bool,
    status_name: str,
    short_detail: str,
    period: int,
    clock: float | None,
    display_clock: str,
    home_team: dict,
    home_score: int,
    away_team: dict,
    away_score: int,
) -> dict:
    status_obj = {
        "period": period,
        "displayClock": display_clock,
        "type": {
            "state": state,
            "completed": completed,
            "name": status_name,
            "shortDetail": short_detail,
            "detail": short_detail,
        },
    }
    if clock is not None:
        status_obj["clock"] = clock
    return {
        "id": event_id,
        "date": date_iso,
        "competitions": [
            {
                "date": date_iso,
                "status": status_obj,
                "competitors": [
                    {"homeAway": "home", "score": str(home_score), "team": home_team},
                    {"homeAway": "away", "score": str(away_score), "team": away_team},
                ],
            }
        ],
    }


def _gamma_ml_market(
    *,
    market_id: str,
    event_id: str,
    slug: str,
    series_slug: str,
    tags: list,
    question: str,
    outcomes: list,
    tokens: list,
    game_start_iso: str = "2026-11-24T23:00:00Z",
    end_iso: str = "2026-11-25T03:00:00Z",
    smt: str | None = "moneyline",
    neg_risk: bool = False,
    description: str = "Resolves to the full-game winner including overtime.",
    fee_type: str = "sports_fees_v3",
    fees_enabled: bool = True,
) -> dict:
    m = {
        "id": market_id,
        "conditionId": f"0xcond_{market_id}",
        "slug": slug,
        "question": question,
        "description": description,
        "outcomes": json.dumps(outcomes),
        "clobTokenIds": json.dumps(tokens),
        "gameStartTime": game_start_iso,
        "endDate": end_iso,
        "closed": False,
        "archived": False,
        "acceptingOrders": True,
        "negRisk": neg_risk,
        "feeType": fee_type,
        "feesEnabled": fees_enabled,
        "events": [
            {
                "id": event_id,
                "slug": slug,
                "seriesSlug": series_slug,
                "title": question,
                "tags": [{"slug": t} for t in tags],
                "endDate": end_iso,
                "negRisk": neg_risk,
            }
        ],
    }
    if smt is not None:
        m["sportsMarketType"] = smt
    return m


class TestV124MultisportSp2Endgame(unittest.TestCase):
    def setUp(self) -> None:
        clear_multisport_scoreboard_cache()
        self.now_ts = 1_795_568_400.0  # 2026-11-25T01:00:00Z
        self.start_iso = "2026-11-24T23:00:00Z"

    # ------------------------------------------------------------------
    # 1. ESPN Multi-Sport URLs & Scoreboard Parser (All 5 Sports)
    # ------------------------------------------------------------------
    def test_01_espn_urls_and_multisport_parser_all_five_sports(self) -> None:
        self.assertEqual(MULTISPORT_SUPPORTED_SPORTS, ("NBA", "NHL", "NFL", "CFB", "NCAAB"))
        for sp in MULTISPORT_SUPPORTED_SPORTS:
            self.assertIn(sp, ESPN_MULTISPORT_SCOREBOARD_URLS)
            self.assertIn(sp, POLYMARKET_MULTISPORT_SERIES_SLUGS)
        # Empirically verified ESPN full-slate college query params
        self.assertIn("groups=80", ESPN_MULTISPORT_SCOREBOARD_URLS["CFB"])
        self.assertIn("groups=50", ESPN_MULTISPORT_SCOREBOARD_URLS["NCAAB"])
        self.assertIn("ncaa-cbb", POLYMARKET_MULTISPORT_SERIES_SLUGS["NCAAB"])

        nhl_json = {
            "events": [
                _espn_event(
                    event_id="nhl_1",
                    date_iso=self.start_iso,
                    state="in",
                    completed=False,
                    status_name="STATUS_IN_PROGRESS",
                    short_detail="1:30 - 3rd",
                    period=3,
                    clock=90.0,
                    display_clock="1:30",
                    home_team={"displayName": "Edmonton Oilers", "shortDisplayName": "Oilers", "abbreviation": "EDM", "location": "Edmonton", "name": "Oilers"},
                    home_score=4,
                    away_team={"displayName": "Vegas Golden Knights", "shortDisplayName": "Golden Knights", "abbreviation": "VGK", "location": "Vegas", "name": "Golden Knights"},
                    away_score=1,
                ),
                _espn_event(
                    event_id="nhl_so",
                    date_iso=self.start_iso,
                    state="post",
                    completed=True,
                    status_name="STATUS_FINAL",
                    short_detail="Final/SO",
                    period=5,
                    clock=0.0,
                    display_clock="0:00",
                    home_team={"displayName": "Utah Mammoth", "shortDisplayName": "Mammoth", "abbreviation": "UTA", "location": "Utah", "name": "Mammoth"},
                    home_score=3,
                    away_team={"displayName": "Minnesota Wild", "shortDisplayName": "Wild", "abbreviation": "MIN", "location": "Minnesota", "name": "Wild"},
                    away_score=2,
                ),
            ]
        }
        nhl_games = parse_espn_sport_scoreboard(nhl_json, "NHL", fetched_at_ts=self.now_ts)
        self.assertEqual(len(nhl_games), 2)
        g_reg, g_so = nhl_games[0], nhl_games[1]
        self.assertEqual(g_reg.sport, "NHL")
        self.assertEqual(g_reg.period, 3)
        self.assertEqual(g_reg.clock_sec, 90.0)
        self.assertFalse(g_reg.is_overtime)
        self.assertIn("oilers", g_reg.home_aliases)
        self.assertIn("golden knights", g_reg.away_aliases)
        self.assertTrue(g_so.is_overtime)
        self.assertTrue(g_so.completed)
        self.assertIn("utah", g_so.home_aliases)
        self.assertIn("wild", g_so.away_aliases)

        # NCAAB displayClock fallback when clock is None + OT detection at period 3 (2 halves!)
        ncaab_json = {
            "events": [
                _espn_event(
                    event_id="cbb_1",
                    date_iso=self.start_iso,
                    state="in",
                    completed=False,
                    status_name="STATUS_IN_PROGRESS",
                    short_detail="0:28 - 2nd",
                    period=2,
                    clock=None,
                    display_clock="0:28",
                    home_team={"displayName": "San José State Spartans", "shortDisplayName": "San José St", "abbreviation": "SJSU", "location": "San José State", "name": "Spartans"},
                    home_score=78,
                    away_team={"displayName": "UL Monroe Warhawks", "shortDisplayName": "UL Monroe", "abbreviation": "ULM", "location": "UL Monroe", "name": "Warhawks"},
                    away_score=65,
                ),
                _espn_event(
                    event_id="cbb_ot",
                    date_iso=self.start_iso,
                    state="in",
                    completed=False,
                    status_name="STATUS_IN_PROGRESS",
                    short_detail="0:20 - OT",
                    period=3,
                    clock=20.0,
                    display_clock="0:20",
                    home_team={"displayName": "Duke Blue Devils", "shortDisplayName": "Duke", "abbreviation": "DUKE", "location": "Duke", "name": "Blue Devils"},
                    home_score=85,
                    away_team={"displayName": "North Carolina Tar Heels", "shortDisplayName": "North Carolina", "abbreviation": "UNC", "location": "North Carolina", "name": "Tar Heels"},
                    away_score=77,
                ),
            ]
        }
        cbb_games = parse_espn_sport_scoreboard(ncaab_json, "NCAAB", fetched_at_ts=self.now_ts)
        self.assertEqual(len(cbb_games), 2)
        self.assertEqual(cbb_games[0].clock_sec, 28.0)
        self.assertFalse(cbb_games[0].is_overtime)
        self.assertIn("san jose state", cbb_games[0].home_aliases)
        self.assertIn("san jose st", cbb_games[0].home_aliases)
        self.assertIn("louisiana monroe warhawks", cbb_games[0].away_aliases)
        self.assertNotIn("spartans", cbb_games[0].home_aliases)  # NEVER bare college mascot!
        self.assertTrue(cbb_games[1].is_overtime)  # Period 3 in NCAAB is OT!

    # ------------------------------------------------------------------
    # 2. Rate-Limited Cached & Fail-Closed Per-Sport Fetcher
    # ------------------------------------------------------------------
    def test_02_fetcher_caching_and_per_sport_fail_closed_isolation(self) -> None:
        call_urls: list[str] = []
        fail_nhl = {"active": True}

        def _fake_urlopen(req, timeout=4.5):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            call_urls.append(url)
            if "/hockey/nhl/" in url and fail_nhl["active"]:
                raise TimeoutError("simulated NHL timeout")
            if "/basketball/nba/" in url:
                payload = {
                    "events": [
                        _espn_event(
                            event_id="nba_1",
                            date_iso=self.start_iso,
                            state="post",
                            completed=True,
                            status_name="STATUS_FINAL",
                            short_detail="Final",
                            period=4,
                            clock=0.0,
                            display_clock="0.0",
                            home_team={"displayName": "Boston Celtics", "shortDisplayName": "Celtics", "abbreviation": "BOS", "location": "Boston", "name": "Celtics"},
                            home_score=115,
                            away_team={"displayName": "Miami Heat", "shortDisplayName": "Heat", "abbreviation": "MIA", "location": "Miami", "name": "Heat"},
                            away_score=102,
                        )
                    ]
                }
            elif "/football/college-football/" in url:
                # Verify query string uses &dates= rather than broken ?dates=
                if "dates=" in url:
                    self.assertIn("?groups=80&limit=300&dates=", url)
                payload = {
                    "events": [
                        _espn_event(
                            event_id="cfb_1",
                            date_iso=self.start_iso,
                            state="post",
                            completed=True,
                            status_name="STATUS_FINAL",
                            short_detail="Final",
                            period=4,
                            clock=0.0,
                            display_clock="0:00",
                            home_team={"displayName": "Texas Longhorns", "shortDisplayName": "Texas", "abbreviation": "TEX", "location": "Texas", "name": "Longhorns"},
                            home_score=31,
                            away_team={"displayName": "Oklahoma Sooners", "shortDisplayName": "Oklahoma", "abbreviation": "OU", "location": "Oklahoma", "name": "Sooners"},
                            away_score=17,
                        )
                    ]
                }
            else:
                payload = {"events": []}
            return io.BytesIO(json.dumps(payload).encode("utf-8"))

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            res1 = fetch_espn_multisport_scoreboards_sync(
                sports=("NBA", "NHL", "CFB"),
                timeout=2.0,
                now_ts=self.now_ts,
                cache_ttl_sec=10.0,
            )
            self.assertEqual(len(res1["NBA"]), 1)
            self.assertEqual(len(res1["CFB"]), 1)
            # NHL timed out -> fails closed to [] without hurting NBA or CFB!
            self.assertEqual(res1["NHL"], [])

            n_calls_after_first = len(call_urls)
            # Within cache_ttl_sec, NBA & CFB must serve from cache without HTTP calls
            res2 = fetch_espn_multisport_scoreboards_sync(
                sports=("NBA", "CFB"),
                timeout=2.0,
                now_ts=self.now_ts + 3.0,
                cache_ttl_sec=10.0,
            )
            self.assertEqual(len(call_urls), n_calls_after_first)
            self.assertEqual(res2["NBA"][0].event_id, "nba_1")

            # After TTL expires, if NBA now fails it MUST fail-closed (not serve stale cache!)
            with mock.patch("urllib.request.urlopen", side_effect=OSError("network down")):
                res3 = fetch_espn_multisport_scoreboards_sync(
                    sports=("NBA",),
                    timeout=2.0,
                    now_ts=self.now_ts + 25.0,
                    cache_ttl_sec=10.0,
                )
                self.assertEqual(res3["NBA"], [])

    # ------------------------------------------------------------------
    # 3. Zero-Trap College & Pro Team Disambiguation Collisions
    # ------------------------------------------------------------------
    def test_03_college_and_pro_team_collision_traps(self) -> None:
        # Build realistic ESPN live finals for EVERY notorious college/pro collision pair
        cfb_games = parse_espn_sport_scoreboard(
            {
                "events": [
                    _espn_event(
                        event_id="cfb_mia_oh",
                        date_iso=self.start_iso,
                        state="post",
                        completed=True,
                        status_name="STATUS_FINAL",
                        short_detail="Final",
                        period=4,
                        clock=0.0,
                        display_clock="0:00",
                        home_team={"displayName": "Miami (OH) RedHawks", "shortDisplayName": "Miami OH", "abbreviation": "M-OH", "location": "Miami (OH)", "name": "RedHawks"},
                        home_score=28,
                        away_team={"displayName": "Western Michigan Broncos", "shortDisplayName": "W Michigan", "abbreviation": "WMU", "location": "Western Michigan", "name": "Broncos"},
                        away_score=14,
                    ),
                    _espn_event(
                        event_id="cfb_tex_tech",
                        date_iso=self.start_iso,
                        state="post",
                        completed=True,
                        status_name="STATUS_FINAL",
                        short_detail="Final",
                        period=4,
                        clock=0.0,
                        display_clock="0:00",
                        home_team={"displayName": "Texas Tech Red Raiders", "shortDisplayName": "Texas Tech", "abbreviation": "TTU", "location": "Texas Tech", "name": "Red Raiders"},
                        home_score=35,
                        away_team={"displayName": "Oklahoma Sooners", "shortDisplayName": "Oklahoma", "abbreviation": "OU", "location": "Oklahoma", "name": "Sooners"},
                        away_score=10,
                    ),
                    _espn_event(
                        event_id="cfb_mich_st",
                        date_iso=self.start_iso,
                        state="post",
                        completed=True,
                        status_name="STATUS_FINAL",
                        short_detail="Final",
                        period=4,
                        clock=0.0,
                        display_clock="0:00",
                        home_team={"displayName": "Michigan State Spartans", "shortDisplayName": "Michigan St", "abbreviation": "MSU", "location": "Michigan State", "name": "Spartans"},
                        home_score=24,
                        away_team={"displayName": "Ohio State Buckeyes", "shortDisplayName": "Ohio State", "abbreviation": "OSU", "location": "Ohio State", "name": "Buckeyes"},
                        away_score=41,
                    ),
                    _espn_event(
                        event_id="cfb_fsu_ncsu",
                        date_iso=self.start_iso,
                        state="post",
                        completed=True,
                        status_name="STATUS_FINAL",
                        short_detail="Final",
                        period=4,
                        clock=0.0,
                        display_clock="0:00",
                        home_team={"displayName": "Florida State Seminoles", "shortDisplayName": "Florida St", "abbreviation": "FSU", "location": "Florida State", "name": "Seminoles"},
                        home_score=27,
                        away_team={"displayName": "NC State Wolfpack", "shortDisplayName": "NC State", "abbreviation": "NCSU", "location": "NC State", "name": "Wolfpack"},
                        away_score=17,
                    ),
                ]
            },
            "CFB",
            fetched_at_ts=self.now_ts,
        )

        # Collision TRAP markets: ALL must produce ZERO matches!
        trap_markets = [
            # Miami (FL) vs Western Michigan MUST NOT match Miami (OH) vs Western Michigan
            _gamma_ml_market(
                market_id="trap_mia_fl",
                event_id="ev_t1",
                slug="cfb-mia-wmich-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Miami (FL) vs. Western Michigan",
                outcomes=["Miami (FL)", "Western Michigan"],
                tokens=["tok_a1", "tok_b1"],
            ),
            # Bare "Miami" in CFB means Miami (FL) Hurricanes, NEVER Miami (OH)!
            _gamma_ml_market(
                market_id="trap_mia_bare",
                event_id="ev_t2",
                slug="cfb-mia-wmich-bare-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Miami vs. Western Michigan",
                outcomes=["Miami", "Western Michigan"],
                tokens=["tok_a2", "tok_b2"],
            ),
            # NBA Miami Heat MUST NOT match CFB Miami (OH)
            _gamma_ml_market(
                market_id="trap_mia_heat",
                event_id="ev_t3",
                slug="nba-mia-det-2026-11-24",
                series_slug="nba-2026",
                tags=["sports", "nba"],
                question="Miami Heat vs. Western Michigan",
                outcomes=["Miami Heat", "Western Michigan"],
                tokens=["tok_a3", "tok_b3"],
            ),
            # Texas vs Oklahoma MUST NOT match Texas Tech vs Oklahoma
            _gamma_ml_market(
                market_id="trap_texas",
                event_id="ev_t4",
                slug="cfb-tex-ou-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Texas vs. Oklahoma",
                outcomes=["Texas", "Oklahoma"],
                tokens=["tok_a4", "tok_b4"],
            ),
            # Texas A&M vs Oklahoma MUST NOT match Texas Tech vs Oklahoma
            _gamma_ml_market(
                market_id="trap_tamu",
                event_id="ev_t5",
                slug="cfb-tamu-ou-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Texas A&M vs. Oklahoma",
                outcomes=["Texas A&M", "Oklahoma"],
                tokens=["tok_a5", "tok_b5"],
            ),
            # Michigan vs Ohio State MUST NOT match Michigan State vs Ohio State
            _gamma_ml_market(
                market_id="trap_mich",
                event_id="ev_t6",
                slug="cfb-mich-osu-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Michigan vs. Ohio State",
                outcomes=["Michigan", "Ohio State"],
                tokens=["tok_a6", "tok_b6"],
            ),
            # Michigan State vs Ohio MUST NOT match Michigan State vs Ohio State
            _gamma_ml_market(
                market_id="trap_ohio",
                event_id="ev_t7",
                slug="cfb-msu-ohio-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Michigan State vs. Ohio",
                outcomes=["Michigan State", "Ohio"],
                tokens=["tok_a7", "tok_b7"],
            ),
            # Florida vs NC State MUST NOT match Florida State vs NC State
            _gamma_ml_market(
                market_id="trap_fla",
                event_id="ev_t8",
                slug="cfb-fla-ncsu-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Florida vs. NC State",
                outcomes=["Florida", "NC State"],
                tokens=["tok_a8", "tok_b8"],
            ),
            # Florida State vs North Carolina MUST NOT match Florida State vs NC State
            _gamma_ml_market(
                market_id="trap_unc",
                event_id="ev_t9",
                slug="cfb-fsu-unc-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Florida State vs. North Carolina",
                outcomes=["Florida State", "North Carolina"],
                tokens=["tok_a9", "tok_b9"],
            ),
        ]
        locks_traps = evaluate_multisport_endgame_locks(trap_markets, {"CFB": cfb_games}, now_ts=self.now_ts)
        self.assertEqual(locks_traps, [], f"Collision trap leaked: {locks_traps}")

        # Exact REAL matches (including `St.` abbreviation, `Miami (OH)`, and `North Carolina State` synonym)
        valid_markets = [
            _gamma_ml_market(
                market_id="ok_mia_oh",
                event_id="ev_v1",
                slug="cfb-miaoh-wmich-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Miami (OH) vs. Western Michigan",
                outcomes=["Miami (OH)", "Western Michigan"],
                tokens=["tok_ok1_a", "tok_ok1_b"],
            ),
            _gamma_ml_market(
                market_id="ok_msu_osu",
                event_id="ev_v2",
                slug="cfb-msu-osu-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Michigan St. vs. Ohio St.",
                outcomes=["Michigan St.", "Ohio St."],
                tokens=["tok_ok2_a", "tok_ok2_b"],
            ),
            _gamma_ml_market(
                market_id="ok_fsu_ncsu",
                event_id="ev_v3",
                slug="cfb-fsu-ncsu-2026-11-24",
                series_slug="cfb-2026",
                tags=["sports", "cfb"],
                question="Will Florida State beat N.C. State?",
                outcomes=["Yes", "No"],
                tokens=["tok_ok3_y", "tok_ok3_n"],
            ),
        ]
        locks_ok = evaluate_multisport_endgame_locks(valid_markets, {"CFB": cfb_games}, now_ts=self.now_ts)
        by_mid = {c["market_id"]: c for c in locks_ok}
        self.assertEqual(set(by_mid.keys()), {"ok_mia_oh", "ok_msu_osu", "ok_fsu_ncsu"})
        self.assertEqual(by_mid["ok_mia_oh"]["token_id"], "tok_ok1_a")
        self.assertEqual(by_mid["ok_mia_oh"]["p_model"], 0.999)
        self.assertEqual(by_mid["ok_msu_osu"]["token_id"], "tok_ok2_b")  # Ohio State won 41-24
        self.assertEqual(by_mid["ok_fsu_ncsu"]["token_id"], "tok_ok3_y")  # Florida State won 27-17

    def test_04_cross_sport_and_womens_league_isolation(self) -> None:
        # NHL Florida Panthers vs Winnipeg Jets MUST NEVER match NFL Carolina Panthers vs New York Jets!
        nhl_game = LiveSportGameState(
            sport="NHL",
            event_id="nhl_pan_jet",
            home_team="Florida Panthers",
            away_team="Winnipeg Jets",
            home_abbr="FLA",
            away_abbr="WPG",
            home_aliases=("florida panthers", "panthers"),
            away_aliases=("winnipeg jets", "jets"),
            home_score=5,
            away_score=1,
            period=3,
            clock_sec=60.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=self.now_ts,
        )
        nfl_market = _gamma_ml_market(
            market_id="nfl_pan_jet",
            event_id="ev_nfl_pj",
            slug="nfl-car-nyj-2026-11-24",
            series_slug="nfl-2026",
            tags=["sports", "nfl"],
            question="Panthers vs. Jets",
            outcomes=["Panthers", "Jets"],
            tokens=["tok_nfl_a", "tok_nfl_b"],
        )
        self.assertEqual(
            evaluate_multisport_endgame_locks([nfl_market], [nhl_game], now_ts=self.now_ts),
            [],
        )

        # Women's CBB (`cwbb-` / `(W)`) MUST NEVER match Men's NCAAB scoreboard!
        cbb_game = LiveSportGameState(
            sport="NCAAB",
            event_id="cbb_1",
            home_team="Duke Blue Devils",
            away_team="Kentucky Wildcats",
            home_abbr="DUKE",
            away_abbr="UK",
            home_aliases=("duke", "duke blue devils"),
            away_aliases=("kentucky", "kentucky wildcats"),
            home_score=82,
            away_score=64,
            period=2,
            clock_sec=0.0,
            state="post",
            completed=True,
            is_overtime=False,
            fetched_at_ts=self.now_ts,
        )
        womens_mkt = _gamma_ml_market(
            market_id="cwbb_1",
            event_id="ev_cwbb",
            slug="cwbb-duke-uk-2026-11-24",
            series_slug="cwbb",
            tags=["sports", "basketball", "cwbb"],
            question="Duke Blue Devils vs. Kentucky Wildcats (W)",
            outcomes=["Duke Blue Devils", "Kentucky Wildcats"],
            tokens=["tok_w1", "tok_w2"],
        )
        self.assertIsNone(infer_multisport_tag(womens_mkt))
        self.assertEqual(
            evaluate_multisport_endgame_locks([womens_mkt], [cbb_game], now_ts=self.now_ts),
            [],
        )

    # ------------------------------------------------------------------
    # 4. Strict 3-Way Regulation, Spread, Total, Subperiod & Futures Vetoes
    # ------------------------------------------------------------------
    def test_05_regulation_3way_spread_total_subperiod_and_futures_vetoes(self) -> None:
        nhl_game = LiveSportGameState(
            sport="NHL",
            event_id="nhl_edm_vgk",
            home_team="Edmonton Oilers",
            away_team="Vegas Golden Knights",
            home_abbr="EDM",
            away_abbr="VGK",
            home_aliases=("edmonton oilers", "oilers"),
            away_aliases=("vegas golden knights", "golden knights"),
            home_score=5,
            away_score=1,
            period=3,
            clock_sec=60.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=self.now_ts,
        )
        bad_markets = [
            _gamma_ml_market(
                market_id="bad_reg",
                event_id="e1",
                slug="nhl-edm-vgk-reg",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Oilers vs. Golden Knights (in regulation)",
                outcomes=["Oilers", "Golden Knights"],
                tokens=["t1a", "t1b"],
                smt=None,
            ),
            _gamma_ml_market(
                market_id="bad_3way",
                event_id="e2",
                slug="nhl-edm-vgk-3way",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="NHL 3-Way: Oilers vs. Golden Knights",
                outcomes=["Oilers", "Golden Knights"],
                tokens=["t2a", "t2b"],
                smt=None,
            ),
            _gamma_ml_market(
                market_id="bad_desc_reg",
                event_id="e3",
                slug="nhl-edm-vgk-2026-11-24",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Oilers vs. Golden Knights",
                outcomes=["Oilers", "Golden Knights"],
                tokens=["t3a", "t3b"],
                description="This market resolves on regulation time only and does not include overtime.",
            ),
            _gamma_ml_market(
                market_id="bad_spread",
                event_id="e4",
                slug="nhl-edm-vgk-spread",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Spread: Oilers (-1.5)",
                outcomes=["Oilers", "Golden Knights"],
                tokens=["t4a", "t4b"],
                smt="spreads",
            ),
            _gamma_ml_market(
                market_id="bad_total",
                event_id="e5",
                slug="nhl-edm-vgk-total-5pt5",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Oilers vs. Golden Knights: O/U 5.5",
                outcomes=["Over", "Under"],
                tokens=["t5a", "t5b"],
                smt="totals",
            ),
            _gamma_ml_market(
                market_id="bad_1p",
                event_id="e6",
                slug="nhl-edm-vgk-1p",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Oilers vs. Golden Knights: 1st Period Winner",
                outcomes=["Oilers", "Golden Knights"],
                tokens=["t6a", "t6b"],
                smt=None,
            ),
            _gamma_ml_market(
                market_id="bad_1h",
                event_id="e7",
                slug="nhl-edm-vgk-1h",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Oilers vs. Golden Knights: 1H Moneyline",
                outcomes=["Oilers", "Golden Knights"],
                tokens=["t7a", "t7b"],
                smt="first_half_moneyline",
            ),
            _gamma_ml_market(
                market_id="bad_single_team_negrisk",
                event_id="e8",
                slug="nhl-edm-win-negrisk",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Will Oilers beat Golden Knights?",
                outcomes=["Yes", "No"],
                tokens=["t8a", "t8b"],
                neg_risk=True,
                smt=None,
            ),
            _gamma_ml_market(
                market_id="bad_single_team_only",
                event_id="e9",
                slug="nhl-edm-win",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Will Oilers win?",
                outcomes=["Yes", "No"],
                tokens=["t9a", "t9b"],
                smt=None,
            ),
            _gamma_ml_market(
                market_id="bad_futures",
                event_id="e10",
                slug="nhl-2027-champion",
                series_slug="nhl-2026",
                tags=["nhl"],
                question="Will Edmonton Oilers win the Stanley Cup Championship?",
                outcomes=["Yes", "No"],
                tokens=["t10a", "t10b"],
                smt=None,
            ),
        ]
        self.assertEqual(
            evaluate_multisport_endgame_locks(bad_markets, [nhl_game], now_ts=self.now_ts),
            [],
        )

    # ------------------------------------------------------------------
    # 5. Exact Per-Sport Conservative Endgame Probability Boundaries & OT Vetoes
    # ------------------------------------------------------------------
    def test_06_nhl_thresholds_and_ot_veto(self) -> None:
        def _nhl(period: int, clk: float, h: int, a: int, *, state: str = "in", completed: bool = False, ot: bool = False):
            g = LiveSportGameState("NHL", "g1", "Edmonton Oilers", "Vegas Golden Knights", "EDM", "VGK", ("oilers",), ("golden knights",), h, a, period, clk, state, completed, ot, self.now_ts)
            return evaluate_single_sport_game_endgame_prob(g)

        # Positive thresholds
        self.assertEqual(_nhl(3, 120.0, 4, 1)["p_model"], 0.985)
        self.assertEqual(_nhl(3, 45.0, 3, 1)["p_model"], 0.978)
        self.assertEqual(_nhl(3, 30.0, 5, 2)["p_model"], 0.985)  # 3-goal tier wins over 2-goal tier
        # Final (including OT/SO final!)
        fin_so = _nhl(5, 0.0, 4, 3, state="post", completed=True, ot=True)
        self.assertEqual(fin_so["p_model"], 0.999)
        self.assertTrue(fin_so["is_final"])

        # Strict vetoes
        self.assertIsNone(_nhl(3, 10.0, 2, 1))           # lead == 1
        self.assertIsNone(_nhl(3, 46.0, 3, 1))           # lead == 2, clock > 45s
        self.assertIsNone(_nhl(3, 121.0, 5, 1))          # clock > 120s
        self.assertIsNone(_nhl(2, 30.0, 5, 1))           # period < 3
        self.assertIsNone(_nhl(4, 30.0, 4, 1, ot=True))  # OT in progress
        self.assertIsNone(_nhl(3, 0.0, 4, 1))            # in-play clock == 0.0 glitch

    def test_07_nfl_and_cfb_thresholds_and_ot_veto(self) -> None:
        for sp in ("NFL", "CFB"):
            def _fb(period: int, clk: float, h: int, a: int, *, state: str = "in", completed: bool = False, ot: bool = False):
                g = LiveSportGameState(sp, "g1", "Team Home", "Team Away", "HM", "AW", ("team home",), ("team away",), h, a, period, clk, state, completed, ot, self.now_ts)
                return evaluate_single_sport_game_endgame_prob(g)

            # Positive thresholds
            self.assertEqual(_fb(4, 180.0, 31, 14)["p_model"], 0.990)  # lead=17 @ 180s
            self.assertEqual(_fb(4, 90.0, 24, 14)["p_model"], 0.982)   # lead=10 @ 90s
            self.assertEqual(_fb(4, 40.0, 23, 14)["p_model"], 0.985)   # lead=9 @ 40s
            self.assertEqual(_fb(4, 35.0, 24, 14)["p_model"], 0.985)   # higher 0.985 tier @ <=40s
            self.assertEqual(_fb(7, 0.0, 42, 40, state="post", completed=True, ot=True)["p_model"], 0.999)

            # Strict vetoes
            self.assertIsNone(_fb(4, 5.0, 22, 14))           # lead == 8 (1 possession!)
            self.assertIsNone(_fb(4, 41.0, 23, 14))          # lead == 9, clock > 40s
            self.assertIsNone(_fb(4, 91.0, 24, 14))          # lead == 10, clock > 90s
            self.assertIsNone(_fb(4, 120.0, 30, 14))         # lead == 16 (< 17), clock > 90s
            self.assertIsNone(_fb(4, 181.0, 35, 14))         # clock > 180s
            self.assertIsNone(_fb(3, 30.0, 35, 7))           # Q3 veto
            self.assertIsNone(_fb(5, 30.0, 34, 17, ot=True)) # OT in progress
            self.assertIsNone(_fb(5, 0.0, 20, 20, state="post", completed=True, ot=True))  # NFL tie veto!

    def test_08_ncaab_two_half_thresholds_and_ot_veto(self) -> None:
        def _cbb(period: int, clk: float, h: int, a: int, *, state: str = "in", completed: bool = False, ot: bool = False):
            g = LiveSportGameState("NCAAB", "g1", "Duke Blue Devils", "Kansas Jayhawks", "DUKE", "KU", ("duke blue devils",), ("kansas jayhawks",), h, a, period, clk, state, completed, ot, self.now_ts)
            return evaluate_single_sport_game_endgame_prob(g)

        # Positive thresholds (Period 2 = 2nd half!)
        self.assertEqual(_cbb(2, 120.0, 80, 65)["p_model"], 0.988)  # lead=15 @ 120s
        self.assertEqual(_cbb(2, 60.0, 76, 65)["p_model"], 0.980)   # lead=11 @ 60s
        self.assertEqual(_cbb(2, 30.0, 73, 65)["p_model"], 0.982)   # lead=8 @ 30s
        self.assertEqual(_cbb(3, 0.0, 85, 81, state="post", completed=True, ot=True)["p_model"], 0.999)

        # Strict vetoes
        self.assertIsNone(_cbb(2, 5.0, 72, 65))           # lead == 7
        self.assertIsNone(_cbb(2, 31.0, 73, 65))          # lead == 8, clock > 30s
        self.assertIsNone(_cbb(2, 61.0, 76, 65))          # lead == 11, clock > 60s
        self.assertIsNone(_cbb(2, 90.0, 79, 65))          # lead == 14 (< 15), clock > 60s
        self.assertIsNone(_cbb(2, 121.0, 85, 65))         # clock > 120s
        self.assertIsNone(_cbb(1, 20.0, 50, 20))          # 1st half (period < 2) veto!
        self.assertIsNone(_cbb(3, 25.0, 95, 78, ot=True)) # OT (period 3) in progress veto!

    # ------------------------------------------------------------------
    # 6. Stale Feed Rejection, Ambiguity, Event Unpacking & Contract Fields
    # ------------------------------------------------------------------
    def test_09_stale_feed_rejection_and_end_to_end_event_unpacking(self) -> None:
        fresh_game = LiveSportGameState(
            sport="NHL",
            event_id="nhl_utah_min",
            home_team="Utah Mammoth",
            away_team="Minnesota Wild",
            home_abbr="UTA",
            away_abbr="MIN",
            home_aliases=("utah", "utah mammoth", "mammoth"),
            away_aliases=("minnesota wild", "wild"),
            home_score=4,
            away_score=1,
            period=3,
            clock_sec=75.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=self.now_ts - 15.0,
            start_ts=self.now_ts - 7200.0,
        )
        stale_game = LiveSportGameState(
            sport="NHL",
            event_id="nhl_utah_min",
            home_team="Utah Mammoth",
            away_team="Minnesota Wild",
            home_abbr="UTA",
            away_abbr="MIN",
            home_aliases=("utah", "utah mammoth", "mammoth"),
            away_aliases=("minnesota wild", "wild"),
            home_score=4,
            away_score=1,
            period=3,
            clock_sec=75.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=self.now_ts - 120.0,  # Stale > 90s!
            start_ts=self.now_ts - 7200.0,
        )
        zero_ts_game = LiveSportGameState(
            sport="NHL",
            event_id="nhl_utah_min",
            home_team="Utah Mammoth",
            away_team="Minnesota Wild",
            home_abbr="UTA",
            away_abbr="MIN",
            home_aliases=("utah", "utah mammoth", "mammoth"),
            away_aliases=("minnesota wild", "wild"),
            home_score=4,
            away_score=1,
            period=3,
            clock_sec=75.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=0.0,
        )

        # Pass a full Gamma EVENT dict containing both moneyline and spread child markets
        ev_dict = {
            "id": "ev_utah_min",
            "slug": "nhl-utah-min-2026-11-24",
            "seriesSlug": "nhl-2026",
            "title": "Utah vs. Wild",
            "tags": [{"slug": "sports"}, {"slug": "nhl"}],
            "endDate": "2026-11-25T04:00:00Z",
            "markets": [
                {
                    "id": "m_utah_ml",
                    "conditionId": "0xcond_utah",
                    "slug": "nhl-utah-min-2026-11-24",
                    "question": "Utah vs. Wild",
                    "sportsMarketType": "moneyline",
                    "outcomes": '["Utah", "Wild"]',
                    "clobTokenIds": '["tok_utah_11111111", "tok_wild_22222222"]',
                    "gameStartTime": self.start_iso,
                    "feesEnabled": True,
                    "feeType": "sports_fees_v3",
                },
                {
                    "id": "m_utah_sp",
                    "conditionId": "0xcond_utah_sp",
                    "slug": "nhl-utah-min-2026-11-24-spread",
                    "question": "Spread: Utah (-1.5)",
                    "sportsMarketType": "spreads",
                    "outcomes": '["Utah", "Wild"]',
                    "clobTokenIds": '["tok_sp_1", "tok_sp_2"]',
                },
            ],
        }

        # Stale & zero timestamp MUST be rejected
        self.assertEqual(evaluate_multisport_endgame_locks([ev_dict], [stale_game], now_ts=self.now_ts), [])
        self.assertEqual(evaluate_multisport_endgame_locks([ev_dict], [zero_ts_game], now_ts=self.now_ts), [])
        # Duplicate ambiguous games on board MUST be rejected
        self.assertEqual(evaluate_multisport_endgame_locks([ev_dict], [fresh_game, fresh_game], now_ts=self.now_ts), [])

        # Fresh single game MUST emit exact contract candidate
        cands = evaluate_multisport_endgame_locks([ev_dict], {"NHL": [fresh_game]}, now_ts=self.now_ts)
        self.assertEqual(len(cands), 1)
        c = cands[0]
        self.assertEqual(c["sleeve"], "SP2_NBA_ENDGAME_LOCK")
        self.assertEqual(c["sport"], "NHL")
        self.assertEqual(c["sport_tag"], "NHL")
        self.assertEqual(c["token_id"], "tok_utah_11111111")
        self.assertEqual(c["opp_token_id"], "tok_wild_22222222")
        self.assertEqual(c["side_label"], "YES")
        self.assertEqual(c["p_model"], 0.985)
        self.assertEqual(c["p_lock"], 0.985)
        self.assertEqual(c["margin"], 3)
        self.assertEqual(c["clock_sec"], 75.0)
        self.assertEqual(c["period"], 3)
        self.assertFalse(c["is_final"])
        self.assertEqual(c["fee_rate"], 0.05)

        # Sport allowlist & strict min_p_lock gates work cleanly
        self.assertEqual(
            evaluate_multisport_endgame_locks([ev_dict], {"NHL": [fresh_game]}, now_ts=self.now_ts, allowed_sports=("NBA", "NFL")),
            [],
        )
        self.assertEqual(
            evaluate_multisport_endgame_locks([ev_dict], {"NHL": [fresh_game]}, now_ts=self.now_ts, min_p_lock=0.993),
            [],
        )

    # ------------------------------------------------------------------
    # 7. 100% Backward Compatibility with Legacy NBA SP2 Functions
    # ------------------------------------------------------------------
    def test_10_legacy_nba_endgame_backward_compatibility(self) -> None:
        espn_nba = {
            "events": [
                _espn_event(
                    event_id="401_nba",
                    date_iso=self.start_iso,
                    state="in",
                    completed=False,
                    status_name="STATUS_IN_PROGRESS",
                    short_detail="0:35 - 4th",
                    period=4,
                    clock=35.0,
                    display_clock="0:35",
                    home_team={"displayName": "Boston Celtics", "shortDisplayName": "Celtics", "abbreviation": "BOS", "location": "Boston", "name": "Celtics"},
                    home_score=114,
                    away_team={"displayName": "Miami Heat", "shortDisplayName": "Heat", "abbreviation": "MIA", "location": "Miami", "name": "Heat"},
                    away_score=103,
                )
            ]
        }
        nba_board = parse_espn_nba_scoreboard(espn_nba)
        self.assertEqual(len(nba_board), 1)
        self.assertIsInstance(nba_board[0], LiveNbaGameState)
        tip_ts = nba_board[0].start_ts
        spec = NbaGameSpec(
            event_id="ev_nba_1",
            slug="nba-mia-bos-2026-11-24",
            title="Heat vs. Celtics",
            team_a="Heat",
            team_b="Celtics",
            tipoff_ts=tip_ts,
            settle_est_ts=tip_ts + 12000.0,
            margin_legs=[
                NbaOutcomeLeg("m1", "c1", "moneyline", "tok_h", "tok_c", 0, "YES", "Heat ML", "GT", 0.0),
                NbaOutcomeLeg("m1", "c1", "moneyline", "tok_c", "tok_h", 1, "NO", "Celtics ML", "LT", 0.0),
            ],
            total_legs=[
                NbaOutcomeLeg("m2", "c2", "totals", "tok_o", "tok_u", 0, "YES", "Over 214.5", "OVER", 214.5),
            ],
        )
        matched = match_nba_live_game(spec, nba_board)
        self.assertIsNotNone(matched)
        g_st, sc_a, sc_b = matched
        locks = evaluate_nba_endgame_locks(spec, g_st, sc_a, sc_b)
        labels = {x["leg"].display_label for x in locks}
        self.assertIn("Celtics ML", labels)
        self.assertIn("Over 214.5", labels)

        # verify_uma_against_nba_live still vetoes non-final games
        ok_live, reason_live = verify_uma_against_nba_live(
            {
                "question": "Heat vs. Celtics",
                "outcomes": '["Heat", "Celtics"]',
                "sportsMarketType": "moneyline",
                "gameStartTime": self.start_iso,
            },
            1,
            nba_board,
        )
        self.assertFalse(ok_live)
        self.assertEqual(reason_live, "NBA_GAME_NOT_FINAL_YET")

        # Also verify NBA works identically through evaluate_multisport_endgame_locks
        nba_multi = parse_espn_sport_scoreboard(espn_nba, "NBA", fetched_at_ts=self.now_ts)
        nba_mkt = _gamma_ml_market(
            market_id="m_nba_1",
            event_id="ev_nba_1",
            slug="nba-mia-bos-2026-11-24",
            series_slug="nba-2026",
            tags=["sports", "nba"],
            question="Heat vs. Celtics",
            outcomes=["Heat", "Celtics"],
            tokens=["tok_h", "tok_c"],
            game_start_iso=self.start_iso,
        )
        multi_locks = evaluate_multisport_endgame_locks([nba_mkt], nba_multi, now_ts=self.now_ts, min_p_lock=0.965)
        self.assertEqual(len(multi_locks), 1)
        self.assertEqual(multi_locks[0]["sport"], "NBA")
        self.assertEqual(multi_locks[0]["token_id"], "tok_c")
        self.assertGreaterEqual(multi_locks[0]["p_model"], 0.965)

    def test_11_red_team_status_nan_start_window_and_moneyline_suffix_guards(self) -> None:
        # 1. Aborted/paused ESPN statuses & shortened Q1 completed games MUST veto
        for bad_status in ("STATUS_POSTPONED", "STATUS_SUSPENDED", "STATUS_HALFTIME", "STATUS_END_PERIOD", "STATUS_DELAYED"):
            g_bad = LiveSportGameState(
                sport="NFL",
                event_id="g_bad_st",
                home_team="Green Bay Packers",
                away_team="Los Angeles Rams",
                home_abbr="GB",
                away_abbr="LAR",
                home_aliases=("packers", "green bay packers"),
                away_aliases=("rams", "los angeles rams"),
                home_score=34,
                away_score=10,
                period=4,
                clock_sec=60.0,
                state="in",
                completed=False,
                is_overtime=False,
                fetched_at_ts=self.now_ts,
                status_name=bad_status,
            )
            self.assertIsNone(evaluate_single_sport_game_endgame_prob(g_bad), f"Must veto {bad_status}")

        g_q1_aborted = LiveSportGameState(
            sport="NFL",
            event_id="g_q1_fin",
            home_team="Green Bay Packers",
            away_team="Los Angeles Rams",
            home_abbr="GB",
            away_abbr="LAR",
            home_aliases=("packers",),
            away_aliases=("rams",),
            home_score=14,
            away_score=0,
            period=1,
            clock_sec=0.0,
            state="post",
            completed=True,
            is_overtime=False,
            fetched_at_ts=self.now_ts,
        )
        self.assertIsNone(evaluate_single_sport_game_endgame_prob(g_q1_aborted))

        # 2. NaN / Inf fail-closed guards
        for bad_clk in (float("nan"), float("inf"), float("-inf"), -5.0):
            g_nan = LiveSportGameState(
                sport="NHL",
                event_id="g_nan",
                home_team="Edmonton Oilers",
                away_team="Vegas Golden Knights",
                home_abbr="EDM",
                away_abbr="VGK",
                home_aliases=("oilers",),
                away_aliases=("golden knights",),
                home_score=5,
                away_score=1,
                period=3,
                clock_sec=bad_clk,
                state="in",
                completed=False,
                is_overtime=False,
                fetched_at_ts=self.now_ts,
            )
            self.assertIsNone(evaluate_single_sport_game_endgame_prob(g_nan))
        g_ok = LiveSportGameState(
            sport="NFL",
            event_id="g_gb_la",
            home_team="Green Bay Packers",
            away_team="Los Angeles Rams",
            home_abbr="GB",
            away_abbr="LAR",
            home_aliases=("packers", "green bay packers"),
            away_aliases=("rams", "los angeles rams"),
            home_score=31,
            away_score=10,
            period=4,
            clock_sec=90.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=self.now_ts,
            start_ts=self.now_ts - 7200.0,
        )
        self.assertIsNone(evaluate_single_sport_game_endgame_prob(g_ok, min_p_lock=float("nan")))

        # 3. Trailing ": Moneyline" suffix in question matches cleanly; mismatched start_ts (>10h) vetoes
        mkt_suffix = _gamma_ml_market(
            market_id="m_gb_la_ml",
            event_id="ev_gb_la",
            slug="nfl-gb-la-2026-11-24",
            series_slug="nfl-2026",
            tags=["sports", "nfl"],
            question="NFL: Packers vs. Rams: Moneyline",
            outcomes=["Packers", "Rams"],
            tokens=["tok_gb", "tok_la"],
            game_start_iso=self.start_iso,
        )
        cands_suf = evaluate_multisport_endgame_locks([mkt_suffix], [g_ok], now_ts=self.now_ts)
        self.assertEqual(len(cands_suf), 1)
        self.assertEqual(cands_suf[0]["token_id"], "tok_gb")
        self.assertEqual(cands_suf[0]["p_model"], 0.990)

        mkt_wrong_day = _gamma_ml_market(
            market_id="m_gb_la_wrong_day",
            event_id="ev_gb_la_2",
            slug="nfl-gb-la-2026-12-01",
            series_slug="nfl-2026",
            tags=["sports", "nfl"],
            question="Packers vs. Rams",
            outcomes=["Packers", "Rams"],
            tokens=["tok_gb2", "tok_la2"],
            game_start_iso="2026-12-01T23:00:00Z",  # 7 days away -> outside +/-10h window!
        )
        self.assertIsNone(match_multisport_market_to_game(mkt_wrong_day, [g_ok], now_ts=self.now_ts))

        # Regression: Gamma `startDate` is market creation date (28d earlier), NOT game kickoff;
        # when `gameStartTime` is absent, use `startTime` (or 0.0) and NEVER reject via stale `startDate`!
        mkt_creation_start_date = _gamma_ml_market(
            market_id="m_gb_la_no_gst",
            event_id="ev_gb_la_3",
            slug="nfl-gb-la-2026-11-24",
            series_slug="nfl-2026",
            tags=["sports", "nfl"],
            question="Packers vs. Rams",
            outcomes=["Packers", "Rams"],
            tokens=["tok_gb3", "tok_la3"],
            game_start_iso="",
        )
        mkt_creation_start_date.pop("gameStartTime", None)
        mkt_creation_start_date["startDate"] = "2026-10-28T12:00:00Z"  # 28 days before game!
        mkt_creation_start_date["events"][0]["startDate"] = "2026-10-28T12:00:00Z"
        mkt_creation_start_date["events"][0]["startTime"] = self.start_iso
        cands_no_gst = evaluate_multisport_endgame_locks([mkt_creation_start_date], [g_ok], now_ts=self.now_ts)
        self.assertEqual(len(cands_no_gst), 1)
        self.assertEqual(cands_no_gst[0]["token_id"], "tok_gb3")
        # Also verify when BOTH `gameStartTime` and `startTime` are absent (only creation `startDate` present)
        mkt_creation_start_date["events"][0].pop("startTime", None)
        cands_only_created = evaluate_multisport_endgame_locks([mkt_creation_start_date], [g_ok], now_ts=self.now_ts)
        self.assertEqual(len(cands_only_created), 1)

        # 4. Live-verified NCAAB UL Monroe / Louisiana-Monroe + Miami (FL) vs Miami (OH) isolation
        cbb_parsed = parse_espn_sport_scoreboard(
            {
                "events": [
                    _espn_event(
                        event_id="cbb_ulm",
                        date_iso=self.start_iso,
                        state="post",
                        completed=True,
                        status_name="STATUS_FINAL",
                        short_detail="Final",
                        period=2,
                        clock=0.0,
                        display_clock="0:00",
                        home_team={"displayName": "UL Monroe Warhawks", "shortDisplayName": "UL Monroe", "abbreviation": "ULM", "location": "UL Monroe", "name": "Warhawks"},
                        home_score=74,
                        away_team={"displayName": "Houston Christian Huskies", "shortDisplayName": "Hou Christian", "abbreviation": "HCU", "location": "Houston Christian", "name": "Huskies"},
                        away_score=62,
                    ),
                    _espn_event(
                        event_id="cbb_mia_fl",
                        date_iso=self.start_iso,
                        state="post",
                        completed=True,
                        status_name="STATUS_FINAL",
                        short_detail="Final",
                        period=2,
                        clock=0.0,
                        display_clock="0:00",
                        home_team={"displayName": "Miami Hurricanes", "shortDisplayName": "Miami", "abbreviation": "MIA", "location": "Miami", "name": "Hurricanes"},
                        home_score=80,
                        away_team={"displayName": "TCU Horned Frogs", "shortDisplayName": "TCU", "abbreviation": "TCU", "location": "TCU", "name": "Horned Frogs"},
                        away_score=70,
                    ),
                ]
            },
            "NCAAB",
            fetched_at_ts=self.now_ts,
        )
        mkt_ulm = _gamma_ml_market(
            market_id="m_cbb_ulm",
            event_id="ev_cbb_ulm",
            slug="cbb-houbap-lamon-2026-11-24",
            series_slug="ncaa-cbb",
            tags=["sports", "basketball", "ncaa-basketball"],
            question="Houston Christian Huskies vs. Louisiana-Monroe Warhawks",
            outcomes=["Houston Christian Huskies", "Louisiana-Monroe Warhawks"],
            tokens=["tok_hcu", "tok_ulm"],
            game_start_iso=self.start_iso,
        )
        mkt_mia_fl = _gamma_ml_market(
            market_id="m_cbb_miafl",
            event_id="ev_cbb_miafl",
            slug="cbb-tcu-mia-2026-11-24",
            series_slug="ncaa-cbb",
            tags=["sports", "basketball", "ncaa-basketball"],
            question="TCU Horned Frogs vs. Miami (FL) Hurricanes",
            outcomes=["TCU Horned Frogs", "Miami (FL) Hurricanes"],
            tokens=["tok_tcu", "tok_miafl"],
            game_start_iso=self.start_iso,
        )
        mkt_mia_oh_trap = _gamma_ml_market(
            market_id="m_cbb_miaoh_trap",
            event_id="ev_cbb_miaoh",
            slug="cbb-tcu-miaoh-2026-11-24",
            series_slug="ncaa-cbb",
            tags=["sports", "basketball", "ncaa-basketball"],
            question="TCU Horned Frogs vs. Miami (OH) RedHawks",
            outcomes=["TCU Horned Frogs", "Miami (OH) RedHawks"],
            tokens=["tok_tcu2", "tok_miaoh"],
            game_start_iso=self.start_iso,
        )
        locks_cbb = evaluate_multisport_endgame_locks([mkt_ulm, mkt_mia_fl, mkt_mia_oh_trap], cbb_parsed, now_ts=self.now_ts)
        by_m = {c["market_id"]: c for c in locks_cbb}
        self.assertEqual(set(by_m.keys()), {"m_cbb_ulm", "m_cbb_miafl"})
        self.assertEqual(by_m["m_cbb_ulm"]["token_id"], "tok_ulm")
        self.assertEqual(by_m["m_cbb_miafl"]["token_id"], "tok_miafl")


if __name__ == "__main__":
    unittest.main()
