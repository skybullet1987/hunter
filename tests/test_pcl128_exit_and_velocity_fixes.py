"""PCL-128 regression tests: exit EV, TP TTL renewal, salvage escalation, split lockout & telemetry."""
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import copy
import json
import logging
import os
import tempfile
import types
import unittest

from src.polymarket_research import graduated_tournament_live_executor as gtle
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.graduated_tournament_live_executor import (
    POST_EARLY_EXIT_LOCKOUT_SEC,
    _is_locked_out_after_early_exit,
    _record_graduated_close,
    _should_renew_resting_tp_ttl_in_place,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    HotReloadConfigManager,
    _deep_merge_validated,
)


def _book(bid: float, ask: float, ts: float, *, tick: float = 0.01, sz: float = 200.0, ts_key: str = "_ws_ts"):
    return {
        "bids": [{"price": str(bid), "size": str(sz)}],
        "asks": [{"price": str(ask), "size": str(sz)}],
        "tick_size": str(tick),
        ts_key: ts,
    }


class _StubExec:
    def __init__(self, rest_books=None, order_statuses=None):
        self.rest_books = dict(rest_books or {})
        self.order_statuses = dict(order_statuses or {})
        self.posted_exits = []
        self.unwind_calls = []
        self.canceled = []
        self._seq = 0
        self.get_market_book_calls = 0

    def get_market_book(self, token_id: str):
        self.get_market_book_calls += 1
        return self.rest_books.get(str(token_id))

    def get_order_status(self, oid: str):
        st, matched = self.order_statuses.get(str(oid), ("LIVE", 0.0))
        return {"status": st, "size_matched": matched, "matched_size": matched}

    def cancel_order(self, oid: str):
        self.canceled.append(str(oid))
        return {"success": True, "canceled": True, "status": "CANCELED", "size_matched": 0.0}

    def post_maker_exit_order(self, *, token_id: str, price: float, size: float, side: str = "SELL", neg_risk: bool = False):
        self._seq += 1
        oid = f"TP_OID_{self._seq}"
        row = {"orderID": oid, "token_id": token_id, "price": price, "size": size, "side": side, "neg_risk": neg_risk}
        self.posted_exits.append(row)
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
        self.unwind_calls.append(
            {"orderID": oid, "token_id": token_id, "size": size, "side": side, "min_price": min_price}
        )
        fill_px = round(min_price + 0.01, 4)
        return {
            "success": True,
            "orderID": oid,
            "matched_size": size,
            "avg_price": fill_px,
            "taking_amount": round(size * fill_px, 6),
            "fee_usd": 0.0,
        }


def _mk_harv(ex, *, nav: float = 200.0, rb_cfg=None, positions=None, closed=None, ws_books=None):
    base_rb = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
    base_rb.update(
        {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "enable_graduated_early_tp_recycling": True,
            "graduated_early_tp_min_roi": 0.20,
            "graduated_early_tp_min_gain_px": 0.04,
            "graduated_early_tp_fair_edge_margin": 0.015,
            "graduated_early_tp_near_par_bid": 0.92,
            "graduated_early_tp_quote_ttl_sec": 600.0,
            "graduated_enable_partial_tp_runner": True,
            "graduated_partial_tp_runner_tp1_frac": 0.65,
            "graduated_partial_tp_runner_salvage_edge": 0.025,
            "graduated_partial_tp_runner_max_entry_px": 0.50,
            "graduated_partial_tp_runner_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "graduated_post_early_tp_lockout_sec": 7200.0,
        }
    )
    if rb_cfg:
        base_rb.update(rb_cfg)

    class _StubWS:
        def __init__(self, bmap):
            self._bmap = dict(bmap or {})

        def get_book_with_age(self, tok: str):
            val = self._bmap.get(str(tok))
            return val if val is not None else None

    h = types.SimpleNamespace()
    h.executor = ex
    h.holistic_config = {"riskless_boxes": base_rb}
    h.config = {"riskless_boxes": base_rb}
    h._riskless_boxes_cfg = dict(base_rb)
    h.risk_config = {"riskless_boxes": dict(base_rb)}
    h.strategy_config = {"riskless_boxes": dict(base_rb)}
    h.live_bankroll = nav
    h.total_account_equity = nav
    h.reconciled_nav_usd = nav
    h.active_positions = {}
    h.pending_entry_intents = {}
    h.closed_positions = list(closed or [])
    h._grad_tourn_active_quotes = {}
    h._grad_tourn_open_positions = dict(positions or {})
    h.save_state = lambda: None
    if ws_books is not None:
        h._pos_market_ws = _StubWS(ws_books)
    return h


