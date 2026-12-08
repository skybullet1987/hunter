"""PCL-108 regression tests: inventory-backed C1 complete-set auto-merge & GTRN pledged-partner un-hedge guard."""

from __future__ import annotations

import asyncio
import os
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester  # noqa: E402
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    maybe_merge_live_complete_sets_impl,
)

CID_7472925 = "0x1cea3bf2fbcf0d8919909e902c86c7e19db01e868053c991490831f097b54538"
TOK_YES_7472925 = "47385390355273918506324603343291423294610159616934753374647367784090246034647"
TOK_NO_7472925 = "43628462062010967224279747521597551249938362064975384257086943173473915088931"


class _ExecStatus:
    SETTLED = "SETTLED"
    FILLED = "FILLED"


class _DummyLogger:
    def __init__(self) -> None:
        self.msgs: List[str] = []

    def info(self, msg: str) -> None:
        self.msgs.append(msg)

    def warning(self, msg: str) -> None:
        self.msgs.append(msg)


class _DummyRiskCtrl:
    def __init__(self) -> None:
        self.recorded: List[Tuple[float, bool]] = []

    def record_trade_pnl(self, pnl: float, *, is_non_directional: bool = False) -> None:
        self.recorded.append((float(pnl), bool(is_non_directional)))


class _MergeFakeExecutor:
    def __init__(
        self,
        *,
        merge_tx: str = "0xmerge_tx_7472925",
        collat_after: float = 70.975296,
    ) -> None:
        self.signature_type = 3
        self.merge_tx = merge_tx
        self.collat_after = collat_after
        self.merge_calls: List[Dict[str, Any]] = []
        self.client = None

    def attempt_onchain_complete_set_merge(
        self,
        condition_id: str,
        *,
        min_pairs: float = 5.0,
        max_pairs: Optional[float] = None,
        neg_risk: Optional[bool] = None,
    ) -> Optional[Tuple[str, float]]:
        self.merge_calls.append({
            "condition_id": condition_id,
            "min_pairs": min_pairs,
            "max_pairs": max_pairs,
            "neg_risk": neg_risk,
        })
        if not self.merge_tx:
            return None
        return (self.merge_tx, float(min_pairs))

    def get_collateral_balance(self, _fallback: float = 0.0) -> float:
        return self.collat_after

    def release_inventory(self, *_args: Any, **_kwargs: Any) -> None:
        pass


