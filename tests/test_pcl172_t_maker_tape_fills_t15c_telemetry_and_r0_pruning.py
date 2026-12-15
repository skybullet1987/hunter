#!/usr/bin/env python3
"""
PCL-172 — Zero-Lookahead `/v2/trades` Tape Fills + 45s Fast-Refresh Coverage for `T*`
Passive Makers, `T15C` NHL Telemetry Repair, and 13-Track `POL-29`-Ineligible `R0` Pruning.

Verifies:
  1. Honest fleet accounting: `len(TRACK_IDS) == 104`, `len(PAUSED_PCL172_SHADOW_TRACKS) == 13`,
     `len(PAUSED_LIVE_SHADOW_TRACKS) == 70`, `34` active tracks, lockstep parity between
     `barbell_shadow_arena` and `evaluate_barbell_graduation`, and manifest registration.
  2. `_post_maker_shadow_quote` auto-hydrates `condition_id` & conservative `queue_ahead_shares`
     and `_collect_t_maker_resting_tokens_and_conditions` orders oldest `opened_ts` first.
  3. Zero-lookahead `/v2/trades` tape fills (`TAPE_FIFO_QUEUE`, `TAPE_TRADE_THROUGH`, complement
     mint-match, pre-TTL intracycle fill) unlock wide-spread `T*` maker fills while rejecting
     pre-open / post-TTL / insufficient-FIFO trades.
  4. Sharp steam-cancel (`STEAM_CANCELED`), adverse `-2c` mid-drop (`ADVERSE_MID_DROP`),
     pregame `T-120s` cutoff (`PREGAME_CUTOFF`), and `T13A` live Leg-2 hedge check strictly
     override tape fills.
  5. `T15C` NHL telemetry (`seen_nhl_pregame`, `tte_gt_48h`, `passed`, `signals_seen`, zero live
     signals) and 45s `run_live_fast_refresh` zero-lookahead tape fills on resting `T15C`/`T16A`.
  6. Pure LF (`0` CRLF), byte-identical ledger mirror, `PermissionGate == (True, [])`, and
     `compute_harvester_code_changed == False` / `compute_alpha124_code_changed == False`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
    compute_alpha124_code_changed,
    compute_harvester_code_changed,
)
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402

TEST_REL = "tests/test_pcl172_t_maker_tape_fills_t15c_telemetry_and_r0_pruning.py"
CID_A = "0x" + "a" * 64
CID_B = "0x" + "b" * 64
CID_C = "0x" + "c" * 64
CID_D = "0x" + "d" * 64


def _bk(tid: str, bid: float, ask: float, bid_sz: float = 50.0, ask_sz: float = 200.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.995, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, bid_sz), (round(max(0.001, b - 0.01), 4), bid_sz)],
        asks=[(a, ask_sz), (round(min(0.999, a + 0.01), 4), ask_sz)],
        ts=ts,
    )


class TestPCL172TMakerTapeFillsT15CTelemetryAndR0Pruning(unittest.TestCase):
    def test_01_registry_slot_budget_and_shadow_only(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(bsa.PAUSED_PCL172_SHADOW_TRACKS), 13)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 30)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)

        for pruned in bsa.PAUSED_PCL172_SHADOW_TRACKS:
            self.assertIn(pruned, bsa.PAUSED_LIVE_SHADOW_TRACKS)
        # Keep filled R0 tracks, PCL-158/171 repaired R0 tracks, and Wave-10/11/12 R0 tracks active (unless pruned in PCL-178)!
        for kept in (
            "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
            "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX",
            "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
            "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX",
            "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
            "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
            "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX",
            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
            "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
            "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
            "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
            "T15C_ISOLATED_NHL_SHARP_MAKER",
            "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER",
        ):
            if kept in bsa.PAUSED_PCL178_SHADOW_TRACKS:
                self.assertIn(kept, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertNotIn(kept, bsa.PAUSED_LIVE_SHADOW_TRACKS)

        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_post_maker_shadow_quote_hydrates_condition_id_and_queue_ahead(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._cycle_meta_by_mid = {"m1": {"id": "m1", "conditionId": CID_A}}
            arena._cycle_books_ref = {"tok1": _bk("tok1", 0.41, 0.45, bid_sz=50.0, ts=now_ts)}

            ok1 = arena._post_maker_shadow_quote(
                "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
                "8A_Q_m1",
                {"market_id": "m1", "cluster_id": "C1", "side": "YES", "limit_px": 0.41, "shares": 20.0, "notional_usd": 8.2},
                "tok1",
                now_ts - 200.0,
            )
            self.assertTrue(ok1)
            q1 = arena.state["tracks"]["T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"]["resting_quotes"]["8A_Q_m1"]
            self.assertEqual(q1["condition_id"], CID_A)
            self.assertEqual(q1["queue_ahead_shares"], 50.0)

            # Without a book reference, queue_ahead_shares must stay absent (fail-closed -> strict trade-through only!)
            arena._cycle_books_ref = {}
            ok2 = arena._post_maker_shadow_quote(
                "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER",
                "16A_Q_m2",
                {
                    "market_id": "m2", "cluster_id": "C2", "side": "YES", "limit_px": 0.42, "shares": 20.0,
                    "notional_usd": 8.4, "legs": [{"token_id": "tok2"}, {"token_id": "tok2_hedge"}],
                },
                "tok2",
                now_ts - 500.0,
                condition_id=CID_B,
            )
            self.assertTrue(ok2)
            q2 = arena.state["tracks"]["T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER"]["resting_quotes"]["16A_Q_m2"]
            self.assertEqual(q2["condition_id"], CID_B)
            self.assertNotIn("queue_ahead_shares", q2)

            # Collector must return oldest quote first (m2 opened at -500s before m1 at -200s) and include hedge leg
            toks, conds = arena._collect_t_maker_resting_tokens_and_conditions(max_tokens=40, max_conditions=24)
            self.assertEqual(conds, [CID_B, CID_A])
            self.assertEqual(toks[:3], ["tok2", "tok2_hedge", "tok1"])

    def test_03_t_maker_zero_lookahead_tape_fills_wide_spread_and_rejects_violations(self) -> None:
        t0 = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tr8a = arena.state["tracks"]["T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"]
            tr8b = arena.state["tracks"]["T8B_KALSHI_TENNIS_SHARP_ORACLE"]
            tr10c = arena.state["tracks"]["T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE"]

            # 1) T8A wide-spread 0.40/0.45, lim=0.41, queue_ahead=50, shares=20 -> needs >=70 SELL @ 0.41
            tr8a["resting_quotes"]["8A_Q_fifo"] = {
                "track": "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE", "market_id": "m_fifo", "cluster_id": "CF1",
                "side": "YES", "token_id": "t_fifo", "condition_id": CID_A, "limit_px": 0.41,
                "entry_px": 0.41, "entry_px_15x": 0.414, "p_model": 0.48, "shares": 20.0,
                "notional_usd": 8.2, "queue_ahead_shares": 50.0, "quote_ttl_sec": 900.0,
                "cancel_on_mid_drop": 0.025, "opened_ts": t0,
            }
            # 2) T8B legacy quote (no queue_ahead_shares) -> strict trade-through (< 0.41) required; also test complement mint-match
            tr8b["resting_quotes"]["8B_Q_leg"] = {
                "track": "T8B_KALSHI_TENNIS_SHARP_ORACLE", "market_id": "m_leg", "cluster_id": "CL1",
                "side": "YES", "token_id": "t_leg_y", "condition_id": CID_B, "limit_px": 0.41,
                "entry_px": 0.41, "entry_px_15x": 0.414, "p_model": 0.48, "shares": 20.0,
                "notional_usd": 8.2, "quote_ttl_sec": 900.0, "cancel_on_mid_drop": 0.025, "opened_ts": t0,
            }
            # 3) T10C polled after TTL (t0+950s), but valid trade-through printed at t0+600s (< cutoff t0+900s!)
            tr10c["resting_quotes"]["10C_Q_prettl"] = {
                "track": "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE", "market_id": "m_prettl", "cluster_id": "CP1",
                "side": "YES", "token_id": "t_prettl", "condition_id": CID_C, "limit_px": 0.41,
                "entry_px": 0.41, "entry_px_15x": 0.414, "p_model": 0.48, "shares": 20.0,
                "notional_usd": 8.2, "queue_ahead_shares": 0.0, "quote_ttl_sec": 900.0,
                "cancel_on_mid_drop": 0.025, "opened_ts": t0,
            }

            books_wide = {
                "t_fifo": _bk("t_fifo", 0.40, 0.45, ts=t0 + 120.0),
                "t_leg_y": _bk("t_leg_y", 0.40, 0.45, ts=t0 + 120.0),
                "t_prettl": _bk("t_prettl", 0.40, 0.45, ts=t0 + 950.0),
            }
            # Cycle A (t0+120s): Pre-open lookahead trade + insufficient FIFO volume + exact-limit touch on legacy quote -> ZERO fills!
            trades_bad = {
                CID_A: [
                    {"timestamp": t0, "price": 0.39, "size": 500.0, "token_id": "t_fifo", "condition_id": CID_A, "side": "SELL", "tx_hash": "0x1"},
                    {"timestamp": t0 + 30.0, "price": 0.41, "size": 40.0, "token_id": "t_fifo", "condition_id": CID_A, "side": "SELL", "tx_hash": "0x2"},
                ],
                CID_B: [
                    {"timestamp": t0 + 40.0, "price": 0.41, "size": 500.0, "token_id": "t_leg_y", "condition_id": CID_B, "side": "SELL", "tx_hash": "0x3"},
                ],
            }
            st_bad = arena._process_t_maker_resting_quotes(books_wide, t0 + 120.0, trades_by_condition=trades_bad, run_early_recycle=False)
            self.assertEqual(st_bad["fills"], 0)
            self.assertIn("8A_Q_fifo", tr8a["resting_quotes"])
            self.assertIn("8B_Q_leg", tr8b["resting_quotes"])

            # Cycle B (t0+950s):
            # - CID_A: +35 SELL @ 0.41 at t0+200s -> cumulative 75 >= 70 -> TAPE_FIFO_QUEUE fill!
            # - CID_B: complement BUY @ 0.60 at t0+250s (eff_px=0.40 < 0.41) -> TAPE_TRADE_THROUGH fill!
            # - CID_C: SELL @ 0.40 at t0+600s (< cutoff t0+900s) -> pre-TTL TAPE_TRADE_THROUGH fill!
            trades_good = {
                CID_A: trades_bad[CID_A] + [
                    {"timestamp": t0 + 200.0, "price": 0.41, "size": 35.0, "token_id": "t_fifo", "condition_id": CID_A, "side": "SELL", "tx_hash": "0x4"},
                ],
                CID_B: [
                    {"timestamp": t0 + 250.0, "price": 0.60, "size": 15.0, "token_id": "t_leg_n", "condition_id": CID_B, "side": "BUY", "tx_hash": "0x5"},
                ],
                CID_C: [
                    {"timestamp": t0 + 600.0, "price": 0.40, "size": 10.0, "token_id": "t_prettl", "condition_id": CID_C, "side": "SELL", "tx_hash": "0x6"},
                ],
            }
            st_ok = arena._process_t_maker_resting_quotes(books_wide, t0 + 950.0, trades_by_condition=trades_good, run_early_recycle=False)
            self.assertEqual(st_ok["fills"], 3)
            self.assertEqual(tr8a["open_positions"]["8A_MK_m_fifo_YES"]["fill_source"], "TAPE_FIFO_QUEUE")
            self.assertEqual(tr8a["fill_sources"]["TAPE_FIFO_QUEUE"], 1)
            self.assertEqual(tr8b["open_positions"]["8B_MK_m_leg_YES"]["fill_source"], "TAPE_TRADE_THROUGH")
            self.assertEqual(tr10c["open_positions"]["10C_MK_m_prettl_YES"]["fill_source"], "TAPE_TRADE_THROUGH")

    def test_04_steam_cancel_adverse_mid_drop_and_pregame_cutoff_override_tape(self) -> None:
        t0 = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # 1) T16A steam-canceled (fair drops from 0.47 -> 0.41) MUST NOT fill even with trade-through!
            tr16 = arena.state["tracks"]["T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER"]
            tr16["resting_quotes"]["16A_Q_steam"] = {
                "track": "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER", "market_id": "m_st", "cluster_id": "CS1",
                "side": "YES", "token_id": "t_st", "condition_id": CID_A, "limit_px": 0.41,
                "entry_px": 0.41, "p_model": 0.47, "shares": 20.0, "notional_usd": 8.2,
                "queue_ahead_shares": 0.0, "quote_ttl_sec": 900.0, "cancel_on_mid_drop": 0.025, "opened_ts": t0,
            }
            arena._kalshi_t16a_fair_prob_map = {"m_st": (0.415, t0 + 60.0)}

            # 2) T8A adverse mid-drop (midpoint=0.38 <= 0.41 - 0.025) MUST NOT fill even with trade-through!
            tr8a = arena.state["tracks"]["T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"]
            tr8a["resting_quotes"]["8A_Q_adv"] = {
                "track": "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE", "market_id": "m_adv", "cluster_id": "CA1",
                "side": "YES", "token_id": "t_adv", "condition_id": CID_B, "limit_px": 0.41,
                "entry_px": 0.41, "p_model": 0.47, "shares": 20.0, "notional_usd": 8.2,
                "queue_ahead_shares": 0.0, "quote_ttl_sec": 900.0, "cancel_on_mid_drop": 0.025, "opened_ts": t0,
            }

            # 3) T15C trade printed AFTER gs_ts - 120s (in-play cutoff) MUST NOT fill -> PREGAME_CUTOFF!
            tr15 = arena.state["tracks"]["T15C_ISOLATED_NHL_SHARP_MAKER"]
            tr15["resting_quotes"]["15C_Q_late"] = {
                "track": "T15C_ISOLATED_NHL_SHARP_MAKER", "market_id": "m_late", "cluster_id": "NHL:E1",
                "espn_event_id": "E1", "side": "YES", "token_id": "t_late", "condition_id": CID_C,
                "limit_px": 0.52, "entry_px": 0.52, "p_model": 0.58, "shares": 20.0, "notional_usd": 10.4,
                "queue_ahead_shares": 0.0, "quote_ttl_sec": 900.0, "opened_ts": t0,
                "game_start_ts": t0 + 200.0,  # cutoff = t0 + 80.0
            }

            # 4) T13A 2-leg DN pair filled via tape MUST abort if Leg 2 hedge ask ran away > +1.5c!
            tr13 = arena.state["tracks"]["T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"]
            tr13["resting_quotes"]["13A_Q_run"] = {
                "track": "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR", "market_id": "m_dn", "cluster_id": "DN1",
                "side": "YES", "token_id": "t_dn1", "condition_id": CID_D, "limit_px": 0.40, "entry_px": 0.40,
                "p_model": 0.45, "shares": 20.0, "notional_usd": 16.0, "queue_ahead_shares": 0.0,
                "quote_ttl_sec": 900.0, "cancel_on_mid_drop": 0.025, "opened_ts": t0,
                "delta_neutral_pair": True,
                "legs": [
                    {"token_id": "t_dn1", "market_id": "m_dn", "shares": 20.0, "entry_px": 0.40},
                    {"token_id": "t_dn2", "market_id": "m_dn2", "shares": 20.0, "entry_px": 0.40},
                ],
            }

            books = {
                "t_st": _bk("t_st", 0.40, 0.45, ts=t0 + 120.0),
                "t_adv": _bk("t_adv", 0.36, 0.40, ts=t0 + 120.0),  # mid = 0.38 <= 0.385
                "t_late": _bk("t_late", 0.51, 0.56, ts=t0 + 120.0),
                "t_dn1": _bk("t_dn1", 0.39, 0.44, ts=t0 + 120.0),
                "t_dn2": _bk("t_dn2", 0.40, 0.45, ts=t0 + 120.0),  # 0.45 > 0.40 + 0.015 -> abort!
            }
            trades = {
                CID_A: [{"timestamp": t0 + 50.0, "price": 0.39, "size": 50.0, "token_id": "t_st", "condition_id": CID_A, "side": "SELL", "tx_hash": "0xa"}],
                CID_B: [{"timestamp": t0 + 50.0, "price": 0.39, "size": 50.0, "token_id": "t_adv", "condition_id": CID_B, "side": "SELL", "tx_hash": "0xb"}],
                # Trade at t0 + 100s > cutoff (t0 + 80s) -> must NOT fill!
                CID_C: [{"timestamp": t0 + 100.0, "price": 0.50, "size": 50.0, "token_id": "t_late", "condition_id": CID_C, "side": "SELL", "tx_hash": "0xc"}],
                CID_D: [{"timestamp": t0 + 50.0, "price": 0.39, "size": 50.0, "token_id": "t_dn1", "condition_id": CID_D, "side": "SELL", "tx_hash": "0xd"}],
            }
            st = arena._process_t_maker_resting_quotes(
                books,
                t0 + 120.0,
                t2b_fair_probs={"15C_Q_late": 0.58},
                trades_by_condition=trades,
                run_early_recycle=False,
            )
            self.assertEqual(st["fills"], 0)
            self.assertEqual(tr16["unfilled_reasons"].get("STEAM_CANCELED"), 1)
            self.assertEqual(tr8a["unfilled_reasons"].get("ADVERSE_MID_DROP"), 1)
            self.assertEqual(tr15["unfilled_reasons"].get("PREGAME_CUTOFF"), 1)
            self.assertEqual(len(tr13["open_positions"]), 0)
            self.assertEqual(len(tr13["resting_quotes"]), 0)

    def test_05_t15c_nhl_telemetry_signals_seen_and_45s_fast_refresh_t_maker_tape_fill(self) -> None:
        now_ts = round(time.time() - 60.0, 3)
        gs_ok = datetime.fromtimestamp(now_ts + 6.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        gs_far = datetime.fromtimestamp(now_ts + 72.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        espn_games = [
            {
                "event_id": "NHL_OK", "league": "NHL", "game_state": "PREGAME",
                "home_name": "Boston Bruins", "home_short": "Bruins", "home_aliases": ["Bruins", "Boston Bruins"],
                "away_name": "Toronto Maple Leafs", "away_short": "Maple Leafs", "away_aliases": ["Maple Leafs", "Toronto Maple Leafs"],
                "p_home": 0.58, "p_away": 0.42, "start_ts": now_ts + 6.0 * 3600.0,
            },
            {
                "event_id": "NHL_FAR", "league": "NHL", "game_state": "PREGAME",
                "home_name": "New York Rangers", "home_short": "Rangers", "home_aliases": ["Rangers", "New York Rangers"],
                "away_name": "Detroit Red Wings", "away_short": "Red Wings", "away_aliases": ["Red Wings", "Detroit Red Wings"],
                "p_home": 0.58, "p_away": 0.42, "start_ts": now_ts + 72.0 * 3600.0,
            },
        ]
        sports_events = [
            {
                "id": "ev_nhl_ok", "title": "Bruins vs. Maple Leafs", "endDate": gs_ok,
                "markets": [{
                    "id": "m_nhl_ok", "conditionId": CID_A, "question": "Bruins vs. Maple Leafs",
                    "outcomes": '["Bruins", "Maple Leafs"]', "clobTokenIds": '["nhl_y1", "nhl_n1"]',
                    "sportsMarketType": "moneyline", "gameStartTime": gs_ok, "endDate": gs_ok,
                    "volumeNum": 25000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                }],
            },
            {
                "id": "ev_nhl_far", "title": "Rangers vs. Red Wings", "endDate": gs_far,
                "markets": [{
                    "id": "m_nhl_far", "conditionId": CID_B, "question": "Rangers vs. Red Wings",
                    "outcomes": '["Rangers", "Red Wings"]', "clobTokenIds": '["nhl_y2", "nhl_n2"]',
                    "sportsMarketType": "moneyline", "gameStartTime": gs_far, "endDate": gs_far,
                    "volumeNum": 25000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                }],
            },
        ]
        books = {
            "nhl_y1": _bk("nhl_y1", 0.50, 0.56, bid_sz=30.0, ts=now_ts),
            "nhl_n1": _bk("nhl_n1", 0.44, 0.50, bid_sz=30.0, ts=now_ts),
            "nhl_y2": _bk("nhl_y2", 0.50, 0.56, bid_sz=30.0, ts=now_ts),
            "nhl_n2": _bk("nhl_n2", 0.44, 0.50, bid_sz=30.0, ts=now_ts),
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=espn_games, xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={}, sports_events=sports_events,
            )
            tr15 = arena.state["tracks"]["T15C_ISOLATED_NHL_SHARP_MAKER"]
            self.assertEqual(tr15["signals_seen"], 1)
            self.assertIn("15C_Q_m_nhl_ok", tr15["resting_quotes"])
            q15 = tr15["resting_quotes"]["15C_Q_m_nhl_ok"]
            self.assertEqual(q15["condition_id"], CID_A)
            self.assertEqual(q15["queue_ahead_shares"], 0.0)  # Stepped 1c inside 0.50 bid -> 0 queue ahead!
            diag15 = arena.state["feed_health"]["track_reject_diag"]["T15C"]
            self.assertEqual(diag15["seen_nhl_pregame"], 2)
            self.assertEqual(diag15["tte_gt_48h"], 1)
            self.assertEqual(diag15["passed"], 1)
            sig_path = Path(td) / "live_graduated_signals.jsonl"
            self.assertFalse(sig_path.exists() and "T15C_ISOLATED_NHL_SHARP_MAKER" in sig_path.read_text(encoding="utf-8"))

            # Now simulate 45s `run_live_fast_refresh`: wide 0.50/0.56 book stays wide, but real tape seller hits bid!
            tr16 = arena.state["tracks"]["T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER"]
            tr16["resting_quotes"]["16A_MK_m_cpi_YES"] = {
                "track": "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER", "market_id": "m_cpi", "cluster_id": "KMAC:CPI_MOM:26DEC",
                "side": "YES", "token_id": "cpi_y", "condition_id": CID_C, "limit_px": 0.07,
                "entry_px": 0.07, "entry_px_15x": 0.074, "p_model": 0.11, "shares": 50.0,
                "notional_usd": 3.5, "queue_ahead_shares": 10.0, "quote_ttl_sec": 900.0,
                "cancel_on_mid_drop": 0.025, "opened_ts": now_ts,
            }
            arena._espn_cache = (now_ts, espn_games)
            arena._last_live_refresh_ctx = {"saved_ts": now_ts, "live_tokens": ["nhl_n1"]}
            t_fill = round(time.time() - 5.0, 3)
            fast_books = {
                "nhl_y1": _bk("nhl_y1", 0.50, 0.56, bid_sz=30.0, ts=t_fill),
                "nhl_n1": _bk("nhl_n1", 0.44, 0.50, bid_sz=30.0, ts=t_fill),
                "cpi_y": _bk("cpi_y", 0.06, 0.11, bid_sz=10.0, ts=t_fill),
            }
            fast_trades = {
                CID_A: [{"timestamp": t_fill, "price": q15["limit_px"], "size": 30.0, "token_id": "nhl_y1", "condition_id": CID_A, "side": "SELL", "tx_hash": "0xf1"}],
                CID_C: [{"timestamp": t_fill, "price": 0.065, "size": 25.0, "token_id": "cpi_y", "condition_id": CID_C, "side": "SELL", "tx_hash": "0xf2"}],
            }
            res_fast = arena.run_live_fast_refresh(books_override=fast_books, r0_trades_override=fast_trades)
            # PCL-183: `T2B` is paused (`PAUSED_PCL183_SHADOW_TRACKS`); isolated `T15C` (`CID_A`) + `T16A` (`CID_C`) fill (`2` fills total).
            self.assertEqual(res_fast["t_maker_fills"], 2)
            self.assertIn("15C_MK_m_nhl_ok_YES", tr15["open_positions"])
            self.assertEqual(tr15["open_positions"]["15C_MK_m_nhl_ok_YES"]["fill_source"], "TAPE_FIFO_QUEUE")
            self.assertIn("16A_MK_m_cpi_YES", tr16["open_positions"])
            self.assertEqual(tr16["open_positions"]["16A_MK_m_cpi_YES"]["fill_source"], "TAPE_TRADE_THROUGH")

    def test_06_lf_ledger_parity_and_permission_gate_no_harvester_code_change(self) -> None:
        root_ledger = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ops_ledger = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_ledger, ops_ledger, "POLICY_CHANGE_LEDGER mirror drift detected")
        self.assertNotIn(b"\r\n", root_ledger)

        pcl172_paths = (
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
        )
        for rel in pcl172_paths:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        ok, violations = PermissionGate().inspect_candidate_diff(list(pcl172_paths), "\n".join("+" + r for r in pcl172_paths))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")

        # Shadow-only invariant: changing ONLY PCL-172 files MUST NOT trigger live harvester or alpha124 restart!
        pre_h = {p: "old" for p in pcl172_paths}
        loc_h = {p: "new" for p in pcl172_paths}
        self.assertFalse(compute_harvester_code_changed(pcl172_paths, pre_h, loc_h))
        self.assertFalse(compute_alpha124_code_changed(pcl172_paths, pre_h, loc_h))


if __name__ == "__main__":
    unittest.main()
