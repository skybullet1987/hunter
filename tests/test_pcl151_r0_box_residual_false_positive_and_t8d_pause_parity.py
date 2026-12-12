"""Regression tests for PCL-151 Pure-R0 box residual deadlock & T8D pause parity.

Verifies:
1. `_is_hedged_graduated_r0_box_leg` classifies intact paired `GTRN_R0MKBX_*` / `GTRN_R0BX_*`
   legs (and legs whose partner already settled into `_r0_settled_partner`) as hedged, while
   failing closed on `GTRN_R0MKRES_*`, `unhedged_residual_recovery_required=True`, missing
   partner legs, or `UNWIND_RETRY_REQUIRED`.
2. `PolymarketLiveHarvester._d1_step1_gate_and_preempt` unblocks Pure-R0 `C1` / `D1` execution when a
   paired `GTRN_R0MKBX_*` box (`BARBELL_R0_40_IMPLICATION_MAKER_BOX`) is open, while still
   blocking on genuine unhedged box residuals (`UNHEDGED_BOX_RESIDUAL_ACTIVE`).
3. `_risk_bearing_positions()` and `_active_box_ids()` count a paired `GTRN_R0MKBX_*` box as
   `1` active box and `0` risk-bearing directional slots, and
   `resolve_unencumbered_partner_inventory_and_leg_cap` treats `is_r0_box_leg` shares as encumbered.
4. `audit_losing_trades` classifies pre-pause `T8D` positions (`entry_ts < 1797084999.64`) as
   `pre_pause_legacy=True` without firing `OPEN_NEAR_ZERO_MTM_BREACH`, while
   `evaluate_r1_and_faml_daily_loss_breaker` STILL counts same-UTC-day losses against today's
   cap, and `auto_graduate_shadow_winners._sanitize_quarantined_overlay_dict` strips stale
   `T8D` from `auto_grad_config_overlay.json`.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import audit_losing_trades as alt  # noqa: E402
import scripts.auto_graduate_shadow_winners as ag  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester  # noqa: E402
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    resolve_unencumbered_partner_inventory_and_leg_cap,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    evaluate_r1_and_faml_daily_loss_breaker,
)


def _mk_stub_harvester(active_positions: dict) -> PolymarketLiveHarvester:
    hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
    hv.dry_run = True
    hv.active_positions = dict(active_positions)
    hv.closed_positions = []
    hv.pending_entry_intents = {}
    hv.risk_config = {"max_concurrent_d1_boxes": 24, "max_total_portfolio_slots": 26}
    hv._seen_d1_box_keys = set()
    hv._last_known_collateral = 120.0
    hv.live_bankroll = 100.0
    hv.total_account_equity = 120.0
    hv.reconciled_nav_usd = 120.0
    hv.executor = None
    hv._is_v5_unleashed_active = lambda: True  # type: ignore[method-assign]
    hv._is_d1_box_halted = lambda: False  # type: ignore[method-assign]
    hv._has_recent_asset_legging_cooldown = lambda *a, **kw: False  # type: ignore[method-assign]
    return hv


class TestPCL151R0BoxResidualAndT8DPauseParity(unittest.TestCase):
    def test_01_hedged_r0_box_leg_predicate_and_slot_accounting(self) -> None:
        paired = {
            "GTRN_R0MKBX_7393476_7404247_1797082553_A": {
                "slot_id": "GTRN_R0MKBX_7393476_7404247_1797082553_A",
                "r0_box_id": "GTRN_R0MKBX_7393476_7404247_1797082553",
                "is_r0_box_leg": True,
                "sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
                "box_type": "GRADUATED_TOURNAMENT",
                "token_id": "tok_a",
                "remaining_shares": 5.0,
                "hold_to_maturity_lock": True,
                "status": "POSITION_CONFIRMED",
                "candle_expiry_ts": 1_890_000_000.0,
            },
            "GTRN_R0MKBX_7393476_7404247_1797082553_B": {
                "slot_id": "GTRN_R0MKBX_7393476_7404247_1797082553_B",
                "r0_box_id": "GTRN_R0MKBX_7393476_7404247_1797082553",
                "is_r0_box_leg": True,
                "sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
                "box_type": "GRADUATED_TOURNAMENT",
                "token_id": "tok_b",
                "remaining_shares": 5.0,
                "hold_to_maturity_lock": True,
                "status": "POSITION_CONFIRMED",
                "candle_expiry_ts": 1_890_000_000.0,
            },
        }
        hv = _mk_stub_harvester(paired)
        for pos in paired.values():
            self.assertTrue(hv._is_hedged_graduated_r0_box_leg(pos, hv.active_positions))
        self.assertEqual(hv._risk_bearing_positions(), {})
        self.assertEqual(hv._active_box_ids(), {"GTRN_R0MKBX_7393476_7404247_1797082553"})

        # Partner already settled -> surviving leg with `_r0_settled_partner` stays hedged
        surviving = {
            "GTRN_R0MKBX_7393476_7404247_1797082553_B": {
                **paired["GTRN_R0MKBX_7393476_7404247_1797082553_B"],
                "_r0_settled_partner": {"market_id": "7393476", "cost_usd": 2.225, "proceeds_usd": 0.0, "payout": 0.0},
            }
        }
        self.assertTrue(PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(
            surviving["GTRN_R0MKBX_7393476_7404247_1797082553_B"], surviving
        ))

        # Unhedged residuals / missing partner (including shallow copy self-check) fail closed (False)
        missing_partner = {"GTRN_R0MKBX_A": dict(paired["GTRN_R0MKBX_7393476_7404247_1797082553_A"])}
        self.assertFalse(PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(dict(missing_partner["GTRN_R0MKBX_A"]), missing_partner))
        mkres = {
            **paired["GTRN_R0MKBX_7393476_7404247_1797082553_A"],
            "slot_id": "GTRN_R0MKRES_7393476_1797082553",
            "unhedged_residual_recovery_required": True,
        }
        self.assertFalse(PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(mkres, {**paired, "RES": mkres}))

        # Inventory-backed completion must NEVER treat `is_r0_box_leg` shares as unpaired (neither ledger nor wallet fallback)
        avail_no_wallet, _, _ = resolve_unencumbered_partner_inventory_and_leg_cap(
            hv, {"box_id": "OTHER_C1"}, "tok_a", now_ts=1_797_100_000.0, verify_wallet=False
        )
        self.assertEqual(avail_no_wallet, 0.0)
        hv.executor = type("_StubEx", (), {"get_token_balance": lambda self, tid: 5.0 if tid == "tok_a" else 0.0})()
        avail_with_wallet, _, _ = resolve_unencumbered_partner_inventory_and_leg_cap(
            hv, {"box_id": "OTHER_C1"}, "tok_a", now_ts=1_797_100_000.0, verify_wallet=True
        )
        hv.executor = None
        self.assertEqual(avail_with_wallet, 0.0)

    def test_02_execute_atomic_d1_box_unblocked_by_hedged_r0_box_but_blocks_real_residual(self) -> None:
        paired = {
            "GTRN_R0MKBX_7393476_7404247_1797082553_A": {
                "slot_id": "GTRN_R0MKBX_7393476_7404247_1797082553_A",
                "r0_box_id": "GTRN_R0MKBX_7393476_7404247_1797082553",
                "is_r0_box_leg": True,
                "market_id": "7393476",
                "token_id": "tok_a",
                "remaining_shares": 5.0,
                "sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
                "box_type": "GRADUATED_TOURNAMENT",
                "hold_to_maturity_lock": True,
                "status": "POSITION_CONFIRMED",
                "candle_expiry_ts": 1_890_000_000.0,
            },
            "GTRN_R0MKBX_7393476_7404247_1797082553_B": {
                "slot_id": "GTRN_R0MKBX_7393476_7404247_1797082553_B",
                "r0_box_id": "GTRN_R0MKBX_7393476_7404247_1797082553",
                "is_r0_box_leg": True,
                "market_id": "7404247",
                "token_id": "tok_b",
                "remaining_shares": 5.0,
                "sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
                "box_type": "GRADUATED_TOURNAMENT",
                "hold_to_maturity_lock": True,
                "status": "POSITION_CONFIRMED",
                "candle_expiry_ts": 1_890_000_000.0,
            },
        }
        cand = {
            "box_id": "C1_TEST_1",
            "box_type": "COMPLETE_SET",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "leg_a_market_id": "900001",
            "leg_b_market_id": "900001",
            "leg_a_token_id": "tok_yes",
            "leg_b_token_id": "tok_no",
            "leg_a_side": "YES",
            "leg_b_side": "NO",
            "leg_a_ask": 0.49,
            "leg_b_ask": 0.49,
            "box_cost_net": 0.98,
            "net_edge_bps": 200.0,
            "min_state_net_payoff_usd": 0.10,
            "shares": 5.0,
        }
        hv_ok = _mk_stub_harvester(paired)
        res_ok = hv_ok._d1_step1_gate_and_preempt(cand)
        self.assertNotIn(
            res_ok.get("reason"),
            {"DISABLED_OR_HALTED", "INVALID_BOX_INVARIANTS", "UNHEDGED_BOX_RESIDUAL_ACTIVE"},
        )

        # Real unhedged box residual MUST still block cleanly!
        unhedged = {
            "D1_RESID_1": {
                "trade_id": "D1_RESID_1",
                "box_id": "D1_RESID_1",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "is_dominance_box": False,
                "is_single_leg_lock": False,
                "status": "POSITION_CONFIRMED",
            }
        }
        hv_blk = _mk_stub_harvester(unhedged)
        res_blk = hv_blk._d1_step1_gate_and_preempt(cand)
        self.assertFalse(res_blk.get("executed"))
        self.assertEqual(res_blk.get("reason"), "UNHEDGED_BOX_RESIDUAL_ACTIVE")

    def test_03_t8d_pause_parity_forensics_daily_breaker_and_overlay_strip(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = disk_cfg["riskless_boxes"]
        self.assertNotIn("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", rb["barbell_graduated_tracks"])
        self.assertNotIn("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", rb["graduated_wave1_allowed_barbell_tracks"])
        self.assertIn("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", alt.DEFAULT_BARBELL_TRACK_PAUSE_TS)

        # Pre-pause T8D positions clear OPEN_NEAR_ZERO_MTM_BREACH as pre_pause_legacy=True
        pre_state = {
            "live_bankroll": 99.33,
            "reconciled_nav_usd": 120.64,
            "active_positions": {
                "GTRN_7757269_1797066840": {
                    "trade_id": "GTRN_7757269_1797066840",
                    "sleeve": "BARBELL_T8D_TENNIS_TREE_RV",
                    "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                    "market_id": "7757269",
                    "side": "NO",
                    "shares": 8.5714,
                    "entry_price": 0.65,
                    "best_bid": 0.02,
                    "cost_basis_usd": 5.5714,
                    "entry_ts": 1797066840.7372723,
                    "end_ts": 1797095000.0,
                },
                "GTRN_7757268_1797083728": {
                    "trade_id": "GTRN_7757268_1797083728",
                    "sleeve": "BARBELL_T8D_TENNIS_TREE_RV",
                    "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                    "market_id": "7757268",
                    "side": "NO",
                    "shares": 8.0,
                    "entry_price": 0.48,
                    "best_bid": 0.0,
                    "cost_basis_usd": 3.84,
                    "entry_ts": 1797083728.2319438,
                    "end_ts": 1797095000.0,
                },
            },
        }
        summ = alt.summarize_open_near_zero_mtm_positions(pre_state, strategy_cfg=disk_cfg)
        self.assertEqual(summ["open_near_zero_mtm_count"], 2)
        self.assertAlmostEqual(summ["open_near_zero_active_loss_usd"], 0.0, places=2)
        self.assertAlmostEqual(summ["open_near_zero_legacy_loss_usd"], 9.24, places=2)
        anoms = alt.inspect_live_riskless_invariants(pre_state, strategy_cfg=disk_cfg)
        self.assertFalse(any(a.get("code") == "OPEN_NEAR_ZERO_MTM_BREACH" for a in anoms))

        # Same-UTC-day T8D near-zero MTM STILL counts toward today's UTC daily loss breaker!
        hv_brk = _mk_stub_harvester(pre_state["active_positions"])
        veto_same_day = evaluate_r1_and_faml_daily_loss_breaker(
            hv_brk, rb, sleeve="BARBELL_T4B_CONVEXITY_RV", now_ts=1797105500.0
        )
        self.assertIsNotNone(veto_same_day)
        self.assertIn("GRAD_TOURN_DAILY_LOSS_CAP_REACHED", str(veto_same_day))

        # Overlay sanitizer strips stale T8D cleanly without adding it to wave2_deferred_barbell_tracks
        stale_ov = {
            "schema": "dominus_auto_grad_config_overlay_v1",
            "set_deltas": {
                "riskless_boxes.barbell_graduated_tracks": [
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                ],
                "riskless_boxes.graduated_wave1_allowed_barbell_tracks": [
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                ],
            },
        }
        clean_ov, stripped = ag._sanitize_quarantined_overlay_dict(stale_ov, base_rb_cfg=rb, is_prod_config=True)
        self.assertNotIn("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", clean_ov["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])
        self.assertNotIn("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", clean_ov["set_deltas"]["riskless_boxes.graduated_wave1_allowed_barbell_tracks"])
        self.assertTrue(any("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV" in s for s in stripped))
        self.assertIn("tests/test_pcl151_r0_box_residual_false_positive_and_t8d_pause_parity.py", DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl151_r0_box_residual_false_positive_and_t8d_pause_parity.py", LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_04_hedged_r0_box_leg_fails_closed_on_statuses_unwinds_shares_empty_partner_and_anon_copy(self) -> None:
        base_a = {
            "slot_id": "GTRN_R0MKBX_1_2_1797082553_A",
            "r0_box_id": "GTRN_R0MKBX_1_2_1797082553",
            "is_r0_box_leg": True,
            "market_id": "1",
            "token_id": "tok_a",
            "remaining_shares": 10.0,
            "status": "POSITION_CONFIRMED",
        }
        base_b = {
            "slot_id": "GTRN_R0MKBX_1_2_1797082553_B",
            "r0_box_id": "GTRN_R0MKBX_1_2_1797082553",
            "is_r0_box_leg": True,
            "market_id": "2",
            "token_id": "tok_b",
            "remaining_shares": 10.0,
            "status": "POSITION_CONFIRMED",
        }
        # Disallowed partner statuses fail closed (while AWAITING_REDEMPTION partner remains hedged)
        for bad_st in ("UNRESOLVED_SETTLEMENT", "EXPIRED_OUT_OF_MONEY", "SETTLED", "CANCELED"):
            self.assertFalse(
                PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(
                    dict(base_a), {"A": dict(base_a), "B": {**base_b, "status": bad_st}}
                )
            )
        self.assertTrue(
            PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(
                dict(base_a), {"A": dict(base_a), "B": {**base_b, "status": "AWAITING_REDEMPTION"}}
            )
        )
        # Liquidating & pending unwind statuses fail closed
        self.assertFalse(
            PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(
                dict(base_a), {"A": dict(base_a), "B": {**base_b, "is_liquidating": True}}
            )
        )
        self.assertFalse(
            PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(
                dict(base_a), {"A": dict(base_a), "B": {**base_b, "exit_order_status": "R0_RESIDUAL_MAKER_EXIT"}}
            )
        )
        # Zero / severely mismatched shares fail closed
        self.assertFalse(
            PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(
                dict(base_a), {"A": dict(base_a), "B": {**base_b, "remaining_shares": 0.0}}
            )
        )
        self.assertFalse(
            PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(
                dict(base_a), {"A": dict(base_a), "B": {**base_b, "remaining_shares": 5.0}}
            )
        )
        # Empty _r0_settled_partner and anonymous shallow copy without partner fail closed
        self.assertFalse(
            PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg({**base_a, "_r0_settled_partner": {}}, {})
        )
        anon = {
            "r0_box_id": "GTRN_R0MKBX_1_2_1797082553",
            "is_r0_box_leg": True,
            "remaining_shares": 10.0,
            "status": "POSITION_CONFIRMED",
        }
        self.assertFalse(PolymarketLiveHarvester._is_hedged_graduated_r0_box_leg(dict(anon), {"X": dict(anon)}))

    def test_05_live_r0_box_winning_leg_redemption_preserves_hedged_partner_and_books_single_box_pnl(self) -> None:
        import src.polymarket_research.graduated_tournament_live_executor as gtle
        import threading

        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv.dry_run = False
        hv.live_bankroll = 100.0
        hv._last_known_collateral = 100.0
        hv.reconciled_nav_usd = 105.0
        hv.total_account_equity = 105.0
        hv._state_save_lock = threading.RLock()
        hv.active_positions = {}
        hv.pending_entry_intents = {}
        hv.closed_positions = []
        hv.redeemed_tx_hashes = []
        hv._redeemed_tx_partial_consumed_usd = {}
        hv.save_state = lambda *a, **k: None
        hv._sync_position_telemetry_defaults = lambda *a, **k: None
        hv.record_fill_and_update_position = lambda pos, oid, sh, cash, fee=0.0: pos.update(
            {"realized_exit_cash": cash, "realized_exit_fee": fee}
        )
        hv._is_v5_unleashed_active = lambda: True
        hv._is_d1_box_halted = lambda: False
        hv._has_recent_asset_legging_cooldown = lambda *a, **k: False

        class _LiveMockEx:
            is_authenticated = True
            dry_run = False

            def find_redemption_payouts(self, condition_id, from_block=None, tx_hash=None):
                return [{"transaction_hash": str(tx_hash or "0xtx_leg1"), "payout_usd": 5.0}]

            def invalidate_collateral_cache(self):
                return None

            def attempt_onchain_redemption(self, cid, neg_risk=False):
                return "0xtx_leg1"

        class _RiskCtrl:
            def __init__(self) -> None:
                self.pnls: list = []

            def record_trade_pnl(self, pnl: float, is_non_directional: bool = False) -> None:
                self.pnls.append((pnl, is_non_directional))

        hv.executor = _LiveMockEx()
        hv.risk_controller = _RiskCtrl()
        box_id = "GTRN_R0MKBX_7393476_7404247_1797082553"
        pos_a = {
            "market_id": "7393476",
            "slot_id": f"{box_id}_A",
            "trade_id": f"{box_id}_A",
            "r0_box_id": box_id,
            "r0_partner_market_id": "7404247",
            "is_r0_box_leg": True,
            "live_sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
            "sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
            "box_type": "GRADUATED_TOURNAMENT",
            "token_id": "tok_a",
            "side": "YES",
            "shares": 5.0,
            "remaining_shares": 5.0,
            "entry_shares": 5.0,
            "entry_px": 0.445,
            "cost_usd": 2.225,
            "notional_usd": 2.225,
            "status": "AWAITING_REDEMPTION",
            "exit_order_status": "AWAITING_REDEMPTION",
            "winning_shares_held": 5.0,
            "expected_terminal_payout_usd": 5.0,
            "redemption_receivable_usd": 5.0,
            "condition_id": "0x" + "1" * 64,
        }
        pos_b = {
            "market_id": "7404247",
            "slot_id": f"{box_id}_B",
            "trade_id": f"{box_id}_B",
            "r0_box_id": box_id,
            "r0_partner_market_id": "7393476",
            "is_r0_box_leg": True,
            "live_sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
            "sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
            "box_type": "GRADUATED_TOURNAMENT",
            "token_id": "tok_b",
            "side": "NO",
            "shares": 5.0,
            "remaining_shares": 5.0,
            "entry_shares": 5.0,
            "entry_px": 0.505,
            "cost_usd": 2.525,
            "notional_usd": 2.525,
            "status": "POSITION_CONFIRMED",
            "condition_id": "0x" + "2" * 64,
        }
        hv._grad_tourn_open_positions = {"7393476": dict(pos_a), "7404247": dict(pos_b)}
        hv.active_positions = {f"{box_id}_A": dict(pos_a), f"{box_id}_B": dict(pos_b)}

        # Case A: Leg 1 confirms on-chain redemption WHILE Leg 2 stays open -> MUST defer closed_positions, set _r0_settled_partner, and NOT block D1/C1!
        ok_red = hv.confirm_onchain_redemption(f"{box_id}_A", tx_hash="0xtx_leg1")
        self.assertTrue(ok_red)
        self.assertEqual(hv.closed_positions, [])
        self.assertNotIn(f"{box_id}_A", hv.active_positions)
        self.assertIn("_r0_settled_partner", hv.active_positions[f"{box_id}_B"])
        self.assertIn("_r0_settled_partner", hv._grad_tourn_open_positions["7404247"])
        # Phase 1 pop of AWAITING_REDEMPTION also preserves _r0_settled_partner and D1 gate stays unblocked!
        c1_cand = {
            "box_id": "C1_TEST_AFTER_REDEMPTION",
            "box_type": "COMPLETE_SET",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "leg_a_market_id": "900001",
            "leg_b_market_id": "900001",
            "leg_a_token_id": "tok_yes",
            "leg_b_token_id": "tok_no",
            "leg_a_ask": 0.49,
            "leg_b_ask": 0.49,
            "box_cost_net": 0.98,
            "net_edge_bps": 200.0,
            "min_state_net_payoff_usd": 0.10,
            "shares": 5.0,
        }
        res_gate = hv._d1_step1_gate_and_preempt(c1_cand)
        self.assertNotEqual(res_gate.get("reason"), "UNHEDGED_BOX_RESIDUAL_ACTIVE")

        # Simulate Phase 1 clearing already-redeemed Leg 1 from _grad_tourn_open_positions AND settling Leg 2 at $0.00 -> MUST record +$0.25 R0_BOX_SETTLED (not -$2.525 loss!)
        hv._grad_tourn_open_positions.pop("7393476", None)
        p2 = hv._grad_tourn_open_positions["7404247"]
        gtle._propagate_r0_settled_partner_on_redemption(hv, hv._grad_tourn_open_positions, "7393476", pos_a, sid_r=f"{box_id}_A")
        sp = p2["_r0_settled_partner"]
        tot_pnl = round(0.0 + float(sp["proceeds_usd"]) - (float(p2["cost_usd"]) + float(sp["cost_usd"])), 6)
        self.assertAlmostEqual(tot_pnl, 0.25, places=4)

        # Case B: Leg 2 loses first -> stamps _r0_settled_partner onto AWAITING_REDEMPTION Leg 1 -> Leg 1 redeems later -> consolidates to +$0.25 R0_BOX_SETTLED!
        hv2 = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv2.dry_run = False
        hv2._last_known_collateral = 100.0
        hv2._state_save_lock = threading.RLock()
        hv2.closed_positions = []
        hv2.redeemed_tx_hashes = []
        hv2._redeemed_tx_partial_consumed_usd = {}
        hv2.save_state = lambda *a, **k: None
        hv2._sync_position_telemetry_defaults = lambda *a, **k: None
        hv2.record_fill_and_update_position = lambda pos, oid, sh, cash, fee=0.0: pos.update(
            {"realized_exit_cash": cash, "realized_exit_fee": fee}
        )
        hv2.executor = _LiveMockEx()
        hv2.risk_controller = _RiskCtrl()
        pos_a_with_sp = {
            **pos_a,
            "_r0_settled_partner": {"market_id": "7404247", "cost_usd": 2.525, "proceeds_usd": 0.0, "payout": 0.0},
        }
        hv2._grad_tourn_open_positions = {"7393476": dict(pos_a_with_sp)}
        hv2.active_positions = {f"{box_id}_A": dict(pos_a_with_sp)}
        ok_red2 = hv2.confirm_onchain_redemption(f"{box_id}_A", tx_hash="0xtx_leg1")
        self.assertTrue(ok_red2)
        self.assertEqual(len(hv2.closed_positions), 1)
        rec = hv2.closed_positions[0]
        self.assertEqual(rec["close_reason"], "R0_BOX_SETTLED")
        self.assertEqual(rec["side"], "BOTH")
        self.assertTrue(rec["won"])
        self.assertAlmostEqual(float(rec["net_pnl_usd"]), 0.25, places=4)


if __name__ == "__main__":
    unittest.main()