class _MergeFakeHarvester:
    ONCHAIN_SOURCE = "POLYGON_ONCHAIN_ERC1155"

    def __init__(
        self,
        active_positions: Dict[str, Dict[str, Any]],
        *,
        wallet_balances: Optional[Dict[str, Tuple[float, str]]] = None,
        merge_tx: str = "0xmerge_tx_7472925",
        collat_before: float = 58.975296,
        collat_after: float = 70.975296,
    ) -> None:
        self.dry_run = False
        self.executor = _MergeFakeExecutor(merge_tx=merge_tx, collat_after=collat_after)
        self.active_positions = active_positions
        self.closed_positions: List[Dict[str, Any]] = []
        self._last_known_collateral = collat_before
        self._pending_collateral_refresh = False
        self._wallet_balances = wallet_balances or {}
        self.risk_controller = _DummyRiskCtrl()
        self.save_count = 0
        self._grad_tourn_open_positions: Dict[str, Dict[str, Any]] = {}
        self._grad_tourn_tp_cancel_cd: Dict[str, float] = {}
        for tid, p in active_positions.items():
            if str(p.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT":
                mid = str(p.get("market_id") or "")
                if mid:
                    self._grad_tourn_open_positions[mid] = dict(p)

    def _wallet_token_balance(self, tok: Any) -> Tuple[float, str]:
        return self._wallet_balances.get(str(tok or ""), (0.0, "UNAVAILABLE"))

    def record_fill_and_update_position(
        self,
        pos: Dict[str, Any],
        order_id: str,
        matched_shares: float,
        taking_cash: float,
        fee_usd: float = 0.0,
        cash_is_estimated: bool = False,
    ) -> Dict[str, Any]:
        return PolymarketLiveHarvester.record_fill_and_update_position(
            pos, order_id, matched_shares, taking_cash, fee_usd, cash_is_estimated=cash_is_estimated
        )

    def _close_position(
        self,
        tid: str,
        pos: Dict[str, Any],
        status: str,
        reason: str,
        won: Optional[bool] = None,
        record_pnl: bool = True,
    ) -> float:
        cash = float(pos.get("confirmed_realized_cash", pos.get("realized_exit_cash", 0.0)) or 0.0)
        fee = float(pos.get("realized_exit_fee", 0.0) or 0.0)
        pnl = PolymarketLiveHarvester.calculate_realized_cash_pnl(pos, cash, fee) if record_pnl else 0.0
        pos["status"] = status
        pos["close_reason"] = reason
        pos["won"] = (pnl > 0.0) if won is None else bool(won)
        pos["payout_usd"] = round(cash, 4)
        pos["net_pnl_usd"] = round(pnl, 4)
        pos["remaining_shares"] = 0.0
        self.closed_positions.append(pos)
        self.active_positions.pop(tid, None)
        if record_pnl:
            self.risk_controller.record_trade_pnl(pnl, is_non_directional=True)
        return pnl

    def save_state(self) -> None:
        self.save_count += 1


def _mk_7472925_pair(*, gtrn_shares: float = 12.0, gtrn_cost: float = 3.12) -> Dict[str, Dict[str, Any]]:
    return {
        "FT_SINGLE_LEG_LOCK_LIVE_1796742919_3315d200": {
            "trade_id": "FT_SINGLE_LEG_LOCK_LIVE_1796742919_3315d200",
            "box_id": "FT_SINGLE_LEG_LOCK_LIVE_1796742919_3315d200",
            "box_partner_trade_id": "",
            "box_type": "SINGLE_LEG_LOCK",
            "sleeve": "C1_BINARY_COMPLETE_SET",
            "market_id": "7472925",
            "condition_id": CID_7472925,
            "token_id": TOK_YES_7472925,
            "target_token": "YES",
            "neg_risk": False,
            "entry_price": 0.71,
            "entry_shares": 12.0,
            "remaining_shares": 12.0,
            "filled_exit_shares": 0.0,
            "notional_usd": 8.52,
            "fee_usd": 0.0,
            "entry_fee_cash_usd": 0.0,
            "entry_fee_asset": "USDC",
            "status": "POSITION_CONFIRMED",
            "inventory_reconciled": True,
            "exit_order_id": None,
            "exit_order_status": "DETERMINISTIC_TERMINAL_HOLD",
            "inventory_backed_completion": True,
            "partner_held_token_id": TOK_NO_7472925,
            "partner_avg_cost_ps": 0.26,
        },
        "GTRN_7472925_1796718331": {
            "trade_id": "GTRN_7472925_1796718331",
            "slot_id": "GTRN_7472925_1796718331",
            "box_type": "GRADUATED_TOURNAMENT",
            "sleeve": "BARBELL_T5J_BEHAV_MAKER",
            "live_sleeve": "BARBELL_T5J_BEHAV_MAKER",
            "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
            "source": "BARBELL",
            "market_id": "7472925",
            "condition_id": CID_7472925,
            "token_id": TOK_NO_7472925,
            "side": "NO",
            "target_token": "NO",
            "neg_risk": False,
            "shares": gtrn_shares,
            "entry_shares": gtrn_shares,
            "gross_entry_shares": gtrn_shares,
            "remaining_shares": gtrn_shares,
            "entry_px": 0.26,
            "entry_price": 0.26,
            "cost_usd": gtrn_cost,
            "cost_basis_usd": gtrn_cost,
            "remaining_cost_basis": gtrn_cost,
            "collateral_usd": gtrn_cost,
            "notional_usd": gtrn_cost,
            "raw_notional_usd": gtrn_cost,
            "fee_usd": 0.0,
            "entry_fee_cash_usd": 0.0,
            "entry_fee_asset": "USDC",
            "status": "POSITION_CONFIRMED",
        },
    }


class _TpGuardFakeExec:
    def __init__(self, book: Dict[str, Any], order_status: Optional[Dict[str, Any]] = None) -> None:
        self.book = book
        self.order_status = order_status or {"status": "LIVE", "size_matched": 0.0, "price": 0.30}
        self.posted_exits: List[Dict[str, Any]] = []
        self.canceled_oids: List[str] = []
        self.released_ids: List[str] = []

    def get_market_book(self, _tok: str) -> Dict[str, Any]:
        return self.book

    def post_maker_exit_order(self, **kwargs: Any) -> Dict[str, Any]:
        self.posted_exits.append(kwargs)
        return {"success": True, "orderID": "0xnew_tp_should_not_post", "status": "LIVE"}

    def get_order_status(self, _oid: str) -> Dict[str, Any]:
        return dict(self.order_status)

    def get_order_fill_summary(self, oid: str, _tok: str = "") -> Dict[str, Any]:
        return {
            "order_id": oid,
            "status": self.order_status.get("status", "LIVE"),
            "matched": float(self.order_status.get("size_matched", 0.0)),
            "price": float(self.order_status.get("price", 0.30)),
            "is_canceled": False,
        }

    def cancel_order(self, oid: str) -> Dict[str, Any]:
        self.canceled_oids.append(oid)
        self.order_status = {"status": "CANCELED", "size_matched": 0.0, "price": 0.30}
        return {"success": True, "is_canceled": True, "status": "CANCELED"}

    def release_inventory(self, *args: Any, **kwargs: Any) -> None:
        self.released_ids.append(str(kwargs.get("reservation_id") or (args[0] if args else "")))


class TestPCL108InvCompMergeAndGtrnPledgeGuard(unittest.TestCase):
    def test_01_full_inv_comp_merge_closes_both_legs_and_syncs_gtrn_mirror(self) -> None:
        ap = _mk_7472925_pair(gtrn_shares=12.0, gtrn_cost=3.12)
        h = _MergeFakeHarvester(
            ap,
            wallet_balances={
                TOK_YES_7472925: (12.0, _MergeFakeHarvester.ONCHAIN_SOURCE),
                TOK_NO_7472925: (12.0, _MergeFakeHarvester.ONCHAIN_SOURCE),
            },
        )
        h._grad_tourn_tp_cancel_cd["7472925"] = 9999999999.0
        log = _DummyLogger()
        with patch.dict(os.environ, {"POLY_BUILDER_API_KEY": "test_key"}):
            asyncio.run(maybe_merge_live_complete_sets_impl(h, 1796748000.0, _ExecStatus, log))

        self.assertEqual(len(h.executor.merge_calls), 1)
        self.assertAlmostEqual(h.executor.merge_calls[0]["min_pairs"], 12.0, places=4)
        self.assertEqual(h.executor.merge_calls[0]["condition_id"], CID_7472925)
        self.assertEqual(h.executor.merge_calls[0]["neg_risk"], False)
        self.assertEqual(len(h.active_positions), 0)
        self.assertNotIn("7472925", h._grad_tourn_open_positions)
        self.assertNotIn("7472925", h._grad_tourn_tp_cancel_cd)
        self.assertEqual(len(h.closed_positions), 2)
        tot_payout = sum(float(c["payout_usd"]) for c in h.closed_positions)
        tot_pnl = sum(float(c["net_pnl_usd"]) for c in h.closed_positions)
        self.assertAlmostEqual(tot_payout, 12.0, places=4)
        self.assertAlmostEqual(tot_pnl, 0.36, places=2)
        self.assertTrue(all(c["won"] is True for c in h.closed_positions))
        self.assertTrue(all(c["close_reason"] == "COMPLETE_SET_ONCHAIN_MERGED" for c in h.closed_positions))
        self.assertAlmostEqual(h._last_known_collateral, 70.975296, places=6)

    def test_02_partial_inv_comp_merge_shrinks_gtrn_partner_and_records_partial_close(self) -> None:
        ap = _mk_7472925_pair(gtrn_shares=17.0, gtrn_cost=4.42)
        h = _MergeFakeHarvester(
            ap,
            wallet_balances={
                TOK_YES_7472925: (12.0, _MergeFakeHarvester.ONCHAIN_SOURCE),
                TOK_NO_7472925: (17.0, _MergeFakeHarvester.ONCHAIN_SOURCE),
            },
        )
        log = _DummyLogger()
        with patch.dict(os.environ, {"POLY_BUILDER_API_KEY": "test_key"}):
            asyncio.run(maybe_merge_live_complete_sets_impl(h, 1796748000.0, _ExecStatus, log))

        self.assertEqual(len(h.executor.merge_calls), 1)
        self.assertAlmostEqual(h.executor.merge_calls[0]["min_pairs"], 12.0, places=4)
        self.assertNotIn("FT_SINGLE_LEG_LOCK_LIVE_1796742919_3315d200", h.active_positions)
        rem_pos = h.active_positions["GTRN_7472925_1796718331"]
        self.assertAlmostEqual(rem_pos["shares"], 5.0, places=4)
        self.assertAlmostEqual(rem_pos["remaining_shares"], 5.0, places=4)
        self.assertAlmostEqual(rem_pos["cost_usd"], 1.30, places=2)
        mir_pos = h._grad_tourn_open_positions["7472925"]
        self.assertAlmostEqual(mir_pos["shares"], 5.0, places=4)
        self.assertAlmostEqual(mir_pos["cost_usd"], 1.30, places=2)
        self.assertEqual(len(h.closed_positions), 2)
        reasons = {c["close_reason"] for c in h.closed_positions}
        self.assertEqual(reasons, {"COMPLETE_SET_ONCHAIN_MERGED", "COMPLETE_SET_ONCHAIN_MERGED_PARTIAL"})
        tot_payout = sum(float(c["payout_usd"]) for c in h.closed_positions)
        self.assertAlmostEqual(tot_payout, 12.0, places=4)

    def test_03_fail_closed_when_onchain_rpc_unavailable_for_unreconciled_gtrn(self) -> None:
        ap = _mk_7472925_pair()
        h = _MergeFakeHarvester(
            ap,
            wallet_balances={
                TOK_YES_7472925: (12.0, _MergeFakeHarvester.ONCHAIN_SOURCE),
                TOK_NO_7472925: (0.0, "RPC_ERROR"),
            },
        )
        with patch.dict(os.environ, {"POLY_BUILDER_API_KEY": "test_key"}):
            asyncio.run(maybe_merge_live_complete_sets_impl(h, 1796748000.0, _ExecStatus, _DummyLogger()))
        self.assertEqual(len(h.executor.merge_calls), 0)
        self.assertEqual(len(h.active_positions), 2)

    def test_04_d001_disputed_or_delayed_pending_or_resting_exit_partner_is_skipped(self) -> None:
        wb = {
            TOK_YES_7472925: (12.0, _MergeFakeHarvester.ONCHAIN_SOURCE),
            TOK_NO_7472925: (12.0, _MergeFakeHarvester.ONCHAIN_SOURCE),
        }
        # Disputed partner (D-001)
        ap_disp = _mk_7472925_pair()
        ap_disp["GTRN_7472925_1796718331"]["umaResolutionStatus"] = "disputed"
        h_d = _MergeFakeHarvester(ap_disp, wallet_balances=wb)
        # Delayed pending exit on partner
        ap_del = _mk_7472925_pair()
        ap_del["GTRN_7472925_1796718331"]["exit_order_status"] = "SALVAGE_DELAYED_PENDING"
        h_l = _MergeFakeHarvester(ap_del, wallet_balances=wb)
        # Active resting TP exit order on GTRN partner (defers until GTRN cancels cleanly)
        ap_tp = _mk_7472925_pair()
        ap_tp["GTRN_7472925_1796718331"]["exit_order_id"] = "0xresting_tp"
        h_t = _MergeFakeHarvester(ap_tp, wallet_balances=wb)
        with patch.dict(os.environ, {"POLY_BUILDER_API_KEY": "test_key"}):
            asyncio.run(maybe_merge_live_complete_sets_impl(h_d, 1796748000.0, _ExecStatus, _DummyLogger()))
            asyncio.run(maybe_merge_live_complete_sets_impl(h_l, 1796748000.0, _ExecStatus, _DummyLogger()))
            asyncio.run(maybe_merge_live_complete_sets_impl(h_t, 1796748000.0, _ExecStatus, _DummyLogger()))
        self.assertEqual(len(h_d.executor.merge_calls), 0)
        self.assertEqual(len(h_l.executor.merge_calls), 0)
        self.assertEqual(len(h_t.executor.merge_calls), 0)

    def test_05_gtrn_pledged_partner_blocks_new_tp_and_cancels_resting_tp(self) -> None:
        now_f = 1796748000.0
        book = {
            "bids": [{"price": "0.40", "size": "50"}],
            "asks": [{"price": "0.41", "size": "50"}],
            "tick_size": "0.01",
        }
        # 5a: Blocks NEW early TP/overshoot exit (bid 0.40 >> entry 0.26 = +53.8% ROI!)
        ex_new = _TpGuardFakeExec(book)
        ap_new = _mk_7472925_pair()
        ap_new["GTRN_7472925_1796718331"]["end_ts"] = now_f + 400000.0
        h_new = SimpleNamespace(
            dry_run=True,
            executor=ex_new,
            active_positions=ap_new,
            pending_entry_intents={},
            closed_positions=[],
            live_bankroll=100.0,
            _last_known_collateral=100.0,
            rb_cfg={
                "enable_barbell_graduated_live": True,
                "enable_graduated_early_tp_recycling": True,
                "barbell_graduated_tracks": ["T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"],
                "graduated_wave1_allowed_barbell_tracks": ["T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"],
            },
            save_state=lambda: None,
        )
        with tempfile.TemporaryDirectory() as td:
            fp = pathlib.Path(td) / "fp.json"
            fp.write_text('{"updated_ts": 1796747990.0, "markets": {}}', encoding="utf-8")
            step_v14_graduated_tournament_orchestrator(
                h_new, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: {"closed": False}, fair_probs_path=fp
            )
        self.assertEqual(len(ex_new.posted_exits), 0)

        # 5b: Cancels PRE-EXISTING resting TP maker order when C1 completion pledges partner token
        ex_rst = _TpGuardFakeExec(book, order_status={"status": "LIVE", "size_matched": 0.0, "price": 0.41})
        ap_rst = _mk_7472925_pair()
        ap_rst["GTRN_7472925_1796718331"].update({
            "end_ts": now_f + 400000.0,
            "exit_order_id": "0xpreexisting_tp_oid",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.41,
            "tp_trigger_bid": 0.40,
            "tp_posted_ts": now_f - 5.0,
        })
        h_rst = SimpleNamespace(
            dry_run=True,
            executor=ex_rst,
            active_positions=ap_rst,
            pending_entry_intents={},
            closed_positions=[],
            live_bankroll=100.0,
            _last_known_collateral=100.0,
            rb_cfg=dict(h_new.rb_cfg),
            save_state=lambda: None,
        )
        with tempfile.TemporaryDirectory() as td:
            fp = pathlib.Path(td) / "fp.json"
            fp.write_text('{"updated_ts": 1796747990.0, "markets": {}}', encoding="utf-8")
            step_v14_graduated_tournament_orchestrator(
                h_rst, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: {"closed": False}, fair_probs_path=fp
            )
        self.assertIn("0xpreexisting_tp_oid", ex_rst.canceled_oids)
        self.assertEqual(len(ex_rst.posted_exits), 0)

    def test_06_pure_lf_and_manifest_registration(self) -> None:
        import scripts.deploy_polymarket_live as dpl

        rel = "tests/test_pcl108_inv_comp_merge_and_gtrn_pledge_guard.py"
        self.assertIn(rel, dpl.DEPLOY_MANIFEST)
        self.assertIn(rel, dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        for p_rel in (
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/deploy_polymarket_live.py",
            rel,
        ):
            self.assertNotIn(b"\r\n", (REPO_ROOT / p_rel).read_bytes(), f"CRLF detected in {p_rel}")


if __name__ == "__main__":
    unittest.main()
