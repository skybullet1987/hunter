"""PCL-049 regression tests:
1. Ring-buffer 500-item cache invalidation in `_live_sleeve_graduation_stats` and `_has_recent_asset_legging_cooldown`.
2. Permanent-through-expiry post-leg-out pair ban (`record_d1_legged_out_pair_ban` / `is_d1_dedupe_blocked` / `clear_d1_dedupe_on_close`).
3. Live-bid-aware Stage 2 inline unwind floor in `_unwind_atomic_box_leg_sync`.
4. Live pause of non-atomic crypto D1 dominance sleeves + Zero-Trust `PermissionGate` compliance.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    clear_d1_dedupe_on_close,
    eval_ws_d1_dominance_pairs_impl,
    is_d1_dedupe_blocked,
    record_d1_legged_out_pair_ban,
)


class TestPCL049D1PauseRingCacheAndLegoutBan(unittest.TestCase):
    def test_ring_buffer_500_cap_invalidates_graduation_and_legging_caches(self) -> None:
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            base_ts = 1796940000.0
            hv.closed_positions = [
                {
                    "trade_id": f"BOND1_FILL_{i}",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset": "SPORTS",
                    "entry_ts": base_ts - 1000.0 + i,
                    "exit_ts": base_ts - 900.0 + i,
                    "notional_usd": 10.0,
                    "net_pnl_usd": 0.05,
                    "won": True,
                    "status": "SETTLED",
                }
                for i in range(500)
            ]
            # Warm both caches at exact 500-item ring-buffer cap
            self.assertEqual(
                hv._live_sleeve_graduation_stats("D1_SAME_ORACLE_DOMINANCE_BOX", asset="ETH"),
                (0, 0, 0, 0.0),
            )
            self.assertFalse(hv._has_recent_asset_legging_cooldown("ETH", base_ts))

            # Evict oldest and append Attempt #1 ETH leg-out loss (length stays 500!)
            hv.closed_positions.pop(0)
            hv.closed_positions.append(
                {
                    "trade_id": "D1_WS_ETH_1796940300_14018_LEG_RESID",
                    "box_id": "D1_WS_ETH_1796940300_14018",
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "box_type": "DOMINANCE",
                    "asset": "ETH",
                    "entry_ts": base_ts + 40.0,
                    "exit_ts": base_ts + 43.7,
                    "notional_usd": 3.40,
                    "net_pnl_usd": -0.50,
                    "won": False,
                    "is_legged_out_residual": True,
                    "close_reason": "D1_LEGGED_OUT_RESIDUAL_UNWIND",
                    "status": "SETTLED",
                }
            )
            self.assertEqual(len(hv.closed_positions), 500)
            # Must immediately invalidate despite identical len == 500
            self.assertEqual(
                hv._live_sleeve_graduation_stats("D1_SAME_ORACLE_DOMINANCE_BOX", asset="ETH"),
                (1, 0, 1, -0.5),
            )

            # Second ETH leg-out at identical len == 500 and identical 60s bucket must trip cooldown immediately
            hv.closed_positions.pop(0)
            hv.closed_positions.append(
                {
                    "trade_id": "D1_WS_ETH_1796940300_14018_LEG_RESID_1796940060",
                    "box_id": "D1_WS_ETH_1796940300_14018",
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "box_type": "DOMINANCE",
                    "asset": "ETH",
                    "entry_ts": base_ts + 60.6,
                    "exit_ts": base_ts + 64.4,
                    "notional_usd": 7.37,
                    "net_pnl_usd": -1.09,
                    "won": False,
                    "is_legged_out_residual": True,
                    "close_reason": "D1_LEGGED_OUT_RESIDUAL_UNWIND",
                    "status": "SETTLED",
                }
            )
            self.assertEqual(len(hv.closed_positions), 500)
            self.assertTrue(hv._has_recent_asset_legging_cooldown("ETH", base_ts + 5.0))

    def test_legged_out_pair_ban_blocks_reentry_past_15s_and_close_clear(self) -> None:
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            now_ts = 1796241340.0
            exp_ts = 1796241600.0
            dedupe_k = "D1_ETH_7513772_7514018"
            pair_k = "ETH_7513772_7514018"

            hv._record_seen_d1_box_key(dedupe_k)
            record_d1_legged_out_pair_ban(
                hv, dedupe_k, pair_k, ["7513772", "7514018"], now_ts, expiry_ts=exp_ts
            )

            # Closing the legged-out residual MUST NOT clear dedupe keys
            cleared = clear_d1_dedupe_on_close(
                hv,
                {
                    "trade_id": "D1_WS_ETH_1796241600_14018_LEG_RESID",
                    "dedupe_key": dedupe_k,
                    "pair_dedupe_key": pair_k,
                    "is_legged_out_residual": True,
                    "close_reason": "D1_LEGGED_OUT_RESIDUAL_UNWIND",
                },
            )
            self.assertEqual(cleared, [])

            # 20 seconds later (past old 15s cooldown!), same pair MUST still be blocked by dedupe_k, pair_k, or market pair
            self.assertTrue(is_d1_dedupe_blocked(hv, dedupe_k, pair_k, ["7513772", "7514018"], now_ts + 20.0))
            self.assertTrue(is_d1_dedupe_blocked(hv, "OTHER_KEY", "", ["7514018", "7513772"], now_ts + 20.0))
            # After ban expiry (> 1800s), ban expires cleanly
            self.assertFalse(is_d1_dedupe_blocked(hv, "OTHER_KEY", "", ["7514018", "7513772"], now_ts + 1860.0))

    def test_stage2_inline_unwind_crosses_live_best_bid_below_static_85pct(self) -> None:
        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.dry_run = False
        ex.auth_mode = "LIVE"
        ex.risk_config = {"d1_max_giveback_frac": 0.25}
        ex.get_unreserved_conditional_balance = lambda tok: 11.33
        # Simulate ETH 5m DOWN bid collapsing from 0.30 -> 0.25 (below 0.30 * 0.85 = 0.26)
        ex.get_market_book = lambda tok: {"bids": [{"price": "0.25", "size": "50.0"}], "asks": [{"price": "0.27", "size": "50.0"}]}
        seen_prices = []

        def _fake_unwind(tok, size, side="SELL", min_price=0.01, neg_risk=None):
            seen_prices.append(round(float(min_price), 4))
            if len(seen_prices) == 1:
                return {"success": False, "matched_size": 0.0, "outcome_unknown": False, "error": "no orders found to match with FAK order"}
            return {"success": True, "matched_size": float(size), "taking_amount": float(size) * 0.25, "fee_usd": 0.02, "outcome_unknown": False}

        ex.execute_unwind_order = _fake_unwind
        ctx = {"pre_bal_map": {}, "worst_box_cost_net": 0.96}
        uw_res, resid = ex._unwind_atomic_box_leg_sync(ctx, "tok_eth_dn", "DOWN", 11.33, 0.30, False, "oid1", {})
        self.assertTrue(uw_res["success"])
        self.assertEqual(resid["residual_shares"], 0.0)
        # Stage 1 static 0.29, Stage 2 live-bid-aware 0.23 (<= 0.25 best_bid, beating old static 0.26 that bounced 400!)
        self.assertEqual(seen_prices, [0.29, 0.23])

    def test_d1_sleeves_paused_in_config_and_passes_permission_gate(self) -> None:
        cfg_path = Path("config/polymarket_strategy_and_risk.json")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        paused = set(cfg["riskless_boxes"]["paused_riskless_sleeves"])
        for sl in ("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX"):
            self.assertNotIn(sl, paused)
        self.assertTrue(bool(cfg["riskless_boxes"]["d1_reject_sequential_fok_live"]))
        self.assertAlmostEqual(float(cfg["riskless_boxes"]["d1_min_depth_mult_gate"]), 2.25, places=4)

        # Native WS D1 scanner returns [] cleanly without logging probation spam when D1 is paused
        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv._d1_ws_pair_by_tok = {"tok_a": {"pair1": {"pair_key": "pair1"}}}
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        with mock.patch.object(
            type(GLOBAL_GOVERNANCE_MANAGER),
            "snapshot",
            new_callable=mock.PropertyMock,
            return_value={
                "riskless_boxes": {
                    "enable_internal_d1_ws_scanner": True,
                    "paused_riskless_sleeves": [
                        "D1_SAME_ORACLE_DOMINANCE_BOX",
                        "D1_QUIET_BOOK_BOX",
                        "D1_4H_DOMINANCE_BOX",
                    ],
                }
            },
        ):
            self.assertEqual(eval_ws_d1_dominance_pairs_impl(hv, "tok_a"), [])

        # Zero-Trust PermissionGate accepts M1 D1 unblock + depth/sequential-FOK hardening
        pg = PermissionGate()
        ok_env, vio_env = pg.inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected M1 D1 unblock: {vio_env}")
        self.assertEqual(vio_env, [])
        ok_diff, vio_diff = pg.inspect_candidate_diff(
            [
                "config/polymarket_strategy_and_risk.json",
                "src/polymarket_research/polymarket_live_harvester.py",
                "src/polymarket_research/riskless_protocol_v2_expansion.py",
                "src/polymarket_research/polymarket_live_executor.py",
                "tests/test_pcl049_d1_pause_ring_cache_and_legout_ban.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok_diff, f"PermissionGate rejected candidate diff: {vio_diff}")
        self.assertEqual(vio_diff, [])


if __name__ == "__main__":
    unittest.main()
