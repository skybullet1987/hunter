"""
Comprehensive unittest suite for Dominus v7 Cross-Platform, Betfair/TradFi,
Lead-Lag Maker Shading, Polygon CTF/NegRisk On-Chain Loops, Bug Fixes, and
Staged Protected-File Proposals (`tests/test_v7_cross_venue_arb.py`).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
from datetime import datetime, timezone
import sys
from pathlib import Path
import tempfile
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.polymarket_research.cross_venue_connectors import (
    BetfairTradFiReferenceConnector,
    HttpReadResult,
    KalshiPublicConnector,
    LimitlessConnector,
    PredictFunConnector,
    ProbableMarketsConnector,
    ResilientReadOnlyTransport,
)
from src.polymarket_research.cross_venue_l2_and_baskets import (
    COLLATERAL_BASIS_HAIRCUT_BPS,
    LegSpec,
    Level2ExecutionSimulator,
)
from src.polymarket_research.cross_venue_riskless_shadow import (
    CrossVenueRuleVerifier,
    HonestCrossVenueShadowEngine,
    LiveCrossVenueShadowCollector,
    NormalizedBinaryMarket,
    OrderLevel,
    compute_venue_taker_fee_usd,
)
from src.polymarket_research.tradfi_sports_zero_fee_engine import (
    compare_polymarket_and_decimal_sportsbook_box,
)
from src.polymarket_research.v6_restriction_and_capital_allocator import (
    ExecutionMode,
    OpportunityClass,
    PortfolioCandidateSpec,
    assess_r26_to_r32_venue_restrictions,
    assess_v7_extended_venue_restrictions,
    evaluate_v7_capital_tier_allocation,
)
from src.polymarket_research.v7_xv_cross_venue_strategy_engine import (
    CrossVenueReferenceQuote,
    SportsRuleContractSpec,
    american_odds_to_decimal,
    betfair_net_commission_effective_prob,
    compute_cross_venue_lead_lag_maker_shade,
    decimal_odds_to_implied_prob,
    devig_power_probs,
    evaluate_ctf_merge_vs_hold_velocity,
    evaluate_ctf_split_cross_venue_synth_arb,
    evaluate_negrisk_convert_capital_efficiency,
    evaluate_polymarket_vs_betfair_sports_arb,
    fractional_odds_to_decimal,
    run_v7_cross_venue_benchmark,
    verify_sports_cross_venue_rule_parity,
)


def _make_pm_binary(
    *,
    slug: str = "pm-test-market",
    yes_ask: float = 0.45,
    yes_bid: float = 0.43,
    no_ask: float = 0.54,
    no_bid: float = 0.52,
    depth: float = 100.0,
    fee_bps: float = 0.0,
    fee_exp: float = 1.0,
    category: str = "sports",
    sport: str = "nba",
    cancel_rule: str = "VOID",
    tennis_rule: str = "NA",
    oracle_family: str = "chainlink_60s_twap",
    strike_price: float | None = None,
    strike_direction: str = "",
    asset: str = "BTC",
    end_ts: int | None = None,
) -> NormalizedBinaryMarket:
    now_ms = int(time.time() * 1000)
    return NormalizedBinaryMarket(
        venue="polymarket",
        market_id=slug,
        slug=slug,
        title=slug,
        category=category,
        yes_asks=[OrderLevel(yes_ask, depth)],
        yes_bids=[OrderLevel(yes_bid, depth)],
        no_asks=[OrderLevel(no_ask, depth)],
        no_bids=[OrderLevel(no_bid, depth)],
        fee_rate_bps=fee_bps,
        fee_enabled=(fee_bps > 0.0),
        fee_exponent=fee_exp,
        min_shares=5.0,
        supports_split_merge=True,
        asset=asset,
        horizon="match" if category == "sports" else "1h",
        oracle_family=oracle_family,
        strike_price=strike_price,
        strike_direction=strike_direction,
        end_ts=end_ts or (int(time.time()) + 3600),
        cancel_rule=cancel_rule,
        tennis_retirement_rule=tennis_rule,
        sport=sport,
        quote_ts_ms=now_ms,
        collateral_asset="USDC.e",
    )


class TestV7CrossVenueArbitrage(unittest.TestCase):
    def test_odds_conversion_power_devig_and_betfair_net_commission(self) -> None:
        self.assertAlmostEqual(american_odds_to_decimal(150), 2.5, places=6)
        self.assertAlmostEqual(american_odds_to_decimal(-110), 1.90909091, places=6)
        self.assertAlmostEqual(fractional_odds_to_decimal(5, 2), 3.5, places=6)
        self.assertAlmostEqual(decimal_odds_to_implied_prob(2.5), 0.4, places=6)

        # Power devigging on sharp 2.5% overround 2-way line sums to 1.0 and trims longshot proportionally
        fair = devig_power_probs([0.75, 0.28])
        self.assertAlmostEqual(sum(fair), 1.0, places=6)
        self.assertGreater(fair[0], 0.725)
        self.assertLess(fair[1], 0.275)

        # Betfair 5% net-win commission at O=2.0: 1/(1 + 1*0.95) = 0.51282051; Lay 2.0 equivalent == Back 2.0
        q_back = betfair_net_commission_effective_prob(2.0, 0.05, is_lay=False)
        q_lay = betfair_net_commission_effective_prob(2.0, 0.05, is_lay=True)
        self.assertAlmostEqual(q_back, 1.0 / 1.95, places=8)
        self.assertAlmostEqual(q_lay, 1.0 / 1.95, places=8)

        # Must match compute_venue_taker_fee_usd for betfair exact post-commission surcharge
        bf_mkt = NormalizedBinaryMarket(
            venue="betfair",
            market_id="bf-1",
            slug="bf-1",
            title="Home vs Away",
            category="sports",
            fee_rate_bps=500.0,
            fee_enabled=True,
        )
        fee = compute_venue_taker_fee_usd(bf_mkt, 10.0, 0.50, is_maker=False)
        self.assertAlmostEqual(fee, 10.0 * (1.0 / 1.95 - 0.50), places=7)

        # Direct box comparison between zero-fee Polymarket and Betfair/TradFi decimal odds
        cmp_res = compare_polymarket_and_decimal_sportsbook_box(
            pm_yes_ask=0.45,
            pm_no_ask=0.56,
            ext_back_yes_decimal=2.15,
            ext_back_no_decimal=1.96,  # 1/(1 + 0.96*0.95) = 0.523013 => 0.45 + 0.523013 = 0.973013
            ext_commission_rate=0.05,
            rules_parity_verified=True,
        )
        self.assertTrue(cmp_res["actionable"])
        self.assertEqual(cmp_res["best_direction"], "BUY_PM_YES__BACK_EXT_NO")
        self.assertGreater(cmp_res["net_edge_bps"], 250.0)

    def test_sports_double_zero_rule_parity_vetoes_all_mismatches(self) -> None:
        base_pm = SportsRuleContractSpec(
            venue="polymarket",
            sport="soccer",
            includes_overtime=False,
            soccer_market_type="TWO_WAY_ADVANCE",
            cancel_rule="50_50",
        )
        bf_90m = SportsRuleContractSpec(
            venue="betfair",
            sport="soccer",
            includes_overtime=False,
            soccer_market_type="THREE_WAY_90M",
            cancel_rule="VOID",
        )
        ok, fails = verify_sports_cross_venue_rule_parity(base_pm, bf_90m)
        self.assertFalse(ok)
        self.assertTrue(any("SOCCER_DRAW_OR_ADVANCE_MISMATCH" in f for f in fails))
        self.assertTrue(any("CANCEL_SETTLEMENT_MISMATCH" in f for f in fails))

        # Tennis ONE_BALL vs ONE_SET veto
        t_pm = SportsRuleContractSpec(venue="polymarket", sport="tennis", tennis_retirement_rule="ONE_BALL", cancel_rule="VOID")
        t_bf = SportsRuleContractSpec(venue="betfair", sport="tennis", tennis_retirement_rule="ONE_SET", cancel_rule="VOID")
        ok_t, fails_t = verify_sports_cross_venue_rule_parity(t_pm, t_bf)
        self.assertFalse(ok_t)
        self.assertIn("TENNIS_RETIREMENT_MISMATCH:ONE_BALL!=ONE_SET", fails_t)

        # NHL OT vs 60m regulation veto
        nhl_ot = SportsRuleContractSpec(venue="polymarket", sport="nhl", includes_overtime=True, cancel_rule="VOID")
        nhl_reg = SportsRuleContractSpec(venue="pinnacle", sport="nhl", includes_overtime=False, cancel_rule="VOID")
        ok_n, fails_n = verify_sports_cross_venue_rule_parity(nhl_ot, nhl_reg)
        self.assertFalse(ok_n)
        self.assertTrue(any("OT_REGULATION_MISMATCH" in f for f in fails_n))

        # Clean matching NBA box approves & calculates executable net edge + RODC
        nba_pm = SportsRuleContractSpec(venue="polymarket", sport="nba", includes_overtime=True, cancel_rule="VOID")
        nba_bf = SportsRuleContractSpec(venue="betfair", sport="nba", includes_overtime=True, cancel_rule="VOID", in_play_delay_ms=100.0)
        pm_mkt = _make_pm_binary(slug="nba-bos-nyk", yes_ask=0.44, no_ask=0.58, cancel_rule="VOID", sport="nba")
        arb = evaluate_polymarket_vs_betfair_sports_arb(
            pm_mkt,
            pm_side="YES",
            ext_venue="betfair",
            ext_hedge_decimal_odds=2.02,  # 1/(1+1.02*0.95) = 0.50787 => sum ~0.94787
            ext_commission_rate=0.05,
            ext_liquidity_usd=500.0,
            clip_payout_usd=25.0,
            pm_spec=nba_pm,
            ext_spec=nba_bf,
            lockup_hours=3.0,
        )
        self.assertTrue(arb["passed_rule_parity"])
        self.assertTrue(arb["actionable"])
        self.assertTrue(arb["is_riskless_arb"])
        self.assertGreater(arb["executable_net_edge_bps"], 450.0)
        self.assertGreater(arb["rodc_bps_per_hr"], 100.0)

    def test_kalshi_connector_brti_corridor_and_betfair_normalizer(self) -> None:
        exp_iso = datetime.fromtimestamp(int(time.time()) + 3600, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        raw_kalshi = {
            "ticker": "KXBTCD-26NOV15-T90000",
            "title": "Bitcoin above $90,000 at 5pm?",
            "category": "Crypto",
            "status": "open",
            "strike_type": "greater",
            "floor_strike": 90000.0,
            "close_time": exp_iso,
        }
        book_payload = {
            "orderbook_fp": {
                "yes_dollars": [[0.48, 25.0]],
                "no_dollars": [[0.50, 25.0]],
            }
        }
        k_conn = KalshiPublicConnector()
        self.assertTrue(k_conn.execution_blocked)
        k_mkt = k_conn.parse_public_market(raw_kalshi, book_payload)
        self.assertIsNotNone(k_mkt)
        assert k_mkt is not None
        self.assertEqual(k_mkt.asset, "BTC")
        self.assertEqual(k_mkt.oracle_family, "cf_brti_60s")
        self.assertEqual(k_mkt.strike_price, 90000.0)
        self.assertEqual(k_mkt.strike_direction, "ABOVE")
        self.assertIsNotNone(k_mkt.end_ts)

        # Tight positive CF BRTI vs Chainlink strike corridor (+$200 < 0.50% of $90,000 = $450) MUST fail Gate 2!
        pm_tight = _make_pm_binary(
            slug="pm-btc-89800",
            category="crypto",
            sport="",
            asset="BTC",
            oracle_family="chainlink_60s_twap",
            strike_price=89800.0,
            strike_direction="ABOVE",
            end_ts=k_mkt.end_ts,
        )
        verifier = CrossVenueRuleVerifier(min_cross_oracle_basis_pct=0.0025)
        res_tight = verifier.verify_pair(pm_tight, k_mkt, side_a="YES", side_b="NO", price_a=0.45, price_b=0.52)
        self.assertFalse(res_tight.passed)
        self.assertTrue(any("GATE2_INSUFFICIENT_ORACLE_CORRIDOR" in g for g in res_tight.gate_failures))

        # Wide corridor (PM >= $89,200 YES + Kalshi <= $90,000 NO => $800 > $450 0.50% BRTI basis floor) passes Gate 2!
        pm_wide = _make_pm_binary(
            slug="pm-btc-89200",
            category="crypto",
            sport="",
            asset="BTC",
            oracle_family="chainlink_60s_twap",
            strike_price=89200.0,
            strike_direction="ABOVE",
            end_ts=k_mkt.end_ts,
        )
        res_wide = verifier.verify_pair(pm_wide, k_mkt, side_a="YES", side_b="NO", price_a=0.45, price_b=0.48)
        self.assertTrue(res_wide.passed, msg=f"Expected wide BRTI corridor to pass, got {res_wide.gate_failures}")

        # Verify async poll_markets alias on KalshiPublicConnector
        async def _fake_req(url: str, headers: dict, timeout: float):
            if "/orderbook" in url:
                return 200, '{"orderbook_fp": {"yes_dollars": [[0.48, 20.0]], "no_dollars": [[0.50, 20.0]]}}', {}, 5.0
            return 200, '{"markets": [{"ticker": "KXBTCD-26NOV15-T90000", "title": "BTC above $90,000", "status": "open", "floor_strike": 90000}]}', {}, 5.0

        async def _run_poll():
            tr = ResilientReadOnlyTransport(network_disabled=False, raw_requester=_fake_req)
            return await k_conn.poll_markets(tr)

        polled = asyncio.run(_run_poll())
        self.assertEqual(len(polled), 1)
        self.assertEqual(polled[0].oracle_family, "cf_brti_60s")

        # BetfairTradFiReferenceConnector normalizer test
        bf_conn = BetfairTradFiReferenceConnector(commission_rate=0.05)
        self.assertTrue(bf_conn.execution_blocked)
        bf_mkt = BetfairTradFiReferenceConnector.parse_decimal_odds_market(
            {
                "market_id": "1.234567",
                "team_a": "Celtics",
                "team_b": "Knicks",
                "sport": "nba",
                "back_odds_a": 2.10,
                "lay_odds_a": 2.12,
                "back_odds_b": 1.88,
                "lay_odds_b": 1.90,
                "size_a_usd": 400.0,
                "size_b_usd": 400.0,
            }
        )
        self.assertIsNotNone(bf_mkt)
        assert bf_mkt is not None
        self.assertEqual(bf_mkt.venue, "betfair")
        self.assertFalse(bf_mkt.has_crossed_or_invalid_book())

    def test_lead_lag_fair_value_shading_and_toxic_quote_pull(self) -> None:
        pm = _make_pm_binary(slug="pm-shaded-maker", yes_bid=0.46, yes_ask=0.49, no_ask=0.49, no_bid=0.47)
        refs_healthy = [
            CrossVenueReferenceQuote(venue="kalshi", fair_yes_prob=0.51, quote_age_ms=80.0, top_depth_usd=400.0, sharpness_weight=1.3),
            CrossVenueReferenceQuote(venue="betfair", fair_yes_prob=0.505, quote_age_ms=120.0, top_depth_usd=900.0, sharpness_weight=1.5),
            CrossVenueReferenceQuote(venue="limitless", fair_yes_prob=0.20, quote_age_ms=25_000.0, top_depth_usd=500.0),  # Stale! Ignored!
        ]
        dec_ok = compute_cross_venue_lead_lag_maker_shade(
            pm,
            refs_healthy,
            pm_side="YES",
            hedge_ask_price=0.49,
            min_riskless_edge_bps=50.0,
            current_working_bid=0.46,
        )
        self.assertIn(dec_ok.action, ("POST_SHADED_MAKER_BID", "HOLD_AT_RISKLESS_CEILING"))
        self.assertEqual(dec_ok.stale_feed_count, 1)
        self.assertIsNotNone(dec_ok.recommended_maker_bid)
        assert dec_ok.recommended_maker_bid is not None
        self.assertLessEqual(dec_ok.recommended_maker_bid, dec_ok.max_riskless_maker_bid + 1e-9)
        self.assertGreater(dec_ok.expected_maker_net_edge_bps, 50.0)

        # Sharp drop on fast lead venues below working bid -> MUST pull stale maker quote immediately!
        refs_toxic = [
            CrossVenueReferenceQuote(venue="kalshi", fair_yes_prob=0.41, quote_age_ms=40.0, top_depth_usd=500.0, sharpness_weight=1.4),
            CrossVenueReferenceQuote(venue="betfair", fair_yes_prob=0.415, quote_age_ms=60.0, top_depth_usd=800.0, sharpness_weight=1.5),
        ]
        dec_pull = compute_cross_venue_lead_lag_maker_shade(
            pm,
            refs_toxic,
            pm_side="YES",
            hedge_ask_price=0.49,
            current_working_bid=0.46,
            toxic_drop_pull_bps=40.0,
        )
        self.assertEqual(dec_pull.action, "PULL_STALE_QUOTE_TOXIC_LEAD")
        self.assertIsNone(dec_pull.recommended_maker_bid)
        self.assertGreater(dec_pull.estimated_adverse_selection_saved_bps, 40.0)

    def test_onchain_polygon_ctf_split_merge_and_negrisk_convert(self) -> None:
        pm = _make_pm_binary(slug="pm-ctf-loop", yes_ask=0.46, no_ask=0.52, yes_bid=0.63, no_bid=0.39)
        # 1. mergePositions vs 14h hold
        merge_eval = evaluate_ctf_merge_vs_hold_velocity(
            pm,
            shares=10.0,
            yes_cost_per_share=0.46,
            no_cost_per_share=0.52,
            hold_tte_hours=12.0,
            settlement_delay_hours=2.0,
            use_relayer_v2=True,
            collateral_token="pUSD",
        )
        self.assertEqual(merge_eval.onchain_gas_usd, 0.0)
        self.assertEqual(merge_eval.effective_lockup_hours, 0.005)
        self.assertAlmostEqual(merge_eval.velocity_multiplier, 2800.0, places=1)
        self.assertGreater(merge_eval.atomic_rodc_bps_per_hr, merge_eval.hold_rodc_bps_per_hr * 1000.0)

        # 2. splitPosition overround (yes_bid=0.63 + no_bid=0.39 = 1.02)
        split_over = evaluate_ctf_split_cross_venue_synth_arb(pm, None, shares=10.0, use_relayer_v2=True)
        self.assertGreater(split_over.net_edge_bps, 150.0)
        self.assertGreater(split_over.atomic_rodc_bps_per_hr, 10_000.0)

        # 3. Cross-venue synthetic split: PM no_ask=0.52 + ext yes_ask=0.58 => 1.10 (naive Taker misses!)
        #    BUT splitPosition + sell PM yes_bid=0.63 (kept NO = 0.37) + buy ext yes_ask=0.58 => 0.95 (+500 bps gross)!
        ext = _make_pm_binary(slug="ext-synth-match", yes_ask=0.58, no_ask=0.45, category="sports")
        ext.venue = "sx_bet"
        ext.fee_rate_bps = 100.0
        split_xv = evaluate_ctf_split_cross_venue_synth_arb(pm, ext, shares=10.0, split_sell_side="YES", use_relayer_v2=True)
        self.assertGreater(split_xv.net_edge_bps, 300.0)

        # 4. NegRisk convert D-007 quarantine at $49.12 vs unlocked at $525.0, plus closed-slate check
        nr_blocked = evaluate_negrisk_convert_capital_efficiency(
            n_total_brackets=4,
            m_no_legs_bought=3,
            sum_no_asks_per_share=2.22,
            sum_complement_yes_bids_per_share=0.28,
            reconciled_nav_usd=49.12,
            is_closed_convert_safe=True,
        )
        self.assertFalse(nr_blocked.d007_allowed_at_nav)

        nr_unlocked = evaluate_negrisk_convert_capital_efficiency(
            n_total_brackets=4,
            m_no_legs_bought=3,
            sum_no_asks_per_share=2.22,
            sum_complement_yes_bids_per_share=0.28,
            reconciled_nav_usd=525.0,
            is_closed_convert_safe=True,
        )
        self.assertTrue(nr_unlocked.d007_allowed_at_nav)
        self.assertGreater(nr_unlocked.net_edge_bps, 200.0)

        nr_unsafe = evaluate_negrisk_convert_capital_efficiency(
            n_total_brackets=4,
            m_no_legs_bought=3,
            sum_no_asks_per_share=2.22,
            sum_complement_yes_bids_per_share=0.28,
            reconciled_nav_usd=525.0,
            is_closed_convert_safe=False,
        )
        self.assertLess(nr_unsafe.net_edge_bps, 0.0)

    def test_l2_cad_basis_haircut_and_instant_merge_bug_fixes(self) -> None:
        now_ms = int(time.time() * 1000)
        cad_mkt = NormalizedBinaryMarket(
            venue="stx_ontario",
            market_id="stx-1",
            slug="stx-1",
            title="Celtics vs Knicks",
            category="sports",
            yes_asks=[OrderLevel(0.45, 50.0)],
            yes_bids=[OrderLevel(0.42, 50.0)],
            no_asks=[OrderLevel(0.55, 50.0)],
            no_bids=[OrderLevel(0.52, 50.0)],
            collateral_asset="CAD",
            min_shares=5.0,
            supports_split_merge=False,
            quote_ts_ms=now_ms,
            end_ts=int(time.time()) + 7200,
        )
        pm_mkt = _make_pm_binary(slug="pm-cad-match", yes_ask=0.45, no_ask=0.45, fee_bps=0.0)
        sim = Level2ExecutionSimulator()
        ev = sim.evaluate_basket(
            basket_id="cad_fix_test",
            basket_type="CROSS_VENUE_2LEG",
            legs=[LegSpec(market=cad_mkt, side="YES"), LegSpec(market=pm_mkt, side="NO")],
            target_notional_usd=20.0,
            now_ms=now_ms,
        )
        # Verify basis_haircut exact USD parity: CAD leg cost (gross_cad * 0.725 * frac * 20bps) + USDC.e leg cost (* 5bps)
        cad_leg_sim = ev.simulated_executable.leg_simulations[0]
        pm_leg_sim = ev.simulated_executable.leg_simulations[1]
        expected_basis = (
            (cad_leg_sim.gross_cost_usd * 0.725 * (ev.simulated_executable.hedged_shares / (cad_leg_sim.filled_shares * 0.710)))
            * (COLLATERAL_BASIS_HAIRCUT_BPS["CAD"] / 10_000.0)
            + (pm_leg_sim.gross_cost_usd * (ev.simulated_executable.hedged_shares / pm_leg_sim.filled_shares))
            * (COLLATERAL_BASIS_HAIRCUT_BPS["USDC.E"] / 10_000.0)
        )
        self.assertAlmostEqual(ev.simulated_executable.collateral_basis_haircut_usd, round(expected_basis, 6), places=5)

        # Verify supports_instant_merge reduces lockup_hours to 0.005h on single-venue Polygon mergeable basket
        ev_merge = sim.evaluate_basket(
            basket_id="poly_merge_instant",
            basket_type="COMPLETE_SET_2LEG",
            legs=[LegSpec(market=pm_mkt, side="YES"), LegSpec(market=pm_mkt, side="NO")],
            target_notional_usd=10.0,
            now_ms=now_ms,
            supports_instant_merge=True,
        )
        self.assertAlmostEqual(ev_merge.capital_efficiency.lockup_duration_hours, 0.005, places=4)

    def test_v7_restrictions_capital_tiers_benchmark_and_staged_proposal_dry_run(self) -> None:
        # Backward compatibility: R-26..R-32 unchanged; v7 extends with R-33..R-36
        base_r = assess_r26_to_r32_venue_restrictions()
        self.assertEqual(set(base_r.keys()), {"R-26", "R-27", "R-28", "R-29", "R-30", "R-31", "R-32"})
        ext_r = assess_v7_extended_venue_restrictions(nav_usd=49.12)
        self.assertTrue({"R-33", "R-34", "R-35", "R-36"}.issubset(set(ext_r.keys())))

        # Capital tier benchmark across $49.12 / $150.0 / $525.0
        bench = run_v7_cross_venue_benchmark((49.12, 150.0, 525.0))
        tiers = {t["nav_usd"]: t for t in bench["tiers"]}
        t49 = {m["mechanism_id"]: m for m in tiers[49.12]["mechanisms"]}
        t525 = {m["mechanism_id"]: m for m in tiers[525.0]["mechanisms"]}
        self.assertFalse(t49["POLY_NEGRISK_CONVERT_4LEG"]["d007_admitted"])
        self.assertTrue(t525["POLY_NEGRISK_CONVERT_4LEG"]["d007_admitted"])
        self.assertLess(t49["XV_POLY_VS_DERIVE_OPTIONS_GAS_TEST"]["net_executable_bps"], 0.0)
        self.assertGreater(t525["XV_POLY_VS_DERIVE_OPTIONS_GAS_TEST"]["net_executable_bps"], 0.0)
        self.assertGreater(t49["POLY_CTF_MERGE_BOX_C1_D1"]["rodc_bps_per_hr"], 10_000.0)

        # Tier allocation integration sanity check
        cand_fast = PortfolioCandidateSpec(
            candidate_id="poly_merge_1",
            opportunity_class=OpportunityClass.CLASS_A,
            family_code="D1",
            sleeve_name="C1_D1_MERGE",
            cluster_keys=("cluster:btc",),
            instrument_ids=("tok_y", "tok_n"),
            capital_per_share_usd=0.98,
            worst_case_net_payoff_per_share_usd=0.015,
            expected_net_payoff_per_share_usd=0.015,
            fees_and_conversion_per_share_usd=0.0,
            max_executable_shares=80.0,
            nominal_maturity_hours=12.0,
            settlement_or_merge_hours=0.005,
            can_instant_merge_or_recycle=True,
            is_same_condition_mergeable_box=True,
        )
        tier_alloc = evaluate_v7_capital_tier_allocation([cand_fast], mode=ExecutionMode.SHADOW)
        self.assertIn("$49.12", tier_alloc)
        self.assertIn("$263.94", tier_alloc)
        self.assertIn("$525.00", tier_alloc)

        bench_live = run_v7_cross_venue_benchmark()
        tiers_live = {t["nav_usd"]: t for t in bench_live["tiers"]}
        self.assertIn(263.86, tiers_live)
        self.assertAlmostEqual(tiers_live[263.86]["max_cluster_clip_usd_d007"], 39.58, places=2)
        self.assertLess(tiers_live[263.86]["infra_hurdle_bps_per_hr"], 1.35)

        # Staged protected-file proposal package dry-run verification
        from paa_staging.proposals.v7_riskless_maximization.apply_or_rollback_v7_package import (
            verify_dry_run,
        )

        dry = verify_dry_run(REPO_ROOT)
        self.assertTrue(dry["dry_run_passed"])
        self.assertTrue(dry["protected_files_untouched_in_repo"])
        self.assertGreaterEqual(len(dry["patches_verified"]), 2)
        for p in dry["patches_verified"]:
            self.assertTrue(p["rollback_sha256_matches"])
            self.assertTrue(p["ast_valid_after_apply"])

    def test_stage_g_forensics_fixes_elastic_l2_maker_only_ttl_and_probable_waf(self) -> None:
        import json

        now_s = int(time.time())
        now_ms = now_s * 1000

        # 1. Elastic L2 clip downsizing unlocks genuine 10-share arbs on thin Predict.fun books (>= min_sh=5),
        #    and PASSIVE_MAKER zero trade-through reports REJECTED_PASSIVE_NO_TRADE_THROUGH (not insufficient depth).
        pm_deep = _make_pm_binary(slug="pm-elastic", yes_ask=0.45, no_ask=0.55, yes_bid=0.44, no_bid=0.54)
        pf_thin = NormalizedBinaryMarket(
            venue="predict_fun",
            market_id="pf-thin-1",
            slug="pf-thin-1",
            title="BTC Above 100k",
            category="crypto",
            asset="BTC",
            horizon="1d",
            oracle_family="chainlink_60s_twap",
            end_ts=now_s + 7200,
            cancel_rule="50_50",
            fee_rate_bps=200.0,
            fee_enabled=True,
            min_shares=5.0,
            yes_asks=[OrderLevel(0.45, 50.0)],
            yes_bids=[OrderLevel(0.39, 50.0)],
            no_asks=[OrderLevel(0.42, 12.0)],
            no_bids=[OrderLevel(0.38, 12.0)],
            quote_ts_ms=now_ms,
            data_origin="LIVE_VERIFIED",
        )
        sim = Level2ExecutionSimulator()
        ev_elastic = sim.evaluate_basket(
            basket_id="elastic_pf_box",
            basket_type="CROSS_VENUE_2LEG",
            legs=[LegSpec(market=pm_deep, side="YES"), LegSpec(market=pf_thin, side="NO")],
            target_notional_usd=25.0,
            now_ms=now_ms,
        )
        self.assertTrue(ev_elastic.simulated_executable.executable)
        self.assertEqual(ev_elastic.simulated_executable.status, "EXECUTABLE_L2_VERIFIED")
        self.assertLessEqual(ev_elastic.simulated_executable.hedged_shares, 12.0)
        self.assertGreaterEqual(ev_elastic.simulated_executable.hedged_shares, 5.0)
        self.assertGreater(ev_elastic.simulated_executable.net_executable_edge_usd, 0.0)

        ev_passive_no_fill = sim.evaluate_basket(
            basket_id="mkr_no_tt",
            basket_type="CROSS_VENUE_2LEG",
            legs=[
                LegSpec(market=pm_deep, side="YES", execution_style="TAKER"),
                LegSpec(market=pf_thin, side="NO", execution_style="PASSIVE_MAKER", limit_price=0.40),
            ],
            target_notional_usd=25.0,
            now_ms=now_ms,
            observed_trade_through_shares=0.0,
        )
        self.assertFalse(ev_passive_no_fill.simulated_executable.executable)
        self.assertEqual(ev_passive_no_fill.simulated_executable.status, "REJECTED_PASSIVE_NO_TRADE_THROUGH")

        # 2. All Limitless taker-taker (including taker_delay_ms==0 non-intraday) blocked -> maker-only fallback,
        #    plus reverse Polymarket-as-maker candidate emitted against deep non-Limitless anchor.
        pm_wide = _make_pm_binary(slug="pm-non-updown", yes_ask=0.48, yes_bid=0.44, no_ask=0.55, no_bid=0.51)
        pm_wide.category = "macro"
        pm_wide.asset = ""
        pm_wide.oracle_family = "uma"
        pm_wide.rules_hash = "macro_same"
        pm_wide.cancel_rule = "50_50"
        pm_wide.end_ts = now_s + 14_400

        lim_non_intraday = NormalizedBinaryMarket(
            venue="limitless",
            market_id="lim-macro-1",
            slug="lim-macro-1",
            title="Macro Same Event",
            category="macro",
            rules_hash="macro_same",
            oracle_family="uma",
            end_ts=now_s + 14_400,
            cancel_rule="50_50",
            taker_delay_ms=0.0,
            fee_rate_bps=150.0,
            fee_enabled=True,
            yes_asks=[OrderLevel(0.49, 200.0)],
            yes_bids=[OrderLevel(0.42, 200.0)],
            no_asks=[OrderLevel(0.45, 200.0)],
            no_bids=[OrderLevel(0.40, 200.0)],
            quote_ts_ms=now_ms,
            data_origin="LIVE_VERIFIED",
        )
        eng = HonestCrossVenueShadowEngine(enable_durable_store=False)
        lim_cands = eng.scan_cross_venue_pairs([(pm_wide, lim_non_intraday)])
        self.assertGreaterEqual(eng.rule_gate_rejection_reasons.get("GATE_LIMITLESS_TAKER_DELAY_MAKER_ONLY", 0), 1)
        self.assertTrue(all(c.family == "XV_PASSIVE_MAKER_ANCHOR" for c in lim_cands))
        self.assertGreaterEqual(len(lim_cands), 1)

        sx_anchor = NormalizedBinaryMarket(
            venue="sx_bet",
            market_id="sx-wide-anchor",
            slug="sx-wide-anchor",
            title="Macro Same Event",
            category="macro",
            rules_hash="macro_same",
            oracle_family="uma",
            end_ts=now_s + 14_400,
            cancel_rule="50_50",
            fee_rate_bps=0.0,
            yes_asks=[OrderLevel(0.50, 400.0)],
            yes_bids=[OrderLevel(0.49, 400.0)],
            no_asks=[OrderLevel(0.51, 400.0)],
            no_bids=[OrderLevel(0.50, 400.0)],
            quote_ts_ms=now_ms,
            data_origin="LIVE_VERIFIED",
        )
        eng2 = HonestCrossVenueShadowEngine(enable_durable_store=False)
        rev_cands = eng2.scan_cross_venue_pairs([(pm_wide, sx_anchor)])
        self.assertTrue(any(c.candidate_key.startswith("MKR_POLY::") and c.venue_b == "polymarket" for c in rev_cands))

        # 3. PredictFun & Limitless cap WS freshness <= 30s (preventing 45s REJECTED_STALE_QUOTE)
        pf_conn = PredictFunConnector(env={"PREDICT_FUN_API_KEY": "test_key"}, enable_realtime_ws=False)
        pf_conn.ws_client = type("_FakeWs", (), {"is_connected": True})()
        pf_conn.ws_state.books_by_market_id["991"] = {"data": {"asks": [[0.45, 50.0]], "bids": [[0.42, 50.0]]}}
        pf_conn.ws_state.last_update_ms["991"] = now_ms - 40_000  # 40s old > 30s cap -> MUST refresh REST!
        pf_calls = []

        async def _mock_pf(url: str, headers, timeout_sec):
            pf_calls.append(url)
            if "/markets?" in url:
                return (
                    200,
                    json.dumps(
                        {
                            "data": [
                                {
                                    "id": 991,
                                    "title": "Test Market",
                                    "tradingStatus": "OPEN",
                                    "outcomes": [{"name": "Yes"}, {"name": "No"}],
                                }
                            ]
                        }
                    ),
                    {},
                    3.0,
                )
            if "/orderbook" in url:
                return (
                    200,
                    json.dumps({"data": {"asks": [[0.46, 80.0]], "bids": [[0.43, 80.0]], "updateTimestampMs": now_ms - 1000}}),
                    {},
                    4.0,
                )
            return (404, "{}", {}, 2.0)

        pf_mkts = asyncio.run(pf_conn.poll_markets(ResilientReadOnlyTransport(raw_requester=_mock_pf), now_ts=now_s))
        self.assertTrue(any("/orderbook" in u for u in pf_calls))
        self.assertEqual(len(pf_mkts), 1)
        self.assertLessEqual(now_ms - pf_mkts[0].quote_ts_ms, 5_000)

        # 4. ProbableMarketsConnector Cloudflare HTTP 403 -> clean WAF_BLOCKED cooldown (not AUTH_FAILED_PERMANENT)
        prob_conn = ProbableMarketsConnector()

        async def _mock_prob_403(url: str, headers, timeout_sec):
            return (403, "<html><title>Attention Required! | Cloudflare</title></html>", {"cf-ray": "abc"}, 5.0)

        prob_res = asyncio.run(prob_conn.poll_markets(ResilientReadOnlyTransport(raw_requester=_mock_prob_403), now_ts=now_s))
        self.assertEqual(prob_res, [])
        self.assertEqual(prob_conn.snapshot.health_state, "WAF_BLOCKED")
        self.assertNotEqual(prob_conn.snapshot.authorization_state, "AUTH_FAILED_PERMANENT")
        self.assertIn("WAF_GEOBLOCK_OR_CLOUDFLARE", prob_conn.snapshot.last_error)

    def test_verifier_10_regression_strict_bids_leadlag_halftick_and_maker_refetch(self) -> None:
        from src.polymarket_research.cross_venue_l2_and_baskets import LegSpec, Level2ExecutionSimulator

        now_s = int(time.time())
        now_ms = int(now_s * 1000)

        # Case 1 (`#10` #1 / D-005): Zero phantom bid/ask extrapolation when displayed L2 depth < shares
        pm_shallow = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="pm-shallow-split",
            slug="pm-shallow-split",
            title="Shallow Split",
            category="crypto",
            yes_bids=[OrderLevel(0.90, 1.0)],
            no_bids=[OrderLevel(0.20, 1.0)],
            min_shares=5.0,
            supports_split_merge=True,
            tick_size=0.01,
            quote_ts_ms=now_ms,
        )
        m1_fail = evaluate_ctf_split_cross_venue_synth_arb(pm_shallow, shares=100.0)
        self.assertEqual(m1_fail.net_edge_bps, -10_000.0)
        self.assertEqual(m1_fail.net_profit_usd, -100.0)
        self.assertIn("MISSING_OR_INSUFFICIENT_L2_BIDS", m1_fail.notes)

        ext_deep = NormalizedBinaryMarket(
            venue="sx_bet",
            market_id="sx-deep-1",
            slug="sx-deep-1",
            title="SX Deep",
            category="crypto",
            no_asks=[OrderLevel(0.30, 200.0)],
            min_shares=5.0,
            tick_size=0.01,
            quote_ts_ms=now_ms,
        )
        m2_pm_fail = evaluate_ctf_split_cross_venue_synth_arb(pm_shallow, ext_deep, shares=100.0, split_sell_side="YES")
        self.assertEqual(m2_pm_fail.net_edge_bps, -10_000.0)
        self.assertEqual(m2_pm_fail.net_profit_usd, -100.0)
        self.assertIn("INSUFFICIENT_L2_DEPTH_FOR_SPLIT_SYNTH", m2_pm_fail.notes)

        pm_deep = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="pm-deep-split",
            slug="pm-deep-split",
            title="Deep Split",
            category="crypto",
            yes_bids=[OrderLevel(0.68, 200.0)],
            min_shares=5.0,
            supports_split_merge=True,
            tick_size=0.01,
            quote_ts_ms=now_ms,
        )
        ext_shallow = NormalizedBinaryMarket(
            venue="sx_bet",
            market_id="sx-shallow-1",
            slug="sx-shallow-1",
            title="SX Shallow",
            category="crypto",
            no_asks=[OrderLevel(0.55, 2.0)],
            min_shares=5.0,
            tick_size=0.01,
            quote_ts_ms=now_ms,
        )
        m2_ext_fail = evaluate_ctf_split_cross_venue_synth_arb(pm_deep, ext_shallow, shares=100.0, split_sell_side="YES")
        self.assertEqual(m2_ext_fail.net_edge_bps, -10_000.0)
        self.assertEqual(m2_ext_fail.net_profit_usd, -100.0)
        self.assertIn("INSUFFICIENT_L2_DEPTH_FOR_SPLIT_SYNTH", m2_ext_fail.notes)

        # Case 2 (`#10` #2): Lead-lag toxic pull even when current_working_bid is None + never clamp up to pm_best_bid
        pm_ll = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="pm-ll-10",
            slug="pm-ll-10",
            title="LL Test",
            category="crypto",
            yes_bids=[OrderLevel(0.50, 100.0)],
            yes_asks=[OrderLevel(0.52, 100.0)],
            no_asks=[OrderLevel(0.45, 100.0)],
            tick_size=0.001,
            quote_ts_ms=now_ms,
        )
        dec_pull = compute_cross_venue_lead_lag_maker_shade(
            pm_ll,
            [CrossVenueReferenceQuote(venue="kalshi", fair_yes_prob=0.42, quote_age_ms=20.0, top_depth_usd=200.0)],
            pm_side="YES",
            hedge_ask_price=0.45,
            current_working_bid=None,
            toxic_drop_pull_bps=65.0,
        )
        self.assertEqual(dec_pull.action, "PULL_STALE_QUOTE_TOXIC_LEAD")
        self.assertIsNone(dec_pull.recommended_maker_bid)

        dec_no_clamp = compute_cross_venue_lead_lag_maker_shade(
            pm_ll,
            [CrossVenueReferenceQuote(venue="kalshi", fair_yes_prob=0.495, quote_age_ms=20.0, top_depth_usd=200.0)],
            pm_side="YES",
            hedge_ask_price=0.45,
            current_working_bid=None,
            toxic_drop_pull_bps=200.0,
            min_riskless_edge_bps=40.0,
        )
        self.assertIsNotNone(dec_no_clamp.recommended_maker_bid)
        assert dec_no_clamp.recommended_maker_bid is not None
        self.assertLessEqual(dec_no_clamp.recommended_maker_bid, 0.4935 + 1e-9)
        self.assertLess(dec_no_clamp.recommended_maker_bid, 0.50)

        # Case 3a (`#10` #3): XV_PASSIVE_MAKER_ANCHOR tick quantization (whole tick_size=0.01, never half-tick 0.495)
        with tempfile.TemporaryDirectory() as tmp_dir:
            end_s = now_s + 3600
            pm_anchor = NormalizedBinaryMarket(
                venue="polymarket",
                market_id="pm-mkr-10",
                slug="btc-above-90000-mkr10",
                condition_id="0xmkr10",
                title="Bitcoin above $90,000?",
                category="crypto",
                asset="BTC",
                horizon="1h",
                oracle_family="chainlink_60s_twap",
                strike_price=90000.0,
                strike_direction="ABOVE",
                end_ts=end_s,
                yes_asks=[OrderLevel(0.45, 500.0)],
                yes_bids=[OrderLevel(0.44, 500.0)],
                no_asks=[OrderLevel(0.56, 500.0)],
                no_bids=[OrderLevel(0.54, 500.0)],
                tick_size=0.01,
                min_shares=5.0,
                quote_ts_ms=now_ms,
                data_origin="LIVE_VERIFIED",
            )
            lim_std = NormalizedBinaryMarket(
                venue="limitless",
                market_id="lim-mkr-10",
                slug="lim-btc-above-90000-mkr10",
                external_slug=pm_anchor.slug,
                polymarket_condition_ids=("0xmkr10",),
                is_poly_arbitrage=True,
                title="Bitcoin above $90,000?",
                category="crypto",
                asset="BTC",
                horizon="1h",
                oracle_family="chainlink_60s_twap",
                strike_price=90000.0,
                strike_direction="ABOVE",
                end_ts=end_s,
                yes_bids=[OrderLevel(0.47, 100.0)],
                yes_asks=[OrderLevel(0.51, 100.0)],
                no_bids=[OrderLevel(0.49, 100.0)],
                no_asks=[OrderLevel(0.52, 100.0)],
                tick_size=0.01,
                min_shares=5.0,
                taker_delay_ms=0.0,
                quote_ts_ms=now_ms,
                data_origin="LIVE_VERIFIED",
            )
            lim_frac = NormalizedBinaryMarket(
                venue="limitless",
                market_id="lim-mkr-10f",
                slug="lim-btc-above-90000-mkr10f",
                external_slug=pm_anchor.slug,
                polymarket_condition_ids=("0xmkr10",),
                is_poly_arbitrage=True,
                title="Bitcoin above $90,000?",
                category="crypto",
                asset="BTC",
                horizon="1h",
                oracle_family="chainlink_60s_twap",
                strike_price=90000.0,
                strike_direction="ABOVE",
                end_ts=end_s,
                yes_bids=[OrderLevel(0.47, 100.0)],
                yes_asks=[OrderLevel(0.51, 100.0)],
                no_bids=[OrderLevel(0.485, 100.0)],
                no_asks=[OrderLevel(0.52, 100.0)],
                tick_size=0.01,
                min_shares=5.0,
                taker_delay_ms=0.0,
                quote_ts_ms=now_ms,
                data_origin="LIVE_VERIFIED",
            )
            eng = HonestCrossVenueShadowEngine(clip_notional_usd=10.0, data_dir=Path(tmp_dir), enable_durable_store=False)
            cands_std = eng.scan_cross_venue_pairs([(pm_anchor, lim_std)])
            mkr_std = [c for c in cands_std if c.family == "XV_PASSIVE_MAKER_ANCHOR"]
            self.assertEqual(len(mkr_std), 1)
            px_std = round(mkr_std[0].leg_b_entry_cost_usd / mkr_std[0].shares_leg_b, 6)
            self.assertAlmostEqual(px_std, 0.50, places=6)

            cands_frac = eng.scan_cross_venue_pairs([(pm_anchor, lim_frac)])
            mkr_frac = [c for c in cands_frac if c.family == "XV_PASSIVE_MAKER_ANCHOR"]
            self.assertEqual(len(mkr_frac), 1)
            px_frac = round(mkr_frac[0].leg_b_entry_cost_usd / mkr_frac[0].shares_leg_b, 6)
            self.assertAlmostEqual(px_frac, 0.49, places=6)
            self.assertNotAlmostEqual(px_frac, 0.495, places=4)

            sim = Level2ExecutionSimulator(bridge_drag_bps=eng.bridge_drag_bps)
            ev_b = sim.evaluate_basket(
                basket_id="check-tick-align",
                basket_type="CROSS_VENUE_2LEG",
                legs=[
                    LegSpec(market=pm_anchor, side="YES", execution_style="TAKER"),
                    LegSpec(market=lim_frac, side="NO", execution_style="PASSIVE_MAKER", limit_price=px_frac),
                ],
                target_notional_usd=10.0,
                post_delay_legs=[pm_anchor, lim_frac],
                observed_trade_through_shares=mkr_frac[0].shares_leg_b,
            )
            self.assertEqual(len(ev_b.simulated_executable.leg_simulations), 2)
            self.assertAlmostEqual(ev_b.simulated_executable.leg_simulations[1].vwap_price, 0.49, places=6)

            # Case 3b (`#10` #3): LiveCrossVenueShadowCollector.run_single_cycle refetches XV_PASSIVE_MAKER_ANCHOR
            async def _noop_req(url: str, headers, timeout_sec):
                return (200, "{}", {}, 1.0)

            eng_live = HonestCrossVenueShadowEngine(clip_notional_usd=10.0, data_dir=Path(tmp_dir), enable_durable_store=False)
            collector = LiveCrossVenueShadowCollector(
                eng_live,
                authorized_venues=["polymarket", "limitless"],
                env={"DOMINUS_NETWORK_MODE": "live_public"},
                transport=ResilientReadOnlyTransport(raw_requester=_noop_req),
            )
            poll_counts = {"polymarket": 0, "limitless": 0}

            async def _fake_poly_poll(tr, *, hint_markets=()):
                poll_counts["polymarket"] += 1
                return [pm_anchor]

            async def _fake_lim_poll(tr, *, hint_markets=()):
                poll_counts["limitless"] += 1
                return [lim_std]

            collector.connectors["polymarket"].poll_markets = _fake_poly_poll
            collector.connectors["limitless"].poll_markets = _fake_lim_poll
            try:
                cyc = asyncio.run(collector.run_single_cycle())
            finally:
                asyncio.run(collector.aclose())
            self.assertGreaterEqual(cyc["cross_candidates"], 1)
            self.assertGreaterEqual(len(cyc["three_tier_evaluations"]), 1)
            self.assertTrue(cyc["three_tier_evaluations"][0]["basket_id"].startswith("MKR::"))
            self.assertEqual(poll_counts["polymarket"], 2)
            self.assertEqual(poll_counts["limitless"], 2)

    def test_boost_sqlite_3d_l2_12h_pruning_and_compactor_cross_venue_rotated(self) -> None:
        import contextlib
        import gzip
        import sqlite3
        from scripts.polymarket_telemetry_compactor import is_protected_path, run_compaction_sweep
        from src.polymarket_research.cross_venue_l2_and_baskets import LegSpec, Level2ExecutionSimulator
        from src.polymarket_research.cross_venue_telemetry_and_watchdog import ShadowTelemetryStore

        # 1. Default SQLite pruning (`3d` snapshot/reject + `12h` l2_json) preserves catalog, signals, pairs, and 15d API events
        now = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmp_db:
            store = ShadowTelemetryStore(Path(tmp_db))
            try:
                def _snap_mkt(mid: str, age_sec: float, ya_px: float) -> NormalizedBinaryMarket:
                    return NormalizedBinaryMarket(
                        venue="polymarket",
                        market_id=mid,
                        slug=f"slug-{mid}",
                        title=f"Market {mid}",
                        category="crypto",
                        yes_asks=[OrderLevel(ya_px, 120.0), OrderLevel(min(0.99, ya_px + 0.02), 80.0)],
                        yes_bids=[OrderLevel(max(0.01, ya_px - 0.02), 120.0)],
                        no_asks=[OrderLevel(max(0.01, round(1.0 - ya_px - 0.01, 2)), 120.0)],
                        no_bids=[OrderLevel(max(0.01, round(1.0 - ya_px - 0.03, 2)), 120.0)],
                        quote_ts_ms=int((now - age_sec) * 1000),
                        data_origin="LIVE_VERIFIED",
                    )

                m_10d = _snap_mkt("m10d", 10 * 86_400, 0.45)
                m_4d = _snap_mkt("m4d", 4 * 86_400, 0.46)
                m_20h = _snap_mkt("m20h", 20 * 3_600, 0.47)
                m_1h = _snap_mkt("m1h", 3_600, 0.48)
                store.ingest_markets([m_10d], now_unix=now - 10 * 86_400)
                store.ingest_markets([m_4d], now_unix=now - 4 * 86_400)
                store.ingest_markets([m_20h], now_unix=now - 20 * 3_600)
                store.ingest_markets([m_1h], now_unix=now - 3_600)

                store.record_pairing(m_10d, m_4d, rule_passed=True, now_unix=now - 10 * 86_400)
                ev_sig = Level2ExecutionSimulator().evaluate_basket(
                    basket_id="sig_preserve_10d",
                    basket_type="COMPLETE_SET_2LEG",
                    legs=[LegSpec(m_10d, "YES"), LegSpec(m_10d, "NO")],
                    target_notional_usd=10.0,
                    now_ms=int((now - 10 * 86_400) * 1000),
                )
                store.record_signal(ev_sig, data_origin="LIVE_VERIFIED", signal_uid="sig_10d", now_unix=now - 10 * 86_400)
                store.record_rejection(
                    candidate_key="rej_4d",
                    stage="L2_SIMULATOR",
                    reason="REJECTED_INSUFFICIENT_L2_DEPTH",
                    venues=["polymarket", "limitless"],
                    gross_edge_bps=40.0,
                    data_origin="LIVE_VERIFIED",
                    reject_uid="rej_4d_uid",
                    now_unix=now - 4 * 86_400,
                )
                store.record_rejection(
                    candidate_key="rej_1h",
                    stage="L2_SIMULATOR",
                    reason="REJECTED_INSUFFICIENT_L2_DEPTH",
                    venues=["polymarket", "limitless"],
                    gross_edge_bps=40.0,
                    data_origin="LIVE_VERIFIED",
                    reject_uid="rej_1h_uid",
                    now_unix=now - 3_600,
                )
                store.record_api_event(
                    venue="polymarket",
                    event_type="POLL_FAULT",
                    fault_class="TRANSIENT",
                    downtime_sec=2.0,
                    detail="old_10d_transient",
                    now_unix=now - 10 * 86_400,
                )

                # Call with defaults (3d snapshot/reject retention, 12h l2_json strip, 15d api events)
                deleted = store.prune_expired_telemetry(now_unix=now)
                self.assertEqual(deleted, 3)  # m10d, m4d snapshots + rej_4d rejection

                with contextlib.closing(sqlite3.connect(store.db_path)) as con:
                    snap_rows = {
                        r[0]: r[1]
                        for r in con.execute("SELECT market_id, l2_json FROM orderbook_snapshots").fetchall()
                    }
                    self.assertEqual(set(snap_rows.keys()), {"m20h", "m1h"})
                    self.assertEqual(snap_rows["m20h"], "{}")
                    self.assertNotEqual(snap_rows["m1h"], "{}")

                    rej_uids = [r[0] for r in con.execute("SELECT reject_uid FROM rejected_opportunities").fetchall()]
                    self.assertEqual(rej_uids, ["rej_1h_uid"])

                    self.assertEqual(con.execute("SELECT COUNT(*) FROM arbitrage_signals").fetchone()[0], 1)
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM market_catalog").fetchone()[0], 4)
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM pairing_candidates").fetchone()[0], 1)
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM api_connection_events").fetchone()[0], 1)

                self.assertTrue(store.compact_database_offline(min_freelist_mb=0.0))
                with contextlib.closing(sqlite3.connect(store.db_path)) as con:
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM arbitrage_signals").fetchone()[0], 1)
                    self.assertEqual(con.execute("PRAGMA freelist_count;").fetchone()[0], 0)
            finally:
                store.close()

        # 2. Compactor protection + data/cross_venue_shadow/ + rotated .1 compaction sweep
        with tempfile.TemporaryDirectory() as tmp_comp:
            root = Path(tmp_comp)
            pm_dir = root / "data" / "polymarket"
            a124_dir = root / "data" / "alpha124"
            xv_dir = root / "data" / "cross_venue_shadow"
            for d in (pm_dir, a124_dir, xv_dir):
                d.mkdir(parents=True, exist_ok=True)

            # Protected ledgers remain blocked (including rotated ledger backups)
            self.assertTrue(is_protected_path(a124_dir / "alpha124_shadow_ledger.jsonl"))
            self.assertTrue(is_protected_path(a124_dir / "alpha124_shadow_ledger.jsonl.1"))
            self.assertTrue(is_protected_path(pm_dir / "live_orders.jsonl"))
            self.assertTrue(is_protected_path(pm_dir / "d1_live_box_candidates.jsonl"))
            self.assertTrue(is_protected_path(pm_dir / "finalized_market_resolutions.jsonl"))

            # Cross-venue telemetry & rotated .1 telemetry/candidate logs are eligible
            self.assertFalse(is_protected_path(xv_dir / "cross_venue_funnel.jsonl"))
            self.assertFalse(is_protected_path(xv_dir / "cross_venue_funnel.jsonl.1"))
            self.assertFalse(is_protected_path(xv_dir / "shadow_collector.log"))
            self.assertFalse(is_protected_path(pm_dir / "opportunity_funnel.jsonl"))
            self.assertFalse(is_protected_path(pm_dir / "opportunity_funnel.jsonl.1"))
            self.assertFalse(is_protected_path(pm_dir / "d1_live_box_candidates.jsonl.1"))

            def _write_sized(p: Path, mb: float, line_prefix: str) -> bytes:
                chunk = (f'{{"event":"{line_prefix}","payload":"' + ("x" * 200) + '"}\n').encode("utf-8")
                reps = int((mb * 1024 * 1024) // len(chunk)) + 1
                raw = chunk * reps
                p.write_bytes(raw)
                return raw

            raw_a124_ldg = _write_sized(a124_dir / "alpha124_shadow_ledger.jsonl", 9.0, "a124_ldg")
            raw_d1_act = _write_sized(pm_dir / "d1_live_box_candidates.jsonl", 5.0, "d1_active")
            _write_sized(xv_dir / "cross_venue_funnel.jsonl", 8.5, "xv_fun")
            _write_sized(xv_dir / "cross_venue_funnel.jsonl.1", 4.5, "xv_fun_rot")
            _write_sized(xv_dir / "shadow_collector.log", 8.5, "xv_log")
            _write_sized(pm_dir / "opportunity_funnel.jsonl.1", 4.5, "opp_rot")
            _write_sized(pm_dir / "d1_live_box_candidates.jsonl.1", 4.5, "d1_rot")

            sweep = run_compaction_sweep(root_dir=root, dry_run=False)
            self.assertEqual(sweep["compacted_files"], 5)
            compacted_names = {entry["file"] for entry in sweep["files"]}
            self.assertEqual(
                compacted_names,
                {
                    "cross_venue_funnel.jsonl",
                    "cross_venue_funnel.jsonl.1",
                    "shadow_collector.log",
                    "opportunity_funnel.jsonl.1",
                    "d1_live_box_candidates.jsonl.1",
                },
            )
            # Protected active ledgers untouched byte-for-byte
            self.assertEqual((a124_dir / "alpha124_shadow_ledger.jsonl").read_bytes(), raw_a124_ldg)
            self.assertEqual((pm_dir / "d1_live_box_candidates.jsonl").read_bytes(), raw_d1_act)

            # Archives written cleanly into data/cross_venue_shadow/archive & data/polymarket/archive as valid .gz
            xv_gzs = sorted((xv_dir / "archive").glob("*.gz"))
            pm_gzs = sorted((pm_dir / "archive").glob("*.gz"))
            self.assertEqual(len(xv_gzs), 3)
            self.assertEqual(len(pm_gzs), 2)
            self.assertTrue(any("cross_venue_funnel.rot1__" in p.name and p.name.endswith(".jsonl.gz") for p in xv_gzs))
            with gzip.open(pm_gzs[0], "rt", encoding="utf-8") as gf:
                first_line = gf.readline()
                self.assertIn('"event":', first_line)
            self.assertLess((xv_dir / "cross_venue_funnel.jsonl.1").stat().st_size, 1024 * 1024)
            self.assertLess((pm_dir / "d1_live_box_candidates.jsonl.1").stat().st_size, 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
