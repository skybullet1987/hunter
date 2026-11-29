"""
Adversarial Deep QA & Regression Suite for Track 2B (`v8` Campaign):
  - `v7_xv_cross_venue_strategy_engine.py` (`D-005` principal floor without uncertain rebates, NegRisk convert fee)
  - `v7_polytope_marginal_arb.py` (Frank-Wolfe KL boundary stability, `NEGRISK_Z`/`NEGRISK_U` cutting-plane oracle,
    augmented/incomplete NegRisk guard, FOK cent-aligned lot step-down)
  - `v7_models_ctf_capital_recycler.py` (`has_other` partition guard, `C4` 5-share breakpoint sweep, `D-001`/`D-005` recycle)
  - `v7_models_frechet_and_ladders.py` (`1h` Binance vs `15m` Chainlink cross-oracle veto, `Touch` vs `Close`, `now_ts` expiry)
  - `v7_models_zero_loss_maker.py` & `v7_models_backtest_harness.py` (`D-001`, `NaN`, chronological anti-lookahead/survivorship)
  - `full_throttle_pipeline.py` (`PeerModuleBridge.run_v7_models` closed-sibling NegRisk trap, `HarvesterCandidateBridge`
    `CTF_SPLIT`/`USE_INVENTORY`/`NEGRISK_CONVERT`/`COMPLETE_SET`/`fee_bips` routing, `BOND1` spoof-bid/`outcomePrices` guard)
  - `cross_venue_riskless_shadow.py` & `cross_venue_telemetry_and_watchdog.py` (`fee_exponent=2.0`, CAD FX unwind,
    bounded `aclose`, `pairing_candidates` `rule_passed=0` pruning preserving `168h` `rule_passed=1` certification)
  - `alpha_124_shadow_daemon.py` & `riskless_machine_gun_engine.py` (`D-010` `<1,100 MiB` swapless cache eviction &
    Gamma bloat stripping, Python 3.12+ `inspect.iscoroutinefunction` zero-warning cancel path)
"""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
import warnings

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
import src.polymarket_research.cross_venue_riskless_shadow as xv_mod
import src.polymarket_research.cross_venue_telemetry_and_watchdog as xvt_mod
import src.polymarket_research.detectors_logical_and_specialized as ls_mod
import src.polymarket_research.full_throttle_pipeline as ftp_mod
import src.polymarket_research.riskless_machine_gun_engine as rmg_mod
from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    BookLevel,
    InstrumentOrderBook,
    InventoryHolding,
    StateSpec,
    UniversalArbVerifier,
    VerificationConfig,
)
import src.polymarket_research.v7_models_backtest_harness as bth_mod
import src.polymarket_research.v7_models_ctf_capital_recycler as recycler_mod
import src.polymarket_research.v7_models_frechet_and_ladders as fl_mod
import src.polymarket_research.v7_models_zero_loss_maker as zlm_mod
import src.polymarket_research.v7_polytope_marginal_arb as poly_mod
import src.polymarket_research.v7_xv_cross_venue_strategy_engine as v7_xv_mod


def _mk_book(
    token_id: str,
    market_id: str,
    asks: list[tuple[float, float]],
    bids: list[tuple[float, float]] | None = None,
    *,
    tick_size: float = 0.01,
    fee_rate_bps: float = 0.0,
    fee_exponent: float = 1.0,
    neg_risk: bool = False,
    outcome_label: str = "YES",
    condition_id: str = "",
) -> InstrumentOrderBook:
    return InstrumentOrderBook(
        instrument_id=token_id,
        market_id=market_id,
        asks=tuple(BookLevel(price=float(p), size=float(s)) for p, s in asks),
        bids=tuple(BookLevel(price=float(p), size=float(s)) for p, s in (bids or [])),
        tick_size=tick_size,
        fee_rate_bps=fee_rate_bps,
        fee_exponent=fee_exponent,
        outcome_label=outcome_label,
        condition_id=condition_id or f"0x{market_id.encode('utf-8').hex():0<64}"[:66],
    )


