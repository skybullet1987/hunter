from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from src.ontario_viability.on_event_and_sports_engine import (
    EventMarketBook,
    OntarioEventAndSportsEngine,
    OntarioTelemetryStore,
    PriceLevel,
    STX_COMMISSION_RATE,
    STX_TAKER_FEE_FACTOR,
    solve_kalshi_box2_bundle,
    stx_parabolic_taker_fee,
    verify_kalshi_bracket_threshold_box,
)
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon, BANKROLL_TICKETS
from src.polymarket_research.cross_venue_connectors import KalshiPublicConnector
from src.polymarket_research.cross_venue_l2_and_baskets import (
    Level2ExecutionSimulator,
    MultiVenueArbitrageAnalyzer,
)
from src.polymarket_research.cross_venue_riskless_shadow import (
    CrossVenueRuleVerifier,
    HonestCrossVenueShadowEngine,
    NormalizedBinaryMarket,
    OrderLevel,
    compute_venue_taker_fee_usd,
    detect_sx_intra_fixture_riskless_boxes,
    parse_limitless_market,
    parse_predict_fun_market,
    parse_sx_bet_summary_fixture,
    stx_ontario_taker_fee_usd,
    stx_ontario_win_commission_usd,
    sx_bet_taker_fee_usd,
)
from src.polymarket_research.detectors_complete_set_and_negrisk import (
    extract_market_fee_params,
)
from src.polymarket_research.detectors_logical_and_specialized import (
    CanonicalBinaryMarket,
    build_instrument_order_books,
    detect_all_novel_polymarket_2leg_polytopes,
    detect_cancel_asym_boxes_for_markets,
    detect_esports_bo5_polytopes_for_markets,
    detect_family_g_sports_structures,
    detect_soccer_corner_polytopes_for_markets,
    detect_ufc_polytopes_for_markets,
    extract_fee_bps_and_exponent,
    normalize_universe_to_canonical_markets,
)
from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.full_throttle_pipeline import _extract_market_fee_spec
from src.polymarket_research.macro_counting_ctf_engine import evaluate_locked_market_reward_carry
from src.polymarket_research.market_proposition_graph import ResolutionSpec
from src.polymarket_research.riskless_frontier_v4_engine import scan_soc_corner_dominance_pairs


def _gamma_mkt(
    mid: str,
    cid: str,
    question: str,
    y_tok: str,
    n_tok: str,
    *,
    outcomes: list[str] | None = None,
    group_item_title: str = "",
    description: str = "",
    sports_market_type: str = "",
    line: float | None = None,
    fallback_resolution_type: str = "",
    neg_risk: bool = False,
    tags: list[str] | None = None,
) -> dict:
    return {
        "id": mid,
        "conditionId": cid,
        "question": question,
        "groupItemTitle": group_item_title,
        "description": description or "Official league box score after full regulation.",
        "resolutionSource": "official-league",
        "clobTokenIds": json.dumps([y_tok, n_tok]),
        "outcomes": json.dumps(outcomes or ["Yes", "No"]),
        "sportsMarketType": sports_market_type,
        "line": line,
        "fallbackResolutionType": fallback_resolution_type,
        "negRisk": neg_risk,
        "feesEnabled": False,
        "feeType": "zero_fees",
        "enableOrderBook": True,
        "acceptingOrders": True,
        "closed": False,
        "archived": False,
        "active": True,
        "endDate": "2026-12-01T23:00:00Z",
        "tags": tags or [],
    }


def _ask_book(price: float, size: float = 200.0, bid: float | None = None) -> dict:
    return {
        "asks": [{"price": str(price), "size": str(size)}],
        "bids": [{"price": str(round(bid if bid is not None else max(0.01, price - 0.02), 3)), "size": str(size)}],
        "book_timestamp_sec": 1_800_000_000.0,
    }


