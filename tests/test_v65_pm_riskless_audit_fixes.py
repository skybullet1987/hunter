from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.cross_venue_riskless_shadow import NormalizedBinaryMarket
from src.polymarket_research.detectors_complete_set_and_negrisk import (
    prove_multi_outcome_partition_completeness,
)
from src.polymarket_research.detectors_logical_and_specialized import (
    build_instrument_order_books,
    detect_family_g_sports_structures,
    normalize_universe_to_canonical_markets,
)
from src.polymarket_research.detectors_microstructure_and_portfolio import (
    MultiLegComponentDetector,
)
from src.polymarket_research.macro_counting_ctf_engine import (
    evaluate_locked_market_reward_carry,
    parse_aaa_gas_html,
)
from src.polymarket_research.riskless_expansion_v6_engines import _market_poly_haircut
from src.polymarket_research.riskless_frontier_v2_engine import (
    NbaPlayerPropRung,
    NbaPlayerPropSlate,
    evaluate_sp4_ingame_clinch_locks,
    link_and_parse_soccer_regulation_trees,
    parse_espn_nba_play_scoring_players,
)
from src.polymarket_research.riskless_frontier_v3_engine import (
    parse_espn_nba_extended_summary,
)
from src.polymarket_research.riskless_frontier_v4_engine import (
    scan_soc_corner_dominance_pairs,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _raw_metar_lines_have_oracle_contradiction,
    compute_running_metar_extrema,
    eval_sll_live_book_poll,
    run_protocol_v2_daemon_scan,
)
from src.polymarket_research.uma_nba_endgame_engine import (
    LiveNbaGameState,
    verify_uma_against_nba_live,
)
from src.polymarket_research.weather_metar_engine import (
    MetarObservation,
    WeatherBucket,
    WeatherEventSpec,
    has_metar_oracle_contradiction,
)


def _gamma_market(
    mid: str,
    cid: str,
    question: str,
    y_tok: str,
    n_tok: str,
    *,
    outcomes: list[str] | None = None,
    group_item_title: str = "",
    description: str = "Official league box score after full regulation.",
    sports_market_type: str = "",
    line: float | None = None,
    fallback_resolution_type: str = "",
    neg_risk: bool = False,
    tags: list[str] | None = None,
    end_date: str = "2026-12-01T23:00:00Z",
) -> dict:
    return {
        "id": mid,
        "conditionId": cid,
        "question": question,
        "groupItemTitle": group_item_title,
        "description": description,
        "resolutionSource": "official-league",
        "clobTokenIds": json.dumps([y_tok, n_tok]),
        "outcomes": json.dumps(outcomes or ["Yes", "No"]),
        "sportsMarketType": sports_market_type,
        "line": line,
        "fallbackResolutionType": fallback_resolution_type,
        "negRisk": neg_risk,
        "feesEnabled": False,
        "feeType": "zero_fees",
        "enableOrderBook": True,
        "acceptingOrders": True,
        "closed": False,
        "archived": False,
        "active": True,
        "endDate": end_date,
        "tags": tags or [],
    }


