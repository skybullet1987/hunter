#!/usr/bin/env python3
"""
Stdlib unittest suite for R0 & R1 Quarantine Audit, Non-Live Recovery & Payoff Verification
(`tests/test_r0_r1_quarantine_recovery_audit.py`).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401

import audit_losing_trades
from scripts.backtest_r0_r1_offline_replay import run_offline_replay
from src.polymarket_research import alpha_124_shadow_daemon as a124
from src.polymarket_research import cross_venue_connectors as xvc
from src.polymarket_research import detectors_microstructure_and_portfolio as dmp
from src.polymarket_research import riskless_protocol_v2_expansion as pv2
from src.polymarket_research import stage_c_zero_loss_velocity as stage_c
from src.polymarket_research.barrier_onetouch_svi_engine import detect_barrier_monotonicity_boxes
from src.polymarket_research.cross_venue_riskless_shadow import NormalizedBinaryMarket, OrderLevel
from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.exact_twap_lock_engine import compute_exact_twap_lock_probability
from src.polymarket_research.macro_counting_ctf_engine import (
    evaluate_locked_market_reward_carry,
)
from src.polymarket_research.riskless_expansion_v6_engines import (
    DeribitLinearOptionQuote,
    detect_deribit_usdc_vertical_super_replication,
)
from src.polymarket_research.riskless_frontier_v3_engine import (
    parse_tennis_retirement_safe_event,
)
from src.polymarket_research.tradfi_sports_zero_fee_engine import (
    is_same_continuous_session,
    window_extremes_from_bars,
)
from src.polymarket_research.universal_arb_verifier import (
    BookLevel,
    InstrumentOrderBook,
)
from src.polymarket_research.v7_models_zero_loss_maker import (
    optimize_complete_set_maker_taker_envelope,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NegRiskOutcomeInput,
    V8NormalizedBook,
    evaluate_binary_flash_split_overround,
    evaluate_closed_negrisk_flash_overround,
    evaluate_lp_reward_and_rebate_market,
)


class _DummyShadowDaemon:
    """Minimal async-capable shadow daemon mock for Protocol V2 shadow wiring tests."""

    def __init__(self) -> None:
        self.shadow_positions: list[dict] = []
        self.shadow_two_leg_boxes: list[dict] = []
        self.shadow_multi_leg_bundles: list[dict] = []
        self.shadow_maker_entries: list[dict] = []
        self.ctf_overround_calls: list[dict] = []
        self.bankroll_tickets: dict[str, dict] = {}
        self.entered_keys: set[str] = set()
        self.closed_positions: list[dict] = []
        self.ledger_events: list[dict] = []
        self.state: dict = {"open_shadow_positions": {}, "closed_shadow_trades": []}

    def _append_ledger(self, row: dict) -> None:
        self.ledger_events.append(dict(row))

    async def open_shadow_position(self, **kwargs) -> bool:
        self.shadow_positions.append(dict(kwargs))
        return True

    async def open_shadow_two_leg_box(self, **kwargs) -> bool:
        self.shadow_two_leg_boxes.append(dict(kwargs))
        return True

    async def open_shadow_multi_leg_bundle(self, **kwargs) -> bool:
        self.shadow_multi_leg_bundles.append(dict(kwargs))
        return True

    async def post_shadow_maker_entry(self, *args, **kwargs) -> bool:
        self.shadow_maker_entries.append({"args": args, **kwargs})
        return True

    def execute_ctf_overround_mint_sell(self, **kwargs) -> bool:
        self.ctf_overround_calls.append(dict(kwargs))
        return True

    def _best_ask_sz(self, bk: dict | None) -> tuple[float, float]:
        asks = (bk or {}).get("asks") or []
        if not asks:
            return 1.0, 0.0
        px = min(float(a["price"]) for a in asks)
        sz = sum(float(a["size"]) for a in asks if float(a["price"]) == px)
        return px, sz

    def _best_bid_sz(self, bk: dict | None) -> tuple[float, float]:
        bids = (bk or {}).get("bids") or []
        if not bids:
            return 0.0, 0.0
        px = max(float(b["price"]) for b in bids)
        sz = sum(float(b["size"]) for b in bids if float(b["price"]) == px)
        return px, sz

    def emit_live_single_leg_lock_candidate(self, **kwargs) -> bool:
        return True

    def emit_live_single_leg_maker_lock_candidate(self, **kwargs) -> bool:
        return True

    def _persist_state(self) -> None:
        return None


class TestR0R1OfflineReplayAndPayoffs(unittest.TestCase):
    def test_offline_replay_suite_passes_all_models_and_keeps_defective_quarantined(self) -> None:
        report = run_offline_replay()
        self.assertTrue(report["all_verified"], f"Offline replay failed: {report}")
        self.assertEqual(
            report["dataset_summary"]["dataset_kind"],
            "METADATA_AND_HISTORICAL_BACKTEST_SAMPLE_SUMMARY",
        )
        for key, payload in report["models"].items():
            self.assertTrue(payload.get("verified"), f"Model replay {key} failed: {payload}")
        proofs = report["models"]["KEPT_QUARANTINED_FAILURE_PROOFS"]
        self.assertTrue(proofs["daemon_scratch_booked"])
        self.assertLess(proofs["maker_anchor_adverse_scratch_t1000_usd"], 0.0)
        self.assertLess(proofs["raced_kernel_unwind_pnl_usd"], 0.0)
        self.assertFalse(proofs["mkr_reward_unhedged_p060_eligible"])

    def test_r0_lp2a_v8_overround_and_nr0_invariants(self) -> None:
        fee0 = FeeScheduleSpec(fees_enabled=False, rate=0.0, exponent=1.0)
        lp2a = evaluate_lp_reward_and_rebate_market(
            market_id="m_lp2a_t",
            condition_id="0x" + "1" * 64,
            yes_book=V8NormalizedBook(token_id="y", bids=[(0.49, 200.0)], asks=[(0.51, 200.0)], tick_size=0.01, min_order_size=5.0),
            no_book=V8NormalizedBook(token_id="n", bids=[(0.49, 200.0)], asks=[(0.51, 200.0)], tick_size=0.01, min_order_size=5.0),
            fee_spec=fee0,
            daily_pool_usd=50.0,
            rewards_min_size=10.0,
            rewards_max_spread_cents=3.0,
            min_live_cover_floor_per_share=0.0012,
        )
        self.assertIsNotNone(lp2a)
        self.assertEqual(lp2a.mode, "LP_2A_COVER_FLOOR_COMPLETE_SET")
        self.assertEqual(lp2a.opportunity_class, "CLASS_B")
        self.assertGreaterEqual(lp2a.worst_case_single_fill_pnl_per_share, 0.0012)

        ovr = evaluate_binary_flash_split_overround(
            market_id="m_ovr_t",
            condition_id="0x" + "2" * 64,
            yes_book=V8NormalizedBook(token_id="oy", bids=[(0.53, 80.0)], asks=[(0.55, 80.0)], tick_size=0.01),
            no_book=V8NormalizedBook(token_id="on", bids=[(0.49, 80.0)], asks=[(0.51, 80.0)], tick_size=0.01),
            fee_spec=fee0,
            max_budget_usd=40.0,
        )
        self.assertIsNotNone(ovr)
        self.assertGreater(ovr.executable_net_profit_usd, 0.0)

        outcomes = [
            V8NegRiskOutcomeInput(
                market_id=f"nr_{i}",
                condition_id=f"0x{i}" + "0" * 62,
                label=f"O_{i}",
                yes_token_id=f"y_{i}",
                no_token_id=f"n_{i}",
                yes_book=V8NormalizedBook(token_id=f"y_{i}", bids=[(0.28, 50.0)], asks=[(0.31, 50.0)], tick_size=0.01),
                no_book=V8NormalizedBook(token_id=f"n_{i}", bids=[(0.66, 50.0)], asks=[(0.69, 50.0)], tick_size=0.01),
                fee_spec=fee0,
                neg_risk_market_id="0x" + "9" * 64,
            )
            for i in range(3)
        ]
        nr0 = evaluate_closed_negrisk_flash_overround(
            event_id="ev_nr0",
            outcomes=outcomes,
            event_neg_risk=True,
            event_neg_risk_augmented=False,
            expected_market_count=3,
            max_budget_usd=50.0,
            reconciled_nav_usd=263.94,
        )
        self.assertIsNotNone(nr0)
        self.assertGreater(nr0.executable_net_profit_usd, 0.0)
        self.assertIsNone(
            evaluate_closed_negrisk_flash_overround(
                event_id="ev_nr0_aug",
                outcomes=outcomes,
                event_neg_risk=True,
                event_neg_risk_augmented=True,
                expected_market_count=3,
                max_budget_usd=50.0,
                reconciled_nav_usd=263.94,
            )
        )

    def test_r1_s2_twap_b4_wick_cmb3_cmb2_family_l_and_ten1_math(self) -> None:
        # S2 Student-t(df=5) TWAP lock vs whipsaw
        s2_ok = compute_exact_twap_lock_probability(
            asset="BTC",
            open_price=90_000.0,
            current_usd_spot=91_200.0,
            rem_seconds=20.0,
            now_ts=1_000_040.0,
            end_ts=1_000_060.0,
            spot_samples=[(1_000_000.0 + i * 2.0, 91_200.0) for i in range(20)],
            shm_twap_60s=91_200.0,
            iv_annual=0.50,
            usd_direct_feed=True,
            authoritative_chainlink_ws=True,
        )
        self.assertTrue(s2_ok["eligible"])
        self.assertGreaterEqual(float(s2_ok["p_lock"]), 0.999)

        # B4 startDate filtering prevents pre-start bar false positive
        bars = [(1000, 95_000.0, 90_000.0, 90_500.0), (1500, 91_800.0, 90_200.0, 91_000.0)]
        ext = window_extremes_from_bars(bars, 1200.0, 1600.0)
        self.assertIsNotNone(ext)
        self.assertEqual(ext[0], 91_800.0)  # pre-start 95k ignored

        # B3/CM_B3 monotonicity box sanity bounds
        b3 = detect_barrier_monotonicity_boxes(
            [
                {"strike": 75.0, "direction": "UP", "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.58, "ask_no": 0.43, "start_ts": 100, "end_ts": 200},
                {"strike": 80.0, "direction": "UP", "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.64, "ask_no": 0.37, "start_ts": 100, "end_ts": 200},
            ],
            fee_rate=0.0,
            max_box_cost_net=0.995,
        )
        self.assertEqual(len(b3), 1)
        self.assertAlmostEqual(b3[0]["box_cost_net"], 0.95, places=5)

        # CM_B2 continuous RTH vs overnight
        self.assertTrue(is_same_continuous_session(1_795_030_200.0, 1_795_035_600.0, "EQUITY_RTH"))
        self.assertFalse(is_same_continuous_session(1_795_030_200.0, 1_795_122_000.0, "EQUITY_RTH"))

        # FAMILY_L strict maker+taker worst-case positive edge
        fam_l = optimize_complete_set_maker_taker_envelope(
            leg1_book=InstrumentOrderBook(
                instrument_id="fam_y",
                market_id="m_faml",
                bids=[BookLevel(0.45, 50.0)],
                asks=[BookLevel(0.47, 50.0)],
                fee_rate_bps=1000.0,
                fee_exponent=2.0,
            ),
            leg2_book=InstrumentOrderBook(
                instrument_id="fam_n",
                market_id="m_faml",
                bids=[BookLevel(0.49, 50.0)],
                asks=[BookLevel(0.51, 50.0)],
                fee_rate_bps=1000.0,
                fee_exponent=2.0,
            ),
            order_shares=20.0,
            tte_hours=0.5,
            min_net_edge_ps=0.004,
        )
        self.assertIsNotNone(fam_l)
        self.assertTrue(fam_l.strict_zero_loss_invariant_ok)
        self.assertGreaterEqual(fam_l.worst_case_edge_per_share, 0.004)

        # TEN1 BO3 ATP supported vs BO5 Grand Slam vetoed
        atp = parse_tennis_retirement_safe_event({
            "id": "ten_atp",
            "slug": "atp-madrid-alcaraz-vs-sinner",
            "title": "ATP Madrid: Alcaraz vs Sinner",
            "seriesSlug": "atp-tour",
            "markets": [
                {"id": "m_ml", "conditionId": "0x0", "groupItemTitle": "Match Winner", "question": "Alcaraz vs Sinner", "clobTokenIds": json.dumps(["y_ml", "n_ml"]), "outcomes": json.dumps(["Alcaraz", "Sinner"]), "sportsMarketType": "moneyline", "endDate": "2026-11-18T22:00:00Z"},
                {"id": "m_s1", "conditionId": "0x1", "groupItemTitle": "Set 1 Winner", "question": "Set 1 Winner", "clobTokenIds": json.dumps(["y_s1", "n_s1"]), "outcomes": json.dumps(["Alcaraz", "Sinner"]), "sportsMarketType": "tennis_first_set_winner", "closed": True, "outcomePrices": json.dumps(["1", "0"]), "endDate": "2026-11-18T22:00:00Z"},
                {"id": "m_25", "conditionId": "0x2", "groupItemTitle": "Total Sets O/U 2.5", "question": "Total Sets O/U 2.5", "clobTokenIds": json.dumps(["y_25", "n_25"]), "outcomes": json.dumps(["Over 2.5", "Under 2.5"]), "sportsMarketType": "tennis_set_totals", "line": 2.5, "endDate": "2026-11-18T22:00:00Z"},
                {"id": "m_cm", "conditionId": "0x3", "groupItemTitle": "Completed Match", "question": "Completed Match", "clobTokenIds": json.dumps(["y_cm", "n_cm"]), "outcomes": json.dumps(["Yes", "No"]), "sportsMarketType": "tennis_completed_match", "endDate": "2026-11-18T22:00:00Z"},
            ],
        })
        bo5_vetoed = parse_tennis_retirement_safe_event({
            "id": "ten_slam",
            "slug": "us-open-alcaraz-vs-sinner",
            "title": "US Open: Alcaraz vs Sinner",
            "markets": [
                {"id": "m_ml2", "conditionId": "0x4", "groupItemTitle": "Match Winner", "question": "Alcaraz vs Sinner", "clobTokenIds": json.dumps(["y_ml2", "n_ml2"]), "outcomes": json.dumps(["Alcaraz", "Sinner"]), "sportsMarketType": "moneyline"},
                {"id": "m_s4", "conditionId": "0x5", "groupItemTitle": "Set 4 Winner", "question": "Set 4 Winner", "clobTokenIds": json.dumps(["y_s4", "n_s4"]), "outcomes": json.dumps(["Alcaraz", "Sinner"]), "sportsMarketType": "tennis_set_winner", "line": 4},
            ],
        })
        self.assertIsNotNone(atp)
        self.assertEqual(atp.sets_ou25_over_token, "y_25")
        self.assertEqual(atp.comp_no_token, "n_cm")
        self.assertIsNone(bo5_vetoed)

        # TEN1 Grand Slam Men's Singles veto even when Set 4/5 markets are omitted,
        # while preserving Women's Singles & Doubles/Mixed BO3
        def _bo3_tennis_mkts(pfx: str) -> list[dict]:
            return [
                {"id": f"{pfx}_ml", "conditionId": "0x0", "groupItemTitle": "Moneyline", "question": "Moneyline", "clobTokenIds": json.dumps(["a", "b"]), "outcomes": json.dumps(["Player A", "Player B"]), "sportsMarketType": "moneyline"},
                {"id": f"{pfx}_25", "conditionId": "0x1", "groupItemTitle": "Total Sets O/U 2.5", "question": "Total Sets O/U 2.5", "clobTokenIds": json.dumps(["o25", "u25"]), "outcomes": json.dumps(["Over 2.5", "Under 2.5"]), "sportsMarketType": "tennis_set_totals", "line": 2.5},
                {"id": f"{pfx}_cm", "conditionId": "0x2", "groupItemTitle": "Completed Match", "question": "Completed Match", "clobTokenIds": json.dumps(["cy", "cn"]), "outcomes": json.dumps(["Yes", "No"]), "sportsMarketType": "tennis_completed_match"},
            ]

        for gs_slug, gs_title in (
            ("wimbledon-2026-mens-singles-alcaraz-vs-sinner", "Wimbledon Men's Singles: Alcaraz vs Sinner"),
            ("french-open-mens-singles-sinner-vs-zverev", "Roland Garros: Sinner vs Zverev"),
            ("us-open-mens-singles-fritz-vs-tiafoe", "US Open Men's Singles: Fritz vs Tiafoe"),
            ("australian-open-mens-singles-djokovic-vs-sinner", "Australian Open Men's Singles: Djokovic vs Sinner"),
        ):
            self.assertIsNone(
                parse_tennis_retirement_safe_event({
                    "id": f"gs_{gs_slug}",
                    "slug": gs_slug,
                    "title": gs_title,
                    "markets": _bo3_tennis_mkts(gs_slug),
                }),
                f"Expected BO5 Grand Slam Men's Singles veto for {gs_slug}",
            )
        wta_slam = parse_tennis_retirement_safe_event({
            "id": "wimb_women",
            "slug": "wimbledon-2026-womens-singles-swiatek-vs-gauff",
            "title": "Wimbledon Women's Singles: Swiatek vs Gauff",
            "markets": _bo3_tennis_mkts("wimb_w"),
        })
        mixed_slam = parse_tennis_retirement_safe_event({
            "id": "us_mixed",
            "slug": "us-open-2026-mixed-doubles-final",
            "title": "US Open Mixed Doubles",
            "markets": _bo3_tennis_mkts("us_m"),
        })
        self.assertIsNotNone(wta_slam)
        self.assertIsNotNone(mixed_slam)

        # CM_B2 EQUITY_RTH must reject post-close 15:50 ET -> 17:00 ET gap while allowing 15:50 ET -> 16:00 ET
        from datetime import datetime, timezone
        t_1550 = datetime(2026, 11, 18, 20, 50, tzinfo=timezone.utc).timestamp()  # 15:50 EST
        t_1600 = datetime(2026, 11, 18, 21, 0, tzinfo=timezone.utc).timestamp()   # 16:00 EST
        t_1700 = datetime(2026, 11, 18, 22, 0, tzinfo=timezone.utc).timestamp()   # 17:00 EST
        self.assertTrue(is_same_continuous_session(t_1550, t_1600, "EQUITY_RTH"))
        self.assertFalse(is_same_continuous_session(t_1550, t_1700, "EQUITY_RTH"))

        # Kept quarantined unhedged reward carry rejects 0.60 midpoint
        rw_bad = evaluate_locked_market_reward_carry(
            p_lock=0.60,
            best_bid=0.58,
            best_ask=0.62,
            rewards_min_size=10.0,
            rewards_max_spread_cents=3.0,
            fee_rate=0.0,
        )
        self.assertFalse(bool(rw_bad.get("eligible")))

        # Deribit vertical super-replication sanity
        der = detect_deribit_usdc_vertical_super_replication(
            binary_market=NormalizedBinaryMarket(
                venue="polymarket",
                market_id="pm_btc",
                slug="pm-btc-above-99500",
                title="BTC above 99500",
                category="crypto",
                yes_asks=[OrderLevel(0.75, 40.0)],
                yes_bids=[OrderLevel(0.73, 40.0)],
                no_asks=[OrderLevel(0.18, 80.0)],
                no_bids=[OrderLevel(0.16, 80.0)],
                fee_rate_bps=0.0,
                fee_enabled=False,
                taker_delay_ms=0.0,
                min_shares=5.0,
                asset="BTC",
                horizon="daily",
                oracle_family="deribit",
                strike_price=99500.0,
                strike_direction="UP",
                end_ts=2_000_000,
                cancel_rule="VOID",
                has_unlisted_draw=False,
            ),
            binary_strike=99500.0,
            deribit_options=[
                DeribitLinearOptionQuote("BTC_USDC-18NOV26-97000-C", "BTC_USDC", "USDC", "C", 97000.0, 2_000_000, 2100.0, 5.0, 2110.0, 5.0, 99000.0),
                DeribitLinearOptionQuote("BTC_USDC-18NOV26-98000-C", "BTC_USDC", "USDC", "C", 98000.0, 2_000_000, 1650.0, 5.0, 1665.0, 5.0, 99000.0),
            ],
        )
        self.assertGreaterEqual(len(der), 1)


class TestShadowQuarantineRecoveryAndWiring(unittest.TestCase):
    def test_s2_unquarantined_by_default_and_b4_respects_env_gate(self) -> None:
        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("PM_QUARANTINE_LOSING_SLEEVES", "PM_UNQUARANTINE_S2_TWAP_LOCK", "PM_UNQUARANTINE_B4_WICK_LOCK")
        }
        with patch.dict(os.environ, clean_env, clear=True):
            self.assertNotIn("S2_EXACT_TWAP_LOCK", a124.QUARANTINED_SHADOW_SLEEVES)
            self.assertFalse(a124.is_shadow_sleeve_quarantined("S2_EXACT_TWAP_LOCK"))
            self.assertIn("B4_TOUCHED_BARRIER_WICK_LOCK", a124.QUARANTINED_SHADOW_SLEEVES)
            self.assertTrue(a124.is_shadow_sleeve_quarantined("B4_TOUCHED_BARRIER_WICK_LOCK"))
            self.assertTrue(a124.is_shadow_sleeve_quarantined("ZERO_FEE_MAKER_ANCHOR_BOX"))
            self.assertFalse(a124.is_shadow_sleeve_quarantined("ZF_INTRADAY_MAKER_BOX"))

        with patch.dict(os.environ, {**clean_env, "PM_UNQUARANTINE_B4_WICK_LOCK": "1"}, clear=True):
            self.assertFalse(a124.is_shadow_sleeve_quarantined("B4_TOUCHED_BARRIER_WICK_LOCK"))

        with patch.dict(os.environ, {**clean_env, "PM_QUARANTINE_LOSING_SLEEVES": "1"}, clear=True):
            self.assertTrue(a124.is_shadow_sleeve_quarantined("S2_EXACT_TWAP_LOCK"))

    def test_hydrate_state_preserves_zf_intraday_maker_box_and_evicts_legacy_zero_fee_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "alpha124_shadow_state.json"
            with patch.object(a124, "STATE_FILE", state_path), patch.object(
                a124, "LOG_FILE", Path(td) / "alpha124.log"
            ), patch.object(a124, "LIVE_ALPHA124_STATE_MIRROR_FILE", Path(td) / "missing_mirror.json"):
                daemon = a124.Alpha124ShadowDaemon(single_scan=True)
                daemon.pending_zero_fee_maker_anchors = {
                    "keep_zf": {"sleeve": "ZF_INTRADAY_MAKER_BOX", "price": 0.45},
                    "evict_legacy": {"sleeve": "ZERO_FEE_MAKER_ANCHOR_BOX", "price": 0.45},
                    "evict_none": None,
                    "evict_bad_type": "corrupt_entry",
                }
                daemon._hydrate_state()
                pending = daemon.pending_zero_fee_maker_anchors
                self.assertIn("keep_zf", pending)
                self.assertNotIn("evict_legacy", pending)
                self.assertNotIn("evict_none", pending)
                self.assertNotIn("evict_bad_type", pending)
                # Newly posted ZF_INTRADAY_MAKER_BOX entries must carry explicit sleeve tag
                now_p = 1_794_800_000.0
                posted = daemon.post_zero_fee_maker_anchor_box(
                    "SP1_NBA",
                    "NBA",
                    "ZF_TAG_CHK",
                    {"token_id": "z1", "opp_token_id": "z2", "condition_id": "0xz1", "side": "YES", "label": "A", "market_id": "m1", "fee_rate": 0.0},
                    {"token_id": "z3", "opp_token_id": "z4", "condition_id": "0xz2", "side": "YES", "label": "B", "market_id": "m2", "fee_rate": 0.0},
                    {"bids": [{"price": "0.47", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}]},
                    {"bids": [{"price": "0.48", "size": "200"}], "asks": [{"price": "0.50", "size": "200"}]},
                    now_p + 7200.0,
                    "ZF Tag Check",
                    now_p,
                )
                self.assertTrue(posted)
                self.assertEqual(daemon.pending_zero_fee_maker_anchors["ZF_TAG_CHK"]["sleeve"], "ZF_INTRADAY_MAKER_BOX")
                for tier in ("T100", "T1000", "T5000"):
                    for req in (
                        "CAL1_RB_N5_CUMULATIVE_BOX",
                        "W_PRUNE1_DEAD_NO_BOND",
                        "W_SOLAR1_POST_2351_LOCK",
                        "C1_SPLIT_AND_SELL_OVERROUND",
                        "NR_M1_DEAD_SEED_OVERROUND",
                    ):
                        self.assertIn(req, a124.BANKROLL_TICKETS[tier])
                for req_taker in (
                    "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                    "W_PRUNE1_DEAD_NO_BOND",
                    "W_SOLAR1_POST_2351_LOCK",
                ):
                    self.assertIn(req_taker, a124.DEPTH_CAPPED_TAKER_SLEEVES)

    def test_detectors_scale_nav_constant_without_breaking_4870_fallback(self) -> None:
        self.assertEqual(dmp.AUTHORITATIVE_LIVE_CASH_PUSD, 48.695132)
        self.assertEqual(dmp.CURRENT_SCALE_RECONCILED_NAV_USD, 263.941518)
        self.assertEqual(dmp.compute_infra_hurdle_bps_per_hr(), 0.0)

    def test_protocol_v2_shadow_wiring_preserves_legacy_mocks_and_records_shadow_trades(self) -> None:
        # 1. Verify _schedule_shadow_coro_if_supported handles None cleanly
        self.assertIsNone(pv2._schedule_shadow_coro_if_supported(None))

        # 2. Verify record_shadow_instant_negrisk_convert settles cleanly on _DummyShadowDaemon
        d = _DummyShadowDaemon()
        ok = pv2.record_shadow_instant_negrisk_convert(
            d,
            sleeve="NR4_NEGRISK_TAIL_CONVERT",
            dedupe_key="nr4_test_key",
            asset="POLITICS",
            title="NR4 Test",
            token_id="tok_nr4",
            shares=20.0,
            cost_per_share=0.95,
            net_edge_per_share=0.05,
            close_ts=2_000_000.0,
            now_ts=1_900_000.0,
        )
        self.assertTrue(ok)
        self.assertEqual(len(d.closed_positions), 1)
        self.assertGreater(d.closed_positions[0]["tier_pnls_usd"]["T1000"], 0.0)

        # 3. Verify maybe_emit_s2_live_locks schedules S2_RTDS shadow tracking when daemon supports it
        async def _run_s2() -> None:
            daemon = _DummyShadowDaemon()
            daemon.enable_s2_twap_lock_live = False
            spec = SimpleNamespace(
                slug="btc-15m-test",
                asset="BTC",
                horizon="15m",
                market_id="m_s2_test",
                condition_id="0x" + "a" * 64,
                title="BTC 15m TWAP Test",
                up_token="y_s2",
                down_token="n_s2",
                fee_rate=0.0,
                fee_exponent=1.0,
                neg_risk=False,
                twap_lookback_sec=60.0,
                end_ts=1_000_060.0,
            )
            bk_win = {"bids": [{"price": 0.94, "size": 50.0}], "asks": [{"price": 0.95, "size": 50.0}]}
            bk_opp = {"bids": [{"price": 0.04, "size": 50.0}], "asks": [{"price": 0.06, "size": 50.0}]}
            samples = [(1_000_000.0 + i * 1.0, 91_200.0) for i in range(46)]
            emitted = pv2.maybe_emit_s2_live_locks(
                daemon,
                spec=spec,
                k_open=90_000.0,
                eval_now=1_000_045.0,
                rem_sec=15.0,
                samples=samples,
                off_twap_60=91_200.0,
                win_side="UP",
                tok="y_s2",
                opp_tok="n_s2",
                bk=bk_win,
                bk_opp=bk_opp,
                bks_s2={"y_s2": bk_win, "n_s2": bk_opp},
            )
            self.assertTrue(emitted)
            await asyncio.sleep(0)
            self.assertGreaterEqual(
                len(daemon.shadow_positions) + len(daemon.shadow_maker_entries),
                1,
                "Expected S2_RTDS shadow position or maker entry to be scheduled",
            )

        asyncio.run(_run_s2())

    def test_real_alpha124_daemon_s2_rtds_taker_and_maker_shadow_when_live_blocked(self) -> None:
        import time as _t

        async def _run_real() -> None:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                with (
                    patch.object(a124, "STATE_FILE", td_p / "st.json"),
                    patch.object(a124, "LOG_FILE", td_p / "d.log"),
                    patch.object(a124, "LEDGER_FILE", td_p / "ldg.jsonl"),
                    patch.object(a124, "LIVE_ALPHA124_STATE_MIRROR_FILE", td_p / "mirror.json"),
                    patch.object(a124, "D1_LIVE_CANDIDATES_FILE", td_p / "cands.jsonl"),
                ):
                    daemon = a124.Alpha124ShadowDaemon(single_scan=False)
                    daemon.emit_live_single_leg_lock_candidate = lambda **kw: False
                    daemon.emit_live_single_leg_maker_lock_candidate = lambda **kw: False

                    async def _fake_fetch_json(url: str, timeout: float = 3.0):
                        if "trades" in url:
                            return []
                        return {"bids": [{"price": "0.94", "size": "50"}], "asks": [{"price": "0.999", "size": "50"}]}

                    daemon.fetch_json = _fake_fetch_json
                    now_s = _t.time()
                    end_s = now_s + 15.0
                    samples = [(end_s - 60.0 + i, 100_250.0) for i in range(46)]
                    bk_opp = {"bids": [{"price": "0.02", "size": "60"}], "asks": [{"price": "0.05", "size": "60"}]}

                    # Taker path with emit_live returning False
                    spec_t = SimpleNamespace(
                        slug="btc-5m-tkr", asset="BTC", horizon="5m", market_id="m_tkr",
                        condition_id="0x" + "1" * 64, title="BTC 5m Taker",
                        up_token="y_tkr", down_token="n_tkr", fee_rate=0.072, fee_exponent=1.0,
                        neg_risk=False, twap_lookback_sec=60.0, end_ts=end_s,
                    )
                    bk_t = {"bids": [{"price": "0.94", "size": "60"}], "asks": [{"price": "0.95", "size": "60"}]}
                    self.assertTrue(
                        pv2.maybe_emit_s2_live_locks(
                            daemon, spec=spec_t, k_open=100_000.0, eval_now=now_s, rem_sec=15.0,
                            samples=samples, off_twap_60=100_250.0, win_side="UP", tok="y_tkr", opp_tok="n_tkr",
                            bk=bk_t, bk_opp=bk_opp, bks_s2={"y_tkr": bk_t, "n_tkr": bk_opp},
                        )
                    )
                    await asyncio.sleep(0.05)
                    self.assertGreaterEqual(len(daemon.open_positions), 1)

                    # Maker path with emit_live returning False + high resting_bid (> 0.80) + spot-impulse survival
                    spec_m = SimpleNamespace(
                        slug="btc-5m-mkr", asset="BTC", horizon="5m", market_id="m_mkr",
                        condition_id="0x" + "2" * 64, title="BTC 5m Maker",
                        up_token="y_mkr", down_token="n_mkr", fee_rate=0.072, fee_exponent=1.0,
                        neg_risk=False, twap_lookback_sec=60.0, end_ts=end_s,
                    )
                    bk_m = {"bids": [{"price": "0.94", "size": "60"}], "asks": [{"price": "0.999", "size": "60"}]}
                    daemon.spots["BTC"] = 100_250.0
                    self.assertTrue(
                        pv2.maybe_emit_s2_live_locks(
                            daemon, spec=spec_m, k_open=100_000.0, eval_now=now_s, rem_sec=15.0,
                            samples=samples, off_twap_60=100_250.0, win_side="UP", tok="y_mkr", opp_tok="n_mkr",
                            bk=bk_m, bk_opp=bk_opp, bks_s2={"y_mkr": bk_m, "n_mkr": bk_opp},
                        )
                    )
                    await asyncio.sleep(0.05)
                    self.assertGreaterEqual(len(daemon.pending_maker_orders), 1)
                    # Simulate minor spot dip (-30bps) and verify S2 maker survives manage_pending_maker_orders()
                    daemon.spots["BTC"] = 99_949.0
                    await daemon.manage_pending_maker_orders()
                    self.assertGreaterEqual(len(daemon.pending_maker_orders), 1)
                    self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", a124.LOCKED_MAKER_SLEEVES)

        asyncio.run(_run_real())

    def test_simplenamespace_mocks_without_emit_live_and_pillar6_batch_m_dedup(self) -> None:
        # 1. Bare SimpleNamespace on maybe_emit_s2_live_locks (no emit_live_*, no shadow_*) -> must NOT raise AttributeError
        def _best_ask_sz(bk):
            asks = (bk or {}).get("asks") or []
            if not asks:
                return 1.0, 0.0
            px = min(float(a["price"]) for a in asks)
            sz = sum(float(a["size"]) for a in asks if float(a["price"]) == px)
            return px, sz

        spec = SimpleNamespace(
            slug="btc-15m-ns", asset="BTC", horizon="15m", market_id="m_ns",
            condition_id="0x" + "3" * 64, title="BTC NS", up_token="y_ns", down_token="n_ns",
            fee_rate=0.0, fee_exponent=1.0, neg_risk=False, twap_lookback_sec=60.0, end_ts=1_000_060.0,
        )
        samples = [(1_000_000.0 + i * 1.0, 91_200.0) for i in range(46)]
        bk_t = {"bids": [{"price": "0.94", "size": "50"}], "asks": [{"price": "0.95", "size": "50"}]}
        bk_o = {"bids": [{"price": "0.04", "size": "50"}], "asks": [{"price": "0.06", "size": "50"}]}
        bare_ns = SimpleNamespace(_best_ask_sz=_best_ask_sz)
        self.assertFalse(
            pv2.maybe_emit_s2_live_locks(
                bare_ns, spec=spec, k_open=90_000.0, eval_now=1_000_045.0, rem_sec=15.0,
                samples=samples, off_twap_60=91_200.0, win_side="UP", tok="y_ns", opp_tok="n_ns",
                bk=bk_t, bk_opp=bk_o, bks_s2={"y_ns": bk_t, "n_ns": bk_o},
            )
        )

        # 2. Shadow-only SimpleNamespace on maybe_emit_s2_live_locks (no emit_live_*) -> records taker & maker shadow
        async def _run_shadow_ns() -> None:
            tkr_log, mkr_log = [], []
            sh_ns = SimpleNamespace(
                _best_ask_sz=_best_ask_sz,
                open_shadow_position=lambda **kw: tkr_log.append(kw) or True,
                post_shadow_maker_entry=lambda *a, **kw: mkr_log.append((a, kw)) or True,
            )
            self.assertTrue(
                pv2.maybe_emit_s2_live_locks(
                    sh_ns, spec=spec, k_open=90_000.0, eval_now=1_000_045.0, rem_sec=15.0,
                    samples=samples, off_twap_60=91_200.0, win_side="UP", tok="y_ns", opp_tok="n_ns",
                    bk=bk_t, bk_opp=bk_o, bks_s2={"y_ns": bk_t, "n_ns": bk_o},
                )
            )
            bk_m = {"bids": [{"price": "0.94", "size": "50"}], "asks": [{"price": "0.999", "size": "50"}]}
            self.assertTrue(
                pv2.maybe_emit_s2_live_locks(
                    sh_ns, spec=spec, k_open=90_000.0, eval_now=1_000_045.0, rem_sec=15.0,
                    samples=samples, off_twap_60=91_200.0, win_side="UP", tok="y_ns", opp_tok="n_ns",
                    bk=bk_m, bk_opp=bk_o, bks_s2={"y_ns": bk_m, "n_ns": bk_o},
                )
            )
            self.assertEqual(len(tkr_log), 1)
            self.assertGreaterEqual(len(mkr_log), 1)

            # 3. Minimal SimpleNamespace on run_protocol_v2_daemon_scan (no emit_live_*) + Pillar 6 < 48 dedup
            now_d = 1_794_800_000.0
            box_calls = []

            async def _fetch_bks(toks, timeout=2.5):
                out = {}
                for t in toks:
                    if t.startswith("y"):
                        out[t] = {"bids": [{"price": "0.45", "size": "50"}], "asks": [{"price": "0.48", "size": "50"}]}
                    else:
                        out[t] = {"bids": [{"price": "0.45", "size": "50"}], "asks": [{"price": "0.49", "size": "50"}]}
                return out

            ns_scan = SimpleNamespace(
                single_scan=False,
                _best_ask_sz=_best_ask_sz,
                fetch_books_batch=_fetch_bks,
                zerofee_general_binaries=[
                    {"market_id": "m1", "condition_id": "c1", "yes_token": "y1", "no_token": "n1", "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": False, "end_ts": now_d + 3600, "asset": "TEST1"},
                    {"market_id": "m2", "condition_id": "c2", "yes_token": "y2", "no_token": "n2", "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": False, "end_ts": now_d + 3600, "asset": "TEST2"},
                ],
                open_shadow_two_leg_box=lambda *a, **kw: box_calls.append(a) or True,
            )
            opps = []
            await pv2.run_protocol_v2_daemon_scan(ns_scan, opps, now_ts=now_d)
            c1_opps = [o for o in opps if o.get("sleeve") == "C1_BINARY_COMPLETE_SET"]
            self.assertEqual(len(c1_opps), 2, f"Expected deduplicated 2 C1 opps, got {c1_opps}")
            self.assertEqual(len(box_calls), 2)

        asyncio.run(_run_shadow_ns())


class TestLiveGateInvariance(unittest.TestCase):
    def test_live_allowlists_and_configs_remain_strictly_blocked(self) -> None:
        # 1. stage_c_zero_loss_velocity.PURE_RISKLESS_BLOCKED_SLEEVES
        for sleeve in (
            "B4_TOUCHED_BARRIER_WICK_LOCK",
            "CTF_OVERROUND_MINT_SELL",
            "D1_MAKER_ANCHOR_BOX",
            "DC1_DOUBLE_CHANCE_1X2_PARITY",
            "GAS1_AAA_GASOLINE_LOCK",
            "LP_COMP1_SPORTS_TRIANGLES",
            "MKR_REWARD_LOCKED_CARRY",
            "NR0_ALL_YES_COMPLETE_SET",
            "NR0_ZERO_FEE_SLATE_ARB",
            "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
            "W1_SOLAR_PEAK_LOCK",
            "W2_FORECAST_TAIL",
            "W_PRUNE1_NR0_BASKET",
            "W_SOLAR1_POST_2351_LOCK",
            "ZERO_FEE_MAKER_ANCHOR_BOX",
        ):
            self.assertIn(sleeve, stage_c.PURE_RISKLESS_BLOCKED_SLEEVES)

        # 2. audit_losing_trades.ALWAYS_QUARANTINED_LIVE_SLEEVES
        for sleeve in (
            "GAS1_AAA_GASOLINE_LOCK",
            "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
            "W1_SOLAR_PEAK_LOCK",
            "WS_FLASH_SPLIT_OVERROUND",
        ):
            self.assertIn(sleeve, audit_losing_trades.ALWAYS_QUARANTINED_LIVE_SLEEVES)

        # 3. Cross-venue connectors stay shadow-only (no live connector promotion)
        self.assertTrue(hasattr(xvc, "ALL_SHADOW_VENUES"))

        # 4. config/polymarket_strategy_and_risk.json live gates preserved
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertTrue(cfg["directional"]["riskless_only_mode"])
        rb = cfg["riskless_boxes"]
        self.assertLessEqual(float(rb["s2_max_candle_nav_pct"]), 0.05)
        self.assertFalse(rb["enable_ungraduated_v3_math_live"])
        self.assertFalse(rb["enable_pre_split_overround_gun"])
        self.assertFalse(rb["enable_two_leg_maker_anchor_boxes"])
        self.assertIn("B4_TOUCHED_BARRIER_WICK_LOCK", rb["paused_riskless_sleeves"])
        self.assertIn("GAS1_AAA_GASOLINE_LOCK", rb["paused_riskless_sleeves"])
        # F4 / PCL-039: S2 live quoting MUST remain paused independently of guarded SP2/B2 R1 canaries
        self.assertFalse(rb["enable_s2_twap_lock_live"])
        self.assertIn("S2_EXACT_TWAP_LOCK", rb["paused_riskless_sleeves"])
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", rb["paused_riskless_sleeves"])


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
