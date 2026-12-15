#!/usr/bin/env python3
"""
Turbo 2-5%/Day Live Profit-Maximization Adversarial & Integration Test Suite:
  1. `evaluate_early_tp_trigger` pure math (NEAR_PAR_LOCK, CONVEX_ROI_LOCK, FAIR_OVERSHOOT_LOCK,
     strict post-only non-crossing sell_px >= live_bid + tick_size and <= 0.99, low-gain rejection).
  2. Phase 1.5 0%-Fee Passive Maker Early Profit-Taking & Cash Recycling end-to-end:
     - Posting resting TP SELL order + `active_positions[sid]["exit_order_id"]` orphan-sweeper protection.
     - Full TP fill closing position, crediting proceeds to bankroll, freeing slot, logging win.
     - Stale/drifted TP cancel with proportional partial-fill reconciliation (`PAAAccountant` parity).
     - Settlement Phase 1 pre-cancel + race-fill accounting before redemption.
  3. Turbo Live Risk Envelope & Correlated Scenario Wall:
     - `T4B` + `T4C` + `T5G` across 3 distinct `event_id`s hard-capped <= `$12.00` (`CRYPTO_BETA:DOWN`),
       while uncorrelated sports/esports/macro/weather/behavioral slots deploy concurrently.
     - `barbell_crypto_convex_max_tte_days = 3.5` blocks >3.5d crypto trades while allowing <=3.5d.
     - Per-track fast-fail auto-pause trips cleanly at -$15.00 DD or 4 consecutive losses.
  4. `T2B` Exact-Line Full-Game Spreads & Totals + 45s Cadence (`scripts/barbell_shadow_arena.py`):
     - `parse_espn_devigged_spread_and_total` (NBA home fav, NHL away fav, O/U totals, fail-closed vig/asymmetry).
     - `resolve_t2b_spread_or_total_sharp_prob` (exact match, sign-flip rejection, integer push-line rejection,
       half/quarter/team-total rejection, reversed Under/Over rejection, line mismatch rejection).
     - Arena `run_cycle_with_data` emits `BB_T2B` signals on spreads/totals (`// 45` bucket), blocks `S1`/`T4F`/`T4E`
       from trading spreads/totals, and preserves `cand["execution_mode"]` (`POST_ONLY_MAKER` + `quote_ttl_sec`).
  5. Production Disk Config, `PermissionGate`, and Systemd Unit Contract Verification.
"""

from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.execution_control_plane import collect_all_tracked_order_ids
from src.polymarket_research.graduated_tournament_live_executor import (
    _evaluate_track_fast_fail_auto_pause,
    compute_signal_velocity_score,
    evaluate_early_tp_trigger,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)


def _mk_turbo_harv(*, now_ts: float, bankroll: float = 200.0, rb_override: dict | None = None):
    disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
    disk_cfg["riskless_boxes"]["single_leg_post_clinch_only_mode"] = False
    disk_cfg["riskless_boxes"]["enable_barbell_graduated_live"] = True
    disk_cfg["riskless_boxes"]["enable_barbell_t5b_sports_live"] = True  # legacy fixture uses sports T5B mocks
    disk_cfg["riskless_boxes"]["graduated_enable_partial_tp_runner"] = False  # legacy fixture tests full TP exit
    disk_cfg["riskless_boxes"]["barbell_enforce_maker_only_bucket2"] = False  # legacy fixture tests taker/maker routing
    disk_cfg["riskless_boxes"]["barbell_disable_mtm_stop_loss_short_tte_hours"] = 0.0  # isolate legacy fixture
    disk_cfg["riskless_boxes"]["graduated_early_tp_min_roi"] = 0.20  # isolate legacy early TP tests
    disk_cfg["riskless_boxes"]["graduated_early_tp_min_gain_px"] = 0.04
    disk_cfg["riskless_boxes"]["graduated_kelly_mult"] = 0.65
    disk_cfg["riskless_boxes"]["wave2_deferred_barbell_tracks"] = []  # isolate legacy fixture from live PCL-119/153 pause
    for _lt in (
        *bsa.PROMOTED_LIVE_BARBELL_TRACKS,
        "T2B_SPORTS_SHARP_ANCHOR",
        "T4G_ESPORTS_BO3_MATH_RV",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    ):
        if _lt not in disk_cfg["riskless_boxes"]["barbell_graduated_tracks"]:
            disk_cfg["riskless_boxes"]["barbell_graduated_tracks"].append(_lt)
        if _lt not in disk_cfg["riskless_boxes"]["graduated_wave1_allowed_barbell_tracks"]:
            disk_cfg["riskless_boxes"]["graduated_wave1_allowed_barbell_tracks"].append(_lt)
    if rb_override:
        disk_cfg["riskless_boxes"].update(rb_override)
    merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)

    class _StubEx:
        def __init__(self) -> None:
            self.dry_run = True
            self.snipes: list = []
            self.maker_posts: list = []
            self.exit_posts: list = []
            self.canceled: list = []
            self.order_statuses: dict = {}
            self.fill_summaries: dict = {}
            self.cancel_results: dict = {}
            self.order_versions: dict = {}
            self.cached_fees: dict = {}

        def execute_snipe_order(self, **kw):
            self.snipes.append(kw)
            px = float(kw["target_price"])
            nu = float(kw["notional_usd"])
            return types.SimpleNamespace(success=True, size=nu / px, price=px, notional_usd=nu, fee_usd=0.0)

        def post_maker_entry_order(self, **kw):
            self.maker_posts.append(kw)
            oid = f"OID_E_{len(self.maker_posts)}"
            self.order_statuses[oid] = {"status": "LIVE", "matched": 0.0}
            return {"success": True, "orderID": oid, "price": kw.get("price"), "shares": round(kw.get("notional_usd", 5.0) / kw.get("price", 0.5), 4)}

        def post_maker_exit_order(self, **kw):
            self.exit_posts.append(kw)
            oid = f"OID_TP_{len(self.exit_posts)}"
            self.order_statuses[oid] = {"status": "LIVE", "matched": 0.0}
            return {"success": True, "orderID": oid, "price": kw.get("price"), "size": kw.get("size")}

        def get_order_status(self, oid):
            return dict(self.order_statuses.get(oid, {"status": "LIVE", "matched": 0.0}))

        def get_order_fill_summary(self, oid):
            return dict(self.fill_summaries.get(oid, {}))

        def cancel_order(self, oid):
            self.canceled.append(oid)
            return dict(self.cancel_results.get(oid, {"is_canceled": True, "matched": 0.0}))

        def get_token_order_version(self, tok):
            return int(self.order_versions.get(tok, 2))

        def set_token_order_version(self, tok, ver, verified=False):
            self.order_versions[tok] = int(ver)
            return int(ver)

        def peek_cached_fee_params(self, cid, tok):
            return self.cached_fees.get((cid, tok))

        def get_market_fee_params(self, cid, tok):
            return self.cached_fees.get((cid, tok)) or {"fee_rate": 0.0, "fee_exponent": 1.0, "maker_fee_rate": 0.0}

        def get_best_prices(self, tok):
            return (0.50, 0.52)

    ex = _StubEx()
    harv = types.SimpleNamespace(
        dry_run=True,
        executor=ex,
        holistic_config=merged,
        _riskless_boxes_cfg=dict(merged["riskless_boxes"]),
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        total_account_equity=bankroll,
        risk_halt=False,
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        closed_positions_history=[],
        _grad_tourn_open_positions={},
        _grad_tourn_resting_quotes={},
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_last_state_save_ts=now_ts,
        _ws_books={},
        _books_by_token={},
        _save_state=lambda: None,
    )
    return harv, ex