class TestPillarAFeeAndSafetyCalibration(unittest.TestCase):
    """Pillar A: Unified Gamma fee calibration, fallbackResolutionType parity, 1H=>FG veto, and >90c two-sided LP carry."""

    def test_unified_fee_schedule_calibration_across_all_4_modules(self) -> None:
        nfl_stripped = {
            "feesEnabled": True,
            "feeType": "sports_fees_nfl_cfb_oct26",
            "takerBaseFee": 1000,
        }
        spec_nfl = FeeScheduleSpec.from_market(nfl_stripped)
        self.assertTrue(spec_nfl.fees_enabled)
        self.assertAlmostEqual(spec_nfl.rate, 0.03, places=6)
        self.assertAlmostEqual(spec_nfl.exponent, 1.0, places=6)
        self.assertAlmostEqual(spec_nfl.rebate_rate, 0.15, places=6)
        self.assertEqual(extract_market_fee_params(nfl_stripped), (0.03, 300.0, 1.0))
        self.assertEqual(extract_fee_bps_and_exponent(nfl_stripped), (300.0, 1.0))
        self.assertEqual(_extract_market_fee_spec(nfl_stripped), (300.0, 1.0))

        sched_json = {
            "feesEnabled": True,
            "feeType": "custom_v2",
            "feeSchedule": json.dumps({"rate": 0.07, "exponent": 1.5, "takerOnly": True, "rebateRate": 0.25}),
            "takerBaseFee": 1000,
        }
        spec_sched = FeeScheduleSpec.from_market(sched_json)
        self.assertAlmostEqual(spec_sched.rate, 0.07, places=6)
        self.assertAlmostEqual(spec_sched.exponent, 1.5, places=6)
        self.assertEqual(extract_market_fee_params(sched_json), (0.07, 700.0, 1.5))
        bps_s, exp_s = extract_fee_bps_and_exponent(sched_json)
        self.assertAlmostEqual(bps_s, 700.0, places=6)
        self.assertEqual(exp_s, 1.5)
        self.assertEqual(_extract_market_fee_spec(sched_json), (700.0, 1.5))

        crypto_15m = {"feesEnabled": True, "feeType": "crypto_15_min"}
        spec_c = FeeScheduleSpec.from_market(crypto_15m)
        self.assertAlmostEqual(spec_c.rate, 0.25, places=6)
        self.assertAlmostEqual(spec_c.exponent, 2.0, places=6)
        self.assertEqual(extract_market_fee_params(crypto_15m), (0.25, 2500.0, 2.0))
        self.assertEqual(extract_fee_bps_and_exponent(crypto_15m), (2500.0, 2.0))
        self.assertEqual(_extract_market_fee_spec(crypto_15m), (2500.0, 2.0))

        zero_mkt = {"feesEnabled": False, "feeType": "zero_fees", "takerBaseFee": 1000}
        spec_z = FeeScheduleSpec.from_market(zero_mkt)
        self.assertFalse(spec_z.fees_enabled)
        self.assertEqual(spec_z.rate, 0.0)
        self.assertEqual(extract_market_fee_params(zero_mkt), (0.0, 0.0, 1.0))
        self.assertEqual(extract_fee_bps_and_exponent(zero_mkt), (0.0, 1.0))
        self.assertEqual(_extract_market_fee_spec(zero_mkt), (0.0, 1.0))

    def test_cross_module_fee_schedule_and_rebate_parity_all_18_fee_types(self) -> None:
        from src.polymarket_research import (
            cross_venue_riskless_shadow as cvr,
            detectors_complete_set_and_negrisk as dcs,
            detectors_logical_and_specialized as dls,
            market_math_and_ticks as mmt,
            tradfi_sports_zero_fee_engine as tsf,
        )

        expected = {
            "zero_fees": (0.0, 1.0, 0.0),
            "crypto_btc_5m_15m_fees": (500.0, 1.0, 0.20),
            "crypto_fees": (100.0, 1.0, 0.20),
            "crypto_fees_v2": (100.0, 1.0, 0.20),
            "crypto_15_min": (2500.0, 2.0, 0.20),
            "sports_fees": (200.0, 1.0, 0.15),
            "sports_fees_v2": (300.0, 1.0, 0.25),
            "sports_fees_nfl_cfb_oct26": (300.0, 1.0, 0.15),
            "sports_fees_v3": (500.0, 1.0, 0.15),
            "politics_elections_fees": (500.0, 1.0, 0.25),
            "politics_fees": (100.0, 1.0, 0.25),
            "finance_prices_fees": (500.0, 1.0, 0.25),
            "tech_fees": (500.0, 1.0, 0.25),
            "mentions_fees": (100.0, 1.0, 0.25),
            "culture_fees": (100.0, 1.0, 0.25),
            "economics_fees": (100.0, 1.0, 0.25),
            "general_fees": (500.0, 1.0, 0.25),
            "weather_fees": (100.0, 1.0, 0.25),
            "weather_fees_v2": (100.0, 1.0, 0.25),
        }
        self.assertNotIn("zero_fees", mmt.CANONICAL_FEE_SCHEDULES_BPS)
        self.assertEqual(set(mmt.CANONICAL_FEE_SCHEDULES_BPS.keys()), set(expected.keys()) - {"zero_fees"})

        for ft, (exp_bps, exp_exp, exp_reb) in expected.items():
            mkt = {
                "id": f"m_{ft}",
                "slug": f"slug-{ft}",
                "question": f"Will {ft} resolve Yes?",
                "clobTokenIds": json.dumps([f"y_{ft}", f"n_{ft}"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "feesEnabled": ft != "zero_fees",
                "feeType": ft,
                "active": True,
                "closed": False,
            }
            if ft != "zero_fees":
                self.assertEqual(mmt.CANONICAL_FEE_SCHEDULES_BPS[ft], (exp_bps, exp_exp), ft)
            self.assertEqual(mmt.CANONICAL_REBATE_RATES[ft], exp_reb, ft)
            self.assertAlmostEqual(mmt.canonical_rebate_rate_for_fee_type(ft), exp_reb, places=6, msg=ft)

            self.assertEqual(_extract_market_fee_spec(mkt), (exp_bps, exp_exp), f"ftp {ft}")

            dmp_spec = FeeScheduleSpec.from_market(mkt)
            self.assertAlmostEqual(dmp_spec.rate * 10_000.0, exp_bps, places=6, msg=f"dmp rate {ft}")
            self.assertAlmostEqual(dmp_spec.exponent, exp_exp, places=6, msg=f"dmp exp {ft}")
            self.assertAlmostEqual(dmp_spec.rebate_rate, exp_reb, places=6, msg=f"dmp reb {ft}")

            dcs_r, dcs_bps, dcs_exp = dcs.extract_market_fee_params(mkt)
            self.assertAlmostEqual(dcs_r * 10_000.0, exp_bps, places=6, msg=f"dcs rate {ft}")
            self.assertAlmostEqual(dcs_bps, exp_bps, places=6, msg=f"dcs bps {ft}")
            self.assertAlmostEqual(dcs_exp, exp_exp, places=6, msg=f"dcs exp {ft}")

            dls_bps, dls_exp = dls.extract_fee_bps_and_exponent(mkt)
            self.assertAlmostEqual(dls_bps, exp_bps, places=6, msg=f"dls bps {ft}")
            self.assertAlmostEqual(dls_exp, exp_exp, places=6, msg=f"dls exp {ft}")

            tsf_r, tsf_exp = tsf._extract_market_fee_rate(mkt)
            self.assertAlmostEqual(tsf_r * 10_000.0, exp_bps, places=6, msg=f"tsf rate {ft}")
            self.assertAlmostEqual(tsf_exp, exp_exp, places=6, msg=f"tsf exp {ft}")

            cvr_mkt = cvr.parse_polymarket_gamma_market(mkt, yes_book=_ask_book(0.55), no_book=_ask_book(0.46))
            self.assertIsNotNone(cvr_mkt, ft)
            assert cvr_mkt is not None
            self.assertAlmostEqual(cvr_mkt.fee_rate_bps, exp_bps, places=6, msg=f"cvr bps {ft}")
            self.assertAlmostEqual(cvr_mkt.fee_exponent, exp_exp, places=6, msg=f"cvr exp {ft}")

    def test_resolution_spec_fallback_resolution_type_parity(self) -> None:
        base_kw = dict(
            authority="UMA_OPTIMISTIC_ORACLE",
            oracle_source_id="official-league",
            cutoff_ts=1_800_000_000,
            timezone_name="UTC",
            settlement_basis="REGULATION_90M",
            cancel_void_rule="50_50",
            rules_hash="abc123",
        )
        r_eq = ResolutionSpec(**base_kw, fallback_resolution_type="equal_split")
        r_none = ResolutionSpec(**base_kw, fallback_resolution_type="none")
        r_unset = ResolutionSpec(**base_kw, fallback_resolution_type="")

        ok_same, iss_same = r_eq.check_compatibility(ResolutionSpec(**base_kw, fallback_resolution_type="equal_split"))
        self.assertTrue(ok_same)
        self.assertEqual(iss_same, ())

        ok_mis, iss_mis = r_eq.check_compatibility(r_none)
        self.assertFalse(ok_mis)
        self.assertTrue(any(x.startswith("FALLBACK_RESOLUTION_TYPE_MISMATCH") for x in iss_mis))

        ok_unset, iss_unset = r_none.check_compatibility(r_unset)
        self.assertFalse(ok_unset)
        self.assertTrue(any(x.startswith("FALLBACK_RESOLUTION_TYPE_MISMATCH") for x in iss_unset))

    def test_1h_to_fg_incomplete_half_veto_blocks_double_zero_goals(self) -> None:
        ev = {
            "id": "ev_soc_1h",
            "slug": "epl-ars-che-2026-11-20",
            "title": "Arsenal vs. Chelsea",
            "tags": ["soccer"],
            "markets": [
                _gamma_mkt(
                    "m_1h_o05", "0x1h", "Arsenal vs. Chelsea: 1st Half Over/Under 0.5",
                    "t_1h_ov", "t_1h_un", outcomes=["Over", "Under"], sports_market_type="first_half_totals",
                    line=0.5,
                    description="If match is abandoned before an incomplete first half finishes, resolves 50-50.",
                ),
                _gamma_mkt(
                    "m_fg_o05", "0xfg", "Arsenal vs. Chelsea: Over/Under 0.5",
                    "t_fg_ov", "t_fg_un", outcomes=["Over", "Under"], sports_market_type="totals",
                    line=0.5,
                    description="90m plus stoppage time.",
                ),
            ],
        }
        canon = normalize_universe_to_canonical_markets([ev])
        books = build_instrument_order_books(canon, {
            "t_1h_ov": _ask_book(0.55), "t_1h_un": _ask_book(0.45),
            "t_fg_ov": _ask_book(0.50), "t_fg_un": _ask_book(0.50),
        })
        opps, _rejs = detect_family_g_sports_structures(canon, books)
        goal_1h_fg = [o for o in opps if "m_1h_o05" in o.market_ids and "m_fg_o05" in o.market_ids]
        for o in goal_1h_fg:
            self.assertNotEqual(o.edge_proof_status, "VERIFIED_MATHEMATICAL")
            self.assertTrue(any("1H_TO_FG" in r or "INCOMPLETE" in r or "MISMATCH" in r for r in o.divergence_or_rejection_reasons) or not o.proof.is_mathematically_proven_arb)

    def test_locked_reward_carry_two_sided_above_90c_and_sweep_floor(self) -> None:
        # Legacy positional compat preserved
        legacy_ok = evaluate_locked_market_reward_carry(0.999, 0.985, 0.994, 50.0, 3.0)
        self.assertTrue(legacy_ok["eligible"])
        self.assertTrue(legacy_ok["two_sided_required"])
        self.assertIn("inventory_ask", legacy_ok)

        # Above mid 0.90, insufficient held inventory is blocked
        no_inv = evaluate_locked_market_reward_carry(
            0.999, 0.985, 0.994, 50.0, 3.0, held_inventory_shares=10.0, daily_reward_pool_usd=50.0, estimated_pool_share=0.10
        )
        self.assertFalse(no_inv["eligible"])
        self.assertEqual(no_inv["reason"], "TWO_SIDED_REQUIRED_ABOVE_90C_INSUFFICIENT_INVENTORY")

        # Below $1.00/day estimated sweep floor is blocked
        low_pool = evaluate_locked_market_reward_carry(
            0.999, 0.985, 0.994, 50.0, 3.0, held_inventory_shares=80.0, daily_reward_pool_usd=10.0, estimated_pool_share=0.05
        )
        self.assertFalse(low_pool["eligible"])
        self.assertEqual(low_pool["reason"], "BELOW_DAILY_SWEEP_FLOOR_1USD")

        # Both satisfied -> eligible
        full_ok = evaluate_locked_market_reward_carry(
            0.999, 0.985, 0.994, 50.0, 3.0, held_inventory_shares=80.0, daily_reward_pool_usd=50.0, estimated_pool_share=0.05
        )
        self.assertTrue(full_ok["eligible"])
        self.assertGreaterEqual(full_ok["est_daily_reward_usd"], 1.0)
        self.assertGreater(full_ok["inventory_ask"], full_ok["resting_bid"])


class TestPillarBNovelPolymarketPolytopes(unittest.TestCase):
    """Pillar B: UFC_POLYTOPE, ESP_BO5_POLYTOPE, CANCEL_ASYM_BOX, SOC_CORNERS, and Alpha124 daemon wiring."""

    def test_ufc_polytope_all_4_patterns_verified_math(self) -> None:
        ev = {
            "id": "ev_ufc",
            "slug": "ufc-main-alex-pereira-vs-magomed-ankalaev",
            "title": "UFC 320: Alex Pereira vs. Magomed Ankalaev (5-Round Main Event)",
            "tags": ["ufc", "mma"],
            "markets": [
                _gamma_mkt("u_win", "0xuw", "Alex Pereira vs. Magomed Ankalaev: Alex Pereira Win", "uw_y", "uw_n"),
                _gamma_mkt("u_ko", "0xuk", "Will Alex Pereira win by KO/TKO or Submission?", "uko_y", "uko_n"),
                _gamma_mkt("u_fgd", "0xuf", "Will Alex Pereira vs. Magomed Ankalaev fight go the distance?", "ufgd_y", "ufgd_n"),
                _gamma_mkt("u_ou25", "0xuo", "Alex Pereira vs. Magomed Ankalaev: Total Rounds Over/Under 2.5", "uov_y", "uun_n", outcomes=["Over", "Under"], line=2.5, sports_market_type="totals"),
                _gamma_mkt("u_r2", "0xur2", "Will Alex Pereira vs. Magomed Ankalaev end in Round 2?", "ur2_y", "ur2_n"),
            ],
        }
        canon = normalize_universe_to_canonical_markets([ev])
        raw_books = {
            "uw_y": _ask_book(0.45), "uw_n": _ask_book(0.55),
            "uko_y": _ask_book(0.60), "uko_n": _ask_book(0.48),
            "ufgd_y": _ask_book(0.40), "ufgd_n": _ask_book(0.48),
            "uov_y": _ask_book(0.45), "uun_n": _ask_book(0.47),
            "ur2_y": _ask_book(0.55), "ur2_n": _ask_book(0.48),
        }
        books = build_instrument_order_books(canon, raw_books)
        opps = detect_ufc_polytopes_for_markets(canon, books)
        verified_subtypes = {o.sub_type for o in opps if o.edge_proof_status == "VERIFIED_MATHEMATICAL" and o.proof.is_mathematically_proven_arb}
        self.assertEqual(
            verified_subtypes,
            {
                "UFC_METHOD_IMPLIES_FIGHTER_WIN",
                "UFC_KO_SUB_DISJOINT_FGD",
                "UFC_FGD_IMPLIES_OVER_ROUNDS",
                "UFC_ROUND_IMPLIES_UNDER_TOTAL",
            },
        )
        for o in opps:
            if o.sub_type in verified_subtypes:
                self.assertEqual(len(o.structure.legs), 2)
                self.assertGreater(o.proof.min_state_net_payoff_usd, 0.0)

    def test_esports_bo5_polytope_2leg_only_and_bo3_veto(self) -> None:
        ev_bo5 = {
            "id": "ev_bo5",
            "slug": "lol-t1-vs-geng-bo5",
            "title": "LoL: T1 vs. GenG (BO5)",
            "tags": ["esports", "lol"],
            "markets": [
                _gamma_mkt("e_sw", "0xesw", "LoL T1 vs. GenG (BO5): Map Handicap T1 -2.5", "esw_t1", "esw_gg", outcomes=["T1", "GenG"], line=-2.5, sports_market_type="spreads"),
                _gamma_mkt("e_u35", "0xeu", "LoL T1 vs. GenG (BO5): Total Maps Over/Under 3.5", "eov35", "eun35", outcomes=["Over", "Under"], line=3.5, sports_market_type="totals"),
            ],
        }
        ev_bo3 = {
            "id": "ev_bo3",
            "slug": "cs2-faze-vs-navi-bo3",
            "title": "CS2: FaZe vs. NaVi (BO3)",
            "tags": ["esports"],
            "markets": [
                _gamma_mkt("b3_sw", "0xb3sw", "CS2 FaZe vs. NaVi (BO3): Map Handicap FaZe -2.5", "b3_f", "b3_n", outcomes=["FaZe", "NaVi"], line=-2.5, sports_market_type="spreads"),
                _gamma_mkt("b3_u35", "0xb3u", "CS2 FaZe vs. NaVi (BO3): Total Maps Over/Under 3.5", "b3_ov", "b3_un", outcomes=["Over", "Under"], line=3.5, sports_market_type="totals"),
            ],
        }
        canon = normalize_universe_to_canonical_markets([ev_bo5, ev_bo3])
        books = build_instrument_order_books(canon, {
            "esw_t1": _ask_book(0.55), "esw_gg": _ask_book(0.45),
            "eov35": _ask_book(0.55), "eun35": _ask_book(0.45),
            "b3_f": _ask_book(0.55), "b3_n": _ask_book(0.45),
            "b3_ov": _ask_book(0.55), "b3_un": _ask_book(0.45),
        })
        opps = detect_esports_bo5_polytopes_for_markets(canon, books)
        self.assertEqual(len(opps), 1)
        self.assertEqual(opps[0].sub_type, "ESP_BO5_POLYTOPE")
        self.assertEqual(len(opps[0].structure.legs), 2)
        self.assertEqual(opps[0].edge_proof_status, "VERIFIED_MATHEMATICAL")
        self.assertGreater(opps[0].proof.min_state_net_payoff_usd, 0.0)

    def test_cancel_asym_box_resolves_no_and_neither(self) -> None:
        ev = {
            "id": "ev_ca",
            "slug": "soc-real-madrid-vs-barcelona",
            "title": "Real Madrid vs. Barcelona",
            "tags": ["soccer"],
            "markets": [
                _gamma_mkt(
                    "ca_ht", "0xht", "Real Madrid vs. Barcelona: 1st Half Winner - Real Madrid leading after 1st half?",
                    "ht_y", "ht_n", sports_market_type="first_half_moneyline",
                    description="If cancelled or postponed, this market resolves to No.",
                ),
                _gamma_mkt(
                    "ca_1ho", "0x1ho", "Real Madrid vs. Barcelona: 1st Half Over/Under 0.5",
                    "o05_y", "o05_n", outcomes=["Over", "Under"], line=0.5, sports_market_type="first_half_totals",
                    description="Standard 50-50 void if abandoned.",
                ),
                _gamma_mkt(
                    "ca_f2s", "0xf2s", "Real Madrid vs. Barcelona: First to Score - Real Madrid",
                    "f2s_y", "f2s_n",
                    description="If no goal is scored or postponed, resolves to Neither.",
                ),
                _gamma_mkt(
                    "ca_fgo", "0xfgo", "Real Madrid vs. Barcelona: Full Game Over/Under 0.5",
                    "fgo_y", "fgo_n", outcomes=["Over", "Under"], line=0.5, sports_market_type="totals",
                    description="Standard 50-50 void if abandoned.",
                ),
            ],
        }
        canon = normalize_universe_to_canonical_markets([ev])
        books = build_instrument_order_books(canon, {
            "ht_y": _ask_book(0.55), "ht_n": _ask_book(0.45),
            "o05_y": _ask_book(0.45), "o05_n": _ask_book(0.55),
            "f2s_y": _ask_book(0.55), "f2s_n": _ask_book(0.45),
            "fgo_y": _ask_book(0.45), "fgo_n": _ask_book(0.55),
        })
        opps = detect_cancel_asym_boxes_for_markets(canon, books)
        subs = {o.sub_type for o in opps if o.edge_proof_status == "VERIFIED_MATHEMATICAL" and o.proof.is_mathematically_proven_arb}
        self.assertEqual(subs, {"CANCEL_ASYM_HT_NO_1H_O05", "CANCEL_ASYM_F2S_NO_FG_O05"})

    def test_soccer_corner_polytopes_and_alpha124_daemon_hook(self) -> None:
        ev_good = {
            "id": "ev_cor_good",
            "slug": "epl-ars-che-corners",
            "title": "Arsenal vs. Chelsea Corners",
            "tags": ["soccer"],
            "markets": [
                _gamma_mkt(
                    "c_1h", "0xc1", "Arsenal vs. Chelsea: 1st Half Total Corners Over/Under 4.5",
                    "c1_ov", "c1_un", outcomes=["Over", "Under"], line=4.5, sports_market_type="first_half_corners",
                    description="90m plus stoppage time corners.", fallback_resolution_type="equal_split",
                ),
                _gamma_mkt(
                    "c_fg", "0xcf", "Arsenal vs. Chelsea: Full Game Corners Over/Under 4.5",
                    "cf_ov", "cf_un", outcomes=["Over", "Under"], line=4.5, sports_market_type="corners",
                    description="90m plus stoppage time corners.", fallback_resolution_type="equal_split",
                ),
            ],
        }
        ev_bad_fb = {
            "id": "ev_cor_bad",
            "slug": "epl-liv-mci-corners",
            "title": "Liverpool vs. Man City Corners",
            "tags": ["soccer"],
            "markets": [
                _gamma_mkt(
                    "cb_1h", "0xcb1", "Liverpool vs. Man City: 1st Half Corners Over/Under 4.5",
                    "cb1_ov", "cb1_un", outcomes=["Over", "Under"], line=4.5, sports_market_type="first_half_corners",
                    description="90m corners.", fallback_resolution_type="equal_split",
                ),
                _gamma_mkt(
                    "cb_fg", "0xcbf", "Liverpool vs. Man City: Full Game Corners Over/Under 4.5",
                    "cbf_ov", "cbf_un", outcomes=["Over", "Under"], line=4.5, sports_market_type="corners",
                    description="90m corners.", fallback_resolution_type="none",
                ),
            ],
        }
        asks = {"c1_un": 0.42, "cf_ov": 0.50, "cb1_un": 0.42, "cbf_ov": 0.50}
        v4_corners = scan_soc_corner_dominance_pairs([ev_good, ev_bad_fb], asks)
        self.assertEqual(len(v4_corners), 1)
        self.assertEqual(v4_corners[0]["sleeve"], "SOC_CORNERS")
        self.assertAlmostEqual(v4_corners[0]["box_cost_net"], 0.92, places=4)

        canon = normalize_universe_to_canonical_markets([ev_good, ev_bad_fb])
        raw_books = {
            "c1_ov": _ask_book(0.58), "c1_un": _ask_book(0.42),
            "cf_ov": _ask_book(0.50), "cf_un": _ask_book(0.50),
            "cb1_ov": _ask_book(0.58), "cb1_un": _ask_book(0.42),
            "cbf_ov": _ask_book(0.50), "cbf_un": _ask_book(0.50),
        }
        inst_bks = build_instrument_order_books(canon, raw_books)
        cor_opps = detect_soccer_corner_polytopes_for_markets(canon, inst_bks)
        verified_cor = [o for o in cor_opps if o.edge_proof_status == "VERIFIED_MATHEMATICAL"]
        rejected_cor = [o for o in cor_opps if o.edge_proof_status == "RULE_MISMATCH_REJECTED"]
        self.assertEqual(len(verified_cor), 1)
        self.assertEqual(len(rejected_cor), 1)
        self.assertTrue(any("FALLBACK_RESOLUTION_TYPE_MISMATCH" in r for r in rejected_cor[0].divergence_or_rejection_reasons))

        # Smoke test Alpha124ShadowDaemon._scan_multisport_novel_polytopes_and_corners end-to-end
        for req_sl in ("SOC_CORNERS", "UFC_POLYTOPE", "ESP_BO5_POLYTOPE", "CANCEL_ASYM_BOX", "POLYTOPE_2LEG"):
            self.assertIn(req_sl, BANKROLL_TICKETS["T1000"])
        ev_bo5 = {
            "id": "ev_d_bo5",
            "slug": "lol-t1-vs-geng-bo5",
            "title": "LoL: T1 vs. GenG (BO5)",
            "tags": ["esports"],
            "markets": [
                _gamma_mkt("e_sw", "0xesw", "LoL T1 vs. GenG (BO5): Map Handicap T1 -2.5", "esw_t1", "esw_gg", outcomes=["T1", "GenG"], line=-2.5, sports_market_type="spreads"),
                _gamma_mkt("e_u35", "0xeu", "LoL T1 vs. GenG (BO5): Total Maps Over/Under 3.5", "eov35", "eun35", outcomes=["Over", "Under"], line=3.5, sports_market_type="totals"),
            ],
        }
        bks_daemon = {
            "c1_un": _ask_book(0.42), "cf_ov": _ask_book(0.50),
            "esw_t1": _ask_book(0.55), "esw_gg": _ask_book(0.45),
            "eov35": _ask_book(0.55), "eun35": _ask_book(0.45),
        }
        asks_daemon = {t: float(b["asks"][0]["price"]) for t, b in bks_daemon.items()}
        opened_calls: list[tuple] = []

        async def _fake_fetch(_toks, timeout=3.0):
            return {}

        async def _fake_open(*args):
            opened_calls.append(args)
            return True

        stub = SimpleNamespace(
            fetch_books_batch=_fake_fetch,
            _best_ask_sz=Alpha124ShadowDaemon._best_ask_sz,
            open_shadow_two_leg_box=_fake_open,
        )
        opps_out: list = []
        asyncio.run(
            Alpha124ShadowDaemon._scan_multisport_novel_polytopes_and_corners(
                stub, opps_out, [ev_good, ev_bo5], bks_daemon, asks_daemon, 1_800_000_000.0
            )
        )
        emitted_sleeves = {x["sleeve"] for x in opps_out}
        self.assertIn("SOC_CORNERS", emitted_sleeves)
        self.assertIn("ESP_BO5_POLYTOPE", emitted_sleeves)
        self.assertEqual(len(opened_calls), 2)


class TestPillarCVenueFixesAndEngines(unittest.TestCase):
    """Pillar C: SX Bet OBv3, Limitless, STX June 2026, Predict.fun >6L NegRisk, and Kalshi orderbook_fp + BOX2."""

    def test_sx_bet_zero_maker_one_pct_taker_and_intra_fixture_boxes(self) -> None:
        # Fee schedule: 0% Maker, 1% net winning profit Taker
        self.assertEqual(sx_bet_taker_fee_usd(100.0, 0.40, is_maker=True), 0.0)
        self.assertAlmostEqual(sx_bet_taker_fee_usd(100.0, 0.40, is_maker=False), 0.60, places=6)

        def _sx_odds(p_bid: float) -> str:
            return str(int(round(p_bid * 10**20)))

        # In SX Bet OBv3: maker bids o1 & o2 translate to taker asks: ask_one = 1 - o2_bid, ask_two = 1 - o1_bid
        fixture = {
            "id": "SXFIX1",
            "leagueLabel": "Premier League",
            "sportId": 5,
            "gameTime": "2026-11-20T20:00:00Z",
            "teamOne": "Arsenal",
            "teamTwo": "Chelsea",
            "status": 1,
            "markets": [
                # Type 1: 1X2 Home (ask_one=0.35), Away (ask_one=0.36), Draw (ask_one=0.24)
                {"marketHash": "0xsx_home", "type": 1, "outcomeOneName": "Arsenal", "outcomeTwoName": "Not Arsenal", "bestOddsOutcomeOne": _sx_odds(0.34), "bestOddsOutcomeTwo": _sx_odds(0.65)},
                {"marketHash": "0xsx_away", "type": 1, "outcomeOneName": "Chelsea", "outcomeTwoName": "Not Chelsea", "bestOddsOutcomeOne": _sx_odds(0.35), "bestOddsOutcomeTwo": _sx_odds(0.64)},
                {"marketHash": "0xsx_draw", "type": 1, "outcomeOneName": "Tie", "outcomeTwoName": "Not Tie", "bestOddsOutcomeOne": _sx_odds(0.23), "bestOddsOutcomeTwo": _sx_odds(0.76)},
                # Type 201: Asian Handicap Chelsea +0.5 (ask_two=0.58) and Arsenal +0.25 (ask_one=0.32)
                {"marketHash": "0xsx_ah05", "type": 201, "line": -0.5, "outcomeOneName": "Arsenal -0.5", "outcomeTwoName": "Chelsea +0.5", "bestOddsOutcomeOne": _sx_odds(0.42), "bestOddsOutcomeTwo": _sx_odds(0.55)},
                {"marketHash": "0xsx_ah025", "type": 201, "line": 0.25, "outcomeOneName": "Arsenal +0.25", "outcomeTwoName": "Chelsea -0.25", "bestOddsOutcomeOne": _sx_odds(0.30), "bestOddsOutcomeTwo": _sx_odds(0.68)},
                # Type 166: Draw No Bet Arsenal (ask_one=0.32)
                {"marketHash": "0xsx_dnb", "type": 166, "outcomeOneName": "Arsenal DNB", "outcomeTwoName": "Chelsea DNB", "bestOddsOutcomeOne": _sx_odds(0.30), "bestOddsOutcomeTwo": _sx_odds(0.68)},
                # Type 2: Totals O/U 2.5 (ask_one=0.42) & O/U 3.5 (ask_two=0.50 -> U3.5 + O2.5 = 0.92!)
                {"marketHash": "0xsx_tot25", "type": 2, "line": 2.5, "outcomeOneName": "Over 2.5", "outcomeTwoName": "Under 2.5", "bestOddsOutcomeOne": _sx_odds(0.40), "bestOddsOutcomeTwo": _sx_odds(0.58)},
                {"marketHash": "0xsx_tot35", "type": 2, "line": 3.5, "outcomeOneName": "Over 3.5", "outcomeTwoName": "Under 3.5", "bestOddsOutcomeOne": _sx_odds(0.50), "bestOddsOutcomeTwo": _sx_odds(0.45)},
                # Type 3: Spread Arsenal -1.5 (ask_one=0.40) & Arsenal -2.5 (ask_two=Chelsea+2.5=0.50 -> 0.40+0.50=0.90!)
                {"marketHash": "0xsx_sp15", "type": 3, "line": -1.5, "outcomeOneName": "Arsenal -1.5", "outcomeTwoName": "Chelsea +1.5", "bestOddsOutcomeOne": _sx_odds(0.38), "bestOddsOutcomeTwo": _sx_odds(0.60)},
                {"marketHash": "0xsx_sp25", "type": 3, "line": -2.5, "outcomeOneName": "Arsenal -2.5", "outcomeTwoName": "Chelsea +2.5", "bestOddsOutcomeOne": _sx_odds(0.50), "bestOddsOutcomeTwo": _sx_odds(0.46)},
            ],
        }
        parsed = parse_sx_bet_summary_fixture(fixture, sport_label="Soccer", league_label="Premier League")
        self.assertGreaterEqual(len(parsed), 10)

        subtypes = {m.sx_market_subtype for m in parsed}
        self.assertTrue({"1X2", "ASIAN_HANDICAP", "DRAW_NO_BET", "TOTAL"}.issubset(subtypes))

        boxes_maker = detect_sx_intra_fixture_riskless_boxes(parsed, clip_notional_usd=100.0, is_maker=True)
        sleeves_maker = {b["sleeve"] for b in boxes_maker}
        self.assertEqual(
            sleeves_maker,
            {
                "SX_INTRA_1X2_AH05",
                "SX_INTRA_DNB_1X2",
                "SX_INTRA_AH025_1X2",
                "SX_INTRA_TOTAL_CORRIDOR",
                "SX_INTRA_SPREAD_CORRIDOR",
            },
        )
        for bx in boxes_maker:
            self.assertGreater(bx["net_profit_usd"], 0.0)
            self.assertTrue(bx["is_maker"])
            self.assertEqual(bx["d007_min_nav_usd"], 500.0 if bx["leg_count"] >= 3 else 0.0)

        boxes_taker = detect_sx_intra_fixture_riskless_boxes(parsed, clip_notional_usd=100.0, is_maker=False)
        self.assertGreaterEqual(len(boxes_taker), 3)
        for bx in boxes_taker:
            self.assertFalse(bx["is_maker"])
            self.assertGreater(bx["net_profit_usd"], 0.0)

    def test_limitless_cancel_inference_sx_soccer_block_and_taker_delay_maker_guard(self) -> None:
        m_team = parse_limitless_market({
            "slug": "epl-arsenal-win", "title": "Arsenal vs. Chelsea: Arsenal Win", "category": "sports",
            "description": "If match is postponed beyond 48 hours and abandoned, Market resolves to No.",
        })
        m_draw = parse_limitless_market({
            "slug": "epl-draw", "title": "Arsenal vs. Chelsea: Draw", "category": "sports",
            "description": "If cancelled or postponed more than 48h, resolves to Yes.",
        })
        m_5050 = parse_limitless_market({
            "slug": "btc-1h-above-100k", "title": "BTC above 100k?", "category": "crypto",
            "description": "Standard 50-50 void on feed outage.",
        })
        assert m_team is not None and m_draw is not None and m_5050 is not None
        self.assertEqual(m_team.cancel_rule, "RESOLVE_NO")
        self.assertEqual(m_draw.cancel_rule, "RESOLVE_YES")
        self.assertEqual(m_5050.cancel_rule, "50_50")

        rv = CrossVenueRuleVerifier()
        # 1) Limitless <-> SX Bet soccer blocked on 12h vs 48h cancel horizon mismatch
        lim_soc = NormalizedBinaryMarket(
            venue="limitless", market_id="l_soc", slug="lim-soc", title="Arsenal vs Chelsea",
            category="sports", yes_label="Arsenal", no_label="Not Arsenal",
            asset="SOCCER::ARSENAL_VS_CHELSEA", sport="soccer", cancel_rule="RESOLVE_NO",
            start_ts=1_800_000_000, end_ts=1_800_007_200,
        )
        sx_soc = NormalizedBinaryMarket(
            venue="sx_bet", market_id="sx_soc", slug="sx-soc", title="Arsenal vs Chelsea",
            category="sports", yes_label="Arsenal", no_label="Not Arsenal",
            asset="SOCCER::ARSENAL_VS_CHELSEA", sport="soccer", cancel_rule="RESOLVE_NO",
            start_ts=1_800_000_000, end_ts=1_800_007_200,
        )
        res_soc = rv.verify_pair(lim_soc, sx_soc, side_a="YES", side_b="NO", price_a=0.45, price_b=0.50)
        self.assertFalse(res_soc.passed)
        self.assertIn("GATE3_LIMITLESS_SX_FOOTBALL_CANCEL_12H_MISMATCH", res_soc.gate_failures)

        # 2) Asymmetric cancel Double-Zero: NO (RESOLVE_YES -> $0) + YES (RESOLVE_NO -> $0) = $0.00!
        m_a = NormalizedBinaryMarket(
            venue="polymarket", market_id="pa", slug="pa", title="Event X", category="macro",
            rules_hash="h1", oracle_family="official", cancel_rule="RESOLVE_YES", end_ts=1_800_000_000,
        )
        m_b = NormalizedBinaryMarket(
            venue="limitless", market_id="lb", slug="lb", title="Event X", category="macro",
            rules_hash="h1", oracle_family="official", cancel_rule="RESOLVE_NO", end_ts=1_800_000_000,
        )
        res_asym = rv.verify_pair(m_a, m_b, side_a="NO", side_b="YES", price_a=0.45, price_b=0.45)
        self.assertFalse(res_asym.passed)
        self.assertTrue(any(f.startswith("GATE3_ASYMMETRIC_CANCEL_DOUBLE_ZERO") for f in res_asym.gate_failures))

        # 3) Limitless takerDelayMs / short-horizon taker blocked -> falls back to XV_PASSIVE_MAKER_ANCHOR
        poly_crypto = NormalizedBinaryMarket(
            venue="polymarket", market_id="pm_c", slug="pm-btc-5m", title="BTC Up 5m", category="crypto",
            asset="BTC", horizon="5m", oracle_family="chainlink_60s_twap", oracle_stream_url="https://data.chain.link/streams/btc-usd",
            strike_price=100_000.0, strike_direction="ABOVE", end_ts=1_800_000_300, cancel_rule="50_50",
            yes_asks=[OrderLevel(0.45, 500.0)], no_asks=[OrderLevel(0.55, 500.0)],
            fee_enabled=False,
        )
        lim_crypto = NormalizedBinaryMarket(
            venue="limitless", market_id="lm_c", slug="lm-btc-5m", title="BTC Up 5m", category="crypto",
            asset="BTC", horizon="5m", oracle_family="chainlink_60s_twap", oracle_stream_url="https://data.chain.link/streams/btc-usd",
            strike_price=100_000.0, strike_direction="ABOVE", end_ts=1_800_000_300, cancel_rule="50_50",
            taker_delay_ms=1000.0,
            yes_asks=[OrderLevel(0.52, 200.0)], no_asks=[OrderLevel(0.42, 200.0)],
            no_bids=[OrderLevel(0.39, 200.0)], yes_bids=[OrderLevel(0.49, 200.0)],
            fee_enabled=True,
        )
        eng = HonestCrossVenueShadowEngine(enable_durable_store=False)
        cands = eng.scan_cross_venue_pairs([(poly_crypto, lim_crypto)])
        self.assertGreaterEqual(eng.rule_gate_rejection_reasons.get("GATE_LIMITLESS_TAKER_DELAY_MAKER_ONLY", 0), 1)
        self.assertTrue(all(c.family == "XV_PASSIVE_MAKER_ANCHOR" for c in cands))
        self.assertGreaterEqual(len(cands), 1)

    def test_stx_june_2026_zero_maker_parabolic_taker_parity(self) -> None:
        self.assertEqual(STX_COMMISSION_RATE, 0.0)
        self.assertEqual(STX_TAKER_FEE_FACTOR, 0.10)
        self.assertAlmostEqual(stx_parabolic_taker_fee(0.45, is_maker=False), 0.03, places=6)
        self.assertEqual(stx_parabolic_taker_fee(0.45, is_maker=True), 0.0)
        self.assertAlmostEqual(stx_ontario_taker_fee_usd(100.0, 0.45, is_maker=False), 3.0, places=6)
        self.assertEqual(stx_ontario_taker_fee_usd(100.0, 0.45, is_maker=True), 0.0)
        self.assertEqual(stx_ontario_win_commission_usd(100.0, 0.45, 0.0, is_maker=True), 0.0)

        m_stx = NormalizedBinaryMarket(
            venue="stx_ontario", market_id="stx1", slug="stx-1", title="Leafs Win", category="sports",
            fee_rate_bps=1000.0,
        )
        self.assertEqual(compute_venue_taker_fee_usd(m_stx, 100.0, 0.45, is_maker=True), 0.0)
        self.assertAlmostEqual(compute_venue_taker_fee_usd(m_stx, 100.0, 0.45, is_maker=False), 3.0, places=6)

        with tempfile.TemporaryDirectory() as tmpd:
            store = OntarioTelemetryStore(db_path=Path(tmpd) / "stx_mkr.sqlite3")
            try:
                eng = OntarioEventAndSportsEngine(store=store, env_cfg={})
                eng.stx_books["stx_overround"] = EventMarketBook(
                    venue="STX_ONTARIO", market_id="stx_overround", event_key="NHL-TOR", title="Leafs Win", currency="CAD",
                    yes_bids=[PriceLevel(0.42, 500.0)], yes_asks=[PriceLevel(0.50, 500.0)],
                    no_bids=[PriceLevel(0.44, 500.0)], no_asks=[PriceLevel(0.48, 500.0)],
                    hydrated=True, last_update_ms=1_800_000_000_000,
                )
                sigs = eng.evaluate_all_signals(ts_ms=1_800_000_000_000, record_to_store=True)
                mkr_sigs = [s for s in sigs if s.strategy_code == "STX_OVERROUND_MAKER"]
                self.assertGreaterEqual(len(mkr_sigs), 1)
                self.assertGreater(mkr_sigs[0].net_edge_bps_0ms, 0.0)
            finally:
                close_fn = getattr(store, "close", None)
                if callable(close_fn):
                    close_fn()

    def test_predict_fun_verified_partition_and_over_6_leg_negrisk_gate(self) -> None:
        raw_item = {
            "id": "pf_1", "title": "Nominee 1", "tradingStatus": "OPEN", "isNegRisk": True,
            "feeRateBps": 200, "categorySlug": "election-13",
            "outcomes": [{"name": "Yes", "indexSet": 1}, {"name": "No", "indexSet": 2}],
        }
        pm_13 = parse_predict_fun_market(raw_item, verified_partition_count=13)
        self.assertIsNotNone(pm_13)
        assert pm_13 is not None
        self.assertEqual(pm_13.partition_expected_legs, 13)

        def _mk_nr_leg(idx: int, *, neg_risk: bool = True, exp_k: int = 13, yes_px: float = 0.07) -> NormalizedBinaryMarket:
            return NormalizedBinaryMarket(
                venue="predict_fun", market_id=f"pf_{idx}", slug=f"pf-leg-{idx}", title=f"Candidate {idx}",
                category="politics", oracle_family="uma", rules_hash="pf_sl_13",
                yes_asks=[OrderLevel(yes_px, 2000.0)], no_asks=[OrderLevel(0.95, 2000.0)],
                fee_enabled=True, fee_rate_bps=200.0, end_ts=1_800_086_400, neg_risk=neg_risk,
                partition_group_id="sl-13", partition_label=f"Cand_{idx}", partition_expected_legs=exp_k,
            )

        analyzer = MultiVenueArbitrageAnalyzer(simulator=Level2ExecutionSimulator(), clip_notional_usd=50.0)
        complete_13 = [_mk_nr_leg(i, neg_risk=True, exp_k=13, yes_px=0.07) for i in range(13)]
        evals_ok, rej_ok = analyzer.scan_multi_leg_complete_baskets(complete_13)
        self.assertGreaterEqual(len(evals_ok), 1)
        self.assertEqual(evals_ok[0].basket_type, "MULTI_LEG_YES_PARTITION")
        self.assertEqual(evals_ok[0].leg_count, 13)

        incomplete_12 = complete_13[:12]
        evals_inc, rej_inc = analyzer.scan_multi_leg_complete_baskets(incomplete_12)
        self.assertEqual(len(evals_inc), 0)
        self.assertTrue(any(str(r.get("reason") or "").startswith("INCOMPLETE_OUTCOME_PARTITION") for r in rej_inc))

        non_nr_13 = [_mk_nr_leg(i, neg_risk=False, exp_k=13, yes_px=0.07) for i in range(13)]
        evals_non_nr, rej_non_nr = analyzer.scan_multi_leg_complete_baskets(non_nr_13)
        self.assertEqual(len(evals_non_nr), 0)
        self.assertTrue(any(str(r.get("reason") or "").startswith("UNSUPPORTED_LEG_COUNT") for r in rej_non_nr))

    def test_kalshi_orderbook_fp_and_box1_veto_box2_engine_signal(self) -> None:
        raw_mkt = {
            "ticker": "KXBTCD-26NOV15-B100250",
            "title": "Bitcoin between $100,250 and $100,499.99?",
            "status": "open",
            "close_time": "2026-11-15T21:00:00Z",
            "floor_strike": 100250,
            "cap_strike": 100500,
        }
        book_fp_list = {
            "orderbook_fp": {
                "yes_dollars": [["0.42", "50"], ["0.40", "100"]],
                "no_dollars": [["0.54", "60"]],
            }
        }
        nm_fp = KalshiPublicConnector.parse_public_market(raw_mkt, book_fp_list)
        self.assertIsNotNone(nm_fp)
        assert nm_fp is not None
        # Highest NO bid at 0.54 => implied YES ask = 0.46; highest YES bid 0.42 => NO ask = 0.58
        self.assertAlmostEqual(nm_fp.yes_bids[0].price, 0.42, places=4)
        self.assertAlmostEqual(nm_fp.yes_asks[0].price, 0.46, places=4)
        self.assertAlmostEqual(nm_fp.no_asks[0].price, 0.58, places=4)

        book_fp_dict = {
            "orderbook_fp": {
                "yes_dollars": [{"price_dollars": "0.43", "size": "25"}],
                "no_dollars": [{"price": "0.53", "count_fp": "30"}],
            }
        }
        nm_dict = KalshiPublicConnector.parse_public_market(raw_mkt, book_fp_dict)
        self.assertIsNotNone(nm_dict)
        assert nm_dict is not None
        self.assertAlmostEqual(nm_dict.yes_asks[0].price, 0.47, places=4)
        self.assertAlmostEqual(nm_dict.no_asks[0].price, 0.57, places=4)

        # Legacy cents format still supported
        nm_legacy = KalshiPublicConnector.parse_public_market(raw_mkt, {"orderbook": {"yes": [[41, 10]], "no": [[55, 10]]}})
        self.assertIsNotNone(nm_legacy)
        assert nm_legacy is not None
        self.assertAlmostEqual(nm_legacy.yes_asks[0].price, 0.45, places=4)

        # BOX1 strictly vetoed; BOX2 verified >= $2.00 across (k_lo, a)
        ok_b1, pay_b1, reason_b1 = verify_kalshi_bracket_threshold_box(
            bracket_low=100250.0, bracket_high=100500.0, low_threshold=100249.99, high_threshold=100500.0, box_variant="BOX1"
        )
        self.assertFalse(ok_b1)
        self.assertEqual(pay_b1, 0.0)
        self.assertEqual(reason_b1, "KALSHI_BOX1_UNROUNDED_TRIPLE_ZERO_VETO")

        ok_b2, pay_b2, reason_b2 = verify_kalshi_bracket_threshold_box(
            bracket_low=100250.0, bracket_high=100500.0, low_threshold=100000.0, high_threshold=100500.0, box_variant="BOX2"
        )
        self.assertTrue(ok_b2)
        self.assertGreaterEqual(pay_b2, 2.0)
        self.assertEqual(reason_b2, "OK")

        sol_b2 = solve_kalshi_box2_bundle(
            [
                ([PriceLevel(0.60, 500.0)], lambda p: 0.0),
                ([PriceLevel(0.65, 500.0)], lambda p: 0.0),
                ([PriceLevel(0.62, 500.0)], lambda p: 0.0),
            ],
            100.0,
        )
        self.assertIsNotNone(sol_b2)
        assert sol_b2 is not None
        self.assertGreater(sol_b2["net_profit_0ms"], 0.0)

        # End-to-end engine emits KALSHI_INTRA_BOX2 with US_SHADOW_ONLY_D008
        with tempfile.TemporaryDirectory() as tmpd:
            store = OntarioTelemetryStore(db_path=Path(tmpd) / "kalshi_b2.sqlite3")
            try:
                eng = OntarioEventAndSportsEngine(store=store, env_cfg={})
                exp_ts = 1_800_000_000
                eng.kalshi_books["KXBTC-26NOV15-B100250"] = EventMarketBook(
                    venue="KALSHI", market_id="KXBTC-26NOV15-B100250", event_key="KXBTC-26NOV15",
                    title="BTC 100250-100500", currency="USD", market_kind="BRACKET_BETWEEN",
                    line_value=100250.0, upper_line_value=100500.0, end_ts=exp_ts,
                    no_asks=[PriceLevel(0.58, 500.0)], no_bids=[PriceLevel(0.50, 500.0)],
                    yes_asks=[PriceLevel(0.50, 500.0)], yes_bids=[PriceLevel(0.42, 500.0)],
                    hydrated=True, last_update_ms=1_800_000_000_000,
                )
                eng.kalshi_books["KXBTCD-26NOV15-T100000"] = EventMarketBook(
                    venue="KALSHI", market_id="KXBTCD-26NOV15-T100000", event_key="KXBTCD-26NOV15",
                    title="BTC > 100000", currency="USD", market_kind="THRESHOLD_ABOVE",
                    line_value=100000.0, end_ts=exp_ts,
                    yes_asks=[PriceLevel(0.64, 500.0)], yes_bids=[PriceLevel(0.58, 500.0)],
                    no_asks=[PriceLevel(0.42, 500.0)], no_bids=[PriceLevel(0.36, 500.0)],
                    hydrated=True, last_update_ms=1_800_000_000_000,
                )
                eng.kalshi_books["KXBTCD-26NOV15-T100500"] = EventMarketBook(
                    venue="KALSHI", market_id="KXBTCD-26NOV15-T100500", event_key="KXBTCD-26NOV15",
                    title="BTC > 100500", currency="USD", market_kind="THRESHOLD_ABOVE",
                    line_value=100500.0, end_ts=exp_ts,
                    yes_asks=[PriceLevel(0.44, 500.0)], yes_bids=[PriceLevel(0.38, 500.0)],
                    no_asks=[PriceLevel(0.62, 500.0)], no_bids=[PriceLevel(0.56, 500.0)],
                    hydrated=True, last_update_ms=1_800_000_000_000,
                )
                sigs = eng.evaluate_all_signals(ts_ms=1_800_000_000_000, record_to_store=True)
                b2_sigs = [s for s in sigs if s.strategy_code == "KALSHI_INTRA_BOX2"]
                self.assertGreaterEqual(len(b2_sigs), 1)
                snap = json.loads(b2_sigs[0].l2_snapshot_json)
                self.assertEqual(snap["box_variant"], "BOX2")
                self.assertEqual(snap["min_guaranteed_payout_per_set"], 2.0)
                self.assertEqual(snap["jurisdiction"], "US_SHADOW_ONLY_D008")
                self.assertEqual(snap["d007_min_nav_usd"], 500.0)
            finally:
                close_fn = getattr(store, "close", None)
                if callable(close_fn):
                    close_fn()


if __name__ == "__main__":
    unittest.main()
