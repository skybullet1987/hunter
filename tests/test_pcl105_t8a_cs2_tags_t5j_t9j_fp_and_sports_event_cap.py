#!/usr/bin/env python3
"""PCL-105: T8A abbreviated CS2 handicap tag matching, T5J reverted-fade midpoint fair-prob
profit-take continuity, T9J open-position fair-prob continuity, and cross-track single-match
sports/esports stacking cap."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _extract_sports_event_stack_key,
    _find_sports_event_stack_conflicts,
    evaluate_early_tp_trigger,
    step_v14_graduated_tournament_orchestrator,
)


def _mk_book(tok: str, bid: float, ask: float, now_ts: float, sz: float = 100.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)], ts=now_ts)


class _DummyExec:
    def __init__(self) -> None:
        self.entry_posts = []
        self.canceled = []

    def post_maker_entry_order(self, *a, **kw):
        self.entry_posts.append((a, kw))
        return {"success": True, "orderID": f"OID_{len(self.entry_posts)}", "price": kw.get("price", 0.5)}

    def cancel_order(self, oid: str):
        self.canceled.append(oid)
        return True

    def get_order_status(self, oid: str):
        return {"status": "LIVE", "size_matched": 0.0}


class TestPCL105Guards(unittest.TestCase):
    def test_01_t8a_abbreviated_cs2_handicap_tag_nem_and_prefix(self) -> None:
        now_ts = datetime(2026, 12, 8, 15, 10, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "live_harvester_state.json"
            st_path.write_text(
                json.dumps({"active_positions": {"GTRN_7671364": {"market_id": "7671364", "token_id": "NT_NEM"}}}),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, live_state_path=st_path)
            emitted = []
            arena._emit_live_graduated_signal = lambda *a, **kw: emitted.append((a, kw))

            # Exact live Polymarket question: `NEM (-1.5)` vs `Inner Circle Academy (+1.5)`
            # while outcomes are `["Team Nemesis", "Inner Circle Academy"]` (in-play + empty books)
            ev_nem = {
                "id": "1525117",
                "title": "Counter-Strike: Inner Circle Academy vs Team Nemesis (BO3)",
                "_is_inplay": True,
                "startTime": "2026-12-08T13:00:00Z",
                "markets": [{
                    "id": "7671364",
                    "sportsMarketType": "map_handicap",
                    "question": "Map Handicap: NEM (-1.5) vs Inner Circle Academy (+1.5)",
                    "outcomes": '["Team Nemesis", "Inner Circle Academy"]',
                    "clobTokenIds": '["YT_NEM", "NT_NEM"]',
                    "gameStartTime": "2026-12-08T13:00:00Z",
                }],
            }
            # Also verify unique >=3-char prefix fallback when BOTH sides are abbreviated (`NEM` vs `INN`)
            ev_pref = {
                "id": "1525999",
                "title": "Counter-Strike: Team Nemesis vs Inner Circle (BO3)",
                "_is_inplay": False,
                "startTime": "2026-12-08T18:00:00Z",
                "markets": [{
                    "id": "7699999",
                    "sportsMarketType": "map_handicap",
                    "question": "Map Handicap: NEM (-1.5) vs INN (+1.5)",
                    "outcomes": '["Inner Circle", "Team Nemesis"]',
                    "clobTokenIds": '["YT_P", "NT_P"]',
                    "gameStartTime": "2026-12-08T18:00:00Z",
                    "volumeNum": 15000.0,
                }],
            }
            kal_w7 = {
                "esports_spreads": [{
                    "game_date_ymd": "2026-12-08",
                    "team0": "Team Nemesis",
                    "team1": "Inner Circle Academy",
                    "fav_team": "Team Nemesis",
                    "pm_line": -1.5,
                    "yes_bid": 0.84,
                    "yes_ask": 0.88,
                    "ticker": "KXCS2SPREAD-NEM",
                }, {
                    "game_date_ymd": "2026-12-08",
                    "team0": "Team Nemesis",
                    "team1": "Inner Circle",
                    "fav_team": "Team Nemesis",
                    "pm_line": -1.5,
                    "yes_bid": 0.60,
                    "yes_ask": 0.64,
                    "ticker": "KXCS2SPREAD-NEM2",
                }],
            }
            books = {
                "YT_P": _mk_book("YT_P", 0.37, 0.39, now_ts),
                "NT_P": _mk_book("NT_P", 0.61, 0.63, now_ts),
            }
            arena._eval_t8a_kalshi_extended_esports(
                kalshi_wave7_snap=kal_w7, esports_events=[ev_nem, ev_pref], books=books, now_ts=now_ts
            )
            # outcomes[0] == Team Nemesis (-1.5) -> p_yes = 0.86; zero in-play entries!
            self.assertAlmostEqual(arena._live_fair_probs_cache["7671364"]["p_yes"], 0.86, places=4)
            # outcomes[0] == Inner Circle (+1.5) -> complemented 1 - 0.62 = 0.38!
            self.assertAlmostEqual(arena._live_fair_probs_cache["7699999"]["p_yes"], 0.38, places=4)
            self.assertEqual(emitted, [])

    def test_02_t5j_reverted_fade_records_midpoint_for_open_and_unlocks_profit_take(self) -> None:
        now_ts = datetime(2026, 12, 8, 15, 10, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "live_harvester_state.json"
            st_path.write_text(
                json.dumps({
                    "active_positions": {
                        "GTRN_7472925": {"market_id": "7472925", "token_id": "NT_NET"},
                        "GTRN_DISP": {"market_id": "M_DISP", "token_id": "NT_D"},
                    }
                }),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, live_state_path=st_path)
            ev = {
                "id": "34051",
                "markets": [
                    {
                        "id": "7472925",
                        "question": "Netanyahu out by December 13, 2026?",
                        "clobTokenIds": '["YT_NET", "NT_NET"]',
                        "endDate": "2026-12-13T23:59:00Z",
                        "volumeNum": 50000.0,
                        "feesEnabled": False,
                    },
                    {
                        "id": "7472999",
                        "question": "Non-open sibling?",
                        "clobTokenIds": '["YT_S", "NT_S"]',
                        "endDate": "2026-12-13T23:59:00Z",
                        "volumeNum": 50000.0,
                        "feesEnabled": False,
                    },
                    {
                        "id": "M_DISP",
                        "question": "Disputed open?",
                        "clobTokenIds": '["YT_D", "NT_D"]',
                        "endDate": "2026-12-13T23:59:00Z",
                        "volumeNum": 50000.0,
                        "feesEnabled": False,
                        "umaResolutionStatus": "disputed",
                    },
                ],
            }
            # NO bid=0.28, ask=0.29 (YES bid=0.71, ask=0.72, mid=0.715 -> p_no=0.285)
            books = {
                "YT_NET": _mk_book("YT_NET", 0.71, 0.72, now_ts),
                "NT_NET": _mk_book("NT_NET", 0.28, 0.29, now_ts),
                "YT_S": _mk_book("YT_S", 0.71, 0.72, now_ts),
                "NT_S": _mk_book("NT_S", 0.28, 0.29, now_ts),
                "YT_D": _mk_book("YT_D", 0.71, 0.72, now_ts),
                "NT_D": _mk_book("NT_D", 0.28, 0.29, now_ts),
            }
            arena._eval_t5j_behavioral_maker(ev, books=books, now_ts=now_ts)
            self.assertAlmostEqual(arena._live_fair_probs_cache["7472925"]["p_yes"], 0.715, places=4)
            self.assertNotIn("7472999", arena._live_fair_probs_cache)
            self.assertNotIn("M_DISP", arena._live_fair_probs_cache)

            # Verify CONVERGED_PROFIT_TAKE fires on winning fade (entry 0.26, bid 0.28, ask 0.29, p_no=0.285)
            trig_win = evaluate_early_tp_trigger(
                entry_px=0.26, live_bid=0.28, live_ask=0.29, tick_size=0.01,
                p_side_model=0.27575, p_curr=0.285, p_curr_fresh=True,
                track_id="T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
            )
            self.assertEqual(trig_win, (0.29, "CONVERGED_PROFIT_TAKE"))
            # Verify midpoint can NEVER trigger spurious NEG_EV_SALVAGE when losing (entry 0.26, bid 0.20, ask 0.21, p_no=0.205)
            trig_loss = evaluate_early_tp_trigger(
                entry_px=0.26, live_bid=0.20, live_ask=0.21, tick_size=0.01,
                p_side_model=0.27575, p_curr=0.205, p_curr_fresh=True,
                track_id="T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
            )
            self.assertIsNone(trig_loss)

    def test_03_t9j_open_position_fair_prob_continuity_without_books_or_sub12h(self) -> None:
        now_ts = datetime(2026, 12, 8, 15, 10, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "live_harvester_state.json"
            st_path.write_text(
                json.dumps({"active_positions": {"GTRN_7591011": {"market_id": "7591011", "token_id": "NT_TSLA"}}}),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, live_state_path=st_path)
            emitted = []
            arena._emit_live_graduated_signal = lambda *a, **kw: emitted.append((a, kw))
            eq_pool = [
                {
                    "id": "7591011",
                    "question": "Will Tesla (TSLA) close at <$385 on the final day of trading of the week of Dec 7 – Dec 11?",
                    "clobTokenIds": '["YT_TSLA", "NT_TSLA"]',
                    "endDate": "2026-12-08T21:00:00Z",  # sub-12h (~5.8h) AND missing from books!
                    "volumeNum": 25000.0,
                },
                {
                    "id": "7591999",
                    "question": "Will Tesla (TSLA) close at <$385 on the final day of trading of the week of Dec 7 – Dec 11?",
                    "clobTokenIds": '["YT_X", "NT_X"]',
                    "endDate": "2026-12-08T21:00:00Z",
                    "volumeNum": 25000.0,
                },
            ]
            arena._eval_t9j_equity_commodity_skew(
                equity_pool=eq_pool,
                equity_vol_snap={"TSLA": {"spot": 360.0, "vol_annual": 0.62}},
                yahoo_vol_indices={"VIX": 22.0, "VXN": 32.0, "SKEW": 146.0},
                books={},
                now_ts=now_ts,
            )
            self.assertIn("7591011", arena._live_fair_probs_cache)
            py = arena._live_fair_probs_cache["7591011"]["p_yes"]
            self.assertTrue(0.001 <= py <= 0.999 and py > 0.80, py)
            self.assertNotIn("7591999", arena._live_fair_probs_cache)
            self.assertEqual(emitted, [])

    def test_04_sports_event_stack_cap_blocks_cross_track_and_exempts_dust_and_r0(self) -> None:
        now_f = 1_800_000_000.0
        # Replay event_id=1525117 (`SPORTS:CS2:1525117` T5B + `SPORTS:ESPORTS:1525117` T4G share identical key!)
        k_5b = _extract_sports_event_stack_key({
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "event_id": "1525117",
            "macro_factor": "SPORTS:CS2:1525117",
        })
        k_4g = _extract_sports_event_stack_key({
            "track_id": "T4G_ESPORTS_BO3_MATH_RV",
            "event_id": "1525117",
            "macro_factor": "SPORTS:ESPORTS:1525117",
        })
        self.assertEqual(k_5b, "SPORTS_EVENT:1525117")
        self.assertEqual(k_4g, "SPORTS_EVENT:1525117")
        # R0 pure-arb boxes & non-sports crypto are exempt (None)
        self.assertIsNone(_extract_sports_event_stack_key({"track_id": "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE", "event_id": "1525117"}))
        self.assertIsNone(_extract_sports_event_stack_key({"track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "event_id": "1496067", "macro_factor": "CRYPTO_BETA"}))

        # <$2.00 dust stub does NOT block; >=$2.00 position DOES block
        pos_dust = {"7668230": {"market_id": "7668230", "event_id": "1525269", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "macro_factor": "SPORTS:DOTA2:1525269", "cost_usd": 0.87}}
        self.assertEqual(_find_sports_event_stack_conflicts(None, pos_dust, {}, "SPORTS_EVENT:1525269", exclude_mid="7668229"), [])

        # End-to-end: T5B holds $4.16 on ShindeN vs paiN (1520300) -> T4G handicap $12.96 on same event is blocked!
        with tempfile.TemporaryDirectory() as td:
            ex = _DummyExec()
            rb = {
                "enable_barbell_graduated_live": True,
                "enable_barbell_t4g_map_winner_live": False,
                "graduated_max_slots_per_sports_event": 1,
                "barbell_graduated_tracks": ["T4G_ESPORTS_BO3_MATH_RV", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
                "graduated_wave1_allowed_barbell_tracks": ["T4G_ESPORTS_BO3_MATH_RV", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
                "wave2_deferred_barbell_tracks": [],
                "barbell_max_open_slots": 20,
                "barbell_max_open_nav_pct": 0.92,
                "barbell_max_resting_quotes": 15,
            }
            hv = types.SimpleNamespace(
                dry_run=False,
                executor=ex,
                state_file=Path(td) / "state.json",
                live_bankroll=150.0,
                _last_known_collateral=150.0,
                total_account_equity=180.0,
                reconciled_nav_usd=180.0,
                active_positions={},
                closed_positions=[],
                pending_entry_intents={},
                _grad_tourn_open_positions={
                    "7648298": {
                        "slot_id": "GTRN_7648298",
                        "market_id": "7648298",
                        "event_id": "1520300",
                        "source": "BARBELL",
                        "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                        "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                        "macro_factor": "SPORTS:CS2:1520300",
                        "side": "NO",
                        "token_id": "TOK_5B",
                        "shares": 8.49,
                        "entry_px": 0.49,
                        "cost_usd": 4.16,
                        "end_ts": now_f + 36000.0,
                        "status": "POSITION_CONFIRMED",
                    }
                },
                _grad_tourn_pending_quotes={},
                _grad_tourn_auto_paused_tracks={},
                _grad_tourn_recent_exit_lockouts={},
                _grad_tourn_recent_entry_lockouts={},
                _grad_tourn_last_mtm_save_ts=now_f,
                risk_halt=False,
                global_halt=False,
                global_halt_reasons=[],
                control_plane=None,
                save_state=lambda: None,
                _riskless_boxes_cfg=rb,
                strategy_config={"riskless_boxes": rb},
                risk_config={"riskless_boxes": rb},
                _get_live_book=lambda _t: {"bids": [{"price": "0.72", "size": "100"}], "asks": [{"price": "0.74", "size": "100"}], "_ws_ts": now_f},
                _wallet_token_balance=lambda _t: (None, "NONE"),
            )
            sig_dup = {
                "signal_id": "BB_T4G_7675290_NO_1",
                "source": "BARBELL",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "sub_engine": "BO3_ASYM_HANDICAP_TEAM0_MINUS_1_5",
                "market_id": "7675290",
                "condition_id": "0x" + "3" * 64,
                "event_id": "1520300",
                "cluster_id": "ESPORTS_BO3:1520300",
                "factor_key": "ESPORTS_BO3:1520300",
                "question": "Map Handicap: paiN (-1.5) vs ShindeN (+1.5)",
                "side": "NO",
                "token_id": "TOK_4G",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.72,
                "p_side_model": 0.78,
                "edge_bps": 600.0,
                "tte_days": 0.3,
                "end_ts": now_f + 36000.0,
                "game_start_ts": now_f + 7200.0,
                "emitted_ts": now_f - 2.0,
                "suggested_notional_usd": 12.96,
            }
            fp = Path(td) / "fp.json"
            fp.write_text(json.dumps({"updated_ts": now_f, "markets": {}}), encoding="utf-8")
            res = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[sig_dup], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertTrue(
                any(a.get("market_id") == "7675290" and a.get("action") == "SPORTS_EVENT_STACK_CAP" for a in res["actions"]),
                res["actions"],
            )
            self.assertEqual(ex.entry_posts, [])

        cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["riskless_boxes"]["graduated_max_slots_per_sports_event"], 1)

    def test_05_pure_lf_ledgers_and_permission_gate(self) -> None:
        touched = [
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl105_t8a_cs2_tags_t5j_t9j_fp_and_sports_event_cap.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in touched:
            self.assertNotIn(b"\r\n", (REPO_ROOT / rel).read_bytes(), rel)
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        cfg = json.loads((REPO_ROOT / "config/paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, reasons = PermissionGate(cfg).inspect_candidate_diff(changed_files=touched, diff_text="")
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
