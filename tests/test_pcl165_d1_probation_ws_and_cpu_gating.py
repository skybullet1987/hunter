"""
PCL-165 unit tests:
1. Alpha-124 dynamic D1 probation WS & scanner gating via fresh `execution_control_plane_status.json`
   (plus fail-safe re-arming when cleared or stale >600s).
2. Alpha-124 `_zf_primary_tok_cap = min(40, _zf_tok_budget)` fix so 0 ZeroFee/CAL1 WS tokens leak
   when `cal1_ladders` is populated and `enable_zerofee1_mergeable_sweeper` + XM/2-leg are disabled.
3. Alpha-124 `run_forever` & `_run_gatling_fast_gun_loop` D1 suppression cadence/wakeup invariants.
4. Harvester `_is_d1_probation_ws_suppressed` dropping `_d1_ws_pairs` & `WS_PREWARM_REG` 5m/15m
   tokens from `_desired_market_ws_tokens` while probation is tripped (preserving positions/clinch/C1
   and re-arming automatically when cleared).
5. Pure LF (`0` CRLF), byte-identical ledger mirror, and `PermissionGate == (True, [])`.
"""
from __future__ import annotations

import asyncio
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

import src.polymarket_research.alpha_124_shadow_daemon as a124_mod  # noqa: E402
import src.polymarket_research.polymarket_live_harvester as lh_mod  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402


PROJECT_ROOT = REPO_ROOT


