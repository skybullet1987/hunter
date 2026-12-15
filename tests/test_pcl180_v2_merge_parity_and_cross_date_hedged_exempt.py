#!/usr/bin/env python3
"""
Hermetic Regression Suite for PCL-180:
  1. Cross-date same-strike cap (`_find_cross_date_same_strike_conflicts`) exempts
     100%-paired zero-delta `PENDING_COMPLEMENT_MERGE` complete sets (`7808006`),
     `_COMP_PEND` mirror legs, and `GTRN_COMP_*` complement-exit intents, while
     preserving strict stacking protection on partially paired or unhedged positions.
  2. Unified canonical Protocol V2 `PositionManager` merge detector
     (`is_protocol_v2_position_manager_market` / `is_v2_position_manager_merge_blocked`)
     covering single-leg, dual-leg (`yes_token_id`/`no_token_id`/`leg_*`), `legs[*]`,
     `_order_version_cache >= 3`, and structured `0x01`/`0x02` V2 `condition_id`s.
  3. `S4A_DISPUTED_COMPLETE_SET_MERGE` entry & `merge_pending` retry loop fail closed
     on Protocol V2 markets (preventing 7-day UMA DVM capital traps & 2.5s retry spam),
     while V1 CTF disputed binary markets continue to execute normally.
  4. `R0_44` (`_maybe_instant_merge_r0_c1_complete_set_box` + upstream `35%`-NAV & `750d`
     TTE unlocks) fails closed on Protocol V2 markets without blocking ERC-1155 polls,
     legacy V1 CTF `mergePositions`, or long-dated TTE/cap bypasses.
  5. `C1_BINARY_COMPLETE_SET` instant-merge sizing, velocity & live merge loops
     (`is_verified_same_condition_disputed_c1_instant_merge`, `check_per_event_concentration_cap`,
     `eval_ws_c1_complete_set_impl`, `maybe_merge_live_complete_sets_impl`,
     `execute_guarded_complement_merge_impl`, `_d1_step1_gate_and_preempt` `_merge_wallet_ok` /
     `_zf_c1_merge_ok`, and `_hv__d1_step2_budget_and_bal_prep` `fast_recycle_sl`) fail closed
     on Protocol V2 markets (incl. `MagicMock` executors) unless
     `ex.supports_v2_position_manager_merge is True`.
"""

from __future__ import annotations

from pathlib import Path
import asyncio
import logging
import os
import sys
import time
import types
import unittest
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.polymarket_research.graduated_tournament_live_executor import (
    _find_cross_date_same_strike_conflicts,
    _is_protocol_v2_position_manager_market,
    _is_v2_position_manager_merge_blocked,
    _maybe_instant_merge_r0_c1_complete_set_box,
    _sync_graduated_state_mirrors,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _hv__d1_step2_budget_and_bal_prep,
    check_per_event_concentration_cap,
    eval_ws_c1_complete_set_impl,
    execute_guarded_complement_merge_impl,
    is_protocol_v2_market,
    is_protocol_v2_position_manager_market,
    is_v2_position_manager_merge_blocked,
    maybe_merge_live_complete_sets_impl,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    is_verified_same_condition_disputed_c1_instant_merge,
)

V2_CID_7808006 = "0x01a7d73e5e6b3530ee76404085b78a582d000000000000000000000000000000"
V1_CID_STD = "0xabcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"


class _DummyExecutor:
    def __init__(self, *, ov_cache=None, supports_v2_merge=False, neg_risk=False):
        self.dry_run = False
        self.signature_type = 3
        self.relayer_v2_remaining_quota = 50
        self._order_version_cache = dict(ov_cache or {})
        self.supports_v2_position_manager_merge = supports_v2_merge
        self._neg_risk = neg_risk
        self.merge_calls = []
        self.snipe_calls = []

    def get_token_neg_risk(self, token_id, default=False):
        return self._neg_risk

    def merge_complete_set_positions(self, condition_id, amount_shares, *, neg_risk=False):
        self.merge_calls.append((condition_id, amount_shares, neg_risk))
        return {"success": True, "merged": True, "merged_pairs": amount_shares, "tx_hash": "0xmockmerge"}

    def attempt_onchain_complete_set_merge(self, condition_id, *, min_pairs=5.0, max_pairs=None, neg_risk=None):
        sh = float(max_pairs if max_pairs is not None else min_pairs)
        self.merge_calls.append((condition_id, sh, bool(neg_risk)))
        return ("0xmockmerge", sh)

    def get_relayer_daily_entry_remaining(self):
        return 50

    def should_defer_relayer_v2_op(self, tag=""):
        return (False, 0.0, "")

    def execute_snipe_order(self, **kwargs):
        self.snipe_calls.append(kwargs)
        return types.SimpleNamespace(
            success=True,
            order_id=f"0xsnipe_{len(self.snipe_calls)}",
            size=float(kwargs.get("notional_usd", 5.0)) / max(0.01, float(kwargs.get("target_price", 0.5))),
            price=float(kwargs.get("target_price", 0.5)),
            fee_usd=0.0,
            notional_usd=float(kwargs.get("notional_usd", 5.0)),
        )