class TestPCL128ExitAndVelocityFixes(unittest.TestCase):
    def test_01_governance_defaults_validation_hot_reload_and_permission_gate(self) -> None:
        rb_def = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]
        self.assertAlmostEqual(float(rb_def["graduated_partial_tp_runner_max_entry_px"]), 1.0, places=6)
        self.assertAlmostEqual(float(rb_def["graduated_post_early_tp_lockout_sec"]), 86400.0, places=3)

        for bad_ep in (0.05, 1.05):
            with self.assertRaises(ValueError):
                _deep_merge_validated(
                    DEFAULT_HOLISTIC_CONFIG,
                    {"riskless_boxes": {"graduated_partial_tp_runner_max_entry_px": bad_ep}},
                )
        for bad_lo in (60.0, 200000.0):
            with self.assertRaises(ValueError):
                _deep_merge_validated(
                    DEFAULT_HOLISTIC_CONFIG,
                    {"riskless_boxes": {"graduated_post_early_tp_lockout_sec": bad_lo}},
                )

        cfg_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        disk_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertAlmostEqual(float(disk_cfg["riskless_boxes"]["graduated_partial_tp_runner_max_entry_px"]), 0.50, places=4)
        self.assertAlmostEqual(float(disk_cfg["riskless_boxes"]["graduated_post_early_tp_lockout_sec"]), 7200.0, places=2)

        mgr = HotReloadConfigManager(config_path=cfg_path)
        snap_rb = mgr.snapshot["riskless_boxes"]
        self.assertAlmostEqual(float(snap_rb["graduated_partial_tp_runner_max_entry_px"]), 0.50, places=4)
        self.assertAlmostEqual(float(snap_rb["graduated_post_early_tp_lockout_sec"]), 7200.0, places=2)

        ok_env, errs_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected disk config: {errs_env}")

    def test_02_partial_tp_runner_gated_to_entry_below_050(self) -> None:
        now_f = 1_800_000_000.0
        cases = [
            ("M_49", "1" * 30, 0.49, 0.52, 0.54, 0.53, 20.0, 13.0),
            ("M_50", "2" * 30, 0.50, 0.53, 0.55, 0.54, 20.0, 20.0),
            ("M_64", "3" * 30, 0.64, 0.66, 0.68, 0.67, 14.0, 14.0),
            ("M_83", "4" * 30, 0.83, 0.86, 0.88, 0.87, 10.0, 10.0),
        ]
        positions = {}
        mbt = {}
        for mid, tok, ep, bid, ask, p_yes, sh, _ in cases:
            positions[mid] = {
                "slot_id": f"GTRN_{mid}",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "market_id": mid,
                "token_id": tok,
                "side": "YES",
                "shares": sh,
                "gross_entry_shares": sh,
                "entry_px": ep,
                "cost_usd": round(sh * ep, 4),
                "p_side_model": round(ep + 0.02, 4),
                "entry_ts": now_f - 300.0,
                "end_ts": now_f + 86400.0,
                "_override_tp_book": _book(bid, ask, now_f),
            }
            mbt[mid] = {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": p_yes, "ts": now_f}}
        ex = _StubExec()
        h = _mk_harv(ex, positions=positions)
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(json.dumps({"updated_ts": now_f, "markets_by_track": mbt}), encoding="utf-8")
            step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=[], fair_probs_path=fp)
        by_tok = {o["token_id"]: float(o["size"]) for o in ex.posted_exits}
        for mid, tok, ep, _, _, _, _, exp_sz in cases:
            self.assertAlmostEqual(by_tok[tok], exp_sz, places=2, msg=f"{mid} ep={ep}")

    def test_03_ttl_stale_book_retry_bounded_renewal_hysteresis_and_logs(self) -> None:
        now_f = 1_800_001_000.0
        tok = "5" * 30
        # (a) Stale WS cache + REST snapshot carrying an old `_rest_fetched_ts`: retried with `rest_book_fresh=True`
        stale_rest = _book(0.85, 0.86, now_f - 120.0, ts_key="_rest_fetched_ts")
        ex = _StubExec(rest_books={tok: stale_rest})
        pos = {
            "slot_id": "GTRN_399",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9997580399",
            "token_id": tok,
            "side": "YES",
            "shares": 10.0,
            "entry_px": 0.83,
            "cost_usd": 8.30,
            "p_side_model": 0.8487,
            "entry_ts": now_f - 3600.0,
            "end_ts": now_f + 86400.0,
            "exit_order_id": "TP_REST_1",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.86,
            "tp_posted_ts": now_f - 605.0,
            "tp_trigger_bid": 0.85,
            "tp_reason": "CONVERGED_PROFIT_TAKE",
        }
        h = _mk_harv(ex, positions={"9997580399": dict(pos)}, ws_books={tok: (_book(0.85, 0.86, now_f - 120.0), 120.0)})
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps(
                    {
                        "updated_ts": now_f,
                        "markets_by_track": {
                            # p_yes=0.872 is outside base 0.005 (0.867) but inside PCL-128 0.01 hysteresis (0.857)
                            "9997580399": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": 0.872, "ts": now_f}},
                        },
                    }
                ),
                encoding="utf-8",
            )
            res = step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=[], fair_probs_path=fp)
        self.assertEqual(ex.canceled, [])
        self.assertTrue(any(a.get("action") == "RESTING_TP_TTL_RENEWED" for a in res["actions"]))
        self.assertGreaterEqual(ex.get_market_book_calls, 2)

        # (b) Hysteresis helper rejects surge beyond 0.015 band, stale p_curr=None, and 1-tick undercut
        self.assertTrue(
            _should_renew_resting_tp_ttl_in_place(
                pos=pos, sell_px_p=0.86, cur_bid_tp=0.85, cur_ask_tp=0.86, tick_size=0.01,
                p_curr_val=0.872, p_curr_fresh=True, min_roi_cfg=0.20, min_gain_px_cfg=0.04,
                fair_margin_cfg=0.015, near_par_bid_cfg=0.92, tp_enabled=True, near_exp_tp=False,
                drift_cancel_tp=False, is_salvage_tp=False, status_tp="LIVE",
            )
        )
        self.assertFalse(
            _should_renew_resting_tp_ttl_in_place(
                pos=pos, sell_px_p=0.86, cur_bid_tp=0.85, cur_ask_tp=0.86, tick_size=0.01,
                p_curr_val=0.890, p_curr_fresh=True, min_roi_cfg=0.20, min_gain_px_cfg=0.04,
                fair_margin_cfg=0.015, near_par_bid_cfg=0.92, tp_enabled=True, near_exp_tp=False,
                drift_cancel_tp=False, is_salvage_tp=False, status_tp="LIVE",
            )
        )
        self.assertFalse(
            _should_renew_resting_tp_ttl_in_place(
                pos=pos, sell_px_p=0.86, cur_bid_tp=0.85, cur_ask_tp=0.86, tick_size=0.01,
                p_curr_val=None, p_curr_fresh=False, min_roi_cfg=0.20, min_gain_px_cfg=0.04,
                fair_margin_cfg=0.015, near_par_bid_cfg=0.92, tp_enabled=True, near_exp_tp=False,
                drift_cancel_tp=False, is_salvage_tp=False, status_tp="LIVE",
            )
        )

        # (c) Persistently stale book renews at most 3 times, cancels on 4th with [V14 EARLY TP CANCELED]
        ex2 = _StubExec()
        pos_st = {**pos, "exit_order_id": "TP_STALE_BOOK", "_override_tp_book": _book(0.85, 0.86, now_f - 200.0)}
        h2 = _mk_harv(ex2, positions={"9997580399": pos_st})
        for step_i in range(3):
            t_i = now_f + step_i * 605.0
            r_i = step_v14_graduated_tournament_orchestrator(h2, now_ts=t_i, signals_override=[])
            self.assertEqual(ex2.canceled, [])
            self.assertTrue(any(a.get("action") == "RESTING_TP_TTL_RENEWED" for a in r_i["actions"]))
        with self.assertLogs(gtle.logger, level=logging.INFO) as cm:
            step_v14_graduated_tournament_orchestrator(h2, now_ts=now_f + 3 * 605.0, signals_override=[])
        self.assertEqual(ex2.canceled, ["TP_STALE_BOOK"])
        self.assertTrue(any("[V14 EARLY TP CANCELED]" in m and "reason=TTL_STALE_BOOK" in m and "stale=1" in m for m in cm.output))

        # (d) [V14 GRADUATED CLOSED] appends exit=<exit_price>
        with self.assertLogs(gtle.logger, level=logging.INFO) as cm_cl:
            _record_graduated_close(
                h2, pos=pos, exit_reason="EARLY_TP_MAKER_FILLED", net_pnl_usd=0.30, payout_per_share=0.86, now_f=now_f
            )
        self.assertTrue(any("@0.8300 exit=0.8600" in m for m in cm_cl.output))

    def test_04_falling_bid_salvage_escalation_and_recovery_reset(self) -> None:
        now_f = 1_800_002_000.0
        tok = "6" * 30
        ex = _StubExec()
        pos = {
            "slot_id": "GTRN_373",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "9997561373",
            "token_id": tok,
            "side": "NO",
            "shares": 17.0,
            "entry_px": 0.51,
            "cost_usd": 8.67,
            "p_side_model": 0.54,
            "entry_ts": now_f - 600.0,
            "end_ts": now_f + 86400.0,
            "_override_tp_book": _book(0.44, 0.46, now_f),
        }
        h = _mk_harv(ex, positions={"9997561373": pos})
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"

            def _set_p_no(p_no: float, t_val: float):
                fp.write_text(
                    json.dumps(
                        {
                            "updated_ts": t_val,
                            "markets_by_track": {
                                "9997561373": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": round(1.0 - p_no, 5), "ts": t_val}}
                            },
                        }
                    ),
                    encoding="utf-8",
                )
                os.utime(fp, ns=(int(t_val * 1_000_000_000), int(t_val * 1_000_000_000)))

            # 1st salvage (5c gap < 6c taker): passive maker @ 0.45, records _last_salvage_bid=0.44
            _set_p_no(0.39, now_f)
            step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=[], fair_probs_path=fp)
            self.assertEqual(len(ex.posted_exits), 1)
            self.assertEqual(ex.unwind_calls, [])
            self.assertAlmostEqual(h._grad_tourn_open_positions["9997561373"]["_last_salvage_bid"], 0.44, places=4)

            # Simulate unfilled cancel, then rising-bid re-trigger (0.45 > 0.44) -> stays passive maker
            p_live = h._grad_tourn_open_positions["9997561373"]
            for k in ("exit_order_id", "exit_order_status", "target_exit_price", "tp_posted_ts", "tp_reason"):
                p_live.pop(k, None)
            p_live["_override_tp_book"] = _book(0.45, 0.47, now_f + 30.0)
            _set_p_no(0.40, now_f + 30.0)
            step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 30.0, signals_override=[], fair_probs_path=fp)
            self.assertEqual(len(ex.posted_exits), 2)
            self.assertEqual(ex.unwind_calls, [])
            self.assertAlmostEqual(p_live["_last_salvage_bid"], 0.45, places=4)

            # Recovery clears _last_salvage_bid so next salvage starts passive again
            for k in ("exit_order_id", "exit_order_status", "target_exit_price", "tp_posted_ts", "tp_reason"):
                p_live.pop(k, None)
            p_live["_override_tp_book"] = _book(0.52, 0.54, now_f + 60.0)
            _set_p_no(0.55, now_f + 60.0)
            step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 60.0, signals_override=[], fair_probs_path=fp)
            self.assertNotIn("_last_salvage_bid", p_live)

            # Fresh salvage at 0.44 (passive), then cancel + falling bid 0.42 (< 0.44) -> escalates to taker unwind
            p_live["_override_tp_book"] = _book(0.44, 0.46, now_f + 90.0)
            _set_p_no(0.39, now_f + 90.0)
            step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 90.0, signals_override=[], fair_probs_path=fp)
            self.assertEqual(len(ex.posted_exits), 3)
            self.assertEqual(ex.unwind_calls, [])

            for k in ("exit_order_id", "exit_order_status", "target_exit_price", "tp_posted_ts", "tp_reason"):
                p_live.pop(k, None)
            p_live["_override_tp_book"] = _book(0.42, 0.44, now_f + 120.0)
            _set_p_no(0.37, now_f + 120.0)
            res_esc = step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 120.0, signals_override=[], fair_probs_path=fp)
            self.assertEqual(len(ex.unwind_calls), 1)
            self.assertTrue(any(a.get("action") == "NEG_EV_SALVAGE_TAKER_FILLED" for a in res_esc["actions"]))
            self.assertNotIn("9997561373", h._grad_tourn_open_positions)

    def test_05_live_resting_profit_tp_preempted_on_salvage_taker_collapse(self) -> None:
        now_f = 1_800_003_000.0
        tok = "7" * 30
        ex = _StubExec()
        pos = {
            "slot_id": "GTRN_PRE",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "market_id": "7990001",
            "token_id": tok,
            "side": "YES",
            "shares": 10.0,
            "entry_px": 0.50,
            "cost_usd": 5.00,
            "p_side_model": 0.53,
            "entry_ts": now_f - 100.0,
            "end_ts": now_f + 86400.0,
            "exit_order_id": "TP_LIVE_5S",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.53,
            "tp_posted_ts": now_f - 5.0,
            "tp_trigger_bid": 0.52,
            "tp_reason": "CONVERGED_PROFIT_TAKE",
            "_override_tp_book": _book(0.50, 0.53, now_f),
        }
        h = _mk_harv(ex, positions={"7990001": pos})
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps(
                    {
                        "updated_ts": now_f,
                        "markets_by_track": {
                            "7990001": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": 0.42, "ts": now_f}}
                        },
                    }
                ),
                encoding="utf-8",
            )
            with self.assertLogs(gtle.logger, level=logging.INFO) as cm:
                step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=[], fair_probs_path=fp)
        self.assertEqual(ex.canceled, ["TP_LIVE_5S"])
        self.assertTrue(any("reason=SALVAGE_PREEMPT" in m for m in cm.output))
        self.assertNotIn("7990001", getattr(h, "_grad_tourn_tp_cancel_cd", {}))

    def test_06_split_early_tp_vs_salvage_lockout_persists_across_restart(self) -> None:
        now_f = 1_800_004_000.0
        h = _mk_harv(_StubExec())
        base_pos = {"live_sleeve": "BARBELL_T4C_DERIBIT_SKEW", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "side": "YES", "shares": 10.0, "entry_px": 0.50, "cost_usd": 5.0}
        _record_graduated_close(h, pos={**base_pos, "market_id": "M_WIN"}, exit_reason="EARLY_TP_MAKER_FILLED", net_pnl_usd=0.40, payout_per_share=0.54, now_f=now_f)
        _record_graduated_close(h, pos={**base_pos, "market_id": "M_LOSS_TP"}, exit_reason="EARLY_TP_MAKER_FILLED", net_pnl_usd=-0.05, payout_per_share=0.495, now_f=now_f)
        _record_graduated_close(h, pos={**base_pos, "market_id": "M_SALV_POS"}, exit_reason="NEG_EV_SALVAGE_MAKER", net_pnl_usd=0.07, payout_per_share=0.507, now_f=now_f)
        _record_graduated_close(h, pos={**base_pos, "market_id": "M_MIX"}, exit_reason="EARLY_TP_RUNNER_TP1_FILLED", net_pnl_usd=0.25, payout_per_share=0.55, now_f=now_f)
        _record_graduated_close(h, pos={**base_pos, "market_id": "M_MIX"}, exit_reason="NEG_EV_SALVAGE_MAKER", net_pnl_usd=-1.95, payout_per_share=0.25, now_f=now_f + 60.0)

        for restart in (False, True):
            if restart:
                h._grad_tourn_tp_closed_mids = {}
            self.assertTrue(_is_locked_out_after_early_exit(h, "M_WIN", "YES", now_f + 3600.0, early_tp_lockout_sec=7200.0))
            self.assertFalse(_is_locked_out_after_early_exit(h, "M_WIN", "YES", now_f + 7201.0, early_tp_lockout_sec=7200.0))
            # Backward-compatible default (no early_tp_lockout_sec) retains 24h
            self.assertTrue(_is_locked_out_after_early_exit(h, "M_WIN", "YES", now_f + 7201.0))
            for strict_mid in ("M_LOSS_TP", "M_SALV_POS", "M_MIX"):
                self.assertTrue(_is_locked_out_after_early_exit(h, strict_mid, "YES", now_f + 7201.0, early_tp_lockout_sec=7200.0), strict_mid)
                self.assertTrue(_is_locked_out_after_early_exit(h, strict_mid, "YES", now_f + 43200.0, early_tp_lockout_sec=7200.0), strict_mid)
                self.assertFalse(_is_locked_out_after_early_exit(h, strict_mid, "YES", now_f + POST_EARLY_EXIT_LOCKOUT_SEC + 120.0, early_tp_lockout_sec=7200.0), strict_mid)

    def test_07_defensive_kelly_fallback_uses_min_nav_pct(self) -> None:
        src_text = (REPO_ROOT / "src" / "polymarket_research" / "graduated_tournament_live_executor.py").read_text(encoding="utf-8")
        anchor = "if p_side_model > _ref_cost_kelly:"
        idx = src_text.index(anchor)
        snippet = src_text[idx : idx + 650]
        self.assertIn("_kelly_clip_usd = round(nav_f * _kelly_min_pct, 2)", snippet)
        self.assertNotIn("_kelly_clip_usd = round(nav_f * _kelly_max_pct, 2)", snippet)

    def test_08_throttled_skip_telemetry_lockout_and_event_cap(self) -> None:
        now_f = 1_800_005_000.0
        ex = _StubExec()
        closed = [
            {
                "market_id": "M_LO",
                "side": "YES",
                "close_reason": "GRAD_TOURN:EARLY_TP_MAKER_FILLED",
                "early_tp_exit": True,
                "net_pnl_usd": 0.30,
                "closed_at_ts": now_f - 60.0,
            }
        ]
        sigs = [
            {
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "source": "BARBELL",
                "market_id": "M_LO",
                "event_id": "EVT_OK",
                "token_id": "8" * 30,
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.45,
                "p_side_model": 0.50,
                "edge_bps": 500.0,
                "end_ts": now_f + 36000.0,
            },
            {
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "source": "BARBELL",
                "market_id": "M_EV",
                "event_id": "EVT_FULL",
                "token_id": "9" * 30,
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.45,
                "p_side_model": 0.50,
                "edge_bps": 500.0,
                "end_ts": now_f + 36000.0,
            },
        ]
        h = _mk_harv(ex, nav=200.0, rb_cfg={"barbell_max_open_slots": 20, "barbell_max_open_nav_pct": 0.90}, closed=closed)
        from unittest import mock
        from src.polymarket_research import riskless_protocol_v2_expansion as rpv2

        fake_cap = lambda *a, **kw: (False, "MAX_CONCURRENT_PER_EVENT_REACHED", 0.0, "EVT:EVT_FULL")
        with mock.patch.object(rpv2, "check_per_event_concentration_cap", side_effect=fake_cap):
            with self.assertLogs(gtle.logger, level=logging.INFO) as cm1:
                step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=sigs)
            with self.assertNoLogs(gtle.logger, level=logging.INFO):
                step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 100.0, signals_override=sigs)
            with self.assertLogs(gtle.logger, level=logging.INFO) as cm2:
                step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 301.0, signals_override=sigs)

        self.assertEqual(sum("[V14 POST_EARLY_EXIT_LOCKOUT]" in m for m in cm1.output), 1)
        self.assertEqual(sum("[V14 MAX_CONCURRENT_PER_EVENT_REACHED]" in m for m in cm1.output), 1)
        self.assertEqual(sum("[V14 POST_EARLY_EXIT_LOCKOUT]" in m for m in cm2.output), 1)
        self.assertEqual(sum("[V14 MAX_CONCURRENT_PER_EVENT_REACHED]" in m for m in cm2.output), 1)


if __name__ == "__main__":
    unittest.main()