class TestPCL165D1ProbationWsAndCpuGating(unittest.TestCase):
    def test_01_alpha124_d1_probation_poll_ws_and_scanner_gating_and_rearm(self) -> None:
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cp_p = td_p / "execution_control_plane_status.json"
            cp_p.write_text(
                json.dumps(
                    {
                        "updated_ts": now_ts,
                        "total_account_equity_usd": 127.26,
                        "d1_probation_breaker_tripped": True,
                        "d1_probation_reason": "D1_PROBATION_BREAKER_TRIPPED:POST_RESET_LOSS_COUNT:losses=1/1",
                    }
                ),
                encoding="utf-8",
            )
            d = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
            try:
                m_long = SimpleNamespace(end_ts=now_ts + 300.0, up_token="d1_15m_up", down_token="d1_15m_dn")
                m_short = SimpleNamespace(end_ts=now_ts + 300.0, up_token="d1_5m_up", down_token="d1_5m_dn")
                d.dominance_pairs = {"BTC_1": (m_long, m_short)}
                d.dominance_4h_pairs = {"BTC_4H": (m_long, m_short)}
                d.uma_proposed_markets = {
                    "u1": {"id": "u1", "clobTokenIds": '["uma_yes_1", "uma_no_1"]', "bestBid": 0.98, "volume24hr": 5000.0}
                }
                snap_live = {
                    "riskless_boxes": {
                        "alpha124_ws_watch_max_tokens": 450,
                        "enable_graduated_d1_box": True,
                        "enable_zerofee1_mergeable_sweeper": False,
                        "enable_xm_passive_maker_canary": False,
                        "enable_two_leg_maker_anchor_boxes": False,
                        "paused_riskless_sleeves": ["S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"],
                    }
                }
                with (
                    mock.patch.object(a124_mod, "LIVE_POLYMARKET_DIR", td_p),
                    mock.patch.object(
                        type(a124_mod.GLOBAL_GOVERNANCE_MANAGER),
                        "snapshot",
                        new_callable=mock.PropertyMock,
                        return_value=snap_live,
                    ),
                ):
                    d._poll_live_control_plane_status(now_ts, force=True)
                    self.assertTrue(d._is_d1_bridge_suppressed(now_ts))
                    toks_sup = d._desired_d1_ws_tokens(now_ts)
                    self.assertNotIn("d1_5m_up", toks_sup)
                    self.assertNotIn("d1_15m_up", toks_sup)
                    self.assertIn("uma_yes_1", toks_sup)

                    # scan_same_oracle_dominance_boxes must short-circuit and clear stale pairs
                    opps: list = []
                    asyncio.run(d.scan_same_oracle_dominance_boxes(opps, now_ts=now_ts))
                    self.assertEqual(d.dominance_pairs, {})
                    self.assertEqual(d.dominance_4h_pairs, {})

                    # Clear breaker in control plane status -> must re-arm cleanly
                    d.dominance_pairs = {"BTC_1": (m_long, m_short)}
                    cp_p.write_text(
                        json.dumps(
                            {
                                "updated_ts": now_ts + 35.0,
                                "total_account_equity_usd": 127.26,
                                "d1_probation_breaker_tripped": False,
                                "d1_probation_reason": "",
                            }
                        ),
                        encoding="utf-8",
                    )
                    os.utime(cp_p, (now_ts + 35.0, now_ts + 35.0))
                    d._poll_live_control_plane_status(now_ts + 35.0)
                    self.assertFalse(d._is_d1_bridge_suppressed(now_ts + 35.0))
                    toks_armed = d._desired_d1_ws_tokens(now_ts + 35.0)
                    self.assertIn("d1_5m_up", toks_armed)
                    self.assertIn("d1_15m_up", toks_armed)

                    # Stale control-plane file (>600s) must fail-safe to NOT suppressed
                    d._live_d1_probation_tripped = True
                    d._live_d1_probation_ts = now_ts - 700.0
                    self.assertFalse(d._is_d1_bridge_suppressed(now_ts))
            finally:
                _ex = getattr(d, "_state_io_executor", None)
                if _ex is not None:
                    _ex.shutdown(wait=False)

    def test_02_alpha124_cal1_zf_primary_tok_cap_respects_zero_budget(self) -> None:
        now_ts = 1_797_185_000.0
        d = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
        try:
            d._ws_reactive_bin_metas = [
                {"yes_token_id": "zf_y_1", "no_token_id": "zf_n_1", "fee_rate": 0.0, "end_ts": now_ts + 3600.0},
                {"yes_token_id": "zf_y_2", "no_token_id": "zf_n_2", "fee_rate": 0.0, "end_ts": now_ts + 7200.0},
            ]
            d.cal1_ladders = {
                "cal_1": SimpleNamespace(
                    rungs=[SimpleNamespace(yes_token="cal_y_1", no_token="cal_n_1", end_ts=now_ts + 3600.0)]
                )
            }
            snap_off = {
                "riskless_boxes": {
                    "alpha124_ws_watch_max_tokens": 450,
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
                return_value=snap_off,
            ):
                toks = d._desired_d1_ws_tokens(now_ts)
            for leaked in ("zf_y_1", "zf_n_1", "zf_y_2", "zf_n_2", "cal_y_1", "cal_n_1"):
                self.assertNotIn(leaked, toks)
        finally:
            _ex = getattr(d, "_state_io_executor", None)
            if _ex is not None:
                _ex.shutdown(wait=False)

    def test_03_alpha124_loop_cadence_and_fast_gun_d1_suppression_invariants(self) -> None:
        run_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon.run_forever)
        self.assertIn("self._poll_live_control_plane_status(time.time(), force=True)", run_src)
        self.assertIn("_d1_sup_end = self._is_d1_bridge_suppressed(now_end)", run_src)
        self.assertIn("if (not _d1_sup_end) and self.is_in_same_oracle_overlap_window(now_s)", run_src)
        self.assertIn("not _d1_sup_end", run_src)

        fg_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon._run_gatling_fast_gun_loop)
        self.assertIn("_d1_sup_fg = self._is_d1_bridge_suppressed(now_f)", fg_src)
        self.assertIn("if (not _d1_sup_fg) and _outer_busy and self.is_in_same_oracle_overlap_window(now_f)", fg_src)

    def test_04_harvester_d1_probation_drops_d1_ws_tokens_and_prewarm_only(self) -> None:
        now_ts = 1_797_185_000.0
        hv = lh_mod.PolymarketLiveHarvester.__new__(lh_mod.PolymarketLiveHarvester)
        hv.dry_run = False
        hv.active_positions = {"POS_1": {"token_id": "pos_tok_1"}}
        hv.pending_entry_intents = {}
        hv._d1_ws_pairs = {
            "BTC_15m_5m": {
                "expiry_ts": now_ts + 300.0,
                "tok_a": "d1_tok_a",
                "tok_b": "d1_tok_b",
                "opp_a": "d1_opp_a",
                "opp_b": "d1_opp_b",
            }
        }
        hv._recent_candidate_ws_tokens = {
            "d1_tok_a": now_ts + 300.0,
            "d1_tok_b": now_ts + 300.0,
            "keep_r0_tok": now_ts + 300.0,
        }
        hv._pos_market_ws = SimpleNamespace(num_shards=6, max_tokens=1500)
        hv._load_v8_lp2a_ws_candidate_tokens = lambda _t=None: []
        hv._load_r0_ws_top30_watchlist_tokens = lambda _t=None: ["c1_r0_tok"]

        snap = {
            "riskless_boxes": {
                "enable_internal_d1_ws_scanner": True,
                "enable_graduated_d1_box": True,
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
                "src.polymarket_research.riskless_protocol_v2_expansion.desired_market_ws_tokens_impl",
                return_value=["pos_tok_1", "d1_tok_a", "clinch_tok_1"],
            ),
        ):
            # Breaker tripped -> all D1 5m/15m tokens dropped, positions/clinch/R0 preserved
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.evaluate_d1_live_probation_breaker",
                return_value="D1_PROBATION_BREAKER_TRIPPED:POST_RESET_LOSS_COUNT:losses=1/1",
            ):
                self.assertTrue(hv._is_d1_probation_ws_suppressed(now_ts))
                toks_tripped = hv._desired_market_ws_tokens(now_ts)
            for dt in ("d1_tok_a", "d1_tok_b", "d1_opp_a", "d1_opp_b"):
                self.assertNotIn(dt, toks_tripped)
            self.assertNotIn("d1_tok_a", hv._recent_candidate_ws_tokens)
            for keep in ("pos_tok_1", "clinch_tok_1", "c1_r0_tok", "keep_r0_tok"):
                self.assertIn(keep, toks_tripped)

            # Breaker cleared -> D1 tokens re-armed automatically
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.evaluate_d1_live_probation_breaker",
                return_value=None,
            ):
                self.assertFalse(hv._is_d1_probation_ws_suppressed(now_ts))
                toks_clear = hv._desired_market_ws_tokens(now_ts)
            self.assertIn("d1_tok_a", toks_clear)
            self.assertIn("d1_tok_b", toks_clear)

        poll_src = inspect.getsource(lh_mod.PolymarketLiveHarvester._poll_d1_live_box_candidates_unlocked)
        self.assertIn("if self._is_d1_probation_ws_suppressed(now_ts):", poll_src)

    def test_05_pure_lf_ledger_parity_and_permission_gate(self) -> None:
        changed_rels = [
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl165_d1_probation_ws_and_cpu_gating.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in changed_rels:
            raw = (PROJECT_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        self.assertEqual(
            (PROJECT_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (PROJECT_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        ok, reasons = PermissionGate().inspect_candidate_diff(changed_files=changed_rels, diff_text="")
        self.assertTrue(ok, f"PermissionGate rejected PCL-165 diff: {reasons}")


if __name__ == "__main__":
    unittest.main()
