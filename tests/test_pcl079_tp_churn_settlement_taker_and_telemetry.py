#!/usr/bin/env python3
"""PCL-079 deterministic plumbing, churn, accounting, risk-guard & telemetry regression tests."""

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

from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.paa_os.profit_orchestrator import DominusProfitOrchestrator  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    GTRN_TAKER_SETTLEMENT_GRACE_SEC,
    _extract_sports_spread_team_side_key,
    _is_locked_near_par_settlement_receivable,
    _sync_graduated_state_mirrors,
    step_v14_graduated_tournament_orchestrator,
)


class _StubExec:
    def __init__(self, *, dry_run: bool = False, bal_delta: float | None = None) -> None:
        self.dry_run = dry_run
        self._bal_delta = bal_delta
        self.canceled: list[str] = []
        self.maker_exits: list[dict] = []
        self.maker_entries: list[dict] = []
        self.snipes: list[dict] = []
        self.order_statuses: dict[str, dict] = {}
        self._oid_seq = 0

    def get_collateral_balance(self, fallback: float = 0.0) -> float:
        return 140.0

    def get_market_fee_params(self, cid: str, tok: str):
        return (0.01, 1.0)

    def get_token_order_version(self, tok: str) -> int:
        return 2

    def get_order_status(self, oid: str):
        return dict(self.order_statuses.get(oid, {"status": "LIVE", "size_matched": 0.0}))

    def get_order_fill_summary(self, oid: str, token_id: str = ""):
        return dict(self.order_statuses.get(oid, {"status": "LIVE", "size_matched": 0.0}))

    def cancel_order(self, oid: str, **kw):
        self.canceled.append(oid)
        st = self.order_statuses.get(oid, {})
        return {"success": True, "is_canceled": True, "outcome": "CANCELED", "size_matched": st.get("size_matched", 0.0)}

    def post_maker_exit_order(self, *, token_id: str, price: float, size: float, side: str = "SELL", neg_risk: bool = False):
        self._oid_seq += 1
        oid = f"TP_OID_{self._oid_seq}"
        self.maker_exits.append({"oid": oid, "token_id": token_id, "price": price, "size": size})
        self.order_statuses[oid] = {"status": "LIVE", "size_matched": 0.0}
        return {"success": True, "orderID": oid, "price": price, "shares": size}

    def post_maker_entry_order(self, **kw):
        self._oid_seq += 1
        oid = f"MKR_OID_{self._oid_seq}"
        px = float(kw.get("price", 0.5))
        notional = float(kw.get("notional_usd", 5.0))
        sh = float(kw.get("size", int(notional / max(0.01, px))))
        self.maker_entries.append({"oid": oid, **kw})
        self.order_statuses[oid] = {"status": "LIVE", "size_matched": 0.0}
        return {"success": True, "orderID": oid, "price": px, "shares": sh}

    def execute_snipe_order(self, **kw):
        self._oid_seq += 1
        oid = f"SNIPE_OID_{self._oid_seq}"
        px = float(kw["target_price"])
        sh = float(int(float(kw["notional_usd"]) / max(0.01, px)))
        self.snipes.append({"oid": oid, **kw})
        details = {"balance_delta": self._bal_delta} if self._bal_delta is not None else {}
        return types.SimpleNamespace(
            success=True,
            order_id=oid,
            size=sh,
            price=px,
            notional_usd=round(sh * px, 4),
            fee_usd=0.01,
            details=details,
        )


