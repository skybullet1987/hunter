"""
DOMINUS v8.0 — Comprehensive Unit Test Suite (`tests/test_v8_profit_maximization_engines.py`).

Pure Python `3.12` stdlib `unittest.TestCase` suite (`0` external runner dependencies; `< 30 MiB` RSS).
Covers all 6 `v8` engines, `D-001` / `D-005` / `D-007` / `§7.1a` governance invariants, Protocol-V2
share-haircut fee asymmetry, strict 64-hex `negRiskMarketID` partition guards, cross-oracle traps,
temporal survival reversal traps, and `scripts/scan_v8_live_profit_opportunities.py` offline fixtures.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import scripts.scan_v8_live_profit_opportunities as _scan_mod
from scripts.scan_v8_live_profit_opportunities import analyze_v8_universe, main as run_scanner_cli
from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.universal_arb_verifier import OpportunityClass
from src.polymarket_research.v8_profit_maximization_engines import (
    V8MarketDescriptor,
    V8NegRiskOutcomeInput,
    V8NormalizedBook,
    check_v8_market_safety_guard,
    classify_temporal_monotonicity_mode,
    compute_polymarket_q_min,
    compute_polymarket_quadratic_spread_score,
    compute_public_l2_competing_pool_upper_bound,
    compute_v2_haircut_asymmetry_savings_per_share,
    compute_v8_reconciled_concentration_cap_usd,
    compute_vm_hurdle_bps_per_hr,
    evaluate_binary_flash_split_overround,
    evaluate_binary_synth_acquisition_route,
    evaluate_closed_negrisk_convert_acquisition,
    evaluate_closed_negrisk_flash_overround,
    evaluate_lp_reward_and_rebate_market,
    evaluate_negrisk_post_clinch_convert_recycler,
    evaluate_open_carry_0999_instant_recycle,
    normalize_l2_book,
    optimize_post_clinch_queue_jump_and_recycle,
    scan_event_v8_structural_boxes,
    upgrade_two_leg_box_with_synth_routing,
    verify_closed_intact_negrisk_slate,
    verify_same_oracle_compatibility,
)

VALID_NR_ID_A = "0x" + ("a1" * 32)
VALID_NR_ID_B = "0x" + ("b2" * 32)


def _fee(rate: float = 0.0, exponent: float = 1.0, rebate: float = 0.0, fee_type: str = "zero_fee") -> FeeScheduleSpec:
    return FeeScheduleSpec(
        fees_enabled=bool(rate > 0.0),
        fee_type=fee_type if rate > 0.0 else "zero_fee",
        rate=rate,
        exponent=exponent,
        rebate_rate=rebate,
        taker_only=True,
    )


def _book(
    bids: list[tuple[float, float]],
    asks: list[tuple[float, float]],
    *,
    token_id: str = "tok",
    tick_size: float | None = None,
    min_order_size: float = 5.0,
) -> V8NormalizedBook:
    return normalize_l2_book(
        {
            "asset_id": token_id,
            "bids": [{"price": str(p), "size": str(s)} for p, s in bids],
            "asks": [{"price": str(p), "size": str(s)} for p, s in asks],
            "min_order_size": min_order_size,
        },
        token_id=token_id,
        explicit_tick_size=tick_size,
        min_order_size=min_order_size,
    )


def _nr_outcome(
    mid: str,
    label: str,
    yes_bids: list[tuple[float, float]],
    yes_asks: list[tuple[float, float]],
    no_bids: list[tuple[float, float]],
    no_asks: list[tuple[float, float]],
    *,
    fee_spec: FeeScheduleSpec | None = None,
    nr_id: str = VALID_NR_ID_A,
    nr_aug: bool = False,
    nr_other_flag: bool = False,
    is_placeholder: bool = False,
    is_other: bool = False,
    is_closed: bool = False,
    uma_status: str = "",
) -> V8NegRiskOutcomeInput:
    fs = fee_spec or _fee(0.0)
    return V8NegRiskOutcomeInput(
        market_id=mid,
        condition_id=f"0xcond_{mid}",
        label=label,
        yes_token_id=f"{mid}_y",
        no_token_id=f"{mid}_n",
        yes_book=_book(yes_bids, yes_asks, token_id=f"{mid}_y"),
        no_book=_book(no_bids, no_asks, token_id=f"{mid}_n"),
        fee_spec=fs,
        neg_risk_market_id=nr_id,
        neg_risk_augmented=nr_aug,
        enable_neg_risk_other=nr_other_flag,
        is_placeholder=is_placeholder,
        is_other=is_other,
        is_closed=is_closed,
        uma_status=uma_status,
    )


class TestV8SafetyAndBookNormalization(unittest.TestCase):
    """Tests L2 `/books` worst-to-best sorting, tick inference, `D-001`, and `§7.1a` sizing."""

    def test_01_normalize_l2_book_reverses_raw_clob_ascending_bids_and_descending_asks(self) -> None:
        raw_clob = {
            "asset_id": "tok_raw",
            "bids": [
                {"price": "0.01", "size": "500"},
                {"price": "0.42", "size": "80"},
                {"price": "0.48", "size": "25"},
                {"price": "0.00", "size": "100"},  # invalid boundary filtered
            ],
            "asks": [
                {"price": "0.99", "size": "500"},
                {"price": "0.55", "size": "40"},
                {"price": "0.51", "size": "30"},
                {"price": "1.00", "size": "99"},   # invalid boundary filtered
            ],
        }
        bk = normalize_l2_book(raw_clob)
        self.assertEqual(bk.best_bid, 0.48)
        self.assertEqual(bk.best_ask, 0.51)
        self.assertEqual([p for p, _ in bk.bids], [0.48, 0.42, 0.01])
        self.assertEqual([p for p, _ in bk.asks], [0.51, 0.55, 0.99])
        self.assertAlmostEqual(bk.midpoint or 0.0, 0.495, places=6)
        self.assertEqual(bk.tick_size, 0.01)

    def test_02_normalize_l2_book_infers_fine_0001_tick_in_extreme_tail(self) -> None:
        bk = _book([(0.992, 100.0)], [(0.995, 50.0)], tick_size=0.01)
        # Above 0.96, Polymarket tick regime narrows to 0.001 unless coarse pre-flip explicitly kept
        self.assertEqual(bk.tick_size, 0.001)

    def test_03_d001_kmia_and_disputed_safety_guard_blocks_all_frozen_targets(self) -> None:
        ok_6707503, rsn_1 = check_v8_market_safety_guard(market_ids=("6707503",))
        self.assertFalse(ok_6707503)
        self.assertIn("D001_FROZEN_KMIA_MARKET_BLOCKED", rsn_1)

        ok_6707502, rsn_2 = check_v8_market_safety_guard(market_ids=("6707502",))
        self.assertFalse(ok_6707502)
        self.assertIn("6707502", rsn_2)

        ok_trd, rsn_3 = check_v8_market_safety_guard(trade_ids=("WS_SNIPE_Miami_KMIA_242960",))
        self.assertFalse(ok_trd)
        self.assertIn("D001_FROZEN_KMIA_POSITION_BLOCKED", rsn_3)

        ok_disp, rsn_4 = check_v8_market_safety_guard(market_ids=("999999",), uma_statuses=("disputed",))
        self.assertFalse(ok_disp)
        self.assertEqual(rsn_4, "D001_UMA_DISPUTED_STATUS_BLOCKED")

        ok_clean, _ = check_v8_market_safety_guard(market_ids=("888888",), uma_statuses=("proposed",))
        self.assertTrue(ok_clean)

    def test_04_reconciled_nav_concentration_cap_uses_49_floor_nav_never_book_equity(self) -> None:
        cap_single = compute_v8_reconciled_concentration_cap_usd(49.12, is_two_leg_opposing_box=False)
        cap_box = compute_v8_reconciled_concentration_cap_usd(49.12, is_two_leg_opposing_box=True)
        self.assertAlmostEqual(cap_single, 7.368, places=4)
        self.assertAlmostEqual(cap_box, 12.28, places=4)
        cap_rem = compute_v8_reconciled_concentration_cap_usd(
            49.12, is_two_leg_opposing_box=False, existing_event_exposure_usd=5.00
        )
        self.assertAlmostEqual(cap_rem, 2.368, places=4)
        self.assertEqual(compute_vm_hurdle_bps_per_hr(49.12), 0.0)


class TestEngine1SynthSplitAndConvertRouter(unittest.TestCase):
    """Tests `SYNTH_SPLIT_ROUTER` V2 haircut asymmetry, box upgrades, and closed NegRisk convert."""

    def test_05_v2_haircut_asymmetry_theorem_exact_closed_form(self) -> None:
        # At p = 0.50 on crypto_15_min (r=0.25, exp=2): f(0.5) = 0.25 * 0.25^2 = 0.015625
        # Savings = f^2 / (0.5 - f) = 0.000244140625 / 0.484375 = 0.00050403 (+5.04 bps/sh)
        sav = compute_v2_haircut_asymmetry_savings_per_share(0.50, fee_rate=0.25, fee_exponent=2.0)
        self.assertAlmostEqual(sav, (0.015625 ** 2) / (0.50 - 0.015625), places=7)

        # Verify against full L2 route quote when ask(YES)=0.50 and bid(NO)=0.50!
        f_c15 = _fee(0.25, 2.0, 0.20, "crypto_15_min")
        y_bk = _book([(0.49, 100.0)], [(0.50, 100.0)])
        n_bk = _book([(0.50, 100.0)], [(0.51, 100.0)])
        rq = evaluate_binary_synth_acquisition_route(
            market_id="m_asym",
            target_side="YES",
            target_book=y_bk,
            opp_book=n_bk,
            fee_spec=f_c15,
            shares=20.0,
        )
        self.assertEqual(rq.recommended_route, "SYNTH_SPLIT_SELL")
        self.assertTrue(rq.integer_shares_preserved)
        self.assertAlmostEqual(rq.savings_per_share, sav, places=5)
        self.assertGreater(rq.direct_gross_shares_needed or 0.0, 20.5)

    def test_06_upgrade_two_leg_box_flips_sub_hurdle_box_into_live_positive(self) -> None:
        # Leg A: ask(YES)=0.49, bid(NO)=0.53 (wide ask, strong opposite bid!)
        # Leg B: ask(NO)=0.52, bid(YES)=0.50
        # Direct cost = 0.49 + 0.52 = $1.010 (-100 bps LOSS!)
        # Synth cost  = (1 - 0.53) + (1 - 0.50) = 0.47 + 0.50 = $0.970 (+300 bps RISK-FREE PROFIT!)
        zero = _fee(0.0)
        la_yes = _book([(0.46, 50.0)], [(0.49, 50.0)])
        la_no = _book([(0.53, 50.0)], [(0.55, 50.0)])
        lb_no = _book([(0.49, 50.0)], [(0.52, 50.0)])
        lb_yes = _book([(0.50, 50.0)], [(0.53, 50.0)])

        plan = upgrade_two_leg_box_with_synth_routing(
            box_id="BOX_FLIP_1",
            leg_a_market_id="m_a",
            leg_a_side="YES",
            leg_a_target_book=la_yes,
            leg_a_opp_book=la_no,
            leg_a_fee=zero,
            leg_b_market_id="m_b",
            leg_b_side="NO",
            leg_b_target_book=lb_no,
            leg_b_opp_book=lb_yes,
            leg_b_fee=zero,
            shares=10.0,
            min_net_edge_per_share=0.004,
            reconciled_nav_usd=49.12,
        )
        self.assertAlmostEqual(plan.direct_box_unit_cost or 0.0, 1.01, places=5)
        self.assertAlmostEqual(plan.routed_box_unit_cost, 0.97, places=5)
        self.assertTrue(plan.turned_sub_hurdle_into_positive)
        self.assertTrue(plan.live_eligible)
        self.assertAlmostEqual(plan.executable_net_floor_usd, 0.30, places=5)

    def test_07_closed_negrisk_n3_convert_is_d007_live_eligible_below_500_nav(self) -> None:
        # 3-way match: Home / Draw / Away. Draw YES ask is thin at 0.29, while NO(Home)=0.42 & NO(Away)=0.81
        # Convert 2 NOs -> $1.00 cash + YES(Draw): synth cost = (0.42 + 0.81) - 1.00 = $0.23 vs $0.29 (+600 bps savings!)
        outs = [
            _nr_outcome("m_home", "Home", [(0.56, 50)], [(0.59, 50)], [(0.40, 50)], [(0.42, 50)]),
            _nr_outcome("m_draw", "Draw", [(0.24, 50)], [(0.29, 50)], [(0.70, 50)], [(0.75, 50)]),
            _nr_outcome("m_away", "Away", [(0.17, 50)], [(0.20, 50)], [(0.79, 50)], [(0.81, 50)]),
        ]
        quotes = evaluate_closed_negrisk_convert_acquisition(
            event_id="ev_3way",
            outcomes=outs,
            shares=10.0,
            reconciled_nav_usd=49.12,
        )
        draw_q = [q for q in quotes if q.target_market_id == "m_draw"]
        self.assertEqual(len(draw_q), 1)
        self.assertEqual(draw_q[0].clob_buy_legs_count, 2)
        self.assertTrue(draw_q[0].d007_live_eligible_at_nav)
        self.assertAlmostEqual(draw_q[0].synth_convert_yes_unit_cost, 0.23, places=5)
        self.assertAlmostEqual(draw_q[0].savings_bps, 600.0, places=2)
        # Moreover, bid(YES_Draw)=0.24 > synth_cost=0.23 -> +$0.01/sh instant roundtrip arbitrage!
        self.assertAlmostEqual(draw_q[0].instant_roundtrip_net_arb_per_share, 0.01, places=5)

    def test_08_closed_negrisk_n4_convert_quarantined_below_500_nav_under_d007(self) -> None:
        outs = [
            _nr_outcome("m1", "Opt 1", [(0.20, 50)], [(0.30, 50)], [(0.70, 50)], [(0.74, 50)]),
            _nr_outcome("m2", "Opt 2", [(0.20, 50)], [(0.26, 50)], [(0.72, 50)], [(0.75, 50)]),
            _nr_outcome("m3", "Opt 3", [(0.20, 50)], [(0.26, 50)], [(0.72, 50)], [(0.75, 50)]),
            _nr_outcome("m4", "Opt 4", [(0.20, 50)], [(0.26, 50)], [(0.72, 50)], [(0.75, 50)]),
        ]
        quotes = evaluate_closed_negrisk_convert_acquisition(
            event_id="ev_4way",
            outcomes=outs,
            shares=10.0,
            reconciled_nav_usd=49.12,
        )
        self.assertTrue(len(quotes) >= 1)
        self.assertEqual(quotes[0].clob_buy_legs_count, 3)
        self.assertFalse(quotes[0].d007_live_eligible_at_nav)
        self.assertEqual(quotes[0].block_reason, "D007_MULTILEG_3PLUS_QUARANTINED_BELOW_500_NAV")


class TestEngine2LPRewardsAndHolding(unittest.TestCase):
    """Tests `LP_REWARD_ARB` scoring, Public-L2 pool bound, and `D-005` principal-floor separation."""

    def test_09_quadratic_spread_and_tail_two_sided_q_min_rules(self) -> None:
        # At v=0.04, s=0.01, size=100 -> ((0.04-0.01)/0.04)^2 * 100 = 56.25
        sc = compute_polymarket_quadratic_spread_score(0.01, 0.04, 100.0, 20.0)
        self.assertAlmostEqual(sc, 56.25, places=5)
        self.assertEqual(compute_polymarket_quadratic_spread_score(0.04, 0.04, 100.0, 20.0), 0.0)
        self.assertEqual(compute_polymarket_quadratic_spread_score(0.01, 0.04, 15.0, 20.0), 0.0)

        # Midzone [0.10, 0.90]: single-sided gets Q / 3
        self.assertAlmostEqual(compute_polymarket_q_min(90.0, 0.0, 0.50), 30.0, places=5)
        # Tail (> 0.90 or < 0.10): single-sided gets STRICTLY 0.0!
        self.assertEqual(compute_polymarket_q_min(90.0, 0.0, 0.96), 0.0)
        self.assertEqual(compute_polymarket_q_min(90.0, 0.0, 0.05), 0.0)
        self.assertAlmostEqual(compute_polymarket_q_min(90.0, 45.0, 0.96), 45.0, places=5)

    def test_10_public_l2_competing_pool_upper_bound_dominates_any_maker_partition(self) -> None:
        rng = random.Random(20261115)
        for mid in (0.48, 0.95):
            makers_bids: list[tuple[float, float]] = []
            makers_asks: list[tuple[float, float]] = []
            true_q_sum = 0.0
            v = 0.04
            for _ in range(12):
                # Each synthetic maker chooses 0, 1, or 2 sides
                b_sz = rng.choice([0.0, 25.0, 60.0])
                a_sz = rng.choice([0.0, 25.0, 60.0])
                b_off = rng.uniform(0.005, 0.035)
                a_off = rng.uniform(0.005, 0.035)
                q1 = compute_polymarket_quadratic_spread_score(b_off, v, b_sz, 1.0) if b_sz > 0 else 0.0
                q2 = compute_polymarket_quadratic_spread_score(a_off, v, a_sz, 1.0) if a_sz > 0 else 0.0
                true_q_sum += compute_polymarket_q_min(q1, q2, mid)
                if b_sz > 0:
                    makers_bids.append((round(mid - b_off, 4), b_sz))
                if a_sz > 0 and mid + a_off < 1.0:
                    makers_asks.append((round(mid + a_off, 4), a_sz))

            bk = _book(makers_bids, makers_asks)
            ub = compute_public_l2_competing_pool_upper_bound(bk, max_spread=v, midpoint=mid)
            self.assertGreaterEqual(ub + 1e-4, true_q_sum)

    def test_11_post_clinch_tail_lock_class_a_with_held_basis_vs_class_b_fresh_split(self) -> None:
        y_bk = _book([(0.993, 40.0)], [(0.999, 40.0)], tick_size=0.001)
        n_bk = _book([(0.001, 40.0)], [(0.007, 40.0)], tick_size=0.001)

        # Held winner inventory acquired at $0.994 <= $0.999 -> strictly 0-loss ex-rewards (`CLASS_A`)!
        ev_held = evaluate_lp_reward_and_rebate_market(
            market_id="m_tail_ok",
            condition_id="0x111",
            yes_book=y_bk,
            no_book=n_bk,
            fee_spec=_fee(0.0),
            daily_pool_usd=50.0,
            rewards_min_size=5.0,
            rewards_max_spread_cents=2.0,
            holding_rewards_enabled=True,
            is_post_clinch_locked=True,
            clinched_winner_side="YES",
            held_winner_basis_px=0.994,
        )
        assert ev_held is not None
        self.assertEqual(ev_held.opportunity_class, OpportunityClass.CLASS_A.value)
        self.assertTrue(ev_held.live_riskless_eligible)
        self.assertGreaterEqual(ev_held.worst_case_single_fill_pnl_per_share, 0.0049)

        # Fresh $1.00 split (`held_winner_basis_px=None` -> 1.000) sold @ 0.999 has -0.001/sh ex-reward floor -> `CLASS_B`!
        ev_split = evaluate_lp_reward_and_rebate_market(
            market_id="m_tail_split",
            condition_id="0x111",
            yes_book=y_bk,
            no_book=n_bk,
            fee_spec=_fee(0.0),
            daily_pool_usd=50.0,
            rewards_min_size=5.0,
            rewards_max_spread_cents=2.0,
            holding_rewards_enabled=True,
            is_post_clinch_locked=True,
            clinched_winner_side="YES",
            held_winner_basis_px=None,
        )
        assert ev_split is not None
        self.assertEqual(ev_split.opportunity_class, OpportunityClass.CLASS_B.value)
        self.assertFalse(ev_split.live_riskless_eligible)
        self.assertAlmostEqual(ev_split.worst_case_single_fill_pnl_per_share, -0.001, places=5)

    def test_12_unhedged_midbook_rewards_marked_class_c_and_live_ineligible(self) -> None:
        y_bk = _book([(0.42, 100.0)], [(0.58, 100.0)])
        n_bk = _book([(0.42, 100.0)], [(0.58, 100.0)])
        ev_mid = evaluate_lp_reward_and_rebate_market(
            market_id="m_mid_wide",
            condition_id="0x222",
            yes_book=y_bk,
            no_book=n_bk,
            fee_spec=_fee(0.0),
            daily_pool_usd=100.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=4.0,
            is_post_clinch_locked=False,
        )
        assert ev_mid is not None
        self.assertEqual(ev_mid.mode, "LP_2A_UNHEDGED_MIDBOOK_SHADOW")
        self.assertEqual(ev_mid.opportunity_class, OpportunityClass.CLASS_C.value)
        self.assertFalse(ev_mid.live_riskless_eligible)
        self.assertLess(ev_mid.worst_case_single_fill_pnl_per_share, -0.03)


class TestEngine3FlashOverroundAndNegRiskPartitionGuards(unittest.TestCase):
    """Tests `OVERROUND_SPLIT_ARB` multi-rung L2 optimization and strict NegRisk slate traps."""

    def test_13_binary_flash_split_overround_selects_optimal_l2_rung_clip(self) -> None:
        # Rung 1 (8 sh): bid_yes=0.53 + bid_no=0.51 = $1.04 (+4c/sh -> +$0.32 on 8 sh)
        # Rung 2 (10 sh): bid_yes=0.45 + bid_no=0.45 = $0.90 (-10c/sh marginal -> erodes profit if oversized!)
        y_bk = _book([(0.53, 8.0), (0.45, 20.0)], [(0.56, 20.0)])
        n_bk = _book([(0.51, 8.0), (0.45, 20.0)], [(0.54, 20.0)])
        opp = evaluate_binary_flash_split_overround(
            market_id="m_ovr",
            condition_id="0xabc123456789",
            yes_book=y_bk,
            no_book=n_bk,
            fee_spec=_fee(0.0),
            max_budget_usd=12.28,
        )
        assert opp is not None
        self.assertEqual(opp.optimal_shares, 8.0)
        self.assertAlmostEqual(opp.executable_net_profit_usd, 0.32, places=5)
        self.assertTrue(opp.live_eligible_at_nav)
        self.assertGreater(opp.velocity_bps_per_hr, 50_000.0)

    def test_14_binary_flash_split_overround_blocks_false_arb_eaten_by_taker_fees(self) -> None:
        # Gross bid sum = 0.505 + 0.505 = 1.010 (+1c), but crypto_15_min fee = ~1.56c/leg -> net LOSS!
        f_c15 = _fee(0.25, 2.0, 0.20, "crypto_15_min")
        y_bk = _book([(0.505, 20.0)], [(0.52, 20.0)])
        n_bk = _book([(0.505, 20.0)], [(0.52, 20.0)])
        opp = evaluate_binary_flash_split_overround(
            market_id="m_fee_trap",
            condition_id="0xdef",
            yes_book=y_bk,
            no_book=n_bk,
            fee_spec=f_c15,
            max_budget_usd=12.28,
        )
        self.assertIsNone(opp)

    def test_15_verify_closed_intact_negrisk_slate_blocks_every_partition_hazard(self) -> None:
        base_outs = [
            _nr_outcome("m1", "Team A", [(0.4, 20)], [(0.5, 20)], [(0.5, 20)], [(0.6, 20)]),
            _nr_outcome("m2", "Draw", [(0.3, 20)], [(0.4, 20)], [(0.6, 20)], [(0.7, 20)]),
            _nr_outcome("m3", "Team B", [(0.3, 20)], [(0.4, 20)], [(0.6, 20)], [(0.7, 20)]),
        ]
        ok_good, _ = verify_closed_intact_negrisk_slate(base_outs, event_neg_risk=True, event_neg_risk_augmented=False)
        self.assertTrue(ok_good)

        # 1. Event-level negRiskAugmented == True
        ok_aug, r1 = verify_closed_intact_negrisk_slate(base_outs, event_neg_risk=True, event_neg_risk_augmented=True)
        self.assertFalse(ok_aug)
        self.assertEqual(r1, "NEGRISK_AUGMENTED_PARTITION_TRAP_BLOCKED")

        # 2. Market-level negRiskAugmented / enableNegRiskOther
        m_aug = [base_outs[0], base_outs[1], _nr_outcome("m3", "Team B", [(0.3, 20)], [(0.4, 20)], [(0.6, 20)], [(0.7, 20)], nr_aug=True)]
        ok_maug, r2 = verify_closed_intact_negrisk_slate(m_aug, event_neg_risk=True, event_neg_risk_augmented=False)
        self.assertFalse(ok_maug)
        self.assertIn("MARKET_LEVEL_NEGRISK_AUGMENTED_BLOCKED", r2)

        # 3. Missing / event_id fallback instead of 64-hex `negRiskMarketID`
        bad_id = [_nr_outcome("m1", "A", [(0.3, 20)], [(0.4, 20)], [(0.6, 20)], [(0.7, 20)], nr_id="event_12345")] * 3
        ok_hex, r3 = verify_closed_intact_negrisk_slate(bad_id, event_neg_risk=True, event_neg_risk_augmented=False)
        self.assertFalse(ok_hex)
        self.assertIn("MISSING_OR_NON_HEX64_NEGRISK_MARKET_ID", r3)

        # 4. Mismatched `negRiskMarketID`s inside same Gamma event
        mixed_id = [base_outs[0], base_outs[1], _nr_outcome("m3", "Team B", [(0.3, 20)], [(0.4, 20)], [(0.6, 20)], [(0.7, 20)], nr_id=VALID_NR_ID_B)]
        ok_mix, r4 = verify_closed_intact_negrisk_slate(mixed_id, event_neg_risk=True, event_neg_risk_augmented=False)
        self.assertFalse(ok_mix)
        self.assertEqual(r4, "MISMATCHED_NEGRISK_MARKET_IDS_ACROSS_SLATE")

        # 5. Skipped unresolved sibling market (`skipped_unresolved_sibling_count > 0`)
        ok_skip, r5 = verify_closed_intact_negrisk_slate(
            base_outs, event_neg_risk=True, event_neg_risk_augmented=False, skipped_unresolved_sibling_count=1
        )
        self.assertFalse(ok_skip)
        self.assertIn("SKIPPED_UNRESOLVED_SIBLINGS_IN_SLATE", r5)

        # 6. Mutable `Other` outcome
        oth_outs = [base_outs[0], base_outs[1], _nr_outcome("m3", "Other", [(0.3, 20)], [(0.4, 20)], [(0.6, 20)], [(0.7, 20)])]
        ok_oth, r6 = verify_closed_intact_negrisk_slate(oth_outs, event_neg_risk=True, event_neg_risk_augmented=False)
        self.assertFalse(ok_oth)
        self.assertIn("OTHER", r6)

    def test_16_closed_negrisk_flash_overround_and_underround_d007_gating(self) -> None:
        outs_ovr = [
            _nr_outcome("m1", "Home", [(0.42, 20)], [(0.45, 20)], [(0.55, 20)], [(0.58, 20)]),
            _nr_outcome("m2", "Draw", [(0.33, 20)], [(0.36, 20)], [(0.64, 20)], [(0.67, 20)]),
            _nr_outcome("m3", "Away", [(0.29, 20)], [(0.32, 20)], [(0.68, 20)], [(0.71, 20)]),
        ]  # sum(bids) = 1.04 > 1.00!
        ovr = evaluate_closed_negrisk_flash_overround(
            event_id="ev_nr3",
            outcomes=outs_ovr,
            max_budget_usd=10.0,
            reconciled_nav_usd=49.12,
            safe_atomic_nr3_available=False,
        )
        assert ovr is not None
        self.assertEqual(ovr.arb_type, "NEGRISK_CLOSED_FLASH_OVERROUND")
        self.assertAlmostEqual(ovr.executable_net_profit_usd, 0.40, places=5)
        self.assertFalse(ovr.live_eligible_at_nav)  # Requires atomic Safe batch or >=$500 NAV cert
        self.assertIn("D007_NR3", ovr.block_reason)


class TestEngine4StructuralScanAndRuleTraps(unittest.TestCase):
    """Tests `V8_STRUCTURAL_SCAN` survival vs first-passage, cross-oracle, and sports corridors."""

    def test_17_temporal_survival_vs_first_passage_reversal_protection(self) -> None:
        m1, s1 = classify_temporal_monotonicity_mode("Israel x Iran ceasefire continues through November 30, 2026?")
        m2, s2 = classify_temporal_monotonicity_mode("Israel x Iran ceasefire continues through December 31, 2026?")
        self.assertEqual(m1, "SURVIVAL_PERSISTENCE")
        self.assertEqual(m2, "SURVIVAL_PERSISTENCE")
        self.assertEqual(s1, s2)

        fp1, f_s1 = classify_temporal_monotonicity_mode("Will Kraken IPO by March 31, 2027?")
        fp2, f_s2 = classify_temporal_monotonicity_mode("Will Kraken IPO by December 31, 2027?")
        self.assertEqual(fp1, "FIRST_PASSAGE_CUMULATIVE")
        self.assertEqual(fp2, "FIRST_PASSAGE_CUMULATIVE")
        self.assertEqual(f_s1, f_s2)

        # Disjoint calendar window (`in Q1` vs `in Q2`) MUST return NONE!
        dj_mode, _ = classify_temporal_monotonicity_mode("Will US enter recession in Q1 2027?")
        self.assertEqual(dj_mode, "NONE")

    def test_18_scan_event_v8_structural_boxes_builds_correct_survival_sides_yes_early_no_late(self) -> None:
        # Ceasefire continues through Nov 30 (early) vs Dec 31 (late):
        # Survive(Dec 31) => Survive(Nov 30) -> safe box MUST be YES(Nov 30) + NO(Dec 31)!
        mkts = [
            V8MarketDescriptor(
                event_id="ev_cease",
                market_id="m_nov",
                condition_id="0xc1",
                question="Israel x Iran ceasefire continues through November 30, 2026?",
                yes_book=_book([(0.60, 50)], [(0.62, 50)]),
                no_book=_book([(0.38, 50)], [(0.40, 50)]),
                fee_spec=_fee(0.0),
                end_ts=1796000000.0,
            ),
            V8MarketDescriptor(
                event_id="ev_cease",
                market_id="m_dec",
                condition_id="0xc2",
                question="Israel x Iran ceasefire continues through December 31, 2026?",
                yes_book=_book([(0.64, 50)], [(0.66, 50)]),  # Mispriced higher!
                no_book=_book([(0.34, 50)], [(0.36, 50)]),
                fee_spec=_fee(0.0),
                end_ts=1798678400.0,
            ),
        ]
        cands = scan_event_v8_structural_boxes(mkts, shares=10.0, now_ts=1794700000.0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].structure_type, "TEMPORAL_SURVIVAL_BOX")
        self.assertEqual(cands[0].leg_a_market_id, "m_nov")
        self.assertEqual(cands[0].leg_a_side, "YES")
        self.assertEqual(cands[0].leg_b_market_id, "m_dec")
        self.assertEqual(cands[0].leg_b_side, "NO")
        self.assertAlmostEqual(cands[0].route_plan.routed_box_unit_cost, 0.98, places=5)
        self.assertTrue(cands[0].route_plan.live_eligible)

    def test_19_cross_oracle_guard_blocks_1h_binance_crypto_but_allows_xau_chainlink_metals(self) -> None:
        ok_btc_bad, rsn = verify_same_oracle_compatibility(
            asset_a="BTC",
            asset_b="BTC",
            oracle_a="binance_spot_candle",
            oracle_b="chainlink_twap_60s",
            horizon_a="1h",
            horizon_b="15m",
        )
        self.assertFalse(ok_btc_bad)
        self.assertEqual(rsn, "CROSS_ORACLE_CRYPTO_1H_BINANCE_VS_CHAINLINK_TWAP_BLOCKED")

        ok_btc_good, _ = verify_same_oracle_compatibility(
            asset_a="BTC",
            asset_b="BTC",
            oracle_a="chainlink_twap_60s",
            oracle_b="chainlink_twap_60s",
            horizon_a="5m",
            horizon_b="15m",
        )
        self.assertTrue(ok_btc_good)

        ok_xau_good, _ = verify_same_oracle_compatibility(
            asset_a="XAU",
            asset_b="XAU",
            oracle_a="chainlink_forex",
            oracle_b="chainlink_forex",
            horizon_a="15m",
            horizon_b="1h",
        )
        self.assertTrue(ok_xau_good)

    def test_20_scalar_above_and_sports_regwin_corridors_and_two_leg_tie_veto(self) -> None:
        t_end = 1795000000.0
        mkts = [
            V8MarketDescriptor(
                event_id="ev_btc",
                market_id="m_90k",
                condition_id="0x90",
                question="Will Bitcoin be above $90,000 on November 20?",
                yes_book=_book([(0.54, 40)], [(0.55, 40)]),
                no_book=_book([(0.44, 40)], [(0.46, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_btc",
                market_id="m_95k",
                condition_id="0x95",
                question="Will Bitcoin be above $95,000 on November 20?",
                yes_book=_book([(0.57, 40)], [(0.59, 40)]),
                no_book=_book([(0.41, 40)], [(0.42, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            # Single-game match: RegWin vs Win Including Extra Time (valid single-game corridor!)
            V8MarketDescriptor(
                event_id="ev_cup",
                market_id="m_reg",
                condition_id="0xr1",
                question="Will Spain win in regulation?",
                yes_book=_book([(0.44, 40)], [(0.46, 40)]),
                no_book=_book([(0.54, 40)], [(0.55, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_cup",
                market_id="m_cup",
                condition_id="0xr2",
                question="Will Spain win including extra time?",
                yes_book=_book([(0.41, 40)], [(0.42, 40)]),
                no_book=_book([(0.57, 40)], [(0.59, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
        ]
        cands = scan_event_v8_structural_boxes(mkts, shares=10.0, now_ts=t_end - 3600.0)
        types = {c.structure_type for c in cands}
        self.assertIn("SCALAR_ABOVE_CORRIDOR_BOX", types)
        self.assertIn("SPORTS_REGWIN_VS_INCL_OT_CORRIDOR", types)

        # Verify 2nd-leg aggregate tie is VETOED!
        leg2_mkts = [
            V8MarketDescriptor(
                event_id="ev_ucl",
                market_id="m_l2_reg",
                condition_id="0xl1",
                question="Will Arsenal win in regulation? (2nd Leg)",
                yes_book=_book([(0.44, 40)], [(0.46, 40)]),
                no_book=_book([(0.54, 40)], [(0.55, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_ucl",
                market_id="m_l2_adv",
                condition_id="0xl2",
                question="Will Arsenal lift the trophy?",
                yes_book=_book([(0.41, 40)], [(0.42, 40)]),
                no_book=_book([(0.57, 40)], [(0.59, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
        ]
        self.assertEqual(scan_event_v8_structural_boxes(leg2_mkts, shares=10.0, now_ts=t_end - 3600.0), [])


class TestEngine5And6PostClinchVelocityAndConvertRecycler(unittest.TestCase):
    """Tests `QUEUE_JUMP_HTM_OPTIMIZER` and `NR_CLINCH_CONVERT_RECYCLER`."""

    def test_21_early_uma_proposal_dispute_shield_blocks_premature_2028_proposal(self) -> None:
        w_bk = _book([(0.986, 500.0)], [(0.987, 500.0)], tick_size=0.001)
        plan = optimize_post_clinch_queue_jump_and_recycle(
            market_id="m_trump_2028",
            winner_side="NO",
            winner_book=w_bk,
            fee_spec=_fee(0.04, 1.0, 0.0, "politics_fees"),
            now_ts=1794720000.0,
            event_end_ts=1857000000.0,  # Years in the future!
            uma_status="proposed",
            deterministic_clinch_verified=False,
        )
        self.assertFalse(plan.eligible)
        self.assertEqual(plan.veto_reason, "EARLY_UMA_PROPOSAL_DISPUTE_HAZARD")

    def test_22_congested_0999_wall_is_skipped_and_open_carry_recycles_instantly(self) -> None:
        f_sp = _fee(0.05, 1.0, 0.25, "sports_fees_v3")
        w_bk = _book([(0.999, 45000.0)], [], tick_size=0.001)
        plan = optimize_post_clinch_queue_jump_and_recycle(
            market_id="m_wall",
            winner_side="YES",
            winner_book=w_bk,
            fee_spec=f_sp,
            now_ts=1794720000.0,
            event_end_ts=1794715000.0,
            uma_status="proposed",
            deterministic_clinch_verified=True,
        )
        self.assertFalse(plan.eligible)
        self.assertIn("CONGESTED_0999_WALL", plan.veto_reason)

        # Meanwhile, an open carry position bought at $0.992 SHOULD immediately recycle into that $0.999 wall!
        # Parabolic fee at 0.999 on r=0.05: 0.05 * 0.999 * 0.001 = $0.000050/sh (0.50 bps)!
        rec = evaluate_open_carry_0999_instant_recycle(
            entry_cost_per_share=0.992,
            shares=7.0,
            winner_book=w_bk,
            fee_spec=f_sp,
            remaining_uma_hours=2.1,
            queued_next_opportunity_bps_per_hr=30.0,
        )
        self.assertTrue(rec["should_recycle_now"])
        self.assertGreater(rec["net_exit_px"], 0.9989)
        self.assertGreater(rec["locked_net_profit_usd"], 0.048)

    def test_23_queue_jump_steps_ahead_of_0991_queue_on_fine_tick(self) -> None:
        # Live 'Utah vs Arizona Q3 TD' fixture: best_bid=0.991 (70 sh ahead), ask=0.998 (no $0.999 wall yet -> HOLD_TO_UMA_SETTLEMENT)
        f_sp = _fee(0.05, 1.0, 0.25, "sports_fees_v3")
        w_bk = _book([(0.991, 70.0)], [(0.998, 50.0)], tick_size=0.001)
        plan = optimize_post_clinch_queue_jump_and_recycle(
            market_id="m_utah_td",
            winner_side="YES",
            winner_book=w_bk,
            fee_spec=f_sp,
            now_ts=1794720000.0,
            event_end_ts=1794716000.0,
            uma_status="proposed",
            deterministic_clinch_verified=True,
        )
        self.assertTrue(plan.eligible)
        self.assertEqual(plan.recommended_entry_action, "POST_ONLY_QUEUE_JUMP")
        self.assertEqual(plan.recommended_exit_action, "HOLD_TO_UMA_SETTLEMENT")
        self.assertAlmostEqual(plan.optimal_entry_px, 0.992, places=4)
        self.assertTrue(plan.clears_vm_hurdle)
        self.assertGreater(plan.expected_velocity_bps_per_hr, 20.0)
        self.assertLess(plan.expected_velocity_bps_per_hr, 50.0)

    def test_24_negrisk_post_clinch_convert_recycler_bypasses_uma_in_6_seconds(self) -> None:
        # Clinched 3-way match: Home won (`deterministic_clinch_verified=True`)!
        # NO(Draw) ask = 0.993, NO(Away) ask = 0.994 (sum = $1.987)
        # Convert 2 NOs -> $1.00 pUSD cash + 1 YES(Home) sold into $0.999 wall = $1.999 -> +$0.012/sh instant!
        outs = [
            _nr_outcome("m_home", "Home", [(0.999, 5000)], [], [], []),
            _nr_outcome("m_draw", "Draw", [], [(0.008, 100)], [(0.990, 100)], [(0.993, 100)]),
            _nr_outcome("m_away", "Away", [], [(0.007, 100)], [(0.990, 100)], [(0.994, 100)]),
        ]
        plan = evaluate_negrisk_post_clinch_convert_recycler(
            event_id="ev_3way_done",
            outcomes=outs,
            clinched_winner_market_id="m_home",
            shares=6.0,
            reconciled_nav_usd=49.12,
            deterministic_clinch_verified=True,
        )
        assert plan is not None
        self.assertTrue(plan.d007_live_eligible)
        self.assertAlmostEqual(plan.total_no_buy_cost_usd, 6.0 * (0.993 + 0.994), places=5)
        self.assertAlmostEqual(plan.instant_convert_cash_usd, 6.0, places=5)
        self.assertAlmostEqual(plan.winner_yes_sell_proceeds_usd, 6.0 * 0.999, places=5)
        self.assertAlmostEqual(plan.net_instant_profit_usd, 0.072, places=5)
        self.assertGreater(plan.velocity_bps_per_hr, 20_000.0)


class TestLiveScannerOfflineFixtureCLI(unittest.TestCase):
    """Tests `scripts/scan_v8_live_profit_opportunities.py` end-to-end on a deterministic fixture."""

    def test_25_scanner_cli_runs_cleanly_on_offline_fixture_and_blocks_kmia(self) -> None:
        fixture = {
            "now_ts": 1794720000.0,
            "events": [
                {
                    "id": "ev_kmia",
                    "title": "Miami KMIA Frozen Check",
                    "negRisk": False,
                    "markets": [
                        {
                            "id": "6707503",
                            "conditionId": "0xkmia",
                            "question": "Frozen KMIA market",
                            "umaResolutionStatus": "disputed",
                            "clobTokenIds": '["tk1", "tk2"]',
                            "enableOrderBook": True,
                            "closed": False,
                        }
                    ],
                },
                {
                    "id": "ev_surv",
                    "title": "Ceasefire Ladders",
                    "negRisk": False,
                    "markets": [
                        {
                            "id": "9001",
                            "conditionId": "0x9001",
                            "question": "Ceasefire continues through November 30, 2026?",
                            "clobTokenIds": '["t9001y", "t9001n"]',
                            "enableOrderBook": True,
                            "closed": False,
                            "endDate": "2026-11-30T23:59:59Z",
                            "holdingRewardsEnabled": True,
                        },
                        {
                            "id": "9002",
                            "conditionId": "0x9002",
                            "question": "Ceasefire continues through December 31, 2026?",
                            "clobTokenIds": '["t9002y", "t9002n"]',
                            "enableOrderBook": True,
                            "closed": False,
                            "endDate": "2026-12-31T23:59:59Z",
                        },
                    ],
                },
            ],
            "books_by_token": {
                "t9001y": {"asset_id": "t9001y", "bids": [{"price": "0.60", "size": "50"}], "asks": [{"price": "0.62", "size": "50"}]},
                "t9001n": {"asset_id": "t9001n", "bids": [{"price": "0.39", "size": "50"}], "asks": [{"price": "0.41", "size": "50"}]},
                "t9002y": {"asset_id": "t9002y", "bids": [{"price": "0.64", "size": "50"}], "asks": [{"price": "0.66", "size": "50"}]},
                "t9002n": {"asset_id": "t9002n", "bids": [{"price": "0.34", "size": "50"}], "asks": [{"price": "0.36", "size": "50"}]},
            },
            "rewards_by_cond": {
                "0x9001": {
                    "condition_id": "0x9001",
                    "rewards_min_size": 20,
                    "rewards_max_spread": 4,
                    "rewards_config": [{"rate_per_day": 25.0}],
                }
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            fx_path = Path(tmp) / "fixture.json"
            out_path = Path(tmp) / "out.json"
            fx_path.write_text(json.dumps(fixture), encoding="utf-8")
            _orig_resolve = _scan_mod._resolve_default_reconciled_nav_usd
            _missing_state = Path(tmp) / "missing_live_harvester_state.json"
            with mock.patch.object(
                _scan_mod,
                "_resolve_default_reconciled_nav_usd",
                lambda state_path=_missing_state, fallback_nav_usd=47.38: _orig_resolve(
                    state_path=_missing_state, fallback_nav_usd=fallback_nav_usd
                ),
            ):
                rc = run_scanner_cli(["--offline-fixture", str(fx_path), "--output", str(out_path)])
            self.assertEqual(rc, 0)
            rep = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(rep["baseline"]["d001_frozen_or_disputed_markets_blocked"], 1)
            self.assertEqual(rep["engine_4_v8_structural_scan"]["live_positive_boxes_count"], 1)
            self.assertEqual(rep["engine_2_lp_reward_arb"]["holding_rewards_4pct_markets_seen"], 1)

    def test_26_synth_split_sell_unlocks_sub_1usd_otm_leg_blocked_on_direct_clob_buy(self) -> None:
        # At $49.12 NAV (10 shares), buying an OTM $0.03 leg directly costs $0.30 < $1.00 CLOB minimum buy notional (`direct_unit_cost is None`)!
        # Splitting $10.00 -> 10 YES + 10 NO and selling 10 NO @ $0.97 ($9.70 >= $1.00) unlocks the $0.03 leg at $49.12 NAV!
        y_bk = _book([(0.02, 100.0)], [(0.03, 100.0)], tick_size=0.001)
        n_bk = _book([(0.97, 100.0)], [(0.98, 100.0)], tick_size=0.001)
        rq = evaluate_binary_synth_acquisition_route(
            market_id="m_otm_3c",
            target_side="YES",
            target_book=y_bk,
            opp_book=n_bk,
            fee_spec=_fee(0.0),
            shares=10.0,
        )
        self.assertIsNone(rq.direct_unit_cost)
        self.assertEqual(rq.recommended_route, "SYNTH_SPLIT_SELL")
        self.assertAlmostEqual(rq.effective_unit_cost, 0.03, places=5)

    def test_27_unproposed_99c_live_game_vetoed_and_003_float_spread_classified_cleanly(self) -> None:
        # 1. Unproposed 0.991 bid with elapsed Gamma kickoff `event_end_ts < now_ts` MUST be vetoed without oracle/score clinch!
        w_bk = _book([(0.991, 100.0)], [(0.995, 100.0)], tick_size=0.001)
        plan = optimize_post_clinch_queue_jump_and_recycle(
            market_id="m_live_4q",
            winner_side="YES",
            winner_book=w_bk,
            fee_spec=_fee(0.05, 1.0, 0.25, "sports_fees_v3"),
            now_ts=1794720000.0,
            event_end_ts=1794710000.0,
            uma_status="",
            deterministic_clinch_verified=False,
        )
        self.assertFalse(plan.eligible)
        self.assertEqual(plan.veto_reason, "UNCLINCHED_MARKET_NOT_ELIGIBLE")

        # 2. IEEE-754 `0.32 - 0.29 == 0.030000000000000027` spread with positive 1-leg unwind floor classifies as CLASS_B cover floor
        y_lp = _book([(0.29, 200.0)], [(0.32, 200.0)])
        n_lp = _book([(0.68, 200.0)], [(0.71, 200.0)])
        ev = evaluate_lp_reward_and_rebate_market(
            market_id="m_ieee",
            condition_id="0xieee",
            yes_book=y_lp,
            no_book=n_lp,
            fee_spec=_fee(0.0),
            daily_pool_usd=98.0,
            rewards_min_size=100.0,
            rewards_max_spread_cents=6.5,
        )
        assert ev is not None
        self.assertEqual(ev.mode, "LP_2A_COVER_FLOOR_COMPLETE_SET")
        self.assertEqual(ev.opportunity_class, OpportunityClass.CLASS_B.value)

    def test_28_live_263_86_scale_tier_calibration_and_50_share_cover_floor_unlock(self) -> None:
        # Live kraken-finland wallet post-KMIA settlement (`2026-11-15 UTC`): $263.8585 liquid pUSD (`SCALE` tier)
        from src.polymarket_research.v8_profit_maximization_engines import LIVE_RECONCILED_NAV_USD

        self.assertAlmostEqual(LIVE_RECONCILED_NAV_USD, 263.8585, places=4)
        self.assertEqual(compute_vm_hurdle_bps_per_hr(LIVE_RECONCILED_NAV_USD), 0.0)
        self.assertAlmostEqual(
            compute_v8_reconciled_concentration_cap_usd(LIVE_RECONCILED_NAV_USD, is_two_leg_opposing_box=False),
            39.578775,
            places=5,
        )
        self.assertAlmostEqual(
            compute_v8_reconciled_concentration_cap_usd(LIVE_RECONCILED_NAV_USD, is_two_leg_opposing_box=True),
            65.964625,
            places=5,
        )

        # At $263.86 NAV (25% complete-set cap = $65.96), a 50-share ($50.00) cover-floor LP pool unlocks >$0/day
        # whereas at $49.12 & $150.00 NAV it was capped at $0.00!
        y_lp50 = _book([(0.17, 600.0)], [(0.19, 600.0)])
        n_lp50 = _book([(0.81, 600.0)], [(0.83, 600.0)])
        ev50 = evaluate_lp_reward_and_rebate_market(
            market_id="2965188",
            condition_id="0xlive50",
            yes_book=y_lp50,
            no_book=n_lp50,
            fee_spec=_fee(0.0),
            daily_pool_usd=85.0,
            rewards_min_size=50.0,
            rewards_max_spread_cents=4.5,
        )
        assert ev50 is not None
        self.assertEqual(ev50.mode, "LP_2A_COVER_FLOOR_COMPLETE_SET")
        self.assertEqual(ev50.scaled_daily_usd_at_49_nav, 0.0)
        self.assertEqual(ev50.scaled_daily_usd_at_150_nav, 0.0)
        self.assertGreater(ev50.scaled_daily_usd_at_264_live_nav, 1.0)
        self.assertGreater(ev50.scaled_daily_usd_at_500_nav, ev50.scaled_daily_usd_at_264_live_nav)


class TestV8VerifierAdversarialRegressions(unittest.TestCase):
    """Regression suite covering all 7 adversarial audit findings (`#13`)."""

    def test_29_defect1_touch_barriers_hit_reach_and_negated_strikes_rejected(self) -> None:
        t_end = 1795500000.0
        # 1. Path-dependent touch barriers (`hit` / `reach`) MUST NEVER pair as terminal scalar corridors!
        # If BTC starts at $90k, hits $100k, and never dips to $80k, YES(hit $100k)=1 & YES(hit $80k)=0 -> $0.00 wipeout if paired!
        hit_mkts = [
            V8MarketDescriptor(
                event_id="ev_hit",
                market_id="m_hit80",
                condition_id="0xh80",
                question="Will Bitcoin hit $80,000 in November?",
                yes_book=_book([(0.40, 40)], [(0.42, 40)]),
                no_book=_book([(0.58, 40)], [(0.60, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_hit",
                market_id="m_hit100",
                condition_id="0xh100",
                question="Will Bitcoin hit $100,000 in November?",
                yes_book=_book([(0.44, 40)], [(0.46, 40)]),
                no_book=_book([(0.54, 40)], [(0.55, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_hit",
                market_id="m_reach95",
                condition_id="0xr95",
                question="Will Bitcoin reach $95,000 in November?",
                yes_book=_book([(0.44, 40)], [(0.46, 40)]),
                no_book=_book([(0.54, 40)], [(0.55, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
        ]
        self.assertEqual(scan_event_v8_structural_boxes(hit_mkts, shares=10.0, now_ts=t_end - 3600.0), [])

        # 2. Negated strike predicates (`not exceed`, `never dip`) MUST NOT collapse onto positive stems!
        neg_mkts = [
            V8MarketDescriptor(
                event_id="ev_neg",
                market_id="m_neg90",
                condition_id="0xn90",
                question="Will Bitcoin not exceed $90,000 on November 20?",
                yes_book=_book([(0.54, 40)], [(0.55, 40)]),
                no_book=_book([(0.44, 40)], [(0.46, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_neg",
                market_id="m_pos95",
                condition_id="0xp95",
                question="Will Bitcoin exceed $95,000 on November 20?",
                yes_book=_book([(0.57, 40)], [(0.59, 40)]),
                no_book=_book([(0.41, 40)], [(0.42, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_neg",
                market_id="m_neg_dip",
                condition_id="0xnd1",
                question="Will Bitcoin never dip to $75,000 in November?",
                yes_book=_book([(0.40, 40)], [(0.42, 40)]),
                no_book=_book([(0.58, 40)], [(0.60, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_neg",
                market_id="m_pos_dip",
                condition_id="0xpd1",
                question="Will Bitcoin dip to $70,000 in November?",
                yes_book=_book([(0.45, 40)], [(0.47, 40)]),
                no_book=_book([(0.53, 40)], [(0.54, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
        ]
        self.assertEqual(scan_event_v8_structural_boxes(neg_mkts, shares=10.0, now_ts=t_end - 3600.0), [])

    def test_30_defect2_negated_temporal_cross_event_series_regwin_and_inverted_ou_blocked(self) -> None:
        t_end = 1795500000.0
        # 2a. Negated temporal questions (`no ... before`, `avoid ... before`) are SURVIVAL, never FIRST_PASSAGE!
        self.assertEqual(
            classify_temporal_monotonicity_mode("Will there be no Fed rate cut before June 2027?")[0],
            "NONE",
        )
        self.assertEqual(
            classify_temporal_monotonicity_mode("Will the US avoid a recession before March 31, 2027?")[0],
            "NONE",
        )

        # 2b. Cross-event mismatch (`ma.event_id != mb.event_id`) and multi-game series (`Game 6` / `win the cup`) MUST veto!
        cross_and_series = [
            V8MarketDescriptor(
                event_id="ev_game6",
                market_id="m_g6_reg",
                condition_id="0xg6r",
                question="Will Oilers win in regulation? (Game 6)",
                yes_book=_book([(0.44, 40)], [(0.46, 40)]),
                no_book=_book([(0.54, 40)], [(0.55, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_game6",
                market_id="m_cup_ser",
                condition_id="0xcups",
                question="Will Oilers win the cup?",
                yes_book=_book([(0.41, 40)], [(0.42, 40)]),
                no_book=_book([(0.57, 40)], [(0.59, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            # Same BTC questions across DIFFERENT `event_id`s must not pair!
            V8MarketDescriptor(
                event_id="ev_btc_A",
                market_id="m_b90",
                condition_id="0xb90",
                question="Will Bitcoin be above $90,000 on November 20?",
                yes_book=_book([(0.54, 40)], [(0.55, 40)]),
                no_book=_book([(0.44, 40)], [(0.46, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_btc_B",
                market_id="m_b95",
                condition_id="0xb95",
                question="Will Bitcoin be above $95,000 on November 20?",
                yes_book=_book([(0.57, 40)], [(0.59, 40)]),
                no_book=_book([(0.41, 40)], [(0.42, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
        ]
        self.assertEqual(scan_event_v8_structural_boxes(cross_and_series, shares=10.0, now_ts=t_end - 3600.0), [])

        # 2c. Inverted `Under` total wording and inverted `outcomes=("Under", "Over")` MUST veto!
        inv_ou = [
            V8MarketDescriptor(
                event_id="ev_nba",
                market_id="m_1h_u",
                condition_id="0x1hu",
                question="1H Total points under 55.5?",
                yes_book=_book([(0.44, 40)], [(0.45, 40)]),
                no_book=_book([(0.55, 40)], [(0.56, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_nba",
                market_id="m_fg_o",
                condition_id="0xfgo",
                question="Total points over 50.5?",
                yes_book=_book([(0.48, 40)], [(0.49, 40)]),
                no_book=_book([(0.50, 40)], [(0.51, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
            ),
            V8MarketDescriptor(
                event_id="ev_nba2",
                market_id="m_1h_inv_out",
                condition_id="0xinv1",
                question="1H O/U 55.5",
                yes_book=_book([(0.44, 40)], [(0.45, 40)]),
                no_book=_book([(0.55, 40)], [(0.56, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
                outcomes=("Under", "Over"),
            ),
            V8MarketDescriptor(
                event_id="ev_nba2",
                market_id="m_fg_std_out",
                condition_id="0xinv2",
                question="Game O/U 50.5",
                yes_book=_book([(0.48, 40)], [(0.49, 40)]),
                no_book=_book([(0.50, 40)], [(0.51, 40)]),
                fee_spec=_fee(0.0),
                end_ts=t_end,
                outcomes=("Over", "Under"),
            ),
        ]
        self.assertEqual(scan_event_v8_structural_boxes(inv_ou, shares=10.0, now_ts=t_end - 3600.0), [])

    def test_31_defect3_nr3_conversion_fee_outlay_and_budget_cap_exact_math(self) -> None:
        # 1. False arb trap: N=3, c=5% (500 bips), sum(bids) = 0.40 + 0.36 + 0.32 = $1.08.
        # On q=10 shares: 2 splits cost $20.00, convert returns $9.50 -> net outlay = $10.50 ($1.05/sh).
        # Selling 3 YES legs with 0% CLOB fee yields $10.80 -> +$0.30 net; WITH 5% taker fee on bids or lower bids (sum=1.04 -> $10.40 < $10.50) -> LOSS!
        outs_loss = [
            _nr_outcome("m1", "A", [(0.38, 50)], [(0.41, 50)], [(0.59, 50)], [(0.62, 50)]),
            _nr_outcome("m2", "B", [(0.34, 50)], [(0.37, 50)], [(0.63, 50)], [(0.66, 50)]),
            _nr_outcome("m3", "C", [(0.32, 50)], [(0.35, 50)], [(0.65, 50)], [(0.68, 50)]),
        ]  # sum(bids) = 1.04 < 1.05 unit_net_cost at 500 bips convert fee!
        self.assertIsNone(
            evaluate_closed_negrisk_flash_overround(
                event_id="ev_nr3_fee_loss",
                outcomes=outs_loss,
                max_budget_usd=50.0,
                negrisk_fee_bips=500,
                reconciled_nav_usd=263.86,
            )
        )

        # 2. Profitable NR3 with c=2% (200 bips), sum(bids)=1.08 (0.40+0.36+0.32), max_budget_usd=$10.50:
        # unit_net_cost = $1.02 -> max_sh_ovr = floor(10.50 / 1.02) = 10 shares, y_sh = 9.8,
        # capital_required_usd = $10.20 <= $10.50, net_profit = 9.8 * 1.08 - 10.20 = $0.384!
        outs_win = [
            _nr_outcome("m1", "A", [(0.40, 50)], [(0.43, 50)], [(0.57, 50)], [(0.60, 50)]),
            _nr_outcome("m2", "B", [(0.36, 50)], [(0.39, 50)], [(0.61, 50)], [(0.64, 50)]),
            _nr_outcome("m3", "C", [(0.32, 50)], [(0.35, 50)], [(0.65, 50)], [(0.68, 50)]),
        ]
        ovr_win = evaluate_closed_negrisk_flash_overround(
            event_id="ev_nr3_fee_win",
            outcomes=outs_win,
            max_budget_usd=10.50,
            negrisk_fee_bips=200,
            reconciled_nav_usd=263.86,
        )
        assert ovr_win is not None
        self.assertEqual(ovr_win.optimal_shares, 10.0)
        self.assertAlmostEqual(ovr_win.capital_required_usd, 10.20, places=5)
        self.assertLessEqual(ovr_win.capital_required_usd, 10.50)
        self.assertAlmostEqual(ovr_win.executable_net_profit_usd, 0.384, places=5)

    def test_32_defect4_force_coarse_01_tick_ontick_taker_and_no_phantom_0999_wall(self) -> None:
        from src.polymarket_research.v8_profit_maximization_engines import normalize_l2_book

        # 4a. `normalize_l2_book` honors `minimum_tick_size: "0.01"` and `force_coarse_01_tick=True` steps on whole cents!
        raw_coarse = {
            "bids": [{"price": "0.96", "size": "50"}],
            "asks": [{"price": "0.99", "size": "50"}],
            "minimum_tick_size": "0.01",
        }
        bk_c = normalize_l2_book(raw_coarse, token_id="t_coarse")
        self.assertAlmostEqual(bk_c.tick_size, 0.01, places=4)

        bk_fine_mis = _book([(0.96, 50.0)], [(0.99, 50.0)], tick_size=0.001)
        plan_coarse = optimize_post_clinch_queue_jump_and_recycle(
            market_id="m_coarse_retry",
            winner_side="YES",
            winner_book=bk_fine_mis,
            fee_spec=_fee(0.0),
            now_ts=1794720000.0,
            event_end_ts=1794715000.0,
            uma_status="proposed",
            force_coarse_01_tick=True,
        )
        self.assertTrue(plan_coarse.eligible)
        self.assertAlmostEqual(plan_coarse.optimal_entry_px, 0.97, places=4)

        # 4b. `TAKER_SWEEP_PRE_TICK_FLIP` emits exact on-tick limit price (`ba = 0.995`), never off-tick fee-inflated `0.995249`!
        f_sp = _fee(0.05, 1.0, 0.25, "sports_fees_v3")
        bk_tkr = _book([(0.994, 50000.0)], [(0.995, 50.0)], tick_size=0.001)
        plan_tkr = optimize_post_clinch_queue_jump_and_recycle(
            market_id="m_tkr_ontick",
            winner_side="YES",
            winner_book=bk_tkr,
            fee_spec=f_sp,
            now_ts=1794720000.0,
            event_end_ts=1794715000.0,
            uma_status="proposed",
            uma_remaining_hours=0.25,
            min_locked_edge_bps=20.0,
        )
        self.assertTrue(plan_tkr.eligible)
        self.assertEqual(plan_tkr.recommended_entry_action, "TAKER_SWEEP_PRE_TICK_FLIP")
        self.assertAlmostEqual(plan_tkr.optimal_entry_px, 0.995, places=6)

        # 4c. Live `6605621` (`bb=0.960` 10 sh, `ba=0.998`, no $0.999 wall yet): uses `HOLD_TO_UMA_SETTLEMENT` (~117.69 bps/hr expected over 2.0h)!
        bk_6605621 = _book([(0.960, 10.0)], [(0.998, 25.0)], tick_size=0.001)
        plan_660 = optimize_post_clinch_queue_jump_and_recycle(
            market_id="6605621",
            winner_side="YES",
            winner_book=bk_6605621,
            fee_spec=_fee(0.0),
            now_ts=1794720000.0,
            event_end_ts=1794715000.0,
            uma_status="proposed",
            uma_remaining_hours=2.0,
            order_shares=7.0,
        )
        self.assertTrue(plan_660.eligible)
        self.assertEqual(plan_660.recommended_exit_action, "HOLD_TO_UMA_SETTLEMENT")
        self.assertAlmostEqual(plan_660.optimal_entry_px, 0.961, places=4)
        self.assertAlmostEqual(plan_660.expected_velocity_bps_per_hr, 117.69, delta=1.0)

    def test_33_defect5_engine6_negrisk_convert_recycler_rejects_unclinched_and_early_proposed(self) -> None:
        outs_unprop = [
            _nr_outcome("m_home", "Home", [(0.999, 5000)], [], [], []),
            _nr_outcome("m_draw", "Draw", [], [(0.008, 100)], [(0.990, 100)], [(0.993, 100)]),
            _nr_outcome("m_away", "Away", [], [(0.007, 100)], [(0.990, 100)], [(0.994, 100)]),
        ]
        # 1. Unproposed 0.999 match without deterministic clinch MUST return None!
        self.assertIsNone(
            evaluate_negrisk_post_clinch_convert_recycler(
                event_id="ev_live_90m",
                outcomes=outs_unprop,
                clinched_winner_market_id="m_home",
                shares=6.0,
                deterministic_clinch_verified=False,
            )
        )

        # 2. Premature UMA `proposed` (`event_end_ts > now_ts + 1800`) without deterministic clinch MUST return None!
        outs_prop = [
            V8NegRiskOutcomeInput(
                market_id="m_home",
                condition_id="0xch",
                label="Home",
                yes_token_id="yh",
                no_token_id="nh",
                yes_book=_book([(0.999, 5000)], []),
                no_book=_book([], []),
                fee_spec=_fee(0.0),
                neg_risk_market_id=VALID_NR_ID_A,
                uma_status="proposed",
            ),
            outs_unprop[1],
            outs_unprop[2],
        ]
        self.assertIsNone(
            evaluate_negrisk_post_clinch_convert_recycler(
                event_id="ev_early_prop",
                outcomes=outs_prop,
                clinched_winner_market_id="m_home",
                shares=6.0,
                deterministic_clinch_verified=False,
                now_ts=1794720000.0,
                event_end_ts=1794730000.0,
            )
        )

        # 3. Valid elapsed UMA `proposed` (`event_end_ts <= now_ts + 1800`, `best_bid >= 0.95`) succeeds!
        ok_plan = evaluate_negrisk_post_clinch_convert_recycler(
            event_id="ev_valid_prop",
            outcomes=outs_prop,
            clinched_winner_market_id="m_home",
            shares=6.0,
            deterministic_clinch_verified=False,
            now_ts=1794720000.0,
            event_end_ts=1794715000.0,
        )
        self.assertIsNotNone(ok_plan)

    def test_34_defect6_engine1b_convert_acquisition_ignores_empty_target_own_no_book(self) -> None:
        # Target `m_otm` ($0.03 ask) has an EMPTY `no_book` (`[]` asks), while `m_fav` (`0.48` NO ask) and `m_mid` (`0.54` NO ask)
        # let us convert 1 NO(fav) + 1 NO(mid) = $1.02 - $1.00 = $0.02 synth cost for `YES(m_otm)` (saving 100 bps vs $0.03 ask)!
        outs = [
            _nr_outcome("m_otm", "Longshot", [(0.02, 100)], [(0.03, 100)], [], []),  # empty own `no_book`!
            _nr_outcome("m_fav", "Favorite", [(0.51, 100)], [(0.53, 100)], [(0.46, 100)], [(0.48, 100)]),
            _nr_outcome("m_mid", "Contender", [(0.45, 100)], [(0.47, 100)], [(0.52, 100)], [(0.54, 100)]),
        ]
        quotes = evaluate_closed_negrisk_convert_acquisition(
            event_id="ev_nr_otm",
            outcomes=outs,
            shares=40.0,
            reconciled_nav_usd=263.86,
        )
        otm_q = [q for q in quotes if q.target_market_id == "m_otm"]
        self.assertEqual(len(otm_q), 1)
        self.assertAlmostEqual(otm_q[0].synth_convert_yes_unit_cost, 0.02, places=5)
        self.assertAlmostEqual(otm_q[0].savings_bps, 100.0, places=2)

    def test_35_defect7_engine2b_lp_clinch_no_winner_empty_yes_bids_and_sub_096_coarse_tick(self) -> None:
        # 1. Clinched `NO` winner where dead `yes_book` has zero bids (`yes_book.midpoint is None`): MUST succeed!
        dead_yes = _book([], [(0.002, 500.0)], tick_size=0.001)
        live_no = _book([(0.998, 500.0)], [(0.999, 500.0)], tick_size=0.001)
        ev_no = evaluate_lp_reward_and_rebate_market(
            market_id="m_no_clinch",
            condition_id="0xnoc",
            yes_book=dead_yes,
            no_book=live_no,
            fee_spec=_fee(0.0),
            daily_pool_usd=60.0,
            rewards_min_size=10.0,
            rewards_max_spread_cents=2.0,
            is_post_clinch_locked=True,
            clinched_winner_side="NO",
            held_winner_basis_px=0.994,
        )
        assert ev_no is not None
        self.assertEqual(ev_no.mode, "LP_2B_POST_CLINCH_TAIL_LOCK")
        self.assertEqual(ev_no.opportunity_class, OpportunityClass.CLASS_A.value)
        self.assertTrue(ev_no.live_riskless_eligible)

        # 2. Sub-0.96 book (`0.952 / 0.954`, `w_mid = 0.953 < 0.96`): `bid_px` MUST quantize on coarse 0.01 tick <= 0.95 and NEVER cross `0.954` ask!
        sub96_yes = _book([(0.952, 500.0)], [(0.954, 500.0)], tick_size=0.01)
        sub96_no = _book([(0.046, 500.0)], [(0.048, 500.0)], tick_size=0.01)
        ev_95 = evaluate_lp_reward_and_rebate_market(
            market_id="m_sub96",
            condition_id="0xs96",
            yes_book=sub96_yes,
            no_book=sub96_no,
            fee_spec=_fee(0.0),
            daily_pool_usd=40.0,
            rewards_min_size=10.0,
            rewards_max_spread_cents=3.0,
            is_post_clinch_locked=True,
            clinched_winner_side="YES",
            held_winner_basis_px=0.940,
        )
        assert ev_95 is not None
        self.assertLess(ev_95.recommended_bid_px, 0.954)
        self.assertLess(ev_95.recommended_bid_px, ev_95.recommended_ask_px)


if __name__ == "__main__":
    unittest.main()
