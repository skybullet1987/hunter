"""PCL-047 Track A unit tests: SP2_NBA_ENDGAME_LOCK fill-conversion forensic plumbing fixes.

Covers all 5 PLUMBING_0_PARAM defects from the Track A audit (#23):
  1. Sports Gamma volume extraction & explicit 0.0 plumbing + SP2 zero-ask < $250 ghost veto.
  2. 0.01-tick $0.990 zero-ask ceiling-queue veto (> $15 L1) at emitter & fresh-book peg,
     exclusion from _top_01_ceiling_poll, preserving two-sided SP2 & BOND1 parity.
  3. NBA/multisport per-event frontline/liquidity ranking + top-4 burst cap & score weighting.
  4. S2-paused 42s BG blackout removal, adaptive 1.5s endgame cadence, & ESPN cache_ttl_sec.
  5. Taker $5.0 depth alignment, 0.988 post-buzzer cap, subcent whale_queue_ahead step
     below $0.96, and multi-sport max_opp_bid cap enforcement.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import inspect
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.paa_os.permissions import PermissionGate
from src.polymarket_research import alpha_124_shadow_daemon as a124
from src.polymarket_research import riskless_protocol_v2_expansion as rp2
from src.polymarket_research.tradfi_sports_zero_fee_engine import (
    NbaGameSpec,
    NbaOutcomeLeg,
    parse_nba_zero_fee_event,
)
from src.polymarket_research.uma_nba_endgame_engine import (
    LiveNbaGameState,
    LiveSportGameState,
    evaluate_multisport_endgame_locks,
)


def _best_bid_helper(bids):
    if not bids:
        return 0.0, 0.0
    top = max(bids, key=lambda b: float(b["price"]))
    px = float(top["price"])
    return px, px * float(top["size"])


class TestSP2FillConversionAuditFixes(unittest.TestCase):
    def test_01_volume_plumbing_and_sp2_zero_ask_ghost_market_veto(self) -> None:
        now = time.time()
        # 1) NBA Gamma parser extracts explicit 0.0 and real volume, preserving None when absent
        nba_ev = {
            "id": "ev_nba_vol",
            "slug": "nba-pacers-cavs",
            "title": "Pacers vs. Cavaliers",
            "endDate": "2026-12-03T03:00:00Z",
            "markets": [
                {
                    "id": "m_ml",
                    "conditionId": "0x" + "1" * 64,
                    "sportsMarketType": "moneyline",
                    "outcomes": ["Pacers", "Cavaliers"],
                    "clobTokenIds": ["t_ml_0", "t_ml_1"],
                    "gameStartTime": "2026-12-02T14:00:00Z",
                    "volume24hr": 18400.5,
                    "volumeNum": 46300.0,
                },
                {
                    "id": "m_sp_zero",
                    "conditionId": "0x" + "2" * 64,
                    "sportsMarketType": "spreads",
                    "question": "Spread: Cavaliers (-29.5)",
                    "outcomes": ["Cavaliers", "Pacers"],
                    "clobTokenIds": ["t_sp0_0", "t_sp0_1"],
                    "volume24hr": 0,
                    "volumeNum": 0.0,
                },
                {
                    "id": "m_sp_synth",
                    "conditionId": "0x" + "3" * 64,
                    "sportsMarketType": "spreads",
                    "question": "Spread: Cavaliers (-4.5)",
                    "outcomes": ["Cavaliers", "Pacers"],
                    "clobTokenIds": ["t_sp1_0", "t_sp1_1"],
                },
            ],
        }
        spec = parse_nba_zero_fee_event(nba_ev, now_ts=1_796_220_000.0)
        self.assertIsNotNone(spec)
        by_mid = {lg.market_id: lg for lg in spec.margin_legs}
        self.assertAlmostEqual(by_mid["m_ml"].volume_24h_usd, 18400.5, places=2)
        self.assertAlmostEqual(by_mid["m_ml"].total_volume_usd, 46300.0, places=2)
        self.assertEqual(by_mid["m_sp_zero"].volume_24h_usd, 0.0)
        self.assertEqual(by_mid["m_sp_zero"].total_volume_usd, 0.0)
        self.assertIsNone(by_mid["m_sp_synth"].volume_24h_usd)
        self.assertIsNone(by_mid["m_sp_synth"].total_volume_usd)

        # 2) Multi-sport parser extracts explicit 0.0 and real volume, preserving None when absent
        ms_games = {
            "NCAAB": [
                LiveSportGameState(
                    sport="NCAAB",
                    event_id="espn_ncaa_1",
                    home_team="Villanova Wildcats",
                    away_team="Citadel Bulldogs",
                    home_abbr="VILL",
                    away_abbr="CIT",
                    home_aliases=("villanova", "villanova wildcats", "wildcats"),
                    away_aliases=("citadel", "citadel bulldogs", "bulldogs"),
                    home_score=100,
                    away_score=50,
                    period=2,
                    clock_sec=25.0,
                    state="in",
                    completed=False,
                    is_overtime=False,
                    fetched_at_ts=now,
                )
            ]
        }
        ms_evs = [
            {
                "id": "ev_ncaa_1",
                "slug": "cbb-nova-citadel",
                "title": "Villanova vs. Citadel",
                "sport_tag": "NCAAB",
                "markets": [
                    {
                        "id": "m_ncaa_ml",
                        "conditionId": "0x" + "a" * 64,
                        "sportsMarketType": "moneyline",
                        "question": "Villanova Wildcats vs. Citadel Bulldogs",
                        "outcomes": ["Villanova Wildcats", "Citadel Bulldogs"],
                        "clobTokenIds": ["t_nml_0", "t_nml_1"],
                        "volume24hr": 18200.0,
                        "volumeNum": 18200.0,
                    },
                    {
                        "id": "m_ncaa_sp0",
                        "conditionId": "0x" + "b" * 64,
                        "sportsMarketType": "spreads",
                        "question": "Spread: Villanova Wildcats (-35.5)",
                        "outcomes": ["Villanova Wildcats", "Citadel Bulldogs"],
                        "clobTokenIds": ["t_nsp_0", "t_nsp_1"],
                        "line": -35.5,
                        "volume24hr": 0.0,
                        "volumeNum": 0.0,
                    },
                    {
                        "id": "m_ncaa_sp_novol",
                        "conditionId": "0x" + "c" * 64,
                        "sportsMarketType": "spreads",
                        "question": "Spread: Villanova Wildcats (-15.5)",
                        "outcomes": ["Villanova Wildcats", "Citadel Bulldogs"],
                        "clobTokenIds": ["t_nsp2_0", "t_nsp2_1"],
                        "line": -15.5,
                    },
                ],
            }
        ]
        ms_locks = evaluate_multisport_endgame_locks(
            ms_evs, ms_games, now_ts=now, min_p_lock=0.965, allowed_sports=("NCAAB",), include_spreads_totals=True
        )
        ms_by_mid = {c["market_id"]: c for c in ms_locks}
        self.assertEqual(ms_by_mid["m_ncaa_ml"]["volume_24h_usd"], 18200.0)
        self.assertEqual(ms_by_mid["m_ncaa_sp0"]["volume_24h_usd"], 0.0)
        self.assertEqual(ms_by_mid["m_ncaa_sp0"]["total_volume_usd"], 0.0)
        self.assertNotIn("volume_24h_usd", ms_by_mid["m_ncaa_sp_novol"])

        # 3) Emitter vetoes $0-vol and $120-vol zero-ask SP2 spreads even with $200 L1 bot bids,
        # while allowing $2,925-vol NBA spread, $18k NCAAB ML, and synthetic no-volume dicts.
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "cands.jsonl"
            st_p = Path(td) / "state.json"
            d = a124.Alpha124ShadowDaemon(single_scan=True)
            d.single_scan = False
            d.riskless_bridge_only = True

            def _try_emit(dk: str, meta: dict, bids=None, asks=None) -> bool:
                bk_w = {
                    "bids": bids or [{"price": "0.980", "size": "210"}],
                    "asks": asks if asks is not None else [],
                    "minimum_tick_size": "0.001",
                    "_s2_meta": dict(meta),
                }
                bk_o = {"bids": [{"price": "0.015", "size": "100"}], "asks": [{"price": "0.020", "size": "100"}]}
                enr = d._enrich_single_leg_book_meta(
                    bk_w, market_id=dk, fee_rate=0.0, close_ts=now + 1800.0, now_ts=now
                )
                return rp2.emit_single_leg_maker_lock_cand_impl(
                    d,
                    sleeve_source="SP2_NBA_ENDGAME_LOCK",
                    asset="NCAAB",
                    dedupe_key=dk,
                    pair_dedupe_key=dk,
                    token_id=f"tok_{dk}",
                    opp_token_id=f"opp_{dk}",
                    market_id=f"mid_{dk}",
                    condition_id="0x" + "1" * 64,
                    side_label="YES",
                    display_label=dk,
                    bk_win=enr,
                    bk_opp=bk_o,
                    neg_risk=False,
                    close_ts=now + 1800.0,
                    now_ts=now,
                    min_resting_bid=0.900,
                    max_resting_bid=0.994,
                    min_maker_edge=0.005,
                    max_opp_bid=0.065,
                    hold_to_maturity=True,
                    p_model=0.999,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=_best_bid_helper,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=st_p,
                    default_state_path=st_p,
                )

            self.assertFalse(_try_emit("ghost_0", {"volume_24hr": 0.0, "total_volume_usd": 0.0}))
            self.assertFalse(_try_emit("ghost_120", {"volume_24hr": 120.0, "total_volume_usd": 120.0}))
            self.assertTrue(_try_emit("nba_2925", {"volume_24hr": 2925.0, "total_volume_usd": 2925.0}))
            self.assertTrue(_try_emit("ncaa_18k", {"volume24hr": 18200.0, "total_volume_usd": 18200.0}))
            # Synthetic dict without volume keys preserves backwards-compatibility
            self.assertTrue(_try_emit("synth_novol", {}))

    def test_02_coarse_0990_zero_ask_ceiling_veto_and_bond1_parity(self) -> None:
        now = time.time()
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "cands.jsonl"
            st_p = Path(td) / "state.json"
            d = a124.Alpha124ShadowDaemon(single_scan=True)
            d.single_scan = False
            d.riskless_bridge_only = True

            # SP2 0.01-tick $0.990 zero-ask with $150 L1 queue -> VETOED at emitter
            bk_0990_zero = {
                "bids": [{"price": "0.99", "size": "160"}],
                "asks": [],
                "minimum_tick_size": "0.01",
                "_s2_meta": {"volume24hr": 5000.0, "total_volume_usd": 5000.0},
            }
            bk_opp = {"bids": [{"price": "0.01", "size": "100"}], "asks": [{"price": "0.02", "size": "100"}]}
            self.assertFalse(
                rp2.emit_single_leg_maker_lock_cand_impl(
                    d,
                    sleeve_source="SP2_NBA_ENDGAME_LOCK",
                    asset="NCAAB",
                    dedupe_key="sp2_0990_trap",
                    pair_dedupe_key="sp2_0990_trap",
                    token_id="tok_0990",
                    opp_token_id="opp_0990",
                    market_id="mid_0990",
                    condition_id="0x" + "4" * 64,
                    side_label="YES",
                    display_label="Over 140.5",
                    bk_win=bk_0990_zero,
                    bk_opp=bk_opp,
                    neg_risk=False,
                    close_ts=now + 1800.0,
                    now_ts=now,
                    min_resting_bid=0.900,
                    max_resting_bid=0.996,
                    min_maker_edge=0.003,
                    max_opp_bid=0.065,
                    hold_to_maturity=True,
                    p_model=0.999,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=_best_bid_helper,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=st_p,
                    default_state_path=st_p,
                )
            )

            # SP2 0.01-tick two-sided bb=0.97 / ba=0.99 (Warriors ML profile) -> ALLOWED
            bk_warriors = {
                "bids": [{"price": "0.97", "size": "120"}],
                "asks": [{"price": "0.99", "size": "25"}],
                "minimum_tick_size": "0.01",
                "_s2_meta": {"volume24hr": 50000.0, "total_volume_usd": 50000.0},
            }
            self.assertTrue(
                rp2.emit_single_leg_maker_lock_cand_impl(
                    d,
                    sleeve_source="SP2_NBA_ENDGAME_LOCK",
                    asset="NBA",
                    dedupe_key="sp2_warriors_ml",
                    pair_dedupe_key="sp2_warriors_ml",
                    token_id="tok_gsw",
                    opp_token_id="opp_gsw",
                    market_id="mid_gsw",
                    condition_id="0x" + "5" * 64,
                    side_label="YES",
                    display_label="Warriors ML",
                    bk_win=bk_warriors,
                    bk_opp={"bids": [{"price": "0.01", "size": "100"}], "asks": [{"price": "0.03", "size": "100"}]},
                    neg_risk=False,
                    close_ts=now + 1800.0,
                    now_ts=now,
                    min_resting_bid=0.900,
                    max_resting_bid=0.994,
                    min_maker_edge=0.005,
                    max_opp_bid=0.065,
                    hold_to_maturity=True,
                    p_model=0.999,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=_best_bid_helper,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=st_p,
                    default_state_path=st_p,
                )
            )

        # Defense-in-depth at eval_sll_fresh_book_and_peg: SP2 0.01-tick $0.990 zero-ask -> vetoed, BOND1 -> allowed
        bk_wf_0990 = {"bids": [{"price": "0.99", "size": "160"}], "asks": [], "minimum_tick_size": "0.01"}
        bk_opp_f = {"bids": [{"price": "0.01", "size": "50"}], "asks": []}
        sp2_cand = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.999, "min_maker_edge": 0.003}
        rej_sp2, cd_sp2, _, _, _ = rp2.eval_sll_fresh_book_and_peg(
            bk_wf_0990, bk_opp_f, sp2_cand, 0.99, 0.90, 0.996, 0.065, 11.5, 0.01, True, True, False, False, 0, 250.0
        )
        self.assertIsNotNone(rej_sp2)
        self.assertIn("SP2_COARSE_0990_ZERO_ASK_QUEUE", str(rej_sp2))
        self.assertEqual(cd_sp2, 90.0)

        bond1_cand = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 0.999, "min_maker_edge": 0.003}
        rej_b1, _, px_b1, _, _ = rp2.eval_sll_fresh_book_and_peg(
            bk_wf_0990, bk_opp_f, bond1_cand, 0.99, 0.90, 0.996, 0.065, 20.0, 0.01, True, True, False, False, 0, 250.0
        )
        self.assertIsNone(rej_b1)
        self.assertAlmostEqual(px_b1, 0.99, places=4)

        # eval_sll_live_book_poll: SP2 excluded from _top_01_ceiling_poll -> fast-rotates; BOND1 preserved!
        old_mono = time.monotonic() - 45.0
        sp2_box = {
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "p_model": 0.999,
            "min_maker_edge": 0.003,
            "_posted_mono": old_mono,
            "_init_l1_q_usd": 160.0,
            "_posted_notional_usd": 10.0,
            "_dead_book_max_hold_sec": 20.0,
            "_defaulted_dead_book_hold": True,
        }
        act_sp2, _, _, rsn_sp2 = rp2.eval_sll_live_book_poll(
            bk_opp_f, bk_wf_0990, sp2_box, 0.99, 0.90, 0.996, 0.065, 0.01, True, False, 0, 250.0, 25.0, now + 1800.0, None
        )
        self.assertEqual(act_sp2, "BURIED")
        self.assertEqual(rsn_sp2, "dead_book_zero_asks_fast_rotate")

        b1_box = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 0.999,
            "min_maker_edge": 0.003,
            "_posted_mono": old_mono,
            "_init_l1_q_usd": 160.0,
            "_posted_notional_usd": 10.0,
            "_dead_book_max_hold_sec": 20.0,
            "_defaulted_dead_book_hold": True,
        }
        act_b1, _, _, _ = rp2.eval_sll_live_book_poll(
            bk_opp_f, bk_wf_0990, b1_box, 0.99, 0.90, 0.996, 0.065, 0.01, True, False, 0, 250.0, 25.0, now + 1800.0, None
        )
        self.assertEqual(act_b1, "OK")

    def test_03_nba_frontline_liquidity_ranking_and_top4_burst_cap(self) -> None:
        now = time.time()
        # 1) score_live_candidate_velocity_ev ranks liquid frontline & two-sided spreads above dead deep-ITM +29.5
        cand_pacers_4_5 = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "market_kind": "spreads",
            "box_cost_net": 0.992,
            "shares": 12.0,
            "expiry_ts": now + 1800.0,
            "queue_ahead_usd": 20.0,
            "ask_depth_usd": 0.0,
            "best_ask": 1.0,
            "volume_24h_usd": 46300.0,
            "total_volume_usd": 46300.0,
            "cushion_pts": 9.5,
        }
        cand_clippers_5_5 = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "market_kind": "spreads",
            "box_cost_net": 0.989,
            "shares": 12.0,
            "expiry_ts": now + 1800.0,
            "queue_ahead_usd": 20.0,
            "ask_depth_usd": 61.4,
            "best_ask": 0.990,
            "volume_24h_usd": 13700.0,
            "total_volume_usd": 13700.0,
            "cushion_pts": 10.5,
        }
        cand_pacers_29_5 = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "market_kind": "spreads",
            "box_cost_net": 0.977,
            "shares": 12.0,
            "expiry_ts": now + 1800.0,
            "queue_ahead_usd": 20.0,
            "ask_depth_usd": 0.0,
            "best_ask": 1.0,
            "volume_24h_usd": 741.0,
            "total_volume_usd": 741.0,
            "cushion_pts": 29.5,
        }
        sc_clip = rp2.score_live_candidate_velocity_ev(cand_clippers_5_5, is_maker=True, now_ts=now)
        sc_front = rp2.score_live_candidate_velocity_ev(cand_pacers_4_5, is_maker=True, now_ts=now)
        sc_deep = rp2.score_live_candidate_velocity_ev(cand_pacers_29_5, is_maker=True, now_ts=now)
        self.assertGreater(sc_clip, sc_deep)
        self.assertGreater(sc_front, sc_deep)

        # 2) scan_nba_endgame_locks emits liquid frontline/two-sided first and caps burst to <= 4 per event
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        legs = [
            NbaOutcomeLeg(
                market_id="m_ml", condition_id="0x1", market_type="moneyline",
                token_id="t_ml", opp_token_id="o_ml", side_index=0, side_label="YES",
                display_label="Cavs ML", relation="GT", threshold=0.0,
                volume_24h_usd=80000.0, total_volume_usd=80000.0,
            ),
            NbaOutcomeLeg(
                market_id="m_sp_45", condition_id="0x2", market_type="spreads",
                token_id="t_sp45", opp_token_id="o_sp45", side_index=0, side_label="YES",
                display_label="Cavs -4.5", relation="GT", threshold=4.5,
                volume_24h_usd=46300.0, total_volume_usd=46300.0,
            ),
            NbaOutcomeLeg(
                market_id="m_sp_55_2s", condition_id="0x3", market_type="spreads",
                token_id="t_sp55", opp_token_id="o_sp55", side_index=0, side_label="YES",
                display_label="Cavs -5.5", relation="GT", threshold=5.5,
                volume_24h_usd=13700.0, total_volume_usd=13700.0,
            ),
        ]
        for idx, th in enumerate((12.5, 14.5, 16.5, 18.5, 20.5, 22.5)):
            legs.append(
                NbaOutcomeLeg(
                    market_id=f"m_alt_{idx}", condition_id=f"0x{idx + 4}", market_type="spreads",
                    token_id=f"t_alt_{idx}", opp_token_id=f"o_alt_{idx}", side_index=0, side_label="YES",
                    display_label=f"Pacers +{th}", relation="LT", threshold=th,
                    volume_24h_usd=700.0, total_volume_usd=700.0,
                )
            )
        sp_game = NbaGameSpec(
            event_id="ev_nba_burst",
            slug="nba-cavs-pacers",
            title="Cavaliers vs. Pacers",
            team_a="Cavaliers",
            team_b="Pacers",
            tipoff_ts=now - 7200.0,
            settle_est_ts=now + 1800.0,
            margin_legs=legs,
            total_legs=[],
        )
        d.nba_games = {"ev_nba_burst": sp_game}
        d.live_nba_board = [
            LiveNbaGameState(
                game_id="espn_1",
                start_ts=now - 7200.0,
                state="post",
                completed=True,
                period=4,
                clock_sec=0.0,
                home_name="Cavaliers",
                home_abbr="CLE",
                home_score=118,
                away_name="Pacers",
                away_abbr="IND",
                away_score=95,
            )
        ]
        d.last_espn_board_ts = now
        emitted_mids: list[str] = []

        async def _fake_books(toks, timeout=3.0):
            out = {}
            for t in toks:
                if t == "t_sp55":
                    out[t] = {"bids": [{"price": "0.989", "size": "50"}], "asks": [{"price": "0.990", "size": "62"}]}
                elif t.startswith("t_"):
                    out[t] = {"bids": [{"price": "0.985", "size": "50"}], "asks": []}
                else:
                    out[t] = {"bids": [{"price": "0.010", "size": "50"}], "asks": [{"price": "0.020", "size": "50"}]}
            return out

        d.fetch_books_batch = _fake_books
        d.emit_live_single_leg_lock_candidate = lambda **kw: False
        d.emit_live_single_leg_maker_lock_candidate = lambda **kw: (emitted_mids.append(kw["market_id"]) or True)

        async def _noop(*a, **kw):
            return False

        d.open_shadow_position = _noop
        d.post_shadow_maker_entry = _noop
        d._scan_sp4_live_nba_stat_locks = _noop
        d._scan_multisport_sp2_endgame_locks = _noop
        with patch("src.polymarket_research.alpha_124_shadow_daemon.fetch_espn_nba_scoreboard_sync", return_value=d.live_nba_board):
            asyncio.run(d.scan_nba_endgame_locks([], now_ts=now))
        self.assertLessEqual(len(emitted_mids), 4, f"Expected <=4 emits per event, got {emitted_mids}")
        self.assertEqual(emitted_mids[0], "m_sp_55_2s", "Two-sided active-ask frontline spread must rank #1")
        self.assertEqual(emitted_mids[1], "m_ml", "High-volume moneyline must rank #2")
        self.assertEqual(emitted_mids[2], "m_sp_45", "High-volume frontline -4.5 spread must rank #3")

    def test_04_s2_blackout_removed_adaptive_1_5s_cadence_and_espn_cache_ttl(self) -> None:
        rf_src = inspect.getsource(a124.Alpha124ShadowDaemon.run_forever)
        self.assertIn("self._s2_bridge_scanning_enabled()", rf_src)
        self.assertIn("nba_cadence = 1.5 if _sp2_any_eg else 6.0", rf_src)

        ms_src = inspect.getsource(a124.Alpha124ShadowDaemon._scan_multisport_sp2_endgame_locks)
        self.assertIn("cache_ttl_sec=ms_poll_ttl", ms_src)
        self.assertIn("max_opp_bid=_ms_mkr_max_ob", ms_src)

        # Verify actual runtime call passes cache_ttl_sec to fetch_espn_multisport_scoreboards_sync
        now = time.time()
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d.multisport_sp2_events = {"ev1": ("NHL", {"id": "ev1", "markets": []})}
        d.live_multisport_sp2_boards = {
            "NHL": [
                LiveSportGameState(
                    sport="NHL",
                    event_id="e_nhl",
                    home_team="Red Wings",
                    away_team="Bruins",
                    home_abbr="DET",
                    away_abbr="BOS",
                    home_aliases=("red wings", "detroit red wings"),
                    away_aliases=("bruins", "boston bruins"),
                    home_score=5,
                    away_score=1,
                    period=3,
                    clock_sec=90.0,
                    state="in",
                    completed=False,
                    is_overtime=False,
                    fetched_at_ts=now,
                )
            ]
        }
        seen_kwargs: list[dict] = []

        def _fake_fetch(**kw):
            seen_kwargs.append(kw)
            return {}

        with patch("src.polymarket_research.alpha_124_shadow_daemon.fetch_espn_multisport_scoreboards_sync", side_effect=_fake_fetch):
            asyncio.run(d._scan_multisport_sp2_endgame_locks([], now))
        self.assertEqual(len(seen_kwargs), 1)
        self.assertIn("cache_ttl_sec", seen_kwargs[0])
        self.assertLessEqual(float(seen_kwargs[0]["cache_ttl_sec"]), 1.5)

    def test_05_taker_5usd_depth_alignment_and_0988_post_buzzer_sweep(self) -> None:
        now = time.time()
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        # Case A: $8 L1 ask at $0.970 (live Q4 p_lock >= 0.988) -> emits SINGLE_LEG_LOCK
        # Case B: $8 L1 ask at $0.987 (POST_BUZZER_FINAL p_lock = 0.999) -> emits SINGLE_LEG_LOCK
        sp_live = NbaGameSpec(
            event_id="ev_tkr_live",
            slug="nba-live-tkr",
            title="Lakers vs. Suns",
            team_a="Lakers",
            team_b="Suns",
            tipoff_ts=now - 7000.0,
            settle_est_ts=now + 1800.0,
            margin_legs=[
                NbaOutcomeLeg(
                    market_id="m_tkr_a", condition_id="0xa", market_type="moneyline",
                    token_id="t_a", opp_token_id="o_a", side_index=0, side_label="YES",
                    display_label="Lakers ML", relation="GT", threshold=0.0,
                    volume_24h_usd=50000.0, total_volume_usd=50000.0,
                )
            ],
            total_legs=[],
        )
        sp_final = NbaGameSpec(
            event_id="ev_tkr_final",
            slug="nba-final-tkr",
            title="Celtics vs. Heat",
            team_a="Celtics",
            team_b="Heat",
            tipoff_ts=now - 9000.0,
            settle_est_ts=now + 1800.0,
            margin_legs=[
                NbaOutcomeLeg(
                    market_id="m_tkr_b", condition_id="0xb", market_type="moneyline",
                    token_id="t_b", opp_token_id="o_b", side_index=0, side_label="YES",
                    display_label="Celtics ML", relation="GT", threshold=0.0,
                    volume_24h_usd=50000.0, total_volume_usd=50000.0,
                )
            ],
            total_legs=[],
        )
        d.nba_games = {"ev_tkr_live": sp_live, "ev_tkr_final": sp_final}
        d.live_nba_board = [
            LiveNbaGameState(
                game_id="e1", start_ts=now - 7000.0, state="in", completed=False,
                period=4, clock_sec=35.0, home_name="Lakers", home_abbr="LAL",
                home_score=115, away_name="Suns", away_abbr="PHX", away_score=100,
            ),
            LiveNbaGameState(
                game_id="e2", start_ts=now - 9000.0, state="post", completed=True,
                period=4, clock_sec=0.0, home_name="Celtics", home_abbr="BOS",
                home_score=112, away_name="Heat", away_abbr="MIA", away_score=98,
            ),
        ]
        d.last_espn_board_ts = now
        taker_emits: list[dict] = []

        async def _fake_books(toks, timeout=3.0):
            return {
                "t_a": {"bids": [{"price": "0.960", "size": "50"}], "asks": [{"price": "0.970", "size": "8.5"}]},
                "o_a": {"bids": [{"price": "0.020", "size": "50"}], "asks": [{"price": "0.040", "size": "50"}]},
                "t_b": {"bids": [{"price": "0.985", "size": "50"}], "asks": [{"price": "0.987", "size": "8.5"}]},
                "o_b": {"bids": [{"price": "0.010", "size": "50"}], "asks": [{"price": "0.020", "size": "50"}]},
            }

        async def _noop(*a, **kw):
            return False

        d.fetch_books_batch = _fake_books
        d.emit_live_single_leg_lock_candidate = lambda **kw: (taker_emits.append(kw) or True)
        d.emit_live_single_leg_maker_lock_candidate = lambda **kw: False
        d.open_shadow_position = _noop
        d.post_shadow_maker_entry = _noop
        d._scan_sp4_live_nba_stat_locks = _noop
        d._scan_multisport_sp2_endgame_locks = _noop
        with patch("src.polymarket_research.alpha_124_shadow_daemon.fetch_espn_nba_scoreboard_sync", return_value=d.live_nba_board):
            asyncio.run(d.scan_nba_endgame_locks([], now_ts=now))
        emitted_mids = {x["market_id"] for x in taker_emits}
        self.assertIn("m_tkr_a", emitted_mids, "$8 L1 ask at $0.970 must emit SINGLE_LEG_LOCK")
        self.assertIn("m_tkr_b", emitted_mids, "$8 L1 ask at $0.987 POST_BUZZER_FINAL must emit SINGLE_LEG_LOCK")

    def test_06_subcent_whale_queue_ahead_step_below_096_and_permission_gate(self) -> None:
        now = time.time()
        # Subcent book below $0.96 ($0.9480) with ahead_q=$284 and tk_wf=0.001 must micro-step to $0.9490, NOT $0.9580!
        bk_wc = {
            "bids": [{"price": "0.9480", "size": "310"}],
            "asks": [{"price": "0.9600", "size": "50"}],
            "minimum_tick_size": "0.001",
        }
        bk_oc = {"bids": [{"price": "0.040", "size": "50"}], "asks": [{"price": "0.052", "size": "50"}]}
        box = {
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "p_model": 0.995,
            "min_maker_edge": 0.015,
            "_init_l1_q_usd": 294.0,
            "_posted_notional_usd": 10.0,
            "_whale_q_since_mono": time.monotonic() - 10.0,
        }
        act, new_px, _, rsn = rp2.eval_sll_live_book_poll(
            bk_oc, bk_wc, box, 0.9480, 0.900, 0.980, 0.080, 0.001, True, False, 0, 250.0, 25.0, now + 1800.0, None
        )
        self.assertEqual(act, "REPEG", f"Expected REPEG, got {act} ({rsn})")
        self.assertAlmostEqual(float(new_px), 0.9490, places=4, msg=f"Expected +0.001 micro-step to 0.9490, got {new_px}")

        ok, viols = PermissionGate().inspect_candidate_diff([
            "src/polymarket_research/tradfi_sports_zero_fee_engine.py",
            "src/polymarket_research/uma_nba_endgame_engine.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
        ], "")
        self.assertTrue(ok, f"Unexpected PermissionGate violations: {viols}")


if __name__ == "__main__":
    unittest.main()
