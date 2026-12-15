"""PCL-179 unit tests: Protocol V2 Complement-Merge Guard, Terminal Settlement, Global Halt Fix & P1 Velocity."""
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import copy
import json
import tempfile
import threading
import types
import unittest

from src.paa_os.accountant import PAAAccountant
from src.paa_os.budget import BudgetManager
from src.paa_os.permissions import PermissionGate
from src.paa_os.task_db import PAATaskDB
from src.polymarket_research import graduated_tournament_live_executor as gtle
from src.polymarket_research.graduated_tournament_live_executor import (
    _is_locked_out_after_early_exit,
    _is_protocol_v2_position_manager_market,
    _record_early_exit_lockout,
    _sync_graduated_state_mirrors,
    _try_bucket2_complement_merge_router,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.stage_c_zero_loss_velocity import (
    _is_hedged_pending_comp_merge_rec,
    evaluate_pretrade_correlated_scenario_wall,
)
from src.polymarket_research.v8_profit_maximization_engines import normalize_l2_book


V2_CID_7808006 = "0x01a7d73e5e6b3530ee76404085b78a582d000000000000000000000000000000"
V1_CID_STANDARD = "0x9b4f8c7a6e5d4c3b2a190807060504030201f0e1d2c3b4a5968778695a4b3c2d"


def _book(bid: float, ask: float, ts: float, *, tick: float = 0.01, bid_sz: float = 200.0, ask_sz: float = 200.0):
    return {
        "bids": [{"price": str(bid), "size": str(bid_sz)}] if bid > 0.0 else [],
        "asks": [{"price": str(ask), "size": str(ask_sz)}] if ask > 0.0 else [],
        "tick_size": str(tick),
        "_ws_ts": ts,
    }


class _StubPCL179Exec:
    def __init__(self, *, dry_run: bool = False, merge_ok: bool = False, supports_v2_merge: bool = False):
        self.dry_run = bool(dry_run)
        self.is_authenticated = not bool(dry_run)
        self.relayer_v2_remaining_quota = 80
        self.merge_ok = bool(merge_ok)
        self.supports_v2_position_manager_merge = bool(supports_v2_merge)
        self.rest_books = {}
        self.order_statuses = {}
        self.token_neg_risk = {}
        self.fee_cache = {}
        self.erc1155_balances = {}
        self.merge_calls = []
        self.redeem_calls = []
        self.posted_exits = []
        self.maker_entries = []
        self.snipe_calls = []
        self.canceled = []
        self._seq = 0

    def get_market_book(self, token_id: str):
        return self.rest_books.get(str(token_id))

    def get_token_neg_risk(self, token_id: str, default: bool = False) -> bool:
        return bool(self.token_neg_risk.get(str(token_id), default))

    def peek_cached_fee_params(self, cid_or_mid: str, token_id: str):
        return self.fee_cache.get(str(token_id)) or self.fee_cache.get(str(cid_or_mid))

    def get_order_status(self, oid: str):
        st, matched = self.order_statuses.get(str(oid), ("LIVE", 0.0))
        return {"status": st, "size_matched": matched, "matched_size": matched}

    def cancel_order(self, oid: str):
        oid_s = str(oid)
        self.canceled.append(oid_s)
        _, prev_m = self.order_statuses.get(oid_s, ("LIVE", 0.0))
        self.order_statuses[oid_s] = ("CANCELED", prev_m)
        return {"success": True, "canceled": True, "is_canceled": True, "status": "CANCELED", "size_matched": prev_m}

    def post_maker_exit_order(self, **kwargs):
        self._seq += 1
        oid = f"EXIT_SELL_OID_{self._seq}"
        self.posted_exits.append(dict(kwargs))
        self.order_statuses[oid] = ("LIVE", 0.0)
        return {"success": True, "orderID": oid, "price": float(kwargs.get("price") or 0.50)}

    def post_maker_entry_order(self, **kwargs):
        self._seq += 1
        oid = f"ENTRY_MKR_OID_{self._seq}"
        px = float(kwargs.get("price") or 0.50)
        if "notional_usd" in kwargs:
            sh = round(float(kwargs["notional_usd"]) / max(1e-6, px), 4)
        else:
            sh = float(kwargs.get("shares") or kwargs.get("size") or 0.0)
        notional = round(sh * px, 4)
        self.maker_entries.append({**dict(kwargs), "orderID": oid, "shares": sh, "notional_usd": notional})
        self.order_statuses[oid] = ("LIVE", 0.0)
        return {"success": True, "orderID": oid, "price": px, "shares": sh}

    def execute_snipe_order(self, **kwargs):
        self._seq += 1
        oid = f"SNIPE_OID_{self._seq}"
        self.snipe_calls.append(dict(kwargs))
        px = float(kwargs.get("expected_best_price") or kwargs.get("target_price") or 0.50)
        sh = round(float(kwargs.get("notional_usd") or 0.0) / max(1e-6, px), 4)
        return types.SimpleNamespace(
            success=True,
            order_id=oid,
            size=sh,
            price=px,
            notional_usd=round(sh * px, 6),
            fee_usd=0.0,
            outcome_unknown=False,
            details={},
        )

    def merge_complete_set_positions(self, condition_id: str, amount_shares: float, neg_risk: bool = False):
        self._seq += 1
        self.merge_calls.append(
            {"condition_id": str(condition_id), "amount_shares": float(amount_shares), "neg_risk": bool(neg_risk)}
        )
        if not self.merge_ok:
            return {"success": False, "merged": False, "error": "RELAYER_TRANSIENT_TIMEOUT"}
        return {"success": True, "merged": True, "merged_pairs": float(amount_shares), "tx_hash": f"0xmerge{self._seq:04d}"}

    def attempt_onchain_redemption(self, cid: str, *, neg_risk: bool = False):
        self.redeem_calls.append({"cid": cid, "neg_risk": bool(neg_risk)})
        return None

    def find_redemption_payouts(self, condition_id: str, from_block=None, tx_hash=None):
        return []

    def get_onchain_erc1155_balance(self, token_id: str, **kwargs):
        return self.erc1155_balances.get(str(token_id))

    def get_current_block_number(self):
        return 88_000_000

    def invalidate_collateral_cache(self):
        return None

    def get_available_collateral(self, force_refresh: bool = False):
        return 100.0


def _make_harvester(
    ex: _StubPCL179Exec,
    *,
    dry_run: bool = False,
    cash: float = 100.0,
    nav: float = 120.0,
    rb_overrides: dict | None = None,
    positions: dict | None = None,
    quotes: dict | None = None,
    closed: list | None = None,
):
    rb = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
    rb.update({
        "enable_barbell_graduated_live": True,
        "barbell_graduated_tracks": [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "T4I_CLOSING_HOUR_DRIFT",
            "S4A_DISPUTED_COMPLETE_SET_MERGE",
        ],
        "enable_graduated_early_tp_recycling": True,
        "enable_bucket2_complement_merge_exit": True,
        "bucket2_complement_merge_min_relayer_quota": 5,
        "bucket2_complement_merge_taker_net_advantage_usd": 0.01,
        "barbell_disable_mtm_stop_loss_short_tte_hours": 48.0,
        "barbell_crypto_convex_max_tte_days": 2.0,
        "barbell_enforce_maker_only_bucket2": True,
        "graduated_early_tp_min_roi": 0.35,
        "graduated_early_tp_min_gain_px": 0.06,
        "graduated_early_tp_fair_edge_margin": 0.02,
        "graduated_post_early_tp_lockout_sec": 1800.0,
        "graduated_early_tp_reentry_min_wait_sec": 900.0,
        "graduated_early_tp_reentry_min_pullback_px": 0.03,
        "graduated_kelly_mult": 0.50,
        "graduated_kelly_corr_rho": 0.50,
        "graduated_kelly_edge_shrinkage": 0.85,
        "graduated_ignore_shadow_suggested_notional_cap": True,
    })
    if rb_overrides:
        rb.update(rb_overrides)
    h = types.SimpleNamespace(
        dry_run=bool(dry_run),
        executor=ex,
        _state_save_lock=threading.RLock(),
        holistic_config={"riskless_boxes": rb},
        config={"riskless_boxes": rb},
        _riskless_boxes_cfg=dict(rb),
        risk_config={"riskless_boxes": dict(rb)},
        strategy_config={"riskless_boxes": dict(rb)},
        live_bankroll=float(cash),
        _last_known_collateral=float(cash),
        total_account_equity=float(nav),
        reconciled_nav_usd=float(nav),
        active_positions={},
        closed_positions=list(closed or []),
        closed_positions_history=list(closed or []),
        pending_entry_intents={},
        redeemed_tx_hashes=[],
        redeemed_tx_consumed_usd={},
        _ws_books={},
        _grad_tourn_active_quotes=dict(quotes or {}),
        _grad_tourn_open_positions=dict(positions or {}),
        _grad_tourn_hydrated=True,
        _grad_tourn_seen={},
        _grad_tourn_early_exit_lockout={},
        risk_controller=types.SimpleNamespace(record_trade_pnl=lambda *a, **k: None),
        save_state=lambda: None,
        _evict_graduated_open_position=lambda tid, pos=None: None,
        _consolidate_dominance_box_close=lambda tid, pos, c, f, pnl, r, w: (False, pnl),
        _consolidate_r0_graduated_box_redemption=lambda tid, pos, c, f, pnl, ws, es: (False, pnl),
        _try_reconcile_already_redeemed_resurrected_receivable=lambda *a, **k: False,
        _has_authoritative_redeemed_close=lambda *a, **k: False,
        record_fill_and_update_position=PolymarketLiveHarvester.record_fill_and_update_position,
        calculate_realized_cash_pnl=PolymarketLiveHarvester.calculate_realized_cash_pnl,
    )
    h.confirm_onchain_redemption = types.MethodType(PolymarketLiveHarvester.confirm_onchain_redemption, h)
    return h


class TestPCL179V2ComplementMergeSettlementAndP1Velocity(unittest.TestCase):
    def test_01_gtrn_comp_pending_intent_exempt_from_global_halt_and_sync_family(self) -> None:
        now_f = 1_797_282_000.0
        comp_intent = {
            "trade_id": "GTRN_COMP_7808006",
            "order_id": "0xcomp1",
            "market_id": "7808006",
            "strategy_family": "GRADUATED_TOURNAMENT",
            "box_type": "COMPLETE_SET",
            "sleeve": "C1_BINARY_COMPLETE_SET",
            "is_complement_tp_exit": True,
            "notional_usd": 6.60,
        }
        self.assertTrue(PolymarketLiveHarvester._is_lp2a_dual_buy_intent(comp_intent))
        self.assertTrue(PolymarketLiveHarvester._is_lp2a_dual_buy_intent({"is_complement_tp_exit": True}))
        self.assertTrue(PolymarketLiveHarvester._is_lp2a_dual_buy_intent({"trade_id": "GTRN_COMP_999"}))
        self.assertFalse(PolymarketLiveHarvester._is_lp2a_dual_buy_intent({"trade_id": "ROGUE_123", "box_type": "COMPLETE_SET"}))

        h = types.SimpleNamespace(
            dry_run=True,
            executor=None,
            risk_halt=False,
            global_halt_reasons=[],
            reconciliation_required=False,
            pending_entry_intents={"GTRN_COMP_7808006": comp_intent},
            active_positions={},
            _reconcile_failed=False,
            _active_maker_anchor_keys=set(),
            _active_phase3a_trade_ids=set(),
            _active_directional_trade_ids=set(),
            _is_lp2a_dual_buy_intent=PolymarketLiveHarvester._is_lp2a_dual_buy_intent,
            _is_active_supervised_lp2b_paired_bid=lambda k, v: False,
            _is_active_supervised_c1_complement_intent=lambda k, v, t: False,
            _reconciling_market_ids=lambda: set(),
            save_state=lambda: None,
        )
        h._global_halt_reasons = types.MethodType(PolymarketLiveHarvester._global_halt_reasons, h)
        PolymarketLiveHarvester._refresh_global_halt(h)
        self.assertFalse(h.risk_halt)
        self.assertEqual(h.global_halt_reasons, [])

        # Fail-closed sanity: an actual unsupervised intent MUST still halt!
        h.pending_entry_intents["UNSUPERVISED_ORPHAN_1"] = {"box_type": "COMPLETE_SET", "notional_usd": 5.0}
        PolymarketLiveHarvester._refresh_global_halt(h)
        self.assertTrue(h.risk_halt)
        self.assertTrue(any("UNSUPERVISED_ORPHAN_1" in r for r in h.global_halt_reasons))

        # Mirror sync stamps strategy_family="GRADUATED_TOURNAMENT" on GTRN_COMP_*
        ex = _StubPCL179Exec(dry_run=True)
        hm = _make_harvester(ex, dry_run=True)
        positions = {
            "7808006": {
                "slot_id": "GTRN_7808006",
                "market_id": "7808006",
                "condition_id": V1_CID_STANDARD,
                "token_id": "111",
                "opp_token_id": "222",
                "shares": 12.0,
                "entry_px": 0.38,
                "cost_usd": 4.56,
                "exit_order_status": "RESTING_TP_COMPLEMENT_MAKER",
                "_tp_comp_buy_order_id": "OID_COMP_1",
                "_tp_comp_buy_px": 0.55,
                "_tp_comp_order_shares": 12.0,
                "_tp_comp_booked_shares": 0.0,
            }
        }
        _sync_graduated_state_mirrors(hm, {}, positions, now_f)
        self.assertIn("GTRN_COMP_7808006", hm.pending_entry_intents)
        self.assertEqual(hm.pending_entry_intents["GTRN_COMP_7808006"]["strategy_family"], "GRADUATED_TOURNAMENT")
        self.assertTrue(hm.pending_entry_intents["GTRN_COMP_7808006"]["is_complement_tp_exit"])

    def test_02_protocol_v2_complement_merge_router_fails_closed_to_zero_fee_sell(self) -> None:
        self.assertTrue(_is_protocol_v2_position_manager_market({"order_version": 3}, V1_CID_STANDARD))
        self.assertTrue(_is_protocol_v2_position_manager_market({"market_version": "V2_POSITION"}, V1_CID_STANDARD))
        self.assertTrue(_is_protocol_v2_position_manager_market({"order_version": 2}, V2_CID_7808006))
        self.assertFalse(_is_protocol_v2_position_manager_market({"order_version": 2}, V1_CID_STANDARD))

        now_f = 1_797_282_000.0
        ex = _StubPCL179Exec(dry_run=True, merge_ok=True, supports_v2_merge=False)
        ex.rest_books["101"] = _book(0.54, 0.55, now_f)
        ex.rest_books["202"] = _book(0.44, 0.45, now_f)
        pos_v2 = {
            "slot_id": "GTRN_7808006",
            "market_id": "7808006",
            "condition_id": V2_CID_7808006,
            "token_id": "101",
            "opp_token_id": "202",
            "side": "YES",
            "shares": 12.0,
            "entry_px": 0.38,
            "cost_usd": 4.56,
            "entry_ts": now_f - 1800.0,
            "end_ts": now_f + 7200.0,
            "neg_risk": False,
            "order_version": 3,
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
        }
        h = _make_harvester(ex, dry_run=True, positions={"7808006": copy.deepcopy(pos_v2)})
        own_bk = normalize_l2_book(ex.rest_books["101"])
        actions_direct = []
        handled, dirty = _try_bucket2_complement_merge_router(
            h,
            ex,
            mid="7808006",
            pos=h._grad_tourn_open_positions["7808006"],
            quotes={},
            positions=h._grad_tourn_open_positions,
            tp_cancel_cd={},
            v8_cfg=h._riskless_boxes_cfg,
            own_book=own_bk,
            tp_sell_px=0.45,
            tp_reason="EARLY_TP_FAIR_CONVERGED",
            get_norm_book_fn=lambda t, o=None: (normalize_l2_book(ex.rest_books[t]), False),
            step_raw_books={},
            pledged_partner_toks=set(),
            allow_subpath_b=True,
            meta_fetcher=None,
            custom_meta_fetcher=None,
            now_f=now_f,
            actions=actions_direct,
        )
        self.assertFalse(handled)
        self.assertFalse(dirty)
        self.assertEqual(len(ex.snipe_calls), 0)
        self.assertEqual(len(ex.maker_entries), 0)

        # Full orchestrator step MUST route V2 EARLY_TP cleanly to 0%-fee SELL instead of complement buy!
        with tempfile.TemporaryDirectory() as td:
            fp_path = Path(td) / "fair_probs.json"
            fp_path.write_text(json.dumps({"ts": now_f, "markets": {"7808006": {"p_yes": 0.55}}}), encoding="utf-8")
            step_v14_graduated_tournament_orchestrator(
                h,
                now_ts=now_f,
                signals_override=[],
                fair_probs_path=fp_path,
                meta_fetcher=lambda mid: {},
            )
        self.assertEqual(len(ex.posted_exits), 1)
        self.assertEqual(len(ex.maker_entries), 0)
        self.assertEqual(h._grad_tourn_open_positions["7808006"]["exit_order_status"], "RESTING_TP_MAKER")

    def test_03_live_v2_pending_comp_merge_skips_rpc_and_v1_exponential_backoff(self) -> None:
        now_f = 1_797_282_000.0
        # Part A: Live Protocol V2 7808006 replay -> ZERO legacy V1 CTF merge calls across 5 ticks!
        ex_v2 = _StubPCL179Exec(dry_run=False, merge_ok=False, supports_v2_merge=False)
        ex_v2.rest_books["101"] = _book(0.45, 0.46, now_f)
        ex_v2.rest_books["202"] = _book(0.54, 0.55, now_f)
        pos_7808006 = {
            "slot_id": "GTRN_7808006",
            "market_id": "7808006",
            "condition_id": V2_CID_7808006,
            "token_id": "101",
            "opp_token_id": "202",
            "side": "YES",
            "shares": 12.0,
            "entry_px": 0.38,
            "cost_usd": 4.56,
            "raw_notional_usd": 4.56,
            "entry_ts": now_f - 3600.0,
            "end_ts": now_f + 28800.0,
            "neg_risk": False,
            "order_version": 3,
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "_pending_comp_merge_shares": 12.0,
            "_comp_cost_usd": 6.60,
            "_comp_raw_cash_usd": 6.60,
            "_comp_fee_usd": 0.0,
        }
        h_v2 = _make_harvester(ex_v2, dry_run=False, positions={"7808006": pos_7808006})
        for step_i in range(5):
            t_i = now_f + step_i * 2.5
            ex_v2.rest_books["101"]["_ws_ts"] = t_i
            ex_v2.rest_books["202"]["_ws_ts"] = t_i
            step_v14_graduated_tournament_orchestrator(
                h_v2, now_ts=t_i, signals_override=[], meta_fetcher=lambda mid: {}
            )
        self.assertEqual(len(ex_v2.merge_calls), 0)
        p_after = h_v2._grad_tourn_open_positions["7808006"]
        self.assertTrue(p_after.get("_comp_merge_v2_hold_to_settlement"))
        self.assertTrue(p_after.get("_comp_merge_v2_hold_logged"))
        self.assertGreaterEqual(float(p_after.get("_comp_merge_next_retry_ts", 0.0)), now_f + 3599.0)
        self.assertIn("GTRN_7808006_COMP_PEND", h_v2.active_positions)

        # Part B: Live V1 transient failure -> exponential backoff 60s -> 120s -> 240s -> 300s!
        ex_v1 = _StubPCL179Exec(dry_run=False, merge_ok=False)
        ex_v1.rest_books["301"] = _book(0.45, 0.46, now_f)
        pos_v1 = {
            "slot_id": "GTRN_900001",
            "market_id": "900001",
            "condition_id": V1_CID_STANDARD,
            "token_id": "301",
            "opp_token_id": "302",
            "side": "YES",
            "shares": 10.0,
            "entry_px": 0.40,
            "cost_usd": 4.00,
            "entry_ts": now_f - 1800.0,
            "end_ts": now_f + 28800.0,
            "neg_risk": False,
            "order_version": 2,
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "_pending_comp_merge_shares": 10.0,
            "_comp_cost_usd": 5.40,
            "_comp_raw_cash_usd": 5.40,
            "_comp_fee_usd": 0.0,
        }
        h_v1 = _make_harvester(ex_v1, dry_run=False, positions={"900001": pos_v1})
        # t+0: attempt 1 -> backoff 60s
        step_v14_graduated_tournament_orchestrator(h_v1, now_ts=now_f, signals_override=[], meta_fetcher=lambda mid: {})
        self.assertEqual(len(ex_v1.merge_calls), 1)
        self.assertAlmostEqual(h_v1._grad_tourn_open_positions["900001"]["_comp_merge_next_retry_ts"], now_f + 60.0, places=2)
        # t+30s: still in backoff -> 0 new calls
        ex_v1.rest_books["301"]["_ws_ts"] = now_f + 30.0
        step_v14_graduated_tournament_orchestrator(h_v1, now_ts=now_f + 30.0, signals_override=[], meta_fetcher=lambda mid: {})
        self.assertEqual(len(ex_v1.merge_calls), 1)
        # t+61s: attempt 2 -> backoff 120s
        ex_v1.rest_books["301"]["_ws_ts"] = now_f + 61.0
        step_v14_graduated_tournament_orchestrator(h_v1, now_ts=now_f + 61.0, signals_override=[], meta_fetcher=lambda mid: {})
        self.assertEqual(len(ex_v1.merge_calls), 2)
        self.assertAlmostEqual(h_v1._grad_tourn_open_positions["900001"]["_comp_merge_next_retry_ts"], now_f + 61.0 + 120.0, places=2)
        # t+182s: attempt 3 -> backoff 240s
        ex_v1.rest_books["301"]["_ws_ts"] = now_f + 182.0
        step_v14_graduated_tournament_orchestrator(h_v1, now_ts=now_f + 182.0, signals_override=[], meta_fetcher=lambda mid: {})
        self.assertEqual(len(ex_v1.merge_calls), 3)
        self.assertAlmostEqual(h_v1._grad_tourn_open_positions["900001"]["_comp_merge_next_retry_ts"], now_f + 182.0 + 240.0, places=2)
        # t+423s: attempt 4 -> capped at 300s
        ex_v1.rest_books["301"]["_ws_ts"] = now_f + 423.0
        step_v14_graduated_tournament_orchestrator(h_v1, now_ts=now_f + 423.0, signals_override=[], meta_fetcher=lambda mid: {})
        self.assertEqual(len(ex_v1.merge_calls), 4)
        self.assertAlmostEqual(h_v1._grad_tourn_open_positions["900001"]["_comp_merge_next_retry_ts"], now_f + 423.0 + 300.0, places=2)

    def test_04_phase1_terminal_settlement_pending_comp_merge_all_outcomes(self) -> None:
        now_f = 1_797_282_000.0
        base_7808006 = {
            "slot_id": "GTRN_7808006",
            "market_id": "7808006",
            "condition_id": V2_CID_7808006,
            "token_id": "101",
            "opp_token_id": "202",
            "side": "YES",
            "shares": 12.0,
            "entry_px": 0.38,
            "cost_usd": 4.56,
            "raw_notional_usd": 4.56,
            "entry_fee_cash_usd": 0.0,
            "fee_usd": 0.0,
            "entry_ts": now_f - 7200.0,
            "end_ts": now_f - 60.0,
            "neg_risk": False,
            "order_version": 3,
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "_pending_comp_merge_shares": 12.0,
            "_comp_cost_usd": 6.60,
            "_comp_raw_cash_usd": 6.60,
            "_comp_fee_usd": 0.0,
        }
        meta_no_wins = lambda mid: {
            "umaResolutionStatus": "resolved",
            "closed": True,
            "outcomes": '["Yes", "No"]',
            "outcomePrices": '["0", "1"]',
        }
        meta_yes_wins = lambda mid: {
            "umaResolutionStatus": "resolved",
            "closed": True,
            "outcomes": '["Yes", "No"]',
            "outcomePrices": '["1", "0"]',
        }
        meta_void = lambda mid: {
            "umaResolutionStatus": "resolved",
            "closed": True,
            "outcomes": '["Yes", "No"]',
            "outcomePrices": '["0.5", "0.5"]',
        }

        # (a) Exact 7808006 live replay: orig=YES loses, opp=NO wins -> AWAITING_REDEMPTION on NO -> +$0.84 PnL!
        ex_a = _StubPCL179Exec(dry_run=False, merge_ok=False)
        ex_a.erc1155_balances["202"] = 12.0
        h_a = _make_harvester(ex_a, dry_run=False, positions={"7808006": copy.deepcopy(base_7808006)})
        step_v14_graduated_tournament_orchestrator(h_a, now_ts=now_f, signals_override=[], meta_fetcher=meta_no_wins)
        self.assertNotIn("GTRN_7808006_COMP_PEND", h_a.active_positions)
        self.assertIn("GTRN_7808006", h_a.active_positions)
        act_a = h_a.active_positions["GTRN_7808006"]
        self.assertEqual(act_a["status"], "AWAITING_REDEMPTION")
        self.assertEqual(act_a["token_id"], "202")
        self.assertEqual(act_a["side"], "NO")
        self.assertAlmostEqual(float(act_a["shares"]), 12.0, places=4)
        self.assertAlmostEqual(float(act_a["winning_shares_held"]), 12.0, places=4)
        self.assertAlmostEqual(float(act_a["cost_usd"]), 11.16, places=4)
        self.assertAlmostEqual(float(act_a["notional_usd"]), 11.16, places=4)

        # Verify PAAAccountant sees ZERO discrepancy while 12 NO shares sit on-chain awaiting V2 payout
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            db = PAATaskDB(td_p / "paa.db")
            bm = BudgetManager(db, {"budget": {"monthly_hard_cap_usd": 50.0}})
            acc = PAAAccountant(
                db,
                bm,
                data_dir=td_p,
                autonomy_cfg={"monitoring": {"accounting_discrepancy_threshold_usd": 0.001, "accounting_share_tolerance": 0.001}},
            )
            (td_p / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 100.0, "active_positions": h_a.active_positions}),
                encoding="utf-8",
            )
            ok_acc, disc_acc, anom_acc = acc.verify_accounting_integrity(
                {
                    "free_cash_pusd": 100.0,
                    "open_positions": [
                        {
                            "trade_id": "GTRN_7808006",
                            "token_id": "202",
                            "shares_ledger": 12.0,
                            "shares_onchain": 12.0,
                            "best_bid": 1.0,
                            "status": "AWAITING_REDEMPTION",
                            "exit_order_status": "AWAITING_REDEMPTION",
                        }
                    ],
                },
                state_override={"live_bankroll": 100.0, "active_positions": h_a.active_positions},
            )
            self.assertTrue(ok_acc, f"Unexpected accounting anomalies: {anom_acc}")
            self.assertAlmostEqual(disc_acc, 0.0, places=4)

        # Once V2 auto-redeems winning NO shares -> balance drops to 0.0 -> confirm_onchain_redemption closes at +$0.84!
        ex_a.erc1155_balances["202"] = 0.0
        confirmed = h_a.confirm_onchain_redemption("GTRN_7808006")
        self.assertTrue(confirmed)
        self.assertNotIn("GTRN_7808006", h_a.active_positions)
        self.assertEqual(len(h_a.closed_positions), 1)
        self.assertTrue(h_a.closed_positions[0]["won"])
        self.assertAlmostEqual(float(h_a.closed_positions[0]["net_pnl_usd"]), 0.84, places=2)

        # (b) YES wins (dry_run=True): consolidates onto orig_tok with +$0.84 PnL
        ex_b = _StubPCL179Exec(dry_run=True)
        h_b = _make_harvester(ex_b, dry_run=True, positions={"7808006": copy.deepcopy(base_7808006)})
        step_v14_graduated_tournament_orchestrator(h_b, now_ts=now_f, signals_override=[], meta_fetcher=meta_yes_wins)
        self.assertEqual(len(h_b._grad_tourn_open_positions), 0)
        self.assertEqual(h_b.closed_positions[-1]["close_reason"], "GRAD_TOURN:EARLY_TP_COMPLEMENT_SETTLED")
        self.assertAlmostEqual(float(h_b.closed_positions[-1]["net_pnl_usd"]), 0.84, places=4)

        # (c) Partial pair (12 YES @ $4.56 + 6 NO @ $3.30) when NO wins -> 6*1.0 - 7.86 = -$1.86
        ex_c = _StubPCL179Exec(dry_run=True)
        pos_c = {**copy.deepcopy(base_7808006), "slot_id": "GTRN_7808007", "market_id": "7808007", "_pending_comp_merge_shares": 6.0, "_comp_cost_usd": 3.30, "_comp_raw_cash_usd": 3.30}
        h_c = _make_harvester(ex_c, dry_run=True, positions={"7808007": pos_c})
        step_v14_graduated_tournament_orchestrator(h_c, now_ts=now_f, signals_override=[], meta_fetcher=meta_no_wins)
        self.assertEqual(len(h_c._grad_tourn_open_positions), 0)
        self.assertAlmostEqual(float(h_c.closed_positions[-1]["net_pnl_usd"]), -1.86, places=4)

        # (d) 50-50 void on partial pair (12 YES @ $4.56 + 6 NO @ $3.30) -> 6*1.0 + 6*0.5 - 7.86 = +$1.14
        ex_d = _StubPCL179Exec(dry_run=True)
        pos_d = {**copy.deepcopy(base_7808006), "slot_id": "GTRN_7808008", "market_id": "7808008", "_pending_comp_merge_shares": 6.0, "_comp_cost_usd": 3.30, "_comp_raw_cash_usd": 3.30}
        h_d = _make_harvester(ex_d, dry_run=True, positions={"7808008": pos_d})
        step_v14_graduated_tournament_orchestrator(h_d, now_ts=now_f, signals_override=[], meta_fetcher=meta_void)
        self.assertEqual(len(h_d._grad_tourn_open_positions), 0)
        self.assertAlmostEqual(float(h_d.closed_positions[-1]["net_pnl_usd"]), 1.14, places=4)

    def test_05_smart_early_tp_reentry_pullback_bypass_and_salvage_fail_closed(self) -> None:
        t0 = 1_797_282_000.0
        h = types.SimpleNamespace(
            _grad_tourn_early_exit_lockout={},
            closed_positions=[],
            closed_positions_history=[],
        )
        _record_early_exit_lockout(h, "M_TP", "YES", t0, lockout_sec=1800.0, is_profitable_early_tp=True, exit_px=0.45)

        # < 15m (600s): blocked even with huge pullback
        self.assertTrue(
            _is_locked_out_after_early_exit(
                h, "M_TP", "YES", t0 + 600.0,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.35, pullback_min_wait_sec=900.0, pullback_min_px=0.03,
            )
        )
        # >= 15m (1000s) but only 2c pullback (0.43 > 0.42): still blocked!
        self.assertTrue(
            _is_locked_out_after_early_exit(
                h, "M_TP", "YES", t0 + 1000.0,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.43, pullback_min_wait_sec=900.0, pullback_min_px=0.03,
            )
        )
        # >= 15m (1000s) with 3c pullback (0.42 <= 0.45 - 0.03): UNLOCKED!
        self.assertFalse(
            _is_locked_out_after_early_exit(
                h, "M_TP", "YES", t0 + 1000.0,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.42, pullback_min_wait_sec=900.0, pullback_min_px=0.03,
            )
        )
        # >= 30m (1805s): unlocked even without pullback
        self.assertFalse(
            _is_locked_out_after_early_exit(
                h, "M_TP", "YES", t0 + 1805.0,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.46, pullback_min_wait_sec=900.0, pullback_min_px=0.03,
            )
        )

        # Restart durability via closed_positions: SALVAGE within 24h MUST block even if newer EARLY_TP qualifies!
        h._grad_tourn_early_exit_lockout.clear()
        h.closed_positions = [
            {
                "market_id": "M_MIX",
                "side": "YES",
                "close_reason": "NEG_EV_SALVAGE_TAKER",
                "closed_at_ts": t0 - 36000.0,  # 10h ago (< 24h salvage lockout)
                "exit_price": 0.30,
            },
            {
                "market_id": "M_MIX",
                "side": "YES",
                "close_reason": "EARLY_TP_MAKER_FILLED",
                "closed_at_ts": t0,
                "exit_price": 0.45,
            },
        ]
        self.assertTrue(
            _is_locked_out_after_early_exit(
                h, "M_MIX", "YES", t0 + 1200.0,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.35, pullback_min_wait_sec=900.0, pullback_min_px=0.03,
            )
        )

        # Pure profitable EARLY_TP in closed_positions after restart allows >=15m + >=3c pullback, still blocks <3c
        h.closed_positions = [
            {
                "market_id": "M_RESTART_TP",
                "side": "YES",
                "close_reason": "EARLY_TP_MAKER_FILLED",
                "closed_at_ts": t0,
                "exit_price": 0.45,
                "net_pnl_usd": 0.72,
                "won": True,
            }
        ]
        self.assertFalse(
            _is_locked_out_after_early_exit(
                h, "M_RESTART_TP", "YES", t0 + 1000.0,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.41, pullback_min_wait_sec=900.0, pullback_min_px=0.03,
            )
        )
        self.assertTrue(
            _is_locked_out_after_early_exit(
                h, "M_RESTART_TP", "YES", t0 + 1000.0,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.44, pullback_min_wait_sec=900.0, pullback_min_px=0.03,
            )
        )

    def test_06_direction_aware_kelly_and_hedged_pending_comp_merge_scenario_wall(self) -> None:
        now_f = 1_797_282_000.0
        rb = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
        rb["barbell_net_delta_crypto_cap_usd"] = 200.0
        rb["barbell_net_delta_crypto_cap_nav_pct"] = 0.16
        rb["non_r0_max_per_factor_direction_usd"] = 200.0
        rb["non_r0_max_per_factor_direction_nav_pct"] = 0.16
        # Part A: Scenario Wall exempts 100%-paired PENDING_COMPLEMENT_MERGE + _COMP_PEND mirror, NOT partial pairs!
        rec_full = {
            "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "YES",
            "asset": "ETH",
            "title": "Will ETH dip to $1,400 on Dec 14?",
            "shares": 12.0,
            "notional_usd": 4.56,
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "_pending_comp_merge_shares": 12.0,
        }
        rec_comp_mirror = {
            "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "NO",
            "asset": "ETH",
            "title": "Will ETH dip to $1,400 on Dec 14?",
            "shares": 12.0,
            "notional_usd": 6.60,
            "is_pending_comp_merge_leg": True,
        }
        rec_partial = {
            "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "YES",
            "asset": "ETH",
            "title": "Will ETH dip to $1,400 on Dec 14?",
            "shares": 12.0,
            "notional_usd": 4.56,
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "_pending_comp_merge_shares": 6.0,
        }
        self.assertTrue(_is_hedged_pending_comp_merge_rec(rec_full))
        self.assertTrue(_is_hedged_pending_comp_merge_rec(rec_comp_mirror))
        self.assertFalse(_is_hedged_pending_comp_merge_rec(rec_partial))

        # At $120 NAV, 16% crypto net-delta cap = $19.20.
        # Put $16 DOWN live exposure + $11.16 fully-hedged PENDING_COMPLEMENT_MERGE (4.56 + 6.60):
        # Adding $3.00 DOWN -> $19.00 <= $19.20 ALLOWED because hedged pair is excluded!
        harv_sw = types.SimpleNamespace(
            total_account_equity=120.0,
            live_bankroll=120.0,
            closed_positions_history=[],
            active_positions={
                "p_dn1": {"sleeve": "BARBELL_T4C_DERIBIT_SKEW", "side": "YES", "asset": "BTC", "title": "Will BTC dip to $58,000?", "notional_usd": 16.0},
                "GTRN_7808006": rec_full,
                "GTRN_7808006_COMP_PEND": rec_comp_mirror,
            },
            pending_entry_intents={},
        )
        cand_dn = {"side": "YES", "asset": "SOL", "title": "Will SOL dip to $75?"}
        veto_hedged = evaluate_pretrade_correlated_scenario_wall(
            harv_sw, rb, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=cand_dn, candidate_notional_usd=3.0, now_ts=now_f
        )
        self.assertIsNone(veto_hedged, f"Fully hedged PENDING_COMPLEMENT_MERGE should not consume Scenario Wall: {veto_hedged}")

        # Replace full pair with partial pair ($4.56 DOWN exposure -> $16 + $4.56 + $3.00 = $23.56 > $19.20 -> VETOED!)
        harv_sw.active_positions = {
            "p_dn1": {"sleeve": "BARBELL_T4C_DERIBIT_SKEW", "side": "YES", "asset": "BTC", "title": "Will BTC dip to $58,000?", "notional_usd": 16.0},
            "GTRN_7808006": rec_partial,
        }
        veto_partial = evaluate_pretrade_correlated_scenario_wall(
            harv_sw, rb, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=cand_dn, candidate_notional_usd=3.0, now_ts=now_f
        )
        self.assertIsNotNone(veto_partial)

        # Part B: Direction-aware Correlated Kelly — +delta UP hedge gets FULL clip despite 3 open -delta DOWN positions!
        ex = _StubPCL179Exec(dry_run=True)
        ex.rest_books["501"] = _book(0.40, 0.42, now_f)
        ex.rest_books["502"] = _book(0.40, 0.42, now_f)
        open_dn_positions = {}
        for idx_d in range(3):
            mid_d = f"8800{idx_d}"
            open_dn_positions[mid_d] = {
                "slot_id": f"GTRN_{mid_d}",
                "market_id": mid_d,
                "token_id": f"990{idx_d}",
                "side": "YES",
                "asset": "BTC",
                "question": f"Will BTC dip to ${55000 + idx_d * 1000} on Dec 16?",
                "macro_factor": "CRYPTO_BETA",
                "macro_direction": "DOWN",
                "shares": 10.0,
                "entry_px": 0.40,
                "cost_usd": 4.0,
                "entry_ts": now_f - 600.0,
                "end_ts": now_f + 86400.0,
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            }
        open_dn_positions["7808006"] = {
            "slot_id": "GTRN_7808006",
            "market_id": "7808006",
            "token_id": "9999",
            "opp_token_id": "9998",
            "side": "YES",
            "asset": "ETH",
            "question": "Will ETH dip to $1,400 on Dec 14?",
            "macro_factor": "CRYPTO_BETA",
            "macro_direction": "DOWN",
            "shares": 12.0,
            "entry_px": 0.38,
            "cost_usd": 4.56,
            "entry_ts": now_f - 3600.0,
            "end_ts": now_f + 14400.0,
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "_pending_comp_merge_shares": 12.0,
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
        }
        promoted = {
            "T4C_MIDRANGE_DERIBIT_IV_SKEW": {
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "source": "BARBELL",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "max_nav_pct": 0.09,
            }
        }
        rb_kelly = {
            "barbell_max_open_slots": 12,
            "barbell_track_nav_pct_overrides": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.09},
            "non_r0_max_per_factor_direction_usd": 200.0,
            "barbell_net_delta_crypto_cap_nav_pct": 0.45,
            "barbell_max_open_nav_pct": 0.45,
            "non_r0_max_total_open_exposure_nav_pct": 0.45,
            "graduated_kelly_min_nav_pct_default": 0.01,
            "graduated_kelly_min_nav_pct_overrides": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.01},
        }
        h_up = _make_harvester(ex, dry_run=True, rb_overrides=rb_kelly, positions=copy.deepcopy(open_dn_positions))
        sig_up = {
            "signal_id": "SIG_UP_1",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "source": "BARBELL",
            "market_id": "881001",
            "condition_id": V1_CID_STANDARD,
            "token_id": "501",
            "opp_token_id": "501_opp",
            "side": "YES",
            "asset": "ETH",
            "question": "Will ETH hit $2,600 on Dec 16?",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.41,
            "p_side_model": 0.52,
            "net_edge_bps": 1100.0,
            "end_ts": now_f + 40.0 * 3600.0,
            "ts": now_f,
        }
        step_v14_graduated_tournament_orchestrator(
            h_up, now_ts=now_f, signals_override=[sig_up], meta_fetcher=lambda mid: {}
        )
        self.assertEqual(len(ex.maker_entries), 1)
        up_notional = float(ex.maker_entries[0]["notional_usd"])

        # Candidate 2: Same-direction DOWN (-delta stack) with identical edge -> shrunk by 1/(1 + 0.5*3) = 0.40x!
        ex2 = _StubPCL179Exec(dry_run=True)
        ex2.rest_books["502"] = _book(0.40, 0.42, now_f)
        h_dn = _make_harvester(ex2, dry_run=True, rb_overrides=rb_kelly, positions=copy.deepcopy(open_dn_positions))
        sig_dn = {
            **dict(sig_up),
            "signal_id": "SIG_DN_1",
            "market_id": "881002",
            "token_id": "502",
            "opp_token_id": "502_opp",
            "question": "Will ETH dip to $1,900 on Dec 16?",
        }
        step_v14_graduated_tournament_orchestrator(
            h_dn, now_ts=now_f, signals_override=[sig_dn], meta_fetcher=lambda mid: {}
        )
        self.assertEqual(len(ex2.maker_entries), 1)
        dn_notional = float(ex2.maker_entries[0]["notional_usd"])
        # UP (+delta hedge) MUST receive strictly larger Kelly clip than same-direction DOWN stack!
        self.assertGreater(up_notional, dn_notional * 1.45)

    def test_07_governance_config_t4c_2d_tte_and_permission_gate(self) -> None:
        cfg_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        disk_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        self.assertAlmostEqual(float(rb["barbell_crypto_convex_max_tte_days"]), 2.0, places=2)
        self.assertAlmostEqual(float(rb["barbell_disable_mtm_stop_loss_short_tte_hours"]), 48.0, places=2)
        self.assertAlmostEqual(float(rb["graduated_post_early_tp_lockout_sec"]), 1800.0, places=2)
        self.assertAlmostEqual(float(rb["graduated_early_tp_reentry_min_wait_sec"]), 900.0, places=2)
        self.assertAlmostEqual(float(rb["graduated_early_tp_reentry_min_pullback_px"]), 0.03, places=4)

        for bad_wait in (100.0, 100000.0):
            with self.assertRaises(ValueError):
                _deep_merge_validated(
                    DEFAULT_HOLISTIC_CONFIG,
                    {"riskless_boxes": {"graduated_early_tp_reentry_min_wait_sec": bad_wait}},
                )
        for bad_pb in (-0.01, 0.30):
            with self.assertRaises(ValueError):
                _deep_merge_validated(
                    DEFAULT_HOLISTIC_CONFIG,
                    {"riskless_boxes": {"graduated_early_tp_reentry_min_pullback_px": bad_pb}},
                )

        ok_env, errs_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected disk config: {errs_env}")

    def test_08_adversarial_challenge_pass_regressions(self) -> None:
        now_f = 1_797_282_000.0
        # P1-1: Stale shadow signal limit_px=0.46 after exit=0.50 MUST be blocked when live book upgrades lim_px to 0.52!
        ex1 = _StubPCL179Exec(dry_run=True)
        ex1.rest_books["601"] = _book(0.51, 0.53, now_f)  # live L1 step-in -> lim_px=0.52 (> 0.50 - 0.03)
        h1 = _make_harvester(
            ex1,
            dry_run=True,
            rb_overrides={
                "barbell_max_open_slots": 12,
                "barbell_track_nav_pct_overrides": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.09},
            },
        )
        _record_early_exit_lockout(
            h1, "882001", "YES", now_f - 1000.0, lockout_sec=1800.0, is_profitable_early_tp=True, exit_px=0.50
        )
        sig_stale_low = {
            "signal_id": "SIG_P1_1_BLK",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "source": "BARBELL",
            "market_id": "882001",
            "condition_id": V1_CID_STANDARD,
            "token_id": "601",
            "opp_token_id": "601_opp",
            "side": "YES",
            "asset": "ETH",
            "question": "Will ETH hit $2,600 on Dec 16?",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.46,  # stale low shadow signal
            "p_side_model": 0.62,
            "net_edge_bps": 1000.0,
            "end_ts": now_f + 36.0 * 3600.0,
            "ts": now_f,
        }
        step_v14_graduated_tournament_orchestrator(h1, now_ts=now_f, signals_override=[sig_stale_low], meta_fetcher=lambda mid: {})
        self.assertEqual(len(ex1.maker_entries), 0, "Live L1 upgrade to 0.52 must NOT bypass 0.50 - 0.03 pullback lockout!")

        # Conversely, stale shadow signal limit_px=0.49 MUST unlock when live book drops to lim_px=0.45 (<= 0.47)!
        ex1b = _StubPCL179Exec(dry_run=True)
        ex1b.rest_books["601"] = _book(0.44, 0.46, now_f)  # live step-in -> lim_px=0.45 <= 0.47
        h1b = _make_harvester(
            ex1b,
            dry_run=True,
            rb_overrides={
                "barbell_max_open_slots": 12,
                "barbell_track_nav_pct_overrides": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.09},
            },
        )
        _record_early_exit_lockout(
            h1b, "882001", "YES", now_f - 1000.0, lockout_sec=1800.0, is_profitable_early_tp=True, exit_px=0.50
        )
        sig_stale_hi = {**dict(sig_stale_low), "signal_id": "SIG_P1_1_OK", "limit_px": 0.49}
        step_v14_graduated_tournament_orchestrator(h1b, now_ts=now_f, signals_override=[sig_stale_hi], meta_fetcher=lambda mid: {})
        self.assertEqual(len(ex1b.maker_entries), 1, "Live drop to 0.45 <= 0.47 must unlock post-EARLY_TP re-entry!")

        # P1-2: Runner TP1 (0.38) + TP2 (0.48) must unlock at 0.44 <= 0.45 and NEVER overwrite px_map to 0.38!
        h_run = types.SimpleNamespace(
            closed_positions=[
                {"market_id": "M_RUN", "side": "YES", "close_reason": "EARLY_TP_RUNNER_TP1_FILLED", "closed_at_ts": now_f - 1400.0, "exit_price": 0.38, "net_pnl_usd": 0.40, "won": True},
                {"market_id": "M_RUN", "side": "YES", "close_reason": "EARLY_TP_MAKER_FILLED", "closed_at_ts": now_f - 1000.0, "exit_price": 0.48, "net_pnl_usd": 0.65, "won": True},
            ]
        )
        self.assertFalse(
            _is_locked_out_after_early_exit(
                h_run, "M_RUN", "YES", now_f,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.44, pullback_min_px=0.03, pullback_min_wait_sec=900.0,
            )
        )
        self.assertAlmostEqual(float(h_run.__dict__["_grad_tourn_tp_exit_px"][("M_RUN", "YES")]), 0.48, places=4)

        # P1-3: EARLY_TP_COMPLEMENT_MERGE close with exit_price=1.0 & effective_exit_price=0.45 unlocks at 0.41!
        h_cm = types.SimpleNamespace(
            closed_positions=[
                {
                    "market_id": "M_CM",
                    "side": "YES",
                    "close_reason": "GRAD_TOURN:EARLY_TP_COMPLEMENT_MERGE",
                    "closed_at_ts": now_f - 1000.0,
                    "exit_price": 1.0,
                    "effective_exit_price": 0.45,
                    "net_pnl_usd": 0.84,
                    "won": True,
                }
            ]
        )
        self.assertFalse(
            _is_locked_out_after_early_exit(
                h_cm, "M_CM", "YES", now_f,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.41, pullback_min_px=0.03, pullback_min_wait_sec=900.0,
            )
        )
        self.assertTrue(
            _is_locked_out_after_early_exit(
                h_cm, "M_CM", "YES", now_f,
                lockout_sec=86400.0, early_tp_lockout_sec=1800.0,
                candidate_px=0.44, pullback_min_px=0.03, pullback_min_wait_sec=900.0,
            )
        )

        # P1-4: Fee-bearing partial-TP position settling from PENDING_COMPLEMENT_MERGE has ZERO fee double-count!
        ex_fee = _StubPCL179Exec(dry_run=False)
        ex_fee.erc1155_balances["202"] = 0.0
        pos_fee = {
            "slot_id": "GTRN_FEE_1",
            "market_id": "7808999",
            "condition_id": V2_CID_7808006,
            "token_id": "101",
            "opp_token_id": "202",
            "side": "YES",
            "shares": 12.0,
            "entry_px": 0.38,
            "cost_usd": 4.56,
            "raw_notional_usd": 4.56,  # stale fee-inclusive raw_notional_usd after prior partial TP!
            "entry_fee_asset": "PUSD",
            "entry_fee_cash_usd": 0.20,
            "fee_usd": 0.20,
            "entry_ts": now_f - 7200.0,
            "end_ts": now_f - 60.0,
            "order_version": 3,
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            "_pending_comp_merge_shares": 12.0,
            "_comp_cost_usd": 6.90,
            "_comp_raw_cash_usd": 6.80,
            "_comp_fee_usd": 0.10,
        }
        h_fee = _make_harvester(ex_fee, dry_run=False, positions={"7808999": pos_fee})
        meta_no = lambda mid: {"umaResolutionStatus": "resolved", "closed": True, "outcomes": '["Yes","No"]', "outcomePrices": '["0","1"]'}
        step_v14_graduated_tournament_orchestrator(h_fee, now_ts=now_f, signals_override=[], meta_fetcher=meta_no)
        # True PnL = $12.00 - ($4.56 + $6.90) = +$0.54 (NOT +$0.34 from double-counting $0.20 entry fee!)
        self.assertEqual(len(h_fee.closed_positions), 1)
        self.assertAlmostEqual(float(h_fee.closed_positions[0]["net_pnl_usd"]), 0.54, places=2)

        # P2-5: 0x02... V2 NegRisk condition_id with non-zero outcome byte & _order_version_cache detection
        v2_cid_02 = "0x0298c12a112233445566778899aabbcc00000000000000000000000000000400"
        self.assertTrue(_is_protocol_v2_position_manager_market({"order_version": 2}, v2_cid_02))
        self.assertTrue(_is_protocol_v2_position_manager_market({"version": "v2"}, V1_CID_STANDARD))
        ex_ov = types.SimpleNamespace(_order_version_cache={"tok_v3": 3})
        self.assertTrue(_is_protocol_v2_position_manager_market({"token_id": "tok_v3"}, V1_CID_STANDARD, ex=ex_ov))

        # P2-6/7: AWAITING_REDEMPTION & stored UNKNOWN macro_direction cleanly handled in direction-aware Kelly
        ex_unk = _StubPCL179Exec(dry_run=True)
        ex_unk.rest_books["701"] = _book(0.40, 0.42, now_f)
        h_unk = _make_harvester(
            ex_unk,
            dry_run=True,
            nav=120.0,
            cash=100.0,
            positions={
                "890001": {
                    "slot_id": "GTRN_890001", "market_id": "890001", "token_id": "901", "side": "YES", "asset": "BTC",
                    "question": "Will BTC dip to $55,000 on Dec 16?", "macro_factor": "CRYPTO_BETA", "macro_direction": "UNKNOWN",
                    "shares": 10.0, "entry_px": 0.40, "cost_usd": 4.0, "notional_usd": 4.0, "entry_ts": now_f - 600.0,
                    "end_ts": now_f + 36.0 * 3600.0, "source": "BARBELL", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                },
                "890002": {
                    "slot_id": "GTRN_890002", "market_id": "890002", "token_id": "902", "side": "YES", "asset": "BTC",
                    "question": "Will BTC hit $80,000 on Dec 14?", "macro_factor": "CRYPTO_BETA", "macro_direction": "UP",
                    "status": "AWAITING_REDEMPTION", "shares": 10.0, "entry_px": 0.40, "cost_usd": 4.0, "notional_usd": 4.0,
                    "entry_ts": now_f - 7200.0, "end_ts": now_f - 60.0, "source": "BARBELL", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                },
            },
            rb_overrides={
                "barbell_max_open_slots": 12,
                "barbell_track_nav_pct_overrides": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.09},
            },
        )
        sig_up_clean = {
            "signal_id": "SIG_UNK_UP_1",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "source": "BARBELL",
            "market_id": "890003",
            "condition_id": V1_CID_STANDARD,
            "token_id": "701",
            "opp_token_id": "701_opp",
            "side": "YES",
            "asset": "ETH",
            "question": "Will ETH hit $2,700 on Dec 16?",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.41,
            "p_side_model": 0.52,
            "net_edge_bps": 1100.0,
            "end_ts": now_f + 36.0 * 3600.0,
            "ts": now_f,
        }
        step_v14_graduated_tournament_orchestrator(h_unk, now_ts=now_f, signals_override=[sig_up_clean], meta_fetcher=lambda mid: {})
        self.assertEqual(len(ex_unk.maker_entries), 1)
        # Neither AWAITING_REDEMPTION (resolved) nor UNKNOWN->DOWN (opposite direction) should shrink UP clip!
        self.assertGreaterEqual(float(ex_unk.maker_entries[0]["notional_usd"]), 7.50)


if __name__ == "__main__":
    unittest.main()
