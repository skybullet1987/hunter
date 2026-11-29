from __future__ import annotations

import asyncio
import copy
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tests  # noqa: F401

from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER  # noqa: E402
from src.polymarket_research.order_sizing_experiments import (  # noqa: E402
    evaluate_scale_machine_gun_utilization,
)
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor  # noqa: E402
from src.polymarket_research.riskless_machine_gun_engine import (  # noqa: E402
    evaluate_cross_condition_complement_merge,
    execute_cross_condition_complement_merge,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    compute_dynamic_riskless_tier_caps,
    compute_sll_and_carry_gatling_budget,
    compute_sll_entry_budget,
    compute_sll_maker_keep_and_renew,
    emit_wprune_clinch_watch_if_allowed,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    eval_ws_c1_complete_set_impl,
    resolve_sll_effective_max_bid_px,
    score_live_candidate_velocity_ev,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v6_restriction_and_capital_allocator import (  # noqa: E402
    DynamicMarginalCapitalAllocator,
    ExecutionMode,
    OpportunityClass,
    PortfolioCandidateSpec,
)


class _DummyLiveClient:
    """Minimal non-mock client marker for is_unmocked_live_harvester / live_real_ex checks."""


class _DummyLiveExecutor:
    """Minimal live-like executor without mock attributes in __dict__."""

    auth_mode = "LIVE"

    def __init__(self) -> None:
        self.client = _DummyLiveClient()


class TestV83RisklessMachineGunAndSizing(unittest.TestCase):
    def test_01_v6_shadow_price_unlocks_idle_cash_while_preserving_scarcity_displacement(self) -> None:
        alloc = DynamicMarginalCapitalAllocator()

        # When competing_best_bps_per_hr <= 0 and u <= 0.78, shadow price stays at idle_floor (0.50 bps/hr)
        # while convex Fast-Gun congestion pricing still activates cleanly at u >= 0.85 (>14 bps/hr at u=0.90).
        self.assertAlmostEqual(alloc.compute_shadow_price_bps_per_hr(0.0, 0.0), 0.50, places=4)
        self.assertAlmostEqual(alloc.compute_shadow_price_bps_per_hr(0.78, 0.0), 0.50, places=4)
        self.assertGreater(alloc.compute_shadow_price_bps_per_hr(0.90, 0.0), 14.0)

        # When real higher-velocity competing deals are actually displaced (> 0 bps/hr), full scarcity pricing activates!
        scarcity_lam = alloc.compute_shadow_price_bps_per_hr(0.80, 30.0)
        self.assertGreaterEqual(scarcity_lam, 12.0)

        # Allocate across 7 disjoint 0%-fee CLASS_B carries earning ~3.36 bps/hr at $263.94 SCALE NAV:
        # Must deploy >80% (>$210 vs ~50%/$132) while keeping ~18.8% Fast-Gun reserve and blocking D-001 KMIA / D-007!
        cands = [
            PortfolioCandidateSpec(
                candidate_id=f"BOND1_DISJ_{idx}",
                family_code="RISKLESS_CARRY",
                sleeve_name="BOND1_UMA_RESOLUTION_CARRY",
                opportunity_class=OpportunityClass.CLASS_B,
                cluster_keys=(f"EVT_DISJ_{idx}",),
                instrument_ids=(f"tok_{idx}",),
                max_executable_shares=36.0,
                capital_per_share_usd=0.992,
                worst_case_net_payoff_per_share_usd=0.008,
                expected_net_payoff_per_share_usd=0.008,
                fees_and_conversion_per_share_usd=0.0,
                nominal_maturity_hours=24.0,
                settlement_or_merge_hours=0.0,
                can_instant_merge_or_recycle=False,
                event_id=f"EVT_DISJ_{idx}",
            )
            for idx in range(7)
        ]
        cands.append(
            PortfolioCandidateSpec(
                candidate_id="KMIA_FROZEN_6707503",
                family_code="RISKLESS_CARRY",
                sleeve_name="W_PRUNE1_DEAD_NO_BOND",
                opportunity_class=OpportunityClass.CLASS_B,
                cluster_keys=("6707503",),
                instrument_ids=("kmia_no",),
                max_executable_shares=20.0,
                capital_per_share_usd=0.95,
                worst_case_net_payoff_per_share_usd=0.05,
                expected_net_payoff_per_share_usd=0.05,
                fees_and_conversion_per_share_usd=0.0,
                nominal_maturity_hours=2.0,
                settlement_or_merge_hours=0.0,
            )
        )
        cands.append(
            PortfolioCandidateSpec(
                candidate_id="NR3_UNSAFE_SEQ_CLOB",
                family_code="NEGRISK_ARB",
                sleeve_name="NR_3LEG_SEQ",
                opportunity_class=OpportunityClass.CLASS_A,
                cluster_keys=("EVT_3LEG",),
                instrument_ids=("t1", "t2", "t3"),
                max_executable_shares=25.0,
                capital_per_share_usd=0.98,
                worst_case_net_payoff_per_share_usd=0.02,
                expected_net_payoff_per_share_usd=0.02,
                fees_and_conversion_per_share_usd=0.0,
                nominal_maturity_hours=1.0,
                settlement_or_merge_hours=0.0,
                sequential_clob_legs=3,
                is_atomic_or_inventory_locked=False,
            )
        )
        res = alloc.allocate(
            cands,
            mode=ExecutionMode.LIVE,
            deployable_liquid_cash_usd=263.94,
            reconciled_nav_usd=263.94,
            venue_id="polymarket",
            venue_live_authorized=True,
            live_promotion_approved=True,
        )
        dec_map = {d.candidate_id: d for d in res.decisions}
        accepted_disj = [dec_map[f"BOND1_DISJ_{idx}"] for idx in range(7) if dec_map[f"BOND1_DISJ_{idx}"].accepted]
        self.assertGreaterEqual(len(accepted_disj), 6)
        self.assertGreater(res.deployed_cash_usd, 210.0)
        self.assertTrue(all(d.allocated_capital_usd <= 263.94 * 0.15 + 1e-6 for d in accepted_disj))
        self.assertFalse(dec_map["KMIA_FROZEN_6707503"].accepted)
        self.assertFalse(dec_map["NR3_UNSAFE_SEQ_CLOB"].accepted)

    def test_02_cross_condition_complement_merge_25bps_and_transactional_abort_rearm(self) -> None:
        now_ts = 1_795_200_000.0
        pos = {
            "box_id": "D1_DISJOINT",
            "condition_id": "0x" + "11" * 32,
            "token_id": "tok_win_a",
            "opp_token_id": "tok_opp_a",
            "box_cost_net": 0.985,
            "has_double_payout_corridor": False,
            "market_fee_rate": 0.0,
            "remaining_shares": 10.0,
            "target_exit_price": 0.995,
            "exit_order_id": "OID_EXIT_A",
            "neg_risk": False,
        }
        partner = {
            "box_id": "D1_DISJOINT",
            "condition_id": "0x" + "22" * 32,
            "token_id": "tok_win_b",
            "opp_token_id": "tok_opp_b",
            "box_cost_net": 0.985,
            "has_double_payout_corridor": False,
            "market_fee_rate": 0.0,
            "remaining_shares": 10.0,
            "target_exit_price": 0.995,
            "exit_order_id": "OID_EXIT_B",
            "neg_risk": False,
        }
        bk_opp_a = {"asks": [{"price": "0.506", "size": "25"}]}
        bk_opp_b = {"asks": [{"price": "0.506", "size": "25"}]}  # total comp = 1.012 -> 30 bps edge (was blocked at 50 bps!)

        plan = evaluate_cross_condition_complement_merge(
            pos, partner, bk_opp_a, bk_opp_b, 10.0, tte_rem=300.0
        )
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertAlmostEqual(plan["max_comp_cost_net"], 1.0125, places=4)
        self.assertAlmostEqual(plan["recycle_edge_ps"], 0.003, places=4)

        # Overlapping corridor on crypto strike interval STILL preserves corridor hazard hurdle!
        pos_corr = {**pos, "has_double_payout_corridor": True, "box_k_low": 80000.0, "box_k_high": 82000.0}
        self.assertIsNone(
            evaluate_cross_condition_complement_merge(
                pos_corr, partner, bk_opp_a, bk_opp_b, 10.0, tte_rem=300.0, current_spot=81000.0
            )
        )

        # Transactional abort test: Leg A cancels, Leg B cancel fails -> Leg A is re-armed and state saved!
        rearm_calls = []
        save_calls = []

        class _AbortExec:
            def cancel_order(self, oid: str) -> dict:
                return {"is_canceled": oid == "OID_EXIT_A"}

            def get_order_fill_summary(self, oid: str, tid: str) -> None:
                return None

            def post_maker_exit_order(self, **kw) -> dict:
                rearm_calls.append(kw)
                return {"success": True, "order_id": f"REARM_{len(rearm_calls)}"}

            def execute_atomic_dominance_box(self, **kw) -> dict:
                raise AssertionError("Must never dispatch FOK legs after partial exit cancel abort")

            def attempt_onchain_complete_set_merge(self, *a, **kw) -> tuple:
                return (True, 20.0)

        pos_abort = dict(pos)
        partner_abort = dict(partner)
        open_oids = {"OID_EXIT_A", "OID_EXIT_B"}
        harv_abort = SimpleNamespace(
            dry_run=False,
            _last_known_collateral=50.0,
            executor=_AbortExec(),
            save_state=lambda: save_calls.append(1),
        )
        ok_abort = asyncio.run(
            execute_cross_condition_complement_merge(
                harv_abort, "TA", pos_abort, "TB", partner_abort, plan, open_oids, now_ts
            )
        )
        self.assertFalse(ok_abort)
        self.assertEqual(len(rearm_calls), 1)
        self.assertEqual(pos_abort["exit_order_id"], "REARM_1")
        self.assertEqual(pos_abort["exit_order_status"], "RESTING_REARMED")
        self.assertGreaterEqual(len(save_calls), 1)

        # Full execute path verifies ZERO +0.002 margin nibble on max_box_cost_net!
        fok_kwargs = []

        class _OkExec:
            def cancel_orders_batch(self, oids) -> dict:
                return {o: {"is_canceled": True} for o in oids}

            def get_order_fill_summary(self, oid: str, tid: str) -> None:
                return None

            def execute_atomic_dominance_box(self, **kw) -> dict:
                fok_kwargs.append(kw)
                return {"success": False}

            def post_maker_exit_order(self, **kw) -> dict:
                return {"success": True, "order_id": "REARM_POST_FOK"}

            def attempt_onchain_complete_set_merge(self, *a, **kw) -> tuple:
                return (True, 20.0)

        pos_ok = dict(pos)
        partner_ok = dict(partner)
        harv_ok = SimpleNamespace(
            dry_run=False,
            _last_known_collateral=50.0,
            executor=_OkExec(),
            save_state=lambda: save_calls.append(2),
        )
        ok_fok_fail = asyncio.run(
            execute_cross_condition_complement_merge(
                harv_ok, "TA", pos_ok, "TB", partner_ok, plan, {"OID_EXIT_A", "OID_EXIT_B"}, now_ts
            )
        )
        self.assertFalse(ok_fok_fail)
        self.assertEqual(len(fok_kwargs), 1)
        self.assertAlmostEqual(fok_kwargs[0]["max_box_cost_net"], plan["max_comp_cost_net"], places=5)
        self.assertEqual(pos_ok["exit_order_id"], "REARM_POST_FOK")
        self.assertEqual(partner_ok["exit_order_id"], "REARM_POST_FOK")

    def test_03_gatling_scarcity_topup_and_85pct_slow_pool_at_263_94_nav(self) -> None:
        now_u = 1_795_200_000.0
        rb = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}))
        rb["gatling_enabled"] = True
        rb["bond1_maker_fanout_clip_usd_seed"] = 7.96
        rb["sll_maker_max_concurrent_slots"] = 14
        rb["scale_scarcity_topup_enabled"] = True
        rb["bond1_slow_carry_pool_pct"] = 0.85
        gsn = {"riskless_boxes": rb}

        hv_263 = SimpleNamespace(
            dry_run=False,
            executor=_DummyLiveExecutor(),
            enforce_gatling_sizing=True,
            enforce_gatling_fast_gun_reserve=True,
            enforce_bond1_smart_queue=False,
            _is_v5_unleashed_active=lambda: True,
            _current_equity_tier="SCALE",
            max_exposure=263.94,
            active_positions={},
            pending_entry_intents={},
            _prepost_sll_reserved_usd={},
        )

        from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope

        _env_263 = compute_nav_proportional_scaling_envelope(263.94, rb)
        expected_zask = float(_env_263["sll_zero_ask_max_clip_usd"])
        expected_active = float(_env_263["sll_active_ask_max_topup_usd"])
        # Unverified / 0-ask book fails closed at NAV-scaled sll_zero_ask_max_clip_usd (~$13.06 at $263.94)
        bud_none, _, _ = compute_sll_entry_budget(
            hv_263,
            "BOND1_UMA_RESOLUTION_CARRY",
            "mkt_1",
            263.94,
            True,
            True,
            rb,
            {},
            gsn,
            7200.0,
            now_u,
            active_passing_event_count=None,
        )
        self.assertAlmostEqual(bud_none, expected_zask, delta=0.05)

        # Verified active-ask scarcity top-up (7, 5, 3 passing events) scales up to Mandate $32.00 ceiling (<= D-007 15% NAV $39.59)!
        bud_7, _, _ = compute_sll_entry_budget(
            hv_263,
            "BOND1_UMA_RESOLUTION_CARRY",
            "mkt_7",
            263.94,
            True,
            True,
            rb,
            {},
            gsn,
            7200.0,
            now_u,
            active_passing_event_count=7,
            has_active_asks=True,
            ask_depth_usd=27.15,
        )
        self.assertAlmostEqual(bud_7, 27.15, delta=0.10)

        bud_5, _, _ = compute_sll_entry_budget(
            hv_263,
            "BOND1_UMA_RESOLUTION_CARRY",
            "mkt_5",
            263.94,
            True,
            True,
            rb,
            {},
            gsn,
            7200.0,
            now_u,
            active_passing_event_count=5,
            has_active_asks=True,
            ask_depth_usd=60.0,
        )
        self.assertAlmostEqual(bud_5, expected_active, delta=0.10)
        self.assertLessEqual(bud_5, round(263.94 * 0.15, 2))

        bud_3, _, _ = compute_sll_entry_budget(
            hv_263,
            "BOND1_UMA_RESOLUTION_CARRY",
            "mkt_3",
            263.94,
            True,
            True,
            rb,
            {},
            gsn,
            7200.0,
            now_u,
            active_passing_event_count=3,
            has_active_asks=True,
            ask_depth_usd=60.0,
        )
        self.assertAlmostEqual(bud_3, expected_active, places=2)
        self.assertLessEqual(bud_3, round(263.94 * 0.15, 2))

        # Seed < $150 still preserves 48% slow carry cap even when bond1_slow_carry_pool_pct=0.85 is in config
        hv_seed = copy.copy(hv_263)
        hv_seed.active_positions = {
            "SLOW1": {
                "notional_usd": 36.0,
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "status": "POSITION_CONFIRMED",
                "candle_expiry_ts": now_u + 7200.0,
            }
        }
        seed_slow_rem = compute_sll_and_carry_gatling_budget(
            hv_seed,
            50.0,
            39.73,
            36.0,
            "SINGLE_LEG_MAKER_LOCK",
            "BOND1_UMA_RESOLUTION_CARRY",
            True,
            rb,
            rem_tte_sec=7200.0,
            now_ts=now_u,
        )
        self.assertLessEqual(seed_slow_rem, round(75.73 * 0.48 - 36.0, 2) + 0.01)

        # Tier cap honors explicit max_concurrent_intents_per_event >= 2 at >= $150 NAV, while fallback is 2
        caps_4 = compute_dynamic_riskless_tier_caps(263.94, {"max_concurrent_intents_per_event": 4})
        self.assertEqual(caps_4["max_concurrent_intents_per_event"], 4)
        self.assertAlmostEqual(caps_4["max_correlated_oracle_event_notional_usd"], 39.591, places=3)
        self.assertEqual(compute_dynamic_riskless_tier_caps(263.94, {})["max_concurrent_intents_per_event"], 2)
        self.assertEqual(
            compute_dynamic_riskless_tier_caps(120.0, {"max_concurrent_intents_per_event": 4})["max_concurrent_intents_per_event"],
            1,
        )

    def test_04_dead_book_scoring_fast_rotation_and_tick_01_override(self) -> None:
        now_t = 1_795_200_000.0
        sc_dead_hi_vol = score_live_candidate_velocity_ev(
            {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "box_cost_net": 0.992,
                "shares": 19,
                "expiry_ts": now_t + 3600.0,
                "queue_ahead_usd": 0.0,
                "ask_depth_usd": 0.0,
                "volume_24h_usd": 50000.0,
            },
            True,
            now_ts=now_t,
        )
        sc_active_sellers = score_live_candidate_velocity_ev(
            {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "box_cost_net": 0.994,
                "shares": 19,
                "expiry_ts": now_t + 3600.0,
                "queue_ahead_usd": 0.0,
                "ask_depth_usd": 25.0,
                "volume_24h_usd": 50000.0,
            },
            True,
            now_ts=now_t,
        )
        self.assertGreater(sc_active_sellers, sc_dead_hi_vol)

        # Keep/renew: rcfg=None preserves legacy 900s/+900s; live fast config rotates empty asks in 20s!
        mk_legacy, dl_legacy, _ = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            created_mono=100.0,
            now_mono=100.0,
            posted_px=0.994,
            cur_best_bid=0.994,
            has_active_asks=False,
            volume_24h_usd=380.0,
        )
        self.assertAlmostEqual(mk_legacy, 900.0)
        self.assertAlmostEqual(dl_legacy, 1000.0)

        fast_rcfg = {
            "sll_dead_book_max_hold_sec": 20.0,
            "sll_sticky_rank1_active_min_hold_sec": 120.0,
        }
        mk_dead, dl_dead, _ = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            created_mono=100.0,
            now_mono=115.0,
            deadline_mono=120.0,
            posted_px=0.994,
            cur_best_bid=0.994,
            has_active_asks=False,
            matched_notional_usd=0.0,
            volume_24h_usd=50000.0,
            rcfg=fast_rcfg,
        )
        self.assertAlmostEqual(mk_dead, 20.0)
        self.assertAlmostEqual(dl_dead, 120.0)  # Must NOT extend by +120s/+900s on empty-ask book!

        mk_act, dl_act, _ = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            created_mono=100.0,
            now_mono=150.0,
            deadline_mono=200.0,
            posted_px=0.994,
            cur_best_bid=0.994,
            has_active_asks=True,
            matched_notional_usd=0.0,
            volume_24h_usd=50000.0,
            rcfg=fast_rcfg,
        )
        self.assertAlmostEqual(mk_act, 1800.0)
        self.assertAlmostEqual(dl_act, 270.0)

        # eval_sll_live_book_poll: fast dead-book rotate + extra repegs + $35 subcent whale jump + 0.01 tick guard
        act_dead, _, _, rsn_dead = eval_sll_live_book_poll(
            {"bids": [{"price": 0.002, "size": 50.0}], "asks": []},
            {"bids": [{"price": 0.994, "size": 19.0}], "asks": []},
            {
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "_dead_book_max_hold_sec": 20.0,
                "_posted_mono": time.monotonic() - 25.0,
                "_matched_notional_usd": 0.0,
            },
            0.994,
            0.940,
            0.996,
            0.008,
            0.001,
            True,
            False,
            0,
            150.0,
            15.0,
            now_t + 1800.0,
            None,
        )
        self.assertEqual(act_dead, "BURIED")
        self.assertEqual(rsn_dead, "dead_book_zero_asks_fast_rotate")

        # Thin dust ask book (< $2.00 total ask depth) also rotates cleanly as dead book!
        act_dust, _, _, rsn_dust = eval_sll_live_book_poll(
            {"bids": [{"price": 0.002, "size": 50.0}], "asks": []},
            {"bids": [{"price": 0.994, "size": 19.0}], "asks": [{"price": 0.999, "size": 1.0}]},
            {
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "_dead_book_max_hold_sec": 20.0,
                "_posted_mono": time.monotonic() - 25.0,
                "_matched_notional_usd": 0.0,
            },
            0.994,
            0.940,
            0.996,
            0.008,
            0.001,
            True,
            False,
            0,
            150.0,
            15.0,
            now_t + 1800.0,
            None,
        )
        self.assertEqual(act_dust, "BURIED")
        self.assertEqual(rsn_dust, "dead_book_zero_asks_fast_rotate")

        act_rp, px_rp, _, _ = eval_sll_live_book_poll(
            {"bids": [{"price": 0.001, "size": 50.0}], "asks": []},
            {"bids": [{"price": 0.995, "size": 40.0}], "asks": [{"price": 0.999, "size": 40.0}], "minimum_tick_size": "0.001"},
            {
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "p_model": 1.0,
                "min_maker_edge": 0.003,
                "_max_outbid_repegs": 3,
                "_fast_rotate_extra_repegs": 5,
            },
            0.994,
            0.940,
            0.996,
            0.008,
            0.001,
            True,
            False,
            4,  # Exceeds legacy 3 but allowed under 3 + 5 = 8!
            150.0,
            15.0,
            now_t + 1800.0,
            None,
        )
        self.assertEqual(act_rp, "REPEG")
        self.assertAlmostEqual(px_rp, 0.996, places=4)

        # $45 queue ahead (>= $35 subcent whale threshold) jumps queue in 5s
        cand_wq = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 1.0,
            "min_maker_edge": 0.004,
            "_posted_notional_usd": 19.0,
            "_init_l1_q_usd": 65.0,  # ahead_q = 46.0 >= 35.0!
            "_whale_q_since_mono": time.monotonic() - 6.0,
        }
        act_wq, px_wq, _, rsn_wq = eval_sll_live_book_poll(
            {"bids": [{"price": 0.001, "size": 50.0}], "asks": []},
            {"bids": [{"price": 0.994, "size": 65.4}], "asks": [{"price": 0.999, "size": 50.0}], "minimum_tick_size": "0.001"},
            cand_wq,
            0.994,
            0.940,
            0.996,
            0.008,
            0.001,
            True,
            False,
            0,
            150.0,
            15.0,
            now_t + 1800.0,
            None,
        )
        self.assertEqual(act_wq, "REPEG")
        self.assertAlmostEqual(px_wq, 0.995, places=4)
        self.assertIn("whale_queue_ahead", rsn_wq)

        # Explicit 0.01 book tick size must NEVER allow stale 0.001 tk_wf to emit a subcent price (HTTP 400 prevention)
        veto_f, _, px_f, _, tk_out = eval_sll_fresh_book_and_peg(
            {"bids": [{"price": 0.99, "size": 50.0}], "asks": [{"price": 1.00, "size": 50.0}], "minimum_tick_size": "0.01"},
            {"bids": [{"price": 0.002, "size": 50.0}], "asks": []},
            {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0, "min_maker_edge": 0.004},
            0.990,
            0.940,
            0.996,
            0.008,
            27.15,
            0.001,  # Stale subcent input overridden by authoritative book tick 0.01!
            True,
            True,
            False,
            False,
            0,
            150.0,
        )
        self.assertIsNone(veto_f)
        self.assertAlmostEqual(tk_out, 0.01, places=4)
        self.assertAlmostEqual(px_f, 0.99, places=4)

    def test_05_resolve_sll_effective_max_bid_px_0998_clinch_vs_0996_proposed(self) -> None:
        rb = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_fast_clinch_zerofee_max_bid_px": 0.998,
            "bond1_fast_clinch_zerofee_taker_sweep": True,
        }
        # Generic BOND1 proposed without deterministic_clinch_verified stays at 0.996 (preserves test_v82!)
        proposed_cand = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "umaResolutionStatus": "proposed",
            "leg_a_fee_rate": 0.0,
            "rem_sec": 1800.0,
        }
        self.assertAlmostEqual(resolve_sll_effective_max_bid_px(proposed_cand, rb, collat_usd=263.94), 0.996, places=4)

        # Verified 0%-fee <= 4h deterministic clinch unlocks 0.998 on both Maker & Taker sweep
        clinch_cand = {
            "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "deterministic_clinch_verified": True,
            "leg_a_fee_rate": 0.0,
            "rem_sec": 1800.0,
        }
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(clinch_cand, rb, collat_usd=263.94, for_taker_sweep=False), 0.998, places=4
        )
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(clinch_cand, rb, collat_usd=263.94, for_taker_sweep=True), 0.998, places=4
        )

        # Fee-bearing, feeRateBps>0, unverified feesEnabled=True, disputed UMA (D-001), or >4h TTE falls back strictly to 0.996
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(dict(clinch_cand, leg_a_fee_rate=0.072), rb, collat_usd=263.94),
            0.996,
            places=4,
        )
        no_rate_cand = {k: v for k, v in clinch_cand.items() if k not in {"leg_a_fee_rate", "fee_rate"}}
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(dict(no_rate_cand, feeRateBps=200), rb, collat_usd=263.94),
            0.996,
            places=4,
        )
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(dict(no_rate_cand, feesEnabled=True), rb, collat_usd=263.94),
            0.996,
            places=4,
        )
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(
                dict(clinch_cand, umaResolutionStatus="disputed"),
                rb,
                collat_usd=263.94,
                for_taker_sweep=True,
            ),
            0.996,
            places=4,
        )
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(dict(clinch_cand, rem_sec=28800.0), rb, collat_usd=263.94),
            0.996,
            places=4,
        )

    def test_06_ws_c1_25bps_unlock_lp2a_reserve_fix_and_wprune1_dual_source_stamp(self) -> None:
        now_f = time.time()

        # 1. WS C1 honors configurable 25 bps edge & 10-share minimum depth on live unmocked harvester
        snap_c1 = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot)
        snap_c1.setdefault("riskless_boxes", {})["enable_internal_c1_ws_scanner"] = True
        snap_c1["riskless_boxes"]["c1_ws_live_min_net_edge_bps"] = 25.0
        snap_c1["riskless_boxes"]["c1_parallel_fok_min_depth_mult"] = 2.0
        snap_c1["riskless_boxes"]["zerofee1_min_net_edge_bps"] = 12.0
        snap_c1["riskless_boxes"]["paused_riskless_sleeves"] = []

        harv_c1 = SimpleNamespace(
            dry_run=False,
            executor=_DummyLiveExecutor(),
            live_bankroll=263.94,
            _last_known_collateral=263.94,
            _c1_pair_by_tok={
                "tok_yes_c1": {
                    "market_id": "998877",
                    "condition_id": "0x" + "aa" * 32,
                    "asset": "WEATHER",
                    "event_id": "ev_c1_25bps",
                    "tok_a": "tok_yes_c1",
                    "tok_b": "tok_no_c1",
                    "side_a": "YES",
                    "side_b": "NO",
                    "label_a": "YES",
                    "label_b": "NO",
                    "neg_risk": False,
                    "expiry_ts": now_f + 900.0,
                    "pair_dedupe_key": "C1_PAIR_998877",
                }
            },
            get_reconciled_equity_usd=lambda: 263.94,
            active_positions={},
            pending_entry_intents={},
            _seen_d1_box_keys={},
            _box_last_close_ts={},
        )
        bk_y = {"bids": [{"price": 0.495, "size": 25.0}], "asks": [{"price": 0.4985, "size": 10.0}]}
        bk_n = {"bids": [{"price": 0.495, "size": 25.0}], "asks": [{"price": 0.4985, "size": 10.0}]}
        with mock.patch.object(
            type(GLOBAL_GOVERNANCE_MANAGER),
            "snapshot",
            new_callable=mock.PropertyMock,
            return_value=snap_c1,
        ):
            hit_c1 = eval_ws_c1_complete_set_impl(harv_c1, "tok_yes_c1", bk_tok=bk_y, bk_other=bk_n, now_ts=now_f)
        self.assertIsNotNone(hit_c1)
        assert hit_c1 is not None
        self.assertAlmostEqual(hit_c1["expected_edge_bps"], 30.0, places=2)

        # 2. LP_2A deploys $50 when collat=$131.94 & rec_nav=$263.94 (50% parked in makers; previously starved!)
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "v8_lp_cover_floor_candidates.json"
            cand_p.write_text(
                json.dumps(
                    {
                        "generated_ts": now_f,
                        "candidates": [
                            {
                                "market_id": "910555",
                                "event_id": "ev_lp2a_50",
                                "condition_id": "0x" + "55" * 32,
                                "yes_token_id": "9105551",
                                "no_token_id": "9105552",
                                "neg_risk": False,
                                "uma_status": "none",
                                "end_ts": now_f + 86400.0,
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "a_yes": 0.51,
                                "ask_yes_px": 0.51,
                                "a_no": 0.51,
                                "ask_no_px": 0.51,
                                "tick_size": 0.001,
                                "min_order_size": 5.0,
                                "our_quote_shares": 50.0,
                                "rewards_min_size": 50.0,
                                "rewards_max_spread_cents": 3.0,
                                "daily_pool_usd": 180.0,
                                "holding_rewards_enabled": True,
                                "fee_rate": 0.0,
                                "fee_exponent": 1.0,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(td) / "orders.jsonl"))
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: {
                "success": True,
                "shares": sh,
                "tx_hash": "0xsplit_lp2a_v83",
            }
            books = {
                "9105551": {"_ws_ts": now_f - 0.3, "bids": [{"price": "0.495", "size": "150"}], "asks": [{"price": "0.505", "size": "150"}]},
                "9105552": {"_ws_ts": now_f - 0.3, "bids": [{"price": "0.495", "size": "150"}], "asks": [{"price": "0.505", "size": "150"}]},
            }
            ex.get_market_book = lambda tid: books[str(tid)]
            harv_lp = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={
                    "other_pos_888": {
                        "market_id": "888111",
                        "event_id": "ev_other_888",
                        "status": "POSITION_CONFIRMED",
                        "notional_usd": 132.0,
                    }
                },
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=131.94,
                _v8_lp_2a_candidates_path=str(cand_p),
                get_reconciled_equity_usd=lambda: 263.94,
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
            )
            lp_res = step_v8_lp_2a_cover_floor_orchestrator(harv_lp, now_ts=now_f)
            self.assertIsNotNone(lp_res["entered"], f"Expected LP_2A entry, got {lp_res}")
            self.assertEqual(lp_res["entered"]["entry_shares"], 50.0)
            self.assertGreaterEqual(harv_lp._last_known_collateral, 65.98)  # >= 25% fast-arb reserve intact!

            # 3. emit_wprune_clinch_watch_if_allowed stamps dual_source_wu_metar_verified=False when omitted on weather
            c_wx = {
                "box_id": "CLINCH_WS_WPRUNE_9911",
                "box_type": "CLINCH_WATCHLIST_REG",
                "sleeve_source": "W_PRUNE1_DEAD_NO_BOND",
                "leg_a_market_id": "991122",
            }
            with (
                mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(False, snap_c1)),
                mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_c1),
                mock.patch("src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand", return_value=True),
            ):
                emit_wprune_clinch_watch_if_allowed(SimpleNamespace(), c_wx, cand_p, cand_p)
            self.assertIs(c_wx["dual_source_wu_metar_verified"], False)

    def test_07_order_sizing_experiments_scale_263_94_machine_gun_benchmark(self) -> None:
        bench = evaluate_scale_machine_gun_utilization(263.941518, active_passing_events=7)
        self.assertAlmostEqual(bench["d007_15pct_event_cap_usd"], 39.59, places=2)
        self.assertAlmostEqual(bench["baseline_fanout_clip_usd"], 19.12, delta=0.05)
        self.assertGreater(bench["scarcity_clip_usd"], bench["baseline_fanout_clip_usd"])
        self.assertLessEqual(bench["scarcity_clip_usd"], bench["d007_15pct_event_cap_usd"])
        self.assertGreater(bench["scarcity_deployed_usd"], bench["baseline_deployed_usd"])
        self.assertLess(bench["scarcity_idle_pct"], bench["baseline_idle_pct"])

        sc_map = {r["scenario"]: r for r in bench["scenarios"]}
        # F14 / R3: VM infra cost removed (infra_daily_cost_usd == 0.0 -> clears_infra_hurdle True for positive gross)
        self.assertEqual(bench["infra_daily_cost_usd"], 0.0)
        self.assertTrue(sc_map["baseline_fanout_dead_book_1.61pct"]["clears_infra_hurdle"])
        self.assertGreater(
            sc_map["scarcity_topup_two_sided_6pct_plus_clinch"]["total_daily_gross_usd"],
            sc_map["baseline_fanout_dead_book_1.61pct"]["total_daily_gross_usd"] * 5.0,
        )
        self.assertTrue(sc_map["scarcity_plus_c1_lp2a_multi_engine"]["clears_infra_hurdle"])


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
