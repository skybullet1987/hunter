#!/usr/bin/env python3
"""PCL-106: High-Sharpe scale-back (pause 6 unvalidated 0-cluster canaries, 4%-6% clips,
65% open NAV, $30/$15 macro factor caps, $20 fast-gun reserve), `SALVAGE_DELAYED_PENDING`
reconciliation (with Phase 1 settlement deferral & 60s inventory-backoff spam protection),
and unpromoted `T8A`/`T9J`/`T9K` fair-prob-only continuity inside `run_live_fast_refresh()`."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.deploy_polymarket_live as deploy_mod  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)

TEST_REL = "tests/test_pcl106_high_sharpe_scaleback_and_salvage_delayed_reconcile.py"


class _StubExec:
    def __init__(self, unwind_responses=None, *, onchain_bal=15.0) -> None:
        self._unwind_responses = list(unwind_responses or [])
        self.unwind_calls = []
        self.exit_posts = []
        self.released = []
        self.onchain_bal = onchain_bal
        self.order_statuses = {}

    def execute_unwind_order(self, *args, **kwargs):
        self.unwind_calls.append((args, kwargs))
        if self._unwind_responses:
            return self._unwind_responses.pop(0)
        return {"success": False, "outcome_unknown": False, "error": "NO_MATCH"}

    def post_maker_exit_order(self, *args, **kwargs):
        self.exit_posts.append((args, kwargs))
        return {"success": True, "orderID": f"OID_MKR_{len(self.exit_posts)}", "price": kwargs.get("price", 0.25)}

    def release_inventory(self, reservation_id: str):
        self.released.append(reservation_id)
        return True

    def get_onchain_erc1155_balance(self, _tok: str):
        return self.onchain_bal

    def get_order_status(self, oid: str):
        return self.order_statuses.get(oid, {"status": "DELAYED", "size_matched": 0.0})

    def cancel_order(self, _oid: str):
        return True


def _mk_harvester(now_ts: float, td: str, ex: _StubExec) -> types.SimpleNamespace:
    rb_cfg = {
        "enable_barbell_graduated_live": True,
        "enable_barbell_t4g_map_winner_live": False,
        "barbell_graduated_tracks": ["T4G_ESPORTS_BO3_MATH_RV", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
        "graduated_wave1_allowed_barbell_tracks": [
            "T4G_ESPORTS_BO3_MATH_RV",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        ],
        "barbell_max_open_slots": 18,
        "barbell_max_open_nav_pct": 0.65,
        "barbell_max_resting_quotes": 12,
        "enable_graduated_early_tp_recycling": True,
        "graduated_early_tp_quote_ttl_sec": 600.0,
        "s2_nr3_fak_reconcile_grace_sec": 5.0,
    }
    return types.SimpleNamespace(
        dry_run=False,
        executor=ex,
        state_file=Path(td) / "live_harvester_state.json",
        _last_known_collateral=60.0,
        live_bankroll=60.0,
        total_account_equity=151.0,
        reconciled_nav_usd=151.0,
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
        },
        _get_live_book=lambda _tok: None,
        _wallet_token_balance=lambda _tok: (ex.onchain_bal, "ONCHAIN"),
    )


def _mk_pos_7666253(now_f: float, *, bid: float = 0.24, ask: float = 0.26) -> dict:
    return {
        "slot_id": "GTRN_7666253_1796700079",
        "market_id": "7666253",
        "source": "BARBELL",
        "track_id": "T4G_ESPORTS_BO3_MATH_RV",
        "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
        "side": "YES",
        "token_id": "TOK_7666253_YES",
        "shares": 15.0,
        "entry_px": 0.30,
        "cost_usd": 4.50,
        "p_side_model": 0.38,
        "fee_rate_applied": 0.0,
        "fee_exponent_applied": 1.0,
        "entry_ts": now_f - 3600.0,
        "end_ts": now_f + 3600.0 * 4.0,
        "status": "POSITION_CONFIRMED",
        "_override_tp_book": {
            "bids": [{"price": f"{bid:.4f}", "size": "100"}],
            "asks": [{"price": f"{ask:.4f}", "size": "100"}],
            "_ws_ts": now_f,
        },
    }


def _write_fp(path: Path, now_f: float, mid: str, p_yes: float, tid: str = "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE") -> None:
    path.write_text(
        json.dumps({"updated_ts": now_f, "markets": {mid: {"p_yes": p_yes, "ts": now_f - 2.0, "track_id": tid}}}),
        encoding="utf-8",
    )


def _seed_arena_caches(arena: bsa.BarbellShadowArena, t0: float) -> None:
    arena._deribit_cache = (t0, {})
    arena._espn_cache = (t0, [])
    arena._xtracker_cache = (t0, [])
    arena._hrrr_cache = (t0, {})
    arena._global_wx_ens_cache = (t0, {})
    arena._metar_cache = (t0, {})
    arena._kalshi_cache = (t0, {"weather": [], "price": [], "sports": [], "esports": []})
    arena._kalshi_t5b_cache = (t0, {"macro": [], "ext_sports": [], "ext_spreads": [], "ext_totals": [], "props": []})
    arena._esports_cache = (t0, [])
    arena._equity_vol_cache = (t0, {})
    arena._altcoin_vol_cache = (t0, {})
    arena._rewards_cache = (t0, {})
    arena._sports_cache = (t0, [])
    arena._disputed_cache = (t0, [])
    arena._ladder_cache = (t0, [])
    arena._smart_money_cache = (t0, {})
    arena._smart_money_meta_cache = (t0, [])
    arena._ornn_cache = (t0, {})
    arena._fed_futures_cache = (t0, {})
    arena._usgs_cache = (t0, [])
    arena._quake_ev_cache = (t0, [])
    arena._ornn_ev_cache = (t0, [])
    arena._macro_ev_cache = (t0, [])
    arena._sports_tree_cache = (t0, {"alt_trees": [], "ufc": [], "tennis": []})
    arena._prop_mkts_cache = (t0, [])
    arena._soccer_paired_cache = (t0, [])
    arena._hit_barrier_ev_cache = (t0, [])
    arena._kalshi_t7c_cache = (t0, {"nba_ext_props": [], "us_1h_lines": [], "eu_soccer": []})
    arena._kalshi_wave7_cache = (t0, {"esports_cod": [], "esports_maps": [], "esports_spreads": [], "tennis_ml": [], "tennis_sets": [], "eu_soccer_ext": [], "eu_soccer_3way": []})
    arena._mv_opt_cache = (t0, {"OKX": {}, "BYBIT": {}})
    arena._yahoo_vol_idx_cache = (t0, {})
    arena._kalshi_wave8_cache = (t0, {"rt_score": [], "ndx_close": [], "tsla_deliv": []})
    arena._bom_cache = (t0, {"is_actual": False, "rows": []})
    arena._steam_cache = (t0, {})
    arena._movie_ev_cache = (t0, [])
    arena._t7d_ev_cache = (t0, [])
    arena._t7e_ev_cache = (t0, {"updown_markets": [], "crypto_partitions": []})


class TestPCL106ScalebackAndSalvageDelayed(unittest.TestCase):
    def test_01_live_disk_config_scaleback_and_permission_gate(self) -> None:
        disk = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk)
        rb = merged["riskless_boxes"]

        expected_core = {
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T3E_LIVE_METAR_WEATHER_LOCK",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
            "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE",
            "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
            "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
            "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
            "R0_06_UP_BARRIER_MONOTONICITY_BOX",
            "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
            "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
            "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
            "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
            "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
            "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
            "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
            "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
            "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
            "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX",
            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
            "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
            "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
            "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
        }
        expected_v11 = [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        ]
        self.assertFalse(rb["single_leg_post_clinch_only_mode"])
        self.assertTrue(rb["enable_barbell_graduated_live"])
        self.assertEqual(rb["barbell_graduated_tracks"], expected_v11)
        self.assertEqual(rb["graduated_wave1_allowed_barbell_tracks"], expected_v11)

        paused_canaries = (
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
            "T2E_EQUITY_COMMODITY_IV_NO",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
            "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
            "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
            "T8B_KALSHI_TENNIS_SHARP_ORACLE",
            "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
            "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        )
        for c in paused_canaries:
            self.assertNotIn(c, rb["barbell_graduated_tracks"])
            self.assertNotIn(c, rb["graduated_wave1_allowed_barbell_tracks"])

        self.assertAlmostEqual(rb["barbell_canary_max_nav_pct"], 0.030, places=4)
        self.assertAlmostEqual(rb["barbell_max_open_nav_pct"], 0.450, places=4)
        self.assertAlmostEqual(rb["non_r0_max_total_open_exposure_nav_pct"], 0.450, places=4)
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_usd"], 500.0, places=2)
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_nav_pct"], 0.450, places=4)
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_usd"], 200.0, places=2)
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_nav_pct"], 0.160, places=4)
        self.assertEqual(rb["barbell_max_open_slots"], 12)
        self.assertEqual(rb["barbell_max_resting_quotes"], 10)
        self.assertEqual(rb["barbell_t5b_max_resting_quotes"], 4)
        self.assertAlmostEqual(rb["gatling_fast_gun_reserve_usd"], 20.0, places=2)
        self.assertAlmostEqual(rb["graduated_kelly_mult"], 0.50, places=4)
        self.assertAlmostEqual(rb["graduated_kelly_min_nav_pct_default"], 0.025, places=4)
        self.assertAlmostEqual(rb["graduated_tournament_daily_net_loss_usd"], 6.0, places=2)
        self.assertAlmostEqual(rb["graduated_tournament_daily_gross_loss_usd"], 9.6, places=2)
        self.assertAlmostEqual(rb["graduated_tournament_daily_net_loss_nav_pct"], 0.05, places=4)
        self.assertAlmostEqual(rb["graduated_tournament_daily_gross_loss_nav_pct"], 0.08, places=4)
        self.assertEqual(rb["graduated_tournament_max_daily_losses_per_sleeve"], 3)
        self.assertAlmostEqual(rb["graduated_track_fast_fail_max_drawdown_usd"], 6.0, places=2)

        ov = rb["barbell_track_nav_pct_overrides"]
        min_ov = rb["graduated_kelly_min_nav_pct_overrides"]
        for tid in expected_core:
            self.assertIn(tid, ov)
            self.assertLessEqual(float(ov[tid]), 0.350 if tid.startswith("R0_") else 0.120, tid)
            self.assertGreaterEqual(float(ov[tid]), 0.050, tid)
            self.assertLessEqual(float(min_ov[tid]), float(ov[tid]), tid)

        # Prior guardrails & locked safety invariants intact
        self.assertFalse(rb["enable_barbell_t5b_weather_live"])
        self.assertFalse(rb["enable_barbell_t5b_sports_live"])
        self.assertFalse(rb["enable_barbell_t4g_map_winner_live"])
        self.assertEqual(rb["graduated_max_slots_per_sports_event"], 1)
        self.assertTrue(rb["graduated_isolate_t5b_subdomain_breakers"])
        self.assertTrue(rb["graduated_enable_partial_tp_runner"])
        self.assertTrue(merged["directional"]["riskless_only_mode"])
        self.assertFalse(rb["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertFalse(rb["enable_domain_b_rebate_maker_live"])
        self.assertFalse(rb["enable_s2_twap_lock_live"])

        ok, vio = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk)
        self.assertTrue(ok, vio)

    def test_02_salvage_delayed_pending_replay_mkt_7666253_and_phase1_deferral(self) -> None:
        now_f = 1_796_742_968.0  # 2026-12-08 15:16:08 UTC
        oid = "0x7876f4af3b42642ee2cb25b3061b9d744153a4d17ff46c2c0973f656dd7cf76a"
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            _write_fp(fp, now_f, "7666253", p_yes=0.10)
            ex = _StubExec(
                unwind_responses=[
                    {
                        "success": False,
                        "orderID": oid,
                        "matched_size": 0.0,
                        "retryable": False,
                        "outcome_unknown": True,
                        "reservation_id": oid,
                        "error": "Status: delayed",
                        "raw": {"orderID": oid, "takingAmount": "", "makingAmount": "", "status": "delayed", "success": True},
                    }
                ],
                onchain_bal=15.0,
            )
            hv = _mk_harvester(now_f, td, ex)
            hv._grad_tourn_open_positions["7666253"] = _mk_pos_7666253(now_f, bid=0.24, ask=0.26)

            # Cycle 1: transitions cleanly to SALVAGE_DELAYED_PENDING with ZERO maker fallback spam
            r1 = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertEqual(len(ex.unwind_calls), 1)
            self.assertEqual(len(ex.exit_posts), 0)
            pos = hv._grad_tourn_open_positions["7666253"]
            self.assertEqual(pos["exit_order_status"], "SALVAGE_DELAYED_PENDING")
            self.assertEqual(pos["exit_order_id"], oid)
            self.assertEqual(pos["exit_reservation_id"], oid)
            self.assertAlmostEqual(pos["target_exit_price"], 0.24, places=4)
            self.assertTrue(any(a.get("action") == "NEG_EV_SALVAGE_TAKER_DELAYED" for a in r1["actions"]), r1["actions"])

            # Cycle 2: even if market reports resolved loss (0/1) in Phase 1 while still DELAYED, defer settlement & do not re-unwind!
            def _resolved_loss_meta(_m: str) -> dict:
                return {"closed": True, "outcomePrices": '["0", "1"]', "umaResolutionStatus": "resolved"}

            with mock.patch(
                "src.polymarket_research.execution_control_plane.query_order_fill_state_unified",
                return_value=(0.0, 0.0, 0.0, "DELAYED"),
            ):
                _write_fp(fp, now_f + 2.0, "7666253", p_yes=0.05)
                step_v14_graduated_tournament_orchestrator(
                    hv, now_ts=now_f + 2.0, signals_override=[], fair_probs_path=fp, meta_fetcher=_resolved_loss_meta
                )
            self.assertIn("7666253", hv._grad_tourn_open_positions)
            self.assertEqual(len(hv.closed_positions), 0)
            self.assertEqual(len(ex.unwind_calls), 1)
            self.assertEqual(len(ex.exit_posts), 0)

            # Cycle 3: CLOB confirms MATCHED at exact 23.7c ($3.555 proceeds -> -$0.945 net PnL instead of -$4.50!)
            ex.onchain_bal = 0.0
            with mock.patch(
                "src.polymarket_research.execution_control_plane.query_order_fill_state_unified",
                return_value=(15.0, 3.555, 0.0, "MATCHED"),
            ):
                _write_fp(fp, now_f + 4.0, "7666253", p_yes=0.05)
                r3 = step_v14_graduated_tournament_orchestrator(
                    hv, now_ts=now_f + 4.0, signals_override=[], fair_probs_path=fp, meta_fetcher=_resolved_loss_meta
                )
            self.assertNotIn("7666253", hv._grad_tourn_open_positions)
            self.assertIn(oid, ex.released)
            self.assertEqual(len(hv.closed_positions), 1)
            closed = hv.closed_positions[0]
            self.assertIn("NEG_EV_SALVAGE_TAKER", str(closed.get("close_reason") or closed.get("exit_reason")))
            self.assertAlmostEqual(float(closed["net_pnl_usd"]), -0.945, places=3)
            self.assertTrue(any(a.get("action") == "NEG_EV_SALVAGE_TAKER_FILLED" for a in r3["actions"]), r3["actions"])

    def test_03_salvage_raw_delayed_cancel_clear_and_erc1155_fallback(self) -> None:
        now_f = 1_796_743_000.0
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            _write_fp(fp, now_f, "7666253", p_yes=0.08)
            # Raw response with success=True & status="delayed" must NOT be treated as immediately matched
            ex = _StubExec(
                unwind_responses=[{"success": True, "status": "delayed", "orderID": "0xraw_del"}],
                onchain_bal=15.0,
            )
            hv = _mk_harvester(now_f, td, ex)
            hv._grad_tourn_open_positions["7666253"] = _mk_pos_7666253(now_f, bid=0.22, ask=0.24)
            step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertEqual(hv._grad_tourn_open_positions["7666253"]["exit_order_status"], "SALVAGE_DELAYED_PENDING")
            self.assertEqual(len(hv.closed_positions), 0)

            # After grace period, CANCELED + full wallet balance clears cleanly and sets 15s retry cooldown
            with mock.patch(
                "src.polymarket_research.execution_control_plane.query_order_fill_state_unified",
                return_value=(0.0, 0.0, 0.0, "CANCELED"),
            ):
                _write_fp(fp, now_f + 10.0, "7666253", p_yes=0.08)
                hv._grad_tourn_open_positions["7666253"]["_override_tp_book"]["_ws_ts"] = now_f + 10.0
                step_v14_graduated_tournament_orchestrator(
                    hv, now_ts=now_f + 10.0, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
                )
            p_after = hv._grad_tourn_open_positions["7666253"]
            self.assertNotIn("exit_order_status", p_after)
            self.assertNotIn("exit_order_id", p_after)
            self.assertIn("0xraw_del", ex.released)
            self.assertEqual(len(ex.unwind_calls), 1)  # cooldown prevented immediate same-tick retry

            # ERC-1155 full drop fallback when CLOB query stays UNKNOWN past grace period
            p_after["exit_order_id"] = "0xerc_del"
            p_after["exit_reservation_id"] = "0xerc_del"
            p_after["exit_order_status"] = "SALVAGE_DELAYED_PENDING"
            p_after["target_exit_price"] = 0.237
            p_after["exit_submitted_ts"] = now_f + 10.0
            ex.onchain_bal = 0.0
            with mock.patch(
                "src.polymarket_research.execution_control_plane.query_order_fill_state_unified",
                return_value=(0.0, 0.0, 0.0, "UNKNOWN"),
            ):
                _write_fp(fp, now_f + 25.0, "7666253", p_yes=0.05)
                r_erc = step_v14_graduated_tournament_orchestrator(
                    hv, now_ts=now_f + 25.0, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
                )
            self.assertNotIn("7666253", hv._grad_tourn_open_positions)
            self.assertIn("0xerc_del", ex.released)
            self.assertTrue(
                any(a.get("action") == "NEG_EV_SALVAGE_TAKER_ERC1155_RECONCILED" for a in r_erc["actions"]),
                r_erc["actions"],
            )
            self.assertAlmostEqual(float(hv.closed_positions[-1]["net_pnl_usd"]), -0.945, places=3)

    def test_04_salvage_inventory_backoff_suppresses_spam_and_uses_taking_amount(self) -> None:
        now_f = 1_796_743_100.0
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            _write_fp(fp, now_f, "7666253", p_yes=0.05)
            ex = _StubExec(
                unwind_responses=[
                    {
                        "success": False,
                        "orderID": None,
                        "matched_size": 0.0,
                        "outcome_unknown": False,
                        "error": "SELL_INVENTORY_RECONCILIATION_REQUIRED: unreserved 0.00 < requested 15.00 (reserved: 0.00)",
                    },
                    {
                        "success": True,
                        "orderID": "0xshould_not_run_during_backoff",
                        "matched_size": 15.0,
                        "taking_amount": 3.555,
                        "fee_usd": 0.0,
                    },
                ],
                onchain_bal=0.0,
            )
            hv = _mk_harvester(now_f, td, ex)
            hv._grad_tourn_open_positions["7666253"] = _mk_pos_7666253(now_f, bid=0.24, ask=0.26)

            for dt in (0.0, 0.5, 1.0, 10.0, 59.0):
                _write_fp(fp, now_f + dt, "7666253", p_yes=0.05)
                hv._grad_tourn_open_positions["7666253"]["_override_tp_book"]["_ws_ts"] = now_f + dt
                step_v14_graduated_tournament_orchestrator(
                    hv, now_ts=now_f + dt, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
                )
            self.assertEqual(len(ex.unwind_calls), 1)
            self.assertEqual(len(ex.exit_posts), 0)

            # Once 60s backoff elapses, exact `taking_amount` (3.555 -> 0.237/sh) is booked
            _write_fp(fp, now_f + 61.0, "7666253", p_yes=0.05)
            hv._grad_tourn_open_positions["7666253"]["_override_tp_book"]["_ws_ts"] = now_f + 61.0
            step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f + 61.0, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertEqual(len(ex.unwind_calls), 2)
            self.assertNotIn("7666253", hv._grad_tourn_open_positions)
            self.assertAlmostEqual(float(hv.closed_positions[-1]["net_pnl_usd"]), -0.945, places=3)

    def test_05_unpromoted_t8a_t9j_t9k_fast_refresh_fair_prob_only_and_zero_http_unseeded(self) -> None:
        now_ts = datetime(2026, 12, 8, 15, 30, 0, tzinfo=timezone.utc).timestamp()
        end_iso = "2026-12-09T17:00:00Z"
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cfg_p = td_p / "cfg.json"
            cfg_p.write_text(
                json.dumps({
                    "riskless_boxes": {
                        "enable_barbell_graduated_live": True,
                        "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "T4G_ESPORTS_BO3_MATH_RV"],
                    }
                }),
                encoding="utf-8",
            )
            st_p = td_p / "live_harvester_state.json"
            st_p.write_text(
                json.dumps({
                    "active_positions": {
                        "GTRN_M_CS2": {"market_id": "M_CS2", "token_id": "CS2_Y"},
                        "GTRN_M_TSLA": {"market_id": "M_TSLA", "token_id": "TSLA_N"},
                        "GTRN_M_ETH": {"market_id": "M_ETH", "token_id": "ETH_Y"},
                        "GTRN_M_DISP": {"market_id": "M_DISP", "token_id": "DISP_Y"},
                    }
                }),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=td_p, nav_usd=1000.0, strategy_config_path=cfg_p, live_state_path=st_p)
            _seed_arena_caches(arena, now_ts - 10.0)
            arena._kalshi_wave7_cache = (
                now_ts - 10.0,
                {
                    "esports_cod": [],
                    "esports_maps": [],
                    "esports_spreads": [
                        {
                            "ticker": "KXCS2SPREAD-26DEC08-NEM-15",
                            "game_date_ymd": "2026-12-08",
                            "team0": "Team Nemesis",
                            "team1": "Inner Circle Academy",
                            "fav_team": "Team Nemesis",
                            "pm_line": -1.5,
                            "yes_bid": 0.62,
                            "yes_ask": 0.66,
                        }
                    ],
                    "tennis_ml": [],
                    "tennis_sets": [],
                    "eu_soccer_ext": [],
                    "eu_soccer_3way": [],
                },
            )
            arena._equity_vol_cache = (now_ts - 10.0, {"TSLA": {"spot": 360.0, "vol_annual": 0.60}})
            arena._yahoo_vol_idx_cache = (now_ts - 10.0, {"VIX": 21.0, "VXN": 30.0, "SKEW": 140.0})
            eth_smile = {"spot": 1450.0, "options": [(1.0, 1400.0, 0.70), (1.0, 1500.0, 0.68), (2.0, 1400.0, 0.70), (2.0, 1500.0, 0.68)]}
            arena._deribit_cache = (now_ts - 10.0, {"ETH": eth_smile})
            arena._mv_opt_cache = (now_ts - 10.0, {"OKX": {"ETH": eth_smile}, "BYBIT": {"ETH": eth_smile}})

            esp_ev = {
                "id": "ev_cs2",
                "title": "Counter-Strike: Team Nemesis vs Inner Circle Academy (BO3)",
                "_is_inplay": True,
                "endDate": end_iso,
                "markets": [
                    {
                        "id": "M_CS2",
                        "question": "Map Handicap: NEM (-1.5) vs Inner Circle Academy (+1.5)",
                        "sportsMarketType": "map_handicap",
                        "gameStartTime": "2026-12-08T15:00:00Z",
                        "endDate": end_iso,
                        "outcomes": '["Team Nemesis", "Inner Circle Academy"]',
                        "clobTokenIds": '["CS2_Y", "CS2_N"]',
                        "volumeNum": 15000.0,
                    },
                    {
                        "id": "M_CS2_UNHELD",
                        "question": "Map Handicap: NEM (-1.5) vs Inner Circle Academy (+1.5)",
                        "sportsMarketType": "map_handicap",
                        "gameStartTime": "2026-12-08T20:00:00Z",
                        "endDate": end_iso,
                        "outcomes": '["Team Nemesis", "Inner Circle Academy"]',
                        "clobTokenIds": '["U_Y", "U_N"]',
                        "volumeNum": 15000.0,
                    },
                ],
            }
            eq_pool = [
                {
                    "id": "M_TSLA",
                    "question": "Will Tesla (TSLA) close at <$385 on the final day of trading of the week of Dec 7 – Dec 11?",
                    "clobTokenIds": '["TSLA_Y", "TSLA_N"]',
                    "endDate": end_iso,
                    "volumeNum": 20000.0,
                }
            ]
            crp_pool = [
                {
                    "id": "M_ETH",
                    "question": "Will the price of Ethereum be between $1,400 and $1,500 on December 9?",
                    "clobTokenIds": '["ETH_Y", "ETH_N"]',
                    "endDate": end_iso,
                    "volumeNum": 30000.0,
                },
                {
                    "id": "M_DISP",
                    "question": "Will the price of Ethereum be between $1,400 and $1,500 on December 9?",
                    "clobTokenIds": '["DISP_Y", "DISP_N"]',
                    "endDate": end_iso,
                    "volumeNum": 30000.0,
                    "umaResolutionStatus": "disputed",
                },
            ]
            arena._last_live_refresh_ctx = {
                "live_tokens": ["CS2_Y"],
                "esports_events": [esp_ev],
                "equity_pool": eq_pool,
                "crypto_pool": crp_pool,
            }
            books = {
                "CS2_Y": bsa.L2BookSnapshot("CS2_Y", [(0.40, 50.0)], [(0.42, 50.0)], now_ts),
                "CS2_N": bsa.L2BookSnapshot("CS2_N", [(0.58, 50.0)], [(0.60, 50.0)], now_ts),
                "ETH_Y": bsa.L2BookSnapshot("ETH_Y", [(0.45, 50.0)], [(0.47, 50.0)], now_ts),
                "ETH_N": bsa.L2BookSnapshot("ETH_N", [(0.53, 50.0)], [(0.55, 50.0)], now_ts),
            }
            emitted = []
            arena._emit_live_graduated_signal = lambda *a, **kw: emitted.append((a, kw))
            with mock.patch.object(bsa.time, "time", return_value=now_ts):
                out = arena.run_live_fast_refresh(books_override=books)
            self.assertFalse(out.get("skipped"), out)
            bt = arena._live_fair_probs_by_track
            self.assertIn("T8A_KALSHI_EXTENDED_ESPORTS_ORACLE", bt.get("M_CS2", {}))
            self.assertAlmostEqual(bt["M_CS2"]["T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"]["p_yes"], 0.64, places=3)
            self.assertNotIn("M_CS2_UNHELD", bt)
            self.assertIn("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV", bt.get("M_TSLA", {}))
            self.assertIn("T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS", bt.get("M_ETH", {}))
            self.assertNotIn("T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS", bt.get("M_DISP", {}))
            # Zero shadow entries or live signals emitted for unpromoted tracks
            for tid_u in (
                "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
                "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
                "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
            ):
                tr = (arena.state.get("tracks") or {}).get(tid_u) or {}
                self.assertEqual(len(tr.get("open_positions") or {}), 0, tid_u)
                self.assertEqual(len(tr.get("resting_quotes") or {}), 0, tid_u)
            unprom_emitted = [e for e in emitted if e[0] and e[0][0] in {
                "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
                "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
                "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
            }]
            self.assertEqual(unprom_emitted, [])

            # Unseeded (`cache_ts == 0.0`) caches trigger ZERO external HTTP calls even with open live positions
            arena._kalshi_wave7_cache = (0.0, {})
            arena._mv_opt_cache = (0.0, {})
            arena._yahoo_vol_idx_cache = (0.0, {})
            arena._equity_vol_cache = (0.0, {})
            with (
                mock.patch.object(bsa.time, "time", return_value=now_ts + 500.0),
                mock.patch.object(bsa, "fetch_kalshi_wave7_oracle_snapshot", side_effect=AssertionError("HTTP")),
                mock.patch.object(bsa, "fetch_multi_venue_crypto_options_snapshot", side_effect=AssertionError("HTTP")),
                mock.patch.object(bsa, "fetch_yahoo_macro_vol_indices", side_effect=AssertionError("HTTP")),
                mock.patch.object(bsa, "fetch_yahoo_equity_commodity_vol_snapshot", side_effect=AssertionError("HTTP")),
                mock.patch.object(bsa, "fetch_kalshi_t5b_macro_and_ext_sports", return_value={}),
            ):
                arena._deribit_cache = (now_ts + 495.0, {})
                arena._kalshi_cache = (now_ts + 495.0, {"weather": [], "price": [], "sports": [], "esports": []})
                arena._kalshi_t5b_cache = (now_ts + 495.0, {"macro": [], "ext_sports": [], "ext_spreads": [], "ext_totals": [], "props": []})
                arena.run_live_fast_refresh(books_override=books)

    def test_06_manifest_lf_ledger_parity_and_permission_gate(self) -> None:
        self.assertIn(TEST_REL, deploy_mod.DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)
        touched = [
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl102_profit_accelerator_kelly_breaker_runner_and_canaries.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in touched:
            self.assertNotIn(b"\r\n", (REPO_ROOT / rel).read_bytes(), f"CRLF found in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, vio = PermissionGate(cfg).inspect_candidate_diff(touched, "")
        self.assertTrue(ok, f"PermissionGate rejected: {vio}")


if __name__ == "__main__":
    unittest.main()
