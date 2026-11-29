#!/usr/bin/env python3
"""
Regression test suite for DOMINUS v5.0 `@models-questions-audit` audit fixes across Waves 1-4:
  1. Logical / question / sub-event disambiguation (`detectors_logical_and_specialized`, `market_proposition_graph`).
  2. `UniversalArbVerifier` zero-share `opt_q == 0` / positive-payoff gate & sub-cent `makerAmount` quantization.
  3. `v7_ms_shedding_engine.PreSignDeadOpportunityShedder` exact Polymarket V2 buy share-haircut cost.
  4. `full_throttle_pipeline` fixes: `L3_SPECULATIVE` dormant isolation, clean non-frozen `KMIA` unblocking while preserving
     `D-001` (`6707503`/`6707502`/disputed) & `WXSTATION:KMIA` concentration, `Family N` capture, real bridge `title`/`question`
     & numeric strike extraction (never fake `100.0`/`101.0`), colocated live wallet economics overlay, binary tail-seek ledger.
  5. `v8_profit_maximization_engines` & `scripts/scan_v8_live_profit_opportunities.py`: Underround L2 breakpoints, per-leg ask ticks,
     and `neg_risk` / `cancel_rule` / `created_ts` structural guards.
  6. `honest_riskless_backtester.CompactCandidateL2Recorder`: cross-restart disk seeding, `max_total_bytes` pruning, and key cap.
  7. Stage G `cross_venue_*` (`PolymarketConnector`, `parse_probable_market`, `ForecastExIBKRConnector`, `Level2ExecutionSimulator`):
     verified `partition_expected_legs` / clearing undeclared `partition_group_id` + float-safe `PASSIVE_MAKER` quantization.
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
from pathlib import Path
import tempfile
import unittest

from src.polymarket_research.cross_venue_connectors import (
    ForecastExIBKRConnector,
    PolymarketConnector,
    ResilientReadOnlyTransport,
)
from src.polymarket_research.cross_venue_l2_and_baskets import (
    LegSpec,
    Level2ExecutionSimulator,
    MultiVenueArbitrageAnalyzer,
    quantize_price_ceil,
    quantize_price_floor,
    simulate_leg_l2_fill,
)
from src.polymarket_research.cross_venue_riskless_shadow import (
    NormalizedBinaryMarket,
    OrderLevel,
    parse_probable_market,
)
from src.polymarket_research.detectors_logical_and_specialized import (
    build_instrument_order_books,
    detect_cancel_asym_boxes_for_markets,
    detect_family_f_price_strike_ladders,
    detect_family_g_sports_structures,
    detect_family_h_weather_measurable,
    detect_ufc_polytopes_for_markets,
    normalize_universe_to_canonical_markets,
    parse_sports_contract,
)
from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.full_throttle_pipeline import (
    FullThrottlePipeline,
    HarvesterCandidateBridge,
    PeerModuleBridge,
    PipelineConfig,
    coerce_to_pipeline_record,
)
from src.polymarket_research.honest_riskless_backtester import CompactCandidateL2Recorder
from src.polymarket_research.market_proposition_graph import MarketPropositionGraph
from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    CandidateStructure,
    InstrumentOrderBook,
    StateSpaceBuilder,
    StateSpec,
    UniversalArbVerifier,
    VerificationConfig,
)
from src.polymarket_research.v7_ms_shedding_engine import PreSignDeadOpportunityShedder
from src.polymarket_research.v8_profit_maximization_engines import (
    V8MarketDescriptor,
    V8NegRiskOutcomeInput,
    V8NormalizedBook,
    evaluate_closed_negrisk_flash_overround,
    evaluate_lp_reward_and_rebate_market,
    scan_event_v8_structural_boxes,
)


def _raw_book(
    tid: str,
    asks: list[tuple[float, float]],
    bids: list[tuple[float, float]],
    mid: str = "",
) -> dict:
    return {
        "asset_id": tid,
        "market": mid,
        "asks": [{"price": str(p), "size": str(s)} for p, s in asks],
        "bids": [{"price": str(p), "size": str(s)} for p, s in bids],
    }


def _v8_book(
    tid: str,
    bids: list[tuple[float, float]],
    asks: list[tuple[float, float]],
    tick: float = 0.01,
) -> V8NormalizedBook:
    return V8NormalizedBook(
        token_id=tid,
        bids=tuple(bids),
        asks=tuple(asks),
        tick_size=tick,
        min_order_size=5.0,
    )


class TestWave1And2QuestionAndVerifierFixes(unittest.TestCase):
    def test_context_dependent_subevent_disambiguation_and_fdv_vs_price(self) -> None:
        from datetime import datetime, timedelta, timezone
        fut_iso = (datetime.now(timezone.utc) + timedelta(days=5)).strftime("%Y-%m-%dT20:00:00Z")
        raw_events = [
            {
                "id": "ev_cs_1",
                "title": "NAVI vs FaZe - IEM Cologne",
                "endDate": fut_iso,
                "markets": [
                    {
                        "id": "m_cs_1",
                        "question": "Map 1 Winner",
                        "conditionId": "0xcs1",
                        "clobTokenIds": '["tcs1y", "tcs1n"]',
                        "outcomes": '["Yes", "No"]',
                        "enableOrderBook": True,
                        "endDate": fut_iso,
                    }
                ],
            },
            {
                "id": "ev_cs_2",
                "title": "G2 vs Vitality - ESL Pro League",
                "endDate": fut_iso,
                "markets": [
                    {
                        "id": "m_cs_2",
                        "question": "Map 1 Winner",
                        "conditionId": "0xcs2",
                        "clobTokenIds": '["tcs2y", "tcs2n"]',
                        "outcomes": '["Yes", "No"]',
                        "enableOrderBook": True,
                        "endDate": fut_iso,
                    }
                ],
            },
            {
                "id": "ev_fdv",
                "title": "MegaETH FDV 1 day after launch",
                "endDate": fut_iso,
                "markets": [
                    {
                        "id": "m_fdv_4b",
                        "question": "Will MegaETH FDV be above $4B one day after launch?",
                        "conditionId": "0xfdv1",
                        "clobTokenIds": '["tfdv1y", "tfdv1n"]',
                        "outcomes": '["Yes", "No"]',
                        "enableOrderBook": True,
                        "endDate": fut_iso,
                    },
                    {
                        "id": "m_fdv_8b",
                        "question": "Will MegaETH's FDV exceed $8B one day after launch?",
                        "conditionId": "0xfdv2",
                        "clobTokenIds": '["tfdv2y", "tfdv2n"]',
                        "outcomes": '["Yes", "No"]',
                        "enableOrderBook": True,
                        "endDate": fut_iso,
                    },
                ],
            },
        ]
        raw_books = {
            "tcs1y": _raw_book("tcs1y", [(0.45, 50)], [(0.43, 50)], "m_cs_1"),
            "tcs1n": _raw_book("tcs1n", [(0.57, 50)], [(0.55, 50)], "m_cs_1"),
            "tcs2y": _raw_book("tcs2y", [(0.60, 50)], [(0.58, 50)], "m_cs_2"),
            "tcs2n": _raw_book("tcs2n", [(0.35, 50)], [(0.33, 50)], "m_cs_2"),
            "tfdv1y": _raw_book("tfdv1y", [(0.40, 50)], [(0.38, 50)], "m_fdv_4b"),
            "tfdv1n": _raw_book("tfdv1n", [(0.62, 50)], [(0.60, 50)], "m_fdv_4b"),
            "tfdv2y": _raw_book("tfdv2y", [(0.50, 50)], [(0.48, 50)], "m_fdv_8b"),
            "tfdv2n": _raw_book("tfdv2n", [(0.45, 50)], [(0.43, 50)], "m_fdv_8b"),
        }
        typed_books = {tid: InstrumentOrderBook.from_raw(tid, b, market_id=b["market"]) for tid, b in raw_books.items()}
        canonical = normalize_universe_to_canonical_markets(raw_events)
        f_cands, _ = detect_family_f_price_strike_ladders(canonical, typed_books)
        self.assertGreaterEqual(len(f_cands), 1)
        g_cands, _ = detect_family_g_sports_structures(canonical, typed_books)
        # Different matches sharing generic "Map 1 Winner" must NEVER form a cross-event arb
        for gc in g_cands:
            mids = {leg.market_id for leg in gc.structure.legs if leg.market_id}
            self.assertFalse({"m_cs_1", "m_cs_2"}.issubset(mids))

    def test_wx_dn_range_cover_and_zero_quantity_verifier_gate(self) -> None:
        w_desc = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees."
        w_src = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA"
        raw_events = [
            {
                "id": "ev_wx_nyc",
                "title": "Highest temperature in NYC on November 16?",
                "endDate": "2026-11-16T23:59:00Z",
                "resolutionSource": w_src,
                "markets": [
                    {
                        "id": "m_wx_lo",
                        "question": "Will the highest temperature in NYC be 55°F or below on November 16?",
                        "description": w_desc,
                        "resolutionSource": w_src,
                        "conditionId": "0xwxlo",
                        "clobTokenIds": '["twx1y", "twx1n"]',
                        "outcomes": '["Yes", "No"]',
                        "enableOrderBook": True,
                        "endDate": "2026-11-16T23:59:00Z",
                    },
                    {
                        "id": "m_wx_rng",
                        "question": "Will the highest temperature in NYC be between 56-57°F on November 16?",
                        "description": w_desc,
                        "resolutionSource": w_src,
                        "conditionId": "0xwxrng",
                        "clobTokenIds": '["twx2y", "twx2n"]',
                        "outcomes": '["Yes", "No"]',
                        "enableOrderBook": True,
                        "endDate": "2026-11-16T23:59:00Z",
                    },
                    {
                        "id": "m_wx_hi",
                        "question": "Will the highest temperature in NYC be 57°F or below on November 16?",
                        "description": w_desc,
                        "resolutionSource": w_src,
                        "conditionId": "0xwxhi",
                        "clobTokenIds": '["twx3y", "twx3n"]',
                        "outcomes": '["Yes", "No"]',
                        "enableOrderBook": True,
                        "endDate": "2026-11-16T23:59:00Z",
                    },
                ],
            }
        ]
        raw_books = {
            "twx1y": _raw_book("twx1y", [(0.40, 50)], [(0.38, 50)], "m_wx_lo"),
            "twx1n": _raw_book("twx1n", [(0.62, 50)], [(0.60, 50)], "m_wx_lo"),
            "twx2y": _raw_book("twx2y", [(0.20, 50)], [(0.18, 50)], "m_wx_rng"),
            "twx2n": _raw_book("twx2n", [(0.82, 50)], [(0.80, 50)], "m_wx_rng"),
            "twx3y": _raw_book("twx3y", [(0.70, 50)], [(0.68, 50)], "m_wx_hi"),
            "twx3n": _raw_book("twx3n", [(0.25, 50)], [(0.23, 50)], "m_wx_hi"),
        }
        typed_books = {tid: InstrumentOrderBook.from_raw(tid, b, market_id=b["market"]) for tid, b in raw_books.items()}
        canonical = normalize_universe_to_canonical_markets(raw_events)
        h_cands, _ = detect_family_h_weather_measurable(canonical, typed_books)
        self.assertTrue(
            any("WX_DN" in c.candidate_id or "COVER" in c.candidate_id for c in h_cands),
            msg=f"Expected weather downward/cover candidate, got {[c.candidate_id for c in h_cands]}",
        )

        # UniversalArbVerifier MUST clamp infeasible zero-cash/zero-qty candidate (never CLASS_A/CLASS_B)
        v_books = {
            "t1": InstrumentOrderBook.from_raw("t1", _raw_book("t1", [(0.995, 2.0)], [(0.990, 2.0)], "m1"), market_id="m1", min_order_size=5.0),
            "t2": InstrumentOrderBook.from_raw("t2", _raw_book("t2", [(0.005, 2.0)], [(0.001, 2.0)], "m1"), market_id="m1", min_order_size=5.0),
        }
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=47.38, reconciled_nav_usd=47.38))
        cand = CandidateStructure(
            candidate_id="ZERO_DEPTH_TRAP",
            family="A",
            legs=(
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="t1", market_id="m1"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="t2", market_id="m1"),
            ),
            states=StateSpaceBuilder.binary_complete_set_states("t1", "t2"),
            rule_verified=True,
        )
        vres = ver.verify_and_simulate(cand, v_books)
        self.assertEqual(vres.optimal_executable_quantity, 0.0)
        self.assertLessEqual(vres.min_state_net_payoff_usd, 0.0)
        self.assertNotIn(vres.opportunity_class, ("CLASS_A", "CLASS_B"))


class TestStep2ShedderAndWave3APipeline(unittest.TestCase):
    def test_presign_shedder_uses_exact_v2_share_haircut_not_additive_fee(self) -> None:
        shedder = PreSignDeadOpportunityShedder(default_max_book_age_ms=500.0)
        # ba_a=0.495, ba_b=0.495 -> gross 0.990 <= 0.992.
        # Under naive additive fee: 0.990 + 2 * 0.25 * (0.495*0.505)^2 = ~1.021; check critical boundary:
        # Take ba_a=0.470, ba_b=0.470 (gross=0.940), r=0.25, exp=2 -> fee_ps=0.25*(0.2491)^2 = 0.01551
        # Additive sum = 0.940 + 0.03102 = 0.97102 <= 0.9725, while exact V2 share-haircut cost is
        # 2 * 0.470 / (1 - 0.01551/0.470) = 0.940 / 0.96699 = 0.97209, push right across boundary:
        # ba=0.480 (gross=0.960), fee_ps=0.01558 -> additive = 0.99115 (< 0.9925!), V2 haircut = 0.960 / (1 - 0.03245) = 0.99220 -> STILL < 0.9925
        # With r=0.20, exp=1.0, ba_a=ba_b=0.455 (gross=0.910):
        # fee_ps = 0.20 * 0.455 * 0.545 = 0.049595.
        # Additive: 0.910 + 0.09919 = 1.00919; True V2 haircut: 2 * 0.455 / (1 - 0.049595/0.455) = 0.910 / 0.891 = 1.0213!
        # So max_box_cost_net=1.015 would wrongly pass additive while exact V2 MUST reject!
        dec = shedder.evaluate_two_leg_box(
            (0.44, 20.0, 0.455, 20.0, 5.0),
            (0.44, 20.0, 0.455, 20.0, 5.0),
            max_box_cost_net=1.015,
            min_shares=5.0,
            fee_rate_a=0.20,
            fee_rate_b=0.20,
            fee_exponent_a=1.0,
            fee_exponent_b=1.0,
        )
        self.assertTrue(dec.shed)
        self.assertEqual(dec.reason, "NET_BOX_COST_ABOVE_CAP")
        self.assertGreater(dec.est_total_cost, 1.015)

    def test_l3_speculative_excluded_from_dormant_and_family_n_captured(self) -> None:
        bk1 = InstrumentOrderBook.from_raw("tl3a", _raw_book("tl3a", [(0.52, 25)], [(0.48, 25)], "ml3"), market_id="ml3")
        bk2 = InstrumentOrderBook.from_raw("tl3b", _raw_book("tl3b", [(0.52, 25)], [(0.48, 25)], "ml3"), market_id="ml3")
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=47.38, reconciled_nav_usd=47.38))
        cand_l3 = CandidateStructure(
            candidate_id="L3_SPEC_MM_UNITTEST",
            family="L",
            legs=(
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tl3a", market_id="ml3", is_maker=True, maker_price=0.49),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tl3b", market_id="ml3", is_maker=True, maker_price=0.49),
            ),
            states=StateSpaceBuilder.binary_complete_set_states("tl3a", "tl3b"),
            rule_verified=True,
        )
        rec = coerce_to_pipeline_record(
            {
                "structure": cand_l3,
                "family": "L",
                "candidate_id": "L3_SPEC_MM_UNITTEST",
                "sub_type": "L3_SPECULATIVE_MM",
            },
            verifier=ver,
            books={"tl3a": bk1, "tl3b": bk2},
        )
        self.assertFalse(rec.is_dormant_near_miss)
        self.assertIn(rec.opportunity_class, ("CLASS_C", "CLASS_E"))

        # Verify PeerModuleBridge.run_microstructure_and_portfolio captures Family N census candidates
        bridge_peer = PeerModuleBridge()
        m_n_1 = {
            "id": "m_n1",
            "question": "Will BTC hit $120k in Nov?",
            "conditionId": "0xn1",
            "clobTokenIds": '["tn1y", "tn1n"]',
            "outcomes": '["Yes", "No"]',
            "enableOrderBook": True,
            "endDate": "2026-11-30T23:59:00Z",
        }
        m_n_unbooked = {
            "id": "m_n2",
            "question": "Unbooked cold market",
            "conditionId": "0xn2",
            "clobTokenIds": '["tn2y", "tn2n"]',
            "outcomes": '["Yes", "No"]',
            "enableOrderBook": True,
            "endDate": "2026-11-30T23:59:00Z",
        }
        bks_n = {
            "tn1y": InstrumentOrderBook.from_raw("tn1y", _raw_book("tn1y", [(0.98, 20)], [(0.96, 20)], "m_n1"), market_id="m_n1"),
            "tn1n": InstrumentOrderBook.from_raw("tn1n", _raw_book("tn1n", [(0.01, 20)], [(0.005, 20)], "m_n1"), market_id="m_n1"),
        }
        recs_k_n, meta_k_n = bridge_peer.run_microstructure_and_portfolio(
            events_all=[
                {"id": "ev_n1", "title": "BTC Nov", "markets": [m_n_1]},
                {"id": "ev_n2", "title": "Cold Unbooked", "markets": [m_n_unbooked]},
            ],
            raw_books={},
            typed_books=bks_n,
            verifier=ver,
            graph=MarketPropositionGraph(),
            peer_records_a_to_j=[],
            holdings={},
            reconciled_nav_usd=47.38,
            available_liquid_pusd=47.38,
            now_ts=1794500000.0,
            run_full_mechanism_census=True,
        )
        self.assertIsInstance(recs_k_n, list)
        self.assertIn("mechanism_catalog", meta_k_n)

    def test_bridge_title_real_strikes_unblocked_clean_kmia_and_colocated_live_wallet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            cand_p = tdir / "d1_live_box_candidates.jsonl"
            dedupe_p = tdir / "dedupe.json"
            state_p = tdir / "live_harvester_state.json"
            state_p.write_text(
                json.dumps(
                    {
                        "updated_at_utc": "2026-11-15T16:00:00Z",
                        "live_bankroll": 207.639598,
                        "reconciled_nav_usd": 263.695298,
                        "total_account_equity": 263.695298,
                    }
                ),
                encoding="utf-8",
            )
            bridge = HarvesterCandidateBridge(
                candidates_jsonl_path=cand_p,
                dedupe_state_path=dedupe_p,
                live_harvester_state_path=state_p,
            )
            bks = {
                "tkmia_clean_y": InstrumentOrderBook.from_raw(
                    "tkmia_clean_y", _raw_book("tkmia_clean_y", [(0.44, 40)], [(0.42, 40)], "9009001"), market_id="9009001", book_timestamp_sec=1794500000.0
                ),
                "tkmia_clean_n": InstrumentOrderBook.from_raw(
                    "tkmia_clean_n", _raw_book("tkmia_clean_n", [(0.50, 40)], [(0.48, 40)], "9009001"), market_id="9009001", book_timestamp_sec=1794500000.0
                ),
                "tfrozen_y": InstrumentOrderBook.from_raw(
                    "tfrozen_y", _raw_book("tfrozen_y", [(0.40, 40)], [(0.38, 40)], "6707503"), market_id="6707503", book_timestamp_sec=1794500000.0
                ),
                "tfrozen_n": InstrumentOrderBook.from_raw(
                    "tfrozen_n", _raw_book("tfrozen_n", [(0.40, 40)], [(0.38, 40)], "6707503"), market_id="6707503", book_timestamp_sec=1794500000.0
                ),
            }
            ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=207.64, reconciled_nav_usd=207.64, now_ts=1794500000.0))
            rec_clean = coerce_to_pipeline_record(
                CandidateStructure(
                    candidate_id="CLEAN_MIAMI_NOV16_C1",
                    family="A",
                    legs=(
                        ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tkmia_clean_y", market_id="9009001", label="YES"),
                        ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tkmia_clean_n", market_id="9009001", label="NO"),
                        ActionLeg(action_type=ActionType.CTF_MERGE, related_instrument_ids=("tkmia_clean_y", "tkmia_clean_n"), market_id="9009001"),
                    ),
                    states=StateSpaceBuilder.binary_complete_set_states("tkmia_clean_y", "tkmia_clean_n"),
                    expected_lockup_hours=0.1,
                    worst_case_lockup_hours=0.1,
                    rule_verified=True,
                ),
                verifier=ver,
                books=bks,
            )
            # Disputed frozen 6707503 must STILL stay D-001 blocked
            rec_frozen = coerce_to_pipeline_record(
                CandidateStructure(
                    candidate_id="FROZEN_6707503",
                    family="A",
                    legs=(
                        ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tfrozen_y", market_id="6707503", label="YES"),
                        ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tfrozen_n", market_id="6707503", label="NO"),
                        ActionLeg(action_type=ActionType.CTF_MERGE, related_instrument_ids=("tfrozen_y", "tfrozen_n"), market_id="6707503"),
                    ),
                    states=StateSpaceBuilder.binary_complete_set_states("tfrozen_y", "tfrozen_n"),
                    expected_lockup_hours=0.1,
                    rule_verified=True,
                ),
                verifier=ver,
                books=bks,
            )
            emit_rep = bridge.emit_verified_candidates(
                [rec_clean, rec_frozen],
                bks,
                market_meta_by_id={
                    "9009001": {
                        "conditionId": "0x9009001",
                        "question": "Highest temperature in Miami KMIA above 82°F on November 16?",
                        "event_title": "Miami KMIA Daily High Nov 16",
                        "endDate": "2026-11-16T23:59:00Z",
                    },
                    "6707503": {"conditionId": "0x6707503", "question": "Disputed KMIA Nov 7"},
                },
                fallback_reconciled_nav_usd=47.38,
                now_ts=1794500000.0,
            )
            self.assertEqual(emit_rep["candidates_emitted_this_cycle"], 1)
            self.assertGreaterEqual(emit_rep["skipped_by_reason"].get("D001_KMIA_QUARANTINED", 0), 1)
            row = json.loads(cand_p.read_text(encoding="utf-8").strip())
            self.assertEqual(row["title"], "Miami KMIA Daily High Nov 16")
            self.assertEqual(row["question"], "Highest temperature in Miami KMIA above 82°F on November 16?")
            self.assertEqual(row["leg_a_strike"], 82.0)
            self.assertEqual(row["k_low"], 82.0)
            self.assertNotEqual(row["k_low"], 100.0)
            self.assertIsNotNone(row["corridor_bps"])

            # Verify colocated live wallet telemetry overlay in _build_segregated_economics_block
            pipe = FullThrottlePipeline(PipelineConfig(output_dir=tdir / "pipe"))
            pipe.harvester_bridge = bridge
            seg = pipe._build_segregated_economics_block([], {})
            col3 = seg["column_3_verified_live_wallet_cash"]
            self.assertAlmostEqual(col3["liquid_pusd_cash_usd"], 207.639598, places=6)
            self.assertAlmostEqual(col3["worst_case_guaranteed_floor_nav_usd"], 263.695298, places=6)


class TestWave3BV8EnginesFixes(unittest.TestCase):
    def test_lp_per_leg_tick_and_negrisk_underround_depth(self) -> None:
        # 1. Per-leg tick size near 0.96 / 0.04 boundary
        y_bk = _v8_book("ty", [(0.950, 50.0)], [(0.970, 50.0)], tick=0.001)
        n_bk = _v8_book("tn", [(0.030, 50.0)], [(0.050, 50.0)], tick=0.001)
        ev_lp = evaluate_lp_reward_and_rebate_market(
            market_id="m_tick",
            condition_id="0xtick",
            yes_book=y_bk,
            no_book=n_bk,
            fee_spec=FeeScheduleSpec(fees_enabled=False, rate=0.0, exponent=1.0),
            daily_pool_usd=50.0,
            rewards_min_size=5.0,
            rewards_max_spread_cents=4.0,
        )
        self.assertIsNotNone(ev_lp)
        assert ev_lp is not None
        self.assertGreater(ev_lp.our_q_min_score, 0.0)

        # 2. NegRisk Underround L2 breakpoint optimizer chooses multi-level size up to profitable ask depth
        outs_und = [
            V8NegRiskOutcomeInput(
                market_id="m1", condition_id="0x1", label="A", yes_token_id="y1", no_token_id="n1",
                yes_book=_v8_book("y1", [(0.25, 20)], [(0.27, 6.0), (0.29, 14.0)]),
                no_book=_v8_book("n1", [(0.68, 20)], [(0.73, 20)]),
                fee_spec=FeeScheduleSpec(fees_enabled=False, rate=0.0, exponent=1.0),
                neg_risk_market_id="0x" + ("1" * 64),
            ),
            V8NegRiskOutcomeInput(
                market_id="m2", condition_id="0x2", label="B", yes_token_id="y2", no_token_id="n2",
                yes_book=_v8_book("y2", [(0.30, 20)], [(0.32, 6.0), (0.33, 14.0)]),
                no_book=_v8_book("n2", [(0.65, 20)], [(0.68, 20)]),
                fee_spec=FeeScheduleSpec(fees_enabled=False, rate=0.0, exponent=1.0),
                neg_risk_market_id="0x" + ("1" * 64),
            ),
            V8NegRiskOutcomeInput(
                market_id="m3", condition_id="0x3", label="C", yes_token_id="y3", no_token_id="n3",
                yes_book=_v8_book("y3", [(0.30, 20)], [(0.32, 6.0), (0.34, 14.0)]),
                no_book=_v8_book("n3", [(0.64, 20)], [(0.68, 20)]),
                fee_spec=FeeScheduleSpec(fees_enabled=False, rate=0.0, exponent=1.0),
                neg_risk_market_id="0x" + ("1" * 64),
            ),
        ]
        # sum(L1 asks)=0.91 (+0.09/sh @ 6 = 0.54), sum(L2 asks)=0.96 (+0.04/sh @ next shares -> total > 0.54 up to budget)
        und = evaluate_closed_negrisk_flash_overround(
            event_id="ev_und",
            outcomes=outs_und,
            max_budget_usd=18.0,
            reconciled_nav_usd=520.0,
            safe_atomic_nr3_available=True,
        )
        self.assertIsNotNone(und)
        assert und is not None
        self.assertEqual(und.arb_type, "NEGRISK_CLOSED_UNDERROUND")
        self.assertGreater(und.optimal_shares, 6.0)
        self.assertGreater(und.executable_net_profit_usd, 0.54)

    def test_structural_scan_blocks_negrisk_cancel_rule_and_created_ts_drift(self) -> None:
        base_fee = FeeScheduleSpec(fees_enabled=False, rate=0.0, exponent=1.0)
        d_early = V8MarketDescriptor(
            event_id="ev_t", market_id="mt1", condition_id="0x1",
            question="Will Acme launch product by November 30, 2026?",
            yes_book=_v8_book("y1", [(0.58, 20)], [(0.60, 20)]),
            no_book=_v8_book("n1", [(0.38, 20)], [(0.40, 20)]),
            fee_spec=base_fee, end_ts=1796083199.0, neg_risk=False, cancel_rule="VOID", created_ts=1794000000.0,
        )
        d_late_bad_nr = V8MarketDescriptor(
            event_id="ev_t", market_id="mt2", condition_id="0x2",
            question="Will Acme launch product by December 31, 2026?",
            yes_book=_v8_book("y2", [(0.30, 20)], [(0.32, 20)]),
            no_book=_v8_book("n2", [(0.66, 20)], [(0.68, 20)]),
            fee_spec=base_fee, end_ts=1798761599.0, neg_risk=True, cancel_rule="VOID", created_ts=1794000000.0,
        )
        d_late_bad_cancel = V8MarketDescriptor(
            event_id="ev_t", market_id="mt2", condition_id="0x2",
            question="Will Acme launch product by December 31, 2026?",
            yes_book=_v8_book("y2", [(0.30, 20)], [(0.32, 20)]),
            no_book=_v8_book("n2", [(0.66, 20)], [(0.68, 20)]),
            fee_spec=base_fee, end_ts=1798761599.0, neg_risk=False, cancel_rule="50_50", created_ts=1794000000.0,
        )
        d_late_bad_created = V8MarketDescriptor(
            event_id="ev_t", market_id="mt2", condition_id="0x2",
            question="Will Acme launch product by December 31, 2026?",
            yes_book=_v8_book("y2", [(0.30, 20)], [(0.32, 20)]),
            no_book=_v8_book("n2", [(0.66, 20)], [(0.68, 20)]),
            fee_spec=base_fee, end_ts=1798761599.0, neg_risk=False, cancel_rule="VOID", created_ts=1794050000.0,
        )
        d_late_ok = V8MarketDescriptor(
            event_id="ev_t", market_id="mt2", condition_id="0x2",
            question="Will Acme launch product by December 31, 2026?",
            yes_book=_v8_book("y2", [(0.30, 20)], [(0.32, 20)]),
            no_book=_v8_book("n2", [(0.66, 20)], [(0.68, 20)]),
            fee_spec=base_fee, end_ts=1798761599.0, neg_risk=False, cancel_rule="VOID", created_ts=1794000100.0,
        )
        self.assertEqual(scan_event_v8_structural_boxes([d_early, d_late_bad_nr], shares=10.0), [])
        self.assertEqual(scan_event_v8_structural_boxes([d_early, d_late_bad_cancel], shares=10.0), [])
        self.assertEqual(scan_event_v8_structural_boxes([d_early, d_late_bad_created], shares=10.0), [])
        self.assertGreaterEqual(len(scan_event_v8_structural_boxes([d_early, d_late_ok], shares=10.0)), 1)


class TestWave4BacktesterAndStageGFixes(unittest.IsolatedAsyncioTestCase):
    def test_compact_l2_recorder_disk_seeding_and_cross_day_pruning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            day1_ms = 1_794_600_000_000  # 2026-11-13 UTC
            day2_ms = day1_ms + 86_400_000
            day3_ms = day2_ms + 86_400_000
            r1 = CompactCandidateL2Recorder(tdir, flush_batch_frames=16, max_daily_bytes=64 * 1024, max_total_bytes=64 * 1024)
            mkts_d1 = [
                NormalizedBinaryMarket(
                    venue="polymarket", market_id=f"md1_{i}", slug=f"s1-{i}", title="Q",
                    category="politics",
                    yes_asks=[OrderLevel(0.45, 50)], no_asks=[OrderLevel(0.45, 50)],
                    yes_bids=[OrderLevel(0.44, 50)], no_bids=[OrderLevel(0.44, 50)],
                    quote_ts_ms=day1_ms + i,
                )
                for i in range(10)
            ]
            r1.observe_markets(mkts_d1, now_ms=day1_ms)
            p1 = r1.flush()
            self.assertIsNotNone(p1)
            assert p1 is not None
            sz1 = p1.stat().st_size

            # Simulate process restart: new instance MUST seed _bytes_written_by_day from p1 on disk
            r2 = CompactCandidateL2Recorder(tdir, flush_batch_frames=16, max_daily_bytes=64 * 1024, max_total_bytes=64 * 1024)
            self.assertEqual(r2._bytes_written_by_day.get(r2._day_key(day1_ms)), sz1)

            # Force > max_total_bytes by artificially seeding day1 + day2 large archive files, then flush day3 -> prunes day1
            d2_path = tdir / f"candidate_l2_{r2._day_key(day2_ms)}.jsonl.gz"
            d2_path.write_bytes(b"0" * (48 * 1024))
            p1.write_bytes(b"0" * (48 * 1024))
            r3 = CompactCandidateL2Recorder(tdir, flush_batch_frames=16, max_daily_bytes=64 * 1024, max_total_bytes=64 * 1024)
            mkts_d3 = [
                NormalizedBinaryMarket(
                    venue="polymarket", market_id=f"md3_{i}", slug=f"s3-{i}", title="Q3",
                    category="politics",
                    yes_asks=[OrderLevel(0.45, 50)], no_asks=[OrderLevel(0.45, 50)],
                    yes_bids=[OrderLevel(0.44, 50)], no_bids=[OrderLevel(0.44, 50)],
                    quote_ts_ms=day3_ms + i,
                )
                for i in range(10)
            ]
            r3.observe_markets(mkts_d3, now_ms=day3_ms)
            p3 = r3.flush()
            self.assertIsNotNone(p3)
            self.assertLessEqual(sum(r3._bytes_written_by_day.values()), 64 * 1024)

    async def test_stage_g_partition_cardinality_and_passive_maker_quantization(self) -> None:
        # 1. Probable Markets: clears undeclared partition_group_id, propagates verified_partition_count
        raw_prob = {
            "id": "prob_1",
            "slug": "prob-slug-1",
            "question": "Team A wins",
            "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["pt1", "pt2"]',
            "negRisk": True,
            "event_id": "ev_prob_9",
            "groupItemTitle": "Team A",
            "outcomePrices": '["0.40", "0.60"]',
        }
        pm_unverified = parse_probable_market(raw_prob)
        self.assertIsNotNone(pm_unverified)
        assert pm_unverified is not None
        self.assertEqual(pm_unverified.partition_group_id, "")
        self.assertEqual(pm_unverified.partition_expected_legs, 0)

        pm_verified = parse_probable_market(raw_prob, verified_partition_count=3)
        self.assertIsNotNone(pm_verified)
        assert pm_verified is not None
        self.assertEqual(pm_verified.partition_group_id, "probable::ev_prob_9")
        self.assertEqual(pm_verified.partition_expected_legs, 3)

        # 2. ForecastEx public CSV without partition_expected_legs clears partition_group_id -> 0 AMBIGUOUS rejections
        fex_summary = "product_id,product_name,product_category\nUHNYC,NYC High Temp,Climate\n"
        fex_prices = (
            "event_contract,subtype,expiration_date,end_price,open_interest\n"
            "UHNYC_20261120_BUCKETA,YES,2026-11-20T23:59:00Z,0.45,100\n"
            "UHNYC_20261120_BUCKETA,NO,2026-11-20T23:59:00Z,0.55,100\n"
            "UHNYC_20261120_BUCKETB,YES,2026-11-20T23:59:00Z,0.45,100\n"
            "UHNYC_20261120_BUCKETB,NO,2026-11-20T23:59:00Z,0.55,100\n"
        )
        fex_mkts, _, _ = ForecastExIBKRConnector.parse_public_portal_csvs(
            summary_csv=fex_summary, prices_csv=fex_prices, now_s=1_794_500_000
        )
        self.assertEqual(len(fex_mkts), 2)
        self.assertTrue(all(m.partition_group_id == "" for m in fex_mkts))
        analyzer = MultiVenueArbitrageAnalyzer(simulator=Level2ExecutionSimulator(), clip_notional_usd=20.0)
        _, fex_rejs = analyzer.scan_multi_leg_complete_baskets(fex_mkts)
        self.assertFalse(any(r.get("reason") == "AMBIGUOUS_OR_UNDECLARED_PARTITION_CARDINALITY" for r in fex_rejs))

        # 3. PolymarketConnector sets partition_expected_legs when non-augmented full sibling list present, clears when augmented
        sibs = [
            {"id": f"pm_{i}", "question": f"Cand {i}", "groupItemTitle": f"Cand {i}", "negRisk": True, "negRiskMarketID": "0xnr", "closed": False}
            for i in range(3)
        ]
        gamma_payload = [
            {
                "id": f"pm_{i}",
                "slug": f"cand-{i}",
                "question": f"Cand {i}?",
                "groupItemTitle": f"Cand {i}",
                "negRisk": True,
                "negRiskMarketID": "0xnr_intact",
                "clobTokenIds": json.dumps([f"yt{i}", f"nt{i}"]),
                "outcomes": '["Yes", "No"]',
                "conditionId": f"0xcond{i}",
                "endDate": "2026-11-25T23:59:00Z",
                "events": [{"slug": "ev-nr-3", "negRisk": True, "negRiskAugmented": False, "markets": sibs}],
            }
            for i in range(3)
        ]
        # Augmented leg should clear partition_group_id
        gamma_payload.append(
            {
                "id": "pm_aug",
                "slug": "aug-other",
                "question": "Cand X?",
                "groupItemTitle": "Cand X",
                "negRisk": True,
                "negRiskAugmented": True,
                "negRiskMarketID": "0xnr_aug",
                "clobTokenIds": '["yta", "nta"]',
                "outcomes": '["Yes", "No"]',
                "conditionId": "0xconda",
                "endDate": "2026-11-25T23:59:00Z",
                "events": [{"slug": "ev-nr-aug", "negRisk": True, "negRiskAugmented": True}],
            }
        )

        async def _mock_requester(url: str, headers: dict, timeout: float):
            if "gamma-api" in url:
                return 200, json.dumps(gamma_payload), {}, 5.0
            if "clob.polymarket.com/book" in url:
                return 200, json.dumps({"bids": [{"price": "0.28", "size": "50"}], "asks": [{"price": "0.30", "size": "50"}]}), {}, 5.0
            if "fee-rate" in url:
                return 200, json.dumps({"fee_rate_bps": 0}), {}, 5.0
            return 404, "{}", {}, 5.0

        transport = ResilientReadOnlyTransport(raw_requester=_mock_requester)
        poly = PolymarketConnector(max_pages=1, max_hydrated_markets=10)
        poly_mkts = await poly.poll_markets(transport, now_ts=1_794_500_000)
        by_mid = {m.market_id: m for m in poly_mkts}
        self.assertEqual(by_mid["pm_0"].partition_group_id, "0xnr_intact")
        self.assertEqual(by_mid["pm_0"].partition_expected_legs, 3)
        self.assertEqual(by_mid["pm_aug"].partition_group_id, "")
        self.assertEqual(by_mid["pm_aug"].partition_expected_legs, 0)

        # 4. Float noise in quantize_price_ceil & PASSIVE_MAKER non-crossing guard (`0.58 - 0.01 = 0.5700000000000001`)
        self.assertEqual(quantize_price_ceil(0.58 - 0.01, 0.01), 0.57)
        self.assertEqual(quantize_price_floor(0.58 - 0.01, 0.01), 0.57)
        mkt_mkr = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="m_mkr",
            slug="m-mkr",
            title="Maker Float Test",
            category="politics",
            yes_asks=[OrderLevel(0.58, 50.0)],
            yes_bids=[OrderLevel(0.55, 40.0), OrderLevel(0.50, 40.0)],
            no_asks=[OrderLevel(0.45, 50.0)],
            no_bids=[OrderLevel(0.42, 40.0)],
            tick_size=0.01,
            lot_size=0.01,
            min_shares=5.0,
        )
        # Resting behind best_bid at 0.50 must include 40.0 shares ahead at 0.55
        res_behind = simulate_leg_l2_fill(
            LegSpec(market=mkt_mkr, side="YES", execution_style="PASSIVE_MAKER", limit_price=0.50),
            requested_shares=10.0,
            observed_trade_through_shares=40.0,
            queue_ahead_fraction=1.0,
        )
        self.assertEqual(res_behind.quantized_limit_price, 0.50)
        self.assertEqual(res_behind.filled_shares, 0.0)
        # Crossing limit 0.59 under PASSIVE_MAKER steps down strictly below 0.58 ask -> 0.57
        res_cap = simulate_leg_l2_fill(
            LegSpec(market=mkt_mkr, side="YES", execution_style="PASSIVE_MAKER", limit_price=0.59),
            requested_shares=10.0,
            observed_trade_through_shares=20.0,
            queue_ahead_fraction=1.0,
        )
        self.assertEqual(res_cap.quantized_limit_price, 0.57)
        self.assertEqual(res_cap.filled_shares, 10.0)


class TestFinding50SportsFixtureAndCancelAsymFixes(unittest.TestCase):
    def test_granada_las_palmas_halftime_draw_and_ufc_fixture_prefix_disambiguation(self) -> None:
        end_iso = "2026-11-16T18:00:00Z"
        start_iso = "2026-11-16T15:15:00Z"
        soccer_events = [
            {
                "id": "1299603",
                "slug": "es2-gra-lpa-2026-11-15-halftime",
                "title": "Granada CF vs. UD Las Palmas - Halftime",
                "tags": ["soccer", "spain", "sports"],
                "negRisk": True,
                "endDate": end_iso,
                "startDate": start_iso,
                "markets": [
                    {
                        "id": "6568020",
                        "question": "Granada CF vs. UD Las Palmas: Draw at halftime?",
                        "groupItemTitle": "Draw",
                        "sportsMarketType": "soccer_halftime_result",
                        "negRisk": True,
                        "conditionId": "0x6568020",
                        "clobTokenIds": '["tdraw_y", "tdraw_n"]',
                        "outcomes": '["Yes", "No"]',
                        "description": (
                            "In this halftime market, if the score is tied after the 1st half (including injury time, "
                            "extra time and penalty shoot-outs are excluded), this market resolves to \"Yes\". "
                            "If the game is canceled, postponed, abandoned, not completed through halftime, or no "
                            "acceptable data is available within 48 hours, this market will resolve to \"Yes\"."
                        ),
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "6568019",
                        "question": "Granada CF vs. UD Las Palmas: Will Granada CF win the 1st half?",
                        "groupItemTitle": "Granada CF",
                        "sportsMarketType": "soccer_halftime_result",
                        "negRisk": True,
                        "conditionId": "0x6568019",
                        "clobTokenIds": '["tgran_ht_y", "tgran_ht_n"]',
                        "outcomes": '["Yes", "No"]',
                        "description": (
                            "Resolves to \"Yes\" if Granada CF is leading at halftime. "
                            "If the game is canceled, postponed, or abandoned before halftime completes, "
                            "this market will resolve to \"No\"."
                        ),
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                ],
            },
            {
                "id": "1303074",
                "slug": "es2-gra-lpa-2026-11-15-more-markets",
                "title": "Granada CF vs. UD Las Palmas - More Markets",
                "tags": ["soccer", "spain", "sports"],
                "negRisk": False,
                "endDate": end_iso,
                "startDate": start_iso,
                "markets": [
                    {
                        "id": "6596499",
                        "question": "Granada CF vs. UD Las Palmas: Granada CF 1st Half O/U 0.5",
                        "groupItemTitle": "Granada CF 1st Half O/U 0.5",
                        "sportsMarketType": "soccer_first_half_team_totals",
                        "line": 0.5,
                        "negRisk": False,
                        "conditionId": "0x6596499",
                        "clobTokenIds": '["tg1h_y", "tg1h_n"]',
                        "outcomes": '["Over", "Under"]',
                        "description": (
                            "Resolves \"Over\" if Granada CF scores 1 or more goals in the 1st half. "
                            "If the game is canceled or abandoned before halftime completes, this market resolves 50-50."
                        ),
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "6596503",
                        "question": "Granada CF vs. UD Las Palmas: UD Las Palmas 1st Half O/U 0.5",
                        "groupItemTitle": "UD Las Palmas 1st Half O/U 0.5",
                        "sportsMarketType": "soccer_first_half_team_totals",
                        "line": 0.5,
                        "negRisk": False,
                        "conditionId": "0x6596503",
                        "clobTokenIds": '["tlp1h_y", "tlp1h_n"]',
                        "outcomes": '["Over", "Under"]',
                        "description": (
                            "Resolves \"Over\" if UD Las Palmas scores 1 or more goals in the 1st half. "
                            "If the game is canceled or abandoned before halftime completes, this market resolves 50-50."
                        ),
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "6596482",
                        "question": "Granada CF vs. UD Las Palmas: 1st Half O/U 0.5",
                        "groupItemTitle": "1st Half O/U 0.5",
                        "sportsMarketType": "first_half_totals",
                        "line": 0.5,
                        "negRisk": False,
                        "conditionId": "0x6596482",
                        "clobTokenIds": '["tm1h_y", "tm1h_n"]',
                        "outcomes": '["Over", "Under"]',
                        "description": (
                            "Resolves \"Over\" if total combined goals in the 1st half is 1 or more. "
                            "If the game is canceled or abandoned before halftime completes, this market resolves 50-50."
                        ),
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                ],
            },
        ]
        canon = normalize_universe_to_canonical_markets(soccer_events)
        by_id = {m.market_id: m for m in canon}
        self.assertEqual(by_id["6568020"].cancel_rule_tag, "CANCEL_RESOLVES_YES")
        self.assertEqual(by_id["6568019"].cancel_rule_tag, "NEGRISK_NO")
        parsed_draw = parse_sports_contract(by_id["6568020"])
        self.assertIsNotNone(parsed_draw)
        self.assertEqual(parsed_draw.market_kind, "SOCCER_DRAW")

        raw_books = {
            "tdraw_y": _raw_book("tdraw_y", [(0.999, 500.0)], [(0.998, 500.0)], "6568020"),
            "tdraw_n": _raw_book("tdraw_n", [(0.001, 500.0)], [], "6568020"),
            "tgran_ht_y": _raw_book("tgran_ht_y", [(0.62, 500.0)], [(0.60, 500.0)], "6568019"),
            "tgran_ht_n": _raw_book("tgran_ht_n", [(0.40, 500.0)], [(0.38, 500.0)], "6568019"),
            "tg1h_y": _raw_book("tg1h_y", [(0.001, 500.0)], [], "6596499"),
            "tg1h_n": _raw_book("tg1h_n", [(0.999, 500.0)], [(0.998, 500.0)], "6596499"),
            "tlp1h_y": _raw_book("tlp1h_y", [(0.001, 500.0)], [], "6596503"),
            "tlp1h_n": _raw_book("tlp1h_n", [(0.999, 500.0)], [(0.998, 500.0)], "6596503"),
            "tm1h_y": _raw_book("tm1h_y", [(0.40, 500.0)], [(0.38, 500.0)], "6596482"),
            "tm1h_n": _raw_book("tm1h_n", [(0.62, 500.0)], [(0.60, 500.0)], "6596482"),
        }
        books = build_instrument_order_books(canon, raw_books)
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=100.0, reconciled_nav_usd=100.0))
        cancel_opps = detect_cancel_asym_boxes_for_markets(canon, books, verifier=ver)
        forbidden_ids = {"6568020", "6596499", "6596503"}
        for op in cancel_opps:
            self.assertFalse(
                forbidden_ids & set(op.market_ids),
                f"Forbidden halftime draw / team-total leaked into cancel_asym: {op.candidate_id} {op.market_ids}",
            )
        valid_pairs = [
            op for op in cancel_opps
            if set(op.market_ids) == {"6568019", "6596482"} and op.opportunity_class in ("CLASS_A", "CLASS_B")
        ]
        self.assertTrue(valid_pairs, "Expected valid 6568019 (NO HT Granada) + 6596482 (YES 1H O0.5) cancel_asym box")
        self.assertEqual(valid_pairs[0].sub_type, "CANCEL_ASYM_HT_NO_1H_O05")
        self.assertEqual(set(valid_pairs[0].instrument_ids), {"tgran_ht_n", "tm1h_y"})

        ufc_events = [
            {
                "id": "ufc_ev_1",
                "slug": "ufc-fighter-a-vs-fighter-b-2026-11-16",
                "title": "Fighter A vs. Fighter B",
                "tags": ["ufc", "mma", "sports"],
                "endDate": end_iso,
                "startDate": start_iso,
                "markets": [
                    {
                        "id": "m_ufc_a",
                        "question": "Fighter A vs. Fighter B: Fighter A Win",
                        "groupItemTitle": "",
                        "conditionId": "0xufca",
                        "clobTokenIds": '["tufca_y", "tufca_n"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "Resolves Yes if Fighter A wins the bout.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "m_ufc_b",
                        "question": "Fighter A vs. Fighter B: Fighter B Win",
                        "groupItemTitle": "",
                        "conditionId": "0xufcb",
                        "clobTokenIds": '["tufcb_y", "tufcb_n"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "Resolves Yes if Fighter B wins the bout.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "m_ufc_ko_b",
                        "question": "Fighter A vs. Fighter B: Fighter B wins by KO/TKO",
                        "groupItemTitle": "",
                        "conditionId": "0xufckob",
                        "clobTokenIds": '["tufckob_y", "tufckob_n"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "Resolves Yes if Fighter B wins by KO/TKO.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                ],
            }
        ]
        ufc_canon = normalize_universe_to_canonical_markets(ufc_events)
        ufc_raw_books = {
            "tufca_y": _raw_book("tufca_y", [(0.36, 500.0)], [(0.34, 500.0)], "m_ufc_a"),
            "tufca_n": _raw_book("tufca_n", [(0.65, 500.0)], [(0.63, 500.0)], "m_ufc_a"),
            "tufcb_y": _raw_book("tufcb_y", [(0.31, 500.0)], [(0.29, 500.0)], "m_ufc_b"),
            "tufcb_n": _raw_book("tufcb_n", [(0.70, 500.0)], [(0.68, 500.0)], "m_ufc_b"),
            "tufckob_y": _raw_book("tufckob_y", [(0.25, 500.0)], [(0.23, 500.0)], "m_ufc_ko_b"),
            "tufckob_n": _raw_book("tufckob_n", [(0.76, 500.0)], [(0.74, 500.0)], "m_ufc_ko_b"),
        }
        ufc_books = build_instrument_order_books(ufc_canon, ufc_raw_books)
        ufc_opps = detect_ufc_polytopes_for_markets(ufc_canon, ufc_books, verifier=ver)
        ko_opps = [op for op in ufc_opps if "m_ufc_ko_b" in op.market_ids]
        self.assertTrue(ko_opps, "Expected UFC KO/TKO polytope pairing m_ufc_ko_b with m_ufc_b")
        for op in ko_opps:
            self.assertNotIn("m_ufc_a", op.market_ids, f"UFC fixture prefix leaked Fighter A into {op.market_ids}")
            self.assertIn("m_ufc_b", op.market_ids)

    def test_inline_ufc_subject_vs_opponent_and_unquoted_cancel_sentences(self) -> None:
        end_iso = "2026-11-16T18:00:00Z"
        start_iso = "2026-11-16T15:15:00Z"
        # 1. Unquoted cancel-YES sentences on negRisk=True MUST still yield CANCEL_RESOLVES_YES (not NEGRISK_NO)
        unquoted_events = [
            {
                "id": "ev_unquoted_1",
                "slug": "unquoted-cancel-yes-a",
                "title": "Unquoted cancel test",
                "negRisk": True,
                "endDate": end_iso,
                "markets": [
                    {
                        "id": "m_uq_1",
                        "question": "Resolves to No. If canceled, resolves to Yes?",
                        "groupItemTitle": "Draw",
                        "negRisk": True,
                        "conditionId": "0xuq1",
                        "clobTokenIds": '["uq1y", "uq1n"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "In regulation, resolves to No. If canceled, resolves to Yes.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "m_uq_2",
                        "question": "Draw at halftime?",
                        "groupItemTitle": "Draw",
                        "negRisk": True,
                        "conditionId": "0xuq2",
                        "clobTokenIds": '["uq2y", "uq2n"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "If canceled, resolves to Yes. Otherwise resolves to No.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                ],
            }
        ]
        uq_canon = {m.market_id: m for m in normalize_universe_to_canonical_markets(unquoted_events)}
        self.assertEqual(uq_canon["m_uq_1"].cancel_rule_tag, "CANCEL_RESOLVES_YES")
        self.assertEqual(uq_canon["m_uq_2"].cancel_rule_tag, "CANCEL_RESOLVES_YES")

        # 2. Inline "<Subject> win ... vs <Opponent>" UFC phrasing (UFC 320 regression from #61)
        ufc_inline_events = [
            {
                "id": "ev_ufc_320",
                "slug": "ufc-320-pereira-ankalaev",
                "title": "UFC 320: Pereira vs Ankalaev",
                "tags": ["ufc", "mma"],
                "endDate": end_iso,
                "startDate": start_iso,
                "markets": [
                    {
                        "id": "u_m1",
                        "question": "UFC 320: Will Alex Pereira win by KO/TKO or Submission vs Magomed Ankalaev?",
                        "groupItemTitle": "",
                        "conditionId": "0xu1",
                        "clobTokenIds": '["uy1", "un1"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "Official UFC result after full scheduled rounds.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "u_m2",
                        "question": "UFC 320: Will Alex Pereira vs Magomed Ankalaev go the distance?",
                        "groupItemTitle": "",
                        "conditionId": "0xu2",
                        "clobTokenIds": '["uy2", "un2"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "Official UFC result after full scheduled rounds.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "u_m3",
                        "question": "UFC 320: Will Alex Pereira win vs Magomed Ankalaev?",
                        "groupItemTitle": "",
                        "conditionId": "0xu3",
                        "clobTokenIds": '["uy3", "un3"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "Official UFC result after full scheduled rounds.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                    {
                        "id": "u_m_sym_ko",
                        "question": "UFC 320: Will Alex Pereira vs Magomed Ankalaev end by KO/TKO?",
                        "groupItemTitle": "",
                        "conditionId": "0xusymko",
                        "clobTokenIds": '["usym_y", "usym_n"]',
                        "outcomes": '["Yes", "No"]',
                        "description": "Official UFC result after full scheduled rounds.",
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "endDate": end_iso,
                    },
                ],
            }
        ]
        ufc_canon = normalize_universe_to_canonical_markets(ufc_inline_events)
        raw_books = {
            "uy1": _raw_book("uy1", [(0.55, 100.0)], [(0.50, 100.0)], "u_m1"),
            "un1": _raw_book("un1", [(0.45, 100.0)], [(0.40, 100.0)], "u_m1"),
            "uy2": _raw_book("uy2", [(0.55, 100.0)], [(0.50, 100.0)], "u_m2"),
            "un2": _raw_book("un2", [(0.45, 100.0)], [(0.40, 100.0)], "u_m2"),
            "uy3": _raw_book("uy3", [(0.35, 100.0)], [(0.30, 100.0)], "u_m3"),
            "un3": _raw_book("un3", [(0.65, 100.0)], [(0.60, 100.0)], "u_m3"),
            "usym_y": _raw_book("usym_y", [(0.70, 100.0)], [(0.68, 100.0)], "u_m_sym_ko"),
            "usym_n": _raw_book("usym_n", [(0.05, 100.0)], [(0.04, 100.0)], "u_m_sym_ko"),
        }
        books = build_instrument_order_books(ufc_canon, raw_books)
        ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=100.0, reconciled_nav_usd=100.0))
        opps = detect_ufc_polytopes_for_markets(ufc_canon, books, verifier=ver)
        sub_types = {op.sub_type: op for op in opps}
        self.assertIn("UFC_KO_SUB_DISJOINT_FGD", sub_types)
        self.assertEqual(set(sub_types["UFC_KO_SUB_DISJOINT_FGD"].market_ids), {"u_m1", "u_m2"})
        self.assertEqual(sub_types["UFC_KO_SUB_DISJOINT_FGD"].opportunity_class, "CLASS_B")
        self.assertIn("UFC_METHOD_IMPLIES_FIGHTER_WIN", sub_types)
        self.assertEqual(set(sub_types["UFC_METHOD_IMPLIES_FIGHTER_WIN"].market_ids), {"u_m1", "u_m3"})
        # Symmetric "<A> vs <B> end by KO/TKO?" must NOT be misassigned to Pereira (`pair[0]`)
        self.assertFalse(
            any("u_m_sym_ko" in op.market_ids for op in opps),
            f"Symmetric fight-ends-by-KO wrongly paired with Pereira: {[(o.sub_type, o.market_ids) for o in opps]}",
        )


if __name__ == "__main__":
    unittest.main()
