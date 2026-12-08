#!/usr/bin/env python3
"""
Unit & adversarial tests for `PCL-099` (`PLUMBING_0_PARAM` — In-Play `T5B` Open-Position
Fair-Prob Continuity, Active Live-Position Pinning in `BarbellShadowArena` Fast-Refresh &
`barbell_live_fair_probs.json`, and Coalesced `[V14 SCENARIO_WALL_REJECTED]` Log Throttling):
  1. `_eval_t5b_kalshi_macro_and_maker` keeps `barbell_live_fair_probs.json` fresh across all 4
     kickoff-gated domains (Sports ML, Sports Spreads/Totals, Esports BO3 ML, Player Props) when
     a game crosses `T-180s` or enters `LIVE` strictly for `market_id in live_open_mids` (even
     without Polymarket CLOB books hydrated), while emitting ZERO shadow/live entries or quotes,
     skipping non-open in-play markets, skipping `FINAL`/`POST` and `>12h` stale games, and
     rejecting wide `>5c` Kalshi spreads.
  2. `fetch_gamma_esports_bo3_events(..., pinned_market_ids=...)` retains active live-position
     BO3/BO5 events past `max_events`/`include_inplay_max` or `_ml_done`/`_m2_done`, tags late
     in-play overflow with `_pinned_fair_prob_only=True` (skipped by `T5H`/`T7A`), and preserves
     identical default behavior when `pinned_market_ids=None`.
  3. `_load_live_open_market_and_token_ids` `(mtime_ns, size, ino)` memoization, invalidation,
     corrupt-JSON fail-soft, and hermetic temp-dir isolation; `_pin_markets_by_ids` /
     `_pin_events_by_market_ids`; `_persist_live_fair_probs` priority pinning above the 500-market
     cap; `run_live_fast_refresh` prepending `live_open_tokens` ahead of `[:650]` truncation.
  4. `_should_log_scenario_wall_rejection` coalescing identical portfolio-wide factor-cap vetoes
     across many markets to once per `600s`, logging immediately when `proj`/`cap` changes,
     preserving per-market keys for non-portfolio vetoes, and bounding cache `<= 256` (`D-010`).
  5. `DEPLOY_MANIFEST`, `LOCAL_DEPLOYED_MODELS_QA_GATE`, pure LF (`0` CRLF), byte-identical
     `POLICY_CHANGE_LEDGER.md` mirror, and `PermissionGate.inspect_candidate_diff == (True, [])`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401,E402

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import deploy_polymarket_live as deploy_mod  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research import graduated_tournament_live_executor as gtle  # noqa: E402


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ymd(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


class TestPCL099T5bInplayFairProbsOpenPinAndSwLog(unittest.TestCase):
    def test_01_t5b_inplay_fair_probs_recorded_strictly_for_live_open_zero_entries(self) -> None:
        now_ts = datetime(2026, 12, 8, 3, 30, 0, tzinfo=timezone.utc).timestamp()
        gs_live = now_ts - 3600.0        # started 1h ago (in-play)
        gs_imminent = now_ts + 60.0      # T-60s (< 180s entry gate, still PREGAME)
        gs_old = now_ts - 13.0 * 3600.0  # > 12h old -> must NOT record
        d_ymd = _ymd(gs_live)

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            live_st = td / "live_harvester_state.json"
            live_st.write_text(
                json.dumps({
                    "active_positions": {
                        "p1": {"market_id": "M_NBA_ML_OPEN", "token_id": "T_ML_Y"},
                        "p2": {"market_id": "M_NBA_TOT_OPEN", "token_id": "T_TOT_Y"},
                        "p3": {"market_id": "M_NBA_ML_IMM", "token_id": "T_IMM_Y"},
                        "p4": {"market_id": "M_NBA_ML_FINAL", "token_id": "T_FIN_Y"},
                        "p5": {"market_id": "M_CS2_OPEN", "token_id": "T_CS_Y"},
                        "p6": {"market_id": "M_CS2_OLD", "token_id": "T_CS_OLD_Y"},
                        "p7": {"market_id": "M_CS2_WIDE", "token_id": "T_CS_W_Y"},
                        "p8": {"market_id": "M_PROP_OPEN", "token_id": "T_PR_Y"},
                    }
                }),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=td, live_state_path=live_st)

            espn_games = [
                {
                    "event_id": "NBA_1", "league": "NBA", "game_state": "LIVE", "start_ts": gs_live,
                    "home_short": "Pelicans", "home_name": "New Orleans Pelicans",
                    "away_short": "Warriors", "away_name": "Golden State Warriors",
                    "three_way": False,
                },
                {
                    "event_id": "NBA_2", "league": "NBA", "game_state": "PREGAME", "start_ts": gs_imminent,
                    "home_short": "Pacers", "home_name": "Indiana Pacers",
                    "away_short": "Heat", "away_name": "Miami Heat",
                    "three_way": False,
                },
                {
                    "event_id": "NBA_3", "league": "NBA", "game_state": "FINAL", "start_ts": gs_live,
                    "home_short": "Bulls", "home_name": "Chicago Bulls",
                    "away_short": "Celtics", "away_name": "Boston Celtics",
                    "three_way": False,
                },
            ]
            sports_events = [
                {
                    "id": "EV_NBA_1", "title": "Warriors vs. Pelicans",
                    "markets": [
                        {
                            "id": "M_NBA_ML_OPEN", "sportsMarketType": "moneyline",
                            "question": "Warriors vs. Pelicans", "outcomes": '["Warriors", "Pelicans"]',
                            "clobTokenIds": '["T_ML_Y", "T_ML_N"]', "gameStartTime": _iso(gs_live),
                            "volumeNum": 50000.0,
                        },
                        {
                            "id": "M_NBA_ML_NOT_OPEN", "sportsMarketType": "moneyline",
                            "question": "Warriors vs. Pelicans", "outcomes": '["Warriors", "Pelicans"]',
                            "clobTokenIds": '["T_ML2_Y", "T_ML2_N"]', "gameStartTime": _iso(gs_live),
                            "volumeNum": 50000.0,
                        },
                        {
                            "id": "M_NBA_TOT_OPEN", "sportsMarketType": "totals",
                            "question": "Warriors vs. Pelicans: O/U 229.5", "outcomes": '["Over", "Under"]',
                            "line": 229.5, "clobTokenIds": '["T_TOT_Y", "T_TOT_N"]',
                            "gameStartTime": _iso(gs_live), "volumeNum": 20000.0,
                        },
                    ],
                },
                {
                    "id": "EV_NBA_2", "title": "Heat vs. Pacers",
                    "markets": [
                        {
                            "id": "M_NBA_ML_IMM", "sportsMarketType": "moneyline",
                            "question": "Heat vs. Pacers", "outcomes": '["Heat", "Pacers"]',
                            "clobTokenIds": '["T_IMM_Y", "T_IMM_N"]', "gameStartTime": _iso(gs_imminent),
                            "volumeNum": 50000.0,
                        },
                    ],
                },
                {
                    "id": "EV_NBA_3", "title": "Celtics vs. Bulls",
                    "markets": [
                        {
                            "id": "M_NBA_ML_FINAL", "sportsMarketType": "moneyline",
                            "question": "Celtics vs. Bulls", "outcomes": '["Celtics", "Bulls"]',
                            "clobTokenIds": '["T_FIN_Y", "T_FIN_N"]', "gameStartTime": _iso(gs_live),
                            "volumeNum": 50000.0,
                        },
                    ],
                },
            ]
            kalshi_sports = [
                {
                    "series": "KXNBAGAME", "league": "NBA", "event_ticker": "KXNBAGAME-26DEC08GSWNOP",
                    "game_date_ymd": d_ymd, "team0": "Golden State Warriors", "team1": "New Orleans Pelicans",
                    "t0_bid": 0.62, "t0_ask": 0.64, "t0_ticker": "K_GSW",
                    "t1_bid": 0.36, "t1_ask": 0.38, "t1_ticker": "K_NOP",
                },
                {
                    "series": "KXNBAGAME", "league": "NBA", "event_ticker": "KXNBAGAME-26DEC08MIAIND",
                    "game_date_ymd": d_ymd, "team0": "Miami Heat", "team1": "Indiana Pacers",
                    "t0_bid": 0.44, "t0_ask": 0.46, "t0_ticker": "K_MIA",
                    "t1_bid": 0.54, "t1_ask": 0.56, "t1_ticker": "K_IND",
                },
                {
                    "series": "KXNBAGAME", "league": "NBA", "event_ticker": "KXNBAGAME-26DEC08BOSCHI",
                    "game_date_ymd": d_ymd, "team0": "Boston Celtics", "team1": "Chicago Bulls",
                    "t0_bid": 0.90, "t0_ask": 0.92, "t0_ticker": "K_BOS",
                    "t1_bid": 0.08, "t1_ask": 0.10, "t1_ticker": "K_CHI",
                },
            ]
            kalshi_totals = [
                {
                    "series": "KXNBATOTAL", "league": "NBA", "event_ticker": "KXNBATOTAL-26DEC08GSWNOP",
                    "ticker": "KXNBATOTAL-26DEC08GSWNOP-230", "game_date_ymd": d_ymd,
                    "team0": "Golden State Warriors", "team1": "New Orleans Pelicans",
                    "ou_line": 229.5, "yes_bid": 0.87, "yes_ask": 0.89,
                },
            ]
            kalshi_esports = [
                {
                    "series": "KXCS2GAME", "game": "CS2", "event_ticker": "KXCS2GAME-26DEC08REGAINOT",
                    "game_date_ymd": d_ymd, "team0": "Overtake", "team1": "regain",
                    "t0_bid": 0.77, "t0_ask": 0.79, "t0_ticker": "K_OT",
                    "t1_bid": 0.21, "t1_ask": 0.22, "t1_ticker": "K_REG",
                },
                {
                    "series": "KXCS2GAME", "game": "CS2", "event_ticker": "KXCS2GAME-26DEC07OLDAB",
                    "game_date_ymd": _ymd(gs_old), "team0": "AlphaCS", "team1": "BetaCS",
                    "t0_bid": 0.50, "t0_ask": 0.52, "t0_ticker": "K_A",
                    "t1_bid": 0.48, "t1_ask": 0.50, "t1_ticker": "K_B",
                },
                {
                    "series": "KXCS2GAME", "game": "CS2", "event_ticker": "KXCS2GAME-26DEC08WIDE",
                    "game_date_ymd": d_ymd, "team0": "GammaCS", "team1": "DeltaCS",
                    "t0_bid": 0.30, "t0_ask": 0.42, "t0_ticker": "K_G",  # 12c wide -> rejected!
                    "t1_bid": 0.58, "t1_ask": 0.70, "t1_ticker": "K_D",
                },
                {
                    "series": "KXCS2GAME", "game": "CS2", "event_ticker": "KXCS2GAME-26DEC08NOOPEN",
                    "game_date_ymd": d_ymd, "team0": "UnheldA", "team1": "UnheldB",
                    "t0_bid": 0.60, "t0_ask": 0.62, "t0_ticker": "K_UA",
                    "t1_bid": 0.38, "t1_ask": 0.40, "t1_ticker": "K_UB",
                },
            ]
            esports_events = [
                {
                    "id": "EV_CS_1", "title": "Counter-Strike: Overtake vs regain (BO3)",
                    "_is_inplay": True, "_pinned_fair_prob_only": True,
                    "markets": [{
                        "id": "M_CS2_OPEN", "sportsMarketType": "moneyline",
                        "question": "Counter-Strike: Overtake vs regain (BO3)",
                        "outcomes": '["Overtake", "regain"]', "clobTokenIds": '["T_CS_Y", "T_CS_N"]',
                        "gameStartTime": _iso(gs_live), "volumeNum": 15000.0,
                    }],
                },
                {
                    "id": "EV_CS_OLD", "title": "Counter-Strike: AlphaCS vs BetaCS (BO3)",
                    "markets": [{
                        "id": "M_CS2_OLD", "sportsMarketType": "moneyline",
                        "question": "Counter-Strike: AlphaCS vs BetaCS (BO3)",
                        "outcomes": '["AlphaCS", "BetaCS"]', "clobTokenIds": '["T_CS_OLD_Y", "T_CS_OLD_N"]',
                        "gameStartTime": _iso(gs_old), "volumeNum": 15000.0,
                    }],
                },
                {
                    "id": "EV_CS_WIDE", "title": "Counter-Strike: GammaCS vs DeltaCS (BO3)",
                    "markets": [{
                        "id": "M_CS2_WIDE", "sportsMarketType": "moneyline",
                        "question": "Counter-Strike: GammaCS vs DeltaCS (BO3)",
                        "outcomes": '["GammaCS", "DeltaCS"]', "clobTokenIds": '["T_CS_W_Y", "T_CS_W_N"]',
                        "gameStartTime": _iso(gs_live), "volumeNum": 15000.0,
                    }],
                },
                {
                    "id": "EV_CS_UNHELD", "title": "Counter-Strike: UnheldA vs UnheldB (BO3)",
                    "markets": [{
                        "id": "M_CS2_UNHELD", "sportsMarketType": "moneyline",
                        "question": "Counter-Strike: UnheldA vs UnheldB (BO3)",
                        "outcomes": '["UnheldA", "UnheldB"]', "clobTokenIds": '["T_U_Y", "T_U_N"]',
                        "gameStartTime": _iso(gs_live), "volumeNum": 15000.0,
                    }],
                },
            ]
            kalshi_props = [{
                "series": "KXNBAPTS", "league": "NBA", "ticker": "KXNBAPTS-26DEC07-CURRY-25",
                "game_date_ymd": _ymd(gs_live - 5.0 * 3600.0), "player_norm": "stephen curry", "stat_type": "PTS",
                "ou_line": 24.5, "yes_bid": 0.71, "yes_ask": 0.73,
            }]
            prop_markets = [{
                "id": "M_PROP_OPEN", "_event_id": "EV_NBA_1", "_league_hint": "NBA",
                "sportsMarketType": "player_points",
                "question": "Stephen Curry: Points O/U 24.5",
                "outcomes": '["Over", "Under"]', "clobTokenIds": '["T_PR_Y", "T_PR_N"]',
                "gameStartTime": _iso(gs_live), "volumeNum": 5000.0,
            }]

            # Note: pass EMPTY `books={}` to prove Kalshi fair-probs record even without Polymarket L2 hydrated!
            with mock.patch.object(bsa, "evaluate_t5b_kalshi_macro_and_maker_oracle") as m_eval:
                arena._eval_t5b_kalshi_macro_and_maker(
                    kalshi_macro=[],
                    kalshi_sports=kalshi_sports,
                    macro_events=[],
                    sports_events=sports_events,
                    espn_games=espn_games,
                    books={},
                    now_ts=now_ts,
                    kalshi_spreads=[],
                    kalshi_totals=kalshi_totals,
                    kalshi_esports=kalshi_esports,
                    esports_events=esports_events,
                    kalshi_props=kalshi_props,
                    prop_markets=prop_markets,
                )
                # ZERO in-play entry evaluations allowed!
                m_eval.assert_not_called()

            fp = arena._live_fair_probs_cache
            self.assertAlmostEqual(fp["M_NBA_ML_OPEN"]["p_yes"], 0.63, places=4)
            self.assertAlmostEqual(fp["M_NBA_TOT_OPEN"]["p_yes"], 0.88, places=4)
            self.assertAlmostEqual(fp["M_NBA_ML_IMM"]["p_yes"], 0.45, places=4)
            self.assertAlmostEqual(fp["M_CS2_OPEN"]["p_yes"], 0.78, places=4)
            self.assertAlmostEqual(fp["M_PROP_OPEN"]["p_yes"], 0.72, places=4)
            # Non-open, FINAL, >12h old, and wide-spread (>5c) markets MUST NOT be recorded
            for excluded in ("M_NBA_ML_NOT_OPEN", "M_NBA_ML_FINAL", "M_CS2_OLD", "M_CS2_WIDE", "M_CS2_UNHELD"):
                self.assertNotIn(excluded, fp, f"{excluded} should not be recorded in fair_probs")
            tr_5b = arena.state["tracks"]["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"]
            self.assertEqual(len(tr_5b["open_positions"]), 0)
            self.assertEqual(len(tr_5b["resting_quotes"]), 0)
            self.assertFalse((td / "live_graduated_signals.jsonl").exists())

    def test_02_esports_fetcher_pins_live_open_events_and_tags_late_inplay(self) -> None:
        now_ts = 1_800_000_000.0
        gs_pre = _iso(now_ts + 7200.0)
        gs_ip = _iso(now_ts - 3600.0)

        def _mk_ev(eid: str, mid: str, gs: str, ml_p0: float, single_mkt: bool = False) -> dict:
            mkts = [{
                "id": mid, "sportsMarketType": "moneyline",
                "question": f"Counter-Strike: A{eid} vs B{eid} (BO3)",
                "outcomes": f'["A{eid}", "B{eid}"]',
                "outcomePrices": f'["{ml_p0}", "{round(1.0 - ml_p0, 3)}"]',
                "clobTokenIds": f'["Y_{mid}", "N_{mid}"]',
                "gameStartTime": gs, "closed": False, "acceptingOrders": True,
            }]
            if not single_mkt:
                mkts.append({
                    "id": f"{mid}_m2", "sportsMarketType": "child_moneyline",
                    "question": f"Counter-Strike: A{eid} vs B{eid} - Map 2 Winner",
                    "outcomes": f'["A{eid}", "B{eid}"]',
                    "outcomePrices": '["0.50", "0.50"]',
                    "clobTokenIds": f'["YM2_{mid}", "NM2_{mid}"]',
                    "gameStartTime": gs, "closed": False, "acceptingOrders": True,
                })
            return {"id": eid, "title": f"Counter-Strike: A{eid} vs B{eid} (BO3)", "markets": mkts}

        payload = [
            _mk_ev("E_PRE1", "M_PRE1", gs_pre, 0.55),
            _mk_ev("E_PRE2_PIN", "M_PRE2_PIN", gs_pre, 0.48),            # beyond max_events=1
            _mk_ev("E_IP_DONE_PIN", "M_IP_DONE_PIN", gs_ip, 0.02, single_mkt=True),  # _ml_done & single ML
        ]
        with mock.patch.object(bsa, "_http_json", return_value=payload):
            default_got = bsa.fetch_gamma_esports_bo3_events(now_ts, max_events=1, include_inplay_max=1)
            self.assertEqual([e["id"] for e in default_got], ["E_PRE1"])

            pinned_got = bsa.fetch_gamma_esports_bo3_events(
                now_ts, max_events=1, include_inplay_max=1,
                pinned_market_ids=frozenset({"M_PRE2_PIN", "M_IP_DONE_PIN"}),
            )
            by_id = {e["id"]: e for e in pinned_got}
            self.assertEqual(set(by_id.keys()), {"E_PRE1", "E_PRE2_PIN", "E_IP_DONE_PIN"})
            self.assertFalse(bool(by_id["E_PRE2_PIN"].get("_pinned_fair_prob_only")))
            self.assertTrue(bool(by_id["E_IP_DONE_PIN"].get("_pinned_fair_prob_only")))

        # T5H / T7A MUST ignore `_pinned_fair_prob_only` events
        bsa_src = (REPO_ROOT / "scripts" / "barbell_shadow_arena.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(bsa_src.count('if ev.get("_pinned_fair_prob_only"):'), 2)

    def test_03_live_open_reader_pinning_fair_probs_cap_and_fast_refresh_order(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            # Default temp-dir arena stays hermetically isolated (`_live_state_path is None`)
            iso_arena = bsa.BarbellShadowArena(out_dir=td)
            self.assertIsNone(iso_arena._live_state_path)
            self.assertEqual(iso_arena._load_live_open_market_and_token_ids(), (frozenset(), ()))

            # Memoized reader: 1 disk read while unchanged, invalidates on overwrite, fail-soft on corrupt JSON
            st_p = td / "live_harvester_state.json"
            st_p.write_text(
                json.dumps({"active_positions": {"t1": {"market_id": "M_PIN", "token_id": "TOK_PIN_Y"}}}),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=td, live_state_path=st_p)
            orig_rt = Path.read_text
            reads: list[str] = []

            def _cnt_rt(self_p: Path, *a, **kw) -> str:
                reads.append(self_p.name)
                return orig_rt(self_p, *a, **kw)

            with mock.patch.object(Path, "read_text", _cnt_rt):
                m1, t1 = arena._load_live_open_market_and_token_ids()
                m2, t2 = arena._load_live_open_market_and_token_ids()
                self.assertEqual(m1, frozenset({"M_PIN"}))
                self.assertEqual(t1, ("TOK_PIN_Y",))
                self.assertEqual((m1, t1), (m2, t2))
                self.assertEqual(reads.count("live_harvester_state.json"), 1)

                # Corrupt write retains last-known-good without crashing
                st_p.write_text("{broken json", encoding="utf-8")
                os.utime(st_p, ns=(int((now_ts + 2) * 1e9), int((now_ts + 2) * 1e9)))
                m_bad, _ = arena._load_live_open_market_and_token_ids()
                self.assertEqual(m_bad, frozenset({"M_PIN"}))

                # Valid update invalidates immediately
                st_p.write_text(
                    json.dumps({"active_positions": [
                        {"market_id": "M_PIN_2", "token_id": "TOK_PIN_2Y", "target_token": "TOK_PIN_2N"},
                    ]}),
                    encoding="utf-8",
                )
                os.utime(st_p, ns=(int((now_ts + 5) * 1e9), int((now_ts + 5) * 1e9)))
                m3, t3 = arena._load_live_open_market_and_token_ids()
                self.assertEqual(m3, frozenset({"M_PIN_2"}))
                self.assertEqual(t3, ("TOK_PIN_2Y", "TOK_PIN_2N"))

            # _pin_markets_by_ids & _pin_events_by_market_ids preserve pinned items past slice cap
            mkts = [{"id": f"M{i}"} for i in range(40)]
            pm = bsa._pin_markets_by_ids(mkts, 5, frozenset({"M34", "M25"}))
            self.assertEqual([x["id"] for x in pm], ["M25", "M34", "M0", "M1", "M2"])

            evs = [{"id": f"E{i}", "markets": [{"id": f"M{i}"}]} for i in range(40)]
            pe = bsa._pin_events_by_market_ids(evs, 4, frozenset({"M39"}))
            self.assertEqual([x["id"] for x in pe], ["E39", "E0", "E1", "E2"])

            # _persist_live_fair_probs never evicts active live position even when >500 newer promoted entries exist
            arena._live_fair_probs_cache = {
                f"NEW_{i}": {"p_yes": 0.5, "ts": now_ts - 1.0, "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"}
                for i in range(520)
            }
            arena._live_fair_probs_cache["M_PIN_2"] = {
                "p_yes": 0.42, "ts": now_ts - 200.0, "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV"
            }
            arena._persist_live_fair_probs(now_ts)
            persisted = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertEqual(len(persisted["markets"]), 500)
            self.assertIn("M_PIN_2", persisted["markets"])

            # run_live_fast_refresh prepends live_open_tokens ahead of 660 live_tokens so [:650] never drops them!
            arena._deribit_cache = (now_ts, {"BTC": {"spot": 100000.0, "options": []}})
            arena._kalshi_cache = (now_ts, {"sports": [{"ticker": "K1"}]})
            arena._kalshi_t5b_cache = (now_ts, {"macro": [{"ticker": "KM1"}]})
            arena._last_live_refresh_ctx = {
                "saved_ts": now_ts,
                "live_open_tokens": ["PAIR_Y", "PAIR_N"],
                "live_tokens": [f"DISC_{i}" for i in range(660)],
                "crypto_pool": [], "crypto_barrier_markets": [], "equity_pool": [], "metar_pool": [],
                "esports_events": [], "ufc_events": [], "tennis_events": [], "macro_events": [],
                "sport_evs": [], "prop_markets": [], "t5j_events": [],
            }
            seen_req: list[str] = []

            def _fake_fetch(toks, *a, **kw):
                seen_req.extend(toks)
                return {}

            with (
                mock.patch("time.time", return_value=now_ts),
                mock.patch.object(bsa, "fetch_clob_books_batch", side_effect=_fake_fetch),
            ):
                arena.run_live_fast_refresh()
            self.assertEqual(len(seen_req), 650)
            self.assertEqual(seen_req[:4], ["PAIR_Y", "PAIR_N", "TOK_PIN_2Y", "TOK_PIN_2N"])

    def test_04_scenario_wall_log_coalescing_and_bounded_cache(self) -> None:
        hv = types.SimpleNamespace()
        t0 = 1_800_000_000.0
        reason_a = "SCENARIO_WALL_MACRO_FACTOR_CAP:CRYPTO_BETA:proj=28.50/cap=28.00"
        # 15 different T4C markets hitting the exact same CRYPTO_BETA cap -> 1 log line per 600s!
        emitted = [
            gtle._should_log_scenario_wall_rejection(
                hv,
                live_sleeve="BARBELL_T4C_DERIBIT_SKEW",
                track_id="T4C_MIDRANGE_DERIBIT_IV_SKEW",
                market_id=f"7580{i}",
                macro_factor="CRYPTO_BETA",
                reason=reason_a,
                now_ts=t0 + i * 2.0,
            )
            for i in range(15)
        ]
        self.assertEqual(sum(1 for x in emitted if x), 1)
        # Still suppressed at +599s
        self.assertFalse(
            gtle._should_log_scenario_wall_rejection(
                hv, live_sleeve="BARBELL_T4C_DERIBIT_SKEW", track_id="T4C_MIDRANGE_DERIBIT_IV_SKEW",
                market_id="758099", macro_factor="CRYPTO_BETA", reason=reason_a, now_ts=t0 + 599.0,
            )
        )
        # Immediately logs when proj changes!
        self.assertTrue(
            gtle._should_log_scenario_wall_rejection(
                hv, live_sleeve="BARBELL_T4C_DERIBIT_SKEW", track_id="T4C_MIDRANGE_DERIBIT_IV_SKEW",
                market_id="758099", macro_factor="CRYPTO_BETA",
                reason="SCENARIO_WALL_MACRO_FACTOR_CAP:CRYPTO_BETA:proj=31.00/cap=28.00",
                now_ts=t0 + 120.0,
            )
        )
        # Logs again once 600s elapse
        self.assertTrue(
            gtle._should_log_scenario_wall_rejection(
                hv, live_sleeve="BARBELL_T4C_DERIBIT_SKEW", track_id="T4C_MIDRANGE_DERIBIT_IV_SKEW",
                market_id="758000", macro_factor="CRYPTO_BETA", reason=reason_a, now_ts=t0 + 601.0,
            )
        )
        # Non-portfolio reason stays per-market
        self.assertTrue(
            gtle._should_log_scenario_wall_rejection(
                hv, live_sleeve="S", track_id="T", market_id="M1",
                macro_factor="F", reason="CUSTOM_MARKET_VETO", now_ts=t0,
            )
        )
        self.assertTrue(
            gtle._should_log_scenario_wall_rejection(
                hv, live_sleeve="S", track_id="T", market_id="M2",
                macro_factor="F", reason="CUSTOM_MARKET_VETO", now_ts=t0 + 1.0,
            )
        )
        # Cache strictly bounded <= 256 entries (D-010)
        for j in range(320):
            gtle._should_log_scenario_wall_rejection(
                hv, live_sleeve="S", track_id="T", market_id=f"MB_{j}",
                macro_factor="F", reason="CUSTOM_VETO", now_ts=t0 + 1000.0 + j,
            )
        self.assertLessEqual(len(hv._grad_tourn_sw_log_ts), gtle._SW_LOG_CACHE_MAX_ENTRIES)

    def test_05_manifest_lf_ledger_parity_and_permission_gate(self) -> None:
        rel_test = "tests/test_pcl099_t5b_inplay_fair_probs_open_pin_and_sw_log.py"
        self.assertIn(rel_test, deploy_mod.DEPLOY_MANIFEST)
        self.assertIn(rel_test, deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)

        touched = [
            "scripts/barbell_shadow_arena.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/deploy_polymarket_live.py",
            rel_test,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        paa_cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, violations = PermissionGate(paa_cfg).inspect_candidate_diff(touched, "")
        self.assertTrue(ok, f"PermissionGate rejected: {violations}")

        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
