"""PCL-174 unit tests: Race-Free Bucket-2 Complementary Complete-Set Merge Exit & S4A Hardening."""
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import asyncio
import copy
import json
import os
import tempfile
import time
import types
import unittest

from src.paa_os.accountant import PAAAccountant
from src.paa_os.budget import BudgetManager
from src.paa_os.permissions import PermissionGate
from src.paa_os.task_db import PAATaskDB
from src.polymarket_research import graduated_tournament_live_executor as gtle
from src.polymarket_research.graduated_tournament_live_executor import (
    _try_bucket2_complement_merge_router,
    compute_v2_taker_fee_per_share,
    snap_down_to_tick,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG
from src.polymarket_research.v8_profit_maximization_engines import normalize_l2_book


def _book(
    bid: float,
    ask: float,
    ts: float,
    *,
    tick: float = 0.01,
    bid_sz: float = 200.0,
    ask_sz: float = 200.0,
    neg_risk: bool = False,
):
    bk = {
        "bids": [{"price": str(bid), "size": str(bid_sz)}] if bid > 0.0 else [],
        "asks": [{"price": str(ask), "size": str(ask_sz)}] if ask > 0.0 else [],
        "tick_size": str(tick),
        "_ws_ts": ts,
    }
    if neg_risk:
        bk["neg_risk"] = True
    return bk


class _StubPCL174Exec:
    def __init__(self, *, relayer_headroom: int = 80, merge_ok: bool = True):
        self.dry_run = True
        self.is_authenticated = False
        self.relayer_v2_remaining_quota = relayer_headroom
        self.merge_ok = merge_ok
        self.merge_pairs_override = None
        self.rest_books = {}
        self.order_statuses = {}
        self.cancel_responses = {}
        self.token_neg_risk = {}
        self.fee_cache = {}
        self.snipe_responses = []
        self.snipe_calls = []
        self.maker_entries = []
        self.posted_exits = []
        self.unwind_calls = []
        self.merge_calls = []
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
        if oid_s in self.cancel_responses:
            resp = dict(self.cancel_responses[oid_s])
            if resp.get("is_canceled") or resp.get("success") or str(resp.get("status", "")).upper().startswith("CANCEL"):
                self.order_statuses[oid_s] = ("CANCELED", float(resp.get("size_matched", resp.get("matched", 0.0)) or 0.0))
            return resp
        _, prev_m = self.order_statuses.get(oid_s, ("LIVE", 0.0))
        self.order_statuses[oid_s] = ("CANCELED", prev_m)
        return {"success": True, "canceled": True, "is_canceled": True, "status": "CANCELED", "size_matched": prev_m}

    def execute_snipe_order(self, **kwargs):
        self._seq += 1
        oid = f"SNIPE_OID_{self._seq}"
        self.snipe_calls.append(dict(kwargs))
        if self.snipe_responses:
            fn_or_val = self.snipe_responses.pop(0)
            return fn_or_val(kwargs, oid) if callable(fn_or_val) else fn_or_val
        pref_bk = kwargs.get("prefetched_book")
        req_notional = float(kwargs.get("notional_usd") or 0.0)
        fr = float(kwargs.get("market_fee_rate") if kwargs.get("market_fee_rate") is not None else 0.07)
        fe = float(kwargs.get("market_fee_exponent") if kwargs.get("market_fee_exponent") is not None else 1.0)
        if isinstance(pref_bk, dict) and isinstance(pref_bk.get("asks"), list) and len(pref_bk["asks"]) >= 2:
            rem_usd = req_notional
            got_sh = 0.0
            spent_usd = 0.0
            fee_tot = 0.0
            max_ceil = float(kwargs.get("max_price_ceiling") or 0.99)
            for lv in sorted(pref_bk["asks"], key=lambda x: float(x["price"])):
                lpx = float(lv["price"])
                lsz = float(lv["size"])
                if lpx > max_ceil + 1e-9 or rem_usd <= 1e-9:
                    continue
                take_sh = min(lsz, rem_usd / lpx)
                got_sh += take_sh
                spent_usd += take_sh * lpx
                rem_usd -= take_sh * lpx
                if fr > 0.0:
                    fee_tot += take_sh * compute_v2_taker_fee_per_share(lpx, fr, fe)
            avg_px = round(spent_usd / max(1e-9, got_sh), 6) if got_sh > 0 else float(kwargs.get("target_price") or 0.50)
            return types.SimpleNamespace(
                success=(got_sh > 0.0),
                order_id=oid,
                size=round(got_sh, 4),
                price=avg_px,
                notional_usd=round(spent_usd, 6),
                fee_usd=round(fee_tot, 6),
                outcome_unknown=False,
                details={},
            )
        px = float(kwargs.get("expected_best_price") or kwargs.get("target_price") or 0.50)
        tgt_px = float(kwargs.get("target_price") or px)
        sh = round(req_notional / max(1e-6, tgt_px), 4)
        raw_not = round(sh * px, 6)
        fee_u = round(sh * compute_v2_taker_fee_per_share(px, fr, fe), 6) if fr > 0.0 else 0.0
        return types.SimpleNamespace(
            success=True,
            order_id=oid,
            size=sh,
            price=px,
            notional_usd=raw_not,
            fee_usd=fee_u,
            outcome_unknown=False,
            details={},
        )

    def post_maker_entry_order(self, **kwargs):
        self._seq += 1
        oid = f"COMP_MKR_OID_{self._seq}"
        px = float(kwargs.get("price") or 0.50)
        if "notional_usd" in kwargs:
            sh = round(float(kwargs["notional_usd"]) / max(1e-6, px), 4)
        else:
            sh = round(float(kwargs.get("size") or 0.0), 4)
        row = {**dict(kwargs), "orderID": oid, "shares": sh, "price": px}
        self.maker_entries.append(row)
        self.order_statuses[oid] = ("LIVE", 0.0)
        return {"success": True, "orderID": oid, "price": px, "shares": sh}

    def post_maker_exit_order(self, *, token_id: str, price: float, size: float, side: str = "SELL", neg_risk: bool = False):
        self._seq += 1
        oid = f"TP_SELL_OID_{self._seq}"
        row = {"orderID": oid, "token_id": token_id, "price": price, "size": size, "side": side, "neg_risk": neg_risk}
        self.posted_exits.append(row)
        self.order_statuses[oid] = ("LIVE", 0.0)
        return {"success": True, "orderID": oid, "price": price}

    def execute_unwind_order(
        self,
        *,
        token_id: str,
        size: float,
        side: str = "SELL",
        min_price: float = 0.01,
        neg_risk: bool = False,
        strict_fok: bool = False,
    ):
        self._seq += 1
        oid = f"UNW_OID_{self._seq}"
        fill_px = round(min_price + 0.01, 4)
        self.unwind_calls.append(
            {"orderID": oid, "token_id": token_id, "size": size, "side": side, "min_price": min_price, "neg_risk": neg_risk}
        )
        return {
            "success": True,
            "orderID": oid,
            "matched_size": size,
            "avg_price": fill_px,
            "taking_amount": round(size * fill_px, 6),
            "fee_usd": 0.0,
        }

    def merge_complete_set_positions(self, condition_id: str, amount_shares: float, neg_risk: bool = False):
        self._seq += 1
        tx_h = f"0xmergetx{self._seq:04d}"
        self.merge_calls.append(
            {"condition_id": str(condition_id), "amount_shares": float(amount_shares), "neg_risk": bool(neg_risk)}
        )
        if not self.merge_ok:
            return {"success": False, "merged": False, "error": "RELAYER_TRANSIENT_TIMEOUT"}
        mp = float(self.merge_pairs_override) if self.merge_pairs_override is not None else float(amount_shares)
        return {"success": True, "merged": True, "merged_pairs": mp, "tx_hash": tx_h}


def _mk_harv(ex, *, cash: float = 100.0, nav: float = 120.0, rb_cfg=None, positions=None, quotes=None, closed=None):
    base_rb = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
    base_rb.update(
        {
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
            "graduated_early_tp_min_roi": 0.35,
            "graduated_early_tp_min_gain_px": 0.06,
            "graduated_early_tp_fair_edge_margin": 0.02,
            "graduated_early_tp_near_par_bid": 0.92,
            "graduated_early_tp_quote_ttl_sec": 600.0,
            "graduated_enable_partial_tp_runner": True,
            "graduated_partial_tp_runner_tp1_frac": 0.65,
            "graduated_partial_tp_runner_max_entry_px": 0.50,
            "graduated_partial_tp_runner_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "barbell_disable_mtm_stop_loss_short_tte_hours": 0.0,
        }
    )
    if rb_cfg:
        base_rb.update(rb_cfg)

    h = types.SimpleNamespace()
    h.dry_run = True
    h.executor = ex
    h.holistic_config = {"riskless_boxes": base_rb}
    h.config = {"riskless_boxes": base_rb}
    h._riskless_boxes_cfg = dict(base_rb)
    h.risk_config = {"riskless_boxes": dict(base_rb)}
    h.strategy_config = {"riskless_boxes": dict(base_rb)}
    h.live_bankroll = float(cash)
    h._last_known_collateral = float(cash)
    h.total_account_equity = float(nav)
    h.reconciled_nav_usd = float(nav)
    h.active_positions = {}
    h.pending_entry_intents = {}
    h.closed_positions = list(closed or [])
    h._grad_tourn_active_quotes = dict(quotes or {})
    h._grad_tourn_open_positions = dict(positions or {})
    h._grad_tourn_hydrated = True
    h.save_state = lambda: None
    return h


def _verify_paa_accountant_zero_discrepancy(
    testcase: unittest.TestCase,
    harvester,
    *,
    onchain_cash_pusd: float,
    onchain_shares_by_tok: dict,
):
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        db = PAATaskDB(td_p / "paa_test.sqlite")
        budget = BudgetManager(db, {"budget": {"monthly_hard_cap_usd": 50.0}})
        acc = PAAAccountant(
            db,
            budget,
            data_dir=td_p,
            autonomy_cfg={"monitoring": {"accounting_discrepancy_threshold_usd": 0.001, "accounting_share_tolerance": 0.001}},
        )
        state_snap = {
            "live_bankroll": float(harvester.live_bankroll),
            "pending_entry_intents": copy.deepcopy(harvester.pending_entry_intents),
            "active_positions": copy.deepcopy(harvester.active_positions),
            "closed_positions": copy.deepcopy(harvester.closed_positions),
        }
        open_audit = []
        seen_toks = set()
        for tid, p in state_snap["active_positions"].items():
            tok = str(p.get("token_id") or "")
            seen_toks.add(tok)
            open_audit.append(
                {
                    "trade_id": tid,
                    "token_id": tok,
                    "shares_ledger": float(p.get("remaining_shares", p.get("shares", 0.0)) or 0.0),
                    "shares_onchain": float(onchain_shares_by_tok.get(tok, 0.0)),
                    "best_bid": float(p.get("best_bid") or 0.50),
                    "status": str(p.get("status") or "POSITION_CONFIRMED"),
                }
            )
        for tok, chain_sh in onchain_shares_by_tok.items():
            if tok not in seen_toks and float(chain_sh) > 0.0:
                open_audit.append(
                    {
                        "trade_id": f"UNTRACKED_{tok[:10]}",
                        "token_id": tok,
                        "shares_ledger": 0.0,
                        "shares_onchain": float(chain_sh),
                        "best_bid": 0.50,
                        "status": "POSITION_CONFIRMED",
                    }
                )
        ledger = {"free_cash_pusd": float(onchain_cash_pusd), "open_positions": open_audit}
        ok, disc_usd, anomalies = acc.verify_accounting_integrity(ledger, state_override=state_snap)
    testcase.assertTrue(ok, f"PAAAccountant reported anomalies: {anomalies} (disc=${disc_usd:.6f})")
    testcase.assertAlmostEqual(disc_usd, 0.0, places=4)


class TestPCL174Bucket2ComplementMergeExit(unittest.TestCase):
    def test_01_snap_down_to_tick_and_complement_cap_invariants(self) -> None:
        self.assertAlmostEqual(snap_down_to_tick(1.0 - 0.72, 0.01), 0.28, places=6)
        self.assertAlmostEqual(snap_down_to_tick(1.0 - 0.723, 0.01), 0.27, places=6)
        self.assertAlmostEqual(snap_down_to_tick(1.0 - 0.723, 0.001), 0.277, places=6)
        self.assertAlmostEqual(snap_down_to_tick(1.0 - 0.992, 0.001), 0.008, places=6)
        self.assertEqual(snap_down_to_tick(-0.05, 0.01), 0.0)

        for tk in (0.01, 0.001):
            for step in range(5, 98):
                tp_sell_px = round(step / 100.0 + (0.0004 if tk == 0.001 else 0.0), 4)
                comp_cap = snap_down_to_tick(1.0 - tp_sell_px, tk)
                self.assertGreaterEqual(
                    1.0 - comp_cap,
                    tp_sell_px - 1e-9,
                    f"Violated complete-set ceiling for tp_sell_px={tp_sell_px} tk={tk} -> comp_cap={comp_cap}",
                )

    def test_02_subpath_a_instant_complement_sweep_merge_and_exact_paa_accountant_parity(self) -> None:
        now_f = 1_800_100_000.0
        tok_y = "11" * 16
        tok_n = "22" * 16
        cid = "0x" + ("ab" * 32)
        ex = _StubPCL174Exec(relayer_headroom=80, merge_ok=True)
        # Taker fee schedule on market (175 bps linear curve)
        fr = 0.0175
        fe = 1.0
        ex.fee_cache[tok_n] = (fr, fe)

        # Held T4C YES position: 10.0 sh @ 0.40 ($4.00 raw + $0.06 entry cash fee = $4.06 cost basis)
        pos = {
            "slot_id": "GTRN_MKT_A1",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9001001",
            "condition_id": cid,
            "token_id": tok_y,
            "opp_token_id": tok_n,
            "neg_risk": False,
            "side": "YES",
            "shares": 10.0,
            "gross_entry_shares": 10.0,
            "entry_px": 0.40,
            "raw_notional_usd": 4.00,
            "notional_usd": 4.00,
            "entry_fee_asset": "PUSD",
            "entry_fee_cash_usd": 0.06,
            "fee_usd": 0.06,
            "cost_usd": 4.06,
            "p_side_model": 0.46,
            "entry_ts": now_f - 600.0,
            "end_ts": now_f + 36000.0,
            # own_book: bid=0.68, ask=0.72 -> tp_sell_px=0.69 -> comp_cap_px=0.31
            "_override_tp_book": _book(0.68, 0.72, now_f, ask_sz=300.0),
            # opp_book: ask=0.29 (eff_ask ~ 0.2936 <= 0.31), depth=20.0 >= 1.5 * 10.0 = 15.0
            "_override_opp_book": _book(0.27, 0.29, now_f, ask_sz=20.0),
        }
        start_cash = 50.00
        h = _mk_harv(ex, cash=start_cash, nav=120.0, positions={"9001001": pos})
        res = step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=[])

        self.assertEqual(ex.posted_exits, [], "Must NOT post own-book SELL when Sub-Path A merges immediately")
        self.assertEqual(len(ex.snipe_calls), 1)
        self.assertEqual(ex.snipe_calls[0]["token_id"], tok_n)
        self.assertFalse(ex.snipe_calls[0]["neg_risk"])
        self.assertEqual(ex.snipe_calls[0]["sleeve_source"], "C1_BINARY_COMPLETE_SET")
        self.assertLessEqual(ex.snipe_calls[0]["max_price_ceiling"], 0.31 + 1e-9)

        self.assertEqual(len(ex.merge_calls), 1)
        self.assertEqual(ex.merge_calls[0], {"condition_id": cid, "amount_shares": 10.0, "neg_risk": False})
        self.assertNotIn("9001001", h._grad_tourn_open_positions)
        self.assertEqual(h.active_positions, {})
        self.assertTrue(any(a.get("action") == "EARLY_TP_COMPLEMENT_MERGE" for a in res["actions"]))

        self.assertEqual(len(h.closed_positions), 1)
        closed = h.closed_positions[0]
        self.assertEqual(closed["close_reason"], "GRAD_TOURN:EARLY_TP_COMPLEMENT_MERGE")
        exp_comp_fee = round(10.0 * compute_v2_taker_fee_per_share(0.29, fr, fe), 6)
        exp_comp_raw = 2.90
        exp_pnl = round(10.0 - 4.00 - 0.06 - exp_comp_raw - exp_comp_fee, 6)
        self.assertAlmostEqual(float(closed["net_pnl_usd"]), exp_pnl, places=6)
        self.assertAlmostEqual(float(closed["exit_fee_usd"]), exp_comp_fee, places=6)
        self.assertAlmostEqual(float(closed["entry_fee_cash_usd"]), 0.06, places=6)

        exp_end_cash = round(start_cash - exp_comp_raw - exp_comp_fee + 10.0, 6)
        self.assertAlmostEqual(float(h.live_bankroll), exp_end_cash, places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h,
            onchain_cash_pusd=exp_end_cash,
            onchain_shares_by_tok={tok_y: 0.0, tok_n: 0.0},
        )

    def test_03_subpath_a_vetoes_depth_fee_ask_marketable_bid_relayer_quota_and_r0_cash_floor(self) -> None:
        now_f = 1_800_101_000.0
        tok_y = "31" * 16
        tok_n = "32" * 16
        cid = "0x" + ("cd" * 32)

        def _base_pos():
            return {
                "slot_id": "GTRN_VETO",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "market_id": "9001003",
                "condition_id": cid,
                "token_id": tok_y,
                "opp_token_id": tok_n,
                "neg_risk": False,
                "side": "YES",
                "shares": 10.0,
                "gross_entry_shares": 10.0,
                "entry_px": 0.45,
                "cost_usd": 4.50,
                "p_side_model": 0.50,
                "entry_ts": now_f - 300.0,
                "end_ts": now_f + 36000.0,
                "_override_tp_book": _book(0.68, 0.70, now_f, ask_sz=500.0),
                "_override_opp_book": _book(0.28, 0.30, now_f, ask_sz=25.0),
            }

        # (a) L2 ask depth < 1.5x (14.0 < 15.0) -> falls back to own-book SELL
        ex_a = _StubPCL174Exec(relayer_headroom=80)
        p_a = _base_pos()
        p_a["_override_opp_book"] = _book(0.28, 0.30, now_f, ask_sz=14.0)
        h_a = _mk_harv(ex_a, cash=50.0, positions={"9001003": p_a})
        step_v14_graduated_tournament_orchestrator(h_a, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_a.snipe_calls, [])
        self.assertEqual(len(ex_a.posted_exits), 1)

        # (b) Fee-inclusive eff_opp_ask > 1.0 - tp_sell_px (tp_sell_px=0.69 -> max=0.31; ask=0.31 + fee > 0.31)
        ex_b = _StubPCL174Exec(relayer_headroom=80)
        ex_b.fee_cache[tok_n] = (0.02, 1.0)
        p_b = _base_pos()
        p_b["_override_opp_book"] = _book(0.29, 0.31, now_f, ask_sz=30.0)
        h_b = _mk_harv(ex_b, cash=50.0, positions={"9001003": p_b})
        step_v14_graduated_tournament_orchestrator(h_b, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_b.snipe_calls, [])
        self.assertEqual(len(ex_b.posted_exits), 1)

        # (c) Direct sell already marketable on own_book (own_best_bid >= tp_sell_px)
        ex_c = _StubPCL174Exec(relayer_headroom=80)
        p_c = _base_pos()
        h_c = _mk_harv(ex_c, cash=50.0, positions={"9001003": p_c})
        own_norm_c = normalize_l2_book(_book(0.70, 0.71, now_f), token_id=tok_y)
        handled_c, _ = _try_bucket2_complement_merge_router(
            h_c,
            ex_c,
            mid="9001003",
            pos=p_c,
            quotes={},
            positions=h_c._grad_tourn_open_positions,
            tp_cancel_cd={},
            v8_cfg=h_c._riskless_boxes_cfg,
            own_book=own_norm_c,
            tp_sell_px=0.70,
            tp_reason="CONVEX_ROI_LOCK",
            get_norm_book_fn=lambda t, ov=None: (normalize_l2_book(ov, token_id=t), False),
            step_raw_books={},
            pledged_partner_toks=set(),
            allow_subpath_b=True,
            meta_fetcher=None,
            custom_meta_fetcher=None,
            now_f=now_f,
            actions=[],
        )
        self.assertFalse(handled_c)
        self.assertEqual(ex_c.snipe_calls, [])

        # (d) Relayer V2 remaining daily quota headroom < 15 via relayer_v2_quota_state.json (86/100 used -> 14 left)
        with tempfile.TemporaryDirectory() as td:
            q_file = Path(td) / "relayer_v2_quota_state.json"
            utc_day = time.strftime("%Y-%m-%d", time.gmtime(now_f))
            q_file.write_text(
                json.dumps({"utc_day": utc_day, "daily_submit_count": 86, "quota_reset_wall_ts": 0.0}),
                encoding="utf-8",
            )
            ex_d = _StubPCL174Exec()
            ex_d.relayer_v2_remaining_quota = None
            ex_d._relayer_quota_state_path = q_file
            h_d = _mk_harv(ex_d, cash=50.0, positions={"9001003": _base_pos()})
            step_v14_graduated_tournament_orchestrator(h_d, now_ts=now_f, signals_override=[])
            self.assertEqual(ex_d.snipe_calls, [])
            self.assertEqual(len(ex_d.posted_exits), 1)

        # (e) Free liquid pUSD < shares * comp_px + $3.50 R0 cash floor (10 * 0.30 + 3.50 = $6.50; bankroll=$6.40)
        ex_e = _StubPCL174Exec(relayer_headroom=80)
        h_e = _mk_harv(ex_e, cash=6.40, positions={"9001003": _base_pos()})
        step_v14_graduated_tournament_orchestrator(h_e, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_e.snipe_calls, [])
        self.assertEqual(len(ex_e.posted_exits), 1)

        # (f) Non-eligible track (T4I not in {T4C, T2C, T5G} default complement set) -> uses standard own-book SELL
        ex_f = _StubPCL174Exec(relayer_headroom=80)
        p_f = _base_pos()
        p_f["track_id"] = "T4I_CLOSING_HOUR_DRIFT"
        p_f["live_sleeve"] = "BARBELL_T4I_CLOSING_DRIFT"
        h_f = _mk_harv(ex_f, cash=50.0, positions={"9001003": p_f})
        step_v14_graduated_tournament_orchestrator(h_f, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_f.snipe_calls, [])
        self.assertEqual(len(ex_f.posted_exits), 1)

    def test_04_active_resting_tp_sell_cancel_failure_abort_and_partial_fill_proration(self) -> None:
        now_f = 1_800_102_000.0
        tok_y = "41" * 16
        tok_n = "42" * 16
        cid = "0x" + ("ef" * 32)

        def _resting_tp_pos():
            return {
                "slot_id": "GTRN_REST_TP",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "market_id": "9001004",
                "condition_id": cid,
                "token_id": tok_y,
                "opp_token_id": tok_n,
                "neg_risk": False,
                "side": "YES",
                "shares": 10.0,
                "gross_entry_shares": 10.0,
                "entry_px": 0.40,
                "raw_notional_usd": 4.00,
                "notional_usd": 4.00,
                "cost_usd": 4.00,
                "p_side_model": 0.48,
                "entry_ts": now_f - 900.0,
                "end_ts": now_f + 36000.0,
                "exit_order_id": "TP_SELL_ACTIVE_1",
                "exit_order_status": "RESTING_TP_MAKER",
                "target_exit_price": 0.70,
                "tp_trigger_bid": 0.69,
                "tp_posted_ts": now_f - 5.0,
                "tp_reason": "CONVEX_ROI_LOCK",
                "tp_order_shares": 10.0,
                "_override_tp_book": _book(0.69, 0.70, now_f, ask_sz=250.0),
                "_override_opp_book": _book(0.28, 0.30, now_f, ask_sz=25.0),
            }

        # (a) Fail-closed cancel failure / UNKNOWN -> ABORT complement buy (zero concurrent orders!)
        ex_fail = _StubPCL174Exec(relayer_headroom=80)
        ex_fail.order_statuses["TP_SELL_ACTIVE_1"] = ("LIVE", 0.0)
        ex_fail.cancel_responses["TP_SELL_ACTIVE_1"] = {
            "success": False,
            "is_canceled": False,
            "outcome": "UNKNOWN",
            "status": "LIVE",
            "size_matched": 0.0,
        }
        h_fail = _mk_harv(ex_fail, cash=50.0, positions={"9001004": _resting_tp_pos()})
        res_fail = step_v14_graduated_tournament_orchestrator(h_fail, now_ts=now_f, signals_override=[])
        self.assertTrue(any(a.get("action") == "EARLY_TP_COMPLEMENT_CANCEL_ABORT" for a in res_fail["actions"]))
        self.assertEqual(ex_fail.snipe_calls, [])
        self.assertEqual(ex_fail.maker_entries, [])
        self.assertEqual(ex_fail.merge_calls, [])
        self.assertEqual(h_fail._grad_tourn_open_positions["9001004"]["exit_order_id"], "TP_SELL_ACTIVE_1")

        # (b) Partial sell (3.0 sh @ 0.70) occurred right before cancel -> buys & merges ONLY remaining 7.0 sh!
        ex_part = _StubPCL174Exec(relayer_headroom=80)
        ex_part.order_statuses["TP_SELL_ACTIVE_1"] = ("LIVE", 0.0)
        ex_part.cancel_responses["TP_SELL_ACTIVE_1"] = {
            "success": True,
            "is_canceled": True,
            "outcome": "PARTIALLY_FILLED_CANCELED",
            "status": "CANCELED",
            "size_matched": 3.0,
        }
        start_cash = 50.0
        h_part = _mk_harv(ex_part, cash=start_cash, positions={"9001004": _resting_tp_pos()})
        res_part = step_v14_graduated_tournament_orchestrator(h_part, now_ts=now_f, signals_override=[])

        self.assertEqual(len(ex_part.snipe_calls), 1)
        # 7.0 remaining shares * 0.30 = $2.10 notional (never 10.0 sh!)
        self.assertAlmostEqual(float(ex_part.snipe_calls[0]["notional_usd"]), 2.10, places=4)
        self.assertEqual(len(ex_part.merge_calls), 1)
        self.assertAlmostEqual(float(ex_part.merge_calls[0]["amount_shares"]), 7.0, places=4)
        self.assertNotIn("9001004", h_part._grad_tourn_open_positions)

        reasons = [c["close_reason"] for c in h_part.closed_positions]
        self.assertEqual(reasons, ["GRAD_TOURN:EARLY_TP_MAKER_PARTIAL", "GRAD_TOURN:EARLY_TP_COMPLEMENT_MERGE"])
        # 3.0 sh sold @ 0.70 ($2.10 proceeds - $1.20 cost = +$0.90) + 7.0 sh merged ($7.00 - $2.80 orig - $2.10 comp = +$2.10)
        self.assertAlmostEqual(float(h_part.closed_positions[0]["net_pnl_usd"]), 0.90, places=6)
        self.assertAlmostEqual(float(h_part.closed_positions[1]["net_pnl_usd"]), 2.10, places=6)
        exp_cash = round(start_cash + 2.10 - 2.10 + 7.00, 6)
        self.assertAlmostEqual(float(h_part.live_bankroll), exp_cash, places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_part,
            onchain_cash_pusd=exp_cash,
            onchain_shares_by_tok={tok_y: 0.0, tok_n: 0.0},
        )
        self.assertTrue(any(a.get("action") == "EARLY_TP_COMPLEMENT_MERGE" for a in res_part["actions"]))

    def test_05_subpath_b_single_active_quote_selector_partial_and_full_fill_merge(self) -> None:
        now_f = 1_800_103_000.0
        tok_y = "51" * 16
        tok_n = "52" * 16
        cid = "0x" + ("12" * 32)

        # Active RESTING_TP_MAKER on T2C at tp_sell_px=0.70 while own_best_bid slipped to 0.68:
        #   comp_cap_px = 0.30 >= opp_best_bid (0.30)
        #   opp_best_ask - comp_cap_px = 0.31 - 0.30 = 0.01 < (0.70 - 0.68 - 0.005 = 0.015)
        # First test queue veto: opp_book L1 queue = 400 sh, own_book sell queue = 500 sh (400 > 150 and 400 >= 250) -> stays on own_book!
        ex_qveto = _StubPCL174Exec(relayer_headroom=60)
        ex_qveto.order_statuses["TP_OWN_Q"] = ("LIVE", 0.0)
        pos_qveto = {
            "slot_id": "GTRN_SUB_B_QV",
            "source": "BARBELL",
            "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "live_sleeve": "BARBELL_T2C_DERIBIT_IV",
            "market_id": "9001005",
            "condition_id": cid,
            "token_id": tok_y,
            "opp_token_id": tok_n,
            "neg_risk": False,
            "side": "YES",
            "shares": 10.0,
            "gross_entry_shares": 10.0,
            "entry_px": 0.45,
            "cost_usd": 4.50,
            "p_side_model": 0.52,
            "entry_ts": now_f - 400.0,
            "end_ts": now_f + 36000.0,
            "exit_order_id": "TP_OWN_Q",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.70,
            "tp_trigger_bid": 0.69,
            "tp_posted_ts": now_f - 4.0,
            "tp_reason": "CONVEX_ROI_LOCK",
            "tp_order_shares": 10.0,
            "_override_tp_book": _book(0.68, 0.70, now_f, ask_sz=510.0),
            "_override_opp_book": _book(0.30, 0.31, now_f, bid_sz=400.0, ask_sz=100.0),
        }
        h_qv = _mk_harv(ex_qveto, cash=50.0, positions={"9001005": pos_qveto})
        step_v14_graduated_tournament_orchestrator(h_qv, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_qveto.maker_entries, [])
        self.assertEqual(h_qv._grad_tourn_open_positions["9001005"]["exit_order_id"], "TP_OWN_Q")

        # Now opp_book L1 queue = 120 sh (<= 150 and < 50% of 500): cancels TP_OWN_B1 FIRST, then posts Sub-Path B BUY @ 0.30!
        ex_b = _StubPCL174Exec(relayer_headroom=60)
        ex_b.order_statuses["TP_OWN_B1"] = ("LIVE", 0.0)
        pos_b = {
            **copy.deepcopy(pos_qveto),
            "slot_id": "GTRN_SUB_B_OK",
            "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "live_sleeve": "BARBELL_T5G_BARRIER_RV",
            "exit_order_id": "TP_OWN_B1",
            "_override_opp_book": _book(0.30, 0.31, now_f, bid_sz=120.0, ask_sz=100.0),
        }
        start_cash = 50.0
        h_b = _mk_harv(ex_b, cash=start_cash, positions={"9001005": pos_b})
        res_b1 = step_v14_graduated_tournament_orchestrator(h_b, now_ts=now_f, signals_override=[])

        self.assertIn("TP_OWN_B1", ex_b.canceled)
        self.assertEqual(len(ex_b.maker_entries), 1)
        comp_oid = ex_b.maker_entries[0]["orderID"]
        open_p = h_b._grad_tourn_open_positions["9001005"]
        # Race-free single-active-quote invariant: SELL exit_order_id is None while BUY _tp_comp_buy_order_id is active!
        self.assertIsNone(open_p.get("exit_order_id"))
        self.assertEqual(open_p.get("_tp_comp_buy_order_id"), comp_oid)
        self.assertEqual(open_p.get("opp_buy_order_id"), comp_oid)
        self.assertEqual(open_p.get("exit_order_status"), "RESTING_TP_COMPLEMENT_MAKER")
        self.assertTrue(any(a.get("action") == "EARLY_TP_COMPLEMENT_MAKER_POSTED" for a in res_b1["actions"]))
        # Cash reservation & cross-daemon partner pledge mirrored in pending_entry_intents
        self.assertIn("GTRN_COMP_9001005", h_b.pending_entry_intents)
        self.assertAlmostEqual(float(h_b.pending_entry_intents["GTRN_COMP_9001005"]["notional_usd"]), 3.00, places=4)
        self.assertEqual(h_b.pending_entry_intents["GTRN_COMP_9001005"]["partner_held_token_id"], tok_y)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_b,
            onchain_cash_pusd=start_cash,
            onchain_shares_by_tok={tok_y: 10.0, tok_n: 0.0},
        )

        # Sub-share partial fill (0.25 sh >= 0.01 sh) while order stays LIVE -> immediately merges 0.25 sh!
        ex_b.order_statuses[comp_oid] = ("LIVE", 0.25)
        open_p["_override_tp_book"] = _book(0.68, 0.70, now_f + 2.0, ask_sz=500.0)
        open_p["_override_opp_book"] = _book(0.30, 0.31, now_f + 2.0, bid_sz=120.0, ask_sz=100.0)
        step_v14_graduated_tournament_orchestrator(h_b, now_ts=now_f + 2.0, signals_override=[])
        self.assertEqual(len(ex_b.merge_calls), 1)
        self.assertAlmostEqual(ex_b.merge_calls[0]["amount_shares"], 0.25, places=4)
        self.assertAlmostEqual(float(h_b._grad_tourn_open_positions["9001005"]["shares"]), 9.75, places=4)
        # Cash after 0.25 sh maker fill @ 0.30 (-$0.075) + 0.25 sh merge (+$0.25) = +$0.175
        cash_after_p1 = round(start_cash - 0.075 + 0.25, 6)
        self.assertAlmostEqual(float(h_b.live_bankroll), cash_after_p1, places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_b,
            onchain_cash_pusd=cash_after_p1,
            onchain_shares_by_tok={tok_y: 9.75, tok_n: 0.0},
        )

        # Remaining 9.75 sh fill (total matched = 10.0 sh, status = MATCHED) -> merges remaining 9.75 sh and closes!
        ex_b.order_statuses[comp_oid] = ("MATCHED", 10.0)
        open_p["_override_tp_book"] = _book(0.68, 0.70, now_f + 4.0, ask_sz=500.0)
        open_p["_override_opp_book"] = _book(0.30, 0.31, now_f + 4.0, bid_sz=120.0, ask_sz=100.0)
        step_v14_graduated_tournament_orchestrator(h_b, now_ts=now_f + 4.0, signals_override=[])
        self.assertEqual(len(ex_b.merge_calls), 2)
        self.assertAlmostEqual(ex_b.merge_calls[1]["amount_shares"], 9.75, places=4)
        self.assertNotIn("9001005", h_b._grad_tourn_open_positions)
        self.assertNotIn("GTRN_COMP_9001005", h_b.pending_entry_intents)
        total_pnl = sum(float(c["net_pnl_usd"]) for c in h_b.closed_positions)
        self.assertAlmostEqual(total_pnl, 10.0 - 4.50 - 3.00, places=6)
        cash_end = round(start_cash - 3.00 + 10.00, 6)
        self.assertAlmostEqual(float(h_b.live_bankroll), cash_end, places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_b,
            onchain_cash_pusd=cash_end,
            onchain_shares_by_tok={tok_y: 0.0, tok_n: 0.0},
        )

        # Fresh trigger with exit_order_id=None + restart hydration & shutdown guard on GTRN_COMP_<mid>
        ex_fresh = _StubPCL174Exec(relayer_headroom=60)
        p_fresh = {
            "slot_id": "GTRN_SUB_B_FRESH",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9001055",
            "condition_id": cid,
            "token_id": tok_y,
            "opp_token_id": tok_n,
            "neg_risk": False,
            "side": "YES",
            "shares": 10.0,
            "gross_entry_shares": 10.0,
            "entry_px": 0.45,
            "cost_usd": 4.50,
            "entry_ts": now_f - 300.0,
            "end_ts": now_f + 36000.0,
            "_override_opp_book": _book(0.29, 0.30, now_f, bid_sz=50.0, ask_sz=100.0),
        }
        h_fresh = _mk_harv(ex_fresh, cash=50.0, positions={"9001055": p_fresh})
        own_bk_f = normalize_l2_book(_book(0.68, 0.72, now_f, ask_sz=400.0), token_id=tok_y)
        acts_f = []
        handled_f, mut_f = _try_bucket2_complement_merge_router(
            h_fresh,
            ex_fresh,
            mid="9001055",
            pos=p_fresh,
            quotes={},
            positions=h_fresh._grad_tourn_open_positions,
            tp_cancel_cd={},
            v8_cfg=h_fresh._riskless_boxes_cfg,
            own_book=own_bk_f,
            tp_sell_px=0.71,
            tp_reason="CONVEX_ROI_LOCK",
            get_norm_book_fn=lambda t, ov=None: (normalize_l2_book(ov, token_id=t), False),
            step_raw_books={},
            pledged_partner_toks=set(),
            allow_subpath_b=True,
            meta_fetcher=None,
            custom_meta_fetcher=None,
            now_f=now_f,
            actions=acts_f,
        )
        self.assertTrue(handled_f and mut_f)
        self.assertEqual(ex_fresh.posted_exits, [])
        self.assertEqual(len(ex_fresh.maker_entries), 1)
        gtle._sync_graduated_state_mirrors(h_fresh, {}, h_fresh._grad_tourn_open_positions, now_f)
        # Shutdown helper & hydration must NEVER mis-hydrate GTRN_COMP_<mid> as an entry quote!
        q_hyd = {}
        p_hyd = {}
        h_fresh.__dict__["_grad_tourn_hydrated"] = False
        gtle._hydrate_graduated_state(h_fresh, q_hyd, p_hyd)
        self.assertEqual(q_hyd, {})
        shut_res = asyncio.run(gtle.cancel_graduated_entry_quotes_for_shutdown(h_fresh, ex_fresh))
        self.assertEqual(shut_res["canceled_oids"], [])

    def test_06_deferred_merge_fail_closed_retry_blocks_double_buy_and_stop_loss(self) -> None:
        now_f = 1_800_104_000.0
        tok_y = "61" * 16
        tok_n = "62" * 16
        cid = "0x" + ("34" * 32)
        ex = _StubPCL174Exec(relayer_headroom=80, merge_ok=False)
        pos = {
            "slot_id": "GTRN_DEFER_1",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9001006",
            "condition_id": cid,
            "token_id": tok_y,
            "opp_token_id": tok_n,
            "neg_risk": False,
            "side": "YES",
            "shares": 10.0,
            "gross_entry_shares": 10.0,
            "entry_px": 0.40,
            "cost_usd": 4.00,
            "p_side_model": 0.46,
            "entry_ts": now_f - 600.0,
            "end_ts": now_f + 172800.0,
            "_override_tp_book": _book(0.68, 0.72, now_f),
            "_override_opp_book": _book(0.28, 0.30, now_f, ask_sz=25.0),
        }
        start_cash = 100.0
        h = _mk_harv(ex, cash=start_cash, positions={"9001006": pos})

        # Tick 1: Complement buy fills ($3.00), CTF mergePositions transiently fails -> PENDING_COMPLEMENT_MERGE
        r1 = step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=[])
        self.assertTrue(any(a.get("action") == "EARLY_TP_COMPLEMENT_MERGE_DEFERRED" for a in r1["actions"]))
        self.assertEqual(len(ex.snipe_calls), 1)
        self.assertEqual(len(ex.merge_calls), 1)
        open_p = h._grad_tourn_open_positions["9001006"]
        self.assertEqual(open_p["exit_order_status"], "PENDING_COMPLEMENT_MERGE")
        self.assertAlmostEqual(float(open_p["_pending_comp_merge_shares"]), 10.0, places=4)
        self.assertAlmostEqual(float(open_p["_comp_cost_usd"]), 3.00, places=4)
        self.assertAlmostEqual(float(h.live_bankroll), 97.00, places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h,
            onchain_cash_pusd=97.00,
            onchain_shares_by_tok={tok_y: 10.0, tok_n: 10.0},
        )

        # Tick 2: Bid crashes to 0.10 (-75% drawdown) & model drops to 0.03 while merge still transiently fails ->
        # MUST NOT double-buy complement and MUST NOT trigger HARD_STOP_LOSS or NEG_EV_SALVAGE!
        open_p["_override_tp_book"] = _book(0.10, 0.12, now_f + 3.0, bid_sz=200.0)
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps(
                    {
                        "updated_ts": now_f + 3.0,
                        "markets_by_track": {"9001006": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": 0.03, "ts": now_f + 3.0}}},
                    }
                ),
                encoding="utf-8",
            )
            step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 3.0, signals_override=[], fair_probs_path=fp)
        self.assertEqual(len(ex.snipe_calls), 1, "Must NEVER double-buy complement while merge is deferred")
        self.assertEqual(ex.unwind_calls, [], "Must NEVER fire stop-loss or salvage on risklessly hedged complete set")
        self.assertEqual(ex.posted_exits, [])
        self.assertEqual(len(ex.merge_calls), 2)

        # Tick 3: Relayer recovers -> mergePositions succeeds, position closes cleanly with +$3.00 net PnL!
        ex.merge_ok = True
        r3 = step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 6.0, signals_override=[])
        self.assertTrue(any(a.get("action") == "EARLY_TP_COMPLEMENT_MERGE" for a in r3["actions"]))
        self.assertEqual(len(ex.merge_calls), 3)
        self.assertNotIn("9001006", h._grad_tourn_open_positions)
        self.assertEqual(h.active_positions, {})
        self.assertAlmostEqual(float(h.live_bankroll), 107.00, places=6)
        self.assertAlmostEqual(float(h.closed_positions[-1]["net_pnl_usd"]), 3.00, places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h,
            onchain_cash_pusd=107.00,
            onchain_shares_by_tok={tok_y: 0.0, tok_n: 0.0},
        )

    def test_07_subpath_b_salvage_preemption_and_fair_edge_reversal_cancel(self) -> None:
        now_f = 1_800_105_000.0
        tok_y = "71" * 16
        tok_n = "72" * 16
        cid = "0x" + ("56" * 32)

        def _active_comp_pos():
            return {
                "slot_id": "GTRN_PREEMPT",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "market_id": "9001007",
                "condition_id": cid,
                "token_id": tok_y,
                "opp_token_id": tok_n,
                "neg_risk": False,
                "side": "YES",
                "shares": 10.0,
                "gross_entry_shares": 10.0,
                "entry_px": 0.40,
                "cost_usd": 4.00,
                "p_side_model": 0.45,
                "entry_ts": now_f - 300.0,
                "end_ts": now_f + 36000.0,
                "_tp_comp_buy_order_id": "COMP_BUY_LIVE_1",
                "opp_buy_order_id": "COMP_BUY_LIVE_1",
                "exit_order_status": "RESTING_TP_COMPLEMENT_MAKER",
                "_tp_comp_buy_px": 0.30,
                "_tp_comp_order_shares": 10.0,
                "_tp_comp_booked_shares": 0.0,
                "target_exit_price": 0.70,
                "tp_trigger_bid": 0.68,
                "tp_posted_ts": now_f - 10.0,
                "tp_reason": "CONVEX_ROI_LOCK",
                "_override_tp_book": _book(0.35, 0.38, now_f),
                "_override_opp_book": _book(0.62, 0.65, now_f),
            }

        # (a) NEG_EV_SALVAGE_TAKER immediately cancels _tp_comp_buy_order_id AND executes salvage unwind on same tick!
        ex_slv = _StubPCL174Exec(relayer_headroom=80)
        ex_slv.order_statuses["COMP_BUY_LIVE_1"] = ("LIVE", 0.0)
        h_slv = _mk_harv(ex_slv, cash=50.0, positions={"9001007": _active_comp_pos()})
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps(
                    {
                        "updated_ts": now_f,
                        "markets_by_track": {"9001007": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": 0.25, "ts": now_f}}},
                    }
                ),
                encoding="utf-8",
            )
            res_slv = step_v14_graduated_tournament_orchestrator(h_slv, now_ts=now_f, signals_override=[], fair_probs_path=fp)
        self.assertIn("COMP_BUY_LIVE_1", ex_slv.canceled)
        self.assertTrue(
            any(
                a.get("action") == "EARLY_TP_COMPLEMENT_MAKER_CANCELED" and a.get("reason") == "SALVAGE_PREEMPT"
                for a in res_slv["actions"]
            )
        )
        self.assertEqual(len(ex_slv.unwind_calls), 1)
        self.assertNotIn("9001007", h_slv._grad_tourn_open_positions)

        # (a2) Fail-closed when cancel of _tp_comp_buy_order_id fails during salvage preempt -> 0 unwind orders!
        ex_slv_fc = _StubPCL174Exec(relayer_headroom=80)
        ex_slv_fc.order_statuses["COMP_BUY_LIVE_1"] = ("LIVE", 0.0)
        ex_slv_fc.cancel_responses["COMP_BUY_LIVE_1"] = {
            "success": False,
            "is_canceled": False,
            "outcome": "UNKNOWN",
            "status": "LIVE",
            "size_matched": 0.0,
        }
        h_slv_fc = _mk_harv(ex_slv_fc, cash=50.0, positions={"9001007": _active_comp_pos()})
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps(
                    {
                        "updated_ts": now_f,
                        "markets_by_track": {"9001007": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": 0.25, "ts": now_f}}},
                    }
                ),
                encoding="utf-8",
            )
            step_v14_graduated_tournament_orchestrator(h_slv_fc, now_ts=now_f, signals_override=[], fair_probs_path=fp)
        self.assertEqual(ex_slv_fc.unwind_calls, [], "Must NOT unwind own_token while opp_token BUY cancel is unconfirmed")

        # (a3) Race-filled 4.0 sh on _tp_comp_buy_order_id cancel during salvage preempt:
        #      merges 4.0 sh via CTF mergePositions AND salvages ONLY the remaining 6.0 sh!
        ex_slv_race = _StubPCL174Exec(relayer_headroom=80)
        ex_slv_race.order_statuses["COMP_BUY_LIVE_1"] = ("LIVE", 0.0)
        ex_slv_race.cancel_responses["COMP_BUY_LIVE_1"] = {
            "success": True,
            "is_canceled": True,
            "outcome": "PARTIALLY_FILLED_CANCELED",
            "status": "CANCELED",
            "size_matched": 4.0,
        }
        h_slv_race = _mk_harv(ex_slv_race, cash=50.0, positions={"9001007": _active_comp_pos()})
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps(
                    {
                        "updated_ts": now_f,
                        "markets_by_track": {"9001007": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": 0.25, "ts": now_f}}},
                    }
                ),
                encoding="utf-8",
            )
            step_v14_graduated_tournament_orchestrator(h_slv_race, now_ts=now_f, signals_override=[], fair_probs_path=fp)
        self.assertEqual(len(ex_slv_race.merge_calls), 1)
        self.assertAlmostEqual(ex_slv_race.merge_calls[0]["amount_shares"], 4.0, places=4)
        self.assertEqual(len(ex_slv_race.unwind_calls), 1)
        self.assertAlmostEqual(ex_slv_race.unwind_calls[0]["size"], 6.0, places=4)
        self.assertNotIn("9001007", h_slv_race._grad_tourn_open_positions)
        exp_race_cash = round(50.0 - (4.0 * 0.30) + 4.0 + (6.0 * 0.35), 6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_slv_race,
            onchain_cash_pusd=exp_race_cash,
            onchain_shares_by_tok={tok_y: 0.0, tok_n: 0.0},
        )

        # (b) Fair-edge reversal upward (p_yes surges to 0.80 > implied_sell_px 0.70 + 0.02) cancels _tp_comp_buy_order_id!
        ex_rev = _StubPCL174Exec(relayer_headroom=80)
        ex_rev.order_statuses["COMP_BUY_LIVE_1"] = ("LIVE", 0.0)
        p_rev = _active_comp_pos()
        p_rev["_override_tp_book"] = _book(0.68, 0.71, now_f)
        p_rev["_override_opp_book"] = _book(0.30, 0.32, now_f)
        h_rev = _mk_harv(ex_rev, cash=50.0, positions={"9001007": p_rev})
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps(
                    {
                        "updated_ts": now_f,
                        "markets_by_track": {"9001007": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": 0.80, "ts": now_f}}},
                    }
                ),
                encoding="utf-8",
            )
            res_rev = step_v14_graduated_tournament_orchestrator(h_rev, now_ts=now_f, signals_override=[], fair_probs_path=fp)
        self.assertIn("COMP_BUY_LIVE_1", ex_rev.canceled)
        self.assertTrue(
            any(
                a.get("action") == "EARLY_TP_COMPLEMENT_MAKER_CANCELED" and a.get("reason") == "FAIR_EDGE_REVERSED"
                for a in res_rev["actions"]
            )
        )
        self.assertIsNone(h_rev._grad_tourn_open_positions["9001007"].get("_tp_comp_buy_order_id"))

    def test_08_neg_risk_true_strict_veto_across_all_metadata_sources(self) -> None:
        now_f = 1_800_106_000.0
        tok_y = "81" * 16
        tok_n = "82" * 16
        cid = "0x" + ("78" * 32)

        def _mk_pos(**overrides):
            base = {
                "slot_id": "GTRN_NR_VETO",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "market_id": "9001008",
                "condition_id": cid,
                "token_id": tok_y,
                "opp_token_id": tok_n,
                "neg_risk": False,
                "side": "YES",
                "shares": 10.0,
                "gross_entry_shares": 10.0,
                "entry_px": 0.40,
                "cost_usd": 4.00,
                "p_side_model": 0.46,
                "entry_ts": now_f - 300.0,
                "end_ts": now_f + 36000.0,
                "_override_tp_book": _book(0.68, 0.72, now_f),
                "_override_opp_book": _book(0.27, 0.29, now_f, ask_sz=30.0),
            }
            base.update(overrides)
            return base

        # 1. pos["neg_risk"] = True
        ex1 = _StubPCL174Exec()
        h1 = _mk_harv(ex1, positions={"9001008": _mk_pos(neg_risk=True)})
        step_v14_graduated_tournament_orchestrator(h1, now_ts=now_f, signals_override=[])
        self.assertEqual(ex1.snipe_calls, [])
        self.assertEqual(ex1.merge_calls, [])

        # 2. pos["neg_risk_augmented"] = True
        ex2 = _StubPCL174Exec()
        h2 = _mk_harv(ex2, positions={"9001008": _mk_pos(neg_risk_augmented=True)})
        step_v14_graduated_tournament_orchestrator(h2, now_ts=now_f, signals_override=[])
        self.assertEqual(ex2.snipe_calls, [])
        self.assertEqual(ex2.merge_calls, [])

        # 3. ex.get_token_neg_risk(opp_tok) == True
        ex3 = _StubPCL174Exec()
        ex3.token_neg_risk[tok_n] = True
        h3 = _mk_harv(ex3, positions={"9001008": _mk_pos()})
        step_v14_graduated_tournament_orchestrator(h3, now_ts=now_f, signals_override=[])
        self.assertEqual(ex3.snipe_calls, [])
        self.assertEqual(ex3.merge_calls, [])

        # 4. opp_book carries neg_risk=True
        ex4 = _StubPCL174Exec()
        h4 = _mk_harv(
            ex4,
            positions={"9001008": _mk_pos(_override_opp_book=_book(0.27, 0.29, now_f, ask_sz=30.0, neg_risk=True))},
        )
        step_v14_graduated_tournament_orchestrator(h4, now_ts=now_f, signals_override=[])
        self.assertEqual(ex4.snipe_calls, [])
        self.assertEqual(ex4.merge_calls, [])

        # 5. meta_fetcher returns negRisk=True when resolving missing opp_token_id
        ex5 = _StubPCL174Exec()
        p5 = _mk_pos()
        p5.pop("opp_token_id", None)
        h5 = _mk_harv(ex5, positions={"9001008": p5})
        step_v14_graduated_tournament_orchestrator(
            h5,
            now_ts=now_f,
            signals_override=[],
            meta_fetcher=lambda _mid: {"negRisk": True, "clobTokenIds": [tok_y, tok_n]},
        )
        self.assertEqual(ex5.snipe_calls, [])
        self.assertEqual(ex5.merge_calls, [])

    def test_09_s4a_disputed_complete_set_merge_hardening_and_d001_protection(self) -> None:
        now_f = 1_800_107_000.0
        tok_y = "91" * 16
        tok_n = "92" * 16
        cid = "0x" + ("9a" * 32)

        def _s4a_sig(**overrides):
            s = {
                "signal_id": f"SIG_S4A_{overrides.get('market_id', '9002001')}_{len(overrides)}",
                "emitted_ts": now_f,
                "source": "BARBELL",
                "track_id": "S4A_DISPUTED_COMPLETE_SET_MERGE",
                "market_id": "9002001",
                "condition_id": cid,
                "question": "Disputed binary market complete-set merge?",
                "side": "YES",
                "token_id": tok_y,
                "yes_token_id": tok_y,
                "no_token_id": tok_n,
                "neg_risk": False,
                "umaResolutionStatus": "disputed",
                "execution_mode": "TAKER_INSTANT_MERGE",
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "suggested_notional_usd": 10.0,
                "end_ts": now_f + 86400.0,
                "_override_yes_book": _book(0.45, 0.48, now_f, ask_sz=30.0),
                "_override_no_book": _book(0.46, 0.49, now_f, ask_sz=30.0),
            }
            s.update(overrides)
            return s

        # (a) Rejects neg_risk=True, empty condition_id, frozen KMIA 6707502/6707503, POST_ONLY_MAKER,
        #     cross-condition legs, c_net > 0.985, <2.0x depth, and Relayer headroom < 10
        bad_signals = [
            _s4a_sig(signal_id="B1", neg_risk=True),
            _s4a_sig(signal_id="B2", condition_id=""),
            _s4a_sig(signal_id="B3", market_id="6707502"),
            _s4a_sig(signal_id="B4", market_id="6707503"),
            _s4a_sig(signal_id="B5", execution_mode="POST_ONLY_MAKER"),
            _s4a_sig(signal_id="B6", no_condition_id="0x" + ("ff" * 32)),
            _s4a_sig(
                signal_id="B7",
                _override_yes_book=_book(0.48, 0.495, now_f, ask_sz=30.0),
                _override_no_book=_book(0.48, 0.495, now_f, ask_sz=30.0),
            ),  # c_net = 0.990 > 0.985
            _s4a_sig(
                signal_id="B8",
                _override_yes_book=_book(0.45, 0.48, now_f, ask_sz=11.0),  # 11.0 < 2.0 * 6.18 = 12.36
            ),
            _s4a_sig(
                signal_id="B8_NO_THIN",
                _override_no_book=_book(0.46, 0.49, now_f, ask_sz=11.0),  # 11.0 < 2.0 * 6.18 = 12.36
            ),
        ]
        ex_bad = _StubPCL174Exec(relayer_headroom=25)
        h_bad = _mk_harv(ex_bad, cash=100.0, nav=200.0)
        step_v14_graduated_tournament_orchestrator(h_bad, now_ts=now_f, signals_override=bad_signals)
        self.assertEqual(ex_bad.snipe_calls, [])
        self.assertEqual(ex_bad.maker_entries, [])
        self.assertEqual(ex_bad.merge_calls, [])

        # Relayer headroom = 9 (< 10) rejected
        ex_low_q = _StubPCL174Exec(relayer_headroom=9)
        h_low_q = _mk_harv(ex_low_q, cash=100.0, nav=200.0)
        step_v14_graduated_tournament_orchestrator(h_low_q, now_ts=now_f, signals_override=[_s4a_sig(signal_id="B9")])
        self.assertEqual(ex_low_q.snipe_calls, [])

        # (b) D-001 protection: pre-existing disputed open position on same condition_id blocks S4A AND is NEVER liquidated!
        ex_d001 = _StubPCL174Exec(relayer_headroom=25)
        ex_d001.order_statuses["OLD_TP_ON_DISPUTED"] = ("LIVE", 0.0)
        d001_pos = {
            "slot_id": "GTRN_D001_HELD",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9002001",
            "condition_id": cid,
            "token_id": tok_y,
            "opp_token_id": tok_n,
            "neg_risk": False,
            "umaResolutionStatus": "disputed",
            "side": "YES",
            "shares": 12.0,
            "entry_px": 0.55,
            "cost_usd": 6.60,
            "entry_ts": now_f - 7200.0,
            "end_ts": now_f + 86400.0,
            "exit_order_id": "OLD_TP_ON_DISPUTED",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.75,
            "_override_tp_book": _book(0.03, 0.05, now_f, bid_sz=500.0),
        }
        # Also test Phase-2 disputed resting entry quote cancellation
        ex_d001.order_statuses["DISP_Q_1"] = ("LIVE", 0.0)
        disp_quote = {
            "order_id": "DISP_Q_1",
            "market_id": "9002999",
            "condition_id": "0x" + ("ee" * 32),
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "YES",
            "token_id": "99" * 16,
            "limit_px": 0.40,
            "shares": 10.0,
            "notional_usd": 4.00,
            "umaResolutionStatus": "disputed",
            "quoted_ts": now_f - 10.0,
            "quote_ttl_sec": 3600.0,
        }
        h_d001 = _mk_harv(
            ex_d001,
            cash=100.0,
            nav=200.0,
            positions={"9002001": d001_pos},
            quotes={"9002999": disp_quote},
        )
        step_v14_graduated_tournament_orchestrator(h_d001, now_ts=now_f, signals_override=[_s4a_sig(signal_id="B10")])
        self.assertEqual(ex_d001.snipe_calls, [], "Must NOT touch market/condition with existing D-001 position")
        self.assertEqual(ex_d001.unwind_calls, [], "D-001: Must NEVER liquidate held disputed position into distressed bids")
        self.assertIn("OLD_TP_ON_DISPUTED", ex_d001.canceled)
        self.assertIn("DISP_Q_1", ex_d001.canceled)
        self.assertIn("9002001", h_d001._grad_tourn_open_positions)
        self.assertNotIn("9002999", h_d001._grad_tourn_active_quotes)

        # (c) Valid S4A TAKER_INSTANT_MERGE (c_net = 0.97 <= 0.985, >= 2.0x depth, headroom = 10): merges immediately!
        ex_ok = _StubPCL174Exec(relayer_headroom=10, merge_ok=True)
        h_ok = _mk_harv(ex_ok, cash=100.0, nav=200.0)
        r_ok = step_v14_graduated_tournament_orchestrator(h_ok, now_ts=now_f, signals_override=[_s4a_sig(signal_id="OK1")])
        self.assertEqual(len(ex_ok.snipe_calls), 2)
        self.assertEqual(len(ex_ok.merge_calls), 1)
        self.assertFalse(ex_ok.merge_calls[0]["neg_risk"])
        self.assertTrue(any(a.get("action") == "S4A_MERGED" for a in r_ok["actions"]))
        self.assertEqual(h_ok.closed_positions[-1]["close_reason"], "GRAD_TOURN:S4A_INSTANT_MERGE")
        self.assertGreater(float(h_ok.closed_positions[-1]["net_pnl_usd"]), 0.0)

        # (c2) Transient S4A merge deferral holds paired legs and completes binary CTF merge on next Phase-1 tick!
        ex_def_s4 = _StubPCL174Exec(relayer_headroom=12, merge_ok=False)
        h_def_s4 = _mk_harv(ex_def_s4, cash=100.0, nav=200.0)
        r_def1 = step_v14_graduated_tournament_orchestrator(h_def_s4, now_ts=now_f, signals_override=[_s4a_sig(signal_id="DEF_S4")])
        self.assertTrue(any(a.get("action") == "S4A_MERGE_DEFERRED_HELD" for a in r_def1["actions"]))
        self.assertIn("9002001_S4A_YES", h_def_s4._grad_tourn_open_positions)
        self.assertIn("9002001_S4A_NO", h_def_s4._grad_tourn_open_positions)
        ex_def_s4.merge_ok = True
        r_def2 = step_v14_graduated_tournament_orchestrator(h_def_s4, now_ts=now_f + 3.0, signals_override=[])
        self.assertTrue(any(a.get("action") == "S4A_MERGED" for a in r_def2["actions"]))
        self.assertNotIn("9002001_S4A_YES", h_def_s4._grad_tourn_open_positions)
        self.assertNotIn("9002001_S4A_NO", h_def_s4._grad_tourn_open_positions)

        # (d) S4A leg-1 (YES) fills while leg-2 (NO) fails -> D-001 holds residual without unwinding into disputed bids!
        ex_l1 = _StubPCL174Exec(relayer_headroom=15, merge_ok=True)
        ex_l1.snipe_responses = [
            lambda kw, oid: types.SimpleNamespace(
                success=True,
                order_id=oid,
                size=10.0,
                price=0.48,
                notional_usd=4.80,
                fee_usd=0.0,
                outcome_unknown=False,
                details={},
            ),
            types.SimpleNamespace(success=False, order_id="", size=0.0, price=0.49, notional_usd=0.0, fee_usd=0.0),
        ]
        h_l1 = _mk_harv(ex_l1, cash=100.0, nav=200.0)
        r_l1 = step_v14_graduated_tournament_orchestrator(h_l1, now_ts=now_f, signals_override=[_s4a_sig(signal_id="L1_ONLY")])
        self.assertEqual(ex_l1.unwind_calls, [], "D-001: Must NEVER unwind leg-1 residual on disputed market")
        self.assertTrue(any(a.get("action") == "S4A_LEG1_RESIDUAL_RECORDED" for a in r_l1["actions"]))
        self.assertIn("9002001", h_l1._grad_tourn_open_positions)
        self.assertEqual(h_l1._grad_tourn_open_positions["9002001"]["umaResolutionStatus"], "disputed")

    def test_10_hygiene_pure_lf_and_permission_gate(self) -> None:
        owned_rel_paths = [
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "tests/test_pcl174_bucket2_complement_merge_exit.py",
        ]
        diff_chunks = []
        for rel in owned_rel_paths:
            p = REPO_ROOT / rel
            raw = p.read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"Found CRLF bytes in {rel}")
            text = raw.decode("utf-8")
            added = "\n".join(f"+{ln}" for ln in text.splitlines())
            diff_chunks.append(f"--- a/{rel}\n+++ b/{rel}\n@@ -1,1 +1,{len(text.splitlines())} @@\n{added}\n")
        ok, reasons = PermissionGate().inspect_candidate_diff(owned_rel_paths, "\n".join(diff_chunks))
        self.assertTrue(ok, f"PermissionGate rejected Track 2 files: {reasons}")

    def test_11_qa_adversarial_multilevel_sweep_d001_cancel_race_and_s4a_hydration(self) -> None:
        now_f = 1_800_108_000.0
        tok_y = "a1" * 16
        tok_n = "a2" * 16
        cid = "0x" + ("ab" * 32)

        # --- 1(a) & 1(b): 0%-fee market_fee_rate=0.0 (never None -> 7%!) + Multi-level exact L2 sweep ($2.88, 0 over-sweep) ---
        ex_ml = _StubPCL174Exec(relayer_headroom=80, merge_ok=True)
        multilevel_opp_bk = {
            "bids": [{"price": "0.26", "size": "100"}],
            "asks": [
                {"price": "0.28", "size": "6.0"},
                {"price": "0.30", "size": "10.0"},
            ],
            "tick_size": "0.01",
            "_ws_ts": now_f,
        }
        pos_ml = {
            "slot_id": "GTRN_ML_1",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9003001",
            "condition_id": cid,
            "token_id": tok_y,
            "opp_token_id": tok_n,
            "neg_risk": False,
            "fee_type": "zero_fees",
            "side": "YES",
            "shares": 10.0,
            "gross_entry_shares": 10.0,
            "entry_px": 0.40,
            "cost_usd": 4.00,
            "p_side_model": 0.46,
            "entry_ts": now_f - 600.0,
            "end_ts": now_f + 36000.0,
            "_override_tp_book": _book(0.68, 0.72, now_f),
            "_override_opp_book": multilevel_opp_bk,
        }
        h_ml = _mk_harv(ex_ml, cash=50.0, positions={"9003001": pos_ml})
        step_v14_graduated_tournament_orchestrator(h_ml, now_ts=now_f, signals_override=[])
        self.assertEqual(len(ex_ml.snipe_calls), 1)
        # Explicit 0.0 fee rate (never None!) and exact 6*0.28 + 4*0.30 = $2.88 notional (never $3.00!)
        self.assertIsNotNone(ex_ml.snipe_calls[0]["market_fee_rate"])
        self.assertEqual(float(ex_ml.snipe_calls[0]["market_fee_rate"]), 0.0)
        self.assertEqual(float(ex_ml.snipe_calls[0]["market_fee_exponent"]), 1.0)
        self.assertAlmostEqual(float(ex_ml.snipe_calls[0]["notional_usd"]), 2.88, places=4)
        self.assertEqual(len(ex_ml.merge_calls), 1)
        self.assertAlmostEqual(ex_ml.merge_calls[0]["amount_shares"], 10.0, places=4)
        self.assertAlmostEqual(float(h_ml.closed_positions[-1]["exit_fee_usd"]), 0.0, places=6)
        self.assertAlmostEqual(float(h_ml.closed_positions[-1]["net_pnl_usd"]), 10.0 - 4.00 - 2.88, places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_ml,
            onchain_cash_pusd=50.0 - 2.88 + 10.0,
            onchain_shares_by_tok={tok_y: 0.0, tok_n: 0.0},
        )

        # --- 1(c): Price-improvement excess fill (10.40 sh delivered for $2.88) tracks 0.40 excess shares & debits full $2.88 ---
        ex_ex = _StubPCL174Exec(relayer_headroom=80, merge_ok=True)
        ex_ex.snipe_responses = [
            lambda kw, oid: types.SimpleNamespace(
                success=True,
                order_id=oid,
                size=10.40,
                price=round(2.88 / 10.40, 6),
                notional_usd=2.88,
                fee_usd=0.0,
                outcome_unknown=False,
                details={},
            )
        ]
        pos_ex = copy.deepcopy(pos_ml)
        pos_ex["slot_id"] = "GTRN_ML_EX"
        pos_ex["market_id"] = "9003002"
        h_ex = _mk_harv(ex_ex, cash=50.0, positions={"9003002": pos_ex})
        r_ex = step_v14_graduated_tournament_orchestrator(h_ex, now_ts=now_f, signals_override=[])
        self.assertTrue(any(a.get("action") == "EARLY_TP_COMPLEMENT_EXCESS_RECORDED" for a in r_ex["actions"]))
        self.assertAlmostEqual(float(h_ex.live_bankroll), 50.0 - 2.88 + 10.0, places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_ex,
            onchain_cash_pusd=50.0 - 2.88 + 10.0,
            onchain_shares_by_tok={tok_y: 0.0, tok_n: 0.40},
        )

        # --- 2(a): D-001 disputed transition with pre-cancel partial SELL fill (4.0 of 10.0 sh @ 0.75) ---
        ex_d_sell = _StubPCL174Exec(relayer_headroom=80, merge_ok=True)
        ex_d_sell.order_statuses["DISP_SELL_RACE"] = ("LIVE", 0.0)
        ex_d_sell.cancel_responses["DISP_SELL_RACE"] = {
            "success": True,
            "is_canceled": True,
            "outcome": "PARTIALLY_FILLED_CANCELED",
            "status": "CANCELED",
            "size_matched": 4.0,
        }
        p_ds = {
            "slot_id": "GTRN_D001_SR",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9003003",
            "condition_id": cid,
            "token_id": tok_y,
            "opp_token_id": tok_n,
            "neg_risk": False,
            "umaResolutionStatus": "disputed",
            "side": "YES",
            "shares": 10.0,
            "entry_px": 0.50,
            "cost_usd": 5.00,
            "entry_ts": now_f - 1000.0,
            "end_ts": now_f + 86400.0,
            "exit_order_id": "DISP_SELL_RACE",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.75,
        }
        h_ds = _mk_harv(ex_d_sell, cash=100.0, positions={"9003003": p_ds})
        step_v14_graduated_tournament_orchestrator(h_ds, now_ts=now_f, signals_override=[])
        step_v14_graduated_tournament_orchestrator(h_ds, now_ts=now_f + 2.0, signals_override=[])
        self.assertEqual(ex_d_sell.canceled, ["DISP_SELL_RACE"], "Must NOT loop cancel_order on subsequent ticks")
        self.assertIsNone(h_ds._grad_tourn_open_positions["9003003"].get("exit_order_id"))
        self.assertAlmostEqual(float(h_ds._grad_tourn_open_positions["9003003"]["shares"]), 6.0, places=4)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_ds,
            onchain_cash_pusd=103.00,
            onchain_shares_by_tok={tok_y: 6.0, tok_n: 0.0},
        )

        # --- 2(b): D-001 disputed transition with pre-cancel partial complement BUY fill (4.0 of 10.0 sh @ 0.30) ---
        ex_d_buy = _StubPCL174Exec(relayer_headroom=80, merge_ok=True)
        ex_d_buy.order_statuses["DISP_COMP_RACE"] = ("LIVE", 0.0)
        ex_d_buy.cancel_responses["DISP_COMP_RACE"] = {
            "success": True,
            "is_canceled": True,
            "outcome": "PARTIALLY_FILLED_CANCELED",
            "status": "CANCELED",
            "size_matched": 4.0,
        }
        p_db = {
            "slot_id": "GTRN_D001_CR",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9003004",
            "condition_id": cid,
            "token_id": tok_y,
            "opp_token_id": tok_n,
            "neg_risk": False,
            "umaResolutionStatus": "disputed",
            "side": "YES",
            "shares": 10.0,
            "entry_px": 0.40,
            "cost_usd": 4.00,
            "entry_ts": now_f - 1000.0,
            "end_ts": now_f + 86400.0,
            "_tp_comp_buy_order_id": "DISP_COMP_RACE",
            "opp_buy_order_id": "DISP_COMP_RACE",
            "exit_order_status": "RESTING_TP_COMPLEMENT_MAKER",
            "_tp_comp_buy_px": 0.30,
            "_tp_comp_order_shares": 10.0,
            "_tp_comp_booked_shares": 0.0,
        }
        h_db = _mk_harv(ex_d_buy, cash=100.0, positions={"9003004": p_db})
        step_v14_graduated_tournament_orchestrator(h_db, now_ts=now_f, signals_override=[])
        step_v14_graduated_tournament_orchestrator(h_db, now_ts=now_f + 2.0, signals_override=[])
        self.assertEqual(ex_d_buy.canceled, ["DISP_COMP_RACE"], "Must NOT loop cancel_order on subsequent ticks")
        self.assertEqual(len(ex_d_buy.merge_calls), 1)
        self.assertAlmostEqual(ex_d_buy.merge_calls[0]["amount_shares"], 4.0, places=4)
        self.assertAlmostEqual(float(h_db._grad_tourn_open_positions["9003004"]["shares"]), 6.0, places=4)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_db,
            onchain_cash_pusd=100.0 - 1.20 + 4.00,
            onchain_shares_by_tok={tok_y: 6.0, tok_n: 0.0},
        )

        # --- 3: S4A_MERGE_DEFERRED_HELD restart hydration (no YES/NO collision) + asymmetric 10 YES / 8 NO residual proration ---
        ex_s4h = _StubPCL174Exec(relayer_headroom=20, merge_ok=False)
        ex_s4h.snipe_responses = [
            lambda kw, oid: types.SimpleNamespace(
                success=True, order_id=oid, size=10.0, price=0.48, notional_usd=4.80, fee_usd=0.0, outcome_unknown=False, details={}
            ),
            lambda kw, oid: types.SimpleNamespace(
                success=True, order_id=oid, size=8.0, price=0.49, notional_usd=3.92, fee_usd=0.0, outcome_unknown=False, details={}
            ),
        ]
        s4_sig = {
            "signal_id": "SIG_S4A_HYD_1",
            "emitted_ts": now_f,
            "source": "BARBELL",
            "track_id": "S4A_DISPUTED_COMPLETE_SET_MERGE",
            "market_id": "9003005",
            "condition_id": cid,
            "question": "Disputed binary hydration test?",
            "side": "YES",
            "token_id": tok_y,
            "yes_token_id": tok_y,
            "no_token_id": tok_n,
            "neg_risk": False,
            "umaResolutionStatus": "disputed",
            "execution_mode": "TAKER_INSTANT_MERGE",
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "suggested_notional_usd": 10.0,
            "end_ts": now_f + 86400.0,
            "_override_yes_book": _book(0.45, 0.48, now_f, ask_sz=30.0),
            "_override_no_book": _book(0.46, 0.49, now_f, ask_sz=30.0),
        }
        h_s4h = _mk_harv(ex_s4h, cash=100.0, nav=400.0)
        step_v14_graduated_tournament_orchestrator(h_s4h, now_ts=now_f, signals_override=[s4_sig])
        self.assertIn("9003005_S4A_YES", h_s4h._grad_tourn_open_positions)
        self.assertIn("9003005_S4A_NO", h_s4h._grad_tourn_open_positions)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_s4h,
            onchain_cash_pusd=100.0 - 4.80 - 3.92,
            onchain_shares_by_tok={tok_y: 10.0, tok_n: 8.0},
        )

        # Simulate daemon restart: clear in-memory positions & re-hydrate from active_positions!
        h_s4h._grad_tourn_open_positions.clear()
        h_s4h.__dict__["_grad_tourn_hydrated"] = False
        ex_s4h.merge_ok = True
        r_s4h2 = step_v14_graduated_tournament_orchestrator(h_s4h, now_ts=now_f + 5.0, signals_override=[])
        self.assertTrue(any(a.get("action") == "S4A_MERGED" for a in r_s4h2["actions"]))
        self.assertEqual(len(ex_s4h.merge_calls), 2)
        self.assertAlmostEqual(ex_s4h.merge_calls[-1]["amount_shares"], 8.0, places=4)
        # NO leg exhausted & popped; 2.0 sh unmerged YES residual retained with $0.96 cost basis!
        self.assertNotIn("9003005_S4A_NO", h_s4h._grad_tourn_open_positions)
        self.assertIn("9003005_S4A_YES", h_s4h._grad_tourn_open_positions)
        rem_yes = h_s4h._grad_tourn_open_positions["9003005_S4A_YES"]
        self.assertAlmostEqual(float(rem_yes["shares"]), 2.0, places=4)
        self.assertAlmostEqual(float(rem_yes["cost_usd"]), 0.96, places=4)
        self.assertFalse(bool(rem_yes["merge_pending"]))
        self.assertAlmostEqual(float(h_s4h.closed_positions[-1]["net_pnl_usd"]), 8.0 - (8.0 * 0.48 + 8.0 * 0.49), places=6)
        _verify_paa_accountant_zero_discrepancy(
            self,
            h_s4h,
            onchain_cash_pusd=100.0 - 4.80 - 3.92 + 8.00,
            onchain_shares_by_tok={tok_y: 2.0, tok_n: 0.0},
        )


if __name__ == "__main__":
    unittest.main()
