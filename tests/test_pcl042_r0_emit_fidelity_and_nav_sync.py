"""Unit tests for R0 emit fidelity, D1 WS pre-warm, zero-fill TTL, shadow live-walk parity & harvester NAV sync."""

from __future__ import annotations

import asyncio
import json
import sys as _sys
import tempfile
import time
import types
import unittest
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import src.polymarket_research.alpha_124_shadow_daemon as a124
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    D1_WS_PREWARM_BOX_TYPE,
    R0ReEmitSuppressor,
    build_d1_ws_prewarm_reg,
    build_since_restart_funnel_counters_impl,
    build_zero_fill_model_reasons_impl,
    capture_ft_funnel_restart_baseline,
    evaluate_shadow_live_walk_parity,
    r0_l1_levels,
    r0_l1_snapshot_hash,
    resolve_shadow_d1_live_walk_cap,
    stamp_detector_l1_fields,
    zero_fill_reason_with_ttl,
)
from src.polymarket_research.same_oracle_dominance_box import TwapCandleMarketSpec, determine_dominance_legs


def _bk(ask_px: float, ask_sz: float = 100.0, bid_px: float = 0.0, bid_sz: float = 100.0, ts_ms: int = 1_796_095_000_000) -> dict:
    bp = bid_px if bid_px > 0.0 else max(0.01, round(ask_px - 0.01, 4))
    return {
        "timestamp": str(ts_ms),
        "asks": [{"price": str(ask_px), "size": str(ask_sz)}],
        "bids": [{"price": str(bp), "size": str(bid_sz)}],
    }


def _make_d1_pair(now_ts: float) -> tuple:
    m15 = TwapCandleMarketSpec(
        asset="BTC",
        horizon="15m",
        market_id="m15_90001",
        condition_id="0xcond15",
        title="BTC 15m test",
        start_iso="2026-12-01T00:00:00Z",
        end_iso="2026-12-01T00:15:00Z",
        start_ts=now_ts - 600.0,
        end_ts=now_ts + 240.0,
        up_token="tok_15_up",
        down_token="tok_15_dn",
        fee_rate=0.0,
        fee_exponent=1.0,
        neg_risk=False,
        twap_lookback_sec=60,
        resolution_source="chainlink",
    )
    m5 = TwapCandleMarketSpec(
        asset="BTC",
        horizon="5m",
        market_id="m5_90002",
        condition_id="0xcond5",
        title="BTC 5m test",
        start_iso="2026-12-01T00:10:00Z",
        end_iso="2026-12-01T00:15:00Z",
        start_ts=now_ts - 60.0,
        end_ts=now_ts + 240.0,
        up_token="tok_5_up",
        down_token="tok_5_dn",
        fee_rate=0.0,
        fee_exponent=1.0,
        neg_risk=False,
        twap_lookback_sec=60,
        resolution_source="chainlink",
    )
    dom_info = determine_dominance_legs(m15, 90000.0, m5, 90500.0, min_corridor_bps=3.0)
    return m15, m5, dom_info


