"""Coverage-expansion regression tests (2026-11-30): T2B multi-league + 3-way soccer, T2C bucket/strike
parsing, T3A station/candidate selection, arena settlement rotation, P3 watchlist round-robin."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
from pathlib import Path
import tempfile
import time
import unittest

from scripts.barbell_shadow_arena import (
    BarbellShadowArena,
    _SLIM_MARKET_KEYS,
    match_game_to_event_title,
    parse_crypto_range_question,
    parse_crypto_strike_question,
    parse_espn_devigged_moneyline,
    parse_game_start_ts,
    resolve_sports_outcome0_sharp_prob,
    select_crypto_iv_candidate_markets,
    select_us_weather_candidate_markets,
    split_matchup_title,
    team_label_matches,
)
from src.directional_alpha.barbell_shadow_strategies import (
    HRRR_US_STATIONS,
    L2BookSnapshot,
    devig_multi_way_power,
    evaluate_t2c_deribit_iv_crypto_no,
    lognormal_range_expiry_prob,
)


def _mk_book(tid: str, bid: float, ask: float, sz: float = 200.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=[(bid, sz), (max(0.01, bid - 0.01), sz)],
        asks=[(ask, sz), (min(0.99, ask + 0.01), sz)],
        ts=1_795_900_000.0,
    )


def _game(home_al, away_al, *, three_way=False, p_home=0.55, p_away=None, p_draw=None, league="NBA"):
    return {
        "league": league,
        "event_id": f"{league}_1",
        "game_state": "PREGAME",
        "start_ts": 0.0,
        "home_short": home_al[0],
        "home_name": home_al[1],
        "away_short": away_al[0],
        "away_name": away_al[1],
        "home_aliases": list(home_al),
        "away_aliases": list(away_al),
        "three_way": three_way,
        "p_home": p_home,
        "p_away": p_away,
        "p_draw": p_draw,
    }


class TestT2BMultiLeagueCoverage(unittest.TestCase):
    def test_three_way_devig_and_espn_soccer_parse(self) -> None:
        dv = devig_multi_way_power((0.4255, 0.3333, 0.2857))
        self.assertIsNotNone(dv)
        self.assertAlmostEqual(sum(dv), 1.0, places=4)
        # Overround outside [0.98, 1.12] is rejected exactly like the two-way method
        self.assertIsNone(devig_multi_way_power((0.5, 0.4, 0.3)))
        o0 = {
            "homeTeamOdds": None, "awayTeamOdds": None, "drawOdds": {"moneyLine": 250},
            "moneyline": {"home": {"close": {"odds": "+135"}}, "away": {"close": {"odds": "+200"}}},
        }
        ph, pa, pd = parse_espn_devigged_moneyline(o0, three_way=True)
        self.assertIsNotNone(ph)
        self.assertAlmostEqual(ph + pa + pd, 1.0, places=3)
        self.assertGreater(ph, pa)
        # Two-way parse on the same block (no draw) would be rejected by the vig band (sum ~0.76)
        self.assertEqual(parse_espn_devigged_moneyline(o0, three_way=False), (None, None, None))
        # "OFF" lines never produce a probability
        off = {"moneyline": {"home": {"close": {"odds": "OFF"}}, "away": {"close": {"odds": "OFF"}}}}
        self.assertEqual(parse_espn_devigged_moneyline(off, three_way=False), (None, None, None))

    def test_exact_title_matching_blocks_college_namesake_collisions(self) -> None:
        g_kansas = _game(("Kansas", "Kansas Jayhawks", "Kansas", "Jayhawks"), ("Iowa", "Iowa Hawkeyes", "Iowa", "Hawkeyes"), league="NCAAB")
        self.assertTrue(match_game_to_event_title("Kansas Jayhawks vs. Iowa Hawkeyes", g_kansas))
        self.assertTrue(match_game_to_event_title("Iowa vs. Kansas", g_kansas))
        # Kansas State vs Iowa State must NOT match Kansas vs Iowa (old substring logic did)
        self.assertFalse(match_game_to_event_title("Kansas State Wildcats vs. Iowa State Cyclones", g_kansas))
        g_nba = _game(("Lakers", "Los Angeles Lakers", "Los Angeles", "Lakers"), ("Rockets", "Houston Rockets", "Houston", "Rockets"))
        self.assertTrue(match_game_to_event_title("Lakers vs. Rockets", g_nba))
        self.assertFalse(match_game_to_event_title("Lakers vs. Rockets - More Markets: 1H", _game(("Clippers", "LA Clippers"), ("Rockets", "Houston Rockets"))))
        # UConn alias canonicalization (ESPN `UConn Huskies` vs Polymarket `Connecticut Huskies`)
        self.assertTrue(team_label_matches("Connecticut Huskies", ["UConn", "UConn Huskies"]))
        self.assertEqual(split_matchup_title("AFC Bournemouth vs. Brighton & Hove Albion FC"), ("AFC Bournemouth", "Brighton & Hove Albion FC"))

    def test_soccer_club_token_matching_and_three_way_polarity(self) -> None:
        g = _game(
            ("Bournemouth", "AFC Bournemouth", "AFC Bournemouth", "AFC Bournemouth"),
            ("Brighton", "Brighton & Hove Albion", "Brighton & Hove Albion", "Brighton & Hove Albion"),
            three_way=True, p_home=0.40, p_away=0.33, p_draw=0.27, league="EPL",
        )
        self.assertTrue(match_game_to_event_title("AFC Bournemouth vs. Brighton & Hove Albion FC", g))
        kw = dict(home_short=g["home_short"], home_name=g["home_name"], away_short=g["away_short"], away_name=g["away_name"],
                  p_home=0.40, p_away=0.33, home_aliases=g["home_aliases"], away_aliases=g["away_aliases"], three_way=True)
        r_h = resolve_sports_outcome0_sharp_prob(outcomes=["Yes", "No"], question="Will AFC Bournemouth win on 2026-12-02?", **kw)
        r_a = resolve_sports_outcome0_sharp_prob(outcomes=["Yes", "No"], question="Will Brighton & Hove Albion FC win on 2026-12-02?", **kw)
        self.assertAlmostEqual(r_h[0], 0.40, places=6)
        # Away-win is the de-vigged p_away (0.33), NOT 1 - p_home (0.60) which would absorb the draw
        self.assertAlmostEqual(r_a[0], 0.33, places=6)
        self.assertIsNone(resolve_sports_outcome0_sharp_prob(
            outcomes=["Yes", "No"], question="Will AFC Bournemouth vs. Brighton & Hove Albion FC end in a draw?", **kw))
        # Two-team "Game Winner" labels are ambiguous in draw-possible sports -> rejected
        self.assertIsNone(resolve_sports_outcome0_sharp_prob(
            outcomes=["AFC Bournemouth", "Brighton & Hove Albion FC"], question="Game Winner", **kw))
        # 3-way without p_away is refused outright
        kw_bad = dict(kw, p_away=None)
        self.assertIsNone(resolve_sports_outcome0_sharp_prob(outcomes=["Yes", "No"], question="Will AFC Bournemouth win on 2026-12-02?", **kw_bad))

    def test_arena_cycle_trades_only_full_game_moneyline_and_emits_neg_risk(self) -> None:
        self.assertIn("negRisk", _SLIM_MARKET_KEYS)
        self.assertIn("sportsMarketType", _SLIM_MARKET_KEYS)
        now = time.time()
        g = _game(("Spurs", "San Antonio Spurs", "San Antonio", "Spurs"), ("Bucks", "Milwaukee Bucks", "Milwaukee", "Bucks"), p_home=0.62)
        g["start_ts"] = now + 6 * 3600.0
        mk = lambda mid, q, smt: {
            "id": mid, "question": q, "conditionId": f"c_{mid}", "outcomes": '["Spurs", "Bucks"]',
            "clobTokenIds": f'["{mid}_y", "{mid}_n"]', "volumeNum": 300000.0, "feesEnabled": True,
            "feeType": "sports_fees_v3", "sportsMarketType": smt, "negRisk": False,
        }
        sports_events = [{
            "id": "ev_sb", "title": "Spurs vs. Bucks",
            "markets": [mk("ml", "Spurs vs. Bucks", "moneyline"), mk("h2", "Spurs vs. Bucks: 2H Moneyline", "second_half_moneyline")],
        }]
        books = {
            "ml_y": _mk_book("ml_y", 0.52, 0.53, sz=500.0), "ml_n": _mk_book("ml_n", 0.47, 0.48, sz=500.0),
            "h2_y": _mk_book("h2_y", 0.52, 0.53, sz=500.0), "h2_n": _mk_book("h2_n", 0.47, 0.48, sz=500.0),
        }
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now, top_events=[], newest_markets=[], disputed_markets=[], books=books,
                deribit_snap={}, espn_games=[g], xtracker_windows=[], hrrr_max_c={}, reward_pools={},
                clob_delays={}, sports_events=sports_events,
            )
            tr = arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
            mids = {p.get("market_id") for p in tr["open_positions"].values()} | {q.get("market_id") for q in tr["resting_quotes"].values()}
            self.assertIn("ml", mids)
            self.assertNotIn("h2", mids)  # 2H moneyline blocked by sportsMarketType gate
            sig_p = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_p.exists())
            sigs = [json.loads(x) for x in sig_p.read_text(encoding="utf-8").splitlines() if x.strip()]
            self.assertTrue(all(s["market_id"] == "ml" for s in sigs))

    def test_game_start_ts_parse(self) -> None:
        self.assertGreater(parse_game_start_ts("2026-12-01 00:00:00+00"), 1.7e9)
        self.assertEqual(parse_game_start_ts(""), 0.0)


class TestT2CAndT3ACoverage(unittest.TestCase):
    def test_crypto_parsers(self) -> None:
        self.assertEqual(
            parse_crypto_range_question("Will the price of Bitcoin be between $86,000 and $88,000 on December 1?"),
            ("BTC", 86000.0, 88000.0),
        )
        self.assertIsNone(parse_crypto_range_question("Will the price of Bitcoin be above $86,000 on December 1?"))
        lt = parse_crypto_strike_question("Will the price of Bitcoin be less than $50,000 on December 1?")
        self.assertEqual(lt, ("BTC", 50000.0, "DOWN", True))
        gt = parse_crypto_strike_question("Will the price of Bitcoin be greater than $68,000 on December 1?")
        self.assertEqual(gt, ("BTC", 68000.0, "UP", True))
        # Unchanged legacy behaviour
        self.assertEqual(parse_crypto_strike_question("Will Bitcoin hit $90,000 by Dec 5?"), ("BTC", 90000.0, "UP", False))
        self.assertEqual(parse_crypto_strike_question("Will Bitcoin dip to $56,000 on November 29?"), ("BTC", 56000.0, "DOWN", False))

    def test_range_model_is_conservative_and_used_for_buckets(self) -> None:
        # Far-tail bucket: YES prob tiny; spot-bracketing bucket: YES prob materially larger
        p_tail = lognormal_range_expiry_prob(spot=90000.0, strike_lo=60000.0, strike_hi=62000.0, iv_annual=0.5, tte_days=3.0)
        p_atm = lognormal_range_expiry_prob(spot=90000.0, strike_lo=89000.0, strike_hi=91000.0, iv_annual=0.5, tte_days=3.0)
        self.assertLess(p_tail, 0.01)
        self.assertGreater(p_atm, 0.10)
        nb = _mk_book("n", 0.90, 0.91, sz=400.0)
        c_tail = evaluate_t2c_deribit_iv_crypto_no(
            market_id="b1", asset="BTC", question="between $60k and $62k", spot=90000.0, strike=60000.0, strike_hi=62000.0,
            iv_annual=0.5, tte_days=3.0, direction="UP", is_expiry_digital=True, no_book=nb, volume_usd=50000.0,
            fees_enabled=True, fee_type="crypto_fees", nav_usd=1000.0,
        )
        self.assertIsNotNone(c_tail)
        self.assertEqual(c_tail["strike_hi"], 62000.0)
        c_atm = evaluate_t2c_deribit_iv_crypto_no(
            market_id="b2", asset="BTC", question="between $89k and $91k", spot=90000.0, strike=89000.0, strike_hi=91000.0,
            iv_annual=0.5, tte_days=3.0, direction="UP", is_expiry_digital=True, no_book=nb, volume_usd=50000.0,
            fees_enabled=True, fee_type="crypto_fees", nav_usd=1000.0,
        )
        self.assertIsNone(c_atm)

    def test_candidate_selectors(self) -> None:
        now = time.time()
        end_3d = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 3 * 86400))
        raw_crypto = [{
            "id": "e1", "title": "Bitcoin price on December 1?",
            "markets": [
                {"id": "k1", "question": "Will the price of Bitcoin be between $60,000 and $62,000 on December 1?", "endDate": end_3d,
                 "outcomePrices": '["0.05", "0.95"]', "outcomes": '["Yes", "No"]', "clobTokenIds": '["a", "b"]', "volumeNum": 9000},
                {"id": "k2", "question": "Will the price of Bitcoin be between $90,000 and $92,000 on December 1?", "endDate": end_3d,
                 "outcomePrices": '["0.45", "0.55"]', "outcomes": '["Yes", "No"]', "clobTokenIds": '["c", "d"]', "volumeNum": 9000},
                {"id": "k3", "question": "Will Solana reach $300 by Dec 3?", "endDate": end_3d,
                 "outcomePrices": '["0.05", "0.95"]', "outcomes": '["Yes", "No"]', "clobTokenIds": '["e", "f"]', "volumeNum": 9000},
            ],
        }]
        sel = select_crypto_iv_candidate_markets(raw_crypto, now)
        self.assertEqual([m["id"] for m in sel], ["k1"])
        self.assertEqual(sel[0]["_event_id"], "e1")
        raw_wx = [
            {"id": "w1", "title": "Highest temperature in Houston on December 1?", "markets": [
                {"id": "h1", "question": "Will the highest temperature in Houston be between 60-61°F on December 1?",
                 "outcomePrices": '["0.10", "0.90"]', "outcomes": '["Yes", "No"]', "clobTokenIds": '["x", "y"]'},
                {"id": "h2", "question": "Will the highest temperature in Houston be between 70-71°F on December 1?",
                 "outcomePrices": '["0.0005", "0.9995"]', "outcomes": '["Yes", "No"]', "clobTokenIds": '["x2", "y2"]'}]},
            {"id": "w2", "title": "Highest temperature in Seoul (Incheon) on December 1?", "markets": [
                {"id": "s1", "question": "Will the highest temperature in Seoul be 5°C on December 1?",
                 "outcomePrices": '["0.10", "0.90"]', "outcomes": '["Yes", "No"]', "clobTokenIds": '["s", "t"]'}]},
            {"id": "w3", "title": "Lowest temperature in Houston on December 1?", "markets": [
                {"id": "l1", "question": "Will the lowest temperature in Houston be between 40-41°F on December 1?",
                 "outcomePrices": '["0.10", "0.90"]', "outcomes": '["Yes", "No"]', "clobTokenIds": '["l", "m"]'}]},
        ]
        self.assertEqual([m["id"] for m in select_us_weather_candidate_markets(raw_wx)], ["h1"])

    def test_station_grid_matches_polymarket_resolution_sources(self) -> None:
        self.assertIn("KDAL", HRRR_US_STATIONS)
        self.assertNotIn("KDFW", HRRR_US_STATIONS)
        self.assertIn("KHOU", HRRR_US_STATIONS)
        self.assertIn("KAUS", HRRR_US_STATIONS)
        self.assertNotIn("KMIA", HRRR_US_STATIONS)


class TestArenaSettlementRotation(unittest.TestCase):
    def test_zero_fee_ladder_selector_and_s4a_retired(self) -> None:
        import scripts.barbell_shadow_arena as A
        self.assertFalse(A.S4A_RETIRED_STRUCTURAL)
        now = time.time()
        iso = lambda d: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + d * 86400))
        mk = lambda i, d, fees=False: {"id": f"r{i}", "question": f"by {d}d?", "endDate": iso(d), "feesEnabled": fees,
                                        "clobTokenIds": f'["y{i}", "n{i}"]', "outcomes": '["Yes", "No"]', "volumeNum": 9000}
        evs = [
            {"id": "L1", "title": "Netanyahu out by...?", "markets": [mk(1, 10), mk(2, 20), mk(3, 30), mk(4, 40, fees=True)]},
            {"id": "L2", "title": "Ceasefire continues through...?", "markets": [mk(5, 10), mk(6, 20), mk(7, 30)]},
            {"id": "L3", "title": "Putin out by...?", "markets": [mk(8, 10), mk(9, 10), mk(10, 30)]},
        ]
        sel = A.select_zero_fee_deadline_ladder_events(evs, now)
        self.assertEqual([e["id"] for e in sel], ["L1"])
        self.assertEqual([m["id"] for m in sel[0]["markets"]], ["r1", "r2", "r3"])

    def test_settlement_fetch_budget_rotates_and_skips_cached(self) -> None:
        import scripts.barbell_shadow_arena as A
        fetched = []
        orig = A._http_json
        A._http_json = lambda url, **kw: fetched.append(url) or {}
        try:
            with tempfile.TemporaryDirectory() as td:
                arena = A.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
                tr = arena.state["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]
                for i in range(45):
                    tr["open_positions"][f"p{i}"] = {"market_id": f"m{i:02d}", "side": "NO"}
                arena._settle_open_positions(time.time(), {"m00": {"closed": False}})
                self.assertEqual(len(fetched), 30)
                self.assertFalse(any(u.endswith("/m00") for u in fetched))
                first = set(fetched)
                fetched.clear()
                arena.state["cycle_count"] = 1
                arena._settle_open_positions(time.time(), {"m00": {"closed": False}})
                self.assertTrue(set(fetched) - first)  # rotation reaches previously-starved markets
        finally:
            A._http_json = orig


class TestP3WatchlistRoundRobin(unittest.TestCase):
    def test_watchlist_interleaves_tags_instead_of_politics_first(self) -> None:
        import asyncio
        from src.directional_alpha.shadow_runner import DirectionalShadowRunner, ShadowConfig

        def _ev(tag: str, i: int, liq: float) -> dict:
            return {
                "id": f"{tag}_ev{i}", "title": f"{tag} event {i}",
                "markets": [{
                    "id": f"{tag}_m{i}_{j}", "active": True, "closed": False, "question": f"{tag} q{i}-{j}?",
                    "clobTokenIds": json.dumps([f"{tag}{i}{j}y", f"{tag}{i}{j}n"]), "volumeNum": 50000.0,
                    "liquidityNum": liq + j, "volume24hr": 1000.0,
                } for j in range(2)],
            }

        payloads = [[_ev(f"t{k}", i, 100.0 * (k + 1) + i) for i in range(30)] for k in range(8)]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            runner = DirectionalShadowRunner(config=ShadowConfig(db_path=Path(td) / "s.db", max_tracked_markets=40), strategies=[])

            async def _fake_many(urls):
                return payloads[: len(urls)]

            runner._http_get_many_json = _fake_many  # type: ignore[assignment]
            wl = asyncio.run(runner.discover_live_watchlist(limit=40))
            try:
                runner._conn.close()
            except Exception:
                pass
        self.assertEqual(len(wl), 40)
        tags = {m["market_id"].split("_")[0] for m in wl}
        self.assertEqual(len(tags), 8)  # every tag represented (old loop: only t0 / t1)


if __name__ == "__main__":
    unittest.main()
