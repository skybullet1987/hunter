"""
DOMINUS v13.0 — Order Management, Execution Control Plane, Relayer & Accounting Sync Suite
(`tests/test_order_management_and_accounting_sync.py`).

Covers all Phase 1 & Unified Execution Control Plane invariants:
  1. Fail-closed cancel on HTTP 500 / `UNKNOWN` for both `LP_2A` and `Domain B` (zero orphaned live orders).
  2. `POLY_1271` signature error: re-queries live `/neg-risk` FIRST before flipping `v2 <-> v3`,
     persists `order_version_cache.json`, and reloads across restart.
  3. `prewarm_token_market_cache(neg_risk=None)` preserves `neg_risk=True` cache;
     `update_ws_tick_size(0.001)` preserves active coarse `0.01` pin.
  4. `PAAAccountant` continuous interval check `[eff - inflight - matched, eff]` (no false 44s halts
     on partial BUY fills) AND bounded `settling_grace_usd` anti-blind-spot (detects real `$5` shortage
     even when a small `$1` position is settling).
  5. `closed_positions_archive.jsonl` rollover & monotonic `archived_closed_pnl_rollup` past 500 trades.
  6. `UnifiedExecutionCoordinator.reconcile_runtime_orphan_orders` cancels truly unknown CLOB orders
     while protecting EVERY tracked order across `LP_2A`, `Domain B`, `SLL`, and `LP_2B`.
  7. `available_free_collateral_usd` solves the `$20 - $20 = $0` Double-Reserve Deadlock for `R0_PURE`
     while preserving the `$20` reserve for `FAML_LP` and `DOMAIN_B_REBATE`.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.paa_os.accountant import PAAAccountant
from src.paa_os.budget import BudgetManager
from src.paa_os.task_db import PAATaskDB
from src.polymarket_research.execution_control_plane import (
    UnifiedExecutionCoordinator,
    cancel_order_and_reconcile_unified,
    collect_all_tracked_order_ids,
    query_order_fill_state_unified,
)
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.riskless_protocol_v2_expansion import (
    step_v8_lp_2a_cover_floor_orchestrator,
)


class _Http500CancelExecutor:
    def __init__(self) -> None:
        self.cancel_calls: list[str] = []
        self.released: list[str] = []
        self.collat = 200.0

    def get_collateral_balance(self) -> float:
        return self.collat

    def get_open_orders(self):
        return []

    def get_order_status(self, oid: str):
        raise RuntimeError("HTTP 500 Internal Server Error")

    def cancel_order(self, oid: str, **kwargs):
        self.cancel_calls.append(oid)
        return {"outcome": "UNKNOWN", "is_canceled": False, "matched": 0.0, "error": "HTTP 500"}

    def release_inventory(self, *, reservation_id: str) -> None:
        self.released.append(reservation_id)


class TestOrderManagementAndAccountingSync(unittest.TestCase):
    def test_01_fail_closed_cancel_on_http_500_never_drops_intents_or_releases_inventory(self) -> None:
        ex = _Http500CancelExecutor()
        res = cancel_order_and_reconcile_unified(ex, "oid_500_sell", "tok_y", side="SELL", fallback_px=0.50, expected_shares=20.0)
        self.assertFalse(res.is_canceled)
        self.assertEqual(res.outcome, "QUERY_ERROR")
        self.assertEqual(ex.released, [])  # MUST NOT release SELL inventory when cancel is unconfirmed!

        # LP_2A evacuation on HTTP 500 MUST retain intents with `_cancel_retry_pending=True`
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "cands.json"
            cp.write_text(json.dumps({"generated_ts": now_f, "candidates": []}), encoding="utf-8")
            h = SimpleNamespace(
                dry_run=False,
                executor=ex,
                active_positions={},
                pending_entry_intents={
                    "LP2A_DB_500_YES": {
                        "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": "LP2A_DB_500",
                        "outcome": "YES",
                        "market_id": "m500",
                        "condition_id": "0x500",
                        "token_id": "ty500",
                        "yes_token_id": "ty500",
                        "no_token_id": "tn500",
                        "order_id": "oid_y_500",
                        "entry_order_id": "oid_y_500",
                        "bid_px": 0.48,
                        "posted_shares": 20.0,
                        "notional_usd": 9.6,
                        "entry_ts": now_f - 60.0,
                        "daily_pool_usd": 40.0,
                        "rewards_max_spread_cents": 3.5,
                    },
                    "LP2A_DB_500_NO": {
                        "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": "LP2A_DB_500",
                        "outcome": "NO",
                        "market_id": "m500",
                        "condition_id": "0x500",
                        "token_id": "tn500",
                        "yes_token_id": "ty500",
                        "no_token_id": "tn500",
                        "order_id": "oid_n_500",
                        "entry_order_id": "oid_n_500",
                        "bid_px": 0.48,
                        "posted_shares": 20.0,
                        "notional_usd": 9.6,
                        "entry_ts": now_f - 60.0,
                        "daily_pool_usd": 40.0,
                        "rewards_max_spread_cents": 3.5,
                    },
                },
                closed_positions=[],
                closed_trades=[],
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": False, "v8_lp_2a_quote_mode": "DUAL_BUY"},
                _v8_lp_2a_candidates_path=cp,
                _last_known_collateral=200.0,
                live_bankroll=200.0,
            )
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(len(h.pending_entry_intents), 2)
            self.assertTrue(h.pending_entry_intents["LP2A_DB_500_YES"].get("_cancel_retry_pending"))
            self.assertTrue(h.pending_entry_intents["LP2A_DB_500_NO"].get("_cancel_retry_pending"))

    def test_02_executor_negrisk_none_preservation_coarse_tick_pin_and_order_version_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(td) / "orders.jsonl"))
            # 1. neg_risk=None MUST NEVER overwrite known neg_risk=True
            ex.prewarm_token_market_cache("tok_nr", tick_size="0.01", neg_risk=True)
            ex.prewarm_token_market_cache("tok_nr", tick_size="0.01", neg_risk=None)
            self.assertTrue(ex._neg_risk_cache.get("tok_nr"))

            # 2. Active coarse 0.01 pin MUST survive WS tick_size_change=0.001 (respect_clob_400=True) and retain TTL on 0.01 refresh
            ex._enforced_tick_override_until = {"tok_pin": (0.01, time.monotonic() + 300.0)}
            ex._tick_size_cache["tok_pin"] = 0.01
            ex.update_ws_tick_size("tok_pin", 0.001, respect_clob_400=True)
            self.assertAlmostEqual(ex._tick_size_cache["tok_pin"], 0.01, places=4)
            ex.update_ws_tick_size("tok_pin", 0.01)
            self.assertGreater(ex._enforced_tick_override_until["tok_pin"][1], time.monotonic() + 200.0)

            # 3. POLY_1271 flip checks live /neg-risk FIRST before flipping v2 <-> v3
            ex._neg_risk_cache["tok_1271"] = False
            ex._order_version_cache["tok_1271"] = 2
            ex.client = SimpleNamespace(get_neg_risk=lambda tok: True)
            new_v = ex._flip_order_version_on_sig_error("tok_1271", 2, "invalid poly_1271 signature")
            self.assertEqual(new_v, 2)  # Fixed neg_risk mismatch WITHOUT erroneously flipping to v3!
            self.assertTrue(ex._neg_risk_cache["tok_1271"])

            # When neg_risk is already right (already rechecked), flip 2 -> 3!
            new_v2 = ex._flip_order_version_on_sig_error("tok_1271", 2, "invalid poly_1271 signature")
            self.assertEqual(new_v2, 3)
            self.assertEqual(ex._order_version_cache["tok_1271"], 3)

    def test_03_paaccountant_partial_buy_interval_and_bounded_settling_grace_anti_blind_spot(self) -> None:
        from scripts.paa_autonomous_controller import reconcile_authoritative_ledger

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            paa_p = td_p / "paa"
            paa_p.mkdir()
            db = PAATaskDB(paa_p / "paa_tasks.db")
            acc = PAAAccountant(db, BudgetManager(db), data_dir=td_p)

            # Case A: Partial BUY fill in-flight ($20 resting, $10 already filled on-chain -> on-chain cash $190 vs book $200)
            st_partial = {
                "live_bankroll": 200.0,
                "active_positions": {},
                "pending_entry_intents": {
                    "INT_1": {
                        "order_id": "oid_1",
                        "side": "BUY",
                        "notional_usd": 20.0,
                        "matched_notional_usd": 0.0,
                        "collat_drop_usd": 0.0,
                        "live_maker_anchor_inflight": True,
                    }
                },
                "closed_positions": [],
            }
            (td_p / "live_harvester_state.json").write_text(json.dumps(st_partial), encoding="utf-8")
            # Regression check: reconcile_authoritative_ledger runs cleanly without NameError!
            led_local = reconcile_authoritative_ledger(live_rpc_check=False, data_dir=td_p)
            self.assertIsInstance(led_local, dict)

            ok_a, disc_a, anom_a = acc.verify_accounting_integrity(
                {"free_cash_pusd": 190.0, "open_positions": []},
                state_override=st_partial,
            )
            self.assertTrue(ok_a, f"Partial BUY fill caused false halt: disc={disc_a} anomalies={anom_a}")

            # Case B: Small $1.00 settling position MUST NOT mask a real $15.00 cash discrepancy!
            st_short = {
                "live_bankroll": 200.0,
                "active_positions": {
                    "SET_1": {
                        "market_id": "m_set",
                        "token_id": "t_set",
                        "status": "AWAITING_ONCHAIN_SETTLEMENT",
                        "notional_usd": 1.00,
                        "remaining_shares": 1.0,
                    }
                },
                "pending_entry_intents": {},
                "closed_positions": [],
            }
            ok_b, disc_b, anom_b = acc.verify_accounting_integrity(
                {"free_cash_pusd": 185.0, "open_positions": [{"trade_id": "SET_1", "token_id": "t_set", "shares_ledger": 1.0, "shares_onchain": 1.0, "status": "AWAITING_ONCHAIN_SETTLEMENT"}]},
                state_override=st_short,
            )
            self.assertFalse(ok_b, f"Settling grace masked a real $15 cash discrepancy! disc={disc_b}")
            self.assertGreater(disc_b, 10.0)

    def test_04_control_plane_tracked_oids_orphan_sweep_and_double_reserve_deadlock_fix(self) -> None:
        canceled: list[str] = []

        class _OrphanEx:
            def cancel_order(self, oid: str, **kwargs):
                canceled.append(oid)
                return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

            def get_order_status(self, oid: str):
                return {"status": "CANCELED", "size_matched": 0.0}

        now_f = 1_800_000_000.0
        h = SimpleNamespace(
            dry_run=False,
            executor=_OrphanEx(),
            _last_known_collateral=100.0,
            active_positions={
                "P1": {
                    "market_id": "m1",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "ask_yes_order_id": "oid_ask_y",
                    "ask_no_order_id": "oid_ask_n",
                    "recovery_ask_order_id": "oid_rec",
                    "lp2b_paired_bid_order_id": "oid_lp2b",
                },
                "P2": {
                    "market_id": "m2",
                    "box_type": "DOMAIN_B_REBATE_MAKER",
                    "exit_order_id": "oid_domb_sell",
                    "opp_buy_order_id": "oid_domb_opp",
                },
            },
            pending_entry_intents={
                "I1": {
                    "market_id": "m3",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "order_id": "oid_db_y",
                    "notional_usd": 20.0,
                    "collat_drop_usd": 0.0,
                }
            },
            _domain_b_state={},
        )
        tracked = collect_all_tracked_order_ids(h)
        for oid_exp in ("oid_ask_y", "oid_ask_n", "oid_rec", "oid_lp2b", "oid_domb_sell", "oid_domb_opp", "oid_db_y"):
            self.assertIn(oid_exp, tracked)

        cp = UnifiedExecutionCoordinator(h)
        # Double-Reserve Deadlock Fix: R0_PURE can draw from fast_arb_reserve ($100 - $20 - $10 floor = $70),
        # while FAML_LP preserves fast_arb_reserve ($100 - $20 - $20 = $60).
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="R0_PURE", fast_arb_reserve_usd=20.0, cash_floor_reserve_usd=10.0), 70.0, places=2)
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="FAML_LP", fast_arb_reserve_usd=20.0, cash_floor_reserve_usd=10.0), 60.0, places=2)
        # PCL-055 regression: LP_2B and DOMAIN_B_REBATE callers pass rb_cfg=v8_cfg without TypeError,
        # honoring configured gatling_fast_gun_reserve_usd (and defaulting to $20.0 when absent).
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="FAML_LP", rb_cfg={}), 60.0, places=2)
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="FAML_LP", rb_cfg={"gatling_fast_gun_reserve_usd": 25.0}), 55.0, places=2)
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="DOMAIN_B_REBATE", rb_cfg={"gatling_fast_gun_reserve_usd": 22.0}), 58.0, places=2)
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="FAML_LP", fast_arb_reserve_usd=18.0, rb_cfg={"gatling_fast_gun_reserve_usd": 25.0}), 62.0, places=2)

        # Runtime orphan sweep cancels ONLY the unknown stale order, never tracked orders or fresh <20s orders
        sw = cp.reconcile_runtime_orphan_orders(
            [
                {"id": "oid_domb_opp", "asset_id": "t2", "side": "BUY", "created_at": now_f - 100.0},
                {"id": "oid_fresh_unknown", "asset_id": "t9", "side": "BUY", "created_at": now_f - 5.0},
                {"id": "oid_stale_orphan", "asset_id": "t9", "side": "BUY", "created_at": now_f - 90.0},
            ],
            now_ts=now_f,
            min_orphan_age_sec=20.0,
            min_sweep_interval_sec=0.0,
        )
        self.assertEqual(sw["orphans_found"], 1)
        self.assertEqual(sw["orphans_canceled"], 1)
        self.assertEqual(canceled, ["oid_stale_orphan"])

    def test_05_nav_proportional_scaling_identity_at_200_smooth_growth_at_2700_and_unified_report(self) -> None:
        import copy
        from scripts.auto_graduate_shadow_winners import render_unified_status_and_tournaments_markdown
        from scripts.dominus_command_center import format_cli_summary
        from src.paa_os.permissions import PermissionGate
        from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope
        from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG, _deep_merge_validated
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker
        from src.polymarket_research.v8_profit_maximization_engines import compute_equity_adaptive_lp2a_limits

        rb_base = {
            "sll_zero_ask_max_clip_usd": 13.0,
            "sll_liquid_zero_ask_max_clip_usd": 32.0,
            "sll_active_ask_max_topup_usd": 32.0,
            "sp2_canary_clip_cap_usd": 7.5,
            "b2_canary_clip_cap_usd": 7.5,
            "r1_max_daily_loss_usd": 7.5,
            "r1_max_daily_gross_loss_usd": 12.0,
            "faml_max_daily_loss_usd": 7.5,
            "faml_max_daily_gross_loss_usd": 12.0,
            "domain_b_rebate_maker_cap_usd": 40.0,
            "domain_b_rebate_maker_max_slots": 3,
            "domain_b_rebate_maker_max_daily_loss_usd": 4.0,
            "domain_b_rebate_maker_max_daily_gross_loss_usd": 6.0,
            "v8_lp_2a_max_scratch_loss_usd": 1.0,
        }
        # 1. Exact identity at $193 & $260 NAV (zero risk shift today!)
        env_193 = compute_nav_proportional_scaling_envelope(193.0, rb_base)
        self.assertEqual(env_193["nav_scale_ratio"], 1.0)
        self.assertEqual(env_193["sll_zero_ask_max_clip_usd"], 13.0)
        self.assertEqual(env_193["sll_liquid_zero_ask_max_clip_usd"], 32.0)
        self.assertEqual(env_193["sp2_clip_cap_usd"], 7.5)
        self.assertEqual(env_193["r1_daily_net_loss_usd"], 7.5)
        self.assertEqual(env_193["domain_b_daily_net_loss_usd"], 4.0)
        self.assertEqual(env_193["domain_b_cap_usd"], 40.0)
        self.assertEqual(env_193["max_total_slots"], 26)

        # 2. Smooth concave scaling at $2,700 NAV (zero idle-cash chokepoint, strict %-of-NAV caps!)
        env_2700 = compute_nav_proportional_scaling_envelope(2700.0, rb_base)
        self.assertGreater(env_2700["sll_liquid_zero_ask_max_clip_usd"], 150.0)
        self.assertLessEqual(env_2700["sll_liquid_zero_ask_max_clip_usd"], env_2700["d007_event_cap_usd"])
        self.assertGreater(env_2700["sp2_clip_cap_usd"], 35.0)
        self.assertLessEqual(env_2700["sp2_clip_cap_usd"], 2700.0 * 0.03 + 1e-6)
        self.assertAlmostEqual(env_2700["r1_daily_net_loss_usd"], 81.0, places=1)
        self.assertAlmostEqual(env_2700["domain_b_daily_net_loss_usd"], 43.2, places=1)
        self.assertGreater(env_2700["domain_b_cap_usd"], 180.0)
        self.assertLessEqual(env_2700["domain_b_cap_usd"], 400.0)
        self.assertGreaterEqual(env_2700["domain_b_max_slots"], 6)
        self.assertEqual(env_2700["max_total_slots"], 58)

        # Stage-1 $20 Domain B canary MUST stay at $20 even at $2,700 NAV until graduated!
        env_canary = compute_nav_proportional_scaling_envelope(2700.0, {**rb_base, "domain_b_rebate_maker_cap_usd": 20.0, "domain_b_rebate_maker_max_slots": 2})
        self.assertEqual(env_canary["domain_b_cap_usd"], 20.0)
        self.assertEqual(env_canary["domain_b_max_slots"], 2)

        # LP_2A adaptive scratch scales cleanly past old $3.50 bottleneck ($8.05 @ $2,700 NAV = 3.5c/sh on $230 slot!)
        lp_2700 = compute_equity_adaptive_lp2a_limits(2700.0, {"v8_lp_2a_max_scratch_loss_usd": 1.0})
        self.assertEqual(lp_2700["max_slots"], 28)
        self.assertAlmostEqual(lp_2700["max_slot_usd"], 230.0, places=2)
        self.assertAlmostEqual(lp_2700["max_scratch_usd"], 8.05, places=2)

        # 3. Daily loss breaker at $2,700 NAV does NOT false-trip on -$15 loss, DOES trip on -$85 loss!
        now_f = 1_800_000_000.0
        h_2700 = SimpleNamespace(
            reconciled_nav_usd=2700.0,
            active_positions={},
            pending_entry_intents={},
            closed_positions=[{"sleeve": "SP2_NBA_ENDGAME_LOCK", "net_pnl_usd": -15.0, "exit_ts": now_f - 60.0}],
        )
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(h_2700, rb_base, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_f))
        h_2700.closed_positions.append({"sleeve": "SP2_NBA_ENDGAME_LOCK", "net_pnl_usd": -70.0, "exit_ts": now_f - 30.0})
        self.assertIsNotNone(evaluate_r1_and_faml_daily_loss_breaker(h_2700, rb_base, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_f))

        # 4. Schema validator + PermissionGate accept $2,700-tier caps while still blocking toxic Domain B fee types!
        base_doc = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
        scaled_doc = _deep_merge_validated(
            copy.deepcopy(base_doc),
            {
                "sizing_tiers": {"max_total_slots": 58},
                "riskless_boxes": {
                    "sll_liquid_zero_ask_max_clip_usd": 200.0,
                    "v8_lp_2a_max_slot_usd": 230.0,
                    "v8_lp_2a_max_scratch_loss_usd": 12.0,
                    "r1_max_daily_loss_usd": 81.0,
                    "enable_domain_b_rebate_maker_live": True,
                    "domain_b_rebate_maker_cap_usd": 220.0,
                    "domain_b_rebate_maker_max_slots": 6,
                    "domain_b_rebate_maker_allowed_fee_types": ["politics_elections_fees"],
                },
            },
        )
        pg = PermissionGate()
        ok_pg, viols = pg.inspect_config_envelope(base_doc, scaled_doc)
        self.assertTrue(ok_pg, f"Unexpected PermissionGate rejection on $2.7K envelope: {viols}")

        # 5. Unified markdown report & Command Center CLI summary render cleanly!
        from scripts.evaluate_shadow_rewards_graduation import evaluate_graduation

        ar_sample = {"portfolios": {}, "b3_passive_merge_pol_sports": {"rt_started_ts": now_f}}
        rep_sample = evaluate_graduation(ar_sample, now_ts=now_f)
        md = render_unified_status_and_tournaments_markdown(
            now_iso="2026-11-27 19:00:00 UTC",
            arena_state=ar_sample,
            report=rep_sample,
            ag_state={"last_checked_utc": "2026-11-27 19:00:00 UTC"},
            live_st={"live_bankroll": 2700.0, "total_account_equity": 2713.93},
            cp_status={"free_collateral_r0_usd": 450.0, "free_collateral_lp_usd": 430.0, "nav_scaling_envelope": env_2700, "rolling_health": {}},
        )
        self.assertIn("NAV-Proportional Envelope", md)
        self.assertIn("Single 48h Decision ETA", md)
        cli_s = format_cli_summary({
            "fetched_at_utc": "2026-11-27 19:00:00 UTC",
            "polymarket_live": {"bankroll_usd": 2700.0},
            "execution_control_plane": {"free_collateral_r0_usd": 450.0, "free_collateral_lp_usd": 430.0, "nav_scaling_envelope": env_2700, "rolling_health": {}},
            "unified_shadow_tournaments": {"elapsed_hours": 2.5, "eta_48h_utc": "2026-11-29 16:34 UTC", "domain_a": {"status": "COLLECTING"}, "domain_b": {"status": "COLLECTING", "b3_closed": 12, "b3_maker_pct": 80.0, "b3_pf": 1.5, "b3_pnl_usd": 0.4}, "b4_wick_lock": {"status": "COLLECTING", "closed": 0}},
        })
        self.assertIn("Control Plane v13", cli_s)
        self.assertIn("Shadow Tournaments", cli_s)

    def test_06_oversight_snapshot_active_oid_count_excludes_orphan_shielded_filled_entries(self) -> None:
        h = SimpleNamespace(
            dry_run=False,
            _last_known_collateral=150.0,
            live_bankroll=150.0,
            total_account_equity=180.0,
            reconciled_nav_usd=180.0,
            active_positions={
                "P_ACT_1": {
                    "market_id": "m_act1",
                    "token_id": "t_act1",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "entry_order_id": "oid_filled_entry_1",
                    "notional_usd": 10.0,
                },
                "P_ACT_2": {
                    "market_id": "m_act2",
                    "token_id": "t_act2",
                    "sleeve": "BARBELL_T4B_CONVEXITY_RV",
                    "box_type": "GRADUATED_TOURNAMENT",
                    "entry_order_id": "oid_filled_entry_2",
                    "exit_order_id": "oid_tp_resting_1",
                    "exit_order_status": "RESTING_TP_MAKER",
                    "notional_usd": 8.0,
                },
            },
            pending_entry_intents={
                "GTRN_Q_m_q1": {
                    "market_id": "m_q1",
                    "token_id": "t_q1",
                    "box_type": "GRADUATED_TOURNAMENT",
                    "order_id": "oid_open_quote_1",
                    "notional_usd": 5.0,
                }
            },
            _grad_tourn_active_quotes={
                "m_q1": {
                    "market_id": "m_q1",
                    "token_id": "t_q1",
                    "order_id": "oid_open_quote_1",
                    "notional_usd": 5.0,
                }
            },
            _grad_tourn_open_positions={
                "m_act2": {
                    "market_id": "m_act2",
                    "token_id": "t_act2",
                    "entry_order_id": "oid_filled_entry_2",
                    "exit_order_id": "oid_tp_resting_1",
                    "exit_order_status": "RESTING_TP_MAKER",
                }
            },
        )
        tracked = collect_all_tracked_order_ids(h)
        # Orphan-sweep protection MUST still cover filled entry_order_ids
        self.assertIn("oid_filled_entry_1", tracked)
        self.assertIn("oid_filled_entry_2", tracked)
        self.assertIn("oid_tp_resting_1", tracked)
        self.assertIn("oid_open_quote_1", tracked)

        cp = UnifiedExecutionCoordinator(h)
        snap = cp.build_oversight_snapshot(rb_cfg={}, now_ts=1_800_000_000.0)
        # Oversight telemetry counts ONLY active/unfilled orders (2: oid_tp_resting_1 + oid_open_quote_1)
        self.assertEqual(snap["tracked_order_ids_count"], 2)
        self.assertEqual(snap["orphan_shielded_order_ids_count"], 2)
        self.assertEqual(snap["tracked_order_ids_by_engine"], {"GRADUATED_TOURNAMENT": 2})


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
