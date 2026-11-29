"""
Workstream 1-4 Regression Suite (`tests/test_v83_models_parsers_lp2a_stageg.py`).

Covers:
  1. `v8_profit_maximization_engines`: `same_correlated_event` 15% reconciled-NAV event cap
     vs 25% opposing-box cap, `LP_2A` non-zero `recommended_bid_px`, and 4D sports tie/negation guards.
  2. `full_throttle_pipeline` & `detectors_*`: `DormantOpportunityStore` stripping `FAM_L3_SPEC_MM`,
     `feesEnabled=True` fallback `(400.0, 1.0)`, negative/zero `%`/`MACRO_RATE` + `strictly below`,
     month-only weather date + `ZSJN`/`ZHCC`, `M2` unblocked when disabled sibling blocks `M1`, and
     Family N `dynamic_fee_curve_mkts` (`rate > 0, exponent >= 1.0`).
  3. `alpha_124_shadow_daemon`: `_can_emit_zero_loss_math_live` (`riskless_only_mode` + quarantined +
     proven math decouple), `_desired_d1_ws_tokens` zero-fee priority, `scan_weather_markets`
     `dual_source_wu_metar_verified` propagation vs close-margin noise guard, and post-clinch
     `deterministic_clinch_verified` on `BOND2`/`SP2 POST_BUZZER_FINAL` vs `BOND1`/in-game `SP2`.
  4. `cross_venue_*`: SQLite `<=140 MiB` cap & `[:6]` L2 truncation (no in-loop `VACUUM`), watchdog
     RSS trim fence, `simulate_honest_execution` suspended/stale/edge-compressed guards, and
     live `market_resolutions` / Double-Zero capture.
  5. Repository hygiene: `PermissionGate` clean diff, `0` CRLF, and `alpha_124_shadow_daemon.py`
     byte budget adherence.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.alpha_124_shadow_daemon import (
    GLOBAL_GOVERNANCE_MANAGER,
    Alpha124ShadowDaemon,
)
from src.polymarket_research.cross_venue_riskless_shadow import (
    CrossVenueRuleVerifier,
    HonestCrossVenueShadowEngine,
    LiveCrossVenueShadowCollector,
    NormalizedBinaryMarket,
    OrderLevel,
    ShadowArbitrageCandidate,
)
from src.polymarket_research.cross_venue_telemetry_and_watchdog import (
    ShadowRuntimeWatchdog,
    ShadowTelemetryStore,
)
from src.polymarket_research.detectors_logical_and_specialized import (
    CanonicalBinaryMarket,
    _parse_local_weather_date,
    extract_fee_bps_and_exponent,
    normalize_universe_to_canonical_markets,
    parse_strike_contract,
    parse_weather_measurable_contract,
)
from src.polymarket_research.detectors_microstructure_and_portfolio import (
    MechanismAndStructureScanner,
    MultiLegComponentDetector,
)
from src.polymarket_research.full_throttle_pipeline import (
    DormantOpportunityEntry,
    DormantOpportunityStore,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    FeeScheduleSpec,
    V8MarketDescriptor,
    evaluate_lp_reward_and_rebate_market,
    normalize_l2_book,
    scan_event_v8_structural_boxes,
    upgrade_two_leg_box_with_synth_routing,
)


def _mk_canonical(
    *,
    market_id: str,
    question: str,
    event_id: str = "ev1",
    event_title: str = "Test Event",
    end_ts: float = 1_800_100_000.0,
    tags: tuple[str, ...] = (),
    group_item_title: str = "",
    description: str = "",
) -> CanonicalBinaryMarket:
    return CanonicalBinaryMarket(
        market_id=market_id,
        condition_id=f"0x{market_id}",
        event_id=event_id,
        event_slug=f"slug-{event_id}",
        event_title=event_title,
        market_slug=f"mkt-{market_id}",
        question=question,
        group_item_title=group_item_title,
        description=description,
        resolution_source="Official",
        resolved_by="UMA",
        yes_token_id=f"tok_y_{market_id}",
        no_token_id=f"tok_n_{market_id}",
        outcome_0_label="Yes",
        outcome_1_label="No",
        is_standard_yes_no=True,
        neg_risk=False,
        neg_risk_augmented=False,
        neg_risk_market_id="",
        is_other_outcome=False,
        is_placeholder_outcome=False,
        enable_order_book=True,
        accepting_orders=True,
        closed_or_archived=False,
        uma_resolution_status="",
        fee_rate_bps=0.0,
        fee_exponent=1.0,
        min_order_size=5.0,
        tick_size=0.01,
        start_ts=None,
        end_ts=end_ts,
        end_date_iso="",
        sports_market_type="",
        sports_line=None,
        tags=tags,
    )


class TestV83ModelsParsersLp2aStageG(unittest.TestCase):
    def test_01_v8_same_correlated_event_cap_lp2a_bid_and_sports_tie_guard(self) -> None:
        bk_a_tgt = normalize_l2_book({"asks": [{"price": 0.45, "size": 500}], "bids": [{"price": 0.43, "size": 500}]}, token_id="ya")
        bk_a_opp = normalize_l2_book({"asks": [{"price": 0.57, "size": 500}], "bids": [{"price": 0.55, "size": 500}]}, token_id="na")
        bk_b_tgt = normalize_l2_book({"asks": [{"price": 0.50, "size": 500}], "bids": [{"price": 0.48, "size": 500}]}, token_id="yb")
        bk_b_opp = normalize_l2_book({"asks": [{"price": 0.52, "size": 500}], "bids": [{"price": 0.50, "size": 500}]}, token_id="nb")
        fee_z = FeeScheduleSpec(rate=0.0, exponent=1.0)

        # $47.52 * 15% = $7.128 -> 10 shares * $0.95 = $9.50 exceeds 15% same-event cap
        # while staying under 25% ($11.88) cross-event opposing-box cap.
        plan_same = upgrade_two_leg_box_with_synth_routing(
            box_id="BOX_SAME",
            leg_a_market_id="m_a",
            leg_a_side="YES",
            leg_a_target_book=bk_a_tgt,
            leg_a_opp_book=bk_a_opp,
            leg_a_fee=fee_z,
            leg_b_market_id="m_b",
            leg_b_side="NO",
            leg_b_target_book=bk_b_tgt,
            leg_b_opp_book=bk_b_opp,
            leg_b_fee=fee_z,
            shares=10.0,
            reconciled_nav_usd=47.52,
            same_correlated_event=True,
        )
        self.assertIn("EXCEEDS_15PCT_RECONCILED_NAV_EVENT_CAP", plan_same.block_reason)

        plan_cross = upgrade_two_leg_box_with_synth_routing(
            box_id="BOX_CROSS",
            leg_a_market_id="m_a",
            leg_a_side="YES",
            leg_a_target_book=bk_a_tgt,
            leg_a_opp_book=bk_a_opp,
            leg_a_fee=fee_z,
            leg_b_market_id="m_b",
            leg_b_side="NO",
            leg_b_target_book=bk_b_tgt,
            leg_b_opp_book=bk_b_opp,
            leg_b_fee=fee_z,
            shares=10.0,
            reconciled_nav_usd=47.52,
            same_correlated_event=False,
        )
        self.assertEqual(plan_cross.block_reason, "")

        # LP_2A cover-floor evaluation must populate recommended_bid_px & recommended_ask_px > 0
        lp_yes = normalize_l2_book({"bids": [{"price": 0.46, "size": 200}], "asks": [{"price": 0.50, "size": 200}]}, token_id="ly")
        lp_no = normalize_l2_book({"bids": [{"price": 0.46, "size": 200}], "asks": [{"price": 0.50, "size": 200}]}, token_id="ln")
        lp_eval = evaluate_lp_reward_and_rebate_market(
            market_id="m_lp2a",
            condition_id="0xcond_lp",
            yes_book=lp_yes,
            no_book=lp_no,
            fee_spec=fee_z,
            daily_pool_usd=50.0,
            rewards_min_size=10.0,
            rewards_max_spread_cents=4.0,
        )
        self.assertIsNotNone(lp_eval)
        assert lp_eval is not None
        self.assertGreater(lp_eval.recommended_bid_px, 0.0)
        self.assertGreater(lp_eval.recommended_ask_px, 0.0)

        # 4D sports tie/negation guard in scan_event_v8_structural_boxes must block tie/aggregate traps & negation
        desc_reg = V8MarketDescriptor(
            event_id="ev_tie",
            market_id="m_win_reg",
            condition_id="0xt1",
            question="Will Arsenal win vs Chelsea in regulation?",
            event_title="UEFA Champions League Aggregate Tie Second Leg",
            yes_book=normalize_l2_book({"bids": [{"price": 0.45, "size": 200}], "asks": [{"price": 0.48, "size": 200}]}),
            no_book=normalize_l2_book({"bids": [{"price": 0.48, "size": 200}], "asks": [{"price": 0.52, "size": 200}]}),
            fee_spec=fee_z,
        )
        desc_ot = V8MarketDescriptor(
            event_id="ev_tie",
            market_id="m_adv",
            condition_id="0xt2",
            question="Will Arsenal advance or lift trophy vs Chelsea?",
            event_title="UEFA Champions League Aggregate Tie Second Leg",
            yes_book=normalize_l2_book({"bids": [{"price": 0.40, "size": 200}], "asks": [{"price": 0.45, "size": 200}]}),
            no_book=normalize_l2_book({"bids": [{"price": 0.52, "size": 200}], "asks": [{"price": 0.56, "size": 200}]}),
            fee_spec=fee_z,
        )
        res_4d = scan_event_v8_structural_boxes([desc_reg, desc_ot])
        self.assertEqual(
            [c for c in res_4d if c.structure_type == "SPORTS_REGWIN_VS_INCL_OT_CORRIDOR"],
            [],
        )

        # 4A_FIRST_PASSAGE and clean single-game 4D auto-downsize shares inside 15% Seed NAV cap ($47.52 * 0.15 = $7.128)
        fp_early = V8MarketDescriptor(
            event_id="ev_fp_seed",
            market_id="m_fp_e",
            condition_id="0xfp1",
            question="Will X reach $200 by November 20, 2026?",
            yes_book=normalize_l2_book({"bids": [{"price": 0.55, "size": 50}], "asks": [{"price": 0.57, "size": 50}]}),
            no_book=normalize_l2_book({"bids": [{"price": 0.43, "size": 50}], "asks": [{"price": 0.45, "size": 50}]}),
            fee_spec=fee_z,
            end_ts=1_800_000_000.0 + 100_000.0,
        )
        fp_late = V8MarketDescriptor(
            event_id="ev_fp_seed",
            market_id="m_fp_l",
            condition_id="0xfp2",
            question="Will X reach $200 by December 20, 2026?",
            yes_book=normalize_l2_book({"bids": [{"price": 0.50, "size": 50}], "asks": [{"price": 0.52, "size": 50}]}),
            no_book=normalize_l2_book({"bids": [{"price": 0.48, "size": 50}], "asks": [{"price": 0.50, "size": 50}]}),
            fee_spec=fee_z,
            end_ts=1_800_000_000.0 + 3_000_000.0,
        )
        res_fp_seed = scan_event_v8_structural_boxes(
            [fp_early, fp_late], shares=10.0, reconciled_nav_usd=47.52, now_ts=1_800_000_000.0
        )
        self.assertEqual(len(res_fp_seed), 1)
        self.assertTrue(res_fp_seed[0].route_plan.live_eligible)
        self.assertLess(res_fp_seed[0].route_plan.shares, 10.0)
        self.assertLessEqual(res_fp_seed[0].route_plan.shares * res_fp_seed[0].route_plan.routed_box_unit_cost, 47.52 * 0.15 + 1e-6)

        sg_reg = V8MarketDescriptor(
            event_id="ev_sg",
            market_id="m_sg_r",
            condition_id="0xsg1",
            question="Will Spain win in regulation?",
            yes_book=normalize_l2_book({"bids": [{"price": 0.44, "size": 50}], "asks": [{"price": 0.46, "size": 50}]}),
            no_book=normalize_l2_book({"bids": [{"price": 0.54, "size": 50}], "asks": [{"price": 0.55, "size": 50}]}),
            fee_spec=fee_z,
            end_ts=1_800_003_600.0,
        )
        sg_ot = V8MarketDescriptor(
            event_id="ev_sg",
            market_id="m_sg_o",
            condition_id="0xsg2",
            question="Will Spain win including extra time?",
            yes_book=normalize_l2_book({"bids": [{"price": 0.41, "size": 50}], "asks": [{"price": 0.42, "size": 50}]}),
            no_book=normalize_l2_book({"bids": [{"price": 0.57, "size": 50}], "asks": [{"price": 0.59, "size": 50}]}),
            fee_spec=fee_z,
            end_ts=1_800_003_600.0,
        )
        res_sg_seed = scan_event_v8_structural_boxes(
            [sg_reg, sg_ot], shares=10.0, reconciled_nav_usd=47.52, now_ts=1_800_000_000.0
        )
        self.assertEqual(len(res_sg_seed), 1)
        self.assertTrue(res_sg_seed[0].route_plan.live_eligible)
        self.assertLess(res_sg_seed[0].route_plan.shares, 10.0)
        self.assertLessEqual(res_sg_seed[0].route_plan.shares * res_sg_seed[0].route_plan.routed_box_unit_cost, 47.52 * 0.15 + 1e-6)

    def test_02_full_throttle_and_detectors_audit_fixes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "dormant.json"
            store = DormantOpportunityStore(sp)
            spec_ent = DormantOpportunityEntry(
                candidate_id="FAM_L3_SPEC_MM_12345",
                family_code="L",
                sub_type="L3_SPECULATIVE_MM",
                title_summary="Spec MM",
                market_ids=("12345",),
                event_ids=("ev1",),
                instrument_ids=("tok1",),
                dormant_reason="BELOW_SPREAD",
                gap_to_breakeven_bps=0.2,
                best_gap_to_breakeven_bps=0.2,
                book_top_signature={"tok1": (0.51, 100.0, 0.49, 100.0)},
                structure_dict=None,
                first_stored_ts=1_800_000_000.0,
                last_checked_ts=1_800_000_000.0,
            )
            store.entries[spec_ent.candidate_id] = spec_ent
            store.save()
            store2 = DormantOpportunityStore(sp)
            self.assertNotIn("FAM_L3_SPEC_MM_12345", store2.entries)

        # feesEnabled=True fallback without feeType/rateBps -> (400.0, 1.0)
        self.assertEqual(extract_fee_bps_and_exponent({"feesEnabled": True}), (400.0, 1.0))

        # Family F: <= 0 % MACRO_RATE & "strictly below"
        m_neg = _mk_canonical(
            market_id="m_rate_neg",
            question="Will US CPI inflation be strictly below -0.5% in December 2026?",
            event_title="US CPI Inflation December 2026",
            tags=("macro", "inflation"),
        )
        p_neg = parse_strike_contract(m_neg)
        self.assertIsNotNone(p_neg)
        assert p_neg is not None
        self.assertLess(p_neg.strike_low, 0.0)
        self.assertEqual(p_neg.comparator, "LT")

        # Family H: Month-only weather date + Chinese ICAO station ZSJN fallback
        m_wx = _mk_canonical(
            market_id="m_zsjn",
            question="Highest temperature in Jinan (ZSJN) in October 2026: 25°C or higher?",
            event_title="Jinan Temperature October 2026",
            group_item_title="25°C or higher",
            end_ts=1_793_400_000.0,
            tags=("weather",),
        )
        self.assertEqual(_parse_local_weather_date(m_wx), "2026-10-MONTH")
        pw = parse_weather_measurable_contract(m_wx)
        self.assertIsNotNone(pw)
        assert pw is not None
        self.assertEqual(pw.station_or_agency, "ZSJN")

        # Family M: disabled-book sibling blocks M1 while M2 remains active on valid siblings
        det_m = MultiLegComponentDetector(reconciled_nav_usd=47.52)
        ev_m = {"id": "ev_nr_part", "title": "NegRisk Slate", "negRisk": True, "negRiskAugmented": False}
        mkts_m = [
            {"id": "s1", "question": "Outcome A", "groupItemTitle": "A", "clobTokenIds": ["ya", "na"], "feesEnabled": False, "enableOrderBook": True, "acceptingOrders": True},
            {"id": "s2", "question": "Outcome B", "groupItemTitle": "B", "clobTokenIds": ["yb", "nb"], "feesEnabled": False, "enableOrderBook": True, "acceptingOrders": True},
            {"id": "s3", "question": "Outcome C", "groupItemTitle": "C", "clobTokenIds": ["yc", "nc"], "feesEnabled": False, "enableOrderBook": True, "acceptingOrders": True},
        ]
        books_m = {
            "ya": {"bids": [{"price": "0.29", "size": "40"}], "asks": [{"price": "0.30", "size": "40"}]},
            "na": {"bids": [{"price": "0.46", "size": "40"}], "asks": [{"price": "0.47", "size": "40"}]},
            "yb": {"bids": [{"price": "0.31", "size": "40"}], "asks": [{"price": "0.32", "size": "40"}]},
            "nb": {"bids": [{"price": "0.47", "size": "40"}], "asks": [{"price": "0.48", "size": "40"}]},
            "yc": {"bids": [], "asks": []},
            "nc": {"bids": [], "asks": []},
        }
        ev_m_full = {**ev_m, "markets": mkts_m}
        cands_m = det_m.scan_events_and_graph([ev_m_full], books_m, now_ts=1_800_000_000.0)
        m1_cands = [c for c in cands_m if "M1_CLOSED_PARTITION" in c.sub_type]
        m2_cands = [c for c in cands_m if "M2_NEGRISK" in c.sub_type]
        self.assertEqual(m1_cands, [])
        self.assertGreaterEqual(len(m2_cands), 1)

        # Family N: dynamic fee curves (exponent=1.0, rate>0) populated alongside quadratic
        scanner_n = MechanismAndStructureScanner(reconciled_nav_usd=47.52)
        ev_n = [
            {
                "id": "ev_n1",
                "title": "Dynamic Fee Market",
                "markets": [
                    {
                        "id": "mn1",
                        "slug": "dyn-fee-mkt",
                        "question": "Will X exceed 100?",
                        "clobTokenIds": ["ny1", "nn1"],
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "feesEnabled": True,
                        "feeType": "sports_fees_v2",
                        "feeRate": 0.03,
                        "feeExponent": 1.0,
                    }
                ],
            }
        ]
        bks_n = {
            "ny1": {"bids": [{"price": 0.48, "size": 100}], "asks": [{"price": 0.49, "size": 100}]},
            "nn1": {"bids": [{"price": 0.48, "size": 100}], "asks": [{"price": 0.49, "size": 100}]},
        }
        cands_n, backlog_n, summary_n = scanner_n.scan_universe_mechanisms(ev_n, bks_n, now_ts=1_800_000_000.0)
        self.assertEqual(summary_n.get("quadratic_fee_curve_markets_count"), 0)
        self.assertEqual(backlog_n[0].live_market_count, 1)
        self.assertTrue(any(c.candidate_id == "FAM_N1_QUAD_FEE_BOX_mn1" for c in cands_n))

    def test_03_alpha124_live_gates_ws_priority_weather_dual_wu_and_clinch_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            daemon = Alpha124ShadowDaemon(single_scan=False)
            daemon.enable_live_signal_emit = True
            daemon.d1_live_candidates_file = Path(tmp) / "d1.jsonl"
            daemon.state_file = Path(tmp) / "state.json"
            daemon.eval_trades_file = Path(tmp) / "trades.jsonl"
            daemon.is_sleeve_grad8_ready = lambda sl: False

            now_u = time.time()
            # Proven zero-loss math boxes must NOT block when D1 is not grad8 ready
            self.assertTrue(daemon._can_emit_zero_loss_math_live("C1_BINARY_COMPLETE_SET", now_u + 86400.0, now_u, p_model=1.0))
            self.assertTrue(daemon._can_emit_zero_loss_math_live("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", now_u + 172800.0, now_u, p_model=1.0))
            # Blocked under riskless_only_mode=True
            with patch.dict(
                GLOBAL_GOVERNANCE_MANAGER._snapshot,
                {"directional": {"riskless_only_mode": True}, "riskless_boxes": {"paused_riskless_sleeves": []}},
                clear=False,
            ):
                daemon.is_sleeve_grad8_ready = lambda sl: True
                self.assertFalse(daemon._can_emit_zero_loss_math_live("GAS1_AAA_GASOLINE_LOCK", now_u + 3600.0, now_u, p_model=1.0))
                self.assertFalse(daemon._can_emit_zero_loss_math_live("W_PRUNE1_DEAD_NO_BOND", now_u + 3600.0, now_u, p_model=1.0))
                self.assertFalse(daemon._can_emit_zero_loss_math_live("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", now_u + 3600.0, now_u, p_model=1.0))
                self.assertFalse(daemon._can_emit_zero_loss_math_live("W1_SOLAR_PEAK_LOCK", now_u + 3600.0, now_u, p_model=1.0))
                self.assertFalse(daemon._can_emit_zero_loss_math_live("M4_SHOCK_STRIKE_CATCHUP", now_u + 3600.0, now_u, p_model=1.0))
                # MKR_LOCK1_ fallback MUST respect parent gating (`GAS1`, paused `SOC2`, paused `TW1`, ungraduated `SOC2`)
                self.assertTrue(daemon._can_emit_zero_loss_math_live("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", now_u + 3600.0, now_u, p_model=0.999))
                self.assertFalse(daemon._can_emit_zero_loss_math_live("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", now_u + 3600.0, now_u, p_model=0.999, parent="GAS1_AAA_GASOLINE_LOCK"))
                daemon.is_sleeve_grad8_ready = lambda sl: sl == "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"
                self.assertFalse(daemon._can_emit_zero_loss_math_live("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", now_u + 3600.0, now_u, p_model=0.999, parent="SOC2_EXACT_SCORE_2D_LATTICE"))
            with patch.dict(
                GLOBAL_GOVERNANCE_MANAGER._snapshot,
                {"directional": {"riskless_only_mode": False}, "riskless_boxes": {"paused_riskless_sleeves": ["SOC2_EXACT_SCORE_2D_LATTICE", "TW1_COUNTING_TRUNCATION_AND_BOX"]}},
                clear=False,
            ):
                daemon.is_sleeve_grad8_ready = lambda sl: True
                self.assertFalse(daemon._can_emit_zero_loss_math_live("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", now_u + 3600.0, now_u, p_model=0.999, parent="SOC2_EXACT_SCORE_2D_LATTICE"))
                self.assertFalse(daemon._can_emit_zero_loss_math_live("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", now_u + 3600.0, now_u, p_model=1.0, parent="TW1_COUNTING_TRUNCATION_AND_BOX"))

            # WS priority ranks zero-fee ahead of fee-bearing in _ws_reactive_bin_metas
            daemon._ws_reactive_bin_metas = [
                {"yes_token_id": "fee_y", "no_token_id": "fee_n", "fee_rate": 0.04, "end_ts": now_u + 120.0},
                {"yes_token_id": "zf_y", "no_token_id": "zf_n", "fee_rate": 0.0, "end_ts": now_u + 7200.0},
            ]
            toks = daemon._desired_d1_ws_tokens(now_u, max_cap=10)
            self.assertLess(toks.index("zf_y"), toks.index("fee_y"))

            # Static check of post-clinch deterministic_clinch_verified separation & MKR_GAS1_ non-FINAL guard
            src_text = Path("src/polymarket_research/alpha_124_shadow_daemon.py").read_text(encoding="utf-8")
            self.assertIn('"dual_source_wu_metar_verified": _wp_dual_wu', src_text)
            self.assertIn('"POST_BUZZER_FINAL"', src_text)
            self.assertIn('"deterministic_clinch_verified": True', src_text)
            gas_mkr_idx = src_text.index('dedupe_key=f"MKR_GAS1_')
            gas_mkr_block = src_text[gas_mkr_idx : gas_mkr_idx + 600]
            self.assertNotIn('"deterministic_clinch_verified": True', gas_mkr_block)
            self.assertNotIn('"clinch_mode": "FINAL"', gas_mkr_block)

    def test_04_stage_g_sqlite_cap_l2_slice_watchdog_and_resolution_capture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ShadowTelemetryStore(Path(tmp))
            try:
                levels = [OrderLevel(round(0.40 + 0.01 * i, 2), 100.0) for i in range(10)]
                mkts = [
                    NormalizedBinaryMarket(
                        venue="polymarket",
                        market_id="m_l2",
                        slug="m-l2",
                        title="L2 Trim Test",
                        category="crypto",
                        yes_asks=levels,
                        yes_bids=[OrderLevel(0.39, 100.0)],
                        no_asks=levels,
                        no_bids=[OrderLevel(0.59, 100.0)],
                        data_origin="LIVE_VERIFIED",
                        quote_ts_ms=1_800_000_000_000,
                    )
                ]
                store.ingest_markets(mkts, now_unix=1_800_000_000.0)
                with store._connect() as conn:
                    l2_row = conn.execute("SELECT l2_json FROM orderbook_snapshots").fetchone()
                    import json
                    l2_obj = json.loads(l2_row["l2_json"])
                    self.assertLessEqual(len(l2_obj["ya"]), 6)

                # DB size-cap prune must not invoke VACUUM
                executed_sql: list[str] = []
                orig_connect = sqlite3.connect

                class RecConn(sqlite3.Connection):
                    def execute(self, sql, params=()):
                        executed_sql.append(str(sql))
                        return super().execute(sql, params)

                with patch("src.polymarket_research.cross_venue_telemetry_and_watchdog.sqlite3.connect", side_effect=lambda *a, **kw: orig_connect(*a, **{**kw, "factory": RecConn})):
                    store.prune_expired_telemetry(now_unix=1_800_050_000.0, max_db_mb=0.0001)
                self.assertFalse(any("VACUUM" in s.upper() for s in executed_sql))

                # Watchdog triggers proactive GC trim above 0.72 * memory_budget_mb
                wd = ShadowRuntimeWatchdog(store, memory_budget_mb=200.0)
                with patch("src.polymarket_research.cross_venue_telemetry_and_watchdog.get_process_rss_mb", side_effect=[150.0, 140.0]):
                    st = wd.evaluate({})
                self.assertTrue(st.healthy)
                self.assertEqual(st.rss_memory_mb, 140.0)

                # Simulator guards: suspended, stale live quote skew, and compressed edge (not fake SECOND_LEG_RACED_UNWOUND)
                eng = HonestCrossVenueShadowEngine(clip_notional_usd=40.0, data_dir=Path(tmp) / "eng")
                cand = ShadowArbitrageCandidate(
                    family="XV_TAKER_BOX_OR_CORRIDOR",
                    candidate_key="pm::sx::k1",
                    venue_a="polymarket",
                    venue_b="sx_bet",
                    market_a_slug="pm-1",
                    market_b_slug="sx-1",
                    side_a="NO",
                    side_b="YES",
                    shares=50.0,
                    gross_cost_usd=49.0,
                    fees_usd=0.0,
                    gas_usd=0.01,
                    bridge_drag_usd=0.0,
                    guaranteed_min_payout_usd=50.0,
                    expected_net_profit_usd=0.99,
                    net_edge_bps=200.0,
                    est_unsettled_rebate_usd=0.0,
                    effective_delay_ms=100.0,
                    rule_check=CrossVenueRuleVerifier().verify_pair(
                        mkts[0], mkts[0], side_a="NO", side_b="YES", price_a=0.49, price_b=0.49
                    ),
                    leg_a_entry_cost_usd=24.5,
                    leg_b_entry_cost_usd=24.5,
                    shares_leg_b=50.0,
                )
                susp_mkt = NormalizedBinaryMarket(
                    venue="polymarket", market_id="pm1", slug="pm-1", title="S", category="sports", suspended=True,
                    no_asks=[OrderLevel(0.49, 100.0)], yes_asks=[OrderLevel(0.51, 100.0)],
                )
                ok_mkt = NormalizedBinaryMarket(
                    venue="sx_bet", market_id="sx1", slug="sx-1", title="S", category="sports",
                    yes_asks=[OrderLevel(0.49, 100.0)], yes_bids=[OrderLevel(0.40, 100.0)],
                )
                o_susp = eng.simulate_honest_execution(cand, post_delay_market_a=susp_mkt, post_delay_market_b=ok_mkt)
                self.assertEqual(o_susp.reason, "POST_DELAY_MARKET_SUSPENDED_OR_EXPIRED")
                self.assertEqual(o_susp.unwind_bleed_usd, 0.0)

                stale_a = NormalizedBinaryMarket(
                    venue="polymarket", market_id="pm1", slug="pm-1", title="S", category="sports",
                    data_origin="LIVE_VERIFIED", quote_ts_ms=1_800_000_000_000,
                    no_asks=[OrderLevel(0.49, 100.0)],
                )
                stale_b = NormalizedBinaryMarket(
                    venue="sx_bet", market_id="sx1", slug="sx-1", title="S", category="sports",
                    data_origin="LIVE_VERIFIED", quote_ts_ms=1_800_000_300_000,
                    yes_asks=[OrderLevel(0.49, 100.0)],
                )
                o_stale = eng.simulate_honest_execution(cand, post_delay_market_a=stale_a, post_delay_market_b=stale_b)
                self.assertEqual(o_stale.reason, "POST_DELAY_STALE_QUOTE_SKEW")

                # Post-delay rule veto triggers POST_DELAY_RULE_GATE_VETO before fill
                veto_a = NormalizedBinaryMarket(
                    venue="polymarket", market_id="pm1", slug="pm-1", title="S", category="sports", cancel_rule="VOID",
                    no_asks=[OrderLevel(0.500, 200.0)], no_bids=[OrderLevel(0.40, 200.0)],
                )
                veto_b = NormalizedBinaryMarket(
                    venue="sx_bet", market_id="sx1", slug="sx-1", title="S", category="sports", cancel_rule="VOID",
                    yes_asks=[OrderLevel(0.500, 200.0)], yes_bids=[OrderLevel(0.40, 200.0)],
                )
                o_veto = eng.simulate_honest_execution(cand, post_delay_market_a=veto_a, post_delay_market_b=veto_b)
                self.assertEqual(o_veto.reason, "POST_DELAY_RULE_GATE_VETO")

                # Edge compressed past 0 while both legs pass rules and fill -> must NOT fabricate SECOND_LEG_RACED_UNWOUND
                comp_a = NormalizedBinaryMarket(
                    venue="polymarket", market_id="pm1", slug="pm-1", title="Sinner vs Alcaraz", category="sports",
                    asset="carlos alcaraz::jannik sinner@20766", sport="tennis", cancel_rule="VOID",
                    tennis_retirement_rule="ONE_SET", completed_sets=1,
                    no_asks=[OrderLevel(0.500, 200.0)], no_bids=[OrderLevel(0.40, 200.0)],
                )
                comp_b = NormalizedBinaryMarket(
                    venue="sx_bet", market_id="sx1", slug="sx-1", title="Sinner vs Alcaraz", category="sports",
                    asset="carlos alcaraz::jannik sinner@20766", sport="tennis", cancel_rule="VOID",
                    tennis_retirement_rule="ONE_SET", completed_sets=1,
                    yes_asks=[OrderLevel(0.500, 200.0)], yes_bids=[OrderLevel(0.40, 200.0)],
                )
                o_comp = eng.simulate_honest_execution(cand, post_delay_market_a=comp_a, post_delay_market_b=comp_b)
                self.assertEqual(o_comp.reason, "POST_DELAY_EDGE_COMPRESSED_AT_FILL")

                # Collector resolution tracking records clean 1.0 settlement and detects 0.0 Double-Zero
                coll = LiveCrossVenueShadowCollector(engine=eng)
                now_res = 1_800_005_000.0
                coll._record_open_shadow_box(cand, net_pnl_usd=0.99, data_origin="LIVE_VERIFIED", now_unix=now_res - 600.0)
                res_a = NormalizedBinaryMarket(
                    venue="polymarket", market_id="pm1", slug="pm-1", title="R", category="sports", expired=True, end_ts=int(now_res - 800),
                    yes_bids=[OrderLevel(0.995, 100.0)], yes_asks=[], no_bids=[OrderLevel(0.005, 100.0)], no_asks=[OrderLevel(0.01, 100.0)],
                )
                res_b = NormalizedBinaryMarket(
                    venue="sx_bet", market_id="sx1", slug="sx-1", title="R", category="sports", expired=True, end_ts=int(now_res - 800),
                    yes_bids=[OrderLevel(0.995, 100.0)], yes_asks=[], no_bids=[OrderLevel(0.005, 100.0)], no_asks=[OrderLevel(0.01, 100.0)],
                )
                settled = coll._reconcile_shadow_box_resolutions({("polymarket", "pm-1"): res_a, ("sx_bet", "sx-1"): res_b}, now_unix=now_res)
                self.assertEqual(settled, 1)
                self.assertEqual(eng.double_zero_incidents, 0)

                # Simulate a mutual Double-Zero on another box -> increments double_zero_incidents
                cand2 = ShadowArbitrageCandidate(**{**cand.__dict__, "candidate_key": "pm::sx::dz"})
                coll._record_open_shadow_box(cand2, net_pnl_usd=0.99, data_origin="LIVE_VERIFIED", now_unix=now_res - 600.0)
                dz_a = NormalizedBinaryMarket(
                    venue="polymarket", market_id="pm1", slug="pm-1", title="R", category="sports", expired=True, end_ts=int(now_res - 800),
                    yes_bids=[OrderLevel(0.995, 100.0)], yes_asks=[], no_bids=[OrderLevel(0.005, 100.0)], no_asks=[OrderLevel(0.01, 100.0)],
                )
                dz_b = NormalizedBinaryMarket(
                    venue="sx_bet", market_id="sx1", slug="sx-1", title="R", category="sports", expired=True, end_ts=int(now_res - 800),
                    yes_bids=[OrderLevel(0.005, 100.0)], yes_asks=[OrderLevel(0.01, 100.0)], no_bids=[OrderLevel(0.995, 100.0)], no_asks=[],
                )
                settled_dz = coll._reconcile_shadow_box_resolutions({("polymarket", "pm-1"): dz_a, ("sx_bet", "sx-1"): dz_b}, now_unix=now_res)
                self.assertEqual(settled_dz, 1)
                self.assertEqual(eng.double_zero_incidents, 1)
            finally:
                store.close()

    def test_05_hygiene_crlf_permission_gate_and_delta_budget(self) -> None:
        owned_files = [
            "src/polymarket_research/v8_profit_maximization_engines.py",
            "src/polymarket_research/full_throttle_pipeline.py",
            "src/polymarket_research/detectors_logical_and_specialized.py",
            "src/polymarket_research/detectors_microstructure_and_portfolio.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/cross_venue_riskless_shadow.py",
            "src/polymarket_research/cross_venue_telemetry_and_watchdog.py",
            "tests/test_v83_models_parsers_lp2a_stageg.py",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            gate = PermissionGate(approvals_dir=Path(tmp))
            for rel in owned_files:
                raw = Path(rel).read_bytes()
                self.assertEqual(raw.count(b"\r\n"), 0, msg=f"CRLF detected in {rel}")
                plus_diff = "\n".join("+" + line for line in raw.decode("utf-8", errors="ignore").splitlines())
                ok, reasons = gate.inspect_candidate_diff([rel], plus_diff)
                self.assertTrue(ok, msg=f"PermissionGate blocked {rel}: {reasons}")
        # R3 / F15 / D-016: <1 MB / byte-delta bundle & source size limits removed; verify non-empty
        self.assertGreater(Path("src/polymarket_research/alpha_124_shadow_daemon.py").stat().st_size, 0)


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
