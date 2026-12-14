#!/usr/bin/env python3
"""
PCL-096 Unit & Adversarial Tests:
  1. Tennis hydration filters dead `_is_inplay` single-ML & doubles events while preserving authoritative
     UMA-resolved Set-1 live matches (`T8D` post-Set-1) and sorting imminent (`<=18h`) APAC/EU slates ahead
     of multi-day-out fixtures (`[:16]`, `0` extra HTTP calls).
  2. `alt_trees` queries daily leagues (`nba`, `nhl`, `ncaab`, `college-football`) ahead of generic `games`
     and round-robins imminent (`<=18h -> 18-36h`) slates across leagues so `>48h` Sunday NFL games never squat slots.
  3. `fetch_gamma_sports_player_prop_markets` & `_interleave_markets_by_type(..., now_ts=...)` prioritize
     imminent kickoff tiers across all stat types with `0` extra HTTP calls while preserving default `now_ts=0`
     backward compatibility.
  4. Paused-subengine token reclamation (`UPDOWN_INTRADAY_BS_DRIFT`, `T3A_HRRR` + `KALSHI_WEATHER_*`, `S4A`+`T3B`
     disputed) protects `tennis_toks`, `ufc_toks`, and `movie_toks` (`80/80`) inside `all_toks[:2950]`, and
     `_last_live_refresh_ctx["live_tokens"]` (`<=600`) hydrates live `T5B` sports/props & `T5H` tennis/UFC tokens.
  5. `DEPLOY_MANIFEST`, `LOCAL_DEPLOYED_MODELS_QA_GATE`, pure LF, and `PermissionGate` invariants.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401,E402

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import deploy_polymarket_live as deploy_mod  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402


NOW_TS = 1_796_692_800.0  # Fixed UTC reference epoch


def _iso_plus_h(hours: float) -> str:
    return datetime.fromtimestamp(NOW_TS + hours * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mk_mkt(
    mid: str,
    question: str,
    smt: str,
    yt: str,
    nt: str,
    *,
    gs_h: float | None = 4.0,
    outcomes: tuple[str, str] = ("Yes", "No"),
    uma_status: str = "",
    closed: bool = False,
    vol: float = 5000.0,
    events: list[dict] | None = None,
) -> dict:
    row = {
        "id": mid,
        "conditionId": "0x" + (mid.encode("utf-8").hex() * 64)[:64],
        "question": question,
        "sportsMarketType": smt,
        "clobTokenIds": json.dumps([yt, nt]),
        "outcomes": json.dumps(list(outcomes)),
        "bestBid": 0.48,
        "bestAsk": 0.52,
        "volumeNum": vol,
        "closed": closed,
        "acceptingOrders": not closed,
        "feesEnabled": False,
    }
    if gs_h is not None:
        row["gameStartTime"] = _iso_plus_h(gs_h)
    if uma_status:
        row["umaResolutionStatus"] = uma_status
    if events is not None:
        row["events"] = events
    return row


class TestPCL096HydrationHorizonPriorityAndTokenQuota(unittest.TestCase):
    def test_01_tennis_filters_dead_inplay_and_doubles_and_prioritizes_imminent_apac(self) -> None:
        # 1) Dead in-play 1-market ITF match (started -2h ago, no resolved Set 1) -> MUST BE DROPPED
        dead_inplay = {
            "id": "ten_dead_itf",
            "title": "W15 Hamilton: Player A vs Player B",
            "markets": [_mk_mkt("m_itf", "Player A vs Player B", "moneyline", "itf_y", "itf_n", gs_h=-2.0)],
        }
        # 2) Doubles match -> MUST BE DROPPED
        doubles_ev = {
            "id": "ten_doubles",
            "title": "Rio de Janeiro (Doubles): Alpha/Beta vs Gamma/Delta",
            "markets": [_mk_mkt("m_dbl", "Alpha/Beta vs Gamma/Delta", "moneyline", "db_y", "db_n", gs_h=3.0)],
        }
        # 3) Valid in-play Post-Set-1 match (`Set 1` closed & UMA-resolved + open ML + open Set Handicap) -> RETAINED Tier 0!
        live_post_set1 = {
            "id": "ten_live_post_s1",
            "title": "ATP Challenger: Fighter One vs Fighter Two",
            "markets": [
                _mk_mkt("m_ps1_s1", "Set 1 Winner: Fighter One vs Fighter Two", "tennis_first_set_winner", "s1_y", "s1_n", gs_h=-1.0, uma_status="resolved", closed=True),
                _mk_mkt("m_ps1_ml", "Fighter One vs Fighter Two", "moneyline", "pml_y", "pml_n", gs_h=-1.0),
                _mk_mkt("m_ps1_hc", "Set Handicap: Fighter One (-1.5) vs Fighter Two (+1.5)", "tennis_set_handicap", "phc_y", "phc_n", gs_h=-1.0),
            ],
        }
        # 4) Wednesday match (+40h away, Tier 3) listed BEFORE tonight's APAC match in Gamma volume24hr order
        wed_ev = {
            "id": "ten_wed_40h",
            "title": "Next Gen ATP Finals: Landaluce vs Schwaerzler",
            "markets": [
                _mk_mkt("m_w_ml", "Landaluce vs Schwaerzler", "moneyline", "wml_y", "wml_n", gs_h=40.0, vol=90000.0),
                _mk_mkt("m_w_hc", "Set Handicap: Landaluce (-1.5)", "tennis_set_handicap", "whc_y", "whc_n", gs_h=40.0, vol=20000.0),
            ],
        }
        # 5) Tonight's APAC Thailand Challenger (+1.5h away, Tier 0, 2 markets) & single-ML Challenger (+2.0h, Tier 0, 1 market)
        apac_single_ml = {
            "id": "ten_apac_1mkt",
            "title": "M25 Singapore: Tan vs Wang",
            "markets": [_mk_mkt("m_sg_ml", "Tan vs Wang", "moneyline", "sg_y", "sg_n", gs_h=2.0)],
        }
        apac_tree = {
            "id": "ten_apac_tree",
            "title": "Nonthaburi 3: Purcell vs Trotter",
            "markets": [
                _mk_mkt("m_ap_ml", "Purcell vs Trotter", "moneyline", "apml_y", "apml_n", gs_h=1.5),
                _mk_mkt("m_ap_hc", "Set Handicap: Purcell (-1.5) vs Trotter (+1.5)", "tennis_set_handicap", "aphc_y", "aphc_n", gs_h=1.5),
            ],
        }

        def _fake_http(url: str, timeout: float = 9.0):
            if "tag_slug=tennis" in url:
                self.assertIn("limit=32", url)
                return [dead_inplay, doubles_ev, wed_ev, apac_single_ml, live_post_set1, apac_tree]
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_gamma_sports_alt_trees_and_combat(NOW_TS)

        got_ids = [e["id"] for e in snap["tennis"]]
        self.assertNotIn("ten_dead_itf", got_ids)
        self.assertNotIn("ten_doubles", got_ids)
        # Tier 0 multi-market trees (`live_post_set1`, `apac_tree`) come before Tier 0 single-ML (`apac_single_ml`),
        # and ALL Tier 0 events come strictly before +40h Wednesday (`ten_wed_40h`)!
        self.assertEqual(got_ids, ["ten_live_post_s1", "ten_apac_tree", "ten_apac_1mkt", "ten_wed_40h"])

    def test_02_alt_trees_prioritizes_imminent_daily_leagues_over_6day_nfl_squatters(self) -> None:
        def _build_game(eid: str, title: str, slug: str, gs_h: float | None) -> dict:
            return {
                "id": eid,
                "title": title,
                "tags": [{"slug": slug}],
                "endDate": _iso_plus_h((gs_h or 24.0) + 120.0),
                "markets": [
                    _mk_mkt(f"{eid}_ml", title, "moneyline", f"{eid}_my", f"{eid}_mn", gs_h=gs_h),
                    _mk_mkt(f"{eid}_sp1", f"Spread: TeamA -2.5", "spreads", f"{eid}_s1y", f"{eid}_s1n", gs_h=gs_h),
                    _mk_mkt(f"{eid}_sp2", f"Spread: TeamA -4.5", "spreads", f"{eid}_s2y", f"{eid}_s2n", gs_h=gs_h),
                    _mk_mkt(f"{eid}_tot1", f"{title}: O/U 215.5", "totals", f"{eid}_t1y", f"{eid}_t1n", gs_h=gs_h, outcomes=("Over", "Under")),
                ],
            }

        nfl_squatters = [_build_game(f"nfl_{i}", f"NFL Team {i} vs. Rival {i}", "nfl", 136.0) for i in range(15)]
        nhl_tonight = _build_game("nhl_tonight", "Capitals vs. Canucks", "nhl", 1.5)
        nba_tonight = _build_game("nba_tonight", "Lakers vs. Clippers", "nba", 2.5)
        nba_tmrw = _build_game("nba_tmrw", "Celtics vs. Hawks", "nba", 22.0)
        ncaab_no_gs = _build_game("ncaab_unk", "Duke vs. UNC", "ncaab", None)

        def _fake_http(url: str, timeout: float = 10.0):
            if "tag_slug=nba" in url:
                return [nba_tmrw, nba_tonight]
            if "tag_slug=nhl" in url:
                return [nhl_tonight]
            if "tag_slug=ncaab" in url:
                return [ncaab_no_gs]
            if "tag_slug=nfl" in url or "tag_slug=games" in url:
                return nfl_squatters
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_gamma_sports_alt_trees_and_combat(NOW_TS)

        got_ids = [e["id"] for e in snap["alt_trees"]]
        self.assertEqual(len(got_ids), 16)
        # First 2 slots MUST be Tier 0 (`<=18h`) round-robined across NBA & NHL, slot 3 MUST be Tier 1 (`22h`),
        # slot 4 MUST be Tier 2 (`unknown gs`), and +136h NFL squatters only take leftover slots 5..16!
        self.assertEqual(set(got_ids[:2]), {"nba_tonight", "nhl_tonight"})
        self.assertEqual(got_ids[2], "nba_tmrw")
        self.assertEqual(got_ids[3], "ncaab_unk")
        self.assertTrue(all(x.startswith("nfl_") for x in got_ids[4:]))

    def test_03_player_props_imminent_priority_and_interleave_backward_compat(self) -> None:
        kalshi_props = [
            {"league": "NBA", "player_norm": "jayson tatum", "stat_type": "PTS", "ou_line": 27.5},
            {"league": "NFL", "player_norm": "josh allen", "stat_type": "PASS_YDS", "ou_line": 255.5},
        ]
        nba_res = [
            _mk_mkt("p_nba_far", "Jayson Tatum: Points O/U 27.5", "points", "nf_y", "nf_n", gs_h=44.0, outcomes=("Over", "Under"), events=[{"id": "G_FAR"}]),
            _mk_mkt("p_nba_soon1", "LeBron James: Points O/U 19.5", "points", "ns1_y", "ns1_n", gs_h=3.0, outcomes=("Over", "Under"), events=[{"id": "G_SOON"}]),
            _mk_mkt("p_nba_soon2", "LeBron James: Points O/U 24.5", "points", "ns2_y", "ns2_n", gs_h=3.0, outcomes=("Over", "Under"), events=[{"id": "G_SOON"}]),
        ]
        nfl_res = [
            _mk_mkt("p_nfl_sun", "Josh Allen: Passing Yards O/U 255.5", "passing_yards", "ja_y", "ja_n", gs_h=136.0, outcomes=("Over", "Under"), events=[{"id": "G_SUN"}]),
        ]
        calls: list[str] = []

        def _fake_http(url: str, timeout: float = 9.0):
            calls.append(url)
            if "sports_market_types=points" in url:
                return nba_res
            if "sports_market_types=passing_yards" in url:
                return nfl_res
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            props = bsa.fetch_gamma_sports_player_prop_markets(NOW_TS, kalshi_props=kalshi_props, max_markets=50)

        # Only the 2 Kalshi-active stat types queried (0 extra HTTP calls)
        self.assertEqual(len(calls), 2)
        # Imminent +3h R0 ladder (`p_nba_soon1`, `p_nba_soon2`) MUST precede +44h NBA and +136h Sunday NFL!
        self.assertEqual([m["id"] for m in props[:2]], ["p_nba_soon1", "p_nba_soon2"])
        self.assertEqual([m["id"] for m in props[2:]], ["p_nba_far", "p_nfl_sun"])

        # `_interleave_markets_by_type` with `now_ts` keeps Tier-0 (+3h) ahead of Tier-4 (+136h),
        # while default `now_ts=0.0` preserves legacy stat-type round-robin regardless of kickoff timestamp.
        inter_tiered = bsa._interleave_markets_by_type([nfl_res[0], nba_res[1]], now_ts=NOW_TS)
        self.assertEqual([m["id"] for m in inter_tiered], ["p_nba_soon1", "p_nfl_sun"])
        inter_legacy = bsa._interleave_markets_by_type([nfl_res[0], nba_res[1]])
        self.assertEqual([m["id"] for m in inter_legacy], ["p_nfl_sun", "p_nba_soon1"])

    def test_04_paused_token_reclamation_protects_tail_buckets_and_45s_fast_refresh(self) -> None:
        captured_toks: list[str] = []

        def _fake_books(token_ids, eval_ts, **kwargs):
            captured_toks.extend(token_ids)
            return {}

        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(
                out_dir=Path(td),
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {
                    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
                    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
                    "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
                },
                paused_subengines=bsa.PAUSED_LIVE_SHADOW_SUBENGINES,
            )
            # Pre-seed fresh caches so `run_live_cycle` only runs main Gamma event loop (which we mock)
            t0 = 4_000_000_000.0
            arena._deribit_cache = (t0, {"BTC": {"spot": 100000.0, "options": []}})
            arena._sports_cache = (t0, [
                {
                    "id": "sp_ev_1",
                    "title": "Heat vs. Pacers",
                    "markets": [_mk_mkt("m_sp", "Heat vs. Pacers", "moneyline", "TOK_SP_Y", "TOK_SP_N", gs_h=4.0)],
                }
            ])
            arena._espn_cache = (t0, [{"event_id": "e1", "league": "NBA", "home_team": "Miami Heat", "away_team": "Indiana Pacers", "home_short": "Heat", "away_short": "Pacers", "home_aliases": ["Heat", "Miami Heat"], "away_aliases": ["Pacers", "Indiana Pacers"], "game_state": "PREGAME", "p_home": 0.55}])
            arena._ladder_cache = (t0, [])
            arena._xtracker_cache = (t0, [])
            arena._hrrr_cache = (t0, {})
            arena._global_wx_ens_cache = (t0, {})
            arena._equity_vol_cache = (t0, {})
            arena._altcoin_vol_cache = (t0, {})
            arena._metar_cache = (t0, {})
            arena._kalshi_cache = (t0, {})
            arena._kalshi_t5b_cache = (t0, {})
            arena._kalshi_t7c_cache = (t0, {})
            arena._kalshi_wave7_cache = (t0, {})
            arena._kalshi_wave8_cache = (t0, {})
            arena._kalshi_macro_pol_cache = (t0, {})
            arena._mv_opt_cache = (t0, {})
            arena._yahoo_vol_idx_cache = (t0, {})
            arena._bom_cache = (t0, {})
            arena._steam_cache = (t0, {})
            arena._rewards_cache = (t0, {})
            arena._disputed_cache = (t0, [])
            arena._esports_cache = (t0, [{"id": "esp_1", "title": "Team A vs Team B (BO3)", "markets": [_mk_mkt("m_esp", "Team A vs Team B", "moneyline", "TOK_ESP_Y", "TOK_ESP_N", gs_h=2.0)]}])
            arena._prop_mkts_cache = (t0, [_mk_mkt("m_prop", "LeBron James: Points O/U 24.5", "points", "TOK_PROP_Y", "TOK_PROP_N", gs_h=3.0, outcomes=("Over", "Under"))])
            arena._ornn_cache = (t0, {})
            arena._ornn_ev_cache = (t0, [])
            arena._fed_futures_cache = (t0, {})
            arena._macro_ev_cache = (t0, [])
            arena._usgs_cache = (t0, [])
            arena._quake_ev_cache = (t0, [])
            arena._smart_money_cache = (t0, {})
            arena._smart_money_meta_cache = (t0, [])
            arena._sports_tree_cache = (t0, {
                "alt_trees": [],
                "ufc": [{"id": "ufc_1", "title": "UFC Main", "markets": [_mk_mkt("m_ufc", "Fighter A vs B", "moneyline", "TOK_UFC_Y", "TOK_UFC_N", gs_h=5.0)]}],
                "tennis": [{"id": "ten_1", "title": "Nonthaburi: A vs B", "markets": [_mk_mkt("m_ten", "A vs B", "moneyline", "TOK_TEN_Y", "TOK_TEN_N", gs_h=1.5)]}],
            })
            arena._soccer_paired_cache = (t0, [])
            arena._hit_barrier_ev_cache = (t0, [])
            arena._t7d_ev_cache = (t0, [])
            arena._t7e_ev_cache = (t0, {
                "updown_markets": [_mk_mkt("m_ud_paused", "Bitcoin Up or Down", "", "TOK_PAUSED_UD_Y", "TOK_PAUSED_UD_N", gs_h=1.0)],
                "crypto_partitions": [{"id": "cp_1", "title": "Bitcoin price?", "negRisk": True, "markets": [_mk_mkt("m_cp", "BTC 90k-92k", "", "TOK_CP_Y", "TOK_CP_N", gs_h=6.0)]}],
            })
            arena._movie_ev_cache = (t0, [{"id": "mov_1", "title": "Movie RT Score", "markets": [_mk_mkt("m_mov", "RT > 80%?", "", "TOK_MOV_Y", "TOK_MOV_N", gs_h=12.0)]}])

            def _fake_ev_http(url: str, timeout: float = 10.0):
                if "order=updatedAt" in url:
                    # PCL-174: S4A hydrates binary (negRisk=False) disputed markets only; negRisk=True disputed markets (paused T3B) remain reclaimed.
                    return [{**_mk_mkt("m_disp_paused", "Disputed Mkt", "", "TOK_PAUSED_DISP_Y", "TOK_PAUSED_DISP_N", gs_h=10.0), "umaResolutionStatus": "disputed", "negRisk": True}]
                if "tag_slug=weather" in url:
                    # First 20 weather events go into `top_events[:20]`; event #21 (`Miami`, `> 2.5d`) is excluded by
                    # `select_global_weather_candidate_markets` and `select_metar_today_weather_markets`, making it 100%
                    # exclusive to `select_us_weather_candidate_markets` (`weather_toks` for paused `T3A_HRRR`).
                    end_4d = datetime.fromtimestamp(NOW_TS + 4.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    pad_evs = [{"id": f"wx_pad_{k}", "title": f"Weather note {k}", "markets": []} for k in range(20)]
                    return pad_evs + [{
                        "id": "wx_far_us",
                        "title": "Highest temperature in Miami on Dec 12?",
                        "endDate": end_4d,
                        "markets": [{
                            "id": "m_wx_paused",
                            "question": "Will the highest temperature in Miami be 80-81°F on December 12?",
                            "endDate": end_4d,
                            "outcomes": json.dumps(["Yes", "No"]),
                            "outcomePrices": json.dumps(["0.12", "0.88"]),
                            "clobTokenIds": json.dumps(["TOK_PAUSED_USWX_Y", "TOK_PAUSED_USWX_N"]),
                            "volumeNum": 5000.0,
                        }],
                    }]
                return []

            with (
                mock.patch.object(bsa, "_http_json", side_effect=_fake_ev_http),
                mock.patch.object(bsa, "fetch_clob_books_batch", side_effect=_fake_books),
                mock.patch("time.time", return_value=NOW_TS),
            ):
                arena.run_live_cycle()

            tok_set = set(captured_toks)
            # Paused subengine / paused track exclusive tokens MUST be reclaimed (not hydrated)
            self.assertNotIn("TOK_PAUSED_UD_Y", tok_set)
            self.assertNotIn("TOK_PAUSED_DISP_Y", tok_set)
            self.assertNotIn("TOK_PAUSED_USWX_Y", tok_set)
            # Active crypto partitions, tennis, UFC, movies, sports, props MUST be hydrated
            for active_tok in ("TOK_CP_Y", "TOK_TEN_Y", "TOK_UFC_Y", "TOK_MOV_Y", "TOK_SP_Y", "TOK_PROP_Y"):
                self.assertIn(active_tok, tok_set)

            # 45s fast-refresh token context MUST now include live T5B (sports/props) & T5H (tennis/UFC) tokens
            fast_toks = set(arena._last_live_refresh_ctx["live_tokens"])
            self.assertLessEqual(len(fast_toks), 600)
            for live_fast_tok in ("TOK_ESP_Y", "TOK_SP_Y", "TOK_PROP_Y", "TOK_TEN_Y", "TOK_UFC_Y"):
                self.assertIn(live_fast_tok, fast_toks)

    def test_06_p1_fast_toks_saturated_macro_nfl_and_set1_winner_safety(self) -> None:
        # 1) Even when Set 1 Total Games & Set 1 Handicap appear before Set 1 Winner, Set 1 Winner is retained!
        ten_ev = {
            "id": "ten_set1_order",
            "title": "Challenger: Alpha vs Beta",
            "markets": [
                _mk_mkt("m_s1_tot", "Set 1 Total Games: O/U 9.5", "totals", "t_y", "t_n", gs_h=-1.0, uma_status="resolved", closed=True),
                _mk_mkt("m_s1_hc", "Set 1 Handicap: Alpha -1.5", "spreads", "h_y", "h_n", gs_h=-1.0, uma_status="resolved", closed=True),
                _mk_mkt("m_s1_win", "Set 1 Winner: Alpha vs Beta", "tennis_first_set_winner", "w_y", "w_n", gs_h=-1.0, uma_status="resolved", closed=True),
                _mk_mkt("m_ml", "Alpha vs Beta", "moneyline", "ml_y", "ml_n", gs_h=-1.0),
                _mk_mkt("m_hc", "Set Handicap: Alpha -1.5", "tennis_set_handicap", "sh_y", "sh_n", gs_h=-1.0),
            ],
        }
        # 2) Even when nba+nhl+ncaab+cfb return 60 events, NFL is STILL queried (staged_alt >= 90)!
        def _mk_alt(eid: str, slug: str, gs_h: float) -> dict:
            return {
                "id": eid, "title": f"{slug.upper()} {eid} Team A vs Team B",
                "tags": [{"slug": slug}], "endDate": _iso_plus_h(gs_h + 24.0),
                "markets": [
                    _mk_mkt(f"{eid}_ml", "Team A vs Team B", "moneyline", f"{eid}_my", f"{eid}_mn", gs_h=gs_h),
                    _mk_mkt(f"{eid}_s1", "Spread: Team A -2.5", "spreads", f"{eid}_s1y", f"{eid}_s1n", gs_h=gs_h),
                    _mk_mkt(f"{eid}_s2", "Spread: Team A -4.5", "spreads", f"{eid}_s2y", f"{eid}_s2n", gs_h=gs_h),
                    _mk_mkt(f"{eid}_t1", "Team A vs Team B: O/U 215.5", "totals", f"{eid}_t1y", f"{eid}_t1n", gs_h=gs_h, outcomes=("Over", "Under")),
                ],
            }
        nba_16 = [_mk_alt(f"nba_{i}", "nba", 60.0) for i in range(16)]
        nhl_16 = [_mk_alt(f"nhl_{i}", "nhl", 60.0) for i in range(16)]
        ncaab_16 = [_mk_alt(f"ncb_{i}", "ncaab", 60.0) for i in range(16)]
        cfb_12 = [_mk_alt(f"cfb_{i}", "college-football", 60.0) for i in range(12)]
        nfl_soon = [_mk_alt("nfl_tonight", "nfl", 2.0)]

        def _fake_http(url: str, timeout: float = 10.0):
            if "tag_slug=tennis" in url:
                return [ten_ev]
            if "tag_slug=nba" in url:
                return nba_16
            if "tag_slug=nhl" in url:
                return nhl_16
            if "tag_slug=ncaab" in url:
                return ncaab_16
            if "tag_slug=college-football" in url:
                return cfb_12
            if "tag_slug=nfl" in url:
                return nfl_soon
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_gamma_sports_alt_trees_and_combat(NOW_TS)
        self.assertEqual([m["id"] for m in snap["tennis"][0]["_resolved_set1_markets"]], ["m_s1_win"])
        self.assertIn("nfl_tonight", [e["id"] for e in snap["alt_trees"]])

        # 3) Saturated fast_refresh token sum <= 600: live macro_toks & macro_prio are NEVER truncated!
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS, paused_subengines=bsa.PAUSED_LIVE_SHADOW_SUBENGINES)
            t0 = 4_000_000_000.0
            arena._deribit_cache = (t0, {"BTC": {"spot": 100000.0, "options": []}})
            arena._espn_cache = (t0, [])
            arena._xtracker_cache = (t0, [])
            arena._hrrr_cache = (t0, {})
            arena._global_wx_ens_cache = (t0, {})
            arena._equity_vol_cache = (t0, {})
            arena._altcoin_vol_cache = (t0, {})
            arena._kalshi_cache = (t0, {})
            arena._kalshi_t5b_cache = (t0, {})
            arena._kalshi_t7c_cache = (t0, {})
            arena._kalshi_wave7_cache = (t0, {})
            arena._kalshi_wave8_cache = (t0, {})
            arena._kalshi_macro_pol_cache = (t0, {})
            arena._mv_opt_cache = (t0, {})
            arena._yahoo_vol_idx_cache = (t0, {})
            arena._bom_cache = (t0, {})
            arena._steam_cache = (t0, {})
            arena._rewards_cache = (t0, {})
            arena._disputed_cache = (t0, [])
            arena._ornn_cache = (t0, {})
            arena._ornn_ev_cache = (t0, [])
            arena._fed_futures_cache = (t0, {})
            arena._usgs_cache = (t0, [])
            arena._quake_ev_cache = (t0, [])
            arena._smart_money_cache = (t0, {})
            arena._smart_money_meta_cache = (t0, [])
            arena._soccer_paired_cache = (t0, [])
            arena._hit_barrier_ev_cache = (t0, [])
            arena._t7d_ev_cache = (t0, [])
            arena._t7e_ev_cache = (t0, {})
            arena._movie_ev_cache = (t0, [])
            # Saturate every single fast bucket to capacity + add distinct macro_prio Fed decision
            def _mk_list(pfx: str, n: int, smt: str = "") -> list:
                return [_mk_mkt(f"{pfx}_{i}", f"{pfx} {i}", smt, f"{pfx}_Y_{i}", f"{pfx}_N_{i}", gs_h=3.0) for i in range(n)]
            arena._ladder_cache = (t0, _mk_list("CLAD", 55))
            arena._sports_cache = (t0, [{"id": f"sp_{i}", "title": f"A vs B {i}", "markets": [_mk_mkt(f"sp_m_{i}", "A vs B", "moneyline", f"SPY_{i}", f"SPN_{i}", gs_h=2.0)]} for i in range(30)])
            arena._metar_cache = (t0, {"KNYC": {"obs_c": 10.0}})
            arena._esports_cache = (t0, [{"id": f"es_{i}", "title": f"E{i} vs F{i} (BO3)", "markets": [_mk_mkt(f"es_m_{i}", "E vs F", "moneyline", f"ESY_{i}", f"ESN_{i}", gs_h=2.0)]} for i in range(50)])
            arena._prop_mkts_cache = (t0, _mk_list("PRP", 25, "points"))
            arena._sports_tree_cache = (t0, {
                "alt_trees": [],
                "ufc": [{"id": f"ufc_{i}", "title": f"UFC {i}", "markets": [_mk_mkt(f"ufc_m_{i}", f"U{i} vs V{i}", "moneyline", f"UFY_{i}", f"UFN_{i}", gs_h=4.0)]} for i in range(15)],
                "tennis": [{"id": f"ten_{i}", "title": f"Ten {i}: P vs Q", "markets": [_mk_mkt(f"ten_m_{i}", f"P{i} vs Q{i}", "moneyline", f"TNY_{i}", f"TNN_{i}", gs_h=2.0)]} for i in range(20)],
            })
            arena._macro_ev_cache = (t0, [
                {"id": "mac_other", "title": "Random Macro Event", "markets": [_mk_mkt("m_oth", "Other?", "", "MAC_OTH_Y", "MAC_OTH_N", gs_h=12.0)]},
                {"id": "mac_fed", "title": "Fed decision in December?", "markets": [_mk_mkt("m_fed", "Fed cuts 25bps?", "", "MAC_FED_Y", "MAC_FED_N", gs_h=12.0)]},
            ])
            with (
                mock.patch.object(bsa, "_http_json", return_value=[]),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
                mock.patch("time.time", return_value=NOW_TS),
            ):
                arena.run_live_cycle()
            fast_toks = set(arena._last_live_refresh_ctx["live_tokens"])
            self.assertLessEqual(len(fast_toks), 600)
            self.assertIn("MAC_FED_Y", fast_toks)
            self.assertEqual(arena._last_live_refresh_ctx["macro_events"][0]["id"], "mac_fed")

    def test_05_manifest_registration_lf_and_permission_gate(self) -> None:
        rel_test = "tests/test_pcl096_hydration_horizon_priority_and_token_quota.py"
        self.assertIn(rel_test, deploy_mod.DEPLOY_MANIFEST)
        self.assertIn(rel_test, deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)

        paa_cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        gate = PermissionGate(paa_cfg)
        touched = [
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            rel_test,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        ok, violations = gate.inspect_candidate_diff(touched, "")
        self.assertTrue(ok, f"PermissionGate rejected: {violations}")

        for rel in ("scripts/barbell_shadow_arena.py", "scripts/deploy_polymarket_live.py", rel_test):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")


if __name__ == "__main__":
    unittest.main()