class TestPCL180V2MergeParityAndCrossDateHedgedExempt(unittest.TestCase):
    def test_01_cross_date_same_strike_exempts_fully_hedged_comp_merge_keeps_partial_and_unhedged(self) -> None:
        """
        Live regression (`22:34:39 UTC`): 100%-paired `7808006` (`12 YES + 12 NO`,
        `PENDING_COMPLEMENT_MERGE`) + `_COMP_PEND` mirror + `GTRN_COMP_` intent must NOT
        block fresh `T4C` entry on `7681510` (`ETH:1400:YES`), whereas partially paired or
        unhedged `ETH:1400:YES` positions MUST still block.
        """
        pos_fully_hedged = {
            "market_id": "7808006",
            "trade_id": "GTRN_7808006_1797267274",
            "box_type": "GRADUATED_TOURNAMENT",
            "status": "POSITION_CONFIRMED",
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "asset": "ETH",
            "strike": 1400.0,
            "side": "YES",
            "question": "Will Ethereum dip to $1,400 on December 14?",
            "shares": 12.0,
            "_pending_comp_merge_shares": 12.0,
            "cost_usd": 3.12,
        }
        pos_comp_pend_mirror = {
            "market_id": "7808006",
            "trade_id": "GTRN_7808006_1797267274_COMP_PEND",
            "box_type": "GRADUATED_TOURNAMENT",
            "status": "POSITION_CONFIRMED",
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "is_pending_comp_merge_leg": True,
            "asset": "ETH",
            "strike": 1400.0,
            "side": "NO",
            "shares": 12.0,
            "cost_usd": 8.04,
        }
        pend_comp_intent = {
            "market_id": "7808006",
            "box_type": "GRADUATED_TOURNAMENT",
            "is_complement_tp_exit": True,
            "asset": "ETH",
            "strike": 1400.0,
            "side": "YES",
        }
        hv = types.SimpleNamespace(
            active_positions={
                "GTRN_7808006_1797267274": pos_fully_hedged,
                "GTRN_7808006_1797267274_COMP_PEND": pos_comp_pend_mirror,
            },
            pending_entry_intents={"GTRN_COMP_7808006": pend_comp_intent},
        )
        cand_key = ("ETH", 1400.0, 0.0, False, "YES")
        conflicts = _find_cross_date_same_strike_conflicts(
            hv,
            {"7808006": pos_fully_hedged},
            {},
            cand_key,
            exclude_mid="7681510",
        )
        self.assertEqual(conflicts, [])

        # Mirror parity: `_sync_graduated_state_mirrors` mirrors both primary + `_COMP_PEND` cleanly without triggering conflicts
        hv_mir = types.SimpleNamespace(active_positions={}, pending_entry_intents={})
        pos_for_sync = dict(
            pos_fully_hedged,
            slot_id="GTRN_7808006_1797267274",
            opp_token_id="tok_no_7808006",
            _comp_cost_usd=8.04,
            live_sleeve="BARBELL_T5G_BARRIER_REFL",
        )
        _sync_graduated_state_mirrors(hv_mir, {}, {"7808006": pos_for_sync}, 1797290000.0)
        self.assertIn("GTRN_7808006_1797267274_COMP_PEND", hv_mir.active_positions)
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(hv_mir, {"7808006": pos_for_sync}, {}, cand_key, exclude_mid="7681510"),
            [],
        )

        # Fail-closed check: partially paired position (6/12 hedged, 6 directional shares left) MUST STILL block!
        pos_partial = dict(pos_fully_hedged, _pending_comp_merge_shares=6.0)
        hv_part = types.SimpleNamespace(
            active_positions={"GTRN_7808006_1797267274": pos_partial},
            pending_entry_intents={},
        )
        conflicts_part = _find_cross_date_same_strike_conflicts(
            hv_part,
            {"7808006": pos_partial},
            {},
            cand_key,
            exclude_mid="7681510",
        )
        self.assertEqual(conflicts_part, ["7808006"])

    def test_02_canonical_v2_detector_handles_dual_leg_tokens_legs_and_supports_flag(self) -> None:
        """Canonical detector checks dual-leg token keys, `legs[*]`, V2 `condition_id`, and `supports_v2_position_manager_merge`."""
        ex_v2_tok = _DummyExecutor(ov_cache={"tok_yes_v2": 3, "tok_no_v2": 3})
        sig_dual = {
            "market_id": "88001",
            "condition_id": V1_CID_STD,
            "yes_token_id": "tok_yes_v2",
            "no_token_id": "tok_no_v2",
        }
        self.assertTrue(is_protocol_v2_position_manager_market(sig_dual, V1_CID_STD, ex=ex_v2_tok))
        self.assertTrue(_is_protocol_v2_position_manager_market(sig_dual, V1_CID_STD, ex=ex_v2_tok))
        self.assertTrue(is_v2_position_manager_merge_blocked(sig_dual, V1_CID_STD, ex=ex_v2_tok))

        # Legs array with order_version=3 detected even without executor cache
        sig_legs = {
            "condition_id": V1_CID_STD,
            "legs": [{"token_id": "t1", "order_version": 2}, {"token_id": "t2", "order_version": 3}],
        }
        self.assertTrue(is_protocol_v2_position_manager_market(sig_legs, V1_CID_STD))

        # Structured V2 condition_id detected without explicit order_version
        self.assertTrue(is_protocol_v2_position_manager_market({}, V2_CID_7808006))

        # Standard V1 market passes cleanly
        ex_v1 = _DummyExecutor(ov_cache={"tok_y_v1": 1, "tok_n_v1": 1})
        sig_v1 = {"condition_id": V1_CID_STD, "yes_token_id": "tok_y_v1", "no_token_id": "tok_n_v1", "order_version": 1}
        self.assertFalse(is_protocol_v2_position_manager_market(sig_v1, V1_CID_STD, ex=ex_v1))
        self.assertFalse(is_v2_position_manager_merge_blocked(sig_v1, V1_CID_STD, ex=ex_v1))

        # Explicit future V2 Router.merge capability unblocks cleanly
        ex_v2_ok = _DummyExecutor(ov_cache={"tok_yes_v2": 3}, supports_v2_merge=True)
        self.assertFalse(is_v2_position_manager_merge_blocked(sig_dual, V1_CID_STD, ex=ex_v2_ok))
        self.assertFalse(_is_v2_position_manager_merge_blocked(sig_dual, V1_CID_STD, ex=ex_v2_ok))

        # P1-4: MagicMock executor MUST fail closed (bool(MagicMock()) is True, must require `is True`)
        ex_mock = MagicMock()
        self.assertTrue(is_v2_position_manager_merge_blocked({}, V2_CID_7808006, ex=ex_mock))
        self.assertTrue(_is_v2_position_manager_merge_blocked({}, V2_CID_7808006, ex=ex_mock))

        # P2-1 & P1-5: `is_protocol_v2`, `hedge_leg`, `conditionId`, `positionIds` (respecting explicit V1 precedence!)
        self.assertTrue(is_protocol_v2_market({"is_protocol_v2": True}))
        self.assertTrue(is_protocol_v2_position_manager_market({"is_protocol_v2": True}))
        self.assertTrue(is_protocol_v2_position_manager_market({"conditionId": V2_CID_7808006}))
        self.assertTrue(is_protocol_v2_position_manager_market({"positionIds": ["111", "222"]}))
        self.assertFalse(is_protocol_v2_position_manager_market({"version": "v1", "positionIds": ["111", "222"]}, V1_CID_STD))
        self.assertFalse(is_protocol_v2_position_manager_market({"order_version": 1, "positionIds": ["111", "222"]}, V1_CID_STD))
        self.assertFalse(
            is_protocol_v2_position_manager_market(
                {"legs": [{"version": "v1", "positionIds": ["111", "222"], "condition_id": V1_CID_STD}]},
                V1_CID_STD,
            )
        )
        self.assertTrue(
            is_protocol_v2_position_manager_market(
                {"hedge_leg": {"market_version": "V2_POSITION", "token_id": "hl_tok"}}
            )
        )

    def test_03_s4a_disputed_merge_entry_and_retry_fail_closed_on_protocol_v2(self) -> None:
        """
        `S4A_DISPUTED_COMPLETE_SET_MERGE` must refuse Protocol V2 disputed binary markets
        before spending any cash, clear `merge_pending` on legacy V2 S4A pairs without calling
        V1 CTF `mergePositions`, AND still execute an identical V1 CTF disputed market cleanly.
        """
        import copy
        from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG

        now_f = 1797290000.0
        base_rb = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
        base_rb.update(
            {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["S4A_DISPUTED_COMPLETE_SET_MERGE"],
            }
        )

        def _mk_bk(ask_px: float, bid_px: float, sz: float = 100.0):
            return {
                "bids": [{"price": str(bid_px), "size": str(sz)}],
                "asks": [{"price": str(ask_px), "size": str(sz)}],
                "tick_size": "0.01",
                "_ws_ts": now_f,
            }

        ex = _DummyExecutor(ov_cache={"y_v2": 3, "n_v2": 3, "y_v1": 1, "n_v1": 1})
        hv = types.SimpleNamespace(
            dry_run=True,
            executor=ex,
            holistic_config={"riskless_boxes": base_rb},
            config={"riskless_boxes": base_rb},
            _riskless_boxes_cfg=dict(base_rb),
            risk_config={"riskless_boxes": dict(base_rb)},
            strategy_config={"riskless_boxes": dict(base_rb)},
            live_bankroll=200.0,
            _last_known_collateral=200.0,
            total_account_equity=200.0,
            reconciled_nav_usd=200.0,
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            control_plane=None,
            save_state=lambda: None,
            get_reconciled_equity_usd=lambda: 200.0,
            _grad_tourn_open_positions={
                "780999_S4A_YES": {
                    "slot_id": "GTRN_S4A_HOLD_YES_780999",
                    "positions_key": "780999_S4A_YES",
                    "market_id": "780999",
                    "condition_id": V2_CID_7808006,
                    "track_id": "S4A_DISPUTED_COMPLETE_SET_MERGE",
                    "live_sleeve": "BARBELL_S4A_DISPUTED_MERGE",
                    "side": "YES",
                    "token_id": "y_v2",
                    "shares": 10.0,
                    "cost_usd": 4.80,
                    "neg_risk": False,
                    "merge_pending": True,
                    "order_version": 3,
                },
                "780999_S4A_NO": {
                    "slot_id": "GTRN_S4A_HOLD_NO_780999",
                    "positions_key": "780999_S4A_NO",
                    "market_id": "780999",
                    "condition_id": V2_CID_7808006,
                    "track_id": "S4A_DISPUTED_COMPLETE_SET_MERGE",
                    "live_sleeve": "BARBELL_S4A_DISPUTED_MERGE",
                    "side": "NO",
                    "token_id": "n_v2",
                    "shares": 10.0,
                    "cost_usd": 4.90,
                    "neg_risk": False,
                    "merge_pending": True,
                    "order_version": 3,
                },
            },
            _grad_tourn_active_quotes={},
        )
        v2_s4a_sig = {
            "signal_id": "sig_s4a_v2",
            "emitted_ts": now_f,
            "source": "BARBELL",
            "track_id": "S4A_DISPUTED_COMPLETE_SET_MERGE",
            "execution_mode": "TAKER_INSTANT_MERGE",
            "market_id": "781000",
            "condition_id": V2_CID_7808006,
            "side": "YES",
            "token_id": "y_v2",
            "yes_token_id": "y_v2",
            "no_token_id": "n_v2",
            "neg_risk": False,
            "umaResolutionStatus": "disputed",
            "order_version": 3,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "suggested_notional_usd": 10.0,
            "end_ts": now_f + 86400.0,
            "_override_yes_book": _mk_bk(0.48, 0.46),
            "_override_no_book": _mk_bk(0.49, 0.47),
        }
        step_v14_graduated_tournament_orchestrator(hv, now_ts=now_f, signals_override=[v2_s4a_sig])

        # Zero snipe orders placed on V2 S4A signal, zero V1 merge RPCs attempted, and merge_pending cleared cleanly
        self.assertEqual(ex.snipe_calls, [])
        self.assertEqual(ex.merge_calls, [])
        self.assertFalse(hv._grad_tourn_open_positions["780999_S4A_YES"]["merge_pending"])
        self.assertFalse(hv._grad_tourn_open_positions["780999_S4A_NO"]["merge_pending"])

        # Identical V1 CTF disputed signal MUST still execute cleanly (proving zero V1 regression!)
        v1_s4a_sig = dict(
            v2_s4a_sig,
            signal_id="sig_s4a_v1",
            market_id="781001",
            condition_id=V1_CID_STD,
            token_id="y_v1",
            yes_token_id="y_v1",
            no_token_id="n_v1",
            order_version=1,
        )
        step_v14_graduated_tournament_orchestrator(hv, now_ts=now_f + 1.0, signals_override=[v1_s4a_sig])
        self.assertEqual(len(ex.snipe_calls), 2)
        self.assertEqual(len(ex.merge_calls), 1)

    def test_04_r0_44_complete_set_merge_skips_v2_without_blocking_poll_or_v1_rpc(self) -> None:
        """`_maybe_instant_merge_r0_c1_complete_set_box` short-circuits immediately on Protocol V2 without calling delivery poll or V1 merge."""
        ex = _DummyExecutor(ov_cache={"tok_y_r44": 3, "tok_n_r44": 3})
        hv = types.SimpleNamespace(live_bankroll=100.0, _last_known_collateral=100.0, closed_positions=[])
        with patch(
            "src.polymarket_research.riskless_machine_gun_engine.wait_for_erc1155_delivery",
            side_effect=AssertionError("wait_for_erc1155_delivery must not be called on V2 market"),
        ):
            res = _maybe_instant_merge_r0_c1_complete_set_box(
                hv,
                ex,
                meta={"c1_instant_merge_eligible": True},
                l1={"market_id": "8801", "condition_id": V2_CID_7808006, "token_id": "tok_y_r44"},
                m1="8801",
                m2="8801",
                cid1=V2_CID_7808006,
                cid2=V2_CID_7808006,
                s1="YES",
                s2="NO",
                tok1="tok_y_r44",
                tok2="tok_n_r44",
                nr1=False,
                nr2=False,
                sh1=10.0,
                sh2=10.0,
                cost1=4.80,
                cost2=5.00,
                oid1="0xo1",
                oid2="0xo2",
                src="BARBELL",
                tid="R0_44_POST_CLINCH_REWARD_SHIELD",
                live_slv="BARBELL_R0_44_REWARD_SHIELD",
                now_f=1797290000.0,
            )
        self.assertIsNone(res)
        self.assertEqual(ex.merge_calls, [])

        # Standard V1 market proceeds cleanly through delivery poll + mergePositions
        ex_v1 = _DummyExecutor(ov_cache={"tok_y_v1": 1, "tok_n_v1": 1})
        hv_v1 = types.SimpleNamespace(live_bankroll=100.0, _last_known_collateral=100.0, closed_positions=[])
        with patch(
            "src.polymarket_research.riskless_machine_gun_engine.wait_for_erc1155_delivery",
            return_value=True,
        ):
            res_v1 = _maybe_instant_merge_r0_c1_complete_set_box(
                hv_v1,
                ex_v1,
                meta={"c1_instant_merge_eligible": True},
                l1={"market_id": "8802", "condition_id": V1_CID_STD, "token_id": "tok_y_v1"},
                m1="8802",
                m2="8802",
                cid1=V1_CID_STD,
                cid2=V1_CID_STD,
                s1="YES",
                s2="NO",
                tok1="tok_y_v1",
                tok2="tok_n_v1",
                nr1=False,
                nr2=False,
                sh1=10.0,
                sh2=10.0,
                cost1=4.80,
                cost2=5.00,
                oid1="0xo3",
                oid2="0xo4",
                src="BARBELL",
                tid="R0_44_POST_CLINCH_REWARD_SHIELD",
                live_slv="BARBELL_R0_44_REWARD_SHIELD",
                now_f=1797290000.0,
            )
        self.assertIsNotNone(res_v1)
        self.assertEqual(len(ex_v1.merge_calls), 1)

        # P1-2: Upstream `R0_44` 750-day TTE bypass is blocked on Protocol V2 (100d > 45.5d rejected)
        import copy
        from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG

        now_r44 = 1797290000.0
        rb_r44 = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
        rb_r44.update(
            {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
            }
        )
        ex_r44 = _DummyExecutor(ov_cache={"y_r44_v2": 3, "n_r44_v2": 3})
        hv_r44 = types.SimpleNamespace(
            dry_run=True,
            executor=ex_r44,
            holistic_config={"riskless_boxes": rb_r44},
            config={"riskless_boxes": rb_r44},
            _riskless_boxes_cfg=dict(rb_r44),
            risk_config={"riskless_boxes": dict(rb_r44)},
            strategy_config={"riskless_boxes": dict(rb_r44)},
            live_bankroll=200.0,
            _last_known_collateral=200.0,
            total_account_equity=200.0,
            reconciled_nav_usd=200.0,
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            control_plane=None,
            save_state=lambda: None,
            get_reconciled_equity_usd=lambda: 200.0,
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
        )
        v2_long_r44_sig = {
            "signal_id": "sig_r44_v2_100d",
            "emitted_ts": now_r44,
            "source": "BARBELL",
            "track_id": "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
            "r0_structure": "MULTI_LEG_BOX",
            "c1_instant_merge_eligible": True,
            "market_id": "8803",
            "condition_id": V2_CID_7808006,
            "order_version": 3,
            "side": "YES",
            "token_id": "y_r44_v2",
            "yes_token_id": "y_r44_v2",
            "no_token_id": "n_r44_v2",
            "neg_risk": False,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "suggested_notional_usd": 10.0,
            "end_ts": now_r44 + (100.0 * 86400.0),  # 100d > 45.5d non-instant R0 ceiling!
            "legs": [
                {"market_id": "8803", "condition_id": V2_CID_7808006, "side": "YES", "token_id": "y_r44_v2", "order_version": 3, "limit_price": 0.48, "ask_px": 0.48, "avail_shares": 50.0, "neg_risk": False},
                {"market_id": "8803", "condition_id": V2_CID_7808006, "side": "NO", "token_id": "n_r44_v2", "order_version": 3, "limit_price": 0.49, "ask_px": 0.49, "avail_shares": 50.0, "neg_risk": False},
            ],
        }
        res_r44 = step_v14_graduated_tournament_orchestrator(hv_r44, now_ts=now_r44, signals_override=[v2_long_r44_sig])
        self.assertEqual(ex_r44.snipe_calls, [])
        self.assertEqual(res_r44["open_positions"], 0)
        self.assertEqual(res_r44["active_quotes"], 0)

    def test_05_disputed_c1_and_event_cap_and_ws_c1_enforce_protocol_v2_fail_closed(self) -> None:
        """
        Protocol V2 markets must:
          (a) fail closed in `is_verified_same_condition_disputed_c1_instant_merge`,
          (b) fall back from 35% NAV `instant_merge_r0_max_nav_pct` to 15% `D-007` cap in
              `check_per_event_concentration_cap`, and
          (c) pass `merge_wallet_ok=False` in `eval_ws_c1_complete_set_impl` so multi-week V2
              complete sets cannot bypass capital-velocity hurdles.
        """
        now_f = 1797290000.0
        ex_v2 = _DummyExecutor(ov_cache={"tok_a_v2": 3, "tok_b_v2": 3})
        hv_v2 = types.SimpleNamespace(
            dry_run=False,
            executor=ex_v2,
            live_bankroll=120.0,
            _last_known_collateral=120.0,
            active_positions={},
            pending_entry_intents={},
            get_reconciled_equity_usd=lambda: 120.0,
        )

        # (a) Disputed C1 verifier rejects V2, accepts identical V1
        base_c1 = {
            "box_type": "COMPLETE_SET",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "execution_mode": "TAKER_INSTANT_MERGE",
            "market_id": "99001",
            "event_id": "evt_99001",
            "condition_id": V2_CID_7808006,
            "leg_a_condition_id": V2_CID_7808006,
            "leg_b_condition_id": V2_CID_7808006,
            "leg_a_market_id": "99001",
            "leg_b_market_id": "99001",
            "leg_a_token_id": "tok_a_v2",
            "leg_b_token_id": "tok_b_v2",
            "leg_a_side": "YES",
            "leg_b_side": "NO",
            "neg_risk": False,
            "leg_a_neg_risk": False,
            "leg_b_neg_risk": False,
            "box_cost_net": 0.975,
            "shares": 10.0,
            "leg_a_avail_shares": 30.0,
            "leg_b_avail_shares": 30.0,
            "relayer_headroom": 50,
            "fee_rate": 0.0,
            "leg_a_fee_rate": 0.0,
            "leg_b_fee_rate": 0.0,
            "c1_instant_merge_eligible": True,
        }
        self.assertFalse(is_verified_same_condition_disputed_c1_instant_merge(base_c1, harvester=hv_v2, is_maker=False))
        v1_c1 = dict(
            base_c1,
            condition_id=V1_CID_STD,
            leg_a_condition_id=V1_CID_STD,
            leg_b_condition_id=V1_CID_STD,
            leg_a_token_id="tok_a_v1",
            leg_b_token_id="tok_b_v1",
        )
        self.assertTrue(is_verified_same_condition_disputed_c1_instant_merge(v1_c1, harvester=hv_v2, is_maker=False))

        # (b) Per-event concentration cap: V2 C1 capped at 15% NAV ($18.00), V1 C1 unlocked to 35% NAV ($42.00)
        ok_v2, _, rem_v2, _ = check_per_event_concentration_cap(
            hv_v2, base_c1, market_ids=["99001"], now_ts=now_f, enforce_override=True, min_headroom_usd=1.0
        )
        ok_v1, _, rem_v1, _ = check_per_event_concentration_cap(
            hv_v2, v1_c1, market_ids=["99001"], now_ts=now_f, enforce_override=True, min_headroom_usd=1.0
        )
        self.assertTrue(ok_v2)
        self.assertTrue(ok_v1)
        self.assertAlmostEqual(rem_v2, 18.0, places=2)
        self.assertAlmostEqual(rem_v1, 42.0, places=2)

        # (c) eval_ws_c1_complete_set_impl passes merge_wallet_ok=False for V2 and True for V1
        captured = []

        def _fake_vel(**kwargs):
            captured.append(bool(kwargs.get("merge_wallet_ok")))
            return (True, "OK")

        bk_a = {"asks": [{"price": 0.48, "size": 50.0}], "bids": [{"price": 0.47, "size": 50.0}], "ts": now_f}
        bk_b = {"asks": [{"price": 0.49, "size": 50.0}], "bids": [{"price": 0.48, "size": 50.0}], "ts": now_f}
        pair_v2 = {
            "market_id": "99002",
            "event_id": "evt_99002",
            "condition_id": V2_CID_7808006,
            "tok_a": "tok_a_v2",
            "tok_b": "tok_b_v2",
            "side_a": "YES",
            "side_b": "NO",
            "label_a": "YES",
            "label_b": "NO",
            "asset": "ETH",
            "expiry_ts": now_f + 86400.0 * 30.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "neg_risk": False,
            "pair_dedupe_key": "pdk_v2",
        }
        pair_v1 = dict(pair_v2, market_id="99003", condition_id=V1_CID_STD, tok_a="tok_a_v1", tok_b="tok_b_v1", pair_dedupe_key="pdk_v1")
        hv_v2._c1_pair_by_tok = {"tok_a_v2": pair_v2, "tok_a_v1": pair_v1}
        with patch(
            "src.polymarket_research.holistic_strategy_governance.passes_capital_velocity_hurdle",
            side_effect=_fake_vel,
        ):
            eval_ws_c1_complete_set_impl(hv_v2, "tok_a_v2", bk_tok=bk_a, bk_other=bk_b, now_ts=now_f)
            eval_ws_c1_complete_set_impl(hv_v2, "tok_a_v1", bk_tok=bk_a, bk_other=bk_b, now_ts=now_f)
        self.assertEqual(captured, [False, True])

    def test_06_live_merge_loops_and_c1_fast_recycle_skip_v2_without_canceling_exits(self) -> None:
        """
        P1-1 & P1-3 regressions:
          (a) `maybe_merge_live_complete_sets_impl` skips V2 paired positions BEFORE canceling
              resting maker exits or calling legacy V1 CTF `mergePositions`.
          (b) `execute_guarded_complement_merge_impl` returns False on V2 BEFORE canceling the
              resting maker exit or calling `buy_complement_leg_fak`.
          (c) `_hv__d1_step2_budget_and_bal_prep` does NOT grant `fast_recycle_eligible=True`
              to `C1_BINARY_COMPLETE_SET` when `_merge_wallet_ok` is False (V2 blocked).
        """
        now_f = 1797290000.0
        cancel_calls = []
        buy_comp_calls = []

        ex_loop = _DummyExecutor(ov_cache={"tok_y_v2": 3, "tok_n_v2": 3, "tok_y_v1": 1, "tok_n_v1": 1})
        ex_loop.signature_type = 1  # Ensure non-vacuous entry past sig_type==3 relayer env precheck
        ex_loop.cancel_order = lambda oid: (cancel_calls.append(oid) or {"is_canceled": True})
        ex_loop.get_order_fill_summary = lambda oid, tok: None
        ex_loop.release_inventory = lambda **kw: None
        ex_loop.buy_complement_leg_fak = lambda *a, **kw: (buy_comp_calls.append(a) or {"matched_shares": 10.0, "cost_usd": 5.0})

        pos_y = {
            "box_id": "BOX_V2_1",
            "box_type": "COMPLETE_SET",
            "sleeve": "C1_BINARY_COMPLETE_SET",
            "box_partner_trade_id": "TID_N",
            "condition_id": V2_CID_7808006,
            "token_id": "tok_y_v2",
            "side": "YES",
            "order_version": 3,
            "inventory_reconciled": True,
            "remaining_shares": 10.0,
            "shares": 10.0,
            "cost_usd": 4.80,
            "notional_usd": 4.80,
            "exit_order_id": "OID_EXIT_Y",
            "neg_risk": False,
        }
        pos_n = {
            "box_id": "BOX_V2_1",
            "box_type": "COMPLETE_SET",
            "sleeve": "C1_BINARY_COMPLETE_SET",
            "box_partner_trade_id": "TID_Y",
            "condition_id": V2_CID_7808006,
            "token_id": "tok_n_v2",
            "side": "NO",
            "order_version": 3,
            "inventory_reconciled": True,
            "remaining_shares": 10.0,
            "shares": 10.0,
            "cost_usd": 4.90,
            "notional_usd": 4.90,
            "exit_order_id": "OID_EXIT_N",
            "neg_risk": False,
        }
        pos_v1_y = dict(
            pos_y,
            box_id="BOX_V1_1",
            box_partner_trade_id="TID_V1_N",
            condition_id=V1_CID_STD,
            token_id="tok_y_v1",
            order_version=1,
            exit_order_id="OID_EXIT_V1_Y",
        )
        pos_v1_n = dict(
            pos_n,
            box_id="BOX_V1_1",
            box_partner_trade_id="TID_V1_Y",
            condition_id=V1_CID_STD,
            token_id="tok_n_v1",
            order_version=1,
            exit_order_id="OID_EXIT_V1_N",
        )
        hv_loop = types.SimpleNamespace(
            dry_run=False,
            executor=ex_loop,
            active_positions={"TID_Y": pos_y, "TID_N": pos_n, "TID_V1_Y": pos_v1_y, "TID_V1_N": pos_v1_n},
            pending_entry_intents={},
            closed_positions=[],
            live_bankroll=120.0,
            _last_known_collateral=120.0,
            ONCHAIN_SOURCE="ONCHAIN",
            _wallet_token_balance=lambda tok: (10.0, "ONCHAIN"),
            _record_order_summary=lambda *a, **kw: None,
            record_fill_and_update_position=lambda *a, **kw: None,
            _close_position=lambda *a, **kw: None,
            save_state=lambda: None,
        )

        # (a) P2-3 non-vacuous proof: maybe_merge_live_complete_sets_impl skips V2 exits/merge
        #     while actively canceling V1 exits & merging the identical V1 positive control pair!
        asyncio.run(
            maybe_merge_live_complete_sets_impl(
                hv_loop, now_f, types.SimpleNamespace(FILLED="FILLED"), logging.getLogger("test_pcl180")
            )
        )
        self.assertNotIn("OID_EXIT_Y", cancel_calls)
        self.assertNotIn("OID_EXIT_N", cancel_calls)
        self.assertIn("OID_EXIT_V1_Y", cancel_calls)
        self.assertIn("OID_EXIT_V1_N", cancel_calls)
        self.assertTrue(any(c[0] == V1_CID_STD for c in ex_loop.merge_calls))
        self.assertFalse(any(c[0] == V2_CID_7808006 for c in ex_loop.merge_calls))

        # (b) execute_guarded_complement_merge_impl must return False on V2 before canceling exit or buying complement
        pre_cancel_n = len(cancel_calls)
        pre_merge_n = len(ex_loop.merge_calls)
        cm_ok = asyncio.run(
            execute_guarded_complement_merge_impl(
                hv_loop,
                "TID_Y",
                pos_y,
                "tok_n_v2",
                {"req_opp_shares": 10.0, "opp_ask": 0.49, "tick_size": "0.01"},
                now_f,
                types.SimpleNamespace(FILLED="FILLED"),
            )
        )
        self.assertFalse(cm_ok)
        self.assertEqual(len(cancel_calls), pre_cancel_n)
        self.assertEqual(buy_comp_calls, [])
        self.assertEqual(len(ex_loop.merge_calls), pre_merge_n)

        # (c) P1-3: _hv__d1_step2_budget_and_bal_prep passes fast_recycle_eligible=False when C1 _merge_wallet_ok=False
        vel_calls = []

        def _cap_vel(**kwargs):
            vel_calls.append((bool(kwargs.get("fast_recycle_eligible")), bool(kwargs.get("merge_wallet_ok"))))
            return (False, "VEL_BLOCKED_FOR_TEST")

        hv_s2 = types.SimpleNamespace(
            dry_run=False,
            executor=ex_loop,
            active_positions={},
            pending_entry_intents={},
            _last_known_collateral=120.0,
            _current_equity_tier="HYPER_GROWTH",
            max_exposure=115.0,
            _is_v5_unleashed_active=lambda: True,
        )
        s1_stub = {
            "_grad8": lambda _x: True,
            "candidate_box": {
                "box_type": "COMPLETE_SET",
                "sleeve_source": "C1_BINARY_COMPLETE_SET",
                "condition_id": V2_CID_7808006,
                "leg_a_condition_id": V2_CID_7808006,
                "leg_b_condition_id": V2_CID_7808006,
                "expiry_ts": now_f + 5.0 * 86400.0,
            },
            "box_type": "COMPLETE_SET",
            "sleeve_src": "C1_BINARY_COMPLETE_SET",
            "cand_asset": "ETH",
            "tok_a": "tok_y_v2",
            "tok_b": "tok_n_v2",
            "sh_req": 10.0,
            "fresh_box_net": 0.985,
            "fr_a": 0.0,
            "fr_b": 0.0,
            "fe_a": 1.0,
            "fe_b": 1.0,
            "is_live_ctf_box": True,
            "m_a": "99010",
            "m_b": "99010",
            "exp_ts": now_f + 5.0 * 86400.0,
            "now_ts": now_f,
            "by_sl_map": {},
            "exp_d1": set(),
            "own_grad": True,
            "own_asset_grad": True,
            "zero_fee_box": True,
            "_ft_cert_2l": False,
            "_zf_c1_merge_ok": False,
            "_merge_wallet_ok": False,
            "_signaled_d1": 0,
        }
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with patch(
            "src.polymarket_research.polymarket_live_harvester.passes_capital_velocity_hurdle",
            side_effect=_cap_vel,
        ):
            r_v2 = PolymarketLiveHarvester._d1_step2_budget_and_bal_prep(hv_s2, s1_stub, 120.0, 120.0)
            s1_v1 = dict(s1_stub, _zf_c1_merge_ok=True, _merge_wallet_ok=True)
            r_v1 = PolymarketLiveHarvester._d1_step2_budget_and_bal_prep(hv_s2, s1_v1, 120.0, 120.0)
        self.assertEqual(r_v2.get("reason"), "VEL_BLOCKED_FOR_TEST")
        self.assertEqual(r_v1.get("reason"), "VEL_BLOCKED_FOR_TEST")
        self.assertEqual(vel_calls, [(False, False), (True, True)])

        # (d) Direct `_d1_step1_gate_and_preempt` regression on `<= 24h` V2 `COMPLETE_SET` + disputed V2 C1
        from tests.test_pcl174_harvester_r0_leaks_and_idle_parking import (
            _DummyExecutor as _P174DummyExec,
            _make_harvester_stub as _p174_mk_hv,
        )

        now_s1 = time.time()
        tok_y_s1 = "748861865325968044584716634730310285932821397327298275858587998829001310208"
        tok_n_s1 = "748861865325968044584716634730310285932821397327298275858587998829001310209"
        books_s1 = {
            tok_y_s1: {"bids": [{"price": 0.47, "size": 30.0}], "asks": [{"price": 0.48, "size": 30.0}]},
            tok_n_s1: {"bids": [{"price": 0.48, "size": 30.0}], "asks": [{"price": 0.49, "size": 30.0}]},
        }
        ex_s1 = _P174DummyExec(books=books_s1, relayer_remaining=25, collat=120.0)
        ex_s1._order_version_cache = {tok_y_s1: 3, tok_n_s1: 3}
        hv_s1 = _p174_mk_hv(collat=120.0, nav=125.0, dry_run=False, executor=ex_s1)
        c1_v2_24h = {
            "box_id": "C1_V2_24H_99100",
            "dedupe_key": "DK_C1_V2_24H_99100",
            "box_type": "C1_BINARY_COMPLETE_SET",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "asset": "ETH",
            "market_id": "99100",
            "condition_id": V2_CID_7808006,
            "yes_token_id": tok_y_s1,
            "no_token_id": tok_n_s1,
            "yes_limit_price": 0.48,
            "no_limit_price": 0.49,
            "yes_avail_shares": 30.0,
            "no_avail_shares": 30.0,
            "neg_risk": False,
            "order_version": 3,
            "shares": 6,
            "box_cost_net": 0.970,
            "max_box_cost_net": 0.985,
            "leg_a_fee_rate": 0.0,
            "leg_b_fee_rate": 0.0,
            "ts_unix": now_s1,
            "expiry_ts": now_s1 + 3600.0 * 6.0,  # <= 24h! Must still fail closed on `_zf_c1_merge_ok` & `_merge_wallet_ok`!
            "ws_books": books_s1,
            "ws_books_ts": now_s1,
        }
        s1_v2 = hv_s1._d1_step1_gate_and_preempt(c1_v2_24h)
        try:
            self.assertTrue(s1_v2.get("_s1_ok"), f"Expected _s1_ok=True for non-disputed 6h V2 C1, got {s1_v2}")
            self.assertFalse(bool(s1_v2.get("_merge_wallet_ok")))
            self.assertFalse(bool(s1_v2.get("_zf_c1_merge_ok")))
        finally:
            if s1_v2.get("slot_info") is not None:
                hv_s1._d1_release_inflight_slot(s1_v2["slot_info"])

        c1_v2_disp = dict(c1_v2_24h, box_id="C1_V2_DISP_99101", dedupe_key="DK_C1_V2_DISP_99101", umaResolutionStatus="disputed")
        s1_v2_disp = hv_s1._d1_step1_gate_and_preempt(c1_v2_disp)
        self.assertFalse(bool(s1_v2_disp.get("_s1_ok")))
        self.assertIn("D001", str(s1_v2_disp.get("reason") or ""))


if __name__ == "__main__":
    unittest.main()
