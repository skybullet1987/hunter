#!/usr/bin/env python3
"""
PCL-166 unit tests:
1. Alpha-124 `_recorder_d1fast_covered_assets` skips duplicate 15m/5m CLOB WS subscriptions for
   recorder-covered assets (`BTC`, `ETH`, `SOL`, `XRP`, `HYPE`) when `/dev/shm/pm_fast_tick_*.json`
   is fresh (<=15s) and `enable_recorder_d1fast_ipc=True`, while keeping non-recorder assets (`BNB`,
   `DOGE`, `ZEC`), `4h` dominance pairs (`dominance_4h_pairs`), and failing over automatically when
   the SHM file goes stale (>15s) or `enable_recorder_d1fast_ipc=False`.
2. Harvester `_recorder_d1fast_covered_assets` drops non-4h recorder-covered `_d1_ws_pairs` tokens
   from `_desired_market_ws_tokens` (and skips `WS_PREWARM_REG` for them) while preserving non-recorder
   D1 pairs, `4h` D1 pairs, positions, clinch/C1 tokens, and auto-failover on stale SHM.
3. Alpha-124 bridge-only paused `NR0`/`GAS1` REST pruning and `300s`/`180s` background cadences.
4. Pure LF (`0` CRLF), byte-identical ledger mirror, manifest registration, and `PermissionGate == (True, [])`.
"""
from __future__ import annotations

import inspect
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
import src.polymarket_research.alpha_124_shadow_daemon as a124_mod  # noqa: E402
import src.polymarket_research.polymarket_live_harvester as lh_mod  # noqa: E402


