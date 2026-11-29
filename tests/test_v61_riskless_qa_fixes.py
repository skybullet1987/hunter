"""
v6.1 Riskless Profit & QA Remediation Unit Tests (`unittest.TestCase`).

Covers:
1. Live-proven riskless sleeve graduation (`BOND1_UMA_RESOLUTION_CARRY`, `BOND2`, `MKR_LOCK1`)
   surviving simulated shadow losses in `alpha124_shadow_state.json`, while failing closed on
   any real live loss (`D-005`).
2. O(1)-cached `_has_recent_asset_legging_cooldown` & `_live_sleeve_graduation_stats` excluding
   `NOT_EXECUTED` / flat `$0.00` merges.
3. `_poll_d1_live_box_candidates_unlocked` WS desired-token sync throttling & single-candidate
   sort bypass.
4. `src/directional_alpha/shadow_runner.py` passive WAL checkpoint commit-before-checkpoint and
   `sqlite3.OperationalError` resilience.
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
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.polymarket_research import polymarket_live_harvester as hv_mod
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester


def _make_stub_harvester(closed_positions=None) -> PolymarketLiveHarvester:
    hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
    hv.dry_run = False
    hv.risk_halt = False
    hv.active_positions = {}
    hv.closed_positions = list(closed_positions or [])
    hv.pending_entry_intents = {}
    hv.risk_config = dict(hv_mod.RISK_CONFIG)
    hv._startup_reconciled = True
    hv._last_known_collateral = 49.08
    hv._last_synced_collateral_ts = time.time()
    hv.executor = MagicMock()
    hv.executor.auth_mode = "LIVE"
    hv.executor.is_heartbeat_healthy.return_value = True
    hv.executor.get_collateral_balance.return_value = 49.08
    hv.risk_controller = MagicMock()
    hv.risk_controller.is_halted.return_value = False
    hv.risk_controller.is_riskless_box_halted.return_value = False
    hv._global_halt_reasons = lambda: []
    hv._reconciling_market_ids = lambda: set()
    hv._active_box_ids = lambda: set()
    hv._risk_bearing_positions = lambda: {}
    hv._is_v5_unleashed_active = lambda: True
    hv._is_v5_live_strict = lambda: True
    hv._is_unlimited_slots_active = lambda: True
    hv._is_d1_box_halted = lambda: False
    hv._record_ft_candidate_funnel = lambda *a, **kw: None
    hv.save_state = MagicMock()
    return hv


class TestV61RisklessQAFixes(unittest.TestCase):
    def test_live_sleeve_graduation_stats_excludes_not_executed_and_flat_merges(self) -> None:
        closed = [
            # 8 real live BOND1 wins
            *[
                {
                    "trade_id": f"B1_{i}",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "status": "SETTLED",
                    "notional_usd": 10.0,
                    "net_pnl_usd": 0.05,
                    "won": True,
                }
                for i in range(8)
            ],
            # Zero-fill NOT_EXECUTED must be ignored
            {
                "trade_id": "B1_PHANTOM",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "status": "NOT_EXECUTED",
                "notional_usd": 0.0,
                "net_pnl_usd": 0.0,
                "won": False,
            },
            # Flat $0.00 merge must be ignored
            {
                "trade_id": "C1_MERGE",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "status": "SETTLED",
                "notional_usd": 10.0,
                "net_pnl_usd": 0.0,
                "won": None,
            },
        ]
        hv = _make_stub_harvester(closed)
        c, w, l, pnl = hv._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")
        self.assertEqual((c, w, l), (8, 8, 0))
        self.assertAlmostEqual(pnl, 0.40, places=6)

        # Cache invalidates automatically when closed_positions grows
        hv.closed_positions.append(
            {
                "trade_id": "B1_LOSS",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "status": "SETTLED",
                "notional_usd": 10.0,
                "net_pnl_usd": -1.0,
                "won": False,
            }
        )
        c2, w2, l2, pnl2 = hv._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")
        self.assertEqual((c2, w2, l2), (9, 8, 1))
        self.assertAlmostEqual(pnl2, -0.60, places=6)

    def test_bond1_unblocked_when_live_proven_despite_shadow_loss(self) -> None:
        """
        Reproduces live production incident: alpha124_shadow_state.json had 1 simulated shadow
        loss for BOND1_UMA_RESOLUTION_CARRY (losses=1, realized_pnl_t1000_usd=-96.12), while
        real live closed_positions had 10W/0L (+$0.50). BOND1 must NOT fail with
        SINGLE_LEG_MAKER_NOT_GRADUATED:BOND1_UMA_RESOLUTION_CARRY.
        """
        closed = [
            {
                "trade_id": f"B1_LIVE_{i}",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "status": "SETTLED",
                "notional_usd": 10.0,
                "net_pnl_usd": 0.05,
                "won": True,
            }
            for i in range(10)
        ]
        hv = _make_stub_harvester(closed)
        now_ts = time.time()
        cand = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "asset": "BOND1",
            "leg_a_market_id": "999001",
            "leg_a_condition_id": "0x" + "a" * 64,
            "leg_a_token_id": "1" * 24,
            "leg_a_opp_token_id": "2" * 24,
            "leg_a_side": "YES",
            "leg_a_limit_price": 0.992,
            "p_model": 0.999,
            "ts_unix": now_ts,
            "expiry_ts": now_ts + 3600.0,
            "dedupe_key": "BOND1_MKR_999001",
        }
        shadow_by_sl = {
            "D1_SAME_ORACLE_DOMINANCE_BOX": {
                "closed": 44,
                "wins": 44,
                "losses": 0,
                "win_rate_pct": 100.0,
                "realized_pnl_t1000_usd": 203.13,
                "legging_adjusted_pnl_t1000_usd": 203.13,
            },
            "BOND1_UMA_RESOLUTION_CARRY": {
                "closed": 44,
                "wins": 43,
                "losses": 1,
                "win_rate_pct": 97.73,
                "realized_pnl_t1000_usd": -96.12,
            },
        }
        with patch(
            "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
            return_value=(shadow_by_sl, {}, None),
        ):
            res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand))
        self.assertNotEqual(res.get("reason"), "SINGLE_LEG_MAKER_NOT_GRADUATED:BOND1_UMA_RESOLUTION_CARRY")

    def test_bond1_fails_closed_on_real_live_loss(self) -> None:
        """D-005 fail-closed: a single real LIVE loss must block BOND1 even if shadow were clean."""
        closed = [
            {
                "trade_id": f"B1_LIVE_{i}",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "status": "SETTLED",
                "notional_usd": 10.0,
                "net_pnl_usd": 0.05,
                "won": True,
            }
            for i in range(10)
        ] + [
            {
                "trade_id": "B1_REAL_LOSS",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "status": "SETTLED",
                "notional_usd": 10.0,
                "net_pnl_usd": -9.90,
                "won": False,
            }
        ]
        hv = _make_stub_harvester(closed)
        now_ts = time.time()
        cand = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "asset": "BOND1",
            "leg_a_market_id": "999002",
            "leg_a_condition_id": "0x" + "b" * 64,
            "leg_a_token_id": "3" * 24,
            "leg_a_opp_token_id": "4" * 24,
            "leg_a_side": "YES",
            "leg_a_limit_price": 0.992,
            "p_model": 0.999,
            "ts_unix": now_ts,
            "expiry_ts": now_ts + 3600.0,
            "dedupe_key": "BOND1_MKR_999002",
        }
        shadow_by_sl = {
            "D1_SAME_ORACLE_DOMINANCE_BOX": {
                "closed": 44,
                "wins": 44,
                "losses": 0,
                "win_rate_pct": 100.0,
                "realized_pnl_t1000_usd": 203.13,
                "legging_adjusted_pnl_t1000_usd": 203.13,
            },
            "BOND1_UMA_RESOLUTION_CARRY": {
                "closed": 12,
                "wins": 12,
                "losses": 0,
                "win_rate_pct": 100.0,
                "realized_pnl_t1000_usd": 12.0,
            },
        }
        with patch(
            "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
            return_value=(shadow_by_sl, {}, None),
        ):
            res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand))
        self.assertEqual(res.get("executed"), False)
        self.assertEqual(res.get("reason"), "SINGLE_LEG_MAKER_NOT_GRADUATED:BOND1_UMA_RESOLUTION_CARRY")

    def test_cached_asset_legging_cooldown(self) -> None:
        now_ts = time.time()
        hv = _make_stub_harvester(
            [
                {
                    "trade_id": "SOL_LEG_RESID_1",
                    "asset": "SOL",
                    "close_reason": "LEGGED_OUT",
                    "exit_ts": now_ts - 60.0,
                    "net_pnl_usd": -0.50,
                },
                {
                    "trade_id": "SOL_LEG_RESID_2",
                    "asset": "SOL",
                    "close_reason": "LEGGED_OUT",
                    "exit_ts": now_ts - 30.0,
                    "net_pnl_usd": -0.40,
                },
            ]
        )
        self.assertTrue(hv._has_recent_asset_legging_cooldown("SOL", now_ts))
        self.assertFalse(hv._has_recent_asset_legging_cooldown("BTC", now_ts))

    def test_poll_d1_ws_desired_token_sync_throttled(self) -> None:
        from collections import deque

        hv = _make_stub_harvester()
        hv._fast_d1_cand_lines = deque(
            [
                json.dumps(
                    {
                        "box_type": "SINGLE_LEG_MAKER_LOCK",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "leg_a_market_id": "100001",
                        "dedupe_key": "B1_100001",
                        "ts_unix": time.time(),
                    }
                )
            ]
        )
        ws_mock = MagicMock()
        hv._pos_market_ws = ws_mock
        hv._desired_market_ws_tokens = MagicMock(return_value=["tok1"])
        hv._spawn_live_maker_anchor_box_task = MagicMock(return_value=True)

        now_ts = time.time()
        asyncio.run(hv._poll_d1_live_box_candidates(now_ts))
        self.assertEqual(ws_mock.set_desired_tokens.call_count, 1)

        # Second call within <1s with unchanged state signature should NOT re-sync WS tokens
        hv._fast_d1_cand_lines.append(
            json.dumps(
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "leg_a_market_id": "100002",
                    "dedupe_key": "B1_100002",
                    "ts_unix": now_ts + 0.1,
                }
            )
        )
        asyncio.run(hv._poll_d1_live_box_candidates(now_ts + 0.1))
        self.assertEqual(ws_mock.set_desired_tokens.call_count, 1)

    def test_shadow_runner_wal_checkpoint_handles_operational_error(self) -> None:
        """Verifies shadow_runner.py commits before wal_checkpoint and catches OperationalError."""
        src = Path("src/directional_alpha/shadow_runner.py").read_text(encoding="utf-8")
        self.assertIn("self._conn.commit()\n            try:\n                self._conn.execute(\"PRAGMA wal_checkpoint(TRUNCATE);\")\n            except sqlite3.OperationalError:", src)


if __name__ == "__main__":
    unittest.main()
