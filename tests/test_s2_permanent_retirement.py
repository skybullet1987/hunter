"""PCL-047 Track C unit tests: Permanent S2_EXACT_TWAP_LOCK / S2_RTDS_EXACT_TWAP_INTEGRATOR retirement.

Covers all 5 verification criteria from the Track C Purged-WFO forensic verdict (#24) plus
the Recorder PM_RECORDER_DISABLE_S2_5M_WINDOW=1 bonus (keeping 15m/5m D1 overlap & 4h intact).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import inspect
import json
import os
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.paa_os.permissions import PermissionGate
from src.polymarket_research import alpha_124_shadow_daemon as a124
from src.polymarket_research import polymarket_terminal_recorder as rec_mod
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestS2PermanentRetirement(unittest.TestCase):
    def test_01_s2_bridge_scanning_disabled_when_live_false(self) -> None:
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d.single_scan = False
        d.riskless_bridge_only = True
        now = time.time()

        # Even if PM_UNQUARANTINE_S2_TWAP_LOCK=1 were set, bridge-only MUST still disable S2 when enable_s2_twap_lock_live=False
        with patch.dict(os.environ, {"PM_UNQUARANTINE_S2_TWAP_LOCK": "1"}, clear=False):
            self.assertFalse(d._s2_bridge_scanning_enabled())

            # scan_exact_twap_locks clears twap_candles with 0 discovery/books/emit calls and 0 logs
            d.twap_candles = {
                "BTC_5m": SimpleNamespace(asset="BTC", end_ts=now + 40.0, up_token="tok_s2_u", down_token="tok_s2_d")
            }
            disc_called = False
            books_called = False

            async def _fail_disc(*a, **kw):
                nonlocal disc_called
                disc_called = True

            async def _fail_books(*a, **kw):
                nonlocal books_called
                books_called = True
                return {}

            d.discover_active_twap_candles = _fail_disc
            d.fetch_books_batch = _fail_books
            with self.assertNoLogs(a124.logger, level="INFO"):
                asyncio.run(d.scan_exact_twap_locks([], now_ts=now))
            self.assertEqual(d.twap_candles, {})
            self.assertFalse(disc_called)
            self.assertFalse(books_called)

            # _desired_d1_ws_tokens excludes twap_candles
            d.twap_candles = {
                "BTC_5m": SimpleNamespace(asset="BTC", end_ts=now + 40.0, up_token="tok_s2_u", down_token="tok_s2_d")
            }
            d._dormant_opps_path = Path("__nonexistent_s2_retire_test__.json")
            toks = d._desired_d1_ws_tokens(now, max_cap=100)
            self.assertNotIn("tok_s2_u", toks)
            self.assertNotIn("tok_s2_d", toks)

            # post_shadow_maker_entry rejects S2 and manage_pending_maker_orders evicts residual S2 orders
            posted = asyncio.run(
                d.post_shadow_maker_entry(
                    sleeve="S2_RTDS_EXACT_TWAP_INTEGRATOR",
                    dedupe_key="s2_mkr_test",
                    asset="BTC",
                    title="BTC 5m",
                    side_label="UP",
                    token_id="tok_s2_u",
                    p_model=0.999,
                    close_ts=now + 20.0,
                    extra={},
                    prefetched_book={"bids": [{"price": "0.990", "size": "100"}], "asks": [{"price": "0.995", "size": "100"}]},
                )
            )
            self.assertFalse(posted)

            d.pending_maker_orders = {
                "oid_s2": {"order_id": "oid_s2", "sleeve": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "dedupe_key": "dk_s2_evict"}
            }
            d.entered_keys.add("dk_s2_evict")
            asyncio.run(d.manage_pending_maker_orders())
            self.assertNotIn("oid_s2", d.pending_maker_orders)
            self.assertNotIn("dk_s2_evict", d.entered_keys)

    def test_02_s2_bg_deferral_disabled_when_retired(self) -> None:
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d.single_scan = False
        d.riskless_bridge_only = True
        rf_src = inspect.getsource(a124.Alpha124ShadowDaemon.run_forever)
        self.assertIn("self._s2_bridge_scanning_enabled()", rf_src)
        self.assertIn("_s2_live_active = self._s2_bridge_scanning_enabled()", rf_src)
        # Evaluate the exact deferral predicate inside final 42s of 5m window
        _rem_5m_bg = 20.0
        _defer_bg_for_s2 = bool(d.riskless_bridge_only and d._s2_bridge_scanning_enabled() and (0.0 < _rem_5m_bg <= 42.0))
        self.assertFalse(_defer_bg_for_s2)

    def test_03_systemd_units_quarantine_s2_and_disable_recorder_5m_window(self) -> None:
        a124_svc = (REPO_ROOT / "systemd" / "polymarket-alpha124-shadow.service").read_text(encoding="utf-8")
        self.assertIn("Environment=PM_UNQUARANTINE_S2_TWAP_LOCK=0", a124_svc)
        self.assertNotIn("Environment=PM_UNQUARANTINE_S2_TWAP_LOCK=1", a124_svc)

        rec_svc = (REPO_ROOT / "systemd" / "polymarket-recorder.service").read_text(encoding="utf-8")
        self.assertIn("Environment=PM_RECORDER_DISABLE_S2_5M_WINDOW=1", rec_svc)

        # Verify recorder gates non-overlap 5m final-60s when env=1 while keeping 15m/5m D1 overlap & 4h final-16m intact
        now_t = 1_795_335_000.0
        r_btc = rec_mod.PolymarketDualFeed1HRecorder(asset="BTC", riskless_bus_only=True)
        r_btc.market_15m = {"expiry_ts": now_t + 720.0}
        r_btc.market_4h = {"expiry_ts": now_t + 5400.0}
        with patch.dict(os.environ, {"PM_RECORDER_DISABLE_S2_5M_WINDOW": "1"}, clear=False):
            # Non-overlap 5m final-55s -> OFF
            self.assertFalse(r_btc._bus_horizon_ws_active("5m", now_t + 55.0, now_t))
            # 15m/5m D1 overlap -> STILL ON
            r_btc.market_15m = {"expiry_ts": now_t + 260.0}
            self.assertTrue(r_btc._bus_horizon_ws_active("5m", now_t + 260.0, now_t))
            self.assertTrue(r_btc._bus_horizon_ws_active("15m", now_t + 260.0, now_t))
            # 4h final 16m -> STILL ON
            r_btc.market_15m = {"expiry_ts": now_t + 720.0}
            r_btc.market_4h = {"expiry_ts": now_t + 600.0}
            self.assertTrue(r_btc._bus_horizon_ws_active("4h", now_t + 600.0, now_t))
            self.assertTrue(r_btc._bus_horizon_ws_active("5m", now_t + 180.0, now_t))
            # Fast-tick throttle outside urgent C1 -> stays 0.15s even inside rem_5m <= 45s
            self.assertEqual(r_btc._fast_tick_throttle_sec(1_795_335_280.0), 0.15)

    def test_04_existing_quarantine_and_single_scan_parity(self) -> None:
        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("PM_QUARANTINE_LOSING_SLEEVES", "PM_UNQUARANTINE_S2_TWAP_LOCK")
        }
        with patch.dict(os.environ, clean_env, clear=True):
            self.assertFalse(a124.is_shadow_sleeve_quarantined("S2_EXACT_TWAP_LOCK"))
            d_single = a124.Alpha124ShadowDaemon(single_scan=True)
            d_single.riskless_bridge_only = True
            self.assertTrue(d_single._s2_bridge_scanning_enabled())

            d_full = a124.Alpha124ShadowDaemon(single_scan=True)
            d_full.single_scan = False
            d_full.riskless_bridge_only = False
            self.assertTrue(d_full._s2_bridge_scanning_enabled())

    def test_05_permission_gate_clean_and_config_s2_locked_false(self) -> None:
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg.get("riskless_boxes") or {}
        self.assertFalse(bool(rb.get("enable_s2_twap_lock_live", True)))
        paused = {str(x).strip().upper() for x in (rb.get("paused_riskless_sleeves") or ())}
        self.assertIn("S2_EXACT_TWAP_LOCK", paused)
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", paused)

        ok, viols = PermissionGate().inspect_candidate_diff([
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/polymarket_terminal_recorder.py",
            "systemd/polymarket-alpha124-shadow.service",
            "systemd/polymarket-recorder.service",
        ], "")
        self.assertTrue(ok, f"Unexpected PermissionGate violations: {viols}")


if __name__ == "__main__":
    unittest.main()
