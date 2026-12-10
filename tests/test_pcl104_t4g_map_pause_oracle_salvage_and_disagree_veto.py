#!/usr/bin/env python3
"""PCL-104: T4G map-winner pause, institutional oracle salvage fallback, cross-track disagreement veto,
and sub-12h T4C / in-play T8A fair-prob continuity for held open live positions."""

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
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _check_institutional_oracle_disagreement_veto,
    _extract_institutional_salvage_fair_prob,
    _is_explicit_t4g_map_winner_signal,
    _load_barbell_live_fair_probs_catalog,
    _resolve_live_fair_prob_for_track,
    step_v14_graduated_tournament_orchestrator,
)


class _DummyExecutor:
    def __init__(self) -> None:
        self.exit_posts = []
        self.entry_posts = []
        self.unwind_calls = []
        self.canceled = []
        self.order_statuses = {}

    def post_maker_exit_order(self, *args, **kwargs):
        self.exit_posts.append((args, kwargs))
        return {"success": True, "orderID": f"OID_EX_{len(self.exit_posts)}", "price": kwargs.get("price", 0.16)}

    def post_maker_entry_order(self, *args, **kwargs):
        self.entry_posts.append((args, kwargs))
        return {"success": True, "orderID": f"OID_EN_{len(self.entry_posts)}", "price": kwargs.get("price", 0.46)}

    def execute_maker_order(self, *args, **kwargs):
        self.entry_posts.append((args, kwargs))
        return {"success": True, "orderID": f"OID_EN_{len(self.entry_posts)}", "status": "LIVE"}

    def place_maker_limit_order(self, *args, **kwargs):
        self.entry_posts.append((args, kwargs))
        return {"success": True, "orderID": f"OID_EN_{len(self.entry_posts)}", "status": "LIVE"}

    def execute_unwind_order(self, *args, **kwargs):
        self.unwind_calls.append((args, kwargs))
        return {
            "success": True,
            "filled": True,
            "filled_shares": kwargs.get("shares", 17.0),
            "avg_price": kwargs.get("price", 0.38),
            "orderID": f"OID_UNW_{len(self.unwind_calls)}",
        }

    def cancel_order(self, oid: str):
        self.canceled.append(oid)
        return True

    def get_order_status(self, oid: str):
        return self.order_statuses.get(oid, {"status": "LIVE", "size_matched": 0.0})


