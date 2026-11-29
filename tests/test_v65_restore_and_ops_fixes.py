"""
Regression & Host-Reliability Verification Suite for DOMINUS v6.5 Restore & Ops Fixes
(`tests/test_v65_restore_and_ops_fixes.py`).

Pure stdlib `unittest` suite (zero `pytest` dependency; runs locally via
`"C:\\Program Files\\LibreOffice\\program\\python.exe" -m unittest tests/test_v65_restore_and_ops_fixes.py -v`).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from typing import Any, Dict
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import src.polymarket_research.polymarket_live_harvester as harv_mod
from src.polymarket_research.polymarket_live_harvester import (
    EmergencyRiskController,
    GLOBAL_GOVERNANCE_MANAGER,
    PolymarketLiveHarvester,
)


def _make_isolated_harvester(td: Path, *, equity: float = 48.04) -> PolymarketLiveHarvester:
    state_fp = td / "live_harvester_state.json"
    with mock.patch.object(harv_mod, "DATA_DIR", td), mock.patch.object(harv_mod, "STATE_FILE", state_fp):
        hv = PolymarketLiveHarvester(dry_run=True)
    hv.dry_run = False
    hv.enforce_seed_directional_shadow_gate = True
    hv.state_file = state_fp
    hv.trades_log = td / "trades.jsonl"
    hv._last_known_collateral = equity
    hv.live_bankroll = equity
    hv._shm_dir = str(td)
    hv._startup_reconciled = True
    hv.executor.dry_run = False
    hv.executor.auth_mode = "AUTHENTICATED_L2"
    hv.executor.is_authenticated = True
    hv.executor.reservations_trusted = True
    hv.executor.is_heartbeat_healthy = mock.MagicMock(return_value=True)
    hv.executor.cancel_all_orders = mock.MagicMock(return_value={"canceled": []})
    hv.executor.post_heartbeat = mock.MagicMock(return_value={"status": "ok"})
    hv.executor.ping_clob_keepalive = mock.MagicMock(return_value=True)
    hv.executor.touch_hot_async_clob_socket = mock.AsyncMock(return_value=True)
    hv.executor.start_async_clob_keepalive_task = mock.MagicMock(return_value=None)
    hv.executor.client = types.SimpleNamespace(
        host="https://clob.polymarket.com",
        get_order=lambda _oid: None,
    )
    hv.save_state = mock.MagicMock(return_value=None)
    hv.reconcile_with_exchange = mock.MagicMock(return_value=None)
    hv._prewarm_active_market_tokens = mock.MagicMock(return_value=None)
    hv.monitor_recorder_staleness = mock.MagicMock(return_value=None)
    hv._scan_shm_c1_pairs = mock.MagicMock(return_value=0)
    hv.risk_controller._harvester_ref = hv
    hv.risk_controller.last_checked_equity = equity
    return hv


class TestV65RestoreAndOpsFixes(unittest.IsolatedAsyncioTestCase):
    def test_01_config_ruin_floor_42_and_riskless_ops_invariants(self) -> None:
        cfg_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

        rc = cfg["risk_controller"]
        self.assertEqual(float(rc["hard_ruin_floor_usd"]), 42.0)
        self.assertEqual(float(rc["riskless_hard_ruin_floor_usd"]), 30.0)
        self.assertTrue(bool(rc["decouple_riskless_boxes_from_directional_halt"]))

        dr = cfg["directional"]
        self.assertTrue(bool(dr["riskless_only_mode"]))

        rb = cfg["riskless_boxes"]
        self.assertIn("SOC2_EXACT_SCORE_2D_LATTICE", list(rb.get("paused_riskless_sleeves") or []))
        self.assertIn("D1_MAKER_ANCHOR_BOX", list(rb.get("paused_riskless_sleeves") or []))
        self.assertEqual(float(rb["max_correlated_oracle_event_nav_pct"]), 0.15)
        self.assertEqual(float(rb["multileg_3plus_min_reconciled_nav_usd"]), 500.0)
        self.assertFalse(bool(rb["certified_multileg_3plus_live_enabled"]))

        # $48.04 >= $42.00 + $3.00 ($45.00) auto-clears a prior equity halt.
        with tempfile.TemporaryDirectory() as td:
            ctrl = EmergencyRiskController(
                min_equity_floor_usd=float(rc["hard_ruin_floor_usd"]),
            )
            ctrl.kill_file = Path(td) / "KILL_SWITCH"
            ctrl.halted = True
            ctrl.halt_reason = "Account equity $48.04 < $62.00 hard ruin floor"
            halted = ctrl.check_equity_drawdown(48.04, allow_auto_clear=True)
            self.assertFalse(halted)
            self.assertFalse(ctrl.halted)
            self.assertEqual(ctrl.halt_reason, "")
            # Equity below $42.00 still triggers directional halt.
            self.assertTrue(ctrl.check_equity_drawdown(41.50, allow_auto_clear=True))

    def test_02_systemd_harvester_cgroup_memory_guardrails(self) -> None:
        svc_path = REPO_ROOT / "systemd" / "polymarket-live-harvester.service"
        raw = svc_path.read_bytes()
        self.assertNotIn(b"\r\n", raw, "systemd unit must use LF line endings only")
        txt = raw.decode("utf-8")
        for directive in (
            "Environment=MALLOC_ARENA_MAX=2",
            "MemoryHigh=750M",
            "MemoryMax=950M",
            "MemorySwapMax=0",
            "OOMScoreAdjust=-900",
        ):
            self.assertIn(directive, txt)

    async def test_03_run_loop_decouples_directional_halt_but_freezes_on_riskless_halt(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td_p = Path(td)
            hv = _make_isolated_harvester(td_p, equity=38.00)
            hv.risk_controller.min_equity_floor_usd = 42.0
            hv.risk_controller.halted = True
            hv.risk_controller.halt_reason = "Account equity $38.00 < $42.00 hard ruin floor"

            # Verify directional is halted while riskless box loop is NOT halted ($38 >= $30).
            self.assertTrue(hv._should_decouple_riskless_halt())
            self.assertTrue(hv.risk_controller.is_halted())
            self.assertFalse(hv.risk_controller.is_riskless_box_halted())

            mgmt_calls = 0
            loop_cancel_calls = 0

            async def _fake_mgmt() -> None:
                nonlocal mgmt_calls, loop_cancel_calls
                mgmt_calls += 1
                loop_cancel_calls = hv.executor.cancel_all_orders.call_count
                if mgmt_calls >= 2:
                    hv._shutdown_requested = True

            async def _fake_refresh_collat() -> None:
                return None

            orig_sleep = asyncio.sleep

            async def _noop_sleep(_sec: float) -> None:
                await orig_sleep(0)
                return None

            async def _fake_fast_trigger(*_a: Any, **_kw: Any) -> None:
                return None

            async def _fake_fast_d1(*_a: Any, **_kw: Any) -> None:
                return None

            hv.check_resolutions_and_manage_positions = _fake_mgmt  # type: ignore[method-assign]
            hv._async_refresh_collateral = _fake_refresh_collat  # type: ignore[method-assign]
            hv._fast_trigger_consumer_loop = _fake_fast_trigger  # type: ignore[method-assign]
            hv._fast_d1_consumer_loop = _fake_fast_d1  # type: ignore[method-assign]
            hv._apply_governance_hot_reload = mock.AsyncMock(return_value=False)  # type: ignore[method-assign]
            hv._refresh_global_halt = mock.MagicMock(return_value=False)  # type: ignore[method-assign]

            with (
                mock.patch.dict(os.environ, {"PM_ENABLE_HARVESTER_MKT_WS": "0"}),
                mock.patch.object(harv_mod, "_ensure_file_logging", lambda: None),
                mock.patch.object(harv_mod, "DATA_DIR", td_p),
                mock.patch.object(harv_mod, "STATE_FILE", td_p / "live_harvester_state.json"),
                mock.patch.object(harv_mod, "PID_FILE", td_p / "harvester.pid"),
                mock.patch.object(harv_mod, "TRIGGER_FILE", td_p / "triggers.jsonl"),
                mock.patch.object(harv_mod, "RESOLUTIONS_FILE", td_p / "resolutions.jsonl"),
                mock.patch.object(harv_mod, "D1_LIVE_CANDIDATES_FILE", td_p / "d1.jsonl"),
                mock.patch.object(harv_mod, "_PolymarketPerpsLeadLagStream", None),
                mock.patch(
                    "src.polymarket_research.riskless_fast_feeds.PolygonScopedLogsWs",
                    side_effect=RuntimeError("mock disabled"),
                ),
                mock.patch.object(harv_mod.asyncio, "sleep", side_effect=_noop_sleep),
            ):
                await hv.run()

            self.assertGreaterEqual(mgmt_calls, 2, "Riskless loop must stay active above $30 floor")
            self.assertEqual(loop_cancel_calls, 0, "Decoupled directional halt must not cancel orders in loop")

            # Case B: drop below $30.00 riskless_hard_ruin_floor_usd => must freeze & cancel orders & run memory maint.
            hv2 = _make_isolated_harvester(td_p, equity=28.00)
            hv2.risk_controller.min_equity_floor_usd = 42.0
            hv2.risk_controller.halted = True
            hv2.risk_controller.halt_reason = "Account equity $28.00 < $42.00 hard ruin floor"
            self.assertTrue(hv2.risk_controller.is_riskless_box_halted())

            mgmt_calls_2 = 0
            sleep_calls_2 = 0
            mem_maint_calls_2 = 0
            halt_cancel_calls_2 = 0

            async def _fake_mgmt_2() -> None:
                nonlocal mgmt_calls_2
                mgmt_calls_2 += 1

            async def _fake_mem_maint_2(*_a: Any, **_kw: Any) -> bool:
                nonlocal mem_maint_calls_2
                mem_maint_calls_2 += 1
                return True

            async def _fake_sleep_2(sec: float) -> None:
                nonlocal sleep_calls_2, halt_cancel_calls_2
                await orig_sleep(0)
                if sec > 1.5:
                    return None
                sleep_calls_2 += 1
                halt_cancel_calls_2 = hv2.executor.cancel_all_orders.call_count
                if sleep_calls_2 >= 2:
                    hv2._shutdown_requested = True

            hv2.check_resolutions_and_manage_positions = _fake_mgmt_2  # type: ignore[method-assign]
            hv2._maybe_run_periodic_memory_maintenance = _fake_mem_maint_2  # type: ignore[method-assign]
            hv2._async_refresh_collateral = _fake_refresh_collat  # type: ignore[method-assign]
            hv2._fast_trigger_consumer_loop = _fake_fast_trigger  # type: ignore[method-assign]
            hv2._fast_d1_consumer_loop = _fake_fast_d1  # type: ignore[method-assign]
            hv2._apply_governance_hot_reload = mock.AsyncMock(return_value=False)  # type: ignore[method-assign]
            hv2._refresh_global_halt = mock.MagicMock(return_value=False)  # type: ignore[method-assign]

            with (
                mock.patch.dict(os.environ, {"PM_ENABLE_HARVESTER_MKT_WS": "0"}),
                mock.patch.object(harv_mod, "_ensure_file_logging", lambda: None),
                mock.patch.object(harv_mod, "DATA_DIR", td_p),
                mock.patch.object(harv_mod, "STATE_FILE", td_p / "live_harvester_state.json"),
                mock.patch.object(harv_mod, "PID_FILE", td_p / "harvester2.pid"),
                mock.patch.object(harv_mod, "TRIGGER_FILE", td_p / "triggers.jsonl"),
                mock.patch.object(harv_mod, "RESOLUTIONS_FILE", td_p / "resolutions.jsonl"),
                mock.patch.object(harv_mod, "D1_LIVE_CANDIDATES_FILE", td_p / "d1.jsonl"),
                mock.patch.object(harv_mod, "_PolymarketPerpsLeadLagStream", None),
                mock.patch(
                    "src.polymarket_research.riskless_fast_feeds.PolygonScopedLogsWs",
                    side_effect=RuntimeError("mock disabled"),
                ),
                mock.patch.object(harv_mod.asyncio, "sleep", side_effect=_fake_sleep_2),
            ):
                await hv2.run()

            self.assertEqual(mgmt_calls_2, 0, "Riskless loop must freeze below $30 riskless floor")
            self.assertGreaterEqual(mem_maint_calls_2, 1, "Memory maintenance must still run while halted")
            self.assertEqual(halt_cancel_calls_2, 1)

    async def test_04_stale_risk_halt_accounting_safeguard_auto_recovers_while_halted(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td_p = Path(td)
            hv = _make_isolated_harvester(td_p, equity=48.04)
            # Force full-loop halt (KILL_SWITCH) while stale risk_halt is also latched.
            kill_fp = td_p / "KILL_SWITCH"
            kill_fp.write_text("halt", encoding="utf-8")
            hv.risk_controller.kill_file = kill_fp
            hv.risk_halt = True
            hv.global_halt_reasons = ["PAA_ACCOUNTING_SAFEGUARD_HALT:stale_marker"]
            hv.reconciliation_required = True
            hv._last_pre_halt_gov_chk = 0.0

            safeguard_active = True

            def _fake_accounting_halt(*_a: Any, **_kw: Any) -> list[str]:
                return ["PAA_ACCOUNTING_SAFEGUARD_HALT:mismatch"] if safeguard_active else []

            orig_sleep = asyncio.sleep
            sleep_iters = 0

            async def _fake_sleep(sec: float) -> None:
                nonlocal sleep_iters, safeguard_active
                await orig_sleep(0)
                if sec > 1.5:
                    return None
                sleep_iters += 1
                if sleep_iters == 1:
                    # Simulate PAA accountant clearing ACCOUNTING_SAFEGUARD_ACTIVE.json on disk.
                    safeguard_active = False
                    hv._last_pre_halt_gov_chk = 0.0
                elif sleep_iters >= 2:
                    hv._shutdown_requested = True

            async def _fake_fast_trigger(*_a: Any, **_kw: Any) -> None:
                return None

            async def _fake_fast_d1(*_a: Any, **_kw: Any) -> None:
                return None

            hv._fast_trigger_consumer_loop = _fake_fast_trigger  # type: ignore[method-assign]
            hv._fast_d1_consumer_loop = _fake_fast_d1  # type: ignore[method-assign]
            hv._apply_governance_hot_reload = mock.AsyncMock(return_value=False)  # type: ignore[method-assign]
            hv._async_refresh_collateral = mock.AsyncMock(return_value=None)  # type: ignore[method-assign]

            with (
                mock.patch.dict(os.environ, {"PM_ENABLE_HARVESTER_MKT_WS": "0"}),
                mock.patch.object(harv_mod, "DATA_DIR", td_p),
                mock.patch.object(harv_mod, "STATE_FILE", td_p / "live_harvester_state.json"),
                mock.patch.object(harv_mod, "PID_FILE", td_p / "harvester3.pid"),
                mock.patch.object(harv_mod, "TRIGGER_FILE", td_p / "triggers.jsonl"),
                mock.patch.object(harv_mod, "RESOLUTIONS_FILE", td_p / "resolutions.jsonl"),
                mock.patch.object(harv_mod, "D1_LIVE_CANDIDATES_FILE", td_p / "d1.jsonl"),
                mock.patch.object(harv_mod, "_PolymarketPerpsLeadLagStream", None),
                mock.patch(
                    "src.polymarket_research.riskless_fast_feeds.PolygonScopedLogsWs",
                    side_effect=RuntimeError("mock disabled"),
                ),
                mock.patch.object(harv_mod.asyncio, "sleep", side_effect=_fake_sleep),
                mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt",
                    side_effect=_fake_accounting_halt,
                ),
            ):
                await hv.run()

            self.assertFalse(hv.risk_halt, "Stale risk_halt must unlatch once ACCOUNTING_SAFEGUARD clears")
            self.assertEqual(hv.global_halt_reasons, [])
            self.assertFalse(hv.reconciliation_required)

    async def test_05_seen_d1_emit_ids_bounded_across_watchlist_and_reject_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            hv = _make_isolated_harvester(td_p, equity=48.04)
            hv._index_clinched_ws_cand = mock.MagicMock(return_value=True)  # type: ignore[method-assign]
            hv._register_c1_ws_pair = mock.MagicMock(return_value=True)  # type: ignore[method-assign]

            cand_fp = td_p / "d1_live_box_candidates.jsonl"
            hv._d1_cand_initialized = True
            hv._last_d1_cand_offset = 0
            lines = []
            for i in range(4500):
                lines.append(
                    json.dumps(
                        {
                            "box_type": "CLINCH_WATCHLIST_REG",
                            "dedupe_key": f"watch_{i}",
                            "ts_unix": 1794000000.0 + i,
                        }
                    )
                )
            for i in range(600):
                lines.append(
                    json.dumps(
                        {
                            "box_type": "DOMINANCE_MAKER_ANCHOR",
                            "dedupe_key": f"mkr_{i}",
                            "ts_unix": 1794010000.0 + i,
                            "leg_a_market_id": f"m_{i}",
                            "leg_b_market_id": f"mb_{i}",
                        }
                    )
                )
            cand_fp.write_text("\n".join(lines) + "\n", encoding="utf-8")

            with (
                mock.patch.object(harv_mod, "DATA_DIR", td_p),
                mock.patch.object(harv_mod, "STATE_FILE", td_p / "live_harvester_state.json"),
                mock.patch.object(harv_mod, "D1_LIVE_CANDIDATES_FILE", cand_fp),
                mock.patch.dict(
                    GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                    {"enable_two_leg_maker_anchor_boxes": False},
                ),
            ):
                await hv._poll_d1_live_box_candidates(time.time())

            self.assertGreater(len(hv._seen_d1_emit_ids), 0)
            self.assertLessEqual(len(hv._seen_d1_emit_ids), 4096)

    async def test_06_memory_leak_cure_evict_stale_caches_and_malloc_trim(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            hv = _make_isolated_harvester(td_p, equity=48.04)
            now_f = time.time()

            hv.active_positions["active_1"] = {
                "trade_id": "active_1",
                "market_id": "keep_mid",
                "token_id": "keep_tok",
            }
            # Insert active position keys FIRST (oldest FIFO slots) so only protected-key checks save them.
            hv.market_condition_ids["keep_mid"] = "keep_cond"
            hv.market_tokens_cache["keep_mid_UP"] = "keep_tok"
            hv.traded_market_ids.add("keep_mid")
            hv.trades_per_market["keep_mid"] = 1
            hv.executor._fee_cache["keep_tok"] = 0
            hv.executor._tick_size_cache["keep_tok"] = "0.01"
            hv.__dict__["_c1_ws_pairs"] = {"keep_tok": {"expiry_ts": now_f + 300.0}}
            hv.__dict__["_clinched_ws_watchlist"] = {
                "keep_tok": {"expiry_ts": now_f + 300.0},
                "expired_tok": {"expiry_ts": now_f - 120.0},
            }
            hv._pos_market_ws = types.SimpleNamespace(_tick_sizes={"keep_tok": "0.01"})

            for i in range(2500):
                hv.__dict__.setdefault("_d1_retry_cooldown_until", {})[f"k_{i}"] = now_f - 10.0
                hv.__dict__.setdefault("_ovr_unwind_cd", {})[f"k_{i}"] = now_f - 700.0
                hv.__dict__.setdefault("_d1_dirty_token_until", {})[f"tok_{i}"] = now_f - 5.0
                hv.__dict__.setdefault("_c1_ws_cd", {})[f"c1_{i}"] = now_f - 200.0
                hv.__dict__.setdefault("_clinched_ws_snipe_cd", {})[f"sn_{i}"] = now_f - 200.0
                hv.__dict__.setdefault("_shm_c1_overround_cd", {})[f"ov_{i}"] = now_f - 200.0
                hv.__dict__.setdefault("_d1_clean_pre_bal_cache", {})[f"pb_{i}"] = (0.0, now_f - 4000.0)
                hv._spot_cache[f"sp_{i}"] = (100.0, now_f - 200.0)
                hv.market_condition_ids[f"m_{i}"] = f"cond_{i}"
                hv.market_tokens_cache[f"m_{i}_UP"] = f"tok_{i}"
                hv.traded_market_ids.add(f"m_{i}")
                hv.trades_per_market[f"m_{i}"] = 1
                hv.trades_per_market_direction[(f"m_{i}", "UP")] = 1
            for i in range(6000):
                hv._record_seen_d1_emit_id(f"emit_{i}", max_entries=6500)
                hv.executor._fee_cache[f"ftok_{i}"] = 0
                hv.executor._tick_size_cache[f"ftok_{i}"] = "0.01"
                hv._pos_market_ws._tick_sizes[f"wtok_{i}"] = "0.01"
                if i < 650:
                    hv.__dict__["_c1_ws_pairs"][f"cp_{i}"] = {"expiry_ts": now_f + 300.0}
                    hv.__dict__["_clinched_ws_watchlist"][f"cw_{i}"] = {"expiry_ts": now_f + 300.0}
            hv.closed_positions = [{"trade_id": f"c_{i}"} for i in range(1200)]
            hv.__dict__["_prewarmed_candle_mids"] = {f"pm_{i}": now_f for i in range(900)}
            for i in range(200):
                setattr(hv, f"_prewarmed_candle_{i}", True)

            hv._evict_stale_caches(now_f)

            self.assertEqual(len(hv.__dict__["_d1_retry_cooldown_until"]), 0)
            self.assertEqual(len(hv.__dict__["_ovr_unwind_cd"]), 0)
            self.assertEqual(len(hv.__dict__["_d1_dirty_token_until"]), 0)
            self.assertEqual(len(hv.__dict__["_d1_clean_pre_bal_cache"]), 0)
            self.assertEqual(len(hv._spot_cache), 0)
            self.assertLessEqual(len(hv._seen_d1_emit_ids), 4096)
            self.assertLessEqual(len(hv.market_condition_ids), 2048)
            self.assertLessEqual(len(hv.market_tokens_cache), 4096)
            self.assertLessEqual(len(hv.traded_market_ids), 501)
            self.assertLessEqual(len(hv.trades_per_market), 1024)
            self.assertLessEqual(len(hv.trades_per_market_direction), 2048)
            self.assertLessEqual(len(hv.closed_positions), 500)
            self.assertLessEqual(len(hv.__dict__["_prewarmed_candle_mids"]), 512)
            self.assertLessEqual(len(hv.executor._fee_cache), 4096)
            self.assertLessEqual(len(hv.executor._tick_size_cache), 4096)
            self.assertLessEqual(len(hv._pos_market_ws._tick_sizes), 4096)
            self.assertLessEqual(len(hv.__dict__["_c1_ws_pairs"]), 512)
            self.assertLessEqual(len(hv.__dict__["_clinched_ws_watchlist"]), 512)
            self.assertNotIn("expired_tok", hv.__dict__["_clinched_ws_watchlist"])
            # Oldest active position keys must survive pruning across all protected dicts.
            self.assertIn("keep_mid", hv.market_condition_ids)
            self.assertIn("keep_mid_UP", hv.market_tokens_cache)
            self.assertIn("keep_mid", hv.traded_market_ids)
            self.assertIn("keep_mid", hv.trades_per_market)
            self.assertIn("keep_tok", hv.executor._fee_cache)
            self.assertIn("keep_tok", hv.executor._tick_size_cache)
            self.assertIn("keep_tok", hv._pos_market_ws._tick_sizes)
            self.assertIn("keep_tok", hv.__dict__["_c1_ws_pairs"])
            self.assertIn("keep_tok", hv.__dict__["_clinched_ws_watchlist"])

            # Even with non-empty _clinched_ws_watchlist, periodic maintenance triggers full release on 300s cadence.
            hv.__dict__["_clinched_ws_watchlist"] = {"live_tok": {"expiry_ts": now_f + 300.0}}
            hv.__dict__["_last_full_gc_ts"] = 0.0
            hv.__dict__["_last_mem_maint_ts"] = 0.0
            with mock.patch.object(hv, "_release_unused_heap_memory", return_value=1) as rel_mock:
                ran = await hv._maybe_run_periodic_memory_maintenance(now_f, interval_sec=120.0)
            self.assertTrue(ran)
            rel_mock.assert_called_once()

    async def test_07_hot_reload_syncs_lowered_equity_floor_and_clears_halt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            hv = _make_isolated_harvester(td_p, equity=48.04)
            hv.risk_controller.min_equity_floor_usd = 62.0
            hv.risk_controller.halted = True
            hv.risk_controller.halt_reason = "Account equity $48.04 < $62.00 hard ruin floor"
            hv._halt_logged_active = True

            with mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(True, GLOBAL_GOVERNANCE_MANAGER.snapshot)):
                reloaded = await hv._apply_governance_hot_reload(time.time())

            self.assertTrue(reloaded)
            self.assertEqual(float(hv.risk_controller.min_equity_floor_usd), 42.0)
            self.assertFalse(hv.risk_controller.halted)
            self.assertEqual(hv.risk_controller.halt_reason, "")

    def test_08_has_custom_get_market_book_detects_class_monkeypatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hv = _make_isolated_harvester(Path(td), equity=48.04)
            self.assertFalse(hv._has_custom_get_market_book())
            with mock.patch.object(type(hv.executor), "get_market_book", lambda _self, _tok: {"bids": [], "asks": []}):
                self.assertTrue(hv._has_custom_get_market_book())
            self.assertFalse(hv._has_custom_get_market_book())

    def test_09_paa_cli_six_hour_eval_skips_pytest_on_swapless_low_ram(self) -> None:
        import argparse
        import io
        from contextlib import redirect_stdout
        import scripts.paa_cli as paa_cli

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            meminfo_swapless = td_p / "meminfo_finland"
            meminfo_swapless.write_text("MemTotal:        4000768 kB\nSwapTotal:             0 kB\n", encoding="utf-8")
            cgroup_swap = td_p / "memory.swap.max"
            cgroup_swap.write_text("0\n", encoding="utf-8")
            skip, reason, swap_kb, mem_kb = paa_cli._should_skip_heavy_pytest_on_low_ram(
                meminfo_path=meminfo_swapless,
                cgroup_swap_max_path=cgroup_swap,
            )
            self.assertTrue(skip)
            self.assertIn("D010_LOW_RAM_OR_SWAPLESS", reason)
            self.assertEqual(swap_kb, 0)
            self.assertEqual(mem_kb, 4000768)

            # Even if host SwapTotal > 0, cgroup MemorySwapMax=0 + 3.9 GiB RAM triggers skip.
            meminfo_cgroup = td_p / "meminfo_cgroup"
            meminfo_cgroup.write_text("MemTotal:        4000768 kB\nSwapTotal:       4194300 kB\n", encoding="utf-8")
            skip2, _, swap_kb2, _ = paa_cli._should_skip_heavy_pytest_on_low_ram(
                meminfo_path=meminfo_cgroup,
                cgroup_swap_max_path=cgroup_swap,
            )
            self.assertTrue(skip2)
            self.assertEqual(swap_kb2, 0)

            # cmd_six_hour_eval must NOT invoke subprocess.run(pytest) when skip_pt=True.
            fake_dir = mock.MagicMock()
            fake_dir.paa_dir = td_p
            fake_dir.cfg = {}
            fake_dir.researcher.run_research_cycle.return_value = {"ok": True}
            fake_dir.deployer.ensure_baseline_staging_release.return_value = {"release_id": "base"}
            buf = io.StringIO()
            with (
                mock.patch.object(paa_cli, "_ensure_systemd_user_env", return_value=None),
                mock.patch.object(paa_cli, "PAADirector", return_value=fake_dir),
                mock.patch.object(
                    paa_cli,
                    "_should_skip_heavy_pytest_on_low_ram",
                    return_value=(True, "D010_LOW_RAM_OR_SWAPLESS(swap_kb=0,mem_kb=4000768)", 0, 4000768),
                ),
                mock.patch.object(paa_cli.subprocess, "run", side_effect=AssertionError("pytest must not run")) as sub_mock,
                redirect_stdout(buf),
            ):
                rc = paa_cli.cmd_six_hour_eval(argparse.Namespace())
            self.assertEqual(rc, 0)
            sub_mock.assert_not_called()
            summary = json.loads(buf.getvalue())
            self.assertTrue(summary["qa_passed"])
            self.assertEqual(summary["qa_mode"], "SWAPLESS_SMOKE_CHECK")
            self.assertIn("SWAPLESS_SAFE_STAGE_GATE_OK", summary["qa_output_tail"])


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
    unittest.main(verbosity=2)
