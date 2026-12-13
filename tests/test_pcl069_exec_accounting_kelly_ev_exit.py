"""
DOMINUS v14.25 (`PCL-069`) — Execution, Accounting, Correlated Kelly Sizing & Bellman EV-Exit Suite
(`tests/test_pcl069_exec_accounting_kelly_ev_exit.py`).

Covers all P0, P1, and Tier-2 fixes implemented for `PCL-069`:
  1. P0-1: V2 Gross-Share `PUSD` Fee Accounting, `fee_rate_applied`/`fee_exponent_applied`,
           `entry_order_id` on `TAKER_FILLED`, and `order_version` in `live_orders.jsonl`.
  2. P0-2: Fixed `query_order_fill_state_unified` 4-tuple call, `_resolve_maker_fill_fee_fields`,
           Early-TP `release_inventory` on terminal fill, failed-cancel orphan protection,
           `<0.05` partial TP dust, `>=80%` / `<MIN_ORDER_SHARES` partial maker fill hold,
           `S2_NEGRISK` tail legs `>=0.001` & zero bogus `reserve_inventory`, and `S4A` leg-1 unwind/residual.
  3. P0-3: Phase 1 settlement safety (`disputed` & `[0.45, 0.949]` wait), `$0.00` 50-50 void fast-fail
           exemption, dead `best_bid=0.0` refresh, `cancel_graduated_entry_quotes_for_shutdown`,
           confirmed `GRADUATED_TOURNAMENT` HTM restart safety, and redeploy watcher timestamp supersede.
  4. P0-4: Control-plane 90s `recently_closed_order_ids` ring buffer, terminal/fully-matched orphan skip,
           direct `_grad_tourn_*` market locking, `rb_cfg` oversight pass-through, `PAAMonitor`
           `rolling_health` alerting, and no invented `0.99` TP / false `ASK_UNDERCUT` in controller.
  5. P0-7 + P1-2/3/4: `get_token_order_version` default `2`, `prewarm_token_market_cache` no-`0.072`
           poison, Gamma `condition_ids` lookup, fail-closed taker fee resolution + `compute_v2_buy_effective_price`,
           Dec 14 Nex maintenance gate, and `0.0001` tick preservation.
  6. P0-6 + Tier-2: `GTRN_Q_*` SLL isolation, `$1,000` L1 queue-wall cap, `+1 tick` FIFO #1 step-in,
           `T5B` max-6 resting cap, recomputed `edge_bps`, `end_ts==0` & 3-victim preemption on
           `free_collat` tightness, `lines[-600:]` read window, `T3E` 50 bps threshold,
           Correlated Fractional Kelly sizing, and Model-Aware Bellman EV-Exit (`barbell_live_fair_probs.json`,
           surging-winner guard, converged profit-take, negative-EV salvage maker/taker, buried TP repeg).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys as _sys
import tempfile
import types
import unittest
from unittest import mock

_REPO_ROOT_ISO = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import audit_losing_trades as alt
import scripts.paa_autonomous_controller as pac
import scripts.paa_flat_harvester_redeploy_once as redeploy_once
from src.paa_os.accountant import PAAAccountant
from src.paa_os.budget import BudgetManager
from src.paa_os.monitor import PAAMonitor
from src.paa_os.task_db import PAATaskDB
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
from src.polymarket_research.graduated_tournament_live_executor import (
    _check_order_filled_qty,
    _evaluate_track_fast_fail_auto_pause,
    _load_barbell_live_fair_probs,
    _read_recent_signals,
    _resolve_maker_fill_fee_fields,
    cancel_graduated_entry_quotes_for_shutdown,
    compute_correlated_kelly_clip_usd,
    evaluate_early_tp_trigger,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.market_math_and_ticks import (
    canonical_tick_size,
    compute_v2_buy_effective_price,
    snap_price_to_tick,
)
from src.polymarket_research.polymarket_live_executor import OrderResult, PolymarketLiveExecutor


class _PCL069StubExecutor:
    def __init__(self, *, bankroll: float = 200.0, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.bankroll = bankroll
        self.maker_posts: list[dict] = []
        self.exit_posts: list[dict] = []
        self.snipe_calls: list[dict] = []
        self.unwind_calls: list[dict] = []
        self.canceled: list[str] = []
        self.batch_canceled: list[list[str]] = []
        self.released: list[str] = []
        self.reserved: list[tuple] = []
        self.order_statuses: dict[str, dict] = {}
        self.fill_summaries: dict[str, dict] = {}
        self.cancel_results: dict[str, dict] = {}
        self.batch_cancel_results: dict[str, dict] = {}
        self.order_versions: dict[str, int] = {}
        self.live_fees: dict[str, tuple[float, float]] = {}
        self.fee_error_tokens: set[str] = set()
        self.snipe_override = None
        self.unwind_override = None
        self._user_ws_cache = None

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return self.bankroll

    def get_token_order_version(self, tok: str) -> int:
        return int(self.order_versions.get(tok, 2))

    def set_token_order_version(self, tok: str, ver: int, verified: bool = False) -> int:
        self.order_versions[tok] = int(ver)
        return int(ver)

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        if tok in self.fee_error_tokens or cid in self.fee_error_tokens:
            raise RuntimeError("AUTHORITATIVE_FEE_METADATA_UNAVAILABLE")
        if tok and tok in self.live_fees:
            return self.live_fees[tok]
        if cid in self.live_fees:
            return self.live_fees[cid]
        return (0.0, 1.0)

    def get_order_status(self, oid: str):
        st = self.order_statuses.get(oid)
        if isinstance(st, Exception):
            raise st
        return dict(st) if isinstance(st, dict) else {"status": "LIVE", "size_matched": 0.0}

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        sm = self.fill_summaries.get(oid)
        if isinstance(sm, Exception):
            raise sm
        return dict(sm) if isinstance(sm, dict) else None

    def cancel_order(self, oid: str, **kwargs):
        self.canceled.append(oid)
        if oid in self.cancel_results:
            return dict(self.cancel_results[oid])
        return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

    def cancel_orders_batch(self, oids: list[str]):
        self.batch_canceled.append(list(oids))
        out = {}
        for o in oids:
            self.canceled.append(o)
            if o in self.batch_cancel_results:
                out[o] = dict(self.batch_cancel_results[o])
            elif o in self.cancel_results:
                out[o] = dict(self.cancel_results[o])
            else:
                out[o] = {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}
        return out

    def release_inventory(self, token_id: str = "", size: float = 0.0, reservation_id: str | None = None):
        if reservation_id:
            self.released.append(reservation_id)

    def reserve_inventory(self, token_id: str, size: float, reservation_id: str | None = None):
        self.reserved.append((token_id, float(size), reservation_id))

    def post_maker_entry_order(self, **kw):
        self.maker_posts.append(dict(kw))
        oid = f"OID_MKR_{len(self.maker_posts)}"
        px = float(kw["price"])
        sh = round(float(kw["notional_usd"]) / max(0.01, px), 4)
        return {"success": True, "orderID": oid, "price": px, "shares": sh}

    def post_maker_exit_order(self, **kw):
        self.exit_posts.append(dict(kw))
        oid = f"OID_TP_{len(self.exit_posts)}"
        return {"success": True, "orderID": oid, "price": float(kw["price"]), "size": float(kw["size"])}

    def execute_snipe_order(self, **kw):
        self.snipe_calls.append(dict(kw))
        if callable(self.snipe_override):
            return self.snipe_override(**kw)
        nu = float(kw["notional_usd"])
        px = float(kw["target_price"])
        sh = round(nu / max(0.01, px), 4)
        fr = float(kw.get("market_fee_rate") or 0.0)
        fe = float(kw.get("market_fee_exponent") or 1.0)
        fee_u = round(sh * fr * ((px * (1.0 - px)) ** fe), 6) if fr > 0.0 else 0.0
        return types.SimpleNamespace(
            success=True,
            order_id=f"OID_SNIPE_{len(self.snipe_calls)}",
            size=sh,
            price=px,
            notional_usd=nu,
            fee_usd=fee_u,
            details={},
        )

    def execute_unwind_order(self, **kw):
        self.unwind_calls.append(dict(kw))
        if callable(self.unwind_override):
            return self.unwind_override(**kw)
        return {
            "success": True,
            "orderID": f"OID_UNW_{len(self.unwind_calls)}",
            "matched_size": float(kw["size"]),
            "avg_price": float(kw["min_price"]) + 0.01,
            "fee_usd": 0.0,
        }


def _mk_harv(
    *,
    now_ts: float = 1_800_000_000.0,
    bankroll: float = 200.0,
    dry_run: bool = True,
    rb_override: dict | None = None,
) -> tuple[types.SimpleNamespace, _PCL069StubExecutor]:
    ex = _PCL069StubExecutor(bankroll=bankroll, dry_run=dry_run)
    rb = {
        "enable_barbell_graduated_live": True,
        "enable_directional_graduated_live": False,
        "enable_s2_negrisk_presplit_yes_live": True,
        "barbell_graduated_tracks": [
            "T2B_SPORTS_SHARP_ANCHOR",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
            "T3E_LIVE_METAR_WEATHER_LOCK",
            "S4A_DISPUTED_COMPLETE_SET_MERGE",
        ],
        "graduated_wave1_allowed_barbell_tracks": [],
        "wave2_deferred_barbell_tracks": [],
        "barbell_canary_max_nav_pct": 0.052,
        "barbell_max_open_nav_pct": 0.65,
        "barbell_max_open_slots": 16,
        "barbell_max_resting_quotes": 12,
        "enable_graduated_early_tp_recycling": True,
        "enable_barbell_t5b_sports_live": True,  # legacy fixture uses sports T5B mocks
        "barbell_t4b_maker_only_live": False,  # legacy fixture uses taker T4B mocks
        "barbell_track_nav_pct_overrides": {},
        "graduated_enable_partial_tp_runner": False,  # legacy fixture tests full TP exit
        "graduated_early_tp_min_roi": 0.28,
        "graduated_early_tp_min_gain_px": 0.06,
        "enable_r1_daily_loss_breaker": False,
        "non_r0_max_per_factor_direction_usd": 30.0,
        "non_r0_max_per_factor_direction_nav_pct": 0.15,
        "barbell_net_delta_crypto_cap_usd": 30.0,
        "barbell_crypto_convex_max_tte_days": 2.0,
        "non_r0_max_total_open_exposure_usd": 125.0,
        "gatling_fast_gun_reserve_usd": 15.0,
    }
    if rb_override:
        rb.update(rb_override)
    harv = types.SimpleNamespace(
        dry_run=dry_run,
        executor=ex,
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        reconciled_nav_usd=bankroll,
        total_account_equity=bankroll,
        current_equity_tier="HYPER_GROWTH",
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        risk_halt=False,
        global_halt=False,
        global_halt_reasons=[],
        holistic_config={"riskless_boxes": rb},
        _riskless_boxes_cfg=rb,
        _grad_tourn_hydrated=True,
        _grad_tourn_active_quotes={},
        _grad_tourn_open_positions={},
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_auto_paused_tracks={},
        save_state=lambda: None,
    )
    harv.control_plane = UnifiedExecutionCoordinator(harv)
    return harv, ex


class TestPCL069ExecAccountingKellyEvExit(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. P0-1: V2 Gross-Share PUSD Fee Accounting & order_version Logging
    # ------------------------------------------------------------------
    def test_01_p01_v2_gross_share_pusd_fee_accounting_and_order_version_log(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=False)
        ex.order_versions["TOK_V2_GROSS"] = 2
        ex.live_fees["TOK_V2_GROSS"] = (0.01, 1.0)  # crypto_fees_v2 1%

        # Live snipe returns NO balance_delta (matching real PolymarketLiveExecutor.execute_snipe_order)
        ex.snipe_override = lambda **kw: types.SimpleNamespace(
            success=True,
            order_id="OID_T4B_GROSS_1",
            size=20.0,
            price=0.15,
            notional_usd=3.00,
            fee_usd=0.0255,
            details={},  # absent balance_delta!
        )
        sig_gross = {
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "sig_v2_gross_1",
            "emitted_ts": now_f,
            "market_id": "M_V2_G",
            "condition_id": "0x" + "1" * 64,
            "event_id": "EV_V2_G",
            "question": "Will ETH be above $1300?",
            "side": "NO",
            "token_id": "TOK_V2_GROSS",
            "execution_mode": "TAKER",
            "p_side_model": 0.25,
            "fee_rate": 0.01,
            "fee_exponent": 1.0,
            "end_ts": now_f + 2 * 86400.0,
            "_override_book": {"bids": [{"price": "0.14", "size": "200"}], "asks": [{"price": "0.15", "size": "200"}], "_ws_ts": now_f},
        }
        res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_gross])
        self.assertEqual([a["action"] for a in res["actions"]], ["TAKER_FILLED"])
        pos = harv._grad_tourn_open_positions["M_V2_G"]
        # Full gross shares (20.0), PUSD fee asset, cost_usd = raw + fee, entry_order_id + fee params persisted!
        self.assertEqual(pos["entry_fee_asset"], "PUSD")
        self.assertAlmostEqual(pos["shares"], 20.0, places=4)
        self.assertAlmostEqual(pos["cost_usd"], 3.0255, places=4)
        self.assertAlmostEqual(pos["entry_fee_cash_usd"], 0.0255, places=6)
        self.assertEqual(pos["entry_order_id"], "OID_T4B_GROSS_1")
        self.assertAlmostEqual(pos["fee_rate_applied"], 0.01, places=6)
        self.assertAlmostEqual(pos["fee_exponent_applied"], 1.0, places=4)
        # Also recorded in control_plane 90s grace cache!
        self.assertTrue(harv.control_plane.is_recently_closed_order_id("OID_T4B_GROSS_1", now_ts=now_f + 5.0))

        # Explicit balance_delta confirming net-share deduction switches to SHARES cleanly
        ex.order_versions["TOK_V2_NET"] = 2
        ex.live_fees["TOK_V2_NET"] = (0.05, 1.0)
        # fee_u = 0.30 at px=0.20 -> net_sh = 20.0 - 1.50 = 18.50
        ex.snipe_override = lambda **kw: types.SimpleNamespace(
            success=True,
            order_id="OID_NET_2",
            size=20.0,
            price=0.20,
            notional_usd=4.00,
            fee_usd=0.30,
            details={"balance_delta": 18.50},
        )
        sig_net = {
            **sig_gross,
            "signal_id": "sig_v2_net_2",
            "market_id": "M_V2_N",
            "event_id": "EV_V2_N",
            "question": "Will ETH be above $1400?",
            "token_id": "TOK_V2_NET",
            "p_side_model": 0.32,
            "fee_rate": 0.05,
            "_override_book": {"bids": [{"price": "0.19", "size": "200"}], "asks": [{"price": "0.20", "size": "200"}], "_ws_ts": now_f},
        }
        step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_net])
        pos_n = harv._grad_tourn_open_positions["M_V2_N"]
        self.assertEqual(pos_n["entry_fee_asset"], "SHARES")
        self.assertAlmostEqual(pos_n["shares"], 18.50, places=4)
        self.assertAlmostEqual(pos_n["cost_usd"], 4.00, places=4)

        # PolymarketLiveExecutor._log_order writes order_version to live_orders.jsonl
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "live_orders.jsonl"
            real_ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(lp))
            real_ex.set_token_order_version("TOK_LOG_V3", 3, verified=True)
            real_ex._log_order(
                OrderResult(
                    success=True,
                    order_id="OID_LOG_1",
                    trade_id="T_LOG_1",
                    token_id="TOK_LOG_V3",
                    target_token="YES",
                    side="BUY",
                    price=0.50,
                    size=10.0,
                    notional_usd=5.0,
                    fee_usd=0.0,
                    latency_ms=42.0,
                    mode="LIVE_CLOB",
                )
            )
            rows = [json.loads(ln) for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["order_version"], 3)

    # ------------------------------------------------------------------
    # 2. P0-2: Unified Fill Query, Maker Fees, TP Release, Failed Cancels, Dust, Partial Maker, S2 & S4A
    # ------------------------------------------------------------------
    def test_02_p02_unified_fill_query_tp_release_failed_cancel_and_partial_fills(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=True)

        # A) _check_order_filled_qty unpacks 4-tuple from query_order_fill_state_unified & recovers via /ws/user on REST 500!
        ex.order_statuses["OID_WS_REC"] = RuntimeError("HTTP 500")
        ex._user_ws_cache = types.SimpleNamespace(
            get_order_state=lambda oid: {"status": "MATCHED", "size_matched": "14.5", "price": "0.52"} if oid == "OID_WS_REC" else None
        )
        st_ws, m_ws = _check_order_filled_qty(ex, "OID_WS_REC", harvester=harv, token_id="TOK_WS", fallback_px=0.52, side="SELL")
        self.assertEqual(st_ws, "MATCHED")
        self.assertAlmostEqual(m_ws, 14.5, places=4)

        # B) _resolve_maker_fill_fee_fields handles summaries without "fee_usd" and derives from non-post-only fee_rate_bps
        ex.fill_summaries["OID_MKR_ZERO"] = {"matched": 10.0, "avg_price": 0.50, "raw": {"post_only": True, "fee_rate_bps": 500}}
        _, f0, efa0, _, c0 = _resolve_maker_fill_fee_fields(ex, "OID_MKR_ZERO", "TOK_M0", 5.0, fill_px=0.50, fill_shares=10.0)
        self.assertEqual(f0, 0.0)
        self.assertEqual(efa0, "USDC")
        self.assertAlmostEqual(c0, 5.0, places=4)

        ex.fill_summaries["OID_MKR_CROSS"] = {"matched": 10.0, "avg_price": 0.50, "raw": {"post_only": False, "fee_rate_bps": 100}}
        _, fc, efac, efcc, cc = _resolve_maker_fill_fee_fields(ex, "OID_MKR_CROSS", "TOK_MC", 5.0, fill_px=0.50, fill_shares=10.0)
        self.assertAlmostEqual(fc, 0.025, places=5)
        self.assertEqual(efac, "PUSD")
        self.assertAlmostEqual(efcc, 0.025, places=5)
        self.assertAlmostEqual(cc, 5.025, places=4)

        # C) Early TP terminal fill MUST call ex.release_inventory(reservation_id=_ex_oid)!
        harv._grad_tourn_open_positions["M_TP_REL"] = {
            "slot_id": "GTRN_M_TP_REL",
            "market_id": "M_TP_REL",
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
            "side": "YES",
            "token_id": "TOK_TP_REL",
            "shares": 20.0,
            "entry_px": 0.30,
            "cost_usd": 6.0,
            "end_ts": now_f + 7200.0,
            "exit_order_id": "OID_TP_REL",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.45,
            "tp_trigger_bid": 0.44,
            "tp_posted_ts": now_f - 60.0,
        }
        ex.order_statuses["OID_TP_REL"] = {"status": "MATCHED", "size_matched": 20.0}
        res_rel = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[])
        self.assertEqual([a["action"] for a in res_rel["actions"]], ["EARLY_TP_MAKER_FILLED"])
        self.assertIn("OID_TP_REL", ex.released)

        # D) Failed cancel on partial TP fill MUST NOT pop exit_order_id; succeeding cancel with 0.5sh left keeps position open!
        harv._grad_tourn_open_positions["M_TP_FC"] = {
            "slot_id": "GTRN_M_TP_FC",
            "market_id": "M_TP_FC",
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
            "side": "YES",
            "token_id": "TOK_TP_FC",
            "shares": 10.0,
            "entry_px": 0.30,
            "cost_usd": 3.0,
            "end_ts": now_f + 7200.0,
            "exit_order_id": "OID_TP_FC",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.45,
            "tp_trigger_bid": 0.44,
            "tp_posted_ts": now_f - 700.0,  # past TTL -> triggers cancel
        }
        ex.order_statuses["OID_TP_FC"] = {"status": "LIVE", "size_matched": 5.0}
        ex.cancel_results["OID_TP_FC"] = {"is_canceled": False, "outcome": "UNKNOWN", "matched": 5.0}
        step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[])
        # Failed cancel -> exit_order_id MUST remain tracked!
        self.assertEqual(harv._grad_tourn_open_positions["M_TP_FC"]["exit_order_id"], "OID_TP_FC")

        # Now cancel succeeds with 9.5/10.0 matched -> 0.5sh remaining >= 0.05 dust threshold -> stays open with 0.5sh!
        ex.cancel_results["OID_TP_FC"] = {"is_canceled": True, "outcome": "PARTIALLY_FILLED_CANCELED", "matched": 9.5}
        res_dust = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 5.0, signals_override=[])
        self.assertIn("EARLY_TP_MAKER_PARTIAL", [a["action"] for a in res_dust["actions"]])
        self.assertIn("M_TP_FC", harv._grad_tourn_open_positions)
        self.assertAlmostEqual(harv._grad_tourn_open_positions["M_TP_FC"]["shares"], 0.5, places=4)
        self.assertNotIn("exit_order_id", harv._grad_tourn_open_positions["M_TP_FC"])

        # E) Partial maker fill on 100-sh quote (5sh matched < 80% and rem=95 >= 5) MUST keep quote live (no premature cancel)!
        harv._grad_tourn_active_quotes["M_BIG_Q"] = {
            "order_id": "OID_BIG_Q",
            "market_id": "M_BIG_Q",
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MKR",
            "side": "YES",
            "token_id": "TOK_BIG_Q",
            "limit_px": 0.40,
            "shares": 100.0,
            "notional_usd": 40.0,
            "end_ts": now_f + 7200.0,
            "quoted_ts": now_f - 10.0,
            "quote_ttl_sec": 900.0,
            "_override_book": {"bids": [{"price": "0.40", "size": "100"}], "asks": [{"price": "0.41", "size": "100"}], "_ws_ts": now_f},
        }
        ex.order_statuses["OID_BIG_Q"] = {"status": "LIVE", "size_matched": 5.0}
        ex.canceled.clear()
        step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[])
        self.assertIn("M_BIG_Q", harv._grad_tourn_active_quotes)
        self.assertEqual(ex.canceled, [])

        # When >= 80% filled (82/100sh), cancels remainder and books max(matched, m_after) = 85sh!
        ex.order_statuses["OID_BIG_Q"] = {"status": "LIVE", "size_matched": 82.0}
        ex.cancel_results["OID_BIG_Q"] = {"is_canceled": True, "outcome": "PARTIALLY_FILLED_CANCELED", "matched": 85.0}
        res_80 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 2.0, signals_override=[])
        self.assertIn("MAKER_FILLED", [a["action"] for a in res_80["actions"]])
        self.assertNotIn("M_BIG_Q", harv._grad_tourn_active_quotes)
        self.assertAlmostEqual(harv._grad_tourn_open_positions["M_BIG_Q"]["shares"], 85.0, places=4)

    def test_03_p02_s2_tail_leg_and_s4a_leg1_residual_recovery(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv(now_ts=now_f, bankroll=150.0, dry_run=True)

        # A) S2_NEGRISK_PRESPLIT_YES accepts tail leg with lb=0.005 (>= 0.001) when net_bid_proceeds_ps > 1.015!
        s2_sig = {
            "source": "BARBELL",
            "track_id": "S2_NEGRISK_PRESPLIT_YES",
            "signal_id": "sig_s2_tail",
            "emitted_ts": now_f,
            "ttl_sec": 120.0,
            "event_id": "EV_S2_TAIL",
            "neg_risk": True,
            "neg_risk_augmented": False,
            "neg_risk_market_id": "0x" + "ab" * 32,
            "execution_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
            "legs": [
                {
                    "market_id": "M_S2_0", "condition_id": "0x" + "1" * 64, "question_index": 0, "token_id": "T_S2_0",
                    "neg_risk": True, "_override_book": {"bids": [{"price": "0.52", "size": "100"}], "asks": [{"price": "0.53", "size": "100"}], "_ws_ts": now_f},
                },
                {
                    "market_id": "M_S2_1", "condition_id": "0x" + "2" * 64, "question_index": 1, "token_id": "T_S2_1",
                    "neg_risk": True, "_override_book": {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}], "_ws_ts": now_f},
                },
                {
                    "market_id": "M_S2_2", "condition_id": "0x" + "3" * 64, "question_index": 2, "token_id": "T_S2_2",
                    "neg_risk": True, "_override_book": {"bids": [{"price": "0.005", "size": "100"}], "asks": [{"price": "0.02", "size": "100"}], "_ws_ts": now_f},
                },
            ],
        }
        ex.execute_nr3_synthetic_all_yes_overround = lambda **kw: {
            "success": True,
            "convert_executed": False,
            "shares": kw["shares"],
            "spent_usd": kw["shares"],
            "leg_fills": [{"token_id": "T_S2_2", "market_id": "M_S2_2", "condition_id": "0x" + "3" * 64, "matched_shares": 10.0, "price": 0.005}],
        }
        res_s2 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[s2_sig])
        self.assertEqual([a["action"] for a in res_s2["actions"]], ["S2_PRESPLIT_NR3_PARTIAL_HELD"])
        # Zero bogus reserve_inventory calls on held unfilled shares!
        self.assertEqual(ex.reserved, [])

        # B) S4A leg-1 YES fills while leg-2 NO fails -> unwinds or records residual (NEVER drops inventory!)
        harv2, ex2 = _mk_harv(now_ts=now_f, bankroll=150.0, dry_run=True)
        call_n = {"i": 0}

        def _s4a_snipe(**kw):
            call_n["i"] += 1
            if call_n["i"] == 1:
                return types.SimpleNamespace(success=True, order_id="OID_S4A_Y", size=10.0, price=0.45, notional_usd=4.50, fee_usd=0.0, details={})
            return types.SimpleNamespace(success=False, order_id=None, size=0.0, price=0.50, notional_usd=0.0, fee_usd=0.0, details={})

        ex2.snipe_override = _s4a_snipe
        ex2.unwind_override = lambda **kw: {"success": False}  # unwind fails -> MUST record residual!
        sig_s4a = {
            "source": "BARBELL",
            "track_id": "S4A_DISPUTED_COMPLETE_SET_MERGE",
            "signal_id": "sig_s4a_1",
            "emitted_ts": now_f,
            "market_id": "M_S4A_1",
            "condition_id": "0x" + "9" * 64,
            "event_id": "EV_S4A",
            "side": "YES",
            "token_id": "T_S4A_Y",
            "yes_token_id": "T_S4A_Y",
            "no_token_id": "T_S4A_N",
            "suggested_notional_usd": 10.0,
            "_override_yes_book": {"bids": [{"price": "0.44", "size": "100"}], "asks": [{"price": "0.45", "size": "100"}], "_ws_ts": now_f},
            "_override_no_book": {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.50", "size": "100"}], "_ws_ts": now_f},
        }
        res_s4a = step_v14_graduated_tournament_orchestrator(harv2, now_ts=now_f, signals_override=[sig_s4a])
        self.assertEqual([a["action"] for a in res_s4a["actions"]], ["S4A_LEG1_RESIDUAL_RECORDED"])
        self.assertIn("M_S4A_1", harv2._grad_tourn_open_positions)
        self.assertTrue(harv2._grad_tourn_open_positions["M_S4A_1"]["is_legged_out_residual"])
        self.assertAlmostEqual(harv2._grad_tourn_open_positions["M_S4A_1"]["shares"], 10.0, places=4)

    # ------------------------------------------------------------------
    # 3. P0-3: Settlement Safety, 50-50 Void Fast-Fail, Dead Bid, Shutdown, Restart Safety, Watcher
    # ------------------------------------------------------------------
    def test_04_p03_settlement_safety_void_fastfail_dead_bid_and_shutdown_helper(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=True)
        harv._grad_tourn_open_positions["M_SETTLE"] = {
            "slot_id": "GTRN_M_SETTLE",
            "market_id": "M_SETTLE",
            "source": "BARBELL",
            "track_id": "T2B_SPORTS_SHARP_ANCHOR",
            "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
            "side": "YES",
            "token_id": "TOK_SET",
            "shares": 10.0,
            "entry_px": 0.50,
            "cost_usd": 5.0,
            "best_bid": 0.43,
            "end_ts": now_f + 120.0,  # inside 300s of end_ts!
            "_override_tp_book": {"bids": [], "asks": [{"price": "0.001", "size": "100"}], "_ws_ts": now_f},
        }

        # A) Disputed market MUST NEVER settle (D-001)
        res_disp = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": True, "umaResolutionStatus": "disputed", "outcomes": '["Yes","No"]', "outcomePrices": '["1.0","0.0"]'},
        )
        self.assertEqual(res_disp["open_positions"], 1)

        # B) Closed market with ambiguous outcomePrices in [0.45, 0.949] MUST wait (NEVER stamp $0.00 loss!)
        res_amb = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f + 1.0,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": True, "umaResolutionStatus": "proposed", "outcomes": '["Yes","No"]', "outcomePrices": '["0.88","0.12"]'},
        )
        self.assertEqual(res_amb["open_positions"], 1)
        # Meanwhile dead best_bid inside 300s of end_ts MUST have updated honestly from 0.43 -> 0.0!
        self.assertAlmostEqual(harv._grad_tourn_open_positions["M_SETTLE"]["best_bid"], 0.0, places=4)

        # C) $0.00 50-50 voids MUST NOT count as consecutive losses in fast_fail!
        harv_ff, _ = _mk_harv(now_ts=now_f)
        harv_ff.closed_positions = [
            {"trade_id": "v1", "track_id": "T2B_SPORTS_SHARP_ANCHOR", "sleeve": "BARBELL_T2B_SPORTS_SHARP", "entry_ts": now_f - 300, "exit_ts": now_f - 250, "net_pnl_usd": -2.0, "won": False},
            {"trade_id": "v2", "track_id": "T2B_SPORTS_SHARP_ANCHOR", "sleeve": "BARBELL_T2B_SPORTS_SHARP", "entry_ts": now_f - 200, "exit_ts": now_f - 150, "net_pnl_usd": 0.0, "won": False, "close_reason": "GRAD_TOURN:SETTLED_50_50_VOID"},
            {"trade_id": "v3", "track_id": "T2B_SPORTS_SHARP_ANCHOR", "sleeve": "BARBELL_T2B_SPORTS_SHARP", "entry_ts": now_f - 100, "exit_ts": now_f - 50, "net_pnl_usd": -2.0, "won": False},
        ]
        # Only 2 real losses (< 3) despite the $0.00 50-50 void -> MUST NOT pause!
        self.assertIsNone(
            _evaluate_track_fast_fail_auto_pause(
                harv_ff, "T2B_SPORTS_SHARP_ANCHOR", "BARBELL_T2B_SPORTS_SHARP",
                {"graduated_track_fast_fail_max_consecutive_losses": 3, "graduated_track_fast_fail_max_drawdown_usd": 10.0},
                now_ts=now_f,
            )
        )

        # D) Shutdown helper cancels all resting GTRN_Q_* entry BUY quotes, books race fills, leaves resting TP SELLs intact!
        harv_sd, ex_sd = _mk_harv(now_ts=now_f, bankroll=180.0, dry_run=True)
        harv_sd._grad_tourn_active_quotes = {
            "M_Q1": {
                "order_id": "OID_SD_1", "market_id": "M_Q1", "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "live_sleeve": "BARBELL_T5B_KALSHI_MKR",
                "side": "YES", "token_id": "T_Q1", "limit_px": 0.50, "shares": 10.0, "notional_usd": 5.0,
            },
            "M_Q2": {
                "order_id": "OID_SD_2", "market_id": "M_Q2", "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "live_sleeve": "BARBELL_T5B_KALSHI_MKR",
                "side": "YES", "token_id": "T_Q2", "limit_px": 0.40, "shares": 15.0, "notional_usd": 6.0,
            },
        }
        harv_sd._grad_tourn_open_positions = {
            "M_TP_KEEP": {
                "slot_id": "GTRN_M_TP_KEEP", "market_id": "M_TP_KEEP", "source": "BARBELL",
                "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV", "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
                "side": "YES", "token_id": "T_TPK", "shares": 20.0, "entry_px": 0.30, "cost_usd": 6.0,
                "exit_order_id": "OID_TP_MUST_STAY", "exit_order_status": "RESTING_TP_MAKER",
            }
        }
        ex_sd.batch_cancel_results["OID_SD_1"] = {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}
        ex_sd.batch_cancel_results["OID_SD_2"] = {"is_canceled": True, "outcome": "PARTIALLY_FILLED_CANCELED", "matched": 7.5}
        sd_res = asyncio.run(cancel_graduated_entry_quotes_for_shutdown(harv_sd, ex_sd))
        self.assertEqual(sd_res["remaining_quotes"], 0)
        self.assertEqual(set(sd_res["canceled_oids"]), {"OID_SD_1", "OID_SD_2"})
        self.assertEqual(sd_res["race_filled_mids"], ["M_Q2"])
        self.assertIn("M_Q2", harv_sd._grad_tourn_open_positions)
        self.assertAlmostEqual(harv_sd._grad_tourn_open_positions["M_Q2"]["shares"], 7.5, places=4)
        # Resting TP SELL order MUST remain completely untouched!
        self.assertNotIn("OID_TP_MUST_STAY", ex_sd.canceled)
        self.assertEqual(harv_sd._grad_tourn_open_positions["M_TP_KEEP"]["exit_order_id"], "OID_TP_MUST_STAY")

    def test_05_p03_restart_safe_graduated_htm_and_redeploy_watcher_timestamp_guard(self) -> None:
        now_f = 1_800_000_000.0
        # Confirmed GRADUATED_TOURNAMENT HTM position + graduated_quote_inflight intent ARE restart-safe!
        st_safe = {
            "active_positions_count": 1,
            "active_positions": {
                "GTRN_7454190": {
                    "box_type": "GRADUATED_TOURNAMENT",
                    "status": "POSITION_CONFIRMED",
                    "hold_to_maturity_lock": True,
                    "is_liquidating": False,
                    "candle_expiry_ts": now_f + 3 * 86400.0,
                    "exit_order_id": "OID_TP_OK",
                    "exit_order_status": "RESTING_TP_MAKER",
                }
            },
            "pending_entry_intents": {
                "GTRN_Q_123": {"graduated_quote_inflight": True, "live_maker_anchor_inflight": False}
            },
        }
        ok, blk = alt.is_harvester_state_restart_safe(st_safe, now_ts=now_f)
        self.assertTrue(ok, f"Confirmed Barbell HTM should be restart-safe, got {blk}")
        self.assertTrue(redeploy_once._safe_to_restart(st_safe, now_ts=now_f))

        # Unconfirmed, liquidating, or pending-unwind positions remain strictly UNSAFE!
        for bad_patch in (
            {"status": "ENTRY_OUTCOME_UNKNOWN"},
            {"is_liquidating": True},
            {"unwind_order_id": "OID_UNW"},
            {"hold_to_maturity_lock": False},
        ):
            bad_pos = {**st_safe["active_positions"]["GTRN_7454190"], **bad_patch}
            ok_b, blk_b = alt.is_harvester_state_restart_safe(
                {"active_positions_count": 1, "active_positions": {"GTRN_BAD": bad_pos}},
                now_ts=now_f,
            )
            self.assertFalse(ok_b, f"Unsafe patch {bad_patch} must block restart!")
            self.assertIn("GTRN_BAD", blk_b)

        # Redeploy watcher detects newer harvester systemd start timestamp and returns superseded=True!
        fake_show = mock.MagicMock(
            returncode=0,
            stdout=(
                "ActiveEnterTimestampMonotonic=55000000000\n"
                "ExecMainStartTimestampMonotonic=55000000000\n"
                "ActiveEnterTimestamp=Sun 2026-12-06 05:28:35 UTC\n"
                "ExecMainStartTimestamp=Sun 2026-12-06 05:28:35 UTC\n"
            ),
        )
        with mock.patch.object(redeploy_once.subprocess, "run", return_value=fake_show):
            sup, rsn = redeploy_once._is_harvester_restarted_since(
                launch_epoch_sec=1_796_534_000.0,  # older than 2026-12-06 05:28:35 UTC (~1796534915)
                launch_mono_us=50_000_000_000,
                initial_mono_us=50_000_000_000,
            )
            self.assertTrue(sup, rsn)
            # Older service start than launch time -> NOT superseded
            sup_old, _ = redeploy_once._is_harvester_restarted_since(
                launch_epoch_sec=1_796_536_000.0,
                launch_mono_us=60_000_000_000,
                initial_mono_us=55_000_000_000,
            )
            self.assertFalse(sup_old)

    # ------------------------------------------------------------------
    # 4. P0-4: Control-Plane Orphan-Sweep Race, Monitor rolling_health, Controller No Fake 0.99 TP
    # ------------------------------------------------------------------
    def test_06_p04_control_plane_orphan_race_monitor_health_and_controller_tp(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv(now_ts=now_f, bankroll=100.0, dry_run=False)
        harv._grad_tourn_active_quotes["M_LOCK_DIRECT"] = {"order_id": "OID_LOCK_1"}
        harv._grad_tourn_open_positions["M_POS_DIRECT"] = {"slot_id": "S1"}
        cp = harv.control_plane

        # Direct _grad_tourn_* inspection in locked_markets_by_engine (even before mirror sync!)
        locked = cp.locked_markets_by_engine()
        self.assertIn("GRADUATED_TOURNAMENT", locked.get("M_LOCK_DIRECT", set()))
        self.assertIn("GRADUATED_TOURNAMENT", locked.get("M_POS_DIRECT", set()))

        # build_oversight_snapshot passes rb_cfg (gatling_fast_gun_reserve_usd=15 -> 100 - 15 = 85, not 80!)
        snap = cp.build_oversight_snapshot(rb_cfg={"gatling_fast_gun_reserve_usd": 15.0}, now_ts=now_f)
        self.assertAlmostEqual(snap["free_collateral_lp_usd"], 85.0, places=2)

        # 90s recently_closed_order_ids + terminal status + size_matched >= original_size skip in orphan sweep!
        cp.record_closed_order_id("OID_RECENT_CLOSED", now_ts=now_f - 30.0)
        sw = cp.reconcile_runtime_orphan_orders(
            [
                {"id": "OID_RECENT_CLOSED", "status": "LIVE", "original_size": "10", "size_matched": "0", "created_at": now_f - 60.0},
                {"id": "OID_TERM_MATCHED", "status": "MATCHED", "original_size": "10", "size_matched": "10", "created_at": now_f - 60.0},
                {"id": "OID_FULL_MATCHED", "status": "LIVE", "original_size": "10", "size_matched": "10.0", "created_at": now_f - 60.0},
                {"id": "OID_TRUE_ORPHAN", "status": "LIVE", "original_size": "10", "size_matched": "0", "created_at": now_f - 60.0},
            ],
            now_ts=now_f,
            min_orphan_age_sec=20.0,
            min_sweep_interval_sec=0.0,
        )
        self.assertEqual(sw["orphans_found"], 1)
        self.assertEqual(sw["orphan_oids"], ["OID_TRUE_ORPHAN"])
        self.assertEqual(ex.canceled, ["OID_TRUE_ORPHAN"])

        # PAAMonitor reads rolling_health (not dead error_counters!)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            (td_p / "paa").mkdir()
            (td_p / "execution_control_plane_status.json").write_text(
                json.dumps({
                    "rolling_health": {
                        "http_500_10m": 12,
                        "poly_1271_10m": 6,
                        "tick_400_10m": 7,
                        "lp2a_evac_1h": 15,
                    }
                }),
                encoding="utf-8",
            )
            db = PAATaskDB(td_p / "paa" / "tasks.db")
            bgt = BudgetManager(db)
            acc = PAAAccountant(db, bgt, data_dir=td_p)
            mon = PAAMonitor(db, acc, bgt, data_dir=td_p)
            mon.accountant.reconcile_financial_snapshot = lambda **kw: {
                "accounting_ok": True, "free_cash_pusd": 180.0, "nav_mark_to_bid_usd": 190.0, "anomalies": []
            }
            mon.check_services_and_dependencies = lambda **kw: ({"all_core_units_active": True}, [], {})
            mon._check_vm_resources = lambda: []
            mon._ensure_paa_schedule_units_active = lambda: []
            mon._check_failed_systemd_jobs = lambda: []
            db.record_heartbeat("paa_director", status="OK")
            summ = mon.run_monitor_cycle(auto_recover_safe=False, check_network=False)
            anoms_s = " ".join(summ["anomalies"])
            self.assertIn("CLOB_HTTP_500_SPIKE:12/10m", anoms_s)
            self.assertIn("POLY_1271_SIG_SPIKE:6/10m", anoms_s)
            self.assertIn("CLOB_TICK_400_SPIKE:7/10m", anoms_s)
            self.assertIn("LP2A_EVAC_CHURN_SPIKE:15/1h", anoms_s)

        # paa_autonomous_controller stops inventing 0.99 TP & firing ASK_UNDERCUT on Barbell HTM positions with no exit_oid!
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            (td_p / "live_harvester_state.json").write_text(
                json.dumps({
                    "live_bankroll": 170.0,
                    "active_positions": {
                        "GTRN_HTM_1": {
                            "market_id": "M1",
                            "token_id": "TOK_HTM_1",
                            "sleeve": "BARBELL_T4B_CONVEXITY_RV",
                            "status": "POSITION_CONFIRMED",
                            "remaining_shares": 20.0,
                            "remaining_cost_basis": 4.0,
                            "exit_order_id": "",
                        },
                        "GTRN_TP_LIVE": {
                            "market_id": "M2",
                            "token_id": "TOK_TP_LIVE",
                            "sleeve": "BARBELL_T4B_CONVEXITY_RV",
                            "status": "POSITION_CONFIRMED",
                            "remaining_shares": 10.0,
                            "remaining_cost_basis": 3.0,
                            "exit_order_id": "OID_LIVE_TP",
                            "target_exit_price": 0.50,
                        },
                    },
                    "pending_entry_intents": {},
                    "closed_positions": [],
                }),
                encoding="utf-8",
            )
            fake_book = {"bids": [{"price": "0.18", "size": "100"}], "asks": [{"price": "0.20", "size": "100"}]}
            with mock.patch.object(pac, "_http_get_json", return_value=fake_book):
                led = pac.reconcile_authoritative_ledger(live_rpc_check=False, data_dir=td_p)
            rows_by_tid = {r["trade_id"]: r for r in led["open_positions"]}
            self.assertIsNone(rows_by_tid["GTRN_HTM_1"]["resting_exit_px"])
            self.assertAlmostEqual(rows_by_tid["GTRN_HTM_1"]["resting_maker_value_usd"], 20.0 * 0.18, places=2)
            self.assertAlmostEqual(rows_by_tid["GTRN_TP_LIVE"]["resting_exit_px"], 0.50, places=2)
            alerts = led.get("watchdog_alerts") or []
            self.assertFalse(any("ASK_UNDERCUT:GTRN_HTM_1" in a for a in alerts), alerts)
            self.assertTrue(any("ASK_UNDERCUT:GTRN_TP_LIVE" in a for a in alerts), alerts)

    # ------------------------------------------------------------------
    # 5. P0-7 + P1-2/3/4: Default v2, Prewarm Hygiene, Gamma cid Lookup, Fail-Closed Fee, Nex Gate, 0.0001 Tick
    # ------------------------------------------------------------------
    def test_07_p07_p1_order_version_default_fee_hygiene_nex_gate_and_0001_tick(self) -> None:
        # A) get_token_order_version defaults to 2 (preserving 2 <-> 3 auto-flip)
        with tempfile.TemporaryDirectory() as td:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(td) / "orders.jsonl"))
            self.assertEqual(ex.get_token_order_version(""), 2)
            self.assertEqual(ex.get_token_order_version("TOK_FRESH_UNCACHED"), 2)

            # B) prewarm_token_market_cache default fee_rate=None NEVER poisons _fee_cache with 0.072!
            ex.prewarm_token_market_cache("TOK_CLEAN", tick_size="0.01", neg_risk=False)
            self.assertNotIn("TOK_CLEAN", ex._fee_cache)
            ex.prewarm_token_market_cache("TOK_BPS100", tick_size="0.01", fee_rate_bps=100, condition_id="0x" + "c" * 64)
            self.assertEqual(ex._fee_cache["0x" + "c" * 64], (0.01, 1.0))

            # C) get_market_fee_params resolves hex condition_id via Gamma ?condition_ids= when /clob-markets lacks fd!
            ex.dry_run = False
            ex.is_authenticated = True
            ex.client = types.SimpleNamespace(
                get_clob_market_info=lambda cid: {},
                get_fee_rate_bps=lambda tok: 1000,  # V2 signing cap placeholder!
                get_fee_exponent=lambda tok: 1.0,
            )
            g_resp = mock.MagicMock()
            g_resp.content = None
            g_resp.json.return_value = [{"feesEnabled": True, "feeSchedule": {"rate": 0.01, "exponent": 1}}]
            ex._sync_session = mock.MagicMock()
            ex._sync_session.get = mock.MagicMock(return_value=g_resp)
            cid_hex = "0x" + "d" * 64
            fr_g, fe_g = ex.get_market_fee_params(cid_hex, "TOK_HEX_G")
            self.assertEqual((fr_g, fe_g), (0.01, 1.0))
            self.assertTrue(any(f"condition_ids={cid_hex}" in str(c) for c in ex._sync_session.get.call_args_list))

        # D) 0.0001 tick preservation in market_math_and_ticks & evaluate_early_tp_trigger
        self.assertAlmostEqual(canonical_tick_size(0.50, explicit_tick=0.0001), 0.0001, places=6)
        self.assertEqual(snap_price_to_tick(0.00054, "BUY", 0.0001), (0.0005, 0.0001))
        self.assertEqual(snap_price_to_tick(0.99941, "SELL", 0.0001), (0.9995, 0.0001))
        tp_sub = evaluate_early_tp_trigger(entry_px=0.85, live_bid=0.9500, live_ask=0.9504, tick_size=0.0001, near_par_bid=0.92)
        self.assertIsNotNone(tp_sub)
        self.assertAlmostEqual(tp_sub[0], 0.9501, places=4)

        # E) Fail-closed taker fee resolution + compute_v2_buy_effective_price + Dec 14 Nex maintenance gate
        now_f = 1_800_000_000.0
        harv, ex_h = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=False)
        ex_h.fee_error_tokens.add("TOK_FEE_ERR")
        sig_fee_err = {
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "sig_fee_err",
            "emitted_ts": now_f,
            "market_id": "M_FEE_ERR",
            "condition_id": "0x" + "e" * 64,
            "event_id": "EV_FE",
            "side": "YES",
            "token_id": "TOK_FEE_ERR",
            "execution_mode": "TAKER",
            "p_side_model": 0.60,
            "end_ts": now_f + 86400.0,
            "_override_book": {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.50", "size": "100"}], "_ws_ts": now_f},
        }
        res_fe = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_fee_err])
        self.assertEqual(res_fe["open_positions"], 0)
        self.assertEqual(ex_h.snipe_calls, [])

        # Dec 14 Nex maintenance window (`2026-12-14T06:30:00Z` = 1797229800.0) pauses Phases 1.5/2/3 cleanly!
        nex_ts = 1_797_229_800.0
        res_nex = step_v14_graduated_tournament_orchestrator(harv, now_ts=nex_ts, signals_override=[{**sig_fee_err, "emitted_ts": nex_ts, "token_id": "TOK_OK"}])
        self.assertTrue(res_nex.get("maintenance_paused"))
        self.assertEqual(ex_h.snipe_calls, [])

    # ------------------------------------------------------------------
    # 6. P0-6 + Tier-2: SLL Isolation, L1 Wall Cap, Step-In FIFO #1, T5B Cap, Preemption, T3E 50bps, Kelly & Bellman Exit
    # ------------------------------------------------------------------
    def test_08_p06_sll_isolation_l1_wall_cap_fifo1_stepin_t5b_cap_and_t3e_50bps(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=True)

        # A) 1c-spread L1 queue wall ($15,000 > $1,000) is REJECTED!
        sig_wall = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_wall_1",
            "emitted_ts": now_f,
            "market_id": "M_WALL",
            "condition_id": "C_W",
            "event_id": "EV_W",
            "factor_key": "KMKR:KXNFLGAME:W1",
            "question": "Jaguars vs Bears",
            "side": "YES",
            "token_id": "T_WALL",
            "p_side_model": 0.525,
            "limit_px": 0.50,
            "edge_bps": 250.0,
            "execution_mode": "POST_ONLY_MAKER",
            "game_start_ts": now_f + 12 * 3600.0,
            "end_ts": now_f + 16 * 3600.0,
            "_override_book": {"bids": [{"price": "0.50", "size": "30000"}], "asks": [{"price": "0.51", "size": "30000"}], "_ws_ts": now_f},
        }
        res_w = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_wall])
        self.assertEqual(res_w["active_quotes"], 0)

        # B) 2c-spread wide book steps +1 tick to FIFO #1 (0.50 -> 0.51), recomputes true edge_bps (150 bps not 250 bps),
        #    AND sets graduated_quote_inflight=True, live_maker_anchor_inflight=False!
        sig_step = {
            **sig_wall,
            "signal_id": "sig_step_1",
            "market_id": "M_STEP",
            "event_id": "EV_STEP",
            "token_id": "T_STEP",
            "p_side_model": 0.525,
            "limit_px": 0.50,
            "edge_bps": 250.0,
            "_override_book": {"bids": [{"price": "0.50", "size": "30000"}], "asks": [{"price": "0.52", "size": "30000"}], "_ws_ts": now_f},
        }
        res_st = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_step])
        self.assertEqual([a["action"] for a in res_st["actions"]], ["MAKER_QUOTE_POSTED"])
        q_st = harv._grad_tourn_active_quotes["M_STEP"]
        self.assertAlmostEqual(q_st["limit_px"], 0.51, places=4)
        self.assertAlmostEqual(q_st["edge_bps"], 150.0, places=1)
        mir_q = harv.pending_entry_intents["GTRN_Q_M_STEP"]
        self.assertTrue(mir_q["graduated_quote_inflight"])
        self.assertFalse(mir_q["live_maker_anchor_inflight"])

        # C) T5B concurrent resting quotes capped at 6!
        sigs_t5b = []
        for idx in range(8):
            sigs_t5b.append({
                **sig_step,
                "signal_id": f"sig_t5b_cap_{idx}",
                "market_id": f"M_T5B_{idx}",
                "event_id": f"EV_T5B_{idx}",
                "factor_key": f"KMKR:KXNFLGAME:CAP_{idx}",
                "token_id": f"T_T5B_{idx}",
            })
        harv_c6, _ = _mk_harv(
            now_ts=now_f,
            bankroll=400.0,
            dry_run=True,
            rb_override={"barbell_t5b_max_resting_quotes": 6},
        )
        step_v14_graduated_tournament_orchestrator(harv_c6, now_ts=now_f, signals_override=sigs_t5b)
        self.assertEqual(len(harv_c6._grad_tourn_active_quotes), 6)

        # D) T3E physical weather lock allows 50 bps net edge when p_side_model >= 0.985!
        harv_3e, ex_3e = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=True)
        sig_3e = {
            "source": "BARBELL",
            "track_id": "T3E_LIVE_METAR_WEATHER_LOCK",
            "signal_id": "sig_3e_50bps",
            "emitted_ts": now_f,
            "market_id": "M_3E_50",
            "condition_id": "C_3E",
            "event_id": "EV_3E",
            "factor_key": "METAR:KLGA:2026-12-06",
            "question": "Highest temp in NYC <= 40F?",
            "side": "NO",
            "token_id": "T_3E_50",
            "p_side_model": 0.993,
            "fee_rate": 0.01,
            "fee_exponent": 1.0,
            "execution_mode": "TAKER",
            "end_ts": now_f + 3 * 3600.0,
            "_override_book": {"bids": [{"price": "0.984", "size": "100"}], "asks": [{"price": "0.986", "size": "100"}], "_ws_ts": now_f},
        }
        res_3e = step_v14_graduated_tournament_orchestrator(harv_3e, now_ts=now_f, signals_override=[sig_3e])
        self.assertEqual([a["action"] for a in res_3e["actions"]], ["TAKER_FILLED"])
        # Verify max_ask_lim re-verified net edge cleanly!
        max_ceil_sent = ex_3e.snipe_calls[0]["max_price_ceiling"]
        self.assertGreaterEqual(0.993 - compute_v2_buy_effective_price(max_ceil_sent, 0.01, 1.0), 0.005 - 1e-6)

        # E) _read_recent_signals reads up to lines[-600:] (was dropping beyond 120!)
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "sigs.jsonl"
            lines = [json.dumps({"signal_id": f"s_{i}", "emitted_ts": now_f, "ttl_sec": 90.0}) for i in range(250)]
            sp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            got = _read_recent_signals(sp, now_ts=now_f, max_age_sec=90.0)
            self.assertEqual(len(got), 250)

    def test_09_tier2_correlated_kelly_multi_preempt_and_bellman_ev_exit(self) -> None:
        now_f = 1_800_000_000.0

        # A) Correlated Fractional Kelly sizing behavior across regimes
        # Low-prob lottery (c=0.14, p=0.21, n=0) -> floored at 2.5% NAV = $5.00
        self.assertAlmostEqual(compute_correlated_kelly_clip_usd(nav_usd=200.0, p_model=0.21, entry_cost_px=0.14, n_same_factor=0), 5.00, places=2)
        # Mid-price edge (c=0.50, p=0.65, n=0) -> p_shrunk=0.62, f*=0.24, 0.32*0.24=7.68% -> $15.36
        self.assertAlmostEqual(compute_correlated_kelly_clip_usd(nav_usd=200.0, p_model=0.65, entry_cost_px=0.50, n_same_factor=0), 15.36, places=2)
        # Same trade with 2 correlated positions -> divisor (1 + 1.2) = 2.2 -> 3.49% -> $6.98
        self.assertAlmostEqual(compute_correlated_kelly_clip_usd(nav_usd=200.0, p_model=0.65, entry_cost_px=0.50, n_same_factor=2), 6.98, places=2)
        # High-certainty lock (c=0.90, p=0.96, n=0) -> capped at 12% NAV = $24.00
        self.assertAlmostEqual(compute_correlated_kelly_clip_usd(nav_usd=200.0, p_model=0.96, entry_cost_px=0.90, n_same_factor=0), 24.00, places=2)

        # B) Preempting multiple (>=2, up to 3) far-dated / end_ts==0 victims when free_collat is tight!
        harv_mp, ex_mp = _mk_harv(now_ts=now_f, bankroll=100.0, dry_run=False)
        for i in range(3):
            harv_mp._grad_tourn_active_quotes[f"M_VIC_{i}"] = {
                "order_id": f"OID_VIC_{i}",
                "market_id": f"M_VIC_{i}",
                "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "live_sleeve": "BARBELL_T5B_KALSHI_MKR",
                "side": "YES",
                "token_id": f"T_VIC_{i}",
                "limit_px": 0.50,
                "p_side_model": 0.515,
                "edge_bps": 150.0,
                "shares": 5.0,
                "notional_usd": 2.50,
                "end_ts": 0.0 if i == 0 else (now_f + 24 * 3600.0),  # victim 0 has end_ts==0 -> MUST be preemptable!
                "quoted_ts": now_f - 100.0,
                "quote_ttl_sec": 3600.0,
            }
        # Reserve an additional $76.50 non-victim intent so free_collat = 100 - (76.5 + 7.5) - 15 = $1.00!
        # Fast trade wants ~$5.20 (5.2% of $100 NAV) -> must preempt >= 2 victims ($1 + $2.50 + $2.50 = $6.00 >= $5.20)!
        harv_mp.pending_entry_intents["OTHER_RES"] = {"market_id": "M_OTHER", "sleeve": "SP2_NBA_ENDGAME_LOCK", "notional_usd": 76.50}
        from src.polymarket_research.graduated_tournament_live_executor import _sync_graduated_state_mirrors
        _sync_graduated_state_mirrors(harv_mp, harv_mp._grad_tourn_active_quotes, harv_mp._grad_tourn_open_positions, now_f)
        sig_fast = {
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "sig_fast_mp",
            "emitted_ts": now_f,
            "market_id": "M_FAST_MP",
            "condition_id": "0x" + "f" * 64,
            "event_id": "EV_FMP",
            "side": "YES",
            "token_id": "T_FAST_MP",
            "p_side_model": 0.70,
            "execution_mode": "TAKER",
            "end_ts": now_f + 2 * 3600.0,
            "_override_book": {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.50", "size": "100"}], "_ws_ts": now_f},
        }
        res_mp = step_v14_graduated_tournament_orchestrator(harv_mp, now_ts=now_f, signals_override=[sig_fast])
        acts_mp = [a["action"] for a in res_mp["actions"]]
        self.assertGreaterEqual(acts_mp.count("MAKER_QUOTE_PREEMPTED_FOR_VELOCITY"), 2)
        self.assertIn("TAKER_FILLED", acts_mp)
        self.assertIn("OID_VIC_0", ex_mp.canceled)  # end_ts == 0 victim WAS preempted!

        # C) Model-Aware Bellman EV Exit unit rules
        # 1. Surging-winner guard: p_curr=0.34 > lb+0.05 (0.20+0.05=0.25) and roi=43% < 60% -> HOLD!
        self.assertIsNone(
            evaluate_early_tp_trigger(
                entry_px=0.14, live_bid=0.20, live_ask=0.22, p_side_model=0.22, p_curr=0.34, min_roi=0.28, min_gain_px=0.06
            )
        )
        # Same surging winner once ROI >= 60% (0.14 -> 0.23, roi=64.3%) -> exits CONVEX_ROI_LOCK!
        hit_60 = evaluate_early_tp_trigger(
            entry_px=0.14, live_bid=0.23, live_ask=0.25, p_side_model=0.22, p_curr=0.34, min_roi=0.28, min_gain_px=0.06
        )
        self.assertIsNotNone(hit_60)
        self.assertEqual(hit_60[1], "CONVEX_ROI_LOCK")

        # 2. Converged Profit-Take: $0.45 -> $0.51 / $0.52 with p_curr=0.52 (roi=13.3% < 28%, yet converged!)
        hit_conv = evaluate_early_tp_trigger(
            entry_px=0.45, live_bid=0.51, live_ask=0.52, p_side_model=0.54, p_curr=0.52, min_roi=0.28, min_gain_px=0.06
        )
        self.assertIsNotNone(hit_conv)
        self.assertEqual(hit_conv[1], "CONVERGED_PROFIT_TAKE")
        self.assertAlmostEqual(hit_conv[0], 0.52, places=4)

        # 3. Negative-EV Salvage Exit (fresh p_curr only!): maker at +4c, immediate taker at +6c!
        hit_slv_m = evaluate_early_tp_trigger(
            entry_px=0.45, live_bid=0.38, live_ask=0.40, p_curr=0.335, p_curr_fresh=True, fee_per_share=0.0
        )
        self.assertIsNotNone(hit_slv_m)
        self.assertEqual(hit_slv_m[1], "NEG_EV_SALVAGE_MAKER")
        self.assertAlmostEqual(hit_slv_m[0], 0.39, places=4)

        hit_slv_t = evaluate_early_tp_trigger(
            entry_px=0.45, live_bid=0.38, live_ask=0.40, p_curr=0.31, p_curr_fresh=True, fee_per_share=0.0
        )
        self.assertIsNotNone(hit_slv_t)
        self.assertEqual(hit_slv_t[1], "NEG_EV_SALVAGE_TAKER")
        self.assertAlmostEqual(hit_slv_t[0], 0.38, places=4)

        # D) End-to-end Phase 1.5 with barbell_live_fair_probs.json (wrapped schema + buried TP repeg!)
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "barbell_live_fair_probs.json"
            fp.write_text(
                json.dumps({
                    "updated_ts": now_f - 10.0,
                    "markets": {
                        "M_SLV_NO": {"p_yes": 0.72, "ts": now_f - 10.0, "track_id": "T2B_SPORTS_SHARP_ANCHOR"},  # p_no = 0.28!
                        "M_STALE": {"p_yes": 0.90, "ts": now_f - 400.0},  # stale > 300s -> ignored!
                    },
                }),
                encoding="utf-8",
            )
            loaded = _load_barbell_live_fair_probs(now_f, primary_path=fp)
            self.assertIn("M_SLV_NO", loaded)
            self.assertNotIn("M_STALE", loaded)

            harv_ev, ex_ev = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=True)
            harv_ev._grad_tourn_open_positions["M_SLV_NO"] = {
                "slot_id": "GTRN_SLV_NO",
                "market_id": "M_SLV_NO",
                "source": "BARBELL",
                "track_id": "T2B_SPORTS_SHARP_ANCHOR",
                "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
                "side": "NO",
                "token_id": "TOK_SLV_NO",
                "shares": 15.0,
                "entry_px": 0.45,
                "cost_usd": 6.75,
                "end_ts": now_f + 7200.0,
                "_override_tp_book": {"bids": [{"price": "0.36", "size": "100"}], "asks": [{"price": "0.38", "size": "100"}], "_ws_ts": now_f},
            }
            # p_curr for NO = 1 - 0.72 = 0.28; live_bid = 0.36 -> +8c >= +6c -> NEG_EV_SALVAGE_TAKER!
            res_ev = step_v14_graduated_tournament_orchestrator(harv_ev, now_ts=now_f, signals_override=[], fair_probs_path=fp)
            self.assertEqual([a["action"] for a in res_ev["actions"]], ["NEG_EV_SALVAGE_TAKER_FILLED"])
            self.assertEqual(len(ex_ev.unwind_calls), 1)
            self.assertNotIn("M_SLV_NO", harv_ev._grad_tourn_open_positions)

            # Buried TP repeg: target_exit_price=0.58 while live_ask dropped to 0.55 (only 1c bid drop < 3c!) -> cancels immediately!
            harv_ev._grad_tourn_open_positions["M_BUR_TP"] = {
                "slot_id": "GTRN_BUR_TP",
                "market_id": "M_BUR_TP",
                "source": "BARBELL",
                "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
                "side": "YES",
                "token_id": "TOK_BUR_TP",
                "shares": 15.0,
                "entry_px": 0.40,
                "cost_usd": 6.0,
                "end_ts": now_f + 7200.0,
                "exit_order_id": "OID_BUR_TP",
                "exit_order_status": "RESTING_TP_MAKER",
                "target_exit_price": 0.58,
                "tp_trigger_bid": 0.55,
                "tp_posted_ts": now_f - 20.0,
                "_override_tp_book": {"bids": [{"price": "0.54", "size": "100"}], "asks": [{"price": "0.55", "size": "100"}], "_ws_ts": now_f},
            }
            ex_ev.order_statuses["OID_BUR_TP"] = {"status": "LIVE", "size_matched": 0.0}
            res_btp = step_v14_graduated_tournament_orchestrator(harv_ev, now_ts=now_f, signals_override=[], fair_probs_path=fp)
            self.assertIn("OID_BUR_TP", ex_ev.canceled)
            self.assertEqual([a["action"] for a in res_btp["actions"]], ["EARLY_TP_MAKER_CANCELED"])

    # ------------------------------------------------------------------
    # 7. Phase 3B Adversarial Tests: Live Bug #1 (T3E Near-Par Protection & Salvage Guards),
    #    Live Bug #2 (Persistent 24h Post-Early-Exit Lockout), P0-1 (PreSignedOrderLadderCache V2),
    #    P0-2 (Kelly Canary Cap Parity), & PCL-067/PCL-068 Invariants
    # ------------------------------------------------------------------
    def test_10_phase3b_t3e_near_par_protection_24h_lockout_kelly_canary_cap_and_v1_order_ver(self) -> None:
        from src.polymarket_research.polymarket_live_executor import (
            PreSignedOrderLadderCache,
            infer_market_order_version,
        )

        now_f = 1_800_000_000.0

        # A) Exact Dallas 70-71F T3E production repro (Live Bug #1):
        #    Bought @ $0.94, live_bid = $0.970, live_ask = $0.978, p_side_model = 0.994 -> MUST NOT dump!
        self.assertIsNone(
            evaluate_early_tp_trigger(
                entry_px=0.94,
                live_bid=0.970,
                live_ask=0.978,
                tick_size=0.001,
                p_side_model=0.994,
                p_curr=0.994,
                p_curr_fresh=True,
                near_par_bid=0.92,
                track_id="T3E_LIVE_METAR_WEATHER_LOCK",
                sleeve="BARBELL_T3E_METAR_LOCK",
            )
        )
        # Even if p_curr drifts mildly (0.90 >= 0.85) or generic entry_px >= 0.88 without T3E track -> MUST NOT dump!
        self.assertIsNone(
            evaluate_early_tp_trigger(
                entry_px=0.94,
                live_bid=0.970,
                live_ask=0.978,
                tick_size=0.001,
                p_side_model=0.994,
                p_curr=0.89,
                p_curr_fresh=True,
                near_par_bid=0.92,
                track_id="T3E_LIVE_METAR_WEATHER_LOCK",
            )
        )
        self.assertIsNone(
            evaluate_early_tp_trigger(
                entry_px=0.90,
                live_bid=0.96,
                live_ask=0.97,
                tick_size=0.01,
                p_side_model=0.95,
                near_par_bid=0.92,
            )
        )
        # Fires NEAR_PAR_LOCK ONLY when live_bid >= 0.992 AND gain >= 0.01 (works with 0.001 and 0.0001 ticks!)
        hit_t3e_par = evaluate_early_tp_trigger(
            entry_px=0.94,
            live_bid=0.992,
            live_ask=0.994,
            tick_size=0.001,
            p_side_model=0.994,
            near_par_bid=0.92,
            track_id="T3E_LIVE_METAR_WEATHER_LOCK",
        )
        self.assertIsNotNone(hit_t3e_par)
        self.assertEqual(hit_t3e_par[1], "NEAR_PAR_LOCK")
        self.assertAlmostEqual(hit_t3e_par[0], 0.993, places=4)

        hit_t3e_sub = evaluate_early_tp_trigger(
            entry_px=0.94,
            live_bid=0.9920,
            live_ask=0.9924,
            tick_size=0.0001,
            near_par_bid=0.92,
            track_id="T3E_LIVE_METAR_WEATHER_LOCK",
        )
        self.assertIsNotNone(hit_t3e_sub)
        self.assertEqual(hit_t3e_sub[1], "NEAR_PAR_LOCK")
        self.assertAlmostEqual(hit_t3e_sub[0], 0.9921, places=4)

        # Salvage guards:
        # 1. NEVER fire NEG_EV_SALVAGE_TAKER when live_bid > entry_px (only 0%-fee passive maker allowed!)
        hit_above_ep = evaluate_early_tp_trigger(
            entry_px=0.45,
            live_bid=0.52,
            live_ask=0.54,
            p_side_model=0.60,
            p_curr=0.42,
            p_curr_fresh=True,
            fee_per_share=0.0,
        )
        self.assertIsNotNone(hit_above_ep)
        self.assertEqual(hit_above_ep[1], "NEG_EV_SALVAGE_MAKER")
        # 2. NEVER fire NEG_EV_SALVAGE_TAKER unless p_curr dropped >= 0.06 below p_side_model!
        hit_small_drop = evaluate_early_tp_trigger(
            entry_px=0.50,
            live_bid=0.48,
            live_ask=0.50,
            p_side_model=0.45,
            p_curr=0.41,  # only 0.04 below p_side_model, even though net_bid - p_curr = 0.07 >= 0.06!
            p_curr_fresh=True,
            fee_per_share=0.0,
        )
        self.assertIsNotNone(hit_small_drop)
        self.assertEqual(hit_small_drop[1], "NEG_EV_SALVAGE_MAKER")
        # 3. Catastrophic T3E reversal (p_curr < 0.85, net_bid >= p_curr + 0.08, lb <= ep, drop >= 0.06) DOES salvage!
        hit_t3e_cat = evaluate_early_tp_trigger(
            entry_px=0.94,
            live_bid=0.70,
            live_ask=0.72,
            p_side_model=0.994,
            p_curr=0.50,
            p_curr_fresh=True,
            fee_per_share=0.0,
            track_id="T3E_LIVE_METAR_WEATHER_LOCK",
        )
        self.assertIsNotNone(hit_t3e_cat)
        self.assertEqual(hit_t3e_cat[1], "NEG_EV_SALVAGE_TAKER")

        # B) Persistent 24-Hour Post-Early-Exit Re-Entry Lockout (Live Bug #2):
        #    Position closes via EARLY_TP_MAKER_FILLED -> same (mkt, YES) blocked 1.6s later AND across restart,
        #    while opposite side (mkt, NO) and different market pass cleanly!
        harv_lo, ex_lo = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=True)
        harv_lo._grad_tourn_open_positions["7572143"] = {
            "slot_id": "GTRN_DALLAS",
            "market_id": "7572143",
            "condition_id": "0x" + "1" * 64,
            "event_id": "EV_DAL",
            "source": "BARBELL",
            "track_id": "T2B_SPORTS_SHARP_ANCHOR",
            "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
            "side": "YES",
            "token_id": "TOK_DAL_Y",
            "shares": 12.0,
            "entry_px": 0.40,
            "cost_usd": 4.80,
            "end_ts": now_f + 7200.0,
            "exit_order_id": "OID_DAL_TP",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.60,
            "tp_trigger_bid": 0.59,
            "tp_posted_ts": now_f - 30.0,
        }
        ex_lo.order_statuses["OID_DAL_TP"] = {"status": "MATCHED", "size_matched": 12.0}
        sig_rebuy_same = {
            "source": "BARBELL",
            "track_id": "T2B_SPORTS_SHARP_ANCHOR",
            "signal_id": "sig_dal_rebuy_1",
            "emitted_ts": now_f + 1.6,
            "market_id": "7572143",
            "condition_id": "0x" + "1" * 64,
            "event_id": "EV_DAL",
            "side": "YES",
            "token_id": "TOK_DAL_Y",
            "p_side_model": 0.72,
            "execution_mode": "TAKER",
            "game_start_ts": now_f + 3600.0,
            "end_ts": now_f + 7200.0,
            "_override_book": {"bids": [{"price": "0.59", "size": "100"}], "asks": [{"price": "0.60", "size": "100"}], "_ws_ts": now_f + 1.6},
        }
        # Step 1: Phase 1.5 fills Early TP & stamps early_tp_exit=True; Phase 3 (same cycle) blocks re-buy!
        _open_meta = lambda _mid: {"closed": False}
        res_lo1 = step_v14_graduated_tournament_orchestrator(harv_lo, now_ts=now_f, signals_override=[{**sig_rebuy_same, "emitted_ts": now_f}], meta_fetcher=_open_meta)
        self.assertEqual([a["action"] for a in res_lo1["actions"]], ["EARLY_TP_MAKER_FILLED"])
        self.assertEqual(ex_lo.snipe_calls, [])
        self.assertTrue(harv_lo.closed_positions[-1].get("early_tp_exit"))
        # Step 2: Simulate full harvester restart (wipe in-memory `_grad_tourn_tp_closed_mids`), keep `closed_positions`!
        harv_lo._grad_tourn_tp_closed_mids = {}
        res_lo2 = step_v14_graduated_tournament_orchestrator(
            harv_lo, now_ts=now_f + 1.6, signals_override=[{**sig_rebuy_same, "signal_id": "sig_dal_rebuy_2"}], meta_fetcher=_open_meta
        )
        self.assertEqual(ex_lo.snipe_calls, [], "Restart MUST NOT bypass 24h post-early-exit lockout!")
        self.assertEqual(res_lo2["open_positions"], 0)
        # Step 3: Opposite side ("NO") on same market AND different market ("7572999") MUST pass cleanly!
        sig_opp_side = {
            **sig_rebuy_same,
            "signal_id": "sig_dal_opp_no",
            "side": "NO",
            "token_id": "TOK_DAL_N",
            "emitted_ts": now_f + 10.0,
            "_override_book": {"bids": [{"price": "0.38", "size": "100"}], "asks": [{"price": "0.40", "size": "100"}], "_ws_ts": now_f + 10.0},
        }
        sig_other_mkt = {
            **sig_rebuy_same,
            "signal_id": "sig_other_mkt",
            "market_id": "7572999",
            "event_id": "EV_OTHER",
            "token_id": "TOK_OTHER_Y",
            "emitted_ts": now_f + 10.0,
            "_override_book": {"bids": [{"price": "0.58", "size": "100"}], "asks": [{"price": "0.60", "size": "100"}], "_ws_ts": now_f + 10.0},
        }
        res_lo3 = step_v14_graduated_tournament_orchestrator(
            harv_lo, now_ts=now_f + 10.0, signals_override=[sig_opp_side, sig_other_mkt], meta_fetcher=_open_meta
        )
        self.assertEqual(res_lo3["open_positions"], 2)
        self.assertEqual(len(ex_lo.snipe_calls), 2)

        # C) P0-2 Kelly strictly respects operator 3% canary ceiling AND scales T3E physical lock up to 10% NAV!
        harv_can, ex_can = _mk_harv(
            now_ts=now_f, bankroll=209.21, dry_run=True, rb_override={"barbell_canary_max_nav_pct": 0.030}
        )
        sig_can = {
            "source": "BARBELL",
            "track_id": "T2B_SPORTS_SHARP_ANCHOR",
            "signal_id": "sig_can_3pct",
            "emitted_ts": now_f,
            "market_id": "M_CAN_3",
            "condition_id": "0x" + "2" * 64,
            "event_id": "EV_CAN_3",
            "side": "YES",
            "token_id": "TOK_CAN_3",
            "p_side_model": 0.72,
            "execution_mode": "TAKER",
            "suggested_notional_usd": 50.0,
            "game_start_ts": now_f + 3600.0,
            "end_ts": now_f + 7200.0,
            "_override_book": {"bids": [{"price": "0.58", "size": "100"}], "asks": [{"price": "0.60", "size": "100"}], "_ws_ts": now_f},
        }
        step_v14_graduated_tournament_orchestrator(harv_can, now_ts=now_f, signals_override=[sig_can])
        self.assertEqual(len(ex_can.snipe_calls), 1)
        self.assertLessEqual(ex_can.snipe_calls[0]["notional_usd"], 209.21 * 0.030 + 0.02)

        # T3E physical lock (5.2% base, no per-track override) scales up to 10% NAV (~$20 on $200 NAV)!
        harv_3es, ex_3es = _mk_harv(
            now_ts=now_f,
            bankroll=200.0,
            dry_run=True,
            rb_override={"barbell_canary_max_nav_pct": 0.052, "barbell_track_nav_pct_overrides": {}},
        )
        sig_3es = {
            "source": "BARBELL",
            "track_id": "T3E_LIVE_METAR_WEATHER_LOCK",
            "signal_id": "sig_3e_scale",
            "emitted_ts": now_f,
            "market_id": "M_3E_SCALE",
            "condition_id": "0x" + "3" * 64,
            "event_id": "EV_3E_S",
            "side": "YES",
            "token_id": "TOK_3E_S",
            "p_side_model": 0.994,
            "execution_mode": "TAKER",
            "suggested_notional_usd": 25.0,
            "end_ts": now_f + 3600.0,
            "_override_book": {"bids": [{"price": "0.94", "size": "100"}], "asks": [{"price": "0.95", "size": "100"}], "_ws_ts": now_f},
        }
        step_v14_graduated_tournament_orchestrator(harv_3es, now_ts=now_f, signals_override=[sig_3es])
        self.assertEqual(len(ex_3es.snipe_calls), 1)
        self.assertAlmostEqual(ex_3es.snipe_calls[0]["notional_usd"], 20.0, delta=0.05)

        # D) PCL-067 + P0-1 PreSignedOrderLadderCache default order_version == 2 & PCL-068 no-buried-quote guard
        self.assertEqual(infer_market_order_version({"version": "v1", "positionIds": ["123"]}), 2)
        self.assertEqual(infer_market_order_version({"version": "v2", "positionIds": ["123"]}), 3)
        cache = PreSignedOrderLadderCache(ttl_seconds=60.0)
        self.assertTrue(cache.store_presigned_order(token_id="TOK_V2_DEF", price=0.50, shares=10.0, signed_order={"ok": True}))
        self.assertTrue(cache.has_fresh("TOK_V2_DEF", 0.50, 10.0, min_remaining_sec=0.0, order_version=2))
        self.assertFalse(cache.has_fresh("TOK_V2_DEF", 0.50, 10.0, min_remaining_sec=0.0, order_version=3))

        # PCL-068 no-buried-quote: buried limit_px (0.45 < live_bid 0.50) with insufficient edge at live_bid is SKIPPED!
        harv_nb, ex_nb = _mk_harv(now_ts=now_f, bankroll=200.0, dry_run=True)
        sig_buried = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_buried_nb",
            "emitted_ts": now_f,
            "market_id": "M_BUR_NB",
            "condition_id": "0x" + "4" * 64,
            "event_id": "EV_BUR_NB",
            "side": "YES",
            "token_id": "TOK_BUR_NB",
            "p_side_model": 0.505,  # only 50 bps over live_bid 0.50 (< 150 bps upgrade edge!)
            "limit_px": 0.45,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 7200.0,
            "_override_book": {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}], "_ws_ts": now_f},
        }
        res_nb = step_v14_graduated_tournament_orchestrator(harv_nb, now_ts=now_f, signals_override=[sig_buried])
        self.assertEqual(res_nb["active_quotes"], 0)
        self.assertEqual(ex_nb.maker_posts, [])

    # ------------------------------------------------------------------
    # 8. Final Pre-Deploy Hardening: Cross-Date Same-(asset, strike, side) Stacking Cap
    # ------------------------------------------------------------------
    def test_11_cross_date_same_strike_stacking_cap_and_restart_persistence(self) -> None:
        from src.polymarket_research.graduated_tournament_live_executor import _extract_crypto_strike_key

        now_f = 1_800_000_000.0

        # A) Canonical extractor unit checks (explicit fields, dollar/$k text fallback, factor_key, & non-crypto None)
        self.assertEqual(
            _extract_crypto_strike_key({"question": "Will the price of Ethereum be above $1,300 on December 6?", "side": "NO"}),
            ("ETH", 1300.0, "NO"),
        )
        self.assertEqual(
            _extract_crypto_strike_key({"question": "Will ETH close <= $1,300 on Dec 7?", "side": "NO"}),
            ("ETH", 1300.0, "NO"),
        )
        self.assertEqual(
            _extract_crypto_strike_key({"asset": "ETH", "strike": 1300.0, "side": "NO", "question": ""}),
            ("ETH", 1300.0, "NO"),
        )
        self.assertEqual(
            _extract_crypto_strike_key({"question": "Will BTC close above $100k on Dec 8?", "side": "YES"}),
            ("BTC", 100000.0, "YES"),
        )
        self.assertEqual(
            _extract_crypto_strike_key({"factor_key": "T4B:SOL:130", "side": "NO", "question": ""}),
            ("SOL", 130.0, "NO"),
        )
        # Non-crypto markets return None (never falsely capped!)
        self.assertIsNone(_extract_crypto_strike_key({"question": "Panthers vs. Vikings", "side": "YES"}))
        self.assertIsNone(_extract_crypto_strike_key({"question": "Will NVDA close above $150?", "side": "NO"}))
        self.assertIsNone(_extract_crypto_strike_key({"question": "Highest temp at KLGA above 50F?", "side": "NO"}))

        # B) Exact Owner repro: ETH <= $1,300 across Dec 6, Dec 7, Dec 8 CANNOT triple-stack!
        #    Give plenty of Scenario Wall headroom ($60 factor cap) so Scenario Wall does not mask the cap!
        harv, ex = _mk_harv(
            now_ts=now_f,
            bankroll=250.0,
            dry_run=True,
            rb_override={
                "non_r0_max_per_factor_direction_usd": 60.0,
                "non_r0_max_per_factor_direction_nav_pct": 0.30,
                "non_r0_max_per_macro_factor_usd": 80.0,
                "non_r0_max_per_macro_factor_nav_pct": 0.40,
                "barbell_crypto_convex_max_tte_days": 7.5,
            },
        )
        bk_eth = {"bids": [{"price": "0.18", "size": "200"}], "asks": [{"price": "0.20", "size": "200"}], "_ws_ts": now_f}
        sig_dec6 = {
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "sig_eth1300_dec6",
            "emitted_ts": now_f,
            "market_id": "M_ETH1300_DEC6",
            "condition_id": "0x" + "a1" * 32,
            "event_id": "EV_ETH_DEC6",
            "question": "Will the price of Ethereum be above $1,300 on December 6?",
            "asset": "ETH",
            "strike": 1300.0,
            "side": "NO",
            "token_id": "TOK_ETH1300_DEC6",
            "p_side_model": 0.35,
            "execution_mode": "TAKER",
            "end_ts": now_f + 12 * 3600.0,
            "_override_book": bk_eth,
        }
        sig_dec7 = {
            # Deliberately omit explicit asset/strike to prove question-text fallback parsing blocks it too!
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "sig_eth1300_dec7",
            "emitted_ts": now_f,
            "market_id": "M_ETH1300_DEC7",
            "condition_id": "0x" + "a2" * 32,
            "event_id": "EV_ETH_DEC7",
            "question": "Will the price of Ethereum be above $1,300 on December 7?",
            "side": "NO",
            "token_id": "TOK_ETH1300_DEC7",
            "p_side_model": 0.35,
            "execution_mode": "TAKER",
            "end_ts": now_f + 36 * 3600.0,
            "_override_book": bk_eth,
        }
        sig_dec8 = {
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "sig_eth1300_dec8",
            "emitted_ts": now_f,
            "market_id": "M_ETH1300_DEC8",
            "condition_id": "0x" + "a3" * 32,
            "event_id": "EV_ETH_DEC8",
            "question": "Will ETH close <= $1,300 on December 8?",
            "asset": "ETH",
            "strike": 1300.0,
            "side": "NO",
            "token_id": "TOK_ETH1300_DEC8",
            "p_side_model": 0.35,
            "execution_mode": "TAKER",
            "end_ts": now_f + 60 * 3600.0,
            "_override_book": bk_eth,
        }
        res_stack = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f, signals_override=[sig_dec6, sig_dec7, sig_dec8]
        )
        self.assertEqual(res_stack["open_positions"], 1)
        self.assertEqual(len(ex.snipe_calls), 1)
        self.assertIn("M_ETH1300_DEC6", harv._grad_tourn_open_positions)
        self.assertNotIn("M_ETH1300_DEC7", harv._grad_tourn_open_positions)
        self.assertNotIn("M_ETH1300_DEC8", harv._grad_tourn_open_positions)
        cap_acts = [a for a in res_stack["actions"] if a.get("action") == "CROSS_DATE_SAME_STRIKE_CAP"]
        self.assertEqual(len(cap_acts), 2)
        self.assertEqual({a["market_id"] for a in cap_acts}, {"M_ETH1300_DEC7", "M_ETH1300_DEC8"})
        self.assertTrue(all("CROSS_DATE_SAME_STRIKE_CAP:ETH:1300:NO" in str(a.get("reason") or "") for a in cap_acts))
        # Verify asset & strike persisted on BOTH internal position and active_positions mirror!
        p_dec6 = harv._grad_tourn_open_positions["M_ETH1300_DEC6"]
        self.assertEqual(p_dec6.get("asset"), "ETH")
        self.assertAlmostEqual(p_dec6.get("strike"), 1300.0, places=4)
        mir_dec6 = harv.active_positions[p_dec6["slot_id"]]
        self.assertEqual(mir_dec6.get("asset"), "ETH")
        self.assertAlmostEqual(mir_dec6.get("strike"), 1300.0, places=4)

        # C) Simulated harvester restart: wipe in-memory positions & re-hydrate from active_positions mirror!
        harv._grad_tourn_open_positions = {}
        harv._grad_tourn_hydrated = False
        sig_dec9 = {
            **sig_dec8,
            "signal_id": "sig_eth1300_dec9",
            "market_id": "M_ETH1300_DEC9",
            "event_id": "EV_ETH_DEC9",
            "token_id": "TOK_ETH1300_DEC9",
            "question": "Ethereum Dec 9",  # relies on persisted asset/strike from mirror + explicit signal!
            "emitted_ts": now_f + 5.0,
            "_override_book": {**bk_eth, "_ws_ts": now_f + 5.0},
        }
        res_rst = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 5.0, signals_override=[sig_dec9])
        self.assertEqual(res_rst["open_positions"], 1)
        self.assertEqual(len(ex.snipe_calls), 1)
        self.assertTrue(any(a.get("action") == "CROSS_DATE_SAME_STRIKE_CAP" and a.get("market_id") == "M_ETH1300_DEC9" for a in res_rst["actions"]))

        # D) Different strike (ETH <= $1,400 NO), different asset (SOL <= $130 NO), & opposite side (ETH <= $1,300 YES) PASS!
        sig_diff_strike = {
            **sig_dec7,
            "signal_id": "sig_eth1400_dec7",
            "market_id": "M_ETH1400_DEC7",
            "event_id": "EV_ETH1400",
            "token_id": "TOK_ETH1400",
            "question": "Will the price of Ethereum be above $1,400 on December 7?",
            "emitted_ts": now_f + 10.0,
            "_override_book": {**bk_eth, "_ws_ts": now_f + 10.0},
        }
        sig_diff_asset = {
            **sig_dec7,
            "signal_id": "sig_sol130_dec7",
            "market_id": "M_SOL130_DEC7",
            "event_id": "EV_SOL130",
            "token_id": "TOK_SOL130",
            "question": "Will Solana be above $130 on December 7?",
            "emitted_ts": now_f + 10.0,
            "_override_book": {**bk_eth, "_ws_ts": now_f + 10.0},
        }
        sig_opp_side = {
            **sig_dec7,
            "signal_id": "sig_eth1300_yes_dec7",
            "market_id": "M_ETH1300_YES_DEC7",
            "event_id": "EV_ETH1300_Y",
            "token_id": "TOK_ETH1300_Y",
            "side": "YES",
            "emitted_ts": now_f + 10.0,
            "_override_book": {**bk_eth, "_ws_ts": now_f + 10.0},
        }
        res_ok = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f + 10.0, signals_override=[sig_diff_strike, sig_diff_asset, sig_opp_side]
        )
        self.assertEqual(res_ok["open_positions"], 4)
        self.assertEqual(len(ex.snipe_calls), 4)
        self.assertIn("M_ETH1400_DEC7", harv._grad_tourn_open_positions)
        self.assertIn("M_SOL130_DEC7", harv._grad_tourn_open_positions)
        self.assertIn("M_ETH1300_YES_DEC7", harv._grad_tourn_open_positions)

        # E) Resting MAKER quote on BTC >= $100k (Dec 6) ALSO blocks 2nd date BTC >= $100k (Dec 7) & persists asset/strike!
        bk_btc_mkr = {"bids": [{"price": "0.40", "size": "100"}], "asks": [{"price": "0.42", "size": "100"}], "_ws_ts": now_f + 20.0}
        sig_btc_q1 = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_btc100k_q1",
            "emitted_ts": now_f + 20.0,
            "market_id": "M_BTC100K_DEC6",
            "condition_id": "0x" + "b1" * 32,
            "event_id": "EV_BTC_D6",
            "question": "Will Bitcoin be above $100,000 on December 6?",
            "side": "YES",
            "token_id": "TOK_BTC_D6",
            "p_side_model": 0.48,
            "limit_px": 0.40,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 24 * 3600.0,
            "_override_book": bk_btc_mkr,
        }
        sig_btc_q2 = {
            **sig_btc_q1,
            "signal_id": "sig_btc100k_q2",
            "market_id": "M_BTC100K_DEC7",
            "condition_id": "0x" + "b2" * 32,
            "event_id": "EV_BTC_D7",
            "question": "Will BTC close above $100k on December 7?",
            "token_id": "TOK_BTC_D7",
            "end_ts": now_f + 48 * 3600.0,
        }
        res_q = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f + 20.0, signals_override=[sig_btc_q1, sig_btc_q2]
        )
        self.assertEqual(res_q["active_quotes"], 1)
        self.assertIn("M_BTC100K_DEC6", harv._grad_tourn_active_quotes)
        self.assertNotIn("M_BTC100K_DEC7", harv._grad_tourn_active_quotes)
        q_btc = harv._grad_tourn_active_quotes["M_BTC100K_DEC6"]
        self.assertEqual(q_btc.get("asset"), "BTC")
        self.assertAlmostEqual(q_btc.get("strike"), 100000.0, places=4)
        self.assertTrue(any(a.get("action") == "CROSS_DATE_SAME_STRIKE_CAP" and a.get("market_id") == "M_BTC100K_DEC7" for a in res_q["actions"]))

    def test_12_live_early_tp_partial_fill_incremental_booking_matches_onchain(self) -> None:
        """Exact repro of live GTRN_7477779 (18sh -> 5.04 -> 15.12 -> 18.0): LIVE partial fills
        must decrement pos['shares'] immediately so PAAAccountant sees 0.00 share discrepancy."""
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv(now_ts=now_f, bankroll=151.54, dry_run=True)
        harv._grad_tourn_hydrated = False
        harv.active_positions["GTRN_7477779_1"] = {
            "slot_id": "GTRN_7477779_1",
            "market_id": "7477779",
            "condition_id": "0x" + "77" * 32,
            "event_id": "1484736",
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
            "box_type": "GRADUATED_TOURNAMENT",
            "status": "POSITION_CONFIRMED",
            "side": "YES",
            "token_id": "TOK_7477779",
            "shares": 18.0,
            "gross_entry_shares": 18.0,
            "entry_px": 0.38,
            "cost_usd": 6.8824,
            "notional_usd": 6.8824,
            "end_ts": now_f + 48 * 3600.0,
            "exit_order_id": "OID_TP_7477779",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.349,
            "tp_trigger_bid": 0.348,
            "tp_posted_ts": now_f - 5.0,
            "tp_reason": "NEG_EV_SALVAGE_MAKER",
            "_override_tp_book": {
                "bids": [{"price": "0.348", "size": "100"}],
                "asks": [{"price": "0.349", "size": "100"}],
                "_ws_ts": now_f,
            },
        }
        ex.reserve_inventory("TOK_7477779", 18.0, reservation_id="OID_TP_7477779")

        # Tick 1: Order still LIVE, 5.04 shares filled -> pos['shares'] must immediately drop to 12.96!
        ex.order_statuses["OID_TP_7477779"] = {"status": "LIVE", "size_matched": 5.04}
        r1 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[], meta_fetcher=lambda mid: None)
        self.assertEqual(r1["open_positions"], 1)
        p1 = harv._grad_tourn_open_positions["7477779"]
        self.assertAlmostEqual(p1["shares"], 12.96, places=4)
        self.assertAlmostEqual(harv.active_positions["GTRN_7477779_1"]["shares"], 12.96, places=4)
        self.assertAlmostEqual(p1["tp_booked_partial_shares"], 5.04, places=4)
        self.assertEqual(p1["exit_order_id"], "OID_TP_7477779")
        self.assertAlmostEqual(harv.live_bankroll, 151.54 + 5.04 * 0.349, places=4)

        # Tick 2: Order still LIVE, cumulative 15.12 shares filled -> pos['shares'] drops to 2.88!
        ex.order_statuses["OID_TP_7477779"] = {"status": "LIVE", "size_matched": 15.12}
        p1["_override_tp_book"]["_ws_ts"] = now_f + 10.0
        r2 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 10.0, signals_override=[], meta_fetcher=lambda mid: None)
        self.assertEqual(r2["open_positions"], 1)
        p2 = harv._grad_tourn_open_positions["7477779"]
        self.assertAlmostEqual(p2["shares"], 2.88, places=4)
        self.assertAlmostEqual(harv.active_positions["GTRN_7477779_1"]["shares"], 2.88, places=4)
        self.assertAlmostEqual(p2["tp_booked_partial_shares"], 15.12, places=4)
        self.assertAlmostEqual(harv.live_bankroll, 151.54 + 15.12 * 0.349, places=4)

        # Tick 3: Order MATCHED at 18.0 -> final 2.88 booked (NO double-booking!), inventory released, closed cleanly!
        ex.order_statuses["OID_TP_7477779"] = {"status": "MATCHED", "size_matched": 18.0}
        r3 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 20.0, signals_override=[], meta_fetcher=lambda mid: None)
        self.assertEqual(r3["open_positions"], 0)
        self.assertNotIn("GTRN_7477779_1", harv.active_positions)
        self.assertIn("OID_TP_7477779", ex.released)
        self.assertAlmostEqual(harv.live_bankroll, 151.54 + 18.0 * 0.349, places=4)
        total_pnl = sum(float(c.get("net_pnl_usd", 0.0)) for c in harv.closed_positions)
        self.assertAlmostEqual(total_pnl, 18.0 * 0.349 - 6.8824, places=3)


if __name__ == "__main__":
    unittest.main()