class TestV65PmRisklessAuditFixes(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Pillar 7 W_PRUNE1 `$` maintenance & neighbor-station anomalies
    # ------------------------------------------------------------------
    def test_w_prune1_maintenance_indicator_and_raw_line_vetoes(self) -> None:
        obs_clean = MetarObservation(
            icao="KLGA",
            utc_dt=datetime(2026, 11, 12, 17, 51, tzinfo=timezone.utc),
            local_dt=datetime(2026, 11, 12, 17, 51, tzinfo=timezone.utc),
            temp_c=20.0,
            has_t_remark=True,
            raw_line="METAR KLGA 121751Z 24010KT 10SM CLR 20/10 A3002 RMK AO2 SLP165",
            is_corrected=False,
            has_maintenance_indicator=False,
        )
        obs_maint = MetarObservation(
            icao="KLGA",
            utc_dt=datetime(2026, 11, 12, 18, 51, tzinfo=timezone.utc),
            local_dt=datetime(2026, 11, 12, 18, 51, tzinfo=timezone.utc),
            temp_c=24.0,
            has_t_remark=True,
            raw_line="METAR KLGA 121851Z 24010KT 10SM CLR 24/12 A3002 RMK AO2 SLP165 $",
            is_corrected=False,
            has_maintenance_indicator=True,
        )
        self.assertFalse(has_metar_oracle_contradiction([obs_clean]))
        self.assertTrue(has_metar_oracle_contradiction([obs_clean, obs_maint]))
        self.assertTrue(
            _raw_metar_lines_have_oracle_contradiction(
                ["METAR KLGA 121851Z 24010KT 10SM CLR 24/12 A3002 RMK AO2 SLP165 $"],
                station_icao="KLGA",
            )
        )
        self.assertIsNone(
            compute_running_metar_extrema(
                ["SPECI KLGA 121855Z 24012KT 10SM CLR 31/10 A3000 RMK AO2 $"],
                unit="F",
                station_icao="KLGA",
            )
        )

    def test_w_prune1_pillar7_blocks_maintenance_and_neighbor_anomaly(self) -> None:
        now = time.time()
        loc_dt = datetime.fromtimestamp(now, tz=timezone.utc)
        obs_date = loc_dt.date()
        end_iso = (loc_dt + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ")

        spec = WeatherEventSpec(
            event_id="ev_w_klga",
            slug="klga-high-temp",
            series_slug="highest-temperature-in-nyc",
            title="Highest temperature in New York on today?",
            icao="KLGA",
            city="New York",
            lat=40.7769,
            lon=-73.8740,
            tz_name="UTC",
            obs_date=obs_date,
            metric="HIGH",
            unit="F",
            fee_type="zero_fees",
            end_date_iso=end_iso,
            buckets=[
                WeatherBucket("m1", "c1", "58-59°F", "58-59F?", "y1", "n1", "F", 58.0, 59.0),
                WeatherBucket("m2", "c2", "64-65°F", "64-65F?", "y2", "n2", "F", 64.0, 65.0),
                WeatherBucket("m3", "c3", "70-71°F", "70-71F?", "y3", "n3", "F", 70.0, 71.0),
            ],
        )

        async def _fake_books(toks, timeout=3.0):
            return {
                t: {
                    "bids": [{"price": "0.94", "size": "50"}],
                    "asks": [{"price": "0.96", "size": "100"}],
                }
                for t in toks
            }

        def _make_daemon_with_obs(klga_obs: list[MetarObservation], kjfk_obs: list[MetarObservation]):
            d = Alpha124ShadowDaemon(single_scan=False)
            d.weather_events = {spec.slug: spec}
            d.shadow_positions = {}
            d.closed_positions = []
            d.entered_keys.clear()
            d.inflight_keys.clear()
            d.fetch_books_batch = _fake_books
            d.metar_cache = {
                f"KLGA_{obs_date.isoformat()}": (now, klga_obs),
                f"KJFK_{obs_date.isoformat()}": (now, kjfk_obs),
                f"KEWR_{obs_date.isoformat()}": (now, kjfk_obs),
                f"KTEB_{obs_date.isoformat()}": (now, kjfk_obs),
            }
            return d

        ts_obs = loc_dt.replace(minute=51, second=0, microsecond=0)
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch("src.polymarket_research.alpha_124_shadow_daemon.STATE_FILE", Path(tmp) / "state.json"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.LEDGER_FILE", Path(tmp) / "ledger.jsonl"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", Path(tmp) / "cands.jsonl"),
            ):
                # Case A: maintenance `$` flag -> Pillar 7 must block emission
                obs_maint = [
                    MetarObservation(
                        icao="KLGA",
                        utc_dt=ts_obs,
                        local_dt=ts_obs,
                        temp_c=20.0,  # 68F would eliminate 58-59F
                        has_t_remark=True,
                        raw_line="METAR KLGA 121751Z 24010KT 10SM CLR 20/10 A3002 RMK AO2 T02000100 $",
                        has_maintenance_indicator=True,
                    )
                ]
                obs_nb_20 = [
                    MetarObservation(
                        icao="KJFK",
                        utc_dt=ts_obs,
                        local_dt=ts_obs,
                        temp_c=20.0,
                        has_t_remark=True,
                        raw_line="METAR KJFK 121751Z 24010KT 10SM CLR 20/10 A3002 RMK AO2 T02000100",
                    )
                ]
                d_a = _make_daemon_with_obs(obs_maint, obs_nb_20)
                opps_a: list[dict] = []
                asyncio.run(run_protocol_v2_daemon_scan(d_a, opps_a, now_ts=now))
                self.assertEqual([o for o in opps_a if o.get("sleeve") == "W_PRUNE1_DEAD_NO_BOND"], [])

                # Case B: clean sensor but +12C spatial outlier vs neighbors -> Pillar 7 must block
                obs_spike = [
                    MetarObservation(
                        icao="KLGA",
                        utc_dt=ts_obs,
                        local_dt=ts_obs,
                        temp_c=32.0,
                        has_t_remark=True,
                        raw_line="METAR KLGA 121751Z 24010KT 10SM CLR 32/10 A3002 RMK AO2 T03200100",
                        has_maintenance_indicator=False,
                    )
                ]
                d_b = _make_daemon_with_obs(obs_spike, obs_nb_20)
                opps_b: list[dict] = []
                asyncio.run(run_protocol_v2_daemon_scan(d_b, opps_b, now_ts=now))
                self.assertEqual([o for o in opps_b if o.get("sleeve") == "W_PRUNE1_DEAD_NO_BOND"], [])

                # Case C: clean sensor + corroborated neighbors -> Pillar 7 emits dead NO bond
                obs_clean = [
                    MetarObservation(
                        icao="KLGA",
                        utc_dt=ts_obs,
                        local_dt=ts_obs,
                        temp_c=20.0,  # 68F eliminates 58-59F and 64-65F
                        has_t_remark=True,
                        raw_line="METAR KLGA 121751Z 24010KT 10SM CLR 20/10 A3002 RMK AO2 T02000100",
                        has_maintenance_indicator=False,
                    )
                ]
                d_c = _make_daemon_with_obs(obs_clean, obs_nb_20)
                opps_c: list[dict] = []
                asyncio.run(run_protocol_v2_daemon_scan(d_c, opps_c, now_ts=now))
                self.assertTrue(any(o.get("sleeve") == "W_PRUNE1_DEAD_NO_BOND" for o in opps_c))

    # ------------------------------------------------------------------
    # 2. BOND1 `6892958` NBA Prop Verification, UMA Expiry & Ask Collapse
    # ------------------------------------------------------------------
    def test_bond1_nba_player_prop_and_uma_expiry_and_ask_collapse(self) -> None:
        now = time.time()
        # 2a. Player prop O/U verification blocks false-propose Sengun 5 REB < 11.5
        game = LiveNbaGameState(
            game_id="g1",
            start_ts=now - 10800.0,
            state="post",
            completed=True,
            period=4,
            clock_sec=0.0,
            home_name="Houston Rockets",
            home_abbr="HOU",
            home_score=115,
            away_name="Washington Wizards",
            away_abbr="WAS",
            away_score=100,
        )
        m_prop = {
            "question": "Alperen Şengün: Rebounds O/U 11.5",
            "groupItemTitle": "Alperen Şengün: Rebounds O/U 11.5",
            "outcomes": json.dumps(["Yes", "No"]),
            "events": [{"title": "Washington Wizards vs Houston Rockets"}],
            "endDate": datetime.fromtimestamp(now - 10800.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        ok_bad, msg_bad = verify_uma_against_nba_live(
            m_prop,
            0,
            [game],
            player_stats={"alperen sengun": {"points": 22, "rebounds": 5, "assists": 4}},
        )
        self.assertFalse(ok_bad)
        self.assertIn("NBA_PLAYER_PROP_CONTRADICTS_PROPOSAL", msg_bad)

        ok_good, _ = verify_uma_against_nba_live(
            m_prop,
            0,
            [game],
            player_stats={"alperen sengun": {"points": 22, "rebounds": 14, "assists": 4}},
        )
        self.assertTrue(ok_good)

        # 2b. `eval_sll_live_book_poll`: empty bids + ask collapse (< posted - 0.015) triggers ADVERSE
        act_collapse, _, _, rsn_collapse = eval_sll_live_book_poll(
            {"bids": [{"price": "0.005", "size": "100"}], "asks": []},
            {"bids": [], "asks": [{"price": "0.250", "size": "100"}]},
            {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 0.999},
            posted_px=0.985,
            min_rb=0.950,
            max_rb=0.995,
            max_opp=0.015,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=300.0,
            b1_buried_s=90.0,
            exp_ts=time.time() + 1800.0,
            buried_since_mono=None,
        )
        self.assertEqual(act_collapse, "ADVERSE")
        self.assertIn("win_ask_collapse", rsn_collapse)

        # 2c. `eval_sll_live_book_poll`: past UMA expiration without post-liveness re-verification -> ADVERSE
        act_exp, _, _, rsn_exp = eval_sll_live_book_poll(
            {"bids": [{"price": "0.005", "size": "100"}], "asks": []},
            {"bids": [{"price": "0.986", "size": "100"}], "asks": [{"price": "0.996", "size": "100"}]},
            {
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "p_model": 0.999,
                "uma_expiration_ts": time.time() - 5.0,
                "uma_post_liveness_verified": False,
            },
            posted_px=0.986,
            min_rb=0.950,
            max_rb=0.995,
            max_opp=0.015,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=300.0,
            b1_buried_s=90.0,
            exp_ts=time.time() + 600.0,
            buried_since_mono=None,
        )
        self.assertEqual(act_exp, "ADVERSE")
        self.assertEqual(rsn_exp, "uma_liveness_expired_unconfirmed")

    def test_daemon_pending_maker_cancels_on_uma_expiry_and_ask_collapse(self) -> None:
        now = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch("src.polymarket_research.alpha_124_shadow_daemon.STATE_FILE", Path(tmp) / "state.json"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.LEDGER_FILE", Path(tmp) / "ledger.jsonl"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", Path(tmp) / "cands.jsonl"),
            ):
                d = Alpha124ShadowDaemon(single_scan=False)
                d.closed_positions = []
                d.shadow_positions = {}
                d.entered_keys.clear()
                d.inflight_keys.clear()
                d.pending_maker_orders = {
                    "BOND1_EXP": {
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "dedupe_key": "BOND1_EXP",
                        "asset_or_city": "UMA",
                        "title": "Expired Liveness",
                        "side": "YES",
                        "token_id": "tok_exp",
                        "resting_bid": 0.988,
                        "stake_usd": 98.8,
                        "shares": 100.0,
                        "fee_rate": 0.0,
                        "p_model_at_post": 0.999,
                        "close_ts": now + 300.0,
                        "created_ts": now - 100.0,
                        "posted_ts": now - 100.0,
                        "cancel_ts": now + 600.0,
                        "extra": {"expiration_ts": now - 2.0},
                        "fill_mode": "QUEUE_DEPTH_ONLY",
                        "queue_ahead_usd": 10.0,
                    },
                    "BOND1_CRSH": {
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "dedupe_key": "BOND1_CRSH",
                        "asset_or_city": "UMA",
                        "title": "Ask Collapsed Post-Dispute",
                        "side": "YES",
                        "token_id": "tok_crsh",
                        "resting_bid": 0.991,
                        "stake_usd": 99.1,
                        "shares": 100.0,
                        "fee_rate": 0.0,
                        "p_model_at_post": 0.999,
                        "close_ts": now + 3600.0,
                        "created_ts": now - 60.0,
                        "posted_ts": now - 60.0,
                        "cancel_ts": now + 1800.0,
                        "extra": {"expiration_ts": now + 3600.0},
                        "fill_mode": "QUEUE_DEPTH_ONLY",
                        "queue_ahead_usd": 10.0,
                    },
                }

                async def _fake_books(toks, timeout=3.0):
                    return {
                        "tok_exp": {"bids": [{"price": "0.988", "size": "100"}], "asks": [{"price": "0.995", "size": "100"}]},
                        "tok_crsh": {"bids": [{"price": "0.020", "size": "100"}], "asks": [{"price": "0.180", "size": "100"}]},
                    }

                d.fetch_books_batch = _fake_books
                asyncio.run(d.manage_pending_maker_orders())
                self.assertEqual(d.pending_maker_orders, {})
                self.assertEqual(d.shadow_positions, {})
                ledger_lines = [json.loads(ln) for ln in (Path(tmp) / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
                reasons = {r.get("dedupe_key"): r.get("reason") for r in ledger_lines if r.get("event") == "SHADOW_MAKER_CANCEL"}
                self.assertEqual(reasons.get("BOND1_EXP"), "UMA_LIVENESS_EXPIRED_CANCEL")
                self.assertEqual(reasons.get("BOND1_CRSH"), "UMA_WIN_BOOK_SHOCK_COLLAPSE")

    # ------------------------------------------------------------------
    # 3. SP4 `6954609` Play-by-Play Stat Reconciliation + 2-Poll Persistence
    # ------------------------------------------------------------------
    def test_sp4_play_by_play_min_reconciliation_and_extended_summary(self) -> None:
        summary = {
            "boxscore": {
                "players": [
                    {
                        "statistics": [
                            {
                                "names": ["MIN", "FG", "3PT", "FT", "REB", "AST", "STL", "BLK", "TO", "PF", "+/-", "PTS"],
                                "keys": [
                                    "minutes",
                                    "fieldGoalsMade-fieldGoalsAttempted",
                                    "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
                                    "freeThrowsMade-freeThrowsAttempted",
                                    "rebounds",
                                    "assists",
                                    "steals",
                                    "blocks",
                                    "turnovers",
                                    "fouls",
                                    "plusMinus",
                                    "points",
                                ],
                                "athletes": [
                                    {"athlete": {"id": "a1", "displayName": "Kelly Oubre Jr."}, "stats": ["30", "6-10", "2-4", "2-2", "4", "2", "1", "0", "1", "2", "+5", "16"]},
                                ],
                            }
                        ]
                    }
                ]
            },
            "plays": [
                {"scoringPlay": True, "scoreValue": 2, "text": "Kelly Oubre Jr. makes two point jumper", "participants": [{"athlete": {"id": "a1"}}]},
                {"scoringPlay": True, "scoreValue": 3, "text": "Kelly Oubre Jr. makes 25-foot three point jumper", "participants": [{"athlete": {"id": "a1"}}]},
                {"scoringPlay": True, "scoreValue": 1, "text": "Kelly Oubre Jr. makes free throw 1 of 1", "participants": [{"athlete": {"id": "a1"}}]},
                {"scoringPlay": True, "scoreValue": 2, "text": "Kelly Oubre Jr. makes driving layup", "participants": [{"athlete": {"id": "a1"}}]},
                {"scoringPlay": True, "scoreValue": 3, "text": "Kelly Oubre Jr. makes 26-foot three point jumper", "participants": [{"athlete": {"id": "a1"}}]},
                {"scoringPlay": True, "scoreValue": 3, "text": "Kelly Oubre Jr. makes step back three point jumper", "participants": [{"athlete": {"id": "a1"}}]},
            ],  # total 2+3+1+2+3+3 = 14 pts (boxscore glitch says 16 > 15.5)
        }
        play_stats = parse_espn_nba_play_scoring_players(summary)
        self.assertEqual(play_stats["kelly oubre"]["points"], 14)
        self.assertEqual(play_stats["kelly oubre"]["threes"], 3)

        ext = parse_espn_nba_extended_summary(summary)
        self.assertIn("play_stats", ext)
        self.assertEqual(ext["play_stats"]["kelly oubre"]["points"], 14)

        now = time.time()
        rung = NbaPlayerPropRung(
            event_id="ev_sp4",
            event_slug="nba-phi-bos-2026-11-12",
            game_title="76ers vs Celtics",
            market_id="m_oubre",
            condition_id="c_oubre",
            player_name="Kelly Oubre Jr.",
            player_key="kelly oubre",
            stat_type="points",
            line=15.5,
            yes_token="tok_o_y",
            no_token="tok_o_n",
            fee_rate=0.0,
            tipoff_ts=now - 3600.0,
            settle_est_ts=now + 3600.0,
            home_team="Boston Celtics",
            away_team="Philadelphia 76ers",
        )
        slate = NbaPlayerPropSlate(
            event_id="ev_sp4",
            slug="nba-phi-bos-2026-11-12",
            title="76ers vs Celtics",
            tipoff_ts=now - 3600.0,
            settle_est_ts=now + 3600.0,
            home_team="Boston Celtics",
            away_team="Philadelphia 76ers",
            props_by_player_stat={("kelly oubre", "points"): [rung]},
        )
        g_live = LiveNbaGameState(
            game_id="g_phi_bos",
            start_ts=now - 3600.0,
            state="in",
            completed=False,
            period=3,
            clock_sec=240.0,
            home_name="Boston Celtics",
            home_abbr="BOS",
            home_score=80,
            away_name="Philadelphia 76ers",
            away_abbr="PHI",
            away_score=78,
        )
        # Discrepancy 16 (box) vs 14 (plays) -> line 15.5 MUST NOT clinch!
        locks_bad = evaluate_sp4_ingame_clinch_locks(
            slate,
            g_live,
            {"kelly oubre": {"points": 16}},
            play_stats=play_stats,
        )
        self.assertEqual(locks_bad, [])

        # Corroborated 18 plays vs 18 box (>= 15 + 2 = 17) -> line 15.5 DOES clinch
        locks_good = evaluate_sp4_ingame_clinch_locks(
            slate,
            g_live,
            {"kelly oubre": {"points": 18}},
            play_stats={"kelly oubre": {"points": 18, "threes": 3}},
        )
        self.assertEqual(len(locks_good), 1)
        self.assertEqual(locks_good[0]["rung"].market_id, "m_oubre")

    def test_sp4_daemon_requires_two_poll_persistence(self) -> None:
        from types import SimpleNamespace

        now = time.time()
        d = Alpha124ShadowDaemon(single_scan=False)
        d.shadow_positions = {}
        d.closed_positions = []
        d._sp4_confirm_tracker = {}
        rung = NbaPlayerPropRung(
            event_id="ev_sp4",
            event_slug="nba-phi-bos-2026-11-12",
            game_title="76ers vs Celtics",
            market_id="m_sp4_1",
            condition_id="c_sp4_1",
            player_name="Kelly Oubre Jr.",
            player_key="kelly oubre",
            stat_type="points",
            line=15.5,
            yes_token="tok_sp4_y",
            no_token="tok_sp4_n",
            fee_rate=0.0,
            tipoff_ts=now - 3600.0,
            settle_est_ts=now + 3600.0,
            home_team="Boston Celtics",
            away_team="Philadelphia 76ers",
        )
        d.nba_games = {
            "ev_sp4": SimpleNamespace(
                team_a="Philadelphia 76ers",
                team_b="Boston Celtics",
                tipoff_ts=now - 3600.0,
            )
        }
        d.nba_prop_slates = {
            "ev_sp4": NbaPlayerPropSlate(
                event_id="ev_sp4",
                slug="nba-phi-bos-2026-11-12",
                title="76ers vs Celtics",
                tipoff_ts=now - 3600.0,
                settle_est_ts=now + 3600.0,
                home_team="Boston Celtics",
                away_team="Philadelphia 76ers",
                props_by_player_stat={("kelly oubre", "points"): [rung]},
            )
        }
        d.nba_subperiod_slates = {}
        g_live = LiveNbaGameState(
            game_id="g_espn_1",
            start_ts=now - 3600.0,
            state="in",
            completed=False,
            period=3,
            clock_sec=180.0,
            home_name="Boston Celtics",
            home_abbr="BOS",
            home_score=90,
            away_name="Philadelphia 76ers",
            away_abbr="PHI",
            away_score=85,
        )
        d.live_nba_board = [g_live]

        async def _fake_books(toks, timeout=3.0):
            return {
                "tok_sp4_y": {"bids": [{"price": "0.94", "size": "50"}], "asks": [{"price": "0.96", "size": "100"}]},
                "tok_sp4_n": {"bids": [{"price": "0.01", "size": "50"}], "asks": [{"price": "0.05", "size": "100"}]},
            }

        d.fetch_books_batch = _fake_books

        def _fake_full_summary(gid):
            return ({"kelly oubre": {"points": 18}}, {"play_stats": {"kelly oubre": {"points": 18}}})

        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch("src.polymarket_research.alpha_124_shadow_daemon.STATE_FILE", Path(tmp) / "state.json"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.LEDGER_FILE", Path(tmp) / "ledger.jsonl"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", Path(tmp) / "cands.jsonl"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.fetch_espn_nba_full_summary_sync", side_effect=_fake_full_summary),
            ):
                d.entered_keys.clear()
                d.inflight_keys.clear()
                opps_1: list[dict] = []
                asyncio.run(d._scan_sp4_live_nba_stat_locks(opps_1, now))
                self.assertEqual(opps_1, [])  # 1st poll seeds persistence tracker only

                opps_2: list[dict] = []
                asyncio.run(d._scan_sp4_live_nba_stat_locks(opps_2, now + 5.0))
                self.assertEqual(opps_2, [])  # < 12s elapsed, still suppressed

                opps_3: list[dict] = []
                asyncio.run(d._scan_sp4_live_nba_stat_locks(opps_3, now + 14.0))
                self.assertEqual(len(opps_3), 1)

    # ------------------------------------------------------------------
    # 4. GAS1 `7015786` AAA Table Parser & Overnight Stale Gate
    # ------------------------------------------------------------------
    def test_gas1_parse_aaa_gas_html_prefers_table_cells_over_legend(self) -> None:
        html = """
        <div>Price as of 11/13/26</div>
        <div>Legend: $2.950 $3.150 $3.350 $3.550</div>
        <table>
          <tr><th>Fuel</th><th>Regular</th><th>Mid-Grade</th><th>Premium</th><th>Diesel</th></tr>
          <tr><td>Current Avg.</td><td>$3.6540</td><td>$4.010</td><td>$4.350</td><td>$3.980</td></tr>
          <tr><td>Yesterday Avg.</td><td>$3.4120</td><td>$3.890</td><td>$4.220</td><td>$3.910</td></tr>
        </table>
        """
        parsed = parse_aaa_gas_html(html)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["as_of_date"], "2026-11-13")
        self.assertAlmostEqual(parsed["current_regular"], 3.6540, places=4)
        self.assertAlmostEqual(parsed["yesterday_regular"], 3.4120, places=4)

        compact_html = "Price as of 11/13/26 | Current Avg. $3.5120 | Yesterday Avg. $3.4890 | $3.800 $4.100"
        parsed_c = parse_aaa_gas_html(compact_html)
        self.assertIsNotNone(parsed_c)
        self.assertAlmostEqual(parsed_c["current_regular"], 3.5120, places=4)

    def test_gas1_overnight_prepublish_stale_gate(self) -> None:
        now = time.time()
        now_dt = datetime.fromtimestamp(now, tz=timezone.utc)
        today_str = now_dt.strftime("%Y-%m-%d")
        # 8 hours before close (> 21600s) -> simulates 09:00 UTC before noon ET close
        end_8h = (now_dt + timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")

        def _make_gas_daemon(aaa_payload: dict):
            d = Alpha124ShadowDaemon(single_scan=False)
            d.shadow_positions = {}
            d.closed_positions = []
            d.entered_keys.clear()
            d.inflight_keys.clear()
            d.gas_events_raw = {
                "us-gas-price-daily": [
                    {
                        "slug": f"us-gas-price-on-{today_str}",
                        "title": f"US National Regular Gas on {today_str}",
                        "endDate": end_8h,
                        "negRisk": False,
                        "closed": False,
                        "markets": [
                            {
                                "id": "gas_m1",
                                "conditionId": "0xc_g1",
                                "groupItemTitle": "$3.60 - $3.70",
                                "question": f"US regular gas $3.60 - $3.70 on {today_str}?",
                                "clobTokenIds": json.dumps(["tg_y", "tg_n"]),
                                "negRisk": False,
                                "closed": False,
                            }
                        ],
                    }
                ]
            }

            async def _fake_books(toks, timeout=3.0):
                return {
                    "tg_y": {"bids": [{"price": "0.94", "size": "50"}], "asks": [{"price": "0.96", "size": "100"}]},
                    "tg_n": {"bids": [{"price": "0.01", "size": "50"}], "asks": [{"price": "0.05", "size": "100"}]},
                }

            async def _noop_uma(opps_out, now_ts=None):
                return None

            d.fetch_books_batch = _fake_books
            d.scan_uma_resolution_bonds = _noop_uma
            return d, aaa_payload

        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch("src.polymarket_research.alpha_124_shadow_daemon.STATE_FILE", Path(tmp) / "state.json"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.LEDGER_FILE", Path(tmp) / "ledger.jsonl"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", Path(tmp) / "cands.jsonl"),
            ):
                # Unchanged vs yesterday at > 6h before close -> blocked (stale overnight carry)
                d_stale, pay_stale = _make_gas_daemon({"as_of_date": today_str, "current_regular": 3.6540, "yesterday_regular": 3.6540})
                opps_stale: list[dict] = []
                with patch("src.polymarket_research.alpha_124_shadow_daemon.fetch_aaa_national_gas_sync", return_value=pay_stale):
                    asyncio.run(d_stale._scan_phase2_macro_counting_gas(opps_stale, now))
                self.assertEqual([o for o in opps_stale if o.get("sleeve") == "GAS1_AAA_GASOLINE_LOCK"], [])

                # Updated (>= $0.0005 delta vs yesterday) at > 6h before close -> permitted
                d_fresh, pay_fresh = _make_gas_daemon({"as_of_date": today_str, "current_regular": 3.6540, "yesterday_regular": 3.4120})
                opps_fresh: list[dict] = []
                with patch("src.polymarket_research.alpha_124_shadow_daemon.fetch_aaa_national_gas_sync", return_value=pay_fresh):
                    asyncio.run(d_fresh._scan_phase2_macro_counting_gas(opps_fresh, now))
                self.assertTrue(any(o.get("sleeve") == "GAS1_AAA_GASOLINE_LOCK" for o in opps_fresh))

    # ------------------------------------------------------------------
    # 5. Tier 1 Safety Vetoes (`fallbackResolutionType`, `1H=>FG`, `fee_exponent`)
    # ------------------------------------------------------------------
    def test_tier1_fallback_resolution_type_and_1h_fg_vetoes_and_fee_exponent(self) -> None:
        # 5a. `prove_multi_outcome_partition_completeness` blocks fallback mismatch
        ev_fb = {
            "id": "ev_fb_mis",
            "title": "Test Event",
            "negRisk": True,
            "negRiskAugmented": False,
        }
        mkts_fb = [
            _gamma_market("m1", "c1", "Outcome A", "ya", "na", fallback_resolution_type="equal_split", neg_risk=True),
            _gamma_market("m2", "c2", "Outcome B", "yb", "nb", fallback_resolution_type="none", neg_risk=True),
            _gamma_market("m3", "c3", "Outcome C", "yc", "nc", fallback_resolution_type="equal_split", neg_risk=True),
        ]
        proof = prove_multi_outcome_partition_completeness(ev_fb, mkts_fb)
        self.assertFalse(proof.is_valid_complete_set)
        self.assertTrue(any("FALLBACK_RESOLUTION_TYPE_MISMATCH" in d_rsn for d_rsn in proof.disqualifiers))

        # 5b. `MultiLegComponentDetector` M1/M2 flags fallback mismatch (`none` vs ``)
        mkts_m = [
            _gamma_market("m1", "c1", "Will A win?", "my1", "mn1", group_item_title="A", fallback_resolution_type="none", neg_risk=True),
            _gamma_market("m2", "c2", "Will B win?", "my2", "mn2", group_item_title="B", fallback_resolution_type="", neg_risk=True),
            _gamma_market("m3", "c3", "Will C win?", "my3", "mn3", group_item_title="C", fallback_resolution_type="", neg_risk=True),
        ]
        books_m = {}
        for yt, nt in [("my1", "mn1"), ("my2", "mn2"), ("my3", "mn3")]:
            books_m[yt] = {"bids": [{"price": "0.28", "size": "100"}], "asks": [{"price": "0.30", "size": "100"}]}
            books_m[nt] = {"bids": [{"price": "0.60", "size": "100"}], "asks": [{"price": "0.62", "size": "100"}]}
        det = MultiLegComponentDetector(reconciled_nav_usd=600.0)
        cands_m = det.scan_events_and_graph(
            [{"id": "ev_m_fb", "negRisk": True, "negRiskAugmented": False, "markets": mkts_m}],
            books_m,
        )
        m1_cands = [c for c in cands_m if c.sub_type == "M1_CLOSED_PARTITION_MULTI_OUTCOME_BUY_ALL"]
        m2_cands = [c for c in cands_m if c.sub_type == "M2_NEGRISK_M_NO_CONVERT_SUBSET"]
        self.assertEqual(m2_cands, [])
        if m1_cands:
            self.assertNotEqual(m1_cands[0].opportunity_class, "CLASS_A_MATHEMATICALLY_RISKLESS")
            self.assertTrue(any("FALLBACK_RESOLUTION_TYPE_MISMATCH" in x for x in m1_cands[0].disqualifiers))

        # 5c. `SOC1` (`link_and_parse_soccer_regulation_trees`) blocks fallback mismatch and incomplete-1H 50-50
        ev_3way = {
            "id": "e_3w",
            "slug": "epl-ars-che-2026-11-20",
            "title": "Arsenal vs Chelsea",
            "endDate": "2026-11-20T18:00:00Z",
            "markets": [
                _gamma_market(
                    "s1", "cs1", "Will Arsenal win on 2026-11-20?", "sy1", "sn1",
                    description="Official EPL regulation 90m plus stoppage time. Match abandoned -> void.",
                    fallback_resolution_type="none",
                ),
                _gamma_market(
                    "s2", "cs2", "Will Arsenal vs Chelsea end in a draw?", "sy2", "sn2",
                    description="Official EPL regulation 90m plus stoppage time. Match abandoned -> void.",
                    fallback_resolution_type="none",
                ),
                _gamma_market(
                    "s3", "cs3", "Will Chelsea win on 2026-11-20?", "sy3", "sn3",
                    description="Official EPL regulation 90m plus stoppage time. Match abandoned -> void.",
                    fallback_resolution_type="none",
                ),
            ],
        }
        ev_more = {
            "id": "e_more",
            "slug": "epl-ars-che-2026-11-20-more-markets",
            "title": "Arsenal vs Chelsea - More Markets",
            "endDate": "2026-11-20T18:00:00Z",
            "markets": [
                _gamma_market(
                    "s4", "cs4", "Arsenal vs Chelsea: 1st Half Winner - Arsenal", "sy4", "sn4",
                    description="1st Half incomplete resolves 50-50.",
                    fallback_resolution_type="equal_split",
                ),
            ],
        }
        self.assertEqual(link_and_parse_soccer_regulation_trees([ev_3way, ev_more]), {})

        # 5d. `SOC_CORNERS` blocks asymmetric `none` vs `` `fallbackResolutionType`
        ev_corners = {
            "id": "ev_c",
            "slug": "epl-ars-che-corners",
            "title": "Arsenal vs Chelsea Corners",
            "endDate": "2026-11-20T18:00:00Z",
            "markets": [
                _gamma_market(
                    "c1", "cc1", "Will Total Corners be Over 8.5?", "cy1", "cn1",
                    group_item_title="Over 8.5 Corners",
                    fallback_resolution_type="none",
                ),
                _gamma_market(
                    "c2", "cc2", "Will Total Corners be Over 9.5?", "cy2", "cn2",
                    group_item_title="Over 9.5 Corners",
                    fallback_resolution_type="",
                ),
            ],
        }
        self.assertEqual(
            scan_soc_corner_dominance_pairs(
                [ev_corners],
                {"cy1": 0.45, "cn1": 0.40, "cy2": 0.35, "cn2": 0.60},
            ),
            [],
        )

        # 5e. Family G (`_finalize_g_pair`) / `detect_family_g_sports_structures` flags `SOC_1H_TO_FG_INCOMPLETE_HALF_5050_VETO`
        g_mkts = normalize_universe_to_canonical_markets(
            [
                {
                    "id": "ev_g_soc",
                    "slug": "epl-ars-che-2026-11-20",
                    "title": "Arsenal vs Chelsea",
                    "tags": ["soccer", "epl"],
                    "markets": [
                        _gamma_market(
                            "g_1h", "cg1", "Arsenal vs Chelsea: 1st Half Total Goals O/U 0.5", "gy1", "gn1",
                            outcomes=["Over", "Under"],
                            description="If 1st Half is abandoned before completion, market resolves 50-50.",
                            sports_market_type="first_half_total_goals",
                            line=0.5,
                            tags=["soccer", "epl"],
                        ),
                        _gamma_market(
                            "g_fg", "cg2", "Arsenal vs Chelsea: Total Goals O/U 0.5", "gy2", "gn2",
                            outcomes=["Over", "Under"],
                            description="Full 90m plus stoppage time; postponed or abandoned match voids 100%.",
                            sports_market_type="totals",
                            line=0.5,
                            tags=["soccer", "epl"],
                        ),
                    ],
                }
            ]
        )
        g_books = build_instrument_order_books(
            g_mkts,
            {
                "gy1": {"bids": [{"price": "0.60", "size": "50"}], "asks": [{"price": "0.62", "size": "50"}]},
                "gn1": {"bids": [{"price": "0.35", "size": "50"}], "asks": [{"price": "0.37", "size": "50"}]},
                "gy2": {"bids": [{"price": "0.90", "size": "50"}], "asks": [{"price": "0.92", "size": "50"}]},
                "gn2": {"bids": [{"price": "0.05", "size": "50"}], "asks": [{"price": "0.07", "size": "50"}]},
            },
        )
        g_opps, _g_stats = detect_family_g_sports_structures(g_mkts, g_books)
        for opp in g_opps:
            self.assertFalse(opp.rule_verified)
            self.assertIn("SOC_1H_TO_FG_INCOMPLETE_HALF_5050_VETO", opp.divergence_or_rejection_reasons)
        from src.polymarket_research.detectors_logical_and_specialized import detect_all_novel_polymarket_2leg_polytopes

        novel_opps = detect_all_novel_polymarket_2leg_polytopes(g_mkts, g_books)
        self.assertTrue(
            all(
                (not o.rule_verified) and ("SOC_1H_TO_FG_INCOMPLETE_HALF_5050_VETO" in o.divergence_or_rejection_reasons)
                for o in novel_opps
            )
        )
        # Also test `_build_verified_2leg_opp` directly on 1H vs FG corner pair with mismatched 50-50 clause
        corner_1h_fg = normalize_universe_to_canonical_markets(
            [
                {
                    "id": "ev_c_1h_fg",
                    "slug": "epl-ars-che-corners-2026-11-20",
                    "title": "Arsenal vs Chelsea Corners",
                    "tags": ["soccer", "epl"],
                    "markets": [
                        _gamma_market(
                            "c_1h", "cc1h", "Arsenal vs Chelsea: 1st Half Corners O/U 4.5", "cy1h", "cn1h",
                            outcomes=["Over", "Under"],
                            description="1st Half incomplete settles 50-50.",
                            line=4.5,
                            tags=["soccer", "epl"],
                        ),
                        _gamma_market(
                            "c_fg", "ccfg", "Arsenal vs Chelsea: Corners O/U 4.5", "cyfg", "cnfg",
                            outcomes=["Over", "Under"],
                            description="Full 90m regulation; match postponed voids.",
                            line=4.5,
                            tags=["soccer", "epl"],
                        ),
                    ],
                }
            ]
        )
        corner_books = build_instrument_order_books(
            corner_1h_fg,
            {
                "cy1h": {"bids": [{"price": "0.60", "size": "50"}], "asks": [{"price": "0.62", "size": "50"}]},
                "cn1h": {"bids": [{"price": "0.35", "size": "50"}], "asks": [{"price": "0.37", "size": "50"}]},
                "cyfg": {"bids": [{"price": "0.90", "size": "50"}], "asks": [{"price": "0.92", "size": "50"}]},
                "cnfg": {"bids": [{"price": "0.05", "size": "50"}], "asks": [{"price": "0.07", "size": "50"}]},
            },
        )
        c_novel = detect_all_novel_polymarket_2leg_polytopes(corner_1h_fg, corner_books)
        self.assertTrue(all(not o.proof.is_mathematically_proven_arb for o in c_novel))

        # 5f. `_market_poly_haircut` propagates `fee_exponent` (`exp=2` < `exp=1` at p=0.50)
        mkt_e1 = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="m_e1",
            slug="s_e1",
            title="Test e1",
            category="crypto",
            fee_enabled=True,
            fee_rate_bps=1000.0,
            fee_exponent=1.0,
        )
        mkt_e2 = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="m_e2",
            slug="s_e2",
            title="Test e2",
            category="crypto",
            fee_enabled=True,
            fee_rate_bps=1000.0,
            fee_exponent=2.0,
        )
        self.assertLess(_market_poly_haircut(mkt_e2, 0.50), _market_poly_haircut(mkt_e1, 0.50))

    # ------------------------------------------------------------------
    # 6. v6.5 Polytope Daemon Slimming, Live Emit & MKR Reward Carry
    # ------------------------------------------------------------------
    def test_v65_gamma_slim_retains_metadata_and_live_box_emit_wired(self) -> None:
        raw_ev = {
            "id": "ev_ufc",
            "slug": "ufc-320-main",
            "title": "UFC 320: Pereira vs Ankalaev",
            "description": "A" * 1500,
            "tags": [f"t{i}" for i in range(25)],
            "image": "https://example.com/img.png",
            "markets": [
                {
                    "id": "m_u1",
                    "description": "B" * 1500,
                    "tags": [f"m{i}" for i in range(20)],
                    "image": "drop_me",
                }
            ],
        }
        slim_default = Alpha124ShadowDaemon._slim_raw_gamma_event(raw_ev)
        self.assertNotIn("description", slim_default)
        self.assertNotIn("tags", slim_default)
        self.assertNotIn("description", slim_default["markets"][0])
        slim = Alpha124ShadowDaemon._slim_raw_gamma_event(raw_ev, keep_polytope_text=True)
        self.assertEqual(len(slim["description"]), 1200)
        self.assertEqual(len(slim["tags"]), 16)
        self.assertNotIn("image", slim)
        self.assertEqual(len(slim["markets"][0]["description"]), 1200)
        self.assertEqual(len(slim["markets"][0]["tags"]), 16)

        # Verify `_scan_multisport_novel_polytopes_and_corners` forwards verified 2-leg boxes to `emit_live_two_leg_box_candidate`
        now = time.time()
        end_3h = (datetime.fromtimestamp(now, tz=timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with tempfile.TemporaryDirectory() as tmp:
            d = Alpha124ShadowDaemon(single_scan=False)
            d.shadow_positions = {}
            d.closed_positions = []
            d.entered_keys.clear()
            d.inflight_keys.clear()
            d.multisport_events_raw = {
                "UFC": [
                    {
                        "id": "ev_ufc_box",
                        "slug": "ufc-320-pereira-ankalaev",
                        "title": "UFC 320: Pereira vs Ankalaev",
                        "endDate": end_3h,
                        "tags": ["ufc", "mma"],
                        "markets": [
                            _gamma_market(
                                "u_m1",
                                "cu1",
                                "UFC 320: Will Alex Pereira win by KO/TKO or Submission vs Magomed Ankalaev?",
                                "uy1",
                                "un1",
                                description="Official UFC result after full scheduled rounds.",
                                tags=["ufc", "mma"],
                                end_date=end_3h,
                            ),
                            _gamma_market(
                                "u_m2",
                                "cu2",
                                "UFC 320: Will Alex Pereira vs Magomed Ankalaev go the distance?",
                                "uy2",
                                "un2",
                                description="Official UFC result after full scheduled rounds.",
                                tags=["ufc", "mma"],
                                end_date=end_3h,
                            ),
                        ],
                    }
                ]
            }

            async def _fake_books(toks, timeout=3.0):
                # NO(Pereira KO/TKO/Sub) @ 0.45 + NO(Fight Goes Distance) @ 0.45 = 0.90 < 1.00!
                # Actually Wait: NO(KO/TKO/Sub) + NO(FGD) IS NOT exhaustive if Ankalaev wins by KO/Sub?
                # Wait: NO(Fighter wins by KO/Sub) + NO(FGD): if Fighter X loses by KO/Sub, both NO win? Yes (both NO pay $1)!
                # Wait: if Fighter X wins by KO/Sub -> leg 1 loses, leg 2 wins ($1). If FGD -> leg 1 wins ($1), leg 2 loses!
                # Sum across all states >= $1.00!
                return {
                    t: {
                        "bids": [{"price": "0.40", "size": "100"}],
                        "asks": [{"price": "0.45", "size": "100"}],
                    }
                    for t in toks
                }

            raw_evs_u = d.multisport_events_raw["UFC"]
            bks_u = {
                t: {"bids": [{"price": "0.40", "size": "100"}], "asks": [{"price": "0.45", "size": "100"}]}
                for t in ("uy1", "un1", "uy2", "un2")
            }
            asks_u = {t: 0.45 for t in bks_u}
            emitted: list[dict] = []
            d.entered_keys.clear()
            d.inflight_keys.clear()
            d.is_sleeve_grad8_ready = lambda _s: True
            d.fetch_books_batch = _fake_books
            d.emit_live_two_leg_box_candidate = lambda **kw: emitted.append(kw) or True
            opps: list[dict] = []
            with (
                patch("src.polymarket_research.alpha_124_shadow_daemon.STATE_FILE", Path(tmp) / "state.json"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.LEDGER_FILE", Path(tmp) / "ledger.jsonl"),
                patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", Path(tmp) / "cands.jsonl"),
            ):
                asyncio.run(d._scan_multisport_novel_polytopes_and_corners(opps, raw_evs_u, bks_u, asks_u, now))
            self.assertTrue(any(o.get("sleeve") == "UFC_POLYTOPE" for o in opps))
            self.assertTrue(any(e.get("sleeve_source") == "UFC_POLYTOPE" for e in emitted))

    def test_mkr_reward_locked_carry_strict_live_and_pool_extract(self) -> None:
        self.assertEqual(
            Alpha124ShadowDaemon._extract_gamma_daily_reward_pool(
                {"clobRewards": [{"rewardsDailyRate": 15.0}, {"rewardsDailyRate": 10.0}]}
            ),
            25.0,
        )
        # strict_live_params=True blocks missing inventory above mid >= 0.90
        blocked_inv = evaluate_locked_market_reward_carry(
            1.0,
            0.980,
            0.996,
            rewards_min_size=20.0,
            rewards_max_spread_cents=3.0,
            held_inventory_shares=None,
            daily_reward_pool_usd=50.0,
            strict_live_params=True,
        )
        self.assertFalse(blocked_inv.get("eligible"))
        self.assertEqual(blocked_inv.get("reason"), "TWO_SIDED_REQUIRED_ABOVE_90C_INSUFFICIENT_INVENTORY")

        # strict_live_params=True blocks missing daily reward pool (< $1/day sweep floor)
        blocked_pool = evaluate_locked_market_reward_carry(
            1.0,
            0.980,
            0.996,
            rewards_min_size=20.0,
            rewards_max_spread_cents=3.0,
            held_inventory_shares=30.0,
            daily_reward_pool_usd=None,
            strict_live_params=True,
        )
        self.assertFalse(blocked_pool.get("eligible"))
        self.assertEqual(blocked_pool.get("reason"), "BELOW_DAILY_SWEEP_FLOOR_1USD")

        # Passing both inventory & pool succeeds with inventory_ask attached
        ok_rw = evaluate_locked_market_reward_carry(
            1.0,
            0.980,
            0.996,
            rewards_min_size=20.0,
            rewards_max_spread_cents=3.0,
            held_inventory_shares=30.0,
            daily_reward_pool_usd=50.0,
            strict_live_params=True,
        )
        self.assertTrue(ok_rw.get("eligible"))
        self.assertTrue(ok_rw.get("two_sided_required"))
        self.assertGreater(ok_rw.get("inventory_ask", 0.0), ok_rw.get("resting_bid", 0.0))


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
