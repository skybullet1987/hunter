#!/usr/bin/env python3
"""
DOMINUS v8.3 — Harvester, Executor, WS Streams & Recorder Execution Audit Suite (`tests/test_v83_harvester_machine_gun_fixes.py`).

Covers all Phase 2 riskless execution & operational fixes (`unittest`):
  1. `polymarket_ws_streams`: 490-token shard cap evicts stale tail via `unsubscribe` without tearing down cached books.
  2. `polymarket_terminal_recorder`: 1H & 5m/15m/4h market rotations send `operation="unsubscribe"` frames.
  3. `polymarket_live_executor`: `execute_atomic_dominance_box_async` passes `price_hint=px, explicit_neg_risk=neg_risk` and both sync/async failure dicts expose `reason == stage`.
  4. `polymarket_live_harvester`:
     - `_d1_step4_commit_result` propagates failure `reason` cleanly.
     - Hook B `SYNTH_SPLIT_ROUTER` triggers on WS-book D1 boxes (`need_books=False`, `need_sep_opp=True`).
     - `PM_ENFORCE_V5_TIER_SLOTS=1` still allows `sll_maker_max_concurrent_slots=14` / `max_tot_sll=16` while preserving directional tier slot caps & `<10` `INTRADAY_D1_SLOT_RESERVED`.
     - Fast-clinch `0.998` Maker gate strictly requires `deterministic_clinch_verified is True`, `fee_rate == 0`, `0 < tte <= 14400`, and `net_bps_hr >= min_bps_hr` (`0.996` preserved for `proposed` / fee>0 / long TTE).
     - `bond1_fast_clinch_zerofee_taker_sweep`: FOK sweeps `<= 0.998` ask liquidity on verified/resolved `<=4h` zero-fee markets before falling through to passive `0.998` Maker bid on FOK cancel.
     - High-price `>=0.96` sub-cent `0.001` re-verification prevents `0.991` HTTP 400 when live CLOB returns `0.01`; WS tick callback preserves `respect_clob_400=True`.
     - Zero/low-ask `_cand_vel_supply_mult`, `sll_dead_book_max_hold_sec=20.0`, `sll_outbid_queue_ahead_usd=15.0`, `_fast_rotate_extra_repegs=5`, `sll_sticky_rank1_active_min_hold_sec=120.0`.
     - IPC `_fast_d1_cand_lines` (`maxlen=512`), `W_PRUNE1` datagram pre-filter, `(ek, cond)` `4.0s` cooldown + `active_passing_event_count`, and zero-trust `PermissionGate` clean pass.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_executor import OrderResult, PolymarketLiveExecutor
import src.polymarket_research.polymarket_live_harvester as harv_mod
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
import src.polymarket_research.polymarket_terminal_recorder as rec_mod
from src.polymarket_research.polymarket_terminal_recorder import L2OrderBook, PolymarketDualFeed1HRecorder
from src.polymarket_research.polymarket_ws_streams import PolymarketClobMarketWsTracker
import src.polymarket_research.riskless_protocol_v2_expansion as rp2_mod
import src.polymarket_research.stage_c_zero_loss_velocity as sc_mod


def _make_harv(tmp: str, *, bankroll: float = 263.70) -> tuple[PolymarketLiveHarvester, PolymarketLiveExecutor]:
    ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
    ex.auth_mode = "LIVE"
    ex.client = SimpleNamespace(_mock_children=None)
    ex.get_collateral_balance = lambda: bankroll
    ex.get_free_collateral = lambda: bankroll
    ex._resolve_live_synth_router_enabled = lambda _=None: True
    ex.get_token_metadata_async = mock.AsyncMock(
        side_effect=lambda tid, price_hint=None, explicit_neg_risk=None: (
            float(ex._tick_size_cache.get(tid) or 0.001),
            False,
        )
    )
    with (
        mock.patch.object(harv_mod, "DATA_DIR", Path(tmp)),
        mock.patch.object(harv_mod, "STATE_FILE", Path(tmp) / "state.json"),
    ):
        harv = PolymarketLiveHarvester(dry_run=True)
    harv.state_file = Path(tmp) / "state.json"
    harv.dry_run = False
    harv.holistic_v5_live_mode = True
    harv.enforce_event_concentration_cap = True
    harv.enforce_bond1_smart_queue = True
    harv.executor = ex
    harv.live_bankroll = bankroll
    harv._last_known_collateral = bankroll
    harv._startup_reconciled = True
    harv._wallet_token_balance = lambda _t: (0.0, 0.0)
    harv.save_state = lambda: None
    return harv, ex


def _graduated_map_ok(*_a, **_kw):
    m = {
        "BOND1_UMA_RESOLUTION_CARRY": {
            "closed": 25,
            "win_rate_pct": 100.0,
            "realized_pnl_t1000_usd": 12.5,
            "legging_adjusted_pnl_t1000_usd": 12.5,
            "losses": 0,
            "graduated_live": True,
            "zero_loss_only": True,
        },
        "D1_SAME_ORACLE_DOMINANCE_BOX": {
            "closed": 25,
            "win_rate_pct": 100.0,
            "realized_pnl_t1000_usd": 12.5,
            "legging_adjusted_pnl_t1000_usd": 12.5,
            "losses": 0,
            "graduated_live": True,
            "zero_loss_only": True,
        },
    }
    return m, {}, None


class TestV83WsRecorderAndExecutorFixes(unittest.IsolatedAsyncioTestCase):
    async def test_01_ws_shard_overflow_evicts_tail_via_unsubscribe_without_teardown(self) -> None:
        tracker = PolymarketClobMarketWsTracker()
        old_toks = [f"{i:024d}" for i in range(1, 491)]  # full 490 shard
        new_toks = [f"{9000 + i:024d}" for i in range(1, 11)]  # 10 higher-priority additions
        tracker.set_desired_tokens(old_toks)
        tracker.process_ws_payload(
            {
                "asset_id": old_toks[0],
                "bids": [{"price": "0.990", "size": "50"}],
                "asks": [{"price": "0.995", "size": "50"}],
            }
        )

        sent_frames: list[dict] = []
        connect_calls = 0
        triggered = False
        book_while_connected: list[object] = []

        class _FakeWs:
            async def send(self, msg: str) -> None:
                sent_frames.append(json.loads(msg))

            async def recv(self) -> str:
                nonlocal triggered
                if not triggered:
                    triggered = True
                    # Re-seed book while connected so age < max_age and check priority overflow eviction
                    tracker.process_ws_payload(
                        {
                            "asset_id": old_toks[0],
                            "bids": [{"price": "0.990", "size": "50"}],
                            "asks": [{"price": "0.995", "size": "50"}],
                        }
                    )
                    tracker.set_desired_tokens(new_toks + old_toks[:485])
                    await asyncio.sleep(0.01)
                    return json.dumps({"event_type": "pong"})
                await asyncio.sleep(0.05)
                return json.dumps({"event_type": "pong"})

        class _FakeCtx:
            async def __aenter__(self) -> _FakeWs:
                nonlocal connect_calls
                connect_calls += 1
                return _FakeWs()

            async def __aexit__(self, *args) -> None:
                return None

        fake_websockets = SimpleNamespace(connect=lambda *a, **kw: _FakeCtx())
        stop_flag = {"stop": False}

        async def _stopper() -> None:
            for _ in range(50):
                if any(f.get("operation") == "subscribe" and new_toks[0] in (f.get("assets_ids") or []) for f in sent_frames):
                    book_while_connected.append(tracker.get_numeric_book(old_toks[0], max_age_sec=30.0))
                    break
                await asyncio.sleep(0.01)
            stop_flag["stop"] = True
            if tracker._sub_wakeup is not None:
                tracker._sub_wakeup.set()

        with mock.patch.dict(sys.modules, {"websockets": fake_websockets}):
            await asyncio.gather(
                tracker.run_forever(stop_check=lambda: stop_flag["stop"]),
                _stopper(),
            )

        self.assertEqual(connect_calls, 1)  # NO reconnect teardown wiping cached books!
        unsub_frames = [f for f in sent_frames if f.get("operation") == "unsubscribe"]
        sub_frames = [f for f in sent_frames if f.get("operation") == "subscribe" and new_toks[0] in (f.get("assets_ids") or [])]
        self.assertTrue(unsub_frames, f"Expected unsubscribe frame, got: {sent_frames}")
        self.assertTrue(sub_frames, f"Expected retry subscribe frame for new tokens, got: {sent_frames}")
        self.assertTrue(book_while_connected and book_while_connected[0] is not None)

    async def test_02_recorder_1h_and_twap_rotation_sends_unsubscribe_frames(self) -> None:
        rec = PolymarketDualFeed1HRecorder(asset="BTC")
        now_utc = datetime.now(timezone.utc)
        rec.current_market = {
            "market_id": "1001",
            "title": "BTC 1H Up/Down",
            "end_dt": now_utc + timedelta(seconds=300),
            "tokens": {"UP": "tok_1h_u1", "DOWN": "tok_1h_d1"},
        }
        rec.market_5m = {
            "market_id": "5001",
            "title": "BTC 5m Up/Down",
            "end_dt": now_utc + timedelta(seconds=120),
            "tokens": {"UP": "tok_5m_u1", "DOWN": "tok_5m_d1"},
        }
        rec.books = {
            "UP": L2OrderBook("tok_1h_u1"),
            "DOWN": L2OrderBook("tok_1h_d1"),
            "UP_5M": L2OrderBook("tok_5m_u1"),
            "DOWN_5M": L2OrderBook("tok_5m_d1"),
        }
        for bk in rec.books.values():
            bk.bids = {"0.50": 10.0}
            bk.asks = {"0.51": 10.0}
        rec._refresh_quiet_books_batch = mock.AsyncMock(return_value=0)

        sent_msgs: list[dict] = []
        step = {"n": 0}

        class _FakeRecWs:
            async def send(self, msg: str) -> None:
                sent_msgs.append(json.loads(msg))

            async def recv(self) -> str:
                step["n"] += 1
                if step["n"] == 1:
                    rec.current_market = {
                        "market_id": "1002",
                        "title": "BTC 1H Up/Down Next",
                        "end_dt": datetime.now(timezone.utc) + timedelta(seconds=600),
                        "tokens": {"UP": "tok_1h_u2", "DOWN": "tok_1h_d2"},
                    }
                    # Mark 5m market expired while assigning new market_5m so expired_twap unsubscribes u1/d1
                    rec.market_5m["end_dt"] = datetime.now(timezone.utc) - timedelta(seconds=5)
                    return json.dumps({"event_type": "pong"})
                rec.running = False
                return json.dumps({"event_type": "pong"})

        class _FakeRecCtx:
            enters = 0

            async def __aenter__(self) -> _FakeRecWs:
                _FakeRecCtx.enters += 1
                if _FakeRecCtx.enters > 2:
                    rec.running = False
                    raise RuntimeError("abort_reconnect_in_test")
                return _FakeRecWs()

            async def __aexit__(self, *args) -> None:
                return None

        fake_ws_mod = SimpleNamespace(connect=lambda *a, **kw: _FakeRecCtx())
        rec.running = True
        with mock.patch.object(rec_mod, "websockets", fake_ws_mod):
            await asyncio.wait_for(rec.stream_polymarket_clob(), timeout=3.0)

        unsubs = [m for m in sent_msgs if m.get("operation") == "unsubscribe"]
        self.assertTrue(unsubs, f"Expected unsubscribe frame on rotation/expiry, got: {sent_msgs}")
        unsub_ids = {t for m in unsubs for t in (m.get("assets_ids") or [])}
        self.assertTrue({"tok_1h_u1", "tok_1h_d1"}.issubset(unsub_ids), unsub_ids)
        self.assertTrue({"tok_5m_u1", "tok_5m_d1"}.issubset(unsub_ids), unsub_ids)

    async def test_03_executor_atomic_dominance_box_async_meta_kwargs_and_failure_reasons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_dom.jsonl"))
            ex.auth_mode = "L2_AUTHENTICATED"
            ex.is_authenticated = True
            ex._fast_l2_ready = True
            ex._force_native_async_post = True
            ex.dry_run = False
            ex.client = SimpleNamespace(
                _mock_children=None,
                create_order=lambda *_a, **_kw: {"signed": True},
                post_order=mock.MagicMock(return_value={"success": False, "errorMsg": "mock_reject"}),
                post_orders=mock.MagicMock(
                    return_value=[
                        {"success": False, "errorMsg": "mock_reject"},
                        {"success": False, "errorMsg": "mock_reject"},
                    ]
                ),
            )
            ex._exec_hot_async_post = mock.AsyncMock(
                return_value=[
                    {"success": False, "errorMsg": "mock_reject"},
                    {"success": False, "errorMsg": "mock_reject"},
                ]
            )
            ex._tick_size_cache.pop("t1", None)
            ex._tick_size_cache.pop("t2", None)
            meta_calls: list[tuple] = []

            async def _fake_meta(token_id: str, price_hint=None, explicit_neg_risk=None):
                meta_calls.append((token_id, price_hint, explicit_neg_risk))
                return 0.01, bool(explicit_neg_risk)

            ex.get_token_metadata_async = _fake_meta
            ex.get_token_metadata = lambda *a, **kw: (0.01, True)
            ex._round_to_tick = lambda px, _tk: px

            res_async = await ex.execute_atomic_dominance_box_async(
                box_id="BOX_ASYNC_1",
                leg_a_token_id="t1",
                leg_a_label="YES_A",
                leg_a_limit_price=0.45,
                leg_b_token_id="t2",
                leg_b_label="YES_B",
                leg_b_limit_price=0.48,
                shares=10.0,
                neg_risk=True,
            )
            self.assertEqual(meta_calls[0], ("t1", 0.45, True))
            self.assertEqual(meta_calls[1], ("t2", 0.48, True))
            self.assertFalse(res_async["success"])
            self.assertEqual(res_async["reason"], res_async["stage"])

            res_sync = ex.execute_atomic_dominance_box(
                box_id="BOX_SYNC_1",
                leg_a_token_id="t1",
                leg_a_label="YES_A",
                leg_a_limit_price=0.45,
                leg_b_token_id="t2",
                leg_b_label="YES_B",
                leg_b_limit_price=0.48,
                shares=10.0,
                neg_risk=True,
            )
            self.assertFalse(res_sync["success"])
            self.assertEqual(res_sync["reason"], res_sync["stage"])


class TestV83HarvesterMachineGunAndBond1Fixes(unittest.IsolatedAsyncioTestCase):
    async def test_04_d1_step4_reason_and_hook_b_ws_fast_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, ex = _make_harv(tmp)
            now_ts = time.time()
            s1 = {
                "candidate_box": {"box_id": "B1", "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX", "box_type": "DOMINANCE", "asset": "BTC", "expiry_ts": now_ts + 120.0},
                "box_type": "DOMINANCE", "sleeve_src": "D1_SAME_ORACLE_DOMINANCE_BOX", "cand_asset": "BTC",
                "tok_a": "ta", "tok_b": "tb", "ipc_age_ms": 1.0, "is_live_ctf_box": True, "now_ts": now_ts,
                "dedupe_k": "dk_b1", "retry_cd": {}, "seen_boxes": harv._seen_d1_box_keys,
            }
            s3 = {
                "box_id": "B1", "st_lock": threading.Lock(), "t_fok0": time.perf_counter_ns(),
                "use_parallel_d1": True, "sh_req": 10.0, "fresh_box_net": 0.96,
                "pre_bal_a": 0.0, "pre_bal_b": 0.0, "pre_bal_ms": 0.1, "book_walk_ms": 0.1,
            }
            out_fail, need_save = harv._d1_step4_commit_result(s1, s3, {"success": False, "stage": "POST_LEGS_FAILED", "error": "clob_err"})
            self.assertFalse(out_fail["executed"])
            self.assertFalse(need_save)
            self.assertEqual(out_fail["reason"], "POST_LEGS_FAILED")

            # Verify Hook B triggers evaluate_d1_box_synth_split_upgrade even when WS books satisfied leg books (need_books=False)
            hook_calls = []

            def _fake_hook_b(hv, *, s1, s2, bk_a, bk_b, bk_oa, bk_ob, live_walk_cap, direct_filled):
                hook_calls.append((s2.get("need_books"), s2.get("need_sep_opp"), bk_oa is not None, bk_ob is not None, direct_filled))
                return None

            tok_a, opp_a, tok_b, opp_b = "1" * 24, "2" * 24, "3" * 24, "4" * 24
            books = {
                tok_a: {"bids": [{"price": "0.52", "size": "100"}], "asks": [{"price": "0.53", "size": "100"}], "_ws_ts": now_ts},
                opp_a: {"bids": [{"price": "0.46", "size": "100"}], "asks": [{"price": "0.48", "size": "100"}], "_ws_ts": now_ts},
                tok_b: {"bids": [{"price": "0.42", "size": "100"}], "asks": [{"price": "0.43", "size": "100"}], "_ws_ts": now_ts},
                opp_b: {"bids": [{"price": "0.55", "size": "100"}], "asks": [{"price": "0.58", "size": "100"}], "_ws_ts": now_ts},
            }
            ex.execute_atomic_dominance_box_async = mock.AsyncMock(
                return_value={"success": False, "stage": "LEG_1_NO_FILL", "reason": "LEG_1_NO_FILL"}
            )
            cand = {
                "box_id": "WS_HOOKB_1",
                "dedupe_key": "dk_hookb_1",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "box_type": "DOMINANCE",
                "strike_sources_verified": True,
                "asset": "BTC",
                "corridor_bps": 10.0,
                "leg_a_strike": 88000.0,
                "leg_b_strike": 90000.0,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 300.0,
                "max_box_cost_net": 0.99,
                "box_cost_net": 0.96,
                "shares": 10.0,
                "leg_a_token_id": tok_a,
                "leg_a_opp_token_id": opp_a,
                "leg_a_market_id": "910001",
                "leg_a_condition_id": "0x" + "11" * 32,
                "leg_a_side": "UP",
                "leg_a_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "leg_a_neg_risk": False,
                "leg_b_token_id": tok_b,
                "leg_b_opp_token_id": opp_b,
                "leg_b_market_id": "910002",
                "leg_b_condition_id": "0x" + "22" * 32,
                "leg_b_side": "DOWN",
                "leg_b_fee_rate": 0.0,
                "leg_b_fee_exponent": 1.0,
                "leg_b_neg_risk": False,
                "ws_books": dict(books),
                "ws_books_ts": now_ts,
            }
            with (
                mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", side_effect=_graduated_map_ok),
                mock.patch.object(rp2_mod, "evaluate_d1_box_synth_split_upgrade", side_effect=_fake_hook_b),
            ):
                res = await harv.maybe_execute_graduated_d1_box_async(cand, concurrent_ok=True)
            self.assertFalse(res["executed"])
            self.assertEqual(res["reason"], "LEG_1_NO_FILL")
            self.assertTrue(hook_calls, "Hook B must run even when WS books satisfied leg books")
            self.assertTrue(hook_calls[0][0])
            self.assertTrue(hook_calls[0][1])
            self.assertTrue(hook_calls[0][2])
            self.assertTrue(hook_calls[0][3])
            self.assertTrue(hook_calls[0][4])

    async def test_05_sll_14_16_slots_with_pm_enforce_v5_tier_slots_and_low_cap_reserve(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, ex = _make_harv(tmp, bankroll=263.70)
            now_ts = time.time()
            # 13 active SLL locks already open -> 14th SLL lock MUST NOT hit INTRADAY_D1_SLOT_RESERVED or MAX_CONCURRENT_BOXES_REACHED
            harv.active_positions = {
                f"POS_{i}": {
                    "trade_id": f"POS_{i}",
                    "box_id": f"POS_{i}",
                    "is_single_leg_lock": True,
                    "market_id": f"900{i:02d}",
                    "status": "POSITION_CONFIRMED",
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "notional_usd": 12.0,
                    "shares": 12.0,
                }
                for i in range(13)
            }
            self.assertEqual(len(harv._active_box_ids()), 13)
            posted = []
            ex.get_market_book = lambda t: (
                {"bids": [{"price": "0.992", "size": "50"}], "asks": [{"price": "0.999", "size": "50"}]}
                if t == "tok_99914"
                else {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.005", "size": "50"}]}
            )
            ex.post_maker_entry_order = lambda **kw: posted.append(kw) or {"success": False, "error": "stop_after_gate"}
            cand = {
                "box_id": "SLL_14",
                "dedupe_key": "dk_sll_14",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "MACRO",
                "leg_a_market_id": "99914",
                "leg_a_token_id": "tok_99914",
                "leg_a_opp_token_id": "opp_99914",
                "leg_a_condition_id": "0x" + "14" * 32,
                "leg_a_side": "YES",
                "anchor_bid_px": 0.992,
                "max_box_cost_net": 0.996,
                "leg_a_fee_rate": 0.0,
                "expiry_ts": now_ts + 7200.0,
                "ts_unix": now_ts,
                "rule_verified": True,
            }
            with (
                mock.patch.dict(os.environ, {"PM_ENFORCE_V5_TIER_SLOTS": "1"}, clear=False),
                mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", side_effect=_graduated_map_ok),
            ):
                res = await harv.maybe_execute_graduated_single_leg_maker_lock(cand)
            self.assertEqual(len(posted), 1, f"14th SLL slot blocked prematurely: {res}")

            # When governance + risk_config explicitly cap max_concurrent_riskless_boxes < 10 (e.g. 3), INTRADAY_D1_SLOT_RESERVED still fires!
            harv.active_positions = {k: v for k, v in list(harv.active_positions.items())[:2]}
            harv._seen_d1_box_keys.clear()
            getattr(harv, "_seen_d1_box_ts", {}).clear()
            harv.risk_config = {**harv_mod.RISK_CONFIG, "max_concurrent_riskless_boxes": 3}
            snap_low = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot)
            snap_low["riskless_boxes"] = {**snap_low.get("riskless_boxes", {}), "max_concurrent_riskless_boxes": 3}
            with (
                mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", side_effect=_graduated_map_ok),
                mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_low),
            ):
                res_low = await harv.maybe_execute_graduated_single_leg_maker_lock(dict(cand))
            self.assertEqual(res_low["reason"], "INTRADAY_D1_SLOT_RESERVED")

    async def test_06_fast_clinch_0998_maker_gate_preserves_0996_for_proposed_and_fee(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, ex = _make_harv(tmp, bankroll=263.70)
            now_ts = time.time()
            win_bid = {"px": "0.997"}
            ex.get_market_book = lambda t: (
                {"bids": [{"price": win_bid["px"], "size": "20"}], "asks": [{"price": "0.999", "size": "50"}], "minimum_tick_size": "0.001"}
                if t == "tok_fc1"
                else {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.005", "size": "50"}], "minimum_tick_size": "0.001"}
            )
            posted_prices: list[float] = []
            ex.post_maker_entry_order = lambda **kw: posted_prices.append(float(kw["price"])) or {"success": False, "error": "captured"}

            base_cand = {
                "box_id": "FC_0998",
                "dedupe_key": "dk_fc_0998",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "BTC",
                "leg_a_market_id": "88001",
                "leg_a_token_id": "tok_fc1",
                "leg_a_opp_token_id": "opp_fc1",
                "leg_a_condition_id": "0x" + "55" * 32,
                "leg_a_side": "YES",
                "anchor_bid_px": 0.998,
                "max_box_cost_net": 0.998,
                "leg_a_tick_size": 0.001,
                "leg_a_fee_rate": 0.0,
                "expiry_ts": now_ts + 1800.0,  # 0.5h <= 4h (net ~40 bps/hr >= min)
                "ts_unix": now_ts,
                "rule_verified": True,
            }

            with mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", side_effect=_graduated_map_ok):
                # 1) deterministic_clinch_verified=True + 0% fee + <=4h -> unlocks 0.998 Maker bid + populates p_model/min_maker_edge for live repeg
                c1 = {**base_cand, "deterministic_clinch_verified": True}
                await harv.maybe_execute_graduated_single_leg_maker_lock(c1)
                self.assertEqual(posted_prices[-1], 0.998)
                self.assertEqual(c1.get("p_model"), 1.0)
                self.assertAlmostEqual(float(c1.get("min_maker_edge") or 0.0), 0.002, places=4)
                act_rp, rp_px, _, _ = rp2_mod.eval_sll_live_book_poll(
                    {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.005", "size": "50"}]},
                    {"bids": [{"price": "0.997", "size": "20"}], "asks": [{"price": "0.999", "size": "50"}], "minimum_tick_size": "0.001"},
                    c1, 0.996, 0.94, 0.998, 0.008, 0.001, True, False, 0, 350.0, 15.0, now_ts + 1800.0, None, collat_usd=263.70,
                )
                self.assertEqual(act_rp, "REPEG")
                self.assertAlmostEqual(float(rp_px or 0.0), 0.998, places=4)

                # 2) proposed/unverified -> stays clamped at 0.996
                win_bid["px"] = "0.995"
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                await harv.maybe_execute_graduated_single_leg_maker_lock(
                    {**base_cand, "dedupe_key": "dk_fc_prop", "umaResolutionStatus": "proposed", "deterministic_clinch_verified": False, "p_model": 1.0, "min_maker_edge": 0.002}
                )
                self.assertEqual(posted_prices[-1], 0.996)

                # 3) non-zero fee -> stays clamped at 0.996
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                await harv.maybe_execute_graduated_single_leg_maker_lock(
                    {**base_cand, "dedupe_key": "dk_fc_fee", "deterministic_clinch_verified": True, "leg_a_fee_rate": 0.07, "p_model": 1.0, "min_maker_edge": 0.002}
                )
                self.assertEqual(posted_prices[-1], 0.996)

                # 4) tte > 14400s -> stays clamped at 0.996
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                await harv.maybe_execute_graduated_single_leg_maker_lock(
                    {**base_cand, "dedupe_key": "dk_fc_long", "deterministic_clinch_verified": True, "expiry_ts": now_ts + 20000.0, "p_model": 1.0, "min_maker_edge": 0.002}
                )
                self.assertEqual(posted_prices[-1], 0.996)

                # 5) omitted fee fields + empty fee cache -> fail closed at 0.996; populated 0.0 cache -> unlocks 0.998
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                c_omit = {k: v for k, v in base_cand.items() if k != "leg_a_fee_rate"}
                c_omit.update({"dedupe_key": "dk_fc_omit", "deterministic_clinch_verified": True, "p_model": 1.0, "min_maker_edge": 0.002})
                n_prev_fc = len(posted_prices)
                await harv.maybe_execute_graduated_single_leg_maker_lock(dict(c_omit))
                self.assertEqual(len(posted_prices), n_prev_fc + 1)
                self.assertEqual(posted_prices[-1], 0.996)

                win_bid["px"] = "0.997"
                ex._fee_cache["tok_fc1"] = (0.0, 1.0)
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                n_prev_fc = len(posted_prices)
                await harv.maybe_execute_graduated_single_leg_maker_lock({**c_omit, "dedupe_key": "dk_fc_cached0"})
                self.assertEqual(len(posted_prices), n_prev_fc + 1)
                self.assertEqual(posted_prices[-1], 0.998)
                ex._fee_cache.clear()

                # 6) feesEnabled=True / feeRateBps=1000 fail closed at 0.996; umaResolutionStatus="disputed" is blocked entirely
                win_bid["px"] = "0.995"
                for idx_fc, extra_fc in enumerate(
                    [
                        {"feesEnabled": True},
                        {"feeRateBps": 1000},
                        {"umaResolutionStatus": "disputed", "leg_a_fee_rate": 0.0},
                    ]
                ):
                    harv._seen_d1_box_keys.clear()
                    getattr(harv, "_seen_d1_box_ts", {}).clear()
                    c_fc_fail = {k: v for k, v in base_cand.items() if k != "leg_a_fee_rate"}
                    c_fc_fail.update({"dedupe_key": f"dk_fc_bad_{idx_fc}", "deterministic_clinch_verified": True, "p_model": 1.0, "min_maker_edge": 0.002, **extra_fc})
                    n_prev_fc = len(posted_prices)
                    res_fc_fail = await harv.maybe_execute_graduated_single_leg_maker_lock(c_fc_fail)
                    if extra_fc.get("umaResolutionStatus") == "disputed":
                        self.assertFalse(res_fc_fail["executed"])
                        self.assertEqual(len(posted_prices), n_prev_fc)
                        self.assertAlmostEqual(
                            rp2_mod.resolve_sll_effective_max_bid_px(
                                c_fc_fail, GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}),
                                sleeve_source="BOND1_UMA_RESOLUTION_CARRY", rem_tte_sec=1800.0, collat_usd=263.70,
                                fee_rate=0.0, for_taker_sweep=False,
                            ),
                            0.996, places=4,
                        )
                    else:
                        self.assertEqual(len(posted_prices), n_prev_fc + 1)
                        self.assertEqual(posted_prices[-1], 0.996)

                # 7) explicit p_model=0.0 is NEVER coerced to 1.0
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                n_before_pm0 = len(posted_prices)
                res_pm0 = await harv.maybe_execute_graduated_single_leg_maker_lock(
                    {**base_cand, "dedupe_key": "dk_fc_pm0", "deterministic_clinch_verified": True, "p_model": 0.0}
                )
                self.assertFalse(res_pm0["executed"])
                self.assertEqual(res_pm0["reason"], "P_MODEL_BELOW_MIN_BID:0.0000")
                self.assertEqual(len(posted_prices), n_before_pm0)

                # 8) UNLEASHED_LAUNCH hurdle fails when custom seed_min_bps_per_hour=15.0 > 10.0 bps/hr (2h @ 0.998) -> stays 0.996
                harv._current_equity_tier = "UNLEASHED_LAUNCH"
                harv._last_known_collateral = 50.0
                harv.live_bankroll = 50.0
                snap_ul = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot)
                snap_ul["riskless_boxes"] = {**snap_ul.get("riskless_boxes", {}), "seed_min_bps_per_hour": 15.0}
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                n_prev_fc = len(posted_prices)
                with mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_ul):
                    await harv.maybe_execute_graduated_single_leg_maker_lock(
                        {**base_cand, "dedupe_key": "dk_fc_ul", "deterministic_clinch_verified": True, "p_model": 1.0, "min_maker_edge": 0.002, "expiry_ts": now_ts + 7200.0}
                    )
                self.assertEqual(len(posted_prices), n_prev_fc + 1)
                self.assertEqual(posted_prices[-1], 0.996)

    async def test_07_bond1_fast_clinch_zerofee_taker_sweep_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, ex = _make_harv(tmp, bankroll=263.70)
            now_ts = time.time()
            books = {
                "tok_sw1": {"bids": [{"price": "0.997", "size": "20"}], "asks": [{"price": "0.998", "size": "30"}], "minimum_tick_size": "0.001"},
                "opp_sw1": {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.005", "size": "50"}], "minimum_tick_size": "0.001"},
            }
            ex.get_market_book = lambda tid: dict(books[tid])
            sweep_calls: list[dict] = []
            maker_calls: list[dict] = []
            ex.post_maker_entry_order = lambda **kw: maker_calls.append(kw) or {"success": False, "error": "fallback_maker"}

            def _snipe_ok(**kw):
                sweep_calls.append(kw)
                return OrderResult(
                    success=True, order_id="OID_SW_1", trade_id=kw["trade_id"], token_id=kw["token_id"],
                    target_token="YES", side="BUY", price=0.997, size=10.0, notional_usd=9.97,
                    fee_usd=0.0, latency_ms=2.0, mode="LIVE_CLOB", details={"trade_ids": ["TID_SW_1"], "transactions_hashes": ["0xsw1"]},
                )

            ex.execute_snipe_order = _snipe_ok
            cand = {
                "box_id": "SWEEP_1",
                "dedupe_key": "dk_sw_1",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "BTC",
                "leg_a_market_id": "77001",
                "leg_a_token_id": "tok_sw1",
                "leg_a_opp_token_id": "opp_sw1",
                "leg_a_condition_id": "0x" + "77" * 32,
                "leg_a_side": "YES",
                "anchor_bid_px": 0.998,
                "max_box_cost_net": 0.998,
                "leg_a_tick_size": 0.001,
                "leg_a_fee_rate": 0.0,
                "umaResolutionStatus": "resolved",
                "expiry_ts": now_ts + 1800.0,
                "ts_unix": now_ts,
                "rule_verified": True,
            }
            with mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", side_effect=_graduated_map_ok):
                res_sw = await harv.maybe_execute_graduated_single_leg_maker_lock(dict(cand))
                self.assertTrue(res_sw["executed"], res_sw)
                self.assertEqual(len(sweep_calls), 1)
                self.assertEqual(sweep_calls[0]["depth_hurdle"], 1.0)
                self.assertTrue(sweep_calls[0]["allow_partial_fak"])
                self.assertEqual(sweep_calls[0]["market_fee_rate"], 0.0)
                self.assertEqual(sweep_calls[0]["market_fee_exponent"], 1.0)
                self.assertEqual(len(maker_calls), 0)
                self.assertIn("SWEEP_1", harv.active_positions)
                self.assertEqual(harv.active_positions["SWEEP_1"]["horizon"], "taker_sweep_1leg")
                self.assertEqual(harv.active_positions["SWEEP_1"]["fee_source"], "zero_fees")
                self.assertEqual(harv.active_positions["SWEEP_1"]["fee_rate_applied"], 0.0)

                # Governance key `bond1_fast_clinch_zerofee_taker_sweep = False` disables taker sweep!
                sweep_calls.clear()
                maker_calls.clear()
                harv.active_positions.clear()
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                snap_no_sw = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot)
                snap_no_sw["riskless_boxes"] = {**snap_no_sw.get("riskless_boxes", {}), "bond1_fast_clinch_zerofee_taker_sweep": False}
                with mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_no_sw):
                    await harv.maybe_execute_graduated_single_leg_maker_lock({**cand, "deterministic_clinch_verified": True, "dedupe_key": "dk_sw_off", "box_id": "SWEEP_OFF"})
                self.assertEqual(len(sweep_calls), 0)
                self.assertEqual(len(maker_calls), 1)
                self.assertAlmostEqual(float(maker_calls[0]["price"]), 0.997, places=4)

                # Omitted fee (empty cache), feeRateBps > 0, or disputed MUST NOT taker sweep!
                for idx_blk, blk_upd in enumerate(
                    [
                        {"leg_a_fee_rate": None},
                        {"leg_a_fee_rate": None, "feesEnabled": True},
                        {"feeRateBps": 1000},
                        {"umaResolutionStatus": "disputed"},
                    ]
                ):
                    sweep_calls.clear()
                    maker_calls.clear()
                    harv.active_positions.clear()
                    harv._seen_d1_box_keys.clear()
                    getattr(harv, "_seen_d1_box_ts", {}).clear()
                    c_blk = {**cand, "dedupe_key": f"dk_sw_blk_{idx_blk}", "box_id": f"SWEEP_BLK_{idx_blk}", **blk_upd}
                    if c_blk.get("leg_a_fee_rate") is None:
                        c_blk.pop("leg_a_fee_rate", None)
                    await harv.maybe_execute_graduated_single_leg_maker_lock(c_blk)
                    self.assertEqual(len(sweep_calls), 0, f"Unexpected taker sweep on {blk_upd}")

                # If FOK fails cleanly (not outcome_unknown), falls through to passive 0.998 Maker bid!
                maker_calls.clear()
                harv.active_positions.clear()
                harv._seen_d1_box_keys.clear()
                getattr(harv, "_seen_d1_box_ts", {}).clear()
                ex.execute_snipe_order = lambda **kw: OrderResult(
                    success=False, order_id=None, trade_id=kw["trade_id"], token_id=kw["token_id"],
                    target_token="YES", side="BUY", price=0.997, size=0.0, notional_usd=0.0,
                    fee_usd=0.0, latency_ms=2.0, mode="FAK_KILLED_NO_MATCH", error="no_match", details={"outcome_unknown": False},
                )
                await harv.maybe_execute_graduated_single_leg_maker_lock({**cand, "deterministic_clinch_verified": True, "dedupe_key": "dk_sw_2", "box_id": "SWEEP_2"})
                self.assertEqual(len(maker_calls), 1)
                self.assertGreater(float(maker_calls[0]["price"]), 0.996)
                self.assertAlmostEqual(float(maker_calls[0]["price"]), 0.997, places=4)

            # Real PolymarketLiveExecutor.execute_snipe_order / execute_snipe_order_async verification (NO snipe mock!)
            with tempfile.TemporaryDirectory() as tmp_real:
                harv_r, ex_r = _make_harv(tmp_real, bankroll=263.70)
                ex_r.dry_run = True
                tok_real = "900000000000000000000001"
                opp_real = "900000000000000000000002"
                real_books: dict[str, dict] = {}
                ex_r.get_market_book = lambda tid: dict(real_books[tid])
                ex_r.post_maker_entry_order = lambda **kw: {"success": False, "error": "should_have_swept"}
                base_real_cand = {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset": "BTC",
                    "leg_a_market_id": "77999",
                    "leg_a_token_id": tok_real,
                    "leg_a_opp_token_id": opp_real,
                    "leg_a_condition_id": "0x" + "79" * 32,
                    "leg_a_side": "YES",
                    "anchor_bid_px": 0.998,
                    "max_box_cost_net": 0.998,
                    "leg_a_tick_size": 0.001,
                    "leg_a_fee_rate": 0.0,
                    "umaResolutionStatus": "resolved",
                    "expiry_ts": now_ts + 1800.0,
                    "ts_unix": now_ts,
                    "rule_verified": True,
                }
                real_cases = [
                    ("REAL_5SH", [{"price": "0.998", "size": "5.0"}], 5.0, 4.99),
                    ("REAL_15SH_NO_SHRINK", [{"price": "0.998", "size": "15.0"}], 15.0, 14.97),
                    ("REAL_MULTILEVEL", [{"price": "0.996", "size": "3.0"}, {"price": "0.998", "size": "12.0"}], 15.0, 14.964),
                    ("REAL_7SH_0997_ALIGN", [{"price": "0.997", "size": "7.0"}], 5.0, 4.985),
                ]
                with mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", side_effect=_graduated_map_ok):
                    for box_n, ask_lvls, exp_sh, exp_usd in real_cases:
                        harv_r.active_positions.clear()
                        harv_r._seen_d1_box_keys.clear()
                        getattr(harv_r, "_seen_d1_box_ts", {}).clear()
                        real_books[tok_real] = {
                            "bids": [{"price": "0.995", "size": "20"}],
                            "asks": ask_lvls,
                            "minimum_tick_size": "0.001",
                        }
                        real_books[opp_real] = {
                            "bids": [{"price": "0.001", "size": "50"}],
                            "asks": [{"price": "0.005", "size": "50"}],
                            "minimum_tick_size": "0.001",
                        }
                        res_real = await harv_r.maybe_execute_graduated_single_leg_maker_lock(
                            {**base_real_cand, "box_id": box_n, "dedupe_key": f"dk_{box_n}"}
                        )
                        self.assertTrue(res_real["executed"], f"{box_n} failed: {res_real}")
                        self.assertAlmostEqual(float(harv_r.active_positions[box_n]["entry_shares"]), exp_sh, places=2, msg=box_n)
                        self.assertAlmostEqual(float(harv_r.active_positions[box_n]["remaining_shares"]), exp_sh, places=2, msg=box_n)
                        self.assertAlmostEqual(float(harv_r.active_positions[box_n]["notional_usd"]), exp_usd, places=4, msg=box_n)

                    # Exercise real sync PolymarketLiveExecutor.execute_snipe_order too
                    ex_r.execute_snipe_order = ex_r.execute_snipe_order
                    harv_r.active_positions.clear()
                    harv_r._seen_d1_box_keys.clear()
                    getattr(harv_r, "_seen_d1_box_ts", {}).clear()
                    real_books[tok_real] = {
                        "bids": [{"price": "0.995", "size": "20"}],
                        "asks": [{"price": "0.996", "size": "3.0"}, {"price": "0.998", "size": "12.0"}],
                        "minimum_tick_size": "0.001",
                    }
                    res_sync = await harv_r.maybe_execute_graduated_single_leg_maker_lock(
                        {**base_real_cand, "box_id": "REAL_MULTILEVEL_SYNC", "dedupe_key": "dk_REAL_MULTILEVEL_SYNC"}
                    )
                    self.assertTrue(res_sync["executed"], f"sync multilevel failed: {res_sync}")
                    self.assertAlmostEqual(float(harv_r.active_positions["REAL_MULTILEVEL_SYNC"]["entry_shares"]), 15.0, places=2)
                    self.assertAlmostEqual(float(harv_r.active_positions["REAL_MULTILEVEL_SYNC"]["notional_usd"]), 14.964, places=4)

    async def test_08_subcent_096_meta_recheck_prevents_0991_and_ws_cb_respects_c400(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, ex = _make_harv(tmp, bankroll=263.70)
            ex._tick_size_cache["tok_400w"] = 0.01
            ex._evict_tick_size_if_tick_err("tok_400w", "invalid price: minimum tick size: 0.01")
            self.assertAlmostEqual(ex.update_ws_tick_size("tok_400w", 0.001, respect_clob_400=True), 0.01, places=6)

            # High-price >=0.96 subcent re-check: seeded 0.001 gets re-checked via get_token_metadata_async -> 0.01 snaps 0.991 -> 0.990
            tok_r = "tok_recheck_991"
            ex._tick_size_cache[tok_r] = 0.001
            meta_hits = []

            async def _meta_01(token_id: str, price_hint=None, explicit_neg_risk=None):
                meta_hits.append((token_id, price_hint))
                return 0.01, False

            ex.get_token_metadata_async = _meta_01
            posted_px = []
            ex.post_maker_entry_order = lambda **kw: posted_px.append(float(kw["price"])) or {"success": False, "error": "captured"}
            now_ts = time.time()
            cand = {
                "box_id": "RECHK_991",
                "dedupe_key": "dk_rechk_991",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "MACRO",
                "leg_a_market_id": "88991",
                "leg_a_token_id": tok_r,
                "leg_a_opp_token_id": "opp_recheck_991",
                "leg_a_condition_id": "0x" + "88" * 32,
                "leg_a_side": "YES",
                "anchor_bid_px": 0.991,
                "min_resting_bid": 0.94,
                "max_box_cost_net": 0.996,
                "leg_a_tick_size": 0.001,
                "leg_a_fee_rate": 0.0,
                "expiry_ts": now_ts + 7200.0,
                "ts_unix": now_ts,
                "rule_verified": True,
                "ws_books": {
                    tok_r: {"bids": [{"price": "0.990", "size": "20"}], "asks": [{"price": "1.00", "size": "50"}], "minimum_tick_size": "0.001", "_ws_ts": now_ts},
                    "opp_recheck_991": {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.005", "size": "50"}], "_ws_ts": now_ts},
                },
                "ws_books_ts": now_ts,
            }
            with mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", side_effect=_graduated_map_ok):
                await harv.maybe_execute_graduated_single_leg_maker_lock(cand)
            self.assertTrue(meta_hits, "Expected high-price sub-cent CLOB recheck when price>=0.96 and tick<0.01")
            self.assertEqual(posted_px, [0.99])

    def test_09_dead_book_20s_hold_15_outbid_and_5_repegs_wiring(self) -> None:
        c_mono = time.monotonic()
        keep_s, dl, _ = rp2_mod.compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            exp_ts=time.time() + 3600.0,
            created_mono=c_mono,
            now_mono=c_mono + 10.0,
            posted_px=0.994,
            cur_best_bid=0.994,
            rcfg={"sll_dead_book_max_hold_sec": 20.0, "sll_sticky_rank1_active_min_hold_sec": 120.0},
            has_active_asks=False,
            matched_notional_usd=0.0,
        )
        self.assertLessEqual(keep_s, 20.0)
        self.assertLessEqual(dl - c_mono, 20.01)

        _, dl_act, _ = rp2_mod.compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            exp_ts=time.time() + 3600.0,
            created_mono=c_mono,
            now_mono=c_mono + 10.0,
            posted_px=0.994,
            cur_best_bid=0.994,
            rcfg={"sll_dead_book_max_hold_sec": 20.0, "sll_sticky_rank1_active_min_hold_sec": 120.0},
            has_active_asks=True,
            matched_notional_usd=0.0,
        )
        self.assertGreaterEqual(dl_act - (c_mono + 10.0), 119.5)

        act, _, _, msg = rp2_mod.eval_sll_live_book_poll(
            {"bids": [{"price": "0.001", "size": "10"}], "asks": []},
            {"bids": [{"price": "0.994", "size": "20"}], "asks": []},
            {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "_posted_mono": c_mono - 21.0, "_dead_book_max_hold_sec": 20.0, "_matched_notional_usd": 0.0},
            0.994, 0.94, 0.996, 0.008, 0.001, True, False, 0, 350.0, 15.0, time.time() + 3600.0, None,
        )
        self.assertEqual(act, "BURIED")
        self.assertEqual(msg, "dead_book_zero_asks_fast_rotate")

    async def test_10_ipc_filter_per_condition_4s_cooldown_and_permission_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            harv, _ = _make_harv(tmp, bankroll=263.70)
            cand_fp = tmp_p / "d1_live_box_candidates.jsonl"
            now_ts = time.time()
            rows = [
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "asset": "NBA",
                    "event_id": "evt_nba_1", "dedupe_key": "dk_nba_1", "leg_a_market_id": "51001", "leg_a_condition_id": "0x" + "a1" * 32,
                    "anchor_bid_px": 0.994, "net_edge_bps": 60.0, "ts_unix": now_ts, "expiry_ts": now_ts + 3600.0,
                },
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "asset": "NBA",
                    "event_id": "evt_nba_1", "dedupe_key": "dk_nba_2", "leg_a_market_id": "51002", "leg_a_condition_id": "0x" + "a2" * 32,
                    "anchor_bid_px": 0.993, "net_edge_bps": 55.0, "ts_unix": now_ts, "expiry_ts": now_ts + 3600.0,
                },
            ]
            cand_fp.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            harv._d1_cand_initialized = True
            harv._last_d1_cand_offset = 0
            spawned = []
            harv._spawn_live_maker_anchor_box_task = lambda c: spawned.append(c["dedupe_key"]) or True
            snap = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot)
            snap["riskless_boxes"] = {**snap.get("riskless_boxes", {}), "max_concurrent_intents_per_event": 1, "enable_event_slot_diversification": True}
            with (
                mock.patch.object(harv_mod, "DATA_DIR", tmp_p),
                mock.patch.object(harv_mod, "STATE_FILE", tmp_p / "state.json"),
                mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap),
            ):
                await harv._poll_d1_live_box_candidates(now_ts)
            self.assertEqual(spawned, ["dk_nba_1"])
            self.assertIn(("EVT:evt_nba_1", "0x" + "a2" * 32), harv._sll_event_poll_cd_until)
            self.assertNotIn("EVT:evt_nba_1", harv._sll_event_poll_cd_until)
            self.assertLessEqual(harv._sll_event_poll_cd_until[("EVT:evt_nba_1", "0x" + "a2" * 32)] - now_ts, 4.1)
            self.assertEqual(getattr(harv, "_last_active_passing_event_count", 0), 1)

            run_src = inspect.getsource(PolymarketLiveHarvester.run)
            self.assertIn("maxlen=512", run_src)
            self.assertIn("W_PRUNE1_DEAD_NO_BOND", run_src)

            changed_files = [
                "src/polymarket_research/polymarket_live_harvester.py",
                "src/polymarket_research/polymarket_live_executor.py",
                "src/polymarket_research/polymarket_ws_streams.py",
                "src/polymarket_research/polymarket_terminal_recorder.py",
                "tests/test_v83_harvester_machine_gun_fixes.py",
            ]
            import shutil
            git_exe = shutil.which("git") or next(
                (p for p in (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files\Git\bin\git.exe", "/usr/bin/git") if Path(p).exists()),
                "",
            )
            diff_text = (
                subprocess.check_output(
                    [git_exe, "diff", "HEAD", "--", *changed_files],
                    cwd=str(REPO_ROOT),
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if git_exe
                else ""
            )
            test_added = "\n".join("+" + ln for ln in Path(__file__).read_text(encoding="utf-8").splitlines())
            empty_app = tmp_p / "approvals"
            empty_app.mkdir()
            gate = PermissionGate(approvals_dir=empty_app)
            ok_gate, hits = gate.inspect_candidate_diff(changed_files, diff_text + "\n" + test_added)
            self.assertTrue(ok_gate, hits)


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
