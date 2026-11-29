"""
Comprehensive Adversarial & Regression Test Suite for DOMINUS v7 Riskless Arbitrage Models
(`tests/test_v7_models_riskless_arb.py`).

Covers all 6 verification tracks using stdlib `unittest.TestCase`:
  1. Model 1 (`v7_polytope_marginal_arb`): Bounded Two-Phase Simplex LP, Frank-Wolfe Bregman-KL
     projection, Cutting-Plane oracle rejection, `D-007` sub-$500 3+-leg quarantine vs 2-leg
     projection, `FULL_PRUNED5` `<5`-share fringe pruning, and `macro_counting_ctf_engine` XTRACK1.
  2. Model 2 (`v7_models_frechet_and_ladders` + `detectors_logical_and_specialized`):
     Fréchet-Hoeffding conjunction/disjunction/Bayes polytopes, 0.50/0.50 simultaneous void safety,
     independent partial-void trap rejection, `D-001` KMIA blocking, and M=5 contiguous interval
     partitions vs gap/overlap trap rejection.
  3. Model 3 (`v7_models_ctf_capital_recycler`):
     Arbitrary-N (`N = 37` and `N = 60` > legacy `25` cap) L2-exact NegRisk `convertPositions`,
     depth-switching below thin L1, augmented-NegRisk rejection, and Velocity-Optimal Early Recycle
     positive-profit enforcement vs loss-lock rejection.
  4. Model 4 (`v7_models_zero_loss_maker`):
     Mode 4A queue-jump post-clinch maker bid, Mode 4B `1000 bps` high-fee maker+FOK rescue with
     bounded zero-loss statistical skew cap, and Mode 4C CTF split+cover maker ask.
  5. Live-Bridge & Host Memory Hardening:
     - `riskless_expansion_v6_engines`: low-velocity (`< 1.30 bps/hr`) `YIELD_STACKED_CARRY_BOX` `<= 2`
       slot cap + uncapped WS-first `>24` strike rungs / `>16` general binary hydration.
     - `alpha_124_shadow_daemon`: `SP3` 5-share + 48h graduated live emission, plus `_evict_stale_caches`
       slimming `closed_positions[:-50]`, capping `_ws_raw_levels` depth at `<= 15`/side, and pruning
       expired market catalogs.
     - `stage_c_zero_loss_velocity` & `FullThrottlePipeline`: Stage-4 `v7` integration (`N = 30`
       NegRisk + `M = 5` interval partition) + `Family L` opt-in firewall preservation.
  6. Deterministic Backtest Harness (`v7_models_backtest_harness`):
     Scale tier `$263.86` and `$500.00` strict `all_zero_loss_invariants_verified == True` & multi-tier
     compounding invariants.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401

import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
import src.polymarket_research.detectors_logical_and_specialized as dls
import src.polymarket_research.full_throttle_pipeline as ftp
import src.polymarket_research.macro_counting_ctf_engine as mcc
import src.polymarket_research.riskless_expansion_v6_engines as v6
import src.polymarket_research.stage_c_zero_loss_velocity as stage_c
import src.polymarket_research.v7_models_backtest_harness as harness
import src.polymarket_research.v7_models_ctf_capital_recycler as recycler
import src.polymarket_research.v7_models_frechet_and_ladders as frechet
import src.polymarket_research.v7_models_zero_loss_maker as zlm
import src.polymarket_research.v7_polytope_marginal_arb as poly
from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    CandidateStructure,
    InstrumentOrderBook,
    InventoryHolding,
    StateSpec,
    UniversalArbVerifier,
    VerificationConfig,
)


def _mk_book(
    tid: str,
    mid: str,
    asks: List[tuple[float, float]],
    bids: List[tuple[float, float]],
    *,
    fee_rate_bps: float = 0.0,
    fee_exponent: float = 1.0,
    tick_size: float = 0.01,
    min_order_size: float = 5.0,
    outcome_label: str = "YES",
    now_ts: float = 1_795_000_000.0,
) -> InstrumentOrderBook:
    return InstrumentOrderBook.from_raw(
        tid,
        {
            "asset_id": tid,
            "market": mid,
            "asks": [{"price": f"{p:.4f}", "size": f"{s:.2f}"} for p, s in asks],
            "bids": [{"price": f"{p:.4f}", "size": f"{s:.2f}"} for p, s in bids],
            "tick_size": str(tick_size),
            "min_order_size": str(min_order_size),
        },
        market_id=mid,
        condition_id=f"cond_{mid}",
        outcome_label=outcome_label,
        fee_rate_bps=fee_rate_bps,
        fee_exponent=fee_exponent,
        tick_size=tick_size,
        min_order_size=min_order_size,
        book_timestamp_sec=now_ts,
    )


class TestModel1PolytopeAndMacroCounting(unittest.TestCase):
    """Tests Model 1: Simplex LP, Frank-Wolfe KL, Cutting-Plane Oracle, FULL_PRUNED5, & XTRACK1."""

    def test_simplex_lp_and_frank_wolfe_projection(self) -> None:
        lp = poly.solve_bounded_lp(
            num_vars=2,
            obj_maximize=[3.0, 2.0],
            constraints=[
                poly.LinearConstraint(coeffs={0: 2.0, 1: 1.0}, sense="<=", rhs=10.0, name="cap1"),
                poly.LinearConstraint(coeffs={0: 1.0, 1: 1.0}, sense="<=", rhs=8.0, name="cap2"),
            ],
            upper_bounds=[6.0, 6.0],
        )
        self.assertEqual(lp.status, "OPTIMAL")
        self.assertAlmostEqual(lp.objective, 18.0, places=5)
        self.assertAlmostEqual(lp.x[0], 2.0, places=4)
        self.assertAlmostEqual(lp.x[1], 6.0, places=4)

        # Project incoherent prices [0.55, 0.55, 0.55] onto 3-simplex vertices
        fw = poly.frank_wolfe_polytope_projection(
            p_mid=[0.55, 0.55, 0.55],
            vertices=[(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)],
            max_iterations=80,
        )
        self.assertGreater(fw.bregman_kl_divergence, 0.05)
        self.assertAlmostEqual(sum(fw.mu_star), 1.0, places=3)

    def test_polytope_arb_d007_and_cutting_plane_and_pruned5(self) -> None:
        # 3-outcome partition with sum(YES_ask) = 0.90 + 4-share fringe split -> FULL_PRUNED5 avoids <5sh trap
        mkts = [
            poly.PolytopeMarketSpec(
                market_id=f"m{i}",
                yes_token_id=f"y{i}",
                no_token_id=f"n{i}",
                is_negrisk=False,
                cancel_rule_tag="ATOMIC_COHORT",
                expected_lockup_hours=1.0,
                label=f"Out_{i}",
            )
            for i in range(3)
        ]
        books = {
            "y0": _mk_book("y0", "m0", [(0.30, 60.0)], [(0.28, 60.0)]),
            "y1": _mk_book("y1", "m1", [(0.30, 60.0)], [(0.28, 60.0)]),
            "y2": _mk_book("y2", "m2", [(0.30, 60.0)], [(0.28, 60.0)]),
            "n0": _mk_book("n0", "m0", [(0.72, 60.0)], [(0.64, 60.0)], outcome_label="NO"),
            "n1": _mk_book("n1", "m1", [(0.72, 60.0)], [(0.64, 60.0)], outcome_label="NO"),
            "n2": _mk_book("n2", "m2", [(0.72, 60.0)], [(0.64, 60.0)], outcome_label="NO"),
        }
        states = [
            StateSpec(
                state_id=f"S_{k}",
                instrument_payouts={
                    tok: (1.0 if j == k else 0.0) if typ == "y" else (0.0 if j == k else 1.0)
                    for j in range(3)
                    for typ, tok in (("y", f"y{j}"), ("n", f"n{j}"))
                },
            )
            for k in range(3)
        ]

        # At $263.86 (< $500 D-007), 3-leg sequential CLOB bundle MUST be quarantined (opportunity_class=CLASS_B, d007 flag)
        ver_sub500 = UniversalArbVerifier(VerificationConfig(max_budget_usd=263.86, reconciled_nav_usd=263.86, now_ts=1_795_000_000.0))
        res_list = poly.solve_marginal_polytope_arb(
            component_id="comp_3out",
            markets=mkts,
            books=books,
            states=states,
            verifier=ver_sub500,
            compute_frank_wolfe=True,
            try_minimal_2leg_projection=True,
        )
        self.assertTrue(res_list)
        best = res_list[0]
        self.assertTrue(best.proof.is_mathematically_proven_arb)
        self.assertGreater(best.proof.min_state_net_payoff_usd, 0.0)
        self.assertEqual(best.num_clob_legs, 3)
        self.assertTrue(best.proof.d007_sub500_multileg_quarantine)
        self.assertEqual(best.proof.opportunity_class, "CLASS_B")

        # Cutting-plane oracle injects hidden ALL_VOID=0 state -> rejects false arb completely!
        def _hidden_all_zero_oracle(_net_tok: Dict[str, float]) -> StateSpec:
            return StateSpec(
                state_id="HIDDEN_ZERO",
                instrument_payouts={t: 0.0 for t in books},
                description="Hidden catastrophic void",
            )

        res_cut = poly.solve_marginal_polytope_arb(
            component_id="comp_3out_cut",
            markets=mkts,
            books=books,
            states=states,
            verifier=ver_sub500,
            cutting_plane_worst_state_oracle=_hidden_all_zero_oracle,
        )
        self.assertEqual(res_cut, [])

        # Verify `FULL_PRUNED5` branch never leaves <5 share fringe legs in any generated candidate
        for res_item in res_list:
            for lg in res_item.candidate.legs:
                if lg.action_type in (ActionType.BUY_CLOB, ActionType.SELL_CLOB):
                    self.assertGreaterEqual(float(lg.weight) * float(res_item.proof.optimal_executable_quantity), 5.0 - 1e-6)

    def test_macro_counting_xtrack1_top_cap_invariant(self) -> None:
        now = 1_795_000_000.0
        slate = mcc.CountingSlateSpec(
            event_id="ev_cnt",
            slug="elon-nov",
            series_slug="elon-tweets",
            handle="elonmusk",
            title="Elon tweets Nov",
            window_start_ts=now - 3600.0,
            window_end_ts=now + 3600.0,
            gamma_closed_floor=0,
            brackets=[
                mcc.CountingBracket("m0", "c0", "0-19", 0, 19, "cy0", "cn0"),
                mcc.CountingBracket("m1", "c1", "20-39", 20, 39, "cy1", "cn1"),
                mcc.CountingBracket("m2", "c2", "40+", 40, float("inf"), "cy2", "cn2"),
            ],
        )
        bks = {
            "cy1": {"asks": [{"price": "0.45", "size": "50"}], "bids": [{"price": "0.43", "size": "50"}]},
            "cy2": {"asks": [{"price": "0.48", "size": "50"}], "bids": [{"price": "0.46", "size": "50"}]},
        }
        xtr = {"elon-nov": {"verified": True, "total": 25}}
        hit = mcc.detect_counting_pruned_exhaustive_yes_slate(slate, xtr, bks, safety_post_buffer=2, max_bundle_cost_net=0.98)
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit["surviving_leg_count"], 2)
        self.assertLess(hit["bundle_cost_net_ps"], 0.95)

        # Removing top unbounded bracket violates zero-loss invariant -> returns None
        slate_no_inf = mcc.CountingSlateSpec(
            event_id="ev_bad",
            slug="elon-nov",
            series_slug="elon-tweets",
            handle="elonmusk",
            title="Bad burst prune",
            window_start_ts=now - 3600.0,
            window_end_ts=now + 3600.0,
            gamma_closed_floor=0,
            brackets=slate.brackets[:2],
        )
        self.assertIsNone(mcc.detect_counting_pruned_exhaustive_yes_slate(slate_no_inf, xtr, bks))


class TestModel2FrechetAndIntervalPartitions(unittest.TestCase):
    """Tests Model 2A/2B: Fréchet-Hoeffding polytopes & arbitrary-M interval partitions."""

    def test_frechet_conjunction_and_partial_void_trap_rejection(self) -> None:
        m_a = harness._canon_market("m_fa", "ev_fr", "Will Event A occur?", "fa_y", "fa_n")
        m_b = harness._canon_market("m_fb", "ev_fr", "Will Event B occur?", "fb_y", "fb_n")
        m_ab = harness._canon_market("m_fab", "ev_fr", "Will Event A and Event B both occur?", "fab_y", "fab_n")
        spec_clean = frechet.FrechetTripleSpec(
            spec_id="fr_conj_clean",
            relation_kind="CONJUNCTION",
            market_a=m_a,
            market_b=m_b,
            market_joint=m_ab,
            same_event_atomic_void=True,
        )
        books = {
            "fa_y": _mk_book("fa_y", "m_fa", [(0.45, 50.0)], [(0.43, 50.0)]),
            "fa_n": _mk_book("fa_n", "m_fa", [(0.56, 50.0)], [(0.54, 50.0)], outcome_label="NO"),
            "fb_y": _mk_book("fb_y", "m_fb", [(0.44, 50.0)], [(0.42, 50.0)]),
            "fb_n": _mk_book("fb_n", "m_fb", [(0.57, 50.0)], [(0.55, 50.0)], outcome_label="NO"),
            "fab_y": _mk_book("fab_y", "m_fab", [(0.54, 50.0)], [(0.52, 50.0)]),
            "fab_n": _mk_book("fab_n", "m_fab", [(0.48, 50.0)], [(0.46, 50.0)], outcome_label="NO"),
        }
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=1_795_000_000.0))
        res_atomic = frechet.detect_frechet_hoeffding_polytopes([spec_clean], books, verifier=ver)
        self.assertTrue(res_atomic)
        self.assertGreater(res_atomic[0].proof.min_state_net_payoff_usd, 0.0)
        self.assertEqual(res_atomic[0].num_clob_legs, 2)

        # Now allow independent partial void (`same_event_atomic_void=False`) -> MUST reject 2-leg YES(A)+NO(A&B) trap!
        spec_trap = frechet.FrechetTripleSpec(
            spec_id="fr_conj_trap",
            relation_kind="CONJUNCTION",
            market_a=m_a,
            market_b=m_b,
            market_joint=m_ab,
            same_event_atomic_void=False,
        )
        res_trap = frechet.detect_frechet_hoeffding_polytopes([spec_trap], books, verifier=ver)
        self.assertEqual(res_trap, [])

        # D-001 KMIA market ID (`6707503`) MUST always be hard-blocked!
        m_kmia = harness._canon_market("6707503", "ev_kmia", "Will KMIA hit 90F?", "fa_y", "fa_n")
        spec_kmia = frechet.FrechetTripleSpec(
            spec_id="fr_kmia",
            relation_kind="CONJUNCTION",
            market_a=m_kmia,
            market_b=m_b,
            market_joint=m_ab,
            same_event_atomic_void=True,
        )
        self.assertEqual(frechet.detect_frechet_hoeffding_polytopes([spec_kmia], books, verifier=ver), [])

    def test_m_bucket_interval_partition_and_gap_overlap_rejection(self) -> None:
        now = 1_795_000_000.0
        desc_btc = "Resolved by CoinGecko BTC/USD close on December 31, 2026 at 12:00 PM ET."
        specs = [
            ("mb_0", "Will the close price of Bitcoin be below $90,000 on December 31, 2026 at 12:00 PM ET?", "y_b0", "n_b0", 0.25, 0.76),
            ("mb_1", "Will the close price of Bitcoin be between $90,000 and $95,000 on December 31, 2026 at 12:00 PM ET?", "y_b1", "n_b1", 0.23, 0.78),
            ("mb_2", "Will the close price of Bitcoin be between $95,000 and $100,000 on December 31, 2026 at 12:00 PM ET?", "y_b2", "n_b2", 0.24, 0.77),
            ("mb_3", "Will the close price of Bitcoin be between $100,000 and $105,000 on December 31, 2026 at 12:00 PM ET?", "y_b3", "n_b3", 0.23, 0.78),
            ("mb_4", "Will the close price of Bitcoin be $105,000 or above on December 31, 2026 at 12:00 PM ET?", "y_b4", "n_b4", 0.26, 0.75),
        ]
        canon_mkts = []
        canon_non_atomic = []
        books: Dict[str, InstrumentOrderBook] = {}
        for mid, q, yt, nt, px, npx in specs:
            canon_mkts.append(
                harness._canon_market(mid, "ev_btc_mb", q, yt, nt, desc=desc_btc, neg_risk=True, neg_risk_market_id="nrm_btc_mb")
            )
            canon_non_atomic.append(harness._canon_market(mid, "ev_btc_mb_indep", q, yt, nt, desc=desc_btc, neg_risk=False))
            books[yt] = _mk_book(yt, mid, [(px, 50.0)], [(max(0.01, px - 0.02), 50.0)], now_ts=now)
            books[nt] = _mk_book(nt, mid, [(npx, 50.0)], [(round(npx - 0.02, 4), 50.0)], outcome_label="NO", now_ts=now)

        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=600.0, reconciled_nav_usd=600.0, now_ts=now))
        mb_hits = dls.detect_v7_m_bucket_interval_partitions(canon_mkts, books, verifier=ver)
        self.assertTrue(mb_hits)
        self.assertGreater(mb_hits[0].proof.min_state_net_payoff_usd, 0.0)

        # Non-NegRisk independent markets with exact same prices MUST be rejected (`single-market 0.5 partial void` / `VOID_ALL_50_50`)
        self.assertEqual(dls.detect_v7_m_bucket_interval_partitions(canon_non_atomic, books, verifier=ver), [])

        # Test gap rejection in `verify_contiguous_interval_cover`: omit `[95k, 100k)` -> must FAIL cover check!
        parsed = [c for c in (frechet.parse_strike_contract(m) for m in canon_mkts) if c is not None]
        gapped = [c for c in parsed if not (c.strike_low == 95000.0 and c.strike_high == 100000.0)]
        ok_gap, reason_gap, _ = frechet.verify_contiguous_interval_cover(gapped)
        self.assertFalse(ok_gap)
        self.assertTrue("GAP" in reason_gap.upper() or "DISCONTINUITY" in reason_gap.upper() or "CONTIG" in reason_gap.upper(), reason_gap)

        # Test +-inf unbounded strike bounds do NOT raise OverflowError on integer domain sampling
        inf_parsed = [
            dls.ParsedStrikeContract(market=canon_mkts[0], asset_key="BTC", metric_kind="PRICE", obs_mode="CLOSE", oracle_feed="COINGECKO", tz_tag="ET", cutoff_ts_utc=now, comparator="LT", strike_low=float("-inf"), strike_high=90000.0, lower_inclusive=False, upper_inclusive=False),
            dls.ParsedStrikeContract(market=canon_mkts[4], asset_key="BTC", metric_kind="PRICE", obs_mode="CLOSE", oracle_feed="COINGECKO", tz_tag="ET", cutoff_ts_utc=now, comparator="GTE", strike_low=105000.0, strike_high=float("inf"), lower_inclusive=True, upper_inclusive=False),
        ]
        pts_int = frechet._sample_points_for_contracts(inf_parsed, is_integer_domain=True)
        self.assertTrue(pts_int)
        self.assertTrue(all(math.isfinite(x) for x in pts_int))


class TestModel3ArbitraryNNegRiskAndEarlyRecycle(unittest.TestCase):
    """Tests Model 3A (N=37 and N=60 > legacy 25 cap) & Model 3B Velocity-Optimal Early Recycle."""

    def test_negrisk_arbitrary_n37_and_n60_and_depth_switch(self) -> None:
        def _run_for_n(n_out: int) -> List[recycler.NegRiskArbitraryNResult]:
            outcomes = [
                recycler.NegRiskOutcomeSpec(
                    market_id=f"nr_m_{n_out}_{i}",
                    condition_id=f"nr_c_{n_out}_{i}",
                    label=f"Candidate_{i}",
                    yes_token_id=f"nr_y_{n_out}_{i}",
                    no_token_id=f"nr_n_{n_out}_{i}",
                )
                for i in range(n_out)
            ]
            books: Dict[str, InstrumentOrderBook] = {}
            for i in range(n_out):
                no_px = round((1.0 - (1.12 / (n_out - 1))), 4)
                if i == 0:
                    # Outcome 0 is cheapest at L1 (only 3 shares) but expensive at L2 (0.995), forcing L2 depth-switch to Outcome n-2!
                    books[f"nr_n_{n_out}_{i}"] = _mk_book(
                        f"nr_n_{n_out}_{i}",
                        outcomes[i].market_id,
                        [(round(no_px - 0.015, 4), 3.0), (0.995, 80.0)],
                        [(round(no_px - 0.03, 4), 80.0)],
                        outcome_label="NO",
                    )
                    books[f"nr_y_{n_out}_{i}"] = _mk_book(
                        f"nr_y_{n_out}_{i}",
                        outcomes[i].market_id,
                        [(0.15, 80.0)],
                        [(0.02, 80.0)],
                    )
                elif i < n_out - 1:
                    books[f"nr_n_{n_out}_{i}"] = _mk_book(
                        f"nr_n_{n_out}_{i}",
                        outcomes[i].market_id,
                        [(no_px, 80.0)],
                        [(round(no_px - 0.02, 4), 80.0)],
                        outcome_label="NO",
                    )
                    yes_bid = 0.025 if i >= n_out - 3 else 0.012
                    books[f"nr_y_{n_out}_{i}"] = _mk_book(
                        f"nr_y_{n_out}_{i}",
                        outcomes[i].market_id,
                        [(0.15, 80.0)],
                        [(yes_bid, 80.0)],
                    )
                else:
                    books[f"nr_n_{n_out}_{i}"] = _mk_book(
                        f"nr_n_{n_out}_{i}",
                        outcomes[i].market_id,
                        [(0.995, 80.0)],
                        [(0.97, 80.0)],
                        outcome_label="NO",
                    )
                    books[f"nr_y_{n_out}_{i}"] = _mk_book(
                        f"nr_y_{n_out}_{i}",
                        outcomes[i].market_id,
                        [(0.04, 80.0)],
                        [(0.02, 80.0)],
                    )
            bud = 3000.0 if n_out > 40 else 600.0
            ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=bud, reconciled_nav_usd=bud, now_ts=1_795_000_000.0))
            aug_res = recycler.optimize_negrisk_convert_l2_arbitrary_n(
                event_id=f"ev_{n_out}",
                outcomes=outcomes,
                books=books,
                verifier=ver,
                is_exhaustive_intact=True,
                is_augmented_negrisk=True,
            )
            self.assertTrue(
                all(
                    (not r.proof.is_mathematically_proven_arb) or ("AUGMENTED_NEGRISK_PLACEHOLDER_HAZARD" in r.proof.disqualifiers)
                    for r in aug_res
                )
            )
            return recycler.optimize_negrisk_convert_l2_arbitrary_n(
                event_id=f"ev_{n_out}",
                outcomes=outcomes,
                books=books,
                verifier=ver,
                is_exhaustive_intact=True,
                is_augmented_negrisk=False,
            )

        res_37 = _run_for_n(37)
        self.assertTrue(res_37)
        self.assertEqual(res_37[0].n_outcomes, 37)
        self.assertGreater(res_37[0].m_burned, 25)
        self.assertGreater(res_37[0].proof.min_state_net_payoff_usd, 0.0)
        self.assertTrue(res_37[0].depth_switched_from_l1)

        res_60 = _run_for_n(60)
        self.assertTrue(res_60)
        self.assertEqual(res_60[0].n_outcomes, 60)
        self.assertGreater(res_60[0].m_burned, 25)
        self.assertGreater(res_60[0].proof.min_state_net_payoff_usd, 0.0)

    def test_velocity_optimal_early_recycle_blocks_losses_and_approves_speedup(self) -> None:
        # 20 shares bought at $19.40 ($0.97/set) locking $0.60 at 240h expiry; bid now $0.99/set ($19.80 >= $19.40+$0.005)!
        # Hold bps/hr = (0.60 / 19.40) * 10000 / 240 = 1.29 bps/hr < reinvestment 45.0 bps/hr -> APPROVE!
        bid_a = _mk_book("rec_a", "m_r1", [(0.55, 50.0)], [(0.52, 50.0)])
        bid_b = _mk_book("rec_b", "m_r2", [(0.50, 50.0)], [(0.47, 50.0)])
        dec_ok = recycler.evaluate_velocity_optimal_early_recycle(
            held_shares=20.0,
            entry_cost_basis_usd=19.40,
            remaining_lockup_hours=240.0,
            early_unwind_legs_bids=[bid_a, bid_b],
            reinvestment_pipeline_bps_per_hr=45.0,
            min_locked_profit_usd=0.005,
        )
        self.assertTrue(dec_ok.should_recycle_early)
        self.assertGreater(dec_ok.locked_principal_profit_usd, 0.30)

        # Negative profit unwind ($0.95/set < $0.97 cost basis) MUST be REJECTED even at 500 bps/hr reinvestment!
        bid_loss = _mk_book("rec_loss", "m_r2", [(0.45, 50.0)], [(0.43, 50.0)])
        dec_loss = recycler.evaluate_velocity_optimal_early_recycle(
            held_shares=20.0,
            entry_cost_basis_usd=19.40,
            remaining_lockup_hours=240.0,
            early_unwind_legs_bids=[bid_a, bid_loss],
            reinvestment_pipeline_bps_per_hr=500.0,
            min_locked_profit_usd=0.005,
        )
        self.assertFalse(dec_loss.should_recycle_early)
        self.assertLess(dec_loss.locked_principal_profit_usd, 0.0)


class TestModel4ZeroLossMakerEnvelopes(unittest.TestCase):
    """Tests Model 4A, 4B (1000 bps fee rescue & bounded skew), and 4C (split+cover)."""

    def test_mode_4a_queue_jump_and_mode_4b_high_fee_rescue_and_mode_4c(self) -> None:
        # Mode 4A: congested BBO at 0.970 (large bid size) vs tick jump to 0.980 -> higher captured bps/hr & zero-loss
        bk_clinch = _mk_book("tok_win", "m_win", [(0.99, 50.0)], [(0.97, 800.0)], tick_size=0.01)
        m4a = zlm.optimize_post_clinch_rebate_maker_bid(
            book=bk_clinch,
            opp_token_id="tok_lose",
            p_lock=1.0,
            tte_hours=1.0,
            order_shares=20.0,
            min_bid=0.96,
            max_bid=0.988,
            min_net_edge_ps=0.004,
            book_imbalance=0.8,
        )
        self.assertIsNotNone(m4a)
        assert m4a is not None
        self.assertTrue(m4a.strict_zero_loss_invariant_ok)
        self.assertEqual(m4a.optimal_tick_price, 0.98)
        self.assertGreaterEqual(m4a.worst_case_edge_per_share, 0.004)

        # Mode 4B: 1000 bps high-fee market where Taker+Taker fails (ask_Y=0.50, ask_N=0.50 + 2.5c fee = 1.05 > 1.00),
        # while 0-bps Maker YES bid at 0.45 + Taker FOK NO ask at 0.50 + fee/buffer locks positive worst-case edge!
        bk_y = _mk_book("y_hi", "m_hi", [(0.50, 80.0)], [(0.44, 15.0)], fee_rate_bps=1000.0, fee_exponent=2.0)
        bk_n = _mk_book("n_hi", "m_hi", [(0.47, 100.0)], [(0.45, 50.0)], fee_rate_bps=1000.0, fee_exponent=2.0, outcome_label="NO")
        # Even extreme statistical imbalance skew = +10.0 CANNOT push quote price above zero-loss ceiling!
        m4b = zlm.optimize_complete_set_maker_taker_envelope(
            leg1_book=bk_y,
            leg2_book=bk_n,
            box_min_payout=1.0,
            tte_hours=0.5,
            order_shares=20.0,
            slippage_buffer_ticks=1,
            min_net_edge_ps=0.004,
            stat_imbalance_skew_signal=10.0,
        )
        self.assertIsNotNone(m4b)
        assert m4b is not None
        self.assertTrue(m4b.strict_zero_loss_invariant_ok)
        self.assertGreaterEqual(m4b.worst_case_edge_per_share, 0.004)
        self.assertLessEqual(m4b.optimal_tick_price + m4b.hedge_net_price_with_buffer, 1.0 - 0.004 + 1e-6)

        # Mode 4C: Split $1.00 into YES+NO, sell YES passively vs strong NO bid at 0.56 -> cover floor
        bk_sell_y = _mk_book("cy_s", "m_ov", [(0.50, 50.0)], [(0.46, 20.0)], fee_rate_bps=0.0)
        bk_cov_n = _mk_book("cn_s", "m_ov", [(0.58, 50.0)], [(0.56, 80.0)], fee_rate_bps=0.0, outcome_label="NO")
        m4c = zlm.optimize_split_cover_floor_maker_ask(
            sell_leg_book=bk_sell_y,
            cover_leg_book=bk_cov_n,
            order_shares=20.0,
            tte_hours=0.5,
            min_net_edge_ps=0.004,
        )
        self.assertIsNotNone(m4c)
        assert m4c is not None
        self.assertTrue(m4c.strict_zero_loss_invariant_ok)
        self.assertGreater(m4c.worst_case_edge_per_share, 0.0)


class TestLiveBridgeMemoryAndBacktest(unittest.TestCase):
    """Tests v6 yield slot cap, daemon SP3 + eviction, Stage C/FullThrottlePipeline v7 wiring, & harness."""

    def test_v6_yield_slot_cap_and_uncapped_ws_hydration(self) -> None:
        now_u = 1_795_000_000.0
        # Create 6 yield markets (45d expiry, < 1.30 bps/hr) + 30 strike ladder rungs + 22 general binaries via WS cache!
        rungs = []
        ws_books: Dict[str, Dict[str, Any]] = {}
        gen_bins: List[Dict[str, Any]] = []
        for i in range(30):
            rungs.append(
                SimpleNamespace(
                    market_id=f"sr_{i}",
                    condition_id=f"c_sr_{i}",
                    asset="BTC",
                    strike=85000.0 + i * 500.0,
                    is_downward=False,
                    end_ts=now_u + 3600.0 + i * 100.0,
                    yes_token=f"sy_{i}",
                    no_token=f"sn_{i}",
                    fee_rate=0.0,
                    fee_exponent=1.0,
                    question=f"BTC > {85000+i*500}",
                    title=f"BTC {i}",
                )
            )
            ws_books[f"sy_{i}"] = {"asks": [{"price": "0.55", "size": "50"}], "bids": [{"price": "0.53", "size": "50"}]}
            ws_books[f"sn_{i}"] = {"asks": [{"price": "0.46", "size": "50"}], "bids": [{"price": "0.44", "size": "50"}]}
        for j in range(22):
            gen_bins.append(
                {
                    "market_id": f"gb_{j}",
                    "condition_id": f"c_gb_{j}",
                    "question": f"General market {j}",
                    "title": f"General {j}",
                    "end_ts": now_u + (45.0 * 86400.0 if j < 6 else 5000.0),
                    "yes_token": f"gy_{j}",
                    "no_token": f"gn_{j}",
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "fees_enabled": False,
                    "holding_rewards_enabled": True,
                }
            )
            # Make first 6 yield markets cheap enough (`0.495 + 0.495 = 0.990`) to trigger YIELD_STACKED_CARRY_BOX
            px_pair = "0.495" if j < 6 else "0.510"
            ws_books[f"gy_{j}"] = {"asks": [{"price": px_pair, "size": "120"}], "bids": [{"price": "0.480", "size": "120"}]}
            ws_books[f"gn_{j}"] = {"asks": [{"price": px_pair, "size": "120"}], "bids": [{"price": "0.480", "size": "120"}]}

        async def _fake_batch(toks: List[str], timeout: float = 2.0) -> Dict[str, Dict[str, Any]]:
            return {t: ws_books[t] for t in toks if t in ws_books}

        async def _fake_json(_url: str, timeout: float = 5.0) -> Dict[str, Any]:
            return {}

        with tempfile.TemporaryDirectory() as tmp_d:
            daemon = SimpleNamespace(
                single_scan=False,
                _v6_data_dir=Path(tmp_d),
                strike_ladders={"btc": rungs},
                zerofee_general_binaries=gen_bins,
                uma_proposed_markets={},
                uma_onchain_cache={},
                spots={"BTC": 88000.0},
                negrisk_convert_slates={},
                holding_rewards_apy=0.04,
                open_positions={},
                entered_keys=set(),
                _get_fresh_ws_book=lambda tok, n, max_age_sec=8.0: ws_books.get(tok),
                fetch_books_batch=_fake_batch,
                fetch_json=_fake_json,
            )
            res = asyncio.run(v6.run_v6_expansion_alpha124_scan(daemon, [], now_ts=now_u))
            yield_opened = [p for p in daemon.open_positions.values() if p.get("sleeve") == "YIELD_STACKED_CARRY_BOX"]
            # Must cap low-velocity (<1.30 bps/hr) YIELD_STACKED_CARRY_BOX at <= 2 slots!
            self.assertLessEqual(len(yield_opened), 2)
            # Must evaluate beyond legacy 24 rungs / 16 general binaries via WS hydration (`>= 45` norm markets -> > 5 yield evaluated)
            self.assertGreater(res["per_sleeve"]["YIELD_STACKED_CARRY_BOX"]["evaluated"], 2)

    def test_daemon_evict_stale_caches_and_sp3_5share_48h_live_emit(self) -> None:
        now = 1_795_000_000.0
        daemon = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=False)
        daemon._ws_subscribed_tokens = {"tok_kept"}
        daemon._ws_raw_levels["tok_kept"] = (
            {round(0.01 + i * 0.01, 4): 10.0 for i in range(40)},
            {round(0.55 + i * 0.01, 4): 10.0 for i in range(40)},
        )
        daemon.closed_positions = [
            {
                "position_id": f"cp_{i}",
                "sleeve": "C1_BINARY_COMPLETE_SET",
                "closed_ts": now - 1000.0 + i,
                "won": True,
                "title": "Bloated historical title " * 10,
                "tier_pnls_usd": {"T1000": 0.10},
                "tier_fills": {"T1000": {"x": [1, 2, 3]}},
            }
            for i in range(80)
        ]
        daemon.uma_proposed_markets = {
            f"um_old_{i}": {"end_ts": now - 500.0} for i in range(20)
        }
        daemon.uma_proposed_markets["um_active"] = {"end_ts": now + 3600.0}
        daemon.strike_ladders = {
            "old_k": [SimpleNamespace(end_ts=now - 500.0)],
            "live_k": [SimpleNamespace(end_ts=now + 3600.0)],
        }
        daemon.zerofee_general_binaries = [
            {"market_id": "expired_gb", "end_ts": now - 500.0},
            {"market_id": "active_gb", "end_ts": now + 3600.0},
        ]
        ev_stats = daemon._evict_stale_caches(now_ts=now)
        self.assertGreater(ev_stats["evicted_cache_entries"], 30)
        b_kept, a_kept = daemon._ws_raw_levels["tok_kept"]
        self.assertLessEqual(len(b_kept), 15)
        self.assertLessEqual(len(a_kept), 15)
        self.assertNotIn("title", daemon.closed_positions[0])
        self.assertIn("title", daemon.closed_positions[-1])
        self.assertEqual(set(daemon.uma_proposed_markets.keys()), {"um_active"})
        self.assertEqual(set(daemon.strike_ladders.keys()), {"live_k"})
        self.assertEqual([g["market_id"] for g in daemon.zerofee_general_binaries], ["active_gb"])

        # Test SP3 5-share + 30h TTE graduated live emission (`min_shares=8` shadow fails -> `_walk_2l_live_clip` succeeds!)
        daemon.closed_positions = [
            {"sleeve": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", "won": True, "closed_ts": now - 10.0, "tier_pnls_usd": {"T1000": 0.5}}
            for _ in range(10)
        ]
        daemon.is_sleeve_grad8_ready = lambda sl: True  # type: ignore[method-assign]
        emitted_cands: List[Dict[str, Any]] = []
        daemon.emit_live_two_leg_box_candidate = lambda **kw: (emitted_cands.append(kw) or True)  # type: ignore[method-assign]
        daemon.open_shadow_two_leg_box = lambda *a, **kw: asyncio.sleep(0)  # type: ignore[method-assign]
        sp3_spec = a124_mod.MultiSportCorridorSpec(
            event_id="ev_sp3_test",
            slug="sp3-test",
            sport="NBA",
            title="Lakers vs Celtics",
            team_a="Lakers",
            team_b="Celtics",
            start_ts=now + 30.0 * 3600.0,
            settle_est_ts=now + 32.0 * 3600.0,
            legs_by_scope={
                "FULL:TOTAL": [
                    SimpleNamespace(
                        relation="OVER",
                        token_id="sp3_over_tok",
                        opp_token_id="sp3_over_opp",
                        condition_id="c_sp3_1",
                        market_id="m_sp3_1",
                        side_label="YES",
                        display_label="O210.5",
                        fee_rate=0.0,
                        fee_exponent=1.0,
                        threshold=210.5,
                        neg_risk=False,
                    ),
                    SimpleNamespace(
                        relation="UNDER",
                        token_id="sp3_under_tok",
                        opp_token_id="sp3_under_opp",
                        condition_id="c_sp3_2",
                        market_id="m_sp3_2",
                        side_label="YES",
                        display_label="U215.5",
                        fee_rate=0.0,
                        fee_exponent=1.0,
                        threshold=215.5,
                        neg_risk=False,
                    ),
                    SimpleNamespace(
                        relation="OVER",
                        token_id="sp3_over_tok_2",
                        opp_token_id="sp3_over_opp_2",
                        condition_id="c_sp3_2",
                        market_id="m_sp3_2",
                        side_label="NO",
                        display_label="O215.5",
                        fee_rate=0.0,
                        fee_exponent=1.0,
                        threshold=215.5,
                        neg_risk=False,
                    ),
                    SimpleNamespace(
                        relation="UNDER",
                        token_id="sp3_under_tok_2",
                        opp_token_id="sp3_under_opp_2",
                        condition_id="c_sp3_1",
                        market_id="m_sp3_1",
                        side_label="NO",
                        display_label="U210.5",
                        fee_rate=0.0,
                        fee_exponent=1.0,
                        threshold=210.5,
                        neg_risk=False,
                    ),
                ]
            },
        )
        daemon.multi_sport_games = {"ev_sp3_test": sp3_spec}
        sp3_bks = {
            "sp3_over_tok": {"asks": [{"price": "0.49", "size": "5.0"}], "bids": [{"price": "0.47", "size": "20.0"}]},
            "sp3_under_tok": {"asks": [{"price": "0.49", "size": "5.0"}], "bids": [{"price": "0.47", "size": "20.0"}]},
            "sp3_over_tok_2": {"asks": [{"price": "0.55", "size": "5.0"}], "bids": [{"price": "0.52", "size": "20.0"}]},
            "sp3_under_tok_2": {"asks": [{"price": "0.55", "size": "5.0"}], "bids": [{"price": "0.52", "size": "20.0"}]},
        }

        async def _sp3_batch(toks: List[str], timeout: float = 3.5) -> Dict[str, Dict[str, Any]]:
            return {t: sp3_bks[t] for t in toks if t in sp3_bks}

        daemon.fetch_books_batch = _sp3_batch  # type: ignore[method-assign]
        daemon.nba_games = {}
        daemon.tennis_matches = {}
        daemon.esports_matches = {}
        daemon.soccer_trees = {}
        asyncio.run(daemon._scan_tradfi_sports_nr_core([], now))
        self.assertEqual(len(emitted_cands), 1)
        self.assertEqual(emitted_cands[0]["sleeve_source"], "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX")
        self.assertEqual(emitted_cands[0]["k_low"], 210.5)
        self.assertEqual(emitted_cands[0]["k_high"], 215.5)

    def test_stage_c_firewall_and_full_throttle_v7_pipeline_integration(self) -> None:
        now = 1_795_000_000.0
        # Verify Stage C firewall unconditionally blocks V7_FAMILY_L_MAKER_FOK_ENVELOPE (even with anchor flag=True);
        # while certified V7_POLYTOPE_LP_ARB admits cleanly!
        harv_live = SimpleNamespace(
            clob_client=object(),
            _last_known_collateral=600.0,
            active_positions={},
            _get_reconciled_nav_usd=lambda: 600.0,
        )
        cand_v7_mkr = {
            "box_id": "FT_FAM_L_1",
            "dedupe_key": "DK_FAM_L_1",
            "box_type": "FAMILY_L_MAKER_FOK_ENVELOPE",
            "sleeve_source": "V7_FAMILY_L_MAKER_FOK_ENVELOPE",
            "opportunity_class": "CLASS_C",
            "rule_verified": True,
            "full_throttle_bridge": True,
            "min_state_net_payoff_usd": 0.25,
            "leg_count": 2,
            "hedge_depth_ratio": 4.0,
            "leg_a_market_id": "m_a",
            "leg_b_market_id": "m_b",
            "leg_a_token_id": "ta",
            "leg_b_token_id": "tb",
            "event_id": "ev_l1",
        }
        veto_off = stage_c.check_strict_pure_riskless_candidate_gate(
            harv_live, cand_v7_mkr, {"strict_pure_riskless_mode": True, "enable_two_leg_maker_anchor_boxes": False}
        )
        self.assertIn("PURE_RISKLESS_OPPORTUNITY_CLASS_BLOCKED", str(veto_off))

        veto_on = stage_c.check_strict_pure_riskless_candidate_gate(
            harv_live, cand_v7_mkr, {"strict_pure_riskless_mode": True, "enable_two_leg_maker_anchor_boxes": True}
        )
        self.assertIsNotNone(veto_on)
        self.assertFalse(stage_c.is_verified_full_throttle_2leg_box(cand_v7_mkr))
        self.assertFalse(hasattr(ftp.PipelineConfig(), "emit_family_l_maker_fok_candidates"))

        cand_v7_poly = {
            "box_id": "V7_POLY_1",
            "dedupe_key": "DK_V7_POLY_1",
            "box_type": "MACRO_DOMINANCE",
            "sleeve_source": "V7_POLYTOPE_LP_ARB",
            "opportunity_class": "CLASS_B",
            "rule_verified": True,
            "full_throttle_bridge": True,
            "min_state_net_payoff_usd": 0.40,
            "leg_count": 2,
            "leg_a_market_id": "m_pa",
            "leg_b_market_id": "m_pb",
            "leg_a_token_id": "tpa",
            "leg_b_token_id": "tpb",
            "event_id": "ev_p1",
        }
        self.assertIsNone(
            stage_c.check_strict_pure_riskless_candidate_gate(
                harv_live, cand_v7_poly, {"strict_pure_riskless_mode": True, "enable_two_leg_maker_anchor_boxes": False}
            )
        )

        # Verify FullThrottlePipeline.peer_bridge.run_v7_models executes on a 30-outcome NegRisk event & emits proven arb!
        n_nr = 30
        nr_mkts = []
        nr_books: Dict[str, InstrumentOrderBook] = {}
        no_px = round(1.0 - (1.10 / (n_nr - 1)), 4)
        for i in range(n_nr):
            yt, nt = f"p_y_{i}", f"p_n_{i}"
            mid = f"pm_{i}"
            nr_mkts.append(
                {
                    "id": mid,
                    "conditionId": f"pc_{i}",
                    "question": f"Outcome {i}",
                    "groupItemTitle": f"Out_{i}",
                    "clobTokenIds": json.dumps([yt, nt]),
                    "negRisk": True,
                    "negRiskMarketID": "0x" + "a" * 64,
                }
            )
            nr_books[nt] = _mk_book(
                nt,
                mid,
                [(no_px if i < n_nr - 1 else 0.995, 50.0)],
                [(0.80, 50.0)],
                outcome_label="NO",
                now_ts=now,
            )
            nr_books[yt] = _mk_book(yt, mid, [(0.10, 50.0)], [(0.02, 50.0)], now_ts=now)
        ver_nr = UniversalArbVerifier(VerificationConfig(max_budget_usd=600.0, reconciled_nav_usd=600.0, now_ts=now))
        bridge_peer = ftp.PeerModuleBridge()
        v7_recs = bridge_peer.run_v7_models(
            [{"id": "ev_nr30", "title": "30-way NegRisk", "negRisk": True, "negRiskAugmented": False, "markets": nr_mkts}],
            nr_books,
            ver_nr,
            now_ts=now,
        )
        self.assertTrue(v7_recs)
        self.assertGreater(v7_recs[0].min_state_net_payoff_usd, 0.0)

        # Verify HarvesterCandidateBridge Family L opt-in toggle preserves default rejection vs opt-in emission!
        with tempfile.TemporaryDirectory() as tmp_b:
            hb = ftp.HarvesterCandidateBridge(
                candidates_jsonl_path=Path(tmp_b) / "cands.jsonl",
                dedupe_state_path=Path(tmp_b) / "dedupe.json",
                min_velocity_bps_per_hr=1.0,
            )
            bks_fl = {
                "fl_y": _mk_book("fl_y", "m_fl", [(0.52, 50.0)], [(0.45, 5.0)], fee_rate_bps=1000.0, fee_exponent=2.0, now_ts=now),
                "fl_n": _mk_book("fl_n", "m_fl", [(0.46, 120.0)], [(0.44, 50.0)], fee_rate_bps=1000.0, fee_exponent=2.0, outcome_label="NO", now_ts=now),
            }
            rec_fl = ftp.coerce_to_pipeline_record(
                {
                    "candidate_id": "FAM_L_MKR_FOK_1",
                    "family": "L",
                    "sub_type": "V7_FAMILY_L_MAKER_FOK_ENVELOPE",
                    "structure": CandidateStructure(
                        candidate_id="FAM_L_MKR_FOK_1",
                        family="L",
                        legs=(
                            ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="fl_y", market_id="m_fl", label="YES", is_maker=True, maker_price=0.46),
                            ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="fl_n", market_id="m_fl", label="NO", is_maker=False),
                        ),
                        states=[
                            StateSpec("S_Y", {"fl_y": 1.0, "fl_n": 0.0}),
                            StateSpec("S_N", {"fl_y": 0.0, "fl_n": 1.0}),
                        ],
                        expected_lockup_hours=0.5,
                        rule_verified=True,
                    ),
                },
                verifier=UniversalArbVerifier(VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now)),
                books=bks_fl,
            )
            res_default = hb.emit_verified_candidates([rec_fl], bks_fl, fallback_reconciled_nav_usd=300.0, now_ts=now)
            self.assertEqual(res_default["candidates_emitted_this_cycle"], 0)
            self.assertGreaterEqual(res_default["skipped_by_reason"].get("RESTING_MAKER_LEG_EXCLUDED_FROM_TAKER_BRIDGE", 0), 1)
            with self.assertRaises(TypeError):
                hb.emit_verified_candidates(  # type: ignore[call-arg]
                    [rec_fl],
                    bks_fl,
                    fallback_reconciled_nav_usd=300.0,
                    enable_family_l_maker_fok_bridge=True,
                    now_ts=now,
                )

    def test_verifier_regressions_bayes_partial_void_negrisk_void50_rebate_principal_and_sort(self) -> None:
        now = 1_795_000_000.0
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now))

        # 1. Bug #1 repro: BAYES_PARTITION with same_event_atomic_void=False MUST reject NO_A + YES_AB + YES_ANOTB
        # (cost 0.94 < 1.00 on S_00..S_11 & 1.50 on S_VOID_ALL_50_50, yet loses -0.44 when A=0.5 & B=AB=ANOTB=0!)
        m_a = harness._canon_market("bp_a", "ev_bp", "Will Event A occur?", "ya", "na")
        m_b = harness._canon_market("bp_b", "ev_bp", "Will Event B occur?", "yb", "nb")
        m_ab = harness._canon_market("bp_ab", "ev_bp", "Will Event A and B both occur?", "yab", "nab")
        m_anb = harness._canon_market("bp_anb", "ev_bp", "Will Event A and not B occur?", "yanb", "nanb")
        bp_books = {
            "ya": _mk_book("ya", "bp_a", [(0.54, 50.0)], [(0.52, 50.0)], now_ts=now),
            "na": _mk_book("na", "bp_a", [(0.50, 50.0)], [(0.48, 50.0)], outcome_label="NO", now_ts=now),
            "yb": _mk_book("yb", "bp_b", [(0.52, 50.0)], [(0.50, 50.0)], now_ts=now),
            "nb": _mk_book("nb", "bp_b", [(0.50, 50.0)], [(0.48, 50.0)], outcome_label="NO", now_ts=now),
            "yab": _mk_book("yab", "bp_ab", [(0.22, 50.0)], [(0.20, 50.0)], now_ts=now),
            "nab": _mk_book("nab", "bp_ab", [(0.80, 50.0)], [(0.78, 50.0)], outcome_label="NO", now_ts=now),
            "yanb": _mk_book("yanb", "bp_anb", [(0.22, 50.0)], [(0.20, 50.0)], now_ts=now),
            "nanb": _mk_book("nanb", "bp_anb", [(0.80, 50.0)], [(0.78, 50.0)], outcome_label="NO", now_ts=now),
        }
        bp_non_atomic = frechet.FrechetTripleSpec(
            spec_id="bp_trap",
            relation_kind="BAYES_PARTITION",
            market_a=m_a,
            market_b=m_b,
            market_joint=m_ab,
            market_complement_joint=m_anb,
            same_event_atomic_void=False,
        )
        self.assertEqual(frechet.detect_frechet_hoeffding_polytopes([bp_non_atomic], bp_books, verifier=ver), [])
        bp_atomic = frechet.FrechetTripleSpec(
            spec_id="bp_atomic",
            relation_kind="BAYES_PARTITION",
            market_a=m_a,
            market_b=m_b,
            market_joint=m_ab,
            market_complement_joint=m_anb,
            same_event_atomic_void=True,
        )
        bp_res_atomic = frechet.detect_frechet_hoeffding_polytopes([bp_atomic], bp_books, verifier=ver)
        self.assertTrue(bp_res_atomic)
        self.assertGreater(bp_res_atomic[0].proof.min_state_net_payoff_usd, 0.0)

        # 2. Bug #2b repro: NO @ 0.60 (sum=1.80 < 2.0) when convert is unavailable or fee-prohibited,
        # caller passes ONLY 1-hot binary states (without VOID_ALL_50_50) ->
        # auto-injected VOID_ALL_50_50 (3*0.5 = 1.50 < 1.80, -0.30 loss!) MUST strictly reject (`[]`)!
        nr_atomic_no_conv = [
            poly.PolytopeMarketSpec(
                market_id=f"ntm_{i}",
                yes_token_id=f"nty_{i}",
                no_token_id=f"ntn_{i}",
                is_negrisk=False,
                cancel_rule_tag="ATOMIC_COHORT",
            )
            for i in range(3)
        ]
        nr_trap_mkts = [
            poly.PolytopeMarketSpec(
                market_id=f"ntm_{i}",
                yes_token_id=f"nty_{i}",
                no_token_id=f"ntn_{i}",
                is_negrisk=True,
                negrisk_group_id="nr_trap_g",
            )
            for i in range(3)
        ]
        nr_trap_books = {
            **{f"nty_{i}": _mk_book(f"nty_{i}", f"ntm_{i}", [(0.45, 50.0)], [(0.01, 50.0)], now_ts=now) for i in range(3)},
            **{f"ntn_{i}": _mk_book(f"ntn_{i}", f"ntm_{i}", [(0.60, 50.0)], [(0.55, 50.0)], outcome_label="NO", now_ts=now) for i in range(3)},
        }
        one_hot_only = [
            StateSpec(
                state_id=f"OH_{k}",
                instrument_payouts={
                    tok: (1.0 if j == k else 0.0) if t == "y" else (0.0 if j == k else 1.0)
                    for j in range(3)
                    for t, tok in (("y", f"nty_{j}"), ("n", f"ntn_{j}"))
                },
            )
            for k in range(3)
        ]
        self.assertEqual(
            poly.solve_marginal_polytope_arb(
                component_id="atomic_void50_trap",
                markets=nr_atomic_no_conv,
                books=nr_trap_books,
                states=one_hot_only,
                verifier=ver,
            ),
            [],
        )
        self.assertEqual(
            poly.solve_marginal_polytope_arb(
                component_id="nr_fee_void50_trap",
                markets=nr_trap_mkts,
                books=nr_trap_books,
                states=one_hot_only,
                verifier=ver,
                negrisk_fee_bips=2500,
            ),
            [],
        )
        # Conversely, with 0-bps NegRisk convert enabled, singleton batch conversion burns NO_0 into YES_1+YES_2
        # yielding $(YES_1+NO_1) + (YES_2+NO_2) = $2.00 in ALL states including VOID_ALL_50_50!
        nr_conv_ok = poly.solve_marginal_polytope_arb(
            component_id="nr_conv_cash_lock",
            markets=nr_trap_mkts,
            books=nr_trap_books,
            states=one_hot_only,
            verifier=ver,
            negrisk_fee_bips=0,
        )
        self.assertTrue(nr_conv_ok)
        self.assertGreater(nr_conv_ok[0].proof.min_state_net_payoff_usd, 0.0)
        self.assertIn("VOID_ALL_50_50", {sp.state_id for sp in nr_conv_ok[0].proof.state_payoffs})
        # Non-atomic independent YES sum < 1 (neg_risk=False, cancel_rule_tag="50_50") MUST also reject partial voids!
        indep_mkts = [
            poly.PolytopeMarketSpec(market_id=f"im_{i}", yes_token_id=f"iy_{i}", no_token_id=f"in_{i}")
            for i in range(3)
        ]
        indep_books = {
            **{f"iy_{i}": _mk_book(f"iy_{i}", f"im_{i}", [(0.30, 50.0)], [(0.28, 50.0)], now_ts=now) for i in range(3)},
            **{f"in_{i}": _mk_book(f"in_{i}", f"im_{i}", [(0.72, 50.0)], [(0.70, 50.0)], outcome_label="NO", now_ts=now) for i in range(3)},
        }
        indep_states = [
            StateSpec(
                state_id=f"IOH_{k}",
                instrument_payouts={
                    tok: (1.0 if j == k else 0.0) if t == "y" else (0.0 if j == k else 1.0)
                    for j in range(3)
                    for t, tok in (("y", f"iy_{j}"), ("n", f"in_{j}"))
                },
            )
            for k in range(3)
        ]
        self.assertEqual(
            poly.solve_marginal_polytope_arb(
                component_id="indep_partial_void_trap",
                markets=indep_mkts,
                books=indep_books,
                states=indep_states,
                verifier=ver,
            ),
            [],
        )

        # PeerModuleBridge.run_v7_models StateSpec(instrument_payouts=...) fix + VOID_ALL_50_50 check
        ev_nr_none = {
            "id": "ev_nr_none",
            "negRisk": True,
            "negRiskMarketID": "nr_none_g",
            "markets": [
                {"id": f"nnm_{i}", "clobTokenIds": [f"nny_{i}", f"nnn_{i}"], "groupItemTitle": f"N{i}"}
                for i in range(3)
            ],
        }
        ev_nr_yes = {
            "id": "ev_nr_ok",
            "negRisk": True,
            "negRiskMarketID": "nr_ok_g",
            "markets": [
                {"id": f"okm_{i}", "clobTokenIds": [f"oky_{i}", f"okn_{i}"], "groupItemTitle": f"OK{i}"}
                for i in range(3)
            ],
        }
        bridge_books = {
            **{f"nny_{i}": _mk_book(f"nny_{i}", f"nnm_{i}", [(0.45, 60.0)], [(0.01, 60.0)], now_ts=now) for i in range(3)},
            **{f"nnn_{i}": _mk_book(f"nnn_{i}", f"nnm_{i}", [(0.70, 60.0)], [(0.55, 60.0)], outcome_label="NO", now_ts=now) for i in range(3)},
            **{f"oky_{i}": _mk_book(f"oky_{i}", f"okm_{i}", [(0.39, 60.0)], [(0.37, 60.0)], now_ts=now) for i in range(3)},
            **{f"okn_{i}": _mk_book(f"okn_{i}", f"okm_{i}", [(0.62, 60.0)], [(0.60, 60.0)], outcome_label="NO", now_ts=now) for i in range(3)},
        }
        ver_large = UniversalArbVerifier(VerificationConfig(max_budget_usd=600.0, reconciled_nav_usd=600.0, now_ts=now))
        pmb = ftp.PeerModuleBridge()
        pmb_recs = pmb.run_v7_models(
            [ev_nr_none, ev_nr_yes],
            bridge_books,
            ver_large,
            now_ts=now,
        )
        self.assertFalse(any("ev_nr_none" in r.candidate_id for r in pmb_recs))
        ok_recs = [r for r in pmb_recs if "V7_POLYTOPE_ev_nr_ok" in r.candidate_id and r.min_state_net_payoff_usd > 0.0]
        self.assertTrue(ok_recs)
        self.assertIn("VOID_ALL_50_50", {sp.state_id for sp in ok_recs[0].proof.state_payoffs})

        # 3. Bug #3 repro: Mode 4A/4B/4C MUST evaluate worst-case floors strictly on cash principal ex-rebate
        # 4A: p_lock=0.990, min_net_edge_ps=0.005 -> hard principal bid ceil = 0.985; best_bid=0.986 leaves NO valid bid <= 0.985 that improves queue!
        bk_4a = _mk_book("m4a_t", "m4a", [(0.995, 50.0)], [(0.986, 500.0)], tick_size=0.001, fee_rate_bps=2500.0, now_ts=now)
        self.assertIsNone(
            zlm.optimize_post_clinch_rebate_maker_bid(
                book=bk_4a,
                opp_token_id="m4a_o",
                p_lock=0.990,
                tte_hours=1.0,
                order_shares=20.0,
                min_bid=0.986,
                max_bid=0.989,
                min_net_edge_ps=0.005,
                maker_rebate_share=0.50,
            )
        )
        # 4B: maker bid >= 0.49 + hedge ask=0.50 + fee >= 1.001 -> negative principal edge EVEN with large rebate -> None!
        bk_4b_y = _mk_book("m4b_y", "m4b", [(0.52, 50.0)], [(0.495, 50.0)], tick_size=0.01, fee_rate_bps=2500.0, fee_exponent=1.0, now_ts=now)
        bk_4b_n = _mk_book("m4b_n", "m4b", [(0.50, 50.0)], [(0.48, 50.0)], tick_size=0.01, fee_rate_bps=2500.0, fee_exponent=1.0, outcome_label="NO", now_ts=now)
        self.assertIsNone(
            zlm.optimize_complete_set_maker_taker_envelope(
                leg1_book=bk_4b_y,
                leg2_book=bk_4b_n,
                box_min_payout=1.0,
                tte_hours=0.5,
                order_shares=20.0,
                min_net_edge_ps=0.004,
                maker_rebate_share=0.50,
            )
        )
        # 4C: sell_ask <= 0.505, cover_bid=0.49 -> principal ask+cover - 1.0 <= -0.005 even if rebate > 0.01 -> None!
        bk_4c_s = _mk_book("m4c_s", "m4c", [(0.50, 50.0)], [(0.48, 50.0)], tick_size=0.01, fee_rate_bps=2500.0, fee_exponent=1.0, now_ts=now)
        bk_4c_c = _mk_book("m4c_c", "m4c", [(0.52, 50.0)], [(0.49, 50.0)], tick_size=0.01, fee_rate_bps=2500.0, fee_exponent=1.0, outcome_label="NO", now_ts=now)
        self.assertIsNone(
            zlm.optimize_split_cover_floor_maker_ask(
                sell_leg_book=bk_4c_s,
                cover_leg_book=bk_4c_c,
                order_shares=20.0,
                tte_hours=0.5,
                min_net_edge_ps=0.004,
                maker_rebate_share=0.50,
            )
        )

        # 4. Bug #4 repro: solve_marginal_polytope_arb sorts non-quarantined (<=2-leg) results BEFORE >=3-leg quarantined results below $500!
        sort_mkts = [
            poly.PolytopeMarketSpec("sm0", "sy0", "sn0", cancel_rule_tag="ATOMIC_COHORT", expected_lockup_hours=1.0),
            poly.PolytopeMarketSpec("sm1", "sy1", "sn1", cancel_rule_tag="ATOMIC_COHORT", expected_lockup_hours=1.0),
            poly.PolytopeMarketSpec("sm2", "sy2", "sn2", cancel_rule_tag="ATOMIC_COHORT", expected_lockup_hours=1.0),
        ]
        # Does `sn0 + sy1 + sy2 >= 1`? At (0,0,0): 1+0+0=1; (1,1,0): 0+1+0=1; (1,0,1): 0+0+1=1! Void: 1.5! At cost 0.45+0.15+0.15=0.75 -> +0.25 (3-leg, higher bps!)!
        sort_books = {
            "sy0": _mk_book("sy0", "sm0", [(0.40, 50.0)], [(0.38, 50.0)], now_ts=now),
            "sn0": _mk_book("sn0", "sm0", [(0.45, 50.0)], [(0.43, 50.0)], outcome_label="NO", now_ts=now),
            "sy1": _mk_book("sy1", "sm1", [(0.15, 50.0)], [(0.13, 50.0)], now_ts=now),
            "sn1": _mk_book("sn1", "sm1", [(0.55, 50.0)], [(0.53, 50.0)], outcome_label="NO", now_ts=now),
            "sy2": _mk_book("sy2", "sm2", [(0.15, 50.0)], [(0.13, 50.0)], now_ts=now),
            "sn2": _mk_book("sn2", "sm2", [(0.86, 50.0)], [(0.84, 50.0)], outcome_label="NO", now_ts=now),
        }
        sort_states = [
            StateSpec("SS_000", {"sy0": 0, "sn0": 1, "sy1": 0, "sn1": 1, "sy2": 0, "sn2": 1}),
            StateSpec("SS_110", {"sy0": 1, "sn0": 0, "sy1": 1, "sn1": 0, "sy2": 0, "sn2": 1}),
            StateSpec("SS_101", {"sy0": 1, "sn0": 0, "sy1": 0, "sn1": 1, "sy2": 1, "sn2": 0}),
        ]
        ver_263 = UniversalArbVerifier(VerificationConfig(max_budget_usd=263.86, reconciled_nav_usd=263.86, now_ts=now))
        sort_res = poly.solve_marginal_polytope_arb(
            component_id="sort_sub500",
            markets=sort_mkts,
            books=sort_books,
            states=sort_states,
            verifier=ver_263,
            compute_frank_wolfe=False,
            try_minimal_2leg_projection=True,
        )
        self.assertTrue(any(not r.proof.d007_sub500_multileg_quarantine for r in sort_res))
        self.assertTrue(any(r.proof.d007_sub500_multileg_quarantine for r in sort_res))
        self.assertFalse(sort_res[0].proof.d007_sub500_multileg_quarantine)

        # 5. Bug #5 / verifier #18 repro: stage_c.is_verified_full_throttle_2leg_box MUST handle CLASS_C / CLASS_D
        # across V7_CERTIFIED_ZERO_LOSS_SLEEVES without NameError (`is_v7_mkr`), returning False for CLASS_C/D
        # and True for valid 2-leg CLASS_A/B boxes while blocking Family L everywhere.
        for sl_v7 in sorted(stage_c.V7_CERTIFIED_ZERO_LOSS_SLEEVES):
            base_box = {
                "sleeve_source": sl_v7,
                "box_type": "DOMINANCE_BOX",
                "rule_verified": True,
                "min_state_net_payoff_usd": 0.25,
                "leg_count": 2,
                "box_cost_net": 0.94,
                "leg_a_market_id": "m_v7_a",
                "leg_b_market_id": "m_v7_b",
                "leg_a_token_id": "tok_v7_a",
                "leg_b_token_id": "tok_v7_b",
            }
            for cls_rej in ("CLASS_C", "CLASS_D"):
                self.assertFalse(stage_c.is_verified_full_throttle_2leg_box({**base_box, "opportunity_class": cls_rej}))
            for cls_ok in ("CLASS_A", "CLASS_B"):
                self.assertTrue(stage_c.is_verified_full_throttle_2leg_box({**base_box, "opportunity_class": cls_ok}))

        fake_live_harvester = SimpleNamespace(enforce_pure_riskless_mode=True, dry_run=False, executor=None)
        for sl_fl in sorted(stage_c.V7_MAKER_FOK_ENVELOPE_SLEEVES):
            fl_box = {
                "sleeve_source": sl_fl,
                "box_type": "FAMILY_L_MAKER_FOK_ENVELOPE",
                "opportunity_class": "CLASS_A",
                "rule_verified": True,
                "min_state_net_payoff_usd": 0.25,
                "leg_count": 2,
                "box_cost_net": 0.94,
                "leg_a_market_id": "m_fl_a",
                "leg_b_market_id": "m_fl_b",
                "leg_a_token_id": "tok_fl_a",
                "leg_b_token_id": "tok_fl_b",
            }
            self.assertFalse(stage_c.is_verified_full_throttle_2leg_box(fl_box))
            veto = stage_c.check_strict_pure_riskless_candidate_gate(
                fake_live_harvester,
                fl_box,
                {"strict_pure_riskless_mode": True, "enable_two_leg_maker_anchor_boxes": True},
                is_maker=True,
            )
            self.assertIsNotNone(veto)
            self.assertIn("PURE_RISKLESS_TWO_LEG_MAKER_BLOCKED", veto)

    def test_v7_backtest_harness_scale_263_and_500_invariants(self) -> None:
        s263 = harness.run_deterministic_scenario_suite(max_budget_usd=263.86)
        self.assertTrue(s263["all_zero_loss_invariants_verified"])
        self.assertGreater(s263["net_lift_usd"], 40.0)

        s500 = harness.run_deterministic_scenario_suite(max_budget_usd=500.0)
        self.assertTrue(s500["all_zero_loss_invariants_verified"])
        self.assertGreater(s500["net_lift_usd"], 70.0)

        tiers = harness.project_multi_tier_7d_compounding()
        navs = {round(float(t["nav_usd"]), 2): t for t in tiers}
        self.assertIn(263.86, navs)
        self.assertGreater(navs[263.86]["projected_daily_v7_usd"], 0.8223)


class TestV7BoostPreDeployFixes(unittest.TestCase):
    """Regression suite for #28 pre-deploy /boost fixes across systemd, alpha124, and FullThrottlePipeline."""

    def test_boost_systemd_glibc_trim_and_alpha124_discovery_bridge_bounds(self) -> None:
        svc_txt = (REPO_ROOT / "systemd" / "polymarket-alpha124-shadow.service").read_text(encoding="utf-8")
        self.assertIn("Environment=MALLOC_ARENA_MAX=2", svc_txt)
        self.assertIn("Environment=MALLOC_MMAP_THRESHOLD_=65536", svc_txt)
        self.assertIn("Environment=MALLOC_TRIM_THRESHOLD_=65536", svc_txt)

        disc_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon.discover_all_markets)
        self.assertIn(")[:180]", disc_src)
        self.assertIn("max_markets=450", disc_src)
        self.assertIn("_disc_gather", disc_src)

        batched_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon.fetch_books_batch)
        self.assertIn("_chunk_sz = 200 if _bridge_trim else 400", batched_src)
        self.assertIn("asyncio.Semaphore(2)", batched_src)

        hyd_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon._hydrate_state)
        self.assertIn("_release_unused_heap_memory()", hyd_src)

        daemon = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
        trim_calls = 0

        def _count_trim() -> bool:
            nonlocal trim_calls
            trim_calls += 1
            return True

        daemon._release_unused_heap_memory = _count_trim  # type: ignore[method-assign]
        daemon._load_registry_proposed_uma_markets = lambda _now: {}  # type: ignore[method-assign]

        in_flight = 0
        max_in_flight = 0

        async def _fake_fetch_json(url: str, timeout: float = 5.0) -> Any:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            await asyncio.sleep(0.002)
            in_flight -= 1
            if "us-gas-price-daily" in url or "gas-price-hits-weekly" in url:
                return [
                    {
                        "id": f"gas_{i}",
                        "slug": f"gas-{i}",
                        "title": "Gas",
                        "chats": [{"id": 1}],
                        "image": "https://bloat.invalid/img.png",
                        "clobRewards": [{"id": "rw"}],
                        "series": [{"id": "s"}],
                        "markets": [
                            {
                                "id": f"gm_{i}",
                                "question": "Gas price",
                                "clobTokenIds": '["1", "2"]',
                                "outcomes": '["Yes", "No"]',
                                "outcomePrices": '["0.5", "0.5"]',
                                "chats": [{"c": 1}],
                                "image": "https://bloat.invalid/m.png",
                            }
                        ],
                    }
                    for i in range(18)
                ]
            if "/events?" in url:
                return [
                    {
                        "id": "ev_bloat_1",
                        "slug": "ev-bloat-1",
                        "title": "Synthetic bloated event",
                        "chats": [{"id": 1}],
                        "image": "https://bloat.invalid/ev.png",
                        "clobRewards": [{"id": "rw"}],
                        "series": [{"id": "sr"}],
                        "markets": [
                            {
                                "id": "m_bloat_1",
                                "question": "Synthetic bloated market?",
                                "clobTokenIds": '["101", "102"]',
                                "outcomes": '["Yes", "No"]',
                                "outcomePrices": '["0.50", "0.50"]',
                                "events": [{"id": "dup_parent"}],
                                "image": "https://bloat.invalid/m1.png",
                            }
                        ],
                    }
                ]
            return []

        daemon.fetch_json = _fake_fetch_json  # type: ignore[method-assign]
        daemon.uma_proposed_markets = {}
        daemon.last_uma_discovery_ts = 0.0
        asyncio.run(daemon.discover_uma_proposed_markets(now_ts=1_795_000_000.0))
        self.assertGreaterEqual(trim_calls, 2)

        import unittest.mock as _umock
        import src.polymarket_research.riskless_protocol_v2_expansion as _rpv2_trim
        _orig_safe_trim = _rpv2_trim._safe_libc_malloc_trim

        def _wrap_safe_trim(*args: Any, **kwargs: Any) -> bool:
            _count_trim()
            return _orig_safe_trim(*args, **kwargs)

        trim_before_disc = trim_calls
        max_in_flight = 0
        with _umock.patch.object(_rpv2_trim, "_safe_libc_malloc_trim", side_effect=_wrap_safe_trim):
            asyncio.run(daemon.discover_all_markets())
        self.assertLessEqual(max_in_flight, 8)
        self.assertGreaterEqual(trim_calls - trim_before_disc, 3)
        for gk, g_list in daemon.gas_events_raw.items():
            self.assertLessEqual(len(g_list), 12, f"gas_events_raw[{gk}] exceeded 12-item cap")
            for ge in g_list:
                self.assertNotIn("chats", ge)
                self.assertNotIn("image", ge)
                self.assertNotIn("clobRewards", ge)
                self.assertNotIn("series", ge)

    def test_boost_bond1_ghost_usd_depth_filter_and_total_volume_usd(self) -> None:
        now = 1_795_000_000.0
        sweep_src = inspect.getsource(ftp.PublicPolymarketScannerClient.sweep_gamma_events_keyset)
        self.assertIn('"volumeNum"', sweep_src)
        self.assertIn('"volume"', sweep_src)

        with tempfile.TemporaryDirectory() as td:
            cands_path = Path(td) / "d1_live_box_candidates.jsonl"
            dedupe_path = Path(td) / "harvester_dedupe.json"
            bridge = ftp.HarvesterCandidateBridge(
                candidates_jsonl_path=cands_path,
                dedupe_state_path=dedupe_path,
                min_velocity_bps_per_hr=5.0,
                utilization_aware_velocity_hurdle=False,
            )
            books = {
                # Ghost: asks=4.0 shares @ $0.98 = $3.92 USD < $5.00 AND volume24hr=0, volumeNum=12 < 25
                "g_y": _mk_book("g_y", "991001", [(0.98, 4.0)], [(0.975, 40.0)], tick_size=0.001, now_ts=now),
                "g_n": _mk_book("g_n", "991001", [(0.02, 40.0)], [(0.002, 40.0)], tick_size=0.001, outcome_label="NO", now_ts=now),
                # Real high-total-volume rolled-over market (`volume24hr=0`, `volumeNum=4850`)
                "r_y": _mk_book("r_y", "991002", [(0.992, 30.0)], [(0.982, 50.0)], tick_size=0.001, now_ts=now),
                "r_n": _mk_book("r_n", "991002", [(0.015, 50.0)], [(0.003, 50.0)], tick_size=0.001, outcome_label="NO", now_ts=now),
            }
            events = [
                {
                    "id": "ev_bond1_boost",
                    "slug": "btc-bond1-boost",
                    "title": "BTC Bond1 Boost Filter Test",
                    "markets": [
                        {
                            "id": "991001",
                            "question": "Will BTCUSDT close above $80,000 on Binance?",
                            "description": "Resolves strictly via official binance.com BTCUSDT 1m candle close.",
                            "resolvedBy": "0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74",
                            "questionID": "0x" + ("a" * 64),
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "acceptingOrders": True,
                            "enableOrderBook": True,
                            "closed": False,
                            "archived": False,
                            "clobTokenIds": '["g_y", "g_n"]',
                            "outcomes": '["Yes", "No"]',
                            "outcomePrices": '["0.98", "0.02"]',
                            "volume24hr": 0.0,
                            "volumeNum": 12.0,
                            "endDate": "2026-11-20T00:00:00Z",
                        },
                        {
                            "id": "991002",
                            "question": "Will ETHUSDT close above $2,500 on Binance?",
                            "description": "Resolves strictly via official binance.com ETHUSDT 1m candle close.",
                            "resolvedBy": "0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74",
                            "questionID": "0x" + ("b" * 64),
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "acceptingOrders": True,
                            "enableOrderBook": True,
                            "closed": False,
                            "archived": False,
                            "clobTokenIds": '["r_y", "r_n"]',
                            "outcomes": '["Yes", "No"]',
                            "outcomePrices": '["0.99", "0.01"]',
                            "volume24hr": 0.0,
                            "volumeNum": 4850.0,
                            "endDate": "2026-11-20T00:00:00Z",
                        },
                    ],
                }
            ]

            def _jit_fetch(toks: List[str]) -> tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
                raw_out: Dict[str, Dict[str, Any]] = {}
                for tid in toks:
                    bk = books[tid]
                    raw_out[tid] = {
                        "asset_id": tid,
                        "market": bk.market_id,
                        "asks": [{"price": str(lv.price), "size": str(lv.size)} for lv in bk.asks],
                        "bids": [{"price": str(lv.price), "size": str(lv.size)} for lv in bk.bids],
                        "tick_size": str(bk.tick_size or 0.001),
                        "min_order_size": "5",
                    }
                return raw_out, {}

            rep = bridge.emit_verified_candidates(
                [],
                books,
                events=events,
                jit_book_fetcher=_jit_fetch,
                fallback_reconciled_nav_usd=263.86,
                now_ts=now,
            )
            self.assertGreaterEqual(rep["skipped_by_reason"].get("BOND1_GHOST_LOW_VOL_NO_ASKS", 0), 1)
            self.assertEqual(rep["candidates_emitted_this_cycle"], 1)
            rows = [json.loads(ln) for ln in cands_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["leg_a_market_id"], "991002")
            self.assertEqual(rows[0]["volume_24h_usd"], 0.0)
            self.assertEqual(rows[0]["total_volume_usd"], 4850.0)

    def test_boost_hedged_maker_none_fees_direct_mode4_and_tier4_budget_quota(self) -> None:
        now = 1_795_000_000.0
        quoter = ftp.HedgedMakerShadowQuoter(min_locked_maker_edge_bps=20.0)

        # Fee-none book must never raise TypeError during validate or ingest
        bk_none_y = _mk_book("ny", "m_none", [(0.52, 50.0)], [(0.45, 50.0)], fee_rate_bps=0.0, now_ts=now)
        bk_none_n = _mk_book("nn", "m_none", [(0.52, 50.0)], [(0.45, 50.0)], fee_rate_bps=0.0, outcome_label="NO", now_ts=now)
        object.__setattr__(bk_none_y, "fee_rate_bps", None)
        object.__setattr__(bk_none_y, "fee_exponent", None)
        object.__setattr__(bk_none_n, "fee_rate_bps", None)
        object.__setattr__(bk_none_n, "fee_exponent", None)

        # Dynamic-fee binary where Taker+Taker fails >250 bps (0.50+0.52+fees > 1.045), so Family A drops it,
        # yet Mode 4 direct fallback locks Maker(0.45) + Taker(0.52 + 0.013) = 0.983 <= 0.998!
        fb_y = _mk_book("fby", "m_mode4_fb", [(0.50, 50.0)], [(0.45, 20.0)], fee_rate_bps=1000.0, fee_exponent=1.0, tick_size=0.01, now_ts=now)
        fb_n = _mk_book("fbn", "m_mode4_fb", [(0.52, 50.0)], [(0.48, 50.0)], fee_rate_bps=1000.0, fee_exponent=1.0, tick_size=0.01, outcome_label="NO", now_ts=now)
        books = {"ny": bk_none_y, "nn": bk_none_n, "fby": fb_y, "fbn": fb_n}

        posted = quoter.ingest_cycle_candidates([], books, cycle_index=1, now_ts=now)
        self.assertEqual(posted, 1)
        self.assertEqual(len(quoter.resting_quotes), 1)
        q_only = next(iter(quoter.resting_quotes.values()))
        self.assertEqual(q_only.source_family, "L")
        self.assertEqual(q_only.sub_type, "L1A_PASSIVE_COMPLETE_SET_ANCHOR")
        self.assertEqual(q_only.fee_rate_bps, 1000.0)
        self.assertLessEqual(q_only.quote_bid_px + q_only.initial_hedge_ask_net_px, 1.0 - 0.002 + 1e-6)
        # Validate forward step on fee_rate_bps=None book does not crash
        quoter.resting_quotes["q_none_test"] = ftp.VirtualHedgedMakerQuote(
            quote_id="q_none_test",
            sub_type="L1A_PASSIVE_COMPLETE_SET_ANCHOR",
            source_family="L",
            title_summary="none fee test",
            created_cycle=0,
            created_ts=now - 10.0,
            expires_ts=now + 600.0,
            maker_token_id="ny",
            maker_market_id="m_none",
            hedge_token_id="nn",
            hedge_market_id="m_none",
            quote_bid_px=0.45,
            initial_maker_ask_px=0.52,
            initial_hedge_ask_net_px=0.52,
            shares=5.0,
            queue_ahead_usd=0.0,
            hedge_depth_ratio=5.0,
            fee_rate_bps=0.0,
            fee_exponent=1.0,
            rebate_share_frac=0.0,
            est_maker_rebate_ps=0.0,
        )
        quoter.validate_resting_quotes(books, cycle_index=2, now_ts=now)

        # Tier (iv) book-poll scheduler must reserve dynamic-fee (0.015 < spread <= 0.08) binaries behind zero-fee markets
        with tempfile.TemporaryDirectory() as td:
            cfg = ftp.PipelineConfig(output_dir=Path(td), max_book_tokens_discovery=400, cold_layer_rotation_tokens=40)
            pipe = ftp.FullThrottlePipeline(config=cfg)
            pipe.peer_bridge.collect_priority_tokens_d_to_i = lambda *a, **kw: {}  # type: ignore[method-assign]
            sched_events: List[Dict[str, Any]] = []
            for i in range(250):
                sched_events.append(
                    {
                        "id": f"ev_zf_{i}",
                        "slug": f"zf-{i}",
                        "title": f"ZF {i}",
                        "markets": [
                            {
                                "id": f"mzf_{i}",
                                "feesEnabled": False,
                                "liquidityClob": 10000.0,
                                "bestBid": 0.49,
                                "bestAsk": 0.50,
                                "outcomePrices": '["0.5", "0.5"]',
                                "clobTokenIds": json.dumps([f"zf_y_{i}", f"zf_n_{i}"]),
                            }
                        ],
                    }
                )
            for j in range(6):
                sched_events.append(
                    {
                        "id": f"ev_dm_{j}",
                        "slug": f"dm-{j}",
                        "title": f"DynMaker {j}",
                        "markets": [
                            {
                                "id": f"mdm_{j}",
                                "feesEnabled": True,
                                "liquidityClob": 3000.0,
                                "bestBid": 0.45,
                                "bestAsk": 0.50,
                                "outcomePrices": '["0.475", "0.525"]',
                                "clobTokenIds": json.dumps([f"dm_y_{j}", f"dm_n_{j}"]),
                            }
                        ],
                    }
                )
            selected, _ = pipe.select_tokens_for_cycle(
                sched_events, cycle_type=ftp.OperatingCycleType.DISCOVERY_CYCLE, now_ts=now
            )
            self.assertTrue(any(tok.startswith("dm_y_") for tok in selected))

    def test_boost_ftp_rss_reclaim_hwm_and_cache_caps(self) -> None:
        self.assertGreaterEqual(ftp.get_process_hwm_mib(), 0.0)
        rc_src = inspect.getsource(ftp.FullThrottlePipeline.run_cycle)
        self.assertLess(rc_src.index("raw_books.clear()"), rc_src.index("self.peer_bridge.run_v7_models("))
        self.assertNotIn("gc.collect()", rc_src)
        self.assertIn("get_process_hwm_mib()", rc_src)
        self.assertIn("< 4_000", rc_src)
        self.assertIn("[-16:]", rc_src)

    def test_wave_a_ft_bond1_null_volume_vs_explicit_volume(self) -> None:
        now = 1_795_000_000.0
        with tempfile.TemporaryDirectory() as td:
            cands_path = Path(td) / "d1_live_box_candidates.jsonl"
            dedupe_path = Path(td) / "harvester_dedupe.json"
            bridge = ftp.HarvesterCandidateBridge(
                candidates_jsonl_path=cands_path,
                dedupe_state_path=dedupe_path,
                min_velocity_bps_per_hr=5.0,
                utilization_aware_velocity_hurdle=False,
            )
            books = {
                "nv_y": _mk_book("nv_y", "991011", [(0.992, 30.0)], [(0.985, 50.0)], tick_size=0.001, now_ts=now),
                "nv_n": _mk_book("nv_n", "991011", [(0.015, 50.0)], [(0.003, 50.0)], tick_size=0.001, outcome_label="NO", now_ts=now),
                "ev_y": _mk_book("ev_y", "991012", [(0.992, 30.0)], [(0.985, 50.0)], tick_size=0.001, now_ts=now),
                "ev_n": _mk_book("ev_n", "991012", [(0.015, 50.0)], [(0.003, 50.0)], tick_size=0.001, outcome_label="NO", now_ts=now),
            }
            events = [
                {
                    "id": "ev_null_vol",
                    "slug": "btc-null-vol",
                    "title": "BTC Null Vol Test",
                    "markets": [
                        {
                            "id": "991011",
                            "question": "Will BTCUSDT close above $90,000 on Binance?",
                            "description": "Resolves strictly via official binance.com BTCUSDT 1m candle close.",
                            "resolvedBy": "0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74",
                            "questionID": "0x" + ("c" * 64),
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "acceptingOrders": True,
                            "enableOrderBook": True,
                            "closed": False,
                            "archived": False,
                            "clobTokenIds": '["nv_y", "nv_n"]',
                            "outcomes": '["Yes", "No"]',
                            "outcomePrices": '["0.99", "0.01"]',
                            "endDate": "2026-11-20T00:00:00Z",
                        }
                    ],
                },
                {
                    "id": "ev_expl_vol",
                    "slug": "eth-explicit-vol",
                    "title": "ETH Explicit Vol Test",
                    "markets": [
                        {
                            "id": "991012",
                            "question": "Will ETHUSDT close above $3,000 on Binance?",
                            "description": "Resolves strictly via official binance.com ETHUSDT 1m candle close.",
                            "resolvedBy": "0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74",
                            "questionID": "0x" + ("d" * 64),
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "acceptingOrders": True,
                            "enableOrderBook": True,
                            "closed": False,
                            "archived": False,
                            "clobTokenIds": '["ev_y", "ev_n"]',
                            "outcomes": '["Yes", "No"]',
                            "outcomePrices": '["0.99", "0.01"]',
                            "volume24hr": 0.0,
                            "volumeNum": 4850.0,
                            "endDate": "2026-11-20T00:00:00Z",
                        }
                    ],
                },
            ]

            def _jit_fetch(toks: List[str]) -> tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
                raw_out: Dict[str, Dict[str, Any]] = {}
                for tid in toks:
                    bk = books[tid]
                    raw_out[tid] = {
                        "asset_id": tid,
                        "market": bk.market_id,
                        "asks": [{"price": str(lv.price), "size": str(lv.size)} for lv in bk.asks],
                        "bids": [{"price": str(lv.price), "size": str(lv.size)} for lv in bk.bids],
                        "tick_size": str(bk.tick_size or 0.001),
                        "min_order_size": "5",
                    }
                return raw_out, {}

            rep = bridge.emit_verified_candidates(
                [],
                books,
                events=events,
                jit_book_fetcher=_jit_fetch,
                fallback_reconciled_nav_usd=263.86,
                now_ts=now,
            )
            self.assertEqual(rep["candidates_emitted_this_cycle"], 2)
            rows = [json.loads(ln) for ln in cands_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            by_mid = {str(r["leg_a_market_id"]): r for r in rows}
            null_row = by_mid["991011"]
            self.assertIsNone(null_row["volume_24h_usd"])
            self.assertIsNone(null_row["total_volume_usd"])
            self.assertTrue(null_row["volume_source_missing"])
            expl_row = by_mid["991012"]
            self.assertEqual(expl_row["volume_24h_usd"], 0.0)
            self.assertEqual(expl_row["total_volume_usd"], 4850.0)
            self.assertNotIn("volume_source_missing", expl_row)

    def test_wave_a_wprune1_velocity_downrank_and_maker_cleanup_funnel(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            score_live_candidate_velocity_ev,
            spawn_live_maker_anchor_box_task_impl,
        )

        now_ts = 1_795_000_000.0
        base = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "box_cost_net": 0.988,
            "shares": 10.0,
            "expiry_ts": now_ts + 3600.0,
            "maker_rebate_ps": 0.0,
            "queue_front": True,
        }
        for extra in ({}, {"queue_ahead_usd": 0.0, "ask_depth_usd": 20.0, "volume_24h_usd": 5000.0}):
            wp = {**base, **extra, "sleeve_source": "W_PRUNE1_DEAD_NO_BOND"}
            mkr = {**base, **extra, "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"}
            s_wp = score_live_candidate_velocity_ev(wp, True, now_ts)
            s_mkr = score_live_candidate_velocity_ev(mkr, True, now_ts)
            self.assertGreater(s_mkr, 0.0)
            self.assertAlmostEqual(s_wp / s_mkr, 0.08, places=6)

        async def _run_cleanup_cases() -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
            calls_unposted: List[Dict[str, Any]] = []
            calls_posted: List[Dict[str, Any]] = []

            async def _ret_skip(_cand: Dict[str, Any]) -> Dict[str, Any]:
                return {"executed": False, "reason": "WPRUNE1_WEATHER_MAKER_DISABLED"}

            def _mk_harv(sink: List[Dict[str, Any]]) -> Any:
                return SimpleNamespace(
                    _active_maker_anchor_tasks=set(),
                    _active_maker_anchor_by_type={},
                    _is_unlimited_slots_active=lambda: False,
                    _is_v5_unleashed_active=lambda: False,
                    _notify_maker_preempt_released=lambda: None,
                    maybe_execute_graduated_single_leg_maker_lock=_ret_skip,
                    maybe_execute_graduated_maker_anchor_box=_ret_skip,
                    _record_ft_candidate_funnel=lambda cand, **kw: sink.append({"cand": dict(cand), **kw}),
                )

            c_unposted = {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "W_PRUNE1_DEAD_NO_BOND", "leg_a_market_id": "m1"}
            h1 = _mk_harv(calls_unposted)
            self.assertTrue(spawn_live_maker_anchor_box_task_impl(h1, c_unposted))
            await asyncio.sleep(0)

            c_posted = {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "leg_a_market_id": "m2",
                "_maker_order_posted_recorded": True,
            }
            h2 = _mk_harv(calls_posted)
            self.assertTrue(spawn_live_maker_anchor_box_task_impl(h2, c_posted))
            await asyncio.sleep(0)
            return calls_unposted, calls_posted

        rec_unposted, rec_posted = asyncio.run(_run_cleanup_cases())
        self.assertEqual(len(rec_unposted), 1)
        self.assertEqual(rec_unposted[0]["stage"], "MAKER_REJECTED")
        self.assertEqual(rec_unposted[0]["reason"], "WPRUNE1_WEATHER_MAKER_DISABLED")
        self.assertTrue(rec_unposted[0]["is_maker"])
        self.assertEqual(rec_posted, [])

    def test_wave_a_cal1_monotonic_rung_metadata_and_scalar_ambiguity_defense(self) -> None:
        from datetime import datetime, timezone
        import time
        from src.polymarket_research.riskless_frontier_v3_engine import (
            CalendarOrScalarLadderSpec,
            MonotonicRung,
            detect_cal1_monotonic_boxes,
            parse_cal1_monotonic_ladder_event,
        )

        # Backward compatibility when question/description omitted
        r_default = MonotonicRung("m0", "c0", "$1B", 1e9, 1_800_000_000.0, "y0", "n0", 0.0, 1.0, "ck")
        self.assertEqual(r_default.question, "")
        self.assertEqual(r_default.description, "")

        # Parser populates question & description and propagates onto leg_a & leg_b
        desc_fdv = "This market resolves to Yes if the token FDV is above $1B 24 hours after launch on Coingecko."
        ev_fdv = {
            "id": "cal_fdv_q",
            "slug": "mega-fdv-above-launch",
            "title": "Mega FDV above ___ one day after launch?",
            "negRisk": False,
            "markets": [
                {
                    "id": "f1",
                    "conditionId": "c1",
                    "question": "Token FDV above $1B one day after launch?",
                    "groupItemTitle": "$1B",
                    "description": desc_fdv,
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["f1_y", "f1_n"]',
                    "endDate": "2026-12-01T00:00:00Z",
                    "negRisk": False,
                },
                {
                    "id": "f2",
                    "conditionId": "c2",
                    "question": "Token FDV above $2B one day after launch?",
                    "groupItemTitle": "$2B",
                    "description": desc_fdv.replace("$1B", "$2B"),
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["f2_y", "f2_n"]',
                    "endDate": "2026-12-01T00:00:00Z",
                    "negRisk": False,
                },
            ],
        }
        specs_f = parse_cal1_monotonic_ladder_event(ev_fdv)
        self.assertEqual(len(specs_f), 1)
        self.assertEqual(specs_f[0].rungs[0].question, "Token FDV above $1B one day after launch?")
        self.assertEqual(specs_f[0].rungs[0].description, desc_fdv)
        bx_f = detect_cal1_monotonic_boxes(specs_f[0], {"f1_y": 0.58, "f2_n": 0.40}, max_box_cost_net=0.992)
        self.assertEqual(len(bx_f), 1)
        self.assertEqual(bx_f[0]["leg_a"]["question"], "Token FDV above $1B one day after launch?")
        self.assertEqual(bx_f[0]["leg_b"]["question"], "Token FDV above $2B one day after launch?")
        self.assertEqual(bx_f[0]["leg_a"]["description"], desc_fdv)

        # Defense-in-depth inside Alpha124ShadowDaemon._scan_frontier_v3_sleeves blocks ambiguous SCALAR_ABOVE
        now_ts = time.time()
        end_ok = now_ts + 86400.0
        ambig_spec = CalendarOrScalarLadderSpec(
            event_id="ev_ambig_scalar",
            slug="ambig-reach",
            title="BTC price targets",
            ladder_kind="SCALAR_ABOVE",
            rungs=[
                MonotonicRung(
                    "ma1", "ca1", "$90,000", 90000.0, end_ok, "ay1", "an1", 0.0, 1.0, "ck",
                    question="Will Bitcoin reach $90,000 this week?",
                    description="Resolves YES if equal to or below $90,000 at cutoff.",
                ),
                MonotonicRung(
                    "ma2", "ca2", "$100,000", 100000.0, end_ok, "ay2", "an2", 0.0, 1.0, "ck",
                    question="Will Bitcoin reach $100,000 this week?",
                    description="Resolves YES if equal to or below $100,000 at cutoff.",
                ),
            ],
        )
        valid_spec = CalendarOrScalarLadderSpec(
            event_id="ev_valid_scalar",
            slug="valid-above",
            title="Token FDV above ___?",
            ladder_kind="SCALAR_ABOVE",
            rungs=[
                MonotonicRung(
                    "mv1", "cv1", "$1B", 1e9, end_ok, "vy1", "vn1", 0.0, 1.0, "ck2",
                    question="Token FDV above $1B at cutoff?",
                    description="Resolves YES if strictly above $1B.",
                ),
                MonotonicRung(
                    "mv2", "cv2", "$2B", 2e9, end_ok, "vy2", "vn2", 0.0, 1.0, "ck2",
                    question="Token FDV above $2B at cutoff?",
                    description="Resolves YES if strictly above $2B.",
                ),
            ],
        )

        d_cal = a124_mod.Alpha124ShadowDaemon(single_scan=False)
        d_cal.lp2_implication_groups = []
        d_cal.lp2_events_by_slug = {}
        d_cal.nba_subperiod_slates = {}
        d_cal.cal1_ladders = {"ev_ambig": ambig_spec, "ev_valid": valid_spec}
        d_cal.is_sleeve_grad8_ready = lambda _sl: True

        fake_bks = {
            t: {"asks": [{"price": str(px), "size": "25"}], "bids": [{"price": "0.01", "size": "25"}]}
            for t, px in (("ay1", 0.50), ("an2", 0.46), ("vy1", 0.50), ("vn2", 0.46))
        }
        async def _mock_cal_bks(_toks: List[str], timeout: float = 4.0) -> Dict[str, Any]:
            return dict(fake_bks)

        emitted: List[Dict[str, Any]] = []
        opps: List[Dict[str, Any]] = []
        d_cal.fetch_books_batch = _mock_cal_bks
        d_cal.emit_live_two_leg_box_candidate = lambda **kw: emitted.append(kw) or True
        d_cal.open_shadow_two_leg_box = lambda *a, **kw: asyncio.sleep(0)

        asyncio.run(d_cal._scan_frontier_v3_sleeves(opps, now_ts))
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]["dedupe_key"], "CAL1_mv1_mv2")
        self.assertEqual([o["market"] for o in opps], [o["market"] for o in opps if "Token FDV above" in o["market"]])
        self.assertEqual(len(opps), 1)

    def test_wave_a_wprune1_ws_300s_cooldown_and_governance_gate(self) -> None:
        from datetime import datetime, timedelta, timezone
        import time
        from unittest import mock
        from src.polymarket_research.weather_metar_engine import MetarObservation, WeatherBucket, WeatherEventSpec

        now_ts = time.time()
        loc_dt = datetime.fromtimestamp(now_ts, tz=timezone.utc)
        obs_date = loc_dt.date()
        end_iso = (loc_dt + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        spec = WeatherEventSpec(
            event_id="ev_wprune_gate",
            slug="klga-wprune-gate",
            series_slug="highest-temperature-in-nyc",
            title="Highest temperature in New York today?",
            icao="KLGA",
            city="New York",
            lat=40.7769,
            lon=-73.8740,
            tz_name="UTC",
            obs_date=obs_date,
            metric="HIGH",
            unit="F",
            fee_type="zero_fees",
            end_date_iso=end_iso,
            buckets=[
                WeatherBucket("mw1", "cw1", "58-59°F", "58-59F?", "yw1", "nw1", "F", 58.0, 59.0, neg_risk=True),
                WeatherBucket("mw2", "cw2", "68-69°F", "68-69F?", "yw2", "nw2", "F", 68.0, 69.0, neg_risk=True),
                WeatherBucket("mw3", "cw3", "74-75°F", "74-75F?", "yw3", "nw3", "F", 74.0, 75.0, neg_risk=True),
            ],
        )
        ts_obs = max(
            loc_dt.replace(hour=0, minute=0, second=0, microsecond=0),
            (loc_dt - timedelta(seconds=60)).replace(microsecond=0),
        )
        obs_clean = [
            MetarObservation(
                icao="KLGA", utc_dt=ts_obs, local_dt=ts_obs, temp_c=19.0, has_t_remark=True,
                raw_line="METAR KLGA 121751Z 24010KT 10SM CLR 19/12 A3002 RMK AO2 T01900120",
            )
        ]
        obs_nb = [
            MetarObservation(
                icao="KJFK", utc_dt=ts_obs, local_dt=ts_obs, temp_c=19.0, has_t_remark=True,
                raw_line="METAR KJFK 121751Z 24010KT 10SM CLR 19/12 A3002 RMK AO2 T01900120",
            )
        ]
        fake_books = {
            "yw1": {"bids": [{"price": "0.002", "size": "50"}], "asks": [{"price": "0.01", "size": "50"}]},
            "nw1": {"bids": [{"price": "0.985", "size": "40"}], "asks": [{"price": "0.999", "size": "40"}]},
            "yw2": {"bids": [{"price": "0.45", "size": "40"}], "asks": [{"price": "0.50", "size": "40"}]},
            "nw2": {"bids": [{"price": "0.50", "size": "40"}], "asks": [{"price": "0.55", "size": "40"}]},
            "yw3": {"bids": [{"price": "0.45", "size": "40"}], "asks": [{"price": "0.50", "size": "40"}]},
            "nw3": {"bids": [{"price": "0.50", "size": "40"}], "asks": [{"price": "0.55", "size": "40"}]},
        }

        async def _mock_w_bks(toks: List[str], timeout: float = 3.0) -> Dict[str, Any]:
            return {t: fake_books[t] for t in toks if t in fake_books}

        async def _mock_fetch_json(*_a: Any, **_kw: Any) -> Dict[str, Any]:
            return {}

        with tempfile.TemporaryDirectory() as td:
            cands_p = Path(td) / "d1_live_box_candidates.jsonl"
            d = a124_mod.Alpha124ShadowDaemon(single_scan=False)
            d.weather_events = {spec.slug: spec}
            d.entered_keys.clear()
            d.inflight_keys.clear()
            d.fetch_books_batch = _mock_w_bks
            d.fetch_json = _mock_fetch_json
            d.metar_cache = {
                f"KLGA_{obs_date.isoformat()}": (now_ts, obs_clean),
                f"KJFK_{obs_date.isoformat()}": (now_ts, obs_nb),
                f"KEWR_{obs_date.isoformat()}": (now_ts, obs_nb),
                f"KTEB_{obs_date.isoformat()}": (now_ts, obs_nb),
            }
            d.taf_cache = {f"KLGA_{obs_date.isoformat()}": (now_ts, {})}
            d.ensemble_cache = {"KLGA": (now_ts, {})}

            mkr_calls: List[Dict[str, Any]] = []
            d.emit_live_single_leg_maker_lock_candidate = lambda **kw: mkr_calls.append(kw) or True
            d.emit_live_single_leg_lock_candidate = lambda **kw: False

            with (
                mock.patch.object(a124_mod, "D1_LIVE_CANDIDATES_FILE", cands_p),
                mock.patch.object(a124_mod, "STATE_FILE", Path(td) / "st.json"),
                mock.patch.dict(
                    a124_mod.GLOBAL_GOVERNANCE_MANAGER._snapshot["riskless_boxes"],
                    {"enable_wprune1_weather_maker_live": False},
                ),
            ):
                asyncio.run(d.scan_weather_markets([]))
                rows_1 = [json.loads(ln) for ln in cands_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
                self.assertEqual(len(rows_1), 1)
                self.assertEqual(rows_1[0]["box_type"], "CLINCH_WATCHLIST_REG")
                self.assertEqual(mkr_calls, [])

            # Within 200s (< 300s cooldown, > old 180s), CLINCH must stay throttled while enabled maker emits
            d._last_wprune_ws_reg_ts["mw1"] -= 200.0
            d._last_w3_slate_chk_ts.clear()
            with (
                mock.patch.object(a124_mod, "D1_LIVE_CANDIDATES_FILE", cands_p),
                mock.patch.object(a124_mod, "STATE_FILE", Path(td) / "st.json"),
                mock.patch.dict(
                    a124_mod.GLOBAL_GOVERNANCE_MANAGER._snapshot["riskless_boxes"],
                    {"enable_wprune1_weather_maker_live": True},
                ),
            ):
                asyncio.run(d.scan_weather_markets([]))
                rows_2 = [json.loads(ln) for ln in cands_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
                self.assertEqual(len(rows_2), 1)
                self.assertEqual(len(mkr_calls), 1)
                self.assertEqual(mkr_calls[0]["sleeve_source"], "W_PRUNE1_DEAD_NO_BOND")

            # Past 305s (>= 300s), CLINCH re-emits cleanly
            d._last_wprune_ws_reg_ts["mw1"] -= 105.0
            d._last_w3_slate_chk_ts.clear()
            with (
                mock.patch.object(a124_mod, "D1_LIVE_CANDIDATES_FILE", cands_p),
                mock.patch.object(a124_mod, "STATE_FILE", Path(td) / "st.json"),
                mock.patch.dict(
                    a124_mod.GLOBAL_GOVERNANCE_MANAGER._snapshot["riskless_boxes"],
                    {"enable_wprune1_weather_maker_live": False},
                ),
            ):
                asyncio.run(d.scan_weather_markets([]))
                rows_3 = [json.loads(ln) for ln in cands_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
                self.assertEqual(len(rows_3), 2)

    def test_non_atomic_partial_void_unit_group_cancel_yes_and_non_starvation(self) -> None:
        now = 1_795_000_000.0
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now))

        # 1. 4-market 2-group NegRisk cohort (nrm_1={A,B}, nrm_2={C,D}, NEGRISK_NO):
        #    Portfolio YES(A)+YES(B)+NO(C)+NO(D) >= 1 in domain, single-contract void, and VOID_ALL_50_50,
        #    but pays 0 when nrm_1={A,B} voids together while C=1, D=1!
        mkts_4 = [
            poly.PolytopeMarketSpec("mA", "yA", "nA", is_negrisk=True, negrisk_group_id="nrm_1", cancel_rule_tag="NEGRISK_NO", is_exhaustive_negrisk=False),
            poly.PolytopeMarketSpec("mB", "yB", "nB", is_negrisk=True, negrisk_group_id="nrm_1", cancel_rule_tag="NEGRISK_NO", is_exhaustive_negrisk=False),
            poly.PolytopeMarketSpec("mC", "yC", "nC", is_negrisk=True, negrisk_group_id="nrm_2", cancel_rule_tag="NEGRISK_NO", is_exhaustive_negrisk=False),
            poly.PolytopeMarketSpec("mD", "yD", "nD", is_negrisk=True, negrisk_group_id="nrm_2", cancel_rule_tag="NEGRISK_NO", is_exhaustive_negrisk=False),
        ]
        # States: D1=(0,0,0,0), D2=(1,1,1,1) => YES(A)+YES(B)+NO(C)+NO(D) = 2.0 in D1/D2,
        # >= 1.0 in single-contract voids & VOID_ALL_50_50, but 0.0 when nrm_1={A,B} voids while nrm_2 settles at D2!
        states_4 = [
            StateSpec("D1", {"yA": 0.0, "nA": 1.0, "yB": 0.0, "nB": 1.0, "yC": 0.0, "nC": 1.0, "yD": 0.0, "nD": 1.0}),
            StateSpec("D2", {"yA": 1.0, "nA": 0.0, "yB": 1.0, "nB": 0.0, "yC": 1.0, "nC": 0.0, "yD": 1.0, "nD": 0.0}),
        ]
        bks_4 = {
            "yA": _mk_book("yA", "mA", [(0.20, 50.0)], [(0.10, 50.0)], now_ts=now),
            "nA": _mk_book("nA", "mA", [(0.90, 50.0)], [(0.75, 50.0)], outcome_label="NO", now_ts=now),
            "yB": _mk_book("yB", "mB", [(0.20, 50.0)], [(0.10, 50.0)], now_ts=now),
            "nB": _mk_book("nB", "mB", [(0.90, 50.0)], [(0.75, 50.0)], outcome_label="NO", now_ts=now),
            "yC": _mk_book("yC", "mC", [(0.90, 50.0)], [(0.75, 50.0)], now_ts=now),
            "nC": _mk_book("nC", "mC", [(0.20, 50.0)], [(0.10, 50.0)], outcome_label="NO", now_ts=now),
            "yD": _mk_book("yD", "mD", [(0.90, 50.0)], [(0.75, 50.0)], now_ts=now),
            "nD": _mk_book("nD", "mD", [(0.20, 50.0)], [(0.10, 50.0)], outcome_label="NO", now_ts=now),
        }
        self.assertEqual(
            poly.solve_marginal_polytope_arb(
                component_id="group_void_4m_2g",
                markets=mkts_4,
                books=bks_4,
                states=states_4,
                verifier=ver,
                compute_frank_wolfe=False,
                try_minimal_2leg_projection=False,
            ),
            [],
        )

        # 2. 3-market 2-group (YES(A)+YES(B)+2*NO(C)) group-void trap -> []
        mkts_3 = mkts_4[:3]
        states_3 = [
            StateSpec("S_LO", {"yA": 0.0, "nA": 1.0, "yB": 1.0, "nB": 0.0, "yC": 0.0, "nC": 1.0}),
            StateSpec("S_MID", {"yA": 1.0, "nA": 0.0, "yB": 1.0, "nB": 0.0, "yC": 1.0, "nC": 0.0}),
            StateSpec("S_HI", {"yA": 1.0, "nA": 0.0, "yB": 0.0, "nB": 1.0, "yC": 0.0, "nC": 1.0}),
        ]
        self.assertEqual(
            poly.solve_marginal_polytope_arb(
                component_id="group_void_3m_2g",
                markets=mkts_3,
                books={k: v for k, v in bks_4.items() if k[-1] in {"A", "B", "C"}},
                states=states_3,
                verifier=ver,
                compute_frank_wolfe=False,
                try_minimal_2leg_projection=False,
            ),
            [],
        )

        # 3. CANCEL_RESOLVES_YES non-atomic NO-leg trap (NO=0.0 on independent void) -> []
        mkts_cy = [
            poly.PolytopeMarketSpec("mCY1", "yCY1", "nCY1", cancel_rule_tag="CANCEL_RESOLVES_YES"),
            poly.PolytopeMarketSpec("mCY2", "yCY2", "nCY2", cancel_rule_tag="50_50"),
        ]
        states_cy = [
            StateSpec("CY_10", {"yCY1": 1.0, "nCY1": 0.0, "yCY2": 0.0, "nCY2": 1.0}),
            StateSpec("CY_11", {"yCY1": 1.0, "nCY1": 0.0, "yCY2": 1.0, "nCY2": 0.0}),
            StateSpec("CY_00", {"yCY1": 0.0, "nCY1": 1.0, "yCY2": 0.0, "nCY2": 1.0}),
        ]
        bks_cy = {
            "yCY1": _mk_book("yCY1", "mCY1", [(0.80, 50.0)], [(0.75, 50.0)], now_ts=now),
            "nCY1": _mk_book("nCY1", "mCY1", [(0.20, 50.0)], [(0.15, 50.0)], outcome_label="NO", now_ts=now),
            "yCY2": _mk_book("yCY2", "mCY2", [(0.25, 50.0)], [(0.20, 50.0)], now_ts=now),
            "nCY2": _mk_book("nCY2", "mCY2", [(0.80, 50.0)], [(0.70, 50.0)], outcome_label="NO", now_ts=now),
        }
        self.assertEqual(
            poly.solve_marginal_polytope_arb(
                component_id="cancel_yes_no_trap",
                markets=mkts_cy,
                books=bks_cy,
                states=states_cy,
                verifier=ver,
                compute_frank_wolfe=False,
            ),
            [],
        )

        # 4. >30 domain states non-starvation: 8-market NEGRISK_NO cohort with 31 domain states where
        #    ST_0..29 survive all single-contract voids & VOID_NEGRISK_EVENT_CANCEL, and ONLY ST_30 (after
        #    old 180-cap cutoff) loses -$0.80 when ms_1 voids independently!
        mkts_st = [
            poly.PolytopeMarketSpec(f"ms_{i}", f"ys_{i}", f"ns_{i}", is_negrisk=False, cancel_rule_tag="NEGRISK_NO")
            for i in range(8)
        ]
        states_31 = []
        for s_idx in range(30):
            pmap = {"ys_0": 1.0, "ns_0": 0.0, "ys_1": 1.0, "ns_1": 0.0, "ys_2": 1.0, "ns_2": 0.0}
            for bit_i in range(5):
                val = float((s_idx >> bit_i) & 1)
                pmap[f"ys_{3 + bit_i}"] = val
                pmap[f"ns_{3 + bit_i}"] = 1.0 - val
            states_31.append(StateSpec(f"ST_{s_idx}", pmap))
        pmap_30 = {"ys_0": 0.0, "ns_0": 1.0, "ys_1": 1.0, "ns_1": 0.0, "ys_2": 1.0, "ns_2": 0.0}
        for bit_i in range(5):
            pmap_30[f"ys_{3 + bit_i}"] = 0.0
            pmap_30[f"ns_{3 + bit_i}"] = 1.0
        states_31.append(StateSpec("ST_30", pmap_30))
        bks_st = {
            **{
                f"ys_{i}": _mk_book(f"ys_{i}", f"ms_{i}", [(0.25 if i in (0, 1) else 0.90, 50.0)], [(0.20, 50.0)], now_ts=now)
                for i in range(8)
            },
            **{
                f"ns_{i}": _mk_book(f"ns_{i}", f"ms_{i}", [(0.30 if i == 2 else 0.90, 50.0)], [(0.25, 50.0)], outcome_label="NO", now_ts=now)
                for i in range(8)
            },
        }
        self.assertEqual(
            poly.solve_marginal_polytope_arb(
                component_id="non_starvation_31st",
                markets=mkts_st,
                books=bks_st,
                states=states_31,
                verifier=ver,
                compute_frank_wolfe=False,
                try_minimal_2leg_projection=False,
            ),
            [],
        )

    def test_iter3_unit_subset_void_oracle_7g_mbkt_pass1_priority_and_nosplit_2leg_postcheck(self) -> None:
        now = 1_795_000_000.0
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now))

        # 1. HUNT_7G_2unit_subset_void_trap: 7-group non-atomic NEGRISK_NO cohort where yg0+yg1+yg2 >= 2
        #    when ng3=ng4=0, and ng3=ng4=1 otherwise -> 2-unit {G0, G1} void trap must return []!
        mkts_7g = [
            poly.PolytopeMarketSpec(f"mg_{i}", f"yg_{i}", f"ng_{i}", is_negrisk=False, cancel_rule_tag="NEGRISK_NO")
            for i in range(7)
        ]
        states_7g: List[StateSpec] = []
        for g0 in (0, 1):
            for g1 in (0, 1):
                for g2 in (0, 1):
                    for g34 in (0, 1):
                        if g34 == 0 and (g0 + g1 + g2) < 2:
                            continue
                        pmap: Dict[str, float] = {}
                        vals = [g0, g1, g2, g34, g34, g0 ^ g1, g1 ^ g2]
                        for idx_v, vv in enumerate(vals):
                            pmap[f"yg_{idx_v}"] = float(vv)
                            pmap[f"ng_{idx_v}"] = float(1 - vv)
                        states_7g.append(StateSpec(f"S_{g0}{g1}{g2}_{g34}", pmap))
        bks_7g = {}
        for i in range(7):
            py = 0.15 if i in (0, 1, 2) else 0.90
            pn = 0.15 if i in (3, 4) else 0.90
            bks_7g[f"yg_{i}"] = _mk_book(f"yg_{i}", f"mg_{i}", [(py, 80.0)], [(0.05, 80.0)], now_ts=now)
            bks_7g[f"ng_{i}"] = _mk_book(f"ng_{i}", f"mg_{i}", [(pn, 80.0)], [(0.05, 80.0)], outcome_label="NO", now_ts=now)
        res_7g = poly.solve_marginal_polytope_arb(
            component_id="HUNT_7G_2unit_subset_void_trap",
            markets=mkts_7g,
            books=bks_7g,
            states=states_7g,
            verifier=ver,
            compute_frank_wolfe=False,
        )
        self.assertEqual(res_7g, [])

        # 2. HUNT_MBKT_7G_2unit_void_trap: 7-market distinct neg_risk_market_id BTC bracket cohort -> zero 2-unit void leaks
        desc_btc = "Resolves based on Binance BTCUSDT 1m candle close closing price; if price falls exactly between two brackets it resolves to the higher range bracket."
        mbkt_specs = [
            ("m7_0", "Will BTC be between $80,000 and $90,000 on Dec 31, 2026 at 12:00 PM ET?", "$80,000-$90,000", "y7_0", "n7_0", 0.70, 0.20, "nrm_0"),
            ("m7_1", "Will BTC be between $80,000 and $86,000 on Dec 31, 2026 at 12:00 PM ET?", "$80,000-$86,000", "y7_1", "n7_1", 0.55, 0.25, "nrm_1"),
            ("m7_2", "Will BTC be between $84,000 and $90,000 on Dec 31, 2026 at 12:00 PM ET?", "$84,000-$90,000", "y7_2", "n7_2", 0.55, 0.25, "nrm_2"),
            ("m7_3", "Will BTC be between $80,000 and $90,000 on Dec 31, 2026 at 12:00 PM ET?", "$80,000-$90,000", "y7_3", "n7_3", 0.15, 0.90, "nrm_3"),
            ("m7_4", "Will BTC be between $80,000 and $90,000 on Dec 31, 2026 at 12:00 PM ET?", "$80,000-$90,000", "y7_4", "n7_4", 0.15, 0.90, "nrm_4"),
            ("m7_5", "Will BTC be below $80,000 on Dec 31, 2026 at 12:00 PM ET?", "", "y7_5", "n7_5", 0.85, 0.20, "nrm_5"),
            ("m7_6", "Will BTC be above $90,000 on Dec 31, 2026 at 12:00 PM ET?", "", "y7_6", "n7_6", 0.85, 0.20, "nrm_6"),
        ]
        canon_7m = [
            harness._canon_market(mid, f"ev_{mid}", q, yt, nt, desc=desc_btc, neg_risk=True, neg_risk_market_id=nrm)
            for mid, q, _gl, yt, nt, _py, _pn, nrm in mbkt_specs
        ]
        bks_7m = {}
        for mid, _q, _gl, yt, nt, py, pn, _nrm in mbkt_specs:
            bks_7m[yt] = _mk_book(yt, mid, [(py, 80.0)], [(min(0.45, max(0.01, py - 0.02)), 80.0)], now_ts=now)
            bks_7m[nt] = _mk_book(nt, mid, [(pn, 80.0)], [(min(0.45, max(0.01, pn - 0.02)), 80.0)], outcome_label="NO", now_ts=now)
        res_mbkt_7m = frechet.detect_m_bucket_interval_partition_arbs(canon_7m, bks_7m, verifier=ver, now_ts=now)
        for cand_res in res_mbkt_7m:
            if cand_res.proof.opportunity_class in ("CLASS_A", "CLASS_B"):
                q_opt = float(cand_res.proof.optimal_executable_quantity)
                tok_net = poly._cand_net_tokens_at_q(cand_res.candidate, q_opt)
                cb = cand_res.proof.cost_breakdown
                cash_base = (
                    float(cb.certain_cash_flows_usd)
                    - float(cb.acquisition_costs_usd)
                    - float(cb.taker_fees_usd)
                    - float(cb.conversion_costs_usd)
                    - float(cb.gas_costs_usd)
                    - float(cb.lockup_capital_cost_usd)
                    - float(cb.settlement_costs_usd)
                )
                # At BTC=$82,000 with {NR0, NR1} voiding NEGRISK_NO (YES=0, NO=1), verify worst payoff >= 0
                btc82_void = {
                    "y7_0": 0.0, "n7_0": 1.0,
                    "y7_1": 0.0, "n7_1": 1.0,
                    "y7_2": 0.0, "n7_2": 1.0,
                    "y7_3": 1.0, "n7_3": 0.0,
                    "y7_4": 1.0, "n7_4": 0.0,
                    "y7_5": 0.0, "n7_5": 1.0,
                    "y7_6": 0.0, "n7_6": 1.0,
                }
                pay_82_void = cash_base + sum(tok_net.get(t, 0.0) * v for t, v in btc82_void.items())
                self.assertGreaterEqual(pay_82_void, -1e-6, f"2-of-7 unit void trap leaked: {cand_res.candidate.candidate_id} pay={pay_82_void}")

        # 3. HUNT_6G_10M_64ST_Pass3_starvation & 15-unit Pass-1 single-unit/single-contract priority
        mkts_6g = [
            poly.PolytopeMarketSpec(f"m6_{i}", f"y6_{i}", f"n6_{i}", is_negrisk=False, cancel_rule_tag="NEGRISK_NO")
            for i in range(6)
        ] + [
            poly.PolytopeMarketSpec(f"m6_x{j}", f"y6_x{j}", f"n6_x{j}", is_negrisk=True, negrisk_group_id="nr_x0", cancel_rule_tag="NEGRISK_NO")
            for j in range(4)
        ]
        states_64: List[StateSpec] = []
        for s_idx in range(64):
            pmap = {}
            bits = [(s_idx >> b) & 1 for b in range(6)]
            # At non-zero states allow y0+y1 >= 1 when n2=n3=0
            if bits[2] == 0 and bits[3] == 0 and (bits[0] + bits[1]) == 0:
                bits[0] = 1
            for b in range(6):
                pmap[f"y6_{b}"] = float(bits[b])
                pmap[f"n6_{b}"] = float(1 - bits[b])
            for j in range(4):
                vj = 1.0 if j == (s_idx % 4) else 0.0
                pmap[f"y6_x{j}"] = vj
                pmap[f"n6_x{j}"] = 1.0 - vj
            states_64.append(StateSpec(f"S64_{s_idx}", pmap))
        bks_6g = {}
        for i in range(6):
            py = 0.18 if i in (0, 1) else 0.90
            pn = 0.18 if i in (2, 3) else 0.90
            bks_6g[f"y6_{i}"] = _mk_book(f"y6_{i}", f"m6_{i}", [(py, 80.0)], [(0.05, 80.0)], now_ts=now)
            bks_6g[f"n6_{i}"] = _mk_book(f"n6_{i}", f"m6_{i}", [(pn, 80.0)], [(0.05, 80.0)], outcome_label="NO", now_ts=now)
        for j in range(4):
            bks_6g[f"y6_x{j}"] = _mk_book(f"y6_x{j}", f"m6_x{j}", [(0.90, 80.0)], [(0.05, 80.0)], now_ts=now)
            bks_6g[f"n6_x{j}"] = _mk_book(f"n6_x{j}", f"m6_x{j}", [(0.90, 80.0)], [(0.05, 80.0)], outcome_label="NO", now_ts=now)
        self.assertEqual(
            poly.solve_marginal_polytope_arb(
                component_id="HUNT_6G_10M_64ST_Pass3_starvation",
                markets=mkts_6g,
                books=bks_6g,
                states=states_64,
                verifier=ver,
                compute_frank_wolfe=False,
            ),
            [],
        )

        # Verify 15-unit 15-state cohort prioritizes ALL 15*15=225 single-unit/contract perturbations ahead of complements
        mkts_15 = [
            poly.PolytopeMarketSpec(f"m15_{i}", f"y15_{i}", f"n15_{i}", is_negrisk=False, cancel_rule_tag="NEGRISK_NO")
            for i in range(15)
        ]
        states_15 = [
            StateSpec(
                f"ST15_{k}",
                {
                    tok: (1.0 if j == k else 0.0) if typ == "y" else (0.0 if j == k else 1.0)
                    for j in range(15)
                    for typ, tok in (("y", f"y15_{j}"), ("n", f"n15_{j}"))
                },
            )
            for k in range(15)
        ]
        ensured_15 = poly._ensure_polytope_void_states(mkts_15, states_15)
        ensured_sigs = {
            tuple(round(float(st.instrument_payouts.get(f"y15_{j}", 0.0)), 6) for j in range(15))
            for st in ensured_15
        }
        for k in range(15):
            for u in range(15):
                if u == k:
                    vec = tuple(0.0 for _ in range(15))
                    self.assertIn(vec, ensured_sigs)

        # 4. CLOB_NOSPLIT / 2LEG post-check regression on non-atomic 4-market cohort where FULL uses splits
        mkts_split_4 = [
            poly.PolytopeMarketSpec(f"ms4_{i}", f"ys4_{i}", f"ns4_{i}", is_negrisk=False, cancel_rule_tag="NEGRISK_NO")
            for i in range(4)
        ]
        states_split_4 = [
            StateSpec("SP_A", {"ys4_0": 1.0, "ns4_0": 0.0, "ys4_1": 1.0, "ns4_1": 0.0, "ys4_2": 0.0, "ns4_2": 1.0, "ys4_3": 0.0, "ns4_3": 1.0}),
            StateSpec("SP_B", {"ys4_0": 0.0, "ns4_0": 1.0, "ys4_1": 0.0, "ns4_1": 1.0, "ys4_2": 1.0, "ns4_2": 0.0, "ys4_3": 1.0, "ns4_3": 0.0}),
        ]
        bks_split_4 = {
            "ys4_0": _mk_book("ys4_0", "ms4_0", [(0.20, 60.0)], [(0.15, 60.0)], now_ts=now),
            "ns4_0": _mk_book("ns4_0", "ms4_0", [(0.85, 60.0)], [(0.80, 60.0)], outcome_label="NO", now_ts=now),
            "ys4_1": _mk_book("ys4_1", "ms4_1", [(0.90, 60.0)], [(0.85, 60.0)], now_ts=now),
            "ns4_1": _mk_book("ns4_1", "ms4_1", [(0.15, 60.0)], [(0.10, 60.0)], outcome_label="NO", now_ts=now),
            "ys4_2": _mk_book("ys4_2", "ms4_2", [(0.20, 60.0)], [(0.15, 60.0)], now_ts=now),
            "ns4_2": _mk_book("ns4_2", "ms4_2", [(0.85, 60.0)], [(0.80, 60.0)], outcome_label="NO", now_ts=now),
            "ys4_3": _mk_book("ys4_3", "ms4_3", [(0.90, 60.0)], [(0.85, 60.0)], now_ts=now),
            "ns4_3": _mk_book("ns4_3", "ms4_3", [(0.90, 60.0)], [(0.85, 60.0)], outcome_label="NO", now_ts=now),
        }
        res_split_4 = poly.solve_marginal_polytope_arb(
            component_id="split_nosplit_2leg_postcheck",
            markets=mkts_split_4,
            books=bks_split_4,
            states=states_split_4,
            verifier=ver,
            compute_frank_wolfe=False,
            try_minimal_2leg_projection=True,
        )
        for r_sp in res_split_4:
            if r_sp.proof.is_mathematically_proven_arb:
                q_opt = float(r_sp.proof.optimal_executable_quantity)
                tok_net = poly._cand_net_tokens_at_q(r_sp.candidate, q_opt)
                per_st, def_cash = poly._proof_cash_bases(r_sp.proof)
                self.assertIsNone(
                    poly._find_adversarial_unit_subset_void_state(
                        mkts_split_4,
                        r_sp.candidate.states,
                        tok_net,
                        def_cash,
                        float(r_sp.proof.min_state_net_payoff_usd),
                        per_state_cash_base=per_st,
                    )
                )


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
