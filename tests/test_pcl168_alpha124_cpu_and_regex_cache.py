#!/usr/bin/env python3
from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

from src.polymarket_research import detectors_logical_and_specialized as dls
from src.polymarket_research import r3_pure_r0_models as r3
from src.polymarket_research import uma_nba_endgame_engine as eng
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon


def _mk_canon_market(
    mid: str,
    *,
    q: str,
    gl: str = "",
    desc: str = "",
    src: str = "https://www.binance.com",
    ev_id: str = "ev_168",
    ev_title: str = "BTC Price Hit",
    fee_bps: float = 0.0,
    start_ts: float = 0.0,
    end_ts: float = 0.0,
) -> dls.CanonicalBinaryMarket:
    now_s = time.time()
    return dls.CanonicalBinaryMarket(
        market_id=mid,
        condition_id=f"0xc_{mid}",
        event_id=ev_id,
        event_slug="slug-168",
        event_title=ev_title,
        market_slug=f"mkt-{mid}",
        question=q,
        group_item_title=gl,
        description=desc,
        resolution_source=src,
        resolved_by="0xResolver",
        yes_token_id=f"y_{mid}",
        no_token_id=f"n_{mid}",
        outcome_0_label="Yes",
        outcome_1_label="No",
        is_standard_yes_no=True,
        neg_risk=False,
        neg_risk_augmented=False,
        neg_risk_market_id="",
        is_other_outcome=False,
        is_placeholder_outcome=False,
        enable_order_book=True,
        accepting_orders=True,
        closed_or_archived=False,
        uma_resolution_status="",
        fee_rate_bps=fee_bps,
        fee_exponent=1.0,
        min_order_size=5.0,
        tick_size=0.01,
        start_ts=start_ts or (now_s - 3600.0),
        end_ts=end_ts or (now_s + 86400.0),
        end_date_iso="2027-01-31T23:59:59Z",
        sports_market_type="",
        sports_line=None,
        tags=(),
    )


def _mk_ms_event(
    *,
    ev_id: str = "ev_ms_1",
    sport_slug: str = "nba",
    team_a: str = "Lakers",
    team_b: str = "Celtics",
    series_slug: str = "nba-2026",
    include_subperiod: bool = True,
) -> dict:
    markets = [
        {
            "id": f"{ev_id}_ml",
            "conditionId": f"0xml_{ev_id}",
            "slug": f"{sport_slug}-lal-bos-2026-12-13",
            "question": f"{team_a} vs. {team_b}",
            "outcomes": [team_a, team_b],
            "clobTokenIds": [f"tml_y_{ev_id}", f"tml_n_{ev_id}"],
            "sportsMarketType": "moneyline",
            "negRisk": False,
        },
        {
            "id": f"{ev_id}_sp",
            "conditionId": f"0xsp_{ev_id}",
            "slug": f"{sport_slug}-lal-bos-2026-12-13-spread",
            "question": f"Spread: {team_a} (-4.5)",
            "groupItemTitle": f"{team_a} (-4.5)",
            "outcomes": [team_a, team_b],
            "clobTokenIds": [f"tsp_y_{ev_id}", f"tsp_n_{ev_id}"],
            "sportsMarketType": "spreads",
            "line": -4.5,
            "negRisk": False,
        },
        {
            "id": f"{ev_id}_tot",
            "conditionId": f"0xtot_{ev_id}",
            "slug": f"{sport_slug}-lal-bos-2026-12-13-total",
            "question": f"{team_a} vs. {team_b}: O/U 215.5",
            "outcomes": ["Over", "Under"],
            "clobTokenIds": [f"ttot_y_{ev_id}", f"ttot_n_{ev_id}"],
            "sportsMarketType": "totals",
            "line": 215.5,
            "negRisk": False,
        },
        {
            "id": f"{ev_id}_prop",
            "conditionId": f"0xprop_{ev_id}",
            "slug": f"{sport_slug}-lal-bos-2026-12-13-pts",
            "question": "LeBron James Points O/U 24.5",
            "outcomes": ["Over", "Under"],
            "clobTokenIds": [f"tprop_y_{ev_id}", f"tprop_n_{ev_id}"],
            "sportsMarketType": "player_points",
            "negRisk": False,
        },
    ]
    if include_subperiod:
        smt_sp = "first_period_moneyline" if sport_slug == "nhl" else "first_half_moneyline"
        lbl_sp = "1st Period Winner" if sport_slug == "nhl" else "1st Half Winner"
        markets.append(
            {
                "id": f"{ev_id}_sub",
                "conditionId": f"0xsub_{ev_id}",
                "slug": f"{sport_slug}-lal-bos-2026-12-13-sub",
                "question": f"{lbl_sp}: {team_a} vs. {team_b}",
                "outcomes": [team_a, team_b],
                "clobTokenIds": [f"tsub_y_{ev_id}", f"tsub_n_{ev_id}"],
                "sportsMarketType": smt_sp,
                "negRisk": False,
            }
        )
    return {
        "id": ev_id,
        "slug": f"{sport_slug}-lal-bos-2026-12-13",
        "title": f"{team_a} vs. {team_b}",
        "seriesSlug": series_slug,
        "tags": [{"slug": sport_slug}],
        "markets": markets,
    }


