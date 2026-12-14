#!/usr/bin/env python3
"""
PCL-167 regression suite:
  1. SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION 4-location SLL repeg/stalk/hold parity
     (eliminates NFL/NBA Q1/1H stall at $0.9700 -> $0.9990 and 300s sibling cooldown
     without placing Pure-R0 SP4 into 3% R1 canary PRIORITY_R1_MKR_SLEEVES).
  2. Explicit live pause of D1_SAME_ORACLE_DOMINANCE_BOX / D1_QUIET_BOOK_BOX /
     D1_4H_DOMINANCE_BOX via paused_riskless_sleeves (while keeping enable_graduated_d1_box=true
     so Bucket-1 BOND1/MKR_LOCK1/SP4/SP2/C1/NR2 remain 100% live and unhalted),
     verified to trip both alpha124._is_d1_bridge_suppressed() and
     harvester._is_d1_probation_ws_suppressed() permanently.
  3. PermissionGate.inspect_config_envelope + inspect_candidate_diff == (True, []),
     pure LF, and byte-identical ledger mirror.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import types
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    PRIORITY_R1_MKR_SLEEVES,
    eval_sll_live_book_poll,
    is_sll_pre_expiry_exempt,
    prepare_sll_stalk_guard,
)


class TestPCL167Sp4RepegParityAndD1Pause(unittest.TestCase):
    def test_01_sp4_not_r1_canary_and_pre_expiry_exempt(self) -> None:
        # SP4 is a deterministic Pure-R0 clinched subperiod lock, NOT a 3% R1 canary
        self.assertNotIn("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", PRIORITY_R1_MKR_SLEEVES)
        self.assertTrue(is_sll_pre_expiry_exempt("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", 0.992))
        self.assertTrue(is_sll_pre_expiry_exempt("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", 0.998))
        self.assertFalse(is_sll_pre_expiry_exempt("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", 0.950))

    def test_02_sp4_natural_convergence_repeg_no_stalk_freeze_or_sibling_poison(self) -> None:
        # Replays the live 2026-12-13 18:51 UTC NFL Q1 7649610 convergence:
        # Posted at $0.9500 -> repegged to $0.9700 (repost_n_in=1) -> book jumps to $0.998/$0.999.
        # Previously prepare_sll_stalk_guard set stalk_repeg_cap=1 & 300s sibling cooldown!
        harv = types.SimpleNamespace(
            live_bankroll=112.0,
            active_positions={},
            pending_entry_intents={},
        )
        now_ts = time.time()
        cand = {
            "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "leg_a_market_id": "7649610",
            "event_id": "1477097",
            "event_group_key": "EVT:1477097",
            "expiry_ts": now_ts + 2400.0,
            "p_model": 0.9995,
            "min_maker_edge": 0.002,
            "leg_a_fee_rate": 0.0,
            "feesEnabled": False,
            "deterministic_clinch_verified": True,
        }
        buried_s = prepare_sll_stalk_guard(
            harv,
            "SP4_NFL_Q1_7649610",
            cand,
            repost_n_in=1,
            posted_elapsed_s=2.5,
            default_max_repegs=6,
            b1_buried_s=45.0,
            now_ts=now_ts,
            is_outbid_now=True,
            buried_since_mono=None,
        )
        self.assertFalse(cand.get("_fast_stalk_detected", False))
        self.assertGreaterEqual(int(cand.get("_max_outbid_repegs") or 0), 6)
        self.assertEqual(getattr(harv, "_sll_event_stalk_until", {}), {})
        self.assertGreaterEqual(buried_s, 45.0)

        # Now verify eval_sll_live_book_poll repegs cleanly from $0.9700 -> $0.9980/$0.9990
        bk_wc = {
            "minimum_tick_size": 0.001,
            "bids": [{"price": "0.997", "size": "50.0"}, {"price": "0.970", "size": "15.0"}],
            "asks": [{"price": "0.999", "size": "100.0"}],
        }
        bk_oc = {"bids": [{"price": "0.001", "size": "50.0"}], "asks": [{"price": "0.003", "size": "50.0"}]}
        act, rp_px, _, msg = eval_sll_live_book_poll(
            bk_oc,
            bk_wc,
            cand,
            posted_px=0.970,
            min_rb=0.900,
            max_rb=0.996,
            max_opp=0.050,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=1,
            b1_q_cap=750.0,
            b1_buried_s=buried_s,
            exp_ts=now_ts + 2400.0,
            buried_since_mono=None,
            collat_usd=112.0,
        )
        self.assertEqual(act, "REPEG", f"Expected REPEG, got {act} ({msg})")
        self.assertIsNotNone(rp_px)
        assert rp_px is not None
        self.assertAlmostEqual(rp_px, 0.998, places=4)

        # Even if >=2 real stalker strikes accumulate later, sibling cooldown is bounded 30s (not 300s)
        harv._sll_stalk_strikes = {"MKT:7649610": (2, now_ts - 10.0)}
        cand2 = dict(cand)
        prepare_sll_stalk_guard(
            harv,
            "SP4_NFL_Q1_7649610",
            cand2,
            repost_n_in=4,
            posted_elapsed_s=2.0,
            default_max_repegs=6,
            b1_buried_s=45.0,
            now_ts=now_ts,
            is_outbid_now=True,
            buried_since_mono=None,
        )
        self.assertTrue(cand2.get("_fast_stalk_detected"))
        self.assertEqual(int(cand2.get("_max_outbid_repegs") or 0), 2)
        self.assertLessEqual(harv._sll_event_stalk_until["EVT:1477097"] - now_ts, 35.0)
        self.assertGreaterEqual(float(cand2.get("_stalk_price_cap") or 0.0), 0.998)

    def test_03_sp4_ample_0998_queue_hold_parity(self) -> None:
        now_ts = time.time()
        cand = {
            "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "leg_a_market_id": "7649610",
            "p_model": 0.9995,
            "min_maker_edge": 0.002,
            "_ample_idle_cash_hold": True,
            "_max_outbid_repegs": 1,
        }
        bk_wc = {
            "minimum_tick_size": 0.001,
            "bids": [{"price": "0.999", "size": "1200.0"}, {"price": "0.998", "size": "50.0"}],
            "asks": [],
        }
        bk_oc = {"bids": [], "asks": [{"price": "0.001", "size": "100.0"}]}
        now_m = time.monotonic()
        # Outbid for 60s (< 300s ample hold, < 5000 sh mega-wall) -> must STAY OK, not prematurely BURIED!
        act, _, _, msg = eval_sll_live_book_poll(
            bk_oc,
            bk_wc,
            cand,
            posted_px=0.998,
            min_rb=0.900,
            max_rb=0.998,
            max_opp=0.050,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=1,
            b1_q_cap=750.0,
            b1_buried_s=45.0,
            exp_ts=now_ts + 7200.0,
            buried_since_mono=now_m - 60.0,
            collat_usd=112.0,
        )
        self.assertEqual(act, "OK", f"Expected 300s ample 0.998 hold on SP4, got {act} ({msg})")

    def test_04_live_config_pauses_d1_only_keeps_bucket1_active_and_suppresses_ws(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok_env, vio_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-167 config: {vio_env}")
        self.assertEqual(vio_env, [])

        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        # Master R0 engine switch stays True so BOND1/MKR_LOCK1/SP4/SP2/C1/NR2 stay 100% live!
        self.assertTrue(rb["enable_graduated_d1_box"])
        self.assertTrue(rb["enable_single_leg_maker_bond1"])
        paused = {str(x).strip().upper() for x in rb["paused_riskless_sleeves"]}
        for d1_sl in ("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX"):
            self.assertIn(d1_sl, paused)
        for active_b1 in (
            "BOND1_UMA_RESOLUTION_CARRY",
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "SP2_NBA_ENDGAME_LOCK",
            "C1_BINARY_COMPLETE_SET",
            "NR2_CONVERT_NO_SUBSET_ARB",
        ):
            self.assertNotIn(active_b1, paused)

        # Both alpha124 and harvester immediately suppress all D1 WS tokens & scanners under live config
        fake_daemon = types.SimpleNamespace(riskless_bridge_only=True, single_scan=False)
        fake_harv = types.SimpleNamespace()
        with patch.object(GLOBAL_GOVERNANCE_MANAGER, "_snapshot", merged):
            self.assertTrue(Alpha124ShadowDaemon._is_d1_bridge_suppressed(fake_daemon, time.time()))
            self.assertTrue(PolymarketLiveHarvester._is_d1_probation_ws_suppressed(fake_harv, time.time()))

    def test_05_pure_lf_ledger_parity_and_permission_gate(self) -> None:
        files = [
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl167_sp4_repeg_parity_and_d1_pause.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in files:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        ok_diff, vio_diff = PermissionGate().inspect_candidate_diff(files, "")
        self.assertTrue(ok_diff, f"PermissionGate diff violations: {vio_diff}")
        self.assertEqual(vio_diff, [])


if __name__ == "__main__":
    unittest.main()