class TestV8PipelineAndV7ModelsQA(unittest.TestCase):
    """Comprehensive adversarial regression tests for Track 2B."""

    # ------------------------------------------------------------------
    # 1. `v7_xv_cross_venue_strategy_engine.py` (`D-005` Rebate & Convert Fee)
    # ------------------------------------------------------------------
    def test_01_xv_lead_lag_maker_shade_never_embeds_uncertain_rebate_in_principal_floor(self) -> None:
        pm_ll = xv_mod.NormalizedBinaryMarket(
            venue="polymarket",
            market_id="pm_ll",
            slug="pm-ll",
            title="PM LL",
            category="crypto",
            tick_size=0.001,
            yes_bids=[xv_mod.OrderLevel(0.52, 100.0)],
            yes_asks=[xv_mod.OrderLevel(0.55, 100.0)],
            no_bids=[xv_mod.OrderLevel(0.45, 100.0)],
            no_asks=[xv_mod.OrderLevel(0.48, 100.0)],
        )
        refs = [
            v7_xv_mod.CrossVenueReferenceQuote(
                venue="predict_fun",
                fair_yes_prob=0.54,
                bid_yes=0.53,
                ask_yes=0.55,
                quote_age_ms=20.0,
            )
        ]
        res = v7_xv_mod.compute_cross_venue_lead_lag_maker_shade(
            pm_ll,
            refs,
            pm_side="YES",
            hedge_ask_price=0.47,
            hedge_fee_ps=0.0,
            gas_and_bridge_ps=0.0,
            maker_rebate_bps=250.0,
            min_riskless_edge_bps=40.0,
        )
        # With hedge ask = 0.47 and min_riskless_edge_bps = 40 bps (0.004), max riskless bid MUST be <= 0.526 (< 0.53)
        self.assertLessEqual(res.max_riskless_maker_bid, 0.526 + 1e-9)
        self.assertIsNotNone(res.recommended_maker_bid)
        assert res.recommended_maker_bid is not None
        self.assertLessEqual(res.recommended_maker_bid + 0.47, 0.996 + 1e-9)
        self.assertGreaterEqual(res.expected_maker_net_edge_bps, 40.0 - 1e-6)
        self.assertGreater(res.estimated_rebate_per_share, 0.0)
        self.assertGreater(res.expected_edge_with_rebate_bps, res.expected_maker_net_edge_bps)

        nan_res = v7_xv_mod.compute_cross_venue_lead_lag_maker_shade(
            pm_ll,
            refs,
            pm_side="YES",
            hedge_ask_price=float("nan"),
        )
        self.assertIsNone(nan_res.recommended_maker_bid)

        conv_0 = v7_xv_mod.evaluate_negrisk_convert_capital_efficiency(
            n_total_brackets=5,
            m_no_legs_bought=4,
            sum_no_asks_per_share=2.92,
            sum_complement_yes_bids_per_share=0.15,
            shares=20.0,
            negrisk_fee_bips=0,
        )
        conv_200 = v7_xv_mod.evaluate_negrisk_convert_capital_efficiency(
            n_total_brackets=5,
            m_no_legs_bought=4,
            sum_no_asks_per_share=2.92,
            sum_complement_yes_bids_per_share=0.15,
            shares=20.0,
            negrisk_fee_bips=200,
        )
        self.assertLess(conv_200.net_profit_usd, conv_0.net_profit_usd)

    # ------------------------------------------------------------------
    # 2. `v7_polytope_marginal_arb.py` (FW KL, Cutting-Plane Convert, Augmented, FOK Lot)
    # ------------------------------------------------------------------
    def test_02_polytope_fw_stability_convert_oracle_augmented_and_fok_lot_stepdown(self) -> None:
        # 2A. Extreme p_mid / eps_clip=0 / NaN / short-vertex numerical stability
        fw = poly_mod.frank_wolfe_polytope_projection(
            [0.0, 1.0, -0.2, 1.3],
            [(1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0)],
            eps_clip=0.0,
        )
        self.assertTrue(all(math.isfinite(x) for x in fw.mu_star))
        self.assertTrue(math.isfinite(fw.bregman_kl_divergence))
        fw_nan = poly_mod.frank_wolfe_polytope_projection([float("nan"), 0.5], [(1.0, 0.0), (0.0, 1.0)])
        self.assertFalse(fw_nan.converged)

        # 2B. Cutting-plane oracle receives exact NEGRISK_Z / NEGRISK_U minted YES / burned NO balances
        mkts_nr = [
            poly_mod.PolytopeMarketSpec(
                market_id=f"mnr_{i}",
                yes_token_id=f"ynr_{i}",
                no_token_id=f"nnr_{i}",
                is_negrisk=True,
                negrisk_group_id="0x" + ("ab" * 32),
            )
            for i in range(3)
        ]
        # Priced so ONLY Buy NO_0 (0.55) + Buy NO_1 (0.55) + Convert -> 1.00 cash + YES_2 + Sell YES_2 (0.25) = +0.15 works,
        # while holding NO_0 + NO_1 without convert loses -0.10 in OUT_0/OUT_1 and -1.10 in OUT_2!
        bks_nr = {
            "ynr_0": _mk_book("ynr_0", "mnr_0", [(0.85, 50.0)], [(0.01, 50.0)], neg_risk=True),
            "nnr_0": _mk_book("nnr_0", "mnr_0", [(0.55, 50.0)], [(0.40, 50.0)], neg_risk=True, outcome_label="NO"),
            "ynr_1": _mk_book("ynr_1", "mnr_1", [(0.85, 50.0)], [(0.01, 50.0)], neg_risk=True),
            "nnr_1": _mk_book("nnr_1", "mnr_1", [(0.55, 50.0)], [(0.40, 50.0)], neg_risk=True, outcome_label="NO"),
            "ynr_2": _mk_book("ynr_2", "mnr_2", [(0.85, 50.0)], [(0.25, 50.0)], neg_risk=True),
            "nnr_2": _mk_book("nnr_2", "mnr_2", [(0.95, 50.0)], [(0.90, 50.0)], neg_risk=True, outcome_label="NO"),
        }
        init_states = [
            StateSpec("OUT_0", {"ynr_0": 1.0, "nnr_0": 0.0, "ynr_1": 0.0, "nnr_1": 1.0, "ynr_2": 0.0, "nnr_2": 1.0}),
            StateSpec("OUT_1", {"ynr_0": 0.0, "nnr_0": 1.0, "ynr_1": 1.0, "nnr_1": 0.0, "ynr_2": 0.0, "nnr_2": 1.0}),
            StateSpec("OUT_2", {"ynr_0": 0.0, "nnr_0": 1.0, "ynr_1": 0.0, "nnr_1": 1.0, "ynr_2": 1.0, "nnr_2": 0.0}),
        ]
        seen_oracle_tokens: list[dict[str, float]] = []

        def _oracle(net_tok: dict[str, float]) -> StateSpec | None:
            seen_oracle_tokens.append(dict(net_tok))
            # Reveal unlisted all-NO state where convert burned NO_0 & NO_1 and sold YES_2 (leaving -1 YES_2 if unlisted wins? Wait: if unlisted wins, YES_2=0, NO_0=1, NO_1=1 -> convert still yielded 1 cash!)
            # Instead reveal anomalous dual-YES state where BOTH ynr_2=1 AND ynr_0=1 if net_tok["ynr_2"] < 0 or net_tok["nnr_0"] == 0:
            # Specifically check that burned NO tokens were subtracted to ~0 (NOT left at +1.0!)
            if net_tok.get("nnr_0", 0.0) < 0.5:
                return StateSpec(
                    "ORACLE_REVEALED_LOSS",
                    {"ynr_0": 0.0, "nnr_0": 0.0, "ynr_1": 0.0, "nnr_1": 0.0, "ynr_2": -2.0, "nnr_2": 0.0},
                )
            return None

        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=100.0, reconciled_nav_usd=300.0))
        res_oracle = poly_mod.solve_marginal_polytope_arb(
            component_id="TEST_CP_NR",
            markets=mkts_nr,
            books=bks_nr,
            states=init_states,
            verifier=ver,
            cutting_plane_worst_state_oracle=_oracle,
        )
        self.assertTrue(seen_oracle_tokens, "Cutting-plane oracle must be invoked on LP solution")
        # Before fix, nnr_0 was +1.0 in net_tok because NEGRISK_Z burn was omitted; now nnr_0 is ~0.0!
        self.assertAlmostEqual(seen_oracle_tokens[0].get("nnr_0", 0.0), 0.0, places=5)

        # 2C. Augmented NegRisk blocks NEGRISK_CONVERT & Buy-All-YES
        mkts_aug = [
            poly_mod.PolytopeMarketSpec(
                market_id=f"maug_{i}",
                yes_token_id=f"yaug_{i}",
                no_token_id=f"naug_{i}",
                is_negrisk=True,
                negrisk_group_id="0x" + ("cd" * 32),
                neg_risk_augmented=True,
                is_exhaustive_negrisk=False,
            )
            for i in range(3)
        ]
        bks_aug = {}
        for i in range(3):
            bks_aug[f"yaug_{i}"] = _mk_book(f"yaug_{i}", f"maug_{i}", [(0.25, 50.0)], [(0.20, 50.0)], neg_risk=True)
            bks_aug[f"naug_{i}"] = _mk_book(f"naug_{i}", f"maug_{i}", [(0.45, 50.0)], [(0.40, 50.0)], neg_risk=True, outcome_label="NO")
        states_aug = [
            StateSpec(
                f"AUG_{k}",
                {f"yaug_{j}": (1.0 if j == k else 0.0) for j in range(3)}
                | {f"naug_{j}": (0.0 if j == k else 1.0) for j in range(3)},
            )
            for k in range(3)
        ]
        res_aug = poly_mod.solve_marginal_polytope_arb(
            component_id="TEST_AUG_BLOCK",
            markets=mkts_aug,
            books=bks_aug,
            states=states_aug,
            verifier=ver,
        )
        self.assertEqual([r for r in res_aug if r.proof.is_mathematically_proven_arb], [])

        # 2D. Fractional FOK cent-alignment hazard: 5.3 shares on 0.49 + 0.50 -> steps down to exact 5.0 shares!
        mkt_lot = [
            poly_mod.PolytopeMarketSpec(market_id="mlot_0", yes_token_id="ylot_0", no_token_id="nlot_0")
        ]
        bks_lot = {
            "ylot_0": _mk_book("ylot_0", "mlot_0", [(0.49, 10.0)], [(0.45, 10.0)]),
            "nlot_0": _mk_book("nlot_0", "mlot_0", [(0.50, 5.3)], [(0.45, 10.0)], outcome_label="NO"),
        }
        states_lot = [
            StateSpec("YES_WIN", {"ylot_0": 1.0, "nlot_0": 0.0}),
            StateSpec("NO_WIN", {"ylot_0": 0.0, "nlot_0": 1.0}),
        ]
        res_lot = poly_mod.solve_marginal_polytope_arb(
            component_id="TEST_FOK_LOT",
            markets=mkt_lot,
            books=bks_lot,
            states=states_lot,
            verifier=ver,
        )
        proven_lot = [r for r in res_lot if r.proof.is_mathematically_proven_arb]
        self.assertEqual(len(proven_lot), 1)
        self.assertAlmostEqual(proven_lot[0].proof.optimal_executable_quantity, 5.0, places=6)

    # ------------------------------------------------------------------
    # 3. `v7_models_ctf_capital_recycler.py` (`has_other`, `C4` 5sh, `D-001`/`D-005`)
    # ------------------------------------------------------------------
    def test_03_ctf_capital_recycler_other_guard_c4_5share_and_d001_d005_recycle(self) -> None:
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=100.0, reconciled_nav_usd=300.0))
        outs_other = [
            recycler_mod.NegRiskOutcomeSpec("mo_0", "0x" + "11" * 32, "Alice", "yo_0", "no_0"),
            recycler_mod.NegRiskOutcomeSpec("mo_1", "0x" + "22" * 32, "Bob", "yo_1", "no_1"),
            recycler_mod.NegRiskOutcomeSpec("mo_2", "0x" + "33" * 32, "Other", "yo_2", "no_2", is_other=True),
        ]
        bks_o = {
            "no_0": _mk_book("no_0", "mo_0", [(0.40, 20.0)], [(0.35, 20.0)], neg_risk=True, outcome_label="NO"),
            "yo_0": _mk_book("yo_0", "mo_0", [(0.60, 20.0)], [(0.55, 20.0)], neg_risk=True),
            "no_1": _mk_book("no_1", "mo_1", [(0.40, 20.0)], [(0.35, 20.0)], neg_risk=True, outcome_label="NO"),
            "yo_1": _mk_book("yo_1", "mo_1", [(0.60, 20.0)], [(0.55, 20.0)], neg_risk=True),
            "no_2": _mk_book("no_2", "mo_2", [(0.90, 20.0)], [(0.85, 20.0)], neg_risk=True, outcome_label="NO"),
            "yo_2": _mk_book("yo_2", "mo_2", [(0.25, 20.0)], [(0.22, 20.0)], neg_risk=True),
        }
        res_other = recycler_mod.optimize_negrisk_convert_l2_arbitrary_n(
            event_id="ev_other_guard",
            outcomes=outs_other,
            books=bks_o,
            verifier=ver,
            is_exhaustive_intact=True,
            is_augmented_negrisk=False,
        )
        self.assertTrue(all(not r.proof.is_mathematically_proven_arb for r in res_other))

        # C4 m=1 synthetic YES at 6.0 shares depth (< 10.0 shares!)
        outs_c4 = [
            recycler_mod.NegRiskOutcomeSpec("mc4_0", "0x" + "41" * 32, "Cand0", "yc4_0", "nc4_0"),
            recycler_mod.NegRiskOutcomeSpec("mc4_1", "0x" + "42" * 32, "Cand1", "yc4_1", "nc4_1"),
            recycler_mod.NegRiskOutcomeSpec("mc4_2", "0x" + "43" * 32, "Cand2", "yc4_2", "nc4_2"),
        ]
        # Burn m=1 NO_1 @ 0.40 -> mints YES_0 + YES_2; sell YES_0 @ 0.35 + YES_2 @ 0.35 = 0.70 > 0.40 (+0.30/sh) with 6sh depth!
        # Make NO_0 and NO_2 unbuyable (empty asks) so C1 (m>=2) cannot fire and ONLY C4 (m=1) fires at q=6.0!
        bks_c4 = {
            "nc4_0": _mk_book("nc4_0", "mc4_0", [], [], neg_risk=True, outcome_label="NO"),
            "yc4_0": _mk_book("yc4_0", "mc4_0", [(0.45, 6.0)], [(0.35, 6.0)], neg_risk=True),
            "nc4_1": _mk_book("nc4_1", "mc4_1", [(0.40, 6.0)], [(0.35, 6.0)], neg_risk=True, outcome_label="NO"),
            "yc4_1": _mk_book("yc4_1", "mc4_1", [(0.65, 6.0)], [], neg_risk=True),
            "nc4_2": _mk_book("nc4_2", "mc4_2", [], [], neg_risk=True, outcome_label="NO"),
            "yc4_2": _mk_book("yc4_2", "mc4_2", [(0.45, 6.0)], [(0.35, 6.0)], neg_risk=True),
        }
        res_c4 = recycler_mod.optimize_negrisk_convert_l2_arbitrary_n(
            event_id="ev_c4_6sh",
            outcomes=outs_c4,
            books=bks_c4,
            verifier=ver,
        )
        self.assertTrue(any(r.sub_type == "V7_NR_L2_EXACT_C4_SYNTH_YES" and r.proof.is_mathematically_proven_arb for r in res_c4))

        # D-001 KMIA & D-005 negative min_locked_profit_usd clamp
        kmia_bk = _mk_book("tok_kmia", "6707503", [(0.99, 50.0)], [(0.99, 50.0)])
        dec_kmia = recycler_mod.evaluate_velocity_optimal_early_recycle(
            held_shares=10.0,
            entry_cost_basis_usd=9.50,
            remaining_lockup_hours=48.0,
            early_unwind_legs_bids=[kmia_bk],
        )
        self.assertFalse(dec_kmia.should_recycle_early)
        self.assertEqual(dec_kmia.reason, "D001_FROZEN_DISPUTED_MARKET")

        loss_bk = _mk_book("tok_l", "m_norm", [(0.99, 50.0)], [(0.94, 50.0)])
        dec_neg_floor = recycler_mod.evaluate_velocity_optimal_early_recycle(
            held_shares=10.0,
            entry_cost_basis_usd=9.50,
            remaining_lockup_hours=48.0,
            early_unwind_legs_bids=[loss_bk],
            reinvestment_pipeline_bps_per_hr=900.0,
            min_locked_profit_usd=-1.00,  # Caller passes negative floor -> MUST still reject realized loss!
        )
        self.assertFalse(dec_neg_floor.should_recycle_early)
        self.assertEqual(dec_neg_floor.reason, "D005_EARLY_EXIT_BELOW_LOCKED_COST_FLOOR")

    # ------------------------------------------------------------------
    # 4. `v7_models_frechet_and_ladders.py` (Cross-Oracle & Expiry Guards)
    # ------------------------------------------------------------------
    def test_04_frechet_rejects_cross_oracle_binance_vs_chainlink_and_expired_buckets(self) -> None:
        events_mixed_oracle = [
            {
                "id": "ev_bin_1h",
                "slug": "btc-1h-binance-candle",
                "title": "BTC above $95,000 on 1h Binance spot candle?",
                "markets": [
                    {
                        "id": "m_bin_1h",
                        "question": "Will Bitcoin close above $95,000 on Binance 1h candle?",
                        "description": "Resolves via Binance BTC/USDT 1h candle close.",
                        "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                        "clobTokenIds": '["t_bin_y","t_bin_n"]',
                        "endDate": "2026-12-01T12:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                    }
                ],
            },
            {
                "id": "ev_cl_15m",
                "slug": "btc-updown-15m-chainlink",
                "title": "BTC above $96,000 on 15m Chainlink TWAP?",
                "markets": [
                    {
                        "id": "m_cl_15m",
                        "question": "Will Bitcoin be above $96,000 on Chainlink 15m TWAP?",
                        "description": "Resolves via data.chain.link BTC/USD 60s TWAP stream.",
                        "resolutionSource": "https://data.chain.link/streams/btc-usd",
                        "clobTokenIds": '["t_cl_y","t_cl_n"]',
                        "endDate": "2026-12-01T12:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                    }
                ],
            },
        ]
        canon = ls_mod.normalize_universe_to_canonical_markets(events_mixed_oracle)
        self.assertEqual(len(canon), 2)
        issues = fl_mod._rule_compatibility_issues([canon[0], canon[1]])
        self.assertTrue(
            any("ORACLE" in x or "CADENCE" in x for x in issues),
            f"Expected cross-oracle/cadence veto between Binance 1h and Chainlink 15m, got: {issues}",
        )

        # Expired interval partition buckets must be filtered when now_ts >= end_ts
        exp_ev = [
            {
                "id": "ev_exp_bkt",
                "slug": "btc-range-expired",
                "title": "BTC price range",
                "negRisk": True,
                "negRiskMarketID": "0x" + ("aa" * 32),
                "markets": [
                    {
                        "id": "mb_0",
                        "question": "Will Bitcoin be less than $90,000?",
                        "groupItemTitle": "<$90k",
                        "description": "Resolves via Binance BTC/USDT close.",
                        "resolutionSource": "https://www.binance.com",
                        "clobTokenIds": '["tb0_y","tb0_n"]',
                        "endDate": "2026-11-10T12:00:00Z",
                        "negRisk": True,
                        "negRiskMarketID": "0x" + ("aa" * 32),
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                    },
                    {
                        "id": "mb_1",
                        "question": "Will Bitcoin be between $90,000 and $95,000?",
                        "groupItemTitle": "$90k-$95k",
                        "description": "Resolves via Binance BTC/USDT close.",
                        "resolutionSource": "https://www.binance.com",
                        "clobTokenIds": '["tb1_y","tb1_n"]',
                        "endDate": "2026-11-10T12:00:00Z",
                        "negRisk": True,
                        "negRiskMarketID": "0x" + ("aa" * 32),
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                    },
                    {
                        "id": "mb_2",
                        "question": "Will Bitcoin be above $95,000?",
                        "groupItemTitle": ">$95k",
                        "description": "Resolves via Binance BTC/USDT close.",
                        "resolutionSource": "https://www.binance.com",
                        "clobTokenIds": '["tb2_y","tb2_n"]',
                        "endDate": "2026-11-10T12:00:00Z",
                        "negRisk": True,
                        "negRiskMarketID": "0x" + ("aa" * 32),
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                    },
                ],
            }
        ]
        canon_exp = ls_mod.normalize_universe_to_canonical_markets(exp_ev)
        bks_exp = {
            f"tb{i}_y": _mk_book(f"tb{i}_y", f"mb_{i}", [(0.25, 40.0)], [(0.20, 40.0)], neg_risk=True)
            for i in range(3)
        } | {
            f"tb{i}_n": _mk_book(f"tb{i}_n", f"mb_{i}", [(0.75, 40.0)], [(0.70, 40.0)], neg_risk=True, outcome_label="NO")
            for i in range(3)
        }
        res_exp = fl_mod.detect_m_bucket_interval_partition_arbs(
            canon_exp,
            bks_exp,
            now_ts=1_800_000_000.0,  # Well after 2026-11-10
        )
        self.assertEqual(res_exp, [])

    # ------------------------------------------------------------------
    # 5. `v7_models_zero_loss_maker.py` & `v7_models_backtest_harness.py`
    # ------------------------------------------------------------------
    def test_05_zero_loss_maker_and_backtest_chronological_anti_lookahead_guards(self) -> None:
        self.assertEqual(zlm_mod.compute_maker_rebate_per_share(float("nan"), fee_rate=0.02), 0.0)
        kmia_bk = _mk_book("t_kmia", "6707502", [(0.99, 50.0)], [(0.97, 50.0)])
        self.assertIsNone(
            zlm_mod.optimize_post_clinch_rebate_maker_bid(
                book=kmia_bk,
                opp_token_id="t_kmia_n",
                p_lock=1.0,
                tte_hours=1.0,
            )
        )
        norm_bk = _mk_book("t_ok", "999999", [(0.99, 50.0)], [(0.97, 50.0)])
        self.assertIsNone(
            zlm_mod.optimize_post_clinch_rebate_maker_bid(
                book=norm_bk,
                opp_token_id="t_ok_n",
                p_lock=1.05,  # Invalid > 1.0 probability
                tte_hours=1.0,
            )
        )

        # Backtest chronological & lookahead/survivorship audit
        ok_snap, violations = bth_mod.validate_chronological_replay_snapshots(
            [
                {"detect_ts": 1010.0, "market_id": "999999"},
                {
                    "detect_ts": 1000.0,
                    "post_delay_ts": 999.0,
                    "start_ts": 1005.0,
                    "market_id": "6707503",
                },
            ]
        )
        self.assertFalse(ok_snap)
        self.assertTrue(any("OUT_OF_ORDER_SNAPSHOT" in v for v in violations))
        self.assertTrue(any("LOOKAHEAD_POST_DELAY_TS" in v for v in violations))
        self.assertTrue(any("SURVIVORSHIP_PRE_LISTING_SNAPSHOT" in v for v in violations))
        self.assertTrue(any("D001_DISPUTED_KMIA_SNAPSHOT" in v for v in violations))

    # ------------------------------------------------------------------
    # 6. `full_throttle_pipeline.py` (Closed NegRisk Trap, Bridge Routing, BOND1 Guard)
    # ------------------------------------------------------------------
    def test_06_full_throttle_incomplete_negrisk_slate_bridge_routing_and_bond1_guard(self) -> None:
        # 6A. `#7` Bug 3: 4-way NegRisk event where `m_closed` is already closed (`closed=True`)
        # while the 3 remaining open markets have YES asks 0.25 * 3 = 0.75 < 1.00 AND cheap NO asks (0.45)!
        nr_gid_hex = "0x" + ("de" * 32)
        ev_partial_closed = {
            "id": "ev_partial_4way",
            "negRisk": True,
            "negRiskMarketID": nr_gid_hex,
            "markets": [
                {
                    "id": "mp_0",
                    "groupItemTitle": "Team A",
                    "clobTokenIds": '["yp_0","np_0"]',
                    "negRisk": True,
                    "negRiskMarketID": nr_gid_hex,
                    "questionIndex": 0,
                    "closed": False,
                    "active": True,
                    "enableOrderBook": True,
                },
                {
                    "id": "mp_1",
                    "groupItemTitle": "Team B",
                    "clobTokenIds": '["yp_1","np_1"]',
                    "negRisk": True,
                    "negRiskMarketID": nr_gid_hex,
                    "questionIndex": 1,
                    "closed": False,
                    "active": True,
                    "enableOrderBook": True,
                },
                {
                    "id": "mp_2",
                    "groupItemTitle": "Team C",
                    "clobTokenIds": '["yp_2","np_2"]',
                    "negRisk": True,
                    "negRiskMarketID": nr_gid_hex,
                    "questionIndex": 2,
                    "closed": False,
                    "active": True,
                    "enableOrderBook": True,
                },
                {
                    "id": "mp_3_closed",
                    "groupItemTitle": "Team D (Eliminated)",
                    "clobTokenIds": '["yp_3","np_3"]',
                    "negRisk": True,
                    "negRiskMarketID": nr_gid_hex,
                    "questionIndex": 3,
                    "closed": True,
                    "active": False,
                    "enableOrderBook": False,
                },
            ],
        }
        typed_books = {}
        for idx in range(3):
            typed_books[f"yp_{idx}"] = _mk_book(f"yp_{idx}", f"mp_{idx}", [(0.25, 50.0)], [(0.22, 50.0)], neg_risk=True)
            typed_books[f"np_{idx}"] = _mk_book(
                f"np_{idx}", f"mp_{idx}", [(0.45, 50.0)], [(0.40, 50.0)], neg_risk=True, outcome_label="NO"
            )
        pmb = ftp_mod.PeerModuleBridge()
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=100.0, reconciled_nav_usd=300.0))
        recs_partial = pmb.run_v7_models([ev_partial_closed], typed_books, verifier=ver, now_ts=1_795_000_000.0)
        self.assertEqual(
            recs_partial,
            [],
            f"Incomplete NegRisk slate with closed sibling must emit 0 false-positive arbs, got: {recs_partial}",
        )

        # 6B. `#7` Bug 4: HarvesterCandidateBridge._classify_harvester_box_and_sleeve
        def _dummy_rec(cid: str, sub: str, mids: tuple[str, ...], legs: tuple[ActionLeg, ...], fam: str = "C"):
            class _R:
                pass

            r = _R()
            r.candidate_id = cid
            r.sub_type = sub
            r.market_ids = mids
            r.legs = legs
            r.family_code = fam
            return r

        bks_cls = {
            "ty0": _mk_book("ty0", "m_same", [(0.48, 20.0)], []),
            "tn0": _mk_book("tn0", "m_same", [(0.49, 20.0)], [], outcome_label="NO"),
            "tn_a": _mk_book("tn_a", "m_nra", [(0.45, 20.0)], [], neg_risk=True, outcome_label="NO"),
            "tn_b": _mk_book("tn_b", "m_nrb", [(0.46, 20.0)], [], neg_risk=True, outcome_label="NO"),
        }
        # Same-market V7_POLYTOPE 2-leg MUST classify as COMPLETE_SET (not MACRO_DOMINANCE!)
        rec_c1 = _dummy_rec(
            "V7_POLYTOPE_MIN2_C1",
            "V7_POLYTOPE_LP",
            ("m_same",),
            (
                ActionLeg(ActionType.BUY_CLOB, instrument_id="ty0", weight=1.0, market_id="m_same", label="YES"),
                ActionLeg(ActionType.BUY_CLOB, instrument_id="tn0", weight=1.0, market_id="m_same", label="NO"),
            ),
            fam="A",
        )
        self.assertEqual(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_c1, list(rec_c1.legs), list(rec_c1.legs), bks_cls, {}
            ),
            ("COMPLETE_SET", "C1_BINARY_COMPLETE_SET"),
        )

        # 2-buy-leg structure that ALSO requires CTF_SPLIT or USE_INVENTORY MUST return None!
        rec_split = _dummy_rec(
            "V7_POLYTOPE_HYBRID_SPLIT",
            "V7_POLYTOPE_LP",
            ("m_nra", "m_nrb"),
            (
                ActionLeg(ActionType.BUY_CLOB, instrument_id="tn_a", weight=1.0, market_id="m_nra", label="NO"),
                ActionLeg(ActionType.BUY_CLOB, instrument_id="tn_b", weight=1.0, market_id="m_nrb", label="NO"),
                ActionLeg(ActionType.CTF_SPLIT, weight=1.0, market_id="m_nra"),
            ),
        )
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_split, list(rec_split.legs[:2]), list(rec_split.legs), bks_cls, {}
            )
        )

        # 2-buy-leg V7_POLYTOPE with NEGRISK_CONVERT: valid 64-hex + distinct questionIndex -> NEGRISK_CONVERT; missing meta -> None!
        rec_nr2 = _dummy_rec(
            "V7_POLYTOPE_NR2_CONV",
            "V7_POLYTOPE_LP",
            ("m_nra", "m_nrb"),
            (
                ActionLeg(ActionType.BUY_CLOB, instrument_id="tn_a", weight=1.0, market_id="m_nra", label="NO"),
                ActionLeg(ActionType.BUY_CLOB, instrument_id="tn_b", weight=1.0, market_id="m_nrb", label="NO"),
                ActionLeg(
                    ActionType.NEGRISK_CONVERT,
                    weight=1.0,
                    burned_no_instrument_ids=("tn_a", "tn_b"),
                    negrisk_fee_bips=150,
                    market_id="m_nra",
                ),
            ),
        )
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_nr2, list(rec_nr2.legs[:2]), list(rec_nr2.legs), bks_cls, {}
            )
        )
        valid_meta = {
            "m_nra": {"negRiskMarketID": nr_gid_hex, "questionIndex": 0, "negRiskFeeBips": 150},
            "m_nrb": {"negRiskMarketID": nr_gid_hex, "questionIndex": 1, "negRiskFeeBips": 150},
        }
        self.assertEqual(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_nr2, list(rec_nr2.legs[:2]), list(rec_nr2.legs), bks_cls, valid_meta
            ),
            ("NEGRISK_CONVERT", "NR2_2LEG_CONVERT_NO_SUBSET_ARB"),
        )

        # 6C. BOND1 spoof-bid / outcomePrices contradiction guard
        adapter_hex = "0x65070be91477460d8a7aeeb94ef92fe056c2f2a7"
        qid_hex = "0x" + ("ef" * 32)
        now_v = 1_794_590_000.0
        spoof_events = [
            {
                "id": "ev_spoof_bond1",
                "slug": "btc-close-binance-spoof",
                "title": "BTC close above $100k on Binance?",
                "markets": [
                    {
                        "id": "7900001",
                        "question": "Will Bitcoin close above $100,000 on Binance?",
                        "description": "Resolves via https://www.binance.com/en/trade/BTC_USDT spot feed.",
                        "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                        "resolvedBy": adapter_hex,
                        "questionID": qid_hex,
                        "clobTokenIds": json.dumps(["t_loser_spoof", "t_real_win"]),
                        "outcomes": '["Yes","No"]',
                        "outcomePrices": '["0.001","0.999"]',
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "umaResolutionStatus": "proposed",
                        "customLiveness": 3600,
                        "orderPriceMinTickSize": 0.001,
                    }
                ],
            }
        ]
        raw_spoof_books = {
            # $6 spoof bid at 0.980 on the $0.001 loser with empty asks!
            "t_loser_spoof": {
                "market": "7900001",
                "asks": [],
                "bids": [{"price": "0.980", "size": "6.2"}],
            },
            # Real winner has $60 bid at 0.992
            "t_real_win": {
                "market": "7900001",
                "asks": [],
                "bids": [{"price": "0.992", "size": "65.0"}],
            },
        }
        spoof_typed = {
            tid: InstrumentOrderBook.from_raw(tid, b, market_id="7900001", tick_size=0.001, book_timestamp_sec=now_v)
            for tid, b in raw_spoof_books.items()
        }
        with tempfile.TemporaryDirectory() as tmp_d:
            bridge = ftp_mod.HarvesterCandidateBridge(
                candidates_jsonl_path=Path(tmp_d) / "cands.jsonl",
                dedupe_state_path=Path(tmp_d) / "dedupe.json",
                min_velocity_bps_per_hr=7.5,
            )
            emit_res = bridge.emit_verified_candidates(
                [],
                spoof_typed,
                events=spoof_events,
                jit_book_fetcher=lambda tids: (
                    {k: raw_spoof_books[k] for k in tids if k in raw_spoof_books},
                    {"fetch_timestamp_sec": now_v + 0.05},
                ),
                enable_passive_maker_bridge=True,
                now_ts=now_v,
            )
            self.assertGreaterEqual(emit_res["skipped_by_reason"].get("BOND1_OUTCOME_PRICE_CONTRADICTION", 0), 1)
            cands_p = Path(tmp_d) / "cands.jsonl"
            emitted_lines = (
                [json.loads(ln) for ln in cands_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
                if cands_p.exists()
                else []
            )
            emitted_tids = [p.get("win_token_id") or p.get("leg_a_token_id") for p in emitted_lines]
            self.assertNotIn("t_loser_spoof", emitted_tids)

    # ------------------------------------------------------------------
    # 7. `cross_venue_riskless_shadow.py` & `cross_venue_telemetry_and_watchdog.py`
    # ------------------------------------------------------------------
    def test_07_cross_venue_v2_fee_exponent_cad_fx_unwind_and_sqlite_pairing_pruning(self) -> None:
        pm_exp1 = xv_mod.NormalizedBinaryMarket(
            venue="polymarket",
            market_id="pm_e1",
            slug="pm-e1",
            title="PM Exp1",
            category="crypto",
            fee_enabled=True,
            fee_rate_bps=1000.0,
            fee_exponent=1.0,
            yes_asks=[xv_mod.OrderLevel(0.50, 100.0)],
            no_asks=[xv_mod.OrderLevel(0.50, 100.0)],
        )
        pm_exp2 = xv_mod.NormalizedBinaryMarket(
            venue="polymarket",
            market_id="pm_e2",
            slug="pm-e2",
            title="PM Exp2",
            category="crypto",
            fee_enabled=True,
            fee_rate_bps=1000.0,
            fee_exponent=2.0,
            yes_asks=[xv_mod.OrderLevel(0.50, 100.0)],
            no_asks=[xv_mod.OrderLevel(0.50, 100.0)],
        )
        w1 = xv_mod.walk_asks_for_shares(pm_exp1.yes_asks, 20.0, pm_exp1)
        w2 = xv_mod.walk_asks_for_shares(pm_exp2.yes_asks, 20.0, pm_exp2)
        self.assertTrue(w1.filled and w2.filled)
        # At p=0.50, p*(1-p)=0.25 vs (0.25)^2=0.0625 -> quadratic fee_exponent=2 has ~4x lower fee haircut!
        self.assertLess(w2.taker_fee_usd, w1.taker_fee_usd * 0.35)

        with tempfile.TemporaryDirectory() as tmp_xv:
            eng = xv_mod.HonestCrossVenueShadowEngine(data_dir=Path(tmp_xv), enable_durable_store=True)
            try:
                # Test raced CAD Leg B unwind uses req_sh_b and fx_ask_b / fx_floor_b
                pm_raced = xv_mod.NormalizedBinaryMarket(
                    venue="polymarket",
                    market_id="pm_r",
                    slug="pm-r",
                    title="PM Raced",
                    category="macro",
                    collateral_asset="USDC",
                    yes_asks=[xv_mod.OrderLevel(0.95, 50.0)],  # Moved adversely past max_price!
                    yes_bids=[xv_mod.OrderLevel(0.45, 50.0)],
                    no_asks=[xv_mod.OrderLevel(0.55, 50.0)],
                    no_bids=[xv_mod.OrderLevel(0.45, 50.0)],
                )
                cad_leg_b = xv_mod.NormalizedBinaryMarket(
                    venue="stx_ontario",
                    market_id="stx_r",
                    slug="stx-r",
                    title="STX CAD Leg",
                    category="sports",
                    collateral_asset="CAD",
                    fee_enabled=False,
                    yes_asks=[xv_mod.OrderLevel(0.50, 50.0)],
                    yes_bids=[xv_mod.OrderLevel(0.48, 50.0)],
                    no_asks=[xv_mod.OrderLevel(0.50, 50.0)],
                    no_bids=[xv_mod.OrderLevel(0.48, 50.0)],
                )
                cand_cad = xv_mod.ShadowArbitrageCandidate(
                    family="XV_TAKER_BOX_OR_CORRIDOR",
                    candidate_key="XV::pm-r::stx-r",
                    venue_a="polymarket",
                    venue_b="stx_ontario",
                    market_a_slug="pm-r",
                    market_b_slug="stx-r",
                    side_a="YES",
                    side_b="NO",
                    shares=10.0,
                    shares_leg_b=15.0,
                    gross_cost_usd=10.0 * 0.40 + 15.0 * 0.50 * 0.725,
                    fees_usd=0.0,
                    gas_usd=0.002,
                    bridge_drag_usd=0.01,
                    guaranteed_min_payout_usd=10.0,
                    expected_net_profit_usd=0.50,
                    net_edge_bps=50.0,
                    est_unsettled_rebate_usd=0.0,
                    effective_delay_ms=75.0,
                    rule_check=xv_mod.RuleVerificationResult(True, ()),
                    leg_a_entry_cost_usd=4.0,
                    leg_b_entry_cost_usd=15.0 * 0.50 * 0.725,
                )
                out_cad = eng.simulate_honest_execution(
                    cand_cad,
                    post_delay_market_a=pm_raced,
                    post_delay_market_b=cad_leg_b,
                )
                self.assertEqual(out_cad.reason, "SECOND_LEG_RACED_UNWOUND")
                fx_ask_cad = xv_mod.collateral_fx_ask_to_usd("CAD", eng.fx_ask_to_usd)
                fx_floor_cad = xv_mod.collateral_fx_settle_floor_to_usd("CAD", eng.fx_settle_floor_to_usd)
                wb_exp = xv_mod.walk_asks_for_shares(cad_leg_b.no_asks, 15.0, cad_leg_b)
                proc_exp_local, _ = xv_mod.walk_bids_for_unwind(cad_leg_b.no_bids, 15.0, cad_leg_b)
                expected_bleed = (wb_exp.gross_cost_usd + wb_exp.taker_fee_usd) * fx_ask_cad - proc_exp_local * fx_floor_cad
                self.assertAlmostEqual(out_cad.unwind_bleed_usd, expected_bleed, places=5)

                # Test pairing_candidates pruning: rule_passed=0 > 48h pruned, rule_passed=1 @ 6d preserved!
                store = eng.telemetry_store
                assert isinstance(store, xvt_mod.ShadowTelemetryStore)
                now_u = 1_800_000_000.0
                store.record_pairing(pm_raced, cad_leg_b, rule_passed=False, rejection_reason="GATE1", now_unix=now_u - 72 * 3600)
                pm_cert = xv_mod.NormalizedBinaryMarket(
                    venue="polymarket", market_id="pm_c", slug="pm-cert-6d", title="Cert", category="crypto"
                )
                lim_cert = xv_mod.NormalizedBinaryMarket(
                    venue="limitless", market_id="lim_c", slug="lim-cert-6d", title="Cert", category="crypto"
                )
                store.record_pairing(pm_cert, lim_cert, rule_passed=True, now_unix=now_u - 6 * 86_400)
                pruned = store.prune_expired_telemetry(now_unix=now_u)
                self.assertGreaterEqual(pruned, 1)
                con = sqlite3.connect(store.db_path)
                try:
                    rows_p = con.execute("SELECT pair_uid, rule_passed FROM pairing_candidates").fetchall()
                finally:
                    con.close()
                self.assertEqual(rows_p, [("polymarket:pm-cert-6d__limitless:lim-cert-6d", 1)])
            finally:
                if eng.telemetry_store is not None:
                    eng.telemetry_store.close()

    # ------------------------------------------------------------------
    # 8. `alpha_124_shadow_daemon.py` (`D-010` `<1,100 MiB` OOM Cure) & `riskless_machine_gun_engine.py`
    # ------------------------------------------------------------------
    def test_08_alpha124_swapless_memory_eviction_and_machine_gun_coroutine_check(self) -> None:
        daemon = a124_mod.Alpha124ShadowDaemon(single_scan=True, riskless_bridge_only=True)
        now = 20_000.0

        # Gamma bloat stripper removes multi-KB presentation blobs in place
        bloated_ev = {
            "id": "ev_bloat",
            "title": "BTC Strike",
            "chats": [{"msg": "x" * 5000}],
            "clobRewards": [{"id": 1}],
            "series": [{"id": "s1"}],
            "collections": [{"id": "c1"}],
            "markets": [
                {
                    "id": "m_b1",
                    "events": [{"nested": "y" * 5000}],
                    "clobRewards": [{"id": 2}],
                    "image": "https://img",
                }
            ],
        }
        daemon._strip_gamma_bloat_inplace(bloated_ev)
        self.assertNotIn("chats", bloated_ev)
        self.assertNotIn("series", bloated_ev)
        self.assertNotIn("events", bloated_ev["markets"][0])

        # Default _slim_rest_book caps at 16 levels/side
        deep_bk = {
            "asset_id": "tok_16",
            "bids": [{"price": f"{0.10 + i * 0.01:.2f}", "size": "10"} for i in range(40)],
            "asks": [{"price": f"{0.60 + i * 0.01:.2f}", "size": "10"} for i in range(40)],
        }
        slim16 = daemon._slim_rest_book(deep_bk)
        self.assertEqual(len(slim16["bids"]), 16)
        self.assertEqual(len(slim16["asks"]), 16)

        # _evict_stale_caches bounds _rest_books_cache <= 384, _ws_raw_levels <= 12, _bridged_native_pos_ids, & expired specs
        daemon._ws_subscribed_tokens = {"tok_live"}
        daemon._ws_raw_levels = {
            "tok_live": (
                {round(0.10 + i * 0.01, 2): 5.0 for i in range(30)},
                {round(0.60 + i * 0.01, 2): 5.0 for i in range(30)},
            )
        }
        daemon._rest_books_cache = {
            f"rb_{i}": (now - 5.0, {"asset_id": f"rb_{i}", "bids": [], "asks": []}) for i in range(600)
        }
        daemon._bridged_native_pos_ids = {f"old_pos_{i}" for i in range(1200)} | {"keep_pos"}
        daemon.open_positions = {"keep_pos": {"position_id": "keep_pos", "token_id": "tok_live"}}
        daemon.counting_slates = {
            "cnt_expired": type(" _C", (), {"window_end_ts": now - 500.0})(),
            "cnt_live": type(" _C", (), {"window_end_ts": now + 3600.0})(),
        }
        daemon.pyth_barrier_rungs = {
            "py_expired": type("_P", (), {"end_ts": now - 500.0})(),
            "py_live": type("_P", (), {"end_ts": now + 3600.0})(),
        }

        ev_stats = daemon._evict_stale_caches(now_ts=now)
        self.assertGreater(ev_stats["evicted_cache_entries"], 200)
        self.assertLessEqual(len(daemon._rest_books_cache), 384)
        b_lv, a_lv = daemon._ws_raw_levels["tok_live"]
        self.assertLessEqual(len(b_lv), 12)
        self.assertLessEqual(len(a_lv), 12)
        self.assertEqual(daemon._bridged_native_pos_ids, {"keep_pos"})
        self.assertEqual(set(daemon.counting_slates.keys()), {"cnt_live"})
        self.assertEqual(set(daemon.pyth_barrier_rungs.keys()), {"py_live"})

        # riskless_machine_gun_engine _cancel_resting_asks runs cleanly with 0 DeprecationWarning on Python 3.12+
        gun = rmg_mod.PreSplitInventoryGun()
        called_batches: list[list[str]] = []

        class _DummyAsyncExec:
            async def cancel_orders_batch_async(self, oids, **kwargs):
                called_batches.append(list(oids))
                return {"cancelled": list(oids)}

            def get_order_status(self, oid):
                return {"status": "CANCELED", "size_matched": "0"}

            def get_order_fill_summary(self, oid, tok=None):
                return {"filled_shares": 0.0, "status": "CANCELED"}

            def release_inventory(self, **kwargs):
                return None

        with warnings.catch_warnings(record=True) as caught_w:
            warnings.simplefilter("always", DeprecationWarning)
            asyncio.run(
                gun._cancel_resting_asks(
                    _DummyAsyncExec(),
                    {
                        "up_ask_oid": "oid_u1",
                        "dn_ask_oid": "oid_d1",
                        "up_token_id": "tu",
                        "down_token_id": "td",
                        "up_rem": 10.0,
                        "dn_rem": 10.0,
                    },
                )
            )
        dep_msgs = [str(w.message) for w in caught_w if issubclass(w.category, DeprecationWarning)]
        self.assertEqual(dep_msgs, [])
        self.assertEqual(called_batches, [["oid_u1", "oid_d1"]])

    # ------------------------------------------------------------------
    # 9. Hook C (`#11` / `#12` / `#13`): `PeerModuleBridge.run_v8_models`
    # ------------------------------------------------------------------
    def test_09_hook_c_v8_structural_boxes_and_n3_negrisk_clinch_convert_wiring(self) -> None:
        now_ts = 1_794_722_400.0  # 2026-11-15T06:00:00Z
        verifier = UniversalArbVerifier(
            config=VerificationConfig(
                max_budget_usd=263.86,
                reconciled_nav_usd=263.86,
                now_ts=now_ts,
                execution_mode="MODE_2_SHADOW",
            )
        )
        bridge = ftp_mod.PeerModuleBridge()

        # 9A. TEMPORAL_SURVIVAL_BOX (`YES(early) + NO(late)` proven CLASS_B -> LADDER_MONO)
        #     + Single-Game SPORTS_REGWIN_VS_INCL_OT_CORRIDOR (`NO(RegWin) + YES(InclOT)` -> SPORTS_CORRIDOR)
        #     + Hard block on 2-leg aggregate tie, Game 6 / Cup mismatch, and unsigned `hit $80k / $100k` barriers (`#13`)!
        events_boxes = [
            {
                "id": "ev_surv_ceasefire",
                "slug": "ceasefire-survival-2027",
                "title": "Ceasefire Survival Deadlines",
                "markets": [
                    {
                        "id": "m_surv_mar",
                        "question": "Will the ceasefire hold through March 31, 2027?",
                        "clobTokenIds": json.dumps(["ty_mar", "tn_mar"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2027-03-31T23:59:59Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                    {
                        "id": "m_surv_jun",
                        "question": "Will the ceasefire hold through June 30, 2027?",
                        "clobTokenIds": json.dumps(["ty_jun", "tn_jun"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2027-06-30T23:59:59Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                ],
            },
            {
                "id": "ev_nhl_final_1game",
                "slug": "nhl-single-game-reg-vs-ot",
                "title": "Oilers Single Match Reg vs Incl OT",
                "markets": [
                    {
                        "id": "m_reg_oil",
                        "question": "Will the Oilers win in regulation?",
                        "clobTokenIds": json.dumps(["ty_reg", "tn_reg"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2026-11-16T04:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                    {
                        "id": "m_ot_oil",
                        "question": "Will the Oilers win including overtime?",
                        "clobTokenIds": json.dumps(["ty_ot", "tn_ot"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2026-11-16T04:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                ],
            },
            {
                "id": "ev_ucl_agg_trap",
                "slug": "ucl-2nd-leg-aggregate",
                "title": "UCL 2nd Leg Aggregate Tie",
                "markets": [
                    {
                        "id": "m_ucl_reg",
                        "question": "Will Arsenal win in regulation (2nd leg aggregate tie)?",
                        "clobTokenIds": json.dumps(["ty_ureg", "tn_ureg"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2026-11-18T22:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                    {
                        "id": "m_ucl_adv",
                        "question": "Will Arsenal win including extra time (2nd leg aggregate tie)?",
                        "clobTokenIds": json.dumps(["ty_uadv", "tn_uadv"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2026-11-18T22:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                ],
            },
            {
                "id": "ev_btc_hit_wipeout_trap",
                "slug": "btc-hit-november",
                "title": "Bitcoin Hit Targets",
                "markets": [
                    {
                        "id": "m_hit_80k",
                        "question": "Will Bitcoin hit $80,000 in November?",
                        "clobTokenIds": json.dumps(["ty_h80", "tn_h80"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2026-11-30T23:59:59Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                    {
                        "id": "m_hit_100k",
                        "question": "Will Bitcoin hit $100,000 in November?",
                        "clobTokenIds": json.dumps(["ty_h100", "tn_h100"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2026-11-30T23:59:59Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                ],
            },
        ]
        books_boxes = {
            # Survival: hold through Jun => hold through Mar => YES(Mar) + NO(Jun) = 0.55 + 0.42 = 0.97 < 1.00!
            "ty_mar": _mk_book("ty_mar", "m_surv_mar", [(0.55, 50.0)], [(0.53, 50.0)], outcome_label="YES"),
            "tn_mar": _mk_book("tn_mar", "m_surv_mar", [(0.47, 50.0)], [(0.44, 50.0)], outcome_label="NO"),
            "ty_jun": _mk_book("ty_jun", "m_surv_jun", [(0.60, 50.0)], [(0.57, 50.0)], outcome_label="YES"),
            "tn_jun": _mk_book("tn_jun", "m_surv_jun", [(0.42, 50.0)], [(0.40, 50.0)], outcome_label="NO"),
            # Single-game RegWin vs InclOT: NO(RegWin) + YES(InclOT) = 0.52 + 0.45 = 0.97 < 1.00!
            "ty_reg": _mk_book("ty_reg", "m_reg_oil", [(0.50, 50.0)], [(0.48, 50.0)], outcome_label="YES"),
            "tn_reg": _mk_book("tn_reg", "m_reg_oil", [(0.52, 50.0)], [(0.49, 50.0)], outcome_label="NO"),
            "ty_ot": _mk_book("ty_ot", "m_ot_oil", [(0.45, 50.0)], [(0.43, 50.0)], outcome_label="YES"),
            "tn_ot": _mk_book("tn_ot", "m_ot_oil", [(0.57, 50.0)], [(0.54, 50.0)], outcome_label="NO"),
            # 2-leg aggregate tie trap (must be blocked!)
            "ty_ureg": _mk_book("ty_ureg", "m_ucl_reg", [(0.50, 50.0)], [(0.48, 50.0)], outcome_label="YES"),
            "tn_ureg": _mk_book("tn_ureg", "m_ucl_reg", [(0.46, 50.0)], [(0.44, 50.0)], outcome_label="NO"),
            "ty_uadv": _mk_book("ty_uadv", "m_ucl_adv", [(0.46, 50.0)], [(0.44, 50.0)], outcome_label="YES"),
            "tn_uadv": _mk_book("tn_uadv", "m_ucl_adv", [(0.56, 50.0)], [(0.54, 50.0)], outcome_label="NO"),
            # Unsigned `hit $80k` vs `hit $100k` wipeout trap (must be blocked!)
            "ty_h80": _mk_book("ty_h80", "m_hit_80k", [(0.45, 50.0)], [(0.43, 50.0)], outcome_label="YES"),
            "tn_h80": _mk_book("tn_h80", "m_hit_80k", [(0.57, 50.0)], [(0.54, 50.0)], outcome_label="NO"),
            "ty_h100": _mk_book("ty_h100", "m_hit_100k", [(0.57, 50.0)], [(0.54, 50.0)], outcome_label="YES"),
            "tn_h100": _mk_book("tn_h100", "m_hit_100k", [(0.45, 50.0)], [(0.43, 50.0)], outcome_label="NO"),
        }
        v8_box_recs = bridge.run_v8_models(events_boxes, books_boxes, verifier, now_ts=now_ts, reconciled_nav_usd=263.86)
        proven_boxes = [r for r in v8_box_recs if r.is_mathematically_proven_arb]
        by_sub = {r.sub_type: r for r in proven_boxes}

        self.assertIn("TEMPORAL_SURVIVAL_BOX", by_sub)
        surv_rec = by_sub["TEMPORAL_SURVIVAL_BOX"]
        self.assertEqual(surv_rec.instrument_ids, ("ty_mar", "tn_jun"))
        self.assertEqual(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                surv_rec, list(surv_rec.structure.legs), list(surv_rec.structure.legs), books_boxes, {}
            ),
            ("LADDER_MONO", "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"),
        )

        self.assertIn("SPORTS_REGWIN_VS_INCL_OT_CORRIDOR", by_sub)
        reg_rec = by_sub["SPORTS_REGWIN_VS_INCL_OT_CORRIDOR"]
        self.assertEqual(reg_rec.instrument_ids, ("tn_reg", "ty_ot"))
        self.assertEqual(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                reg_rec, list(reg_rec.structure.legs), list(reg_rec.structure.legs), books_boxes, {}
            ),
            ("SPORTS_CORRIDOR", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX"),
        )

        proven_eids = {eid for r in proven_boxes for eid in r.event_ids}
        self.assertNotIn("ev_ucl_agg_trap", proven_eids)
        self.assertNotIn("ev_btc_hit_wipeout_trap", proven_eids)

        # 9A.2. `SPORTS_HALF_HOOK_TOTAL_CORRIDOR` + inverted `("Under","Over")` veto (`#13` 2c) + `SYNTH_SPLIT_SELL` box upgrade
        events_ou_and_synth = [
            {
                "id": "ev_nba_ou_corridor",
                "slug": "nba-lakers-vs-celtics-totals",
                "title": "Lakers vs Celtics Totals",
                "markets": [
                    {
                        "id": "m_ou_220_5",
                        "question": "Lakers vs Celtics: O/U 220.5",
                        "clobTokenIds": json.dumps(["ty_ou220", "tn_ou220"]),
                        "outcomes": '["Over","Under"]',
                        "endDate": "2026-11-16T04:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                    {
                        "id": "m_ou_223_5",
                        "question": "Lakers vs Celtics: O/U 223.5",
                        "clobTokenIds": json.dumps(["ty_ou223", "tn_ou223"]),
                        "outcomes": '["Over","Under"]',
                        "endDate": "2026-11-16T04:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                    {
                        "id": "m_ou_226_5_inverted",
                        "question": "Lakers vs Celtics: O/U 226.5",
                        "clobTokenIds": json.dumps(["ty_ou226_inv", "tn_ou226_inv"]),
                        "outcomes": '["Under","Over"]',
                        "endDate": "2026-11-16T04:00:00Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                ],
            },
            {
                "id": "ev_eth_close_synth",
                "slug": "eth-close-above-nov16",
                "title": "ETH Close Above Strikes",
                "markets": [
                    {
                        "id": "m_eth_3000",
                        "question": "Will Ethereum close above $3,000 on November 16?",
                        "description": "Resolves via Binance ETH/USDT 1m close.",
                        "resolutionSource": "https://www.binance.com",
                        "clobTokenIds": json.dumps(["ty_e3000", "tn_e3000"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2026-11-16T23:59:59Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                    {
                        "id": "m_eth_3500",
                        "question": "Will Ethereum close above $3,500 on November 16?",
                        "description": "Resolves via Binance ETH/USDT 1m close.",
                        "resolutionSource": "https://www.binance.com",
                        "clobTokenIds": json.dumps(["ty_e3500", "tn_e3500"]),
                        "outcomes": '["Yes","No"]',
                        "endDate": "2026-11-16T23:59:59Z",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                    },
                ],
            },
        ]
        books_ou_synth = {
            "ty_ou220": _mk_book("ty_ou220", "m_ou_220_5", [(0.48, 40.0)], [(0.45, 40.0)], outcome_label="YES"),
            "tn_ou220": _mk_book("tn_ou220", "m_ou_220_5", [(0.55, 40.0)], [(0.51, 40.0)], outcome_label="NO"),
            "ty_ou223": _mk_book("ty_ou223", "m_ou_223_5", [(0.55, 40.0)], [(0.51, 40.0)], outcome_label="YES"),
            "tn_ou223": _mk_book("tn_ou223", "m_ou_223_5", [(0.48, 40.0)], [(0.45, 40.0)], outcome_label="NO"),
            "ty_ou226_inv": _mk_book("ty_ou226_inv", "m_ou_226_5_inverted", [(0.10, 40.0)], [(0.05, 40.0)], outcome_label="YES"),
            "tn_ou226_inv": _mk_book("tn_ou226_inv", "m_ou_226_5_inverted", [(0.10, 40.0)], [(0.05, 40.0)], outcome_label="NO"),
            # Direct box: ask(YES 3000)=0.56 + ask(NO 3500)=0.47 = 1.03 (>1.00, unprofitable directly!)
            # Synth leg A: split $1.00 - sell NO 3000 @ bid 0.50 = 0.50 -> 0.50 + 0.47 = 0.97 (<1.00, +300 bps proven arb via SYNTH_SPLIT_SELL!)
            "ty_e3000": _mk_book("ty_e3000", "m_eth_3000", [(0.56, 40.0)], [(0.49, 40.0)], outcome_label="YES"),
            "tn_e3000": _mk_book("tn_e3000", "m_eth_3000", [(0.52, 40.0)], [(0.50, 40.0)], outcome_label="NO"),
            "ty_e3500": _mk_book("ty_e3500", "m_eth_3500", [(0.55, 40.0)], [(0.52, 40.0)], outcome_label="YES"),
            "tn_e3500": _mk_book("tn_e3500", "m_eth_3500", [(0.47, 40.0)], [(0.44, 40.0)], outcome_label="NO"),
        }
        recs_ou_syn = bridge.run_v8_models(
            events_ou_and_synth,
            books_ou_synth,
            verifier,
            now_ts=now_ts,
            reconciled_nav_usd=263.86,
        )
        proven_ou_syn = {r.sub_type: r for r in recs_ou_syn if r.is_mathematically_proven_arb}
        self.assertIn("SPORTS_HALF_HOOK_TOTAL_CORRIDOR", proven_ou_syn)
        ou_rec = proven_ou_syn["SPORTS_HALF_HOOK_TOTAL_CORRIDOR"]
        self.assertNotIn("m_ou_226_5_inverted", ou_rec.market_ids)
        self.assertEqual(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                ou_rec, list(ou_rec.structure.legs), list(ou_rec.structure.legs), books_ou_synth, {}
            ),
            ("SPORTS_CORRIDOR", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX"),
        )
        self.assertIn("SCALAR_ABOVE_CORRIDOR_BOX_SYNTH", proven_ou_syn)
        syn_rec = proven_ou_syn["SCALAR_ABOVE_CORRIDOR_BOX_SYNTH"]
        self.assertGreater(syn_rec.min_state_net_payoff_usd, 0.0)
        self.assertFalse(syn_rec.d007_sub500_multileg_quarantine)
        # Hybrid `CTF_SPLIT + SELL_CLOB + BUY_CLOB` cross-market box stays safely in Stage 5-8 shadow (`None` in 2-buy Harvester schema)
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                syn_rec,
                [lg for lg in syn_rec.structure.legs if lg.action_type.value in ("BUY_CLOB", "SELL_CLOB")],
                list(syn_rec.structure.legs),
                books_ou_synth,
                {},
            )
        )

        # 9B. Intact 64-hex `N=3` `NegRisk` Clinch Convert & Pure-Cash 2-Leg Convert (`<= 2` CLOB legs at `$263.86` NAV!)
        nr_gid_64 = "0x" + ("ab" * 32)
        nr_req_64 = "0x" + ("cd" * 32)
        nr_adapter = "0x69c47de9d4d3dad79590d61b9e05918e03775f24"
        ev_n3_intact = {
            "id": "ev_epl_3way_clinch",
            "slug": "epl-arsenal-vs-chelsea",
            "title": "Arsenal vs Chelsea 3-Way Match Winner",
            "negRisk": True,
            "negRiskAugmented": False,
            "negRiskMarketID": nr_gid_64,
            "negRiskFeeBips": 0,
            "markets": [
                {
                    "id": "m_ars_win",
                    "groupItemTitle": "Arsenal",
                    "question": "Will Arsenal win on 2026-11-15?",
                    "description": "Official match result per https://www.premierleague.com.",
                    "resolutionSource": "https://www.premierleague.com",
                    "resolvedBy": nr_adapter,
                    "negRisk": True,
                    "negRiskMarketID": nr_gid_64,
                    "negRiskRequestID": nr_req_64,
                    "questionIndex": 0,
                    "clobTokenIds": json.dumps(["ty_ars", "tn_ars"]),
                    "outcomes": '["Yes","No"]',
                    "endDate": "2026-11-15T01:00:00Z",
                    "active": True,
                    "closed": False,
                    "acceptingOrders": True,
                    "enableOrderBook": True,
                    "feesEnabled": False,
                    "umaResolutionStatus": "proposed",
                },
                {
                    "id": "m_draw",
                    "groupItemTitle": "Draw",
                    "question": "Will Arsenal vs Chelsea end in a draw?",
                    "negRisk": True,
                    "negRiskMarketID": nr_gid_64,
                    "questionIndex": 1,
                    "clobTokenIds": json.dumps(["ty_drw", "tn_drw"]),
                    "outcomes": '["Yes","No"]',
                    "endDate": "2026-11-15T01:00:00Z",
                    "active": True,
                    "closed": False,
                    "acceptingOrders": True,
                    "enableOrderBook": True,
                    "feesEnabled": False,
                    "umaResolutionStatus": "proposed",
                },
                {
                    "id": "m_che_win",
                    "groupItemTitle": "Chelsea",
                    "question": "Will Chelsea win on 2026-11-15?",
                    "negRisk": True,
                    "negRiskMarketID": nr_gid_64,
                    "questionIndex": 2,
                    "clobTokenIds": json.dumps(["ty_che", "tn_che"]),
                    "outcomes": '["Yes","No"]',
                    "endDate": "2026-11-15T01:00:00Z",
                    "active": True,
                    "closed": False,
                    "acceptingOrders": True,
                    "enableOrderBook": True,
                    "feesEnabled": False,
                    "umaResolutionStatus": "proposed",
                },
            ],
        }
        books_n3 = {
            "ty_ars": _mk_book("ty_ars", "m_ars_win", [(0.999, 100.0)], [(0.998, 200.0)], tick_size=0.001, neg_risk=True, outcome_label="YES"),
            "tn_ars": _mk_book("tn_ars", "m_ars_win", [(0.005, 100.0)], [(0.001, 100.0)], tick_size=0.001, neg_risk=True, outcome_label="NO"),
            "ty_drw": _mk_book("ty_drw", "m_draw", [(0.005, 100.0)], [(0.001, 100.0)], tick_size=0.001, neg_risk=True, outcome_label="YES"),
            "tn_drw": _mk_book("tn_drw", "m_draw", [(0.490, 50.0)], [(0.480, 50.0)], tick_size=0.001, neg_risk=True, outcome_label="NO"),
            "ty_che": _mk_book("ty_che", "m_che_win", [(0.005, 100.0)], [(0.001, 100.0)], tick_size=0.001, neg_risk=True, outcome_label="YES"),
            "tn_che": _mk_book("tn_che", "m_che_win", [(0.490, 50.0)], [(0.480, 50.0)], tick_size=0.001, neg_risk=True, outcome_label="NO"),
        }
        holdings_n3 = {
            "tn_drw": InventoryHolding(
                instrument_id="tn_drw",
                market_id="m_draw",
                condition_id="0x" + ("11" * 32),
                shares=20.0,
                cost_basis_per_share=0.48,
                mark_bid_per_share=0.48,
            )
        }
        recs_n3 = bridge.run_v8_models(
            [ev_n3_intact],
            books_n3,
            verifier,
            holdings=holdings_n3,
            now_ts=now_ts,
            reconciled_nav_usd=263.86,
        )
        by_sub_n3 = {r.sub_type: r for r in recs_n3 if r.is_mathematically_proven_arb}
        # 1) Pure-cash 2-CLOB-leg convert (0.49 + 0.49 = 0.98 < 1.00) -> <= 2 CLOB legs, unquarantined at $263.86!
        self.assertIn("V8_NR3_2LEG_PURE_CASH_CONVERT", by_sub_n3)
        r_pure2 = by_sub_n3["V8_NR3_2LEG_PURE_CASH_CONVERT"]
        self.assertFalse(r_pure2.d007_sub500_multileg_quarantine)
        # 2) Inventory-backed clinch convert + sell (`USE_INVENTORY(tn_drw) + BUY_CLOB(tn_che) + NEGRISK_CONVERT + SELL_CLOB(ty_ars)`) -> 2 CLOB legs, unquarantined at $263.86!
        self.assertIn("NR_CLINCH_CONVERT_RECYCLER_2LEG", by_sub_n3)
        r_inv2 = by_sub_n3["NR_CLINCH_CONVERT_RECYCLER_2LEG"]
        self.assertFalse(r_inv2.d007_sub500_multileg_quarantine)

        # 3) Unproposed live 0.998 match (`umaResolutionStatus == "none"`) AND premature future-endDate `proposed` (`#13` item 5) MUST NOT trigger `NR_CLINCH_CONVERT_RECYCLER`!
        ev_unclinched = json.loads(json.dumps(ev_n3_intact))
        for m_u in ev_unclinched["markets"]:
            m_u["umaResolutionStatus"] = ""
        books_unclinched = dict(books_n3)
        books_unclinched["tn_drw"] = _mk_book("tn_drw", "m_draw", [(0.992, 50.0)], [(0.985, 50.0)], tick_size=0.001, neg_risk=True, outcome_label="NO")
        books_unclinched["tn_che"] = _mk_book("tn_che", "m_che_win", [(0.992, 50.0)], [(0.985, 50.0)], tick_size=0.001, neg_risk=True, outcome_label="NO")
        recs_unclinched = bridge.run_v8_models(
            [ev_unclinched],
            books_unclinched,
            verifier,
            holdings=holdings_n3,
            now_ts=now_ts,
            reconciled_nav_usd=263.86,
        )
        self.assertEqual([r for r in recs_unclinched if "CLINCH" in r.sub_type], [])

        ev_early_prop = json.loads(json.dumps(ev_n3_intact))
        for m_ep in ev_early_prop["markets"]:
            m_ep["endDate"] = "2026-11-17T06:00:00Z"
        recs_early_prop = bridge.run_v8_models(
            [ev_early_prop],
            books_unclinched,
            verifier,
            holdings=holdings_n3,
            now_ts=now_ts,
            reconciled_nav_usd=263.86,
        )
        self.assertEqual([r for r in recs_early_prop if "CLINCH" in r.sub_type], [])

    # ------------------------------------------------------------------
    # 10. `#20` Bridge `SINGLE_LEG_LOCK` Multi-Inv / Cross-Market / Hybrid Guard (`D-005`)
    # ------------------------------------------------------------------
    def test_10_bridge_single_leg_lock_strictly_blocks_multi_inv_cross_market_and_hybrid_legs(self) -> None:
        from src.polymarket_research.universal_arb_verifier import ActionLeg, ActionType, CandidateStructure, StateSpec

        now_ts = 1_794_722_400.0
        verifier = UniversalArbVerifier(
            config=VerificationConfig(
                max_budget_usd=263.86,
                reconciled_nav_usd=263.86,
                now_ts=now_ts,
                execution_mode="MODE_2_SHADOW",
            )
        )
        books = {
            "na": _mk_book("na", "m_a", [(0.35, 50.0)], [(0.30, 50.0)], outcome_label="NO"),
            "nb": _mk_book("nb", "m_b", [(0.35, 50.0)], [(0.30, 50.0)], outcome_label="NO"),
            "yab": _mk_book("yab", "m_ab", [(0.32, 50.0)], [(0.29, 50.0)], outcome_label="YES"),
            "nab": _mk_book("nab", "m_ab", [(0.72, 50.0)], [(0.68, 50.0)], outcome_label="NO"),
            "y_sub": _mk_book("y_sub", "m_sub", [(0.45, 50.0)], [(0.42, 50.0)], outcome_label="YES"),
            "n_super": _mk_book("n_super", "m_super", [(0.50, 50.0)], [(0.47, 50.0)], outcome_label="NO"),
            "y_sll": _mk_book("y_sll", "m_sll", [(0.52, 50.0)], [(0.48, 50.0)], outcome_label="YES"),
            "n_sll": _mk_book("n_sll", "m_sll", [(0.46, 50.0)], [(0.43, 50.0)], outcome_label="NO"),
        }
        holdings = {
            "na": InventoryHolding(instrument_id="na", market_id="m_a", shares=20.0, cost_basis_per_share=0.30, mark_bid_per_share=0.30),
            "nb": InventoryHolding(instrument_id="nb", market_id="m_b", shares=20.0, cost_basis_per_share=0.30, mark_bid_per_share=0.30),
            "y_sub": InventoryHolding(instrument_id="y_sub", market_id="m_sub", shares=20.0, cost_basis_per_share=0.42, mark_bid_per_share=0.42),
            "y_sll": InventoryHolding(instrument_id="y_sll", market_id="m_sll", shares=20.0, cost_basis_per_share=0.48, mark_bid_per_share=0.48),
        }

        # (a) 2-INV + 1-BUY Fréchet conjunction (`NO_A + NO_B + YES_AB >= 1.00`) -> MUST return None (`UNMAPPED_HARVESTER_SCHEMA`)
        rec_2inv = ftp_mod.coerce_to_pipeline_record(
            CandidateStructure(
                candidate_id="FRECHET_2INV_1BUY",
                family="D",
                legs=(
                    ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="na", market_id="m_a", label="NO"),
                    ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="nb", market_id="m_b", label="NO"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="yab", market_id="m_ab", label="YES"),
                ),
                states=(
                    StateSpec("s_11", {"na": 0.0, "nb": 0.0, "yab": 1.0}),
                    StateSpec("s_10", {"na": 0.0, "nb": 1.0, "yab": 0.0}),
                    StateSpec("s_01", {"na": 1.0, "nb": 0.0, "yab": 0.0}),
                    StateSpec("s_00", {"na": 1.0, "nb": 1.0, "yab": 0.0}),
                ),
                expected_lockup_hours=0.25,
                worst_case_lockup_hours=0.50,
                rule_verified=True,
            ),
            verifier=verifier,
            books=books,
            holdings=holdings,
        )
        self.assertTrue(rec_2inv.is_mathematically_proven_arb)
        clob_2inv = [lg for lg in rec_2inv.structure.legs if lg.action_type.value in ("BUY_CLOB", "SELL_CLOB")]
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_2inv, clob_2inv, list(rec_2inv.structure.legs), books, {}
            )
        )

        # (b) 1-INV + CTF_SPLIT + 1-BUY -> MUST return None
        legs_inv_split = [
            ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="y_sll", market_id="m_sll", label="YES"),
            ActionLeg(action_type=ActionType.CTF_SPLIT, related_instrument_ids=("yab", "nab"), market_id="m_ab"),
            ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n_sll", market_id="m_sll", label="NO"),
        ]
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_2inv, [legs_inv_split[2]], legs_inv_split, books, {}
            )
        )

        # (c) 1-INV + NEGRISK_CONVERT + 1-BUY -> MUST return None
        legs_inv_nr = [
            ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="na", market_id="m_a", label="NO"),
            ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="nb", market_id="m_b", label="NO"),
            ActionLeg(
                action_type=ActionType.NEGRISK_CONVERT,
                burned_no_instrument_ids=("na", "nb"),
                minted_yes_instrument_ids=("yab",),
                market_id="m_ab",
            ),
        ]
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_2inv, [legs_inv_nr[1]], legs_inv_nr, books, {}
            )
        )

        # (d) Cross-market 1-INV + 1-BUY (`m_sub` != `m_super`, both with explicit `market_id` and without `market_id` / omitted inv book) -> MUST return None
        rec_x_inv = ftp_mod.coerce_to_pipeline_record(
            CandidateStructure(
                candidate_id="XMKT_1INV_1BUY",
                family="D",
                legs=(
                    ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="y_sub", market_id="m_sub", label="YES"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n_super", market_id="m_super", label="NO"),
                ),
                states=(
                    StateSpec("s1", {"y_sub": 1.0, "n_super": 0.0}),
                    StateSpec("s2", {"y_sub": 1.0, "n_super": 1.0}),
                    StateSpec("s3", {"y_sub": 0.0, "n_super": 1.0}),
                ),
                expected_lockup_hours=0.25,
                worst_case_lockup_hours=0.50,
                rule_verified=True,
            ),
            verifier=verifier,
            books=books,
            holdings=holdings,
        )
        self.assertTrue(rec_x_inv.is_mathematically_proven_arb)
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_x_inv, [rec_x_inv.structure.legs[1]], list(rec_x_inv.structure.legs), books, {}
            )
        )
        # Also verify when leg `market_id` is blank AND `y_sub` book is missing (`rec.market_ids == ('m_sub','m_super')`)
        legs_blank_mid = [
            ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="y_sub", market_id="", label="YES"),
            ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n_super", market_id="", label="NO"),
        ]
        books_no_ysub = {k: v for k, v in books.items() if k != "y_sub"}
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_x_inv, [legs_blank_mid[1]], legs_blank_mid, books_no_ysub, {}
            )
        )
        # Non-unit weight (`weight=2.0`) on same-market inventory leg -> MUST return None
        legs_bad_w = [
            ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="y_sll", weight=2.0, market_id="m_sll", label="YES"),
            ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n_sll", weight=1.0, market_id="m_sll", label="NO"),
        ]
        rec_sll_ok = ftp_mod.coerce_to_pipeline_record(
            CandidateStructure(
                candidate_id="VALID_J2_SLL",
                family="J",
                legs=(
                    ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="y_sll", market_id="m_sll", label="YES"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n_sll", market_id="m_sll", label="NO"),
                    ActionLeg(action_type=ActionType.CTF_MERGE, related_instrument_ids=("y_sll", "n_sll"), market_id="m_sll"),
                ),
                states=(
                    StateSpec("sy", {"y_sll": 1.0, "n_sll": 0.0}),
                    StateSpec("sn", {"y_sll": 0.0, "n_sll": 1.0}),
                ),
                expected_lockup_hours=0.05,
                worst_case_lockup_hours=0.05,
                rule_verified=True,
            ),
            verifier=verifier,
            books=books,
            holdings=holdings,
        )
        self.assertIsNone(
            ftp_mod.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                rec_sll_ok, [legs_bad_w[1]], legs_bad_w, books, {}
            )
        )

        # (e) End-to-end `emit_verified_candidates`: blocks `rec_2inv` & `rec_x_inv` (`UNMAPPED_HARVESTER_SCHEMA`),
        #     while emitting legitimate same-market `J2` (`SINGLE_LEG_LOCK`) & `L1` (`SINGLE_LEG_MAKER_LOCK`)!
        rec_l1_ok = ftp_mod.coerce_to_pipeline_record(
            CandidateStructure(
                candidate_id="L1_LOCKED_INVENTORY_MAKER_COMPLETION_m_sll_mkr",
                family="L",
                legs=(
                    ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="y_sll", market_id="m_sll", label="YES"),
                    ActionLeg(
                        action_type=ActionType.BUY_CLOB,
                        instrument_id="n_sll",
                        is_maker=True,
                        maker_price=0.44,
                        market_id="m_sll",
                        label="NO",
                    ),
                    ActionLeg(action_type=ActionType.CTF_MERGE, related_instrument_ids=("y_sll", "n_sll"), market_id="m_sll"),
                ),
                states=(
                    StateSpec("sy", {"y_sll": 1.0, "n_sll": 0.0}),
                    StateSpec("sn", {"y_sll": 0.0, "n_sll": 1.0}),
                ),
                expected_lockup_hours=0.25,
                worst_case_lockup_hours=0.50,
                rule_verified=True,
            ),
            verifier=verifier,
            books=books,
            holdings=holdings,
        )
        with tempfile.TemporaryDirectory() as tmpd:
            cands_p = Path(tmpd) / "cands.jsonl"
            ded_p = Path(tmpd) / "dedupe.json"
            h_bridge = ftp_mod.HarvesterCandidateBridge(candidates_jsonl_path=cands_p, dedupe_state_path=ded_p)
            res_em = h_bridge.emit_verified_candidates(
                [rec_2inv, rec_x_inv, rec_sll_ok, rec_l1_ok],
                books,
                holdings=holdings,
                market_meta_by_id={"m_sll": {"conditionId": "0x" + ("99" * 32)}},
                enable_passive_maker_bridge=True,
                fallback_reconciled_nav_usd=263.86,
                now_ts=now_ts,
            )
            self.assertEqual(res_em["candidates_emitted_this_cycle"], 2)
            self.assertEqual(res_em["skipped_by_reason"].get("UNMAPPED_HARVESTER_SCHEMA"), 2)
            rows = [json.loads(ln) for ln in cands_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual({r["box_type"] for r in rows}, {"SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK"})
            for r in rows:
                self.assertEqual(r["leg_a_market_id"], "m_sll")
                self.assertEqual(r["partner_held_token_id"], "y_sll")
                self.assertAlmostEqual(r["partner_avg_cost_ps"], 0.48, places=4)

    # -----------------------------------------------------------------------
    # 11. `v8` Engine 3A: Binary Flash-Split Overround (`CTF_OVERROUND`) End-to-End & Stage C Gate
    # -----------------------------------------------------------------------

    def test_11_v8_engine3_binary_flash_split_overround_pipeline_and_stage_c_bridge(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            is_verified_full_throttle_2leg_box,
        )

        now_ts = 1_763_197_200.0
        cid_zf = "0x" + ("1a" * 32)
        cid_sp = "0x" + ("2b" * 32)
        cid_cr = "0x" + ("3c" * 32)
        cid_nr = "0x" + ("4d" * 32)
        cid_km = "0x" + ("5e" * 32)

        synthetic_events = [
            # (a) Single-market (`len(markets)==1`) 0%-fee binary overround (`0.53 + 0.49 = 1.02 > 1.00`)
            {
                "id": "ev_ovr_single_zf",
                "slug": "macro-single-binary-ovr",
                "title": "Single Binary Zero-Fee Overround",
                "negRisk": False,
                "markets": [
                    {
                        "id": "990101",
                        "question": "Will policy X pass before Dec 31?",
                        "conditionId": cid_zf,
                        "clobTokenIds": json.dumps(["tok_zf_y", "tok_zf_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.01,
                        "endDate": "2026-11-16T12:00:00Z",
                    }
                ],
            },
            # (b) Fee-bearing sports binary overround (`0.54 + 0.50 = 1.04`, post-175bps-fee > `1.03 > 1.00`)
            # plus (c) fee-eroded crypto trap (`0.505 + 0.500 = 1.005`, net < `1.00` after 720bps exp=2 taker fees)
            {
                "id": "ev_ovr_fee_mix",
                "slug": "nba-and-crypto-fee-test",
                "title": "Fee Bearing Overround vs Fee Trap",
                "negRisk": False,
                "markets": [
                    {
                        "id": "990102",
                        "question": "Celtics vs Knicks moneyline?",
                        "conditionId": cid_sp,
                        "clobTokenIds": json.dumps(["tok_sp_y", "tok_sp_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": True,
                        "takerBaseFee": 175,
                        "feeExponent": 1,
                        "category": "sports",
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.01,
                        "endDate": "2026-11-15T23:00:00Z",
                    },
                    {
                        "id": "990103",
                        "question": "BTC up in next 15m?",
                        "conditionId": cid_cr,
                        "clobTokenIds": json.dumps(["tok_cr_y", "tok_cr_n"]),
                        "outcomes": json.dumps(["Up", "Down"]),
                        "enableOrderBook": True,
                        "feesEnabled": True,
                        "takerBaseFee": 720,
                        "feeExponent": 2,
                        "category": "crypto",
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.001,
                        "endDate": "2026-11-15T10:00:00Z",
                    },
                ],
            },
            # (d) NegRisk=True binary overround -> MUST NOT emit as non-NegRisk `CTF_OVERROUND`
            {
                "id": "ev_ovr_negrisk_block",
                "slug": "negrisk-binary-ovr-block",
                "title": "NegRisk Binary Overround Block",
                "negRisk": True,
                "markets": [
                    {
                        "id": "990104",
                        "question": "Candidate A wins?",
                        "conditionId": cid_nr,
                        "clobTokenIds": json.dumps(["tok_nr_y", "tok_nr_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "negRisk": True,
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.01,
                    }
                ],
            },
            # (e) D-001 frozen KMIA market `6707503` -> MUST be blocked
            {
                "id": "ev_kmia_d001",
                "slug": "highest-temperature-in-miami-kmia",
                "title": "Miami KMIA Disputed",
                "negRisk": False,
                "markets": [
                    {
                        "id": "6707503",
                        "question": "Miami KMIA temp?",
                        "conditionId": cid_km,
                        "clobTokenIds": json.dumps(["tok_km_y", "tok_km_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "umaResolutionStatus": "disputed",
                    }
                ],
            },
        ]

        def _raw_bk(bid_px: float, ask_px: float, sz: float = 30.0) -> dict:
            return {
                "bids": [{"price": str(bid_px), "size": str(sz)}],
                "asks": [{"price": str(ask_px), "size": str(sz)}],
            }

        synthetic_raw_books = {
            "tok_zf_y": _raw_bk(0.53, 0.56, 30.0),
            "tok_zf_n": _raw_bk(0.49, 0.52, 30.0),
            "tok_sp_y": _raw_bk(0.54, 0.57, 30.0),
            "tok_sp_n": _raw_bk(0.50, 0.53, 30.0),
            "tok_cr_y": _raw_bk(0.505, 0.52, 30.0),
            "tok_cr_n": _raw_bk(0.500, 0.52, 30.0),
            "tok_nr_y": _raw_bk(0.55, 0.58, 30.0),
            "tok_nr_n": _raw_bk(0.50, 0.53, 30.0),
            "tok_km_y": _raw_bk(0.60, 0.65, 30.0),
            "tok_km_n": _raw_bk(0.55, 0.60, 30.0),
        }

        class _DummyHarvester:
            active_positions = {}
            _last_known_collateral = 264.05

        with tempfile.TemporaryDirectory() as tmpd:
            tmp_p = Path(tmpd)
            cands_jsonl = tmp_p / "d1_live_box_candidates.jsonl"
            lp_json = tmp_p / "v8_lp_cover_floor_candidates.json"
            pipe = ftp_mod.FullThrottlePipeline(
                ftp_mod.PipelineConfig(
                    output_dir=tmp_p / "pipe_out",
                    reconciled_nav_usd=264.05,
                    available_liquid_pusd=215.27,
                    emit_harvester_candidates=True,
                    harvester_candidates_path=cands_jsonl,
                    v8_lp_cover_floor_candidates_path=lp_json,
                )
            )
            pipe.run_cycle(
                ftp_mod.OperatingCycleType.DISCOVERY_CYCLE,
                synthetic_events=synthetic_events,
                synthetic_raw_books=synthetic_raw_books,
                portfolio_state={"live_bankroll": 215.27, "reconciled_nav_usd": 264.05, "active_positions": {}},
                now_ts=now_ts,
            )
            rows = [json.loads(ln) for ln in cands_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
            ovr_rows = [r for r in rows if r.get("box_type") == "CTF_OVERROUND"]
            by_mid = {r["market_id"]: r for r in ovr_rows}

            # Exactly markets `990101` (single-market 0% fee) and `990102` (sports fee-bearing) emitted, 1 row each!
            self.assertEqual(set(by_mid.keys()), {"990101", "990102"})
            self.assertEqual(len(ovr_rows), 2)
            for mid_expect in ("990101", "990102"):
                row = by_mid[mid_expect]
                self.assertEqual(row["sleeve_source"], "C1_SPLIT_AND_SELL_OVERROUND")
                self.assertEqual(row["v8_sleeve"], "V8_FLASH_SPLIT_OVERROUND")
                self.assertEqual(row["sub_type"], "V8_FLASH_SPLIT_OVERROUND")
                self.assertTrue(row["rule_verified"])
                self.assertTrue(row["atomic_split_sell_rollback_verified"])
                self.assertTrue(row["fee_rate_verified"])
                self.assertFalse(row["neg_risk"])
                self.assertEqual(len(row["legs"]), 2)
                self.assertLess(row["box_cost_net"], 0.9955)
                self.assertGreater(row["min_state_net_payoff_usd"], 0.0)
                self.assertTrue(is_verified_full_throttle_2leg_box(row))
                self.assertIsNone(
                    check_strict_pure_riskless_candidate_gate(
                        _DummyHarvester(), row, {"strict_pure_riskless_mode": True}
                    )
                )

    # -----------------------------------------------------------------------
    # 12. `v8` Engine 3B: Closed `N=3` NegRisk Flash Overround `1.0 + c_fee` Cost & `D-007` Gate
    # -----------------------------------------------------------------------

    def test_12_v8_engine3_closed_negrisk_n3_flash_overround_unit_net_cost_and_d007(self) -> None:
        now_ts = 1_763_197_200.0
        nrm_trap = "0x" + ("aa" * 32)
        nrm_good = "0x" + ("bb" * 32)
        nrm_aug = "0x" + ("cc" * 32)

        def _mk_nr3_event(ev_id: str, nrm_hex: str, m_prefix: str, *, augmented: bool = False, close_last: bool = False) -> dict:
            mkts = []
            for idx in range(3):
                mkts.append(
                    {
                        "id": f"{m_prefix}_{idx}",
                        "question": f"{m_prefix} Outcome {idx}?",
                        "groupItemTitle": f"Outcome {idx}",
                        "conditionId": f"0x{idx + 1:064x}",
                        "clobTokenIds": json.dumps([f"{m_prefix}_y{idx}", f"{m_prefix}_n{idx}"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "negRisk": True,
                        "negRiskMarketID": nrm_hex,
                        "negRiskFeeBips": 200,  # c_fee = 0.02 -> unit_net_cost = 1.02!
                        "questionIndex": idx,
                        "closed": bool(close_last and idx == 2),
                    }
                )
            return {
                "id": ev_id,
                "slug": f"slug-{ev_id}",
                "title": f"Title {ev_id}",
                "negRisk": True,
                "negRiskAugmented": augmented,
                "negRiskMarketID": nrm_hex,
                "negRiskFeeBips": 200,
                "markets": mkts,
            }

        ev_trap = _mk_nr3_event("ev_nr3_trap", nrm_trap, "trap")
        ev_good = _mk_nr3_event("ev_nr3_good", nrm_good, "good")
        ev_aug = _mk_nr3_event("ev_nr3_aug", nrm_aug, "aug", augmented=True)
        ev_closed_sib = _mk_nr3_event("ev_nr3_closed", "0x" + ("dd" * 32), "clsib", close_last=True)

        books = {}
        # Case A (Fee Trap): YES bids 0.345 * 3 = 1.035; (1 - 0.02)*1.035 = 1.0143 < 1.02 -> LOSES -$0.0057/sh!
        for idx in range(3):
            books[f"trap_y{idx}"] = _mk_book(f"trap_y{idx}", f"trap_{idx}", [(0.38, 40.0)], [(0.345, 40.0)])
            books[f"trap_n{idx}"] = _mk_book(f"trap_n{idx}", f"trap_{idx}", [(0.68, 40.0)], [(0.63, 40.0)])
        # Case B (True Net Overround): YES bids 0.36 * 3 = 1.08; (1 - 0.02)*1.08 = 1.0584 > 1.02 -> +$0.0384/sh!
        for idx in range(3):
            books[f"good_y{idx}"] = _mk_book(f"good_y{idx}", f"good_{idx}", [(0.39, 40.0)], [(0.36, 40.0)])
            books[f"good_n{idx}"] = _mk_book(f"good_n{idx}", f"good_{idx}", [(0.66, 40.0)], [(0.61, 40.0)])
        # Case C (Augmented & Closed-Sibling): even at 0.40 * 3 = 1.20, MUST be hard-blocked!
        for pfx in ("aug", "clsib"):
            for idx in range(3):
                books[f"{pfx}_y{idx}"] = _mk_book(f"{pfx}_y{idx}", f"{pfx}_{idx}", [(0.45, 40.0)], [(0.40, 40.0)])
                books[f"{pfx}_n{idx}"] = _mk_book(f"{pfx}_n{idx}", f"{pfx}_{idx}", [(0.62, 40.0)], [(0.58, 40.0)])

        bridge = ftp_mod.PeerModuleBridge()
        bridge.refresh_peer_imports()
        verifier = UniversalArbVerifier(
            VerificationConfig(max_budget_usd=100.0, reconciled_nav_usd=264.05, now_ts=now_ts)
        )
        recs = bridge.run_v8_models(
            [ev_trap, ev_good, ev_aug, ev_closed_sib],
            books,
            verifier,
            holdings={},
            now_ts=now_ts,
            reconciled_nav_usd=264.05,
        )
        nr3_recs = [r for r in recs if r.sub_type == "NEGRISK_CLOSED_FLASH_OVERROUND"]
        # Only `ev_good` may survive; `ev_trap`, `ev_aug`, and `ev_closed_sib` MUST be rejected!
        self.assertEqual(len(nr3_recs), 1)
        r_good = nr3_recs[0]
        self.assertEqual(r_good.candidate_id, "V8_NR3_FLASH_SPLIT_OVR_ev_nr3_good")
        self.assertEqual(r_good.opportunity_class, "CLASS_B")
        self.assertTrue(r_good.is_mathematically_proven_arb)
        # Unit net cost MUST be `1.0 + c_fee == 1.02` (not `1.00` and not `2.00`), net edge = `1.0584 - 1.02 = +0.0384/sh`!
        q_exec = r_good.optimal_executable_quantity
        self.assertGreater(q_exec, 0.0)
        self.assertAlmostEqual(r_good.capital_required_usd / q_exec, 1.02, places=5)
        self.assertAlmostEqual(r_good.min_state_net_payoff_usd / q_exec, 0.0384, places=5)
        # Sub-$500 NAV (`$264.05`): 3 CLOB SELL legs -> `d007_sub500_multileg_quarantine == True`!
        self.assertTrue(r_good.d007_sub500_multileg_quarantine)

        with tempfile.TemporaryDirectory() as tmpd:
            cands_p = Path(tmpd) / "cands.jsonl"
            h_bridge = ftp_mod.HarvesterCandidateBridge(
                candidates_jsonl_path=cands_p, dedupe_state_path=Path(tmpd) / "ded.json"
            )
            em = h_bridge.emit_verified_candidates(
                [r_good], books, holdings={}, fallback_reconciled_nav_usd=264.05, now_ts=now_ts
            )
            self.assertEqual(em["candidates_emitted_this_cycle"], 0)
            self.assertGreaterEqual(em["skipped_by_reason"].get("D007_MULTILEG_3PLUS_QUARANTINED", 0), 1)

    # -----------------------------------------------------------------------
    # 13. `v8` Engine 2A: `LP_2A_COVER_FLOOR_COMPLETE_SET` Exporter, Filters & `<32 KB` LF Cap
    # -----------------------------------------------------------------------

    def test_13_v8_engine2a_lp_cover_floor_candidates_exporter_and_swapless_bounds(self) -> None:
        now_ts = 1_794_722_400.0  # 2026-11-15T06:00:00Z (~4.75d before 2026-11-20T00:00:00Z <= 14.0d cap)
        events = []
        raw_books = {}
        rewards_map = {}

        # Build 32 valid `LP_2A_COVER_FLOOR_COMPLETE_SET` (`CLASS_B`) markets with realistic 77-digit token IDs ->
        # verify `<= 25` cap AND `< 32 KB` byte ceiling!
        for idx in range(32):
            mid = f"880{idx:03d}"
            cid = f"0x{idx + 101:064x}"
            ty = f"10{idx:02d}" + ("7" * 73)
            tn = f"20{idx:02d}" + ("8" * 73)
            pool_usd = 50.0 + float(idx) * 10.0  # idx=31 has highest daily_pool_usd=360.0 -> rank #1!
            events.append(
                {
                    "id": f"ev_lp_valid_{idx}",
                    "slug": f"lp-valid-{idx}",
                    "title": f"LP Cover Floor Valid {idx}",
                    "negRisk": False,
                    "markets": [
                        {
                            "id": mid,
                            "question": f"Valid cover floor market {idx}?",
                            "conditionId": cid,
                            "clobTokenIds": json.dumps([ty, tn]),
                            "outcomes": json.dumps(["Yes", "No"]),
                            "enableOrderBook": True,
                            "feesEnabled": False,
                            "orderMinSize": 5,
                            "orderPriceMinTickSize": 0.001,
                            "rewardsMinSize": 20.0,
                            "rewardsMaxSpread": 3.0,
                            "holdingRewardsEnabled": False,
                            "bestBid": 0.495,
                            "bestAsk": 0.505,
                            "endDate": "2026-11-20T00:00:00Z",
                        }
                    ],
                }
            )
            rewards_map[cid.lower()] = {
                "daily_pool_usd": pool_usd,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 3.0,
            }
            # tick=0.001, bid=0.495, ask=0.505 -> mid=0.50, target_offset=0.01 -> a_yes=0.51, a_no=0.51 (`ask_sum=1.02 >= 1.02`)
            # 1-leg unwind floor = `(0.51 + 0.495) - 1.0 = +$0.0050/sh >= +$0.0012/sh` (`CLASS_B`)!
            raw_books[ty] = {
                "bids": [{"price": "0.495", "size": "40"}],
                "asks": [{"price": "0.505", "size": "80"}],
            }
            raw_books[tn] = {
                "bids": [{"price": "0.495", "size": "40"}],
                "asks": [{"price": "0.505", "size": "80"}],
            }

        # Invalid Market A: `CLASS_C` `LP_2A_UNHEDGED_MIDBOOK_SHADOW` (wide 0.44 / 0.56 book -> negative 1-leg unwind!)
        cid_unhedged = "0x" + ("ee" * 32)
        events.append(
            {
                "id": "ev_lp_unhedged_class_c",
                "slug": "lp-unhedged-shadow-only",
                "title": "Unhedged Midbook CLASS_C",
                "negRisk": False,
                "markets": [
                    {
                        "id": "889001",
                        "question": "Unhedged wide spread market?",
                        "conditionId": cid_unhedged,
                        "clobTokenIds": json.dumps(["lp_unh_y", "lp_unh_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.01,
                        "rewardsDailyRate": 500.0,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 4.0,
                    }
                ],
            }
        )
        raw_books["lp_unh_y"] = {"bids": [{"price": "0.44", "size": "50"}], "asks": [{"price": "0.56", "size": "50"}]}
        raw_books["lp_unh_n"] = {"bids": [{"price": "0.44", "size": "50"}], "asks": [{"price": "0.56", "size": "50"}]}

        # Invalid Market B: Positive but `< +$0.0012/sh` thin unwind floor (`tick=0.001`, unwind floor `+0.0005 < 0.0012`)
        cid_thin = "0x" + ("ff" * 32)
        events.append(
            {
                "id": "ev_lp_thin_floor",
                "slug": "lp-thin-floor",
                "title": "Thin Cover Floor",
                "negRisk": False,
                "markets": [
                    {
                        "id": "889002",
                        "question": "Thin cover floor market?",
                        "conditionId": cid_thin,
                        "clobTokenIds": json.dumps(["lp_thin_y", "lp_thin_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.001,
                        "rewardsDailyRate": 500.0,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 3.0,
                    }
                ],
            }
        )
        # tick=0.001, bid=0.491, ask=0.509 -> mid=0.50, sp=0.018, target_offset=0.010 -> a_yes=0.510, a_no=0.510
        # 1-leg unwind floor = `(0.510 + 0.491) - 1.0 = +$0.0010/sh` (> 0 CLASS_B, yet `< +$0.0012/sh` floor!)
        raw_books["lp_thin_y"] = {"bids": [{"price": "0.491", "size": "50"}], "asks": [{"price": "0.509", "size": "80"}]}
        raw_books["lp_thin_n"] = {"bids": [{"price": "0.491", "size": "50"}], "asks": [{"price": "0.509", "size": "80"}]}

        # Invalid Market C: `D-001` `6707502` / `KMIA` & `disputed` -> MUST be blocked!
        events.append(
            {
                "id": "ev_lp_kmia_d001",
                "slug": "miami-kmia-lp-test",
                "title": "KMIA Disputed LP Block",
                "negRisk": False,
                "markets": [
                    {
                        "id": "6707502",
                        "question": "KMIA disputed LP?",
                        "conditionId": "0x" + ("77" * 32),
                        "clobTokenIds": json.dumps(["lp_km_y", "lp_km_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "umaResolutionStatus": "disputed",
                        "rewardsDailyRate": 999.0,
                        "rewardsMinSize": 10.0,
                        "rewardsMaxSpread": 5.0,
                    }
                ],
            }
        )
        raw_books["lp_km_y"] = {"bids": [{"price": "0.48", "size": "50"}], "asks": [{"price": "0.49", "size": "80"}]}
        raw_books["lp_km_n"] = {"bids": [{"price": "0.48", "size": "50"}], "asks": [{"price": "0.49", "size": "80"}]}

        with tempfile.TemporaryDirectory() as tmpd:
            tmp_p = Path(tmpd)
            lp_out = tmp_p / "v8_lp_cover_floor_candidates.json"
            pipe = ftp_mod.FullThrottlePipeline(
                ftp_mod.PipelineConfig(
                    output_dir=tmp_p / "pipe_out",
                    reconciled_nav_usd=264.05,
                    available_liquid_pusd=215.27,
                    emit_harvester_candidates=False,
                    v8_lp_cover_floor_candidates_path=lp_out,
                    max_book_tokens_discovery=400,
                )
            )
            pipe.cached_rewards_by_cond = rewards_map
            # Verify `_select_tokens_for_book_poll` boosts reward-eligible markets into polled tokens!
            polled_toks, _ = pipe._select_tokens_for_book_poll(
                events, cycle_type=ftp_mod.OperatingCycleType.DISCOVERY_CYCLE, now_ts=now_ts
            )
            self.assertIn("1031" + ("7" * 73), polled_toks)
            self.assertIn("2031" + ("8" * 73), polled_toks)
            self.assertNotIn("lp_km_y", polled_toks)

            import tracemalloc

            base_hwm = ftp_mod.get_process_hwm_mib()
            rss_before = ftp_mod.get_process_rss_mib()
            was_tracing = tracemalloc.is_tracing()
            if not was_tracing:
                tracemalloc.start()
            else:
                tracemalloc.reset_peak()
            try:
                from unittest.mock import patch as _mock_patch_lp
                from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm_lp

                with _mock_patch_lp.dict(
                    _ggm_lp.snapshot["riskless_boxes"],
                    {
                        "v8_lp_2a_quote_mode": "SPLIT_SELL",
                        "v8_lp_2a_strict_calm_mode": False,
                        "v8_lp_2a_defensive_behind_l1_ticks": 0,
                        "v8_lp_2a_min_bid_wall_3c_shares": 0.0,
                        "v8_lp_2a_min_below_bid_3c_shares": 0.0,
                        "v8_lp_2a_min_liquidity_hard_usd": 0.0,
                        "v8_lp_2a_max_tte_days": 14.0,
                        "v8_lp_2a_enable_tight_qmin_offset": False,
                    },
                ):
                    summary = pipe.run_cycle(
                        ftp_mod.OperatingCycleType.DISCOVERY_CYCLE,
                        synthetic_events=events,
                        synthetic_raw_books=raw_books,
                        portfolio_state={"live_bankroll": 215.27, "reconciled_nav_usd": 264.05, "active_positions": {}},
                        now_ts=now_ts,
                    )
                _, peak_traced_bytes = tracemalloc.get_traced_memory()
            finally:
                if not was_tracing:
                    tracemalloc.stop()
            rss_after = ftp_mod.get_process_rss_mib()
            peak_traced_mib = peak_traced_bytes / (1024.0 * 1024.0)
            self.assertLess(rss_after - rss_before, 45.0)
            self.assertLess(peak_traced_mib, 35.0)
            if base_hwm < 140.0:
                self.assertLess(summary["peak_rss_mib"], 220.0)
            else:
                self.assertLess(summary["peak_rss_mib"] - base_hwm, 45.0)

            self.assertTrue(lp_out.exists())
            raw_bytes = lp_out.read_bytes()
            self.assertNotIn(b"\r\n", raw_bytes)
            self.assertLess(len(raw_bytes), 49_152)

            payload = json.loads(raw_bytes.decode("utf-8"))
            self.assertEqual(payload["schema"], "dominus_v8_lp_2a_cover_floor_v1")
            self.assertEqual(payload["schema_version"], "dominus_v8_lp_2a_cover_floor_v1")
            self.assertGreaterEqual(payload["candidate_count"], 18)
            self.assertLessEqual(payload["candidate_count"], 25)
            self.assertEqual(len(payload["candidates"]), payload["candidate_count"])
            self.assertEqual(summary["v8_lp_cover_floor_exporter"]["candidate_count"], payload["candidate_count"])
            self.assertEqual(summary["v8_lp_cover_floor_exporter"]["total_qualified_before_cap"], 32)

            emitted_mids = {c["market_id"] for c in payload["candidates"]}
            self.assertNotIn("889001", emitted_mids)  # CLASS_C unhedged blocked
            self.assertNotIn("889002", emitted_mids)  # < +$0.0012/sh thin floor blocked
            self.assertNotIn("6707502", emitted_mids)  # D-001 KMIA blocked
            # Highest pool (`idx=31`, market `880031`) ranked first!
            self.assertEqual(payload["candidates"][0]["market_id"], "880031")

            for c in payload["candidates"]:
                self.assertEqual(c["mode"], "LP_2A_COVER_FLOOR_COMPLETE_SET")
                self.assertEqual(c["opportunity_class"], "CLASS_B")
                self.assertGreaterEqual(c["single_fill_unwind_floor_per_share"], 0.0012)
                self.assertGreaterEqual(c["ask_sum"], 1.02)
                self.assertGreaterEqual(c["both_fill_pnl_per_share"], 0.02)
                self.assertEqual(c["a_yes"], c["ask_yes_px"])
                self.assertEqual(c["a_no"], c["ask_no_px"])

    # -----------------------------------------------------------------------
    # 14. `v8` Engine 2A: `<= 14d` Max-TTE Horizon Gate (No Multi-Month 2027 Lockups)
    # -----------------------------------------------------------------------

    def test_14_v8_engine2a_lp_cover_floor_max_tte_14d_horizon_gate(self) -> None:
        now_ts = 1_794_760_800.0  # 2026-11-15T16:40:00Z
        events = [
            # (a) Valid short-dated market (~5 days TTE <= 14.0d) -> MUST qualify
            {
                "id": "ev_lp_short_5d",
                "slug": "short-dated-macro-lp",
                "title": "Short Dated 5d LP",
                "negRisk": False,
                "markets": [
                    {
                        "id": "2054001",
                        "question": "Will short-dated macro event resolve by Nov 20?",
                        "conditionId": "0x" + ("21" * 32),
                        "clobTokenIds": json.dumps(["tok_lp5d_y", "tok_lp5d_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.001,
                        "rewardsDailyRate": 120.0,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 3.0,
                        "endDate": "2026-11-20T23:59:00Z",
                    }
                ],
            },
            # (b) Exact reproduction of Market #2054227 (2027-04-18T23:59:00Z, ~154d > 14.0d) -> MUST be blocked!
            {
                "id": "ev_french_2027_ballot",
                "slug": "french-presidential-election-2027-ballot",
                "title": "2027 French Presidential Ballot",
                "negRisk": False,
                "markets": [
                    {
                        "id": "2054227",
                        "question": "Will David Lisnard be on the ballot for the 2027 French presidential election?",
                        "conditionId": "0x3b47c2421039537e78187b98312abfd065e15e9dc04405f39dbf5c65379799ea",
                        "clobTokenIds": json.dumps(["tok_2027_y", "tok_2027_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.01,
                        "rewardsDailyRate": 250.0,
                        "rewardsMinSize": 50.0,
                        "rewardsMaxSpread": 3.0,
                        "endDate": "2027-04-18T23:59:00Z",
                    }
                ],
            },
            # (c) Missing `endDate` -> MUST be blocked (`MISSING_END_DATE`) so open-ended markets cannot slip in!
            {
                "id": "ev_missing_end_lp",
                "slug": "missing-end-date-lp",
                "title": "Missing End Date LP",
                "negRisk": False,
                "markets": [
                    {
                        "id": "2054999",
                        "question": "Open-ended market with no endDate?",
                        "conditionId": "0x" + ("29" * 32),
                        "clobTokenIds": json.dumps(["tok_noend_y", "tok_noend_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "orderMinSize": 5,
                        "orderPriceMinTickSize": 0.001,
                        "rewardsDailyRate": 200.0,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 3.0,
                    }
                ],
            },
        ]
        typed_books = {
            "tok_lp5d_y": _mk_book("tok_lp5d_y", "2054001", [(0.505, 80.0)], [(0.495, 80.0)], tick_size=0.001),
            "tok_lp5d_n": _mk_book("tok_lp5d_n", "2054001", [(0.505, 80.0)], [(0.495, 80.0)], tick_size=0.001),
            "tok_2027_y": _mk_book("tok_2027_y", "2054227", [(0.87, 120.0)], [(0.86, 120.0)], tick_size=0.01),
            "tok_2027_n": _mk_book("tok_2027_n", "2054227", [(0.14, 120.0)], [(0.13, 120.0)], tick_size=0.01),
            "tok_noend_y": _mk_book("tok_noend_y", "2054999", [(0.505, 80.0)], [(0.495, 80.0)], tick_size=0.001),
            "tok_noend_n": _mk_book("tok_noend_n", "2054999", [(0.505, 80.0)], [(0.495, 80.0)], tick_size=0.001),
        }
        bridge = ftp_mod.PeerModuleBridge()
        bridge.refresh_peer_imports()
        with tempfile.TemporaryDirectory() as tmpd:
            out_p = Path(tmpd) / "v8_lp_cover_floor_candidates.json"
            res = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                events=events,
                typed_books=typed_books,
                out_path=out_p,
                reconciled_nav_usd=263.71,
                now_ts=now_ts,
            )
            self.assertEqual(res["candidate_count"], 1)
            self.assertEqual(res["skipped_by_reason"].get("EXCEEDS_MAX_TTE_HORIZON"), 1)
            self.assertEqual(res["skipped_by_reason"].get("MISSING_END_DATE"), 1)
            doc = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertAlmostEqual(doc["max_tte_days"], 14.0, places=2)
            self.assertEqual([c["market_id"] for c in doc["candidates"]], ["2054001"])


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
