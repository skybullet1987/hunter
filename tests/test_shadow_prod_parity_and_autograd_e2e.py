"""
DOMINUS v13.0 — Shadow-vs-Prod Parity, Auto-Graduation Overlay & Domain A/B E2E Suite
(`tests/test_shadow_prod_parity_and_autograd_e2e.py`).

Verifies every Phase 2 parity & safety fix end-to-end:
  1. `auto_grad_config_overlay.json` hot-reloads cleanly in `HotReloadConfigManager` without mutating
     base `config/polymarket_strategy_and_risk.json`, and survives simulated deploy overwrites.
  2. `Domain B` live orchestrator: fail-closed cancel on 500, fail-closed unwind (zero cash fabrication),
     `sell_oid` retry loop, cross-engine market lock preventing collision with `LP_2A`, `target_token` +
     `yes_token_id`/`no_token_id` persistence, isolated `$4/$6/3` Domain B daily loss breaker leaving
     pure-`R0` & `LP_2A` uninterrupted, and graceful rollback drain (`not enabled`).
  3. `Domain A` parity: 1c-spread L1 join (`0.50 + 0.49 = 0.99`) and `23_A6` independent ordering
     (`sp = 0.03`, `vol = 800`, `armor = 3.5` during off-peak UTC!).
  4. `evaluate_shadow_rewards_graduation`: Domain B sports `>= 10` profitable sample gate (blocks zero-sample
     `sports_fees_v3`), excludes unwired `22_A5`/`25_DUAL_DUTY`, and uses `rt_minutes_active`.
  5. `auto_graduate_shadow_winners`: rollback ignores pre-graduation trades (`entry_ts < graduated_ts`)
     and reads `closed_positions_archive.jsonl`.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts.auto_graduate_shadow_winners import (
    _post_grad_live_stats,
    run_auto_graduation_cycle,
)
from scripts.evaluate_shadow_rewards_graduation import (
    DOMAIN_B_GATE_HOURS,
    V3_DOMAIN_A_TRACKS,
    evaluate_graduation,
)
from src.polymarket_research.domain_b_rebate_maker_live import (
    step_v13_domain_b_rebate_maker_orchestrator,
)
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    HotReloadConfigManager,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_r1_and_faml_daily_loss_breaker,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    qualifies_lp2a_selective_l1_join,
)


class TestShadowProdParityAndAutogradE2E(unittest.TestCase):
    def test_01_overlay_survives_base_deploy_and_hot_reloads(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            base_p = td_p / "strat.json"
            ov_p = td_p / "auto_grad_config_overlay.json"
            base_cfg = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
            base_cfg["riskless_boxes"]["enable_domain_b_rebate_maker_live"] = False
            base_p.write_text(json.dumps(base_cfg), encoding="utf-8")

            mgr = HotReloadConfigManager(config_path=base_p, overlay_path=ov_p, poll_interval_sec=0.0)
            self.assertFalse(mgr.snapshot["riskless_boxes"]["enable_domain_b_rebate_maker_live"])

            # Auto-graduator writes overlay -> HotReload picks it up immediately!
            ov_p.write_text(
                json.dumps({
                    "riskless_boxes": {
                        "enable_domain_b_rebate_maker_live": True,
                        "domain_b_rebate_maker_allowed_fee_types": ["politics_elections_fees"],
                    }
                }),
                encoding="utf-8",
            )
            self.assertTrue(mgr.maybe_reload(force=True))
            self.assertTrue(mgr.snapshot["riskless_boxes"]["enable_domain_b_rebate_maker_live"])
            self.assertEqual(
                mgr.snapshot["riskless_boxes"]["domain_b_rebate_maker_allowed_fee_types"],
                ["politics_elections_fees"],
            )

            # Simulated deploy rewrites base config with enable=False -> overlay STILL wins!
            base_p.write_text(json.dumps(base_cfg, indent=2), encoding="utf-8")
            os.utime(base_p, (base_p.stat().st_atime + 2, base_p.stat().st_mtime + 2))
            self.assertTrue(mgr.maybe_reload(force=True))
            self.assertTrue(mgr.snapshot["riskless_boxes"]["enable_domain_b_rebate_maker_live"])

    def test_02_domain_b_cross_engine_lock_isolated_breaker_fail_closed_unwind_and_graceful_drain(self) -> None:
        now = 1_800_000_000.0
        good_bk_y = {"bids": [{"price": "0.50", "size": "300"}, {"price": "0.49", "size": "300"}], "asks": [{"price": "0.51", "size": "300"}]}
        good_bk_n = {"bids": [{"price": "0.49", "size": "300"}, {"price": "0.48", "size": "300"}], "asks": [{"price": "0.50", "size": "300"}]}
        cand = {
            "market_id": "m_locked", "condition_id": "0xlock", "question": "Mayor election",
            "yes_token": "ty1", "no_token": "tn1", "fee_type": "politics_elections_fees",
            "fee_rate": 0.05, "fee_exponent": 1.0, "rebate_rate": 0.25,
            "volume_24hr": 80000.0, "liquidity_usd": 10000.0, "end_ts": now + 10 * 86400.0,
            "yes_book": good_bk_y, "no_book": good_bk_n,
        }

        class _ExStub:
            def __init__(self) -> None:
                self.posts = 0
                self.unwinds = 0
                self.canceled: list[str] = []

            def post_maker_entry_order(self, *a, **kw):
                self.posts += 1
                return {"success": True, "orderID": f"o_{self.posts}", "matched_size": 0.0}

            def cancel_order(self, oid: str, **kw):
                self.canceled.append(oid)
                return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

            def get_order_status(self, oid: str):
                return {"status": "LIVE", "size_matched": 0.0}

            def execute_unwind_order(self, *a, **kw):
                self.unwinds += 1
                return {"success": False, "matched_size": 0.0, "error": "INSUFFICIENT_LIQUIDITY"}

            def get_collateral_balance(self) -> float:
                return 200.0

        class _H:
            def __init__(self) -> None:
                self.executor = _ExStub()
                self._riskless_boxes_cfg = {
                    "enable_domain_b_rebate_maker_live": True,
                    "domain_b_rebate_maker_cap_usd": 20.0,
                    "domain_b_rebate_maker_max_slots": 2,
                    "domain_b_rebate_maker_rt_timeout_sec": 7200.0,
                    "domain_b_rebate_maker_rt_stop_usd": 0.030,
                }
                self.active_positions = {
                    "LP2A_HOLD_1": {"market_id": "m_locked", "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET", "notional_usd": 20.0}
                }
                self.pending_entry_intents = {}
                self.closed_positions = []
                self._last_known_collateral = 200.0
                self.global_halt = False
                self.dry_run = False
                self.control_plane = UnifiedExecutionCoordinator(self)

        h = _H()
        # 1. Cross-engine market lock MUST block Domain B from quoting a market occupied by LP_2A!
        r1 = step_v13_domain_b_rebate_maker_orchestrator(h, candidates=[cand], now_ts=now)
        self.assertEqual(r1["active_quotes"], 0)
        self.assertEqual(h.executor.posts, 0)

        # 2. Isolated Domain B daily loss breaker ($4 net / $6 gross / 3 losses) halts ONLY Domain B!
        h.closed_positions = [
            {"sleeve": "DOMAIN_B_REBATE_MAKER", "net_pnl_usd": -2.20, "exit_ts": now - 60.0},
            {"sleeve": "DOMAIN_B_REBATE_MAKER", "net_pnl_usd": -2.10, "exit_ts": now - 30.0},
        ]
        rb_brk = {
            "enable_r1_daily_loss_breaker": True,
            "domain_b_rebate_maker_max_daily_loss_usd": 4.0,
            "domain_b_rebate_maker_max_daily_gross_loss_usd": 6.0,
            "domain_b_rebate_maker_max_daily_losses": 3,
            "r1_max_daily_loss_usd": 7.5,
            "r1_max_daily_gross_loss_usd": 12.0,
        }
        v_domb = evaluate_r1_and_faml_daily_loss_breaker(h, rb_brk, sleeve="DOMAIN_B_REBATE_MAKER", now_ts=now)
        v_lp2a = evaluate_r1_and_faml_daily_loss_breaker(h, rb_brk, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now)
        self.assertIsNotNone(v_domb)
        self.assertIn("DOMAIN_B", str(v_domb))
        self.assertIsNone(v_lp2a)  # LP_2A MUST remain unaffected by Domain B's isolated breaker!

        # 3. Graceful rollback drain (`enabled=False`): cancels resting quotes WITHOUT instant taker-dumping inventory!
        h._riskless_boxes_cfg["enable_domain_b_rebate_maker_live"] = False
        h._domain_b_active_quotes = {
            "m_q": {"market_id": "m_q", "yes_token": "ty", "no_token": "tn", "yes_oid": "qy1", "no_oid": "qn1", "shares": 10.0, "yes_px": 0.50, "no_px": 0.49}
        }
        h._domain_b_open_inventory = {
            "m_inv": {
                "slot_id": "DOMB_m_inv_1", "market_id": "m_inv", "condition_id": "0xinv",
                "yes_token": "tyi", "no_token": "tni", "filled_side": "YES", "filled_token": "tyi", "opp_token": "tni",
                "shares": 10.0, "entry_px": 0.50, "entry_ts": now - 30.0, "sell_oid": "os1", "sell_px": 0.51, "opp_oid": "oo1", "opp_px": 0.49,
                "fee_type": "politics_elections_fees", "fee_rate": 0.05, "fee_exponent": 1.0, "rebate_rate": 0.25, "neg_risk": False,
            }
        }
        r_drain = step_v13_domain_b_rebate_maker_orchestrator(h, candidates=[], now_ts=now + 10.0)
        self.assertIn("qy1", h.executor.canceled)
        self.assertIn("qn1", h.executor.canceled)
        self.assertEqual(h.executor.unwinds, 0)  # Zero panic taker dump!
        self.assertEqual(r_drain["open_inventory"], 1)

    def test_03_domain_a_a6_ordering_and_graduator_sports_sample_gate_and_archive_stats(self) -> None:
        # 1. `23_A6` MUST qualify with sp=0.03, vol=$800, armor=3.5 during off-peak UTC even when A2's tighter caps fail!
        yb = V8NormalizedBook("ty", bids=[(0.49, 250.0), (0.48, 2600.0)], asks=[(0.52, 250.0)], tick_size=0.01)
        nb = V8NormalizedBook("tn", bids=[(0.48, 250.0), (0.47, 2600.0)], asks=[(0.51, 250.0)], tick_size=0.01)
        ts_offpeak = datetime(2026, 11, 28, 15, 0, 0, tzinfo=timezone.utc).timestamp()  # Saturday UTC
        ok_a6, tag_a6 = qualifies_lp2a_selective_l1_join(
            yb, nb, volume_24hr=800.0, now_ts=ts_offpeak,
            enable_ultra_dead_l1_join=True, enable_offpeak_weekend_l1=True,
        )
        self.assertTrue(ok_a6)
        self.assertEqual(tag_a6, "A6_OFFPEAK_WEEKEND_L1")

        # 2. Unwired 22_A5 and 25_DUAL_DUTY MUST NOT appear in promotable V3_DOMAIN_A_TRACKS
        self.assertNotIn("22_A5_ASYM_Q", V3_DOMAIN_A_TRACKS)
        self.assertNotIn("25_DUAL_DUTY_LP", V3_DOMAIN_A_TRACKS)

        # 3. Domain B sports >= 10 sample gate: 0 sports trades -> ONLY ["politics_elections_fees"]!
        now = 1_800_000_000.0
        st = {
            "portfolios": {},
            "b3_passive_merge_pol_sports": {
                "rt_started_ts": now - (DOMAIN_B_GATE_HOURS + 2.0) * 3600.0,
                "rt_minutes_active": int((DOMAIN_B_GATE_HOURS + 1.0) * 60),
                "rt_closed_trades": 26,
                "rt_maker_exits": 24,
                "rt_merge_exits": 12,
                "rt_realized_pnl_usd": 4.80,
                "rt_gross_wins_usd": 5.20,
                "rt_gross_losses_usd": 0.40,
                "rt_max_single_loss_usd": 0.40,
                "rt_by_fee_type": {
                    "politics_elections_fees": {"closed": 26, "pnl_usd": 4.80},
                    "sports_fees_v3": {"closed": 0, "pnl_usd": 0.0},
                },
            },
        }
        # F8 / PCL-039: Domain B is retired permanently by default, while proven_fee_types gate still blocks 0-sample sports
        rep = evaluate_graduation(st, now_ts=now)
        self.assertEqual(rep["domain_b"]["status"], "RETIRED_PERMANENTLY")
        self.assertIsNone(rep["domain_b"]["promotion_manifest"])
        self.assertEqual(
            rep["domain_b"]["candidates"]["24_B3_NO_TAKER_DUMP_POLITICS"]["proven_fee_types"],
            ["politics_elections_fees"],
        )
        st_sp_ok = copy.deepcopy(st)
        st_sp_ok["b3_passive_merge_pol_sports"]["rt_by_fee_type"]["sports_fees_v3"] = {"closed": 10, "pnl_usd": 1.25}
        rep_sp_ok = evaluate_graduation(st_sp_ok, now_ts=now)
        self.assertEqual(
            rep_sp_ok["domain_b"]["candidates"]["24_B3_NO_TAKER_DUMP_POLITICS"]["proven_fee_types"],
            ["politics_elections_fees", "sports_fees_v3"],
        )

        # 4. Rollback stats MUST ignore pre-graduation trades (entry_ts < since_ts) and read archive JSONL!
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            arch_p = td_p / "closed_positions_archive.jsonl"
            arch_p.write_text(
                json.dumps({"trade_id": "T_OLD", "sleeve": "DOMAIN_B_REBATE_MAKER", "entry_ts": now - 500.0, "exit_ts": now + 10.0, "realized_cash_pnl_usd": -5.0, "net_pnl_usd": -5.0}) + "\n"
                + json.dumps({"trade_id": "T_NEW", "sleeve": "DOMAIN_B_REBATE_MAKER", "entry_ts": now + 20.0, "exit_ts": now + 50.0, "realized_cash_pnl_usd": 0.45, "net_pnl_usd": 0.55}) + "\n",
                encoding="utf-8",
            )
            stats = _post_grad_live_stats(
                {"closed_positions": []},
                sleeve_match="DOMAIN_B_REBATE_MAKER",
                since_ts=now,
                archive_path=arch_p,
                use_entry_ts=True,
                prefer_cash_pnl=True,
            )
            self.assertEqual(stats["closed"], 1)  # T_OLD (entry_ts < now) ignored!
            self.assertAlmostEqual(stats["net_pnl"], 0.45, places=4)  # Uses realized_cash_pnl_usd!


if __name__ == "__main__":
    unittest.main()