def _mk_harv(*, dry_run: bool = False, bal_delta: float | None = None, rb_extra: dict | None = None):
    ex = _StubExec(dry_run=dry_run, bal_delta=bal_delta)
    save_calls = [0]

    def _save():
        save_calls[0] += 1

    rb_cfg = {
        "enable_barbell_graduated_live": True,
        "barbell_graduated_tracks": [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T3E_LIVE_METAR_WEATHER_LOCK",
        ],
        "barbell_canary_max_nav_pct": 0.06,
        "barbell_max_open_nav_pct": 0.65,
        "barbell_max_open_slots": 16,
        "barbell_max_resting_quotes": 12,
        "enable_graduated_early_tp_recycling": True,
        "enable_barbell_t5b_sports_live": True,  # legacy PCL-079 fixture tests sports spread stack cap
        "graduated_ignore_shadow_suggested_notional_cap": False,  # legacy fixture sets bal_delta=10.0 sh
        "graduated_enable_partial_tp_runner": False,
        "graduated_early_tp_min_roi": 0.28,
        "graduated_early_tp_min_gain_px": 0.06,
        "graduated_early_tp_cancel_cooldown_sec": 15.0,
        "graduated_early_tp_quote_ttl_sec": 600.0,
        "graduated_wave1_allowed_barbell_tracks": [],
        "wave2_deferred_barbell_tracks": [],
        "barbell_crypto_convex_max_tte_days": 14.0,
        "barbell_t5_max_tte_days": 14.0,
    }
    if rb_extra:
        rb_cfg.update(rb_extra)

    hv = types.SimpleNamespace(
        dry_run=dry_run,
        executor=ex,
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        live_bankroll=140.0,
        reconciled_nav_usd=180.0,
        total_account_equity=200.0,
        _last_known_collateral=140.0,
        risk_config={},
        _riskless_boxes_cfg=rb_cfg,
        save_state=_save,
        _save_calls=save_calls,
        _grad_tourn_active_quotes={},
        _grad_tourn_open_positions={},
    )
    return hv, ex


def _stub_meta(_mid: str):
    return {"closed": False, "umaResolutionStatus": ""}