class TestPCL168Alpha124CpuAndRegexCache(unittest.TestCase):
    def test_01_detectors_tz_and_res_auth_cache_parity(self) -> None:
        cases = [
            (
                "Resolves per Binance BTCUSDT 1m candle close in ET before Jan 31, 2027 11:59 PM ET.",
                "Will BTC reach $110,000?",
                "https://www.binance.com",
                ("ET", "America/New_York"),
                "BINANCE|URL:binance.com",
            ),
            (
                "Israel Bank Holiday at 12:00 PM IST.",
                "Will TA-35 close higher?",
                "https://www.tase.co.il",
                ("IST_IL", "Asia/Jerusalem"),
                "URL:tase.co.il",
            ),
            (
                "Lucknow India NSE close at 3:30 PM IST.",
                "Will NIFTY close higher?",
                "https://www.nseindia.com",
                ("IST_IN", "Asia/Kolkata"),
                "URL:nseindia.com",
            ),
            (
                "Halifax Atlantic temperature by 4:00 PM AST.",
                "Temp AST?",
                "https://weather.gc.ca",
                ("AST_CA", "America/Halifax"),
                "URL:weather.gc.ca",
            ),
            (
                "Riyadh Saudi Arabia market close at 3:00 PM AST.",
                "Tadawul AST?",
                "https://www.saudiexchange.sa",
                ("AST_SA", "Asia/Riyadh"),
                "URL:saudiexchange.sa",
            ),
            (
                "UTC close at 12:00 ET and 16:00 UTC.",
                "Conflict?",
                "https://www.cmegroup.com",
                ("CONFLICTING_TZ_ET_UTC", "UTC"),
                "URL:cmegroup.com",
            ),
            (
                "Market resolves at local time.",
                "Local time only?",
                "",
                ("CONFLICTING_TZ_NONCANONICAL_TZ", "UTC"),
                "UNSPECIFIED_AUTHORITY",
            ),
        ]
        for idx, (desc, q, src, exp_tz, exp_res) in enumerate(cases):
            m = _mk_canon_market(f"tz_{idx}", q=q, desc=desc, src=src)
            for _ in range(3):
                self.assertEqual(dls.extract_timezone_signature(m), exp_tz, f"tz_case_{idx}")
                self.assertEqual(dls.extract_resolution_authority_signature(m), exp_res, f"res_case_{idx}")

    def test_02_r3_b3_cached_regex_helpers_parity(self) -> None:
        self.assertEqual(r3.b3_parse_barrier_direction("Will BTC reach $120,000?", "↑ $120,000"), "UP")
        self.assertEqual(r3.b3_parse_barrier_direction("Will BTC dip to $50,000?", "↓ $50,000"), "DOWN")
        self.assertIsNone(r3.b3_parse_barrier_direction("Will BTC close above $100,000?", "↑ $100,000"))
        self.assertIsNone(r3.b3_parse_barrier_direction("Will BTC reach $120,000 or $130,000?", ""))

        self.assertEqual(r3.b3_parse_pyth_close_direction("Will NVDA close above $160?", ">$160"), "UP")
        self.assertEqual(r3.b3_parse_pyth_close_direction("Will NVDA close below $120?", "<$120"), "DOWN")
        self.assertIsNone(r3.b3_parse_pyth_close_direction("Will NVDA close above $160 in London time BST?", ">$160"))

        self.assertIn("BTC", r3._b3_text_assets("Will Bitcoin (BTC) hit $100,000?"))
        self.assertTrue(r3._b3_4field_asset_ok("BTC", "BTC Price Hit", "Will BTC reach $110,000?", "↑ $110,000", "Binance BTCUSDT 1m candle"))
        self.assertFalse(r3._b3_4field_asset_ok("BTC", "BTC Price Hit", "Will ETH reach $5,000?", "↑ $5,000", "Binance ETHUSDT"))

        norm_desc = r3._b3_normalize_official_pm_desc(
            "Resolves Yes if BTC reaches target price by Dec 31, 2026 11:59 PM ET. Source: Binance BTCUSDT.",
            direction="UP",
        )
        self.assertIn("Binance BTCUSDT", norm_desc)
        self.assertTrue(r3._b3_has_bad_desc_or_title_clause("Resolves 50-50 if ambiguous.", "", ""))
        self.assertFalse(r3._b3_has_bad_desc_or_title_clause("Resolves via Binance BTCUSDT 1m candle high price.", "", ""))

    def test_03_uma_multisport_canon_and_precheck_vetoes(self) -> None:
        self.assertEqual(eng._canon_sport_team("N.C. State Wolfpack"), "nc state wolfpack")
        self.assertEqual(eng._canon_sport_team("Texas A&M Aggies"), "a and m aggies".replace("a ", "texas a "))
        self.assertEqual(eng._canon_sport_team("St. John's Red Storm"), "st johns red storm")
        self.assertEqual(eng._canon_sport_team("Café (W)"), "cafe w")
        self.assertEqual(eng._canon_sport_team(None), "")
        self.assertEqual(eng._canon_sport_team(0), "")

        ev = _mk_ms_event(ev_id="ev_tag", sport_slug="nba")
        ev_ctx = eng._build_multisport_event_context(ev)
        self.assertEqual(eng.infer_multisport_tag(ev["markets"][0], event=ev), "NBA")
        self.assertEqual(eng.infer_multisport_tag(ev["markets"][0], event=ev, _ev_ctx=ev_ctx), "NBA")

        # Excluded women's league / unsupported prefix fails closed with or without _ev_ctx
        ev_w = _mk_ms_event(ev_id="ev_wnba", sport_slug="wnba", series_slug="wnba-2026")
        ev_w_ctx = eng._build_multisport_event_context(ev_w)
        self.assertIsNone(eng.infer_multisport_tag(ev_w["markets"][0], event=ev_w, _ev_ctx=ev_w_ctx))

        # Cheap smt/negRisk vetoes must reject props and negRisk markets identically
        self.assertIsNone(eng._parse_multisport_moneyline_market(ev["markets"][3], event=ev, _ev_ctx=ev_ctx))
        self.assertIsNone(eng._parse_multisport_spread_or_total_market(ev["markets"][3], event=ev, _ev_ctx=ev_ctx))
        self.assertIsNone(eng._parse_multisport_subperiod_market(ev["markets"][3], event=ev, _ev_ctx=ev_ctx))
        nr_sp = dict(ev["markets"][1], negRisk=True)
        self.assertIsNone(eng._parse_multisport_spread_or_total_market(nr_sp, event=ev, _ev_ctx=ev_ctx))

    def test_04_uma_game_index_doubleheader_ambiguity_and_pre_fastpath(self) -> None:
        now = time.time()
        ev_nhl = _mk_ms_event(
            ev_id="ev_nhl",
            sport_slug="nhl",
            team_a="Oilers",
            team_b="Flames",
            series_slug="nhl-2026",
        )
        # Replace NBA total line with hockey valid total line & Q->P1 already set in _mk_ms_event
        ev_nhl["markets"][2]["line"] = 6.5

        g_pre = eng.LiveSportGameState(
            sport="NHL",
            event_id="nhl_pre",
            home_team="Edmonton Oilers",
            away_team="Calgary Flames",
            home_abbr="EDM",
            away_abbr="CGY",
            home_aliases=("edmonton oilers", "oilers"),
            away_aliases=("calgary flames", "flames"),
            home_score=0,
            away_score=0,
            period=1,
            clock_sec=1200.0,
            state="pre",
            completed=False,
            is_overtime=False,
            fetched_at_ts=now,
            start_ts=now + 7200.0,
        )
        # All-"pre" fastpath skips matching cleanly and returns []
        self.assertEqual(eng.evaluate_multisport_endgame_locks([ev_nhl], [g_pre], now_ts=now, include_spreads_totals=True), [])
        self.assertEqual(eng.evaluate_multisport_subperiod_clinch_locks([ev_nhl], [g_pre], now_ts=now), [])

        # Doubleheader ambiguity: one "post" + one fresh "pre" rematch with same teams within 10h MUST fail closed!
        g_post = eng.LiveSportGameState(
            sport="NHL",
            event_id="nhl_post",
            home_team="Edmonton Oilers",
            away_team="Calgary Flames",
            home_abbr="EDM",
            away_abbr="CGY",
            home_aliases=("edmonton oilers", "oilers"),
            away_aliases=("calgary flames", "flames"),
            home_score=5,
            away_score=1,
            period=3,
            clock_sec=0.0,
            state="post",
            completed=True,
            is_overtime=False,
            fetched_at_ts=now,
            start_ts=now - 10800.0,
            linescores_home={1: 3, 2: 1, 3: 1},
            linescores_away={1: 0, 2: 1, 3: 0},
        )
        self.assertEqual(eng.evaluate_multisport_endgame_locks([ev_nhl], [g_post, g_pre], now_ts=now), [])
        self.assertEqual(eng.evaluate_multisport_subperiod_clinch_locks([ev_nhl], [g_post, g_pre], now_ts=now), [])

        # Without ambiguous rematch, unambiguous g_post resolves both ML + P1 subperiod cleanly
        res_ml = eng.evaluate_multisport_endgame_locks([ev_nhl], [g_post], now_ts=now, include_spreads_totals=True)
        res_sub = eng.evaluate_multisport_subperiod_clinch_locks([ev_nhl], [g_post], now_ts=now)
        self.assertGreaterEqual(len(res_ml), 1)
        self.assertEqual(len(res_sub), 1)
        self.assertEqual(res_sub[0]["subperiod"], "P1")

        # Synthetic halftime state="" (without "in"/"post") must still resolve completed Q1/1H subperiods
        ev_nba_ht = _mk_ms_event(ev_id="ev_nba_ht", sport_slug="nba", team_a="Nuggets", team_b="Suns", series_slug="nba-2026")
        g_ht = eng.LiveSportGameState(
            sport="NBA", event_id="nba_ht", home_team="Denver Nuggets", away_team="Phoenix Suns",
            home_abbr="DEN", away_abbr="PHX", home_aliases=("denver nuggets", "nuggets"), away_aliases=("phoenix suns", "suns"),
            home_score=60, away_score=50, period=2, clock_sec=0.0, state="", completed=False, is_overtime=False,
            is_halftime=True, fetched_at_ts=now, start_ts=now - 3600.0,
            linescores_home={1: 30, 2: 30}, linescores_away={1: 25, 2: 25},
        )
        res_ht = eng.evaluate_multisport_subperiod_clinch_locks([ev_nba_ht], [g_ht], now_ts=now)
        self.assertEqual(len(res_ht), 1)

    def test_05_preparsed_cache_parity_mutation_safety_and_speedup(self) -> None:
        now = time.time()
        ev_nfl = _mk_ms_event(
            ev_id="ev_nfl_1",
            sport_slug="nfl",
            team_a="Chiefs",
            team_b="Bills",
            series_slug="nfl-2026",
        )
        ev_nfl["markets"][2]["question"] = "Chiefs vs. Bills: O/U 47.5"
        ev_nfl["markets"][2]["line"] = 47.5
        events = [ev_nfl] + [
            _mk_ms_event(ev_id=f"ev_pad_{i}", sport_slug="ncaab", team_a=f"Alpha {i}", team_b=f"Beta {i}", series_slug="cbb-2026")
            for i in range(45)
        ]
        g_nfl = eng.LiveSportGameState(
            sport="NFL",
            event_id="g_nfl_1",
            home_team="Kansas City Chiefs",
            away_team="Buffalo Bills",
            home_abbr="KC",
            away_abbr="BUF",
            home_aliases=("kansas city chiefs", "chiefs"),
            away_aliases=("buffalo bills", "bills"),
            home_score=31,
            away_score=17,
            period=4,
            clock_sec=0.0,
            state="post",
            completed=True,
            is_overtime=False,
            fetched_at_ts=now,
            start_ts=now - 12000.0,
            linescores_home={1: 14, 2: 7, 3: 3, 4: 7},
            linescores_away={1: 0, 2: 10, 3: 7, 4: 0},
        )
        sp2_cache = {}
        r041_cache = {}
        ref_sp2 = eng.evaluate_multisport_endgame_locks(events, [g_nfl], now_ts=now, include_spreads_totals=True)
        got_sp2 = eng.evaluate_multisport_endgame_locks(events, [g_nfl], now_ts=now, include_spreads_totals=True, preparsed_cache=sp2_cache)
        ref_sub = eng.evaluate_multisport_subperiod_clinch_locks(events, [g_nfl], now_ts=now)
        got_sub = eng.evaluate_multisport_subperiod_clinch_locks(events, [g_nfl], now_ts=now, preparsed_cache=r041_cache)
        self.assertEqual(got_sp2, ref_sp2)
        self.assertEqual(got_sub, ref_sub)
        self.assertEqual(len(ref_sp2), 3)  # ML + spread -4.5 + total > 47.5 (31+17=48)
        self.assertEqual(len(ref_sub), 1)  # 1H winner (21 > 10)

        # Warm repeat poll uses preparsed_cache and matches identically
        got_sp2_warm = eng.evaluate_multisport_endgame_locks(events, [g_nfl], now_ts=now, include_spreads_totals=True, preparsed_cache=sp2_cache)
        got_sub_warm = eng.evaluate_multisport_subperiod_clinch_locks(events, [g_nfl], now_ts=now, preparsed_cache=r041_cache)
        self.assertEqual(got_sp2_warm, ref_sp2)
        self.assertEqual(got_sub_warm, ref_sub)

        # Toggling include_spreads_totals with same preparsed_cache must never leak spread/total into ML-only call
        ml_only = eng.evaluate_multisport_endgame_locks(events, [g_nfl], now_ts=now, include_spreads_totals=False, preparsed_cache=sp2_cache)
        self.assertEqual(len(ml_only), 1)
        self.assertEqual(ml_only[0]["market_kind"], "moneyline")

        # In-place mutation of closed / acceptingOrders / umaResolutionStatus invalidates cache immediately
        ev_nfl["markets"][0]["closed"] = True
        ev_nfl["markets"][4]["umaResolutionStatus"] = "disputed"
        self.assertEqual(eng.evaluate_multisport_endgame_locks(events, [g_nfl], now_ts=now, include_spreads_totals=False, preparsed_cache=sp2_cache), [])
        self.assertEqual(eng.evaluate_multisport_subperiod_clinch_locks(events, [g_nfl], now_ts=now, preparsed_cache=r041_cache), [])

    def test_06_alpha124_chunked_discovery_and_per_discovery_cache_reset(self) -> None:
        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.entered_keys = set()
        d.inflight_keys = set()
        d.last_discovery_ts = 12345.0
        d._gamma_order_version_cache = {}
        d.nba_games = {}
        d.single_scan = False
        d.last_multisport_sp2_espn_ts = time.time()
        d.multisport_sp2_events = {"ev_1": ("NBA", _mk_ms_event(ev_id="ev_1"))}
        d.nba_raw_subperiod_events = {}
        d.live_nba_board = []
        d.live_multisport_sp2_boards = {
            "NBA": [
                eng.LiveSportGameState(
                    sport="NBA",
                    event_id="g_pre_1",
                    home_team="Lakers",
                    away_team="Celtics",
                    home_abbr="LAL",
                    away_abbr="BOS",
                    home_aliases=("lakers",),
                    away_aliases=("celtics",),
                    home_score=0,
                    away_score=0,
                    period=1,
                    clock_sec=720.0,
                    state="pre",
                    completed=False,
                    is_overtime=False,
                    fetched_at_ts=d.last_multisport_sp2_espn_ts,
                    start_ts=d.last_multisport_sp2_espn_ts + 3600.0,
                )
            ]
        }

        ver_calls = []

        def _fake_ver(evs):
            ver_calls.append(len(evs))

        async def _run_polls():
            d._record_gamma_order_versions = _fake_ver
            for _ in range(3):
                await d._scan_multisport_sp2_endgame_locks([], d.last_multisport_sp2_espn_ts)
            self.assertEqual(ver_calls, [1], "Order version recorder must run once per discovery generation")
            d.__dict__["_ms_order_ver_gen"] = None
            await d._scan_multisport_sp2_endgame_locks([], d.last_multisport_sp2_espn_ts)
            self.assertEqual(ver_calls, [1, 1])

        asyncio.run(_run_polls())

        # Verify discover_hit_price_events_by_tag chunk parity (chunks of 10 == full sequence)
        hit_evs = [
            {
                "id": f"ev_nv_{i}",
                "slug": f"nvda-hit-price-{i}",
                "title": "What price will NVIDIA (NVDA) hit in January?",
                "tags": [{"slug": "hit-price"}],
                "startDate": "2026-12-01T00:00:00Z",
                "endDate": "2027-01-31T23:59:59Z",
                "markets": [
                    {
                        "id": f"nvm_{i}",
                        "conditionId": f"0xnv{i}",
                        "question": f"Will NVDA reach ${150 + i}?",
                        "groupItemTitle": f"↑ ${150 + i}",
                        "clobTokenIds": [f"ynv{i}", f"nnv{i}"],
                    }
                ],
            }
            for i in range(25)
        ]
        full = r3.discover_hit_price_events_by_tag(hit_evs)
        chunked = []
        seen = set()
        for ci in range(0, len(hit_evs), 10):
            for r in r3.discover_hit_price_events_by_tag(hit_evs[ci : ci + 10], existing_market_ids=seen):
                seen.add(r.market_id)
                chunked.append(r)
        self.assertEqual([(r.market_id, r.strike) for r in chunked], [(r.market_id, r.strike) for r in full])

    def test_07_manifest_and_pure_lf_invariants(self) -> None:
        from scripts import deploy_polymarket_live as dpl

        rel = "tests/test_pcl168_alpha124_cpu_and_regex_cache.py"
        self.assertIn(rel, dpl.DEPLOY_MANIFEST)
        self.assertIn(rel, dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        root = Path(__file__).resolve().parent.parent
        for f_rel in (
            "src/polymarket_research/detectors_logical_and_specialized.py",
            "src/polymarket_research/r3_pure_r0_models.py",
            "src/polymarket_research/uma_nba_endgame_engine.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            rel,
        ):
            raw = (root / f_rel).read_bytes()
            self.assertNotIn(b"\r", raw, f"CRLF found in {f_rel}")


if __name__ == "__main__":
    unittest.main()