class TestTurboEarlyProfitTakingAndConfig(unittest.TestCase):
    def test_01_evaluate_early_tp_trigger_rules_and_post_only_safety(self) -> None:
        # 1. Near-par lock (>= $0.92 bid & >= 3c gain) -> strict post-only sell >= bid + tick
        hit_np = evaluate_early_tp_trigger(
            entry_px=0.86, live_bid=0.93, live_ask=0.95, p_side_model=0.94, tick_size=0.01
        )
        self.assertIsNotNone(hit_np)
        sell_np, rsn_np = hit_np
        self.assertEqual(rsn_np, "NEAR_PAR_LOCK")
        self.assertGreaterEqual(sell_np, 0.94)
        self.assertLessEqual(sell_np, 0.99)

        # 2. Convex +40% ROI lock (>= 8c gain)
        hit_roi = evaluate_early_tp_trigger(
            entry_px=0.25, live_bid=0.38, live_ask=0.40, p_side_model=0.45, tick_size=0.01
        )
        self.assertIsNotNone(hit_roi)
        sell_roi, rsn_roi = hit_roi
        self.assertEqual(rsn_roi, "CONVEX_ROI_LOCK")
        self.assertAlmostEqual(sell_roi, 0.39, places=3)

        # 3. Fair-value overshoot lock (bid >= p_model + 2c and >= 5c gain)
        hit_fv = evaluate_early_tp_trigger(
            entry_px=0.52, live_bid=0.61, live_ask=0.63, p_side_model=0.58, tick_size=0.01
        )
        self.assertIsNotNone(hit_fv)
        sell_fv, rsn_fv = hit_fv
        self.assertEqual(rsn_fv, "FAIR_OVERSHOOT_LOCK")
        self.assertAlmostEqual(sell_fv, 0.62, places=3)

        # 4. Rejections: gain too small (< 8c on ROI or < 5c on fair overshoot or < 3c on near-par)
        self.assertIsNone(evaluate_early_tp_trigger(entry_px=0.10, live_bid=0.15, live_ask=0.16, p_side_model=0.30))
        self.assertIsNone(evaluate_early_tp_trigger(entry_px=0.55, live_bid=0.58, live_ask=0.59, p_side_model=0.56))
        self.assertIsNone(evaluate_early_tp_trigger(entry_px=0.91, live_bid=0.93, live_ask=0.94, p_side_model=0.96))
        # Rejects invalid/empty bid
        self.assertIsNone(evaluate_early_tp_trigger(entry_px=0.40, live_bid=0.0, live_ask=0.50, p_side_model=0.60))

    def test_02_phase15_early_tp_post_orphan_protection_and_full_fill(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_turbo_harv(now_ts=now_f, bankroll=180.0)
        harv._grad_tourn_open_positions["M_TP1"] = {
            "slot_id": "GTRN_M_TP1_1",
            "market_id": "M_TP1",
            "condition_id": "CID_TP1",
            "event_id": "EV_TP1",
            "factor_key": "SPORT:NBA_1",
            "question": "Spread: Celtics (-3.5)",
            "source": "BARBELL",
            "track_id": "T2B_SPORTS_SHARP_ANCHOR",
            "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
            "side": "YES",
            "token_id": "TOK_TP1",
            "neg_risk": False,
            "shares": 25.0,
            "entry_px": 0.40,
            "cost_usd": 10.0,
            "p_side_model": 0.54,
            "entry_ts": now_f - 300.0,
            "end_ts": now_f + 3600.0 * 4.0,
        }
        # Bid jumped to 0.58 (+45% ROI, +18c gain, > p_model + 2c) -> posts 0%-fee passive maker TP SELL @ 0.59!
        harv._grad_tourn_open_positions["M_TP1"]["_override_tp_book"] = {
            "bids": [{"price": "0.58", "size": "100"}],
            "asks": [{"price": "0.60", "size": "100"}],
            "_ws_ts": now_f,
        }
        res1 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[])
        self.assertEqual([a["action"] for a in res1["actions"]], ["EARLY_TP_MAKER_POSTED"])
        self.assertEqual(len(ex.exit_posts), 1)
        self.assertEqual(ex.exit_posts[0]["side"], "SELL")
        self.assertAlmostEqual(ex.exit_posts[0]["price"], 0.59, places=3)
        self.assertAlmostEqual(ex.exit_posts[0]["size"], 25.0, places=3)

        # Verify orphan-sweeper protection: exit_order_id MUST appear in collect_all_tracked_order_ids!
        tp_oid = "OID_TP_1"
        tracked = collect_all_tracked_order_ids(harv)
        self.assertIn(tp_oid, tracked)
        self.assertEqual(harv.active_positions["GTRN_M_TP1_1"]["exit_order_id"], tp_oid)

        # Next cycle: maker SELL fills completely @ 0.59 -> bankroll +$14.75, +$4.75 realized profit, slot freed!
        ex.order_statuses[tp_oid] = {"status": "MATCHED", "matched": 25.0}
        ex.fill_summaries[tp_oid] = {"matched_shares": 25.0, "avg_fill_price": 0.59, "total_fee_usd": 0.0}
        res2 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 30.0, signals_override=[])
        self.assertEqual([a["action"] for a in res2["actions"]], ["EARLY_TP_MAKER_FILLED"])
        self.assertEqual(res2["open_positions"], 0)
        self.assertAlmostEqual(harv.live_bankroll, 180.0 + 25.0 * 0.59, places=2)
        self.assertEqual(len(harv.closed_positions), 1)
        self.assertTrue(harv.closed_positions[0]["won"])
        self.assertAlmostEqual(harv.closed_positions[0]["net_pnl_usd"], 4.75, places=2)

    def test_03_phase15_partial_fill_drift_cancel_and_settlement_race_cancel(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_turbo_harv(now_ts=now_f, bankroll=150.0)
        harv._grad_tourn_open_positions["M_PART"] = {
            "slot_id": "GTRN_M_PART_1",
            "market_id": "M_PART",
            "condition_id": "CID_PART",
            "event_id": "EV_PART",
            "factor_key": "DER_SKEW:BTC",
            "question": "Will BTC be above $95,000?",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_IV",
            "side": "YES",
            "token_id": "TOK_PART",
            "neg_risk": False,
            "shares": 20.0,
            "entry_px": 0.40,
            "cost_usd": 8.0,
            "p_side_model": 0.55,
            "entry_ts": now_f - 400.0,
            "end_ts": now_f + 3600.0 * 6.0,
            "exit_order_id": "OID_TP_PART",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.60,
            "tp_trigger_bid": 0.59,
            "tp_posted_ts": now_f - 100.0,
            "_override_tp_book": {
                "bids": [{"price": "0.54", "size": "100"}],
                "asks": [{"price": "0.56", "size": "100"}],
                "_ws_ts": now_f,
            },
        }
        # Bid retraced 5c (0.59 -> 0.54) -> triggers cancel; 8 of 20 shares filled before cancel!
        ex.order_statuses["OID_TP_PART"] = {"status": "LIVE", "matched": 8.0}
        ex.cancel_results["OID_TP_PART"] = {"is_canceled": True, "matched": 8.0}
        ex.fill_summaries["OID_TP_PART"] = {"matched_shares": 8.0, "avg_fill_price": 0.60, "total_fee_usd": 0.0}

        res_c = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[])
        self.assertIn("EARLY_TP_MAKER_PARTIAL", [a["action"] for a in res_c["actions"]])
        self.assertIn("OID_TP_PART", ex.canceled)
        # Bankroll credited for 8 shares @ 0.60 (+$4.80); remaining position has exactly 12.0 shares & $4.80 cost basis!
        self.assertAlmostEqual(harv.live_bankroll, 150.0 + 4.80, places=2)
        rem_pos = harv._grad_tourn_open_positions["M_PART"]
        self.assertAlmostEqual(rem_pos["shares"], 12.0, places=3)
        self.assertAlmostEqual(rem_pos["cost_usd"], 4.80, places=2)
        self.assertNotIn("exit_order_id", rem_pos)

        # Now attach another TP order and test Phase 1 settlement pre-cancel before redemption
        rem_pos["exit_order_id"] = "OID_TP_RACE"
        rem_pos["exit_order_status"] = "RESTING_TP_MAKER"
        rem_pos["target_exit_price"] = 0.96
        ex.cancel_results["OID_TP_RACE"] = {"is_canceled": True, "matched": 2.0}
        ex.fill_summaries["OID_TP_RACE"] = {"matched_shares": 2.0, "avg_fill_price": 0.96, "total_fee_usd": 0.0}
        res_s = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f + 3600.0 * 7.0,
            signals_override=[],
            meta_fetcher=lambda _mid: {"closed": True, "outcomes": '["Yes", "No"]', "outcomePrices": '["1.0", "0.0"]'},
        )
        self.assertIn("OID_TP_RACE", ex.canceled)
        self.assertEqual([a["action"] for a in res_s["actions"]], ["SETTLED_WIN"])
        self.assertEqual(res_s["open_positions"], 0)
        # 2 race-filled @ $0.96 ($1.92) + 10 remaining redeemed @ $1.00 ($10.00) = +$11.92
        self.assertAlmostEqual(harv.live_bankroll, 154.80 + 1.92 + 10.00, places=2)

    def test_04_turbo_scenario_wall_12usd_crypto_cap_3_5d_tte_and_uncorrelated_scale(self) -> None:
        now_f = 1_800_000_000.0
        harv, _ = _mk_turbo_harv(
            now_ts=now_f,
            bankroll=200.0,
            rb_override={
                "barbell_graduated_tracks": [
                    "T2B_SPORTS_SHARP_ANCHOR", "T4G_ESPORTS_BO3_MATH_RV",
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "T4B_STRIKE_LADDER_CONVEXITY_RV",
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW", "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                ],
                "graduated_wave1_allowed_barbell_tracks": [
                    "T2B_SPORTS_SHARP_ANCHOR", "T4G_ESPORTS_BO3_MATH_RV",
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "T4B_STRIKE_LADDER_CONVEXITY_RV",
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW", "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                ],
                "barbell_canary_max_nav_pct": 0.06,
                "barbell_crypto_convex_max_tte_days": 3.5,
                "barbell_t5_max_tte_days": 7.5,
                "non_r0_max_per_factor_direction_usd": 12.0,
                "non_r0_max_per_factor_direction_nav_pct": 0.065,
            },
        )
        good_bk = {"bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.50", "size": "200"}], "_ws_ts": now_f}

        # 1. Crypto TTE > 3.5d rejected for T4B/T4C/T5G under Turbo `barbell_crypto_convex_max_tte_days = 3.5`
        res_tte = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f,
            signals_override=[
                {
                    "source": "BARBELL", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "signal_id": "sig_4c_long", "emitted_ts": now_f,
                    "market_id": "M_4C_LONG", "condition_id": "C_4C_L", "event_id": "EV_4C_L",
                    "question": "Will BTC be above $105,000 on Dec 12?", "side": "NO",
                    "token_id": "TOK_4C_L", "p_side_model": 0.65, "execution_mode": "TAKER",
                    "end_ts": now_f + 5.0 * 86400.0, "suggested_notional_usd": 10.0, "_override_book": good_bk,
                }
            ],
        )
        self.assertEqual(res_tte["open_positions"], 0)

        # 2. T4B + T4C + T5G on 3 distinct event_ids in CRYPTO_BETA:DOWN -> capped <= $12.00 total,
        #    while uncorrelated T2B + T4G + T5B slots all fill concurrently!
        sigs = [
            {
                "source": "BARBELL", "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "signal_id": "sig_4b_1", "emitted_ts": now_f,
                "market_id": "M_4B_1", "condition_id": "C_4B_1", "event_id": "EV_4B_1",
                "question": "Will BTC be above $102,000 on Dec 8?", "side": "NO",
                "token_id": "TOK_4B_1", "p_side_model": 0.65, "execution_mode": "TAKER",
                "end_ts": now_f + 2.0 * 86400.0, "suggested_notional_usd": 10.0, "_override_book": good_bk,
            },
            {
                "source": "BARBELL", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "signal_id": "sig_4c_2", "emitted_ts": now_f,
                "market_id": "M_4C_2", "condition_id": "C_4C_2", "event_id": "EV_4C_2",
                "question": "Will ETH be above $3,900 on Dec 8?", "side": "NO",
                "token_id": "TOK_4C_2", "p_side_model": 0.65, "execution_mode": "TAKER",
                "end_ts": now_f + 2.5 * 86400.0, "suggested_notional_usd": 10.0, "_override_book": good_bk,
            },
            {
                "source": "BARBELL", "track_id": "T2B_SPORTS_SHARP_ANCHOR",
                "signal_id": "sig_2b_1", "emitted_ts": now_f,
                "market_id": "M_2B_1", "condition_id": "C_2B_1", "event_id": "EV_NBA_1",
                "factor_key": "SPORT:NBA_1", "question": "Spread: Celtics (-3.5)", "side": "YES",
                "token_id": "TOK_2B_1", "p_side_model": 0.64, "execution_mode": "PREGAME_HOLD_TAKER",
                "game_start_ts": now_f + 3600.0, "end_ts": now_f + 8 * 3600.0,
                "suggested_notional_usd": 10.0, "_override_book": good_bk,
            },
            {
                "source": "BARBELL", "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "signal_id": "sig_4g_1", "emitted_ts": now_f,
                "market_id": "M_4G_1", "condition_id": "C_4G_1", "event_id": "EV_CS2_1",
                "factor_key": "ESP:CS2_1", "question": "Map Handicap: Vitality (-1.5) vs G2 (+1.5)", "side": "YES",
                "token_id": "TOK_4G_1", "p_side_model": 0.65, "execution_mode": "TAKER",
                "game_start_ts": now_f + 3600.0, "end_ts": now_f + 6 * 3600.0,
                "suggested_notional_usd": 10.0, "_override_book": good_bk,
            },
            {
                "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "signal_id": "sig_5b_1", "emitted_ts": now_f,
                "market_id": "M_5B_1", "condition_id": "C_5B_1", "event_id": "EV_CPI_1",
                "factor_key": "MACRO:CPI", "question": "Will US CPI YoY exceed 2.8%?", "side": "YES",
                "token_id": "TOK_5B_1", "p_side_model": 0.65, "execution_mode": "TAKER",
                "end_ts": now_f + 5.0 * 86400.0, "suggested_notional_usd": 10.0, "_override_book": good_bk,
            },
        ]
        res_mix = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=sigs)
        crypto_open = [
            p for p in harv._grad_tourn_open_positions.values()
            if p["track_id"] in ("T4B_STRIKE_LADDER_CONVEXITY_RV", "T4C_MIDRANGE_DERIBIT_IV_SKEW")
        ]
        self.assertEqual(len(crypto_open), 1)
        self.assertLessEqual(sum(p["cost_usd"] for p in crypto_open), 12.01)
        # All 3 uncorrelated tracks opened alongside the single crypto position (4 total open)!
        self.assertEqual(res_mix["open_positions"], 4)
        self.assertIn("M_2B_1", harv._grad_tourn_open_positions)
        self.assertIn("M_4G_1", harv._grad_tourn_open_positions)
        self.assertIn("M_5B_1", harv._grad_tourn_open_positions)

        # 3. Turbo per-track fast-fail auto-pause (-$8.00 DD or 3 consecutive losses per PCL-119)
        harv.closed_positions = [
            {"trade_id": f"l{i}", "sleeve": "BARBELL_T4C_DERIBIT_IV", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "entry_ts": now_f - 100.0 + i, "exit_ts": now_f - 50.0 + i, "net_pnl_usd": -1.5, "won": False}
            for i in range(3)
        ]
        pause_rec = _evaluate_track_fast_fail_auto_pause(
            harv,
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "BARBELL_T4C_DERIBIT_IV",
            harv.holistic_config["riskless_boxes"],
            now_ts=now_f,
        )
        self.assertIsNotNone(pause_rec)
        self.assertIn("CONSECUTIVE_LOSSES", pause_rec["reason"])

    def test_05_t2b_espn_spreads_totals_parser_matcher_and_45s_arena_emission(self) -> None:
        # 1. ESPN spread & total de-vigging (NBA home fav & NHL away fav)
        o_nba = {
            "spread": -3.5, "overUnder": 222.5,
            "pointSpread": {
                "home": {"close": {"line": "-3.5", "odds": "-116"}},
                "away": {"close": {"line": "+3.5", "odds": "-104"}},
            },
            "total": {
                "over": {"close": {"line": "o222.5", "odds": "-113"}},
                "under": {"close": {"line": "u222.5", "odds": "-107"}},
            },
        }
        parsed_nba = bsa.parse_espn_devigged_spread_and_total(o_nba)
        self.assertEqual(parsed_nba["home_spread_line"], -3.5)
        self.assertEqual(parsed_nba["away_spread_line"], 3.5)
        self.assertAlmostEqual(parsed_nba["p_home_spread"] + parsed_nba["p_away_spread"], 1.0, places=5)
        self.assertGreater(parsed_nba["p_home_spread"], 0.51)
        self.assertEqual(parsed_nba["ou_line"], 222.5)
        self.assertGreater(parsed_nba["p_over"], 0.505)

        o_nhl = {
            "spread": 1.5, "overUnder": 6.5,
            "pointSpread": {
                "home": {"close": {"line": "+1.5", "odds": "+124"}},
                "away": {"close": {"line": "-1.5", "odds": "-148"}},
            },
            "total": {
                "over": {"close": {"line": "o6.5", "odds": "+102"}},
                "under": {"close": {"line": "u6.5", "odds": "-122"}},
            },
        }
        parsed_nhl = bsa.parse_espn_devigged_spread_and_total(o_nhl)
        self.assertEqual(parsed_nhl["home_spread_line"], 1.5)
        self.assertEqual(parsed_nhl["away_spread_line"], -1.5)
        self.assertGreater(parsed_nhl["p_away_spread"], 0.56)

        # Fail-closed on asymmetric lines or bad overround
        bad_vig = bsa.parse_espn_devigged_spread_and_total({
            "pointSpread": {
                "home": {"close": {"line": "-3.5", "odds": "-200"}},
                "away": {"close": {"line": "+3.5", "odds": "-200"}},
            },
            "total": {
                "over": {"close": {"line": "o222.5", "odds": "-110"}},
                "under": {"close": {"line": "u223.5", "odds": "-110"}},
            },
        })
        self.assertIsNone(bad_vig["p_home_spread"])
        self.assertIsNone(bad_vig["p_over"])

        # 2. Fail-closed Gamma spreads & totals matching
        now_f = 1_800_000_000.0
        g_nhl = {
            "league": "NHL", "event_id": "NHL_999", "game_state": "PREGAME",
            "start_ts": now_f + 3600.0,
            "home_name": "Vancouver Canucks", "home_short": "Canucks",
            "away_name": "Dallas Stars", "away_short": "Stars",
            "home_aliases": ["Canucks", "Vancouver Canucks", "Vancouver"],
            "away_aliases": ["Stars", "Dallas Stars", "Dallas"],
            "three_way": False, "p_home": 0.42, "p_away": 0.58, "p_draw": None,
            **parsed_nhl,
        }
        m_spread_ok = {
            "id": "M_SP_OK", "conditionId": "C_SP_OK", "sportsMarketType": "spreads",
            "question": "Spread: Stars (-1.5)", "line": -1.5,
            "outcomes": '["Stars", "Canucks"]', "clobTokenIds": '["TY_SP", "TN_SP"]',
            "volumeNum": 45000.0, "feesEnabled": True, "feeType": "sports",
            "endDate": datetime.fromtimestamp(now_f + 6 * 3600.0, tz=timezone.utc).isoformat(),
            "gameStartTime": datetime.fromtimestamp(now_f + 3600.0, tz=timezone.utc).isoformat(),
        }
        r_sp = bsa.resolve_t2b_spread_or_total_sharp_prob(m_spread_ok, g_nhl)
        self.assertIsNotNone(r_sp)
        self.assertAlmostEqual(r_sp[0], parsed_nhl["p_away_spread"], places=5)

        m_tot_ok = {
            "id": "M_TOT_OK", "conditionId": "C_TOT_OK", "sportsMarketType": "totals",
            "question": "Stars vs. Canucks: O/U 6.5", "line": 6.5,
            "outcomes": '["Over", "Under"]', "clobTokenIds": '["TY_TOT", "TN_TOT"]',
            "volumeNum": 35000.0, "feesEnabled": True, "feeType": "sports",
            "endDate": datetime.fromtimestamp(now_f + 6 * 3600.0, tz=timezone.utc).isoformat(),
            "gameStartTime": datetime.fromtimestamp(now_f + 3600.0, tz=timezone.utc).isoformat(),
        }
        r_tot = bsa.resolve_t2b_spread_or_total_sharp_prob(m_tot_ok, g_nhl)
        self.assertIsNotNone(r_tot)
        self.assertAlmostEqual(r_tot[0], parsed_nhl["p_over"], places=5)

        # Rejections: sign-flip, wrong line, integer push line, 1st period, reversed Under/Over, outcomes[0] mismatch
        self.assertIsNone(bsa.resolve_t2b_spread_or_total_sharp_prob({**m_spread_ok, "question": "Spread: Stars (+1.5)", "line": 1.5}, g_nhl))
        self.assertIsNone(bsa.resolve_t2b_spread_or_total_sharp_prob({**m_spread_ok, "question": "Spread: Stars (-2.5)", "line": -2.5}, g_nhl))
        self.assertIsNone(bsa.resolve_t2b_spread_or_total_sharp_prob({**m_spread_ok, "question": "Spread: Stars (-2.0)", "line": -2.0}, {**g_nhl, "away_spread_line": -2.0}))
        self.assertIsNone(bsa.resolve_t2b_spread_or_total_sharp_prob({**m_spread_ok, "question": "1st Period Spread: Stars (-1.5)"}, g_nhl))
        self.assertIsNone(bsa.resolve_t2b_spread_or_total_sharp_prob({**m_spread_ok, "outcomes": '["Canucks", "Stars"]'}, g_nhl))
        self.assertIsNone(bsa.resolve_t2b_spread_or_total_sharp_prob({**m_tot_ok, "outcomes": '["Under", "Over"]'}, g_nhl))
        self.assertIsNone(bsa.resolve_t2b_spread_or_total_sharp_prob({**m_tot_ok, "question": "Stars vs. Canucks: O/U 6.0", "line": 6.0}, {**g_nhl, "ou_line": 6.0}))

        # 3. End-to-end arena cycle emits T2B signals for BOTH spreads and totals (`// 45` bucket),
        #    while T4E does NOT open on spreads/totals, and _emit_generic_barbell_live_signal keeps POST_ONLY_MAKER!
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            ev_sp = {"id": "GAMMA_NHL_999", "title": "Stars vs. Canucks", "markets": [m_spread_ok, m_tot_ok]}
            bks = {
                "TY_SP": L2BookSnapshot(token_id="TY_SP", bids=[(0.51, 500.0)], asks=[(0.52, 500.0)], ts=now_f),
                "TN_SP": L2BookSnapshot(token_id="TN_SP", bids=[(0.48, 500.0)], asks=[(0.49, 500.0)], ts=now_f),
                "TY_TOT": L2BookSnapshot(token_id="TY_TOT", bids=[(0.40, 500.0)], asks=[(0.41, 500.0)], ts=now_f),
                "TN_TOT": L2BookSnapshot(token_id="TN_TOT", bids=[(0.59, 500.0)], asks=[(0.60, 500.0)], ts=now_f),
            }
            arena.run_cycle_with_data(
                now_ts=now_f, top_events=[], newest_markets=[], disputed_markets=[],
                books=bks, deribit_snap={}, espn_games=[g_nhl], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={}, sports_events=[ev_sp],
                espn_fetched_ts=now_f - 5.0,
            )
            sig_p = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_p.exists())
            sigs = [json.loads(ln) for ln in sig_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            mids = {s["market_id"] for s in sigs}
            self.assertIn("M_SP_OK", mids)
            self.assertIn("M_TOT_OK", mids)
            self.assertTrue(all(s["signal_id"].endswith(f"_{int(now_f // 45)}") for s in sigs))
            self.assertEqual(arena.state["tracks"]["T4E_SPORTS_HEAVY_FAV_MAKER"]["resting_quotes"], {})

            # Verify _emit_generic_barbell_live_signal preserves POST_ONLY_MAKER from cand["execution_mode"]
            arena._emit_generic_barbell_live_signal(
                "T3E_LIVE_METAR_WEATHER_LOCK",
                sig_prefix="BB_T3E",
                cand={"side": "NO", "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.93, "p_model": 0.99, "edge_bps": 600.0, "notional_usd": 10.0},
                m={"id": "M_WX_1", "conditionId": "C_WX_1", "question": "Temp > 70F?", "endDate": datetime.fromtimestamp(now_f + 7200.0, tz=timezone.utc).isoformat()},
                eid="EV_WX_1",
                tok="TOK_WX_N",
                category="weather",
                now_ts=now_f,
            )
            sigs2 = [json.loads(ln) for ln in sig_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            t3e_sig = next(s for s in sigs2 if s["track_id"] == "T3E_LIVE_METAR_WEATHER_LOCK")
            self.assertEqual(t3e_sig["execution_mode"], "POST_ONLY_MAKER")
            self.assertEqual(t3e_sig["quote_ttl_sec"], 900.0)
            self.assertEqual(t3e_sig["order_version"], 2)
            self.assertEqual(t3e_sig["ttl_sec"], 150.0)

    def test_06_live_disk_config_permission_gate_and_systemd_45s_contract(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok_env, vio = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected Turbo live config: {vio}")

        rb = disk_cfg["riskless_boxes"]
        self.assertTrue(disk_cfg["directional"]["riskless_only_mode"])
        self.assertFalse(rb["enable_domain_b_rebate_maker_live"])
        self.assertFalse(rb["enable_s2_twap_lock_live"])
        self.assertFalse(rb["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertFalse(rb["v8_lp_2a_allow_managed_loss_quoter"])
        paused = set(rb.get("paused_riskless_sleeves") or [])
        for toxic in (
            "B2_BARRIER_NO_LOCK", "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "S2_EXACT_TWAP_LOCK",
        ):
            self.assertIn(toxic, paused)
        for d1_paused in ("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX"):
            self.assertIn(d1_paused, paused)
        self.assertTrue(bool(rb["d1_reject_sequential_fok_live"]))

        svc = (REPO_ROOT / "systemd" / "polymarket-barbell-shadow-arena.service").read_text(encoding="utf-8")
        self.assertIn("--interval-sec 45", svc)
        self.assertIn("CPUQuota=38%", svc)
        self.assertIn("MemorySwapMax=0", svc)

    def test_07_live_forensic_6_fixes_kmkr_headroom_ttl_v2_dedup_orphan(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            compute_pretrade_scenario_wall_headroom_usd,
            resolve_non_r0_macro_factor_direction,
        )

        # 1. Fix KMKR -> WEATHER:KMKR collision: independent T5B NFL games get distinct SPORTS:NFL:<ev> buckets,
        #    while real airport KLGA still maps to WEATHER:KLGA!
        mf1, md1 = resolve_non_r0_macro_factor_direction({
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "factor_key": "KMKR:KXNFLGAME:NFL_401873106",
            "event_id": "1440903",
            "side": "YES",
            "question": "Panthers vs. Vikings",
            "game_start_ts": 1_800_050_000.0,
        })
        mf2, md2 = resolve_non_r0_macro_factor_direction({
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "factor_key": "KMKR:KXNFLGAME:NFL_401873104",
            "event_id": "1440901",
            "side": "YES",
            "question": "Eagles vs. Cardinals",
            "game_start_ts": 1_800_050_000.0,
        })
        self.assertEqual((mf1, md1), ("SPORTS:NFL:1440903", "YES"))
        self.assertEqual((mf2, md2), ("SPORTS:NFL:1440901", "YES"))
        self.assertNotEqual(mf1, mf2)
        mf_wx, md_wx = resolve_non_r0_macro_factor_direction({
            "track_id": "T3E_LIVE_METAR_WEATHER_LOCK",
            "factor_key": "METAR:KLGA:2026-12-06",
            "side": "NO",
            "question": "Highest temp at KLGA above 50F?",
        })
        self.assertEqual((mf_wx, md_wx), ("WEATHER:KLGA", "NO"))

        # 2. Scenario Wall headroom clamping: $3.06 open in CRYPTO_BETA:DOWN -> $10.01 T4B signal clamps to $8.94!
        #    First verify un-overridden disk config intentionally pauses T4B (M4 Tier-1 risk tightening).
        now_f = 1_800_000_000.0
        good_bk = {"bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.50", "size": "200"}], "_ws_ts": now_f}
        harv_disk, ex_disk = _mk_turbo_harv(now_ts=now_f, bankroll=200.0)
        cand_down_disk = {
            "source": "BARBELL", "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "sig_t4b_disk_paused", "emitted_ts": now_f,
            "market_id": "M_ETH_DISK_PAUSE", "condition_id": "C_ETH_DP", "event_id": "EV_ETH_DP",
            "question": "Will the price of Ethereum be above $1,400 on December 7?", "side": "NO",
            "token_id": "TOK_ETH_DP", "order_version": 2, "p_side_model": 0.65, "execution_mode": "TAKER",
            "end_ts": now_f + 1.5 * 86400.0, "suggested_notional_usd": 10.01, "_override_book": good_bk,
        }
        res_disk_pause = step_v14_graduated_tournament_orchestrator(harv_disk, now_ts=now_f, signals_override=[cand_down_disk])
        self.assertEqual(res_disk_pause["open_positions"], 0)
        self.assertEqual(ex_disk.snipes, [])

        harv, ex = _mk_turbo_harv(
            now_ts=now_f,
            bankroll=200.0,
            rb_override={
                "barbell_graduated_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV"],
                "graduated_wave1_allowed_barbell_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV"],
                "barbell_t4b_maker_only_live": False,
                "barbell_track_nav_pct_overrides": {},
                "barbell_canary_max_nav_pct": 0.06,
                "non_r0_max_per_factor_direction_usd": 12.0,
                "non_r0_max_per_factor_direction_nav_pct": 0.065,
            },
        )
        harv._grad_tourn_open_positions["M_ETH_1"] = {
            "slot_id": "GTRN_M_ETH_1",
            "market_id": "M_ETH_1",
            "event_id": "EV_ETH_1",
            "question": "Will the price of Ethereum be above $1,300 on December 6?",
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
            "side": "NO",
            "token_id": "TOK_ETH_1",
            "shares": 20.0,
            "entry_px": 0.153,
            "cost_usd": 3.06,
            "entry_ts": now_f - 100.0,
            "end_ts": now_f + 3600.0 * 12.0,
        }
        cand_down = {
            "source": "BARBELL", "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "sig_clamp_1", "emitted_ts": now_f,
            "market_id": "M_ETH_2", "condition_id": "C_ETH_2", "event_id": "EV_ETH_2",
            "question": "Will the price of Ethereum be above $1,400 on December 7?", "side": "NO",
            "token_id": "TOK_ETH_2", "order_version": 2, "p_side_model": 0.65, "execution_mode": "TAKER",
            "end_ts": now_f + 1.5 * 86400.0, "suggested_notional_usd": 10.01, "_override_book": good_bk,
        }
        hr = compute_pretrade_scenario_wall_headroom_usd(
            harv, harv.holistic_config["riskless_boxes"], sleeve="BARBELL_T4B_CONVEXITY_RV", candidate_box=cand_down
        )
        self.assertAlmostEqual(hr, 8.94, places=2)
        res_cl = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[cand_down])
        self.assertEqual(res_cl["open_positions"], 2)
        self.assertAlmostEqual(harv._grad_tourn_open_positions["M_ETH_2"]["cost_usd"], 8.94, places=2)
        self.assertEqual(ex.order_versions.get("TOK_ETH_2"), 2)

        # 3rd CRYPTO_BETA:DOWN signal now sees $0.00 headroom and gets SCENARIO_WALL_REJECTED cleanly
        cand_down3 = {**cand_down, "signal_id": "sig_clamp_3", "market_id": "M_ETH_3", "event_id": "EV_ETH_3", "token_id": "TOK_ETH_3"}
        res_rej = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 1.0, signals_override=[cand_down3])
        self.assertIn("SCENARIO_WALL_REJECTED", [a["action"] for a in res_rej["actions"]])

        # 3. In-place Maker TTL renewal (zero FIFO churn) + explicit maker order_version propagation + direct orphan tracking
        harv_q, ex_q = _mk_turbo_harv(now_ts=now_f, bankroll=200.0)
        sig_mkr_v2 = {
            "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_t5b_1", "emitted_ts": now_f,
            "market_id": "M_NFL_1", "condition_id": "C_NFL_1", "event_id": "1440903",
            "factor_key": "KMKR:KXNFLGAME:NFL_401873106", "question": "Panthers vs. Vikings",
            "side": "YES", "token_id": "TOK_NFL_1", "order_version": 2,
            "p_side_model": 0.42, "limit_px": 0.37, "execution_mode": "POST_ONLY_MAKER",
            "game_start_ts": now_f + 10 * 3600.0, "end_ts": now_f + 14 * 3600.0,
            "quote_ttl_sec": 900.0, "suggested_notional_usd": 8.0,
            "_override_book": {"bids": [{"price": "0.37", "size": "100"}], "asks": [{"price": "0.39", "size": "100"}], "_ws_ts": now_f},
        }
        res_m1 = step_v14_graduated_tournament_orchestrator(harv_q, now_ts=now_f, signals_override=[sig_mkr_v2])
        self.assertEqual([a["action"] for a in res_m1["actions"]], ["MAKER_QUOTE_POSTED"])
        self.assertEqual(ex_q.order_versions.get("TOK_NFL_1"), 2)
        oid_q = harv_q._grad_tourn_active_quotes["M_NFL_1"]["order_id"]

        # Direct orphan tracking includes _grad_tourn_active_quotes even if pending_entry_intents cleared
        harv_q.pending_entry_intents.clear()
        self.assertIn(oid_q, collect_all_tracked_order_ids(harv_q))

        # 950s later (> 900s TTL) with a fresh confirming signal at SAME price -> RENEWS in-place without cancel!
        t_later = now_f + 950.0
        sig_mkr_renew = {
            **sig_mkr_v2, "signal_id": "sig_t5b_2", "emitted_ts": t_later,
            "_override_book": {"bids": [{"price": "0.37", "size": "100"}], "asks": [{"price": "0.39", "size": "100"}], "_ws_ts": t_later},
        }
        harv_q._grad_tourn_active_quotes["M_NFL_1"]["_override_book"] = sig_mkr_renew["_override_book"]
        res_m2 = step_v14_graduated_tournament_orchestrator(harv_q, now_ts=t_later, signals_override=[sig_mkr_renew])
        self.assertIn("MAKER_QUOTE_TTL_RENEWED", [a["action"] for a in res_m2["actions"]])
        self.assertEqual(ex_q.canceled, [])
        self.assertEqual(len(ex_q.maker_posts), 1)
        self.assertAlmostEqual(harv_q._grad_tourn_active_quotes["M_NFL_1"]["quoted_ts"], t_later, places=2)

        # When filled, positions[mid] persists entry_order_id -> stays protected from lagging CLOB /data/orders orphan sweep!
        ex_q.order_statuses[oid_q] = {"status": "MATCHED", "matched": 21.0}
        res_m3 = step_v14_graduated_tournament_orchestrator(harv_q, now_ts=t_later + 10.0, signals_override=[])
        self.assertEqual([a["action"] for a in res_m3["actions"]], ["MAKER_FILLED"])
        self.assertEqual(harv_q._grad_tourn_open_positions["M_NFL_1"]["entry_order_id"], oid_q)
        self.assertIn(oid_q, collect_all_tracked_order_ids(harv_q))

        # 4. Signal ring-buffer deduplication: 30 cycles of T5D_ORNN collapse to 1 latest line, preserving T2B!
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._emit_live_graduated_signal(
                "T2B_SPORTS_SHARP_ANCHOR",
                {"signal_id": "t2b_sp_1", "market_id": "M_SPREAD", "side": "YES", "question": "Spread: Stars (-1.5)"},
                now_f,
            )
            for idx in range(30):
                arena._emit_live_graduated_signal(
                    "T5D_ORNN_ASIAN_AVG_COMPUTE",
                    {"signal_id": f"t5d_h100_{idx}", "market_id": "M_H100", "side": "YES", "question": "Ornn H100"},
                    now_f + idx * 45.0,
                )
            recs = [json.loads(ln) for ln in (Path(td) / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(recs), 2)
            self.assertEqual({r["market_id"] for r in recs}, {"M_SPREAD", "M_H100"})
            t5d_rec = next(r for r in recs if r["market_id"] == "M_H100")
            self.assertEqual(t5d_rec["signal_id"], "t5d_h100_29")
            self.assertEqual(bsa._infer_signal_order_version({"version": "v2"}), 3)
            self.assertEqual(bsa._infer_signal_order_version({"version": "v1", "positionIds": ["123"]}), 2)
            self.assertEqual(bsa._infer_signal_order_version({"positionIds": ["123"]}), 3)
            self.assertEqual(bsa._infer_signal_order_version({}), 2)

    def test_08_pcl067_velocity_sorting_smart_preemption_dual_consensus_and_kalshi_st(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import resolve_non_r0_macro_factor_direction

        now_f = 1_800_000_000.0

        # 1. Velocity scoring & Phase 3 priority ordering: immediate 2h +500bps TAKER beats 20h +250bps MAKER
        sig_slow = {
            "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "s_slow", "emitted_ts": now_f,
            "market_id": "M_SLOW", "condition_id": "C_SLOW", "event_id": "EV_SLOW",
            "factor_key": "KMKR:KXNFLGAME:NFL_1", "question": "Panthers vs. Vikings",
            "side": "YES", "token_id": "T_SLOW", "order_version": 2,
            "p_side_model": 0.525, "limit_px": 0.50, "edge_bps": 250.0,
            "execution_mode": "POST_ONLY_MAKER", "game_start_ts": now_f + 20 * 3600.0,
            "end_ts": now_f + 24 * 3600.0, "suggested_notional_usd": 10.0,
            "_override_book": {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.52", "size": "100"}], "_ws_ts": now_f},
        }
        sig_fast = {
            "source": "BARBELL", "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "s_fast", "emitted_ts": now_f,
            "market_id": "M_FAST", "condition_id": "C_FAST", "event_id": "EV_FAST",
            "question": "Will BTC be above $95,000 today?", "side": "YES",
            "token_id": "T_FAST", "order_version": 2,
            "p_side_model": 0.55, "limit_px": 0.49, "edge_bps": 600.0,
            "execution_mode": "TAKER", "end_ts": now_f + 2 * 3600.0,
            "suggested_notional_usd": 10.0,
            "_override_book": {"bids": [{"price": "0.48", "size": "100"}], "asks": [{"price": "0.49", "size": "100"}], "_ws_ts": now_f},
        }
        self.assertGreater(
            compute_signal_velocity_score(sig_fast, now_f),
            3.0 * compute_signal_velocity_score(sig_slow, now_f),
        )

        # 2. Smart preemption when capital cap is full: far-dated (20h) low-velocity quote preempted cleanly for fast TAKER!
        #    Under PCL-069 0.32x Kelly, sig_slow sizes ~$4.59-$5.00 and sig_fast ~$6.02 -> $7.00 cap (0.035 * $200) is full!
        harv_p, ex_p = _mk_turbo_harv(
            now_ts=now_f, bankroll=200.0,
            rb_override={
                "barbell_graduated_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
                "graduated_wave1_allowed_barbell_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
                "barbell_t4b_maker_only_live": False,
                "barbell_max_open_nav_pct": 0.035,
                "barbell_max_open_slots": 4,
                "barbell_max_resting_quotes": 2,
            },
        )
        # First fill the entire $7.00 cap with the 20h-away slow maker quote
        res_p1 = step_v14_graduated_tournament_orchestrator(harv_p, now_ts=now_f, signals_override=[sig_slow])
        self.assertEqual([a["action"] for a in res_p1["actions"]], ["MAKER_QUOTE_POSTED"])
        oid_slow = harv_p._grad_tourn_active_quotes["M_SLOW"]["order_id"]

        # Adversarial guard: a fast signal whose live ask moved past p_side_model (no live edge!) must NEVER preempt M_SLOW!
        sig_fast_bad_edge = {
            **sig_fast, "signal_id": "s_fast_bad_edge", "market_id": "M_FAST_BAD", "token_id": "T_FAST_BAD",
            "_override_book": {"bids": [{"price": "0.54", "size": "100"}], "asks": [{"price": "0.55", "size": "100"}], "_ws_ts": now_f + 0.5},
        }
        res_bad = step_v14_graduated_tournament_orchestrator(harv_p, now_ts=now_f + 0.5, signals_override=[sig_fast_bad_edge])
        self.assertEqual(res_bad["actions"], [])
        self.assertEqual(ex_p.canceled, [])
        self.assertIn("M_SLOW", harv_p._grad_tourn_active_quotes)

        # Now real edge-positive fast 2h +600bps TAKER arrives -> preempts slow 20h quote and fills immediately!
        res_p2 = step_v14_graduated_tournament_orchestrator(harv_p, now_ts=now_f + 1.0, signals_override=[sig_fast])
        acts2 = [a["action"] for a in res_p2["actions"]]
        self.assertIn("MAKER_QUOTE_PREEMPTED_FOR_VELOCITY", acts2)
        self.assertIn("TAKER_FILLED", acts2)
        self.assertIn(oid_slow, ex_p.canceled)
        self.assertNotIn("M_SLOW", harv_p._grad_tourn_active_quotes)
        self.assertIn("M_FAST", harv_p._grad_tourn_open_positions)

        # Verify race-fill during preemption is booked into positions (zero orphan!)
        harv_r, ex_r = _mk_turbo_harv(
            now_ts=now_f, bankroll=200.0,
            rb_override={
                "barbell_graduated_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
                "graduated_wave1_allowed_barbell_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
                "barbell_t4b_maker_only_live": False,
                "barbell_max_open_nav_pct": 0.035,
                "barbell_max_open_slots": 4,
                "barbell_max_resting_quotes": 1,
            },
        )
        step_v14_graduated_tournament_orchestrator(harv_r, now_ts=now_f, signals_override=[sig_slow])
        oid_sr = harv_r._grad_tourn_active_quotes["M_SLOW"]["order_id"]
        ex_r.cancel_results[oid_sr] = {"is_canceled": False, "outcome": "FILLED", "matched": 20.0}
        res_race = step_v14_graduated_tournament_orchestrator(harv_r, now_ts=now_f + 1.0, signals_override=[sig_fast])
        self.assertIn("MAKER_RACE_FILLED", [a["action"] for a in res_race["actions"]])
        self.assertIn("M_SLOW", harv_r._grad_tourn_open_positions)

        # 3. Dual-Oracle Consensus (ESPN + Kalshi): blend on tight agreement, VETO on >5.5c stale disagreement!
        p_c, src_c = bsa.blend_espn_kalshi_consensus(0.56, 0.57, 0.59)
        self.assertEqual(src_c, "CONSENSUS_KALSHI_ESPN")
        self.assertAlmostEqual(p_c, 0.55 * 0.58 + 0.45 * 0.56, places=5)
        p_v, src_v = bsa.blend_espn_kalshi_consensus(0.65, 0.52, 0.54)
        self.assertIsNone(p_v)
        self.assertEqual(src_v, "KALSHI_ESPN_STALE_DISAGREE_VETO")
        p_fb, src_fb = bsa.blend_espn_kalshi_consensus(0.60, 0.50, 0.62)
        self.assertEqual((p_fb, src_fb), (0.60, "ESPN_ONLY"))

        # 4. End-to-end T5B Kalshi Spreads & Totals + T2B Dual-Oracle stale-disagreement veto
        g_nhl = {
            "league": "NHL", "event_id": "NHL_777", "game_state": "PREGAME",
            "start_ts": now_f + 3600.0,
            "home_name": "Vancouver Canucks", "home_short": "Canucks",
            "away_name": "Dallas Stars", "away_short": "Stars",
            "home_aliases": ["Canucks", "Vancouver Canucks", "Vancouver"],
            "away_aliases": ["Stars", "Dallas Stars", "Dallas"],
            "three_way": False, "p_home": 0.42, "p_away": 0.58, "p_draw": None,
            "home_spread_line": 1.5, "away_spread_line": -1.5,
            "p_home_spread": 0.42, "p_away_spread": 0.58,
            "ou_line": 6.5, "p_over": 0.48, "p_under": 0.52,
        }
        m_sp = {
            "id": "M_KSP_1", "conditionId": "C_KSP_1", "sportsMarketType": "spreads",
            "question": "Spread: Stars (-1.5)", "line": -1.5,
            "outcomes": '["Stars", "Canucks"]', "clobTokenIds": '["TY_KSP", "TN_KSP"]',
            "volumeNum": 45000.0, "feesEnabled": True, "feeType": "sports",
            "endDate": datetime.fromtimestamp(now_f + 6 * 3600.0, tz=timezone.utc).isoformat(),
            "gameStartTime": datetime.fromtimestamp(now_f + 3600.0, tz=timezone.utc).isoformat(),
        }
        m_tot = {
            "id": "M_KTOT_1", "conditionId": "C_KTOT_1", "sportsMarketType": "totals",
            "question": "Stars vs. Canucks: O/U 6.5", "line": 6.5,
            "outcomes": '["Over", "Under"]', "clobTokenIds": '["TY_KTOT", "TN_KTOT"]',
            "volumeNum": 35000.0, "feesEnabled": True, "feeType": "sports",
            "endDate": datetime.fromtimestamp(now_f + 6 * 3600.0, tz=timezone.utc).isoformat(),
            "gameStartTime": datetime.fromtimestamp(now_f + 3600.0, tz=timezone.utc).isoformat(),
        }
        kalshi_snap = {
            "weather": [], "price": [], "sports": [],
            "sports_spreads": [{
                "series": "KXNHLSPREAD", "league": "NHL", "event_ticker": "KXNHLSPREAD-26DEC06DALVAN",
                "ticker": "KXNHLSPREAD-26DEC06DALVAN-DAL2", "game_date_ymd": datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d"),
                "team0": "Dallas", "team1": "Vancouver", "fav_team": "Dallas",
                "pm_line": -1.5, "yes_bid": 0.57, "yes_ask": 0.59,
            }],
            # Kalshi total disagrees with ESPN by 12c (0.60 vs 0.48) -> vetoes T2B stale ESPN, while T5B quotes Kalshi!
            "sports_totals": [{
                "series": "KXNHLTOTAL", "league": "NHL", "event_ticker": "KXNHLTOTAL-26DEC06DALVAN",
                "ticker": "KXNHLTOTAL-26DEC06DALVAN-7", "game_date_ymd": datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d"),
                "team0": "Dallas", "team1": "Vancouver",
                "ou_line": 6.5, "yes_bid": 0.59, "yes_ask": 0.61,
            }],
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            ev_sp = {"id": "GAMMA_NHL_777", "title": "Stars vs. Canucks", "markets": [m_sp, m_tot]}
            bks = {
                "TY_KSP": L2BookSnapshot(token_id="TY_KSP", bids=[(0.51, 500.0)], asks=[(0.53, 500.0)], ts=now_f),
                "TN_KSP": L2BookSnapshot(token_id="TN_KSP", bids=[(0.47, 500.0)], asks=[(0.49, 500.0)], ts=now_f),
                "TY_KTOT": L2BookSnapshot(token_id="TY_KTOT", bids=[(0.51, 500.0)], asks=[(0.53, 500.0)], ts=now_f),
                "TN_KTOT": L2BookSnapshot(token_id="TN_KTOT", bids=[(0.47, 500.0)], asks=[(0.49, 500.0)], ts=now_f),
            }
            arena.run_cycle_with_data(
                now_ts=now_f, top_events=[], newest_markets=[], disputed_markets=[],
                books=bks, deribit_snap={}, espn_games=[g_nhl], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={}, sports_events=[ev_sp],
                kalshi_snap=kalshi_snap, espn_fetched_ts=now_f - 5.0,
            )
            recs = [json.loads(ln) for ln in (Path(td) / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
            t5b_mids = {r["market_id"] for r in recs if r["track_id"] == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"}
            t2b_mids = {r["market_id"] for r in recs if r["track_id"] == "T2B_SPORTS_SHARP_ANCHOR"}
            self.assertEqual(t5b_mids, {"M_KSP_1", "M_KTOT_1"})
            # T2B accepted aligned spread (0.58 vs 0.58) and VETOED stale ESPN total (0.48 vs Kalshi 0.60)!
            self.assertIn("M_KSP_1", t2b_mids)
            self.assertNotIn("M_KTOT_1", t2b_mids)
            # Verify KMKR spread/total factor keys resolve to SPORTS:NHL:<ev>, NEVER WEATHER:KMKR!
            for r in recs:
                if r["track_id"] == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE":
                    mf_r, _ = resolve_non_r0_macro_factor_direction(r)
                    self.assertTrue(mf_r.startswith("SPORTS:NHL:"), f"Bad T5B spread/total factor: {mf_r}")

        # 5. Higher-ROI Early TP trigger (`35%` ROI / `6c` gain) under updated PCL-153 disk config (POL-28 winner preservation)
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = disk_cfg["riskless_boxes"]
        self.assertAlmostEqual(rb["graduated_early_tp_min_roi"], 0.35, places=3)
        self.assertAlmostEqual(rb["graduated_early_tp_min_gain_px"], 0.06, places=3)
        hit_28 = evaluate_early_tp_trigger(
            entry_px=0.20, live_bid=0.285, live_ask=0.30, p_side_model=0.38,
            min_roi=rb["graduated_early_tp_min_roi"], min_gain_px=rb["graduated_early_tp_min_gain_px"],
        )
        self.assertIsNotNone(hit_28)
        self.assertEqual(hit_28[1], "CONVEX_ROI_LOCK")
        ok_env, vio = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-067 config: {vio}")

    def test_09_pcl068_no_buried_quotes_fast_early_tp_espn_tomorrow_and_shadow_decouple(self) -> None:
        from unittest import mock

        now_f = 1_800_000_000.0

        # 1. Fast Early TP pricing on wide spread (`0.618 / 0.651`, tick `0.001`):
        #    posts FIFO #1 at `0.619` (`min(la - tk, lb + tk)`), NEVER sitting 3.2c above bid at `0.650`!
        hit_w = evaluate_early_tp_trigger(
            entry_px=0.515, live_bid=0.618, live_ask=0.651, p_side_model=0.5944, tick_size=0.001
        )
        self.assertIsNotNone(hit_w)
        self.assertEqual(hit_w[1], "FAIR_OVERSHOOT_LOCK")
        self.assertAlmostEqual(hit_w[0], 0.619, places=4)

        # 2. Hard No-Buried-Maker-Quote Rule:
        #    - Phase 3 rejects buried bid (`0.73` on `0.75/0.76`) when L1 edge (`0.755 - 0.75 = 0.5c`) < 1.5c!
        #    - Phase 3 upgrades slightly-below-L1 bid (`0.74` on `0.75/0.76`) to L1 (`0.75`) when L1 edge (`0.77 - 0.75 = 2.0c`) >= 1.5c!
        #    - Phase 2 cancels dead-buried resting quote (`0.73` vs `0.75/0.76` with 1000sh ahead) as MAKER_QUOTE_CANCELED_BURIED!
        harv_b, ex_b = _mk_turbo_harv(now_ts=now_f, bankroll=200.0)
        sig_buried_no_edge = {
            "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_bur_1", "emitted_ts": now_f,
            "market_id": "M_BUR_1", "condition_id": "C_BUR_1", "event_id": "EV_BUR_1",
            "factor_key": "KMKR:KXNFLGAME:NFL_901", "question": "Bengals vs. Browns",
            "side": "YES", "token_id": "T_BUR_1", "order_version": 2,
            "p_side_model": 0.755, "limit_px": 0.73, "execution_mode": "POST_ONLY_MAKER",
            "game_start_ts": now_f + 12 * 3600.0, "end_ts": now_f + 16 * 3600.0,
            "suggested_notional_usd": 9.0,
            "_override_book": {"bids": [{"price": "0.75", "size": "1000"}], "asks": [{"price": "0.76", "size": "1000"}], "_ws_ts": now_f},
        }
        res_b1 = step_v14_graduated_tournament_orchestrator(harv_b, now_ts=now_f, signals_override=[sig_buried_no_edge])
        self.assertEqual(res_b1["actions"], [])
        self.assertEqual(ex_b.maker_posts, [])

        sig_l1_ok = {
            **sig_buried_no_edge, "signal_id": "sig_l1_ok", "market_id": "M_L1_OK", "token_id": "T_L1_OK",
            "p_side_model": 0.775, "limit_px": 0.74,
        }
        res_b2 = step_v14_graduated_tournament_orchestrator(harv_b, now_ts=now_f, signals_override=[sig_l1_ok])
        self.assertEqual([a["action"] for a in res_b2["actions"]], ["MAKER_QUOTE_POSTED"])
        self.assertAlmostEqual(harv_b._grad_tourn_active_quotes["M_L1_OK"]["limit_px"], 0.75, places=3)

        # Book jumps to 0.77/0.78 (2c above our 0.75 quote with 500sh ahead) -> Phase 2 cancels as MAKER_QUOTE_CANCELED_BURIED!
        harv_b._grad_tourn_active_quotes["M_L1_OK"]["_override_book"] = {
            "bids": [{"price": "0.77", "size": "500"}], "asks": [{"price": "0.78", "size": "500"}], "_ws_ts": now_f + 5.0
        }
        res_b3 = step_v14_graduated_tournament_orchestrator(harv_b, now_ts=now_f + 5.0, signals_override=[])
        self.assertEqual([a["action"] for a in res_b3["actions"]], ["MAKER_QUOTE_CANCELED_BURIED"])
        self.assertNotIn("M_L1_OK", harv_b._grad_tourn_active_quotes)

        # 3. ESPN Today + Tomorrow deduplicated fetch (daily NBA fetches 2 URLs, weekly NFL fetches 1 URL!)
        fetched_urls: list[str] = []

        def _fake_espn(url: str, timeout: float = 7.0):
            fetched_urls.append(url)
            if "basketball/nba" in url and "dates=" in url:
                return {"events": [{"id": "NBA_TOM_1", "date": "2026-12-06T23:00Z", "competitions": [{"status": {"type": {"name": "STATUS_SCHEDULED"}}, "competitors": [{"homeAway": "home", "team": {"displayName": "Denver Nuggets", "shortDisplayName": "Nuggets"}}, {"homeAway": "away", "team": {"displayName": "Sacramento Kings", "shortDisplayName": "Kings"}}]}]}]}
            if "basketball/nba" in url:
                return {"events": [{"id": "NBA_TOD_1", "date": "2026-12-06T03:00Z", "competitions": [{"status": {"type": {"name": "STATUS_SCHEDULED"}}, "competitors": [{"homeAway": "home", "team": {"displayName": "Boston Celtics", "shortDisplayName": "Celtics"}}, {"homeAway": "away", "team": {"displayName": "Miami Heat", "shortDisplayName": "Heat"}}]}]}]}
            return {"events": [{"id": "NFL_WK_1", "date": "2026-12-06T18:00Z", "competitions": [{"status": {"type": {"name": "STATUS_SCHEDULED"}}, "competitors": [{"homeAway": "home", "team": {"displayName": "Buffalo Bills", "shortDisplayName": "Bills"}}, {"homeAway": "away", "team": {"displayName": "New England Patriots", "shortDisplayName": "Patriots"}}]}]}]}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_espn):
            ep_test = [
                ("NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard", False),
                ("NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard", False),
            ]
            gs = bsa.fetch_espn_sports_snapshot(endpoints=ep_test)
        self.assertEqual(len(fetched_urls), 3)  # NBA today + NBA tomorrow + NFL single weekly
        self.assertEqual({g["event_id"] for g in gs}, {"NBA_NBA_TOD_1", "NBA_NBA_TOM_1", "NFL_NFL_WK_1"})

        # 4. Shadow-to-live factor-cap decoupling: even when Shadow DER_SKEW:BTC is 100% full ($150/$150),
        #    T4C still emits live signals to live_graduated_signals.jsonl without opening extra shadow positions!
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.state["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["open_positions"]["SHADOW_FULL"] = {
                "factor_key": "DER_SKEW:BTC", "notional_usd": 160.0,
            }
            m_4c = {
                "id": "M_4C_DEC", "conditionId": "C_4C_DEC",
                "question": "Will the price of Bitcoin be above $95,000 on December 10?",
                "clobTokenIds": '["TY_4C", "TN_4C"]', "outcomes": '["Yes", "No"]',
                "volumeNum": 50000.0, "feesEnabled": False,
                "endDate": datetime.fromtimestamp(now_f + 4.0 * 86400.0, tz=timezone.utc).isoformat(),
            }
            bks_4c = {
                "TY_4C": L2BookSnapshot(token_id="TY_4C", bids=[(0.45, 500.0)], asks=[(0.46, 500.0)], ts=now_f),
                "TN_4C": L2BookSnapshot(token_id="TN_4C", bids=[(0.54, 500.0)], asks=[(0.55, 500.0)], ts=now_f),
            }
            der_4c = {"BTC": {"spot": 96000.0, "options": [(4.0, 90000.0, 0.62), (4.0, 95000.0, 0.60), (4.0, 100000.0, 0.58)]}}
            arena._eval_t4c_midrange_deribit_market(m_4c, eid="EV_4C", books=bks_4c, deribit_snap=der_4c, now_ts=now_f)
            # Shadow stayed strictly capped at 1 position, while live signal emitted cleanly!
            self.assertEqual(len(arena.state["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["open_positions"]), 1)
            sigs_4c = [json.loads(l) for l in (Path(td) / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertTrue(any(r["track_id"] == "T4C_MIDRANGE_DERIBIT_IV_SKEW" and r["market_id"] == "M_4C_DEC" for r in sigs_4c))

        # 5. Live disk config PCL-068 values & PermissionGate check
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = disk_cfg["riskless_boxes"]
        self.assertAlmostEqual(rb["barbell_crypto_convex_max_tte_days"], 2.0, places=2)  # PCL-179 (aligned with POL-28 48h)
        self.assertAlmostEqual(rb["barbell_t5_max_tte_days"], 2.0, places=2)  # PCL-127 (was 7.5)
        self.assertAlmostEqual(rb["barbell_t2c_max_tte_days"], 3.5, places=2)  # PCL-161 (was 2.0 in PCL-127)
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_usd"], 200.0, places=2)  # PCL-157
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_nav_pct"], 0.160, places=3)  # PCL-131 (was 0.250 in PCL-122)
        ok_env2, vio2 = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env2, f"PermissionGate rejected PCL-068 config: {vio2}")


if __name__ == "__main__":
    unittest.main()