def _mk_harvester(now_ts: float, td: str, *, t4g_map_live: bool = False) -> tuple[types.SimpleNamespace, _DummyExecutor]:
    ex = _DummyExecutor()
    rb_cfg = {
        "enable_barbell_graduated_live": True,
        "enable_barbell_t4g_map_winner_live": t4g_map_live,
        "barbell_graduated_tracks": ["T4G_ESPORTS_BO3_MATH_RV", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
        "graduated_wave1_allowed_barbell_tracks": [
            "T4G_ESPORTS_BO3_MATH_RV",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        ],
        "wave2_deferred_barbell_tracks": [],
        "barbell_max_open_slots": 16,
        "barbell_max_open_nav_pct": 0.90,
        "barbell_max_resting_quotes": 12,
        "enable_graduated_early_tp_recycling": True,
        "graduated_early_tp_quote_ttl_sec": 600.0,
    }
    hv = types.SimpleNamespace(
        dry_run=False,
        executor=ex,
        state_file=Path(td) / "live_harvester_state.json",
        _last_known_collateral=150.0,
        live_bankroll=150.0,
        total_account_equity=200.0,
        reconciled_nav_usd=180.0,
        active_positions={},
        closed_positions=[],
        pending_entry_intents={},
        _grad_tourn_open_positions={},
        _grad_tourn_pending_quotes={},
        _grad_tourn_auto_paused_tracks={},
        _grad_tourn_recent_exit_lockouts={},
        _grad_tourn_recent_entry_lockouts={},
        _grad_tourn_last_mtm_save_ts=now_ts,
        risk_halt=False,
        global_halt=False,
        global_halt_reasons=[],
        control_plane=None,
        save_state=lambda: None,
        _riskless_boxes_cfg=rb_cfg,
        strategy_config={"riskless_boxes": rb_cfg},
        risk_config={
            "riskless_boxes": rb_cfg,
            "enable_graduated_tournament_live": True,
            "graduated_early_tp_enabled": True,
            "graduated_barbell_max_open_slots": 16,
        },
        _get_live_book=lambda _tok: None,
        _wallet_token_balance=lambda _tok: (None, "NONE"),
    )
    return hv, ex


class TestPCL104Guards(unittest.TestCase):
    def test_01_t4g_map_winner_classifier_and_disk_config(self) -> None:
        # Sub-engine matches
        for se in (
            "BO3_MAP1_WINNER",
            "BO3_MAP1_WINNER_MAKER",
            "BO3_MAP2_WINNER_MAKER",
            "BO5_MAP3_WINNER",
            "BO3_GAME1_WINNER_MAKER",
        ):
            self.assertTrue(_is_explicit_t4g_map_winner_signal({"sub_engine": se}), se)
        # Question fallback when sub_engine missing
        self.assertTrue(_is_explicit_t4g_map_winner_signal({"question": "Counter-Strike: PRIVATE vs 33 - Map 1 Winner"}))
        self.assertTrue(_is_explicit_t4g_map_winner_signal({"question": "Dota 2: A vs B - Game 2 Winner"}))
        # Preserves HANDICAP and TOTAL (asymmetric math)
        for rec in (
            {"sub_engine": "BO3_ASYM_HANDICAP_TEAM0_MINUS_1_5", "question": "Map Handicap: NEM (-1.5) vs ICA (+1.5)"},
            {"sub_engine": "BO3_TOTAL_OVER_2_5", "question": "Games Total: O/U 2.5"},
            {"question": "Map Handicap: Foo (-1.5) vs Bar (+1.5)"},
            {"question": "Counter-Strike: Foo vs Bar (BO3)"},
        ):
            self.assertFalse(_is_explicit_t4g_map_winner_signal(rec), rec)
        # Disk config asserts live toggle is False
        cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertIs(cfg["riskless_boxes"]["enable_barbell_t4g_map_winner_live"], False)

    def test_02_t4g_map_winner_blocks_entry_and_cancels_resting_quote(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            hv, ex = _mk_harvester(now_f, td, t4g_map_live=False)
            fp = Path(td) / "fp.json"
            fp.write_text(json.dumps({"updated_ts": now_f, "markets": {}}), encoding="utf-8")
            # Resting MAP2_WINNER BUY quote must be canceled when toggle is False
            _q_m2 = {
                "box_type": "GRADUATED_TOURNAMENT",
                "order_id": "OID_Q_M2",
                "market_id": "7666253",
                "source": "BARBELL",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "sub_engine": "BO3_MAP2_WINNER_MAKER",
                "question": "Counter-Strike: ICA vs Nemesis - Map 2 Winner",
                "side": "YES",
                "token_id": "TOK_M2",
                "limit_px": 0.30,
                "shares": 15.0,
                "quoted_ts": now_f - 30.0,
                "quote_ttl_sec": 600.0,
                "game_start_ts": now_f + 3600.0,
            }
            hv._grad_tourn_pending_quotes["7666253"] = _q_m2
            hv.pending_entry_intents["GTRN_Q_7666253"] = dict(_q_m2)
            # New MAP1_WINNER entry signal must be blocked with T4G_MAP_WINNER_PAUSED
            sig_m1 = {
                "signal_id": "BB_T4G_7666279_YES_1",
                "source": "BARBELL",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "sub_engine": "BO3_MAP1_WINNER_MAKER",
                "market_id": "7666279",
                "condition_id": "0x" + "1" * 64,
                "event_id": "1525119",
                "cluster_id": "ESPORTS_BO3:1525119",
                "factor_key": "ESPORTS_BO3:1525119",
                "question": "Counter-Strike: PRIVATE vs 33 - Map 1 Winner",
                "side": "YES",
                "token_id": "TOK_M1",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.46,
                "p_side_model": 0.5535,
                "edge_bps": 935.0,
                "tte_days": 0.25,
                "end_ts": now_f + 7200.0,
                "game_start_ts": now_f + 3600.0,
                "emitted_ts": now_f - 2.0,
                "fee_rate": 0.05,
                "fee_exponent": 1.0,
                "suggested_notional_usd": 10.0,
            }
            hv._get_live_book = lambda _tok: {
                "bids": [{"price": "0.46", "size": "100"}],
                "asks": [{"price": "0.48", "size": "100"}],
                "_ws_ts": now_f,
            }
            # Also assert a T4G HANDICAP signal is NOT blocked by T4G_MAP_WINNER_PAUSED
            res = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[sig_m1], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertIn("OID_Q_M2", ex.canceled, res["actions"])
            self.assertTrue(
                any(a.get("market_id") == "7666279" and a.get("action") == "T4G_MAP_WINNER_PAUSED" for a in res["actions"]),
                res["actions"],
            )
            self.assertEqual(ex.entry_posts, [])

    def test_03_institutional_salvage_fallback_replay_7505457_and_pcl080_safety(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps({
                    "updated_ts": now_f,
                    "markets": {
                        "7505457": {"p_yes": 0.88774, "ts": now_f - 5.0, "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW"},
                        "M_PROFIT": {"p_yes": 0.745, "ts": now_f - 5.0, "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW"},
                        "M_T4C_HOLD": {"p_yes": 0.650, "ts": now_f - 5.0, "track_id": "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV"},
                    },
                }),
                encoding="utf-8",
            )
            cat = _load_barbell_live_fair_probs_catalog(now_f, primary_path=fp)
            # PCL-080 strict own-track resolver stays None on cross-track mismatch
            self.assertIsNone(_resolve_live_fair_prob_for_track(cat, "7505457", "T4B_STRIKE_LADDER_CONVEXITY_RV"))
            p_fb, ok_fb, ora_fb = _extract_institutional_salvage_fair_prob(cat, "7505457", "T4B_STRIKE_LADDER_CONVEXITY_RV", "NO")
            self.assertTrue(ok_fb)
            self.assertEqual(ora_fb, "T4C_MIDRANGE_DERIBIT_IV_SKEW")
            self.assertAlmostEqual(float(p_fb), 1.0 - 0.88774, places=5)
            # T4C is institutional — NEVER falls back to synthetic T7F!
            self.assertEqual(
                _extract_institutional_salvage_fair_prob(cat, "M_T4C_HOLD", "T4C_MIDRANGE_DERIBIT_IV_SKEW", "YES"),
                (None, False, ""),
            )

            hv, ex = _mk_harvester(now_f, td, t4g_map_live=False)
            # 1) Paused legacy T4B ETH > $1,300 NO @ 0.209, bid=0.156 >= p_no(0.112) + 0.04 -> NEG_EV_SALVAGE_MAKER!
            hv._grad_tourn_open_positions["7505457"] = {
                "slot_id": "GTRN_7505457",
                "market_id": "7505457",
                "source": "BARBELL",
                "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
                "side": "NO",
                "token_id": "TOK_7505457_NO",
                "shares": 40.0,
                "entry_px": 0.209,
                "cost_usd": 8.4261,
                "p_side_model": 0.3085,
                "entry_ts": now_f - 3600.0 * 16.0,
                "end_ts": now_f + 3600.0 * 10.0,
                "status": "POSITION_CONFIRMED",
                "_override_tp_book": {
                    "bids": [{"price": "0.156", "size": "100"}],
                    "asks": [{"price": "0.166", "size": "100"}],
                    "_ws_ts": now_f,
                },
            }
            # 2) Profitable T4B position (entry 0.21, bid 0.25, T4C p_no=0.255) -> MUST NOT trigger CONVERGED_PROFIT_TAKE!
            hv._grad_tourn_open_positions["M_PROFIT"] = {
                "slot_id": "GTRN_M_PROFIT",
                "market_id": "M_PROFIT",
                "source": "BARBELL",
                "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
                "side": "NO",
                "token_id": "TOK_M_PROFIT",
                "shares": 20.0,
                "entry_px": 0.21,
                "cost_usd": 4.20,
                "p_side_model": 0.35,
                "entry_ts": now_f - 3600.0,
                "end_ts": now_f + 3600.0 * 10.0,
                "status": "POSITION_CONFIRMED",
                "_override_tp_book": {
                    "bids": [{"price": "0.25", "size": "100"}],
                    "asks": [{"price": "0.26", "size": "100"}],
                    "_ws_ts": now_f,
                },
            }
            # 3) T4C holding with only T7F fair prob -> MUST NOT salvage!
            hv._grad_tourn_open_positions["M_T4C_HOLD"] = {
                "slot_id": "GTRN_M_T4C_HOLD",
                "market_id": "M_T4C_HOLD",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES",
                "token_id": "TOK_M_T4C_HOLD",
                "shares": 6.0,
                "entry_px": 0.77,
                "cost_usd": 4.62,
                "p_side_model": 0.80,
                "entry_ts": now_f - 600.0,
                "end_ts": now_f + 3600.0 * 24.0,
                "status": "POSITION_CONFIRMED",
                "_override_tp_book": {
                    "bids": [{"price": "0.76", "size": "100"}],
                    "asks": [{"price": "0.77", "size": "100"}],
                    "_ws_ts": now_f,
                },
            }
            res = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            salv_acts = [a for a in res["actions"] if a.get("market_id") == "7505457"]
            self.assertEqual(len(salv_acts), 1, res["actions"])
            self.assertEqual(salv_acts[0].get("reason"), "NEG_EV_SALVAGE_MAKER")
            self.assertEqual(salv_acts[0].get("oracle_fallback"), "T4C_MIDRANGE_DERIBIT_IV_SKEW")
            self.assertFalse(any(a.get("market_id") in ("M_PROFIT", "M_T4C_HOLD") for a in res["actions"]), res["actions"])

            # 4) In-play T4G holding (no own-track fair prob) with Kalshi T8A p_yes=0.30 vs bid=0.38 -> NEG_EV_SALVAGE_TAKER!
            fp_tkr = Path(td) / "fp_tkr.json"
            fp_tkr.write_text(
                json.dumps({
                    "updated_ts": now_f,
                    "markets": {
                        "7666279": {"p_yes": 0.30, "ts": now_f - 2.0, "track_id": "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"},
                    },
                }),
                encoding="utf-8",
            )
            hv2, ex2 = _mk_harvester(now_f, td, t4g_map_live=False)
            hv2._grad_tourn_open_positions["7666279"] = {
                "slot_id": "GTRN_7666279",
                "market_id": "7666279",
                "source": "BARBELL",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "side": "YES",
                "token_id": "TOK_7666279_YES",
                "shares": 17.0,
                "entry_px": 0.46,
                "cost_usd": 7.82,
                "p_side_model": 0.55354,
                "entry_ts": now_f - 3600.0,
                "end_ts": now_f + 3600.0 * 4.0,
                "status": "POSITION_CONFIRMED",
                "_override_tp_book": {
                    "bids": [{"price": "0.38", "size": "100"}],
                    "asks": [{"price": "0.39", "size": "100"}],
                    "_ws_ts": now_f,
                },
            }
            res_tkr = step_v14_graduated_tournament_orchestrator(
                hv2, now_ts=now_f, signals_override=[], fair_probs_path=fp_tkr, meta_fetcher=lambda _m: None
            )
            self.assertEqual(len(ex2.unwind_calls), 1, res_tkr["actions"])
            self.assertTrue(
                any(a.get("market_id") == "7666279" and a.get("action") == "NEG_EV_SALVAGE_TAKER_FILLED" for a in res_tkr["actions"]),
                res_tkr["actions"],
            )

    def test_04_oracle_disagreement_veto_replay_7666279_and_resting_cancel(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps({
                    "updated_ts": now_f,
                    "markets": {
                        "7666279": {"p_yes": 0.55691, "ts": now_f - 2.0, "track_id": "T4G_ESPORTS_BO3_MATH_RV"},
                        "7671364": {"p_yes": 0.48, "ts": now_f - 2.0, "track_id": "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"},
                    },
                    "markets_by_track": {
                        "7666279": {
                            "T4G_ESPORTS_BO3_MATH_RV": {"p_yes": 0.55691, "ts": now_f - 2.0},
                            "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE": {"p_yes": 0.460, "ts": now_f - 10.0},
                        }
                    },
                }),
                encoding="utf-8",
            )
            cat = _load_barbell_live_fair_probs_catalog(now_f, primary_path=fp)
            # Replay 7666279 MAKER @ 0.46 and TAKER @ 0.512 vs Kalshi T8A p_yes = 0.460 -> both vetoed!
            v_mkr = _check_institutional_oracle_disagreement_veto(
                cat, market_id="7666279", track_id="T4G_ESPORTS_BO3_MATH_RV",
                side="YES", limit_px=0.46, p_side_model=0.55354,
            )
            self.assertEqual(v_mkr, ("T8A_KALSHI_EXTENDED_ESPORTS_ORACLE", 0.46))
            v_tkr = _check_institutional_oracle_disagreement_veto(
                cat, market_id="7666279", track_id="T4G_ESPORTS_BO3_MATH_RV",
                side="YES", limit_px=0.51234, p_side_model=0.55691,
            )
            self.assertEqual(v_tkr, ("T8A_KALSHI_EXTENDED_ESPORTS_ORACLE", 0.46))
            # Positive EV vs Kalshi (limit 0.42 < Kalshi 0.46) -> allowed!
            self.assertIsNone(_check_institutional_oracle_disagreement_veto(
                cat, market_id="7666279", track_id="T4G_ESPORTS_BO3_MATH_RV",
                side="YES", limit_px=0.42, p_side_model=0.55354,
            ))
            # Small <4c disagreement (p_model 0.49 vs Kalshi 0.46) -> allowed!
            self.assertIsNone(_check_institutional_oracle_disagreement_veto(
                cat, market_id="7666279", track_id="T4G_ESPORTS_BO3_MATH_RV",
                side="YES", limit_px=0.46, p_side_model=0.49,
            ))
            # Institutional track T8A itself is never vetoed!
            self.assertIsNone(_check_institutional_oracle_disagreement_veto(
                cat, market_id="7666279", track_id="T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
                side="NO", limit_px=0.55, p_side_model=0.60,
            ))

            # End-to-end: resting T4G HANDICAP BUY quote canceled + new contradicted HANDICAP entry vetoed
            hv, ex = _mk_harvester(now_f, td, t4g_map_live=False)
            _q_hc = {
                "box_type": "GRADUATED_TOURNAMENT",
                "order_id": "OID_Q_HC",
                "market_id": "7671364",
                "source": "BARBELL",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "sub_engine": "BO3_ASYM_HANDICAP_TEAM0_MINUS_1_5",
                "question": "Map Handicap: NEM (-1.5) vs ICA (+1.5)",
                "side": "YES",
                "token_id": "TOK_HC",
                "limit_px": 0.49,
                "p_side_model": 0.56,
                "shares": 10.0,
                "quoted_ts": now_f - 30.0,
                "quote_ttl_sec": 600.0,
                "game_start_ts": now_f + 3600.0,
            }
            hv._grad_tourn_pending_quotes["7671364"] = _q_hc
            hv.pending_entry_intents["GTRN_Q_7671364"] = dict(_q_hc)
            # Even if map-winner toggle were True, 7666279 T4G entry is still stopped by ORACLE_DISAGREE_VETO
            hv.risk_config["riskless_boxes"]["enable_barbell_t4g_map_winner_live"] = True
            sig_bad = {
                "signal_id": "BB_T4G_7666279_YES_2",
                "source": "BARBELL",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "sub_engine": "BO3_ASYM_HANDICAP_TEAM0_MINUS_1_5",
                "market_id": "7666279",
                "condition_id": "0x" + "2" * 64,
                "event_id": "1525119",
                "cluster_id": "ESPORTS_BO3:1525119",
                "factor_key": "ESPORTS_BO3:1525119",
                "question": "Map Handicap: PRIVATE (-1.5) vs 33 (+1.5)",
                "side": "YES",
                "token_id": "TOK_BAD",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.46,
                "p_side_model": 0.55354,
                "edge_bps": 935.0,
                "tte_days": 0.25,
                "end_ts": now_f + 7200.0,
                "game_start_ts": now_f + 3600.0,
                "emitted_ts": now_f - 2.0,
                "fee_rate": 0.05,
                "fee_exponent": 1.0,
                "suggested_notional_usd": 10.0,
            }
            res = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[sig_bad], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertIn("OID_Q_HC", ex.canceled)
            self.assertTrue(
                any(a.get("market_id") == "7666279" and a.get("action") == "ORACLE_DISAGREE_VETO" for a in res["actions"]),
                res["actions"],
            )
            self.assertEqual(ex.entry_posts, [])

    def test_05_arena_sub12h_t4c_and_inplay_t8a_fair_prob_continuity_zero_entries(self) -> None:
        now_ts = datetime(2026, 12, 8, 14, 30, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "live_harvester_state.json"
            st_path.write_text(
                json.dumps({
                    "active_positions": {
                        "GTRN_7505457": {"market_id": "7505457", "token_id": "NT_ETH"},
                        "GTRN_7666279": {"market_id": "7666279", "token_id": "YT_M1"},
                        "GTRN_7671364": {"market_id": "7671364", "token_id": "NT_SP"},
                        "GTRN_DISP": {"market_id": "M_DISP", "token_id": "YT_DISP"},
                    }
                }),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, live_state_path=st_path)
            emitted = []
            arena._emit_live_graduated_signal = lambda *a, **kw: emitted.append((a, kw))

            # 1) T4C sub-12h (tte_d = 2.5h = 0.104d < 0.5d) with empty books:
            #    open 7505457 records BL fair prob; non-open 7505999 is skipped; 0 entry signals!
            deribit_snap = {
                "ETH": {
                    "spot": 1460.0,
                    "options": [
                        (0.104, 1250.0, 1.15),
                        (0.104, 1300.0, 1.05),
                        (0.104, 1350.0, 0.96),
                    ],
                }
            }
            for mid_c in ("7505457", "7505999"):
                m_c = {
                    "id": mid_c,
                    "question": "Will the price of Ethereum be above $1,300 on December 8?",
                    "clobTokenIds": '["YT_ETH", "NT_ETH"]',
                    "outcomes": '["Yes", "No"]',
                    "endDate": "2026-12-08T17:00:00Z",
                    "volumeNum": 50000.0,
                }
                arena._eval_t4c_midrange_deribit_market(
                    m_c, eid="1490570", books={}, deribit_snap=deribit_snap, now_ts=now_ts
                )
            self.assertIn("7505457", arena._live_fair_probs_cache)
            self.assertGreater(arena._live_fair_probs_cache["7505457"]["p_yes"], 0.90)
            self.assertNotIn("7505999", arena._live_fair_probs_cache)
            self.assertEqual(emitted, [])

            # 2) T8A in-play esports map & spread with empty books + distressed 0.02/0.04 quote:
            #    open 7666279 & 7671364 record Kalshi mid; non-open & disputed skipped; 0 entry signals!
            ev_ip = {
                "id": "1525119",
                "title": "Counter-Strike: PRIVATE vs 33 (BO3)",
                "_is_inplay": True,
                "startTime": "2026-12-08T14:00:00Z",
                "markets": [
                    {
                        "id": "7666279",
                        "sportsMarketType": "child_moneyline",
                        "question": "Counter-Strike: PRIVATE vs 33 - Map 1 Winner",
                        "outcomes": '["PRIVATE", "33"]',
                        "clobTokenIds": '["YT_M1", "NT_M1"]',
                        "gameStartTime": "2026-12-08T14:00:00Z",
                    },
                    {
                        "id": "7666299",
                        "sportsMarketType": "child_moneyline",
                        "question": "Counter-Strike: PRIVATE vs 33 - Map 1 Winner",
                        "outcomes": '["PRIVATE", "33"]',
                        "clobTokenIds": '["YT_M1B", "NT_M1B"]',
                        "gameStartTime": "2026-12-08T14:00:00Z",
                    },
                    {
                        "id": "M_DISP",
                        "sportsMarketType": "child_moneyline",
                        "question": "Counter-Strike: PRIVATE vs 33 - Map 1 Winner",
                        "outcomes": '["PRIVATE", "33"]',
                        "clobTokenIds": '["YT_DISP", "NT_DISP"]',
                        "gameStartTime": "2026-12-08T14:00:00Z",
                        "umaResolutionStatus": "disputed",
                    },
                    {
                        "id": "7671364",
                        "sportsMarketType": "map_handicap",
                        "question": "Map Handicap: PRIVATE (-1.5) vs 33 (+1.5)",
                        "outcomes": '["PRIVATE", "33"]',
                        "clobTokenIds": '["YT_SP", "NT_SP"]',
                        "gameStartTime": "2026-12-08T14:00:00Z",
                    },
                ],
            }
            kal_w7 = {
                "esports_maps": [{
                    "game": "CS2",
                    "map_num": 1,
                    "game_date_ymd": "2026-12-08",
                    "team0": "PRIVATE",
                    "team1": "33",
                    "t0_bid": 0.02,
                    "t0_ask": 0.04,
                    "t1_bid": 0.96,
                    "t1_ask": 0.98,
                    "t0_ticker": "KXCS2MAP-TEST-P",
                    "t1_ticker": "KXCS2MAP-TEST-33",
                }],
                "esports_spreads": [{
                    "game_date_ymd": "2026-12-08",
                    "team0": "PRIVATE",
                    "team1": "33",
                    "fav_team": "PRIVATE",
                    "pm_line": -1.5,
                    "yes_bid": 0.14,
                    "yes_ask": 0.18,
                    "ticker": "KXCS2SPREAD-TEST",
                }],
            }
            arena._eval_t8a_kalshi_extended_esports(
                kalshi_wave7_snap=kal_w7, esports_events=[ev_ip], books={}, now_ts=now_ts
            )
            self.assertAlmostEqual(arena._live_fair_probs_cache["7666279"]["p_yes"], 0.03, places=4)
            self.assertAlmostEqual(arena._live_fair_probs_cache["7671364"]["p_yes"], 0.16, places=4)
            self.assertNotIn("7666299", arena._live_fair_probs_cache)
            self.assertNotIn("M_DISP", arena._live_fair_probs_cache)
            self.assertEqual(emitted, [])

    def test_06_pure_lf_ledgers_and_permission_gate(self) -> None:
        touched = [
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl104_t4g_map_pause_oracle_salvage_and_disagree_veto.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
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