class TestPCL166RecorderD1FastDedupAndPausedRestTrim(unittest.TestCase):
    def test_01_alpha124_recorder_d1fast_dedup_keeps_non_recorder_and_4h_and_auto_failover(self) -> None:
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as td:
            shm_dir = Path(td)
            btc_p = shm_dir / "pm_fast_tick_BTC.json"
            btc_p.write_text(json.dumps({"asset": "BTC", "clob_ws_connected": True, "pad": "x" * 240}), encoding="utf-8")
            os.utime(btc_p, (now_ts - 1.0, now_ts - 1.0))

            d = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
            try:
                d._shm_dir_override = shm_dir
                btc_15 = SimpleNamespace(asset="BTC", end_ts=now_ts + 300.0, up_token="btc_15_up", down_token="btc_15_dn")
                btc_5 = SimpleNamespace(asset="BTC", end_ts=now_ts + 300.0, up_token="btc_5_up", down_token="btc_5_dn")
                bnb_15 = SimpleNamespace(asset="BNB", end_ts=now_ts + 300.0, up_token="bnb_15_up", down_token="bnb_15_dn")
                bnb_5 = SimpleNamespace(asset="BNB", end_ts=now_ts + 300.0, up_token="bnb_5_up", down_token="bnb_5_dn")
                btc_4h = SimpleNamespace(asset="BTC", end_ts=now_ts + 600.0, up_token="btc_4h_up", down_token="btc_4h_dn")
                d.dominance_pairs = {"BTC_1": (btc_15, btc_5), "BNB_1": (bnb_15, bnb_5)}
                d.dominance_4h_pairs = {"BTC_4H": (btc_4h, btc_15)}

                snap_on = {
                    "riskless_boxes": {
                        "alpha124_ws_watch_max_tokens": 450,
                        "enable_graduated_d1_box": True,
                        "enable_recorder_d1fast_ipc": True,
                        "ipc_subhourly_d1_max_age_sec": 15.0,
                        "enable_zerofee1_mergeable_sweeper": False,
                        "enable_xm_passive_maker_canary": False,
                        "enable_two_leg_maker_anchor_boxes": False,
                        "paused_riskless_sleeves": [],
                    }
                }
                with mock.patch.object(
                    type(a124_mod.GLOBAL_GOVERNANCE_MANAGER),
                    "snapshot",
                    new_callable=mock.PropertyMock,
                    return_value=snap_on,
                ):
                    self.assertEqual(d._recorder_d1fast_covered_assets(now_ts), {"BTC"})
                    toks = d._desired_d1_ws_tokens(now_ts)
                    # BTC 5m/15m skipped from dominance_pairs (only 4h pair kept -> btc_4h_up/dn + btc_15_up/dn, NOT btc_5_up/dn)
                    self.assertNotIn("btc_5_up", toks)
                    self.assertNotIn("btc_5_dn", toks)
                    self.assertIn("btc_4h_up", toks)
                    # Non-recorder BNB 5m/15m preserved
                    self.assertIn("bnb_5_up", toks)
                    self.assertIn("bnb_15_up", toks)

                    # Failover when SHM goes stale (>15s) -> BTC 5m automatically re-subscribed
                    os.utime(btc_p, (now_ts - 30.0, now_ts - 30.0))
                    self.assertEqual(d._recorder_d1fast_covered_assets(now_ts), set())
                    toks_fo = d._desired_d1_ws_tokens(now_ts)
                    self.assertIn("btc_5_up", toks_fo)
                    self.assertIn("btc_5_dn", toks_fo)

                # Failover when enable_recorder_d1fast_ipc=False
                os.utime(btc_p, (now_ts - 1.0, now_ts - 1.0))
                snap_off = {
                    "riskless_boxes": {
                        **snap_on["riskless_boxes"],
                        "enable_recorder_d1fast_ipc": False,
                    }
                }
                with mock.patch.object(
                    type(a124_mod.GLOBAL_GOVERNANCE_MANAGER),
                    "snapshot",
                    new_callable=mock.PropertyMock,
                    return_value=snap_off,
                ):
                    self.assertEqual(d._recorder_d1fast_covered_assets(now_ts), set())
            finally:
                _ex = getattr(d, "_state_io_executor", None)
                if _ex is not None:
                    _ex.shutdown(wait=False)

    def test_02_harvester_recorder_d1fast_dedup_keeps_non_recorder_and_4h_and_failover(self) -> None:
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as td:
            shm_dir = Path(td)
            eth_p = shm_dir / "pm_fast_tick_ETH.json"
            eth_p.write_text(json.dumps({"asset": "ETH", "clob_ws_connected": True, "pad": "x" * 240}), encoding="utf-8")
            os.utime(eth_p, (now_ts - 1.0, now_ts - 1.0))

            hv = lh_mod.PolymarketLiveHarvester.__new__(lh_mod.PolymarketLiveHarvester)
            hv.dry_run = False
            hv._shm_dir_override = shm_dir
            hv.active_positions = {"POS_1": {"token_id": "pos_tok_1"}}
            hv.pending_entry_intents = {}
            hv._d1_ws_pairs = {
                "ETH_15m_5m": {
                    "asset": "ETH",
                    "pair_horizons": "15m_5m",
                    "is_4h_mixed": False,
                    "expiry_ts": now_ts + 300.0,
                    "tok_a": "eth_15_tok",
                    "tok_b": "eth_5_tok",
                    "opp_a": "eth_15_opp",
                    "opp_b": "eth_5_opp",
                },
                "ETH_4h_15m": {
                    "asset": "ETH",
                    "pair_horizons": "4h_15m",
                    "is_4h_mixed": True,
                    "expiry_ts": now_ts + 600.0,
                    "tok_a": "eth_4h_tok",
                    "tok_b": "eth_4h_b_tok",
                    "opp_a": "eth_4h_opp",
                    "opp_b": "eth_4h_b_opp",
                },
                "BNB_15m_5m": {
                    "asset": "BNB",
                    "pair_horizons": "15m_5m",
                    "is_4h_mixed": False,
                    "expiry_ts": now_ts + 300.0,
                    "tok_a": "bnb_15_tok",
                    "tok_b": "bnb_5_tok",
                    "opp_a": "bnb_15_opp",
                    "opp_b": "bnb_5_opp",
                },
            }
            hv._recent_candidate_ws_tokens = {"eth_5_tok": now_ts + 300.0, "r0_keep": now_ts + 300.0}
            hv._pos_market_ws = SimpleNamespace(num_shards=6, max_tokens=1500)
            hv._load_v8_lp2a_ws_candidate_tokens = lambda _t=None: []
            hv._load_r0_ws_top30_watchlist_tokens = lambda _t=None: ["c1_r0_tok"]

            snap = {
                "riskless_boxes": {
                    "enable_internal_d1_ws_scanner": True,
                    "enable_graduated_d1_box": True,
                    "enable_recorder_d1fast_ipc": True,
                    "ipc_subhourly_d1_max_age_sec": 15.0,
                    "paused_riskless_sleeves": [],
                }
            }
            with (
                mock.patch.object(
                    type(lh_mod.GLOBAL_GOVERNANCE_MANAGER),
                    "snapshot",
                    new_callable=mock.PropertyMock,
                    return_value=snap,
                ),
                mock.patch(
                    "src.polymarket_research.stage_c_zero_loss_velocity.evaluate_d1_live_probation_breaker",
                    return_value=None,
                ),
                mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion.desired_market_ws_tokens_impl",
                    return_value=["pos_tok_1", "eth_5_tok", "clinch_tok_1"],
                ),
            ):
                toks = hv._desired_market_ws_tokens(now_ts)
                # ETH 15m_5m dropped (covered by recorder D1FAST IPC)
                for dt in ("eth_15_tok", "eth_5_tok", "eth_15_opp", "eth_5_opp"):
                    self.assertNotIn(dt, toks)
                # ETH 4h_15m, BNB 15m_5m, positions, clinch, R0 preserved
                for keep in ("eth_4h_tok", "bnb_15_tok", "bnb_5_tok", "pos_tok_1", "clinch_tok_1", "c1_r0_tok", "r0_keep"):
                    self.assertIn(keep, toks)

                # Failover on stale SHM -> ETH 15m_5m re-armed immediately
                os.utime(eth_p, (now_ts - 30.0, now_ts - 30.0))
                toks_fo = hv._desired_market_ws_tokens(now_ts)
                self.assertIn("eth_15_tok", toks_fo)
                self.assertIn("eth_5_tok", toks_fo)

        poll_src = inspect.getsource(lh_mod.PolymarketLiveHarvester._poll_d1_live_box_candidates_unlocked)
        self.assertIn("self._recorder_d1fast_covered_assets(now_ts)", poll_src)

    def test_03_alpha124_paused_nr0_gas1_and_cadence_invariants(self) -> None:
        nr_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon._scan_tradfi_sports_nr_core)
        self.assertIn("_skip_nr0_bridge = bool(", nr_src)
        self.assertIn('"NR0_ZERO_FEE_SLATE_ARB", "NR0_ALL_YES_COMPLETE_SET"', nr_src)

        gas_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon._scan_phase2_macro_counting_gas_core)
        self.assertIn("_skip_gas_bridge = bool(", gas_src)
        self.assertIn('"GAS1_AAA_GASOLINE_LOCK" in _paused_gas_s', gas_src)

        run_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon.run_forever)
        self.assertIn("300.0", run_src)
        self.assertIn("180.0 if _xm_disabled_a124 else 35.0", run_src)

    def test_04_manifest_lf_ledger_mirror_and_permission_gate(self) -> None:
        rel_test = "tests/test_pcl166_recorder_d1fast_dedup_and_paused_rest_trim.py"
        self.assertIn(rel_test, DEPLOY_MANIFEST)
        self.assertIn(rel_test, LOCAL_DEPLOYED_MODELS_QA_GATE)
        changed_rels = [
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "scripts/deploy_polymarket_live.py",
            rel_test,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in changed_rels:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        ok, reasons = PermissionGate().inspect_candidate_diff(changed_files=changed_rels, diff_text="")
        self.assertTrue(ok, f"PermissionGate rejected PCL-166 diff: {reasons}")


if __name__ == "__main__":
    unittest.main()