class TestR0EmitFidelityAndNavSync(unittest.TestCase):
    def test_01_reemit_suppressor_ttl_l1_change_and_bounds(self) -> None:
        sup = R0ReEmitSuppressor(ttl_sec=120.0, max_keys=10)
        h1 = r0_l1_snapshot_hash((r0_l1_levels(_bk(0.45, 50.0)), r0_l1_levels(_bk(0.51, 60.0))))
        h2_px = r0_l1_snapshot_hash((r0_l1_levels(_bk(0.46, 50.0)), r0_l1_levels(_bk(0.51, 60.0))))
        h2_sz = r0_l1_snapshot_hash((r0_l1_levels(_bk(0.45, 55.0)), r0_l1_levels(_bk(0.51, 60.0))))
        self.assertNotEqual(h1, h2_px)
        self.assertNotEqual(h1, h2_sz)

        now = 1_796_095_000.0
        self.assertFalse(sup.should_suppress("D1_BTC_1_2", h1, now, sleeve="D1_SAME_ORACLE_DOMINANCE_BOX"))
        sup.record_emit("D1_BTC_1_2", h1, now)
        # Same L1 within 120s -> suppressed
        self.assertTrue(sup.should_suppress("D1_BTC_1_2", h1, now + 15.0, sleeve="D1_SAME_ORACLE_DOMINANCE_BOX"))
        # Different L1 price or size -> allowed immediately
        self.assertFalse(sup.should_suppress("D1_BTC_1_2", h2_px, now + 15.0, sleeve="D1_SAME_ORACLE_DOMINANCE_BOX"))
        self.assertFalse(sup.should_suppress("D1_BTC_1_2", h2_sz, now + 15.0, sleeve="D1_SAME_ORACLE_DOMINANCE_BOX"))
        # Expired TTL -> allowed again
        self.assertFalse(sup.should_suppress("D1_BTC_1_2", h1, now + 121.0, sleeve="D1_SAME_ORACLE_DOMINANCE_BOX"))

        # Memory bound respected
        for i in range(25):
            sup.record_emit(f"k_{i}", h1, now + i)
        self.assertLessEqual(len(sup), 10)
        self.assertEqual(sup.telemetry()["suppressed_total"], 1)

    def test_02_d1_and_zerofee1_emit_stamps_detector_l1_and_suppresses_repeats(self) -> None:
        now = time.time()
        m15, m5, dom_info = _make_d1_pair(now)
        self.assertIsNotNone(dom_info)
        leg_a, leg_b = dom_info["leg_a"], dom_info["leg_b"]
        bk_a = _bk(0.45, 120.0)
        bk_b = _bk(0.51, 120.0)

        with tempfile.TemporaryDirectory() as td:
            cand_file = _Path(td) / "d1_cands.jsonl"
            orig_cand = a124.D1_LIVE_CANDIDATES_FILE
            orig_state = a124.STATE_FILE
            try:
                a124.D1_LIVE_CANDIDATES_FILE = cand_file
                a124.STATE_FILE = _Path(td) / "shadow_state.json"
                d = a124.Alpha124ShadowDaemon(single_scan=True)
                d._ws_books[str(leg_a["token_id"])] = (now - 0.02, bk_a)
                d._rest_books_cache = {str(leg_b["token_id"]): (now - 0.50, bk_b)}
                d._strike_is_rest_verified = lambda _m: True  # type: ignore[method-assign]

                w_live = d._walk_d1_live_clip_with_fallback(
                    bk_a, bk_b, leg_a, leg_b, primary_budget_usd=22.0, max_box_cost_net=0.985, is_4h_mixed=False
                )
                self.assertTrue(w_live["filled"])

                # First emit succeeds and stamps detector_l1 + book provenance
                ok1 = d.emit_live_d1_box_candidate(
                    m15, m5, dom_info, w_live, now, bk_a=bk_a, bk_b=bk_b, sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX"
                )
                self.assertTrue(ok1)
                rows = [json.loads(ln) for ln in cand_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
                self.assertEqual(len(rows), 1)
                c0 = rows[0]
                self.assertEqual(c0["detector_book_src"], "WS+REST_CACHE")
                self.assertAlmostEqual(c0["detector_l1"]["leg_a"]["ask_px"], 0.45, places=4)
                self.assertAlmostEqual(c0["detector_l1"]["leg_b"]["ask_px"], 0.51, places=4)
                self.assertTrue(c0["detector_l1_hash"])
                self.assertGreaterEqual(c0["detector_book_max_age_ms"], 400.0)

                # Second emit 15s later (past 10s cooldown) with IDENTICAL L1 -> suppressed
                ok2 = d.emit_live_d1_box_candidate(
                    m15, m5, dom_info, w_live, now + 15.0, bk_a=bk_a, bk_b=bk_b, sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX"
                )
                self.assertFalse(ok2)

                # Third emit 16s later with CHANGED L1 ask_sz -> permitted immediately
                bk_a2 = _bk(0.45, 90.0)
                ok3 = d.emit_live_d1_box_candidate(
                    m15, m5, dom_info, w_live, now + 16.0, bk_a=bk_a2, bk_b=bk_b, sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX"
                )
                self.assertTrue(ok3)

                # ZEROFEE1_C1 via emit_live_two_leg_box_candidate: same suppression + L1 stamping
                zf_la = {
                    "token_id": "zf_y", "opp_token_id": "zf_n", "label": "YES", "side": "YES",
                    "market_id": "7458236", "condition_id": "0xzf1", "fee_rate": 0.0, "fee_exponent": 1.0,
                    "neg_risk": False, "end_ts": now + 3600.0, "volume_24hr": 50000.0,
                }
                zf_lb = {
                    "token_id": "zf_n", "opp_token_id": "zf_y", "label": "NO", "side": "NO",
                    "market_id": "7458236", "condition_id": "0xzf1", "fee_rate": 0.0, "fee_exponent": 1.0,
                    "neg_risk": False, "end_ts": now + 3600.0, "volume_24hr": 50000.0,
                }
                z_bka, z_bkb = _bk(0.48, 80.0), _bk(0.50, 80.0)
                z1 = d.emit_live_two_leg_box_candidate(
                    sleeve_source="ZEROFEE1_C1_COMPLETE_SET", box_type="COMPLETE_SET", asset="XAG",
                    dedupe_key="C1V2_7458236", leg_a=zf_la, leg_b=zf_lb, bk_a=z_bka, bk_b=z_bkb,
                    close_ts=now + 3600.0, now_ts=now, max_box_cost_override=0.9985,
                )
                self.assertTrue(z1)
                # Past 15s cooldown with identical L1 -> suppressed
                z2 = d.emit_live_two_leg_box_candidate(
                    sleeve_source="ZEROFEE1_C1_COMPLETE_SET", box_type="COMPLETE_SET", asset="XAG",
                    dedupe_key="C1V2_7458236", leg_a=zf_la, leg_b=zf_lb, bk_a=z_bka, bk_b=z_bkb,
                    close_ts=now + 3600.0, now_ts=now + 20.0, max_box_cost_override=0.9985,
                )
                self.assertFalse(z2)
                # Changed ask price -> emits again
                z3 = d.emit_live_two_leg_box_candidate(
                    sleeve_source="ZEROFEE1_C1_COMPLETE_SET", box_type="COMPLETE_SET", asset="XAG",
                    dedupe_key="C1V2_7458236", leg_a=zf_la, leg_b=zf_lb, bk_a=_bk(0.47, 80.0), bk_b=z_bkb,
                    close_ts=now + 3600.0, now_ts=now + 21.0, max_box_cost_override=0.9985,
                )
                self.assertTrue(z3)
                rows_all = [json.loads(ln) for ln in cand_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
                self.assertEqual(len(rows_all), 4)
                self.assertIn("detector_l1", rows_all[-1])
                self.assertEqual(d.__dict__["_r0_reemit_suppressor"].telemetry()["suppressed_total"], 2)
            finally:
                a124.D1_LIVE_CANDIDATES_FILE = orig_cand
                a124.STATE_FILE = orig_state

    def test_03_zero_fill_reason_ttl_and_since_restart_counters(self) -> None:
        now = 1_796_095_000.0
        six_days_ago = now - 6.0 * 86400.0
        one_hour_ago = now - 3600.0

        rsn_old, fresh_old = zero_fill_reason_with_ttl(
            {"last_reason": "LOW_CAPITAL_VELOCITY_LONG_TTE:84.66h>48.0h", "last_ts": six_days_ago},
            now_ts=now,
            ttl_sec=21600.0,
        )
        self.assertFalse(fresh_old)
        self.assertIn("LOW_CAPITAL_VELOCITY", rsn_old)

        rsn_new, fresh_new = zero_fill_reason_with_ttl(
            {"last_reason": "FRESH_BOOK_WALK_REJECT:BOX_TOO_EXPENSIVE_L1", "last_ts": one_hour_ago},
            now_ts=now,
            ttl_sec=21600.0,
        )
        self.assertTrue(fresh_new)
        self.assertEqual(rsn_new, "FRESH_BOOK_WALK_REJECT:BOX_TOO_EXPENSIVE_L1")

        with tempfile.TemporaryDirectory() as td:
            tp = _Path(td)
            (tp / "alpha124_shadow_state.json").write_text(
                json.dumps({"live_bridge_telemetry": {"zero_fill_model_reasons": {"CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX:L1_ASK_SUM_ABOVE_PAR": 648}}}),
                encoding="utf-8",
            )
            by_sl = {
                "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX": {
                    "received": 2, "rejected": 2,
                    "last_reason": "LOW_CAPITAL_VELOCITY_LONG_TTE:84.66h>48.0h",
                    "last_ts": six_days_ago,
                },
                "D1_SAME_ORACLE_DOMINANCE_BOX": {
                    "received": 9, "rejected": 9,
                    "last_reason": "FRESH_BOOK_WALK_REJECT:BOX_TOO_EXPENSIVE_L1",
                    "last_ts": one_hour_ago,
                },
            }
            zf = build_zero_fill_model_reasons_impl(
                types.SimpleNamespace(dry_run=True), by_sl, data_dir=tp, pipeline_root=tp / "none", rb_snap={}, now_ts=now
            )
            cal_msg = zf["CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"]
            self.assertTrue(cal_msg.startswith("L1_ASK_SUM_ABOVE_PAR"))
            self.assertIn("6.0d_ago", cal_msg)
            self.assertEqual(zf["D1_SAME_ORACLE_DOMINANCE_BOX"], "FRESH_BOOK_WALK_REJECT:BOX_TOO_EXPENSIVE_L1")

            # Since-restart baseline & deltas
            h = types.SimpleNamespace()
            capture_ft_funnel_restart_baseline(h, {"by_sleeve": by_sl}, now_ts=now - 60.0)
            sr0 = build_since_restart_funnel_counters_impl(h, by_sl, now_ts=now)
            self.assertEqual(sr0["by_sleeve"], {})  # no new events since restart
            by_sl2 = {
                **by_sl,
                "D1_SAME_ORACLE_DOMINANCE_BOX": {**by_sl["D1_SAME_ORACLE_DOMINANCE_BOX"], "received": 11, "rejected": 11, "last_ts": now},
            }
            sr1 = build_since_restart_funnel_counters_impl(h, by_sl2, now_ts=now)
            self.assertEqual(sr1["by_sleeve"]["D1_SAME_ORACLE_DOMINANCE_BOX"]["received"], 2)
            self.assertNotIn("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", sr1["by_sleeve"])

    def test_04_shadow_d1_live_walk_parity_flags_cap_and_stale_rest(self) -> None:
        now = time.time()
        m15, m5, dom_info = _make_d1_pair(now)
        leg_a, leg_b = dom_info["leg_a"], dom_info["leg_b"]

        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d._strike_is_rest_verified = lambda _m: True  # type: ignore[method-assign]
        # Case A: cost 0.990 passes shadow 0.995, fails live 0.985 cap
        bk_a_hi = _bk(0.49, 100.0)
        bk_b_hi = _bk(0.50, 100.0)
        d._ws_books[str(leg_a["token_id"])] = (now - 0.01, bk_a_hi)
        d._ws_books[str(leg_b["token_id"])] = (now - 0.01, bk_b_hi)
        p_cap = evaluate_shadow_live_walk_parity(
            d, bk_a=bk_a_hi, bk_b=bk_b_hi, tok_a=str(leg_a["token_id"]), tok_b=str(leg_b["token_id"]),
            fee_rate_a=0.0, fee_rate_b=0.0, live_cap=resolve_shadow_d1_live_walk_cap({"d1_max_box_cost_net": 0.985}),
            budget_usd=22.0, now_ts=now,
        )
        self.assertFalse(p_cap["would_pass_live_walk"])
        self.assertTrue(any(r.startswith("LIVE_WALK_") for r in p_cap["reasons"]))

        # Case B: cost 0.960 clears live cap, but leg_b came from 500ms-old REST cache (> 80ms) -> flagged
        bk_a_ok = _bk(0.46, 100.0)
        bk_b_ok = _bk(0.50, 100.0)
        d._ws_books[str(leg_a["token_id"])] = (now - 0.01, bk_a_ok)
        d._ws_books.pop(str(leg_b["token_id"]), None)
        d._rest_books_cache = {str(leg_b["token_id"]): (now - 0.50, bk_b_ok)}
        p_stale = evaluate_shadow_live_walk_parity(
            d, bk_a=bk_a_ok, bk_b=bk_b_ok, tok_a=str(leg_a["token_id"]), tok_b=str(leg_b["token_id"]),
            fee_rate_a=0.0, fee_rate_b=0.0, live_cap=0.985, budget_usd=22.0, now_ts=now,
        )
        self.assertFalse(p_stale["would_pass_live_walk"])
        self.assertIn("STALE_OR_SUPERSEDED_DETECTOR_BOOK", p_stale["reasons"])

        # Case C: fresh WS books clearing live cap -> passes parity & stamped onto shadow pos
        d._ws_books[str(leg_b["token_id"])] = (now - 0.01, bk_b_ok)
        d.open_positions.clear()
        with tempfile.TemporaryDirectory() as td:
            orig_led = a124.LEDGER_FILE
            try:
                a124.LEDGER_FILE = _Path(td) / "ledger.jsonl"
                opened = asyncio.run(d.open_shadow_dominance_box("BTC", m15, m5, dom_info, prefetched_books=(bk_a_ok, bk_b_ok)))
                self.assertTrue(opened)
                pos = next(p for p in d.open_positions.values() if p.get("sleeve") == "D1_SAME_ORACLE_DOMINANCE_BOX")
                self.assertTrue(pos["would_pass_live_walk"])
                self.assertTrue(pos["extra"]["live_walk_parity"]["would_pass_live_walk"])
                self.assertEqual(d.__dict__["_shadow_live_parity_stats"]["D1_SAME_ORACLE_DOMINANCE_BOX"]["would_pass"], 1)
            finally:
                a124.LEDGER_FILE = orig_led

    def test_05_ws_prewarm_reg_non_tradeable_and_taker_before_maker_bootstrap(self) -> None:
        now = time.time()
        _, _, dom_info = _make_d1_pair(now)
        reg = build_d1_ws_prewarm_reg("BTC_1_2", "BTC", dom_info["leg_a"], dom_info["leg_b"], now + 240.0, now)
        self.assertEqual(reg["box_type"], D1_WS_PREWARM_BOX_TYPE)
        self.assertFalse(reg["tradeable"])
        self.assertEqual(reg["leg_a_token_id"], dom_info["leg_a"]["token_id"])
        self.assertIs(reg["leg_a_neg_risk"], False)

        # Verify harvester defers mkr_ws_toks bootstrap until AFTER taker_cands execute
        call_order: list = []
        h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        h.dry_run = False
        h.active_positions = {}
        h.pending_entry_intents = {}
        h._seen_d1_emit_order = {}
        h._last_ws_desired_sync_ts = now
        h._last_ws_desired_sig = None
        h._pos_market_ws = types.SimpleNamespace(
            subscribe_tokens_immediate=lambda toks: call_order.append(("sub", list(toks))),
            set_desired_tokens=lambda toks: None,
        )
        h.executor = None
        from collections import deque as _deque

        h._fast_d1_cand_lines = _deque([
            json.dumps(reg),
            json.dumps({"box_type": "SINGLE_LEG_MAKER_LOCK", "dedupe_key": "MKR_1", "ts_unix": now, "leg_a_token_id": "tok_mkr"}),
            json.dumps({"box_type": "DOMINANCE_BOX", "dedupe_key": "D1_1", "ts_unix": now, "leg_a_token_id": "tok_d1a", "leg_b_token_id": "tok_d1b"}),
        ])
        h._d1_cand_offset = 0
        h._desired_market_ws_tokens = lambda _now: []
        h._record_seen_d1_emit_id = lambda _eid: None
        h._record_ft_candidate_funnel = lambda *_a, **_kw: None
        h._is_v5_unleashed_active = lambda: False
        h._is_v5_live_strict = lambda: False
        h.save_state = lambda: None

        async def _fake_boot(toks, now_ts=None):
            call_order.append(("boot", list(toks)))
            return 0

        async def _fake_exec_d1(cand, concurrent_ok=False):
            call_order.append(("exec_taker", cand.get("dedupe_key")))
            return {"executed": False, "reason": "TEST_STOP"}

        h._async_bootstrap_uncached_candidate_books = _fake_boot
        h.maybe_execute_graduated_d1_box_async = _fake_exec_d1

        import src.polymarket_research.polymarket_live_harvester as harv_mod
        with tempfile.TemporaryDirectory() as td:
            orig_f = harv_mod.D1_LIVE_CANDIDATES_FILE
            try:
                harv_mod.D1_LIVE_CANDIDATES_FILE = _Path(td) / "empty.jsonl"
                asyncio.run(h._poll_d1_live_box_candidates(now))
            finally:
                harv_mod.D1_LIVE_CANDIDATES_FILE = orig_f

        self.assertEqual(h._ws_prewarm_regs_total, 1)
        idx_taker_boot = next(i for i, x in enumerate(call_order) if x[0] == "boot" and "tok_d1a" in x[1])
        idx_exec_taker = next(i for i, x in enumerate(call_order) if x == ("exec_taker", "D1_1"))
        idx_mkr_boot = next(i for i, x in enumerate(call_order) if x[0] == "boot" and "tok_mkr" in x[1])
        self.assertLess(idx_taker_boot, idx_exec_taker)
        self.assertLess(idx_exec_taker, idx_mkr_boot)

    def test_06_harvester_publishes_nav_attributes_to_control_plane_snapshot(self) -> None:
        h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        h.dry_run = True
        h._last_known_collateral = 178.816641
        h.active_positions = {
            "p1": {"sleeve": "B2_BARRIER_NO_LOCK", "market_id": "m1", "remaining_cost_basis": 31.12},
        }
        h.pending_entry_intents = {}
        h.closed_positions = []
        h.ticket_notional = 5.0
        h.dynamic_sizing = True
        h.max_exposure = 100.0
        h.max_concurrent_positions = 8
        h.trades_this_hour = 0
        h.current_hour_window = 0
        h.seen_shock_ids = set()
        h.traded_market_ids = set()
        h.trades_per_market = {}
        h.risk_config = {"max_total_portfolio_slots": 8}
        h.risk_controller = types.SimpleNamespace(
            halted=False, halt_reason=None, is_halted=lambda: False, consecutive_losses=0, daily_realized_loss=0.0,
            daily_loss_limit_usd=16.57, min_equity_floor_usd=30.0,
        )
        h._current_equity_tier = "HYPER_GROWTH"
        h.get_position_market_value = lambda _p, _now: 31.44
        h._effective_sizing_equity_usd = lambda tot, _now: (float(tot or 0.0), False)
        h._is_unlimited_slots_active = lambda: False
        h._snapshot_ft_live_funnel = lambda *_a, **_kw: {}
        h._state_save_lock = PolymarketLiveHarvester._GLOBAL_STATE_SAVE_LOCK

        import src.polymarket_research.polymarket_live_harvester as harv_mod
        with tempfile.TemporaryDirectory() as td:
            orig_st = harv_mod.STATE_FILE
            try:
                harv_mod.STATE_FILE = _Path(td) / "live_harvester_state.json"
                h.save_state()
            finally:
                harv_mod.STATE_FILE = orig_st

        self.assertAlmostEqual(h.total_account_equity, 210.256641, places=4)
        self.assertAlmostEqual(h.reconciled_nav_usd, 210.256641, places=4)

        cp = UnifiedExecutionCoordinator(h)
        snap = cp.build_oversight_snapshot(now_ts=time.time())
        self.assertAlmostEqual(snap["live_bankroll_usd"], 178.816641, places=4)
        self.assertAlmostEqual(snap["total_account_equity_usd"], 210.256641, places=4)
        self.assertAlmostEqual(snap["nav_scaling_envelope"]["reconciled_nav_usd"], 210.26, places=2)
        self.assertAlmostEqual(snap["nav_scaling_envelope"]["d007_event_cap_usd"], round(210.256641 * 0.15, 2), places=1)
        self.assertGreater(snap["nav_scaling_envelope"]["instant_merge_r0_cap_usd"], 73.0)


if __name__ == "__main__":
    unittest.main()