class TestPCL079(unittest.TestCase):
    def test_01_early_tp_min_rest_blocks_sub15s_churn_but_keeps_boundary_drop_instant(self) -> None:
        now = 1796610000.0
        hv, ex = _mk_harv()
        hv._grad_tourn_open_positions["7624330"] = {
            "slot_id": "GTRN_7624330_1",
            "market_id": "7624330",
            "token_id": "TOK_CS2",
            "source": "BARBELL",
            "track_id": "T4G_ESPORTS_BO3_MATH_RV",
            "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
            "side": "NO",
            "shares": 5.7,
            "entry_px": 0.50,
            "cost_usd": 2.85,
            "end_ts": now + 7200.0,
            "status": "POSITION_CONFIRMED",
            "exit_order_id": "OID_TP_1",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.75,
            "tp_trigger_bid": 0.74,
            "tp_posted_ts": now,
            "_override_tp_book": {
                "bids": [{"price": "0.70", "size": "50"}],
                "asks": [{"price": "0.72", "size": "50"}],
                "minimum_tick_size": "0.01",
                "_ws_ts": now + 1.0,
            },
        }
        ex.order_statuses["OID_TP_1"] = {"status": "LIVE", "size_matched": 0.0}

        # 1.0s after post: both ask-drift (0.75 > 0.72+0.01) & retrace (0.74-0.70=0.04>=0.03) MUST hold!
        r_early = step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now + 1.0, signals_override=[], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.canceled, [])
        self.assertEqual(r_early["actions"], [])

        # 14.5s after post: still inside 15.0s minimum rest -> holds queue priority!
        hv._grad_tourn_open_positions["7624330"]["_override_tp_book"]["_ws_ts"] = now + 14.5
        step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now + 14.5, signals_override=[], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.canceled, [])

        # 15.5s after post: persistent ask-drift now cancels & re-pegs cleanly!
        hv._grad_tourn_open_positions["7624330"]["_override_tp_book"]["_ws_ts"] = now + 15.5
        r_due = step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now + 15.5, signals_override=[], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.canceled, ["OID_TP_1"])
        self.assertEqual([a["action"] for a in r_due["actions"]], ["EARLY_TP_MAKER_CANCELED"])

        # Boundary drop (bid < entry + 0.01) MUST still cancel instantaneously at 0.5s age!
        hv2, ex2 = _mk_harv()
        hv2._grad_tourn_open_positions["7624331"] = {
            "slot_id": "GTRN_7624331_1",
            "market_id": "7624331",
            "token_id": "TOK_CS2_B",
            "source": "BARBELL",
            "track_id": "T4G_ESPORTS_BO3_MATH_RV",
            "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
            "side": "NO",
            "shares": 6.0,
            "entry_px": 0.50,
            "cost_usd": 3.0,
            "end_ts": now + 7200.0,
            "status": "POSITION_CONFIRMED",
            "exit_order_id": "OID_TP_2",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.54,
            "tp_trigger_bid": 0.52,
            "tp_posted_ts": now,
            "_override_tp_book": {
                "bids": [{"price": "0.505", "size": "50"}],
                "asks": [{"price": "0.54", "size": "50"}],
                "minimum_tick_size": "0.01",
                "_ws_ts": now + 0.5,
            },
        }
        ex2.order_statuses["OID_TP_2"] = {"status": "LIVE", "size_matched": 0.0}
        r_bnd = step_v14_graduated_tournament_orchestrator(
            hv2, now_ts=now + 0.5, signals_override=[], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex2.canceled, ["OID_TP_2"])
        self.assertEqual([a["action"] for a in r_bnd["actions"]], ["EARLY_TP_MAKER_CANCELED"])

    def test_02_live_taker_fill_pending_settlement_and_promotion(self) -> None:
        now = 1796610000.0
        hv, ex = _mk_harv(dry_run=False, bal_delta=None)
        sig = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_btc_tkr",
            "emitted_ts": now,
            "ttl_sec": 120.0,
            "market_id": "8801",
            "condition_id": "0x" + "a" * 64,
            "token_id": "TOK_BTC",
            "event_id": "EV_8800",
            "factor_key": "DER_SKEW:BTC",
            "question": "Will the price of Bitcoin be above $50,000 on December 9?",
            "side": "YES",
            "execution_mode": "TAKER",
            "limit_px": 0.40,
            "p_side_model": 0.48,
            "edge_bps": 800.0,
            "fee_rate": 0.01,
            "fee_exponent": 1.0,
            "suggested_notional_usd": 4.0,
            "end_ts": now + 86400.0,
            "_override_book": {
                "bids": [{"price": "0.38", "size": "100"}],
                "asks": [{"price": "0.40", "size": "100"}],
                "minimum_tick_size": "0.01",
                "_ws_ts": now,
            },
        }
        res = step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now, signals_override=[sig], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual([a["action"] for a in res["actions"]], ["TAKER_FILLED"])
        sid = next(iter(hv.active_positions))
        self.assertEqual(hv.active_positions[sid]["status"], "MATCHED_PENDING_SETTLEMENT")

        # While still settling at +5s, even if bid spikes, do NOT submit SELL before ERC-1155 arrives
        hv._grad_tourn_open_positions["8801"]["_override_tp_book"] = {
            "bids": [{"price": "0.70", "size": "100"}],
            "asks": [{"price": "0.72", "size": "100"}],
            "minimum_tick_size": "0.01",
            "_ws_ts": now + 5.0,
        }
        step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now + 5.0, signals_override=[], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.maker_exits, [])
        self.assertEqual(hv.active_positions[sid]["status"], "MATCHED_PENDING_SETTLEMENT")

        # After grace timeout (45s), auto-promotes to POSITION_CONFIRMED and persists state!
        saves_before = hv._save_calls[0]
        hv._grad_tourn_open_positions["8801"]["_override_tp_book"] = {
            "bids": [{"price": "0.40", "size": "100"}],
            "asks": [{"price": "0.42", "size": "100"}],
            "minimum_tick_size": "0.01",
            "_ws_ts": now + GTRN_TAKER_SETTLEMENT_GRACE_SEC + 1.0,
        }
        step_v14_graduated_tournament_orchestrator(
            hv,
            now_ts=now + GTRN_TAKER_SETTLEMENT_GRACE_SEC + 1.0,
            signals_override=[],
            meta_fetcher=_stub_meta,
            fair_probs_path=Path("/nonexistent.json"),
        )
        self.assertEqual(hv.active_positions[sid]["status"], "POSITION_CONFIRMED")
        self.assertEqual(hv._grad_tourn_open_positions["8801"]["status"], "POSITION_CONFIRMED")
        self.assertGreater(hv._save_calls[0], saves_before)

        # On-chain balance already settled at fill time -> immediate POSITION_CONFIRMED
        hv_imm, _ = _mk_harv(dry_run=False, bal_delta=10.0)
        step_v14_graduated_tournament_orchestrator(
            hv_imm, now_ts=now, signals_override=[sig], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        sid_i = next(iter(hv_imm.active_positions))
        self.assertEqual(hv_imm.active_positions[sid_i]["status"], "POSITION_CONFIRMED")

        # Dry-run fill -> immediate POSITION_CONFIRMED
        hv_dry, _ = _mk_harv(dry_run=True, bal_delta=None)
        step_v14_graduated_tournament_orchestrator(
            hv_dry, now_ts=now, signals_override=[sig], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        sid_d = next(iter(hv_dry.active_positions))
        self.assertEqual(hv_dry.active_positions[sid_d]["status"], "POSITION_CONFIRMED")

    def test_03_sync_mirrors_preserves_rpc_throttle_timestamps_and_onchain_confirm(self) -> None:
        now = 1796610000.0
        hv, _ = _mk_harv(dry_run=False)
        pos_map = {
            "9001": {
                "slot_id": "GTRN_9001_1",
                "market_id": "9001",
                "shares": 10.0,
                "entry_px": 0.50,
                "cost_usd": 5.0,
                "status": "MATCHED_PENDING_SETTLEMENT",
                "entry_ts": now - 5.0,
                "_last_htm_prereed_chk": now - 500.0,  # older hydrated value
            }
        }
        hv.active_positions["GTRN_9001_1"] = {
            "box_type": "GRADUATED_TOURNAMENT",
            "status": "POSITION_CONFIRMED",
            "inventory_reconciled": True,
            "entry_inventory_source": "POLYGON_ONCHAIN_ERC1155",
            "_last_htm_prereed_chk": now - 2.0,
            "_last_htm_inv_chk": now - 3.0,
            "_last_gamma_res_poll": now - 4.0,
            "_pre_redeemed_onchain": True,
        }
        promoted = _sync_graduated_state_mirrors(hv, {}, pos_map, now)
        self.assertTrue(promoted)
        mir = hv.active_positions["GTRN_9001_1"]
        self.assertEqual(mir["status"], "POSITION_CONFIRMED")
        self.assertEqual(pos_map["9001"]["status"], "POSITION_CONFIRMED")
        self.assertAlmostEqual(mir["_last_htm_prereed_chk"], now - 2.0, places=3)
        self.assertAlmostEqual(mir["_last_htm_inv_chk"], now - 3.0, places=3)
        self.assertAlmostEqual(mir["_last_gamma_res_poll"], now - 4.0, places=3)
        self.assertTrue(mir["inventory_reconciled"])
        self.assertTrue(mir["_pre_redeemed_onchain"])
        self.assertEqual(mir["entry_inventory_source"], "POLYGON_ONCHAIN_ERC1155")

    def test_04_near_par_subminimum_dust_slot_exemption(self) -> None:
        # GTRN_7626977 shape: 3.98 sh @ bid=0.999 -> exempt!
        self.assertTrue(
            _is_locked_near_par_settlement_receivable(
                {"track_id": "T4G_ESPORTS_BO3_MATH_RV", "entry_px": 0.50, "best_bid": 0.999, "shares": 3.9811}
            )
        )
        # Disputed position MUST NOT be exempt (D-001)
        self.assertFalse(
            _is_locked_near_par_settlement_receivable(
                {
                    "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                    "entry_px": 0.50,
                    "best_bid": 0.999,
                    "shares": 3.9811,
                    "umaResolutionStatus": "disputed",
                }
            )
        )
        # Sellable >= 5 sh non-deterministic position stays counted
        self.assertFalse(
            _is_locked_near_par_settlement_receivable(
                {"track_id": "T4G_ESPORTS_BO3_MATH_RV", "entry_px": 0.50, "best_bid": 0.999, "shares": 6.0}
            )
        )
        # PCL-074 regression preserved: 0.996 mid-range without sub-min dust -> False
        self.assertFalse(
            _is_locked_near_par_settlement_receivable(
                {"track_id": "T4G_ESPORTS_BO3_MATH_RV", "entry_px": 0.50, "best_bid": 0.996}
            )
        )

    def test_05_taker_spread_and_adverse_drift_guards(self) -> None:
        now = 1796610000.0
        # SOL 7477784 wide vacuum spread (bid=0.087, ask=0.308 -> 22.1c > 15c)
        hv1, ex1 = _mk_harv()
        sig_vac = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sol_vac",
            "emitted_ts": now,
            "ttl_sec": 120.0,
            "market_id": "7477784",
            "condition_id": "0x" + "b" * 64,
            "token_id": "TOK_SOL",
            "event_id": "1484737",
            "factor_key": "DER_SKEW:SOL",
            "question": "Will the price of Solana be between $50 and $60 on December 7?",
            "side": "YES",
            "execution_mode": "TAKER",
            "limit_px": 0.305,
            "p_side_model": 0.36,
            "edge_bps": 550.0,
            "fee_rate": 0.01,
            "fee_exponent": 1.0,
            "suggested_notional_usd": 3.0,
            "end_ts": now + 50000.0,
            "_override_book": {
                "bids": [{"price": "0.087", "size": "100"}],
                "asks": [{"price": "0.308", "size": "100"}],
                "minimum_tick_size": "0.001",
                "_ws_ts": now,
            },
        }
        r1 = step_v14_graduated_tournament_orchestrator(
            hv1, now_ts=now, signals_override=[sig_vac], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex1.snipes, [])
        self.assertEqual([a["action"] for a in r1["actions"]], ["TAKER_SPREAD_VETO"])

        # Tight spread (0.29 / 0.308 = 1.8c), but adverse drift above limit_px=0.29057 (+1.95c > 1.5c)
        hv2, ex2 = _mk_harv()
        sig_drift = {
            **sig_vac,
            "signal_id": "sol_drift",
            "limit_px": 0.29057,
            "_override_book": {
                "bids": [{"price": "0.290", "size": "100"}],
                "asks": [{"price": "0.308", "size": "100"}],
                "minimum_tick_size": "0.001",
                "_ws_ts": now,
            },
        }
        r2 = step_v14_graduated_tournament_orchestrator(
            hv2, now_ts=now, signals_override=[sig_drift], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex2.snipes, [])
        self.assertEqual([a["action"] for a in r2["actions"]], ["TAKER_DRIFT_VETO"])

        # Deterministic T3E physical lock remains exempt from vacuum spread check
        hv3, ex3 = _mk_harv()
        sig_t3e = {
            **sig_vac,
            "track_id": "T3E_LIVE_METAR_WEATHER_LOCK",
            "signal_id": "t3e_lock",
            "market_id": "77001",
            "question": "Will the highest temperature in Dallas be 72F or below on December 7?",
            "limit_px": 0.96,
            "p_side_model": 0.999,
            "fee_rate": 0.0,
            "suggested_notional_usd": 6.0,
            "_override_book": {
                "bids": [{"price": "0.70", "size": "100"}],
                "asks": [{"price": "0.98", "size": "100"}],
                "minimum_tick_size": "0.01",
                "_ws_ts": now,
            },
        }
        ex3.get_market_fee_params = lambda cid, tok: (0.0, 1.0)
        r3 = step_v14_graduated_tournament_orchestrator(
            hv3, now_ts=now, signals_override=[sig_t3e], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(len(ex3.snipes), 1)
        self.assertEqual([a["action"] for a in r3["actions"]], ["TAKER_FILLED"])

    def test_06_same_game_same_team_sports_spread_stack_cap(self) -> None:
        k1 = _extract_sports_spread_team_side_key(
            {"event_id": "1472337", "market_id": "7598470", "side": "YES", "question": "Spread: Timberwolves (-6.5)"}
        )
        k2 = _extract_sports_spread_team_side_key(
            {"event_id": "1472337", "market_id": "7598465", "side": "YES", "question": "Spread: Timberwolves (-7.5)"}
        )
        k_opp_side = _extract_sports_spread_team_side_key(
            {"event_id": "1472337", "market_id": "7598465", "side": "NO", "question": "Spread: Timberwolves (-7.5)"}
        )
        k_opp_team = _extract_sports_spread_team_side_key(
            {"event_id": "1472335", "market_id": "7595032", "side": "YES", "question": "Spread: Magic (-2.5)"}
        )
        k_cavs = _extract_sports_spread_team_side_key(
            {"event_id": "1472335", "market_id": "7595028", "side": "YES", "question": "Spread: Cavaliers (-3.5)"}
        )
        k_1h = _extract_sports_spread_team_side_key(
            {"event_id": "1472337", "market_id": "7599999", "side": "YES", "question": "1H Spread: Timberwolves (-3.5)"}
        )
        k_ml = _extract_sports_spread_team_side_key(
            {"event_id": "1472337", "market_id": "7415544", "side": "NO", "question": "Clippers vs. Timberwolves"}
        )
        k_r0 = _extract_sports_spread_team_side_key(
            {
                "event_id": "1472337",
                "market_id": "7598465",
                "side": "YES",
                "question": "Spread: Timberwolves (-7.5)",
                "track_id": "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
            }
        )
        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k_opp_side)
        self.assertNotEqual(k_cavs, k_opp_team)
        self.assertNotEqual(k1, k_1h)
        self.assertIsNone(k_ml)
        self.assertIsNone(k_r0)

        now = 1796610000.0
        hv, ex = _mk_harv(rb_extra={"graduated_max_slots_per_sports_event": 0})
        hv._grad_tourn_open_positions["7598465"] = {
            "slot_id": "GTRN_7598465_1",
            "market_id": "7598465",
            "event_id": "1472337",
            "cluster_id": "KMKR:KXNBASPREAD:NBA_401937100",
            "token_id": "TOK_TW75",
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "side": "YES",
            "question": "Spread: Timberwolves (-7.5)",
            "shares": 5.0,
            "entry_px": 0.51,
            "cost_usd": 2.55,
            "end_ts": now + 7200.0,
            "status": "POSITION_CONFIRMED",
        }
        sig_dup = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "tw_65",
            "emitted_ts": now,
            "ttl_sec": 120.0,
            "market_id": "7598470",
            "condition_id": "0x" + "c" * 64,
            "token_id": "TOK_TW65",
            "event_id": "1472337",
            "cluster_id": "KMKR:KXNBASPREAD:NBA_401937100",
            "factor_key": "KMKR:KXNBASPREAD:NBA_401937100",
            "question": "Spread: Timberwolves (-6.5)",
            "side": "YES",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.47,
            "p_side_model": 0.54,
            "edge_bps": 700.0,
            "game_start_ts": now + 3600.0,
            "end_ts": now + 7200.0,
            "_override_book": {
                "bids": [{"price": "0.46", "size": "50"}],
                "asks": [{"price": "0.48", "size": "50"}],
                "minimum_tick_size": "0.01",
                "_ws_ts": now,
            },
        }
        r_dup = step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now, signals_override=[sig_dup], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.maker_entries, [])
        self.assertEqual([a["action"] for a in r_dup["actions"]], ["SPORTS_SPREAD_STACK_CAP"])

        # Opposing team spread on same game IS allowed!
        sig_opp = {
            **sig_dup,
            "signal_id": "clip_65",
            "market_id": "7598471",
            "token_id": "TOK_CL65",
            "question": "Spread: Clippers (+6.5)",
        }
        r_opp = step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now, signals_override=[sig_opp], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(len(ex.maker_entries), 1)
        self.assertEqual([a["action"] for a in r_opp["actions"]], ["MAKER_QUOTE_POSTED"])

    def test_07_mtm_best_bid_save_throttle_and_boundary_flush(self) -> None:
        now = 1796610000.0
        hv, _ = _mk_harv(rb_extra={"enable_graduated_early_tp_recycling": False})
        hv._grad_tourn_last_mtm_save_ts = now
        hv._grad_tourn_open_positions["5001"] = {
            "slot_id": "GTRN_5001_1",
            "market_id": "5001",
            "token_id": "TOK_5001",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "YES",
            "shares": 10.0,
            "entry_px": 0.45,
            "best_bid": 0.45,
            "cost_usd": 4.5,
            "end_ts": now + 7200.0,
            "status": "POSITION_CONFIRMED",
            "_override_tp_book": {
                "bids": [{"price": "0.46", "size": "50"}],
                "asks": [{"price": "0.48", "size": "50"}],
                "_ws_ts": now + 2.0,
            },
        }
        # Mid-book wiggle 2s after last save: memory updates, disk save throttled!
        step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now + 2.0, signals_override=[], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertAlmostEqual(hv._grad_tourn_open_positions["5001"]["best_bid"], 0.46, places=4)
        self.assertEqual(hv._save_calls[0], 0)

        # Boundary cross to <= 0.02 at +4s: flushes IMMEDIATELY!
        hv._grad_tourn_open_positions["5001"]["_override_tp_book"] = {
            "bids": [{"price": "0.01", "size": "50"}],
            "asks": [{"price": "0.03", "size": "50"}],
            "_ws_ts": now + 4.0,
        }
        step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now + 4.0, signals_override=[], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(hv._save_calls[0], 1)

        # Mid-book wiggle after 16s >= 15s throttle: flushes!
        hv._grad_tourn_open_positions["5001"]["best_bid"] = 0.40
        hv._grad_tourn_open_positions["5001"]["_override_tp_book"] = {
            "bids": [{"price": "0.42", "size": "50"}],
            "asks": [{"price": "0.44", "size": "50"}],
            "_ws_ts": now + 20.0,
        }
        step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now + 20.0, signals_override=[], meta_fetcher=_stub_meta, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(hv._save_calls[0], 2)

    def test_08_profit_orchestrator_d1_breaker_and_resolved_event_annotation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data" / "polymarket"
            paa_dir = data_dir / "paa"
            aut_dir = root / "ops" / "autonomy"
            st_dir = aut_dir / "state"
            (root / "config").mkdir(parents=True, exist_ok=True)
            paa_dir.mkdir(parents=True, exist_ok=True)
            st_dir.mkdir(parents=True, exist_ok=True)
            (root / "config" / "polymarket_strategy_and_risk.json").write_text(
                json.dumps({"directional": {"riskless_only_mode": True}, "risk_controller": {"riskless_hard_ruin_floor_usd": 30.0}}),
                encoding="utf-8",
            )
            (data_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 136.0, "active_positions": {}, "risk_state": {"halted": False}}),
                encoding="utf-8",
            )
            (data_dir / "execution_control_plane_status.json").write_text(
                json.dumps({
                    "d1_probation_breaker_tripped": True,
                    "d1_probation_reason": "D1_PROBATION_BREAKER_TRIPPED:POST_RESET_LOSS_COUNT:losses=2/2",
                }),
                encoding="utf-8",
            )
            (st_dir / "supervisor_events.jsonl").write_text(
                "\n".join([
                    json.dumps({
                        "severity": "HIGH",
                        "dedupe_key": "CAPITAL_LOCKUP:RELAYER_QUOTA:LP2A_OLD_CLOSED",
                        "observed_at_utc": "2026-11-16T11:13:11Z",
                        "title": "Old lockup",
                    }),
                    json.dumps({
                        "severity": "CRITICAL",
                        "dedupe_key": "SERVICE_HEALTH:INACTIVE_USER_UNITS:polymarket-shadow-rewards-arena.service",
                        "observed_at_utc": "2026-12-04T06:24:09Z",
                        "title": "Retired arena inactive",
                    }),
                ]) + "\n",
                encoding="utf-8",
            )
            orch = DominusProfitOrchestrator(repo_root=root, autonomy_dir=aut_dir)
            orch.write_operational_research_journal(cadence="test", note="pcl079 check", sup_report={"financial": {}, "shadow": {}, "microstructure": {}})
            md = (aut_dir / "OPERATIONAL_RESEARCH_JOURNAL.md").read_text(encoding="utf-8")
            jdoc = json.loads((st_dir / "operational_research_journal.json").read_text(encoding="utf-8"))
            self.assertTrue(jdoc["latest_entry"]["system_health"]["d1_probation_breaker_tripped"])
            self.assertIn("POST_RESET_LOSS_COUNT", jdoc["latest_entry"]["system_health"]["d1_probation_reason"])
            self.assertIn("**`D1` Probation Breaker Tripped:** `True`", md)
            self.assertIn("RESOLVED/HISTORICAL — was CRITICAL", md)
            self.assertIn("*(retired unit)*", md)
            self.assertIn("RESOLVED/HISTORICAL — was HIGH", md)
            self.assertIn("*(position closed/settled)*", md)

    def test_09_t7c_eu_soccer_date_rollover_teamless_total_and_diag(self) -> None:
        import scripts.barbell_shadow_arena as bsa

        arena = bsa.BarbellShadowArena.__new__(bsa.BarbellShadowArena)
        arena.nav_usd = 1000.0
        arena._cycle_track_diag = {"T7C": {}}
        arena._is_track_paused = lambda _t: False
        arena._factor_exposure_usd = lambda _k: 0.0
        routed: list[dict] = []
        arena._route_t7_candidate = lambda **kw: routed.append(kw)

        # Late evening match: 2026-12-07 01:00 UTC (= 2026-12-06 20:00 ET); Kalshi ticker uses 2026-12-06!
        gs_ts = datetime(2026, 12, 7, 1, 0, 0, tzinfo=timezone.utc).timestamp()
        now_ts = gs_ts - 7200.0
        books = {
            "YT": L2BookSnapshot(token_id="YT", bids=[(0.48, 200.0)], asks=[(0.50, 200.0)]),
            "NT": L2BookSnapshot(token_id="NT", bids=[(0.48, 200.0)], asks=[(0.52, 200.0)]),
        }
        pair = {
            "id": "EV_SOC_1",
            "home_team": "Real Madrid",
            "away_team": "Sevilla",
            "game_start_ts": gs_ts,
            "submarkets": [
                {
                    "id": "SM_1",
                    "_event_id": "EV_SOC_1",
                    "sportsMarketType": "totals",
                    "question": "Real Madrid vs. Sevilla: O/U 2.5",
                    "outcomes": '["Over", "Under"]',
                    "clobTokenIds": '["YT", "NT"]',
                    "volumeNum": 50000.0,
                    "feesEnabled": False,
                    "feeType": "",
                    "umaResolutionStatus": "",
                }
            ],
        }
        # First: team-less TOTAL MUST NOT cross-match!
        arena._eval_t7c_kalshi_extended_oracle(
            kalshi_t7c_snap={
                "nba_ext_props": [{"player_norm": "nobody", "stat_type": "REB", "ou_line": 8.5, "yes_bid": 0.45, "yes_ask": 0.47}],
                "us_1h_lines": [],
                "eu_soccer": [{
                    "kind": "TOTAL", "league": "LALIGA", "ticker": "KXLALIGATOTAL-TEST",
                    "game_date_ymd": "2026-12-06", "team0": "", "team1": "", "ou_line": 2.5,
                    "yes_bid": 0.60, "yes_ask": 0.62,
                }],
            },
            prop_markets=[],
            alt_trees=[],
            soccer_paired_events=[pair],
            books=books,
            now_ts=now_ts,
        )
        self.assertEqual(routed, [])
        self.assertEqual(arena._cycle_track_diag["T7C"].get("props_unmatched"), 1)
        self.assertEqual(arena._cycle_track_diag["T7C"].get("eu_soccer_unmatched"), 1)

        # Second: matching teams across ET/UTC rollover date (`2026-12-06` vs `2026-12-07 01:00Z`) matches & logs!
        arena._cycle_track_diag = {"T7C": {}}
        arena._eval_t7c_kalshi_extended_oracle(
            kalshi_t7c_snap={
                "nba_ext_props": [],
                "us_1h_lines": [],
                "eu_soccer": [{
                    "kind": "TOTAL", "league": "LALIGA", "ticker": "KXLALIGATOTAL-26DEC06RMSEV-25",
                    "game_date_ymd": "2026-12-06", "team0": "Real Madrid", "team1": "Sevilla", "ou_line": 2.5,
                    "yes_bid": 0.49, "yes_ask": 0.51,
                }],
            },
            prop_markets=[],
            alt_trees=[],
            soccer_paired_events=[pair],
            books=books,
            now_ts=now_ts,
        )
        self.assertEqual(arena._cycle_track_diag["T7C"].get("eu_soccer_no_edge"), 1)
        self.assertNotIn("eu_soccer_unmatched", arena._cycle_track_diag["T7C"])


if __name__ == "__main__":
    unittest.main()
